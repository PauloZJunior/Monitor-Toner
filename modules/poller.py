"""
modules/poller.py — Varredura em segundo plano + cache do último resultado.

Antes, cada acesso ao painel (e cada refresh automático de cada aba aberta)
disparava uma varredura SNMP completa DENTRO da requisição HTTP, que também
gravava histórico e mandava alertas. Agora:

  * uma thread varre as impressoras a cada POLL_INTERVAL_SEGUNDOS, sozinha;
  * o painel só lê o último resultado (resposta instantânea);
  * histórico e alertas funcionam mesmo com todas as abas fechadas;
  * nunca há duas varreduras ao mesmo tempo (single-flight): quem chegar
    durante uma varredura espera por ela e recebe o mesmo resultado.

Use UM worker do Gunicorn (como no Dockerfile): o estado fica em memória.
"""
import logging
import threading
import time
from datetime import datetime

from config import (
    POLL_INTERVAL_SEGUNDOS, FORCAR_MIN_SEGUNDOS, HISTORICO_RETENCAO_DIAS,
)
from database import listar_impressoras, limpar_auditoria_antiga, limpar_historico_antigo, salvar_dados_descobertos
from modules.custos import registrar_contadores
from modules.scanner import consultar_todas, consultar_impressora
from modules.historico import registrar_lote, obter_sparklines
from modules.notificacao import agendar_notificacoes
from modules import backup

logger = logging.getLogger("monitor_toner.poller")

_scan_lock   = threading.Lock()   # single-flight: uma varredura por vez
_estado_lock = threading.Lock()
_estado      = {"payload": None, "ts": 0.0, "duracao": 0.0, "erros": 0}
_acordar     = threading.Event()  # acorda o poller antes do próximo ciclo
_thread      = None


def _pos_processar(resultados):
    """Histórico (1 transação), sparklines (1 conexão) e alertas (em segundo plano)."""
    # Modelo/série/MAC descobertos por SNMP entram no cadastro (só onde estava vazio).
    # O campo "descobertos" é interno: sai do resultado antes de ir para o painel.
    descobertos = [(r["id"], r.pop("descobertos")) for r in resultados
                   if r.get("id") and r.get("descobertos")]
    for r in resultados:
        r.pop("descobertos", None)
    if descobertos:
        try:
            salvar_dados_descobertos(descobertos)
            logger.info("Dados descobertos por SNMP e salvos no cadastro: " +
                        ", ".join(f"#{i} {sorted(d)}" for i, d in descobertos))
        except Exception as e:
            logger.error(f"Falha ao salvar dados descobertos: {e}")

    try:
        registrar_lote(resultados)
    except Exception as e:
        logger.error(f"Falha ao gravar histórico: {e}")

    try:
        ids = [r["id"] for r in resultados if r.get("id")]
        sparks = obter_sparklines(ids)
        for r in resultados:
            r["sparkline"] = sparks.get(r.get("id"), [])
    except Exception as e:
        logger.error(f"Falha ao ler sparklines: {e}")

    try:
        registrar_contadores(resultados)
    except Exception as e:
        logger.error(f"Falha ao gravar contador de páginas: {e}")

    try:
        agendar_notificacoes(resultados)
    except Exception as e:
        logger.error(f"Falha ao agendar notificações: {e}")


def _montar_payload(dados):
    online  = [d for d in dados if d["status"] == "online"]
    t_vals  = [d["tempo_resposta"] for d in online if d.get("tempo_resposta")]
    t_medio = round(sum(t_vals) / len(t_vals)) if t_vals else 0
    return {
        "impressoras": dados,
        "resumo": {
            "total":          len(dados),
            "online":         len(online),
            "criticas":       sum(1 for d in dados if d["cor_status"] == "critico"),
            "baixas":         sum(1 for d in dados if d["cor_status"] == "baixo"),
            "offline":        sum(1 for d in dados if d["status"] == "offline"),
            "tempo_medio_ms": t_medio,
        },
        "atualizado_em": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
    }


def varrer(max_idade=0):
    """
    Varre agora, a menos que o último resultado tenha menos de `max_idade`
    segundos. Se já houver varredura em andamento, espera por ela.
    Devolve (payload, idade_em_segundos); payload é None se nunca houve sucesso.
    """
    with _estado_lock:
        payload, ts = _estado["payload"], _estado["ts"]
    if payload is not None and (time.time() - ts) < max_idade:
        return payload, time.time() - ts

    if not _scan_lock.acquire(blocking=False):
        with _scan_lock:          # outra thread está varrendo: espera terminar
            pass
        with _estado_lock:
            return _estado["payload"], time.time() - _estado["ts"]

    try:
        t0 = time.monotonic()
        impressoras = listar_impressoras(apenas_ativas=True)
        dados = consultar_todas(impressoras)
        _pos_processar(dados)
        payload = _montar_payload(dados)
        with _estado_lock:
            _estado["payload"], _estado["ts"] = payload, time.time()
            _estado["duracao"] = time.monotonic() - t0
        logger.info(f"Varredura: {len(dados)} impressoras em {time.monotonic() - t0:.1f}s")
        return payload, 0.0
    finally:
        _scan_lock.release()


def obter_payload(forcar=False):
    """
    Último resultado para o painel. forcar=True (botão "atualizar") refaz a
    varredura, exceto se ela for muito recente (FORCAR_MIN_SEGUNDOS).
    Devolve (payload|None, idade_em_segundos).
    """
    if forcar:
        return varrer(max_idade=FORCAR_MIN_SEGUNDOS)
    with _estado_lock:
        payload, ts = _estado["payload"], _estado["ts"]
    if payload is not None:
        return payload, time.time() - ts
    return varrer()               # ainda sem resultado: espera/dispara a primeira


def ultimo_payload():
    """Último resultado em cache (sem varrer) ou None."""
    with _estado_lock:
        return _estado["payload"]


def estatisticas():
    """Números da última varredura, para o /metrics."""
    with _estado_lock:
        return {"ts": _estado["ts"], "duracao": _estado["duracao"], "erros": _estado["erros"],
                "payload": _estado["payload"], "poller_vivo": bool(_thread and _thread.is_alive())}


def invalidar():
    """Chamar após criar/editar/excluir impressora: próxima leitura reflete a mudança."""
    with _estado_lock:
        _estado["ts"] = 0.0
    _acordar.set()


def _loop():
    ultima_limpeza = time.time()
    while True:
        try:
            varrer()
        except Exception as e:
            with _estado_lock:
                _estado["erros"] += 1
            logger.error(f"Erro na varredura: {e}")
        backup.backup_se_necessario()              # 1 cópia por dia do banco (data/backups)
        if time.time() - ultima_limpeza > 86400:   # limpeza diária do histórico
            try:
                n = limpar_historico_antigo(dias=HISTORICO_RETENCAO_DIAS)
                logger.info(f"Limpeza do histórico: {n} registros removidos")
                limpar_auditoria_antiga(dias=365)
            except Exception as e:
                logger.error(f"Erro na limpeza do histórico: {e}")
            ultima_limpeza = time.time()
        _acordar.wait(POLL_INTERVAL_SEGUNDOS)
        _acordar.clear()


def iniciar():
    """Inicia a thread de varredura (idempotente)."""
    global _thread
    if _thread is not None and _thread.is_alive():
        return
    _thread = threading.Thread(target=_loop, name="poller", daemon=True)
    _thread.start()
    logger.info(f"Poller iniciado (a cada {POLL_INTERVAL_SEGUNDOS}s)")


def consultar_uma(impressora):
    """Consulta uma impressora agora (rota /impressoras/<ip>/status)."""
    r = consultar_impressora(impressora)
    _pos_processar([r])
    return r

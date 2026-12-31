"""
modules/scanner.py — Varredura SNMP/TCP das impressoras.

Este módulo só FALA COM A REDE: não grava histórico, não envia alertas.
(Os pedaços independentes ficam em modules/descoberta.py — limpeza de modelo/MAC/série —
e modules/sonda_tcp.py — teste de portas TCP.)
Isso (feito por modules/poller.py) permite gravar tudo em lote, numa única
transação, em vez de abrir várias conexões SQLite por impressora.
"""
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from config import (OID_SYS_NAME, OID_SYS_DESCR, OID_SERIAL, OID_MAC, OID_MAC_ALT,
                    OID_HR_DEVICE_DESCR, OID_PRT_NAME, OID_RICOH_SERIAL, SNMP_MAX_WORKERS, OID_CONTADOR,
                    CONTADORES_DETALHE, CONTADORES_POR_MODELO)
# Estes nomes continuam acessíveis como modules.scanner.<nome> (testes e outros módulos usam).
from modules.descoberta import (            # noqa: F401
    _formatar_mac, _texto, _limpar_modelo, escolher_modelo, _respondeu,
    _mac_valido, escolher_mac, _serial_valido,
)
from modules.sonda_tcp import PORTAS_ETIQUETA, tcp_alguma_porta_aberta as _tcp_alguma_porta_aberta  # noqa: F401
from snmp_raw import snmp_get_many, snmp_get
from modules.toner import (
    detectar_fabricante, cor_por_pct,
    ler_toner_padrao, ler_toner_brother,
    ler_toner_ricoh, ler_toner_epson,
)

logger = logging.getLogger("monitor_toner.scanner")

# Timeouts. Em rede local 2 s já é muito; impressora que já estava offline
# na varredura anterior é testada com 1 s e sem retry, para não atrasar tudo.
TIMEOUT_PROBE   = 2
TIMEOUT_OFFLINE = 1

# IDs de impressoras que ficaram offline na última varredura.
_offline_ids: set = set()
_offline_lock = threading.Lock()


# Impressoras térmicas: a consulta SNMP de cadastro só é repetida a cada 1 h — se a
# impressora não fala SNMP, não vale gastar um timeout em toda varredura.
_DESCOBERTA_INTERVALO = 3600
_descoberta_ts: dict = {}
_descoberta_lock = threading.Lock()


def _descobrir_etiqueta(impressora, resultado):
    """
    Impressora de etiqueta: busca série/MAC por SNMP quando faltam. É "melhor
    esforço": depende de a impressora responder SNMP (Zebra, Elgin, Argox, TSC e Bixolon
    novas respondem; algumas antigas não). Sem resposta, os campos ficam em branco.
    O modelo NÃO é descoberto: ele só entra no cadastro quando a pessoa cria/escolhe (lista de modelos).
    """
    falta = {c: not resultado.get(c) for c in ("serial", "mac")}
    if not any(falta.values()):
        return
    imp_id = resultado["id"]
    agora = time.time()
    with _descoberta_lock:
        if agora - _descoberta_ts.get(imp_id, 0) < _DESCOBERTA_INTERVALO:
            return
        _descoberta_ts[imp_id] = agora
    oids = []
    if falta["serial"]: oids.append(OID_SERIAL)
    if falta["mac"]:    oids += [OID_MAC] + OID_MAC_ALT
    v = snmp_get_many(resultado["ip"], impressora.get("community") or "public", oids,
                      timeout=TIMEOUT_OFFLINE, retries=0)
    _aplicar_descobertas(resultado, v, falta)


_ricoh_ts: dict = {}          # id → última tentativa do nº de série Ricoh / último aviso de toner
_ricoh_lock = threading.Lock()


def _passou_intervalo(chave, segundos=3600):
    """True no máximo uma vez por `segundos` para cada chave (evita repetir consulta/aviso a cada varredura)."""
    agora = time.time()
    with _ricoh_lock:
        if agora - _ricoh_ts.get(chave, 0) < segundos:
            return False
        _ricoh_ts[chave] = agora
        return True


def _serial_ricoh(resultado, community, falta, modelo=None):
    """
    Ricoh não preenche o nº de série padrão (43.5.1.1.17): ele fica no ramo proprietário
    367.3.2.1.2.1.4.0. Só tenta se ainda falta o serial e a impressora é Ricoh; no máximo 1x/hora.
    """
    if not falta.get("serial") or resultado.get("serial"):
        return
    if detectar_fabricante(resultado.get("modelo") or modelo) != "ricoh":
        return
    if not _passou_intervalo(("serial", resultado["id"])):
        return
    s = _serial_valido(snmp_get(resultado["ip"], community, OID_RICOH_SERIAL, timeout=TIMEOUT_PROBE, retries=0))
    if s:
        resultado["serial"] = s
        resultado.setdefault("descobertos", {})["serial"] = s


def _aplicar_descobertas(resultado, v, falta):
    """Preenche o resultado e registra em resultado['descobertos'] o que é novo (vai para o banco).
    Só série e MAC. O modelo do SNMP não é gravado nem entra na lista de modelos (ver _modelo_do_snmp)."""
    novos = {}
    if falta.get("serial"):
        s = _serial_valido(v.get(OID_SERIAL))
        if s: novos["serial"] = s
    if falta.get("mac"):
        mac = escolher_mac(v)
        if mac: novos["mac"] = mac
    for campo, valor in novos.items():
        resultado[campo] = valor
    if novos:
        resultado["descobertos"] = novos


def _modelo_do_snmp(v):
    """Modelo lido por SNMP, só para escolher o jeito de ler o toner (Epson, Brother, Ricoh...) quando o
    cadastro está sem modelo. Nunca é gravado: modelos novos só entram na lista pela tela Cadastrar."""
    return escolher_modelo(v) or ""


def _tabela_detalhe(fabricante, modelo):
    tabela = CONTADORES_DETALHE.get(fabricante)
    if tabela:
        return tabela
    m = (modelo or "").lower()
    return next((t for trecho, t in CONTADORES_POR_MODELO.items() if trecho in m), None)


def _contadores_detalhe(resultado, community, fabricante, modelo=None):
    """Impressão e cópias separadas (Ricoh, Brother e Samsung/HP têm OIDs próprios). Cada função soma seus OIDs
    (simples + duplex...); a função só vale se todos eles responderam. Relatórios/fax o painel calcula pelo total."""
    tabela = _tabela_detalhe(fabricante, modelo)
    if not tabela:                                  # sem OID confiável (Samsung M4070FR e genéricos): só o Total
        return
    oids = tabela["impressao"] + tabela["copias"]
    v = snmp_get_many(resultado["ip"], community, oids, timeout=TIMEOUT_PROBE, retries=0)
    for campo, destino in (("impressao", "contador_impressao"), ("copias", "contador_copias")):
        try:
            valores = [int(v.get(o)) for o in tabela[campo]]
        except (TypeError, ValueError):
            continue                       # faltou algum OID da soma (pacote perdido): melhor sem dado que uma soma parcial
        if any(n < 0 for n in valores):
            continue
        resultado[destino] = sum(valores)
    if tabela.get("descontar_copias") and resultado.get("contador_impressao") is not None:
        resultado["contador_impressao"] = max(0, resultado["contador_impressao"] - (resultado.get("contador_copias") or 0))


def _testar_tcp(ip, portas=PORTAS_ETIQUETA, timeout=1.0):
    """
    Conectividade da impressora de etiqueta.
    1. TCP nas portas comuns de impressão (em paralelo);
    2. fallback: SNMP sysName (Zebra/Argox costumam responder SNMP mesmo sem TCP).
    (O antigo teste "UDP porta 9" foi removido: não confirma que o host existe e
    retornava False antes de chegar ao fallback SNMP.)
    """
    if _tcp_alguma_porta_aberta(ip, portas, timeout):
        return True
    v = snmp_get_many(ip, "public", [OID_SYS_NAME, OID_SYS_DESCR], timeout=TIMEOUT_OFFLINE, retries=0)
    return _respondeu(v)


def _marcar(imp_id, offline):
    with _offline_lock:
        if offline:
            _offline_ids.add(imp_id)
        else:
            _offline_ids.discard(imp_id)


def _novo_resultado(impressora):
    ip = impressora.get("ip", "")
    return {
        "id":        impressora.get("id"),
        "nome":      impressora.get("nome", ip),
        "ip":        ip,
        "modelo":    impressora.get("modelo", ""),
        "tipo":      impressora.get("tipo", "toner") or "toner",
        "departamento": impressora.get("departamento", ""),
        "empresa":   impressora.get("empresa", ""),
        "serial":    impressora.get("serial") or None,
        "mac":       impressora.get("mac") or None,
        "status":    "offline",
        "percentual": None,
        "contador": None, "contador_impressao": None, "contador_copias": None,
        "nivel": None, "nivel_max": None,
        "tintas": None,
        "cor_status": "offline",
        "tempo_resposta": None,
        "sparkline": [],
        "ultima_atualizacao": datetime.now().strftime("%H:%M:%S"),
    }


def consultar_impressora(impressora):
    """Consulta UMA impressora e devolve o dict de resultado (sem efeitos no banco)."""
    resultado = _novo_resultado(impressora)
    ip        = resultado["ip"]
    community = impressora.get("community", "public")
    modelo    = resultado["modelo"]
    tipo      = resultado["tipo"]
    imp_id    = resultado["id"]

    t_inicio = time.monotonic()

    # ── Etiqueta: verifica apenas conectividade ───────
    if tipo == "etiqueta":
        online = _testar_tcp(ip)
        t_ms = round((time.monotonic() - t_inicio) * 1000)
        if online:
            resultado["status"]         = "online"
            resultado["cor_status"]     = "ok"
            resultado["tempo_resposta"] = t_ms
            try:
                _descobrir_etiqueta(impressora, resultado)
            except Exception as e:           # nunca derruba a varredura por causa disso
                logger.debug(f"Descoberta SNMP da etiqueta {ip} falhou: {e}")
        _marcar(imp_id, not online)
        return resultado

    # ── Toner/Tinta: via SNMP ─────────────────────────
    try:
        with _offline_lock:
            estava_offline = imp_id in _offline_ids

        # sysName + serial + MAC num único pacote (serial/MAC só se ainda não cadastrados)
        oids = [OID_SYS_NAME, OID_SYS_DESCR, OID_CONTADOR]       # sysDescr existe em todo agente SNMP: prova que respondeu
        falta = {c: not resultado[c] for c in ("modelo", "serial", "mac")}
        if falta["serial"]: oids.append(OID_SERIAL)
        if falta["mac"]:    oids += [OID_MAC] + OID_MAC_ALT
        if falta["modelo"]: oids += [OID_HR_DEVICE_DESCR, OID_PRT_NAME, OID_SYS_DESCR]

        if estava_offline:   # já estava fora do ar: teste rápido, sem retry
            v = snmp_get_many(ip, community, oids, timeout=TIMEOUT_OFFLINE, retries=0)
        else:
            v = snmp_get_many(ip, community, oids, timeout=TIMEOUT_PROBE, retries=1)

        t_ms = round((time.monotonic() - t_inicio) * 1000)
        resultado["tempo_resposta"] = t_ms

        if not _respondeu(v):
            _marcar(imp_id, True)
            return resultado

        _marcar(imp_id, False)
        resultado["status"] = "online"
        try:
            c = int(v.get(OID_CONTADOR))
            resultado["contador"] = c if c >= 0 else None
        except (TypeError, ValueError):
            pass

        _aplicar_descobertas(resultado, v, falta)
        modelo = resultado["modelo"] or _modelo_do_snmp(v)    # cadastro manda; o SNMP só ajuda a escolher o leitor
        _serial_ricoh(resultado, community, falta, modelo)

        fabricante = detectar_fabricante(modelo)
        if _tabela_detalhe(fabricante, modelo) and resultado.get("contador") is not None:
            try:
                _contadores_detalhe(resultado, community, fabricante, modelo)
            except Exception as e:                 # contador separado é um extra: nunca derruba a leitura do toner
                logger.debug(f"Contadores detalhados {ip} falharam: {e}")

        if fabricante == "epson":
            tintas = ler_toner_epson(ip, community)
            if tintas:
                resultado["tintas"]     = tintas
                resultado["percentual"] = min(t["pct"] for t in tintas)
                resultado["cor_status"] = cor_por_pct(resultado["percentual"])
                resultado["tipo_display"] = "tinta"
            else:
                resultado["cor_status"] = "sem_dados"

        elif fabricante == "brother":
            pct, nota = ler_toner_brother(ip, community)
            if pct is not None and nota != "nd":
                resultado["percentual"] = pct
                resultado["cor_status"] = cor_por_pct(pct)
            else:
                resultado["cor_status"] = "sem_dados"

        elif fabricante == "ricoh":
            pct, _ = ler_toner_ricoh(ip, community)
            if pct is None:
                pct, cur, mx = ler_toner_padrao(ip, community)
                resultado["nivel"] = cur; resultado["nivel_max"] = mx
            if pct is not None:
                resultado["percentual"] = pct
                resultado["cor_status"] = cor_por_pct(pct)
            else:
                resultado["cor_status"] = "sem_dados"
                if _passou_intervalo(("toner", imp_id)):
                    logger.warning(f"Ricoh {ip} online mas sem nível de toner legível; "
                                   f"rode: docker exec -i monitor-toner python3 diagnostico_snmp.py {ip}")

        else:
            pct, cur, mx = ler_toner_padrao(ip, community)
            if pct is None: pct, _ = ler_toner_ricoh(ip, community)
            if pct is None: pct, _ = ler_toner_brother(ip, community)
            if pct is not None:
                resultado["percentual"] = pct
                resultado["nivel"] = cur; resultado["nivel_max"] = mx
                resultado["cor_status"] = cor_por_pct(pct)
            else:
                resultado["cor_status"] = "sem_dados"

    except Exception as e:
        resultado["erro"] = str(e)

    return resultado


def _resultado_falha(imp):
    r = _novo_resultado(imp)
    r["ultima_atualizacao"] = datetime.now().strftime("%H:%M:%S")
    return r


def consultar_todas(impressoras):
    """Consulta todas em paralelo (SNMP_MAX_WORKERS threads) e ordena por urgência."""
    resultados = []
    with ThreadPoolExecutor(max_workers=SNMP_MAX_WORKERS) as ex:
        futures = {ex.submit(consultar_impressora, imp): imp for imp in impressoras}
        for f in as_completed(futures):
            try:
                resultados.append(f.result())
            except Exception:
                resultados.append(_resultado_falha(futures[f]))
    ordem = {"critico": 0, "baixo": 1, "medio": 2, "ok": 3, "sem_dados": 4, "offline": 5}
    resultados.sort(key=lambda x: (
        ordem.get(x["cor_status"], 9), x.get("empresa", ""), x.get("departamento", ""), x.get("nome", "")
    ))
    return resultados

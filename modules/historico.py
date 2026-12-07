"""
modules/historico.py — Gerenciamento do histórico de toner
"""
import threading
from datetime import datetime

from config import HISTORICO_INTERVALO_MIN
from database import (
    salvar_historico_lote, buscar_historico, buscar_sparklines, ultimo_historico,
)

# Última leitura gravada por impressora: {id: (percentual, status, datetime)}.
# Evita consultar o banco a cada varredura só para decidir se vale gravar.
_ultimo: dict = {}
_ultimo_lock = threading.Lock()


def _ts(valor):
    try:
        return datetime.fromisoformat(str(valor).replace(" ", "T"))
    except (ValueError, TypeError):
        return None


def _deve_gravar(imp_id, percentual, status, agora):
    """
    Só grava quando algo mudou (nível ou status) ou quando já faz
    HISTORICO_INTERVALO_MIN minutos desde a última gravação.
    """
    if HISTORICO_INTERVALO_MIN <= 0:
        return True
    with _ultimo_lock:
        ultimo = _ultimo.get(imp_id)
    if ultimo is None:  # primeira vez desde que o app subiu: olha o banco
        row = ultimo_historico(imp_id)
        if row is None:
            return True
        ultimo = (row["percentual"], row["status"], _ts(row["registrado_em"]))
        with _ultimo_lock:
            _ultimo[imp_id] = ultimo
    pct0, st0, quando = ultimo
    if percentual != pct0 or status != st0 or quando is None:
        return True
    return (agora - quando).total_seconds() >= HISTORICO_INTERVALO_MIN * 60


def registrar_lote(resultados):
    """
    Grava o histórico de uma varredura inteira numa única transação.
    resultados: dicts de modules/scanner.consultar_impressora.
    """
    agora = datetime.now()
    linhas, marcar = [], []
    for r in resultados:
        imp_id = r.get("id")
        if not imp_id:
            continue
        pct, status = r.get("percentual"), r.get("status")
        if _deve_gravar(imp_id, pct, status, agora):
            linhas.append((imp_id, pct, status, r.get("tempo_resposta")))
            marcar.append((imp_id, pct, status))
    if not linhas:
        return 0
    salvar_historico_lote(linhas)
    with _ultimo_lock:
        for imp_id, pct, status in marcar:
            _ultimo[imp_id] = (pct, status, agora)
    return len(linhas)


def registrar_leitura(impressora_id, percentual, status, tempo_resposta=None):
    """Compatibilidade: grava (com a mesma regra de economia) uma leitura isolada."""
    return registrar_lote([{
        "id": impressora_id, "percentual": percentual,
        "status": status, "tempo_resposta": tempo_resposta,
    }])


def obter_sparklines(ids, limite=48):
    """{id: [percentuais]} para os cards, com uma única conexão ao banco."""
    return buscar_sparklines(ids, limite=limite)


def obter_historico_card(impressora_id):
    """Percentuais das últimas 48 leituras (sparkline do card)."""
    return buscar_sparklines([impressora_id]).get(impressora_id, [])


def obter_historico_completo(impressora_id, dias=30):
    """Histórico completo para o gráfico detalhado (mais novo primeiro)."""
    return buscar_historico(impressora_id, dias=dias, limite=500)


def calcular_previsao_fim(historico, limite_pct=5):
    """
    Estima em quantos dias o toner chega a `limite_pct`%.

    Regressão linear de nível x TEMPO REAL (horas). Correções em relação à
    versão anterior:
      * a lista chega do banco do mais novo para o mais antigo; agora é
        ordenada por data (antes a ordem invertida fazia o consumo parecer
        "toner subindo" e a previsão quase sempre virava None);
      * o eixo X é o tempo, não o índice da leitura (leituras são irregulares);
      * leituras anteriores à última troca de toner (nível que sobe) são
        descartadas, senão a troca quebra a tendência.
    Retorna dias (int) ou None se não der para estimar.
    """
    pontos = []
    for h in historico or []:
        p, dt = h.get("percentual"), _ts(h.get("registrado_em"))
        if p is None or p < 0 or dt is None:
            continue
        pontos.append((dt, p))
    pontos.sort(key=lambda x: x[0])

    # Só vale a tendência desde a última troca (nível subiu mais de 5 pontos)
    inicio = 0
    for i in range(1, len(pontos)):
        if pontos[i][1] > pontos[i - 1][1] + 5:
            inicio = i
    pontos = pontos[inicio:]
    if len(pontos) < 3:
        return None

    t0 = pontos[0][0]
    xs = [(dt - t0).total_seconds() / 3600 for dt, _ in pontos]  # horas
    ys = [p for _, p in pontos]
    if xs[-1] - xs[0] < 6:      # menos de 6 h de dados: ruído demais
        return None

    n   = len(xs)
    sx, sy = sum(xs), sum(ys)
    sxy = sum(x * y for x, y in zip(xs, ys))
    sx2 = sum(x * x for x in xs)
    denom = n * sx2 - sx * sx
    if denom == 0:
        return None
    slope = (n * sxy - sx * sy) / denom      # pontos percentuais por hora
    if slope >= 0:
        return None                          # não está consumindo

    atual = ys[-1]
    if atual <= limite_pct:
        return 0
    dias = ((limite_pct - atual) / slope) / 24
    return round(dias) if dias <= 730 else None

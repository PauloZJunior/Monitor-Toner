"""
modules/metricas.py — Texto no formato Prometheus para o /metrics.

Serve para Grafana, Zabbix (modelo "HTTP agent"), Uptime Kuma etc. Só números;
nada de senha. Os rótulos por impressora (nome/IP) ficam atrás de autenticação.
"""
import re
import time

_STATUS = ("ok", "medio", "baixo", "critico", "offline", "sem_dados")


def _rot(v):
    """Escapa valor de rótulo (formato Prometheus)."""
    return re.sub(r'(["\\])', r"\\\1", str(v if v is not None else "")).replace("\n", " ")


def gerar(estat):
    """`estat` = poller.estatisticas(). Devolve o texto completo."""
    payload = estat.get("payload")
    linhas = []

    def metrica(nome, ajuda, tipo, valores):
        linhas.append(f"# HELP {nome} {ajuda}")
        linhas.append(f"# TYPE {nome} {tipo}")
        linhas.extend(valores)

    metrica("monitor_toner_poller_ativo", "1 se a thread de varredura está viva", "gauge",
            [f"monitor_toner_poller_ativo {1 if estat.get('poller_vivo') else 0}"])
    metrica("monitor_toner_varreduras_com_erro_total", "Varreduras que terminaram em erro", "counter",
            [f"monitor_toner_varreduras_com_erro_total {estat.get('erros', 0)}"])
    ts = estat.get("ts") or 0
    metrica("monitor_toner_ultima_varredura_timestamp_seconds", "Quando terminou a última varredura (epoch)", "gauge",
            [f"monitor_toner_ultima_varredura_timestamp_seconds {ts:.0f}"])
    metrica("monitor_toner_idade_varredura_seconds", "Segundos desde a última varredura", "gauge",
            [f"monitor_toner_idade_varredura_seconds {(time.time() - ts) if ts else -1:.0f}"])
    metrica("monitor_toner_duracao_varredura_seconds", "Duração da última varredura", "gauge",
            [f"monitor_toner_duracao_varredura_seconds {estat.get('duracao', 0):.2f}"])

    if payload:
        r = payload.get("resumo", {})
        metrica("monitor_toner_impressoras", "Impressoras por situação", "gauge", [
            f'monitor_toner_impressoras{{situacao="total"}} {r.get("total", 0)}',
            f'monitor_toner_impressoras{{situacao="online"}} {r.get("online", 0)}',
            f'monitor_toner_impressoras{{situacao="offline"}} {r.get("offline", 0)}',
            f'monitor_toner_impressoras{{situacao="critico"}} {r.get("criticas", 0)}',
            f'monitor_toner_impressoras{{situacao="baixo"}} {r.get("baixas", 0)}',
        ])
        imps = payload.get("impressoras", [])
        metrica("monitor_toner_nivel_percentual", "Nível de toner (0-100) por impressora", "gauge", [
            f'monitor_toner_nivel_percentual{{impressora="{_rot(d.get("nome"))}",ip="{_rot(d.get("ip"))}"}} {d["percentual"]}'
            for d in imps if d.get("percentual") is not None])
        metrica("monitor_toner_online", "1 se a impressora respondeu na última varredura", "gauge", [
            f'monitor_toner_online{{impressora="{_rot(d.get("nome"))}",ip="{_rot(d.get("ip"))}"}} {1 if d.get("status") == "online" else 0}'
            for d in imps])
        metrica("monitor_toner_situacao", "1 na situação atual de cada impressora", "gauge", [
            f'monitor_toner_situacao{{impressora="{_rot(d.get("nome"))}",ip="{_rot(d.get("ip"))}",situacao="{s}"}} '
            f'{1 if (d.get("cor_status") or "offline") == s else 0}'
            for d in imps for s in _STATUS])
    return "\n".join(linhas) + "\n"

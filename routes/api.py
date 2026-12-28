"""
routes/api.py — Endpoints de monitoramento
A varredura SNMP em si fica em modules/scanner.py e roda em segundo plano
(modules/poller.py); aqui só se LÊ o último resultado.
"""
import io, csv, sys, time, threading, logging
from flask import Blueprint, jsonify, Response, request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from database import listar_impressoras, buscar_por_ip
from modules.wake import despertar_impressora
from modules import poller
from config import POLL_INTERVAL_SEGUNDOS
from routes.auth import requer_papel

logger = logging.getLogger("monitor_toner.api")

# "Despertar" abre conexões em TODAS as impressoras: limitamos a 1 execução
# a cada 30 s (protege a rede contra cliques repetidos).
_DESPERTAR_INTERVALO = 30
_despertar_lock = threading.Lock()
_despertar_ultimo = 0.0

api_bp = Blueprint("api", __name__, url_prefix="/api")


# ── ROTAS ─────────────────────────────────────────────

@api_bp.route("/debug")
def debug():
    """
    Endpoint de diagnóstico — acessível apenas a partir do próprio servidor.
    Retorna 403 para acessos externos.
    """
    allowed = {"127.0.0.1", "::1", "localhost"}
    client_ip = request.remote_addr or ""
    if client_ip not in allowed:
        return jsonify({"erro": "Acesso negado"}), 403

    resultado = {"status": "ok", "python": sys.version,
                 "db_ok": False, "impressoras_count": 0, "erros": []}
    try:
        imps = listar_impressoras(apenas_ativas=False)
        resultado["db_ok"] = True
        resultado["impressoras_count"] = len(imps)
    except Exception as e:
        resultado["erros"].append(f"DB: {e}")
    return jsonify(resultado)

@api_bp.route("/impressoras")
@requer_papel("visualizador")      # o "atualizar" (forcar=1) já é limitado: reaproveita varreduras com menos de FORCAR_MIN_SEGUNDOS
def get_impressoras():
    forcar = request.args.get("forcar") in ("1", "true", "yes")
    try:
        payload, idade = poller.obter_payload(forcar=forcar)
    except Exception:
        logger.exception("Erro ao consultar impressoras")
        return jsonify({"erro": "Erro ao consultar impressoras", "impressoras": [], "resumo": {}}), 500
    if payload is None:
        return jsonify({"erro": "Varredura ainda não concluída", "impressoras": [], "resumo": {}}), 503
    return jsonify({**payload,
                    "idade_segundos": int(idade),
                    "intervalo_varredura": POLL_INTERVAL_SEGUNDOS})


@api_bp.route("/impressoras/<ip>/status")
@requer_papel("editor")          # dispara uma consulta SNMP + gravação no histórico a cada chamada
def get_status_impressora(ip):
    imp = buscar_por_ip(ip)
    if not imp:
        return jsonify({"erro":"Não encontrada"}), 404
    return jsonify(poller.consultar_uma(imp))


@api_bp.route("/despertar", methods=["POST"])
@requer_papel("editor")
def despertar_todas():
    global _despertar_ultimo
    with _despertar_lock:
        espera = _DESPERTAR_INTERVALO - (time.time() - _despertar_ultimo)
        if espera > 0:
            return jsonify({"erro": f"Aguarde {int(espera) + 1}s para despertar novamente"}), 429
        _despertar_ultimo = time.time()
    impressoras = listar_impressoras(apenas_ativas=True)
    resultados  = []
    with ThreadPoolExecutor(max_workers=20) as ex:
        futures = {ex.submit(despertar_impressora, imp): imp for imp in impressoras}
        for f in as_completed(futures):
            try: resultados.append(f.result())
            except:
                imp = futures[f]
                resultados.append({"ip":imp.get("ip"),"nome":imp.get("nome",""),"acordou":False})
    acordaram = sum(1 for r in resultados if r["acordou"])
    return jsonify({"total":len(resultados),"acordaram":acordaram,
                    "falhas":len(resultados)-acordaram,"detalhes":resultados})


def _celula_csv(valor):
    """
    Texto que começa com = + - @ (ou tab/CR) vira FÓRMULA no Excel. Modelo e série agora vêm
    da própria impressora (SNMP), então não dá para confiar neles: um apóstrofo na frente
    faz o Excel tratar como texto.
    """
    if isinstance(valor, str) and valor[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + valor
    return valor


@api_bp.route("/exportar/csv")
@requer_papel("visualizador")
def exportar_csv():
    """
    Exporta o status das impressoras em CSV, a partir do último resultado da
    varredura (sem SNMP e sem uma query por impressora, como era antes).
    Se ainda não houve varredura, faz uma.
    """
    payload = poller.ultimo_payload()
    if payload is None:
        payload, _ = poller.obter_payload()
    dados = sorted(
        (payload or {}).get("impressoras", []),
        key=lambda x: (x.get("empresa",""), x.get("departamento",""), x.get("nome","")),
    )

    # ?ids=1,2,3 -> só essas impressoras (o painel manda as que estão na tela com os filtros)
    ids = request.args.get("ids")
    if ids is not None:
        permitidos = {int(x) for x in ids.split(",")[:5000] if x.strip().isdigit()}
        dados = [d for d in dados if d.get("id") in permitidos]

    output = io.StringIO()
    writer = csv.writer(output, delimiter=";")
    writer.writerow(["Nome","IP","Modelo","Tipo","Departamento","Empresa",
                     "Status","Toner (%)","Tempo Resp. (ms)","Últ. Atualização"])
    for d in dados:
        pct = d.get("percentual")
        writer.writerow([_celula_csv(c) for c in (
            d.get("nome",""), d.get("ip",""), d.get("modelo",""),
            d.get("tipo","toner"), d.get("departamento",""), d.get("empresa",""),
            d.get("status",""), "" if pct is None else pct,
            "" if d.get("tempo_resposta") is None else d["tempo_resposta"],
            d.get("ultima_atualizacao",""),
        )])

    nome_arquivo = f"monitor_toner_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    return Response(
        "\ufeff" + output.getvalue(),  # BOM para Excel abrir com acentos
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={nome_arquivo}"}
    )

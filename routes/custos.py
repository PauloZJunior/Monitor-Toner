"""
routes/custos.py — Páginas impressas e custo por empresa, departamento, modelo ou impressora
Blueprint: /custos

GET    /custos/relatorio       ?de=&ate=&empresa=&departamento=&modelo=&agrupar=&ordenar=(nome|paginas|custo)   → editor ou admin
GET    /custos/relatorio.csv   (mesmos filtros)                                    → editor ou admin
GET    /custos/precos          → preços por página e as datas de início             → editor ou admin
POST   /custos/precos          → {modelo ('' = padrão), valor, desde}              → só administrador
DELETE /custos/precos/<id>                                                         → só administrador
"""
import csv
import io
import re
from datetime import date, datetime
from flask import Blueprint, Response, jsonify, request
import database
from modules.custos import relatorio
from routes.auth import auditar, requer_papel

custos_bp = Blueprint("custos", __name__, url_prefix="/custos")

_ROTULO_AGRUPAR = {"empresa": "Empresa", "departamento": "Departamento", "modelo": "Modelo", "impressora": "Impressora"}


def _filtros():
    a = request.args
    return dict(de=a.get("de"), ate=a.get("ate"), empresa=a.get("empresa") or None,
                departamento=a.get("departamento") or None, modelo=a.get("modelo") or None,
                agrupar=a.get("agrupar", "empresa"), ordenar=a.get("ordenar", "nome"))


def _so_etiqueta(campo):
    """Valores (empresa, departamento ou modelo) usados apenas por impressoras de etiqueta: não entram nos filtros de custos."""
    imps = database.listar_impressoras(apenas_ativas=False)
    em_a4 = {i.get(campo) for i in imps if i.get("tipo") != "etiqueta"}
    return {i.get(campo) for i in imps if i.get("tipo") == "etiqueta"} - em_a4


@custos_bp.route("/filtros")
@requer_papel("editor")
def listar_filtros():
    """Listas dos filtros do relatório, sem o que só existe em impressoras de etiqueta (elas não entram nos custos)."""
    saida = {}
    for tipo, campo in (("empresas", "empresa"), ("departamentos", "departamento"), ("modelos", "modelo")):
        fora = _so_etiqueta(campo)
        saida[tipo] = [i["nome"] for i in database.listar_itens(tipo) if i["nome"] not in fora]
    return jsonify(saida)


def _reais(v):
    return "R$ " + f"{v:.4f}".replace(".", ",")


@custos_bp.route("/relatorio")
@requer_papel("editor")
def ver_relatorio():
    return jsonify(relatorio(**_filtros()))


def _celula(v):
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def _br(n, casas=2):
    return f"{n:.{casas}f}".replace(".", ",")


@custos_bp.route("/relatorio.csv")
@requer_papel("editor")
def baixar_csv():
    r = relatorio(**_filtros())
    saida = io.StringIO()
    w = csv.writer(saida, delimiter=";")
    por_impressora = r["agrupar"] == "impressora"          # cada linha é 1 impressora: a coluna "Impressoras" não diz nada
    def linha(grupo, n, impr, cop, rel, pag, cont, custo, pct):
        cols = [grupo] + ([] if por_impressora else [n]) + [impr, cop, rel, pag, cont, custo, pct]
        return cols
    w.writerow(linha(_ROTULO_AGRUPAR[r["agrupar"]], "Impressoras", "Impressão", "Cópias", "Relatórios", "Total de páginas",
                     "Contador total", "Custo (R$)", "% do custo"))
    for l in r["linhas"]:
        w.writerow(linha(_celula(l["grupo"]), l["impressoras"], l["impressao"], l["copias"], l["relatorios"], l["paginas"],
                         l["contador"], _br(l["custo"]), _br(l["pct_custo"], 1)))
    t = r["total"]
    w.writerow(linha("TOTAL", t["impressoras"], t["impressao"], t["copias"], t["relatorios"], t["paginas"], t["contador"],
                     _br(t["custo"]), ""))
    nome = f"custos_{r['de']}_a_{r['ate']}.csv"
    return Response("\ufeff" + saida.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename={nome}"})


@custos_bp.route("/precos")
@requer_papel("editor")
def listar_precos():
    return jsonify({"precos": database.listar_precos(), "hoje": date.today().isoformat()})


@custos_bp.route("/precos", methods=["POST"])
@requer_papel("admin")
def definir_preco():
    d = request.get_json(silent=True) or {}
    modelo = d.get("modelo", "")
    valor = d.get("valor")
    desde = d.get("desde") or date.today().isoformat()
    if not isinstance(modelo, str):
        return jsonify({"erro": "Modelo inválido"}), 400
    modelo = modelo.strip()
    if modelo and not database.item_existe("modelos", modelo):
        return jsonify({"erro": "Esse modelo não está na lista de Modelos"}), 400
    if isinstance(valor, str):
        valor = valor.strip().replace(",", ".")
        if not re.fullmatch(r"\d+(\.\d{1,4})?", valor):
            return jsonify({"erro": "Valor inválido. Use números, por exemplo 0,045"}), 400
        valor = float(valor)
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not (0 <= valor <= 1000):
        return jsonify({"erro": "Valor inválido. Use números, por exemplo 0,045"}), 400
    try:
        desde = datetime.strptime(str(desde), "%Y-%m-%d").date().isoformat()
    except ValueError:
        return jsonify({"erro": "Data de início inválida"}), 400
    if modelo:
        modelo = database.nome_canonico("modelos", modelo)
    id_ = database.criar_preco(modelo, valor, desde)
    auditar("preco_definido", modelo or "padrão (todos os modelos)", f"{_reais(valor)}/página a partir de {desde}")
    return jsonify({"sucesso": True, "id": id_}), 201


@custos_bp.route("/precos/<int:id_>", methods=["DELETE"])
@requer_papel("admin")
def remover_preco(id_):
    p = database.buscar_preco(id_)
    if not p:
        return jsonify({"erro": "Preço não encontrado"}), 404
    database.excluir_preco(id_)
    auditar("preco_removido", p["modelo"] or "padrão (todos os modelos)", f"{_reais(p['valor'])}/página de {p['desde']}")
    return jsonify({"sucesso": True})

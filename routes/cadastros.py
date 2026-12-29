"""
routes/cadastros.py — Listas de Empresas, Departamentos e Modelos
Blueprint: /gerenciar/cadastros

GET    /gerenciar/cadastros/<tipo>              → itens da lista, com quantas impressoras usam cada um
POST   /gerenciar/cadastros/<tipo>              → {"nome": ...} adiciona
PUT    /gerenciar/cadastros/<tipo>/<id>         → {"nome": ...} renomeia (as impressoras acompanham)
DELETE /gerenciar/cadastros/<tipo>/<id>         → exclui; se há impressoras usando, pede ?forcar=1
<tipo> = empresas | departamentos | modelos. Tudo exige o papel editor (ou admin).
"""
import logging
from flask import Blueprint, jsonify, request
from database import (
    TIPOS, CadastroErro, ItemDuplicado, ItemEmUso,
    listar_itens, criar_item, renomear_item, excluir_item,
)
from routes.auth import auditar, requer_papel
from modules.poller import invalidar

logger = logging.getLogger("monitor_toner.cadastros")

cadastros_bp = Blueprint("cadastros", __name__, url_prefix="/gerenciar/cadastros")


def _nome_atual(tipo, id_):
    return next((i["nome"] for i in listar_itens(tipo) if i["id"] == id_), "")


def _nome():
    dados = request.get_json(silent=True) or {}
    return dados.get("nome", "")


@cadastros_bp.errorhandler(CadastroErro)
def _erro_de_cadastro(e):
    if isinstance(e, ItemEmUso):
        return jsonify({"erro": str(e), "em_uso": e.n}), 409
    return jsonify({"erro": str(e)}), 409 if isinstance(e, ItemDuplicado) else 400


@cadastros_bp.route("/<tipo>")
@requer_papel("editor")
def listar(tipo):
    if tipo not in TIPOS:
        return jsonify({"erro": "Tipo de cadastro desconhecido"}), 404
    return jsonify({"itens": listar_itens(tipo)})


@cadastros_bp.route("/<tipo>", methods=["POST"])
@requer_papel("editor")
def criar(tipo):
    if tipo not in TIPOS:
        return jsonify({"erro": "Tipo de cadastro desconhecido"}), 404
    item = criar_item(tipo, _nome())
    auditar("cadastro_criado", item["nome"], TIPOS[tipo][2])
    return jsonify({"sucesso": True, **item}), 201


@cadastros_bp.route("/<tipo>/<int:id_>", methods=["PUT"])
@requer_papel("editor")
def renomear(tipo, id_):
    if tipo not in TIPOS:
        return jsonify({"erro": "Tipo de cadastro desconhecido"}), 404
    antigo = _nome_atual(tipo, id_)
    item = renomear_item(tipo, id_, _nome())
    auditar("cadastro_renomeado", item["nome"], f"{TIPOS[tipo][2]}: {antigo} → {item['nome']}")
    invalidar()                      # os cartões mostram o nome: atualiza já
    return jsonify({"sucesso": True, **item})


@cadastros_bp.route("/<tipo>/<int:id_>", methods=["DELETE"])
@requer_papel("editor")
def excluir(tipo, id_):
    if tipo not in TIPOS:
        return jsonify({"erro": "Tipo de cadastro desconhecido"}), 404
    nome = _nome_atual(tipo, id_)
    afetadas = excluir_item(tipo, id_, forcar=request.args.get("forcar") in ("1", "true"))
    auditar("cadastro_excluido", nome, f"{TIPOS[tipo][2]}" + (f"; {afetadas} impressora(s) ficaram sem valor" if afetadas else ""))
    invalidar()
    return jsonify({"sucesso": True, "impressoras_afetadas": afetadas})

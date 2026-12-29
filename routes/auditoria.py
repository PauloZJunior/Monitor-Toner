"""
routes/auditoria.py — Quem fez o quê (só administrador)
Blueprint: /auditoria

GET /auditoria?pagina=&limite=&usuario=&acao=&de=&ate=&q=
"""
from datetime import datetime
from flask import Blueprint, jsonify, request
import database
from routes.auth import requer_papel

auditoria_bp = Blueprint("auditoria", __name__, url_prefix="/auditoria")


def _data(txt):
    try:
        return datetime.strptime(txt, "%Y-%m-%d").date().isoformat() if txt else None
    except ValueError:
        return None


def _inteiro(txt, padrao):
    try:
        return int(txt)
    except (TypeError, ValueError):
        return padrao


@auditoria_bp.route("")
@requer_papel("admin")
def listar():
    a = request.args
    limite = max(1, min(_inteiro(a.get("limite"), 50), 200))
    pagina = max(1, _inteiro(a.get("pagina"), 1))
    itens, total, usuarios, acoes = database.listar_auditoria(
        limite=limite, pagina=pagina, usuario=a.get("usuario") or None, acao=a.get("acao") or None,
        de=_data(a.get("de")), ate=_data(a.get("ate")), busca=(a.get("q") or "").strip()[:100] or None)
    return jsonify({"itens": itens, "total": total, "pagina": pagina, "limite": limite,
                    "paginas": max(1, -(-total // limite)), "usuarios": usuarios, "acoes": acoes})

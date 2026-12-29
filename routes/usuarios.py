"""
routes/usuarios.py — Administração de usuários e permissões (só administrador)
Blueprint: /usuarios

GET    /usuarios                 → lista
POST   /usuarios                 → cria  { usuario, nome, senha, papel }
PUT    /usuarios/<id>            → muda  { nome?, papel?, ativo? }   (ativo=false bloqueia)
POST   /usuarios/<id>/senha      → redefine a senha { senha }   (derruba as sessões dele)
DELETE /usuarios/<id>            → exclui

Proteções: ninguém bloqueia, exclui ou muda o papel de si mesmo (evita se trancar para fora), e o
banco recusa qualquer operação que deixe o sistema sem administrador ativo.
"""
import logging
import re
from flask import Blueprint, jsonify, request
import database
from database import UsuarioErro
from routes.auth import auditar, requer_papel, usuario_atual, validar_senha_nova, gerar_hash

logger = logging.getLogger("monitor_toner.usuarios")

usuarios_bp = Blueprint("usuarios", __name__, url_prefix="/usuarios")

_NOME_VALIDO = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")
_DESCRICAO_DOS_PAPEIS = {
    "visualizador": "Só vê o painel, o histórico e exporta CSV",
    "editor":       "Visualizador + cadastra, edita e exclui impressoras e despertar",
    "admin":        "Editor + alertas e webhook, usuários e permissões",
}


def _quem():
    return usuario_atual()["usuario"]


def _erro(msg, codigo=400):
    return jsonify({"erro": msg}), codigo


def _texto(dados, campo, padrao=""):
    v = dados.get(campo, padrao)
    return v if isinstance(v, str) else None


@usuarios_bp.route("")
@requer_papel("admin")
def listar():
    return jsonify({"usuarios": database.listar_usuarios(), "papeis": _DESCRICAO_DOS_PAPEIS,
                    "voce": usuario_atual()["id"]})


@usuarios_bp.route("", methods=["POST"])
@requer_papel("admin")
def criar():
    dados = request.get_json(silent=True) or {}
    nome_usuario, nome, senha, papel = (_texto(dados, "usuario"), _texto(dados, "nome"),
                                        _texto(dados, "senha"), _texto(dados, "papel", "visualizador"))
    if None in (nome_usuario, nome, senha, papel):
        return _erro("Dados inválidos")
    nome_usuario = nome_usuario.strip().lower()
    if not _NOME_VALIDO.match(nome_usuario):
        return _erro("Usuário: 3 a 32 caracteres, só letras minúsculas, números, ponto, hífen e _")
    if papel not in database.PAPEIS:
        return _erro("Papel inválido")
    msg = validar_senha_nova(senha)
    if msg:
        return _erro(msg)
    try:
        novo_id = database.criar_usuario(nome_usuario, gerar_hash(senha), papel, nome)
    except UsuarioErro as e:
        return _erro(str(e), 409)
    logger.info("Usuário %r criado por %r (papel=%s)", nome_usuario, _quem(), papel)
    auditar("usuario_criado", nome_usuario, f"papel: {papel}")
    return jsonify({"sucesso": True, "id": novo_id, "mensagem": "Usuário criado"}), 201


@usuarios_bp.route("/<int:id_>", methods=["PUT"])
@requer_papel("admin")
def atualizar(id_):
    dados = request.get_json(silent=True) or {}
    alvo = database.buscar_usuario_por_id(id_)
    if not alvo:
        return _erro("Usuário não encontrado", 404)

    nome = _texto(dados, "nome") if "nome" in dados else None
    papel = dados.get("papel") if "papel" in dados else None
    ativo = dados.get("ativo") if "ativo" in dados else None
    if ("nome" in dados and nome is None) or (papel is not None and papel not in database.PAPEIS) \
            or (ativo is not None and not isinstance(ativo, bool)):
        return _erro("Dados inválidos")
    if id_ == usuario_atual()["id"] and (
            (papel is not None and papel != alvo["papel"]) or ativo is False):
        return _erro("Você não pode mudar o próprio papel nem se bloquear. Peça a outro administrador.", 409)
    try:
        database.atualizar_usuario(id_, nome=nome, papel=papel, ativo=ativo)
    except UsuarioErro as e:
        return _erro(str(e), 409)
    logger.info("Usuário %r alterado por %r: %s", alvo["usuario"], _quem(),
                {k: v for k, v in (("nome", nome), ("papel", papel), ("ativo", ativo)) if v is not None})
    mudou = [f"{k}: {a} → {n}" for k, a, n in (("papel", alvo["papel"], papel), ("nome", alvo["nome"], nome),
             ("ativo", bool(alvo["ativo"]), ativo)) if n is not None and n != a]
    auditar("usuario_alterado", alvo["usuario"], "; ".join(mudou) or "sem mudanças")
    return jsonify({"sucesso": True, "mensagem": "Usuário atualizado"})


@usuarios_bp.route("/<int:id_>/senha", methods=["POST"])
@requer_papel("admin")
def redefinir_senha(id_):
    dados = request.get_json(silent=True) or {}
    senha = _texto(dados, "senha")
    alvo = database.buscar_usuario_por_id(id_)
    if not alvo:
        return _erro("Usuário não encontrado", 404)
    if id_ == usuario_atual()["id"]:
        return _erro("Para trocar a sua própria senha use \"Minha senha\"", 409)
    msg = validar_senha_nova(senha)
    if msg:
        return _erro(msg)
    database.definir_senha_usuario(id_, gerar_hash(senha))
    logger.info("Senha de %r redefinida por %r", alvo["usuario"], _quem())
    auditar("usuario_senha", alvo["usuario"], "senha redefinida por um administrador")
    return jsonify({"sucesso": True, "mensagem": "Senha redefinida. As sessões abertas desse usuário foram encerradas."})


@usuarios_bp.route("/<int:id_>", methods=["DELETE"])
@requer_papel("admin")
def excluir(id_):
    alvo = database.buscar_usuario_por_id(id_)
    if not alvo:
        return _erro("Usuário não encontrado", 404)
    if id_ == usuario_atual()["id"]:
        return _erro("Você não pode excluir a si mesmo", 409)
    try:
        database.excluir_usuario(id_)
    except UsuarioErro as e:
        return _erro(str(e), 409)
    logger.info("Usuário %r excluído por %r", alvo["usuario"], _quem())
    auditar("usuario_excluido", alvo["usuario"])
    return jsonify({"sucesso": True, "mensagem": "Usuário excluído"})

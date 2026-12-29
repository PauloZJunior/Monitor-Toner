"""
routes/auth.py — Login por usuário, papéis e permissões
Blueprint: /auth

Papéis (cada um inclui o anterior):
  visualizador → ver o painel, histórico e exportar CSV
  editor       → + cadastrar, editar e excluir impressoras e despertar
  admin        → + alertas/webhook, usuários e permissões

O papel e o bloqueio são lidos do banco a CADA pedido: bloquear, excluir ou rebaixar um usuário
vale na hora, mesmo que ele esteja com a sessão aberta.
"""
import logging
import threading
import time
import bcrypt
from datetime import datetime, timedelta
from functools import wraps
from flask import Blueprint, g, jsonify, request, session
from config import SESSION_LIFETIME_MINUTES
import database

logger = logging.getLogger("monitor_toner.auth")

# Controle simples de tentativas de login (em memória)
_tentativas_login: dict = {}  # {ip: [timestamp, ...]}
MAX_TENTATIVAS = 5
JANELA_SEGUNDOS = 300   # 5 minutos
DELAY_FALHA     = 1.5   # segundos de espera em cada falha
# O servidor tem poucas threads (gthread). Só algumas podem ficar "dormindo" no atraso ao mesmo
# tempo; as demais falhas respondem na hora (o limite de 5 tentativas por IP continua valendo).
_vagas_de_espera = threading.BoundedSemaphore(2)

TAMANHO_MIN_SENHA = 8
TAMANHO_MAX_SENHA = 72      # limite do bcrypt (bytes)

PAPEIS = database.PAPEIS
_NIVEL = {papel: i for i, papel in enumerate(PAPEIS)}

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


def auditar(acao, alvo="", detalhe="", usuario=None):
    """Anota no log de auditoria quem fez o quê. Nunca derruba a ação principal."""
    try:
        if usuario is None:
            u = usuario_atual()
            usuario = u["usuario"] if u else ""
        database.registrar_auditoria(usuario, acao, alvo, detalhe, request.remote_addr or "")
    except Exception:
        logger.exception("Não foi possível registrar a auditoria (%s)", acao)


def permissoes_do_papel(papel):
    """O que a interface pode mostrar. A checagem de verdade é sempre feita no servidor."""
    n = _NIVEL.get(papel, -1)
    return {
        "ver":                 n >= _NIVEL["visualizador"],
        "editar_impressoras":  n >= _NIVEL["editor"],
        "ver_custos":          n >= _NIVEL["editor"],
        "editar_precos":       n >= _NIVEL["admin"],
        "ver_auditoria":       n >= _NIVEL["admin"],
        "configurar_alertas":  n >= _NIVEL["admin"],
        "gerenciar_usuarios":  n >= _NIVEL["admin"],
    }


def validar_senha_nova(senha):
    """Devolve a mensagem de erro, ou None se a senha serve."""
    if not isinstance(senha, str) or len(senha) < TAMANHO_MIN_SENHA:
        return f"A senha precisa ter pelo menos {TAMANHO_MIN_SENHA} caracteres"
    if len(senha.encode("utf-8")) > TAMANHO_MAX_SENHA:
        return f"A senha pode ter no máximo {TAMANHO_MAX_SENHA} bytes"
    return None


def gerar_hash(senha):
    return bcrypt.hashpw(senha.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("ascii")


_HASH_FALSO = None


def _hash_falso():
    """Hash de mentira, só para gastar o mesmo tempo quando o usuário não existe."""
    global _HASH_FALSO
    if _HASH_FALSO is None:
        _HASH_FALSO = gerar_hash("senha-que-ninguem-usa")
    return _HASH_FALSO


# ─── SESSÃO / USUÁRIO ATUAL ──────────────────────────
def usuario_atual():
    """Usuário da sessão (dict sem o hash) ou None. Confere expiração, bloqueio e troca de senha."""
    if "usuario_atual" in g:
        return g.usuario_atual
    g.usuario_atual = _carregar_usuario_da_sessao()
    return g.usuario_atual


def _carregar_usuario_da_sessao():
    uid = session.get("uid")
    expira_em = session.get("expira_em")
    if not uid or not expira_em:
        return None
    try:
        if datetime.now() > datetime.fromisoformat(expira_em):
            session.clear()
            return None
    except Exception:
        return None
    u = database.buscar_usuario_por_id(uid)
    if not u or not u["ativo"] or u["versao_sessao"] != session.get("sv"):
        session.clear()
        return None
    return u


def _esta_autenticado():
    return usuario_atual() is not None


def papel_atual():
    u = usuario_atual()
    return u["papel"] if u else None


def tem_papel(minimo):
    p = papel_atual()
    return p is not None and _NIVEL[p] >= _NIVEL[minimo]


# ─── DECORATORS ──────────────────────────────────────
def requer_papel(minimo):
    """401 se não estiver logado; 403 se o papel for menor que o exigido."""
    assert minimo in _NIVEL

    def deco(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            u = usuario_atual()
            if u is None:
                return jsonify({"erro": "Autenticação necessária", "codigo": "NAO_AUTENTICADO"}), 401
            if _NIVEL[u["papel"]] < _NIVEL[minimo]:
                return jsonify({"erro": "Você não tem permissão para esta ação",
                                "codigo": "SEM_PERMISSAO", "papel_necessario": minimo}), 403
            return f(*args, **kwargs)
        return wrapper
    return deco


requer_autenticacao = requer_papel("visualizador")     # qualquer usuário logado


# ─── LOGIN ───────────────────────────────────────────
def _esperar_apos_falha():
    """Atraso anti-força-bruta, sem deixar o servidor inteiro preso dormindo."""
    if DELAY_FALHA <= 0 or not _vagas_de_espera.acquire(blocking=False):
        return
    try:
        time.sleep(DELAY_FALHA)
    finally:
        _vagas_de_espera.release()


def _limpar_ips_antigos(agora):
    """Esquece IPs cujas tentativas já saíram da janela (o dicionário não cresce para sempre)."""
    for ip in [i for i, ts in _tentativas_login.items()
               if not ts or agora - ts[-1] >= JANELA_SEGUNDOS]:
        _tentativas_login.pop(ip, None)


def _abrir_sessao(u):
    session.clear()                      # nunca reaproveita uma sessão anterior
    session["uid"] = u["id"]
    session["sv"] = u["versao_sessao"]
    session["expira_em"] = (datetime.now() + timedelta(minutes=SESSION_LIFETIME_MINUTES)).isoformat()
    session.permanent = True


def _dados_publicos(u):
    return {
        "usuario": u["usuario"], "nome": u["nome"] or u["usuario"], "papel": u["papel"],
        "permissoes": permissoes_do_papel(u["papel"]),
    }


@auth_bp.route("/login", methods=["POST"])
def login():
    """
    Body: { "usuario": "...", "senha": "..." }
    Limite: 5 falhas por IP a cada 5 minutos.
    """
    ip    = request.remote_addr or "unknown"
    agora = time.time()

    # Rate limiting — limpa tentativas antigas
    _limpar_ips_antigos(agora)
    tentativas = _tentativas_login.get(ip, [])
    tentativas = [t for t in tentativas if agora - t < JANELA_SEGUNDOS]

    if len(tentativas) >= MAX_TENTATIVAS:
        espera = int(JANELA_SEGUNDOS - (agora - tentativas[0]))
        return jsonify({
            "erro": f"Muitas tentativas. Aguarde {espera}s antes de tentar novamente."
        }), 429

    dados = request.get_json(silent=True) or {}
    nome_usuario = dados.get("usuario", "")
    senha = dados.get("senha", "")
    if not isinstance(nome_usuario, str) or not isinstance(senha, str):
        return jsonify({"erro": "Dados inválidos"}), 400
    nome_usuario = nome_usuario.strip().lower()

    if not nome_usuario or not senha:
        return jsonify({"erro": "Informe usuário e senha"}), 400

    u = database.buscar_usuario(nome_usuario)
    # Sempre confere um hash (o do usuário, ou um falso): o tempo de resposta não revela se o usuário existe
    hash_conferido = u["senha_hash"] if u else _hash_falso()
    try:
        senha_valida = bcrypt.checkpw(senha.encode("utf-8"), hash_conferido.encode("utf-8"))
    except Exception:
        logger.error("Hash de senha inválido para o usuário %r", nome_usuario)
        return jsonify({"erro": "Erro ao verificar credenciais"}), 500

    if not (u and senha_valida):
        tentativas.append(agora)
        _tentativas_login[ip] = tentativas
        _esperar_apos_falha()
        restantes = MAX_TENTATIVAS - len(tentativas)
        logger.warning("Login recusado: usuário=%r ip=%s", nome_usuario, ip)
        auditar("login_falha", nome_usuario[:64], "usuário ou senha incorretos", usuario=nome_usuario[:64])
        return jsonify({
            "erro": f"Usuário ou senha incorretos. {restantes} tentativa(s) restante(s)."
        }), 403

    if not u["ativo"]:
        # só quem acertou a senha descobre que está bloqueado
        logger.warning("Login de usuário bloqueado: %r ip=%s", nome_usuario, ip)
        return jsonify({"erro": "Usuário bloqueado. Procure um administrador."}), 403

    # Login OK — limpa tentativas do IP
    _tentativas_login.pop(ip, None)
    _abrir_sessao(u)
    database.registrar_login(u["id"])
    logger.info("Login: usuário=%r papel=%s ip=%s", u["usuario"], u["papel"], ip)
    auditar("login", u["usuario"], "", usuario=u["usuario"])

    return jsonify({
        "sucesso":      True,
        "mensagem":     "Autenticado com sucesso",
        "expira_em":    session["expira_em"],
        "validade_min": SESSION_LIFETIME_MINUTES,
        **_dados_publicos(u),
    })


@auth_bp.route("/logout", methods=["POST"])
def logout():
    """Encerra a sessão."""
    session.clear()
    return jsonify({"sucesso": True, "mensagem": "Sessão encerrada"})


@auth_bp.route("/status")
def status():
    """Quem está logado e o que pode fazer (usado pelo frontend para montar a tela)."""
    u = usuario_atual()
    if not u:
        return jsonify({"autenticado": False})
    return jsonify({"autenticado": True, "expira_em": session.get("expira_em"), **_dados_publicos(u)})


@auth_bp.route("/senha", methods=["POST"])
@requer_autenticacao
def trocar_minha_senha():
    """Body: { "atual": "...", "nova": "..." }. As outras sessões desse usuário caem."""
    u = usuario_atual()
    dados = request.get_json(silent=True) or {}
    atual, nova = dados.get("atual", ""), dados.get("nova", "")
    if not isinstance(atual, str) or not isinstance(nova, str) or not atual:
        return jsonify({"erro": "Informe a senha atual e a nova"}), 400
    completo = database.buscar_usuario_por_id(u["id"], com_hash=True)
    try:
        ok = bcrypt.checkpw(atual.encode("utf-8"), completo["senha_hash"].encode("utf-8"))
    except Exception:
        return jsonify({"erro": "Erro ao verificar credenciais"}), 500
    if not ok:
        _esperar_apos_falha()
        return jsonify({"erro": "Senha atual incorreta"}), 403
    erro = validar_senha_nova(nova)
    if erro:
        return jsonify({"erro": erro}), 400
    if nova == atual:
        return jsonify({"erro": "A nova senha precisa ser diferente da atual"}), 400
    versao = database.definir_senha_usuario(u["id"], gerar_hash(nova))
    session["sv"] = versao                 # esta sessão continua valendo; as demais caem
    logger.info("Senha trocada pelo próprio usuário: %r", u["usuario"])
    auditar("senha_propria", u["usuario"])
    return jsonify({"sucesso": True, "mensagem": "Senha alterada"})

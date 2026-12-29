"""
routes/notificacao.py — Endpoints de configuração de notificações
Blueprint: /notificacao
"""
from flask import Blueprint, jsonify, request
from database import get_config_notificacao, salvar_config_notificacao
from modules.notificacao import testar_email, testar_webhook, _obfuscar_senha, url_webhook_valida, webhook_destino_proibido
from routes.auth import auditar, requer_papel

notificacao_bp = Blueprint("notificacao", __name__, url_prefix="/notificacao")

CAMPOS_PERMITIDOS = [
    "email_ativo","email_smtp","email_porta","email_usuario",
    "email_senha","email_tls","email_destinos",
    "webhook_ativo","webhook_url","webhook_tipo",
    "nivel_alerta","intervalo_horas",
]


@notificacao_bp.route("/config")
@requer_papel("admin")
def get_config():
    cfg = get_config_notificacao()
    # Não expõe senha no GET
    cfg_safe = {k: ("***" if k == "email_senha" and v else v)
                for k, v in cfg.items()}
    return jsonify(cfg_safe)


@notificacao_bp.route("/config", methods=["POST"])
@requer_papel("admin")
def salvar_config():
    dados = request.get_json(silent=True) or {}
    # Filtra apenas campos permitidos
    configs = {k: v for k, v in dados.items() if k in CAMPOS_PERMITIDOS}
    if configs.get("webhook_url") and not url_webhook_valida(configs["webhook_url"]):
        return jsonify({"sucesso": False, "mensagem": "URL do webhook inválida — use http:// ou https://"}), 400
    if configs.get("webhook_url"):
        proibido = webhook_destino_proibido(configs["webhook_url"])
        if proibido:
            return jsonify({"sucesso": False, "mensagem": f"URL do webhook recusada: {proibido}"}), 400
    # Não sobrescreve senha se vier mascarada ou vazia
    if configs.get("email_senha") in ("***", "", None):
        configs.pop("email_senha", None)
    elif configs.get("email_senha"):
        # Ofusca a senha antes de salvar
        configs["email_senha"] = _obfuscar_senha(configs["email_senha"])
    antes = get_config_notificacao()
    salvar_config_notificacao(configs)
    # só os NOMES dos campos que mudaram: senha e URL do webhook não vão para o log
    mudou = sorted(k for k, v in configs.items() if str(antes.get(k, "")) != str(v) and k != "email_senha") \
        + (["email_senha"] if configs.get("email_senha") and configs["email_senha"] != antes.get("email_senha") else [])
    auditar("alertas_config", "alertas", "campos alterados: " + (", ".join(mudou) or "nenhum"))
    return jsonify({"sucesso": True, "mensagem": "Configurações salvas"})


@notificacao_bp.route("/testar/email", methods=["POST"])
@requer_papel("admin")
def testar_email_route():
    cfg = get_config_notificacao()
    # Permite sobrescrever com dados do body (para testar sem salvar)
    dados = request.get_json(silent=True) or {}
    cfg.update({k: v for k, v in dados.items() if k in CAMPOS_PERMITIDOS})
    ok, msg = testar_email(cfg)
    return jsonify({"sucesso": ok, "mensagem": msg})


@notificacao_bp.route("/testar/webhook", methods=["POST"])
@requer_papel("admin")
def testar_webhook_route():
    cfg = get_config_notificacao()
    dados = request.get_json(silent=True) or {}
    cfg.update({k: v for k, v in dados.items() if k in CAMPOS_PERMITIDOS})
    ok, msg = testar_webhook(cfg)
    return jsonify({"sucesso": ok, "mensagem": msg})

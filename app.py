"""
app.py — Ponto de entrada do Monitor de Toner
"""
import os
import re
import json
import hmac
import hashlib
import logging
from datetime import timedelta
from flask import Flask, send_from_directory, jsonify, request, Response
from flask_session import Session
from werkzeug.middleware.proxy_fix import ProxyFix

from config import SECRET_KEY, SESSION_LIFETIME_MINUTES, ADMIN_PASSWORD_HASH, ADMIN_USER
from database import (init_db, importar_json, limpar_historico_antigo, listar_impressoras,
                      contar_usuarios, criar_usuario)
from routes.api          import api_bp
from routes.crud         import crud_bp
from routes.cadastros    import cadastros_bp
from routes.custos       import custos_bp
from routes.auditoria    import auditoria_bp
from routes.auth         import auth_bp
from routes.historico    import historico_bp
from routes.notificacao  import notificacao_bp
from routes.auth         import tem_papel, usuario_atual
from routes.usuarios     import usuarios_bp

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
os.makedirs(DATA_DIR, exist_ok=True)

# ─── Logging ──────────────────────────────────────────────────────────────
# Um único formato, com hora, tanto no console quanto em data/app.log —
# antes disso era uma mistura de print() sem timestamp e logging sem
# basicConfig, o que dificultava investigar "o que aconteceu e quando".
class _JsonFormatter(logging.Formatter):
    """Uma linha JSON por log (LOG_FORMAT=json) — para Loki, ELK, Graylog etc."""
    def format(self, record):
        d = {"ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"), "nivel": record.levelname,
             "logger": record.name, "msg": record.getMessage()}
        if record.exc_info:
            d["erro"] = self.formatException(record.exc_info)
        return json.dumps(d, ensure_ascii=False)


_formatter = (_JsonFormatter() if os.environ.get("LOG_FORMAT", "text").lower() == "json" else
              logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s", "%Y-%m-%d %H:%M:%S"))
_handlers = [logging.FileHandler(os.path.join(DATA_DIR, "app.log"), encoding="utf-8"),
             logging.StreamHandler()]
for _h in _handlers:
    _h.setFormatter(_formatter)
logging.basicConfig(level=logging.INFO, handlers=_handlers)
logger = logging.getLogger("monitor_toner")

app = Flask(__name__, static_folder='static', static_url_path='/static')
app.secret_key = SECRET_KEY
app.json.ensure_ascii = False
app.permanent_session_lifetime = timedelta(minutes=SESSION_LIFETIME_MINUTES)

# ─── Confia no proxy reverso (Traefik) para IP real do cliente ──────────────
# Sem isso, request.remote_addr sempre mostra o IP do Traefik, quebrando o
# rate limit de login (routes/auth.py) e a checagem de localhost (/api/debug).
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

# ─── Configurar Sessões (Filesystem) ─────────────────────────────────────────
# Usar filesystem para evitar problemas de serialização com Redis
session_dir = os.path.join(DATA_DIR, "sessions")
os.makedirs(session_dir, exist_ok=True)
app.config['SESSION_TYPE'] = 'filesystem'
app.config['SESSION_FILE_DIR'] = session_dir
logger.info("Sessions: Filesystem (persistido em data/sessions)")

Session(app)

# Segurança de cookies de sessão
# HTTPS_ENABLED=true por padrão porque o docker-compose.yml já serve tudo
# atrás do Traefik com TLS. Só mude para "false" em ambiente local sem HTTPS.
_https_enabled = os.environ.get("HTTPS_ENABLED", "true").lower() == "true"
app.config.update(
    SESSION_COOKIE_HTTPONLY  = True,   # JS não acessa o cookie
    SESSION_COOKIE_SAMESITE  = 'Strict',  # Rejeita POST cross-origin
    SESSION_COOKIE_SECURE    = _https_enabled,
)

# ─── Headers de Segurança HTTP ────────────────────────────────────────────────
@app.after_request
def set_security_headers(response):
    """Adiciona headers de segurança HTTP"""
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "font-src 'self'; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'self'"
    )
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['X-XSS-Protection'] = '1; mode=block'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
    _cabecalho_cache(response)
    return response


# ─── Tudo exige login, exceto o que está nesta lista ──────────────────────────
# Rede de segurança: uma rota nova esquecida SEM decorator continua protegida (negado por padrão).
# O nível de cada rota (editor/admin) é definido no decorator dela.
_ENDPOINTS_PUBLICOS = {
    "index", "favicon", "healthz", "static",       # a página, que mostra a tela de login, e os arquivos dela
    "metrics",                                     # confere a própria credencial (token ou admin)
    "auth.login", "auth.logout", "auth.status",
    "api.debug",                                   # só responde a localhost
}


@app.before_request
def exigir_login():
    if request.endpoint is None or request.endpoint in _ENDPOINTS_PUBLICOS:
        return None
    if usuario_atual() is None:
        return jsonify({"erro": "Autenticação necessária", "codigo": "NAO_AUTENTICADO"}), 401
    return None


# ─── Cache dos arquivos estáticos ─────────────────────────────────────────────
# O index.html referencia cada /static/... com ?v=<hash do conteúdo>. Enquanto o
# arquivo não muda, a URL é a mesma e o navegador reaproveita do cache (1 ano);
# quando muda, o hash muda e ele baixa de novo — sem precisar de Ctrl+F5.
def _versao_dos_estaticos():
    h = hashlib.sha1()
    pasta = os.path.join(os.path.dirname(__file__), "static")
    for raiz, _dirs, arqs in sorted(os.walk(pasta)):
        for nome in sorted(arqs):
            caminho = os.path.join(raiz, nome)
            h.update(os.path.relpath(caminho, pasta).encode())
            with open(caminho, "rb") as f:
                h.update(f.read())
    # a página agora é montada de vários parciais: qualquer um que mude muda o hash
    pasta_tpl = os.path.join(os.path.dirname(__file__), "templates")
    for raiz, _dirs, arqs in sorted(os.walk(pasta_tpl)):
        for nome in sorted(arqs):
            caminho = os.path.join(raiz, nome)
            h.update(os.path.relpath(caminho, pasta_tpl).encode())
            with open(caminho, "rb") as f:
                h.update(f.read())
    return h.hexdigest()[:10]


def _cabecalho_cache(response):
    caminho = request.path
    if caminho.startswith("/static/") and response.status_code == 200:
        if request.args.get("v"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        elif caminho.startswith("/static/js/") and caminho.endswith(".js"):
            # Módulos ES importam uns aos outros SEM ?v=. Se ficassem em cache por 1 h, depois de uma
            # atualização o navegador poderia misturar um módulo velho com um novo. "no-cache" = confere
            # a cada carga (304 quando não mudou), então nunca fica desatualizado.
            response.headers["Cache-Control"] = "no-cache"
        elif caminho.startswith("/static/fonts/"):
            response.headers["Cache-Control"] = "public, max-age=2592000"       # 30 dias
        else:
            response.headers["Cache-Control"] = "public, max-age=3600"          # 1 hora
    elif caminho in ("/", "/healthz") or caminho.startswith(("/api/", "/gerenciar/", "/auth/", "/notificacao/", "/metrics")):
        response.headers.setdefault("Cache-Control", "no-store")

app.register_blueprint(api_bp)
app.register_blueprint(crud_bp)
app.register_blueprint(cadastros_bp)
app.register_blueprint(custos_bp)
app.register_blueprint(auditoria_bp)
app.register_blueprint(auth_bp)
app.register_blueprint(usuarios_bp)
app.register_blueprint(historico_bp)
app.register_blueprint(notificacao_bp)

# ─── Inicialização do banco de dados ───────────────────────────────────────────
def criar_admin_inicial():
    """Banco sem usuários: cria o administrador a partir de ADMIN_PASSWORD_HASH (uma vez só)."""
    if contar_usuarios() > 0:
        return
    if not ADMIN_PASSWORD_HASH:
        logger.critical("Nenhum usuário cadastrado e ADMIN_PASSWORD_HASH não definida: ninguém conseguirá "
                        "entrar. Defina ADMIN_PASSWORD_HASH (python3 generate_password_hash.py) e reinicie.")
        return
    criar_usuario(ADMIN_USER, ADMIN_PASSWORD_HASH, "admin", "Administrador")
    logger.info(f"Usuário administrador inicial criado: {ADMIN_USER!r} (senha = ADMIN_PASSWORD_HASH)")


def inicializar():
    init_db()
    criar_admin_inicial()
    # Migração de JSON legado
    json_antigo = os.path.join(os.path.dirname(__file__), "impressoras.json")
    # Só importa para um banco VAZIO: com o banco já em uso, o JSON do repositório
    # (que volta a cada deploy) recriaria impressoras que você apagou de propósito.
    if os.path.exists(json_antigo) and not listar_impressoras(apenas_ativas=False):
        try:
            n = importar_json(json_antigo)
        except ValueError as e:      # arquivo malformado não pode derrubar a inicialização
            logger.warning(f"Importação do JSON legado ignorada: {e}")
            n = 0
        if n > 0:
            logger.info(f"Importadas {n} impressoras do JSON para o banco")
            try:
                os.rename(json_antigo, json_antigo + ".migrado")
            except OSError:      # container sem root não escreve em /app — tudo bem
                pass
    # Limpa histórico antigo (depois disso, o poller repete a limpeza uma vez por dia)
    limpar_historico_antigo(dias=90)

# Executa inicialização ao carregar o app (funciona com Gunicorn)
try:
    inicializar()
except Exception as e:
    logger.error(f"Erro na inicialização: {e}")

# Varredura das impressoras em segundo plano (ver modules/poller.py).
# MONITOR_POLLER=0 desliga (útil em testes); sem poller, a primeira requisição
# ao painel faz a varredura sob demanda.
if os.environ.get("MONITOR_POLLER", "1") != "0":
    from modules.poller import iniciar as iniciar_poller
    iniciar_poller()


@app.route("/healthz")
def healthz():
    """
    Endpoint leve para o HEALTHCHECK do Docker/Traefik — não faz varredura
    SNMP nenhuma, só confirma que o processo Flask está de pé e que o banco
    SQLite responde.
    """
    try:
        listar_impressoras(apenas_ativas=True)
        return jsonify({"status": "ok"}), 200
    except Exception as e:
        logger.error(f"Healthcheck falhou: {e}")
        return jsonify({"status": "erro"}), 503     # sem detalhe técnico para quem pergunta de fora


@app.route("/favicon.ico")
def favicon():
    """Navegadores pedem /favicon.ico por conta própria, mesmo com <link rel=icon>."""
    return send_from_directory(os.path.join(app.root_path, "static"), "favicon.ico",
                               mimetype="image/vnd.microsoft.icon", max_age=86400)


_INDEX_HTML = None


def _index_html():
    """Página inicial (templates/index.html + parciais) com ?v=<hash> em todos os /static/... (montada uma vez, na primeira visita)."""
    global _INDEX_HTML
    if _INDEX_HTML is None:
        html = app.jinja_env.get_template("index.html").render()   # monta os parciais de templates/partials/
        versao = _versao_dos_estaticos()
        _INDEX_HTML = re.sub(r'(/static/[A-Za-z0-9_./-]+\.(?:js|css|svg|png|ico))(?=["\'])',
                             lambda m: f"{m.group(1)}?v={versao}", html)
    return _INDEX_HTML


@app.route("/")
def index():
    resp = Response(_index_html(), mimetype="text/html")
    resp.headers["Cache-Control"] = "no-cache"      # sempre confere; o conteúdo pesado vem do cache
    return resp


@app.route("/metrics")
def metrics():
    """
    Métricas no formato Prometheus. Acesso: sessão de administrador (papel admin) OU cabeçalho
    `Authorization: Bearer <METRICS_TOKEN>` (defina METRICS_TOKEN no .env para
    liberar o acesso de Grafana/Zabbix). Sem nenhum dos dois: 401.
    """
    token = os.environ.get("METRICS_TOKEN", "")
    enviado = request.headers.get("Authorization", "")
    ok_token = bool(token) and hmac.compare_digest(enviado.encode(), f"Bearer {token}".encode())
    if not (ok_token or tem_papel("admin")):
        return jsonify({"erro": "Autenticação necessária"}), 401
    from modules import poller, metricas
    return Response(metricas.gerar(poller.estatisticas()), mimetype="text/plain; version=0.0.4; charset=utf-8")


@app.errorhandler(404)
def not_found(e):
    return jsonify({"erro": "Rota não encontrada"}), 404


@app.errorhandler(500)
def server_error(e):
    logger.error(f"Erro interno: {e}")
    return jsonify({"erro": "Erro interno do servidor"}), 500


if __name__ == "__main__":
    from config import HOST, PORT
    logger.info("=" * 52)
    logger.info("  MONITOR DE TONER v2")
    logger.info(f"  Acesse: http://localhost:{PORT}")
    logger.info("  Banco:  data/impressoras.db")
    logger.info("=" * 52)
    app.run(host=HOST, port=PORT, debug=False)

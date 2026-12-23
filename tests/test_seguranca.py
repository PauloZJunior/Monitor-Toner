"""Rotas que não podem vazar segredos para quem não fez login + ícone do site."""
import os
import pytest
from flask import Flask

import database
from modules import notificacao
from routes.api import api_bp
from routes.crud import crud_bp
from routes.notificacao import notificacao_bp
from tests.auth_helpers import entrar_como

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def cli(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "s.db"))
    database.init_db()
    database.criar_impressora({"nome": "P1", "ip": "10.0.0.9", "community": "segredo-snmp"})
    app = Flask(__name__)
    app.secret_key = "teste"
    for bp in (crud_bp, notificacao_bp, api_bp):
        app.register_blueprint(bp)
    return app.test_client()


def logar(cli, papel="admin"):
    entrar_como(cli, papel)


# ── community SNMP ──
def test_lista_sem_login_e_recusada(cli):
    assert cli.get("/gerenciar/impressoras").status_code == 401


def test_lista_para_visualizador_nao_expoe_community(cli):
    logar(cli, "visualizador")
    r = cli.get("/gerenciar/impressoras")
    assert r.status_code == 200
    assert "segredo-snmp" not in r.get_data(as_text=True)
    assert "community" not in r.get_json()["impressoras"][0]


def test_lista_para_editor_e_admin_inclui_community(cli):
    for papel in ("editor", "admin"):
        logar(cli, papel)
        assert cli.get("/gerenciar/impressoras").get_json()["impressoras"][0]["community"] == "segredo-snmp"


def test_detalhe_da_impressora_exige_login(cli):
    assert cli.get("/gerenciar/impressoras/1").status_code == 401
    logar(cli, "visualizador")
    assert cli.get("/gerenciar/impressoras/1").status_code == 403         # a community é para quem edita
    logar(cli, "editor")
    assert cli.get("/gerenciar/impressoras/1").get_json()["community"] == "segredo-snmp"


# ── configuração de notificações (SMTP/webhook) ──
def test_config_de_notificacao_exige_login(cli):
    assert cli.get("/notificacao/config").status_code == 401
    logar(cli, "editor")
    assert cli.get("/notificacao/config").status_code == 403              # alertas e webhook: só admin
    logar(cli, "admin")
    assert cli.get("/notificacao/config").status_code == 200


def test_salvar_webhook_com_esquema_invalido_e_recusado(cli):
    logar(cli)
    r = cli.post("/notificacao/config", json={"webhook_url": "file:///etc/passwd"})
    assert r.status_code == 400
    r = cli.post("/notificacao/config", json={"webhook_url": "http://169.254.169.254/latest/"})
    assert r.status_code == 400 and "recusada" in r.get_json()["mensagem"]
    r = cli.post("/notificacao/config", json={"webhook_url": "https://8.8.8.8/hook"})
    assert r.status_code == 200


def test_url_webhook_valida():
    assert notificacao.url_webhook_valida("https://a.b/c")
    assert notificacao.url_webhook_valida("http://10.0.0.1:8080/hook")
    for ruim in ("file:///etc/passwd", "ftp://x/y", "javascript:alert(1)", "", None, "https://", "a.b/c"):
        assert not notificacao.url_webhook_valida(ruim), ruim


def test_envio_de_webhook_recusa_url_invalida():
    ok, msg = notificacao._enviar_webhook({"webhook_url": "file:///etc/passwd"}, "t", "d", {}, 1)
    assert not ok and "inválida" in msg


# ── rotas que disparam trabalho na rede ──
def test_status_por_ip_exige_login(cli):
    assert cli.get("/api/impressoras/10.0.0.9/status").status_code == 401
    logar(cli, "visualizador")
    assert cli.get("/api/impressoras/10.0.0.9/status").status_code == 403


def test_despertar_tem_intervalo_minimo(cli, monkeypatch):
    import routes.api as api
    monkeypatch.setattr(api, "_despertar_ultimo", 0.0)
    monkeypatch.setattr(api, "despertar_impressora", lambda imp: {"ip": imp["ip"], "nome": "x", "acordou": True})
    logar(cli, "editor")
    assert cli.post("/api/despertar").status_code == 200
    r = cli.post("/api/despertar")
    assert r.status_code == 429 and "Aguarde" in r.get_json()["erro"]


# ── ícone ──
def test_arquivos_do_icone_existem_e_sao_validos():
    estatico = os.path.join(RAIZ, "static")
    ico = open(os.path.join(estatico, "favicon.ico"), "rb").read()
    assert ico[:4] == b"\x00\x00\x01\x00"                           # cabeçalho ICO
    png = open(os.path.join(estatico, "apple-touch-icon.png"), "rb").read()
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert open(os.path.join(estatico, "favicon.svg"), encoding="utf-8").read().lstrip().startswith("<svg")


def test_index_referencia_o_icone():
    import app as app_mod
    html = app_mod.app.jinja_env.get_template("index.html").render()      # página já montada com os parciais
    for trecho in ('rel="icon" href="/static/favicon.svg"', 'rel="shortcut icon" href="/favicon.ico"',
                   'rel="apple-touch-icon"'):
        assert trecho in html

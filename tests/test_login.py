"""Login por usuário: senha, bloqueio, limite de tentativas, expiração, troca de senha."""
import threading
import time
from datetime import datetime, timedelta

import pytest
from flask import Flask, jsonify

import database
import routes.auth as auth
from routes.usuarios import usuarios_bp


class BcryptFalso:
    """Sem o custo do bcrypt de verdade: o "hash" é só 'hash:' + senha."""
    @staticmethod
    def gensalt(rounds=12):
        return b""

    @staticmethod
    def hashpw(senha, _salt):
        return b"hash:" + senha

    @staticmethod
    def checkpw(senha, hash_):
        return hash_ == b"hash:" + senha


@pytest.fixture
def cli(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "l.db"))
    database.init_db()
    monkeypatch.setattr(auth, "bcrypt", BcryptFalso)
    monkeypatch.setattr(auth, "DELAY_FALHA", 0)
    auth._tentativas_login.clear()
    auth._HASH_FALSO = None
    database.criar_usuario("paulo", "hash:certa123", "admin", "Paulo")
    database.criar_usuario("ana", "hash:senhaana1", "visualizador", "Ana")
    app = Flask(__name__)
    app.secret_key = "teste"
    app.register_blueprint(auth.auth_bp)
    app.register_blueprint(usuarios_bp)

    @app.route("/protegida", methods=["POST"])
    @auth.requer_autenticacao
    def protegida():
        return jsonify(ok=True)

    @app.route("/so-editor", methods=["POST"])
    @auth.requer_papel("editor")
    def so_editor():
        return jsonify(ok=True)

    yield app.test_client()
    auth._tentativas_login.clear()


def entrar(c, usuario="paulo", senha="certa123"):
    return c.post("/auth/login", json={"usuario": usuario, "senha": senha})


def test_login_correto_abre_sessao_e_informa_permissoes(cli):
    assert cli.post("/protegida").status_code == 401
    r = entrar(cli)
    j = r.get_json()
    assert r.status_code == 200 and j["sucesso"] and j["papel"] == "admin" and j["usuario"] == "paulo"
    assert j["permissoes"] == {"ver": True, "editar_impressoras": True, "ver_custos": True, "editar_precos": True,
                               "ver_auditoria": True, "configurar_alertas": True, "gerenciar_usuarios": True}
    assert cli.post("/protegida").status_code == 200
    st = cli.get("/auth/status").get_json()
    assert st["autenticado"] and st["papel"] == "admin"
    assert database.buscar_usuario("paulo")["ultimo_login"]


def test_usuario_e_case_insensitive(cli):
    assert entrar(cli, "  PAULO ").status_code == 200


def test_permissoes_por_papel(cli):
    entrar(cli, "ana", "senhaana1")
    assert cli.post("/protegida").status_code == 200
    r = cli.post("/so-editor")
    assert r.status_code == 403 and r.get_json()["papel_necessario"] == "editor"
    p = cli.get("/auth/status").get_json()["permissoes"]
    nada = {"ver": True, "editar_impressoras": False, "ver_custos": False, "editar_precos": False,
            "ver_auditoria": False, "configurar_alertas": False, "gerenciar_usuarios": False}
    assert p == nada
    assert auth.permissoes_do_papel("editor") == {**nada, "editar_impressoras": True, "ver_custos": True}


def test_senha_errada_e_usuario_inexistente_tem_a_mesma_resposta(cli):
    r1 = entrar(cli, "paulo", "errada")
    r2 = entrar(cli, "fantasma", "qualquer")
    assert r1.status_code == r2.status_code == 403
    assert r1.get_json()["erro"].split(".")[0] == r2.get_json()["erro"].split(".")[0]
    assert "4 tentativa" in r1.get_json()["erro"] and "3 tentativa" in r2.get_json()["erro"]
    assert cli.post("/protegida").status_code == 401


def test_dados_incompletos_ou_invalidos_dao_400(cli):
    assert cli.post("/auth/login", json={"usuario": "paulo", "senha": ""}).status_code == 400
    assert cli.post("/auth/login", json={"senha": "x"}).status_code == 400
    assert cli.post("/auth/login", json={}).status_code == 400
    assert cli.post("/auth/login", json={"usuario": ["a"], "senha": {"b": 1}}).status_code == 400
    assert cli.post("/auth/login", data="não é json", content_type="text/plain").status_code == 400


def test_usuario_bloqueado_nao_entra_e_so_quem_acerta_a_senha_sabe(cli):
    database.atualizar_usuario(database.buscar_usuario("ana")["id"], ativo=False)
    r = entrar(cli, "ana", "senhaana1")
    assert r.status_code == 403 and "bloqueado" in r.get_json()["erro"]
    r = entrar(cli, "ana", "errada")
    assert "bloqueado" not in r.get_json()["erro"]          # senha errada: mensagem comum


def test_bloquear_derruba_a_sessao_aberta_na_hora(cli):
    entrar(cli, "ana", "senhaana1")
    assert cli.post("/protegida").status_code == 200
    database.atualizar_usuario(database.buscar_usuario("ana")["id"], ativo=False)
    assert cli.post("/protegida").status_code == 401
    assert cli.get("/auth/status").get_json()["autenticado"] is False


def test_excluir_derruba_a_sessao_e_mudar_papel_vale_na_hora(cli):
    entrar(cli, "ana", "senhaana1")
    database.atualizar_usuario(database.buscar_usuario("ana")["id"], papel="editor")
    assert cli.post("/so-editor").status_code == 200           # promovida: já vale
    database.atualizar_usuario(database.buscar_usuario("ana")["id"], papel="visualizador")
    assert cli.post("/so-editor").status_code == 403           # rebaixada: já vale
    database.excluir_usuario(database.buscar_usuario("ana")["id"])
    assert cli.post("/protegida").status_code == 401


def test_cinco_falhas_bloqueiam_ate_a_senha_certa(cli):
    for _ in range(auth.MAX_TENTATIVAS):
        assert entrar(cli, "paulo", "errada").status_code == 403
    r = entrar(cli)
    assert r.status_code == 429 and "Aguarde" in r.get_json()["erro"]
    assert cli.post("/protegida").status_code == 401


def test_bloqueio_acaba_depois_da_janela(cli, monkeypatch):
    for _ in range(auth.MAX_TENTATIVAS):
        entrar(cli, "paulo", "errada")
    assert entrar(cli).status_code == 429
    agora = time.time()
    monkeypatch.setattr(auth.time, "time", lambda: agora + auth.JANELA_SEGUNDOS + 1)
    assert entrar(cli).status_code == 200


def test_bloqueio_e_por_ip(cli):
    for _ in range(auth.MAX_TENTATIVAS):
        entrar(cli, "paulo", "errada")
    outro = cli.application.test_client()
    r = outro.post("/auth/login", json={"usuario": "paulo", "senha": "certa123"},
                   environ_overrides={"REMOTE_ADDR": "10.9.9.9"})
    assert r.status_code == 200


def test_sucesso_zera_o_contador(cli):
    for _ in range(3):
        entrar(cli, "paulo", "errada")
    assert entrar(cli).status_code == 200
    assert auth._tentativas_login == {}
    assert "4 tentativa" in entrar(cli, "paulo", "errada").get_json()["erro"]


def test_sessao_expirada_e_recusada(cli):
    entrar(cli)
    with cli.session_transaction() as s:
        s["expira_em"] = (datetime.now() - timedelta(seconds=1)).isoformat()
    assert cli.get("/auth/status").get_json()["autenticado"] is False
    assert cli.post("/protegida").status_code == 401


def test_sessao_adulterada_e_recusada(cli):
    with cli.session_transaction() as s:
        s["uid"] = 1
        s["sv"] = 1
    assert cli.post("/protegida").status_code == 401            # sem expira_em
    with cli.session_transaction() as s:
        s["expira_em"] = "lixo"
    assert cli.post("/protegida").status_code == 401
    with cli.session_transaction() as s:
        s["expira_em"] = (datetime.now() + timedelta(hours=1)).isoformat()
        s["uid"] = 9999                                          # usuário que não existe
    assert cli.post("/protegida").status_code == 401


def test_sessao_antiga_do_sistema_anterior_nao_vale(cli):
    with cli.session_transaction() as s:
        s["autenticado"] = True
        s["expira_em"] = (datetime.now() + timedelta(hours=1)).isoformat()
    assert cli.post("/protegida").status_code == 401


def test_logout_encerra_a_sessao(cli):
    entrar(cli)
    assert cli.post("/auth/logout").status_code == 200
    assert cli.post("/protegida").status_code == 401


def test_hash_invalido_da_500_e_nao_conta_como_tentativa(cli, monkeypatch):
    class Quebrado(BcryptFalso):
        @staticmethod
        def checkpw(*_):
            raise ValueError("Invalid salt")
    monkeypatch.setattr(auth, "bcrypt", Quebrado)
    assert entrar(cli).status_code == 500
    assert auth._tentativas_login == {}


def test_ips_antigos_sao_esquecidos(cli):
    auth._tentativas_login["1.2.3.4"] = [time.time() - auth.JANELA_SEGUNDOS - 5]
    auth._tentativas_login["5.6.7.8"] = [time.time()]
    entrar(cli, "paulo", "errada")
    assert "1.2.3.4" not in auth._tentativas_login and "5.6.7.8" in auth._tentativas_login


# ── troca da própria senha ──
def test_trocar_minha_senha(cli):
    entrar(cli)
    outro = cli.application.test_client()
    entrar(outro)                                              # segunda sessão do mesmo usuário
    r = cli.post("/auth/senha", json={"atual": "certa123", "nova": "nova-senha-9"})
    assert r.status_code == 200
    assert cli.post("/protegida").status_code == 200           # esta sessão continua
    assert outro.post("/protegida").status_code == 401         # a outra caiu
    assert entrar(cli.application.test_client(), "paulo", "certa123").status_code == 403
    assert entrar(cli.application.test_client(), "paulo", "nova-senha-9").status_code == 200


@pytest.mark.parametrize("corpo,codigo", [
    ({"atual": "errada", "nova": "nova-senha-9"}, 403),
    ({"atual": "certa123", "nova": "curta"}, 400),
    ({"atual": "certa123", "nova": "certa123"}, 400),
    ({"atual": "certa123", "nova": "á" * 40}, 400),            # 80 bytes: passa do limite do bcrypt
    ({"nova": "nova-senha-9"}, 400),
])
def test_trocar_senha_recusa_casos_ruins(cli, corpo, codigo):
    entrar(cli)
    assert cli.post("/auth/senha", json=corpo).status_code == codigo
    assert entrar(cli.application.test_client()).status_code == 200      # a senha antiga segue valendo


def test_trocar_senha_exige_login(cli):
    assert cli.post("/auth/senha", json={"atual": "a", "nova": "b" * 9}).status_code == 401


# ── atraso das falhas ──
def test_espera_apos_falha_tem_limite_de_threads(monkeypatch):
    """No máximo 2 threads dormem ao mesmo tempo; as outras falhas não esperam."""
    monkeypatch.setattr(auth, "DELAY_FALHA", 0.3)
    dormindo, pico, lock = 0, 0, threading.Lock()
    real_sleep = time.sleep

    def sleep_contado(t):
        nonlocal dormindo, pico
        with lock:
            dormindo += 1; pico = max(pico, dormindo)
        real_sleep(t)
        with lock:
            dormindo -= 1

    monkeypatch.setattr(auth.time, "sleep", sleep_contado)
    ts = [threading.Thread(target=auth._esperar_apos_falha) for _ in range(8)]
    t0 = time.monotonic()
    [t.start() for t in ts]; [t.join() for t in ts]
    assert pico == 2
    assert time.monotonic() - t0 < 0.3 * 8 / 2 + 0.5
    assert auth._vagas_de_espera.acquire(blocking=False)      # vagas devolvidas
    auth._vagas_de_espera.release()


def test_bcrypt_de_verdade_gera_e_confere():
    import bcrypt
    try:
        h = bcrypt.hashpw(b"abc12345", bcrypt.gensalt(rounds=4))
    except Exception:
        pytest.skip("bcrypt de verdade não está instalado neste ambiente")
    if not isinstance(h, bytes) or not h.startswith(b"$2"):
        pytest.skip("bcrypt de verdade não está instalado neste ambiente")
    assert bcrypt.checkpw(b"abc12345", h) and not bcrypt.checkpw(b"outra", h)

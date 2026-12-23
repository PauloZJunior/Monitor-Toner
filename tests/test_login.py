"""Login do administrador: senha, limite de tentativas, expiração de sessão, logout."""
import threading
import time
from datetime import datetime, timedelta

import pytest
from flask import Flask, jsonify

import routes.auth as auth


class BcryptFalso:
    """No teste não importa o bcrypt de verdade: a senha certa é b'certa'."""
    @staticmethod
    def checkpw(senha, _hash):
        return senha == b"certa"


@pytest.fixture
def cli(monkeypatch):
    monkeypatch.setattr(auth, "bcrypt", BcryptFalso)
    monkeypatch.setattr(auth, "DELAY_FALHA", 0)
    auth._tentativas_login.clear()
    app = Flask(__name__)
    app.secret_key = "teste"
    app.register_blueprint(auth.auth_bp)

    @app.route("/protegida", methods=["POST"])
    @auth.requer_autenticacao
    def protegida():
        return jsonify(ok=True)

    yield app.test_client()
    auth._tentativas_login.clear()


def entrar(c, senha="certa"):
    return c.post("/auth/login", json={"senha": senha})


def test_login_correto_libera_rota_protegida(cli):
    assert cli.post("/protegida").status_code == 401
    r = entrar(cli)
    assert r.status_code == 200 and r.get_json()["sucesso"] is True
    assert cli.post("/protegida").status_code == 200
    assert cli.get("/auth/status").get_json()["autenticado"] is True


def test_senha_errada_conta_tentativas_restantes(cli):
    r1, r2 = entrar(cli, "x"), entrar(cli, "y")
    assert r1.status_code == r2.status_code == 403
    assert "4 tentativa" in r1.get_json()["erro"] and "3 tentativa" in r2.get_json()["erro"]
    assert cli.post("/protegida").status_code == 401


def test_senha_vazia_ou_corpo_invalido_da_400(cli):
    assert cli.post("/auth/login", json={"senha": ""}).status_code == 400
    assert cli.post("/auth/login", json={}).status_code == 400
    assert cli.post("/auth/login", data="não é json", content_type="text/plain").status_code == 400


def test_cinco_falhas_bloqueiam_ate_a_senha_certa(cli):
    for _ in range(auth.MAX_TENTATIVAS):
        assert entrar(cli, "errada").status_code == 403
    r = entrar(cli, "certa")
    assert r.status_code == 429 and "Aguarde" in r.get_json()["erro"]
    assert cli.post("/protegida").status_code == 401


def test_bloqueio_acaba_depois_da_janela(cli, monkeypatch):
    for _ in range(auth.MAX_TENTATIVAS):
        entrar(cli, "errada")
    assert entrar(cli).status_code == 429
    agora = time.time()
    monkeypatch.setattr(auth.time, "time", lambda: agora + auth.JANELA_SEGUNDOS + 1)
    assert entrar(cli).status_code == 200


def test_bloqueio_e_por_ip(cli):
    for _ in range(auth.MAX_TENTATIVAS):
        entrar(cli, "errada")
    outro = cli.application.test_client()
    r = outro.post("/auth/login", json={"senha": "certa"}, environ_overrides={"REMOTE_ADDR": "10.9.9.9"})
    assert r.status_code == 200


def test_sucesso_zera_o_contador(cli):
    for _ in range(3):
        entrar(cli, "errada")
    assert entrar(cli).status_code == 200
    assert auth._tentativas_login == {}
    assert "4 tentativa" in entrar(cli, "errada").get_json()["erro"]


def test_sessao_expirada_e_recusada(cli):
    entrar(cli)
    with cli.session_transaction() as s:
        s["expira_em"] = (datetime.now() - timedelta(seconds=1)).isoformat()
    assert cli.get("/auth/status").get_json()["autenticado"] is False
    assert cli.post("/protegida").status_code == 401


def test_sessao_sem_data_de_expiracao_ou_corrompida_e_recusada(cli):
    with cli.session_transaction() as s:
        s["autenticado"] = True
    assert cli.post("/protegida").status_code == 401
    with cli.session_transaction() as s:
        s["expira_em"] = "lixo"
    assert cli.post("/protegida").status_code == 401


def test_logout_encerra_a_sessao(cli):
    entrar(cli)
    assert cli.post("/auth/logout").status_code == 200
    assert cli.post("/protegida").status_code == 401


def test_hash_invalido_da_500_e_nao_conta_como_tentativa(cli, monkeypatch):
    class Quebrado:
        @staticmethod
        def checkpw(*_):
            raise ValueError("Invalid salt")
    monkeypatch.setattr(auth, "bcrypt", Quebrado)
    assert entrar(cli).status_code == 500
    assert auth._tentativas_login == {}


def test_ips_antigos_sao_esquecidos(cli, monkeypatch):
    auth._tentativas_login["1.2.3.4"] = [time.time() - auth.JANELA_SEGUNDOS - 5]
    auth._tentativas_login["5.6.7.8"] = [time.time()]
    entrar(cli, "errada")
    assert "1.2.3.4" not in auth._tentativas_login and "5.6.7.8" in auth._tentativas_login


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

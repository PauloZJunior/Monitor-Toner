"""Webhook: o servidor não pode ser usado para alcançar ele mesmo nem o serviço de metadados da nuvem."""
import socket
import urllib.request

import pytest

from modules import notificacao as n


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:5000/api/x", "http://localhost/x", "http://[::1]/x", "http://0.0.0.0/x",
    "http://169.254.169.254/latest/meta-data/", "http://[fe80::1]/x", "http://[::ffff:127.0.0.1]/x",
    "http://224.0.0.1/x", "http://127.1/x",
])
def test_destinos_perigosos_sao_recusados(url):
    assert n.webhook_destino_proibido(url)


@pytest.mark.parametrize("url", ["http://192.168.0.50:8080/hook", "http://10.1.2.3/hook", "https://8.8.8.8/x"])
def test_rede_interna_e_publica_continuam_liberadas(url):
    assert n.webhook_destino_proibido(url) is None


def test_bloquear_redes_privadas_por_variavel(monkeypatch):
    monkeypatch.setenv("WEBHOOK_BLOQUEAR_REDE_PRIVADA", "true")
    assert "privada" in n.webhook_destino_proibido("http://192.168.0.50/hook")
    assert n.webhook_destino_proibido("https://8.8.8.8/x") is None


def test_nome_que_resolve_para_localhost_e_recusado(monkeypatch):
    monkeypatch.setattr(n.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("127.0.0.1", 80))])
    assert n.webhook_destino_proibido("https://hooks.exemplo.com/x")


def test_nome_que_resolve_para_varios_enderecos_basta_um_ruim(monkeypatch):
    monkeypatch.setattr(n.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("8.8.8.8", 80)), (2, 1, 6, "", ("169.254.169.254", 80))])
    assert n.webhook_destino_proibido("https://x.exemplo.com/")


def test_nome_que_nao_resolve_nao_barra_o_salvamento(monkeypatch):
    def falha(*a, **k):
        raise socket.gaierror("sem DNS")
    monkeypatch.setattr(n.socket, "getaddrinfo", falha)
    assert n.webhook_destino_proibido("https://hooks.exemplo.com/x") is None


def test_envio_recusa_destino_proibido_sem_abrir_conexao(monkeypatch):
    chamou = []
    monkeypatch.setattr(urllib.request.OpenerDirector, "open", lambda *a, **k: chamou.append(1))
    ok, msg = n._enviar_webhook({"webhook_url": "http://169.254.169.254/latest/"}, "t", "d", {}, 1)
    assert not ok and "recusada" in msg and not chamou


def test_redirecionamento_nao_e_seguido():
    h = n._SemRedirecionamento()
    req = urllib.request.Request("http://a.exemplo.com/")
    assert h.redirect_request(req, None, 302, "Found", {}, "http://127.0.0.1/x") is None

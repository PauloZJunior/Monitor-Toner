"""modules/wake.py — despertar impressoras (TCP e UDP/SNMP), com sockets de verdade em 127.0.0.1."""
import socket
import threading

import pytest

from modules import wake


def servidor_tcp():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)
    recebido = []

    def aceitar():
        try:
            while True:
                c, _ = srv.accept()
                c.settimeout(1)
                try:
                    recebido.append(c.recv(100))
                except OSError:
                    pass
                c.close()
        except OSError:
            pass
    threading.Thread(target=aceitar, daemon=True).start()
    return srv, srv.getsockname()[1], recebido


def porta_fechada():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def test_tcp_acorda_quando_a_porta_abre_e_envia_o_payload():
    srv, porta, recebido = servidor_tcp()
    try:
        ok, p = wake._despertar_tcp("127.0.0.1", [porta_fechada(), porta], payload=b"OLA")
        assert (ok, p) == (True, porta)
        for _ in range(50):
            if recebido:
                break
            threading.Event().wait(0.02)
        assert recebido == [b"OLA"]
    finally:
        srv.close()


def test_tcp_sem_porta_aberta_falha():
    assert wake._despertar_tcp("127.0.0.1", [porta_fechada()]) == (False, None)


def test_udp_snmp_envia_pacote_para_a_porta_161(monkeypatch):
    enviados = []

    class SockFalso:
        def __init__(self, *a): pass
        def __enter__(self): return self
        def __exit__(self, *e): return False
        def settimeout(self, t): pass
        def sendto(self, pkt, addr): enviados.append((pkt, addr))

    monkeypatch.setattr(wake.socket, "socket", SockFalso)
    assert wake._despertar_udp_snmp("10.0.0.5", "publica") is True
    assert len(enviados) == 2                                    # v2c e v1
    assert all(addr == ("10.0.0.5", 161) and pkt[:1] == b"\x30" and b"publica" in pkt for pkt, addr in enviados)


def test_udp_snmp_nao_levanta_erro_de_rede(monkeypatch):
    class Quebrado:
        def __init__(self, *a): raise OSError("sem rede")
    monkeypatch.setattr(wake.socket, "socket", Quebrado)
    assert wake._despertar_udp_snmp("10.0.0.5") is True          # falhas de envio são engolidas


@pytest.mark.parametrize("modelo,esperado", [("Brother HL-L2350", "UDP:SNMP"), ("RICOH SP 3710", "UDP:SNMP"),
                                             ("Epson L3250", "UDP:SNMP")])
def test_marcas_snmp_acordam_por_udp(monkeypatch, modelo, esperado):
    monkeypatch.setattr(wake, "_despertar_udp_snmp", lambda ip, c="public": True)
    monkeypatch.setattr(wake, "_despertar_tcp", lambda ip, portas, payload=b"\x00": (False, None))
    r = wake.despertar_impressora({"ip": "10.0.0.5", "nome": "X", "modelo": modelo})
    assert r == {"ip": "10.0.0.5", "nome": "X", "acordou": True, "metodo": esperado}


def test_marca_snmp_com_http_aberto_prefere_o_tcp_no_resultado(monkeypatch):
    monkeypatch.setattr(wake, "_despertar_udp_snmp", lambda ip, c="public": True)
    monkeypatch.setattr(wake, "_despertar_tcp", lambda ip, portas, payload=b"\x00": (True, 80))
    assert wake.despertar_impressora({"ip": "1.1.1.1", "modelo": "Brother X"})["metodo"] == "TCP:80"


def test_marca_generica_usa_porta_9100_primeiro(monkeypatch):
    vistas = []

    def tcp(ip, portas, payload=b"\x00"):
        vistas.append(list(portas))
        return True, 9100
    monkeypatch.setattr(wake, "_despertar_tcp", tcp)
    r = wake.despertar_impressora({"ip": "1.1.1.1", "modelo": "Samsung M2020"})
    assert vistas == [[9100, 80, 631]] and r["metodo"] == "TCP:9100" and r["acordou"]


def test_impressora_que_nao_responde_volta_acordou_false(monkeypatch):
    monkeypatch.setattr(wake, "_despertar_tcp", lambda *a, **k: (False, None))
    r = wake.despertar_impressora({"ip": "1.1.1.1", "modelo": ""})
    assert r["acordou"] is False and r["metodo"] is None and r["nome"] == "1.1.1.1"

"""Descoberta automática de modelo / nº de série / MAC por SNMP (A4 e etiqueta)."""
import pytest

import database
import snmp_raw
from modules import poller, scanner, toner
from tests.fake_snmp import FakeSnmpAgent

SYS, DESCR = "1.3.6.1.2.1.1.5.0", "1.3.6.1.2.1.1.1.0"
SERIAL, MAC1 = "1.3.6.1.2.1.43.5.1.1.17.1", "1.3.6.1.2.1.2.2.1.6.1"
MAC2 = "1.3.6.1.2.1.2.2.1.6.2"
HRDESCR, PRTNAME = "1.3.6.1.2.1.25.3.2.1.3.1", "1.3.6.1.2.1.43.5.1.1.16.1"
D, MX, CU = ("1.3.6.1.2.1.43.11.1.1.6.1", "1.3.6.1.2.1.43.11.1.1.8.1", "1.3.6.1.2.1.43.11.1.1.9.1")


@pytest.fixture
def amb(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "d.db"))
    database.init_db()
    scanner._offline_ids.clear(); scanner._descoberta_ts.clear()
    snmp_raw._snmp_version_cache.clear()
    monkeypatch.setattr(scanner, "TIMEOUT_PROBE", 0.6)
    monkeypatch.setattr(scanner, "TIMEOUT_OFFLINE", 0.4)
    agentes, portas = [], {}
    orig = snmp_raw.snmp_get_many

    def com_porta(ip, c, oids, timeout=2, port=161, **k):
        return orig(ip, c, oids, timeout=timeout, port=portas.get(ip, 1), **k)

    monkeypatch.setattr(scanner, "snmp_get_many", com_porta)
    monkeypatch.setattr(toner, "snmp_get_many", com_porta)
    # etiqueta: sem TCP de verdade; usa só o SNMP
    monkeypatch.setattr(scanner, "_tcp_alguma_porta_aberta", lambda *a, **k: True)

    def novo(mib, host):
        ag = FakeSnmpAgent(mib, host=host); agentes.append(ag); portas[host] = ag.port; return ag

    yield novo
    for a in agentes:
        a.close()
    snmp_raw._snmp_version_cache.clear()


MAC_BYTES = bytes([0x00, 0x1B, 0xA9, 0x12, 0x34, 0x56])


def varrer():
    poller._estado.update(payload=None, ts=0.0)
    return {d["nome"]: d for d in poller.varrer()[0]["impressoras"]}


def test_a4_descobre_modelo_serie_e_mac_e_grava_no_cadastro(amb):
    amb({SYS: "EPSON1", HRDESCR: "EPSON L3250 Series", SERIAL: "X4AB123456", MAC1: MAC_BYTES,
         f"{D}.1": "Black Ink", f"{MX}.1": 100, f"{CU}.1": 40}, "127.0.0.1")
    database.criar_impressora({"nome": "Recepção", "ip": "127.0.0.1", "tipo": "toner"})
    r = varrer()["Recepção"]
    assert (r["modelo"], r["serial"], r["mac"]) == ("EPSON L3250 Series", "X4AB123456", "00:1B:A9:12:34:56")
    assert "descobertos" not in r                              # campo interno não vai para o painel
    salvo = database.listar_impressoras(apenas_ativas=False)[0]
    assert (salvo["modelo"], salvo["serial"], salvo["mac"]) == ("EPSON L3250 Series", "X4AB123456", "00:1B:A9:12:34:56")


def test_modelo_descoberto_ja_escolhe_o_leitor_do_fabricante(amb, monkeypatch):
    amb({SYS: "E", HRDESCR: "EPSON L3250 Series", f"{D}.1": "x"}, "127.0.0.1")
    database.criar_impressora({"nome": "Ep", "ip": "127.0.0.1"})
    usados = []
    monkeypatch.setattr(scanner, "ler_toner_epson", lambda ip, c: usados.append("epson") or None)
    varrer()
    assert usados == ["epson"]


def test_nao_sobrescreve_o_que_foi_digitado(amb):
    amb({SYS: "A", HRDESCR: "Modelo do SNMP", SERIAL: "SNSNMP999", MAC1: MAC_BYTES}, "127.0.0.1")
    database.criar_impressora({"nome": "A", "ip": "127.0.0.1", "modelo": "Meu modelo", "serial": "MEU-SERIAL"})
    r = varrer()["A"]
    assert r["modelo"] == "Meu modelo" and r["serial"] == "MEU-SERIAL"
    salvo = database.listar_impressoras(apenas_ativas=False)[0]
    assert (salvo["modelo"], salvo["serial"]) == ("Meu modelo", "MEU-SERIAL")
    assert salvo["mac"] == "00:1B:A9:12:34:56"                 # só o que faltava foi preenchido


def test_modelo_cai_para_prtname_e_depois_sysdescr(amb):
    amb({SYS: "H", PRTNAME: "HP LaserJet M404dn"}, "127.0.0.1")
    amb({SYS: "Z", DESCR: "ZTC ZD421-203dpi ZPL, V84.20.18Z, 8, 4MB"}, "127.0.0.2")
    database.criar_impressora({"nome": "HP", "ip": "127.0.0.1"})
    database.criar_impressora({"nome": "Zebra", "ip": "127.0.0.2", "tipo": "etiqueta"})
    r = varrer()
    assert r["HP"]["modelo"] == "HP LaserJet M404dn"
    assert r["Zebra"]["modelo"] == "ZTC ZD421-203dpi ZPL"


def test_etiqueta_descobre_modelo_serie_e_mac(amb):
    amb({SYS: "Z", DESCR: "ZTC ZD421-203dpi ZPL", SERIAL: "D4J201200123", MAC2: MAC_BYTES}, "127.0.0.1")
    database.criar_impressora({"nome": "Expedição", "ip": "127.0.0.1", "tipo": "etiqueta"})
    r = varrer()["Expedição"]
    assert r["status"] == "online" and r["cor_status"] == "ok"
    assert (r["modelo"], r["serial"], r["mac"]) == ("ZTC ZD421-203dpi ZPL", "D4J201200123", "00:1B:A9:12:34:56")
    salvo = database.listar_impressoras(apenas_ativas=False)[0]
    assert salvo["serial"] == "D4J201200123"


def test_mac_zerado_e_ignorado_e_tenta_a_proxima_interface(amb):
    amb({SYS: "A", MAC1: bytes(6), MAC2: MAC_BYTES}, "127.0.0.1")
    database.criar_impressora({"nome": "A", "ip": "127.0.0.1"})
    assert varrer()["A"]["mac"] == "00:1B:A9:12:34:56"


def test_etiqueta_sem_snmp_continua_online_e_nao_insiste(amb, monkeypatch):
    # TCP aberto, mas nada responde SNMP (127.0.0.9 sem agente)
    database.criar_impressora({"nome": "Muda", "ip": "127.0.0.9", "tipo": "etiqueta"})
    chamadas = []
    orig = scanner.snmp_get_many
    monkeypatch.setattr(scanner, "snmp_get_many", lambda *a, **k: chamadas.append(1) or orig(*a, **k))
    r = varrer()["Muda"]
    assert r["status"] == "online" and not r["modelo"] and not r["serial"]
    n = len(chamadas)
    varrer()                                                    # 2ª varredura: não repete a consulta (1 h)
    assert len(chamadas) == n


def test_com_tudo_preenchido_nao_pede_nada_extra(amb):
    ag = amb({SYS: "A", f"{D}.1": "Black Toner", f"{MX}.1": 100, f"{CU}.1": 50}, "127.0.0.1")
    database.criar_impressora({"nome": "A", "ip": "127.0.0.1", "modelo": "HP", "serial": "SN1", "mac": "AA:BB:CC:DD:EE:FF"})
    varrer()
    assert ag.pacotes <= 6


def test_limpeza_de_texto():
    assert scanner._limpar_modelo("  ZTC  ZD421-203dpi\x00 ZPL , V84 ") == "ZTC ZD421-203dpi ZPL"
    assert scanner._limpar_modelo("") is None and scanner._limpar_modelo(None) is None
    assert len(scanner._limpar_modelo("x" * 300)) == 60


# ───────────── impressora que responde com sysName em branco (ex.: Ricoh SP 3710SF) ─────────────
def test_sysname_vazio_nao_e_offline(amb):
    amb({SYS: "", DESCR: "RICOH SP 3710SF", SERIAL: "", MAC1: MAC_BYTES,
         f"{D}.1": "Black Toner", f"{MX}.1": 100, f"{CU}.1": 30}, "127.0.0.1")
    database.criar_impressora({"nome": "Ricoh", "ip": "127.0.0.1", "modelo": "Ricoh SP 3710SF"})
    r = varrer()["Ricoh"]
    assert r["status"] == "online" and r["tempo_resposta"] is not None
    assert r["percentual"] == 30 and r["cor_status"] == "medio"


def test_so_com_sysdescr_tambem_e_online(amb):
    amb({DESCR: "Impressora X", f"{D}.1": "Black Toner", f"{MX}.1": 100, f"{CU}.1": 80}, "127.0.0.1")
    database.criar_impressora({"nome": "X", "ip": "127.0.0.1"})
    r = varrer()["X"]
    assert r["status"] == "online" and r["percentual"] == 80


def test_sem_resposta_continua_offline(amb):
    database.criar_impressora({"nome": "Fora", "ip": "127.0.0.9"})
    r = varrer()["Fora"]
    assert r["status"] == "offline" and r["cor_status"] == "offline"


def test_etiqueta_sem_tcp_mas_com_sysname_vazio_e_online(amb, monkeypatch):
    monkeypatch.setattr(scanner, "_tcp_alguma_porta_aberta", lambda *a, **k: False)
    amb({SYS: "", DESCR: "ZTC ZD421"}, "127.0.0.1")
    database.criar_impressora({"nome": "Z", "ip": "127.0.0.1", "tipo": "etiqueta"})
    assert varrer()["Z"]["status"] == "online"

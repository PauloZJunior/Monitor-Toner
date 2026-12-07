"""Integração de snmp_raw com um agente SNMP falso em localhost."""
import time

import pytest

import snmp_raw
from snmp_raw import snmp_get_many, snmp_get, snmp_get_int, snmp_get_str
from tests.fake_snmp import FakeSnmpAgent

IP = "127.0.0.1"
SYS = "1.3.6.1.2.1.1.5.0"
D = "1.3.6.1.2.1.43.11.1.1.6.1"
MX = "1.3.6.1.2.1.43.11.1.1.8.1"
CU = "1.3.6.1.2.1.43.11.1.1.9.1"


@pytest.fixture(autouse=True)
def limpa_cache():
    snmp_raw._snmp_version_cache.clear()
    yield
    snmp_raw._snmp_version_cache.clear()


def _mib():
    m = {SYS: "HP-123"}
    for i, (d, mx, cu) in enumerate([("Black Toner", 100, 37), ("Drum Unit", 100, 90)], start=1):
        m[f"{D}.{i}"], m[f"{MX}.{i}"], m[f"{CU}.{i}"] = d, mx, cu
    return m


def test_varios_oids_em_um_unico_pacote():
    with FakeSnmpAgent(_mib()) as ag:
        oids = [SYS, f"{D}.1", f"{MX}.1", f"{CU}.1", f"{D}.2"]
        r = snmp_get_many(IP, "public", oids, port=ag.port)
        assert r[SYS] == "HP-123" and r[f"{CU}.1"] == 37 and r[f"{D}.2"] == "Drum Unit"
        assert ag.pacotes == 1


def test_oid_inexistente_vira_none_em_v2c():
    with FakeSnmpAgent(_mib()) as ag:
        r = snmp_get_many(IP, "public", [SYS, f"{CU}.9"], port=ag.port)
        assert r[SYS] == "HP-123" and r[f"{CU}.9"] is None


def test_v1_only_descobre_versao_e_cacheia():
    with FakeSnmpAgent(_mib(), v1_only=True) as ag:
        r = snmp_get_many(IP, "public", [SYS], port=ag.port, timeout=2)
        assert r[SYS] == "HP-123"
        assert snmp_raw._snmp_version_cache[IP] == 0
        # segunda consulta: versão conhecida → sem espera de descoberta
        t = time.monotonic()
        snmp_get_many(IP, "public", [SYS], port=ag.port, timeout=2)
        assert time.monotonic() - t < 0.5


def test_v1_noSuchName_remove_oid_e_repete():
    with FakeSnmpAgent(_mib(), v1_only=True) as ag:
        oids = [SYS, f"{CU}.9", f"{D}.1", f"{CU}.8", f"{CU}.1"]
        r = snmp_get_many(IP, "public", oids, port=ag.port, timeout=2)
        assert r[SYS] == "HP-123" and r[f"{D}.1"] == "Black Toner" and r[f"{CU}.1"] == 37
        assert r[f"{CU}.9"] is None and r[f"{CU}.8"] is None


def test_tooBig_divide_o_pacote():
    with FakeSnmpAgent(_mib(), max_varbinds=2) as ag:
        oids = [SYS, f"{D}.1", f"{MX}.1", f"{CU}.1", f"{D}.2", f"{CU}.2"]
        r = snmp_get_many(IP, "public", oids, port=ag.port)
        assert all(r[o] is not None for o in oids)


def test_offline_custa_um_timeout_so():
    # porta fechada, ninguém responde: v2c(0.8s)+v1 até completar 'timeout'
    t = time.monotonic()
    r = snmp_get_many(IP, "public", [SYS], port=1, timeout=1.0, retries=0)
    dt = time.monotonic() - t
    assert r[SYS] is None
    assert dt < 1.6


def test_offline_nao_gasta_timeout_nos_blocos_seguintes():
    oids = [f"1.3.6.1.2.1.1.{i}.0" for i in range(1, 40)]
    t = time.monotonic()
    snmp_get_many(IP, "public", oids, port=1, timeout=0.5, retries=0, chunk_size=10)
    assert time.monotonic() - t < 1.2   # 1 bloco, não 4


def test_resposta_com_request_id_errado_e_ignorada():
    with FakeSnmpAgent(_mib(), lixo_antes=True) as ag:
        assert snmp_get(IP, "public", SYS, port=ag.port) == "HP-123"


def test_snmp_get_int_e_str_wrappers(monkeypatch):
    with FakeSnmpAgent(_mib()) as ag:
        orig = snmp_raw.snmp_get_many
        monkeypatch.setattr(
            snmp_raw, "snmp_get_many",
            lambda ip, c, oids, timeout=2, port=161, **k: orig(ip, c, oids, timeout=timeout, port=ag.port, **k),
        )
        assert snmp_get_int(IP, "public", f"{CU}.1") == 37
        assert snmp_get_str(IP, "public", f"{D}.1") == "Black Toner"
        assert snmp_get_int(IP, "public", f"{D}.1") is None  # string não numérica

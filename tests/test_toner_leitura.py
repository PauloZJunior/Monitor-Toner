"""Leitura de toner por fabricante, agora em lote (snmp_get_many)."""
import pytest

import snmp_raw
from config import (
    OID_SUPPLY_DESC as D, OID_SUPPLY_MAX as MX, OID_SUPPLY_CURR as CU,
    OID_BROTHER_TONER_PCT as B_PCT, OID_BROTHER_TONER_STS as B_STS,
    OID_BROTHER_TONER_ALT as B_ALT,
    OID_RICOH_TONER_CURR as R_C, OID_RICOH_TONER_MAX as R_M,
    OID_RICOH_TONER_CURR2 as R_C2,
)
from modules import toner
from tests.fake_snmp import FakeSnmpAgent


def mib_falso(monkeypatch, mib):
    monkeypatch.setattr(
        toner, "snmp_get_many",
        lambda ip, c, oids, timeout=3, **k: {o: mib.get(o) for o in oids},
    )


def supr(mib, idx, desc, mx, cur):
    mib[f"{D}.{idx}"], mib[f"{MX}.{idx}"], mib[f"{CU}.{idx}"] = desc, mx, cur


# ── padrão ──
def test_padrao_primeiro_suprimento_valido(monkeypatch):
    m = {}; supr(m, 1, "Black Toner", 100, 37)
    mib_falso(monkeypatch, m)
    assert toner.ler_toner_padrao("x", "public") == (37, 37, 100)


def test_padrao_ignora_cilindro_e_sentinelas(monkeypatch):
    m = {}
    supr(m, 1, "Drum Unit", 100, 90)       # ignorado
    supr(m, 2, "Cyan", 100, -3)            # "algum restante": pula
    supr(m, 3, "Black Toner", 200, 50)     # 25%
    mib_falso(monkeypatch, m)
    assert toner.ler_toner_padrao("x", "public") == (25, 50, 200)


def test_padrao_ilimitado_e_vazio(monkeypatch):
    m = {}; supr(m, 1, "Toner", 100, -1)
    mib_falso(monkeypatch, m)
    assert toner.ler_toner_padrao("x", "public") == (100, None, None)
    mib_falso(monkeypatch, {})
    assert toner.ler_toner_padrao("x", "public") == (None, None, None)


# ── brother ──
def test_brother_percentual_direto(monkeypatch):
    mib_falso(monkeypatch, {B_PCT: 85})
    assert toner.ler_toner_brother("x", "public") == (85, None)


def test_brother_modelo_antigo_bytes(monkeypatch):
    mib_falso(monkeypatch, {B_PCT: bytes([0x00, 0x32])})   # 50, binário
    assert toner.ler_toner_brother("x", "public") == (50, "estimado")


def test_brother_status_estimado_e_sentinela(monkeypatch):
    mib_falso(monkeypatch, {B_STS: 2})
    assert toner.ler_toner_brother("x", "public") == (30, "estimado")
    m = {}; supr(m, 1, "Toner", 100, -3)
    mib_falso(monkeypatch, m)
    assert toner.ler_toner_brother("x", "public") == (50, "estimado")
    mib_falso(monkeypatch, {})
    assert toner.ler_toner_brother("x", "public") == (None, None)


# ── ricoh ──
def test_ricoh_direto_e_par_curr_max(monkeypatch):
    mib_falso(monkeypatch, {R_C: 73})
    assert toner.ler_toner_ricoh("x", "public") == (73, None)
    mib_falso(monkeypatch, {R_C: 500, R_M: 1000})
    assert toner.ler_toner_ricoh("x", "public") == (50, None)
    mib_falso(monkeypatch, {R_C: -3, R_C2: 40})
    assert toner.ler_toner_ricoh("x", "public") == (40, None)


# ── epson ──
def test_epson_ordem_das_cores(monkeypatch):
    m = {}
    supr(m, 1, "Yellow Ink", 100, 10); supr(m, 2, "Black Ink", 100, 90)
    supr(m, 3, "Cyan Ink", 100, 60);   supr(m, 4, "Maintenance Box", 100, 1)
    supr(m, 5, "Magenta Ink", 100, 30)
    mib_falso(monkeypatch, m)
    tintas = toner.ler_toner_epson("x", "public")
    assert [t["cor"] for t in tintas] == ["black", "cyan", "magenta", "yellow"]
    assert [t["pct"] for t in tintas] == [90, 60, 30, 10]


# ── quantos pacotes? (o ponto principal da otimização) ──
def test_leitura_padrao_usa_poucos_pacotes(monkeypatch):
    snmp_raw._snmp_version_cache.clear()
    m = {}
    supr(m, 1, "Black Toner", 100, 37); supr(m, 2, "Drum", 100, 90)
    supr(m, 3, "Cyan", 100, 20);        supr(m, 4, "Waste", 100, 5)
    with FakeSnmpAgent({k.strip("."): v for k, v in m.items()}) as ag:
        orig = snmp_raw.snmp_get_many
        monkeypatch.setattr(
            toner, "snmp_get_many",
            lambda ip, c, oids, timeout=3, **k: orig(ip, c, oids, timeout=timeout, port=ag.port, **k),
        )
        assert toner.ler_toner_padrao("127.0.0.1", "public") == (37, 37, 100)
        # antes: 30+ pacotes (3 consultas × 10 índices, em série)
        assert ag.pacotes <= 3
    snmp_raw._snmp_version_cache.clear()

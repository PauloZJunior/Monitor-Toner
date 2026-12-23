"""Leitura de toner da Ricoh SP 3710SF (valores medidos na impressora real)."""
import snmp_raw
from modules import toner
from tests.fake_snmp import FakeSnmpAgent

R = "1.3.6.1.4.1.367.3.2.1.2.24.1.1"
P = "1.3.6.1.2.1.43.11.1.1"
# Medido na SP 3710SF: o nível está no ramo Ricoh; a Printer MIB padrão traz capacidade -2 e nível -3.
MIB_SP3710 = {f"{R}.2.1": "Black", f"{R}.3.1": "Black Toner", f"{R}.4.1": 3, f"{R}.5.1": 42,
              f"{P}.6.1.1": "Black Cartridge", f"{P}.8.1.1": -2, f"{P}.9.1.1": -3}


def _usar(ag, monkeypatch):
    orig = snmp_raw.snmp_get_many
    monkeypatch.setattr(toner, "snmp_get_many",
                        lambda ip, c, oids, timeout=2, port=161, **k: orig(ip, c, oids, timeout=timeout, port=ag.port, **k))


def test_ricoh_le_o_nivel_do_ramo_proprietario(monkeypatch):
    with FakeSnmpAgent(MIB_SP3710, gen_err_oids=[f"{R}.6.1"], erro_status=2, erro_indice_zero=True) as ag:
        _usar(ag, monkeypatch)
        assert toner.ler_toner_ricoh("127.0.0.1", "public") == (42, None)


def test_ricoh_le_o_nivel_mesmo_quando_o_lote_com_oids_inexistentes_nao_volta(monkeypatch):
    """Impressora que ignora pacote com OID inexistente: o nível tem de vir de um pedido só dele."""
    with FakeSnmpAgent(MIB_SP3710, mudo_se_faltar=True) as ag:
        _usar(ag, monkeypatch)
        assert toner.ler_toner_ricoh("127.0.0.1", "public") == (42, None)

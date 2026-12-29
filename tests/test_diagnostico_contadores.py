"""diagnostico_contadores.py: caminha pelos ramos de contador e marca os valores procurados."""
import diagnostico_contadores as d
from tests.fake_snmp import FakeSnmpAgent

RICOH = {
    "1.3.6.1.4.1.367.3.2.1.2.19.1.0": 61815, "1.3.6.1.4.1.367.3.2.1.2.19.2.0": 55776,
    "1.3.6.1.4.1.367.3.2.1.2.19.4.0": 6039, "1.3.6.1.4.1.367.3.2.1.2.24.1.1": 5,     # este já é de outro ramo
    "1.3.6.1.2.1.43.10.2.1.4.1.1": 61843,
}


def test_caminha_so_pelo_ramo_pedido_em_ordem():
    with FakeSnmpAgent(RICOH) as ag:
        itens = d.caminhar("127.0.0.1", "public", "1.3.6.1.4.1.367.3.2.1.2.19", porta=ag.port)
    assert [v for _, v in itens] == [61815, 55776, 6039]
    assert all(o.startswith("1.3.6.1.4.1.367.3.2.1.2.19.") for o, _ in itens)


def test_ramo_inexistente_ou_impressora_muda_volta_vazio():
    with FakeSnmpAgent(RICOH) as ag:
        assert d.caminhar("127.0.0.1", "public", "1.3.6.1.4.1.2435", porta=ag.port, timeout=0.3) == []
    assert d.caminhar("127.0.0.1", "public", "1.3.6.1.2.1.43.10.2", porta=1, timeout=0.2) == []


def test_agente_so_v1_precisa_de_versao_0():
    mib = {"1.3.6.1.4.1.2435.2.3.9.4.2.1.5.5.10.0": 105357}
    with FakeSnmpAgent(mib, v1_only=True) as ag:
        assert d.caminhar("127.0.0.1", "public", "1.3.6.1.4.1.2435.2.3.9.4.2.1.5.5", porta=ag.port, timeout=0.3) == []
        assert d.caminhar("127.0.0.1", "public", "1.3.6.1.4.1.2435.2.3.9.4.2.1.5.5", versao=0, porta=ag.port,
                          timeout=0.3) == [("1.3.6.1.4.1.2435.2.3.9.4.2.1.5.5.10.0", 105357)]

"""Descoberta automática de nº de série / MAC por SNMP (A4 e etiqueta). O modelo NÃO é gravado."""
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


def test_a4_descobre_serie_e_mac_mas_nao_grava_o_modelo(amb):
    amb({SYS: "EPSON1", HRDESCR: "EPSON L3250 Series", SERIAL: "X4AB123456", MAC1: MAC_BYTES,
         f"{D}.1": "Black Ink", f"{MX}.1": 100, f"{CU}.1": 40}, "127.0.0.1")
    database.criar_impressora({"nome": "Recepção", "ip": "127.0.0.1", "tipo": "toner"})
    r = varrer()["Recepção"]
    assert (r["modelo"], r["serial"], r["mac"]) == ("", "X4AB123456", "00:1B:A9:12:34:56")
    assert "descobertos" not in r                              # campo interno não vai para o painel
    salvo = database.listar_impressoras(apenas_ativas=False)[0]
    assert (salvo["modelo"], salvo["serial"], salvo["mac"]) == ("", "X4AB123456", "00:1B:A9:12:34:56")
    assert database.listar_itens("modelos") == []              # a lista de modelos só muda pela tela Cadastrar


def test_modelo_do_snmp_ainda_escolhe_o_leitor_do_fabricante_sem_ser_gravado(amb, monkeypatch):
    amb({SYS: "E", HRDESCR: "EPSON L3250 Series", f"{D}.1": "x"}, "127.0.0.1")
    database.criar_impressora({"nome": "Ep", "ip": "127.0.0.1"})
    usados = []
    monkeypatch.setattr(scanner, "ler_toner_epson", lambda ip, c: usados.append("epson") or None)
    varrer()
    assert usados == ["epson"]
    assert database.listar_impressoras(apenas_ativas=False)[0]["modelo"] == ""


def test_nao_sobrescreve_o_que_foi_digitado(amb):
    amb({SYS: "A", HRDESCR: "Modelo do SNMP", SERIAL: "SNSNMP999", MAC1: MAC_BYTES}, "127.0.0.1")
    database.criar_impressora({"nome": "A", "ip": "127.0.0.1", "modelo": "Meu modelo", "serial": "MEU-SERIAL"})
    r = varrer()["A"]
    assert r["modelo"] == "Meu modelo" and r["serial"] == "MEU-SERIAL"
    salvo = database.listar_impressoras(apenas_ativas=False)[0]
    assert (salvo["modelo"], salvo["serial"]) == ("Meu modelo", "MEU-SERIAL")
    assert salvo["mac"] == "00:1B:A9:12:34:56"                 # só o que faltava foi preenchido


def test_modelo_do_snmp_cai_para_prtname_e_depois_sysdescr():
    assert scanner._modelo_do_snmp({PRTNAME: "HP LaserJet M404dn"}) == "HP LaserJet M404dn"
    assert scanner._modelo_do_snmp({DESCR: "ZTC ZD421-203dpi ZPL, V84.20.18Z, 8, 4MB"}) == "ZTC ZD421-203dpi ZPL"
    assert scanner._modelo_do_snmp({}) == ""


def test_etiqueta_descobre_serie_e_mac_sem_modelo(amb):
    amb({SYS: "Z", DESCR: "ZTC ZD421-203dpi ZPL", SERIAL: "D4J201200123", MAC2: MAC_BYTES}, "127.0.0.1")
    database.criar_impressora({"nome": "Expedição", "ip": "127.0.0.1", "tipo": "etiqueta"})
    r = varrer()["Expedição"]
    assert r["status"] == "online" and r["cor_status"] == "ok"
    assert (r["modelo"], r["serial"], r["mac"]) == ("", "D4J201200123", "00:1B:A9:12:34:56")
    salvo = database.listar_impressoras(apenas_ativas=False)[0]
    assert salvo["serial"] == "D4J201200123" and salvo["modelo"] == ""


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


# ───────────── agentes que respondem ERRO (genErr), comum em Ricoh ─────────────
def test_um_oid_nao_suportado_nao_derruba_o_pacote_inteiro(amb, monkeypatch):
    # o agente responde genErr se o pacote contiver ifPhysAddress.2; os outros OIDs precisam chegar
    ag = FakeSnmpAgent({SYS: "", DESCR: "RICOH SP 3710SF", SERIAL: "E123456", MAC1: MAC_BYTES,
                        f"{D}.1": "Black Toner", f"{MX}.1": 100, f"{CU}.1": 12},
                       host="127.0.0.1", gen_err_oids=[MAC2])
    try:
        portas = {"127.0.0.1": ag.port}
        orig = snmp_raw.snmp_get_many
        wrap = lambda ip, c, oids, timeout=2, port=161, **k: orig(ip, c, oids, timeout=timeout, port=portas.get(ip, 1), **k)
        monkeypatch.setattr(scanner, "snmp_get_many", wrap)
        monkeypatch.setattr(toner, "snmp_get_many", wrap)
        database.criar_impressora({"nome": "Ricoh", "ip": "127.0.0.1", "modelo": "Ricoh SP 3710SF"})
        r = varrer()["Ricoh"]
        assert r["status"] == "online"
        assert r["serial"] == "E123456" and r["mac"] == "00:1B:A9:12:34:56"
    finally:
        ag.close()


def test_agente_que_so_responde_erro_aparece_online_sem_dados_e_nao_offline(amb, monkeypatch):
    ag = FakeSnmpAgent({SYS: "x"}, host="127.0.0.1", sempre_erro=True)
    try:
        portas = {"127.0.0.1": ag.port}
        orig = snmp_raw.snmp_get_many
        wrap = lambda ip, c, oids, timeout=2, port=161, **k: orig(ip, c, oids, timeout=timeout, port=portas.get(ip, 1), **k)
        monkeypatch.setattr(scanner, "snmp_get_many", wrap)
        monkeypatch.setattr(toner, "snmp_get_many", wrap)
        database.criar_impressora({"nome": "Erro", "ip": "127.0.0.1", "modelo": "Ricoh SP 3710SF"})
        r = varrer()["Erro"]
        assert r["status"] == "online" and r["cor_status"] == "sem_dados"
    finally:
        ag.close()


def test_snmp_get_many_marca_respondeu_so_quando_o_host_fala():
    with FakeSnmpAgent({}, sempre_erro=True) as ag:
        assert snmp_raw.snmp_get_many("127.0.0.1", "public", [SYS], timeout=0.5, port=ag.port, retries=0).respondeu
    assert not snmp_raw.snmp_get_many("127.0.0.1", "public", [SYS], timeout=0.3, port=1, retries=0).respondeu


# ───────────── Ricoh SP 3710SF: "erro 2, índice 0" quando falta o nº de série ─────────────
def _agente_ricoh(portas_monitor, monkeypatch):
    """Imita o comportamento medido na impressora real (v2c, noSuchName sem índice para o serial)."""
    ag = FakeSnmpAgent({SYS: "SP 3710SF", DESCR: "RICOH SP 3710SF V1.03 / RICOH Network Printer C model",
                        HRDESCR: "RICOH SP 3710SF", MAC1: MAC_BYTES,
                        f"{D}.1": "Black Toner", f"{MX}.1": 100, f"{CU}.1": 3},
                       host="127.0.0.1", gen_err_oids=[SERIAL], erro_status=2, erro_indice_zero=True)
    portas = {"127.0.0.1": ag.port}
    orig = snmp_raw.snmp_get_many
    wrap = lambda ip, c, oids, timeout=2, port=161, **k: orig(ip, c, oids, timeout=timeout, port=portas.get(ip, 1), **k)
    monkeypatch.setattr(scanner, "snmp_get_many", wrap)
    monkeypatch.setattr(toner, "snmp_get_many", wrap)
    return ag


def test_ricoh_erro2_indice0_nao_zera_o_pacote_e_nao_fica_offline(amb, monkeypatch):
    ag = _agente_ricoh(None, monkeypatch)
    try:
        database.criar_impressora({"nome": "Ricoh", "ip": "127.0.0.1", "modelo": "Ricoh SP 3710SF"})
        r = varrer()["Ricoh"]
        assert r["status"] == "online"
        assert r["mac"] == "00:1B:A9:12:34:56"          # veio no mesmo pacote que o serial inexistente
        assert r["serial"] is None                       # a impressora realmente não informa
        assert r["percentual"] == 3 and r["cor_status"] == "critico"
    finally:
        ag.close()


def test_snmp_get_many_isola_o_oid_culpado_com_erro2_indice0():
    with FakeSnmpAgent({SYS: "SP 3710SF", DESCR: "RICOH", MAC1: MAC_BYTES}, gen_err_oids=[SERIAL],
                       erro_status=2, erro_indice_zero=True) as ag:
        v = snmp_raw.snmp_get_many("127.0.0.1", "public", [SYS, DESCR, SERIAL, MAC1], timeout=0.5, port=ag.port, retries=0)
    assert v[SYS] == "SP 3710SF" and v[DESCR] == "RICOH" and v[MAC1] == MAC_BYTES and v[SERIAL] is None
    assert v.respondeu


def test_ricoh_serial_vem_do_ramo_proprietario_quando_o_padrao_nao_existe(amb, monkeypatch):
    RICOH_SERIAL = "1.3.6.1.4.1.367.3.2.1.2.1.4.0"
    scanner._ricoh_ts.clear()        # o limite de 1 consulta/hora é global do processo
    ag = FakeSnmpAgent({SYS: "SP 3710SF", DESCR: "RICOH SP 3710SF", HRDESCR: "RICOH SP 3710SF", MAC1: MAC_BYTES,
                        RICOH_SERIAL: "E1234567890",
                        f"{D}.1": "Black Toner", f"{MX}.1": 100, f"{CU}.1": 40},
                       host="127.0.0.1", gen_err_oids=[SERIAL], erro_status=2, erro_indice_zero=True)
    try:
        portas = {"127.0.0.1": ag.port}
        orig_many, orig_um = snmp_raw.snmp_get_many, snmp_raw.snmp_get
        monkeypatch.setattr(scanner, "snmp_get_many",
                            lambda ip, c, oids, timeout=2, port=161, **k: orig_many(ip, c, oids, timeout=timeout, port=portas.get(ip, 1), **k))
        monkeypatch.setattr(scanner, "snmp_get",
                            lambda ip, c, oid, timeout=2, port=161, **k: orig_um(ip, c, oid, timeout=timeout, port=portas.get(ip, 1), **k))
        monkeypatch.setattr(toner, "snmp_get_many",
                            lambda ip, c, oids, timeout=2, port=161, **k: orig_many(ip, c, oids, timeout=timeout, port=portas.get(ip, 1), **k))
        database.criar_impressora({"nome": "RicohSerie", "ip": "127.0.0.1", "modelo": "Ricoh SP 3710SF"})
        r = varrer()["RicohSerie"]
        assert r["status"] == "online" and r["serial"] == "E1234567890"
        assert r["percentual"] == 40
        # ficou gravado no cadastro
        assert [i for i in database.listar_impressoras() if i["nome"] == "RicohSerie"][0]["serial"] == "E1234567890"
    finally:
        ag.close()


def test_ricoh_le_impressao_e_copias_e_grava_no_contador(amb, monkeypatch):
    from modules import custos
    custos._gravado.clear()
    CONT = "1.3.6.1.2.1.43.10.2.1.4.1.1"
    IMPR, COP = "1.3.6.1.4.1.367.3.2.1.2.19.2.0", "1.3.6.1.4.1.367.3.2.1.2.19.4.0"
    amb({SYS: "R", CONT: 439018, IMPR: 424319, COP: 14583, f"{D}.1": "Black Toner", f"{MX}.1": 100, f"{CU}.1": 50}, "127.0.0.1")
    amb({SYS: "H", CONT: 1000, IMPR: 900, COP: 100, f"{D}.1": "Black Toner", f"{MX}.1": 100, f"{CU}.1": 50}, "127.0.0.2")
    database.criar_impressora({"nome": "Ricoh", "ip": "127.0.0.1", "modelo": "Ricoh SP 3710SF"})
    database.criar_impressora({"nome": "HP", "ip": "127.0.0.2", "modelo": "HP LaserJet"})
    r = varrer()
    assert (r["Ricoh"]["contador"], r["Ricoh"]["contador_impressao"], r["Ricoh"]["contador_copias"]) == (439018, 424319, 14583)
    assert r["HP"]["contador"] == 1000 and r["HP"]["contador_impressao"] is None       # sem os OIDs, não inventa a separação
    rel = custos.relatorio(agrupar="impressora")
    ric = next(l for l in rel["linhas"] if l["grupo"].startswith("Ricoh"))
    assert ric["contador"] == 439018 and rel["com_detalhe"] == 0     # detalhe só conta a partir do 2º dia
    det = database.listar_leituras_detalhe()
    assert len(det) == 1 and (det[0][3], det[0][5]) == (424319, 14583)


def test_hp_m432_soma_colunas_samsung_m4070fr_nao_separa_brother_e_epson(amb):
    S = "1.3.6.1.4.1.236.11.5.11.53.11.2.1.7.1."
    B = "1.3.6.1.4.1.2435.2.3.9.4.2.1.5.5.52.21.1.3."
    E = "1.3.6.1.4.1.1248.1."
    CONT = "1.3.6.1.2.1.43.10.2.1.4.1.1"
    base = {f"{D}.1": "Black Toner", f"{MX}.1": 100, f"{CU}.1": 50}
    # M4070FR (valores reais da página): Mono Simples 382234 = 318504+63730, duplex 42459; cópias 14405 = 14400+5, duplex 180
    amb({SYS: "S", CONT: 439394, S + "3": 318504, S + "4": 63730, S + "7": 42459, S + "8": 0,
         S + "11": 14400, S + "12": 5, S + "15": 180, S + "16": 0, **base}, "127.0.0.1")
    amb({SYS: "B", CONT: 105357, B + "1": 95960, B + "2": 9187, B + "3": 212, **base}, "127.0.0.2")
    # L6490: total 27979 (P&B 4583 + cor 23396) inclui 60 cópias (33 + 27)
    amb({SYS: "E", CONT: 27979, E + "2.2.27.1.1.3.1.1": 4583, E + "2.2.27.1.1.4.1.1": 23396,
         E + "4.2.18.1.1.2.3.52": 33, E + "4.2.18.1.1.2.3.57": 27, **base}, "127.0.0.3")
    # pacote perdido: falta uma das colunas da soma -> não grava soma parcial
    amb({SYS: "P", CONT: 5000, S + "3": 100, S + "4": 0, S + "7": 10, S + "11": 5, S + "12": 0, S + "15": 0, **base}, "127.0.0.4")
    amb({SYS: "H", CONT: 9253, S + "3": 7445, S + "4": 0, S + "7": 130, S + "8": 0, S + "11": 1669, S + "12": 0,
         S + "15": 0, S + "16": 0, **base}, "127.0.0.5")
    database.criar_impressora({"nome": "Sam", "ip": "127.0.0.1", "modelo": "Samsung M4070FR"})
    database.criar_impressora({"nome": "Hp", "ip": "127.0.0.5", "modelo": "HP LaserJet MFP M432fdn"})
    database.criar_impressora({"nome": "Bro", "ip": "127.0.0.2", "modelo": "Brother DCP-7065DN"})
    database.criar_impressora({"nome": "Eps", "ip": "127.0.0.3", "modelo": "Epson L6490 Series"})
    database.criar_impressora({"nome": "Par", "ip": "127.0.0.4", "modelo": "Samsung X"})
    r = varrer()
    assert r["Sam"]["contador"] == 439394 and r["Sam"]["contador_impressao"] is None     # tabela da M4070FR não é ao vivo
    assert (r["Hp"]["contador_impressao"], r["Hp"]["contador_copias"]) == (7575, 1669)
    assert (r["Bro"]["contador_impressao"], r["Bro"]["contador_copias"]) == (95960, 9187)
    assert (r["Eps"]["contador_impressao"], r["Eps"]["contador_copias"]) == (27919, 60)
    assert r["Par"]["contador_impressao"] is None and r["Par"]["contador_copias"] is None

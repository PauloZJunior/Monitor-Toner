"""
Ponta a ponta: Flask + poller + scanner + SNMP real (UDP) contra impressoras
falsas em 127.0.0.x, com banco temporário.
"""
import time

import pytest
from flask import Flask

import database
import snmp_raw
from modules import poller, scanner, toner, historico
from routes.api import api_bp
from routes.historico import historico_bp
from tests.auth_helpers import entrar_como
from tests.fake_snmp import FakeSnmpAgent

SYS = "1.3.6.1.2.1.1.5.0"
CONTADOR = "1.3.6.1.2.1.43.10.2.1.4.1.1"
D, MX, CU = ("1.3.6.1.2.1.43.11.1.1.6.1", "1.3.6.1.2.1.43.11.1.1.8.1", "1.3.6.1.2.1.43.11.1.1.9.1")


def mib_toner(nome, pct):
    return {SYS: nome, f"{D}.1": "Black Toner", f"{MX}.1": 100, f"{CU}.1": pct,
            f"{D}.2": "Drum Unit", f"{MX}.2": 100, f"{CU}.2": 90}


@pytest.fixture
def ambiente(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "e2e.db"))
    database.init_db()
    historico._ultimo.clear()
    scanner._offline_ids.clear()
    snmp_raw._snmp_version_cache.clear()
    poller._estado.update(payload=None, ts=0.0)
    monkeypatch.setattr(scanner, "TIMEOUT_PROBE", 0.6)
    monkeypatch.setattr(scanner, "TIMEOUT_OFFLINE", 0.4)

    ag1 = FakeSnmpAgent({**mib_toner("HP-A", 15), CONTADOR: 4321}, host="127.0.0.1")
    ag2 = FakeSnmpAgent(mib_toner("HP-B", 80), host="127.0.0.2", v1_only=True)
    portas = {"127.0.0.1": ag1.port, "127.0.0.2": ag2.port}
    orig = snmp_raw.snmp_get_many

    def com_porta(ip, c, oids, timeout=2, port=161, **k):
        return orig(ip, c, oids, timeout=timeout, port=portas.get(ip, 1), **k)

    monkeypatch.setattr(scanner, "snmp_get_many", com_porta)
    monkeypatch.setattr(toner, "snmp_get_many", com_porta)

    database.criar_impressora({"nome": "Critica", "ip": "127.0.0.1", "modelo": "HP", "empresa": "X", "departamento": "TI"})
    database.criar_impressora({"nome": "Antiga v1", "ip": "127.0.0.2", "modelo": "HP", "empresa": "X", "departamento": "RH"})
    database.criar_impressora({"nome": "Fora do ar", "ip": "127.0.0.3", "modelo": "HP", "empresa": "X", "departamento": "RH"})

    app = Flask(__name__)
    app.secret_key = "teste"
    app.register_blueprint(api_bp); app.register_blueprint(historico_bp)
    cli = app.test_client()
    entrar_como(cli, "visualizador")          # o painel agora exige login
    yield cli, ag1, ag2
    ag1.close(); ag2.close()
    snmp_raw._snmp_version_cache.clear()


def test_varredura_completa(ambiente, monkeypatch):
    cli, ag1, ag2 = ambiente
    monkeypatch.setattr(historico, "HISTORICO_INTERVALO_MIN", 60)

    t = time.monotonic()
    j = cli.get("/api/impressoras").get_json()
    dt = time.monotonic() - t

    por_nome = {d["nome"]: d for d in j["impressoras"]}
    assert por_nome["Critica"]["percentual"] == 15 and por_nome["Critica"]["cor_status"] == "baixo"
    assert por_nome["Antiga v1"]["percentual"] == 80 and por_nome["Antiga v1"]["status"] == "online"
    assert por_nome["Fora do ar"]["status"] == "offline"
    # contador de páginas: lido junto, gravado por dia, e só de quem informa
    assert por_nome["Critica"]["contador"] == 4321 and por_nome["Antiga v1"]["contador"] is None
    assert [(i, v) for i, _, v in database.listar_contadores()] == [(por_nome["Critica"]["id"], 4321)]
    assert j["resumo"] == {**j["resumo"], "total": 3, "online": 2, "offline": 1}
    # offline custa ~1 timeout, em paralelo com as outras
    assert dt < 2.5, dt
    # poucos pacotes por impressora online (antes: ~35)
    assert ag1.pacotes <= 6, ag1.pacotes

    # 2ª leitura: vem do cache, sem nenhum pacote novo
    p1, p2 = ag1.pacotes, ag2.pacotes
    j2 = cli.get("/api/impressoras").get_json()
    assert (ag1.pacotes, ag2.pacotes) == (p1, p2) and j2["idade_segundos"] >= 0

    # "forçar" logo em seguida (< 10 s): reaproveita
    cli.get("/api/impressoras?forcar=1")
    assert ag1.pacotes == p1

    # invalidar (ex.: após editar uma impressora) → forçar varre de novo
    poller.invalidar()
    cli.get("/api/impressoras?forcar=1")
    assert ag1.pacotes > p1

    # histórico gravado só 1× por impressora (nada mudou entre as varreduras)
    ids = {d["nome"]: d["id"] for d in j["impressoras"]}
    assert len(database.buscar_historico(ids["Critica"], dias=1)) == 1


def test_varreduras_simultaneas_viram_uma(ambiente):
    import threading
    cli, ag1, _ = ambiente
    resultados = []

    def pedir():
        resultados.append(cli.get("/api/impressoras?forcar=1").status_code)

    ts = [threading.Thread(target=pedir) for _ in range(6)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert resultados == [200] * 6
    assert ag1.pacotes <= 6          # uma varredura só, não seis


def test_csv_tem_status_e_tempo(ambiente):
    cli, *_ = ambiente
    cli.get("/api/impressoras")
    csv_txt = cli.get("/api/exportar/csv").data.decode("utf-8-sig")
    linhas = {l.split(";")[0]: l.split(";") for l in csv_txt.strip().splitlines()[1:]}
    assert linhas["Critica"][6] == "online" and linhas["Critica"][7] == "15" and linhas["Critica"][8] != ""
    assert linhas["Fora do ar"][6] == "offline" and linhas["Fora do ar"][7] == ""


def test_csv_exporta_so_as_impressoras_pedidas(ambiente):
    cli, *_ = ambiente
    j = cli.get("/api/impressoras").get_json()
    ids = {p["nome"]: p["id"] for p in j["impressoras"]}
    nomes = lambda r: sorted(l.split(";")[0] for l in r.data.decode("utf-8-sig").strip().splitlines()[1:])   # noqa: E731
    assert nomes(cli.get("/api/exportar/csv")) == ["Antiga v1", "Critica", "Fora do ar"]
    assert nomes(cli.get(f"/api/exportar/csv?ids={ids['Critica']},{ids['Fora do ar']}")) == ["Critica", "Fora do ar"]
    assert nomes(cli.get("/api/exportar/csv?ids=999,abc,,-1")) == []                  # lixo é ignorado, sem erro
    assert nomes(cli.get("/api/exportar/csv?ids=")) == []


def test_impressora_offline_conhecida_e_testada_rapido(ambiente):
    cli, *_ = ambiente
    cli.get("/api/impressoras")                 # 1ª: marca 127.0.0.3 como offline
    poller.invalidar()
    t = time.monotonic()
    cli.get("/api/impressoras?forcar=1")
    assert time.monotonic() - t < 1.2           # timeout curto (0,4 s) e sem retry


def test_csv_nao_vira_formula_no_excel(ambiente):
    from routes.api import _celula_csv
    assert _celula_csv("=HYPERLINK(\"http://x\")") == "'=HYPERLINK(\"http://x\")"
    assert _celula_csv("@SUM(A1)") == "'@SUM(A1)" and _celula_csv("-1+1") == "'-1+1"
    assert _celula_csv("+cmd") == "'+cmd" and _celula_csv("\tx") == "'\tx"
    assert _celula_csv("Sala 1") == "Sala 1" and _celula_csv("") == "" and _celula_csv(15) == 15

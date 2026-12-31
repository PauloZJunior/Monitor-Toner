"""Contador de páginas, preço por página com data de início e relatório de custos."""
from datetime import date

import pytest

import database
from modules import custos
from tests.auth_helpers import entrar_como


@pytest.fixture
def banco(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "t.db"))
    database.init_db()
    custos._gravado.clear()
    return tmp_path


def imp(nome, ip, **extra):
    return database.criar_impressora({"nome": nome, "ip": ip, **extra})


def leituras(iid, *pares):
    database.salvar_contadores([(iid, dia, v) for dia, v in pares])


def linha(rel, grupo):
    return next(l for l in rel["linhas"] if l["grupo"] == grupo)


def test_paginas_sao_a_diferenca_entre_dias_e_o_primeiro_dia_so_serve_de_base(banco):
    a = imp("A", "10.0.0.1", empresa="Acme")
    leituras(a, ("2026-12-01", 1000), ("2026-12-02", 1100), ("2026-12-05", 1150))
    r = custos.relatorio("2026-12-01", "2026-12-31", agrupar="empresa")
    assert linha(r, "Acme")["paginas"] == 150            # 100 + 50; os 1000 anteriores não contam


def test_primeiro_dia_usa_a_primeira_e_a_ultima_leitura_do_dia(banco):
    a = imp("A", "10.0.0.1", empresa="Acme")
    database.salvar_contadores([(a, "2026-12-29", 1000)])
    database.salvar_contadores([(a, "2026-12-29", 1030)])
    database.salvar_contadores([(a, "2026-12-29", 1075)])
    r = custos.relatorio("2026-12-01", "2026-12-31")
    assert linha(r, "Acme")["paginas"] == 75 and linha(r, "Acme")["contador"] == 1075
    database.salvar_contadores([(a, "2026-12-30", 1100)])          # o dia seguinte parte da última leitura de ontem
    assert linha(custos.relatorio("2026-12-30", "2026-12-31"), "Acme")["paginas"] == 25


def test_contador_total_e_impressora_sem_leitura(banco):
    a = imp("A", "10.0.0.1", empresa="Acme")
    b = imp("B", "10.0.0.2", empresa="Acme")
    leituras(a, ("2026-12-01", 500), ("2026-12-02", 520))
    r = custos.relatorio("2026-12-01", "2026-12-31", agrupar="impressora")
    assert linha(r, "A (10.0.0.1)")["contador"] == 520 and linha(r, "A (10.0.0.1)")["sem_leitura"] == 0
    assert linha(r, "B (10.0.0.2)")["sem_leitura"] == 1 and r["sem_leitura"] == 1
    assert b and linha(custos.relatorio("2026-12-01", "2026-12-31"), "Acme")["contador"] == 520


def test_banco_antigo_ganha_a_coluna_primeiro_sem_perder_leituras(tmp_path, monkeypatch):
    import sqlite3
    caminho = str(tmp_path / "velho.db")
    monkeypatch.setattr(database, "DB_PATH", caminho)
    database.init_db()
    con = sqlite3.connect(caminho)
    con.executescript("DROP TABLE contador_paginas; CREATE TABLE contador_paginas (impressora_id INTEGER NOT NULL, "
                      "dia TEXT NOT NULL, paginas INTEGER NOT NULL, PRIMARY KEY (impressora_id, dia));")
    con.execute("INSERT INTO impressoras (nome, ip) VALUES ('a','10.0.0.1')")
    con.execute("INSERT INTO contador_paginas VALUES (1,'2026-12-28',700)")
    con.commit(); con.close()
    database.init_db()
    assert database.listar_leituras() == [(1, "2026-12-28", 700, 700)]
    database.salvar_contadores([(1, "2026-12-28", 710)])
    assert database.listar_leituras() == [(1, "2026-12-28", 700, 710)]


def test_impressora_de_etiqueta_fica_fora_do_relatorio_e_da_gravacao(banco):
    a = imp("A4", "10.0.0.1", empresa="Acme")
    e = imp("Zebra", "10.0.0.2", empresa="Acme", tipo="etiqueta")
    leituras(a, ("2026-12-01", 0), ("2026-12-02", 40))
    leituras(e, ("2026-12-01", 0), ("2026-12-02", 900))
    r = custos.relatorio("2026-12-01", "2026-12-31", agrupar="impressora")
    assert [l["grupo"] for l in r["linhas"]] == ["A4 (10.0.0.1)"] and r["total"]["paginas"] == 40
    assert custos.registrar_contadores([{"id": e, "tipo": "etiqueta", "contador": 5}], date(2026, 12, 29)) == 0


def test_periodo_conta_so_o_que_caiu_dentro_dele(banco):
    a = imp("A", "10.0.0.1", empresa="Acme")
    leituras(a, ("2026-11-30", 1000), ("2026-12-01", 1010), ("2026-12-15", 1100), ("2027-01-02", 1300))
    assert linha(custos.relatorio("2026-12-01", "2026-12-31"), "Acme")["paginas"] == 100
    assert linha(custos.relatorio("2026-11-01", "2026-11-30"), "Acme")["paginas"] == 0


def test_contador_que_diminui_e_tratado_como_reset(banco):
    a = imp("A", "10.0.0.1", empresa="Acme")
    leituras(a, ("2026-12-01", 5000), ("2026-12-02", 5100), ("2026-12-03", 30))
    assert linha(custos.relatorio("2026-12-01", "2026-12-31"), "Acme")["paginas"] == 130


def test_preco_padrao_preco_do_modelo_e_mudanca_de_preco_nao_mexe_no_passado(banco):
    database.criar_item("modelos", "Ricoh X")
    a = imp("A", "10.0.0.1", empresa="Acme", modelo="Ricoh X")
    b = imp("B", "10.0.0.2", empresa="Acme")
    leituras(a, ("2026-12-01", 0), ("2026-12-10", 100), ("2026-12-20", 200))
    leituras(b, ("2026-12-01", 0), ("2026-12-10", 100))
    database.criar_preco("", 0.05, "2026-01-01")                 # padrão
    database.criar_preco("Ricoh X", 0.02, "2026-01-01")          # só desse modelo
    database.criar_preco("Ricoh X", 0.04, "2026-12-15")          # mudou no meio do mês
    r = custos.relatorio("2026-12-01", "2026-12-31", agrupar="modelo")
    # Ricoh X: 100 páginas no dia 10 (a R$ 0,02) + 100 no dia 20 (a R$ 0,04) = 2 + 4
    assert linha(r, "Ricoh X")["custo"] == 6.0 and linha(r, "Ricoh X")["paginas"] == 200
    assert linha(r, "(sem modelo)")["custo"] == 5.0                # preço padrão: 100 x 0,05
    assert r["total"] == {"impressoras": 2, "paginas": 300, "custo": 11.0, "contador": 300,
                          "impressao": 0, "copias": 0, "relatorios": 0}
    assert linha(r, "Ricoh X")["pct_custo"] == round(100 * 6 / 11, 1)


def test_sem_preco_conta_as_paginas_e_avisa(banco):
    a = imp("A", "10.0.0.1", empresa="Acme")
    leituras(a, ("2026-12-01", 0), ("2026-12-02", 40))
    r = custos.relatorio("2026-12-01", "2026-12-31")
    assert linha(r, "Acme")["paginas"] == 40 and linha(r, "Acme")["custo"] == 0
    assert linha(r, "Acme")["sem_preco"] and r["sem_preco"] == 1 and not r["tem_preco_padrao"]


def test_filtros_e_agrupamentos(banco):
    database.criar_preco("", 0.1, "2026-01-01")
    a = imp("A", "10.0.0.1", empresa="Acme", departamento="TI")
    b = imp("B", "10.0.0.2", empresa="Acme", departamento="RH")
    c = imp("C", "10.0.0.3", empresa="Beta", departamento="TI")
    for i in (a, b, c):
        leituras(i, ("2026-12-01", 0), ("2026-12-02", 10))
    r = custos.relatorio("2026-12-01", "2026-12-31", empresa="Acme", agrupar="departamento")
    assert {l["grupo"] for l in r["linhas"]} == {"TI", "RH"} and r["total"]["paginas"] == 20
    r = custos.relatorio("2026-12-01", "2026-12-31", departamento="TI", agrupar="empresa")
    assert {l["grupo"]: l["custo"] for l in r["linhas"]} == {"Acme": 1.0, "Beta": 1.0}
    r = custos.relatorio("2026-12-01", "2026-12-31", agrupar="impressora")
    assert len(r["linhas"]) == 3 and "A (10.0.0.1)" in {l["grupo"] for l in r["linhas"]}


def test_datas_invalidas_viram_o_mes_atual_e_invertidas_sao_trocadas(banco):
    r = custos.relatorio("lixo", None)
    hoje = date.today()
    assert r["de"] == hoje.replace(day=1).isoformat() and r["ate"] == hoje.isoformat()
    r = custos.relatorio("2026-12-31", "2026-12-01")
    assert (r["de"], r["ate"]) == ("2026-12-01", "2026-12-31")


def test_registrar_contadores_grava_uma_vez_por_valor(banco):
    a = imp("A", "10.0.0.1")
    hoje = date(2026, 12, 29)
    assert custos.registrar_contadores([{"id": a, "contador": 500}], hoje) == 1
    assert custos.registrar_contadores([{"id": a, "contador": 500}], hoje) == 0     # igual: não regrava
    assert custos.registrar_contadores([{"id": a, "contador": 520}], hoje) == 1
    assert custos.registrar_contadores([{"id": a, "contador": None}, {"id": None, "contador": 3}], hoje) == 0
    assert database.listar_contadores() == [(a, "2026-12-29", 520)]


def test_renomear_e_excluir_modelo_levam_os_precos_junto(banco):
    m = database.criar_item("modelos", "Ricoh X")
    database.criar_preco("Ricoh X", 0.03, "2026-01-01")
    database.renomear_item("modelos", m["id"], "Ricoh Y")
    assert [p["modelo"] for p in database.listar_precos()] == ["Ricoh Y"]
    database.excluir_item("modelos", m["id"])
    assert database.listar_precos() == []


def test_excluir_impressora_leva_o_contador_junto(banco):
    a = imp("A", "10.0.0.1")
    leituras(a, ("2026-12-01", 1))
    database.excluir_impressora(a)
    assert database.listar_contadores() == []


# ─── HTTP ────────────────────────────────────────────────
@pytest.fixture
def cli(banco, monkeypatch):
    import app as app_mod
    app_mod.app.config["TESTING"] = True
    return app_mod.app.test_client()


def test_so_editor_ve_custos_e_so_admin_muda_preco(cli):
    assert cli.get("/custos/relatorio").status_code == 401
    entrar_como(cli, "visualizador")
    assert cli.get("/custos/relatorio").status_code == 403
    entrar_como(cli, "editor")
    assert cli.get("/custos/relatorio").status_code == 200
    assert cli.get("/custos/precos").status_code == 200
    assert cli.post("/custos/precos", json={"valor": 0.05}).status_code == 403


def test_admin_define_preco_valida_entrada_e_remove(cli):
    entrar_como(cli, "admin")
    assert cli.post("/custos/precos", json={"valor": "0,045", "desde": "2026-12-01"}).status_code == 201
    assert database.listar_precos()[0]["valor"] == 0.045
    for ruim in ({"valor": "abc"}, {"valor": -1}, {"valor": True}, {"valor": 1, "desde": "ontem"},
                 {"valor": 1, "modelo": "Não cadastrado"}):
        assert cli.post("/custos/precos", json=ruim).status_code == 400, ruim
    pid = database.listar_precos()[0]["id"]
    assert cli.delete(f"/custos/precos/{pid}").status_code == 200
    assert cli.delete(f"/custos/precos/{pid}").status_code == 404


def test_csv_do_relatorio_tem_total_e_virgula_decimal(cli):
    entrar_como(cli, "admin")
    a = database.criar_impressora({"nome": "A", "ip": "10.0.0.1", "empresa": "=Acme"})
    database.salvar_contadores([(a, "2026-12-01", 0), (a, "2026-12-02", 100)])
    database.criar_preco("", 0.05, "2026-01-01")
    r = cli.get("/custos/relatorio.csv?de=2026-12-01&ate=2026-12-31&agrupar=empresa")
    texto = r.get_data(as_text=True)
    assert r.status_code == 200 and "'=Acme;1;0;0;0;100;100;5,00;100,0" in texto and "TOTAL;1;0;0;0;100;100;5,00" in texto


def test_impressao_copias_e_relatorios_por_dia_e_periodo(banco):
    a = imp("Ricoh", "10.0.0.1", empresa="Acme")
    b = imp("HP", "10.0.0.2", empresa="Acme")
    # dia 27: base; dia 28: +60 total (40 impressão, 15 cópia, 5 relatório); dia 29: +10 (4 impressão, 6 cópia)
    database.salvar_contadores([(a, "2026-12-27", 1000, 700, 250)])
    database.salvar_contadores([(a, "2026-12-28", 1060, 740, 265)])
    database.salvar_contadores([(a, "2026-12-29", 1070, 744, 271)])
    leituras(b, ("2026-12-27", 50), ("2026-12-28", 80))                    # HP: só total
    r = custos.relatorio("2026-12-28", "2026-12-28", agrupar="impressora")
    ric = linha(r, "Ricoh (10.0.0.1)")
    assert (ric["paginas"], ric["impressao"], ric["copias"], ric["relatorios"]) == (60, 40, 15, 5)
    hp = linha(r, "HP (10.0.0.2)")
    assert (hp["paginas"], hp["impressao"], hp["copias"], hp["relatorios"], hp["com_detalhe"]) == (30, 0, 0, 0, 0)
    r = custos.relatorio("2026-12-28", "2026-12-29")                       # ontem + hoje, todas as impressoras
    assert r["total"]["paginas"] == 100 and r["total"]["impressao"] == 44 and r["total"]["copias"] == 21
    assert r["total"]["relatorios"] == 5 and r["com_detalhe"] == 1


def test_detalhe_so_vale_com_o_dia_anterior_e_registrar_exige_o_par(banco):
    a = imp("Ricoh", "10.0.0.1")
    hoje = date(2026, 12, 29)
    custos.registrar_contadores([{"id": a, "contador": 1000, "contador_impressao": 700, "contador_copias": 250}], hoje)
    custos.registrar_contadores([{"id": a, "contador": 1010, "contador_impressao": 705, "contador_copias": 255}], hoje)
    # no dia em que o detalhe começou ele cobre só parte do dia: entra só no Total, sem inventar "Relatórios"
    r = custos.relatorio("2026-12-29", "2026-12-29", agrupar="impressora")
    assert (r["linhas"][0]["impressao"], r["linhas"][0]["copias"], r["linhas"][0]["relatorios"]) == (0, 0, 0)
    assert r["linhas"][0]["paginas"] == 10 and r["com_detalhe"] == 0
    # no dia seguinte o detalhe cobre o dia inteiro
    custos.registrar_contadores([{"id": a, "contador": 1040, "contador_impressao": 720, "contador_copias": 262}], date(2026, 12, 30))
    r = custos.relatorio("2026-12-30", "2026-12-30", agrupar="impressora")
    assert (r["linhas"][0]["impressao"], r["linhas"][0]["copias"], r["linhas"][0]["relatorios"]) == (15, 7, 8)
    assert r["linhas"][0]["paginas"] == 30 and r["com_detalhe"] == 1
    # leitura sem o par completo (só impressão) não grava detalhe
    c = imp("Outra", "10.0.0.3")
    custos.registrar_contadores([{"id": c, "contador": 5, "contador_impressao": 3, "contador_copias": None}], hoje)
    assert database.listar_leituras_detalhe() and all(l[0] != c for l in database.listar_leituras_detalhe())


def test_csv_traz_impressao_copias_e_relatorios(cli):
    entrar_como(cli, "admin")
    a = database.criar_impressora({"nome": "R", "ip": "10.0.0.1", "empresa": "Acme"})
    database.salvar_contadores([(a, "2026-12-28", 1000, 700, 250), (a, "2026-12-29", 1060, 740, 265)])
    texto = cli.get("/custos/relatorio.csv?de=2026-12-29&ate=2026-12-29&agrupar=empresa").get_data(as_text=True)
    assert "Impressão;Cópias;Relatórios;Total de páginas" in texto and "Acme;1;40;15;5;60;1060" in texto


def test_migracao_apaga_detalhe_antigo_exceto_ricoh_e_brother(tmp_path, monkeypatch):
    import sqlite3
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "t.db"))
    database.init_db()
    a = imp("Sam", "10.0.0.1", modelo="Samsung M4070FR")
    b = imp("Ric", "10.0.0.2", modelo="Ricoh SP 3710SF")
    database.salvar_contadores([(a, "2026-12-29", 1000, 700, 250), (b, "2026-12-29", 2000, 1500, 400)])
    with sqlite3.connect(str(tmp_path / "t.db")) as c:                 # simula banco anterior à correção
        c.execute("ALTER TABLE contador_paginas DROP COLUMN detalhe_v2")
        c.execute("ALTER TABLE contador_paginas DROP COLUMN detalhe_v3")
    database.init_db()
    det = {l[0]: l for l in database.listar_leituras_detalhe()}
    assert a not in det and b in det
    assert [l[2] for l in database.listar_leituras() if l[0] == a] == [1000]            # o total não muda


def test_ordenacao_alfabetica_por_padrao_e_por_paginas_ou_custo(banco):
    database.criar_preco("", 0.10, "2026-01-01")
    a = imp("Zebra", "10.0.0.1")
    b = imp("árvore", "10.0.0.2")
    c = imp("Mouse", "10.0.0.3")
    database.salvar_contadores([(a, "2026-12-14", 100), (a, "2026-12-15", 150),    # 50 páginas
                                (b, "2026-12-14", 100), (b, "2026-12-15", 110),    # 10
                                (c, "2026-12-14", 100), (c, "2026-12-15", 400)])   # 300
    nomes = lambda **k: [l["grupo"].split(" (")[0] for l in custos.relatorio("2026-12-15", "2026-12-15", agrupar="impressora", **k)["linhas"]]
    assert nomes() == ["árvore", "Mouse", "Zebra"]                       # alfabética, sem ligar para acento/caixa
    assert nomes(ordenar="paginas") == ["Mouse", "Zebra", "árvore"]
    assert nomes(ordenar="custo") == ["Mouse", "Zebra", "árvore"]
    assert nomes(ordenar="invalida") == ["árvore", "Mouse", "Zebra"]


def test_filtros_de_custos_nao_trazem_o_que_so_existe_em_etiqueta(cli):
    entrar_como(cli, "admin")
    for t, n in (("modelos", "Brother A4"), ("modelos", "TSC ME240"), ("empresas", "Acme"), ("empresas", "SoEtiqueta")):
        database.criar_item(t, n)
    database.criar_impressora({"nome": "A4", "ip": "10.0.0.1", "modelo": "Brother A4", "empresa": "Acme"})
    database.criar_impressora({"nome": "Et", "ip": "10.0.0.2", "tipo": "etiqueta", "modelo": "TSC ME240", "empresa": "SoEtiqueta"})
    d = cli.get("/custos/filtros").get_json()
    assert d["modelos"] == ["Brother A4"] and d["empresas"] == ["Acme"]


def test_csv_por_impressora_nao_tem_coluna_impressoras(cli):
    entrar_como(cli, "admin")
    a = database.criar_impressora({"nome": "R", "ip": "10.0.0.1"})
    database.salvar_contadores([(a, "2026-12-28", 1000), (a, "2026-12-29", 1060)])
    texto = cli.get("/custos/relatorio.csv?de=2026-12-29&ate=2026-12-29&agrupar=impressora").get_data(as_text=True)
    cab = texto.lstrip("\ufeff").splitlines()[0]
    assert cab.startswith("Impressora;Impressão;Cópias") and "Impressoras" not in cab

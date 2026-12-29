"""Listas de Empresas, Departamentos e Modelos: duplicados por maiúscula/acento, renomear, excluir, migração e rotas."""
import sqlite3

import pytest

import database
from tests.auth_helpers import entrar_como


@pytest.fixture
def banco(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "t.db"))
    database.init_db()
    return tmp_path


def nomes(tipo):
    return [i["nome"] for i in database.listar_itens(tipo)]


def test_operacional_e_Operacional_sao_o_mesmo_item(banco):
    database.criar_item("departamentos", "OPERACIONAL")
    for variante in ("Operacional", "  operacional ", "Operacíonal".replace("í", "i")):
        with pytest.raises(database.ItemDuplicado):
            database.criar_item("departamentos", variante)
    assert nomes("departamentos") == ["OPERACIONAL"]


def test_acento_e_maiuscula_nao_criam_item_repetido(banco):
    database.criar_item("departamentos", "Administração")
    with pytest.raises(database.ItemDuplicado):
        database.criar_item("departamentos", "ADMINISTRACAO")


def test_nome_vazio_ou_enorme_e_rejeitado(banco):
    with pytest.raises(database.CadastroErro):
        database.criar_item("empresas", "   ")
    with pytest.raises(database.CadastroErro):
        database.criar_item("empresas", "x" * 81)


def test_impressora_guarda_o_nome_canonico_da_lista(banco):
    database.criar_item("departamentos", "Operacional")
    iid = database.criar_impressora({"nome": "P", "ip": "10.0.0.1", "departamento": "OPERACIONAL"})
    assert database.buscar_por_id(iid)["departamento"] == "Operacional"


def test_renomear_acompanha_as_impressoras_e_aceita_mudar_so_a_caixa(banco):
    item = database.criar_item("empresas", "acme")
    iid = database.criar_impressora({"nome": "P", "ip": "10.0.0.1", "empresa": "acme"})
    database.renomear_item("empresas", item["id"], "ACME")
    assert nomes("empresas") == ["ACME"]
    assert database.buscar_por_id(iid)["empresa"] == "ACME"


def test_renomear_para_nome_que_ja_existe_e_recusado(banco):
    database.criar_item("empresas", "A")
    b = database.criar_item("empresas", "B")
    with pytest.raises(database.ItemDuplicado):
        database.renomear_item("empresas", b["id"], "a")


def test_excluir_em_uso_exige_confirmacao_e_depois_limpa_a_impressora(banco):
    item = database.criar_item("modelos", "Ricoh X")
    iid = database.criar_impressora({"nome": "P", "ip": "10.0.0.1", "modelo": "Ricoh X"})
    with pytest.raises(database.ItemEmUso) as e:
        database.excluir_item("modelos", item["id"])
    assert e.value.n == 1
    database.excluir_item("modelos", item["id"], forcar=True)
    assert nomes("modelos") == [] and database.buscar_por_id(iid)["modelo"] == ""


def test_excluir_sem_uso_nao_pede_confirmacao(banco):
    item = database.criar_item("departamentos", "TI")
    database.excluir_item("departamentos", item["id"])
    assert nomes("departamentos") == []


def test_modelo_do_snmp_nao_entra_na_lista_nem_no_cadastro(banco):
    iid = database.criar_impressora({"nome": "P", "ip": "10.0.0.1"})
    database.salvar_dados_descobertos([(iid, {"modelo": "Samsung M4070FR", "serial": "SN9"})])
    assert nomes("modelos") == []
    salvo = database.listar_impressoras(apenas_ativas=False)[0]
    assert salvo["modelo"] == "" and salvo["serial"] == "SN9"


def test_migracao_descarta_setor_junta_grafias_e_e_repetivel(tmp_path, monkeypatch):
    caminho = str(tmp_path / "velho.db")
    con = sqlite3.connect(caminho)
    con.executescript("""
        CREATE TABLE impressoras (id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL, ip TEXT NOT NULL UNIQUE,
            community TEXT DEFAULT 'public', modelo TEXT DEFAULT '', setor TEXT DEFAULT '', empresa TEXT DEFAULT '',
            serial TEXT DEFAULT '', mac TEXT DEFAULT '', tipo TEXT DEFAULT 'toner', ativo INTEGER DEFAULT 1);
        INSERT INTO impressoras (nome, ip, setor, empresa, modelo) VALUES
          ('a','10.0.0.1','OPERACIONAL','PSSM','M4070'), ('b','10.0.0.2','Operacional','pssm','m4070'),
          ('c','10.0.0.3','TI','Pssm','M4070');
    """)
    con.commit(); con.close()
    monkeypatch.setattr(database, "DB_PATH", caminho)
    database.init_db(); database.init_db()
    imps = database.listar_impressoras(apenas_ativas=False)
    assert {i["empresa"] for i in imps} == {nomes("empresas")[0]} and len(nomes("empresas")) == 1
    assert len(nomes("modelos")) == 1
    assert all(i["departamento"] == "" for i in imps) and nomes("departamentos") == []
    assert "setor" not in imps[0]


# ─── HTTP ────────────────────────────────────────────────

@pytest.fixture
def cli(banco, monkeypatch):
    import app as app_mod
    import routes.cadastros as rc
    import routes.crud as rcrud
    for modulo in (rc, rcrud):                              # não acorda o poller dos outros testes
        monkeypatch.setattr(modulo, "invalidar", lambda: None)
    app_mod.app.config["TESTING"] = True
    return app_mod.app.test_client()


def test_so_editor_ou_admin_mexe_nas_listas(cli):
    assert cli.get("/gerenciar/cadastros/empresas").status_code == 401
    entrar_como(cli, "visualizador")
    assert cli.get("/gerenciar/cadastros/empresas").status_code == 403
    assert cli.post("/gerenciar/cadastros/empresas", json={"nome": "X"}).status_code == 403


def test_fluxo_http_criar_duplicado_renomear_excluir(cli):
    entrar_como(cli, "editor")
    r = cli.post("/gerenciar/cadastros/departamentos", json={"nome": "OPERACIONAL"})
    assert r.status_code == 201
    assert cli.post("/gerenciar/cadastros/departamentos", json={"nome": "Operacional"}).status_code == 409
    assert cli.get("/gerenciar/cadastros/coisas").status_code == 404
    iid = r.get_json()["id"]
    assert cli.put(f"/gerenciar/cadastros/departamentos/{iid}", json={"nome": "Operações"}).status_code == 200
    assert cli.delete(f"/gerenciar/cadastros/departamentos/{iid}").status_code == 200
    assert cli.get("/gerenciar/cadastros/departamentos").get_json()["itens"] == []


def test_impressora_so_aceita_o_que_esta_na_lista_e_excluir_em_uso_da_409(cli):
    entrar_como(cli, "editor")
    dados = {"nome": "P", "ip": "10.1.1.1", "tipo": "etiqueta", "departamento": "Financeiro"}
    r = cli.post("/gerenciar/impressoras", json=dados)
    assert r.status_code == 400 and "cadastre" in r.get_json()["erro"].lower()
    item = cli.post("/gerenciar/cadastros/departamentos", json={"nome": "Financeiro"}).get_json()
    assert cli.post("/gerenciar/impressoras", json=dados).status_code in (200, 201)
    r = cli.delete(f"/gerenciar/cadastros/departamentos/{item['id']}")
    assert r.status_code == 409 and r.get_json()["em_uso"] == 1
    assert cli.delete(f"/gerenciar/cadastros/departamentos/{item['id']}?forcar=1").status_code == 200

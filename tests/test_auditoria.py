"""Log de auditoria: o que é registrado, quem pode ver e como se filtra."""
import pytest

import database
from tests.auth_helpers import entrar_como


@pytest.fixture
def banco(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "t.db"))
    database.init_db()
    return tmp_path


@pytest.fixture
def cli(banco, monkeypatch):
    import app as app_mod
    import routes.crud as rcrud
    import routes.cadastros as rc
    for modulo in (rc, rcrud):
        monkeypatch.setattr(modulo, "invalidar", lambda: None)
    app_mod.app.config["TESTING"] = True
    return app_mod.app.test_client()


def acoes():
    itens, *_ = database.listar_auditoria(limite=200)
    return [(i["acao"], i["alvo"], i["detalhe"]) for i in reversed(itens)]


def test_so_admin_ve_a_auditoria(cli):
    assert cli.get("/auditoria").status_code == 401
    entrar_como(cli, "editor")
    assert cli.get("/auditoria").status_code == 403
    entrar_como(cli, "admin")
    assert cli.get("/auditoria").status_code == 200


def test_impressora_criada_editada_e_excluida_ficam_registradas_com_o_que_mudou(cli):
    entrar_como(cli, "editor")
    database.criar_item("empresas", "Acme"); database.criar_item("empresas", "Beta")
    r = cli.post("/gerenciar/impressoras", json={"nome": "P1", "ip": "10.0.0.1", "tipo": "etiqueta", "empresa": "Acme"})
    iid = r.get_json()["id"]
    cli.put(f"/gerenciar/impressoras/{iid}", json={"nome": "P1", "ip": "10.0.0.1", "tipo": "etiqueta",
                                                    "empresa": "Beta", "community": "outra"})
    cli.delete(f"/gerenciar/impressoras/{iid}")
    (a1, alvo1, d1), (a2, _, d2), (a3, _, _) = [x for x in acoes() if x[0].startswith("impressora")]
    assert (a1, alvo1) == ("impressora_criada", "P1 (10.0.0.1)") and "empresa: Acme" in d1
    assert a2 == "impressora_editada" and "empresa: Acme → Beta" in d2 and "community alterada" in d2 and "outra" not in d2
    assert a3 == "impressora_excluida"
    itens, *_ = database.listar_auditoria()
    assert {i["usuario"] for i in itens} == {"teste_editor"}


def test_cadastros_usuarios_precos_e_alertas_sao_registrados_sem_segredos(cli):
    entrar_como(cli, "admin")
    item = cli.post("/gerenciar/cadastros/departamentos", json={"nome": "TI"}).get_json()
    cli.put(f"/gerenciar/cadastros/departamentos/{item['id']}", json={"nome": "Tecnologia"})
    cli.delete(f"/gerenciar/cadastros/departamentos/{item['id']}")
    cli.post("/custos/precos", json={"valor": 0.05, "desde": "2026-12-01"})
    cli.post("/notificacao/config", json={"webhook_url": "https://exemplo.com/segredo-123", "email_senha": "supersecreta",
                                           "nivel_alerta": "baixo"})
    cli.post("/usuarios", json={"usuario": "maria", "senha": "senhaforte1", "papel": "editor"})
    todos = acoes()
    nomes = [a for a, _, _ in todos]
    for esperado in ("cadastro_criado", "cadastro_renomeado", "cadastro_excluido", "preco_definido",
                     "alertas_config", "usuario_criado"):
        assert esperado in nomes, esperado
    texto = " ".join(" ".join(t) for t in todos)
    assert "segredo-123" not in texto and "supersecreta" not in texto and "senhaforte1" not in texto
    assert next(d for a, _, d in todos if a == "cadastro_renomeado") == "Departamento: TI → Tecnologia"
    assert "webhook_url" in next(d for a, _, d in todos if a == "alertas_config")


def test_login_recusado_entra_no_log(cli):
    entrar_como(cli, "admin")
    cli.post("/auth/login", json={"usuario": "quemsou", "senha": "x"})
    nomes = [a for a, _, _ in acoes()]
    assert "login_falha" in nomes


def test_listagem_filtra_pagina_e_busca(cli):
    for i in range(7):
        database.registrar_auditoria("ana" if i % 2 else "bia", "impressora_criada" if i < 4 else "cadastro_criado",
                                     f"alvo{i}", f"detalhe{i}")
    entrar_como(cli, "admin")
    j = cli.get("/auditoria?limite=3&pagina=3").get_json()
    assert j["total"] == 7 and j["paginas"] == 3 and len(j["itens"]) == 1
    assert cli.get("/auditoria?usuario=ANA").get_json()["total"] == 3
    assert cli.get("/auditoria?acao=cadastro_criado").get_json()["total"] == 3
    assert cli.get("/auditoria?q=alvo5").get_json()["total"] == 1
    assert cli.get("/auditoria?q=%25").get_json()["total"] == 0          # % não vira curinga
    assert cli.get("/auditoria?de=lixo&limite=abc").status_code == 200
    j = cli.get("/auditoria").get_json()
    assert j["usuarios"] == ["ana", "bia"] and set(j["acoes"]) == {"impressora_criada", "cadastro_criado"}


def test_limpeza_remove_so_o_antigo(banco):
    database.registrar_auditoria("a", "x")
    with database.get_conn() as c:
        c.execute("INSERT INTO auditoria (quando, usuario, acao) VALUES (datetime('now','localtime','-400 days'),'a','velho')")
    assert database.limpar_auditoria_antiga(365) == 1
    assert [i["acao"] for i in database.listar_auditoria()[0]] == ["x"]

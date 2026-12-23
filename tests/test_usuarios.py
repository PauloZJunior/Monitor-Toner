"""Administração de usuários + matriz de permissões do aplicativo inteiro (negado por padrão)."""
import pytest

import database
import routes.auth as auth
from tests.auth_helpers import entrar_como
from tests.test_login import BcryptFalso


@pytest.fixture
def app_real(monkeypatch, tmp_path):
    import app as app_mod
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "u.db"))
    database.init_db()
    monkeypatch.setattr(auth, "bcrypt", BcryptFalso)
    monkeypatch.setattr(auth, "DELAY_FALHA", 0)
    auth._tentativas_login.clear()
    database.criar_impressora({"nome": "P1", "ip": "10.0.0.9"})
    app_mod.app.config["TESTING"] = True
    return app_mod.app


def cliente(app, papel=None, usuario=None):
    c = app.test_client()
    if papel:
        entrar_como(c, papel, usuario)
    return c


# ── matriz: quem pode o quê ─────────────────────────────────────
# (método, rota, corpo, papel mínimo)
ROTAS = [
    ("GET",    "/api/impressoras",               None, "visualizador"),
    ("GET",    "/api/exportar/csv",              None, "visualizador"),
    ("GET",    "/gerenciar/impressoras",         None, "visualizador"),
    ("GET",    "/historico/impressoras/1",       None, "visualizador"),
    ("GET",    "/gerenciar/impressoras/1",       None, "editor"),
    ("POST",   "/gerenciar/impressoras",         {"nome": "N", "ip": "10.0.0.50"}, "editor"),
    ("PUT",    "/gerenciar/impressoras/1",       {"nome": "P1b", "ip": "10.0.0.9"}, "editor"),
    ("POST",   "/api/despertar",                 {}, "editor"),
    ("GET",    "/api/impressoras/10.0.0.9/status", None, "editor"),
    ("GET",    "/notificacao/config",            None, "admin"),
    ("POST",   "/notificacao/config",            {"nivel_alerta": "baixo"}, "admin"),
    ("POST",   "/notificacao/testar/email",      {}, "admin"),
    ("POST",   "/notificacao/testar/webhook",    {}, "admin"),
    ("GET",    "/usuarios",                      None, "admin"),
    ("POST",   "/usuarios",                      {"usuario": "novo1", "senha": "senha-boa-1"}, "admin"),
    ("DELETE", "/gerenciar/impressoras/1",       None, "editor"),
]
NIVEL = {"visualizador": 0, "editor": 1, "admin": 2}


@pytest.mark.parametrize("metodo,rota,corpo,minimo", ROTAS)
def test_sem_login_tudo_da_401(app_real, metodo, rota, corpo, minimo):
    r = cliente(app_real).open(rota, method=metodo, json=corpo)
    assert r.status_code == 401, rota


ABAIXO = [(m, r, c, mn, p) for (m, r, c, mn) in ROTAS for p in ("visualizador", "editor") if NIVEL[p] < NIVEL[mn]]


@pytest.mark.parametrize("metodo,rota,corpo,minimo,papel", ABAIXO)
def test_papel_menor_que_o_exigido_da_403(app_real, metodo, rota, corpo, minimo, papel):
    r = cliente(app_real, papel).open(rota, method=metodo, json=corpo)
    assert r.status_code == 403, f"{papel} em {rota}"
    assert r.get_json()["papel_necessario"] == minimo


@pytest.mark.parametrize("metodo,rota,corpo,minimo", [x for x in ROTAS if x[1] not in ("/api/despertar",)])
def test_papel_suficiente_nao_e_barrado(app_real, monkeypatch, metodo, rota, corpo, minimo):
    import routes.api as api
    monkeypatch.setattr(api.poller, "obter_payload", lambda forcar=False: ({"impressoras": []}, 0))
    monkeypatch.setattr(api.poller, "consultar_uma", lambda imp: {})
    monkeypatch.setattr("routes.notificacao.testar_email", lambda cfg: (True, "ok"))
    monkeypatch.setattr("routes.notificacao.testar_webhook", lambda cfg: (True, "ok"))
    r = cliente(app_real, "admin").open(rota, method=metodo, json=corpo)
    assert r.status_code not in (401, 403), (rota, r.status_code)


def test_despertar_liberado_para_editor(app_real, monkeypatch):
    import routes.api as api
    monkeypatch.setattr(api, "_despertar_ultimo", 0.0)
    monkeypatch.setattr(api, "despertar_impressora", lambda imp: {"ip": imp["ip"], "nome": "x", "acordou": True})
    assert cliente(app_real, "editor").post("/api/despertar").status_code == 200


def test_visualizador_nao_altera_nada_mesmo_chamando_a_api_direto(app_real):
    c = cliente(app_real, "visualizador")
    assert c.post("/gerenciar/impressoras", json={"nome": "X", "ip": "10.0.0.77"}).status_code == 403
    assert c.delete("/gerenciar/impressoras/1").status_code == 403
    assert len(database.listar_impressoras(apenas_ativas=False)) == 1


def test_endpoint_novo_sem_decorator_nasce_protegido(app_real):
    """A regra "negado por padrão" (before_request do app) vale para qualquer rota nova."""
    from flask import Flask
    import app as app_mod
    outro = Flask(__name__)
    outro.secret_key = "teste"
    outro.before_request(app_mod.exigir_login)

    @outro.route("/rota-nova-esquecida")
    def esquecida():
        return "segredo"

    assert outro.test_client().get("/rota-nova-esquecida").status_code == 401
    c = outro.test_client()
    entrar_como(c, "visualizador")
    assert c.get("/rota-nova-esquecida").status_code == 200


def test_publicos_continuam_publicos(app_real):
    c = cliente(app_real)
    assert c.get("/").status_code == 200
    assert c.get("/healthz").status_code == 200
    assert c.get("/static/favicon.svg").status_code == 200
    assert c.get("/auth/status").get_json() == {"autenticado": False}
    assert c.get("/metrics").status_code == 401                      # confere a própria credencial


def test_metrics_aceita_admin_mas_nao_editor(app_real):
    assert cliente(app_real, "editor").get("/metrics").status_code == 401
    assert cliente(app_real, "admin").get("/metrics").status_code == 200


def test_pagina_inicial_nao_traz_dados_de_impressoras(app_real):
    html = cliente(app_real).get("/").get_data(as_text=True)
    assert "P1" not in html and "10.0.0.9" not in html


# ── API de usuários ─────────────────────────────────────────────
def novo(c, usuario="maria", papel="editor", senha="senha-boa-1", nome="Maria"):
    return c.post("/usuarios", json={"usuario": usuario, "senha": senha, "papel": papel, "nome": nome})


def test_admin_cria_lista_e_o_novo_usuario_consegue_entrar(app_real):
    adm = cliente(app_real, "admin", "chefe")
    r = novo(adm)
    assert r.status_code == 201
    lista = adm.get("/usuarios").get_json()
    assert {u["usuario"] for u in lista["usuarios"]} == {"chefe", "maria"}
    assert all("senha_hash" not in u for u in lista["usuarios"])
    assert set(lista["papeis"]) == {"visualizador", "editor", "admin"} and lista["voce"]
    c = app_real.test_client()
    r = c.post("/auth/login", json={"usuario": "Maria", "senha": "senha-boa-1"})
    assert r.status_code == 200 and r.get_json()["papel"] == "editor"
    assert c.post("/gerenciar/impressoras", json={"nome": "X", "ip": "10.0.0.88"}).status_code == 201
    assert c.get("/usuarios").status_code == 403


@pytest.mark.parametrize("corpo,codigo", [
    ({"usuario": "ab", "senha": "senha-boa-1"}, 400),                     # curto
    ({"usuario": "Com Espaco", "senha": "senha-boa-1"}, 400),
    ({"usuario": "../etc", "senha": "senha-boa-1"}, 400),
    ({"usuario": "ok.user", "senha": "curta"}, 400),
    ({"usuario": "ok.user", "senha": "senha-boa-1", "papel": "root"}, 400),
    ({"usuario": 5, "senha": "senha-boa-1"}, 400),
    ({"usuario": "ok.user", "senha": "senha-boa-1", "nome": ["x"]}, 400),
])
def test_criar_usuario_valida_dados(app_real, corpo, codigo):
    assert cliente(app_real, "admin").post("/usuarios", json=corpo).status_code == codigo


def test_usuario_repetido_da_409_ignorando_maiusculas(app_real):
    adm = cliente(app_real, "admin", "chefe")
    assert novo(adm, "maria").status_code == 201
    assert novo(adm, "maria").status_code == 409
    assert novo(adm, "chefe").status_code == 409


def test_mudar_papel_bloquear_e_desbloquear(app_real):
    adm = cliente(app_real, "admin", "chefe")
    uid = novo(adm, papel="visualizador").get_json()["id"]
    assert adm.put(f"/usuarios/{uid}", json={"papel": "editor"}).status_code == 200
    assert database.buscar_usuario("maria")["papel"] == "editor"
    assert adm.put(f"/usuarios/{uid}", json={"ativo": False}).status_code == 200
    r = app_real.test_client().post("/auth/login", json={"usuario": "maria", "senha": "senha-boa-1"})
    assert r.status_code == 403 and "bloqueado" in r.get_json()["erro"]
    assert adm.put(f"/usuarios/{uid}", json={"ativo": True, "nome": "Maria S."}).status_code == 200
    assert app_real.test_client().post("/auth/login", json={"usuario": "maria", "senha": "senha-boa-1"}).status_code == 200
    assert database.buscar_usuario("maria")["nome"] == "Maria S."


@pytest.mark.parametrize("corpo", [{"papel": "deus"}, {"ativo": "sim"}, {"nome": 5}])
def test_atualizar_recusa_dados_invalidos(app_real, corpo):
    adm = cliente(app_real, "admin", "chefe")
    uid = novo(adm).get_json()["id"]
    assert adm.put(f"/usuarios/{uid}", json=corpo).status_code == 400


def test_ninguem_se_tranca_para_fora(app_real):
    adm = cliente(app_real, "admin", "chefe")
    eu = database.buscar_usuario("chefe")["id"]
    assert adm.put(f"/usuarios/{eu}", json={"ativo": False}).status_code == 409
    assert adm.put(f"/usuarios/{eu}", json={"papel": "editor"}).status_code == 409
    assert adm.delete(f"/usuarios/{eu}").status_code == 409
    assert adm.post(f"/usuarios/{eu}/senha", json={"senha": "outra-senha-1"}).status_code == 409
    assert adm.put(f"/usuarios/{eu}", json={"nome": "Chefe Novo"}).status_code == 200     # nome pode


def test_sempre_sobra_um_admin_ativo(app_real):
    a1 = cliente(app_real, "admin", "chefe")
    uid2 = novo(a1, "segundo", "admin").get_json()["id"]
    a2 = cliente(app_real, "admin", "segundo")
    # a2 bloqueia a1; a1 (já com sessão) cai; ninguém consegue tirar o último
    assert a2.put(f"/usuarios/{database.buscar_usuario('chefe')['id']}", json={"ativo": False}).status_code == 200
    assert a1.get("/usuarios").status_code == 401
    with pytest.raises(database.UsuarioErro):
        database.atualizar_usuario(uid2, papel="editor")
    with pytest.raises(database.UsuarioErro):
        database.excluir_usuario(uid2)


def test_redefinir_senha_derruba_sessoes_e_vale_a_nova(app_real):
    adm = cliente(app_real, "admin", "chefe")
    uid = novo(adm).get_json()["id"]
    maria = app_real.test_client()
    maria.post("/auth/login", json={"usuario": "maria", "senha": "senha-boa-1"})
    assert maria.get("/api/impressoras").status_code != 401
    assert adm.post(f"/usuarios/{uid}/senha", json={"senha": "curta"}).status_code == 400
    assert adm.post(f"/usuarios/{uid}/senha", json={"senha": "senha-nova-22"}).status_code == 200
    assert maria.get("/api/impressoras").status_code == 401
    assert app_real.test_client().post("/auth/login", json={"usuario": "maria", "senha": "senha-boa-1"}).status_code == 403
    assert app_real.test_client().post("/auth/login", json={"usuario": "maria", "senha": "senha-nova-22"}).status_code == 200


def test_excluir_usuario_e_404_para_inexistente(app_real):
    adm = cliente(app_real, "admin", "chefe")
    uid = novo(adm).get_json()["id"]
    assert adm.delete(f"/usuarios/{uid}").status_code == 200
    assert adm.delete(f"/usuarios/{uid}").status_code == 404
    assert adm.put("/usuarios/9999", json={"nome": "x"}).status_code == 404
    assert adm.post("/usuarios/9999/senha", json={"senha": "senha-nova-22"}).status_code == 404


# ── primeiro administrador ──
def test_admin_inicial_vem_do_hash_do_ambiente(monkeypatch, tmp_path):
    import app as app_mod
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "i.db"))
    database.init_db()
    monkeypatch.setattr(app_mod, "ADMIN_PASSWORD_HASH", "hash:antiga-senha")
    monkeypatch.setattr(app_mod, "ADMIN_USER", "admin")
    app_mod.criar_admin_inicial()
    u = database.buscar_usuario("admin")
    assert u["papel"] == "admin" and u["senha_hash"] == "hash:antiga-senha" and u["ativo"] == 1
    app_mod.criar_admin_inicial()                                   # segunda vez: não duplica
    assert database.contar_usuarios() == 1


def test_sem_usuarios_e_sem_hash_apenas_avisa(monkeypatch, tmp_path, caplog):
    import app as app_mod
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "v.db"))
    database.init_db()
    monkeypatch.setattr(app_mod, "ADMIN_PASSWORD_HASH", None)
    app_mod.criar_admin_inicial()
    assert database.contar_usuarios() == 0 and "ADMIN_PASSWORD_HASH" in caplog.text


def test_admin_inicial_nao_volta_depois_de_apagado(monkeypatch, tmp_path):
    """O hash do .env só vale com o banco vazio: apagar/trocar o admin não o ressuscita."""
    import app as app_mod
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "w.db"))
    database.init_db()
    monkeypatch.setattr(app_mod, "ADMIN_PASSWORD_HASH", "hash:x")
    database.criar_usuario("outro", "hash:y", "admin")
    app_mod.criar_admin_inicial()
    assert database.buscar_usuario("admin") is None

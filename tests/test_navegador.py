"""
Teste de ponta a ponta num navegador de verdade (Chrome headless via Playwright).

Sobe o aplicativo, entra pela tela de login e exercita o painel: permissões por papel, tela de
usuários, cadastro e exclusão de impressora. Falha se QUALQUER erro de JavaScript aparecer no console.
Só roda onde há Playwright + Chrome (no CI normal é pulado).
"""
import os
import shutil
import threading

import pytest

playwright = pytest.importorskip("playwright.sync_api")
expect = playwright.expect

CHROME = next((p for p in (os.environ.get("CHROME_BIN"), shutil.which("google-chrome"),
                           shutil.which("chromium"), shutil.which("chromium-browser")) if p), None)
if not CHROME:
    pytest.skip("Chrome/Chromium não encontrado", allow_module_level=True)

import database
import routes.auth as auth
from tests.test_login import BcryptFalso


@pytest.fixture(scope="module")
def servidor(tmp_path_factory):
    os.environ["MONITOR_POLLER"] = "0"
    import app as app_mod
    from werkzeug.serving import make_server
    mp = pytest.MonkeyPatch()
    mp.setattr(database, "DB_PATH", str(tmp_path_factory.mktemp("nav") / "nav.db"))
    mp.setattr(auth, "bcrypt", BcryptFalso)
    mp.setattr(auth, "DELAY_FALHA", 0)
    database.init_db()
    database.criar_usuario("admin", "hash:admin123", "admin", "Administrador")
    database.criar_impressora({"nome": "Impressora Teste", "ip": "127.0.0.1", "tipo": "etiqueta"})
    hid = database.criar_impressora({"nome": "Toner Historico", "ip": "10.255.255.254", "tipo": "toner", "empresa": "Acme"})
    for pct in (90, 80, 70, 60, 50):                      # histórico para o gráfico e o sparkline
        database.salvar_historico(hid, pct, "ok", 12)
    srv = make_server("127.0.0.1", 0, app_mod.app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()
    mp.undo()


@pytest.fixture()
def pagina(servidor):
    with playwright.sync_playwright() as p:
        nav = p.chromium.launch(executable_path=CHROME, headless=True, args=["--no-sandbox"])
        ctx = nav.new_context(viewport={"width": 1400, "height": 900})
        pg = ctx.new_page()
        pg.erros = []
        pg.on("pageerror", lambda e: pg.erros.append(f"pageerror: {e}"))
        pg.on("console", lambda m: m.type == "error" and pg.erros.append(f"console: {m.text}"))
        pg.base = servidor
        yield pg
        nav.close()


def entrar(pg, usuario, senha):
    pg.goto(pg.base)
    pg.wait_for_selector("#authModal:not(.hidden)")
    pg.fill("#authUsuario", usuario)
    pg.fill("#authSenha", senha)
    pg.click("#btnConfirmarSenha")
    pg.wait_for_selector("#authModal.hidden", state="attached")


def sair(pg):
    pg.click("#btnLogout")
    pg.wait_for_selector("#authModal:not(.hidden)")


def visivel(pg, seletor):
    return pg.locator(seletor).is_visible()


def erros_de_rede_esperados(erros):
    """401 antes do login é o comportamento correto (o navegador loga como erro de console)."""
    return [e for e in erros if "401" not in e and "403" not in e]


def test_fluxo_completo(pagina):
    pg = pagina
    # ── sem login: só a tela de login, sem dados ──
    pg.goto(pg.base)
    pg.wait_for_selector("#authModal:not(.hidden)")
    assert pg.locator(".card, .printer-card").count() == 0
    assert "Impressora Teste" not in pg.content()

    # login errado
    pg.fill("#authUsuario", "admin"); pg.fill("#authSenha", "errada"); pg.click("#btnConfirmarSenha")
    pg.wait_for_selector("#authError:not(.hidden)")
    assert "incorretos" in pg.inner_text("#authErrorMsg")
    # Esc não fecha a tela de login
    pg.keyboard.press("Escape")
    assert visivel(pg, "#authModal")

    # ── admin ──
    pg.fill("#authSenha", "admin123"); pg.press("#authSenha", "Enter")
    pg.wait_for_selector("#authModal.hidden", state="attached")
    pg.wait_for_selector("text=Impressora Teste")
    assert "Administrador" in pg.inner_text("#authNome")
    for b in ("#btnUsuarios", "#btnNotificacoes", "#btnGerenciar"):
        assert visivel(pg, b), b

    # tela de usuários: cria editor e visualizador
    pg.click("#btnUsuarios")
    pg.wait_for_selector("#usuariosLista .usuario-row")
    for nome, papel in (("maria", "editor"), ("joao", "visualizador")):
        pg.fill("#uUsuario", nome); pg.fill("#uNome", nome.title()); pg.fill("#uSenha", f"{nome}-senha-1")
        pg.select_option("#uPapel", papel)
        pg.click("#btnCriarUsuario")
        pg.wait_for_selector(f"#usuariosLista :text('{nome}')")
    assert pg.locator("#usuariosLista .usuario-row").count() == 3
    # a própria linha do admin não tem ações nem troca de papel
    linha_admin = pg.locator("#usuariosLista .usuario-row", has_text="(você)")
    assert linha_admin.locator("select").is_disabled() and linha_admin.locator("button").count() == 0
    # bloquear e desbloquear o joão
    linha_joao = pg.locator("#usuariosLista .usuario-row", has_text="Joao")
    linha_joao.get_by_text("Bloquear", exact=True).click()
    pg.wait_for_selector("#usuariosLista .usuario-row.bloqueado")
    pg.locator("#usuariosLista .usuario-row", has_text="Joao").get_by_text("Desbloquear").click()
    pg.wait_for_selector("#usuariosLista .usuario-row.bloqueado", state="detached")
    # muda o papel do joão pelo select e volta
    pg.locator("#usuariosLista .usuario-row", has_text="Joao").locator("select").select_option("editor")
    pg.wait_for_selector("#usuariosAlert:has-text('Permissão atualizada')")
    pg.locator("#usuariosLista .usuario-row", has_text="Joao").locator("select").select_option("visualizador")
    expect(pg.locator("#usuariosAlertMsg")).to_have_text("Permissão atualizada")
    expect(pg.locator("#usuariosLista .usuario-row", has_text="Joao").locator("select")).to_have_value("visualizador")
    # Esc fecha a tela de usuários
    pg.keyboard.press("Escape")
    assert not visivel(pg, "#usuariosBackdrop")

    # minha senha: validações do formulário
    pg.click("#btnMinhaSenha")
    pg.fill("#senhaAtual", "admin123"); pg.fill("#senhaNova", "curta"); pg.fill("#senhaNova2", "curta")
    pg.click("#btnSalvarSenha")
    assert "pelo menos 8" in pg.inner_text("#senhaErroMsg")
    pg.click("#btnFecharSenha")

    # ── visualizador: só vê ──
    sair(pg)
    entrar(pg, "joao", "joao-senha-1")
    pg.wait_for_selector("text=Impressora Teste")
    for b in ("#btnUsuarios", "#btnNotificacoes", "#btnGerenciar", "#btnWake"):
        assert not visivel(pg, b), b
    assert "Visualizador" in pg.inner_text("#authNome")

    # ── editor: gerencia impressoras, não vê alertas/usuários ──
    sair(pg)
    entrar(pg, "maria", "maria-senha-1")
    pg.wait_for_selector("text=Impressora Teste")
    assert visivel(pg, "#btnGerenciar") and not visivel(pg, "#btnUsuarios") and not visivel(pg, "#btnNotificacoes")
    pg.click("#btnGerenciar")
    pg.wait_for_selector("#printerList .printer-row")
    pg.click("#tabBtnForm")
    pg.fill("#fNome", 'Nova "Sala" <b>1</b>'); pg.fill("#fIp", "192.0.2.10")
    pg.select_option("#fTipo", "etiqueta")
    pg.click("#btnSalvar")
    pg.wait_for_selector("#modalAlert:not(.hidden)")
    assert "alert-success" in pg.get_attribute("#modalAlert", "class"), pg.inner_text("#modalAlertMsg")
    pg.click("#tabBtnLista")
    pg.wait_for_selector("#printerList :text('Nova')")
    assert "<b>1</b>" not in pg.inner_html("#printerList")            # escapado
    # exclui pelo botão (data-acao) + confirmação
    pg.locator("#printerList .printer-row", has_text="Nova").locator("[data-acao=excluir]").click()
    pg.click("#btnConfirmOk")
    pg.wait_for_selector("#printerList .printer-row", state="attached")
    expect(pg.locator("#printerList")).not_to_contain_text("Nova")

    assert erros_de_rede_esperados(pg.erros) == [], pg.erros


def test_demais_telas_do_painel(pagina):
    """Tema, filtros, busca, ordenação, modo TV, alertas, histórico com gráfico, despertar e edição."""
    pg = pagina
    entrar(pg, "admin", "admin123")
    pg.wait_for_selector("text=Toner Historico")

    # tema claro/escuro
    antes = pg.get_attribute("html", "data-theme")
    pg.click("#btnTema")
    assert pg.get_attribute("html", "data-theme") != antes
    pg.click("#btnTema")
    assert pg.get_attribute("html", "data-theme") == antes

    # filtros e busca
    total = pg.locator("#grid > *").count()
    assert total >= 2
    pg.select_option("#selTipo", "toner")
    expect(pg.locator("#grid")).to_contain_text("Toner Historico")
    expect(pg.locator("#grid")).not_to_contain_text("Impressora Teste")
    pg.select_option("#selTipo", "")
    pg.select_option("#selEmpresa", "Acme")
    expect(pg.locator("#grid")).not_to_contain_text("Impressora Teste")
    pg.select_option("#selEmpresa", "")
    pg.fill("#searchBox", "zzzz")
    expect(pg.locator("#grid")).not_to_contain_text("Toner Historico")
    pg.fill("#searchBox", "")
    pg.select_option("#selOrdem", "nome")
    expect(pg.locator("#grid")).to_contain_text("Toner Historico")
    # as preferências ficam salvas entre visitas
    pg.select_option("#selStatus", "offline")
    pg.reload()
    pg.wait_for_selector("#authModal", state="attached")
    assert pg.input_value("#selStatus") == "offline"
    pg.select_option("#selStatus", "todos")

    # histórico com gráfico (clica no sparkline do cartão)
    pg.locator("canvas.sparkline").first.click()
    pg.wait_for_selector("#histModalBackdrop:not(.hidden)")
    expect(pg.locator("#histTitle")).to_contain_text("Toner Historico")
    pg.wait_for_selector("#histChart", state="attached")
    assert pg.evaluate("typeof Chart") == "function"
    pg.click("#btnFecharHistorico")
    assert not visivel(pg, "#histModalBackdrop")

    # alertas (admin)
    pg.click("#btnNotificacoes")
    pg.wait_for_selector("#notifModalBackdrop:not(.hidden)")
    pg.click("#btnFecharNotificacoes")
    assert not visivel(pg, "#notifModalBackdrop")

    # despertar
    pg.click("#btnWake")
    pg.wait_for_selector("#wakeToast.visible, #wakeToast:not(.hidden)", timeout=20000)

    # editar uma impressora: o formulário vem preenchido
    pg.click("#btnGerenciar")
    pg.wait_for_selector("#printerList .printer-row")
    pg.locator("#printerList .printer-row", has_text="Toner Historico").locator("[data-acao=editar]").click()
    pg.wait_for_selector("#fNome")
    assert pg.input_value("#fNome") == "Toner Historico" and pg.input_value("#fIp") == "10.255.255.254"
    pg.click("#btnCancelarForm")
    pg.click("#btnFecharModal")
    assert not visivel(pg, "#modalBackdrop")

    # modo TV
    pg.click("#btnTV")
    pg.wait_for_selector("body.modo-tv")
    pg.click("#btnTV")
    pg.wait_for_selector("body.modo-tv", state="detached")

    assert erros_de_rede_esperados(pg.erros) == [], pg.erros

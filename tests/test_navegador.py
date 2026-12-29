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
    hid = database.criar_impressora({"nome": "Toner Historico", "ip": "10.255.255.254", "tipo": "toner", "empresa": "Acme",
                                     "modelo": "Samsung M4070FR"})
    for pct in (90, 80, 70, 60, 50):                      # histórico para o gráfico e o sparkline
        database.salvar_historico(hid, pct, "ok", 12)
    from modules import poller
    poller._estado.update(payload=None, ts=0.0)           # nada de leitura em cache de outros testes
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


def filtro(pg, seletor, valor):
    """Os filtros ficam num painel que abre pelo botão Filtrar."""
    if not pg.locator("#painelFiltros").is_visible():
        pg.click("#btnFiltros")
    pg.select_option(seletor, valor)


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
    filtro(pg, "#selTipo", "toner")
    expect(pg.locator("#grid")).to_contain_text("Toner Historico")
    expect(pg.locator("#grid")).not_to_contain_text("Impressora Teste")
    filtro(pg, "#selTipo", "")
    filtro(pg, "#selEmpresa", "Acme")
    expect(pg.locator("#grid")).not_to_contain_text("Impressora Teste")
    filtro(pg, "#selEmpresa", "")
    pg.fill("#searchBox", "zzzz")
    expect(pg.locator("#grid")).not_to_contain_text("Toner Historico")
    pg.fill("#searchBox", "")
    pg.select_option("#selOrdem", "nome")
    expect(pg.locator("#grid")).to_contain_text("Toner Historico")
    # as preferências ficam salvas entre visitas
    filtro(pg, "#selStatus", "offline")
    pg.reload()
    pg.wait_for_selector("#authModal", state="attached")
    assert pg.input_value("#selStatus") == "offline"
    filtro(pg, "#selStatus", "todos")

    # filtro por modelo
    expect(pg.locator("#selModelo option", has_text="Samsung M4070FR (1)")).to_have_count(1)
    filtro(pg, "#selModelo", "Samsung M4070FR")
    expect(pg.locator("#grid")).to_contain_text("Toner Historico")
    expect(pg.locator("#grid")).not_to_contain_text("Impressora Teste")
    filtro(pg, "#selModelo", "")

    # janelas com formulário não fecham ao clicar no fundo
    for abrir, fundo in (("#btnGerenciar", "#modalBackdrop"), ("#btnUsuarios", "#usuariosBackdrop"),
                         ("#btnNotificacoes", "#notifModalBackdrop")):
        pg.click(abrir)
        pg.wait_for_selector(fundo + ":not(.hidden)")
        pg.mouse.click(5, 5)                       # canto da tela = em cima do fundo escurecido
        assert visivel(pg, fundo), fundo
        pg.click({"#modalBackdrop": "#btnFecharModal", "#usuariosBackdrop": "#btnFecharUsuarios",
                  "#notifModalBackdrop": "#btnFecharNotificacoes"}[fundo])
        assert not visivel(pg, fundo)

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


def test_filtros_na_url_contador_limpar_e_aviso_de_alteracoes(pagina):
    pg = pagina
    entrar(pg, "admin", "admin123")
    pg.wait_for_selector("text=Toner Historico")

    # o painel pode ter aberto com a lista em cache de antes da exclusão do teste anterior: atualiza e espera
    for _ in range(12):
        pg.click("#btnRefresh")
        pg.wait_for_timeout(500)
        if pg.inner_text("#s-total").strip() == "2":
            break
    expect(pg.locator("#s-total")).to_have_text("2")

    # contador e botão só aparecem com filtro; a URL acompanha os filtros
    assert not visivel(pg, "#contadorFiltro") and not visivel(pg, "#btnLimparFiltros")
    filtro(pg, "#selModelo", "Samsung M4070FR")
    expect(pg.locator("#contadorFiltro")).to_have_text("Mostrando 1 de 2")
    assert "modelo=Samsung+M4070FR" in pg.url
    assert pg.get_attribute("#btnExportar", "href").startswith("/api/exportar/csv?ids=")

    # abrir o link filtrado em outra aba já vem filtrado (e a URL vale mais que as preferências salvas)
    outra = pg.context.new_page()
    outra.goto(pg.url)
    outra.wait_for_selector("text=Toner Historico")
    expect(outra.locator("#contadorFiltro")).to_have_text("Mostrando 1 de 2")
    assert outra.input_value("#selModelo") == "Samsung M4070FR"
    outra.close()

    pg.click("#btnLimparFiltros")
    expect(pg.locator("#grid")).to_contain_text("Impressora Teste")
    assert not visivel(pg, "#btnLimparFiltros") and "modelo=" not in pg.url
    assert pg.get_attribute("#btnExportar", "href") == "/api/exportar/csv"

    # aviso de alterações não salvas: cancelar mantém a janela; confirmar descarta
    perguntas, aceitar = [], {"sim": False}
    pg.on("dialog", lambda d: (perguntas.append(d.message), d.accept() if aceitar["sim"] else d.dismiss()))
    pg.click("#btnGerenciar")
    pg.click("#tabBtnForm")
    pg.fill("#fNome", "Rascunho")
    pg.click("#btnFecharModal")
    assert len(perguntas) == 1 and visivel(pg, "#modalBackdrop") and pg.input_value("#fNome") == "Rascunho"
    aceitar["sim"] = True
    pg.click("#btnFecharModal")
    assert not visivel(pg, "#modalBackdrop")
    # reabrir: formulário limpo e fechar sem mexer em nada não pergunta
    pg.click("#btnGerenciar")
    pg.click("#tabBtnForm")
    assert pg.input_value("#fNome") == ""
    n_antes = len(perguntas)
    pg.click("#btnFecharModal")
    assert len(perguntas) == n_antes and not visivel(pg, "#modalBackdrop")
    # usuários e alertas também avisam
    pg.click("#btnUsuarios"); pg.wait_for_selector("#usuariosBackdrop:not(.hidden)")
    pg.fill("#uUsuario", "rascunho")
    aceitar["sim"] = False
    pg.click("#btnFecharUsuarios")
    assert visivel(pg, "#usuariosBackdrop") and pg.input_value("#uUsuario") == "rascunho"
    aceitar["sim"] = True
    pg.click("#btnFecharUsuarios")
    assert not visivel(pg, "#usuariosBackdrop")
    pg.click("#btnUsuarios"); pg.wait_for_selector("#usuariosBackdrop:not(.hidden)")
    assert pg.input_value("#uUsuario") == ""
    pg.click("#btnFecharUsuarios")

    with pg.expect_response(lambda r: "/notific" in r.url and r.request.method == "GET"):
        pg.click("#btnNotificacoes")                   # a janela carrega a configuração e marca "limpo" ao terminar
    pg.wait_for_selector("#notifModalBackdrop:not(.hidden)")
    pg.wait_for_timeout(300)
    pg.fill("#nSmtp", "smtp.exemplo.com")
    aceitar["sim"] = False
    pg.click("#btnCancelarNotificacoes")
    assert visivel(pg, "#notifModalBackdrop")
    aceitar["sim"] = True
    pg.click("#btnCancelarNotificacoes")
    assert not visivel(pg, "#notifModalBackdrop")
    assert erros_de_rede_esperados(pg.erros) == [], pg.erros


def test_cadastrar_listas_dropdowns_cartoes_e_titulo(pagina):
    pg = pagina
    entrar(pg, "admin", "admin123")
    pg.wait_for_selector("text=Toner Historico")
    assert "Cadastrar" in pg.text_content("#btnGerenciar")

    # cartões do resumo filtram
    pg.click(".summary-item.s-offline")
    expect(pg.locator(".summary-item.s-offline")).to_have_attribute("aria-pressed", "true")
    assert "status=offline" in pg.url
    pg.click(".summary-item.s-total")
    assert "status=" not in pg.url

    # cadastra um departamento (sem repetir por maiúscula) e usa no formulário
    pg.click("#btnGerenciar")
    pg.click("#tabBtnDepartamentos")
    pg.fill("#cadastroNovo", "OPERACIONAL")
    pg.keyboard.press("Enter")
    pg.wait_for_selector("#cadastroLista :text('OPERACIONAL')")
    pg.fill("#cadastroNovo", "Operacional")
    pg.keyboard.press("Enter")
    pg.wait_for_selector("#modalAlert.alert-danger")
    assert pg.locator("#cadastroLista .printer-row").count() == 1

    pg.click("#tabBtnForm")
    pg.fill("#fNome", "Com departamento"); pg.fill("#fIp", "192.0.2.77")
    pg.select_option("#fTipo", "etiqueta")
    expect(pg.locator("#fDepartamento option", has_text="OPERACIONAL")).to_have_count(1)
    pg.select_option("#fDepartamento", "OPERACIONAL")
    pg.click("#btnSalvar")
    pg.wait_for_selector("#modalAlert.alert-success")

    # excluir item em uso pede confirmação com a contagem
    textos = []
    pg.on("dialog", lambda d: (textos.append(d.message), d.accept()))
    pg.click("#tabBtnDepartamentos")
    pg.wait_for_selector("#cadastroLista :text('1 impressora')")
    pg.locator("#cadastroLista .printer-row").locator("[data-acao=cad-excluir]").click()
    pg.wait_for_selector("#cadastroLista .printer-row", state="detached")
    assert "1 impressora" in textos[0]
    pg.click("#btnFecharModal")

    # deixa o banco como estava para os outros testes
    import database
    for i in database.listar_impressoras(apenas_ativas=False):
        if i["nome"] == "Com departamento":
            database.excluir_impressora(i["id"])

    # título atualiza a página
    pg.click("#tituloHome")
    pg.wait_for_selector("text=Toner Historico")
    # o 409 é a recusa do nome repetido, provocada de propósito
    assert [e for e in erros_de_rede_esperados(pg.erros) if "409" not in e] == [], pg.erros


def test_custos_e_auditoria(pagina):
    import database
    pg = pagina
    entrar(pg, "admin", "admin123")
    pg.wait_for_selector("text=Toner Historico")
    ids = [i["id"] for i in database.listar_impressoras(apenas_ativas=False) if i.get("tipo") != "etiqueta"]
    database.salvar_contadores([(ids[0], "2026-12-01", 1000), (ids[0], "2026-12-10", 1100)])

    pg.click("#btnCustos")
    pg.wait_for_selector("#custosBackdrop:not(.hidden)")
    pg.select_option("#cPeriodo", "custom")
    pg.fill("#cDe", "2026-12-01"); pg.fill("#cAte", "2026-12-31")
    expect(pg.locator("#cTotalPaginas")).to_have_text("100")
    assert "sem preço" in pg.inner_text("#cLinhas") or "preço" in pg.inner_text("#cAviso")

    # define o preço padrão e vê o custo
    pg.fill("#pValor", "0,05"); pg.fill("#pDesde", "2026-01-01")
    pg.click("#cPrecoForm button[type=submit]")
    pg.wait_for_selector("#custosAlert.alert-success")
    expect(pg.locator("#cTotalCusto")).to_contain_text("5,00")
    expect(pg.locator("#cPrecosLista")).to_contain_text("vigente")
    pg.select_option("#cAgrupar", "impressora")
    expect(pg.locator("#cColuna")).to_have_text("Impressora")
    pg.click("#btnFecharCustos")
    assert not visivel(pg, "#custosBackdrop")

    # auditoria registrou o preço
    pg.click("#btnAuditoria")
    pg.wait_for_selector("#auditoriaBackdrop:not(.hidden)")
    expect(pg.locator("#aLinhas")).to_contain_text("Preço por página definido")
    pg.fill("#aBusca", "padrão")
    expect(pg.locator("#aLinhas tr")).to_have_count(1)
    pg.keyboard.press("Escape")
    assert not visivel(pg, "#auditoriaBackdrop")
    assert [e for e in erros_de_rede_esperados(pg.erros) if "409" not in e] == [], pg.erros

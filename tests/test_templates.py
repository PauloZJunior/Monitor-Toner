"""
Estrutura modular da página: templates/index.html + templates/partials/*, e o CSS em
static/css/NN-*.css. Estes testes pegam os erros típicos de quem mexe nisso: parcial
esquecido, arquivo de CSS sem <link>, caminho errado, id que o JS usa e sumiu do HTML.
"""
import glob
import os
import re

import pytest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TPL = os.path.join(RAIZ, "templates")
ESTATICO = os.path.join(RAIZ, "static")


@pytest.fixture(scope="module")
def app_mod():
    os.environ.setdefault("MONITOR_POLLER", "0")
    import app as m
    return m


@pytest.fixture(scope="module")
def html(app_mod):
    return app_mod.app.jinja_env.get_template("index.html").render()


def _parciais():
    return sorted(os.path.relpath(p, TPL).replace(os.sep, "/")
                  for p in glob.glob(os.path.join(TPL, "partials", "**", "*.html"), recursive=True))


def test_todo_parcial_e_usado_e_todo_include_existe():
    incluidos = set()
    for caminho in glob.glob(os.path.join(TPL, "**", "*.html"), recursive=True):
        for alvo in re.findall(r'{%\s*include\s+"([^"]+)"\s*%}', open(caminho, encoding="utf-8").read()):
            assert os.path.exists(os.path.join(TPL, alvo)), f"include inexistente: {alvo}"
            incluidos.add(alvo)
    assert set(_parciais()) == incluidos, f"parcial sem uso: {set(_parciais()) - incluidos}"


def test_pagina_montada_nao_deixa_resto_de_jinja_nem_tags_desbalanceadas(html):
    assert "{%" not in html and "{{" not in html
    for tag in ("div", "section", "header", "main", "button", "select", "svg"):
        abre = len(re.findall(rf"<{tag}[\s>]", html))
        fecha = len(re.findall(rf"</{tag}>", html))
        assert abre == fecha, f"<{tag}> abre {abre}x e fecha {fecha}x"


def test_ids_sao_unicos(html):
    ids = re.findall(r'\sid="([^"]+)"', html)
    repetidos = {i for i in ids if ids.count(i) > 1}
    assert not repetidos, repetidos


def test_todo_id_que_o_javascript_usa_existe_no_html(html):
    ids_html = set(re.findall(r'\sid="([^"]+)"', html))
    faltando = {}
    for js in glob.glob(os.path.join(ESTATICO, "js", "*.js")):
        codigo = open(js, encoding="utf-8").read()
        for i in re.findall(r"getElementById\(\s*['\"]([^'\"]+)['\"]\s*\)", codigo):
            if i not in ids_html:
                faltando.setdefault(i, os.path.basename(js))
    assert not faltando, faltando


def test_todo_css_numerado_tem_link_e_vice_versa(html):
    em_disco = sorted(os.path.basename(p) for p in glob.glob(os.path.join(ESTATICO, "css", "[0-9]*.css")))
    linkados = re.findall(r'href="/static/css/([0-9][^"]*\.css)"', html)
    assert linkados == em_disco, "o <link> de cada CSS tem de existir e seguir a ordem numérica dos arquivos"


def test_todo_arquivo_estatico_referenciado_existe(html):
    for caminho in set(re.findall(r'(?:href|src)="(/static/[^"?]+)"', html)):
        assert os.path.exists(os.path.join(RAIZ, caminho.lstrip("/"))), caminho


def test_rota_inicial_serve_a_pagina_com_versao_em_todos_os_estaticos(app_mod):
    r = app_mod.app.test_client().get("/")
    assert r.status_code == 200
    corpo = r.get_data(as_text=True)
    estaticos = re.findall(r'(?:href|src)="(/static/[^"]+\.(?:js|css|svg|png|ico))[^"]*"', corpo)
    assert len(estaticos) > 25
    for url in re.findall(r'(?:href|src)="(/static/[^"]+\.(?:js|css|svg|png|ico)[^"]*)"', corpo):
        assert re.search(r"\?v=[0-9a-f]{10}$", url), url


def test_hash_dos_estaticos_muda_quando_um_parcial_muda(app_mod):
    antes = app_mod._versao_dos_estaticos()
    alvo = os.path.join(TPL, "partials", "carregando.html")
    original = open(alvo, "rb").read()
    try:
        open(alvo, "wb").write(original + b"<!-- x -->\n")
        assert app_mod._versao_dos_estaticos() != antes
    finally:
        open(alvo, "wb").write(original)

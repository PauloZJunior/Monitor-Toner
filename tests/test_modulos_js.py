"""Os arquivos de static/js são módulos ES: a página carrega só main.js e ele importa o resto.

Estes testes pegam o erro típico de quem mexe nisso: importar um nome que o outro arquivo não exporta
(o navegador só avisaria ao abrir a página), esquecer de ligar um arquivo novo ao main.js, ou
voltar a usar variável global solta em vez do objeto `estado`.
"""
import glob
import os
import re

import pytest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = os.path.join(RAIZ, "static", "js")


def _ler(nome):
    with open(os.path.join(JS, nome), encoding="utf-8") as f:
        return f.read()


def _arquivos():
    return sorted(os.path.basename(p) for p in glob.glob(os.path.join(JS, "*.js")))


def _importacoes(nome):
    src = _ler(nome)
    for m in re.finditer(r"^import\s+(?:\{([^}]*)\}\s+from\s+)?'\./([\w.-]+)';", src, re.M):
        nomes = [n.strip().split(" as ")[0].strip() for n in (m.group(1) or "").split(",") if n.strip()]
        yield m.group(2), nomes


def _exportados(nome):
    return set(re.findall(r"^export\s+(?:async\s+)?(?:function|const|let|class)\s+(\w+)", _ler(nome), re.M))


@pytest.mark.parametrize("nome", _arquivos())
def test_todo_import_aponta_para_arquivo_e_nome_que_existem(nome):
    for alvo, nomes in _importacoes(nome):
        assert alvo in _arquivos(), f"{nome} importa ./{alvo}, que não existe"
        faltando = [n for n in nomes if n not in _exportados(alvo)]
        assert not faltando, f"{nome} importa de {alvo} o que ele não exporta: {faltando}"


def test_todos_os_arquivos_sao_alcancados_a_partir_do_main():
    vistos, fila = set(), ["main.js"]
    while fila:
        atual = fila.pop()
        if atual in vistos:
            continue
        vistos.add(atual)
        src = _ler(atual)
        fila += [a for a, _ in _importacoes(atual)]
        fila += re.findall(r"^import\s+'\./([\w.-]+)';", src, re.M)      # import só pelo efeito
    assert vistos == set(_arquivos()), f"não são carregados pela página: {sorted(set(_arquivos()) - vistos)}"


def test_estado_compartilhado_so_pelo_objeto_estado():
    """`let` no topo de um módulo é privado dele; o que vários arquivos mudam mora em `estado`."""
    for nome in _arquivos():
        if nome == "state.js":
            continue
        topo = re.findall(r"^let\s+(\w+)", _ler(nome), re.M)
        for v in topo:
            usados_fora = [o for o in _arquivos() if o != nome and re.search(rf"(?<![\w$.]){v}(?![\w$])", _ler(o))]
            assert not usados_fora, f"{nome}: `let {v}` é usado em {usados_fora}; mova para `estado`"


@pytest.fixture(scope="module")
def cliente():
    os.environ.setdefault("MONITOR_POLLER", "0")
    import app as m
    return m.app.test_client()


def test_pagina_carrega_apenas_o_main_como_modulo(cliente):
    html = cliente.get("/").get_data(as_text=True)
    scripts = re.findall(r"<script[^>]*\ssrc=\"(/static/js/[^\"]+)\"[^>]*>", html)
    assert len(scripts) == 1 and scripts[0].startswith("/static/js/main.js")
    assert re.search(r'<script[^>]*type="module"[^>]*src="/static/js/main\.js', html)


def test_modulos_sem_versao_nunca_ficam_em_cache_velho(cliente):
    """Um import relativo não leva ?v=hash: se ficasse 1 h em cache, uma atualização misturaria versões."""
    r = cliente.get("/static/js/render.js")
    assert r.status_code == 200 and r.headers["Cache-Control"] == "no-cache"
    r = cliente.get("/static/js/main.js?v=abc")
    assert "immutable" in r.headers["Cache-Control"]

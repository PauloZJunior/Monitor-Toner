"""
Botões criados pelo JS (cartões, lista do gerenciador, tela de erro) e texto vindo da rede.

* nenhum `onclick="..."` embutido (o CSP não permite script inline);
* os dados do botão vão em data-*, escapados — nome com aspas, `<`, barra invertida etc. não quebra nada;
* modelo/série/MAC/rótulo de tinta vêm da própria impressora por SNMP: nunca podem virar HTML;
* um único ouvinte no document despacha o clique para a função certa.
"""
import os
import re

from tests.jsmod import JS, RAIZ, precisa_node, rodar as _rodar

pytestmark = precisa_node

NOME_HOSTIL = """Sala "A" <b>x</b> O'Brien \\ & fim"""


def rodar(corpo, dados=None):
    return _rodar(corpo, dados)


def card(**extra):
    d = dict(id=7, nome=NOME_HOSTIL, ip="10.0.0.1", status="online", cor_status="ok",
             percentual=50, tipo="toner", sparkline=[1, 2, 3])
    d.update(extra)
    return rodar("(run)=>run('criarCard(DADOS)')", d)


def test_card_nao_tem_atributo_de_evento_embutido():
    html = card()
    assert not re.search(r"\son[a-z]+\s*=", html), "nenhum onclick/onerror/... no HTML do cartão"
    assert html.count('data-acao="historico"') == 1
    assert html.count('data-acao="editar"') == 1
    assert html.count('data-acao="excluir"') == 1


def test_nome_hostil_vai_escapado_no_data_attribute():
    html = card()
    assert 'data-nome="Sala &quot;A&quot; &lt;b&gt;x&lt;/b&gt; O&#39;Brien \\ &amp; fim"' in html
    assert "<b>x</b>" not in html


def test_texto_vindo_da_impressora_nunca_vira_html():
    hostil = "<img src=x onerror=alert(1)>"
    html = card(modelo=hostil, serial=hostil, mac=hostil, tintas=[{"label": hostil, "pct": 40, "hex": "#000"}])
    assert "<img" not in html
    assert html.count("&lt;img src=x onerror=alert(1)&gt;") == 4        # modelo, série, MAC e rótulo da tinta


def test_cartao_sem_dados_continua_mostrando_traco():
    html = card(percentual=10)
    assert html.count("—") >= 3          # série, MAC e modelo vazios


def test_clique_e_despachado_para_a_funcao_certa_com_o_nome_original():
    # os módulos são os de verdade: o efeito de cada botão aparece no DOM, no estado e nas chamadas de rede
    r = rodar("""(run, c)=>{
        estado._isAutenticado = true;
        c.clicar({acao:'historico', id:'7', nome:'Sala "A"'});
        const hist = [c.els.histTitle.textContent, estado._histImpId];
        c.clicar({acao:'editar', id:'7'});
        c.clicar({acao:'excluir', id:'7', nome:"O'Brien"});
        const excl = [estado._idParaExcluir, c.els.confirmMsg.textContent];
        c.clicar({acao:'recarregar'});
        return [hist, excl, c.chamadas.map(x => x[1])] }""")
    assert r[0] == ["📊 Sala \"A\"", 7]
    assert r[1] == [7, 'Remover "O\'Brien" permanentemente?']
    assert r[2][0].startswith("/historico/impressoras/7") and "/gerenciar/impressoras/7" in r[2] and r[2][-1] == "/api/impressoras"


def test_clique_fora_de_botao_e_ignorado():
    assert rodar("(run, c)=>{ c.ouvintes.click({target:{closest:()=>null}}); c.ouvintes.click({target:null}); return c.chamadas }") == []


def test_nenhum_onclick_nos_arquivos_js_nem_no_html():
    for pasta, ext in ((JS, ".js"), (os.path.join(RAIZ, "templates"), ".html")):
        for raiz, _d, arqs in os.walk(pasta):
            for a in arqs:
                if a.endswith(ext):
                    txt = open(os.path.join(raiz, a), encoding="utf-8").read()
                    txt = re.sub(r"/\*.*?\*/|//[^\n]*", "", txt, flags=re.S)       # ignora comentários
                    assert not re.search(r"""\son(click|change|input|keydown|load|error)\s*=\s*["']""", txt), a

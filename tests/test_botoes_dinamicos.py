"""
Botões criados pelo JS (cartões, lista do gerenciador, tela de erro) e texto vindo da rede.

* nenhum `onclick="..."` embutido (o CSP não permite script inline);
* os dados do botão vão em data-*, escapados — nome com aspas, `<`, barra invertida etc. não quebra nada;
* modelo/série/MAC/rótulo de tinta vêm da própria impressora por SNMP: nunca podem virar HTML;
* um único ouvinte no document despacha o clique para a função certa.
"""
import json
import os
import re
import shutil
import subprocess
import textwrap

import pytest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = os.path.join(RAIZ, "static", "js")
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js não instalado")

NOME_HOSTIL = """Sala "A" <b>x</b> O'Brien \\ & fim"""


def rodar(corpo, dados=None):
    codigo = textwrap.dedent("""
        const vm = require('vm'), fs = require('fs'), path = require('path');
        const ouvintes = {}, chamadas = [];
        const ctx = vm.createContext({
          DADOS: %(dados)s,
          console, setTimeout, localStorage:{getItem:()=>null,setItem(){}},
          document:{ title:'', addEventListener:(t,f)=>{ ouvintes[t]=f }, getElementById:()=>null, querySelector:()=>({}) },
          location:{search:''}, URLSearchParams, encodeURIComponent,
        });
        // funções dos outros arquivos: só registram a chamada
        vm.runInContext(`
          function abrirHistorico(...a){ __c.push(['historico',...a]) }
          function editarImpressora(...a){ __c.push(['editar',...a]) }
          function confirmarExclusao(...a){ __c.push(['excluir',...a]) }
          function carregarDados(...a){ __c.push(['recarregar',...a]) }
          function ordenarLista(l){return l}
        `, Object.assign(ctx, {__c: chamadas}));
        for (const f of ['state.js','render.js','events.js'])
          vm.runInContext(fs.readFileSync(path.join(%(js)r, f), 'utf8'), ctx, {filename: f});
        // elemento de teste com closest() e dataset, como o DOM de verdade
        const botao = (dataset) => ({ closest: s => (s === '[data-acao]' ? {dataset} : null) });
        const clicar = (dataset) => ouvintes.click({ target: botao(dataset) });
        const run = c => vm.runInContext(c, ctx);
        const out = vm.runInContext('(' + %(corpo)s + ')', ctx)(run, clicar, chamadas, ouvintes);
        console.log(JSON.stringify(out));
    """ % {"js": JS, "corpo": json.dumps(corpo), "dados": json.dumps(dados)})
    r = subprocess.run(["node", "-e", codigo], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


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
    chamadas = rodar("""(run, clicar, chamadas)=>{
        clicar({acao:'historico', id:'7', nome:'Sala "A"'});
        clicar({acao:'editar', id:'7'});
        clicar({acao:'excluir', id:'7', nome:"O'Brien"});
        clicar({acao:'recarregar'});
        return chamadas }""")
    assert chamadas == [["historico", 7, 'Sala "A"'], ["editar", 7], ["excluir", 7, "O'Brien"], ["recarregar"]]


def test_clique_fora_de_botao_e_ignorado():
    assert rodar("(run, clicar, chamadas, ouv)=>{ ouv.click({target:{closest:()=>null}}); ouv.click({target:null}); return chamadas }") == []


def test_nenhum_onclick_nos_arquivos_js_nem_no_html():
    for pasta, ext in ((JS, ".js"), (os.path.join(RAIZ, "templates"), ".html")):
        for raiz, _d, arqs in os.walk(pasta):
            for a in arqs:
                if a.endswith(ext):
                    txt = open(os.path.join(raiz, a), encoding="utf-8").read()
                    txt = re.sub(r"/\*.*?\*/|//[^\n]*", "", txt, flags=re.S)       # ignora comentários
                    assert not re.search(r"""\son(click|change|input|keydown|load|error)\s*=\s*["']""", txt), a

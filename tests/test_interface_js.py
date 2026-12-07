"""Lógica do front (ordenação, filtros salvos, título da aba, modo TV) rodando no Node, sem navegador."""
import json
import os
import shutil
import subprocess
import textwrap

import pytest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js não instalado")


def rodar(corpo):
    """Carrega state.js, filters.js e painel.js num contexto isolado e executa `corpo` (JS)."""
    codigo = textwrap.dedent("""
        const vm = require('vm'), fs = require('fs'), path = require('path');
        const store = {};
        const els = {};
        const el = id => els[id] || (els[id] = {id, value:'', innerHTML:'', textContent:'',
            attrs:{}, classList:{_s:new Set(), add(c){this._s.add(c)}, remove(c){this._s.delete(c)},
              toggle(c,f){ (f===undefined? !this._s.has(c): f) ? this._s.add(c) : this._s.delete(c) }, contains(c){return this._s.has(c)}},
            setAttribute(k,v){this.attrs[k]=v}, getAttribute(k){return this.attrs[k]}, removeAttribute(){}, querySelectorAll(){return []}});
        const head = {href:''};
        const ctx = vm.createContext({
          console, setTimeout, localStorage:{getItem:k=>(k in store?store[k]:null), setItem:(k,v)=>{store[k]=String(v)}},
          document:{title:'Monitor de Toner', hidden:false, fullscreenElement:null, body:el('body'),
            getElementById:el, querySelector:()=>head, addEventListener(){}, documentElement:{}},
          location:{search:''}, URLSearchParams, encodeURIComponent,
        });
        // funções que ficam em outros arquivos
        vm.runInContext('function renderizar(){ globalThis.__render = (globalThis.__render||0)+1 }; function criarCard(d){return "<card "+d.nome+">"}; function desenharSparklines(){}', ctx);
        for (const f of ['state.js','filters.js','painel.js'])
          vm.runInContext(fs.readFileSync(path.join(%(raiz)r,'static','js',f),'utf8'), ctx, {filename:f});
        const run = c => vm.runInContext(c, ctx);
        const out = vm.runInContext('(' + %(corpo)s + ')', ctx)(run, {els, store, head});
        console.log(JSON.stringify(out));
    """ % {"raiz": RAIZ, "corpo": json.dumps(corpo)})
    r = subprocess.run(["node", "-e", codigo], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


DADOS = """[
 {nome:'Zeta', percentual:50, cor_status:'ok',      status:'online', setor:'RH',  empresa:'B'},
 {nome:'alfa', percentual:5,  cor_status:'critico', status:'online', setor:'TI',  empresa:'A'},
 {nome:'Beta', percentual:null,cor_status:'offline', status:'offline',setor:'',    empresa:''},
 {nome:'Gama', percentual:20, cor_status:'baixo',   status:'online', setor:'TI',  empresa:'A'},
 {nome:'Delta',percentual:90, cor_status:'ok',      status:'online', setor:'RH',  empresa:'B'}]"""


def nomes(modo):
    return rodar("(run)=>{ const d=%s; return ordenarLista(d,'%s').map(x=>x.nome) }" % (DADOS, modo))


def test_ordenacao_por_gravidade():
    assert nomes("gravidade") == ["alfa", "Gama", "Beta", "Zeta", "Delta"]   # entre os OK: menor toner primeiro


def test_ordenacao_por_toner_deixa_sem_leitura_no_fim():
    assert nomes("toner_asc") == ["alfa", "Gama", "Zeta", "Delta", "Beta"]
    assert nomes("toner_desc") == ["Delta", "Zeta", "Gama", "alfa", "Beta"]


def test_ordenacao_por_nome_setor_empresa_ignora_maiusculas():
    assert nomes("nome") == ["alfa", "Beta", "Delta", "Gama", "Zeta"]
    assert nomes("setor")[0] == "Beta"            # setor vazio primeiro
    assert nomes("empresa")[:3] == ["Beta", "alfa", "Gama"]


def test_ordenacao_padrao_mantem_ordem_e_nao_altera_a_lista_original():
    r = rodar("(run)=>{ const d=%s; const antes=d.map(x=>x.nome).join(); ordenarLista(d,'nome'); return [ordenarLista(d,'padrao').map(x=>x.nome).join()===antes, d.map(x=>x.nome).join()===antes] }" % DADOS)
    assert r == [True, True]


def test_preferencias_sao_salvas_e_restauradas():
    r = rodar("""(run,c)=>{
        filtrarStatus('critico'); filtrarTipo('etiqueta'); filtrarEmpresa('Acme'); ordenarPor('toner_asc');
        const salvo = JSON.parse(c.store.prefsPainel);
        run("filtroStatus='todos'; filtroEmpresa=null; filtroTipo=null; ordenacao='padrao'");
        carregarPrefs();
        return [salvo, run('[filtroStatus,filtroEmpresa,filtroTipo,ordenacao]'), c.els.selOrdem.value, c.els.selStatus.value]
    }""")
    assert r[0] == {"status": "critico", "empresa": "Acme", "tipo": "etiqueta", "ordem": "toner_asc"}
    assert r[1] == ["critico", "Acme", "etiqueta", "toner_asc"] and r[2:] == ["toner_asc", "critico"]


def test_empresa_salva_que_nao_existe_mais_e_descartada():
    r = rodar("""(run,c)=>{
        filtrarEmpresa('Extinta');
        popularEmpresas([{empresa:'A'},{empresa:'<b>B</b>'}]);
        return [run('filtroEmpresa'), c.els.selEmpresa.innerHTML]
    }""")
    assert r[0] is None and "&lt;b&gt;" in r[1] and "<b>B" not in r[1]


def test_prefs_corrompidas_nao_quebram():
    r = rodar("(run,c)=>{ c.store.prefsPainel='{{{'; carregarPrefs(); return run('[filtroStatus,ordenacao]') }")
    assert r == ["todos", "padrao"]


def test_titulo_da_aba_mostra_quantidade_e_cor_do_icone():
    r = rodar("""(run,c)=>{
        const t = [];
        atualizarTituloAba({criticas:2, baixas:1}); t.push(run('document.title'), decodeURIComponent(c.head.href).includes('#ef4444'));
        atualizarTituloAba({criticas:0, baixas:3}); t.push(run('document.title'), decodeURIComponent(c.head.href).includes('#f59e0b'));
        atualizarTituloAba({criticas:0, baixas:0}); t.push(run('document.title'), c.head.href);
        return t }""")
    assert r == ["(3) Monitor de Toner", True, "(3) Monitor de Toner", True, "Monitor de Toner", "/static/favicon.svg"]


def test_modo_tv_mostra_todas_as_impressoras_mais_urgentes_primeiro():
    r = rodar("""(run,c)=>{
        todosOsDados = %s;
        const g = {innerHTML:'', removeAttribute(){}};
        renderizarTV(g);
        todosOsDados = [];
        const g2 = {innerHTML:'', removeAttribute(){}}; renderizarTV(g2);
        return [g.innerHTML, g2.innerHTML]
    }""" % DADOS)
    esperado = "".join(f'<div class="tv-cell"><card {n}></div>' for n in ["alfa", "Gama", "Beta", "Zeta", "Delta"])
    assert r[0] == esperado                          # inclui as impressoras OK, não só as com problema
    assert "Nenhuma impressora" in r[1]


def grade(n, W, H):
    return rodar("(run)=>calcularGradeTV(%d,%d,%d)" % (n, W, H))


@pytest.mark.parametrize("n", [1, 2, 5, 17, 41, 60, 120])
@pytest.mark.parametrize("W,H", [(1920, 870), (1366, 600), (3840, 1900), (1080, 1700)])   # inclui TV 4K e tela na vertical
def test_grade_tv_cabe_na_tela_sem_sobrar_cartao(n, W, H):
    g = grade(n, W, H)
    assert g["cols"] * g["rows"] >= n and (g["rows"] - 1) * g["cols"] < n       # sem linha vazia sobrando
    assert g["cols"] * g["cw"] + 8 * (g["cols"] - 1) <= W + 0.01
    assert g["rows"] * g["ch"] + 8 * (g["rows"] - 1) <= H + 0.01
    # o cartão (300x150 de projeto) escalado cabe na célula
    assert 300 * g["s"] <= g["cw"] + 0.01 and 150 * g["s"] <= g["ch"] + 0.01
    assert g["s"] <= 1.8


def test_grade_tv_41_impressoras_em_tela_full_hd_fica_legivel():
    g = grade(41, 1920, 870)
    assert g["cols"] * g["rows"] >= 41 and g["s"] >= 0.8       # texto reduzido a no máximo ~80%


def test_grade_tv_poucas_impressoras_nao_ficam_gigantes_e_zero_nao_quebra():
    assert grade(1, 1920, 870)["s"] == 1.8
    assert rodar("(run)=>calcularGradeTV(0,1920,870)") is None
    assert rodar("(run)=>calcularGradeTV(5,0,870)") is None


def test_alternar_modo_tv_liga_e_desliga_a_classe():
    r = rodar("""(run,c)=>{
        const b = c.els.body; const a=[];
        alternarModoTV(true);  a.push(b.classList.contains('modo-tv'), run('modoTV'));
        alternarModoTV(false); a.push(b.classList.contains('modo-tv'), run('modoTV'));
        return a }""")
    assert r == [True, True, False, False]

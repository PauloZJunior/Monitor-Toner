"""Lógica do front (ordenação, filtros salvos, título da aba, modo TV) rodando no Node, sem navegador."""
import json
import re

import pytest

from tests.jsmod import precisa_node, rodar

pytestmark = precisa_node


DADOS = """[
 {nome:'Zeta', percentual:50, cor_status:'ok',      status:'online', departamento:'RH',  empresa:'B'},
 {nome:'alfa', percentual:5,  cor_status:'critico', status:'online', departamento:'TI',  empresa:'A'},
 {nome:'Beta', percentual:null,cor_status:'offline', status:'offline',departamento:'',    empresa:''},
 {nome:'Gama', percentual:20, cor_status:'baixo',   status:'online', departamento:'TI',  empresa:'A'},
 {nome:'Delta',percentual:90, cor_status:'ok',      status:'online', departamento:'RH',  empresa:'B'}]"""


def nomes(modo):
    return rodar("(run)=>{ const d=%s; return ordenarLista(d,'%s').map(x=>x.nome) }" % (DADOS, modo))


def test_ordenacao_por_gravidade():
    assert nomes("gravidade") == ["alfa", "Gama", "Beta", "Zeta", "Delta"]   # entre os OK: menor toner primeiro


def test_ordenacao_por_toner_deixa_sem_leitura_no_fim():
    assert nomes("toner_asc") == ["alfa", "Gama", "Zeta", "Delta", "Beta"]
    assert nomes("toner_desc") == ["Delta", "Zeta", "Gama", "alfa", "Beta"]


def test_ordenacao_por_nome_departamento_empresa_ignora_maiusculas():
    assert nomes("nome") == ["alfa", "Beta", "Delta", "Gama", "Zeta"]
    assert nomes("departamento")[0] == "Beta"            # departamento vazio primeiro
    assert nomes("empresa")[:3] == ["Beta", "alfa", "Gama"]


def test_ordenacao_padrao_mantem_ordem_e_nao_altera_a_lista_original():
    r = rodar("(run)=>{ const d=%s; const antes=d.map(x=>x.nome).join(); ordenarLista(d,'nome'); return [ordenarLista(d,'padrao').map(x=>x.nome).join()===antes, d.map(x=>x.nome).join()===antes] }" % DADOS)
    assert r == [True, True]


def test_preferencias_sao_salvas_e_restauradas():
    r = rodar("""(run,c)=>{
        filtrarStatus('critico'); filtrarTipo('etiqueta'); filtrarEmpresa('Acme'); filtrarModelo('Samsung M4070FR'); filtrarDepartamento('TI'); ordenarPor('toner_asc');
        const salvo = JSON.parse(c.store.prefsPainel);
        run("Object.assign(estado, {filtroStatus:'todos', filtroEmpresa:null, filtroTipo:null, filtroModelo:null, ordenacao:'padrao'})");
        carregarPrefs();
        return [salvo, run('[estado.filtroStatus,estado.filtroEmpresa,estado.filtroTipo,estado.ordenacao,estado.filtroModelo]'), c.els.selOrdem.value, c.els.selStatus.value]
    }""")
    assert r[0] == {"status": "critico", "empresa": "Acme", "tipo": "etiqueta", "modelo": "Samsung M4070FR", "departamento": "TI", "ordem": "toner_asc"}
    assert r[1] == ["critico", "Acme", "etiqueta", "toner_asc", "Samsung M4070FR"] and r[2:] == ["toner_asc", "critico"]


def test_empresa_salva_que_nao_existe_mais_e_descartada():
    r = rodar("""(run,c)=>{
        filtrarEmpresa('Extinta');
        popularEmpresas([{empresa:'A'},{empresa:'<b>B</b>'}]);
        return [run('estado.filtroEmpresa'), c.els.selEmpresa.innerHTML]
    }""")
    assert r[0] is None and "&lt;b&gt;" in r[1] and "<b>B" not in r[1]


MODELOS = [{"modelo": "Samsung M4070FR"}, {"modelo": "Samsung M4070FR"}, {"modelo": "Samsung M4020ND"},
           {"modelo": "RICOH SP 3710"}, {"modelo": "  "}, {}]


def test_lista_de_modelos_tem_contagem_ordem_e_opcao_sem_modelo():
    html = rodar("(run,c)=>{ popularModelos(%s); return c.els.selModelo.innerHTML }" % json.dumps(MODELOS))
    rotulos = re.findall(r">([^<]+)</option>", html)
    assert rotulos == ["Todos", "RICOH SP 3710 (1)", "Samsung M4020ND (1)", "Samsung M4070FR (2)", "Sem modelo (2)"]


def test_modelo_salvo_que_nao_existe_mais_e_descartado_e_o_atual_fica_selecionado():
    r = rodar("""(run,c)=>{
        estado.filtroModelo = 'Modelo Extinto'; popularModelos(%s);
        const a = [estado.filtroModelo];
        estado.filtroModelo = 'Samsung M4020ND'; popularModelos(%s);
        return [a[0], estado.filtroModelo, /value="Samsung M4020ND" selected/.test(c.els.selModelo.innerHTML)]
    }""" % (json.dumps(MODELOS), json.dumps(MODELOS)))
    assert r == [None, "Samsung M4020ND", True]


def test_modelo_com_html_vai_escapado_no_seletor():
    html = rodar("(run,c)=>{ popularModelos([{modelo:'<img src=x onerror=1>'}]); return c.els.selModelo.innerHTML }")
    assert "<img" not in html and "&lt;img" in html


def test_filtro_de_modelo_filtra_os_cartoes():
    r = rodar("""(run,c)=>{
        estado.todosOsDados = %s.map((d,i)=>({id:i+1, nome:'P'+i, ip:'10.0.0.'+i, ...d, status:'online', cor_status:'ok', percentual:50, tipo:'toner'}));
        document.getElementById('searchBox').value = '';
        const nomes = () => (document.getElementById('grid').innerHTML.match(/class="card-name">([^<]*)</g) || []).length;
        const out = [];
        estado.filtroModelo = null; renderizar(); out.push(nomes());
        estado.filtroModelo = 'Samsung M4070FR'; renderizar(); out.push(nomes());
        estado.filtroModelo = 'RICOH SP 3710'; renderizar(); out.push(nomes());
        estado.filtroModelo = SEM_MODELO; renderizar(); out.push(nomes());
        estado.filtroModelo = 'Nenhum'; renderizar(); out.push(nomes());
        return out }""" % json.dumps(MODELOS))
    assert r == [6, 2, 1, 2, 0]


def test_prefs_corrompidas_nao_quebram():
    r = rodar("(run,c)=>{ c.store.prefsPainel='{{{'; carregarPrefs(); return run('[estado.filtroStatus,estado.ordenacao]') }")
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
        estado.todosOsDados = %s;
        const g = {innerHTML:'', removeAttribute(){}};
        renderizarTV(g);
        estado.todosOsDados = [];
        const g2 = {innerHTML:'', removeAttribute(){}}; renderizarTV(g2);
        return [g.innerHTML, g2.innerHTML]
    }""" % DADOS)
    ordem = list(dict.fromkeys(re.findall(r'class="card-name">([^<]*)<', r[0])))
    assert r[0].count('class="tv-cell"') == 5
    assert ordem == ["alfa", "Gama", "Beta", "Zeta", "Delta"]      # inclui as impressoras OK, não só as com problema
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
        alternarModoTV(true);  a.push(b.classList.contains('modo-tv'), run('estado.modoTV'));
        alternarModoTV(false); a.push(b.classList.contains('modo-tv'), run('estado.modoTV'));
        return a }""")
    assert r == [True, True, False, False]


# ── filtros na URL, limpar filtros, contador e exportação ──────────────────────

def test_url_com_filtros_e_lida_e_montada_sem_perder_outros_parametros():
    r = rodar("""(run)=>[
        lerFiltrosDaUrl(''), lerFiltrosDaUrl('?tv=1'),
        lerFiltrosDaUrl('?empresa=Acme&modelo=Samsung%20M4070FR&q=sala&status=critico&ordem=nome'),
        montarQuery('?tv=1', {status:'todos', empresa:null, tipo:null, modelo:null, ordem:'padrao', q:''}),
        montarQuery('?tv=1&empresa=Velha', {status:'baixo', empresa:'A&B', tipo:null, modelo:'Samsung M4070FR', ordem:'nome', q:'sala 2'}),
    ]""")
    assert r[0] is None and r[1] is None
    assert r[2] == {"status": "critico", "empresa": "Acme", "departamento": None, "tipo": None, "modelo": "Samsung M4070FR", "ordem": "nome", "q": "sala"}
    assert r[3] == "?tv=1"                                              # padrão = nada na URL; tv=1 preservado
    assert r[4] == "?tv=1&status=baixo&empresa=A%26B&modelo=Samsung+M4070FR&ordem=nome&q=sala+2"


def test_url_vale_sozinha_e_ignora_as_preferencias_salvas():
    r = rodar("""(run,c)=>{
        c.store.prefsPainel = JSON.stringify({status:'offline', empresa:'Velha', tipo:'etiqueta', modelo:'X', ordem:'nome'});
        globalThis.location = {search:'?empresa=Acme&q=sala', pathname:'/'};
        carregarPrefs();
        const com = [estado.filtroStatus, estado.filtroEmpresa, estado.filtroTipo, estado.filtroModelo, estado.ordenacao,
                     document.getElementById('searchBox').value];
        globalThis.location = {search:'', pathname:'/'};
        carregarPrefs();
        return [com, [estado.filtroStatus, estado.filtroEmpresa, estado.ordenacao]] }""")
    assert r[0] == ["todos", "Acme", None, None, "padrao", "sala"]      # nada da visita anterior misturado
    assert r[1] == ["offline", "Velha", "nome"]                          # sem filtro na URL: valem as salvas


def test_limpar_filtros_zera_tudo_menos_a_ordenacao_e_mostra_contador_e_link_de_exportar():
    r = rodar("""(run,c)=>{
        estado.todosOsDados = [{id:1,nome:'A',empresa:'X'},{id:2,nome:'B',empresa:'Y'},{id:3,nome:'C',empresa:'Y'}]
            .map(d => ({...d, ip:'10.0.0.'+d.id, status:'online', cor_status:'ok', percentual:50, tipo:'toner'}));
        const q = id => document.getElementById(id);
        q('searchBox').value = '';
        const out = [];
        renderizar();
        out.push([q('contadorFiltro').classList.contains('hidden'), q('btnLimparFiltros').classList.contains('hidden'), q('btnExportar').attrs.href]);
        filtrarEmpresa('Y'); estado.ordenacao = 'nome';
        out.push([q('contadorFiltro').textContent, q('contadorFiltro').classList.contains('hidden'), q('btnExportar').attrs.href]);
        limparFiltros();
        out.push([estado.filtroEmpresa, estado.ordenacao, q('contadorFiltro').classList.contains('hidden'), q('btnExportar').attrs.href]);
        return out }""")
    assert r[0] == [True, True, "/api/exportar/csv"]                     # sem filtro: nada de contador, exporta tudo
    assert r[1] == ["Mostrando 2 de 3", False, "/api/exportar/csv?ids=2,3"]
    assert r[2] == [None, "nome", True, "/api/exportar/csv"]


def test_descarte_so_pergunta_se_algo_mudou():
    r = rodar("""(run,c)=>{
        const campo = {type:'text', value:'a'};
        c.els.form = {querySelectorAll: () => [campo]};
        const perguntas = []; globalThis.window = {confirm: m => { perguntas.push(m); return false }};
        marcarLimpo('t', 'form');
        const igual = confirmarDescarte('t', 'form');
        campo.value = 'b';
        const mudou = confirmarDescarte('t', 'form');
        marcarLimpo('t', 'form');
        return [igual, mudou, perguntas.length, temAlteracoes('nunca-marcado', 'form')] }""")
    assert r == [True, False, 1, False]


def test_url_leva_o_filtro_de_departamento_e_ele_limpa_junto_com_os_outros():
    r = rodar("""(run,c)=>{
        const lido = lerFiltrosDaUrl('?departamento=Financeiro');
        const q = montarQuery('', {status:'todos', empresa:null, departamento:'Operacional', tipo:null, modelo:null, ordem:'padrao', q:''});
        filtrarDepartamento('TI');
        const antes = run('estado.filtroDepartamento');
        limparFiltros();
        return [lido.departamento, q, antes, run('estado.filtroDepartamento')]
    }""")
    assert r == ["Financeiro", "?departamento=Operacional", "TI", None]


def test_filtro_de_departamento_nao_mostra_quem_e_de_outro_e_a_lista_descarta_o_que_sumiu():
    r = rodar("""(run,c)=>{
        run("estado.todosOsDados = " + JSON.stringify(%s));
        filtrarDepartamento('TI');
        popularDepartamentos([{departamento:'RH'},{departamento:'<i>x</i>'}]);
        return [run('estado.filtroDepartamento'), c.els.selDepartamento.innerHTML]
    }""" % DADOS)
    assert r[0] is None and "&lt;i&gt;" in r[1] and "<i>x" not in r[1]


def test_cartoes_do_resumo_filtram_online_atencao_e_offline():
    r = rodar("""(run,c)=>{
        run("estado.todosOsDados = " + JSON.stringify(%s));
        const cont = st => { filtrarStatus(st); return c.els.grid.innerHTML.match(/class="card /g)?.length ?? 0; };
        return [cont('todos'), cont('online'), cont('atencao'), cont('offline'), c.els.selStatus.value]
    }""" % DADOS)
    assert r[:4] == [5, 4, 2, 1] and r[4] == "offline"


def test_custos_periodos_valor_e_tabela():
    r = rodar("""(run,c)=>{
        const h = new Date(2026, 11, 29);
        const out = {
          mes: periodoPorNome('mes', h), passado: periodoPorNome('mes_passado', h),
          trinta: periodoPorNome('30d', h), ano: periodoPorNome('ano', h),
          virada: periodoPorNome('mes_passado', new Date(2027, 0, 5)),
          hoje: periodoPorNome('hoje', h), ontem: periodoPorNome('ontem', h), ontem1: periodoPorNome('ontem', new Date(2027, 0, 1)),
          br: dataBR('2026-12-01'),
          valores: ['0,045', '0.05', ' 2 ', 'abc', '', '1,23456', '-1'].map(lerValor),
        };
        c.els.cColuna = c.novo('cColuna');
        desenharRelatorio({agrupar:'departamento', de:'2026-12-01', ate:'2026-12-31', dados_desde:'2026-12-01',
          total:{impressoras:3, paginas:1500, custo:75, impressao:900, copias:300, relatorios:5}, com_detalhe:1, sem_preco:0, tem_preco_padrao:true,
          linhas:[{grupo:'<b>TI</b>', impressoras:2, paginas:1000, custo:50, pct_custo:66.7, sem_preco:false, com_detalhe:1, impressao:900, copias:300, relatorios:5},
                  {grupo:'RH', impressoras:1, paginas:500, custo:25, pct_custo:33.3, sem_preco:true}]});
        out.tabela = c.els.cLinhas.innerHTML; out.col = c.els.cColuna.textContent;
        out.aviso = c.els.cAviso.classList.contains('hidden');
        return out;
    }""")
    assert r["mes"] == ["2026-12-01", "2026-12-29"] and r["passado"] == ["2026-11-01", "2026-11-30"]
    assert r["trinta"] == ["2026-11-30", "2026-12-29"] and r["ano"] == ["2026-01-01", "2026-12-29"]
    assert r["virada"] == ["2026-12-01", "2026-12-31"] and r["br"] == "01/12/2026"
    assert r["valores"] == [0.045, 0.05, 2, None, None, None, None]
    assert r["hoje"] == ["2026-12-29", "2026-12-29"] and r["ontem"] == ["2026-12-28", "2026-12-28"]
    assert r["ontem1"] == ["2026-12-31", "2026-12-31"]                      # virada de ano
    assert ">900<" in r["tabela"] and ">300<" in r["tabela"] and "—" in r["tabela"]    # RH (sem detalhe) mostra traço
    assert "&lt;b&gt;TI" in r["tabela"] and "<b>TI" not in r["tabela"] and "sem preço" in r["tabela"]
    assert r["col"] == "Departamento" and r["aviso"] is True


def test_auditoria_rotulos_data_e_escape():
    r = rodar("""(run,c)=>{
        for (const id of ['aUsuario','aAcao','aVazio','aPagina','btnAuditoriaAnterior','btnAuditoriaProxima','aLinhas']) c.els[id] = c.novo(id);
        desenharAuditoria({itens:[{quando:'2026-12-29 07:43:10', usuario:'ana', acao:'preco_definido', alvo:'<i>x</i>', detalhe:'R$ 0.05', ip:'10.0.0.5'},
                                  {quando:'2026-12-29 07:00:00', usuario:'', acao:'coisa_nova', alvo:'', detalhe:'', ip:''}],
                           total:120, pagina:2, paginas:3, usuarios:['ana'], acoes:['preco_definido']});
        return [c.els.aLinhas.innerHTML, c.els.aPagina.textContent, c.els.btnAuditoriaAnterior.disabled,
                c.els.btnAuditoriaProxima.disabled, c.els.aAcao.innerHTML, quandoBR('lixo')];
    }""")
    html, pagina, ant, prox, acoes, lixo = r
    assert "29/12/2026 07:43" in html and "Preço por página definido" in html and "&lt;i&gt;x" in html and "<i>x" not in html
    assert "coisa_nova" in html and "—" in html
    assert pagina == "Página 2 de 3 · 120 registros" and ant is False and prox is False
    assert "Preço por página definido" in acoes and lixo == "lixo"

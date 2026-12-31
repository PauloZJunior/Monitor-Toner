// custos.js — Tela de custos de impressão (páginas x preço por página) e preços com data de início

import { definirUsuario, exigirAuth } from './auth.js';
import { confirmarDescarte, marcarLimpo } from './descarte.js';
import { esc, estado } from './state.js';

const BRL = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });
const BRL_PAG = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL', minimumFractionDigits: 3, maximumFractionDigits: 4 });
const NUM = new Intl.NumberFormat('pt-BR');
const ROTULO_AGRUPAR = { empresa: 'Empresa', departamento: 'Departamento', modelo: 'Modelo', impressora: 'Impressora' };

let _seqCustos = 0;               // só a resposta do pedido mais recente vale (filtros mudando rápido)

const el = id => document.getElementById(id);

// ── datas (no fuso do navegador, formato AAAA-MM-DD) ──
export function isoLocal(d) {
  const p = n => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

export function periodoPorNome(nome, hoje = new Date()) {
  const y = hoje.getFullYear(), m = hoje.getMonth();
  switch (nome) {
    case 'hoje':        return [isoLocal(hoje), isoLocal(hoje)];
    case 'ontem':       { const o = isoLocal(new Date(y, m, hoje.getDate() - 1)); return [o, o]; }
    case 'mes_passado': return [isoLocal(new Date(y, m - 1, 1)), isoLocal(new Date(y, m, 0))];
    case '30d':         return [isoLocal(new Date(y, m, hoje.getDate() - 29)), isoLocal(hoje)];
    case 'ano':         return [isoLocal(new Date(y, 0, 1)), isoLocal(hoje)];
    default:            return [isoLocal(new Date(y, m, 1)), isoLocal(hoje)];
  }
}

export function dataBR(iso) {
  const [a, m, d] = String(iso || '').split('-');
  return d ? `${d}/${m}/${a}` : '';
}

function alerta(tipo, msg) {
  const a = el('custosAlert');
  a.className = `alert alert-${tipo}`;
  el('custosAlertMsg').textContent = msg;
  if (tipo === 'success') setTimeout(() => a.classList.add('hidden'), 3500);
}

async function chamar(url, metodo, corpo) {
  try {
    const res = await fetch(url, {
      method: metodo || 'GET',
      headers: corpo ? { 'Content-Type': 'application/json' } : undefined,
      body: corpo ? JSON.stringify(corpo) : undefined,
    });
    let data = {};
    try { data = await res.json(); } catch (_) {}
    if (res.status === 401) { definirUsuario(null); exigirAuth(abrirCustos); }
    return { ok: res.ok, status: res.status, data };
  } catch (e) {
    return { ok: false, status: 0, data: { erro: 'Erro de conexão' } };
  }
}

// ── abrir / fechar ──
export async function abrirCustos() {
  if (!estado._usuario || !estado._usuario.permissoes.ver_custos) return;
  el('custosBackdrop').classList.remove('hidden');
  el('custosAlert').classList.add('hidden');
  el('cPeriodo').value = 'mes';
  aplicarPeriodo();
  el('pValor').value = '';
  el('pDesde').value = isoLocal(new Date());
  marcarLimpo('preco', 'cPrecoForm');
  await Promise.all([carregarListas(), carregarPrecos()]);
  await carregarRelatorio();
}

export function fecharCustos() {
  el('custosBackdrop').classList.add('hidden');
}

export function tentarFecharCustos() {
  if (!confirmarDescarte('preco', 'cPrecoForm')) return;
  el('pValor').value = '';
  fecharCustos();
}

export function custosAberto() {
  return !el('custosBackdrop').classList.contains('hidden');
}

// ── filtros ──
async function carregarListas() {
  // filtros sem o que só existe em impressoras de etiqueta (elas não entram nos custos)
  const r = await chamar('/custos/filtros');
  const listas = r.ok ? r.data : { empresas: [], departamentos: [], modelos: [] };
  const preencher = (id, itens, todos) => {
    const sel = el(id), atual = sel.value;
    sel.innerHTML = `<option value="">${todos}</option>` +
      itens.map(n => `<option value="${esc(n)}">${esc(n)}</option>`).join('');
    sel.value = itens.includes(atual) ? atual : '';
  };
  preencher('cEmpresa', listas.empresas, 'Todas');
  preencher('cDepartamento', listas.departamentos, 'Todos');
  preencher('cModelo', listas.modelos, 'Todos');
  const sel = el('pModelo');
  sel.innerHTML = '<option value="">Padrão (todos os modelos)</option>' +
    listas.modelos.map(n => `<option value="${esc(n)}">${esc(n)}</option>`).join('');
}

export function aplicarPeriodo() {
  const nome = el('cPeriodo').value;
  if (nome !== 'custom') {
    const [de, ate] = periodoPorNome(nome);
    el('cDe').value = de; el('cAte').value = ate;
  }
}

export function montarQueryCustos() {
  const p = new URLSearchParams();
  p.set('de', el('cDe').value); p.set('ate', el('cAte').value);
  for (const [campo, id] of [['empresa', 'cEmpresa'], ['departamento', 'cDepartamento'], ['modelo', 'cModelo']]) {
    if (el(id).value) p.set(campo, el(id).value);
  }
  p.set('agrupar', el('cAgrupar').value);
  p.set('ordenar', el('cOrdenar').value);
  return p.toString();
}

export function baixarCsvCustos() {
  window.location.href = `/custos/relatorio.csv?${montarQueryCustos()}`;
}

// ── relatório ──
export async function carregarRelatorio() {
  const minha = ++_seqCustos;
  const r = await chamar(`/custos/relatorio?${montarQueryCustos()}`);
  if (minha !== _seqCustos) return;
  if (!r.ok) {
    if (r.status !== 401) alerta('danger', r.data.erro || 'Não foi possível carregar o relatório');
    return;
  }
  desenharRelatorio(r.data);
}

export function desenharRelatorio(d) {
  el('cColuna').textContent = ROTULO_AGRUPAR[d.agrupar] || 'Grupo';
  const porImpressora = d.agrupar === 'impressora';       // cada linha é 1 impressora: a coluna "Impressoras" não diz nada
  el('cColImpressoras').classList.toggle('hidden', porImpressora);
  const colunaImpressoras = (n) => porImpressora ? '' : `<td class="num">${NUM.format(n)}</td>`;
  el('cTotalCusto').textContent = BRL.format(d.total.custo);
  el('cTotalPaginas').textContent = NUM.format(d.total.paginas);
  el('cTotalImpressoras').textContent = NUM.format(d.total.impressoras);

  const aviso = el('cAviso');
  if (d.sem_preco > 0) {
    aviso.textContent = d.tem_preco_padrao
      ? `${d.sem_preco} impressora(s) imprimiram em datas anteriores ao primeiro preço cadastrado: essas páginas aparecem sem custo.`
      : `Cadastre o preço por página (abaixo) para calcular o custo: há páginas impressas sem preço definido.`;
    aviso.classList.remove('hidden');
  } else {
    aviso.classList.add('hidden');
  }

  const max = Math.max(0, ...d.linhas.map(l => l.pct_custo));
  el('cLinhas').innerHTML = d.linhas.length ? d.linhas.map(l => `
    <tr>
      <td>${esc(l.grupo)}${l.sem_preco ? '<span class="custos-sem-preco" title="Há páginas sem preço definido">sem preço</span>' : ''}</td>
      ${colunaImpressoras(l.impressoras)}
      <td class="num">${l.com_detalhe ? NUM.format(l.impressao) : '—'}</td>
      <td class="num">${l.com_detalhe ? NUM.format(l.copias) : '—'}</td>
      <td class="num">${l.com_detalhe ? NUM.format(l.relatorios) : '—'}</td>
      <td class="num"><strong>${NUM.format(l.paginas)}</strong></td>
      <td class="num">${NUM.format(l.contador || 0)}${l.sem_leitura ? `<span class="custos-sem-preco" title="Ainda sem nenhuma leitura do contador por SNMP">${l.sem_leitura > 1 || d.agrupar !== 'impressora' ? l.sem_leitura + ' sem leitura' : 'sem leitura'}</span>` : ''}</td>
      <td class="num">${BRL.format(l.custo)}</td>
      <td class="barra-col"><div class="custos-barra" title="${l.pct_custo.toLocaleString('pt-BR')}%"><span style="width:${max ? Math.round(100 * l.pct_custo / max) : 0}%"></span></div></td>
    </tr>`).join('') : `<tr><td colspan="${porImpressora ? 8 : 9}" class="custos-vazio">Nenhuma impressora com esses filtros.</td></tr>`;
  el('cRodape').innerHTML = d.linhas.length ? `<tr><td>Total</td>${colunaImpressoras(d.total.impressoras)}
      <td class="num">${d.com_detalhe ? NUM.format(d.total.impressao) : '—'}</td><td class="num">${d.com_detalhe ? NUM.format(d.total.copias) : '—'}</td>
      <td class="num">${d.com_detalhe ? NUM.format(d.total.relatorios) : '—'}</td>
      <td class="num"><strong>${NUM.format(d.total.paginas)}</strong></td><td class="num">${NUM.format(d.total.contador || 0)}</td>
      <td class="num">${BRL.format(d.total.custo)}</td><td></td></tr>` : '';

  el('cNota').textContent = d.dados_desde
    ? `Período de ${dataBR(d.de)} a ${dataBR(d.ate)}. As páginas são contadas a partir de ${dataBR(d.dados_desde)}, a primeira leitura do contador das impressoras (no primeiro dia, a diferença entre a primeira e a última leitura do dia). Etiquetadoras não entram.${d.com_detalhe ? ' Impressão, cópias e relatórios só aparecem para os modelos que informam essa separação (Ricoh, Brother, Epson e HP M432) e só em dias completos: o dia em que o detalhe começou entra apenas no Total.' : ' Nenhuma impressora informou impressão/cópias separadas ainda.'}${d.sem_leitura ? ` ${d.sem_leitura} impressora(s) ainda sem leitura: o modelo pode não informar o contador por SNMP.` : ''} O custo usa o preço vigente em cada dia e a empresa/departamento atuais de cada impressora.`
    : 'Ainda não há leituras do contador de páginas. Elas começam na próxima varredura das impressoras.';
}

// ── preços ──
export async function carregarPrecos() {
  const r = await chamar('/custos/precos');
  const lista = el('cPrecosLista');
  if (!r.ok) { lista.innerHTML = ''; return; }
  const hoje = r.data.hoje;
  const podeEditar = estado._usuario && estado._usuario.permissoes.editar_precos;
  // por modelo, o preço vigente é o de maior "desde" que já começou
  const vigente = {};
  r.data.precos.forEach(p => { if (p.desde <= hoje && (!vigente[p.modelo] || p.desde > vigente[p.modelo].desde)) vigente[p.modelo] = p; });
  lista.innerHTML = r.data.precos.length ? r.data.precos.map(p => {
    const marca = vigente[p.modelo] && vigente[p.modelo].id === p.id ? '<span class="preco-vigente">vigente</span>'
      : (p.desde > hoje ? '<span class="preco-futuro">futuro</span>' : '');
    return `<div class="printer-row">
      <div class="pr-info"><div class="pr-name">${p.modelo ? esc(p.modelo) : 'Padrão (todos os modelos)'}${marca}</div>
        <div class="pr-sub">a partir de ${dataBR(p.desde)}</div></div>
      <div class="pr-name">${BRL_PAG.format(p.valor)} / página</div>
      ${podeEditar ? `<div class="pr-actions"><button class="btn btn-danger btn-mini" data-acao="preco-remover" data-id="${p.id}">Remover</button></div>` : ''}
    </div>`;
  }).join('') : '<div class="empty-msg-sm">Nenhum preço cadastrado ainda.</div>';
}

export function lerValor(txt) {
  const t = String(txt || '').trim().replace(',', '.');
  return /^\d+(\.\d{1,4})?$/.test(t) ? Number(t) : null;
}

export async function salvarPreco() {
  const valor = lerValor(el('pValor').value);
  if (valor === null) { alerta('danger', 'Informe o valor por página, por exemplo 0,045'); el('pValor').focus(); return; }
  const r = await chamar('/custos/precos', 'POST',
    { modelo: el('pModelo').value, valor: el('pValor').value.trim(), desde: el('pDesde').value });
  if (!r.ok) { if (r.status !== 401) alerta('danger', r.data.erro || 'Erro ao salvar o preço'); return; }
  alerta('success', '✅ Preço salvo.');
  el('pValor').value = '';
  marcarLimpo('preco', 'cPrecoForm');
  await carregarPrecos();
  await carregarRelatorio();
}

export async function removerPreco(id) {
  if (!window.confirm('Remover este preço? Os custos do período voltam a usar o preço anterior (ou o padrão).')) return;
  const r = await chamar(`/custos/precos/${id}`, 'DELETE');
  if (!r.ok) { alerta('danger', r.data.erro || 'Erro ao remover'); return; }
  alerta('success', 'Preço removido.');
  await carregarPrecos();
  await carregarRelatorio();
}

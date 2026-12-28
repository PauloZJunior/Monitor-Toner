// filters.js — Filtros, ordenação e busca (com preferências lembradas entre visitas)

import { renderizar } from './render.js';
import { esc, estado } from './state.js';

export const PREFS_KEY = 'prefsPainel';

export function salvarPrefs() {
  try {
    localStorage.setItem(PREFS_KEY, JSON.stringify({
      status: estado.filtroStatus, empresa: estado.filtroEmpresa, tipo: estado.filtroTipo,
      modelo: estado.filtroModelo, departamento: estado.filtroDepartamento, ordem: estado.ordenacao,
    }));
  } catch (_) {}
}

// ── Filtros na URL ─────────────────────────────────────────
// O endereço da página guarda os filtros (?empresa=Acme&modelo=...&q=...), então dá para mandar
// um link já filtrado ou abrir a TV direto numa empresa. Se a URL traz algum filtro, ela vale
// sozinha; senão valem as preferências salvas na última visita. Parâmetros que não são nossos
// (como tv=1) ficam como estão.
const CHAVES_URL = ['status', 'empresa', 'departamento', 'tipo', 'modelo', 'ordem', 'q'];

export function lerFiltrosDaUrl(search) {
  const u = new URLSearchParams(search || '');
  if (!CHAVES_URL.some(k => u.has(k))) return null;
  return { status: u.get('status') || 'todos', empresa: u.get('empresa') || null, departamento: u.get('departamento') || null, tipo: u.get('tipo') || null,
           modelo: u.get('modelo') || null, ordem: u.get('ordem') || 'padrao', q: u.get('q') || '' };
}

// Devolve a query string (com "?" ou vazia) com os filtros atuais; o que está no padrão não aparece.
export function montarQuery(search, f) {
  const u = new URLSearchParams(search || '');
  CHAVES_URL.forEach(k => u.delete(k));
  if (f.status && f.status !== 'todos') u.set('status', f.status);
  if (f.empresa) u.set('empresa', f.empresa);
  if (f.departamento) u.set('departamento', f.departamento);
  if (f.tipo)    u.set('tipo', f.tipo);
  if (f.modelo)  u.set('modelo', f.modelo);
  if (f.ordem && f.ordem !== 'padrao') u.set('ordem', f.ordem);
  if (f.q) u.set('q', f.q);
  const s = u.toString();
  return s ? '?' + s : '';
}

export function atualizarUrl() {
  if (typeof history === 'undefined' || !history.replaceState) return;
  const campo = document.getElementById('searchBox');
  const nova = montarQuery(location.search, {
    status: estado.filtroStatus, empresa: estado.filtroEmpresa, tipo: estado.filtroTipo,
    modelo: estado.filtroModelo, departamento: estado.filtroDepartamento, ordem: estado.ordenacao, q: campo ? campo.value.trim() : '',
  });
  if (nova !== (location.search || '')) {
    try { history.replaceState(null, '', location.pathname + nova + (location.hash || '')); } catch (_) {}
  }
}

// Lê o que veio na URL ou, se nada, o que foi escolhido da última vez, e ajusta os controles da tela.
export function carregarPrefs() {
  let p = {};
  const daUrl = lerFiltrosDaUrl(location.search);
  if (daUrl) {
    p = daUrl;
    const busca = document.getElementById('searchBox');
    if (busca) busca.value = daUrl.q;
  } else {
    try { p = JSON.parse(localStorage.getItem(PREFS_KEY) || '{}') || {}; } catch (_) {}
  }
  estado.filtroStatus  = p.status  || 'todos';
  estado.filtroEmpresa = p.empresa || null;
  estado.filtroTipo    = p.tipo    || null;
  estado.filtroModelo  = p.modelo  || null;
  estado.filtroDepartamento = p.departamento || null;
  estado.ordenacao     = p.ordem   || 'padrao';
  const set = (id, v) => { const el = document.getElementById(id); if (el) el.value = v; };
  set('selStatus', estado.filtroStatus);
  set('selTipo',   estado.filtroTipo || '');
  sincronizarCartoesStatus();
  set('selOrdem',  estado.ordenacao);
  // selEmpresa só tem opções depois que os dados chegam (ver popularEmpresas)
}

export function filtrarStatus(v)  {
  estado.filtroStatus = v;
  const sel = document.getElementById('selStatus');
  if (sel) sel.value = v;
  salvarPrefs(); renderizar();
}
export function filtrarDepartamento(v) { estado.filtroDepartamento = v || null; salvarPrefs(); renderizar(); }

// Os cartões do resumo são atalhos do filtro de status. "Crítico / Baixo" junta os dois status
// (o número mostrado ali é a soma), então tem o valor próprio 'atencao'.
export function sincronizarCartoesStatus() {
  document.querySelectorAll('.summary-item[data-status]').forEach(b => {
    const ativo = b.dataset.status === estado.filtroStatus;
    b.classList.toggle('ativo', ativo);
    b.setAttribute('aria-pressed', ativo ? 'true' : 'false');
  });
}
export function filtrarEmpresa(v) { estado.filtroEmpresa = v || null; salvarPrefs(); renderizar(); }
export function filtrarTipo(v)    { estado.filtroTipo    = v || null; salvarPrefs(); renderizar(); }
export function limparFiltros() {
  Object.assign(estado, { filtroStatus: 'todos', filtroEmpresa: null, filtroDepartamento: null, filtroTipo: null, filtroModelo: null });
  const busca = document.getElementById('searchBox');
  if (busca) busca.value = '';
  ['selStatus', 'selEmpresa', 'selDepartamento', 'selTipo', 'selModelo'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.value = id === 'selStatus' ? 'todos' : '';
  });
  salvarPrefs();
  renderizar();
}

export function filtrarModelo(v)  { estado.filtroModelo  = v || null; salvarPrefs(); renderizar(); }
export function ordenarPor(v)     { estado.ordenacao     = v || 'padrao'; salvarPrefs(); renderizar(); }

export function popularDepartamentos(dados) {
  const lista = [...new Set(dados.map(d => d.departamento).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'pt-BR', { sensitivity: 'base' }));
  if (estado.filtroDepartamento && !lista.includes(estado.filtroDepartamento)) { estado.filtroDepartamento = null; salvarPrefs(); }
  const sel = document.getElementById('selDepartamento');
  if (!sel) return;
  sel.innerHTML = '<option value="">Todos</option>' +
    lista.map(e => `<option value="${esc(e)}" ${estado.filtroDepartamento===e?'selected':''}>${esc(e)}</option>`).join('');
}

export function popularEmpresas(dados) {
  const empresas = [...new Set(dados.map(d => d.empresa).filter(Boolean))].sort();
  // empresa salva que não existe mais não pode deixar o painel vazio sem explicação
  if (estado.filtroEmpresa && !empresas.includes(estado.filtroEmpresa)) { estado.filtroEmpresa = null; salvarPrefs(); }
  const sel = document.getElementById('selEmpresa');
  sel.innerHTML = '<option value="">Todas</option>' +
    empresas.map(e => `<option value="${esc(e)}" ${estado.filtroEmpresa===e?'selected':''}>${esc(e)}</option>`).join('');
}

// Valor especial do filtro de modelo para impressoras em que o modelo ainda não foi descoberto.
export const SEM_MODELO = '__sem_modelo__';

// Lista os modelos que existem de verdade no parque, com a quantidade de cada um
// (ex.: "Samsung M4070FR (12)"), para filtrar por "só as Samsung 4070" ou "só as Ricoh".
export function popularModelos(dados) {
  const cont = new Map();
  let semModelo = 0;
  for (const d of dados) {
    const m = (d.modelo || '').trim();
    if (m) cont.set(m, (cont.get(m) || 0) + 1); else semModelo++;
  }
  const modelos = [...cont.keys()].sort((a, b) => a.localeCompare(b, 'pt-BR', { sensitivity: 'base', numeric: true }));
  // modelo salvo que não existe mais (impressora trocada) não pode deixar o painel vazio sem explicação
  const existe = estado.filtroModelo === SEM_MODELO ? semModelo > 0 : cont.has(estado.filtroModelo);
  if (estado.filtroModelo && !existe) { estado.filtroModelo = null; salvarPrefs(); }
  const opcao = (valor, rotulo) =>
    `<option value="${esc(valor)}" ${estado.filtroModelo === valor ? 'selected' : ''}>${esc(rotulo)}</option>`;
  const sel = document.getElementById('selModelo');
  sel.innerHTML = '<option value="">Todos</option>' +
    modelos.map(m => opcao(m, `${m} (${cont.get(m)})`)).join('') +
    (semModelo ? opcao(SEM_MODELO, `Sem modelo (${semModelo})`) : '');
}

// Mostra "Mostrando 12 de 41", o botão de limpar e ajusta o link de exportar para levar só o que está na tela.
export function atualizarIndicadoresFiltro(visiveis, busca) {
  const total = estado.todosOsDados.length;
  const ativo = estado.filtroStatus !== 'todos' || !!(estado.filtroEmpresa || estado.filtroDepartamento || estado.filtroTipo || estado.filtroModelo || busca);
  const contador = document.getElementById('contadorFiltro');
  const limpar = document.getElementById('btnLimparFiltros');
  const exportar = document.getElementById('btnExportar');
  if (contador) {
    contador.textContent = `Mostrando ${visiveis.length} de ${total}`;
    contador.classList.toggle('hidden', !ativo);
  }
  if (limpar) limpar.classList.toggle('hidden', !ativo);
  const qtd = document.getElementById('filtrosQtd');
  if (qtd) {
    const n = [estado.filtroStatus !== 'todos', estado.filtroEmpresa, estado.filtroDepartamento, estado.filtroModelo, estado.filtroTipo].filter(Boolean).length;
    qtd.textContent = String(n);
    qtd.classList.toggle('hidden', n === 0);
  }
  sincronizarCartoesStatus();
  if (exportar) {
    exportar.setAttribute('href', ativo ? `/api/exportar/csv?ids=${visiveis.map(d => Number(d.id)).join(',')}` : '/api/exportar/csv');
    exportar.setAttribute('title', ativo ? `Exportar CSV (só as ${visiveis.length} filtradas)` : 'Exportar CSV');
  }
}

// ── Ordenação ──────────────────────────────────────────────
const _PESO_STATUS = { critico: 0, baixo: 1, medio: 2, offline: 3, sem_dados: 4, ok: 5 };
const _txt = v => (v || '').toString();
const _cmp = (a, b) => _txt(a).localeCompare(_txt(b), 'pt-BR', { sensitivity: 'base', numeric: true });
// toner: quem não tem leitura vai sempre para o fim, qualquer que seja o sentido
const _pct = (d, vazio) => (d.percentual === null || d.percentual === undefined) ? vazio : d.percentual;

export function ordenarLista(lista, modo) {
  const l = lista.slice();            // não mexe na ordem original dos dados
  switch (modo) {
    case 'gravidade':
      return l.sort((a, b) =>
        ((_PESO_STATUS[a.cor_status] ?? 9) - (_PESO_STATUS[b.cor_status] ?? 9)) ||
        (_pct(a, 101) - _pct(b, 101)) || _cmp(a.nome, b.nome));
    case 'toner_asc':  return l.sort((a, b) => (_pct(a, 1e9) - _pct(b, 1e9)) || _cmp(a.nome, b.nome));
    case 'toner_desc': return l.sort((a, b) => (_pct(b, -1) - _pct(a, -1)) || _cmp(a.nome, b.nome));
    case 'nome':       return l.sort((a, b) => _cmp(a.nome, b.nome));
    case 'departamento': return l.sort((a, b) => _cmp(a.departamento, b.departamento) || _cmp(a.nome, b.nome));
    case 'empresa':    return l.sort((a, b) => _cmp(a.empresa, b.empresa) || _cmp(a.nome, b.nome));
    default:           return l;
  }
}

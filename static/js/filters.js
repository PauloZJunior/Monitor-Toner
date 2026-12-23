// filters.js — Filtros, ordenação e busca (com preferências lembradas entre visitas)

import { renderizar } from './render.js';
import { esc, estado } from './state.js';

export const PREFS_KEY = 'prefsPainel';

export function salvarPrefs() {
  try {
    localStorage.setItem(PREFS_KEY, JSON.stringify({
      status: estado.filtroStatus, empresa: estado.filtroEmpresa, tipo: estado.filtroTipo, ordem: estado.ordenacao,
    }));
  } catch (_) {}
}

// Lê o que foi escolhido da última vez e ajusta os controles da tela.
export function carregarPrefs() {
  let p = {};
  try { p = JSON.parse(localStorage.getItem(PREFS_KEY) || '{}') || {}; } catch (_) {}
  estado.filtroStatus  = p.status  || 'todos';
  estado.filtroEmpresa = p.empresa || null;
  estado.filtroTipo    = p.tipo    || null;
  estado.ordenacao     = p.ordem   || 'padrao';
  const set = (id, v) => { const el = document.getElementById(id); if (el) el.value = v; };
  set('selStatus', estado.filtroStatus);
  set('selTipo',   estado.filtroTipo || '');
  set('selOrdem',  estado.ordenacao);
  // selEmpresa só tem opções depois que os dados chegam (ver popularEmpresas)
}

export function filtrarStatus(v)  { estado.filtroStatus  = v;         salvarPrefs(); renderizar(); }
export function filtrarEmpresa(v) { estado.filtroEmpresa = v || null; salvarPrefs(); renderizar(); }
export function filtrarTipo(v)    { estado.filtroTipo    = v || null; salvarPrefs(); renderizar(); }
export function ordenarPor(v)     { estado.ordenacao     = v || 'padrao'; salvarPrefs(); renderizar(); }

export function popularEmpresas(dados) {
  const empresas = [...new Set(dados.map(d => d.empresa).filter(Boolean))].sort();
  // empresa salva que não existe mais não pode deixar o painel vazio sem explicação
  if (estado.filtroEmpresa && !empresas.includes(estado.filtroEmpresa)) { estado.filtroEmpresa = null; salvarPrefs(); }
  const sel = document.getElementById('selEmpresa');
  sel.innerHTML = '<option value="">Todas</option>' +
    empresas.map(e => `<option value="${esc(e)}" ${estado.filtroEmpresa===e?'selected':''}>${esc(e)}</option>`).join('');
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
    case 'setor':      return l.sort((a, b) => _cmp(a.setor, b.setor) || _cmp(a.nome, b.nome));
    case 'empresa':    return l.sort((a, b) => _cmp(a.empresa, b.empresa) || _cmp(a.nome, b.nome));
    default:           return l;
  }
}

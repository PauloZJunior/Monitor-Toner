// cadastros.js — Listas de Empresas, Departamentos e Modelos (aba "Cadastrar")
//
// Uma impressora não recebe mais empresa/departamento/modelo digitados: ela escolhe um item destas
// listas. Assim "OPERACIONAL" e "Operacional" não viram duas coisas, e os filtros ficam limpos.

import { estado } from './state.js';
import { esc } from './state.js';

export const TIPOS_CADASTRO = {
  empresas:      { rotulo: 'Empresa',      plural: 'Empresas',      campo: 'fEmpresa',      dica: 'Empresas disponíveis ao cadastrar uma impressora.' },
  departamentos: { rotulo: 'Departamento', plural: 'Departamentos', campo: 'fDepartamento', dica: 'Departamentos (setores) disponíveis ao cadastrar uma impressora. Maiúsculas e acentos não criam itens repetidos.' },
  modelos:       { rotulo: 'Modelo',       plural: 'Modelos',       campo: 'fModelo',       dica: 'Modelos de impressora. Os que o SNMP descobre entram aqui sozinhos.' },
};

const URL_BASE = '/gerenciar/cadastros';
const opcoes = { empresas: [], departamentos: [], modelos: [] };   // cache usado pelos <select> do formulário
let tipoAtual = 'empresas';
let editandoId = null;

function avisar(tipo, msg) {
  const el = document.getElementById('modalAlert');
  if (!el) return;
  el.className = `alert alert-${tipo}`;
  document.getElementById('modalAlertMsg').textContent = msg;
  el.classList.remove('hidden');
  if (tipo === 'success') setTimeout(() => el.classList.add('hidden'), 3000);
}

async function chamar(url, metodo, corpo) {
  const res = await fetch(url, {
    method: metodo || 'GET',
    headers: corpo ? { 'Content-Type': 'application/json' } : undefined,
    body: corpo ? JSON.stringify(corpo) : undefined,
  });
  let dados = {};
  try { dados = await res.json(); } catch (_) {}
  return { res, dados };
}

// ─── Dropdowns do formulário de impressora ───────────────
export async function carregarOpcoes() {
  await Promise.all(Object.keys(TIPOS_CADASTRO).map(async tipo => {
    try {
      const { res, dados } = await chamar(`${URL_BASE}/${tipo}`);
      if (res.ok && Array.isArray(dados.itens)) opcoes[tipo] = dados.itens;
    } catch (_) { /* fica com o que já tinha */ }
  }));
}

// Preenche os três <select>. O valor atual (de uma impressora antiga, por exemplo) continua
// aparecendo mesmo que não esteja na lista, para não ser apagado sem querer ao editar.
export function preencherSelects(valores) {
  for (const [tipo, cfg] of Object.entries(TIPOS_CADASTRO)) {
    const sel = document.getElementById(cfg.campo);
    if (!sel) continue;
    const atual = valores && valores[tipo] !== undefined ? valores[tipo] : sel.value;
    const nomes = opcoes[tipo].map(i => i.nome);
    const extra = atual && !nomes.includes(atual) ? [atual] : [];
    sel.innerHTML = '<option value="">— nenhum —</option>' +
      [...extra, ...nomes].map(n => `<option value="${esc(n)}">${esc(n)}</option>`).join('');
    sel.value = atual || '';
  }
}

// ─── Aba de cadastro (uma tela para as três listas) ──────
export async function abrirCadastro(tipo) {
  if (!TIPOS_CADASTRO[tipo]) return;
  tipoAtual = tipo;
  editandoId = null;
  const cfg = TIPOS_CADASTRO[tipo];
  document.getElementById('cadastroDica').textContent = cfg.dica;
  const campo = document.getElementById('cadastroNovo');
  campo.value = '';
  campo.placeholder = `Novo(a) ${cfg.rotulo.toLowerCase()}`;
  await recarregarCadastro();
}

export function tipoCadastroAtual() { return tipoAtual; }

async function recarregarCadastro() {
  const lista = document.getElementById('cadastroLista');
  const vazio = document.getElementById('cadastroVazio');
  const tipo = tipoAtual;
  lista.innerHTML = '<div class="cadastro-carregando">Carregando...</div>';
  try {
    const { res, dados } = await chamar(`${URL_BASE}/${tipo}`);
    if (!res.ok) throw new Error(dados.erro || `HTTP ${res.status}`);
    if (tipo !== tipoAtual) return;           // trocou de aba enquanto carregava
    opcoes[tipo] = dados.itens;
    vazio.classList.toggle('hidden', dados.itens.length > 0);
    vazio.textContent = `Nenhum(a) ${TIPOS_CADASTRO[tipo].rotulo.toLowerCase()} cadastrado(a) ainda.`;
    lista.innerHTML = dados.itens.map(linha).join('');
    if (editandoId) { const c = document.querySelector('#cadastroEdicao'); if (c) { c.focus(); c.select(); } }
  } catch (e) {
    lista.innerHTML = `<div class="cadastro-carregando" style="color:var(--critico)">Erro: ${esc(e.message)}</div>`;
  }
}

function linha(item) {
  const uso = item.em_uso ? `${item.em_uso} impressora${item.em_uso === 1 ? '' : 's'}` : 'sem uso';
  if (item.id === editandoId) {
    return `<div class="printer-row cadastro-row">
      <input class="form-input" id="cadastroEdicao" maxlength="80" value="${esc(item.nome)}" aria-label="Novo nome" data-id="${item.id}">
      <div class="pr-actions">
        <button class="btn btn-primary btn-mini" data-acao="cad-salvar" data-id="${item.id}">Salvar</button>
        <button class="btn btn-ghost btn-mini" data-acao="cad-cancelar">Cancelar</button>
      </div></div>`;
  }
  return `<div class="printer-row cadastro-row">
    <div class="pr-info"><div class="pr-name">${esc(item.nome)}</div><div class="pr-sub">${esc(uso)}</div></div>
    <div class="pr-actions">
      <button class="btn btn-ghost btn-mini" data-acao="cad-renomear" data-id="${item.id}">Renomear</button>
      <button class="btn btn-danger btn-mini" data-acao="cad-excluir" data-id="${item.id}" data-nome="${esc(item.nome)}" data-uso="${Number(item.em_uso) || 0}">Excluir</button>
    </div></div>`;
}

export async function adicionarItem() {
  const campo = document.getElementById('cadastroNovo');
  const nome = campo.value.trim();
  if (!nome) { campo.focus(); return; }
  const { res, dados } = await chamar(`${URL_BASE}/${tipoAtual}`, 'POST', { nome });
  if (!res.ok) { avisar('danger', dados.erro || 'Erro ao cadastrar'); return; }
  campo.value = '';
  avisar('success', `✅ ${TIPOS_CADASTRO[tipoAtual].rotulo} “${dados.nome || nome}” cadastrado(a)!`);
  await recarregarCadastro();
  campo.focus();
}

export function iniciarRenomear(id) { editandoId = id; return recarregarCadastro(); }
export function cancelarRenomear()  { editandoId = null; return recarregarCadastro(); }

export async function salvarRenomear(id) {
  const campo = document.querySelector('#cadastroEdicao');
  if (!campo) return;
  const { res, dados } = await chamar(`${URL_BASE}/${tipoAtual}/${id}`, 'PUT', { nome: campo.value.trim() });
  if (!res.ok) { avisar('danger', dados.erro || 'Erro ao renomear'); return; }
  editandoId = null;
  avisar('success', '✅ Renomeado. As impressoras que usavam o nome antigo já mostram o novo.');
  await recarregarCadastro();
  if (typeof estado.aoMudarCadastro === 'function') estado.aoMudarCadastro();
}

export async function excluirItem(id, nome, emUso) {
  const cfg = TIPOS_CADASTRO[tipoAtual];
  const aviso = emUso > 0
    ? `“${nome}” está em uso por ${emUso} impressora${emUso === 1 ? '' : 's'}. Excluir mesmo assim? Elas ficarão sem ${cfg.rotulo.toLowerCase()}.`
    : `Excluir ${cfg.rotulo.toLowerCase()} “${nome}”?`;
  if (!window.confirm(aviso)) return;
  const url = `${URL_BASE}/${tipoAtual}/${id}${emUso > 0 ? '?forcar=1' : ''}`;
  const { res, dados } = await chamar(url, 'DELETE');
  if (!res.ok) { avisar('danger', dados.erro || 'Erro ao excluir'); await recarregarCadastro(); return; }
  avisar('success', `✅ “${nome}” excluído(a).`);
  await recarregarCadastro();
  if (typeof estado.aoMudarCadastro === 'function') estado.aoMudarCadastro();
}

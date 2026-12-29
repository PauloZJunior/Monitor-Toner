// auditoria.js — Quem fez o quê (só administrador)

import { definirUsuario, exigirAuth } from './auth.js';
import { esc, estado } from './state.js';

export const ROTULO_ACAO = {
  login: 'Entrou no painel', login_falha: 'Login recusado', senha_propria: 'Trocou a própria senha',
  impressora_criada: 'Impressora cadastrada', impressora_editada: 'Impressora alterada', impressora_excluida: 'Impressora excluída',
  cadastro_criado: 'Item de lista criado', cadastro_renomeado: 'Item de lista renomeado', cadastro_excluido: 'Item de lista excluído',
  usuario_criado: 'Usuário criado', usuario_alterado: 'Usuário alterado', usuario_senha: 'Senha de usuário redefinida',
  usuario_excluido: 'Usuário excluído', alertas_config: 'Alertas alterados',
  preco_definido: 'Preço por página definido', preco_removido: 'Preço por página removido',
};

let _paginaAuditoria = 1;
let _seqAuditoria = 0;
const el = id => document.getElementById(id);

export function quandoBR(txt) {          // "2026-12-29 07:43:10" -> "29/12/2026 07:43"
  const m = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/.exec(txt || '');
  return m ? `${m[3]}/${m[2]}/${m[1]} ${m[4]}:${m[5]}` : String(txt || '');
}

export async function abrirAuditoria() {
  if (!estado._usuario || !estado._usuario.permissoes.ver_auditoria) return;
  el('auditoriaBackdrop').classList.remove('hidden');
  _paginaAuditoria = 1;
  await carregarAuditoria();
}

export function fecharAuditoria() { el('auditoriaBackdrop').classList.add('hidden'); }
export function auditoriaAberta() { return !el('auditoriaBackdrop').classList.contains('hidden'); }

export function irParaPagina(delta) { _paginaAuditoria = Math.max(1, _paginaAuditoria + delta); return carregarAuditoria(); }
export function filtrouAuditoria() { _paginaAuditoria = 1; return carregarAuditoria(); }

export function montarQueryAuditoria(pagina) {
  const p = new URLSearchParams({ pagina: String(pagina), limite: '50' });
  for (const [campo, id] of [['usuario', 'aUsuario'], ['acao', 'aAcao'], ['de', 'aDe'], ['ate', 'aAte'], ['q', 'aBusca']]) {
    const v = el(id).value.trim();
    if (v) p.set(campo, v);
  }
  return p.toString();
}

export async function carregarAuditoria() {
  const minha = ++_seqAuditoria;
  let r;
  try {
    const res = await fetch(`/auditoria?${montarQueryAuditoria(_paginaAuditoria)}`);
    r = { ok: res.ok, status: res.status, data: await res.json().catch(() => ({})) };
  } catch (e) {
    r = { ok: false, status: 0, data: { erro: 'Erro de conexão' } };
  }
  if (minha !== _seqAuditoria) return;
  if (r.status === 401) { definirUsuario(null); exigirAuth(abrirAuditoria); return; }
  if (!r.ok) {
    el('aLinhas').innerHTML = `<tr><td colspan="5" class="custos-vazio auditoria-erro">${esc(r.data.erro || 'Não foi possível carregar')}</td></tr>`;
    return;
  }
  desenharAuditoria(r.data);
}

function preencherLista(id, valores, rotulo) {
  const sel = el(id), atual = sel.value;
  sel.innerHTML = `<option value="">${rotulo[0]}</option>` +
    valores.map(v => `<option value="${esc(v)}">${esc(rotulo[1] ? (rotulo[1][v] || v) : v)}</option>`).join('');
  sel.value = valores.includes(atual) ? atual : '';
}

export function desenharAuditoria(d) {
  preencherLista('aUsuario', d.usuarios, ['Todos']);
  preencherLista('aAcao', d.acoes, ['Todas', ROTULO_ACAO]);
  _paginaAuditoria = d.pagina;
  el('aLinhas').innerHTML = d.itens.map(i => `
    <tr>
      <td>${esc(quandoBR(i.quando))}</td>
      <td>${esc(i.usuario || '—')}</td>
      <td>${esc(ROTULO_ACAO[i.acao] || i.acao)}</td>
      <td>${esc(i.alvo)}</td>
      <td>${esc(i.detalhe)}${i.ip ? ` <span class="pr-sub">(${esc(i.ip)})</span>` : ''}</td>
    </tr>`).join('');
  el('aVazio').classList.toggle('hidden', d.itens.length > 0);
  el('aPagina').textContent = `Página ${d.pagina} de ${d.paginas} · ${d.total} registro${d.total === 1 ? '' : 's'}`;
  el('btnAuditoriaAnterior').disabled = d.pagina <= 1;
  el('btnAuditoriaProxima').disabled = d.pagina >= d.paginas;
}

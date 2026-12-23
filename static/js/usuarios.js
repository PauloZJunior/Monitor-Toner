// usuarios.js — Tela de usuários e permissões (administrador) e troca de senha

import { PAPEL_ROTULO, definirUsuario, exigirAuth } from './auth.js';
import { confirmarDescarte, marcarLimpo } from './descarte.js';
import { esc, estado } from './state.js';

let _senhaAlvo = null;          // null = a minha senha; { id, nome } = redefinir a de outro usuário
let _usuarioParaExcluir = null; // id aguardando o segundo clique de confirmação
let _timerExcluir = null;

// ── chamada à API com tratamento comum de sessão/permissão ──
export async function chamarUsuarios(url, metodo, corpo) {
  try {
    const res = await fetch(url, {
      method: metodo || 'GET',
      headers: corpo ? {'Content-Type': 'application/json'} : undefined,
      body: corpo ? JSON.stringify(corpo) : undefined,
    });
    let data = {};
    try { data = await res.json(); } catch (_) {}
    if (res.status === 401) { definirUsuario(null); exigirAuth(abrirUsuarios); }
    return { ok: res.ok, status: res.status, data };
  } catch (e) {
    return { ok: false, status: 0, data: { erro: 'Erro de conexão' } };
  }
}

export function alertaUsuarios(tipo, msg) {
  const el = document.getElementById('usuariosAlert');
  el.className = `alert alert-${tipo}`;
  document.getElementById('usuariosAlertMsg').textContent = msg;
  if (tipo === 'success') setTimeout(() => el.classList.add('hidden'), 3500);
}

export function abrirUsuarios() {
  if (!estado._usuario || !estado._usuario.permissoes.gerenciar_usuarios) return;
  document.getElementById('usuariosBackdrop').classList.remove('hidden');
  document.getElementById('usuariosAlert').classList.add('hidden');
  marcarLimpo('usuario', 'usuarioNovoForm');
  carregarUsuarios();
}

export function fecharUsuarios() {
  document.getElementById('usuariosBackdrop').classList.add('hidden');
}

const CAMPOS_NOVO_USUARIO = ['uUsuario', 'uNome', 'uSenha'];

// ×, Esc: se começou a preencher um usuário novo, pergunta antes de descartar.
export function tentarFecharUsuarios() {
  if (!confirmarDescarte('usuario', 'usuarioNovoForm')) return;
  CAMPOS_NOVO_USUARIO.forEach(id => { document.getElementById(id).value = ''; });
  fecharUsuarios();
}

export async function carregarUsuarios() {
  const r = await chamarUsuarios('/usuarios');
  if (!r.ok) {
    if (r.status !== 401) alertaUsuarios('danger', r.data.erro || 'Não foi possível carregar os usuários');
    return;
  }
  renderizarUsuarios(r.data);
}

export function renderizarUsuarios(data) {
  document.getElementById('usuariosPapeis').innerHTML = Object.keys(PAPEL_ROTULO).map(p =>
    `<div><strong>${esc(PAPEL_ROTULO[p])}</strong>${esc((data.papeis || {})[p] || '')}</div>`).join('');

  document.getElementById('usuariosLista').innerHTML = data.usuarios.map(u => {
    const eu = u.id === data.voce;
    const ativo = !!u.ativo;
    const opcoes = Object.keys(PAPEL_ROTULO).map(p =>
      `<option value="${p}"${p === u.papel ? ' selected' : ''}>${esc(PAPEL_ROTULO[p])}</option>`).join('');
    const acoes = eu ? '' : `
      <button class="btn btn-ghost btn-sm" data-acao="usuario-senha" data-id="${Number(u.id)}" data-nome="${esc(u.nome || u.usuario)}">Redefinir senha</button>
      <button class="btn btn-ghost btn-sm" data-acao="usuario-bloquear" data-id="${Number(u.id)}" data-ativo="${ativo ? 1 : 0}">${ativo ? 'Bloquear' : 'Desbloquear'}</button>
      <button class="btn btn-danger btn-sm" data-acao="usuario-excluir" data-id="${Number(u.id)}">Excluir</button>`;
    return `<div class="printer-row usuario-row${ativo ? '' : ' bloqueado'}">
      <div class="pr-info">
        <div class="pr-name">${esc(u.nome || u.usuario)}${eu ? '<span class="usuario-voce">(você)</span>' : ''}</div>
        <div class="pr-sub"><span>${esc(u.usuario)}</span><span>Último acesso: ${esc(u.ultimo_login || 'nunca')}</span></div>
      </div>
      <select class="usuario-papel" data-acao="usuario-papel" data-id="${Number(u.id)}"
              aria-label="Permissão de ${esc(u.usuario)}"${eu ? ' disabled' : ''}>${opcoes}</select>
      <span class="usuario-estado ${ativo ? 'ativo' : 'bloqueado'}">${ativo ? 'Ativo' : 'Bloqueado'}</span>
      <div class="pr-actions">${acoes}</div>
    </div>`;
  }).join('');
}

export async function criarUsuario() {
  const corpo = {
    usuario: document.getElementById('uUsuario').value.trim().toLowerCase(),
    nome:    document.getElementById('uNome').value.trim(),
    senha:   document.getElementById('uSenha').value,
    papel:   document.getElementById('uPapel').value,
  };
  if (!corpo.usuario || !corpo.senha) { alertaUsuarios('danger', 'Informe o usuário e a senha inicial'); return; }
  const r = await chamarUsuarios('/usuarios', 'POST', corpo);
  if (!r.ok) { alertaUsuarios('danger', r.data.erro || 'Não foi possível criar o usuário'); return; }
  CAMPOS_NOVO_USUARIO.forEach(id => { document.getElementById(id).value = ''; });
  marcarLimpo('usuario', 'usuarioNovoForm');
  alertaUsuarios('success', `Usuário "${corpo.usuario}" criado`);
  carregarUsuarios();
}

export async function mudarPapelUsuario(id, papel) {
  const r = await chamarUsuarios(`/usuarios/${id}`, 'PUT', { papel });
  alertaUsuarios(r.ok ? 'success' : 'danger', r.ok ? 'Permissão atualizada' : (r.data.erro || 'Não foi possível mudar a permissão'));
  carregarUsuarios();
}

export async function alternarBloqueioUsuario(id, estavaAtivo) {
  const r = await chamarUsuarios(`/usuarios/${id}`, 'PUT', { ativo: !estavaAtivo });
  alertaUsuarios(r.ok ? 'success' : 'danger',
    r.ok ? (estavaAtivo ? 'Usuário bloqueado (a sessão dele já caiu)' : 'Usuário desbloqueado') : (r.data.erro || 'Não foi possível alterar'));
  carregarUsuarios();
}

// Exclusão em dois cliques: o primeiro troca o texto do botão, o segundo (em até 4 s) confirma.
export async function excluirUsuario(id, botao) {
  if (_usuarioParaExcluir !== id) {
    _usuarioParaExcluir = id;
    botao.textContent = 'Confirmar?';
    clearTimeout(_timerExcluir);
    _timerExcluir = setTimeout(() => { _usuarioParaExcluir = null; if (botao.isConnected) botao.textContent = 'Excluir'; }, 4000);
    return;
  }
  clearTimeout(_timerExcluir);
  _usuarioParaExcluir = null;
  const r = await chamarUsuarios(`/usuarios/${id}`, 'DELETE');
  alertaUsuarios(r.ok ? 'success' : 'danger', r.ok ? 'Usuário excluído' : (r.data.erro || 'Não foi possível excluir'));
  carregarUsuarios();
}

// ── troca de senha (a minha, ou a de outro usuário feita por um administrador) ──
export function abrirTrocaSenha(alvo) {
  _senhaAlvo = alvo || null;
  document.getElementById('senhaTitulo').textContent = alvo ? `Redefinir a senha de ${alvo.nome}` : 'Minha senha';
  document.getElementById('senhaSub').textContent = alvo
    ? 'Mínimo de 8 caracteres. O usuário será desconectado e entra com a nova senha.'
    : 'Mínimo de 8 caracteres. As outras sessões abertas com a senha antiga serão encerradas.';
  document.getElementById('senhaAtualWrap').classList.toggle('hidden', !!alvo);
  ['senhaAtual', 'senhaNova', 'senhaNova2'].forEach(id => { document.getElementById(id).value = ''; });
  document.getElementById('senhaErro').classList.add('hidden');
  document.getElementById('senhaModal').classList.remove('hidden');
  setTimeout(() => document.getElementById(alvo ? 'senhaNova' : 'senhaAtual').focus(), 100);
}

export function fecharTrocaSenha() {
  document.getElementById('senhaModal').classList.add('hidden');
  ['senhaAtual', 'senhaNova', 'senhaNova2'].forEach(id => { document.getElementById(id).value = ''; });
}

export function mensagemSenha(msg, ok) {
  const box = document.getElementById('senhaErro');
  box.classList.toggle('ok', !!ok);
  document.getElementById('senhaErroMsg').textContent = msg;
  box.classList.remove('hidden');
}

export async function salvarSenha() {
  const nova = document.getElementById('senhaNova').value;
  if (nova.length < 8) { mensagemSenha('A senha precisa ter pelo menos 8 caracteres'); return; }
  if (nova !== document.getElementById('senhaNova2').value) { mensagemSenha('As duas senhas novas não são iguais'); return; }
  const btn = document.getElementById('btnSalvarSenha');
  btn.classList.add('loading');
  const r = _senhaAlvo
    ? await chamarUsuarios(`/usuarios/${_senhaAlvo.id}/senha`, 'POST', { senha: nova })
    : await chamarUsuarios('/auth/senha', 'POST', { atual: document.getElementById('senhaAtual').value, nova });
  btn.classList.remove('loading');
  if (!r.ok) { mensagemSenha(r.data.erro || 'Não foi possível salvar a senha'); return; }
  mensagemSenha(r.data.mensagem || 'Senha alterada', true);
  setTimeout(fecharTrocaSenha, 1400);
}

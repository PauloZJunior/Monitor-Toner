// auth.js — Login por usuário e permissões (visualizador / editor / admin)

import { carregarDados } from './api.js';
import { estado } from './state.js';

export const PAPEL_ROTULO = { visualizador: 'Visualizador', editor: 'Editor', admin: 'Administrador' };
export const PAPEL_NIVEL  = { visualizador: 0, editor: 1, admin: 2 };

// Guarda quem está logado e mostra/esconde os botões conforme o papel.
// (Só conveniência: quem manda de verdade é o servidor, que confere o papel em cada pedido.)
export function definirUsuario(dados) {
  estado._usuario = dados && dados.autenticado !== false ? dados : null;
  estado._isAutenticado = !!estado._usuario;
  aplicarPermissoes();
}

export function aplicarPermissoes() {
  const nivel = estado._usuario ? PAPEL_NIVEL[estado._usuario.papel] : -1;
  document.querySelectorAll('[data-requer]').forEach(el => {
    const exigido = PAPEL_NIVEL[el.dataset.requer];
    el.classList.toggle('sem-permissao', !(nivel >= exigido));
  });
  const badge = document.getElementById('authBadge');
  badge.classList.toggle('visible', estado._isAutenticado);
  if (estado._usuario) {
    const nome  = estado._usuario.nome || estado._usuario.usuario;
    const papel = PAPEL_ROTULO[estado._usuario.papel] || estado._usuario.papel;
    // quando o nome já é o próprio papel ("Administrador"), não repete
    document.getElementById('authNome').textContent =
      (nome || '').toLowerCase() === (papel || '').toLowerCase() ? papel : `${nome} · ${papel}`;
  }
}

// true se há sessão válida; senão abre a tela de login (que não pode ser fechada).
export async function verificarAuth() {
  try {
    const res  = await fetch('/auth/status');
    definirUsuario(await res.json());
  } catch (e) {
    return estado._isAutenticado;               // sem rede: mantém o que já sabia
  }
  if (!estado._isAutenticado) mostrarLogin();
  return estado._isAutenticado;
}

export function mostrarLogin(aviso) {
  document.getElementById('authSenha').value = '';
  const erro = document.getElementById('authError');
  if (aviso) mostrarErroAuth(aviso); else erro.classList.add('hidden');
  document.getElementById('authModal').classList.remove('hidden');
  const usuario = document.getElementById('authUsuario');
  setTimeout(() => (usuario.value ? document.getElementById('authSenha') : usuario).focus(), 100);
}

// Executa a ação se estiver logado; senão pede o login e executa depois dele.
export function exigirAuth(callback) {
  if (estado._isAutenticado) { callback(); return; }
  estado._authCallback = callback;
  mostrarLogin('Sua sessão expirou. Entre novamente.');
}

export function toggleSenha() {
  const input = document.getElementById('authSenha');
  input.type = input.type === 'password' ? 'text' : 'password';
}

export async function confirmarSenha() {
  const usuario = document.getElementById('authUsuario').value.trim();
  const senha   = document.getElementById('authSenha').value;
  const btn     = document.getElementById('btnConfirmarSenha');
  if (!usuario || !senha) { mostrarErroAuth('Informe usuário e senha'); return; }
  btn.classList.add('loading');
  try {
    const res  = await fetch('/auth/login', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ usuario, senha }),
    });
    const data = await res.json();
    if (res.ok) {
      definirUsuario(data);
      document.getElementById('authSenha').value = '';
      document.getElementById('authModal').classList.add('hidden');
      document.getElementById('authError').classList.add('hidden');
      const cb = estado._authCallback; estado._authCallback = null;
      if (cb) cb(); else carregarDados();
    } else if (res.status === 429) {
      mostrarErroAuth(data.erro || 'Muitas tentativas. Aguarde antes de tentar novamente.');
      btn.disabled = true;
      setTimeout(() => { btn.disabled = false; }, 30000);
    } else {
      mostrarErroAuth(data.erro || 'Usuário ou senha incorretos');
      document.getElementById('authSenha').select();
    }
  } catch (e) {
    mostrarErroAuth('Erro de conexão');
  } finally {
    btn.classList.remove('loading');
  }
}

export function mostrarErroAuth(msg) {
  document.getElementById('authErrorMsg').textContent = msg;
  document.getElementById('authError').classList.remove('hidden');
}

export async function fazerLogout() {
  try { await fetch('/auth/logout', { method: 'POST' }); } catch (e) { /* sai mesmo assim */ }
  definirUsuario(null);
  estado.todosOsDados = [];
  clearInterval(estado.countdownTimer);
  document.getElementById('grid').innerHTML = '';
  mostrarLogin();
}

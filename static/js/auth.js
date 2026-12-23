// auth.js — Login por usuário e permissões (visualizador / editor / admin)

const PAPEL_ROTULO = { visualizador: 'Visualizador', editor: 'Editor', admin: 'Administrador' };
const PAPEL_NIVEL  = { visualizador: 0, editor: 1, admin: 2 };

// Guarda quem está logado e mostra/esconde os botões conforme o papel.
// (Só conveniência: quem manda de verdade é o servidor, que confere o papel em cada pedido.)
function definirUsuario(dados) {
  _usuario = dados && dados.autenticado !== false ? dados : null;
  _isAutenticado = !!_usuario;
  aplicarPermissoes();
}

function aplicarPermissoes() {
  const nivel = _usuario ? PAPEL_NIVEL[_usuario.papel] : -1;
  document.querySelectorAll('[data-requer]').forEach(el => {
    const exigido = PAPEL_NIVEL[el.dataset.requer];
    el.classList.toggle('sem-permissao', !(nivel >= exigido));
  });
  const badge = document.getElementById('authBadge');
  badge.classList.toggle('visible', _isAutenticado);
  if (_usuario) {
    document.getElementById('authNome').textContent =
      `${_usuario.nome || _usuario.usuario} · ${PAPEL_ROTULO[_usuario.papel] || _usuario.papel}`;
  }
}

// true se há sessão válida; senão abre a tela de login (que não pode ser fechada).
async function verificarAuth() {
  try {
    const res  = await fetch('/auth/status');
    definirUsuario(await res.json());
  } catch (e) {
    return _isAutenticado;               // sem rede: mantém o que já sabia
  }
  if (!_isAutenticado) mostrarLogin();
  return _isAutenticado;
}

function mostrarLogin(aviso) {
  document.getElementById('authSenha').value = '';
  const erro = document.getElementById('authError');
  if (aviso) mostrarErroAuth(aviso); else erro.classList.add('hidden');
  document.getElementById('authModal').classList.remove('hidden');
  const usuario = document.getElementById('authUsuario');
  setTimeout(() => (usuario.value ? document.getElementById('authSenha') : usuario).focus(), 100);
}

// Executa a ação se estiver logado; senão pede o login e executa depois dele.
function exigirAuth(callback) {
  if (_isAutenticado) { callback(); return; }
  _authCallback = callback;
  mostrarLogin('Sua sessão expirou. Entre novamente.');
}

function toggleSenha() {
  const input = document.getElementById('authSenha');
  input.type = input.type === 'password' ? 'text' : 'password';
}

async function confirmarSenha() {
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
      const cb = _authCallback; _authCallback = null;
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

function mostrarErroAuth(msg) {
  document.getElementById('authErrorMsg').textContent = msg;
  document.getElementById('authError').classList.remove('hidden');
}

async function fazerLogout() {
  try { await fetch('/auth/logout', { method: 'POST' }); } catch (e) { /* sai mesmo assim */ }
  definirUsuario(null);
  todosOsDados = [];
  clearInterval(countdownTimer);
  document.getElementById('grid').innerHTML = '';
  mostrarLogin();
}

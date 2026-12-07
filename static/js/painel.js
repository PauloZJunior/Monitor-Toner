// painel.js — Extras do painel: título/ícone da aba, pausa com aba escondida e modo TV

// ── Título e ícone da aba ────────────────────────────────────
// "(3) Monitor de Toner" = 3 impressoras críticas/baixas; o ícone ganha uma bolinha
// vermelha (críticas) ou laranja (só baixas). Dá para perceber o problema sem abrir a aba.
const TITULO_BASE = 'Monitor de Toner';

function _iconeSvg(cor) {
  const badge = cor ? `<circle cx="50" cy="14" r="12" fill="${cor}" stroke="#fff" stroke-width="3"/>` : '';
  return 'data:image/svg+xml,' + encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">' +
    '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#4f8ff7"/>' +
    '<stop offset="1" stop-color="#1e4fd8"/></linearGradient></defs>' +
    '<rect width="64" height="64" rx="14" fill="url(#g)"/>' +
    '<rect x="19" y="9" width="26" height="14" rx="2.5" fill="#fff" fill-opacity=".92"/>' +
    '<rect x="8" y="22" width="48" height="25" rx="6" fill="#fff"/>' +
    '<rect x="18" y="40" width="28" height="15" rx="2.5" fill="#fff" stroke="#1e4fd8" stroke-width="3"/>' +
    '<rect x="14" y="28" width="22" height="6" rx="3" fill="#cfd9f4"/>' +
    '<rect x="14" y="28" width="15" height="6" rx="3" fill="#22c55e"/>' +
    '<circle cx="46" cy="31" r="3" fill="#1e4fd8"/>' + badge + '</svg>');
}

function atualizarTituloAba(resumo) {
  if (!resumo) return;
  const crit = resumo.criticas || 0, baixas = resumo.baixas || 0;
  const n = crit + baixas;
  document.title = n > 0 ? `(${n}) ${TITULO_BASE}` : TITULO_BASE;
  const link = document.querySelector('link[rel="icon"][type="image/svg+xml"]');
  if (link) link.href = crit > 0 ? _iconeSvg('#ef4444') : baixas > 0 ? _iconeSvg('#f59e0b') : '/static/favicon.svg';
}

// ── Aba escondida: não consulta; ao voltar, atualiza se estiver velho ──
const ATUALIZAR_AO_VOLTAR_SEG = 30;

function _aoMudarVisibilidade() {
  if (document.hidden) return;
  if (ultimaCarga && (Date.now() - ultimaCarga) / 1000 > ATUALIZAR_AO_VOLTAR_SEG) {
    carregarDados();
  }
}

// ── Modo TV ──────────────────────────────────────────────────
// Tela cheia, letras grandes e só o que precisa de atenção (crítico, baixo, médio, offline).
// Entra pelo botão ou abrindo /?tv=1 ; sai com Esc ou clicando de novo no botão.
function _precisaAtencao(d) {
  return ['critico', 'baixo', 'medio'].includes(d.cor_status) || d.status === 'offline';
}

function renderizarTV(grid) {
  const lista = ordenarLista(todosOsDados.filter(_precisaAtencao), 'gravidade');
  if (!lista.length) {
    const ok = todosOsDados.filter(d => d.cor_status === 'ok').length;
    grid.innerHTML = `<div class="tv-ok">✅ Tudo certo<small>${ok} impressora(s) com toner normal</small></div>`;
    return;
  }
  grid.innerHTML = lista.map(criarCard).join('');
  setTimeout(desenharSparklines, 80);
}

function alternarModoTV(forcar) {
  modoTV = (typeof forcar === 'boolean') ? forcar : !modoTV;
  document.body.classList.toggle('modo-tv', modoTV);
  const btn = document.getElementById('btnTV');
  if (btn) btn.setAttribute('aria-pressed', String(modoTV));
  try {
    if (modoTV && !document.fullscreenElement && document.documentElement.requestFullscreen) {
      document.documentElement.requestFullscreen().catch(() => {});
    } else if (!modoTV && document.fullscreenElement) {
      document.exitFullscreen().catch(() => {});
    }
  } catch (_) {}
  renderizar();
}

function iniciarPainelExtras() {
  document.addEventListener('visibilitychange', _aoMudarVisibilidade);
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && modoTV) alternarModoTV(false);
  });
  // Sair da tela cheia pelo navegador (F11/Esc) também sai do modo TV
  document.addEventListener('fullscreenchange', () => {
    if (!document.fullscreenElement && modoTV) alternarModoTV(false);
  });
  if (new URLSearchParams(location.search).get('tv') === '1') {
    modoTV = true;                       // sem fullscreen automático: o navegador exige um clique
    document.body.classList.add('modo-tv');
    const btn = document.getElementById('btnTV');
    if (btn) btn.setAttribute('aria-pressed', 'true');
  }
}

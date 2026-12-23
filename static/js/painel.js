// painel.js — Extras do painel: título/ícone da aba, pausa com aba escondida e modo TV

// ── Título e ícone da aba ────────────────────────────────────
// "(3) Monitor de Toner" = 3 impressoras críticas/baixas; o ícone ganha uma bolinha
// vermelha (críticas) ou laranja (só baixas). Dá para perceber o problema sem abrir a aba.

import { carregarDados } from './api.js';
import { ordenarLista } from './filters.js';
import { criarCard, renderizar } from './render.js';
import { estado } from './state.js';

export const TITULO_BASE = 'Monitor de Toner';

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

export function atualizarTituloAba(resumo) {
  if (!resumo) return;
  const crit = resumo.criticas || 0, baixas = resumo.baixas || 0;
  const n = crit + baixas;
  document.title = n > 0 ? `(${n}) ${TITULO_BASE}` : TITULO_BASE;
  const link = document.querySelector('link[rel="icon"][type="image/svg+xml"]');
  if (link) link.href = crit > 0 ? _iconeSvg('#ef4444') : baixas > 0 ? _iconeSvg('#f59e0b') : '/static/favicon.svg';
}

// ── Aba escondida: não consulta; ao voltar, atualiza se estiver velho ──
export const ATUALIZAR_AO_VOLTAR_SEG = 30;

function _aoMudarVisibilidade() {
  if (document.hidden) return;
  if (estado.ultimaCarga && (Date.now() - estado.ultimaCarga) / 1000 > ATUALIZAR_AO_VOLTAR_SEG) {
    carregarDados();
  }
}

// ── Modo TV ──────────────────────────────────────────────────
// Tela cheia com TODAS as impressoras de uma vez, sem rolagem: os cartões são
// dispostos em grade e reduzidos/ampliados para caber na tela (a tela inteira é
// reaproveitada: o cálculo testa todas as combinações de colunas × linhas).
// Entra pelo botão ou abrindo /?tv=1 ; sai com Esc ou clicando de novo no botão.
export const TV_BASE_W = 300, TV_BASE_H = 150;   // tamanho "de projeto" de um cartão, em px
export const TV_GAP = 8, TV_ESCALA_MAX = 1.8;    // espaço entre cartões; limite de ampliação (poucas impressoras)

// Escolhe colunas × linhas que dão a MAIOR escala para n cartões em W × H.
export function calcularGradeTV(n, W, H, gap = TV_GAP, bw = TV_BASE_W, bh = TV_BASE_H, maxS = TV_ESCALA_MAX) {
  if (!n || W <= 0 || H <= 0) return null;
  let melhor = null;
  for (let cols = 1; cols <= n; cols++) {
    const rows = Math.ceil(n / cols);
    const cw = (W - gap * (cols - 1)) / cols;
    const ch = (H - gap * (rows - 1)) / rows;
    if (cw <= 0 || ch <= 0) continue;
    const s = Math.min(cw / bw, ch / bh);
    if (!melhor || s > melhor.s) melhor = { cols, rows, cw, ch, s };
  }
  if (!melhor) return null;
  melhor.s = Math.min(melhor.s, maxS);
  return melhor;
}

export function ajustarGradeTV() {
  const grid = document.getElementById('grid');
  if (!estado.modoTV || !grid) return;
  const n = grid.querySelectorAll('.tv-cell').length;
  if (!n) { grid.removeAttribute('style'); return; }
  const cs = getComputedStyle(grid);
  const padX = parseFloat(cs.paddingLeft) + parseFloat(cs.paddingRight);
  const topo = grid.getBoundingClientRect().top + window.scrollY;
  const reserva = 38;                              // rodapé: "Próxima atualização em ..."
  const g = calcularGradeTV(n, window.innerWidth - padX, window.innerHeight - topo - reserva);
  if (!g) return;
  grid.style.gridTemplateColumns = `repeat(${g.cols}, ${g.cw}px)`;
  grid.style.gridAutoRows        = `${g.ch}px`;
  grid.style.gap                 = `${TV_GAP}px`;
  grid.style.justifyContent      = 'center';
  grid.style.alignContent        = 'center';
  grid.style.setProperty('--tv-s',  g.s);
  grid.style.setProperty('--tv-bw', `${g.cw / g.s}px`);   // o cartão é desenhado nesse tamanho e depois escalado
  grid.style.setProperty('--tv-bh', `${g.ch / g.s}px`);
}

export function renderizarTV(grid) {
  const lista = ordenarLista(estado.todosOsDados, 'gravidade');      // mais urgentes primeiro
  if (!lista.length) {
    grid.removeAttribute('style');
    grid.innerHTML = '<div class="tv-ok">Nenhuma impressora cadastrada</div>';
    return;
  }
  grid.innerHTML = lista.map(d => `<div class="tv-cell">${criarCard(d)}</div>`).join('');
  ajustarGradeTV();
}

export function alternarModoTV(forcar) {
  estado.modoTV = (typeof forcar === 'boolean') ? forcar : !estado.modoTV;
  if (!estado.modoTV) { const g = document.getElementById('grid'); if (g) g.removeAttribute('style'); }
  document.body.classList.toggle('modo-tv', estado.modoTV);
  const btn = document.getElementById('btnTV');
  if (btn) btn.setAttribute('aria-pressed', String(estado.modoTV));
  try {
    if (estado.modoTV && !document.fullscreenElement && document.documentElement.requestFullscreen) {
      document.documentElement.requestFullscreen().catch(() => {});
    } else if (!estado.modoTV && document.fullscreenElement) {
      document.exitFullscreen().catch(() => {});
    }
  } catch (_) {}
  renderizar();
}

export function iniciarPainelExtras() {
  document.addEventListener('visibilitychange', _aoMudarVisibilidade);
  let _rt; window.addEventListener('resize', () => { clearTimeout(_rt); _rt = setTimeout(ajustarGradeTV, 120); });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && estado.modoTV) alternarModoTV(false);
  });
  // Sair da tela cheia pelo navegador (F11/Esc) também sai do modo TV
  document.addEventListener('fullscreenchange', () => {
    if (!document.fullscreenElement && estado.modoTV) alternarModoTV(false);
  });
  if (new URLSearchParams(location.search).get('tv') === '1') {
    estado.modoTV = true;                       // sem fullscreen automático: o navegador exige um clique
    document.body.classList.add('modo-tv');
    const btn = document.getElementById('btnTV');
    if (btn) btn.setAttribute('aria-pressed', 'true');
  }
}

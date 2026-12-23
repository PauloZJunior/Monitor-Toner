/**
 * events.js
 * ─────────────────────────────────────────────────────────────
 * Centraliza TODOS os addEventListener do projeto.
 * Substitui os atributos onclick/onchange/onkeydown removidos do HTML.
 *
 * Carregado por ÚLTIMO no index.html (após todos os outros scripts),
 * garantindo que as funções dos demais módulos já estejam disponíveis.
 * ─────────────────────────────────────────────────────────────
 */

import { carregarDados } from './api.js';
import { confirmarSenha, fazerLogout, toggleSenha } from './auth.js';
import { abrirGerenciador, cancelarForm, confirmarExclusao, editarImpressora, fecharConfirm, fecharModal, fecharSeClicouFora, mudarTab, salvarImpressora } from './crud.js';
import { filtrarEmpresa, filtrarStatus, filtrarTipo, ordenarPor } from './filters.js';
import { abrirHistorico, fecharHistorico, mudarDias } from './historico.js';
import { abrirNotificacoes, fecharNotificacoes, salvarNotificacoes, testarEmail, testarWebhook, toggleEmailFields } from './notificacao.js';
import { alternarModoTV } from './painel.js';
import { alternarTema } from './theme.js';
import { abrirTrocaSenha, abrirUsuarios, alternarBloqueioUsuario, criarUsuario, excluirUsuario, fecharTrocaSenha, fecharUsuarios, mudarPapelUsuario, salvarSenha } from './usuarios.js';
import { despertarTodas } from './wake.js';

document.addEventListener('DOMContentLoaded', function () {

  /* ══════════════════════════════════════════
     HEADER — botões principais
  ══════════════════════════════════════════ */

  const btnWake = document.getElementById('btnWake');
  if (btnWake) btnWake.addEventListener('click', despertarTodas);

  const btnRefresh = document.getElementById('btnRefresh');
  if (btnRefresh) btnRefresh.addEventListener('click', () => carregarDados(true));

  const btnLogout = document.getElementById('btnLogout');
  if (btnLogout) btnLogout.addEventListener('click', fazerLogout);

  const btnNotificacoes = document.getElementById('btnNotificacoes');
  if (btnNotificacoes) btnNotificacoes.addEventListener('click', abrirNotificacoes);

  const btnGerenciar = document.getElementById('btnGerenciar');
  if (btnGerenciar) btnGerenciar.addEventListener('click', abrirGerenciador);

  const btnTema = document.getElementById('btnTema');
  if (btnTema) btnTema.addEventListener('click', alternarTema);

  /* ══════════════════════════════════════════
     TOOLBAR — filtros e busca
  ══════════════════════════════════════════ */

  const selStatus = document.getElementById('selStatus');
  if (selStatus) selStatus.addEventListener('change', function () {
    filtrarStatus(this.value);
  });

  const selEmpresa = document.getElementById('selEmpresa');
  if (selEmpresa) selEmpresa.addEventListener('change', function () {
    filtrarEmpresa(this.value || null);
  });

  const selTipo = document.getElementById('selTipo');
  if (selTipo) selTipo.addEventListener('change', function () {
    filtrarTipo(this.value || null);
  });

  const selOrdem = document.getElementById('selOrdem');
  if (selOrdem) selOrdem.addEventListener('change', function () {
    ordenarPor(this.value);
  });

  const btnTV = document.getElementById('btnTV');
  if (btnTV) btnTV.addEventListener('click', () => alternarModoTV());

  /* ══════════════════════════════════════════
     WAKE TOAST
  ══════════════════════════════════════════ */

  const btnWakeToastClose = document.getElementById('btnWakeToastClose');
  if (btnWakeToastClose) btnWakeToastClose.addEventListener('click', function () {
    document.getElementById('wakeToast').classList.add('hidden');
  });

  /* ══════════════════════════════════════════
     MODAL GERENCIADOR
  ══════════════════════════════════════════ */

  const modalBackdrop = document.getElementById('modalBackdrop');
  if (modalBackdrop) modalBackdrop.addEventListener('click', fecharSeClicouFora);

  const btnFecharModal = document.getElementById('btnFecharModal');
  if (btnFecharModal) btnFecharModal.addEventListener('click', fecharModal);

  // Tabs do modal — usa data-tab para identificar qual aba abrir
  document.querySelectorAll('.modal-tab[data-tab]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      mudarTab(this.dataset.tab);
    });
  });

  const btnCancelarForm = document.getElementById('btnCancelarForm');
  if (btnCancelarForm) btnCancelarForm.addEventListener('click', cancelarForm);

  const btnSalvar = document.getElementById('btnSalvar');
  if (btnSalvar) btnSalvar.addEventListener('click', salvarImpressora);

  /* ══════════════════════════════════════════
     CONFIRM DIALOG
  ══════════════════════════════════════════ */

  const btnFecharConfirm = document.getElementById('btnFecharConfirm');
  if (btnFecharConfirm) btnFecharConfirm.addEventListener('click', fecharConfirm);

  /* ══════════════════════════════════════════
     MODAL DE SENHA (Auth)
  ══════════════════════════════════════════ */

  // o <form> cuida do Enter; aqui só impedimos o envio "de verdade" da página
  const authForm = document.getElementById('authForm');
  if (authForm) authForm.addEventListener('submit', function (e) { e.preventDefault(); confirmarSenha(); });

  const authToggle = document.getElementById('authToggle');
  if (authToggle) authToggle.addEventListener('click', toggleSenha);


  /* ══════════════════════════════════════════
     USUÁRIOS E TROCA DE SENHA
  ══════════════════════════════════════════ */

  const on = (id, evento, fn) => { const el = document.getElementById(id); if (el) el.addEventListener(evento, fn); };
  on('btnUsuarios', 'click', abrirUsuarios);
  on('btnFecharUsuarios', 'click', fecharUsuarios);
  on('btnMinhaSenha', 'click', () => abrirTrocaSenha(null));
  on('btnFecharSenha', 'click', fecharTrocaSenha);
  on('senhaForm', 'submit', function (e) { e.preventDefault(); salvarSenha(); });
  on('usuarioNovoForm', 'submit', function (e) { e.preventDefault(); criarUsuario(); });
  on('usuariosBackdrop', 'click', function (e) { if (e.target === this) fecharUsuarios(); });
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape') return;
    if (!document.getElementById('senhaModal').classList.contains('hidden')) fecharTrocaSenha();
    else fecharUsuarios();          // a tela de login não fecha: sem login não há painel
  });

  /* ══════════════════════════════════════════
     MODAL HISTÓRICO
  ══════════════════════════════════════════ */

  const histModalBackdrop = document.getElementById('histModalBackdrop');
  if (histModalBackdrop) histModalBackdrop.addEventListener('click', function (e) {
    if (e.target === this) fecharHistorico();
  });

  const btnFecharHistorico = document.getElementById('btnFecharHistorico');
  if (btnFecharHistorico) btnFecharHistorico.addEventListener('click', fecharHistorico);

  // Botões de seleção de período (7 / 15 / 30 / 60 dias)
  document.querySelectorAll('.dias-btn[data-dias]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      mudarDias(parseInt(this.dataset.dias, 10), this);
    });
  });

  /* ══════════════════════════════════════════
     MODAL NOTIFICAÇÕES
  ══════════════════════════════════════════ */

  const notifModalBackdrop = document.getElementById('notifModalBackdrop');
  if (notifModalBackdrop) notifModalBackdrop.addEventListener('click', function (e) {
    if (e.target === this) fecharNotificacoes();
  });

  const btnFecharNotificacoes = document.getElementById('btnFecharNotificacoes');
  if (btnFecharNotificacoes) btnFecharNotificacoes.addEventListener('click', fecharNotificacoes);

  const btnCancelarNotificacoes = document.getElementById('btnCancelarNotificacoes');
  if (btnCancelarNotificacoes) btnCancelarNotificacoes.addEventListener('click', fecharNotificacoes);

  const nEmailAtivo = document.getElementById('nEmailAtivo');
  if (nEmailAtivo) nEmailAtivo.addEventListener('change', toggleEmailFields);

  const btnTestarEmail = document.getElementById('btnTestarEmail');
  if (btnTestarEmail) btnTestarEmail.addEventListener('click', testarEmail);

  const btnTestarWebhook = document.getElementById('btnTestarWebhook');
  if (btnTestarWebhook) btnTestarWebhook.addEventListener('click', testarWebhook);

  const btnSalvarNotificacoes = document.getElementById('btnSalvarNotificacoes');
  if (btnSalvarNotificacoes) btnSalvarNotificacoes.addEventListener('click', salvarNotificacoes);

});

/* ══════════════════════════════════════════
   BOTÕES CRIADOS PELO JS (cartões, lista do gerenciador, tela de erro)
   Um único ouvinte no document, guiado por data-acao. Os dados vão em atributos
   data-* (escapados com esc()), nunca dentro de um onclick="..." — assim um nome
   com aspas ou barra invertida não quebra o botão e o CSP dispensa 'unsafe-inline'.
══════════════════════════════════════════ */
document.addEventListener('click', function (e) {
  const el = e.target && e.target.closest ? e.target.closest('[data-acao]') : null;
  if (!el) return;
  const id = Number(el.dataset.id);
  switch (el.dataset.acao) {
    case 'historico':  abrirHistorico(id, el.dataset.nome || ''); break;
    case 'editar':     editarImpressora(id); break;
    case 'excluir':    confirmarExclusao(id, el.dataset.nome || ''); break;
    case 'recarregar': carregarDados(); break;
    case 'usuario-senha':    abrirTrocaSenha({ id, nome: el.dataset.nome || '' }); break;
    case 'usuario-bloquear': alternarBloqueioUsuario(id, el.dataset.ativo === '1'); break;
    case 'usuario-excluir':  excluirUsuario(id, el); break;
  }
});

// <select> de permissão na lista de usuários
document.addEventListener('change', function (e) {
  const el = e.target && e.target.closest ? e.target.closest('[data-acao="usuario-papel"]') : null;
  if (el) mudarPapelUsuario(Number(el.dataset.id), el.value);
});

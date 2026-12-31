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
import { abrirAuditoria, auditoriaAberta, fecharAuditoria, filtrouAuditoria, irParaPagina } from './auditoria.js';
import { abrirCustos, aplicarPeriodo, baixarCsvCustos, carregarRelatorio, custosAberto, removerPreco, salvarPreco, tentarFecharCustos } from './custos.js';
import { adicionarItem, cancelarRenomear, excluirItem, iniciarRenomear, salvarRenomear } from './cadastros.js';
import { abrirGerenciador, confirmarExclusao, editarImpressora, fecharConfirm, salvarImpressora, tentarCancelarForm, tentarFecharModal, tentarMudarTab } from './crud.js';
import { filtrarDepartamento, filtrarEmpresa, filtrarModelo, filtrarStatus, filtrarTipo, limparFiltros, ordenarPor } from './filters.js';
import { abrirHistorico, fecharHistorico, mudarDias } from './historico.js';
import { abrirNotificacoes, salvarNotificacoes, tentarFecharNotificacoes, testarEmail, testarWebhook, toggleEmailFields } from './notificacao.js';
import { alternarModoTV } from './painel.js';
import { alternarTema } from './theme.js';
import { abrirTrocaSenha, abrirUsuarios, alternarBloqueioUsuario, criarUsuario, excluirUsuario, fecharTrocaSenha, mudarPapelUsuario, salvarSenha, tentarFecharUsuarios } from './usuarios.js';
import { despertarTodas } from './wake.js';
import { estado } from './state.js';

document.addEventListener('DOMContentLoaded', function () {
  const on0 = (id, fn) => { const el = document.getElementById(id); if (el) el.addEventListener('click', fn); };
  estado.aoMudarCadastro = () => carregarDados(true);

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

  const btnLimparFiltros = document.getElementById('btnLimparFiltros');
  if (btnLimparFiltros) btnLimparFiltros.addEventListener('click', limparFiltros);

  const selDepartamento = document.getElementById('selDepartamento');
  if (selDepartamento) selDepartamento.addEventListener('change', function () {
    filtrarDepartamento(this.value || null);
  });

  // Painel "Filtrar": abre/fecha pelo botão, por Esc ou clicando fora
  const btnFiltros = document.getElementById('btnFiltros');
  const painelFiltros = document.getElementById('painelFiltros');
  const alternarFiltros = (abrir) => {
    if (!painelFiltros) return;
    const aberto = abrir === undefined ? painelFiltros.classList.contains('hidden') : abrir;
    painelFiltros.classList.toggle('hidden', !aberto);
    btnFiltros.setAttribute('aria-expanded', aberto ? 'true' : 'false');
  };
  if (btnFiltros) btnFiltros.addEventListener('click', () => alternarFiltros());
  on0('btnFecharFiltros', () => alternarFiltros(false));
  on0('btnLimparPainel', limparFiltros);
  document.addEventListener('click', e => {
    if (painelFiltros && !painelFiltros.classList.contains('hidden') && !e.target.closest('.filtros-wrap')) alternarFiltros(false);
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && painelFiltros && !painelFiltros.classList.contains('hidden')) { alternarFiltros(false); btnFiltros.focus(); }
  });

  // Cartões do resumo = atalhos do filtro de status (clicar de novo no ativo volta para "todos")
  document.querySelectorAll('.summary-item[data-status]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      const alvo = this.dataset.status;
      filtrarStatus(estado.filtroStatus === alvo && alvo !== 'todos' ? 'todos' : alvo);
    });
  });

  // Título "Monitor de Toner" = atualizar a página
  const tituloHome = document.getElementById('tituloHome');
  if (tituloHome) tituloHome.addEventListener('click', function (ev) { ev.preventDefault(); location.reload(); });

  const selModelo = document.getElementById('selModelo');
  if (selModelo) selModelo.addEventListener('change', function () {
    filtrarModelo(this.value || null);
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

  // Janelas com formulário (gerenciar, usuários, alertas) NÃO fecham ao clicar no fundo: um clique
  // sem querer não pode jogar fora o que foi digitado. Fecham pelo ×, por "Cancelar" ou ao salvar.

  const btnFecharModal = document.getElementById('btnFecharModal');
  if (btnFecharModal) btnFecharModal.addEventListener('click', tentarFecharModal);

  // Tabs do modal — usa data-tab para identificar qual aba abrir
  document.querySelectorAll('.modal-tab[data-tab]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      tentarMudarTab(this.dataset.tab);
    });
  });

  const cadastroForm = document.getElementById('cadastroForm');
  if (cadastroForm) cadastroForm.addEventListener('submit', function (ev) { ev.preventDefault(); adicionarItem(); });

  const btnCancelarForm = document.getElementById('btnCancelarForm');
  if (btnCancelarForm) btnCancelarForm.addEventListener('click', tentarCancelarForm);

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

  const el_ = id => document.getElementById(id);
  const on = (id, evento, fn) => { const el = document.getElementById(id); if (el) el.addEventListener(evento, fn); };
  on('btnUsuarios', 'click', abrirUsuarios);
  on('btnFecharUsuarios', 'click', tentarFecharUsuarios);
  // Custos
  on('btnCustos', 'click', abrirCustos);
  on('btnFecharCustos', 'click', tentarFecharCustos);
  on('btnCustosCsv', 'click', baixarCsvCustos);
  on('cPrecoForm', 'submit', function (e) { e.preventDefault(); salvarPreco(); });
  on('cPeriodo', 'change', function () { aplicarPeriodo(); carregarRelatorio(); });
  ['cDe', 'cAte'].forEach(id => on(id, 'change', function () { el_('cPeriodo').value = 'custom'; carregarRelatorio(); }));
  ['cEmpresa', 'cDepartamento', 'cModelo', 'cAgrupar', 'cOrdenar'].forEach(id => on(id, 'change', carregarRelatorio));
  // Auditoria
  on('btnAuditoria', 'click', abrirAuditoria);
  on('btnFecharAuditoria', 'click', fecharAuditoria);
  on('btnAuditoriaAnterior', 'click', () => irParaPagina(-1));
  on('btnAuditoriaProxima', 'click', () => irParaPagina(1));
  ['aUsuario', 'aAcao', 'aDe', 'aAte'].forEach(id => on(id, 'change', filtrouAuditoria));
  let _timerBusca = null;
  on('aBusca', 'input', function () { clearTimeout(_timerBusca); _timerBusca = setTimeout(filtrouAuditoria, 300); });
  const fundoAuditoria = document.getElementById('auditoriaBackdrop');
  if (fundoAuditoria) fundoAuditoria.addEventListener('click', function (e) { if (e.target === this) fecharAuditoria(); });
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape') return;
    if (auditoriaAberta()) fecharAuditoria();
    else if (custosAberto()) tentarFecharCustos();
  });
  on('btnMinhaSenha', 'click', () => abrirTrocaSenha(null));
  on('btnFecharSenha', 'click', fecharTrocaSenha);
  on('senhaForm', 'submit', function (e) { e.preventDefault(); salvarSenha(); });
  on('usuarioNovoForm', 'submit', function (e) { e.preventDefault(); criarUsuario(); });
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape') return;
    if (!document.getElementById('senhaModal').classList.contains('hidden')) fecharTrocaSenha();
    else tentarFecharUsuarios();    // a tela de login não fecha: sem login não há painel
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

  const btnFecharNotificacoes = document.getElementById('btnFecharNotificacoes');
  if (btnFecharNotificacoes) btnFecharNotificacoes.addEventListener('click', tentarFecharNotificacoes);

  const btnCancelarNotificacoes = document.getElementById('btnCancelarNotificacoes');
  if (btnCancelarNotificacoes) btnCancelarNotificacoes.addEventListener('click', tentarFecharNotificacoes);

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
    case 'cad-renomear': iniciarRenomear(id); break;
    case 'cad-cancelar': cancelarRenomear(); break;
    case 'cad-salvar':   salvarRenomear(id); break;
    case 'cad-excluir':  excluirItem(id, el.dataset.nome || '', Number(el.dataset.uso) || 0); break;
    case 'preco-remover': removerPreco(id); break;
    case 'usuario-senha':    abrirTrocaSenha({ id, nome: el.dataset.nome || '' }); break;
    case 'usuario-bloquear': alternarBloqueioUsuario(id, el.dataset.ativo === '1'); break;
    case 'usuario-excluir':  excluirUsuario(id, el); break;
  }
});

// Enter no campo de renomear salva
document.addEventListener('keydown', function (e) {
  if (e.key === 'Enter' && e.target && e.target.id === 'cadastroEdicao') { e.preventDefault(); salvarRenomear(Number(e.target.dataset.id)); }
});

// <select> de permissão na lista de usuários
document.addEventListener('change', function (e) {
  const el = e.target && e.target.closest ? e.target.closest('[data-acao="usuario-papel"]') : null;
  if (el) mudarPapelUsuario(Number(el.dataset.id), el.value);
});

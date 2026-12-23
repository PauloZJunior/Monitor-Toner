// main.js — Ponto de entrada: a página carrega só este arquivo e ele puxa os demais por import.

import './theme.js';     // aplica o tema salvo
import './events.js';    // liga todos os botões e campos

import { carregarDados } from './api.js';
import { verificarAuth } from './auth.js';
import { carregarPrefs } from './filters.js';
import { iniciarPainelExtras } from './painel.js';
import { renderizar } from './render.js';

document.addEventListener('DOMContentLoaded', () => {
  carregarPrefs();                       // filtros e ordenação da última visita
  iniciarPainelExtras();                 // modo TV (?tv=1), aba escondida, título
  // Busca
  document.getElementById('searchBox').addEventListener('input', renderizar);

  // Verifica autenticação e inicia
  // Sem login não há dados: primeiro confere a sessão, depois carrega.
  verificarAuth().then(ok => { if (ok) carregarDados(); });
  setInterval(verificarAuth, 5 * 60 * 1000);
});

// main.js — Inicialização da aplicação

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

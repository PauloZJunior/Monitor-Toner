// state.js — Estado global da aplicação
// Tudo que muda durante o uso fica neste objeto: um módulo ES não pode reatribuir uma
// variável importada, mas pode alterar as propriedades de um objeto importado.
export const estado = {
  todosOsDados: [],
  filtroStatus: 'todos',
  filtroEmpresa: null,
  filtroTipo: null,
  filtroModelo: null,
  filtroDepartamento: null,
  ordenacao: 'padrao',
  modoTV: false,
  ultimaCarga: 0, // Date.now() da última resposta do servidor
  countdown: 300,
  countdownTimer: undefined,
  tabAtual: 'lista',
  _isAutenticado: false,
  _usuario: null, // { usuario, nome, papel, permissoes } de quem está logado
  _authCallback: null,
  _histImpId: null,
  _histDias: 7,
  _histChart: null,
  _idParaExcluir: null,
};

export const STATUS_LABEL = {
  ok:       'Normal',
  medio:    'Médio',
  baixo:    'Baixo',
  critico:  'Crítico',
  offline:  'Offline',
  sem_dados:'Sem dados'
};

// Sanitização XSS — escapa HTML em dados vindos do servidor
export function esc(str) {
  if (!str && str !== 0) return '';
  return String(str)
    .replace(/&/g,'&amp;')
    .replace(/</g,'&lt;')
    .replace(/>/g,'&gt;')
    .replace(/"/g,'&quot;')
    .replace(/'/g,'&#39;');
}

// descarte.js — Avisa antes de jogar fora o que foi digitado e ainda não foi salvo.
//
// Cada janela com formulário guarda uma "foto" dos campos quando abre (ou depois de salvar).
// Ao fechar pelo × ou por Cancelar, se os campos mudaram desde a foto, pergunta antes de fechar.

const fotos = {};

function campos(raiz) {
  const el = typeof raiz === 'string' ? document.getElementById(raiz) : raiz;
  return el ? [...el.querySelectorAll('input, select, textarea')] : [];
}

function foto(raiz) {
  return campos(raiz).map(e => (e.type === 'checkbox' || e.type === 'radio') ? (e.checked ? '1' : '0') : e.value).join('\u0001');
}

export function marcarLimpo(chave, raiz) { fotos[chave] = foto(raiz); }

export function temAlteracoes(chave, raiz) { return chave in fotos && fotos[chave] !== foto(raiz); }

// true = pode fechar (nada a perder, ou a pessoa confirmou)
export function confirmarDescarte(chave, raiz) {
  if (!temAlteracoes(chave, raiz)) return true;
  return window.confirm('Há alterações que ainda não foram salvas. Descartar e fechar?');
}

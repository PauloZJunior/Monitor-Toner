// api.js — Chamadas fetch para o servidor

import { definirUsuario, exigirAuth } from './auth.js';
import { popularDepartamentos, popularEmpresas, popularModelos } from './filters.js';
import { atualizarTituloAba } from './painel.js';
import { renderizar } from './render.js';
import { esc, estado } from './state.js';

export async function carregarDados(forcar = false) {
  document.getElementById('btnRefresh').classList.add('loading');
  document.getElementById('loadingOverlay').classList.remove('hidden');
  try {
    const res = await fetch(forcar ? '/api/impressoras?forcar=1' : '/api/impressoras');
    if (res.status === 401) {              // sessão expirou ou foi encerrada: volta para a tela de login
      definirUsuario(null);
      exigirAuth(() => carregarDados(forcar));
      return;
    }
    if (!res.ok) {
      let msg = `HTTP ${res.status}`;
      try { const err = await res.json(); msg += ': ' + (err.erro || err.message || ''); } catch(_) {}
      throw new Error(msg);
    }
    const data = await res.json();
    if (!data.impressoras) throw new Error('Resposta inválida do servidor');
    estado.todosOsDados = data.impressoras;
    document.getElementById('s-total').textContent   = data.resumo.total;
    document.getElementById('s-online').textContent  = data.resumo.online;
    document.getElementById('s-critico').textContent = data.resumo.criticas + data.resumo.baixas;
    document.getElementById('s-offline').textContent = data.resumo.offline;
    document.getElementById('lastUpdate').textContent = data.atualizado_em;
    estado.ultimaCarga = Date.now();
    popularEmpresas(estado.todosOsDados);
    popularModelos(estado.todosOsDados);
    popularDepartamentos(estado.todosOsDados);
    renderizar();
    atualizarTituloAba(data.resumo);
    clearInterval(estado.countdownTimer);
    // próximo refresh logo depois da próxima varredura do servidor
    estado.countdown = Math.max(15, (data.intervalo_varredura || 300) - (data.idade_segundos || 0) + 5);
    iniciarCountdown();
  } catch(e) {
    console.error('Erro ao carregar dados:', e);
    document.getElementById('grid').innerHTML =
      `<div class="empty-state">
        ❌ Erro ao conectar com o servidor.<br>
        <span style="font-size:.75rem;color:var(--text3);font-family:monospace">${esc(e.message)}</span><br>
        <button class="btn btn-ghost" style="margin-top:1rem" data-acao="recarregar">
          Tentar novamente
        </button>
      </div>`;
  } finally {
    document.getElementById('btnRefresh').classList.remove('loading');
    document.getElementById('loadingOverlay').classList.add('hidden');
  }
}

export function iniciarCountdown() {
  estado.countdownTimer = setInterval(() => {
    if (document.hidden) return;      // aba escondida: não conta nem consulta (volta em painel.js)
    estado.countdown--;
    const m = Math.floor(estado.countdown / 60);
    const s = String(estado.countdown % 60).padStart(2, '0');
    document.getElementById('nextRefresh').textContent = `Próxima atualização em ${m}:${s}`;
    if (estado.countdown <= 0) { clearInterval(estado.countdownTimer); carregarDados(); }
  }, 1000);
}

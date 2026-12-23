// api.js — Chamadas fetch para o servidor

async function carregarDados(forcar = false) {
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
    todosOsDados = data.impressoras;
    document.getElementById('s-total').textContent   = data.resumo.total;
    document.getElementById('s-online').textContent  = data.resumo.online;
    document.getElementById('s-critico').textContent = data.resumo.criticas + data.resumo.baixas;
    document.getElementById('s-offline').textContent = data.resumo.offline;
    document.getElementById('lastUpdate').textContent = data.atualizado_em;
    ultimaCarga = Date.now();
    popularEmpresas(todosOsDados);
    renderizar();
    atualizarTituloAba(data.resumo);
    clearInterval(countdownTimer);
    // próximo refresh logo depois da próxima varredura do servidor
    countdown = Math.max(15, (data.intervalo_varredura || 300) - (data.idade_segundos || 0) + 5);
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

function iniciarCountdown() {
  countdownTimer = setInterval(() => {
    if (document.hidden) return;      // aba escondida: não conta nem consulta (volta em painel.js)
    countdown--;
    const m = Math.floor(countdown / 60);
    const s = String(countdown % 60).padStart(2, '0');
    document.getElementById('nextRefresh').textContent = `Próxima atualização em ${m}:${s}`;
    if (countdown <= 0) { clearInterval(countdownTimer); carregarDados(); }
  }, 1000);
}

"""database/notificacao.py — configuração de alertas e controle de alertas já enviados."""
from database import get_conn


# ── CONFIG NOTIFICAÇÃO ────────────────────────────────
def get_config_notificacao():
    """Retorna todas as configurações de notificação."""
    defaults = {
        "email_ativo":       "0",
        "email_smtp":        "",
        "email_porta":       "587",
        "email_usuario":     "",
        "email_senha":       "",
        "email_tls":         "1",
        "email_destinos":    "",
        "webhook_ativo":     "0",
        "webhook_url":       "",
        "webhook_tipo":      "generic",
        "nivel_alerta":      "critico",
        "intervalo_horas":   "0",      # 0 = avisa uma vez e só repete se piorar ou após resolver
    }
    with get_conn() as conn:
        rows = conn.execute("SELECT chave, valor FROM config_notificacao").fetchall()
        for row in rows:
            defaults[row["chave"]] = row["valor"]
    return defaults


def salvar_config_notificacao(configs: dict):
    """Salva configurações de notificação."""
    with get_conn() as conn:
        for chave, valor in configs.items():
            conn.execute("""
                INSERT INTO config_notificacao (chave, valor)
                VALUES (?, ?)
                ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor
            """, (chave, str(valor)))
        conn.commit()


# ── ALERTAS ENVIADOS ──────────────────────────────────
def alerta_ja_enviado(impressora_id, nivel, horas=4):
    """
    Já avisou sobre este nível? Com `horas` > 0, só conta se o aviso for recente
    (repete depois disso). Com horas = 0 (ou None) conta qualquer aviso anterior:
    o alerta só é enviado UMA vez por nível, até a impressora ser resolvida.
    """
    with get_conn() as conn:
        if not horas:
            row = conn.execute(
                "SELECT 1 FROM alertas_enviados WHERE impressora_id=? AND nivel_alerta=?",
                (impressora_id, nivel)).fetchone()
        else:
            row = conn.execute("""
                SELECT enviado_em FROM alertas_enviados
                WHERE impressora_id=? AND nivel_alerta=?
                  AND enviado_em >= datetime('now', ?, 'localtime')
            """, (impressora_id, nivel, f"-{horas} hours")).fetchone()
        return row is not None


def limpar_alertas_outros_niveis(pares):
    """
    pares = [(impressora_id, nivel_atual), ...]. Apaga os avisos dos OUTROS níveis
    dessas impressoras. Assim, se uma impressora vai de crítico → baixo → crítico,
    o segundo "crítico" gera um aviso novo (o antigo já não vale).
    """
    pares = list(pares)
    if not pares:
        return
    with get_conn() as conn:
        conn.executemany(
            "DELETE FROM alertas_enviados WHERE impressora_id=? AND nivel_alerta<>?", pares)
        conn.commit()


def registrar_alerta_enviado(impressora_id, nivel):
    with get_conn() as conn:
        conn.execute("""
            INSERT INTO alertas_enviados (impressora_id, nivel_alerta)
            VALUES (?, ?)
            ON CONFLICT(impressora_id, nivel_alerta)
            DO UPDATE SET enviado_em=datetime('now','localtime')
        """, (impressora_id, nivel))
        conn.commit()


def limpar_alertas_resolvidos_lote(ids):
    """Remove alertas de várias impressoras de uma vez (uma conexão, um DELETE)."""
    ids = list(ids)
    if not ids:
        return
    marcas = ",".join("?" * len(ids))
    with get_conn() as conn:
        conn.execute(f"DELETE FROM alertas_enviados WHERE impressora_id IN ({marcas})", ids)
        conn.commit()


def limpar_alertas_resolvidos(impressora_id):
    """Remove alertas quando impressora volta ao normal."""
    with get_conn() as conn:
        conn.execute(
            "DELETE FROM alertas_enviados WHERE impressora_id=?",
            (impressora_id,)
        )
        conn.commit()

"""database/historico.py — histórico de leituras, sparklines e limpeza."""
from database import get_conn


# ── HISTÓRICO ─────────────────────────────────────────
def salvar_historico(impressora_id, percentual, status, tempo_resposta=None):
    """Salva uma leitura no histórico."""
    with get_conn() as conn:
        conn.execute("""
            INSERT INTO historico (impressora_id, percentual, status, tempo_resposta)
            VALUES (?, ?, ?, ?)
        """, (impressora_id, percentual, status, tempo_resposta))
        conn.commit()


def buscar_historico(impressora_id, dias=30, limite=200):
    """Retorna histórico de uma impressora."""
    with get_conn() as conn:
        rows = conn.execute("""
            SELECT percentual, status, tempo_resposta, registrado_em
            FROM historico
            WHERE impressora_id = ?
              AND registrado_em >= datetime('now', ?, 'localtime')
            ORDER BY registrado_em DESC
            LIMIT ?
        """, (impressora_id, f"-{dias} days", limite)).fetchall()
        return [dict(r) for r in rows]


def buscar_historico_resumido(impressora_id, limite=48):
    """Retorna últimas N leituras para sparkline no card."""
    with get_conn() as conn:
        rows = conn.execute("""
            SELECT percentual, status, tempo_resposta, registrado_em
            FROM historico
            WHERE impressora_id = ?
              AND percentual IS NOT NULL
            ORDER BY registrado_em DESC, id DESC
            LIMIT ?
        """, (impressora_id, limite)).fetchall()
        return [dict(r) for r in reversed(rows)]


def buscar_sparklines(ids, limite=48):
    """
    Sparklines de VÁRIAS impressoras com uma única conexão.
    Devolve {impressora_id: [percentual, ...]} (do mais antigo ao mais novo).
    """
    resultado = {}
    if not ids:
        return resultado
    with get_conn() as conn:
        for id_ in ids:
            rows = conn.execute("""
                SELECT percentual FROM historico
                WHERE impressora_id = ? AND percentual IS NOT NULL
                ORDER BY registrado_em DESC, id DESC
                LIMIT ?
            """, (id_, limite)).fetchall()
            resultado[id_] = [r["percentual"] for r in reversed(rows)]
    return resultado


def ultimo_historico(impressora_id):
    """Última leitura gravada de uma impressora (dict) ou None."""
    with get_conn() as conn:
        r = conn.execute("""
            SELECT percentual, status, tempo_resposta, registrado_em
            FROM historico WHERE impressora_id = ?
            ORDER BY registrado_em DESC, id DESC LIMIT 1
        """, (impressora_id,)).fetchone()
        return dict(r) if r else None


def salvar_historico_lote(linhas):
    """
    Grava várias leituras numa ÚNICA transação.
    linhas: [(impressora_id, percentual, status, tempo_resposta), ...]
    """
    if not linhas:
        return
    with get_conn() as conn:
        conn.executemany("""
            INSERT INTO historico (impressora_id, percentual, status, tempo_resposta)
            VALUES (?, ?, ?, ?)
        """, linhas)
        conn.commit()


def limpar_historico_antigo(dias=90, vacuum_minimo=1000):
    """
    Remove registros mais antigos que N dias (e histórico órfão de impressoras
    excluídas). Só roda VACUUM — que bloqueia o banco — se a limpeza removeu
    bastante coisa (>= vacuum_minimo linhas).
    """
    with get_conn() as conn:
        cur = conn.execute("""
            DELETE FROM historico
            WHERE registrado_em < datetime('now', ?, 'localtime')
        """, (f"-{dias} days",))
        removidos = cur.rowcount
        cur = conn.execute("""
            DELETE FROM historico
            WHERE impressora_id NOT IN (SELECT id FROM impressoras)
        """)
        removidos += cur.rowcount
        conn.commit()
        if removidos >= vacuum_minimo:
            conn.execute("VACUUM")  # recupera espaço após deleções em massa
        return removidos

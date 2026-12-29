"""database/auditoria.py — Registro de quem fez o quê (tabela auditoria)"""
from database import get_conn

__all__ = ["criar_tabela_auditoria", "registrar_auditoria", "listar_auditoria", "limpar_auditoria_antiga"]


def criar_tabela_auditoria(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS auditoria (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            quando  TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
            usuario TEXT    NOT NULL DEFAULT '',
            acao    TEXT    NOT NULL,
            alvo    TEXT    NOT NULL DEFAULT '',
            detalhe TEXT    NOT NULL DEFAULT '',
            ip      TEXT    NOT NULL DEFAULT ''
        )
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_auditoria_quando ON auditoria(quando DESC)")


def registrar_auditoria(usuario, acao, alvo="", detalhe="", ip=""):
    with get_conn() as conn:
        conn.execute("INSERT INTO auditoria (usuario, acao, alvo, detalhe, ip) VALUES (?,?,?,?,?)",
                     (usuario or "", acao, (alvo or "")[:200], (detalhe or "")[:1000], ip or ""))


def _filtro(usuario, acao, de, ate, busca):
    onde, args = [], []
    if usuario:
        onde.append("usuario = ? COLLATE NOCASE"); args.append(usuario)
    if acao:
        onde.append("acao = ?"); args.append(acao)
    if de:
        onde.append("quando >= ?"); args.append(de)
    if ate:
        onde.append("quando < date(?, '+1 day')"); args.append(ate)
    if busca:
        like = "%" + busca.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        onde.append("(alvo LIKE ? ESCAPE '\\' OR detalhe LIKE ? ESCAPE '\\' OR usuario LIKE ? ESCAPE '\\')")
        args += [like, like, like]
    return (" WHERE " + " AND ".join(onde)) if onde else "", args


def listar_auditoria(limite=50, pagina=1, usuario=None, acao=None, de=None, ate=None, busca=None):
    """Devolve (itens, total, usuarios_distintos, acoes_distintas)."""
    limite = max(1, min(int(limite), 200))
    pagina = max(1, int(pagina))
    onde, args = _filtro(usuario, acao, de, ate, busca)
    with get_conn() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM auditoria{onde}", args).fetchone()[0]
        itens = [dict(r) for r in conn.execute(
            f"SELECT id, quando, usuario, acao, alvo, detalhe, ip FROM auditoria{onde} "
            f"ORDER BY id DESC LIMIT ? OFFSET ?", args + [limite, (pagina - 1) * limite])]
        usuarios = [r[0] for r in conn.execute("SELECT DISTINCT usuario FROM auditoria WHERE usuario<>'' ORDER BY usuario COLLATE NOCASE")]
        acoes = [r[0] for r in conn.execute("SELECT DISTINCT acao FROM auditoria ORDER BY acao")]
    return itens, total, usuarios, acoes


def limpar_auditoria_antiga(dias=365):
    with get_conn() as conn:
        return conn.execute("DELETE FROM auditoria WHERE quando < datetime('now','localtime', ?)",
                            (f"-{int(dias)} days",)).rowcount

"""
database/custos.py — Contador de páginas por dia e preço por página (com data de início)

contador_paginas : a primeira e a última leitura do contador vitalício (prtMarkerLifeCount) de cada impressora,
                   por dia. Páginas impressas num período = soma das diferenças entre dias consecutivos (no
                   primeiro dia de uma impressora, a diferença entre a primeira e a última leitura do dia).
precos_pagina    : preço de uma página. modelo='' é o preço padrão; um modelo específico vale só para ele.
                   Cada linha vale a partir de "desde" até a próxima linha do mesmo modelo, então mudar o
                   preço não altera o custo dos períodos anteriores.
"""
from database import get_conn

__all__ = ["criar_tabelas_custos", "salvar_contadores", "listar_contadores", "listar_leituras", "listar_leituras_detalhe", "listar_precos",
           "criar_preco", "excluir_preco", "mover_precos_de_modelo", "apagar_precos_de_modelo",
           "primeiro_dia_com_contador", "PrecoErro"]


class PrecoErro(ValueError):
    pass


def criar_tabelas_custos(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS contador_paginas (
            impressora_id INTEGER NOT NULL,
            dia           TEXT    NOT NULL,
            paginas       INTEGER NOT NULL,
            primeiro      INTEGER,
            impressao     INTEGER,
            copias        INTEGER,
            primeiro_impressao INTEGER,
            primeiro_copias    INTEGER,
            PRIMARY KEY (impressora_id, dia),
            FOREIGN KEY (impressora_id) REFERENCES impressoras(id) ON DELETE CASCADE
        )
    """)
    colunas = {r[1] for r in conn.execute("PRAGMA table_info(contador_paginas)").fetchall()}
    for coluna in ("primeiro", "impressao", "copias", "primeiro_impressao", "primeiro_copias"):
        if coluna not in colunas:          # bancos criados antes: a coluna nova começa vazia
            conn.execute(f"ALTER TABLE contador_paginas ADD COLUMN {coluna} INTEGER")
    if "detalhe_v2" not in colunas:
        # Antes só se somava parte das colunas dos contadores Samsung/HP e das demais marcas. Os valores
        # gravados desde então não servem de base: apaga o detalhe (o Total não muda) e recomeça na próxima leitura.
        conn.execute("ALTER TABLE contador_paginas ADD COLUMN detalhe_v2 INTEGER")
        conn.execute("""UPDATE contador_paginas SET impressao=NULL, copias=NULL, primeiro_impressao=NULL, primeiro_copias=NULL
                        WHERE impressora_id IN (SELECT id FROM impressoras
                                                WHERE lower(COALESCE(modelo,'')) NOT LIKE '%ricoh%'
                                                  AND lower(COALESCE(modelo,'')) NOT LIKE '%brother%')""")
    if "detalhe_v3" not in colunas:
        # A tabela Samsung só atualizava ao abrir a página web da impressora (M4070FR): o detalhe gravado dessas
        # impressoras não é confiável. Apaga (o Total não muda); só a HP M432, Ricoh, Brother e Epson voltam a gravar.
        conn.execute("ALTER TABLE contador_paginas ADD COLUMN detalhe_v3 INTEGER")
        conn.execute("""UPDATE contador_paginas SET impressao=NULL, copias=NULL, primeiro_impressao=NULL, primeiro_copias=NULL
                        WHERE impressora_id IN (SELECT id FROM impressoras
                                                WHERE lower(COALESCE(modelo,'')) NOT LIKE '%ricoh%'
                                                  AND lower(COALESCE(modelo,'')) NOT LIKE '%brother%'
                                                  AND lower(COALESCE(modelo,'')) NOT LIKE '%epson%')""")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS precos_pagina (
            id     INTEGER PRIMARY KEY AUTOINCREMENT,
            modelo TEXT    NOT NULL DEFAULT '',
            valor  REAL    NOT NULL CHECK (valor >= 0),
            desde  TEXT    NOT NULL,
            UNIQUE (modelo, desde)
        )
    """)


def salvar_contadores(linhas):
    """linhas: [(impressora_id, 'AAAA-MM-DD', paginas)] ou [(id, dia, paginas, impressao, copias)].
    A leitura mais recente do dia vence; a primeira do dia fica guardada em 'primeiro*'.
    impressao/copias (só Ricoh) podem ser None."""
    if not linhas:
        return 0
    completas = [tuple(l) + (None,) * (5 - len(l)) for l in linhas]
    with get_conn() as conn:
        conn.executemany(
            """INSERT INTO contador_paginas
                   (impressora_id, dia, paginas, primeiro, impressao, copias, primeiro_impressao, primeiro_copias)
               VALUES (?,?,?,?,?,?,?,?)
               ON CONFLICT(impressora_id, dia) DO UPDATE SET
                   paginas=excluded.paginas,
                   primeiro=COALESCE(contador_paginas.primeiro, contador_paginas.paginas),
                   impressao=COALESCE(excluded.impressao, contador_paginas.impressao),
                   copias=COALESCE(excluded.copias, contador_paginas.copias),
                   primeiro_impressao=COALESCE(contador_paginas.primeiro_impressao, excluded.impressao),
                   primeiro_copias=COALESCE(contador_paginas.primeiro_copias, excluded.copias)""",
            [(i, d, p, p, im, co, im, co) for i, d, p, im, co in completas])
    return len(linhas)


def listar_contadores(ate=None):
    """Todas as leituras diárias (ordenadas), até o dia 'ate' inclusive."""
    sql, args = "SELECT impressora_id, dia, paginas FROM contador_paginas", []
    if ate:
        sql += " WHERE dia <= ?"
        args.append(ate)
    sql += " ORDER BY impressora_id, dia"
    with get_conn() as conn:
        return [tuple(r) for r in conn.execute(sql, args).fetchall()]


def listar_leituras(ate=None):
    """(impressora_id, dia, primeira_leitura_do_dia, ultima_leitura_do_dia), ordenado."""
    sql, args = "SELECT impressora_id, dia, COALESCE(primeiro, paginas), paginas FROM contador_paginas", []
    if ate:
        sql += " WHERE dia <= ?"
        args.append(ate)
    sql += " ORDER BY impressora_id, dia"
    with get_conn() as conn:
        return [tuple(r) for r in conn.execute(sql, args).fetchall()]


def listar_leituras_detalhe(ate=None):
    """(impressora_id, dia, primeira_impressao, ultima_impressao, primeira_copias, ultima_copias) — só dias com detalhe."""
    sql = ("SELECT impressora_id, dia, primeiro_impressao, impressao, primeiro_copias, copias FROM contador_paginas "
           "WHERE impressao IS NOT NULL AND copias IS NOT NULL")
    args = []
    if ate:
        sql += " AND dia <= ?"
        args.append(ate)
    sql += " ORDER BY impressora_id, dia"
    with get_conn() as conn:
        return [tuple(r) for r in conn.execute(sql, args).fetchall()]


def primeiro_dia_com_contador():
    with get_conn() as conn:
        r = conn.execute("SELECT MIN(dia) FROM contador_paginas").fetchone()
    return r[0] if r else None


def listar_precos():
    with get_conn() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT id, modelo, valor, desde FROM precos_pagina ORDER BY (modelo<>''), modelo COLLATE NOCASE, desde DESC")]


def criar_preco(modelo, valor, desde):
    """Define o preço de 'modelo' ('' = padrão) a partir de 'desde'. Repetir modelo+data corrige o valor."""
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO precos_pagina (modelo, valor, desde) VALUES (?,?,?)
               ON CONFLICT(modelo, desde) DO UPDATE SET valor=excluded.valor""",
            (modelo or "", float(valor), desde))
        return conn.execute("SELECT id FROM precos_pagina WHERE modelo=? AND desde=?", (modelo or "", desde)).fetchone()[0]


def excluir_preco(id_):
    with get_conn() as conn:
        return conn.execute("DELETE FROM precos_pagina WHERE id=?", (id_,)).rowcount


def buscar_preco(id_):
    with get_conn() as conn:
        r = conn.execute("SELECT id, modelo, valor, desde FROM precos_pagina WHERE id=?", (id_,)).fetchone()
    return dict(r) if r else None


def mover_precos_de_modelo(antigo, novo):
    with get_conn() as conn:
        conn.execute("UPDATE precos_pagina SET modelo=? WHERE modelo=?", (novo, antigo))


def apagar_precos_de_modelo(nome):
    with get_conn() as conn:
        conn.execute("DELETE FROM precos_pagina WHERE modelo=?", (nome,))


__all__.append("buscar_preco")

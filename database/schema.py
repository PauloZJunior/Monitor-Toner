"""database/schema.py — criação das tabelas e migrações silenciosas."""
from database import get_conn
from database.cadastros import criar_tabelas, normalizar_existentes
from database.custos import criar_tabelas_custos
from database.auditoria import criar_tabela_auditoria


def init_db():
    """Cria todas as tabelas e aplica migrações silenciosas."""
    with get_conn() as conn:
        conn.execute("PRAGMA journal_mode=WAL")  # WAL: melhor concorrência, evita locks no Docker
        # ── Impressoras ──────────────────────────────────
        conn.execute("""
            CREATE TABLE IF NOT EXISTS impressoras (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                nome       TEXT    NOT NULL,
                ip         TEXT    NOT NULL UNIQUE,
                modelo     TEXT    DEFAULT '',
                tipo       TEXT    DEFAULT 'toner',
                departamento TEXT  DEFAULT '',
                empresa    TEXT    DEFAULT '',
                serial     TEXT    DEFAULT '',
                mac        TEXT    DEFAULT '',
                community  TEXT    DEFAULT 'public',
                ativo      INTEGER DEFAULT 1,
                criado_em  TEXT    DEFAULT (datetime('now','localtime')),
                editado_em TEXT    DEFAULT (datetime('now','localtime'))
            )
        """)

        # ── Histórico de toner ────────────────────────────
        conn.execute("""
            CREATE TABLE IF NOT EXISTS historico (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                impressora_id   INTEGER NOT NULL,
                percentual      INTEGER,
                status          TEXT,
                tempo_resposta  REAL,
                registrado_em   TEXT DEFAULT (datetime('now','localtime')),
                FOREIGN KEY (impressora_id) REFERENCES impressoras(id) ON DELETE CASCADE
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_historico_imp_data
            ON historico(impressora_id, registrado_em DESC)
        """)

        # Índice só por data: a limpeza de registros antigos não varre mais a tabela toda
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_historico_data
            ON historico(registrado_em)
        """)

        # ── Configuração de notificações ──────────────────
        conn.execute("""
            CREATE TABLE IF NOT EXISTS config_notificacao (
                chave TEXT PRIMARY KEY,
                valor TEXT
            )
        """)

        # ── Controle de alertas enviados (evita spam) ─────
        conn.execute("""
            CREATE TABLE IF NOT EXISTS alertas_enviados (
                impressora_id INTEGER NOT NULL,
                nivel_alerta  TEXT    NOT NULL,
                enviado_em    TEXT    DEFAULT (datetime('now','localtime')),
                PRIMARY KEY (impressora_id, nivel_alerta)
            )
        """)
        # ── Usuários do painel ────────────────────────────
        conn.execute("""
            CREATE TABLE IF NOT EXISTS usuarios (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                usuario        TEXT    NOT NULL UNIQUE COLLATE NOCASE,
                nome           TEXT    DEFAULT '',
                senha_hash     TEXT    NOT NULL,
                papel          TEXT    NOT NULL DEFAULT 'visualizador'
                               CHECK (papel IN ('visualizador','editor','admin')),
                ativo          INTEGER NOT NULL DEFAULT 1,
                versao_sessao  INTEGER NOT NULL DEFAULT 1,
                criado_em      TEXT    DEFAULT (datetime('now','localtime')),
                ultimo_login   TEXT
            )
        """)
        criar_tabelas(conn)            # listas de empresas, departamentos e modelos
        criar_tabelas_custos(conn)     # contador de páginas por dia e preço por página
        criar_tabela_auditoria(conn)   # quem fez o quê
        conn.commit()

        # Migrações silenciosas para bancos já existentes
        migrations = [
            "ALTER TABLE impressoras ADD COLUMN tipo       TEXT DEFAULT 'toner'",
            "ALTER TABLE impressoras ADD COLUMN serial     TEXT DEFAULT ''",
            "ALTER TABLE impressoras ADD COLUMN mac        TEXT DEFAULT ''",
            "ALTER TABLE impressoras ADD COLUMN empresa    TEXT DEFAULT ''",
        ]
        for sql in migrations:
            try:
                conn.execute(sql)
                conn.commit()
            except Exception:
                pass  # coluna já existe — ignora

        # "Setor" virou "Departamento": coluna nova; os setores antigos são descartados (decisão do dono do
        # painel: serão recadastrados pelas listas). Roda uma vez, quando a coluna ainda não existe.
        colunas = {r["name"] for r in conn.execute("PRAGMA table_info(impressoras)")}
        if "departamento" not in colunas:
            conn.execute("ALTER TABLE impressoras ADD COLUMN departamento TEXT DEFAULT ''")
        if "setor" in colunas:
            try:
                conn.execute("ALTER TABLE impressoras DROP COLUMN setor")      # SQLite 3.35+
            except Exception:
                conn.execute("UPDATE impressoras SET departamento=''")          # coluna antiga fica sem uso
        conn.commit()

        # Empresas e modelos que já estão nas impressoras entram nas listas, sem duplicar grafias
        normalizar_existentes(conn)
        conn.commit()

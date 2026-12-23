"""
database.py — Gerenciamento do banco de dados SQLite
Tabelas: impressoras, historico, config_notificacao, alertas_enviados
"""
import sqlite3, os
from config import DB_PATH


class _Conn(sqlite3.Connection):
    """
    Conexão que FECHA ao sair do `with`.
    No sqlite3 padrão, `with conn:` só faz commit/rollback e deixa a conexão
    aberta até o coletor de lixo agir — com várias threads isso acumula
    conexões e descritores de arquivo. Com esta subclasse, todo
    `with get_conn() as conn:` do projeto passa a fechar corretamente.
    """
    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self.close()


def get_conn():
    try:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    except OSError:
        pass  # pasta já existe ou permissão negada — sqlite tentará criar o arquivo diretamente
    conn = sqlite3.connect(DB_PATH, timeout=10, check_same_thread=False, factory=_Conn)
    conn.row_factory = sqlite3.Row
    # journal_mode=WAL é persistente no arquivo (definido uma vez em init_db);
    # aqui só o que vale por conexão.
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")   # faz o ON DELETE CASCADE do histórico funcionar
    return conn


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
                setor      TEXT    DEFAULT '',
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


# ── IMPRESSORAS ───────────────────────────────────────
def listar_impressoras(apenas_ativas=True):
    with get_conn() as conn:
        q = "SELECT * FROM impressoras"
        if apenas_ativas:
            q += " WHERE ativo = 1"
        q += " ORDER BY empresa, setor, nome"
        return [dict(r) for r in conn.execute(q).fetchall()]


def buscar_por_id(id_):
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM impressoras WHERE id=?", (id_,)).fetchone()
        return dict(r) if r else None


def buscar_por_ip(ip):
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM impressoras WHERE ip=?", (ip,)).fetchone()
        return dict(r) if r else None


def criar_impressora(dados):
    with get_conn() as conn:
        cur = conn.execute("""
            INSERT INTO impressoras (nome,ip,modelo,tipo,setor,empresa,serial,mac,community)
            VALUES (:nome,:ip,:modelo,:tipo,:setor,:empresa,:serial,:mac,:community)
        """, {
            "nome":      dados.get("nome","").strip(),
            "ip":        dados.get("ip","").strip(),
            "modelo":    dados.get("modelo","").strip(),
            "tipo":      dados.get("tipo","toner").strip() or "toner",
            "setor":     dados.get("setor","").strip(),
            "empresa":   dados.get("empresa","").strip(),
            "serial":    dados.get("serial","").strip(),
            "mac":       dados.get("mac","").strip(),
            "community": dados.get("community","public").strip(),
        })
        conn.commit()
        return cur.lastrowid


def atualizar_impressora(id_, dados):
    with get_conn() as conn:
        conn.execute("""
            UPDATE impressoras SET
                nome=:nome, ip=:ip, modelo=:modelo, tipo=:tipo,
                setor=:setor, empresa=:empresa, serial=:serial,
                mac=:mac, community=:community, ativo=:ativo,
                editado_em=datetime('now','localtime')
            WHERE id=:id
        """, {
            "id":        id_,
            "nome":      dados.get("nome","").strip(),
            "ip":        dados.get("ip","").strip(),
            "modelo":    dados.get("modelo","").strip(),
            "tipo":      dados.get("tipo","toner").strip() or "toner",
            "setor":     dados.get("setor","").strip(),
            "empresa":   dados.get("empresa","").strip(),
            "serial":    dados.get("serial","").strip(),
            "mac":       dados.get("mac","").strip(),
            "community": dados.get("community","public").strip(),
            "ativo":     int(dados.get("ativo",1)),
        })
        conn.commit()


def excluir_impressora(id_):
    with get_conn() as conn:
        conn.execute("DELETE FROM impressoras WHERE id=?", (id_,))
        conn.commit()


def salvar_dados_descobertos(lote):
    """
    lote = [(impressora_id, {"modelo":..., "serial":..., "mac":...}), ...]
    Grava o que a varredura descobriu via SNMP, mas SÓ nos campos que estão vazios:
    nunca sobrescreve o que a pessoa digitou no cadastro.
    """
    campos = ("modelo", "serial", "mac")
    with get_conn() as conn:
        for imp_id, dados in lote:
            for campo in campos:
                valor = (dados or {}).get(campo)
                if valor:
                    conn.execute(
                        f"UPDATE impressoras SET {campo}=? "
                        f"WHERE id=? AND (COALESCE({campo},'')='')", (valor, imp_id))
        conn.commit()


def importar_json(caminho_json):
    """
    Importa um impressoras.json antigo (só usado com o banco vazio).
    Devolve quantas entraram. Arquivo ausente → 0. JSON inválido → ValueError com a posição
    do erro. Linhas em branco, de exemplo ("EXAMPLE") ou sem nome/IP são ignoradas.
    """
    import json
    if not os.path.exists(caminho_json):
        return 0
    try:
        with open(caminho_json, "r", encoding="utf-8") as f:
            impressoras = json.load(f)
    except json.JSONDecodeError as e:
        raise ValueError(f"{os.path.basename(caminho_json)} não é um JSON válido: {e}") from e
    if not isinstance(impressoras, list):
        raise ValueError(f"{os.path.basename(caminho_json)} deveria ser uma lista de impressoras")
    n = 0
    for imp in impressoras:
        if not isinstance(imp, dict):
            continue
        imp = {k: ("" if v is None else str(v)) for k, v in imp.items()}
        if "serie" in imp and not imp.get("serial"):          # nome do campo no formato antigo
            imp["serial"] = imp["serie"]
        if not imp.get("nome", "").strip() or not imp.get("ip", "").strip():
            continue
        if any(v.strip().upper() == "EXAMPLE" for v in imp.values()):
            continue
        try:
            criar_impressora(imp)
            n += 1
        except Exception:
            pass
    return n


# ── USUÁRIOS ──────────────────────────────────────────
PAPEIS = ("visualizador", "editor", "admin")
_COLUNAS_PUBLICAS = "id, usuario, nome, papel, ativo, criado_em, ultimo_login"


class UsuarioErro(ValueError):
    """Regra de negócio violada (usuário repetido, último admin, etc.). A mensagem é para o usuário."""


def contar_usuarios():
    with get_conn() as conn:
        return conn.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0]


def listar_usuarios():
    with get_conn() as conn:
        rows = conn.execute(f"SELECT {_COLUNAS_PUBLICAS} FROM usuarios ORDER BY usuario").fetchall()
        return [dict(r) for r in rows]


def buscar_usuario(usuario):
    """Com o hash da senha — só para o login. Nunca devolva isto numa resposta da API."""
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM usuarios WHERE usuario=?", ((usuario or "").strip(),)).fetchone()
        return dict(r) if r else None


def buscar_usuario_por_id(id_, com_hash=False):
    with get_conn() as conn:
        cols = "*" if com_hash else f"{_COLUNAS_PUBLICAS}, versao_sessao"
        r = conn.execute(f"SELECT {cols} FROM usuarios WHERE id=?", (id_,)).fetchone()
        return dict(r) if r else None


def criar_usuario(usuario, senha_hash, papel="visualizador", nome=""):
    if papel not in PAPEIS:
        raise UsuarioErro("Papel inválido")
    try:
        with get_conn() as conn:
            cur = conn.execute(
                "INSERT INTO usuarios (usuario, nome, senha_hash, papel) VALUES (?,?,?,?)",
                (usuario.strip(), (nome or "").strip(), senha_hash, papel))
            conn.commit()
            return cur.lastrowid
    except sqlite3.IntegrityError:
        raise UsuarioErro("Já existe um usuário com esse nome") from None


def _admins_ativos_alem_de(conn, id_):
    return conn.execute("SELECT COUNT(*) FROM usuarios WHERE papel='admin' AND ativo=1 AND id<>?",
                        (id_,)).fetchone()[0]


def atualizar_usuario(id_, nome=None, papel=None, ativo=None):
    """Muda nome, papel e/ou bloqueio. Nunca deixa o sistema sem administrador ativo."""
    if papel is not None and papel not in PAPEIS:
        raise UsuarioErro("Papel inválido")
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")           # a checagem do último admin e a troca ficam juntas
        atual = conn.execute("SELECT papel, ativo FROM usuarios WHERE id=?", (id_,)).fetchone()
        if not atual:
            conn.rollback()
            return False
        novo_papel = atual["papel"] if papel is None else papel
        novo_ativo = atual["ativo"] if ativo is None else int(bool(ativo))
        era_admin_ativo = atual["papel"] == "admin" and atual["ativo"]
        segue_admin_ativo = novo_papel == "admin" and novo_ativo
        if era_admin_ativo and not segue_admin_ativo and _admins_ativos_alem_de(conn, id_) == 0:
            conn.rollback()
            raise UsuarioErro("Precisa existir pelo menos um administrador ativo")
        if nome is not None:
            conn.execute("UPDATE usuarios SET nome=? WHERE id=?", (nome.strip(), id_))
        conn.execute("UPDATE usuarios SET papel=?, ativo=? WHERE id=?", (novo_papel, novo_ativo, id_))
        conn.commit()
        return True


def definir_senha_usuario(id_, senha_hash):
    """Troca a senha e derruba as sessões que já estavam abertas com a senha antiga."""
    with get_conn() as conn:
        cur = conn.execute("UPDATE usuarios SET senha_hash=?, versao_sessao=versao_sessao+1 WHERE id=?",
                           (senha_hash, id_))
        conn.commit()
        if not cur.rowcount:
            return None
        return conn.execute("SELECT versao_sessao FROM usuarios WHERE id=?", (id_,)).fetchone()[0]


def excluir_usuario(id_):
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        atual = conn.execute("SELECT papel, ativo FROM usuarios WHERE id=?", (id_,)).fetchone()
        if not atual:
            conn.rollback()
            return False
        if atual["papel"] == "admin" and atual["ativo"] and _admins_ativos_alem_de(conn, id_) == 0:
            conn.rollback()
            raise UsuarioErro("Precisa existir pelo menos um administrador ativo")
        conn.execute("DELETE FROM usuarios WHERE id=?", (id_,))
        conn.commit()
        return True


def registrar_login(id_):
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET ultimo_login=datetime('now','localtime') WHERE id=?", (id_,))
        conn.commit()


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

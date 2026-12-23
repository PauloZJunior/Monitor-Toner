"""database/usuarios.py — usuários do painel (login, papéis, bloqueio)."""
import sqlite3
from database import get_conn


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

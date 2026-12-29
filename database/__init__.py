"""
database — Banco de dados SQLite (pacote)

  __init__.py     conexão (get_conn) e caminho do banco (DB_PATH)
  schema.py       criação das tabelas e migrações (init_db)
  impressoras.py  cadastro de impressoras e importação do JSON antigo
  usuarios.py     usuários, papéis e bloqueio
  historico.py    histórico de leituras, sparklines e limpeza
  notificacao.py  configuração de alertas e alertas já enviados

Todas as funções continuam disponíveis como `database.nome(...)` / `from database import nome`.
Tabelas: impressoras, historico, config_notificacao, alertas_enviados, usuarios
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


# As funções ficam nos módulos abaixo, mas continuam acessíveis pelo pacote.
# (Importado DEPOIS de get_conn existir: os módulos fazem `from database import get_conn`.)
from .schema import init_db                  # noqa: E402,F401
from .cadastros import *                     # noqa: E402,F401,F403
from .impressoras import *                   # noqa: E402,F401,F403
from .usuarios import *                      # noqa: E402,F401,F403
from .custos import *                        # noqa: E402,F401,F403
from .auditoria import *                     # noqa: E402,F401,F403
from .historico import *                     # noqa: E402,F401,F403
from .notificacao import *                   # noqa: E402,F401,F403

"""Apoio dos testes: cria um usuário no banco de teste e abre a sessão dele sem passar pelo bcrypt."""
from datetime import datetime, timedelta

import database


def entrar_como(cli, papel="admin", usuario=None):
    """Devolve o id do usuário. O banco precisa já estar inicializado (database.DB_PATH apontando para o de teste)."""
    usuario = usuario or f"teste_{papel}"
    u = database.buscar_usuario(usuario)
    uid = u["id"] if u else database.criar_usuario(usuario, "hash-que-nao-importa", papel, usuario.title())
    versao = database.buscar_usuario_por_id(uid)["versao_sessao"]
    with cli.session_transaction() as s:
        s["uid"] = uid
        s["sv"] = versao
        s["expira_em"] = (datetime.now() + timedelta(minutes=30)).isoformat()
    return uid

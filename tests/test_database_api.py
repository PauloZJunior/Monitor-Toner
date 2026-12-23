"""`database` virou um pacote (schema, impressoras, usuarios, historico, notificacao). Quem faz
`import database` continua enxergando as mesmas funções: este teste trava essa interface pública."""
import database

PUBLICAS = [
    "get_conn", "init_db",
    "listar_impressoras", "criar_impressora", "salvar_historico", "importar_json",
    "PAPEIS", "UsuarioErro",
    "get_config_notificacao", "salvar_config_notificacao",
]


def test_interface_publica_do_pacote_database():
    faltando = [n for n in PUBLICAS if not hasattr(database, n)]
    assert not faltando, f"sumiu de database: {faltando}"


def test_submodulos_existem_e_reexportam_o_mesmo_objeto():
    from database import impressoras, usuarios
    assert database.criar_impressora is impressoras.criar_impressora
    assert database.PAPEIS is usuarios.PAPEIS

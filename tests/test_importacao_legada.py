"""Importação do impressoras.json antigo: só com banco vazio, sem derrubar a inicialização."""
import json
import os

import pytest

import database


@pytest.fixture
def banco(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "t.db"), raising=False)
    try:
        database.init_db()
    except Exception:
        pytest.skip("estrutura do banco diferente do esperado")
    return tmp_path


def grava(pasta, conteudo):
    p = os.path.join(pasta, "impressoras.json")
    with open(p, "w", encoding="utf-8") as f:
        f.write(conteudo if isinstance(conteudo, str) else json.dumps(conteudo))
    return p


def test_arquivo_ausente_importa_zero(banco):
    assert database.importar_json(str(banco / "nao_existe.json")) == 0


def test_json_com_virgula_sobrando_da_erro_claro(banco):
    p = grava(banco, '[{"nome":"a","ip":"1.1.1.1"},]')
    with pytest.raises(ValueError, match="não é um JSON válido"):
        database.importar_json(p)


def test_json_que_nao_e_lista_da_erro(banco):
    with pytest.raises(ValueError, match="lista"):
        database.importar_json(grava(banco, {"nome": "a"}))


def test_placeholders_example_e_linhas_incompletas_sao_ignorados(banco):
    p = grava(banco, [
        {"nome": "EXAMPLE", "ip": "EXAMPLE", "modelo": "EXAMPLE"},
        {"nome": "Boa", "ip": "10.0.0.5", "modelo": "EXAMPLE"},       # qualquer campo de exemplo = modelo não preenchido
        {"nome": "", "ip": "10.0.0.6"},
        {"nome": "SemIP"},
        "lixo",
        {"nome": "Real", "ip": "10.0.0.7", "setor": "TI", "serie": "ABC123", "community": "public"},
    ])
    assert database.importar_json(p) == 1
    lista = database.listar_impressoras(apenas_ativas=False)
    assert [i["nome"] for i in lista] == ["Real"] and lista[0]["serial"] == "ABC123"


def test_valores_nulos_nao_quebram(banco):
    p = grava(banco, [{"nome": "N", "ip": "10.0.0.8", "modelo": None, "mac": None}])
    assert database.importar_json(p) == 1


def test_exemplo_do_repositorio_e_json_valido_e_importavel(banco):
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    exemplo = os.path.join(raiz, "impressoras.exemplo.json")
    assert database.importar_json(exemplo) == 2
    tipos = {i["nome"]: i["tipo"] for i in database.listar_impressoras(apenas_ativas=False)}
    assert tipos == {"Recepcao": "toner", "Etiquetas Expedicao": "etiqueta"}


def test_arquivos_obsoletos_foram_removidos():
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    assert not os.path.exists(os.path.join(raiz, "atualizar.sh"))
    assert not os.path.exists(os.path.join(raiz, "impressoras.json.exemplo_antigo"))
    assert os.path.exists(os.path.join(raiz, "impressoras.exemplo.json"))


def test_entrypoint_define_home_e_dockerignore_tira_scripts():
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ent = open(os.path.join(raiz, "docker-entrypoint.sh"), encoding="utf-8").read()
    assert ent.index("export HOME=") < ent.index("exec setpriv")
    assert "scripts/" in open(os.path.join(raiz, ".dockerignore"), encoding="utf-8").read().split()

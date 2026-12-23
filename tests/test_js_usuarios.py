"""Front-end de login/usuários rodando em Node (sem navegador): permissões na tela e HTML escapado."""
import re

import pytest

from tests.jsmod import precisa_node, rodar as _rodar

pytestmark = precisa_node

MARCADOS = ("(run, c)=>{ const m=[c.novo('be'),c.novo('ba')]; m[0].dataset.requer='editor'; "
            "m[1].dataset.requer='admin'; c.qsa['[data-requer]']=m; c.m=m; return (%s)(run, c, m) }")


def rodar(corpo, dados=None):
    return _rodar(MARCADOS % corpo, dados)


def user(papel, **extra):
    return dict(autenticado=True, usuario="u", nome="Ana", papel=papel,
                permissoes={"gerenciar_usuarios": papel == "admin"}, **extra)


@pytest.mark.parametrize("papel,editor_oculto,admin_oculto", [
    ("visualizador", True, True), ("editor", False, True), ("admin", False, False)])
def test_botoes_aparecem_conforme_o_papel(papel, editor_oculto, admin_oculto):
    r = rodar("(run, c, m)=>{ const e=c.els; definirUsuario(DADOS); return [m[0].classList.contains('sem-permissao'),"
              "m[1].classList.contains('sem-permissao'), e.authBadge.classList.contains('visible'), e.authNome.textContent] }",
              user(papel))
    assert r[:3] == [editor_oculto, admin_oculto, True]
    assert r[3].startswith("Ana · ")


def test_sem_usuario_esconde_tudo_e_apaga_o_selo():
    r = rodar("(run, c, m)=>{ definirUsuario(DADOS); definirUsuario(null); const e=c.els; return [m[0].classList.contains('sem-permissao'),"
              "m[1].classList.contains('sem-permissao'), e.authBadge.classList.contains('visible'), run('estado._isAutenticado')] }",
              user("admin"))
    assert r == [True, True, False, False]


def test_resposta_de_status_nao_autenticado_vira_sem_usuario():
    assert rodar("(run)=>{ definirUsuario({autenticado:false}); return [run('estado._usuario'), run('estado._isAutenticado')] }") == [None, False]


def test_lista_de_usuarios_escapa_html_e_protege_a_propria_linha():
    hostil = '<img src=x onerror=alert(1)>"\''
    dados = {"voce": 1, "papeis": {"admin": hostil},
             "usuarios": [
                 {"id": 1, "usuario": "eu", "nome": hostil, "papel": "admin", "ativo": 1, "ultimo_login": None},
                 {"id": 2, "usuario": "outro", "nome": "Outro", "papel": "editor", "ativo": 0, "ultimo_login": "2026-01-01 10:00:00"},
             ]}
    html = rodar("(run, c)=>{ const e=c.els; renderizarUsuarios(DADOS); return e.usuariosLista.innerHTML + '||' + e.usuariosPapeis.innerHTML }", dados)
    assert "<img" not in html
    for tag in re.findall(r"<[^>]*>", html):                      # só as tags de verdade
        assert not re.search(r"\son[a-z]+\s*=", tag), tag
    linhas = html.split("||")[0].split('<div class="printer-row')[1:]
    assert len(linhas) == 2
    eu, outro = linhas
    assert "disabled" in eu and "usuario-senha" not in eu and "usuario-excluir" not in eu and "(você)" in eu
    assert "usuario-excluir" in outro and "usuario-senha" in outro and 'data-ativo="0"' in outro
    assert "Desbloquear" in outro and "bloqueado" in outro and "2026-01-01" in outro
    assert 'value="editor" selected' in outro


def test_papeis_tem_rotulos_para_todos():
    assert rodar("()=>Object.keys(PAPEL_ROTULO)") == ["visualizador", "editor", "admin"]

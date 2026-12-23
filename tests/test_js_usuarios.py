"""Front-end de login/usuários rodando em Node (sem navegador): permissões na tela e HTML escapado."""
import json
import os
import re
import shutil
import subprocess
import textwrap

import pytest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = os.path.join(RAIZ, "static", "js")
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js não instalado")


def rodar(corpo, dados=None):
    codigo = textwrap.dedent("""
        const vm = require('vm'), fs = require('fs'), path = require('path');
        const elementos = {};
        const el = (id, extra) => elementos[id] = Object.assign({
          id, dataset:{}, innerHTML:'', textContent:'', value:'',
          _cls:new Set(),
          classList:{ add(c){ this._s.add(c) }, remove(c){ this._s.delete(c) },
                      toggle(c, f){ (f===undefined ? !this._s.has(c) : f) ? this._s.add(c) : this._s.delete(c) },
                      contains(c){ return this._s.has(c) }, _s:null },
        }, extra||{});
        const novo = (id, extra) => { const e = el(id, extra); e.classList._s = new Set(); return e; };
        novo('authBadge'); novo('authNome'); novo('usuariosPapeis'); novo('usuariosLista');
        const marcados = [novo('b-editor', {dataset:{requer:'editor'}}), novo('b-admin', {dataset:{requer:'admin'}})];
        const ctx = vm.createContext({
          DADOS: %(dados)s, console, setTimeout, clearTimeout, fetch: () => Promise.reject(new Error('sem rede')),
          document: { getElementById: id => elementos[id] || (elementos[id] = novo(id)),
                      querySelectorAll: s => s === '[data-requer]' ? marcados : [],
                      addEventListener(){} },
        });
        for (const f of ['state.js','auth.js','usuarios.js'])
          vm.runInContext(fs.readFileSync(path.join(%(js)r, f), 'utf8'), ctx, {filename: f});
        const run = c => vm.runInContext(c, ctx);
        const out = vm.runInContext('(' + %(corpo)s + ')', ctx)(run, elementos, marcados);
        console.log(JSON.stringify(out));
    """ % {"js": JS, "corpo": json.dumps(corpo), "dados": json.dumps(dados)})
    r = subprocess.run(["node", "-e", codigo], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


def user(papel, **extra):
    return dict(autenticado=True, usuario="u", nome="Ana", papel=papel,
                permissoes={"gerenciar_usuarios": papel == "admin"}, **extra)


@pytest.mark.parametrize("papel,editor_oculto,admin_oculto", [
    ("visualizador", True, True), ("editor", False, True), ("admin", False, False)])
def test_botoes_aparecem_conforme_o_papel(papel, editor_oculto, admin_oculto):
    r = rodar("(run, e, m)=>{ definirUsuario(DADOS); return [m[0].classList.contains('sem-permissao'),"
              "m[1].classList.contains('sem-permissao'), e.authBadge.classList.contains('visible'), e.authNome.textContent] }",
              user(papel))
    assert r[:3] == [editor_oculto, admin_oculto, True]
    assert r[3].startswith("Ana · ")


def test_sem_usuario_esconde_tudo_e_apaga_o_selo():
    r = rodar("(run, e, m)=>{ definirUsuario(DADOS); definirUsuario(null); return [m[0].classList.contains('sem-permissao'),"
              "m[1].classList.contains('sem-permissao'), e.authBadge.classList.contains('visible'), run('_isAutenticado')] }",
              user("admin"))
    assert r == [True, True, False, False]


def test_resposta_de_status_nao_autenticado_vira_sem_usuario():
    assert rodar("(run)=>{ definirUsuario({autenticado:false}); return [run('_usuario'), run('_isAutenticado')] }") == [None, False]


def test_lista_de_usuarios_escapa_html_e_protege_a_propria_linha():
    hostil = '<img src=x onerror=alert(1)>"\''
    dados = {"voce": 1, "papeis": {"admin": hostil},
             "usuarios": [
                 {"id": 1, "usuario": "eu", "nome": hostil, "papel": "admin", "ativo": 1, "ultimo_login": None},
                 {"id": 2, "usuario": "outro", "nome": "Outro", "papel": "editor", "ativo": 0, "ultimo_login": "2026-01-01 10:00:00"},
             ]}
    html = rodar("(run, e)=>{ renderizarUsuarios(DADOS); return e.usuariosLista.innerHTML + '||' + e.usuariosPapeis.innerHTML }", dados)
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

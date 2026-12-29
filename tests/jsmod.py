"""Roda os módulos ES de static/js no Node, sem navegador, com um DOM de mentira.

`rodar(corpo, dados=None)` carrega os módulos de verdade (os imports funcionam como no navegador),
junta tudo que eles exportam num só escopo e chama `corpo` — uma função JS `(run, c) => ...`:

  run(codigo)  executa um trecho no escopo dos módulos (ex.: run('estado.modoTV'));
  c.els        elementos criados por document.getElementById (por id);
  c.qsa        {seletor: [elementos]} devolvidos por document.querySelectorAll;
  c.store      o localStorage;  c.head  o <link rel=icon>;
  c.chamadas   cada fetch() feito, como ['fetch', url];
  c.novo(id)   cria um elemento de mentira (para devolver em c.qsa);
  c.clicar(dataset)  dispara o ouvinte de clique do document como se um botão [data-acao] fosse clicado.

Nada de rede: fetch só registra a chamada e nunca responde.
"""
import json
import os
import shutil
import subprocess
import tempfile
import textwrap

import pytest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JS = os.path.join(RAIZ, "static", "js")
precisa_node = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js não instalado")

_MODELO = textwrap.dedent("""
    import { pathToFileURL } from 'node:url';
    import path from 'node:path';
    const store = {}, els = {}, qsa = {}, chamadas = [], ouvintes = {};
    const head = { href: '' };
    const novo = id => {
      const s = new Set(), attrs = {};
      return { id, dataset: {}, value: '', innerHTML: '', textContent: '', style: {}, attrs,
        classList: { add: c => s.add(c), remove: c => s.delete(c), contains: c => s.has(c),
                     toggle: (c, f) => ((f === undefined ? !s.has(c) : f) ? s.add(c) : s.delete(c)) },
        setAttribute: (k, v) => { attrs[k] = v }, getAttribute: k => attrs[k], removeAttribute: k => { delete attrs[k] },
        querySelectorAll: () => [], addEventListener() {}, focus() {}, closest: () => null };
    };
    const el = id => els[id] || (els[id] = novo(id));
    const definir = (k, v) => Object.defineProperty(globalThis, k, { value: v, configurable: true, writable: true });
    definir('document', { title: 'Monitor de Toner', hidden: false, fullscreenElement: null, body: el('body'),
      documentElement: novo('html'), getElementById: el, querySelector: () => head,
      querySelectorAll: s => qsa[s] || [], addEventListener: (t, f) => { ouvintes[t] = f } });
    definir('localStorage', { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v) } });
    definir('location', { search: '' });
    definir('fetch', url => { chamadas.push(['fetch', String(url)]); return new Promise(() => {}) });
    definir('DADOS', %(dados)s);

    const ns = {};
    for (const f of %(arquivos)s) Object.assign(ns, await import(pathToFileURL(path.join(%(js)r, f)).href));
    const run = codigo => new Function('ns', 'codigo', 'with (ns) { return eval(codigo) }')(ns, codigo);
    const clicar = dataset => ouvintes.click({ target: { closest: s => (s === '[data-acao]' ? { dataset } : null) } });
    const c = { els, qsa, store, head, chamadas, ouvintes, clicar, novo };
    const fn = new Function('ns', 'with (ns) { return (' + %(corpo)s + ') }')(ns);
    console.log(JSON.stringify(await fn(run, c)));
""")

ARQUIVOS = ["state.js", "cadastros.js", "custos.js", "auditoria.js", "theme.js", "sparkline.js", "filters.js", "render.js", "api.js", "auth.js", "wake.js",
            "descarte.js", "crud.js", "historico.js", "notificacao.js", "usuarios.js", "painel.js", "events.js"]


def rodar(corpo, dados=None):
    codigo = _MODELO % {"dados": json.dumps(dados), "arquivos": json.dumps(ARQUIVOS), "js": JS,
                        "corpo": json.dumps(corpo)}
    with tempfile.TemporaryDirectory() as tmp:
        arq = os.path.join(tmp, "teste.mjs")
        with open(arq, "w", encoding="utf-8") as f:
            f.write(codigo)
        r = subprocess.run(["node", arq], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])

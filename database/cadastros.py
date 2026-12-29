"""database/cadastros.py — listas de Empresas, Departamentos e Modelos.

Cada impressora guarda o NOME escolhido numa dessas listas. A lista impede variações do mesmo
nome ("OPERACIONAL", "Operacional", "operacional"): a comparação ignora maiúsculas, acentos e
espaços repetidos, e a impressora sempre recebe a grafia que está na lista.
"""
import unicodedata

from database import get_conn

# tipo na URL -> (tabela, coluna em `impressoras`, rótulo para mensagens)
TIPOS = {
    "empresas":      ("empresas",      "empresa",      "Empresa"),
    "departamentos": ("departamentos", "departamento", "Departamento"),
    "modelos":       ("modelos",       "modelo",       "Modelo"),
}
TAMANHO_MAX = 80


class CadastroErro(ValueError):
    """Pedido inválido (nome vazio, grande demais, item inexistente)."""


class ItemDuplicado(CadastroErro):
    """Já existe um item com esse nome (mesmo que escrito diferente)."""


class ItemEmUso(CadastroErro):
    def __init__(self, n):
        super().__init__(f"{n} impressora(s) usam este item")
        self.n = n


def limpar_nome(nome):
    """Tira espaços das pontas e repetidos no meio. Levanta CadastroErro se vazio ou grande demais."""
    nome = " ".join(str(nome or "").split())
    if not nome:
        raise CadastroErro("Informe o nome")
    if len(nome) > TAMANHO_MAX:
        raise CadastroErro(f"Nome grande demais (máximo {TAMANHO_MAX} caracteres)")
    return nome


def chave(nome):
    """Forma de comparação: sem acentos, sem maiúsculas, sem espaços repetidos."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFKD", str(nome or ""))
                         if not unicodedata.combining(c))
    return " ".join(sem_acento.casefold().split())


def _tipo(tipo):
    if tipo not in TIPOS:
        raise CadastroErro("Tipo de cadastro desconhecido")
    return TIPOS[tipo]


def criar_tabelas(conn):
    for tabela, _, _ in TIPOS.values():
        conn.execute(f"""
            CREATE TABLE IF NOT EXISTS {tabela} (
                id    INTEGER PRIMARY KEY AUTOINCREMENT,
                nome  TEXT NOT NULL,
                chave TEXT NOT NULL UNIQUE
            )
        """)


def canonico(conn, tipo, nome, criar=True):
    """Devolve o nome como está na lista ('' se vazio). Se não existir, cadastra (ou devolve None)."""
    tabela, _, _ = _tipo(tipo)
    nome = " ".join(str(nome or "").split())
    if not nome:
        return ""
    nome = limpar_nome(nome)
    r = conn.execute(f"SELECT nome FROM {tabela} WHERE chave=?", (chave(nome),)).fetchone()
    if r:
        return r["nome"]
    if not criar:
        return None
    conn.execute(f"INSERT INTO {tabela} (nome, chave) VALUES (?, ?)", (nome, chave(nome)))
    return nome


def item_existe(tipo, nome):
    with get_conn() as conn:
        return canonico(conn, tipo, nome, criar=False) is not None


def nome_canonico(tipo, nome):
    """O nome como está na lista (None se não estiver cadastrado)."""
    with get_conn() as conn:
        return canonico(conn, tipo, nome, criar=False)


def normalizar_existentes(conn):
    """Junta as grafias que já estão nas impressoras (Operacional/OPERACIONAL) num item só.
    Vale a grafia que já está na lista; senão, a mais usada. Pode rodar quantas vezes quiser."""
    for tipo, (tabela, coluna, _) in TIPOS.items():
        usos = conn.execute(
            f"SELECT {coluna} AS v, COUNT(*) AS n FROM impressoras WHERE COALESCE({coluna},'')<>'' "
            f"GROUP BY {coluna}").fetchall()
        grupos = {}
        for r in usos:
            nome = " ".join(r["v"].split())
            if nome:
                grupos.setdefault(chave(nome), []).append((r["n"], nome, r["v"]))
        for k, grafias in grupos.items():
            existente = conn.execute(f"SELECT nome FROM {tabela} WHERE chave=?", (k,)).fetchone()
            if existente:
                final = existente["nome"]
            else:
                final = sorted(grafias, key=lambda g: (-g[0], g[1]))[0][1]
                try:
                    final = limpar_nome(final)
                except CadastroErro:
                    continue
                conn.execute(f"INSERT INTO {tabela} (nome, chave) VALUES (?, ?)", (final, k))
            for _, _, original in grafias:
                if original != final:
                    conn.execute(f"UPDATE impressoras SET {coluna}=? WHERE {coluna}=?", (final, original))


def listar_itens(tipo):
    tabela, coluna, _ = _tipo(tipo)
    with get_conn() as conn:
        rows = conn.execute(
            f"SELECT c.id, c.nome, (SELECT COUNT(*) FROM impressoras i WHERE i.{coluna}=c.nome) AS em_uso "
            f"FROM {tabela} c ORDER BY c.chave").fetchall()
        return [dict(r) for r in rows]


def criar_item(tipo, nome):
    tabela, _, rotulo = _tipo(tipo)
    nome = limpar_nome(nome)
    with get_conn() as conn:
        igual = conn.execute(f"SELECT nome FROM {tabela} WHERE chave=?", (chave(nome),)).fetchone()
        if igual:
            raise ItemDuplicado(f"Já existe na lista: “{igual['nome']}”")
        cur = conn.execute(f"INSERT INTO {tabela} (nome, chave) VALUES (?, ?)", (nome, chave(nome)))
        conn.commit()
        return {"id": cur.lastrowid, "nome": nome, "em_uso": 0}


def renomear_item(tipo, id_, nome):
    """Troca o nome na lista e em todas as impressoras que usam o nome antigo."""
    tabela, coluna, rotulo = _tipo(tipo)
    nome = limpar_nome(nome)
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        atual = conn.execute(f"SELECT nome FROM {tabela} WHERE id=?", (id_,)).fetchone()
        if not atual:
            raise CadastroErro(f"{rotulo} não encontrado")
        outro = conn.execute(f"SELECT nome FROM {tabela} WHERE chave=? AND id<>?", (chave(nome), id_)).fetchone()
        if outro:
            raise ItemDuplicado(f"Já existe na lista: “{outro['nome']}”")
        conn.execute(f"UPDATE {tabela} SET nome=?, chave=? WHERE id=?", (nome, chave(nome), id_))
        conn.execute(f"UPDATE impressoras SET {coluna}=? WHERE {coluna}=?", (nome, atual["nome"]))
        if tabela == "modelos":                      # o preço por página acompanha o modelo
            conn.execute("UPDATE precos_pagina SET modelo=? WHERE modelo=?", (nome, atual["nome"]))
        conn.commit()
        return {"id": id_, "nome": nome}


def excluir_item(tipo, id_, forcar=False):
    """Apaga da lista. Se há impressoras usando, só com forcar=True (elas ficam sem o valor)."""
    tabela, coluna, rotulo = _tipo(tipo)
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        atual = conn.execute(f"SELECT nome FROM {tabela} WHERE id=?", (id_,)).fetchone()
        if not atual:
            raise CadastroErro(f"{rotulo} não encontrado")
        n = conn.execute(f"SELECT COUNT(*) FROM impressoras WHERE {coluna}=?", (atual["nome"],)).fetchone()[0]
        if n and not forcar:
            raise ItemEmUso(n)
        conn.execute(f"UPDATE impressoras SET {coluna}='' WHERE {coluna}=?", (atual["nome"],))
        conn.execute(f"DELETE FROM {tabela} WHERE id=?", (id_,))
        if tabela == "modelos":
            conn.execute("DELETE FROM precos_pagina WHERE modelo=?", (atual["nome"],))
        conn.commit()
        return n

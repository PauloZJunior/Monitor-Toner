"""database/impressoras.py — cadastro de impressoras e importação do JSON antigo."""
import os
from database import get_conn
from database.cadastros import canonico


# ── IMPRESSORAS ───────────────────────────────────────
def listar_impressoras(apenas_ativas=True):
    with get_conn() as conn:
        q = "SELECT * FROM impressoras"
        if apenas_ativas:
            q += " WHERE ativo = 1"
        q += " ORDER BY empresa, departamento, nome"
        return [dict(r) for r in conn.execute(q).fetchall()]


def buscar_por_id(id_):
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM impressoras WHERE id=?", (id_,)).fetchone()
        return dict(r) if r else None


def buscar_por_ip(ip):
    with get_conn() as conn:
        r = conn.execute("SELECT * FROM impressoras WHERE ip=?", (ip,)).fetchone()
        return dict(r) if r else None


def _listas(conn, dados):
    """Empresa, departamento e modelo sempre com a grafia da lista (e entram nela se forem novos)."""
    return {
        "empresa":      canonico(conn, "empresas",      dados.get("empresa", "")),
        "departamento": canonico(conn, "departamentos", dados.get("departamento", "")),
        "modelo":       canonico(conn, "modelos",       dados.get("modelo", "")),
    }


def criar_impressora(dados):
    with get_conn() as conn:
        listas = _listas(conn, dados)
        cur = conn.execute("""
            INSERT INTO impressoras (nome,ip,modelo,tipo,departamento,empresa,serial,mac,community)
            VALUES (:nome,:ip,:modelo,:tipo,:departamento,:empresa,:serial,:mac,:community)
        """, {
            "nome":      dados.get("nome","").strip(),
            "ip":        dados.get("ip","").strip(),
            "modelo":    listas["modelo"],
            "tipo":      dados.get("tipo","toner").strip() or "toner",
            "departamento": listas["departamento"],
            "empresa":   listas["empresa"],
            "serial":    dados.get("serial","").strip(),
            "mac":       dados.get("mac","").strip(),
            "community": dados.get("community","public").strip(),
        })
        conn.commit()
        return cur.lastrowid


def atualizar_impressora(id_, dados):
    with get_conn() as conn:
        listas = _listas(conn, dados)
        conn.execute("""
            UPDATE impressoras SET
                nome=:nome, ip=:ip, modelo=:modelo, tipo=:tipo,
                departamento=:departamento, empresa=:empresa, serial=:serial,
                mac=:mac, community=:community, ativo=:ativo,
                editado_em=datetime('now','localtime')
            WHERE id=:id
        """, {
            "id":        id_,
            "nome":      dados.get("nome","").strip(),
            "ip":        dados.get("ip","").strip(),
            "modelo":    listas["modelo"],
            "tipo":      dados.get("tipo","toner").strip() or "toner",
            "departamento": listas["departamento"],
            "empresa":   listas["empresa"],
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
                if valor and campo == "modelo":
                    valor = canonico(conn, "modelos", valor)      # entra na lista de modelos, sem variações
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
        if "setor" in imp and not imp.get("departamento"):      # nome do campo no formato antigo
            imp["departamento"] = imp["setor"]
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

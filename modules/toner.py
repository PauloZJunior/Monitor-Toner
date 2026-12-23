"""
modules/toner.py — Leitura de nível de toner/tinta por fabricante
Cada função retorna (percentual, nota) ou (None, None)
"""
from snmp_raw import snmp_get_many
from config import (
    SNMP_TIMEOUT, IGNORE_WORDS, COR_TINTA,
    OID_SUPPLY_DESC, OID_SUPPLY_MAX, OID_SUPPLY_CURR,
    OID_BROTHER_TONER_PCT, OID_BROTHER_TONER_STS, OID_BROTHER_TONER_ALT,
    OID_RICOH_TONER_CURR, OID_RICOH_TONER_MAX,
    OID_RICOH_TONER_CURR2, OID_RICOH_TONER_MAX2,
    OID_EPSON_INK_CURR, OID_EPSON_INK_MAX,
)

T = SNMP_TIMEOUT

# Máximo de linhas (índices) da tabela prtMarkerSupplies que vale a pena ler.
_MAX_SUPPLIES = 10

IGNORE_EPSON = ["drum", "cilindro", "fus", "maintenance", "waste", "caixa", "manut"]


def _int(valor):
    """Converte para int ou None (strings não numéricas / bytes brutos → None)."""
    if valor is None:
        return None
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _ler_suprimentos(ip, community, max_idx=_MAX_SUPPLIES):
    """
    Lê a tabela Printer-MIB (descrição, capacidade e nível) dos índices 1..max_idx
    com poucos pacotes SNMP (antes eram 3 consultas por índice, uma de cada vez).
    Devolve [(idx, desc, max, atual), ...] só dos índices que existem.
    """
    oids = []
    for idx in range(1, max_idx + 1):
        oids += [f"{OID_SUPPLY_DESC}.{idx}", f"{OID_SUPPLY_MAX}.{idx}", f"{OID_SUPPLY_CURR}.{idx}"]
    vals = snmp_get_many(ip, community, oids, timeout=T)

    linhas = []
    for idx in range(1, max_idx + 1):
        desc = vals.get(f"{OID_SUPPLY_DESC}.{idx}")
        mx   = _int(vals.get(f"{OID_SUPPLY_MAX}.{idx}"))
        cur  = _int(vals.get(f"{OID_SUPPLY_CURR}.{idx}"))
        if desc is None and mx is None and cur is None:
            continue  # índice inexistente
        linhas.append((idx, str(desc).strip() if desc is not None else "", mx, cur))
    return linhas


def cor_por_pct(pct):
    """Retorna a chave de cor baseada no percentual."""
    if pct <= 10:  return "critico"
    if pct <= 25:  return "baixo"
    if pct <= 50:  return "medio"
    return "ok"


def detectar_fabricante(modelo):
    """Detecta fabricante pelo campo modelo cadastrado."""
    m = (modelo or "").lower()
    if "brother" in m: return "brother"
    if "ricoh"   in m: return "ricoh"
    if "epson"   in m: return "epson"
    return "padrao"


# ─── SAMSUNG / PADRÃO ────────────────────────────────
def ler_toner_padrao(ip, community):
    """
    Lê toner via Printer MIB padrão (RFC 3805).
    Funciona para Samsung e maioria dos modelos genéricos.
    Retorna (pct, curr, max) ou (None, None, None).
    """
    for idx, desc, mx, cur in _ler_suprimentos(ip, community):
        if any(x in desc.lower() for x in IGNORE_WORDS):
            continue

        # Sentinelas RFC 3805
        if cur == -1: return 100, None, None        # ilimitado
        if cur in (-2, -3): continue                # desconhecido/algum restante

        if mx and mx > 0 and cur is not None and cur >= 0:
            return min(100, round(cur / mx * 100)), cur, mx

    return None, None, None


# ─── BROTHER ─────────────────────────────────────────
def ler_toner_brother(ip, community):
    """
    Lê toner via OIDs proprietários Brother.
    Suporta modelos novos (retornam % direto) e antigos (NC-8200h).
    Retorna (pct, nota) ou (None, None).
    """
    # Os 3 OIDs proprietários vão num único pacote.
    v = snmp_get_many(
        ip, community,
        [OID_BROTHER_TONER_PCT, OID_BROTHER_TONER_ALT, OID_BROTHER_TONER_STS],
        timeout=T,
    )
    bruto_pct = v[OID_BROTHER_TONER_PCT]

    # Modelos novos: OID retorna inteiro 0-100 diretamente
    for oid in (OID_BROTHER_TONER_PCT, OID_BROTHER_TONER_ALT):
        val = _int(v[oid])
        if val is not None and 0 <= val <= 100:
            return val, None

    # Modelos antigos (NC-8200h): OID retorna bytes binários
    if isinstance(bruto_pct, (bytes, bytearray)) and len(bruto_pct) >= 2:
        val_2b = int.from_bytes(bruto_pct[:2], "big")
        if 5 <= val_2b <= 100:
            return val_2b, "estimado"

    # Fallback: Printer MIB com sentinelas
    hit_sentinel = False
    for idx, desc, mx, cur in _ler_suprimentos(ip, community, max_idx=4):
        if any(x in desc.lower() for x in IGNORE_WORDS):
            continue
        if cur == -1: return 100, None
        if cur in (-2, -3):
            hit_sentinel = True  # sabe que há toner mas não sabe quanto
            continue
        if cur is not None and mx and mx > 0 and cur >= 0:
            return min(100, round(cur / mx * 100)), None

    # Modelo reporta sentinela (-3 = "algum restante") — usa status numérico como estimativa
    # Isso cobre o Brother DCP-7065DN / NC-8200h firmware
    sts = _int(v[OID_BROTHER_TONER_STS])
    if sts is not None:
        # Status Brother: 0=OK, 1=OK, 2=baixo, 3=muito baixo, 4=vazio, 5=erro
        mapa = {0: 80, 1: 80, 2: 30, 3: 15, 4: 5, 5: 5}
        val = mapa.get(sts)
        if val is not None:
            return val, "estimado"

    # Se chegou aqui via sentinela e não achou status: retorna estimativa conservadora
    # (melhor que mostrar "Nível não disponível" para um modelo que claramente tem SNMP)
    if hit_sentinel:
        return 50, "estimado"  # estimativa: metade — não sabemos o real

    return None, None


# ─── RICOH ───────────────────────────────────────────
def ler_toner_ricoh(ip, community):
    """
    Lê toner via OIDs proprietários Ricoh SP.
    OID principal retorna percentual direto (confirmado no SP 3710SF).
    Retorna (pct, nota) ou (None, None).
    """
    # 1) O nível (OID principal) sozinho, num pacote só dele. Na SP 3710SF a leitura em lote com
    #    OIDs que a impressora não tem (max do ramo 24, ramo 19 inteiro) pode voltar vazia, mesmo
    #    com o nível existindo; sozinho ele responde sempre (medido na impressora real).
    val = _int(snmp_get_many(ip, community, [OID_RICOH_TONER_CURR], timeout=T)[OID_RICOH_TONER_CURR])
    if val is not None and 0 <= val <= 100:
        return val, None

    # 2) Demais OIDs (curr/max dos dois ramos) num único pacote.
    v = snmp_get_many(
        ip, community,
        [OID_RICOH_TONER_CURR, OID_RICOH_TONER_MAX,
         OID_RICOH_TONER_CURR2, OID_RICOH_TONER_MAX2],
        timeout=T,
    )
    pares = [
        (OID_RICOH_TONER_CURR,  OID_RICOH_TONER_MAX),
        (OID_RICOH_TONER_CURR2, OID_RICOH_TONER_MAX2),
    ]

    # SP 3710SF e similares: o "curr" já é o % direto
    for curr_oid, _ in pares:
        val = _int(v[curr_oid])
        if val is not None and 0 <= val <= 100:
            return val, None

    # Fallback: pares curr/max para modelos mais antigos
    for curr_oid, max_oid in pares:
        cur = _int(v[curr_oid])
        mx  = _int(v[max_oid])
        if cur == -1: return 100, None
        if cur in (-2, -3, None): continue
        if mx and mx > 0 and cur >= 0:
            return min(100, round(cur / mx * 100)), None

    return None, None


# ─── EPSON ───────────────────────────────────────────
def _identificar_cor(descricao):
    """Mapeia descrição SNMP para chave de cor."""
    d = (descricao or "").lower().strip()
    for key in ["black", "cyan", "magenta", "yellow"]:
        if key in d: return key
    abrev = {"k":"black","bk":"black","blk":"black","c":"cyan","cy":"cyan",
             "m":"magenta","mg":"magenta","y":"yellow","yl":"yellow"}
    return abrev.get(d, d or "unknown")


def ler_toner_epson(ip, community):
    """
    Lê níveis de tinta Epson com suporte a múltiplas cores.
    Retorna lista de dicts [{cor, label, hex, pct}] ou None.
    WF-L6490 funciona pela Printer-MIB padrão.
    """
    tintas = []
    for idx, desc, mx, cur in _ler_suprimentos(ip, community, max_idx=9):
        if any(x in desc.lower() for x in IGNORE_EPSON):
            continue
        if mx and cur is not None and mx > 0 and cur >= 0:
            tintas.append({"idx": idx, "desc": desc, "pct": min(100, round(cur / mx * 100))})

    if not tintas:
        return None

    # Enriquece com nome/cor
    resultado = []
    for t in tintas:
        cor  = _identificar_cor(t["desc"])
        info = COR_TINTA.get(cor, {"label": t["desc"] or f"Tinta {t['idx']}", "hex": "#888888"})
        resultado.append({"cor": cor, "label": info["label"], "hex": info["hex"], "pct": t["pct"]})

    # Ordena: Preto → Ciano → Magenta → Amarelo
    ordem = {"black":0,"k":0,"cyan":1,"c":1,"magenta":2,"m":2,"yellow":3,"y":3}
    resultado.sort(key=lambda x: ordem.get(x["cor"], 9))
    return resultado

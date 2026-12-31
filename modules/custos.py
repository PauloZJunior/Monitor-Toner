"""
modules/custos.py — Páginas impressas e custo por empresa, departamento, modelo ou impressora

As páginas vêm do contador vitalício da impressora (SNMP, prtMarkerLifeCount), guardado uma vez por dia.
Páginas de um dia = contador de hoje − contador da leitura anterior. Se o contador diminuir (troca de
placa, reset), o valor novo é tratado como páginas desde o reset. O custo usa o preço que valia NAQUELE dia.
"""
import logging
import threading
import unicodedata
from datetime import date, datetime

from database import (
    listar_impressoras, listar_leituras, listar_leituras_detalhe, listar_precos, primeiro_dia_com_contador, salvar_contadores,
)

logger = logging.getLogger("monitor_toner.custos")

AGRUPAMENTOS = {
    "empresa":      ("empresa",      "(sem empresa)"),
    "departamento": ("departamento", "(sem departamento)"),
    "modelo":       ("modelo",       "(sem modelo)"),
    "impressora":   (None,           ""),
}

# ── Gravação (chamada a cada varredura) ──────────────────
_gravado: dict = {}          # {impressora_id: (dia, paginas)} — só grava quando muda
_gravado_lock = threading.Lock()


def registrar_contadores(resultados, hoje=None):
    dia = (hoje or date.today()).isoformat()
    linhas = []
    with _gravado_lock:
        for r in resultados:
            imp_id, valor = r.get("id"), r.get("contador")
            if not imp_id or r.get("tipo") == "etiqueta" or not isinstance(valor, int) or valor < 0:
                continue
            impr, cop = r.get("contador_impressao"), r.get("contador_copias")
            if not (isinstance(impr, int) and isinstance(cop, int) and impr >= 0 and cop >= 0):
                impr = cop = None               # só vale o par completo (Ricoh)
            if _gravado.get(imp_id) != (dia, valor, impr, cop):
                linhas.append((imp_id, dia, valor, impr, cop))
    if not linhas:
        return 0
    salvar_contadores(linhas)
    with _gravado_lock:
        for imp_id, d, valor, impr, cop in linhas:
            _gravado[imp_id] = (d, valor, impr, cop)
    return len(linhas)


# ── Cálculo ──────────────────────────────────────────────
def _preco_do_dia(precos_modelo, precos_padrao, dia):
    """precos_*: [(desde, valor)] ordenados por desde. Vale o último com desde <= dia."""
    for lista in (precos_modelo, precos_padrao):
        vigente = None
        for desde, valor in lista:
            if desde <= dia:
                vigente = valor
            else:
                break
        if vigente is not None:
            return vigente
    return None


def _indice_precos():
    por_modelo: dict = {}
    for p in sorted(listar_precos(), key=lambda p: p["desde"]):
        por_modelo.setdefault(p["modelo"], []).append((p["desde"], p["valor"]))
    return por_modelo


def periodo_padrao(hoje=None):
    hoje = hoje or date.today()
    return hoje.replace(day=1).isoformat(), hoje.isoformat()


def _chave_nome(texto):
    """Ordem alfabética sem diferenciar maiúsculas/minúsculas nem acentos."""
    base = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in base if not unicodedata.combining(c)).casefold()


ORDENACOES = {
    "nome":    lambda l: (_chave_nome(l["grupo"]),),
    "paginas": lambda l: (-l["paginas"], -l["custo"], _chave_nome(l["grupo"])),
    "custo":   lambda l: (-l["custo"], -l["paginas"], _chave_nome(l["grupo"])),
}


def _delta(base, valor):
    """Páginas entre duas leituras do contador. Se ele diminuiu (reset/troca de placa), conta desde zero."""
    return valor - base if valor >= base else valor


def _data(texto):
    try:
        return datetime.strptime(texto, "%Y-%m-%d").date().isoformat()
    except (TypeError, ValueError):
        return None


def relatorio(de=None, ate=None, empresa=None, departamento=None, modelo=None, agrupar="empresa", ordenar="nome"):
    """Devolve {de, ate, agrupar, linhas, total, ...}. Datas 'AAAA-MM-DD' (padrão: mês atual)."""
    pd, pa = periodo_padrao()
    de, ate = _data(de) or pd, _data(ate) or pa
    if de > ate:
        de, ate = ate, de
    if agrupar not in AGRUPAMENTOS:
        agrupar = "empresa"
    if ordenar not in ORDENACOES:
        ordenar = "nome"

    impressoras = {i["id"]: i for i in listar_impressoras(apenas_ativas=False)}
    filtros = {"empresa": empresa, "departamento": departamento, "modelo": modelo}

    def passa(imp):
        return all(not v or imp.get(k) == v for k, v in filtros.items())

    # Impressoras de etiqueta (térmicas) não entram: o custo é só das A4.
    incluidas = {i: imp for i, imp in impressoras.items() if imp.get("tipo") != "etiqueta" and passa(imp)}

    # leituras por impressora/dia: (dia, primeira do dia, última do dia)
    por_imp: dict = {}
    for imp_id, dia, primeiro, ultimo in listar_leituras(ate=ate):
        if imp_id in incluidas:
            por_imp.setdefault(imp_id, []).append((dia, primeiro, ultimo))

    # impressão / cópias por impressora e dia (só quem informa: Ricoh, Brother, Samsung/HP). O detalhe só vale num dia
    # se o dia anterior também tem detalhe: assim ele cobre o mesmo intervalo do total (da última leitura de ontem
    # até a última de hoje). No dia em que o detalhe começou (ex.: o dia da atualização) ele cobriria só parte do
    # dia e o resto cairia errado em "Relatórios"; esse dia entra só no Total.
    detalhe: dict = {}          # imp_id → {dia: (paginas_impressao, paginas_copias, dia_anterior_com_detalhe)}
    ant: dict = {}
    for imp_id, dia, p_imp, u_imp, p_cop, u_cop in listar_leituras_detalhe(ate=ate):
        if imp_id not in incluidas:
            continue
        if imp_id in ant:
            d_ant, b_imp, b_cop = ant[imp_id]
            detalhe.setdefault(imp_id, {})[dia] = (_delta(b_imp, u_imp), _delta(b_cop, u_cop), d_ant)
        ant[imp_id] = (dia, u_imp, u_cop)

    precos = _indice_precos()
    padrao = precos.get("", [])
    grupos: dict = {}
    sem_preco_ids = set()
    tem_contador = set()

    def grupo_de(imp):
        campo, vazio = AGRUPAMENTOS[agrupar]
        if campo is None:
            return f'{imp["nome"]} ({imp["ip"]})'
        return imp.get(campo) or vazio

    for imp_id, imp in incluidas.items():
        g = grupos.setdefault(grupo_de(imp), {"impressoras": 0, "paginas": 0, "custo": 0.0, "sem_preco": False,
                                              "contador": 0, "sem_leitura": 0,
                                              "impressao": 0, "copias": 0, "relatorios": 0, "com_detalhe": 0})
        g["impressoras"] += 1
        if imp_id not in por_imp:
            g["sem_leitura"] += 1

    for imp_id, leituras in por_imp.items():
        imp = incluidas[imp_id]
        g = grupos[grupo_de(imp)]
        g["contador"] += leituras[-1][2]
        com_detalhe = False
        anterior = None
        dia_anterior = None
        for dia, primeiro, valor in leituras:
            # Na primeira leitura da impressora não há dia anterior: a base é a primeira leitura do próprio dia.
            base = primeiro if anterior is None else anterior
            if de <= dia <= ate:
                delta = _delta(base, valor)
                if dia in detalhe.get(imp_id, {}) and detalhe[imp_id][dia][2] == dia_anterior:
                    d_imp, d_cop, _ = detalhe[imp_id][dia]
                    if not com_detalhe:
                        com_detalhe = True
                        g["com_detalhe"] += 1
                    g["impressao"] += d_imp
                    g["copias"] += d_cop
                    g["relatorios"] += max(0, delta - d_imp - d_cop)       # o que sobra: relatórios, fax etc.
                if delta:
                    tem_contador.add(imp_id)
                    g["paginas"] += delta
                    preco = _preco_do_dia(precos.get(imp.get("modelo") or "", []), padrao, dia)
                    if preco is None:
                        g["sem_preco"] = True
                        sem_preco_ids.add(imp_id)
                    else:
                        g["custo"] += delta * preco
            anterior = valor
            dia_anterior = dia

    linhas = [{"grupo": nome, "impressoras": g["impressoras"], "paginas": g["paginas"],
               "custo": round(g["custo"], 2), "sem_preco": g["sem_preco"],
               "contador": g["contador"], "sem_leitura": g["sem_leitura"], "impressao": g["impressao"],
               "copias": g["copias"], "relatorios": g["relatorios"], "com_detalhe": g["com_detalhe"]}
              for nome, g in grupos.items()]
    linhas.sort(key=ORDENACOES[ordenar])
    total_custo = round(sum(l["custo"] for l in linhas), 2)
    total_pag = sum(l["paginas"] for l in linhas)
    for l in linhas:
        l["pct_custo"] = round(100 * l["custo"] / total_custo, 1) if total_custo else 0.0
        l["pct_paginas"] = round(100 * l["paginas"] / total_pag, 1) if total_pag else 0.0
    return {
        "de": de, "ate": ate, "agrupar": agrupar, "ordenar": ordenar,
        "linhas": linhas,
        "total": {"impressoras": len(incluidas), "paginas": total_pag, "custo": total_custo,
                  "contador": sum(l["contador"] for l in linhas),
                  "impressao": sum(l["impressao"] for l in linhas), "copias": sum(l["copias"] for l in linhas),
                  "relatorios": sum(l["relatorios"] for l in linhas)},
        "com_detalhe": sum(l["com_detalhe"] for l in linhas),
        "sem_preco": len(sem_preco_ids),
        "sem_leitura": sum(l["sem_leitura"] for l in linhas),
        "tem_preco_padrao": bool(padrao),
        "dados_desde": primeiro_dia_com_contador(),
    }

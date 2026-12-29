"""
modules/custos.py — Páginas impressas e custo por empresa, departamento, modelo ou impressora

As páginas vêm do contador vitalício da impressora (SNMP, prtMarkerLifeCount), guardado uma vez por dia.
Páginas de um dia = contador de hoje − contador da leitura anterior. Se o contador diminuir (troca de
placa, reset), o valor novo é tratado como páginas desde o reset. O custo usa o preço que valia NAQUELE dia.
"""
import logging
import threading
from datetime import date, datetime

from database import (
    listar_impressoras, listar_leituras, listar_precos, primeiro_dia_com_contador, salvar_contadores,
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
            if _gravado.get(imp_id) != (dia, valor):
                linhas.append((imp_id, dia, valor))
    if not linhas:
        return 0
    salvar_contadores(linhas)
    with _gravado_lock:
        for imp_id, d, valor in linhas:
            _gravado[imp_id] = (d, valor)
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


def _data(texto):
    try:
        return datetime.strptime(texto, "%Y-%m-%d").date().isoformat()
    except (TypeError, ValueError):
        return None


def relatorio(de=None, ate=None, empresa=None, departamento=None, modelo=None, agrupar="empresa"):
    """Devolve {de, ate, agrupar, linhas, total, ...}. Datas 'AAAA-MM-DD' (padrão: mês atual)."""
    pd, pa = periodo_padrao()
    de, ate = _data(de) or pd, _data(ate) or pa
    if de > ate:
        de, ate = ate, de
    if agrupar not in AGRUPAMENTOS:
        agrupar = "empresa"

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
                                              "contador": 0, "sem_leitura": 0})
        g["impressoras"] += 1
        if imp_id not in por_imp:
            g["sem_leitura"] += 1

    for imp_id, leituras in por_imp.items():
        imp = incluidas[imp_id]
        g = grupos[grupo_de(imp)]
        g["contador"] += leituras[-1][2]                    # contador total na última leitura até o fim do período
        anterior = None
        for dia, primeiro, valor in leituras:
            # Na primeira leitura da impressora não há dia anterior: a base é a primeira leitura do próprio dia.
            base = primeiro if anterior is None else anterior
            if de <= dia <= ate:
                delta = valor - base if valor >= base else valor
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

    linhas = [{"grupo": nome, "impressoras": g["impressoras"], "paginas": g["paginas"],
               "custo": round(g["custo"], 2), "sem_preco": g["sem_preco"],
               "contador": g["contador"], "sem_leitura": g["sem_leitura"]}
              for nome, g in grupos.items()]
    linhas.sort(key=lambda l: (-l["custo"], -l["paginas"], l["grupo"].lower()))
    total_custo = round(sum(l["custo"] for l in linhas), 2)
    total_pag = sum(l["paginas"] for l in linhas)
    for l in linhas:
        l["pct_custo"] = round(100 * l["custo"] / total_custo, 1) if total_custo else 0.0
        l["pct_paginas"] = round(100 * l["paginas"] / total_pag, 1) if total_pag else 0.0
    return {
        "de": de, "ate": ate, "agrupar": agrupar,
        "linhas": linhas,
        "total": {"impressoras": len(incluidas), "paginas": total_pag, "custo": total_custo,
                  "contador": sum(l["contador"] for l in linhas)},
        "sem_preco": len(sem_preco_ids),
        "sem_leitura": sum(l["sem_leitura"] for l in linhas),
        "tem_preco_padrao": bool(padrao),
        "dados_desde": primeiro_dia_com_contador(),
    }

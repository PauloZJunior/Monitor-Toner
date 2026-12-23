"""
modules/descoberta.py — Converte o que a impressora respondeu por SNMP em dados limpos:
modelo, MAC e número de série. Só funções puras (sem rede, sem banco), fáceis de testar.
"""
import re

from config import (OID_SYS_DESCR, OID_MAC, OID_MAC_ALT, OID_HR_DEVICE_DESCR, OID_PRT_NAME)


def _formatar_mac(raw):
    try:
        if isinstance(raw, bytes) and len(raw) == 6:
            return ":".join(f"{b:02X}" for b in raw)
        if isinstance(raw, str) and raw:
            clean = raw.replace(":", "").replace("-", "").replace(" ", "")
            if len(clean) == 12:
                return ":".join(clean[i:i + 2].upper() for i in range(0, 12, 2))
    except Exception:
        pass
    return None


def _texto(v):
    """Valor SNMP → texto limpo (sem caracteres de controle) ou None."""
    if v is None:
        return None
    if isinstance(v, bytes):
        v = v.decode("utf-8", errors="ignore")
    v = re.sub(r"[\x00-\x1f\x7f]+", " ", str(v))
    v = re.sub(r"\s+", " ", v).strip()
    return v or None


def _limpar_modelo(texto):
    """
    Deixa o texto do SNMP com cara de modelo: tira o que vem depois de vírgula/ponto e
    vírgula (ex.: sysDescr "ZTC ZD421-203dpi ZPL, V84..." → "ZTC ZD421-203dpi ZPL") e limita o tamanho.
    """
    t = _texto(texto)
    if not t:
        return None
    t = re.split(r"[;,]", t, maxsplit=1)[0].strip()
    return t[:60] or None


def escolher_modelo(v):
    """Melhor texto de modelo entre hrDeviceDescr, prtGeneralPrinterName e sysDescr."""
    for oid in (OID_HR_DEVICE_DESCR, OID_PRT_NAME, OID_SYS_DESCR):
        m = _limpar_modelo(v.get(oid))
        # "Hewlett-Packard JetDirect" etc. ainda servem; só descarta valores vazios/curtos demais
        if m and len(m) >= 3:
            return m
    return None


def _respondeu(v):
    """
    A impressora respondeu ao SNMP? Basta QUALQUER valor (mesmo texto vazio). Antes o
    teste era "sysName preenchido": impressoras como a Ricoh SP 3710SF respondem em
    poucos milissegundos, mas com sysName em branco, e apareciam como offline.
    """
    return bool(getattr(v, "respondeu", False)) or any(x is not None for x in v.values())


def _mac_valido(mac):
    return bool(mac) and mac not in ("00:00:00:00:00:00", "FF:FF:FF:FF:FF:FF")


def escolher_mac(v):
    for oid in [OID_MAC] + OID_MAC_ALT:
        m = _formatar_mac(v.get(oid))
        if _mac_valido(m):
            return m
    return None


def _serial_valido(s):
    s = _texto(s)
    return s[:40] if s and len(s) >= 3 else None

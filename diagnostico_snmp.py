#!/usr/bin/env python3
"""
Diagnóstico SNMP de UMA impressora: mostra o que ela responde para cada OID usado pelo painel
e qual nível de toner o painel conseguiria ler. Útil quando uma impressora aparece sem dados.

Uso (no servidor):
    docker exec -i monitor-toner python3 diagnostico_snmp.py 172.20.130.237 [community]
"""
import sys

from config import (OID_SYS_NAME, OID_SYS_DESCR, OID_SERIAL, OID_MAC, OID_HR_DEVICE_DESCR,
                    OID_PRT_NAME, OID_SUPPLY_DESC, OID_SUPPLY_MAX, OID_SUPPLY_CURR,
                    OID_RICOH_SERIAL, OID_RICOH_TONER_CURR, OID_RICOH_TONER_MAX,
                    OID_RICOH_TONER_CURR2, OID_RICOH_TONER_MAX2)
from snmp_raw import snmp_get
from modules.toner import ler_toner_ricoh, ler_toner_padrao

OID_PAGINAS = "1.3.6.1.2.1.43.10.2.1.4.1.1"     # prtMarkerLifeCount


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    ip = sys.argv[1]
    comm = sys.argv[2] if len(sys.argv) > 2 else "public"

    def ler(rotulo, oid):
        v = snmp_get(ip, comm, oid, timeout=2, retries=1)
        print(f"  {rotulo:<28} {oid:<38} {v!r}")

    print(f"== {ip} (community '{comm}') ==")
    print("Identificação:")
    ler("sysName", OID_SYS_NAME)
    ler("sysDescr", OID_SYS_DESCR)
    ler("hrDeviceDescr", OID_HR_DEVICE_DESCR)
    ler("prtGeneralPrinterName", OID_PRT_NAME)
    ler("Série (padrão)", OID_SERIAL)
    ler("Série (Ricoh)", OID_RICOH_SERIAL)
    ler("MAC (interface 1)", OID_MAC)
    ler("Contador de páginas", OID_PAGINAS)
    print("Toner — OIDs Ricoh proprietários:")
    ler("nível ramo 24", OID_RICOH_TONER_CURR)
    ler("máx ramo 24", OID_RICOH_TONER_MAX)
    ler("nível ramo 19", OID_RICOH_TONER_CURR2)
    ler("máx ramo 19", OID_RICOH_TONER_MAX2)
    print("Toner — Printer MIB padrão (índices 1 a 6):")
    for i in range(1, 7):
        d = snmp_get(ip, comm, f"{OID_SUPPLY_DESC}.{i}", timeout=2, retries=0)
        m = snmp_get(ip, comm, f"{OID_SUPPLY_MAX}.{i}", timeout=2, retries=0)
        n = snmp_get(ip, comm, f"{OID_SUPPLY_CURR}.{i}", timeout=2, retries=0)
        if d is None and m is None and n is None:
            continue
        print(f"  [{i}] descrição={d!r} máx={m!r} nível={n!r}")
    print("O que o painel leria:")
    print("  via Ricoh  :", ler_toner_ricoh(ip, comm))
    print("  via padrão :", ler_toner_padrao(ip, comm))
    return 0


if __name__ == "__main__":
    sys.exit(main())

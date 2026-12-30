#!/usr/bin/env python3
"""
Descobre ONDE uma impressora guarda os contadores de impressão / cópia / relatório.

Caminha (SNMP GETNEXT) pelos ramos de contador do padrão e dos fabricantes e lista todos os números.
Informe como "valores" os números que a página web da impressora mostra (ex.: Imprimir, Copiar, Total):
as linhas com esses números aparecem marcadas com "<==", e é só mandar essa saída para quem for ajustar o painel.

Uso (no servidor):
    docker exec -i monitor-toner python3 diagnostico_contadores.py IP [community] [valores separados por vírgula]
Exemplo:
    docker exec -i monitor-toner python3 diagnostico_contadores.py 172.20.130.50 public 7516,1664,7,9187
"""
import socket
import sys
import time

from snmp_raw import _enc_int, _encode_oid, _new_request_id, _parse_message, _tlv

# Ramos que costumam ter contadores. Só leitura (GETNEXT), poucos pacotes por ramo.
RAMOS = [
    ("padrão (prtMarker)",   "1.3.6.1.2.1.43.10.2"),
    ("Ricoh",                "1.3.6.1.4.1.367.3.2.1.2.19"),
    ("Brother (contadores)", "1.3.6.1.4.1.2435.2.3.9.4.2.1.5.5"),
    ("HP (motor/uso)",       "1.3.6.1.4.1.11.2.3.9.4.2.1.4"),
    ("HP (scanner/cópia)",   "1.3.6.1.4.1.11.2.3.9.4.2.1.2"),
    ("Samsung",              "1.3.6.1.4.1.236.11.5.11"),
    ("Samsung/HP (SyncThru)", "1.3.6.1.4.1.236.11.5.1"),
    ("Konica/outros",        "1.3.6.1.4.1.1347.43"),
    ("Epson",                "1.3.6.1.4.1.1248"),
]
LIMITE_POR_RAMO = 4000      # a Samsung tem mais de 600 valores; o corte antigo escondia contadores


def _build_next(community, oid, versao, rid):
    vb = _tlv(0x30, _tlv(0x06, _encode_oid(oid)) + b"\x05\x00")
    pdu = _tlv(0xA1, _enc_int(rid) + _enc_int(0) + _enc_int(0) + _tlv(0x30, vb))
    return _tlv(0x30, _enc_int(versao) + _tlv(0x04, community.encode()) + pdu)


def _proximo(sock, ip, community, oid, versao, timeout, porta=161):
    rid = _new_request_id()
    sock.sendto(_build_next(community, oid, versao, rid), (ip, porta))
    fim = time.monotonic() + timeout
    while time.monotonic() < fim:
        sock.settimeout(max(0.05, fim - time.monotonic()))
        try:
            dados, _ = sock.recvfrom(65535)
        except socket.timeout:
            return None
        msg = _parse_message(dados)
        if msg and msg[0] == rid:
            return msg
    return None


def caminhar(ip, community, raiz, versao=1, timeout=2.0, limite=LIMITE_POR_RAMO, porta=161):
    """[(oid, valor)] de todos os OIDs sob `raiz`. Para no fim do ramo, em erro ou no limite."""
    saida, atual = [], raiz
    with socket.socket(socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_DGRAM) as sock:
        while len(saida) < limite:
            msg = _proximo(sock, ip, community, atual, versao, timeout, porta)
            if not msg:
                break
            _rid, erro, _idx, vbs = msg
            if erro != 0 or not vbs:
                break
            oid, valor = vbs[0]
            if not (oid == raiz or oid.startswith(raiz + ".")) or valor in ("endOfMibView", "noSuchObject", "noSuchInstance"):
                break
            saida.append((oid, valor))
            atual = oid
    return saida


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    ip = sys.argv[1]
    comm = sys.argv[2] if len(sys.argv) > 2 else "public"
    procurados = set()
    if len(sys.argv) > 3:
        procurados = {int(x) for x in sys.argv[3].replace(" ", "").split(",") if x.isdigit()}

    print(f"== {ip} (community '{comm}') ==")
    achou = 0
    for nome, raiz in RAMOS:
        itens = caminhar(ip, comm, raiz)
        if not itens:
            versao0 = caminhar(ip, comm, raiz, versao=0, limite=5)       # impressora só v1
            if versao0:
                itens = caminhar(ip, comm, raiz, versao=0)
        print(f"\n[{nome}] {raiz}  ({len(itens)} valores)")
        for oid, valor in itens:
            if isinstance(valor, bytes):                     # Brother e outras guardam contadores em blocos de bytes
                if not procurados and len(valor) <= 48:
                    print(f"  {oid} = (bytes) {valor.hex()}")
                continue
            if not isinstance(valor, int):
                continue
            marca = "  <==" if valor in procurados else ""
            achou += bool(marca)
            if marca or not procurados:
                print(f"  {oid} = {valor}{marca}")
    if procurados:
        print(f"\n{achou} OID(s) com valores iguais aos informados.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

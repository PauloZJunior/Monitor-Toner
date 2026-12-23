"""
modules/sonda_tcp.py — Teste de conectividade TCP (impressoras de etiqueta e fallback de "online").
"""
import select
import socket
import time

PORTAS_ETIQUETA = (9100, 515, 631, 80, 443, 8080)


def tcp_alguma_porta_aberta(ip, portas=PORTAS_ETIQUETA, timeout=1.0):
    """
    Testa TODAS as portas ao mesmo tempo (sockets não bloqueantes + select),
    em no máximo `timeout` segundos no total — antes eram até 6 × 2 s em fila.
    """
    socks = []
    try:
        for porta in portas:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.setblocking(False)
            try:
                s.connect_ex((ip, porta))
            except OSError:
                s.close()
                continue
            socks.append(s)

        pendentes = list(socks)
        fim = time.monotonic() + timeout
        while pendentes:
            restante = fim - time.monotonic()
            if restante <= 0:
                break
            _, gravaveis, _ = select.select([], pendentes, [], restante)
            for s in gravaveis:
                if s.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR) == 0:
                    return True          # conectou: impressora online
                pendentes.remove(s)      # recusou (RST): porta fechada
        return False
    finally:
        for s in socks:
            try:
                s.close()
            except OSError:
                pass

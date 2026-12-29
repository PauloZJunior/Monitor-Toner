"""
fake_snmp.py — agente SNMP falso (UDP, localhost) para testar snmp_raw.py de
ponta a ponta, sem impressora de verdade.

Simula os comportamentos que importam:
  * v1-only  (ignora pacotes v2c, como impressoras antigas)
  * v2c      (OID inexistente → noSuchObject por varbind)
  * v1       (OID inexistente → erro noSuchName com error-index)
  * limite de varbinds por pacote (responde tooBig)
  * respostas "atrasadas" / de request-id errado (para testar a validação)
"""
import socket
import threading

from snmp_raw import _read_tlv, _decode_oid, _tlv, _encode_oid, _enc_int


def _enc_valor(v):
    if isinstance(v, bool):
        raise TypeError
    if isinstance(v, int):
        return _enc_int(v)
    if isinstance(v, bytes):
        return _tlv(0x04, v)
    return _tlv(0x04, str(v).encode())


class FakeSnmpAgent:
    def __init__(self, mib, v1_only=False, max_varbinds=None, lixo_antes=False, host="127.0.0.1",
                 gen_err_oids=(), sempre_erro=False, erro_status=5, erro_indice_zero=False,
                 mudo_se_faltar=False):
        self.mib = {k.strip("."): v for k, v in mib.items()}
        self.v1_only = v1_only
        self.max_varbinds = max_varbinds
        self.lixo_antes = lixo_antes   # manda antes uma resposta com request-id errado
        self.gen_err_oids = {o.strip(".") for o in gen_err_oids}   # OIDs que fazem o agente responder genErr (5)
        self.erro_status = erro_status                                # código devolvido (5 = genErr, 2 = noSuchName)
        self.erro_indice_zero = erro_indice_zero                      # como a Ricoh: erro sem apontar o OID culpado
        self.mudo_se_faltar = mudo_se_faltar     # ignora (não responde) pacote com 2+ OIDs em que algum não existe
        self.sempre_erro = sempre_erro                               # responde genErr a QUALQUER pedido
        self.pacotes = 0               # nº de pacotes recebidos (para medir round trips)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((host, 0))
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self._parar = False
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()

    def close(self):
        self._parar = True
        self._t.join(timeout=2)
        self.sock.close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    # ── protocolo ──
    def _parse_req(self, data):
        _t, pos, _e = _read_tlv(data, 0)
        _t, s, e = _read_tlv(data, pos)
        versao = int.from_bytes(data[s:e], "big")
        _t, s, e = _read_tlv(data, e)
        comm = data[s:e]
        self._tag_pdu, pos, _pe = _read_tlv(data, e)
        _t, s, e = _read_tlv(data, pos)
        rid = int.from_bytes(data[s:e], "big", signed=True)
        _t, s, e = _read_tlv(data, e)
        _t, s, e = _read_tlv(data, e)
        _t, vb_pos, vb_end = _read_tlv(data, e)
        oids = []
        cur = vb_pos
        while cur < vb_end:
            _t, s, e = _read_tlv(data, cur)
            _t, os_, oe = _read_tlv(data, s)
            oids.append(_decode_oid(data[os_:oe]))
            cur = e
        return versao, comm, rid, oids

    def _resposta(self, versao, comm, rid, err_status, err_index, varbinds_bytes):
        pdu = _tlv(
            0xA2,
            _enc_int(rid) + _enc_int(err_status) + _enc_int(err_index)
            + _tlv(0x30, varbinds_bytes),
        )
        return _tlv(0x30, _enc_int(versao) + _tlv(0x04, comm) + pdu)

    def _loop(self):
        while not self._parar:
            try:
                data, addr = self.sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                return
            try:
                versao, comm, rid, oids = self._parse_req(data)
            except Exception:
                continue
            self.pacotes += 1
            if self.v1_only and versao != 0:
                continue  # impressora antiga: ignora v2c

            if self.lixo_antes:
                lixo = self._resposta(versao, comm, rid + 1, 0, 0,
                                      _tlv(0x30, _tlv(0x06, _encode_oid(oids[0])) + _enc_int(999999)))
                self.sock.sendto(lixo, addr)

            if self.max_varbinds and len(oids) > self.max_varbinds:
                self.sock.sendto(self._resposta(versao, comm, rid, 1, 0, b""), addr)
                continue

            if self.mudo_se_faltar and len(oids) > 1 and any(o not in self.mib for o in oids):
                continue
            ruins = [i for i, o in enumerate(oids, start=1) if o in self.gen_err_oids]
            if self.sempre_erro or ruins:
                self.sock.sendto(self._resposta(versao, comm, rid, self.erro_status, 0 if self.erro_indice_zero else (ruins[0] if ruins else 1), b""), addr)
                continue

            if self._tag_pdu == 0xA1:                      # GetNext: devolve o próximo OID da MIB (ordem numérica)
                chave = lambda o: tuple(int(x) for x in o.split("."))    # noqa: E731
                vbs = b""
                for oid in oids:
                    depois = sorted((o for o in self.mib if chave(o) > chave(oid)), key=chave)
                    if depois:
                        vbs += _tlv(0x30, _tlv(0x06, _encode_oid(depois[0])) + _enc_valor(self.mib[depois[0]]))
                    else:
                        vbs += _tlv(0x30, _tlv(0x06, _encode_oid(oid)) + bytes([0x82, 0x00]))   # endOfMibView
                self.sock.sendto(self._resposta(versao, comm, rid, 0, 0, vbs), addr)
                continue

            vbs = b""
            erro_idx = 0
            for i, oid in enumerate(oids, start=1):
                oid_tlv = _tlv(0x06, _encode_oid(oid))
                if oid in self.mib:
                    vbs += _tlv(0x30, oid_tlv + _enc_valor(self.mib[oid]))
                elif versao == 0:
                    erro_idx = i
                    break
                else:
                    vbs += _tlv(0x30, oid_tlv + bytes([0x80, 0x00]))  # noSuchObject
            if erro_idx:
                self.sock.sendto(self._resposta(versao, comm, rid, 2, erro_idx, b""), addr)
            else:
                self.sock.sendto(self._resposta(versao, comm, rid, 0, 0, vbs), addr)

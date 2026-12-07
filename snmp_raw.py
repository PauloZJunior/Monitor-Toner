"""
snmp_raw.py — Cliente SNMP v1/v2c (GET) via UDP puro, sem dependências externas.

Melhorias em relação à versão anterior:
  * GET com VÁRIOS OIDs no mesmo pacote (snmp_get_many) — uma ida e volta de rede
    em vez de dezenas.
  * Descoberta de versão (v2c/v1) com no máximo UM timeout, em vez de
    v2c + v1 + retries (até 8 s para uma impressora offline).
  * request-id aleatório e validação da resposta (IP de origem + request-id),
    para nunca confundir uma resposta atrasada com a resposta de outro OID.
  * "OID não existe" (noSuchName / noSuchObject) é diferente de "sem resposta":
    só timeout justifica nova tentativa.
  * Parser BER completo (comprimentos longos, N varbinds), sem aritmética de
    offset "na unha".

API pública (compatível com a anterior):
    snmp_get, snmp_get_int, snmp_get_str  — um OID
    snmp_get_many                         — vários OIDs, devolve {oid: valor|None}
"""
import os
import random
import socket
import threading
import time

# ─── Codificação BER ─────────────────────────────────────────────────────────


def _encode_oid(oid_str):
    parts = [int(x) for x in oid_str.strip(".").split(".")]
    # Primeiro byte: 40 * parts[0] + parts[1]
    encoded = [40 * parts[0] + parts[1]]
    for val in parts[2:]:
        if val == 0:
            encoded.append(0)
        else:
            buf = []
            while val > 0:
                buf.append(val & 0x7F)
                val >>= 7
            buf.reverse()
            for i, b in enumerate(buf):
                encoded.append(b | (0x80 if i < len(buf) - 1 else 0))
    return bytes(encoded)


def _tlv(tag, value):
    length = len(value)
    if length < 128:
        return bytes([tag, length]) + value
    elif length < 256:
        return bytes([tag, 0x81, length]) + value
    elif length < 65536:
        return bytes([tag, 0x82, (length >> 8) & 0xFF, length & 0xFF]) + value
    raise ValueError("TLV grande demais para SNMP/UDP")


def _enc_int(n):
    """INTEGER BER com sinal (complemento de dois, tamanho mínimo)."""
    size = max(1, (n.bit_length() + 8) // 8)
    return _tlv(0x02, n.to_bytes(size, "big", signed=True))


def _build_get(community, oids, version, request_id):
    """
    Monta um GetRequest com N varbinds.
    version: 1 = v2c, 0 = v1.
    """
    varbinds = b"".join(
        _tlv(0x30, _tlv(0x06, _encode_oid(oid)) + b"\x05\x00") for oid in oids
    )
    pdu = _tlv(
        0xA0,
        _enc_int(request_id) + _enc_int(0) + _enc_int(0) + _tlv(0x30, varbinds),
    )
    return _tlv(0x30, _enc_int(version) + _tlv(0x04, community.encode()) + pdu)


# Wrappers mantidos por compatibilidade (modules/wake.py e testes usam).
def _build_get_request(community, oid_str, request_id=1):
    """GetRequest SNMPv2c de um único OID."""
    return _build_get(community, [oid_str], 1, request_id)


def _build_get_v1(community, oid_str, request_id=1):
    """GetRequest SNMPv1 de um único OID."""
    return _build_get(community, [oid_str], 0, request_id)


# ─── Decodificação BER ───────────────────────────────────────────────────────


def _read_tlv(data, offset):
    """Lê um TLV. Devolve (tag, início_valor, fim_valor). Levanta IndexError/ValueError."""
    tag = data[offset]
    length = data[offset + 1]
    pos = offset + 2
    if length & 0x80:
        n = length & 0x7F
        if n == 0 or n > 4:
            raise ValueError("comprimento BER inválido")
        length = int.from_bytes(data[pos:pos + n], "big")
        pos += n
    end = pos + length
    if end > len(data):
        raise ValueError("TLV truncado")
    return tag, pos, end


def _decode_oid(raw):
    if not raw:
        return ""
    first = raw[0]
    arcs = [first // 40, first % 40]
    val = 0
    for b in raw[1:]:
        val = (val << 7) | (b & 0x7F)
        if not b & 0x80:
            arcs.append(val)
            val = 0
    return ".".join(str(a) for a in arcs)


def _decode_value(data, offset):
    """Decodifica o valor em `offset`. Devolve (valor, próximo_offset)."""
    tag, start, end = _read_tlv(data, offset)
    value = data[start:end]

    if tag == 0x02:  # INTEGER
        return int.from_bytes(value, "big", signed=True), end
    if tag == 0x04:  # OCTET STRING
        decoded = value.decode("utf-8", errors="replace").strip("\x00").strip()
        non_print = sum(1 for c in decoded if ord(c) < 32 or ord(c) == 0xFFFD)
        if len(decoded) > 0 and non_print / len(decoded) > 0.3:
            return bytes(value), end  # bytes brutos para parsing pelo chamador
        return decoded, end
    if tag in (0x05, 0x06):  # NULL / OID
        return None, end
    if tag in (0x41, 0x42, 0x43, 0x46, 0x47):  # Counter32/Gauge32/TimeTicks/Counter64/UInt
        return int.from_bytes(value, "big"), end
    if tag == 0x80:
        return "noSuchObject", end
    if tag == 0x81:
        return "noSuchInstance", end
    if tag == 0x82:
        return "endOfMibView", end
    return value.decode("utf-8", errors="replace").strip(), end


_NO_SUCH = ("noSuchObject", "noSuchInstance", "endOfMibView")


def _parse_message(data):
    """
    Decodifica uma mensagem SNMP completa.
    Devolve (request_id, error_status, error_index, [(oid, valor), ...]) ou None.
    """
    try:
        tag, pos, end = _read_tlv(data, 0)
        if tag != 0x30:
            return None
        _t, s, e = _read_tlv(data, pos)          # versão
        _t, s, e = _read_tlv(data, e)            # community
        pdu_tag, pos, pdu_end = _read_tlv(data, e)
        if pdu_tag != 0xA2:                      # GetResponse
            return None
        _t, s, e = _read_tlv(data, pos)
        request_id = int.from_bytes(data[s:e], "big", signed=True)
        _t, s, e = _read_tlv(data, e)
        err_status = int.from_bytes(data[s:e], "big", signed=True)
        _t, s, e = _read_tlv(data, e)
        err_index = int.from_bytes(data[s:e], "big", signed=True)
        _t, vb_pos, vb_end = _read_tlv(data, e)  # VarBindList

        varbinds = []
        cur = vb_pos
        while cur < vb_end:
            _t, s, e = _read_tlv(data, cur)      # VarBind SEQUENCE
            _t, os_, oe = _read_tlv(data, s)     # OID
            oid = _decode_oid(data[os_:oe])
            valor, _ = _decode_value(data, oe)
            varbinds.append((oid, valor))
            cur = e
        return request_id, err_status, err_index, varbinds
    except Exception:
        return None


def _parse_response(data):
    """Valor do primeiro VarBind (ou None se error-status != 0 / pacote inválido)."""
    msg = _parse_message(data)
    if not msg:
        return None
    _rid, err_status, _eidx, varbinds = msg
    if err_status != 0 or not varbinds:
        return None
    return varbinds[0][1]


# ─── Transporte ──────────────────────────────────────────────────────────────

# Cache da versão SNMP por IP:  {"192.168.1.1": 0}  →  0=v1, 1=v2c
# Limitado a 500 entradas (FIFO) para não crescer sem limite.
_snmp_version_cache: dict = {}
_CACHE_MAX = 500
# snmp_get* é chamado de várias threads em paralelo (poller/scanner).
_cache_lock = threading.Lock()

# Tempo que esperamos só pela resposta v2c antes de também tentar v1
# (impressora v1-only não responde a pacote v2c).
_V2C_GRACE = 0.8

_MAX_RECV = 65535


def _cache_set(ip, version):
    with _cache_lock:
        if ip not in _snmp_version_cache and len(_snmp_version_cache) >= _CACHE_MAX:
            _snmp_version_cache.pop(next(iter(_snmp_version_cache)))
        _snmp_version_cache[ip] = version


def _new_request_id():
    return random.randint(1, 0x7FFFFFFF)


def _wait_reply(sock, ip, port, expected, deadline):
    """
    Espera até `deadline` por uma resposta válida.
    expected: {request_id: versão}. Descarta pacotes de outro IP/porta ou com
    request-id desconhecido (respostas atrasadas de tentativas antigas).
    Devolve (versão, err_status, err_index, varbinds) ou None (timeout).
    """
    while True:
        restante = deadline - time.monotonic()
        if restante <= 0:
            return None
        sock.settimeout(restante)
        try:
            data, addr = sock.recvfrom(_MAX_RECV)
        except (socket.timeout, BlockingIOError):
            return None
        except OSError:
            return None
        if addr[0] != ip or addr[1] != port:
            continue
        msg = _parse_message(data)
        if not msg:
            continue
        rid, err_status, err_index, varbinds = msg
        if rid not in expected:
            continue
        return expected[rid], err_status, err_index, varbinds


def _transact(ip, community, oids, version, timeout, port):
    """
    Uma ida e volta SNMP. version: 1 (v2c), 0 (v1) ou None (descobrir).
    Devolve (versão_usada, err_status, err_index, varbinds) ou None em timeout.
    Na descoberta, o pacote v1 só é enviado se o v2c não responder em _V2C_GRACE
    — assim uma impressora offline custa UM timeout, não dois.
    """
    af = socket.AF_INET6 if ":" in ip else socket.AF_INET
    try:
        with socket.socket(af, socket.SOCK_DGRAM) as sock:
            deadline = time.monotonic() + timeout
            expected = {}

            def enviar(ver):
                rid = _new_request_id()
                expected[rid] = ver
                sock.sendto(_build_get(community, oids, ver, rid), (ip, port))

            if version is not None:
                enviar(version)
                return _wait_reply(sock, ip, port, expected, deadline)

            # Descoberta: v2c primeiro; v1 só se o v2c ficar mudo.
            enviar(1)
            # o v1 precisa sobrar tempo: com timeouts curtos a espera pelo v2c encolhe
            grace = min(_V2C_GRACE, timeout * 0.4)
            res = _wait_reply(sock, ip, port, expected, time.monotonic() + grace)
            if res is not None:
                return res
            enviar(0)
            return _wait_reply(sock, ip, port, expected, deadline)
    except OSError:
        return None


class Respostas(dict):
    """{oid: valor|None} + `.respondeu`: True se o host respondeu ALGUMA coisa ao SNMP
    (mesmo com erro ou valores vazios). False = ficou mudo (offline / SNMP desligado)."""
    respondeu = False


def _normalizar(valor):
    return None if valor in _NO_SUCH else valor


def _get_chunk(ip, community, oids, timeout, port, retries):
    """
    Consulta um grupo de OIDs. Devolve ({oid: valor|None}, respondeu).
    Trata: timeout (retry), tooBig (divide o pacote), noSuchName em SNMPv1
    (remove o OID culpado e repete com os demais).
    `respondeu` = False só quando o host ficou mudo (offline/SNMP desligado).
    """
    resultado = {oid: None for oid in oids}
    pendentes = list(oids)
    tentativas_erro = 0
    respondeu = False

    while pendentes:
        with _cache_lock:
            versao = _snmp_version_cache.get(ip)

        res = None
        for _ in range(retries + 1):
            res = _transact(ip, community, pendentes, versao, timeout, port)
            if res is not None:
                break
        if res is None:
            return resultado, respondeu  # sem resposta: o que faltar fica None

        respondeu = True
        ver, err_status, err_index, varbinds = res
        if versao is None:
            _cache_set(ip, ver)

        if err_status == 0:
            por_oid = {oid.strip("."): _normalizar(v) for oid, v in varbinds}
            for oid in pendentes:
                resultado[oid] = por_oid.get(oid.strip("."))
            # Fallback por posição (alguns agentes devolvem OID em forma diferente)
            if len(varbinds) == len(pendentes):
                for oid, (_o, v) in zip(pendentes, varbinds):
                    if resultado[oid] is None:
                        resultado[oid] = _normalizar(v)
            return resultado, respondeu

        # noSuchName (2) com o índice do OID culpado: remove só ele e repete com os demais.
        if err_status == 2 and 1 <= err_index <= len(pendentes):
            tentativas_erro += 1
            if tentativas_erro > 16:
                return resultado, respondeu
            pendentes.pop(err_index - 1)   # OID inexistente: fica None
            if not pendentes:
                return resultado, respondeu
            continue

        # Qualquer outro erro — tooBig (1), genErr (5), ou noSuchName SEM índice válido (a Ricoh
        # SP 3710SF responde "erro 2, índice 0" quando falta UM OID, ex.: nº de série): divide o
        # pacote ao meio até isolar o culpado, em vez de perder TODOS os valores. Um OID sozinho
        # com erro fica None.
        if len(pendentes) > 1:
            meio = len(pendentes) // 2
            r1, _ = _get_chunk(ip, community, pendentes[:meio], timeout, port, retries)
            r2, _ = _get_chunk(ip, community, pendentes[meio:], timeout, port, retries)
            resultado.update(r1)
            resultado.update(r2)
            return resultado, True

        return resultado, respondeu  # um OID só e com erro: fica None

    return resultado, respondeu


def snmp_get_many(ip, community, oids, timeout=2, port=161, retries=1, chunk_size=12):
    """
    GET de vários OIDs com o mínimo de pacotes.
    Devolve {oid: valor}; valor é None se o OID não existe ou não houve resposta.
    retries = tentativas EXTRAS após um timeout (0 = tenta uma vez só).
    """
    oids = list(dict.fromkeys(oids))  # sem duplicados, mantém a ordem
    resultado = Respostas()
    for i in range(0, len(oids), chunk_size):
        parte = oids[i:i + chunk_size]
        parcial, respondeu = _get_chunk(ip, community, parte, timeout, port, retries)
        resultado.update(parcial)
        if respondeu:
            resultado.respondeu = True
        # Host mudo: não gasta mais timeouts nos blocos seguintes.
        if not respondeu:
            for oid in oids[i + chunk_size:]:
                resultado[oid] = None
            break
    return resultado


def snmp_get(ip, community, oid, timeout=2, port=161, retries=1):
    """GET de um OID. Devolve o valor ou None (inexistente/sem resposta)."""
    return snmp_get_many(ip, community, [oid], timeout=timeout, port=port, retries=retries)[oid]


def snmp_get_int(ip, community, oid, timeout=3):
    val = snmp_get(ip, community, oid, timeout)
    if val is None:
        return None
    try:
        return int(val)
    except (TypeError, ValueError):
        return None


def snmp_get_str(ip, community, oid, timeout=3):
    val = snmp_get(ip, community, oid, timeout)
    if val is None:
        return None
    return str(val).strip()

"""
config.py — Configurações globais, OIDs SNMP e constantes
"""
import os

# ── Caminhos ──────────────────────────────────────────
BASE_DIR  = os.path.dirname(os.path.abspath(__file__))
DB_PATH   = os.path.join(BASE_DIR, "data", "impressoras.db")

# ── Servidor ──────────────────────────────────────────
HOST      = "0.0.0.0"
PORT      = 5000
# WORKERS e TIMEOUT do Gunicorn são definidos direto no Dockerfile (CMD).
# Se precisar mudar, edite lá — estas constantes não eram lidas por ninguém.

# ── SNMP ──────────────────────────────────────────────
SNMP_TIMEOUT      = 3
SNMP_MAX_WORKERS  = 15

# ── Varredura em segundo plano (modules/poller.py) ────
# A cada quantos segundos o servidor varre as impressoras sozinho. O painel só
# LÊ o último resultado — abre instantâneo e o histórico/alertas funcionam
# mesmo sem ninguém com a página aberta. Mude com a variável POLL_INTERVAL.
POLL_INTERVAL_SEGUNDOS = max(30, int(os.environ.get("POLL_INTERVAL", "180")))
# Botão "atualizar" (forcar=1): se o último resultado tem menos que isso, reaproveita.
FORCAR_MIN_SEGUNDOS = 10
# Histórico: grava uma leitura só quando o nível/status MUDA, ou no mínimo a cada
# N minutos (assim o banco não cresce 288 linhas/dia por impressora).
# 0 = grava toda varredura (comportamento antigo).
HISTORICO_INTERVALO_MIN = max(0, int(os.environ.get("HISTORICO_INTERVALO_MIN", "60")))
# Retenção do histórico, em dias.
HISTORICO_RETENCAO_DIAS = 90

# OIDs padrão Printer MIB (RFC 3805)
OID_SYS_NAME    = "1.3.6.1.2.1.1.5.0"
OID_SYS_DESCR   = "1.3.6.1.2.1.1.1.0"
OID_SERIAL      = "1.3.6.1.2.1.43.5.1.1.17.1"
OID_MAC         = "1.3.6.1.2.1.2.2.1.6.1"
OID_MAC_ALT     = ["1.3.6.1.2.1.2.2.1.6.2", "1.3.6.1.2.1.2.2.1.6.3"]   # outras interfaces, se a 1 vier vazia
# Onde as impressoras costumam informar o MODELO (por ordem de preferência)
OID_HR_DEVICE_DESCR = "1.3.6.1.2.1.25.3.2.1.3.1"      # HOST-RESOURCES: "EPSON L3250 Series"
# Contadores separados por função (confirmados com diagnostico_contadores.py em impressoras reais).
# Cada função soma os OIDs listados (ex.: simples + duplex). Relatórios/fax o painel calcula pelo que sobra do total.
_BROTHER = "1.3.6.1.4.1.2435.2.3.9.4.2.1.5.5.52.21.1.3."
CONTADORES_DETALHE = {
    "ricoh":   {"impressao": ["1.3.6.1.4.1.367.3.2.1.2.19.2.0"],
                "copias":    ["1.3.6.1.4.1.367.3.2.1.2.19.4.0"]},
    "brother": {"impressao": [_BROTHER + "1"],
                "copias":    [_BROTHER + "2"]},
    # Epson L6490: o total de páginas inclui as cópias, então impressão = total (P&B + cor) menos as cópias.
    "epson":   {"impressao": ["1.3.6.1.4.1.1248.1.2.2.27.1.1.3.1.1", "1.3.6.1.4.1.1248.1.2.2.27.1.1.4.1.1"],
                "copias":    ["1.3.6.1.4.1.1248.1.4.2.18.1.1.2.3.52", "1.3.6.1.4.1.1248.1.4.2.18.1.1.2.3.57"],
                "descontar_copias": True},
}
OID_CONTADOR        = "1.3.6.1.2.1.43.10.2.1.4.1.1"     # prtMarkerLifeCount: páginas impressas na vida da impressora
OID_PRT_NAME        = "1.3.6.1.2.1.43.5.1.1.16.1"     # Printer MIB: prtGeneralPrinterName
OID_SUPPLY_DESC = "1.3.6.1.2.1.43.11.1.1.6.1"
OID_SUPPLY_MAX  = "1.3.6.1.2.1.43.11.1.1.8.1"
OID_SUPPLY_CURR = "1.3.6.1.2.1.43.11.1.1.9.1"

# OIDs Brother
OID_BROTHER_TONER_PCT = "1.3.6.1.4.1.2435.2.3.9.4.2.1.5.5.10.0"
OID_BROTHER_TONER_STS = "1.3.6.1.4.1.2435.2.3.9.4.2.1.5.5.8.0"
OID_BROTHER_TONER_ALT = "1.3.6.1.4.1.2435.2.4.3.1.3.0"

# OIDs Ricoh SP
OID_RICOH_SERIAL      = "1.3.6.1.4.1.367.3.2.1.2.1.4.0"      # nº de série no ramo proprietário (o padrão 43.5.1.1.17 vem vazio)
OID_RICOH_TONER_CURR  = "1.3.6.1.4.1.367.3.2.1.2.24.1.1.5.1"
OID_RICOH_TONER_MAX   = "1.3.6.1.4.1.367.3.2.1.2.24.1.1.6.1"
OID_RICOH_TONER_CURR2 = "1.3.6.1.4.1.367.3.2.1.2.19.1.1.5.1"
OID_RICOH_TONER_MAX2  = "1.3.6.1.4.1.367.3.2.1.2.19.1.1.6.1"

# OIDs Epson
OID_EPSON_INK_CURR = "1.3.6.1.4.1.1248.1.2.2.1.1.1.4.1"
OID_EPSON_INK_MAX  = "1.3.6.1.4.1.1248.1.2.2.1.1.1.5.1"

IGNORE_WORDS = ["drum", "cilindro", "fus", "imaging unit", "transfer", "maintenance", "roller", "waste"]

COR_TINTA = {
    "black":   {"label": "Preto",   "hex": "#222222"},
    "k":       {"label": "Preto",   "hex": "#222222"},
    "cyan":    {"label": "Ciano",   "hex": "#00aadd"},
    "c":       {"label": "Ciano",   "hex": "#00aadd"},
    "magenta": {"label": "Magenta", "hex": "#dd0077"},
    "m":       {"label": "Magenta", "hex": "#dd0077"},
    "yellow":  {"label": "Amarelo", "hex": "#ddaa00"},
    "y":       {"label": "Amarelo", "hex": "#ddaa00"},
}

# ── Autenticação ──────────────────────────────────────
# Os usuários ficam no banco (tabela "usuarios", gerenciada pela tela de Usuários).
# ADMIN_PASSWORD_HASH só é usada UMA vez: se o banco ainda não tem nenhum usuário, ela vira
# o administrador inicial (nome em ADMIN_USER, padrão "admin"). Depois disso pode até sair do .env.
# Gere com: python3 generate_password_hash.py
ADMIN_PASSWORD_HASH = os.environ.get("ADMIN_PASSWORD_HASH") or None
ADMIN_USER = (os.environ.get("ADMIN_USER") or "admin").strip().lower()

# ── SECRET_KEY persistida em arquivo ─────────────────
# FIX BUG 1: SECRET_KEY deve ser a mesma entre todos os workers Gunicorn.
# Gera uma vez e salva em disco. Na próxima inicialização, reutiliza a mesma.
def _get_or_create_secret_key():
    key_file = os.path.join(BASE_DIR, "data", ".secret_key")
    # Prioridade 1: variável de ambiente
    env_key = os.environ.get("SECRET_KEY", "")
    if env_key:
        return env_key
    # Prioridade 2: arquivo persistido
    os.makedirs(os.path.dirname(key_file), exist_ok=True)
    if os.path.exists(key_file):
        with open(key_file, "r") as f:
            key = f.read().strip()
            if key:
                return key
    # Gera nova chave e persiste
    import secrets
    key = secrets.token_hex(32)
    with open(key_file, "w") as f:
        f.write(key)
    return key

SECRET_KEY = _get_or_create_secret_key()

# Tempo de expiração da sessão (minutos). Telas de TV ficam logadas por esse tempo: aumente
# (ex.: SESSION_LIFETIME_MINUTES=1440) se a TV precisa ficar o dia todo sem pedir login.
SESSION_LIFETIME_MINUTES = max(5, int(os.environ.get("SESSION_LIFETIME_MINUTES", "120")))

# Por trecho do nome do modelo (quando o fabricante cai no "padrão"). A HP LaserJet MFP M432 (firmware Samsung) tem a tabela
# 236.11.5.11.53.11.2.1.7.1.* ao vivo (testado: +3 impressas e +2 cópias apareceram na hora). A página soma pares de colunas
# (simples A + B, duplex A + B): impressão = 3+4+7+8, cópias = 11+12+15+16.
# A Samsung M4070FR NÃO entra: nela essa tabela só atualiza quando a página web da impressora é aberta.
_TABELA_USO = "1.3.6.1.4.1.236.11.5.11.53.11.2.1.7.1."
CONTADORES_POR_MODELO = {
    "m432": {"impressao": [_TABELA_USO + n for n in ("3", "4", "7", "8")],
             "copias":    [_TABELA_USO + n for n in ("11", "12", "15", "16")]},
}

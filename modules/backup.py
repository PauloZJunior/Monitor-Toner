"""
modules/backup.py — Backup automático do banco SQLite.

Usa a API de backup do próprio SQLite (copia o banco com consistência mesmo
com o painel gravando) e guarda uma cópia compactada por dia em data/backups/.
Os mais antigos que BACKUP_RETENCAO_DIAS são apagados.

Variáveis de ambiente:
  BACKUP_ATIVO          1 (padrão) liga, 0 desliga
  BACKUP_RETENCAO_DIAS  quantos dias guardar (padrão 7)

IMPORTANTE: o backup cobre o banco (impressoras, histórico, configuração de
alertas). As chaves em data/.vault_key e data/.secret_key NÃO entram nele —
guarde uma cópia delas à parte, senão a senha de e-mail salva não se recupera.
"""
import glob
import gzip
import logging
import os
import shutil
import sqlite3
import time
from datetime import datetime

import config

logger = logging.getLogger("monitor_toner.backup")

PREFIXO = "impressoras-"
SUFIXO  = ".db.gz"


def _ativo():
    return os.environ.get("BACKUP_ATIVO", "1") != "0"


def _retencao_dias():
    try:
        return max(1, int(os.environ.get("BACKUP_RETENCAO_DIAS", "7")))
    except ValueError:
        return 7


def pasta_backups():
    return os.path.join(os.path.dirname(config.DB_PATH), "backups")


def listar_backups():
    """Backups existentes, do mais novo para o mais antigo."""
    return sorted(glob.glob(os.path.join(pasta_backups(), PREFIXO + "*" + SUFIXO)), reverse=True)


def fazer_backup():
    """Cria o backup de agora e apaga os vencidos. Devolve o caminho criado."""
    pasta = pasta_backups()
    os.makedirs(pasta, exist_ok=True)
    nome = f"{PREFIXO}{datetime.now():%Y%m%d-%H%M%S}{SUFIXO}"
    destino = os.path.join(pasta, nome)
    tmp_db  = destino + ".tmp"
    origem = sqlite3.connect(config.DB_PATH)
    try:
        dst = sqlite3.connect(tmp_db)
        try:
            origem.backup(dst)           # cópia consistente, sem travar o painel
        finally:
            dst.close()
    finally:
        origem.close()
    try:
        with open(tmp_db, "rb") as f_in, gzip.open(destino + ".tmp.gz", "wb", compresslevel=6) as f_out:
            shutil.copyfileobj(f_in, f_out)
        os.replace(destino + ".tmp.gz", destino)
    finally:
        for t in (tmp_db, destino + ".tmp.gz"):
            if os.path.exists(t):
                os.remove(t)
    removidos = _aplicar_retencao()
    logger.info(f"Backup criado: {nome} ({os.path.getsize(destino) // 1024} KB); removidos antigos: {removidos}")
    return destino


def _aplicar_retencao():
    limite = time.time() - _retencao_dias() * 86400
    n = 0
    for arq in listar_backups():
        try:
            if os.path.getmtime(arq) < limite:
                os.remove(arq)
                n += 1
        except OSError:
            pass
    return n


def precisa_de_backup(intervalo_seg=86400):
    """True se não há backup ou o mais recente tem mais de `intervalo_seg`."""
    if not _ativo():
        return False
    arqs = listar_backups()
    if not arqs:
        return True
    try:
        return (time.time() - os.path.getmtime(arqs[0])) >= intervalo_seg
    except OSError:
        return True


def backup_se_necessario():
    """Chamado pelo poller a cada ciclo; só faz algo se passou 1 dia do último."""
    if not precisa_de_backup():
        return None
    try:
        return fazer_backup()
    except Exception as e:
        logger.error(f"Falha no backup do banco: {e}")
        return None

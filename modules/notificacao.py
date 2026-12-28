"""
modules/notificacao.py — Envio de notificações (e-mail e webhook)
Suporta: SMTP, Microsoft Teams, Slack, webhook genérico
Criptografia: Fernet (simétrica) para senhas
"""
import smtplib
import json
import logging
import os
import ipaddress
import socket
from concurrent.futures import ThreadPoolExecutor
from html import escape
import urllib.request
import urllib.error
from urllib.parse import urlparse
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from cryptography.fernet import Fernet, InvalidToken
from database import (
    get_config_notificacao, alerta_ja_enviado,
    registrar_alerta_enviado, limpar_alertas_resolvidos,
    limpar_alertas_resolvidos_lote, limpar_alertas_outros_niveis,
)

logger = logging.getLogger("monitor_toner.notificacao")


class PasswordVault:
    """Criptografa/descriptografa senhas usando Fernet (simétrico)"""
    
    def __init__(self, key_path: str = None):
        if key_path is None:
            key_path = os.path.join(os.path.dirname(__file__), "..", "data", ".vault_key")
        self.key_path = key_path
        self._ensure_key()
    
    def _ensure_key(self):
        """Gera e persiste chave mestra se não existir"""
        os.makedirs(os.path.dirname(self.key_path), exist_ok=True)
        
        if os.path.exists(self.key_path):
            with open(self.key_path, 'rb') as f:
                key = f.read()
        else:
            key = Fernet.generate_key()
            with open(self.key_path, 'wb') as f:
                f.write(key)
            # Protege permissões (apenas dono lê)
            try:
                os.chmod(self.key_path, 0o600)
            except OSError:
                pass  # Windows não suporta chmod
        
        self._cipher = Fernet(key)
    
    def encrypt(self, plaintext: str) -> str:
        """Encrypta texto em base64"""
        if not plaintext:
            return ""
        return self._cipher.encrypt(plaintext.encode()).decode()
    
    def decrypt(self, ciphertext: str) -> str:
        """Decrypta texto, retorna plaintext ou string vazia se inválido"""
        if not ciphertext:
            return ""
        try:
            return self._cipher.decrypt(ciphertext.encode()).decode()
        except (InvalidToken, Exception):
            # Token inválido ou corrompido
            return ""


# Instância global
_vault = PasswordVault()


def _obfuscar_senha(senha: str) -> str:
    """Criptografa senha com Fernet (seguro)"""
    return _vault.encrypt(senha)


def _deobfuscar_senha(token: str) -> str:
    """Descriptografa senha (seguro)"""
    return _vault.decrypt(token)

NIVEL_EMOJI = {
    "critico": "🔴",
    "baixo":   "🟠",
    "medio":   "🟡",
}
NIVEL_LABEL = {
    "critico": "CRÍTICO",
    "baixo":   "BAIXO",
    "medio":   "MÉDIO",
}


def _montar_mensagem(impressora, percentual):
    """Monta texto da notificação."""
    emoji = NIVEL_EMOJI.get(impressora.get("cor_status",""), "⚠️")
    nivel = NIVEL_LABEL.get(impressora.get("cor_status",""), "ALERTA")
    nome  = impressora.get("nome","")
    ip    = impressora.get("ip","")
    departamento = impressora.get("departamento","") or ""
    modelo= impressora.get("modelo","") or ""
    pct   = f"{percentual}%" if percentual is not None else "desconhecido"

    titulo  = f"{emoji} Toner {nivel} — {nome}"
    detalhe = (
        f"Impressora: {nome}\n"
        f"IP: {ip}\n"
        f"Modelo: {modelo}\n"
        f"Departamento: {departamento}\n"
        f"Nível de toner: {pct}\n"
        f"Status: {nivel}"
    )
    return titulo, detalhe


def _enviar_email(cfg, titulo, detalhe, impressora, percentual):
    """Envia notificação por e-mail via SMTP."""
    destinos_raw = cfg.get("email_destinos","").strip()
    if not destinos_raw:
        return False, "Nenhum destinatário configurado"

    destinos = [d.strip() for d in destinos_raw.replace(";",",").split(",") if d.strip()]
    usuario  = cfg.get("email_usuario","").strip()
    senha    = cfg.get("email_senha","").strip()
    smtp     = cfg.get("email_smtp","").strip()
    porta    = int(cfg.get("email_porta", 587))
    usar_tls = cfg.get("email_tls","1") == "1"

    if not smtp or not usuario or not senha:
        return False, "Configurações SMTP incompletas"

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = titulo
        msg["From"]    = usuario
        msg["To"]      = ", ".join(destinos)

        # Parte texto
        texto = detalhe
        # Parte HTML
        pct_val  = impressora.get("percentual", 0) or 0
        cor_barra = "#ff2d55" if pct_val <= 10 else "#ff8c00" if pct_val <= 25 else "#f0c040"
        html_body = f"""
        <div style="font-family:Arial,sans-serif;max-width:480px;margin:0 auto">
          <div style="background:#0f1217;padding:1.2rem 1.5rem;border-radius:8px 8px 0 0">
            <h2 style="color:#fff;margin:0;font-size:1.1rem">{escape(titulo)}</h2>
          </div>
          <div style="background:#f5f7fa;padding:1.2rem 1.5rem;border-radius:0 0 8px 8px;border:1px solid #dde">
            <table style="width:100%;border-collapse:collapse">
              <tr><td style="padding:.4rem 0;color:#555;width:40%">Impressora</td><td style="font-weight:600">{escape(str(impressora.get('nome','')))}</td></tr>
              <tr><td style="padding:.4rem 0;color:#555">IP</td><td style="font-family:monospace">{escape(str(impressora.get('ip','')))}</td></tr>
              <tr><td style="padding:.4rem 0;color:#555">Modelo</td><td>{escape(str(impressora.get('modelo','') or '—'))}</td></tr>
              <tr><td style="padding:.4rem 0;color:#555">Departamento</td><td>{escape(str(impressora.get('departamento','') or '—'))}</td></tr>
              <tr><td style="padding:.4rem 0;color:#555">Nível</td>
                  <td><div style="background:#ddd;border-radius:4px;height:12px;width:100%;margin-top:4px">
                    <div style="background:{cor_barra};width:{pct_val}%;height:100%;border-radius:4px"></div>
                  </div><span style="font-size:.85rem;color:{cor_barra};font-weight:700">{pct_val}%</span></td></tr>
            </table>
          </div>
          <p style="font-size:.75rem;color:#aaa;margin-top:.5rem;text-align:center">Monitor de Toner</p>
        </div>"""

        msg.attach(MIMEText(texto, "plain", "utf-8"))
        msg.attach(MIMEText(html_body, "html", "utf-8"))

        senha_real = _deobfuscar_senha(senha)
        # `with` fecha a conexão mesmo se o login/envio falhar (antes vazava).
        if usar_tls:
            with smtplib.SMTP(smtp, porta, timeout=10) as server:
                server.starttls()
                server.login(usuario, senha_real)
                server.sendmail(usuario, destinos, msg.as_string())
        else:
            with smtplib.SMTP_SSL(smtp, porta, timeout=10) as server:
                server.login(usuario, senha_real)
                server.sendmail(usuario, destinos, msg.as_string())
        return True, f"E-mail enviado para {len(destinos)} destinatário(s)"

    except Exception as e:
        return False, str(e)


def url_webhook_valida(url):
    """Só http/https com host. Bloqueia file://, ftp:// etc. (urllib aceita todos)."""
    try:
        u = urlparse((url or "").strip())
        return u.scheme in ("http", "https") and bool(u.netloc)
    except ValueError:
        return False


# Quem configura o webhook é o administrador, mas a URL é aberta pelo SERVIDOR (que enxerga a rede
# interna e, em nuvem, o serviço de metadados). Por isso o destino não pode ser o próprio servidor
# nem endereço de link-local (169.254.x.x, onde ficam as credenciais da nuvem).
# Redes privadas (192.168.x, 10.x…) continuam liberadas: Zabbix, n8n etc. costumam estar nelas.
# WEBHOOK_BLOQUEAR_REDE_PRIVADA=true bloqueia também as privadas.
def _bloquear_privadas():
    return os.environ.get("WEBHOOK_BLOQUEAR_REDE_PRIVADA", "").lower() in ("1", "true", "yes")


def _motivo_ip_proibido(ip):
    ip = ipaddress.ip_address(ip)
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    if ip.is_loopback or ip.is_unspecified:
        return "o próprio servidor (localhost)"
    if ip.is_link_local:
        return "endereço de link-local (serviço de metadados da nuvem)"
    if ip.is_multicast or ip.is_reserved:
        return "endereço reservado"
    if _bloquear_privadas() and ip.is_private:
        return "rede privada (bloqueada por WEBHOOK_BLOQUEAR_REDE_PRIVADA)"
    return None


def webhook_destino_proibido(url):
    """
    Motivo pelo qual a URL não pode ser usada, ou None se pode (ou se o nome não pôde ser resolvido
    agora: ele é conferido de novo no momento do envio).
    """
    try:
        u = urlparse((url or "").strip())
        host = u.hostname
        porta = u.port or (443 if u.scheme == "https" else 80)
    except ValueError:
        return "URL inválida"
    if not host:
        return "URL inválida"
    try:
        enderecos = {i[4][0].split("%")[0] for i in socket.getaddrinfo(host, porta, proto=socket.IPPROTO_TCP)}
    except (socket.gaierror, UnicodeError, OSError):
        return None
    for ip in enderecos:
        motivo = _motivo_ip_proibido(ip)
        if motivo:
            return f"destino não permitido: {motivo}"
    return None


class _SemRedirecionamento(urllib.request.HTTPRedirectHandler):
    """Um webhook que responde 302 poderia mandar o servidor para um endereço interno."""
    def redirect_request(self, *a, **k):
        return None


def _enviar_webhook(cfg, titulo, detalhe, impressora, percentual):
    """Envia notificação via webhook (Teams, Slack ou genérico)."""
    url  = cfg.get("webhook_url","").strip()
    tipo = cfg.get("webhook_tipo","generic")

    if not url:
        return False, "URL do webhook não configurada"
    if not url_webhook_valida(url):
        return False, "URL do webhook inválida — use http:// ou https://"
    proibido = webhook_destino_proibido(url)
    if proibido:
        return False, f"URL do webhook recusada: {proibido}"

    pct_val   = impressora.get("percentual", 0) or 0
    cor_status = impressora.get("cor_status","")
    cor_hex   = "#ff2d55" if cor_status=="critico" else "#ff8c00" if cor_status=="baixo" else "#f0c040"

    try:
        if tipo == "teams":
            payload = {
                "@type": "MessageCard",
                "@context": "http://schema.org/extensions",
                "themeColor": cor_hex.replace("#",""),
                "summary": titulo,
                "sections": [{
                    "activityTitle": titulo,
                    "facts": [
                        {"name": "Impressora", "value": impressora.get("nome","")},
                        {"name": "IP",         "value": impressora.get("ip","")},
                        {"name": "Modelo",     "value": impressora.get("modelo","") or "—"},
                        {"name": "Departamento", "value": impressora.get("departamento","") or "—"},
                        {"name": "Nível",      "value": f"{pct_val}%"},
                    ]
                }]
            }
        elif tipo == "slack":
            payload = {
                "text": titulo,
                "attachments": [{
                    "color": cor_hex,
                    "fields": [
                        {"title": "Impressora", "value": impressora.get("nome",""),  "short": True},
                        {"title": "IP",         "value": impressora.get("ip",""),    "short": True},
                        {"title": "Modelo",     "value": impressora.get("modelo","") or "—", "short": True},
                        {"title": "Nível",      "value": f"{pct_val}%",              "short": True},
                    ]
                }]
            }
        else:  # generic
            payload = {
                "titulo":     titulo,
                "mensagem":   detalhe,
                "impressora": impressora.get("nome",""),
                "ip":         impressora.get("ip",""),
                "nivel":      pct_val,
                "status":     cor_status,
            }

        data = json.dumps(payload).encode("utf-8")
        req  = urllib.request.Request(
            url, data=data,
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        with urllib.request.build_opener(_SemRedirecionamento).open(req, timeout=10) as resp:
            return True, f"Webhook enviado (HTTP {resp.status})"

    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code}: {e.reason}"
    except socket.timeout:
        return False, "Timeout ao conectar ao webhook (10s)"
    except Exception as e:
        return False, str(e)


def processar_notificacoes(impressora, percentual, cfg=None, limpar=True):
    """
    Verifica se deve enviar notificação para uma impressora.
    cfg: configuração já carregada (evita reler do banco a cada impressora).
    limpar: se False, o chamador já limpou os alertas resolvidos em lote.
    """
    if not impressora.get("id"):
        return

    if cfg is None:
        cfg = get_config_notificacao()
    cor_status   = impressora.get("cor_status","")
    imp_id       = impressora["id"]
    nivel_config = cfg.get("nivel_alerta","critico")
    try:
        intervalo = int(cfg.get("intervalo_horas", 0) or 0)
    except (TypeError, ValueError):
        intervalo = 0          # 0 = avisa uma vez por nível (não repete)

    # Impressora voltou ao normal — limpa alertas enviados
    if cor_status in ("ok", "offline", "sem_dados"):
        if limpar:
            limpar_alertas_resolvidos(imp_id)
        return

    # Define se deve alertar baseado no nível configurado
    deve_alertar = (
        (nivel_config == "medio"   and cor_status in ("critico","baixo","medio")) or
        (nivel_config == "baixo"   and cor_status in ("critico","baixo")) or
        (nivel_config == "critico" and cor_status == "critico")
    )
    if not deve_alertar:
        return

    # Evita spam: com intervalo 0 avisa uma única vez por nível; com N horas, repete a cada N
    if alerta_ja_enviado(imp_id, cor_status, intervalo):
        return

    titulo, detalhe = _montar_mensagem(impressora, percentual)
    resultados      = []

    if cfg.get("email_ativo","0") == "1":
        ok, msg = _enviar_email(cfg, titulo, detalhe, impressora, percentual)
        resultados.append(("email", ok, msg))

    if cfg.get("webhook_ativo","0") == "1":
        ok, msg = _enviar_webhook(cfg, titulo, detalhe, impressora, percentual)
        resultados.append(("webhook", ok, msg))

    for canal, ok, msg in resultados:
        if not ok:
            logger.warning(f"Alerta '{impressora.get('nome')}' via {canal} falhou: {msg}")

    # Só marca como enviado se ALGUM canal teve sucesso — antes, um SMTP fora do
    # ar "queimava" o alerta e ele ficava calado pelo intervalo inteiro.
    if any(ok for _canal, ok, _msg in resultados):
        registrar_alerta_enviado(imp_id, cor_status)

    return resultados


def processar_lote(resultados):
    """
    Processa os alertas de uma varredura inteira: lê a configuração UMA vez e
    limpa os alertas resolvidos com UM DELETE. Pensado para rodar em segundo
    plano (ver agendar_notificacoes).
    """
    cfg = get_config_notificacao()
    resolvidos = [r["id"] for r in resultados
                  if r.get("id") and r.get("cor_status") in ("ok", "offline", "sem_dados")]
    limpar_alertas_resolvidos_lote(resolvidos)
    # Mudou de nível (ex.: crítico → baixo)? O aviso do nível anterior deixa de valer.
    limpar_alertas_outros_niveis(
        [(r["id"], r["cor_status"]) for r in resultados
         if r.get("id") and r.get("cor_status") in ("critico", "baixo", "medio")])
    for r in resultados:
        if r.get("percentual") is None:
            continue
        try:
            processar_notificacoes(r, r["percentual"], cfg=cfg, limpar=False)
        except Exception as e:
            logger.error(f"Erro ao processar alerta de {r.get('nome')}: {e}")


# E-mail/webhook podem demorar (timeout de 10 s cada): rodam numa thread à parte
# para não atrasar a varredura nem a resposta do painel. 1 worker = envios em fila.
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="alertas")


def agendar_notificacoes(resultados):
    """Enfileira o processamento de alertas e retorna imediatamente."""
    _executor.submit(_seguro, processar_lote, resultados)


def _seguro(fn, *a):
    try:
        fn(*a)
    except Exception as e:
        logger.error(f"Falha no processamento de notificações: {e}")


def testar_email(cfg):
    """Testa as configurações de e-mail enviando uma mensagem de teste."""
    imp_fake = {"nome":"Impressora Teste","ip":"192.168.0.1","modelo":"Teste","departamento":"TI","percentual":15,"cor_status":"baixo"}
    titulo   = "✅ Teste de Notificação — Monitor de Toner"
    detalhe  = "Este é um e-mail de teste do Monitor de Toner.\nSe recebeu, as configurações estão corretas!"
    return _enviar_email(cfg, titulo, detalhe, imp_fake, 15)


def testar_webhook(cfg):
    """Testa o webhook."""
    imp_fake = {"nome":"Impressora Teste","ip":"192.168.0.1","modelo":"Teste","departamento":"TI","percentual":15,"cor_status":"baixo"}
    titulo   = "✅ Teste de Webhook — Monitor de Toner"
    detalhe  = "Este é um teste do Monitor de Toner."
    return _enviar_webhook(cfg, titulo, detalhe, imp_fake, 15)

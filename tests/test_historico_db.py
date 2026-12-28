"""Histórico: gravação econômica, previsão, limpeza, conexões e alertas."""
from datetime import datetime, timedelta

import pytest

import database
from modules import historico, notificacao


@pytest.fixture
def db(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "t.db"))
    database.init_db()
    historico._ultimo.clear()
    imp = database.criar_impressora({"nome": "A", "ip": "10.0.0.1"})
    return imp


def leitura(horas_atras, pct):
    t = datetime.now() - timedelta(hours=horas_atras)
    return {"percentual": pct, "registrado_em": t.strftime("%Y-%m-%d %H:%M:%S")}


# ── previsão ──
def test_previsao_consumo_constante_lista_do_mais_novo_para_o_mais_antigo():
    # 80% → 50% em 10 dias (3 pontos/dia). Vem DESC, como do banco.
    pts = [leitura(24 * 10 - h, 80 - 30 * h / (24 * 10)) for h in range(0, 241, 8)]
    pts.reverse()
    dias = historico.calcular_previsao_fim(pts)
    assert dias is not None and 14 <= dias <= 16      # (50-5)/3 por dia = 15


def test_previsao_ignora_leituras_antes_da_troca_de_toner():
    antigo = [leitura(500 - h, 20 - h * 0.01) for h in range(0, 100, 10)]   # ~20% → 19%
    novo   = [leitura(100 - h, 100 - h * 0.5) for h in range(0, 100, 10)]   # troca: 100% e consumindo
    dias = historico.calcular_previsao_fim(list(reversed(antigo + novo)))
    assert dias == 4        # (55-5)/0.5 por hora = 100 h ≈ 4 dias, sem influência da leitura antiga


def test_previsao_sem_dados_suficientes_ou_sem_consumo():
    assert historico.calcular_previsao_fim([]) is None
    assert historico.calcular_previsao_fim([leitura(1, 50), leitura(0, 49)]) is None
    plano = [leitura(h, 70) for h in range(48, -1, -6)]
    assert historico.calcular_previsao_fim(plano) is None
    curto = [leitura(h, 70 - h) for h in (2, 1, 0)]   # só 2 h de dados
    assert historico.calcular_previsao_fim(curto) is None


# ── gravação econômica ──
def r(id_, pct, status="online"):
    return {"id": id_, "percentual": pct, "status": status, "tempo_resposta": 10}


def test_so_grava_quando_muda_ou_passa_o_intervalo(db, monkeypatch):
    monkeypatch.setattr(historico, "HISTORICO_INTERVALO_MIN", 60)
    assert historico.registrar_lote([r(db, 50)]) == 1
    assert historico.registrar_lote([r(db, 50)]) == 0          # igual: não grava
    assert historico.registrar_lote([r(db, 49)]) == 1          # mudou
    assert historico.registrar_lote([r(db, None, "offline")]) == 1   # status mudou
    # simula 61 min depois
    p, s, _ = historico._ultimo[db]
    historico._ultimo[db] = (p, s, datetime.now() - timedelta(minutes=61))
    assert historico.registrar_lote([r(db, None, "offline")]) == 1
    assert len(database.buscar_historico(db, dias=1)) == 4


def test_apos_reinicio_consulta_o_banco_uma_vez(db, monkeypatch):
    monkeypatch.setattr(historico, "HISTORICO_INTERVALO_MIN", 60)
    historico.registrar_lote([r(db, 50)])
    historico._ultimo.clear()                                   # "reiniciou"
    assert historico.registrar_lote([r(db, 50)]) == 0


def test_intervalo_zero_grava_sempre(db, monkeypatch):
    monkeypatch.setattr(historico, "HISTORICO_INTERVALO_MIN", 0)
    historico.registrar_lote([r(db, 50)]); historico.registrar_lote([r(db, 50)])
    assert len(database.buscar_historico(db, dias=1)) == 2


def test_sparklines_em_lote(db, monkeypatch):
    monkeypatch.setattr(historico, "HISTORICO_INTERVALO_MIN", 0)
    for p in (90, 80, 70):
        historico.registrar_lote([r(db, p)])
    assert historico.obter_sparklines([db])[db] == [90, 80, 70]
    assert historico.obter_historico_card(db) == [90, 80, 70]


# ── banco ──
def test_conexao_fecha_ao_sair_do_with(db):
    import sqlite3
    with database.get_conn() as conn:
        conn.execute("SELECT 1")
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1")


def test_excluir_impressora_apaga_historico_em_cascata(db, monkeypatch):
    monkeypatch.setattr(historico, "HISTORICO_INTERVALO_MIN", 0)
    historico.registrar_lote([r(db, 50)])
    database.excluir_impressora(db)
    with database.get_conn() as c:
        assert c.execute("SELECT COUNT(*) FROM historico").fetchone()[0] == 0


def test_limpeza_remove_antigos(db):
    with database.get_conn() as c:
        c.execute("INSERT INTO historico (impressora_id, percentual, status, registrado_em) "
                  "VALUES (?, 10, 'online', datetime('now','-100 days','localtime'))", (db,))
        c.commit()
    historico.salvar_historico_lote([(db, 60, "online", 5)])
    assert database.limpar_historico_antigo(dias=90) == 1
    assert len(database.buscar_historico(db, dias=1)) == 1


# ── notificações ──
class _FakeSMTP:
    enviados = []
    def __init__(self, *a, **k): pass
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def starttls(self): pass
    def login(self, *a): pass
    def sendmail(self, de, para, msg): _FakeSMTP.enviados.append(msg)


def test_email_escapa_html(monkeypatch):
    monkeypatch.setattr(notificacao.smtplib, "SMTP", _FakeSMTP)
    monkeypatch.setattr(notificacao, "_deobfuscar_senha", lambda s: "x")
    cfg = {"email_destinos": "a@b.c", "email_usuario": "u@b.c", "email_senha": "tok",
           "email_smtp": "smtp.x", "email_porta": "587", "email_tls": "1"}
    imp = {"nome": "<script>alert(1)</script>", "ip": "1.1.1.1", "modelo": "m", "departamento": "s",
           "percentual": 5, "cor_status": "critico"}
    ok, _ = notificacao._enviar_email(cfg, "t", "d", imp, 5)
    assert ok
    corpo = _FakeSMTP.enviados[-1]
    import email
    html = email.message_from_string(corpo).get_payload()[1].get_payload(decode=True).decode()
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_alerta_so_e_marcado_se_algum_canal_enviou(db, monkeypatch):
    cfg = {"nivel_alerta": "critico", "intervalo_horas": "4", "email_ativo": "0",
           "webhook_ativo": "1"}
    imp = {"id": db, "nome": "A", "ip": "10.0.0.1", "cor_status": "critico", "percentual": 3}

    monkeypatch.setattr(notificacao, "_enviar_webhook", lambda *a: (False, "HTTP 500"))
    notificacao.processar_notificacoes(imp, 3, cfg=cfg)
    assert not database.alerta_ja_enviado(db, "critico", 4)      # falhou: tenta de novo na próxima

    monkeypatch.setattr(notificacao, "_enviar_webhook", lambda *a: (True, "ok"))
    notificacao.processar_notificacoes(imp, 3, cfg=cfg)
    assert database.alerta_ja_enviado(db, "critico", 4)
    # e não reenvia dentro do intervalo
    chamadas = []
    monkeypatch.setattr(notificacao, "_enviar_webhook", lambda *a: chamadas.append(1) or (True, "ok"))
    notificacao.processar_notificacoes(imp, 3, cfg=cfg)
    assert chamadas == []

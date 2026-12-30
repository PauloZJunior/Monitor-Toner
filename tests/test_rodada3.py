"""Rodada 3: alerta sem repetição, backup, /metrics, cache dos estáticos, init seguro."""
import gzip
import os
import re
import sqlite3
import time
from pathlib import Path

import pytest

import config
import database
from modules import backup, metricas, notificacao

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def db(monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "t.db"))
    database.init_db()
    return database.criar_impressora({"nome": "A", "ip": "10.0.0.1"})


# ───────────── alerta sem repetição ─────────────
def _imp(id_, status, pct):
    return {"id": id_, "nome": "A", "ip": "10.0.0.1", "cor_status": status, "percentual": pct}




def test_aviso_unico_enquanto_nao_resolve(db, monkeypatch):
    cfg = {"nivel_alerta": "critico", "intervalo_horas": "0", "webhook_ativo": "1"}
    envios = []
    monkeypatch.setattr(notificacao, "_enviar_webhook", lambda *a: envios.append(1) or (True, "ok"))
    for _ in range(5):                                   # 5 varreduras seguidas, ainda crítica
        notificacao.processar_notificacoes(_imp(db, "critico", 3), 3, cfg=cfg)
    assert len(envios) == 1


def test_avisa_de_novo_depois_que_resolve(db, monkeypatch):
    cfg = {"nivel_alerta": "critico", "intervalo_horas": "0", "webhook_ativo": "1"}
    envios = []
    monkeypatch.setattr(notificacao, "_enviar_webhook", lambda *a: envios.append(1) or (True, "ok"))
    monkeypatch.setattr(notificacao, "get_config_notificacao", lambda: cfg)
    notificacao.processar_lote([_imp(db, "critico", 3)])
    notificacao.processar_lote([_imp(db, "critico", 3)])
    assert len(envios) == 1
    notificacao.processar_lote([_imp(db, "ok", 100)])    # trocou o toner
    notificacao.processar_lote([_imp(db, "critico", 4)])
    assert len(envios) == 2


def test_piorar_gera_novo_aviso_e_voltar_a_critico_tambem(db, monkeypatch):
    cfg = {"nivel_alerta": "baixo", "intervalo_horas": "0", "webhook_ativo": "1"}
    envios = []
    monkeypatch.setattr(notificacao, "_enviar_webhook", lambda *a: envios.append(a[3]["cor_status"]) or (True, "ok"))
    monkeypatch.setattr(notificacao, "get_config_notificacao", lambda: cfg)
    for st, pct in [("baixo", 20), ("baixo", 19), ("critico", 8), ("critico", 7),
                    ("baixo", 12), ("critico", 6)]:      # crítico → baixo → crítico de novo
        notificacao.processar_lote([_imp(db, st, pct)])
    assert envios == ["baixo", "critico", "baixo", "critico"]


def test_com_intervalo_em_horas_ainda_repete(db, monkeypatch):
    cfg = {"nivel_alerta": "critico", "intervalo_horas": "4", "webhook_ativo": "1"}
    envios = []
    monkeypatch.setattr(notificacao, "_enviar_webhook", lambda *a: envios.append(1) or (True, "ok"))
    notificacao.processar_notificacoes(_imp(db, "critico", 3), 3, cfg=cfg)
    notificacao.processar_notificacoes(_imp(db, "critico", 3), 3, cfg=cfg)
    assert len(envios) == 1                                # dentro das 4 h
    with database.get_conn() as c:                         # envelhece o aviso em 5 h
        c.execute("UPDATE alertas_enviados SET enviado_em=datetime('now','-5 hours','localtime')")
        c.commit()
    notificacao.processar_notificacoes(_imp(db, "critico", 3), 3, cfg=cfg)
    assert len(envios) == 2


def test_configuracao_padrao_nao_repete(db):
    assert database.get_config_notificacao()["intervalo_horas"] == "0"


# ───────────── backup ─────────────
def test_backup_cria_copia_valida_e_aplica_retencao(db, monkeypatch):
    database.criar_impressora({"nome": "B", "ip": "10.0.0.2"})
    caminho = backup.fazer_backup()
    assert caminho.endswith(".db.gz") and os.path.exists(caminho)
    restaurado = os.path.join(os.path.dirname(caminho), "restaurado.db")
    with gzip.open(caminho, "rb") as f, open(restaurado, "wb") as out:
        out.write(f.read())
    n = sqlite3.connect(restaurado).execute("SELECT COUNT(*) FROM impressoras").fetchone()[0]
    assert n == 2
    # sobra de arquivos temporários = nenhuma
    assert not [x for x in os.listdir(os.path.dirname(caminho)) if x.endswith(".tmp") or ".tmp." in x]

    antigo = os.path.join(os.path.dirname(caminho), "impressoras-20200101-000000.db.gz")
    open(antigo, "wb").close()
    os.utime(antigo, (time.time() - 30 * 86400,) * 2)
    monkeypatch.setenv("BACKUP_RETENCAO_DIAS", "7")
    backup.fazer_backup()
    assert not os.path.exists(antigo)


def test_backup_so_quando_passou_um_dia(db, monkeypatch):
    assert backup.precisa_de_backup() is True            # nunca houve
    caminho = backup.fazer_backup()
    assert backup.precisa_de_backup() is False
    os.utime(caminho, (time.time() - 90000,) * 2)
    assert backup.precisa_de_backup() is True
    monkeypatch.setenv("BACKUP_ATIVO", "0")
    assert backup.precisa_de_backup() is False


# ───────────── /metrics ─────────────
@pytest.fixture
def app_cli(monkeypatch):
    os.environ.setdefault("MONITOR_POLLER", "0")
    import app as app_mod
    return app_mod.app.test_client(), app_mod


def test_metrics_exige_credencial(app_cli, monkeypatch):
    cli, _ = app_cli
    monkeypatch.delenv("METRICS_TOKEN", raising=False)
    assert cli.get("/metrics").status_code == 401
    monkeypatch.setenv("METRICS_TOKEN", "segredo123")
    assert cli.get("/metrics").status_code == 401
    assert cli.get("/metrics", headers={"Authorization": "Bearer errado"}).status_code == 401
    assert cli.get("/metrics", headers={"Authorization": "Bearer ção"}).status_code == 401   # não-ASCII não derruba
    r = cli.get("/metrics", headers={"Authorization": "Bearer segredo123"})
    assert r.status_code == 200 and "monitor_toner_poller_ativo" in r.get_data(as_text=True)


def test_metrics_conteudo_e_escape_de_rotulos():
    payload = {"resumo": {"total": 2, "online": 1, "offline": 1, "criticas": 1, "baixas": 0},
               "impressoras": [
                   {"nome": 'Sala "A"\\x', "ip": "1.1.1.1", "percentual": 7, "status": "online", "cor_status": "critico"},
                   {"nome": "B", "ip": "1.1.1.2", "percentual": None, "status": "offline", "cor_status": "offline"}]}
    txt = metricas.gerar({"payload": payload, "ts": time.time(), "duracao": 2.0, "erros": 0, "poller_vivo": True})
    assert 'monitor_toner_impressoras{situacao="critico"} 1' in txt
    assert 'impressora="Sala \\"A\\"\\\\x",ip="1.1.1.1"} 7' in txt
    assert 'monitor_toner_nivel_percentual{impressora="B"' not in txt        # sem leitura = sem linha
    assert 'monitor_toner_online{impressora="B",ip="1.1.1.2"} 0' in txt
    assert txt.endswith("\n")


def test_metrics_sem_varredura_ainda_nao_quebra():
    txt = metricas.gerar({"payload": None, "ts": 0.0, "duracao": 0.0, "erros": 0, "poller_vivo": False})
    assert "monitor_toner_poller_ativo 0" in txt


# ───────────── cache dos estáticos / sem CDN ─────────────
def test_index_tem_versao_nos_estaticos_e_nao_usa_cdn(app_cli):
    cli, _ = app_cli
    r = cli.get("/")
    html = r.get_data(as_text=True)
    assert r.headers["Cache-Control"] == "no-cache"
    refs = re.findall(r'(?:src|href)="(/static/[^"]+)"', html)
    assert refs and all(re.search(r"\?v=[0-9a-f]{10}$", x) for x in refs), refs
    assert "cdnjs" not in html and "googleapis" not in html
    assert "/static/vendor/chart.umd.min.js?v=" in html
    csp = r.headers["Content-Security-Policy"]
    assert "cdnjs" not in csp and "googleapis" not in csp and "gstatic" not in csp


def test_estaticos_com_versao_sao_imutaveis_e_existem(app_cli):
    cli, _ = app_cli
    html = cli.get("/").get_data(as_text=True)
    for ref in set(re.findall(r'(?:src|href)="(/static/[^"]+)"', html)):
        r = cli.get(ref)
        assert r.status_code == 200, ref
        assert "immutable" in r.headers["Cache-Control"], ref
    r = cli.get("/static/fonts/Barlow-Regular.woff")
    assert r.status_code == 200 and "max-age=2592000" in r.headers["Cache-Control"]


def test_fontes_do_css_existem():
    css = open(os.path.join(RAIZ, "static", "css", "fonts.css"), encoding="utf-8").read()
    for rel in re.findall(r"url\('\.\./([^']+)'\)", css):
        assert os.path.exists(os.path.join(RAIZ, "static", rel)), rel


def test_chartjs_local_e_valido():
    js = open(os.path.join(RAIZ, "static", "vendor", "chart.umd.min.js"), encoding="utf-8").read()
    assert "Chart.js v4.4.0" in js[:200]


# ───────────── importação do JSON legado só em banco vazio ─────────────
def test_json_legado_nao_recria_impressoras_apagadas(app_cli, monkeypatch, tmp_path):
    _, app_mod = app_cli
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "x.db"))
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "x.db"))
    json_path = os.path.join(os.path.dirname(app_mod.__file__), "impressoras.json")
    existia = os.path.exists(json_path)
    if not existia:
        open(json_path, "w", encoding="utf-8").write('[{"nome":"Exemplo","ip":"9.9.9.9"}]')
    try:
        # banco já em uso (1 impressora): não importa nada do JSON
        database.init_db()
        database.criar_impressora({"nome": "Minha", "ip": "10.1.1.1"})
        app_mod.inicializar()
        assert [i["ip"] for i in database.listar_impressoras(apenas_ativas=False)] == ["10.1.1.1"]
    finally:
        if not existia and os.path.exists(json_path):
            os.remove(json_path)
        if os.path.exists(json_path + ".migrado"):
            os.remove(json_path + ".migrado")


def test_csp_nao_permite_script_inline():
    import app as app_mod
    r = app_mod.app.test_client().get("/healthz")
    csp = r.headers["Content-Security-Policy"]
    script = [d for d in csp.split(";") if d.strip().startswith("script-src")][0]
    assert "'unsafe-inline'" not in script and "'self'" in script


def test_grafico_do_toner_mostra_a_dica_em_qualquer_ponto_da_area():
    js = (Path(__file__).resolve().parent.parent / "static" / "js" / "historico.js").read_text(encoding="utf-8")
    assert "intersect:false" in js.replace(" ", "") and "mode:'index'" in js.replace(" ", "")

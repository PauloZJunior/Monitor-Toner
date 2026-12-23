"""
Testa scripts/auto-update.sh (deploy no servidor) com um repositório git de verdade e um
`docker` falso: confere que atualiza, que volta atrás se o container não ficar saudável
ou se o build falhar, e que não faz nada quando já está na versão certa.
"""
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "auto-update.sh"

pytestmark = pytest.mark.skipif(
    sys.platform == "win32" or not shutil.which("bash") or not shutil.which("git") or not shutil.which("flock"),
    reason="precisa de bash, git e flock (Linux)",
)

# `docker` falso: registra as chamadas e se comporta conforme variáveis de ambiente.
DOCKER_FALSO = r"""#!/usr/bin/env bash
echo "docker $*" >> "$FAKE_LOG"
case "$1" in
  inspect)
    # saudável só se o commit em uso (arquivo VERSAO do repositório) NÃO estiver em RUINS
    v=$(cat "$DEPLOY_DIR/VERSAO" 2>/dev/null)
    case " $RUINS " in *" $v "*) echo unhealthy;; *) echo healthy;; esac ;;
  compose)
    if [ "$2" = "up" ]; then
      v=$(cat "$DEPLOY_DIR/VERSAO" 2>/dev/null)
      case " $BUILD_RUIM " in *" $v "*) exit 1;; esac
    fi ;;
esac
exit 0
"""


def _git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                          env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                               "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}).stdout.strip()


@pytest.fixture
def ambiente(tmp_path):
    origem, deploy, bin_ = tmp_path / "origem.git", tmp_path / "deploy", tmp_path / "bin"
    trabalho = tmp_path / "trabalho"
    _git(tmp_path, "init", "--bare", "-b", "main", str(origem))
    _git(tmp_path, "clone", str(origem), str(trabalho))

    def commit(versao):
        (trabalho / "VERSAO").write_text(versao)
        _git(trabalho, "add", "-A")
        _git(trabalho, "commit", "-m", versao)
        _git(trabalho, "push", "origin", "HEAD:main")
        return _git(trabalho, "rev-parse", "HEAD")

    v1 = commit("v1")
    _git(tmp_path, "clone", str(origem), str(deploy))   # o "servidor" já está na v1
    bin_.mkdir()
    docker = bin_ / "docker"
    docker.write_text(DOCKER_FALSO)
    docker.chmod(docker.stat().st_mode | stat.S_IEXEC)
    log = tmp_path / "docker.log"
    log.write_text("")

    def rodar(sha=None, ruins="", build_ruim="", forcar="0"):
        env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "DEPLOY_DIR": str(deploy),
               "FAKE_LOG": str(log), "RUINS": ruins, "BUILD_RUIM": build_ruim, "FORCAR": forcar,
               "ESPERA_TENTATIVAS": "2", "ESPERA_INTERVALO": "0", "TMPDIR": str(tmp_path)}
        if sha:
            env["DEPLOY_SHA"] = sha
        return subprocess.run(["bash", str(SCRIPT)], env=env, capture_output=True, text=True)

    class A: pass
    a = A()
    a.commit, a.rodar, a.deploy, a.v1, a.log = commit, rodar, deploy, v1, log
    a.head = lambda: _git(deploy, "rev-parse", "HEAD")
    return a


def test_atualiza_para_o_commit_aprovado(ambiente):
    v2 = ambiente.commit("v2")
    r = ambiente.rodar(sha=v2)
    assert r.returncode == 0, r.stdout + r.stderr
    assert ambiente.head() == v2
    assert "compose up -d --build" in ambiente.log.read_text()


def test_sobe_o_commit_aprovado_e_nao_um_mais_novo(ambiente):
    v2 = ambiente.commit("v2")
    ambiente.commit("v3")                       # chegou depois dos testes: não pode subir
    r = ambiente.rodar(sha=v2)
    assert r.returncode == 0 and ambiente.head() == v2


def test_volta_para_a_versao_anterior_se_nao_ficar_saudavel(ambiente):
    v2 = ambiente.commit("v2")
    r = ambiente.rodar(sha=v2, ruins="v2")
    assert r.returncode == 1
    assert ambiente.head() == ambiente.v1
    assert (ambiente.deploy / "VERSAO").read_text() == "v1"


def test_volta_para_a_versao_anterior_se_o_build_falhar(ambiente):
    v2 = ambiente.commit("v2")
    r = ambiente.rodar(sha=v2, build_ruim="v2")
    assert r.returncode == 1 and ambiente.head() == ambiente.v1


def test_sem_commit_novo_nao_faz_nada_exceto_se_forcado(ambiente):
    r = ambiente.rodar(sha=ambiente.v1)
    assert r.returncode == 0 and "nada a fazer" in r.stdout
    assert "compose up" not in ambiente.log.read_text()
    r = ambiente.rodar(sha=ambiente.v1, forcar="1")
    assert r.returncode == 0 and "compose up" in ambiente.log.read_text()

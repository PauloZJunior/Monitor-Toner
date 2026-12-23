"""Os arquivos do GitHub Actions precisam ser YAML válido: um erro aqui derruba o CI e o deploy inteiros."""
import glob
import os

import pytest

yaml = pytest.importorskip("yaml")
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.mark.parametrize("arquivo", glob.glob(os.path.join(RAIZ, ".github", "workflows", "*.yml")))
def test_workflow_e_yaml_valido_e_tem_jobs(arquivo):
    d = yaml.safe_load(open(arquivo, encoding="utf-8"))
    assert isinstance(d.get("jobs"), dict) and d["jobs"]
    for nome, job in d["jobs"].items():
        assert ("runs-on" in job and job.get("steps")) or "uses" in job, nome

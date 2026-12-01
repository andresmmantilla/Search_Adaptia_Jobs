"""P-21.28 (13.3): «Dependabot automático» solo fusiona parche o menor con las cinco suites de «Pruebas» en verde."""
from pathlib import Path
import re

import yaml

RAIZ = Path(__file__).resolve().parent.parent
FLUJOS = RAIZ / ".github" / "workflows"


def _flujo():
    texto = (FLUJOS / "dependabot_auto.yml").read_text(encoding="utf-8")
    return texto, yaml.safe_load(texto)


def test_espera_exactamente_las_suites_de_pruebas():
    """Si se renombra o se añade un trabajo en pruebas.yml, esta lista debe cambiar a la vez: si no, el flujo esperaría
    60 minutos a una suite que no existe (o fusionaría sin la nueva)."""
    texto, _ = _flujo()
    suites = set(re.search(r'SUITES="([^"]+)"', texto).group(1).split())
    trabajos = set(yaml.safe_load((FLUJOS / "pruebas.yml").read_text(encoding="utf-8"))["jobs"])
    assert suites == trabajos == {"auditoria", "panel", "pruebas", "pruebas-windows", "sql"}


def test_solo_dependabot_solo_parche_o_menor_y_mismo_commit():
    texto, datos = _flujo()
    trabajo = datos["jobs"]["fusionar"]
    assert "github.actor == 'dependabot[bot]'" in trabajo["if"]
    assert "github.event.pull_request.user.login == 'dependabot[bot]'" in trabajo["if"]
    assert datos["permissions"] == {"contents": "read"}  # la escritura, solo en este trabajo
    assert trabajo["permissions"] == {"contents": "write", "pull-requests": "write", "checks": "read", "actions": "write"}
    assert "gh workflow run pruebas.yml" in trabajo["steps"][1]["run"]  # lo fusionado vuelve a pasar por CI en main
    assert "workflow_dispatch" in yaml.safe_load((FLUJOS / "pruebas.yml").read_text(encoding="utf-8"))[True]
    meta = trabajo["steps"][0]["uses"]
    assert re.fullmatch(r"dependabot/fetch-metadata@[0-9a-f]{40}", meta)  # fijado por SHA
    guion = trabajo["steps"][1]["run"]
    assert "version-update:semver-patch|version-update:semver-minor) ;;" in guion
    assert "semver-major" not in guion  # las mayores caen en «*»: quedan abiertas
    assert '--match-head-commit "$SHA"' in guion and "--auto" not in guion
    assert "secrets." not in texto.replace("secrets.GITHUB_TOKEN", "")  # sin secretos nuevos

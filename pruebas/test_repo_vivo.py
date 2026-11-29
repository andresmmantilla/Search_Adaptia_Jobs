"""P-18.7: «Repo vivo». En un repositorio público GitHub apaga los horarios tras 60 días sin actividad; el flujo
repo-vivo.yml pone una marca de fecha si `main` lleva más de 20 días sin commits y el Reloj lo pide si pasan más de 25.
Reglas en buscador/arranque.py (`hace_falta_marca`, `toca_repo_vivo`, `marcar_revisado`)."""
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

from buscador import arranque, vigia

RAIZ = Path(__file__).resolve().parent.parent
AHORA = datetime(2026, 12, 15, 13, 47, tzinfo=timezone.utc)  # martes, 8:47 de Bogotá


def _hace(dias, horas=0):
    return (AHORA - timedelta(days=dias, hours=horas)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _corrida(horas_atras, estado="completed", conclusion="success", evento="workflow_dispatch", rama="main"):
    return {"databaseId": 1, "status": estado, "conclusion": conclusion if estado == "completed" else "",
            "createdAt": _hace(0, horas_atras), "event": evento, "headBranch": rama}


# ── Qué decide el flujo «Repo vivo» ──────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("dias,esperado", [(19, False), (20, False), (21, True), (45, True), (0, False)])
def test_la_marca_solo_hace_falta_con_mas_de_20_dias_sin_commit(dias, esperado):
    assert arranque.hace_falta_marca(_hace(dias), AHORA)[0] is esperado


def test_20_dias_y_una_hora_ya_cuenta_como_mas_de_20():
    assert arranque.hace_falta_marca(_hace(20, 1), AHORA)[0] is True


@pytest.mark.parametrize("fecha", ["", None, "ayer", "2026-13-45"])
def test_una_fecha_ilegible_pone_la_marca_por_prudencia(fecha):
    assert arranque.hace_falta_marca(fecha, AHORA)[0] is True


# ── Qué decide el Reloj ──────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("dias,esperado", [(24, False), (25, False), (26, True)])
def test_el_reloj_pide_repo_vivo_con_mas_de_25_dias_sin_commit(dias, esperado):
    assert arranque.toca_repo_vivo(_hace(dias), [], "main", AHORA)[0] is esperado


def test_el_reloj_pide_repo_vivo_como_mucho_una_vez_al_dia():
    viejo = _hace(30)
    assert arranque.toca_repo_vivo(viejo, [], "main", AHORA)[0] is True
    assert arranque.toca_repo_vivo(viejo, [_corrida(3)], "main", AHORA)[0] is False                     # ya corrió hoy
    assert arranque.toca_repo_vivo(viejo, [_corrida(1, "in_progress")], "main", AHORA)[0] is False      # en marcha
    assert arranque.toca_repo_vivo(viejo, [_corrida(1, "queued")], "main", AHORA)[0] is False           # en cola
    assert arranque.toca_repo_vivo(viejo, [_corrida(30)], "main", AHORA)[0] is True                     # la de ayer no
    assert arranque.toca_repo_vivo(viejo, [_corrida(3, conclusion="cancelled")], "main", AHORA)[0] is True


def test_una_fecha_sin_zona_horaria_se_toma_como_utc_y_no_rompe_el_reloj():
    assert arranque.toca_repo_vivo("2026-10-20T12:00:00", [], "main", AHORA)[0] is True
    assert arranque.hace_falta_marca("2026-12-14", AHORA)[0] is False


def test_el_reloj_no_pide_a_ciegas():
    assert arranque.toca_repo_vivo(_hace(30), None, "main", AHORA)[0] is False   # lista ilegible o flujo inexistente
    assert arranque.toca_repo_vivo("", [], "main", AHORA)[0] is False             # sin fecha del commit
    assert arranque.toca_repo_vivo(None, [], "main", AHORA)[0] is False


def test_linea_de_comandos_del_reloj_pide_repo_vivo(tmp_path, capsys):
    ahora = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)
    yo = {"databaseId": 50, "status": "in_progress", "conclusion": "", "event": "workflow_dispatch",
          "createdAt": (ahora - timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ"), "headBranch": "main"}
    for nombre in ("diarias", "capturas"):
        (tmp_path / f"{nombre}.json").write_text("[]", encoding="utf-8")
    (tmp_path / "relojes.json").write_text(json.dumps([yo]), encoding="utf-8")
    argv = ["--trabajo", str(tmp_path), "--reloj", str(tmp_path), "--yo", "50", "--rama", "main"]

    def salida(commit, lista):
        (tmp_path / "commit.txt").write_text(commit, encoding="utf-8")
        (tmp_path / "repovivo.json").write_text(lista, encoding="utf-8")
        arranque.main(argv, ahora=ahora)
        return dict(linea.split("=") for linea in capsys.readouterr().out.splitlines())["repo_vivo"]

    assert salida("2026-10-20T12:00:00Z", "[]") == "true"     # 38 días
    assert salida("2026-11-10T12:00:00Z", "[]") == "false"    # 17 días
    assert salida("2026-10-20T12:00:00Z", "null") == "false"  # no se pudo leer la lista
    (tmp_path / "commit.txt").unlink()
    (tmp_path / "repovivo.json").unlink()
    arranque.main(argv, ahora=ahora)                           # sin ninguno de los dos archivos
    assert "repo_vivo=false" in capsys.readouterr().out.splitlines()


# ── La marca ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_marcar_revisado_cambia_solo_esa_linea():
    texto = "# nota\nrevisado: 2026-11-28\n\ncaducidades:\n  - nombre: Algo\n    fecha: 2028-01-01\n"
    nuevo = arranque.marcar_revisado(texto, "2026-12-20")
    assert nuevo == texto.replace("revisado: 2026-11-28", "revisado: 2026-12-20")
    assert arranque.marcar_revisado("revisado: 2026-11-28\r\nx: 1\r\n", "2026-12-20") == "revisado: 2026-12-20\r\nx: 1\r\n"
    assert arranque.marcar_revisado("caducidades: []\n", "2026-12-20") is None            # sin la línea
    assert arranque.marcar_revisado("revisado: a\nrevisado: b\n", "2026-12-20") is None   # dos líneas


def test_linea_de_comandos_pone_la_marca_solo_si_hace_falta(tmp_path, capsys):
    ruta = tmp_path / "caducidades.yaml"
    original = (RAIZ / "datos" / "caducidades.yaml").read_text(encoding="utf-8")
    ruta.write_text(original, encoding="utf-8")
    arranque.main(["--repo-vivo", _hace(5), "--marcar", str(ruta)], ahora=AHORA)
    assert capsys.readouterr().out == "hace_falta=false\n" and ruta.read_text(encoding="utf-8") == original
    arranque.main(["--repo-vivo", _hace(40), "--marcar", str(ruta)], ahora=AHORA)
    assert capsys.readouterr().out == "hace_falta=true\n"
    nuevo = ruta.read_text(encoding="utf-8")
    assert nuevo == arranque.marcar_revisado(original, "2026-12-15") and nuevo != original
    assert yaml.safe_load(nuevo)["caducidades"] == yaml.safe_load(original)["caducidades"]
    ruta.write_text("caducidades: []\n", encoding="utf-8")                      # sin línea: error y no toca nada
    with pytest.raises(SystemExit):
        arranque.main(["--repo-vivo", _hace(40), "--marcar", str(ruta)], ahora=AHORA)
    assert ruta.read_text(encoding="utf-8") == "caducidades: []\n"


def test_mover_la_marca_no_oculta_ningun_aviso_de_caducidades():
    datos = yaml.safe_load((RAIZ / "datos" / "caducidades.yaml").read_text(encoding="utf-8"))
    hoy = datetime(2027, 1, 20).date()  # cerca de varias fechas: hay avisos de verdad
    antes = vigia.de_caducidades(datos, hoy)
    despues = vigia.de_caducidades(dict(datos, revisado="2099-01-01"), hoy)
    assert antes and [repr(a) for a in antes] == [repr(a) for a in despues]


# ── El flujo ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _flujo(nombre):
    return yaml.safe_load((RAIZ / ".github/workflows" / nombre).read_text(encoding="utf-8"))


def test_el_flujo_repo_vivo_tiene_permisos_minimos_y_no_usa_secretos():
    flujo = _flujo("repo-vivo.yml")
    assert flujo["permissions"] == {"contents": "read"}
    assert flujo["concurrency"] == {"group": "repo-vivo", "cancel-in-progress": False}
    disparos = flujo[True]  # PyYAML lee «on» como True
    assert set(disparos) == {"workflow_dispatch", "schedule"}
    prueba = disparos["workflow_dispatch"]["inputs"]["prueba"]
    assert prueba["type"] == "boolean" and prueba["default"] is False
    (cron,) = [h["cron"] for h in disparos["schedule"]]
    minuto, hora, dia, mes, semana = cron.split()
    assert (dia, mes, semana) == ("1,15", "*", "*")  # mensual: los días 1 y 15
    assert not 11 <= int(hora) <= 14  # lejos de la Bodega (11:30 a 14:30 UTC)
    assert list(flujo["jobs"]) == ["marca"]
    trabajo = flujo["jobs"]["marca"]
    assert trabajo["permissions"] == {"contents": "write"}
    assert trabajo["if"] == "github.ref == format('refs/heads/{0}', github.event.repository.default_branch) || inputs.prueba"
    texto = json.dumps(flujo)
    assert "secrets." not in texto and "SUPABASE" not in texto
    for paso in trabajo["steps"]:
        assert "${{" not in paso.get("run", "")  # ningún valor calculado dentro del guion


def test_el_flujo_repo_vivo_hace_un_commit_fijo_y_la_prueba_no_hace_push():
    pasos = _flujo("repo-vivo.yml")["jobs"]["marca"]["steps"]
    guion = next(p for p in pasos if "run" in p)["run"]
    assert "--repo-vivo" in guion and "--marcar datos/caducidades.yaml" in guion
    assert 'git config user.name "github-actions[bot]"' in guion
    assert "git add datos/caducidades.yaml" in guion and "git add -A" not in guion and "git add ." not in guion
    assert 'git commit -q -m "Repo vivo: marca de actividad (automático)"' in guion
    assert guion.index('"$PRUEBA" = "true"') < guion.index("git push")  # la prueba sale antes de cualquier push
    assert len(re.findall(r"git push", guion)) == 2  # el intento y el reintento tras rebase
    assert "--force" not in guion
    assert "gh " not in guion  # no pide otros flujos


def test_el_reloj_pide_repo_vivo_sin_permisos_nuevos():
    flujo = _flujo("reloj.yml")
    assert flujo["permissions"] == {"actions": "write", "contents": "read"}
    pasos = {p.get("name"): p for p in flujo["jobs"]["relevo"]["steps"]}
    decidir = pasos["Decidir qué toca"]["run"]
    assert "commit.txt" in decidir and "gh run list --workflow repo-vivo.yml" in decidir
    assert 'repovivo.json" || echo null' in decidir  # sin la lista (p. ej. el flujo aún no existe) no se pide
    pedir = pasos["Pedir «Repo vivo»"]
    assert pedir["if"] == "steps.decidir.outputs.repo_vivo == 'true'" and pedir["continue-on-error"] is True
    assert "gh workflow run repo-vivo.yml" in pedir["run"] and "::warning::" in pedir["run"]
    orden = [p.get("name") for p in flujo["jobs"]["relevo"]["steps"]]
    assert orden.index("Pedir el siguiente relevo") < orden.index("Pedir «Repo vivo»")  # primero la cadena


def test_el_vigia_sigue_avisando_y_dice_que_lo_normal_es_que_se_haga_solo():
    texto, paso = vigia.PLANTILLAS["commit"]
    assert "Normalmente esto se hace solo" in texto and "Repo vivo" in texto and "revisado" in paso
    assert (vigia.DIAS_SIN_COMMIT, vigia.DIAS_URGENTE_COMMIT) == (30, 50)
    doc = (RAIZ / "docs" / "SI_ALGO_FALLA.md").read_text(encoding="utf-8")
    assert "el flujo Repo vivo falló" in doc and "revisado:" in doc

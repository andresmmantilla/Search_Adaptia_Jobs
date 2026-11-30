"""P-21.15 (30 nov, decisión de Oscar): la SEGUNDA pasada del día (la que pide el Reloj y la de los horarios de las
8:30/9:30) busca solo para quienes siguen bajo su meta (`enfoque=faltantes`). Si nadie va bajo su meta, la Bodega no
busca. La primera, el reintento tras una avería y lo pedido a mano siguen como estaban."""
import json
import os
import shutil
import subprocess
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

from buscador import arranque

RAIZ = Path(__file__).resolve().parent.parent
OCHO_35 = datetime(2026, 11, 27, 13, 35, tzinfo=timezone.utc)  # 8:35 de Bogotá
HECHA = {"meta_cumplida": False, "registro_confirmado": True, "pendientes_supabase": 0, "pasadas": 1}
BASH = shutil.which("bash")


def _flujo(nombre):
    return yaml.safe_load((RAIZ / ".github/workflows" / nombre).read_text(encoding="utf-8"))


def _paso(flujo, trabajo, nombre=None, ident=None):
    return next(p for p in _flujo(flujo)["jobs"][trabajo]["steps"]
                if (nombre and p.get("name") == nombre) or (ident and p.get("id") == ident))


def _corrida(minutos_atras, estado="completed", conclusion="success", evento="workflow_dispatch", numero=1,
             ahora=OCHO_35):
    creada = (ahora - timedelta(minutes=minutos_atras)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"databaseId": numero, "status": estado, "conclusion": conclusion if estado == "completed" else "",
            "createdAt": creada, "event": evento, "headBranch": "main"}


def _salidas(texto):
    return dict(linea.split("=", 1) for linea in texto.splitlines())


# ── Qué enfoque lleva cada pasada ────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("horario, pasada, pedido, esperado", [
    ("30 13 * * *", "", "", "faltantes"),        # horario de la segunda (8:30)
    ("30 14 * * *", "", "", "faltantes"),        # su respaldo (9:30)
    ("30 11 * * *", "", "", "completo"),         # la primera sigue completa
    ("15 12 * * *", "", "", "completo"),
    ("", "segunda", "faltantes", "faltantes"),   # la segunda que pide el Reloj
    ("", "segunda", "completo", "faltantes"),    # siempre enfocada, aunque llegue el valor por defecto
    ("", "reintento", "completo", "completo"),   # el reintento tras una avería, como siempre
    ("", "manual", "completo", "completo"),      # «Buscar ahora» completa
    ("", "manual", "pedido", "pedido"),          # lo pedido manda
])
def test_enfoque_de_cada_pasada(horario, pasada, pedido, esperado):
    assert arranque.enfoque_de(horario, pasada, pedido) == esperado


def test_un_horario_o_una_pasada_desconocidos_siguen_siendo_un_error():
    with pytest.raises(ValueError):
        arranque.enfoque_de("1 2 * * *")
    with pytest.raises(ValueError):
        arranque.enfoque_de("", "otra")


def test_el_reloj_pide_la_segunda_con_faltantes_y_lo_demas_completo(tmp_path, capsys):
    (tmp_path / "metricas_entrega.json").write_text(json.dumps({"2026-11-27": HECHA}), encoding="utf-8")
    primera = _corrida(120, evento="schedule", numero=10)
    for nombre, lista in (("relojes", [_corrida(30, "in_progress", numero=50)]), ("diarias", [primera]),
                          ("capturas", [_corrida(70)])):
        (tmp_path / f"{nombre}.json").write_text(json.dumps(lista), encoding="utf-8")
    argv = ["--trabajo", str(tmp_path), "--reloj", str(tmp_path), "--yo", "50", "--rama", "main"]
    arranque.main(argv, ahora=OCHO_35)
    salidas = _salidas(capsys.readouterr().out)
    assert (salidas["diaria"], salidas["segunda"], salidas["enfoque"]) == ("true", "true", "faltantes")
    # Lo que bodega.yml decide al recibirla: trabaja, enfocada, y es la segunda.
    arranque.main(["--trabajo", str(tmp_path), "--horario", "", "--pasada", "segunda", "--enfoque", "faltantes"],
                  ahora=OCHO_35)
    assert _salidas(capsys.readouterr().out) == {"ejecutar": "true", "enfoque": "faltantes", "consultar_meta": "true",
                                                 "por_persona": "false"}
    # Sin la segunda (la primera de las 7:00), el enfoque sale completo.
    (tmp_path / "metricas_entrega.json").write_text("{}", encoding="utf-8")
    (tmp_path / "diarias.json").write_text("[]", encoding="utf-8")
    siete = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)
    (tmp_path / "relojes.json").write_text(json.dumps([_corrida(30, "in_progress", numero=50, ahora=siete)]),
                                           encoding="utf-8")
    arranque.main(argv, ahora=siete)
    salidas = _salidas(capsys.readouterr().out)
    assert (salidas["diaria"], salidas["segunda"], salidas["enfoque"]) == ("true", "false", "completo")


def test_consultar_meta_solo_en_una_segunda_que_trabaja(tmp_path, capsys):
    (tmp_path / "metricas_entrega.json").write_text(json.dumps({"2026-11-27": HECHA}), encoding="utf-8")
    for argv, esperado in ((["--horario", "", "--pasada", "segunda", "--enfoque", "completo"], "true"),
                           (["--horario", "", "--pasada", "manual", "--enfoque", "faltantes"], "false"),
                           (["--horario", "30 11 * * *", "--enfoque", ""], "false")):  # la primera ya no toca
        arranque.main(["--trabajo", str(tmp_path), *argv], ahora=OCHO_35)
        assert _salidas(capsys.readouterr().out)["consultar_meta"] == esperado
    (tmp_path / "metricas_entrega.json").write_text(json.dumps({"2026-11-27": dict(HECHA, meta_cumplida=True)}),
                                                    encoding="utf-8")
    # P-21.16: todos los cargos cumplieron, pero puede haber personas bajo su meta: trabaja y pregunta por persona.
    arranque.main(["--trabajo", str(tmp_path), "--horario", "", "--pasada", "segunda", "--enfoque", ""], ahora=OCHO_35)
    assert _salidas(capsys.readouterr().out) == {"ejecutar": "true", "enfoque": "faltantes", "consultar_meta": "true",
                                                 "por_persona": "true"}


def test_con_pendientes_en_supabase_la_segunda_corre_aunque_nadie_vaya_bajo(tmp_path, capsys):
    # La segunda también reintenta lo pendiente en Supabase: solo se salta si el registro de hoy quedó confirmado.
    for dia in (dict(HECHA, pendientes_supabase=3), dict(HECHA, registro_confirmado=False)):
        (tmp_path / "metricas_entrega.json").write_text(json.dumps({"2026-11-27": dia}), encoding="utf-8")
        arranque.main(["--trabajo", str(tmp_path), "--horario", "", "--pasada", "segunda", "--enfoque", ""],
                      ahora=OCHO_35)
        assert _salidas(capsys.readouterr().out) == {"ejecutar": "true", "enfoque": "faltantes",
                                                     "consultar_meta": "false", "por_persona": "false"}


def test_los_nombres_del_enfoque_son_los_del_panel():
    from panel import acciones
    assert arranque.ENFOQUE_SEGUNDA == acciones.ENFOQUE_FALTANTES
    assert arranque.ENFOQUE_COMPLETO == acciones.ENFOQUE_COMPLETO


def test_sin_enfoque_la_salida_del_horario_no_cambia(tmp_path, capsys):
    # Un bodega.yml anterior (la versión buena) llama sin --enfoque: solo lee ejecutar=…
    arranque.main(["--trabajo", str(tmp_path), "--horario", "", "--pasada", "manual"], ahora=OCHO_35)
    assert capsys.readouterr().out == "ejecutar=true\n"


# ── reloj.yml: lo que pide de verdad (con un `gh` falso) ─────────────────────────────────────────────────────────────
def _pedir_diaria(tmp_path, falla_todo=False, **env):
    """Corre el paso «Pedir la búsqueda diaria» con un `gh` falso que anota sus argumentos."""
    binario = tmp_path / "bin"
    binario.mkdir(exist_ok=True)
    anotado = tmp_path / "gh.txt"
    (binario / "gh").write_text(
        "#!/usr/bin/env bash\n"
        f'echo "$*" >> "{anotado.as_posix()}"\n'
        + ('exit 1\n' if falla_todo else '')
        + "exit 0\n", encoding="utf-8", newline="\n")
    (binario / "gh").chmod(0o755)
    salida = tmp_path / "salida.txt"
    salida.write_text("", encoding="utf-8")
    script = tmp_path / "paso.sh"
    script.write_text(_paso("reloj.yml", "relevo", "Pedir la búsqueda diaria")["run"], encoding="utf-8", newline="\n")
    variables = {"SEGUNDA": "false", "REINTENTO": "false", "ANTERIOR": "false", "ENFOQUE": "completo", **env}
    entorno = {**os.environ, "RAMA": "main", "GITHUB_OUTPUT": salida.as_posix(), **variables,
               "PATH": f"{binario}{os.pathsep}{os.environ['PATH']}"}
    r = subprocess.run([BASH, "-eo", "pipefail", script.as_posix()], env=entorno, capture_output=True, text=True,
                       encoding="utf-8", check=False)
    pedidos = anotado.read_text(encoding="utf-8").splitlines() if anotado.exists() else []
    return r, pedidos, salida.read_text(encoding="utf-8")


@pytest.mark.skipif(not BASH, reason="sin bash")
def test_reloj_pide_la_segunda_con_faltantes(tmp_path):
    r, pedidos, _ = _pedir_diaria(tmp_path, SEGUNDA="true", ENFOQUE="faltantes")
    assert r.returncode == 0, r.stderr
    assert pedidos == ["workflow run bodega.yml --ref main -f modo=diario -f prueba=false -f pasada=segunda "
                       "-f enfoque=faltantes"]


@pytest.mark.skipif(not BASH, reason="sin bash")
def test_reloj_primera_y_reintento_quedan_como_estaban(tmp_path):
    _, pedidos, _ = _pedir_diaria(tmp_path)
    assert pedidos == ["workflow run bodega.yml --ref main -f modo=diario -f prueba=false -f pasada=manual"]
    (tmp_path / "x").mkdir()
    _, pedidos, _ = _pedir_diaria(tmp_path / "x", ANTERIOR="true", REINTENTO="true")
    assert pedidos == ["workflow run bodega.yml --ref ultima-buena -f modo=diario -f prueba=false -f pasada=reintento"]


@pytest.mark.skipif(not BASH, reason="sin bash")
def test_reloj_segunda_con_la_version_anterior_tambien_enfocada_y_avisa_si_no_puede(tmp_path):
    _, pedidos, _ = _pedir_diaria(tmp_path, SEGUNDA="true", ANTERIOR="true", ENFOQUE="faltantes")
    assert pedidos == ["workflow run bodega.yml --ref ultima-buena -f modo=diario -f prueba=false -f pasada=segunda "
                       "-f enfoque=faltantes"]
    (tmp_path / "z").mkdir()
    r, _, salida = _pedir_diaria(tmp_path / "z", falla_todo=True, SEGUNDA="true", ENFOQUE="faltantes")
    assert r.returncode == 0 and "fallo=true" in salida and "::warning::" in r.stdout


# ── bodega.yml: «Decidir» no busca si nadie sigue bajo su meta ──────────────────────────────────────────────────────
def _decidir(tmp_path, decision, bajo, falla_bajo=False):
    """Corre el paso «Decidir si esta pasada hace falta» con un `python` falso: imprime `decision` para el arranque y
    `bajo` para `panel.ejecutor --faltan-hoy` (o falla)."""
    binario = tmp_path / "bin"
    binario.mkdir()
    llamadas = tmp_path / "python.txt"
    (binario / "python").write_text(
        "#!/usr/bin/env bash\n"
        f'echo "$*" >> "{llamadas.as_posix()}"\n'
        'case "$*" in\n'
        f'  *--faltan-hoy*) {"exit 1" if falla_bajo else f"echo {bajo!r}"};;\n'
        f'  *buscador.arranque*) printf "%s\\n" {" ".join(repr(x) for x in decision)};;\n'
        "esac\n", encoding="utf-8", newline="\n")
    (binario / "python").chmod(0o755)
    salida = tmp_path / "salida.txt"
    salida.write_text("", encoding="utf-8")
    script = tmp_path / "paso.sh"
    script.write_text(_paso("bodega.yml", "bodega", ident="decidir")["run"], encoding="utf-8", newline="\n")
    entorno = {**os.environ, "PASADA": "segunda", "ENFOQUE": "faltantes", "HORARIO": "", "GITHUB_OUTPUT":
               salida.as_posix(), "RUNNER_TEMP": tmp_path.as_posix(), "GITHUB_REF_NAME": "main",
               "PATH": f"{binario}{os.pathsep}{os.environ['PATH']}"}
    r = subprocess.run([BASH, "-eo", "pipefail", script.as_posix()], env=entorno, capture_output=True, text=True,
                       encoding="utf-8", check=False)
    assert r.returncode == 0, r.stderr
    return _salidas(salida.read_text(encoding="utf-8")), llamadas.read_text(encoding="utf-8")


SEGUNDA_SI = ["ejecutar=true", "enfoque=faltantes", "consultar_meta=true"]
POR_PERSONA = [*SEGUNDA_SI, "por_persona=true"]  # P-21.16: todos los cargos cumplieron


@pytest.mark.skipif(not BASH, reason="sin bash")
def test_segunda_sin_nadie_bajo_su_meta_no_busca(tmp_path):
    salidas, _ = _decidir(tmp_path, SEGUNDA_SI, "bajo_meta=0")
    assert salidas == {"ejecutar": "false", "enfoque": "faltantes", "consultar_meta": "true"}


@pytest.mark.skipif(not BASH, reason="sin bash")
@pytest.mark.parametrize("bajo, falla", [("bajo_meta=3", False), ("bajo_meta=?", False), ("", True)])
def test_segunda_con_alguien_bajo_o_sin_saberlo_busca(tmp_path, bajo, falla):
    salidas, _ = _decidir(tmp_path, SEGUNDA_SI, bajo, falla)
    assert salidas["ejecutar"] == "true" and salidas["enfoque"] == "faltantes"


@pytest.mark.skipif(not BASH, reason="sin bash")
@pytest.mark.parametrize("decision", [
    ["ejecutar=true", "enfoque=completo", "consultar_meta=false"],    # la primera o lo pedido a mano
    ["ejecutar=true", "enfoque=faltantes", "consultar_meta=false"],   # «Buscar ahora» con faltantes: como siempre
    ["ejecutar=false", "enfoque=faltantes", "consultar_meta=false"],  # una segunda que ya no toca
])
def test_lo_demas_no_consulta_supabase(tmp_path, decision):
    salidas, llamadas = _decidir(tmp_path, decision, "bajo_meta=0")
    assert "--faltan-hoy" not in llamadas and salidas == _salidas("\n".join(decision))


def test_bodega_usa_el_enfoque_decidido_y_marca_la_buena_solo_con_completo():
    decidir = _paso("bodega.yml", "bodega", ident="decidir")
    assert decidir["env"]["ENFOQUE"] == "${{ inputs.enfoque }}" and '--enfoque "$ENFOQUE"' in decidir["run"]
    assert set(decidir["env"]) >= {"SUPABASE_URL", "SUPABASE_SECRET_KEY"}
    buscar = _paso("bodega.yml", "bodega", "Buscar y limpiar")["run"]
    assert "--enfoque \"${{ steps.decidir.outputs.enfoque || 'completo' }}\"" in buscar
    marcar = _paso("bodega.yml", "bodega", "Marcar la última versión buena")["if"]
    assert "(steps.decidir.outputs.enfoque || 'completo') == 'completo'" in marcar


# ── panel/ejecutor.py: cuántos siguen bajo su meta ──────────────────────────────────────────────────────────────────
def _repo(ejecuciones, todos_en_meta):
    from panel.repositorio import RepositorioDemo

    class Repo(RepositorioDemo):
        def ejecuciones(self):
            return ejecuciones

        def asignaciones_por_perfil(self, ids):
            return Counter({(ids[0], str(p.id)): (10_000 if todos_en_meta else 0)
                            for p in self._perfiles()})

        def _perfiles(self):
            from panel.ejecutor import validar_version
            from panel.repositorio import hoy
            return validar_version(self.operativa(hoy())).perfiles_activos()
    return Repo()


def test_bajo_meta_hoy():
    from panel import ejecutor
    from panel.repositorio import hoy
    fila = [{"id": "e1", "fecha": hoy(), "estado": "completa", "resumen": {"revision_del_lote": 1}}]
    assert ejecutor.bajo_meta_hoy(_repo(fila, todos_en_meta=True)) == 0
    assert ejecutor.bajo_meta_hoy(_repo(fila, todos_en_meta=False)) > 0
    assert ejecutor.bajo_meta_hoy(_repo([], todos_en_meta=False)) is None  # hoy aún no hay lote: no se sabe


def test_faltan_hoy_por_linea_de_comandos_nunca_falla(monkeypatch, capsys):
    from panel import ejecutor

    def roto():
        raise RuntimeError("Supabase no responde")
    monkeypatch.setattr(ejecutor, "bajo_meta_hoy", roto)
    monkeypatch.setattr(sys, "argv", ["ejecutor", "--faltan-hoy"])
    ejecutor.main()
    assert capsys.readouterr().out.strip().splitlines()[-1] == "bajo_meta=?"
    monkeypatch.setattr(ejecutor, "bajo_meta_hoy", lambda: 0)
    ejecutor.main()
    assert capsys.readouterr().out.strip().splitlines()[-1] == "bajo_meta=0"


# ── Panel (18.1b): lo que pide el Reloj no es «pedida a mano» ──────────────────────────────────────────────────────
def test_la_segunda_del_reloj_no_sale_como_pedida_a_mano():
    from panel import acciones
    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    base = {"path": ".github/workflows/bodega.yml", "status": "completed", "conclusion": "cancelled",
            "head_branch": "main", "created_at": ahora, "event": "workflow_dispatch"}
    del_reloj = dict(base, triggering_actor={"login": "github-actions[bot]"})
    assert acciones.resumir([del_reloj], "main")["ultima_pedida"] is None
    a_mano = dict(base, triggering_actor={"login": "operador"})
    assert acciones.resumir([del_reloj, a_mano], "main")["ultima_pedida"]["estado"] == "cancelled"
    assert acciones.resumir([base], "main")["ultima_pedida"] is not None  # sin el dato, como antes

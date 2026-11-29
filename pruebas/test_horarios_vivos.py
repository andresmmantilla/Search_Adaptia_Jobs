"""P-18.8: «horarios vivos». GitHub no dice si el commit de «Repo vivo» cuenta como actividad; por eso el Reloj y el Vigía
leen el estado real de los flujos y reactivan los que GitHub apagó por inactividad (`disabled_inactivity`), nunca los
apagados a mano. Todo con respuestas falsas de la API: nada llama a GitHub."""
import json
import urllib.error
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from buscador import arranque, vigia

RAIZ = Path(__file__).resolve().parent.parent
AHORA = datetime(2026, 12, 15, 13, 47, tzinfo=timezone.utc)  # hora fija: nada depende de cuándo corre la CI
TOKEN = "token-ficticio-que-no-debe-salir"


def _flujos(**estados):
    """`gh workflow list --all --json path,state` con los estados dados (`bodega=…`, `reloj=…`); el resto, activos."""
    todos = {"bodega": "active", "incremental": "active", "reloj": "active", "respaldo": "active", "vigia": "active",
             "pruebas": "active"}
    todos.update(estados)
    return [{"path": f".github/workflows/{n}.yml", "state": e} for n, e in todos.items()]


class Habilitador:
    """`habilitar(archivo)` falso: guarda lo que se pidió y falla con los archivos de `fallan`."""

    def __init__(self, fallan=()):
        self.pedidos, self.fallan = [], set(fallan)

    def __call__(self, archivo):
        self.pedidos.append(archivo)
        if archivo in self.fallan:
            raise RuntimeError(f"detalle privado con {TOKEN}")


# ── La regla: solo `disabled_inactivity` se reactiva ─────────────────────────────────────────────────────────────────
def test_con_todo_activo_no_se_toca_nada():
    h = Habilitador()
    assert arranque.reactivar_flujos(_flujos(), "reloj.yml", h) == ([], [], [])
    assert h.pedidos == []


def test_apagado_por_inactividad_se_reactiva_y_deja_una_linea(capsys):
    h = Habilitador()
    resultado = arranque.reactivar_flujos(_flujos(bodega="disabled_inactivity", vigia="disabled_inactivity"),
                                          "reloj.yml", h)
    assert resultado == (["bodega.yml", "vigia.yml"], [], []) and h.pedidos == ["bodega.yml", "vigia.yml"]
    err = capsys.readouterr().err
    assert "Reactivado «bodega.yml»" in err and "Reactivado «vigia.yml»" in err


def test_apagado_a_mano_no_se_toca_y_avisa_si_es_clave():
    h = Habilitador()
    resultado = arranque.reactivar_flujos(_flujos(bodega="disabled_manually", pruebas="disabled_manually"),
                                          "reloj.yml", h)
    assert h.pedidos == []                                   # jamás se reactiva uno apagado por una persona
    assert resultado == ([], [], ["bodega.yml"])             # clave: avisa; «pruebas» no es clave: ni eso


@pytest.mark.parametrize("estado", ["disabled_manually", "disabled_fork", "deleted", None, "otro"])
def test_ningun_otro_estado_se_reactiva(estado):
    h = Habilitador()
    arranque.reactivar_flujos(_flujos(respaldo=estado), "reloj.yml", h)
    assert h.pedidos == []


def test_cada_uno_deja_fuera_a_su_propio_flujo():
    todos = _flujos(reloj="disabled_inactivity", vigia="disabled_inactivity")
    h = Habilitador()
    assert arranque.reactivar_flujos(todos, "reloj.yml", h)[0] == ["vigia.yml"]      # el Reloj reactiva al Vigía
    h = Habilitador()
    assert arranque.reactivar_flujos(todos, "vigia.yml", h)[0] == ["reloj.yml"]      # y el Vigía, al Reloj


def test_un_fallo_al_reactivar_se_cuenta_sin_cortar_los_demas_ni_copiar_el_error(capsys):
    h = Habilitador(fallan={"bodega.yml"})
    resultado = arranque.reactivar_flujos(_flujos(bodega="disabled_inactivity", respaldo="disabled_inactivity"),
                                          "reloj.yml", h)
    assert resultado == (["respaldo.yml"], ["bodega.yml"], []) and h.pedidos == ["bodega.yml", "respaldo.yml"]
    err = capsys.readouterr().err
    assert "::error::No se pudo reactivar «bodega.yml»" in err and "RuntimeError" in err and TOKEN not in err


def test_rutas_raras_o_ilegibles_se_ignoran():
    h = Habilitador()
    raros = [{"path": "dynamic/pages/pages-build-deployment", "state": "disabled_inactivity"},
             {"path": ".github/workflows/../../x.yml", "state": "disabled_inactivity"},
             {"path": ".github/workflows/a b.yml", "state": "disabled_inactivity"}, "texto", None, {"state": "x"}]
    assert arranque.reactivar_flujos(raros, "reloj.yml", h) == ([], [], []) and h.pedidos == []
    assert arranque.reactivar_flujos(None, "reloj.yml", h) == ([], [], [])


# ── La llamada a la API (respuestas falsas) ──────────────────────────────────────────────────────────────────────────
class RespuestaFalsa:
    def __init__(self, estado):
        self.status = estado

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_habilitar_flujo_hace_el_put_documentado_con_el_token_del_flujo():
    vistos = []

    def abrir(pedido, timeout=None):
        vistos.append(pedido)
        return RespuestaFalsa(204)

    arranque.habilitar_flujo("dueno/repo", TOKEN, "bodega.yml", abrir)
    (p,) = vistos
    assert p.get_method() == "PUT"
    assert p.full_url == "https://api.github.com/repos/dueno/repo/actions/workflows/bodega.yml/enable"
    assert p.get_header("Authorization") == f"Bearer {TOKEN}" and p.get_header("X-github-api-version") == "2022-11-28"


@pytest.mark.parametrize("repo,token,archivo", [("", TOKEN, "a.yml"), ("dueno/repo", "", "a.yml"),
                                                ("no es un repo", TOKEN, "a.yml"), ("dueno/repo", TOKEN, "../a")])
def test_habilitar_flujo_no_llama_sin_datos_validos(repo, token, archivo):
    def abrir(*a, **k):
        raise AssertionError("no debe llamar")
    with pytest.raises(arranque.ErrorReactivar):
        arranque.habilitar_flujo(repo, token, archivo, abrir)


def test_habilitar_flujo_error_http_solo_dice_el_estado():
    def abrir(pedido, timeout=None):
        raise urllib.error.HTTPError(pedido.full_url, 403, f"prohibido {TOKEN}", {}, None)
    with pytest.raises(arranque.ErrorReactivar) as e:
        arranque.habilitar_flujo("dueno/repo", TOKEN, "bodega.yml", abrir)
    assert str(e.value) == "HTTP 403"
    with pytest.raises(arranque.ErrorReactivar):
        arranque.habilitar_flujo("dueno/repo", TOKEN, "bodega.yml", lambda *a, **k: RespuestaFalsa(200))


# ── Línea de órdenes del Reloj ───────────────────────────────────────────────────────────────────────────────────────
def test_linea_de_comandos_reactiva_y_termina_en_rojo_solo_si_algo_falla(tmp_path, capsys):
    ruta = tmp_path / "flujos.json"
    ruta.write_text(json.dumps(_flujos(bodega="disabled_inactivity", respaldo="disabled_manually")), encoding="utf-8")
    h = Habilitador()
    arranque.main(["--reactivar", str(ruta), "--propio", "reloj.yml"], habilitar=h)
    salida = capsys.readouterr()
    assert salida.out.splitlines() == ["reactivados=bodega.yml", "fallidos="] and h.pedidos == ["bodega.yml"]
    assert "«respaldo.yml» está apagado y no se reactiva solo" in salida.err      # a mano: solo avisa
    with pytest.raises(SystemExit) as e:
        arranque.main(["--reactivar", str(ruta), "--propio", "reloj.yml"], habilitar=Habilitador(fallan={"bodega.yml"}))
    assert e.value.code == 1 and "fallidos=bodega.yml" in capsys.readouterr().out


def test_linea_de_comandos_sin_la_lista_no_hace_nada(tmp_path, capsys):
    h = Habilitador()
    arranque.main(["--reactivar", str(tmp_path / "no-existe.json"), "--propio", "reloj.yml"], habilitar=h)
    assert h.pedidos == [] and "No se pudo leer el estado de los flujos" in capsys.readouterr().err


# ── El Vigía ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _datos(tmp_path, flujos):
    datos = tmp_path / "datos"
    datos.mkdir()
    ok = {"databaseId": 1, "status": "completed", "conclusion": "success", "event": "workflow_dispatch",
          "headBranch": "main", "createdAt": (AHORA - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")}
    for clave in vigia.FLUJOS:
        (datos / f"corridas_{clave}.json").write_text(json.dumps([ok]), encoding="utf-8")
    (datos / "flujos.json").write_text(json.dumps(flujos), encoding="utf-8")
    (datos / "commit.txt").write_text((AHORA - timedelta(days=2)).isoformat(), encoding="utf-8")
    (datos / "publicado.txt").write_text("1000\n", encoding="utf-8")
    (datos / "rama.txt").write_text("main\n", encoding="utf-8")
    cad = tmp_path / "caducidades.yaml"
    cad.write_text(yaml.safe_dump({"revisado": "2026-12-14", "caducidades": []}), encoding="utf-8")
    return datos, cad


def _revisar(tmp_path, flujos, habilitar):
    datos, cad = _datos(tmp_path, flujos)
    return vigia.revisar(datos, AHORA, base=lambda: 1, storage=lambda: 1, caducidades=cad, habilitar=habilitar)[0]


def _codigos(avisos):
    return sorted((a.codigo, a.valores.get("flujo")) for a in avisos)


def test_vigia_activo_no_reactiva_ni_avisa(tmp_path):
    h = Habilitador()
    assert _revisar(tmp_path, _flujos(), h) == [] and h.pedidos == []


def test_vigia_apagado_por_inactividad_reactiva_y_ya_no_avisa(tmp_path):
    h = Habilitador()
    assert _revisar(tmp_path, _flujos(reloj="disabled_inactivity", bodega="disabled_inactivity"), h) == []
    assert h.pedidos == ["bodega.yml", "reloj.yml"]


def test_vigia_que_corre_apagado_se_reactiva_tambien(tmp_path):
    h = Habilitador()                                         # un flujo en marcha que GitHub apagó puede reactivarse
    _revisar(tmp_path, _flujos(vigia="disabled_inactivity"), h)
    assert h.pedidos == ["vigia.yml"]


def test_vigia_apagado_a_mano_no_se_toca_y_avisa_como_siempre(tmp_path):
    h = Habilitador()
    avisos = _revisar(tmp_path, _flujos(incremental="disabled_manually", pruebas="disabled_manually"), h)
    assert h.pedidos == [] and _codigos(avisos) == [("flujo_desactivado", "captura")]


def test_vigia_si_no_puede_reactivar_un_flujo_clave_da_el_aviso_nuevo(tmp_path):
    h = Habilitador(fallan={"bodega.yml", "pruebas.yml"})
    avisos = _revisar(tmp_path, _flujos(bodega="disabled_inactivity", pruebas="disabled_inactivity"), h)
    assert _codigos(avisos) == [("reactivar_fallo", "bodega")] and avisos[0].urgente   # «pruebas» no es clave


def test_vigia_sin_habilitar_se_comporta_como_antes(tmp_path):
    assert _codigos(_revisar(tmp_path, _flujos(bodega="disabled_inactivity"), None)) == [("flujo_desactivado", "bodega")]


def test_el_aviso_reactivar_fallo_pasa_la_lista_blanca_y_su_seccion_existe():
    texto = vigia.componer([vigia.Aviso("reactivar_fallo", True, flujo="bodega")], date(2026, 12, 15))
    linea = texto.splitlines()[1]
    assert vigia.GENERICO not in texto and vigia.texto_seguro([linea]) == [linea]
    assert linea == ("URGENTE: «Bodega nocturna» estaba apagado por GitHub por falta de actividad y no se pudo "
                     "reactivar solo. Paso: Entra en GitHub → Actions → Bodega nocturna y pulsa «Enable workflow». "
                     "Qué hacer: docs/SI_ALGO_FALLA.md#reactivar-fallo")
    guia = (RAIZ / "docs" / "SI_ALGO_FALLA.md").read_text(encoding="utf-8")
    assert '<a id="reactivar-fallo"></a>' in guia and "Enable workflow" in guia
    assert "reactivar_fallo" in vigia.PLANTILLAS and "reactivar_fallo" in vigia.ANCLAS


class GitHubFalso:
    """La ruta de «Enable a workflow» (y las de issues, para que `main` termine)."""

    def __init__(self, fallar_enable=False):
        self.enables, self.fallar_enable, self.issues = [], fallar_enable, []

    def request(self, metodo, url, headers=None, json=None, params=None, timeout=None):
        ruta = url.split("/repos/dueno/repo", 1)[1]

        def r(estado, datos=None):
            return SimpleNamespace(status_code=estado, json=lambda: datos)

        if metodo == "PUT" and ruta.startswith("/actions/workflows/") and ruta.endswith("/enable"):
            self.enables.append(ruta.split("/")[3])
            return r(403 if self.fallar_enable else 204)
        if metodo == "GET" and ruta == "/issues":
            return r(200, [])
        if metodo == "POST" and ruta == "/labels":
            return r(201, {})
        if metodo == "POST" and ruta == "/issues":
            self.issues.append(json["body"])
            return r(201, {"number": 1})
        if ruta.startswith("/actions/workflows/bodega.yml/runs"):
            return r(200, {"workflow_runs": []})
        return r(404, {})  # incluida la etiqueta `ultima-buena`: no existe


@pytest.fixture
def entorno(monkeypatch):
    monkeypatch.setenv("GH_REPO", "dueno/repo")
    monkeypatch.setenv("GH_TOKEN", TOKEN)
    monkeypatch.setenv("AVISO_GITHUB_USUARIO", "soporte")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)


def test_vigia_main_reactiva_por_la_api_y_deja_su_linea(tmp_path, entorno, capsys):
    api = GitHubFalso()
    datos, cad = _datos(tmp_path, _flujos(reloj="disabled_inactivity", respaldo="disabled_manually"))
    vigia.main(["--datos", str(datos)], ahora=AHORA, sesion=api, base=lambda: 1, storage=lambda: 1, caducidades=cad)
    assert api.enables == ["reloj.yml"]
    assert any("Reactivado «reloj.yml»" in l for l in capsys.readouterr().err.splitlines())
    assert "«Copia de seguridad semanal» está desactivado en GitHub" in api.issues[0]   # a mano: solo el aviso de siempre
    assert "reactivar solo" not in api.issues[0]


def test_vigia_main_si_la_api_dice_403_abre_el_aviso_nuevo(tmp_path, entorno, capsys):
    api = GitHubFalso(fallar_enable=True)
    datos, cad = _datos(tmp_path, _flujos(reloj="disabled_inactivity"))
    vigia.main(["--datos", str(datos)], ahora=AHORA, sesion=api, base=lambda: 1, storage=lambda: 1, caducidades=cad)
    assert api.enables == ["reloj.yml"] and "«Reloj» estaba apagado por GitHub" in api.issues[0]
    err = capsys.readouterr().err
    assert TOKEN not in api.issues[0] and TOKEN not in err and "(HTTP 403)" in err   # el registro dice por qué


# ── Los flujos ───────────────────────────────────────────────────────────────────────────────────────────────────────
def _flujo(nombre):
    return yaml.safe_load((RAIZ / ".github/workflows" / nombre).read_text(encoding="utf-8"))


def test_el_reloj_reactiva_antes_de_pedir_nada_y_sin_ponerse_en_rojo():
    flujo = _flujo("reloj.yml")
    assert flujo["permissions"] == {"actions": "write", "contents": "read"}       # el permiso ya lo tenía
    pasos = flujo["jobs"]["relevo"]["steps"]
    nombres = [p.get("name") for p in pasos]
    paso = pasos[nombres.index("Reactivar los flujos que GitHub apagó por inactividad")]
    assert paso["continue-on-error"] is True
    assert "gh workflow list --all" in paso["run"] and "--json path,state" in paso["run"]
    assert "python3 -m buscador.arranque --reactivar" in paso["run"] and "--propio" not in paso["run"]
    assert paso["timeout-minutes"] == 2
    assert "gh workflow enable" not in paso["run"]                                # solo por buscador.arranque
    # Antes del relevo siguiente: si GitHub apagó al propio Reloj, se reactiva antes de pedir el relevo
    assert nombres.index("Decidir qué toca") < nombres.index(paso["name"]) < nombres.index("Pedir el siguiente relevo")
    assert "${{" not in paso["run"]


def test_el_vigia_tiene_el_permiso_para_reactivar():
    assert _flujo("vigia.yml")["permissions"]["actions"] == "write"
    guion = " ".join(p.get("run", "") for p in _flujo("vigia.yml")["jobs"]["vigia"]["steps"])
    assert "buscador.vigia" in guion and "gh workflow list --all --limit 100 --json path,state" in guion


def test_los_flujos_clave_existen_y_incluyen_los_del_vigia():
    assert arranque.FLUJOS_CLAVE == {"bodega.yml", "reloj.yml", "vigia.yml", "respaldo.yml", "incremental.yml"}
    assert all((RAIZ / ".github/workflows" / a).exists() for a in arranque.FLUJOS_CLAVE)
    assert {f.archivo for f in vigia.FLUJOS.values()} <= arranque.FLUJOS_CLAVE


def test_el_contrato_cita_la_documentacion_y_el_riesgo():
    doc = (RAIZ / "docs" / "CONTRATO_VIGENTE.md").read_text(encoding="utf-8")
    assert "https://docs.github.com/en/rest/actions/workflows#enable-a-workflow" in doc
    assert "https://docs.github.com/en/rest/actions/workflows#list-repository-workflows" in doc
    assert "Quién reactiva a quién" in doc and "disabled_manually" in doc

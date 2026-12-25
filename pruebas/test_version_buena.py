"""P-18.2 (29 nov): degradación elegante. Si un cambio de código rompe la Bodega, el siguiente intento del día corre con
la última versión que terminó bien (etiqueta `ultima-buena`), salvo que desde ella cambiaran las migraciones o el formato
del estado privado. Nunca un tercer intento. Reglas en buscador/arranque.py; aviso en buscador/vigia.py."""
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path

import pytest
import yaml

from buscador import arranque, vigia

RAIZ = Path(__file__).resolve().parent.parent
NUEVO, BUENO = "a" * 40, "b" * 40
SIETE_30 = datetime(2026, 11, 27, 12, 30, tzinfo=timezone.utc)   # viernes, 7:30 de Bogotá
OCHO_35 = datetime(2026, 11, 27, 13, 35, tzinfo=timezone.utc)
HECHA = {"meta_cumplida": False, "registro_confirmado": True, "pendientes_supabase": 0, "pasadas": 1}
SIN_CAMBIOS_DE_ESQUEMA = ["buscador/bodega.py", "requirements.txt", ".github/workflows/bodega.yml"]


def _hoy(hora, minuto=0, conclusion="success", estado="completed", evento="workflow_dispatch", rama="main",
         sha=NUEVO, **campos):
    creada = datetime(2026, 11, 27, hora, minuto, tzinfo=arranque.BOGOTA).astimezone(timezone.utc)
    return {"databaseId": hora * 100 + minuto, "status": estado,
            "conclusion": conclusion if estado == "completed" else "", "createdAt": creada.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "event": evento, "headBranch": rama, "headSha": sha, **campos}


ROJA = _hoy(6, 33, "failure")  # la primera de hoy, pedida por el Reloj, terminó en AVERÍA con el código nuevo


def _reintento(diarias, dia=None, ahora=SIETE_30, buena=BUENO, cambios=SIN_CAMBIOS_DE_ESQUEMA):
    diarias = arranque.con_version_anterior(diarias, "main", buena)
    return arranque.toca_reintento(dia, diarias, "main", ahora, buena, cambios)


# ── Con qué versión va el siguiente intento ─────────────────────────────────────────────────────────────────────────
def test_averia_con_un_commit_distinto_usa_la_version_buena():
    lanzar, motivo, version = _reintento([ROJA])
    assert (lanzar, version) == (True, "anterior") and motivo


def test_rojo_con_el_mismo_commit_tiene_un_reintento_con_main():
    """Un rojo pasajero (portal caído, tropiezo de GitHub o de Supabase) con el código de la marca: un reintento, con
    la rama principal (no hay otra versión a la que volver)."""
    lanzar, motivo, version = _reintento([_hoy(6, 33, "failure", sha=BUENO)])
    assert (lanzar, version) == (True, "actual") and "misma versión" in motivo and "pasajero" in motivo


def test_rojo_sin_marca_tiene_un_reintento_con_main():
    # Antes de la primera búsqueda buena con este cambio no hay etiqueta: un reintento con la rama principal.
    assert _reintento([ROJA], buena="")[::2] == (True, "actual")
    assert _reintento([_hoy(6, 33, "failure", sha="")])[::2] == (True, "actual")  # tampoco se sabe el commit


def test_segundo_rojo_no_tiene_nada_mas():
    for reintento in (_hoy(7, 30, "failure", sha=BUENO), _hoy(7, 30, "failure")):  # con main, y con la marca
        assert _reintento([_hoy(6, 33, "failure", sha=BUENO), reintento], buena=BUENO,
                          ahora=SIETE_30 + timedelta(hours=3))[0] is False
        assert _reintento([ROJA, reintento], buena="", ahora=SIETE_30 + timedelta(hours=3))[0] is False


@pytest.mark.parametrize("cambio", ["supabase/migraciones/025_nueva.sql", "buscador/estado_privado.py"])
def test_averia_con_una_migracion_o_un_estado_nuevo_no_vuelve_atras(cambio):
    lanzar, motivo, version = _reintento([ROJA], cambios=SIN_CAMBIOS_DE_ESQUEMA + [cambio])
    assert (lanzar, version) == (True, "actual") and "no se vuelve atrás" in motivo  # con main, como hoy, y se avisa
    assert arranque.version_para_reintento(NUEVO, BUENO, None)[0] == "actual"  # sin poder comparar, tampoco


def test_la_version_buena_tambien_falla_y_no_hay_tercer_intento():
    reintento_rojo = _hoy(7, 30, "failure", rama=arranque.MARCA_BUENA, sha=BUENO)
    assert _reintento([ROJA, reintento_rojo], ahora=SIETE_30 + timedelta(hours=3))[0] is False
    # Ni la segunda pasada (aunque la primera hubiera registrado una búsqueda).
    diarias = arranque.con_version_anterior([ROJA, reintento_rojo], "main", BUENO)
    assert arranque.toca_segunda(HECHA, diarias, "main", OCHO_35 + timedelta(hours=1))[0] is False
    # Ni la búsqueda diaria de siempre: hoy ya corrió.
    assert arranque.toca_diaria(None, diarias, "main", OCHO_35 + timedelta(hours=1))[0] is False


@pytest.mark.parametrize("diarias,dia,ahora,esperado", [
    ([ROJA], None, SIETE_30, True),
    ([ROJA], dict(HECHA, pasadas=1), SIETE_30, False),                     # ya terminó una: eso es la segunda
    ([ROJA, _hoy(7, 0, estado="in_progress", evento="schedule")], None, SIETE_30, False),  # una en marcha
    ([ROJA, _hoy(7, 15, evento="schedule")], None, SIETE_30, True),        # un respaldo que terminó sin trabajar
    ([ROJA, _hoy(7, 15, "failure", evento="schedule")], None, SIETE_30, False),  # ya van dos en rojo
    ([ROJA, _hoy(7, 20, rama=arranque.MARCA_BUENA, sha=BUENO)], None, SIETE_30, False),  # ya reintentada
    ([ROJA, _hoy(7, 20, "cancelled", rama=arranque.MARCA_BUENA, sha=BUENO)], None, SIETE_30, True),  # GitHub la quitó
    ([_hoy(6, 33, "cancelled", empezo=True)], None, SIETE_30, False),      # cortada a medias: se revisa
    ([ROJA], None, datetime(2026, 11, 28, 0, 0, tzinfo=timezone.utc), False),  # 7:00 p. m.: tarde
    ([_hoy(6, 33, "failure", sha="")], None, SIETE_30, True),              # no se sabe el commit: con main
    (None, None, SIETE_30, False),                                         # sin lista, nada a ciegas
])
def test_el_reloj_reintenta_una_sola_vez(diarias, dia, ahora, esperado):
    assert _reintento(diarias, dia, ahora)[0] is esperado


def test_una_corrida_con_la_version_anterior_cuenta_como_la_busqueda_de_hoy():
    en_marcha = _hoy(7, 20, estado="in_progress", rama=arranque.MARCA_BUENA, sha=BUENO)
    sin_rama = _hoy(7, 20, estado="in_progress", rama=None, sha=BUENO)
    for corrida in (en_marcha, sin_rama):
        diarias = arranque.con_version_anterior([ROJA, corrida], "main", BUENO)
        assert diarias[1]["headBranch"] == "main" and diarias[1]["anterior"] is True
        assert _reintento([ROJA, corrida])[0] is False
    # Con otro nombre de rama pero el commit de la marca también cuenta (lo prudente: el reintento no se repite);
    # una prueba en otra rama con otro commit, no.
    otra = arranque.con_version_anterior([_hoy(7, 0, rama="refs/tags/ultima-buena", sha=BUENO),
                                          _hoy(7, 0, rama="prueba", sha="c" * 40)], "main", BUENO)
    assert [c["headBranch"] for c in otra] == ["main", "prueba"]


def test_la_segunda_pasada_tras_un_rojo_va_con_la_version_buena():
    roja_con_registro = _hoy(6, 30, "failure", evento="schedule")
    assert arranque.toca_segunda(HECHA, [roja_con_registro], "main", OCHO_35)[0] is True
    assert arranque.version_tras_averia([roja_con_registro], "main", OCHO_35, BUENO, SIN_CAMBIOS_DE_ESQUEMA)[0] \
        == "anterior"
    # Con la primera en verde, la segunda va con la rama principal, como siempre.
    assert arranque.version_tras_averia([_hoy(6, 30)], "main", OCHO_35, BUENO, [])[0] == "actual"
    # Tras un reintento (que terminó bien antes de las 8:30) no hay segunda: como mucho un intento tras el rojo.
    reintento = _hoy(8, 0, rama="main", sha=BUENO, anterior=True)
    assert arranque.toca_segunda(HECHA, [roja_con_registro, reintento], "main", OCHO_35)[0] is False


# ── Línea de órdenes del Reloj y de la Bodega ──────────────────────────────────────────────────────────────────────
def _carpeta(tmp_path, diarias, buena=BUENO, cambios=SIN_CAMBIOS_DE_ESQUEMA, ahora=SIETE_30):
    yo = {"databaseId": 50, "status": "in_progress", "conclusion": "", "event": "workflow_dispatch",
          "headBranch": "main", "createdAt": (ahora - timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")}
    listas = {"relojes": [yo], "diarias": diarias, "capturas": [], "mensajes": [], "respaldos": []}
    for nombre, lista in listas.items():
        (tmp_path / f"{nombre}.json").write_text(json.dumps(lista), encoding="utf-8")
    (tmp_path / "buena.txt").write_text(buena + "\n", encoding="utf-8")
    if cambios is not None:
        (tmp_path / "cambios.txt").write_text("\n".join(cambios) + "\n", encoding="utf-8")
    return ["--trabajo", str(tmp_path), "--reloj", str(tmp_path), "--yo", "50", "--rama", "main"]


def _salidas(texto):
    return dict(linea.split("=") for linea in texto.splitlines())


def test_linea_de_comandos_del_reloj_pide_el_reintento_con_la_version_buena(tmp_path, capsys):
    arranque.main(_carpeta(tmp_path, [ROJA]), ahora=SIETE_30)
    salida = capsys.readouterr()
    s = _salidas(salida.out)
    assert (s["diaria"], s["reintento"], s["anterior"], s["segunda"], s["captura"]) == \
        ("true", "true", "true", "false", "false")
    assert f"Versión anterior: {BUENO[:7]}" in salida.err
    # Con una migración nueva: reintento con la rama principal, y se avisa.
    arranque.main(_carpeta(tmp_path, [ROJA], cambios=["supabase/migraciones/025_x.sql"]), ahora=SIETE_30)
    salida = capsys.readouterr()
    s = _salidas(salida.out)
    assert (s["diaria"], s["reintento"], s["anterior"]) == ("true", "true", "false")
    assert "::warning::" in salida.err and "migraciones" in salida.err
    # Sin poder comparar (no hay cambios.txt): tampoco se vuelve atrás.
    (tmp_path / "cambios.txt").unlink()
    arranque.main(_carpeta(tmp_path, [ROJA], cambios=None), ahora=SIETE_30)
    assert _salidas(capsys.readouterr().out)["anterior"] == "false"
    # Sin marca: un reintento con la rama principal (fallo pasajero).
    arranque.main(_carpeta(tmp_path, [ROJA], buena=""), ahora=SIETE_30)
    s = _salidas(capsys.readouterr().out)
    assert (s["diaria"], s["reintento"], s["anterior"]) == ("true", "true", "false")


def test_linea_de_comandos_del_reloj_segunda_con_la_version_buena(tmp_path, capsys):
    (tmp_path / "metricas_entrega.json").write_text(json.dumps({"2026-11-27": HECHA}), encoding="utf-8")
    arranque.main(_carpeta(tmp_path, [_hoy(6, 30, "failure", evento="schedule")], ahora=OCHO_35), ahora=OCHO_35)
    s = _salidas(capsys.readouterr().out)
    assert (s["diaria"], s["segunda"], s["reintento"], s["anterior"]) == ("true", "true", "false", "true")


def test_la_bodega_decide_el_reintento_con_la_regla_de_la_primera(tmp_path, capsys):
    arranque.main(["--trabajo", str(tmp_path), "--horario", "", "--pasada", "reintento"], ahora=SIETE_30)
    assert capsys.readouterr().out == "ejecutar=true\n"
    (tmp_path / "metricas_entrega.json").write_text(json.dumps({"2026-11-27": HECHA}), encoding="utf-8")
    arranque.main(["--trabajo", str(tmp_path), "--horario", "", "--pasada", "reintento"], ahora=SIETE_30)
    assert capsys.readouterr().out == "ejecutar=false\n"  # ya terminó una: no repite


def test_un_horario_no_trabaja_tras_un_rojo_de_hoy(tmp_path, capsys):
    """El caso de la cola: la de las 6:30 falla y el respaldo de las 7:50, que esperaba en `publicar`, arranca."""
    ocho = datetime(2026, 11, 27, 13, 20, tzinfo=timezone.utc)  # 8:20
    assert arranque.hace_falta_pasada(None, "50 12 * * *", "", ocho, [ROJA], "main") is False
    assert arranque.hace_falta_pasada(HECHA, "30 13 * * *", "", OCHO_35, [ROJA], "main") is False  # ni la segunda
    reintento_rojo = _hoy(7, 30, "failure", rama=arranque.MARCA_BUENA, sha=BUENO)
    assert arranque.hace_falta_pasada(None, "50 12 * * *", "", ocho, [_hoy(6, 33), reintento_rojo], "main") is False
    # Sin rojo hoy, o sin lista, como antes; a mano y lo que pide el Reloj, sin cambios.
    assert arranque.hace_falta_pasada(None, "50 12 * * *", "", ocho, [_hoy(6, 33, estado="in_progress")], "main")
    assert arranque.hace_falta_pasada(None, "50 12 * * *", "", ocho, None, "main")
    assert arranque.hace_falta_pasada(None, "", "reintento", ocho, [ROJA], "main")
    assert arranque.hace_falta_pasada(None, "", "", ocho, [ROJA], "main")
    # Un rojo de ayer no cuenta.
    ayer = dict(ROJA, createdAt="2026-11-26T11:33:00Z")
    assert arranque.hace_falta_pasada(None, "50 12 * * *", "", ocho, [ayer], "main")
    # Por la línea de órdenes de «Decidir».
    (tmp_path / "corridas.json").write_text(json.dumps([ROJA]), encoding="utf-8")
    arranque.main(["--trabajo", str(tmp_path), "--horario", "50 12 * * *", "--corridas", str(tmp_path / "corridas.json"),
                   "--rama", "main"], ahora=ocho)
    assert capsys.readouterr().out == "ejecutar=false\n"
    arranque.main(["--trabajo", str(tmp_path), "--horario", "50 12 * * *", "--corridas", "", "--rama", "main"],
                  ahora=ocho)
    assert capsys.readouterr().out == "ejecutar=true\n"


# ── Flujos ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _flujo(nombre):
    return yaml.safe_load((RAIZ / ".github/workflows" / nombre).read_text(encoding="utf-8"))


def test_verde_o_corta_mueve_la_marca_y_la_averia_no():
    bodega = _flujo("bodega.yml")
    assert bodega["permissions"] == {"contents": "write", "actions": "read"}  # solo leer corridas, nada de lanzar
    assert "reintento" in bodega[True]["workflow_dispatch"]["inputs"]["pasada"]["options"]
    pasos = bodega["jobs"]["bodega"]["steps"]
    orden = [p.get("name") for p in pasos]
    marcar = pasos[orden.index("Marcar la última versión buena")]
    # Después de la comprobación (una AVERÍA la pone en rojo) y solo si todo lo anterior terminó bien.
    assert orden.index("Comprobar meta y sincronización") < orden.index("Marcar la última versión buena")
    condicion = marcar["if"]
    for parte in ("success()", "steps.decidir.outputs.ejecutar == 'true'", "!inputs.prueba",
                  "(inputs.modo || 'diario') == 'diario'", "(steps.decidir.outputs.enfoque || 'completo') == 'completo'"):
        assert parte in condicion
    assert marcar["continue-on-error"] is True
    assert 'refs/heads/$rama' in marcar["run"] and "refs/tags/ultima-buena" in marcar["run"]
    assert '"$GITHUB_SHA:$marca"' in marcar["run"] and "${{" not in marcar["run"]
    decidir = next(p for p in pasos if p.get("id") == "decidir")
    assert "--corridas" in decidir["run"] and "headBranch,headSha" in decidir["run"] and "${{" not in decidir["run"]
    aviso = pasos[orden.index("Decir si corre con la versión anterior")]
    assert "refs/tags/ultima-buena" in aviso["if"] and "GITHUB_STEP_SUMMARY" in aviso["run"]
    assert "${{" not in aviso["run"]


def test_el_reloj_pide_el_intento_con_la_marca_sin_permisos_nuevos():
    flujo = _flujo("reloj.yml")
    assert flujo["permissions"] == {"actions": "write", "contents": "read"}
    pasos = {p.get("name"): p for p in flujo["jobs"]["relevo"]["steps"]}
    decidir = pasos["Decidir qué toca"]["run"]
    assert "headSha" in decidir and "refs/tags/ultima-buena" in decidir
    assert "buena.txt" in decidir and "cambios.txt" in decidir and "--no-renames" in decidir
    diaria = pasos["Pedir la búsqueda diaria"]
    assert diaria["env"]["ANTERIOR"] == "${{ steps.decidir.outputs.anterior }}"
    assert diaria["env"]["REINTENTO"] == "${{ steps.decidir.outputs.reintento }}"
    assert 'ref=ultima-buena' in diaria["run"] and '--ref "$ref"' in diaria["run"]
    assert arranque.MARCA_BUENA == "ultima-buena"


# ── Vigía ──────────────────────────────────────────────────────────────────────────────────────────────────────────
AHORA_VIGIA = datetime(2026, 11, 28, 16, 0, tzinfo=timezone.utc)


def _api(horas_atras, conclusion="success", rama=arranque.MARCA_BUENA):
    creada = (AHORA_VIGIA - timedelta(hours=horas_atras)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"head_branch": rama, "conclusion": conclusion, "status": "completed", "created_at": creada}


def test_el_vigia_avisa_si_la_bodega_volvio_a_la_version_anterior():
    assert [a.codigo for a in vigia.de_version_anterior([_api(3)], AHORA_VIGIA)] == ["version_anterior"]
    assert vigia.de_version_anterior([_api(30)], AHORA_VIGIA) == []                 # de hace más de un día
    assert vigia.de_version_anterior([_api(3, "failure")], AHORA_VIGIA) == []       # su rojo ya avisa aparte
    assert vigia.de_version_anterior([_api(3, rama="main")], AHORA_VIGIA) == []
    assert vigia.de_version_anterior(None, AHORA_VIGIA) == []


def test_el_aviso_de_la_version_anterior_pasa_la_lista_blanca():
    texto = vigia.componer([vigia.Aviso("version_anterior")], date(2026, 11, 28))
    linea = texto.splitlines()[1]
    assert linea != vigia.GENERICO and vigia.texto_seguro([linea]) == [linea]
    assert "volvió a la versión anterior" in linea and "desarrollador revise el último cambio" in linea
    # Las plantillas nuevas van al final (P-18.6 añadió tres después de las de P-18.2).
    assert list(vigia.PLANTILLAS)[-10:] == ["version_anterior", "marca_parada", "base_pro", "storage_pro", "fuente_cero",
                                            "fuente_error", "reactivar_fallo", "linkedin_ritmo",
                                            "linkedin_bajo", "posts_fallidos"]  # P-18.8, P-20.6, P-21.33, P-24.2, P-24.8


def _api_sha(horas_atras, sha, conclusion="success", rama="main"):
    return dict(_api(horas_atras, conclusion, rama), head_sha=sha)


def test_el_vigia_avisa_si_la_marca_no_existe_o_no_se_mueve():
    verdes = [_api_sha(3, NUEVO), _api_sha(27, NUEVO)]
    assert [a.codigo for a in vigia.de_marca(None, verdes, "main", AHORA_VIGIA)] == ["marca_parada"]  # no existe
    assert [a.codigo for a in vigia.de_marca(BUENO, verdes, "main", AHORA_VIGIA)] == ["marca_parada"]  # no se mueve
    assert vigia.de_marca(NUEVO, verdes, "main", AHORA_VIGIA) == []                        # se movió
    # Con main roto y la Bodega volviendo a la versión anterior, la marca coincide con esas corridas: bien.
    assert vigia.de_marca(BUENO, [_api_sha(3, BUENO, rama=arranque.MARCA_BUENA)], "main", AHORA_VIGIA) == []
    # La marca coincidió con una Bodega en verde hace 6 días: aún vale; hace 8, ya no.
    assert vigia.de_marca(BUENO, verdes + [_api_sha(6 * 24, BUENO)], "main", AHORA_VIGIA) == []
    assert vigia.de_marca(BUENO, verdes + [_api_sha(8 * 24, BUENO)], "main", AHORA_VIGIA) != []
    # Sin Bodegas en verde en 7 días no dice nada (eso ya es «rojo» o «parado»); otra rama no cuenta.
    assert vigia.de_marca(None, [_api_sha(3, NUEVO, "failure")], "main", AHORA_VIGIA) == []
    assert vigia.de_marca(None, [_api_sha(3, NUEVO, rama="prueba")], "main", AHORA_VIGIA) == []
    texto = vigia.componer(vigia.de_marca(None, verdes, "main", AHORA_VIGIA), date(2026, 11, 28))
    assert vigia.GENERICO not in texto and "Llama a un desarrollador" in texto


def test_el_vigia_lee_la_marca_por_la_api(monkeypatch):
    class Sesion:
        def __init__(self, respuestas):
            self.respuestas = respuestas

        def request(self, metodo, url, **k):
            estado, datos = self.respuestas[url.split("/repos/dueno/repo", 1)[1]]
            return type("R", (), {"status_code": estado, "json": lambda self: datos})()

    ref = f"/git/ref/tags/{arranque.MARCA_BUENA}"
    gh = lambda r: vigia.GitHub("dueno/repo", "t", Sesion(r))  # noqa: E731
    assert gh({ref: (404, {})}).marca_buena() is None
    assert gh({ref: (200, {"object": {"type": "commit", "sha": BUENO}})}).marca_buena() == BUENO
    anotada = {ref: (200, {"object": {"type": "tag", "sha": "c" * 40}}),
               "/git/tags/" + "c" * 40: (200, {"object": {"type": "commit", "sha": BUENO}})}
    assert gh(anotada).marca_buena() == BUENO


def test_si_no_se_puede_mirar_la_version_anterior_el_vigia_sigue(tmp_path, capsys):
    def falla():
        raise vigia.ErrorGitHub("HTTP 403")
    datos = tmp_path / "datos"
    datos.mkdir()
    avisos, _ = vigia.revisar(datos, AHORA_VIGIA, base=lambda: 1, storage=lambda: 1,
                              caducidades=tmp_path / "no.yaml", pedir_bodegas=falla)
    assert "version_anterior" not in [a.codigo for a in avisos]
    err = capsys.readouterr().err
    assert "ErrorGitHub" in err and "403" not in err  # solo el tipo del error
    avisos, _ = vigia.revisar(datos, AHORA_VIGIA, base=lambda: 1, storage=lambda: 1,
                              caducidades=tmp_path / "no.yaml", pedir_bodegas=lambda: [_api(2)])
    assert "version_anterior" in [a.codigo for a in avisos]


def test_los_avisos_nuevos_enlazan_su_seccion_de_la_guia():
    guia = (RAIZ / "docs" / "SI_ALGO_FALLA.md").read_text(encoding="utf-8")
    for codigo, ancla in (("version_anterior", "version-anterior"), ("marca_parada", "version-buena-sin-marca")):
        linea = vigia.linea(vigia.Aviso(codigo))
        assert linea.endswith(f" Qué hacer: docs/SI_ALGO_FALLA.md#{ancla}") and vigia.texto_seguro([linea]) == [linea]
        assert f'<a id="{ancla}"></a>' in guia

"""P-24.8: la lectura de posts al asignar fallaba (`ejecutor:334: ErrorRepositorio`, 13 de 42 búsquedas, 4-24 dic) y
ese día nadie recibía posts sin que el Vigía avisara. Ahora: índice nuevo (SQL 027, `probar_posts_indice.py` en
PostgreSQL real), el registro dice el código HTTP/PostgreSQL, la salud lleva la cifra `posts_fallidos` y el Vigía avisa
si se repite 2 búsquedas completas seguidas."""
from datetime import date, datetime, timezone
import json
from pathlib import Path

import pytest

from buscador import estado_privado, publicar, vacante, vigia
from panel import ejecutor
from panel.repositorio import ErrorRepositorio, codigo_http, configuracion_demo, hoy
from pruebas.postgrest_falso import como_postgrest

RAIZ = Path(__file__).resolve().parents[2]


@pytest.fixture
def cfg():
    c = configuracion_demo()
    for p in c["perfiles"][1:3]:
        p["activo"] = False
    c["perfiles"][0]["meta_diaria"] = 10
    return c


def _repo(cfg, fallo):
    """Un PostgREST falso: una vacante formal en el lote (la persona sigue bajo su meta, así que se intentan los posts)
    y la lectura de posts del catálogo falla con `fallo` (None = sin posts)."""
    rid = "cargo:" + cfg["cargos"][0]["id"]
    with ejecutor.activar({"configuracion": cfg}, hoy()):
        formal = vacante.crear("Product Designer", "Lumen", "https://jobs.lever.co/lumen/1", "Lever",
                               ubicacion="Remote - Worldwide", descripcion=("We require 3 years of experience. "
                               "English B2 required. We design digital products with research. ") * 4,
                               fecha=hoy(), hoy=hoy(), remoto=True)

    class Repo:
        ejecucion = None
        posts_pedidos = 0

        @como_postgrest
        def pedir(self, metodo, ruta, **op):
            params = op.get("params") or {}
            if ruta == "panel_ejecuciones":
                if metodo == "POST":
                    self.ejecucion = {"id": "e1", **op["json"]}
                elif metodo == "PATCH":
                    self.ejecucion.update(op["json"])
                return [self.ejecucion] if self.ejecucion else []
            if ruta == "entregas_diarias":
                return ([{"vacante_id": formal["id"], "delivery_date": hoy(), "role_id": rid, "match_grade": "exact",
                          "snapshot": formal}] if params.get("delivery_date", "").startswith("eq.") else [])
            if ruta == "catalogo_vacantes" and params.get("datos->>tipo") == "eq.post":
                self.posts_pedidos += 1
                if fallo:
                    raise fallo
            return []
    return Repo()


def test_si_la_lectura_de_posts_falla_lo_del_dia_se_registra_y_queda_la_cifra_y_el_codigo(cfg, capsys):
    repo = _repo(cfg, ErrorRepositorio(codigo="HTTP 500 57014"))
    reporte = {"fecha": hoy()}
    ejecutor.registrar(repo, {"revision": 1, "configuracion": cfg}, hoy(), reporte)
    assert repo.posts_pedidos == 1 and repo.ejecucion["resumen"]["vacantes"] == 1  # lo del día, registrado igual
    assert reporte["posts_fallidos"] == 1
    err = capsys.readouterr().err
    assert "[aviso] ejecutor:334 HTTP 500 57014: ErrorRepositorio: No se pudo confirmar" in err  # la causa, sin datos


def test_si_la_lectura_de_posts_va_bien_la_cifra_es_cero(cfg):
    repo = _repo(cfg, None)
    reporte = {"fecha": hoy()}
    ejecutor.registrar(repo, {"revision": 1, "configuracion": cfg}, hoy(), reporte)
    assert repo.posts_pedidos == 1 and reporte["posts_fallidos"] == 0


def test_codigo_http_solo_lleva_el_estado_y_un_codigo_de_postgres():
    class R:
        status_code = 500
    assert codigo_http(R(), {"code": "57014", "message": "canceling statement due to statement timeout"}) == \
        "HTTP 500 57014"
    assert codigo_http(R(), {"code": "otra cosa", "message": "dato"}) == "HTTP 500"  # nada que no sea un código
    assert codigo_http(R(), ["no es un dict"]) == "HTTP 500"
    assert ErrorRepositorio().codigo == "" and ErrorRepositorio().mensaje.startswith("No se pudo confirmar")


# ── La salud: la cifra se añade solo a lo que escribió esta pasada ──────────────────────────────────────────────────
def _escribir(ruta, datos):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(datos), encoding="utf-8")


def _leer(ruta):
    return json.loads(ruta.read_text(encoding="utf-8"))


def test_anotar_salud_solo_en_los_archivos_de_esta_pasada(tmp_path):
    esta = {"fecha": "2026-12-24", "hora_utc": "13:30", "ejecucion_id": "9", "modo": "diario", "nuevas_hoy": 5}
    otra = dict(esta, hora_utc="11:30", ejecucion_id="8")
    for rel in ("datos/salud.json", "datos/salud_bodega.json"):
        _escribir(tmp_path / rel, esta)
    _escribir(tmp_path / "datos/salud_bodega_completa.json", otra)  # la completa de otra pasada (traída de publicado)
    _escribir(tmp_path / "trabajo/salud_bodegas.json", {"2026-12-23": dict(esta, fecha="2026-12-23"),
                                                         "2026-12-24": esta})
    publicar.anotar_salud(tmp_path, esta, posts_fallidos=1)
    assert _leer(tmp_path / "datos/salud.json") == dict(esta, posts_fallidos=1)
    assert _leer(tmp_path / "datos/salud_bodega.json")["posts_fallidos"] == 1
    assert "posts_fallidos" not in _leer(tmp_path / "datos/salud_bodega_completa.json")
    historial = _leer(tmp_path / "trabajo/salud_bodegas.json")
    assert historial["2026-12-24"]["posts_fallidos"] == 1 and "posts_fallidos" not in historial["2026-12-23"]
    publicar.anotar_salud(tmp_path / "no-existe", esta, posts_fallidos=1)  # sin archivos: no hace nada


def test_anotar_salud_ilegible_lanza_y_el_ejecutor_lo_atrapa(tmp_path):
    (tmp_path / "datos").mkdir()
    (tmp_path / "datos/salud.json").write_text("no es json", encoding="utf-8")
    with pytest.raises(ValueError):  # `correr` lo atrapa (OSError/ValueError) y solo deja `ejecutor:anotar-salud`
        publicar.anotar_salud(tmp_path, {"fecha": "2026-12-24"}, posts_fallidos=1)
    assert 'registro.aviso("ejecutor:anotar-salud", e)' in (RAIZ / "panel" / "ejecutor.py").read_text(encoding="utf-8")


def test_la_cifra_se_publica_en_la_salud_publica():
    assert estado_privado.salud_publica({"fecha": "2026-12-24", "posts_fallidos": 1})["posts_fallidos"] == 1


# ── El Vigía: avisa con 2 búsquedas completas seguidas ──────────────────────────────────────────────────────────────
def _salud(i, fallidos, **extra):
    return {"modo": "diario", "ejecucion_id": str(i), "fecha": f"2026-12-{i:02d}", "fuentes": {},
            "posts_fallidos": fallidos, **extra}


def test_de_posts_fallidos_avisa_a_las_dos_seguidas_y_se_va_al_leer_bien():
    seguidos, avisos = 0, []
    for i in (1, 2):
        avisos, seguidos = vigia.de_posts_fallidos(_salud(i, 1), seguidos, True)
        assert (seguidos, len(avisos)) == (i, i - 1)  # un fallo suelto no avisa
    assert [(a.codigo, a.valores, a.urgente) for a in avisos] == [("posts_fallidos", {"dias": 2}, False)]
    assert vigia.de_posts_fallidos(_salud(2, 1), 2, False)[1] == 2                       # la misma no suma
    assert vigia.de_posts_fallidos(_salud(3, 0), 2, True) == ([], 0)                       # leyó bien: se reinicia
    assert vigia.de_posts_fallidos({k: v for k, v in _salud(3, 0).items() if k != "posts_fallidos"}, 1, True) == \
        ([], 1)                                                                             # no intentó posts
    assert vigia.de_posts_fallidos(_salud(3, 1, modo="incremental"), 1, True) == ([], 1)  # no es búsqueda completa
    assert vigia.de_posts_fallidos(_salud(3, True), 1, True) == ([], 1)                   # solo cifras enteras


def test_el_aviso_pasa_la_lista_blanca_y_su_seccion_existe():
    linea = vigia.componer([vigia.Aviso("posts_fallidos", dias=2)], date(2026, 12, 24)).splitlines()[1]
    assert linea != vigia.GENERICO and vigia.texto_seguro([linea]) == [linea]
    assert linea.endswith("Qué hacer: docs/SI_ALGO_FALLA.md#posts-sin-leer") and "últimas 2 búsquedas" in linea
    assert '<a id="posts-sin-leer"></a>' in (RAIZ / vigia.GUIA).read_text(encoding="utf-8")


def test_revisar_cuenta_los_fallos_de_posts_en_la_memoria(tmp_path):
    memoria = tmp_path / "fuentes.json"
    caducidades = tmp_path / "caducidades.yaml"
    caducidades.write_text("caducidades: []\n", encoding="utf-8")
    codigos = []
    for i in (1, 2, 3):
        carpeta = tmp_path / f"d{i}"
        carpeta.mkdir()
        (carpeta / "salud_bodega_completa.json").write_text(json.dumps(_salud(i, 0 if i == 3 else 1)),
                                                            encoding="utf-8")
        avisos = vigia.revisar(carpeta, datetime(2026, 12, 24, 15, tzinfo=timezone.utc), base=lambda: 1,
                               storage=lambda: 1, caducidades=caducidades, memoria_fuentes=memoria)[0]
        codigos.append([a.codigo for a in avisos if a.codigo == "posts_fallidos"])
        if i == 2:
            assert json.loads(memoria.read_text(encoding="utf-8"))["posts_fallidos"] == 2
    assert codigos == [[], ["posts_fallidos"], []]
    assert "posts_fallidos" not in json.loads(memoria.read_text(encoding="utf-8"))

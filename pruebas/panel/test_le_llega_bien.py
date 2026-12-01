"""«Le llega bien» (Oscar, 1 dic): la marca verde de los perfiles que llegan a su meta 6 o más de sus últimos 7 días."""
from fastapi.testclient import TestClient

from panel.api import crear_app
from panel.cobertura import ACIERTOS_LLEGA_BIEN, DIAS_LLEGA_BIEN, le_llega_bien
from panel.repositorio import RepositorioDemo, configuracion_demo, id_demo


def test_constantes():
    assert (DIAS_LLEGA_BIEN, ACIERTOS_LLEGA_BIEN) == (7, 6)


def test_seis_de_siete_si():
    assert le_llega_bien([10, 10, 4, 10, 10, 10, 10], 10) is True
    assert le_llega_bien([10] * 7, 10) is True


def test_cinco_de_siete_no():
    assert le_llega_bien([10, 10, 4, 10, 3, 10, 10], 10) is False


def test_solo_cuentan_los_ultimos_siete():
    # Dos días bajos más antiguos que los últimos 7 no cuentan; dentro de los 7, sí.
    assert le_llega_bien([10] * 7 + [0, 0], 10) is True
    assert le_llega_bien([10, 0, 10, 10, 10, 10, 0, 10], 10) is False


def test_con_menos_de_tres_dias_no():
    assert le_llega_bien([], 10) is False
    assert le_llega_bien([10, 10], 10) is False


def test_hoy_bajo_manda_y_sin_meta_no():
    assert le_llega_bien([4, 10, 10, 10, 10, 10, 10], 10) is False
    assert le_llega_bien([0] * 7, 0) is False


def test_resumen_clientes_en_demo_trae_la_marca_por_perfil():
    r = TestClient(crear_app(demo=True, repositorio=RepositorioDemo())).get("/api/resumen-clientes").json()
    perfiles = {p["id"] for p in configuracion_demo()["perfiles"]}
    assert set(r["perfiles"]) == perfiles
    assert r["perfiles"][id_demo("perfil0")]["le_llega_bien"] is True  # el de ejemplo 01 llega todos los días
    assert r["perfiles"][id_demo("perfil1")]["le_llega_bien"] is False  # el que va bajo su meta


def test_perfil_ausente_en_la_busqueda_de_hoy_no_lleva_la_marca():
    """Si el perfil no estaba en la última búsqueda (pausado ese día), no recibió nada hoy: sin marca, aunque sus 7
    días anteriores fueran buenos."""
    from collections import Counter

    from panel.cobertura import llega_bien_por_perfil

    cfg = configuracion_demo()
    pid = id_demo("perfil0")
    sin_el = dict(cfg, perfiles=[p for p in cfg["perfiles"] if p["id"] != pid])
    ejecuciones = [{"id": f"e{n}", "fecha": f"2026-11-{30 - n:02}", "revision": 2 if n == 0 else 1}
                   for n in range(8)]
    llenas = {"todas": False}

    class Repo:
        def operativa(self, fecha):
            return {"revision": 1, "configuracion": cfg}

        def historial_ejecuciones(self, dias=7):
            return ejecuciones[:dias]

        def asignaciones_por_perfil(self, ids):
            return Counter({(e, pid): 50 for e in ids if llenas["todas"] or e != "e0"})

        def versiones(self, revisiones):
            return {1: cfg, 2: sin_el}

    assert llega_bien_por_perfil(Repo(), "2026-11-30")[pid] is False
    ejecuciones[0]["revision"], llenas["todas"] = 1, True
    assert llega_bien_por_perfil(Repo(), "2026-11-30")[pid] is True

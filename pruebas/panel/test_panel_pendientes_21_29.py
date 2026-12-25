"""P-21.29: pendientes pequeños del panel (16.3, 7.I, 8.1c, 12.5)."""
import json

from buscador import paises
from panel.afinidad import CAMPOS_FILTRO, ligera
from panel.repositorio import RepositorioSupabase


def _proyectar(datos, select):
    """Imita PostgREST: `alias:datos->a->>b` saca el valor de `datos` (`->>` lo devuelve como texto)."""
    fila = {}
    for campo in select.split(","):
        if ":" not in campo:
            fila[campo] = datos.get(campo)
            continue
        alias, ruta = campo.split(":", 1)
        valor, pasos = {"datos": datos}, ruta.replace("->>", "->@").split("->")
        for paso in pasos:
            texto = paso.startswith("@")
            valor = valor.get(paso.lstrip("@")) if isinstance(valor, dict) else None
            if texto and valor is not None and not isinstance(valor, str):
                valor = json.dumps(valor)
        fila[alias] = valor
    return fila


def _remota_mundial():
    return {"id": "a" * 16, "titulo": "QA Engineer", "modalidad": "remoto", "idioma": "en",
            "paises": [], "paises_mundo": [], "alcance_mundial": True, "ubicacion": "Remote - Worldwide",
            "confianza_pais": "alta", "nota_pais": "remoto mundial", "zona_utc": [-8, 3], "franja_utc": None,
            "publicada_en": "2026-11-30", "verificacion": {"estado": "vigente"}}


def test_16_3_la_estimacion_lee_todos_los_campos_de_filtro():
    alias = {c.split(":", 1)[0] for c in RepositorioSupabase.CAMPOS_ESTIMACION.split(",")}
    assert set(CAMPOS_FILTRO) <= alias


def test_16_3_remota_mundial_cuenta_igual_en_la_estimacion_que_en_la_seleccion():
    datos = _remota_mundial()
    estimada = ligera(_proyectar(datos, RepositorioSupabase.CAMPOS_ESTIMACION))
    completa = ligera(datos)
    assert {k: estimada[k] for k in CAMPOS_FILTRO} == {k: completa[k] for k in CAMPOS_FILTRO}
    assert paises.abiertos(estimada)[1] is True  # antes: False (sin `alcance_mundial`) → no contaba


PORTAL, CORREGIDA = "California, Pará, Brasil", "California, United States"


def test_7_i_la_sugerencia_y_la_pista_citan_la_ubicacion_corregida():
    from panel import revision, sugerir
    s = sugerir.sugerir({"titulo": "Product Designer", "ubicacion": PORTAL})
    assert PORTAL not in s["frase"] + s["motivo"] and "Brasil" not in s["frase"]
    assert revision.pista("", PORTAL) == CORREGIDA


def test_7_i_por_confirmar_corrige_al_mostrar_la_frase_y_la_pista_guardadas(monkeypatch):
    from types import SimpleNamespace
    from panel import revision
    monkeypatch.setattr(revision, "numeros", lambda repo, ids: {})
    fila = {"vacante_id": "a" * 16, "motivo": revision.MOTIVO, "pista": PORTAL, "perfiles": [],
            "resumen": {"titulo": "Product Designer", "ubicacion": PORTAL, "frase": PORTAL}}
    repo = SimpleNamespace(ajuste=lambda *a: {})
    tarjeta = revision.listar(repo, "2026-12-01", todas=[fila], version={})["pendientes"][0]
    assert tarjeta["frase"] == tarjeta["pista"] == tarjeta["ubicacion"] == CORREGIDA
    assert tarjeta["ubicacion_portal"] == PORTAL


def test_8_1c_la_frase_nombra_las_fuentes_de_los_paises_que_mira_cobertura_limitada():
    from pruebas.panel.test_huecos_pais import _cfg, _repo_con
    from panel import servicio
    # Vive en Alemania (Indeed) pero solo trabajaría en Ghana: la cobertura mira Ghana, y la frase también.
    cfg = _cfg({"de": {"vive_en": "DE", "idiomas": ["en"], "ubicaciones": [
        {"paises": ["GH"], "ciudades": [], "modalidades": ["presencial"]}]}})
    fila = servicio.cobertura(_repo_con(cfg), "2026-11-17")["perfiles"][0]
    assert fila["pocas_fuentes"] is True and "Cobertura limitada en sus países" in fila["causa"]
    frase = fila["causa"].split("se busca con ", 1)[1]
    assert "Indeed" not in frase and "Gupy" in frase and "HiringRoom" in frase
    assert "Jobgether" not in frase  # solo busca en español y esta persona solo acepta inglés


def test_8_1c_fuentes_de_persona_incluye_las_locales_nuevas_de_cada_pais():
    from panel.servicio import fuentes_de_persona
    assert {"Trabajando", "Tecoloco", "ZonaJobs"} <= set(fuentes_de_persona(["CL", "SV", "AR"]))
    assert "Jobgether" not in fuentes_de_persona(["CL"])  # P-24.2: apagado
    assert len(fuentes_de_persona(["SV", "GT"])) == len(set(fuentes_de_persona(["SV", "GT"])))


def test_12_5_cabeceras_de_cache_y_gzip():
    from fastapi.testclient import TestClient
    from panel.api import _cache_control, crear_app
    assert _cache_control("/api/config") == _cache_control("/w/abc") == "no-store"
    assert "immutable" in _cache_control("/assets/index-abc.js") and "immutable" in _cache_control("/assets/x.js", 304)
    assert _cache_control("/assets/falta.js", 404) == _cache_control("/") == "no-cache"
    with TestClient(crear_app(demo=True)) as c:
        r = c.get("/api/session", headers={"Accept-Encoding": "gzip"})
        assert r.headers.get("content-encoding") == "gzip" and r.headers["cache-control"] == "no-store"

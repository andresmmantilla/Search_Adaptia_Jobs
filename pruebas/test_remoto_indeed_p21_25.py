"""P-21.25: remotas en español de Indeed México (lectura de remoto, alcance de la búsqueda y CDMX por colonias)."""
import pandas as pd
import pytest

from buscador import cobertura, paises
from buscador.fuentes import indeed
from panel import afinidad


# ── 1. Lectura de remoto en el texto ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("descripcion", [
    "Ofrecemos trabajo desde casa con horario de lunes a viernes.",
    "Podrás trabajar desde tu casa con equipo de la empresa.",
    "Trabaja desde la comodidad de tu hogar.",
    "Esquema remoto, radicar en la CDMX indispensable.",
    "Puesto remoto para todo México.",
    "La posición es remota por lo que debes residir en Chile.",
    "Esta vacante es remota y abierta solo a candidatos ubicados en Argentina.",
    "Modalidad: 100% teletrabajo.",
    "Modalidad de trabajo: teletrabajo. Tipo de contrato: indefinido.",
])
def test_frases_de_remoto_en_espanol_entran(descripcion):
    assert paises.modalidad("Desarrollador", "Ciudad de México, DIF, Mexico", descripcion) == "remoto"


@pytest.mark.parametrize("descripcion", [
    "Horario de 9 a 18 h, 1 día desde casa y 4 desde la oficina.",
    "Contamos con 1 día de home office por semana.",
    "Disfruta de 2 días de teletrabajo a la semana.",
    "Modalidad híbrida: tres días de trabajo desde casa.",
    "Posibilidad de trabajar desde casa según el cargo.",
    "Posibilidad de trabajo remoto desde el exterior hasta por 2 semanas.",
    "Vales de despensa y vales de home office.",
    "Home office 2 días por semana.",
    "Teletrabajo y flexibilidad horaria.",
    "El puesto no es remoto.",
    "Lunes a viernes, home office los viernes.",
])
def test_remoto_parcial_negado_o_beneficio_sigue_fuera(descripcion):
    assert paises.modalidad("Desarrollador", "Ciudad de México, DIF, Mexico", descripcion) != "remoto"


def test_cinco_dias_a_la_semana_no_acota_una_remota():
    assert paises.modalidad("Desarrollador", "Monterrey", "Lunes a viernes, 5 días a la semana, modalidad 100% remoto.") \
        == "remoto"


# ── 3. Ciudad de México por colonias ─────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("ubicacion", ["Colonia Polanco, DIF, Mexico", "Lomas de Chapultepec III Sección, DIF, Mexico",
                                       "Roma Norte, DIF, Mexico", "Juárez, DIF, Mexico", "Anzures, CDMX, Mexico"])
@pytest.mark.parametrize("ciudad", ["Ciudad de México", "CDMX", "Mexico City"])
def test_colonia_de_la_cdmx_cuenta_como_ciudad_de_mexico(ubicacion, ciudad):
    v = {"ubicacion": ubicacion, "paises": ["MX"], "modalidad": "presencial"}
    assert afinidad.en_sus_ciudades(v, [ciudad], ["MX"])
    assert not afinidad.otra_ciudad(v, [ciudad], ["MX"])


def test_la_entidad_solo_vale_en_su_pais():
    assert paises.ciudad_por_entidad("Polanco, DIF, Mexico", ("MX",)) == "ciudad de mexico"
    assert paises.ciudad_por_entidad("Taguatinga, DF, Brazil", ("BR",)) == ""  # el DF de Brasil es Brasília
    assert paises.ciudad_por_entidad("Guadalajara, JAL, Mexico", ("MX",)) == ""
    assert not afinidad.en_sus_ciudades({"ubicacion": "Zapopan, JAL, Mexico", "paises": ["MX"]}, ["Ciudad de México"],
                                        ["MX"])


# ── 2. Alcance de Indeed para quien solo acepta español y remoto ─────────────────────────────────────────────────
MAPA = [{"id": "cargo:dis", "consultas": ["product designer", "ux designer"],
         "consultas_es": ["diseñador ux", "diseñador de producto", "diseñador ui", "diseñador ux ui"],
         "paises_busqueda": ["MX"], "paises_es": ["MX"]}]
SOLO_ES_REMOTO = {"familia": "cargo:dis", "perfil": "p", "lugares": ["MX", "REMOTO_MX", "REMOTO_MUNDO"], "peso": 5,
                  "corto": True, "idiomas": ["es"]}
REPASO = {"nombres": 4, "nombres_es": 8, "resultados": 100}


def _buscar(persona, faltantes=False, **opciones):
    pedidas = []
    indeed.VISTAS.clear()

    def scrape(**kw):
        pedidas.append(kw)
        return pd.DataFrame([])
    cobertura.configurar_personas([persona])
    cobertura.configurar_faltantes(faltantes)
    try:
        _, stats = indeed.buscar(MAPA, [], {}, 200, hoy="2026-11-30", max_dias=30, scrape=scrape, **opciones)
    finally:
        cobertura.configurar_faltantes(False)
        cobertura.configurar_personas()
    return pedidas, stats


def _remotas_es(pedidas):
    return [p for p in pedidas if p.get("is_remote") and p["search_term"] in MAPA[0]["consultas_es"]]


def test_la_noche_prueba_todos_los_nombres_en_espanol_con_filtro_remoto():
    pedidas, _ = _buscar(SOLO_ES_REMOTO, repaso=REPASO)
    remotas = _remotas_es(pedidas)
    assert {p["search_term"] for p in remotas} == set(MAPA[0]["consultas_es"])
    assert all(p["hours_old"] == 30 * 24 for p in remotas)
    assert not [p for p in pedidas if "home office" in p["search_term"]]  # «home office» solo en la pasada enfocada


def test_quien_acepta_ingles_o_no_pide_remoto_sigue_con_un_nombre():
    for persona in (dict(SOLO_ES_REMOTO, idiomas=["es", "en"]), dict(SOLO_ES_REMOTO, lugares=["MX"])):
        pedidas, _ = _buscar(persona, repaso=REPASO)
        assert len(_remotas_es(pedidas)) == 1


def test_la_pasada_enfocada_prueba_todos_los_nombres_con_la_ventana_completa_y_home_office():
    pedidas, stats = _buscar(SOLO_ES_REMOTO, faltantes=True)
    remotas = _remotas_es(pedidas)
    assert {p["search_term"] for p in remotas} == set(MAPA[0]["consultas_es"])
    assert all(p["hours_old"] == 30 * 24 for p in remotas)
    casa = [p for p in pedidas if p["search_term"].endswith(indeed.TERMINOS_CASA)]
    assert casa and all(not p.get("is_remote") and p["hours_old"] == 30 * 24 for p in casa)
    assert all(p["country_indeed"] == "mexico" for p in pedidas)
    assert stats["busquedas"] == len(pedidas) <= 200


def test_el_presupuesto_de_indeed_se_respeta():
    pedidas, _ = _buscar(SOLO_ES_REMOTO, faltantes=True, )
    assert len(pedidas) > 6
    pocas = []
    indeed.VISTAS.clear()
    cobertura.configurar_personas([SOLO_ES_REMOTO])
    cobertura.configurar_faltantes(True)
    try:
        indeed.buscar(MAPA, [], {}, 6, hoy="2026-11-30", max_dias=30,
                      scrape=lambda **kw: pocas.append(kw) or pd.DataFrame([]))
    finally:
        cobertura.configurar_faltantes(False)
        cobertura.configurar_personas()
    assert len(pocas) == 6

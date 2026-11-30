"""P-21.8 (30 nov): falsos lugares y consultas de oficio + región. Medido con 879 posts reales de LinkedIn (29–30 nov):
«como» se leía como Como (Italia) en 1 de cada 4 posts sin país de LATAM y tapaba «en Latam»; un post con varias
vacantes mezclaba sus lugares; el voseo («Mandá tu CV») no contaba como pedir postular. Cada regla tiene un caso que
entra y uno que sigue fuera. Sin red ni Apify: textos inventados a partir de casos reales anonimizados."""
import pytest

from buscador import familias, paises, refuerzo
from buscador.fuentes import publicaciones_apify as pa
from panel.repositorio import hoy
from pruebas.panel.test_posts import VALIDAS, _post


def _vacante(texto, validas=VALIDAS):
    return pa.a_vacante(_post(texto), validas, hoy())


# 1. Palabras comunes que también son regiones de otro país ────────────────────────────────────────────────────────

@pytest.mark.parametrize("texto", [
    "como parte de nuestro equipo de diseno",
    "trabajaras con las marcas mas grandes de la region",
    "cultura latina y equipo en la montana",
    "reading y analisis de datos, en mayo empezamos",
])
def test_palabras_comunes_no_son_un_pais_en_texto_libre(texto):
    assert paises.paises_en_texto(texto, libre=True) == set()
    assert paises.paises_en_texto(texto)  # en una ubicación (un campo de lugar) siguen contando


@pytest.mark.parametrize("texto, esperado", [
    ("oficina en como italia", {"IT"}),
    ("based in reading united kingdom", {"GB"}),
    ("atlanta georgia united states", {"US"}),
    ("remote from germany", {"DE"}),  # un país sin ambigüedad cuenta como siempre
])
def test_con_su_pais_al_lado_si_cuentan(texto, esperado):
    assert paises.paises_en_texto(texto, libre=True) == esperado


def test_como_ya_no_deja_el_post_en_italia_ni_tapa_latam():
    # Caso real anonimizado (n.º 6 de Oscar): «… como Product Owner …» + «Oportunidad en Latam».
    v, motivo = _vacante("Nueva vacante en Latam para Product Designer.\nTrabajarás como Product Owner de tu flujo.\n"
                         "Aplica aquí: https://example.com/empleo")
    assert motivo == "" and v["ubicacion"] == pa.REGION_LATAM and v["ubicacion_region"]
    # Sin región ni país, remoto: «sin confirmar» (antes, «Italia»).
    v, motivo = _vacante("Buscamos Product Designer 100% remoto. Herramientas como Figma. Envía tu CV por DM.")
    assert motivo == "" and v["ubicacion"] == "" and v["ubicacion_sin_confirmar"]


def test_sigue_fuera_un_pais_de_fuera_nombrado():
    v, motivo = _vacante("Buscamos Product Designer 100% remoto desde Alemania, como parte del equipo. Envía tu CV por DM.")
    assert motivo == "" and "Germany" in v["ubicacion"] and not v["ubicacion_sin_confirmar"]


def test_en_una_ficha_la_frase_de_residencia_sigue_leyendo_la_region():
    # «must be based in Montana»: el contexto ya dice que es un lugar; las fichas no cambian.
    a = paises.alcance("Product Designer", "Remote", "Remote role. You must be based in Montana.")
    assert a["paises_mundo"] == ["US"]


def test_latam_negado_no_es_la_region():
    v, motivo = _vacante("Buscamos Product Designer 100% remoto. Solo USA, no candidatos from LATAM. Envía tu CV por DM.")
    assert motivo == "" and not v["ubicacion_region"]


# 2. Un post con varias vacantes: el lugar del bloque del cargo ─────────────────────────────────────────────────────

VARIAS = ("En Acme seguimos creciendo y buscamos talento.\n\nVacantes abiertas:\n\n"
          "🎨 UX/UI Designer:\nVas a diseñar flujos y prototipos en Figma.\n📍 Ubicación: LatAm – 100% Remoto\n\n"
          "💼 Business Development Analyst:\nVas a negociar con proveedores.\n"
          "📍 Ubicación: LatAm – 100% Remoto (Preferentemente Argentina / Uruguay)\n\n"
          "🏢 Coordinador/a de Bodega:\nVas a gestionar el inventario.\n📍 Ubicación: Ciudad de México – Presencial\n\n"
          "Conocé nuestras vacantes y postulá desde https://example.com/empleos")


def test_post_con_varias_vacantes_toma_el_lugar_de_la_suya():
    v, motivo = _vacante(VARIAS)
    assert motivo == "" and v["ubicacion_region"] == pa.REGION_LATAM and v["remoto"]


def test_un_post_de_una_sola_vacante_sigue_leyendose_entero():
    texto = ("Buscamos Product Designer.\nVas a trabajar con el Product Manager.\nRemoto desde Colombia o México.\n"
             "Envía tu CV por DM.")
    assert pa.lugar_del_bloque(texto, 0) == ""
    v, _ = _vacante(texto)
    assert v["ubicacion"] == "Colombia, México"


def test_una_linea_que_nombra_otro_oficio_no_parte_el_post():
    texto = ("Buscamos Product Designer\nModalidad: 100% remoto\nVas a reportar al Design Manager:\n"
             "El equipo está en Colombia y México.\nEnvía tu CV por DM.")
    v, _ = _vacante(texto)
    assert v["ubicacion"] == "Colombia, México"


def test_si_el_bloque_del_cargo_no_dice_lugar_cuenta_el_post_entero():
    texto = VARIAS.replace("📍 Ubicación: LatAm – 100% Remoto\n\n💼", "\n💼")
    assert pa.lugar_del_bloque(texto, pa._cargo_y_posicion(texto, VALIDAS)[1]) == ""


# 3. Mapa y voseo ───────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("texto", ["Buscamos Líder de UX/UI para fintech.", "Busca un/a líder de UX/UI para su app."])
def test_lider_de_ux_ui_es_del_mapa(texto):
    assert pa.cargo_de(texto, VALIDAS)


def test_voseo_cuenta_como_pedir_postular():
    v, motivo = _vacante("Buscamos Product Designer 100% remoto en Argentina. Mandá tu CV a nuestra web de talento.")
    assert motivo == ""
    assert _vacante("Buscamos Product Designer 100% remoto en Argentina. Gran equipo.")[1] == "no pide postular ni escribir"


# 4. Consultas de oficio + región ──────────────────────────────────────────────────────────────────────────────────

def _familia():
    return next(f for f in familias.mapa() if f["id"] == "diseno-producto-ux")


def test_quien_vive_en_latam_y_acepta_remoto_busca_su_oficio_con_latam_o_remoto():
    consultas = refuerzo.consultas_de_perfil(_familia(), {"idiomas": ["es"], "modalidades": ["remoto"],
                                                           "vive_en": "CO"}, "2027-01-01")
    latam = [q for q in consultas if q.startswith(pa.CONTRATA_REGION_ES) and q.endswith(" " + pa.REGION_ES)]
    assert len(latam) == 2 and latam[0] == pa.consulta_oficio_latam(refuerzo.terminos_post(_familia(), "es")[0])
    assert len(consultas) == 3  # mismas consultas que antes: reemplaza, no suma
    mixto = refuerzo.consultas_de_perfil(_familia(), {"idiomas": ["es"], "modalidades": ["remoto", "presencial"],
                                                       "vive_en": "CO"}, "2027-01-01")
    assert len(mixto) == 3 and sum(q.endswith(" " + pa.REGION_ES) for q in mixto) == 1
    assert "colombia" not in " ".join(consultas).lower()


def test_fuera_de_latam_o_sin_remoto_no_cambia():
    for perfil in ({"idiomas": ["es"], "modalidades": ["remoto"], "vive_en": "ES"},
                   {"idiomas": ["es"], "modalidades": ["presencial"], "vive_en": "CO"}):
        assert not any(q.endswith(" " + pa.REGION_ES) for q in refuerzo.consultas_de_perfil(_familia(), perfil, "2027-01-01"))

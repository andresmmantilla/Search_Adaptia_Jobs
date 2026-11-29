"""P-20.1 (29 nov): filtros de posts que la medición sobre 448 posts reales mostró que quitaban aptos o dejaban pasar
falsos aptos. Sin red ni Apify: textos inventados (ningún nombre ni enlace real)."""
import pytest

from buscador import apify
from buscador.fuentes import publicaciones_apify as pa
from panel.repositorio import hoy
from pruebas.panel.test_posts import VALIDAS, ClientePosts, _post

RELLENO = " Experiencia con Figma y design systems; trabajo con equipos de producto en varios países."


def _vacante(texto, **extra):
    return pa.a_vacante(_post(texto, **extra), VALIDAS, hoy())


# 1. Todos los países, no solo los 3 primeros ─────────────────────────────────────────────────────────────────────

def test_open_to_con_muchos_paises_deja_mexico():
    texto = ("Buscamos Product Designer 100% remoto. Open to: Argentina, Brasil, Chile, Colombia, Costa Rica, México, "
             "Perú. Envía tu CV por DM." + RELLENO)
    v, motivo = _vacante(texto)
    assert motivo == "" and "México" in v["ubicacion"] and "Perú" in v["ubicacion"]
    _, posts, _ = pa.buscar_posts(ClientePosts([_post(texto)]), "harvestapi/linkedin-post-search", ["q"], VALIDAS,
                                  hoy(), token="ficticio", control_gasto=apify.Presupuesto({}, hoy()))
    assert {"MX", "PE", "AR"} <= set(posts[0]["paises"])


# 2. «Remoto Latam» = la región LATAM ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("frase", ["remoto Latam", "en Latam, 100% remoto", "100% remoto para todo Latam",
                                   "remoto para Latam", "LatAm – 100% Remoto"])
def test_remoto_latam_es_la_region(frase):
    texto = f"Buscamos Product Designer, {frase}. Envía tu CV por DM." + RELLENO
    _, posts, _ = pa.buscar_posts(ClientePosts([_post(texto)]), "harvestapi/linkedin-post-search", ["q"], VALIDAS,
                                  hoy(), token="ficticio", control_gasto=apify.Presupuesto({}, hoy()))
    assert len(posts) == 1
    p = posts[0]
    assert {"MX", "CO", "AR", "PE"} <= set(p["paises"]) and p["modalidad"] == "remoto"
    assert p["confianza_pais"] == "alta" and not p.get("ubicacion_sin_confirmar")


def test_para_latam_sin_remoto_no_se_supone_remoto_ni_presencial():
    texto = "Buscamos Product Designer para todo Latam. Envía tu CV por DM." + RELLENO
    v, motivo = _vacante(texto)
    assert motivo == "" and v["ubicacion"] == pa.REGION_LATAM and v["remoto"] is None
    _, posts, _ = pa.buscar_posts(ClientePosts([_post(texto)]), "harvestapi/linkedin-post-search", ["q"], VALIDAS,
                                  hoy(), token="ficticio", control_gasto=apify.Presupuesto({}, hoy()))
    assert posts[0]["modalidad"] == "" and "MX" in posts[0]["paises"]


def test_empresa_lider_en_latam_no_es_la_region_de_la_vacante():
    texto = "Somos la empresa líder en Latam. Buscamos Product Designer remoto. Envía tu CV por DM." + RELLENO
    v, motivo = _vacante(texto)
    assert motivo == "" and v["ubicacion"] == ""


def test_un_pais_nombrado_gana_a_la_region():
    v, _ = _vacante("Buscamos Product Designer remoto para Latam, desde Colombia. Envía tu CV por DM." + RELLENO)
    assert v["ubicacion"] == "Colombia"


# 3. La oferta adjunta al post ──────────────────────────────────────────────────────────────────────────────────────

FICHA = ('<h1>Product Designer</h1><a class="topcard__org-name-link">Ejemplo Labs</a>'
         '<span class="topcard__flavor--bullet">Remote - LATAM</span>'
         '<div class="show-more-less-html__markup">' + ("Diseño de producto con Figma y design systems. " * 8) + '</div>')
ADJUNTA = {"linkedinUrl": "https://www.linkedin.com/jobs/view/1000000001/"}


@pytest.mark.parametrize("extra", [{"job": ADJUNTA}, {"repost": {"job": ADJUNTA}}])
def test_la_oferta_adjunta_se_resuelve_como_ficha_formal(extra):
    item = _post("¡Buscamos personal! Product Designer (#hiring). Solicita hoy el empleo.", **extra)
    assert pa.oferta_adjunta_de(item) == ADJUNTA["linkedinUrl"]
    formal = pa.resolver_oferta(ClientePosts([], FICHA), item, VALIDAS)
    assert formal and formal["enlace"] == "https://www.linkedin.com/jobs/view/1000000001/"
    formales, posts, _ = pa.buscar_posts(ClientePosts([item], FICHA), "harvestapi/linkedin-post-search", ["q"],
                                         VALIDAS, hoy(), token="ficticio", control_gasto=apify.Presupuesto({}, hoy()))
    assert len(formales) == 1 and posts == []


def test_oferta_adjunta_basta_como_forma_de_postular():
    texto = "Estamos contratando Product Designer en Colombia, remoto."
    assert _vacante(texto) == (None, "no pide postular ni escribir")
    assert _vacante(texto, job=ADJUNTA)[1] == ""


@pytest.mark.parametrize("texto", ["Buscamos Product Designer en Colombia. Solicita hoy el empleo.",
                                   "We are hiring a Product Designer in Colombia. Apply now."])
def test_solicita_hoy_el_empleo_es_postular(texto):
    assert _vacante(texto)[1] == ""


def test_una_adjunta_que_no_es_de_linkedin_no_cuenta():
    assert pa.oferta_adjunta_de({"job": {"linkedinUrl": "https://ejemplo.invalid/jobs/1"}}) == ""


# 4. India y EE. UU. dichos sin el país; «X is hiring! Explore opportunities» ──────────────────────────────────────

@pytest.mark.parametrize("senal, pais", [
    ("CTC 12 LPA", "IN"), ("salary ₹ 8,00,000", "IN"), ("Pan India", "IN"), ("based in Pune", "IN"),
    ("GC/USC only", "US"), ("W2 only", "US"), ("H1B welcome", "US"), ("US remote", "US"), ("REMOTE – US", "US"),
])
def test_india_o_eeuu_sin_el_pais_no_es_remoto_sin_region(senal, pais):
    v, motivo = _vacante(f"We are hiring a Product Designer, fully remote, {senal}, apply now." + RELLENO)
    assert motivo == "" and not v["ubicacion_sin_confirmar"]
    assert v["ubicacion"] == {"IN": "India", "US": "United States"}[pais]


@pytest.mark.parametrize("senal", ["Freshers welcome", "Immediate joiners", "Notice period: 30 days", "CTC negotiable"])
def test_modismos_de_india_impiden_el_remoto_sin_region(senal):
    v, motivo = _vacante(f"We are hiring a Product Designer, fully remote. {senal}. Apply now." + RELLENO)
    assert motivo == "" and not v["ubicacion_sin_confirmar"] and v["ubicacion"] == ""


def test_remoto_sin_ninguna_senal_sigue_sin_confirmar():
    v, _ = _vacante("We are hiring a Product Designer, fully remote. Apply now." + RELLENO)
    assert v["ubicacion_sin_confirmar"] is True


def test_explore_opportunities_sin_cargo_concreto_es_una_lista():
    texto = "Ejemplo Labs is hiring! Explore career opportunities: Product Designer, QA Analyst. Apply now."
    assert _vacante(texto) == (None, "lista de vacantes de terceros")


def test_explore_tras_un_cargo_concreto_no_es_lista():
    texto = ("We are hiring a Product Designer! Explore this and other opportunities on our page. Remote from "
             "Colombia. Apply now.")
    v, motivo = _vacante(texto)
    assert motivo == "" and v["titulo"] == "Product Designer"


# 5. El cargo es el que se anuncia ──────────────────────────────────────────────────────────────────────────────────

def test_cargo_mas_abajo_no_cuenta():
    texto = ("¡Buscamos Data Engineer!\nTrabajarás con el Product Designer del equipo.\n100% remoto desde Colombia. "
             "Envía tu CV por DM.")
    assert _vacante(texto) == (None, "sin cargo del mapa")


def test_cargo_en_la_primera_linea():
    texto = "Product Designer | Remoto Colombia\n\nRequisitos: experiencia con QA Analyst y pruebas.\nEnvía tu CV por DM."
    assert pa.cargo_de(texto, VALIDAS) == "Product Designer"


def test_cargo_tras_la_palabra_que_anuncia():
    texto = "🚀 ¡Gran noticia!\n\nEn Ejemplo Labs buscamos un Senior Product Designer.\nRemoto desde Colombia."
    assert pa.cargo_de(texto, VALIDAS) == "Senior Product Designer"


def test_gana_el_cargo_que_aparece_primero():
    texto = "Estamos contratando QA Analyst para trabajar junto al Product Designer. Remoto."
    assert pa.cargo_de(texto, VALIDAS).lower() == "qa analyst"


def test_cargo_en_la_linea_siguiente_a_la_que_anuncia():
    texto = "🚀 Novedades del equipo\n¡Estamos contratando!\nProduct Designer\nRemoto desde Colombia."
    assert pa.cargo_de(texto, VALIDAS) == "Product Designer"


@pytest.mark.parametrize("texto", [
    "Oportunidad laboral 💼\nProduct Designer | Remoto | Colombia\nEnvía tu CV por DM.",
    "¡Únete a nuestro equipo de diseño!\n\nProduct Designer\nRemoto desde Colombia.",
])
def test_cargo_que_abre_la_linea_tras_la_que_anuncia(texto):
    assert pa.cargo_de(texto, VALIDAS) == "Product Designer"


def test_explore_sin_hiring_no_es_lista():
    v, motivo = _vacante("Ready to explore new opportunities? Join us as Product Designer, remote Colombia. Apply via DM.")
    assert motivo == "" and v["titulo"] == "Product Designer"


def test_expansion_de_la_empresa_a_latam_no_es_la_region_de_la_vacante():
    v, motivo = _vacante("We are expanding to Latin America! We're hiring a Product Designer. Apply via DM." + RELLENO)
    assert motivo == "" and v["ubicacion"] != pa.REGION_LATAM


def test_a_cargo_de_no_anuncia_el_cargo():
    texto = "Novedades del equipo\nLa persona estará a cargo del Product Designer junior.\nRemoto desde Colombia."
    assert pa.cargo_de(texto, VALIDAS) == ""

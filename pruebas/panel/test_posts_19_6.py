"""P-19.6 (29 nov): lo que la prueba en vivo con posts reales de diseño UX/producto en español enseñó al filtro.

Sin red ni Apify: textos inventados con la misma forma que los posts reales (ningún nombre ni enlace real)."""
import pytest

from buscador.fuentes import publicaciones_apify as pa
from panel.repositorio import hoy
from pruebas.panel.test_posts import VALIDAS, _post

SIN_EMPRESA = {"name": "Persona Ejemplo", "info": "Reclutadora de talento IT", "type": "profile",
               "linkedinUrl": "https://www.linkedin.com/in/persona-ejemplo"}


@pytest.mark.parametrize("texto, empresa", [
    ("Oportunidad 100% remota en Latam para UX Designer! Acme esta buscando en Latam un UX Designer nivel mid. "
     "Posición 100% remota. En el siguiente link puedes aplicar: https://lnkd.in/ejemplo", "Acme"),
    ("Oportunidad en Latam para Product Designers! Ejemplo Labs busca un Product Designer con 5 años de experiencia, "
     "100% remoto. Les dejo el link para aplicar: https://lnkd.in/ejemplo", "Ejemplo Labs"),
    ("¡Nueva vacante en Think Ejemplo! Buscamos un Diseñador UX/UI, 100% remoto para Latam. Envía tu CV por DM.",
     "Think Ejemplo"),
    ("🌍 En Bordex seguimos creciendo. Vacantes abiertas: UX/UI Designer. 📍 LatAm – 100% Remoto. Escríbeme por DM.",
     "Bordex"),
])
def test_reclutador_en_espanol_con_la_empresa_en_el_texto(texto, empresa):
    v, motivo = pa.a_vacante(_post(texto, author=SIN_EMPRESA), VALIDAS, hoy())
    assert motivo == "" and v["empresa"] == empresa


def test_sin_empresa_en_el_texto_ni_en_el_titular_sigue_fuera():
    texto = "Mi cliente busca un Product Designer 100% remoto en Latam. Escríbeme por DM."
    assert pa.a_vacante(_post(texto, author=SIN_EMPRESA), VALIDAS, hoy()) == (None, "sin empresa")


def test_quien_esta_en_busqueda_de_un_cargo_es_un_reclutador():
    texto = ("Me encuentro en busqueda de un UX/UI Designer para trabajar 100% REMOTO desde Colombia. "
             "Interesados compartir CV a talento@example.com o por DM")
    v, motivo = pa.a_vacante(_post(texto), VALIDAS, hoy())
    assert motivo == "" and v["titulo"].lower() == "ux/ui designer"


@pytest.mark.parametrize("texto", [
    "Estoy en búsqueda activa de una nueva oportunidad profesional como Product Designer, remoto. Escríbeme.",
    "Me encuentro buscando un nuevo reto como Product Designer remoto en Colombia. Contáctame.",
    "¡En Ejemplo HUB estamos buscando proveedores tecnológicos! UX/UI Designer, Frontend. Envíennos su portafolio.",
])
def test_quien_busca_empleo_o_proveedores_no_es_una_vacante(texto):
    assert pa.a_vacante(_post(texto), VALIDAS, hoy()) == (None, "busca empleo, curso o evento")


def test_lista_de_cargos_sin_enlaces_es_de_terceros():
    texto = ("VIERNES | Nuevas oportunidades para talento LATAM 💼 Vacantes abiertas hoy:\n"
             "• Packaging Designer\n• Product Designer\n• Growth & Marketing Specialist\n• Data Entry Associate\n"
             "• Client Success Specialist\nTrabajo remoto. Aplica en el link de la bio.")
    assert pa.a_vacante(_post(texto), VALIDAS, hoy()) == (None, "lista de vacantes de terceros")


def test_una_lista_de_tareas_no_es_una_lista_de_vacantes():
    texto = ("¡Buscamos Product Designer 100% remoto en Colombia!\n• Diseñar flujos en Figma\n• Prototipar\n"
             "• Pruebas de usabilidad\n• Design systems\nEnvíame tu CV por DM.")
    assert pa.a_vacante(_post(texto), VALIDAS, hoy())[1] == ""


def test_letras_negritas_de_unicode_se_leen():
    texto = "¡𝗕𝘂𝘀𝗰𝗮𝗺𝗼𝘀 𝗣𝗿𝗼𝗱𝘂𝗰𝘁 𝗗𝗲𝘀𝗶𝗴𝗻𝗲𝗿! 100% remoto desde Colombia. Envíame tu CV por DM."
    v, motivo = pa.a_vacante(_post(texto), VALIDAS, hoy())
    assert motivo == "" and v["titulo"] == "Product Designer"


def test_una_sigla_sola_no_es_el_cargo_del_post():
    texto = ("Estamos buscando un Frontend Developer (React) 100% remoto en Colombia. Plus: nociones de UX/UI. "
             "Envíame tu CV por DM.")
    assert pa.a_vacante(_post(texto), VALIDAS, hoy()) == (None, "sin cargo del mapa")

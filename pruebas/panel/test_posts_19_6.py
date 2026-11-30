"""P-19.6 (29 nov): lo que la prueba en vivo con posts reales de diseño UX/producto en español enseñó al filtro.

Sin red ni Apify: textos inventados con la misma forma que los posts reales (ningún nombre ni enlace real)."""
import pytest

from buscador import refuerzo
from buscador.fuentes import publicaciones_apify as pa
from buscador.vacante import EMPRESA_CONFIDENCIAL_POST
from panel.repositorio import hoy
from pruebas.panel.test_posts import VALIDAS, _post

SIN_EMPRESA = {"name": "Persona Ejemplo", "info": "Reclutadora de talento IT", "type": "profile",
               "linkedinUrl": "https://www.linkedin.com/in/persona-ejemplo"}


@pytest.mark.parametrize("texto, empresa", [
    ("Oportunidad 100% remota en Latam para UX Designer! Acme esta buscando en Latam un UX Designer nivel mid. "
     "Posición 100% remota. En el siguiente link puedes aplicar: https://lnkd.in/ejemplo", "Acme"),
    ("Oportunidad en Latam para Product Designers! Ejemplo Labs busca un Product Designer con 5 años de experiencia, "
     "100% remoto. Les dejo el link para aplicar: https://lnkd.in/ejemplo", "Ejemplo Labs"),
    ("¡Nueva vacante en Ejemplo Studio! Buscamos un Diseñador UX/UI, 100% remoto para Latam. Envía tu CV por DM.",
     "Ejemplo Studio"),
    ("🌍 En Ejemplar seguimos creciendo. Vacantes abiertas: UX/UI Designer. 📍 LatAm – 100% Remoto. Escríbeme por DM.",
     "Ejemplar"),
])
def test_reclutador_en_espanol_con_la_empresa_en_el_texto(texto, empresa):
    v, motivo = pa.a_vacante(_post(texto, author=SIN_EMPRESA), VALIDAS, hoy())
    assert motivo == "" and v["empresa"] == empresa


def test_sin_empresa_en_el_texto_ni_en_el_titular_es_confidencial():
    # P-21.14 (decisión de Oscar, 30 nov): antes seguía fuera por «sin empresa».
    texto = "Mi cliente busca un Product Designer 100% remoto en Latam. Escríbeme por DM."
    v, motivo = pa.a_vacante(_post(texto, author=SIN_EMPRESA), VALIDAS, hoy())
    assert motivo == "" and v["empresa"] == EMPRESA_CONFIDENCIAL_POST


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


def test_lista_de_tres_cargos_no_basta():
    texto = ("¡Buscamos Product Designer 100% remoto en Colombia! También:\n• Frontend Developer\n• QA Analyst\n"
             "Envíame tu CV por DM.")
    assert pa.lista_de_cargos(texto) is False and pa.a_vacante(_post(texto), VALIDAS, hoy())[1] == ""


@pytest.mark.parametrize("texto", ["Latam busca un Product Designer remoto.", "Colombia busca un Product Designer.",
                                   "Nuestra empresa busca un Product Designer.", "Hola Red, busca un UX Designer"])
def test_empresa_en_texto_no_toma_paises_ni_palabras_comunes(texto):
    assert pa.empresa_en_texto(texto) == ""


def test_en_espanol_sin_modalidad_y_los_terminos_con_tilde_al_final():
    # Prueba en vivo del 29 nov: «remoto» en la consulta dejaba la sexta parte de los posts y los títulos con «ñ»
    # entre comillas no traían ninguno; «busca» y «oportunidad» traen los posts de reclutadores.
    familia = {"consultas": ["Diseñador UX", "Product Designer", "UX Designer"], "exactos": ["Diseñador de producto"]}
    assert refuerzo.terminos_post(familia, "es") == ["Product Designer", "UX Designer", "Diseñador UX",
                                                     "Diseñador de producto"]
    consultas = refuerzo.consultas_de_perfil(familia, {"idiomas": ["es"], "modalidades": ["remoto"]}, "2027-01-01")
    assert consultas[:2] == ['(vacante OR buscamos OR busca OR buscando OR oportunidad OR contratando) "Product Designer"',
                             '(vacante OR buscamos OR busca OR buscando OR oportunidad OR contratando) "UX Designer"']
    # Pedir la modalidad en español no añade nada (ni «remote» del inglés).
    assert pa.consulta_post("Product Designer", "es", remoto=True) == consultas[0]


@pytest.mark.parametrize("texto", [
    "Me encuentro en búsqueda de un nuevo rol como Product Designer, remoto. Escríbeme.",
    "Me encuentro buscando una vacante como UX Designer remoto en Colombia. Escríbeme.",
    "Ana busca trabajo como Product Designer remoto en Colombia. Escríbele por DM.",
    "Busco una oportunidad remota como Product Designer. Escríbeme por DM.",
    "¿Tu empresa busca un Product Designer? Soy UX Designer freelance, remoto. Escríbeme.",
    "¿Qué busca un reclutador en el portafolio de un Product Designer remoto? Comenta.",
])
def test_quien_busca_empleo_en_otras_formas_sigue_fuera(texto):
    assert pa.a_vacante(_post(texto), VALIDAS, hoy()) == (None, "busca empleo, curso o evento")


def test_tareas_con_oficios_no_son_una_lista_de_vacantes():
    texto = ("¡Buscamos Product Designer 100% remoto en Colombia!\n• Colaborar con desarrolladores e ingenieros\n"
             "• Trabajar con el Product Manager\n• Reportar al gerente de diseño\n• Mentorear a otros diseñadores\n"
             "Envíame tu CV por DM.")
    assert pa.lista_de_cargos(texto) is False


def test_oportunidad_100_remota_anuncia_una_contratacion():
    assert pa.CONTRATA.search(pa.normalizar.texto("Oportunidad 100% remota para UX Designer"))
    assert pa.empresa_en_texto("Hoy Acme busca un UX Designer") == "Acme"

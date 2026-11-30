"""P-21.3 (30 nov): más posts válidos sin gastar más. Medido con 787 posts reales de LinkedIn (29 nov): se perdían
ofertas reales por cómo se escribe el cargo (plural, femenino, «/a», un nivel antes del cargo en la línea siguiente),
por palabras de curso o hashtags que una oferta nombra de paso y por empresas dichas de otra forma. Cada regla tiene un
caso que entra y uno que sigue fuera. Sin red ni Apify: textos inventados a partir de casos reales anonimizados."""
import pytest

from buscador.fuentes import publicaciones_apify as pa
from buscador.vacante import EMPRESA_CONFIDENCIAL_POST
from panel.repositorio import hoy
from pruebas.panel.test_posts import VALIDAS, _post

CIERRE = " 100% remoto desde Colombia. Envía tu CV por DM."
TODAS = VALIDAS | {"diseno-grafico", "ingenieria-datos", "ventas-tech", "asistente-virtual"}


def _vacante(texto, validas=VALIDAS, **extra):
    return pa.a_vacante(_post(texto, **extra), validas, hoy())


# 1. El cargo como lo escriben los posts ───────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("texto, cargo", [
    ("¡Estamos buscando a un Diseñador/a UX/UI!", "Diseñador ux/ui"),
    ("Buscamos Diseñador(a) UX/UI para nuestro equipo.", "Diseñador ux/ui"),
    ("Buscamos Diseñadora UX/UI para nuestro equipo.", "Diseñador ux/ui"),
    ("Buscamos 2 QA Engineers para el equipo.", "QA Engineer"),
    ("¡Nueva oportunidad laboral!\nSenior UX/UI Designer\nEmpresa: Acme", "Senior ux/ui Designer"),
])
def test_cargo_en_plural_femenino_con_marca_de_genero_o_con_nivel_en_la_linea_siguiente(texto, cargo):
    v, motivo = _vacante(texto + CIERRE)
    assert motivo == "" and v["titulo"] == cargo


@pytest.mark.parametrize("texto, cargo", [
    ("Buscamos Diseñador/a Gráfico/a para campañas.", "Diseñador Gráfico"),
    ("¡Estamos buscando Data Engineers junior!", "Data Engineer"),
    ("BUSCAMOS EJECUTIVOS DE VENTAS B2B para LATAM.", "Ejecutivo De Ventas"),
    ("¡Estamos buscando Executive Assistants!", "Executive Assistant"),
])
def test_otras_familias_tambien_en_plural_o_con_marca(texto, cargo):
    assert pa.cargo_de(texto, TODAS) == cargo


def test_sigue_fuera_un_cargo_que_solo_se_parece():
    # «Diseñador a cargo de…» no es «Diseñador UX/UI»; y un oficio que no está en el mapa sigue sin cargo.
    assert pa.cargo_de("Buscamos un Diseñador a cargo del producto." + CIERRE, VALIDAS) == ""
    assert _vacante("Buscamos Abogados/as laboralistas." + CIERRE)[1] == "sin cargo del mapa"


def test_el_cargo_de_la_linea_siguiente_tiene_que_abrir_la_linea():
    # Solo un nivel puede ir antes; «trabajarás con un UX Designer» no anuncia el cargo.
    assert pa.cargo_de("Oportunidad laboral\nTrabajarás con un UX Designer en Acme", VALIDAS) == ""


# 2. Curso, mentoría, #opentowork o «si estás en búsqueda de empleo» dichos de paso en una oferta clara ───────────

@pytest.mark.parametrize("texto", [
    "En Acme buscamos un/a QA Engineer. Ofrecemos mentoría técnica y cursos pagos." + CIERRE,
    "Acme is hiring a QA Engineer, fully remote from Colombia. Apply here: https://example.com #opentowork #hiring",
    "En Acme buscamos un Product Designer remoto desde Colombia. Si te encuentras en búsqueda de empleo, postula aquí: "
    "https://example.com",
])
def test_oferta_clara_que_nombra_de_paso_un_curso_o_un_hashtag_entra(texto):
    v, motivo = _vacante(texto)
    assert motivo == "" and v["titulo"]


@pytest.mark.parametrize("texto", [
    # Quien busca empleo, aunque cite un «buscamos»: la frase en primera persona no se perdona nunca.
    "Estoy en búsqueda activa de nuevas oportunidades como Product Designer. En mi equipo anterior buscamos un "
    "QA Engineer y lo encontré." + CIERRE,
    # Un curso o mentoría que abre el post sigue fuera aunque después diga «buscamos».
    "Programa de mentoría para Product Designers: a quien buscamos, estudiantes avanzados." + CIERRE,
    # #opentowork sin una oferta clara (solo «busca» impersonal).
    "No se busca un Product Designer perfecto, se buscan referencias. #opentowork" + CIERRE,
    # Quien busca empleo con frases que también usa un reclutador, y #opentowork (revisión Thermos).
    "Estoy abierto a una nueva oportunidad laboral como Product Designer remoto desde Colombia #opentowork "
    "Mi portafolio: https://example.com",
    "Looking for a new position as Product Designer, remote from Colombia. #OpenToWork https://example.com",
    "My colleague is looking for a new Product Designer role, remote from Colombia. #OpenToWork DM me",
    "Mi colega está buscando un nuevo reto como Product Designer, remoto desde Colombia. #opentowork escríbeme",
    # Un curso con gancho de oferta: invita a inscribirse.
    "¡Buscamos Product Designers! 100% remoto desde Colombia. Inscríbete a nuestro bootcamp: https://example.com",
    "Buscamos Product Designer remoto desde Colombia. Si estás en búsqueda de empleo, únete a nuestro webinar "
    "gratuito https://example.com",
])
def test_busca_empleo_o_curso_sigue_fuera(texto):
    assert _vacante(texto)[1] == "busca empleo, curso o evento"


# 3. La empresa dicha de otra forma ────────────────────────────────────────────────────────────────────────────────

SIN_EMPRESA = {"author": {"name": "Ana Pérez", "info": "Reclutadora", "type": "profile"}}


@pytest.mark.parametrize("texto, empresa", [
    ("¡En Acme Pagos te estamos buscando! Buscamos Product Designer." + CIERRE, "Acme Pagos"),
    ("We're growing our design team at Acme Labs! Hiring a Product Designer, remote from Colombia. DM me.",
     "Acme Labs"),
])
def test_empresa_en_el_texto(texto, empresa):
    v, motivo = _vacante(texto, **SIN_EMPRESA)
    assert motivo == "" and v["empresa"] == empresa


@pytest.mark.parametrize("texto", [
    "¡Te estamos buscando! Buscamos Product Designer.",
    "¡En Medellín te estamos buscando! Buscamos Product Designer.",   # una ciudad no es la empresa
    "En Marketing te estamos buscando. Buscamos Product Designer.",  # un área tampoco
    "Únete a nuestro equipo en Bogotá! Buscamos Product Designer.",
])
def test_sin_empresa_es_confidencial_y_no_una_ciudad_ni_un_area(texto):
    # P-21.14 (decisión de Oscar, 30 nov): sin empresa nombrada, «Empresa confidencial (vía reclutador)».
    v, motivo = _vacante(texto + CIERRE, **SIN_EMPRESA)
    assert motivo == "" and v["empresa"] == EMPRESA_CONFIDENCIAL_POST

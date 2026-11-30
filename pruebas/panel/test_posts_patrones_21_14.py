"""P-21.14 (30 nov): arreglos de los patrones de la P-21.13 (6 posts reales de Oscar y 664 posts guardados). Cada regla
tiene un caso que entra y uno que sigue fuera. Sin red ni Apify: textos inventados a partir de casos reales
anonimizados (ningún nombre ni enlace de las muestras)."""
import re

import pytest

from buscador import apify, contrato, normalizar, paises, reclutadores, refuerzo, vacante
from buscador.fuentes import publicaciones_apify as pa
from panel.repositorio import hoy
from pruebas.panel.test_posts import VALIDAS, ClientePosts, _post
from pruebas.panel.test_posts_lugar_21_8 import _familia

ACTOR = "harvestapi/linkedin-post-search"


def _vacante(texto, **extra):
    return pa.a_vacante(_post(texto, **extra), VALIDAS, hoy())


def _autor(info, perfil="https://www.linkedin.com/in/reclutadora-ejemplo"):
    return {"author": {"name": "Persona Ejemplo", "info": info, "type": "profile", "linkedinUrl": perfil}}


# 1. La consulta de oficio + región acepta «remoto» ─────────────────────────────────────────────────────────────────

def _lo_trae(consulta, texto):
    """Cómo busca LinkedIn (aprox.): el término exacto, uno de los verbos y una de las palabras de la región."""
    t = normalizar.texto(texto)
    grupos = re.findall(r"\(([^)]*)\)", consulta)
    termino = re.search(r'"([^"]+)"', consulta).group(1)
    return normalizar.contiene_frase(t, normalizar.texto(termino)) and all(
        any(normalizar.contiene_frase(t, normalizar.texto(w)) for w in g.split(" OR ")) for g in grupos)


@pytest.mark.parametrize("texto", [
    # Lista los países sin decir «latam» (el n.º 2 de Oscar).
    "Vacante Senior Product Manager, remoto. Países elegibles: Argentina, Chile, Colombia, México y Perú.",
    # Solo «remota» y el país (el n.º 4 de Oscar).
    "Oportunidad: Product Manager, posición mayoritariamente remota desde Chile.",
])
def test_la_consulta_trae_posts_que_no_dicen_latam(texto):
    consulta = pa.consulta_oficio_latam("Product Manager")
    assert consulta == '(vacante OR buscamos OR busca OR oportunidad) "Product Manager" (latam OR remoto OR remota)'
    assert _lo_trae(consulta, texto)
    assert "latam" not in normalizar.texto(texto)  # antes la consulta exigía «latam»: se perdía


def test_la_consulta_sigue_sin_traer_presencial_ni_otro_oficio():
    consulta = pa.consulta_oficio_latam("Product Manager")
    assert not _lo_trae(consulta, "Vacante Product Manager 100% presencial en la oficina de Lima.")
    assert not _lo_trae(consulta, "Vacante Data Engineer remoto para LATAM.")


def test_mismas_consultas_que_antes():
    perfil = {"idiomas": ["es"], "modalidades": ["remoto"], "vive_en": "CO"}
    consultas = refuerzo.consultas_de_perfil(_familia(), perfil, "2027-01-01")
    assert len(consultas) == 3 and sum(q.endswith(pa.REGION_ES) for q in consultas) == 2
    assert "colombia" not in " ".join(consultas).lower()


def test_la_consulta_de_oficina_dice_tambien_buscando_sin_pasar_de_5_operadores():
    consulta = pa.consulta_post("Product Designer", "es")
    assert _lo_trae(consulta, "Acme está buscando Product Designer")
    assert not _lo_trae(consulta, "Me encanta ser Product Designer")
    for q in (consulta, pa.consulta_oficio_latam("Product Designer")):
        assert q.count(" OR ") <= 5


# 2. Empresa: nunca una palabra de puesto del titular ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("titular", [
    "Recruiter Freelance | Talent Acquisition End-to-End | Perfiles IT & Negocio",  # el n.º 3 de Oscar
    "Tech Recruiter | IT Talent Acquisition | Recrutamento de TI | LATAM | Remote",
    "Tech Recruiter | Headhunter | HRBP | RH | Talent Acquisition",
    "Psicóloga en Selección | Headhunter",
    "Licenciada en Psicología | Recursos Humanos",
    "Student at University",
    "Team Leader at Confidential Company",
    "Head of Product Design | Fintech e Banking | Design Systems",
    "Global Headhunter | Recruiter in Canada",
])
def test_el_titular_con_solo_palabras_de_puesto_no_da_empresa(titular):
    assert pa.empresa_de(_autor(titular)) == ""


@pytest.mark.parametrize("titular, empresa", [
    ("Talent Acquisition at Rappi", "Rappi"),
    ("Tech Recruiter | IT Talent Acquisition | Technical Recruiter at Acme Cloud | LATAM", "Acme Cloud"),
    ("Recruiter (IT and Non IT jobs) @ Ejemplo Consultancy", "Ejemplo Consultancy"),
    ("Co-Founder & Managing Partner @ DX3 Talent | Executive Search", "DX3 Talent"),
    ("Talent Acquisition Specialist en Tlnt Group", "Tlnt Group"),
    ("Lic. gestión deportiva | Grupo Ejemplo", "Grupo Ejemplo"),  # tramo con forma de empresa
    ("IT & UX/UI Recruiter at Satori México", "Satori México"),  # un país junto al nombre no lo anula
])
def test_la_empresa_real_del_titular_sigue_saliendo(titular, empresa):
    assert pa.empresa_de(_autor(titular)) == empresa


TEXTO_PM = ("Vacante: Senior Product Designer, 100% remoto desde Colombia o México. Experiencia con Figma y design "
            "systems. Envíame tu CV por mensaje privado.")


def test_sin_empresa_real_es_confidencial_via_reclutador_y_el_texto_la_puede_dar():
    v, motivo = _vacante(TEXTO_PM, **_autor("Recruiter | Talent Acquisition | Headhunter"))
    assert motivo == "" and v["empresa"] == vacante.EMPRESA_CONFIDENCIAL_POST  # antes: falsa o «sin empresa»
    v, motivo = _vacante("Acme Pagos busca Product Designer, 100% remoto desde Colombia. Envíame tu CV por mensaje.",
                         **_autor("Recruiter | Talent Acquisition | Headhunter"))
    assert motivo == "" and v["empresa"] == "Acme Pagos"


# 2a. Empresa confidencial (vía reclutador): decisión de Oscar, 30 nov (contrato v11) ──────────────────────────────

def _entregable(item):
    cruda, motivo = pa.a_vacante(item, VALIDAS, hoy())
    assert motivo == ""
    post = vacante.crear_post(cruda["titulo"], cruda["empresa"], cruda["enlace"], cruda["ubicacion"],
                              cruda["descripcion"], cruda["fecha"], cruda["remoto"], cruda["contacto"], hoy())
    return post, contrato.entregable_post(post)


def test_confidencial_con_contacto_del_autor_entra():
    post, motivo = _entregable(_post(TEXTO_PM, **_autor("Recruiter | Headhunter")))
    assert motivo == "" and post["tipo"] == "post" and post["empresa"] == vacante.EMPRESA_CONFIDENCIAL_POST
    assert post["contacto"]["perfil"].startswith("https://www.linkedin.com/in/")


def test_confidencial_sin_forma_de_contacto_sigue_fuera():
    item = _post(TEXTO_PM.replace("Envíame tu CV por mensaje privado.", "Postula ya."),
                 author={"name": "Persona", "info": "Recruiter | Headhunter", "type": "profile"})
    assert _entregable(item)[1] == "sin forma de contacto"


def test_confidenciales_de_distintos_autores_no_son_la_misma_vacante():
    items = [_de("reclutadora-a", 1, empresa="Headhunter"), _de("reclutadora-b", 2, empresa="Headhunter")]
    _, posts, _ = pa.buscar_posts(ClientePosts(items), ACTOR, ["q"], VALIDAS, hoy(), token="t",
                                  control_gasto=apify.Presupuesto({}, hoy()))
    assert len(posts) == 2 and {p["empresa"] for p in posts} == {vacante.EMPRESA_CONFIDENCIAL_POST}
    # El mismo autor con el mismo cargo y lugar en dos posts sí es la misma vacante.
    items = [_de("reclutadora-a", 1, empresa="Headhunter"), _de("reclutadora-a", 2, empresa="Headhunter")]
    _, posts, stats = pa.buscar_posts(ClientePosts(items), ACTOR, ["q"], VALIDAS, hoy(), token="t",
                                      control_gasto=apify.Presupuesto({}, hoy()))
    assert len(posts) == 1 and stats["descartadas"].get("repetido") == 1


def test_confidencial_no_busca_el_portal_ni_el_catalogo_de_una_empresa():
    from buscador import posts_completar

    class Completador(posts_completar.Completador):
        def __init__(self):
            self.probadas = []

        def ficha(self, urls, titulo, empresa, validas):
            return None

        def ya_en_catalogo(self, empresa, *a):
            self.probadas.append(empresa)
            return False

        def en_portal(self, empresa, *a):
            self.probadas.append(empresa)
            return None

        def a_tiempo(self):
            return True

    c = Completador()
    cruda = {"descripcion": TEXTO_PM, "titulo": "Product Designer", "empresa": vacante.EMPRESA_CONFIDENCIAL_POST}
    assert c.formales(cruda, [], VALIDAS) is None and c.probadas == []
    assert c.formales(dict(cruda, empresa="Acme Labs"), [], VALIDAS) is None and "Acme Labs" in c.probadas


def test_el_texto_tampoco_da_un_puesto_como_empresa():
    assert pa.empresa_en_texto("Talent Acquisition está buscando Product Designer") == ""
    assert pa.empresa_en_texto("Acme está buscando Product Designer") == "Acme"


# 2b. La misma vacante publicada por dos reclutadoras ───────────────────────────────────────────────────────────────

def _de(perfil, n, empresa="Acme Labs", texto=TEXTO_PM):
    return _post(texto, linkedinUrl=f"https://www.linkedin.com/posts/autor{n}_activity-73912345678901234{n}-abcd",
                 **_autor(f"Recruiter at {empresa}", f"https://www.linkedin.com/in/{perfil}"))


def test_dos_reclutadoras_con_la_misma_vacante_cuentan_una_vez():
    items = [_de("reclutadora-a", 1), _de("reclutadora-b", 2)]
    _, posts, stats = pa.buscar_posts(ClientePosts(items), ACTOR, ["q"], VALIDAS, hoy(), token="t",
                                      control_gasto=apify.Presupuesto({}, hoy()))
    assert len(posts) == 1 and stats["descartadas"].get("repetido") == 1


def test_otra_empresa_u_otro_cargo_no_es_repetido():
    otro = TEXTO_PM.replace("Senior Product Designer", "QA Engineer")
    items = [_de("a", 1), _de("b", 2, empresa="Otra Empresa Labs"), _de("c", 3, texto=otro)]
    _, posts, _ = pa.buscar_posts(ClientePosts(items), ACTOR, ["q"], VALIDAS, hoy(), token="t",
                                  control_gasto=apify.Presupuesto({}, hoy()))
    assert len(posts) == 3


def test_unir_posts_de_dos_corridas_junta_la_misma_vacante():
    a = {"id": "1", "titulo": "Senior Product Manager", "empresa": "Acme"}
    b = {"id": "2", "titulo": "Senior Product Manager", "empresa": "ACME S.A.S."}
    c = {"id": "3", "titulo": "Senior Product Manager", "empresa": vacante.EMPRESA_CONFIDENCIAL_POST,
         "contacto": {"perfil": "https://www.linkedin.com/in/a"}, "ubicacion": "Colombia"}
    d = dict(c, id="4", contacto={"perfil": "https://www.linkedin.com/in/b"})  # otro autor: otra vacante
    e = dict(c, id="5")  # mismo autor, cargo y lugar: la misma
    assert [p["id"] for p in reclutadores.unir_posts([a], [b, c, d, e])] == ["1", "3", "4"]
    assert vacante.clave_post(dict(c, contacto={})) == ""  # sin autor no se junta nada


# 3. El cargo de la oferta adjunta ─────────────────────────────────────────────────────────────────────────────────

TEXTO_ADJUNTA = ("¡Nueva oportunidad en Barcelona! Modalidad híbrida, para trabajar en nuestro design system con el "
                 "equipo de producto. Postula en el enlace o escríbeme.")


def test_sin_cargo_en_el_texto_usa_el_titulo_de_la_oferta_adjunta():
    assert _vacante(TEXTO_ADJUNTA)[1] == "sin cargo del mapa"
    v, motivo = _vacante(TEXTO_ADJUNTA, job={"title": "Product Designer",
                                             "linkedinUrl": "https://www.linkedin.com/jobs/view/4123456789/"})
    assert motivo == "" and v["titulo"] == "Product Designer"


def test_la_oferta_adjunta_de_otro_oficio_sigue_fuera():
    assert _vacante(TEXTO_ADJUNTA, job={"title": "Chef de cocina",
                                        "linkedinUrl": "https://www.linkedin.com/jobs/view/4123456789/"})[1] == \
        "sin cargo del mapa"


# 4. Una lista explícita de países manda sobre «LATAM» ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("lista", [
    "Países elegibles: Argentina, Chile, Colombia, Costa Rica, México, Paraguay, Perú y Uruguay.",
    "Países habilitados:\n• Argentina\n• Chile\n• Colombia\n• Costa Rica\n• México\n• Paraguay\n• Perú\n• Uruguay",
    "Eligible countries: Argentina, Chile, Colombia, Costa Rica, Mexico, Paraguay, Peru, Uruguay.",
])
def test_la_lista_de_paises_elegibles_manda_sobre_latam(lista):
    desc = f"Senior Product Manager\nModalidad: 100% remoto desde LATAM\n{lista}\nEnvía tu CV."
    r = paises.elegibles("Senior Product Manager", "", desc, True)
    assert sorted(r["paises"]) == ["AR", "CL", "CO", "CR", "MX", "PE", "PY", "UY"]
    assert "VE" not in r["paises"] and r["nota"] == paises.NOTA_LISTA_ELEGIBLE


def test_sin_lista_o_con_un_solo_pais_latam_sigue_igual():
    sin_lista = paises.elegibles("Product Manager", "", "Modalidad: 100% remoto desde LATAM. Envía tu CV.", True)
    assert {"VE", "GT", "CO"} <= set(sin_lista["paises"])
    uno = paises.elegibles("Product Manager", "",
                           "Modalidad: 100% remoto desde LATAM.\nPaíses elegibles: Colombia\nEnvía tu CV.", True)
    assert {"VE", "GT", "CO"} <= set(uno["paises"])


@pytest.mark.parametrize("texto", [
    # Una región no es una lista de países (medido en la bodega: una ficha formal de México se abría a 16 países).
    "Fully remote working arrangement for candidates based in eligible Latin American countries such as Mexico.",
    # Estados de EE. UU. («Georgia») no son países cubiertos.
    "Remote employment is limited to approved U.S. states. Eligible locations include Alabama, Georgia, Florida.",
])
def test_una_region_o_estados_no_son_una_lista_de_paises(texto):
    assert paises.lista_elegible(texto) == []


def test_una_exclusion_no_es_la_lista():
    assert paises.lista_elegible("Eligible countries: all of LATAM except Brazil and Venezuela") == []
    assert paises.lista_elegible("Países elegibles: todos menos Venezuela y Cuba") == []


def test_la_lista_no_toca_una_remota_de_fuera_ni_quita_el_pais_del_aviso():
    eeuu = paises.elegibles("Product Manager", "Remote, United States",
                            "Eligible locations: Arizona, California, New Mexico, Puerto Rico, Texas.", True)
    assert eeuu["nota"] != paises.NOTA_LISTA_ELEGIBLE and "MX" not in eeuu["paises"]
    chile = paises.elegibles("Product Manager", "Remoto, Chile",
                             "Remoto desde LATAM.\nPaíses elegibles: Argentina, Uruguay.", True)
    assert chile["nota"] != paises.NOTA_LISTA_ELEGIBLE


def test_senior_y_junior_o_dos_paises_no_son_el_mismo_post():
    base = {"empresa": "Acme", "titulo": "Senior UX Designer", "ubicacion": "Colombia"}
    assert vacante.clave_post(base) != vacante.clave_post(dict(base, titulo="Junior UX Designer"))
    assert vacante.clave_post(base) != vacante.clave_post(dict(base, ubicacion="México"))


# 5. Siglas bien escritas en el título ─────────────────────────────────────────────────────────────────────────────

def test_ui_designer_se_escribe_con_mayusculas():
    assert pa.cargo_de("Buscamos UI Designer para nuestro equipo remoto", VALIDAS) == "UI Designer"
    assert pa.cargo_de("Buscamos Product Designer para nuestro equipo", VALIDAS) == "Product Designer"

"""P-16.5 (decisiones de Oscar, 28 nov): las tres reglas de lugar que dejó la auditoría de la 16.4.

a) Una remota que nombra UN solo país y nada más («Remote, USA») sigue siendo solo para ese país.
b) Una franja horaria sin exigir residencia, permiso de trabajo ni país («within CET», «GMT-5», «US time zones»,
   «overlap with EST») abre la remota a quien vive en un huso a 3 h o menos de esa franja (zona del país donde vive o
   las que marcó en el perfil). Sin zona conocida, no abre.
c) «Work from anywhere», «from anywhere», «anywhere in the world» o «desde cualquier lugar» en la DESCRIPCIÓN marcan la
   remota como de alcance mundial, salvo negación, beneficio o restricción en el mismo texto.

Cada caso «abre» fallaba antes del cambio. Textos genéricos, sin datos de clientes ni enlaces reales.
"""
import pytest

from buscador import bodega, paises, vacante
from buscador.fuentes import getonbrd
from buscador.medicion import perfil
from panel.afinidad import lugar
from panel.modelos import Perfil

RELLENO = " We build digital products for clients across many industries and care about quality. "


def leida(ubicacion, descripcion, titulo="Product Designer", remoto=True):
    e = paises.elegibles(titulo, ubicacion, RELLENO + descripcion + RELLENO, remoto=remoto)
    return {**e, "confianza_pais": e["confianza"], "nota_pais": e["nota"], "ubicacion": ubicacion}


def persona(pais, **extra):
    return Perfil.model_validate({**perfil(pais), **extra})


def pasa(ubicacion, descripcion, pais, **extra):
    """¿El paso del lugar de la selección (`panel.afinidad.lugar`) acepta la remota para quien vive en `pais`?"""
    return not lugar(leida(ubicacion, descripcion), persona(pais, **extra))[0]


# ── a) Un solo país y nada más: solo ese país ──────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("ubicacion", ["Remote, USA", "Remote · United States", "United States (Remote)"])
def test_a_una_remota_de_un_solo_pais_sigue_siendo_de_ese_pais(ubicacion):
    v = leida(ubicacion, "Fully remote team. Great benefits.")
    assert paises.abiertos(v)[0] == {"US"} and not paises.abiertos(v)[1] and not v.get("franja_utc")
    assert not pasa(ubicacion, "Fully remote team. Great benefits.", "MX")
    assert pasa(ubicacion, "Fully remote team. Great benefits.", "US")


# ── b) Franja horaria sin residencia ───────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("ubicacion, descripcion, pais", [
    ("Remote, United States", "Schedule: 9am - 5pm EST, Monday to Friday.", "CO"),
    ("Remote, USA", "You must overlap at least 4 hours with Pacific Time.", "MX"),
    ("Remote, Canada", "You will work within US time zones.", "PE"),
    ("Remote, USA", "Working hours: GMT-5.", "AR"),
    ("Remote, United Kingdom", "Overlap with EST is required for daily standups.", "AR"),
    ("Remote, Germany", "This role is remote within CET.", "ES"),
    ("Remote, Poland", "The team works in UTC+1 to UTC+2.", "ES"),
    ("Remote, United States", "Hours: 8:00 - 17:00 est, with some flexibility.", "CO"),
    ("Remote", "You must overlap with EST hours.", "CO"),  # sin país: antes solo con el horario marcado
])
def test_b_la_franja_sin_residencia_abre_a_husos_cercanos(ubicacion, descripcion, pais):
    assert pasa(ubicacion, descripcion, pais)
    assert not pasa(ubicacion, "Fully remote team.", pais)  # sin la franja, no


@pytest.mark.parametrize("ubicacion, descripcion, pais", [
    ("Remote, USA", "Hours: 9am - 5pm EST.", "ES"),          # 6 h de diferencia
    ("Remote, USA", "Hours: 9am - 5pm PST.", "AR"),          # 5 h
    ("Remote, Germany", "This role is remote within CET.", "MX"),
])
def test_b_la_franja_no_abre_lejos(ubicacion, descripcion, pais):
    assert not pasa(ubicacion, descripcion, pais)


def test_b_la_franja_es_la_nominal_y_el_margen_de_3_horas():
    v = leida("Remote, USA", "Hours: 9am - 5pm EST.")
    assert v["franja_utc"] == [-5, -5]
    assert paises.franja_cerca(v["franja_utc"], [-2]) and not paises.franja_cerca(v["franja_utc"], [-1.5])
    assert leida("Remote, USA", "Work within US time zones.")["franja_utc"] == [-8, -5]


@pytest.mark.parametrize("ubicacion, prueba", [("Remote", "Remota con horario compatible"),
                                               ("Remote, Colombia", "Remota abierta a su país")])
def test_b_la_prueba_dice_por_que_le_llega(ubicacion, prueba):
    assert lugar(leida(ubicacion, "You must overlap with EST hours."), persona("CO")) == ([], prueba)


def test_b_sin_zona_conocida_no_abre_y_el_horario_marcado_si():
    # Japón no tiene zona en los datos (`datos/paises.yaml` solo trae la de los países cubiertos).
    assert not pasa("Remote, Germany", "This role is remote within CET.", "JP")
    assert pasa("Remote, Germany", "This role is remote within CET.", "JP", acepta_horario=["UTC+1"])


@pytest.mark.parametrize("ubicacion, descripcion", [
    ("Remote, USA", "Candidates must reside in the United States. Hours: 9am - 5pm EST."),
    ("Remote, USA", "Must be located in the US and work EST hours."),
    ("Remote, USA", "You must be in the US. Core hours 9am - 5pm EST."),
    ("Remote, USA", "Only candidates in the United States will be considered. EST hours."),
    ("Remote, USA", "This role is for US residents only. EST hours."),
    ("Remote, USA", "You must have work authorization in the US. Overlap with EST."),
    ("Remote, USA", "Applicants must be authorized to work in the United States. EST hours."),
    ("Remote, USA", "We are unable to offer visa sponsorship. Hours: 9am - 5pm EST."),
    ("Remote, USA", "US citizenship is required for this role. EST hours."),
    ("Remote, USA", "Must hold an active security clearance. EST hours."),
    ("Remote, USA", "W2 employees only. EST hours."),
    ("Remote, USA (US only)", "Hours: 9am - 5pm EST."),
    ("Remote, USA", "Candidates based in the United States. Hours: 9am - 5pm EST."),
    ("Remote, España", "Necesitas permiso de trabajo en España. Horario GMT-5."),
])
def test_b_la_franja_con_residencia_permiso_o_pais_no_abre(ubicacion, descripcion):
    v = leida(ubicacion, descripcion)
    assert not v.get("franja_utc")
    assert not pasa(ubicacion, descripcion, "CO")


@pytest.mark.parametrize("ubicacion, descripcion", [
    ("Colombia", "Rol con base en Colombia, en horario COT (UTC-5)."),
    ("Remote, USA", "Based in the US, with working hours that overlap US Eastern time (EST)."),
    ("Detroit, MI, USA", "Fully remote and can be based anywhere in the Eastern time zone of the USA."),
    ("Remote, USA", "Location: Remote (US). Schedule: 9am - 6pm EST."),
    ("Remote, Poland", "It can be executed from anywhere in Europe and the US East Coast, in GMT-5 to GMT+1."),
])
def test_b_el_pais_donde_vive_o_la_ubicacion_del_texto_cierran_la_franja(ubicacion, descripcion):
    v = leida(ubicacion, descripcion)
    assert not v.get("franja_utc") and not pasa(ubicacion, descripcion, "PE")


# Thermos: frases de residencia o contratación que la lista de `_RESTRINGE` no lee. Ninguna abre por franja.
@pytest.mark.parametrize("ubicacion, descripcion, pais", [
    ("Remote, United States", "Applicants must be residents of the United States. Schedule 9am-5pm EST.", "CO"),
    ("Remote, United States", "This role is open to residents of the United States. Schedule 9am-5pm EST.", "MX"),
    ("Remote, United States", "Only US applicants will be considered. Schedule 9am-5pm EST.", "CO"),
    ("Remote, United States", "We are only able to hire in the United States. Schedule 9am-5pm EST.", "PE"),
    ("Remote, United States", "Candidates residing outside the US will not be considered. 9am-5pm EST.", "CO"),
    ("Remote, United States", "We are unable to consider candidates outside of the United States. EST.", "CO"),
    ("Remote, United States", "Must be a resident of the US. Schedule 9am-5pm EST.", "CO"),
    ("Remote, United States", "Must be a U.S. person as defined by ITAR. Schedule 9am-5pm EST.", "CO"),
    ("Remote, United States", "Looking for a US-based Senior Designer. Schedule 9am-5pm EST.", "CO"),
    ("Remote, Canada", "Pacific Time hours. This position requires you to live in Canada.", "MX"),
    ("Remote, United Kingdom", "UK hours (GMT+0). You must have the right to live and work in the UK.", "ES"),
])
def test_b_cualquier_mencion_de_residencia_cierra_la_franja(ubicacion, descripcion, pais):
    assert not leida(ubicacion, descripcion).get("franja_utc") and not pasa(ubicacion, descripcion, pais)


@pytest.mark.parametrize("descripcion", [
    "Puedes trabajar desde cualquier lugar. Solo residentes de Mexico.",
    "Puedes trabajar desde cualquier lugar. Es requisito radicar en Mexico.",
    "Work from anywhere! Applicants must be residents of Mexico.",
    "Work from anywhere in the world, as long as you live in Mexico.",
    "Work from anywhere you want, within the EU.",
])
def test_c_la_residencia_en_el_mismo_texto_no_deja_mundial(descripcion):
    v = leida("Remote, Mexico", descripcion)
    assert not v["alcance_mundial"] and not pasa("Remote, Mexico", descripcion, "JP")


@pytest.mark.parametrize("ubicacion, descripcion", [
    ("Remote, United States", "Work remotely from anywhere. Open to residents of the United States."),
    ("Remote, United States", "Work from anywhere! Applicants must be residents of the United States."),
    ("Remote", "Work from anywhere you want, within the EU."),
])
def test_c_tampoco_abre_los_paises_cubiertos_con_residencia(ubicacion, descripcion):
    """Antes de P-16.5 esto ya abría a LATAM y España («contratación remota explícita» o la letra pequeña)."""
    assert not pasa(ubicacion, descripcion, "MX") and not pasa(ubicacion, descripcion, "CO")


@pytest.mark.parametrize("texto", ["Un Bac+5 est requis pour ce poste.", "Une équipe de 50 est là.",
                                   "We work across Latin American time zones."])
def test_b_numeros_y_regiones_que_no_son_la_franja_de_eeuu(texto):
    assert leida("Remote, France", texto)["franja_utc"] is None


def test_b_la_franja_no_abre_desde_el_titulo_que_exige_el_pais():
    v = leida("Remote", "Hours: 9am - 5pm EST.", titulo="Product Designer (USA-based)")
    assert not v.get("franja_utc") and lugar(v, persona("CO"))[0]


@pytest.mark.parametrize("texto", [
    "Chez nous, c'est le produit qui est au centre. Le poste est base a Paris.",  # «est» en francés no es un horario
    "Founded in 2010 (est. 2010), we build products.",
    "Our office is in Roma est",
])
def test_b_est_sin_contexto_de_hora_no_es_una_franja(texto):
    assert leida("Remote, France", texto)["franja_utc"] is None


def test_b_solo_para_remotas():
    v = leida("Hybrid - New York, NY", "Hybrid role. Hours: 9am - 5pm EST.", remoto=None)
    assert v["modalidad"] == "hibrido" and not v.get("franja_utc")


@pytest.mark.parametrize("modalidad, extra, exige", [
    ("remote_local", {"location_tenants": {"data": [{"attributes": {"name": "Chile"}}]}}, True),
    ("fully_remote", {"remote_zone": "Chile"}, True),
    ("fully_remote", {}, False),
])
def test_b_get_on_board_que_exige_vivir_alli_no_abre(modalidad, extra, exige):
    """Get on Board «remote_local» y «fully_remote» con zona: el portal dice que hay que vivir allí."""
    crudo = getonbrd.vacante({"attributes": {"title": "Product Designer", "remote_modality": modalidad, **extra,
                                             "description": "Horario GMT-3. Trabaja desde cualquier lugar. " * 10},
                              "links": {"public_url": "https://www.getonbrd.com/jobs/design/product-designer-acme"}})
    v = vacante.crear(crudo["titulo"], "Acme", crudo["enlace"], crudo["fuente"], ubicacion=crudo["ubicacion"],
                      descripcion=crudo["descripcion"], remoto=crudo["remoto"])
    abre = not exige
    assert bool(v.get("franja_utc")) is abre
    assert (not lugar(v, persona("AR"))[0]) is abre  # Argentina queda a 0 h de GMT-3
    assert bool(vacante.reetiquetar(dict(v)).get("franja_utc")) is abre


def test_b_lo_que_confirmo_el_operador_no_se_amplia():
    v = vacante.crear("Product Designer", "Acme", "https://jobs.example.org/acme/3", "Portales de empresas",
                      ubicacion="Remote", descripcion=RELLENO * 4 + "Hours: 9am - 5pm EST.", remoto=True)
    assert v["franja_utc"]
    from buscador.confirmar_ubicacion import aplicar_operador
    aplicar_operador([v], {v["id"]: {"paises": ["CO"]}})
    assert not v.get("franja_utc") and lugar(v, persona("PE"))[0] and not lugar(v, persona("CO"))[0]


def test_b_combinar_solo_conserva_la_franja_si_todas_las_observaciones_la_traen():
    libre = paises.elegibles("Product Designer", "Remote, USA", RELLENO + "Hours: 9am - 5pm EST.", remoto=True)
    cerrada = paises.elegibles("Product Designer (US only)", "Remote, USA", RELLENO + "Hours: 9am - 5pm EST.",
                               remoto=True)
    assert libre["franja_utc"] and not cerrada["franja_utc"]
    assert paises.combinar([libre, libre])["franja_utc"] == [-5, -5]
    assert paises.combinar([libre, cerrada])["franja_utc"] is None


def test_b_la_admision_conserva_la_franja_si_algun_perfil_vive_cerca(monkeypatch):
    v = leida("Remote, Canada", "Overlap with EST is required.")
    monkeypatch.setattr(bodega, "_config_operativa", {"paises_objetivo_mundo": ["CO"], "zonas_objetivo": [-5]})
    assert bodega._sirve_a_perfiles(v)
    monkeypatch.setattr(bodega, "_config_operativa", {"paises_objetivo_mundo": ["ES"], "zonas_objetivo": [1]})
    assert not bodega._sirve_a_perfiles(v)


def test_b_zonas_objetivo_del_panel():
    from panel import ejecutor
    from panel.modelos import Configuracion
    base = perfil("CO")
    cfg = Configuracion.model_validate({
        "clientes": [{"id": base["cliente_id"], "nombre": "Cliente ficticio"}],
        "cargos": [{"id": base["cargo_id"], "nombre": "Product Designer", "cupo": 5}],
        "perfiles": [base, {**perfil("JP"), "id": "00000000-0000-0000-0000-0000000000aa", "acepta_horario": ["UTC+9"]},
                     {**perfil("ES", modalidades=("presencial",), ciudades=("Madrid",)),
                      "id": "00000000-0000-0000-0000-0000000000bb"}]})
    assert ejecutor.zonas_objetivo(cfg) == [-5, 9]  # ES no acepta remoto


def test_b_publica_la_franja_solo_si_la_hay():
    libre = vacante.crear("Product Designer", "Acme", "https://jobs.example.org/acme/1", "Portales de empresas",
                          ubicacion="Remote, USA", descripcion=RELLENO * 4 + "Hours: 9am - 5pm EST.", remoto=True)
    cerrada = vacante.crear("Product Designer", "Acme", "https://jobs.example.org/acme/2", "Portales de empresas",
                            ubicacion="Remote, USA", descripcion=RELLENO * 4, remoto=True)
    assert vacante.publica(libre)["franja_utc"] == [-5, -5]
    assert "franja_utc" not in vacante.publica(cerrada) and "franja_utc" not in cerrada


# ── c) «From anywhere» en la descripción: alcance mundial ──────────────────────────────────────────────────────────
@pytest.mark.parametrize("ubicacion, descripcion", [
    ("Remote, United States", "This is a fully remote role: you can work from anywhere."),
    ("Remote, USA", "100% remote work (from anywhere)."),
    ("Germany", "Remote position. Work from anywhere in the world."),
    ("Remote, Canada", "You can be based anywhere in the world."),
    ("Colombia", "Modalidad 100% remota: puedes trabajar desde cualquier lugar."),
    ("México", "Trabajo remoto desde cualquier parte del mundo."),
    ("Remote, Global", "We hire globally. We believe you can do your best work from anywhere."),
])
def test_c_desde_cualquier_lugar_en_la_descripcion_es_mundial(ubicacion, descripcion):
    v = leida(ubicacion, descripcion)
    assert paises.abiertos(v)[1] and v["alcance_mundial"]
    for pais in ("JP", "MX", "ES"):
        assert pasa(ubicacion, descripcion, pais)


@pytest.mark.parametrize("ubicacion, descripcion", [
    ("Remote, USA", "You can work remotely from anywhere in the US."),
    ("Remote, Spain", "100% remote: work from anywhere within your country of residence."),
    ("Remote, USA", "Benefits: work from anywhere for up to 4 weeks a year."),
    ("Colombia", "Beneficios: hasta tres meses al año trabajando desde cualquier parte del mundo."),
    ("Remote, USA", "This is not a work from anywhere role."),
    ("Remote, USA", "Work from anywhere is not possible for this position."),
    ("Remote, USA", "Our product empowers teams to work together in real time from anywhere in the world."),
    ("Remote, USA", "Great ideas can come from anywhere."),
    ("Remote, USA", "Work from anywhere. Must be authorized to work in the United States."),
    ("Remote, USA", "Work from anywhere. Candidates must reside in Canada or the US."),
    ("Remote, USA", "Perks: remote-first culture, work from anywhere!"),
    ("Remote, USA", "Customers can pay from anywhere in the world with our app."),
    ("Remote, USA", "We are a top 5 company for work from anywhere jobs (2025)."),
])
def test_c_negacion_beneficio_restriccion_o_frase_de_empresa_no_es_mundial(ubicacion, descripcion):
    v = leida(ubicacion, descripcion)
    assert not paises.abiertos(v)[1]
    assert not pasa(ubicacion, descripcion, "JP")
    if ubicacion.startswith("Remote, USA"):  # tampoco abre los países cubiertos (antes sí, por «work from anywhere»)
        assert not pasa(ubicacion, descripcion, "MX") and not pasa(ubicacion, descripcion, "ES")


@pytest.mark.parametrize("observacion", [
    ("https://www.getonbrd.com/jobs/design/product-designer-acme", {"ubicacion": "Remote - Chile"}),
    ("vacante-1#operador", {"ubicacion": "Chile", "fuente": "operador"}),
])
def test_c_una_observacion_que_exige_el_lugar_cierra_las_demas(observacion):
    """La misma vacante vista en LinkedIn («Remote») y en Get on Board o confirmada por el operador («Chile»)."""
    url, o = observacion
    lugares = {"https://www.linkedin.com/jobs/view/1": {"titulo": "Product Designer", "ubicacion": "Remote",
                                                        "remoto": True},
               url: {"titulo": "Product Designer", "remoto": True, **o}}
    v = vacante._evaluar_lugares(lugares, RELLENO + "Fully remote: you can work from anywhere. Hours: GMT-3.")
    assert not v["alcance_mundial"] and not v["franja_utc"]


def test_c_solo_para_remotas():
    v = leida("Hybrid - Madrid", "Hybrid role in Madrid. Work from anywhere on Fridays.", remoto=None)
    assert v["modalidad"] == "hibrido" and not v["alcance_mundial"]


def test_c_la_ubicacion_acotada_sigue_mandando():
    assert not paises.abiertos(leida("Anywhere in Belgium", "Work from anywhere."))[1]

"""P-20.7 (decisión de Oscar, 30 nov): «los posts probablemente no tengan toda la información, hay que flexibilizarlos
frente a los requerimientos del perfil».

Sin red ni Apify (posts inventados): lo que el post no dice es «sin dato» y va «sin confirmar» con la lista de lo que
falta; lo que dice y contradice el perfil lo descarta; el cargo, el contacto y la fecha no se relajan."""
from buscador import bodega, contrato, medicion_apify, paises, vacante
from buscador.fuentes import publicaciones_apify as pa
from panel import afinidad, borradores
from panel.repositorio import configuracion_demo, hoy
from pruebas.panel.test_posts import VALIDAS, _post

ENLACE = "https://www.linkedin.com/posts/reclutadora_hiring-activity-7391234567890123456-abcd"
CONTACTO = {"perfil": "https://www.linkedin.com/in/reclutadora-ejemplo"}
SIN_REQUISITOS = ("¡Estamos contratando! Buscamos Product Designer para trabajar 100% remoto desde Colombia. "
                  "Experiencia con Figma y design systems. Envíame tu CV por DM.")
SENIOR = ("¡Estamos contratando! Buscamos Senior Product Designer con 8 años de experiencia para trabajar 100% remoto "
          "desde Colombia. Envíame tu CV por DM.")
EN_INGLES = ("We are hiring! We are looking for a Product Designer to work fully remote from Colombia. Experience "
             "with Figma and design systems required. Send me your CV by DM.")
SIN_MODALIDAD = ("¡Estamos contratando! Buscamos Product Designer en Colombia. Experiencia con Figma y design "
                 "systems. Envíame tu CV por DM.")
PRESENCIAL_LIMA = ("¡Estamos contratando! Buscamos Product Designer, 100% presencial en Lima. Experiencia con Figma y "
                   "design systems. Envíame tu CV por DM.")
SIN_IDIOMA = "Product Designer Colombia Figma DM CV UX UI 100% remoto design systems portfolio Rappi Rappi Rappi xx"


def _post_de(texto, ubicacion="Colombia", remoto=True, titulo="Product Designer"):
    post = vacante.crear_post(titulo, "Rappi", ENLACE, ubicacion, texto, hoy(), remoto, CONTACTO, hoy())
    assert post and not contrato.entregable_post(post)  # el post en sí es entregable: cargo, empresa, contacto, fecha
    return post


def _perfil(**cambios):
    p = configuracion_demo()["perfiles"][0]  # vive en CO, solo remoto, inglés B2, sin aceptar «sin dato»
    p.update(cambios)
    return p


# ── Lo que el post no dice ─────────────────────────────────────────────────────────────────────────────────────────

def test_sin_experiencia_ni_ingles_para_quien_no_acepta_sin_dato_es_apto_sin_confirmar():
    post = _post_de(SIN_REQUISITOS)
    perfil = _perfil(experiencia_anos=6, ingles_maximo="B2")
    assert not perfil["aceptar_experiencia_sin_dato"] and not perfil["aceptar_ingles_sin_dato"]
    r = afinidad.evaluar_post(post, perfil, hoy())
    assert r["compatible"] and r["faltan"] == ["experiencia", "inglés"]
    assert afinidad.PREFIJO_SIN_DATO + "experiencia, inglés" in r["pruebas"] and "No dice: experiencia, inglés" in r["avisos"]
    # Nunca descartaron (§5): se marcan, pero no gastan el tope diario de «sin confirmar».
    assert not r["tolerada"]
    # Quien acepta «sin dato» no los ve como faltantes; no se inventa nada en el post.
    r = afinidad.evaluar_post(post, _perfil(experiencia_anos=6, aceptar_experiencia_sin_dato=True,
                                            aceptar_ingles_sin_dato=True), hoy())
    assert r["compatible"] and r["faltan"] == [] and post["anos_min"] is None and post["ingles"] == ""


def test_salario_y_contrato_que_no_dice_quedan_sin_dato():
    perfil = _perfil(ingles_maximo="sin_filtro", experiencia_min=None, experiencia_max=None, restricciones=[
        {"tipo": "salario_minimo", "monto": 2000, "moneda": "USD", "periodo": "month"},
        {"tipo": "contrato", "tipos": ["freelance"]}])
    r = afinidad.evaluar_post(_post_de(SIN_REQUISITOS), perfil, hoy())
    assert r["compatible"] and r["faltan"] == ["salario", "contrato"]


def test_sin_modalidad_con_su_pais_llega_a_quien_solo_acepta_remoto_y_gasta_el_tope():
    post = _post_de(SIN_MODALIDAD, remoto=None)
    assert post["modalidad"] == "presencial" and afinidad.modalidad_del_post(post) == ""  # presencial por defecto
    assert not afinidad.evaluar(post, _perfil(), hoy())["compatible"]  # antes: descartado por «modalidad diferente»
    r = afinidad.evaluar_post(post, _perfil(), hoy())
    assert r["compatible"] and r["tolerada"] and r["faltan"][0] == "modalidad"
    # Para quien solo acepta oficina en su ciudad: le falta además la ciudad (la oficina no la dice).
    oficina = _perfil(ubicaciones=[{"paises": ["CO"], "ciudades": ["Bogotá"], "modalidades": ["presencial"]}])
    r = afinidad.evaluar_post(post, oficina, hoy())
    assert r["compatible"] and r["tolerada"] and r["faltan"][:2] == ["modalidad", "ciudad"]
    assert afinidad.MOTIVO_SIN_DATO[afinidad.MOTIVO_CIUDAD_SIN_CONFIRMAR] == "ciudad"


def test_post_sin_lugar_ni_modalidad_no_llega_a_quien_solo_acepta_oficina():
    post = dict(_post_de(SIN_MODALIDAD, remoto=None), ubicacion_sin_confirmar=True, confianza_pais="baja", paises=[],
                ubicacion="", modalidad="")
    oficina = _perfil(ubicaciones=[{"paises": ["CO"], "ciudades": ["Bogotá"], "modalidades": ["presencial"]}])
    assert not afinidad.evaluar_post(post, oficina, hoy())["compatible"]  # P-16.2: solo se prueba remoto
    r = afinidad.evaluar_post(post, _perfil(), hoy())
    assert r["compatible"] and r["tolerada"] and r["faltan"][:2] == ["país", "modalidad"]


def test_idioma_que_no_se_puede_saber_es_sin_dato_y_otro_alfabeto_no():
    post = _post_de(SIN_IDIOMA)
    assert post["idioma"] == ""
    r = afinidad.evaluar_post(post, _perfil(idiomas=["es"]), hoy())
    assert r["compatible"] and r["tolerada"] and "idioma" in r["faltan"]
    otro = dict(post, _descripcion="Мы ищем дизайнера продукта для удаленной работы в нашей команде " * 3)
    assert contrato.entregable_post(otro) == "idioma fuera del contrato"
    assert contrato.entregable_post(dict(post, idioma="pt")) == "idioma fuera del contrato"


# ── Lo que el post sí dice: nunca más estricto que una vacante normal ──────────────────────────────────────────────────────────────────

def test_senior_8_anos_para_un_junior_es_apto_y_va_detras():
    post = _post_de(SENIOR, titulo="Senior Product Designer")
    assert post["anos_min"] == 8
    junior = _perfil(experiencia_anos=1)
    assert afinidad.evaluar(post, junior, hoy())["compatible"]  # en una vacante normal, el junior la recibe (v22)
    r = afinidad.evaluar_post(post, junior, hoy())
    assert r["compatible"] and r["motivos"] == [] and "experiencia" not in r["faltan"]
    assert r["incumple"] == [afinidad.MOTIVO_EXPERIENCIA_MAYOR] and "Pide 8 años de experiencia" in r["avisos"]
    completo = afinidad.evaluar_post(_post_de(SIN_REQUISITOS), junior, hoy())
    assert afinidad.faltas(r) == 1 > afinidad.faltas(completo) == 0  # va detrás del que encaja en todo
    # Pedir menos años que los del perfil sigue solo ordenando.
    assert afinidad.evaluar_post(_post_de(SENIOR.replace("8 años", "2 años")), _perfil(experiencia_anos=10),
                                 hoy())["compatible"]


def test_en_ingles_para_quien_solo_acepta_espanol_no_es_apto():
    post = _post_de(EN_INGLES)
    assert post["idioma"] == "en"
    r = afinidad.evaluar_post(post, _perfil(idiomas=["es"]), hoy())
    assert not r["compatible"] and r["motivos"] == ["idioma del aviso diferente"]


def test_solo_presencial_en_otro_pais_para_quien_solo_acepta_remoto_no_es_apto():
    post = _post_de(PRESENCIAL_LIMA, ubicacion="Lima, Perú", remoto=None)
    assert afinidad.modalidad_del_post(post) == "presencial"
    assert not afinidad.evaluar_post(post, _perfil(), hoy())["compatible"]
    # También en su país: «presencial» dicho en el texto no se perdona a quien solo acepta remoto.
    bogota = _post_de(PRESENCIAL_LIMA.replace("Lima", "Bogotá"), remoto=None)
    assert afinidad.modalidad_del_post(bogota) == "presencial"
    assert not afinidad.evaluar_post(bogota, _perfil(), hoy())["compatible"]
    # Y una oficina que no dice dónde es no le llega a quien solo acepta oficina (P-16.2).
    sin_lugar = dict(bogota, ubicacion_sin_confirmar=True, confianza_pais="baja", paises=[], ubicacion="", modalidad="")
    oficina = _perfil(ubicaciones=[{"paises": ["CO"], "ciudades": ["Bogotá"], "modalidades": ["presencial"]}])
    assert not afinidad.evaluar_post(sin_lugar, oficina, hoy())["compatible"]


def test_lo_que_solo_ordena_en_una_vacante_tambien_solo_ordena_en_un_post():
    perfil = _perfil(experiencia_anos=10, restricciones=[{"tipo": "palabras", "palabras": ["figma"]},
                                                         {"tipo": "salario_minimo", "monto": 5000, "moneda": "USD"}])
    post = _post_de(SIN_REQUISITOS + " Salario: USD 1000 al mes. Requisito: 3 años de experiencia.")
    normal = afinidad.evaluar(post, perfil, hoy())
    assert normal["compatible"] and normal["incumple"]
    r = afinidad.evaluar_post(post, perfil, hoy())
    assert r["compatible"] and r["incumple"] == normal["incumple"] and r["motivos"] == []


# ── No se relaja: cargo, contacto, fecha ───────────────────────────────────────────────────────────────────────────

def test_sin_cargo_no_es_apto():
    cruda, motivo = pa.a_vacante(_post("¡Estamos contratando! Buscamos talento para trabajar 100% remoto desde "
                                       "Colombia. Envíame tu CV por DM o a talento@example.com"), VALIDAS, hoy())
    assert cruda is None and motivo == "sin cargo del mapa"
    # Un post cuyo título no es el cargo de la persona no le llega aunque encaje en lo demás.
    post = _post_de(SIN_REQUISITOS)
    cargo = configuracion_demo()["cargos"][0]
    assert afinidad.encaja_asignada(post, _perfil(), cargo, hoy())["compatible"]
    r = afinidad.encaja_asignada(dict(post, titulo="Contador Público"), _perfil(), cargo, hoy())
    assert not r["compatible"] and afinidad.MOTIVO_TITULO_AJENO in r["motivos"]


def test_sin_contacto_o_con_fecha_estimada_sigue_fuera():
    post = _post_de(SIN_REQUISITOS)
    assert contrato.entregable_post(dict(post, contacto={})) == "sin forma de contacto"
    assert contrato.entregable_post(dict(post, fecha_estimada=True)) == "fecha de publicación sin confirmar"
    assert not afinidad.evaluar_post(dict(post, fecha_estimada=True), _perfil(), hoy())["compatible"]


def test_modalidad_de_siempre_no_cambia():
    assert paises.modalidad("Product Designer", "Colombia") == "presencial"
    assert paises.modalidad("", "") == "sin dato"
    assert paises.modalidad_dicha("Product Designer", "Colombia") == ""
    assert paises.modalidad_dicha("Product Designer", "Colombia", "Trabajo 100% remoto") == "remoto"


# ── Lo ve el cliente y se mide ─────────────────────────────────────────────────────────────────────────────────────

def test_el_whatsapp_dice_lo_que_falta():
    v = {"tipo": "post", "titulo": "Product Designer", "empresa": "Rappi", "enlace": ENLACE, "contacto": {},
         "post_ubicacion": "sin_confirmar", "post_sin_dato": ["país", "modalidad", "experiencia"]}
    linea = borradores._linea(1, v)
    assert "(no dice dónde es: pregúntalo)" in linea and "(no dice modalidad, experiencia: pregúntalo)" in linea
    assert linea.startswith("1. 📣 Post · Product Designer · Rappi")  # la etiqueta de post, bien visible
    assert "(no dice" not in borradores._linea(1, dict(v, post_ubicacion="", post_sin_dato=[]))
    # Lo que no encaja (solo ordena) también va en la nota; el «No dice» no se repite.
    linea = borradores._linea(1, dict(v, avisos=["Pide 8 años de experiencia", "No dice: modalidad, experiencia"]))
    assert "(ojo: Pide 8 años de experiencia)" in linea and linea.count("no dice modalidad") == 1


def test_la_salud_mide_motivos_antes_y_despues_y_lo_que_falta():
    cfg = configuracion_demo()
    perfil = _perfil(experiencia_anos=1)
    rol = {"id": "cargo:x", "_perfiles": [perfil], "_cargo": cfg["cargos"][0], "_hoy": hoy()}
    posts = [_post_de(SIN_MODALIDAD, remoto=None), _post_de(SENIOR, titulo="Senior Product Designer"),
             _post_de(EN_INGLES)]
    salud = {}
    bodega.medir_posts_sin_dato(salud, posts, [rol])
    m = salud[medicion_apify.SALUD_POSTS]
    assert m["posts_pares"] == 3 and m["posts_aptos_antes"] == 2 and m["posts_aptos"] == 3
    assert m["posts_motivos_antes"] == {"modalidad diferente": 1} and m["posts_motivos"] == {}
    assert m["posts_aptos_sin_confirmar"] == 3 and m["posts_sin_dato"] == {"modalidad": 1, "inglés": 3}
    # Solo cifras y motivos fijos del código; el modo heredado no mide.
    assert all(isinstance(n, int) for d in (m["posts_motivos"], m["posts_sin_dato"]) for n in d.values())
    vacio = {}
    bodega.medir_posts_sin_dato(vacio, posts, [{"id": "ux", "familias": ["ux"]}])
    assert vacio == {}


# ── Perfiles con varias filas (v30) y franja horaria ───────────────────────────────────────────────────────────────

def test_con_varias_filas_lo_que_falta_se_mira_en_cada_fila():
    sin_lugar = dict(_post_de(SIN_MODALIDAD, remoto=None), ubicacion_sin_confirmar=True, confianza_pais="baja",
                     paises=[], ubicacion="", modalidad="")
    dos_filas = _perfil(ubicaciones=[{"paises": ["CO"], "ciudades": ["Bogotá"], "modalidades": ["presencial"]},
                                     {"paises": ["CO"], "modalidades": ["remoto"]}])
    r = afinidad.evaluar_post(sin_lugar, dos_filas, hoy())
    assert r["compatible"] and r["tolerada"] and r["faltan"][:2] == ["país", "modalidad"]  # como con main (P-16.2)
    # La ciudad que falta en la segunda fila tampoco queda tapada por la primera.
    colombia = _post_de(SIN_MODALIDAD, remoto=None)
    otra_primero = _perfil(ubicaciones=[{"paises": ["US"], "modalidades": ["remoto"]},
                                        {"paises": ["CO"], "ciudades": ["Bogotá"], "modalidades": ["presencial"]}])
    r = afinidad.evaluar_post(colombia, otra_primero, hoy())
    assert r["compatible"] and r["faltan"][:2] == ["modalidad", "ciudad"]


def test_una_franja_horaria_que_no_le_sirve_no_se_perdona_como_pais_sin_dato():
    post = dict(_post_de(SIN_REQUISITOS), ubicacion_sin_confirmar=True, confianza_pais="baja", paises=[],
                ubicacion="", franja_utc=[8, 9])
    assert not afinidad.evaluar_post(post, _perfil(), hoy())["compatible"]


def test_la_antiguedad_del_perfil_sigue_solo_ordenando_en_un_post():
    post = dict(_post_de(SIN_REQUISITOS), fecha_publicacion=_dias_atras(2), publicada_en="")
    assert afinidad.evaluar_post(post, _perfil(antiguedad_dias=1), hoy())["compatible"]


def _dias_atras(n):
    from datetime import date, timedelta
    return (date.fromisoformat(hoy()) - timedelta(days=n)).isoformat()

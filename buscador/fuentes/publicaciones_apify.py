"""Publicaciones «contratando» de LinkedIn con un actor de Apify sin sesión (solo si existe el secreto APIFY_TOKEN).

Reclutadores y empresas que publican "estamos contratando un Product Designer" en el feed, sin una oferta formal.
El actor (datos/config.yaml → apify.actor_publicaciones) busca publicaciones de las últimas 24 horas con las consultas
de cada rol (datos/entrega.yaml → consultas_publicaciones). Nunca se le da una cookie ni una sesión: un actor que la
pida no se usa. Cada publicación se paga (≈ USD 2 por 1.000 en harvestapi/linkedin-post-search), así que la corrida
tiene un tope de publicaciones por día.

Una publicación se propone para revisión solo si: anuncia una contratación (no es "open to work" ni un curso), nombra un cargo
del mapa, nombra un país de los activos o trabajo remoto, y se sabe la empresa (autor empresa, o el cargo del autor
dice "at/en <Empresa>"). El título es el cargo nombrado; nada se inventa. No se convierte automáticamente en oferta ni se envía a Supabase.
"""
import functools
import os
import re
import time
import unicodedata

from buscador import enlaces, familias, ficha, normalizar, paises
from buscador.apify import Presupuesto, detener_por_credito, ejecutar, gasto
from buscador.fuentes import linkedin_publico
from buscador.vacante import EMPRESA_CONFIDENCIAL_POST, es_confidencial

NOMBRE = "LinkedIn (publicación)"
NOMBRE_FEED = "LinkedIn (oferta desde feed)"  # ficha formal enlazada desde un post
API = "https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items"
# P-19.6: también «X busca un…», «X está buscando», «me encuentro en búsqueda de un…», «nueva vacante» y «oportunidad
# remota»: así anuncian sus vacantes muchos reclutadores en español (4 de los 10 posts de ejemplo del 29 nov).
CONTRATA = re.compile(r"\b(hiring|we.?re hiring|we are hiring|now hiring|join our team|join us|looking for an?|"
                      r"is looking for|open (?:role|position)|job opening|apply now|vacante|vacantes|estamos contratando|"
                      r"contratando|buscamos|estamos buscando|estamos en busqueda|se busca|oportunidad laboral|"
                      r"oferta laboral|unete|sumate|postulate|postula|envia tu cv|envianos tu cv|send your cv|"
                      r"send me your cv|dm me|busca|esta buscando|en busqueda de (?:un|una|un/a)|nueva vacante|"
                      r"oportunidad (?:100 )?remota|posicion (?:abierta|remota))\b")  # «100%» queda «100» al normalizar
# P-19.6: «me encuentro en búsqueda de un UX Designer» es un reclutador; solo es quien busca empleo si lo que busca es
# empleo, trabajo, una oportunidad o un rol (en primera o tercera persona: «Ana busca trabajo», «busco un nuevo rol
# como…»). Tampoco ofrece un empleo quien busca proveedores o agencias, ni los consejos («¿qué busca un reclutador…?»)
# ni quien ofrece sus servicios («¿tu empresa busca un…?»).
_OBJETO_EMPLEO = (r"(?:un |una )?(?:nuevo |nueva |nuevos |nuevas )?(?:empleo|trabajo|oportunidad|oportunidades|reto|"
                  r"retos|desafio|desafios|rol|puesto|posicion|cargo|vacante)")
_PALABRAS_CURSO = (r"webinar|bootcamp|curso|course|masterclass|taller|workshop|mentoria|mentorship|"
                   r"certificacion gratuita|free certification|meetup|conferencia|charla|evento")
RUIDO = re.compile(r"\b(open ?to ?work|opentowork|"
                   rf"(?:busco|busca|estoy buscando|me encuentro buscando|(?:me encuentro|estoy) en busqueda"
                   rf"(?: activa)?(?: de)?) {_OBJETO_EMPLEO}|"
                   r"(?:estoy buscando|me encuentro buscando|en busqueda de) mi (?:proximo|siguiente)|"
                   r"en busqueda (?:activa )?de (?:empleo|trabajo|nuevas oportunidades|una nueva oportunidad)|"
                   r"(?:buscando|buscamos|busqueda de) (?:proveedores|empresas o pymes|agencias)|"
                   r"que busca(?:n)? (?:un|los|las) reclutador|tu empresa (?:busca|necesita)|"
                   r"disponible para (?:nuevos? )?(?:proyectos|oportunidades|trabajar|empleo)|"
                   r"i.?m looking for (?:a new|my next|new opportunities|a job|work)|looking for my next|"
                   r"i.?m (?:currently )?(?:open|available) (?:to|for) (?:new )?(?:opportunities|roles|work)|"
                   r"seeking (?:a new|my next|new) (?:role|opportunit)|"
                   rf"{_PALABRAS_CURSO})\b")
# P-21.3: una empresa que contrata, dicho con todas las letras y fuera de un hashtag («buscamos», «estamos
# contratando», «is hiring»…; no «oportunidad laboral», «new role» ni «está buscando», que también dice quien busca
# empleo). Con ella, lo que viene DESPUÉS y es de paso no descarta el post: un curso o una mentoría como beneficio, un
# hashtag (#opentowork, para llegar a quien busca) o «si te encuentras en búsqueda de empleo, postula». Medido en posts
# reales del 29 nov: así se perdían ofertas. Siguen fuera quien busca empleo en primera persona, el curso o evento que
# abre el post y el que invita a inscribirse.
_OFERTA_CLARA = re.compile(r"(?<!#)\b(we.?re hiring|we are hiring|is hiring|now hiring|estamos contratando|buscamos|"
                           r"estamos buscando|nueva vacante|vacante (?:abierta|disponible))\b")
_CURSO = re.compile(rf"(?:{_PALABRAS_CURSO})$")
_INSCRIBIRSE = re.compile(r"\b(inscribete|inscribirte|inscripcion|inscripciones|registrate|registrarte|cupos|"
                          r"unete a nuestro|gratis|gratuit[oa]s?|free|sign up|register|enroll)\b")
_AL_LECTOR = re.compile(r"(?:\bsi (?:te encuentras|estas|esta|conoces a alguien)|\bif you(?: re| are)) $")


def _de_paso(t, m):
    """¿La coincidencia `m` de `RUIDO` es algo que una oferta nombra de paso (P-21.3)?"""
    hashtag = t[m.start() - 1:m.start()] == "#"
    beneficio = bool(_CURSO.search(m.group(0))) and not _INSCRIBIRSE.search(t)
    al_lector = bool(_AL_LECTOR.search(t[max(0, m.start() - 30):m.start()]))
    return hashtag or beneficio or al_lector


def es_ruido(t):
    """¿El texto normalizado es de alguien que busca empleo, un curso o un evento? (`RUIDO`, salvo lo que una oferta
    clara nombra de paso después de anunciarse: P-21.3)."""
    clara = _OFERTA_CLARA.search(t)
    return any(not (clara and clara.start() < m.start() and _de_paso(t, m)) for m in RUIDO.finditer(t))


# Contrato v11: avisos de «base de datos» o a futuro no son vacantes abiertas.
A_FUTURO = re.compile(r"\b(banco de (?:talento|talentos|candidatos|hojas de vida|cv)|base de datos|talent (?:pool|community|network)|"
                      r"futuras? (?:oportunidades|vacantes|procesos|posiciones)|futuros procesos|proximos procesos|"
                      r"future (?:opportunities|openings|roles|positions)|te (?:contactaremos|llamaremos)|"
                      r"(?:algun|un) dia|cuando (?:se abra|haya|surja)|registra(?:r)? tu (?:cv|hoja de vida)|"
                      r"deja(?:r)? tu (?:cv|hoja de vida) para|keep (?:your|you) (?:cv|resume|profile) on file|"
                      r"we.?ll (?:reach out|contact you) (?:in the future|when))\b")
# Una contratación real pide hacer algo: postular, enviar el CV, escribir o comentar. P-20.1: «Solicita hoy el empleo»
# es el texto de LinkedIn al compartir una oferta («Apply now» ya contaba).
ACCION = re.compile(r"\b(apply|aplica|aplicar|postula|postulate|postularse|postular|solicita|solicitar|envia|enviame|"
                    r"envianos|send|dm|"
                    # P-21.8: voseo («Mandá tu CV», «Escribime»; sin tildes al normalizar)
                    r"manda|mandame|mandanos|escribi|escribime|escribinos|contactanos|"
                    r"mensaje|message|escribe|escribeme|escribenos|contacta|contactame|contact me|reach out|inbox|"
                    r"comenta|comment|interesad[oa]s?|interested|link|enlace|correo|email|e-mail|whatsapp)\b")
CORREO = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
CORREO_FALSO = re.compile(r"(?i)(no-?reply|@linkedin\.com$)")
_EMPRESA_CARGO = re.compile(r"(?:\bat\b|@|\ben\b|\bin\b)\s*([A-Z0-9][\w&.,'’\- ]{1,40}?)(?=\s*(?:\||·|,|-|–|$))")
# P-21.14: un tramo suelto del titular («… | Grupo Acme | …») solo cuenta si tiene forma de empresa (sufijo o dominio).
_EMPRESA_TRAMO = re.compile(r"\|\s*([A-Z0-9][\w&.,'’\- ]{1,40}?)(?=\s*(?:\||·|,|-|–|$))")
_FORMA_EMPRESA = re.compile(r"(?i)\b(?:inc|llc|ltd|ltda|limited|corp|corporation|s\.?a\.?s?|s\.?l|gmbh|group|grupo|"
                            r"labs?|technologies|tecnologias|solutions|soluciones|consulting|consultancy|software|"
                            r"studios?|holdings?|bank|banco)\b|\.(?:com|io|ai|co)\b")
# P-21.14: un nombre hecho solo de palabras de puesto, área o habilidad no es una empresa: «Talent Acquisition
# End-to-End», «IT Recruiter», «Headhunter», «Recursos Humanos», «Psicología», «Confidential Company». Medido el 30 nov
# en los posts que pasaban el filtro: 49 de 238 (21 %) tenían una empresa así, sacada del titular de quien publica
# (falsa, y distinta en cada reclutador: la misma vacante salía dos veces). Basta una palabra que no sea de rol para
# que cuente («DX3 Talent»).
_PALABRAS_ROL = re.compile(
    r"talent\w*|talento|acquisition|adquisicion|recruit\w*|recrut\w*|reclut\w*|headhunt\w*|hunter|hunting|hiring|"
    r"sourc\w*|hr|rrhh|rh|hrbp|human|humanos?|resources|recursos|people|personas|personal|seleccion|atraccion|"
    r"careers?|carrera|opportunit\w*|oportunidad\w*|freelancer?|independiente|independent|end|to|psicolog\w*|"
    r"psycholog\w*|employ\w*|empleab\w*|staffing|consultant|consultora?|specialist|especialista|analyst|analista|"
    r"manager|gerente|coordinator|coordinador\w*|partner|student|estudiante|university|universidad|confidential|"
    r"confidencial|company|empresa|client|cliente|it|ti|tech|technical|tecnico|global|senior|sr|junior|jr|lead|head|"
    r"business|negocios?|management|gestion|administracion|experiencia|experience|employer|branding|culture|cultura|"
    r"colaborador|operations|development|desarrollo|organizacional|strategy|estrategia|analytics|self|employed|work|"
    r"from|home|remote|remoto|jobs?|vacantes?|trabajo|design|diseno|ambassador|embajador\w*|member|founding|rr|hh|"
    r"de|del|la|el|y|e|and|of|the|for|en|in|at|a|amp")


def es_rol(nombre):
    """P-21.14: True si el nombre está hecho solo de palabras de puesto, área o habilidad (no es una empresa)."""
    t = normalizar.texto(nombre)
    m = paises.mundo()["patron"]
    if m is not None:  # un país o una región tampoco es una empresa («in Canada», «LATAM & Spain»)
        t = m.sub(" ", t)
    t = re.sub(rf"\b{_LATAM}\b", " ", t)
    return all(_PALABRAS_ROL.fullmatch(w) for w in re.split(r"[^a-z0-9]+", t) if w)


# Contrato v28 (16 nov, pedido de Oscar): un post que no nombra país ni modalidad no se descarta de entrada. Antes se
# buscan pistas de ubicación con reglas fijas (sin IA), de la más fuerte a la más débil. Prefijos de 1 dígito (+1, +7)
# y el dominio «.co» (lo usan startups de todo el mundo) no cuentan: son ambiguos.
PREFIJOS = {"593": "EC", "591": "BO", "595": "PY", "598": "UY", "506": "CR", "507": "PA", "502": "GT", "503": "SV",
            "504": "HN", "505": "NI", "57": "CO", "52": "MX", "54": "AR", "56": "CL", "51": "PE", "58": "VE", "34": "ES",
            "53": "CU"}
MONEDAS = {"COP": "CO", "MXN": "MX", "ARS": "AR", "CLP": "CL", "PEN": "PE", "UYU": "UY", "PYG": "PY", "BOB": "BO",
           "CRC": "CR", "GTQ": "GT", "DOP": "DO", "VES": "VE", "HNL": "HN", "NIO": "NI"}
MONEDAS_TEXTO = {"pesos colombianos": "CO", "pesos mexicanos": "MX", "pesos argentinos": "AR", "pesos chilenos": "CL",
                 "soles": "PE", "colones": "CR", "quetzales": "GT"}
DOMINIOS = {"com.co": "CO", "gov.co": "CO", "edu.co": "CO", "org.co": "CO", "mx": "MX", "com.ar": "AR", "ar": "AR",
            "cl": "CL", "pe": "PE", "ec": "EC", "es": "ES", "uy": "UY", "py": "PY", "bo": "BO", "cr": "CR", "pa": "PA",
            "gt": "GT", "do": "DO", "ve": "VE", "hn": "HN", "ni": "NI", "sv": "SV"}
_TELEFONO = re.compile(r"(?<![\w+])\+\s?(\d{1,3})(?=[\s\-().]*\d)")
_DOMINIO = re.compile(r"(?:@|https?://)[\w.-]+?\.((?:com|gov|edu|org)\.[a-z]{2}|[a-z]{2})(?![\w.])", re.I)


def pistas_ubicacion(texto, item=None, empresa="", empresas_pais=None):
    """([países ISO2], de dónde salió) para un post que no nombra país ni modalidad; ([], "") si no hay pista.
    Orden: ubicación del autor que trae el actor, prefijo telefónico, moneda, dominio de correos o enlaces y el país
    donde la misma empresa tiene sus otras vacantes confirmadas en el catálogo."""
    autor = str(_campo(item or {}, "author.location", "author.locationName", "authorLocation", "author.geo.name",
                       "author.company.location"))
    if autor:
        hallados = sorted(paises.paises_en_texto(normalizar.texto(autor)))
        if len(hallados) == 1:
            return hallados, "ubicación de quien publicó"
    for m in _TELEFONO.finditer(texto or ""):
        digitos = m.group(1)
        for largo in (3, 2):
            if digitos[:largo] in PREFIJOS:
                return [PREFIJOS[digitos[:largo]]], f"prefijo telefónico +{digitos[:largo]}"
    for codigo, pais in MONEDAS.items():
        if re.search(rf"\b{codigo}\b", texto or ""):
            return [pais], f"moneda {codigo}"
    normal = normalizar.texto(texto or "")
    for frase, pais in MONEDAS_TEXTO.items():
        if normalizar.contiene_frase(normal, frase):
            return [pais], f"moneda ({frase})"
    for m in _DOMINIO.finditer(texto or ""):
        sufijo = m.group(1).lower()
        pais = DOMINIOS.get(sufijo) or (DOMINIOS.get(sufijo.split(".")[-1]) if "." in sufijo else None)
        if pais:
            return [pais], f"dominio .{sufijo}"
    if empresa and empresas_pais:
        pais = empresas_pais.get(normalizar.empresa(empresa))
        if pais:
            return [pais], "país de las otras vacantes de la empresa"
    return [], ""


# P-16.2: regiones que acotan un remoto (si el post nombra una, no es «sin región») y palabras de oficina.
_REGION = re.compile(r"\b(europe|european|europa|eu|eea|emea|uk|united kingdom|apac|asia|africa|"
                     r"oceania|americas|north america|norteamerica|latam|latin america|latinoamerica|america latina|"
                     r"(?:time ?zones?|zonas? horarias?|husos? horarios?|utc|gmt|cet|est|pst))\b")
_OFICINA = re.compile(r"\b(presencial|hibrid[oa]|hybrid|semipresencial|on ?site|in office|en (?:la|nuestra|nuestras) "
                      r"oficinas?|desde (?:la|nuestra|nuestras) oficinas?)\b")


# P-16.6: «US» en mayúsculas junto a remoto es Estados Unidos («Remote - US», «Remote (US)», «US-based»); en
# minúsculas es «nosotros» y `paises_en_texto` no lo puede leer. Solo junto a «remote» o como «US only/based» (un
# «JOIN US», un «CONTACT (US)» o un «non-US based» no cuentan), y solo en un post remoto.
_EEUU = re.compile(r"(?<![Nn]on-)(?<![Nn]on )(?:\b(?:[Rr]emote|REMOTE|[Rr]emoto|REMOTO)[ \t\-–:(,]{1,3}(?:US|U\.S\.)(?![\w.])"
                   r"|\b(?:US|U\.S\.)[- ](?:[Oo]nly|ONLY|[Bb]ased|BASED)\b)")


# P-20.1: un post en inglés que dice India o EE. UU. sin nombrar el país (medido el 29 nov: 10 de 12 «aptos» de datos
# eran de India o EE. UU.). Las señales fuertes dan el país; las débiles (modismos de los avisos de India: «freshers»,
# «immediate joiners», «notice period», «CTC») solo impiden el «remoto sin región»: ante la duda, no.
_INDIA = re.compile(r"(?:₹|\bINR\b|\bLPA\b|\b[Pp]an[- ][Ii]ndia\b|\bPAN[- ]INDIA\b)")
_CIUDADES_INDIA = re.compile(r"\b(bengaluru|bangalore|hyderabad|pune|chennai|mumbai|gurgaon|gurugram|noida|delhi ncr|"
                             r"new delhi|kolkata|ahmedabad|kochi|chandigarh|jaipur|indore|coimbatore|"
                             r"thiruvananthapuram|mohali|bhubaneswar|nagpur|vadodara|visakhapatnam|lucknow|mysuru)\b")
_SENAL_INDIA = re.compile(r"\b(freshers?|immediate joiners?|notice period|ctc|lakhs?|lacs)\b")
_SENAL_EEUU = re.compile(r"\b(gc ?/ ?usc|usc ?/ ?gc|w2|h ?1 ?b|green card holders?)\b")
_EEUU_ANTES = re.compile(r"\b(?:US|U\.S\.|USA)[ \t\-–]{1,3}(?:[Rr]emote|REMOTE)\b")


def pais_por_senales(t, texto="", remoto=False):
    """P-20.1: ['IN'] o ['US'] si el post lo dice sin nombrar el país (rupias, LPA, «Pan India», una ciudad de India;
    «GC/USC», «W2», «H1B», «US remote»); [] si no. «US» junto a remoto cuenta solo en un post remoto (P-16.6)."""
    if _INDIA.search(texto or "") or _CIUDADES_INDIA.search(t):
        return ["IN"]
    if _SENAL_EEUU.search(t) or (remoto and (_EEUU.search(texto or "") or _EEUU_ANTES.search(texto or ""))):
        return ["US"]
    return []


def remoto_sin_region(t, texto=""):
    """P-16.2: True si el post (texto normalizado) dice que es remoto, sin negarlo, sin hablar de oficina ni de
    presencialidad, y no nombra ningún país, región, zona horaria ni restricción de residencia. Solo entonces un
    remoto queda «ubicación sin confirmar» (v28) en vez de descartarse (antes, 8 de 23 el 28 nov): las pistas de dónde
    está la empresa no dicen a quién contrata en remoto, así que para él no se deduce nada. Ante cualquier duda, no."""
    afirmado = any(not paises._NO_REMOTO.search(t[max(0, m.start() - 25):m.start()]) for m in paises._REMOTO.finditer(t))
    return (afirmado and not _OFICINA.search(t) and not _REGION.search(t) and not paises._RESTRINGE.search(t)
            and not paises.paises_en_texto(t, libre=True) and not pais_por_senales(t, texto, remoto=True)
            and not _SENAL_INDIA.search(t))


# P-20.1: «remoto Latam», «en Latam, 100% remoto», «todo Latam», «para Latam», «LatAm – 100% Remoto»: la región LATAM
# (`datos/paises.yaml`), no un país suelto ni «sin país». «Empresa líder en Latam» no cuenta (habla de la empresa).
_LATAM = r"(?:latam|latinoamerica|america latina|latin america)"
_REGION_LATAM = re.compile(rf"\b(?:(?:remot[oa]|remote|en|para|todo|toda|desde|in|for|across|from|within|to)\s+"
                           rf"(?:el |la |toda |todo |all |the |de )?{_LATAM}|{_LATAM}\s+(?:100 )?(?:remot[oa]|remote))\b")
_DE_LA_EMPRESA_LATAM = re.compile(r"\b(?:lider|lideres|presencia|clientes|operaciones|oficinas|mercados?|referente|"
                                  r"expansion|expandiendo|expandimos|crecimiento|creciendo|crecemos|llegamos|llegando|"
                                  r"mayor|empresas?|leader|leading|presence|clients|customers|operations|offices|"
                                  r"markets?|companies|expanding|expand|growing|growth|largest|biggest|launching)\b"
                                  r"[a-z ]{0,12}$")
REGION_LATAM = "Latinoamérica"
_NIEGA = re.compile(r"\b(?:no|not|sin|except|excepto|excluding|excluyendo|fuera de)\b")


def region_latam(t):
    """P-20.1: True si el post (texto normalizado) dice que la vacante es para LATAM como región."""
    return any(not _DE_LA_EMPRESA_LATAM.search(t[max(0, m.start() - 30):m.start()])
               and not _NIEGA.search(t[max(0, m.start() - 25):m.start()])  # P-21.8: «no candidatos from LATAM»
               for m in _REGION_LATAM.finditer(t))


def paises_por_empresa(vacantes):
    """{empresa normalizada: país} cuando todas sus vacantes con país confirmado están en un solo país."""
    vistos = {}
    for v in vacantes or ():
        if v.get("tipo") == "post" or v.get("confianza_pais") != "alta" or not v.get("paises"):
            continue
        vistos.setdefault(normalizar.empresa(v.get("empresa") or ""), set()).update(v["paises"])
    return {e: next(iter(c)) for e, c in vistos.items() if e and len(c) == 1}


def entrada(actor, consultas, por_consulta, hoy, dias=None, por_fecha=False):
    """Cuerpo de la corrida según el actor (cada uno nombra distinto sus campos). `dias` (P-21.17, solo el buscador de
    posts): en vez de las últimas 24 h, los posts desde hace `dias` días (`postedLimitDate`, la fecha exacta que admite
    el actor; `postedLimit: month` queda de respaldo por si la ignorara), por relevancia: por fecha, los `maxPosts` de
    cada consulta serían solo los más nuevos (los que la búsqueda diaria ya trajo) y no llegarían a los días de atrás.
    Lo de más de `dias` se descarta igual después (`a_vacante`, `max_dias`).
    P-21.39 (semilla, corrida 46590916637): `por_fecha` pide la ventana con `postedLimit` («week» hasta 7 días, «month»
    si no) y `sortBy: date`, SIN `postedLimitDate`: medido en vivo el 1 dic, una sola consulta con `postedLimitDate` y
    relevancia tardó 162 s (2 posts) y una tanda de 10 se pasó de los 180 s de la corrida (TIMED-OUT); por fecha, 26 s."""
    if "lofomachines" in actor:
        from datetime import date, timedelta
        ayer = (date.fromisoformat(hoy) - timedelta(days=1)).isoformat()
        return {"keywords": consultas, "maxPostsPerKeyword": max(10, por_consulta), "publishedAfter": ayer}
    if "linkedin-profile-posts" in actor:
        # P-20.3: seguimiento de autores (`consultas` = enlaces de perfil o empresa): sus posts de las últimas 24 h,
        # sin compartidos, reacciones ni comentarios. El actor no pide cookies ni sesión.
        return {"targetUrls": consultas, "maxPosts": por_consulta, "postedLimit": "24h", "includeReposts": False,
                "scrapeReactions": False, "scrapeComments": False}
    cuerpo = {"searchQueries": consultas, "maxPosts": por_consulta, "postedLimit": "24h", "sortBy": "date",
              "profileScraperMode": "short"}
    if dias and por_fecha:
        cuerpo.update(postedLimit="week" if int(dias) <= 7 else "month", sortBy="date")
    elif dias:
        from datetime import date, timedelta
        cuerpo.update(postedLimit="month", sortBy="relevance", postedLimitDate=(date.fromisoformat(hoy) - timedelta(days=int(dias))).isoformat())
    return cuerpo


def _campo(item, *claves):
    for c in claves:
        v = item
        for parte in c.split("."):
            v = v.get(parte) if isinstance(v, dict) else None
        if v:
            return v
    return ""


def empresa_de(item):
    """Empresa de la publicación: el autor si es una empresa; si es una persona, la del cargo que muestra
    ("Talent Acquisition at Rappi" → Rappi). '' si no se sabe."""
    tipo = str(_campo(item, "author.type", "authorType")).lower()
    nombre = str(_campo(item, "author.name", "authorName")).strip()
    if tipo in ("company", "organization", "empresa") and nombre:
        return nombre
    cargo = str(_campo(item, "author.info", "author.headline", "authorHeadline", "author.position")).strip()
    # P-21.14: primero lo que sigue a «at / @ / en / in»; un tramo entre «|» solo si tiene forma de empresa. Nunca un
    # tramo hecho solo de palabras de puesto («Tech Recruiter | IT Talent Acquisition»).
    for patron, exige_forma in ((_EMPRESA_CARGO, False), (_EMPRESA_TRAMO, True)):
        for m in patron.finditer(cargo):
            empresa = m.group(1).strip(" .,-–")
            if (1 < len(empresa) <= 40 and not es_rol(empresa)
                    and not re.match(r"(?i)(linkedin|remote|remoto|home|busca|search|the|la|el)\b", empresa)
                    and (not exige_forma or _FORMA_EMPRESA.search(empresa))):
                return empresa
    return ""


# P-19.6: cuando quien publica es una persona sin «at/en <Empresa>» en su titular, la empresa puede estar en el propio
# texto: «Acme está buscando…», «Acme busca un…», «En Acme seguimos creciendo…», «Nueva vacante en Acme». Solo
# nombres con mayúscula inicial justo antes o después de esas frases; nada se deduce.
_NOMBRE = r"((?:[A-Z0-9][\w&.'’-]*)(?: (?:de |& )?[A-Z0-9][\w&.'’-]*){0,3})"
_EMPRESA_TEXTO = [re.compile(p) for p in (
    rf"\b{_NOMBRE} (?:est[aá] buscando|busca|is hiring|is looking for)\b",
    rf"\b(?:[Ee]n|[Aa]t) {_NOMBRE} (?:estamos|buscamos|seguimos|queremos|tenemos|we.?re|we are)\b",
    # P-21.3: «En Acme te estamos buscando», «our team at Acme!» (nunca una ciudad: `_SIN_CIUDAD`).
    rf"\b[Ee]n {_NOMBRE},? te estamos buscando\b",
    rf"\b[Tt]eam at {_NOMBRE}(?=\s*[!.,:;\n]|\s+(?:is|are|we)\b)",
    rf"\b[Nn]ueva vacante en {_NOMBRE}",
    rf"\b(?:unirse|sumarse|unirte|sumarte|[uú]nete|s[uú]mate) (?:al|a nuestro) equipo (?:de \w+ )?de {_NOMBRE}",
)]
_NO_EMPRESA = {"hola", "mi", "mis", "nuestro", "nuestra", "nuestros", "nuestras", "se", "hoy", "empresa", "cliente",
               "compania", "importante", "reconocida", "una", "un", "la", "el", "los", "las", "este", "esta", "estamos",
               "buscamos", "linkedin", "latam", "remoto", "remote", "quien", "ella", "red", "equipo", "atencion",
               "oportunidad", "vacante", "nueva", "nuevo", "we", "our", "the", "a", "an", "my", "company", "client",
               "startup", "team", "hiring", "tu", "su", "si", "que", "and", "y",
               # P-21.3: áreas y meses no son empresas («En Marketing te estamos buscando»)
               "marketing", "ventas", "tecnologia", "recursos", "finanzas", "operaciones", "producto", "diseno",
               "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
               "noviembre", "diciembre"}
_SIN_CIUDAD = {_EMPRESA_TEXTO[2], _EMPRESA_TEXTO[3]}  # P-21.3: «En Medellín te estamos buscando» no es una empresa


def empresa_en_texto(texto):
    """Empresa que el post nombra como la que contrata ('' si no se sabe)."""
    for patron in _EMPRESA_TEXTO:
        for m in patron.finditer(texto or ""):
            palabras = m.group(1).strip(" .,-–").split()
            while len(palabras) > 1 and normalizar.texto(palabras[0]) in _NO_EMPRESA:  # «Hoy Acme busca…» → Acme
                palabras = palabras[1:]
            nombre = " ".join(palabras)
            primera = normalizar.texto(palabras[0]) if palabras else ""
            if (1 < len(nombre) <= 40 and primera not in _NO_EMPRESA and not es_rol(nombre)
                    and not paises.paises_en_texto(normalizar.texto(nombre))
                    and not (patron in _SIN_CIUDAD and paises._pais_de_nombre(normalizar.texto(nombre)))):
                return nombre
    return ""


# P-19.6: un post con 4 o más líneas de lista que son cargos («• Product Designer», «1. Senior Data Engineer») es una
# lista de vacantes de un tablero o un agregador, no la vacante de una empresa (aunque no traiga enlaces). Una línea
# de tareas no cuenta: empieza con un verbo («• Colaborar con el Product Manager», «• Work with engineers») o nombra
# el oficio en plural («desarrolladores»).
_LINEA_CARGO = re.compile(r"(?im)^[ \t]*(?:[•·▪●◦*\-–]|\d{1,2}[.)])[ \t]*"
                          r"(?![a-záéíóúñ]+(?:ar|ir)\b|(?:hacer|tener|mantener|conocer|proponer|ser|aprender|entender|"
                          r"establecer|promover|resolver|atender|ofrecer|fortalecer|leer|vender|"
                          r"work|collaborate|partner|support|report|mentor|help|manage|lead|drive|build|own|design|"
                          r"create)\b)"
                          r"[^\n]{0,35}?\b(?:designer|developer|engineer|manager|specialist|analyst|coordinator|"
                          r"associate|assistant|representative|dise[nñ]ador(?:/?a)?|desarrollador(?:/?a)?|"
                          r"ingenier[oa]|analista|especialista|coordinador(?:/?a)?|gerente|asistente|"
                          r"ejecutiv[oa])\b[^\n]{0,45}$")


MIN_LINEAS_LISTA = 4


def lista_de_cargos(texto):
    return len(_LINEA_CARGO.findall(texto or "")) >= MIN_LINEAS_LISTA


def _frase_de_oficio(frase):
    """P-19.6: una sigla sola («ux/ui», «ui ux») no nombra el cargo en un post: aparece también como habilidad en posts
    de otros oficios («Frontend Developer… UX/UI»). Hace falta una palabra de 3 letras o más («designer»; «SAP MM» sí
    vale)."""
    return any(len(w) > 2 for w in re.split(r"[ /]", frase))


# P-20.1: el cargo del post es el que se anuncia: en la primera línea o justo después de «busca/buscamos/hiring/
# vacante/cargo…». Si el cargo del mapa solo aparece más abajo (requisitos, «trabajarás con el Product Manager»), no
# es el del post (medido el 29 nov: 6 de 32 posts salían con un cargo equivocado).
_ANUNCIA = re.compile(r"\b(hiring|looking for|open (?:role|position)|job opening|vacantes?|contratando|buscamos|busca|"
                      r"buscando|se busca|en busqueda de|oportunidad|oportunidades|oferta laboral|posicion|puesto|"
                      r"(?<!a )cargo|rol|role|position|join our team|join us|seeking|necesitamos|solicitamos|"
                      r"unete|sumate)\b")
VENTANA_CARGO = 100  # letras tras la palabra que anuncia, sin pasar a la línea siguiente
_NIVELES = r"senior|sr|junior|jr|semi ?senior|ssr|mid|lead|trainee|intern"
_NIVEL_INICIAL = re.compile(rf"(?:(?:{_NIVELES})\.? )*")


def _forma_flexible(palabra):
    """P-21.3: una palabra de un cargo del mapa como la escriben los posts: en plural («Designers», «Ejecutivos»), en
    femenino («Diseñadora», «Ejecutiva») o con la marca de género («Diseñador/a», «Diseñador(a)», «Gráfico/a»,
    «Ingenieros/as»). Medido en posts reales del 29 nov: así se perdían ofertas para cargos del mapa. Las palabras
    cortas («de», «ux», «qa») y las que no son solo letras («ux/ui») quedan tal cual."""
    if len(palabra) < 3 or not palabra.isalpha():
        return re.escape(palabra)
    if palabra.endswith(("ero", "ivo", "ico", "ario", "logo")):  # oficios de persona; no «diseño» ni «desarrollo»
        base = re.escape(palabra[:-1]) + r"[oa]s?"           # ejecutivo → ejecutivos, ejecutiva(s)
    elif palabra.endswith("or"):
        base = re.escape(palabra) + r"(?:as?|es)?"           # disenador → disenadora(s), disenadores
    elif palabra.endswith("s"):
        base = re.escape(palabra)
    else:
        base = re.escape(palabra) + r"(?:e?s)?"              # designer → designers, analista → analistas
    return base + r"(?:/(?:as?|os?|es?)(?![a-z0-9])| a(?= ))?"  # «/a», «/as» y «(a)» (normalizado: « a »)


@functools.lru_cache(maxsize=4096)
def _patron_cargo(frase):
    return re.compile(r"(?<![a-z0-9])" + " ".join(_forma_flexible(p) for p in frase.split(" ")) + r"(?![a-z0-9])")


def texto_por_lineas(texto):
    """El texto normalizado línea por línea (sin las vacías), unidas con saltos de línea."""
    return "\n".join(n for n in (normalizar.texto(linea) for linea in (texto or "").splitlines()) if n)


def _zonas_del_cargo(t):
    """Tramos [inicio, fin) de `texto_por_lineas` donde un post nombra su cargo: la primera línea y, en cada línea,
    lo que sigue a una palabra que anuncia la vacante. Si la palabra cierra su línea («¡Estamos contratando!» y el
    cargo debajo), la zona sigue en la línea siguiente. Además, el comienzo de la línea que sigue a una que anuncia
    («Oportunidad laboral 💼» / «Product Designer | Remoto») es un tramo de largo 0 (el cargo debe empezar ahí)."""
    def fin_de_linea(desde):
        fin = t.find("\n", desde)
        return fin if fin >= 0 else len(t)
    zonas = [(0, fin_de_linea(0))]
    for m in _ANUNCIA.finditer(t):
        fin = fin_de_linea(m.end())
        if fin < len(t):
            # Solo un cargo que abre la línea siguiente; P-21.3: también tras un nivel («Senior UX/UI Designer»).
            nivel = _NIVEL_INICIAL.match(t, fin + 1)
            zonas.append((fin + 1, nivel.end() + 1))
            if not re.search(r"[a-z]", t[m.end():fin]):
                fin = fin_de_linea(fin + 1)
        zonas.append((m.start(), min(m.end() + VENTANA_CARGO, fin)))
    return zonas


def _cargo_y_posicion(texto, familias_validas):
    """(cargo escrito como en el mapa, dónde empieza en `texto_por_lineas(texto)`) o ('', -1)."""
    t = texto_por_lineas(texto)
    zonas = _zonas_del_cargo(t)
    mejor = None  # (posición, exacto primero, más largo primero) → (frase, crudo)
    for fam in familias.mapa():
        if fam["id"] not in familias_validas:
            continue
        for orden, grado in enumerate(("exacto", "similar")):
            for frase in fam["_titulos"][grado]:
                if not ((" " in frase or "/" in frase) and _frase_de_oficio(frase)):
                    continue
                for m in _patron_cargo(frase).finditer(t):
                    if not any(a <= m.start() < b for a, b in zonas):
                        continue
                    clave = (m.start(), orden, -len(frase))
                    if mejor is None or clave < mejor[0]:
                        crudo = next((c for c in fam.get("exactos" if grado == "exacto" else "similares", [])
                                      if normalizar.titulo_base(c) == frase), frase)
                        mejor = (clave, crudo)
                    break  # la primera aparición de esta frase dentro de una zona basta
    if mejor is None:
        return "", -1
    (inicio, _, _), crudo = mejor
    nivel = re.search(rf"\b({_NIVELES})\s+$", t[:inicio])
    titulo = " ".join(w if w.isupper() or "/" in w else w.upper() if w.lower() in _SIGLAS else w[:1].upper() + w[1:]
                      for w in crudo.split())
    return ((nivel.group(1).title() + " " + titulo) if nivel else titulo), inicio


_SIGLAS = {"ui", "ux", "qa", "bi", "it", "ti", "seo", "sem", "crm", "erp", "sap", "ai", "ia", "ml", "hr", "pm",
           "sql", "aws", "rpa"}  # P-21.14: «UI Designer», no «Ui Designer»


def cargo_de(texto, familias_validas):
    """El cargo del mapa que anuncia la publicación (exacto o similar), escrito como en el mapa; '' si no nombra ninguno
    en la primera línea ni junto a una palabra que anuncia la vacante (P-20.1)."""
    return _cargo_y_posicion(texto, familias_validas)[0]


# P-20.1: «Acme is hiring! Explore career opportunities…» sin un cargo concreto antes es una lista de vacantes.
_EXPLORA = re.compile(r"\bhiring (?:\w+ ){0,3}(explore) (?:\w+ ){0,3}(?:opportunities|openings|roles|positions|jobs|"
                      r"vacancies)\b")


# P-21.8: un post con varias vacantes («🎨 UX/UI Designer: … 📍 LatAm 100% remoto» / «🏢 Coordinador/a de Bodega: …
# 📍 Ciudad de México, presencial») tiene un lugar por vacante. La cabecera de cada una es una línea corta que nombra
# un oficio. Medido el 30 nov: el filtro juntaba los lugares de todas y la de UX quedaba «no admite postular desde su
# país» para quien vive en Colombia.
# La cabecera empieza con el cargo: hasta 2 palabras antes del oficio (no una frase: «vas a reportar al Design
# Manager:» no es cabecera) y hasta 4 después.
_CABECERA = re.compile(r"^(?!(?:el|la|al|a|en|con|de|un|una|the|to|with|vas|you|report)\b)(?:[\w/&.+#-]+ ){0,2}"
                       r"(?:designer|developer|engineer|manager|specialist|analyst|coordinator|associate|"
                       r"assistant|representative|lead|scientist|writer|recruiter|tester|consultant|"
                       r"disenador|desarrollador|ingenier[oa]|analista|especialista|coordinador|gerente|asistente|"
                       r"ejecutiv[oa]|lider|consultor|reclutador|programador)(?![\w])(?: [\w/&.+#-]+){0,4}$")


def _tiene_lugar(t):
    """¿El texto normalizado dice dónde o cómo se trabaja (país, región, remoto u oficina)?"""
    return bool(paises._paises_nombrados(t) or paises.paises_en_texto(t, libre=True) or region_latam(t)
                or paises._REMOTO.search(t) or _OFICINA.search(t))


def lugar_del_bloque(texto, donde):
    """P-21.8: en un post con dos vacantes o más, cada una con su lugar, el texto normalizado del bloque de la vacante
    cuyo cargo empieza en `donde` (posición en `texto_por_lineas`); '' si el post no es así (se usa el post entero).
    Un bloque va de una cabecera (línea corta con un oficio) a la siguiente. Solo si al menos dos bloques dicen su lugar
    y el del cargo también: ante la duda, el post entero."""
    if donde < 0:
        return ""
    t = texto_por_lineas(texto)
    inicios, pos = [], 0
    for linea in t.split("\n"):
        if _CABECERA.match(linea) and not _tiene_lugar(linea):
            inicios.append(pos)
        pos += len(linea) + 1
    if len(inicios) < 2:
        return ""
    cortes = [*inicios, len(t) + 1]
    bloques = [t[a:b - 1] for a, b in zip(cortes, cortes[1:])]
    propio = next((b for a, b in zip(inicios, bloques) if a <= donde < a + len(b) + 1), "")
    if not propio or not _tiene_lugar(propio) or sum(1 for b in bloques if _tiene_lugar(b)) < 2:
        return ""
    return propio


def contacto_de(item, texto):
    """Cómo escribirle a quien publicó: su perfil de LinkedIn (persona o empresa) y un correo si el post lo da."""
    perfil = str(_campo(item, "author.linkedinUrl", "author.url", "authorProfileUrl", "author.profileUrl")).split("?")[0]
    h = enlaces.host(perfil)
    if not ((h == "linkedin.com" or h.endswith(".linkedin.com")) and re.search(r"/(in|company)/[^/]+", perfil)):
        perfil = ""
    correo = next((c.rstrip(".") for c in CORREO.findall(texto or "") if not CORREO_FALSO.search(c.rstrip("."))), "")
    return {k: v for k, v in (("perfil", perfil), ("correo", correo)) if v}


def a_vacante(item, familias_validas, hoy=None, max_dias=30, empresas_pais=None):
    """Vacante cruda (formato de las fuentes) o (None, motivo). Filtro estricto sin IA (contrato v11): anuncia una
    contratación y pide postular o escribir; no es alguien buscando empleo, un curso ni un «banco de talento»; nombra un
    cargo del mapa, un país activo o remoto, la empresa y una fecha dentro del plazo. La forma de contacto se exige
    después, solo al post que no enlaza una ficha formal (`contrato.entregable_post`)."""
    # P-19.6: letras «negritas» de Unicode (𝗣𝗿𝗼𝗱𝘂𝗰𝘁 𝗗𝗲𝘀𝗶𝗴𝗻𝗲𝗿) a letras normales, para poder leerlas.
    texto = unicodedata.normalize("NFKC", str(_campo(item, "content", "text", "postText")))
    enlace = str(_campo(item, "linkedinUrl", "postUrl", "url", "socialContent.shareUrl"))
    h = enlaces.host(enlace)
    if not texto or not enlaces.sirve(enlace) or not (h == "linkedin.com" or h.endswith(".linkedin.com")):
        return None, "sin texto o enlace"
    t = normalizar.texto(texto)
    titular = normalizar.texto(str(_campo(item, "author.info", "author.headline", "authorHeadline")))
    if es_ruido(t) or RUIDO.search(titular):
        return None, "busca empleo, curso o evento"
    if A_FUTURO.search(t):
        return None, "banco de talento o vacante a futuro"
    if not CONTRATA.search(t):
        return None, "no anuncia una contratación"
    if len(set(re.findall(r"https?://\S+", texto))) > 3 or lista_de_cargos(texto):
        return None, "lista de vacantes de terceros"
    titulo, donde = _cargo_y_posicion(texto, familias_validas)
    explora = _EXPLORA.search(texto_por_lineas(texto))
    if explora and not (titulo and donde < explora.start(1)):
        return None, "lista de vacantes de terceros"
    if not titulo and oferta_adjunta_de(item):
        # P-21.14: el texto no anuncia el cargo («La oferta es de Product Designer…» fuera de la zona del cargo), pero
        # el post trae adjunta la oferta de LinkedIn: su título, si es un cargo del mapa. Después `resolver_oferta`
        # lee esa ficha y se entrega la ficha (medido el 30 nov: 4 posts con oferta adjunta caían aquí, ≈ 0,5/día).
        titulo = cargo_de(str(_campo(item, "job.title", "repost.job.title")), familias_validas)
    if not titulo:
        return None, "sin cargo del mapa"
    # P-21.14 (decisión de Oscar, 30 nov; contrato v11): sin empresa nombrada (cliente confidencial, o publica un
    # reclutador o una agencia), la empresa es «Empresa confidencial (vía reclutador)» y se postula escribiendo a quien
    # publicó (`contrato.entregable_post` sigue exigiendo esa forma de contacto). Medido el 30 nov: sin esto se perdían
    # ≈ 2,5 aptos al día.
    empresa = empresa_de(item) or empresa_en_texto(texto) or EMPRESA_CONFIDENCIAL_POST
    t_lugar = lugar_del_bloque(texto, donde) or t  # P-21.8: en un post con varias vacantes, el lugar de la del cargo
    nombrados = paises._paises_nombrados(t_lugar)
    remoto = bool(paises._REMOTO.search(t_lugar) or paises._REMOTO_DESC.search(t_lugar))
    deducida, sin_confirmar, region = "", False, ""
    if not nombrados and region_latam(t_lugar):
        # P-20.1: «remoto Latam», «para todo Latam». P-21.8: antes que la tabla mundial, para que una palabra suelta
        # que también es región de otro país no tape «en Latam».
        region = REGION_LATAM
    elif not nombrados:
        # Contrato v28 y P-16.2: un país de fuera nombrado («New York», «remote (USA)») es una ubicación, no una duda;
        # P-20.1: también India o EE. UU. dichos sin el país («12 LPA», «Pune», «W2», «US remote»). P-21.8: como
        # texto libre («como», «marcas», «montaña»… no son Italia ni EE. UU. si no nombra el país).
        nombrados = sorted(paises.paises_en_texto(t_lugar, libre=True)) or pais_por_senales(t_lugar, texto, remoto)
    if not region and not nombrados and not remoto:
        # Contrato v28: si no nombra ninguno, se buscan pistas antes de rendirse.
        nombrados, deducida = pistas_ubicacion(texto, item, "" if es_confidencial(empresa) else empresa,
                                               empresas_pais)
        sin_confirmar = not nombrados
    elif not region and not nombrados:
        sin_confirmar = remoto_sin_region(t_lugar, texto)
    oferta_adjunta = oferta_adjunta_de(item)
    if not ACCION.search(t) and not re.search(r"https?://", texto) and not oferta_adjunta:
        return None, "no pide postular ni escribir"
    fecha = str(_campo(item, "postedAt.date", "postedAt", "publishedAt", "date"))[:10]
    fecha = fecha if re.match(r"\d{4}-\d{2}-\d{2}$", fecha) else ""
    if hoy and fecha:
        from datetime import date
        edad = (date.fromisoformat(hoy) - date.fromisoformat(fecha)).days
        if not 0 <= edad <= max_dias:
            return None, "fuera del plazo"
    nombres = {**{p["codigo"]: p["nombre_en"] for p in paises.mundo()["lista"]},
               **{p["codigo"]: p["nombre"] for p in paises.datos()["paises"]}}
    return {
        # P-20.1: todos los países que nombra («Open to: Argentina, …, México»), no solo los 3 primeros.
        "titulo": titulo, "empresa": empresa, "ubicacion": region or ", ".join(nombres.get(c, c) for c in nombrados),
        "ubicacion_deducida": deducida, "ubicacion_sin_confirmar": sin_confirmar, "ubicacion_region": region,
        "descripcion": texto[:15000], "fecha": fecha,
        "enlace": enlace.split("?")[0], "enlace_directo": "", "remoto": True if remoto else None, "fuente": NOMBRE,
        "contacto": contacto_de(item, texto),  # sin contacto puede servir si enlaza una ficha; un post solo no
    }, ""


def oferta_adjunta_de(item):
    """P-20.1: enlace de la oferta de LinkedIn que el post trae adjunta (`job.linkedinUrl`, también en un post
    compartido: `repost.job.linkedinUrl`); '' si no trae ninguna (27 de 448 posts el 29 nov)."""
    url = str(_campo(item or {}, "job.linkedinUrl", "repost.job.linkedinUrl")).strip()
    return url if enlaces.es_linkedin(url) else ""


def resolver_oferta(cliente, item, familias_validas, extra=(), maximo=1):
    """Un post puede descubrir una ficha; se entrega el contenido de la ficha, nunca se certifica el post. `extra`:
    destinos ya expandidos de sus enlaces lnkd.in (P-16.6). La oferta adjunta al post (P-20.1) va primero, con la
    misma lectura y comprobación. Devuelve la primera ficha (o None); con `maximo` > 1, una lista de hasta `maximo`
    fichas distintas (la lista de vacantes de un post, P-16.6)."""
    texto = str(_campo(item, "content", "text", "postText"))
    urls = re.findall(r"https?://[^\s<>\"']+", texto)
    adjunta = oferta_adjunta_de(item)
    primeras = [adjunta, *extra] if adjunta else list(extra)
    urls = [*primeras, *urls, str(_campo(item, "externalUrl", "article.url", "link.url"))]
    halladas, vistas = [], set()
    for url in urls[:10 + len(primeras)]:
        url = url.rstrip(".,;:!?)")
        if not enlaces.es_linkedin(url):
            continue
        jid = re.search(r"(\d+)/?$", url.split("?")[0])
        if not jid or jid.group(1) in vistas:
            continue
        vistas.add(jid.group(1))
        respuesta = cliente.get(linkedin_publico.AVISO + jid.group(1))
        if respuesta is None or respuesta.status_code != 200:
            continue
        desc, cerrada, _, _ = linkedin_publico.ficha(respuesta.text)
        def campo(patron, texto=respuesta.text):
            m = re.search(patron, texto)
            return linkedin_publico.texto_html(m.group(1)) if m else ""
        titulo = campo(r'<h1[^>]*>([\s\S]*?)</h1>')
        empresa = campo(r'topcard__org-name-link[^>]*>([\s\S]*?)</a>')
        lugar = campo(r'topcard__flavor--bullet[^>]*>([\s\S]*?)</span>')
        if cerrada or len(desc) < 200 or not titulo or not empresa:
            continue
        if not any(f["familia"] in familias_validas for f in familias.clasificar(titulo, desc)):
            continue
        halladas.append({"titulo": titulo, "empresa": empresa, "descripcion": desc, "ubicacion": lugar,
                         "enlace": f"https://www.linkedin.com/jobs/view/{jid.group(1)}/", "fecha": "",
                         "fuente": NOMBRE_FEED, "remoto": None})
        if len(halladas) >= maximo:
            break
    if maximo > 1:
        return halladas
    return halladas[0] if halladas else None


def _sin_reserva(control_gasto):
    return {"credito_agotado": True} if control_gasto.bloqueado else {}


def _sin_credito(control_gasto, ejecucion):
    """8.2: Apify dijo que el plan no tiene crédito: aviso (no avería) y nada más se reserva este mes."""
    return {**detener_por_credito(control_gasto), **gasto([ejecucion])}


def buscar(cliente, actor, consultas, familias_validas, hoy, maximo=60, token=None, reloj=time.monotonic,
           control_gasto=None):
    """Corre el actor una vez con todas las consultas. Devuelve (vacantes crudas, estadísticas)."""
    inicio = reloj()
    token = token or os.environ.get("APIFY_TOKEN", "")
    if not token or not actor:
        return [], {"omitida": "sin APIFY_TOKEN o sin actor_publicaciones en datos/config.yaml"}
    if not consultas:
        return [], {"omitida": "sin consultas_publicaciones en datos/entrega.yaml"}
    if maximo <= 0:
        return [], {"omitida": "feed general apagado: el crédito va a los posts de quien va corto"}
    control_gasto = control_gasto or Presupuesto({}, hoy)
    cargo = control_gasto.reservar(0.025)
    if not cargo:
        return [], {"omitida": "presupuesto de Apify agotado", **_sin_reserva(control_gasto)}
    por_consulta = max(1, maximo // len(consultas))
    items, ejecucion = ejecutar(cliente, actor, entrada(actor, consultas, por_consulta, hoy), token,
                                cargo, max_items=maximo, limite_segundos=180)
    if ejecucion.get("credito_agotado"):
        return [], _sin_credito(control_gasto, ejecucion)
    if ejecucion.get("error"):
        return [], ejecucion
    crudas, motivos, revision = [], {}, []
    for item in items if isinstance(items, list) else []:
        if reloj() - inicio >= 180:
            break
        if not isinstance(item, dict) or item.get("type") in ("comment", "reaction"):
            continue
        v, motivo = a_vacante(item, familias_validas)
        if v:
            formal = resolver_oferta(cliente, item, familias_validas)
            if formal:
                crudas.append(formal)
                continue
            # Una publicación de contratación es un indicio, no una oferta formal comprobada.
            # No llenar cuotas ni enviar a Supabase hasta verificar su oferta original.
            revision.append({"titulo": v["titulo"], "empresa": v["empresa"], "enlace": v["enlace"],
                             "motivo": "publicación pendiente de verificar contra una oferta formal"})
        else:
            motivos[motivo] = motivos.get(motivo, 0) + 1
    return crudas, {"consultas": len(consultas), "publicaciones": len(items) if isinstance(items, list) else 0,
                    "vacantes": len(crudas), "pendientes_revision": len(revision), "muestras_revision": revision[:10],
                    "ejecucion": ejecucion,
                    "descartadas": motivos, **gasto([ejecucion])}


# P-16.2: precio del actor de posts (harvestapi/linkedin-post-search, pago por post: «USD 2 por 1.000» en su página;
# el 28 nov Apify informó USD 0,049 por 23 posts) y un margen fijo por corrida. Solo sirve para reservar: Apify nunca
# cobra más que lo reservado (`maxTotalChargeUsd`).
USD_POR_POST, USD_POR_CORRIDA = 0.002, 0.01
# P-20.4: el actor cobra ademas USD 0,001 por cada consulta que no trae nada («0-result query»; medido el 29 nov).
USD_POR_CONSULTA_VACIA = 0.001


def costo_posts(n, consultas=0):
    """Lo que se reserva para pedir `n` posts con `consultas` consultas (cada una puede salir vacia)."""
    return round(n * USD_POR_POST + consultas * USD_POR_CONSULTA_VACIA + USD_POR_CORRIDA, 3)


def posts_pagables(reservado):
    """P-20.3: los posts que Apify puede cobrar como mucho con lo reservado (ninguna consulta vacía)."""
    return max(1, int((float(reservado) - USD_POR_CORRIDA) / USD_POR_POST + 1e-9))


def posts_que_caben(reservado, maximo, consultas=0):
    """Posts que se pueden pedir con lo reservado, sin pasar de `maximo` (al menos 1: Apify corta en lo reservado)."""
    libre = float(reservado) - USD_POR_CORRIDA - consultas * USD_POR_CONSULTA_VACIA
    return max(1, min(int(maximo), int(libre / USD_POR_POST + 1e-9)))


def medicion_posts(items, consultas, ejecucion):
    """P-20.4 (8.2): posts que Apify cobro (los del dataset, no solo los leidos), consultas sin resultados y lo que
    costarian esos eventos, para comparar con `usd_reportado`. Solo cifras. Las consultas vacias salen de las que no
    aparecen en `query.search` de los posts; si no se leyo todo el dataset o los posts no dicen su consulta, se omiten."""
    from buscador.apify import eventos_posts
    leidos = [i for i in items if isinstance(i, dict)] if isinstance(items, list) else []
    en_dataset = ejecucion.get("items_dataset")
    salida = {}
    if en_dataset is not None:
        salida["posts_dataset"] = en_dataset
    vistas = {str(i["query"].get("search") or "") for i in leidos if isinstance(i.get("query"), dict)} - {""}
    todo_leido = en_dataset is None or en_dataset <= len(leidos)
    if isinstance(items, list) and not leidos and en_dataset == 0:  # todas vacías: cada consulta se cobra
        vistas, todo_leido = {""}, True
    if vistas and todo_leido:
        pedidas = set(consultas)
        salida["consultas_sin_resultados"] = len(pedidas - vistas)
        salida["usd_eventos"] = eventos_posts(en_dataset if en_dataset is not None else len(leidos),
                                              salida["consultas_sin_resultados"], USD_POR_POST, USD_POR_CONSULTA_VACIA)
    return salida


# P-16.2 y P-19.6: palabras de contratación en el idioma del perfil, para que el post venga en ese idioma (un post en
# español suele nombrar el cargo en inglés: «Buscamos Product Designer»). En español, «busca» y «oportunidad» traen
# los posts de reclutadores («Acme busca un…», «Oportunidad 100% remota en Latam…»; prueba en vivo del 29 nov). Nunca
# un país ni una ciudad: remoto = de todo el mundo con los demás requisitos (decisión de Oscar, 28 nov), y así la
# consulta no lleva datos de nadie (solo cargo, idioma y, en inglés, modalidad).
# P-21.14: también «buscando» («está buscando…»; posts del 30 nov). «oferta» no: la consulta pasaría de 5 operadores
# (el tope que se respeta en todas las consultas de posts).
CONTRATA_POST = {"es": "(vacante OR buscamos OR busca OR buscando OR oportunidad OR contratando)",
                 "en": '(hiring OR "we are hiring" OR "join our team")'}
# Formas de decir «remoto» por idioma: cada consulta usa una y rotan por día y por consulta (no suman consultas). Un
# idioma sin formas busca sin modalidad y la lee después en el texto: en español, con «remoto» la misma consulta traía
# 6 posts en una semana y sin él 10 en dos días (P-19.6).
REMOTO_POST = {"en": ("remote", '"work from home"')}


def consulta_post(termino, idioma="en", remoto=False):
    """Una consulta del buscador de posts: contratación en `idioma` + el término exacto + la modalidad. `remoto`:
    False (sin modalidad), True (la primera forma de `REMOTO_POST` del idioma; ninguna si no tiene) o la forma que se
    quiera usar."""
    salida = f'{CONTRATA_POST.get(idioma, CONTRATA_POST["en"])} "{termino}"'
    if remoto is True:
        remoto = next(iter(REMOTO_POST.get(idioma, ())), False)
    return f"{salida} {remoto}" if remoto else salida


# P-21.8: oficio + región para quien vive en LATAM y acepta remoto (medido el 30 nov: «"UX designer" latam» trajo 3
# ofertas útiles de 5 posts en una semana; la consulta del cargo sin modalidad, 1 de cada 17). Texto fijo + el término
# del cargo: nada de la persona.
CONTRATA_REGION_ES = "(vacante OR buscamos OR busca OR oportunidad)"


# P-21.14: la región acepta también «remoto/remota». Medido el 30 nov: de 80 posts aptos de cargo, 70 (87 %) no
# escriben «latam» (listan los países o solo dicen «remoto»); en vivo, `"product manager" latam` trajo 6 posts en 24 h y
# con `(latam OR remoto OR remota)`, 14. Mismo número de consultas y mismo gasto; la modalidad se lee después en el texto.
REGION_ES = "(latam OR remoto OR remota)"


def consulta_oficio_latam(termino):
    """`(vacante OR buscamos OR busca OR oportunidad) "<término>" (latam OR remoto OR remota)`."""
    return f'{CONTRATA_REGION_ES} "{termino}" {REGION_ES}'


# Lectura acotada compartida con la ficha del panel (contrato v29): mismos límites que en el contrato v28.
_dominio_conocido = ficha.dominio_conocido
_leer_acotado = ficha.leer_acotado


def ubicacion_en_enlaces(texto, titulo, maximo=2, obtener=None):
    """(ubicación, remoto) del JobPosting de la primera ficha enlazada en un sistema de postulación o portal conocido,
    o None. Solo GET acotado, sin formularios (reusa la lectura de `confirmar_ubicacion`)."""
    from buscador import confirmar_ubicacion as cu
    if obtener is None:
        import requests
        sesion = requests.Session()
        obtener = lambda url: _leer_acotado(url, sesion)  # noqa: E731
    urls = [u.rstrip(".,;:!?)") for u in re.findall(r"https?://[^\s<>\"']+", texto or "")]
    for url in [u for u in urls if not enlaces.es_linkedin(u) and _dominio_conocido(u)][:maximo]:
        try:
            html = obtener(url)
        except Exception as e:  # noqa: BLE001 — una ficha caída no impide el post
            from buscador import registro
            registro.aviso("publicaciones_apify:ficha", e)
            continue
        observada = cu.observacion(html, titulo) if html else None
        if observada:
            return observada
    return None


def opciones_posts(cfg_apify, region=False):
    """P-20.2: cuánto pide cada corrida de posts según `datos/config.yaml` (sección apify). Las consultas por región
    toman su parte fija del día (`posts_region_posts` = 70, `posts_region_por_consulta` = 20 cada una); las de cargo,
    hasta `posts_rescate` con lo que quede. Las dos, solo las consultas que paguen `posts_minimo_por_consulta` (5)
    posts cada una (una segunda pasada del día no corre por migajas)."""
    minimo = cfg_apify.get("posts_minimo_por_consulta", 5)
    if region:
        return {"maximo": cfg_apify.get("posts_region_posts", 70),
                "por_consulta": cfg_apify.get("posts_region_por_consulta", 20), "minimo_por_consulta": minimo}
    return {"maximo": cfg_apify.get("posts_rescate", 0), "minimo_por_consulta": minimo}


def consultas_que_caben(libre, consultas, minimo_por_consulta):
    """P-20.2: cuántas de `consultas` (las primeras, que son las de quien va más corto) se pueden pagar con `libre` USD
    trayendo al menos `minimo_por_consulta` posts cada una. 0 = no vale la pena correr."""
    caben = 0
    for k in range(1, len(consultas) + 1):
        if costo_posts(k * minimo_por_consulta, k) > float(libre) + 1e-9:
            break
        caben = k
    return caben


def buscar_posts(cliente, actor, consultas, familias_validas, hoy, maximo=30, token=None, control_gasto=None,
                 max_dias=30, reloj=time.monotonic, empresas_pais=None, completador=None, build=None,
                 por_consulta=None, minimo_por_consulta=0, al_valer=None, dias=None, por_fecha=False):
    """Contrato v11: posts para perfiles con déficit. Devuelve (fichas formales, posts, estadísticas). Un post que enlaza
    a una ficha formal se entrega como esa ficha; sin ficha, queda como post etiquetado (nunca en el cupo ni en
    `ofertas`). `completador` (P-16.6, `buscador.posts_completar.Completador`) busca gratis la ficha formal de cada
    post antes de dejarlo como post. Las estadísticas solo traen conteos.
    P-20.2: `por_consulta` fija el `maxPosts` de cada consulta (las consultas por región: ≈ 20, su rendimiento; el
    seguimiento de autores, P-20.3: 5 por autor); sin él, cada una pide su parte de `maximo`. `minimo_por_consulta`:
    antes de reservar, se quitan las últimas consultas hasta que lo que queda del ritmo del día pague al menos esos
    posts por consulta (si no cabe ninguna, no se corre ni se reserva: lo que sobra tras las consultas por región no se
    gasta en migajas). P-20.3: `al_valer(item, cruda, post)` se llama con cada oferta válida (dio una ficha formal o un
    post entregable; `post` es None si fue ficha) para el registro privado de reclutadores.
    P-21.17: `dias` pide los posts de los últimos `dias` días (la recuperación única) y descarta los más viejos.
    P-21.39: `por_fecha` (la semilla) pide esa ventana sin `postedLimitDate` (ver `entrada`)."""
    from buscador import vacante
    if dias:
        max_dias = min(int(max_dias), int(dias))
    inicio = reloj()
    token = token or os.environ.get("APIFY_TOKEN", "")
    if not token or not actor:
        return [], [], {"omitida": "sin APIFY_TOKEN o sin actor_publicaciones"}
    if not consultas or maximo <= 0:
        return [], [], {"omitida": "sin consultas o sin posts en el presupuesto"}
    control_gasto = control_gasto or Presupuesto({}, hoy)
    if minimo_por_consulta > 0:
        caben = consultas_que_caben(control_gasto.libre_hoy(), consultas, minimo_por_consulta)
        if not caben:
            return [], [], {"omitida": "no queda ritmo del día para estas consultas", **_sin_reserva(control_gasto)}
        consultas = consultas[:caben]
    cargo = control_gasto.reservar(costo_posts(maximo, len(consultas)))
    if not cargo:
        return [], [], {"omitida": "presupuesto de Apify agotado", **_sin_reserva(control_gasto)}
    # P-16.2: `maximo` es un tope; lo que se pide es lo que cabe en lo reservado (el ritmo del día). Así el mismo
    # `posts_rescate` sirve con la cuenta gratis y con Starter, sin tocarlo. Apify nunca cobra más que `cargo`.
    if minimo_por_consulta > 0:  # otra corrida pudo reservar entretanto: se recorta con lo que de verdad se reservó
        consultas = consultas[:max(1, consultas_que_caben(cargo, consultas, minimo_por_consulta))]
    maximo = posts_que_caben(cargo, maximo, len(consultas))
    cada_una = min(int(por_consulta), maximo) if por_consulta else max(1, maximo // len(consultas))
    # P-20.3: con `por_consulta` fijo el dataset puede traer más que `maximo` (p. ej. si pocos autores salen vacíos):
    # se lee todo lo que Apify pudo cobrar con lo reservado.
    items, ejecucion = ejecutar(cliente, actor, entrada(actor, consultas, cada_una, hoy, dias, por_fecha), token,
                                cargo, max_items=posts_pagables(cargo) if por_consulta else maximo, build=build,
                                limite_segundos=180, contar=True)
    valer = al_valer or (lambda item, cruda, post=None: None)
    if ejecucion.get("credito_agotado"):
        return [], [], _sin_credito(control_gasto, ejecucion)
    if ejecucion.get("error"):
        # P-21.39: también el estado de Apify (FAILED, TIMED-OUT, ABORTED, TIMEOUT): un texto fijo, sin datos.
        return [], [], {k: ejecucion[k] for k in ("error", "clave_invalida", "estado") if k in ejecucion}
    formales, posts, motivos, vistos, elegibilidad = [], [], {}, set(), {}
    completar = completador  # P-16.6: None = sin completar (pruebas y corridas sin red)
    if completar is not None:
        completar.reloj, completar.fin = reloj, inicio + 200  # nada de red para completar pasados los 200 s
    for item in items if isinstance(items, list) else []:
        if reloj() - inicio >= 240:
            break
        if not isinstance(item, dict) or item.get("type") in ("comment", "reaction"):
            continue
        cruda, motivo = a_vacante(item, familias_validas, hoy, max_dias, empresas_pais)
        a_tiempo = completar is not None and reloj() - inicio < 200
        if not cruda:
            if motivo == "lista de vacantes de terceros" and a_tiempo:
                # P-16.6: una lista de vacantes no es un post entregable, pero sus enlaces pueden ser fichas formales.
                lista = completar.fichas_de_lista(item, familias_validas, cliente)
                if lista:
                    formales.extend(lista)
                    continue
            motivos[motivo] = motivos.get(motivo, 0) + 1
            continue
        destinos = completar.expandir(cruda["descripcion"]) if a_tiempo else []
        formal = resolver_oferta(cliente, item, familias_validas, extra=destinos)
        if formal:
            formales.append(formal)
            valer(item, cruda)
            continue
        if a_tiempo:
            # P-16.6: antes de entregar el post, la ficha formal de la misma vacante (enlazada, en el catálogo o en el
            # portal de la empresa) con todos sus datos.
            completa = completar.formales(cruda, destinos, familias_validas)
            if completa == []:  # la ficha formal ya está en el catálogo: el post sobra
                motivos["ficha formal ya en el catálogo"] = motivos.get("ficha formal ya en el catálogo", 0) + 1
                valer(item, cruda)
                continue
            if completa:
                formales.extend(completa)
                valer(item, cruda)
                continue
        if cruda["ubicacion_sin_confirmar"] and reloj() - inicio < 200:
            ficha = ubicacion_en_enlaces(" ".join([cruda["descripcion"], *destinos]), cruda["titulo"])
            if ficha:  # contrato v28: la ficha enlazada (portal de la empresa o ATS) dice dónde es
                cruda.update(ubicacion=ficha[0], remoto=ficha[1], ubicacion_deducida="ficha enlazada en el post",
                             ubicacion_sin_confirmar=False)
        post = vacante.crear_post(cruda["titulo"], cruda["empresa"], cruda["enlace"], cruda["ubicacion"],
                                  cruda["descripcion"], cruda["fecha"], cruda["remoto"], cruda["contacto"], hoy)
        if post:
            post.update(ubicacion_deducida=cruda["ubicacion_deducida"],
                        ubicacion_sin_confirmar=cruda["ubicacion_sin_confirmar"])
            if (cruda["ubicacion_sin_confirmar"] or cruda["ubicacion_region"]) and cruda["remoto"] is None:
                post["modalidad"] = ""  # el post no dice la modalidad: no se supone presencial (ni remoto, P-20.1)
        from buscador import contrato
        motivo = "sin cargo del mapa" if not post else contrato.entregable_post(post)
        if motivo == "elegibilidad regional por confirmar":
            # P-16.6: el detalle (texto fijo del lector de lugar, sin datos del post) dice qué falta para medirlo.
            nota = post.get("nota_pais") or "sin nota"
            elegibilidad[nota] = elegibilidad.get(nota, 0) + 1
        clave = vacante.clave_post(post) if post else ""  # P-21.14: la misma vacante de dos reclutadoras
        if motivo or post["id"] in vistos or (clave and clave in vistos):
            motivos[motivo or "repetido"] = motivos.get(motivo or "repetido", 0) + 1
            continue
        vistos.update({post["id"], clave} - {""})
        posts.append(post)
        valer(item, cruda, post)
    deducidas = {}
    for p in posts:
        if p.get("ubicacion_deducida"):
            deducidas[p["ubicacion_deducida"]] = deducidas.get(p["ubicacion_deducida"], 0) + 1
    return formales, posts, {"consultas": len(consultas), "publicaciones": len(items) if isinstance(items, list) else 0,
                             "fichas_formales": len(formales), "posts": len(posts), "descartadas": motivos,
                             "ubicacion_deducida": deducidas,
                             "ubicacion_sin_confirmar": sum(1 for p in posts if p.get("ubicacion_sin_confirmar")),
                             **({"detalle_elegibilidad": elegibilidad} if elegibilidad else {}),
                             **({"completados": dict(completar.cifras)} if completar is not None else {}),
                             "gasto_reservado_usd": cargo, **medicion_posts(items, consultas, ejecucion),
                             **({"build_respaldo": True} if ejecucion.get("build_respaldo") else {}),
                             **gasto([ejecucion])}

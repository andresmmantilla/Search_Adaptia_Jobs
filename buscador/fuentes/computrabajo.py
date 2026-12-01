"""Computrabajo: portal donde se postula en el mismo sitio, en 17 países de la región. Sin sesión ni cookies.

Se leen solo rutas permitidas por su robots.txt: la búsqueda `/trabajo-de-<cargo>` (con `?p=` para paginar), su variante
remota `/trabajo-de-<cargo>-en-remoto` (P-17.1: es un camino, no un filtro), el listado remoto del día
`/empleos-en-remoto?pubdate=1` (P-21.21) y la ficha `/ofertas-de-trabajo/...`. El robots.txt (igual en los 18 países,
revisado el 30 nov) prohíbe los filtros (`pubdate=`, `sal=`, `cont=`…) solo dentro de `/ofertas-de-trabajo/*`: no en las
búsquedas ni en los listados. La publicación sale de `datePosted` (schema.org) de la ficha;
el texto visible suele ser la fecha de actualización («(actualizada)») y esa nunca se toma como publicación.
Como LinkedIn, rota las combinaciones (familia, país) y cada corrida toma las que hace más tiempo no se revisan.

P-21.21: barrido remoto sin palabra clave. Antes de las búsquedas por cargo, en cada país donde alguien acepta remoto se
lee el listado de remotas publicadas en las últimas 24 h (`/empleos-en-remoto?pubdate=1`; CO ≈ 25, MX ≈ 16: 1 o 2
páginas) y se quedan solo los avisos cuyo título es de un cargo buscado (su ficha se lee como la de cualquier otro).
Gasta del mismo tope de páginas, como mucho un tercio.
"""
import html
import re
import time
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from buscador import cobertura
from buscador.fuentes import jobposting

POR_PAGINA = 20  # avisos por página de la búsqueda
# P-19.3: una combinación (cargo × país × modalidad) que le sirve a alguien y lleva este número de días sin buscarse pasa
# al frente de la noche, sin subir el tope de búsquedas. Con el escenario de `docs/HISTORIAL_CAMBIOS.md` (≈130–160
# combinaciones útiles, 90 páginas por noche y entre 1 y 2 páginas por combinación) alcanzan unas 45–90 combinaciones
# por noche: se recorren todas en 2 a 4 días.
DIAS_SIN_BUSCAR = 3
NUNCA = 10 ** 4  # edad de una combinación que jamás se buscó
BLOQUEO = (403, 429)

NOMBRE = "Computrabajo"
SITIOS = {"AR": "ar", "BO": "bo", "CL": "cl", "CO": "co", "CR": "cr", "DO": "do", "EC": "ec", "GT": "gt", "HN": "hn",
          "MX": "mx", "NI": "ni", "PA": "pa", "PE": "pe", "PR": "pr", "PY": "py", "SV": "sv", "UY": "uy", "VE": "ve"}
CERRADA = re.compile(r"oferta (ya )?no est[aá] disponible|oferta (ha )?(caducad|finalizad|expirad)|ya no acepta", re.I)


def _texto(fragmento):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragmento or ""))).strip()


def slug(consulta):
    """«Diseñador UX/UI» → «disenador-ux-ui» (formato de la búsqueda de Computrabajo)."""
    base = unicodedata.normalize("NFKD", consulta).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", base).strip("-")


def fecha_relativa(texto, hoy):
    """«Hace 3 días», «Hace 5 horas», «Ayer», «Hoy» → fecha ISO; «(actualizada)» u otra cosa → ""."""
    t = (texto or "").lower()
    if "actualizad" in t:
        return ""
    base = date.fromisoformat(hoy)
    if "ayer" in t:
        return (base - timedelta(days=1)).isoformat()
    m = re.search(r"hace\s+(\d+)\s+(minuto|hora|d[ií]a|mes)", t)
    if m:
        n, unidad = int(m.group(1)), m.group(2)
        dias = 0 if unidad in ("minuto", "hora") else n if unidad.startswith("d") else 30 * n
        return (base - timedelta(days=dias)).isoformat()
    return base.isoformat() if re.search(r"\bhoy\b|hace\s+(unos\s+)?minutos", t) else ""


def tarjetas(pagina, sitio):
    """Avisos de una página de resultados: título, empresa, ciudad, modalidad, enlace e id."""
    filas = []
    for bloque in re.findall(r'<article class="box_offer[^"]*"[^>]*data-id=\'([0-9A-F]+)\'(.*?)</article>', pagina or "", re.S):
        aviso, cuerpo = bloque
        enlace = re.search(r'<a class="js-o-link[^"]*" href="([^"#]+)', cuerpo)
        titulo = re.search(r'<a class="js-o-link[^"]*"[^>]*>(.*?)</a>', cuerpo, re.S)
        empresa = re.search(r'offer-grid-article-company-url>(.*?)</a>', cuerpo, re.S) or \
            re.search(r'<p class="dFlex[^"]*fs16[^"]*">(.*?)</p>', cuerpo, re.S)
        lugar = re.search(r'<p class="fs16 fc_base mt5">\s*<span class="mr10">(.*?)</span>', cuerpo, re.S)
        # «Presencial y remoto» lleva el icono `i_home_office`; el remoto completo, `i_home` (antes no se leía: P-17.1).
        modo = re.search(r'i_home(?:_office)?"></span>(.*?)</span>', cuerpo, re.S)
        if not (enlace and titulo):
            continue
        ruta = enlace.group(1)
        filas.append({"id": aviso, "titulo": _texto(titulo.group(1)), "empresa": _texto(empresa.group(1)) if empresa else "",
                      "ciudad": _texto(lugar.group(1)) if lugar else "", "modalidad": _texto(modo.group(1)) if modo else "",
                      "enlace": ruta if ruta.startswith("http") else f"https://{sitio}.computrabajo.com{ruta}"})
    return filas


def ficha(pagina, hoy):
    """(descripción, fecha de publicación o "", cerrada)."""
    pagina = pagina or ""
    inicio = pagina.find("Descripción de la oferta")
    descripcion = ""
    if inicio >= 0:
        fin = min([i for i in (pagina.find("Palabras clave", inicio), pagina.find("<h2", inicio + 30)) if i > 0] or [inicio + 20000])
        descripcion = _texto(pagina[inicio + len("Descripción de la oferta"):fin].replace("<br", "\n<br"))
    # La publicación está en los datos estructurados de la oferta (schema.org JobPosting.datePosted). El texto visible
    # suele ser la fecha de actualización: solo se usa si no dice «actualizada».
    publicada = re.search(r'"datePosted"\s*:\s*"(\d{4}-\d{2}-\d{2})', pagina)
    fechas = re.findall(r'<p class="fc_aux fs13">\s*([^<]*(?:Hace|Ayer|Hoy)[^<]*)</p>', pagina)
    fecha = publicada.group(1) if publicada and publicada.group(1) <= hoy else \
        fecha_relativa(html.unescape(fechas[-1]) if fechas else "", hoy)
    return descripcion[:30000], fecha, bool(CERRADA.search(pagina))


def modalidad(texto):
    """(remoto para `vacante.crear`, sufijo de ubicación). «Presencial y remoto» es híbrido; no se inventa nada más."""
    t = (texto or "").lower()
    if "presencial y remoto" in t or "híbrido" in t or "hibrido" in t:
        return None, " (Híbrido)"
    if "remoto" in t:
        return True, " (Remoto)"
    if "presencial" in t:
        return None, " (Presencial)"
    return None, ""


REMOTO = ":REMOTO"
# P-21.26 (auditoría E-COB, 30 nov): la noche visita TODAS las combinaciones (antes, una cada 3–4 días): 2 nombres por
# visita (3 si quien la necesita va grave), páginas en anchura y hasta 5 por búsqueda. Si la combinación y el nombre ya
# se buscaron, solo lo publicado desde entonces (`pubdate`, permitido en `/trabajo-de-…`: el robots.txt solo lo
# prohíbe bajo `/ofertas-de-trabajo/`; comprobado el 1 dic); la primera vez (o tras días sin nada útil), sin filtro.
NOMBRES_VISITA = 2
MAX_PAGINAS = 5
PUBDATES = (1, 3, 7, 15)  # filtros del portal (también ofrece 30: para nosotros es lo mismo que sin filtro)


def pubdate(dias, max_dias=30):
    """El filtro de fecha más corto que cubre `dias` desde la última búsqueda, o None (sin filtro) si son muchos."""
    if dias >= max_dias:
        return None
    return next((v for v in PUBDATES if v >= dias), None)


BARRIDO_PAGINAS = 5  # P-21.21: páginas del listado remoto del día por país, como máximo (20 avisos cada una)


def _remoto_en(lugares):
    """Países de Computrabajo donde alguien del cargo acepta remoto: «REMOTO_CO» en los pares (clave, parámetros) de
    los lugares del panel. Las regiones («REMOTO_REGION_…») y «REMOTO_MUNDO» no son un sitio."""
    return {clave[7:] for clave, _ in lugares or [] if clave.startswith("REMOTO_")} & SITIOS.keys()


def _turnos(fid, resto, es, codigo, sufijo, con_es):
    """Turnos de un cargo en un país («CO» o, con sufijo, «CO:REMOTO»): los títulos generales y, si alguien de ahí
    acepta español, los en español («CO:ES», «CO:ES:REMOTO»)."""
    salida = [(fid, resto, codigo + sufijo, {})] if resto else []
    if con_es:
        salida.append((fid, es, codigo + ":ES" + sufijo, {}))
    elif not resto and es:  # todos sus títulos son en español: un solo turno, sin repetir la misma búsqueda
        salida.append((fid, es, codigo + sufijo, {}))
    return salida


def combinaciones(mapa, nombres):
    """(familia, consultas, lugar, {}) por cargo y país. Contrato v44: los títulos en español tienen su propio turno
    («CO:ES») en los países de quienes aceptan avisos en español (v50); antes compartían la rotación con los de inglés.
    P-17.1: si alguien del cargo acepta remoto en ese país, además su turno remoto («CO:REMOTO», «CO:ES:REMOTO»), que
    pide `/trabajo-de-<cargo>-en-remoto`. Rota con los demás: el presupuesto de búsquedas no cambia."""
    salida = []
    for f in mapa:
        es = list(f.get("consultas_es") or [])
        resto = [c for c in cobertura.consultas(f) if c not in es]
        remoto, remoto_es = _remoto_en(f.get("lugares")), _remoto_en(f.get("lugares_es"))
        for codigo in f.get("paises_objetivo", list(nombres)):
            if codigo not in SITIOS:
                continue
            con_es = bool(es) and codigo in (f.get("paises_es") or [])
            salida += _turnos(f["id"], resto, es, codigo, "", con_es)
            if codigo in remoto:
                salida += _turnos(f["id"], resto, es, codigo, REMOTO, con_es and codigo in remoto_es)
    return salida


def edad(combinacion, estado, hoy):
    """Días desde la última vez que se buscó la combinación (`NUNCA` si jamás)."""
    ultima = estado.get(f"{combinacion[0]}@{combinacion[2]}")
    try:
        return (date.fromisoformat(hoy) - date.fromisoformat(ultima)).days
    except (TypeError, ValueError):
        return NUNCA


def vencidas_primero(todas, estado, hoy, dias=DIAS_SIN_BUSCAR):
    """P-19.3: el reparto por persona (`cobertura.repartir`) pone siempre al frente los lugares principales de cada
    persona, así que una combinación secundaria (otro país, el turno remoto o el de nombres en español) podía no
    buscarse nunca. Aquí las que sirven a alguien y llevan `dias` o más sin buscarse van primero, las más viejas antes
    (quien va corto cuenta como si llevara `dias` días más); el resto sigue en el orden del reparto. Solo cambia el
    orden: el tope de búsquedas es el mismo. En «Buscar ahora» (contrato v47) y sin personas (modo heredado) no cambia."""
    if cobertura.modo_faltantes():
        return todas
    servidas = {id(c) for lista in cobertura.de_personas(todas).values() for c in lista}
    vencidas = [c for c in todas if id(c) in servidas and edad(c, estado, hoy) >= dias]
    if not vencidas:
        return todas
    vencidas.sort(key=lambda c: -(edad(c, estado, hoy) + (dias if cobertura.va_primero(c[0], c[2]) else 0)))
    ids = {id(c) for c in vencidas}
    return vencidas + [c for c in todas if id(c) not in ids]


def paises_remotos(mapa, nombres):
    """P-21.21: países de Computrabajo donde alguien de algún cargo acepta remoto (los del barrido remoto)."""
    salida = set()
    for f in mapa:
        salida |= (_remoto_en(f.get("lugares")) | _remoto_en(f.get("lugares_es"))) & set(f.get("paises_objetivo", nombres))
    return [c for c in SITIOS if c in salida]


def buscar(cliente, mapa, paises_activos, estado, presupuesto, hoy=None, max_fichas=120, reloj=time.monotonic,
           limite_segundos=None, prioritarias=(), max_paginas=MAX_PAGINAS, desfase_terminos=0,
           barrido_paginas=BARRIDO_PAGINAS, nombres_visita=NOMBRES_VISITA, max_dias=30):
    """Recorre (familia, país) menos recientes hasta gastar el presupuesto de páginas y lee las fichas. Antes, el
    barrido remoto del día en los países donde alguien acepta remoto (P-21.21).
    `paises_activos`: [(código, nombre)]. Devuelve (vacantes crudas, estadísticas)."""
    hoy = hoy or datetime.now(timezone.utc).date().isoformat()
    inicio = reloj()
    nombres = dict(paises_activos)
    todas = combinaciones(mapa, nombres)
    todas = vencidas_primero(cobertura.repartir(todas, estado, hoy, prioritarias), estado, hoy)
    estado_antes = dict(estado)  # para la edad de las que queden sin visitar
    avisos, vistos = [], set()
    hechas = fallidas = seguidas = 0
    busquedas_remoto = avisos_remoto = 0
    es_del_cargo = cobertura.titulos_del_cargo(mapa)  # v50: también en una búsqueda profunda fuera del mapa
    # P-21.21: barrido remoto sin palabra clave, como mucho un tercio del tope de páginas.
    barrido = {"paises": 0, "paginas": 0, "avisos": 0, "del_cargo": 0, "fallidas": 0}
    tope_barrido = presupuesto // 3 if barrido_paginas > 0 else 0
    familia_de = es_del_cargo.familia_de  # el aviso entra a las fichas como si lo hubiera traído su cargo
    # P-21.22: en la pasada enfocada, primero el país de la persona más grave.
    for codigo in cobertura.por_gravedad(paises_remotos(mapa, nombres)) if tope_barrido else []:
        if barrido["paginas"] >= tope_barrido or seguidas >= 4 or \
                (limite_segundos is not None and reloj() - inicio >= limite_segundos):
            break
        barrido["paises"] += 1
        sitio = SITIOS[codigo]
        for pagina in range(1, barrido_paginas + 1):
            if barrido["paginas"] >= tope_barrido or (limite_segundos is not None and reloj() - inicio >= limite_segundos):
                break
            r = cliente.get(f"https://{sitio}.computrabajo.com/empleos-en-remoto?pubdate=1" + (f"&p={pagina}" if pagina > 1 else ""))
            hechas += 1
            busquedas_remoto += 1
            barrido["paginas"] += 1
            if r is None or r.status_code != 200:
                fallidas += 1
                barrido["fallidas"] += 1
                seguidas += 1 if r is None or r.status_code in BLOQUEO or r.status_code >= 500 else 0
                break
            seguidas = 0
            filas = tarjetas(r.text, sitio)
            barrido["avisos"] += len(filas)
            for f in filas:
                familia = familia_de(f["titulo"]) if f["id"] not in vistos else None
                if familia:  # solo lo de un cargo buscado; lo demás ni se guarda (se descartaría «sin familia»)
                    vistos.add(f["id"])
                    avisos_remoto += 1
                    barrido["del_cargo"] += 1
                    avisos.append(dict(f, pais=codigo, familia=familia))
            if len(filas) < POR_PAGINA:
                break
    # Un bloqueo del listado remoto no corta las búsquedas por cargo ni las fichas: son otras rutas.
    seguidas = 0
    # P-21.26: en anchura. Primero la página 1 del primer nombre de TODAS las combinaciones, luego la del segundo
    # nombre…; después las páginas siguientes (hasta `max_paginas`) de las que se llenaron, primero las de quien va más
    # grave. Así cada combinación se visita cada noche y la profundidad va a quien más la necesita.
    graves = cobertura.gravedades(todas)
    pendientes, visitadas, pubdates = [], set(), Counter()

    def sin_tiempo():
        return limite_segundos is not None and reloj() - inicio >= limite_segundos

    def pedir(b, familia, lugar, pagina):
        """Una página de una búsqueda: (tarjetas, o None si falló; ¿página llena?; ¿bloqueo o caída?)."""
        nonlocal hechas, fallidas, seguidas, busquedas_remoto, avisos_remoto
        codigo, en_remoto = lugar.split(":")[0], lugar.endswith(REMOTO)
        sitio = SITIOS[codigo]
        filtro = pubdate(b.dias, max_dias)
        consulta = [f"pubdate={filtro}"] if filtro else []
        consulta += [f"p={pagina}"] if pagina > 1 else []
        url = f"https://{sitio}.computrabajo.com/trabajo-de-{slug(b.terminos[0])}" + ("-en-remoto" if en_remoto else "") \
            + ("?" + "&".join(consulta) if consulta else "")
        r = cliente.get(url)
        hechas += 1
        busquedas_remoto += en_remoto
        cobertura.anotar_busqueda("computrabajo", familia, lugar)
        if r is None or r.status_code != 200:
            fallidas += 1
            seguidas += 1
            return None, False, r is None or r.status_code in BLOQUEO or r.status_code >= 500
        seguidas = 0
        pubdates[filtro or 0] += 1
        filas = tarjetas(r.text, sitio)
        for f in filas:
            if f["id"] not in vistos:
                vistos.add(f["id"])
                avisos_remoto += en_remoto
                # La modalidad sale de la tarjeta («Remoto», icono `i_home`), nunca de la ruta pedida.
                avisos.append(dict(f, pais=codigo, familia=familia))
        llena = len(filas) >= POR_PAGINA
        cobertura.anotar_paginas(estado, b, hoy, pagina, not llena)
        return filas, llena, False

    def nombres_de(c):
        return min(len(c[1]), cobertura.nombres_por_visita(nombres_visita, graves.get(id(c), 0)))

    def siguiente(dato, pagina):
        filas, llena, _ = pedir(*dato, pagina)
        return None if filas is None else llena

    def seguir():
        return hechas < presupuesto and seguidas < 4 and not sin_tiempo()
    paginas_extra = 0
    for k in range(max(map(nombres_de, todas), default=0)):
        for c in todas:
            familia, consultas, lugar, _ = c
            if hechas >= presupuesto or seguidas >= 4 or sin_tiempo():
                break
            if k >= nombres_de(c):
                continue
            b = cobertura.siguiente_busqueda(consultas, hoy, 1, f"{familia}@{lugar}", estado, max_dias=max_dias,
                                             desfase=desfase_terminos + cobertura.desfase_nombres(hoy, nombres_visita, k))
            if b is None:  # contrato v47: ya se buscó hoy y no queda nada nuevo ahí
                continue
            filas, llena, bloqueada = pedir(b, familia, lugar, b.desde + 1)  # las páginas empiezan en 1
            if filas is not None or not bloqueada:
                # P-19.3: un bloqueo o una caída sin leer nada no cuenta como búsqueda hecha
                cobertura.anotar_hecha(estado, b, hoy)
                visitadas.add(id(c))
            if llena:
                item = (graves.get(id(c), 0), b.desde + 2, b.desde + max_paginas, (b, familia, lugar))
            # En «Buscar ahora» la misma combinación vuelve en otras vueltas: sus páginas se leen seguidas, como
            # antes (si quedaran para el final, la vuelta siguiente pediría otra vez las mismas).
                if cobertura.modo_faltantes():
                    paginas_extra += cobertura.paginas_siguientes([item], siguiente, seguir)
                else:
                    pendientes.append(item)
    paginas_extra += cobertura.paginas_siguientes(pendientes, siguiente, seguir)
    # Contrato v49: solo se lee la ficha de un aviso cuyo título es de un cargo buscado (los demás se descartan después
    # por «sin familia» y gastaban las fichas: el 25 nov quedaron 554 de 739 avisos guardados sin descripción), y
    # primero las de cargos con personas cortas en ese país.
    unicas = {id(c): c for c in todas}  # en «Buscar ahora» una combinación puede venir varias veces (vueltas)
    sin_visitar = [c for i, c in unicas.items() if i not in visitadas]
    del_cargo = {a["id"] for a in avisos if es_del_cargo(a["titulo"], a["familia"])}
    avisos.sort(key=lambda a: a["familia"] not in prioritarias)
    avisos.sort(key=lambda a: not cobertura.va_primero(a["familia"], a["pais"]))  # estable
    crudas, con_ficha, cerradas = [], 0, 0
    for a in avisos:
        descripcion, fecha, cerrada = "", "", False
        if a["id"] in del_cargo and con_ficha < max_fichas and seguidas < 4 \
                and not (limite_segundos is not None and reloj() - inicio >= limite_segundos):
            r = cliente.get(a["enlace"])
            if r is not None and r.status_code == 200:
                descripcion, fecha, cerrada = ficha(r.text, hoy)
                con_ficha += 1
                seguidas = 0
                jobposting.anotar_leida(r, a["enlace"], descripcion, cerrada)  # P-21.26: vale como comprobación
            elif r is not None and r.status_code in (403, 429):
                seguidas += 1
        if cerrada:
            cerradas += 1
            continue
        remoto, sufijo = modalidad(a["modalidad"])
        crudas.append({"titulo": a["titulo"], "empresa": a["empresa"],
                       "ubicacion": ", ".join(x for x in (a["ciudad"], nombres.get(a["pais"], a["pais"])) if x) + sufijo,
                       "descripcion": descripcion, "fecha": fecha, "enlace": a["enlace"], "enlace_directo": "",
                       "remoto": remoto, "fuente": NOMBRE})
    stats = {"busquedas": hechas, "fallidas": fallidas, "avisos": len(avisos), "del_cargo": len(del_cargo),
             "con_descripcion": con_ficha, "cerradas": cerradas, "combinaciones_total": len(todas),
             "busquedas_remoto": busquedas_remoto, "avisos_remoto": avisos_remoto,
             # P-21.26: combinaciones visitadas hoy y la edad (días) de la más vieja que quedó sin visitar.
             "combinaciones_visitadas": len(visitadas), "sin_visitar": len(sin_visitar),
             "edad_max_sin_visitar": max((min(edad(c, estado_antes, hoy), 999) for c in sin_visitar), default=0),
             "paginas_extra": paginas_extra, "con_pubdate": sum(n for f, n in pubdates.items() if f)}
    if barrido["paises"]:
        stats["barrido_remoto"] = barrido
    return crudas, stats


def completar_descripciones(cliente, previas, max_fichas, hoy=None, max_dias=30, reloj=time.monotonic,
                            limite_segundos=None):
    """Contrato v49: relee la ficha de los avisos de Computrabajo ya guardados que quedaron sin descripción (sin ella no
    se sabe el idioma ni la fecha y la vacante no se puede entregar). Primero lo que sirve a quien va corto y lo más
    reciente; igual que la relectura de LinkedIn. Devuelve (crudas con descripción, estadísticas)."""
    hoy = hoy or datetime.now(timezone.utc).date().isoformat()
    inicio = reloj()
    desde = (datetime.fromisoformat(hoy) - timedelta(days=max_dias)).date().isoformat()
    candidatas = [v for v in previas if v.get("fuente") == NOMBRE and len(v.get("_descripcion") or "") < 200
                  and ".computrabajo.com/" in (v.get("enlace") or "")
                  and (v.get("fecha_publicacion") or v.get("visto_ultima_vez") or "") >= desde]
    candidatas.sort(key=lambda v: v.get("visto_primera_vez") or "", reverse=True)
    candidatas = cobertura.por_necesidad(candidatas)  # contrato v50: por turnos entre personas, primero quien va corta
    crudas, peticiones, cerradas, seguidas = [], 0, 0, 0
    for v in candidatas:
        if peticiones >= max_fichas or seguidas >= 4 or (limite_segundos is not None and reloj() - inicio >= limite_segundos):
            break
        r = cliente.get(v["enlace"])
        peticiones += 1
        if r is None or r.status_code != 200:
            seguidas += 1 if (r is not None and r.status_code in (403, 429)) else 0
            continue
        seguidas = 0
        descripcion, fecha, cerrada = ficha(r.text, hoy)
        jobposting.anotar_leida(r, v["enlace"], descripcion, cerrada)  # P-21.26: vale como comprobación
        if cerrada:
            cerradas += 1
            continue
        if len(descripcion) < 200:
            continue
        crudas.append({"titulo": v["titulo"], "empresa": v["empresa"], "ubicacion": v.get("ubicacion", ""),
                       "descripcion": descripcion, "fecha": fecha or v.get("fecha_publicacion", ""),
                       "enlace": v["enlace"], "enlace_directo": "",
                       "remoto": True if v.get("modalidad") == "remoto" else None, "fuente": NOMBRE})
    return crudas, {"pendientes": len(candidatas), "peticiones": peticiones, "con_descripcion": len(crudas),
                    "cerradas": cerradas}

"""Portales de empleo de las empresas (Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Recruitee y, desde la
P-17.9, Teamtailor, Personio y JazzHR): API y feeds públicos, gratis, y todo lo que publican está abierto y es el aviso
original. Los tres últimos responden XML (RSS de Teamtailor, XML de Personio, feed de JazzHR) y se leen a un dict
`{"jobs": [...]}` con los campos ya extraídos; el resto del módulo los trata como a los demás.

La lista de empresas (`datos/empresas_ats.csv`) crece sola: cada noche se prueban, en cada sistema, los nombres de las
empresas que trajeron las demás fuentes (LinkedIn, Indeed, tableros remotos). Las que tienen
portal quedan en la lista y se leen todas las noches.
"""
import csv
import logging
import re
import time
# Se rechazan DOCTYPE y entidades antes de leer (`_xml`): sin ellos no hay expansión de entidades.
import xml.etree.ElementTree as ET  # nosec B405
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from requests import RequestException
from urllib3.exceptions import HTTPError

from buscador import familias, normalizar

NOMBRE = "Portales de empresas"
RUTA = Path(__file__).resolve().parent.parent.parent / "datos" / "empresas_ats.csv"   # lista inicial (en main)
CAMPOS = ["empresa", "sistema", "slug", "origen", "agregada"]
SISTEMAS = ["greenhouse", "lever", "ashby", "workable", "smartrecruiters", "recruitee", "teamtailor", "personio", "jazzhr"]
# P-17.9: sistemas que responden XML. Comparten un tope de tiempo propio en `buscar` y se leen primero (son tableros
# pequeños de empresas hispanas): así no los deja fuera el límite de la fuente ni le quitan más que ese tope.
XML = ("teamtailor", "personio", "jazzhr")
TOPE_SEGUNDOS_XML = 240
PARTE_XML = 0.15           # y nunca más de esta parte del límite de la fuente (captura horaria: 18 de 120 s)
TT_POR_PAGINA = 500        # Teamtailor da 100 por defecto; con per_page acepta más y pagina con offset
TT_PAGINA_MINIMA = 100     # una página con 100 o más puede venir recortada: se pide la siguiente para confirmarlo
# Personio no da por cerrado nada: su tablero se lee en .de, pero otras fuentes enlazan el mismo aviso en .com y
# `bodega.limpiar` compara enlaces exactos. Lo que se cierre en Personio lo detecta la comprobación de enlaces.
SIN_CIERRES = {"personio"}
TT_MAX_PAGINAS = 10
# El identificador va como etiqueta DNS en estos sistemas (Teamtailor admite además una región: «alegra.na»).
_ETIQUETA = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_EN_HOST = {"recruitee": re.compile(_ETIQUETA, re.I), "personio": re.compile(_ETIQUETA, re.I),
            "teamtailor": re.compile(rf"{_ETIQUETA}(?:\.(?:na|eu))?", re.I)}


def url_api(sistema, slug):
    return {
        "greenhouse": f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true",
        "lever": f"https://api.lever.co/v0/postings/{slug}?mode=json",
        "ashby": f"https://api.ashbyhq.com/posting-api/job-board/{slug}",
        "workable": f"https://apply.workable.com/api/v1/widget/accounts/{slug}",
        "smartrecruiters": f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100",
        "recruitee": f"https://{slug}.recruitee.com/api/offers/",
        "teamtailor": f"https://{slug}.teamtailor.com/jobs.rss?per_page={TT_POR_PAGINA}",
        # Solo el dominio .de: el robots.txt de jobs.personio.com prohíbe todo (verificado el 28 nov).
        "personio": f"https://{slug}.jobs.personio.de/xml?language=es",
        "jazzhr": f"https://app.jazz.co/feeds/export/jobs/{slug}",
    }[sistema]


_PROLOGO_PELIGROSO = re.compile(rb"^(?:\xef\xbb\xbf)?\s*(?:<\?[^>]*\?>\s*|<!--.*?-->\s*)*<!(?:DOCTYPE|ENTITY)",
                                re.I | re.S)


def _xml(contenido):
    """Raíz de un documento XML, o None. Sin DOCTYPE ni entidades: un feed de empleo no los necesita."""
    if isinstance(contenido, str):
        contenido = contenido.encode("utf-8")
    # El prólogo (antes del primer elemento) no puede declarar nada: ni DOCTYPE ni ENTITY. Un «<!DOCTYPE html>» dentro
    # de una descripción en CDATA no cuenta. UTF-16 (marca BOM) se rechaza: estos feeds son UTF-8.
    if not contenido or contenido.startswith((b"\xff\xfe", b"\xfe\xff")) or _PROLOGO_PELIGROSO.match(contenido):
        return None
    try:
        return ET.fromstring(contenido)  # nosec B314
    except ET.ParseError:
        return None


def _hijo(nodo, nombre):
    return " ".join((nodo.findtext(nombre) or "").split())


def _fecha_rss(valor):
    try:
        return parsedate_to_datetime(valor).isoformat() if valor else ""
    except (TypeError, ValueError):
        return ""


_TT = "{https://teamtailor.com/locations}"
_MODO_TT = {"fully": (True, " (Remoto)"), "hybrid": (None, " (Híbrido)"), "none": (None, " (Presencial)"),
            "onsite": (None, " (Presencial)")}   # «temporary» (remoto temporal) u otro valor: no se afirma nada
_REMOTA = re.compile(r"^\s*(remote|remoto|teletrabajo|home ?office)\b", re.I)


def leer_xml(sistema, contenido):
    """{"jobs": [...]} con los campos de cada aviso, o None si la respuesta no es un feed de ese sistema."""
    raiz = _xml(contenido)
    if raiz is None:
        return None
    trabajos = []
    if sistema == "teamtailor":
        canal = raiz.find("channel")
        if raiz.tag != "rss" or canal is None:
            return None
        for it in canal.findall("item"):
            lugares = it.findall(f"{_TT}locations/{_TT}location")
            ubicacion = "; ".join(", ".join(x for x in (_hijo(l, f"{_TT}city"), _hijo(l, f"{_TT}country")) if x)
                                  for l in lugares)
            remoto, sufijo = _MODO_TT.get(_hijo(it, "remoteStatus").lower(), (None, ""))
            trabajos.append({"id": _hijo(it, "guid"), "titulo": _hijo(it, "title"), "enlace": _hijo(it, "link"),
                             "ubicacion": ubicacion + sufijo if ubicacion else sufijo.strip(" ()"),
                             "publicada_en": _fecha_rss(_hijo(it, "pubDate")),
                             "descripcion": it.findtext("description") or "", "remoto": remoto})
    elif sistema == "personio":
        if raiz.tag != "workzag-jobs":
            return None
        for pos in raiz.findall("position"):
            oficinas = [_hijo(pos, "office")] + [" ".join((o.text or "").split())
                                                 for o in pos.findall("additionalOffices/office")]
            oficinas = [o for o in dict.fromkeys(oficinas) if o]
            partes = [_hijo(d, "name") + "\n" + (d.findtext("value") or "")
                      for d in pos.findall("jobDescriptions/jobDescription")]
            trabajos.append({"id": _hijo(pos, "id"), "titulo": _hijo(pos, "name"), "ubicacion": ", ".join(oficinas),
                             "publicada_en": _hijo(pos, "createdAt"), "descripcion": "\n".join(partes),
                             "remoto": True if any(_REMOTA.match(o) for o in oficinas) else None})
    elif sistema == "jazzhr":
        if raiz.tag != "jobs":
            return None
        for j in raiz.findall("job"):
            if _hijo(j, "status").lower() not in ("", "open"):
                continue
            ident = _hijo(j, "id")
            # JazzHR no publica la fecha, pero su id la lleva: job_AAAAMMDDhhmmss_… (fecha de creación del aviso).
            m = re.match(r"job_(\d{4})(\d{2})(\d{2})\d{6}_", ident)
            trabajos.append({"id": ident, "titulo": _hijo(j, "title"), "enlace": _hijo(j, "url"),
                             "ubicacion": ", ".join(x for x in (_hijo(j, "city"), _hijo(j, "state"),
                                                                _hijo(j, "country")) if x),
                             "publicada_en": f"{m[1]}-{m[2]}-{m[3]}" if m else "",
                             "descripcion": j.findtext("description") or "", "remoto": None})
    else:
        return None
    return {"jobs": trabajos}


def _datos(sistema, r):
    """Lo que trae una respuesta HTTP 200: JSON o, en los sistemas XML, el feed ya leído. None si no se entiende."""
    if sistema in XML:
        contenido = getattr(r, "content", None)
        return leer_xml(sistema, contenido if isinstance(contenido, bytes) else r.text)
    try:
        return r.json()
    except ValueError:
        return None


def _pedir(cliente, sistema, url):
    if sistema not in XML:
        return cliente.json(url, pausar=False)
    r = cliente.get(url, pausar=False)
    if r is None or r.status_code != 200:
        return None
    return _datos(sistema, r)


def tiene_forma(sistema, datos):
    """true si la respuesta es un tablero de ese sistema con al menos una vacante (algunos responden 200 vacío)."""
    if sistema == "lever":
        return isinstance(datos, list) and len(datos) > 0
    if sistema == "smartrecruiters":
        return isinstance(datos, dict) and datos.get("totalFound", 0) > 0
    if sistema == "recruitee":
        return isinstance(datos, dict) and len(datos.get("offers") or []) > 0
    return isinstance(datos, dict) and len(datos.get("jobs") or []) > 0


def respuesta_valida(sistema, datos):
    if sistema == "lever":
        return isinstance(datos, list)
    campo = {"smartrecruiters": "content", "recruitee": "offers"}.get(sistema, "jobs")
    return isinstance(datos, dict) and isinstance(datos.get(campo), list)


def slugs_para(nombre):
    """Nombres de tablero a probar para una empresa: 'Mercado Libre' → mercadolibre, mercado-libre."""
    base = normalizar.empresa(nombre)
    base = re.sub(r"\b(colombia|mexico|brasil|brazil|argentina|chile|peru|latam|latin america|technologies|technology|"
                  r"tech|labs|digital|software|solutions|services|global|holdings)\b", " ", base).strip()
    salida = []
    for s in (base.replace(" ", ""), base.replace(" ", "-")):
        if len(s) > 2 and s not in salida:
            salida.append(s)
    return salida


def _dia(valor):
    if not valor:
        return ""
    try:
        if isinstance(valor, (int, float)):
            return datetime.fromtimestamp(valor / 1000 if valor > 1e11 else valor, tz=timezone.utc).date().isoformat()
        return str(valor)[:10]
    except (ValueError, OSError):
        return ""


def _texto(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", normalizar_html(html))).strip()


def normalizar_html(html):
    import html as h
    return h.unescape(h.unescape(str(html or "")))


def vacantes_de(sistema, datos, empresa, slug):
    """Vacantes crudas del tablero de una empresa."""
    base = {"empresa": empresa, "fuente": f"{NOMBRE} ({sistema})"}
    salida = []
    if sistema == "greenhouse":
        for j in datos.get("jobs") or []:
            salida.append(dict(base, titulo=j.get("title", ""), ubicacion=(j.get("location") or {}).get("name", ""),
                               enlace=j.get("absolute_url", ""), fecha=_dia(j.get("first_published")),
                               publicada_en=j.get("first_published", ""), fecha_origen="first_published",
                               descripcion=_texto(j.get("content"))[:30000], remoto=None))
    elif sistema == "lever":
        for j in datos:
            cat = j.get("categories") or {}
            contenido = [j.get("descriptionPlain") or _texto(j.get("description"))]
            for lista in j.get("lists") or []:
                contenido += [_texto(lista.get("text")), _texto(lista.get("content"))]
            contenido += [_texto(j.get("additionalPlain") or j.get("additional"))]
            salida.append(dict(base, titulo=j.get("text", ""),
                               ubicacion=" ".join(x for x in [cat.get("location", ""), " ".join(cat.get("allLocations") or [])] if x),
                               enlace=j.get("hostedUrl", ""), fecha=_dia(j.get("createdAt")),
                               publicada_en=j.get("createdAt", ""),
                               descripcion="\n".join(x for x in contenido if x)[:30000],
                               remoto=True if (j.get("workplaceType") == "remote") else None))
    elif sistema == "ashby":
        for j in datos.get("jobs") or []:
            if j.get("isListed") is False:
                continue
            lugares = [j.get("location") or ""] + [x.get("location", "") for x in j.get("secondaryLocations") or []]
            salida.append(dict(base, titulo=j.get("title", ""), ubicacion=", ".join(x for x in lugares if x),
                               enlace=j.get("jobUrl", ""), fecha=_dia(j.get("publishedAt")),
                               publicada_en=j.get("publishedAt", ""),
                               descripcion=(j.get("descriptionPlain") or _texto(j.get("descriptionHtml")))[:30000],
                               remoto=True if j.get("isRemote") else None))
    elif sistema == "workable":
        for j in datos.get("jobs") or []:
            salida.append(dict(base, titulo=j.get("title", ""),
                               ubicacion=", ".join(x for x in [j.get("city"), j.get("state"), j.get("country")] if x),
                               enlace=j.get("url") or j.get("shortlink") or "", fecha=_dia(j.get("published_on") or j.get("created_at")),
                               publicada_en=j.get("published_on") or j.get("created_at", ""),
                               descripcion="", _detalle=j.get("shortcode", ""),
                               remoto=True if j.get("telecommuting") else None))
    elif sistema == "smartrecruiters":
        for j in datos.get("content") or []:
            loc = j.get("location") or {}
            salida.append(dict(base, titulo=j.get("name", ""),
                               ubicacion=", ".join(x for x in [loc.get("city"), loc.get("country")] if x),
                               enlace=f"https://jobs.smartrecruiters.com/{slug}/{j.get('id')}", fecha=_dia(j.get("releasedDate")),
                               publicada_en=j.get("releasedDate", ""),
                               descripcion="", _detalle=j.get("id", ""), remoto=True if loc.get("remote") else None))
    elif sistema == "recruitee":
        for j in datos.get("offers") or []:
            salida.append(dict(base, titulo=j.get("title", ""), ubicacion=j.get("location", ""),
                               enlace=j.get("careers_url", ""), fecha=_dia(j.get("published_at")),
                               publicada_en=j.get("published_at", ""),
                               descripcion=_texto(j.get("description"))[:30000], remoto=True if j.get("remote") else None))
    elif sistema in XML:
        for j in datos.get("jobs") or []:
            enlace = j.get("enlace") or (f"https://{slug}.jobs.personio.de/job/{j['id']}" if sistema == "personio" and j.get("id") else "")
            salida.append(dict(base, titulo=j.get("titulo", ""), ubicacion=j.get("ubicacion", ""), enlace=enlace,
                               fecha=_dia(j.get("publicada_en")), publicada_en=j.get("publicada_en", ""),
                               fecha_origen="id del aviso" if sistema == "jazzhr" and j.get("publicada_en") else "",
                               descripcion=_texto(j.get("descripcion"))[:30000], remoto=j.get("remoto")))
    return [v for v in salida if v["titulo"] and v["enlace"]]


def leer_lista(*rutas):
    """Tableros conocidos: la lista inicial del repositorio más los que la bodega descubrió (sin repetir)."""
    filas = {}
    for ruta in rutas or (RUTA,):
        ruta = Path(ruta)
        if not ruta.exists():
            continue
        with open(ruta, encoding="utf-8") as f:
            for fila in csv.DictReader(f):
                if fila.get("slug") and fila.get("sistema"):
                    filas.setdefault((fila["sistema"], fila["slug"]), fila)
    return list(filas.values())


def guardar_lista(filas, ruta=RUTA):
    filas = sorted({(f["sistema"], f["slug"]): f for f in filas}.values(), key=lambda f: (f["empresa"].lower(), f["sistema"]))
    Path(ruta).parent.mkdir(parents=True, exist_ok=True)
    with open(ruta, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS)
        w.writeheader()
        for fila in filas:
            w.writerow({k: fila.get(k, "") for k in CAMPOS})


def probar(cliente, nombre, bloqueados):
    """Primer tablero con vacantes para una empresa, o None. `bloqueados`: sistemas que respondieron 429 en esta corrida
    (no se insiste: Workable limita mucho las consultas)."""
    for slug in slugs_para(nombre):
        for sistema in SISTEMAS:
            if sistema in bloqueados:
                continue
            # Recruitee, Teamtailor y Personio usan el identificador como etiqueta DNS; los demás lo llevan en la ruta.
            # No truncar: se consultaría el tablero de una empresa distinta.
            if sistema in _EN_HOST and not _EN_HOST[sistema].fullmatch(slug):
                continue
            try:
                r = cliente.get(url_api(sistema, slug), reintentar_429=False, pausar=False)
            except (RequestException, HTTPError, ValueError) as e:
                logging.getLogger(__name__).warning("Candidato de %s omitido por %s; se continúa el descubrimiento",
                                                    sistema, type(e).__name__)
                continue
            if r is None:
                continue
            if r.status_code == 429:
                bloqueados.add(sistema)
                continue
            if r.status_code != 200:
                continue
            datos = _datos(sistema, r)
            if tiene_forma(sistema, datos):
                return {"empresa": nombre.strip(), "sistema": sistema, "slug": slug}
    return None


def descubrir(cliente, nombres, estado, maximo, hoy, conocidas_filas, origen="otras fuentes", reprobar_dias=30, hilos=8):
    """Prueba los nombres de empresas en cada sistema; devuelve (filas nuevas con portal, empresas probadas).
    estado: {empresa normalizada: fecha de la última prueba}; no se vuelve a probar antes de `reprobar_dias`."""
    from concurrent.futures import ThreadPoolExecutor
    conocidas = {normalizar.empresa(f["empresa"]) for f in conocidas_filas}
    por_probar, vistas = [], set()
    for nombre in nombres:
        clave = normalizar.empresa(nombre)
        if not clave or clave in conocidas or clave in vistas or len(clave) < 3:
            continue
        ultima = estado.get(clave)
        if ultima and (datetime.fromisoformat(hoy) - datetime.fromisoformat(ultima)).days < reprobar_dias:
            continue
        vistas.add(clave)
        por_probar.append(nombre)
        if len(por_probar) >= maximo:
            break
    bloqueados = set()
    with ThreadPoolExecutor(hilos) as ex:
        hallados = list(ex.map(lambda n: probar(cliente, n, bloqueados), por_probar))
    for nombre in por_probar:
        estado[normalizar.empresa(nombre)] = hoy
    nuevas = [dict(h, origen=origen, agregada=hoy) for h in hallados if h]
    return nuevas, len(por_probar)


def _tablero_completo(cliente, sistema, slug, plazo=None):
    datos = _pedir(cliente, sistema, url_api(sistema, slug))
    if sistema == "teamtailor" and isinstance(datos, dict):
        return _teamtailor_completo(cliente, slug, datos, plazo)
    if sistema != "smartrecruiters" or not isinstance(datos, dict):
        return datos
    # No declarar cerradas ofertas que simplemente están fuera de la primera página.
    contenido = list(datos.get("content") or [])
    total = datos.get("totalFound", len(contenido))
    while len(contenido) < total:
        if plazo and time.monotonic() >= plazo:
            return None
        pagina = cliente.json(url_api(sistema, slug) + f"&offset={len(contenido)}", pausar=False)
        nuevos = (pagina or {}).get("content") or []
        if not nuevos or {j.get("id") for j in nuevos} <= {j.get("id") for j in contenido}:
            return None  # lectura parcial: no es evidencia de cierre
        contenido.extend(nuevos)
    return dict(datos, content=contenido)


def _teamtailor_completo(cliente, slug, datos, plazo):
    """Páginas siguientes del RSS (offset) si la primera vino llena. Lectura parcial → None (no es evidencia de cierre)."""
    trabajos = list(datos["jobs"])
    ultima = len(trabajos)
    vistos = {j["id"] or j["enlace"] for j in trabajos}
    for _ in range(TT_MAX_PAGINAS - 1):
        if ultima < min(TT_PAGINA_MINIMA, TT_POR_PAGINA):
            return {"jobs": trabajos}
        if plazo and time.monotonic() >= plazo:
            return None
        pagina = _pedir(cliente, "teamtailor", url_api("teamtailor", slug) + f"&offset={len(trabajos)}")
        nuevos = (pagina or {}).get("jobs") or []
        claves = {j["id"] or j["enlace"] for j in nuevos}
        if pagina is None or (nuevos and claves <= vistos):
            return None
        trabajos.extend(nuevos)
        vistos |= claves
        ultima = len(nuevos)
    return {"jobs": trabajos} if ultima < min(TT_PAGINA_MINIMA, TT_POR_PAGINA) else None


def _completar(cliente, sistema, slug, v):
    identificador = v.get("_detalle")
    if not identificador:
        return False
    if sistema == "smartrecruiters":
        url = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings/{identificador}"
    else:
        url = f"https://apply.workable.com/api/v2/accounts/{slug}/jobs/{identificador}"
    detalle = cliente.json(url, pausar=False)
    if not isinstance(detalle, dict):
        return False
    if sistema == "smartrecruiters":
        secciones = (detalle.get("jobAd") or {}).get("sections") or {}
        texto = "\n".join(_texto(s.get("text")) for s in secciones.values() if isinstance(s, dict))
    else:
        texto = "\n".join(_texto(detalle.get(k)) for k in ("description", "requirements", "benefits"))
    if texto.strip():
        v["descripcion"] = texto[:30000]
    return len(v["descripcion"]) >= 200


def buscar(cliente, filas, max_tableros=None, limite_segundos=None, max_detalles=450, prioritarias=(),
           tope_xml=TOPE_SEGUNDOS_XML):
    """Lee todos los tableros conocidos. Devuelve (vacantes crudas, tableros leídos {(sistema, slug)}, estadísticas).
    Los tableros XML (Teamtailor, Personio, JazzHR) van primero (orden estable: conservan el turno que traen, y
    `max_tableros` se cuenta ya con ese orden) y, juntos, no pasan de `tope_xml` segundos ni de `PARTE_XML` del límite."""
    crudas, fallidos, leidos = [], 0, set()
    inicio = time.monotonic()
    detalles = completadas = 0
    segundos_xml, xml_omitidos = 0.0, 0
    filas = sorted(filas, key=lambda f: f["sistema"] not in XML)   # estable: el resto conserva su orden
    if tope_xml is not None and limite_segundos is not None:
        tope_xml = min(tope_xml, limite_segundos * PARTE_XML)
    prioritarias = set(prioritarias)
    pendientes_por_empresa = {}
    for fila in filas:
        pendientes_por_empresa[fila["empresa"]] = pendientes_por_empresa.get(fila["empresa"], 0) + 1
    for fila in filas[:max_tableros] if max_tableros else filas:
        if limite_segundos is not None and time.monotonic() - inicio >= limite_segundos:
            break
        es_xml = fila["sistema"] in XML
        if es_xml and tope_xml is not None and segundos_xml >= tope_xml:
            xml_omitidos += 1   # sin leer: la empresa no entra en `leidos`, así que nada se da por cerrado
            continue
        t0 = time.monotonic()
        try:
            plazos = [x for x in (inicio + limite_segundos if limite_segundos else None,
                                  t0 + tope_xml - segundos_xml if es_xml and tope_xml is not None else None) if x]
            datos = _tablero_completo(cliente, fila["sistema"], fila["slug"], min(plazos) if plazos else None)
            if not respuesta_valida(fila["sistema"], datos):
                fallidos += 1
                continue
            nuevas = vacantes_de(fila["sistema"], datos, fila["empresa"], fila["slug"])
            crudas.extend(nuevas)
            if fila["sistema"] in SIN_CIERRES:
                continue   # la empresa queda pendiente: nunca entra en `leidos`
            pendientes_por_empresa[fila["empresa"]] -= 1
            if pendientes_por_empresa[fila["empresa"]] == 0:
                leidos.add(fila["empresa"])
        except (AttributeError, TypeError):
            fallidos += 1
        finally:
            if es_xml:
                segundos_xml += time.monotonic() - t0
    candidatas = [v for v in crudas if v.get("_detalle")]
    candidatas.sort(key=lambda v: (not bool(prioritarias & {f["familia"] for f in familias.clasificar(v["titulo"])}),
                                    v.get("remoto") is not True))
    for v in candidatas:
        if detalles >= max_detalles or (limite_segundos is not None and time.monotonic() - inicio >= limite_segundos):
            break
        # Detalles solo para cargos del mapa; la lista general se conserva para descubrir otros títulos.
        if not familias.clasificar(v["titulo"]):
            continue
        sistema = "smartrecruiters" if "smartrecruiters.com" in v["enlace"] else "workable"
        slug = next((f["slug"] for f in filas if f["empresa"] == v["empresa"] and f["sistema"] == sistema), "")
        detalles += 1
        completadas += bool(_completar(cliente, sistema, slug, v))
    return crudas, leidos, {"tableros": len(filas), "fallidos": fallidos, "avisos": len(crudas),
                            "detalles_consultados": detalles, "descripciones_completadas": completadas,
                            "segundos_xml": round(segundos_xml), "xml_omitidos": xml_omitidos}

"""Portales de empleo de las empresas (Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Recruitee y, desde la
P-17.9, Teamtailor y JazzHR): API y feeds públicos, gratis, y todo lo que publican está abierto y es el aviso original.
Los dos últimos responden XML (RSS de Teamtailor, feed de JazzHR) y se leen a un dict `{"jobs": [...]}` con los campos
ya extraídos; el resto del módulo los trata como a los demás. Personio no se lee: el robots.txt de jobs.personio.com
lo prohíbe y leer lo mismo por otro dominio sería saltarse esa regla.

P-21.18 suma tres sistemas muy usados en LATAM: Breezy (JSON público `/json`), HiringRoom y Gupy. Los dos últimos no
tienen API pública: se lee la página pública del portal de cada empresa (sus subdominios no publican robots.txt que lo
prohíba; en Gupy el robots.txt de cada portal solo cierra `/candidates` y `/companies`, que nunca se piden). HiringRoom
tiene dos portales: el clásico (`/jobs`, tarjetas HTML y páginas siguientes con el mismo POST que usa su web) y el nuevo
(`/portal`, con la lista completa en JSON-LD). Gupy deja la lista entera en el `__NEXT_DATA__` de la portada.

La lista de empresas (`datos/empresas_ats.csv`) crece sola: cada noche se prueban, en cada sistema, los nombres de las
empresas que trajeron las demás fuentes (LinkedIn, Indeed, tableros remotos). Las que tienen
portal quedan en la lista y se leen todas las noches.
"""
import csv
from dataclasses import dataclass
import html as _html
import json
import logging
import re
import time
# Se rechazan DOCTYPE y entidades antes de leer (`_xml`): sin ellos no hay expansión de entidades.
import xml.etree.ElementTree as ET  # nosec B405
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from requests import RequestException
from urllib3.exceptions import HTTPError

from buscador import familias, normalizar
from buscador.fuentes import jobposting

NOMBRE = "Portales de empresas"
RUTA = Path(__file__).resolve().parent.parent.parent / "datos" / "empresas_ats.csv"   # lista inicial (en main)
CAMPOS = ["empresa", "sistema", "slug", "origen", "agregada"]
SISTEMAS = ["greenhouse", "lever", "ashby", "workable", "smartrecruiters", "recruitee", "teamtailor", "jazzhr",
            "breezy", "hiringroom", "gupy"]
# P-21.18: sistemas que se leen de la página pública (HTML) del portal. Como los XML, van antes que el resto y comparten
# un tope de tiempo propio, para no alargar «Portales de empresas».
HTML = ("hiringroom", "gupy")
TOPE_SEGUNDOS_HTML = 300
PARTE_HTML = 0.15
HR_MAX_PAGINAS = 15        # HiringRoom clásico da 20 por página: más de 300 avisos se leen en parte (sin dar cierres)
_HR_AJAX = {"X-Requested-With": "XMLHttpRequest"}
# P-17.9: sistemas que responden XML. Comparten un tope de tiempo propio en `buscar` y se leen primero (son tableros
# pequeños de empresas hispanas): así no los deja fuera el límite de la fuente ni le quitan más que ese tope.
XML = ("teamtailor", "jazzhr")
TOPE_SEGUNDOS_XML = 240
PARTE_XML = 0.15           # y nunca más de esta parte del límite de la fuente (captura horaria: 18 de 120 s)
TT_POR_PAGINA = 500        # Teamtailor da 100 por defecto; con per_page acepta más y pagina con offset
TT_PAGINA_MINIMA = 100     # una página con 100 o más puede venir recortada: se pide la siguiente para confirmarlo
TT_MAX_PAGINAS = 10
# El identificador va como etiqueta DNS en estos sistemas (Teamtailor admite además una región: «alegra.na»).
_ETIQUETA = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_EN_HOST = {"recruitee": re.compile(_ETIQUETA, re.I),
            "teamtailor": re.compile(rf"{_ETIQUETA}(?:\.(?:na|eu))?", re.I),
            "breezy": re.compile(_ETIQUETA, re.I), "hiringroom": re.compile(_ETIQUETA, re.I),
            "gupy": re.compile(_ETIQUETA, re.I)}


def url_api(sistema, slug):
    return {
        "greenhouse": f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true",
        "lever": f"https://api.lever.co/v0/postings/{slug}?mode=json",
        "ashby": f"https://api.ashbyhq.com/posting-api/job-board/{slug}",
        "workable": f"https://apply.workable.com/api/v1/widget/accounts/{slug}",
        "smartrecruiters": f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100",
        "recruitee": f"https://{slug}.recruitee.com/api/offers/",
        "teamtailor": f"https://{slug}.teamtailor.com/jobs.rss?per_page={TT_POR_PAGINA}",
        "jazzhr": f"https://app.jazz.co/feeds/export/jobs/{slug}",
        "breezy": f"https://{slug}.breezy.hr/json",
        "hiringroom": f"https://{slug}.hiringroom.com/jobs",
        "gupy": f"https://{slug}.gupy.io/",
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


_NEXT_DATA = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
_MODO_TEXTO = (("remot", True, " (Remoto)"), ("híbrid", None, " (Híbrido)"), ("hibrid", None, " (Híbrido)"),
               ("presencial", None, " (Presencial)"))
# Gupy escribe el país en portugués: se pasa al nombre que reconoce `paises` (los demás se quedan como vienen).
_PAIS_PT = {"colômbia": "Colombia", "uruguai": "Uruguay", "paraguai": "Paraguay", "peru": "Perú", "equador": "Ecuador",
            "bolívia": "Bolivia", "nicarágua": "Nicaragua", "espanha": "España", "méxico": "México", "mexico": "México",
            "brasil": "Brasil", "panamá": "Panamá", "estados unidos": "Estados Unidos", "república dominicana":
            "República Dominicana", "porto rico": "Puerto Rico", "guatemala": "Guatemala", "venezuela": "Venezuela"}
_MODO_GUPY = {"remote": (True, " (Remoto)"), "hybrid": (None, " (Híbrido)"), "on-site": (None, " (Presencial)")}


def _modo_de(textos):
    """(remoto, sufijo) según las etiquetas del aviso; sin etiqueta conocida no se afirma nada."""
    unidas = " ".join(textos).lower()
    return next(((r, s) for clave, r, s in _MODO_TEXTO if clave in unidas), (None, ""))


def _hr_tarjetas(pagina):
    """Avisos de las tarjetas del portal clásico de HiringRoom (portada o `htmlContent` de una página siguiente)."""
    trabajos = []
    for bloque in re.split(r'(?=<a href="/jobs/get_vacancy/)', pagina or "")[1:]:
        m = re.match(r'<a href="/jobs/get_vacancy/([0-9a-f]{12,32})"', bloque)
        titulo = re.search(r'name__vacancy">(.*?)</h4>', bloque, re.S)
        if not m or not titulo:
            continue
        lugar = re.search(r'hr-Location-pin[^>]*></i>(.*?)</span>', bloque, re.S)
        etiquetas = [_texto(x) for x in re.findall(r'tag-vacancy[^>]*>(.*?)</span>', bloque, re.S)]
        cuando = re.search(r'vacancy-time[^>]*>(.*?)</p>', bloque, re.S)
        remoto, sufijo = _modo_de(etiquetas)
        ubicacion = _texto(lugar.group(1)) if lugar else ""
        trabajos.append({"id": m.group(1), "titulo": _texto(titulo.group(1)), "ruta": f"/jobs/get_vacancy/{m.group(1)}",
                         "ubicacion": (ubicacion + sufijo) if ubicacion else sufijo.strip(" ()"),
                         "relativa": _texto(cuando.group(1)) if cuando else "", "remoto": remoto,
                         "descripcion": ""})
    return trabajos


def _hr_portal_nuevo(pagina):
    """Lista del portal nuevo de HiringRoom (JSON-LD `ItemList` de `JobPosting`), o None si la página no lo trae."""
    lista = next((b for b in jobposting.bloques(pagina) if b.get("@type") == "ItemList"), None)
    if lista is None:
        return None
    trabajos = []
    for item in lista.get("itemListElement") or []:
        j = (item or {}).get("item") if isinstance(item, dict) else None
        if not isinstance(j, dict) or j.get("@type") != "JobPosting":
            continue
        m = re.search(r"/jobs/get_vacancy/([0-9a-f]{12,32})", str(j.get("url") or ""))
        if not m:
            continue
        lugar = j.get("jobLocation")
        lugar = lugar[0] if isinstance(lugar, list) and lugar else lugar
        direccion = (lugar or {}).get("address") if isinstance(lugar, dict) else ""
        if isinstance(direccion, dict):
            direccion = ", ".join(str(direccion.get(k) or "") for k in ("addressLocality", "addressRegion",
                                                                        "addressCountry") if direccion.get(k))
        remoto = str(j.get("jobLocationType") or "").upper() == "TELECOMMUTE"
        ubicacion = str(direccion or "").strip()
        trabajos.append({"id": m.group(1), "titulo": _html.unescape(str(j.get("title") or "")).strip(),
                         "ruta": f"/jobs/get_vacancy/{m.group(1)}",
                         "ubicacion": f"{ubicacion} (Remoto)".strip() if remoto else ubicacion,
                         "publicada_en": str(j.get("datePosted") or "")[:10],
                         "hasta": str(j.get("validThrough") or "")[:10],
                         "descripcion": j.get("description") or "", "remoto": True if remoto else None})
    total = lista.get("numberOfItems")
    # Sin `numberOfItems` no se sabe si la lista está completa: se lee, pero no da nada por cerrado.
    return {"jobs": trabajos, "total": total if isinstance(total, int) else None, "nuevo": True}


def _next_props(pagina):
    """`pageProps` del `__NEXT_DATA__` de una página de Gupy, o None."""
    m = _NEXT_DATA.search(pagina or "")
    try:
        props = json.loads(m.group(1))["props"]["pageProps"] if m else None
    except (ValueError, KeyError, TypeError):
        return None
    return props if isinstance(props, dict) else None


def _gupy_lista(pagina):
    props = _next_props(pagina)
    if props is None or not isinstance(props.get("jobs"), list):
        return None
    trabajos = []
    for j in props["jobs"]:
        if not isinstance(j, dict) or not j.get("id") or not j.get("title"):
            continue
        if j.get("type") == "vacancy_type_talent_pool":
            continue   # «Banco de talentos»: no es una vacante
        lugar = j.get("workplace") if isinstance(j.get("workplace"), dict) else {}
        dire = lugar.get("address") if isinstance(lugar.get("address"), dict) else {}
        pais = str(dire.get("country") or "").strip()
        pais = _PAIS_PT.get(pais.lower(), pais)
        ubicacion = ", ".join(x for x in (str(dire.get("city") or "").strip(), str(dire.get("state") or "").strip(),
                                          pais) if x)
        remoto, sufijo = _MODO_GUPY.get(str(lugar.get("workplaceType") or ""), (None, ""))
        trabajos.append({"id": str(j["id"]), "titulo": " ".join(str(j["title"]).split()),
                         "ubicacion": (ubicacion + sufijo) if ubicacion else sufijo.strip(" ()"),
                         "descripcion": "", "remoto": remoto})
    return {"jobs": trabajos, "total": len(trabajos)}


def leer_html(sistema, pagina):
    """{"jobs": [...], "total": n} de la página pública de un portal HTML (P-21.18), o None si no es uno de ellos."""
    if sistema == "gupy":
        return _gupy_lista(pagina)
    if sistema != "hiringroom":
        return None
    nuevo = _hr_portal_nuevo(pagina)
    if nuevo is not None:
        return nuevo
    total = re.search(r'let totalVacancies = "(\d+)"', pagina or "")
    if not total:
        return None
    return {"jobs": _hr_tarjetas(pagina), "total": int(total.group(1))}


def _datos(sistema, r):
    """Lo que trae una respuesta HTTP 200: JSON o, en los sistemas XML y HTML, la lista ya leída. None si no se entiende."""
    if sistema in XML:
        contenido = getattr(r, "content", None)
        return leer_xml(sistema, contenido if isinstance(contenido, bytes) else r.text)
    if sistema in HTML:
        return leer_html(sistema, r.text)
    try:
        return r.json()
    except ValueError:
        return None


def _pedir(cliente, sistema, url):
    if sistema not in XML and sistema not in HTML:
        return cliente.json(url, pausar=False)
    r = _get(cliente, sistema, url)
    if r is None or r.status_code != 200:
        return None
    return _datos(sistema, r)


def _get(cliente, sistema, url, **k):
    """GET de un sistema. En Gupy sin seguir redirecciones: llevan a `/candidates`, que su robots.txt prohíbe."""
    if sistema == "gupy":
        k["redirigir"] = False
    return cliente.get(url, pausar=sistema in HTML, **k)


def tiene_forma(sistema, datos):
    """true si la respuesta es un tablero de ese sistema con al menos una vacante (algunos responden 200 vacío)."""
    if sistema in ("lever", "breezy"):
        return isinstance(datos, list) and len(datos) > 0
    if sistema == "smartrecruiters":
        return isinstance(datos, dict) and datos.get("totalFound", 0) > 0
    if sistema == "recruitee":
        return isinstance(datos, dict) and len(datos.get("offers") or []) > 0
    return isinstance(datos, dict) and len(datos.get("jobs") or []) > 0


def respuesta_valida(sistema, datos):
    if sistema in ("lever", "breezy"):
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
            salida.append(dict(base, titulo=j.get("titulo", ""), ubicacion=j.get("ubicacion", ""),
                               enlace=j.get("enlace", ""),
                               fecha=_dia(j.get("publicada_en")), publicada_en=j.get("publicada_en", ""),
                               fecha_origen="id del aviso" if sistema == "jazzhr" and j.get("publicada_en") else "",
                               descripcion=_texto(j.get("descripcion"))[:30000], remoto=j.get("remoto")))
    elif sistema == "breezy":
        for j in datos:
            if not isinstance(j, dict):
                continue
            loc = j.get("location") if isinstance(j.get("location"), dict) else {}
            remoto = loc.get("is_remote") is True
            lugar = str(loc.get("name") or "")
            salida.append(dict(base, titulo=j.get("name", ""),
                               ubicacion=f"{lugar} (Remoto)".strip() if remoto else lugar,
                               enlace=j.get("url", ""), fecha=_dia(j.get("published_date")),
                               publicada_en=j.get("published_date", ""), descripcion="",
                               _detalle=j.get("url", ""), _sistema="breezy", remoto=True if remoto else None))
    elif sistema == "hiringroom":
        hoy = date.today().isoformat()
        for j in datos.get("jobs") or []:
            if j.get("hasta") and j["hasta"] < hoy:
                continue   # el propio portal la da por vencida
            fecha = j.get("publicada_en") or _fecha_relativa(j.get("relativa"), hoy)
            descripcion = _texto(j.get("descripcion"))[:30000]
            salida.append(dict(base, titulo=j.get("titulo", ""), ubicacion=j.get("ubicacion", ""),
                               enlace=f"https://{slug}.hiringroom.com{j['ruta']}", fecha=fecha,
                               publicada_en=j.get("publicada_en", ""),
                               fecha_origen="" if j.get("publicada_en") or not fecha else "relativa del portal",
                               descripcion=descripcion, remoto=j.get("remoto"),
                               _detalle="" if descripcion else j["ruta"], _sistema="hiringroom"))
    elif sistema == "gupy":
        for j in datos.get("jobs") or []:
            salida.append(dict(base, titulo=j.get("titulo", ""), ubicacion=j.get("ubicacion", ""),
                               enlace=f"https://{slug}.gupy.io/jobs/{j['id']}", fecha="", publicada_en="",
                               descripcion="", remoto=j.get("remoto"), _detalle=j["id"], _sistema="gupy"))
    return [v for v in salida if v["titulo"] and v["enlace"]]


def _fecha_relativa(texto, hoy):
    """«Hace 6 días» → fecha ISO; HiringRoom no publica la fecha exacta en el portal clásico. Sin texto → ""."""
    if not texto:
        return ""
    from buscador.fuentes.computrabajo import fecha_relativa
    return fecha_relativa(texto, hoy)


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
            # Recruitee y Teamtailor usan el identificador como etiqueta DNS; los demás lo llevan en la ruta.
            # No truncar: se consultaría el tablero de una empresa distinta.
            if sistema in _EN_HOST and not _EN_HOST[sistema].fullmatch(slug):
                continue
            try:
                r = _get(cliente, sistema, url_api(sistema, slug), reintentar_429=False)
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
    if sistema == "hiringroom" and isinstance(datos, dict):
        return _hiringroom_completo(cliente, slug, datos, plazo)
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


def _hiringroom_completo(cliente, slug, datos, plazo):
    """Páginas siguientes del portal clásico (POST de su web, 20 por página). Una lectura parcial (tope de páginas,
    plazo, error o página vacía antes del total) devuelve None: no es evidencia de cierre."""
    trabajos, total = list(datos["jobs"]), datos.get("total")
    if datos.get("nuevo"):
        return datos if total is not None and len(trabajos) >= total else None
    total = total or 0
    vistos = {j["id"] for j in trabajos}
    pagina = 1
    while len(trabajos) < total:
        pagina += 1
        if pagina > HR_MAX_PAGINAS or (plazo and time.monotonic() >= plazo):
            return None
        r = cliente.post_form(f"https://{slug}.hiringroom.com/jobs/getVacanciesForPortal/{pagina}",
                              {"selectedPage": pagina, "typePortal": "external"}, headers=_HR_AJAX)
        try:
            respuesta = r.json() if r is not None and r.status_code == 200 else None
        except ValueError:
            respuesta = None
        contenido = ((respuesta or {}).get("data") or {}) if isinstance(respuesta, dict) else {}
        nuevos = [j for j in _hr_tarjetas(contenido.get("htmlContent") or "") if j["id"] not in vistos]
        if not nuevos:
            return None
        trabajos.extend(nuevos)
        vistos |= {j["id"] for j in nuevos}
    return {"jobs": trabajos, "total": total}


def _descripcion_hiringroom(pagina):
    m = re.search(r'job-description-content[^>]*>(.*?)(?:<div class="main__right|</main>)', pagina or "", re.S)
    return _texto(m.group(1)) if m else ""


def _completar_html(cliente, sistema, v):
    """P-21.18: la ficha pública (Breezy, Gupy: su JobPosting; HiringRoom clásico: el bloque de la descripción)."""
    r = _get(cliente, sistema, v["enlace"])
    if r is None or r.status_code != 200:
        return False
    if sistema == "hiringroom":
        texto = _descripcion_hiringroom(r.text)
    elif sistema == "gupy":
        # El `__NEXT_DATA__` de la ficha trae siempre el aviso (el JSON-LD solo si la empresa lo publica en Google).
        job = (_next_props(r.text) or {}).get("job")
        if not isinstance(job, dict):
            return False
        texto = "\n".join(_texto(job.get(k)) for k in ("description", "responsibilities", "prerequisites",
                                                         "relevantExperiences") if job.get(k))
        publicada = jobposting.fecha(job.get("publishedAt"))
        if publicada and not v.get("fecha"):
            v["fecha"], v["publicada_en"] = publicada, job.get("publishedAt")
    else:
        posting = next((b for b in jobposting.bloques(r.text) if b.get("@type") == "JobPosting"), None)
        if posting is None:
            return False
        texto = _texto(posting.get("description"))
        publicada = jobposting.fecha(posting.get("datePosted"))
        if publicada and not v.get("fecha"):
            v["fecha"] = v["publicada_en"] = publicada
    if texto.strip():
        v["descripcion"] = texto[:30000]
    return len(v["descripcion"]) >= 200


def _completar(cliente, sistema, slug, v):
    identificador = v.get("_detalle")
    if not identificador:
        return False
    if sistema in ("breezy", *HTML):
        return _completar_html(cliente, sistema, v)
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


@dataclass
class _Grupo:
    """Tope de tiempo compartido por los tableros de unos sistemas (XML o HTML) en `buscar`."""
    sistemas: tuple
    tope: float | None
    parte: float
    segundos: float = 0.0
    omitidos: int = 0


def buscar(cliente, filas, max_tableros=None, limite_segundos=None, max_detalles=450, prioritarias=(),
           tope_xml=TOPE_SEGUNDOS_XML, tope_html=TOPE_SEGUNDOS_HTML):
    """Lee todos los tableros conocidos. Devuelve (vacantes crudas, tableros leídos {(sistema, slug)}, estadísticas).
    Los tableros XML (Teamtailor, JazzHR) van primero y después los HTML (HiringRoom, Gupy), con orden estable
    (conservan el turno que traen, y `max_tableros` se cuenta ya con ese orden). Cada grupo tiene su tope: juntos, los
    XML no pasan de `tope_xml` segundos ni de `PARTE_XML` del límite, y los HTML de `tope_html` ni de `PARTE_HTML`.
    `por_sistema` (P-21.18) deja la salud de cada sistema: tableros, leídos, fallidos, omitidos y avisos."""
    crudas, fallidos, leidos = [], 0, set()
    inicio = time.monotonic()
    detalles = completadas = 0
    grupos = {"xml": _Grupo(XML, tope_xml, PARTE_XML), "html": _Grupo(HTML, tope_html, PARTE_HTML)}
    for g in grupos.values():
        if g.tope is not None and limite_segundos is not None:
            g.tope = min(g.tope, limite_segundos * g.parte)
    filas = sorted(filas, key=lambda f: 0 if f["sistema"] in XML else 1 if f["sistema"] in HTML else 2)
    por_sistema = {}
    for fila in filas:
        por_sistema.setdefault(fila["sistema"], {"tableros": 0, "leidos": 0, "fallidos": 0, "omitidos": 0,
                                                 "avisos": 0})["tableros"] += 1
    prioritarias = set(prioritarias)
    pendientes_por_empresa = {}
    for fila in filas:
        pendientes_por_empresa[fila["empresa"]] = pendientes_por_empresa.get(fila["empresa"], 0) + 1
    for fila in filas[:max_tableros] if max_tableros else filas:
        if limite_segundos is not None and time.monotonic() - inicio >= limite_segundos:
            break
        salud = por_sistema[fila["sistema"]]
        grupo = next((g for g in grupos.values() if fila["sistema"] in g.sistemas), None)
        if grupo is not None and grupo.tope is not None and grupo.segundos >= grupo.tope:
            grupo.omitidos += 1   # sin leer: la empresa no entra en `leidos`, así que nada se da por cerrado
            salud["omitidos"] += 1
            continue
        t0 = time.monotonic()
        try:
            plazos = [x for x in (inicio + limite_segundos if limite_segundos else None,
                                  t0 + grupo.tope - grupo.segundos if grupo is not None and grupo.tope is not None else None)
                      if x]
            datos = _tablero_completo(cliente, fila["sistema"], fila["slug"], min(plazos) if plazos else None)
            if not respuesta_valida(fila["sistema"], datos):
                fallidos += 1
                salud["fallidos"] += 1
                continue
            nuevas = vacantes_de(fila["sistema"], datos, fila["empresa"], fila["slug"])
            crudas.extend(nuevas)
            salud["leidos"] += 1
            salud["avisos"] += len(nuevas)
            pendientes_por_empresa[fila["empresa"]] -= 1
            if pendientes_por_empresa[fila["empresa"]] == 0:
                leidos.add(fila["empresa"])
        except (AttributeError, TypeError, KeyError):
            fallidos += 1
            salud["fallidos"] += 1
        finally:
            if grupo is not None:
                grupo.segundos += time.monotonic() - t0
    candidatas = [v for v in crudas if v.get("_detalle")]
    candidatas.sort(key=lambda v: (not bool(prioritarias & {f["familia"] for f in familias.clasificar(v["titulo"])}),
                                    v.get("remoto") is not True))
    for v in candidatas:
        if detalles >= max_detalles or (limite_segundos is not None and time.monotonic() - inicio >= limite_segundos):
            break
        # Detalles solo para cargos del mapa; la lista general se conserva para descubrir otros títulos.
        if not familias.clasificar(v["titulo"]):
            continue
        sistema = v.get("_sistema") or ("smartrecruiters" if "smartrecruiters.com" in v["enlace"] else "workable")
        slug = next((f["slug"] for f in filas if f["empresa"] == v["empresa"] and f["sistema"] == sistema), "")
        detalles += 1
        completadas += bool(_completar(cliente, sistema, slug, v))
    return crudas, leidos, {"tableros": len(filas), "fallidos": fallidos, "avisos": len(crudas),
                            "detalles_consultados": detalles, "descripciones_completadas": completadas,
                            "segundos_xml": round(grupos["xml"].segundos), "xml_omitidos": grupos["xml"].omitidos,
                            "segundos_html": round(grupos["html"].segundos), "html_omitidos": grupos["html"].omitidos,
                            "por_sistema": por_sistema}

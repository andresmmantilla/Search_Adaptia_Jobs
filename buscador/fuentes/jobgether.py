"""Jobgether (jobgether.com): agregador de la lista blanca (P-21.9, decisión de Oscar del 30 nov). Solo DESCUBRE: su
enlace nunca se entrega. Se entrega el aviso original del empleador o de su sistema de postulación (Pandapé, Sólides,
Comeet…), que pasa después por la comprobación normal de enlaces.

Rutas que su robots.txt permite (30 nov): la API pública sin clave `/astroapi/ai/jobs.json?…` (no `/api/v1/jobs?…`, que
cae en `Disallow: /*?*`) y la ficha `/offer/<id>-<título>` (sin parámetros). De la ficha solo se toma el enlace de
postular (`data-offer` → `applyUrl`). Todo lo demás (título, empresa, PAÍS, fecha, descripción) sale de la ficha
ORIGINAL (`JobPosting`), nunca de Jobgether, que pone «Anywhere» o «Latin America» a avisos de un solo país. Si el
original no trae `JobPosting`, lo que no dice queda vacío (no se inventa el país).

Protecciones medidas por E-AGR (carriles/AGREGADORES.md): Jobgether repite el mismo aviso hasta ~10 veces (mismo título
y empresa) → se deja uno; tope de avisos por empresa por corrida; avisos de más de `dias` se descartan (por la fecha de
Jobgether y por la del original).
"""
import html
import json
import re
import time
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlparse

from buscador import contrato, enlaces, familias, normalizar
from buscador.fuentes import jobposting

NOMBRE = "Jobgether"
API = "https://jobgether.com/astroapi/ai/jobs.json"
_OFERTA = re.compile(r"^https://jobgether\.com/offer/([0-9a-f]{24})(?:-[^/?#]*)?$")
_DATOS_OFERTA = re.compile(r'data-offer="([^"]*)"')
_LOGIN = re.compile(r"/(?:account/)?(?:log-?in|sign[-_]?in|ingresar|iniciar[-_]sesion|acceso)(?:/|$)", re.I)
DIAS_CACHE = 45  # una oferta ya abierta no se vuelve a abrir en este tiempo (el original ya está en la bodega o no sirve)


def oferta_id(url):
    m = _OFERTA.match(str(url or "").split("?")[0].rstrip("/"))
    return m.group(1) if m else ""


def listar(cliente, consultas, paginas, por_pagina=25):
    """Avisos de la API, sin repetidos por id, en el orden en que llegan (cada consulta, de la más nueva a la más
    vieja). Devuelve (avisos, consultas respondidas, consultas fallidas)."""
    vistos, salida, respondidas, fallidas = set(), [], 0, 0
    for q in consultas:
        for pagina in range(1, max(1, paginas) + 1):
            datos = cliente.json(API, params={"keyword": q, "sort": "date", "limit": por_pagina, "page": pagina})
            if not isinstance(datos, dict):
                fallidas += 1
                break
            respondidas += 1
            avisos = [j for j in datos.get("jobs") or [] if isinstance(j, dict)]
            for j in avisos:
                if j.get("id") and j["id"] not in vistos and oferta_id(j.get("url")):
                    vistos.add(j["id"])
                    salida.append(j)
            if len(avisos) < por_pagina:
                break
    return salida, respondidas, fallidas


def clave(titulo, empresa):
    """Título + empresa normalizados: las ~10 variantes del mismo aviso quedan en una."""
    return f"{normalizar.titulo_base(titulo)}|{normalizar.empresa(empresa)}"


def elegir(avisos, hoy, dias, tope_empresa, prioritarias=()):
    """[(aviso, familia)] que vale la pena abrir: con fecha ≤ `dias`, título de un cargo del mapa, una sola variante por
    título y empresa, y como mucho `tope_empresa` por empresa. Primero los de cargos prioritarios. Devuelve también los
    descartes por motivo."""
    desde = (date.fromisoformat(hoy) - timedelta(days=dias)).isoformat()
    descartes = {"viejas": 0, "sin_cargo": 0, "repetidas": 0, "tope_empresa": 0}
    salida, claves, por_empresa = [], set(), {}
    for j in avisos:
        fecha = jobposting.fecha(j.get("postedAt"))
        if not fecha or fecha < desde:
            descartes["viejas"] += 1
            continue
        coincidencias = familias.clasificar(j.get("title", ""))
        if not coincidencias:
            descartes["sin_cargo"] += 1
            continue
        k = clave(j.get("title", ""), j.get("company", ""))
        if k in claves:
            descartes["repetidas"] += 1
            continue
        empresa = normalizar.empresa(j.get("company", ""))
        if por_empresa.get(empresa, 0) >= tope_empresa:
            descartes["tope_empresa"] += 1
            continue
        claves.add(k)
        por_empresa[empresa] = por_empresa.get(empresa, 0) + 1
        salida.append((j, coincidencias[0]["familia"]))
    prioritarias = set(prioritarias)
    salida.sort(key=lambda x: x[1] not in prioritarias)  # estable: dentro, el orden de la API (más nuevas primero)
    return salida, descartes


def original_de(pagina):
    """El enlace de postular de la ficha de Jobgether, sin parámetros de seguimiento, o "" si no hay uno que se pueda
    entregar (postulación dentro de Jobgether, agregador o dominio desconocido)."""
    m = _DATOS_OFERTA.search(pagina or "")
    if not m:
        return ""
    try:
        datos = json.loads(html.unescape(m.group(1)))
    except ValueError:
        return ""
    url = str(datos.get("applyUrl") or "").strip() if isinstance(datos, dict) else ""
    if not url or datos.get("isEasyApply") or not url.startswith("http"):
        return ""
    url = contrato.url_limpia(url)
    return url if enlaces.tipo(url) in ("original", "portal") else ""


_PREFIJO = re.compile(r"^\s*This an? [^.\n]*? job, the offer is available from:[^\n]*", re.I)
_SUFIJO = re.compile(r"This offer from .{0,200}? has been enriched by[\s\S]*$", re.I)


def descripcion_copiada(pagina):
    """El texto del empleador que la ficha de Jobgether copia (para cuando el original no trae `JobPosting`), sin la
    frase de Jobgether sobre desde dónde se postula (no es del aviso) ni su firma final. "" si no la trae."""
    posting = next((b for b in jobposting.bloques(pagina) if b.get("@type") == "JobPosting"), None)
    texto = jobposting.texto((posting or {}).get("description"))
    texto = _SUFIJO.sub("", _PREFIJO.sub("", texto)).strip()
    return re.sub(r"(?<![A-Za-z])None$", "", texto).strip()[:30000]


def buscar(cliente, consultas, hoy=None, paginas=1, max_fichas=60, dias=30, tope_empresa=3, cache=None,
           conocidos=frozenset(), prioritarias=(), reloj=time.monotonic, limite_segundos=None):
    """Lee la API, elige los avisos que vale la pena abrir, toma de cada ficha el enlace original y lee el original.
    `cache`: {id de oferta: [original o "", fecha]} para no abrir la misma oferta dos noches (se poda sola).
    `conocidos`: enlaces limpios que la bodega ya tiene (no se vuelven a leer). Devuelve (vacantes crudas, estadísticas:
    solo conteos, con los descartes por motivo)."""
    hoy = hoy or datetime.now(timezone.utc).date().isoformat()
    inicio = reloj()
    cache = cache if cache is not None else {}
    limite_cache = (date.fromisoformat(hoy) - timedelta(days=DIAS_CACHE)).isoformat()
    for k in [k for k, v in cache.items() if not isinstance(v, list) or len(v) != 2 or not isinstance(v[1], str)
                                          or v[1] < limite_cache]:
        del cache[k]
    descartes = {"ya_en_bodega": 0, "ya_abiertas": 0, "sin_original": 0, "original_caido": 0, "pide_registro": 0,
                 "original_cerrado": 0, "original_viejo": 0, "bloqueos": 0}
    stats = {"consultas": 0, "consultas_fallidas": 0, "descubiertos": 0, "elegidos": 0, "fichas_leidas": 0,
             "originales": 0, "originales_leidos": 0, "sin_jobposting": 0, "nuevos": 0, "entregables": 0, "remotas": 0}

    def sin_tiempo():
        return limite_segundos is not None and reloj() - inicio >= limite_segundos

    if not max_fichas or not consultas or sin_tiempo():
        return [], dict(stats, descartadas=descartes, avisos=0, segundos=0)
    avisos, stats["consultas"], stats["consultas_fallidas"] = listar(cliente, consultas, paginas)
    stats["descubiertos"] = len(avisos)
    elegidos, descartes_eleccion = elegir(avisos, hoy, dias, tope_empresa, prioritarias)
    descartes.update(descartes_eleccion)
    stats["elegidos"] = len(elegidos)
    desde = (date.fromisoformat(hoy) - timedelta(days=dias)).isoformat()
    crudas, seguidas, abiertas = [], 0, 0
    for j, _ in elegidos:
        if abiertas >= max_fichas or seguidas >= 4 or sin_tiempo():  # 4 bloqueos seguidos: se respeta y se para
            break
        ident = str(j["id"])
        if ident in cache:
            descartes["ya_abiertas"] += 1
            continue
        abiertas += 1
        p = cliente.get(j["url"].split("?")[0].split("#")[0])  # robots.txt: `/offer/` sin parámetros
        if p is None or p.status_code != 200:
            bloqueo = p is not None and p.status_code in (403, 429)
            seguidas += 1 if bloqueo else 0
            descartes["bloqueos"] += bloqueo
            continue
        seguidas = 0
        stats["fichas_leidas"] += 1
        original = original_de(p.text)
        ficha_jobgether = p.text
        cache[ident] = [original, hoy]
        if not original:
            descartes["sin_original"] += 1
            continue
        stats["originales"] += 1
        if original in conocidos:
            descartes["ya_en_bodega"] += 1
            continue
        stats["nuevos"] += 1
        o = cliente.get(original)
        if o is None or o.status_code != 200:
            descartes["original_caido"] += 1
            if o is None or o.status_code in (403, 429) or o.status_code >= 500:
                del cache[ident]  # un bloqueo o una caída pasajera no es cierre: se reintenta otra noche
            continue
        final = getattr(o, "url", original) or original
        if _LOGIN.search(urlparse(final).path) or not enlaces.sirve(final):
            descartes["pide_registro"] += 1
            continue
        stats["originales_leidos"] += 1
        try:
            datos = jobposting.ficha(o.text, hoy, "")
        except (AttributeError, TypeError, ValueError):
            datos = None
        if datos is None:
            # Sin `JobPosting` en el original: título, empresa y el texto del empleador que copia Jobgether (para el
            # idioma y los requisitos); país, modalidad y fecha quedan vacíos (no se toman de Jobgether).
            stats["sin_jobposting"] += 1
            datos = {"titulo": j.get("title", ""), "empresa": j.get("company", ""), "ubicacion": "", "remoto": None,
                     "descripcion": descripcion_copiada(ficha_jobgether), "fecha": "", "cerrada": False}
        if datos.pop("cerrada"):
            descartes["original_cerrado"] += 1
            continue
        if datos["fecha"] and datos["fecha"] < desde:
            descartes["original_viejo"] += 1
            continue
        stats["entregables"] += 1
        stats["remotas"] += bool(datos["remoto"])
        crudas.append(dict(datos, titulo=datos["titulo"] or j.get("title", ""),
                           empresa=datos["empresa"] or j.get("company", ""), enlace=original, enlace_directo="",
                           fuente=NOMBRE))
    return crudas, dict(stats, descartadas=descartes, avisos=len(crudas), segundos=round(reloj() - inicio))

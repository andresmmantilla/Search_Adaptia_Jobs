"""Torre (torre.ai): bolsa de empleo donde se postula en el mismo sitio (`directApply`), con muchas remotas abiertas a
varios países de LATAM. P-17.4 (decisión de Oscar, 28 nov).

Solo se leen rutas que su robots.txt permite: el índice de sitemaps, los sitemaps de avisos `sitemap-es-N.xml` (y los
`sitemap-en-N.xml`, después) y la ficha `/post/...`. Nunca `/api/` ni la búsqueda con parámetros. Del sitemap se toman
las fichas actualizadas en los últimos 30 días cuyo título (en la dirección) nombra un cargo buscado y que la bodega
aún no tiene; de cada ficha, su `JobPosting`: título, empresa, fecha real, cierre, si es remota (`TELECOMMUTE`) y los
países desde los que se postula (`applicantLocationRequirements`). Lo que la ficha no dice queda vacío.
"""
import json
import re
import time
from datetime import date, datetime, timedelta, timezone

from buscador import cobertura, normalizar
from buscador.fuentes import jobposting

NOMBRE = "Torre"
INDICE = "https://torre.ai/sitemap-index.xml"
IDIOMAS = ("es", "en")  # primero los avisos en español; los de inglés con lo que quede del presupuesto
_SITEMAP = re.compile(r"^https://torre\.ai/sitemap-(es|en)-\d+\.xml$")
_ENTRADA = re.compile(r"<(?:url|sitemap)>\s*<loc>\s*([^<\s]+)\s*</loc>(?:\s*<lastmod>\s*([^<\s]+)\s*</lastmod>)?", re.S)
_FICHA = re.compile(r"^https://torre\.ai/post/([A-Za-z0-9]{6,12})-([a-z0-9-]+)$")


def entradas(xml):
    """[(dirección, fecha de actualización o "")] de un sitemap o de un índice de sitemaps."""
    return [(loc.strip(), (mod or "")[:10]) for loc, mod in _ENTRADA.findall(xml or "")]


def sitemaps(indice, hoy, dias=30):
    """Los sitemaps de avisos (`sitemap-es-N` y `sitemap-en-N`) que cambiaron en los últimos `dias`: primero los de
    español y, dentro, del más reciente al más antiguo. Los demás sitemaps (páginas, equipos, personas) no se leen."""
    desde = (date.fromisoformat(hoy) - timedelta(days=dias)).isoformat()
    elegidos = [(url, m.group(1), mod) for url, mod in entradas(indice)
                if (m := _SITEMAP.match(url)) and (not mod or mod >= desde)]
    elegidos.sort(key=lambda x: x[2], reverse=True)
    elegidos.sort(key=lambda x: IDIOMAS.index(x[1]))  # estable: el orden por fecha se conserva dentro de cada idioma
    return [(url, idioma) for url, idioma, _ in elegidos]


def titulo_de_enlace(enlace):
    """«https://torre.ai/post/awyZk6ad-scale-nearshoring-marketing-coordinator» → «scale nearshoring marketing
    coordinator» (la empresa va delante del cargo). "" si no es una ficha."""
    m = _FICHA.match(enlace.split("?")[0].rstrip("/"))
    return m.group(2).replace("-", " ") if m else ""


def _forma_torre(termino):
    """Torre arma la dirección quitando las letras con tilde («Técnico en Gestión» → «tcnico-en-gestin»,
    «Diseñador» → «diseador»). Para que esos títulos también coincidan, cada término se compara también así."""
    return " ".join(re.sub(r"[^a-z0-9/\s-]", "", str(termino).lower()).replace("/", " ").replace("-", " ").split())


def _clave(x):
    return " ".join(normalizar.titulo_base(x).replace("/", " ").split())


def _patron(f):
    """Una expresión por cargo con todos sus títulos de 3 letras o más, en las dos formas (como en sitemaps_empleo)."""
    crudos = cobertura.titulos_sitemap(f)  # P-21.11: solo en español si las enfocadas son de solo español
    terminos = sorted({c for c in [*map(_clave, crudos), *map(_forma_torre, crudos)] if len(c) >= 3},
                      key=len, reverse=True)
    if not terminos:
        return None
    return re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(x) for x in terminos) + r")(?![a-z0-9])")


def candidatos(lista, mapa, hoy, dias=30):
    """[(enlace, familia)] de las fichas actualizadas en los últimos `dias` cuyo título nombra un cargo buscado, sin
    repetidas, en el orden en que llegan (`lista` ya va por idioma y fecha)."""
    desde = (date.fromisoformat(hoy) - timedelta(days=dias)).isoformat()
    patrones = [(f["id"], x) for f in mapa if (x := _patron(f))]
    salida, vistos = [], set()
    for enlace, mod in lista:
        titulo = titulo_de_enlace(enlace)
        if not titulo or enlace in vistos or (mod and mod < desde):
            continue
        vistos.add(enlace)
        texto = " ".join(titulo.split())
        familia = next((fid for fid, x in patrones if x.search(texto) or x.search(_clave(texto))), None)
        if familia:
            salida.append((enlace, familia))
    return salida


def _numero(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def limpiar_salario(posting):
    """Torre rellena el salario que la empresa no dio: «1 a 1.000» o un máximo de 0. Eso no es un dato: se quita el
    máximo en 0 y, si el mínimo es 1 o menos, el salario entero (lo que el aviso no dice queda vacío)."""
    base = posting.get("baseSalary")
    valor = base.get("value") if isinstance(base, dict) else None
    if not isinstance(valor, dict):
        return posting
    minimo, maximo = _numero(valor.get("minValue")), _numero(valor.get("maxValue"))
    if minimo is not None and minimo <= 1:
        return {k: v for k, v in posting.items() if k != "baseSalary"}
    if maximo is not None and maximo <= 0:
        valor = {k: v for k, v in valor.items() if k != "maxValue"}
        return dict(posting, baseSalary=dict(base, value=valor))
    return posting


def ficha(pagina, hoy):
    """Datos de la ficha (como `jobposting.ficha`), con el salario de relleno de Torre quitado, o None."""
    posting = next((b for b in jobposting.bloques(pagina) if b.get("@type") == "JobPosting"), None)
    if not posting:
        return None
    crudo = json.dumps(limpiar_salario(posting), ensure_ascii=False).replace("</", "<\\/")
    return jobposting.ficha(f'<script type="application/ld+json">{crudo}</script>', hoy, "")


def buscar(cliente, mapa, hoy=None, max_fichas=60, dias=30, conocidos=frozenset(), reloj=time.monotonic,
           limite_segundos=None, prioritarias=(), max_sitemaps=8):
    """Lee el índice, los sitemaps de avisos recientes (como mucho `max_sitemaps`, primero los de español: los avisos
    nuevos entran en los últimos) y las fichas nuevas que nombran un cargo buscado. Devuelve (vacantes crudas,
    estadísticas: solo conteos)."""
    hoy = hoy or datetime.now(timezone.utc).date().isoformat()
    inicio = reloj()
    stats = {"sitemaps": 0, "sitemaps_fallidos": 0, "candidatas": 0, "ya_guardadas": 0, "viejas": 0,
             "con_descripcion": 0, "cerradas": 0, "errores": 0, "fichas_leidas": 0, "remotas": 0}

    def sin_tiempo():
        return limite_segundos is not None and reloj() - inicio >= limite_segundos

    if not max_fichas or sin_tiempo():
        return [], dict(stats, avisos=0, segundos=0)
    r = cliente.get(INDICE)
    if r is None or r.status_code != 200:
        return [], dict(stats, error_indice=getattr(r, "status_code", None) or "sin respuesta", avisos=0,
                        segundos=round(reloj() - inicio))
    lista = []
    for url, _ in sitemaps(r.text, hoy, dias)[:max_sitemaps]:
        if sin_tiempo():
            break
        s = cliente.get(url)
        if s is None or s.status_code != 200:
            stats["sitemaps_fallidos"] += 1
            continue
        stats["sitemaps"] += 1
        # Dentro de cada sitemap, de la más reciente a la más antigua.
        lista += sorted(entradas(s.text), key=lambda e: e[1], reverse=True)
    conocidos = set(conocidos)
    todas = candidatos(lista, mapa, hoy, dias)
    nuevas = [c for c in todas if c[0] not in conocidos]
    stats["ya_guardadas"] = len(todas) - len(nuevas)
    stats["candidatas"] = len(nuevas)
    nuevas.sort(key=lambda c: c[1] not in set(prioritarias))  # estable: dentro, el orden por idioma y fecha
    desde = (date.fromisoformat(hoy) - timedelta(days=dias)).isoformat()
    crudas, seguidas = [], 0
    for enlace, _ in nuevas[:max_fichas]:
        if seguidas >= 4 or sin_tiempo():  # 4 bloqueos seguidos: se respeta y se para
            break
        p = cliente.get(enlace)
        if p is None or p.status_code != 200:
            seguidas += 1 if p is not None and p.status_code in (403, 429) else 0
            continue
        seguidas = 0
        stats["fichas_leidas"] += 1
        try:
            datos = ficha(p.text, hoy)
        except (AttributeError, TypeError, ValueError):
            stats["errores"] += 1
            continue
        if not datos or not datos["titulo"]:  # sin título no se inventa uno con la dirección (lleva la empresa)
            continue
        stats["con_descripcion"] += 1
        if datos.pop("cerrada"):
            stats["cerradas"] += 1
            continue
        if datos["fecha"] and datos["fecha"] < desde:  # Torre renueva avisos viejos: manda la fecha de publicación
            stats["viejas"] += 1
            continue
        stats["remotas"] += bool(datos["remoto"])
        crudas.append(dict(datos, enlace=enlace, enlace_directo="", fuente=NOMBRE))
    return crudas, dict(stats, avisos=len(crudas), segundos=round(reloj() - inicio))

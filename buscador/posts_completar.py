"""P-16.6 (idea de Oscar, 28 nov): completar GRATIS lo que le falta a un post de LinkedIn antes de rendirse.

De cada post que ya nombra un cargo del mapa se busca, sin Apify y sin IA, la ficha formal de la misma vacante:

1. Los enlaces cortos `lnkd.in/…` del texto (casi todo enlace de un post va así) se expanden con un GET a lnkd.in,
   que devuelve una página con el destino. Así se ven los enlaces a LinkedIn Jobs o al sistema de postulación.
2. Ficha enlazada en un sistema de postulación o portal conocido (`ficha.dominio_conocido`, lista fija: nada de
   sitios arbitrarios) con `JobPosting`: si es del mismo cargo y sigue abierta, la vacante entra con TODOS los datos
   de la ficha y su enlace original (que se comprueba como siempre).
3. La misma empresa ya tiene esa ficha en el catálogo de la bodega (misma empresa, mismo cargo, vista hace 7 días o
   menos): el post sobra. La ficha formal ya está en la selección con sus datos (lugar, modalidad, enlace).
4. El portal de empleo público de la empresa (Greenhouse, Lever, Ashby, Recruitee; lo que prueba
   `buscador.fuentes.ats`) con una vacante del mismo cargo: entra esa ficha formal. Lo aprendido de cada empresa
   (su portal, o que no tiene) se recuerda 30 días en `trabajo/posts_empresas.json` para no repetir la prueba. Es estado PRIVADO
   (`estado_privado.PRIVADOS`: va a Supabase, nunca a la rama pública); sin él, la caché arranca vacía.

Solo cifras en los registros: nunca el autor, su perfil ni su correo.
"""
import hashlib
import json
import re
import time
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

from buscador import enlaces, familias, normalizar
from buscador.fuentes import ats, jobposting

ARCHIVO = "posts_empresas.json"
REPROBAR_DIAS = 30
VIGENCIA_CATALOGO_DIAS = 7
MAX_CORTOS = 3                 # enlaces lnkd.in que se expanden por post
MAX_FICHAS = 2                 # fichas enlazadas que se leen por post
MAX_POR_EMPRESA = 3            # fichas formales de un mismo portal por post
# Sistemas cuyo tablero ya trae la descripción (Workable y SmartRecruiters la piden aparte, ficha por ficha).
SISTEMAS_CON_DESCRIPCION = ("greenhouse", "lever", "ashby", "recruitee")
_CORTO = re.compile(r"https?://lnkd\.in/[A-Za-z0-9_-]{4,20}")
_DESTINO = re.compile(r'<a\b[^>]*data-tracking-control-name="external_url_click"[^>]*\bhref="([^"]+)"', re.I)
_URL = re.compile(r"https?://[^\s<>\"']+")
MAX_BYTES_CORTO = 300_000


def urls_de(texto):
    return [u.rstrip(".,;:!?)") for u in _URL.findall(texto or "")]


def destino_corto(html):
    """El destino que muestra la página intermedia de lnkd.in, o ''."""
    import html as h
    m = _DESTINO.search(html or "")
    return h.unescape(m.group(1)).strip() if m else ""


def expandir(texto, leer_corto, maximo=MAX_CORTOS):
    """Destinos de los enlaces lnkd.in del texto (hasta `maximo`). `leer_corto(url)` devuelve el destino o ''."""
    salida = []
    for corto in list(dict.fromkeys(_CORTO.findall(texto or "")))[:maximo]:
        try:
            destino = leer_corto(corto)
        except Exception as e:  # noqa: BLE001 — un enlace caído no impide el post
            from buscador import registro
            registro.aviso("posts_completar:lnkd", RuntimeError(type(e).__name__))
            continue
        if destino and destino.startswith(("http://", "https://")) and enlaces.host(destino) != "lnkd.in":
            salida.append(destino)
    return salida


def leer_corto_http(sesion):
    """Lector real de lnkd.in: un GET sin seguir redirecciones (solo a lnkd.in), con tope de tiempo y tamaño."""
    from buscador.verificar_enlaces import NAVEGADOR

    def leer(url):
        if enlaces.host(url) != "lnkd.in":
            return ""
        with sesion.get(url, headers=NAVEGADOR, allow_redirects=False, stream=True, timeout=(5, 8)) as r:
            if r.status_code in (301, 302, 303, 307, 308):
                return r.headers.get("Location", "")
            if r.status_code != 200:
                return ""
            partes, total = [], 0
            for trozo in r.iter_content(65536):
                total += len(trozo)
                if total > MAX_BYTES_CORTO:
                    return ""
                partes.append(trozo)
            return destino_corto(b"".join(partes).decode(r.encoding or "utf-8", errors="replace"))
    return leer


def mismo_cargo(titulo_post, titulo_ficha, validas):
    """La ficha es del mismo cargo que nombra el post: misma familia del mapa y título casi igual."""
    from buscador.verificar_enlaces import _coincide
    return (any(f["familia"] in validas for f in familias.clasificar(titulo_ficha))
            and _coincide(titulo_post, titulo_ficha))


def ficha_enlazada(urls, titulo, empresa, validas, hoy, leer_ficha, maximo=MAX_FICHAS):
    """Vacante cruda (formato de las fuentes) desde el JobPosting de la primera ficha enlazada del mismo cargo, o None.
    Solo dominios de la lista fija; la empresa es la de la ficha (si no la dice, la del post). `titulo=None` (lista de
    vacantes): basta con que la ficha sea de un cargo buscado."""
    from buscador.ficha import dominio_conocido
    from buscador.fuentes.publicaciones_apify import NOMBRE_FEED
    candidatas = [u for u in dict.fromkeys(urls) if not enlaces.es_linkedin(u) and dominio_conocido(u)
                  and enlaces.sirve(u)]
    for url in candidatas[:maximo]:
        try:
            html = leer_ficha(url)
        except Exception as e:  # noqa: BLE001
            from buscador import registro
            registro.aviso("posts_completar:ficha", RuntimeError(type(e).__name__))
            continue
        datos = jobposting.ficha(html, hoy, "") if html else None
        if not datos or datos["cerrada"] or len(datos["descripcion"]) < 200 or not datos["titulo"]:
            continue
        if titulo is None:
            if not any(f["familia"] in validas for f in familias.clasificar(datos["titulo"], datos["descripcion"])):
                continue
        elif not mismo_cargo(titulo, datos["titulo"], validas):
            continue
        if not (datos["empresa"] or empresa):
            continue
        return {"titulo": datos["titulo"], "empresa": datos["empresa"] or empresa, "ubicacion": datos["ubicacion"],
                "descripcion": datos["descripcion"], "fecha": datos["fecha"], "enlace": url.split("#")[0],
                "remoto": datos["remoto"], "fuente": NOMBRE_FEED}
    return None


def indice_catalogo(vacantes, hoy, dias=VIGENCIA_CATALOGO_DIAS):
    """{empresa normalizada: [(título, países)]} de las fichas formales del catálogo vistas en los últimos `dias`."""
    limite = (date.fromisoformat(hoy) - timedelta(days=dias)).isoformat()
    indice = {}
    for v in vacantes or ():
        if v.get("tipo") == "post" or (v.get("visto_ultima_vez") or "") < limite:
            continue
        clave = normalizar.empresa(v.get("empresa") or "")
        if clave:
            lugar = frozenset(v.get("paises") or []) | frozenset(v.get("paises_mundo") or [])
            indice.setdefault(clave, []).append((v.get("titulo") or "", lugar))
    return indice


def en_catalogo(indice, empresa, titulo, validas, paises_post=frozenset()):
    """La empresa ya tiene en el catálogo una ficha del mismo cargo y, si el post dice su país, en ese país (un QA de
    Argentina no es la vacante de QA en México que anuncia el post)."""
    clave = normalizar.empresa(empresa or "")
    return any(mismo_cargo(titulo, t, validas) and (not paises_post or not lugar or bool(lugar & paises_post))
               for t, lugar in indice.get(clave, ()))


def _clave(empresa):
    """La caché no guarda el nombre de las empresas sin portal: solo una huella (las que sí tienen portal quedan con
    su sistema y su identificador público, como en `empresas_ats.csv`)."""
    return hashlib.sha256(normalizar.empresa(empresa).encode()).hexdigest()[:16]


def leer_cache(trabajo, hoy):
    try:
        datos = json.loads((Path(trabajo) / ARCHIVO).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        datos = {}
    empresas = datos.get("empresas") if isinstance(datos, dict) else None
    limite = (date.fromisoformat(hoy) - timedelta(days=REPROBAR_DIAS)).isoformat()
    return {k: v for k, v in (empresas or {}).items() if isinstance(v, dict) and (v.get("fecha") or "") >= limite}


def guardar_cache(trabajo, cache):
    ruta = Path(trabajo) / ARCHIVO
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps({"formato": 1, "empresas": dict(sorted(cache.items()))}, ensure_ascii=False, indent=1),
                    encoding="utf-8")


class Completador:
    """Completa los posts de una corrida. `cliente`: `buscador.http.Cliente` (portales de empresas); `leer_corto` y
    `leer_ficha`: lectores acotados (inyectables en las pruebas). `max_empresas`: empresas nuevas que se prueban en
    los portales por corrida (cada prueba son hasta 22 GET gratis: 11 sistemas × 2 nombres, P-21.18).
    `conocidas`: filas de `empresas_ats.csv`."""

    def __init__(self, cliente, catalogo, hoy, cache=None, leer_corto=None, leer_ficha=None, max_empresas=10,
                 conocidas=()):
        self.cliente, self.hoy, self.cache = cliente, hoy, cache if cache is not None else {}
        self.indice = indice_catalogo(catalogo, hoy)
        self.leer_corto, self.leer_ficha = leer_corto, leer_ficha
        self.max_empresas, self.probadas, self.bloqueados = max_empresas, 0, set()
        self.conocidas = {normalizar.empresa(f.get("empresa") or ""): f for f in conocidas or ()
                          if f.get("sistema") and f.get("slug")}
        self.cifras = {}
        self.reloj, self.fin = time.monotonic, None  # `fin`: instante (del reloj) en que se deja de pedir a la red

    def a_tiempo(self):
        return self.fin is None or self.reloj() < self.fin

    def contar(self, clave, n=1):
        self.cifras[clave] = self.cifras.get(clave, 0) + n

    def expandir(self, texto):
        if not self.leer_corto:
            return []
        destinos = expandir(texto, lambda u: self.leer_corto(u) if self.a_tiempo() else "")
        if destinos:
            self.contar("enlaces_cortos_expandidos", len(destinos))
        return destinos

    def ficha(self, urls, titulo, empresa, validas):
        if not self.leer_ficha:
            return None
        if not self.a_tiempo():
            return None
        formal = ficha_enlazada(urls, titulo, empresa, validas, self.hoy,
                                lambda u: self.leer_ficha(u) if self.a_tiempo() else None)
        if formal:
            self.contar("ficha_enlazada")
        return formal

    def ya_en_catalogo(self, empresa, titulo, validas, paises_post=frozenset()):
        if en_catalogo(self.indice, empresa, titulo, validas, paises_post):
            self.contar("ficha_en_catalogo")
            return True
        return False

    def portal(self, empresa):
        """{sistema, slug} del portal de la empresa, {} si no tiene o no se pudo probar hoy."""
        clave = normalizar.empresa(empresa or "")
        if len(clave) < 3:
            return {}
        if clave in self.conocidas:
            f = self.conocidas[clave]
            return {"sistema": f["sistema"], "slug": f["slug"]}
        huella = _clave(empresa)
        if huella in self.cache:
            return {k: self.cache[huella][k] for k in ("sistema", "slug") if self.cache[huella].get(k)}
        if self.probadas >= self.max_empresas or self.cliente is None or not self.a_tiempo():
            return {}
        self.probadas += 1
        self.contar("empresas_probadas")
        hallado = ats.probar(self.cliente, empresa, self.bloqueados) or {}
        self.cache[huella] = {"fecha": self.hoy, **{k: hallado[k] for k in ("sistema", "slug") if hallado.get(k)}}
        return {k: hallado[k] for k in ("sistema", "slug") if hallado.get(k)}

    def en_portal(self, empresa, titulo, validas):
        """Fichas formales del mismo cargo en el portal de la empresa (hasta `MAX_POR_EMPRESA`)."""
        portal = self.portal(empresa)
        if portal.get("sistema") not in SISTEMAS_CON_DESCRIPCION or not self.a_tiempo():
            return []
        try:  # sin esperar ante un 429: el portal se prueba otro día
            datos = self.cliente.json(ats.url_api(portal["sistema"], portal["slug"]), pausar=False,
                                      reintentar_429=False)
        except Exception as e:  # noqa: BLE001 — un portal caído no impide el post
            from buscador import registro
            registro.aviso("posts_completar:portal", RuntimeError(type(e).__name__))
            return []
        if not ats.respuesta_valida(portal["sistema"], datos):
            return []
        fichas = [v for v in ats.vacantes_de(portal["sistema"], datos, empresa, portal["slug"])
                  if len(v.get("descripcion") or "") >= 200 and mismo_cargo(titulo, v["titulo"], validas)]
        if fichas:
            self.contar("ficha_en_portal")
        return fichas[:MAX_POR_EMPRESA]

    def formales(self, cruda, destinos, validas):
        """Fichas formales de la vacante que anuncia el post: la enlazada, la del portal de la empresa o [] si ya
        está en el catálogo (el post sobra). None si no se encontró ninguna: el post sigue como post."""
        from buscador import etiquetas
        from buscador.vacante import es_confidencial
        urls = [*urls_de(cruda["descripcion"]), *destinos]
        confidencial = es_confidencial(cruda["empresa"])
        # P-21.14: con la empresa confidencial, solo la ficha enlazada (con su propia empresa); sin nombre no se busca
        # en el catálogo ni en un portal.
        formal = self.ficha(urls, cruda["titulo"], "" if confidencial else cruda["empresa"], validas)
        if formal:
            return [formal]
        if confidencial:
            return None
        from buscador import paises
        lugar = frozenset(paises.paises_en_texto(normalizar.texto(cruda.get("ubicacion") or "")))
        if self.ya_en_catalogo(cruda["empresa"], cruda["titulo"], validas, lugar):
            return []
        if not self.a_tiempo():
            return None
        if etiquetas.idioma(f"{cruda['titulo']}\n{cruda['descripcion']}") not in ("es", "en"):
            return None  # no se gasta una prueba de portal en un post que no se puede entregar
        return self.en_portal(cruda["empresa"], cruda["titulo"], validas) or None

    def fichas_de_lista(self, item, validas, cliente_linkedin=None, maximo=5):
        """Fichas formales de una lista de vacantes (post con muchos enlaces): ofertas de LinkedIn (con el cliente
        pausado de la fuente, `cliente_linkedin`) y fichas de sistemas de postulación conocidos, de cargos buscados.
        Se leen como mucho `2 × MAX_FICHAS` fichas de sistemas de postulación. Nunca el post."""
        from buscador.fuentes.publicaciones_apify import _campo, resolver_oferta
        texto = str(_campo(item, "content", "text", "postText"))
        destinos = self.expandir(texto)
        cliente = cliente_linkedin or self.cliente
        halladas = (resolver_oferta(cliente, item, validas, extra=destinos, maximo=maximo)
                    if cliente and self.a_tiempo() else [])
        if self.leer_ficha:
            from buscador.ficha import dominio_conocido
            conocidas = [u for u in [*urls_de(texto), *destinos] if not enlaces.es_linkedin(u) and dominio_conocido(u)]
            for url in conocidas[:2 * MAX_FICHAS]:
                if len(halladas) >= maximo or not self.a_tiempo():
                    break
                ficha = ficha_enlazada([url], None, "", validas, self.hoy, self.leer_ficha, maximo=1)
                if ficha and ficha["enlace"] not in {h["enlace"] for h in halladas}:
                    halladas.append(ficha)
        if halladas:
            self.contar("fichas_de_listas", len(halladas))
        return halladas


def preparar(cliente, catalogo, hoy, trabajo, cfg):
    """El completador de una corrida real: lectores acotados (lnkd.in y fichas de la lista fija de dominios), la
    caché de empresas de `trabajo/` y los portales ya conocidos. `cfg`: sección `apify` de `datos/config.yaml`
    (`posts_empresas_portal`: empresas nuevas que se prueban por corrida; 0 = no se prueba ninguna)."""
    import requests
    from buscador.ficha import leer_acotado
    sesion = requests.Session()
    return Completador(cliente, catalogo, hoy, cache=leer_cache(trabajo, hoy), leer_corto=leer_corto_http(sesion),
                       leer_ficha=lambda url: leer_acotado(url, sesion),
                       max_empresas=int(cfg.get("posts_empresas_portal", 10)),
                       conocidas=ats.leer_lista(ats.RUTA, Path(trabajo) / "empresas_ats.csv"))


@contextmanager
def de_corrida(catalogo, hoy, trabajo, cfg):
    """El completador de una corrida (`preparar`), que guarda la caché al terminar. Si no se puede preparar (p. ej. un
    `empresas_ats.csv` dañado), los posts se buscan igual, sin completar: es una ayuda, nunca un requisito."""
    from buscador import registro
    from buscador.http import Cliente
    try:
        completador = preparar(Cliente(pausa=(0, 0), timeout=10), catalogo, hoy, trabajo, cfg)
    except Exception as e:  # noqa: BLE001
        registro.aviso("posts_completar:preparar", RuntimeError(type(e).__name__))
        completador = None
    try:
        yield completador
    finally:
        if completador is not None:
            guardar_cache(trabajo, completador.cache)

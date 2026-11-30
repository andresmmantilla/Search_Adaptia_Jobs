"""Registro privado de reclutadores y seguimiento diario de sus posts (P-20.3, decisión de Oscar del 29 nov).

Quien ya publicó ofertas válidas en LinkedIn suele publicar más (medido el 29 nov: 10 autores = 37 ofertas en 7 días
por USD 0,11). Por eso, tras cada corrida de posts, el autor de cada oferta válida (dio una ficha formal o un post
entregable) se anota en la tabla PRIVADA `reclutadores` de Supabase (SQL 025) y los mejores se siguen cada día con
`harvestapi/linkedin-profile-posts` (sin cookies ni sesión). Sus posts pasan por el mismo filtro que los de la
búsqueda (`publicaciones_apify.buscar_posts`).

Reglas (`actualizar`), con la fecha de cada corrida:
- **Alta** (empieza a seguirse): el autor de un post entregable que fue apto para algún perfil, o de 2 ofertas válidas
  en 14 días. Antes queda como «candidato» (una oferta válida, no se sigue). Como mucho `autores_max` (100) seguidos:
  los de más ofertas aptas y válidas en 30 días primero; el resto vuelve a candidato.
- **Baja**: 30 días sin ofertas válidas → deja de seguirse. **Borrado**: 90 días sin ofertas → se borra la fila (un
  candidato que nunca se siguió, a los 30).
- Por autor solo se guarda el enlace público del perfil o la página (sin parámetros), el tipo, fechas y cifras por
  día; nada del texto, ni nombre, ni foto, ni titular. Nunca en el repositorio, `trabajo/`, `publicado`, reportes ni
  registros: ahí solo van totales («autores seguidos 87»). Los errores solo dicen el tipo o el código HTTP.

Presupuesto (`cupo`): el seguimiento corre ANTES de la búsqueda de posts, pero solo con lo que sobra del ritmo diario de
Apify después de `reserva_busqueda_usd` (la búsqueda, con sus consultas por región, va primero) y nunca más que
`tope_dia_usd`. Con la cuenta gratis (0,16 al día) no queda nada y no corre; con Starter (0,61) toma hasta 0,16, sin
tocar nada más. Los topes del mes, del día y de la corrida los sigue aplicando el control de gasto de siempre.
"""
from datetime import date, datetime, timedelta, timezone
import math
import re
from urllib.parse import urlsplit

import requests

from buscador import enlaces, etiquetas, familias, supabase
from buscador.fuentes import publicaciones_apify

TABLA = "reclutadores"
MAX_AUTORES = 100
DIAS_VENTANA = 30       # contadores, baja de un seguido y borrado de un candidato
DIAS_DOS_OFERTAS = 14   # 2 ofertas válidas en 14 días = alta
DIAS_BORRADO = 90
MAX_ETIQUETAS = 10      # familias, idiomas y regiones por autor (como en SQL 025)
_PERFIL = re.compile(r"^/(in|company)/([^/?#\s]{1,200})/?$")
OMITIDA_SIN_CUPO = ("sin cupo hoy: el ritmo diario de Apify va primero a la búsqueda de posts (con la cuenta gratis no "
                    "queda nada para seguir autores)")


def enlace_autor(item):
    """(enlace canónico, tipo) del autor de un post, o ('', '') si no es un perfil (`/in/`) o una página de empresa
    (`/company/`) de LinkedIn. Sin parámetros ni subpáginas; el identificador se conserva tal cual (puede ser un id
    que distingue mayúsculas)."""
    url = str(publicaciones_apify._campo(item or {}, "author.linkedinUrl", "author.url", "authorProfileUrl",
                                         "author.profileUrl")).strip()
    try:
        partes = urlsplit(url)
    except ValueError:
        return "", ""
    h = enlaces.host(url)
    m = _PERFIL.match(partes.path or "")
    if partes.scheme not in ("http", "https") or not (h == "linkedin.com" or h.endswith(".linkedin.com")) or not m:
        return "", ""
    return f"https://www.linkedin.com/{m[1]}/{m[2]}/", "empresa" if m[1] == "company" else "persona"


def _unir(nuevos, viejos, maximo=MAX_ETIQUETAS):
    salida = []
    for x in [*nuevos, *viejos]:
        if x and x not in salida:
            salida.append(x)
    return salida[:maximo]


def _hace(hoy, dias):
    return (date.fromisoformat(hoy) - timedelta(days=dias)).isoformat()


def _suma(fila, hoy, dias, posicion):
    """Ofertas (0) o aptas (1) de los últimos `dias` días, hoy incluido."""
    desde = _hace(hoy, dias - 1)
    total = 0
    for fecha, cifras in (fila.get("por_dia") or {}).items():
        if desde <= fecha <= hoy and isinstance(cifras, list) and len(cifras) > posicion:
            total += int(cifras[posicion] or 0)
    return total


class Observador:
    """Ofertas válidas de esta corrida por autor, solo en memoria (nunca se escribe en disco ni en el reporte)."""

    def __init__(self):
        self.autores = {}
        self.llamadas = 0

    def anotar(self, item, cruda, post=None):
        """`publicaciones_apify.buscar_posts(al_valer=...)`: una oferta válida de `item`."""
        self.llamadas += 1
        enlace, tipo = enlace_autor(item)
        if not enlace:
            return
        a = self.autores.setdefault(enlace, {"tipo": tipo, "ofertas": set(), "posts": {}, "familias": [],
                                             "idiomas": [], "regiones": []})
        # El mismo post visto en el seguimiento y en la búsqueda (o en dos pasadas) cuenta una vez.
        a["ofertas"].add(str(publicaciones_apify._campo(item, "linkedinUrl", "postUrl", "url")).split("?")[0]
                         or f"sin-enlace-{self.llamadas}")
        cruda = cruda or {}
        if post:
            a["posts"][post["id"]] = post
            fams = [f["familia"] for f in post.get("familias") or []]
            idioma = post.get("idioma") or ""
            regiones = list(post.get("paises") or [])
        else:
            fams = [f["familia"] for f in familias.clasificar(cruda.get("titulo") or "", cruda.get("descripcion") or "")]
            idioma = etiquetas.idioma(cruda.get("descripcion") or "")
            regiones = []
        if cruda.get("ubicacion_region"):
            regiones = ["LATAM", *regiones]
        a["familias"] = _unir(fams, a["familias"])
        a["idiomas"] = _unir([idioma] if idioma in ("es", "en") else [], a["idiomas"])
        a["regiones"] = _unir([r for r in regiones if re.fullmatch(r"[A-Z]{2}|LATAM", str(r))], a["regiones"])

    def resumen(self, roles, hoy, solo_posts=None):
        """{enlace: {tipo, ofertas, aptas, familias, idiomas, regiones}}. Apta = un post entregable que le sirve a algún
        perfil activo de un cargo de su familia (`afinidad.evaluar_post`, la regla del panel para los posts)."""
        from panel.afinidad import evaluar_post
        from panel.modelos import Perfil
        por_familia = {}
        for rol in roles or []:
            for p in rol.get("_perfiles") or []:
                perfil = Perfil.model_validate(p)
                for fam in rol.get("familias") or []:
                    por_familia.setdefault(fam, []).append(perfil)
        def apto(post):
            perfiles = [p for f in post.get("familias") or [] for p in por_familia.get(f["familia"], [])]
            return any(evaluar_post(post, p, hoy)["compatible"] for p in perfiles)
        salida = {}
        for enlace, a in self.autores.items():
            posts = [p for pid, p in a["posts"].items() if solo_posts is None or pid in solo_posts]
            salida[enlace] = {"tipo": a["tipo"], "ofertas": len(a["ofertas"]), "aptas": sum(1 for p in posts if apto(p)),
                              "familias": a["familias"], "idiomas": a["idiomas"], "regiones": a["regiones"]}
        return salida


def actualizar(filas, observadas, hoy, maximo=MAX_AUTORES, consultados=()):
    """Aplica las reglas del registro. `filas`: {enlace: fila} de la tabla; `observadas`: `Observador.resumen`;
    `consultados`: enlaces seguidos hoy. Devuelve (filas a escribir, enlaces a borrar, cifras)."""
    filas = {e: dict(f) for e, f in (filas or {}).items()}
    cambiadas = set()
    for enlace in consultados:
        if enlace in filas:
            filas[enlace]["seguido_en"] = hoy
            cambiadas.add(enlace)
    for enlace, o in observadas.items():
        if not o.get("ofertas"):
            continue
        f = filas.get(enlace) or {"enlace": enlace, "tipo": o["tipo"], "estado": "candidato", "alta": hoy,
                                  "ultima_oferta": hoy, "seguido_en": None, "por_dia": {}, "familias": [],
                                  "idiomas": [], "regiones": []}
        por_dia = dict(f.get("por_dia") or {})
        previo = por_dia.get(hoy) if isinstance(por_dia.get(hoy), list) else [0, 0]
        # Cada pasada del día recuenta lo que vio: se queda el mayor (nunca suma dos veces el mismo post).
        por_dia[hoy] = [max(int(previo[0] or 0), int(o["ofertas"])), max(int(previo[1] or 0), int(o["aptas"]))]
        f.update(por_dia=por_dia, ultima_oferta=max(f.get("ultima_oferta") or hoy, hoy),
                 familias=_unir(o.get("familias") or [], f.get("familias") or []),
                 idiomas=_unir(o.get("idiomas") or [], f.get("idiomas") or []),
                 regiones=_unir(o.get("regiones") or [], f.get("regiones") or []))
        filas[enlace] = f
        cambiadas.add(enlace)
    limite_baja, limite_borrado = _hace(hoy, DIAS_VENTANA), _hace(hoy, DIAS_BORRADO)
    desde = _hace(hoy, DIAS_VENTANA - 1)
    borrar = set()
    for enlace, f in filas.items():
        recorte = {d: v for d, v in (f.get("por_dia") or {}).items() if d >= desde}
        if recorte != (f.get("por_dia") or {}):
            f["por_dia"] = recorte
            cambiadas.add(enlace)
        if f["ultima_oferta"] < limite_borrado or (f.get("estado") == "candidato" and f["ultima_oferta"] < limite_baja):
            borrar.add(enlace)
    for enlace in borrar:
        filas.pop(enlace)
    elegibles = [f for f in filas.values() if f["ultima_oferta"] >= limite_baja and
                 (f.get("estado") == "seguido" or _suma(f, hoy, DIAS_VENTANA, 1) >= 1
                  or _suma(f, hoy, DIAS_DOS_OFERTAS, 0) >= 2)]
    elegibles.sort(key=lambda f: (-_suma(f, hoy, DIAS_VENTANA, 1), -_suma(f, hoy, DIAS_VENTANA, 0),
                                  -date.fromisoformat(f["ultima_oferta"]).toordinal(), f["enlace"]))
    seguir = {f["enlace"] for f in elegibles[:max(0, int(maximo))]}
    altas = bajas = 0
    for enlace, f in filas.items():
        antes = f.get("estado") or "candidato"
        if enlace in seguir:
            ahora = "seguido"
        elif antes in ("seguido", "baja") and f["ultima_oferta"] < limite_baja:
            ahora = "baja"
        elif antes == "seguido":
            ahora = "candidato"  # lo desplazó otro con más ofertas útiles (tope de autores)
        else:
            ahora = antes
        if ahora != antes:
            f["estado"] = ahora
            cambiadas.add(enlace)
            altas += ahora == "seguido"
            bajas += antes == "seguido" and ahora == "baja"
    cifras = {"autores_registrados": len(filas),
              "autores_seguidos": sum(1 for f in filas.values() if f["estado"] == "seguido"),
              "altas": altas, "bajas": bajas, "borrados": len(borrar)}
    return [filas[e] for e in sorted(cambiadas) if e in filas], borrar, cifras


def a_seguir(filas, hoy, familias_validas):
    """Seguidos que todavía no se consultaron hoy: primero los que publican ofertas de las familias de quien va corto,
    después el que hace más que no se consulta y el de más ofertas útiles."""
    validas = set(familias_validas or ())
    lista = [f for f in (filas or {}).values() if f.get("estado") == "seguido" and (f.get("seguido_en") or "") < hoy]
    lista.sort(key=lambda f: (not set(f.get("familias") or []) & validas, f.get("seguido_en") or "",
                              -_suma(f, hoy, DIAS_VENTANA, 1), -_suma(f, hoy, DIAS_VENTANA, 0), f["enlace"]))
    return lista


def cupo(control, cfg):
    """USD que el seguimiento puede reservar hoy: lo que sobra del ritmo del día tras `reserva_busqueda_usd`, hasta
    `tope_dia_usd`. 0 con la cuenta gratis (0,16 − 0,16)."""
    estado = getattr(control, "estado", None) or {}
    usado = float((estado.get("reservas") or {}).get(control.hoy, 0) or 0)
    libre = float(control.diario) - usado - float(cfg.get("reserva_busqueda_usd", 0.16))
    return round(max(0.0, min(float(cfg.get("tope_dia_usd", 0.16)), libre)), 6)


def autores_que_caben(usd, posts_por_autor_dia):
    """Autores que caben en `usd`: cada uno cuesta su página (USD 0,001 si sale vacía) más sus posts esperados."""
    p = publicaciones_apify
    por_autor = p.USD_POR_CONSULTA_VACIA + p.USD_POR_POST * float(posts_por_autor_dia)
    return max(0, math.floor((float(usd) - p.USD_POR_CORRIDA) / por_autor + 1e-9))


MINIMO_USD = publicaciones_apify.costo_posts(1, 1)  # un autor con un post


class Tope:
    """El control de gasto de Apify con un límite propio (el cupo del seguimiento). Lo demás (bloqueo, crédito
    agotado, topes del mes y de la corrida) lo decide el control de siempre."""

    def __init__(self, control, limite):
        self._control, self._libre = control, float(limite)

    def reservar(self, monto):
        monto = min(float(monto), self._libre)
        if monto < 0.002:
            return 0.0
        reservado = self._control.reservar(monto)
        self._libre = round(self._libre - reservado, 6)
        return reservado

    def __getattr__(self, nombre):
        return getattr(self._control, nombre)


class Registro:
    """La tabla `reclutadores` por la API REST de Supabase (credencial de servicio). Nunca imprime filas ni enlaces."""

    def __init__(self, url, clave, sesion=None):
        self.url, self.sesion = url, sesion or requests.Session()
        self.cabeceras = supabase.cabeceras(clave)

    @classmethod
    def abrir(cls, sesion=None):
        url, clave = supabase.credenciales()
        return cls(url, clave, sesion) if url and clave else None

    def _pedir(self, metodo, ruta, **opciones):
        try:
            r = self.sesion.request(metodo, f"{self.url}/rest/v1/{ruta}", timeout=30, **opciones)
        except requests.RequestException as e:
            raise RuntimeError(f"registro de reclutadores: {type(e).__name__}") from None
        if r.status_code == 404 or (r.status_code >= 400 and "PGRST205" in (r.text or "")[:500]):
            raise RuntimeError("falta la tabla reclutadores (SQL 025): «Preparar Supabase» la instala")
        if not 200 <= r.status_code < 300:
            raise RuntimeError(f"registro de reclutadores: HTTP {r.status_code}")
        return r

    def leer(self, pagina=1000, maximo=20000):
        filas = {}
        for desde in range(0, maximo, pagina):
            r = self._pedir("GET", f"{TABLA}?select=*&order=enlace&limit={pagina}&offset={desde}",
                            headers=self.cabeceras)
            try:
                lote = r.json()
            except ValueError:
                raise RuntimeError("registro de reclutadores: respuesta sin datos") from None
            if not isinstance(lote, list):
                raise RuntimeError("registro de reclutadores: respuesta inesperada")
            filas.update({f["enlace"]: f for f in lote if isinstance(f, dict) and f.get("enlace")})
            if len(lote) < pagina:
                break
        return filas

    def borrar_viejas(self, hoy):
        """Mismas reglas de `actualizar`, por fecha (la petición no lleva ningún enlace)."""
        self._pedir("DELETE", f"{TABLA}?ultima_oferta=lt.{_hace(hoy, DIAS_BORRADO)}", headers=self.cabeceras)
        self._pedir("DELETE", f"{TABLA}?estado=eq.candidato&ultima_oferta=lt.{_hace(hoy, DIAS_VENTANA)}",
                    headers=self.cabeceras)

    def escribir(self, filas):
        campos = ("enlace", "tipo", "estado", "alta", "ultima_oferta", "seguido_en", "por_dia", "familias", "idiomas",
                  "regiones")
        cabeceras = {**self.cabeceras, "Prefer": "resolution=merge-duplicates,return=minimal"}
        ahora = datetime.now(timezone.utc).isoformat(timespec="seconds")  # el default solo vale al insertar
        for inicio in range(0, len(filas), 500):
            lote = [{**{c: f.get(c) for c in campos}, "actualizado_en": ahora} for f in filas[inicio:inicio + 500]]
            self._pedir("POST", f"{TABLA}?on_conflict=enlace", json=lote, headers=cabeceras)


def familias_cortas(vacantes, entregadas, hoy, cfg_entrega, iniciales=None):
    """Familias de los cargos de quien va bajo el umbral del rescate (la misma cuenta que `refuerzo.rescate_posts`)."""
    from buscador import entrega
    elegidas, _ = entrega.elegir(vacantes, entregadas, hoy, cfg_entrega, iniciales=iniciales)
    deficit = entrega.deficit_por_perfil(elegidas, cfg_entrega["roles"], hoy)
    return {next(iter(rol.get("familias") or []), None) for rol in cfg_entrega["roles"]
            for p in rol.get("_perfiles") or [] if p["id"] in deficit} - {None}


class Seguimiento:
    """Una corrida: lee el registro, sigue a sus autores (antes de la búsqueda de posts) y, al final, anota los autores
    de todas las ofertas válidas de la corrida. Todo fallo queda en las cifras («omitida»/«error»), nunca tumba nada."""

    def __init__(self, cfg_apify, hoy, registro=None):
        self.cfg = (cfg_apify or {}).get("seguimiento") or {}
        self.hoy = hoy
        self.registro = registro
        self.observador = Observador()
        self.filas, self.motivo = None, ""
        self.consultados, self.posts_seguimiento = [], set()
        if registro is None:
            self.motivo = "sin credenciales de Supabase: no hay registro de reclutadores"
            return
        try:
            self.filas = registro.leer()
        except Exception as e:  # noqa: BLE001 — sin registro, los posts se buscan igual
            self.motivo = str(e) if isinstance(e, RuntimeError) else f"registro de reclutadores: {type(e).__name__}"

    def seguir(self, vacantes, entregadas, cfg_entrega, buscar, incorporar, control, iniciales=None):
        """Sigue a los autores con el cupo del día. `buscar(enlaces, familias, empresas_pais, control, por_autor,
        maximo)` corre el actor de perfiles por el filtro de posts y devuelve (formales, posts, estadísticas).
        Devuelve (vacantes, estadísticas solo con cifras, posts entregables)."""
        from buscador import contrato, refuerzo
        if self.filas is None:
            return vacantes, {"omitida": self.motivo}, []
        if not self.cfg.get("actor"):
            return vacantes, {"omitida": "sin apify.seguimiento.actor en datos/config.yaml"}, []
        usd = cupo(control, self.cfg)
        if usd < MINIMO_USD:
            return vacantes, {"omitida": OMITIDA_SIN_CUPO}, []
        pendientes = a_seguir(self.filas, self.hoy, ())
        if not pendientes:
            return vacantes, {"omitida": "nadie que seguir hoy (registro vacío o ya consultado)"}, []
        validas = familias_cortas(vacantes, entregadas, self.hoy, cfg_entrega, iniciales)
        if not validas:
            return vacantes, {"omitida": "todos los perfiles llegan al mínimo"}, []
        n = min(len(pendientes), autores_que_caben(usd, self.cfg.get("posts_por_autor_dia", 0.8)))
        elegidos = [f["enlace"] for f in a_seguir(self.filas, self.hoy, validas)[:n]]
        por_autor = int(self.cfg.get("posts_por_autor", 5))
        antes = self.observador.llamadas
        formales, posts, stats = buscar(elegidos, validas, publicaciones_apify.paises_por_empresa(vacantes),
                                        Tope(control, usd), por_autor, len(elegidos) * por_autor)
        if not any(stats.get(k) for k in ("error", "omitida", "credito_agotado")):
            self.consultados = elegidos  # consultados hoy: la segunda pasada no los paga otra vez
        if formales:
            vacantes = incorporar(vacantes, formales)
        posts = [p for p in posts if not contrato.entregable_post(p)]
        self.posts_seguimiento = {p["id"] for p in posts}
        return vacantes, {"autores_consultados": len(self.consultados), "autores_pendientes": len(pendientes),
                          "cupo_usd": usd, "ofertas_validas": self.observador.llamadas - antes,
                          **{k: v for k, v in stats.items() if k in ("publicaciones", "fichas_formales", "posts",
                                                                      "descartadas", *refuerzo.CAMPOS_GASTO)}}, posts

    def guardar(self, roles):
        """Anota los autores de las ofertas válidas de la corrida y aplica altas, bajas y borrados. Cifras."""
        if self.filas is None:
            return {}
        observadas = self.observador.resumen(roles, self.hoy)
        aptos = sum(o["aptas"] for o in self.observador.resumen(roles, self.hoy, self.posts_seguimiento).values()) \
            if self.posts_seguimiento else 0
        escribir, borrar, cifras = actualizar(self.filas, observadas, self.hoy,
                                              int(self.cfg.get("autores_max", MAX_AUTORES)), self.consultados)
        try:
            if borrar:
                self.registro.borrar_viejas(self.hoy)
            if escribir:
                self.registro.escribir(escribir)
        except RuntimeError as e:
            return {"error": str(e), "aptos": aptos}
        return {**cifras, "aptos": aptos, "autores_con_ofertas_hoy": len(observadas)}


def unir_posts(*listas):
    """Posts de varias corridas sin repetir (por id)."""
    salida, vistos = [], set()
    for lista in listas:
        for p in lista or []:
            if p["id"] not in vistos:
                vistos.add(p["id"])
                salida.append(p)
    return salida

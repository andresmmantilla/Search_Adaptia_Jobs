"""Registro privado de reclutadores y seguimiento diario de sus posts (P-20.3, decisión de Oscar del 29 nov).

Quien ya publicó ofertas válidas en LinkedIn suele publicar más (medido el 29 nov: 10 autores = 37 ofertas en 7 días
por USD 0,11). Por eso, tras cada corrida de posts, el autor de cada oferta válida (dio una ficha formal o un post
entregable) se anota en la tabla PRIVADA `reclutadores` de Supabase (SQL 025) y los mejores se siguen cada día con
`harvestapi/linkedin-profile-posts` (sin cookies ni sesión). Sus posts pasan por el mismo filtro que los de la
búsqueda (`publicaciones_apify.buscar_posts`).

Reglas (`actualizar`), con la fecha de cada corrida:
- **Alta** (empieza a seguirse): el autor de un post entregable que le sirve a algún perfil (la regla del panel,
  `bodega._encaja`), o de 2 ofertas válidas en 14 días. Antes queda como «candidato» (P-21.4: se consulta igual, después de los seguidos, si queda cupo). Como mucho
  `autores_max` (300, P-21.38) seguidos: los de más ofertas aptas y válidas en 30 días primero; el resto vuelve a candidato.
- **Baja**: 30 días sin ofertas válidas → deja de seguirse. **Borrado** (`vencida`): 90 días sin ofertas → se borra la
  fila (un candidato que nunca se siguió, a los 30).
- Por autor solo se guarda el enlace público del perfil o la página (sin parámetros), el tipo, fechas y cifras por
  día; nada del texto, ni nombre, ni foto, ni titular. Nunca en el repositorio, `trabajo/`, `publicado`, reportes ni
  registros: ahí solo van totales («autores seguidos 87»). Los errores solo dicen el tipo o el código HTTP.

Presupuesto (`cupo`, P-21.4): el seguimiento va PRIMERO en el ritmo diario de Apify (medido el 30 nov: 61 % de sus posts
son válidos, contra 31–39 % de las consultas por región y 15–27 % de las de cargo), una sola vez al día, con todos los
autores vigentes del registro (los seguidos primero, después los candidatos; nunca las bajas), como mucho
`autores_por_corrida` y nunca más que `tope_dia_usd`. Reserva solo lo que pueden costar sus autores
(`posts_reserva_por_autor` posts cada uno, aunque a Apify se le piden hasta `posts_por_autor`): lo que no usa queda en
el día para las consultas por región y, después, para las de cargo. `reserva_busqueda_usd` (hoy 0) deja, si se sube,
esa parte del día a la búsqueda antes que a los autores. Los topes del mes, del día y de la corrida los sigue aplicando
el control de gasto de siempre.
P-21.38 (plan gratis, USD 0,16 al día): caben unos 57 autores al día de hasta 300; `rotar` elige cada día los de mejor
historial (`parte_mejores`) y rota el resto (el que hace más que no se consulta primero). La semilla única que los
descubre está en `buscador/semilla_reclutadores.py`.
Como la reserva, la marca «consultado hoy» (`seguido_en`) se guarda ANTES de llamar a Apify: si no se puede guardar, no
se gasta; si se guardó, ninguna otra pasada de hoy vuelve a pagar el seguimiento.
"""
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
import math
import re
import time
from urllib.parse import urlsplit

import requests

from buscador import enlaces, etiquetas, familias, supabase
from buscador.fuentes import publicaciones_apify

TABLA = "reclutadores"
CAMPOS = ("enlace", "tipo", "estado", "alta", "ultima_oferta", "seguido_en", "por_dia", "familias", "idiomas",
          "regiones")  # las columnas de SQL 025 que escribe el código (`actualizado_en` aparte)
MAX_AUTORES = 300  # P-21.38: antes 100 (la semilla descubre muchos; la rotación los revisa a todos)
DIAS_VENTANA = 30       # contadores, baja de un seguido y borrado de un candidato
DIAS_DOS_OFERTAS = 14   # 2 ofertas válidas en 14 días = alta
DIAS_BORRADO = 90
MAX_ETIQUETAS = 10      # familias, idiomas y regiones por autor (como en SQL 025)
# P-21.8: el actor de posts trae la página de una empresa como «/company/<id>/posts» (medido el 30 nov: todas las
# empresas que publicaron); sin aceptar esa subpágina, ninguna empresa entraba al registro.
_PERFIL = re.compile(r"^/(in|company)/([^/?#\s]{1,200})/?$|^/(company)/([^/?#\s]{1,200})/posts/?$")
OMITIDA_SIN_CUPO = "sin cupo hoy: el ritmo diario de Apify ya está reservado"
OMITIDA_YA_HOY = "el seguimiento de hoy ya corrió"


def enlace_autor(item):
    """(enlace canónico, tipo) del autor de un post, o ('', '') si no es un perfil (`/in/`) o una página de empresa
    (`/company/`) de LinkedIn. Sin parámetros ni subpáginas (salvo `/posts` de una empresa, P-21.8); el identificador se conserva tal cual (puede ser un id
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
    tipo, ident = (m[1], m[2]) if m[1] else (m[3], m[4])
    return f"https://www.linkedin.com/{tipo}/{ident}/", "empresa" if tipo == "company" else "persona"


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


# La regla de borrado, una sola vez: en Python (`vencida`) y como filtros de la API (`Registro.borrar_vencidas`).
VENCIDAS = ((None, DIAS_BORRADO), ("candidato", DIAS_VENTANA))  # (estado o cualquiera, días sin ofertas)


def vencida(fila, hoy):
    return any((estado is None or fila.get("estado") == estado) and fila["ultima_oferta"] < _hace(hoy, dias)
               for estado, dias in VENCIDAS)


@dataclass
class Autor:
    """Lo que una corrida vio de un autor (solo en memoria). `ofertas` y `aptas`: enlaces de sus posts, para no contar
    dos veces el mismo post visto en el seguimiento y en la búsqueda."""
    tipo: str
    ofertas: set = field(default_factory=set)
    aptas: set = field(default_factory=set)
    familias: list = field(default_factory=list)
    idiomas: list = field(default_factory=list)
    regiones: list = field(default_factory=list)


class Observador:
    """Ofertas válidas de esta corrida por autor (`{enlace: Autor}`), solo en memoria: nunca se escribe en disco ni en
    el reporte. `sirve(post)`: la regla del panel para saber si un post le sirve a algún perfil."""

    def __init__(self, sirve=None):
        self.sirve = sirve or (lambda post: False)
        self.autores = {}
        self.validas = self.aptas = 0

    def anotar(self, item, cruda, post=None):
        """`publicaciones_apify.buscar_posts(al_valer=...)`: una oferta válida de `item` (`post` es None si dio una
        ficha formal)."""
        apta = bool(post) and bool(self.sirve(post))
        self.validas += 1
        self.aptas += apta
        enlace, tipo = enlace_autor(item)
        if not enlace:
            return
        a = self.autores.setdefault(enlace, Autor(tipo))
        clave = (str(publicaciones_apify._campo(item, "linkedinUrl", "postUrl", "url")).split("?")[0]
                 or f"sin-enlace-{self.validas}")
        a.ofertas.add(clave)
        if apta:
            a.aptas.add(clave)
        cruda = cruda or {}
        if post:
            fams, idioma = [f["familia"] for f in post.get("familias") or []], post.get("idioma") or ""
            regiones = list(post.get("paises") or [])
        else:
            texto = cruda.get("descripcion") or ""
            fams = [f["familia"] for f in familias.clasificar(cruda.get("titulo") or "", texto)]
            idioma, regiones = etiquetas.idioma(texto), []
        if cruda.get("ubicacion_region"):
            regiones = ["LATAM", *regiones]
        a.familias = _unir(fams, a.familias)
        a.idiomas = _unir([idioma] if idioma in ("es", "en") else [], a.idiomas)
        a.regiones = _unir([r for r in regiones if re.fullmatch(r"[A-Z]{2}|LATAM", str(r))], a.regiones)


def actualizar(filas, autores, hoy, maximo=MAX_AUTORES):
    """Aplica las reglas del registro. `filas`: {enlace: fila} de la tabla; `autores`: {enlace: Autor} de la corrida.
    Devuelve (filas a escribir, enlaces a borrar, cifras)."""
    filas = {e: dict(f) for e, f in (filas or {}).items()}
    cambiadas = set()
    for enlace, a in autores.items():
        if not a.ofertas:
            continue
        f = filas.get(enlace) or {**dict.fromkeys(CAMPOS), "enlace": enlace, "tipo": a.tipo, "estado": "candidato",
                                  "alta": hoy, "ultima_oferta": hoy, "por_dia": {}, "familias": [], "idiomas": [],
                                  "regiones": []}
        por_dia = dict(f.get("por_dia") or {})
        previo = por_dia.get(hoy) if isinstance(por_dia.get(hoy), list) else [0, 0]
        # Cada pasada del día recuenta lo que vio: se queda el mayor (nunca suma dos veces el mismo post).
        por_dia[hoy] = [max(int(previo[0] or 0), len(a.ofertas)), max(int(previo[1] or 0), len(a.aptas))]
        f.update(por_dia=por_dia, ultima_oferta=max(f.get("ultima_oferta") or hoy, hoy),
                 familias=_unir(a.familias, f.get("familias") or []), idiomas=_unir(a.idiomas, f.get("idiomas") or []),
                 regiones=_unir(a.regiones, f.get("regiones") or []))
        filas[enlace] = f
        cambiadas.add(enlace)
    desde = _hace(hoy, DIAS_VENTANA - 1)
    for enlace, f in filas.items():
        recorte = {d: v for d, v in (f.get("por_dia") or {}).items() if d >= desde}
        if recorte != (f.get("por_dia") or {}):
            f["por_dia"] = recorte
            cambiadas.add(enlace)
    borrar = {e for e, f in filas.items() if vencida(f, hoy)}
    for enlace in borrar:
        filas.pop(enlace)
    limite_baja = _hace(hoy, DIAS_VENTANA)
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


VIGENTES = ("seguido", "candidato")  # P-21.4: los que se consultan (nunca las bajas); los seguidos primero


def a_seguir(filas, hoy, familias_validas):
    """Autores vigentes (seguidos y candidatos) que todavía no se consultaron hoy: primero los seguidos, después los que
    publican ofertas de las familias de quien va corto, el que hace más que no se consulta y el de más ofertas útiles."""
    validas = set(familias_validas or ())
    lista = [f for f in (filas or {}).values() if f.get("estado") in VIGENTES and (f.get("seguido_en") or "") < hoy]
    lista.sort(key=lambda f: (f.get("estado") != "seguido", not set(f.get("familias") or []) & validas,
                              f.get("seguido_en") or "", -_suma(f, hoy, DIAS_VENTANA, 1), -_suma(f, hoy, DIAS_VENTANA, 0),
                              f["enlace"]))
    return lista


def puntaje(fila, hoy):
    """P-21.38: historial del autor en 30 días: (ofertas aptas para algún perfil, ofertas válidas)."""
    return _suma(fila, hoy, DIAS_VENTANA, 1), _suma(fila, hoy, DIAS_VENTANA, 0)


def rotar(filas, hoy, familias_validas, n, parte_mejores=0.5):
    """P-21.38: los `n` autores que se consultan hoy. Con el plan gratis caben unos 57 de hasta 300: una parte
    (`parte_mejores`, redondeada hacia arriba) son los de mejor historial (`puntaje`), todos los días; el resto ROTA
    entre los demás, el que hace más que no se consulta primero (los nunca consultados, antes que nadie). Así cada
    autor se revisa cada (vigentes − mejores) ÷ (n − mejores) días. En empate, los de las familias de quien va corto y
    los seguidos. Nunca las bajas ni los ya consultados hoy (`a_seguir`)."""
    validas = set(familias_validas or ())
    lista = a_seguir(filas, hoy, validas)
    n = max(0, int(n))
    if n >= len(lista):
        return lista
    mejores_n = min(n, math.ceil(n * max(0.0, min(1.0, float(parte_mejores)))))
    puntos = {f["enlace"]: puntaje(f, hoy) for f in lista}

    def fuera(f):  # no publica ofertas de las familias de quien va corto
        return not set(f.get("familias") or []) & validas

    def negativo(f):
        return tuple(-x for x in puntos[f["enlace"]])
    por_puntaje = sorted(lista, key=lambda f: (negativo(f), fuera(f), f.get("estado") != "seguido",
                                               f.get("seguido_en") or "", f["enlace"]))
    mejores = [f for f in por_puntaje[:mejores_n] if puntos[f["enlace"]] > (0, 0)]
    elegidos = {f["enlace"] for f in mejores}
    resto = sorted((f for f in lista if f["enlace"] not in elegidos),
                   key=lambda f: (f.get("seguido_en") or "", fuera(f), f.get("estado") != "seguido", negativo(f),
                                  f["enlace"]))
    return mejores + resto[:n - len(mejores)]


def cupo(control, cfg):
    """USD que el seguimiento puede reservar hoy como mucho: lo que queda del día (`Control.libre_hoy`) tras
    `reserva_busqueda_usd` (P-21.4: 0, los autores van primero), hasta `tope_dia_usd`."""
    libre = control.libre_hoy() - float(cfg.get("reserva_busqueda_usd", 0))
    return round(max(0.0, min(float(cfg.get("tope_dia_usd", 0.30)), libre)), 6)


def autores_que_caben(usd, posts_por_autor_dia):
    """Autores que caben en `usd`: cada uno cuesta su página (USD 0,001 si sale vacía) más sus posts esperados."""
    p = publicaciones_apify
    por_autor = p.USD_POR_CONSULTA_VACIA + p.USD_POR_POST * float(posts_por_autor_dia)
    return max(0, math.floor((float(usd) - p.USD_POR_CORRIDA) / por_autor + 1e-9))


def posts_para(usd, autores, por_autor):
    """Posts que se piden para `autores`: los más cuya reserva (`costo_posts`) cabe en `usd`, como mucho `por_autor`
    por autor. Así la reserva del seguimiento nunca pasa de su cupo."""
    p = publicaciones_apify
    maximo = p.posts_que_caben(usd, autores * por_autor, autores)
    while maximo > 1 and p.costo_posts(maximo, autores) > usd:
        maximo -= 1
    return maximo


MINIMO_USD = publicaciones_apify.costo_posts(1, 1)  # un autor con un post
INACTIVIDAD = 120  # segundos sin usar la conexión con Supabase tras los que se abre una nueva (como estado_operativo)


def _codigo(r):
    """« 23514», « PGRST204»…: el código de error de PostgREST o PostgreSQL (fijo, sin datos de las filas), o ""."""
    try:
        codigo = r.json().get("code")
    except Exception:  # noqa: BLE001 — una página de error sin JSON no tiene código
        return ""
    return f" {codigo}" if isinstance(codigo, str) and re.fullmatch(r"[A-Z0-9]{1,10}", codigo) else ""


class Registro:
    """La tabla `reclutadores` por la API REST de Supabase (credencial de servicio). Nunca imprime filas ni enlaces."""

    def __init__(self, url, clave, sesion=None):
        self.url, self.sesion = url, sesion or requests.Session()
        self.cabeceras = supabase.cabeceras(clave)
        self._ultimo_uso = None

    @classmethod
    def abrir(cls, sesion=None):
        url, clave = supabase.credenciales()
        return cls(url, clave, sesion) if url and clave else None

    def _pedir(self, metodo, ruta, **opciones):
        # Ensayo del 1 dic: el registro se lee al empezar los posts y se escribe al final (12 min después, con la
        # recuperación de P-21.17); esa conexión vieja ya no respondía. Como en `estado_operativo.Central.rpc`
        # (contrato v51): tras `INACTIVIDAD` segundos sin usarla se abre una nueva ANTES de pedir (no es un reintento).
        if self._ultimo_uso is not None and time.monotonic() - self._ultimo_uso > INACTIVIDAD:
            self.sesion.close()  # requests abre una conexión nueva en la siguiente petición
        # Sin «:» tras «registro de reclutadores»: la salud pública guarda de `error` solo lo de antes del primer «:»
        # (`estado_privado._sin_cargos`) y así el motivo (tipo de fallo o código HTTP) llega al reporte.
        try:
            r = self.sesion.request(metodo, f"{self.url}/rest/v1/{ruta}", timeout=30, **opciones)
        except requests.RequestException as e:
            raise RuntimeError(f"registro de reclutadores ({type(e).__name__})") from None
        finally:
            self._ultimo_uso = time.monotonic()
        if r.status_code == 404 or (r.status_code >= 400 and "PGRST205" in (r.text or "")[:500]):
            raise RuntimeError("falta la tabla reclutadores (SQL 025): «Preparar Supabase» la instala")
        if not 200 <= r.status_code < 300:
            raise RuntimeError(f"registro de reclutadores (HTTP {r.status_code}{_codigo(r)})")
        return r

    def leer(self, pagina=1000, maximo=20000):
        filas = {}
        for desde in range(0, maximo, pagina):
            r = self._pedir("GET", f"{TABLA}?select=*&order=enlace&limit={pagina}&offset={desde}",
                            headers=self.cabeceras)
            try:
                lote = r.json()
            except ValueError:
                raise RuntimeError("registro de reclutadores (respuesta sin datos)") from None
            if not isinstance(lote, list):
                raise RuntimeError("registro de reclutadores (respuesta inesperada)")
            filas.update({f["enlace"]: f for f in lote if isinstance(f, dict) and f.get("enlace")})
            if len(lote) < pagina:
                break
        return filas

    def borrar_vencidas(self, hoy):
        """Las filas que `vencida` daría por borradas, por fecha (la petición no lleva ningún enlace). Va DESPUÉS de
        `escribir`: así un autor que volvió a publicar hoy ya tiene su fecha nueva y no se borra."""
        for estado, dias in VENCIDAS:
            filtro = (f"estado=eq.{estado}&" if estado else "") + f"ultima_oferta=lt.{_hace(hoy, dias)}"
            self._pedir("DELETE", f"{TABLA}?{filtro}", headers=self.cabeceras)

    def escribir(self, filas):
        cabeceras = {**self.cabeceras, "Prefer": "resolution=merge-duplicates,return=minimal"}
        ahora = datetime.now(timezone.utc).isoformat(timespec="seconds")  # el default solo vale al insertar
        for inicio in range(0, len(filas), 500):
            lote = [{**{c: f.get(c) for c in CAMPOS}, "actualizado_en": ahora} for f in filas[inicio:inicio + 500]]
            self._pedir("POST", f"{TABLA}?on_conflict=enlace", json=lote, headers=cabeceras)


def familias_cortas(vacantes, entregadas, hoy, cfg_entrega, iniciales=None):
    """Familias del filtro del seguimiento, con la misma regla que `refuerzo.rescate_posts` con consultas por región
    (P-20.2): se gasta solo si alguien va bajo el umbral del rescate, y las familias son las de todos los que van
    cortos para los posts (bajo min(meta, 10)). Vacío = nadie va bajo el umbral: no se gasta."""
    from buscador import entrega
    from panel.afinidad import tope_posts
    roles = cfg_entrega["roles"]
    elegidas, _ = entrega.elegir(vacantes, entregadas, hoy, cfg_entrega, iniciales=iniciales)
    if not entrega.deficit_por_perfil(elegidas, roles, hoy):
        return set()
    cortos = entrega.deficit_por_perfil(elegidas, roles, hoy, umbral=lambda p: tope_posts(p.get("meta_diaria")))
    return {f for rol in roles for p in rol.get("_perfiles") or [] if p["id"] in cortos
            for f in (rol.get("familias") or [])[:1]}


# Lo que el seguimiento copia de las estadísticas de `buscar_posts` (solo cifras y textos fijos).
CAMPOS_BUSQUEDA = ("publicaciones", "fichas_formales", "posts", "descartadas", "error", "clave_invalida", "omitida",
                   "credito_agotado", "aviso", "usd_reservado", "usd_reportado", "posts_dataset",
                   "consultas_sin_resultados", "usd_eventos", "build_respaldo")


class Seguimiento:
    """Una corrida: lee el registro, sigue a sus autores (antes de la búsqueda de posts) y, al final, anota los autores
    de todas las ofertas válidas de la corrida. Nunca lanza: todo queda en `cifras` (la salud
    «LinkedIn (Apify) reclutadores»), con el gasto aunque algo falle después de llamar a Apify."""

    def __init__(self, cfg_apify, hoy, registro=None, sirve=None):
        self.cfg = (cfg_apify or {}).get("seguimiento") or {}
        self.hoy, self.registro = hoy, registro
        self.observador = Observador(sirve)
        self.filas, self.cifras = None, {}
        if registro is None:
            self.cifras["omitida"] = "sin registro de reclutadores (Supabase o catálogo sin activar)"
            return
        try:
            self.filas = registro.leer()
        except Exception as e:  # noqa: BLE001 — sin registro, los posts se buscan igual
            self.cifras["omitida"] = (str(e) if isinstance(e, RuntimeError)
                                      else f"registro de reclutadores: {type(e).__name__}")

    def seguir(self, vacantes, entregadas, cfg_entrega, buscar, incorporar, control, iniciales=None):
        """Sigue a los autores con el cupo del día. `buscar(enlaces, familias, empresas_pais, **opciones)` corre
        `publicaciones_apify.buscar_posts` con las `opciones` dadas (actor, build, maximo, por_consulta). Devuelve
        (vacantes, posts entregables)."""
        try:
            return self._seguir(vacantes, entregadas, cfg_entrega, buscar, incorporar, control, iniciales)
        except Exception as e:  # noqa: BLE001 — el seguimiento nunca tumba la noche
            self.cifras["error"] = type(e).__name__
            return vacantes, []

    def _omitir(self, vacantes, motivo):
        self.cifras["omitida"] = motivo
        return vacantes, []

    def _seguir(self, vacantes, entregadas, cfg_entrega, buscar, incorporar, control, iniciales):
        from buscador import contrato
        if self.filas is None:
            return vacantes, []
        if not self.cfg.get("actor"):
            return self._omitir(vacantes, "sin apify.seguimiento.actor en datos/config.yaml")
        if any(f.get("seguido_en") == self.hoy for f in self.filas.values()):
            return self._omitir(vacantes, OMITIDA_YA_HOY)  # una vez al día: `tope_dia_usd` vale por día
        usd = cupo(control, self.cfg)
        if usd < MINIMO_USD:
            return self._omitir(vacantes, OMITIDA_SIN_CUPO)
        if not a_seguir(self.filas, self.hoy, ()):
            return self._omitir(vacantes, "nadie que seguir (registro vacío o sin autores vigentes)")
        validas = familias_cortas(vacantes, entregadas, self.hoy, cfg_entrega, iniciales)
        if not validas:
            return self._omitir(vacantes, "todos los perfiles llegan al mínimo")
        n = min(autores_que_caben(usd, self.cfg.get("posts_por_autor_dia", 0.8)),
                int(self.cfg.get("autores_por_corrida", MAX_AUTORES)))
        elegidos = rotar(self.filas, self.hoy, validas, n, self.cfg.get("parte_mejores", 0.5))  # P-21.38
        por_autor = int(self.cfg.get("posts_por_autor", 5))
        # P-21.4: la corrida reserva un TOTAL de `posts_reserva_por_autor` × autores (publican 0,8 al día), no los
        # `posts_por_autor` que se le piden a Apify por autor (no es un reparto: si uno publica más, usa el margen de
        # los demás; Apify corta en lo reservado). Lo no reservado queda para las consultas por región y de cargo.
        reserva_por_autor = min(por_autor, int(self.cfg.get("posts_reserva_por_autor", por_autor)))
        # Como la reserva: la marca va antes de llamar a Apify. Si no se puede guardar, no se gasta.
        for f in elegidos:
            f["seguido_en"] = self.hoy
        self.registro.escribir(elegidos)
        self.cifras.update(autores_consultados=len(elegidos), cupo_usd=usd)
        antes = (self.observador.validas, self.observador.aptas)
        formales, posts, stats = buscar([f["enlace"] for f in elegidos], validas,
                                        publicaciones_apify.paises_por_empresa(vacantes),
                                        actor=self.cfg["actor"], build=self.cfg.get("build") or None,
                                        maximo=posts_para(usd, len(elegidos), reserva_por_autor), por_consulta=por_autor,
                                        minimo_por_consulta=0)  # cada autor es una «consulta»: no se recortan
        validas_hoy = self.observador.validas - antes[0]
        self.cifras.update({k: v for k, v in stats.items() if k in CAMPOS_BUSQUEDA},
                           ofertas_validas=validas_hoy, aptos=self.observador.aptas - antes[1],
                           # P-21.38: rendimiento por autor y cada cuántos días se revisa cada uno (solo cifras).
                           autores_vigentes=sum(1 for f in self.filas.values() if f.get("estado") in VIGENTES),
                           posts_por_autor=round(int(stats.get("publicaciones") or 0) / max(1, len(elegidos)), 2),
                           validas_por_autor=round(validas_hoy / max(1, len(elegidos)), 2))
        if formales:
            vacantes = incorporar(vacantes, formales)
        return vacantes, [p for p in posts if not contrato.entregable_post(p)]

    def guardar(self):
        """Anota los autores de las ofertas válidas de la corrida y aplica altas, bajas y borrados. Devuelve las cifras
        de la corrida (para la salud)."""
        if self.filas is not None:
            try:
                escribir, borrar, cifras = actualizar(self.filas, self.observador.autores, self.hoy,
                                                      int(self.cfg.get("autores_max", MAX_AUTORES)))
                if escribir:
                    self.registro.escribir(escribir)
                if borrar:
                    self.registro.borrar_vencidas(self.hoy)
                self.cifras.update(cifras, autores_con_ofertas_hoy=len(self.observador.autores))
            except Exception as e:  # noqa: BLE001
                self.cifras["error"] = str(e) if isinstance(e, RuntimeError) else type(e).__name__
        return dict(self.cifras)


def unir_posts(*listas):
    """Posts de varias corridas sin repetir (por id, y P-21.14 por cargo + empresa: `vacante.clave_post`)."""
    from buscador.vacante import clave_post
    salida, vistos = [], set()
    for lista in listas:
        for p in lista or []:
            claves = {p["id"], clave_post(p)} - {""}
            if not claves & vistos:
                vistos |= claves
                salida.append(p)
    return salida

"""Consultas rotativas y reparto del presupuesto entre familias, sin favorecer un país fijo."""
import hashlib
from collections import Counter, defaultdict, deque
from datetime import date, timedelta
from typing import NamedTuple

from buscador import normalizar, paises


def consultas(familia):
    salida, vistas = [], set()
    for campo in ("consultas", "exactos", "similares", "cercanos"):
        for frase in familia.get(campo, []):
            clave = normalizar.titulo_base(frase)
            if clave and clave not in vistas:
                vistas.add(clave)
                salida.append(frase)
    return salida


def rotar(frases, hoy, cantidad, desfase=0):
    if not frases:
        return []
    inicio = (date.fromisoformat(hoy).toordinal() * cantidad + desfase) % len(frases)
    return [frases[(inicio + i) % len(frases)] for i in range(min(cantidad, len(frases)))]


def clave_consulta(clave, frases):
    return clave + "#" + hashlib.sha256("|".join(frases).encode()).hexdigest()[:12]


# Contrato v37: lugares que van primero en cada familia (los de perfiles que quedaron bajo el mínimo o son nuevos).
# Lo fija el panel durante una búsqueda (`panel.ejecutor.activar`); vacío, todo sigue como antes.
_PRIMERO = {}


def configurar_primero(lugares=None):
    global _PRIMERO
    _PRIMERO = {f: set(v) for f, v in (lugares or {}).items()}


def va_primero(familia, lugar):
    """True si el lugar (o su país, antes de «:») es de un perfil que va corto en esa familia."""
    lugares = _PRIMERO.get(familia) or ()
    return bool(lugares) and (lugar in lugares or str(lugar).split(":")[0] in lugares)


# Contrato v40: cuota de búsquedas por persona. Cada persona activa (un perfil) aporta su cargo, sus lugares de búsqueda
# y un peso (meta del día, más si va corta o si sus países tienen pocas fuentes). Lo fija el panel durante una búsqueda;
# vacío, el reparto sigue como antes. `_RENDIMIENTO`: lo que trajo cada combinación en búsquedas anteriores.
_PERSONAS = []
_RENDIMIENTO = {}
CEROS_PARA_BAJAR = 3
BUSQUEDAS = Counter()  # (fuente, familia, lugar) → páginas buscadas en esta búsqueda (contrato v40)  # búsquedas seguidas sin nada útil para que una combinación pase al final de su persona


POSTS = {}  # P-21.22: perfil → {consultas, usd} de posts que fueron por esa persona en esta búsqueda


def configurar_personas(personas=None):
    global _PERSONAS
    _PERSONAS = [dict(p, lugares=set(p["lugares"])) for p in (personas or []) if p.get("peso", 0) > 0]
    BUSQUEDAS.clear()
    POSTS.clear()


def prioridades():
    """P-21.22: {perfil: prioridad} de las personas enfocadas con gravedad (`panel.gravedad`); {} fuera de ese modo."""
    if not _FALTANTES:
        return {}
    return {p["perfil"]: p["prioridad"] for p in _PERSONAS if "prioridad" in p}


def por_gravedad(claves, pais=lambda k: k):
    """P-21.22: los barridos por país (P-21.21) en la pasada enfocada van primero donde vive o busca la persona más
    grave (sus lugares «CO» o «REMOTO_CO»). Orden estable; fuera de ese modo o sin gravedad, igual."""
    prio = [(p["prioridad"], p["lugares"]) for p in _PERSONAS if "prioridad" in p] if _FALTANTES else []
    if not prio:
        return list(claves)

    def clave(k):
        codigo = pais(k)
        return -max((pr for pr, lugares in prio if codigo in lugares or "REMOTO_" + str(codigo) in lugares), default=-1)
    return sorted(claves, key=clave)


# P-21.26: profundidad por gravedad, también de noche. Cada persona puede traer su `gravedad` (0 a 1, `panel.gravedad`:
# en la pasada enfocada, la de hoy; en la Bodega, la del último día). Las fuentes con páginas o varios nombres dan más
# a las combinaciones de quien va más grave; la primera página de todas va siempre antes (nadie la pierde).
GRAVE = 0.5  # desde aquí la combinación recibe un nombre más por visita


def gravedades(combinaciones):
    """{id(combinación): la mayor gravedad de las personas a las que sirve}; {} si ninguna persona trae gravedad."""
    if not any(p.get("gravedad") for p in _PERSONAS):
        return {}
    salida = {}
    for i, lista in de_personas(combinaciones).items():
        g = float(_PERSONAS[i].get("gravedad") or 0)
        for c in lista:
            salida[id(c)] = max(g, salida.get(id(c), 0.0))
    return salida


def nombres_por_visita(base, gravedad=0.0):
    """P-21.26: nombres del cargo por visita a una combinación: `base`, y uno más si quien la necesita va grave."""
    return base + (1 if gravedad >= GRAVE else 0)


def paginas_siguientes(pendientes, pedir, seguir):
    """P-21.26: las páginas siguientes de las búsquedas que llenaron su primera página, por rondas (todas las páginas 2,
    luego las 3…) pero adelantando a quien va grave: la página p de una búsqueda con gravedad g va en la ronda
    p − round(g · (última − primera)); con g = 1 sus páginas van antes que las de nadie. `pendientes`: [(gravedad,
    primera página por pedir, última, dato)] en el orden de la noche. `pedir(dato, página)` → True si se llenó, False si
    no, None si falló; `seguir()` False corta. Devuelve cuántas páginas se leyeron."""
    import heapq
    cola = []
    for orden, (g, primera, ultima, dato) in enumerate(pendientes):
        if primera <= ultima:
            adelanto = round(max(0.0, min(1.0, g)) * (ultima - primera))
            heapq.heappush(cola, (primera - adelanto, -g, orden, primera, ultima, adelanto, dato))
    leidas = 0
    while cola and seguir():
        _, menos_g, orden, pagina, ultima, adelanto, dato = heapq.heappop(cola)
        llena = pedir(dato, pagina)
        leidas += llena is not None
        if llena and pagina < ultima:
            heapq.heappush(cola, (pagina + 1 - adelanto, menos_g, orden, pagina + 1, ultima, adelanto, dato))
    return leidas


def desfase_nombres(hoy, cantidad, k):
    """P-21.26: el desfase con que `rotar(frases, hoy, 1, desfase)` da el nombre `k` de los `cantidad` del día: los
    mismos que `rotar(frases, hoy, cantidad)`, así cada día llegan `cantidad` nombres nuevos (y no uno nuevo y uno
    repetido), cada uno con su propia clave en el estado (`clave_consulta`)."""
    return date.fromisoformat(hoy).toordinal() * (max(1, cantidad) - 1) + k


def anotar_posts(perfil, consultas, usd=0.0):
    """P-21.22: consultas de posts elegidas por esa persona y su parte estimada del crédito de Apify."""
    actual = POSTS.setdefault(str(perfil), {"consultas": 0, "usd": 0.0})
    actual["consultas"] += int(consultas)
    actual["usd"] = round(actual["usd"] + float(usd or 0), 6)


def posts_por_persona():
    return {k: dict(v) for k, v in POSTS.items()}


def familias_solo_espanol():
    """P-17.3: cargos de las personas que solo aceptan avisos en español. Sin descripción no se sabe el idioma y a
    ellas no les llega nada: sus remotas de países hispanos sin descripción se leen primero."""
    return {p["familia"] for p in _PERSONAS if set(p.get("idiomas") or ()) == {"es"}}


def remoto_solo_espanol(familia, pais):
    """P-21.25: True si alguna persona del cargo solo acepta avisos en español y acepta remoto en ese país («REMOTO_MX»
    entre sus lugares). Indeed busca para ella con todos los nombres en español del cargo (no uno por día)."""
    return any(p.get("familia") == familia and _solo_espanol(p) and f"REMOTO_{pais}" in p["lugares"] for p in _PERSONAS)


def anotar_busqueda(fuente, familia, lugar):
    BUSQUEDAS[(fuente, familia, str(lugar))] += 1


def busquedas_por_persona():
    """Contrato v40: {perfil: {fuente: páginas}} buscadas hoy para cada persona (una compartida cuenta para todas)."""
    salida = {}
    for p in _PERSONAS:
        cuenta = Counter()
        for (fuente, familia, lugar), n in BUSQUEDAS.items():
            if familia == p["familia"] and _claves_lugar(lugar) & p["lugares"]:
                cuenta[fuente] += n
        salida[p["perfil"]] = dict(cuenta)
    return salida


def configurar_rendimiento(rendimiento=None):
    global _RENDIMIENTO
    _RENDIMIENTO = dict(rendimiento or {})


def medir(estado, crudas, vacantes, hoy, dias=30):
    """Contrato v40: lo que trajo hoy cada combinación (cargo@lugar) buscada en LinkedIn o Indeed: vacantes nuevas de un
    cargo que entraron a la bodega. Cuenta las búsquedas seguidas sin nada útil (`ceros`) y olvida lo de más de 30
    días. Se guarda en `estado["rendimiento"]` y ordena la búsqueda siguiente."""
    origen = {c["enlace"]: c["_busqueda"] for c in crudas if c.get("_busqueda") and c.get("enlace")}
    utiles = Counter(origen[v["enlace"]] for v in vacantes
                     if v.get("familias") and v.get("enlace") in origen and v.get("visto_primera_vez") == hoy)
    # Solo lo buscado en ESTA búsqueda (contrato v45: una segunda del día no marca «sin nada» lo que no volvió a buscar).
    buscadas = set(origen.values()) | {f"{familia}@{lugar}" for fuente, familia, lugar in BUSQUEDAS
                                       if fuente in ("linkedin", "indeed")
                                       and (estado.get(fuente) or {}).get(f"{familia}@{lugar}") == hoy}
    rendimiento = estado.setdefault("rendimiento", {})
    for clave in buscadas:
        n = utiles.get(clave, 0)
        anterior = rendimiento.get(clave) or {}
        rendimiento[clave] = {"utiles": n, "ceros": 0 if n else anterior.get("ceros", 0) + 1, "fecha": hoy}
    limite = (date.fromisoformat(hoy) - timedelta(days=dias)).isoformat()
    for clave in [k for k, r in rendimiento.items() if (r.get("fecha") or "") < limite]:
        del rendimiento[clave]
    return rendimiento


def sirve_a_corta(v):
    """Contrato v40: True si una vacante guardada es de un cargo y un país de alguna persona que va corta (o es nueva).
    La comprobación de enlaces empieza por estas (la relectura de descripciones usa `por_necesidad`, v50)."""
    familias_v = {f.get("familia") for f in v.get("familias") or [] if isinstance(f, dict)}
    # Contrato v49: con la misma regla de países que decide la entrega (`paises.abiertos`), y de un idioma que esa
    # persona acepta cuando ya se sabe (sin descripción aún no se sabe).
    paises_v, mundial, _ = paises.abiertos(v)
    idioma = v.get("idioma") or ""
    return any(p.get("corto") and _le_sirve(p, familias_v, paises_v, mundial, idioma) for p in _PERSONAS)


def por_necesidad(vacantes, con_resto=True):
    """Contrato v50: el orden en que se releen las vacantes guardadas sin descripción. Por turnos entre las personas
    (la primera de cada una, luego la segunda…), primero quien va corta y quien tiene menos de dónde elegir, mirando su
    cargo y su ubicación (y su idioma, si ya se sabe). Después las de un cargo buscado que hoy no le sirven a nadie y,
    al final, las que no son de ningún cargo. Dentro de cada persona se conserva el orden en que llegan (lo más
    reciente primero). Antes solo se adelantaba lo de quien iba corto: el 25 nov se releyeron 100 de 1.581 en espera.
    Con `con_resto=False` (P-11.1b) solo las que le sirven a alguna persona."""
    vacantes = list(vacantes)
    datos = []
    for v in vacantes:
        abiertos, mundial, _ = paises.abiertos(v)
        datos.append((v, {f.get("familia") for f in v.get("familias") or [] if isinstance(f, dict)}, abiertos, mundial,
                      v.get("idioma") or ""))
    colas = []
    for p in _PERSONAS:
        suyas = [v for v, fams, abiertos, mundial, idioma in datos if _le_sirve(p, fams, abiertos, mundial, idioma)]
        if suyas:
            colas.append((not p.get("corto"), len(suyas), suyas))
    colas.sort(key=lambda c: c[:2])
    salida, vistas = [], set()
    for i in range(max((len(c[2]) for c in colas), default=0)):
        for _, _, suyas in colas:
            if i < len(suyas) and id(suyas[i]) not in vistas:
                vistas.add(id(suyas[i]))
                salida.append(suyas[i])
    if not con_resto:
        return salida
    resto = [v for v in vacantes if id(v) not in vistas]
    resto.sort(key=lambda v: not v.get("familias"))  # estable
    return salida + resto


# Contrato v47 («Buscar ahora» para quien falta, decisión de Oscar del 18 nov): búsqueda corta y sin repetir. Solo
# las combinaciones de quienes faltan (sin el resto) y, si una ya se buscó hoy con los mismos términos, los términos
# siguientes del cargo o la página siguiente. Si cambian las condiciones del perfil, cambian las claves y se busca.
_FALTANTES = False
PAGINAS = "~paginas"  # {clave con términos: {fecha, pagina, agotada, dias}} en el estado de la fuente
TOPE_PAGINAS_DIA = 10


class Busqueda(NamedTuple):
    """Una búsqueda por hacer en una fuente: términos, sus claves en el estado, desde qué página y cuántos días."""
    terminos: list
    clave: str           # cargo@lugar
    clave_terminos: str  # cargo@lugar#huella de los términos
    desde: int           # primera página por leer (0 = la primera)
    dias: int


def configurar_faltantes(activo=False):
    global _FALTANTES
    _FALTANTES = bool(activo)


def modo_faltantes():
    return _FALTANTES


def perfiles_enfocados():
    """P-21.10: ids de las personas para las que busca «Buscar ahora» (modo faltantes), o None fuera de ese modo. El
    rescate con Apify y los posts de esa pasada gastan solo en ellas."""
    return {p["perfil"] for p in _PERSONAS} if _FALTANTES else None


# P-21.10: en «Buscar ahora» el reparto da hasta 3 vueltas a las combinaciones de quienes faltan (en cada una,
# `siguiente_busqueda` toma otros nombres o la página siguiente; si no queda nada nuevo, la salta). El tiempo que antes
# iba a otros cargos se usa en más profundidad para ellos, con el mismo presupuesto y tope de minutos por fuente.
VUELTAS_FALTANTES = 3


def siguiente_busqueda(consultas, hoy, cantidad, clave, estado, desfase=0, max_dias=30, paginada=True):
    """La próxima `Busqueda` de esa combinación, o None si no queda nada nuevo por buscar hoy ahí.
    Fuera del modo faltantes, la de siempre: la rotación del día desde la primera página.
    En modo faltantes (contrato v47): la primera rotación de términos que no se buscó hoy ahí; si ya se buscaron todas
    y la fuente tiene páginas, la del día desde la página donde quedó y con los mismos días (si no se agotó ni pasó
    del tope del día). Los días: completos si nunca se buscó o la última vez no trajo nada (`dias_busqueda`)."""
    terminos = rotar(consultas, hoy, cantidad, desfase=desfase)
    if not terminos:
        return None

    def nueva(t, desde=0, dias=None):
        ck = clave_consulta(clave, t)
        return Busqueda(t, clave, ck, desde, dias or dias_busqueda(clave, estado.get(ck), hoy, max_dias))
    if not _FALTANTES:
        return nueva(terminos)
    for k in range(max(1, -(-len(consultas) // max(1, cantidad)))):
        otra = rotar(consultas, hoy, cantidad, desfase=desfase + k * cantidad)
        if estado.get(clave_consulta(clave, otra)) != hoy:
            return nueva(otra)
    if not paginada:
        return None
    for k in range(max(1, -(-len(consultas) // max(1, cantidad)))):  # la primera vuelta con páginas por leer
        otra = rotar(consultas, hoy, cantidad, desfase=desfase + k * cantidad)
        pagina = (estado.get(PAGINAS) or {}).get(clave_consulta(clave, otra)) or {}
        if pagina.get("fecha") == hoy and not pagina.get("agotada") and pagina.get("pagina", 0) < TOPE_PAGINAS_DIA:
            return nueva(otra, pagina["pagina"], pagina.get("dias"))
    return None  # sin saber dónde quedó (o ya no hay más páginas), no se repite


def anotar_hecha(estado, busqueda, hoy):
    estado[busqueda.clave] = hoy
    estado[busqueda.clave_terminos] = hoy


def anotar_paginas(estado, busqueda, hoy, siguiente, agotada):
    """Hasta dónde se leyó hoy esa búsqueda y con cuántos días (solo se guardan las de hoy)."""
    paginas = {k: v for k, v in (estado.get(PAGINAS) or {}).items() if isinstance(v, dict) and v.get("fecha") == hoy}
    previa = paginas.get(busqueda.clave_terminos) or {}
    paginas[busqueda.clave_terminos] = {"fecha": hoy, "pagina": max(previa.get("pagina", 0), siguiente),
                                        "agotada": bool(agotada or previa.get("agotada")),
                                        "dias": previa.get("dias") or busqueda.dias}
    estado[PAGINAS] = paginas


def dias_busqueda(clave, ultima, hoy, max_dias):
    """Días hacia atrás que pide una búsqueda. Repetida, solo lo publicado desde la vez anterior; pero si esa vez no dejó
    nada útil (`ceros`), los `max_dias` completos: lo que trajo pudo perderse (17 nov, caso Danna: la limpieza
    archivaba lo de fuera de LATAM y, al repetir, Chicago solo pedía el último día)."""
    if not ultima or (_RENDIMIENTO.get(clave) or {}).get("ceros"):
        return max_dias
    from datetime import datetime
    return min(max_dias, max(1, (datetime.fromisoformat(hoy) - datetime.fromisoformat(ultima)).days + 1))


def titulos_del_cargo(mapa):
    """Función `es_del_cargo(título, familia)` para decidir a qué avisos se les lee la ficha: los que clasifican en
    un cargo buscado. En una búsqueda profunda el cargo puede no estar en el mapa: ahí vale el título que contiene uno
    de los nombres con que se buscó (los títulos de otros cargos del mapa no le sirven a esa búsqueda)."""
    from buscador import familias
    nombres = {f["id"]: [n for n in map(normalizar.titulo_base, consultas(f)) if n] for f in mapa}
    fuera_del_mapa = {fid for fid, lista in nombres.items() if lista and not familias.clasificar(lista[0])}

    def es_del_cargo(titulo, familia):
        if familia in fuera_del_mapa:
            base = normalizar.titulo_base(titulo)
            return any(normalizar.contiene_frase(base, n) for n in nombres[familia])
        return bool(familias.clasificar(titulo))

    def familia_de(titulo):
        """P-21.21: un cargo del mapa al que pertenece el título según `es_del_cargo`, o None. Si el cargo que lo
        clasifica está en el mapa, ese; si no (clasifica en otro cargo y el mapa es del panel), el primero del mapa para
        el que `es_del_cargo` es cierto, igual que la lectura de fichas. Clasifica el título una sola vez."""
        clasificado = base = None
        for fid in nombres:
            if fid in fuera_del_mapa:
                base = normalizar.titulo_base(titulo) if base is None else base
                if any(normalizar.contiene_frase(base, n) for n in nombres[fid]):
                    return fid
            else:
                if clasificado is None:
                    clasificado = [c["familia"] for c in familias.clasificar(titulo)]
                if clasificado:
                    return next((c for c in clasificado if c in nombres and c not in fuera_del_mapa), fid)
        return None
    es_del_cargo.familia_de = familia_de
    return es_del_cargo


def es_espanol(lugar):
    """True si la combinación es la de los títulos en español («CO:ES», «REMOTO_CO:ES», «GLOBAL:ES», «CO:ES:REMOTO»).
    «ES» y «ES:REMOTO» son España con los nombres generales."""
    return ":ES" in str(lugar)


def _le_sirve(persona, familias_v, abiertos, mundial, idioma):
    """Una vacante (sus cargos, sus países abiertos y su idioma, si ya se sabe) es del cargo y de un lugar de la persona."""
    return persona["familia"] in familias_v and bool(mundial or abiertos & persona["lugares"]) \
        and (not idioma or idioma in persona.get("idiomas", ("es", "en")))


def _claves_lugar(lugar):
    """«CO:REMOTO», «REMOTO_CO:ES», «CIUDAD_BOGOTA» → el lugar, sin sufijo y su país, para casarlo con una persona."""
    base = str(lugar).split(":")[0]
    claves = {str(lugar), base}
    if base.startswith("REMOTO_") and len(base) == 9:
        claves.add(base[7:])
    return claves


def titulos_sitemap(familia):
    """Los títulos con que Torre, Hireline y Magneto reconocen el cargo en sus direcciones: todos (inglés y español).
    P-21.11: en «Buscar ahora» (modo faltantes), si todas las personas enfocadas del cargo solo aceptan avisos en
    español, se AÑADEN los hermanos en español del mapa (`similares_es`) sin quitar los títulos en inglés: en LATAM
    muchos avisos en español usan títulos en inglés («Product Designer») y el idioma lo decide el texto del aviso."""
    todos = [*consultas(familia), *(familia.get("consultas_es") or [])]
    if not _FALTANTES:
        return todos
    personas = [p for p in _PERSONAS if p.get("familia") == familia.get("id")]
    if personas and all(_solo_espanol(p) for p in personas):
        vistos = {normalizar.titulo_base(x) for x in todos}
        return todos + [x for x in familia.get("similares_es") or [] if normalizar.titulo_base(x) not in vistos]
    return todos


def _solo_espanol(persona):
    return set(persona.get("idiomas") or ("es", "en")) == {"es"}


def _mundial(lugar):
    """«GLOBAL», «REMOTO_MUNDO» o «MUNDO» (con o sin sufijo): no es un lugar propio de ninguna persona."""
    base = str(lugar).split(":")[0]
    return base == "GLOBAL" or "MUNDO" in base


def _en_espanol(combinacion, titulos_es):
    """La combinación busca con nombres en español: su lugar lo dice («CO:ES») o todos sus nombres son los en español
    del cargo (Elempleo e InfoJobs usan «CO»/«ES» cuando el cargo solo tiene nombres en español)."""
    nombres = combinacion[1] if len(combinacion) > 1 and isinstance(combinacion[1], (list, tuple)) else ()
    return es_espanol(combinacion[2]) or bool(nombres) and set(nombres) <= titulos_es.get(combinacion[0], set())


def de_personas(combinaciones):
    """Contrato v40: {índice de persona: [combinaciones]} de las que le sirven a cada persona.
    P-21.10/P-21.11: en «Buscar ahora» (modo faltantes), quien solo acepta avisos en español tiene sus búsquedas en
    español y también las de nombres en inglés, pero estas SOLO en sus lugares (sus países, ciudades y regiones; nunca
    «GLOBAL» ni el remoto mundial): en LATAM muchos avisos en español usan títulos en inglés y el idioma lo decide el
    texto del aviso."""
    titulos_es = {}
    if _FALTANTES:
        from buscador import familias
        titulos_es = {f["id"]: set(f.get("consultas_es") or ()) for f in familias.mapa()}
    salida = {}
    for i, persona in enumerate(_PERSONAS):
        # «GLOBAL» (Get on Board: todo LATAM y remoto) sirve a cualquier persona del cargo.
        # Contrato v50: una búsqueda con nombres en español («CO:ES») no es turno de quien no acepta avisos en español.
        idiomas = set(persona.get("idiomas", ("es", "en")))
        acepta_es, solo_es = "es" in idiomas, _FALTANTES and idiomas == {"es"}
        salida[i] = [c for c in combinaciones if c[0] == persona["familia"]
                     and (acepta_es or not es_espanol(c[2]))
                     and (not solo_es or _en_espanol(c, titulos_es) or not _mundial(c[2]))
                     and (str(c[2]).startswith("GLOBAL") or _claves_lugar(c[2]) & persona["lugares"])]
    return salida


def _por_personas(combinaciones, estado, hoy, prioritarias):
    """Turnos ponderados entre personas: en cada turno avanza la persona con menos búsquedas para su peso, y toma su
    combinación menos reciente que aún no se haya tomado. Una búsqueda compartida sirve a todas sus personas y cuenta
    como turno para cada una: así nadie acapara y quien no comparte lugares (p. ej. Emiratos) recibe su parte.
    Lo que no es de ninguna persona sigue después con el reparto anterior."""
    def azar(clave):
        return hashlib.sha256(f"{hoy}|{clave}".encode()).hexdigest()

    def orden(c):
        clave = f"{c[0]}@{c[2]}"
        baja = (_RENDIMIENTO.get(clave) or {}).get("ceros", 0) >= CEROS_PARA_BAJAR
        return (baja, not va_primero(c[0], c[2]), estado.get(clave, ""), 0 if "REMOTO" in str(c[2]) else 1, azar(c[2]))

    suyas = de_personas(combinaciones)
    sirve = defaultdict(list)  # combinación → personas a las que sirve
    for i, lista in suyas.items():
        for c in lista:
            sirve[id(c)].append(i)
    def cola(i, lista):
        # Primero sus lugares principales (donde vive y sus regiones), después el resto por antigüedad.
        principales = set(_PERSONAS[i].get("principales") or ())
        return deque(sorted(lista, key=lambda c: (not (_claves_lugar(c[2]) & principales), orden(c))))

    colas = {i: cola(i, lista) for i, lista in suyas.items() if lista}
    pase = {i: 0.0 for i in colas}
    tomadas, salida = set(), []
    while colas:
        i = min(colas, key=lambda k: (pase[k], -_PERSONAS[k]["peso"], k))
        while colas[i] and id(colas[i][0]) in tomadas:
            colas[i].popleft()
        if not colas[i]:
            del colas[i]
            continue
        c = colas[i].popleft()
        tomadas.add(id(c))
        salida.append(c)
        for j in sirve[id(c)]:  # una búsqueda compartida es un turno para cada persona a la que sirve
            if j in pase:
                pase[j] += 1 / _PERSONAS[j]["peso"]
    if _FALTANTES:  # contrato v47: solo lo de quienes faltan; P-21.10: con más vueltas (`VUELTAS_FALTANTES`)
        return _con_vueltas(salida, sirve)
    resto = [c for c in combinaciones if id(c) not in tomadas]
    return salida + (_repartir_familias(resto, estado, hoy, prioritarias) if resto else [])


def _con_vueltas(salida, sirve):
    """P-21.10: cada combinación de quienes faltan vuelve hasta `VUELTAS_FALTANTES` veces. P-21.22: cuántas, según la
    persona más grave a la que sirve (`vueltas` de su gravedad: 3 en 0, 1 en su umbral); sin gravedad, todas. Cada
    vuelta conserva el orden de turnos (la más grave primero), así quien ya tiene algunas busca después y menos, pero
    nunca queda fuera de la primera vuelta."""
    def vueltas(c):
        return max((_PERSONAS[j].get("vueltas", VUELTAS_FALTANTES) for j in sirve[id(c)]), default=VUELTAS_FALTANTES)
    cuantas = {id(c): min(VUELTAS_FALTANTES, max(1, vueltas(c))) for c in salida}
    return [c for k in range(VUELTAS_FALTANTES) for c in salida if cuantas[id(c)] > k]


def repartir(combinaciones, estado, hoy, prioritarias=()):
    """Contrato v40: con personas configuradas (modo panel), turnos ponderados por persona (`_por_personas`).
    Sin ellas, una consulta por familia en cada vuelta (`_repartir_familias`). En modo faltantes sin personas (v47)
    no hay nada que buscar: nunca se busca para todos."""
    if _FALTANTES and not _PERSONAS:
        return []
    if _PERSONAS:
        return _por_personas(list(combinaciones), estado, hoy, prioritarias)
    return _repartir_familias(combinaciones, estado, hoy, prioritarias)


def _repartir_familias(combinaciones, estado, hoy, prioritarias=()):
    """Una consulta por familia en cada vuelta; las menos recientes primero dentro de cada familia.

    En empates, remotas primero y desempate diario estable: ningún país queda siempre al final.
    Cuatro turnos de entrega por uno del resto evitan que otros cargos queden sin presupuesto.
    No supone cobertura completa por noche.
    """
    grupos = defaultdict(list)
    prioritarias = set(prioritarias)
    for c in combinaciones:
        grupos[c[0]].append(c)

    def azar(clave):
        return hashlib.sha256(f"{hoy}|{clave}".encode()).hexdigest()

    for familia, lista in grupos.items():
        lista.sort(key=lambda c: (not va_primero(c[0], c[2]), estado.get(f"{c[0]}@{c[2]}", ""),
                                  0 if "REMOTO" in c[2] else 1, azar(c[2])))
        grupos[familia] = deque(lista)
    tandas = []
    for prioritario in (True, False):
        ids = sorted((f for f in grupos if (f in prioritarias) == prioritario), key=azar)
        tanda = deque()
        while any(grupos[f] for f in ids):
            for f in ids:
                if grupos[f]:
                    tanda.append(grupos[f].popleft())
        tandas.append(tanda)
    salida = []
    principales, otras = tandas
    while principales or otras:
        for _ in range(4):
            if principales:
                salida.append(principales.popleft())
        if otras:
            salida.append(otras.popleft())
    return salida

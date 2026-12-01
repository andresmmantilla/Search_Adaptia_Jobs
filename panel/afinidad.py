"""Filtros verificables por perfil. No infiere compatibilidad con un CV ni llama a una IA."""
from collections import Counter
from functools import lru_cache
import re
from datetime import date

from buscador import contrato, enlaces, normalizar, paises, tasas, tiempos
from panel.modelos import Perfil, horas_de_zona, pais_de_ciudad

NIVELES = ["A1", "A2", "B1", "B2", "C1", "C2", "native"]
CAMPOS_FILTRO = ("id", "titulo", "paises", "confianza_pais", "modalidad", "idioma", "publicada_en",
                 "fecha_publicacion", "fecha_estimada", "ids_agrupados", "salario", "paises_mundo", "alcance_mundial",
                 "zona_utc", "ubicacion", "nota_pais", "franja_utc")


def ligera(datos, descripcion=None):
    """Solo lo que usan los filtros, con experiencia e inglés ya interpretados por las mismas funciones del motor.
    Permite estimar sobre miles de vacantes sin conservar descripciones ni enlaces. Los años mínimos no dependen del
    texto; el inglés exigido viene calculado en el catálogo (contrato v7). Si falta y no hay descripción, se usa el
    nivel guardado tratándolo como obligatorio: la estimación puede quedar corta, nunca inflada."""
    v = {k: datos.get(k) for k in CAMPOS_FILTRO}
    # Contrato v37: el estado del enlace, para contar «listas» en la cobertura (no interviene en `evaluar`).
    estado = datos.get("verificacion")
    v["_verificacion"] = estado.get("estado", "") if isinstance(estado, dict) else (estado or "")
    v["_anos_minimos"] = contrato.anos_minimos(datos.get("anos_min"))
    if descripcion is None and datos.get("requisito_ingles") is not None:
        v["_requisito_ingles"] = datos["requisito_ingles"]
    else:
        v["_requisito_ingles"] = contrato.requisitos_idioma(descripcion or "", datos.get("ingles", ""))
    return v


def _config_yaml():
    """`datos/config.yaml` como dict; vacío si no se puede leer (entonces se usan los valores del contrato)."""
    try:
        import yaml
        from pathlib import Path
        ruta = Path(__file__).resolve().parent.parent / "datos" / "config.yaml"
        datos = yaml.safe_load(ruta.read_text(encoding="utf-8"))
        return datos if isinstance(datos, dict) else {}
    except Exception:  # noqa: BLE001 — sin config se usan los valores del contrato
        return {}


# Contrato v27: regla del sistema (no del perfil): nunca se entrega una vacante publicada hace más de 30 días.
def _dias_maximos():
    try:
        return int(_config_yaml().get("dias_maximos", 30))
    except (TypeError, ValueError):
        return 30


ANTIGUEDAD_SISTEMA = _dias_maximos()  # el mismo límite que usa la captura (`datos/config.yaml`)


def _umbrales_cobertura():
    """P-11.3 (decisión de Oscar, 28 nov): dos cifras separadas en `datos/config.yaml` → `cobertura`.
    - aviso_bajo (10, la meta): desde cuántas vacantes al día el operador deja de ver a la persona como «va corta»
      (cobertura por persona, huecos por país, aviso al guardar, «Cobertura limitada», resumen del panel).
    - rescate_bajo (10 desde la P-20.5; antes 5): bajo esta cifra (o la meta, si es menor) se gasta el rescate
      (refuerzo gratuito, Apify y posts de LinkedIn): `umbral_rescate`.
    Un valor que falta o no es un entero positivo vuelve al del contrato, sin mover la otra cifra. Sin archivo (o con
    un valor inválido) el rescate vuelve a 5, el valor por defecto: nada gasta más que antes."""
    datos = _config_yaml().get("cobertura") or {}
    salida = []
    for clave, defecto in (("aviso_bajo", 10), ("rescate_bajo", 5)):
        valor = datos.get(clave, defecto) if isinstance(datos, dict) else defecto
        salida.append(valor if isinstance(valor, int) and not isinstance(valor, bool) and valor > 0 else defecto)
    return tuple(salida)


def _comunidad_bajo():
    """P-20.5: `cobertura.comunidad_bajo` (5) = desde cuántas vacantes la Comunidad deja de «ir corta» para las
    prioridades (opción A de Oscar, 29 nov). Antes era la misma cifra que el rescate; se separa para que subir el
    rescate a 10 no le dé a la Comunidad prioridad frente a los clientes. Lo inválido vuelve a 5."""
    datos = _config_yaml().get("cobertura") or {}
    valor = datos.get("comunidad_bajo", 5) if isinstance(datos, dict) else 5
    return valor if isinstance(valor, int) and not isinstance(valor, bool) and valor > 0 else 5


AVISO_BAJO, RESCATE_BAJO = _umbrales_cobertura()
COMUNIDAD_BAJO = _comunidad_bajo()


def umbral_rescate(perfil, comunidad=False):
    """P-20.5 (Oscar, 30 nov): bajo cuántas vacantes del día una persona de un cliente real recibe el rescate
    (refuerzo gratuito, Apify, posts y seguimiento de reclutadores) = min(su meta, `RESCATE_BAJO`), nunca menos que
    `MINIMO_POR_PERFIL` (5). Con `rescate_bajo: 5` da 5 a todos, como antes; con 10, también entra quien recibe 5–9 sin
    llegar a su meta, pero no quien ya llegó a una meta propia menor (no se paga lo que no se puede entregar). Solo
    decide a quién se busca más: no relaja cargo, lugar, idioma, contacto ni fecha. Sin meta, 5, igual que `tope_posts`
    (no se paga más de lo que los posts pueden completar). La Comunidad (`comunidad=True`) sigue en 5: su selección
    y sus posts solo la completan hasta el mínimo, así que más rescate sería pagar lo que no se le asigna. `perfil`:
    un `Perfil` o su dict."""
    if comunidad:
        return MINIMO_POR_PERFIL
    meta = perfil.get("meta_diaria") if isinstance(perfil, dict) else getattr(perfil, "meta_diaria", None)
    return _hasta_meta(meta, RESCATE_BAJO)


def umbrales_rescate(roles):
    """{perfil_id: `umbral_rescate`} de los `roles` de la entrega (la Comunidad, por `rol["_comunidad"]`, en 5)."""
    comunidad = {p["id"] for rol in roles for p in rol.get("_comunidad") or []}
    return {p["id"]: umbral_rescate(p, p["id"] in comunidad) for rol in roles for p in rol.get("_perfiles") or []}


def umbral_aviso(perfil, comunidad=False):
    """P-11.3b (decisión de Oscar, 28 nov): desde cuántas vacantes al día esta persona deja de «ir corta» =
    min(su meta, `AVISO_BAJO`). Quien tiene una meta propia menor que 10 cumple al llegar a su meta. La Comunidad
    (`comunidad=True`; opción A de Oscar, 29 nov) usa min(su meta, `COMUNIDAD_BAJO`) (5): recibe lo que sobra y no compite por
    prioridad con los clientes que van cortos. Lo usan los avisos de cobertura y las PRIORIDADES (orden de comprobación
    de enlaces, doble turno y lugares primero, «Por confirmar»): solo cambia el orden. Lo que relaja requisitos o
    cuesta dinero sigue en `MINIMO_POR_PERFIL` / `umbral_rescate`. `perfil`: un `Perfil` o su dict; sin meta, el umbral
    de aviso."""
    meta = perfil.get("meta_diaria") if isinstance(perfil, dict) else getattr(perfil, "meta_diaria", None)
    try:
        meta = int(meta or 0)
    except (TypeError, ValueError):
        meta = 0
    tope = COMUNIDAD_BAJO if comunidad else AVISO_BAJO  # Comunidad: min(meta, 5), así cumple también con meta menor
    return min(meta, tope) if meta > 0 else tope


def umbrales_aviso(cfg):
    """{perfil.id: `umbral_aviso`} de una configuración validada (la Comunidad, con el suyo)."""
    comunidades = {c.id for c in cfg.clientes if c.comunidad}
    return {p.id: umbral_aviso(p, p.cliente_id in comunidades) for p in cfg.perfiles}


AVISO_RESTRICCION = {"salario menor al aceptado": "Salario menor al que pide",
                     "menciona algo que el perfil no acepta": "Menciona algo que no acepta",
                     "tipo de contrato no aceptado": "Tipo de contrato que no acepta"}


def _cifras_posts():
    """P-20.2 (Oscar, 29 nov: subir ya lo que aportan los posts): (`cobertura.posts_hasta`, `cobertura.posts_sin_confirmar`)
    de datos/config.yaml = hasta cuántas vacantes completan los posts a una persona (min(su meta, esta cifra), nunca
    menos de 5; antes, 5) y cuántos posts que entran solo por lo que no dicen puede recibir al día (antes, 2; P-20.7). Un
    valor que falta o no es un entero positivo vuelve al del contrato."""
    datos = _config_yaml().get("cobertura") or {}
    salida = []
    for clave, defecto in (("posts_hasta", 10), ("posts_sin_confirmar", 4)):
        valor = datos.get(clave, defecto) if isinstance(datos, dict) else defecto
        salida.append(valor if isinstance(valor, int) and not isinstance(valor, bool) and valor > 0 else defecto)
    return tuple(salida)


POSTS_HASTA, TOPE_POSTS_SIN_CONFIRMAR = _cifras_posts()
ETIQUETA_POST_UBICACION = {"deducida": "Post · ubicación deducida", "sin_confirmar": "Post · ubicación sin confirmar"}


def post_ubicacion(v):
    """'sin_confirmar', 'deducida' o '' según lo que se sabe de la ubicación de un post (contrato v28)."""
    if v.get("tipo") != "post":
        return ""
    if v.get("ubicacion_sin_confirmar") and v.get("confianza_pais") not in {"alta", "media"}:
        return "sin_confirmar"
    return "deducida" if v.get("ubicacion_deducida") else ""


# P-20.7 (decisión de Oscar, 30 nov: «los posts probablemente no tengan toda la información, hay que flexibilizarlos
# frente a los requerimientos del perfil»). Reemplaza la tolerancia de v28/v49/P-16.2 (antes solo el país y la
# modalidad de un post deducido o sin confirmar). Lo que el post NO dice es «sin dato»; lo que SÍ dice descarta solo
# si también descarta una vacante normal (nunca más estricto); el cargo, el contacto y la fecha no se relajan.
MOTIVO_PAIS_SIN_CONFIRMAR = "país sin elegibilidad confirmada"
MOTIVO_IDIOMA = "idioma del aviso diferente"
MOTIVO_SIN_CIUDAD = "falta la ciudad en el perfil"
MOTIVO_OTRO_PAIS = "oficina en otro país"
MOTIVO_CIUDAD_SIN_CONFIRMAR = "oficina sin ciudad confirmada"
MOTIVO_SIN_DATO = {MOTIVO_PAIS_SIN_CONFIRMAR: "país", MOTIVO_CIUDAD_SIN_CONFIRMAR: "ciudad", MOTIVO_IDIOMA: "idioma"}
DATOS_POST = ("país", "modalidad", "ciudad", "idioma", "experiencia", "inglés", "salario", "contrato")
PREFIJO_SIN_DATO = "Post · sin confirmar: no dice "
MOTIVO_EXPERIENCIA_MAYOR = "pide más experiencia que la del perfil"


def modalidad_del_post(v):
    """La modalidad que el post dice ('' si no dice ninguna: la presencial por defecto de la etiqueta no cuenta)."""
    if v.get("modalidad") == "remoto":
        return "remoto"
    return paises.modalidad_dicha(v.get("titulo") or "", v.get("ubicacion") or "", v.get("_descripcion") or "",
                                  post=True)


def _modos_a_probar(v):
    """Si el post no dice la modalidad, se prueba cada una (primero remoto). P-16.2: si tampoco dice dónde es («sin
    confirmar»), solo remoto: una oficina sin país ni ciudad no le sirve a quien solo acepta oficina."""
    dicha = modalidad_del_post(v)
    if dicha:
        return [dicha], False
    return (["remoto"] if post_ubicacion(v) == "sin_confirmar" else ["remoto", "hibrido", "presencial"]), True


def _sin_dato(motivo, v, modo):
    """El dato que falta si `motivo` solo dice que el post no lo trae; '' si el post dice algo que no encaja."""
    dato = MOTIVO_SIN_DATO.get(motivo, "")
    if dato == "país":
        # Una franja horaria o un lugar dudoso dicen algo: no se perdonan. Una oficina sin país tampoco (P-16.2).
        dice_algo = v.get("franja_utc") or v.get("zona_utc")
        return dato if post_ubicacion(v) and modo == "remoto" and not dice_algo else ""
    if dato == "idioma":
        return dato if not v.get("idioma") else ""  # otro idioma dicho, no
    return dato


def _experiencia_de_mas(r, v, p):
    """Un post que pide más años que el máximo del perfil queda apto y va detrás (como en una vacante normal, §5),
    también para quien tiene 2 años o menos, a quien `evaluar` no mira la experiencia (junior abierto, v22)."""
    minimo = v["_anos_minimos"] if "_anos_minimos" in v else contrato.anos_minimos(v.get("anos_min"))
    if (minimo in ("", None) or p.experiencia_max is None or minimo <= p.experiencia_max
            or "experiencia fuera del rango" in r["incumple"]):
        return r
    return dict(r, incumple=[*r["incumple"], MOTIVO_EXPERIENCIA_MAYOR],
                avisos=[*r["avisos"], f"Pide {minimo} año{'s' if minimo != 1 else ''} de experiencia"])


def _faltan_del_perfil(v, p):
    """Requisitos del perfil que dependen de un dato que el post no trae (solo si el perfil no acepta «sin dato»)."""
    faltan = []
    minimo = v["_anos_minimos"] if "_anos_minimos" in v else contrato.anos_minimos(v.get("anos_min"))
    junior_abierto = p.experiencia_anos is not None and p.experiencia_anos <= 2
    if ((p.experiencia_min is not None or p.experiencia_max is not None) and not junior_abierto
            and minimo in ("", None) and not p.aceptar_experiencia_sin_dato):
        faltan.append("experiencia")
    if p.ingles_maximo != "sin_filtro" and not p.aceptar_ingles_sin_dato:
        requisito = v["_requisito_ingles"] if "_requisito_ingles" in v else contrato.requisitos_idioma(
            v.get("_descripcion", ""), v.get("ingles", ""))
        partes = requisito.split(":")
        if (partes[1] if len(partes) > 1 else "") not in NIVELES:
            faltan.append("inglés")
    titulo, descripcion = v.get("titulo") or "", v.get("_descripcion") or ""
    if any(r.tipo == "salario_minimo" for r in p.restricciones):
        _, minimo_s, maximo_s, moneda, periodo = contrato.salario(v.get("salario"), descripcion)
        if (maximo_s if maximo_s != "" else minimo_s) == "" or not moneda or not periodo:
            faltan.append("salario")
    if any(r.tipo == "contrato" for r in p.restricciones) and not contrato.tipo_contrato(titulo, descripcion):
        faltan.append("contrato")
    return faltan


def evaluar_post(v, perfil, hoy=None):
    """P-20.7: como `evaluar`, pero lo que el post no dice se trata como «sin dato». Un post nunca es más estricto
    que una vacante normal: descarta solo lo que también la descarta (otra modalidad, país, ciudad o idioma dichos,
    la fecha); años, nivel, inglés, salario, palabras y contrato solo ordenan (§5). Devuelve además `faltan` (los datos que no dice, en el orden de `DATOS_POST`) y `tolerada`: la
    regla de cualquier vacante lo descartaba y se admite solo por lo que no dice (país, modalidad, ciudad o idioma).
    Solo esos cuentan para el tope diario de `cobertura.posts_sin_confirmar`: la experiencia, el inglés, el
    salario y el contrato no informados nunca descartaron (§5), así que solo se marcan."""
    p = perfil if isinstance(perfil, Perfil) else Perfil.model_validate(perfil)
    base = evaluar(v, p, hoy)
    modos, sin_modalidad = _modos_a_probar(v)
    # `lugar` solo devuelve los motivos de la primera fila: con varias filas (v30), cada una se prueba sola, para que
    # lo que solo falta en otra fila no quede tapado por la primera.
    filas = [p] if len(p.filas) < 2 else [p.model_copy(update={"ubicaciones": [f]}) for f in p.filas]
    elegido = None
    for modo in modos:
        for pf in filas:
            r = base if modo == v.get("modalidad") and pf is p else evaluar(dict(v, modalidad=modo), pf, hoy)
            datos = [_sin_dato(m, v, modo) for m in r["motivos"]]
            if all(datos):
                datos = (["modalidad"] if sin_modalidad else []) + datos
                if elegido is None or len(datos) < len(elegido[1]):
                    elegido = (r, datos)
    if elegido is None:  # lo que dice no encaja: los motivos de la regla de siempre
        return dict(base, tolerada=False, faltan=[], motivos_base=base["motivos"])
    r, faltan = elegido
    r = _experiencia_de_mas(r, v, p)  # lo que en una vacante normal solo ordena, en un post también (Oscar, 30 nov)
    faltan_lugar = faltan  # país, modalidad, ciudad, idioma: lo que la regla de cualquier vacante descartaba
    tolerada = not base["compatible"] and bool(faltan_lugar)
    faltan = [d for d in DATOS_POST if d in {*faltan_lugar, *_faltan_del_perfil(v, p)}]
    pruebas, avisos = list(r["pruebas"]), list(r["avisos"])
    if tolerada and post_ubicacion(v):
        pruebas.append(ETIQUETA_POST_UBICACION[post_ubicacion(v)])
    if faltan:
        pruebas.append(PREFIJO_SIN_DATO + ", ".join(faltan))
        avisos.append("No dice: " + ", ".join(faltan))
    return dict(r, compatible=True, motivos=[], pruebas=pruebas, avisos=avisos, tolerada=tolerada, faltan=faltan,
                motivos_base=base["motivos"])


def medir_posts(posts, roles):
    """P-20.7 (solo cifras, para la salud): cada par post–persona del cargo que el post nombra (`titulo_del_cargo`)
    se evalúa con la regla de cualquier vacante (`antes`) y con la de los posts (`despues`). Cuenta cada motivo de
    descarte, los aptos y, de los aptos, cuántos van «sin confirmar» y por qué dato. `roles`: los de
    `entrega.config()` (con `_perfiles`, `_cargo` y `_hoy`); la Comunidad no cuenta."""
    antes, despues, por_dato = Counter(), Counter(), Counter()
    pares = aptos_antes = aptos = sin_confirmar = 0
    perfiles = {}
    for post in posts or ():
        for rol in roles or ():
            if not rol.get("_perfiles") or not titulo_del_cargo(post, rol.get("_cargo") or {}):
                continue
            for datos in rol["_perfiles"]:
                clave = str(datos.get("id") or id(datos))
                p = perfiles.get(clave) or perfiles.setdefault(clave, Perfil.model_validate(datos))
                pares += 1
                r = evaluar_post(post, p, rol.get("_hoy"))
                aptos_antes += not r["motivos_base"]
                antes.update(r["motivos_base"])
                aptos += r["compatible"]
                despues.update(r["motivos"])
                sin_confirmar += bool(r["compatible"] and r["faltan"])
                por_dato.update(r["faltan"] if r["compatible"] else ())
    return {"posts_pares": pares, "posts_aptos_antes": aptos_antes, "posts_aptos": aptos,
            "posts_motivos_antes": dict(antes), "posts_motivos": dict(despues),
            "posts_aptos_sin_confirmar": sin_confirmar, "posts_sin_dato": dict(por_dato)}


MOTIVO_TITULO_AJENO = "el título actual no corresponde al cargo configurado"


def evaluar_asignada(v, perfil, hoy, ampliacion=""):
    """La evaluación con que se asignó: ampliada con su nivel, post (contrato v28) o la normal."""
    if ampliacion:
        return evaluar_ampliada(v, perfil, hoy, ampliacion)
    if v.get("tipo") == "post":
        return evaluar_post(v, perfil, hoy)
    return evaluar(v, perfil, hoy)


def titulo_del_cargo(v, cargo):
    """¿El título de la vacante corresponde al cargo operativo? (`grado` con cercanos, contrato v27)."""
    from panel.terminos import grado  # aquí: terminos carga el mapa de cargos y no hace falta al importar afinidad
    return bool(grado(v.get("titulo") or "", cargo, cercanos=True)[0])


def encaja_asignada(v, perfil, cargo, hoy, ampliacion="", aprobada=False):
    """7.H (decisión de Oscar, 28 nov): la regla única de «¿esta vacante le sigue sirviendo a quien se le asignó?», la
    misma en el panel (`servicio.resultados`) y en la comprobación final de la Bodega (`bodega.afinidad_vigente`). Encaja
    si cumple el perfil y su título corresponde al cargo operativo (`grado` con cercanos), aunque otro cargo la
    reconozca mejor. Una aprobada a mano en «Por confirmar» no se vuelve a mirar por el título. Devuelve la evaluación
    del perfil (con `compatible` y `motivos` ya ajustados por el cargo)."""
    r = evaluar_asignada(v, perfil, hoy, ampliacion)
    if not aprobada and not titulo_del_cargo(v, cargo):
        r = dict(r, compatible=False, motivos=[*r["motivos"], MOTIVO_TITULO_AJENO])
    return r


def faltas(resultado):
    """Contrato v27: cuántas cosas del perfil no cumple una vacante compatible (0 = encaja en todo). Sirve para ordenar."""
    return len(resultado.get("incumple") or ())


# Contrato v9: niveles de ampliación para que cada perfil reciba un mínimo diario. País, idioma, plazo, enlace y los
# requisitos que el aviso sí declara nunca se amplían.
# Es el mínimo de la SELECCIÓN (ampliadas, reutilizar, completar, posts asignados, comunidad, turnos): no sale de
# `config.yaml`. Los avisos usan AVISO_BAJO y el rescate `umbral_rescate` (P-11.3, P-20.5).
MINIMO_POR_PERFIL = 5


def tope_del_dia(meta, comunidad=False, sin_lo_de_hoy=False):
    """P-21.37 (Oscar, 1 dic): lo máximo que una persona recibe en el DÍA, sumando todas las pasadas (la nocturna, la de
    cada hora, «Buscar ahora») y todos los caminos (lote, cruce entre cargos, ampliadas, reutilizadas, rescate, posts,
    «Por confirmar»): su meta, ni una más. Lo que sobra hoy queda para mañana (reutilización). La Comunidad completa
    con lo que sobra solo hasta min(su meta, `MINIMO_POR_PERFIL`) fuera del lote (en el lote, hasta su meta, como
    siempre). `sin_lo_de_hoy`: si no se pudo leer lo asignado en las pasadas anteriores de hoy, solo hasta
    min(meta, `MINIMO_POR_PERFIL`): se completa de menos, nunca de más. Es la misma regla de «bajo su meta» del panel
    (`recibidas hoy < meta`)."""
    try:
        meta = max(0, int(meta or 0))
    except (TypeError, ValueError):
        meta = 0
    return min(meta, MINIMO_POR_PERFIL) if comunidad or sin_lo_de_hoy else meta


def tope_posts(meta):
    """P-20.2: hasta cuántas vacantes del día completan los posts a una persona de un cliente real = min(su meta,
    `POSTS_HASTA`), nunca menos que `MINIMO_POR_PERFIL`. La Comunidad sigue en el mínimo: eso lo decide quien llama
    (`Completar.objetivo`). Las reglas de cargo, lugar, idioma, contacto y fecha no cambian."""
    return _hasta_meta(meta, POSTS_HASTA)


def _hasta_meta(meta, cifra):
    """min(meta, `cifra`), nunca menos que `MINIMO_POR_PERFIL`; una meta que falta o no es un número cuenta como 0."""
    try:
        meta = int(meta or 0)
    except (TypeError, ValueError):
        meta = 0
    return max(MINIMO_POR_PERFIL, min(meta, cifra))
# Contrato v27: los datos sin informar ya no descartan y los cargos cercanos entran directamente, así que solo quedan como
# último recurso la remota abierta a su país (un perfil sin «remoto») y más vacantes de la misma empresa (v11).
# Los nombres antiguos se conservan en ETIQUETAS_AMPLIACION y `relajado` para leer asignaciones ya guardadas.
AMPLIACIONES = ("remota_cercana", "empresa_4")
ETIQUETAS_AMPLIACION = {"sin_dato": "aviso sin años o inglés informados", "cargo_cercano": "cargo cercano",
                        "remota_cercana": "remota abierta a su país",
                        "experiencia_cercana": "experiencia cercana (±2 años)",
                        "empresa_4": "más vacantes de la misma empresa"}
TOPE_EMPRESA_AMPLIADO = 4
HORAS_COMPARTIR = 24  # contrato v31
# P-21.2: `ejecutor._posts` toma los posts vistos desde las 00:00 UTC de hace `DIAS_POSTS` días (hasta 3 días del
# calendario) y un post no se re-comprueba como una ficha (v11): su lectura vale esos 3 días + 1 (96 h; antes 24 h),
# así todo post que se puede asignar hoy sigue «lista» hasta el final del día en Bogotá (como mucho ≈ 77 h).
# Desde la P-21.17 `_posts` usa la ventana de cada persona (abajo): `DIAS_POSTS` queda para el diagnóstico y las 96 h,
# para las asignaciones de posts sin la marca de ventana (las anteriores al cambio).
DIAS_POSTS = 2
HORAS_COMPARTIR_POST = 24 * (DIAS_POSTS + 2)
# P-21.17 (Oscar, 30 nov: «traer todas las ofertas posibles»; ajuste del orquestador): `_posts` asigna a cada persona
# los posts publicados dentro de su «antigüedad máxima de publicación» (`antiguedad_dias`, hasta `ANTIGUEDAD_SISTEMA`
# = 30; `ventana_post`), no solo los vistos en `DIAS_POSTS`. Quien ya cumple no recibe más (su tope), así que para ella
# no cambia nada. Un post no se re-comprueba: lo asignado lleva la marca `MARCA_VENTANA_POST` con esos días y su enlace
# vale para compartir mientras el post tenga ≤ esos días (`enlace_utilizable`; sin la marca, lo de antes: 96 h).
MARCA_VENTANA_POST = "post_ventana"


def ventana_post(perfil):
    """Días de publicación que acepta `_posts` para esta persona: su `antiguedad_dias` (14 si no la tiene), entre 1 y
    `ANTIGUEDAD_SISTEMA`."""
    dias = perfil.get("antiguedad_dias") if isinstance(perfil, dict) else getattr(perfil, "antiguedad_dias", None)
    try:
        dias = int(dias or 14)
    except (TypeError, ValueError):
        dias = 14
    return max(1, min(dias, ANTIGUEDAD_SISTEMA))


def edad_post(datos, hoy):
    """Días desde que se publicó el post (`fecha_publicacion`) hasta `hoy` (fecha o texto ISO); None si no se sabe."""
    from datetime import date
    try:
        hoy = hoy if isinstance(hoy, date) else date.fromisoformat(str(hoy)[:10])
        return (hoy - date.fromisoformat(str((datos or {}).get("fecha_publicacion") or "")[:10])).days
    except ValueError:
        return None


def _ventana_post(row):
    """Los días de la marca `MARCA_VENTANA_POST` de la asignación (0 si no la tiene)."""
    for e in row.get("explicacion") or ():
        if isinstance(e, dict) and e.get(MARCA_VENTANA_POST):
            try:
                return int(e[MARCA_VENTANA_POST])
            except (TypeError, ValueError):
                return 0
    return 0


def relajado(perfil, nivel):
    """Copia del perfil con lo que admite el nivel de ampliación, o None si el nivel no aplica a ese perfil."""
    p = perfil if isinstance(perfil, Perfil) else Perfil.model_validate(perfil)
    cambio = {"aceptar_experiencia_sin_dato": True, "aceptar_ingles_sin_dato": True}
    if nivel == "remota_cercana":
        if "remoto" in p.modalidades:
            return None
        cambio["modalidades"] = [*p.modalidades, "remoto"]
        # Contrato v30: la remota se acepta desde donde vive (primera fila).
        primera, *resto = p.filas
        cambio["ubicaciones"] = [primera.model_copy(update={"modalidades": [*primera.modalidades, "remoto"]}), *resto]
    if nivel in ("experiencia_cercana", "empresa_4"):
        # El aviso sí dice años: se admiten hasta 2 de diferencia con el rango del perfil (nunca país, idioma ni plazo).
        if p.experiencia_min is not None:
            cambio["experiencia_min"] = max(0, p.experiencia_min - 2)
        if p.experiencia_max is not None:
            cambio["experiencia_max"] = min(40, p.experiencia_max + 2)
    return p.model_copy(update=cambio)


def evaluar_ampliada(v, perfil, hoy, nivel):
    """Evaluación con el perfil relajado del nivel; el título cercano lo decide quien llama (grado del cargo)."""
    p = relajado(perfil, nivel)
    return evaluar(v, p, hoy) if p else {"compatible": False, "motivos": ["ampliación no aplicable"], "incumple": [], "avisos": [],
                                         "pruebas": []}


def evaluar(v, perfil, hoy=None):
    p = perfil if isinstance(perfil, Perfil) else Perfil.model_validate(perfil)
    hoy = date.fromisoformat(hoy) if isinstance(hoy, str) else hoy or date.today()
    motivos, pruebas = [], []
    # Contrato v30: la ubicación cumple si alguna fila del perfil (países, ciudades y modalidades) acepta la vacante.
    fallos, prueba = lugar(v, p)
    motivos.extend(fallos)
    if not fallos:
        pruebas.append(prueba)
    if v.get("idioma") not in p.idiomas:
        motivos.append(MOTIVO_IDIOMA)
    # Contrato v27: solo la ubicación, el idioma y las reglas del sistema (30 días, fecha confirmada) descartan. Lo demás
    # del perfil (años, nivel, inglés, restricciones y su antigüedad) ordena y deja un aviso de lo que no cumple.
    incumple, avisos = [], []
    def blando(codigo, texto):
        incumple.append(codigo)
        avisos.append(texto)
    publicada = tiempos.instante(v.get("publicada_en"))
    try:
        fecha = date.fromisoformat((publicada or v.get("fecha_publicacion") or "")[:10])
        edad = (hoy - fecha).days
        if v.get("fecha_estimada") or not 0 <= edad <= ANTIGUEDAD_SISTEMA:
            motivos.append("publicación fuera del plazo")
        elif edad > p.antiguedad_dias:
            blando("publicación fuera del plazo del perfil", f"Publicada hace {edad} días")
        else:
            pruebas.append(f"Publicada hace {edad} días")
    except (ValueError, TypeError):
        motivos.append("fecha de publicación sin confirmar")
    # La vista previa precalcula estos dos datos con las mismas funciones para no conservar descripciones.
    minimo = v["_anos_minimos"] if "_anos_minimos" in v else contrato.anos_minimos(v.get("anos_min"))
    # Contrato v22: con 2 años o menos, junior abierto (sin aviso de experiencia).
    junior_abierto = p.experiencia_anos is not None and p.experiencia_anos <= 2
    if (p.experiencia_min is not None or p.experiencia_max is not None) and not junior_abierto:
        if minimo in ("", None):
            pruebas.append("Experiencia no informada")
        elif (p.experiencia_min is not None and minimo < p.experiencia_min) or (p.experiencia_max is not None and minimo > p.experiencia_max):
            blando("experiencia fuera del rango", f"Pide {minimo} año{'s' if minimo != 1 else ''} de experiencia")
        else:
            pruebas.append(f"Exige {minimo} años de experiencia")
    if p.ingles_maximo != "sin_filtro":
        requisito = v["_requisito_ingles"] if "_requisito_ingles" in v else contrato.requisitos_idioma(
            v.get("_descripcion", ""), v.get("ingles", ""))
        partes = requisito.split(":")
        nivel = partes[1] if len(partes) > 1 else ""
        obligatorio = len(partes) > 2 and partes[2] == "1"
        if nivel not in NIVELES:
            pruebas.append("Inglés no informado")
        elif obligatorio and NIVELES.index(nivel) > NIVELES.index(p.ingles_maximo):
            # Contrato v33 (Oscar, 16 nov): el nivel de inglés sirve para dar mejores matches, no para descartar. Si el
            # aviso exige más que el perfil, llega igual, con su etiqueta y después de las que encajan en todo.
            blando("inglés requerido superior al indicado", f"Pide inglés {'nativo' if nivel == 'native' else nivel}")
        else:
            pruebas.append(f"Inglés {nivel}" + (" deseable" if not obligatorio else " requerido"))
    titulo, descripcion = v.get("titulo") or "", v.get("_descripcion") or ""
    if p.experiencia_anos is not None and p.experiencia_anos >= 5 and (
            contrato.seniority(titulo) in ("intern", "junior") or
            # P-21.34: el tipo de contrato puede venir ya leído del resumen de la asignación (mismas funciones).
            (v["_tipo_contrato"] if "_tipo_contrato" in v else contrato.tipo_contrato(titulo, descripcion)) == "internship"):
        blando("nivel inferior al del perfil", "Es de nivel junior o prácticas")
    for r in p.restricciones:
        motivo = restriccion(v, r, titulo, descripcion)
        if motivo:
            blando(motivo, f"Menciona «{r.texto}»" if r.tipo == "otra" else AVISO_RESTRICCION.get(motivo, motivo))
    return {"compatible": not motivos, "motivos": motivos, "incumple": incumple, "avisos": avisos,
            "pruebas": pruebas}


_POR_MES = {"month": 1, "year": 1 / 12}
MARGEN_SALARIO = 0.10  # contrato v26: redondeos y variación de las tasas no descartan

# Contrato v35: cada zona aceptada por el perfil cubre ±1 hora (horario de verano incluido). Antes (v23) eran tres franjas
# fijas; sus claves se leen como UTC-5, UTC-8 y UTC+1.
MARGEN_ZONA = 1


def lugar(v, p):
    """(motivos, prueba) de la ubicación, por fila (v30). Si ninguna fila sirve, los motivos son los de la primera.
    Contrato v49 (decisiones de Oscar, 26 nov): si el aviso nombra un país, manda ese país.
    - Un país cubierto (LATAM y España) solo cuenta si está en `paises`; uno de fuera, si el aviso lo nombra.
    - «Anywhere in France…» no es alcance mundial. El alcance mundial vale si el aviso no nombra países o los cubre todos.
    - P-16.5 (decisión de Oscar, 28 nov): una remota con franja horaria y sin requisito de lugar (`franja_utc`) sirve a
      quien vive a 3 h o menos de ella (zona del país donde vive o las que marcó), nombre o no un país. Sin esa
      marca sigue la regla de v49: el horario solo abre una remota que NO nombra país («por zona horaria») y solo para
      las zonas que el perfil marcó.
    - Híbrido/presencial: la fila necesita ciudad y el aviso debe nombrarla (o quedar a 50 km)."""
    modo = v.get("modalidad")
    abiertos, mundial, solo_franja = paises.abiertos(v)
    horario = modo not in ("hibrido", "presencial") and (
        franja_compatible(v, p) or (solo_franja and horario_compatible(v, p)))
    sin_pais = v.get("confianza_pais") not in {"alta", "media"} and not horario
    primeros = None
    for fila in p.filas:
        motivos, prueba = _en_fila(v, fila, modo, abiertos, mundial, horario, sin_pais, solo_franja)
        if not motivos:
            return [], prueba
        primeros = primeros or motivos
    return primeros or ["no admite postular desde su país"], ""




def _en_fila(v, fila, modo, abiertos, mundial, horario, sin_pais, solo_franja=False):
    modos = ("remoto", "hibrido", "presencial")
    motivos = []
    if (modo in modos and modo not in fila.modalidades) or (modo not in modos and not set(modos) <= set(fila.modalidades)):
        motivos.append("modalidad diferente")
    paises_fila = set(fila.paises)
    if sin_pais:
        return motivos + [MOTIVO_PAIS_SIN_CONFIRMAR], ""
    if modo in ("hibrido", "presencial"):
        if motivos:  # la fila no acepta esa modalidad: su ciudad no viene al caso
            return motivos + ([] if abiertos & paises_fila else [MOTIVO_OTRO_PAIS]), ""
        if not fila.ciudades:
            return [MOTIVO_SIN_CIUDAD], ""
        if en_sus_ciudades(v, fila.ciudades, paises_fila):
            return motivos, "Oficina en su ciudad"
        if paises_fila and not abiertos & paises_fila:
            return motivos + [MOTIVO_OTRO_PAIS], ""
        return motivos + ["oficina en otra ciudad" if otra_ciudad(v, fila.ciudades, paises_fila)
                          else MOTIVO_CIUDAD_SIN_CONFIRMAR], ""
    abierta = bool(abiertos & paises_fila) or mundial
    if horario and (solo_franja or not abierta):  # la admite la franja (P-16.5: donde vive o la que marcó)
        return motivos, "Remota con horario compatible"
    if abierta:
        return motivos, "Remota abierta a su país" if modo == "remoto" else "Ubicación compatible"
    return motivos + ["no admite postular desde su país"], ""


def horario_compatible(v, p):
    """Una remota que solo pide franja horaria sirve si la franja cruza una zona que el perfil marcó en «horarios que
    acepta» (±1 h sobre `zona_utc`, ya ensanchada). Es la regla de v49 para las vacantes sin `franja_utc` (guardadas
    antes de P-16.5); con `franja_utc` decide `franja_compatible`, que sí cuenta la zona del país donde vive."""
    zona = v.get("zona_utc")
    if not zona:
        return False
    franjas = [(h - MARGEN_ZONA, h + MARGEN_ZONA) for h in map(horas_de_zona, p.acepta_horario) if h is not None]
    return any(zona[0] <= hi and lo <= zona[1] for lo, hi in franjas)


def zonas_del_perfil(p):
    """P-16.5: las horas UTC de la persona: la del país donde vive, si los datos la tienen (`datos/paises.yaml`), y
    las que marcó en «horarios que acepta». Sin ninguna, la franja no la abre."""
    zonas = {h for h in map(horas_de_zona, p.acepta_horario) if h is not None}
    vive = paises.datos()["utc"].get(p.vive_en)
    return zonas | ({vive} if vive is not None else set())


def franja_compatible(v, p):
    """P-16.5 (decisión de Oscar): la franja horaria de una remota sin requisito de residencia, permiso ni país
    (`franja_utc`, tal como la dice el aviso) abre a quien vive en un huso a 3 h o menos de ella."""
    return bool(v.get("franja_utc")) and paises.franja_cerca(v["franja_utc"], zonas_del_perfil(p))


def _paises_del_aviso(v):
    return set(v.get("paises") or []) | set(v.get("paises_mundo") or [])


def _ciudad_del_pais(ciudad, del_aviso, paises_fila):
    """Contrato v49: el nombre de una ciudad no anula el país. Vale si el aviso no dice país o si su país es uno de la
    fila («Santiago» de Chile no acepta «Santiago de Cali, Colombia»; «Paris» de una fila de EE. UU. es la de Texas).
    En una fila sin países, el país es el de la ciudad; si el nombre es de varios, no se puede comprobar y vale."""
    referencia = _paises_de_ciudad(ciudad, paises_fila)
    return not del_aviso or not referencia or bool(del_aviso & referencia)


def _paises_de_ciudad(ciudad, paises_fila):
    """Los países donde puede estar una ciudad del perfil: los de su fila; en una fila sin países, el de la ciudad."""
    return set(paises_fila) or ({pais_de_ciudad(ciudad)} - {None})


def en_sus_ciudades(v, ciudades, paises_fila=()):
    """Contrato v24: la ubicación del aviso nombra una de las ciudades donde trabajaría.
    Contrato v38: o queda a 50 km o menos de una de ellas («Brooklyn, NY» para quien trabajaría en New York).
    Contrato v49: siempre que el país del aviso sea el de esa ciudad (`_ciudad_del_pais`)."""
    ubicacion = normalizar.texto(v.get("ubicacion") or "")
    if not ubicacion:
        return False
    del_aviso = _paises_del_aviso(v)
    return any(normalizar.contiene_frase(ubicacion, normalizar.texto(c)) and _ciudad_del_pais(c, del_aviso, paises_fila)
               for c in ciudades) or _cerca(v, ciudades, paises_fila)


def _cerca(v, ciudades, paises_fila=()):
    """Contrato v38: la ciudad del aviso está en los alrededores de alguna ciudad del perfil (GeoNames, sin IA)."""
    limpia = re.sub(r"\s*\(.*?\)", "", v.get("ubicacion") or "")
    codigos = tuple(sorted(_paises_del_aviso(v)))
    # P-21.25: «Polanco, DIF, Mexico» es la Ciudad de México aunque la colonia no esté en GeoNames (o se llame como
    # otra ciudad del país: «Cuauhtémoc», «Juárez»): la entidad que es una ciudad decide.
    ciudad = paises.ciudad_por_entidad(limpia, codigos) or contrato._ciudad(limpia, codigos[0] if len(codigos) == 1 else "")
    if not ciudad:
        return False
    estado = paises.estado_eeuu(limpia)
    for c in ciudades:
        # La ciudad del perfil se ubica primero en su país («Madrid» es España, no el Madrid de Cundinamarca); si el
        # nombre es de varios países, en los de su fila (v49: «Valencia» de España no es la de California).
        # Para los alrededores la ciudad se ubica en su propio país cuando el nombre lo dice («Madrid» es la de
        # España aunque la fila sea de Colombia: Bogotá no es «alrededores de Madrid»); si el nombre es de varios
        # países, en los de la fila («Valencia» de España no es la de California).
        if paises_fila and codigos and not set(paises_fila) & set(codigos):
            continue  # la fila es de sus países: «Paris» de una fila de EE. UU. no acepta la de Francia
        suyo = pais_de_ciudad(c)
        referencia = (suyo,) if suyo else tuple(sorted(paises_fila))
        if referencia and codigos and not set(referencia) & set(codigos):
            continue
        if paises.cerca(ciudad, c, referencia or codigos, estado):
            return True
    return False


def otra_ciudad(v, ciudades, paises_fila=()):
    """True si la ubicación del aviso nombra una ciudad y no es ninguna de las del perfil."""
    ubicacion = normalizar.texto(v.get("ubicacion") or "")
    if not ubicacion or en_sus_ciudades(v, ciudades, paises_fila):
        return False  # contrato v38: los alrededores de su ciudad («Jersey City» para New York) no son otra ciudad
    limpia = re.sub(r"\s*\(.*?\)", "", v.get("ubicacion") or "")
    codigo = next(iter(v.get("paises") or v.get("paises_mundo") or []), "")
    ciudad = normalizar.texto(contrato._ciudad(limpia, codigo) or "")
    # Si la «ciudad» es en realidad el nombre de un país («Colombia (On-site)»), el aviso no dice ciudad. Solo nombres
    # de país completos: «New York» también es un estado y sí es una ciudad (contrato v30).
    return bool(ciudad) and ciudad not in _nombres_de_pais()


@lru_cache(maxsize=1)
def _nombres_de_pais():
    return {normalizar.texto(x) for p in paises.mundo()["lista"] for x in (p["nombre"], p.get("nombre_en") or "") if x}

# Contrato v22 (14 nov, pedido de Oscar): lo que el aviso pide solo como deseable no descarta. Marcas editables; se
# buscan como palabras completas en la línea u oración, o en el encabezado de la sección.
MARCAS_DESEABLE = ("deseable", "deseables", "valorable", "se valora", "se valorara", "valoraremos", "plus", "a plus",
                   "nice to have", "nice-to-have", "bonus", "bonus points", "preferred", "preferible", "preferiblemente",
                   "preferentemente", "ideally", "idealmente", "opcional", "optional", "would be great", "extra",
                   "not required", "no excluyente", "no es requisito")
_CORTE_ORACION = re.compile(r"(?<=[.;!?])\s+|\s+[•·▪◦\-–*]\s+")


def _deseable(texto_normalizado):
    return any(normalizar.contiene_frase(texto_normalizado, normalizar.texto(m)) for m in MARCAS_DESEABLE)


_VINETA = re.compile(r"^\s*([-–•·▪◦*]|\d+[.)])\s+")
SECCIONES = ("requirements", "requisitos", "responsabilidades", "responsibilities", "qualifications", "cualificaciones",
             "what you will do", "what you'll do", "que haras", "about you", "sobre ti", "perfil", "beneficios",
             "benefits", "funciones", "tareas", "must have", "must-have", "conocimientos", "skills", "habilidades",
             "experiencia", "experience", "we offer", "ofrecemos")


def menciones_obligatorias(descripcion, palabras):
    """True si la descripción menciona alguna palabra fuera de lo marcado como deseable.
    - Encabezado: «Algo:» al inicio de una línea (hasta 5 palabras antes de los dos puntos) o una línea corta con el
      nombre de una sección conocida. Si es de deseables («Nice to have», «Deseable», «Bonus»…), su sección no cuenta
      hasta el siguiente encabezado.
    - Dentro de cada línea, una oración con marca de deseable («Java is a plus», «idealmente…») no cuenta."""
    if not palabras or not descripcion:
        return False
    en_deseables = False
    for linea in str(descripcion)[:12000].splitlines():
        crudo = linea.strip()
        if not crudo:
            continue
        vineta = bool(_VINETA.match(crudo))
        prefijo, dos_puntos, resto = crudo.partition(":")
        normal = normalizar.texto(crudo)
        if not vineta and dos_puntos and 0 < len(normalizar.texto(prefijo).split()) <= 5:
            en_deseables = _deseable(normalizar.texto(prefijo))
            contenido = resto
        elif not vineta and len(normal.split()) <= 4 and not re.search(r"[.!?)]$", crudo) and (
                _deseable(normal) or any(normalizar.contiene_frase(normal, normalizar.texto(x)) for x in SECCIONES)):
            en_deseables = _deseable(normal)
            contenido = ""
        else:
            contenido = crudo
        if en_deseables or not contenido.strip():
            continue
        for oracion in _CORTE_ORACION.split(contenido):
            o = normalizar.texto(oracion)
            if not _deseable(o) and any(normalizar.contiene_frase(o, w) for w in palabras):
                return True
    return False


def restriccion(v, r, titulo, descripcion):
    """Contrato v22: motivo de descarte de una restricción del perfil, o None. Solo con evidencia clara en el aviso:
    sin salario, sin moneda convertible o sin periodo comparable, nunca descarta. Contrato v26: otra moneda se convierte
    con `datos/tasas_cambio.yaml` y solo descarta si queda más de un 10 % por debajo."""
    if r.tipo == "salario_minimo":
        _, minimo, maximo, moneda, periodo = contrato.salario(v.get("salario"), descripcion)
        valor = maximo if maximo != "" else minimo
        if valor == "" or not moneda or not periodo:
            return None
        valor = tasas.convertir(valor, moneda, r.moneda)
        if valor is None:
            return None
        if "hour" in (periodo, r.periodo):
            if periodo != r.periodo:
                return None
            return "salario menor al aceptado" if valor < r.monto * (1 - MARGEN_SALARIO) else None
        mensual, pedido = valor * _POR_MES[periodo], r.monto * _POR_MES[r.periodo]
        return "salario menor al aceptado" if mensual < pedido * (1 - MARGEN_SALARIO) else None
    if r.tipo == "palabras":
        palabras = [normalizar.texto(w) for w in r.palabras]
        if any(normalizar.contiene_frase(normalizar.texto(titulo), w) for w in palabras) or \
                menciones_obligatorias(descripcion, palabras):
            return "menciona algo que el perfil no acepta"
        return None
    if r.tipo == "otra":  # contrato v35: igual que «palabras», con una sola frase libre
        frase = normalizar.texto(r.texto)
        if frase and (normalizar.contiene_frase(normalizar.texto(titulo), frase) or
                      menciones_obligatorias(descripcion, [frase])):
            return "menciona algo que el perfil no acepta"
        return None
    if r.tipo == "contrato":
        tipo = contrato.tipo_contrato(titulo, descripcion)
        if tipo in r.tipos or ("internship" in r.tipos and contrato.seniority(titulo) == "intern"):
            return "tipo de contrato no aceptado"
    return None


def preferidos(perfiles):
    """Contrato v22: términos preferidos (sectores y palabras) de los perfiles, ya normalizados."""
    salida = set()
    for p in perfiles or ():
        datos = p if isinstance(p, dict) else p.model_dump()
        for t in (datos.get("sectores_preferidos") or []) + (datos.get("palabras_preferidas") or []):
            salida.add(normalizar.texto(t))
    return {t for t in salida if t}


def coincidencias_preferidas(v, terminos):
    """Cuántos términos preferidos distintos menciona la vacante en el título, la descripción o la empresa."""
    if not terminos:
        return 0
    texto = normalizar.texto(" ".join([v.get("titulo") or "", v.get("empresa") or "",
                                       (v.get("_descripcion") or "")[:12000]]))
    return sum(1 for t in terminos if normalizar.contiene_frase(texto, t))


def enlace_utilizable(row, ahora=None):
    """Lee evidencia vigente, no convierte un HTTP 200 ni un estado histórico en disponibilidad."""
    from datetime import datetime, timezone
    ahora = ahora or datetime.now(timezone.utc)
    v = row.get("catalogo_vacantes") or {}
    datos = v.get("datos") or {}
    if v.get("status") != "active" or datos.get("duplicada_de"):
        return ""
    comprobaciones = (datos.get("verificacion") or {}).get("enlaces", [])
    horas = HORAS_COMPARTIR_POST if datos.get("tipo") == "post" else HORAS_COMPARTIR
    # P-21.17: un post asignado con la ventana de la persona vale mientras tenga ≤ esos días (no se re-comprueba).
    ventana = _ventana_post(row) if datos.get("tipo") == "post" else 0
    edad_publicado = edad_post(datos, ahora.date()) if ventana else None
    vigente_por_edad = edad_publicado is not None and 0 <= edad_publicado <= ventana
    for e in sorted(comprobaciones, key=lambda x: (not enlaces.es_linkedin(x.get("url", "")),
                                                   x.get("url") != datos.get("enlace"))):
        fecha = tiempos.instante(e.get("comprobada_en") or e.get("verificada_en") or e.get("checked_at"))
        if not fecha or e.get("estado") != "verificada":
            continue
        edad = (ahora - datetime.fromisoformat(fecha.replace("Z", "+00:00"))).total_seconds()
        # Contrato v31: un enlace comprobado en las últimas 24 h se puede compartir (antes 6 h). Un post, mientras
        # `_posts` lo pueda asignar (P-21.2: `HORAS_COMPARTIR_POST`; antes 24 h, v11).
        if 0 <= edad < horas * 3600 or (vigente_por_edad and edad >= 0):
            url = contrato.url_limpia(e.get("url", ""))
            originales = {contrato.url_limpia(x) for x in
                          [datos.get("enlace"), datos.get("enlace_directo"), *datos.get("enlaces_alternativos", [])] if x}
            if url in originales and enlaces.sirve(url):
                return url
    return ""

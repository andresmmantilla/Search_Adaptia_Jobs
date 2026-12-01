"""Bodega nocturna: recoge de todas las fuentes, limpia, guarda 30 días y publica. Sin IA.

Uso:  python -m buscador.bodega --salida <carpeta>  [--modo diario|inicial] [--consulta "texto" --pais CO]
<carpeta> trae la corrida anterior en <carpeta>/trabajo/ (bodega.json.gz, estado.json, empresas_ats.csv) y recibe la
nueva, más la página y los datos publicados (ver publicar.py). El flujo bodega.yml la sube a la rama `publicado`.
"""
import argparse
from copy import deepcopy
import gzip
import json
import os
import time
from collections import Counter
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import yaml

from buscador import calidad, contrato, cobertura, enlaces, estado_privado, familias, medicion, medicion_apify, normalizar, paises, posts_completar, tiempos, vacante
from buscador.fuentes import (ats, computrabajo, elempleo, getonbrd, infojobs, jobgether, jobint, jobposting, sitemaps_empleo, tecnoempleo, tableros_latam, torre, indeed, linkedin_apify, linkedin_publico, open_seat,
                              publicaciones_apify, remotos)
from buscador.http import Cliente

RAIZ = Path(__file__).resolve().parent.parent


_config_operativa = None



def etapa(texto):
    """Hora (UTC) y etapa en el registro de Actions, para ver dónde se va el tiempo de una corrida (15 nov: la
    corrida diaria se cortó a los 95 minutos sin dejar rastro). Solo nombres de etapas y conteos: nunca datos de
    clientes."""
    print(f"[{datetime.now(timezone.utc):%H:%M:%S}] {texto}", flush=True)


@contextmanager
def tramo(texto, **cifras):
    """P-12.3: hora de inicio y segundos de un subpaso, para ver en el registro de Actions dónde se va el tiempo.
    Es un registro PÚBLICO: `texto` es siempre fijo (como mucho lleva un número de ronda o de llamada) y lo único
    variable son las cifras enteras que el subpaso deje en el diccionario que entrega (cualquier otra cosa se
    ignora: nunca lugares, términos, cargos ni perfiles). Una excepción también deja su línea de fin."""
    etapa(f"Inicio: {texto}")
    t0 = time.monotonic()
    try:
        yield cifras
    finally:
        datos = "".join(f", {k} {v}" for k, v in cifras.items()
                        if isinstance(v, int) and not isinstance(v, bool))
        etapa(f"Fin: {texto} en {round(time.monotonic() - t0)} s{datos}")

def afinidad_vigente(original, actual, rol, roles, inventario):
    """¿La vacante elegida hoy para `rol` le sigue sirviendo? Sale de la validación final (13 nov).
    - Si ya no está en el inventario (cerrada o vieja), no.
    - Si entró por ampliación (contratos v9 y v11: filtros relajados para llegar a 5), sí: entró así a propósito y va
      marcada; compararla con los filtros estrictos daba una falsa alarma (QA, 13 nov).
    - Modo panel (7.H, decisión de Oscar 28 nov): manda la regla del panel (`panel.afinidad.encaja_asignada`). Sirve si
      encaja con algún perfil del cargo (Comunidad incluida) y su título corresponde al cargo, aunque otro cargo
      la reconozca mejor: lo que cuenta es lo que recibe el cliente. Sin `aprobada`: la aprobación a mano («Por
      confirmar») es de asignaciones del panel, no del lote que elige la Bodega.
    - Modo heredado: si encaja igual de bien en varios cargos, vale cualquiera de los empatados (se reparten por turnos;
      comparar solo con el primero daba otra falsa alarma: UX/UI frente a Product Designer)."""
    if actual["id"] not in inventario:
        return False
    if original.get("_ampliacion"):
        return True
    return _encaja(actual, rol, roles)


def _es_panel(rol):
    return "_perfiles" in rol  # como en `entrega.roles_de`: solo los cargos del panel traen sus perfiles


def _encaja(v, rol, roles):
    """¿La vacante le sirve a `rol` con su configuración actual? En modo panel, la regla del panel; si no, `_empata`."""
    if _es_panel(rol):
        from panel.afinidad import encaja_asignada  # aquí: el modo heredado no carga el panel
        return any(encaja_asignada(v, p, rol["_cargo"], rol["_hoy"])["compatible"] for p in rol["_perfiles"])
    return _empata(v, rol, roles)


def _empata(v, rol, roles):
    """¿`rol` está entre los cargos que mejor reconocen la vacante?"""
    from buscador import entrega
    empatados, _ = entrega.roles_de(v, roles)
    return any(r["id"] == rol["id"] for r in empatados)


def motivo_no_encaja(original, rol, roles):
    """7.G: por qué una vacante que sigue en el inventario ya no encaja. Si la copia elegida esta mañana todavía encaja
    con los cargos y perfiles de ahora (con la misma regla que `afinidad_vigente`), lo que cambió es la vacante; si
    tampoco encaja, se editó el cargo o el perfil. Solo para el detalle privado (cifras por cargo, sin datos de
    nadie)."""
    from buscador.validacion import MOTIVO_CONFIGURACION, MOTIVO_VACANTE
    sin_datos = not original.get("titulo") if _es_panel(rol) else not original.get("familias")
    if sin_datos:  # sin datos de la copia no se adivina
        return ""
    return MOTIVO_VACANTE if _encaja(original, rol, roles) else MOTIVO_CONFIGURACION


def medir_posts_sin_dato(salud, posts, roles):
    """P-20.7: en la salud de los posts (solo cifras y motivos fijos del código), por qué se descartan los pares
    post–persona antes y después de la tolerancia «sin dato» y cuántos aptos van «sin confirmar» y por qué dato
    (`panel.afinidad.medir_posts`). Solo en modo panel; nunca tumba la noche."""
    if not posts or not any(_es_panel(r) for r in roles or ()):
        return
    destino = salud.setdefault(medicion_apify.SALUD_POSTS, {})
    if not isinstance(destino, dict):
        return
    try:
        from panel.afinidad import medir_posts  # aquí: el modo heredado no carga el panel
        destino.update(medir_posts(posts, [r for r in roles if _es_panel(r)]))
    except Exception as e:  # noqa: BLE001 — la medición es una ayuda
        destino["posts_motivos_error"] = type(e).__name__


def config():
    if _config_operativa is not None:
        return deepcopy(_config_operativa)
    return yaml.safe_load((RAIZ / "datos" / "config.yaml").read_text(encoding="utf-8"))


def _leer_json(ruta, defecto):
    ruta = Path(ruta)
    if not ruta.exists():
        return defecto
    abrir = gzip.open if ruta.suffix == ".gz" else open
    with abrir(ruta, "rt", encoding="utf-8") as f:
        return json.load(f)


def _guardar_json(ruta, datos, comprimido=False):
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = ruta.with_name(ruta.name + ".tmp")
    if comprimido:
        with gzip.open(temporal, "wt", encoding="utf-8") as f:
            json.dump(datos, f, ensure_ascii=False, separators=(",", ":"))
    else:
        with open(temporal, "w", encoding="utf-8") as f:
            json.dump(datos, f, ensure_ascii=False, indent=1)
    temporal.replace(ruta)


# P-21.33 (T8 de OPERACION.md): la caché de comprobación de enlaces pasaba de 11 MB sin comprimir en `publicado` (GitHub
# rechaza archivos de más de 100 MiB). Se guarda en .gz; si solo existe el .json de antes (corte o rama anterior), se lee
# ese, y al guardar el .gz se quita el .json para que no quede una copia vieja que lo pise.
VERIFICACION = "verificacion_enlaces.json.gz"
VERIFICACION_ANTIGUA = "verificacion_enlaces.json"


def leer_verificacion(trabajo):
    """La caché de comprobación de enlaces de `trabajo/`: el .gz si existe; si no, el .json de antes; si no, vacía."""
    for nombre in (VERIFICACION, VERIFICACION_ANTIGUA):
        ruta = Path(trabajo) / nombre
        if ruta.exists():
            return _leer_json(ruta, {})
    return {}


def guardar_verificacion(trabajo, datos):
    _guardar_json(Path(trabajo) / VERIFICACION, datos, comprimido=True)
    (Path(trabajo) / VERIFICACION_ANTIGUA).unlink(missing_ok=True)


def _paises_activos(cfg):
    nombres = {p["codigo"]: p["nombre"] for p in paises.datos()["paises"]}
    return [(c, nombres[c]) for c in cfg["paises_activos"] if c in nombres]


def _fecha_de(v):
    return v.get("fecha_publicacion") or v.get("visto_primera_vez") or ""


# Contrato v47: fuentes que «Buscar ahora» para quien falta no lee (recorren todos los cargos o ya se leyeron hoy).
# Contrato v49: Hireline y Magneto (sitemaps) sí se leen: tardan unos 25 s cada una y son fuentes en español.
MOTIVO_FALTANTES = "búsqueda para quien falta: no hace falta releerla (contrato v47)"
OMITIDAS_FALTANTES = {"Tableros remotos", "Portales de empresas"}
# P-11.1b: segundos de la comprobación de enlaces que la búsqueda de la mañana deja a cada ronda de refuerzo (de los 600
# de `verificacion_enlaces.segundos_corrida`). Unos 20 s de cada llamada se van en armar las colas por persona.
SEGUNDOS_POR_REFUERZO = 120
SUMAS_COMPROBACION = ("descripciones", "cola_por_persona")  # cifras de cada comprobación sumadas en la corrida


def mapa_busqueda():
    """P-21.10: los cargos que se buscan. En «Buscar ahora» el panel marca `buscar: False` los que no tienen ninguna
    persona bajo su meta: siguen en el mapa (clasifican y el lote no cambia), pero ninguna fuente, refuerzo ni rescate
    los busca."""
    return [f for f in familias.mapa() if f.get("buscar", True)]


def _topes_apify(cfg):
    """(tope del mes, tope por corrida, ritmo diario) de `datos/config.yaml` (8.2)."""
    a = cfg["apify"]
    return a.get("tope_mensual_usd", 5), a.get("tope_por_corrida_usd", 3), a.get("ritmo_diario_usd")


def _marca_durable(con_supabase):
    """P-21.17: (leer, guardar) de la marca de la recuperación de posts en `panel_ajustes` de Supabase, o (None, None)
    sin Supabase (queda solo la de `trabajo/estado.json`)."""
    if not con_supabase:
        return None, None
    try:
        from panel.repositorio import RepositorioSupabase
        repo = RepositorioSupabase()
    except Exception as e:  # noqa: BLE001 — sin Supabase, la marca queda solo en el estado
        from buscador import registro
        registro.aviso("bodega:marca_recuperacion", e)
        return None, None
    from buscador.refuerzo import RECUPERACION_POSTS
    return (lambda: repo.ajuste(RECUPERACION_POSTS)), (lambda valor: repo.guardar_ajuste(RECUPERACION_POSTS, valor))


def _marca_semilla(con_supabase):
    """P-21.38: la marca de la última semilla de reclutadores ({fecha, usd_reservado}) en `panel_ajustes`, o None."""
    if not con_supabase:
        return None
    try:
        from panel.repositorio import RepositorioSupabase
        from buscador.semilla_reclutadores import MARCA
        return RepositorioSupabase().ajuste(MARCA)
    except Exception as e:  # noqa: BLE001 — sin la marca, el día sigue con su ritmo de siempre
        from buscador import registro
        registro.aviso("bodega:marca_semilla", e)
        return None


def _presupuesto_local(cfg, trabajo, hoy):
    """Reservas de Apify en trabajo/apify_presupuesto.json, cuando no hay estado central en Supabase."""
    from buscador.apify import Presupuesto
    mensual, corrida, diario = _topes_apify(cfg)
    control = Presupuesto(_leer_json(trabajo / "apify_presupuesto.json", {}), hoy, mensual=mensual, corrida=corrida,
                          diario=diario, guardar=lambda datos: _guardar_json(trabajo / "apify_presupuesto.json", datos))
    control.repartir()  # P-21.38: lo que queda del mes repartido entre sus días
    return control


def recoger(cfg, estado, hoy, trabajo, solo_mapa=None, control_apify=None, previas=None, ritmo=None):
    """Corre las fuentes en paralelo (cada una con su cliente y su parte del estado). Devuelve
    (crudas, empresas para probar, enlaces de portales leídos, empresas cuyos portales se leyeron, salud).
    `ritmo` (P-20.6): el `linkedin_publico.Ritmo` de la corrida (sin él, uno nuevo de `linkedin_ritmo`)."""
    ritmo = ritmo or linkedin_publico.Ritmo(cfg.get("linkedin_ritmo"))
    p = cfg["presupuestos"]
    mapa = solo_mapa or mapa_busqueda()
    activos = _paises_activos(cfg)
    limite = p["minutos_por_fuente"] * 60
    from buscador import entrega
    cfg_entrega = entrega.config()
    prioritarias = {f for r in cfg_entrega["roles"] for f in r["familias"]}
    control_apify = control_apify or _presupuesto_local(cfg, trabajo, hoy)
    salud = {}
    # Contrato v47: «Buscar ahora» para quien falta. Sin los pasos fijos que no le sirven a esas personas: los portales
    # de empresas ya se leyeron hoy (cuentan 24 h, v42), y las listas de empresas, los tableros remotos y los sitemaps
    # recorren todos los cargos. El modo lo fija el panel (`panel.ejecutor.activar`).
    faltantes = cobertura.modo_faltantes()
    for clave in ("linkedin", "indeed", "apify", "ats_probadas", "remotos_cache"):
        estado.setdefault(clave, {})

    def correr(nombre, funcion):
        t0 = time.monotonic()
        try:
            resultado = funcion()
        except Exception as e:  # noqa: BLE001 — una fuente que falla no detiene a las demás
            salud[nombre] = {"error": f"{type(e).__name__}: {e}"[:300], "segundos": round(time.monotonic() - t0)}
            return []
        crudas, stats = resultado[0], resultado[-1]
        salud[nombre] = dict(stats, segundos=round(time.monotonic() - t0))
        etapa(f"Fuente {nombre}: {len(crudas)} avisos en {round(time.monotonic() - t0)} s")
        return resultado

    def f_linkedin():
        t0 = time.monotonic()
        cliente = ritmo.cliente(p["pausa_linkedin"])  # P-20.6: el ritmo nuevo o el de siempre (`linkedin_ritmo`)
        # Contrato v32: la relectura de fichas guardadas sin descripción rinde (sin descripción no se entrega), así que
        # se le reserva una parte del tiempo de LinkedIn en vez de dejarle solo lo que sobre de la búsqueda.
        relee = bool(previas and p.get("linkedin_relectura", 0) and not solo_mapa)
        crudas, stats = linkedin_publico.buscar(cliente, mapa, activos, estado["linkedin"],
                                                p["linkedin_busquedas"], hoy=hoy, max_fichas=p["linkedin_fichas"],
                                                max_dias=cfg["dias_maximos"],
                                                limite_segundos=limite * (0.65 if relee else 1),
                                                prioritarias=prioritarias, ritmo=ritmo)
        if relee:
            extra, stats["relectura"] = linkedin_publico.completar_descripciones(
                cliente, previas, p["linkedin_relectura"], hoy=hoy, max_dias=cfg["dias_maximos"],
                limite_segundos=max(0, limite - (time.monotonic() - t0)), prioritarias=prioritarias,
                estado=estado["linkedin"], ritmo=ritmo)
            crudas = crudas + extra
        return crudas, linkedin_publico.con_relectura(stats, cliente)  # el ritmo final lo anota `_correr`

    def f_indeed():
        # Contrato v50: en la búsqueda de cada noche del panel, Indeed repasa la ventana completa (con su tope de
        # tiempo). No en una búsqueda de un solo cargo ni en la de quien falta (v47: esa no repite lo ya buscado).
        repaso = p.get("indeed_repaso") if cfg.get("control_dirigido") and not solo_mapa and not faltantes else None
        tope = min(limite, repaso.get("minutos", 10) * 60) if repaso else limite
        return indeed.buscar(mapa, [c for c, _ in activos], estado["indeed"], p["indeed_busquedas"], hoy=hoy,
                             max_dias=cfg["dias_maximos"], limite_segundos=tope, prioritarias=prioritarias,
                             repaso=repaso)

    def f_apify():
        combos = linkedin_publico.combinaciones(mapa, activos)
        return linkedin_apify.buscar(Cliente(), cfg["apify"]["actor_linkedin"], combos, estado["apify"], hoy,
                                     presupuesto=p["apify_busquedas"], max_dias=cfg["dias_maximos"],
                                     limite_segundos=limite, prioritarias=prioritarias, control_gasto=control_apify,
                                     max_por_busqueda=cfg["apify"].get("ofertas_por_busqueda", 20),
                                     tope_consulta_usd=cfg["apify"].get("tope_consulta_usd", 0.025),
                                     build=cfg["apify"].get("build_linkedin", "0.0.61"))

    def f_publicaciones():
        maximo = 6 if p.get("minutos_por_fuente", 50) <= 3 else cfg["apify"].get("publicaciones_por_dia", 72)
        if cfg["apify"].get("publicaciones_por_dia", 0) <= 0:
            return [], {"omitida": "feed general apagado (publicaciones_por_dia = 0): el crédito va a los posts de quien va corto"}
        return publicaciones_apify.buscar(Cliente(), cfg["apify"].get("actor_publicaciones", ""),
                                          cfg_entrega.get("consultas_publicaciones", []), prioritarias, hoy,
                                          maximo=maximo, control_gasto=control_apify)

    def f_remotos():
        consultas = sorted({c for f in mapa for c in f["consultas"][:1]})
        return remotos.buscar(Cliente(pausa=(0.3, 0.8)), consultas, estado["remotos_cache"],
                              max_paginas=p["remotos_paginas"])

    def f_getonbrd():
        # Contrato v44: Get on Board es de LATAM y en español: quien solo habla español también busca ahí en español.
        # Contrato v47: anota lo que buscó (también de noche), así «Buscar ahora» para quien falta no lo repite.
        vistos = estado.setdefault("getonbrd", {})
        combinaciones = [(f["id"], lista, lugar) for f in mapa
                         for lugar, lista in (("GLOBAL", cobertura.consultas(f)), ("GLOBAL:ES", f.get("consultas_es")))
                         if lista]
        busquedas = []
        for familia, lista, lugar in cobertura.repartir(combinaciones, vistos, hoy, prioritarias):
            if len(busquedas) >= p["getonbrd_busquedas"]:
                break
            b = cobertura.siguiente_busqueda(lista, hoy, 1, f"{familia}@{lugar}", vistos, paginada=False)
            # P-21.10: las vueltas de «Buscar ahora» repiten combinaciones; como lo buscado se anota después, aquí se
            # quitan las repetidas (antes de buscar, la misma combinación daría el mismo nombre).
            if b is not None and all(x.clave_terminos != b.clave_terminos for x in busquedas):
                busquedas.append(b)
        cliente = Cliente(pausa=(0.3, 0.8))
        crudas, stats = getonbrd.buscar(cliente, [b.terminos[0] for b in busquedas])
        # P-17.2: el catálogo completo por categorías (remotas abiertas a varios países), deduplicado con lo anterior.
        extra, stats_catalogo = getonbrd.catalogo(cliente, p.get("getonbrd_paginas", 0), {v["enlace"] for v in crudas})
        crudas = crudas + extra
        stats = {**stats, **stats_catalogo, "avisos": len(crudas)}
        respondidas = set(stats.pop("respondidas", None) or [])
        for b in busquedas:
            if b.terminos[0] in respondidas:  # una consulta que falló no queda como buscada
                cobertura.anotar_hecha(vistos, b, hoy)
        return crudas, stats

    def f_computrabajo():
        if not p.get("computrabajo_busquedas", 0):
            return [], {"omitida": "sin presupuesto"}
        t0 = time.monotonic()
        cliente = Cliente(pausa=(0.6, 1.4))
        crudas, stats = computrabajo.buscar(cliente, mapa, activos, estado.setdefault("computrabajo", {}),
                                            p["computrabajo_busquedas"], hoy=hoy,
                                            max_fichas=p.get("computrabajo_fichas", 150),
                                            limite_segundos=limite, prioritarias=prioritarias,
                                            max_dias=cfg["dias_maximos"])
        if previas and p.get("computrabajo_relectura", 0) and not solo_mapa:
            # Contrato v49: los avisos guardados sin descripción se releen con el tiempo que quede de la fuente.
            extra, stats["relectura"] = computrabajo.completar_descripciones(
                cliente, previas, p["computrabajo_relectura"], hoy=hoy, max_dias=cfg["dias_maximos"],
                limite_segundos=max(0, limite - (time.monotonic() - t0)))
            crudas = crudas + extra
        return crudas, stats

    def f_jobint():
        # Contrato v50: Bumeran y sus portales hermanos (AR, MX, PE, VE, CL, EC, PA); la búsqueda trae la descripción.
        if not p.get("jobint_busquedas", 0):
            return [], {"omitida": "sin presupuesto"}
        return jobint.buscar(Cliente(), mapa, activos, estado.setdefault("jobint", {}), p["jobint_busquedas"], hoy=hoy,
                             max_dias=cfg["dias_maximos"], limite_segundos=limite, prioritarias=prioritarias)

    def f_infojobs():
        # Contrato v50: InfoJobs (España). Pocas páginas por corrida y despacio: después pide captcha y se respeta.
        if not p.get("infojobs_busquedas", 0):
            return [], {"omitida": "sin presupuesto"}
        cred = infojobs.credenciales()
        if cred:  # con la clave de su API oficial: sin captcha, con ficha completa y con comprobación propia
            return infojobs.buscar_api(Cliente(pausa=(0.4, 0.9)), cred, mapa, estado.setdefault("infojobs", {}),
                                       p.get("infojobs_api_busquedas", 40), p.get("infojobs_api_fichas", 150), hoy=hoy,
                                       max_dias=cfg["dias_maximos"], limite_segundos=limite, prioritarias=prioritarias)
        return infojobs.buscar(Cliente(pausa=(3, 6)), mapa, estado.setdefault("infojobs", {}), p["infojobs_busquedas"],
                               hoy=hoy, max_dias=cfg["dias_maximos"], limite_segundos=limite, prioritarias=prioritarias)

    def f_tecnoempleo():
        # Contrato v50: Tecnoempleo (España, tecnología); búsqueda por nombre y ficha con JobPosting, como Elempleo.
        if not p.get("tecnoempleo_busquedas", 0):
            return [], {"omitida": "sin presupuesto"}
        return tecnoempleo.buscar(Cliente(pausa=(0.8, 1.6)), mapa, estado.setdefault("tecnoempleo", {}),
                                  p["tecnoempleo_busquedas"], hoy=hoy, max_fichas=p.get("tecnoempleo_fichas", 80),
                                  limite_segundos=limite, prioritarias=prioritarias)

    def f_elempleo():
        if not p.get("elempleo_busquedas", 0):
            return [], {"omitida": "sin presupuesto"}
        return elempleo.buscar(Cliente(pausa=(0.6, 1.4)), mapa, estado.setdefault("elempleo", {}),
                               p["elempleo_busquedas"], hoy=hoy, max_fichas=p.get("elempleo_fichas", 80),
                               limite_segundos=limite, prioritarias=prioritarias, max_dias=cfg["dias_maximos"])

    def f_sitemap(nombre):
        # Contrato v44: portales en español con sitemap de ofertas y JobPosting (Hireline, Magneto; P-21.22: Trabajando y
        # Tecoloco).
        def f():
            fichas = p.get(sitemaps_empleo.SITIOS[nombre]["presupuesto"], 0)
            if not fichas:
                return [], {"omitida": "sin presupuesto"}
            return sitemaps_empleo.buscar(Cliente(pausa=(0.6, 1.4)), nombre, mapa, hoy=hoy, max_fichas=fichas,
                                          limite_segundos=limite, prioritarias=prioritarias)
        return f

    def f_torre():
        # P-17.4: Torre (sitemaps + JobPosting). Solo las fichas que la bodega aún no tiene: cada una pesa ~700 KB.
        if not p.get("torre_fichas", 0):
            return [], {"omitida": "sin presupuesto"}
        # Una copia de Torre unida con otra fuente guarda su enlace en `_enlaces`: también cuenta como ya leída.
        conocidos = {u for v in previas or [] if torre.NOMBRE in (v.get("fuentes") or [v.get("fuente")])
                     for u in (v.get("enlace"), v.get("enlace_directo"), *v.get("_enlaces", [])) if u}
        return torre.buscar(Cliente(pausa=(1.0, 2.0)), mapa, hoy=hoy, max_fichas=p["torre_fichas"],
                            dias=cfg["dias_maximos"], conocidos=conocidos, limite_segundos=limite,
                            prioritarias=prioritarias)

    def f_jobgether():
        # P-21.9: agregador de la lista blanca. Solo descubre: entrega el enlace original (Pandapé, Sólides, Comeet…),
        # con los datos de la ficha original, y la comprobación normal decide si se comparte.
        if not p.get("jobgether_fichas", 0):
            return [], {"omitida": "sin presupuesto"}
        conf = cfg.get("jobgether") or {}
        conocidos = {contrato.url_limpia(u) for v in previas or []
                     for u in (v.get("enlace"), v.get("enlace_directo"), *v.get("_enlaces", [])) if u}
        return jobgether.buscar(Cliente(pausa=(1.0, 2.0)), conf.get("consultas") or [], hoy=hoy,
                                paginas=conf.get("paginas", 1), max_fichas=p["jobgether_fichas"],
                                dias=cfg["dias_maximos"], tope_empresa=conf.get("tope_empresa", 3),
                                cache=estado.setdefault("jobgether", {}), conocidos=frozenset(conocidos),
                                prioritarias=prioritarias, limite_segundos=min(limite, conf.get("minutos", 20) * 60))

    filas_ats = ats.leer_lista(ats.RUTA, trabajo / "empresas_ats.csv")
    # Open Seat (17 nov) y, desde v44, RemotosLatam y WeRemoto: listas de empresas que contratan en LATAM con su portal.
    # Solo se toman las empresas (sus avisos nunca); sus portales se leen con ats.py (ficha completa y cierres).
    de_listas = set()
    if faltantes:
        for etiqueta in ("Open Seat", "Tableros LATAM"):
            salud[etiqueta] = {"omitida": MOTIVO_FALTANTES}
    elif not solo_mapa:
        def lista_open_seat():
            filas, stats = open_seat.tableros(Cliente(pausa=(0, 0)), hoy)
            return filas, {"Open Seat": stats}

        def lista_tableros():
            return tableros_latam.tableros(Cliente(pausa=(0.6, 1.2)), hoy, limite_segundos=90)

        nuevas_todas = []
        for etiqueta, leer in (("Open Seat", lista_open_seat), ("Tableros LATAM", lista_tableros)):
            try:
                t0 = time.monotonic()
                filas_lista, por_origen = leer()
                conocidas = {(f["sistema"], f["slug"].lower()) for f in filas_ats}
                nuevas = [f for f in filas_lista if (f["sistema"], f["slug"].lower()) not in conocidas]
                filas_ats = filas_ats + nuevas
                nuevas_todas += nuevas
                de_listas |= {(f["sistema"], f["slug"].lower()) for f in filas_lista}
                for origen, datos in por_origen.items():
                    salud[origen] = dict(datos, nuevos=sum(1 for f in nuevas if f.get("origen") == origen),
                                         segundos=round(time.monotonic() - t0))
            except Exception as e:  # noqa: BLE001 — sin estas listas siguen los portales de siempre
                salud[etiqueta] = {"error": f"{type(e).__name__}: {e}"[:300]}
        if nuevas_todas:
            ats.guardar_lista(ats.leer_lista(trabajo / "empresas_ats.csv") + nuevas_todas, trabajo / "empresas_ats.csv")

    def f_ats():
        filas = filas_ats
        if cfg.get("control_dirigido"):
            empresas = {normalizar.empresa(x) for x in cfg.get("empresas_objetivo",[])}
            # Las de las listas (Open Seat, tableros LATAM) se leen aunque aún no hayan traído vacantes de los cargos.
            filas = [f for f in filas if normalizar.empresa(f.get("empresa","")) in empresas
                     or (f["sistema"], f["slug"].lower()) in de_listas]
            if not filas:
                return [], set(), {"omitida": "modo dirigido: aún no hay portales asociados a los cargos"}
        return ats.buscar(Cliente(pausa=(0.05, 0.2)), filas, limite_segundos=limite, prioritarias=prioritarias)

    fuentes = [("LinkedIn", f_linkedin), ("Indeed", f_indeed), ("LinkedIn (Apify)", f_apify),
               ("Tableros remotos", f_remotos), ("Get on Board", f_getonbrd), ("Portales de empresas", f_ats),
               (medicion_apify.SALUD_PUBLICACIONES, f_publicaciones), ("Computrabajo", f_computrabajo),
               ("Elempleo", f_elempleo), (jobint.NOMBRE, f_jobint), (infojobs.NOMBRE, f_infojobs),
               (tecnoempleo.NOMBRE, f_tecnoempleo),
               *[(n, f_sitemap(n)) for n in sitemaps_empleo.SITIOS], (torre.NOMBRE, f_torre),
               (jobgether.NOMBRE, f_jobgether)]
    if faltantes:
        for n in OMITIDAS_FALTANTES:
            salud[n] = {"omitida": MOTIVO_FALTANTES}
        fuentes = [(n, f) for n, f in fuentes if n not in OMITIDAS_FALTANTES]
    with ThreadPoolExecutor(max(11, len(fuentes))) as ex:  # un hilo por fuente: ninguna espera a otra
        tareas = {n: ex.submit(correr, n, f) for n, f in fuentes}
        resultados = {n: t.result() for n, t in tareas.items()}
    crudas, empresas = [], set()
    for n, r in resultados.items():
        if not r:
            continue
        crudas.extend(r[0])
        if n == "Tableros remotos" and not cfg.get("control_dirigido"):
            empresas |= set(r[1])
    ats_crudas = resultados.get("Portales de empresas") or [[], set(), {}]
    enlaces_ats = {c["enlace"] for c in ats_crudas[0]}
    empresas_leidas = ats_crudas[1] if len(ats_crudas) == 3 else set()
    # Empresas de LinkedIn e Indeed con cargos del mapa: candidatas a tener portal propio
    for c in crudas:
        if c.get("fuente") in ("LinkedIn", "Indeed", "LinkedIn (Apify)", publicaciones_apify.NOMBRE) and c.get("empresa") and familias.clasificar(c["titulo"]):
            empresas.add(c["empresa"])
    # Descubrir portales nuevos con los nombres de empresas que trajeron las demás fuentes
    nuevos = []
    try:
        t0 = time.monotonic()
        if faltantes:
            salud["Descubrir portales"] = {"omitida": MOTIVO_FALTANTES}
        else:
            nuevos, probadas = ats.descubrir(Cliente(pausa=(0.05, 0.15)), sorted(empresas), estado["ats_probadas"],
                                             p["empresas_por_probar"], hoy, filas_ats)
            salud["Descubrir portales"] = {"empresas_probadas": probadas, "portales_nuevos": len(nuevos),
                                           "segundos": round(time.monotonic() - t0)}
    except Exception as e:  # noqa: BLE001
        salud["Descubrir portales"] = {"error": str(e)[:300]}
    ats.guardar_lista(ats.leer_lista(trabajo / "empresas_ats.csv") + nuevos, trabajo / "empresas_ats.csv")
    return crudas, enlaces_ats, empresas_leidas, salud


def _sirve_a_perfiles(v):
    """Contrato v24 (solo modo panel): un aviso de fuera de LATAM y España se conserva si nombra un país que algún
    perfil necesita (residencia, mudanza, permiso o ciudad), o si pide una franja horaria que le sirve a algún perfil
    (P-16.5: `franja_utc` cerca de su zona; sin ella, v49: aviso sin país y perfil que marcó horario)."""
    cfg = config()
    objetivo = set(cfg.get("paises_objetivo_mundo") or [])
    if objetivo & set(v.get("paises_mundo") or []):
        return True
    # P-16.5: una remota con franja horaria y sin requisito de lugar, si algún perfil remoto vive (o marcó una zona) a
    # 3 h o menos de ella.
    if v.get("modalidad") == "remoto" and paises.franja_cerca(v.get("franja_utc"), cfg.get("zonas_objetivo") or ()):
        return True
    # Contrato v49: la franja horaria solo abre un aviso que no nombra país (nota «por zona horaria»).
    return bool(cfg.get("acepta_horario") and v.get("zona_utc") and paises.abiertos(v)[2])


def limpiar(previas, crudas, hoy, dias_maximos, enlaces_ats, empresas_leidas, consulta="", retiradas=None):
    """Convierte, junta con lo anterior, quita viejas y cerradas. Devuelve (vacantes, títulos sin familia, conteos)."""
    sin_familia = Counter()
    nuevas, fuera, descartes = [], [], Counter()
    def retirar(v, estado, razon):
        if retiradas is not None:
            retiradas.append((v, estado, razon))
    for c in crudas:
        v = vacante.crear(c.get("titulo"), c.get("empresa"), c.get("enlace"), c.get("fuente", ""),
                          ubicacion=c.get("ubicacion", ""), descripcion=c.get("descripcion", ""), fecha=c.get("fecha", ""),
                          remoto=c.get("remoto"), enlace_directo=c.get("enlace_directo", ""), hoy=hoy,
                          consulta=consulta, publicada_en=c.get("publicada_en", ""),
                          fecha_origen=c.get("fecha_origen", ""))
        if v is None:
            if c.get("titulo") and enlaces.sirve(c.get("enlace", "")) and not familias.clasificar(c["titulo"]):
                sin_familia[normalizar.titulo_base(c["titulo"])] += 1
                descartes["sin familia en el mapa"] += 1
            else:
                descartes["sin enlace donde postular"] += 1
            continue
        if not v["paises"] and not _sirve_a_perfiles(v):
            fuera.append(v)
            continue
        nuevas.append(v)
    limite = (date.fromisoformat(hoy) - timedelta(days=dias_maximos)).isoformat()
    previas_validas = []
    for v in previas:
        motivo = calidad.motivo(v["titulo"], v["enlace"], v.get("fuente", ""))
        if motivo:
            descartes[motivo] += 1
            retirar(v, "archived", motivo)
        else:
            previas_validas.append(vacante.reetiquetar(dict(v)))
    # Una copia que ahora dice "fuera de la cobertura" para un enlace ya guardado es un cambio real de esa fuente:
    # se une para reemplazar su observación anterior; si nada más respalda la vacante, sale abajo sin países.
    conocidos = {contrato.url_limpia(u) for v in previas_validas
                 for u in (v.get("enlace"), v.get("enlace_directo"), *v.get("_enlaces", [])) if u}
    for v in fuera:
        if {contrato.url_limpia(u) for u in (v["enlace"], v["enlace_directo"]) if u} & conocidos:
            nuevas.append(v)
        else:
            descartes["no se puede aplicar desde LATAM"] += 1
    vistas_hoy = {v["id"] for v in nuevas}
    todas = vacante.juntar(previas_validas + nuevas)
    ids_unidos = {v["id"] for v in todas}
    destinos = {identificador: v["id"] for v in todas for identificador in v.get("_ids_fusionados", [])}
    for v in previas_validas:
        if v["id"] not in ids_unidos:
            retirar(dict(v, duplicada_de=destinos.get(v["id"])), "archived", "fusionada con otra fuente")
    salida = []
    for v in todas:
        if _fecha_de(v) and _fecha_de(v) < limite:
            descartes["más de %d días" % dias_maximos] += 1
            retirar(v, "archived", "fuera de la ventana de búsqueda")
            continue
        # Portal de la empresa leído hoy y el aviso ya no está: se cerró
        de_portal = any(enlaces.tipo(u) == "original" for u in (v["enlace"], v["enlace_directo"]))
        if de_portal and v["empresa"] in empresas_leidas and v["id"] not in vistas_hoy and \
                not ({v["enlace"], v["enlace_directo"]} & enlaces_ats):
            descartes["cerrada en el portal de la empresa"] += 1
            retirar(v, "closed", "ausente de un listado completo de la empresa")
            continue
        # 17 nov (caso Danna): en modo panel se conservan también las de los países de los perfiles (EE. UU., Emiratos,
        # Europa…). La admisión ya las dejaba pasar (v24), pero aquí se archivaban al final y nunca llegaban a nadie.
        if not v.get("paises") and not _sirve_a_perfiles(v):
            retirar(v, "archived", "sin elegibilidad regional")
            continue
        salida.append(v)
    return salida, sin_familia, descartes


PRUEBA = {"minutos_por_fuente": 3, "linkedin_busquedas": 6, "linkedin_fichas": 8, "indeed_busquedas": 2,
          "apify_busquedas": 2, "remotos_paginas": 8, "empresas_por_probar": 5,
          "getonbrd_busquedas": 3, "getonbrd_paginas": 4, "hireline_fichas": 4, "magneto_fichas": 4,
          "trabajando_fichas": 4, "tecoloco_fichas": 4, "torre_fichas": 4, "jobgether_fichas": 4, "jobint_busquedas": 6,
          "infojobs_busquedas": 2, "tecnoempleo_busquedas": 2, "tecnoempleo_fichas": 4,
          "infojobs_api_busquedas": 2, "infojobs_api_fichas": 4}


def correr(salida, modo="diario", consulta=None, pais=None, hoy=None, prueba=False):
    """Una búsqueda completa, con la memoria de la normalización activa solo mientras dura (P-12.2)."""
    with normalizar.con_memoria():
        return _correr(salida, modo, consulta, pais, hoy, prueba)


def _correr(salida, modo, consulta, pais, hoy, prueba):
    inicio = time.monotonic()
    inicio_utc = tiempos.ahora()
    cfg = config()
    if prueba:
        cfg["presupuestos"].update(PRUEBA)
        cfg["apify"]["actor_linkedin"] = ""
        cfg["apify"]["publicaciones_por_dia"] = 0
    hoy = hoy or datetime.now(timezone(timedelta(hours=-5))).date().isoformat()
    if not prueba and not consulta:
        from buscador import supabase
        supabase.exigir_conexion()
    usar_central = not prueba and os.environ.get("ESTADO_SUPABASE_ACTIVO", "").lower() == "true"
    usar_catalogo = usar_central or modo == "incremental" or os.environ.get("CATALOGO_ACTIVO", "").lower() == "true"
    if usar_catalogo and not prueba:
        from buscador import supabase
        supabase.exigir_catalogo()
    salida = Path(salida)
    trabajo = salida / "trabajo"
    central = None
    if usar_central:
        from buscador.estado_operativo import Central
        central = Central(_leer_json(trabajo / "apify_presupuesto.json", {}),
                          lambda datos: _guardar_json(trabajo / "apify_presupuesto.json", datos))
    def recuperar_cola(nombre, archivo):
        local = _leer_json(trabajo / archivo, {})
        guardar = lambda datos: _guardar_json(trabajo / archivo, datos)
        return central.cola(nombre, local, guardar) if central else (local, guardar)
    pendientes_catalogo, guardar_catalogo = recuperar_cola("catalogo", "pendientes_catalogo.json")
    pendientes_v1, guardar_v1 = recuperar_cola("ofertas", "pendientes_supabase.json")
    pendientes_registro, guardar_registro = recuperar_cola("registro", "pendientes_registro.json")
    estado = _leer_json(trabajo / "estado.json", {})
    cobertura.configurar_rendimiento(estado.get("rendimiento"))  # contrato v40
    previas = _leer_json(trabajo / "bodega.json.gz", [])
    salud_anterior = _leer_json(salida / "datos" / "salud.json", {})
    memoria_db = {}
    lote_previo = _leer_json(trabajo / "lote_entrega.json", {})
    if central:
        from buscador import supabase
        canonico = supabase.leer_lote(hoy)
        for rol, lista in lote_previo.get("elegidas", {}).items() if lote_previo.get("fecha") == hoy else []:
            ids = {v["id"] for filas in canonico["elegidas"].values() for v, _ in filas}
            canonico["elegidas"].setdefault(rol, []).extend((v, g) for v, g in lista if v["id"] not in ids)
        lote_previo = canonico
        lote_previo = central.cargar_lote(hoy, lote_previo)
    def guardar_lote(datos):
        _guardar_json(trabajo / "lote_entrega.json", datos)
        if central:
            central.guardar_lote(datos)
    control_central = central.control_apify(hoy, *_topes_apify(cfg)) if central else None
    if control_central:
        control_central.repartir()  # P-21.38: lo que queda del mes repartido entre sus días
    argumentos_central = {"control_apify": control_central} if central else {}
    # Contrato v43: una pasada horaria arma lote solo si el panel lo pide (configuración confirmada hoy después del
    # lote); entonces lee también lo entregado hoy en Supabase, como la diaria, para no repetir nada.
    completar_lote = modo == "incremental" and bool((_config_operativa or {}).get("completar_lote"))
    if usar_catalogo and not prueba and not consulta and (modo != "incremental" or completar_lote):
        from buscador import supabase
        memoria_db, lote_db = supabase.leer_entregas(hoy)
        for rol, lista in lote_previo.get("elegidas", {}).items() if lote_previo.get("fecha") == hoy else []:
            existentes = {v["id"] for v, _ in lote_db["elegidas"].get(rol, [])}
            lote_db["elegidas"].setdefault(rol, []).extend((v, g) for v, g in lista if v["id"] not in existentes)
        from buscador import entrega
        recuperables = {h for lista in lote_db["elegidas"].values() for v, _ in lista for h in entrega.huellas(v)}
        if any(u not in recuperables for u in lote_db.pop("v1_sin_registro_hoy", [])):
            raise RuntimeError("Hay filas históricas de hoy sin registro de selección ni lote recuperable. "
                               "Recuperar el estado de trabajo/artefacto y completar el registro antes de continuar; "
                               "no se inició otra selección ni búsqueda.")
        lote_previo = lote_db
    # Lo ya registrado hoy es inmutable: la entrega recibe una copia que ningún paso intermedio (verificación,
    # refuerzo) puede alterar.
    lote_registrado = deepcopy(lote_previo)
    if central:
        _guardar_json(trabajo / "lote_entrega.json", lote_previo)
        memoria_db.update(central.recuperar_pendientes(pendientes_v1, guardar_v1, pendientes_registro, guardar_registro))
    if modo == "inicial":
        estado = {k: v for k, v in estado.items() if k not in ("linkedin", "indeed", "apify")}
    solo = None
    # P-20.6: un solo ritmo de LinkedIn para toda la corrida (búsqueda y refuerzo): si se devuelve, sigue devuelto.
    ritmo_linkedin = linkedin_publico.Ritmo(cfg.get("linkedin_ritmo"))
    if modo == "incremental":
        from buscador import incremental
        crudas, enlaces_ats, leidas, salud = incremental.recoger(cfg, estado, hoy, trabajo, previas=previas)
    elif consulta:
        # Búsqueda profunda: las familias que coinciden con el texto, o una familia temporal con el texto tal cual
        base = normalizar.titulo_base(consulta)
        solo = [f for f in familias.mapa() if base in f["_titulos"]["exacto"] or base in f["_titulos"]["similar"]
                or normalizar.contiene_frase(normalizar.titulo_base(f["nombre"]), base)]
        if not solo:
            solo = [{"id": "consulta", "consultas": [consulta], "nombre": consulta}]
        if pais:
            cfg["paises_activos"] = [pais]
        estado_busqueda = {}  # una búsqueda profunda no mueve la rotación de la noche
        crudas, enlaces_ats, leidas, salud = recoger(cfg, dict(estado_busqueda, ats_probadas=estado.get("ats_probadas", {}),
                                                                remotos_cache=estado.get("remotos_cache", {})),
                                                      hoy, trabajo, solo_mapa=solo, ritmo=ritmo_linkedin,
                                                      **argumentos_central)
    else:
        etapa(f"Buscar en las fuentes ({modo})")
        crudas, enlaces_ats, leidas, salud = recoger(cfg, estado, hoy, trabajo, previas=previas, ritmo=ritmo_linkedin,
                                                     **argumentos_central)
    etapa(f"Limpiar {len(crudas)} avisos nuevos y {len(previas)} guardados")
    retiradas = []
    vacantes, sin_familia, descartes = limpiar(previas, crudas, hoy, cfg["dias_maximos"], enlaces_ats, leidas,
                                               consulta=consulta or "", retiradas=retiradas)
    if not consulta:
        cobertura.medir(estado, crudas, vacantes, hoy)  # contrato v40: qué trajo cada búsqueda, para la siguiente
    from buscador import verificar_enlaces
    cache_enlaces = leer_verificacion(trabajo)
    # Contrato v39: las fichas de LinkedIn leídas en esta búsqueda ya comprueban sus enlaces (abiertas o cerradas).
    fichas_incorporadas = verificar_enlaces.incorporar(vacantes, cache_enlaces, linkedin_publico.FICHAS)
    indeed_incorporadas = verificar_enlaces.incorporar(vacantes, cache_enlaces, indeed.VISTAS)  # contrato v41
    # Contrato v50 (decisión de Oscar): lo que la búsqueda de InfoJobs mostró hoy cuenta como comprobado 24 h.
    infojobs_incorporadas = verificar_enlaces.incorporar(vacantes, cache_enlaces, infojobs.VISTAS) + \
        verificar_enlaces.incorporar(vacantes, cache_enlaces, infojobs.FICHAS)  # modo API: fichas leídas hoy
    portales_incorporadas = verificar_enlaces.incorporar(  # contrato v42: listado hoy en el portal de la empresa
        vacantes, cache_enlaces, verificar_enlaces.vistas_en_portales(enlaces_ats))
    # P-21.26 (punto 8): fichas leídas hoy por Computrabajo y por las fuentes con JobPosting (Elempleo, Tecnoempleo…).
    fichas_portales_incorporadas = verificar_enlaces.incorporar(vacantes, cache_enlaces, jobposting.FICHAS)
    entregadas_revision = _leer_json(trabajo / "entregadas.json", {})
    entregadas_revision.update(memoria_db)
    cfg_revision = dict(cfg.get("verificacion_enlaces", {}))
    if prueba:
        cfg_revision.update(vacantes_por_corrida=12, vacantes_por_captura=12, segundos_corrida=30, segundos_captura=30)
    clave_n, clave_s = (("vacantes_por_captura", "segundos_captura") if modo == "incremental"
                        else ("vacantes_por_corrida", "segundos_corrida"))
    cfg_revision.setdefault(clave_n, 40 if modo == "incremental" else 300)
    cfg_revision.setdefault(clave_s, 90 if modo == "incremental" else 240)
    resumen_revision = {}
    revision_corrida = {"llamadas": 0, "programadas": 0,  # contrato v51: toda la corrida, no solo la última llamada
                        **{clave: Counter() for clave in SUMAS_COMPROBACION}}  # P-17.7 y P-19.9 (cifras)
    from buscador import entrega
    config_entrega = entrega.config()
    roles_actuales = config_entrega["roles"]
    # Contrato v48: en «Buscar ahora» la primera comprobación deja estos segundos a lo que traigan refuerzo y rescate.
    # P-11.1b (28 nov): la búsqueda de la mañana también deja `SEGUNDOS_POR_REFUERZO` por ronda de refuerzo, y cada
    # llamada posterior usa como mucho eso: la primera gastaba todo el plazo y las 143 vacantes nuevas del refuerzo
    # (casi todas de LinkedIn, en español y sin descripción) se quedaban sin abrir. El tope total no cambia; si nadie
    # tiene faltantes el refuerzo no corre y esos segundos no se usan (ese día ya no hacen falta). El tope por llamada
    # vale también para el rescate y los posts, que vienen después. Solo en modo panel; nunca más de la mitad.
    rondas_refuerzo = (cfg.get("refuerzo", {}).get("rondas", 0)
                       if modo != "incremental" and not consulta and not prueba
                       and any(r.get("_perfiles") for r in roles_actuales) else 0)
    tope_posterior = None if "reserva_segundos" in cfg_revision or not rondas_refuerzo else SEGUNDOS_POR_REFUERZO
    reserva = cfg_revision.pop("reserva_segundos",
                               min(SEGUNDOS_POR_REFUERZO * rondas_refuerzo, cfg_revision[clave_s] / 2))
    fase = {"motivo": "diaria"}  # P-12.3: de dónde viene cada llamada, solo para el registro (texto fijo)

    def comprobar_destinos(lista):
        with tramo(f"Comprobar enlaces, llamada {revision_corrida['llamadas'] + 1} ({fase['motivo']})") as cifras:
            salida = _comprobar_destinos(lista, cifras)
        return salida

    def _comprobar_destinos(lista, cifras):
        nonlocal resumen_revision, reserva
        t0 = time.monotonic()
        usar = dict(cfg_revision, **{clave_s: max(0, cfg_revision[clave_s] - reserva)}) if reserva else cfg_revision
        if not reserva and tope_posterior and revision_corrida["llamadas"]:
            usar = dict(cfg_revision, **{clave_s: min(cfg_revision[clave_s], tope_posterior)})
        reserva = 0
        resumen_revision = verificar_enlaces.preparar(lista, entregadas_revision, hoy, cache_enlaces,
            lote=lote_previo, incremental=modo == "incremental", cfg=usar, medir=tramo)
        cifras["vacantes"] = len(lista)
        cifras["comprobadas"] = resumen_revision["candidatas_programadas"]
        cifras["por_necesidad"] = resumen_revision.get("por_necesidad", 0)
        cfg_revision[clave_n] = max(0, cfg_revision[clave_n] - resumen_revision["candidatas_programadas"])
        revision_corrida["llamadas"] += 1
        revision_corrida["programadas"] += resumen_revision["candidatas_programadas"]
        for clave in SUMAS_COMPROBACION:
            revision_corrida[clave].update(resumen_revision.get(clave, {}))
        cifras["descripciones_ganadas"] = resumen_revision.get("descripciones", {}).get("ganadas", 0)
        cfg_revision[clave_s] = max(0, cfg_revision[clave_s] - (time.monotonic() - t0))
        guardar_verificacion(trabajo, cache_enlaces)
        # También sincronizar cierres de seleccionadas que ya salieron del inventario activo.
        ids_lista = {v["id"] for v in lista}
        if lote_previo.get("fecha") == hoy:
            for grupo in lote_previo.get("elegidas", {}).values():
                for historica, _ in grupo:
                    if historica["id"] not in ids_lista:
                        actual = vacante.reetiquetar(dict(historica))
                        verificar_enlaces.anotar(actual, cache_enlaces)
                        if actual["verificacion"]["estado"] == "rechazada":
                            razon = actual["verificacion"]["motivo"]
                            retiradas.append((actual, "closed" if razon == "vacante cerrada" else "archived", razon))
        salida_verificada = []
        for v in lista:
            rol, _ = entrega.rol_de(v, roles_actuales)
            v["rol_entrega_actual"] = rol["id"] if rol else ""
            revision = v["verificacion"]
            if revision["estado"] == "rechazada":
                razon = revision["motivo"]
                retiradas.append((v, "closed" if razon == "vacante cerrada" else "archived", razon))
                descartes[razon] += 1
            else:
                salida_verificada.append(v)
        return salida_verificada
    if cfg.get("decisiones_operador"):
        from buscador import confirmar_ubicacion
        salud["Decisiones del operador"] = {"aplicadas": confirmar_ubicacion.aplicar_operador(vacantes, cfg["decisiones_operador"])}
    etapa("Confirmar ubicaciones desde la ficha")
    if modo != "incremental" and not consulta and not prueba and cfg.get("confirmar_ubicacion", {}).get("fichas_por_corrida"):
        # Contrato v16: antes de dejar una vacante «por confirmar», leer el país en los datos estructurados de su ficha.
        from buscador import confirmar_ubicacion
        memoria_fichas = _leer_json(trabajo / "ubicacion_fichas.json", {})
        try:
            salud["Ubicación desde la ficha"] = confirmar_ubicacion.confirmar(
                vacantes, memoria_fichas, hoy, {f for r in roles_actuales for f in r["familias"]},
                maximo=cfg["confirmar_ubicacion"]["fichas_por_corrida"],
                segundos=cfg["confirmar_ubicacion"].get("segundos", 180))
        except Exception as e:  # noqa: BLE001 — confirmar es una ayuda; nunca tumba la noche
            salud["Ubicación desde la ficha"] = {"error": f"{type(e).__name__}"}
        limite = (date.fromisoformat(hoy) - timedelta(days=confirmar_ubicacion.VIGENCIA_DIAS * 2)).isoformat()
        _guardar_json(trabajo / "ubicacion_fichas.json", {u: d for u, d in memoria_fichas.items() if d.get("fecha", "") >= limite})
    vacantes = comprobar_destinos(vacantes)
    refuerzos = []
    posts_nuevos = []
    etapa("Refuerzo de cargos con faltantes")
    if modo != "incremental" and not consulta and not prueba and cfg.get("refuerzo", {}).get("rondas", 0):
        from buscador import entrega, refuerzo
        entregadas = _leer_json(trabajo / "entregadas.json", {})
        entregadas.update(memoria_db)
        def incorporar(anteriores, nuevas):
            with tramo(f"Incorporar ({fase['motivo']})", nuevas=len(nuevas)):
                resultado, sin_mapa, razones = limpiar(anteriores, nuevas, hoy, cfg["dias_maximos"], set(), set(),
                                                      retiradas=retiradas)
                sin_familia.update(sin_mapa)
                descartes.update(razones)
                # P-21.26 (punto 8): las fichas que leyó el refuerzo (Computrabajo, Elempleo) también comprueban.
                verificar_enlaces.incorporar(resultado, cache_enlaces, jobposting.FICHAS)
            return comprobar_destinos(resultado)

        def buscar_ronda(mapa, ronda):
            fase["motivo"] = f"refuerzo, ronda {ronda}"
            with tramo(f"Refuerzo, ronda {ronda}: buscar en las fuentes") as cifras:
                crudas, salud_ronda = refuerzo.buscar(mapa, _paises_activos(cfg), estado, hoy, ronda,
                                                      cfg["refuerzo"], cfg["dias_maximos"], ritmo=ritmo_linkedin)
                cifras["avisos"] = len(crudas)
            return crudas, salud_ronda
        vacantes, refuerzos = refuerzo.completar(
            vacantes, entregadas, hoy, entrega.config(), cfg["refuerzo"], mapa_busqueda(),
            buscar_ronda, incorporar,
            iniciales=lote_previo.get("elegidas", {}) if lote_previo.get("fecha") == hoy else None, medir=tramo)
        if cfg.get("control_dirigido") and os.environ.get("APIFY_TOKEN"):
            from buscador.fuentes import linkedin_apify
            control = control_central or _presupuesto_local(cfg, trabajo, hoy)
            # P-21.17: la marca de la recuperación única de posts (también en Supabase) y, si se hizo hoy en otra
            # corrida, lo que reservó aparte vuelve al ritmo del día de esta.
            marca_recuperacion = refuerzo.MarcaRecuperacion(estado, *_marca_durable(usar_catalogo and not prueba))
            control.diario += marca_recuperacion.ritmo_extra(hoy)
            # P-21.38: lo mismo con la semilla de reclutadores (su propio tope): si corrió hoy, no le quita el día.
            from buscador import semilla_reclutadores
            marca_semilla = _marca_semilla(usar_catalogo and not prueba)
            control.diario += semilla_reclutadores.ritmo_extra(marca_semilla, hoy)
            control.diario = min(control.mensual, control.diario)  # la reserva central exige día ≤ mes (SQL 023)

            def buscar_apify(combinaciones):
                with tramo("Rescate con Apify: buscar", busquedas=len(combinaciones)):
                    return _buscar_apify(combinaciones)

            def _buscar_apify(combinaciones):
                return linkedin_apify.buscar(Cliente(), cfg["apify"]["actor_linkedin"], combinaciones, {}, hoy,
                                             presupuesto=len(combinaciones), max_dias=cfg["dias_maximos"],
                                             limite_segundos=600, control_gasto=control, max_por_busqueda=10,
                                             tope_consulta_usd=cfg["apify"].get("tope_consulta_usd", 0.025),
                                             build=cfg["apify"].get("build_linkedin", "0.0.61"), ordenar=False)
            try:
                fase["motivo"] = "rescate Apify"
                with tramo("Rescate con Apify"):
                    vacantes, salud[medicion_apify.SALUD_RESCATE] = refuerzo.rescate_apify(
                        vacantes, entregadas, hoy, entrega.config(), mapa_busqueda(), buscar_apify, incorporar,
                        iniciales=lote_previo.get("elegidas", {}) if lote_previo.get("fecha") == hoy else None,
                        max_busquedas=cfg["apify"].get("rescate_busquedas", 0))  # P-16.2: 0 = apagado
            except Exception as e:  # noqa: BLE001 — el rescate nunca tumba la noche
                salud[medicion_apify.SALUD_RESCATE] = {"error": f"{type(e).__name__}: {e}"[:300]}
            # Contrato v11 y P-16.2: posts de LinkedIn para quien sigue bajo el mínimo, con el crédito del día de Apify.
            maximo_posts = cfg["apify"].get("posts_rescate", 0)
            if maximo_posts > 0 and not prueba:
                from buscador import reclutadores
                roles_hoy = entrega.config()["roles"]
                # P-20.3: registro privado de reclutadores (Supabase, solo con el catálogo activo): sus enlaces nunca
                # salen de la tabla `reclutadores`. «Le sirve a algún perfil» = la regla del panel (`_encaja`).
                autores = reclutadores.Seguimiento(
                    cfg["apify"], hoy, reclutadores.Registro.abrir() if usar_catalogo else None,
                    sirve=lambda v: any(_encaja(v, rol, roles_hoy) for rol in roles_hoy))

                def buscar_posts(consultas, validas, empresas_pais=None, region=False):
                    with tramo("Posts de LinkedIn: buscar" + (" por región" if region else ""), consultas=len(consultas)):
                        return _buscar_posts(consultas, validas, empresas_pais, region)

                def _buscar_posts(consultas, validas, empresas_pais=None, region=False, actor=None, **extra):
                    # P-20.2: las consultas por región toman su parte fija del día (`posts_region_posts`, con
                    # `posts_region_por_consulta` cada una); las de cargo, lo que quede, sin correr por migajas.
                    # P-20.3: el seguimiento de autores usa lo mismo con su actor, build, máximo y posts por autor.
                    # P-21.17: la recuperación única cambia aquí su control (la reserva aparte), sus días y su máximo.
                    opciones = {"build": cfg["apify"].get("build_publicaciones") or None, "control_gasto": control,
                                "max_dias": cfg["dias_maximos"],
                                **publicaciones_apify.opciones_posts(cfg["apify"], region), **extra}
                    # P-16.6: completar gratis cada post con su ficha formal (enlace, catálogo o portal de la empresa).
                    with posts_completar.de_corrida(vacantes, hoy, trabajo, cfg["apify"]) as completador:
                        return publicaciones_apify.buscar_posts(Cliente(), actor or cfg["apify"].get("actor_publicaciones", ""),
                                                                consultas, validas, hoy,
                                                                empresas_pais=empresas_pais, completador=completador,
                                                                al_valer=autores.observador.anotar, **opciones)
                fase["motivo"] = "posts de reclutadores"
                with tramo("Posts de reclutadores"):  # nunca lanza: lo que falle queda en sus cifras
                    vacantes, posts_autores = autores.seguir(
                        vacantes, entregadas, entrega.config(), _buscar_posts, incorporar, control,
                        iniciales=lote_previo.get("elegidas", {}) if lote_previo.get("fecha") == hoy else None)
                try:  # los posts traen el perfil o correo de quien publicó: solo van a Supabase, nunca a `trabajo/`
                    fase["motivo"] = "posts"
                    with tramo("Posts de LinkedIn"):
                        vacantes, salud[medicion_apify.SALUD_POSTS], posts_nuevos = refuerzo.rescate_posts(
                            vacantes, entregadas, hoy, entrega.config(), mapa_busqueda(), buscar_posts, incorporar,
                            iniciales=lote_previo.get("elegidas", {}) if lote_previo.get("fecha") == hoy else None,
                            max_consultas=cfg["apify"].get("posts_consultas", 12),
                            regiones=cfg["apify"].get("posts_region") or [])
                except Exception as e:  # noqa: BLE001
                    salud[medicion_apify.SALUD_POSTS] = {"error": f"{type(e).__name__}: {e}"[:300]}
                recuperacion = cfg["apify"].get("posts_recuperacion") or {}
                if refuerzo.recuperacion_pendiente(marca_recuperacion, recuperacion):
                    # P-21.17: una sola vez, los posts publicados en la ventana de quien va bajo su meta (su mayor
                    # «antigüedad máxima de publicación», hasta 30 días), con su reserva aparte (no toca el ritmo del
                    # día). Sus autores entran al registro por la regla normal.
                    iniciales_hoy = lote_previo.get("elegidas", {}) if lote_previo.get("fecha") == hoy else None

                    def correr_recuperacion(aparte):
                        def buscar_recuperacion(consultas, validas, empresas_pais=None, region=False):
                            extra = {"control_gasto": aparte, "dias": recuperacion["dias"]}
                            if region:
                                extra.update(maximo=recuperacion.get("region_posts", 120),
                                             por_consulta=recuperacion.get("region_por_consulta", 20))
                            with tramo("Posts de LinkedIn: recuperación" + (" por región" if region else ""),
                                       consultas=len(consultas)):
                                return _buscar_posts(consultas, validas, empresas_pais, region, **extra)
                        return refuerzo.rescate_posts(
                            vacantes, entregadas, hoy, entrega.config(), mapa_busqueda(), buscar_recuperacion,
                            incorporar, iniciales=iniciales_hoy, max_consultas=cfg["apify"].get("posts_consultas", 12),
                            regiones=cfg["apify"].get("posts_region") or [])
                    try:
                        fase["motivo"] = "posts: recuperación"
                        recuperacion = dict(recuperacion, dias=refuerzo.dias_recuperacion(
                            vacantes, entregadas, hoy, entrega.config(), iniciales_hoy, recuperacion.get("tope_dias", 30)))
                        with tramo("Posts de LinkedIn: recuperación", dias=recuperacion["dias"]):
                            vacantes, salud[medicion_apify.SALUD_RECUPERACION], posts_recuperados = refuerzo.recuperar_posts(
                                marca_recuperacion, control, hoy, recuperacion, correr_recuperacion)
                        posts_nuevos = reclutadores.unir_posts(posts_nuevos, posts_recuperados)
                    except Exception as e:  # noqa: BLE001 — la recuperación nunca tumba la noche
                        salud[medicion_apify.SALUD_RECUPERACION] = {"error": f"{type(e).__name__}: {e}"[:300]}
                posts_nuevos = reclutadores.unir_posts(posts_autores, posts_nuevos)
                medir_posts_sin_dato(salud, posts_nuevos, roles_hoy)
                # P-20.3: altas, bajas y borrados con las ofertas válidas de esta corrida; nunca lanza.
                salud[medicion_apify.SALUD_RECLUTADORES] = dict(autores.guardar(),
                                                                **semilla_reclutadores.cifras_salud(marca_semilla))
    if not prueba and not consulta and not vacantes and not retiradas:
        raise RuntimeError("La búsqueda no produjo un catálogo válido; se conserva el estado anterior.")
    _guardar_json(trabajo / "bodega.json.gz", vacantes, comprimido=True)
    _guardar_json(trabajo / "estado.json", estado)
    resumen_catalogo = None
    if usar_catalogo and not prueba:
        from buscador import catalogo, supabase
        # Memoria auxiliar de lo confirmado (huellas, sin datos de clientes): evita reescribir todo el catálogo cada hora.
        sincronizado = _leer_json(trabajo / "catalogo_sincronizado.json.gz", {})
        sincronizado = sincronizado if isinstance(sincronizado, dict) else {}
        resumen_catalogo = catalogo.sincronizar(vacantes, retiradas, pendientes_catalogo, supabase.subir_catalogo,
                                               guardar_catalogo, sincronizado=sincronizado)
        _guardar_json(trabajo / "catalogo_sincronizado.json.gz", sincronizado, comprimido=True)
        if not resumen_catalogo.get("pendientes") and not resumen_catalogo.get("errores"):
            resumen_catalogo["identidad"] = supabase.reconciliar_ofertas()
        if posts_nuevos:
            # Contrato v11: los posts van al catálogo privado con `tipo="post"`; el panel los asigna a perfiles con
            # déficit. Si la subida falla se pierden solo esos posts (la noche siguiente se buscan otros).
            filas_posts = [catalogo.fila(p, p.get("vista_en")) for p in posts_nuevos]
            if filas_posts:
                r = dict(supabase.subir_catalogo(filas_posts))
                resumen_catalogo["posts"] = {"enviados": len(filas_posts), "confirmados": len(r.pop("confirmadas", [])),
                                             "errores": len(r.get("errores") or [])}
    reintentos_centrales = {}
    if central and (modo == "incremental" or consulta):
        from buscador import supabase
        for nombre, pendientes, subir, guardar in (
            ("ofertas", pendientes_v1, supabase.subir, guardar_v1),
            ("registro", pendientes_registro, lambda filas: supabase.subir_catalogo(filas, tabla="entregas_diarias"), guardar_registro)):
            resultado = dict(subir(list(pendientes.values())))
            for identificador in resultado.pop("confirmadas", []):
                pendientes.pop(identificador, None)
            guardar(pendientes)
            reintentos_centrales[nombre] = dict(resultado, pendientes=len(pendientes))
        central.limpiar_lotes_confirmados()
    etapa("Entrega del día")
    # Entrega diaria en el formato del contrato (no en una búsqueda profunda; en una prueba no se marca nada ni se sube)
    resumen_entrega = salud_anterior.get("entrega") if modo == "incremental" else None
    historico_entregas = salud_anterior.get("historico_entregas", []) if modo == "incremental" else []
    if not consulta and (modo != "incremental" or completar_lote):
        from buscador import entrega, supabase
        entregadas = _leer_json(trabajo / "entregadas.json", {})
        entregadas.update(memoria_db)
        capturada = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        registrar = None
        if usar_catalogo and not prueba:
            from buscador import catalogo
            def registrar(lote):
                r = catalogo.registrar_seleccion(lote, pendientes_registro,
                    lambda filas: supabase.subir_catalogo(filas, tabla="entregas_diarias"), guardar_registro)
                if central:
                    central.guardar_lote(lote)
                return r
        entregadas_antes = dict(entregadas)
        resumen_entrega = entrega.correr(vacantes, entregadas if not prueba else dict(entregadas), hoy, capturada,
                                         salida / "datos" / "entregas", subir=None if prueba else supabase.subir,
                                         pendientes=pendientes_v1,
                                         persistir=None if prueba else
                                         guardar_v1,
                                         lote=lote_registrado,
                                         persistir_lote=None if prueba else
                                         guardar_lote,
                                         registrar_seleccion=registrar)
        if not prueba:
            _guardar_json(trabajo / "entregadas.json", entregadas)
            historial = _leer_json(trabajo / "metricas_entrega.json", {})
            historico_entregas = entrega.registrar_medicion(historial, resumen_entrega, hoy,
                                                             busqueda_diaria=modo != "incremental")
            _guardar_json(trabajo / "metricas_entrega.json", historial)
        resumen_entrega["fecha"] = hoy
        try:
            resumen_entrega["embudo"] = entrega.embudo(vacantes, entregadas_antes, hoy, resumen=resumen_entrega)
        except Exception as e:  # noqa: BLE001 — el diagnóstico nunca detiene la entrega
            resumen_entrega["embudo"] = {"error": f"{type(e).__name__}"}
    # El lote histórico conserva su snapshot; el estado actual se evalúa aparte con el catálogo y la caché.
    lote_actual = _leer_json(trabajo / "lote_entrega.json", {})
    if lote_actual.get("fecha") == hoy:
        por_id_actual = {v["id"]: v for v in vacantes}
        for v, _, _ in retiradas:
            por_id_actual[v["id"]] = v
        actuales = [dict(por_id_actual.get(v["id"], v)) for lista in lote_actual.get("elegidas", {}).values() for v, _ in lista]
        for v in actuales:
            verificar_enlaces.anotar(v, cache_enlaces)
        resumen_revision["seleccion_del_dia"] = verificar_enlaces.resumen(actuales)
    resumen_revision["rechazos_en_corrida"] = {m: n for m, n in descartes.items() if m in verificar_enlaces.RECHAZOS}
    resumen_revision["fichas_linkedin_incorporadas"] = fichas_incorporadas
    resumen_revision["vistas_indeed_incorporadas"] = indeed_incorporadas
    resumen_revision["vistas_infojobs_incorporadas"] = infojobs_incorporadas
    resumen_revision["vistas_portales_incorporadas"] = portales_incorporadas
    resumen_revision["fichas_portales_incorporadas"] = fichas_portales_incorporadas
    # Contrato v51: `candidatas_programadas` y `por_necesidad` son de la última llamada; esto suma toda la corrida.
    for clave in SUMAS_COMPROBACION:  # solo eran de la última llamada; la suma va en `en_la_corrida`
        resumen_revision.pop(clave, None)
    resumen_revision["en_la_corrida"] = {**revision_corrida,
                                         **medicion.enlaces_de_la_corrida(cache_enlaces, inicio_utc)}
    seleccion_actual = {"fecha": lote_actual.get("fecha"), "roles": {}}
    por_id_vigente = {v["id"]: v for v in vacantes}
    estados_catalogo = {v["id"]: estado for v, estado, _ in retiradas}
    estados_catalogo.update({v["id"]: "archived" if contrato.entregable(v) else "active" for v in vacantes})
    for rol in roles_actuales:
        entradas = []
        for original, _ in lote_actual.get("elegidas", {}).get(rol["id"], []):
            actual = dict(por_id_vigente.get(original["id"], original))
            revision = verificar_enlaces.anotar(actual, cache_enlaces)
            vigente = afinidad_vigente(original, actual, rol, roles_actuales, por_id_vigente)
            entrada = {"id": actual["id"], "catalog_status": estados_catalogo.get(actual["id"], "sin_catalogo"),
                       "afinidad_vigente": vigente,
                       "enlace": actual.get("enlace", ""), "enlace_directo": actual.get("enlace_directo", ""),
                       "verificacion": revision}
            if not vigente and actual["id"] in por_id_vigente:  # 7.G: sigue en el inventario pero ya no encaja
                entrada["motivo_no_encaja"] = motivo_no_encaja(original, rol, roles_actuales)
            entradas.append(entrada)
        seleccion_actual["roles"][rol["id"]] = {"nombre": rol["nombre"], "meta": entrega.meta_de(rol, config_entrega), "vacantes": entradas}
    if isinstance(salud.get("LinkedIn"), dict) and modo != "incremental":
        salud["LinkedIn"].update(ritmo_linkedin.resumen())  # P-20.6: también si se devolvió durante el refuerzo
    apify_medido = None
    if not prueba and not consulta and modo != "incremental":
        apify_medido = _medir_apify(trabajo, hoy, salud, cfg["apify"])
    reporte = {
        "fecha": hoy, "hora_utc": datetime.now(timezone.utc).strftime("%H:%M"), "modo": modo,
        "codigo_commit": os.environ.get("GITHUB_SHA", ""), "ejecucion_id": os.environ.get("GITHUB_RUN_ID", ""),
        "consulta": consulta or "", "pais": pais or "",
        "minutos": round((time.monotonic() - inicio) / 60, 1),
        "vacantes_en_bodega": len(vacantes), "crudas_hoy": len(crudas),
        "nuevas_hoy": sum(1 for v in vacantes if v["visto_primera_vez"] == hoy),
        "fuentes": salud, "descartes": dict(descartes),
        "por_familia": dict(Counter(f["familia"] for v in vacantes for f in v["familias"]).most_common()),
        "por_pais": dict(Counter(p for v in vacantes for p in v["paises"]).most_common()),
        "por_fuente": dict(Counter(fu for v in vacantes for fu in v["fuentes"]).most_common()),
        "por_modalidad": dict(Counter(v["modalidad"] for v in vacantes)),
        "ubicacion_por_confirmar": sum(v["confianza_pais"] == "baja" for v in vacantes),
        "entrega": resumen_entrega,
        "seleccion_actual": seleccion_actual,
        "refuerzos": refuerzos,
        "historico_entregas": historico_entregas,
        "catalogo": resumen_catalogo,
        "capturada_en": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "frescura": tiempos.medir(vacantes),
        "embudo_idioma": medicion.embudo_idioma(vacantes),  # contrato v50: dónde se pierde cada idioma
        "verificacion_enlaces": resumen_revision,
        "estado_operativo": {"activo": bool(central), "pendientes": {
            "catalogo": len(pendientes_catalogo), "ofertas": len(pendientes_v1), "registro": len(pendientes_registro)},
            "lotes_pendientes": len(central.lote.valores) if central else None, "reintentos": reintentos_centrales},
    }
    if apify_medido:
        reporte["apify"] = apify_medido
    from buscador import publicar
    publicar.publicar(salida, vacantes, reporte, sin_familia,
                      completa=modo != "incremental" and not consulta and not prueba and not cobertura.modo_faltantes())
    return reporte


def _medir_apify(trabajo, hoy, salud, cfg_apify):
    """8.2: gasto y avisos de Apify de esta corrida, acumulados en el mes (solo cifras), y los avisos de crédito
    agotado o del 80 % del tope. Un fallo aquí nunca tumba la corrida."""
    from buscador import registro
    try:
        corrida = medicion_apify.de_corrida(salud)
        datos = medicion_apify.anotar_corrida(trabajo, hoy, corrida)
        avisos = medicion_apify.avisos_de_gasto(_leer_json(trabajo / "apify_presupuesto.json", {}),
                                                cfg_apify.get("tope_mensual_usd", 5))
        for texto in avisos:
            registro.aviso("apify", RuntimeError(texto))
        print(medicion_apify.linea(datos), flush=True)
        return {"corrida": corrida, "mes": medicion_apify.del_mes(datos), "avisos": avisos,
                "tope_mensual_usd": cfg_apify.get("tope_mensual_usd", 5),
                "ritmo_diario_usd": cfg_apify.get("ritmo_diario_usd")}
    except Exception as e:  # noqa: BLE001 — la medición es una ayuda
        registro.aviso("apify:medicion", e)
        return None


def main():
    ap = argparse.ArgumentParser(description="Bodega nocturna de vacantes")
    ap.add_argument("--salida", required=True)
    ap.add_argument("--modo", default="diario", choices=["diario", "inicial", "incremental"])
    ap.add_argument("--consulta", default="")
    ap.add_argument("--pais", default="")
    ap.add_argument("--prueba", action="store_true", help="presupuestos mínimos, para probar que todo funciona")
    a = ap.parse_args()
    reporte = correr(a.salida, a.modo, a.consulta or None, a.pais or None, prueba=a.prueba)
    print(json.dumps({k: reporte[k] for k in ("fecha", "minutos", "vacantes_en_bodega", "nuevas_hoy", "crudas_hoy",
                                              "descartes")}, ensure_ascii=False, indent=1))
    for n, s in estado_privado.fuentes_publicas(reporte["fuentes"]).items():  # registro público: sin lugares ni términos (9.6)
        print(f"  {n}: {s}")
    print("Verificación de enlaces:", json.dumps(reporte["verificacion_enlaces"], ensure_ascii=False))
    e = reporte.get("entrega") or {}
    if not a.prueba and a.modo != "incremental" and e.get("meta_cumplida") is False:
        # Registro público de Actions: solo el total (auditoría de exposición, 27 nov); el detalle está en el panel.
        cortos = [r["faltan"] for r in e["roles"].values() if r["faltan"]]
        print(f"::warning::Meta diaria incompleta tras los refuerzos: faltan {sum(cortos)} en {len(cortos)} cargos.")


if __name__ == "__main__":
    os.environ.setdefault("PYTHONUNBUFFERED", "1")
    main()

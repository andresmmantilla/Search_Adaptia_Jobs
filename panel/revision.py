"""Contrato v16: bandeja «Por confirmar». Vacantes cuya ubicación no se pudo confirmar sola (ni por el texto ni por la
ficha) y que le servirían a algún cliente si se confirma su país. Se priorizan las que ayudan a perfiles que van cortos
(bajo min(meta, 10); la Comunidad, bajo min(meta, 5); P-11.3b) y se muestran como mucho `tope` (10) a la vez. Sin IA: la persona decide con un clic y el código aplica la decisión.
P-15.1: la bandeja se vacía sola (`aceptar_solas`, `comprobar_pendientes`, `rechazos_aprendidos`; contrato §11).

- «Sirve para…» (con países cubiertos): se asigna a los perfiles a los que ayuda, hasta su meta diaria y sin repetir a
  nadie, y se regeneran sus borradores de WhatsApp pendientes.
- «Solo para otro país» / «No sirve»: se descarta y no vuelve a la bandeja. «Saltar»: se aparta por ahora.
- «Aplicar a las iguales»: guarda una regla con esa ubicación exacta (nunca con ubicaciones genéricas como «Remote») y
  decide igual las demás pendientes que la tienen; desde la noche siguiente, las nuevas con esa ubicación se resuelven
  solas sin llegar a la bandeja.
"""
from collections import Counter, defaultdict
import re
from datetime import datetime, timedelta, timezone

from buscador import entrega, normalizar, paises, vacante
from buscador import registro
from panel.afinidad import MINIMO_POR_PERFIL, MOTIVO_OTRO_PAIS, evaluar, tope_del_dia, umbrales_aviso
from panel.comprobacion_sirve import (_CERROJO_COMPROBACIONES, _COMPROBACIONES,  # noqa: F401 (se reexportan)
                                      VIGENCIA_COMPROBACION, comprobar_asignada, estado_comprobacion,
                                      marcar_comprobando)
from panel.contenido import MOTIVO_OTRO_OFICIO
from panel.repositorio import nombres as nombres_de, numeros
from panel.terminos import grado

TOPE = 10  # las que se muestran a la vez en el panel
GUARDADAS = 300  # las que se guardan (para el CSV de revisión grande, contrato v17)
GUARDADAS_COMPLETA = 3000  # depuración completa de la base: todas las dudosas
DEPURACION = "depuración completa"
POR_CONFIRMAR = "elegibilidad regional por confirmar"  # razón del catálogo mientras el país no se confirma
RESUELTA_SOLA = "resuelta sola"
POSIBLE_CIERRE = "posiblemente cerrada"
CERRADA = "enlace cerrado"  # P-15.1: la comprobación del enlace dio «cerrada»
DIAS_SIN_VER = 7     # una vacante que ninguna fuente lista hace una semana probablemente cerró (Expel, 13 nov)
DIAS_PUBLICADA = 30  # la misma antigüedad máxima de la entrega
# P-15.1: además de vencer como siempre (7 días o al dejar de salir como candidata), una pendiente cuyo enlace da
# «cerrada» se descarta sola, antes de esos 7 días si el portal la cierra.
SOLA = "confirmada sola (cumple todas las reglas)"
NO_SIRVE_APRENDIDO = "no sirve para ese cargo (aprendido)"
# P-15.1: «No sirve» del operador en una duda de cargo se vuelve regla para ese cargo y ese título con al menos estas
# decisiones iguales y ninguna contraria (el mismo mínimo que el aprendizaje de lugares, `aprender.MINIMO_EVIDENCIAS`).
MINIMO_NO_SIRVE = 2


def grupos_paises():
    """Regiones que el operador puede elegir de una vez (contrato v19): LATAM, Sudamérica, Centroamérica…"""
    d = paises.datos()
    cubiertos = set(d["codigos"])
    sub = {r["nombres"][0]: [c for c in r["paises"] if c in cubiertos] for r in d["subregiones"]}
    sud, centro = sub.get("south america", []), sub.get("central america", [])
    return {"LATAM": list(d["latam"]), "SUDAMERICA": sud, "CENTROAMERICA": centro,
            "SUD_CENTRO_MX": paises.ordenar(sud + centro + ["MX"]), "LATAM_ES": list(d["codigos"])}


def expandir(codigos):
    """Códigos de país con las regiones ya convertidas en sus países."""
    grupos = grupos_paises()
    salida = []
    for c in codigos or []:
        for x in grupos.get(str(c).upper(), [c]):
            if x not in salida:
                salida.append(x)
    return salida


def _sin_revisar(datos, fecha, solo_cierre=False):
    """'' si la vacante debe preguntarse; si no, por qué no: ya resuelta con las reglas vigentes o posiblemente cerrada.
    Con `solo_cierre` (contrato v25, «Coincide por funciones»: la duda es el cargo) solo mira si posiblemente cerró."""
    hoy = datetime.fromisoformat(fecha).date()
    visto = str(datos.get("visto_ultima_vez") or "")[:10]
    publicada = str(datos.get("fecha_publicacion") or "")[:10]
    try:
        if visto and (hoy - datetime.fromisoformat(visto).date()).days > DIAS_SIN_VER:
            return POSIBLE_CIERRE
        if publicada and (hoy - datetime.fromisoformat(publicada).date()).days > DIAS_PUBLICADA:
            return POSIBLE_CIERRE
    except ValueError:
        pass
    if solo_cierre:
        return ""
    # Contratos v18/v19: la lectura de lugares mejoró; si ahora se confirma (o se descarta) sola, no se pregunta.
    r = paises.elegibles(datos.get("titulo", ""), datos.get("ubicacion", ""), (datos.get("_descripcion") or "")[:8000],
                         True if datos.get("modalidad") == "remoto" else None)
    if r["confianza"] in ("alta", "media") and r["nota"] != "por zona horaria":
        return RESUELTA_SOLA
    return ""
DIAS_PENDIENTE = 7
MOTIVO = "ubicación por confirmar"
FUNCIONES = "Coincide por funciones"  # contrato v25: el título no encaja, pero la descripción sí
# Contrato v49: el título sí encaja, pero la descripción no trae sus funciones y hay una señal de otro oficio.
OTRO_OFICIO = MOTIVO_OTRO_OFICIO
DUDAS_DE_CARGO = (FUNCIONES, OTRO_OFICIO)  # la duda es el cargo, no el país: no piden país ni tocan el catálogo
NO_SIRVE_AL_CARGO = "no sirve para ese cargo"
# Lo único que una confirmación de país puede resolver; cualquier otro motivo deja fuera la vacante para ese perfil.
MOTIVOS_PAIS = {"país sin elegibilidad confirmada", "no admite postular desde su país", MOTIVO_OTRO_PAIS}
DECISIONES = ("sirve", "otro_pais", "no_sirve", "saltar")
_GENERICAS = re.compile(r"\b(remote|remoto|remota|remotely|hybrid|hibrido|hibrida|onsite|on site|presencial|job|jobs|"
                        r"trabajo|anywhere|n a|na|tbd|multiple locations|varias ubicaciones|location|locations|"
                        r"ubicacion|flexible|home office|wfh|work from home|desde casa|teletrabajo|office|hq|global)\b")
_PISTA = re.compile(r"\b(based|located|reside|residing|resident|residents|living|live in|from|remote|remoto|remota|"
                    r"latam|latin america|america latina|worldwide|anywhere|ubicad[oa]|residir|resident[e]s?|desde|"
                    r"time ?zone|zona horaria|utc|gmt|office|oficina|country|pais|countries|paises|hybrid|hibrid[oa])\b")


def clave_ubicacion(texto):
    return paises.clave(texto)


def es_generica(texto):
    """Una ubicación sin ningún lugar («Remote», «Remoto», «N/A»): no sirve para crear una regla."""
    resto = re.sub(r"[^a-z]+", " ", _GENERICAS.sub(" ", re.sub(r"[^a-z]+", " ", clave_ubicacion(texto)))).strip()
    return len(resto.replace(" ", "")) < 2  # «MX» o «EC» sí son un lugar


def pista(descripcion, ubicacion=""):
    """La frase del aviso con la mejor evidencia de lugar (país, región, remoto, residencia). Corta, para leer rápido."""
    d = paises.datos()
    mejor, puntos = "", 0
    for frase in re.split(r"(?<=[.!?])\s+|\n+", descripcion or ""):
        frase = " ".join(frase.split())
        if not 15 <= len(frase) <= 400:
            continue
        t = normalizar.texto(frase)
        p = 3 * len(paises._paises_nombrados(t)) + 2 * paises._nombra(t, d["fuera"]) + len(_PISTA.findall(t))
        p += 2 * paises._nombra(t, d["toda_latam"]) + 2 * paises._nombra(t, d["mundo"])
        if p > puntos:
            mejor, puntos = frase, p
    return (mejor or paises.corregir_ubicacion(ubicacion))[:300]  # 7.I: la ubicación corregida, no la del portal


def sugerencia(texto):
    """Países cubiertos que nombra la pista (para preseleccionar el botón «Sirve para…»)."""
    cubiertos = set(paises.datos()["codigos"])
    return [c for c in paises._paises_nombrados(normalizar.texto(texto or "")) if c in cubiertos]


def con_paises(datos, codigos, por="operador"):
    """La vacante con los países confirmados (nota visible en el panel). Contrato v23: los cubiertos van a `paises`;
    todos (también los de fuera de LATAM y España) a `paises_mundo`; «MUNDO» marca alcance mundial."""
    cubiertos = set(paises.datos()["codigos"])
    codigos = list(codigos)
    return dict(datos, paises=[c for c in codigos if c in cubiertos],
                paises_mundo=[c for c in codigos if c != "MUNDO"],
                alcance_mundial="MUNDO" in codigos or bool(datos.get("alcance_mundial")) and not codigos,
                confianza_pais="alta", nota_pais=f"confirmada por {por}",
                franja_utc=None)  # P-16.5: lo confirmado manda; la franja no lo amplía


def _datos_ligeros(fila_catalogo):
    """Los datos que guardó la búsqueda nocturna más la descripción, sin volver a calcular etiquetas: para recorrer
    cientos de vacantes rápido (botón «Cargar todas», contrato v19). Las tarjetas usan `_datos`."""
    datos = dict((fila_catalogo or {}).get("datos") or {})
    datos["_descripcion"] = (fila_catalogo or {}).get("description_full") or ""
    return datos


def _datos(fila_catalogo):
    datos = dict((fila_catalogo or {}).get("datos") or {})
    return vacante.reetiquetar(dict(datos, _descripcion=(fila_catalogo or {}).get("description_full") or ""),
                               publicada=True)


def resumen_de(datos, motivo="", s=None):
    """Contrato v34: lo que la bandeja muestra de una vacante, calculado de noche y guardado en `panel_revisiones.resumen`
    para que el panel liste sin leer el catálogo ni las descripciones. `datos` lleva `_descripcion` (para la sugerencia)."""
    from panel.sugerir import sugerir
    if motivo == FUNCIONES:  # contrato v25: la duda es el cargo, no el país
        s = {"decision": "sirve", "paises": [], "motivo": "El título es otro, pero las funciones coinciden.", "frase": ""}
    elif motivo == OTRO_OFICIO:  # contrato v49: sin sugerencia; la decide quien conoce al cliente
        s = {"decision": "", "paises": [], "frase": "",
             "motivo": "El título coincide, pero la descripción no nombra las funciones del cargo y parece otro oficio."}
    elif s is None:
        s = sugerir(datos) if datos.get("titulo") else {"decision": "", "paises": [], "motivo": "", "frase": ""}
    return {"titulo": datos.get("titulo", ""), "empresa": datos.get("empresa", ""),
            "ubicacion": datos.get("ubicacion", ""), "modalidad": datos.get("modalidad", ""),
            "salario": str(datos.get("salario") or ""), "idioma": datos.get("idioma", ""),
            "publicada": datos.get("fecha_publicacion", ""), "enlace": datos.get("enlace", ""),
            "paises": list(datos.get("paises_mundo") or datos.get("paises") or [])[:8],
            "sugerida": s["decision"], "paises_sugeridos": s["paises"], "por_que": s["motivo"], "frase": s["frase"],
            # 18 nov: para la tarjeta de «Por confirmar» (nivel y un extracto corto de la descripción).
            "nivel": datos.get("nivel") or "", "extracto": extracto(datos.get("_descripcion") or "")}


def extracto(texto, largo=260):
    """Primeras líneas legibles de la descripción, cortadas en una palabra (sin HTML ni saltos)."""
    from buscador.ficha import a_texto  # la limpieza canónica (también traduce &amp; y &nbsp;)
    limpio = " ".join(a_texto(texto or "").replace("**", "").split())
    if len(limpio) <= largo:
        return limpio
    return limpio[:largo].rsplit(" ", 1)[0].rstrip(",.;:") + "…"


def _dudas_de_cargo(repo, perfiles, recibidas, cortas, fecha, desde, grado_duda, motivo, pista_de, ya, rechazos=()):
    """Vacantes del catálogo con una duda de cargo (`grado_duda`), para los perfiles de ese cargo que cumplen todos sus
    filtros y nunca la recibieron. `pista_de(cargo, datos)` dice qué mostrar en la tarjeta. `rechazos` (P-15.1): pares
    (cargo, título) que el operador ya marcó «No sirve» de forma consistente; para ese cargo no se vuelve a preguntar."""
    salida = []
    # Los repositorios anteriores a v49 no conocen el segundo parámetro: para «funciones» se llama como siempre.
    filas = repo.candidatas_por_funciones(desde) if grado_duda == "funciones" else \
        repo.candidatas_por_funciones(desde, grado_duda)
    for fila in filas:
        if fila["id"] in ya:
            continue
        datos = _datos_ligeros(fila)
        if datos.get("idioma") not in ("es", "en") or not datos.get("titulo") or \
                _sin_revisar(datos, fecha, solo_cierre=True):
            continue
        del_grado = {f["familia"] for f in datos.get("familias") or [] if f.get("coincidencia") == grado_duda}
        sirve, pista = [], ""
        for cargo, p in perfiles:
            if "cargo:" + str(cargo.id) not in del_grado or fila["id"] in recibidas.get(str(p.id), set()):
                continue
            if (str(cargo.id), clave_titulo(datos.get("titulo"))) in rechazos:
                continue
            if not evaluar(datos, p, fecha)["compatible"]:
                continue
            pista = pista or pista_de(cargo, datos)
            # P-11.3b: «faltan» (prioridad 100 en vez de 10) = va corta (`cortas`, de `preparar_cola`); solo ordena.
            sirve.append({"perfil_id": str(p.id), "cliente_id": str(p.cliente_id), "cargo_id": str(cargo.id),
                          "faltan": p.id in cortas})
        if sirve:
            salida.append({"vacante_id": fila["id"], "motivo": motivo, "pista": pista,
                           "ubicacion": clave_ubicacion(datos.get("ubicacion", "")), "sugerencia": [],
                           "perfiles": sirve, "prioridad": sum(100 if s["faltan"] else 10 for s in sirve)
                           + max(0, 30 - _edad(datos, fecha)), "resumen": resumen_de(datos, motivo)})
    return salida


def _candidatos_funciones(repo, perfiles, recibidas, cortas, fecha, desde, motivo_de, ya, rechazos=()):
    """Contrato v25: vacantes cuyo título no encaja con un cargo pero la descripción coincide por funciones."""
    def pista(cargo, datos):
        desc = normalizar.texto(datos.get("_descripcion", ""))[:12000]
        halladas = [t for t in cargo.funciones if normalizar.contiene_frase(desc, normalizar.texto(t))]
        return "Funciones encontradas: " + ", ".join(halladas[:10])
    return _dudas_de_cargo(repo, perfiles, recibidas, cortas, fecha, desde, "funciones", FUNCIONES, pista, ya,
                           rechazos)


def _candidatos_otro_oficio(repo, perfiles, recibidas, cortas, fecha, desde, ya, operativos, rechazos=()):
    """Contrato v49: vacantes cuyo título sí es del cargo pero cuya descripción no trae sus funciones y hay una señal
    de otro oficio. No se entregaron solas: aquí se pregunta. `operativos`: los cargos de `ejecutor.cargos_operativos`."""
    from buscador.familias import GRADO_OTRO_OFICIO
    from panel import contenido

    def pista(cargo, datos):
        senal = contenido.evidencia(datos["titulo"], datos.get("_descripcion"), operativos[str(cargo.id)])["senal"]
        return "No nombra las funciones del cargo" + (f" y menciona «{senal}»." if senal else ".")
    return _dudas_de_cargo(repo, perfiles, recibidas, cortas, fecha, desde, GRADO_OTRO_OFICIO, OTRO_OFICIO, pista, ya,
                           rechazos)


APLICAR_SUGERENCIAS = True  # contrato v32: las sugerencias claras se aplican solas en la cola de la noche


def _revisiones_sin_texto(repo, estado=None):
    """Filas de la bandeja con su catálogo pero sin descripciones (contrato v34)."""
    try:
        return repo.revisiones(estado=estado, sin_descripcion=True)
    except TypeError:  # repositorios de prueba antiguos
        return repo.revisiones(estado=estado)


# ── P-15.1: que «Por confirmar» se vacíe sola (decisiones de Oscar, 29 nov). Sin IA: solo las reglas de siempre. ─────
def clave_titulo(titulo):
    """El título para comparar decisiones: sin nivel, ciudad ni modalidad (`normalizar.titulo_base`) y normalizado."""
    return normalizar.texto(normalizar.titulo_base(titulo or ""))


def enlace_cerrado(datos):
    """True si la comprobación del enlace dio «cerrada» (el veredicto `rechazada` de `buscador.verificar_enlaces`:
    todos sus enlaces rechazados). Un bloqueo, un 403/429 o un captcha quedan `pendiente`: no es cierre."""
    return (datos.get("verificacion") or {}).get("estado") == "rechazada"


def cargos_de(perfiles):
    """Los cargos de la lista de personas de una fila de la bandeja."""
    return {str(p["cargo_id"]) for p in perfiles or [] if isinstance(p, dict) and p.get("cargo_id")}


def duda_de_decidida(fila):
    """La duda de una fila ya decidida («cargo» o «lugar»): su motivo ya es la etiqueta de la decisión, así que se
    deduce de la pista que se guardó al ponerla en la bandeja."""
    pista = str(fila.get("pista") or "")
    if fila.get("motivo") == NO_SIRVE_AL_CARGO or pista.startswith(("Funciones encontradas", "No nombra las funciones")):
        return "cargo"
    return "lugar"


def rechazos_aprendidos(repo, decisiones=None):
    """P-15.1, aprender del operador: {(cargo_id, título)} con al menos `MINIMO_NO_SIRVE` «No sirve» del operador en
    una duda de cargo, ninguna «Sirve» y sin ser un título aprobado de ese cargo. Para ese cargo, una vacante nueva con
    ese título ya no se pregunta (solo deja de llegar a la bandeja: nunca entrega nada). Un «Sirve» posterior la
    desactiva sola (el título pasa a aprobado, v25)."""
    from panel.aprender import ETIQUETAS
    if decisiones is None:
        if not hasattr(repo, "decisiones_cargo"):
            return set()
        try:
            decisiones = list(repo.decisiones_cargo())
        except Exception as e:  # noqa: BLE001 — sin la lectura se pregunta como siempre
            registro.aviso("revision:rechazos", e)
            return set()
    votos = defaultdict(Counter)
    for f in decisiones:
        if duda_de_decidida(f) != "cargo":
            continue
        if f.get("motivo") == NO_SIRVE_AL_CARGO:
            voto = "no"
        elif f.get("estado") == "confirmada" and f.get("motivo") == ETIQUETAS["sirve"]:
            voto = "si"
        else:
            continue
        titulo = clave_titulo(((f.get("catalogo_vacantes") or {}).get("titulo")) or "")
        for cargo in cargos_de(f.get("perfiles")) if titulo else ():
            votos[(cargo, titulo)][voto] += 1
    aprendidos = (repo.ajuste("titulos_aprendidos", {}) or {}) if hasattr(repo, "ajuste") else {}
    return {(cargo, titulo) for (cargo, titulo), c in votos.items()
            if c["no"] >= MINIMO_NO_SIRVE and not c["si"]
            and titulo not in {clave_titulo(t) for t in aprendidos.get(cargo) or []}}


def _rechazada_para_todos(rev, rechazos):
    """Si el operador ya rechazó de forma consistente este título para todos los cargos de la lista de la pendiente."""
    titulo = clave_titulo((((rev.get("catalogo_vacantes") or {}).get("datos")) or {}).get("titulo"))
    cargos = cargos_de(rev.get("perfiles"))
    return bool(titulo and cargos) and all((c, titulo) in rechazos for c in cargos)


def cumple_reglas_duras(datos, perfil, cargo, fecha):
    """P-15.1 (a): las reglas duras de la persona, las mismas del lote y del rescate: lo entregable del contrato
    (`contrato.entregable` en modo panel: empresa, descripción, idioma es/en, lugar confirmado), cargo por el título (exacto,
    similar o cercano; nunca solo por funciones), sin señal de otro oficio, lugar/modalidad, idioma y plazo de
    publicación (`afinidad.evaluar`) y enlace comprobado abierto en las últimas 24 h. «No repetida» y la meta las mira
    quien asigna. `cargo` es el cargo operativo (con los títulos aprobados)."""
    from buscador import contrato
    from panel import contenido
    if not _comprobada_hace_poco(datos) or enlace_cerrado(datos):
        return False
    if contrato.entregable(dict(datos), panel=True):  # las reglas de la entrega (empresa, texto, idioma, lugar…)
        return False
    afinidad, _ = grado(datos.get("titulo") or "", cargo, cercanos=True)
    if afinidad not in entrega.GRADOS:
        return False
    if contenido.evidencia(datos.get("titulo"), datos.get("_descripcion"), cargo)["otro_oficio"]:
        return False
    return evaluar(datos, perfil, fecha)["compatible"]


def aceptar_solas(repo, cfg, fecha, recibidas):
    """P-15.1 (a): cada pendiente que HOY cumple todas las reglas duras de alguien de su lista (porque llegó el dato que
    faltaba: la ficha confirmó el país, se aprobó su título, se comprobó su enlace…) se asigna sola a esas personas y
    sin repetir a nadie, con los topes de «Completar a quien va corto»: hasta su meta diaria, y del mínimo de 5 a la
    meta solo si la vacante ya la usa alguien hoy o cabe en el techo del día. Comunidad no recibe por aquí (recibe
    después de los clientes reales). Quien la recibe sale de su lista; la fila sale de la bandeja como «confirmada sola»
    solo cuando ya no queda nadie de su lista que siga en duda o pueda recibirla. Si nadie tiene sitio hoy, sigue
    pendiente (si el catálogo ya la resolvió, `preparar_cola` la saca como «resuelta sola» y la entrega normal la puede
    usar). Devuelve cuántas filas salieron. Nunca asigna a quien no cumple una regla dura."""
    from panel import contenido
    from panel.ejecutor import cargos_operativos
    pendientes = [r for r in _revisiones_sin_texto(repo, "pendiente")
                  if r.get("motivo") != DEPURACION and r.get("perfiles")
                  and _comprobada_hace_poco(((r.get("catalogo_vacantes") or {}).get("datos") or {}))]
    ejecucion = repo.ejecucion(fecha) if pendientes else None
    if not ejecucion:
        return 0
    operativos = cargos_operativos(repo, cfg)
    comunidad = {str(c.id) for c in cfg.clientes if getattr(c, "comunidad", False)}
    activos = {str(p.id): p for p in cfg.perfiles_activos() if str(p.cliente_id) not in comunidad}
    cargos = {str(c.id) for c in cfg.cargos if c.activo}
    sin_texto = [r["vacante_id"] for r in pendientes if "description_full" not in r["catalogo_vacantes"]]
    textos = repo.descripciones(sin_texto) if sin_texto else {}
    try:  # el techo del día: vacantes distintas ya asignadas hoy (sin el dato, solo hasta el mínimo de 5)
        hoy_usadas = set().union(*(set(v) for v in (repo.asignadas_de(ejecucion["id"]) or {}).values()))
    except Exception as e:  # noqa: BLE001
        registro.aviso("revision:aceptar-techo", e)
        hoy_usadas = None
    salieron = 0
    for r in pendientes:
        vid, cat = r["vacante_id"], r["catalogo_vacantes"]
        datos = _datos({**cat, "description_full": textos.get(vid, cat.get("description_full") or "")})
        quienes, siguen = [], []
        for info in r["perfiles"]:
            p, cid = activos.get(str(info.get("perfil_id"))), str(info.get("cargo_id"))
            if not p or cid not in cargos or vid in recibidas.get(str(p.id), set()):
                continue  # ya no cuenta: no está activa, salió el cargo o ya la recibió
            if cumple_reglas_duras(datos, p, operativos[cid], fecha) and all(str(p.id) != str(q.id) for q, _, _ in quienes):
                quienes.append((p, cid, info))
            else:
                siguen.append(info)  # para esta persona la duda sigue: se le pregunta al operador
        if not quienes:
            continue
        ids = [str(p.id) for p, _, _ in quienes]
        conteo = repo.conteo_asignaciones(ejecucion["id"], ids)
        ya = repo.ya_recibieron(ids, vid)  # si falla, no se asigna: nunca sin saber si ya la tiene
        nuevas = []
        for p, cid, info in quienes:
            if str(p.id) in ya:
                continue
            n = conteo.get(str(p.id), 0)
            if n >= tope_del_dia(p.meta_diaria):  # P-21.37: su meta del día, ni una más
                siguen.append(info)  # hoy no tiene sitio: sigue en la lista para otro día
                continue
            if n >= MINIMO_POR_PERFIL and (hoy_usadas is None or (
                    vid not in hoy_usadas and len(hoy_usadas) >= cfg.techo_diario)):
                siguen.append(info)
                continue
            raw = operativos[cid]
            afinidad, evidencia = grado(datos["titulo"], raw, cercanos=True)
            match = evaluar(datos, p, fecha)
            nuevas.append({"ejecucion_id": ejecucion["id"], "cliente_id": str(p.cliente_id), "perfil_id": str(p.id),
                           "cargo_id": cid, "vacante_id": vid,
                           "match_grade": entrega.GRADO_CONTRATO.get(afinidad, "close"),
                           "explicacion": [*match["pruebas"], evidencia or {"regla": "similitud textual"},
                                           contenido.explicacion(contenido.evidencia(datos["titulo"],
                                                                                     datos.get("_descripcion"), raw)),
                                           {"aceptada_sola": "reglas duras"}],
                           "filtros": p.model_dump(mode="json"), "cargo_configuracion": raw})
            conteo[str(p.id)] = n + 1
        if not nuevas:
            continue
        repo.crear_asignaciones(nuevas)
        for n in nuevas:
            recibidas.setdefault(n["perfil_id"], set()).add(vid)
        if hoy_usadas is not None:
            hoy_usadas.add(vid)
        if siguen:  # quien la recibió sale de la lista; los demás siguen esperando
            repo.actualizar_revision(vid, {"perfiles": siguen})
            continue
        repo.actualizar_revision(vid, {"estado": "confirmada", "paises": [], "motivo": SOLA,
                                       "decidida_en": datetime.now(timezone.utc).isoformat()})
        salieron += 1
    return salieron


def comprobar_pendientes(repo, cache, maximo=40, segundos=90, comprobar=None):
    """P-15.1 (b): las pendientes entran en la cola de comprobación de enlaces con prioridad baja (después de la
    selección, el rescate y los posts del día, con su propio tope de enlaces y de segundos, y con el ritmo por dominio
    de `verificar_enlaces.auditar`). El veredicto queda en el catálogo: «cerrada» la descarta en `preparar_cola` y
    «abierta» le deja cumplir la regla del enlace. Devuelve solo conteos."""
    from buscador import verificar_enlaces
    if maximo <= 0 or segundos <= 0:
        return {}
    originales, vacantes = {}, []
    for r in _revisiones_sin_texto(repo, "pendiente"):  # ya vienen por prioridad
        datos = dict(((r.get("catalogo_vacantes") or {}).get("datos")) or {})
        if datos.get("titulo"):
            originales[r["vacante_id"]] = datos
            vacantes.append(dict(datos, id=r["vacante_id"]))
    cola = verificar_enlaces.cola_pendientes(vacantes)[:maximo]
    if not cola:
        return {"pendientes_por_comprobar": 0}
    verificar_enlaces.auditar(cola, cache, maximo=maximo, segundos=segundos, comprobar_url=comprobar)
    estados = Counter()
    for v in cola:
        estado = (v.get("verificacion") or {}).get("estado")
        estados[estado] += 1
        if estado in ("verificada", "rechazada"):
            try:
                repo.actualizar_catalogo_datos(v["id"], dict(originales[v["id"]], verificacion=v["verificacion"]))
            except Exception as e:  # noqa: BLE001 — la próxima pasada la vuelve a comprobar
                registro.aviso("revision:comprobar-pendiente", e)
    return {"pendientes_por_comprobar": len(cola), "pendientes_abiertas": estados.get("verificada", 0),
            "pendientes_cerradas": estados.get("rechazada", 0)}


def preparar_cola(repo, cfg, fecha, estrictas, filas_hoy=(), completa=False, avance=None, recibidas=None):
    """Arma la cola del día al final de la búsqueda (panel/ejecutor.registrar). Devuelve solo conteos.
    `completa` (contrato v17, botón «Cargar todas las dudosas»): todas las vacantes por confirmar del catálogo, también
    las que hoy no le sirven a ningún cliente, para depurar la base entera.
    `recibidas` (P-12.15): lo que ya recibió cada persona, si la búsqueda ya lo leyó (no se cambia). Solo se lee aquí lo
    de quien falte en él (ninguna persona, si viene de `ejecutor.registrar`)."""
    perfiles = [(c, p) for c in cfg.cargos if c.activo for p in cfg.perfiles_activos(str(c.id))]
    if not perfiles and not completa:
        return {"por_confirmar": 0}
    # P-11.3b: quien va corta (prioridad 100 en vez de 10): bajo min(meta, 10); la Comunidad, bajo min(meta, 5). Solo ordena.
    umbrales = umbrales_aviso(cfg)
    cortas = {p.id for _, p in perfiles if estrictas.get(p.id, 0) < umbrales[p.id]}
    desde = None if completa else (datetime.fromisoformat(fecha) - timedelta(days=2)).date().isoformat()
    recibidas = {perfil: set(vacantes) for perfil, vacantes in (recibidas or {}).items()}
    faltan = [str(p.id) for _, p in perfiles if str(p.id) not in recibidas]
    if faltan:  # sin su historial podría repetírsele una vacante: nunca se toma como «no recibió nada»
        recibidas.update(repo.recibidas(faltan))
    for f in filas_hoy:
        recibidas.setdefault(f["perfil_id"], set()).add(f["vacante_id"])
    candidatos, leidas, fuera_idioma, ya_claras = [], 0, 0, 0
    automaticas = {}  # vacante_id → sugerencia clara que se aplica sola (contrato v32)
    filas_catalogo = repo.candidatas_por_confirmar(desde)  # se recorre por páginas, sin guardarlas (contrato v34)
    total = len(filas_catalogo) if isinstance(filas_catalogo, list) else 0
    if avance and not total and hasattr(repo, "contar_por_confirmar"):
        try:
            total = repo.contar_por_confirmar(desde) or 0
        except Exception as e:  # noqa: BLE001 — sin total el avance muestra solo las leídas
            registro.aviso("revision:contar", e)
    sin_revisar = {}  # vacante_id → motivo: cada vacante se evalúa una sola vez por llamada

    def motivo_de(vid, datos):
        if vid not in sin_revisar:
            sin_revisar[vid] = _sin_revisar(datos, fecha)
        return sin_revisar[vid]
    for fila in filas_catalogo:
        leidas += 1
        if avance and leidas % 20 == 0:
            avance(leidas, total)
        datos = _datos_ligeros(fila)
        if datos.get("idioma") not in ("es", "en") or not datos.get("titulo"):
            fuera_idioma += 1
            continue
        if datos.get("confianza_pais") != "baja" and datos.get("nota_pais") != "por zona horaria" or \
                motivo_de(fila["id"], datos):
            ya_claras += 1
            continue
        sirve = []
        for cargo, p in perfiles:
            if fila["id"] in recibidas.get(str(p.id), set()) or not grado(datos["titulo"], cargo.model_dump(mode="json"))[0]:
                continue
            if set(evaluar(datos, p, fecha)["motivos"]) - MOTIVOS_PAIS:
                continue
            sirve.append({"perfil_id": str(p.id), "cliente_id": str(p.cliente_id), "cargo_id": str(cargo.id),
                          "faltan": p.id in cortas})
        if sirve or completa:
            texto = pista(datos.get("_descripcion", ""), datos.get("ubicacion", ""))
            # Contrato v32: si el aviso lo dice claro (países cubiertos sin extranjeros, o solo extranjeros), la
            # sugerencia se aplica sola y no ocupa la bandeja. «Sin evidencia» o mezclas siguen preguntándose.
            from panel.sugerir import sugerir
            s_auto = sugerir(datos)
            if not completa and APLICAR_SUGERENCIAS and (
                    s_auto["decision"] == "otro_pais" or (s_auto["decision"] == "sirve" and s_auto["paises"])):
                automaticas[fila["id"]] = s_auto
            # Las cargadas a mano (botón) siempre son «depuración completa»: la búsqueda siguiente no las vence.
            candidatos.append({"vacante_id": fila["id"], "motivo": DEPURACION if completa else MOTIVO, "pista": texto,
                               "ubicacion": clave_ubicacion(datos.get("ubicacion", "")), "sugerencia": sugerencia(texto),
                               "perfiles": sirve, "prioridad": sum(100 if s["faltan"] else 10 for s in sirve)
                               + max(0, 30 - _edad(datos, fecha)), "resumen": resumen_de(datos, s=s_auto)})
    rechazos = rechazos_aprendidos(repo) if not completa else set()
    if not completa and hasattr(repo, "candidatas_por_funciones"):
        candidatos += _candidatos_funciones(repo, perfiles, recibidas, cortas, fecha, desde, motivo_de,
                                            {c["vacante_id"] for c in candidatos}, rechazos)
        try:  # contrato v49: título del cargo con funciones de otro oficio
            from panel.ejecutor import cargos_operativos
            candidatos += _candidatos_otro_oficio(repo, perfiles, recibidas, cortas, fecha, desde,
                                                  {c["vacante_id"] for c in candidatos}, cargos_operativos(repo, cfg),
                                                  rechazos)
        except TypeError:  # repositorios anteriores sin el parámetro `grado`: solo las de v25
            pass
    existentes = {r["vacante_id"]: r for r in _revisiones_sin_texto(repo)}
    # Las pendientes de otras noches que hay que volver a mirar leen su descripción por grupos de 100 y la sueltan.
    releer = [vid for vid, r in existentes.items() if r.get("estado") == "pendiente" and vid not in sin_revisar
              and r.get("motivo") not in DUDAS_DE_CARGO and ((r.get("catalogo_vacantes") or {}).get("datos") or {}).get("titulo")
              and (r.get("catalogo_vacantes") or {}).get("reason") == POR_CONFIRMAR]
    for inicio in range(0, len(releer), 100):
        grupo = releer[inicio:inicio + 100]
        sin_texto = [v for v in grupo if "description_full" not in existentes[v]["catalogo_vacantes"]]
        textos = repo.descripciones(sin_texto) if sin_texto else {}
        for vid in grupo:
            cat = existentes[vid]["catalogo_vacantes"]
            motivo_de(vid, _datos_ligeros({**cat, "description_full": textos.get(vid, cat.get("description_full"))}))
    reglas = {r["texto"]: r for r in repo.reglas() if r.get("activa", True)}
    ids = {c["vacante_id"] for c in candidatos}
    # Las que ya tienen una regla del operador se registran y se deciden al instante (no ocupan lugar en la bandeja).
    nuevas = [dict(c, estado="pendiente") for c in candidatos if c["vacante_id"] not in existentes
              and c["ubicacion"] in reglas and not es_generica(c["ubicacion"])]
    por_regla = len(nuevas)
    ahora = datetime.now(timezone.utc)
    vencer = {}  # motivo → [vacante_id]: se actualizan en lote al final (una petición por motivo)
    cerradas = []  # P-15.1: el enlace dio «cerrada» → se descartan (al final, una actualización por fila)
    resueltas = []  # P-15.1: ya no tienen la duda; antes de vencer se mira si se pueden asignar solas
    caducan = []  # vencen por la regla de siempre, también después de mirar si se asignan solas
    for vid, r in existentes.items():  # pendientes viejas o que ya no le sirven a nadie: vencidas
        creada = (r.get("creada_en") or ahora.isoformat()).replace("Z", "+00:00")
        edad = ahora - datetime.fromisoformat(creada)
        if r.get("estado") != "pendiente":
            continue
        catalogo_fila = r.get("catalogo_vacantes") or {}
        if enlace_cerrado(catalogo_fila.get("datos") or {}):
            cerradas.append(vid)
            continue
        if catalogo_fila and catalogo_fila.get("reason") != POR_CONFIRMAR and r.get("motivo") not in DUDAS_DE_CARGO:
            # El sistema ya la resolvió (ficha, Get on Board, reglas) o dejó de ser entregable: no hace falta preguntar.
            resueltas.append(vid)
            continue
        datos_fila = _datos_ligeros(catalogo_fila) if (catalogo_fila.get("datos") or {}).get("titulo") else {}
        if datos_fila and r.get("motivo") in DUDAS_DE_CARGO:
            motivo_fuera = _sin_revisar(datos_fila, fecha, solo_cierre=True)
        else:
            motivo_fuera = motivo_de(vid, datos_fila) if datos_fila else ""
        if motivo_fuera == RESUELTA_SOLA:
            resueltas.append(vid)
            continue
        if motivo_fuera:
            vencer.setdefault(motivo_fuera, []).append(vid)
            continue
        if r.get("motivo") in DUDAS_DE_CARGO and _rechazada_para_todos(r, rechazos):
            vencer.setdefault(NO_SIRVE_APRENDIDO, []).append(vid)
        elif r.get("motivo") == DEPURACION:  # las de la depuración completa esperan a la persona (hasta 30 días)
            if edad > timedelta(days=30):
                vencer.setdefault("", []).append(vid)
        elif not completa and (vid not in ids or edad > timedelta(days=DIAS_PENDIENTE)):
            # La regla de siempre (7 días o ya no sale como candidata). P-15.1: se aplica después de `aceptar_solas`,
            # porque una duda de cargo cuyo título se aprobó deja de salir como candidata justo cuando ya cumple todo.
            caducan.append(vid)
            existentes[vid] = dict(existentes[vid], estado="vencida")
    for motivo, vids in vencer.items():
        for vid in vids:
            existentes[vid] = dict(existentes[vid], estado="vencida")
        repo.vencer_revisiones(vids, motivo)
    for vid in cerradas:
        existentes[vid] = dict(existentes[vid], estado="descartada")
        repo.actualizar_revision(vid, {"estado": "descartada", "motivo": CERRADA,
                                       "decidida_en": datetime.now(timezone.utc).isoformat()})
    pendientes = sum(1 for vid, r in existentes.items() if r.get("estado") == "pendiente" and vid in ids)
    limite = GUARDADAS_COMPLETA if completa else GUARDADAS
    ya_nuevas = {n["vacante_id"] for n in nuevas}
    for c in sorted(candidatos, key=lambda x: -x["prioridad"]):
        if pendientes >= limite:
            break
        if c["vacante_id"] in existentes or c["vacante_id"] in ya_nuevas:
            continue
        nuevas.append(dict(c, estado="pendiente"))
        ya_nuevas.add(c["vacante_id"])
        pendientes += 1
    con_resumen = getattr(repo, "con_resumen", lambda: False)()
    if not con_resumen:  # contrato v34: sin SQL 018 la fila se guarda como antes y el panel calcula el resumen
        nuevas = [{k: v for k, v in n.items() if k != "resumen"} for n in nuevas]
    if nuevas:
        repo.guardar_revisiones(nuevas)
    if con_resumen:  # las pendientes de noches anteriores sin resumen lo reciben una vez (como mucho GUARDADAS)
        por_id = {c["vacante_id"]: c["resumen"] for c in candidatos}
        faltan = {vid: por_id[vid] for vid, r in existentes.items()
                  if r.get("estado") == "pendiente" and vid in por_id and not r.get("resumen")}
        try:
            repo.resumir_revisiones(dict(list(faltan.items())[:GUARDADAS]))
        except Exception as e:  # noqa: BLE001 — sin resumen el panel lo calcula al mostrarla
            registro.aviso("revision:resumen", e)
    for c in nuevas:  # las que ya tienen regla del operador se deciden solas
        regla = reglas.get(c["ubicacion"])
        if regla and not es_generica(c["ubicacion"]):
            resultado = regla.get("resultado") or {}
            try:
                if resultado.get("paises"):
                    decidir(repo, c["vacante_id"], "sirve", resultado["paises"], fecha=fecha, por="regla")
                else:
                    decidir(repo, c["vacante_id"], "otro_pais", fecha=fecha, por="regla")
            except Exception as e:  # noqa: BLE001 — una regla que no aplica no impide armar la cola
                registro.aviso("revision:281", e)
    por_sugerencia = 0
    pendientes_ids = {r["vacante_id"] for r in _revisiones_sin_texto(repo, "pendiente")}
    for vid, s_auto in automaticas.items():
        if vid not in pendientes_ids:
            continue
        try:
            if s_auto["decision"] == "sirve":
                decidir(repo, vid, "sirve", s_auto["paises"], fecha=fecha, por="sugerencia")
            else:
                decidir(repo, vid, "otro_pais", fecha=fecha, por="sugerencia")
            por_sugerencia += 1
        except Exception as e:  # noqa: BLE001 — si no se puede aplicar, queda en la bandeja para la persona
            registro.aviso("revision:sugerencia", e)
    aceptadas = 0
    if not completa:
        try:  # P-15.1: las que ya cumplen todas las reglas duras se asignan solas, sin esperar al operador
            aceptadas = aceptar_solas(repo, cfg, fecha, recibidas)
        except Exception as e:  # noqa: BLE001 — si no se puede, siguen en la bandeja para la persona
            registro.aviso("revision:aceptar-solas", e)
    if resueltas or caducan:  # las que no se asignaron solas salen igual
        siguen = {r["vacante_id"] for r in _revisiones_sin_texto(repo, "pendiente")}
        if resueltas:  # ya no hace falta preguntarlas
            repo.vencer_revisiones([vid for vid in resueltas if vid in siguen], RESUELTA_SOLA)
        if caducan:
            repo.vencer_revisiones([vid for vid in caducan if vid in siguen], "")
    actuales = _revisiones_sin_texto(repo, "pendiente")
    diagnostico = {}
    if completa and not leidas and hasattr(repo, "conteo_dudosas"):
        try:  # una carga vacía se explica con conteos (sin datos de clientes)
            diagnostico = repo.conteo_dudosas()
        except Exception:  # noqa: BLE001
            diagnostico = {}
    return {"por_confirmar": len(actuales), "resueltas_por_regla": por_regla, "agregadas": len(nuevas) - por_regla,
            "resueltas_por_sugerencia": por_sugerencia, "aceptadas_solas": aceptadas,
            "descartadas_por_enlace": len(cerradas),
            "diagnostico": diagnostico,
            "leidas_del_catalogo": leidas, "fuera_por_idioma": fuera_idioma, "ya_claras": ya_claras,
            "por_confirmar_faltantes": sum(1 for r in actuales if any(p.get("faltan") for p in r.get("perfiles") or []))}


def _edad(datos, fecha):
    try:
        return (datetime.fromisoformat(fecha) - datetime.fromisoformat((datos.get("fecha_publicacion") or fecha)[:10])).days
    except ValueError:
        return 30


def listar(repo, fecha, pagina=None, por_pagina=25, cliente_id=None, todas=None, version=None):
    """Lo que ve el panel: pendientes ordenadas, con nombres de clientes (panel privado) y cuántas tienen la misma
    ubicación (para «aplicar a las iguales»).
    Contrato v29: con `pagina`, todas las pendientes por páginas, con el total real y el filtro por cliente. Se leen sin
    descripción (ligeras) y la descripción se pide solo para la página. Sin `pagina`, la cola de hoy (`tope`).
    18 nov (velocidad): el servidor puede pasar `todas` (pendientes ligeras y ordenadas) y `version` desde sus copias en
    memoria, para no leerlas en cada pantalla."""
    if todas is None:
        todas = sorted(repo.revisiones(estado="pendiente", ligera=True), key=lambda r: -(r.get("prioridad") or 0))
    tope = int((repo.ajuste("revision", {}) or {}).get("tope", TOPE))
    utiles = {r["vacante_id"] for r in todas[:tope]}
    filtradas = [r for r in todas if not cliente_id or any(p.get("cliente_id") == cliente_id
                                                           for p in r.get("perfiles") or [])]
    if pagina is None:
        pendientes = filtradas[:tope]
    else:
        pendientes = filtradas[(pagina - 1) * por_pagina:pagina * por_pagina]
    # Contrato v34: las filas con resumen (guardado de noche, SQL 018) se muestran tal cual; solo las que no lo tienen
    # leen el catálogo con su descripción y se calculan aquí, como antes.
    pendientes = [dict(r) for r in pendientes]  # la copia en memoria no se modifica
    originales = {r["vacante_id"]: r for r in todas}
    # P-12.11: la lista ligera ya no trae el resumen; se pide solo el de esta página (1 viaje) y queda en la copia en
    # memoria, para que volver a la misma página no lo pida otra vez.
    con_resumen = getattr(repo, "con_resumen", lambda: False)()
    sin_leer = [r for r in pendientes if "resumen" not in r]
    if sin_leer and con_resumen:
        guardados = repo.leer_resumenes([r["vacante_id"] for r in sin_leer])
        for r in sin_leer:
            r["resumen"] = guardados.get(r["vacante_id"])
    sin_resumen = [r for r in pendientes if not r.get("resumen")]
    faltan = [r["vacante_id"] for r in sin_resumen if "description_full" not in (r.get("catalogo_vacantes") or {})]
    filas = repo.filas_catalogo(faltan) if faltan else {}
    for r in sin_resumen:
        if r["vacante_id"] in filas:
            r["catalogo_vacantes"] = {**(r.get("catalogo_vacantes") or {}), **filas[r["vacante_id"]]}
    version = (version if version is not None else repo.operativa(fecha)) or {}
    clientes, nombres_cargo = nombres_de(version), nombres_de(version, "cargos")
    por_ubicacion = {}
    for r in todas:
        if not es_generica(r.get("ubicacion")):
            por_ubicacion[r["ubicacion"]] = por_ubicacion.get(r["ubicacion"], 0) + 1
    salida, calculados = [], {}
    for r in pendientes:
        res = r.get("resumen")
        if not res:
            res = resumen_de(_datos(r.get("catalogo_vacantes")), r.get("motivo", ""))
            calculados[r["vacante_id"]] = res
        if r["vacante_id"] in originales:
            originales[r["vacante_id"]]["resumen"] = res  # la copia en memoria ya no lo vuelve a leer ni a calcular
        frase = r.get("pista", "") if r.get("motivo") in DUDAS_DE_CARGO else res.get("frase", "")
        # P-7.F: el resumen guardado de noche trae el texto del portal; se corrige al mostrar, no al guardar.
        lugar, lugar_portal = paises.ubicacion_a_mostrar(res.get("ubicacion"))
        # 7.I: la frase y la pista guardadas antes del arreglo pueden ser la ubicación del portal tal cual.
        frase, pista_guardada = paises.corregir_ubicacion(frase), paises.corregir_ubicacion(r.get("pista", ""))
        salida.append({**{k: res.get(k, "") for k in ("titulo", "empresa", "modalidad", "salario",
                                                       "idioma", "publicada", "enlace", "sugerida", "por_que",
                                                       "nivel", "extracto")},
                       "ubicacion": lugar, "ubicacion_portal": lugar_portal,
                       "cargos": sorted({nombres_cargo.get(p.get("cargo_id"), "") for p in r.get("perfiles") or []}
                                        - {""}),
                       "vacante_id": r["vacante_id"], "paises_sugeridos": res.get("paises_sugeridos") or [],
                       "paises": res.get("paises") or [], "frase": frase,
                       "pista": pista_guardada, "sugerencia": r.get("sugerencia", []),
                       "motivo": r.get("motivo", ""), "funciones": r.get("motivo") in DUDAS_DE_CARGO,
                       "otro_oficio": r.get("motivo") == OTRO_OFICIO,  # contrato v49
                       "clientes": sorted({clientes.get(p["cliente_id"], "") for p in r.get("perfiles") or []} - {""}),
                       "cliente_ids": sorted({p["cliente_id"] for p in r.get("perfiles") or [] if p.get("cliente_id")}),
                       "ayuda_faltantes": any(p.get("faltan") for p in r.get("perfiles") or []),
                       "iguales": max(0, por_ubicacion.get(r.get("ubicacion"), 0) - 1),
                       "mas_util": r["vacante_id"] in utiles})
    por_id = numeros(repo, [s["vacante_id"] for s in salida])  # contrato v48: «ID 1234»
    for s in salida:
        s["numero"] = por_id.get(s["vacante_id"])
    if calculados and con_resumen:
        _guardar_resumenes(repo, calculados)
    if pagina is None:
        return {"pendientes": salida, "total": len(salida), "en_espera": len(todas),
                "ayudan_faltantes": sum(1 for s in salida if s["ayuda_faltantes"])}
    por_cliente = {}
    for r in todas:
        for c in {p.get("cliente_id") for p in r.get("perfiles") or []} - {None, ""}:
            por_cliente[c] = por_cliente.get(c, 0) + 1
    return {"pendientes": salida, "total": len(filtradas), "en_espera": len(todas), "pagina": pagina,
            "por_cliente": por_cliente,
            "paginas": max(1, -(-len(filtradas) // por_pagina)), "por_pagina": por_pagina,
            "ayudan_faltantes": sum(1 for r in filtradas if any(p.get("faltan") for p in r.get("perfiles") or []))}


def _guardar_resumenes(repo, resumenes):
    """18 nov: el resumen calculado al mostrar una pendiente se guarda (SQL 018) en segundo plano, para que la próxima
    vez no haya que leer su descripción. Si falla, se vuelve a calcular la próxima vez."""
    import threading

    def guardar():
        try:
            repo.resumir_revisiones(resumenes)
        except Exception as e:  # noqa: BLE001
            registro.aviso("revision:resumen", e)
    threading.Thread(target=guardar, daemon=True).start()


def decidir(repo, vacante_id, decision, codigos=(), aplicar_a_iguales=False, fecha=None, por="operador", comprobar=None,
            regenerar=True, perfiles=None, autor=None, diferir=None):
    """Aplica una decisión de la bandeja. Devuelve qué pasó (asignaciones creadas, iguales resueltas, regla y las filas
    decididas). Con `regenerar=False` (el servidor del panel, 18 nov) no rehace los borradores aquí: los rehace en
    segundo plano para que la decisión responda al momento. P-21.30: con `perfiles` (ids), «Sirve» asigna solo a esos
    (la revisión con Claude dice para quién sirve); vacío = a nadie (solo la base). `None` = a todos, como siempre.
    `autor` (P-21.30): quién queda anotado en la asignación y en el país confirmado («Claude (Andrés)»); la decisión
    sigue siendo del operador (mismas etiquetas, aprendizaje y efecto en la búsqueda que un clic).
    `diferir` (P-21.34, 12.13): una lista. Si se da, «Sirve» no comprueba el enlace antes de responder: deja en ella
    la comprobación pendiente (`comprobar_asignada` la hace después, en segundo plano)."""
    from panel.repositorio import ErrorRepositorio, hoy
    fecha = fecha or hoy()
    if decision not in DECISIONES:
        raise ErrorRepositorio("Decisión no reconocida.", 422)
    filas = repo.revisiones(vacante_id=vacante_id)
    if not filas or filas[0].get("estado") not in ("pendiente", "saltada"):
        raise ErrorRepositorio("Esta vacante ya se decidió. Recarga la bandeja.", 409)
    rev = filas[0]
    codigos = expandir(codigos)
    asignadas = 0
    funciones = rev.get("motivo") in DUDAS_DE_CARGO
    if decision == "sirve":
        # Contrato v23: varias etiquetas a la vez, de cualquier parte (LATAM y EE. UU., Mundo…). Contrato v25: las de
        # «Coincide por funciones» ya tienen la ubicación comprobada y no exigen país.
        validos = set(paises.mundo()["codigos"]) | set(paises.datos()["reconocidos"]) | {"MUNDO"}
        if (not codigos and not funciones) or set(codigos) - validos:
            raise ErrorRepositorio("Elige al menos un país o una región de la lista.", 422)
        asignadas = _asignar(repo, rev, codigos, fecha, autor or por, comprobar, perfiles, diferir)
        cambios = {"estado": "confirmada", "paises": codigos}
    elif decision == "saltar":
        cambios = {"estado": "saltada"}
    else:
        cambios = {"estado": "descartada", "paises": []}
    if decision != "saltar":  # contrato v17: quién decidió y qué; el aprendizaje solo usa decisiones de lugar del operador
        from panel.aprender import ETIQUETAS
        # Contrato v49: «No sirve» en una duda de cargo vale solo para ese cargo. Con la etiqueta de siempre, la
        # búsqueda siguiente la descartaba para todos los cargos (`decisiones_para_busqueda`).
        cambios["motivo"] = (NO_SIRVE_AL_CARGO if funciones and decision != "sirve" else
                             ETIQUETAS[decision] if por == "operador" else
                             "decidida por sugerencia clara" if por == "sugerencia" else "decidida por regla")
    repo.actualizar_revision(vacante_id, {**cambios, "decidida_en": datetime.now(timezone.utc).isoformat()})
    if funciones:
        if decision == "sirve":  # P-21.30: con `perfiles`, solo para los cargos de esos perfiles
            aprender_titulo(repo, rev if perfiles is None else
                            dict(rev, perfiles=[p for p in rev.get("perfiles") or [] if p.get("perfil_id") in perfiles]))  # contrato v25: desde mañana este título entra como similar
        # «No sirve» no archiva: la vacante puede servir a otro cargo.
    else:
        _al_catalogo(repo, rev, decision, codigos, autor or por)
    iguales, regla, decididas = 0, False, [vacante_id]
    if aplicar_a_iguales and decision in ("sirve", "otro_pais") and not es_generica(rev.get("ubicacion")):
        repo.guardar_regla({"texto": rev["ubicacion"], "origen": "operador", "activa": True,
                            "resultado": {"paises": codigos} if decision == "sirve" else {"extranjero": True},
                            "ejemplos": [vacante_id]})
        regla = True
        # Lista ligera: cada una se vuelve a leer completa al decidirla; los borradores se rehacen una vez al final.
        for otra in repo.revisiones(estado="pendiente", ligera=True):
            if otra["vacante_id"] != vacante_id and otra.get("ubicacion") == rev["ubicacion"]:
                r = decidir(repo, otra["vacante_id"], decision, codigos, False, fecha, por, comprobar, regenerar=False,
                            diferir=diferir)
                iguales += 1
                asignadas += r["asignadas"]
                decididas.append(otra["vacante_id"])
    if regenerar and decision == "sirve" and asignadas:
        try:  # los borradores pendientes y sin editar se rehacen con la vacante confirmada
            from panel import borradores
            borradores.generar(repo, fecha)
        except Exception as e:  # noqa: BLE001
            registro.aviso("revision:389", e)
    return {"decision": decision, "asignadas": asignadas, "iguales": iguales, "regla": regla, "decididas": decididas,
            "comprobando": len(diferir or ())}


def _asignar(repo, rev, codigos, fecha, por, comprobar, solo=None, diferir=None):
    """Asignaciones para los perfiles a los que ayuda la vacante confirmada: hasta su meta y sin repetir a nadie. Con
    `solo` (ids, P-21.30), únicamente entre esos perfiles."""
    from panel.ejecutor import validar_version
    from panel.repositorio import ErrorRepositorio
    if solo is not None:
        rev = dict(rev, perfiles=[p for p in rev.get("perfiles") or [] if p.get("perfil_id") in set(solo)])
    if not rev.get("perfiles"):
        return 0  # depuración completa: hoy no le sirve a nadie; la decisión queda para la base y el aprendizaje
    ejecucion = repo.ejecucion(fecha)
    version = repo.operativa(fecha)
    if not ejecucion or not version:
        raise ErrorRepositorio("Todavía no hay búsqueda de hoy. Inténtalo después de la búsqueda de las 6:30.", 409)
    cfg = validar_version(version)
    fila_catalogo = rev.get("catalogo_vacantes") or {}
    funciones = rev.get("motivo") in DUDAS_DE_CARGO
    datos = con_paises(_datos(fila_catalogo), codigos, por) if codigos else _datos(fila_catalogo)
    perfiles = {str(p.id): p for p in cfg.perfiles if p.activo}
    cargos = {str(c.id): c for c in cfg.cargos}
    ids = [p["perfil_id"] for p in rev.get("perfiles") or [] if p["perfil_id"] in perfiles]
    conteo = repo.conteo_asignaciones(ejecucion["id"], ids)
    # P-12.11: solo «¿alguno ya recibió ESTA vacante?» (1 consulta acotada), no todo su historial, que crece cada día.
    # Si la lectura falla, la decisión falla: nunca se asigna sin saberlo.
    ya_la_tienen = repo.ya_recibieron(ids, rev["vacante_id"]) if ids else set()
    nuevas = []
    for info in rev.get("perfiles") or []:
        p, cargo = perfiles.get(info["perfil_id"]), cargos.get(info.get("cargo_id"))
        # Contrato v49: hasta la meta diaria del perfil (antes, solo hasta el mínimo de 5). P-21.37: ni una más, aunque
        # la meta sea menor que 5.
        if not p or not cargo or conteo.get(str(p.id), 0) >= tope_del_dia(p.meta_diaria):
            continue
        if str(p.id) in ya_la_tienen:
            continue
        match = evaluar(datos, p, fecha)
        afinidad, evidencia = grado(datos.get("titulo", ""), cargo.model_dump(mode="json"))
        if funciones and not afinidad:
            afinidad, evidencia = "cercano", {"regla": "coincide por funciones, confirmada por el operador"}
        if not match["compatible"] or not afinidad:
            continue
        nuevas.append({"ejecucion_id": ejecucion["id"], "cliente_id": str(p.cliente_id), "perfil_id": str(p.id),
                       "cargo_id": str(cargo.id), "vacante_id": rev["vacante_id"],
                       "match_grade": entrega.GRADO_CONTRATO.get(afinidad, "similar"),
                       "explicacion": [*match["pruebas"], evidencia or {"regla": "similitud textual"},
                                       {"confirmada": {"paises": codigos, "por": por}} if codigos else
                                       {"aprobada_por": por}],  # v49 (antes `{"funciones": True}`)
                       "filtros": p.model_dump(mode="json"), "cargo_configuracion": cargo.model_dump(mode="json")})
    if nuevas:
        repo.crear_asignaciones(nuevas)
        enlace = (fila_catalogo.get("datos") or {}).get("enlace", "")
        if (comprobar or diferir is not None) and enlace and not _comprobada_hace_poco(fila_catalogo.get("datos") or {}):
            # comprobar el enlace, para poder compartirla hoy; si ya se comprobó en las últimas 24 h (v31), no.
            # P-21.34 (12.13): con `diferir`, después de responder (en segundo plano).
            tarea = {"vacante_id": rev["vacante_id"], "enlace": enlace, "titulo": datos.get("titulo", ""),
                     "datos": dict(fila_catalogo.get("datos") or {}), "clientes": sorted({n["cliente_id"] for n in nuevas})}
            if diferir is not None:
                marcar_comprobando(rev["vacante_id"])
                diferir.append(tarea)
            else:
                comprobar_asignada(repo, tarea, comprobar)
    return len(nuevas)


def _comprobada_hace_poco(datos, horas=24):
    """Si el enlace ya tiene una comprobación positiva de menos de `horas` (contrato v31: 24 h para compartir)."""
    ver = datos.get("verificacion") or {}
    if ver.get("estado") != "verificada":
        return False
    fechas = [ver.get("comprobada_en") or ""] + [e.get("comprobada_en") or "" for e in ver.get("enlaces") or []
                                                 if isinstance(e, dict) and e.get("estado") == "verificada"]
    ahora = datetime.now(timezone.utc)
    for f in fechas:
        try:
            cuando = datetime.fromisoformat(f.replace("Z", "+00:00"))
        except ValueError:
            continue
        if cuando.tzinfo and 0 <= (ahora - cuando).total_seconds() < horas * 3600:
            return True
    return False


def aplicar_confirmacion(actual, explicacion):
    """Para `servicio.resultados`: una asignación confirmada se evalúa con los países decididos."""
    for e in explicacion or []:
        if isinstance(e, dict) and isinstance(e.get("confirmada"), dict):
            return con_paises(actual, e["confirmada"].get("paises") or [], e["confirmada"].get("por", "operador"))
    return actual



# ── Contrato v17: revisión masiva por CSV (sin IA) y lista de reglas ───────────────────────────────────────────────
# Se lee de izquierda a derecha: la respuesta sugerida, por qué, y los datos para comprobarla (ampliación v17).
COLUMNAS_CSV = ["decision", "pais", "por_que", "cargo", "empresa", "ubicacion", "modalidad", "frase_del_aviso", "enlace",
                "le_serviria_a", "aplicar_a_iguales", "comentario", "numero", "vacante_id"]
PREGUNTA = ("¿Puede postularse alguien que vive en LATAM o en España? Sí → «sí» y el país (o LATAM). Solo de otro país → "
            "«otro país». No se puede saber → «no sirve». La columna «decision» ya trae una sugerencia: corrige solo las "
            "que veas mal y lee las que vienen vacías.")
_DECISIONES_CSV = {"sirve": "sirve", "si": "sirve", "si sirve": "sirve", "otro pais": "otro_pais",
                   "otro_pais": "otro_pais", "solo otro pais": "otro_pais", "no sirve": "no_sirve", "no_sirve": "no_sirve",
                   "no": "no_sirve", "saltar": "saltar"}
_SI = {"si", "x", "true", "1", "yes"}


def exportar_csv(repo, fecha):
    """Todas las pendientes (no solo las 10 de la vista) con columnas para llenar."""
    import csv
    import io
    version = repo.operativa(fecha) or {}
    clientes = nombres_de(version)
    from panel.sugerir import ETIQUETA, sugerir
    salida = io.StringIO()
    escritor = csv.writer(salida)
    escritor.writerow(COLUMNAS_CSV)
    escritor.writerow(["", "", PREGUNTA] + [""] * (len(COLUMNAS_CSV) - 3))  # sin vacante_id: al subir se ignora
    filas = []
    # Contrato v25: el CSV es de ubicaciones; las de funciones se deciden en el panel.
    pendientes = [r for r in repo.revisiones(estado="pendiente") if r.get("motivo") not in DUDAS_DE_CARGO]
    por_id = numeros(repo, [r["vacante_id"] for r in pendientes])  # contrato v48: «ID 1234»
    for r in pendientes:
        datos = _datos_ligeros(r.get("catalogo_vacantes"))
        s = sugerir(datos)
        nombres = sorted({clientes.get(p["cliente_id"], "") for p in r.get("perfiles") or []} - {""})
        filas.append(((s["grupo"], -r.get("prioridad", 0)), [
            ETIQUETA[s["decision"]], texto_paises(s["paises"]), s["motivo"], datos.get("titulo", ""),
            datos.get("empresa", ""), paises.corregir_ubicacion(datos.get("ubicacion")), datos.get("modalidad", ""),
            s["frase"],
            datos.get("enlace", ""), ", ".join(nombres), "", "", por_id.get(r["vacante_id"], ""), r["vacante_id"]]))
    for _, fila in sorted(filas, key=lambda x: x[0]):
        escritor.writerow(fila)
    return "﻿" + salida.getvalue()  # BOM: Excel lo abre con tildes correctas


def texto_paises(codigos):
    """«LATAM», «LATAM y España» o los nombres: lo que se escribe en la columna «pais»."""
    d = paises.datos()
    codigos = list(codigos or [])
    if set(d["latam"]) <= set(codigos):
        return "LATAM y España" if "ES" in codigos else "LATAM"
    nombres = {p["codigo"]: p["nombre"] for p in d["cubiertos"]}
    return ", ".join(nombres.get(c, c) for c in codigos)


def leer_paises(texto):
    """Lo contrario de `texto_paises`: acepta nombres, siglas, «LATAM», «LATAM y España» o «todos». '?' si no se entiende."""
    d = paises.datos()
    nombres = {normalizar.texto(p["nombre"]): p["codigo"] for p in d["cubiertos"]}
    codigos = []
    for crudo in [x.strip() for x in re.split(r"[,/;]| y | e | o | u | and | or ", texto or "") if x.strip()]:
        t = normalizar.texto(crudo)
        if t in ("latam", "latinoamerica", "america latina", "latin america"):
            nuevos = list(d["latam"])
        elif t in ("sudamerica", "suramerica", "south america"):
            nuevos = grupos_paises()["SUDAMERICA"]
        elif t in ("centroamerica", "central america"):
            nuevos = grupos_paises()["CENTROAMERICA"]
        elif t in ("todos", "todas", "latam y espana"):
            nuevos = list(d["codigos"])
        elif len(crudo) == 2 and crudo.upper() in d["codigos"]:
            nuevos = [crudo.upper()]
        else:
            nuevos = [nombres.get(t, "?")]
        codigos += [c for c in nuevos if c not in codigos]
    return codigos


def importar_csv(repo, contenido, fecha=None, comprobar=None):
    """Aplica cada fila llenada como un clic en la bandeja. Devuelve aplicadas, omitidas y errores por fila."""
    import csv
    import io
    texto = (contenido or "").lstrip("﻿")
    try:
        dialecto = csv.Sniffer().sniff(texto[:4000], delimiters=",;\t")
    except csv.Error:
        dialecto = csv.excel
    filas = list(csv.DictReader(io.StringIO(texto), dialect=dialecto))[:GUARDADAS_COMPLETA + 1]
    resultado = {"aplicadas": 0, "omitidas": 0, "errores": []}
    for n, fila in enumerate(filas, start=2):
        if not (fila.get("vacante_id") or "").strip():
            continue  # la fila de instrucciones
        decision = _DECISIONES_CSV.get(normalizar.texto(fila.get("decision") or ""))
        if not decision:
            if (fila.get("decision") or "").strip():
                resultado["errores"].append({"fila": n, "motivo": "Decisión no reconocida: usa sirve, otro país, no sirve o saltar."})
            else:
                resultado["omitidas"] += 1
            continue
        codigos = leer_paises(fila.get("pais") or "")
        if decision == "sirve" and not codigos:
            codigos = (fila.get("pais_sugerido") or "").split()
        try:
            decidir(repo, (fila.get("vacante_id") or "").strip(), decision, codigos,
                    normalizar.texto(fila.get("aplicar_a_iguales") or "") in _SI, fecha, "operador", comprobar)
            resultado["aplicadas"] += 1
        except Exception as e:  # noqa: BLE001 — se informa la fila y se sigue con las demás
            resultado["errores"].append({"fila": n, "motivo": getattr(e, "mensaje", None) or str(e)[:200]})
    return resultado


def listar_reglas(repo):
    nombres = {p["codigo"]: p["nombre"] for p in paises.datos()["paises"]}
    salida = []
    for r in repo.reglas():
        res = r.get("resultado") or {}
        salida.append({"texto": r["texto"], "origen": r.get("origen", ""), "activa": r.get("activa", True),
                       "usos": int(r.get("usos") or 0), "conflictos": int(r.get("conflictos") or 0),
                       "resultado": ", ".join(nombres.get(c, c) for c in res.get("paises", [])) or "Solo otro país",
                       "ejemplos": (r.get("ejemplos") or [])[:3]})
    return {"reglas": sorted(salida, key=lambda x: (not x["activa"], x["origen"] != "aprendida", -x["usos"], x["texto"]))}


def _al_catalogo(repo, rev, decision, codigos, por):
    """Contrato v17: la base queda depurada al momento (la búsqueda siguiente lo mantiene con `decisiones_operador`)."""
    if decision == "saltar" or not hasattr(repo, "archivar_catalogo"):
        return
    try:
        if decision == "sirve":
            datos = dict((rev.get("catalogo_vacantes") or {}).get("datos") or {})
            if datos:
                repo.actualizar_catalogo_datos(rev["vacante_id"], con_paises(datos, codigos, por))
        else:
            repo.archivar_catalogo(rev["vacante_id"], "descartada por el operador")
    except Exception as e:  # noqa: BLE001 — la decisión ya quedó guardada; la búsqueda siguiente la aplica igual
        registro.aviso("revision:585", e)


def decisiones_para_busqueda(filas):
    """{vacante_id: decisión} para `bodega` (`confirmar_ubicacion.aplicar_operador`)."""
    from panel.aprender import ETIQUETAS
    salida = {}
    for f in filas or []:
        if f.get("estado") == "confirmada" and f.get("paises"):
            salida[f["vacante_id"]] = {"paises": list(f["paises"])}
        elif f.get("estado") == "descartada" and f.get("motivo") == ETIQUETAS["otro_pais"]:
            salida[f["vacante_id"]] = {"extranjero": True}
        elif f.get("estado") == "descartada" and f.get("motivo") == ETIQUETAS["no_sirve"]:
            salida[f["vacante_id"]] = {"descartada": True}
    return salida


_TRABAJO = {"estado": "inactivo", "avance": {"leidas": 0, "total": 0}, "resultado": None, "error": ""}
_CANDADO_TRABAJO = __import__("threading").Lock()


def estado_carga():
    """Lo que el panel consulta cada 2 s mientras corre «Cargar todas» (sin datos de clientes)."""
    return {k: (dict(v) if isinstance(v, dict) else v) for k, v in _TRABAJO.items()}


def iniciar_carga(repo, fecha):
    """Arranca «Cargar todas» en segundo plano (una a la vez) y responde al instante: una petición larga podía
    cortarse en el alojamiento y el botón se quedaba sin respuesta (13 nov)."""
    import threading
    with _CANDADO_TRABAJO:
        if _TRABAJO["estado"] == "en_curso":
            return estado_carga()
        _TRABAJO.update(estado="en_curso", avance={"leidas": 0, "total": 0}, resultado=None, error="")

    def avance(leidas, total):
        _TRABAJO["avance"] = {"leidas": leidas, "total": total}

    def correr():
        from panel.repositorio import ErrorRepositorio
        try:
            resultado = cargar_todas(repo, fecha, avance)
            _TRABAJO.update(estado="listo", resultado=resultado)
        except ErrorRepositorio as e:
            _TRABAJO.update(estado="error", error=getattr(e, "mensaje", "") or "No se pudo cargar la bandeja.")
        except Exception:  # noqa: BLE001 — nunca se muestran datos internos; el panel ofrece reintentar
            _TRABAJO.update(estado="error", error="No se pudo cargar la bandeja. Inténtalo de nuevo en unos minutos.")
    threading.Thread(target=correr, name="cargar-dudosas", daemon=True).start()
    return estado_carga()


def cargar_todas(repo, fecha, avance=None):
    """Botón «Cargar todas las dudosas de la base»: llena la bandeja al momento, sin esperar la búsqueda."""
    from panel.ejecutor import validar_version
    from panel.repositorio import ErrorRepositorio
    version = repo.operativa(fecha)
    if not version:
        raise ErrorRepositorio("Primero programa una configuración en «Cargos y metas».", 409)
    cfg = validar_version(version)
    ejecucion = repo.ejecucion(fecha)
    conteo = repo.conteo_asignaciones(ejecucion["id"], [str(p.id) for p in cfg.perfiles]) if ejecucion else {}
    estrictas = {p.id: conteo.get(str(p.id), 0) for p in cfg.perfiles}
    return preparar_cola(repo, cfg, fecha, estrictas, completa=True, avance=avance)


# ── Descarga de la base para el cliente (13 nov): `ofertas` sin las vacantes con país sin confirmar ──────────────────
EXCLUIDAS_BASE = {"descartada por el operador"}


def sin_confirmar(fila):
    """True si la vacante de esta fila de `ofertas` tiene el país sin confirmar o el operador la descartó."""
    cat = fila.get("catalogo_vacantes") or {}
    razon = cat.get("reason") or ""
    return cat.get("confianza") == "baja" or razon.startswith(POR_CONFIRMAR) or razon in EXCLUIDAS_BASE


def _celda(columna, valor):
    """Un valor con el formato CSV del contrato v1: listas separadas por «|», idiomas como «en:B2:1», fecha y hora
    `AAAA-MM-DDThh:mm:ssZ`. Los textos (descripción incluida) van tal cual: el CSV pone comillas a sus saltos de línea."""
    from buscador import contrato
    if valor is None or valor == "":
        return ""
    if columna == "language_requirements" and isinstance(valor, list):
        partes = []
        for x in valor:
            if isinstance(x, dict):
                partes.append(f'{x.get("language") or ""}:{x.get("level") or ""}:{0 if x.get("required") is False else 1}')
            else:
                partes.append(str(x))
        return "|".join(partes)
    if isinstance(valor, list):
        return "|".join(str(x) for x in valor if x not in (None, ""))
    if columna == "scraped_at":
        from datetime import datetime, timezone
        try:
            instante = datetime.fromisoformat(str(valor).replace("Z", "+00:00"))
            return instante.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            return str(valor)
    if columna in ("published_date", "delivery_date"):
        return str(valor)[:10]
    if columna in contrato.NUMEROS and isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor)


def _clave_oferta(fila):
    return fila.get("vacante_id") or fila.get("external_id") or fila.get("id")


def exportar_base(repo, fecha=None, cliente_id=None, todo=False):
    """Compatibilidad: (texto, incluidas, omitidas_sin_confirmar, sin_fila) de `exportar_base_detalle`; `sin_fila`
    suma los posts y las asignadas sin fila que no se pudo armar."""
    d = exportar_base_detalle(repo, fecha=fecha, cliente_id=cliente_id, todo=todo)
    return d["texto"], d["incluidas"], d["sin_confirmar"], d["posts"] + d["sin_fila"]


def exportar_base_detalle(repo, fecha=None, cliente_id=None, todo=False):
    """CSV con las columnas y el formato del contrato (v1 y sus extras, `buscador/contrato.py`), sin las vacantes con
    país sin confirmar ni las descartadas (reunión del 14 nov: general o por cliente, de un día o de toda la base). Una
    fila por vacante; la misma vacante asignada a dos clientes sale en el archivo de cada uno.
    - General de un día: las filas entregadas ese día más las vacantes asignadas ese día por el panel.
    - General de toda la base: todas las filas de `ofertas` más todo lo que el panel asignó.
    - Por cliente: las vacantes que el panel le asignó (ese día, o siempre con `todo`).
    P-24.5 (CSV completo): una vacante formal asignada que no está en `ofertas` (por ejemplo una rescatada, contrato
    §7: no va a `ofertas`) se añade armando su fila EN MEMORIA desde `catalogo_vacantes` con `entrega.filas_de`, con
    las mismas columnas. Nunca se escribe en `ofertas`. Lo que queda fuera se cuenta por motivo y nunca se inventa:
    `posts` (sin ficha formal), `sin_confirmar` (país sin confirmar o descartada) y `sin_fila` (sin vacante en el
    catálogo o sin enlace comprobado). Devuelve {texto, incluidas, completadas, sin_confirmar, posts, sin_fila}."""
    import csv
    import io
    from buscador import contrato
    if cliente_id:
        ids = set(repo.vacantes_asignadas(fecha=None if todo else fecha, cliente_id=cliente_id))
        filas = repo.ofertas_de(vacante_ids=sorted(ids))
    elif todo or not fecha:
        filas = repo.base_ofertas()
        asignadas = getattr(repo, "vacantes_asignadas", None)  # un repositorio sin panel solo tiene `ofertas`
        ids = set(asignadas()) if asignadas else set()
    else:
        filas = repo.ofertas_de(fecha=fecha)
        vistas = {f.get("vacante_id") for f in filas}
        ids = set(repo.vacantes_asignadas(fecha=fecha))
        extra = ids - vistas
        if extra:
            filas += repo.ofertas_de(vacante_ids=sorted(extra))
    unicas = {}
    for f in filas:
        unicas.setdefault(_clave_oferta(f), f)
    filas = list(unicas.values())
    faltan = ids - {f.get("vacante_id") for f in filas}
    armadas, cuenta = _filas_en_memoria(repo, faltan, None if todo else fecha, cliente_id,
                                        {f.get("external_id") for f in filas})
    filas += armadas
    incluidas = [f for f in filas if not sin_confirmar(f)]
    columnas = contrato.COLUMNAS + contrato.EXTRAS
    por_id = numeros(repo, [f.get("vacante_id") for f in incluidas])
    salida = io.StringIO()
    escritor = csv.writer(salida)
    escritor.writerow(columnas + ["numero"])  # contrato v48: el «ID 1234» de los mensajes, al final
    for f in incluidas:
        # P-7.F: `ofertas.location` guarda el texto del portal (v1 no se reescribe); el CSV lleva el corregido.
        f = {**f, "location": paises.corregir_ubicacion(f.get("location"))}
        escritor.writerow([_celda(c, f.get(c)) for c in columnas] + [por_id.get(f.get("vacante_id"), "")])
    enlaces = [{"titulo": f.get("job_title") or "", "empresa": f.get("company_name") or "",
                "enlace": f.get("offer_url") or "", "estado": _estado_enlace(f)} for f in filas]
    return {"texto": "\ufeff" + salida.getvalue(), "incluidas": len(incluidas),
            "completadas": sum(not sin_confirmar(f) for f in armadas),
            "sin_confirmar": len(filas) - len(incluidas), "posts": cuenta["posts"], "sin_fila": cuenta["sin_fila"],
            "enlaces": enlaces + cuenta["fuera"]}


ESTADO_POST = "post: escribir a quien publica"
ESTADO_SIN_COMPROBAR = "dudosa: sin enlace comprobado"
ESTADO_SIN_CATALOGO = "dudosa: sin datos en el catálogo"


def _estado_enlace(fila):
    """P-24.5: el estado de una fila en «Todos los enlaces»: lo dudoso va marcado y nunca parece listo."""
    cat = fila.get("catalogo_vacantes") or {}
    if (cat.get("reason") or "") in EXCLUIDAS_BASE:
        return "descartada por el operador"
    if sin_confirmar(fila):
        return "dudosa: país sin confirmar"
    if fila.get("status") not in (None, "", "active") or cat.get("status") not in (None, "active"):
        return "cerrada o retirada"
    return "enlace comprobado"


def exportar_enlaces(repo, fecha=None, cliente_id=None, todo=False):
    """P-24.5 (botón «Todos los enlaces»): archivo aparte y sencillo con TODO lo asignado (título, empresa, enlace,
    estado), también lo que el CSV del contrato deja fuera, con los posts y las dudosas marcadas. No cambia el CSV del
    contrato (sus columnas se suben a otra plataforma). Devuelve (texto, filas)."""
    import csv
    import io
    d = exportar_base_detalle(repo, fecha=fecha, cliente_id=cliente_id, todo=todo)
    salida = io.StringIO()
    escritor = csv.writer(salida)
    escritor.writerow(["titulo", "empresa", "enlace", "estado"])
    for e in d["enlaces"]:
        escritor.writerow([e["titulo"], e["empresa"], e["enlace"], e["estado"]])
    return "\ufeff" + salida.getvalue(), len(d["enlaces"])


def _filas_en_memoria(repo, faltan, fecha, cliente_id, vistos):
    """P-24.5: filas del contrato para las asignadas que no están en `ofertas`, armadas en memoria (nunca se guardan).
    Devuelve (filas, {"posts", "sin_fila", "fuera"}); las de país sin confirmar vuelven como fila y las aparta
    `sin_confirmar`."""
    cuenta = {"posts": 0, "sin_fila": 0, "fuera": []}  # `fuera`: lo que no tiene fila, para «Todos los enlaces»
    if not faltan:
        return [], cuenta
    leer = getattr(repo, "asignadas_detalle", None)
    detalle = {}
    if leer:
        for a in leer(sorted(faltan), fecha=fecha, cliente_id=cliente_id):
            detalle.setdefault(a.get("vacante_id"), a)  # la misma vacante en dos cargos o clientes: una sola fila
    filas = []
    for vid in sorted(faltan):
        a = detalle.get(vid) or {}
        cat = a.get("catalogo_vacantes") or {}
        datos = dict(cat.get("datos") or {})
        enlace = {"titulo": datos.get("titulo") or "", "empresa": datos.get("empresa") or "",
                  "enlace": datos.get("enlace_directo") or datos.get("enlace") or ""}
        if datos.get("tipo") == "post":
            cuenta["posts"] += 1  # un post no tiene ficha formal: no se le inventa fila
            cuenta["fuera"].append({**enlace, "estado": ESTADO_POST})
            continue
        if not datos.get("titulo") or not datos.get("verificacion") or not (datos.get("enlace") or
                                                                          datos.get("enlace_directo")):
            cuenta["sin_fila"] += 1
            cuenta["fuera"].append({**enlace, "estado": ESTADO_SIN_COMPROBAR if datos else ESTADO_SIN_CATALOGO})
            continue
        datos.update(id=vid, empresa=datos.get("empresa") or "",
                     _descripcion=cat.get("description_full") or datos.get("_descripcion") or "")
        dia = ((a.get("panel_ejecuciones") or {}).get("fecha") or fecha or "")[:10]
        rol = a.get("cargo_id") or "cargo"
        armadas = entrega.filas_de({rol: [(datos, a.get("match_grade") or "")]},
                                   [{"id": rol, "nombre": a.get("cargo") or ""}], dia, cat.get("observed_at") or "")
        if not armadas:
            cuenta["sin_fila"] += 1  # sin enlace comprobado: no se entrega ni se comparte
            cuenta["fuera"].append({**enlace, "estado": ESTADO_SIN_COMPROBAR})
            continue
        fila = armadas[0]
        if fila["external_id"] in vistos:
            continue  # Thermos: el mismo enlace ya va en otra fila (agrupada con otra vacante); una sola fila
        vistos.add(fila["external_id"])
        fila["status"] = "active" if (cat.get("status") or "active") == "active" else "closed"
        fila["catalogo_vacantes"] = {"reason": cat.get("reason"), "status": cat.get("status"),
                                     "confianza": datos.get("confianza_pais")}
        filas.append(fila)
    return filas, cuenta


TOPE_APRENDIDOS = 200


def aprender_titulo(repo, rev):
    """Contrato v25: el título aprobado desde «Coincide por funciones» se guarda para sus cargos en
    `panel_ajustes.titulos_aprendidos` (sin repetir, hasta 200 por cargo)."""
    titulo = " ".join(str((_datos(rev.get("catalogo_vacantes")) or {}).get("titulo") or "").split())
    if not titulo or not hasattr(repo, "guardar_ajuste"):
        return False
    try:
        aprendidos = dict(repo.ajuste("titulos_aprendidos", {}) or {})
        for cargo_id in {p.get("cargo_id") for p in rev.get("perfiles") or [] if p.get("cargo_id")}:
            lista = list(aprendidos.get(cargo_id) or [])
            if titulo.casefold() not in {t.casefold() for t in lista}:
                aprendidos[cargo_id] = (lista + [titulo])[-TOPE_APRENDIDOS:]
        repo.guardar_ajuste("titulos_aprendidos", aprendidos)
        return True
    except Exception:  # noqa: BLE001 — la asignación ya quedó hecha; aprender es una ayuda
        return False

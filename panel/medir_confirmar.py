"""P-15.1: medición de «Por confirmar» en SOLO LECTURA (solo cifras con claves fijas).

Dice cuántas esperan hoy, su antigüedad y POR QUÉ está cada una (qué regla quedó en duda), qué pasaría con cada una si
se volviera a evaluar hoy con las reglas duras de la persona, y cómo terminaron las de los últimos 14 días. También mide
cuántas decisiones del operador son consistentes (mismo cargo y título, o mismo cargo, modalidad y lugar) para proponer
el mínimo de evidencias del aprendizaje.

Lo llama `buscador.diagnostico_entrega` (Actions → Diagnóstico → medir_entrega). Todo lo que sale pasa por su lista
blanca: nunca títulos, empresas, lugares, ids ni nombres; solo cifras, fechas y estas claves.
"""
from collections import Counter, defaultdict
from datetime import date, datetime, timezone

from buscador import entrega, normalizar
from panel import contenido, revision
from panel.afinidad import evaluar
from panel.repositorio import paginar
from panel.terminos import grado

DIAS_HISTORIAL = 14
EDADES = ("0_2", "3_7", "8_30", "mas_30", "sin_fecha")
DUDAS = ("ubicacion", "funciones", "otro_oficio", "depuracion")
LUGARES = ("ya_resuelta", "zona_horaria", "remota_sin_region", "remota_ambigua", "oficina_ambigua", "sin_modalidad")
ENLACES = ("abierta_24h", "abierta_vieja", "cerrada", "bloqueo", "sin_comprobar")
RESULTADOS = ("cumple_todo", "cumple_salvo_enlace", "falta_lugar", "falta_cargo", "otro_oficio_sigue", "ya_recibida",
              "fuera_de_plazo", "sin_perfil_activo", "otro")
FINALES = ("pendiente", "confirmada_operador", "confirmada_auto", "descartada_operador", "descartada_auto",
           "descartada_cerrada", "vencida_sin_candidata_o_7d", "vencida_resuelta_sola", "vencida_posible_cierre",
           "vencida_no_le_sirve", "vencida_tope", "vencida_otra", "saltada")
DESPUES = ("aceptadas_solas", "descartadas_por_enlace", "no_sirve_aprendido", "tope_antiguedad", "quedan")
CLAVES = frozenset({
    *EDADES, *DUDAS, *LUGARES, *ENLACES, *RESULTADOS, *FINALES, *DESPUES, "despues",
    "detalle_por_confirmar", "pendientes_hoy", "por_duda", "por_edad", "por_edad_publicacion", "por_lugar",
    "por_enlace", "por_resultado", "con_descripcion", "sin_descripcion", "idioma_desconocido", "por_dia", "entradas",
    "decisiones_operador", "cargo_sirve", "cargo_no_sirve", "lugar_sirve", "lugar_otro_pais", "lugar_no_sirve",
    "consistencia", "grupos_cargo_titulo", "grupos_lugar", "con_1", "con_2", "con_3", "con_5", "mixtos",
    "pendientes_resueltas_con_n", "n_2", "n_3", "n_5", "por_duda_y_resultado", "errores"})

_ETIQUETAS_OPERADOR = {"confirmada por operador", "otro país (operador)", "no sirve (operador)",
                       revision.NO_SIRVE_AL_CARGO}


def _edad(desde, hasta):
    try:
        dias = (date.fromisoformat(str(hasta)[:10]) - date.fromisoformat(str(desde)[:10])).days
    except (TypeError, ValueError):
        return "sin_fecha"
    return "0_2" if dias <= 2 else "3_7" if dias <= 7 else "8_30" if dias <= 30 else "mas_30"


def tipo_duda(motivo):
    if motivo == revision.FUNCIONES:
        return "funciones"
    if motivo == revision.OTRO_OFICIO:
        return "otro_oficio"
    return "depuracion" if motivo == revision.DEPURACION else "ubicacion"


def tipo_duda_decidida(fila):
    """En una fila ya decidida el motivo es la etiqueta de la decisión: la duda se deduce de la pista guardada."""
    pista = str(fila.get("pista") or "")
    if fila.get("motivo") == revision.NO_SIRVE_AL_CARGO or pista.startswith("Funciones encontradas"):
        return "funciones"
    if pista.startswith("No nombra las funciones"):
        return "otro_oficio"
    return "ubicacion"


def lugar_de(datos, catalogo):
    if catalogo.get("reason") != revision.POR_CONFIRMAR:
        return "ya_resuelta"
    if datos.get("nota_pais") == "por zona horaria":
        return "zona_horaria"
    modo = datos.get("modalidad")
    if modo == "remoto":
        return "remota_ambigua" if datos.get("paises") or datos.get("paises_mundo") else "remota_sin_region"
    return "oficina_ambigua" if modo in ("hibrido", "presencial") else "sin_modalidad"


def enlace_de(datos, ahora):
    ver = datos.get("verificacion") or {}
    if ver.get("estado") == "verificada":
        return "abierta_24h" if revision._comprobada_hace_poco(datos) else "abierta_vieja"
    if ver.get("estado") == "rechazada":
        return "cerrada"
    motivo = str(ver.get("motivo") or "").lower()
    if any(x in motivo for x in ("bloque", "captcha", "403", "429", "fallo", "conexi", "sesi")):
        return "bloqueo"
    return "sin_comprobar"


def reevaluar(datos, perfiles, cfg, operativos, recibidas, fecha, enlace):
    """Lo mejor que le pasaría hoy a la vacante con las reglas duras de cada persona a la que ayudaba."""
    activos = {str(p.id): p for p in cfg.perfiles_activos()}
    orden = {r: i for i, r in enumerate(RESULTADOS)}
    mejor = "sin_perfil_activo"
    for info in perfiles or []:
        p, raw = activos.get(str(info.get("perfil_id"))), operativos.get(str(info.get("cargo_id")))
        if not p or raw is None:
            continue
        if datos.get("_vid") in recibidas.get(str(p.id), set()):
            r = "ya_recibida"
        else:
            afinidad, _ = grado(datos.get("titulo") or "", raw, cercanos=True)
            match = evaluar(datos, p, fecha)
            fuera = {"publicación fuera del plazo", "fecha de publicación sin confirmar"} & set(match["motivos"])
            if afinidad not in entrega.GRADOS:
                r = "falta_cargo"
            elif contenido.evidencia(datos.get("titulo"), datos.get("_descripcion"), raw)["otro_oficio"]:
                r = "otro_oficio_sigue"
            elif fuera:
                r = "fuera_de_plazo"
            elif not match["compatible"]:
                r = "falta_lugar" if set(match["motivos"]) & revision.MOTIVOS_PAIS else "otro"
            elif revision.cumple_reglas_duras(datos, p, raw, fecha):
                r = "cumple_todo"  # la misma regla con que `revision.aceptar_solas` la asigna sola
            else:
                r = "cumple_salvo_enlace"
        if orden[r] < orden[mejor]:
            mejor = r
    return mejor


def _final(fila):
    estado, motivo = fila.get("estado"), fila.get("motivo") or ""
    if estado == "pendiente":
        return "pendiente"
    if estado == "saltada":
        return "saltada"
    if estado == "confirmada":
        return "confirmada_operador" if motivo in _ETIQUETAS_OPERADOR else "confirmada_auto"
    if estado == "descartada":
        if motivo == revision.CERRADA:
            return "descartada_cerrada"
        return "descartada_operador" if motivo in _ETIQUETAS_OPERADOR else "descartada_auto"
    if motivo == revision.RESUELTA_SOLA:
        return "vencida_resuelta_sola"
    if motivo == revision.POSIBLE_CIERRE:
        return "vencida_posible_cierre"
    if motivo == revision.NO_LE_SIRVE:
        return "vencida_no_le_sirve"
    if motivo == revision.TOPE_ANTIGUEDAD:
        return "vencida_tope"
    # `vencer_revisiones` sin motivo deja el de la duda: así vencían a los 7 días o al no salir como candidatas.
    if not motivo or motivo in (revision.MOTIVO, revision.FUNCIONES, revision.OTRO_OFICIO, revision.DEPURACION):
        return "vencida_sin_candidata_o_7d"
    return "vencida_otra"


def consistencia(decididas, clave):
    """{con_1, con_2, con_3, con_5, mixtos}: grupos (por `clave`) con N o más decisiones iguales y 0 contrarias."""
    grupos = defaultdict(Counter)
    for f in decididas:
        k = clave(f)
        if k:
            grupos[k][f["_decision"]] += 1
    salida = Counter()
    for c in grupos.values():
        if len(c) > 1:
            salida["mixtos"] += 1
            continue
        n = sum(c.values())
        for m in (1, 2, 3, 5):
            salida[f"con_{m}"] += n >= m
    return {k: salida.get(k, 0) for k in ("con_1", "con_2", "con_3", "con_5", "mixtos")}, grupos


def _clave_cargo_titulo(f):
    titulo = normalizar.titulo_base(f.get("_titulo") or "")
    cargos = sorted({str(p.get("cargo_id")) for p in f.get("perfiles") or [] if isinstance(p, dict)})
    return (tuple(cargos), normalizar.texto(titulo)) if titulo and cargos else None


def _clave_lugar(f):
    cargos = sorted({str(p.get("cargo_id")) for p in f.get("perfiles") or [] if isinstance(p, dict)})
    lugar = revision.clave_ubicacion(f.get("ubicacion") or "")
    return (tuple(cargos), f.get("_modalidad") or "", lugar) if cargos and lugar else None


def calcular(fecha, cfg, operativos, recibidas, pendientes, historial, decididas, ahora=None):
    ahora = ahora or datetime.now(timezone.utc)
    cont = defaultdict(Counter)
    por_duda_resultado = defaultdict(Counter)
    rechazos = revision.rechazos_aprendidos(None, [{**f, "catalogo_vacantes": {"titulo": f.get("_titulo")}}
                                                   for f in decididas])
    despues = Counter()
    for fila in pendientes:
        cat = fila.get("catalogo_vacantes") or {}
        duda = tipo_duda(fila.get("motivo"))
        cont["por_duda"][duda] += 1
        cont["por_edad"][_edad(fila.get("creada_en"), fecha)] += 1
        try:
            datos = dict(revision._datos(cat), _vid=fila["vacante_id"])
        except Exception:  # noqa: BLE001 - una fila rara se cuenta y no tumba la medición
            cont["errores"]["errores"] += 1
            continue
        cont["por_edad_publicacion"][_edad(datos.get("fecha_publicacion"), fecha)] += 1
        if duda in ("ubicacion", "depuracion"):
            cont["por_lugar"][lugar_de(datos, cat)] += 1
        enlace = enlace_de(datos, ahora)
        cont["por_enlace"][enlace] += 1
        cont["texto"]["con_descripcion" if len(datos.get("_descripcion") or "") >= 200 else "sin_descripcion"] += 1
        if datos.get("idioma") not in ("es", "en"):
            cont["texto"]["idioma_desconocido"] += 1
        r = reevaluar(datos, fila.get("perfiles"), cfg, operativos, recibidas, fecha, enlace)
        cont["por_resultado"][r] += 1
        por_duda_resultado[duda][r] += 1
        # P-15.1, después: lo que harían las reglas nuevas con esta pendiente (en el orden de `preparar_cola`).
        cargos = {str(i.get("cargo_id")) for i in fila.get("perfiles") or [] if isinstance(i, dict)}
        if enlace == "cerrada":
            despues["descartadas_por_enlace"] += 1
        elif _edad(fila.get("creada_en"), fecha) in ("mas_30",):
            despues["tope_antiguedad"] += 1
        elif r == "cumple_todo":
            despues["aceptadas_solas"] += 1
        elif duda in ("funciones", "otro_oficio") and cargos and all(
                (c, revision.clave_titulo(datos.get("titulo"))) in rechazos for c in cargos):
            despues["no_sirve_aprendido"] += 1
        else:
            despues["quedan"] += 1
    por_dia = defaultdict(Counter)
    for fila in historial:
        dia = str(fila.get("creada_en") or "")[:10]
        if dia:
            por_dia[dia]["entradas"] += 1
            por_dia[dia][_final(fila)] += 1
    decisiones = Counter()
    for f in decididas:
        duda = tipo_duda_decidida(f)
        d = f["_decision"]
        decisiones[("cargo_" if duda != "ubicacion" else "lugar_") + d] += 1
    cargo = [f for f in decididas if tipo_duda_decidida(f) != "ubicacion"]
    lugar = [f for f in decididas if tipo_duda_decidida(f) == "ubicacion"]
    c_cargo, grupos_cargo = consistencia(cargo, _clave_cargo_titulo)
    c_lugar, grupos_lugar = consistencia(lugar, _clave_lugar)
    resueltas = Counter()
    for fila in pendientes:
        duda = tipo_duda(fila.get("motivo"))
        g = grupos_cargo if duda in ("funciones", "otro_oficio") else grupos_lugar
        k = (_clave_cargo_titulo if duda in ("funciones", "otro_oficio") else _clave_lugar)(fila)
        c = g.get(k) if k else None
        if c and len(c) == 1:
            n = sum(c.values())
            for m in (2, 3, 5):
                resueltas[f"n_{m}"] += n >= m
    return {"detalle_por_confirmar": {
        "pendientes_hoy": len(pendientes),
        **{k: {x: cont[k].get(x, 0) for x in orden} for k, orden in (
            ("por_duda", DUDAS), ("por_edad", EDADES), ("por_edad_publicacion", EDADES), ("por_lugar", LUGARES),
            ("por_enlace", ENLACES), ("por_resultado", RESULTADOS))},
        "con_descripcion": cont["texto"].get("con_descripcion", 0),
        "sin_descripcion": cont["texto"].get("sin_descripcion", 0),
        "idioma_desconocido": cont["texto"].get("idioma_desconocido", 0),
        "por_duda_y_resultado": {d: {r: por_duda_resultado[d].get(r, 0) for r in RESULTADOS}
                                 for d in DUDAS if d in por_duda_resultado},
        "por_dia": {d: {k: c.get(k, 0) for k in ("entradas", *FINALES)} for d, c in sorted(por_dia.items())},
        "decisiones_operador": {k: decisiones.get(k, 0) for k in
                                ("cargo_sirve", "cargo_no_sirve", "lugar_sirve", "lugar_otro_pais", "lugar_no_sirve")},
        "consistencia": {"grupos_cargo_titulo": c_cargo, "grupos_lugar": c_lugar},
        "pendientes_resueltas_con_n": {k: resueltas.get(k, 0) for k in ("n_2", "n_3", "n_5")},
        "despues": {k: despues.get(k, 0) for k in DESPUES},
        "errores": cont["errores"].get("errores", 0),
    }}


def _decision(fila):
    estado, motivo = fila.get("estado"), fila.get("motivo") or ""
    if estado == "confirmada" and motivo == "confirmada por operador":
        return "sirve"
    if estado == "descartada" and motivo == "otro país (operador)":
        return "otro_pais"
    if estado == "descartada" and motivo in ("no sirve (operador)", revision.NO_SIRVE_AL_CARGO):
        return "no_sirve"
    return ""


def leer(repo, fecha, cfg, operativos, recibidas):
    from datetime import timedelta
    desde = (date.fromisoformat(fecha) - timedelta(days=DIAS_HISTORIAL - 1)).isoformat()
    pendientes = list(paginar(repo.pedir, "panel_revisiones", "vacante_id", {
        "estado": "eq.pendiente", "select": "vacante_id,motivo,pista,ubicacion,perfiles,creada_en,"
                                            "catalogo_vacantes(id,datos,description_full,status,reason)"}, 100))
    historial = list(paginar(repo.pedir, "panel_revisiones", "vacante_id", {
        "creada_en": "gte." + desde, "select": "vacante_id,estado,motivo,creada_en"}, 1000))
    decididas = []
    for f in paginar(repo.pedir, "panel_revisiones", "vacante_id", {
            "estado": "in.(confirmada,descartada)",
            "select": "vacante_id,estado,motivo,pista,ubicacion,perfiles,"
                      "catalogo_vacantes(titulo:datos->>titulo,modalidad:datos->>modalidad)"}, 1000):
        d = _decision(f)
        if d:
            cat = f.get("catalogo_vacantes") or {}
            decididas.append(dict(f, _decision=d, _titulo=cat.get("titulo") or "", _modalidad=cat.get("modalidad") or ""))
    return {"fecha": fecha, "cfg": cfg, "operativos": operativos, "recibidas": recibidas, "pendientes": pendientes,
            "historial": historial, "decididas": decididas}

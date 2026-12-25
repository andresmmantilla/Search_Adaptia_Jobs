"""Cobertura por persona y «Qué hacer» (contrato v44, P-19.2, P-19.4).
Sale de servicio.py (P-21.35), que lo reexporta."""
from collections import Counter
from datetime import date

from buscador import paises, registro, tiempos
from buscador.normalizar import titulo_base
from panel.afinidad import AVISO_BAJO, MINIMO_POR_PERFIL, MOTIVO_OTRO_PAIS, evaluar, tope_del_dia, umbrales_aviso
from panel.modelos import Perfil
from panel.repositorio import hoy
from panel.terminos import grado, sugerir
from panel.vista_previa import SUGERENCIAS, _del_cargo


# ── Contrato v44: «Qué hacer» por persona, con cifras ──────────────────────────────────────────────────────────────
def _ampliaciones_del_cargo(cargo, raw, base):
    """Contrato v44: por cargo (una vez, no por persona), las listas de nombres que se podrían añadir y las vacantes que
    sumarían: los nombres en español sugeridos y el oficio general. Solo sugerencias."""
    # P-21.41 (R10): también cuenta lo que ya está en «cercanos» o en «excluidos»; antes se proponía otra vez.
    propios = {titulo_base(x) for x in [cargo.nombre, *raw["terminos_exactos"], *raw["terminos_similares"],
                                        *(raw.get("terminos_cercanos") or []), *(raw.get("terminos_excluidos") or [])]}
    sug = sugerir(cargo.nombre, consultar_esco=False, definicion=raw)  # v50: sin los nombres que ya usa solos
    salida = []
    for clave, accion, terminos in (("nombres_es", "Añadir al cargo estos nombres en español", sug.get("terminos_es") or []),
                                     ("oficio_base", "Aceptar también el oficio general", sug.get("terminos_base") or [])):
        extra = [x for x in terminos if titulo_base(x) not in propios]
        if extra:
            ampliado = dict(raw, terminos_similares=[*raw["terminos_similares"], *extra])
            salida.append((clave, accion, extra, _del_cargo(base, ampliado)))
    return salida


def _con_presencial(p):
    """El mismo perfil aceptando también híbrido y presencial donde vive (su primera fila), o None si ya los acepta."""
    filas = p.filas
    if not filas or {"hibrido", "presencial"} & set(filas[0].modalidades):
        return None
    datos = p.model_dump(mode="json")
    primera = filas[0].model_dump(mode="json")
    datos["ubicaciones"] = [dict(primera, modalidades=sorted(set(primera["modalidades"]) | {"hibrido", "presencial"})),
                            *[f.model_dump(mode="json") for f in filas[1:]]]
    try:
        return Perfil.model_validate(datos), primera
    except ValueError:
        return None


def que_hacer(p, ampliaciones, del_cargo, compatibles, ya, fecha, nombres_pais, recibidas_dias):
    """Contrato v44: para una persona bajo su meta, cuántas vacantes más del catálogo le servirían con cada ajuste. Solo
    los que suman algo; nada se aplica solo. `compatibles`: ids que ya le sirven (calculados en `cobertura`);
    `recibidas_dias`: lo que recibió en cada uno de sus últimos días medidos."""
    def nuevas(vacantes, perfil):
        return sum(1 for v in vacantes if v["id"] not in ya and v["id"] not in compatibles
                   and evaluar(v, perfil, fecha)["compatible"])

    salida = []
    for clave, accion, extra, vacantes in ampliaciones:
        mas = nuevas(vacantes, p)
        if mas:
            salida.append({"clave": clave, "accion": accion, "mas": mas,
                           "detalle": ", ".join(extra[:4]) + ("…" if len(extra) > 4 else "")})
    ampliado = _con_presencial(p)
    if ampliado:
        perfil, primera = ampliado
        mas = nuevas(del_cargo, perfil)
        lugar = ", ".join(primera.get("ciudades") or []) or ", ".join(
            nombres_pais.get(x, x) for x in primera.get("paises") or [p.vive_en])
        if mas:
            salida.append({"clave": "modalidad", "accion": f"Aceptar híbrido o presencial en {lugar}",
                           "detalle": "Hoy solo acepta remoto donde vive.", "mas": mas})
    salida.sort(key=lambda x: -x["mas"])
    # Meta realista: con lo que de verdad recibió en sus últimos días (al menos 3 medidos), nunca por debajo de 5.
    meta = int(p.meta_diaria or 0)
    if len(recibidas_dias) >= 3 and meta > MINIMO_POR_PERFIL:
        promedio = sum(recibidas_dias) / len(recibidas_dias)
        sugerida = max(MINIMO_POR_PERFIL, int(promedio + 0.5))
        if sugerida < meta and max(recibidas_dias) < meta:
            salida.append({"clave": "meta", "accion": f"Bajar su meta diaria de {meta} a {sugerida}", "mas": 0,
                           "detalle": f"En sus últimos {len(recibidas_dias)} días recibió en promedio {promedio:.1f} "
                                      "y ninguno llegó a la meta."})
    return salida


# ── P-19.2: «Para que le lleguen más» (proponer ampliar el cargo con el mapa) ───────────────────────────────────────
DIAS_AMPLIAR = 7          # se miran sus últimos 7 días medidos…
DIAS_BAJO_PARA_AMPLIAR = 3  # …y se propone con 3 o más bajo su meta
MAX_AMPLIAR = 8           # como mucho 8 términos por persona


def _titulos_ampliar(vacantes):
    """P-19.2: (vacante, título base, título base en singular) de las que pueden sumar (con título y sin enlace
    rechazado). No depende del cargo: se prepara una vez por llamada a `cobertura`."""
    from panel.terminos import _base, _singular
    return [(v, _base(v["titulo"]), _singular(_base(v["titulo"]))) for v in vacantes
            if v.get("titulo") and v.get("_verificacion") != "rechazada"]


def _candidatos_ampliar(raw, titulos, del_cargo):
    """P-19.2: por cargo (una vez), cada término del mapa que aún no tiene (`terminos.propuestas_del_mapa`) con las
    vacantes que le sumaría: las que reconoce el cargo con ese término añadido (misma regla `grado` de la selección;
    con «cercanos» solo las de grado cercano) y que hoy no reconoce. `titulos` sale de `_titulos_ampliar`. Solo se
    miran las que traen el término en el título (tal cual o en singular): la similitud textual de `grado` (90 de 100)
    no se busca aquí, así que la cifra puede quedar algo corta, nunca inflada. No evalúa a nadie todavía."""
    from panel.terminos import _base, _singular, propuestas_del_mapa
    actuales = {v["id"] for v in del_cargo}
    resto = [t for t in titulos if t[0]["id"] not in actuales]
    salida = []
    for termino, campo, origen in propuestas_del_mapa(raw):
        canon = _base(termino)
        canon_s = _singular(canon)
        posibles = [v for v, b, s in resto if canon in b or canon_s in s]
        if not posibles:
            continue
        ampliado = dict(raw, **{campo: [*(raw.get(campo) or []), termino]})
        cercano = campo == "terminos_cercanos"
        suma = [v for v in posibles if (grado(v["titulo"], ampliado, cercanos=True)[0] == "cercano" if cercano
                                        else grado(v["titulo"], ampliado)[0] in ("exacto", "similar"))]
        if suma:
            salida.append({"termino": termino, "campo": campo, "origen": origen, "vacantes": suma})
    return salida


DIAS_TECHO = 7  # P-19.4: el techo del mercado es la media de las publicadas en los últimos 7 días


def _publicada_reciente(v, fecha):
    """P-19.4: la vacante se publicó en los últimos `DIAS_TECHO` días (misma fecha que usa `evaluar`; sin fecha
    confirmada no cuenta)."""
    if v.get("fecha_estimada"):
        return False
    try:
        dia = date.fromisoformat((tiempos.instante(v.get("publicada_en")) or v.get("fecha_publicacion") or "")[:10])
        return 0 <= (date.fromisoformat(fecha) - dia).days < DIAS_TECHO
    except (ValueError, TypeError):
        return False


def techo_mercado(p, del_cargo, fecha, meta):
    """P-19.4: el techo del mercado de la persona: cuántas vacantes NUEVAS al día (media de 7 días) de su cargo pasan su
    lugar e idioma (`evaluar`, la misma regla de la selección), sin contar enlaces rechazados. Cuenta lo publicado en
    la bodega en esos 7 días (activo y ya entregado), sin importar si ya la recibió: es lo que el mercado da, no lo
    que falta entregar."""
    n = sum(1 for v in del_cargo if v.get("_verificacion") != "rechazada" and _publicada_reciente(v, fecha)
            and evaluar(v, p, fecha)["compatible"])
    return {"por_dia": round(n / DIAS_TECHO, 1), "dias": DIAS_TECHO, "meta": meta}


def debe_ampliar(codigo, recibidas_dias, objetivo):
    """P-19.2: se propone ampliar el cargo solo si la causa es del mercado (pocas vacantes nuevas en las fuentes o
    ninguna de su cargo: `causa_codigo` de `cobertura`) y la persona estuvo bajo su meta en 3 o más de sus últimos 7
    días medidos (`recibidas_dias`, del más reciente al más antiguo)."""
    if codigo not in (CAUSA_POCAS_EN_FUENTES, CAUSA_SIN_VACANTES_CARGO):
        return False
    return sum(1 for n in recibidas_dias[:DIAS_AMPLIAR] if n < objetivo) >= DIAS_BAJO_PARA_AMPLIAR


def ampliar_perfil(p, candidatos, ya, fecha):
    """P-19.2: para una persona, cuántas vacantes más le llegarían con cada término (mismas reglas de lugar, idioma y
    fecha que la selección, `evaluar`): `total` en la bodega que nunca recibió y `por_dia`, las que le sirven
    publicadas en la ventana del sistema repartidas en sus días. Ordenado por ganancia, como mucho 8, nada con 0."""
    from panel.afinidad import ANTIGUEDAD_SISTEMA
    salida = []
    for c in candidatos:
        sirven = [v for v in c["vacantes"] if evaluar(v, p, fecha)["compatible"]]
        total = sum(1 for v in sirven if v["id"] not in ya)
        if total:
            salida.append({"termino": c["termino"], "campo": c["campo"], "origen": c["origen"], "total": total,
                           "por_dia": round(len(sirven) / max(1, ANTIGUEDAD_SISTEMA), 1),
                           # P-19.4: cuánto sumaría al techo (nuevas al día, media de 7 días).
                           "nuevas_dia": round(sum(1 for v in sirven if _publicada_reciente(v, fecha)) / DIAS_TECHO, 1)})
    salida.sort(key=lambda x: (-x["total"], -x["por_dia"], x["termino"].lower()))
    return salida[:MAX_AMPLIAR]


# ── Contrato v37: cobertura por persona ──────────────────────────────────────────────────────────────────────────────
DIAS_COBERTURA = 14
DIAS_PARA_MEDIR = 3  # con menos búsquedas medidas, «aún sin datos»
# «Le llega bien» (Oscar, 1 dic): la marca verde del panel para los perfiles sanos.
DIAS_LLEGA_BIEN = 7       # se miran sus últimos 7 días con búsqueda…
ACIERTOS_LLEGA_BIEN = 6   # …y llegó a su meta en 6 o más (hoy incluido: si hoy va bajo, manda «bajo su meta»)


def le_llega_bien(recibidas_dias, objetivo):
    """«Le llega bien»: en sus últimos `DIAS_LLEGA_BIEN` días con búsqueda (`recibidas_dias`, del más reciente al más
    antiguo) llegó a su meta del día (`objetivo`) en `ACIERTOS_LLEGA_BIEN` o más, con al menos `DIAS_PARA_MEDIR` días
    medidos. Si en el día más reciente no llegó, no: ese día el panel lo marca «bajo su meta» (hoy manda)."""
    dias = list(recibidas_dias)[:DIAS_LLEGA_BIEN]
    if not objetivo or len(dias) < DIAS_PARA_MEDIR or dias[0] < objetivo:
        return False
    return sum(1 for n in dias if n >= objetivo) >= ACIERTOS_LLEGA_BIEN


def llega_bien_por_perfil(repo, fecha):
    """{perfil_id: bool} de «Le llega bien» para cada perfil activo de la versión en uso, con el mismo historial que
    `cobertura` (sus búsquedas de los últimos `DIAS_COBERTURA` días en que estaba activo) pero sin leer el catálogo:
    lo usa el Resumen del panel (`servicio.resumen_clientes`)."""
    from panel.ejecutor import validar_version
    version = repo.operativa(fecha)
    if not version:
        return {}
    cfg = validar_version(version)
    ejecuciones = [e for e in repo.historial_ejecuciones(DIAS_COBERTURA) or []
                   if str(e.get("fecha", "")) <= fecha][:DIAS_COBERTURA]
    conteo = repo.asignaciones_por_perfil([str(e["id"]) for e in ejecuciones])
    configs = repo.versiones([e["revision"] for e in ejecuciones if e.get("revision") is not None])
    presentes = {r: {str(p["id"]) for p in (c or {}).get("perfiles", []) if p.get("activo", True)}
                 for r, c in configs.items()}
    cargos = {c.id for c in cfg.cargos if c.activo}
    clientes = {c.id for c in cfg.clientes if c.activo}
    salida = {}
    for p in cfg.perfiles:
        if not p.activo or p.cargo_id not in cargos or p.cliente_id not in clientes:
            continue
        pid = str(p.id)
        dias = [conteo.get((str(e["id"]), pid), 0) for e in ejecuciones
                if pid in presentes.get(e.get("revision"), set())]
        objetivo = tope_del_dia(p.meta_diaria)
        # Como en `cobertura`: «hoy» es la última búsqueda, aunque el perfil no estuviera en ella (entonces, no).
        hoy_n = conteo.get((str(ejecuciones[0]["id"]), pid), 0) if ejecuciones else 0
        salida[pid] = hoy_n >= objetivo and le_llega_bien(dias, objetivo)
    return salida

# 8.1b: código estable de la causa de `cobertura()` (la lógica decide con él; el texto es solo para el operador y puede
# cambiar). Vacío cuando no hay causa (llegó al mínimo).
CAUSA_SIN_VACANTES_CARGO = "sin_vacantes_cargo"    # el cargo no tiene vacantes en nada de lo buscado
CAUSA_LISTAS_SIN_RECIBIR = "listas_sin_recibir"    # hay vacantes listas que aún no recibió
CAUSA_AJUSTE_PERFIL = "ajuste_perfil"              # las del cargo no le sirven por un rasgo de su perfil
CAUSA_OTRO_PAIS = "otro_pais"                      # las del cargo no le sirven por «oficina en otro país»
CAUSA_POR_COMPROBAR = "por_comprobar"              # le servirían, pero falta comprobar el enlace
CAUSA_POCAS_EN_FUENTES = "pocas_en_fuentes"        # pocas vacantes nuevas en las fuentes revisadas


def fuentes_de_persona(codigos, idiomas=("es",)):
    """8.1c: las fuentes que buscan para los países de la persona (los mismos que mira «Cobertura limitada»), sin
    repetir. Nombra también las fuentes nuevas que no son de un país: Jobgether (descubre el original, P-21.9) y Gupy y
    HiringRoom, que van dentro de «Portales de empresas» (P-21.18). Jobgether solo busca palabras en español
    (`datos/config.yaml`): se nombra a quien acepta avisos en español. Las locales (Trabajando, Tecoloco, ZonaJobs…) ya
    salen de `fuentes_en` en sus países."""
    from panel.ejecutor import fuentes_en
    salida = []
    for nombre in (f for c in codigos for f in fuentes_en(c)):
        nombre = "Portales de empresas (también Gupy y HiringRoom)" if nombre == "Portales de empresas" else nombre
        if nombre not in salida:
            salida.append(nombre)
    return salida  # P-24.2: Jobgether está apagado (jobgether_fichas: 0); ya no se nombra


def cobertura(repo, fecha=None):
    """Por cada perfil activo: si hoy llegó al umbral de aviso (`AVISO_BAJO`, `cobertura.aviso_bajo` = 10, la meta;
    P-11.3; P-11.3b: su meta si es menor y min(meta, 5) para la Comunidad, `umbral_aviso`, en `umbral` de cada fila), cuántos de
    sus últimos días lo
    logró (con su denominador), cuántas
    vacantes tiene listas para mañana (comprobadas y que nunca recibió) y cuántas esperan comprobación, por qué le
    faltan y totales por cargo, país e idioma. Solo cuenta lo medido: nunca reparte el inventario en días."""
    from panel.ejecutor import validar_version
    fecha = fecha or hoy()
    version = repo.operativa(fecha)
    if not version:
        return {"fecha": fecha, "perfiles": [], "grupos": {}, "alertas": [], "sin_configuracion": True}
    cfg = validar_version(version)
    ejecuciones = [e for e in repo.ejecuciones() or [] if str(e.get("fecha", "")) <= fecha][:DIAS_COBERTURA]
    conteo = repo.asignaciones_por_perfil([str(e["id"]) for e in ejecuciones])
    busquedas_ultima = ((ejecuciones[0].get("resumen") or {}).get("busquedas_por_perfil") or {}) if ejecuciones else {}
    configs = repo.versiones([e["revision"] for e in ejecuciones if e.get("revision") is not None])
    presentes = {r: {str(p["id"]) for p in (c or {}).get("perfiles", []) if p.get("activo", True)}
                 for r, c in configs.items()}
    catalogo = repo.catalogo_vigente()
    todas = list(catalogo["vacantes"]) + list(catalogo.get("entregadas_vacantes") or [])
    clientes = {c.id: c for c in cfg.clientes if c.activo}
    perfiles = [(c, p) for c in cfg.cargos if c.activo for p in cfg.perfiles_activos(str(c.id))
                if p.cliente_id in clientes]
    recibidas = repo.recibidas([str(p.id) for _, p in perfiles]) if perfiles else {}
    nombres = {x["codigo"]: x["nombre"] for x in paises.mundo()["lista"]}
    ampliaciones = {}  # por cargo: se calculan una vez
    umbrales = umbrales_aviso(cfg)
    candidatos_ampliar, titulos_ampliar = {}, None  # P-19.2: por cargo, y los títulos una sola vez
    filas = []
    for cargo, p in perfiles:
        pid = str(p.id)
        dias = [e for e in ejecuciones if pid in presentes.get(e.get("revision"), set())]
        umbral = umbrales[p.id]  # P-11.3b: min(meta, aviso_bajo); la Comunidad, min(meta, 5) (opción A, 29 nov)
        con_minimo = sum(1 for e in dias if conteo.get((str(e["id"]), pid), 0) >= umbral)
        hoy_n = conteo.get((str(ejecuciones[0]["id"]), pid), 0) if ejecuciones else 0
        raw = cargo.model_dump(mode="json")
        if not raw["terminos_exactos"]:
            raw["terminos_exactos"] = sugerir(cargo.nombre, consultar_esco=False)["terminos_exactos"]
        base = {"actualizado": catalogo["actualizado"] + "#todas", "vacantes": todas}
        del_cargo = _del_cargo(base, raw) + _del_cargo(base, raw, cercanas=True)
        ya = recibidas.get(pid, set())
        listas = pendientes = 0
        motivos = Counter()
        compatibles = set()
        for v in del_cargo:
            if v["id"] in ya:
                continue
            r = evaluar(v, p, fecha)
            if not r["compatible"]:
                if len(r["motivos"]) == 1:
                    motivos[r["motivos"][0]] += 1
                continue
            compatibles.add(v["id"])
            if v.get("_verificacion") == "verificada":
                listas += 1
            else:
                pendientes += 1
        if hoy_n >= umbral:
            estado = "cubierto"
        elif len(dias) < DIAS_PARA_MEDIR:
            estado = "sin_datos"
        else:
            estado = "pendiente"
        causa = codigo = ""
        from panel.ejecutor import fuentes_locales, lugares_perfil, paises_de_lugares
        # 8.1b: «Cobertura limitada» con la misma definición de fuente local que la tabla de huecos (Indeed cuenta).
        sus_paises = paises_de_lugares(lugares_perfil(p)) or [p.vive_en]
        pocas_fuentes = not any(fuentes_locales(c) for c in sus_paises)
        if estado != "cubierto" and hoy_n < umbral:
            if not del_cargo:
                codigo = CAUSA_SIN_VACANTES_CARGO
                causa = "Aún no hay vacantes de este cargo en lo buscado: la próxima búsqueda lo incluye."
            elif listas:
                codigo = CAUSA_LISTAS_SIN_RECIBIR
                causa = (f"Hay {listas} {'lista' if listas == 1 else 'listas'} que aún no recibió: la próxima búsqueda "
                         "completa su mínimo con ellas.")
            elif listas + pendientes == 0 and motivos:
                m, n = motivos.most_common(1)[0]
                codigo = CAUSA_OTRO_PAIS if m == MOTIVO_OTRO_PAIS else CAUSA_AJUSTE_PERFIL
                causa = f"{n} vacantes del cargo no le sirven por «{m}»" + (
                    f": {SUGERENCIAS[m].lower()} daría más." if m in SUGERENCIAS else ".")
            elif pendientes:
                codigo = CAUSA_POR_COMPROBAR
                causa = f"{pendientes} le servirían pero aún no tienen el enlace comprobado; se comprueban en la próxima búsqueda."
            else:
                codigo = CAUSA_POCAS_EN_FUENTES
                causa = "Pocas vacantes nuevas en las fuentes revisadas para su ubicación e idioma."
            if pocas_fuentes and not listas:
                # 8.1c: la frase nombra las fuentes de los mismos países que mira «Cobertura limitada», no solo donde vive.
                causa += (f" Cobertura limitada en sus países: se busca con {', '.join(fuentes_de_persona(sus_paises, p.idiomas))}; "
                          "recibe sobre todo remotas abiertas a su país. Tiene el doble de turnos en la búsqueda.")
        seguidos = 0
        for e in dias:
            if conteo.get((str(e["id"]), pid), 0) >= umbral:
                break
            seguidos += 1
        # Contrato v44: qué hacer, con cifras, para quien no llega a su meta.
        ajustes = []
        objetivo = tope_del_dia(p.meta_diaria)  # P-21.37: su meta del día, también si es menor que 5
        recibidas_dias = [conteo.get((str(e["id"]), pid), 0) for e in dias]
        if hoy_n < objetivo:
            if cargo.id not in ampliaciones:
                ampliaciones[cargo.id] = _ampliaciones_del_cargo(cargo, raw, base)
            ajustes = que_hacer(p, ampliaciones[cargo.id], del_cargo, compatibles, ya, fecha, nombres, recibidas_dias)
        # P-19.2: «Para que le lleguen más»: términos del mapa que el operador puede añadir al cargo (nunca solos).
        ampliar, techo = [], None
        if estado == "pendiente" and debe_ampliar(codigo, recibidas_dias, objetivo):
            try:
                techo = techo_mercado(p, _del_cargo(base, raw), fecha, objetivo)  # sin cercanas: solo lo que da hoy el perfil
                if titulos_ampliar is None:
                    titulos_ampliar = _titulos_ampliar(todas)
                if cargo.id not in candidatos_ampliar:
                    candidatos_ampliar[cargo.id] = []  # si falla, no se reintenta (ni se avisa) por cada persona
                    candidatos_ampliar[cargo.id] = _candidatos_ampliar(raw, titulos_ampliar, del_cargo)
                ampliar = ampliar_perfil(p, candidatos_ampliar[cargo.id], ya, fecha)
            except Exception as e:  # noqa: BLE001 - una propuesta que falla no tumba la cobertura
                registro.aviso("servicio:ampliar-cargo", e)
        filas.append({"perfil_id": pid, "cliente_id": str(p.cliente_id), "cliente": clientes[p.cliente_id].nombre,
                      "que_hacer": ajustes, "ampliar": ampliar, "techo": techo, "cargo_id": str(cargo.id),
                      "cargo": cargo.nombre, "vive_en": p.vive_en, "idiomas": list(p.idiomas), "estado": estado,
                      "hoy": hoy_n, "dias_con_minimo": con_minimo, "dias_medidos": len(dias),
                      "dias_seguidos_bajo": seguidos if len(dias) >= DIAS_PARA_MEDIR else 0,
                      "listas": listas, "por_comprobar": pendientes, "causa": causa, "causa_codigo": codigo,
                      # Contrato v40: páginas buscadas para esta persona en la última búsqueda, por fuente.
                      "busquedas_hoy": busquedas_ultima.get(pid, {}), "pocas_fuentes": pocas_fuentes,
                      "umbral": umbral,  # P-11.3b: su umbral de aviso (lo usan la tabla de huecos y el panel)
                      # «Le llega bien» (Oscar, 1 dic): 6 o más de sus últimos 7 días en su meta; hoy bajo, no.
                      "le_llega_bien": hoy_n >= objetivo and le_llega_bien(recibidas_dias, objetivo)})
    orden = {"pendiente": 0, "sin_datos": 1, "cubierto": 2}
    filas.sort(key=lambda f: (orden[f["estado"]], f["hoy"], f["cliente"]))

    def agrupar(clave):
        grupos = {}
        for f in filas:
            for k in (f[clave] if isinstance(f[clave], list) else [f[clave]]):
                g = grupos.setdefault(k, {"perfiles": 0, "dias_con_minimo": 0, "dias_medidos": 0})
                g["perfiles"] += 1
                g["dias_con_minimo"] += f["dias_con_minimo"]
                g["dias_medidos"] += f["dias_medidos"]
        return grupos
    # (Las metas nunca pasan el cupo diario: el panel no deja programarlo.)
    alertas = []
    largos = [f for f in filas if f["dias_seguidos_bajo"] >= 3]
    if largos:
        alertas.append(f"{len(largos)} {'persona lleva' if len(largos) == 1 else 'personas llevan'} 3 o más días "
                       f"seguidos sin llegar a su umbral (ver «hoy / umbral»): revisa su cargo y su "
                       "ubicación.")
    return {"fecha": fecha, "minimo": AVISO_BAJO, "dias_ventana": DIAS_COBERTURA, "perfiles": filas,
            "grupos": {"cargo": agrupar("cargo"), "pais": agrupar("vive_en"), "idioma": agrupar("idiomas")},
            "alertas": alertas,
            "nota": "Cuenta solo lo medido en las búsquedas de cada día. «Listas» son vacantes guardadas, con enlace "
                    "comprobado, que esa persona nunca recibió; no es una promesa para los próximos días."}

"""Qué hará «Buscar ahora» (contrato v45, v49 y P-21.11): el plan del día, de un cliente o de un perfil.
Sale de servicio.py (P-21.35), que lo reexporta."""
from buscador import normalizar, registro
from panel.repositorio import ErrorRepositorio, hoy


# ── Contrato v45: qué hará «Buscar ahora» ────────────────────────────────────────────────────────────────────────
PLAN_COMPLETO = {"tipo": "completa", "faltan": [],
                 "motivo": "Hoy todavía no hay una búsqueda terminada: se hará la búsqueda completa del día.",
                 "detalle": "Empieza en unos minutos y tarda alrededor de una hora y media. Puedes cerrar el panel: "
                            "sigue sola."}


def plan_busqueda(repo, fecha=None, ejecuciones=None, cliente_id=None):
    """Un solo botón, tres casos: hoy no hay búsqueda que haya armado su lote (o falló) → la completa del día; ya corrió
    y hay perfiles que no llegan a su meta y pueden recibir más → solo para ellos, corta y sin repetir («faltantes», v47); si no →
    nada. Solo nombres de clientes del panel privado. Nunca falla: sin datos, la completa.
    Con `cliente_id` (contrato v49), el plan de ese cliente: ver `plan_cliente`."""
    from panel.ejecutor import faltan_hoy, validar_version
    fecha = fecha or hoy()
    if cliente_id:
        return plan_cliente(repo, str(cliente_id), fecha, ejecuciones)
    try:
        version = repo.operativa(fecha)
        if not version:
            return {**PLAN_COMPLETO, "motivo": "Aún no hay configuración confirmada: se hará la búsqueda de siempre."}
        avance = faltan_hoy(repo, version, fecha, ejecuciones)
        if avance is None:
            return dict(PLAN_COMPLETO)
        cfg = validar_version(version)
    except Exception as e:  # noqa: BLE001 — sin el dato, el botón hace la búsqueda completa de siempre
        registro.aviso("servicio:plan_busqueda", e)
        return dict(PLAN_COMPLETO)
    clientes = {str(c.id): c.nombre for c in cfg.clientes}
    cargos = {str(c.id): c.nombre for c in cfg.cargos}
    faltan = sorted(({"perfil_id": str(p.id), "cliente": clientes.get(str(p.cliente_id), ""),
                      "cargo": cargos.get(str(p.cargo_id), ""), "hoy": n, "meta": meta} for p, n, meta in avance),
                    key=lambda f: (f["hoy"] / max(1, f["meta"]), f["cliente"]))
    if not faltan:
        return {"tipo": "nada", "faltan": [],
                "motivo": "Hoy todos llegaron a su meta o ya recibieron todo lo que cabe en el día: no hace falta "
                          "buscar más."}
    return {"tipo": "faltantes", "faltan": faltan,
            "motivo": f"La búsqueda de hoy ya corrió y {len(faltan)} "
                      f"{'perfil no llega' if len(faltan) == 1 else 'perfiles no llegan'} a su meta: se buscará solo "
                      "para ellos, en sus cargos y lugares, sin repetir lo que ya se buscó hoy.",
            "detalle": "Primero les reparte lo que ya hay guardado y luego busca nombres y páginas nuevas. Tarda unos 30 "
                       "minutos; puedes cerrar el panel."}


def plan_cliente(repo, cliente_id, fecha=None, ejecuciones=None):
    """Contrato v49: «Buscar ahora» desde el detalle de un cliente. Lee la configuración EN USO (la aplicada), no la que
    se está editando. Tres casos: hoy aún no hay lote → la completa del día, con los perfiles del cliente primero; ya hay
    lote → `pedido`: solo los perfiles activos del cliente que no llegan a su meta (uno nuevo cuenta 0); todos en su
    meta → nada. `perfiles` son los ids que el servidor guarda para la búsqueda (nunca van al flujo de GitHub).
    Un cliente que no está activo en la configuración en uso es un error 409 que dice qué hacer."""
    from panel.ejecutor import LOTE_ARMADO, validar_version
    fecha = fecha or hoy()
    version = repo.operativa(fecha)
    cfg = validar_version(version) if version else None
    cliente = next((c for c in cfg.clientes if str(c.id) == cliente_id), None) if cfg else None
    if not cliente or not cliente.activo:
        raise ErrorRepositorio("Este cliente todavía no está en la configuración en uso. Pulsa «Aplicar cambios» y "
                               "vuelve a intentarlo.", 409)
    perfiles = [p for p in cfg.perfiles_activos() if str(p.cliente_id) == cliente_id]
    if not perfiles:
        raise ErrorRepositorio(f"{cliente.nombre} no tiene perfiles activos con meta en la configuración en uso: "
                               "activa o añade un perfil y pulsa «Aplicar cambios».", 409)
    filas = ejecuciones if ejecuciones is not None else (repo.ejecuciones() or [])
    de_hoy = [e for e in filas if str(e.get("fecha", "")) == fecha]
    if (not de_hoy or de_hoy[0].get("estado") not in LOTE_ARMADO
            or (de_hoy[0].get("resumen") or {}).get("revision_del_lote") is None):
        return {**PLAN_COMPLETO, "cliente": cliente.nombre, "perfiles": [str(p.id) for p in perfiles],
                "motivo": "Hoy todavía no hay una búsqueda terminada: se hará la búsqueda completa del día, con los "
                          f"perfiles de {cliente.nombre} primero."}
    eid = str(de_hoy[0]["id"])
    conteo = repo.asignaciones_por_perfil([eid])
    cargos = {str(c.id): c.nombre for c in cfg.cargos}
    faltan = [{"perfil_id": str(p.id), "cliente": cliente.nombre, "cargo": cargos.get(str(p.cargo_id), ""),
               "hoy": conteo.get((eid, str(p.id)), 0), "meta": int(p.meta_diaria or 0)} for p in perfiles]
    faltan = sorted((f for f in faltan if f["hoy"] < f["meta"]), key=lambda f: (f["hoy"] / max(1, f["meta"]), f["cargo"]))
    if not faltan:
        return {"tipo": "nada", "faltan": [], "cliente": cliente.nombre, "perfiles": [],
                "motivo": f"Hoy {cliente.nombre} ya llegó a su meta en todos sus perfiles: no hace falta buscar más."}
    uno = len(faltan) == 1
    return {"tipo": "pedido", "faltan": faltan, "cliente": cliente.nombre, "perfiles": [f["perfil_id"] for f in faltan],
            "motivo": f"La búsqueda de hoy ya corrió y {len(faltan)} {'perfil' if uno else 'perfiles'} de "
                      f"{cliente.nombre} no {'llega' if uno else 'llegan'} a su meta: se buscará solo para "
                      f"{'ese perfil' if uno else 'esos perfiles'}, en sus cargos y lugares, sin repetir lo que ya se "
                      "buscó hoy.",
            "detalle": "Primero le reparte lo que ya hay guardado y luego busca nombres y páginas nuevas. Tarda unos 30 "
                       "minutos; puedes cerrar el panel."}


# ── P-21.11 (decisión de Oscar, 30 nov): «Buscar ahora» con tres opciones explícitas ────────────────────────────────
MAX_SUGERIDOS = 8  # el autocompletar nunca muestra una lista larga (debe servir con 60+ perfiles)


def _lote_de_hoy(filas, fecha):
    """La ejecución de hoy si ya armó su lote, o None (mismo criterio que `faltan_hoy`)."""
    from panel.ejecutor import LOTE_ARMADO
    de_hoy = [e for e in filas or [] if str(e.get("fecha", "")) == fecha]
    if (not de_hoy or de_hoy[0].get("estado") not in LOTE_ARMADO
            or (de_hoy[0].get("resumen") or {}).get("revision_del_lote") is None):
        return None
    return de_hoy[0]


def plan_todos(repo, fecha=None, ejecuciones=None):
    """P-21.11, «Para todos». Hoy sin lote → la completa del día (≈1 h 30). Si la búsqueda de hoy ya corrió, NO se
    repite la completa: se repasan los cargos de todos los perfiles activos como en «Buscar ahora» enfocado (sin
    repetir lo ya buscado hoy ni lo ya entregado) y nadie pasa de su meta. Los perfiles los guarda el servidor
    (`perfiles`, CLAVE_PEDIDA); nunca van en las entradas del flujo."""
    from panel.ejecutor import validar_version
    fecha = fecha or hoy()
    version = repo.operativa(fecha)
    if not version:
        return {**PLAN_COMPLETO, "motivo": "Aún no hay configuración confirmada: se hará la búsqueda de siempre."}
    filas = ejecuciones if ejecuciones is not None else (repo.ejecuciones() or [])
    if _lote_de_hoy(filas, fecha) is None:
        return dict(PLAN_COMPLETO)
    perfiles = [str(p.id) for p in validar_version(version).perfiles_activos()]
    if not perfiles:
        return {"tipo": "nada", "faltan": [], "perfiles": [],
                "motivo": "No hay perfiles activos con meta en la configuración en uso."}
    return {"tipo": "todos", "faltan": [], "perfiles": perfiles,
            "motivo": f"La búsqueda de hoy ya corrió: se repasarán los cargos de los {len(perfiles)} perfiles activos "
                      "sin repetir lo que ya se buscó hoy ni lo ya entregado. Solo recibe quien aún no llega a su meta; "
                      "nadie pasa de su meta.",
            "detalle": "No es la búsqueda completa de la mañana: es más corta. Tarda unos 45 minutos; puedes cerrar el "
                       "panel."}


def _perfil_en_uso(repo, perfil_id, fecha):
    """(cfg, perfil, nombre del cliente, nombre del cargo) de la configuración EN USO, o 409 si no está activo ahí."""
    from panel.ejecutor import validar_version
    version = repo.operativa(fecha)
    cfg = validar_version(version) if version else None
    perfil = next((p for p in cfg.perfiles_activos() if str(p.id) == str(perfil_id)), None) if cfg else None
    if not perfil:
        raise ErrorRepositorio("Este perfil todavía no está activo en la configuración en uso (con cliente y cargo "
                               "activos y una meta). Pulsa «Aplicar cambios» y vuelve a intentarlo.", 409)
    cliente = next((c.nombre for c in cfg.clientes if c.id == perfil.cliente_id), "")
    cargo = next((c.nombre for c in cfg.cargos if c.id == perfil.cargo_id), "")
    return cfg, perfil, cliente, cargo


def plan_perfil(repo, perfil_id, fecha=None, ejecuciones=None):
    """P-21.11, «Para un perfil» (y el botón del detalle). Es un pedido explícito: corre aunque el perfil ya cumpla su
    meta, pero en esa pasada no recibe más de su meta (Completar y `registrar`). Hoy sin lote → la completa del día con
    él primero, como el pedido por cliente (v49)."""
    fecha = fecha or hoy()
    _, perfil, cliente, cargo = _perfil_en_uso(repo, perfil_id, fecha)
    pid, meta = str(perfil.id), int(perfil.meta_diaria or 0)
    nombre = f"{cliente} · {cargo}"
    lote = _lote_de_hoy(ejecuciones if ejecuciones is not None else (repo.ejecuciones() or []), fecha)
    if lote is None:
        return {**PLAN_COMPLETO, "perfil": nombre, "perfiles": [pid],
                "motivo": "Hoy todavía no hay una búsqueda terminada: se hará la búsqueda completa del día, con "
                          f"{nombre} primero."}
    eid = str(lote["id"])
    n = repo.asignaciones_por_perfil([eid]).get((eid, pid), 0)
    fila = {"perfil_id": pid, "cliente": cliente, "cargo": cargo, "hoy": n, "meta": meta}
    motivo = (f"Hoy ya recibió {n} de {meta}: se buscará igual porque lo pides, pero hoy no recibirá más de su meta; lo "
              "nuevo queda guardado para los próximos días." if n >= meta else
              f"Hoy lleva {n} de {meta}: se buscará solo para este perfil, en su cargo y sus lugares, sin repetir lo "
              "que ya se buscó hoy.")
    return {"tipo": "perfil", "faltan": [fila], "perfil": nombre, "perfiles": [pid], "motivo": motivo,
            "detalle": "Solo este perfil recibe en esa pasada. Tarda unos 15 a 20 minutos (no es instantáneo); puedes "
                       "cerrar el panel."}


def buscar_perfiles(repo, texto, fecha=None):
    """P-21.11: hasta MAX_SUGERIDOS perfiles activos de la configuración en uso cuyo cliente o cargo contiene `texto`
    (sin tildes ni mayúsculas). Sin texto, ninguno: nunca una lista larga. Primero los que empiezan por el texto."""
    from panel.ejecutor import validar_version
    clave = normalizar.texto(texto)
    if not clave:
        return {"perfiles": [], "total": 0}
    version = repo.operativa(fecha or hoy())
    if not version:
        return {"perfiles": [], "total": 0}
    cfg = validar_version(version)
    clientes = {c.id: c for c in cfg.clientes}
    cargos = {c.id: c.nombre for c in cfg.cargos}
    encontrados = []
    for p in cfg.perfiles_activos():
        cliente, cargo = clientes[p.cliente_id].nombre, cargos.get(p.cargo_id, "")
        a, b = normalizar.texto(cliente), normalizar.texto(cargo)
        if clave in a or clave in b:
            empieza = a.startswith(clave) or b.startswith(clave) or f" {clave}" in f" {a} {b}"
            encontrados.append((not empieza, a, b, {"perfil_id": str(p.id), "cliente": cliente, "cargo": cargo,
                                                    "meta": int(p.meta_diaria or 0)}))
    encontrados.sort(key=lambda x: x[:3])
    return {"perfiles": [x[3] for x in encontrados[:MAX_SUGERIDOS]], "total": len(encontrados)}

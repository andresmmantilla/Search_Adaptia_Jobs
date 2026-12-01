"""Vista previa del borrador: cuántas vacantes ya guardadas cumplirían cada perfil y cargo.
Sale de servicio.py (P-21.35), que lo reexporta."""
from collections import Counter

from panel.afinidad import AMPLIACIONES, MINIMO_POR_PERFIL, MOTIVO_OTRO_PAIS, evaluar, evaluar_ampliada
from panel.repositorio import hoy
from panel.terminos import grado, sugerir

# Qué puede hacer el operador cuando un filtro, por sí solo, deja fuera vacantes. Sin sugerencia si no depende de él.
# Desde v27 solo descartan la ubicación, el idioma y las reglas del sistema: años, inglés y restricciones solo ordenan.
SUGERENCIAS = {
    "publicación fuera del plazo": "Ampliar la antigüedad de publicación",
    MOTIVO_OTRO_PAIS: "Añadir una ubicación donde trabajaría",
    "oficina en otra ciudad": "Añadir la ciudad a sus ubicaciones",
    # Contrato v49 (decisión de Oscar): sin ciudad no llegan presenciales ni híbridas.
    "falta la ciudad en el perfil": "Escribir la ciudad donde trabajaría (sin ciudad no llegan presenciales ni híbridas)",
    "no admite postular desde su país": "Añadir un país donde puede trabajar en remoto",
    "modalidad diferente": "Aceptar otra modalidad",
    "idioma del aviso diferente": "Aceptar avisos en español e inglés",
    "inglés requerido superior al indicado": "Subir el nivel de inglés del perfil",  # contrato v32
}
_POR_CARGO = {}


def _del_cargo(catalogo, cargo, cercanas=False):
    """Vacantes del catálogo que corresponden al cargo (o, con `cercanas`, solo las de sus oficios vecinos). Editar
    filtros de un perfil no cambia este resultado, así que se reutiliza mientras no cambien el catálogo ni los términos."""
    clave = (catalogo["actualizado"], len(catalogo["vacantes"]), cargo["nombre"], tuple(cargo["terminos_exactos"]),
             tuple(cargo["terminos_similares"]), tuple(cargo["terminos_excluidos"]),
             tuple(cargo.get("terminos_cercanos", [])), cercanas)
    if clave not in _POR_CARGO:
        if len(_POR_CARGO) > 200:
            _POR_CARGO.clear()
        if cercanas:
            _POR_CARGO[clave] = [v for v in catalogo["vacantes"]
                                 if grado(v.get("titulo") or "", cargo, cercanos=True)[0] == "cercano"]
        else:
            _POR_CARGO[clave] = [v for v in catalogo["vacantes"] if grado(v.get("titulo") or "", cargo)[0]]
    return _POR_CARGO[clave]


def _ampliables(del_cargo, cercanas, p, fecha, ya):
    """Cuántas más recibiría el perfil por ampliación (contrato v9), sin pasar del mínimo diario."""
    if len(ya) >= MINIMO_POR_PERFIL:
        return 0
    extra = set()
    for nivel in AMPLIACIONES:
        for v in del_cargo + cercanas:
            if v["id"] not in ya and v["id"] not in extra and evaluar_ampliada(v, p, fecha, nivel)["compatible"]:
                extra.add(v["id"])
                if len(ya) + len(extra) >= MINIMO_POR_PERFIL:
                    return len(extra)
    return len(extra)


def _contar(vacantes, p, fecha):
    """(ids compatibles, filtros que por sí solos dejan fuera más vacantes, con su sugerencia)."""
    ids, solo = set(), Counter()
    for v in vacantes:
        r = evaluar(v, p, fecha)
        if r["compatible"]:
            ids.add(v["id"])
        elif len(r["motivos"]) == 1:
            solo[r["motivos"][0]] += 1
    limitantes = [{"motivo": m, "vacantes": n, "sugerencia": SUGERENCIAS[m]} for m, n in solo.items() if m in SUGERENCIAS]
    return ids, sorted(limitantes, key=lambda x: -x["vacantes"])[:3]


def vista_previa(repo, cfg, fecha=None):
    """Cuántas vacantes ya guardadas y aún no entregadas cumplirían hoy cada perfil y cargo del borrador.
    Es una estimación con las mismas reglas de la selección; no busca, no guarda y no devuelve vacantes ni clientes."""
    fecha = fecha or hoy()
    catalogo = repo.catalogo_vigente()
    clientes = {c.id for c in cfg.clientes if c.activo}
    perfiles, cargos, anteriores = {}, {}, []
    for c in cfg.cargos:
        if not c.activo:
            continue
        raw = c.model_dump(mode="json")
        if not raw["terminos_exactos"]:  # igual que la captura dirigida
            raw["terminos_exactos"] = sugerir(c.nombre, consultar_esco=False)["terminos_exactos"]
        # Contrato v27: los cargos cercanos entran directamente, después de exactos y similares.
        del_cargo = _del_cargo(catalogo, raw) + _del_cargo(catalogo, raw, cercanas=True)
        dadas = {"actualizado": catalogo["actualizado"] + "#entregadas",
                 "vacantes": catalogo.get("entregadas_vacantes") or []}
        del_dadas = _del_cargo(dadas, raw) + _del_cargo(dadas, raw, cercanas=True) if dadas["vacantes"] else []
        disponibles = set()
        for p in cfg.perfiles:
            if not p.activo or p.cargo_id != c.id or p.cliente_id not in clientes:
                continue
            ids, limitantes = _contar(del_cargo, p, fecha)
            disponibles |= ids
            # Contrato v35: las que cumplieron el perfil en los últimos 30 días, entregadas o no (evaluar ya exige 30
            # días de publicación), y su promedio diario. Es la cifra que no asusta: un perfil sencillo nunca sale en 0
            # solo porque hoy ya se entregó lo disponible.
            mes = len(ids) + sum(1 for v in del_dadas if evaluar(v, p, fecha)["compatible"])
            perfiles[str(p.id)] = {"compatibles": len(ids), "del_cargo": len(del_cargo), "limitantes": limitantes,
                                   "ampliables": _ampliables(del_cargo, [], p, fecha, ids),
                                   "ultimos_30": mes, "por_dia": round(mes / 30, 1)}
        n = len(disponibles)
        estado = ("sin_cupo" if not c.cupo else "alcanza" if n >= c.cupo else "justo" if n * 2 >= c.cupo
                  else "insuficiente")
        # Cada vacante va a un solo cargo: si coincide igual de bien con uno anterior de la lista, se lo lleva ese.
        propios = {v["id"] for v in del_cargo}
        solapes = [{"cargo": nombre, "vacantes": len(propios & ids)} for nombre, ids in anteriores if propios & ids]
        anteriores.append((c.nombre, propios))
        cargos[str(c.id)] = {"disponibles": n, "del_cargo": len(del_cargo), "cupo": c.cupo, "estado": estado,
                             "solapes": solapes}
    return {"catalogo": {"vacantes": len(catalogo["vacantes"]), "actualizado": catalogo["actualizado"]},
            "perfiles": perfiles, "cargos": cargos,
            "nota": "Estimación con vacantes ya guardadas y aún no entregadas. La búsqueda dirigida de mañana "
                    "puede encontrar otras; un cargo nuevo empieza con pocas porque todavía no se ha buscado."}

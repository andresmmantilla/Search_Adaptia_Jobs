"""Entrega diaria: `por_rol` vacantes nuevas por rol, lo más variadas posible, en el formato del contrato de datos v1.

Corre al final de la bodega. Elige de la bodega las vacantes que nunca se han entregado (trabajo/entregadas.json guarda
su huella y sus enlaces), las reparte por rol (datos/entrega.yaml) y, dentro de cada rol, va tomando la que menos se
parece a las ya elegidas: idioma, nivel, país, modalidad, fuente y empresa. Sube las filas a Supabase (supabase.py).
"""
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import yaml

from buscador import contrato, familias, normalizar, registro, vacante

RAIZ = Path(__file__).resolve().parent.parent
GRADOS = familias.GRADOS            # exacto, similar, cercano
GRADO_CONTRATO = {"exacto": "exact", "similar": "similar", "cercano": "close"}


_config_operativa = None


def config():
    if _config_operativa is not None:
        return _config_operativa
    return yaml.safe_load((RAIZ / "datos" / "entrega.yaml").read_text(encoding="utf-8"))


def _fuente(v):
    """Fuente principal de la vacante: «LinkedIn» si alguna copia vino de LinkedIn público, si no la primera."""
    fuentes = [v.get("fuente") or ""] + list(v.get("fuentes") or [])
    return "LinkedIn" if any(str(f).startswith("LinkedIn") and "Apify" not in str(f) for f in fuentes) else \
        (fuentes[0] or "otra")


def meta_de(rol, cfg):
    return rol.get("cupo", cfg["por_rol"])


def huellas(v):
    """Claves con las que se reconoce una vacante ya entregada: su identidad estable y todos sus enlaces limpios."""
    return [v["id"], *v.get("_ids_fusionados", [])] + [contrato.url_limpia(u) for u in
                        [v.get("enlace"), v.get("enlace_directo"), *v.get("_enlaces", [])] if u]


def rol_de(v, roles):
    """(rol, grado) de la vacante: el rol con la coincidencia más fuerte; si empatan, el primero de la lista."""
    empatados, grado = roles_de(v, roles)
    return (empatados[0], grado) if empatados else (None, None)


def roles_de(v, roles):
    """([roles empatados en la mejor coincidencia, en el orden de la lista], grado)."""
    grados = {f["familia"]: f["coincidencia"] for f in v.get("familias", []) if f["coincidencia"] in GRADOS}
    titulo = normalizar.texto(v.get("titulo", ""))
    mejor = None
    for rol in roles:
        en_rol = [grados[f] for f in rol["familias"] if f in grados]
        if not en_rol:
            continue
        if rol.get("titulo") and not any(normalizar.contiene_frase(titulo, normalizar.texto(p)) for p in rol["titulo"]):
            continue
        if "_perfiles" in rol:
            from panel.afinidad import evaluar
            if not any(evaluar(v, p, rol["_hoy"])["compatible"] for p in rol["_perfiles"]):
                continue
        grado = min(en_rol, key=GRADOS.index)
        if mejor is None or GRADOS.index(grado) < GRADOS.index(mejor[1]):
            mejor = ([rol], grado)
        elif grado == mejor[1]:
            mejor[0].append(rol)
    return mejor if mejor else ([], None)


def _rasgos(v):
    # Calcular diversidad no certifica ni exporta un enlace.
    fila = contrato.filas(v, solo_comprobados=False)[0] if v.get("enlace") or v.get("enlace_directo") else {}
    return {
        "idioma": v.get("idioma", ""),
        "nivel": fila.get("seniority") or "sin nivel",
        "pais": fila.get("office_country") or "|".join(sorted(v.get("paises", []))) or "sin dato",
        "modo": fila.get("work_mode") or "sin dato",
        "fuente": v.get("fuente", ""),
        "empresa": normalizar.empresa(v.get("empresa", "")),
        "con_texto": len(v.get("_descripcion", "")) >= 200,
    }


def prioridad_remota(v):
    if v.get("confianza_pais") == "baja":
        return 3
    if v.get("modalidad") == "remoto":
        return 0 if v.get("confianza_pais") == "alta" and len(v.get("paises", [])) > 1 else 1
    return 2


def variadas(candidatas, cuantas, max_por_empresa, hoy, preferir_remotas=False, iniciales=(), perfiles=(), cargo=None):
    """Toma `cuantas` candidatas [(vacante, grado)] una por una: en cada paso la de menor costo, donde el costo sube con
    lo que ya se repite (idioma, nivel, país, modalidad, fuente), con un grado más débil, sin descripción o más vieja.
    `cargo` (contrato v49, modo panel): el cargo operativo; un título sin respaldo en las funciones pesa como una cosa
    más que no cumple (va después de las que sí lo tienen, nunca se descarta)."""
    elegidas, conteo = list(iniciales), {k: Counter() for k in ("idioma", "nivel", "pais", "modo", "fuente", "empresa")}
    for v, _ in iniciales:
        rasgos = _rasgos(v)
        for k in conteo:
            conteo[k][rasgos[k]] += 1
    from panel.afinidad import MINIMO_POR_PERFIL
    def encaje(v):
        """(perfiles a los que sirve, lo mínimo que incumple para alguno de ellos; contrato v27)."""
        if not perfiles:
            return set(), 0
        from panel.afinidad import evaluar, faltas
        resultados = [(p.get("id") or p["cliente_id"], evaluar(v, p, hoy)) for p in perfiles]
        sirve = [(c, r) for c, r in resultados if r["compatible"]]
        return {c for c, _ in sirve}, min((faltas(r) for _, r in sirve), default=0)
    atendidos = Counter(k for v,_ in iniciales for k in encaje(v)[0])
    # Contrato v22: sectores y palabras preferidas de los perfiles solo ordenan (pesan cuando sobran candidatas).
    terminos = set()
    if perfiles:
        from panel.afinidad import coincidencias_preferidas, preferidos
        terminos = preferidos(perfiles)
    resto = []
    if cargo:
        from panel import contenido
    for v, g in candidatas:
        clientes, incumple = encaje(v)
        if cargo:
            incumple += contenido.penalizacion(contenido.evidencia(v.get("titulo"), v.get("_descripcion"), cargo))
        resto.append((v, g, dict(_rasgos(v), _destinatarios=clientes, _faltas=incumple,
                                 _preferidas=coincidencias_preferidas(v, terminos) if terminos else 0)))
    hoy_d = date.fromisoformat(hoy)
    while resto and len(elegidas) < cuantas:
        def costo(item):
            v, g, r = item
            dias = (hoy_d - date.fromisoformat((v.get("fecha_publicacion") or v.get("visto_primera_vez") or hoy)[:10])).days
            return (3.0 * conteo["idioma"][r["idioma"]] + 2.0 * conteo["nivel"][r["nivel"]] +
                    1.5 * conteo["pais"][r["pais"]] + 1.0 * conteo["modo"][r["modo"]] +
                    1.0 * conteo["fuente"][r["fuente"]] + 4.0 * GRADOS.index(g) +
                    (0 if r["con_texto"] else 4.0) + 0.3 * max(0, dias) - 3.0 * r["_preferidas"])
        resto = [x for x in resto if conteo["empresa"][x[2]["empresa"]] < max_por_empresa]
        if not resto:
            break
        # Contrato v27: primero las que más encajan; cada cosa que no cumple pesa como un grado de coincidencia menos.
        # Contrato v27: antes, cualquier perfil del cargo que aún no llega al mínimo de 5 (así nadie queda en cero
        # mientras otro acumula); después, las que más encajan. P-11.3b: sigue en 5, porque decide QUÉ se elige del cupo
        # del cargo (no solo en qué orden se mira).
        mejor = min(resto, key=lambda item: (
                    0 if any(atendidos[k] < MINIMO_POR_PERFIL for k in item[2]["_destinatarios"]) else 1,
                    GRADOS.index(item[1]) + item[2]["_faltas"],
                    prioridad_remota(item[0]) if preferir_remotas else 0,
                    min((atendidos[k] for k in item[2]["_destinatarios"]),default=0),costo(item)))
        resto.remove(mejor)
        v, g, r = mejor
        elegidas.append((v, g))
        atendidos.update(r["_destinatarios"])
        for k in conteo:
            conteo[k][r[k]] += 1
    return elegidas


def _repartir_por_turnos(compartidas, por_rol, roles, cfg, iniciales):
    """Cargos que aceptan la misma vacante con igual coincidencia (p. ej. «Product Designer» y «Diseñador UX/UI»): en vez
    de llevárselas todas el primero de la lista, cada una va al cargo con mayor fracción de cupo pendiente."""
    orden = {r["id"]: i for i, r in enumerate(roles)}
    meta = {r["id"]: meta_de(r, cfg) for r in roles}
    tienen = {r["id"]: len(por_rol[r["id"]]) + len(iniciales.get(r["id"], [])) for r in roles}
    compartidas.sort(key=lambda x: x[0].get("fecha_publicacion") or "", reverse=True)  # recientes primero
    compartidas.sort(key=lambda x: GRADOS.index(x[1]))  # estable: mejor coincidencia primero
    for v, grado, ids in compartidas:
        def clave(rid):
            m = meta[rid] or 0
            pendiente = max(0, m - tienen[rid]) / m if m else -1
            return (-pendiente, tienen[rid] / m if m else float("inf"), orden[rid])
        elegido = min(ids, key=clave)
        por_rol[elegido].append((v, grado))
        tienen[elegido] += 1


def _motivo_general(v, entregadas, desde, cfg, omitir_verificacion=False):
    """Reglas que nunca se amplían: no entregada antes, frescura, enlace comprobado y contrato (idioma, país, texto)."""
    if any(h in entregadas for h in huellas(v)):
        return "ya entregada"
    if (v.get("visto_primera_vez") or "") < desde:
        return "fuera de frescura"
    revision = v.get("verificacion")
    if not omitir_verificacion and revision is not None and revision.get("estado") != "verificada":
        return "enlaces sin comprobar o rechazados"
    return contrato.entregable(v, tuple(cfg.get("idiomas", ["es", "en"])))


def ampliar(rol, elegidas, libres, cuantas, max_por_empresa, hoy):
    """Contrato v9: si un perfil del cargo tiene menos del mínimo diario de vacantes que cumplen sus filtros, se completa
    por niveles (sin dato → cargo cercano → remota abierta a su país) con vacantes que nadie tomó, dentro del cupo.
    Cada añadida lleva `_ampliacion` con su nivel; `libres` pierde las que se usan."""
    perfiles = rol.get("_perfiles") or []
    if not perfiles or len(elegidas) >= cuantas:
        return elegidas
    from panel.afinidad import AMPLIACIONES, MINIMO_POR_PERFIL, TOPE_EMPRESA_AMPLIADO, evaluar, evaluar_ampliada
    elegidas = list(elegidas)
    empresas = Counter(normalizar.empresa(v["empresa"]) for v, _ in elegidas)
    def estrictas(p):
        return sum(1 for v, _ in elegidas if evaluar(v, p, hoy)["compatible"] or
                   (v.get("_ampliacion") and evaluar_ampliada(v, p, hoy, v["_ampliacion"])["compatible"]))
    def grado_en_rol(v):
        grados = {f["familia"]: f["coincidencia"] for f in v.get("familias", []) if f["coincidencia"] in GRADOS}
        return min((grados[f] for f in rol["familias"] if f in grados), key=GRADOS.index, default=None)
    for nivel in AMPLIACIONES:
        permitidos = ("exacto", "similar", "cercano") if nivel != "sin_dato" else ("exacto", "similar")
        tope = TOPE_EMPRESA_AMPLIADO if nivel == "empresa_4" else max_por_empresa
        for p in perfiles:
            falta = MINIMO_POR_PERFIL - estrictas(p)
            while falta > 0 and len(elegidas) < cuantas:
                opciones = [(GRADOS.index(g), -(int((v.get("fecha_publicacion") or "0000-00-00").replace("-", "") or 0)), i, v, g)
                            for i, v in enumerate(libres) if (g := grado_en_rol(v)) in permitidos
                            and empresas[normalizar.empresa(v["empresa"])] < tope
                            and evaluar_ampliada(v, p, hoy, nivel)["compatible"]]
                if not opciones:
                    break
                *_, i, v, g = min(opciones, key=lambda x: x[:3])
                libres.pop(i)
                elegidas.append((dict(v, _ampliacion=nivel), g))
                empresas[normalizar.empresa(v["empresa"])] += 1
                falta -= 1
    return elegidas


def completar_cupo_por_empresa(elegidas, candidatas, cuantas):
    """Contrato v11 (último recurso): si el cargo no llega a su cupo solo porque sus candidatas son de pocas empresas,
    admite hasta 4 por empresa (en vez de 2) con vacantes que ya cumplen los filtros de algún perfil."""
    from panel.afinidad import TOPE_EMPRESA_AMPLIADO
    if len(elegidas) >= cuantas:
        return elegidas
    elegidas = list(elegidas)
    tomadas = {v["id"] for v, _ in elegidas}
    empresas = Counter(normalizar.empresa(v["empresa"]) for v, _ in elegidas)
    resto = [x for x in candidatas if x[0]["id"] not in tomadas]
    resto.sort(key=lambda x: x[0].get("fecha_publicacion") or "", reverse=True)
    resto.sort(key=lambda x: GRADOS.index(x[1]))
    for v, g in resto:
        if len(elegidas) >= cuantas:
            break
        empresa = normalizar.empresa(v["empresa"])
        if empresas[empresa] < TOPE_EMPRESA_AMPLIADO:
            elegidas.append((dict(v, _ampliacion="empresa_4"), g))
            empresas[empresa] += 1
    return elegidas


def deficit_por_perfil(elegidas, roles, hoy, umbral=None):
    """{perfil_id: cuántas le faltan para el umbral del rescate} con lo elegido (estricto o ampliado). Uso interno:
    nunca se escribe en reportes públicos; ahí solo van conteos por cargo. P-11.3: decide el rescate (refuerzo, Apify y
    posts), así que usa `cobertura.rescate_bajo` de datos/config.yaml (`umbral_rescate`: min(meta, esa cifra), nunca
    menos de 5; P-20.5), no la cifra de los avisos. `umbral(perfil)` (P-20.2, opcional) cambia la cifra por persona:
    p. ej. hasta dónde la completan los posts."""
    from panel.afinidad import evaluar, evaluar_ampliada, umbrales_rescate
    if umbral is None:
        propios = umbrales_rescate(roles)  # la Comunidad, en 5
        umbral = lambda p: propios[p["id"]]  # noqa: E731
    salida = {}
    for rol in roles:
        lista = elegidas.get(rol["id"], [])
        for p in rol.get("_perfiles") or []:
            tope = umbral(p)
            n = sum(1 for v, _ in lista if evaluar(v, p, hoy)["compatible"] or
                    (v.get("_ampliacion") and evaluar_ampliada(v, p, hoy, v["_ampliacion"])["compatible"]))
            if n < tope:
                salida[p["id"]] = tope - n
    return salida


def bajo_rescate(rol, sin_dato=0):
    """P-11.3b: cuántos perfiles del cargo quedaron bajo el umbral del rescate en un resumen de `elegir` (de la
    Bodega, no del panel). Acepta el nombre de antes (`perfiles_bajo_minimo`) para los reportes guardados antes del
    cambio; sin ninguno de los dos (modo heredado), `sin_dato`."""
    return rol.get("perfiles_bajo_rescate", rol.get("perfiles_bajo_minimo", sin_dato))


POR_PLAZA = 2  # candidatas por cada vacante de la meta de una persona (contrato v49)


def _por_turnos(listas):
    """Una de cada lista por vuelta, en el orden de las listas y sin repetir vacantes."""
    cola, vistas = [], set()
    for i in range(max((len(lista) for lista in listas), default=0)):
        for lista in listas:
            if i < len(lista) and lista[i]["id"] not in vistas:
                vistas.add(lista[i]["id"])
                cola.append(lista[i])
    return cola


def _recibida_en_el_cargo(v, rol, entregadas, roles, memo):
    """P-19.9: si las personas de `rol` ya recibieron `v`, con lo que la búsqueda ya tiene (`entregadas`, huella →
    fecha, sin leer nada más): alguna de sus huellas se entregó y el lote la registró en este cargo (el de mejor
    coincidencia, o uno de los empatados; el ejecutor la da a quienes la cumplen ahí). Si su mejor cargo es otro, a
    estas personas solo pudo llegarles por el cruce entre cargos: no se sabe y sigue en su cola, como antes."""
    if v["id"] not in memo:
        memo[v["id"]] = ({r["id"] for r in roles_de(v, roles)[0]}
                         if any(h in entregadas for h in huellas(v)) else set())
    return rol["id"] in memo[v["id"]]


def colas_por_persona(vacantes, hoy, cfg=None, entregadas=None, contador=None):
    """Contrato v49 (solo modo panel): las candidatas de cada persona —las de su cargo que cumplen SU idioma y SU
    ubicación, aunque otro cliente ya las haya recibido—, por turnos. Sirve para decidir qué enlaces se comprueban
    primero. Devuelve (con tope, resto, ya recibidas); sin panel, ([], [], []).

    P-19.9 (29 nov): lo que la persona ya recibió (`_recibida_en_el_cargo`, con `entregadas`) no cuenta para ella: ni
    como comprobada (no le sirve para su meta), ni en su tope ni en su resto; va en la tercera lista, que se abre al
    final. Si es candidata no recibida de otra persona, sigue en la cola de esa otra. La Bodega del 29 abrió 251 fichas
    de LinkedIn: 245 eran re-comprobaciones a 24 h de candidatas ya conocidas. `contador["ya_recibidas"]` (solo para
    medir) cuenta las vacantes que habrían estado en algún tope y salieron de todos por ya recibidas.

    P-11.1 (28 nov): va primero quien tiene menos candidatas con el enlace ya comprobado (antes: menos candidatas en
    total, y quien tenía muchas en español sin comprobar quedaba al final), y el tope de `POR_PLAZA` por vacante de su
    meta cuenta las ya comprobadas y salta las rechazadas: antes las más recientes ya comprobadas (Indeed, portales de
    empresas) ocupaban el tope y casi no quedaban enlaces por abrir. El resto trae las demás que faltan por abrir, para
    lo que sobre del presupuesto. Las que solo se pueden dar por buenas por verse hoy (Indeed) no entran."""
    cfg = cfg or config()
    roles = [r for r in cfg["roles"] if r.get("_perfiles")]
    if not roles:
        return [], [], []
    from buscador.verificar_enlaces import sin_comprobacion_directa
    from panel.afinidad import MINIMO_POR_PERFIL, evaluar
    from panel.modelos import Perfil
    idiomas = tuple(cfg.get("idiomas", ["es", "en"]))
    entregadas = entregadas or {}
    por_persona, memo, antes = [], {}, set()

    def se_puede_abrir(v):  # Indeed (y InfoJobs sin clave) valen por verse hoy, no por comprobarlas
        return not all(sin_comprobacion_directa(u) for u in (v.get("enlace"), v.get("enlace_directo")) if u)
    for rol in roles:
        del_rol = [v for v in vacantes
                   if any(f.get("familia") in rol["familias"] and f.get("coincidencia") in GRADOS
                          for f in v.get("familias") or [])
                   and not contrato.entregable(dict(v, verificacion=None), idiomas)]
        del_rol.sort(key=lambda v: v.get("fecha_publicacion") or "", reverse=True)  # las más recientes primero
        for crudo in rol["_perfiles"]:
            p = Perfil.model_validate(crudo)  # una sola vez por persona (validarlo en cada vacante era lo lento)
            # P-11.3b: el tope son las plazas que puede recibir (la selección la completa hasta 5 aunque su meta sea
            # menor), así que sigue en max(5, meta); el orden ya va por candidatas comprobadas (P-11.1).
            cuantas = max(MINIMO_POR_PERFIL, int(p.meta_diaria or 0)) * POR_PLAZA
            todas = [v for v in del_rol if evaluar(v, p, hoy)["compatible"]]
            estado = {v["id"]: (v.get("verificacion") or {}).get("estado") for v in todas}
            recibio = [v for v in todas if _recibida_en_el_cargo(v, rol, entregadas, cfg["roles"], memo)]
            ids_recibio = {v["id"] for v in recibio}
            # Solo las que se pueden abrir: Indeed (y InfoJobs sin clave) valen por verse hoy, no por comprobarlas.
            abribles = [v for v in todas if estado[v["id"]] not in ("verificada", "rechazada") and se_puede_abrir(v)]
            if contador is not None and recibio:  # el tope de antes (P-11.1), solo para medir lo que se quitó
                tope_antes = max(0, cuantas - list(estado.values()).count("verificada"))
                antes.update(v["id"] for v in abribles[:tope_antes] if v["id"] in ids_recibio)
            comprobadas = sum(estado[v["id"]] == "verificada" for v in todas if v["id"] not in ids_recibio)
            por_abrir = [v for v in abribles if v["id"] not in ids_recibio]
            ya_recibidas = [v for v in abribles if v["id"] in ids_recibio]
            if por_abrir or ya_recibidas:
                tope = max(0, cuantas - comprobadas)
                por_persona.append(((comprobadas, len(todas) - len(recibio)), por_abrir[:tope], por_abrir[tope:], ya_recibidas))
    por_persona.sort(key=lambda fila: fila[0])
    con_tope = _por_turnos([fila[1] for fila in por_persona])
    if contador is not None:
        contador["ya_recibidas"] = len(antes - {v["id"] for v in con_tope})
    return con_tope, _por_turnos([fila[2] for fila in por_persona]), _por_turnos([fila[3] for fila in por_persona])


def sobrante_para_comunidad(salida, por_rol, roles, cfg, hoy):
    """Contrato v21: si los clientes reales no llenan el techo del día, lo que sobra no se pierde. Se completa con
    vacantes que sirven a los perfiles del cliente «Comunidad» y que nadie tomó, dentro del techo y con la misma
    variedad (empresa, país, idioma). Sin techo o sin Comunidad, no cambia nada."""
    techo = cfg.get("techo")
    sobrante = (techo or 0) - sum(len(lista) for lista in salida.values())
    if not techo or sobrante <= 0 or not any(r.get("_comunidad") for r in roles):
        return salida
    from panel.afinidad import evaluar
    tomadas = {v["id"] for lista in salida.values() for v, _ in lista}
    for rol in roles:
        comunidad = rol.get("_comunidad") or []
        if sobrante <= 0 or not comunidad:
            continue
        libres = [(v, g) for v, g in por_rol[rol["id"]] if v["id"] not in tomadas and
                  any(evaluar(v, p, hoy)["compatible"] for p in comunidad)]
        nuevas = variadas(libres, sobrante, cfg.get("max_por_empresa", 2), hoy, cfg.get("preferir_remotas", False),
                          perfiles=comunidad, cargo=rol.get("_cargo"))
        salida[rol["id"]] = list(salida[rol["id"]]) + list(nuevas)
        tomadas |= {v["id"] for v, _ in nuevas}
        sobrante -= len(nuevas)
    return salida


def elegir(vacantes, entregadas, hoy, cfg=None, iniciales=None, omitir_verificacion=False):
    """{rol_id: [(vacante, grado)]} con las vacantes nuevas de cada rol, y un resumen por rol."""
    cfg = cfg or config()
    roles = cfg["roles"]
    iniciales = iniciales or {}
    incluidas = {h for lista in iniciales.values() for v, _ in lista for h in huellas(v)}
    desde = (date.fromisoformat(hoy) - timedelta(days=cfg.get("dias_frescura", 14))).isoformat()
    por_rol, motivos = {r["id"]: [] for r in roles}, Counter()
    descartes_rol = {r["id"]: Counter() for r in roles}
    panel = any("_perfiles" in r for r in roles)
    libres = []  # pasan las reglas generales pero ningún perfil las acepta tal cual: material para ampliar
    compartidas = []  # sirven igual de bien a varios cargos del panel: se reparten por turnos
    for v in vacante.juntar(vacantes):
        if any(h in incluidas for h in huellas(v)):
            continue
        empatados, grado = roles_de(v, roles)
        rol = empatados[0] if empatados else None
        if not rol:
            if panel and not _motivo_general(v, entregadas, desde, cfg, omitir_verificacion):
                libres.append(v)
            continue
        if any(h in entregadas for h in huellas(v)):
            motivos["ya entregada"] += 1
            descartes_rol[rol["id"]]["ya entregada"] += 1
            continue
        if (v.get("visto_primera_vez") or "") < desde:
            motivos["vista hace más de %d días" % cfg.get("dias_frescura", 14)] += 1
            descartes_rol[rol["id"]]["fuera de frescura"] += 1
            continue
        revision = v.get("verificacion")
        if not omitir_verificacion and revision is not None and revision.get("estado") != "verificada":
            motivos["enlaces sin comprobar o rechazados"] += 1
            descartes_rol[rol["id"]]["enlaces sin comprobar o rechazados"] += 1
            continue
        motivo = contrato.entregable(v, tuple(cfg.get("idiomas", ["es", "en"])), panel=panel or None)
        if motivo:
            motivos[motivo] += 1
            descartes_rol[rol["id"]][motivo] += 1
            continue
        if panel and len(empatados) > 1:
            compartidas.append((v, grado, [r["id"] for r in empatados]))
        else:
            por_rol[rol["id"]].append((v, grado))
    if compartidas:
        _repartir_por_turnos(compartidas, por_rol, roles, cfg, iniciales)
    salida, resumen = {}, {}
    for rol in roles:
        candidatas = por_rol[rol["id"]]
        salida[rol["id"]] = variadas(candidatas, meta_de(rol, cfg), cfg.get("max_por_empresa", 2), hoy,
                                      cfg.get("preferir_remotas", False), iniciales.get(rol["id"], []),
                                      perfiles=rol.get("_perfiles", []), cargo=rol.get("_cargo"))
    # Contrato v49: lo ya entregado hoy de un cargo que salió de la configuración (archivado, sin perfiles activos o sin
    # meta) se conserva tal cual en el lote. La base exige que todo lo registrado hoy siga ahí, idéntico; sin esto, la
    # siguiente búsqueda del día se caía en «Entrega del día» («No se puede reemplazar una selección canónica», 25 nov).
    for rol_id, lista in iniciales.items():
        if rol_id not in salida:
            salida[rol_id] = list(lista)
    if panel:
        # P-23.1: `tomadas` es de toda la selección. Una vacante de un cargo que su cargo no eligió pasa a `libres`;
        # si `ampliar` la daba a otro cargo, `completar_cupo_por_empresa` (que solo veía lo de su cargo) la volvía a
        # elegir para el suyo, y el lote con el mismo id en dos cargos no se podía guardar (3 dic).
        tomadas = {v["id"] for lista in salida.values() for v, _ in lista}
        libres += [v for lista in por_rol.values() for v, _ in lista if v["id"] not in tomadas]
        for rol in roles:
            salida[rol["id"]] = ampliar(rol, salida[rol["id"]], libres, meta_de(rol, cfg),
                                        cfg.get("max_por_empresa", 2), hoy)
            tomadas |= {v["id"] for v, _ in salida[rol["id"]]}
            salida[rol["id"]] = completar_cupo_por_empresa(
                salida[rol["id"]], [x for x in por_rol[rol["id"]] if x[0]["id"] not in tomadas], meta_de(rol, cfg))
            tomadas |= {v["id"] for v, _ in salida[rol["id"]]}
            libres = [v for v in libres if v["id"] not in tomadas]
        salida = sobrante_para_comunidad(salida, por_rol, roles, cfg, hoy)
        deficit = deficit_por_perfil(salida, roles, hoy)
    for rol in roles:
        candidatas = por_rol[rol["id"]]
        elegidas = [v for v, _ in salida[rol["id"]]]
        unicas = len(vacante.juntar(elegidas))
        empresas = Counter(normalizar.empresa(v["empresa"]) for v, _ in candidatas + list(iniciales.get(rol["id"], [])))
        capacidad = sum(min(n, cfg.get("max_por_empresa", 2)) for n in empresas.values())
        resumen[rol["id"]] = {
            "nombre": rol["nombre"], "candidatas": len(candidatas) + len(iniciales.get(rol["id"], [])), "entregadas": len(elegidas),
            "unicas": unicas, "duplicadas": len(elegidas) - unicas,
            "faltan": max(0, meta_de(rol, cfg) - unicas),
            "idiomas": dict(Counter(v["idioma"] for v in elegidas)),
            "niveles": dict(Counter(contrato.seniority(v["titulo"]) or "sin nivel" for v in elegidas)),
            "paises": dict(Counter((v["paises"][0] if len(v["paises"]) == 1 else "varios") for v in elegidas)),
            # Contrato v24: de qué fuente vino cada entregada (LinkedIn = búsqueda por perfil en modo panel).
            "fuentes": dict(Counter(_fuente(v) for v in elegidas)),
            "remotas": sum(v["modalidad"] == "remoto" for v in elegidas),
            "remotas_amplias": sum(prioridad_remota(v) == 0 for v in elegidas),
            "descartadas": dict(descartes_rol[rol["id"]]),
            "empresas_disponibles": len(empresas),
            "capacidad_con_tope_empresa": capacidad,
            "limitadas_por_empresa": sum(empresas.values()) - capacidad,
            "reserva_sin_entregar": max(0, len(candidatas) + len(iniciales.get(rol["id"], [])) - len(elegidas)),
            "ampliadas": dict(Counter(v["_ampliacion"] for v in elegidas if v.get("_ampliacion"))),
        }
        if panel:
            perfiles_rol = [p["id"] for p in rol.get("_perfiles") or []]
            # P-11.3b: bajo el umbral del RESCATE (`umbral_rescate`; P-20.5), no del aviso (el panel cuenta bajo min(meta, 10) en su
            # `perfiles_bajo_minimo`).
            # Antes se llamaba `perfiles_bajo_minimo`: quien lee reportes guardados acepta los dos (`bajo_rescate`).
            resumen[rol["id"]]["perfiles_bajo_rescate"] = sum(1 for pid in perfiles_rol if pid in deficit)
            resumen[rol["id"]]["faltan_para_minimo"] = sum(deficit.get(pid, 0) for pid in perfiles_rol)
    return salida, {"roles": resumen, "descartadas": dict(motivos)}


# Los filtros van antes que el enlace: la comprobación de enlaces ya prioriza lo que la selección elegiría, así que
# culpar al enlace ocultaba que los perfiles del cargo cortan casi todo (13 nov).
ETAPAS_EMBUDO = ("encontradas", "con_descripcion", "entregables", "nuevas", "cumplen_filtros", "enlace_comprobado")
PERDIDA = {"con_descripcion": "sin descripción completa (no se sabe el idioma)",
           "entregables": "país o idioma sin confirmar",
           "nuevas": "ya entregadas antes o vistas hace demasiado",
           "cumplen_filtros": "no cumplen los filtros de los clientes del cargo",
           "enlace_comprobado": "enlace sin comprobar a tiempo"}
# Motivo de `panel.afinidad.evaluar` → filtro del perfil (solo categorías genéricas, nunca datos de clientes).
FILTRO_DE_MOTIVO = {"modalidad diferente": "modalidad", "país sin elegibilidad confirmada": "país",
                    "oficina en otro país": "país", "no admite postular desde su país": "país",
                    # Contrato v49: presencial/híbrida exige ciudad en el perfil y en el aviso.
                    "falta la ciudad en el perfil": "ciudad", "oficina sin ciudad confirmada": "ciudad",
                    "oficina en otra ciudad": "ciudad",
                    "idioma del aviso diferente": "idioma del aviso", "publicación fuera del plazo": "antigüedad",
                    "fecha de publicación sin confirmar": "antigüedad", "experiencia no informada": "años de experiencia",
                    "experiencia fuera del rango": "años de experiencia",
                    "inglés requerido sin confirmar": "nivel de inglés",
                    "inglés requerido superior al indicado": "nivel de inglés",
                    "nivel inferior al del perfil": "nivel", "salario menor al aceptado": "restricciones",
                    "menciona algo que el perfil no acepta": "restricciones",
                    "tipo de contrato no aceptado": "restricciones"}


def embudo(vacantes, entregadas, hoy, cfg=None, resumen=None):
    """Por cargo: cuántas vacantes sobreviven a cada paso hasta la entrega y dónde se pierden más. Solo cuentas por
    cargo y motivo, sin datos de clientes. `resumen` (de `elegir`/`correr`) aporta entregadas y ampliadas."""
    cfg = cfg or config()
    roles = cfg["roles"]
    desde = (date.fromisoformat(hoy) - timedelta(days=cfg.get("dias_frescura", 14))).isoformat()
    idiomas = tuple(cfg.get("idiomas", ["es", "en"]))
    salida = {r["id"]: {"nombre": r["nombre"], **{e: 0 for e in ETAPAS_EMBUDO}} for r in roles}
    filtros = {r["id"]: Counter() for r in roles}
    # Contrato v51: los últimos pasos también por idioma del aviso, para ver dónde se pierde el español (solo cuentas).
    por_idioma = {r["id"]: {i: Counter() for i in idiomas} for r in roles}
    for v in vacantes:
        grados = {f["familia"]: f["coincidencia"] for f in v.get("familias", []) if f["coincidencia"] in GRADOS}
        propios = [r for r in roles if any(grados.get(f) in ("exacto", "similar") for f in r["familias"])]
        if not propios:
            continue
        pasos = ["encontradas"]
        if len(v.get("_descripcion") or "") >= 200:
            pasos.append("con_descripcion")
            if not contrato.entregable(dict(v, verificacion=None), idiomas):
                pasos.append("entregables")
                if not any(h in entregadas for h in huellas(v)) and (v.get("visto_primera_vez") or "") >= desde:
                    pasos.append("nuevas")
        aceptan = roles_de(v, roles)[0] if "nuevas" in pasos else []
        verificada = (v.get("verificacion") or {}).get("estado") == "verificada"
        for r in propios:
            for e in pasos:
                salida[r["id"]][e] += 1
            if "nuevas" not in pasos:
                continue
            idioma = por_idioma[r["id"]][v["idioma"]]  # «nuevas» ya son entregables: su idioma es uno de `idiomas`
            idioma["nuevas"] += 1
            if any(x is r for x in aceptan):
                salida[r["id"]]["cumplen_filtros"] += 1
                idioma["cumplen_filtros"] += 1
                if verificada:
                    salida[r["id"]]["enlace_comprobado"] += 1
                    idioma["enlace_comprobado"] += 1
            elif "_perfiles" in r:
                from panel.afinidad import evaluar
                categorias = {FILTRO_DE_MOTIVO.get(m, "otros") for p in r["_perfiles"]
                              for m in evaluar(v, p, r["_hoy"])["motivos"]}
                filtros[r["id"]].update(categorias)
    for rid, e in salida.items():
        r = ((resumen or {}).get("roles") or {}).get(rid, {})
        e["entregadas"], e["ampliadas"] = r.get("entregadas", 0), sum((r.get("ampliadas") or {}).values())
        fuentes = r.get("fuentes") or {}
        e["de_su_busqueda"] = fuentes.get("LinkedIn", 0)
        e["de_la_amplia"] = sum(fuentes.values()) - e["de_su_busqueda"]
        caidas = {etapa: e[anterior] - e[etapa] for anterior, etapa in zip(ETAPAS_EMBUDO, ETAPAS_EMBUDO[1:])}
        mayor = max(caidas, key=caidas.get) if any(caidas.values()) else None
        e["principal_perdida"] = PERDIDA[mayor] if mayor else ""
        e["filtros_que_cortan"] = dict(filtros[rid].most_common())
        entregadas_idioma = r.get("idiomas") or {}
        e["por_idioma"] = {i: {"nuevas": c["nuevas"], "cumplen_filtros": c["cumplen_filtros"],
                               "enlace_comprobado": c["enlace_comprobado"], "entregadas": entregadas_idioma.get(i, 0)}
                           for i, c in por_idioma[rid].items()}
        if mayor == "cumplen_filtros" and filtros[rid]:
            e["principal_perdida"] += f" (sobre todo: {filtros[rid].most_common(1)[0][0]})"
    return salida


def filas_de(elegidas, roles, hoy, capturada):
    nombres = {r["id"]: r["nombre"] for r in roles}
    filas, ids = [], set()
    for rol_id, lista in elegidas.items():
        if rol_id not in nombres:
            continue  # contrato v49: cargo que ya no está en la configuración; sus filas salieron cuando se eligieron
        for v, grado in lista:
            for fila in contrato.filas(v, nombres[rol_id], GRADO_CONTRATO.get(grado, grado), hoy,
                                       v.get("_capturada_entrega", capturada)):
                if fila["external_id"] not in ids:   # dos vacantes con el mismo enlace directo: una sola fila
                    ids.add(fila["external_id"])
                    filas.append(fila)
    return filas


def registrar_medicion(historial, resumen, hoy, *, busqueda_diaria, dias=30):
    """Serie corta para medir continuidad real; no predice ofertas futuras ni almacena descripciones.
    `pasadas` cuenta las búsquedas diarias (`busqueda_diaria`; no las capturas horarias) que terminaron la entrega del
    día: la usa buscador/arranque.py (18 nov) para los horarios de respaldo. Un registro anterior sin el campo cuenta 1."""
    previo = historial.get(hoy)
    previas = previo.get("pasadas", 1) if isinstance(previo, dict) else 0
    pasadas = previas + (1 if busqueda_diaria else 0)
    historial[hoy] = {
        "pasadas": pasadas,
        "fecha": hoy, "meta_cumplida": resumen["meta_cumplida"],
        "pendientes_supabase": (resumen.get("supabase") or {}).get("pendientes", 0),
        "registro_confirmado": bool(resumen.get("registro_seleccion")) and not any(
            resumen["registro_seleccion"].get(k) for k in ("errores", "pendientes", "omitida")),
        "enlaces_comprobados": bool(resumen.get("enlaces_comprobados")),
        "roles": {rid: {k: r[k] for k in ("candidatas", "entregadas", "faltan", "reserva_sin_entregar")}
                  for rid, r in resumen["roles"].items()},
    }
    desde = (date.fromisoformat(hoy) - timedelta(days=dias - 1)).isoformat()
    for dia in [dia for dia in historial if dia < desde]:
        del historial[dia]
    return [historial[dia] for dia in sorted(historial) if dia <= hoy][-7:]


def sin_repetidas_entre_cargos(elegidas, iniciales=None):
    """P-23.1 (red de seguridad): la base rechaza el lote entero si un mismo id aparece dos veces («Identidad de
    selección inválida/repetida»), y eso dejaba sin entrega a todos. Cada id se queda en el primer cargo donde aparece
    (o en el cargo donde ya se guardó hoy, si viene de `iniciales`: lo guardado no se puede retirar) y se quita de los
    demás. Devuelve (elegidas, cuántas se quitaron)."""
    dueno = {}
    for rol, lista in (iniciales or {}).items():
        for v, _ in lista:
            dueno.setdefault(v["id"], rol)
    vistas, salida, quitadas = set(), {}, 0
    for rol, lista in elegidas.items():
        salida[rol] = []
        for v, g in lista:
            if v["id"] in vistas or dueno.get(v["id"], rol) != rol:
                quitadas += 1
                continue
            vistas.add(v["id"])
            salida[rol].append((v, g))
    return salida, quitadas


def correr(vacantes, entregadas, hoy, capturada, carpeta, subir=None, pendientes=None, persistir=None,
           lote=None, persistir_lote=None, registrar_seleccion=None):
    """Elige y sube a Supabase. `carpeta` conserva compatibilidad de llamadas, sin generar archivos.
    `entregadas` (dict huella → fecha) se actualiza con lo entregado hoy.
    Devuelve el resumen para salud.json."""
    cfg = config()
    iniciales = (lote or {}).get("elegidas", {}) if (lote or {}).get("fecha") == hoy else {}
    elegidas, resumen = elegir(vacantes, entregadas, hoy, cfg, iniciales=iniciales)
    elegidas = {rol: [(dict(v, _capturada_entrega=v.get("_capturada_entrega", capturada)), g) for v, g in lista]
                for rol, lista in elegidas.items()}
    elegidas, repetidas = sin_repetidas_entre_cargos(elegidas, iniciales)
    resumen["repetidas_entre_cargos"] = repetidas
    if repetidas:
        registro.aviso("entrega.repetidas_entre_cargos",
                       RuntimeError(f"{repetidas} vacante(s) repetida(s) en el lote del día; queda una sola copia"))
    if persistir_lote:
        persistir_lote({"fecha": hoy, "elegidas": elegidas})  # permite reconstruir cola si se interrumpe el siguiente paso
    filas = filas_de(elegidas, cfg["roles"], hoy, capturada)
    pendientes = pendientes if pendientes is not None else {}
    for fila in filas:
        pendientes.setdefault(fila["external_id"], fila)
    if persistir:
        persistir(pendientes)  # diario durable antes de cualquier petición
    for lista in elegidas.values():
        for v, _ in lista:
            for h in huellas(v):
                entregadas[h] = hoy
    # Se olvida lo entregado hace más de 180 días (para entonces la vacante ya se borró de la bodega)
    limite = (date.fromisoformat(hoy) - timedelta(days=180)).isoformat()
    for h in [h for h, f in entregadas.items() if f < limite]:
        del entregadas[h]
    resumen["vacantes"] = sum(len(x) for x in elegidas.values())
    resumen["vacantes_unicas"] = len(vacante.juntar([v for lista in elegidas.values() for v,_ in lista]))
    resumen["copias_en_lote"] = resumen["vacantes"] - resumen["vacantes_unicas"]
    resumen["enlaces_comprobados"] = bool(resumen["vacantes"]) and all(
        (v.get("verificacion") or {}).get("estado") == "verificada" for lista in elegidas.values() for v, _ in lista)
    resumen["filas"] = len(filas)
    resumen["archivos"] = False  # compatibilidad con reportes históricos; Supabase es el destino operativo
    resumen["meta_por_rol"] = cfg["por_rol"] if all(meta_de(r,cfg)==cfg["por_rol"] for r in cfg["roles"]) else None
    resumen["metas_por_rol"] = {r["id"]:meta_de(r,cfg) for r in cfg["roles"]}
    resumen["meta_cumplida"] = (all(r["faltan"] == 0 for r in resumen["roles"].values()) and not resumen["copias_en_lote"]
                                and not repetidas)  # P-23.1: lo quitado por la red no se cuenta como entregado
    if subir is not None:
        resultado = dict(subir(list(pendientes.values())))
        for external_id in resultado.pop("confirmadas", []):
            pendientes.pop(external_id, None)
        resultado["pendientes"] = len(pendientes)
        resumen["supabase"] = resultado
        if persistir:
            persistir(pendientes)
    if registrar_seleccion:
        resumen["registro_seleccion"] = registrar_seleccion({"fecha": hoy, "elegidas": elegidas})
    return resumen

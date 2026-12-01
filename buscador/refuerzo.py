"""Búsquedas gratuitas adicionales para roles bajo meta, con límites y sin repetir entregas."""
from concurrent.futures import ThreadPoolExecutor

from buscador import cobertura, normalizar, paises, vacante
from buscador.fuentes import computrabajo, elempleo, getonbrd, indeed, jobint, linkedin_publico, publicaciones_apify
from buscador.http import Cliente


def buscar(mapa, activos, estado, hoy, ronda, cfg, dias_maximos=30, ritmo=None):
    """`ritmo` (P-20.6): el `linkedin_publico.Ritmo` de la corrida, el mismo de la Bodega (si se devolvió, sigue
    devuelto); sin él, el de siempre."""
    prioritarias = {f["id"] for f in mapa}
    limite = cfg.get("minutos_por_fuente", 3) * 60
    desfase = 4 * ronda  # nuevas variantes en cada ronda, sin volver a la misma consulta

    def linkedin():
        ritmo_li = ritmo or linkedin_publico.Ritmo()
        return linkedin_publico.buscar(ritmo_li.cliente((1, 2.5)), mapa, activos, estado.setdefault("linkedin", {}),
                                       cfg.get("linkedin_busquedas", 18), hoy=hoy,
                                       max_fichas=cfg.get("linkedin_fichas", 60), max_dias=dias_maximos,
                                       limite_segundos=limite, prioritarias=prioritarias, desfase_terminos=desfase,
                                       ritmo=ritmo_li)

    def fuente_indeed():
        return indeed.buscar(mapa, [c for c, _ in activos], estado.setdefault("indeed", {}),
                             cfg.get("indeed_busquedas", 6), hoy=hoy, max_dias=dias_maximos,
                             limite_segundos=limite, prioritarias=prioritarias, desfase_terminos=desfase)

    def gob():
        terminos = [q for f in mapa for q in cobertura.rotar(cobertura.consultas(f), hoy, 2, desfase=desfase)]
        # Contrato v49: también un título en español por cargo (para quien solo acepta español), sin repetir.
        terminos += [q for f in mapa for q in cobertura.rotar(f.get("consultas_es") or [], hoy, 1, desfase=desfase)
                     if q not in terminos]
        return getonbrd.buscar(Cliente(pausa=(0.3, 0.8)), terminos[:cfg.get("getonbrd_busquedas", 6)])

    # P-21.26 (E-COB): Computrabajo, Bumeran y Elempleo también refuerzan (solo los cargos con faltantes, con nombres
    # que esa ronda aún no buscó y sin barridos). Corren en paralelo y caben en los ~3 min que ya usa LinkedIn.
    def fuente_computrabajo():
        if not cfg.get("computrabajo_busquedas", 0):
            return [], {"omitida": "sin presupuesto"}
        return computrabajo.buscar(Cliente(pausa=(0.6, 1.4)), mapa, activos, estado.setdefault("computrabajo", {}),
                                   cfg["computrabajo_busquedas"], hoy=hoy, max_fichas=cfg.get("computrabajo_fichas", 40),
                                   limite_segundos=limite, prioritarias=prioritarias, desfase_terminos=desfase,
                                   barrido_paginas=0, max_paginas=2, max_dias=dias_maximos)

    def fuente_jobint():
        if not cfg.get("jobint_busquedas", 0):
            return [], {"omitida": "sin presupuesto"}
        return jobint.buscar(Cliente(), mapa, activos, estado.setdefault("jobint", {}), cfg["jobint_busquedas"],
                             hoy=hoy, max_dias=dias_maximos, limite_segundos=limite, prioritarias=prioritarias,
                             barrido_paginas=0, desfase_terminos=desfase)

    def fuente_elempleo():
        if not cfg.get("elempleo_busquedas", 0):
            return [], {"omitida": "sin presupuesto"}
        return elempleo.buscar(Cliente(pausa=(0.6, 1.4)), mapa, estado.setdefault("elempleo", {}),
                               cfg["elempleo_busquedas"], hoy=hoy, max_fichas=cfg.get("elempleo_fichas", 20),
                               limite_segundos=limite, prioritarias=prioritarias, max_dias=dias_maximos,
                               desfase_terminos=desfase, max_paginas=1)

    crudas, salud = [], {}
    fuentes = (("LinkedIn", linkedin), ("Indeed", fuente_indeed), ("Get on Board", gob),
               ("Computrabajo", fuente_computrabajo), (jobint.NOMBRE, fuente_jobint), ("Elempleo", fuente_elempleo))
    with ThreadPoolExecutor(len(fuentes)) as ex:
        tareas = [(nombre, ex.submit(funcion)) for nombre, funcion in fuentes]
        for nombre, tarea in tareas:
            try:
                datos, stats = tarea.result()
                crudas.extend(datos)
                salud[nombre] = stats
            except Exception as e:  # una fuente no anula los otros refuerzos
                salud[nombre] = {"error": f"{type(e).__name__}: {e}"[:300]}
    return crudas, salud


def completar(vacantes, entregadas, hoy, cfg_entrega, cfg_refuerzo, mapa, recoger, incorporar, iniciales=None,
              medir=None):
    """Reevalúa después de cada ronda; nunca marca entregadas ni cambia restricciones para cumplir una cifra.
    `medir(texto)` (P-12.3, opcional) es un administrador de contexto que mide cuánto tarda cada reevaluación: solo
    recibe texto fijo con el número de ronda."""
    from contextlib import nullcontext
    from buscador import entrega
    medir = medir or (lambda texto: nullcontext({}))
    rondas = []
    for numero in range(1, cfg_refuerzo.get("rondas", 2) + 1):
        with medir(f"Refuerzo, ronda {numero}: evaluar faltantes"):
            _, evaluacion = entrega.elegir(vacantes, entregadas, hoy, cfg_entrega, iniciales=iniciales)
        # Contrato v11: también refuerza un cargo con cupo cubierto si alguno de sus perfiles no llega al umbral del
        # rescate (`afinidad.umbral_rescate`; P-11.3, P-20.5).
        faltantes = {rid: r["faltan"] or r.get("faltan_para_minimo", 0) for rid, r in evaluacion["roles"].items()
                     if r["faltan"] or r.get("perfiles_bajo_rescate")}
        if not faltantes:
            break
        familias = {f for rol in cfg_entrega["roles"] if rol["id"] in faltantes for f in rol["familias"]}
        nuevas, fuentes = recoger([f for f in mapa if f["id"] in familias], numero)
        vacantes = incorporar(vacantes, nuevas)
        rondas.append({"ronda": numero, "faltantes_antes": faltantes, "crudas": len(nuevas), "fuentes": fuentes})
    return vacantes, rondas


# Lo que el rescate y los posts devuelven de su gasto (8.2): solo cifras y motivos, nunca perfiles ni cargos.
CAMPOS_GASTO = ("error", "clave_invalida", "omitida", "credito_agotado", "aviso", "usd_reservado", "usd_reportado",
                "posts_dataset", "consultas_sin_resultados", "usd_eventos", "build_respaldo")


def sin_fuente_local(roles, deficit):
    """8.2: ids de los perfiles con déficit que viven (o aceptan oficina) en un país que solo buscan LinkedIn, los
    portales de empresas y Get on Board (la regla de la 8.1/8.1b, `panel.ejecutor.fuentes_locales`; Indeed cuenta
    como local). Su gasto de Apify va primero. Se calcula una vez por perfil."""
    from panel.ejecutor import fuentes_locales
    from panel.huecos import paises_del_perfil
    from panel.modelos import Perfil
    perfiles = {p["id"]: p for rol in roles for p in rol.get("_perfiles") or [] if p["id"] in deficit}
    return {pid for pid, p in perfiles.items()
            if any(not fuentes_locales(c) for c in paises_del_perfil(Perfil.model_validate(p)))}


def _de_enfocados(deficit):
    """P-21.10: en «Buscar ahora» el rescate y los posts gastan solo en las personas enfocadas (bajo su meta hoy en el
    panel); quien ya cumple no hace gastar aunque el lote de la Bodega la vea corta. Fuera de ese modo, todas."""
    foco = cobertura.perfiles_enfocados()
    return deficit if foco is None else {k: v for k, v in deficit.items() if str(k) in foco}


def rescate_apify(vacantes, entregadas, hoy, cfg_entrega, mapa, buscar_apify, incorporar, iniciales=None,
                  max_busquedas=0):
    """Contrato v11: Apify solo donde falta. Para cada perfil por debajo del mínimo (los de más déficit primero) busca
    con los términos de su cargo —incluidos los cercanos— en su país y en las remotas abiertas a él, en vez de rotar
    combinaciones a ciegas. `buscar_apify(combinaciones)` devuelve (crudas, estadísticas)."""
    if max_busquedas <= 0:
        # P-16.2: apagado por defecto (`apify.rescate_busquedas: 0`): traía las mismas fichas que LinkedIn gratis (147
        # de 154 ya recibidas el 28 nov) y el crédito va entero a los posts.
        return vacantes, {"omitida": "rescate formal apagado (apify.rescate_busquedas = 0): el crédito va a los posts"}
    from buscador import entrega
    from panel.ejecutor import lugares_perfil
    from panel.modelos import Perfil
    elegidas, _ = entrega.elegir(vacantes, entregadas, hoy, cfg_entrega, iniciales=iniciales)
    deficit = _de_enfocados(entrega.deficit_por_perfil(elegidas, cfg_entrega["roles"], hoy))
    if not deficit:
        return vacantes, {"perfiles_con_deficit": 0, "omitida": "todos los perfiles llegan al mínimo"}
    por_id = {f["id"]: f for f in mapa}
    sin_local = sin_fuente_local(cfg_entrega["roles"], deficit)
    # 8.2: primero quien está bajo el umbral del rescate (`umbral_rescate`) sin fuente local; después el resto con déficit, el de más
    # déficit primero.
    prio = cobertura.prioridades()  # P-21.22: en la pasada enfocada, primero la más grave
    pedidos = sorted([((-prio.get(str(p["id"]), 0), p["id"] not in sin_local, -deficit[p["id"]]), rol, p)
                      for rol in cfg_entrega["roles"] for p in rol.get("_perfiles") or [] if p["id"] in deficit],
                     key=lambda x: x[0])
    combinaciones, vistas = [], set()
    for _, rol, p in pedidos:
        familia = por_id.get(rol["familias"][0])
        if not familia:
            continue
        consultas = cobertura.consultas(familia)
        if set(p.get("idiomas") or []) == {"es"} and familia.get("consultas_es"):
            # Contrato v44: quien solo habla español busca primero con los títulos en español.
            consultas = familia["consultas_es"] + [c for c in consultas if c not in familia["consultas_es"]]
        for lugar, params in lugares_perfil(Perfil.model_validate(p)).items():
            if (rol["id"], lugar) not in vistas:
                vistas.add((rol["id"], lugar))
                combinaciones.append((rol["id"], consultas, lugar, params))
    crudas, stats = buscar_apify(combinaciones[:max_busquedas])
    if crudas:
        vacantes = incorporar(vacantes, crudas)
    return vacantes, {"perfiles_con_deficit": len(deficit), "faltan_para_minimo": sum(deficit.values()),
                      "perfiles_sin_fuente_local": len(sin_local),
                      "busquedas": stats.get("busquedas", 0), "avisos": len(crudas),
                      **{k: stats[k] for k in CAMPOS_GASTO if k in stats}}


def terminos_post(familia, idioma):
    """P-16.2 y P-19.6: nombres del cargo para buscar posts en `idioma`, sin los cercanos (otro oficio) y solo de dos
    palabras o más si los hay (un post solo cuenta si nombra el cargo con una frase del mapa: `cargo_de`; «QA» a secas
    trae de todo). En inglés, sin los títulos en español. En español, primero los que se escriben sin tildes ni «ñ»
    (alternando los títulos en español y los generales) y después los demás: un post en español suele nombrar el cargo
    en inglés («Buscamos Product Designer») y, en la prueba en vivo del 29 nov, «diseñador ux» y «diseñador de
    producto» entre comillas no trajeron ningún post en 7 días. Los términos ampliados de la P-14.2 llegan solos:
    entran en `consultas` y `consultas_es` del cargo."""
    en_es = list(familia.get("consultas_es") or [])
    generales = [t for campo in ("consultas", "exactos", "similares") for t in familia.get(campo) or []]
    if idioma == "en":
        claves_es = {normalizar.titulo_base(t) for t in en_es}
        candidatos = [t for t in generales if normalizar.titulo_base(t) not in claves_es]
    else:
        candidatos = _intercalar([en_es, generales])
    salida, vistas = [], set()
    for t in candidatos:
        clave = normalizar.titulo_base(t)
        if clave and clave not in vistas:
            vistas.add(clave)
            salida.append(t)
    frases = [t for t in salida if len(normalizar.titulo_base(t).split()) > 1] or salida
    if idioma == "es":
        frases = [t for t in frases if t.isascii()] + [t for t in frases if not t.isascii()]
    return frases


def consultas_de_perfil(familia, perfil, hoy):
    """P-16.2 y P-19.6: consultas de posts para una persona, de la más útil a la menos, alternando sus idiomas: los
    primeros nombres de `terminos_post` (dos en español, uno en inglés) y uno más que rota cada día (así, en unos días,
    se prueban todos). En inglés, quien acepta remoto busca con una forma de decirlo («remote», «work from home») que
    rota por día y por consulta, sin sumar consultas, y quien acepta además oficina, también sin modalidad. En español
    la consulta no lleva la modalidad (`publicaciones_apify.REMOTO_POST` no tiene formas): con ella traía la sexta
    parte de los posts, y la modalidad se lee después en el texto. P-21.8: en español, quien vive en LATAM y acepta
    remoto lleva «latam» en sus dos términos fijos (`consulta_oficio_latam`). Solo cargo, idioma, modalidad y la
    región LATAM (como `consultas_region`): nunca su país, su ciudad ni nada suyo."""
    idiomas = [i for i in ("es", "en") if i in (perfil.get("idiomas") or ("es", "en"))]
    modalidades = set(perfil.get("modalidades") or ())
    con_remoto = "remoto" in modalidades
    sin_modalidad = not modalidades or bool(modalidades - {"remoto"})  # acepta oficina (o no lo dice)
    modos = [True] * con_remoto + [False] * sin_modalidad
    latam = con_remoto and perfil.get("vive_en") in set(
        (paises.regiones_busqueda().get("latam") or {}).get("miembros") or ())
    por_idioma = []
    for idioma in idiomas:
        terminos = terminos_post(familia, idioma)
        fijos = 2 if idioma == "es" else 1
        rotado = cobertura.rotar(terminos[fijos:], hoy, 1)
        if idioma == "es" and latam:
            # P-21.8: quien vive en LATAM y acepta remoto busca sus dos términos fijos con «latam» (oficio + región)
            # en lugar de sin modalidad; el que rota sigue sin modalidad. Si acepta además oficina, el segundo término
            # va sin modalidad en lugar de con «latam». Mismo número de consultas que antes.
            con_region = terminos[:1] if sin_modalidad else terminos[:fijos]
            sueltos = terminos[1:fijos] * sin_modalidad + rotado
            por_idioma.append([publicaciones_apify.consulta_oficio_latam(t) for t in con_region] +
                              [publicaciones_apify.consulta_post(t, idioma) for t in sueltos])
            continue
        elegidos = terminos[:fijos] + rotado
        formas = publicaciones_apify.REMOTO_POST.get(idioma, ())
        modos_idioma = modos if formas else [False]
        por_idioma.append([publicaciones_apify.consulta_post(
            t, idioma, cobertura.rotar(formas, hoy, 1, desfase=k)[0] if remoto else False)
            for k, t in enumerate(elegidos) for remoto in modos_idioma])
    return _intercalar(por_idioma)


def _intercalar(listas):
    """Una de cada lista por vuelta, sin repetir."""
    salida = []
    for i in range(max((len(x) for x in listas), default=0)):
        for lista in listas:
            if i < len(lista) and lista[i] not in salida:
                salida.append(lista[i])
    return salida


MIN_CONSULTAS_EN_CERO = 2  # P-21.22: consultas de posts aseguradas a quien hoy va en 0 (si alcanza el máximo)


def consultas_por_gravedad(por_perfil, prioridades, maximo):
    """P-21.22 (pasada enfocada): reparte las `maximo` consultas de posts de cargo en proporción a la gravedad
    (`panel.gravedad.factor_peso`: 1,25 en 0, 0,55 con 7 de 10, 0,25 en su umbral), con un mínimo de
    `MIN_CONSULTAS_EN_CERO` para quien va en 0 y de 1 para los demás mientras alcance. `por_perfil`: [(perfil, sus
    consultas de la más útil a la menos)], ya en orden de gravedad. Se toman por vueltas, la más grave primero en cada
    una. Devuelve (consultas, {perfil: cuántas fueron por ella}). Sin dinero nuevo: el máximo es el de siempre."""
    from panel.gravedad import factor_peso
    vistas, listas = set(), []
    for pid, lista in por_perfil:  # la misma consulta de otra persona del cargo no se paga dos veces: va a la primera
        propias = [c for c in lista if c not in vistas]
        vistas.update(propias)
        if propias:
            listas.append((pid, propias))
    if not listas or maximo <= 0:
        return [], {}
    peso = {pid: factor_peso({"prioridad": prioridades.get(pid, 0)}) for pid, _ in listas}
    largo = {pid: len(lista) for pid, lista in listas}
    cuota = {pid: 0 for pid, _ in listas}
    restante = maximo
    for pid, _ in listas:  # mínimos, en orden de gravedad
        minimo = MIN_CONSULTAS_EN_CERO if prioridades.get(pid, 0) >= 1 else 1
        n = min(minimo, largo[pid], restante)
        cuota[pid] += n
        restante -= n
    while restante > 0:  # el resto, en proporción al peso (a quien más lejos esté de su parte justa)
        abiertas = [pid for pid, _ in listas if cuota[pid] < largo[pid]]
        if not abiertas:
            break
        pid = max(abiertas, key=lambda k: peso[k] / (cuota[k] + 1))
        cuota[pid] += 1
        restante -= 1
    salida = [lista[k] for k in range(max(cuota.values())) for pid, lista in listas if k < cuota[pid]]
    return salida, {pid: n for pid, n in cuota.items() if n}


def consultas_region(regiones, perfiles):
    """P-20.2 (decisión de Oscar, 29 nov): las consultas «por región» de `apify.posts_region` ([{idioma, region,
    consulta}]) que hoy tocan: solo las de una región donde vive alguien de `perfiles` (los que van cortos) que acepta
    remoto y habla ese idioma. `region` es una clave de datos/regiones_busqueda.yaml («latam», «europa»…) o un código
    ISO («ES»). Son iguales para todos: la consulta es texto fijo de la configuración, nunca un dato de una persona."""
    zonas = paises.regiones_busqueda()
    salida = []
    for r in regiones or []:
        if not isinstance(r, dict):
            continue
        consulta, idioma = str(r.get("consulta") or "").strip(), r.get("idioma")
        region = str(r.get("region") or "").strip()
        miembros = set((zonas.get(region.lower()) or {}).get("miembros") or
                       ([region.upper()] if len(region) == 2 and region.isalpha() else []))
        if consulta and consulta not in salida and miembros and any(
                p.get("vive_en") in miembros and "remoto" in (p.get("modalidades") or ())
                and idioma in (p.get("idiomas") or ("es", "en")) for p in perfiles):
            salida.append(consulta)
    return salida


# P-20.2: lo que se suma o se combina al juntar las estadísticas de la corrida por región y la de cargo.
_CONTEOS = ("consultas", "publicaciones", "fichas_formales", "posts", "ubicacion_sin_confirmar", "usd_reservado",
            "usd_reportado", "posts_dataset", "consultas_sin_resultados", "usd_eventos", "gasto_reservado_usd")
_POR_MOTIVO = ("descartadas", "ubicacion_deducida", "detalle_elegibilidad", "completados")
_MARCAS = ("credito_agotado", "clave_invalida", "build_respaldo")


def _juntar(partes):
    """Una sola estadística de varias corridas de posts: suma conteos y USD, suma los motivos y marca lo que pasó en
    alguna. `omitida` solo queda si todas se omitieron."""
    total = {}
    for s in partes:
        for k in _CONTEOS:
            if isinstance(s.get(k), (int, float)) and not isinstance(s.get(k), bool):
                total[k] = round(total.get(k, 0) + s[k], 6)
        for k in _POR_MOTIVO:
            for motivo, n in (s.get(k) or {}).items():
                total.setdefault(k, {})[motivo] = total.get(k, {}).get(motivo, 0) + n
        for k in _MARCAS:
            if s.get(k):
                total[k] = True
        for k in ("error", "aviso"):
            if s.get(k) and k not in total:
                total[k] = s[k]
    omitidas = [s.get("omitida") for s in partes]
    if partes and all(omitidas):
        total["omitida"] = " · ".join(dict.fromkeys(omitidas))
    return total


def rescate_posts(vacantes, entregadas, hoy, cfg_entrega, mapa, buscar_posts, incorporar, iniciales=None,
                  max_consultas=12, regiones=None):
    """Contrato v11 (segunda parte) y P-16.2: el crédito de Apify va a los posts de LinkedIn (el mercado oculto) para
    los perfiles bajo el umbral del rescate. Primero quien hoy va en 0; después quien vive en un país sin fuente local;
    después el de más déficit. Cada persona aporta sus consultas (`consultas_de_perfil`) y se toman por turnos, una de
    cada una por vuelta, hasta `max_consultas`. Una ficha formal enlazada entra como vacante normal; un post sin ficha
    queda en la lista de posts (nunca en el inventario, el cupo ni `ofertas`). `buscar_posts(consultas, familias,
    empresas_pais)` devuelve (formales, posts, estadísticas). Devuelve (vacantes, estadísticas solo con conteos, posts
    aptos).
    P-20.2: antes, las consultas «por región» que tocan (`consultas_region`), en su propia corrida
    (`buscar_posts(..., region=True)`: toma su parte fija del ritmo del día); las de cargo van después con lo que
    quede. Con consultas por región, las familias del filtro son las de todos los que van cortos para los posts (bajo
    min(meta, 10), aunque ya pasen del umbral del rescate): un post pagado que sirve a otro cargo no se tira; el panel
    lo asigna después con su regla de siempre (cargo, lugar, idioma, contacto). Quién hace gastar sigue siendo el
    umbral del rescate."""
    from buscador import contrato, entrega
    from panel.afinidad import tope_posts, umbrales_rescate
    elegidas, _ = entrega.elegir(vacantes, entregadas, hoy, cfg_entrega, iniciales=iniciales)
    deficit = _de_enfocados(entrega.deficit_por_perfil(elegidas, cfg_entrega["roles"], hoy))
    if not deficit:
        return vacantes, {"perfiles_con_deficit": 0, "omitida": "todos los perfiles llegan al mínimo"}, []
    por_id = {f["id"]: f for f in mapa}
    sin_local = sin_fuente_local(cfg_entrega["roles"], deficit)
    umbrales = umbrales_rescate(cfg_entrega["roles"])
    en_cero = {pid for pid, n in deficit.items() if n >= umbrales.get(pid, n + 1)}  # hoy no tiene ninguna
    prio = cobertura.prioridades()  # P-21.22: en la pasada enfocada, la gravedad del panel manda
    pedidos = sorted([((-prio.get(str(p["id"]), 0), p["id"] not in en_cero, p["id"] not in sin_local,
                        -deficit[p["id"]]), rol, p)
                      for rol in cfg_entrega["roles"] for p in rol.get("_perfiles") or [] if p["id"] in deficit],
                     key=lambda x: x[0])
    por_perfil, validas = [], set()
    for _, rol, perfil in pedidos:
        familia = por_id.get(next(iter(rol.get("familias") or []), None))  # en modo panel, un cargo = una familia
        if familia:
            validas.add(familia["id"])
            por_perfil.append((str(perfil["id"]), consultas_de_perfil(familia, perfil, hoy)))
    elegidas_por = {}
    if prio:
        consultas, elegidas_por = consultas_por_gravedad(por_perfil, prio, max_consultas)
    else:
        consultas = _intercalar([lista for _, lista in por_perfil])[:max_consultas]
    region = consultas_region(regiones, [p for _, _, p in pedidos])
    if region:
        # `_perfiles` son los clientes reales (la Comunidad va aparte y se queda en 5).
        cortos = _de_enfocados(entrega.deficit_por_perfil(elegidas, cfg_entrega["roles"], hoy,
                                                          umbral=lambda p: tope_posts(p.get("meta_diaria"))))
        validas |= {f for rol in cfg_entrega["roles"] for p in rol.get("_perfiles") or [] if p["id"] in cortos
                    for f in (rol.get("familias") or [])[:1] if f in por_id}
    empresas_pais = publicaciones_apify.paises_por_empresa(vacantes)
    formales, posts, partes, por_tipo, repetidos = [], [], [], {}, 0
    for tipo, lista in (("region", region), ("cargo", consultas)):
        if not lista:
            continue
        if partes and (partes[0].get("credito_agotado") or partes[0].get("clave_invalida")):
            break  # sin crédito o con la clave rechazada, la de cargo tampoco correría
        try:
            f, p, stats = buscar_posts(lista, validas, empresas_pais, **({"region": True} if tipo == "region" else {}))
        except Exception as e:  # noqa: BLE001 — con dos corridas, una que falla no tira lo ya pagado en la otra
            if not region:
                raise  # una sola corrida: como antes, el error lo anota quien llama
            f, p, stats = [], [], {"error": f"{type(e).__name__}: {e}"[:300]}
        # El mismo post (o ficha) traído por las dos corridas cuenta una vez.
        vistos = {x.get("id") for x in posts} | {x.get("id") for x in formales}
        claves = {vacante.clave_post(x) for x in posts} - {""}  # P-21.14: la misma vacante de dos reclutadoras
        nuevos_f = [x for x in f if x.get("id") not in vistos]
        nuevos_p = [x for x in p if x.get("id") not in vistos and vacante.clave_post(x) not in claves]
        repetidos += len(f) - len(nuevos_f) + len(p) - len(nuevos_p)
        nuevos_p = [x for x in nuevos_p if not contrato.entregable_post(x)]
        formales += nuevos_f
        posts += nuevos_p
        partes.append(stats)
        if tipo == "cargo" and elegidas_por and lista and not (stats.get("omitida") or stats.get("error")):
            # P-21.22: lo que se pidió por cada persona (consultas y su parte del crédito de esta corrida).
            usd = float(stats.get("usd_reservado") or 0)
            for pid, n in elegidas_por.items():
                cobertura.anotar_posts(pid, n, usd * n / len(lista))
        por_tipo[tipo] = {"consultas": 0 if stats.get("omitida") or stats.get("error") else
                          int(stats.get("consultas") or len(lista)),
                          "publicaciones": int(stats.get("publicaciones") or 0), "fichas_formales": len(nuevos_f),
                          "posts": len(nuevos_p)}
    if formales:
        vacantes = incorporar(vacantes, formales)
    if not partes:
        partes = [{"omitida": "sin consultas de posts (ningún cargo corto en el mapa)"}]
    stats = _juntar(partes)
    if repetidos:
        stats["posts"] = max(0, stats.get("posts", 0) - repetidos)  # los conteos de las corridas, sin repetidos
    if region and stats.get("error") and any(not s.get("error") and not s.get("omitida") for s in partes):
        # Una de las dos corridas trajo posts: lo de la otra es un aviso, no una avería de posts.
        stats["aviso"] = stats.get("aviso") or f"una corrida de posts falló: {stats.pop('error')}"[:300]
    return vacantes, {"perfiles_con_deficit": len(deficit), "perfiles_en_cero": len(en_cero),
                      "consultas": sum(t["consultas"] for t in por_tipo.values()) if region else len(consultas),
                      **({"por_tipo": por_tipo} if region else {}),
                      **{k: v for k, v in stats.items() if k in ("publicaciones", "fichas_formales", "posts", "descartadas",
                                                                  "ubicacion_deducida", "ubicacion_sin_confirmar", "completados",
                                                                  "detalle_elegibilidad",
                                                                  *CAMPOS_GASTO)}}, posts


# P-21.17 (decisión de Oscar, 30 nov: «traer todas las ofertas posibles, de una vez»): hasta el #235 ningún post se
# guardaba, así que las ofertas de las semanas anteriores que siguen abiertas nunca llegaron a nadie. Una sola vez
# (marca en el estado privado `trabajo/estado.json`), los posts publicados en la ventana de quien va bajo su meta (la
# mayor «antigüedad máxima de publicación» de esas personas, hasta `tope_dias` = 30) para sus términos, con una reserva
# aparte (`tope_usd`, 0,50) que no toca el ritmo del día.
RECUPERACION_POSTS = "posts_recuperacion"


class MarcaRecuperacion:
    """P-21.17: dónde queda que la recuperación ya se hizo. Siempre en `estado` (`trabajo/estado.json`, privado); con
    Supabase, además en `panel_ajustes` (`guardar`/`leer`), que se escribe en cuanto se reserva: si la corrida termina
    en avería, su `estado` va al grupo «fallida» que la siguiente no lee, y sin esta copia se volvería a pagar. Un fallo
    de Supabase deja un aviso y no tumba nada (queda la marca de `estado`)."""

    def __init__(self, estado, leer=None, guardar=None):
        self.estado, self._guardar = estado, guardar
        if not estado.get(RECUPERACION_POSTS) and leer:
            try:
                valor = leer()
            except Exception as e:  # noqa: BLE001
                from buscador import registro
                registro.aviso("refuerzo:recuperacion", e)
                valor = None
            if isinstance(valor, dict) and valor.get("fecha"):
                estado[RECUPERACION_POSTS] = valor

    @property
    def valor(self):
        return self.estado.get(RECUPERACION_POSTS)

    def anotar(self, valor):
        self.estado[RECUPERACION_POSTS] = valor
        if self._guardar:
            try:
                self._guardar(valor)
            except Exception as e:  # noqa: BLE001
                from buscador import registro
                registro.aviso("refuerzo:recuperacion", e)

    def ritmo_extra(self, hoy):
        """Lo que la recuperación reservó hoy: las corridas siguientes del mismo día lo suman a su ritmo, para que la
        reserva aparte no les quite el ritmo del día (0 si fue otro día o no se hizo)."""
        valor = self.valor or {}
        return float(valor.get("usd_reservado") or 0) if valor.get("fecha") == hoy else 0.0


def recuperacion_pendiente(marca, opciones):
    """La recuperación está configurada (`apify.posts_recuperacion`) y todavía no se hizo."""
    return float((opciones or {}).get("tope_usd") or 0) > 0 and not marca.valor


def dias_recuperacion(vacantes, entregadas, hoy, cfg_entrega, iniciales=None, tope=30):
    """La ventana de la recuperación: la mayor `antiguedad_dias` (`afinidad.ventana_post`) de quienes van bajo el umbral
    del rescate (los mismos que hacen gastar en posts), hasta `tope`. 0 si nadie va bajo."""
    from buscador import entrega
    from panel.afinidad import ventana_post
    elegidas, _ = entrega.elegir(vacantes, entregadas, hoy, cfg_entrega, iniciales=iniciales)
    deficit = _de_enfocados(entrega.deficit_por_perfil(elegidas, cfg_entrega["roles"], hoy))
    dias = [ventana_post(p) for rol in cfg_entrega["roles"] for p in rol.get("_perfiles") or [] if p.get("id") in deficit]
    return max(1, min(int(tope), max(dias))) if dias else 0


def recuperar_posts(marca, control, hoy, opciones, correr):
    """`correr(control_aparte)` hace la búsqueda de posts (`rescate_posts` con los `dias` de la recuperación) con el
    control de la reserva aparte y devuelve (vacantes, estadísticas, posts). La marca (`MarcaRecuperacion`) se anota en
    cuanto se reserva algo, antes de llamar a Apify (si la corrida falla después, no se vuelve a pagar), y otra vez al
    terminar con lo reservado; también si Apify dijo que no hay crédito. Si no se reservó nada (nadie va bajo, sin
    consultas o sin cupo en el mes), queda para la próxima corrida."""
    from buscador.apify import ReservaAparte

    def valor(usado):
        return {"fecha": hoy, "dias": int(opciones["dias"]), "usd_reservado": round(usado, 6)}
    aparte = ReservaAparte(control, opciones["tope_usd"], al_reservar=lambda usado: marca.anotar(valor(usado)))
    stats = {}
    try:
        with aparte:
            vacantes, stats, posts = correr(aparte)
    finally:
        if aparte.usado > 0 or stats.get("credito_agotado"):
            marca.anotar(valor(aparte.usado))
    return vacantes, dict(stats, dias=int(opciones["dias"]), tope_usd=float(opciones["tope_usd"]),
                          hecha=bool(marca.valor)), posts

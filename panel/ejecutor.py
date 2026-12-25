"""Adaptador del control privado al motor de captura existente, sin datos de clientes en reportes públicos."""
import argparse
from contextlib import contextmanager
from copy import deepcopy
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo


from buscador import bodega, cobertura, entrega, familias, paises, normalizar, publicar
from buscador import registro
from panel.afinidad import (AMPLIACIONES, MARCA_VENTANA_POST, MINIMO_POR_PERFIL, TOPE_POSTS_SIN_CONFIRMAR, edad_post,
                            tope_del_dia, evaluar, evaluar_ampliada, evaluar_post, ventana_post, post_ubicacion, tope_posts, umbrales_aviso, zonas_del_perfil)
from panel.acciones import CLAVE_PEDIDA, ENFOQUE_COMPLETO, ENFOQUE_FALTANTES, ENFOQUE_PEDIDO
from panel import contenido, gravedad as grav
from panel.modelos import Configuracion
from pydantic import ValidationError
from panel.repositorio import ErrorRepositorio, RepositorioSupabase, hoy, paginar, por_ids, recibidas_de
from panel.terminos import en_espanol, grado, hermanos_del_cargo


def validar_version(version):
    try:
        return Configuracion.model_validate(version["configuracion"]).validar_publicacion()
    except (ValidationError,ValueError,KeyError):
        raise RuntimeError("La configuración privada no es válida; revísala en el panel. No se muestran datos de clientes.") from None


MAX_PAISES_POR_FILA = 10  # contrato v40: países sueltos que se buscan por fila (las regiones cuentan como uno)


regiones_busqueda = paises.regiones_busqueda  # contrato v40 (P-20.2: vive en buscador/paises.py)


def _region_de(codigos):
    """(clave, región, países cubiertos) de la región que una fila abarca, o None."""
    for clave, r in regiones_busqueda().items():
        miembros = set(r.get("miembros") or [])
        dentro = set(codigos) & miembros
        if miembros and len(dentro) >= 6 and len(dentro) >= 0.6 * len(miembros):
            return clave, r, dentro
    return None


def _clave_ciudad(ciudad):
    return "CIUDAD_" + normalizar.texto(ciudad).replace(" ", "_").upper()


def lugares_perfil(p, nombres=None):
    """Lugares de búsqueda de un perfil. Contrato v40: salen de TODAS sus filas de «¿Dónde trabajaría?» (antes solo de
    donde vive y sus oficinas):
    - remoto en un país → «remoto en ese país»; híbrido o presencial → ese país y las ciudades de la fila;
    - una fila que abarca una región (Europa, LATAM…) → la región, más sus países principales que la fila incluye;
    - «remoto en LATAM» solo para quien vive en LATAM; «remoto en cualquier parte» para todo el que acepta remoto.
    Vale para cualquier país del mundo y cualquier cargo. Los países de fuera van por su nombre en inglés (v24)."""
    nombres = nombres or {x["codigo"]: x["nombre"] for x in paises.datos()["paises"]}
    nombres = {**{x["codigo"]: x["nombre_en"] for x in paises.mundo()["lista"]}, **nombres}
    latam = set(paises.datos()["latam"])
    lugares = {}
    for fila in p.filas:
        remoto = "remoto" in fila.modalidades
        oficina = bool({"hibrido", "presencial"} & set(fila.modalidades))
        codigos = [c for c in fila.paises if c in nombres]
        region = _region_de(codigos)
        sueltos = codigos
        if region:
            clave, r, dentro = region
            if remoto:
                lugares["REMOTO" if clave == "latam" else "REMOTO_REGION_" + clave.upper()] = \
                    {"location": r["linkedin"], "f_WT": "2"}
            if oficina:
                lugares["REGION_" + clave.upper()] = {"location": r["linkedin"]}
            principales = [c for c in r.get("principales", []) if c in dentro]
            sueltos = principales + [c for c in codigos if c not in dentro]
        for codigo in sueltos[:MAX_PAISES_POR_FILA]:
            if remoto:
                lugares["REMOTO_" + codigo] = {"location": nombres[codigo], "f_WT": "2"}
            if oficina:
                lugares[codigo] = {"location": nombres[codigo]}
        if oficina:
            for ciudad in fila.ciudades:
                lugares[_clave_ciudad(ciudad)] = {"location": ciudad}
    if "remoto" in p.modalidades:
        if p.vive_en in latam:
            lugares["REMOTO"] = {"location": "Latin America", "f_WT": "2"}
        lugares["REMOTO_MUNDO"] = {"location": "Worldwide", "f_WT": "2"}
    return lugares


def paises_de_lugares(lugares):
    """Códigos de país de unos lugares de búsqueda («REMOTO_AE» → AE, «US» → US); las regiones y ciudades no cuentan."""
    salida = []
    for clave in lugares:
        codigo = clave[7:] if clave.startswith("REMOTO_") else clave
        if len(codigo) == 2 and codigo.isalpha() and codigo.isupper() and codigo not in salida:
            salida.append(codigo)
    return salida


# Países con fuentes propias además de LinkedIn e Indeed (Computrabajo, Elempleo, Get on Board): fuera de ellos una
# persona depende solo de LinkedIn e Indeed y recibe el doble de turnos (contrato v40).
def _con_fuentes_propias():
    from buscador.fuentes import computrabajo, jobint, sitemaps_empleo
    return set(computrabajo.SITIOS) | set(jobint.SITIOS) | {"ES"} | {
        c for s in sitemaps_empleo.SITIOS.values() for c in s["sitemaps"]}


# Fuentes que buscan para cualquier país del mundo (contrato §9, v44); las demás de `fuentes_en` son locales (8.1).
FUENTES_GENERICAS = ("LinkedIn", "Portales de empresas", "Get on Board (remotas)")


def fuentes_en(pais):
    """Contrato v44 (decisión de Oscar: «cualquier persona, en cualquier país»): fuentes que buscan para alguien que
    vive en `pais`, con títulos en español si solo habla español. LinkedIn y los portales de empresas cubren todo el
    mundo; Get on Board aporta remotas abiertas a cualquier país (y a LATAM); Indeed, sus 62 países; las locales,
    donde existen. Sin IA: sale de las listas de cada fuente."""
    from buscador.fuentes import computrabajo, elempleo, indeed, infojobs, jobint, sitemaps_empleo, tecnoempleo
    salida = list(FUENTES_GENERICAS)
    if pais in indeed.PAISES:
        salida.append("Indeed")
    if pais in computrabajo.SITIOS:
        salida.append("Computrabajo")
    if pais in elempleo.PAISES:
        salida.append("Elempleo")
    if pais in infojobs.PAISES:
        salida.append("InfoJobs")
    if pais in tecnoempleo.PAISES:
        salida.append("Tecnoempleo")
    if pais in jobint.SITIOS:
        salida += [nombre for _, _, nombre in jobint.SITIOS[pais]]  # Bumeran (y ZonaJobs en AR), Laborum, Multitrabajos…
    salida += [nombre for nombre, s in sitemaps_empleo.SITIOS.items() if pais in s["sitemaps"]]
    return salida


def fuentes_locales(pais):
    """Decisión del 28 nov (8.1b), única definición para lo que ve el operador (tabla de huecos y «Cobertura limitada»
    de la fila de la persona): fuente local = toda fuente de `fuentes_en` que no sea LinkedIn, Portales de empresas ni
    Get on Board. Indeed cuenta como local. El reparto de turnos de v40 (`_con_fuentes_propias`) no cambia."""
    return [f for f in fuentes_en(pais) if f not in FUENTES_GENERICAS]


PESO_CORTO = 2
PESO_POCAS_FUENTES = 2
# Contrato v49: quien solo acepta avisos en español tiene unas 10 veces menos de dónde elegir (medido el 25 nov: 241 de
# 1.657 Product Manager con descripción estaban en español), así que recibe el doble de turnos de búsqueda.
PESO_SOLO_ESPANOL = 2


def persona_de_busqueda(p, rid, nombres=None, corto=False, gravedad=None, profundidad=None):
    """Contrato v40: {familia, perfil, lugares, peso} de una persona para repartir las búsquedas. Peso = meta del día,
    ×2 si quedó corta (`perfiles_cortos`, P-11.3b: bajo min(meta, 10); la Comunidad, bajo min(meta, 5)) o es nueva y ×2 si ninguno de sus países
    tiene fuentes propias. Sus lugares incluyen
    sus países, para casar también con Indeed y Computrabajo («CO», «CO:REMOTO»)."""
    lugares = lugares_perfil(p, nombres)
    codigos = paises_de_lugares(lugares) or [p.vive_en]
    peso = float(p.meta_diaria or 0)
    if corto:
        peso *= PESO_CORTO
    if not set(codigos) & _con_fuentes_propias():
        peso *= PESO_POCAS_FUENTES
    if set(p.idiomas) == {"es"}:
        peso *= PESO_SOLO_ESPANOL
    # P-21.26: `profundidad` (la gravedad del último día, en la Bodega) solo viaja como dato: reparte páginas y nombres de
    # más (`cobertura.gravedades`) sin cambiar el peso ni las vueltas.
    extra = {"gravedad": profundidad["gravedad"]} if profundidad else {}
    if gravedad:
        # P-21.22: en la pasada enfocada, el peso de turnos crece con la gravedad (x1,25 en 0; x0,55 con 7 de 10;
        # x0,25 en su umbral) y la persona tiene 1 a 3 vueltas (`gravedad.vueltas`): la más grave va primero y más hondo.
        peso *= grav.factor_peso(gravedad)
        extra = {"gravedad": gravedad["gravedad"], "prioridad": gravedad["prioridad"], "vueltas": gravedad["vueltas"]}
    # Lugares principales: donde vive (su primera fila) y las regiones de sus filas. Van primero cada día (17 nov: los
    # turnos de quien vive en Emiratos se iban en países sueltos de Europa y «remoto en Emiratos» nunca llegaba).
    primera = lugares_perfil(p.model_copy(update={"ubicaciones": p.filas[:1]}), nombres) if p.filas else {}
    principales = [k for k in lugares if (k in primera and k != "REMOTO_MUNDO") or k.startswith(("REMOTO_REGION_", "REGION_"))]
    return {"familia": rid, "perfil": str(p.id), "lugares": sorted(set(lugares) | set(codigos)), "peso": peso,
            "corto": bool(corto), "principales": principales, "idiomas": list(p.idiomas), **extra}


def consultas_espanol(cargo, raw, maximo=12):
    """Títulos en español que se buscan en los lugares de quien acepta avisos en español: los del cargo y sus nombres
    hermanos (`terminos.hermanos_del_cargo`: títulos en español de su familia del mapa y, para un cargo compuesto, los
    del glosario; contrato v50, se usan solos salvo los que el operador excluyó). Solo entra lo que después se
    reconoce al clasificar (v49): `grado` reconoce los mismos nombres, así que estos turnos no se pierden."""
    candidatos = [cargo.nombre, *raw["terminos_exactos"], *raw["terminos_similares"],
                  *[x for x, _ in hermanos_del_cargo({**raw, "nombre": cargo.nombre})]]  # `raw` puede venir sin nombre
    vistos, salida = set(), []
    for t in candidatos:
        clave = normalizar.texto(t)
        if clave and clave not in vistos and en_espanol(t):
            vistos.add(clave)
            salida.append(t)
    return salida[:maximo]


def objetivo_mundo(cfg):
    """Contrato v24: países (de cualquier parte) que necesitan los perfiles activos: residencia, mudanza, permiso
    legal y el país de sus ciudades cuando se reconoce. Y si algún perfil acepta horario de otras zonas."""
    salida = set()
    acepta = False
    for p in cfg.perfiles_activos():
        salida |= {p.vive_en, *p.paises_presenciales_extra, *p.puede_trabajar_en}
        for ciudad in p.ciudades:
            salida |= set(paises.alcance("", ciudad).get("paises_mundo") or [])
        acepta = acepta or bool(p.acepta_horario)
    return sorted(salida), acepta


def zonas_objetivo(cfg):
    """P-16.5: horas UTC de los perfiles activos que aceptan remoto (la zona del país donde viven, si los datos la
    tienen, y las que marcaron), para conservar las remotas con franja horaria que les servirían."""
    return sorted({h for p in cfg.perfiles_activos() if any("remoto" in f.modalidades for f in p.filas)
                   for h in zonas_del_perfil(p)})


# Contrato v47: «Buscar ahora» para quien falta es corta: minutos por fuente y segundos de los pasos después de buscar.
MINUTOS_FALTANTES = 12
SEGUNDOS_FALTANTES = {"verificacion": 240, "ubicacion": 150}
RESERVA_REFUERZO = 60  # contrato v48: segundos de la comprobación que la primera pasada deja al refuerzo y al rescate


def preparar(version, fecha, aprendidos=None, cortos=(), enfocar=None, huellas=None, gravedad=None, profundidad=None):
    """`cortos` (contrato v37): ids de perfiles que en la última búsqueda quedaron cortos (`perfiles_cortos`; o no
    recibieron nada, como los nuevos). Sus lugares van primero en cada fuente y sus avisos reciben ficha primero.
    `enfocar` (contrato v45/v47, «Buscar ahora» para quien falta): ids de los perfiles que hoy no llegan a su meta. Solo
    ellos tienen turnos de búsqueda y sus lugares van primero; lo ya buscado hoy no se repite y la búsqueda es corta
    (`MINUTOS_FALTANTES`). El mapa y los cargos son los de siempre: la clasificación y el lote del día no cambian.
    P-21.10: lo que se BUSCA sale solo de ellos. Un cargo sin ninguna persona enfocada queda `buscar: False` (clasifica
    pero ninguna fuente lo busca); en los demás, lugares, países y títulos en español salen solo de las enfocadas, y
    quien solo acepta español no tiene turnos con títulos en inglés (`cobertura.de_personas`).
    P-21.22: `gravedad` ({perfil: `gravedad.calcular`}), solo con `enfocar`: reparte turnos y vueltas por gravedad.
    P-21.26: `profundidad` ({perfil: `gravedad.calcular_noche`}, la Bodega) solo viaja en cada persona para repartir la
    PROFUNDIDAD (páginas y nombres de más, `cobertura.gravedades`); los turnos y pesos no cambian."""
    cfg = validar_version(version)
    profundidad = profundidad or {}
    gravedad = (gravedad or {}) if enfocar is not None else {}
    # Con `enfocar`, solo ellos van primero y piden 30 días (no los cortos de la última búsqueda que ya cumplen).
    enfocar = None if enfocar is None else {str(x) for x in enfocar}
    cortos = enfocar if enfocar is not None else {str(x) for x in cortos}
    primero, personas = {}, []
    aprendidos, huellas = aprendidos or {}, huellas or {}
    mapa, roles = [], []
    nombres = {**{p["codigo"]: p["nombre"] for p in paises.mundo()["lista"]},
               **{p["codigo"]: p["nombre"] for p in paises.datos()["paises"]}}
    comunidades = {c.id for c in cfg.clientes if c.comunidad}
    paises_activos = set()  # de TODOS los perfiles (la limpieza de la bodega no depende de a quién se enfoca)
    for c in cfg.cargos:
        perfiles = cfg.perfiles_activos(c.id) if c.activo else []
        comunidad = [p for p in perfiles if p.cliente_id in comunidades]
        # Contrato v21: un cargo sin cupo propio se busca igual si Comunidad tiene perfiles en él (recibe lo que sobra).
        if not perfiles or (not c.cupo and not comunidad):
            continue
        # Contrato v49: el mismo cargo «rellenado» que usan la asignación, el rescate y el panel (nombres sugeridos,
        # títulos aprendidos, huella de funciones y señales de otro oficio heredadas del mapa).
        raw = contenido.cargo_operativo(c.model_dump(mode="json"), aprendidos.get(str(c.id)), huellas.get(str(c.id)))
        # P-21.10: con `enfocar`, lugares, países e idiomas de búsqueda solo de las personas enfocadas.
        buscan = perfiles if enfocar is None else [p for p in perfiles if str(p.id) in enfocar]
        paises_activos |= {x for p in perfiles for x in p.paises_oficina} | {
            f for p in perfiles for fila in p.filas if "remoto" in fila.modalidades for f in fila.paises}
        lugares = {}
        for p in buscan:
            lugares.update(lugares_perfil(p, nombres))
        rid = "cargo:" + str(c.id)
        for p in perfiles:  # contrato v40: cada persona con sus lugares y su peso
            if enfocar is None or str(p.id) in enfocar:
                personas.append(persona_de_busqueda(p, rid, nombres, str(p.id) in cortos, gravedad.get(str(p.id)),
                                                    profundidad.get(str(p.id))))
        for p in perfiles:
            if str(p.id) in cortos:
                primero.setdefault(rid, set()).update(lugares_perfil(p, nombres))
                primero[rid].update(p.paises_oficina)
                primero[rid].update(x for fila in p.filas if "remoto" in fila.modalidades for x in fila.paises)
        # PR 1b: se buscan además los títulos en español del cargo en los lugares de quien acepta avisos en español.
        # Contrato v50: también para quien acepta español e inglés (antes solo para quien marcó solo español: 15 de
        # 112 búsquedas de LinkedIn y 6 de 72 de Indeed eran en español). El peso doble sigue siendo de solo español.
        acepta_es = [p for p in buscan if "es" in p.idiomas]
        consultas_es = consultas_espanol(c, raw) if acepta_es else []
        lugares_es = {}
        for p in acepta_es:
            lugares_es.update({k: v for k, v in lugares_perfil(p, nombres).items() if k != "REMOTO_MUNDO"})
        similares = raw["terminos_similares"]  # con los títulos aprobados desde «Coincide por funciones» (v25)
        mapa.append({"id": rid, "nombre": c.nombre, "consultas": [c.nombre, *raw["terminos_exactos"], *raw["terminos_similares"]],
            "exactos": raw["terminos_exactos"], "similares": similares, "cercanos": raw.get("terminos_cercanos", []),
            # v25: «Coincide por funciones» (otro título) solo con la huella que escribió el operador; la heredada y
            # la automática (v49) van en `_control_cargo` y solo sirven para comprobar los títulos que sí coinciden.
            "funciones": c.funciones,
            # Contrato v44/v50: los nombres hermanos en español clasifican los avisos (como en `grado`). No van en
            # `consultas`/`similares`, que rotan en todas las fuentes: se buscan aparte, en `consultas_es`.
            "similares_es": [x for x, _ in hermanos_del_cargo(raw)],
            "excluir": raw["terminos_excluidos"], "herramientas": [], "lugares": list(lugares.items()),
            "_control_cargo": raw,
            "consultas_es": consultas_es, "lugares_es": list(lugares_es.items()) if consultas_es else [],
            # Contrato v44/v50: países de quienes aceptan español (Indeed y Computrabajo buscan ahí con títulos en español).
            "paises_es": paises_de_lugares(lugares_es) if consultas_es else [],
            # Contrato v36: también el país donde vive quien acepta remoto (Indeed busca ahí; antes solo oficinas).
            "paises_objetivo": sorted({x for p in buscan for x in p.paises_oficina} |
                                      {f for p in buscan for fila in p.filas if "remoto" in fila.modalidades
                                       for f in fila.paises}),
            # Contrato v40: países donde se busca (Indeed, Computrabajo): los de sus lugares, no los 30 de «Europa».
            "paises_busqueda": sorted({x for p in buscan for x in paises_de_lugares(lugares_perfil(p, nombres))}),
            "solo_remoto": all(p.modalidades == ["remoto"] for p in perfiles),
            # P-21.10 («Buscar ahora» enfocado): ninguna fuente busca un cargo sin personas enfocadas (el idioma de
            # cada una lo aplica el reparto: `cobertura.de_personas`).
            **({"buscar": bool(buscan)} if enfocar is not None else {})})
        roles.append({"id": rid, "nombre": c.nombre, "familias": [rid], "cupo": c.cupo, "_cargo": raw,
                      "_perfiles": [p.model_dump(mode="json") for p in perfiles], "_hoy": fecha,
                      "_comunidad": [p.model_dump(mode="json") for p in comunidad]})
    configuracion = {"por_rol": 20, "roles": roles, "preferir_remotas": True, "max_por_empresa": 2,
                     # P-21.37: el lote del día no pasa de lo pedido (la suma de las metas, con la Comunidad); antes
                     # `sobrante_para_comunidad` llenaba hasta el techo manual (120) aunque nadie lo pidiera.
                     "dias_frescura": 30, "idiomas": ["es", "en"], "techo": cfg.total}
    motor = bodega.config()
    motor["paises_activos"] = sorted(paises_activos)
    # Contrato v27: la antigüedad del perfil solo ordena; la captura trae hasta el límite del sistema.
    from panel.afinidad import ANTIGUEDAD_SISTEMA
    motor["dias_maximos"] = ANTIGUEDAD_SISTEMA
    motor["control_dirigido"] = True
    motor["paises_objetivo_mundo"], motor["acepta_horario"] = objetivo_mundo(cfg)
    motor["zonas_objetivo"] = zonas_objetivo(cfg)
    motor["lugares_primero"] = {k: sorted(v) for k, v in primero.items()}
    motor["personas_busqueda"] = personas
    motor["presupuestos"].update(linkedin_busquedas=min(300, max(24, len(roles) * 24)),
        # Contrato v50: la búsqueda de cada noche repasa Indeed con varios nombres por combinación (`indeed_repaso` en
        # datos/config.yaml): más búsquedas. La de quien falta (v47) no repasa y conserva las 72 de antes.
        # P-21.26 (auditoría E-COB, 30 nov): de noche, Indeed, Computrabajo, Elempleo y Bumeran terminaban en < 7 de sus
        # 50 min por presupuestos heredados, no por tiempo (las fuentes corren en paralelo y la Bodega la marcan
        # LinkedIn y los portales de empresas). Ahora: Indeed hasta 1.000 búsquedas (usaba 2 de sus 10 min),
        # Computrabajo todas las combinaciones cada noche (~400 páginas), Elempleo ~90 páginas y Bumeran con 6 nombres
        # (12 en español). Sin alargar la Bodega; las pausas y los cortes por 429/403 de cada fuente no cambian.
        # «Buscar ahora» (`enfocar`, 12 min por fuente) conserva los de antes: allí manda el tiempo.
        indeed_busquedas=min(1000, max(24, len(roles) * 120)),
        getonbrd_busquedas=min(30, len(roles) * 4),
        computrabajo_busquedas=min(400, max(24, len(roles) * 45)),
        elempleo_busquedas=min(90, max(10, len(roles) * 10)),
        jobint_busquedas=min(480, max(40, len(roles) * 48)),  # v50: Bumeran y portales hermanos
        apify_busquedas=0,  # contrato v11: Apify solo para perfiles bajo el mínimo (rescate dirigido)
        empresas_por_probar=20, remotos_paginas=24)
    if enfocar is not None:
        # Contrato v47 (decisión de Oscar, 18 nov): corta y sin repetir lo ya buscado hoy; lo que importa es que les
        # lleguen vacantes. Presupuestos de siempre, con tope de tiempo, y una sola ronda de refuerzo.
        motor["faltantes"] = True
        motor["presupuestos"]["minutos_por_fuente"] = MINUTOS_FALTANTES
        # P-21.26: en 12 min por fuente manda el tiempo: los presupuestos de antes (sin el repaso de Indeed, v50).
        motor["presupuestos"].update(indeed_busquedas=min(72, max(6, len(roles) * 8)),
                                     computrabajo_busquedas=min(90, max(12, len(roles) * 12)),
                                     elempleo_busquedas=min(30, max(6, len(roles) * 3)),
                                     jobint_busquedas=min(240, max(20, len(roles) * 24)))
        # Contrato v48: el tope incluye el tiempo de ordenar las candidatas (antes se alargaba y tardó 19 min).
        motor.setdefault("verificacion_enlaces", {}).update(segundos_corrida=SEGUNDOS_FALTANTES["verificacion"],
                                                            contar_orden=True, reserva_segundos=RESERVA_REFUERZO)
        motor.setdefault("confirmar_ubicacion", {})["segundos"] = SEGUNDOS_FALTANTES["ubicacion"]
        motor.setdefault("refuerzo", {})["rondas"] = min(1, motor["refuerzo"].get("rondas", 1))
    return mapa, configuracion, motor


@contextmanager
def activar(version, fecha, aprendidos=None, cortos=(), enfocar=None, huellas=None, gravedad=None, profundidad=None):
    mapa, cfg, motor = preparar(version, fecha, aprendidos, cortos, enfocar, huellas, gravedad, profundidad)
    from buscador import contrato
    cobertura.configurar_primero(motor.get("lugares_primero"))
    cobertura.configurar_personas(motor.get("personas_busqueda"))
    cobertura.configurar_faltantes(motor.get("faltantes"))
    anterior_e, anterior_b, anterior_c = entrega._config_operativa, bodega._config_operativa, contrato._PANEL
    familias.configurar(mapa)
    entrega._config_operativa, bodega._config_operativa, contrato._PANEL = cfg, motor, True
    try:
        yield cfg
    finally:
        familias.configurar()
        cobertura.configurar_primero()
        cobertura.configurar_personas()
        cobertura.configurar_faltantes()
        entrega._config_operativa, bodega._config_operativa, contrato._PANEL = anterior_e, anterior_b, anterior_c


def perfiles_cortos(repo, version, fecha):
    """Contrato v37: perfiles activos que en la última búsqueda registrada (hoy o antes) quedaron cortos.
    Un perfil nuevo no tiene asignaciones y cuenta como corto. Si no se puede leer, ninguno (todo como antes).
    P-11.3b: corto = bajo `umbral_aviso` (min(meta, 10); la Comunidad, bajo min(meta, 5)), ya no bajo 5 para todos. Decide solo
    prioridades (doble turno, lugares primero y el orden de comprobación y relectura, `cobertura.sirve_a_corta` /
    `por_necesidad`), nunca qué se entrega."""
    try:
        cfg = validar_version(version)
        activos = [p for p in cfg.perfiles if p.activo]
        ids = [str(p.id) for p in activos]
        ultimas = [e for e in (repo.ejecuciones() or []) if str(e.get("fecha", "")) <= fecha]
        conteo = repo.conteo_asignaciones(ultimas[0]["id"], ids) if ultimas else Counter()
        umbrales = umbrales_aviso(cfg)
        return {str(p.id) for p in activos if conteo.get(str(p.id), 0) < umbrales[p.id]}
    except Exception as e:  # noqa: BLE001 — sin este dato la búsqueda reparte como siempre
        registro.aviso("ejecutor:cortos", e)
        return set()


LOTE_ARMADO = {"parcial", "completa"}


def faltan_hoy(repo, version, fecha, ejecuciones=None):
    """Contrato v45: [(perfil, recibidas hoy, meta)] de quienes hoy no llegan a su meta y todavía pueden recibir más, o
    None si hoy aún no hay una búsqueda que haya armado su lote (no hay fila, falló, o solo corrió la captura horaria).
    Contrato v49: puede recibir más todo el que está bajo su meta (reutilización y rescate completan hasta la meta).
    Comunidad no cuenta: recibe lo que sobra. Sin IA: cuenta las asignaciones del día."""
    de_hoy = [e for e in (ejecuciones if ejecuciones is not None else repo.ejecuciones()) or []
              if str(e.get("fecha", "")) == fecha]
    resumen = (de_hoy[0].get("resumen") or {}) if de_hoy else {}
    if not de_hoy or de_hoy[0].get("estado") not in LOTE_ARMADO or resumen.get("revision_del_lote") is None:
        return None
    cfg = validar_version(version)
    comunidades = {c.id for c in cfg.clientes if c.comunidad}
    eid = str(de_hoy[0]["id"])
    conteo = repo.asignaciones_por_perfil([eid])
    salida = []
    for p in cfg.perfiles_activos():
        n, meta = conteo.get((eid, str(p.id)), 0), int(p.meta_diaria or 0)
        if p.cliente_id in comunidades or n >= meta:
            continue
        # Contrato v49: reutilización y rescate completan hasta la meta, así que todo el que está bajo su meta puede
        # recibir más (antes, solo quien estaba bajo 5 o tenía cupo libre en su cargo).
        salida.append((p, n, meta))
    return salida


def bajo_meta_hoy(repo=None, fecha=None):
    """P-21.15: cuántos perfiles siguen hoy bajo su meta (`faltan_hoy`), para que la segunda pasada enfocada no corra
    si nadie lo está. None si no se sabe: no hay versión operativa o hoy aún no hay lote (entonces la Bodega busca como
    siempre). Solo lee Supabase; no cambia nada."""
    fecha = fecha or hoy()
    repo = repo or RepositorioSupabase()
    version = repo.operativa(fecha)
    if not version:
        return None
    faltan = faltan_hoy(repo, version, fecha)
    return None if faltan is None else len(faltan)


def iniciar(repo, version, fecha):
    """Fija una versión diaria y permite releer la misma ejecución al reintentar.
    Contrato v43: si la configuración se confirmó mientras la búsqueda corría, la fila del día pasa a la versión más
    nueva y anota la anterior (como SQL 019); antes la búsqueda se caía al final y se perdía todo lo encontrado."""
    e = repo.pedir("GET", "panel_ejecuciones", params={"fecha": "eq." + fecha, "limit": 1})
    if not e:
        e = repo.pedir("POST", "panel_ejecuciones", json={"fecha": fecha, "revision": version["revision"]},
                       params={"on_conflict": "fecha"}, headers={"Prefer":"resolution=ignore-duplicates"})  # repositorio aplica cabeceras comunes
        e = repo.pedir("GET", "panel_ejecuciones", params={"fecha": "eq." + fecha, "limit": 1})
    ejecucion = e[0]
    if ejecucion["revision"] < version["revision"]:
        resumen = dict(ejecucion.get("resumen") or {})
        resumen["revisiones_anteriores"] = [*(resumen.get("revisiones_anteriores") or []), ejecucion["revision"]]
        repo.pedir("PATCH", "panel_ejecuciones", params={"id": "eq." + ejecucion["id"]},
                   json={"revision": version["revision"], "resumen": resumen})
        ejecucion = {**ejecucion, "revision": version["revision"], "resumen": resumen}
    return ejecucion


def vigente(repo, version, fecha):
    """Contrato v43: la versión confirmada más nueva para hoy; si no se puede leer, la que ya se tiene."""
    try:
        nueva = repo.operativa(fecha) if hasattr(repo, "operativa") else None
    except Exception as e:  # noqa: BLE001 — sin la lectura se asigna con la versión con la que empezó la búsqueda
        registro.aviso("ejecutor:vigente", e)
        return version
    return nueva if nueva and nueva.get("revision", 0) > version.get("revision", 0) else version


def _embudo_por_nombre(reporte):
    """Embudo de la nocturna por nombre de cargo; las capturas horarias conservan el último guardado."""
    embudo = ((reporte or {}).get("entrega") or {}).get("embudo") or {}
    return {e["nombre"]: {k: v for k, v in e.items() if k != "nombre"} for e in embudo.values()
            if isinstance(e, dict) and "nombre" in e}


DIAS_REUTILIZAR = 14


class Completar:
    """Contrato v49 (decisión de Oscar): hasta dónde se completa a cada persona con vacantes de días anteriores y de toda
    la bodega. Hasta su meta diaria (mínimo 5); Comunidad sigue en el mínimo. Del mínimo a la meta, una vacante que hoy
    aún no usa nadie solo entra mientras lote + añadidas no pasen del techo (P-21.37: ya no es manual; es el límite
    técnico interno de 600) (los posts no: `anotar_post`, P-21.5). P-21.37: el objetivo es `tope_del_dia` (su meta).
    `ya_hoy` ({perfil: {vacantes}}): lo asignado en las pasadas anteriores de hoy (8:30, cada hora, «Buscar ahora»).
    Cuenta para la meta y para el techo: sin esto cada pasada volvía a completar desde cero (un perfil con meta 17
    quedaba con 17, 33, 49…)."""
    def __init__(self, cfg, estrictas, filas, lote, ya_hoy=None, solo=None, gravedad=None):
        comunidades = {c.id for c in cfg.clientes if c.comunidad}
        self.estrictas = estrictas
        # P-21.10: en «Buscar ahora», ids de las personas enfocadas; solo ellas se completan en esa pasada.
        self.solo = None if solo is None else {str(x) for x in solo}
        # P-21.22: en la pasada enfocada se completa primero a la más grave (el techo del día y la comprobación de
        # enlaces son compartidos: quien va primero los aprovecha). Sin gravedad, el orden de siempre.
        self.gravedad = gravedad or {}
        self.ya_hoy = ya_hoy or {}  # P-21.5: para el tope diario de posts «sin confirmar» entre pasadas
        # P-21.37: hasta su meta del día y ni una más (antes, nunca menos de 5 aunque la meta fuera menor).
        self.metas = {p.id: tope_del_dia(p.meta_diaria, p.cliente_id in comunidades) for p in cfg.perfiles}
        self.usadas = {f["vacante_id"] for f in filas} | set(lote)
        en_filas = {(f["perfil_id"], f["vacante_id"]) for f in filas}
        por_id = {str(p.id): p.id for p in cfg.perfiles}
        for perfil, vacantes in (ya_hoy or {}).items():
            antes = {v for v in vacantes if (perfil, v) not in en_filas}  # lo que esta pasada no vuelve a asignar
            if antes and perfil in por_id:
                estrictas[por_id[perfil]] = estrictas.get(por_id[perfil], 0) + len(antes)
            self.usadas |= antes
        self.libre = max(0, int(cfg.techo_diario or 0) - len(self.usadas))

    def objetivo(self, p):
        return self.metas.get(p.id, MINIMO_POR_PERFIL)

    def objetivo_posts(self, p):
        """P-20.2: hasta dónde completan los posts = min(su objetivo, `tope_posts`): la Comunidad, o si no se pudo leer
        lo de hoy, 5; si no, min(meta, `POSTS_HASTA`), nunca menos de 5."""
        return min(self.objetivo(p), tope_posts(p.meta_diaria))

    def falta(self, p):
        return max(0, self.objetivo(p) - self.estrictas.get(p.id, 0))

    def toca(self, p):
        return self.solo is None or str(p.id) in self.solo

    def bajos(self, cfg):
        return self.ordenar([(c, p) for c in cfg.cargos if c.activo for p in cfg.perfiles_activos(str(c.id))
                             if self.falta(p) and self.toca(p)])

    def ordenar(self, pares):
        """P-21.22: (cargo, perfil) de la más grave a la menos (orden estable); sin gravedad, igual."""
        if not self.gravedad:
            return pares
        return sorted(pares, key=lambda cp: grav.clave_orden(self.gravedad, cp[1].id))

    def cabe(self, p, vacante_id):
        return self.estrictas.get(p.id, 0) < MINIMO_POR_PERFIL or vacante_id in self.usadas or self.libre > 0

    def cabe_ampliada(self, p):
        """Decisión de Oscar (27 nov, sección 7.A): una vacante por ampliación (p. ej. una remota para quien pidió
        presencial) solo completa hasta el mínimo de 5, también al reutilizar y al rescatar; de 5 a la meta, solo entra
        lo que cumple el perfil tal cual."""
        return self.plazas_ampliadas(p) > 0

    def plazas_ampliadas(self, p):
        """Cuántas ampliadas caben todavía a esta persona hoy (7.A: solo hasta el mínimo de 5)."""
        return max(0, MINIMO_POR_PERFIL - self.estrictas.get(p.id, 0))

    def anotar(self, p, vacante_id):
        if vacante_id not in self.usadas:
            self.usadas.add(vacante_id)
            self.libre -= 1
        self.estrictas[p.id] = self.estrictas.get(p.id, 0) + 1

    def anotar_post(self, p):
        """P-21.5: un post cuenta para lo que tiene la persona hoy, pero no gasta techo."""
        self.estrictas[p.id] = self.estrictas.get(p.id, 0) + 1


def ajuste(repo, clave):
    """Un ajuste del panel ({} si no existe o no se puede leer: la búsqueda sigue igual sin él)."""
    try:
        return (repo.ajuste(clave, {}) or {}) if hasattr(repo, "ajuste") else {}
    except Exception as e:  # noqa: BLE001
        registro.aviso("ejecutor:ajuste:" + clave, e)
        return {}


def guardar_huellas(repo, version, vacantes):
    """Contrato v49: al final de la búsqueda del día (no en la captura de cada hora) calcula, de la bodega, la huella
    de funciones por idioma de los cargos activos sin huella propia y la guarda en `panel_ajustes.huellas_cargos`. La
    usa la búsqueda siguiente; solo ordena. Un fallo aquí nunca tumba la búsqueda: queda la huella anterior."""
    if not vacantes or not hasattr(repo, "guardar_ajuste"):
        return {}
    try:
        bodega.etapa("Calcular la huella de funciones de los cargos")
        cfg = validar_version(version)
        aprendidos = ajuste(repo, "titulos_aprendidos")
        cargos = [contenido.cargo_operativo(c.model_dump(mode="json"), aprendidos.get(str(c.id)))
                  for c in cfg.cargos if c.activo and not c.funciones]
        return repo.guardar_ajuste("huellas_cargos", contenido.huellas_automaticas(vacantes, cargos))
    except Exception as e:  # noqa: BLE001
        registro.aviso("ejecutor:huellas", e)
        return {}


def cargos_operativos(repo, cfg):
    """Contrato v49: {id: cargo operativo} con los títulos aprendidos (v25) y la huella calculada de noche."""
    aprendidos, huellas = ajuste(repo, "titulos_aprendidos"), ajuste(repo, "huellas_cargos")
    return {str(c.id): contenido.cargo_operativo(c.model_dump(mode="json"), aprendidos.get(str(c.id)),
                                                 huellas.get(str(c.id))) for c in cfg.cargos}


def leer_recibidas(repo, perfil_ids):
    """P-12.1: lo que cada persona ya recibió (`panel_asignaciones`, todo el historial), leído UNA vez por corrida.
    P-12.15: la usan el lote del día, los tres pasos que completan (reutilizar, rescatar y posts) y la bandeja «Por
    confirmar» (antes eran dos lecturas por corrida, y el lote no miraba ninguna). Trae una entrada por cada persona
    pedida, aunque no tenga historial. Si la lectura falla devuelve None con un aviso sin datos de clientes, y en esta
    pasada no se registra nada (P-12.15b; la siguiente vuelve a intentarlo): con un historial a medias podría repetirse
    una vacante."""
    try:
        return recibidas_de(repo.pedir, perfil_ids, tamano=500)
    except Exception as e:  # noqa: BLE001 — sin el historial completo no se completa a nadie (regla de no repetir)
        registro.aviso("ejecutor:recibidas", RuntimeError(
            f"{type(e).__name__}: no se pudo leer completo lo que ya recibió cada persona; en esta pasada no se "
            "registra nada (ni el lote ni lo que completa); la siguiente lo vuelve a intentar"))
        return None


def _ya_la_tuvo(row, recibidas, antes):
    """P-12.15: si la persona ya tuvo esta vacante del lote. Su propio id cuenta si lo recibió en otra ejecución (`antes`);
    el de una copia fusionada (`_ids_fusionados`) cuenta siempre, también hoy: sería la misma oferta dos veces."""
    otros = set((row.get("snapshot") or {}).get("_ids_fusionados") or ()) - {row["vacante_id"]}
    return row["vacante_id"] in antes or bool(otros & recibidas)


def _antes_de_esta_ejecucion(recibidas, ya_hoy):
    """P-12.15: {persona: lo que recibió en OTRAS ejecuciones}. Lo de las pasadas anteriores de hoy (`ya_hoy`) no es
    una repetición: la fila ya existe en esta ejecución, la base ignora la copia y sigue contando para la meta, el techo
    y Comunidad como siempre. Si `ya_hoy` no se pudo leer (None), todo lo recibido queda fuera: mejor no volver a
    registrar una copia de hoy que repetir una de otro día."""
    return {perfil: vacantes - set((ya_hoy or {}).get(perfil, ())) for perfil, vacantes in recibidas.items()}


def _vistas(recibidas, filas, bajos):
    """{persona: lo que ya recibió + lo asignado en esta corrida}. `recibidas` se leyó una sola vez; lo que asignaron
    los pasos anteriores de esta corrida está en `filas`. Una persona sin historial leído es un error: no se completa."""
    if any(str(p.id) not in recibidas for _, p in bajos):
        raise RuntimeError("Falta el historial de una persona: no se completa sin él")
    vistas = {perfil: set(vacantes) for perfil, vacantes in recibidas.items()}
    for f in filas:
        vistas.setdefault(f["perfil_id"], set()).add(f["vacante_id"])
    return vistas


TANDA_REUTILIZAR = 50  # vacantes por petición al traer la ficha completa (la dirección no crece)


def _previas_utiles(repo, fecha, desde, quienes):
    """P-12.4 (E-REN T4): las filas de `entregas_diarias` de los últimos días (antes de `fecha`) que alguno de
    `quienes` ([(cargo operativo, lo que ya vio)]) podría recibir al reutilizar, en el orden de siempre: las más
    recientes primero y, el mismo día, por vacante. Antes se bajaban 14 días de fichas completas (`select=*`, con la
    descripción) en cada corrida. Ahora: (1) se leen solo id, fecha y título (keyset); (2) se descartan las que el
    título no reconoce para ningún cargo de quien va corto o que todos ellos ya vieron (las mismas dos condiciones con
    que `_reutilizar` las saltaba, y lo visto solo crece durante la corrida, así que no cambia el resultado); (3) solo
    de las que quedan se trae la ficha, en tandas de 50 por id. Una ficha que no llega es un error: no se reutiliza con
    datos a medias."""
    ligeras = sorted((r for r in paginar(repo.pedir, "entregas_diarias", "vacante_id",
                                         {"delivery_date": f"gte.{desde}",
                                          "select": "vacante_id,delivery_date,titulo:snapshot->>titulo"})
                      if (r.get("delivery_date") or "") < fecha), key=lambda r: r["delivery_date"], reverse=True)
    utiles = [r["vacante_id"] for r in ligeras
              if any(r["vacante_id"] not in vistas and grado(r.get("titulo") or "", raw, cercanos=True)[0]
                     for raw, vistas in quienes)]
    fichas = {}
    for inicio in range(0, len(utiles), TANDA_REUTILIZAR):
        tanda = utiles[inicio:inicio + TANDA_REUTILIZAR]
        lote = repo.pedir("GET", "entregas_diarias", params={
            "delivery_date": f"gte.{desde}", "vacante_id": "in.(" + ",".join(tanda) + ")",
            "select": "vacante_id,delivery_date,match_grade,snapshot", "order": "vacante_id", "limit": len(tanda)})
        if not isinstance(lote, list):
            raise ErrorRepositorio("Lectura de fichas para reutilizar con una respuesta inesperada.")
        pedidas = set(tanda)
        fichas.update((r["vacante_id"], r) for r in lote if r.get("vacante_id") in pedidas)
        if any(i not in fichas for i in tanda):
            raise ErrorRepositorio("Lectura de fichas para reutilizar incompleta.")
    return [fichas[i] for i in utiles]


def _reutilizar(repo, cfg, fecha, completar, filas, fila, operativos, recibidas, vacantes=None, cache=None,
                comprobar=None, subir=None, maximo=None, segundos=None):
    """Contrato v11: a cada perfil que no llega a su objetivo (v49: su meta diaria; antes, el mínimo de 5) se le añaden
    vacantes elegidas en días anteriores (para otros clientes o por el cupo) que cumplen sus filtros —con las mismas
    ampliaciones— y que esa persona nunca recibió. No cambia la selección del día ni el cupo: solo la asignación por
    persona. Devuelve cuántas se añadieron.
    P-24.9: solo con enlace vigente, como el rescate (`_vigente_24h`, el plazo para compartir). Vale la comprobación más
    nueva que se conoce: la de la bodega de esta corrida (`vacantes`, la misma que sube al catálogo) o, si ya no está en
    ella, la de la ficha guardada. Primero se reparte lo vigente; lo no comprobado queda al final: si la persona sigue
    corta, se comprueban al momento (como el rescate, con `maximo`/`segundos`) las que siguen en la bodega, su
    comprobación se sube al catálogo y entran solo las que quedan vigentes. Antes se reutilizaba sin mirar el enlace y
    una vacante que no se podía compartir ocupaba un lugar de la meta."""
    from datetime import timezone
    bajos = completar.bajos(cfg)
    if not bajos:
        return 0
    desde = (datetime.fromisoformat(fecha) - timedelta(days=DIAS_REUTILIZAR)).date().isoformat()
    vistas_por_perfil = _vistas(recibidas, filas, bajos)
    enviadas = {}
    for b in por_ids(repo.pedir, "panel_borradores", "cliente_id", (str(p.cliente_id) for _, p in bajos),
                     "id,cliente_id,vacantes"):
        enviadas.setdefault(b["cliente_id"], set()).update(b.get("vacantes") or [])
    previas = _previas_utiles(repo, fecha, desde, [(operativos[str(c.id)], vistas_por_perfil[str(p.id)] |
                                                    enviadas.get(str(p.cliente_id), set())) for c, p in bajos])
    from buscador import contrato
    en_bodega = {v.get("id"): v for v in vacantes or () if v.get("id")}
    # Como el rescate: una que la bodega ya no entregaría (descartada, archivada…) no se reutiliza aunque abra.
    no_entregables = {i for i, v in en_bodega.items() if contrato.entregable(dict(v, verificacion=None), panel=True)}
    ahora = datetime.now(timezone.utc)

    def vigente(row):
        return _vigente_24h(en_bodega.get(row["vacante_id"]) or row["snapshot"], ahora)
    añadidas = 0
    vistas_de, al_final = {}, {}

    def asignar(cargo, p, vistas, row, match, extra):
        nonlocal añadidas
        vistas.add(row["vacante_id"])
        completar.anotar(p, row["vacante_id"])
        filas.append(fila(row, p, str(cargo.id), match["pruebas"], extra))
        añadidas += 1
    for cargo, p in bajos:
        raw = operativos[str(cargo.id)]
        vistas = vistas_de[str(p.id)] = vistas_por_perfil[str(p.id)] | enviadas.get(str(p.cliente_id), set())
        pendientes, apartadas = al_final[(cargo.id, p.id)] = [], set()
        for row in previas:
            if not completar.falta(p):
                break
            if row["vacante_id"] in vistas or not grado(row["snapshot"].get("titulo") or "", raw, cercanos=True)[0]:
                continue
            if row["vacante_id"] in no_entregables or row["vacante_id"] in apartadas:
                continue
            if _otro_oficio(row["snapshot"], raw):  # contrato v49: eso se pregunta en «Por confirmar»
                continue
            if not completar.cabe(p, row["vacante_id"]):
                continue
            match, extra = evaluar(row["snapshot"], p, fecha), [{"reutilizada": row["delivery_date"]}]
            if not match["compatible"]:
                nivel = next((n for n in AMPLIACIONES if evaluar_ampliada(row["snapshot"], p, fecha, n)["compatible"]), None)
                if not nivel or not completar.cabe_ampliada(p):
                    continue
                match, extra = evaluar_ampliada(row["snapshot"], p, fecha, nivel), [*extra, {"ampliacion": nivel}]
            if not vigente(row):
                if row["vacante_id"] in en_bodega:  # sin la bodega no hay ficha actual que comprobar ni subir
                    pendientes.append((row, match, extra))
                    apartadas.add(row["vacante_id"])
                continue
            asignar(cargo, p, vistas, row, match, extra)
    # Lo no comprobado, al final: las POR_PLAZA primeras por plaza que aún falta, por turnos (como el rescate).
    por_comprobar, ya = [], set()
    for i in range(max((completar.falta(p) * POR_PLAZA for _, p in bajos), default=0)):
        for cargo, p in bajos:
            lista = al_final[(cargo.id, p.id)][0]
            if i < completar.falta(p) * POR_PLAZA and i < len(lista) and lista[i][0]["vacante_id"] not in ya:
                ya.add(lista[i][0]["vacante_id"])
                # Una copia: la bodega de la corrida solo cambia si la comprobación llega al catálogo (si no, el
                # rescate la daría por vigente sin que el panel pueda compartirla).
                por_comprobar.append(deepcopy(en_bodega[lista[i][0]["vacante_id"]]))
    if not por_comprobar:
        return añadidas
    from buscador import catalogo, tiempos, verificar_enlaces
    try:
        verificar_enlaces.auditar(por_comprobar, {} if cache is None else cache,
                                  maximo=MAX_COMPROBAR_RESCATE if maximo is None else maximo,
                                  segundos=SEGUNDOS_RESCATE if segundos is None else segundos, comprobar_url=comprobar)
    except Exception as e:  # noqa: BLE001 — sin comprobar, simplemente no se reutilizan
        registro.aviso("ejecutor:reutilizar-comprobar", e)
        return añadidas
    ahora = datetime.now(timezone.utc)
    abiertas = [v for v in por_comprobar if _vigente_24h(v, ahora)]
    if not abiertas:
        return añadidas
    try:  # como el rescate: la comprobación nueva queda en el catálogo, de donde la leen el panel y WhatsApp
        from buscador import supabase
        (subir or supabase.subir_catalogo)([catalogo.fila(v, tiempos.ahora()) for v in abiertas])
    except Exception as e:  # noqa: BLE001 — sin subirla, el panel no la comparte: no se reutiliza
        registro.aviso("ejecutor:reutilizar-catalogo", e)
        return añadidas
    for v in abiertas:  # ya en el catálogo: la bodega de la corrida (y el rescate) la ven comprobada
        en_bodega[v["id"]]["verificacion"] = v["verificacion"]
    for cargo, p in bajos:
        vistas = vistas_de[str(p.id)]
        for row, match, extra in al_final[(cargo.id, p.id)][0]:
            if not completar.falta(p):
                break
            if row["vacante_id"] in vistas or not vigente(row) or not completar.cabe(p, row["vacante_id"]):
                continue
            if any("ampliacion" in e for e in extra) and not completar.cabe_ampliada(p):
                continue
            asignar(cargo, p, vistas, row, match, extra)
    return añadidas


# Contrato v36 (caso Danna, 17 nov): completar el mínimo con TODA la bodega, no solo con lo que entró a algún lote.
# Contrato v49: se completa hasta la meta (no solo hasta 5), así que hay más enlaces por comprobar: 200 en 5 min (antes
# 80 en 150 s). La pasada de cada hora sigue con 30 en 60 s.
MAX_COMPROBAR_RESCATE = 200  # enlaces que se comprueban al momento para estos perfiles (no usa Apify)
SEGUNDOS_RESCATE = 300
# P-15.1 (b): enlaces de «Por confirmar» que se comprueban al final de la búsqueda, con prioridad baja (después de la
# selección, el rescate y los posts). 29 nov: entran ~15 al día y 27 de 74 pendientes no tenían comprobación vigente.
# La captura de cada hora no los comprueba.
LIMITES_PENDIENTES = (40, 90)


def _vigente_24h(v, ahora):
    """True si la vacante tiene un enlace comprobado como vigente en las últimas 24 h (el plazo para compartir, v31)."""
    from buscador import tiempos
    for e in (v.get("verificacion") or {}).get("enlaces") or []:
        fecha = tiempos.instante(e.get("comprobada_en") or "")
        if e.get("estado") == "verificada" and fecha:
            edad = (ahora - datetime.fromisoformat(fecha.replace("Z", "+00:00"))).total_seconds()
            if 0 <= edad < 24 * 3600:
                return True
    return False


def _otro_oficio(v, cargo):
    return contenido.evidencia(v.get("titulo"), v.get("_descripcion"), cargo)["otro_oficio"]


POR_PLAZA = 3  # candidatas del rescate cuyo enlace se comprueba por cada plaza que falta


def _comprobables(lista, cupo_ampliadas):
    """7.E: las candidatas (ya ordenadas) cuyo enlace vale la pena comprobar: todas las que cumplen el perfil y solo
    las primeras `cupo_ampliadas` ampliadas."""
    salida = []
    for candidata in lista:
        *_, extra = candidata
        if extra:
            if not cupo_ampliadas:
                continue
            cupo_ampliadas -= 1
        salida.append(candidata)
    return salida


def _rescatar(repo, cfg, fecha, completar, filas, fila, vacantes, operativos, recibidas, cache=None, comprobar=None,
              subir=None, maximo=MAX_COMPROBAR_RESCATE, segundos=SEGUNDOS_RESCATE):
    """Contrato v36: a cada perfil que no llega a su objetivo (v49: su meta diaria) se le dan vacantes de toda la bodega de la noche que cumplen
    su ubicación e idioma (lo demás ordena, v27), con enlace comprobado en 24 h, que esa persona nunca recibió —aunque
    otro cliente sí— y con máximo 2 por empresa. Los enlaces que falten se comprueban aquí mismo (como mucho
    `MAX_COMPROBAR_RESCATE`) y su comprobación se guarda en el catálogo para poder compartirlas. No cuentan en el cupo ni
    van a `ofertas`: solo la asignación por persona, como las reutilizadas (v11)."""
    from datetime import timezone
    from buscador import catalogo, contrato, tiempos, verificar_enlaces
    bajos = completar.bajos(cfg)
    if not bajos or not vacantes:
        return 0
    ahora = datetime.now(timezone.utc)
    vistas = _vistas(recibidas, filas, bajos)
    utiles = [v for v in vacantes if v.get("tipo") != "post" and v.get("titulo")
              and not contrato.entregable(dict(v, verificacion=None), panel=True)]
    # 1) Candidatas de cada perfil, de mejor a peor (grado, lo que no cumple, más reciente).
    candidatas = {}
    for cargo, p in bajos:
        raw = operativos[str(cargo.id)]
        lista = []
        for v in utiles:
            if v["id"] in vistas.get(str(p.id), set()):
                continue
            afinidad, _ = grado(v["titulo"], raw, cercanos=True)
            if afinidad not in entrega.GRADOS:  # «funciones» nunca se entrega sola (v25)
                continue
            funciones = contenido.evidencia(v["titulo"], v.get("_descripcion"), raw)
            if funciones["otro_oficio"]:  # contrato v49: no se entrega sola; se pregunta en «Por confirmar»
                continue
            match, extra = evaluar(v, p, fecha), []
            if not match["compatible"]:
                nivel = next((n for n in AMPLIACIONES if evaluar_ampliada(v, p, fecha, n)["compatible"]), None)
                if not nivel:
                    continue
                match, extra = evaluar_ampliada(v, p, fecha, nivel), [{"ampliacion": nivel}]
            lista.append((entrega.GRADOS.index(afinidad) + len(match.get("incumple") or ()) + 2 * bool(extra)
                          + contenido.penalizacion(funciones),
                          -int((v.get("fecha_publicacion") or "0000-00-00").replace("-", "")[:8] or 0),
                          v, afinidad, match, extra))
        lista.sort(key=lambda x: x[:2])
        candidatas[(cargo.id, p.id)] = lista
    # 2) Comprobar al momento los enlaces de las que podrían entrar (las POR_PLAZA mejores por plaza que falta).
    # Contrato v49: por turnos y primero quien tiene menos candidatas (con pocas en español, cada enlace cuenta); antes
    # el presupuesto se iba en los primeros perfiles de la lista.
    # 7.E: una ampliada solo se comprueba si todavía puede entrar (7.A: completan hasta el mínimo de 5), y como mucho
    # POR_PLAZA por plaza de ampliada que queda. Antes se gastaba la comprobación en remotas para quien ya tenía 5.
    a_mirar = {(cargo.id, p.id): _comprobables(candidatas[(cargo.id, p.id)], completar.plazas_ampliadas(p) * POR_PLAZA)
               for cargo, p in bajos}
    por_comprobar, ya = [], set()
    # P-21.22: en la pasada enfocada, primero la más grave (y después quien tiene menos candidatas).
    turnos = sorted(bajos, key=lambda cp: (grav.clave_orden(completar.gravedad, cp[1].id),
                                           len(a_mirar[(cp[0].id, cp[1].id)])))
    for i in range(max((completar.falta(p) * POR_PLAZA for _, p in bajos), default=0)):
        for cargo, p in turnos:
            lista = a_mirar[(cargo.id, p.id)]
            if i >= completar.falta(p) * POR_PLAZA or i >= len(lista):
                continue
            v = lista[i][2]
            if v["id"] not in ya and not _vigente_24h(v, ahora):
                ya.add(v["id"])
                por_comprobar.append(v)
    comprobadas = []
    if por_comprobar:
        cache = {} if cache is None else cache
        try:
            verificar_enlaces.auditar(por_comprobar, cache, maximo=maximo, segundos=segundos, comprobar_url=comprobar)
            comprobadas = [v for v in por_comprobar if _vigente_24h(v, datetime.now(timezone.utc))]
        except Exception as e:  # noqa: BLE001 — sin comprobar, simplemente no se entregan
            registro.aviso("ejecutor:rescate", e)
    if comprobadas:
        try:  # la comprobación nueva queda en el catálogo: el panel y WhatsApp la leen de ahí
            from buscador import supabase
            (subir or supabase.subir_catalogo)([catalogo.fila(v, tiempos.ahora()) for v in comprobadas])
        except Exception as e:  # noqa: BLE001
            registro.aviso("ejecutor:rescate-catalogo", e)
    # 3) Asignar con enlace vigente, sin repetir a la persona y con máximo 2 por empresa.
    añadidas = 0
    ahora = datetime.now(timezone.utc)
    empresa_de = {v["id"]: normalizar.texto(v.get("empresa") or "") for v in vacantes}
    for cargo, p in bajos:
        empresas = Counter(empresa_de.get(f["vacante_id"], "") for f in filas if f["perfil_id"] == str(p.id))
        for _, _, v, afinidad, match, extra in candidatas[(cargo.id, p.id)]:
            if not completar.falta(p):
                break
            empresa = normalizar.texto(v.get("empresa") or "")
            if v["id"] in vistas.setdefault(str(p.id), set()) or empresas[empresa] >= 2 or not _vigente_24h(v, ahora):
                continue
            if not completar.cabe(p, v["id"]) or (extra and not completar.cabe_ampliada(p)):
                continue
            row = {"vacante_id": v["id"], "snapshot": v, "match_grade": entrega.GRADO_CONTRATO.get(afinidad, "close")}
            vistas[str(p.id)].add(v["id"])
            empresas[empresa] += 1
            completar.anotar(p, v["id"])
            filas.append(fila(row, p, str(cargo.id), match["pruebas"], [{"rescatada": "bodega"}, *extra]))
            añadidas += 1
    return añadidas


def _posts(repo, cfg, fecha, estrictas, filas, fila, operativos, recibidas, completar):
    """Contrato v11 (segunda parte): a cada perfil que sigue corto se le asignan posts de LinkedIn del cargo. Cumplen
    sus filtros (los datos que el post no dice se admiten como «sin dato», igual que una ampliación) y esa persona nunca
    los recibió. No cuentan en el cupo ni van a `ofertas`. P-20.2 (Oscar, 29 nov): completan hasta min(su meta,
    `POSTS_HASTA`) (antes, el mínimo de 5; `Completar.objetivo_posts`): la Comunidad, o si no se pudo leer lo de hoy,
    sigue en 5. P-21.5 (Oscar, 30 nov: «todo post apto para quien va corto se le asigna»): el techo del día ya no
    frena los posts (antes, de 5 en adelante solo entraba un post si cabía en el techo, y con el lote lleno quien
    llegaba a 5 no recibía ninguno más). El techo protege el gasto de buscar y comprobar; un post ya está pagado,
    no se comprueba ni ocupa cupo, y a cada persona la sigue limitando su tope (`objetivo_posts`) y el de «sin
    confirmar»."""
    from buscador import contrato, vacante as vacante_mod
    tope = completar.objetivo_posts
    bajos = completar.ordenar([(c, p) for c in cfg.cargos if c.activo for p in cfg.perfiles_activos(str(c.id))
                               if estrictas.get(p.id, 0) < tope(p) and completar.toca(p)])
    if not bajos:
        return 0
    # P-21.17 (antes P-21.2: los vistos en `DIAS_POSTS` días): cada persona recibe los posts publicados dentro de su
    # «antigüedad máxima de publicación» (`afinidad.ventana_post`, hasta 30 días); la marca `MARCA_VENTANA_POST` deja
    # su enlace «lista» para compartir mientras el post siga en esa ventana.
    ventanas = {p.id: ventana_post(p) for _, p in bajos}
    desde_consulta = (datetime.fromisoformat(fecha) - timedelta(days=max(ventanas.values()))).date().isoformat()
    posts = list(paginar(repo.pedir, "catalogo_vacantes", "id", {"status": "eq.active", "datos->>tipo": "eq.post",
                                                                 "observed_at": f"gte.{desde_consulta}",
                                                                 "select": "id,datos,description_full,observed_at"}))
    # Los más recientes primero, como antes pedía `order` (antes además se cortaba en 1.000 sin avisar). P-21.17: por la
    # fecha del post y después por cuándo se vio (la recuperación trae hoy posts de días anteriores).
    posts.sort(key=lambda r: (str((r.get("datos") or {}).get("fecha_publicacion") or "")[:10],
                              r.get("observed_at") or ""), reverse=True)
    candidatos = []
    for row in posts:
        datos = vacante_mod.reetiquetar(dict(row.get("datos") or {}, _descripcion=row.get("description_full") or ""),
                                        publicada=True)
        if datos.get("tipo") == "post" and not contrato.entregable_post(datos):
            candidatos.append({"vacante_id": row["id"], "snapshot": datos, "edad": edad_post(datos, fecha)})
    if not candidatos:
        return 0
    vistas_por_perfil = _vistas(recibidas, filas, bajos)
    añadidos = 0
    # Contrato v28: primero los posts con ubicación clara, después los deducidos y al final los sin confirmar.
    candidatos.sort(key=lambda row: ("", "deducida", "sin_confirmar").index(post_ubicacion(row["snapshot"])))
    for cargo, p in bajos:
        raw = operativos[str(cargo.id)]
        ventana = ventanas[p.id]
        vistas = vistas_por_perfil.setdefault(str(p.id), set())
        # P-20.7: posts que se admiten solo por lo que no dicen (país, modalidad, ciudad o idioma). P-21.5: el tope es
        # del día: cuentan también los que recibió en las pasadas anteriores de hoy (sin el techo, cada pasada daba 4 más).
        antes_hoy = set(completar.ya_hoy.get(str(p.id), ()))
        toleradas = sum(1 for row in candidatos if row["vacante_id"] in antes_hoy
                        and evaluar_post(row["snapshot"], p, fecha)["tolerada"])
        for row in candidatos:
            if estrictas.get(p.id, 0) >= tope(p):
                break
            if row["edad"] is None or not 0 <= row["edad"] <= ventana:  # P-21.17: fuera de su ventana
                continue
            afinidad, _ = grado(row["snapshot"]["titulo"], raw, cercanos=True)
            if row["vacante_id"] in vistas or not afinidad:
                continue
            marca = post_ubicacion(row["snapshot"])
            match, extra = evaluar_post(row["snapshot"], p, fecha), [{"tipo": "post"}]
            extra.append({MARCA_VENTANA_POST: ventana})  # P-21.17: vale para compartir mientras siga en su ventana
            if not match["compatible"] or (match["tolerada"] and toleradas >= TOPE_POSTS_SIN_CONFIRMAR):
                continue
            if marca:
                extra.append({"post_ubicacion": marca, "pista": row["snapshot"].get("ubicacion_deducida", "")})
            if match["faltan"]:  # P-20.7: lo que el post no dice (va «sin confirmar»)
                extra.append({"post_sin_dato": match["faltan"]})
            toleradas += match["tolerada"]
            vistas.add(row["vacante_id"])
            completar.anotar_post(p)  # suma a `estrictas`; P-21.5: no gasta techo
            filas.append(fila(dict(row, match_grade=entrega.GRADO_CONTRATO.get(afinidad, "close")), p, str(cargo.id),
                              match["pruebas"], extra))
            añadidos += 1
    return añadidos


def _sumar_busquedas(anteriores, nuevas):
    """«Búsquedas hoy» por persona y fuente: suma las pasadas del día (una segunda búsqueda o una captura horaria no
    borran lo que ya se buscó hoy)."""
    salida = {p: dict(f) for p, f in (anteriores or {}).items() if isinstance(f, dict)}
    for perfil, fuentes in (nuevas or {}).items():
        for fuente, n in (fuentes or {}).items():
            salida.setdefault(perfil, {})[fuente] = salida.get(perfil, {}).get(fuente, 0) + int(n or 0)
    return salida


def _informe_foco(cfg, enfocar, filas, ya_hoy, vacantes, nuevas, operativos, fecha, gravedad=None, esfuerzo=None):
    """P-21.10: por persona enfocada de «Buscar ahora», cuántas vacantes nuevas de esta pasada le sirven (su cargo y
    sus filtros: `grado` y `evaluar`), cuántas se le asignaron en esta pasada y cuántas tiene hoy, con su meta. Va solo
    al resumen privado de Supabase (lleva identificadores de perfiles); al registro público, solo las sumas.
    P-21.22: además su gravedad (y con qué se calculó) y el esfuerzo dedicado en esta pasada: páginas buscadas por
    fuente (`busquedas`), consultas de posts que fueron por ella y el crédito estimado de Apify de esas consultas
    (`esfuerzo` = {"busquedas": {perfil: {fuente: n}}, "posts": {perfil: {consultas, usd}}})."""
    gravedad, esfuerzo = gravedad or {}, esfuerzo or {}
    nuevas_v = [v for v in vacantes or [] if v.get("id") in (nuevas or set()) and v.get("tipo") != "post"
                and v.get("titulo")]
    ya_hoy = ya_hoy or {}
    perfiles = {}
    for p in cfg.perfiles_activos():
        pid = str(p.id)
        if pid not in enfocar:
            continue
        raw = operativos.get(str(p.cargo_id)) or {}
        sirven = sum(1 for v in nuevas_v if grado(v["titulo"], raw, cercanos=True)[0] in entrega.GRADOS
                     and evaluar(v, p, fecha)["compatible"])
        antes = set(ya_hoy.get(pid, ()))
        suyas = {f["vacante_id"] for f in filas if f["perfil_id"] == pid}
        perfiles[pid] = {"nuevas": sirven, "asignadas": len(suyas - antes), "hoy": len(suyas | antes),
                         "meta": int(p.meta_diaria or 0)}
        if pid in gravedad:
            g = gravedad[pid]
            posts = (esfuerzo.get("posts") or {}).get(pid) or {}
            perfiles[pid].update(
                gravedad=g["gravedad"], prioridad=g["prioridad"], recibidas_al_empezar=g["hoy"], umbral=g["umbral"],
                dias_en_cero=g["dias_en_cero"], dias_bajo=g["dias_bajo"], vueltas=g["vueltas"],
                busquedas=dict((esfuerzo.get("busquedas") or {}).get(pid) or {}),
                consultas_posts=int(posts.get("consultas") or 0), credito_usd=round(float(posts.get("usd") or 0), 4))
    otras = sum(1 for f in filas if f["perfil_id"] not in enfocar
                and f["vacante_id"] not in set(ya_hoy.get(f["perfil_id"], ())))
    return {"perfiles": perfiles, "otras_asignadas": otras}


def linea_foco(foco):
    """Sumas del informe de «Buscar ahora» para el registro público (sin identificadores)."""
    perfiles = list(foco["perfiles"].values())
    en_cero = sum(1 for x in perfiles if x.get("gravedad") == 1)
    return (f"Buscar ahora: {len(perfiles)} perfiles enfocados ({en_cero} en 0, primero); "
            f"{sum(x['nuevas'] for x in perfiles)} vacantes "
            f"nuevas les sirven; {sum(x['asignadas'] for x in perfiles)} asignadas a ellos en esta pasada; "
            f"{sum(x['hoy'] >= x['meta'] for x in perfiles)} ya llegan a su meta; "
            f"{foco['otras_asignadas']} asignadas a otros (solo Comunidad)")


def registrar(repo, version, fecha, reporte=None, reglas_info=None, vacantes=None, cache_enlaces=None,
              limites_rescate=(MAX_COMPROBAR_RESCATE, SEGUNDOS_RESCATE), revision_lote=None,
              limites_pendientes=LIMITES_PENDIENTES, enfocar=None, nuevas=None, gravedad=None, esperar_lote=False):
    """Reconstruible desde la selección confirmada, incluso tras perder el proceso anterior.
    Contrato v43: asigna con la versión confirmada más nueva (aunque la búsqueda empezara con otra); una vacante del
    lote llega también a perfiles de otros cargos que la aceptan; Comunidad recibe después de los clientes reales,
    prefiere lo que ellos no recibieron y se corta en su meta diaria.
    Devuelve lo que Apify aportó hoy (`medicion_apify.contar_asignacion`, solo conteos) o None (8.2).
    P-21.10: `enfocar` (ids, «Buscar ahora»): en esta pasada solo esas personas reciben algo nuevo (del lote, al
    reutilizar, al rescatar y en posts); quien ya cumple sigue recibiendo en las demás pasadas del día. La Comunidad
    sigue recibiendo lo que sobra del lote, como siempre. `nuevas` (ids de la bodega que trajo esta pasada) alimenta
    el informe por persona (`resumen.buscar_ahora`). P-21.22: `gravedad` ({perfil: `gravedad.calcular`}) ordena a
    quién se completa primero en la pasada enfocada. P-24.8: si intentó completar con posts, deja en `reporte`
    `posts_fallidos` (1 si la lectura de posts falló, 0 si no) para la salud de la Bodega (`publicar.anotar_salud`).
    P-24.9: `esperar_lote` (la captura horaria antes de `HORA_CAPTURA_SIN_LOTE`): si el día aún no tiene lote, no se
    completa a nadie (ni reutilización, ni rescate, ni posts, ni «Por confirmar»); reparte la Bodega. La ejecución queda
    «parcial» con `resumen.espera_lote: true`."""
    enfocar = None if enfocar is None else {str(x) for x in enfocar}
    gravedad = (gravedad or {}) if enfocar is not None else {}
    version = vigente(repo, version, fecha)
    ejecucion = iniciar(repo, version, fecha)
    cfg = validar_version(version)
    clientes = {str(c.id): c for c in cfg.clientes}
    umbrales = umbrales_aviso(cfg)  # P-11.3b: para `perfiles_bajo_minimo` del resumen

    def de_comunidad(p):
        return bool(getattr(clientes.get(str(p.cliente_id)), "comunidad", False))
    operativos = cargos_operativos(repo, cfg)
    cargos_json = {str(c.id): operativos[str(c.id)] for c in cfg.cargos if c.activo}
    # P-12.1: todo el lote del día (antes se cortaba en 500 sin avisar, con un techo de hasta 600).
    seleccionadas = list(paginar(repo.pedir, "entregas_diarias", "vacante_id",
                                 {"delivery_date": "eq." + fecha, "select": "*"}))
    filas, conteos, estrictas, ampliables = [], {}, {}, []
    ya_hoy = {}
    if hasattr(repo, "asignadas_de"):
        try:  # contrato v49: lo de las pasadas anteriores de hoy cuenta para la meta y el techo
            ya_hoy = repo.asignadas_de(ejecucion["id"])
        except Exception as e:  # noqa: BLE001 — sin el dato no se completa de más: solo hasta el mínimo de siempre
            registro.aviso("ejecutor:ya-hoy", e)
            ya_hoy = None
    # P-12.1 y P-12.15: una sola lectura de lo que ya recibió cada persona de los cargos activos. La usan el lote, los
    # pasos que completan y «Por confirmar». P-12.15b (lote estricto, Oscar 28 nov): si falla, en esta pasada NO se
    # registra nada (ni el lote, que no se podría filtrar, ni lo que completa, ni «Por confirmar»); la ejecución queda
    # «parcial» con `historial_sin_leer` y la pasada siguiente (cada hora, el Reloj o «Buscar ahora») lo vuelve a intentar.
    recibidas = leer_recibidas(repo, dict.fromkeys(str(p.id) for c in cfg.cargos if c.activo
                                                   for p in cfg.perfiles_activos(str(c.id))))
    antes = _antes_de_esta_ejecucion(recibidas, ya_hoy) if recibidas is not None else {}
    lote_ya_recibidas = 0
    def fila(row, p, cargo_id, pruebas, extra=()):
        # Contrato v49: el cargo operativo (el mismo con que se clasificó), la coincidencia del cargo que la RECIBE
        # (antes, en el cruce entre cargos y al reutilizar, quedaba la del cargo de origen) y lo que dicen sus funciones.
        c, v = operativos[cargo_id], row["snapshot"]
        afinidad, evidencia = grado(v["titulo"], c, cercanos=True)
        funciones = contenido.explicacion(contenido.evidencia(v["titulo"], v.get("_descripcion"), c))
        return {"ejecucion_id": ejecucion["id"], "cliente_id": str(p.cliente_id),
                "perfil_id": str(p.id), "cargo_id": cargo_id, "vacante_id": row["vacante_id"],
                "match_grade": entrega.GRADO_CONTRATO.get(afinidad) or row["match_grade"],
                "explicacion": [*pruebas, evidencia or {"regla": "similitud textual"}, funciones, *extra],
                "filtros": p.model_dump(mode="json"), "cargo_configuracion": c}
    comunidad, de_reales, del_lote = [], set(), []
    # P-21.37 (Oscar, 1 dic: «cada perfil recibe su meta, no más, por día»): en TODA pasada (antes solo en «Buscar
    # ahora», P-21.11) lo del lote no pasa la meta de la persona, contando las pasadas anteriores de hoy. Antes, fuera de
    # «Buscar ahora», cada vacante del lote de su cargo (y de otros cargos que la aceptan, v43) le llegaba sin tope: un
    # perfil de meta 10 en un cargo con más perfiles, o que recibía el cruce de otro cargo, quedaba con 27.
    hoy_de = {pid: set(v) for pid, v in (ya_hoy or {}).items()}

    def lleno(p, vacante_id):
        suyas = hoy_de.setdefault(str(p.id), set())
        if vacante_id in suyas:
            return False  # ya era suya hoy: se vuelve a registrar como siempre
        # Sin lo de hoy (ya_hoy None), `hoy_de` no conoce las pasadas anteriores; `estrictas` sí cuenta las que esta
        # pasada saltó por recibidas (`_ya_la_tuvo`), así que manda el mayor: de menos, nunca de más.
        tiene = len(suyas) if ya_hoy is not None else max(len(suyas), estrictas.get(p.id, 0))
        return tiene >= tope_del_dia(p.meta_diaria, sin_lo_de_hoy=ya_hoy is None)

    def tomar(p, vacante_id):
        hoy_de.setdefault(str(p.id), set()).add(vacante_id)
    for row in seleccionadas:
        if not row["role_id"].startswith("cargo:"):
            continue
        cargo_id = row["role_id"].split(":", 1)[1]
        conteos[cargo_id] = conteos.get(cargo_id, 0) + 1
        if recibidas is None:
            continue  # P-12.15b: sin saber qué recibió cada persona, nada del lote se asigna en esta pasada
        candidatos = [(p, cargo_id) for p in cfg.perfiles_activos(cargo_id)] if cargo_id in cargos_json else []
        # Contrato v43: si la vacante también es del otro cargo (exacto o similar; nunca solo «cercano»), llega a sus
        # perfiles sin ocupar su cupo.
        # Contrato v49: y solo si sus funciones respaldan también ese otro cargo (sin evidencia no cruza).
        for otro, cargo in cargos_json.items():
            if otro != cargo_id and grado(row["snapshot"].get("titulo", ""), cargo)[0] and not contenido.penalizacion(
                    contenido.evidencia(row["snapshot"].get("titulo"), row["snapshot"].get("_descripcion"), cargo)):
                candidatos += [(p, otro) for p in cfg.perfiles_activos(otro)]
        for p, cid in candidatos:
            if enfocar is not None and str(p.id) not in enfocar and not de_comunidad(p):
                continue  # P-21.10: en «Buscar ahora», nada nuevo para quien ya cumple
            match = evaluar(row["snapshot"], p, fecha)
            # P-12.15: nunca otra vez a quien ya la recibió en otra ejecución (rescate, posts, «Sirve», otro día). Se
            # cuenta solo si se le habría ofrecido (la cumple o es ampliable para ella).
            if recibidas is not None and _ya_la_tuvo(row, recibidas.get(str(p.id), set()), antes.get(str(p.id), set())):
                lote_ya_recibidas += bool(match["compatible"] or (
                    cid == cargo_id and row["snapshot"].get("_ampliacion") in AMPLIACIONES))
                if ya_hoy is None and match["compatible"]:
                    # Sin lo de hoy, pudo ser de una pasada anterior de hoy: cuenta para su meta como antes (se
                    # completa de menos, nunca de más).
                    estrictas[p.id] = estrictas.get(p.id, 0) + 1
                continue
            if match["compatible"]:
                if de_comunidad(p):  # después de los clientes reales (abajo)
                    comunidad.append((row, p, cid, match["pruebas"]))
                    continue
                del_lote.append((row, p, cid, match["pruebas"]))
            elif cid == cargo_id and row["snapshot"].get("_ampliacion") in AMPLIACIONES:
                ampliables.append((row, p, cargo_id))
    # P-21.37: con el tope del día, primero lo que ya era suyo hoy (se vuelve a registrar), después lo de su propio
    # cargo y al final lo que le llega del cruce con otro cargo; dentro de cada grupo, la coincidencia más fuerte.
    grados = list(entrega.GRADO_CONTRATO.values())
    del_lote.sort(key=lambda x: (x[0]["vacante_id"] not in hoy_de.get(str(x[1].id), ()),
                                 x[2] != x[0]["role_id"].split(":", 1)[1],
                                 grados.index(x[0]["match_grade"]) if x[0].get("match_grade") in grados else len(grados)))
    for row, p, cid, pruebas in del_lote:
        if lleno(p, row["vacante_id"]):
            continue
        estrictas[p.id] = estrictas.get(p.id, 0) + 1
        filas.append(fila(row, p, cid, pruebas))
        de_reales.add(row["vacante_id"])
        tomar(p, row["vacante_id"])
    # Contrato v43 (decisión de Oscar): Comunidad hasta su meta, primero con lo que no recibió ningún cliente real.
    # P-21.37: su meta del DÍA (antes se contaba solo esta pasada: cada pasada le volvía a dar su meta).
    comunidad.sort(key=lambda x: x[0]["vacante_id"] in de_reales)
    for row, p, cid, pruebas in comunidad:
        if lleno(p, row["vacante_id"]):
            continue
        estrictas[p.id] = estrictas.get(p.id, 0) + 1
        filas.append(fila(row, p, cid, pruebas))
        tomar(p, row["vacante_id"])

    def con_hoy(p):
        """Lo que la persona ya tiene hoy: esta pasada más las anteriores (sin contar dos veces una vacante)."""
        return len(set((ya_hoy or {}).get(str(p.id), ())) | {f["vacante_id"] for f in filas if f["perfil_id"] == str(p.id)})
    # Contrato v9: lo ampliado solo se asigna a perfiles que no llegaron al mínimo con vacantes que cumplen todo.
    # 7.A (27 nov): contando también lo que recibió en las pasadas anteriores de hoy; antes la pasada de las 8:30 o
    # «Buscar ahora» podía darle una ampliada más a quien ya tenía 5. Una que ya recibió hoy se vuelve a registrar.
    for row, p, cargo_id in ampliables:
        nivel = row["snapshot"]["_ampliacion"]
        if estrictas.get(p.id, 0) >= MINIMO_POR_PERFIL or (de_comunidad(p) and estrictas.get(p.id, 0) >= (p.meta_diaria or 0)):
            continue
        if row["vacante_id"] not in set((ya_hoy or {}).get(str(p.id), ())) and con_hoy(p) >= MINIMO_POR_PERFIL:
            continue
        if lleno(p, row["vacante_id"]):  # P-21.37: una meta menor que 5 también es su tope
            continue
        match = evaluar_ampliada(row["snapshot"], p, fecha, nivel)
        if match["compatible"]:
            estrictas[p.id] = estrictas.get(p.id, 0) + 1
            filas.append(fila(row, p, cargo_id, match["pruebas"], [{"ampliacion": nivel}]))
            tomar(p, row["vacante_id"])
    reutilizadas = posts = rescatadas = 0
    # P-24.9: a medianoche el día nuevo no tiene lote y todos «van cortos»: la captura los llenaba con días anteriores.
    # Sin lote = sin filas de hoy y sin búsqueda del día registrada (una Bodega con lote vacío ya repartió).
    espera = esperar_lote and not seleccionadas and (ejecucion.get("resumen") or {}).get("revision_del_lote") is None
    completar = Completar(cfg, estrictas, filas, [r["vacante_id"] for r in seleccionadas], ya_hoy, solo=enfocar,
                          gravedad=gravedad)
    if ya_hoy is None:  # sin lo de hoy, solo hasta min(meta, 5): se completa de menos, nunca de más
        completar.metas = {p.id: tope_del_dia(p.meta_diaria, sin_lo_de_hoy=True) for p in cfg.perfiles}
    if recibidas is not None and not espera:
        try:
            reutilizadas = _reutilizar(repo, cfg, fecha, completar, filas, fila, operativos, recibidas,
                                       vacantes=vacantes, cache=cache_enlaces, maximo=limites_rescate[0],
                                       segundos=limites_rescate[1])
        except Exception as e:  # noqa: BLE001 — completar con días anteriores nunca impide registrar lo del día
            registro.aviso("ejecutor:329", e)
        if vacantes:
            bodega.etapa("Completar a quien va corto con toda la bodega")
            try:
                rescatadas = _rescatar(repo, cfg, fecha, completar, filas, fila, vacantes, operativos, recibidas,
                                       cache=cache_enlaces, maximo=limites_rescate[0], segundos=limites_rescate[1])
            except Exception as e:  # noqa: BLE001 — completar nunca impide registrar lo del día
                registro.aviso("ejecutor:rescate-general", e)
        bodega.etapa(f"Asignadas {len(filas)}; completar con posts a quien va corto")
        posts_fallidos = 0
        try:
            posts = _posts(repo, cfg, fecha, estrictas, filas, fila, operativos, recibidas, completar)
        except Exception as e:  # noqa: BLE001 — los posts son el último recurso; nunca impiden registrar lo del día
            # P-24.8: con el código del fallo («HTTP 500 57014», sin datos) para saber la causa en el registro.
            codigo = e.codigo if isinstance(e, ErrorRepositorio) else ""
            registro.aviso(f"ejecutor:334 {codigo}".strip(), e)
            posts_fallidos = 1
        if isinstance(reporte, dict):
            # P-24.8: cifra para la salud de la Bodega (`publicar.anotar_salud`); el Vigía avisa con 2 días seguidos.
            reporte["posts_fallidos"] = posts_fallidos
    aporte_apify = None
    try:  # 8.2: qué aportó Apify a lo asignado hoy (solo conteos; nunca perfiles ni vacantes)
        from buscador import medicion_apify
        por_id = {v.get("id"): v for v in vacantes or []}
        aporte_apify = medicion_apify.contar_asignacion(
            filas, {r["vacante_id"]: r["snapshot"] for r in seleccionadas}, cfg.perfiles_activos(), de_comunidad,
            MINIMO_POR_PERFIL, ya_hoy, por_id.get)
    except Exception as e:  # noqa: BLE001 — la medición es una ayuda; nunca impide registrar lo del día
        registro.aviso("ejecutor:medicion-apify", e)
    for inicio in range(0, len(filas), 250):
        repo.pedir("POST", "panel_asignaciones", params={"on_conflict": "ejecucion_id,perfil_id,vacante_id"},
                    json=filas[inicio:inicio + 250], headers={"Prefer":"resolution=ignore-duplicates"})
    por_confirmar = {}
    if hasattr(repo, "candidatas_por_confirmar") and recibidas is not None and not espera:
        try:  # contrato v16: bandeja «Por confirmar» (y lo que las reglas del operador ya resuelven solas)
            from panel import revision
            bodega.etapa("Preparar la bandeja «Por confirmar»")
            comprobacion = {}
            try:  # P-15.1 (b): sus enlaces, con prioridad baja; «cerrada» la descarta y «abierta» la deja aceptarse sola
                comprobacion = revision.comprobar_pendientes(repo, {} if cache_enlaces is None else cache_enlaces,
                                                             *limites_pendientes)
            except Exception as e:  # noqa: BLE001 — sin comprobar, simplemente siguen pendientes
                registro.aviso("ejecutor:comprobar-pendientes", e)
            por_confirmar = {**revision.preparar_cola(repo, cfg, fecha, estrictas, filas, recibidas=recibidas),
                             **comprobacion}
        except Exception:  # noqa: BLE001 — la bandeja es una ayuda; nunca impide registrar lo del día
            por_confirmar = {}
    foco = None
    if enfocar is not None:
        try:  # P-21.10: informe por persona de «Buscar ahora» (privado) y sus sumas en el registro
            foco = _informe_foco(cfg, enfocar, filas, ya_hoy, vacantes, nuevas, operativos, fecha, gravedad,
                                 {"busquedas": (reporte or {}).get("busquedas_por_perfil"),
                                  "posts": (reporte or {}).get("posts_por_perfil")})
            bodega.etapa(linea_foco(foco))
        except Exception as e:  # noqa: BLE001 — el informe es una ayuda; nunca impide registrar lo del día
            registro.aviso("ejecutor:informe-foco", e)
    faltantes = {c.nombre: max(0, c.cupo - conteos.get(str(c.id), 0)) for c in cfg.cargos if c.activo}
    from buscador.validacion import errores_catalogo, problemas
    # Contrato v52: una corrida CORTA ya no falla en GitHub, pero aquí sigue siendo «parcial» (averías + cortes).
    confirmado = reporte is None or not (errores_catalogo(reporte) if reporte.get("modo") == "incremental" else problemas(reporte))
    if recibidas is None and ejecucion.get("estado") in ("parcial", "completa") and ejecucion.get("resumen"):
        # P-12.15b: una pasada posterior que no registró nada no pisa el estado ni las cifras que dejó la anterior
        # (siguen siendo lo asignado hoy); solo anota que esta no pudo leer el historial y suma sus búsquedas.
        busquedas = _sumar_busquedas(ejecucion["resumen"].get("busquedas_por_perfil"),
                                     (reporte or {}).get("busquedas_por_perfil"))
        repo.pedir("PATCH", "panel_ejecuciones", params={"id": "eq." + ejecucion["id"]},
                   json={"resumen": {**ejecucion["resumen"], "historial_sin_leer": True,
                                     **({"busquedas_por_perfil": busquedas} if busquedas else {})},
                         "terminada_en": datetime.now().astimezone().isoformat()})
        return aporte_apify
    repo.pedir("PATCH", "panel_ejecuciones", params={"id": "eq." + ejecucion["id"]},
        json={"estado": "parcial" if any(faltantes.values()) or not confirmado or recibidas is None else "completa",
              "resumen": {"vacantes": sum(conteos.values()), "meta": cfg.total,
                          # Contrato v43: cifras que no se contradicen en el Resumen.
                          "vacantes_vigentes": sum(n for c, n in conteos.items() if c in cargos_json),
                          "vacantes_anteriores": sum(n for c, n in conteos.items() if c not in cargos_json),
                          "asignaciones_comunidad": sum(1 for f in filas if getattr(clientes.get(f["cliente_id"]), "comunidad", False)),
                          "revision_del_lote": revision_lote if revision_lote is not None else
                                               (ejecucion.get("resumen") or {}).get("revision_del_lote"),
                          **({"revisiones_anteriores": (ejecucion.get("resumen") or {})["revisiones_anteriores"]}
                             if (ejecucion.get("resumen") or {}).get("revisiones_anteriores") else {}),
                          "metas": cfg.metas(), "faltantes": faltantes,
                          "asignaciones": len(filas),
                          "ampliadas": sum(any(isinstance(e, dict) and e.get("ampliacion") for e in f["explicacion"]) for f in filas),
                          "reutilizadas": reutilizadas, "rescatadas": rescatadas, "posts": posts, **por_confirmar,
                          "lote_ya_recibidas": lote_ya_recibidas,  # P-12.15: repeticiones del lote evitadas
                          **({"historial_sin_leer": True} if recibidas is None else {}),  # P-12.15b
                          **({"espera_lote": True} if espera else {}),  # P-24.9
                          **({"apify": aporte_apify} if aporte_apify else {}),
                          **({"busquedas_por_perfil": b} if (b := _sumar_busquedas(
                              (ejecucion.get("resumen") or {}).get("busquedas_por_perfil"),
                              (reporte or {}).get("busquedas_por_perfil"))) else {}),
                          **({"reglas": reglas_info} if reglas_info else {}),
                          # P-21.10: el último «Buscar ahora» del día (se conserva en las pasadas siguientes).
                          **({"buscar_ahora": f} if (f := foco or (ejecucion.get("resumen") or {}).get("buscar_ahora"))
                             else {}),
                          # P-11.3: aviso al operador con la meta (`cobertura.aviso_bajo`), no con el rescate. P-11.3b:
                          # min(meta, aviso_bajo) por persona (quien tiene meta propia baja cuenta al llegar a ella; la
                          # Comunidad, bajo 5).
                          "perfiles_bajo_minimo": sum(1 for c in cfg.cargos if c.activo for p in cfg.perfiles_activos(str(c.id))
                                                      if estrictas.get(p.id, 0) < umbrales[p.id]),
                          **({"embudo": embudo} if (embudo := _embudo_por_nombre(reporte) or
                                                    (ejecucion.get("resumen") or {}).get("embudo")) else {})},
              "terminada_en": datetime.now().astimezone().isoformat()})
    return aporte_apify


# P-24.9 (24 dic): antes de esta hora de Bogotá, una captura horaria sin lote del día no reparte: la Bodega (6:30, con
# respaldos 7:15 y 7:50) arma el lote y reparte primero. Desde esta hora, si la Bodega aún no corrió, la captura completa
# como siempre (antes de los mensajes de las 10:15), para no dejar a nadie sin nada.
HORA_CAPTURA_SIN_LOTE = 9


def hora_bogota():
    return datetime.now(ZoneInfo("America/Bogota")).hour


def correr(salida, modo="diario", prueba=False, repo=None, enfoque=ENFOQUE_COMPLETO):
    """`enfoque` (contrato v45): «faltantes» = «Buscar ahora» cuando la búsqueda de hoy ya corrió y hay perfiles bajo su
    meta: se busca solo para ellos, corto y sin repetir lo ya buscado hoy (v47). Si hoy aún no hay búsqueda, se hace la
    completa.
    «pedido» (contrato v49) = «Buscar ahora» desde el detalle de un cliente: los perfiles los guardó el panel en
    `panel_ajustes` (CLAVE_PEDIDA, con su fecha), nunca en las entradas del flujo. Si hoy ya hay lote, se busca solo
    para ellos (como «faltantes»); si no, la completa del día con ellos primero. Un pedido de otro día, vacío o ilegible
    hace la búsqueda de siempre. Se usa una sola vez: al leerlo, se vacía."""
    fecha = hoy()
    if prueba:
        return bodega.correr(salida, modo=modo, prueba=True)
    repo = repo or RepositorioSupabase()
    version = repo.operativa(fecha)
    if not version:
        return bodega.correr(salida, modo=modo)
    enfocar = None
    if enfoque == ENFOQUE_FALTANTES and modo == "diario":
        try:
            faltan = faltan_hoy(repo, version, fecha)
            enfocar = None if faltan is None else {str(p.id) for p, _, _ in faltan}
        except Exception as e:  # noqa: BLE001 — sin el dato, la búsqueda completa de siempre
            registro.aviso("ejecutor:faltantes", e)
        if enfocar is not None and not enfocar:
            # El panel no lo lanza si todos cumplen; si cambió mientras tanto, se hace la búsqueda de siempre (el
            # flujo publica y comprueba salud.json: una salida temprana lo dejaría sin reporte).
            bodega.etapa("Todos los perfiles llegan hoy a su meta: búsqueda normal del día")
            enfocar = None
        if enfocar:
            bodega.etapa(f"Buscar solo para {len(enfocar)} perfiles bajo su meta, sin repetir lo de hoy (v47)")
    primero = set()  # contrato v49: perfiles pedidos que van primero en la búsqueda completa del día
    if enfoque == ENFOQUE_PEDIDO and modo == "diario" and hasattr(repo, "ajuste"):
        pedidos = set()
        try:
            pedida = repo.ajuste(CLAVE_PEDIDA, {}) or {}
            if isinstance(pedida, dict) and pedida.get("fecha") == fecha:
                activos = {str(p.id) for p in validar_version(version).perfiles_activos()}
                pedidos = {str(x) for x in pedida.get("perfiles") or [] if isinstance(x, str)} & activos
            if pedida:
                repo.guardar_ajuste(CLAVE_PEDIDA, {})  # se usa una sola vez
            if pedidos:
                faltan = faltan_hoy(repo, version, fecha)
                if faltan is None:
                    primero = pedidos
                    bodega.etapa(f"Búsqueda completa del día, con {len(pedidos)} perfiles pedidos primero (v49)")
                else:
                    enfocar = pedidos
                    bodega.etapa(f"Buscar solo para {len(pedidos)} perfiles pedidos, sin repetir lo de hoy (v49)")
            else:
                bodega.etapa("El pedido no es de hoy o no tiene perfiles activos: búsqueda normal del día")
        except Exception as e:  # noqa: BLE001 — sin el pedido, la búsqueda completa de siempre
            registro.aviso("ejecutor:pedido", e)
            enfocar, primero = None, set()
    gravedad, profundidad = {}, {}
    if enfocar:
        # P-21.22: gravedad de cada persona enfocada (faltantes, segunda del Reloj o pedido): ordena y reparte el esfuerzo.
        gravedad = grav.calcular(repo, version, fecha, enfocar)
        if gravedad:
            bodega.etapa(f"Primero los más graves: {sum(1 for g in gravedad.values() if g['gravedad'] == 1)} en 0 "
                         f"de {len(gravedad)} enfocados (P-21.22)")
    elif modo != "incremental":
        # P-21.26: de noche, la gravedad del último día reparte la profundidad (más páginas/nombres a quien va peor).
        profundidad = grav.calcular_noche(repo, version, fecha)
        if profundidad:
            graves = sum(1 for g in profundidad.values() if g["gravedad"] >= cobertura.GRAVE)
            bodega.etapa(f"Más profundidad para los más graves: {graves} de {len(profundidad)} perfiles (P-21.26)")
    ejecucion = iniciar(repo, version, fecha)
    reglas_info, reglas = {}, []
    if hasattr(repo, "decisiones_ubicacion"):
        try:  # contrato v17: aprender de las decisiones del operador y cargar todas las reglas activas, sin IA
            from panel import aprender
            reglas_info, reglas = aprender.preparar(repo)
        except Exception:  # noqa: BLE001 — sin reglas la búsqueda sigue igual que antes
            paises.cargar_reglas()
    try:
        # Contrato v25: títulos aprendidos en la bandeja. Contrato v49: y la huella de funciones de la noche anterior,
        # para que la clasificación y el lote usen el mismo cargo operativo que la asignación (`cargos_operativos`).
        aprendidos, huellas = ajuste(repo, "titulos_aprendidos"), ajuste(repo, "huellas_cargos")
        # Contrato v43 (decisión de Oscar, 18 nov): si la configuración se confirmó hoy después de armar el lote, la
        # siguiente pasada horaria también arma lote para lo que falte (excepción a «la captura horaria no entrega»).
        lote_de = (ejecucion.get("resumen") or {}).get("revision_del_lote")
        arma_lote = modo == "incremental" and lote_de is not None and lote_de != version["revision"]
        with activar(version, fecha, aprendidos, perfiles_cortos(repo, version, fecha) | primero, enfocar, huellas,
                     gravedad=gravedad, profundidad=profundidad):
            if arma_lote:
                bodega._config_operativa["completar_lote"] = True
            if hasattr(repo, "decisiones_ubicacion"):
                try:  # contrato v17: cada decisión de la bandeja vale en esta búsqueda
                    from panel.revision import decisiones_para_busqueda
                    bodega._config_operativa["decisiones_operador"] = decisiones_para_busqueda(repo.decisiones_ubicacion())
                except Exception as e:  # noqa: BLE001
                    registro.aviso("ejecutor:393", e)
            previas = bodega._leer_json(Path(salida) / "trabajo/bodega.json.gz", [])
            ids_previas = {v.get("id") for v in previas} if enfocar else set()
            cargos = version["configuracion"]["cargos"]
            bodega._config_operativa["empresas_objetivo"] = sorted({v["empresa"] for v in previas
                if any(c["activo"] and grado(v["titulo"],c)[0] for c in cargos)})[:120]
            reporte = bodega.correr(salida, modo=modo, hoy=fecha)
            busquedas = cobertura.busquedas_por_persona()  # contrato v40, solo en el resumen privado de Supabase
            posts_por_perfil = cobertura.posts_por_persona()  # P-21.22: consultas de posts y crédito por persona
            bodega.etapa("Registrar asignaciones por perfil")
            if reglas:
                try:
                    from panel import aprender
                    reglas_info["ubicaciones_resueltas_por_reglas"] = aprender.guardar_usos(repo, reglas)
                except Exception as e:  # noqa: BLE001
                    registro.aviso("ejecutor:405", e)
            # Contrato v36: la bodega completa de la noche, para completar a cada persona hasta su meta (v49).
            trabajo = Path(salida) / "trabajo"
            vacantes = bodega._leer_json(trabajo / "bodega.json.gz", [])
            datos_reporte = dict(reporte or {}, busquedas_por_perfil=busquedas, posts_por_perfil=posts_por_perfil)
            # P-24.9: de madrugada, sin lote del día, la captura no reparte (lo hace la Bodega de las 6:30).
            esperar = modo == "incremental" and not arma_lote and hora_bogota() < HORA_CAPTURA_SIN_LOTE
            aporte_apify = registrar(repo, version, fecha, datos_reporte,
                      reglas_info, vacantes=vacantes,
                      cache_enlaces=bodega.leer_verificacion(trabajo),
                      limites_rescate=(30, 60) if modo == "incremental" else (MAX_COMPROBAR_RESCATE, SEGUNDOS_RESCATE),
                      limites_pendientes=(0, 0) if modo == "incremental" else LIMITES_PENDIENTES,
                      revision_lote=version["revision"] if modo != "incremental" or arma_lote else None,
                      enfocar=enfocar or None,
                      nuevas={v.get("id") for v in vacantes} - ids_previas if enfocar else None,
                      gravedad=gravedad, esperar_lote=esperar)
            if "posts_fallidos" in datos_reporte and isinstance(reporte, dict):
                try:  # P-24.8: la salud se publicó antes de asignar; se le añade la cifra
                    publicar.anotar_salud(salida, reporte, posts_fallidos=datos_reporte["posts_fallidos"])
                except (OSError, ValueError) as e:  # nunca impide registrar lo del día
                    registro.aviso("ejecutor:anotar-salud", e)
            if aporte_apify:
                try:  # 8.2: acumulado del mes en trabajo/apify_medicion.json; en el registro público, solo totales
                    from buscador import medicion_apify
                    print(medicion_apify.linea(medicion_apify.anotar_asignacion(trabajo, fecha, aporte_apify)),
                          flush=True)
                except Exception as e:  # noqa: BLE001 — la medición es una ayuda
                    registro.aviso("ejecutor:medicion-apify-mes", e)
            if modo != "incremental":
                try:  # borradores de WhatsApp listos para revisar; un fallo aquí nunca tumba la búsqueda
                    from panel import borradores
                    borradores.generar(repo, fecha)
                except Exception as e:  # noqa: BLE001
                    registro.aviso("ejecutor:412", e)
                guardar_huellas(repo, version, vacantes)
        # P-21.34: el resumen de lo asignado hoy, para que «Vacantes» cargue rápido la 1.ª vez. Fuera de `activar`
        # (con el mapa de cargos de siempre, el mismo del panel); un fallo aquí nunca tumba la búsqueda.
        try:
            from panel import resumen_asignacion
            bodega.etapa(f"Resúmenes de «Vacantes»: {resumen_asignacion.completar(repo, ejecucion['id'])} guardados")
        except Exception as e:  # noqa: BLE001 — sin resumen, el panel lee la descripción como antes
            registro.aviso("ejecutor:resumenes", e)
        return reporte
    except Exception:
        aviso = "La captura requiere revisión; se conserva su historial y pendientes."
        try:
            actual = (repo.pedir("GET", "panel_ejecuciones", params={"id": "eq." + ejecucion["id"], "limit": 1}) or [{}])[0]
            if actual.get("estado") in ("parcial", "completa"):
                # Una pasada posterior fallida (mañana, cada hora) no borra el resultado ya registrado del día.
                cambio = {"resumen": {**(actual.get("resumen") or {}), "aviso_ultima_pasada": aviso}}
            else:
                cambio = {"estado": "fallida", "resumen": {"error": aviso}}
            repo.pedir("PATCH", "panel_ejecuciones", params={"id": "eq." + ejecucion["id"]}, json=cambio)
        except Exception as e:
            registro.aviso("ejecutor:425", e)
        raise
    finally:
        paises.cargar_reglas()  # las reglas viven solo durante esta búsqueda


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--salida")
    parser.add_argument("--faltan-hoy", action="store_true",
                        help="P-21.15: solo imprime bajo_meta=N (perfiles bajo su meta hoy) o bajo_meta=? si no se sabe")
    parser.add_argument("--modo", choices=["diario", "incremental", "inicial"], default="diario")
    parser.add_argument("--prueba", action="store_true")
    parser.add_argument("--enfoque", choices=[ENFOQUE_COMPLETO, ENFOQUE_FALTANTES, ENFOQUE_PEDIDO],
                        default=ENFOQUE_COMPLETO,
                        help="faltantes: «Buscar ahora» para quienes hoy no llegan a su meta (contrato v45); pedido: "
                             "los perfiles que el panel guardó para un cliente (contrato v49)")
    parser.add_argument("--config", help="Versión ficticia para ensayo dirigido; requiere --prueba")
    args = parser.parse_args()
    if args.faltan_hoy:
        try:
            n = bajo_meta_hoy()
        except Exception as e:  # noqa: BLE001 — sin el dato, la segunda pasada busca (lo prudente)
            registro.aviso("ejecutor:faltan-hoy", e)
            n = None
        print(f"bajo_meta={'?' if n is None else n}")
        return
    if not args.salida:
        parser.error("--salida es obligatorio")
    if args.config:
        if not args.prueba: parser.error("--config requiere --prueba; producción lee únicamente Supabase")
        import json
        version = json.loads(Path(args.config).read_text(encoding="utf-8"))
        with activar(version,hoy()): bodega.correr(args.salida,modo=args.modo,prueba=True)
    else:
        correr(args.salida, args.modo, args.prueba, enfoque=args.enfoque)


if __name__ == "__main__":
    main()

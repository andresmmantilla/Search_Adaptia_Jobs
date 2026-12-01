"""Bumeran y su familia de portales: Bumeran (Argentina, México, Perú y Venezuela), Laborum (Chile), Multitrabajos
(Ecuador) y Konzerta (Panamá). Contrato v50: fuentes en español para cualquier país. Son la misma plataforma, con la
misma API pública que usa su página; se postula en el mismo portal. Sin sesión.

La búsqueda devuelve el aviso completo (título, empresa, lugar, modalidad, fecha y descripción), así que no hay fichas
que leer para guardarlo. La página del aviso se arma en el navegador: su vigencia se comprueba, como la de cualquier
otro enlace, antes de entregarlo, con la ficha de la misma API (`estado_del_aviso`), igual que la de LinkedIn se
comprueba con su ficha pública (v39). Verse en la búsqueda no cuenta como comprobación.

P-17.8: la API acepta el filtro de modalidad que usa la web al elegir «Remoto» (`{"id": "modalidad_trabajo", "value":
"remoto"}`, verificado en vivo en los siete portales: devuelve solo avisos con `modalidadTrabajo` «Remoto»). Por eso
cada cargo suma turnos «AR:REMOTO» donde alguien del cargo acepta remoto; la búsqueda general solo ve la primera página
de 100 y las remotas quedaban fuera cuando el cargo tiene muchos avisos. Por eso el turno remoto de un cargo y país
solo se pide si su búsqueda general llegó a la página llena (truncada) en la última corrida o en esta misma: si no, la
general ya trae las remotas y el turno remoto le quitaría presupuesto a otra búsqueda.

P-21.21: (1) un país puede tener más de un portal: Argentina tiene Bumeran y ZonaJobs (misma API con `x-site-id: ZJAR`,
otros avisos). Cada portal tiene su clave («AR» es el primero; «AR/ZJAR», el segundo), su descanso y su rotación.
(2) Barrido remoto: antes de los turnos por cargo, cada portal donde alguien acepta remoto pide su inventario remoto
completo sin palabra clave (`query` vacía + filtro «Remoto»; AR ≈ 150, MX ≈ 110 avisos: 2 páginas) y se quedan solo los
avisos cuyo título es de un cargo buscado. Si el barrido leyó todo el inventario, los turnos remotos por cargo de ese
portal sobran y no se piden. (3) Una búsqueda que llena la página (100) lee las páginas siguientes, con tope
(`PAGINAS_MAX`), mientras el aviso más viejo de la página siga dentro de los días pedidos."""
import re
import time
from datetime import date, datetime, timedelta, timezone
from html import unescape

from buscador import cobertura, normalizar, paises, registro
from buscador.http import motivo_del_fallo

# país → portales: (dominio, identificador del sitio en la API, nombre de la fuente). P-21.21: más de uno por país.
SITIOS = {
    "AR": (("www.bumeran.com.ar", "BMAR", "Bumeran"), ("www.zonajobs.com.ar", "ZJAR", "ZonaJobs")),
    "MX": (("www.bumeran.com.mx", "BMMX", "Bumeran"),),
    "PE": (("www.bumeran.com.pe", "BMPE", "Bumeran"),),
    "VE": (("www.bumeran.com.ve", "BMVE", "Bumeran"),),
    "CL": (("www.laborum.cl", "BMCL", "Laborum"),),
    "EC": (("www.multitrabajos.com", "BMEC", "Multitrabajos"),),
    "PA": (("www.konzerta.com", "BMPA", "Konzerta"),),
}
# clave del portal → (dominio, sitio, nombre). El primero de cada país usa el código del país («AR»): así su rotación,
# sus truncadas y sus avisos de salud siguen con la clave de siempre; los demás, «AR/ZJAR».
PORTALES = {(pais if i == 0 else f"{pais}/{datos[1]}"): datos for pais, lista in SITIOS.items()
            for i, datos in enumerate(lista)}
NOMBRE = "Bumeran y portales hermanos"  # nombre de la fuente en el reporte; cada vacante lleva el de su portal
POR_PAGINA = 100
# Nombres del cargo que se buscan por turno (generales y en español). P-21.26 (E-COB): 3 → 6 y 6 → 12; uno más si quien
# necesita la combinación va grave. Cada día son nombres nuevos (`cobertura.desfase_nombres`): con 12, todos en 2 días.
NOMBRES, NOMBRES_ES = 6, 12
FALLOS_SEGUIDOS = 3         # tras tantos fallos seguidos de un portal, ese portal descansa el resto de la corrida
REMOTO = ":REMOTO"
FILTRO_REMOTO = {"id": "modalidad_trabajo", "value": "remoto"}
TRUNCADAS = "~truncadas"  # {«familia@portal»: ¿la búsqueda general llenó la página (≥ 100 avisos)?} en el estado de la fuente
PAGINAS_MAX = 3      # P-21.21: páginas por búsqueda como máximo (la primera y, si se llenó, dos más)
BARRIDO_PAGINAS = 2  # P-21.21: páginas del barrido remoto sin palabra clave por portal (100 avisos cada una)
_POR_DOMINIO = {dominio: (portal.partition("/")[0], sitio, nombre) for portal, (dominio, sitio, nombre) in PORTALES.items()}
_AVISO = re.compile(r"^https://([a-z.]+)/empleos/[^/?#]*?-?(\d{6,})\.html$")

# Estados de la ficha que dicen que el aviso ya no recibe postulaciones. Cualquier otro (o ninguno) no decide nada.
ACTIVO = "activo"
CERRADOS = {"finalizado", "inactivo", "cerrado", "vencido", "eliminado"}


def _texto(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", unescape(str(html or "")))).strip()


def _fecha(valor, hoy=""):
    """«24-11-2026» o «24-11-2026 10:20:32» → «2026-11-24». Sin fecha real, o posterior a `hoy` (el portal va en otra
    hora), "": lo que el aviso no dice queda vacío."""
    m = re.match(r"(\d{2})-(\d{2})-(\d{4})", str(valor or ""))
    try:
        fecha = date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat() if m else ""
    except ValueError:
        return ""
    return "" if hoy and fecha > hoy else fecha


def enlace(dominio, titulo, aviso_id):
    """La dirección pública del aviso, como la arma el portal: /empleos/<título>-<id>.html."""
    base = re.sub(r"[^a-z0-9]+", "-", normalizar.sin_tildes(str(titulo or "")).lower()).strip("-") or "aviso"
    return f"https://{dominio}/empleos/{base}-{aviso_id}.html"


def aviso_de(url):
    """(dominio, sitio, id) si la dirección es un aviso de uno de estos portales; si no, None."""
    m = _AVISO.match(str(url or ""))
    if not m or m.group(1) not in _POR_DOMINIO:
        return None
    return m.group(1), _POR_DOMINIO[m.group(1)][1], m.group(2)


def _cabeceras(dominio, sitio):
    return {"x-site-id": sitio, "Accept": "application/json", "Referer": f"https://{dominio}/"}


def pais_de(portal):
    """«AR/ZJAR» → «AR»."""
    return portal.split("/")[0]


def portales_de(pais):
    """Claves de los portales de un país, el principal primero: «AR» → ["AR", "AR/ZJAR"]."""
    return [k for k in PORTALES if pais_de(k) == pais]


def vacante(a, portal, nombres, hoy=""):
    """Vacante cruda desde un aviso de la búsqueda. La ubicación lleva el país del portal y la modalidad que declara.
    `portal`: la clave del portal («AR», «AR/ZJAR»)."""
    dominio, _, nombre = PORTALES[portal]
    pais = pais_de(portal)
    modalidad = normalizar.texto(a.get("modalidadTrabajo") or "")
    remoto = True if modalidad == "remoto" else None
    sufijo = " (Remoto)" if remoto else " (Híbrido)" if modalidad == "hibrido" else " (Presencial)" if modalidad == "presencial" else ""
    lugar = paises.lugar_del_portal(a.get("localizacion"), pais, nombres.get(pais, pais), remoto=bool(remoto))
    empresa = str(a.get("empresa") or "").strip()
    return {"titulo": str(a.get("titulo") or "").strip(), "empresa": "" if empresa.lower() == "confidencial" else empresa,
            "ubicacion": lugar + sufijo, "descripcion": _texto(a.get("detalle"))[:30000],
            "fecha": _fecha(a.get("fechaPublicacion"), hoy), "enlace": enlace(dominio, a.get("titulo"), a.get("id")),
            "enlace_directo": "", "remoto": remoto, "fuente": nombre}


def _remoto_en(lugares):
    """Países con portal donde alguien del cargo acepta remoto: «REMOTO_AR» en los pares (clave, parámetros) de los
    lugares del panel. Las regiones («REMOTO_REGION_…») y «REMOTO_MUNDO» no son un portal."""
    return {clave[7:] for clave, _ in lugares or [] if clave.startswith("REMOTO_")} & SITIOS.keys()


def _turnos(fid, resto, es, codigo, sufijo, con_es):
    """Turnos de un cargo en un país («AR» o, con sufijo, «AR:REMOTO»): los títulos en español («AR:ES») si alguien de
    ahí acepta español, y los generales. Si todos sus títulos son en español, un solo turno."""
    salida = [(fid, es, codigo + ":ES" + sufijo, {})] if con_es else []
    if resto:
        salida.append((fid, resto, codigo + sufijo, {}))
    elif es and not con_es:
        salida.append((fid, es, codigo + sufijo, {}))
    return salida


def combinaciones(mapa, nombres):
    """(familia, consultas, lugar, {}) por cargo y país con portal. Como en Computrabajo (v44): los títulos en español
    tienen su propio turno («AR:ES») en los países de quienes aceptan avisos en español. P-17.8: si alguien del cargo
    acepta remoto en ese país, además su turno remoto («AR:REMOTO», «AR:ES:REMOTO»), que pide solo avisos remotos. Rota
    con los demás: el presupuesto de búsquedas no cambia."""
    salida = []
    for f in mapa:
        es = list(f.get("consultas_es") or [])
        resto = [c for c in cobertura.consultas(f) if c not in es]
        remoto, remoto_es = _remoto_en(f.get("lugares")), _remoto_en(f.get("lugares_es"))
        for codigo in f.get("paises_objetivo", list(nombres)):
            if codigo not in SITIOS:
                continue
            con_es = bool(es) and codigo in (f.get("paises_es") or [])
            salida += _turnos(f["id"], resto, es, codigo, "", con_es)
            if codigo in remoto:
                salida += _turnos(f["id"], resto, es, codigo, REMOTO, con_es and codigo in remoto_es)
    return salida


def _portales_remotos(mapa, nombres):
    """P-21.21: claves de los portales donde alguien de algún cargo acepta remoto en ese país (los del barrido)."""
    paises_r = set()
    for f in mapa:
        paises_r |= (_remoto_en(f.get("lugares")) | _remoto_en(f.get("lugares_es"))) & set(f.get("paises_objetivo", nombres))
    return [k for k in PORTALES if pais_de(k) in paises_r]


def buscar(cliente, mapa, paises_activos, estado, presupuesto, hoy=None, max_dias=30, reloj=time.monotonic,
           limite_segundos=None, prioritarias=(), pausa=0.6, dormir=time.sleep, paginas_max=PAGINAS_MAX,
           barrido_paginas=BARRIDO_PAGINAS, ronda=0):
    """Recorre (cargo, país) menos recientes hasta gastar el presupuesto de búsquedas. `paises_activos`: [(código,
    nombre)]. Antes, el barrido remoto sin palabra clave de cada portal donde alguien acepta remoto (P-21.21). Devuelve
    (vacantes crudas, estadísticas)."""
    hoy = hoy or datetime.now(timezone.utc).date().isoformat()
    inicio = reloj()
    desde = (datetime.fromisoformat(hoy) - timedelta(days=max_dias)).date().isoformat()
    nombres = dict(paises_activos)
    todas = cobertura.repartir(combinaciones(mapa, nombres), estado, hoy, prioritarias)
    graves = cobertura.gravedades(todas)

    def cuantos(c):  # nombres de la combinación hoy
        return cobertura.nombres_por_visita(NOMBRES_ES if cobertura.es_espanol(c[2]) else NOMBRES, graves.get(id(c), 0))
    # La búsqueda es estricta (casi solo trae avisos con ese nombre) y barata: varios nombres por combinación, cada uno
    # con su clave. Primero el primer nombre de cada combinación, luego el segundo… P-21.21: un turno por portal del país.
    # `ronda` (refuerzo, P-21.26): la ronda N toma los N-ésimos `cuantos` nombres siguientes a los de la noche.
    turnos = [(cobertura.desfase_nombres(hoy, cuantos(c), k) + ronda * cuantos(c), k, c[0], c[1], c[2], portal)
              for c in todas for k in range(min(len(c[1]), cuantos(c))) for portal in portales_de(c[2].split(":")[0])]
    turnos.sort(key=lambda t: t[1])  # estable: dentro de cada vuelta, el orden del reparto
    turnos = [(d, familia, consultas, lugar, portal) for d, _, familia, consultas, lugar, portal in turnos]
    crudas, vistos, hechas, fallidas, por_pais = [], set(), 0, 0, {}
    busquedas_remoto = avisos_remoto = omitidas_remoto = paginas_extra = 0
    antes = estado.get(TRUNCADAS) if isinstance(estado.get(TRUNCADAS), dict) else {}
    ahora = {}  # «familia@portal» → ¿alguna búsqueda general de esta corrida llenó la página?

    def truncada(familia, portal):
        clave = f"{familia}@{portal}"
        return ahora[clave] if clave in ahora else bool(antes.get(clave))
    seguidas = {}  # portal → fallos seguidos: un portal caído (son ocho sitios distintos) no corta a los demás
    motivos = {}   # portal → por qué falló su última búsqueda (contrato v51: «HTTP 403», «ConnectTimeout»…)
    ultima_oportunidad = set()  # portales en descanso que aún pueden intentar una búsqueda más
    barrido_completo = set()    # portales cuyo inventario remoto entero (lo que sirve) se leyó en el barrido

    def sin_tiempo():
        return limite_segundos is not None and reloj() - inicio >= limite_segundos

    def pedir(portal, consulta, en_remoto, pagina, contar_fallo=True):
        """Una petición a la API del portal; cuenta en el presupuesto. La lista de avisos, o None si falló. Con
        `contar_fallo=False` (el barrido) un fallo no suma para el descanso del portal: es otra búsqueda."""
        nonlocal hechas, fallidas
        dominio, sitio, _ = PORTALES[portal]
        hechas += 1
        pais = pais_de(portal)
        por_pais[pais] = por_pais.get(pais, 0) + 1
        datos = cliente.post_json(f"https://{dominio}/api/avisos/searchV2?pageSize={POR_PAGINA}&page={pagina}&sort=RECIENTES",
                                  {"filtros": [FILTRO_REMOTO] if en_remoto else [], "query": consulta},
                                  headers=_cabeceras(dominio, sitio))
        dormir(pausa)
        if not isinstance(datos, dict) or not isinstance(datos.get("content"), list):
            fallidas += 1
            seguidas[portal] = seguidas.get(portal, 0) + contar_fallo
            motivos[portal] = "respuesta sin avisos" if datos is not None else motivo_del_fallo(cliente)
            return None
        seguidas[portal] = 0
        motivos.pop(portal, None)
        return datos["content"]

    def guardar(avisos, portal, en_remoto, filtro=None):
        """Guarda los avisos nuevos y dentro de los días pedidos. (guardados, fecha del aviso más viejo o "")."""
        nonlocal avisos_remoto
        guardados, mas_viejo = 0, ""
        for a in avisos:
            if not isinstance(a, dict) or not a.get("id") or not a.get("titulo"):
                continue
            v = vacante(a, portal, nombres, hoy)
            if v["fecha"]:
                mas_viejo = min(mas_viejo or v["fecha"], v["fecha"])
            if v["enlace"] in vistos or (v["fecha"] and v["fecha"] < desde) or (filtro and not filtro(v["titulo"])):
                continue
            vistos.add(v["enlace"])
            avisos_remoto += en_remoto  # la modalidad sale del aviso (`modalidadTrabajo`), nunca del filtro pedido
            crudas.append(v)  # sin `_busqueda`: el rendimiento por combinación (v40) mide solo LinkedIn e Indeed
            guardados += 1
        return guardados, mas_viejo

    # P-21.21: barrido remoto sin palabra clave. Pocas peticiones (≤ 2 por portal) y como mucho un cuarto del presupuesto.
    barrido = {"portales": 0, "peticiones": 0, "avisos": 0, "del_cargo": 0, "completos": 0, "fallidas": 0}
    tope_barrido = presupuesto // 4 if barrido_paginas > 0 else 0
    # Solo lo de un cargo buscado, con la regla que decide qué fichas lee Computrabajo (v49/v50).
    del_cargo = cobertura.titulos_del_cargo(mapa).familia_de if tope_barrido else None
    # P-21.22: en la pasada enfocada, primero los portales del país de la persona más grave.
    for portal in cobertura.por_gravedad(_portales_remotos(mapa, nombres), pais_de) if tope_barrido else []:
        if barrido["peticiones"] >= tope_barrido or sin_tiempo():
            break
        barrido["portales"] += 1
        for pagina in range(barrido_paginas):
            if barrido["peticiones"] >= tope_barrido or sin_tiempo():
                break
            barrido["peticiones"] += 1
            busquedas_remoto += 1
            avisos = pedir(portal, "", True, pagina, contar_fallo=False)
            if avisos is None:
                barrido["fallidas"] += 1
                break
            barrido["avisos"] += len(avisos)
            n, mas_viejo = guardar(avisos, portal, True, del_cargo)
            barrido["del_cargo"] += n
            if len(avisos) < POR_PAGINA or (mas_viejo and mas_viejo < desde):  # leyó todo lo que sirve
                barrido_completo.add(portal)
                barrido["completos"] += 1
                break

    def buscar_turno(desfase, familia, consultas, lugar, portal, *, tope):
        """Hace la búsqueda del turno. False si no había nada que pedir (nombres ya buscados hoy)."""
        nonlocal busquedas_remoto, omitidas_remoto, paginas_extra
        sitio = PORTALES[portal][1]
        clave = f"{familia}@{lugar}" + (f"@{sitio}" if "/" in portal else "")  # el portal principal, la de siempre
        b = cobertura.siguiente_busqueda(consultas, hoy, 1, clave, estado, desfase=desfase, paginada=False)
        if b is None:  # contrato v47: ya se buscaron hoy todos sus nombres ahí
            return False
        en_remoto = lugar.endswith(REMOTO)
        if en_remoto and (not truncada(familia, portal) or portal in barrido_completo):
            # La general no se llenó (ya trae las remotas) o el barrido ya leyó todas las remotas: sin gastar turno.
            omitidas_remoto += 1
            return False
        cobertura.anotar_busqueda("jobint", familia, lugar)
        busquedas_remoto += en_remoto
        avisos = pedir(portal, b.terminos[0], en_remoto, 0)
        if avisos is None:
            return True
        cobertura.anotar_hecha(estado, b, hoy)
        llena = len(avisos) >= POR_PAGINA
        if not en_remoto:
            clave_t = f"{familia}@{portal}"
            ahora[clave_t] = ahora.get(clave_t, False) or llena
        mas_viejo = guardar(avisos, portal, en_remoto)[1]
        # P-21.21: la página se llenó y lo más viejo sigue dentro de los días pedidos: hay más en las siguientes.
        for pagina in range(1, paginas_max):
            if not llena or (mas_viejo and mas_viejo < desde) or hechas >= tope or sin_tiempo():
                break
            paginas_extra += 1
            busquedas_remoto += en_remoto
            avisos = pedir(portal, b.terminos[0], en_remoto, pagina)
            if avisos is None:
                break
            llena = len(avisos) >= POR_PAGINA
            mas_viejo = guardar(avisos, portal, en_remoto)[1]
        return True

    reintentados = set()

    def recorrer(lista, reserva=True):
        """Busca los turnos de la lista y devuelve los que saltó porque su portal está en descanso. Con `reserva`, deja
        sin gastar una búsqueda por cada portal en descanso: es la que se usa al final para darle otra oportunidad."""
        saltados = []
        for i, turno in enumerate(lista):
            guardadas = sum(n >= FALLOS_SEGUIDOS for n in seguidas.values()) if reserva else 0
            if hechas >= presupuesto - guardadas or sin_tiempo():
                # Los turnos que quedan de un portal en descanso también esperan su oportunidad final.
                saltados += [t for t in lista[i:] if seguidas.get(t[4], 0) >= FALLOS_SEGUIDOS]
                break
            portal = turno[4]
            if seguidas.get(portal, 0) >= FALLOS_SEGUIDOS and portal not in ultima_oportunidad:
                saltados.append(turno)
            elif buscar_turno(*turno, tope=presupuesto - guardadas) and portal in ultima_oportunidad:
                ultima_oportunidad.discard(portal)  # se gasta al pedir: si vuelve a fallar, descansa hasta mañana
                reintentados.add(portal)
        return saltados

    # El turno remoto de un cargo y país cuya general no se llenó la última vez espera a que la general de esta corrida
    # diga si se llenó (si no corre, no hay motivo para pedirlo).
    diferidos = [t for t in turnos if t[3].endswith(REMOTO) and not antes.get(f"{t[1]}@{t[4]}")]
    turnos = [t for t in turnos if t not in diferidos]
    en_descanso = recorrer(turnos) + recorrer(diferidos)
    # Contrato v51: un fallo pasajero al empezar dejaba al portal sin buscar toda la corrida. Al final cada portal en
    # descanso recibe UNA búsqueda más: si responde, siguen sus turnos mientras quede presupuesto; si vuelve a fallar,
    # descansa hasta la corrida siguiente (no se insiste contra un bloqueo).
    ultima_oportunidad.update(turno[4] for turno in en_descanso)
    recorrer(en_descanso, reserva=False)
    caidos = sorted(p for p, n in seguidas.items() if n >= FALLOS_SEGUIDOS)
    estado[TRUNCADAS] = {**antes, **ahora}
    stats = {"busquedas": hechas, "fallidas": fallidas, "avisos": len(crudas), "por_pais": por_pais,
             "portales_caidos": caidos, "combinaciones_total": len(todas),
             "busquedas_remoto": busquedas_remoto, "avisos_remoto": avisos_remoto,
             "remoto_omitidas": omitidas_remoto, "paginas_extra": paginas_extra}
    if barrido["portales"]:
        stats["barrido_remoto"] = barrido
    if motivos:
        stats["motivos_por_pais"] = dict(sorted(motivos.items()))
    if reintentados:
        stats["reintentados"] = sorted(reintentados)
    if motivos:
        # Siempre que un portal terminó fallando, aunque no llegara a descansar: en una corrida corta (6 búsquedas
        # repartidas entre portales) ninguno suma tres fallos y el motivo no quedaba en el registro.
        registro.aviso("jobint", RuntimeError("portales sin respuesta: " + ", ".join(
            f"{p} ({PORTALES[p][0]}): {motivo}{' — en descanso' if p in caidos else ''}"
            for p, motivo in sorted(motivos.items()))))
    return crudas, stats


def estado_del_aviso(sesion, url, titulo, coincide, timeout=12, cabeceras=None):
    """(estado, motivo, código HTTP) de un aviso de estos portales, leyendo su ficha en la API pública del portal.
    `coincide(título pedido, título hallado)` es la misma regla de títulos del resto de comprobaciones."""
    dominio, sitio, aviso_id = aviso_de(url)
    r = sesion.get(f"https://{dominio}/api/candidates/fichaAvisoNormalizada/{aviso_id}",
                   headers={**(cabeceras or {}), **_cabeceras(dominio, sitio)}, timeout=timeout)
    if r.status_code in (404, 410):
        return "rechazada", "enlace roto", r.status_code
    if r.status_code != 200:
        return "pendiente", "acceso bloqueado o fallo temporal", r.status_code
    try:
        datos = r.json()
    except ValueError:
        return "pendiente", "respuesta no comprobable", r.status_code
    aviso = datos.get("aviso") if isinstance(datos, dict) else None
    estado = aviso.get("estado") if isinstance(aviso, dict) else None
    if not isinstance(aviso, dict) or not isinstance(aviso.get("titulo"), str) or not aviso["titulo"].strip():
        return "pendiente", "contenido insuficiente", r.status_code
    estado = estado.strip().lower() if isinstance(estado, str) else ""
    if estado in CERRADOS:
        return "rechazada", "vacante cerrada", r.status_code
    # Sin estado, o con uno que no se conoce, no se aprueba ni se cierra (si la API cambia, no se cierra todo).
    if estado != ACTIVO or not coincide(titulo, aviso["titulo"]):
        return "pendiente", "ficha específica sin confirmar", r.status_code
    return "verificada", "ficha específica accesible", r.status_code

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
general ya trae las remotas y el turno remoto le quitaría presupuesto a otra búsqueda."""
import re
import time
from datetime import date, datetime, timedelta, timezone
from html import unescape

from buscador import cobertura, normalizar, paises, registro
from buscador.http import motivo_del_fallo

# país → (dominio, identificador del sitio en la API, nombre de la fuente)
SITIOS = {
    "AR": ("www.bumeran.com.ar", "BMAR", "Bumeran"),
    "MX": ("www.bumeran.com.mx", "BMMX", "Bumeran"),
    "PE": ("www.bumeran.com.pe", "BMPE", "Bumeran"),
    "VE": ("www.bumeran.com.ve", "BMVE", "Bumeran"),
    "CL": ("www.laborum.cl", "BMCL", "Laborum"),
    "EC": ("www.multitrabajos.com", "BMEC", "Multitrabajos"),
    "PA": ("www.konzerta.com", "BMPA", "Konzerta"),
}
NOMBRE = "Bumeran y portales hermanos"  # nombre de la fuente en el reporte; cada vacante lleva el de su portal
POR_PAGINA = 100
NOMBRES, NOMBRES_ES = 3, 6  # nombres del cargo que se buscan por turno (generales y en español)
FALLOS_SEGUIDOS = 3         # tras tantos fallos seguidos de un portal, ese portal descansa el resto de la corrida
REMOTO = ":REMOTO"
FILTRO_REMOTO = {"id": "modalidad_trabajo", "value": "remoto"}
TRUNCADAS = "~truncadas"  # {«familia@país»: ¿la búsqueda general llenó la página (≥ 100 avisos)?} en el estado de la fuente
_POR_DOMINIO = {dominio: (pais, sitio, nombre) for pais, (dominio, sitio, nombre) in SITIOS.items()}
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


def vacante(a, pais, nombres, hoy=""):
    """Vacante cruda desde un aviso de la búsqueda. La ubicación lleva el país del portal y la modalidad que declara."""
    dominio, _, nombre = SITIOS[pais]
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


def buscar(cliente, mapa, paises_activos, estado, presupuesto, hoy=None, max_dias=30, reloj=time.monotonic,
           limite_segundos=None, prioritarias=(), pausa=0.6, dormir=time.sleep):
    """Recorre (cargo, país) menos recientes hasta gastar el presupuesto de búsquedas. `paises_activos`: [(código,
    nombre)]. Devuelve (vacantes crudas, estadísticas)."""
    hoy = hoy or datetime.now(timezone.utc).date().isoformat()
    inicio = reloj()
    desde = (datetime.fromisoformat(hoy) - timedelta(days=max_dias)).date().isoformat()
    nombres = dict(paises_activos)
    todas = cobertura.repartir(combinaciones(mapa, nombres), estado, hoy, prioritarias)
    # La búsqueda es estricta (casi solo trae avisos con ese nombre) y barata: varios nombres por combinación, cada uno
    # con su clave. Primero el primer nombre de cada combinación, luego el segundo…
    turnos = [(k, familia, consultas, lugar, lugar.split(":")[0]) for familia, consultas, lugar, _ in todas
              for k in range(min(len(consultas), NOMBRES_ES if cobertura.es_espanol(lugar) else NOMBRES))]
    turnos.sort(key=lambda t: t[0])  # estable: dentro de cada vuelta, el orden del reparto
    crudas, vistos, hechas, fallidas, por_pais = [], set(), 0, 0, {}
    busquedas_remoto = avisos_remoto = omitidas_remoto = 0
    antes = estado.get(TRUNCADAS) if isinstance(estado.get(TRUNCADAS), dict) else {}
    ahora = {}  # «familia@país» → ¿alguna búsqueda general de esta corrida llenó la página?

    def truncada(familia, pais):
        clave = f"{familia}@{pais}"
        return ahora[clave] if clave in ahora else bool(antes.get(clave))
    seguidas = {}  # país → fallos seguidos: un portal caído (son siete sitios distintos) no corta a los demás
    motivos = {}   # país → por qué falló su última búsqueda (contrato v51: «HTTP 403», «ConnectTimeout»…)
    ultima_oportunidad = set()  # países en descanso que aún pueden intentar una búsqueda más

    def buscar_turno(k, familia, consultas, lugar, pais):
        """Hace la búsqueda del turno. False si no había nada que pedir (nombres ya buscados hoy)."""
        nonlocal hechas, fallidas, busquedas_remoto, avisos_remoto, omitidas_remoto
        b = cobertura.siguiente_busqueda(consultas, hoy, 1, f"{familia}@{lugar}", estado, desfase=k, paginada=False)
        if b is None:  # contrato v47: ya se buscaron hoy todos sus nombres ahí
            return False
        en_remoto = lugar.endswith(REMOTO)
        if en_remoto and not truncada(familia, pais):  # la general no se llenó: ya trae las remotas; sin gastar turno
            omitidas_remoto += 1
            return False
        dominio, sitio, _ = SITIOS[pais]
        hechas += 1
        por_pais[pais] = por_pais.get(pais, 0) + 1
        cobertura.anotar_busqueda("jobint", familia, lugar)
        busquedas_remoto += en_remoto
        datos = cliente.post_json(f"https://{dominio}/api/avisos/searchV2?pageSize={POR_PAGINA}&page=0&sort=RECIENTES",
                                  {"filtros": [FILTRO_REMOTO] if en_remoto else [], "query": b.terminos[0]},
                                  headers=_cabeceras(dominio, sitio))
        dormir(pausa)
        if not isinstance(datos, dict) or not isinstance(datos.get("content"), list):
            fallidas += 1
            seguidas[pais] = seguidas.get(pais, 0) + 1
            motivos[pais] = "respuesta sin avisos" if datos is not None else motivo_del_fallo(cliente)
            return True
        seguidas[pais] = 0
        motivos.pop(pais, None)
        cobertura.anotar_hecha(estado, b, hoy)
        if not en_remoto:
            clave_t = f"{familia}@{pais}"
            ahora[clave_t] = ahora.get(clave_t, False) or len(datos["content"]) >= POR_PAGINA
        for a in datos["content"]:
            if not isinstance(a, dict) or not a.get("id") or not a.get("titulo"):
                continue
            v = vacante(a, pais, nombres, hoy)
            if v["enlace"] in vistos or (v["fecha"] and v["fecha"] < desde):
                continue
            vistos.add(v["enlace"])
            avisos_remoto += en_remoto  # la modalidad sale del aviso (`modalidadTrabajo`), nunca del filtro pedido
            crudas.append(v)  # sin `_busqueda`: el rendimiento por combinación (v40) mide solo LinkedIn e Indeed
        return True

    reintentados = set()

    def recorrer(lista, reserva=True):
        """Busca los turnos de la lista y devuelve los que saltó porque su portal está en descanso. Con `reserva`, deja
        sin gastar una búsqueda por cada portal en descanso: es la que se usa al final para darle otra oportunidad."""
        saltados = []
        for i, turno in enumerate(lista):
            guardadas = sum(n >= FALLOS_SEGUIDOS for n in seguidas.values()) if reserva else 0
            if hechas >= presupuesto - guardadas or (limite_segundos is not None and reloj() - inicio >= limite_segundos):
                # Los turnos que quedan de un portal en descanso también esperan su oportunidad final.
                saltados += [t for t in lista[i:] if seguidas.get(t[4], 0) >= FALLOS_SEGUIDOS]
                break
            pais = turno[4]
            if seguidas.get(pais, 0) >= FALLOS_SEGUIDOS and pais not in ultima_oportunidad:
                saltados.append(turno)
            elif buscar_turno(*turno) and pais in ultima_oportunidad:
                ultima_oportunidad.discard(pais)  # se gasta al pedir: si vuelve a fallar, descansa hasta mañana
                reintentados.add(pais)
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
             "remoto_omitidas": omitidas_remoto}
    if motivos:
        stats["motivos_por_pais"] = dict(sorted(motivos.items()))
    if reintentados:
        stats["reintentados"] = sorted(reintentados)
    if motivos:
        # Siempre que un portal terminó fallando, aunque no llegara a descansar: en una corrida corta (6 búsquedas
        # repartidas entre portales) ninguno suma tres fallos y el motivo no quedaba en el registro.
        registro.aviso("jobint", RuntimeError("portales sin respuesta: " + ", ".join(
            f"{p} ({SITIOS[p][0]}): {motivo}{' — en descanso' if p in caidos else ''}"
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

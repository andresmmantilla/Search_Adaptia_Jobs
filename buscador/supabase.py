"""Sube las filas de la entrega diaria a la tabla `ofertas` de Supabase (supabase/esquema.sql) por su API REST.

Necesita dos secretos de GitHub: SUPABASE_URL (https://<proyecto>.supabase.co) y SUPABASE_SECRET_KEY (la clave secreta
del proyecto: Project Settings > API Keys; también sirve la antigua service_role). La entrega normal exige estos secretos
antes de recoger. `subir` conserva un resultado explícito de omisión para pruebas y llamadas aisladas sin configurar.
Los reintentos por external_id no duplican filas. SQL 005 conserva una oportunidad por vacante_id y archiva
copias alternativas por portal, manteniendo las descripciones y snapshots históricos.
"""
import os

import requests

from buscador import contrato

LOTE = 500   # el contrato acepta hasta 500 filas por llamada


def base(url):
    """Solo https://<proyecto>.supabase.co: la pantalla Data API de Supabase muestra la dirección con /rest/v1/ al final,
    y si se pega así la API responde «Invalid path» (PGRST125)."""
    from urllib.parse import urlparse
    p = urlparse(str(url or "").strip())
    return f"{p.scheme}://{p.netloc}" if p.scheme and p.netloc else str(url or "").strip().rstrip("/")


def credenciales():
    url = base(os.environ.get("SUPABASE_URL", ""))
    clave = (os.environ.get("SUPABASE_SECRET_KEY") or os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
    return (url, clave) if url and clave else (None, None)


def cabeceras(clave):
    """`apikey` siempre; `Authorization` solo con la clave antigua (JWT `eyJ…`): la nueva `sb_secret_` va solo en apikey."""
    salida = {"apikey": clave}
    if clave.startswith("eyJ"):
        salida["Authorization"] = f"Bearer {clave}"
    return salida


def _lista(texto):
    partes = [p.strip() for p in str(texto or "").split("|") if p.strip()]
    return partes or None


def _idiomas(texto):
    salida = []
    for parte in _lista(texto) or []:
        idioma, nivel, obligatorio = (parte.split(":") + ["", "1"])[:3]
        salida.append({"language": idioma, "level": nivel or None, "required": obligatorio != "0"})
    return salida or None


def fila_db(fila):
    """Fila normalizada del contrato → objeto para la tabla (listas como arreglos, vacíos como NULL)."""
    salida = {}
    for c in contrato.COLUMNAS + contrato.EXTRAS:
        v = fila.get(c, "")
        if c == "language_requirements":
            salida[c] = _idiomas(v)
        elif c in contrato.LISTAS:
            salida[c] = _lista(v)
        else:
            salida[c] = None if v in ("", None) else v
    return salida


def subir(filas, url=None, clave=None, sesion=None):
    """Inserta las filas en lotes de 500. Devuelve un resumen para salud.json (nunca lanza error)."""
    if url is None:
        url, clave = credenciales()
    url = base(url)
    if not url or not clave:
        return {"omitida": "sin SUPABASE_URL o SUPABASE_SECRET_KEY"}
    sesion = sesion or requests.Session()
    cabeceras = {"apikey": clave, "Content-Type": "application/json",
                 "Prefer": "resolution=ignore-duplicates,return=minimal"}
    if clave.startswith("eyJ"):   # las claves antiguas (JWT) también van como Authorization
        cabeceras["Authorization"] = f"Bearer {clave}"
    enviadas, errores, confirmadas = 0, [], []
    objetos = [fila_db(f) for f in filas]
    for i in range(0, len(objetos), LOTE):
        lote = objetos[i:i + LOTE]
        try:
            r = sesion.post(f"{url}/rest/v1/ofertas?on_conflict=external_id", json=lote, headers=cabeceras, timeout=60)
        except requests.RequestException as e:
            errores.append(type(e).__name__)
            continue
        if r.status_code < 300:
            enviadas += len(lote)
            confirmadas.extend(f["external_id"] for f in lote)
        else:
            errores.append(f"{r.status_code}: {r.text[:300]}")
    # Aceptadas incluye ofertas que ya existían: el servidor puede ignorarlas sin devolver sus filas.
    return {"filas": len(objetos), "enviadas": enviadas, "errores": errores, "confirmadas": confirmadas}


def probar(url=None, clave=None, sesion=None):
    """Comprueba la conexión y que la tabla exista, sin escribir nada. Devuelve (ok, mensaje en español)."""
    if url is None:
        url, clave = credenciales()
    url = base(url)
    if not url:
        return False, "Faltan los secretos SUPABASE_URL o SUPABASE_SECRET_KEY en GitHub."
    cabeceras = {"apikey": clave}
    if clave.startswith("eyJ"):
        cabeceras["Authorization"] = f"Bearer {clave}"
    try:
        columnas = ",".join(["id"] + contrato.COLUMNAS + contrato.EXTRAS)
        r = (sesion or requests).get(f"{url}/rest/v1/ofertas?select={columnas}&limit=1", headers=cabeceras, timeout=30)
    except requests.RequestException as e:
        return False, f"No se pudo conectar con {url}: {type(e).__name__}. Revisa SUPABASE_URL."
    if r.status_code == 200:
        return True, f"Lectura y columnas de «ofertas» correctas ({url}); la escritura se comprueba al sincronizar."
    detalle = f"Supabase respondió {r.status_code}: {r.text[:300]}"
    if r.status_code == 401 or "Invalid API key" in r.text or "No API key" in r.text:
        return False, f"Supabase rechazó la clave: usa la clave SECRETA (sb_secret_… o service_role), no la pública. {detalle}"
    if "42501" in r.text or "permission denied" in r.text:
        return False, ("La clave no tiene permiso sobre la tabla: vuelve a correr supabase/esquema.sql completo (al final "
                       f"da los permisos). {detalle}")
    if r.status_code == 404 or "PGRST205" in r.text or "does not exist" in r.text or "Could not find" in r.text:
        return False, ("La API de Supabase no ve la tabla «ofertas». Revisa: 1) que SUPABASE_URL sea la del mismo proyecto "
                       "donde creaste la tabla; 2) vuelve a correr supabase/esquema.sql completo (al final da permisos y "
                       "recarga la API); 3) en Project Settings → Data API, que la API esté activa y «public» esté en "
                       f"Exposed schemas. {detalle}")
    return False, f"Respuesta inesperada. {detalle}"


def exigir_conexion():
    """Producción requiere Supabase antes de recoger o marcar entregas; una prueba no escribe ni exige claves."""
    url, clave = credenciales()
    if not url or not clave:
        raise RuntimeError("Supabase es obligatorio: faltan SUPABASE_URL o SUPABASE_SECRET_KEY. No se inició la entrega.")
    if clave.startswith("sb_publishable_"):
        raise RuntimeError("Supabase requiere la clave secreta, no la pública. No se inició la entrega.")
    if not clave.startswith("sb_secret_"):
        import base64
        import json
        try:
            parte = clave.split(".")[1]
            rol = json.loads(base64.urlsafe_b64decode(parte + "=" * (-len(parte) % 4)))["role"]
        except (IndexError, KeyError, ValueError, TypeError):
            rol = None
        if rol != "service_role":
            raise RuntimeError("La entrega requiere sb_secret_ o la clave service_role; no se inició la entrega.")
    ok, mensaje = probar(url, clave)
    if not ok:
        raise RuntimeError("No se inició la entrega: " + mensaje)
    return mensaje


def exigir_catalogo(sesion=None):
    url, clave = credenciales()
    if not url or not clave:
        raise RuntimeError("Faltan credenciales de Supabase para el catálogo.")
    cabeceras = {"apikey": clave}
    if clave.startswith("eyJ"):
        cabeceras["Authorization"] = f"Bearer {clave}"
    columnas = "id,contract_version,datos,description_full,published_at,first_seen_at,last_seen_at,observed_at,status,closed_at,reason"
    r = (sesion or requests).get(f"{url}/rest/v1/catalogo_vacantes?select={columnas}&limit=1",
                                 headers=cabeceras, timeout=30)
    if r.status_code != 200:
        raise RuntimeError("Falta el catálogo v2 o no hay permisos. Aplicar supabase/migraciones/002_catalogo.sql.")
    r = (sesion or requests).get(f"{url}/rest/v1/entregas_diarias?select=vacante_id,delivery_date,role_id,match_grade,selected_at,snapshot&limit=1",
                                 headers=cabeceras, timeout=30)
    if r.status_code != 200:
        raise RuntimeError("Falta el registro de entregas v2. Aplicar supabase/migraciones/002_catalogo.sql.")


def subir_catalogo(filas, sesion=None, tabla="catalogo_vacantes"):
    url, clave = credenciales()
    if not url or not clave:
        return {"omitida": "sin credenciales de Supabase", "confirmadas": []}
    clave_id = "id" if tabla == "catalogo_vacantes" else "vacante_id"
    modo = "merge-duplicates" if tabla == "catalogo_vacantes" else "ignore-duplicates"
    cabeceras = {"apikey": clave, "Prefer": f"resolution={modo},return=minimal"}
    if clave.startswith("eyJ"):
        cabeceras["Authorization"] = f"Bearer {clave}"
    sesion = sesion or requests.Session()
    confirmadas, errores = [], []
    for inicio in range(0, len(filas), 100):
        lote = filas[inicio:inicio + 100]
        try:
            r = sesion.post(f"{url}/rest/v1/{tabla}?on_conflict={clave_id}", json=lote,
                             headers=cabeceras, timeout=60)
        except requests.RequestException as e:
            errores.append(type(e).__name__)
            continue
        if 200 <= r.status_code < 300:
            confirmadas.extend(f[clave_id] for f in lote)
        else:
            errores.append(f"HTTP {r.status_code}: catálogo no sincronizado")
    return {"filas": len(filas), "enviadas": len(confirmadas), "confirmadas": confirmadas, "errores": errores}


# SQL 021: cada llamada trabaja con un lote fijo y dice dónde seguir; así ninguna se acerca al límite de 8 s de la API
# aunque crezcan las ofertas o el catálogo. Lotes pequeños: 500 ofertas tardan ~0,1 s en PostgreSQL de pruebas.
LOTES_RECONCILIACION = (("reconciliar_referencias_lote", "", 5000), ("reconciliar_ofertas_lote", 0, 500))
# 1 dic: justo después de escribir miles de filas del catálogo (7.785 en la Bodega enfocada) el mismo lote que en
# reposo tarda 1,7 s pasó de 8 s dos veces seguidas (57014). Ante 57014 se repite EL MISMO tramo (mismo `desde`) con la
# mitad de filas tras una pausa creciente, hasta este mínimo y este número de reintentos en toda la reconciliación.
# Cualquier tamaño de lote deja el mismo estado final (SQL 021, probado en CI con lotes de 1, 2, 7 y mezclados). Tras un
# corte el tamaño reducido se mantiene a propósito hasta acabar ese tramo: volver a crecer gastaría reintentos si la
# lentitud dura; con ~3.000 ofertas, de a 125 son ~25 llamadas cortas.
MINIMO_LOTE = {"reconciliar_referencias_lote": 500, "reconciliar_ofertas_lote": 25}
REINTENTOS_POR_TIEMPO = 4


def reconciliar_ofertas(sesion=None, pausa=20):
    """Consolidar copias por lotes (SQL 021). Cada lote es transaccional e idempotente: un lote cancelado no deja
    cambios. Si Supabase lo corta por tiempo (57014) se reintenta el mismo tramo con la mitad de filas tras `pausa`,
    2×`pausa`… (hasta REINTENTOS_POR_TIEMPO en total); si aun así falla, el error sigue visible (AVERÍA) y no se
    insiste. Sin SQL 021 instalado se usa la función de una sola llamada."""
    import time
    archivadas, lotes, reintentos, resultado = 0, 0, 0, {}
    for funcion, desde, limite in LOTES_RECONCILIACION:
        cortes = []  # errores 57014 del tramo en curso
        while True:
            resultado = _reconciliar_una_vez(sesion, funcion, {"desde": desde, "limite": limite})
            if lotes == 0 and not cortes and _falta_funcion(resultado):
                return _lote_con_reintento(sesion, "reconciliar_ofertas", {}, pausa)
            if _por_tiempo(resultado) and reintentos < REINTENTOS_POR_TIEMPO:
                cortes += resultado["errores"]
                reintentos += 1
                time.sleep(pausa * reintentos)
                limite = max(MINIMO_LOTE[funcion], limite // 2)
                continue
            lotes += 1
            if resultado.get("errores"):  # lo de los lotes anteriores ya quedó confirmado y se informa
                return dict(resultado, errores=[*cortes, *resultado["errores"]], archivadas=archivadas, lotes=lotes,
                            **_anotar_reintentos(reintentos))
            cortes = []
            archivadas += int(resultado.get("archivadas") or 0)
            siguiente = resultado.get("siguiente")
            if siguiente is None:
                break
            if siguiente <= desde:
                return {"errores": ["Reconciliación no confirmada (el lote no avanzó)"], "archivadas": archivadas,
                        "lotes": lotes, **_anotar_reintentos(reintentos)}
            desde = siguiente
    final = {"archivadas": archivadas, "filas_unicas": resultado.get("filas_unicas"),
             "sin_identificar": resultado.get("sin_identificar"), "lotes": lotes}
    return dict(final, **_anotar_reintentos(reintentos))


def _anotar_reintentos(reintentos):
    return {"reintento_por_tiempo": True, "reintentos_por_tiempo": reintentos} if reintentos else {}


def _por_tiempo(resultado):
    return any("57014; tiempo_consulta" in str(e) for e in resultado.get("errores") or [])


def _falta_funcion(resultado):
    return any("PGRST202" in str(e) for e in resultado.get("errores") or [])


def _lote_con_reintento(sesion, funcion, cuerpo, pausa):
    """Función de una sola llamada (sin SQL 021): ante 57014, un único reintento anotado en `reintento_por_tiempo`."""
    resultado = _reconciliar_una_vez(sesion, funcion, cuerpo)
    if not _por_tiempo(resultado):
        return resultado
    import time
    time.sleep(pausa)
    segundo = _reconciliar_una_vez(sesion, funcion, cuerpo)
    if segundo.get("errores"):
        return dict(segundo, errores=[*resultado["errores"], *segundo["errores"]], reintento_por_tiempo=True)
    return dict(segundo, reintento_por_tiempo=True)


def _reconciliar_una_vez(sesion, funcion, cuerpo):
    url, clave = credenciales()
    cabeceras = {"apikey": clave}
    if clave and clave.startswith("eyJ"):
        cabeceras["Authorization"] = f"Bearer {clave}"
    try:
        r = (sesion or requests).post(f"{url}/rest/v1/rpc/{funcion}", headers=cabeceras, json=cuerpo, timeout=60)
        datos = r.json()
        if r.status_code != 200 or not isinstance(datos, dict):
            import re
            error = datos if isinstance(datos, dict) else {}
            codigo = str(error.get("code", ""))
            codigo = codigo if re.fullmatch(r"[A-Z0-9]{5,12}", codigo) else "sin_codigo"
            mensaje = str(error.get("message", "")).lower()
            motivos = {"ciclo de identidades": "ciclo_de_identidad", "referencias a ofertas": "referencias_externas",
                "archivo histórico no coincide": "archivo_no_coincide", "principal todavía no": "principal_pendiente"}
            clases = {"57014": "tiempo_consulta", "42501": "permisos", "PGRST202": "funcion_no_disponible"}
            clase = clases.get(codigo) or next((v for k,v in motivos.items() if k in mensaje), "error_servidor")
            return {"errores": [f"Reconciliación no confirmada (HTTP {r.status_code}; {codigo}; {clase})"]}
        return datos
    except (requests.RequestException, ValueError):
        return {"errores": ["No se pudo completar la reconciliación de ofertas únicas"]}


def _por_clave(sesion, url, cab, tabla, clave, params, error, tamano=1000):
    """P-12.4 (E-REN T4): TODAS las filas de `tabla` por páginas ordenadas por `clave` (única), cada una desde la
    última leída (keyset), como `panel.repositorio.paginar`. Antes se pedía con OFFSET (cada página recorría de nuevo
    las anteriores: O(n²) con el historial, que crece cada día) y una página con menos de `tamano` filas se tomaba por
    la última: si Supabase devuelve menos por respuesta (`max-rows`), la lectura se cortaba en silencio. Ahora solo una
    página vacía marca el final, y una respuesta rara, sin la clave o que no avanza es un error (`error`)."""
    ultimo = None
    while True:
        r = sesion.get(f"{url}/rest/v1/{tabla}", headers=cab, timeout=30,
                       params={**params, "order": clave, "limit": tamano,
                               **({clave: f"gt.{ultimo}"} if ultimo is not None else {})})
        filas = r.json() if r.status_code == 200 else None
        if not isinstance(filas, list) or len(filas) > tamano:
            raise RuntimeError(error)
        if not filas:
            return
        if clave not in filas[-1] or filas[-1][clave] == ultimo:
            raise RuntimeError(error)
        yield from filas
        ultimo = filas[-1][clave]


def _cabeceras():
    url, clave = credenciales()
    cab = {"apikey": clave}
    if clave and clave.startswith("eyJ"):
        cab["Authorization"] = f"Bearer {clave}"
    return url, cab


def leer_entregas(hoy, sesion=None):
    """Recuperar identidades sin cargar todo el histórico de descripciones; solo snapshots de hoy. P-12.4: por clave
    (keyset), sin OFFSET y sin cortar en una página corta."""
    url, cab = _cabeceras()
    sesion = sesion or requests.Session()
    memoria = {}
    for f in _por_clave(sesion, url, cab, "entregas_diarias", "vacante_id",
                        {"select": "vacante_id,delivery_date,enlace:snapshot->>enlace,"
                                   "enlace_directo:snapshot->>enlace_directo,aliases:snapshot->_enlaces,"
                                   "ids_fusionados:snapshot->_ids_fusionados"},
                        "No se pudo recuperar la memoria de entregas desde Supabase."):
        memoria[f["vacante_id"]] = f["delivery_date"]
        for identificador in f.get("ids_fusionados") or []:
            memoria[identificador] = f["delivery_date"]
        for enlace in [f.get("enlace"), f.get("enlace_directo"), *(f.get("aliases") or [])]:
            if enlace:
                memoria[contrato.url_limpia(enlace)] = f["delivery_date"]
    v1_hoy = set()
    for f in _por_clave(sesion, url, cab, "ofertas", "id", {"select": "id,offer_url,delivery_date"},
                        "No se pudo recuperar la memoria histórica v1 desde Supabase."):
        if f.get("offer_url"):
            memoria[contrato.url_limpia(f["offer_url"])] = f.get("delivery_date") or hoy
            if f.get("delivery_date") == hoy:
                v1_hoy.add(contrato.url_limpia(f["offer_url"]))
    lote = leer_lote(hoy, sesion)
    registradas = {contrato.url_limpia(u) for lista in lote["elegidas"].values() for v, _ in lista
                   for u in (v.get("enlace"), v.get("enlace_directo"), *v.get("_enlaces", [])) if u}
    lote["v1_sin_registro_hoy"] = sorted(v1_hoy - registradas)
    return memoria, lote


def leer_lote(hoy, sesion=None):
    """Solo la selección del día, también recuperable por la captura horaria sin archivos Git. P-12.4: completa por
    clave (antes `limit: 500` cortaba en silencio un lote de hasta 600, el techo)."""
    url, cab = _cabeceras()
    sesion = sesion or requests.Session()
    grados = {"exact": "exacto", "similar": "similar", "close": "cercano"}
    lote = {"fecha": hoy, "elegidas": {}}
    for f in _por_clave(sesion, url, cab, "entregas_diarias", "vacante_id",
                        {"select": "vacante_id,role_id,match_grade,selected_at,snapshot", "delivery_date": "eq." + hoy},
                        "No se pudo recuperar el lote diario desde Supabase.", tamano=500):
        v = dict(f["snapshot"], _capturada_entrega=f["selected_at"])
        lote["elegidas"].setdefault(f["role_id"], []).append((v, grados[f["match_grade"]]))
    return lote


if __name__ == "__main__":
    import sys
    ok, mensaje = probar()
    print(mensaje)
    sys.exit(0 if ok else 1)

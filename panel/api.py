"""Servidor del operador. Demostración explícita; producción cerrada sin autenticación."""
import argparse
from collections import Counter, defaultdict, deque
from datetime import date, timedelta
import hashlib
import hmac
import logging
import os
from pathlib import Path
import time
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
from starlette.concurrency import run_in_threadpool
from pydantic import ValidationError
import requests

from buscador import paises
from buscador.fuentes.publicaciones_apify import PREFIJOS
from buscador import registro
from panel import servicio
from panel.acciones import (AVISA_LLAVE, CLAVE_PEDIDA, ENFOQUE_COMPLETO, ENFOQUE_FALTANTES, ENFOQUE_PEDIDO,
                            desde_entorno as conexion_github)
from panel.modelos import AjusteOperador, BorrarCliente, ImportarClientes, CambioBorrador, Configuracion, Contacto, DecisionRevision, EstadoRegla, SubirRevision, Credenciales, EnVivo, Expansion, Guardar, Perfil, PedirBusqueda, PlantillaMensajes, Publicar, VistaPlantilla, VistaPrevia, explicar, parcial, solo_perfil
from panel.repositorio import ErrorRepositorio, RepositorioDemo, RepositorioSupabase, hoy, nombres
from panel.terminos import sugerir

RAIZ = Path(__file__).resolve().parent.parent
COOKIE_SESION, COOKIE_RENOVAR = "adaptia_session", "adaptia_renovar"
DIAS_RENOVACION = 30
# Hora estándar de países de fuera de la tabla propia donde suelen vivir clientes (EE. UU. y Canadá por la costa este).
UTC_FUERA = {"US": -5, "CA": -5, "GB": 0, "IE": 0, "PT": 0, "DE": 1, "FR": 1, "IT": 1, "NL": 1, "BE": 1, "CH": 1,
             "AT": 1, "AU": 10, "NZ": 12}


def _ciudades_por_pais():
    """{país: [ciudades]} con las principales de la tabla propia y las áreas metropolitanas (sin repetir)."""
    salida = {}
    for p in paises.datos()["paises"]:
        salida.setdefault(p["codigo"], []).extend(p.get("ciudades") or [])
    for ciudad, codigo in paises.areas_metropolitanas().items():
        salida.setdefault(codigo, []).append(ciudad)
    ruido = ("district", "distrito", "metropolitan", "metropolitana", "gran ", "greater", "caba", "area ")

    def limpias(nombres):
        unicas = sorted({x for x in nombres if len(x) > 2 and not any(r in x for r in ruido)}, key=len)
        # «bogota d c» sobra si ya está «bogota».
        return sorted(x.title() for i, x in enumerate(unicas) if not any(x.startswith(y + " ") for y in unicas[:i]))
    return {c: limpias(v)[:40] for c, v in salida.items()}


# P-12.10 (velocidad): POST que no cambian datos que muestren las pantallas (solo calculan, consultan o, al entrar y
# salir, tocan la sesión). No vacían las copias del servidor (antes `vista-previa`, que el formulario manda solo al
# editar Cargos y metas, obligaba a recalcular Vacantes y la bandeja).
SOLO_LECTURA = frozenset({"/api/vista-previa", "/api/estimacion-en-vivo", "/api/cargos/expandir", "/api/cargos/funciones",
                          "/api/clientes/importar/previa", "/api/auth/login", "/api/auth/logout",
                          "/api/por-confirmar/claude",  # P-21.30: solo lanza el flujo
                          "/api/borradores/plantilla/vista-previa"})  # P-21.42: solo arma un ejemplo
VIGENCIA_PENDIENTES = 300  # s; la búsqueda escribe la bandeja en otro proceso y 5 min bastan para verla
VIGENCIA_COBERTURA = 60  # s; P-12.4: la cobertura por persona lee todo el historial de cada persona
ESPERA_BORRADORES = 60     # s sin decisiones nuevas antes de rehacer los mensajes tras «Sirve»…
ESPERA_MAXIMA_BORRADORES = 120  # …pero nunca más de 2 min desde la primera decisión de la tanda
DIAS_MENSAJES = 3          # días anteriores que mira un borrador (`borradores.generar`, `dias_atras`)
# En `panel_ajustes`: hay mensajes por rehacer de hoy. Si el servidor se reinicia durante la espera, al arrancar se
# rehacen todos una vez (la lista de clientes pendientes vivía en memoria).
CLAVE_MENSAJES_PENDIENTES = "mensajes_por_rehacer"
# Métodos del repositorio que una decisión de la bandeja usa sin cambiar «Vacantes»: lecturas y escrituras de la
# bandeja y sus reglas. Cualquier otro (p. ej. guardar los títulos aprendidos, o uno nuevo) deja viejas todas las copias.
_SIN_EFECTO_EN_VACANTES = frozenset({
    "actualizar_revision", "guardar_regla", "guardar_revisiones", "resumir_revisiones", "vencer_revisiones",
    "ajuste", "asignadas_de", "base_ofertas", "borradores", "candidatas_por_confirmar", "candidatas_por_funciones",
    "catalogo_vigente", "clientes_de", "con_resumen", "config", "contactos", "contar", "contar_por_confirmar",
    "conteo_asignaciones", "conteo_dudosas", "decisiones_cargo", "decisiones_ubicacion", "descripciones", "ejecucion",
    "ejecuciones",
    "filas_catalogo", "leer_resumenes", "numeros", "ofertas_de", "operativa", "recibidas", "reglas", "resultados",
    "revisiones", "vacante", "vacantes_asignadas", "vacantes_por_cliente", "versiones", "ya_recibieron"})


class _DecisionAnotada:
    """P-12.10: el repositorio tal cual, anotando qué cambia una decisión de la bandeja para renovar solo las copias de
    los clientes afectados: los que reciben asignaciones nuevas y los que ya tienen esa vacante (su ficha del catálogo
    cambió). Cualquier método que no esté en `_SIN_EFECTO_EN_VACANTES` las renueva todas: si falla, falla hacia lo
    seguro (recalcular de más), nunca hacia mostrar algo viejo."""

    def __init__(self, repo):
        self._repo, self.clientes, self.vacantes, self.todas = repo, set(), set(), False

    def __getattr__(self, nombre):
        valor = getattr(self._repo, nombre)
        if callable(valor) and nombre not in _SIN_EFECTO_EN_VACANTES:
            self.todas = True
        return valor

    def crear_asignaciones(self, filas):
        filas = list(filas)
        self.clientes |= {str(f.get("cliente_id") or "") for f in filas}
        self.vacantes |= {str(f.get("vacante_id") or "") for f in filas}
        return self._repo.crear_asignaciones(filas)

    def actualizar_catalogo_datos(self, vacante_id, datos):
        self.vacantes.add(str(vacante_id))
        return self._repo.actualizar_catalogo_datos(vacante_id, datos)

    def archivar_catalogo(self, vacante_id, razon):
        self.vacantes.add(str(vacante_id))
        return self._repo.archivar_catalogo(vacante_id, razon)


PREFIJOS_MOSTRAR = {"1": "US", "44": "GB", "49": "DE", "33": "FR", "39": "IT", "351": "PT", "55": "BR", "31": "NL",
                    "41": "CH", "353": "IE", "61": "AU", "1809": "DO", "1829": "DO", "1849": "DO", "1787": "PR"}


def a_v8(estado):
    """Perfiles guardados con el contrato v6 se muestran ya convertidos a v8 (país de residencia y modalidades)."""
    for cfg in (estado.get("borrador"), (estado.get("publicada") or {}).get("configuracion")):
        if isinstance(cfg, dict) and cfg.get("perfiles"):
            try:
                # Contrato v30: el formulario edita filas; las de un perfil anterior se le entregan ya armadas.
                validados = [Perfil.model_validate(p) for p in cfg["perfiles"]]
                cfg["perfiles"] = [dict(p.model_dump(mode="json"), ubicaciones=[f.model_dump(mode="json") for f in p.filas])
                                   for p in validados]
            except ValueError:
                pass  # se devuelve tal cual: el panel lo marcará como incompleto
    return estado


def _cache_control(ruta, estado=200):
    """12.5: la API y los enlaces no se guardan; los archivos de `/assets/` llevan huella en el nombre (Vite), así que
    el navegador los guarda un año sin preguntar; el resto (index.html) se revalida siempre."""
    if ruta.startswith(("/api/", "/w/")):
        return "no-store"
    return "public, max-age=31536000, immutable" if ruta.startswith("/assets/") and estado in (200, 304) else "no-cache"


def crear_app(demo=False, repositorio=None, origen=None, operadores=None, acciones=None):
    app = FastAPI(title="Adaptia · Control de búsqueda", docs_url=None, redoc_url=None, openapi_url=None)
    origen = (origen or os.environ.get("PANEL_ORIGIN", "")).rstrip("/")
    operadores = operadores if operadores is not None else [x.strip().casefold() for x in os.environ.get("PANEL_OPERATOR_EMAILS", "").split(",") if x.strip()]
    if not demo and (not origen.startswith("https://") or not operadores):
        raise RuntimeError("El acceso real permanece cerrado: configura origen HTTPS y operador autorizado.")
    repo = repositorio or (RepositorioDemo(os.environ.get("PANEL_DEMO_FILE", "/tmp/adaptia-panel-demo/config.json")) if demo else RepositorioSupabase())
    intentos = defaultdict(deque)
    if not demo and hasattr(repo, "catalogo_vigente"):
        # Preparar la estimación al arrancar para que la primera visita no espere la lectura del catálogo.
        def precargar():
            try:
                repo.catalogo_vigente()
            except Exception as e:
                registro.aviso("api:50", e)
        import threading
        threading.Thread(target=precargar, daemon=True).start()
    app.state.repo, app.state.demo = repo, demo
    # «Buscar ahora»: la conexión con GitHub (o None, sin botón). Por defecto se lee del alojamiento.
    app.state.acciones = acciones if acciones is not None else conexion_github(demo)
    # Contrato v29: copias cortas en memoria. Cualquier escritura del panel (POST/PUT/PATCH/DELETE, salvo los POST de
    # `SOLO_LECTURA`) sube el sello e invalida los resultados guardados; la búsqueda nocturna corre en otro proceso y la
    # cubre la vigencia de 2 min.
    sello = [0]
    copias_resultados, copias_fichas = {}, {}
    # P-12.10: los resultados tienen su propio sello. Una decisión de la bandeja no lo sube: deja viejas solo las copias
    # de los clientes afectados (`marcas_cliente`); las demás escrituras las dejan viejas todas, como antes.
    sello_resultados, marcas_cliente, en_curso = [0], {}, Counter()
    # 18 nov (velocidad): copias cortas de lo que se lee en cada pantalla. `sello` cambia con cualquier escritura;
    # `sello_bandeja` con las escrituras que no son una decisión de la bandeja (una decisión retira su fila de la copia
    # de pendientes en vez de obligar a leerlas todas otra vez).
    sello_bandeja = [0]
    # Contrato v46 (velocidad de Mensajes): escribir un mensaje, un contacto o «Mi número» solo renueva las copias de
    # Mensajes, no los resultados, la configuración ni el historial (antes cada clic los vaciaba todos).
    sello_mensajes = [0]
    MENSAJES = {"borradores", "contactos", "operador", "asignadas"}
    RUTAS_MENSAJES = ("/api/borradores", "/api/contactos", "/api/ajustes/operador")
    copias, pendientes_copia = {}, {}
    sesiones = {}  # huella del token → (hasta, usuario); nunca el token en claro
    VIGENCIA_SESION = 60

    def _marca(nombre):
        return (sello[0], sello_mensajes[0]) if nombre in MENSAJES else sello[0]

    def _copia(nombre, clave, vigencia, fn):
        guardada = copias.get((nombre, clave))
        if guardada and guardada[0] == _marca(nombre) and time.monotonic() - guardada[1] < vigencia:
            return guardada[2]
        actual = _marca(nombre)
        valor = fn()
        if len(copias) > 300:
            copias.clear()
        copias[(nombre, clave)] = (actual, time.monotonic(), valor)
        return valor

    def _pendientes():
        """Pendientes de la bandeja, ligeras y ordenadas, en una copia de 5 min (P-12.10; antes 60 s)."""
        c = pendientes_copia
        if c and c["sello"] == sello_bandeja[0] and time.monotonic() - c["t"] < VIGENCIA_PENDIENTES:
            return c["filas"]
        actual = sello_bandeja[0]
        filas = sorted(repo.revisiones(estado="pendiente", ligera=True), key=lambda r: -(r.get("prioridad") or 0))
        pendientes_copia.clear()
        pendientes_copia.update(sello=actual, t=time.monotonic(), filas=filas)
        return filas

    def _comprobador():
        """Comprobar un enlace al momento (confirmar, subir el CSV de la bandeja, WhatsApp de un día anterior); la
        demostración no sale a internet."""
        if getattr(app.state, "comprobar", None):  # las pruebas ponen su propio comprobador
            return app.state.comprobar
        if demo:
            return None
        from buscador import verificar_enlaces
        return verificar_enlaces.comprobar

    def _resultados(cliente_id, fecha):
        """Resultados de un cliente en un día, en copia: 2 min el de hoy y 10 min los días anteriores."""
        vigencia = 600 if fecha and fecha < hoy() else 120
        clave = (cliente_id or "", fecha or "")
        guardado = copias_resultados.get(clave)
        if guardado and guardado[0] == _marca_resultados(clave[0]) and time.monotonic() - guardado[1] < vigencia:
            return guardado[2]
        actual = _marca_resultados(clave[0])  # antes de calcular: lo que cambie mientras tanto la deja vieja
        en_curso[clave[0]] += 1
        try:
            valor = servicio.resultados(repo, cliente_id, fecha)
        finally:
            en_curso[clave[0]] -= 1
        if len(copias_resultados) > 200:
            copias_resultados.clear()
        copias_resultados[clave] = (actual, time.monotonic(), valor)
        return valor

    def _marca_resultados(cliente):
        return sello_resultados[0], marcas_cliente.get(cliente, 0)

    def _renovar_resultados(anotada):
        """Tras una decisión: deja viejas solo las copias de los clientes afectados (y la de «sin cliente», que muestra
        el primero) y las que se estén calculando ahora (pudieron leer la ficha de antes). Si la decisión cambió algo
        que mira a todos, las deja viejas todas."""
        if anotada.todas:
            sello_resultados[0] += 1
            return
        afectados = {"", *anotada.clientes, *(c for c, n in list(en_curso.items()) if n > 0)}
        if anotada.vacantes:
            for (cliente, _), (_, _, valor) in list(copias_resultados.items()):
                if any(v.get("id") in anotada.vacantes for v in valor.get("vacantes") or []):
                    afectados.add(cliente)
        for cliente in afectados:
            marcas_cliente[cliente] = marcas_cliente.get(cliente, 0) + 1

    def _clientes_con(vacantes):
        """Clientes que tienen alguna de esas vacantes en las búsquedas de los días que mira un borrador (solo ids, una
        lectura ligera por día). None si no se pudo saber: entonces se rehacen todos, como antes."""
        if not vacantes:
            return set()
        try:
            dias = {(date.fromisoformat(hoy()) - timedelta(days=d)).isoformat() for d in range(DIAS_MENSAJES + 1)}
            salida = set()
            for e in repo.ejecuciones() or []:
                if str(e.get("fecha") or "")[:10] in dias:
                    salida |= {c for c, ids in repo.vacantes_por_cliente(e["id"]).items() if set(ids) & vacantes}
            return salida
        except Exception as e:  # noqa: BLE001 — sin el dato se rehacen todos (lo de siempre)
            registro.aviso("api:borradores-clientes", e)
            return None

    # Los borradores de WhatsApp se rehacen en segundo plano después de confirmar en la bandeja: la decisión responde
    # al momento. P-12.10: se espera `ESPERA_BORRADORES` sin decisiones nuevas (como mucho `ESPERA_MAXIMA_BORRADORES`)
    # y se rehacen una vez, en un hilo, solo los de los clientes afectados: los que recibieron asignaciones y los que
    # ya tenían esas vacantes (antes los de todos, de a cuatro, compitiendo con las pantallas). Empieza después de dejar
    # viejas sus copias (`_renovar_resultados`), así no lee resultados de antes. Si antes se lee o se usa el mensaje de
    # un cliente pendiente (`_mensajes_al_dia`), el suyo se rehace en ese momento y sale de la tanda.
    import threading
    regenerar = {"clientes": set(), "vacantes": set(), "todos": False, "hasta": 0.0, "primera": 0.0,
                 "corriendo": False, "hechos": set(), "version": 0}
    cerrojo_regenerar = threading.Lock()
    # Las pruebas pueden cambiar la espera, el reloj y la forma de esperar.
    app.state.espera_borradores, app.state.reloj, app.state.dormir = ESPERA_BORRADORES, time.monotonic, time.sleep

    def _hay_pendientes():
        return bool(regenerar["clientes"] or regenerar["vacantes"] or regenerar["todos"])

    def _anotar_pendientes(hay):
        """Deja escrito (o borra) que hay mensajes de hoy por rehacer, para no perderlos si el servidor se reinicia."""
        try:
            repo.guardar_ajuste(CLAVE_MENSAJES_PENDIENTES, {"fecha": hoy()} if hay else {})
        except Exception as e:  # noqa: BLE001 — solo protege un reinicio; la tanda sigue en memoria
            registro.aviso("api:mensajes-pendientes", e)

    def _objetivo(clientes, vacantes, todos):
        """Clientes cuyo mensaje cambia (None = todos)."""
        otros = None if todos else _clientes_con(vacantes)
        return None if otros is None else clientes | otros

    def _rehacer_borradores():
        from panel import borradores as b
        while True:
            with cerrojo_regenerar:
                falta = regenerar["hasta"] - app.state.reloj()
                if falta <= 0:
                    clientes, vacantes, todos = regenerar["clientes"], regenerar["vacantes"], regenerar["todos"]
                    hechos = regenerar["hechos"]
                    regenerar.update(clientes=set(), vacantes=set(), todos=False, hechos=set())
                    if not (clientes or vacantes or todos):
                        regenerar["corriendo"] = False
                        return
            if falta > 0:
                app.state.dormir(falta)
                continue
            try:
                objetivo = _objetivo(clientes, vacantes, todos)
                if objetivo is None:
                    b.generar(repo, resultados=_resultados, excluir=hechos, hilos=1)
                elif objetivo - hechos:
                    b.generar(repo, resultados=_resultados, clientes=objetivo - hechos, hilos=1)
            except Exception as e:  # noqa: BLE001 — la decisión ya quedó guardada; el borrador se rehace la próxima vez
                registro.aviso("api:borradores", e)
            sello_mensajes[0] += 1
            with cerrojo_regenerar:
                terminada = not _hay_pendientes()
            if terminada:
                _anotar_pendientes(False)

    def _mensajes_al_dia(cliente=None, fecha=None):
        """Antes de leer o usar un mensaje de hoy: si una decisión dejó pendiente el de ese cliente (sin cliente, los de
        todos los pendientes), se rehace ya, en esta petición, y sale de la tanda. El resto sigue esperando."""
        from panel import borradores as b
        if fecha and fecha != hoy():
            return
        with cerrojo_regenerar:
            if not _hay_pendientes():
                return
            clientes, vacantes, todos = set(regenerar["clientes"]), set(regenerar["vacantes"]), regenerar["todos"]
            hechos, version = set(regenerar["hechos"]), regenerar["version"]
        pendientes = _objetivo(clientes, vacantes, todos)
        if cliente is None:
            objetivo = pendientes
        else:
            objetivo = {cliente} if pendientes is None or cliente in pendientes else set()
        if objetivo is not None:
            objetivo -= hechos
            if not objetivo:
                return
        try:
            b.generar(repo, resultados=_resultados, clientes=objetivo, excluir=hechos, hilos=1)
        except Exception as e:  # noqa: BLE001 — se muestra lo guardado; la tanda lo vuelve a intentar
            registro.aviso("api:borradores-al-dia", e)
            return
        sello_mensajes[0] += 1
        with cerrojo_regenerar:
            if regenerar["version"] != version:
                return  # llegó otra decisión mientras tanto: la tanda rehace lo que haga falta
            if objetivo is not None:
                regenerar["clientes"] -= objetivo
                regenerar["hechos"] |= objetivo
                return
            regenerar.update(clientes=set(), vacantes=set(), todos=False, hechos=set())
        _anotar_pendientes(False)

    def pedir_borradores(anotada, clientes=None):
        clientes = {str(c) for c in (anotada.clientes if clientes is None else clientes) if c}
        if not clientes and not anotada.todas:
            return
        with cerrojo_regenerar:
            ahora = app.state.reloj()
            empieza = not _hay_pendientes()
            if empieza:
                regenerar["primera"] = ahora  # empieza una tanda
            regenerar["clientes"] |= clientes
            regenerar["vacantes"] |= anotada.vacantes
            regenerar["todos"] |= anotada.todas
            regenerar["hechos"] = set()  # la decisión nueva puede cambiar también lo ya rehecho
            regenerar["version"] += 1
            regenerar["hasta"] = min(ahora + app.state.espera_borradores,
                                     regenerar["primera"] + max(app.state.espera_borradores, ESPERA_MAXIMA_BORRADORES))
            lanzar = not regenerar["corriendo"]
            regenerar["corriendo"] = True
        if empieza:
            _anotar_pendientes(True)
        if not lanzar:
            return
        app.state.hilo_borradores = threading.Thread(target=_rehacer_borradores, name="rehacer-borradores", daemon=True)
        app.state.hilo_borradores.start()

    app.state.pedir_borradores = pedir_borradores

    class _TodosPendientes:
        clientes, vacantes, todas = set(), set(), True

    class _Clientes:
        vacantes, todas = set(), False

        def __init__(self, clientes):
            self.clientes = clientes

    def _retomar_pendientes():
        """Al arrancar: si el servidor se reinició con mensajes de hoy por rehacer, se rehacen todos una vez."""
        try:
            if (repo.ajuste(CLAVE_MENSAJES_PENDIENTES, {}) or {}).get("fecha") == hoy():
                pedir_borradores(_TodosPendientes())
        except Exception as e:  # noqa: BLE001 — sin el dato, se rehacen con la próxima decisión
            registro.aviso("api:retomar-mensajes", e)
    threading.Thread(target=_retomar_pendientes, name="retomar-mensajes", daemon=True).start()

    def _usuario(token):
        huella = hashlib.sha256(token.encode()).hexdigest()
        guardado = sesiones.get(huella)
        if guardado and guardado[0] > time.monotonic():
            return guardado[1]
        r = repo.sesion.get(repo.url + "/auth/v1/user", headers={**repo.cabeceras, "Authorization": "Bearer " + token},
                            timeout=15)
        usuario = r.json() if r.status_code == 200 else {}
        if _autorizado(usuario):  # solo se guarda un acceso válido; uno rechazado se vuelve a preguntar
            if len(sesiones) > 100:
                sesiones.clear()
            sesiones[huella] = (time.monotonic() + VIGENCIA_SESION, usuario)
        return usuario

    def _autorizado(usuario):
        return usuario.get("email", "").casefold() in operadores and bool(usuario.get("email_confirmed_at"))

    def _renovar(renovacion):
        """Contrato v31: tokens nuevos de Supabase con el token de renovación, o None."""
        if not renovacion or len(renovacion) > 512:
            return None
        r = repo.sesion.post(repo.url + "/auth/v1/token", params={"grant_type": "refresh_token"},
                             headers=repo.cabeceras, json={"refresh_token": renovacion}, timeout=15)
        datos = r.json() if r.status_code == 200 else {}
        return datos if datos.get("access_token") and datos.get("refresh_token") else None

    def _poner_cookies(response, datos):
        response.set_cookie(COOKIE_SESION, datos["access_token"],
                            max_age=min(int(datos.get("expires_in", 3600)), 3600),
                            httponly=True, secure=True, samesite="strict", path="/")
        # Solo viaja a /api/ y nunca la lee el navegador; dura 30 días o hasta «Cerrar sesión».
        response.set_cookie(COOKIE_RENOVAR, datos["refresh_token"], max_age=DIAS_RENOVACION * 86400,
                            httponly=True, secure=True, samesite="strict", path="/api/")

    @app.middleware("http")
    async def proteccion(request: Request, siguiente):
        if request.url.path.startswith("/api/"):
            if request.method not in {"GET", "HEAD", "OPTIONS"}:
                esperado = str(request.base_url).rstrip("/") if demo else origen
                if request.headers.get("origin", "") != esperado:
                    return JSONResponse({"detail": "Origen no permitido."}, status_code=403)
                try:
                    longitud = int(request.headers.get("content-length", "0"))
                except ValueError:
                    return JSONResponse({"detail": "Petición no válida."}, status_code=400)
                if longitud > 1_000_000:
                    return JSONResponse({"detail": "La petición es demasiado grande."}, status_code=413)
        publicas = {"/api/session", "/api/auth/login", "/api/auth/logout", "/api/health"}
        renovada = None
        if request.url.path.startswith("/api/") and not demo and request.url.path not in publicas:
            token = request.cookies.get(COOKIE_SESION, "")
            try:
                usuario = await run_in_threadpool(_usuario, token) if token else {}
                if not _autorizado(usuario):
                    # Contrato v31: la sesión no vence a la hora; se renueva sola con el token de renovación hasta
                    # «Cerrar sesión». El usuario renovado se vuelve a comprobar (operador y correo confirmado).
                    renovada = await run_in_threadpool(_renovar, request.cookies.get(COOKIE_RENOVAR, ""))
                    if not renovada or not _autorizado(renovada.get("user") or {}):
                        texto = "Inicia sesión para continuar." if not token else "Sesión vencida o acceso no autorizado."
                        return JSONResponse({"detail": texto}, status_code=401)
            except (requests.RequestException, ValueError):
                return JSONResponse({"detail": "No se pudo verificar la sesión."}, status_code=503)
        escribe = request.url.path.startswith("/api/") and request.method not in {"GET", "HEAD", "OPTIONS"} \
            and request.url.path not in SOLO_LECTURA
        # Una decisión de la bandeja no obliga a releer todas las pendientes: retira sus filas de la copia (abajo).
        decision = escribe and request.url.path.startswith("/api/revisiones/") and request.url.path.count("/") == 3 \
            and request.url.path not in {"/api/revisiones/cargar", "/api/revisiones/csv"}
        mensajes = escribe and request.url.path.startswith(RUTAS_MENSAJES)
        general = escribe and not mensajes
        sello[0] += general
        sello_mensajes[0] += mensajes
        sello_bandeja[0] += general and not decision
        sello_resultados[0] += general and not decision  # una decisión renueva solo sus clientes (decidir_revision)
        inicio = time.monotonic()
        response = await siguiente(request)
        duracion = (time.monotonic() - inicio) * 1000
        sello[0] += general
        sello_mensajes[0] += mensajes
        sello_bandeja[0] += general and not decision
        sello_resultados[0] += general and not decision
        if request.url.path.startswith("/api/"):
            response.headers["Server-Timing"] = f"app;dur={duracion:.0f}"
            if duracion > 3000:  # solo la ruta y el tiempo: nunca datos de clientes
                registro.aviso("api:lenta", RuntimeError(f"{request.method} {request.url.path} {duracion:.0f} ms"))
        if renovada:
            _poner_cookies(response, renovada)
        response.headers.update({"X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin",
            "X-Frame-Options": "DENY", "Cache-Control": _cache_control(request.url.path, response.status_code),
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; font-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"})
        if not demo:  # OWASP ASVS 14.4.5 (PR 1.5): el navegador usa siempre HTTPS con el panel real
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    # 12.5 (panel barato): JSON y JS comprimidos (÷3–4 con mala red). Va por fuera de todo: comprime la respuesta final.
    app.add_middleware(GZipMiddleware, minimum_size=1000)

    @app.exception_handler(ErrorRepositorio)
    async def error_repo(_, exc):
        return JSONResponse({"detail": exc.mensaje}, status_code=exc.estado)

    @app.exception_handler(ValueError)
    async def error_datos(_, exc):
        # Excepciones de validación propias: no incluir datos completos ni mensajes SQL.
        mensaje = str(exc) if not isinstance(exc, ValidationError) else "Revisa los campos indicados."
        return JSONResponse({"detail": mensaje[:240]}, status_code=422)

    @app.exception_handler(RequestValidationError)
    async def error_peticion(_, exc):
        errores = [{"campo": ".".join(map(str, e["loc"][1:])), "mensaje": e["msg"].removeprefix("Value error, ")}
                   for e in exc.errors()]
        return JSONResponse({"detail": "Revisa la configuración.", "errores": errores}, status_code=422)

    @app.get("/api/health")
    def salud():
        return {"estado": "ok", "modo": "demostracion" if demo else "privado"}

    @app.get("/api/session")
    def session(request: Request):
        # Contrato v31: con solo el token de renovación la sesión sigue abierta; la próxima consulta la renueva.
        return {"demo": demo, "sesion": demo or bool(request.cookies.get(COOKIE_SESION) or request.cookies.get(COOKIE_RENOVAR)),
                "paises": [{"codigo": p["codigo"], "nombre": p["nombre"]} for p in paises.datos()["cubiertos"]],
                # Contrato v23: todos los países, para residencia, mudanza y permiso legal.
                "paises_mundo": [{"codigo": x["codigo"], "nombre": x["nombre"]} for x in paises.mundo()["lista"]],
                # Contrato v30: la bandera junto al WhatsApp (solo para mostrar; +1 se muestra como EE. UU.).
                "prefijos": {**PREFIJOS, **PREFIJOS_MOSTRAR},
                # PR 3 de la sesión de prueba (17 nov): ciudades principales por país (primero el país, luego la
                # ciudad) y la hora de cada país para decir «2 h menos que donde vive».
                "ciudades_por_pais": _ciudades_por_pais(),
                "utc_paises": {**UTC_FUERA, **paises.datos()["utc"]}}

    @app.post("/api/auth/login")
    async def login(request: Request, body: Credenciales):
        if demo:
            return {"demo": True}
        ip = request.client.host if request.client else "desconocido"
        ahora = time.monotonic()
        cola = intentos[ip]
        while cola and ahora - cola[0] > 900:
            cola.popleft()
        if len(cola) >= 8:
            raise HTTPException(429, "Demasiados intentos. Espera unos minutos.")
        cola.append(ahora)
        email, password = body.email.strip(), body.password
        if email.casefold() not in operadores or not 1 <= len(password) <= 256:
            raise HTTPException(401, "No se pudo iniciar sesión.")
        try:
            r = await run_in_threadpool(repo.sesion.post, repo.url + "/auth/v1/token", params={"grant_type": "password"},
                headers=repo.cabeceras, json={"email": email, "password": password}, timeout=20)
            datos = r.json()
            if r.status_code != 200 or not datos.get("access_token") or not (datos.get("user") or {}).get("email_confirmed_at"):
                raise HTTPException(401, "No se pudo iniciar sesión.")
        except (requests.RequestException, ValueError):
            raise HTTPException(503, "No se pudo verificar el acceso.") from None
        response = JSONResponse({"sesion": True})
        if datos.get("refresh_token"):
            _poner_cookies(response, datos)
        else:
            response.set_cookie(COOKIE_SESION, datos["access_token"], max_age=min(int(datos.get("expires_in", 3600)), 3600),
                                httponly=True, secure=True, samesite="strict", path="/")
        return response

    @app.post("/api/auth/logout")
    def logout(request: Request):
        anulada = True
        if not demo:
            # Contrato v31: también se anula la renovación en Supabase (todas las sesiones de ese usuario). Si el
            # acceso ya venció, primero se obtiene uno nuevo con la renovación para poder anularla.
            token = request.cookies.get(COOKIE_SESION, "")
            renovacion = request.cookies.get(COOKIE_RENOVAR, "")
            try:
                if renovacion and (not token or not _usuario(token)):
                    token = (_renovar(renovacion) or {}).get("access_token", "")
                if token:
                    r = repo.sesion.post(repo.url + "/auth/v1/logout", params={"scope": "global"},
                                         headers={**repo.cabeceras, "Authorization": "Bearer " + token}, timeout=10)
                    anulada = r.status_code in (200, 204)
                else:
                    anulada = not renovacion
            except (requests.RequestException, ValueError) as e:
                anulada = False
                registro.aviso("api:logout", e)
            if not anulada:
                registro.aviso("api:logout", RuntimeError("no se pudo anular la renovación en Supabase"))
        # La salida anula todas las sesiones del usuario en Supabase («global»): se olvidan todas las copias de acceso,
        # también la que la comprobación de arriba pudo volver a guardar.
        sesiones.clear()
        response = JSONResponse({"sesion": False, "anulada": anulada})
        response.delete_cookie(COOKIE_SESION, path="/", secure=not demo, httponly=True, samesite="strict")
        response.delete_cookie(COOKIE_RENOVAR, path="/api/", secure=not demo, httponly=True, samesite="strict")
        return response

    @app.get("/api/config")
    def config():
        return a_v8(repo.config())

    def _avisos_cobertura(anterior, nueva):
        """8.1: países nuevos sin fuente local, para avisar al operador al guardar. Nunca impide guardar."""
        from panel import huecos
        try:
            return huecos.aviso_al_guardar(anterior, nueva)
        except Exception as e:  # noqa: BLE001 - el aviso es una ayuda; lo guardado no depende de él
            registro.aviso("api:avisos-cobertura", e)
            return []

    def _borrador_anterior():
        try:
            return repo.config().get("borrador")
        except ErrorRepositorio as e:  # sin lo anterior, se avisa de todos los países sin fuente local
            registro.aviso("api:config-anterior", e)
            return None

    @app.put("/api/config")
    def guardar(body: Guardar):
        nueva = body.configuracion.model_dump(mode="json")
        anterior = _borrador_anterior()
        r = repo.guardar(body.revision, nueva)
        avisos = _avisos_cobertura(anterior, nueva)
        return {**r, "avisos_cobertura": avisos} if isinstance(r, dict) else r

    # Importar clientes desde un CSV (15 nov): vista previa sin guardar, e importación todo o nada.
    @app.get("/api/clientes/plantilla.csv")
    def plantilla_clientes():
        from fastapi.responses import Response
        from panel import importar
        return Response(importar.plantilla(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="plantilla-clientes.csv"'})

    @app.post("/api/clientes/importar/previa")
    def previa_importar(body: ImportarClientes):
        from panel import importar
        r = importar.previa(repo.config()["borrador"], body.contenido, body.actuales)
        return {k: v for k, v in r.items() if k not in ("configuracion", "contactos", "_borrados")}

    @app.post("/api/clientes/importar")
    def importar_clientes(body: ImportarClientes):
        from panel import importar
        if body.revision is None:
            raise HTTPException(422, "Falta la revisión de la configuración.")
        anterior = _borrador_anterior()
        r = importar.importar(repo, body.revision, body.contenido, body.actuales, body.confirmacion)
        estado = repo.config()
        return {**r, "estado": a_v8(estado), "avisos_cobertura": _avisos_cobertura(anterior, estado.get("borrador"))}

    @app.post("/api/clientes/{cliente_id}/borrar")
    def borrar_cliente(cliente_id: UUID, body: BorrarCliente):
        from panel import importar
        if body.confirmacion.strip().upper() != "BORRAR":
            raise HTTPException(422, "Escribe BORRAR para confirmar.")
        importar.borrar_cliente(repo, body.revision, str(cliente_id))
        return {"borrado": True, "estado": a_v8(repo.config())}

    @app.post("/api/config/publicar")
    def publicar(body: Publicar):
        return repo.publicar(body.revision)

    @app.get("/api/yo")
    def yo(request: Request):
        """Sesión de prueba (17 nov): el nombre de quien inició sesión, para mostrarlo arriba. Solo a esa persona."""
        if demo:
            return {"nombre": "Operador de prueba", "correo": ""}
        token = request.cookies.get(COOKIE_SESION, "")
        try:
            u = _usuario(token) if token else {}
        except (requests.RequestException, ValueError):
            u = {}
        datos = u.get("user_metadata") or {}
        correo = u.get("email", "")
        nombre = datos.get("full_name") or datos.get("name") or correo.split("@")[0].replace(".", " ").title()
        return {"nombre": nombre, "correo": correo}

    @app.get("/api/cobertura")
    def ver_cobertura():
        """Contrato v37: cobertura por persona (panel privado). 8.1: con la tabla «Huecos por país» (solo aquí: nunca en
        mensajes, logs, `publicado` ni reportes). P-12.4 (E-REN T4): en una copia de 60 s (antes cada visita leía todo
        el historial de cada persona); cualquier escritura del panel la deja vieja, como las demás copias."""
        from panel import huecos
        from panel.ejecutor import validar_version
        fecha = hoy()

        def calcular():
            cob = servicio.cobertura(repo, fecha)
            if cob.get("sin_configuracion"):
                return {**cob, "huecos": []}
            try:
                tabla = huecos.por_pais(cob, validar_version(repo.operativa(fecha)))
            except Exception as e:  # noqa: BLE001 - la cobertura por persona se muestra aunque la tabla falle
                registro.aviso("api:huecos-por-pais", e)
                tabla = []
            return {**cob, "huecos": tabla}
        return _copia("cobertura", fecha, VIGENCIA_COBERTURA, calcular)

    @app.post("/api/cargos/expandir")
    def expandir(body: Expansion):
        return sugerir(body.cargo, consultar_esco=not body.rapido,
                       definicion=body.model_dump(include={"terminos_exactos", "terminos_similares", "terminos_excluidos"}))

    @app.post("/api/cargos/funciones")
    def proponer_funciones(body: dict):
        # Contrato v25: el cargo tal como está en el borrador (nombre y términos); no guarda nada.
        cargo = {"nombre": str(body.get("nombre") or "")[:120],
                 "terminos_exactos": [str(x)[:120] for x in body.get("terminos_exactos") or []][:30],
                 "terminos_similares": [str(x)[:120] for x in body.get("terminos_similares") or []][:30],
                 "terminos_excluidos": [str(x)[:120] for x in body.get("terminos_excluidos") or []][:30]}
        if len(cargo["nombre"].strip()) < 2:
            raise HTTPException(422, "Escribe el nombre del cargo.")
        return servicio.proponer_funciones(repo, cargo)

    @app.post("/api/vista-previa")
    def vista_previa(body: VistaPrevia):
        try:
            cfg = Configuracion.model_validate(body.configuracion)
        except ValueError as e:  # incluye ValidationError: borrador a medio editar
            # Se estima lo que sí está completo; cada perfil pendiente dice qué le falta (sección 7a, 13 nov).
            cfg, incompletos = parcial(body.configuracion)
            if cfg is None:
                return {"incompleto": True, "motivo": explicar(e)}
            return {**servicio.vista_previa(repo, cfg), "incompletos": incompletos}
        return servicio.vista_previa(repo, cfg)

    @app.post("/api/estimacion-en-vivo")
    def en_vivo(body: EnVivo):
        # Solo el perfil, su cliente y su cargo: el resto del borrador puede estar a medio editar (sección 4, 13 nov).
        try:
            cfg = solo_perfil(body.configuracion, body.perfil_id)
        except ValueError as e:  # incluye ValidationError
            return {"incompleto": True, "motivo": explicar(e)}
        return servicio.estimacion_en_vivo(repo, cfg, body.perfil_id)

    @app.get("/api/contactos")
    def leer_contactos():
        return {c["cliente_id"]: {k: c.get(k) for k in ("telefono", "nombre_saludo", "consentimiento")}
                for c in repo.contactos()}

    @app.put("/api/contactos/{cliente_id}")
    def guardar_contacto(cliente_id: UUID, body: Contacto):
        return repo.guardar_contacto(str(cliente_id), body.model_dump())

    @app.delete("/api/contactos/{cliente_id}")
    def borrar_contacto(cliente_id: UUID):
        repo.borrar_contacto(str(cliente_id))
        return {"borrado": True}

    @app.get("/api/borradores")
    def leer_borradores(fecha: str | None = None):
        from panel import borradores as b
        fecha = fecha or hoy()
        _mensajes_al_dia(fecha=fecha)
        contactos = {c["cliente_id"]: c for c in _copia("contactos", "", 30, repo.contactos)}
        de_hoy = _asignadas_hoy(fecha)
        salida = []
        for x in _copia("borradores", fecha, 20, lambda: repo.borradores(fecha=fecha)):
            c = contactos.get(x["cliente_id"])
            ids = x.get("vacantes", [])
            # Contrato v46: cuántas son de la búsqueda de hoy y cuántas de días anteriores (caso Juan, 18 nov).
            hoy_n = len(set(ids) & de_hoy.get(x["cliente_id"], set())) if de_hoy is not None else len(ids)
            salida.append({**x, "enlace": b.enlace_whatsapp(c["telefono"], x["texto"]) if c else "",
                           "pocas": len(ids) < b.MINIMO, "de_hoy": hoy_n, "anteriores": len(ids) - hoy_n})
        return {"fecha": fecha, "borradores": salida}

    def _asignadas_hoy(fecha):
        """{cliente: vacantes asignadas en la búsqueda de ese día}, o None si no se puede saber (todas cuentan de hoy)."""
        try:
            ejecucion = next((e for e in _copia("ejecuciones", "", 30, repo.ejecuciones) if e.get("fecha") == fecha), None)
            if not ejecucion:
                return {}
            return _copia("asignadas", str(ejecucion["id"]), 60, lambda: repo.vacantes_por_cliente(str(ejecucion["id"])))
        except Exception as e:  # noqa: BLE001 — el dato solo aclara; sin él, la lista sigue igual
            registro.aviso("api:asignadas", e)
            return None

    # Contrato v31: el número del operador y «Mandarme todos a mi WhatsApp».
    @app.get("/api/ajustes/operador")
    def leer_operador():
        return {"telefono": (_copia("operador", "", 20, lambda: repo.ajuste("operador", {})) or {}).get("telefono", "")}

    @app.put("/api/ajustes/operador")
    def guardar_operador(body: AjusteOperador):
        repo.guardar_ajuste("operador", body.model_dump())
        return body.model_dump()

    @app.get("/api/borradores/para-mi")
    def borradores_para_mi(request: Request):
        """Contrato v46: un solo mensaje a «Mi número», con un enlace corto por cliente."""
        from panel import borradores as b
        fecha = hoy()  # los enlaces cortos valen solo el día de hoy
        _mensajes_al_dia()
        base = str(request.base_url) if demo else origen
        return b.para_operador(repo, base, fecha, contactos=_copia("contactos", "", 30, repo.contactos),
                               borradores=_copia("borradores", fecha, 20, lambda: repo.borradores(fecha=fecha)),
                               nombres=nombres(_copia("operativa", fecha, 30, lambda: repo.operativa(fecha))))

    # P-21.42 (R16 de Oscar): plantilla editable del mensaje, guardada en `panel_ajustes`.
    @app.get("/api/borradores/plantilla")
    def leer_plantilla():
        from panel import borradores as b
        guardada = b.leer_plantilla(repo)
        texto = guardada.get("texto") or b.PLANTILLA_DEFECTO
        return {"texto": texto, "defecto": b.PLANTILLA_DEFECTO, "personalizada": texto != b.PLANTILLA_DEFECTO,
                "variables": [{"nombre": k, "descripcion": v} for k, v in b.VARIABLES.items()]}

    @app.post("/api/borradores/plantilla/vista-previa")
    def vista_previa_plantilla(body: VistaPlantilla):
        from panel import borradores as b
        try:
            return {"texto": b.vista_previa(body.texto), "error": ""}
        except ValueError as e:
            return {"texto": "", "error": str(e)}

    @app.put("/api/borradores/plantilla")
    def guardar_plantilla(body: PlantillaMensajes):
        from panel import borradores as b
        try:
            nueva = b.validar_plantilla(body.texto)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        _mensajes_al_dia()  # lo que una decisión dejó por rehacer, con la plantilla de antes
        r = b.guardar_plantilla(repo, nueva, body.aplicar, hoy(), _resultados)
        sello_mensajes[0] += 1
        with cerrojo_regenerar:
            corriendo = regenerar["corriendo"]
        if corriendo and r["clientes"]:
            # El hilo que rehace mensajes pudo leer la plantilla vieja antes de guardar esta: se le piden otra vez
            # esos clientes, así lo último que escribe usa la nueva (revisión Thermos).
            pedir_borradores(_Clientes(set(r["clientes"])))
        return {"texto": nueva, "aplicar": body.aplicar, "rehechos": r["rehechos"], "conservados": r["conservados"]}

    @app.post("/api/borradores/generar")
    def generar_borradores():
        from panel import borradores as b
        return b.generar(repo, resultados=_resultados)

    @app.patch("/api/borradores/{borrador_id}")
    def cambiar_borrador(borrador_id: UUID, body: CambioBorrador):
        cambios = body.model_dump(exclude_none=True)
        if "texto" in cambios:
            cambios["editado"] = True
        cliente = next((x["cliente_id"] for x in repo.borradores(fecha=hoy()) if str(x.get("id")) == str(borrador_id)),
                       None)
        if cliente:
            _mensajes_al_dia(cliente)  # se cambia (o se marca enviado) el mensaje ya con la última decisión
        return repo.actualizar_borrador(str(borrador_id), cambios)

    # Contrato v16: bandeja «Por confirmar».
    @app.get("/api/revisiones")
    def leer_revisiones(pagina: int | None = None, por_pagina: int = 25, cliente_id: str | None = None):
        from panel import revision
        if cliente_id:
            UUID(cliente_id)
        if pagina is not None and (pagina < 1 or not 1 <= por_pagina <= 100):
            raise HTTPException(422, "Página no válida.")
        return _copia("revisiones", (pagina, por_pagina, cliente_id or ""), 20, lambda: revision.listar(
            repo, hoy(), pagina=pagina, por_pagina=por_pagina, cliente_id=cliente_id, todas=_pendientes(),
            version=_copia("operativa", hoy(), 60, lambda: repo.operativa(hoy()))))

    @app.post("/api/revisiones/cargar")
    def cargar_revisiones():
        from panel import revision
        return revision.iniciar_carga(repo, hoy())  # en segundo plano: el panel consulta el avance

    @app.get("/api/revisiones/cargar")
    def avance_revisiones():
        from panel import revision
        return revision.estado_carga()

    @app.get("/api/revisiones.csv")
    def descargar_revisiones():
        from fastapi.responses import Response
        from panel import revision
        return Response(revision.exportar_csv(repo, hoy()), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="por-confirmar-{hoy()}.csv"'})

    @app.get("/api/base.csv")
    def descargar_base(fecha: str | None = None, cliente: str | None = None, todo: bool = False):
        """CSV con el formato del contrato (reunión del 14 nov): general o de un cliente, de un día (hoy en Bogotá por
        defecto) o de toda la base."""
        import re
        from fastapi.responses import Response
        from panel import revision
        if fecha and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha):
            raise HTTPException(422, "La fecha debe tener el formato AAAA-MM-DD.")
        if cliente:
            UUID(cliente)  # un id que no es UUID responde 422 por el manejador de errores de validación
        dia = fecha or hoy()
        d = revision.exportar_base_detalle(repo, fecha=dia, cliente_id=cliente, todo=todo)
        nombre = "vacantes-" + ("base" if todo else dia) + ("-cliente" if cliente else "-todas") + ".csv"
        # P-24.5: lo que queda fuera, por motivo (también en el general); `X-Sin-Fila` suma posts y sin ficha.
        return Response(d["texto"], media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{nombre}"',
                                 "X-Incluidas": str(d["incluidas"]),
                                 "X-Omitidas-Sin-Confirmar": str(d["sin_confirmar"]),
                                 "X-Sin-Fila": str(d["posts"] + d["sin_fila"]), "X-Omitidas-Posts": str(d["posts"]),
                                 "X-Omitidas-Sin-Ficha": str(d["sin_fila"]), "X-Completadas": str(d["completadas"])})

    @app.get("/api/enlaces.csv")
    def descargar_enlaces(fecha: str | None = None, cliente: str | None = None, todo: bool = False):
        """P-24.5: «Todos los enlaces»: título, empresa, enlace y estado de todo lo asignado, con posts y dudosas
        marcadas. Archivo aparte: el CSV del contrato no cambia."""
        import re
        from fastapi.responses import Response
        from panel import revision
        if fecha and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha):
            raise HTTPException(422, "La fecha debe tener el formato AAAA-MM-DD.")
        if cliente:
            UUID(cliente)
        dia = fecha or hoy()
        texto, total = revision.exportar_enlaces(repo, fecha=dia, cliente_id=cliente, todo=todo)
        nombre = "enlaces-" + ("base" if todo else dia) + ("-cliente" if cliente else "-todas") + ".csv"
        return Response(texto, media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{nombre}"', "X-Total": str(total)})

    @app.post("/api/revisiones/csv")
    def subir_revisiones(body: SubirRevision):
        from panel import revision
        return revision.importar_csv(repo, body.contenido, comprobar=_comprobador())

    @app.get("/api/reglas")
    def leer_reglas():
        from panel import revision
        return revision.listar_reglas(repo)

    @app.post("/api/reglas/estado")
    def cambiar_regla(body: EstadoRegla):
        repo.actualizar_regla(body.texto, {"activa": body.activa})
        return {"texto": body.texto, "activa": body.activa}

    @app.post("/api/revisiones/{vacante_id}")
    def decidir_revision(vacante_id: str, body: DecisionRevision):
        from panel import revision
        if not 3 <= len(vacante_id) <= 80:
            raise HTTPException(422, "Vacante no reconocida.")
        anotada = _DecisionAnotada(repo)
        comprobar, diferidas = _comprobador(), []
        try:
            # P-21.34 (12.13): «Sirve» responde sin esperar la comprobación del enlace; se hace después, en un hilo.
            resultado = revision.decidir(anotada, vacante_id, body.decision, body.paises, body.aplicar_a_iguales,
                                         comprobar=comprobar, regenerar=False,
                                         diferir=diferidas if comprobar else None)
        finally:  # también si falló a mitad: lo que alcanzó a guardar ya cuenta
            _renovar_resultados(anotada)
            if diferidas:
                comprobar_en_segundo_plano(diferidas, comprobar)
        decididas = set(resultado.get("decididas") or [vacante_id])
        if pendientes_copia.get("filas") is not None:  # la copia sigue valiendo sin las filas ya decididas
            pendientes_copia["filas"] = [r for r in pendientes_copia["filas"] if r["vacante_id"] not in decididas]
        if body.decision == "sirve" and resultado.get("asignadas"):
            pedir_borradores(anotada)
        return resultado

    def comprobar_en_segundo_plano(tareas, comprobar):
        """P-21.34 (12.13): comprueba los enlaces de lo recién confirmado sin hacer esperar el clic. Al terminar deja
        viejas las copias de «Vacantes» de esos clientes (pasan de «comprobando» a lista, o a «por confirmar» con el
        motivo) y, si quedó verificada, pide rehacer su mensaje de WhatsApp (antes no entra en él)."""
        def correr():
            from panel import revision as revision_mod
            for tarea in tareas:  # una tarea que falla no deja a las demás «comprobando»
                anotada = _DecisionAnotada(repo)
                anotada.clientes |= set(tarea.get("clientes") or ())
                anotada.vacantes.add(tarea["vacante_id"])
                try:
                    ok = revision_mod.comprobar_asignada(anotada, tarea, comprobar)
                    _renovar_resultados(anotada)
                    if ok:
                        pedir_borradores(anotada)
                except Exception as e:  # noqa: BLE001 — la asignación ya quedó; la Captura horaria la comprueba
                    registro.aviso("api:comprobar-sirve", e)
        hilo = threading.Thread(target=correr, name="comprobar-sirve", daemon=True)
        app.state.hilo_comprobar = hilo
        hilo.start()

    # P-21.30: «Revisar con Claude» en «Por confirmar» (flujo por_confirmar_claude.yml con la suscripción del cliente).
    claude_visto = [None]

    @app.get("/api/por-confirmar/claude")
    def estado_revision_claude():
        """El botón aparece solo si el panel puede lanzar flujos y el token de Claude ya está configurado (lo anota el
        propio flujo al correr; ver TRASPASO_PASO_A_PASO). Devuelve la última corrida y lo que resolvió/dejó."""
        acciones = app.state.acciones
        if not acciones or not hasattr(acciones, "lanzar_claude"):
            return {"disponible": False}
        from panel.por_confirmar_ia import CLAVE_ESTADO
        anotado = repo.ajuste(CLAVE_ESTADO, {}) or {}
        if anotado.get("actualizado") != claude_visto[0]:
            # El flujo decidió en otro proceso: las copias en memoria de la bandeja y los resultados quedan viejas.
            claude_visto[0] = anotado.get("actualizado")
            sello[0] += 1
            sello_bandeja[0] += 1
            sello_resultados[0] += 1
        from panel.acciones import AccionesDemo
        if not (isinstance(acciones, AccionesDemo) or anotado.get("configurado")):
            return {"disponible": False}
        try:
            resumen = (acciones.resumen_claude() if hasattr(acciones, "resumen_claude")
                       else {"corrida": acciones.estado_claude()})
        except ErrorRepositorio as e:
            registro.aviso("api:claude", RuntimeError(e.mensaje))
            resumen = {"corrida": None}
        return {"disponible": True, **resumen, "ultima": anotado.get("ultima")}

    @app.post("/api/por-confirmar/claude")
    def lanzar_revision_claude():
        if not app.state.acciones or not hasattr(app.state.acciones, "lanzar_claude"):
            raise HTTPException(409, "El panel no puede lanzar la revisión con Claude.")
        return app.state.acciones.lanzar_claude()

    @app.get("/api/busqueda")
    def busqueda(cliente_id: UUID | None = None, perfil_id: UUID | None = None):
        """«Buscar ahora»: si el panel puede lanzar la búsqueda y si hay una en cola o corriendo. Con `cliente_id`
        (contrato v49), el plan de ese cliente; con `perfil_id` (P-21.11), el de ese perfil. Sin ninguno, además las
        opciones «Para todos» y «Solo los que van bajos» (`opciones`, P-21.11)."""
        if not app.state.acciones:
            return {"disponible": False}
        try:
            estado = app.state.acciones.estado()
        except ErrorRepositorio as e:  # el botón queda visible y dice por qué no se puede (el mensaje no lleva la llave)
            registro.aviso("api:busqueda", RuntimeError(e.mensaje))
            estado = {"en_curso": None, "ocupado": e.mensaje, "ultima_pedida": None}
        if perfil_id:
            return {"disponible": True, **estado, "plan": _plan_de("perfil", str(perfil_id))}
        plan = _plan(str(cliente_id) if cliente_id else "")
        if cliente_id:
            return {"disponible": True, **estado, "plan": plan}
        todos = {k: v for k, v in _plan_de("todos", "").items() if k != "perfiles"}  # los ids no van al navegador
        return {"disponible": True, **estado, "plan": plan, "opciones": {"todos": todos, "bajos": plan}}

    def _plan(cliente=""):
        """Contrato v45: qué hará «Buscar ahora» (copia de 60 s; cualquier escritura la renueva). Contrato v49: con un
        cliente, su plan; si no se puede pedir para él (no está en la configuración en uso), «nada» con el motivo."""
        try:
            return _copia("plan-busqueda", cliente, 60,
                          lambda: servicio.plan_busqueda(repo, ejecuciones=_copia("ejecuciones", "", 30, repo.ejecuciones),
                                                         cliente_id=cliente or None))
        except ErrorRepositorio as e:
            return {"tipo": "nada", "faltan": [], "motivo": e.mensaje}
        except Exception as e:  # noqa: BLE001 — sin el plan, se hace la búsqueda completa de siempre
            registro.aviso("api:plan", e)
            return dict(servicio.PLAN_COMPLETO)

    def _plan_de(tipo, perfil):
        """P-21.11: el plan de «Para todos» o de un perfil (copia de 60 s, como `_plan`)."""
        def calcular():
            filas = _copia("ejecuciones", "", 30, repo.ejecuciones)
            if tipo == "todos":
                return servicio.plan_todos(repo, ejecuciones=filas)
            return servicio.plan_perfil(repo, perfil, ejecuciones=filas)
        try:
            return _copia("plan-" + tipo, perfil, 60, calcular)
        except ErrorRepositorio as e:
            return {"tipo": "nada", "faltan": [], "motivo": e.mensaje}
        except Exception as e:  # noqa: BLE001 — sin el plan, la completa de siempre
            registro.aviso("api:plan", e)
            return dict(servicio.PLAN_COMPLETO)

    @app.get("/api/busqueda/perfiles")
    def busqueda_perfiles(q: str = ""):
        """P-21.11: el autocompletar de «Para un perfil»: hasta 8 perfiles activos en uso por nombre o cargo."""
        return servicio.buscar_perfiles(repo, q[:80])

    @app.post("/api/busqueda")
    def buscar_ahora(body: PedirBusqueda | None = None):
        if not app.state.acciones:
            raise ErrorRepositorio("Al panel le falta la llave de GitHub para lanzar la búsqueda. " + AVISA_LLAVE,
                                   409)
        # Contrato v45: el servidor decide (no el navegador) qué búsqueda lanzar, con datos frescos.
        body = body or PedirBusqueda()
        cliente = str(body.cliente_id) if body.cliente_id else None
        if body.perfil_id:  # P-21.11: «Para un perfil» (pedido explícito: corre aunque ya cumpla su meta)
            plan = servicio.plan_perfil(repo, str(body.perfil_id))
        elif body.opcion == "todos":  # P-21.11: hoy sin lote, la completa; si ya corrió, todos sin repetir
            plan = servicio.plan_todos(repo)
        else:
            # Sin cliente nunca falla (sin datos, la completa); con cliente, 409 si no está en la configuración en uso.
            plan = servicio.plan_busqueda(repo, cliente_id=cliente)
            if body.opcion == "bajos" and plan["tipo"] != "faltantes":
                raise ErrorRepositorio(
                    "Hoy todavía no corre la búsqueda del día: usa «Para todos»." if plan["tipo"] == "completa"
                    else plan["motivo"], 409)
        if plan["tipo"] == "nada":
            raise ErrorRepositorio(plan["motivo"], 409)
        if plan.get("perfiles"):
            # Contrato v49: los perfiles quedan en el servidor (panel_ajustes); el flujo solo recibe «pedido». Se guarda
            # antes de lanzar para que la búsqueda ya los encuentre. Si hoy aún no hay lote, la búsqueda es la completa
            # con ellos primero (por cliente o por perfil).
            anterior = repo.ajuste(CLAVE_PEDIDA, {}) or {}
            repo.guardar_ajuste(CLAVE_PEDIDA, {"fecha": hoy(), "perfiles": plan["perfiles"]})
            try:
                return {**app.state.acciones.lanzar(ENFOQUE_PEDIDO), "tipo": plan["tipo"]}
            except Exception:
                # Si no se pudo lanzar (ya hay una búsqueda, o se pidió hace un momento), el pedido que ya estaba en
                # cola se conserva: antes un segundo pedido rechazado cambiaba los perfiles de la búsqueda del primero.
                repo.guardar_ajuste(CLAVE_PEDIDA, anterior)
                raise
        enfoque = ENFOQUE_FALTANTES if plan["tipo"] == "faltantes" else ENFOQUE_COMPLETO
        return {**app.state.acciones.lanzar(enfoque), "tipo": plan["tipo"]}

    @app.get("/api/ejecuciones")
    def ejecuciones():
        return _copia("ejecuciones", "", 30, repo.ejecuciones)

    @app.get("/api/resumen-clientes")
    def resumen_clientes():
        return _copia("resumen-clientes", "", 60, lambda: servicio.resumen_clientes(repo))

    @app.get("/api/resultados")
    def resultados(cliente_id: str | None = None, fecha: str | None = None):
        if cliente_id:
            from uuid import UUID
            UUID(cliente_id)
        if fecha:
            from datetime import date
            date.fromisoformat(fecha)
        return _resultados(cliente_id, fecha)

    @app.get("/api/vacantes/{vacante_id}/ficha")
    def ficha_vacante(vacante_id: str):
        """Contrato v29: la ficha completa de una vacante (descripción en bloques, sin HTML)."""
        if not 3 <= len(vacante_id) <= 80:
            raise HTTPException(422, "Vacante no reconocida.")
        guardada = copias_fichas.get(vacante_id)
        if guardada and time.monotonic() - guardada[0] < 600:
            return guardada[1]
        valor = servicio.ficha(repo, vacante_id, traer=not demo)
        if len(copias_fichas) > 500:
            copias_fichas.clear()
        copias_fichas[vacante_id] = (time.monotonic(), valor)
        return valor

    @app.get("/api/whatsapp/{cliente_id}")
    def whatsapp(cliente_id: str, fecha: str | None = None, cuantas: int = 10, por_empresa: int = 2):
        from uuid import UUID
        UUID(cliente_id)
        if fecha:
            from datetime import date
            date.fromisoformat(fecha)
        contactos = _copia("contactos", "", 30, repo.contactos)
        if not 1 <= cuantas <= 500:
            raise HTTPException(422, "Elige entre 1 y 500 vacantes.")
        if not 1 <= por_empresa <= 50:  # P-24.5: máximo por empresa editable al copiar (2 por defecto)
            raise HTTPException(422, "El máximo por empresa va de 1 a 50.")
        _mensajes_al_dia(cliente_id, fecha)  # «Copiar WhatsApp» justo después de «Sirve»: su borrador, también al día
        # Contrato v48: un día anterior comprueba al momento los enlaces sin comprobación de 24 h.
        return servicio.whatsapp(repo, cliente_id, fecha, resultados=_resultados(cliente_id, fecha), contactos=contactos,
                                 cuantas=cuantas, comprobar=_comprobador(), por_empresa=por_empresa)

    # Contrato v46: enlace corto de «Mandarme todos». Se abre desde el teléfono del operador, sin sesión: la firma
    # (HMAC con la llave del servidor, válida solo hoy) es la que da acceso. No registra datos del cliente.
    @app.get("/w/{ficha}")
    def abrir_mensaje(ficha: str, request: Request):
        from fastapi.responses import HTMLResponse, RedirectResponse
        from panel import borradores as b
        # La vista previa del enlace (WhatsApp, Facebook) también lo pide: eso no cuenta como abrirlo.
        agente = request.headers.get("user-agent", "")
        vista_previa = agente.startswith("WhatsApp") or "facebookexternalhit" in agente
        try:
            borrador_id, _, recibida = ficha[:80].partition(".")
            firmada = b.FIRMA.match(recibida) and hmac.compare_digest(recibida, b.firma(borrador_id, hoy()))
            cliente = next((x["cliente_id"] for x in repo.borradores(fecha=hoy()) if str(x.get("id")) == borrador_id),
                           None) if firmada else None
            if cliente:
                _mensajes_al_dia(cliente)  # el chat se abre con el mensaje ya al día
            enlace = b.abrir_corto(repo, ficha[:80], marcar=not vista_previa)
        except Exception as e:  # noqa: BLE001 — sin el dato, la página de «ya no sirve»
            registro.aviso("api:enlace-corto", e)
            enlace = None
        if not enlace:
            return HTMLResponse(PAGINA_ENLACE_VENCIDO, status_code=404, headers={"Cache-Control": "no-store"})
        sello_mensajes[0] += 1  # quedó «abierto»
        return RedirectResponse(enlace, status_code=302, headers={"Cache-Control": "no-store"})

    dist = RAIZ / "web" / "dist"
    if dist.exists():
        app.mount("/", StaticFiles(directory=dist, html=True), name="panel")
    return app


class SinEnlaceCorto(logging.Filter):
    """Contrato v46: la ruta /w/<ficha> sirve hasta medianoche para abrir el mensaje de un cliente; el registro de
    accesos solo guarda «/w/…»."""
    def filter(self, record):
        args = record.args
        if isinstance(args, tuple) and len(args) > 2 and str(args[2]).startswith("/w/"):
            record.args = (*args[:2], "/w/…", *args[3:])
        return True


PAGINA_ENLACE_VENCIDO = """<!doctype html><html lang="es"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Enlace vencido</title>
<body style="font-family:system-ui,sans-serif;max-width:32rem;margin:3rem auto;padding:0 16px;line-height:1.5">
<h1 style="font-size:1.25rem">Este enlace ya no sirve</h1>
<p>Los enlaces de «Mandarme todos a mi WhatsApp» valen solo el día en que se crearon y mientras el mensaje no se haya
enviado. Abre el panel, en «Mensajes», para mandarlo de nuevo.</p></body></html>"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true", help="Solo datos ficticios, sin Supabase ni secretos")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=int(os.environ.get("PORT", "8000")), type=int,
                        help="Puerto; por defecto PORT del alojamiento (Render, etc.) o 8000")
    args = parser.parse_args()
    import uvicorn
    from copy import deepcopy
    from uvicorn.config import LOGGING_CONFIG
    registro_accesos = deepcopy(LOGGING_CONFIG)  # contrato v46: el registro de accesos no guarda los enlaces cortos
    registro_accesos.setdefault("filters", {})["sin_enlace_corto"] = {"()": "panel.api.SinEnlaceCorto"}
    registro_accesos["handlers"]["access"]["filters"] = ["sin_enlace_corto"]
    uvicorn.run(crear_app(demo=args.demo), host=args.host, port=args.port, log_level="info", log_config=registro_accesos)


if __name__ == "__main__":
    main()

"""«Buscar ahora» (18 nov, pedido de Oscar): el panel lanza la búsqueda diaria (bodega.yml) sin entrar a GitHub, por
ejemplo el día que GitHub no lanza su horario.

GitHub solo deja lanzar un flujo a quien tiene permiso sobre el repositorio, así que el servidor del panel necesita un
token fino de GitHub de ESTE repositorio con permiso «Actions: lectura y escritura» y nada más (GITHUB_ACCIONES_TOKEN),
y el repositorio en GITHUB_REPOSITORIO (dueño/nombre). Ambos viven solo en el alojamiento del panel: nunca en el
repositorio, el navegador, las respuestas ni los registros. Sin ellos el botón no aparece. Al traspasar, el cliente pone
los suyos.

Lanza la búsqueda diaria (modo diario, sin prueba); el servidor decide antes si es la completa o, si hoy ya corrió,
la de quienes no llegan a su meta (contrato v45, `enfoque=faltantes`) o la de un cliente (contrato v49,
`enfoque=pedido`). Nunca repite lo entregado. GitHub deja una sola tarea esperando por grupo de concurrencia («publicar») y la que llega después
cancela a la que esperaba; por eso no lanza si otra tarea del grupo espera turno o si una larga (no la captura horaria,
que dura minutos) está corriendo, ni dos veces seguidas en pocos minutos."""
import os
import threading
import time
from datetime import datetime, timezone

import requests

from buscador import registro
from buscador.arranque import hoy_bogota
from panel.repositorio import ErrorRepositorio

API = "https://api.github.com"
# Contrato v45: entrada `enfoque` de bodega.yml (también `--enfoque` de panel.ejecutor).
ENFOQUE_COMPLETO, ENFOQUE_FALTANTES = "completo", "faltantes"
# Contrato v49: «Buscar ahora» desde el detalle de un cliente. El flujo solo recibe esta opción cerrada; los perfiles
# pedidos los guarda el servidor en `panel_ajustes` (CLAVE_PEDIDA) y el ejecutor los lee de ahí: ningún identificador
# va en las entradas del flujo ni en sus registros.
ENFOQUE_PEDIDO = "pedido"
ENFOQUES = (ENFOQUE_COMPLETO, ENFOQUE_FALTANTES, ENFOQUE_PEDIDO)
CLAVE_PEDIDA = "busqueda_pedida"
FLUJO = "bodega.yml"
# P-21.36 (E-UX A7): los errores de GitHub que ve el operador no nombran variables ni archivos; dicen a quién avisar.
_RECHAZA = "GitHub rechazó la llave del panel para lanzar la búsqueda (caducó o no tiene permiso). "
_NO_ENCUENTRA = "GitHub no encuentra el repositorio o la búsqueda. "
_NO_ACEPTA = "GitHub no aceptó el pedido de la búsqueda. "
AVISA_LLAVE = "Avisa a quien administra Adaptia (guía «Si algo falla», apartado «Buscar ahora» no aparece o da error)."
# Flujos con `concurrency: group: publicar` (pruebas/panel/test_buscar_ahora.py lo compara con .github/workflows).
GRUPO_PUBLICAR = {"bodega.yml", "incremental.yml", "limpiar_fuera_objetivo.yml", "preparar.yml", "profunda.yml",
                  "respaldo.yml", "traspaso.yml"}
CORTO = "incremental.yml"  # corre unos minutos: se puede esperar detrás de ella sin riesgo
EN_COLA = {"queued", "waiting", "requested", "pending"}
EN_CURSO = EN_COLA | {"in_progress"}
ESPERA_ENTRE_LANZAMIENTOS = 180  # s: la corrida tarda unos segundos en aparecer en la lista de GitHub
VIGENCIA_ESTADO = 15  # s
YA_HAY = "Ya hay una búsqueda en cola o corriendo: espera a que termine."
NOMBRES = {"bodega.yml": "la búsqueda diaria", "incremental.yml": "la captura horaria",
           "profunda.yml": "una búsqueda profunda", "preparar.yml": "la preparación de Supabase",
           "respaldo.yml": "la copia de seguridad", "traspaso.yml": "un traspaso",
           "limpiar_fuera_objetivo.yml": "una limpieza de la base"}


def _flujo(c):
    return str(c.get("path") or "").rsplit("/", 1)[-1]


def _corrida(c):
    if c.get("status") in EN_COLA:
        estado = "en_cola"
    elif c.get("status") == "in_progress":
        estado = "corriendo"
    else:
        estado = c.get("conclusion") or "terminada"
    return {"estado": estado, "creada": c.get("created_at") or ""}


def _de_hoy(c):
    try:
        return hoy_bogota(datetime.fromisoformat(str(c.get("created_at", "")))) == hoy_bogota()
    except ValueError:
        return False


# P-21.15 (18.1b): lo que pide el Reloj (la primera, la segunda pasada o el reintento) lo lanza el GITHUB_TOKEN del
# propio repositorio; GitHub lo muestra con este usuario. No es una búsqueda «pedida a mano» desde el panel.
ROBOT_ACTIONS = "github-actions[bot]"


def _del_robot(c):
    actor = c.get("triggering_actor") or c.get("actor") or {}
    return isinstance(actor, dict) and actor.get("login") == ROBOT_ACTIONS


def resumir(corridas, rama):
    """De las corridas recientes del repositorio (todas las del grupo):
    - en_curso: la búsqueda diaria de la rama principal en cola o corriendo (el botón dice desde cuándo);
    - ocupado: otra tarea del grupo que impide lanzar sin cancelar nada (o None);
    - ultima_pedida: la última búsqueda diaria pedida a mano hoy (no las que pide el Reloj), para avisar si GitHub la
      canceló."""
    corridas = [c for c in corridas if isinstance(c, dict) and _flujo(c) in GRUPO_PUBLICAR]
    diarias = [c for c in corridas if _flujo(c) == FLUJO and c.get("head_branch") == rama]
    en_curso = next((c for c in diarias if c.get("status") in EN_CURSO), None)
    ocupa = None if en_curso else next(
        (c for c in corridas if c.get("status") in EN_COLA or
         (c.get("status") == "in_progress" and _flujo(c) != CORTO)), None)
    pedida = next((c for c in diarias if c.get("event") == "workflow_dispatch" and not _del_robot(c) and _de_hoy(c)),
                  None)
    return {"en_curso": _corrida(en_curso) if en_curso else None,
            "ocupado": (f"Espera: {NOMBRES.get(_flujo(ocupa), 'otra tarea')} está "
                        f"{'esperando turno' if ocupa.get('status') in EN_COLA else 'corriendo'}; "
                        "si pides ahora, una de las dos se cancelaría.") if ocupa else None,
            "ultima_pedida": _corrida(pedida) if pedida else None}


# P-21.30: «Revisar con Claude» en «Por confirmar» lanza este flujo (sin entradas). No es del grupo «publicar»: no
# escribe la rama publicado y tiene su propio grupo de concurrencia.
FLUJO_CLAUDE = "por_confirmar_claude.yml"
YA_HAY_CLAUDE = "Claude ya está revisando «Por confirmar»: espera a que termine."
# Para no agotar la suscripción del cliente (Oscar, 1 dic): como mucho 2 revisiones por día de Bogotá. El flujo lo
# vuelve a comprobar por su cuenta (por si se lanza a mano desde Actions).
MAXIMO_DIA_CLAUDE = 2
TOPE_DIA_CLAUDE = (f"Hoy ya se hicieron {MAXIMO_DIA_CLAUDE} revisiones con Claude (el máximo del día, para no agotar "
                   "la suscripción). Vuelve a intentarlo mañana.")


def ultima_de(corridas, rama):
    """P-21.30: la última corrida (en la rama principal) del flujo de Claude, o None."""
    c = next((c for c in corridas if isinstance(c, dict) and c.get("head_branch") == rama), None)
    return _corrida(c) if c else None


def resumen_claude(corridas, rama):
    """La última corrida y cuántas se pidieron hoy (día de Bogotá), en la rama principal."""
    propias = [c for c in corridas if isinstance(c, dict) and c.get("head_branch") == rama]
    return {"corrida": ultima_de(propias, rama), "hoy": sum(1 for c in propias if _de_hoy(c)),
            "maximo": MAXIMO_DIA_CLAUDE}


def _revisar_lanzamiento(resumen):
    if resumen["corrida"] and resumen["corrida"]["estado"] in ("en_cola", "corriendo"):
        raise ErrorRepositorio(YA_HAY_CLAUDE, 409)
    if resumen["hoy"] >= MAXIMO_DIA_CLAUDE:
        raise ErrorRepositorio(TOPE_DIA_CLAUDE, 409)


class AccionesGitHub:
    def __init__(self, token, repositorio, sesion=None):
        token, repositorio = (token or "").strip(), (repositorio or "").strip()
        if not token or repositorio.count("/") != 1 or any(c.isspace() for c in token):
            raise ValueError("GITHUB_ACCIONES_TOKEN o GITHUB_REPOSITORIO (dueño/nombre) no son válidos.")
        self._cabeceras = {"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
                           "X-GitHub-Api-Version": "2022-11-28"}
        self.repositorio, self.sesion = repositorio, sesion or requests.Session()
        # None = aún no se lanzó nada (no 0.0: el reloj monotónico de una máquina recién encendida vale menos de 180).
        self._rama, self._copia, self._ultimo, self._ultimo_claude = None, None, None, None
        self._cerrojo = threading.Lock()

    def _pedir(self, metodo, ruta, **kw):
        try:
            r = self.sesion.request(metodo, f"{API}/repos/{self.repositorio}{ruta}", headers=self._cabeceras,
                                    timeout=15, **kw)
        except requests.RequestException:
            # Sin encadenar la excepción: algunas (cabecera inválida) llevan el token en su texto.
            raise ErrorRepositorio("GitHub no respondió. Vuelve a intentarlo en un momento.") from None
        if r.status_code == 429 or (r.status_code == 403 and getattr(r, "headers", {}).get("x-ratelimit-remaining") == "0"):
            raise ErrorRepositorio("GitHub pide esperar unos minutos antes de volver a preguntar.", 503)
        if r.status_code in (401, 403):
            raise ErrorRepositorio(_RECHAZA + AVISA_LLAVE, 502)
        if r.status_code == 404:
            raise ErrorRepositorio(_NO_ENCUENTRA + AVISA_LLAVE, 502)
        if r.status_code == 422:
            raise ErrorRepositorio(_NO_ACEPTA + AVISA_LLAVE, 502)
        if r.status_code >= 400:
            raise ErrorRepositorio(f"GitHub respondió {r.status_code}. Vuelve a intentarlo en un momento.", 502)
        return r

    def rama(self):
        if not self._rama:
            self._rama = self._pedir("GET", "").json().get("default_branch") or "main"
        return self._rama

    def estado(self, fresco=False):
        if not fresco and self._copia and time.monotonic() - self._copia[0] < VIGENCIA_ESTADO:
            return self._copia[1]
        corridas = self._pedir("GET", "/actions/runs", params={"per_page": 50}).json()
        valor = resumir(corridas.get("workflow_runs") or [], self.rama())
        self._copia = (time.monotonic(), valor)
        return valor

    def lanzar(self, enfoque=ENFOQUE_COMPLETO):
        if enfoque not in ENFOQUES:  # solo opciones cerradas: nunca un texto libre en las entradas del flujo
            raise ValueError("Búsqueda no reconocida.")
        with self._cerrojo:
            if self._ultimo is not None and time.monotonic() - self._ultimo < ESPERA_ENTRE_LANZAMIENTOS:
                raise ErrorRepositorio("La búsqueda ya se pidió hace un momento; aparecerá en unos segundos.", 409)
            actual = self.estado(fresco=True)
            if actual["en_curso"]:
                raise ErrorRepositorio(YA_HAY, 409)
            if actual["ocupado"]:
                raise ErrorRepositorio(actual["ocupado"], 409)
            entradas = {"modo": "diario", "prueba": "false"}
            if enfoque != ENFOQUE_COMPLETO:  # sin la entrada, también funciona con un bodega.yml anterior a v45
                entradas["enfoque"] = enfoque
            self._pedir("POST", f"/actions/workflows/{FLUJO}/dispatches", json={"ref": self.rama(), "inputs": entradas})
            self._ultimo, self._copia = time.monotonic(), None
            return {"lanzada": True}


    def _pedir_claude(self, metodo, ruta, **kw):
        """Como `_pedir`, pero un 404/422 habla del flujo de Claude y no de la búsqueda diaria."""
        try:
            return self._pedir(metodo, f"/actions/workflows/{FLUJO_CLAUDE}{ruta}", **kw)
        except ErrorRepositorio as e:
            if e.mensaje.startswith((_NO_ENCUENTRA, _NO_ACEPTA)):  # un 404/422, no la llave rechazada (401/403)
                raise ErrorRepositorio("GitHub no encuentra o no acepta «Revisar con Claude». Avisa a quien administra "
                                       "Adaptia.", e.estado) from None
            if e.mensaje.startswith(_RECHAZA):  # la misma llave: el aviso habla de Claude, no de «Buscar ahora»
                raise ErrorRepositorio("GitHub rechazó la llave del panel para «Revisar con Claude» (caducó o no tiene "
                                       "permiso). Avisa a quien administra Adaptia.", e.estado) from None
            raise

    def resumen_claude(self):
        corridas = self._pedir_claude("GET", "/runs", params={"per_page": 20}).json()
        return resumen_claude(corridas.get("workflow_runs") or [], self.rama())

    def estado_claude(self):
        return self.resumen_claude()["corrida"]

    def lanzar_claude(self):
        with self._cerrojo:
            # GitHub tarda unos segundos en listar la corrida pedida: no se pide otra en ese rato.
            if self._ultimo_claude is not None and time.monotonic() - self._ultimo_claude < ESPERA_ENTRE_LANZAMIENTOS:
                raise ErrorRepositorio(YA_HAY_CLAUDE, 409)
            _revisar_lanzamiento(self.resumen_claude())
            self._pedir_claude("POST", "/dispatches", json={"ref": self.rama()})
            self._ultimo_claude = time.monotonic()
            return {"lanzada": True}


class AccionesDemo:
    """Modo --demo: simula corridas de GitHub (no lo toca) y pasa por el mismo `resumir`. Una búsqueda pedida queda
    en curso 20 s y luego termina bien."""
    DURACION = 20

    def __init__(self):
        self._pedida = None  # (monotonic, created_at)
        self._claude = []  # P-21.30: las revisiones con Claude simuladas, igual: [(monotonic, created_at)]

    def estado(self, fresco=False):
        corridas = []
        if self._pedida:
            corriendo = time.monotonic() - self._pedida[0] < self.DURACION
            corridas.append({"path": ".github/workflows/bodega.yml", "head_branch": "main",
                             "event": "workflow_dispatch", "created_at": self._pedida[1],
                             "status": "in_progress" if corriendo else "completed",
                             "conclusion": None if corriendo else "success"})
        return resumir(corridas, "main")

    def lanzar(self, enfoque=ENFOQUE_COMPLETO):
        if enfoque not in ENFOQUES:
            raise ValueError("Búsqueda no reconocida.")
        if self.estado()["en_curso"]:
            raise ErrorRepositorio(YA_HAY, 409)
        self._pedida = (time.monotonic(), datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        return {"lanzada": True}


    def resumen_claude(self):
        corridas = [{"head_branch": "main", "created_at": creada,
                     "status": "in_progress" if time.monotonic() - t < self.DURACION else "completed",
                     "conclusion": None if time.monotonic() - t < self.DURACION else "success"}
                    for t, creada in reversed(self._claude)]
        return resumen_claude(corridas, "main")

    def estado_claude(self):
        return self.resumen_claude()["corrida"]

    def lanzar_claude(self):
        _revisar_lanzamiento(self.resumen_claude())
        self._claude.append((time.monotonic(), datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")))
        return {"lanzada": True}


def desde_entorno(demo=False):
    """La conexión con GitHub, o None si el alojamiento no tiene la llave o está mal escrita (el botón no aparece)."""
    if demo:
        return AccionesDemo()
    token, repositorio = os.environ.get("GITHUB_ACCIONES_TOKEN", ""), os.environ.get("GITHUB_REPOSITORIO", "")
    if not token.strip() and not repositorio.strip():
        return None
    try:
        return AccionesGitHub(token, repositorio)
    except ValueError as e:  # el mensaje no lleva el token
        registro.aviso("panel:acciones", e)
        return None

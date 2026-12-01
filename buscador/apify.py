"""Ejecuciones acotadas de Apify y reservas conservadoras del crédito mensual."""
import calendar
import threading
import time
from datetime import date
from urllib.parse import urlencode

API = "https://api.apify.com/v2"


# 8.2 (28 nov): tipos de error con que la API de Apify rechaza iniciar una ejecución porque el plan no tiene crédito
# (enumerados en https://docs.apify.com/api/v2/actors-runs-post), además de un HTTP 402. En la cuenta gratis Apify
# BLOQUEA hasta el ciclo siguiente. No es una avería: se avisa y la fuente queda detenida el resto del mes. No se
# incluye «limit-reached»: es genérico (otros límites pasajeros) y bloquearía el mes por un fallo que no es de crédito.
ERRORES_CREDITO = ("not-enough-usage-to-run-paid-actor", "monthly-usage-limit-too-low",
                   "monthly-usage-hard-limit-exceeded", "x402-payment-required")
AVISO_SIN_CREDITO = "Apify sin crédito en el plan: la fuente se detiene hasta el mes siguiente"
AVISO_GASTO = 0.8  # aviso cuando lo reservado en el mes pasa del 80 % del tope


def credito_agotado(detalle):
    detalle = detalle if isinstance(detalle, dict) else {}
    return detalle.get("http") == 402 or str(detalle.get("tipo") or "") in ERRORES_CREDITO


def build_ausente(detalle):
    """El inicio falló porque el build pedido no existe (404 o el tipo de error de «no encontrado» de Apify)."""
    detalle = detalle if isinstance(detalle, dict) else {}
    tipo, mensaje = str(detalle.get("tipo") or "").lower(), str(detalle.get("mensaje") or "").lower()
    return detalle.get("http") == 404 or tipo in ("record-not-found", "build-not-found") or         ("build" in mensaje and "not found" in mensaje)


def ritmo(mensual, diario, hoy):
    """Lo que se puede reservar por día: `diario` (P-16.2: 0,16 = 5/31 con la cuenta gratis; 0,61 con Starter) o, sin
    él, el tope del mes repartido entre sus días (lo de antes). Nunca más que el tope del mes."""
    if diario is None:
        dia = date.fromisoformat(hoy)
        return float(mensual) / calendar.monthrange(dia.year, dia.month)[1]
    return min(float(diario), float(mensual))


def bloqueado(estado, mensual):
    """El mes está bloqueado si Apify dijo «sin crédito» con este tope o uno mayor. Al comprar un plan mayor (subir
    `tope_mensual_usd`) se vuelve a reservar sin borrar nada (8.2)."""
    tope = (estado or {}).get("bloqueado_tope")
    return tope is not None and float(mensual) <= float(tope) + 1e-9


def gasto(ejecuciones):
    """8.2: lo reservado por estas ejecuciones y lo que Apify informó que costaron (`usageTotalUsd`), en USD."""
    return {"usd_reservado": round(sum(e.get("tope_reservado_usd") or 0 for e in ejecuciones), 6),
            "usd_reportado": round(sum(e.get("costo_uso_reportado_usd") or 0 for e in ejecuciones), 6)}


def eventos_posts(items_dataset, sin_resultados, precio_post, precio_vacia):
    """P-20.4: lo que costarian los eventos del actor de posts (posts del dataset + consultas vacias), para compararlo
    con `usd_reportado`. None si no se sabe cuantos posts trajo el dataset."""
    if items_dataset is None:
        return None
    return round(items_dataset * precio_post + (sin_resultados or 0) * precio_vacia, 6)


def detener_por_credito(control):
    """Apify dijo que el plan no tiene crédito: el mes queda bloqueado para las corridas siguientes. Si no se puede
    anotar (p. ej. Supabase no responde), se avisa y la fuente se detiene igual en esta corrida; no gasta de más,
    porque Apify sigue rechazando y la reserva ya quedó contada."""
    try:
        control.marcar_agotado()
    except Exception as e:  # noqa: BLE001 — anotar el bloqueo es una ayuda; nunca tumba la corrida
        from buscador import registro
        registro.aviso("apify:bloqueo", e)
    return {"credito_agotado": True, "aviso": AVISO_SIN_CREDITO}


class Control:
    """Lo común del presupuesto local y del central: topes, ritmo y bloqueo. `estado` = {mes, reservas,
    bloqueado_tope}."""

    def __init__(self, hoy, mensual=5, corrida=3, diario=None):
        self.hoy = hoy
        self.mensual, self.corrida = float(mensual), float(corrida)
        self.diario = ritmo(self.mensual, diario, hoy)
        self.reservado = 0.0
        self.lock = threading.Lock()

    @property
    def bloqueado(self):
        return bloqueado(self.estado, self.mensual)

    def libre_hoy(self):
        """P-20.2: lo que aún se podría reservar hoy según el último estado conocido (el del mes, el del día y el de la
        corrida). Solo sirve para decidir cuántas consultas pedir: la reserva sigue mandando (la central puede dar
        menos si otra corrida reservó entretanto)."""
        if self.bloqueado:
            return 0.0
        estado = self.estado or {}
        reservas = (estado.get("reservas") or {}) if estado.get("mes") in (None, self.hoy[:7]) else {}
        return max(0.0, self._disponible(reservas))

    def repartir(self):
        """P-21.38 (plan gratis, USD 5): el ritmo del día nunca pasa de lo que queda del mes repartido entre sus días
        restantes (hoy incluido). Solo cuentan los días ANTERIORES: lo de hoy ya lo descuenta el ritmo, y así el resultado
        es el mismo en todas las pasadas del día. Sin esto, la semilla de reclutadores (USD 1,5) o la recuperación única
        (USD 0,5) harían que el ritmo fijo de 0,16 agotara los 5 antes de fin de mes y Apify bloqueara la cuenta. Con
        nada gastado de más, el ritmo queda igual (0,16 ≤ 5/31). Devuelve el ritmo resultante."""
        estado = self.estado or {}
        reservas = (estado.get("reservas") or {}) if estado.get("mes") in (None, self.hoy[:7]) else {}
        previas = sum(float(v or 0) for d, v in reservas.items() if d < self.hoy)
        dia = date.fromisoformat(self.hoy)
        quedan = calendar.monthrange(dia.year, dia.month)[1] - dia.day + 1
        with self.lock:
            self.diario = round(max(0.0, min(self.diario, (self.mensual - previas) / quedan)), 6)
        return self.diario

    def _disponible(self, reservas, monto=float("inf")):
        """Lo que cabe con estas reservas del mes: el mínimo entre lo que queda del mes, de la corrida y del día."""
        return min(self.mensual - sum(float(v or 0) for v in reservas.values()), self.corrida - self.reservado,
                   self.diario - float(reservas.get(self.hoy) or 0), float(monto))


class Presupuesto(Control):
    def __init__(self, estado, hoy, mensual=5, corrida=3, guardar=None, diario=None):
        super().__init__(hoy, mensual, corrida, diario)
        self.estado, self.guardar = estado, guardar
        if estado.get("mes") != hoy[:7]:
            estado.clear()  # mes nuevo: reservas y bloqueo empiezan de cero
            estado.update(mes=hoy[:7], reservas={})

    def marcar_agotado(self):
        """Nada más se reserva este mes con este tope (también en las corridas siguientes)."""
        with self.lock:
            self.estado["bloqueado_tope"] = max(self.mensual, float(self.estado.get("bloqueado_tope") or 0))
            if self.guardar:
                self.guardar(self.estado)

    def reservar(self, monto):
        with self.lock:
            if self.bloqueado:
                return 0.0
            reservas = self.estado["reservas"]
            disponible = self._disponible(reservas, monto)
            monto = int(max(0, disponible) * 1_000_000) / 1_000_000
            if monto < 0.002:
                return 0.0
            reservas[self.hoy] = round(reservas.get(self.hoy, 0) + monto, 6)
            self.reservado = round(self.reservado + monto, 6)
            if self.guardar:
                self.guardar(self.estado)  # antes del POST: un timeout no habilita otro cargo con el mismo crédito
            return monto


class ReservaAparte:
    """P-21.17: una reserva aparte de `tope` USD, una sola vez, sobre el control de la corrida (local o central). Solo
    depende de su `tope` y del tope del mes: nunca del ritmo del día ni del tope por corrida (fallo en vivo del 30 nov,
    «Buscar ahora» 46527163635: con el ritmo del día ya gastado, la recuperación no corrió). Mientras dura (`with`), el
    límite del día es el del mes (la reserva central exige día ≤ mes) y el de la corrida, lo que queda de `tope`; cada
    reserva se corta en lo que queda de `tope`. Al salir, el día y la corrida vuelven a lo que traían + lo usado aquí,
    así lo que se reserva después tiene el mismo ritmo de siempre."""

    def __init__(self, control, tope, al_reservar=None):
        self.control, self.tope, self.usado = control, max(0.0, float(tope)), 0.0
        self.al_reservar = al_reservar  # se llama con lo usado tras cada reserva, antes de ejecutar nada en Apify
        self._antes = None

    def __enter__(self):
        c = self.control
        with c.lock:
            self._antes = (c.diario, c.corrida)
            c.diario = c.mensual
            c.corrida = c.reservado + self.tope
        return self

    def __exit__(self, *_):
        diario, corrida = self._antes
        with self.control.lock:
            self.control.diario = diario + self.usado
            self.control.corrida = corrida + self.usado
        return False

    @property
    def estado(self):
        return self.control.estado

    @property
    def bloqueado(self):
        return self.control.bloqueado

    def libre_hoy(self):
        """Lo que queda de `tope`, sin pasar de lo que queda del mes (nunca mira el ritmo del día)."""
        c = self.control
        if c.bloqueado:
            return 0.0
        estado = c.estado or {}
        reservas = (estado.get("reservas") or {}) if estado.get("mes") in (None, c.hoy[:7]) else {}
        del_mes = c.mensual - sum(float(v or 0) for v in reservas.values())
        return max(0.0, min(del_mes, self.tope - self.usado))

    def reservar(self, monto):
        libre = round(self.tope - self.usado, 6)
        if libre < 0.002:
            return 0.0
        n = self.control.reservar(min(float(monto), libre))
        self.usado = round(self.usado + n, 6)
        if n and self.al_reservar:
            self.al_reservar(self.usado)
        return n

    def marcar_agotado(self):
        return self.control.marcar_agotado()


def ejecutar(cliente, actor, entrada, token, max_usd, max_items=20, build=None, limite_segundos=180,
             reloj=time.monotonic, esperar=time.sleep, contar=False):
    inicio = reloj()
    cabeceras = {"Authorization": f"Bearer {token}"}
    params = {"maxTotalChargeUsd": max_usd, "waitForFinish": 30, "timeout": max(1, int(limite_segundos))}
    if build:
        params["build"] = build
    url = f"{API}/acts/{actor.replace('/', '~')}/runs?{urlencode(params)}"
    respuesta = cliente.post_json(url, entrada, headers=cabeceras, timeout=45)
    run = (respuesta or {}).get("data") if isinstance(respuesta, dict) else None
    stats = {"tope_reservado_usd": max_usd}
    if build and not (isinstance(run, dict) and run.get("id")) and build_ausente(getattr(cliente, "ultimo_error", None)):
        # P-20.4: Apify retiró el build fijado. Un solo reintento con el build por defecto (el inicio fallido no cobró);
        # nunca por otros errores. Queda una línea en el registro y la marca `build_respaldo` en la medición 8.2.
        from buscador import registro
        registro.aviso("apify:build", RuntimeError(f"build {build} de {actor} no existe; se reintenta con el de Apify"))
        params.pop("build")
        url = f"{API}/acts/{actor.replace('/', '~')}/runs?{urlencode(params)}"
        respuesta = cliente.post_json(url, entrada, headers=cabeceras, timeout=45)
        run = (respuesta or {}).get("data") if isinstance(respuesta, dict) else None
        stats["build_respaldo"] = True
    if not isinstance(run, dict) or not run.get("id"):
        detalle = getattr(cliente, "ultimo_error", None)
        if detalle:
            stats["detalle"] = {k: v.replace(token, "[oculto]") if isinstance(v, str) else v for k, v in detalle.items()}
        if credito_agotado(detalle):
            return [], dict(stats, credito_agotado=True, aviso=AVISO_SIN_CREDITO)
        if (detalle or {}).get("http") in (401, 403):
            # Clave revocada o rotada (p. ej. incidente de seguridad de Apify, nov 2026): no insistir y avisar.
            return [], dict(stats, clave_invalida=True,
                            error="Apify rechazó la clave (APIFY_TOKEN): reemplazarla por la vigente en los secretos")
        return [], dict(stats, error="Apify no confirmó el inicio; se conserva la reserva para evitar doble gasto")
    stats["run_id"] = run["id"]
    while run.get("status") in ("READY", "RUNNING", "TIMING-OUT", "ABORTING"):
        if reloj() - inicio >= limite_segundos:
            cliente.post_json(f"{API}/actor-runs/{run['id']}/abort", {}, headers=cabeceras, timeout=20)
            return [], dict(stats, error="Apify agotó el tiempo; se solicitó detener la ejecución", estado="TIMEOUT")
        esperar(2)
        nueva = cliente.json(f"{API}/actor-runs/{run['id']}", headers=cabeceras, pausar=False)
        if not isinstance(nueva, dict) or not isinstance(nueva.get("data"), dict):
            return [], dict(stats, error="No se pudo consultar el estado de Apify; no se relanza la búsqueda")
        run = nueva["data"]
    stats["estado"] = run.get("status")
    if run.get("usageTotalUsd") is not None:
        stats["costo_uso_reportado_usd"] = run["usageTotalUsd"]
    if run.get("status") != "SUCCEEDED":
        return [], dict(stats, error="Apify no completó la ejecución")
    dataset = run.get("defaultDatasetId")
    if not dataset:
        return [], dict(stats, error="Apify terminó sin dataset")
    items = cliente.json(f"{API}/datasets/{dataset}/items?clean=true&format=json&limit={max_items}",
                         headers=cabeceras, pausar=False)
    # P-20.4: lo que el dataset trae de verdad (se cobra todo, no solo lo leido con `limit`); si no se sabe, se omite.
    info = cliente.json(f"{API}/datasets/{dataset}", headers=cabeceras, pausar=False) if contar else None
    datos = info.get("data") if isinstance(info, dict) else None
    cuenta = datos.get("itemCount") if isinstance(datos, dict) else None
    if isinstance(cuenta, int) and not isinstance(cuenta, bool):
        stats["items_dataset"] = max(cuenta, len(items)) if isinstance(items, list) else cuenta
    if not isinstance(items, list):
        return [], dict(stats, error="No se pudo leer el dataset; se conserva la reserva")
    return items, stats

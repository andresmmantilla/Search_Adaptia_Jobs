"""Peticiones HTTP con pausas, reintento ante bloqueos (429) y tiempo límite. Sin sesión de nadie."""
import random
import time

import requests

NAVEGADOR = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept-Language": "es-CO,es;q=0.9,en;q=0.8,pt;q=0.6",
}


class Cliente:
    """Cliente con contador de peticiones (para los presupuestos de cada fuente) y una espera larga ante un 429."""

    def __init__(self, pausa=(0.5, 1.5), espera_429=(45, 75), timeout=25):
        self.sesion = requests.Session()
        self.sesion.headers.update(NAVEGADOR)
        self.pausa, self.espera_429, self.timeout = pausa, espera_429, timeout
        self.peticiones = 0
        self.bloqueos = 0
        self.ultimo_error = None

    @staticmethod
    def dormir(segundos):
        """Una espera fuera de `get` (P-20.6: el descanso de LinkedIn tras varios 429). En las pruebas, un reloj falso."""
        time.sleep(segundos)

    def get(self, url, params=None, headers=None, reintentar_429=True, pausar=True, redirigir=True):
        """Respuesta (requests.Response) o None si falló la conexión. `redirigir=False` (P-21.18): no sigue una
        redirección (Gupy manda un aviso que ya no existe a `/candidates`, ruta que su robots.txt cierra)."""
        self.ultimo_error = None
        for intento in range(2):
            self.peticiones += 1
            try:
                r = self.sesion.get(url, params=params, headers=headers, timeout=self.timeout, allow_redirects=redirigir)
            except requests.RequestException as e:
                self.ultimo_error = {"tipo": type(e).__name__}
                return None
            finally:
                if pausar:
                    time.sleep(random.uniform(*self.pausa))
            if r.status_code == 429:
                self.bloqueos += 1
                if reintentar_429 and intento == 0:
                    time.sleep(random.uniform(*self.espera_429))
                    continue
            return r
        return r

    def json(self, url, params=None, headers=None, **k):
        r = self.get(url, params=params, headers=headers, **k)
        if r is None:
            return None
        if r.status_code != 200:
            self.ultimo_error = {"http": r.status_code}
            return None
        try:
            return r.json()
        except ValueError:
            self.ultimo_error = {"http": r.status_code, "tipo": "respuesta no JSON"}
            return None

    def post_form(self, url, datos, headers=None):
        """P-21.18: POST de formulario (la paginación pública de HiringRoom). Respuesta o None si falló la conexión."""
        self.peticiones += 1
        self.ultimo_error = None
        try:
            return self.sesion.post(url, data=datos, headers=headers, timeout=self.timeout)
        except requests.RequestException as e:
            self.ultimo_error = {"tipo": type(e).__name__}
            return None

    def post_json(self, url, cuerpo, headers=None, timeout=None):
        self.peticiones += 1
        self.ultimo_error = None
        try:
            r = self.sesion.post(url, json=cuerpo, headers=headers, timeout=timeout or self.timeout)
        except requests.RequestException as e:
            self.ultimo_error = {"tipo": type(e).__name__}
            return None
        try:
            datos = r.json()
            if r.status_code < 300:
                return datos
            error = datos.get("error") if isinstance(datos, dict) else None
            error = error if isinstance(error, dict) else {}  # algunos portales responden «error»: "texto"
            self.ultimo_error = {"http": r.status_code, "tipo": str(error.get("type", ""))[:100],
                                 "mensaje": str(error.get("message", ""))[:400]}
            return None
        except ValueError:
            self.ultimo_error = {"http": r.status_code, "tipo": "respuesta no JSON"}
            return None


def motivo_del_fallo(cliente):
    """Por qué falló la última petición de un cliente, en corto y sin direcciones ni claves: «HTTP 403», «HTTP 200
    (respuesta no JSON)», «ConnectTimeout»… Contrato v51: las fuentes lo dejan en su reporte."""
    error = getattr(cliente, "ultimo_error", None)
    if not isinstance(error, dict):
        return "sin respuesta"
    tipo = str(error.get("tipo") or "")[:60]
    if error.get("http"):
        return f"HTTP {error['http']}" + (f" ({tipo})" if tipo else "")
    return tipo or "sin respuesta"


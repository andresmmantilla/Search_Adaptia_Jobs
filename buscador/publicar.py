"""Conserva reporte técnico y estado de captura en la rama histórica `publicado`, sin sitio web."""
import csv
import json
from pathlib import Path

# Archivos generados por la interfaz retirada. No eliminar trabajo/, colas ni respaldos.
INTERFAZ_RETIRADA = ("index.html", "estilos.css", "app.js", "motor.js", "config.js", ".nojekyll",
    "datos/vacantes.json.gz", "datos/mapa.json", "datos/paises.json",
    "functions/api/enviadas.js", "functions/api/profunda.js", "functions/api/.gitkeep")
CARPETAS_RETIRADAS = ("functions/api", "functions")  # se quitan solo si quedaron vacías


# P-21.26: la salud de la Bodega COMPLETA. `salud_bodega.json` la pisa cualquier pasada no horaria (la segunda del
# Reloj, «Buscar ahora»), así que la de la noche se perdía y no se podía auditar. Se guarda aparte la última completa
# (`datos/salud_bodega_completa.json`: lo público, recortado a cifras por `estado_privado`; lo completo, privado en
# Supabase) y un historial privado de los últimos `DIAS_SALUD_COMPLETA` días (`trabajo/salud_bodegas.json`, nunca en la
# rama pública).
SALUD = "datos/salud.json"
SALUD_BODEGA = "datos/salud_bodega.json"
SALUD_COMPLETA = "datos/salud_bodega_completa.json"
HISTORIAL_COMPLETAS = "trabajo/salud_bodegas.json"
DIAS_SALUD_COMPLETA = 10
_MISMA_PASADA = ("fecha", "hora_utc", "ejecucion_id", "modo")


def _escribir_reporte(ruta, reporte):
    ruta.write_text(json.dumps(reporte, ensure_ascii=False, indent=1), encoding="utf-8")


def _escribir_historial(ruta, historial):
    ruta.write_text(json.dumps(historial, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def guardar_completa(salida, reporte):
    """Escribe la salud completa de hoy y la suma al historial privado (una por fecha: la última del día manda)."""
    salida = Path(salida)
    _escribir_reporte(salida / SALUD_COMPLETA, reporte)
    ruta = salida / HISTORIAL_COMPLETAS
    try:
        historial = json.loads(ruta.read_text(encoding="utf-8")) if ruta.is_file() else {}
    except ValueError:
        historial = {}
    historial = historial if isinstance(historial, dict) else {}
    historial[str(reporte.get("fecha", ""))] = reporte
    ultimas = sorted(historial)[-DIAS_SALUD_COMPLETA:]
    ruta.parent.mkdir(parents=True, exist_ok=True)
    _escribir_historial(ruta, {k: historial[k] for k in ultimas})


def anotar_salud(salida, reporte, **campos):
    """P-24.8: la salud se escribe (`publicar`) ANTES de asignar; lo que solo se sabe al asignar (hoy,
    `posts_fallidos`: solo cifras) se añade después a los archivos de salud que escribió ESTA pasada (misma fecha, hora,
    ejecución y modo: la salud completa de otra pasada, traída de `publicado`, no se toca) y a su día del historial
    privado. Un archivo que falta o no es JSON lanza OSError/ValueError: quien llama decide (el ejecutor solo avisa)."""
    pasada = {k: reporte.get(k) for k in _MISMA_PASADA}

    def misma(datos):
        return isinstance(datos, dict) and {k: datos.get(k) for k in _MISMA_PASADA} == pasada
    salida = Path(salida)
    for ruta in (salida / SALUD, salida / SALUD_BODEGA, salida / SALUD_COMPLETA):
        datos = json.loads(ruta.read_text(encoding="utf-8")) if ruta.is_file() else None
        if misma(datos):
            _escribir_reporte(ruta, {**datos, **campos})
    ruta, dia = salida / HISTORIAL_COMPLETAS, str(reporte.get("fecha", ""))
    historial = json.loads(ruta.read_text(encoding="utf-8")) if ruta.is_file() else None
    if isinstance(historial, dict) and misma(historial.get(dia)):
        _escribir_historial(ruta, {**historial, dia: {**historial[dia], **campos}})


def publicar(salida, vacantes, reporte, sin_familia, completa=False):
    """`completa` (P-21.26): la búsqueda de todos (la Bodega de la noche o «Buscar ahora» para todos), no una pasada
    enfocada, horaria, de prueba ni de un solo cargo."""
    salida = Path(salida)
    datos = salida / "datos"
    datos.mkdir(parents=True, exist_ok=True)
    for nombre in INTERFAZ_RETIRADA:
        (salida / nombre).unlink(missing_ok=True)
    for carpeta in CARPETAS_RETIRADAS:
        ruta = salida / carpeta
        if ruta.is_dir() and not any(ruta.iterdir()):
            ruta.rmdir()
    _escribir_reporte(salida / SALUD, reporte)
    if (reporte or {}).get("modo") != "incremental":
        # 14 nov: la captura de cada hora pisaba el informe de la búsqueda completa (rescate, posts, embudo). Se guarda
        # aparte para poder revisarlo durante el día; solo conteos, como salud.json.
        _escribir_reporte(salida / SALUD_BODEGA, reporte)
    if completa:
        guardar_completa(salida, reporte)
    with open(datos / "titulos_sin_familia.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["titulo", "veces"])
        for titulo, veces in sin_familia.most_common(300):
            w.writerow([titulo, veces])

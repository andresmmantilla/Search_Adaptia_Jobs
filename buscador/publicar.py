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
SALUD_COMPLETA = "datos/salud_bodega_completa.json"
HISTORIAL_COMPLETAS = "trabajo/salud_bodegas.json"
DIAS_SALUD_COMPLETA = 10


def guardar_completa(salida, reporte):
    """Escribe la salud completa de hoy y la suma al historial privado (una por fecha: la última del día manda)."""
    salida = Path(salida)
    texto = json.dumps(reporte, ensure_ascii=False, indent=1)
    (salida / SALUD_COMPLETA).write_text(texto, encoding="utf-8")
    ruta = salida / HISTORIAL_COMPLETAS
    try:
        historial = json.loads(ruta.read_text(encoding="utf-8")) if ruta.is_file() else {}
    except ValueError:
        historial = {}
    historial = historial if isinstance(historial, dict) else {}
    historial[str(reporte.get("fecha", ""))] = reporte
    ultimas = sorted(historial)[-DIAS_SALUD_COMPLETA:]
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps({k: historial[k] for k in ultimas}, ensure_ascii=False, separators=(",", ":")),
                    encoding="utf-8")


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
    (datos / "salud.json").write_text(json.dumps(reporte, ensure_ascii=False, indent=1), encoding="utf-8")
    if (reporte or {}).get("modo") != "incremental":
        # 14 nov: la captura de cada hora pisaba el informe de la búsqueda completa (rescate, posts, embudo). Se guarda
        # aparte para poder revisarlo durante el día; solo conteos, como salud.json.
        (datos / "salud_bodega.json").write_text(json.dumps(reporte, ensure_ascii=False, indent=1), encoding="utf-8")
    if completa and (reporte or {}).get("modo") != "incremental":
        guardar_completa(salida, reporte)
    with open(datos / "titulos_sin_familia.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["titulo", "veces"])
        for titulo, veces in sin_familia.most_common(300):
            w.writerow([titulo, veces])

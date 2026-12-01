"""Estado de la comprobación de «Sirve» en segundo plano (P-21.34). Sale de revision.py (P-21.35), que lo reexporta."""
import threading
import time

from buscador import registro


# P-21.34 (12.13, decisión de Oscar 28 nov): el enlace de «Sirve» se comprueba en segundo plano. Mientras tanto la
# vacante se ve «comprobando» en «Vacantes» y no se comparte (ni lista ni WhatsApp); si la comprobación no la deja
# verificada, queda «por confirmar» con el motivo visible. El estado vive en la memoria del servidor (un solo proceso):
# si se reinicia a mitad, la vacante queda «por confirmar» como cuando la comprobación falla.
_COMPROBACIONES, _CERROJO_COMPROBACIONES = {}, threading.Lock()
VIGENCIA_COMPROBACION = 24 * 3600  # un motivo de fallo se muestra el resto del día; luego manda el catálogo


def marcar_comprobando(vacante_id):
    with _CERROJO_COMPROBACIONES:
        _COMPROBACIONES[vacante_id] = {"estado": "comprobando", "en": time.monotonic()}


def estado_comprobacion(vacante_id):
    """{"estado": "comprobando"|"fallida", "motivo"} de una comprobación de «Sirve» en segundo plano, o None."""
    with _CERROJO_COMPROBACIONES:
        e = _COMPROBACIONES.get(vacante_id)
        if e and time.monotonic() - e["en"] > VIGENCIA_COMPROBACION:
            _COMPROBACIONES.pop(vacante_id, None)
            return None
        return dict(e) if e else None


def comprobar_asignada(repo, tarea, comprobar):
    """Comprueba el enlace de una vacante recién confirmada y, si está abierto, lo deja verificado en el catálogo (así
    queda lista para compartir). Devuelve True si quedó verificada. Si falla o no queda verificada, anota el motivo."""
    vid = tarea["vacante_id"]
    try:
        resultado = comprobar(tarea["enlace"], tarea.get("titulo", "")) or {}
        ok = resultado.get("estado") == "verificada"
        if ok:
            nuevos = dict(tarea.get("datos") or {})
            nuevos["verificacion"] = {"estado": "verificada", "motivo": resultado.get("motivo", ""),
                                      "enlaces": [resultado]}
            repo.actualizar_catalogo_datos(vid, nuevos)
        motivo = "" if ok else (resultado.get("motivo") or resultado.get("estado") or "sin respuesta")
    except Exception as e:  # noqa: BLE001 — la asignación ya quedó; solo no se puede compartir todavía
        registro.aviso("revision:comprobar-sirve", e)
        ok, motivo = False, "no se pudo comprobar ahora"
    with _CERROJO_COMPROBACIONES:
        if ok:
            _COMPROBACIONES.pop(vid, None)
        else:
            _COMPROBACIONES[vid] = {"estado": "fallida", "motivo": str(motivo)[:160], "en": time.monotonic()}
    return ok

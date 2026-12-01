"""Elempleo (Colombia): portal donde se postula en el mismo sitio. Sin sesión ni cookies. PR 1b (16 nov).

Se leen solo rutas públicas que su robots.txt no bloquea: la búsqueda `/co/ofertas-empleo/trabajo-<cargo>` y la ficha
`/co/ofertas-trabajo/...`. La lista sale del `ItemList` (schema.org) de la búsqueda y cada ficha trae su `JobPosting`:
fecha real de publicación (`datePosted`), cierre (`validThrough`), empresa, ciudad, si es remota (`TELECOMMUTE`),
desde qué país se postula (`applicantLocationRequirements`) y salario. Nada se inventa: lo que la ficha no dice queda
vacío. Como Computrabajo, rota las familias y cada corrida toma las que hace más tiempo no se revisan.
"""
import html
import time
from datetime import datetime, timezone

from buscador import cobertura
from buscador.fuentes import jobposting
from buscador.fuentes.computrabajo import slug

NOMBRE = "Elempleo"
BASE = "https://www.elempleo.com"
PAISES = {"CO"}
POR_PAGINA = 20
# P-21.26 (auditoría E-COB): la búsqueda viene ordenada por fecha (`PublishDate_Desc`) y pagina con `/<n>` al final de la
# ruta (`/co/ofertas-empleo/trabajo-<cargo>/2`, lo arma la propia página; comprobado el 1 dic, su robots.txt no lo
# cierra). Antes: 1 nombre y 1 página (20 de miles). Ahora 3 nombres por visita (4 si quien la necesita va grave) y
# hasta 3 páginas, en anchura: primero la página 1 de todo y después las siguientes, primero las de quien va grave.
NOMBRES_VISITA = 3
MAX_PAGINAS = 3


# Contrato v44: el JobPosting se lee con el lector común (también para Hireline y Magneto).
_bloques = jobposting.bloques
_texto = jobposting.texto
_fecha = jobposting.fecha
_salario = jobposting.salario


def tarjetas(pagina):
    """[(enlace sin parámetros, título)] del `ItemList` de una página de resultados."""
    salida = []
    for b in _bloques(pagina):
        if b.get("@type") != "ItemList":
            continue
        for elemento in b.get("itemListElement") or []:
            item = (elemento or {}).get("item") or {}
            enlace = str(item.get("@id") or "").split("?")[0]
            if "/ofertas-trabajo/" in enlace and item.get("name"):
                salida.append((enlace, html.unescape(str(item["name"])).strip()))
    return salida


def ficha(pagina, hoy):
    """Datos del `JobPosting` de la ficha, o None si no lo trae. `cerrada` si `validThrough` ya pasó."""
    return jobposting.ficha(pagina, hoy, "CO")


def buscar(cliente, mapa, estado, presupuesto, hoy=None, max_fichas=80, reloj=time.monotonic, limite_segundos=None,
           prioritarias=(), max_dias=30, nombres_visita=NOMBRES_VISITA, max_paginas=MAX_PAGINAS, desfase_terminos=0):
    """Familias del panel con algún perfil en Colombia (o todas en modo heredado). Devuelve (vacantes crudas,
    estadísticas)."""
    hoy = hoy or datetime.now(timezone.utc).date().isoformat()
    inicio = reloj()
    # Contrato v50: los títulos en español del cargo tienen su propio turno («CO:ES») y los demás nombres el suyo
    # («Product Owner» también titula avisos en español). Antes, si había títulos en español, solo se buscaba con esos.
    todas = []
    for f in mapa:
        if f.get("paises_objetivo") and not PAISES & set(f["paises_objetivo"]):
            continue
        es = list(f.get("consultas_es") or [])
        resto = [c for c in cobertura.consultas(f) if c not in es]
        # El turno en español, si alguien de Colombia acepta avisos en español (o en modo heredado, sin `paises_es`).
        if es and ("paises_es" not in f or PAISES & set(f["paises_es"])):
            todas.append((f["id"], es, "CO:ES", {}))
        elif es and not resto:
            todas.append((f["id"], es, "CO", {}))
        if resto:
            todas.append((f["id"], resto, "CO", {}))
    todas = cobertura.repartir(todas, estado, hoy, prioritarias)
    graves = cobertura.gravedades(todas)
    avisos, vistos, pendientes = [], set(), []
    hechas = fallidas = seguidas = 0

    def sin_tiempo():
        return limite_segundos is not None and reloj() - inicio >= limite_segundos

    def pedir(b, familia, lugar, pagina):
        """Una página: True si se llenó (puede haber más), False si no, None si falló."""
        nonlocal hechas, fallidas, seguidas
        r = cliente.get(f"{BASE}/co/ofertas-empleo/trabajo-{slug(b.terminos[0])}" + (f"/{pagina}" if pagina > 1 else ""))
        hechas += 1
        cobertura.anotar_busqueda("elempleo", familia, lugar)
        if r is None or r.status_code != 200:
            fallidas += 1
            seguidas += 1
            return None
        seguidas = 0
        filas = tarjetas(r.text)
        for enlace, titulo in filas:
            if enlace not in vistos:
                vistos.add(enlace)
                avisos.append({"enlace": enlace, "titulo": titulo, "familia": familia})
        llena = len(filas) >= POR_PAGINA
        cobertura.anotar_paginas(estado, b, hoy, pagina, not llena)
        return llena

    def nombres_de(c):
        return min(len(c[1]), cobertura.nombres_por_visita(nombres_visita, graves.get(id(c), 0)))

    def siguiente(dato, pagina):
        return pedir(*dato, pagina)

    def seguir():
        return hechas < presupuesto and seguidas < 4 and not sin_tiempo()
    paginas_extra = 0
    for k in range(max(map(nombres_de, todas), default=0)):
        for c in todas:
            familia, consultas, lugar, _ = c
            if hechas >= presupuesto or seguidas >= 4 or sin_tiempo():
                break
            if k >= nombres_de(c):
                continue
            b = cobertura.siguiente_busqueda(consultas, hoy, 1, f"{familia}@{lugar}", estado, max_dias=max_dias,
                                             desfase=desfase_terminos + cobertura.desfase_nombres(hoy, nombres_visita, k))
            if b is None:  # contrato v47: ya se buscaron hoy todos sus nombres y sus páginas
                continue
            llena = pedir(b, familia, lugar, b.desde + 1)
            if llena is None:
                continue
            cobertura.anotar_hecha(estado, b, hoy)
            if llena:
                item = (graves.get(id(c), 0), b.desde + 2, b.desde + max_paginas, (b, familia, lugar))
            # En «Buscar ahora» la misma combinación vuelve en otras vueltas: sus páginas se leen seguidas, como
            # antes (si quedaran para el final, la vuelta siguiente pediría otra vez las mismas).
                if cobertura.modo_faltantes():
                    paginas_extra += cobertura.paginas_siguientes([item], siguiente, seguir)
                else:
                    pendientes.append(item)
    paginas_extra += cobertura.paginas_siguientes(pendientes, siguiente, seguir)
    avisos.sort(key=lambda a: a["familia"] not in prioritarias)
    crudas, leidas = jobposting.leer_fichas(cliente, [(a["enlace"], a["titulo"], "CO") for a in avisos], hoy, NOMBRE,
                                            max_fichas, reloj, inicio, limite_segundos)
    return crudas, {"busquedas": hechas, "fallidas": fallidas, "avisos": len(avisos), **leidas,
                    "combinaciones_total": len(todas), "paginas_extra": paginas_extra}

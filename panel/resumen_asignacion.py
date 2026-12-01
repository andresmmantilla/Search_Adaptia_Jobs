"""P-21.34 (12.12 = E-REN V5): resumen guardado por asignación (SQL 026), para que «Vacantes» cargue rápido también la
1.ª vez (tras dormirse el servidor) y lea las asignaciones sin la descripción completa.

Lo que el panel calcula leyendo la descripción de una vacante normal (no post) para mostrarla en «Vacantes» es:
- las etiquetas de `vacante.reetiquetar(publicada=True)`: familias, idioma, inglés, años y salario;
- los avisos de funciones del cargo (`contenido.avisos(contenido.evidencia(...))`);
- el inglés exigido (`contrato.requisitos_idioma`), el tipo de contrato (`contrato.tipo_contrato`, solo para perfiles de
  5 años o más) y el largo del texto (`contrato.entregable`: «sin descripción completa» si tiene menos de 200).
Las restricciones del perfil (palabras, frase libre, salario mínimo, tipo de contrato) también leen el texto: una
asignación cuyo perfil (el guardado o el vigente) tiene restricciones se calcula siempre con la descripción.

El resumen guarda esos valores con tres huellas: la de la descripción del catálogo (md5, la misma que calcula
`huella_descripcion` en PostgreSQL), el título y la de las reglas (los archivos de código y de `datos/` con que se
calculó). Si alguna cambió, el resumen no vale y la asignación sigue el camino de siempre (lee la descripción); el
panel lo vuelve a guardar en segundo plano. Así el resultado es el mismo que sin resumen (pruebas de equivalencia).
"""
from copy import deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path

from buscador import contrato, registro

VERSION = 1
RAIZ = Path(__file__).resolve().parent.parent
# El código que interviene en lo que se resume (y lo que lee de `datos/`): si cambia, los resúmenes se rehacen.
ARCHIVOS_REGLAS = ("buscador/vacante.py", "buscador/familias.py", "buscador/etiquetas.py", "buscador/normalizar.py",
                   "buscador/contrato.py", "buscador/paises.py", "buscador/calidad.py", "panel/contenido.py",
                   "panel/terminos.py", "panel/servicio.py", "panel/resumen_asignacion.py",
                   "requirements.txt")  # las librerías (rapidfuzz, yaml…) también deciden
# Lo que reemplaza a la descripción en una asignación que usa su resumen. Ninguna regla la lee en ese camino (lo
# comprueban las pruebas cambiándola por un texto que cambiaría el resultado).
SIN_TEXTO = ""
LOTE_GUARDAR = 200


@lru_cache(maxsize=1)
def reglas():
    """Huella corta del código y de los archivos de `datos/` que deciden el resumen."""
    h = hashlib.blake2b(digest_size=8)
    rutas = [RAIZ / a for a in ARCHIVOS_REGLAS] + sorted(p for p in (RAIZ / "datos").rglob("*") if p.is_file())
    for ruta in rutas:
        h.update(ruta.relative_to(RAIZ).as_posix().encode())
        h.update(ruta.read_bytes() if ruta.exists() else b"-")
    return h.hexdigest()


def huella_texto(texto):
    """La misma huella que `public.huella_descripcion` (md5 del texto en UTF-8; vacío si no hay)."""
    return hashlib.md5((texto or "").encode("utf-8", "surrogatepass"), usedforsecurity=False).hexdigest()


def _clave_cargo(cargo_configuracion):
    return json.dumps(cargo_configuracion, sort_keys=True, ensure_ascii=False, default=str)


def calcular(datos, descripcion_full, cargo_configuracion):
    """El resumen de una asignación, con las mismas funciones que usa `servicio.resultados`; None si no se puede
    resumir (post, sin descripción o un mapa de cargos distinto del de siempre, como dentro de la búsqueda)."""
    from panel import contenido, servicio
    datos = datos or {}
    titulo = datos.get("titulo")
    if not isinstance(titulo, str) or not isinstance(descripcion_full, str) or not descripcion_full \
            or datos.get("tipo") == "post" or not servicio._mapa_de_siempre():
        return None
    actual = servicio._reetiquetar_publicada(dict(datos, _descripcion=descripcion_full))
    clave = _clave_cargo(cargo_configuracion)
    avisos = servicio._avisos_de_funciones(titulo, descripcion_full, contenido.cargo_operativo(cargo_configuracion),
                                           clave)
    etiquetas = {k: actual.get(k) for k in ("familias", "ingles", "anos_min", "salario", "idioma") if k in actual}
    return {"v": VERSION, "reglas": reglas(), "titulo": titulo, "huella": huella_texto(descripcion_full),
            "cargo": huella_texto(clave), "etiquetas": etiquetas, "avisos_funciones": list(avisos),
            "requisito_ingles": contrato.requisitos_idioma(descripcion_full, actual.get("ingles", "")),
            "tipo_contrato": contrato.tipo_contrato(titulo, descripcion_full), "largo": len(descripcion_full)}


def _necesita_texto(perfil):
    """Un perfil con restricciones las busca en el texto del aviso: esa asignación se calcula con la descripción."""
    return bool((perfil or {}).get("restricciones"))


def vigente(row, vigentes=None):
    """El resumen guardado de la asignación si vale para calcularla sin la descripción; None si no."""
    from panel import servicio
    resumen = row.get("resumen")
    v = row.get("catalogo_vacantes") or {}
    datos = v.get("datos") or {}
    if not isinstance(resumen, dict) or resumen.get("v") != VERSION or resumen.get("reglas") != reglas():
        return None
    if datos.get("tipo") == "post" or resumen.get("titulo") != datos.get("titulo") or not servicio._mapa_de_siempre():
        return None
    huella = v.get("huella_descripcion")
    if huella is None and "description_full" in v:
        huella = huella_texto(v.get("description_full"))
    if not huella or huella != resumen.get("huella"):
        return None
    if resumen.get("cargo") != huella_texto(_clave_cargo(row.get("cargo_configuracion"))):
        return None
    if _necesita_texto(row.get("filtros")):
        return None
    if vigentes is not None and _necesita_texto(vigentes.perfil(str(row.get("perfil_id")))):
        return None
    return resumen


def actual_ligera(datos, resumen):
    """La vacante como la arma `servicio.resultados`, con lo leído de la descripción tomado del resumen."""
    actual = dict(datos, _descripcion=SIN_TEXTO)
    actual.update(deepcopy(resumen["etiquetas"]))
    actual["_requisito_ingles"] = resumen["requisito_ingles"]
    actual["_tipo_contrato"] = resumen["tipo_contrato"]
    actual["_largo_descripcion"] = resumen["largo"]
    return actual


def preparar(repo, filas, vigentes=None):
    """[(fila, resumen o None)] para `servicio.resultados`. Las filas que no pueden usar su resumen y llegaron sin la
    descripción (lectura ligera) la reciben en una sola lectura (`repo.descripciones`)."""
    pares = [(row, vigente(row, vigentes)) for row in filas]
    faltan = list(dict.fromkeys(row["vacante_id"] for row, res in pares
                                if res is None and "description_full" not in (row.get("catalogo_vacantes") or {})))
    if not faltan:
        return pares
    textos = repo.descripciones(faltan) if hasattr(repo, "descripciones") else {}
    salida = []
    for row, res in pares:
        v = row.get("catalogo_vacantes") or {}
        if res is None and "description_full" not in v:
            row = dict(row, catalogo_vacantes=dict(v, description_full=textos.get(row["vacante_id"]) or None))
        salida.append((row, res))
    return salida


def para_guardar(row):
    """{id, resumen} si a la asignación le falta su resumen (o está viejo) y se puede calcular; None si no. Solo con la
    columna de SQL 026 (la fila la trae) y con la descripción a mano."""
    if "resumen" not in row or not row.get("id"):
        return None
    v = row.get("catalogo_vacantes") or {}
    if "description_full" not in v:
        return None
    nuevo = calcular(v.get("datos") or {}, v.get("description_full"), row.get("cargo_configuracion"))
    if nuevo is None or nuevo == row.get("resumen"):
        return None
    return {"id": str(row["id"]), "resumen": nuevo}


def guardar_en_segundo_plano(repo, filas):
    """Guarda los resúmenes calculados al mostrar «Vacantes» sin hacer esperar la respuesta (como SQL 018 en la
    bandeja). Si falla, se vuelven a calcular la próxima vez."""
    if not filas or not hasattr(repo, "guardar_resumenes_asignacion"):
        return
    import threading

    def guardar():
        try:
            repo.guardar_resumenes_asignacion(filas)
        except Exception as e:  # noqa: BLE001
            registro.aviso("resumen-asignacion:guardar", e)
    threading.Thread(target=guardar, name="resumenes-asignacion", daemon=True).start()


def completar(repo, ejecucion_id):
    """Después de registrar una pasada de la búsqueda (fuera de `ejecutor.activar`, con el mapa de cargos de siempre):
    guarda el resumen de las asignaciones de ese día que no lo tienen o lo tienen de otras reglas. Devuelve cuántas
    guardó (0 si la base aún no tiene SQL 026)."""
    from panel.repositorio import paginar
    disponible = getattr(repo, "con_resumen_asignaciones", None)
    if not ejecucion_id or not disponible or not disponible():
        return 0
    filas = paginar(repo.pedir, "panel_asignaciones", "id", {
        "ejecucion_id": "eq." + str(ejecucion_id), "or": f"(resumen.is.null,resumen->>reglas.neq.{reglas()})",
        "select": "id,vacante_id,cargo_configuracion,resumen,catalogo_vacantes(datos,description_full)"}, 200)
    from panel import servicio
    lote, total = [], 0
    for row in filas:
        nuevo = para_guardar(row)
        if not nuevo and row.get("resumen") is None and servicio._mapa_de_siempre():
            # Un post o una sin descripción no tiene resumen: una marca evita releer su texto en cada pasada del día.
            # El panel la trata como un resumen que no vale (calcula como siempre).
            nuevo = {"id": str(row["id"]), "resumen": {"v": VERSION, "reglas": reglas(), "sin_resumen": True}}
        if nuevo:
            lote.append(nuevo)
        if len(lote) >= LOTE_GUARDAR:
            total += repo.guardar_resumenes_asignacion(lote) or 0
            lote = []
    if lote:
        total += repo.guardar_resumenes_asignacion(lote) or 0
    return total

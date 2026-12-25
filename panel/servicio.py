"""Vistas y texto para copiar; nunca se envía WhatsApp."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import json
import logging
import re
import threading
import time

from buscador import contrato, enlaces, familias, normalizar, paises, registro, vacante
from panel.afinidad import (AVISO_BAJO, ETIQUETAS_AMPLIACION,  # noqa: F401 (AVISO_BAJO: se lee como servicio.AVISO_BAJO)
                            encaja_asignada, enlace_utilizable, evaluar_asignada, post_ubicacion,
                            titulo_del_cargo)
from panel.modelos import Perfil
from panel.repositorio import ErrorRepositorio, hoy, numeros
from panel.terminos import grado, sugerir
# Divididos de este archivo (P-21.35); se reexportan para que `servicio.<nombre>` siga funcionando igual.
from panel.cobertura import (CAUSA_AJUSTE_PERFIL, CAUSA_LISTAS_SIN_RECIBIR, CAUSA_OTRO_PAIS,  # noqa: F401
                             CAUSA_POCAS_EN_FUENTES, CAUSA_POR_COMPROBAR, CAUSA_SIN_VACANTES_CARGO, DIAS_AMPLIAR,
                             DIAS_BAJO_PARA_AMPLIAR, DIAS_COBERTURA, DIAS_PARA_MEDIR, DIAS_TECHO, MAX_AMPLIAR,
                             ampliar_perfil, cobertura, debe_ampliar, fuentes_de_persona, llega_bien_por_perfil, que_hacer,
                             techo_mercado)
from panel.planes import (MAX_SUGERIDOS, PLAN_COMPLETO, buscar_perfiles, plan_busqueda, plan_cliente,  # noqa: F401
                          plan_perfil, plan_todos)
from panel.vista_previa import SUGERENCIAS, _contar, vista_previa  # noqa: F401

_log = logging.getLogger(__name__)


# ── Estimación con búsqueda en vivo ───────────────────────────────────────────────────────────────────────────────
# Una muestra corta en las fuentes públicas (LinkedIn sin sesión y Get on Board), nunca Apify ni cookies. Se protege la
# IP del servidor: una búsqueda a la vez y una espera mínima por perfil, porque un bloqueo de LinkedIn también afectaría
# a la captura real.
LIMITE_SEGUNDOS = 25
ESPERA_PERFIL = 120
NOTA_EN_VIVO = ("Es una muestra: las fuentes muestran solo parte de los resultados y esta búsqueda revisa pocas "
                "páginas; la búsqueda de las 6:30 revisa más y añade otros portales.")
_EN_CURSO = threading.Lock()
_ULTIMA = {}


class _SinInsistir:
    """Ante un 429 no espera ni reintenta: la estimación se conforma con lo obtenido."""

    def __init__(self, cliente):
        self.cliente = cliente

    def get(self, url, params=None, **k):
        return self.cliente.get(url, params=params, reintentar_429=False, **k)

    def json(self, url, params=None, **k):
        return self.cliente.json(url, params=params, reintentar_429=False, **k)


def fuentes_publicas(cargo, perfil, limite_segundos):
    """Avisos crudos de LinkedIn público (país de residencia y remotas regionales) y Get on Board, en paralelo."""
    from buscador.fuentes import getonbrd, linkedin_publico
    from buscador.http import Cliente
    from panel.ejecutor import lugares_perfil
    terminos = [cargo["nombre"], *cargo["terminos_exactos"], *cargo["terminos_similares"]]
    familia = {"id": "vivo", "consultas": terminos, "lugares": list(lugares_perfil(perfil).items())}

    def linkedin():
        cliente = _SinInsistir(Cliente(pausa=(0.3, 0.7), timeout=6))
        return linkedin_publico.buscar(cliente, [familia], [], {}, presupuesto=len(familia["lugares"]),
                                       max_fichas=12, max_dias=perfil.antiguedad_dias, reloj=time.monotonic,
                                       limite_segundos=limite_segundos - 8, max_paginas=1)

    def getonboard():
        return getonbrd.buscar(_SinInsistir(Cliente(pausa=(0.2, 0.4), timeout=6)), terminos[:2])

    crudas, fuentes = [], {}
    hilos = ThreadPoolExecutor(2)
    fin = time.monotonic() + limite_segundos + 5
    try:
        for nombre, futuro in (("LinkedIn", hilos.submit(linkedin)), ("Get on Board", hilos.submit(getonboard))):
            try:
                filas, stats = futuro.result(timeout=max(0.1, fin - time.monotonic()))
                crudas += filas
                fuentes[nombre] = {k: stats.get(k, 0) for k in ("busquedas", "fallidas", "avisos")}
            except Exception:  # noqa: BLE001 - una fuente caída o lenta no impide estimar con la otra
                fuentes[nombre] = {"error": True}
    finally:
        # Sin esperar a una fuente colgada: si no, la búsqueda quedaba «en curso» y bloqueaba las siguientes (13 nov).
        hilos.shutdown(wait=False, cancel_futures=True)
    return crudas, fuentes


def estimacion_en_vivo(repo, cfg, perfil_id, fecha=None, fuentes=None, reloj=time.monotonic):
    """Cuántos avisos encontrados ahora en las fuentes públicas cumplen el perfil. No guarda nada ni devuelve vacantes."""
    fecha = fecha or hoy()
    p = next((x for x in cfg.perfiles if str(x.id) == str(perfil_id)), None)
    c = p and next((x for x in cfg.cargos if x.id == p.cargo_id), None)
    if not c:
        return {"error": "Perfil o cargo no encontrado en la configuración."}
    if not _EN_CURSO.acquire(blocking=False):
        return {"ocupado": True, "nota": "Ya hay otra búsqueda en vivo en curso (quizá en otra pestaña). Espera unos "
                                         "30 segundos y vuelve a intentarlo."}
    try:
        return _estimar_en_vivo(repo, p, c, perfil_id, fecha, fuentes, reloj)
    except ErrorRepositorio as e:  # la base no respondió: su mensaje ya está en lenguaje sencillo
        return {"error": e.mensaje}
    except Exception:  # noqa: BLE001 - el operador recibe una frase; el detalle queda en el registro del servidor
        _log.exception("La estimación en vivo falló")
        return {"error": "La búsqueda en vivo falló por un error del servidor. Inténtalo de nuevo en un minuto; "
                         "el detalle quedó en el registro del panel."}
    finally:
        _EN_CURSO.release()


def _estimar_en_vivo(repo, p, c, perfil_id, fecha, fuentes, reloj):
    """Cuerpo de `estimacion_en_vivo`, ya con el turno tomado."""
    inicio = reloj()
    falta = ESPERA_PERFIL - (inicio - _ULTIMA.get(str(perfil_id), -ESPERA_PERFIL))
    if falta > 0:
        return {"espera": int(falta) + 1,
                "nota": f"Para no saturar las fuentes, espera {int(falta) + 1} s antes de repetir este perfil."}
    _ULTIMA[str(perfil_id)] = inicio
    raw = c.model_dump(mode="json")
    if not raw["terminos_exactos"]:
        raw["terminos_exactos"] = sugerir(c.nombre, consultar_esco=False)["terminos_exactos"]
    buscar = fuentes or getattr(repo, "fuentes_en_vivo", None) or fuentes_publicas
    crudas, por_fuente = buscar(raw, p, LIMITE_SEGUNDOS)
    catalogo = repo.catalogo_vigente()
    guardadas = {v["id"] for v in catalogo["vacantes"]}
    entregadas = set(catalogo.get("entregadas") or ())
    vistas, del_cargo, ya_entregadas = set(), [], 0
    for x in crudas:
        if not grado(x.get("titulo") or "", raw)[0]:
            continue
        # `consulta` = el propio título: el cargo ya se comprobó con sus términos, no con el mapa nocturno.
        v = vacante.crear(x.get("titulo"), x.get("empresa"), x.get("enlace"), x.get("fuente", ""),
                          ubicacion=x.get("ubicacion", ""), descripcion=x.get("descripcion", ""),
                          fecha=x.get("fecha", ""), remoto=x.get("remoto"), hoy=fecha, consulta=x.get("titulo"))
        if not v or v["id"] in vistas or contrato.url_limpia(v["enlace"]) in vistas:
            continue
        vistas |= {v["id"], contrato.url_limpia(v["enlace"])}
        if v["id"] in entregadas:
            ya_entregadas += 1
            continue
        del_cargo.append(v)
    ids, limitantes = _contar(del_cargo, p, fecha)
    return {"compatibles": len(ids), "del_cargo": len(del_cargo), "nuevas": len(ids - guardadas),
            "ya_entregadas": ya_entregadas, "avisos": len(crudas), "limitantes": limitantes,
            "fuentes": por_fuente, "segundos": round(reloj() - inicio, 1), "nota": NOTA_EN_VIVO}


ORDEN_GRADO = {"exact": 0, "similar": 1, "close": 2}


def calidad(ficha):
    """Contrato v49: orden de la lista de un cliente y del mensaje de WhatsApp. Primero las vacantes formales, sin
    ampliación, con mejor coincidencia del cargo y que encajan en todo (cada etiqueta de lo que no cumple pesa como un
    grado menos, también «Funciones por confirmar»); a igualdad, la más reciente."""
    return (ficha.get("tipo") == "post", bool(ficha.get("ampliacion")),
            ORDEN_GRADO.get(ficha.get("match_grade"), 1) + len(ficha.get("avisos") or ()),
            -int((ficha.get("publicada") or "0000-00-00").replace("-", "")[:8] or 0))


# 7.G (decisión de Oscar, 27 nov): marca de la vacante de hoy que ya no encaja; no se comparte.
NO_ENCAJA_PERFIL = "ya no encaja con el cargo: se editó el perfil después de asignarla"
NO_ENCAJA_CARGO = "ya no encaja con el cargo: se editó el cargo después de asignarla"


class _ConfiguracionVigente:
    """7.G: cada asignación guarda la copia del perfil y del cargo con que se hizo. Si el operador los edita después,
    la vacante de hoy se vuelve a evaluar con los de la versión vigente de la búsqueda del día; si ya no encaja, no se
    comparte (ni lista, ni WhatsApp) y queda marcada para el operador. No se borra nada: la asignación sigue guardada.
    Un perfil o cargo que salió de la configuración no se toca (lo entregado se conserva, v49)."""

    def __init__(self, repo, r):
        self.repo = repo
        self.perfiles = {str(p.get("id")): p for p in r.get("perfiles") or [] if isinstance(p, dict)}
        self.cargos = {str(c.get("id")): c for c in r.get("cargos") or [] if isinstance(c, dict)}
        self._perfil, self._cargo, self._aprendidos = {}, {}, None

    def perfil(self, perfil_id):
        if perfil_id not in self._perfil:
            crudo = self.perfiles.get(perfil_id)
            try:
                self._perfil[perfil_id] = Perfil.model_validate(crudo).model_dump(mode="json") if crudo else None
            except ValueError as e:  # un perfil vigente que no valida no retira nada: queda el aviso
                registro.aviso("servicio:perfil-vigente", e)
                self._perfil[perfil_id] = None
        return self._perfil[perfil_id]

    def cargo(self, cargo_id):
        if cargo_id not in self._cargo:
            from panel import contenido
            crudo = self.cargos.get(cargo_id)
            if crudo and self._aprendidos is None:
                try:  # los títulos aprendidos (v25) también cuentan: sin ellos se retiraría lo aprobado a mano
                    self._aprendidos = (self.repo.ajuste("titulos_aprendidos", {}) or {}) if hasattr(self.repo, "ajuste") else {}
                except Exception as e:  # noqa: BLE001 — sin el dato no se mira el cargo (no se retira de más)
                    registro.aviso("servicio:aprendidos", e)
                    self._aprendidos = False
            self._cargo[cargo_id] = contenido.cargo_operativo(crudo, self._aprendidos.get(cargo_id)) \
                if crudo and self._aprendidos is not False else None
        return self._cargo[cargo_id]

    def motivo(self, row, actual, ampliacion, aprobada):
        """El motivo si la vacante ya no encaja con el perfil o el cargo vigentes; "" si encaja o no hay con qué mirar."""
        perfil = self.perfil(str(row.get("perfil_id")))
        # Solo si el perfil cambió: sin cambios da lo mismo que la copia y se ahorra evaluar dos veces.
        # Una ampliada vale también si el perfil editado ya la acepta sin ampliar (p. ej. ahora admite remoto).
        dia = hoy()
        if perfil and perfil != row.get("filtros") \
                and not evaluar_asignada(actual, perfil, dia, ampliacion)["compatible"] \
                and not (ampliacion and evaluar_asignada(actual, perfil, dia)["compatible"]):
            return NO_ENCAJA_PERFIL
        cargo = None if aprobada else self.cargo(str(row.get("cargo_id")))
        if cargo and _cargo_editado(cargo, row.get("cargo_configuracion") or {}) \
                and not titulo_del_cargo(actual, cargo):
            return NO_ENCAJA_CARGO
        return ""


# Lo del cargo que decide si un título le corresponde (`grado`); la huella y las funciones solo ordenan.
_CAMPOS_DEL_TITULO = ("nombre", "terminos_exactos", "terminos_similares", "terminos_excluidos", "terminos_cercanos",
                      "excluir_mapa")


def _cargo_editado(vigente, guardado):
    """¿Cambió lo que decide el título entre el cargo operativo de ahora y la copia de la asignación?"""
    return any(sorted(map(str, vigente.get(k) or [])) != sorted(map(str, guardado.get(k) or []))
               if isinstance(vigente.get(k), list) else vigente.get(k) != guardado.get(k)
               for k in _CAMPOS_DEL_TITULO)


# P-12.10 (velocidad de «Vacantes», mismo resultado): cada carga volvía a leer la descripción entera de cada asignación
# para el idioma, el inglés, los años, el salario y las familias (`vacante.reetiquetar`, 58 % del procesador) y para
# las funciones del cargo (`contenido.evidencia`, 25 %). Las dos son funciones puras del título, la descripción y el
# cargo (más el mapa de cargos y los archivos de `datos/`, fijos mientras corre el servidor): se recuerdan en una
# memoria acotada del proceso. La clave lleva una huella de la descripción (no el texto) para ocupar poco. Solo se
# usa con el mapa de cargos de siempre: con otro (`familias.configurar`, que solo hace la búsqueda) se calcula.
MAX_REETIQUETADAS = 4096
MAX_EVIDENCIAS = 4096


class _Memoria:
    """Memoria LRU con tope de entradas, segura entre hilos (el panel atiende varias peticiones a la vez)."""

    def __init__(self, maximo):
        self.maximo, self._datos, self._cerrojo = maximo, OrderedDict(), threading.Lock()

    def obtener(self, clave, calcular):
        with self._cerrojo:
            if clave in self._datos:
                self._datos.move_to_end(clave)
                return self._datos[clave]
        valor = calcular()  # fuera del cerrojo: dos hilos pueden calcular lo mismo, el resultado es idéntico
        with self._cerrojo:
            self._datos[clave] = valor
            self._datos.move_to_end(clave)
            while len(self._datos) > self.maximo:
                self._datos.popitem(last=False)
        return valor

    def __len__(self):
        return len(self._datos)

    def vaciar(self):
        with self._cerrojo:
            self._datos.clear()


_REETIQUETADAS = _Memoria(MAX_REETIQUETADAS)
_EVIDENCIAS = _Memoria(MAX_EVIDENCIAS)


def _huella(texto):
    return hashlib.blake2b(texto.encode("utf-8", "surrogatepass"), digest_size=16).digest()


def _reetiquetar_publicada(base):
    """Lo mismo que `vacante.reetiquetar(base, publicada=True)`. Con `publicada=True` solo lee el título y la
    descripción y solo escribe las etiquetas que salen de ellos, así que se recuerdan esas etiquetas y se ponen sobre
    `base` (cada llamada recibe sus propias copias: nada de la memoria se comparte con quien las usa)."""
    if "titulo" not in base:
        return vacante.reetiquetar(base, publicada=True)  # mismo error de siempre
    titulo, descripcion = base["titulo"], base.get("_descripcion", "")
    if not isinstance(titulo, str) or not isinstance(descripcion, str) or not _mapa_de_siempre():
        return vacante.reetiquetar(base, publicada=True)

    def calcular():
        sola = vacante.reetiquetar({"titulo": titulo, "_descripcion": descripcion}, publicada=True)
        return {k: x for k, x in sola.items() if k not in ("titulo", "_descripcion")}
    etiquetas = _REETIQUETADAS.obtener((titulo, _huella(descripcion)), calcular)
    base.update(deepcopy(etiquetas))
    return base


def _mapa_de_siempre():
    return familias.mapa() is familias.mapa_base()


def _avisos_de_funciones(titulo, descripcion, cargo, clave_cargo):
    """`contenido.avisos(contenido.evidencia(…))`, recordado por (título, descripción, cargo). `clave_cargo` es la copia
    del cargo de la asignación en JSON: `cargo` sale de ella con `cargo_operativo`, que también es pura."""
    from panel import contenido

    def calcular():
        return tuple(contenido.avisos(contenido.evidencia(titulo, descripcion, cargo)))
    if not isinstance(titulo, str) or not isinstance(descripcion, (str, type(None))) or not _mapa_de_siempre():
        return list(calcular())
    return list(_EVIDENCIAS.obtener((titulo, _huella(descripcion or ""), descripcion is None, clave_cargo), calcular))


def resultados(repo, cliente_id=None, fecha=None):
    # P-12.10: dentro de una carga la misma descripción se normaliza varias veces (idioma, inglés, años, funciones); la
    # memoria de P-12.2 vale mientras dura la carga y se vacía al terminar.
    with normalizar.con_memoria():
        return _calcular_resultados(repo, cliente_id, fecha)


def _calcular_resultados(repo, cliente_id, fecha):
    from panel import contenido, resumen_asignacion as resumenes
    r = repo.resultados(cliente_id, fecha)
    salida, vistas, por_guardar = [], {}, []
    operativos = {}  # el cargo de cada asignación, rellenado una sola vez (contrato v49)
    # Una búsqueda de un día anterior ya se entregó: sus enlaces dejan de recomprobarse y caducan a las 6 h (contrato
    # v9). Sus vacantes compatibles se muestran «Entregada el …», no «por confirmar» (13 nov).
    dia = ((r.get("ejecucion") or {}).get("fecha") or "")[:10]
    pasada = _es_dia_anterior(r)
    vigentes = _ConfiguracionVigente(repo, r)
    from panel.revision import estado_comprobacion
    # P-21.34: con el resumen guardado de cada asignación (SQL 026) no hace falta la descripción; las que no lo pueden
    # usar la reciben en una sola lectura y su resumen se guarda en segundo plano para la próxima vez.
    for row, resumen in resumenes.preparar(repo, r["filas"], vigentes):
        v = row.get("catalogo_vacantes") or {}
        datos = v.get("datos") or {}
        if resumen:
            actual = resumenes.actual_ligera(datos, resumen)
        else:
            # Los datos públicos no traen las observaciones de ubicación ni el origen de la fecha: conservar lo que
            # calculó la bodega en vez de rehacerlo con menos evidencia.
            actual = _reetiquetar_publicada(dict(datos, _descripcion=v.get("description_full") or datos.get("_descripcion", "")))
            nuevo = resumenes.para_guardar(row)
            if nuevo:
                por_guardar.append(nuevo)
        # Contrato v16: una vacante confirmada en la bandeja se evalúa con los países decididos. En el catálogo seguía
        # archivada solo por «elegibilidad regional por confirmar»: eso ya no la retira.
        from panel.revision import aplicar_confirmacion
        confirmada = aplicar_confirmacion(actual, row.get("explicacion"))
        if confirmada is not actual:
            actual = confirmada
            if v.get("status") == "archived" and v.get("reason") == "elegibilidad regional por confirmar":
                v = dict(v, status="active")
                row = dict(row, catalogo_vacantes=v)
        ampliacion = next((e["ampliacion"] for e in row.get("explicacion") or [] if isinstance(e, dict) and e.get("ampliacion")), "")
        # Contrato v49: el cargo operativo (con los nombres sugeridos y la huella heredada), también para asignaciones
        # anteriores: antes una vacante que entró por un nombre sugerido quedaba «no corresponde al cargo».
        clave_cargo = json.dumps(row["cargo_configuracion"], sort_keys=True, ensure_ascii=False, default=str)
        if clave_cargo not in operativos:
            operativos[clave_cargo] = contenido.cargo_operativo(row["cargo_configuracion"])
        cargo = operativos[clave_cargo]
        # Aprobada por el operador en «Por confirmar» (v25/v49): el título ya se decidió a mano. La marca es
        # `{"aprobada_por": …}`; las asignaciones anteriores a v49 traen `{"funciones": True}`.
        aprobada = any(isinstance(e, dict) and (e.get("aprobada_por") or e.get("funciones") is True)
                       for e in row.get("explicacion") or [])
        # 7.H: la misma regla que usa la Bodega para «ya no encaja» (perfil + título del cargo, con cercanos; v27).
        filtros = encaja_asignada(actual, row["filtros"], cargo, hoy(), ampliacion, aprobada)
        no_encaja = ""
        if filtros["compatible"] and not pasada:
            no_encaja = vigentes.motivo(row, actual, ampliacion, aprobada)
            if no_encaja:
                filtros["compatible"] = False
                filtros["motivos"].append(no_encaja)
        if not aprobada and actual.get("tipo") != "post":  # un post no trae funciones que comparar
            filtros["avisos"] = [*filtros.get("avisos", []), *(list(resumen["avisos_funciones"]) if resumen else
                                 _avisos_de_funciones(actual["titulo"], actual.get("_descripcion"), cargo, clave_cargo))]
        es_post = actual.get("tipo") == "post"  # contrato v11: post de LinkedIn sin ficha formal, con su etiqueta
        no_apta = contrato.entregable_post(actual) if es_post else contrato.entregable(actual, panel=True)
        enlace = enlace_utilizable(row) if filtros["compatible"] and not no_apta else ""
        clave = row["vacante_id"]
        if clave in vistas and (vistas[clave]["estado"] == "lista" or not enlace):
            continue
        lugar, lugar_portal = paises.ubicacion_a_mostrar(datos.get("ubicacion"))  # P-7.F: el cliente ve la corregida
        ficha = {"id": clave, "titulo": datos.get("titulo", ""), "empresa": datos.get("empresa", ""),
            "ubicacion": lugar, "ubicacion_portal": lugar_portal, "modalidad": datos.get("modalidad", ""),
            "idioma": datos.get("idioma", ""), "publicada": datos.get("fecha_publicacion", ""),
            "experiencia": datos.get("anos_min"), "match_grade": row["match_grade"],
            "explicacion": row["explicacion"], "cargo_id": row["cargo_id"], "enlace": enlace,
            "enlace_directo": datos.get("enlace_directo", ""),
            "cargo_nombre": (row.get("cargo_configuracion") or {}).get("nombre", ""),
            "estado": "lista" if enlace else "retirada" if v.get("status") != "active" else
                      "no_encaja" if no_encaja else
                      "entregada" if pasada and filtros["compatible"] and not no_apta else "por_confirmar",
            "entregada_el": dia if pasada else "",
            "motivos": filtros["motivos"], "avisos": filtros.get("avisos", []), "ampliacion": ETIQUETAS_AMPLIACION.get(ampliacion, "") if not es_post else "",
            "tipo": "post" if es_post else "", "contacto": (datos.get("contacto") or {}) if es_post else {},
            "post_ubicacion": post_ubicacion(actual),
            "post_sin_dato": filtros.get("faltan", []) if es_post else []}  # P-20.7: lo que el post no dice
        if ficha["estado"] == "por_confirmar" and not pasada:
            # P-21.34 (12.13): «Sirve» comprueba el enlace en segundo plano; mientras tanto no se comparte.
            comprobacion = estado_comprobacion(clave)
            if comprobacion and comprobacion["estado"] == "comprobando":
                ficha["estado"] = "comprobando"
            elif comprobacion:
                ficha["motivos"] = [*ficha["motivos"], "no se pudo comprobar el enlace al confirmar: "
                                    + (comprobacion.get("motivo") or "sin respuesta")]
        if ficha["estado"] == "entregada" and enlaces.sirve(datos.get("enlace") or ""):
            ficha["enlace"] = datos["enlace"]  # para consultarla; no cuenta como lista ni va al WhatsApp
        if clave in vistas:
            salida[salida.index(vistas[clave])] = ficha
        else:
            salida.append(ficha)
        vistas[clave] = ficha
    resumenes.guardar_en_segundo_plano(repo, por_guardar)
    por_id = numeros(repo, [v["id"] for v in salida])
    for v in salida:
        v["numero"] = por_id.get(v["id"])
    salida.sort(key=calidad)  # estable: a igualdad se conserva el orden en que se asignaron
    # Contrato v48: de un día anterior también se pueden copiar las ya entregadas (se comprueban al copiar).
    return {**{k: r[k] for k in ("ejecucion", "clientes")}, "vacantes": salida,
            "listas": sum(v["estado"] == "lista" for v in salida), "dia_anterior": pasada,
            "para_copiar": sum(v["estado"] in copiables(pasada) for v in salida)}


def copiables(dia_anterior):
    """Contrato v48: los estados que entran en «Copiar WhatsApp»: de hoy, las listas; de un día anterior, también las
    ya entregadas que siguen siendo compatibles (nunca las retiradas ni las por confirmar)."""
    return ("lista", "entregada") if dia_anterior else ("lista",)


def _es_dia_anterior(r):
    dia = ((r.get("ejecucion") or {}).get("fecha") or "")[:10]
    return bool(dia) and dia < hoy()



def ficha(repo, vacante_id, traer=True, obtener=None):
    """Contrato v29: lo que muestra el panel a la derecha de la lista. La descripción va en bloques de texto (nunca
    HTML). Si el catálogo no la tiene, se lee una sola vez de la ficha original (lista fija de dominios, 1 MB, 12 s) y
    se guarda para la próxima vez."""
    from buscador import ficha as fichas
    fila = repo.vacante(vacante_id)
    if not fila:
        raise ErrorRepositorio("Esa vacante ya no está en la base. Recarga la lista.", 404)
    datos = fila.get("datos") or {}
    texto, origen = fila.get("description_full") or datos.get("_descripcion") or "", "guardada"
    urls = [datos.get("enlace_directo"), datos.get("enlace"), *(datos.get("enlaces_alternativos") or [])]
    if not texto.strip() and datos.get("tipo") != "post":
        texto, origen = "", "sin_descripcion"
        if traer:
            try:
                texto = fichas.traer_descripcion(urls, datos.get("titulo", ""), obtener=obtener)
            except Exception as e:  # noqa: BLE001 - una ficha caída no debe romper el panel
                registro.aviso("servicio:ficha", e)
            if texto:
                origen = "traida"
                try:
                    repo.guardar_descripcion(vacante_id, texto)
                except Exception as e:  # noqa: BLE001 - se muestra aunque no se pueda guardar
                    registro.aviso("servicio:ficha-guardar", e)
    lugar, lugar_portal = paises.ubicacion_a_mostrar(datos.get("ubicacion"))  # P-7.F
    return {"id": vacante_id, "titulo": datos.get("titulo", ""), "empresa": datos.get("empresa", ""),
            "ubicacion": lugar, "ubicacion_portal": lugar_portal, "modalidad": datos.get("modalidad", ""),
            "salario": datos.get("salario") or "", "publicada": datos.get("fecha_publicacion", ""),
            "anos_min": datos.get("anos_min"), "ingles": datos.get("ingles") or "", "nivel": datos.get("nivel") or "",
            "enlace": datos.get("enlace", ""), "enlace_directo": datos.get("enlace_directo", ""),
            "tipo": datos.get("tipo") or "", "activa": fila.get("status", "active") == "active",
            "bloques": fichas.bloques(texto), "origen": origen if texto else "sin_descripcion"}


def resumen_clientes(repo, fecha=None, dias=7):
    """Paso 8 (Resumen por cliente): recibidas de cada cliente en las últimas búsquedas, de la más antigua a la de
    hoy. Solo conteos por id; los nombres los pone el panel privado."""
    fecha = fecha or hoy()
    ejecuciones = [e for e in repo.historial_ejecuciones(dias) if str(e.get("fecha", "")) <= fecha][:dias]
    conteo = repo.asignaciones_por_cliente([str(e["id"]) for e in ejecuciones])
    por_dia = []
    for e in reversed(ejecuciones):
        clientes = {}
        for (ejecucion, cliente), n in conteo.items():
            if ejecucion == str(e["id"]):
                clientes[cliente] = clientes.get(cliente, 0) + n
        por_dia.append({"fecha": str(e["fecha"]), "estado": e.get("estado", ""), "clientes": clientes})
    # «Le llega bien» (Oscar, 1 dic): por perfil, para la marca verde de las tarjetas (regla en `cobertura.py`).
    perfiles = {}
    if hasattr(repo, "asignaciones_por_perfil"):
        try:
            perfiles = {pid: {"le_llega_bien": bien} for pid, bien in llega_bien_por_perfil(repo, fecha).items()}
        except Exception as e:  # noqa: BLE001 - sin la marca verde el Resumen se muestra igual
            registro.aviso("servicio:le-llega-bien", e)
    return {"fecha": fecha, "busqueda_de_hoy": any(d["fecha"] == fecha for d in por_dia), "dias": por_dia,
            "perfiles": perfiles}


SEGUNDOS_DIA_ANTERIOR = 30  # contrato v48: tope para comprobar al momento los enlaces de un día anterior


def whatsapp(repo, cliente_id, fecha=None, resultados=None, contactos=None, cuantas=10, comprobar=None,
             segundos=SEGUNDOS_DIA_ANTERIOR, por_empresa=None):
    """El mensaje para copiar. El servidor pasa los `resultados` y `contactos` que ya tiene en memoria (18 nov).
    Contrato v43 (regla 7): el operador elige `cuantas` (10 por defecto, como el borrador diario); las que quedan fuera
    van en «Tengo N más…». Con más de 10, el texto se entrega también en `partes` de 10.
    P-24.5: el máximo por empresa también lo elige el operador (`por_empresa`, 2 por defecto) y la respuesta dice por
    qué faltan (`resumen`: «Van 6 de 20: 14 fuera por máximo de 2 por empresa»), con las cifras por motivo.
    Contrato v48: de un día anterior entran también las ya entregadas; las que no tienen el enlace comprobado en 24 h se
    comprueban al momento (`comprobar`, con tope de `segundos`) y las cerradas o sin comprobar se quitan."""
    r = resultados if resultados is not None else globals()["resultados"](repo, cliente_id, fecha)
    from panel import borradores
    anterior = _es_dia_anterior(r)
    dia = ((r.get("ejecucion") or {}).get("fecha") or "")[:10]
    candidatas = [v for v in r["vacantes"] if v["estado"] in copiables(anterior)]
    quitadas = {"cerradas": 0, "sin_comprobar": 0}
    if anterior:
        candidatas, quitadas = _comprobar_anteriores(repo, candidatas, cuantas, comprobar, segundos)
    tope = borradores.POR_EMPRESA if por_empresa is None else por_empresa
    elegidas, empresas, por_motivo = [], {}, {"por_empresa": 0, "por_cuantas": 0}
    for v in candidatas:
        empresa = borradores._empresa(v)
        if len(elegidas) >= cuantas:
            por_motivo["por_cuantas"] += 1
        elif borradores.es_post(v) or empresas.get(empresa, 0) < tope:
            empresas[empresa] = empresas.get(empresa, 0) + 1
            elegidas.append(v)
        else:
            por_motivo["por_empresa"] += 1
    sobran = sum(por_motivo.values())
    listas = borradores.con_posts(elegidas)  # P-21.2: los posts ya no se cortan (antes, solo hasta 5)
    nota = _nota_dia_anterior(quitadas) if anterior else ""
    cifras = {"candidatas": len(candidatas), "fuera_por_empresa": por_motivo["por_empresa"],
              "fuera_por_cuantas": por_motivo["por_cuantas"], "por_empresa": tope}
    if not listas:
        nota = ("Ninguna vacante de ese día sigue con el enlace abierto y comprobado." if anterior else
                "No hay vacantes con filtros y enlace vigentes para copiar.")
        return {"texto": "", "partes": [], "vacantes": 0, "nota": nota, "sobran": 0, "resumen": "", **cifras}
    # Misma plantilla humana que los borradores diarios (contrato v10): cargo y lista, sin enumerar filtros.
    grupos = {}
    for v in listas:
        grupos.setdefault(v.get("cargo_nombre") or "tu perfil", []).append(v)
    if contactos is None:
        contactos = repo.contactos() if hasattr(repo, "contactos") else []
    contacto = next((c for c in contactos
                     if c.get("cliente_id") == cliente_id), {})
    nombre = contacto.get("nombre_saludo", "")
    # P-21.42: con la plantilla que el operador guardó (la misma que el mensaje del día de esa persona).
    plantilla = borradores.plantilla_para(borradores.leer_plantilla(repo), dia or hoy(), str(cliente_id or ""))
    texto = borradores.texto(nombre, list(grupos.items()), dia or hoy(), str(cliente_id or ""), mas=sobran,
                             todas_de_hoy=not anterior, plantilla=plantilla)
    return {"texto": texto, "partes": partir_mensaje(texto), "vacantes": len(listas), "sobran": sobran, "nota": nota,
            "resumen": resumen_copia(len(listas), len(candidatas), por_motivo, tope, cuantas), **cifras}


def resumen_copia(van, de, por_motivo, tope, cuantas):
    """P-24.5: la verdad en pantalla al copiar. «Van 6 de 20: 14 fuera por máximo de 2 por empresa.» Sin nada fuera,
    solo «Van N de N.»"""
    motivos = []
    if por_motivo["por_empresa"]:
        motivos.append(f"{por_motivo['por_empresa']} fuera por máximo de {tope} por empresa")
    if por_motivo["por_cuantas"]:
        motivos.append(f"{por_motivo['por_cuantas']} fuera porque pediste {cuantas}")
    return f"Van {van} de {de}" + (": " + "; ".join(motivos) if motivos else "") + "."


def _nota_dia_anterior(quitadas):
    nota = "Son de un día anterior: sus enlaces se comprobaron ahora."
    if quitadas["cerradas"]:
        nota += f" Se quitaron {quitadas['cerradas']} que ya cerraron."
    if quitadas["sin_comprobar"]:
        nota += f" {quitadas['sin_comprobar']} no se pudieron comprobar y no van."
    return nota


VENTANA_DIA_ANTERIOR = 60  # contrato v48: como mucho tantas ya entregadas se comprueban al copiar


def _comprobar_anteriores(repo, candidatas, cuantas, comprobar, segundos):
    """Contrato v48: de un día anterior, las «entregada» (sin comprobación de 24 h; si la tuvieran ya serían «lista»)
    se comprueban ahora, en orden y solo las que podrían entrar (`cuantas`·2 + 5, por los 2 por empresa). Nunca se
    manda un enlace cerrado ni uno sin comprobar. Sin `comprobar` (demostración) se toman como vienen.
    Devuelve (candidatas utilizables, {"cerradas", "sin_comprobar"})."""
    quitadas = {"cerradas": 0, "sin_comprobar": 0}
    if comprobar is None:
        return candidatas, quitadas
    from buscador import verificar_enlaces
    ventana = [v for v in candidatas if v["estado"] == "entregada"][:min(VENTANA_DIA_ANTERIOR, cuantas * 2 + 5)]
    # Copias propias: `candidatas` son la copia en memoria de los resultados y no se tocan.
    revisar = [{"id": v["id"], "titulo": v["titulo"], "enlace": v.get("enlace", ""),
                "enlace_directo": v.get("enlace_directo", "")} for v in ventana]
    cache = {}
    if revisar:
        verificar_enlaces.auditar(revisar, cache, maximo=len(revisar), segundos=segundos, comprobar_url=comprobar)
    resultado = {w["id"]: verificar_enlaces.anotar(w, cache) for w in revisar}
    for vid, ver in resultado.items():
        if ver["estado"] == "verificada":
            _guardar_comprobacion(repo, vid, ver)
    salida = []
    for v in candidatas:
        ver = resultado.get(v["id"])
        if ver is None:
            if v["estado"] == "lista":
                salida.append(v)
        elif ver["estado"] == "verificada":
            salida.append(dict(v, enlace=ver.get("url_utilizable") or v["enlace"]))
        else:
            quitadas["cerradas" if ver["estado"] == "rechazada" else "sin_comprobar"] += 1
    return salida, quitadas


def _guardar_comprobacion(repo, vacante_id, verificacion):
    """Que la próxima vez ya cuente como comprobada (como al confirmar en «Por confirmar»)."""
    try:
        fila = repo.vacante(vacante_id) or {}
        if fila.get("datos"):
            repo.actualizar_catalogo_datos(vacante_id, dict(fila["datos"], verificacion=verificacion))
    except ErrorRepositorio as e:
        registro.aviso("servicio:whatsapp-anterior", e)


def partir_mensaje(texto, por_parte=10):
    """Parte el mensaje en trozos de hasta `por_parte` vacantes, sin cortar ninguna: el saludo va con la primera y el
    cierre con la última. La numeración sigue de una parte a la otra. Con varios cargos (`*Cargo*`), el título nunca
    queda suelto al final de una parte y se repite al empezar la siguiente (revisión Thermos del 18 nov)."""
    partes, actual, n, titulo = [], [], 0, ""
    for parrafo in texto.split("\n\n"):
        es_vacante = bool(re.match(r"^\d+\. ", parrafo))
        es_titulo = bool(re.fullmatch(r"\*[^*\n]+\*", parrafo))
        if es_vacante and n == por_parte:
            arrastre = []
            if actual and re.fullmatch(r"\*[^*\n]+\*", actual[-1]):
                arrastre = [actual.pop()]
            elif titulo:
                arrastre = [titulo]
            partes.append("\n\n".join(actual))
            actual, n = arrastre, 0
        if es_titulo:
            titulo = parrafo
        actual.append(parrafo)
        n += es_vacante
    partes.append("\n\n".join(actual))
    return partes


def proponer_funciones(repo, cargo):
    """Contrato v25: huella de funciones propuesta para un cargo con el catálogo vigente. Sin IA."""
    from panel import funciones
    from panel.terminos import grado
    vacantes = repo.catalogo_vigente()["vacantes"]
    del_cargo = [v["id"] for v in vacantes if v.get("titulo") and grado(v["titulo"], cargo)[0] in ("exacto", "similar")]
    elegidos = set(del_cargo)
    otros = [v["id"] for v in vacantes if v["id"] not in elegidos]
    del_cargo, otros = funciones.muestra_estable(del_cargo, 150), funciones.muestra_estable(otros, 300)
    textos = repo.descripciones(del_cargo + otros)
    con_texto = [textos[i] for i in del_cargo if len(textos.get(i) or "") >= 200]
    if len(con_texto) < 5:
        return {"funciones": [], "vacantes": len(con_texto),
                "motivo": "Aún no hay vacantes suficientes de este cargo con descripción para proponer funciones."}
    propuestas = funciones.proponer(con_texto, [textos[i] for i in otros if textos.get(i)],
                                    excluir=[cargo.get("nombre", ""), *cargo.get("terminos_exactos", [])])
    return {"funciones": propuestas, "vacantes": len(con_texto), "motivo": "" if propuestas else
            "No se encontraron términos que distingan claramente a este cargo."}

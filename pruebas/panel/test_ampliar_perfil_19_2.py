"""P-19.2 (decisión de Oscar, 29 nov): cuando una persona va bajo su meta porque el mercado no publica bastantes vacantes
nuevas de su cargo, el panel le PROPONE al operador términos del mapa para ampliar el cargo, con cuántas vacantes más le
llegarían. Nunca se añade nada solo. Sin IA. Datos ficticios."""
from collections import Counter
from datetime import date, timedelta

import pytest

from panel import servicio, terminos
from panel.afinidad import ligera
from panel.repositorio import RepositorioDemo, configuracion_demo

FECHA = "2026-11-17"


def _vacante(n, titulo, **cambios):
    datos = {"id": f"v{n}", "titulo": titulo, "paises": ["CO"], "confianza_pais": "alta", "modalidad": "remoto",
             "idioma": "es", "fecha_estimada": False,
             "fecha_publicacion": (date.fromisoformat(FECHA) - timedelta(days=2)).isoformat(),
             "anos_min": None, "ingles": "", "verificacion": {"estado": "verificada"}, **cambios}
    return ligera(datos, "")


def _cfg(**perfil):
    """Un solo perfil activo, en «Product Designer» (similares UX/UI/Interaction Designer), en Colombia y remoto."""
    cfg = configuracion_demo()
    base = cfg["perfiles"][0]
    cfg["perfiles"] = [{**base, "ubicaciones": [], "meta_diaria": 10, **perfil}]
    cfg["clientes"] = [c for c in cfg["clientes"] if c["id"] == base["cliente_id"]]
    cfg["cargos"] = [c for c in cfg["cargos"] if c["id"] == base["cargo_id"]]
    return cfg


def _repo(cfg, vacantes, recibidas_dias, ya=()):
    """`recibidas_dias`: lo que recibió cada día, del más reciente al más antiguo."""
    pid = cfg["perfiles"][0]["id"]
    repo = RepositorioDemo()
    repo.operativa = lambda fecha: {"revision": 1, "configuracion": cfg}
    repo.versiones = lambda revisiones: {int(r): cfg for r in revisiones}
    repo.ejecuciones = lambda: [{"id": f"e{i}", "fecha": (date.fromisoformat(FECHA) - timedelta(days=i)).isoformat(),
                                 "revision": 1} for i in range(len(recibidas_dias))]
    repo.asignaciones_por_perfil = lambda ids: Counter({(f"e{i}", pid): n for i, n in enumerate(recibidas_dias)})
    repo.catalogo_vigente = lambda: {"actualizado": "prueba-" + str(id(vacantes)), "vacantes": vacantes,
                                     "entregadas_vacantes": []}
    repo.recibidas = lambda ids: {pid: set(ya)}
    return repo, pid


def _fila(repo, pid):
    return next(f for f in servicio.cobertura(repo, FECHA)["perfiles"] if f["perfil_id"] == pid)


# Las del cargo ya le llegaron todas (causa «pocas en fuentes»); en la bodega hay oficios vecinos que no reconoce.
VACANTES = [_vacante(1, "Product Designer"), _vacante(2, "UX Designer"),
            *[_vacante(10 + i, "UX Researcher") for i in range(3)],
            *[_vacante(20 + i, "Service Designer") for i in range(2)],
            _vacante(30, "Diseñador Web"),
            _vacante(40, "UX Researcher", idioma="pt"),           # no le sirve por idioma: no suma
            _vacante(41, "Service Designer", modalidad="presencial")]  # no le sirve por lugar: no suma


def test_propone_terminos_del_mapa_ordenados_por_ganancia():
    repo, pid = _repo(_cfg(), VACANTES, [3, 2, 4, 3, 2, 3, 2], ya={"v1", "v2"})
    fila = _fila(repo, pid)
    assert fila["causa_codigo"] == servicio.CAUSA_POCAS_EN_FUENTES and fila["estado"] == "pendiente"
    propuestas = {a["termino"]: a for a in fila["ampliar"]}
    assert propuestas["ux researcher"]["total"] == 3 and propuestas["ux researcher"]["campo"] == "terminos_similares"
    assert propuestas["service designer"]["total"] == 2
    assert propuestas["diseñador web"]["campo"] == "terminos_cercanos"  # un oficio vecino va a «cercanos»
    totales = [a["total"] for a in fila["ampliar"]]
    assert totales == sorted(totales, reverse=True) and all(totales)  # por ganancia y nada con 0
    assert len(fila["ampliar"]) <= servicio.MAX_AMPLIAR
    assert propuestas["ux researcher"]["por_dia"] == round(3 / 30, 1)
    assert fila["cargo_id"] == _cfg()["cargos"][0]["id"]


def test_no_propone_lo_que_el_cargo_ya_tiene():
    cfg = _cfg()
    cfg["cargos"][0]["terminos_similares"] += ["UX Researcher"]
    repo, pid = _repo(cfg, VACANTES, [3] * 7, ya={"v1", "v2", "v10", "v11", "v12", "v40"})
    terminos_propuestos = {terminos.normalizar.titulo_base(a["termino"]) for a in _fila(repo, pid)["ampliar"]}
    assert "ux researcher" not in terminos_propuestos and "ux designer" not in terminos_propuestos
    assert "service designer" in terminos_propuestos


def test_no_propone_a_quien_cumple_su_meta():
    repo, pid = _repo(_cfg(), VACANTES, [12, 11, 3, 3, 3, 10, 12], ya={"v1", "v2"})
    assert _fila(repo, pid)["ampliar"] == []  # hoy cumple: no hay causa
    # Hoy bajo, pero solo 2 de sus últimos 7 días bajo la meta: tampoco.
    repo, pid = _repo(_cfg(), VACANTES, [9, 4, 10, 10, 10, 10, 10, 2, 2], ya={"v1", "v2"})
    fila = _fila(repo, pid)
    assert fila["causa_codigo"] == servicio.CAUSA_POCAS_EN_FUENTES and fila["ampliar"] == []


def test_no_propone_si_la_causa_es_otra():
    # Tiene vacantes listas que aún no recibió: la próxima búsqueda se las da; ampliar no es lo que falta.
    repo, pid = _repo(_cfg(), VACANTES, [3] * 7)
    fila = _fila(repo, pid)
    assert fila["causa_codigo"] == servicio.CAUSA_LISTAS_SIN_RECIBIR and fila["ampliar"] == []


def test_sin_datos_suficientes_no_propone():
    repo, pid = _repo(_cfg(), VACANTES, [2, 2], ya={"v1", "v2"})
    assert _fila(repo, pid)["ampliar"] == []  # «aún sin datos»: menos de 3 búsquedas


@pytest.mark.parametrize("codigo,dias,esperado", [
    (servicio.CAUSA_POCAS_EN_FUENTES, [3, 3, 3], True),
    (servicio.CAUSA_SIN_VACANTES_CARGO, [3, 12, 3, 12, 3], True),
    (servicio.CAUSA_POCAS_EN_FUENTES, [3, 3, 12, 12, 12, 12, 12, 3, 3], False),  # solo cuentan los últimos 7
    (servicio.CAUSA_AJUSTE_PERFIL, [3] * 7, False),
    (servicio.CAUSA_OTRO_PAIS, [3] * 7, False),
    (servicio.CAUSA_POR_COMPROBAR, [3] * 7, False),
    (servicio.CAUSA_LISTAS_SIN_RECIBIR, [3] * 7, False),
    ("", [3] * 7, False),
])
def test_regla_de_cuando_se_propone(codigo, dias, esperado):
    assert servicio.debe_ampliar(codigo, dias, 10) is esperado


def test_los_terminos_salen_solo_del_mapa():
    cargo = {"nombre": "Product Designer", "terminos_exactos": ["Product Designer"],
             "terminos_similares": ["UX Designer"], "terminos_excluidos": ["researcher"], "terminos_cercanos": []}
    propuestas = terminos.propuestas_del_mapa(cargo)
    claves = [terminos.normalizar.titulo_base(t) for t, _, _ in propuestas]
    assert len(claves) == len(set(claves)) and "ux designer" not in claves and "product designer" not in claves
    assert not any("researcher" in c.split() for c in claves)  # lo que choca con un excluido no se propone
    assert all(" " in c for c in claves)  # nunca títulos de una sola palabra
    assert {o for _, _, o in propuestas} <= {"similar", "cercano", "vecina"}
    assert any(o == "vecina" for _, _, o in propuestas)  # familias que listan a la suya como cercana
    assert terminos.propuestas_del_mapa({"nombre": "Oficio que no existe en el mapa"}) == ()


# ── P-19.4: techo del mercado ─────────────────────────────────────────────────────────────────────────────────────────
def _hace(dias, n, titulo, **cambios):
    return _vacante(n, titulo, fecha_publicacion=(date.fromisoformat(FECHA) - timedelta(days=dias)).isoformat(),
                    **cambios)


def test_techo_cuenta_nuevas_de_7_dias_que_pasan_lugar_e_idioma():
    vacantes = [_hace(0, 1, "Product Designer"), _hace(3, 2, "UX Designer"), _hace(6, 3, "Product Designer"),
                _hace(7, 4, "Product Designer"),                          # fuera de los 7 días: no cuenta
                _hace(2, 5, "Product Designer", idioma="pt"),             # idioma: no cuenta
                _hace(2, 6, "Product Designer", modalidad="presencial"),  # lugar: no cuenta
                _hace(2, 7, "Product Designer", verificacion={"estado": "rechazada"}, _verificacion="rechazada"),
                _hace(1, 8, "UX Researcher")]                             # no es de su cargo: no cuenta
    repo, pid = _repo(_cfg(), vacantes, [3] * 7, ya={"v1", "v2", "v3", "v4", "v5", "v6", "v7"})  # lo recibido no cambia el techo
    fila = _fila(repo, pid)
    assert fila["causa_codigo"] == servicio.CAUSA_POCAS_EN_FUENTES
    assert fila["techo"] == {"por_dia": round(3 / 7, 1), "dias": 7, "meta": 10}


def test_techo_solo_donde_se_propone_ampliar():
    vacantes = [_hace(1, 1, "Product Designer")]
    repo, pid = _repo(_cfg(), vacantes, [12, 11, 3, 3, 3, 10, 12], ya={"v1"})  # hoy cumple
    assert _fila(repo, pid)["techo"] is None
    repo, pid = _repo(_cfg(), vacantes, [2, 2], ya={"v1"})  # aún sin datos
    assert _fila(repo, pid)["techo"] is None


def test_cada_termino_dice_cuanto_sube_el_techo():
    vacantes = [_hace(0, 1, "Product Designer"), _hace(1, 2, "UX Designer"),
                *[_hace(d, 10 + d, "UX Researcher") for d in range(0, 14, 2)]]  # 4 en los últimos 7 días
    repo, pid = _repo(_cfg(), vacantes, [3] * 7, ya={"v1", "v2"})
    propuestas = {a["termino"]: a for a in _fila(repo, pid)["ampliar"]}
    assert propuestas["ux researcher"]["nuevas_dia"] == round(4 / 7, 1)
    assert propuestas["ux researcher"]["total"] == 7  # lo demás de la 19.2 no cambia


def test_techo_no_cuenta_los_cargos_cercanos_que_el_cargo_ya_tiene():
    cfg = _cfg()
    cfg["cargos"][0]["terminos_cercanos"] = ["Diseñador Web"]
    vacantes = [_hace(1, 1, "Product Designer"), *[_hace(1, 20 + i, "Diseñador Web") for i in range(7)]]
    repo, pid = _repo(cfg, vacantes, [3] * 7, ya={"v1"} | {f"v{20 + i}" for i in range(7)})
    assert _fila(repo, pid)["techo"]["por_dia"] == round(1 / 7, 1)

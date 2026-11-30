"""P-21.10: «Buscar ahora» de verdad enfocado. Solo se busca lo que sirve a quien va bajo su meta (sus cargos, sus
lugares y sus idiomas) y lo de esa pasada solo se les asigna a ellos; la búsqueda diaria completa no cambia."""
import copy

from buscador import bodega, cobertura, refuerzo
from buscador.fuentes import linkedin_publico
from panel import ejecutor
from panel.repositorio import configuracion_demo, hoy
from pruebas.panel.test_lote_no_repetir import ConPasadas, _de, _del_lote
from pruebas.panel.test_recibidas_sin_tope import _vacante, cfg, registrar  # noqa: F401 (fixtures)


def _demo_solo_es():
    """Demo con dos Product Designer de solo español (como P01/P02) y el resto aceptando español e inglés."""
    c = copy.deepcopy(configuracion_demo())
    designers = [p for p in c["perfiles"] if p["cargo_id"] == c["perfiles"][0]["cargo_id"]]
    for p in (designers[0], designers[2]):
        p["idiomas"] = ["es"]
    return c, {designers[0]["id"], designers[2]["id"]}, "cargo:" + designers[0]["cargo_id"]


def test_cargos_sin_enfocados_no_se_buscan_y_el_mapa_sigue_igual():
    c, foco, rid = _demo_solo_es()
    normal, _, motor_normal = ejecutor.preparar({"configuracion": c}, hoy())
    mapa, _, motor = ejecutor.preparar({"configuracion": c}, hoy(), enfocar=foco)
    # El mapa (clasificación) y los roles (lote) son los mismos; solo cambia qué se busca.
    assert [f["id"] for f in mapa] == [f["id"] for f in normal]
    assert all("buscar" not in f for f in normal)  # la diaria completa no cambia
    assert {f["id"] for f in mapa if f["buscar"]} == {rid}
    assert motor["paises_activos"] == motor_normal["paises_activos"]  # la limpieza de la bodega no depende del foco
    with ejecutor.activar({"configuracion": c, "revision": 1}, hoy(), enfocar=foco):
        assert [f["id"] for f in bodega.mapa_busqueda()] == [rid]


def test_enfocar_solo_espanol_busca_en_ingles_solo_en_sus_lugares():
    # P-21.11 (orquestador, 30 nov): en LATAM muchos avisos en español usan títulos en inglés; quien solo acepta español
    # tiene también turnos con nombres en inglés, pero solo en sus lugares (nunca «GLOBAL» ni el remoto mundial).
    c, foco, rid = _demo_solo_es()
    mapa, _, _ = ejecutor.preparar({"configuracion": c}, hoy(), enfocar=foco)
    assert next(f for f in mapa if f["id"] == rid)["consultas_es"]
    with ejecutor.activar({"configuracion": c, "revision": 1}, hoy(), enfocar=foco):
        mapa = bodega.mapa_busqueda()
        titulos_es = {f["id"]: set(f.get("consultas_es") or ()) for f in mapa}
        combinaciones = linkedin_publico.combinaciones(mapa, [])
        turnos = cobertura.repartir(combinaciones, {}, hoy())
        lugares = set().union(*(p["lugares"] for p in cobertura._PERSONAS))
    assert {t[0] for t in turnos} == {rid}
    espanol = [t for t in turnos if cobertura._en_espanol(t, titulos_es)]
    ingles = [t for t in turnos if not cobertura._en_espanol(t, titulos_es)]
    assert espanol and ingles
    assert all(not cobertura._mundial(t[2]) and cobertura._claves_lugar(t[2]) & lugares for t in ingles)
    # Más profundidad: cada combinación vuelve hasta VUELTAS_FALTANTES veces (otros nombres o la página siguiente).
    assert len(turnos) == len({id(t) for t in turnos}) * cobertura.VUELTAS_FALTANTES


def test_quien_solo_habla_espanol_no_tiene_ingles_mundial_ni_de_otros_lugares():
    persona = {"familia": "cargo:x", "perfil": "p1", "lugares": ["CO", "REMOTO_CO"], "peso": 1, "idiomas": ["es"]}
    combinaciones = [("cargo:x", ["Product Designer"], "CO", {}), ("cargo:x", ["Diseñador de producto"], "CO:ES", {}),
                     ("cargo:x", ["Product Designer"], "REMOTO_MUNDO", {}), ("cargo:x", ["Product Designer"], "GLOBAL", {}),
                     ("cargo:x", ["Product Designer"], "MX", {})]
    cobertura.configurar_personas([persona])
    try:
        cobertura.configurar_faltantes(True)
        assert cobertura.de_personas(combinaciones)[0] == combinaciones[:2]
    finally:
        cobertura.configurar_personas()
        cobertura.configurar_faltantes()


def test_quien_acepta_ingles_si_busca_en_ingles_en_buscar_ahora():
    c, _, rid = _demo_solo_es()
    bilingue = next(p["id"] for p in c["perfiles"] if "cargo:" + p["cargo_id"] == rid and p["idiomas"] != ["es"])
    with ejecutor.activar({"configuracion": c, "revision": 1}, hoy(), enfocar={bilingue}):
        turnos = cobertura.repartir(linkedin_publico.combinaciones(bodega.mapa_busqueda(), []), {}, hoy())
    assert any(not cobertura.es_espanol(t[2]) for t in turnos)


def test_rescate_y_posts_gastan_solo_en_los_enfocados():
    deficit = {"p1": 3, "p2": 5}
    assert refuerzo._de_enfocados(deficit) == deficit  # fuera de «Buscar ahora», todos
    cobertura.configurar_personas([{"familia": "cargo:x", "perfil": "p1", "lugares": ["CO"], "peso": 1}])
    cobertura.configurar_faltantes(True)
    try:
        assert refuerzo._de_enfocados(deficit) == {"p1": 3}
    finally:
        cobertura.configurar_personas()
        cobertura.configurar_faltantes()


def _dos_iguales(c):
    c["perfiles"][1].update(c["perfiles"][0], id=c["perfiles"][1]["id"], cliente_id=c["perfiles"][1]["cliente_id"],
                              activo=True)
    return c["perfiles"][0], c["perfiles"][1]


def _registrar_enfocado(repo, c, bodega_, enfocar, nuevas=None):
    return ejecutor.registrar(repo, {"revision": 1, "configuracion": c}, hoy(), vacantes=bodega_, cache_enlaces={},
                              enfocar=enfocar, nuevas=nuevas)


def test_en_buscar_ahora_el_lote_solo_se_asigna_a_los_enfocados(cfg, registrar):  # noqa: F811
    p, otro = _dos_iguales(cfg)
    v = _vacante(1)
    repo = ConPasadas({"entregas_diarias": [_del_lote(cfg, v)]})
    _registrar_enfocado(repo, cfg, [], {p["id"]}, nuevas={v["id"]})
    assert _de(repo, p["id"]) == [v["id"]] and _de(repo, otro["id"]) == []
    informe = repo.ejecucion["resumen"]["buscar_ahora"]
    assert informe["perfiles"][p["id"]]["asignadas"] == 1 and informe["otras_asignadas"] == 0
    assert set(informe["perfiles"]) == {p["id"]}
    # La pasada siguiente (sin foco) le da al otro lo que le sirve, como siempre; el informe se conserva.
    registrar(repo, cfg, [])
    assert _de(repo, otro["id"]) == [v["id"]]
    assert repo.ejecucion["resumen"]["buscar_ahora"] == informe


def test_en_buscar_ahora_el_rescate_solo_completa_a_los_enfocados(cfg, registrar):  # noqa: F811
    p, otro = _dos_iguales(cfg)
    bodega_ = [_vacante(n) for n in range(1, 4)]
    repo = ConPasadas({"entregas_diarias": []})
    original = ejecutor._rescatar
    ejecutor._rescatar = lambda *a, **k: original(*a, **{**k, "comprobar": lambda *_, **__: None,
                                                          "subir": lambda filas: None})
    try:
        _registrar_enfocado(repo, cfg, bodega_, {p["id"]}, nuevas={v["id"] for v in bodega_})
    finally:
        ejecutor._rescatar = original
    assert len(_de(repo, p["id"])) == 3 and _de(repo, otro["id"]) == []
    informe = repo.ejecucion["resumen"]["buscar_ahora"]["perfiles"][p["id"]]
    assert informe["nuevas"] == 3 and informe["asignadas"] == 3
    assert "perfiles enfocados" in ejecutor.linea_foco(repo.ejecucion["resumen"]["buscar_ahora"])


def test_get_on_board_no_repite_el_mismo_nombre_por_las_vueltas(monkeypatch, tmp_path):
    from buscador.fuentes import (ats, computrabajo, elempleo, getonbrd, indeed, linkedin_apify, remotos,
                                  sitemaps_empleo)
    pedidas = []
    monkeypatch.setattr(getonbrd, "buscar", lambda cliente, consultas: (pedidas.append(list(consultas)) or
                                                                     ([], {"respondidas": list(consultas)})))
    monkeypatch.setattr(getonbrd, "catalogo", lambda *a, **k: ([], {}))
    for modulo in (linkedin_publico, indeed, linkedin_apify, computrabajo, elempleo, sitemaps_empleo):  # sin red
        monkeypatch.setattr(modulo, "buscar", lambda *a, **k: ([], {}))
    monkeypatch.setattr(remotos, "buscar", lambda *a, **k: ([], [], {}))
    monkeypatch.setattr(ats, "buscar", lambda *a, **k: ([], set(), {}))
    cfg_ = bodega.config()
    for clave in list(cfg_["presupuestos"]):
        if clave.endswith("busquedas") or clave.endswith("fichas"):
            cfg_["presupuestos"][clave] = 0
    cfg_["presupuestos"].update(getonbrd_busquedas=10, minutos_por_fuente=0)
    mapa = [{"id": "cargo:x", "consultas": ["A", "B"], "exactos": [], "similares": [], "lugares": []}]
    cobertura.configurar_faltantes(True)
    cobertura.configurar_personas([{"familia": "cargo:x", "perfil": "p1", "lugares": ["CO"], "peso": 1}])
    try:
        bodega.recoger(cfg_, {}, "2026-11-30", tmp_path, solo_mapa=mapa)
    finally:
        cobertura.configurar_faltantes()
        cobertura.configurar_personas()
    assert pedidas and len(pedidas[0]) == len(set(pedidas[0]))

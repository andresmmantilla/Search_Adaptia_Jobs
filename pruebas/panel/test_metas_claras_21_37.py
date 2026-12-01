"""P-21.37 (decisiones de Oscar, 1 dic): sin cupo/techo diario manual (el total del día es la suma de las metas) y cada
persona recibe su meta del DÍA, ni una más, sumando todas las pasadas. Caso real: un perfil de meta 10 recibió 27 (el
lote de su cargo y el del cruce con otro cargo se le asignaban sin tope fuera de «Buscar ahora»)."""
from panel import afinidad, ejecutor
from panel.modelos import Configuracion
from panel.repositorio import hoy
from pruebas.panel.test_lote_no_repetir import ConPasadas, _del_lote
from pruebas.panel.test_recibidas_sin_tope import _vacante, cfg  # noqa: F401 (fixture)


class DelDia(ConPasadas):
    """Como Supabase: lo asignado queda guardado y la pasada siguiente del mismo día lo lee."""
    def pedir(self, metodo, ruta, **op):
        if metodo == "POST" and ruta == "panel_asignaciones":
            guardadas = self.tablas.setdefault("panel_asignaciones", [])
            claves = {(a["perfil_id"], a["vacante_id"]) for a in guardadas}
            guardadas += [dict(a, id=f"{len(guardadas) + i:08d}") for i, a in enumerate(op["json"])
                          if (a["perfil_id"], a["vacante_id"]) not in claves]
        return super().pedir(metodo, ruta, **op)


def _suyas(repo, perfil_id):
    return {a["vacante_id"] for a in repo.asignadas if a["perfil_id"] == perfil_id}


def test_varias_pasadas_normales_no_pasan_la_meta_del_dia(cfg):  # noqa: F811
    p = cfg["perfiles"][0]
    p["meta_diaria"] = 10
    vacantes = [_vacante(n) for n in range(1, 31)]
    repo = DelDia({"entregas_diarias": []})
    totales = []
    for hasta in (6, 18, 30):  # la nocturna, la de cada hora y otra más tarde: el lote del día crece
        repo.tablas["entregas_diarias"] = [_del_lote(cfg, v) for v in vacantes[:hasta]]
        ejecutor.registrar(repo, {"revision": 1, "configuracion": cfg}, hoy(), vacantes=[], cache_enlaces={})
        totales.append(len(_suyas(repo, p["id"])))
    assert totales == [6, 10, 10]  # antes: 6, 18, 30


def test_lo_que_llega_del_cruce_con_otro_cargo_tampoco_pasa_la_meta(cfg):  # noqa: F811
    """Una vacante del lote de otro cargo que también es de su cargo (v43) le llega, pero dentro de su meta."""
    p = cfg["perfiles"][0]
    p["meta_diaria"] = 4
    otro = dict(cfg["cargos"][0], id="00000000-0000-4000-8000-000000000001", nombre="Diseñador de producto")
    cfg["cargos"].append(otro)
    vacantes = [_vacante(n) for n in range(1, 11)]
    repo = ConPasadas({"entregas_diarias": [_del_lote(cfg, v, cargo=len(cfg["cargos"]) - 1) for v in vacantes[:6]] +
                       [_del_lote(cfg, v) for v in vacantes[6:]]})
    ejecutor.registrar(repo, {"revision": 1, "configuracion": cfg}, hoy(), vacantes=[], cache_enlaces={})
    suyas = _suyas(repo, p["id"])
    assert len(suyas) == 4
    assert suyas == {v["id"] for v in vacantes[6:]}  # primero lo de su propio cargo


def test_la_regla_del_dia_es_una_sola():
    assert afinidad.tope_del_dia(10) == 10 and afinidad.tope_del_dia(3) == 3  # antes, nunca menos de 5
    assert afinidad.tope_del_dia(0) == 0 and afinidad.tope_del_dia(None) == 0
    assert afinidad.tope_del_dia(10, comunidad=True) == 5 and afinidad.tope_del_dia(3, comunidad=True) == 3
    assert afinidad.tope_del_dia(10, sin_lo_de_hoy=True) == 5  # sin lo de hoy: de menos, nunca de más


def test_el_cupo_manual_ya_no_existe_y_crear_un_cliente_no_falla(cfg):  # noqa: F811
    """UX A1: con el «cupo lleno» crear un cliente fallaba. Ahora un borrador anterior con techo 120 se ignora."""
    cfg["techo_diario"] = 120
    for p in cfg["perfiles"]:
        p["meta_diaria"] = 40
    c = Configuracion.model_validate(cfg)
    assert c.techo_diario == 600 and c.validar_publicacion()
    assert c.metas()["reales"] + c.metas()["comunidad_cabe"] == c.total
    assert "techo_diario" in c.model_dump(mode="json")  # las funciones SQL ya registradas lo siguen leyendo


def test_sin_lo_de_hoy_no_se_pasa_lo_ya_recibido_hoy(cfg):  # noqa: F811
    """Thermos: si falla leer lo de hoy, lo que recibió en las pasadas anteriores sigue contando (antes, 10 + 5)."""
    from panel.repositorio import ErrorRepositorio
    p = cfg["perfiles"][0]
    p["meta_diaria"] = 10
    vacantes = [_vacante(n) for n in range(1, 31)]
    repo = DelDia({"entregas_diarias": [_del_lote(cfg, v) for v in vacantes[:10]]})
    ejecutor.registrar(repo, {"revision": 1, "configuracion": cfg}, hoy(), vacantes=[], cache_enlaces={})
    assert len(_suyas(repo, p["id"])) == 10

    def roto(ejecucion_id):
        raise ErrorRepositorio("sin conexión", 503)
    repo.asignadas_de = roto
    repo.tablas["entregas_diarias"] = [_del_lote(cfg, v) for v in vacantes]
    ejecutor.registrar(repo, {"revision": 1, "configuracion": cfg}, hoy(), vacantes=[], cache_enlaces={})
    assert len(_suyas(repo, p["id"])) == 10

"""P-21.11 (decisión de Oscar, 30 nov): «Buscar ahora» con tres opciones explícitas (para todos, solo los que van
bajos, para un perfil con autocompletar) y el botón «Buscar solo para este perfil». Además, en el modo enfocado,
Torre, Hireline y Magneto usan solo los títulos en español si las enfocadas solo aceptan español."""
from uuid import uuid4

from fastapi.testclient import TestClient

from buscador import cobertura
from buscador.fuentes import sitemaps_empleo, torre
from panel import ejecutor, servicio
from panel.api import crear_app
from panel.repositorio import hoy
from pruebas.panel.test_buscar_ahora import H, GitHubAnotado, _de_hoy, _gh, _repo_pedido
from pruebas.panel.test_buscar_ahora_foco_21_10 import _registrar_enfocado
from pruebas.panel.test_lote_no_repetir import ConPasadas, _de, _del_lote
from pruebas.panel.test_recibidas_sin_tope import _vacante, cfg  # noqa: F401 (fixture)
from pruebas.panel.test_buscar_ahora import _cliente_con_perfiles


def _api(ejecuciones, por_perfil, gh=None):
    gh = gh or GitHubAnotado()
    repo = _repo_pedido(ejecuciones, por_perfil)
    return TestClient(crear_app(demo=True, repositorio=repo, acciones=gh)), gh, repo


# ── «Para todos» ─────────────────────────────────────────────────────────────────────────────────────────────────
def test_para_todos_sin_lote_hace_la_completa():
    api, gh, repo = _api([], {})
    assert api.get("/api/busqueda").json()["opciones"]["todos"]["tipo"] == "completa"
    assert api.post("/api/busqueda", json={"opcion": "todos"}, headers=H).json()["tipo"] == "completa"
    assert gh.enfoques == ["completo"] and repo.ajuste("busqueda_pedida") is None


def test_para_todos_con_lote_repasa_a_todos_sin_repetir_y_no_manda_ids_al_navegador():
    _, suyos, cfg_ = _cliente_con_perfiles()
    activos = {str(p.id) for p in cfg_.perfiles_activos()}
    # Todos en su meta: «Para todos» igual se puede pedir (repasa sin repetir; nadie pasa de su meta).
    api, gh, repo = _api(_de_hoy(), {pid: 999 for pid in activos})
    estado = api.get("/api/busqueda").json()
    todos = estado["opciones"]["todos"]
    assert todos["tipo"] == "todos" and "perfiles" not in todos and "sin repetir" in todos["motivo"]
    assert estado["opciones"]["bajos"]["tipo"] == "nada"
    assert not any(pid in str(estado) for pid in activos)
    assert api.post("/api/busqueda", json={"opcion": "todos"}, headers=H).json()["tipo"] == "todos"
    assert gh.enfoques == ["pedido"] and set(repo.ajuste("busqueda_pedida")["perfiles"]) == activos


# ── «Solo los que van bajos» ─────────────────────────────────────────────────────────────────────────────────────
def test_solo_los_bajos_lanza_faltantes_y_se_niega_sin_lote_o_con_n_cero():
    api, gh, _ = _api(_de_hoy(), {})
    bajos = api.get("/api/busqueda").json()["opciones"]["bajos"]
    assert bajos["tipo"] == "faltantes" and bajos["faltan"]
    assert api.post("/api/busqueda", json={"opcion": "bajos"}, headers=H).json()["tipo"] == "faltantes"
    assert gh.enfoques == ["faltantes"]

    api, gh, _ = _api([], {})
    r = api.post("/api/busqueda", json={"opcion": "bajos"}, headers=H)
    assert r.status_code == 409 and "Para todos" in r.json()["detail"] and gh.enfoques == []

    _, _, cfg_ = _cliente_con_perfiles()
    api, gh, _ = _api(_de_hoy(), {str(p.id): 999 for p in cfg_.perfiles})
    assert api.post("/api/busqueda", json={"opcion": "bajos"}, headers=H).status_code == 409 and gh.enfoques == []


# ── «Para un perfil» y el botón del perfil ─────────────────────────────────────────────────────────────────────
def test_para_un_perfil_corre_aunque_ya_cumpla_su_meta():
    _, suyos, cfg_ = _cliente_con_perfiles()
    pid = suyos[0]
    meta = next(int(p.meta_diaria or 0) for p in cfg_.perfiles if str(p.id) == pid)
    api, gh, repo = _api(_de_hoy(), {pid: meta})
    plan = api.get("/api/busqueda", params={"perfil_id": pid}).json()["plan"]
    assert plan["tipo"] == "perfil" and "no recibirá más de su meta" in plan["motivo"]
    assert plan["faltan"] == [{**plan["faltan"][0], "hoy": meta, "meta": meta}] and "15 a 20" in plan["detalle"]
    assert api.post("/api/busqueda", json={"perfil_id": pid}, headers=H).json()["tipo"] == "perfil"
    assert gh.enfoques == ["pedido"] and repo.ajuste("busqueda_pedida") == {"fecha": hoy(), "perfiles": [pid]}


def test_para_un_perfil_sin_lote_hace_la_completa_con_el_primero():
    _, suyos, _ = _cliente_con_perfiles()
    api, gh, repo = _api([], {})
    plan = api.get("/api/busqueda", params={"perfil_id": suyos[1]}).json()["plan"]
    assert plan["tipo"] == "completa" and "primero" in plan["motivo"]
    api.post("/api/busqueda", json={"perfil_id": suyos[1]}, headers=H)
    assert gh.enfoques == ["pedido"] and repo.ajuste("busqueda_pedida")["perfiles"] == [suyos[1]]


def test_un_perfil_que_no_esta_en_uso_no_lanza_y_un_rechazo_conserva_el_pedido_anterior():
    api, gh, repo = _api(_de_hoy(), {})
    otro = str(uuid4())
    assert "Aplicar cambios" in api.get("/api/busqueda", params={"perfil_id": otro}).json()["plan"]["motivo"]
    r = api.post("/api/busqueda", json={"perfil_id": otro}, headers=H)
    assert r.status_code == 409 and gh.enfoques == [] and repo.ajuste("busqueda_pedida") is None
    assert api.post("/api/busqueda", json={"perfil_id": "x"}, headers=H).status_code == 422
    assert api.post("/api/busqueda", json={"opcion": "otra"}, headers=H).status_code == 422


def test_el_flujo_de_un_perfil_no_lleva_identificadores():
    _, suyos, _ = _cliente_con_perfiles()
    gh, sesion = _gh()
    api, _, _ = _api(_de_hoy(), {}, gh)
    assert api.post("/api/busqueda", json={"perfil_id": suyos[0]}, headers=H).status_code == 200
    envios = [kw for metodo, _, _, kw in sesion.pedidos if metodo == "POST"]
    assert envios == [{"json": {"ref": "main", "inputs": {"modo": "diario", "prueba": "false", "enfoque": "pedido"}}}]
    assert suyos[0] not in str(sesion.pedidos)


def test_autocompletar_nunca_muestra_mas_de_8_y_busca_por_nombre_o_cargo_sin_tildes():
    _, suyos, cfg_ = _cliente_con_perfiles()
    api, _, _ = _api(_de_hoy(), {})
    assert api.get("/api/busqueda/perfiles").json() == {"perfiles": [], "total": 0}  # sin texto, nada
    cliente = cfg_.clientes[0].nombre
    r = api.get("/api/busqueda/perfiles", params={"q": cliente.upper()}).json()
    assert {x["perfil_id"] for x in r["perfiles"]} >= set(suyos) and all(x["cliente"] == cliente for x in r["perfiles"])
    cargo = cfg_.cargos[0].nombre
    r = api.get("/api/busqueda/perfiles", params={"q": cargo[:4].lower()}).json()
    assert r["perfiles"] and all(cargo[:4].lower() in (x["cargo"] + x["cliente"]).lower() for x in r["perfiles"])

    class Muchos:
        def operativa(self, fecha):
            datos = _repo_pedido([], {}).operativa(fecha)["configuracion"]
            base = datos["perfiles"][0]
            datos["perfiles"] = [{**base, "id": str(uuid4()), "meta_diaria": 1} for _ in range(70)]
            return {"revision": 1, "configuracion": datos}
    r = servicio.buscar_perfiles(Muchos(), "e")
    assert len(r["perfiles"]) == servicio.MAX_SUGERIDOS and r["total"] == 70
    assert servicio.buscar_perfiles(Muchos(), "diseñador ñ")["perfiles"] == []


# ── La pasada enfocada no pasa la meta de nadie ──────────────────────────────────────────────────────────────────
def test_en_buscar_ahora_el_lote_no_pasa_la_meta_del_perfil(cfg):  # noqa: F811
    p = cfg["perfiles"][0]
    p["meta_diaria"] = 5
    vacantes = [_vacante(n) for n in range(1, 9)]
    repo = ConPasadas({"entregas_diarias": [_del_lote(cfg, v) for v in vacantes]})
    _registrar_enfocado(repo, cfg, [], {p["id"]}, nuevas={v["id"] for v in vacantes})
    assert len(_de(repo, p["id"])) == 5
    # P-21.37: fuera de «Buscar ahora» tampoco (antes el lote se asignaba sin tope y llegaba a 8).
    repo = ConPasadas({"entregas_diarias": [_del_lote(cfg, v) for v in vacantes]})
    ejecutor.registrar(repo, {"revision": 1, "configuracion": cfg}, hoy(), vacantes=[], cache_enlaces={})
    assert len(_de(repo, p["id"])) == 5


# ── Torre, Hireline y Magneto en español en el modo enfocado ─────────────────────────────────────────────────────
FAMILIA = {"id": "cargo:x", "consultas": ["Product Designer"], "exactos": ["UX Designer"], "similares": [],
           "consultas_es": ["Diseñador de producto"], "similares_es": ["Diseñador UX"]}


def _con_personas(idiomas, faltantes):
    cobertura.configurar_personas([{"familia": "cargo:x", "perfil": f"p{i}", "lugares": ["CO"], "peso": 1,
                                    "idiomas": x} for i, x in enumerate(idiomas)])
    cobertura.configurar_faltantes(faltantes)


def test_torre_hireline_y_magneto_suman_el_espanol_sin_quitar_el_ingles():
    # Orquestador (30 nov): en LATAM muchos avisos en español usan títulos en inglés: se añaden, no se reemplazan.
    try:
        _con_personas([["es"], ["es"]], True)
        assert cobertura.titulos_sitemap(FAMILIA) == ["Product Designer", "UX Designer", "Diseñador de producto",
                                                      "Diseñador UX"]
        for patron in (torre._patron(FAMILIA), sitemaps_empleo._patron(FAMILIA)):
            assert patron.search("disenador ux") and patron.search("product designer")
        _con_personas([["es"], ["es", "en"]], True)  # una acepta inglés: los de siempre
        assert cobertura.titulos_sitemap(FAMILIA) == ["Product Designer", "UX Designer", "Diseñador de producto"]
        _con_personas([["es"]], False)  # la búsqueda diaria no cambia
        assert cobertura.titulos_sitemap(FAMILIA) == ["Product Designer", "UX Designer", "Diseñador de producto"]
    finally:
        cobertura.configurar_personas()
        cobertura.configurar_faltantes()

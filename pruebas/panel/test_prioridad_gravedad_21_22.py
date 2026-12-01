"""P-21.22 (decisión de Oscar, 30 nov): en las pasadas enfocadas el esfuerzo va primero a los más graves. Una persona
en 0 (como P01/P02) tiene más turnos, más vueltas, más consultas de posts y va antes que una con 7 de 10 (como P05),
que sigue recibiendo después y con menos esfuerzo. Fuera del modo enfocado nada cambia."""
import copy
from collections import Counter

from buscador import cobertura, refuerzo
from panel import ejecutor, gravedad
from panel.modelos import Configuracion
from panel.repositorio import configuracion_demo, hoy
from pruebas.panel.test_buscar_ahora_foco_21_10 import _dos_iguales, _registrar_enfocado
from pruebas.panel.test_lote_no_repetir import ConPasadas
from pruebas.panel.test_recibidas_sin_tope import _vacante, cfg  # noqa: F401 (fixture)


def _g(recibidas, umbral=10, dias_en_cero=0, dias_bajo=0):
    g = {"gravedad": gravedad.valor(recibidas, umbral), "hoy": recibidas, "umbral": umbral,
         "dias_en_cero": dias_en_cero, "dias_bajo": dias_bajo}
    g["prioridad"] = gravedad.prioridad(g)
    g["vueltas"] = gravedad.vueltas(g["gravedad"])
    return g


def test_gravedad_vale_uno_en_cero_y_baja_con_lo_recibido():
    assert gravedad.valor(0, 10) == 1 and gravedad.valor(7, 10) == 0.3 and gravedad.valor(12, 10) == 0
    assert gravedad.valor(0, 3) == 1 and gravedad.valor(2, 3) == round(1 / 3, 4)  # meta propia baja: su umbral
    assert [gravedad.vueltas(x) for x in (1, 0.5, 0.3, 0)] == [3, 2, 2, 1]
    assert gravedad.factor_peso(_g(0)) > 2 * gravedad.factor_peso(_g(7))
    # Desempate: con la misma gravedad, primero quien lleva más días en 0; nunca gana a una gravedad mayor.
    assert _g(0, dias_en_cero=5)["prioridad"] > _g(0, dias_en_cero=1)["prioridad"] > _g(1, dias_en_cero=7)["prioridad"]


class _Repo:
    def __init__(self, ejecuciones, conteo):
        self._e, self._c = ejecuciones, conteo

    def ejecuciones(self):
        return self._e

    def asignaciones_por_perfil(self, ids):
        return Counter({k: v for k, v in self._c.items() if k[0] in ids})


def test_calcular_lee_hoy_y_los_dias_seguidos():
    c = configuracion_demo()
    p01, p05 = c["perfiles"][0]["id"], c["perfiles"][1]["id"]
    for p in c["perfiles"][:2]:
        p["meta_diaria"] = 10
    f = hoy()
    ejecs = [{"id": "e0", "fecha": f}, {"id": "e1", "fecha": "2000-01-03"}, {"id": "e2", "fecha": "2000-01-02"},
             {"id": "e3", "fecha": "2000-01-01"}]
    conteo = {("e0", p05): 7, ("e1", p05): 9, ("e2", p05): 10, ("e1", p01): 0, ("e3", p01): 4}
    g = gravedad.calcular(_Repo(ejecs, conteo), {"configuracion": c}, f, {p01, p05})
    assert g[p01]["gravedad"] == 1 and g[p01]["dias_en_cero"] == 2 and g[p01]["dias_bajo"] == 3
    assert g[p05]["gravedad"] == 0.3 and g[p05]["dias_en_cero"] == 0 and g[p05]["dias_bajo"] == 1
    assert g[p01]["vueltas"] == 3 and g[p05]["vueltas"] == 2
    # Si no se puede leer, {} (la pasada reparte como antes).
    assert gravedad.calcular(None, {"configuracion": c}, f, {p01}) == {}


def test_en_cero_tiene_mas_turnos_y_va_primero_que_quien_tiene_7_de_10():
    graves = {"p01": _g(0), "p05": _g(7)}
    personas = [{"familia": "cargo:x", "perfil": pid, "lugares": [lugar], "peso": 10 * gravedad.factor_peso(graves[pid]),
                 "vueltas": graves[pid]["vueltas"], "prioridad": graves[pid]["prioridad"]}
                for pid, lugar in (("p05", "MX"), ("p01", "CO"))]  # p05 primero en la lista: el orden no lo decide
    combis = [("cargo:x", ["Product Designer"], lugar + sufijo, {}) for lugar in ("CO", "MX")
              for sufijo in ("", ":ES", ":REMOTO")]
    cobertura.configurar_personas(personas)
    cobertura.configurar_faltantes(True)
    try:
        turnos = cobertura.repartir(combis, {}, hoy())
        assert cobertura.prioridades() == {"p01": 1.0, "p05": 0.3}
    finally:
        cobertura.configurar_personas()
        cobertura.configurar_faltantes()
    co = [t for t in turnos if t[2].startswith("CO")]
    mx = [t for t in turnos if t[2].startswith("MX")]
    assert turnos[0][2].startswith("CO")  # la de 0 va primero
    assert len(co) == 3 * 3 and len(mx) == 3 * 2  # más vueltas para la más grave; la otra no queda fuera
    assert turnos.index(mx[0]) < len(co)  # quien tiene 7 entra en la primera vuelta, después
    # La primera vuelta (todas las combinaciones) sigue los turnos ponderados: la grave toma más al principio.
    primera = turnos[:6]
    assert sum(t[2].startswith("CO") for t in primera[:3]) >= 2


def test_sin_gravedad_las_vueltas_son_las_de_siempre():
    combis = [("cargo:x", ["Product Designer"], "CO", {}), ("cargo:x", ["Product Designer"], "MX", {})]
    cobertura.configurar_personas([{"familia": "cargo:x", "perfil": "p1", "lugares": ["CO", "MX"], "peso": 1}])
    cobertura.configurar_faltantes(True)
    try:
        assert len(cobertura.repartir(combis, {}, hoy())) == 2 * cobertura.VUELTAS_FALTANTES
        assert cobertura.prioridades() == {}
    finally:
        cobertura.configurar_personas()
        cobertura.configurar_faltantes()


def test_preparar_pesa_por_gravedad_solo_en_la_pasada_enfocada():
    c = copy.deepcopy(configuracion_demo())
    a, b = c["perfiles"][0], c["perfiles"][1]
    b.update({k: v for k, v in a.items() if k not in ("id", "cliente_id")}, activo=True)  # iguales salvo la gravedad
    g = {a["id"]: _g(0), b["id"]: _g(7)}
    _, _, motor = ejecutor.preparar({"configuracion": c}, hoy(), enfocar={a["id"], b["id"]}, gravedad=g)
    pesos = {p["perfil"]: p for p in motor["personas_busqueda"]}
    assert pesos[a["id"]]["peso"] > 2 * pesos[b["id"]]["peso"]
    assert pesos[a["id"]]["vueltas"] == 3 and pesos[b["id"]]["vueltas"] == 2
    # Sin enfoque (la completa del día) la gravedad no cambia turnos, pesos ni vueltas; P-21.26: solo viaja en la
    # persona para repartir la profundidad (páginas y nombres de más).
    _, _, normal = ejecutor.preparar({"configuracion": c}, hoy(), gravedad=g, profundidad=g)
    _, _, sin = ejecutor.preparar({"configuracion": c}, hoy())
    assert all("vueltas" not in p and "prioridad" not in p for p in normal["personas_busqueda"])
    assert [p["peso"] for p in normal["personas_busqueda"]] == [p["peso"] for p in sin["personas_busqueda"]]
    assert {p["perfil"]: p.get("gravedad") for p in normal["personas_busqueda"]}[a["id"]] == 1


def test_consultas_de_posts_proporcionales_a_la_gravedad_con_minimo_para_los_de_0():
    por_perfil = [("p01", [f"a{i}" for i in range(8)]), ("p02", [f"b{i}" for i in range(8)]),
                  ("p05", [f"c{i}" for i in range(8)])]
    prio = {"p01": 1.0, "p02": 1.0, "p05": 0.3}
    consultas, por = refuerzo.consultas_por_gravedad(por_perfil, prio, 12)
    assert len(consultas) == 12 and consultas[0] == "a0" and consultas[1] == "b0"
    assert por["p01"] > por["p05"] and por["p02"] > por["p05"] and por["p05"] >= 1
    assert sum(por.values()) == 12
    # Con poco presupuesto, primero el mínimo de los de 0.
    _, por = refuerzo.consultas_por_gravedad(por_perfil, prio, 4)
    assert por == {"p01": 2, "p02": 2}
    # Una consulta repetida entre personas no se paga dos veces.
    _, por = refuerzo.consultas_por_gravedad([("p01", ["x", "y"]), ("p05", ["x", "z"])], {"p01": 1, "p05": 0.3}, 4)
    assert por == {"p01": 2, "p05": 1}


def test_rescate_posts_reparte_por_gravedad_y_anota_el_credito(monkeypatch):
    from buscador import entrega
    roles = [{"id": "cargo:" + pid, "familias": ["cargo:" + pid],
              "_perfiles": [{"id": pid, "idiomas": ["es"], "modalidades": ["remoto"], "vive_en": "CO",
                             "meta_diaria": 10}]} for pid in ("p05", "p01")]
    mapa = [{"id": "cargo:" + pid, "consultas": [f"Product Designer {pid} {i}" for i in range(10)],
             "consultas_es": [f"Diseñador de producto {pid} {i}" for i in range(10)]} for pid in ("p05", "p01")]
    monkeypatch.setattr(entrega, "elegir", lambda *a, **k: ([], {}))
    monkeypatch.setattr(entrega, "deficit_por_perfil", lambda *a, **k: {"p01": 10, "p05": 3})
    monkeypatch.setattr(refuerzo, "sin_fuente_local", lambda *a: set())
    pedidas = []

    def buscar_posts(lista, validas, empresas, **_):
        pedidas.extend(lista)
        return [], [], {"consultas": len(lista), "usd_reservado": 0.12}
    personas = [{"familia": "cargo:x", "perfil": pid, "lugares": ["CO"], "peso": 1, "prioridad": pr}
                for pid, pr in (("p01", 1.0), ("p05", 0.3))]
    cobertura.configurar_personas(personas)
    cobertura.configurar_faltantes(True)
    try:
        refuerzo.rescate_posts([], [], hoy(), {"roles": roles}, mapa, buscar_posts, lambda v, n: v,
                               max_consultas=4)
        posts = cobertura.posts_por_persona()
    finally:
        cobertura.configurar_personas()
        cobertura.configurar_faltantes()
    assert len(pedidas) == 4 and "p01" in pedidas[0]  # la de 0 pide primero
    assert posts == {"p01": {"consultas": 3, "usd": 0.09}, "p05": {"consultas": 1, "usd": 0.03}}


def test_completar_atiende_primero_a_la_mas_grave(cfg):  # noqa: F811
    p, otro = _dos_iguales(cfg)
    config = Configuracion.model_validate(cfg)
    g = {otro["id"]: _g(0), p["id"]: _g(7)}
    completar = ejecutor.Completar(config, {}, [], [], {}, solo={p["id"], otro["id"]}, gravedad=g)
    assert [str(x.id) for _, x in completar.bajos(config)] == [otro["id"], p["id"]]
    sin = ejecutor.Completar(config, {}, [], [], {}, solo={p["id"], otro["id"]})
    assert [str(x.id) for _, x in sin.bajos(config)] == [p["id"], otro["id"]]  # sin gravedad, el de siempre


def test_informe_por_persona_lleva_gravedad_y_esfuerzo(cfg):  # noqa: F811
    p, otro = _dos_iguales(cfg)
    repo = ConPasadas({"entregas_diarias": []})
    g = {otro["id"]: _g(0, dias_en_cero=2), p["id"]: _g(7)}
    reporte = {"busquedas_por_perfil": {otro["id"]: {"linkedin": 9}, p["id"]: {"linkedin": 2}},
               "posts_por_perfil": {otro["id"]: {"consultas": 8, "usd": 0.08}}}
    ejecutor.registrar(repo, {"revision": 1, "configuracion": cfg}, hoy(), reporte=reporte, vacantes=[],
                       cache_enlaces={}, enfocar={p["id"], otro["id"]}, nuevas=set(), gravedad=g)
    informe = repo.ejecucion["resumen"]["buscar_ahora"]
    grave, leve = informe["perfiles"][otro["id"]], informe["perfiles"][p["id"]]
    assert grave["gravedad"] == 1 and grave["dias_en_cero"] == 2 and grave["vueltas"] == 3
    assert grave["busquedas"] == {"linkedin": 9} and grave["consultas_posts"] == 8 and grave["credito_usd"] == 0.08
    assert leve["gravedad"] == 0.3 and leve["consultas_posts"] == 0
    assert "1 en 0, primero" in ejecutor.linea_foco(informe)
    _registrar_enfocado(repo, cfg, [], {p["id"]})  # sin gravedad (llamadas anteriores) sigue funcionando


def test_barridos_remotos_van_primero_al_pais_de_la_mas_grave():
    claves = ["ar", "co", "mx"]
    assert cobertura.por_gravedad(claves, str.upper) == claves  # fuera de la pasada enfocada, igual
    cobertura.configurar_personas([
        {"familia": "cargo:x", "perfil": "p05", "lugares": ["AR"], "peso": 1, "prioridad": 0.3},
        {"familia": "cargo:x", "perfil": "p01", "lugares": ["REMOTO_MX"], "peso": 1, "prioridad": 1.0}])
    cobertura.configurar_faltantes(True)
    try:
        assert cobertura.por_gravedad(claves, str.upper) == ["mx", "ar", "co"]  # nadie queda fuera
    finally:
        cobertura.configurar_personas()
        cobertura.configurar_faltantes()

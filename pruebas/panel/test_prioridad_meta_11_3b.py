"""P-11.3b (decisiones de Oscar, 28 nov): el aviso de cobertura y las PRIORIDADES usan min(meta del perfil, aviso_bajo);
lo que relaja requisitos o cuesta dinero sigue en 5. El conteo de la Bodega bajo el rescate pasa a llamarse
`perfiles_bajo_rescate`. Perfiles ficticios."""
from collections import Counter

import pytest

from buscador import cobertura, entrega, estado_privado, validacion
from panel import afinidad, ejecutor, huecos, revision, servicio
from panel.ejecutor import validar_version
from panel.repositorio import RepositorioDemo, configuracion_demo, hoy
from pruebas.panel.test_control import SIN_DATO, _elegir, _oferta
from pruebas.panel.test_revision import Repo as RepoRevision, _fila
from pruebas.panel.test_umbrales_11_3 import _ofertas, _rescate


@pytest.fixture(autouse=True)
def _sin_personas():
    yield
    cobertura.configurar_personas()
    cobertura.configurar_primero()


@pytest.fixture
def cfg_un_perfil():
    c = configuracion_demo()
    for p in c["perfiles"][1:3]:
        p["activo"] = False
    return c


def test_el_umbral_es_la_meta_si_es_menor_que_el_aviso():
    assert afinidad.umbral_aviso({"meta_diaria": 6}) == 6
    assert afinidad.umbral_aviso({"meta_diaria": 17}) == afinidad.AVISO_BAJO == 10
    assert afinidad.umbral_aviso({"meta_diaria": None}) == afinidad.umbral_aviso({}) == afinidad.AVISO_BAJO
    assert afinidad.umbral_aviso({"meta_diaria": "x"}) == afinidad.AVISO_BAJO
    # Opción A (Oscar, 29 nov): la Comunidad usa 5 (`comunidad_bajo`, antes la cifra del rescate), tenga la meta que tenga.
    assert afinidad.umbral_aviso({"meta_diaria": 10}, comunidad=True) == afinidad.COMUNIDAD_BAJO == 5
    assert afinidad.umbral_aviso({"meta_diaria": 3}, comunidad=True) == 3  # min(meta, 5): con meta 3 cumple con 3


# ── 1. El aviso de cobertura: quien tiene meta propia baja cumple con su meta; la Comunidad, con 5 ─────────────────

def _repo_cobertura(cfg, recibidas):
    """Cuatro búsquedas medidas en las que cada perfil recibió `recibidas[perfil_id]` vacantes."""
    repo = RepositorioDemo()
    repo.operativa = lambda fecha: {"revision": 1, "configuracion": cfg}
    repo.versiones = lambda revisiones: {int(r): cfg for r in revisiones}
    repo.ejecuciones = lambda: [{"id": f"e{i}", "fecha": "2026-11-1" + str(7 - i), "revision": 1} for i in range(4)]
    repo.asignaciones_por_perfil = lambda ids: Counter({(e, pid): n for e in ids for pid, n in recibidas.items()})
    return repo


def test_meta_propia_baja_cumple_con_su_meta_y_la_comunidad_con_5():
    cfg = configuracion_demo()
    propia, comunidad, normal = cfg["perfiles"][0], cfg["perfiles"][3], cfg["perfiles"][4]
    propia["meta_diaria"], comunidad["meta_diaria"] = 6, 10
    next(c for c in cfg["clientes"] if c["id"] == comunidad["cliente_id"])["comunidad"] = True
    cfg = validar_version({"configuracion": cfg}).model_dump(mode="json")
    otros = {p["id"]: 10 for p in cfg["perfiles"][1:3]}  # cubiertos con 10
    repo = _repo_cobertura(cfg, {propia["id"]: 6, comunidad["id"]: 6, normal["id"]: 6, **otros})
    cob = servicio.cobertura(repo, "2026-11-17")
    filas = {f["perfil_id"]: f for f in cob["perfiles"]}
    for pid, meta in ((propia["id"], 6), (comunidad["id"], 5)):
        f = filas[pid]
        assert (f["estado"], f["umbral"], f["dias_con_minimo"], f["dias_seguidos_bajo"]) == ("cubierto", meta, 4, 0)
        assert f["causa"] == ""
        assert not huecos.es_hueco_por_fuentes(f, cob["minimo"])
    # Quien tiene meta 30 y recibió 6 sigue «pendiente» bajo 10 (P-11.3), y es el único de la alerta de 3 días.
    f = filas[normal["id"]]
    assert (f["estado"], f["umbral"], f["dias_seguidos_bajo"]) == ("pendiente", 10, 4)
    assert cob["minimo"] == afinidad.AVISO_BAJO and any(a.startswith("1 persona lleva") for a in cob["alertas"])
    # La tabla de huecos cuenta a cada persona con su propio umbral.
    tabla = {x["pais"]: x for x in huecos.por_pais(cob, validar_version({"configuracion": cfg}))}
    assert tabla["CO"]["bajo_minimo"] == 1  # solo la de meta 30 (las tres viven en Colombia)


# ── 2. El conteo de la Bodega bajo el rescate se llama `perfiles_bajo_rescate` y los lectores aceptan los dos ─────

def test_el_reporte_de_la_bodega_cuenta_bajo_el_rescate_con_su_nombre(cfg_un_perfil):
    _, resumen = _elegir(cfg_un_perfil, [_oferta("Product Designer", n, SIN_DATO * 2) for n in range(2)])
    assert resumen["perfiles_bajo_rescate"] == 1 and "perfiles_bajo_minimo" not in resumen
    assert entrega.bajo_rescate(resumen) == 1


def test_los_lectores_entienden_el_nombre_nuevo_y_el_de_antes():
    for clave in ("perfiles_bajo_rescate", "perfiles_bajo_minimo"):  # el de antes: reportes guardados
        roles = {"qa": {"entregadas": 12, "unicas": 12, "faltan": 8, clave: 2}}
        assert entrega.bajo_rescate(roles["qa"]) == 2
        texto = validacion.resumen({"entrega": {"roles": roles, "metas_por_rol": {"qa": 20}}}, [], [])
        assert "Perfiles bajo el rescate |" in texto and "| 1 | 20 | 12 | 8 | 2 |" in texto
        publica = estado_privado.entrega_publica({"roles": roles, "metas_por_rol": {"qa": 20}})
        assert publica["totales"]["perfiles_bajo_rescate"] == 2 and "perfiles_bajo_minimo" not in publica["totales"]


# ── 3. Prioridades: 6 de 10 cuenta como corta igual que 3; ampliadas y posts no cambian ────────────────────────────

def _con_cortos(cfg, conteo):
    class Repo:
        def ejecuciones(self):
            return [{"id": "e1", "fecha": hoy()}]

        def conteo_asignaciones(self, ejecucion, perfiles):
            return Counter(conteo)
    return ejecutor.perfiles_cortos(Repo(), {"revision": 1, "configuracion": cfg}, hoy())


def _de(perfil):
    """Una vacante remota en Colombia del cargo de `perfil`, en español."""
    return {"familias": [{"familia": "cargo:" + perfil["cargo_id"], "coincidencia": "exacto"}], "paises": ["CO"],
            "idioma": "es"}


def test_seis_de_diez_tiene_la_misma_prioridad_de_comprobacion_que_tres():
    cfg = configuracion_demo()
    seis, tres, doce = cfg["perfiles"][0], cfg["perfiles"][3], cfg["perfiles"][4]  # metas 17, 40 y 30
    meta_seis = cfg["perfiles"][2]
    meta_seis["meta_diaria"] = 6  # con meta propia de 6, recibir 6 ya es cumplir
    cortos = _con_cortos(cfg, {seis["id"]: 6, tres["id"]: 3, doce["id"]: 12,
                               cfg["perfiles"][1]["id"]: 10, meta_seis["id"]: 6})
    assert cortos == {seis["id"], tres["id"]}  # antes (bajo 5) solo la de 3
    _, _, motor = ejecutor.preparar({"revision": 1, "configuracion": cfg}, hoy(), cortos=cortos)
    personas = {p["perfil"]: p for p in motor["personas_busqueda"]}
    # Doble turno y lugares primero, igual para las dos; la de 12 (sobre 10) no.
    assert personas[seis["id"]]["corto"] and personas[tres["id"]]["corto"] and not personas[doce["id"]]["corto"]
    peso = {k: personas[p["id"]]["peso"] / p["meta_diaria"] for k, p in (("seis", seis), ("tres", tres), ("doce", doce))}
    assert peso["seis"] == peso["tres"] == ejecutor.PESO_CORTO * peso["doce"]  # mismo país e idiomas
    assert "cargo:" + seis["cargo_id"] in motor["lugares_primero"]
    assert "cargo:" + doce["cargo_id"] not in motor["lugares_primero"]
    # El orden de comprobación de enlaces (`sirve_a_corta`) y de relectura (`por_necesidad`).
    cobertura.configurar_personas(motor["personas_busqueda"])
    v_seis, v_tres, v_doce = _de(seis), _de(tres), _de(doce)
    assert cobertura.sirve_a_corta(v_seis) and cobertura.sirve_a_corta(v_tres) and not cobertura.sirve_a_corta(v_doce)
    assert cobertura.por_necesidad([v_doce, v_seis, v_tres])[-1] is v_doce


def test_la_comunidad_con_6_de_10_no_va_corta_y_un_cliente_igual_si(monkeypatch):
    """Opción A (Oscar, 29 nov): la Comunidad prioriza con 5 (`rescate_bajo`); los clientes, con min(meta, 10)."""
    monkeypatch.setattr(revision, "APLICAR_SUGERENCIAS", False)
    cfg = configuracion_demo()
    cliente, comunidad = cfg["perfiles"][0], cfg["perfiles"][2]  # Product Designer, Colombia, los dos
    cliente["meta_diaria"] = comunidad["meta_diaria"] = 10
    next(c for c in cfg["clientes"] if c["id"] == comunidad["cliente_id"])["comunidad"] = True
    conteo = {p["id"]: 10 for p in cfg["perfiles"]} | {cliente["id"]: 6, comunidad["id"]: 6}
    cortos = _con_cortos(cfg, conteo)
    assert cliente["id"] in cortos and comunidad["id"] not in cortos  # antes (P-11.3b sin opción A), las dos
    assert comunidad["id"] in _con_cortos(cfg, conteo | {comunidad["id"]: 4})  # bajo 5 sí va corta
    comunidad["meta_diaria"] = 3  # con meta 3 y 3 recibidas cumple: no va corta cada día
    assert comunidad["id"] not in _con_cortos(cfg, conteo | {comunidad["id"]: 3})
    assert comunidad["id"] in _con_cortos(cfg, conteo | {comunidad["id"]: 2})
    comunidad["meta_diaria"] = 10
    _, _, motor = ejecutor.preparar({"revision": 1, "configuracion": cfg}, hoy(), cortos=cortos)
    personas = {p["perfil"]: p for p in motor["personas_busqueda"]}
    assert personas[cliente["id"]]["corto"] and not personas[comunidad["id"]]["corto"]  # doble turno solo el cliente
    # «Por confirmar»: la misma vacante le sirve a los dos; solo el cliente cuenta como «faltan».
    validada = validar_version({"revision": 1, "configuracion": cfg})
    repo = RepoRevision([_fila(1, "Remote Remoto 1")])
    revision.preparar_cola(repo, validada, hoy(), {p.id: conteo[str(p.id)] for p in validada.perfiles})
    faltan = {x["perfil_id"]: x["faltan"] for x in repo.revisiones(estado="pendiente")[0]["perfiles"]}
    assert faltan[cliente["id"]] and not faltan[comunidad["id"]]


def test_por_confirmar_prioriza_igual_a_quien_tiene_6_de_10_que_a_quien_tiene_3(monkeypatch):
    monkeypatch.setattr(revision, "APLICAR_SUGERENCIAS", False)  # que la fila quede en la bandeja
    cfg = validar_version({"revision": 1, "configuracion": configuracion_demo()})
    persona = cfg.perfiles[0]  # Product Designer, Colombia, meta 17

    def prioridad(recibidas):
        repo = RepoRevision([_fila(1, "Remote Remoto 1")])
        estrictas = {p.id: 10 for p in cfg.perfiles}
        estrictas[persona.id] = recibidas
        revision.preparar_cola(repo, cfg, hoy(), estrictas)
        fila = repo.revisiones(estado="pendiente")[0]
        suya = next(x for x in fila["perfiles"] if x["perfil_id"] == str(persona.id))
        return suya["faltan"], fila["prioridad"]
    assert prioridad(6) == prioridad(3) and prioridad(6)[0]
    assert not prioridad(10)[0] and prioridad(10)[1] < prioridad(6)[1]


@pytest.fixture
def presencial(cfg_un_perfil):
    cfg_un_perfil["perfiles"][0].update(meta_diaria=10, aceptar_experiencia_sin_dato=True, aceptar_ingles_sin_dato=True,
                                       ubicaciones=[{"paises": ["CO"], "ciudades": ["Bogotá"],
                                                     "modalidades": ["presencial"]}])
    return cfg_un_perfil


def test_con_6_de_10_ni_ampliadas_ni_posts_ni_apify(presencial, monkeypatch):
    """Ir «corta» con 6 de 10 solo adelanta su turno: ampliadas, posts y Apify siguen bajo 5 (como antes). Con el
    rescate en 5 (P-20.5 lo sube a 10 en el archivo: ver test_rescate_10_20_5.py); las ampliadas, siempre en 5."""
    monkeypatch.setattr(afinidad, "RESCATE_BAJO", 5)
    remotas = [(10 + n, ("Remote - Colombia", True)) for n in range(8)]

    def ampliadas(en_su_ciudad):
        ofertas = [_oferta("Product Designer", n, SIN_DATO, ubicacion=u, remoto=r)
                   for n, (u, r) in [*((n, ("Bogotá, Colombia", None)) for n in range(en_su_ciudad)), *remotas]]
        elegidas, _ = _elegir(presencial, ofertas)
        return sum(1 for v, _ in elegidas if v.get("_ampliacion"))
    assert ampliadas(6) == 0 and ampliadas(3) == 2  # completa hasta 5, nunca hasta la meta
    del presencial["perfiles"][0]["ubicaciones"]
    assert _rescate(presencial, _ofertas(presencial, 6)) == (0, [], [])  # ni posts ni Apify con 6

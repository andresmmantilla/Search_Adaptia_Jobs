"""P-20.5 (decisión de Oscar, 30 nov): `cobertura.rescate_bajo` 5 → 10 con el ritmo de Starter. El rescate (refuerzo
gratuito, Apify, posts) llega también a quien recibe 5–9 sin llegar a su meta; lo que relaja requisitos sigue en 5
(ampliadas, 7.A) y la Comunidad sigue priorizando con 5 (`comunidad_bajo`, opción A de la 11.3b). Perfiles ficticios."""
from pathlib import Path

import pytest
import yaml

from buscador import entrega, familias, refuerzo
from panel import afinidad, ejecutor
from panel.repositorio import configuracion_demo, hoy

from pruebas.panel.test_control import SIN_DATO, _elegir, _oferta
from pruebas.panel.test_umbrales_11_3 import _ofertas, _rescate


@pytest.fixture
def cfg():
    c = configuracion_demo()
    for p in c["perfiles"][1:3]:
        p["activo"] = False  # un solo perfil en Product Designer
    return c


@pytest.fixture
def presencial(cfg):
    cfg["perfiles"][0].update(meta_diaria=10, aceptar_experiencia_sin_dato=True, aceptar_ingles_sin_dato=True,
                              ubicaciones=[{"paises": ["CO"], "ciudades": ["Bogotá"], "modalidades": ["presencial"]}])
    return cfg


@pytest.fixture
def rescate_10(monkeypatch):
    monkeypatch.setattr(afinidad, "RESCATE_BAJO", 10)


def test_el_archivo_sube_el_rescate_y_no_la_comunidad():
    datos = yaml.safe_load((Path(__file__).resolve().parents[2] / "datos" / "config.yaml").read_text(encoding="utf-8"))
    assert datos["cobertura"]["rescate_bajo"] == afinidad.RESCATE_BAJO == 10
    assert datos["cobertura"]["comunidad_bajo"] == afinidad.COMUNIDAD_BAJO == 5 and afinidad.AVISO_BAJO == 10
    assert afinidad.MINIMO_POR_PERFIL == 5  # ampliadas (7.A), sin cambios


def test_umbral_del_rescate_por_persona(rescate_10):
    assert afinidad.umbral_rescate({"meta_diaria": 10}) == 10
    assert afinidad.umbral_rescate({"meta_diaria": 17}) == 10
    assert afinidad.umbral_rescate({"meta_diaria": 7}) == 7  # quien llega a su meta propia no hace gastar
    assert afinidad.umbral_rescate({"meta_diaria": 3}) == 5  # nunca menos de 5 (como antes)
    assert afinidad.umbral_rescate({}) == afinidad.umbral_rescate({"meta_diaria": "x"}) == 5  # como `tope_posts`


def test_con_el_rescate_en_5_todos_siguen_en_5(monkeypatch):
    monkeypatch.setattr(afinidad, "RESCATE_BAJO", 5)
    assert {afinidad.umbral_rescate({"meta_diaria": m}) for m in (None, 3, 6, 10, 40)} == {5}


def test_quien_recibe_7_de_meta_10_recibe_rescate(cfg, rescate_10):
    cfg["perfiles"][0]["meta_diaria"] = 10
    bajo, apify, posts = _rescate(cfg, _ofertas(cfg, 7))
    assert bajo >= 1 and apify and posts  # refuerzo gratuito (perfiles bajo el rescate), Apify y posts


def test_quien_llega_a_su_meta_propia_no_hace_gastar(cfg, rescate_10):
    for p in cfg["perfiles"]:
        p["meta_diaria"] = 7
    assert _rescate(cfg, _ofertas(cfg, 7)) == (0, [], [])


def test_en_cero_usa_el_umbral_de_cada_persona(cfg, rescate_10):
    """Quien no tiene ninguna va primero en los posts aunque su meta (7) sea menor que 10."""
    cfg["perfiles"][0]["meta_diaria"] = 7
    with ejecutor.activar({"configuracion": cfg}, hoy()):
        _, stats, _ = refuerzo.rescate_posts([], {}, hoy(), entrega.config(), familias.mapa(),
                                             lambda c, f, e: ([], [], {}), lambda a, b: a + b)
    assert stats["perfiles_en_cero"] == stats["perfiles_con_deficit"] >= 1


def test_la_comunidad_sigue_con_5(rescate_10):
    assert afinidad.umbral_aviso({"meta_diaria": 10}, comunidad=True) == 5
    assert afinidad.umbral_aviso({"meta_diaria": 3}, comunidad=True) == 3


def test_las_ampliadas_siguen_hasta_5(presencial, rescate_10):
    remotas = [(10 + n, ("Remote - Colombia", True)) for n in range(8)]

    def ampliadas(en_su_ciudad):
        ofertas = [_oferta("Product Designer", n, SIN_DATO, ubicacion=u, remoto=r)
                   for n, (u, r) in [*((n, ("Bogotá, Colombia", None)) for n in range(en_su_ciudad)), *remotas]]
        elegidas, _ = _elegir(presencial, ofertas)
        return sum(1 for v, _ in elegidas if v.get("_ampliacion"))
    assert ampliadas(6) == 0 and ampliadas(3) == 2  # completa hasta 5 aunque el rescate sea 10


def test_la_comunidad_con_7_no_hace_gastar_aunque_el_rescate_sea_10(cfg, rescate_10):
    """Su selección y sus posts solo la completan hasta 5: rescatarla hasta 10 pagaría lo que no se le asigna."""
    for c in cfg["clientes"]:
        c["comunidad"] = True
    assert _rescate(cfg, _ofertas(cfg, 7)) == (0, [], [])
    assert _rescate(cfg, _ofertas(cfg, 2))[0] >= 1  # bajo 5, como antes


def test_umbrales_rescate_separa_la_comunidad(rescate_10):
    roles = [{"_perfiles": [{"id": "a", "meta_diaria": 10}, {"id": "b", "meta_diaria": 10}],
              "_comunidad": [{"id": "b", "meta_diaria": 10}]}]
    assert afinidad.umbrales_rescate(roles) == {"a": 10, "b": 5}

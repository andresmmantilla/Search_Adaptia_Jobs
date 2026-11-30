"""P-20.5 (decisión de Oscar, 30 nov): `cobertura.rescate_bajo` 5 → 10 con el ritmo de Starter. El rescate (refuerzo
gratuito, Apify, posts) llega también a quien recibe 5–9 sin llegar a su meta; lo que relaja requisitos sigue en 5
(ampliadas, 7.A) y la Comunidad sigue priorizando con 5 (`comunidad_bajo`, opción A de la 11.3b). Perfiles ficticios."""
import pytest

from buscador import entrega
from panel import afinidad, ejecutor
from panel.repositorio import hoy

from pruebas.panel.test_prioridad_meta_11_3b import cfg_un_perfil, presencial  # noqa: F401 — fixtures
from pruebas.panel.test_control import SIN_DATO, _elegir, _oferta
from pruebas.panel.test_umbrales_11_3 import _ofertas, _rescate, cfg  # noqa: F401 — fixture


@pytest.fixture
def rescate_10(monkeypatch):
    monkeypatch.setattr(afinidad, "RESCATE_BAJO", 10)


def test_el_archivo_sube_el_rescate_y_no_la_comunidad():
    assert afinidad.RESCATE_BAJO == 10 and afinidad.COMUNIDAD_BAJO == 5 and afinidad.AVISO_BAJO == 10
    assert afinidad.MINIMO_POR_PERFIL == 5  # ampliadas (7.A), sin cambios


def test_umbral_del_rescate_por_persona(rescate_10):
    assert afinidad.umbral_rescate({"meta_diaria": 10}) == 10
    assert afinidad.umbral_rescate({"meta_diaria": 17}) == 10
    assert afinidad.umbral_rescate({"meta_diaria": 7}) == 7  # quien llega a su meta propia no hace gastar
    assert afinidad.umbral_rescate({"meta_diaria": 3}) == 5  # nunca menos de 5 (como antes)
    assert afinidad.umbral_rescate({}) == afinidad.umbral_rescate({"meta_diaria": "x"}) == 10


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
        from buscador import familias, refuerzo
        _, stats, _ = refuerzo.rescate_posts([], {}, hoy(), entrega.config(), familias.mapa(),
                                             lambda c, f, e: ([], [], {}), lambda a, b: a + b)
    assert stats["perfiles_en_cero"] == stats["perfiles_con_deficit"] >= 1


def test_la_comunidad_sigue_con_5(rescate_10):
    assert afinidad.umbral_aviso({"meta_diaria": 10}, comunidad=True) == 5
    assert afinidad.umbral_aviso({"meta_diaria": 3}, comunidad=True) == 3


def test_las_ampliadas_siguen_hasta_5(presencial, rescate_10):  # noqa: F811
    remotas = [(10 + n, ("Remote - Colombia", True)) for n in range(8)]
    ofertas = [_oferta("Product Designer", n, SIN_DATO, ubicacion=u, remoto=r)
               for n, (u, r) in [*((n, ("Bogotá, Colombia", None)) for n in range(6)), *remotas]]
    elegidas, _ = _elegir(presencial, ofertas)
    assert sum(1 for v, _ in elegidas if v.get("_ampliacion")) == 0  # con 6 no se amplía aunque el rescate sea 10

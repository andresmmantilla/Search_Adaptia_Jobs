"""1 dic (decisión de Oscar): Brasil es un país como cualquier otro. «Remote - LATAM» lo incluye, quien vive en Brasil
recibe vacantes remotas de LATAM y el idioma sigue filtrando aparte (solo español: nunca un aviso en portugués)."""
import pytest

from buscador import paises
from panel.afinidad import MOTIVO_IDIOMA, evaluar
from pruebas.panel.test_ubicacion_v49 import guardada, leida, perfil
from panel.repositorio import hoy


@pytest.mark.parametrize("ubicacion", ["Remote - LATAM", "Remoto LATAM", "Remote, Latin America"])
def test_remoto_latam_incluye_brasil(ubicacion):
    assert "BR" in leida(ubicacion)["paises"]
    assert "BR" in paises.datos()["latam"] and "BR" in paises.datos()["codigos"]


def test_brasil_sola_ya_se_entrega_a_quien_vive_alli():
    v = leida("São Paulo, SP, Brazil")
    assert v["paises"] == ["BR"]


def test_persona_en_brasil_que_acepta_ingles_recibe_remoto_latam_en_ingles():
    v = {**leida("Remote - LATAM"), "idioma": "en"}
    assert evaluar(v, perfil("BR", idiomas=["es", "en"]), hoy())["compatible"]


def test_persona_en_brasil_solo_espanol_no_recibe_aviso_en_portugues():
    v = {**leida("Remote - LATAM"), "idioma": "pt"}
    r = evaluar(v, perfil("BR", idiomas=["es"]), hoy())
    assert not r["compatible"] and MOTIVO_IDIOMA in r["motivos"]
    r = evaluar(guardada("remoto", ["BR"], idioma="pt"), perfil("BR", idiomas=["es"]), hoy())
    assert not r["compatible"] and MOTIVO_IDIOMA in r["motivos"]

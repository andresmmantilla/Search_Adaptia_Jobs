"""P-21.32 (fila 7.B): qué queda de las restricciones LATAM/España/Brasil y por qué, fijado con pruebas.

- En modo panel, Brasil (`cobertura: false` en datos/paises.yaml) ya se trata como cualquier país de fuera de la
  tabla curada (Alemania, Kenia…): sus vacantes llegan a quien vive o trabajaría allí por `paises_mundo`.
- Lo que `cobertura: false` todavía cambia: «Remote - LATAM» no incluye Brasil. Cambiarlo cambiaría qué se entrega hoy
  y queda como decisión de Oscar.
- La pérdida 383 → 358 de `entregable` en el escenario d de la línea base no es un error: ver
  docs/LINEA_BASE_MUNDIAL.md («La pérdida de la etapa entregable»).
"""
from uuid import uuid4

import pytest

from buscador import contrato, medicion, vacante
from panel import afinidad
from panel.modelos import Perfil

DESCRIPCION = "We are hiring a Product Designer to join our product team and run research and prototypes. " * 4
HOY = "2026-11-27"


def _vacante(ubicacion, remoto):
    return vacante.crear("Product Designer", "Acme", "https://jobs.lever.co/acme/1", "Lever", ubicacion=ubicacion,
                         descripcion=DESCRIPCION, fecha="2026-11-26", remoto=remoto, hoy=HOY)


def _perfil(pais, modalidad, ciudades=()):
    return Perfil.model_validate({"id": str(uuid4()), "cliente_id": str(uuid4()), "cargo_id": str(uuid4()),
                                  "idiomas": ["en"], "antiguedad_dias": 30,
                                  "ubicaciones": [{"paises": [pais], "ciudades": list(ciudades),
                                                   "modalidades": [modalidad]}]})


@pytest.mark.parametrize("ubicacion, remoto, pais, modalidad, ciudades", [
    ("Remote, Brazil", True, "BR", "remoto", ()),
    ("São Paulo, Brasil", False, "BR", "presencial", ("São Paulo",)),
    ("Remote, Germany", True, "DE", "remoto", ()),
    ("Berlin, Germany", False, "DE", "presencial", ("Berlin",)),
])
def test_brasil_llega_como_cualquier_pais_de_fuera(ubicacion, remoto, pais, modalidad, ciudades):
    v = _vacante(ubicacion, remoto)
    assert v["paises"] == [] and v["paises_mundo"] == [pais]
    assert contrato.entregable(v, ("es", "en"), panel=True) == ""
    assert afinidad.evaluar(v, _perfil(pais, modalidad, ciudades), HOY)["compatible"]
    assert not afinidad.evaluar(v, _perfil("CO", "remoto"), HOY)["compatible"]


def test_remote_latam_todavia_no_incluye_brasil():
    """Lo único que `cobertura: false` aún decide en el modo panel. Si Oscar decide sumar Brasil a LATAM, esta prueba
    cambia a propósito (y cambia qué se entrega a quien vive en Brasil)."""
    v = _vacante("Remote - LATAM", True)
    assert "CO" in v["paises"] and "BR" not in v["paises"] and "BR" not in v["paises_mundo"]
    assert afinidad.evaluar(v, _perfil("CO", "remoto"), HOY)["compatible"]
    assert not afinidad.evaluar(v, _perfil("BR", "remoto"), HOY)["compatible"]


def test_remota_sin_region_confirmada_no_se_entrega_aunque_la_medicion_la_cuente():
    """La pérdida de `entregable` del escenario d: la bodega guarda las remotas cuya región no se confirma con todos
    los países cubiertos en `paises` y confianza baja. La regla «objetivo» de la medición lee `paises` y las cuenta;
    el contrato no las entrega (en caso de duda, no entra) y van a «Por confirmar»."""
    v = _vacante("Remote Remoto", True)
    assert v["confianza_pais"] == "baja" and "CO" in v["paises"]
    escenario_d = {"modalidades": ["remoto"], "paises": ["CO"]}
    assert medicion.lugar_objetivo(v, escenario_d)
    assert contrato.entregable(v, ("es", "en"), panel=True) == "elegibilidad regional por confirmar"

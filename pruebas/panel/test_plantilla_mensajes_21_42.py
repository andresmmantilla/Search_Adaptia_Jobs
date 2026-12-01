"""P-21.42 (R16 de Oscar): plantilla editable del mensaje de WhatsApp, guardada en `panel_ajustes`."""
import pytest
from fastapi.testclient import TestClient

from panel import borradores
from panel.api import crear_app
from panel.repositorio import configuracion_demo, hoy
from pruebas.panel.test_borradores import _v, repo  # noqa: F401 — `repo` es la fixture de los borradores

H = {"origin": "http://testserver"}


def _post(n):
    return dict(_v(n), tipo="post", contacto={"correo": "rrhh@example.org"})


def test_la_plantilla_de_siempre_da_el_mismo_mensaje_pieza_por_pieza():
    grupos = [("QA", [_v(1), _post(2)]), ("Frontend", [_v(3)])]
    t = borradores.texto("Ana", grupos, "2026-12-01", "c1", mas=2)
    partes = t.split("\n\n")
    assert partes[0] in [s.format(nombre="Ana") for s in borradores.SALUDOS]
    assert partes[1] in [s.format(n=3, cargo="QA y Frontend") for s in borradores.INTROS]
    assert partes[2] == "*QA*" and partes[-3] == borradores.NOTA_POSTS
    assert partes[-2] == "Tengo 2 vacantes más para ti; si quieres, te las paso."
    assert partes[-1] in borradores.CIERRES
    # Guardar la de siempre a mano no cambia nada.
    assert borradores.texto("Ana", grupos, "2026-12-01", "c1", mas=2, plantilla=borradores.PLANTILLA_DEFECTO) == t
    # Sin «Tengo más…» no quedan líneas vacías de más.
    assert "\n\n\n" not in borradores.texto("Ana", grupos, "2026-12-01", "c1")


def test_plantilla_propia_con_piezas_y_sin_romper_si_falta_un_dato():
    plantilla = "Hola {nombre}: {cantidad} vacantes de {cargo}.\n\n{vacantes}\n\n{mas}\n\nSaludos, el equipo"
    t = borradores.texto("Ana", [("UX", [_v(1), _v(2)])], "2026-12-01", "c1", plantilla=plantilla)
    assert t.startswith("Hola Ana: 2 vacantes de UX.\n\n1. Product Designer 1")
    assert t.endswith("Saludos, el equipo") and "\n\n\n" not in t  # {mas} vacía no deja huecos
    sin_nombre = borradores.texto("", [("UX", [_v(1)])], "2026-12-01", "c1", plantilla=plantilla)
    assert sin_nombre.startswith("Hola : 1 vacantes")  # dato vacío: el mensaje sale igual, sin error
    # Una plantilla guardada rota (no debería pasar: se valida al guardar) usa la de siempre.
    rota = borradores.texto("Ana", [("UX", [_v(1)])], "2026-12-01", "c1", plantilla="{nada}")
    assert rota == borradores.texto("Ana", [("UX", [_v(1)])], "2026-12-01", "c1")


def test_no_usa_format_de_python():
    with pytest.raises(ValueError, match="No existe"):
        borradores.validar_plantilla("{vacantes} {0.__class__} {saludo!r}")
    t = borradores.llenar("{vacantes} {0.__class__}", {"vacantes": "X", "saludo": "Y"})
    assert "class" not in t and t.startswith("Y\n\nX")  # plantilla rota → la de siempre


@pytest.mark.parametrize("mala,dice", [
    ("Hola {nombre}", "Falta {vacantes}"),
    ("{vacantes} {telefono}", "No existe {telefono}"),
    ("{vacantes} {nombre", "llave"),
    ("{vacantes} }", "llave"),
    ("{vacantes}" + "x" * 1600, "muy larga"),
])
def test_validacion_con_mensaje_para_el_operador(mala, dice):
    with pytest.raises(ValueError, match=dice.replace("{", r"\{").replace("}", r"\}")):
        borradores.validar_plantilla(mala)


def test_vacia_vuelve_a_la_de_siempre():
    assert borradores.validar_plantilla("  \r\n ") == borradores.PLANTILLA_DEFECTO


def test_api_leer_vista_previa_y_rechazo(repo):  # noqa: F811
    api = TestClient(crear_app(demo=True, repositorio=repo({hoy(): [_v(1)]})))
    r = api.get("/api/borradores/plantilla").json()
    assert r["texto"] == r["defecto"] == borradores.PLANTILLA_DEFECTO and not r["personalizada"]
    assert {v["nombre"] for v in r["variables"]} == set(borradores.VARIABLES)
    previa = api.post("/api/borradores/plantilla/vista-previa", json={"texto": "Hola {nombre}\n\n{vacantes}"},
                      headers=H).json()
    assert previa["error"] == "" and previa["texto"].startswith("Hola Ana\n\n1. Diseñadora UX Senior")
    mal = api.post("/api/borradores/plantilla/vista-previa", json={"texto": "{x}"}, headers=H).json()
    assert mal["texto"] == "" and "No existe {x}" in mal["error"]
    assert api.put("/api/borradores/plantilla", json={"texto": "sin lista"}, headers=H).status_code == 422


def test_aplicar_a_los_de_hoy_rehace_solo_los_que_nadie_toco(repo):  # noqa: F811
    r = repo({hoy(): [_v(n) for n in range(1, 7)]})
    api = TestClient(crear_app(demo=True, repositorio=r))
    api.post("/api/borradores/generar", headers=H)
    de_hoy = r.borradores(fecha=hoy())
    assert len(de_hoy) == 3
    enviado, editado, libre = de_hoy
    r.actualizar_borrador(enviado["id"], {"estado": "enviado"})
    r.actualizar_borrador(editado["id"], {"texto": "Texto mío", "editado": True})
    res = api.put("/api/borradores/plantilla", json={"texto": "NUEVA\n\n{vacantes}", "aplicar": "hoy"},
                  headers=H).json()
    assert res["rehechos"] == 1 and res["conservados"] == 2
    por_cliente = {b["cliente_id"]: b for b in r.borradores(fecha=hoy())}
    assert por_cliente[libre["cliente_id"]]["texto"].startswith("NUEVA\n\n1. ")
    assert por_cliente[enviado["cliente_id"]]["texto"] == enviado["texto"]  # «enviado» no se toca: no se manda dos veces
    assert por_cliente[editado["cliente_id"]]["texto"] == "Texto mío"
    assert api.get("/api/borradores/plantilla").json()["personalizada"]


def test_solo_a_los_siguientes_conserva_los_de_hoy_aunque_se_rehagan(repo):  # noqa: F811
    r = repo({hoy(): [_v(n) for n in range(1, 7)]})
    api = TestClient(crear_app(demo=True, repositorio=r))
    api.post("/api/borradores/generar", headers=H)
    antes = {b["cliente_id"]: b["texto"] for b in r.borradores(fecha=hoy())}
    api.put("/api/borradores/plantilla", json={"texto": "NUEVA\n\n{vacantes}", "aplicar": "siguientes"}, headers=H)
    assert {b["cliente_id"]: b["texto"] for b in r.borradores(fecha=hoy())} == antes
    # Una decisión de «Por confirmar» rehace los de hoy: siguen con la plantilla de antes.
    r.por_dia[hoy()] = [_v(n) for n in range(1, 8)]
    borradores.generar(r)
    for b in r.borradores(fecha=hoy()):
        assert not b["texto"].startswith("NUEVA") and "7. Product Designer 7" in b["texto"]
    # Un cliente que recibe su primer mensaje hoy ya usa la nueva.
    nuevo = configuracion_demo()["clientes"][4]["id"]
    r.guardar_contacto(nuevo, {"telefono": "+573001234567", "nombre_saludo": "Eva", "consentimiento": True})
    borradores.generar(r)
    assert r.borradores(fecha=hoy(), cliente_id=nuevo)[0]["texto"].startswith("NUEVA")
    # Mañana todos usan la nueva.
    assert borradores.plantilla_para(r.ajuste(borradores.CLAVE_PLANTILLA), "2099-01-01", next(iter(antes))) \
        == "NUEVA\n\n{vacantes}"


def test_copiar_whatsapp_desde_vacantes_usa_la_plantilla(repo):  # noqa: F811
    from panel import servicio
    r = repo({hoy(): [_v(1), _v(2)]})
    r.guardar_ajuste(borradores.CLAVE_PLANTILLA, {"texto": "PROPIA {cantidad}\n\n{vacantes}"})
    cliente = configuracion_demo()["clientes"][0]["id"]
    salida = servicio.whatsapp(r, cliente, hoy())
    assert salida["texto"].startswith("PROPIA 2\n\n1. Product Designer")

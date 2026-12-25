"""P-24.9 (3): reutilizar solo con enlace vigente, como el rescate.

Antes `_reutilizar` daba vacantes de días anteriores sin mirar el enlace: una que ya no se podía compartir (sin
comprobación en 24 h) ocupaba un lugar de la meta. Ahora vale la comprobación más nueva (la de la bodega de la corrida
o, si ya no está en ella, la de la ficha guardada); lo vigente va primero y lo no comprobado queda al final: se
comprueba al momento solo si la persona sigue corta y la vacante sigue en la bodega."""
from datetime import date, datetime, timedelta, timezone

import pytest

from panel import ejecutor
from panel.repositorio import configuracion_demo, hoy
from pruebas.panel.test_historial_lote_12_4 import Proyectado, _vacante

VIEJA = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()


@pytest.fixture
def cfg():
    c = configuracion_demo()
    for p in c["perfiles"][1:]:
        p["activo"] = False
    c["perfiles"][0].update(vive_en="US", modalidades=["remoto", "hibrido", "presencial"], ciudades=["Chicago"],
                            idiomas=["es", "en"], ingles_maximo="native", ubicaciones=[], meta_diaria=4)
    return c


def _envejecer(v):
    v["verificacion"] = {"estado": "verificada",
                         "enlaces": [{"url": v["enlace"], "estado": "verificada", "comprobada_en": VIEJA}]}
    return v


def _previa(v, dias=1):
    return {"vacante_id": v["id"], "delivery_date": (date.fromisoformat(hoy()) - timedelta(days=dias)).isoformat(),
            "role_id": "cargo:otro", "match_grade": "exact", "selected_at": "2026-11-01T00:00:00+00:00", "snapshot": v}


def _registrar(monkeypatch, cfg, previas, bodega, abiertas=(), subidas=None):
    """`registrar` sin red: el rescate no corre y la comprobación abre solo los enlaces de `abiertas`."""
    pedidas = []

    def comprobar(url, titulo, *, ahora=None, plazo=None, **_):
        pedidas.append(url)
        estado = "verificada" if url in abiertas else "rechazada"
        return {"url": url, "destino": url, "estado": estado, "motivo": "prueba", "http": 200, "saltos": 0,
                "ruta": [], "comprobada_en": ahora.isoformat()}  # como `comprobar`
    original = ejecutor._reutilizar
    subir = subidas if callable(subidas) else (subidas if subidas is not None else []).extend
    monkeypatch.setattr(ejecutor, "_reutilizar", lambda *a, **k: original(
        *a, **{**k, "comprobar": comprobar, "subir": subir}))
    monkeypatch.setattr(ejecutor, "_rescatar", lambda *a, **k: 0)
    repo = Proyectado({"entregas_diarias": previas})
    ejecutor.registrar(repo, {"revision": 1, "configuracion": cfg}, hoy(), vacantes=bodega, cache_enlaces={})
    return [a["vacante_id"] for a in repo.asignadas], pedidas, repo


def test_lo_vigente_va_primero_aunque_sea_mas_viejo(cfg, monkeypatch):
    sin = [_envejecer(_vacante(n)) for n in range(1, 4)]  # ayer, sin comprobación vigente
    con = [_vacante(n) for n in range(4, 8)]  # hace 5 días, comprobadas hoy
    previas = [_previa(v, 1) for v in sin] + [_previa(v, 5) for v in con]
    asignadas, pedidas, _ = _registrar(monkeypatch, cfg, previas, bodega=sin + con, abiertas={v["enlace"] for v in sin})
    assert sorted(asignadas) == sorted(v["id"] for v in con)  # antes: las 3 sin comprobar primero (más recientes)
    assert pedidas == []  # con su meta llena con lo vigente, no se comprueba nada


def test_lo_no_comprobado_se_comprueba_al_final_y_entra_solo_si_abre(cfg, monkeypatch):
    sin = [_envejecer(_vacante(n)) for n in range(1, 5)]
    con = [_vacante(9)]
    previas = [_previa(v, 1) for v in sin] + [_previa(v, 6) for v in con]
    subidas = []
    abre = {sin[0]["enlace"], sin[2]["enlace"]}
    asignadas, pedidas, repo = _registrar(monkeypatch, cfg, previas, bodega=sin + con, abiertas=abre, subidas=subidas)
    assert asignadas == [con[0]["id"], sin[0]["id"], sin[2]["id"]]  # la vigente primero; luego las que abrieron
    assert set(pedidas) == {v["enlace"] for v in sin}
    assert {f["id"] for f in subidas} == {sin[0]["id"], sin[2]["id"]}  # su comprobación nueva va al catálogo
    assert repo.ejecucion["resumen"]["reutilizadas"] == 3


def test_sin_comprobacion_vigente_y_fuera_de_la_bodega_no_se_reutiliza(cfg, monkeypatch):
    sin = [_envejecer(_vacante(n)) for n in range(1, 4)]
    asignadas, pedidas, _ = _registrar(monkeypatch, cfg, [_previa(v) for v in sin], bodega=[],
                                       abiertas={v["enlace"] for v in sin})
    assert asignadas == [] and pedidas == []  # sin ficha actual no hay qué comprobar ni subir al catálogo


def test_la_bodega_manda_sobre_la_ficha_guardada(cfg, monkeypatch):
    """Una ficha guardada con comprobación de hoy, pero la bodega ya la ve rechazada: no se reutiliza."""
    guardada = _vacante(1)
    actual = dict(guardada, verificacion={"estado": "rechazada", "enlaces": [
        {"url": guardada["enlace"], "estado": "rechazada", "comprobada_en": datetime.now(timezone.utc).isoformat()}]})
    asignadas, _, _ = _registrar(monkeypatch, cfg, [_previa(guardada)], bodega=[actual])
    assert asignadas == []


def test_nadie_pasa_su_meta_ni_recibe_repetidas(cfg, monkeypatch):
    sin = [_envejecer(_vacante(n)) for n in range(1, 8)]
    con = [_vacante(n) for n in range(10, 12)]
    previas = [_previa(v, 1) for v in sin] + [_previa(v, 2) for v in con] + [_previa(con[0], 3)]
    asignadas, _, _ = _registrar(monkeypatch, cfg, previas, bodega=sin + con, abiertas={v["enlace"] for v in sin})
    assert len(asignadas) == 4 and len(set(asignadas)) == 4


def test_una_que_la_bodega_ya_no_entregaria_no_se_reutiliza_aunque_abra(cfg, monkeypatch):
    """Como el rescate: descartada por el operador (u otra razón de `contrato.entregable`) no vuelve por reutilizar."""
    v = _vacante(1)
    actual = dict(v, descartada_operador=True)
    asignadas, pedidas, _ = _registrar(monkeypatch, cfg, [_previa(v)], bodega=[actual])
    assert asignadas == [] and pedidas == []


def test_si_la_comprobacion_no_llega_al_catalogo_no_se_reutiliza_ni_cambia_la_bodega(cfg, monkeypatch, capsys):
    sin = _envejecer(_vacante(1))
    bodega = [dict(sin)]

    def falla(filas):
        raise RuntimeError("catálogo caído")
    asignadas, pedidas, _ = _registrar(monkeypatch, cfg, [_previa(sin)], bodega=bodega, abiertas={sin["enlace"]},
                                       subidas=falla)
    assert pedidas == [sin["enlace"]] and asignadas == []
    assert bodega[0]["verificacion"]["enlaces"][0]["comprobada_en"] == VIEJA  # el rescate no la ve vigente
    assert "[aviso] ejecutor:reutilizar-catalogo" in capsys.readouterr().err

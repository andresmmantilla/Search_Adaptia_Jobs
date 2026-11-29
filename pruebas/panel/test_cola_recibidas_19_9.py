"""P-19.9 (Bodega del 29 nov): se abrieron 251 fichas de LinkedIn y 245 ya tenían descripción (re-comprobaciones a
24 h); solo se ganaron 6 descripciones. `entrega.colas_por_persona` metía en el tope de cada persona incluso lo que
ella ya había recibido, y ese tope ocupaba todo el tiempo de LinkedIn: casi nunca se llegaba a las de LinkedIn sin
descripción (`primero`, 17.7b). Ahora lo ya recibido va al final y `primero` tiene reservada una parte de los turnos
de LinkedIn. Sin red: la ficha la responde una sesión falsa."""
from types import SimpleNamespace

import pytest

from buscador import bodega, entrega, vacante, verificar_enlaces as ve
from panel import ejecutor
from panel.repositorio import configuracion_demo, hoy
from pruebas.panel.test_portales_es_11_1b import ES, _ficha, _sin_descripcion

AYER = "2026-11-28"
MIX = ("Buscamos una persona que diseñe interfaces en Figma con prototipos y pruebas de usabilidad, y que también "
       "programe el frontend en React, JavaScript, TypeScript, HTML y CSS junto al equipo de desarrollo. Trabajo "
       "remoto desde Colombia, con producto y tecnología. ") * 3


@pytest.fixture
def cfg():
    """Una persona: Product Designer, vive en Colombia, remoto, solo avisos en español, meta 5 (tope de 10)."""
    c = configuracion_demo()
    for p in c["perfiles"][1:]:
        p["activo"] = False
    c["perfiles"][0].update(vive_en="CO", modalidades=["remoto"], ciudades=[], idiomas=["es"], meta_diaria=5,
                            ubicaciones=[], activo=True)
    return c


def _con_descripcion(n, titulo="Product Designer", texto=ES):
    """Una de LinkedIn con descripción en español, remota desde Colombia, sin comprobación vigente."""
    v = vacante.crear(titulo, f"Conocida {n}", f"https://www.linkedin.com/jobs/view/{5000 + n}", "LinkedIn",
                      ubicacion="Colombia", remoto=True, descripcion=texto, fecha=hoy(), hoy=hoy())
    assert v["idioma"] == "es" and v["_descripcion"]
    return v


def _entregadas(vacantes):
    return {h: AYER for v in vacantes for h in entrega.huellas(v)}


def _numero(url):
    """El número del aviso: la comprobación pide la ficha por la ruta pública de invitado, no por `enlace`."""
    return url.rstrip("/").rsplit("/", 1)[-1]


def _numeros(vacantes):
    return {_numero(v["enlace"]) for v in vacantes}


class _Reloj:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def _linkedin(monkeypatch, segundos_por_ficha=None):
    """`comprobar` de verdad con una sesión falsa que responde la ficha pública; devuelve las fichas pedidas. Con
    `segundos_por_ficha`, un reloj falso avanza con cada ficha (el tiempo de LinkedIn se acaba de verdad)."""
    real, pedidas = ve.comprobar, []
    reloj = _Reloj()
    if segundos_por_ficha:
        monkeypatch.setattr(ve.time, "monotonic", reloj)

    def sesion_get(url, **_):
        pedidas.append(_numero(url))
        reloj.t += segundos_por_ficha or 0
        return SimpleNamespace(status_code=200, text=_ficha())
    monkeypatch.setattr(ve, "comprobar", lambda u, t, **op: real(u, t, sesion=SimpleNamespace(get=sesion_get), **op))
    monkeypatch.setattr(ve, "PAUSA_LINKEDIN", 0)
    return pedidas


def test_quien_ya_recibio_sus_candidatas_abre_primero_las_sin_descripcion(cfg, monkeypatch):
    """La prueba de aceptación: 10 candidatas ya recibidas (todo su tope) y 50 de LinkedIn sin descripción. En main
    las 10 recibidas van primero (son su tope) y se vuelven a abrir antes que ninguna sin descripción. Aquí el tope
    queda vacío (no hay turnos que reservar): prueba que lo recibido va al final de todo."""
    pedidas = _linkedin(monkeypatch)
    with ejecutor.activar({"revision": 1, "configuracion": cfg}, hoy()):
        recibidas = [_con_descripcion(n) for n in range(10)]
        sin_texto = [_sin_descripcion(n) for n in range(50)]
        r = ve.preparar(recibidas + sin_texto, _entregadas(recibidas), hoy(), {},
                        cfg={"vacantes_por_corrida": 100, "segundos_corrida": 60})
    nuevas, ya = _numeros(sin_texto), _numeros(recibidas)
    assert set(pedidas[:50]) == nuevas  # las 50 sin descripción, antes que cualquier recibida
    assert set(pedidas[50:]) <= ya and len(pedidas) == len(set(pedidas))  # las recibidas, al final y una sola vez
    assert r["descripciones"]["ganadas"] == 50 and r["descripciones"]["en_espanol_de_solo_espanol"] == 50
    assert r["cola_por_persona"] == {"ya_recibidas": 10, "primero_candidatas": 50, "primero_abiertas": 50}


def test_si_el_tiempo_de_linkedin_no_alcanza_no_se_repite_ninguna_recibida(cfg, monkeypatch):
    """Con tiempo para menos de 50 fichas (1 s cada una, 40 s en total, parte se va en ordenar), todas las que se
    abren son sin descripción y ninguna recibida."""
    pedidas = _linkedin(monkeypatch, segundos_por_ficha=1)
    with ejecutor.activar({"revision": 1, "configuracion": cfg}, hoy()):
        recibidas = [_con_descripcion(n) for n in range(10)]
        sin_texto = [_sin_descripcion(n) for n in range(50)]
        r = ve.preparar(recibidas + sin_texto, _entregadas(recibidas), hoy(), {},
                        cfg={"vacantes_por_corrida": 100, "segundos_corrida": 40})
    assert 20 <= len(pedidas) < 50
    assert not set(pedidas) & _numeros(recibidas)
    assert r["descripciones"]["ganadas"] == len(pedidas) == r["cola_por_persona"]["primero_abiertas"]


def test_la_reserva_intercala_las_sin_descripcion_en_el_tope(cfg, monkeypatch):
    """Sin nada recibido, el tope (10 con descripción por renovar) sigue primero, pero 1 de cada 3 fichas de LinkedIn
    es de las sin descripción, empezando por una de ellas. En main: las 10 del tope y después las sin descripción."""
    pedidas = _linkedin(monkeypatch)
    with ejecutor.activar({"revision": 1, "configuracion": cfg}, hoy()):
        tope = [_con_descripcion(n) for n in range(10)]
        sin_texto = [_sin_descripcion(n) for n in range(50)]
        ve.preparar(tope + sin_texto, {}, hoy(), {}, cfg={"vacantes_por_corrida": 100, "segundos_corrida": 60})
    nuevas = _numeros(sin_texto)
    marcas = ["N" if u in nuevas else "T" for u in pedidas[:15]]
    assert "".join(marcas) == "NTT" * 5


def test_con_reserva_cero_el_tope_va_primero_como_antes(cfg, monkeypatch):
    pedidas = _linkedin(monkeypatch)
    with ejecutor.activar({"revision": 1, "configuracion": cfg}, hoy()):
        tope = [_con_descripcion(n) for n in range(10)]
        sin_texto = [_sin_descripcion(n) for n in range(5)]
        ve.preparar(tope + sin_texto, {}, hoy(), {}, cfg={"vacantes_por_corrida": 100, "segundos_corrida": 60,
                                                          "reserva_sin_descripcion": 0})
    assert set(pedidas[:10]) == _numeros(tope)


def test_la_reserva_vive_en_la_configuracion():
    assert bodega.config()["verificacion_enlaces"]["reserva_sin_descripcion"] == pytest.approx(0.33)


def test_con_reserva_no_mueve_los_demas_sitios():
    li = [{"id": f"l{n}", "enlace": f"https://www.linkedin.com/jobs/view/{n}"} for n in range(4)]
    otros = [{"id": f"o{n}", "enlace": f"https://jobs.lever.co/e/{n}"} for n in range(3)]
    reservadas = [{"id": f"r{n}", "enlace": f"https://www.linkedin.com/jobs/view/9{n}"} for n in range(5)]
    cola = [otros[0], li[0], li[1], otros[1], li[2], li[3], otros[2]]
    salida = [v["id"] for v in ve._con_reserva(cola, reservadas, 0.33)]
    assert salida == ["o0", "r0", "l0", "l1", "o1", "r1", "l2", "l3", "o2", "r2", "r3", "r4"]
    assert [v["id"] for v in ve._con_reserva(cola, reservadas, 0)] == [v["id"] for v in cola + reservadas]
    assert [v["id"] for v in ve._con_reserva(cola, reservadas, 1)][:5] == ["o0", "r0", "r1", "r2", "r3"]
    assert ve._con_reserva(cola, [], 0.33) == cola
    assert ve._con_reserva(cola, reservadas, "un tercio") == cola + reservadas  # mal escrito: como antes


def test_recibida_en_un_cargo_sigue_en_la_cola_de_otro_que_no_la_recibio():
    """Product Designer y Frontend: «UI Designer / Frontend Developer» es exacta de Frontend (el lote la registró ahí)
    y similar de Product Designer. Quien es de Frontend ya la recibió; para quien es de Product Designer sigue en su
    tope (a ella solo pudo llegarle por el cruce entre cargos, y eso no se sabe)."""
    c = configuracion_demo()
    for i, p in enumerate(c["perfiles"]):
        p["activo"] = i in (0, 3)
        p.update(vive_en="CO", modalidades=["remoto"], ciudades=[], ubicaciones=[], idiomas=["es"], meta_diaria=5)
    with ejecutor.activar({"revision": 1, "configuracion": c}, hoy()):
        v = _con_descripcion(1, "UI Designer / Frontend Developer", MIX)
        roles = {r["id"] for r in entrega.roles_de(v, entrega.config()["roles"])[0]}
        assert roles == {"cargo:" + c["perfiles"][3]["cargo_id"]}
        contador = {}
        con_tope, resto, ya = entrega.colas_por_persona([v], hoy(), entregadas=_entregadas([v]), contador=contador)
        assert con_tope == [v] and resto == [] and ya == [v]  # en el tope de una y al final de la otra
        assert contador["ya_recibidas"] == 0  # no salió de todos los topes
        assert entrega.colas_por_persona([v], hoy())[:2] == ([v], [])  # sin lo entregado, como antes


def test_sin_panel_no_hay_colas():
    assert entrega.colas_por_persona([_sin_descripcion(1)], hoy(), entregadas={}) == ([], [], [])

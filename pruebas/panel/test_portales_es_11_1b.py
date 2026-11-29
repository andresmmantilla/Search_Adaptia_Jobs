"""P-11.1b (28 nov, segunda pasada, run 46190290394): «Comprobar enlaces» duró 826 s. La cola por persona usó 278 s
(327 escogidas), «selección del día y resto» gastó 496 s ordenando 13.223 vacantes para abrir 5 enlaces, y las dos
llamadas del refuerzo tuvieron 0 s: sus 143 vacantes nuevas quedaron sin abrir. Además (17.7b) la P-17.7 no ganó
ninguna descripción: las tres colas exigen `contrato.entregable` y una vacante de LinkedIn sin descripción nunca
entraba, así que su ficha no se abría en la búsqueda de la mañana."""
from types import SimpleNamespace

import pytest

from buscador import bodega, refuerzo, vacante, verificar_enlaces as ve
from panel import ejecutor
from panel.repositorio import configuracion_demo, hoy

ES = ("Buscamos una persona para diseñar productos digitales con nuestro equipo, hacer investigación con usuarios, "
      "prototipos y pruebas de usabilidad en Figma. Trabajarás de forma remota desde Colombia con producto y "
      "tecnología, y participarás en las decisiones del equipo. ") * 3


@pytest.fixture
def cfg():
    """Una persona: Product Designer, vive en Colombia, remoto, solo avisos en español."""
    c = configuracion_demo()
    for p in c["perfiles"][1:]:
        p["activo"] = False
    c["perfiles"][0].update(vive_en="CO", modalidades=["remoto"], ciudades=[], idiomas=["es"], meta_diaria=5,
                            ubicaciones=[], activo=True)
    return c


def _sin_descripcion(n):
    v = vacante.crear("Product Designer", f"Empresa {n}", f"https://www.linkedin.com/jobs/view/{9000 + n}", "LinkedIn",
                      ubicacion="Colombia", remoto=True, fecha=hoy(), hoy=hoy())
    assert v["_descripcion"] == "" and not v["idioma"]
    return v


def _ficha(texto=ES):
    return ('<section><h2 class="top-card-layout__title">Product Designer</h2>'
            f'<div class="show-more-less-html__markup"><p>{texto}</p></div></section>')


def _linkedin(monkeypatch):
    """`comprobar` de verdad con una sesión falsa que responde la ficha pública; devuelve las fichas pedidas."""
    real, pedidas = ve.comprobar, []

    def sesion_get(url, **_):
        pedidas.append(url)
        return SimpleNamespace(status_code=200, text=_ficha())
    monkeypatch.setattr(ve, "comprobar", lambda u, t, **op: real(u, t, sesion=SimpleNamespace(get=sesion_get), **op))
    monkeypatch.setattr(ve, "PAUSA_LINKEDIN", 0)
    return pedidas


def test_la_busqueda_abre_la_ficha_de_linkedin_sin_descripcion_de_una_persona(cfg, monkeypatch):
    """Falla en main: la cola por persona exige descripción y la vacante nunca se abre (0 ganadas)."""
    pedidas = _linkedin(monkeypatch)
    with ejecutor.activar({"revision": 1, "configuracion": cfg}, hoy()):
        vs = [_sin_descripcion(n) for n in range(3)]
        r = ve.preparar(vs, {}, hoy(), {}, cfg={"vacantes_por_corrida": 50, "segundos_corrida": 30})
    assert len(pedidas) == 3  # una ficha por vacante: la misma petición comprueba y da el texto
    assert r["descripciones"]["ganadas"] == 3 and r["descripciones"]["en_espanol"] == 3
    assert all(v["verificacion"]["estado"] == "verificada" and v["idioma"] == "es" for v in vs)
    with ejecutor.activar({"revision": 1, "configuracion": cfg}, hoy()):
        otras = [_sin_descripcion(n) for n in range(3)]
        assert ve.cola_sin_descripcion(otras) == (otras, [])  # remotas abiertas a Colombia de quien solo acepta español


def test_sin_personas_no_hay_cola_sin_descripcion(monkeypatch):
    # Modo heredado (sin panel): nada cambia.
    vs = [_sin_descripcion(n) for n in range(2)]
    assert ve.cola_sin_descripcion(vs) == ([], [])


def test_la_cola_sin_descripcion_deja_fuera_lo_que_no_sirve_a_nadie(cfg):
    with ejecutor.activar({"revision": 1, "configuracion": cfg}, hoy()):
        suya = _sin_descripcion(1)
        de_espana = vacante.crear("Product Designer", "Otra", "https://www.linkedin.com/jobs/view/77", "LinkedIn",
                                  ubicacion="Madrid, España", fecha=hoy(), hoy=hoy())
        con_texto = vacante.crear("Product Designer", "Otra", "https://www.linkedin.com/jobs/view/79", "LinkedIn",
                                  ubicacion="Colombia", remoto=True, descripcion=ES, fecha=hoy(), hoy=hoy())
        de_lever = vacante.crear("Product Designer", "Otra", "https://jobs.lever.co/otra/1", "Lever",
                                 ubicacion="Colombia", remoto=True, fecha=hoy(), hoy=hoy())
        otras = [de_espana, con_texto, de_lever]  # presencial en España, ya con texto, otro sitio
        primero, despues = ve.cola_sin_descripcion(otras + [suya])
    assert primero + despues == [suya]


class _Reloj:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_ordenar_cuenta_en_el_plazo_y_lo_que_sobra_sigue_con_las_personas(cfg, monkeypatch):
    """En main la fase «selección del día y resto» ordena fuera del plazo (hasta 4 rondas) y lo que queda no vuelve a
    la cola por persona: el 28 nov, 496 s para abrir 5 enlaces."""
    reloj = _Reloj()
    monkeypatch.setattr(ve.time, "monotonic", reloj)
    fases, pedidas = [], []
    from contextlib import contextmanager

    @contextmanager
    def medir(texto, **cifras):
        fases.append((texto, cifras))
        yield cifras

    def ordenar(*a, limite=None, **k):  # cada orden tarda 100 s (o hasta el límite)
        reloj.t = min(reloj.t + 100, limite) if limite is not None else reloj.t + 100
        return []
    monkeypatch.setattr(ve, "cola_de_seleccion", ordenar)

    def comprobar(u, titulo, ahora=None, **_):
        pedidas.append(u)
        reloj.t += 10  # cada ficha de LinkedIn, 10 s
        return {"url": u, "destino": u, "estado": "verificada", "motivo": "ficha de LinkedIn abierta",
                "comprobada_en": ahora.isoformat(), "http": 200, "saltos": 0, "ruta": []}
    monkeypatch.setattr(ve, "comprobar", comprobar)
    monkeypatch.setattr(ve, "PAUSA_LINKEDIN", 10)
    with ejecutor.activar({"revision": 1, "configuracion": cfg}, hoy()):
        vs = [_sin_descripcion(n) for n in range(40)]
        ve.preparar(vs, {}, hoy(), {}, cfg={"vacantes_por_corrida": 800, "segundos_corrida": 200}, medir=medir)
    nombres = [f for f, _ in fases]
    assert nombres.count("Comprobar enlaces: selección del día y resto") == 1
    assert nombres[-1] == "Comprobar enlaces: por necesidad, lo que quedó"
    assert reloj.t <= 200 + 10  # el plazo total incluye ordenar (una ficha puede terminar después)
    assert fases[-1][1]["abiertas"] >= 3  # lo que no se usó en ordenar abrió más fichas de las personas
    assert len(pedidas) == len(set(pedidas))  # ninguna ficha dos veces


def _bodega_con_refuerzo(monkeypatch):
    """Una búsqueda de la mañana sin red, con 2 rondas de refuerzo; devuelve la configuración de cada comprobación."""
    from buscador import supabase
    monkeypatch.setattr(supabase, "exigir_conexion", lambda: None)
    monkeypatch.setattr(supabase, "subir", lambda filas: {"filas": len(filas), "enviadas": 0, "confirmadas": []})
    monkeypatch.setattr(bodega, "recoger", lambda *a, **k: ([dict(
        titulo="UX Designer", empresa="A", enlace="https://jobs.lever.co/a/1", fuente="Lever", ubicacion="Remote LATAM",
        descripcion=ES)], set(), set(), {}))
    pedidos = []
    real = ve.preparar
    monkeypatch.setattr(ve, "preparar", lambda *a, **k: pedidos.append(dict(k["cfg"])) or real(*a, **k))
    monkeypatch.setattr(ve, "comprobar", lambda *a, **k: None)

    def completar(vacantes, *_a, **_k):  # cada ronda incorpora lo suyo y lo comprueba
        incorporar = _a[6]
        for _ronda in range(2):
            vacantes = incorporar(vacantes, [])
        return vacantes, []
    monkeypatch.setattr(refuerzo, "completar", completar)
    cfg = bodega.config()
    cfg["refuerzo"]["rondas"] = 2
    cfg["verificacion_enlaces"].update(segundos_corrida=600)
    cfg["verificacion_enlaces"].pop("reserva_segundos", None)
    monkeypatch.setattr(bodega, "config", lambda: cfg)
    monkeypatch.delenv("CATALOGO_ACTIVO", raising=False)
    return pedidos


def test_sin_panel_la_manana_no_reserva(monkeypatch, tmp_path):
    pedidos = _bodega_con_refuerzo(monkeypatch)
    bodega.correr(tmp_path, hoy="2026-11-05")
    assert pedidos[0]["segundos_corrida"] == 600


def test_la_manana_deja_segundos_a_cada_ronda_de_refuerzo(monkeypatch, tmp_path):
    """En main la primera llamada recibe los 600 s y las del refuerzo, 0 s."""
    pedidos = _bodega_con_refuerzo(monkeypatch)
    with ejecutor.activar({"revision": 1, "configuracion": configuracion_demo()}, "2026-11-05"):
        bodega.correr(tmp_path, hoy="2026-11-05")
    segundos = [p["segundos_corrida"] for p in pedidos]
    assert segundos[0] == 600 - 2 * bodega.SEGUNDOS_POR_REFUERZO
    assert len(segundos) == 3 and all(0 < s <= bodega.SEGUNDOS_POR_REFUERZO for s in segundos[1:])

"""P-21.34: 12.12 (resumen guardado por asignación, SQL 026) y 12.13 («Sirve» comprueba el enlace en segundo plano).

12.12: «Vacantes» sin la descripción completa da EXACTAMENTE lo mismo que con ella (también con perfiles editados, 7.G,
con perfiles de 5+ años y con restricciones). En el camino ligero la descripción se cambia por un texto «veneno» que
cambiaría el resultado si alguna regla lo leyera.
12.13: el clic de «Sirve» responde sin esperar la comprobación; la vacante queda «comprobando» y no entra al WhatsApp
hasta que termina bien; si falla, queda «por confirmar» con el motivo."""
from copy import deepcopy
import json
import threading
import time

from fastapi.testclient import TestClient
import pytest

from buscador import contrato
from panel import resumen_asignacion as ra, revision, servicio
from panel.api import crear_app
from panel.repositorio import RepositorioDemo, configuracion_demo

H = {"origin": "http://testserver"}
VENENO = ("Internship on-site presencial. Native English mandatory. 15 years of experience required. "
          "Salary USD 1 per month. Contrato de prácticas.")


class Ligero(RepositorioDemo):
    """La demostración leída como la base con SQL 026: sin `description_full`, con su huella y el resumen guardado."""

    def __init__(self, con_resumen=True, editar=None, vigente=None):
        super().__init__()
        self.con_resumen, self.editar, self.vigente = con_resumen, editar, vigente
        self.pedidas, self.guardados = [], []

    def _filas(self, cliente_id, fecha):
        r = deepcopy(RepositorioDemo.resultados(self, cliente_id, fecha))
        for row in r["filas"]:
            if self.editar:
                self.editar(row)
        if self.vigente:
            r["perfiles"] = [self.vigente(dict(p)) for p in configuracion_demo()["perfiles"]]
        return r

    def resultados(self, cliente_id, fecha=None):
        r = self._filas(cliente_id, fecha)
        self.textos = {}
        for row in r["filas"]:
            v = row["catalogo_vacantes"]
            texto = v.pop("description_full")
            self.textos[row["vacante_id"]] = texto
            v["huella_descripcion"] = ra.huella_texto(texto)
            row["resumen"] = ra.calcular(v["datos"], texto, row["cargo_configuracion"]) if self.con_resumen else None
        return r

    def descripciones(self, ids):
        self.pedidas.extend(ids)
        return {i: self.textos[i] for i in ids if i in self.textos}

    def guardar_resumenes_asignacion(self, filas):
        self.guardados.extend(filas)
        return len(filas)


class Completo(Ligero):
    """El camino de siempre: la descripción en cada fila, sin resumen."""

    def resultados(self, cliente_id, fecha=None):
        return self._filas(cliente_id, fecha)


def _sin_datos_descripcion(row):
    # La demo guarda el texto también en `datos._descripcion`; la base real no (datos públicos).
    row["catalogo_vacantes"]["datos"].pop("_descripcion", None)


def _huella(r):
    return json.dumps(r["vacantes"], sort_keys=True, ensure_ascii=False, default=str)


def _clientes():
    return [c["id"] for c in configuracion_demo()["clientes"]]


@pytest.fixture(autouse=True)
def _veneno(monkeypatch):
    monkeypatch.setattr(ra, "SIN_TEXTO", VENENO)


def _comparar(editar=None, vigente=None):
    def ed(row):
        _sin_datos_descripcion(row)
        if editar:
            editar(row)
    for c in _clientes():
        ligero = Ligero(editar=ed, vigente=vigente)
        con, sin = servicio.resultados(ligero, c), servicio.resultados(Completo(editar=ed, vigente=vigente), c)
        assert con["vacantes"], "la demo debe traer vacantes"
        assert _huella(con) == _huella(sin)
        yield ligero


def test_sin_descripcion_da_lo_mismo_y_no_la_pide():
    for ligero in _comparar():
        posts = {f for f in ligero.textos if f.startswith("post")}
        assert set(ligero.pedidas) <= posts  # solo los posts (sin resumen) piden su texto


def test_perfil_de_cinco_anos_y_tipo_de_contrato_desde_el_resumen():
    def ed(row):
        row["filtros"]["experiencia_anos"] = 6
        if row["vacante_id"][-1] in "0123":
            row["catalogo_vacantes"]["datos"]["titulo"] = "Product Designer Intern"
    for ligero in _comparar(ed):
        assert not [i for i in ligero.pedidas if not i.startswith("post")]


def test_perfil_con_restricciones_lee_la_descripcion():
    def ed(row):
        row["filtros"]["restricciones"] = [{"tipo": "otra", "texto": "figma"}]
    for ligero in _comparar(ed):
        assert ligero.pedidas  # con restricciones, el texto se lee siempre (mismo resultado)


def test_perfil_editado_7g_con_restricciones_en_el_vigente():
    def vig(p):
        p["restricciones"] = [{"tipo": "palabras", "palabras": ["React"]}]
        p["experiencia_anos"] = 8
        return p
    for ligero in _comparar(vigente=vig):
        assert ligero.pedidas


def test_resumen_viejo_o_de_otra_descripcion_no_se_usa_y_se_vuelve_a_guardar():
    c = _clientes()[0]

    class Viejo(Ligero):
        def resultados(self, cliente_id, fecha=None):
            r = super().resultados(cliente_id, fecha)
            for i, row in enumerate(r["filas"]):
                if row["resumen"] and i % 2:
                    row["resumen"] = dict(row["resumen"], huella="0" * 32)
                elif row["resumen"]:
                    row["resumen"] = dict(row["resumen"], reglas="otra")
            return r
    viejo = Viejo(editar=_sin_datos_descripcion)
    assert _huella(servicio.resultados(viejo, c)) == _huella(
        servicio.resultados(Completo(editar=_sin_datos_descripcion), c))
    for _ in range(100):
        if viejo.guardados:
            break
        time.sleep(0.02)
    assert viejo.guardados and all(g["resumen"]["reglas"] == ra.reglas() for g in viejo.guardados)


def test_sin_sql_026_el_panel_funciona_como_hoy():
    """Sin la columna, las filas no traen `resumen`: se calcula como siempre y no se intenta guardar nada."""
    c = _clientes()[0]
    repo = Completo(editar=_sin_datos_descripcion)
    repo.guardar_resumenes_asignacion = lambda filas: pytest.fail("no debe guardar sin SQL 026")
    assert servicio.resultados(repo, c)["vacantes"]


def test_el_resumen_pesa_menos_que_la_descripcion():
    r = Ligero(editar=_sin_datos_descripcion).resultados(_clientes()[0])
    for row in r["filas"]:
        if row["resumen"]:
            assert len(json.dumps(row["resumen"])) < 1500


def test_huella_igual_a_la_de_postgresql():
    import hashlib
    assert ra.huella_texto("Diseñador ñ") == hashlib.md5("Diseñador ñ".encode()).hexdigest()
    assert ra.huella_texto(None) == hashlib.md5(b"").hexdigest()


def test_largo_y_tipo_de_contrato_precalculados_dan_lo_mismo():
    v = {"titulo": "Designer", "empresa": "X", "idioma": "es", "paises": ["CO"], "confianza_pais": "alta",
         "enlace": "https://example.org/a", "_descripcion": "corto"}
    assert contrato.entregable(dict(v, _descripcion="x" * 10, _largo_descripcion=300)) == \
        contrato.entregable(dict(v, _descripcion="x" * 300))
    assert contrato.entregable(dict(v, _descripcion="x" * 300, _largo_descripcion=10)) == "sin descripción completa"


def test_completar_en_la_busqueda_guarda_lo_que_falta(monkeypatch):
    demo = RepositorioDemo().resultados(_clientes()[0])["filas"]
    filas = [dict(f, resumen=None, catalogo_vacantes={"datos": f["catalogo_vacantes"]["datos"],
                                                      "description_full": f["catalogo_vacantes"]["description_full"]})
             for f in demo]
    pedidas, guardadas = [], []

    class Repo:
        def con_resumen_asignaciones(self):
            return True

        def pedir(self, metodo, ruta, params=None, **_):
            pedidas.append(params)
            desde = (params.get("id") or "gt.").removeprefix("gt.")
            orden = sorted(filas, key=lambda f: f["id"])
            return [f for f in orden if f["id"] > desde][:params["limit"]]

        def guardar_resumenes_asignacion(self, lote):
            guardadas.extend(lote)
            return len(lote)
    assert ra.completar(Repo(), "e1") == len(filas)
    posts = [g for g in guardadas if g["resumen"].get("sin_resumen")]
    assert len(posts) == len([f for f in filas if f["catalogo_vacantes"]["datos"].get("tipo") == "post"])
    assert pedidas[0]["or"] == f"(resumen.is.null,resumen->>reglas.neq.{ra.reglas()})"
    assert "description_full" in pedidas[0]["select"]

    class SinSql(Repo):
        def con_resumen_asignaciones(self):
            return False
    assert ra.completar(SinSql(), "e1") == 0


def test_dentro_de_la_busqueda_no_se_resume_con_otro_mapa(monkeypatch):
    monkeypatch.setattr(servicio, "_mapa_de_siempre", lambda: False)
    f = RepositorioDemo().resultados(_clientes()[0])["filas"][0]
    assert ra.calcular(f["catalogo_vacantes"]["datos"], f["catalogo_vacantes"]["description_full"],
                       f["cargo_configuracion"]) is None


# ── 12.13: «Sirve» en segundo plano ────────────────────────────────────────────────────────────────────────────────

class SinComprobar(RepositorioDemo):
    """La demo con el enlace de las pendientes sin comprobar (para que «Sirve» tenga que comprobarlo)."""

    def revisiones(self, *a, **k):
        filas = super().revisiones(*a, **k)
        for r in filas:
            datos = (r.get("catalogo_vacantes") or {}).get("datos")
            if isinstance(datos, dict):
                datos.pop("verificacion", None)
        return filas


def _app(comprobar):
    app = crear_app(demo=True, repositorio=SinComprobar())
    app.state.comprobar = comprobar
    app.state.espera_borradores = 0
    return app, TestClient(app)


def _primera_con_enlace(api):
    for r in api.get("/api/revisiones?pagina=1&por_pagina=25").json()["pendientes"]:
        return r["vacante_id"]


def test_sirve_responde_sin_esperar_la_comprobacion():
    liberar = threading.Event()

    def lento(url, titulo=""):
        liberar.wait(10)
        return {"estado": "verificada", "url": url, "comprobada_en": "2026-12-01T12:00:00+00:00"}
    app, api = _app(lento)
    vid = _primera_con_enlace(api)
    t0 = time.monotonic()
    r = api.post(f"/api/revisiones/{vid}", json={"decision": "sirve", "paises": ["CO"]}, headers=H)
    duracion = time.monotonic() - t0
    try:
        assert r.status_code == 200 and r.json()["asignadas"] >= 1
        assert duracion < 5  # el comprobador sigue bloqueado (10 s): sin diferir, la respuesta esperaría por él
        assert r.json()["comprobando"] == 1
        assert revision.estado_comprobacion(vid)["estado"] == "comprobando"
    finally:
        liberar.set()
        app.state.hilo_comprobar.join(5)
    assert revision.estado_comprobacion(vid) is None


def test_comprobando_no_se_comparte_y_fallida_muestra_el_motivo():
    vid = "vacante-de-prueba"
    revision.marcar_comprobando(vid)
    assert revision.estado_comprobacion(vid)["estado"] == "comprobando"
    tarea = {"vacante_id": vid, "enlace": "https://example.org/x", "titulo": "X", "datos": {}, "clientes": []}
    escrito = []

    class Repo:
        def actualizar_catalogo_datos(self, v, datos):
            escrito.append(datos)
    assert not revision.comprobar_asignada(Repo(), tarea, lambda u, t="": {"estado": "rechazada", "motivo": "404"})
    assert revision.estado_comprobacion(vid) == {"estado": "fallida", "motivo": "404",
                                                 "en": revision.estado_comprobacion(vid)["en"]}
    assert not escrito
    assert revision.comprobar_asignada(Repo(), tarea, lambda u, t="": {"estado": "verificada", "url": u})
    assert revision.estado_comprobacion(vid) is None and escrito[0]["verificacion"]["estado"] == "verificada"


def test_vacantes_muestra_comprobando_y_el_motivo(monkeypatch):
    repo = RepositorioDemo()
    c = _clientes()[0]
    filas = repo.resultados(c)["filas"]
    elegida = next(f["vacante_id"] for f in filas if f["catalogo_vacantes"]["datos"].get("tipo") != "post")

    class SinVerificar(RepositorioDemo):
        def resultados(self, cliente_id, fecha=None):
            r = deepcopy(super().resultados(cliente_id, fecha))
            for f in r["filas"]:
                if f["vacante_id"] == elegida:
                    f["catalogo_vacantes"]["datos"].pop("verificacion", None)
            return r
    revision.marcar_comprobando(elegida)
    try:
        v = next(x for x in servicio.resultados(SinVerificar(), c)["vacantes"] if x["id"] == elegida)
        assert v["estado"] == "comprobando" and not v["enlace"]
        assert "comprobando" not in servicio.copiables(False)
        revision.comprobar_asignada(type("R", (), {"actualizar_catalogo_datos": lambda *a: None})(),
                                    {"vacante_id": elegida, "enlace": "u", "datos": {}},
                                    lambda u, t="": {"estado": "dudosa", "motivo": "tiempo agotado"})
        v = next(x for x in servicio.resultados(SinVerificar(), c)["vacantes"] if x["id"] == elegida)
        assert v["estado"] == "por_confirmar"
        assert "no se pudo comprobar el enlace al confirmar: tiempo agotado" in v["motivos"]
    finally:
        with revision._CERROJO_COMPROBACIONES:
            revision._COMPROBACIONES.pop(elegida, None)


def test_sin_diferir_se_comprueba_antes_de_responder_como_siempre():
    """Fuera del panel (CSV de la bandeja, revisión con Claude en Actions) la comprobación sigue en el momento."""
    llamadas = []
    r = SinComprobar()
    vid = revision.listar(r, "2026-11-18")["pendientes"][0]["vacante_id"]
    out = revision.decidir(r, vid, "sirve", ["CO"], regenerar=False,
                           comprobar=lambda u, t="": llamadas.append(u) or {"estado": "verificada", "url": u})
    assert out["asignadas"] >= 1 and llamadas and out["comprobando"] == 0

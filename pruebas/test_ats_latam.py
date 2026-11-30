"""P-21.18: Breezy, HiringRoom (portal clásico y nuevo) y Gupy en `ats.py`, sus enlaces en `tableros_latam` y la
comprobación que nunca pide las rutas que el robots.txt de Gupy y Pandapé prohíbe. Sin red."""
import json

from buscador import verificar_enlaces as ve
from buscador.fuentes import ats, tableros_latam


def _tarjeta(ident, titulo, lugar, modo, cuando="Hace 2 días"):
    return f"""<a href="/jobs/get_vacancy/{ident}" class="text-decoration-none hrc-black">
    <div class="card"><h4 class="font-black m-0 mb-2 fs-20 name__vacancy">
        {titulo}
    </h4><p class="card-text"><span class="font-weight-light"><i class="hr-Location-pin hrc-black"></i>
        {lugar}  </span></p>
    <span class="tag-vacancy d-flex"><i class="hr-Clock mr-1 hrc-black"></i> Full-time </span>
    <span class="tag-vacancy d-flex"><i class="hrc-black hr-Company mr-1"></i> {modo} </span>
    <p class="vacancy-time card-text"> {cuando} </p></div></a>"""


def _hr_clasico(total, *tarjetas):
    return f"""<html><script>const typePortal = "external"; let totalVacancies = "{total}";</script>
    <div class="vacancyDataContainer">{"".join(tarjetas)}</div></html>"""


HR_NUEVO = """<html><script type="application/ld+json">{"@type":"Organization","name":"Fractal"}</script>
<script type="application/ld+json">{"@context":"https://schema.org","@type":"ItemList","numberOfItems":2,
"itemListElement":[{"@type":"ListItem","position":1,"item":{"@type":"JobPosting","title":"Diseñador UX Senior",
"jobLocation":{"@type":"Place","address":"Lima, Lima, Peru"},"description":"<p>Buscamos diseñador</p>",
"datePosted":"2026-11-28","validThrough":"2099-12-31",
"url":"http://fractal.hiringroom.com/jobs/get_vacancy/6b05d1828294f6a68cc45bce"}},
{"@type":"ListItem","position":2,"item":{"@type":"JobPosting","title":"Vencida","jobLocation":{"address":"Lima"},
"datePosted":"2026-01-01","validThrough":"2026-01-31",
"url":"http://fractal.hiringroom.com/jobs/get_vacancy/6b05d1828294f6a68cc45bcf"}}]}</script></html>"""


def _gupy(jobs):
    datos = {"props": {"pageProps": {"subdomain": "acme", "careerPage": {"name": "Acme"}, "jobs": jobs}}}
    return f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps(datos)}</script></html>'


GUPY = _gupy([
    {"id": 101, "title": "Diseñador UI", "type": "vacancy_type_associate",
     "workplace": {"address": {"country": "Colômbia", "state": "Bogotá", "city": "Bogotá"}, "workplaceType": "remote"}},
    {"id": 102, "title": "Analista  de Datos", "type": "vacancy_type_effective",
     "workplace": {"address": {"country": "Uruguai", "state": "", "city": "Montevideo"}, "workplaceType": "hybrid"}},
    {"id": 103, "title": "Banco de Talentos", "type": "vacancy_type_talent_pool", "workplace": {}},
])

BREEZY = [{"id": "e76d86ae5ef3", "name": "AI Engineer", "url": "https://nexu.breezy.hr/p/e76d86ae5ef3-ai-engineer",
           "published_date": "2026-11-20T10:00:00.000Z",
           "location": {"name": "Ciudad de México, MX", "is_remote": True}},
          {"id": "x", "name": "Analista", "url": "https://nexu.breezy.hr/p/x-analista",
           "published_date": "2026-11-21T10:00:00.000Z", "location": {"name": "Monterrey, MX", "is_remote": False}}]


class _Respuesta:
    def __init__(self, contenido, status=200):
        self.status_code = status
        self._json = contenido if not isinstance(contenido, str) else None
        self.text = contenido if isinstance(contenido, str) else json.dumps(contenido)
        self.content = self.text.encode("utf-8")

    def json(self):
        if self._json is None:
            raise ValueError("no es JSON")
        return self._json


class _Cliente:
    def __init__(self, paginas, posts=None):
        self.paginas, self.posts, self.urls, self.opciones = paginas, posts or {}, [], []

    def get(self, url, **op):
        self.urls.append(url)
        self.opciones.append(op)
        for clave, contenido in self.paginas.items():
            if clave in url:
                return _Respuesta(contenido)
        return _Respuesta("<html>no</html>", 404)

    def json(self, url, **op):
        r = self.get(url, **op)
        return r.json() if r.status_code == 200 else None

    def post_form(self, url, datos, headers=None):
        self.urls.append(url)
        assert datos["typePortal"] == "external" and headers == ats._HR_AJAX
        contenido = self.posts.get(datos["selectedPage"])
        return _Respuesta(contenido) if contenido is not None else _Respuesta("<html>error</html>", 500)


def test_urls_y_etiquetas_dns():
    assert ats.url_api("hiringroom", "alsea") == "https://alsea.hiringroom.com/jobs"
    assert ats.url_api("gupy", "topaz") == "https://topaz.gupy.io/"
    assert ats.url_api("breezy", "nexu") == "https://nexu.breezy.hr/json"
    for sistema in ("hiringroom", "gupy", "breezy"):
        assert ats._EN_HOST[sistema].fullmatch("minerva-chile") and not ats._EN_HOST[sistema].fullmatch("a.b")


def test_hiringroom_clasico_pagina_con_el_post_de_su_web():
    portada = _hr_clasico(3, _tarjeta("6af5c6191ff9c85fdd9ff3ed", "Diseñador UX", "Bogotá, Colombia", "Remoto"),
                          _tarjeta("6af5c6191ff9c85fdd9ff3ee", "Analista", "Lima, Perú", "Presencial"))
    pagina2 = {"result": "success", "data": {"htmlContent": _tarjeta("6af5c6191ff9c85fdd9ff3ef", "Jefe de Ventas",
                                                                     "Quito", "Híbrido", "Ayer"), "total_vacancies": 3}}
    cliente = _Cliente({"alsea.hiringroom.com/jobs": portada}, {2: pagina2})
    datos = ats._tablero_completo(cliente, "hiringroom", "alsea")
    assert ats.respuesta_valida("hiringroom", datos) and len(datos["jobs"]) == 3
    assert "https://alsea.hiringroom.com/jobs/getVacanciesForPortal/2" in cliente.urls
    uno, dos, tres = ats.vacantes_de("hiringroom", datos, "Alsea", "alsea")
    assert uno["enlace"] == "https://alsea.hiringroom.com/jobs/get_vacancy/6af5c6191ff9c85fdd9ff3ed"
    assert uno["ubicacion"] == "Bogotá, Colombia (Remoto)" and uno["remoto"] is True
    assert dos["ubicacion"] == "Lima, Perú (Presencial)" and dos["remoto"] is None
    assert tres["ubicacion"] == "Quito (Híbrido)" and tres["fecha_origen"] == "relativa del portal" and tres["fecha"]
    assert uno["_detalle"] and uno["fuente"] == "Portales de empresas (hiringroom)"


def test_hiringroom_lectura_parcial_no_es_cierre(monkeypatch):
    portada = _hr_clasico(3, _tarjeta("6af5c6191ff9c85fdd9ff3ed", "Diseñador UX", "Bogotá", "Remoto"))
    cliente = _Cliente({"hiringroom.com/jobs": portada})          # la página 2 falla
    assert ats._tablero_completo(cliente, "hiringroom", "acme") is None
    monkeypatch.setattr(ats, "HR_MAX_PAGINAS", 1)                 # tope de páginas
    pagina2 = {"result": "success", "data": {"htmlContent": _tarjeta("6af5c6191ff9c85fdd9ff3ee", "X", "Y", "Z")}}
    assert ats._tablero_completo(_Cliente({"hiringroom.com/jobs": portada}, {2: pagina2}), "hiringroom", "acme") is None
    _, leidas, stats = ats.buscar(_Cliente({"hiringroom.com/jobs": portada}), [
        {"empresa": "Acme", "sistema": "hiringroom", "slug": "acme"}])
    assert leidas == set() and stats["por_sistema"]["hiringroom"]["fallidos"] == 1


def test_hiringroom_portal_nuevo_trae_la_lista_completa_en_json_ld():
    datos = ats.leer_html("hiringroom", HR_NUEVO)
    assert datos["nuevo"] and datos["total"] == 2 and ats.tiene_forma("hiringroom", datos)
    assert ats._tablero_completo(_Cliente({"fractal.hiringroom.com": HR_NUEVO}), "hiringroom", "fractal") == datos
    v, = ats.vacantes_de("hiringroom", datos, "Fractal", "fractal")   # la vencida se descarta
    assert v["enlace"] == "https://fractal.hiringroom.com/jobs/get_vacancy/6b05d1828294f6a68cc45bce"
    assert v["fecha"] == "2026-11-28" and v["descripcion"] == "Buscamos diseñador" and not v["_detalle"]
    menos = HR_NUEVO.replace('"numberOfItems":2', '"numberOfItems":5')
    assert ats._tablero_completo(_Cliente({"hiringroom.com": menos}), "hiringroom", "fractal") is None
    sin_total = HR_NUEVO.replace('"numberOfItems":2,', '')
    assert ats._tablero_completo(_Cliente({"hiringroom.com": sin_total}), "hiringroom", "fractal") is None


def test_gupy_lista_paises_en_espanol_sin_banco_de_talentos():
    datos = ats.leer_html("gupy", GUPY)
    uno, dos = ats.vacantes_de("gupy", datos, "Acme", "acme")
    assert uno["enlace"] == "https://acme.gupy.io/jobs/101" and uno["remoto"] is True
    assert uno["ubicacion"] == "Bogotá, Bogotá, Colombia (Remoto)"
    assert dos["ubicacion"] == "Montevideo, Uruguay (Híbrido)" and dos["titulo"] == "Analista de Datos"
    assert ats.leer_html("gupy", "<html>sin datos</html>") is None
    assert ats.respuesta_valida("gupy", ats.leer_html("gupy", _gupy([])))


def test_gupy_nunca_sigue_redirecciones():
    cliente = _Cliente({"acme.gupy.io/": GUPY})
    ats._tablero_completo(cliente, "gupy", "acme")
    assert cliente.opciones[0].get("redirigir") is False
    assert ats.probar(cliente, "Acme", set()) is not None
    assert all(op.get("redirigir") is False for u, op in zip(cliente.urls, cliente.opciones) if "gupy.io" in u)


def test_detalle_de_gupy_breezy_y_hiringroom():
    ficha_gupy = _gupy([]).replace('"jobs": []', '"job": {"description": "<p>' + "Diseño de interfaces. " * 12
                                   + '</p>", "responsibilities": "<p>Figma</p>", "publishedAt": "2026-11-26T19:28:35Z"}')
    ld = ('<script type="application/ld+json">{"@type":"JobPosting","title":"AI Engineer","datePosted":"2026-11-20",'
          '"description":"<p>' + "Agentes de IA. " * 20 + '</p>"}</script>')
    hr = ('<main><div class="main__description"><div class="job-description-content"><p>' + "Funciones. " * 30
          + '</p></div></div><div class="main__right">Postularse</div></main>')
    cliente = _Cliente({"acme.gupy.io/jobs/101": ficha_gupy, "nexu.breezy.hr/p/": ld,
                        "alsea.hiringroom.com/jobs/get_vacancy/": hr})
    g = {"enlace": "https://acme.gupy.io/jobs/101", "_detalle": "101", "descripcion": "", "fecha": ""}
    b = {"enlace": "https://nexu.breezy.hr/p/e76d", "_detalle": "x", "descripcion": "", "fecha": "2026-11-20"}
    h = {"enlace": "https://alsea.hiringroom.com/jobs/get_vacancy/6af5", "_detalle": "/x", "descripcion": ""}
    assert ats._completar(cliente, "gupy", "acme", g) and g["fecha"] == "2026-11-26" and "Figma" in g["descripcion"]
    assert ats._completar(cliente, "breezy", "nexu", b) and b["descripcion"].startswith("Agentes de IA")
    assert ats._completar(cliente, "hiringroom", "alsea", h) and "Postularse" not in h["descripcion"]


def test_breezy_json():
    assert ats.tiene_forma("breezy", BREEZY) and ats.respuesta_valida("breezy", [])
    uno, dos = ats.vacantes_de("breezy", BREEZY, "Nexu", "nexu")
    assert uno["ubicacion"] == "Ciudad de México, MX (Remoto)" and uno["remoto"] is True
    assert uno["fecha"] == "2026-11-20" and uno["_sistema"] == "breezy" and dos["remoto"] is None


def test_buscar_salud_por_sistema_y_html_antes_que_el_resto():
    cliente = _Cliente({"acme.gupy.io/": GUPY, "nexu.breezy.hr/json": BREEZY, "fractal.hiringroom.com": HR_NUEVO})
    filas = [{"empresa": "Nexu", "sistema": "breezy", "slug": "nexu"},
             {"empresa": "Acme", "sistema": "gupy", "slug": "acme"},
             {"empresa": "Fractal", "sistema": "hiringroom", "slug": "fractal"},
             {"empresa": "Rota", "sistema": "gupy", "slug": "rota"}]
    crudas, leidas, stats = ats.buscar(cliente, filas, max_detalles=0)
    assert cliente.urls[0].startswith("https://acme.gupy.io") and "breezy" in cliente.urls[-1]
    assert leidas == {"Nexu", "Acme", "Fractal"} and len(crudas) == 5
    assert stats["por_sistema"]["gupy"] == {"tableros": 2, "leidos": 1, "fallidos": 1, "omitidos": 0, "avisos": 2}
    assert stats["por_sistema"]["breezy"]["avisos"] == 2 and stats["html_omitidos"] == 0


def test_tope_html_no_lee_mas_ni_da_por_cerrado(monkeypatch):
    reloj = iter(range(0, 10_000, 100))
    monkeypatch.setattr(ats.time, "monotonic", lambda: next(reloj))
    cliente = _Cliente({"gupy.io/": GUPY})
    filas = [{"empresa": f"E{i}", "sistema": "gupy", "slug": f"e{i}"} for i in range(5)]
    _, leidas, stats = ats.buscar(cliente, filas, tope_html=150, max_detalles=0)
    assert stats["html_omitidos"] > 0 and len(leidas) == 5 - stats["html_omitidos"]
    assert stats["por_sistema"]["gupy"]["omitidos"] == stats["html_omitidos"]


def test_tableros_latam_reconoce_los_portales_nuevos():
    pagina = """<a href="https://alsea.hiringroom.com/jobs/get_vacancy/6af5">x</a>
    <a href="https://topaz.gupy.io/jobs/1">y</a> <a href="https://portal.gupy.io/job-search">z</a>
    <a href="https://nexu.breezy.hr/p/abc">w</a> <a href="https://www.hiringroom.com">v</a>
    <a href="https://jobs.lever.co/portal">u</a>"""
    assert tableros_latam.portales(pagina) == {("hiringroom", "alsea"), ("gupy", "topaz"), ("breezy", "nexu"),
                                               ("lever", "portal")}


class _Sesion:
    """Sesión falsa de `requests` para `comprobar`: registra lo que se pide."""
    def __init__(self, respuestas):
        self.respuestas, self.pedidas = respuestas, []

    def get(self, url, **op):
        self.pedidas.append(url)
        estado, cuerpo, destino = self.respuestas[url]

        class R:
            status_code, headers, encoding = estado, {"Location": destino} if destino else {}, "utf-8"

            def iter_content(self, _):
                yield cuerpo.encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        return R()


def test_comprobar_nunca_pide_rutas_prohibidas_por_robots():
    ficha = ("<html><head><title>Diseñador UI</title></head><body><main><h1>Diseñador UI</h1><p>"
             + "Descripción del puesto. " * 40 + '</p><a href="/candidates/jobs/101/apply">Postular</a></main></body></html>')
    sesion = _Sesion({"https://acme.gupy.io/jobs/101": (200, ficha, None),
                      "https://acme.gupy.io/jobs/1": (307, "", "/candidates/signin")})
    r = ve.comprobar("https://acme.gupy.io/jobs/101", "Diseñador UI", sesion=sesion, validar_url=lambda u: True)
    assert r["estado"] == "verificada" and r["motivo"] == ve.PASO_CERRADO_POR_ROBOTS
    r = ve.comprobar("https://acme.gupy.io/jobs/1", "Diseñador UI", sesion=sesion, validar_url=lambda u: True)
    assert r["estado"] == "pendiente" and r["motivo"] == "destino cerrado por robots.txt"
    assert not any("/candidates" in u for u in sesion.pedidas)
    assert ve.prohibida_por_robots("https://bci.pandape.computrabajo.com/Apply/123")
    assert not ve.prohibida_por_robots("https://bci.pandape.computrabajo.com/Detail/123")
    assert not ve.prohibida_por_robots("https://acme.gupy.io/jobs/101")

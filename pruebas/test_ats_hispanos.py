"""P-17.9: Teamtailor y JazzHR en los portales de empresas, con respuestas guardadas (sin red)."""
import csv

from buscador.fuentes import ats, tableros_latam

TEAMTAILOR = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:tt="https://teamtailor.com/locations">
  <channel>
    <title>Acme</title>
    <link>https://acme.teamtailor.com/jobs</link>
    <item>
      <title>Diseñador/a UX [España]</title>
      <description>&lt;p&gt;Buscamos una persona para &lt;strong&gt;diseño&lt;/strong&gt; de producto.&lt;/p&gt;</description>
      <pubDate>Fri, 20 Nov 2026 13:42:00 +0100</pubDate>
      <link>https://acme.teamtailor.com/jobs/1-disenador-ux</link>
      <remoteStatus>fully</remoteStatus>
      <guid>g1</guid>
      <tt:locations>
        <tt:location><tt:name>España (Remoto)</tt:name><tt:city>Madrid</tt:city><tt:country>Spain</tt:country></tt:location>
      </tt:locations>
    </item>
    <item>
      <title>Analista de datos</title>
      <description>Texto</description>
      <pubDate>Mon, 09 Nov 2026 15:15:30 +0100</pubDate>
      <link>https://acme.teamtailor.com/jobs/2-analista</link>
      <remoteStatus>hybrid</remoteStatus>
      <guid>g2</guid>
      <tt:locations>
        <tt:location><tt:city>Bogotá</tt:city><tt:country>Colombia</tt:country></tt:location>
      </tt:locations>
    </item>
    <item>
      <title>Soporte</title>
      <link>https://acme.teamtailor.com/jobs/3-soporte</link>
      <remoteStatus>temporary</remoteStatus>
      <guid>g3</guid>
    </item>
  </channel>
</rss>"""

JAZZHR = """<?xml version="1.0" encoding="utf-8"?>
<jobs>
  <publisher>JazzHR</publisher>
  <job>
    <id><![CDATA[job_20261124214052_AHDL9SZG9OJQK6YB]]></id>
    <status><![CDATA[Open]]></status>
    <title><![CDATA[Ingeniero de Soporte Técnico]]></title>
    <url><![CDATA[https://acme.applytojob.com/apply/higGJ9dRwy/Ingeniero]]></url>
    <city><![CDATA[San José]]></city><state><![CDATA[]]></state><country><![CDATA[Costa Rica]]></country>
    <description><![CDATA[<p>Soporte a clientes</p>]]></description>
  </job>
  <job>
    <id><![CDATA[job_20250101000000_X]]></id>
    <status><![CDATA[Closed]]></status>
    <title><![CDATA[Cerrado]]></title>
    <url><![CDATA[https://acme.applytojob.com/apply/zz/Cerrado]]></url>
  </job>
</jobs>"""


class _Respuesta:
    def __init__(self, contenido, status=200):
        self.status_code = status
        self.content = contenido if isinstance(contenido, bytes) else contenido.encode("utf-8")
        self.text = self.content.decode("utf-8")

    def json(self):
        raise ValueError("no es JSON")


class _Cliente:
    def __init__(self, paginas):
        self.paginas, self.urls = paginas, []

    def get(self, url, **op):
        self.urls.append(url)
        for clave, contenido in self.paginas.items():
            if clave in url:
                return _Respuesta(contenido)
        return _Respuesta("<html>no</html>", 404)

    def json(self, url, **op):
        raise AssertionError("los sistemas XML no se piden como JSON")


def test_teamtailor_modalidad_lugar_y_fecha():
    datos = ats.leer_xml("teamtailor", TEAMTAILOR)
    assert ats.tiene_forma("teamtailor", datos) and ats.respuesta_valida("teamtailor", datos)
    uno, dos, tres = ats.vacantes_de("teamtailor", datos, "Acme", "acme")
    assert uno["remoto"] is True and uno["ubicacion"] == "Madrid, Spain (Remoto)"
    assert uno["enlace"] == "https://acme.teamtailor.com/jobs/1-disenador-ux"
    assert uno["fecha"] == "2026-11-20" and uno["descripcion"] == "Buscamos una persona para diseño de producto."
    assert uno["fuente"] == "Portales de empresas (teamtailor)"
    assert dos["remoto"] is None and dos["ubicacion"] == "Bogotá, Colombia (Híbrido)"
    # «temporary» no es una modalidad que se pueda afirmar: queda vacía.
    assert tres["remoto"] is None and tres["ubicacion"] == "" and tres["fecha"] == ""


def test_jazzhr_solo_abiertos_y_fecha_del_id():
    datos = ats.leer_xml("jazzhr", JAZZHR)
    v, = ats.vacantes_de("jazzhr", datos, "Acme", "acme")
    assert v["titulo"] == "Ingeniero de Soporte Técnico" and v["fecha"] == "2026-11-24"
    assert v["enlace"].startswith("https://acme.applytojob.com/apply/") and v["ubicacion"] == "San José, Costa Rica"
    assert v["fecha_origen"] == "id del aviso" and v["remoto"] is None


def test_doctype_dentro_de_una_descripcion_no_rechaza_el_tablero():
    con_html = JAZZHR.replace("<p>Soporte a clientes</p>", "<!DOCTYPE html><p>Soporte a clientes</p>")
    assert len(ats.leer_xml("jazzhr", con_html)["jobs"]) == 1
    assert ats.leer_xml("jazzhr", JAZZHR.encode("utf-16")) is None


def test_xml_raro_o_de_otro_sistema_no_es_tablero():
    bomba = '<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa">]><rss><channel><item/></channel></rss>'
    assert ats.leer_xml("teamtailor", bomba) is None
    assert ats.leer_xml("teamtailor", "<html><body>404</body></html>") is None
    assert ats.leer_xml("jazzhr", TEAMTAILOR) is None
    assert ats.leer_xml("jazzhr", "no es xml <") is None
    vacio = ats.leer_xml("jazzhr", "<jobs></jobs>")
    assert ats.respuesta_valida("jazzhr", vacio) and not ats.tiene_forma("jazzhr", vacio)


def test_buscar_lee_xml_primero_y_marca_leidas():
    cliente = _Cliente({"acme.teamtailor.com": TEAMTAILOR,
                        "jobs/acmejazz": JAZZHR})
    filas = [{"empresa": "Acme", "sistema": "teamtailor", "slug": "acme"},
             {"empresa": "Acme Jazz", "sistema": "jazzhr", "slug": "acmejazz"},
             {"empresa": "Rota", "sistema": "teamtailor", "slug": "rota"}]
    crudas, leidas, stats = ats.buscar(cliente, filas)
    assert len(crudas) == 4 and leidas == {"Acme", "Acme Jazz"}
    assert stats["fallidos"] == 1 and stats["xml_omitidos"] == 0
    assert "https://acme.teamtailor.com/jobs.rss?per_page=500" in cliente.urls


def test_tope_xml_no_lee_mas_ni_da_por_cerrado(monkeypatch):
    reloj = iter(range(0, 10_000, 100))
    monkeypatch.setattr(ats.time, "monotonic", lambda: next(reloj))
    cliente = _Cliente({"teamtailor.com": TEAMTAILOR})
    filas = [{"empresa": f"E{i}", "sistema": "teamtailor", "slug": f"e{i}"} for i in range(5)]
    _, leidas, stats = ats.buscar(cliente, filas, tope_xml=150)
    assert stats["xml_omitidos"] > 0 and len(leidas) == 5 - stats["xml_omitidos"]


def test_tope_xml_es_una_parte_del_limite_de_la_fuente(monkeypatch):
    reloj = iter(range(0, 10_000, 10))
    monkeypatch.setattr(ats.time, "monotonic", lambda: next(reloj))
    cliente = _Cliente({"teamtailor.com": TEAMTAILOR})
    filas = [{"empresa": f"E{i}", "sistema": "teamtailor", "slug": f"e{i}"} for i in range(20)]
    # Captura horaria: 120 s de límite → como mucho 18 s para los XML, aunque el tope general sea 240.
    _, _, stats = ats.buscar(cliente, filas, limite_segundos=120)
    assert stats["segundos_xml"] <= 18 + 10 and stats["xml_omitidos"] > 0


def test_orden_estable_xml_primero_sin_mezclar_el_resto():
    class Registro(_Cliente):
        def json(self, url, **op):
            self.urls.append(url)
            return {"jobs": []}
    cliente = Registro({"teamtailor.com": TEAMTAILOR})
    filas = [{"empresa": "G1", "sistema": "greenhouse", "slug": "g1"},
             {"empresa": "T1", "sistema": "teamtailor", "slug": "t1"},
             {"empresa": "G2", "sistema": "greenhouse", "slug": "g2"},
             {"empresa": "T2", "sistema": "teamtailor", "slug": "t2"}]
    ats.buscar(cliente, filas)
    assert [u.split("/")[2].split(".")[0] if "teamtailor" in u else u.split("/")[-2] for u in cliente.urls] ==         ["t1", "t2", "g1", "g2"]


def test_teamtailor_pagina_llena_pide_la_siguiente(monkeypatch):
    monkeypatch.setattr(ats, "TT_POR_PAGINA", 3)
    cuarto = TEAMTAILOR.replace("g1", "g4").replace("1-disenador", "4-otro")
    solo_cuarto = cuarto.split("<item>")[0] + "<item>" + cuarto.split("<item>")[1].split("</item>")[0] + \
        "</item></channel></rss>"
    cliente = _Cliente({"offset=3": solo_cuarto, "acme.teamtailor.com": TEAMTAILOR})
    datos = ats._tablero_completo(cliente, "teamtailor", "acme")
    assert len(datos["jobs"]) == 4
    # Si la página siguiente falla, la lectura es parcial: no es evidencia de cierre.
    class Roto(_Cliente):
        def get(self, url, **op):
            return _Respuesta("x", 500) if "offset" in url else _Respuesta(TEAMTAILOR)
    roto = Roto({})
    assert ats._tablero_completo(roto, "teamtailor", "acme") is None


def test_descubrir_prueba_los_sistemas_xml(monkeypatch):
    monkeypatch.setattr(ats, "SISTEMAS", ["teamtailor", "jazzhr"])
    cliente = _Cliente({"app.jazz.co/feeds/export/jobs/acme": JAZZHR})
    nuevas, probadas = ats.descubrir(cliente, ["Acme"], {}, 5, "2026-11-28", [])
    assert probadas == 1 and nuevas[0]["sistema"] == "jazzhr" and nuevas[0]["slug"] == "acme"
    assert "https://acme.teamtailor.com/jobs.rss?per_page=500" in cliente.urls


def test_slug_con_region_y_etiquetas_dns():
    assert ats.url_api("teamtailor", "alegra.na") == "https://alegra.na.teamtailor.com/jobs.rss?per_page=500"
    assert ats._EN_HOST["teamtailor"].fullmatch("alegra.na")
    assert not ats._EN_HOST["recruitee"].fullmatch("a.b") and not ats._EN_HOST["teamtailor"].fullmatch("a" * 64)
    assert "personio" not in ats.SISTEMAS   # su robots.txt (jobs.personio.com) lo prohíbe: no se lee por otro dominio


def test_tableros_latam_reconoce_los_tres_sistemas():
    pagina = """<a href="https://alegra.na.teamtailor.com/jobs/1">x</a> <a href="https://www.teamtailor.com">y</a>
    <a href="https://paradigma.jobs.personio.de/job/1">p</a>
    <a href="https://ideaware.applytojob.com/apply/abc/Dev">j</a>"""
    assert tableros_latam.portales(pagina) == {("teamtailor", "alegra.na"), ("jazzhr", "ideaware")}


def test_semillas_hispanas_bien_formadas():
    with open(ats.RUTA, encoding="utf-8") as f:
        filas = [r for r in csv.DictReader(f) if r["sistema"] in ats.XML]
    assert len(filas) >= 40
    for r in filas:
        assert r["empresa"] and r["sistema"] in ats.SISTEMAS
        if r["sistema"] in ats._EN_HOST:
            assert ats._EN_HOST[r["sistema"]].fullmatch(r["slug"]), r


def test_semillas_p21_6_latam_sin_repetir():
    """P-21.6: tableros de empresas de LATAM con avisos en español (sondeados el 30 nov), en sistemas ya soportados."""
    with open(ats.RUTA, encoding="utf-8") as f:
        filas = list(csv.DictReader(f))
    claves = [(r["sistema"], r["slug"]) for r in filas]
    assert len(claves) == len(set(claves))
    nuevas = {(r["sistema"], r["slug"]) for r in filas if r["origen"] == "semilla hispana (P-21.6)"}
    assert nuevas == {("teamtailor", "covalto"), ("teamtailor", "draftea"), ("teamtailor", "fracttal"),
                      ("lever", "minders"), ("teamtailor", "periferiait"), ("greenhouse", "spin"),
                      ("teamtailor", "tenpo")}
    for sistema, slug in nuevas:
        assert sistema in ats.SISTEMAS
        assert sistema not in ats._EN_HOST or ats._EN_HOST[sistema].fullmatch(slug)

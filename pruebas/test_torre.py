"""P-17.4: Torre (torre.ai) sin red, con un índice, un sitemap y fichas recortadas como las reales."""
import json

from buscador.fuentes import torre

HOY = "2026-11-28"
INDICE = """<?xml version='1.0' encoding='UTF-8'?><sitemapindex>
<sitemap><loc>https://torre.ai/sitemap-es-156.xml</loc><lastmod>2026-11-28T17:32:06Z</lastmod></sitemap>
<sitemap><loc>https://torre.ai/sitemap-en-1658.xml</loc><lastmod>2026-11-28T14:17:59Z</lastmod></sitemap>
<sitemap><loc>https://torre.ai/sitemap-es-155.xml</loc><lastmod>2026-11-18T20:38:11Z</lastmod></sitemap>
<sitemap><loc>https://torre.ai/sitemap-es-150.xml</loc><lastmod>2026-06-01T10:00:00Z</lastmod></sitemap>
<sitemap><loc>https://torre.ai/team-sitemap-index.xml</loc><lastmod>2026-11-28T10:00:00Z</lastmod></sitemap>
</sitemapindex>"""
ES = """<?xml version='1.0' encoding='UTF-8'?><urlset>
<url><loc>https://torre.ai/post/awyZk6ad-scale-nearshoring-marketing-coordinator</loc><lastmod>2026-11-19T20:19:09Z</lastmod></url>
<url><loc>https://torre.ai/post/8wDanQed-acme-diseador-ux-ui-sr</loc><lastmod>2026-11-27T10:00:00Z</lastmod></url>
<url><loc>https://torre.ai/post/KWN1J22r-webedia-mxico-sales-publisher</loc><lastmod>2026-11-26T23:03:56Z</lastmod></url>
<url><loc>https://torre.ai/post/QwejvKjd-viejo-product-designer</loc><lastmod>2026-09-01T00:00:00Z</lastmod></url>
</urlset>"""
EN = """<urlset><url><loc>https://torre.ai/post/JdmMpEqd-esc-product-designer</loc><lastmod>2026-11-28T10:00:00Z</lastmod></url>
<url><loc>https://torre.ai/post/8wDanQed-acme-diseador-ux-ui-sr</loc><lastmod>2026-11-27T10:00:00Z</lastmod></url></urlset>"""
MUNDO = ["United States", "Argentina", "Costa Rica", "Mexico", "Spain"]


def _ficha(titulo="Diseñador UX/UI Sr", paises=("Colombia", "Mexico", "Costa Rica"), remota=True, publicada="2026-11-27",
           hasta="2026-12-27", salario=(16000, 19000)):
    posting = {"@context": "https://schema.org/", "@type": "JobPosting", "title": titulo,
               "description": "<p>Diseña productos digitales para equipos de LATAM.</p>" * 3,
               "datePosted": publicada + "T10:00:00Z", "validThrough": hasta + "T10:00:00Z", "directApply": True,
               "hiringOrganization": {"@type": "Organization", "name": "Acme"},
               "baseSalary": {"@type": "MonetaryAmount", "currency": "USD",
                              "value": {"minValue": salario[0], "maxValue": salario[1], "unitText": "MONTH"}}}
    if remota:
        posting["jobLocationType"] = "TELECOMMUTE"
        posting["applicantLocationRequirements"] = [{"@type": "Country", "name": p} for p in paises]
    else:
        posting["jobLocation"] = [{"@type": "Place", "address": {"addressLocality": "", "addressCountry": "Colombia"}}]
    return "<html><head>" + '<script type="application/ld+json">' + json.dumps(posting) + "</script></head></html>"


class Respuesta:
    def __init__(self, texto, codigo=200):
        self.text, self.status_code = texto, codigo


class Cliente:
    def __init__(self, paginas):
        self.paginas, self.pedidas = paginas, []

    def get(self, url):
        self.pedidas.append(url)
        valor = self.paginas.get(url)
        return valor if isinstance(valor, Respuesta) else Respuesta(valor) if valor is not None else Respuesta("", 404)


MAPA = [{"id": "cargo:pd", "consultas": ["Product Designer"], "exactos": ["Product Designer"], "similares": [],
         "consultas_es": ["Diseñador UX/UI"]},
        {"id": "cargo:mk", "consultas": ["Marketing Coordinator"], "exactos": [], "similares": []}]


def _paginas(**extra):
    return {torre.INDICE: INDICE, "https://torre.ai/sitemap-es-156.xml": ES, "https://torre.ai/sitemap-en-1658.xml": EN,
            "https://torre.ai/post/8wDanQed-acme-diseador-ux-ui-sr": _ficha(),
            "https://torre.ai/post/awyZk6ad-scale-nearshoring-marketing-coordinator":
                _ficha("Marketing Coordinator", paises=MUNDO),
            "https://torre.ai/post/JdmMpEqd-esc-product-designer": _ficha("Product Designer", remota=False), **extra}


def test_solo_sitemaps_de_avisos_recientes_primero_espanol():
    assert torre.sitemaps(INDICE, HOY) == [("https://torre.ai/sitemap-es-156.xml", "es"),
                                           ("https://torre.ai/sitemap-es-155.xml", "es"),
                                           ("https://torre.ai/sitemap-en-1658.xml", "en")]


def test_titulo_de_la_direccion_y_tildes_que_torre_quita():
    assert torre.titulo_de_enlace("https://torre.ai/post/awyZk6ad-scale-nearshoring-marketing-coordinator") == \
        "scale nearshoring marketing coordinator"
    assert torre.titulo_de_enlace("https://torre.ai/search/jobs?q=x") == ""
    # «Diseñador» llega como «diseador»: también coincide con el cargo.
    c = torre.candidatos(torre.entradas(ES), MAPA, HOY)
    assert c == [("https://torre.ai/post/awyZk6ad-scale-nearshoring-marketing-coordinator", "cargo:mk"),
                 ("https://torre.ai/post/8wDanQed-acme-diseador-ux-ui-sr", "cargo:pd")]
    # «sales publisher» no es un cargo buscado y «viejo-product-designer» cambió hace más de 30 días.


def test_ficha_remota_abierta_a_varios_paises_y_sin_salario_de_relleno():
    d = torre.ficha(_ficha(), HOY)
    assert d["ubicacion"] == "Colombia, Mexico, Costa Rica (Remoto)" and d["remoto"] is True
    assert d["empresa"] == "Acme" and d["fecha"] == "2026-11-27" and "USD 16.000 - 19.000 mensual" in d["descripcion"]
    assert "Salario" not in torre.ficha(_ficha(salario=(1, 1000)), HOY)["descripcion"]  # relleno de Torre
    assert "USD 400 mensual" in torre.ficha(_ficha(salario=(400, 0)), HOY)["descripcion"]  # máximo 0 = no dicho
    presencial = torre.ficha(_ficha(remota=False), HOY)
    assert presencial["ubicacion"] == "Colombia" and presencial["remoto"] is None
    assert torre.ficha("<html>sin datos</html>", HOY) is None


def test_buscar_lee_lo_nuevo_con_presupuesto_y_sin_rutas_prohibidas():
    cli = Cliente(_paginas())
    crudas, stats = torre.buscar(cli, MAPA, hoy=HOY, max_fichas=10)
    # Primero español y, dentro de cada sitemap, de la más reciente a la más antigua.
    assert [v["titulo"] for v in crudas] == ["Diseñador UX/UI Sr", "Marketing Coordinator", "Product Designer"]
    assert all(v["fuente"] == "Torre" and v["enlace"].startswith("https://torre.ai/post/") for v in crudas)
    assert stats["candidatas"] == 3 and stats["remotas"] == 2 and stats["sitemaps"] == 2
    assert stats["sitemaps_fallidos"] == 1  # el es-155 no está en la prueba: no detiene nada
    assert not any("/api/" in u or "/search/" in u or "?" in u for u in cli.pedidas)  # robots.txt
    assert cli.pedidas.count("https://torre.ai/post/8wDanQed-acme-diseador-ux-ui-sr") == 1  # repetida en es y en
    # Presupuesto, prioridad y lo que la bodega ya tiene.
    crudas, _ = torre.buscar(Cliente(_paginas()), MAPA, hoy=HOY, max_fichas=1, prioritarias={"cargo:pd"})
    assert [v["titulo"] for v in crudas] == ["Diseñador UX/UI Sr"]
    cli = Cliente(_paginas())
    crudas, stats = torre.buscar(cli, MAPA, hoy=HOY, conocidos={"https://torre.ai/post/8wDanQed-acme-diseador-ux-ui-sr"})
    assert stats["ya_guardadas"] == 1 and "https://torre.ai/post/8wDanQed-acme-diseador-ux-ui-sr" not in cli.pedidas


def test_cerradas_viejas_y_bloqueos():
    paginas = _paginas(**{"https://torre.ai/post/8wDanQed-acme-diseador-ux-ui-sr": _ficha(hasta="2026-11-01"),
                          "https://torre.ai/post/JdmMpEqd-esc-product-designer": _ficha(publicada="2025-11-18")})
    crudas, stats = torre.buscar(Cliente(paginas), MAPA, hoy=HOY)
    assert [v["titulo"] for v in crudas] == ["Marketing Coordinator"]
    assert stats["cerradas"] == 1 and stats["viejas"] == 1  # Torre renueva avisos de hace un año
    bloqueado = {u: Respuesta("", 403) for u in _paginas() if "/post/" in u}
    crudas, stats = torre.buscar(Cliente(_paginas(**bloqueado)), MAPA, hoy=HOY)
    assert crudas == [] and stats["fichas_leidas"] == 0
    cli = Cliente({torre.INDICE: Respuesta("", 503)})
    crudas, stats = torre.buscar(cli, MAPA, hoy=HOY)
    assert crudas == [] and stats["error_indice"] == 503 and len(cli.pedidas) == 1


def test_tope_de_sitemaps_y_ficha_sin_titulo():
    cli = Cliente(_paginas(**{"https://torre.ai/post/8wDanQed-acme-diseador-ux-ui-sr": _ficha(titulo="")}))
    crudas, stats = torre.buscar(cli, MAPA, hoy=HOY, max_sitemaps=1)
    assert stats["sitemaps"] == 1 and "https://torre.ai/sitemap-en-1658.xml" not in cli.pedidas
    assert [v["titulo"] for v in crudas] == ["Marketing Coordinator"]  # sin título no se inventa con la dirección


def test_sin_presupuesto_o_sin_tiempo_no_pide_nada():
    cli = Cliente(_paginas())
    assert torre.buscar(cli, MAPA, hoy=HOY, max_fichas=0)[0] == []
    assert torre.buscar(cli, MAPA, hoy=HOY, limite_segundos=0)[0] == []
    assert cli.pedidas == []


def test_torre_es_un_portal_donde_se_postula():
    from buscador import enlaces
    assert enlaces.sirve("https://torre.ai/post/awyZk6ad-scale-nearshoring-marketing-coordinator")


def test_la_bodega_la_conecta_con_su_presupuesto(monkeypatch, tmp_path):
    from buscador import bodega
    from buscador.fuentes import (ats, computrabajo, elempleo, getonbrd, indeed, linkedin_apify, linkedin_publico,
                                  remotos, sitemaps_empleo)
    for modulo in (linkedin_publico, indeed, linkedin_apify, computrabajo, elempleo, sitemaps_empleo, getonbrd):
        monkeypatch.setattr(modulo, "buscar", lambda *a, **k: ([], {}))  # sin red
    monkeypatch.setattr(getonbrd, "catalogo", lambda *a, **k: ([], {}))
    monkeypatch.setattr(remotos, "buscar", lambda *a, **k: ([], [], {}))
    monkeypatch.setattr(ats, "buscar", lambda *a, **k: ([], set(), {}))
    monkeypatch.setattr(ats, "descubrir", lambda *a, **k: ([], 0))
    llamadas = []
    monkeypatch.setattr(torre, "buscar", lambda *a, **k: (llamadas.append(k) or ([], {"avisos": 0})))
    cfg = bodega.config()
    assert cfg["presupuestos"]["torre_fichas"] > 0 and bodega.PRUEBA["torre_fichas"] <= 4
    for clave in list(cfg["presupuestos"]):
        if clave.endswith("busquedas") or clave.endswith("fichas") or clave.endswith("paginas"):
            cfg["presupuestos"][clave] = 0
    cfg["presupuestos"].update(torre_fichas=3, minutos_por_fuente=0)
    previas = [{"enlace": "https://torre.ai/post/x1234567-a", "fuente": "Torre"}, {"enlace": "https://otro", "fuente": "X"},
               {"enlace": "https://www.linkedin.com/jobs/view/1", "fuente": "LinkedIn", "fuentes": ["LinkedIn", "Torre"],
                "_enlaces": ["https://torre.ai/post/y1234567-b"]}]
    _, _, _, salud = bodega.recoger(cfg, {}, HOY, tmp_path, solo_mapa=MAPA, previas=previas)
    assert llamadas and llamadas[0]["max_fichas"] == 3 and "https://torre.ai/post/x1234567-a" in llamadas[0]["conocidos"]
    assert "https://torre.ai/post/y1234567-b" in llamadas[0]["conocidos"]  # unida con otra fuente
    assert "https://otro" not in llamadas[0]["conocidos"]
    assert "Torre" in salud

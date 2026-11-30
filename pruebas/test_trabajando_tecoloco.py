"""P-21.22: Trabajando.com (Chile) y Tecoloco (Centroamérica y República Dominicana) sin red, con sitemaps y fichas
recortadas como las reales (sitemap de ofertas + `JobPosting`, igual que Hireline y Magneto)."""
import json

from buscador.fuentes import jobposting, sitemaps_empleo as se

HOY = "2026-11-30"
SITEMAP_TR = """<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://www.trabajando.cl/trabajo/6156507-ejecutivo-a-de-ventas-inmobiliaria</loc><lastmod>2026-11-30</lastmod></url>
<url><loc>https://www.trabajando.cl/trabajo/6154039-disenador-ux-ui-santiago</loc><lastmod>2026-11-30</lastmod></url>
<url><loc>https://www.trabajando.cl/trabajo/5900001-disenador-ux-senior</loc><lastmod>2026-09-01</lastmod></url>
</urlset>"""
# El sitemap de Tecoloco no trae fecha y no viene en orden: el número del aviso dice cuál es más nuevo.
SITEMAP_TC_SV = """<?xml version="1.0" encoding="UTF-8"?><urlset>
<url><loc>https://www.tecoloco.com.sv/1118313/disenador-ux.aspx</loc><changefreq>always</changefreq></url>
<url><loc>https://www.tecoloco.com.sv/1131084/desarrollador-frontend.aspx</loc></url>
<url><loc>https://www.tecoloco.com.sv/1129585/auxiliar-de-bodega.aspx</loc></url>
</urlset>"""
SITEMAP_TC_GT = """<urlset><url><loc>https://www.tecoloco.com.gt/1130001/disenador-de-producto.aspx</loc></url></urlset>"""


def _ficha(titulo, pais="CL", ciudad="Vitacura", empresa="Empresa", publicada="2026-11-30", hasta="2027-01-23",
           salario=None):
    posting = {"@context": "https://schema.org/", "@type": "JobPosting", "title": titulo,
               "description": "<p>Funciones y requisitos del cargo para el equipo.</p>" * 6,
               "datePosted": publicada, "validThrough": hasta, "directApply": True,
               "hiringOrganization": {"@type": "Organization", "name": empresa},
               "jobLocation": {"@type": "Place", "address": {"@type": "PostalAddress", "addressLocality": ciudad,
                                                             "addressCountry": pais}}}
    if salario:
        posting["baseSalary"] = salario
    return '<html><script type="application/ld+json">' + json.dumps(posting) + "</script></html>"


class Respuesta:
    def __init__(self, texto, codigo=200):
        self.text, self.status_code = texto, codigo


class Cliente:
    def __init__(self, paginas):
        self.paginas, self.pedidas = paginas, []

    def get(self, url):
        self.pedidas.append(url)
        return Respuesta(self.paginas[url]) if url in self.paginas else Respuesta("", 404)


MAPA = [{"id": "cargo:pd", "consultas": ["Product Designer"], "exactos": ["Product Designer"], "similares": [],
         "consultas_es": ["Diseñador UX", "Diseñador UX/UI", "Diseñador de Producto"]},
        {"id": "cargo:fe", "consultas": ["Frontend Developer"], "exactos": ["Desarrollador Frontend"], "similares": []}]


def test_titulo_de_la_direccion_de_trabajando_y_tecoloco():
    assert se.titulo_de_enlace("https://www.trabajando.cl/trabajo/6154039-disenador-ux-ui-santiago") == \
        "disenador ux ui santiago"
    assert se.titulo_de_enlace("https://www.trabajando.cl/trabajo/6155293--b707-guardia-de-seguridad") == \
        "b707 guardia de seguridad"
    assert se.titulo_de_enlace("https://www.tecoloco.com.sv/1130968/jefe-de-credito-y-cobro.aspx") == \
        "jefe de credito y cobro"


def test_trabajando_solo_lo_reciente_que_nombra_un_cargo():
    c = se.candidatos(se.entradas(SITEMAP_TR), MAPA, HOY, "/trabajo/")
    assert c == [("https://www.trabajando.cl/trabajo/6154039-disenador-ux-ui-santiago", "cargo:pd")]
    # el de septiembre pasa los 30 días y «ejecutivo de ventas» no es un cargo de este mapa


def test_tecoloco_sin_fecha_va_del_aviso_mas_nuevo_al_mas_viejo():
    c = se.candidatos(se.entradas(SITEMAP_TC_SV), MAPA, HOY, ".aspx")
    assert [e for e, _ in c] == ["https://www.tecoloco.com.sv/1131084/desarrollador-frontend.aspx",
                                 "https://www.tecoloco.com.sv/1118313/disenador-ux.aspx"]


def test_ficha_de_tecoloco_con_pais_escrito_y_salario_sin_periodo_no_inventa():
    salario = {"@type": "MonetaryAmount", "currency": "USD", "value": {"minValue": "600", "maxValue": "750"}}
    d = jobposting.ficha(_ficha("Diseñador UX", pais="El Salvador", ciudad="San Salvador", empresa="Confidencial",
                                publicada="2026-11-30T14:41:45.0000000-06:00",
                                hasta="2027-01-14T00:00:00.0000000-06:00", salario=salario), HOY, "SV")
    assert d["ubicacion"] == "San Salvador, El Salvador" and d["remoto"] is None
    assert d["fecha"] == "2026-11-30" and not d["cerrada"]
    assert "USD" not in d["descripcion"]  # sin periodo (mensual, anual…) el salario no se afirma


def test_buscar_tecoloco_intercala_paises_y_respeta_el_presupuesto():
    paginas = {"https://www.tecoloco.com.sv/empleos.xml": SITEMAP_TC_SV,
               "https://www.tecoloco.com.gt/empleos.xml": SITEMAP_TC_GT,
               "https://www.tecoloco.com.sv/1131084/desarrollador-frontend.aspx":
                   _ficha("Desarrollador Frontend", pais="El Salvador", ciudad="San Salvador"),
               "https://www.tecoloco.com.sv/1118313/disenador-ux.aspx":
                   _ficha("Diseñador UX", pais="El Salvador", ciudad="San Salvador"),
               "https://www.tecoloco.com.gt/1130001/disenador-de-producto.aspx":
                   _ficha("Diseñador de Producto", pais="Guatemala", ciudad="Ciudad Guatemala")}
    cli = Cliente(paginas)
    crudas, stats = se.buscar(cli, "Tecoloco", MAPA, hoy=HOY, max_fichas=2)
    # sin intercalar, las dos fichas serían de El Salvador
    assert [v["ubicacion"] for v in crudas] == ["San Salvador, El Salvador", "Ciudad Guatemala, Guatemala"]
    assert all(v["fuente"] == "Tecoloco" for v in crudas)
    assert stats["candidatas"] == 3 and stats["sitemaps_fallidos"] == 4  # HN, NI, CR y DO no están en la prueba
    assert not any("?" in u for u in cli.pedidas)


def test_buscar_trabajando_quita_las_cerradas():
    paginas = {"https://www.trabajando.cl/sitemap-ofertas.xml": SITEMAP_TR,
               "https://www.trabajando.cl/trabajo/6154039-disenador-ux-ui-santiago":
                   _ficha("Diseñador UX/UI", hasta="2026-11-29")}
    crudas, stats = se.buscar(Cliente(paginas), "Trabajando", MAPA, hoy=HOY, max_fichas=10)
    assert crudas == [] and stats["cerradas"] == 1


def test_los_dos_son_portales_donde_se_postula_y_el_panel_los_muestra():
    from buscador import enlaces
    from panel.ejecutor import fuentes_en
    for url in ("https://www.trabajando.cl/trabajo/6154039-disenador-ux-ui-santiago",
                "https://www.tecoloco.com.sv/1130968/jefe-de-credito-y-cobro.aspx",
                "https://www.tecoloco.co.cr/1130990/asesor.aspx", "https://www.tecoloco.com.do/1130934/cajero.aspx"):
        assert enlaces.tipo(url) == "portal" and enlaces.sirve(url), url
    assert "Trabajando" in fuentes_en("CL")
    assert all("Tecoloco" in fuentes_en(p) for p in ("SV", "GT", "HN", "NI", "CR", "DO"))


def test_el_numero_del_aviso_y_no_una_cifra_del_titulo():
    assert se._numero("https://hireline.io/mx/empleos/disenador-ux-ui-remoto/115001") == 115001
    assert se._numero("https://www.magneto365.com/co/empleos/vendedor-2500000-pesos-1121717") == 1121717
    assert se._numero("https://www.trabajando.cl/trabajo/6155881-conductor-clase-b-700-000-liquidos") == 6155881
    assert se._numero("https://www.tecoloco.com.sv/1130968/jefe-de-credito-y-cobro.aspx") == 1130968
    assert se._numero("https://www.trabajando.cl/trabajo/sin-numero") == 0


def test_con_fecha_manda_la_fecha_y_el_numero_solo_desempata():
    # Hireline y Magneto traen fecha: el aviso de número mayor pero más viejo sigue detrás (como antes de la P-21.22).
    xml = """<urlset>
<url><loc>https://hireline.io/mx/empleos/disenador-ux/999999</loc><lastmod>2026-11-20</lastmod></url>
<url><loc>https://hireline.io/mx/empleos/disenador-ux-ui/100001</loc><lastmod>2026-11-29</lastmod></url>
<url><loc>https://hireline.io/mx/empleos/disenador-ux-senior/100002</loc><lastmod>2026-11-29</lastmod></url>
</urlset>"""
    assert [e for e, _ in se.candidatos(se.entradas(xml), MAPA, HOY, "/empleos/")] == [
        "https://hireline.io/mx/empleos/disenador-ux-senior/100002",
        "https://hireline.io/mx/empleos/disenador-ux-ui/100001",
        "https://hireline.io/mx/empleos/disenador-ux/999999"]

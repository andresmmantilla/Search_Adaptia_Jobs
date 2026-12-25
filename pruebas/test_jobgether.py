"""P-21.9: Jobgether (agregador de la lista blanca) sin red: solo descubre; se entrega el original con sus datos."""
import html
import json

from buscador.fuentes import jobgether

HOY = "2026-11-30"
OFERTA = "https://jobgether.com/offer/{}-asesor-remoto"
PANDAPE = "https://acme.pandape.computrabajo.com/Detail/{}"


def _aviso(n, titulo="Analista de datos remoto", empresa="Acme S.A.C.", fecha="2026-11-29"):
    ident = f"{n:024x}"
    return {"id": ident, "title": titulo, "company": empresa, "url": OFERTA.format(ident),
            "location": "Anywhere", "remote": "Full Remote", "postedAt": fecha + "T10:00:00Z"}


def _ficha_jobgether(apply_url, easy=False):
    datos = html.escape(json.dumps({"applyUrl": apply_url, "isEasyApply": easy, "_id": "x"}), quote=True)
    posting = {"@type": "JobPosting", "title": "Analista de datos remoto",
               "description": "<p>This a Full Remote job, the offer is available from: Anywhere</p> <p>"
                              "<p>Buscamos analistas con experiencia en SQL.</p>"
                              "NoneThis offer from \"Acme\" has been enriched by <a href=\"/\">Jobgether.com</a> and "
                              "got a 0% flex score.</p>"}
    return (f'<html><script type="application/ld+json">{json.dumps(posting)}</script>'
            f'<body data-user="{{}}" data-offer="{datos}"></body></html>')


def _original(pais="PE", publicada="2026-11-29", hasta=""):
    posting = {"@context": "https://schema.org", "@type": "JobPosting", "title": "Analista de datos remoto",
               "description": "<p>Atención a clientes de telefonía desde casa.</p>" * 3, "datePosted": publicada,
               "hiringOrganization": {"@type": "Organization", "name": "Acme"}, "jobLocationType": "TELECOMMUTE",
               "jobLocation": {"@type": "Place", "address": {"addressLocality": "Lima", "addressCountry": pais}}}
    if hasta:
        posting["validThrough"] = hasta
    # Pandapé escribe el «+» del tipo como entidad HTML.
    return f'<html><script type="application/ld&#x2B;json">{json.dumps(posting)}</script></html>'


class Respuesta:
    def __init__(self, texto="", codigo=200, url=""):
        self.text, self.status_code, self.url = texto, codigo, url


class Cliente:
    def __init__(self, paginas, api):
        self.paginas, self.api, self.pedidas = paginas, api, []

    def json(self, url, params=None):
        self.pedidas.append((url, (params or {}).get("keyword")))
        return self.api.get((params or {}).get("keyword"))

    def get(self, url):
        self.pedidas.append(url)
        valor = self.paginas.get(url)
        if isinstance(valor, Respuesta):
            return Respuesta(valor.text, valor.status_code, valor.url or url)
        return Respuesta(valor, 200, url) if valor is not None else Respuesta("", 404, url)


def _mundo(*avisos, paginas=None):
    pags = {}
    for a in avisos:
        n = a["id"][-6:]
        pags[a["url"]] = _ficha_jobgether(PANDAPE.format(n) + "?utm_source=Jobgether&utm_medium=website")
        pags[PANDAPE.format(n)] = _original()
    pags.update(paginas or {})
    return Cliente(pags, {"asesor": {"jobs": list(avisos)}})


def test_entrega_el_original_con_los_datos_del_original_nunca_jobgether():
    a = _aviso(1)
    crudas, stats = jobgether.buscar(_mundo(a), ["asesor"], hoy=HOY, max_fichas=10)
    assert len(crudas) == 1
    v = crudas[0]
    assert v["enlace"] == PANDAPE.format(a["id"][-6:])  # sin los parámetros de seguimiento de Jobgether
    assert "jobgether" not in v["enlace"] and v["fuente"] == "Jobgether"
    assert "Perú" in v["ubicacion"] and "Anywhere" not in v["ubicacion"]  # el país sale del original
    assert v["fecha"] == "2026-11-29" and v["remoto"] is True
    assert stats["descubiertos"] == 1 and stats["originales"] == 1 and stats["entregables"] == 1


def test_variantes_repetidas_tope_por_empresa_viejas_y_sin_cargo():
    avisos = [_aviso(1), _aviso(2), _aviso(3, titulo="Desarrollador backend"), _aviso(4, titulo="Ejecutivo de cuenta"),
              _aviso(5, titulo="Asistente administrativo"), _aviso(6, empresa="Otra", fecha="2026-09-01"),
              _aviso(7, titulo="Zzz qwerty", empresa="Otra")]
    elegidos, descartes = jobgether.elegir(avisos, HOY, 30, tope_empresa=3)
    assert [j["id"] for j, _ in elegidos] == [avisos[0]["id"], avisos[2]["id"], avisos[3]["id"]]
    assert descartes == {"viejas": 1, "sin_cargo": 1, "repetidas": 1, "tope_empresa": 1}


def test_sin_original_postulacion_interna_agregador_o_login_se_descarta():
    a, b, c, d = _aviso(1), _aviso(2, titulo="Ejecutivo de cuenta"), _aviso(3, titulo="Asistente administrativo"), \
        _aviso(4, titulo="Diseñador UX/UI", empresa="Otra")
    login = "https://secure.computrabajo.com/Account/Login"
    paginas = {a["url"]: _ficha_jobgether("https://jobgether.com/offer/x", easy=True),
               b["url"]: _ficha_jobgether("https://es.jooble.org/desc/1"),
               c["url"]: _ficha_jobgether("https://pe.computrabajo.com/ofertas-de-trabajo/oferta-1"),
               "https://pe.computrabajo.com/ofertas-de-trabajo/oferta-1": Respuesta("<html></html>", 200, login),
               PANDAPE.format(d["id"][-6:]): Respuesta("", 410)}
    crudas, stats = jobgether.buscar(_mundo(a, b, c, d, paginas=paginas), ["asesor"], hoy=HOY, max_fichas=10)
    assert crudas == []
    assert stats["descartadas"]["sin_original"] == 2 and stats["descartadas"]["pide_registro"] == 1
    assert stats["descartadas"]["original_caido"] == 1


def test_original_cerrado_o_viejo_y_sin_jobposting():
    a, b, c = _aviso(1), _aviso(2, titulo="Ejecutivo de cuenta"), _aviso(3, titulo="Asistente administrativo")
    paginas = {PANDAPE.format(a["id"][-6:]): _original(hasta="2026-11-01"),
               PANDAPE.format(b["id"][-6:]): _original(publicada="2026-09-01"),
               PANDAPE.format(c["id"][-6:]): "<html>sin datos estructurados</html>"}
    crudas, stats = jobgether.buscar(_mundo(a, b, c, paginas=paginas), ["asesor"], hoy=HOY, max_fichas=10)
    assert stats["descartadas"]["original_cerrado"] == 1 and stats["descartadas"]["original_viejo"] == 1
    assert len(crudas) == 1 and stats["sin_jobposting"] == 1
    v = crudas[0]
    assert v["ubicacion"] == "" and v["remoto"] is None and v["fecha"] == ""  # no se toma de Jobgether
    assert "Buscamos analistas" in v["descripcion"]  # el texto del empleador que copia la ficha
    assert "available from" not in v["descripcion"] and "Jobgether" not in v["descripcion"]
    assert not v["descripcion"].endswith("None")


def test_cache_y_conocidos_no_reabren_ni_releen():
    a = _aviso(1)
    cache = {}
    cli = _mundo(a)
    jobgether.buscar(cli, ["asesor"], hoy=HOY, cache=cache)
    assert cache[a["id"]] == [PANDAPE.format(a["id"][-6:]), HOY]
    cli2 = _mundo(a)
    crudas, stats = jobgether.buscar(cli2, ["asesor"], hoy=HOY, cache=cache)
    assert crudas == [] and stats["descartadas"]["ya_abiertas"] == 1 and a["url"] not in cli2.pedidas
    cli3 = _mundo(a)
    crudas, stats = jobgether.buscar(cli3, ["asesor"], hoy=HOY, cache={},
                                     conocidos=frozenset({PANDAPE.format(a["id"][-6:])}))
    assert crudas == [] and stats["descartadas"]["ya_en_bodega"] == 1
    assert PANDAPE.format(a["id"][-6:]) not in cli3.pedidas
    viejo = {"z": ["", "2026-09-01"]}
    jobgether.buscar(_mundo(a), ["asesor"], hoy=HOY, cache=viejo)
    assert "z" not in viejo  # la memoria se poda sola


def test_bloqueos_seguidos_detienen_sin_averia_y_presupuesto():
    avisos = [_aviso(i, titulo=t, empresa=f"Empresa {i}") for i, t in enumerate(
        ["Analista de datos", "Ejecutivo de cuenta", "Asistente administrativo", "Diseñador UX/UI",
         "Desarrollador backend"], start=1)]
    paginas = {a["url"]: Respuesta("", 429) for a in avisos}
    crudas, stats = jobgether.buscar(_mundo(*avisos, paginas=paginas), ["asesor"], hoy=HOY)
    assert crudas == [] and stats["descartadas"]["bloqueos"] == 4  # al cuarto seguido para
    assert jobgether.buscar(_mundo(*avisos), ["asesor"], hoy=HOY, max_fichas=0)[0] == []
    assert jobgether.buscar(_mundo(*avisos), ["asesor"], hoy=HOY, limite_segundos=0)[0] == []
    crudas, stats = jobgether.buscar(_mundo(*avisos), ["asesor"], hoy=HOY, max_fichas=2)
    assert stats["fichas_leidas"] == 2


def test_api_caida_no_tumba_la_fuente():
    cli = Cliente({}, {})
    crudas, stats = jobgether.buscar(cli, ["asesor", "agente"], hoy=HOY)
    assert crudas == [] and stats["consultas_fallidas"] == 2 and stats["avisos"] == 0


def test_jobgether_e_ixdf_nunca_se_entregan():
    from buscador import enlaces
    for url in ("https://jobgether.com/offer/abc", "https://ixdf.org/jobs/x", "https://www.interaction-design.org/jobs"):
        assert not enlaces.sirve(url)
    assert enlaces.sirve(PANDAPE.format(1))


def test_la_bodega_la_conecta_con_su_presupuesto(monkeypatch, tmp_path):
    from buscador import bodega, familias
    from buscador.fuentes import (ats, computrabajo, elempleo, getonbrd, indeed, linkedin_apify, linkedin_publico,
                                  remotos, sitemaps_empleo, torre)
    for modulo in (linkedin_publico, indeed, linkedin_apify, computrabajo, elempleo, sitemaps_empleo, getonbrd, torre):
        monkeypatch.setattr(modulo, "buscar", lambda *a, **k: ([], {}))  # sin red
    monkeypatch.setattr(getonbrd, "catalogo", lambda *a, **k: ([], {}))
    monkeypatch.setattr(remotos, "buscar", lambda *a, **k: ([], [], {}))
    monkeypatch.setattr(ats, "buscar", lambda *a, **k: ([], set(), {}))
    monkeypatch.setattr(ats, "descubrir", lambda *a, **k: ([], 0))
    llamadas = []
    monkeypatch.setattr(jobgether, "buscar", lambda *a, **k: (llamadas.append((a, k)) or ([], {"avisos": 0})))
    cfg = bodega.config()
    # P-24.2 (24 dic): apagado en config.yaml (ficha con desafío de Cloudflare); el código sigue listo para reactivarlo.
    assert cfg["presupuestos"]["jobgether_fichas"] == 0 and bodega.PRUEBA["jobgether_fichas"] <= 4
    assert cfg["jobgether"]["consultas"] and cfg["jobgether"]["tope_empresa"] >= 1
    for clave in list(cfg["presupuestos"]):
        if clave.endswith("busquedas") or clave.endswith("fichas") or clave.endswith("paginas"):
            cfg["presupuestos"][clave] = 0
    cfg["presupuestos"].update(jobgether_fichas=3, minutos_por_fuente=0)
    previas = [{"enlace": "https://www.linkedin.com/jobs/view/1", "enlace_directo": PANDAPE.format(9) + "?utm_source=x",
                "fuente": "LinkedIn"}]
    estado = {}
    _, _, _, salud = bodega.recoger(cfg, estado, HOY, tmp_path, solo_mapa=familias.mapa()[:3], previas=previas)
    (args, k), = llamadas
    assert k["max_fichas"] == 3 and PANDAPE.format(9) in k["conocidos"] and k["cache"] is estado["jobgether"]
    assert args[1] == cfg["jobgether"]["consultas"]
    assert "Jobgether" in salud


def test_caida_pasajera_del_original_se_reintenta_y_la_ficha_sin_parametros():
    a = dict(_aviso(1), url=OFERTA.format(f"{1:024x}") + "?utm_source=api")
    pagina = OFERTA.format(f"{1:024x}")
    cli = _mundo(a, paginas={pagina: _ficha_jobgether(PANDAPE.format("000001")),
                             PANDAPE.format("000001"): Respuesta("", 503)})
    cache = {}
    crudas, stats = jobgether.buscar(cli, ["asesor"], hoy=HOY, cache=cache)
    assert pagina in cli.pedidas and a["url"] not in cli.pedidas  # robots.txt: /offer/ sin parámetros
    assert crudas == [] and stats["descartadas"]["original_caido"] == 1 and cache == {}  # no es cierre
    cache = {"x": ["", None], "y": "roto"}
    jobgether.buscar(_mundo(_aviso(2)), ["asesor"], hoy=HOY, cache=cache)
    assert "x" not in cache and "y" not in cache  # un estado raro no tumba la fuente

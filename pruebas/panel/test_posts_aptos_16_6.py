"""P-16.6 (idea de Oscar, 28 nov): que de los posts traídos sirvan más, completando GRATIS lo que les falta.

Sin red ni Apify de verdad (lectores y clientes falsos): enlaces lnkd.in expandidos, ficha enlazada con JobPosting que
entra con todos sus datos, ficha ya en el catálogo (el post sobra), portal de la empresa (Greenhouse) con caché por
empresa, lista de vacantes convertida en fichas formales y la flexibilidad con salvaguarda del lugar."""
import json

from buscador import apify, contrato, posts_completar as pc, vacante
from buscador.fuentes import publicaciones_apify as pa
from panel import afinidad
from panel.repositorio import configuracion_demo, hoy
from pruebas.panel.test_posts import BUENO, VALIDAS, ClientePosts, _post

ACTOR = "harvestapi/linkedin-post-search"
DESC = ("Diseñarás flujos de producto de punta a punta con Figma, investigación con usuarios y sistemas de diseño. "
        "Trabajarás con producto e ingeniería en un equipo distribuido. ") * 3
FICHA_GH = ('<script type="application/ld+json">' + json.dumps({
    "@type": "JobPosting", "title": "Senior Product Designer", "description": DESC, "datePosted": hoy(),
    "hiringOrganization": {"name": "Rappi"}, "jobLocationType": "TELECOMMUTE",
    "applicantLocationRequirements": [{"@type": "Country", "name": "Colombia"}]}) + "</script>")
INTERSTICIAL = ('<a class="artdeco-button" data-tracking-control-name="external_url_click" data-tracking-will-navigate '
                'href="https://job-boards.greenhouse.io/rappi/jobs/123">ir</a>')


def _buscar(items, completador, cliente=None):
    return pa.buscar_posts(cliente or ClientePosts(items), ACTOR, ["q"], VALIDAS, hoy(), token="ficticio",
                           control_gasto=apify.Presupuesto({}, hoy()), completador=completador)


def _completador(catalogo=(), leer_corto=None, leer_ficha=None, cliente=None, **k):
    return pc.Completador(cliente, list(catalogo), hoy(), leer_corto=leer_corto, leer_ficha=leer_ficha, **k)


# ── a) Gratis con lo que trae el post ──────────────────────────────────────────────────────────────────────────────

def test_destino_de_lnkd_in_y_solo_ese_dominio():
    assert pc.destino_corto(INTERSTICIAL) == "https://job-boards.greenhouse.io/rappi/jobs/123"
    assert pc.destino_corto("<html>sin enlace</html>") == ""
    leidos = []
    destinos = pc.expandir("Postula: https://lnkd.in/eAbC123 y https://lnkd.in/eAbC123 o https://otro.example/x",
                           lambda u: leidos.append(u) or "https://job-boards.greenhouse.io/rappi/jobs/123")
    assert leidos == ["https://lnkd.in/eAbC123"] and destinos == ["https://job-boards.greenhouse.io/rappi/jobs/123"]
    # El lector real nunca sale de lnkd.in.
    assert pc.leer_corto_http(None)("https://otro.example/x") == ""


def test_post_con_lnkd_a_una_ficha_entra_como_ficha_formal_con_todos_sus_datos():
    item = _post(BUENO + " Postula aquí: https://lnkd.in/eAbC123")
    leidas = []
    comp = _completador(leer_corto=lambda u: "https://job-boards.greenhouse.io/rappi/jobs/123",
                        leer_ficha=lambda u: leidas.append(u) or FICHA_GH)
    formales, posts, stats = _buscar([item], comp)
    assert posts == [] and len(formales) == 1 and leidas == ["https://job-boards.greenhouse.io/rappi/jobs/123"]
    f = formales[0]
    assert (f["titulo"], f["empresa"], f["enlace"]) == ("Senior Product Designer", "Rappi", leidas[0])
    assert f["ubicacion"] == "Colombia (Remoto)" and f["remoto"] is True and f["fecha"] == hoy()
    assert stats["completados"] == {"enlaces_cortos_expandidos": 1, "ficha_enlazada": 1}
    # La ficha formal entra como vacante normal (la comprobación del enlace es la de siempre).
    assert vacante.crear(f["titulo"], f["empresa"], f["enlace"], f["fuente"], f["ubicacion"], f["descripcion"],
                         f["fecha"], f["remoto"], hoy=hoy())


def test_ficha_enlazada_de_otro_cargo_cerrada_o_de_dominio_desconocido_no_sirve():
    otro = FICHA_GH.replace("Senior Product Designer", "Backend Engineer")
    cerrada = FICHA_GH.replace('"datePosted"', '"validThrough": "2000-01-01", "datePosted"')
    for html in (otro, cerrada):
        assert pc.ficha_enlazada(["https://job-boards.greenhouse.io/rappi/jobs/1"], "Product Designer", "Rappi",
                                 VALIDAS, hoy(), lambda u, h=html: h) is None
    leidas = []
    assert pc.ficha_enlazada(["https://sitio-cualquiera.example/empleo"], "Product Designer", "Rappi", VALIDAS,
                             hoy(), lambda u: leidas.append(u) or FICHA_GH) is None
    assert leidas == []  # lista fija de dominios: nada de sitios arbitrarios


def test_lista_de_vacantes_aporta_sus_fichas_formales_y_nunca_el_post():
    lista = _post(BUENO + " https://a.example/1 https://b.example/2 https://c.example/3 "
                          "https://job-boards.greenhouse.io/rappi/jobs/9")
    comp = _completador(leer_ficha=lambda u: FICHA_GH if "greenhouse" in u else None)
    formales, posts, stats = _buscar([lista], comp)
    assert posts == [] and [f["enlace"] for f in formales] == ["https://job-boards.greenhouse.io/rappi/jobs/9"]
    assert stats["completados"]["fichas_de_listas"] == 1 and "lista de vacantes de terceros" not in stats["descartadas"]
    # Sin fichas legibles, sigue descartada como antes.
    _, _, stats = _buscar([lista], _completador(leer_ficha=lambda u: None))
    assert stats["descartadas"] == {"lista de vacantes de terceros": 1}


# ── b) Gratis por la empresa ───────────────────────────────────────────────────────────────────────────────────────

def test_la_ficha_ya_esta_en_el_catalogo_y_el_post_sobra():
    catalogo = [{"titulo": "Product Designer Sr", "empresa": "Rappi S.A.S.", "visto_ultima_vez": hoy()}]
    formales, posts, stats = _buscar([_post(BUENO)], _completador(catalogo))
    assert formales == [] and posts == [] and stats["completados"] == {"ficha_en_catalogo": 1}
    assert stats["descartadas"] == {"ficha formal ya en el catálogo": 1}
    # Si el post dice su país y la ficha del catálogo es de otro, no es la misma vacante: el post sigue.
    en_ar = [{"titulo": "Product Designer", "empresa": "Rappi", "visto_ultima_vez": hoy(), "paises": ["AR"]}]
    assert len(_buscar([_post(BUENO)], _completador(en_ar))[1]) == 1
    # Una ficha vieja (vista hace más de 7 días) o de otro cargo no cuenta: el post sigue.
    viejo = [{"titulo": "Product Designer", "empresa": "Rappi", "visto_ultima_vez": "2000-01-01"},
             {"titulo": "QA Analyst", "empresa": "Rappi", "visto_ultima_vez": hoy()}]
    assert len(_buscar([_post(BUENO)], _completador(viejo))[1]) == 1


class ClientePortal:
    """Greenhouse falso: un tablero para «rappi»; lo demás, 404."""

    def __init__(self):
        self.pedidos = []
        self.tablero = {"jobs": [{"title": "Product Designer", "absolute_url": "https://job-boards.greenhouse.io/rappi/jobs/7",
                                  "location": {"name": "Remote - LATAM"}, "first_published": hoy() + "T00:00:00Z",
                                  "content": DESC},
                                 {"title": "Data Engineer", "absolute_url": "https://job-boards.greenhouse.io/rappi/jobs/8",
                                  "location": {"name": "Bogotá"}, "content": DESC}]}

    def get(self, url, **k):
        self.pedidos.append(url)
        ok = "boards-api.greenhouse.io/v1/boards/rappi/" in url
        return type("R", (), {"status_code": 200 if ok else 404, "json": lambda s: self.tablero})()

    def json(self, url, **k):
        self.pedidos.append(url)
        return self.tablero if "boards-api.greenhouse.io/v1/boards/rappi/" in url else None


def test_portal_de_la_empresa_aporta_la_ficha_del_mismo_cargo_y_se_recuerda():
    portal = ClientePortal()
    cache = {}
    comp = _completador(cliente=portal, cache=cache)
    formales, posts, stats = _buscar([_post(BUENO)], comp)
    assert posts == [] and [f["enlace"] for f in formales] == ["https://job-boards.greenhouse.io/rappi/jobs/7"]
    assert formales[0]["fuente"].startswith("Portales de empresas") and formales[0]["ubicacion"] == "Remote - LATAM"
    assert stats["completados"] == {"empresas_probadas": 1, "ficha_en_portal": 1}
    # La caché guarda el portal y una huella (no el nombre) de la empresa; mañana no se vuelve a probar.
    assert list(cache.values()) == [{"fecha": hoy(), "sistema": "greenhouse", "slug": "rappi"}]
    assert "Rappi" not in json.dumps(list(cache))
    portal.pedidos.clear()
    _buscar([_post(BUENO)], _completador(cliente=portal, cache=cache))
    assert all("/boards/rappi/jobs" in u for u in portal.pedidos)  # solo el tablero, sin pruebas


def test_empresa_sin_portal_se_recuerda_y_el_tope_de_pruebas_se_respeta():
    portal = ClientePortal()
    cache = {}
    otra = _post(BUENO, author={"name": "X", "info": "Recruiter at Empresa Sin Portal", "type": "profile",
                                "linkedinUrl": "https://www.linkedin.com/in/x"})
    _, posts, stats = _buscar([otra], _completador(cliente=portal, cache=cache))
    assert len(posts) == 1 and list(cache.values()) == [{"fecha": hoy()}]
    portal.pedidos.clear()
    _, posts, _ = _buscar([otra], _completador(cliente=portal, cache=cache, max_empresas=0))
    assert len(posts) == 1 and portal.pedidos == []


def test_cache_de_empresas_caduca_a_los_30_dias(tmp_path):
    pc.guardar_cache(tmp_path, {"a": {"fecha": "2000-01-01"}, "b": {"fecha": hoy(), "sistema": "lever", "slug": "b"}})
    assert pc.leer_cache(tmp_path, hoy()) == {"b": {"fecha": hoy(), "sistema": "lever", "slug": "b"}}
    assert pc.leer_cache(tmp_path / "no-existe", hoy()) == {}


def test_sin_completador_todo_sigue_como_antes():
    formales, posts, stats = pa.buscar_posts(ClientePosts([_post(BUENO)]), ACTOR, ["q"], VALIDAS, hoy(),
                                             token="ficticio", control_gasto=apify.Presupuesto({}, hoy()))
    assert formales == [] and len(posts) == 1 and "completados" not in stats


# ── Flexibilidad con salvaguarda ───────────────────────────────────────────────────────────────────────────────────

def _post_de(texto):
    v, motivo = pa.a_vacante(_post(texto + " " + DESC), VALIDAS, hoy())
    assert motivo == ""
    p = vacante.crear_post(v["titulo"], v["empresa"], v["enlace"], v["ubicacion"], v["descripcion"], v["fecha"],
                           v["remoto"], v["contacto"], hoy())
    p.update(ubicacion_sin_confirmar=v["ubicacion_sin_confirmar"], ubicacion_deducida=v["ubicacion_deducida"])
    return p


def test_remote_us_es_estados_unidos_no_sin_confirmar():
    for texto in ("Estamos contratando Product Designer (Remote - US). Envíame tu CV por DM.",
                  "Buscamos Product Designer, US-based, remoto. Envíame tu CV por DM."):
        p = _post_de(texto)
        assert not p["ubicacion_sin_confirmar"] and p["paises_mundo"] == ["US"] and p["paises"] == []
        assert contrato.entregable_post(p) == ""  # lugar claro: el panel decide con él
    # «JOIN US», «contact us», «CONTACT (US)», «non-US based» o «WORK REMOTE. US TEAM» no son el país.
    for texto in ("JOIN US! We are hiring", "contact us at", "CONTACT (US)", "non-US based candidates",
                  "WORK REMOTE. US TEAM", "we work in the US market"):
        assert pa._EEUU.search(texto) is None, texto


def test_lugar_claro_fuera_de_latam_pasa_y_el_panel_lo_da_solo_a_quien_sirve():
    p = _post_de("Estamos contratando Product Designer (Remote - US). Envíame tu CV por DM.")
    perfil = dict(configuracion_demo()["perfiles"][0], modalidades=["remoto"])
    r = afinidad.evaluar_post(p, perfil, hoy())
    assert not r["compatible"] and not r["tolerada"]  # un perfil de LATAM no recibe una remota solo de EE. UU.


def test_remota_con_franja_horaria_pasa_al_panel_y_una_region_ajena_no():
    franja = _post_de("We're hiring a Product Designer! Remote, EST time zone. Apply via DM.")
    assert franja.get("franja_utc") and contrato.entregable_post(franja) == ""
    europa = _post_de("We are hiring a Product Designer. Remote within Europe. Send your CV by DM.")
    assert contrato.entregable_post(europa) == "elegibilidad regional por confirmar"


def test_detalle_de_elegibilidad_solo_trae_textos_fijos():
    _, _, stats = _buscar([_post("We are hiring a Product Designer. Remote within Europe. Send your CV by DM. " + DESC)],
                          None)
    assert stats["descartadas"] == {"elegibilidad regional por confirmar": 1}
    assert stats["detalle_elegibilidad"] == {"remoto: confirmar región": 1}


def test_pasado_el_plazo_no_se_pide_nada_a_la_red():
    leidos = []
    comp = _completador(leer_corto=lambda u: leidos.append(u) or "", leer_ficha=lambda u: leidos.append(u),
                        cliente=ClientePortal())
    comp.fin = comp.reloj() - 1
    assert comp.expandir("https://lnkd.in/eAbC123") == [] and comp.portal("Rappi") == {}
    assert comp.ficha(["https://job-boards.greenhouse.io/rappi/jobs/1"], "Product Designer", "Rappi", VALIDAS) is None
    assert leidos == [] and comp.cliente.pedidos == []


def test_si_no_se_puede_preparar_los_posts_siguen_sin_completar(tmp_path, monkeypatch):
    monkeypatch.setattr(pc, "preparar", lambda *a, **k: (_ for _ in ()).throw(ValueError("csv dañado")))
    with pc.de_corrida([], hoy(), tmp_path, {}) as comp:
        assert comp is None
    assert not (tmp_path / pc.ARCHIVO).exists()

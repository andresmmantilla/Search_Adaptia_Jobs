"""P-21.26 (auditoría E-COB, 30 nov; Oscar: «todo lo que traiga vacantes, de una vez»): cobertura profunda sin alargar
la Bodega. Computrabajo visita todas las combinaciones cada noche (en anchura, 2 nombres nuevos por día, `pubdate` al
repetir), Elempleo pagina, Bumeran busca 6 nombres, LinkedIn lee la página 1 de todas antes que las 2–3, la gravedad
del último día reparte la profundidad de noche, el refuerzo suma Computrabajo/Bumeran/Elempleo, la salud de la Bodega
completa se guarda aparte y las fichas leídas hoy cuentan como comprobación del enlace. Todo sin red."""
import json
from collections import Counter

import pytest

from buscador import cobertura, publicar, refuerzo, verificar_enlaces
from buscador.fuentes import computrabajo as ct
from buscador.fuentes import elempleo as ee
from buscador.fuentes import jobint, jobposting, linkedin_publico

HOY = "2026-12-01"


class R:
    def __init__(self, texto, codigo=200):
        self.text, self.status_code = texto, codigo


def _tarjeta_ct(i):
    return (f'<article class="box_offer" data-id=\'{i:032X}\'><a class="js-o-link fc_base" '
            f'href="/ofertas-de-trabajo/oferta-de-trabajo-de-x-{i:032X}">Desarrollador {i}</a></article>')


def _listado_ct(n, base=0):
    return "".join(_tarjeta_ct(base + i) for i in range(n))


def _familia(fid, paises, consultas):
    return {"id": fid, "consultas": consultas, "exactos": [], "similares": [], "cercanos": [],
            "paises_objetivo": paises, "lugares": [], "lugares_es": []}


@pytest.fixture(autouse=True)
def _limpio():
    cobertura.configurar_personas()
    cobertura.configurar_faltantes()
    jobposting.FICHAS.clear()
    yield
    cobertura.configurar_personas()
    cobertura.configurar_faltantes()
    jobposting.FICHAS.clear()


# ── Computrabajo ─────────────────────────────────────────────────────────────────────────────────────────────────────
class ClienteCT:
    """Cada búsqueda trae 20 tarjetas (página llena) salvo que se indique; las fichas, una oferta abierta."""

    def __init__(self, llenas=True):
        self.pedidas, self.llenas, self.n = [], llenas, 0

    def get(self, url, params=None):
        self.pedidas.append(url)
        if "/trabajo-de-" in url:
            self.n += 1
            return R(_listado_ct(20 if self.llenas else 3, base=self.n * 100))
        return R("<h3>Descripción de la oferta</h3>" + "texto de la oferta " * 30 + "<h2>fin</h2>")


def test_computrabajo_lee_la_pagina_1_de_todas_antes_que_las_siguientes():
    mapa = [_familia(f"cargo:{i}", ["CO"], ["Desarrollador"]) for i in range(4)]
    cliente = ClienteCT()
    _, stats = ct.buscar(cliente, mapa, [("CO", "Colombia")], {}, 6, hoy=HOY, max_fichas=0, barrido_paginas=0)
    busquedas = [u for u in cliente.pedidas if "/trabajo-de-" in u]
    assert len(busquedas) == 6 and not any("p=" in u for u in busquedas[:4])  # las 4 páginas 1 primero
    assert all("p=2" in u for u in busquedas[4:])  # después, las páginas 2 (por rondas)
    assert stats["combinaciones_visitadas"] == 4 and stats["sin_visitar"] == 0 and stats["paginas_extra"] == 2


def test_computrabajo_dos_nombres_nuevos_por_dia_y_pubdate_al_repetir():
    nombres = ["Uno", "Dos", "Tres", "Cuatro"]
    mapa = [_familia("cargo:a", ["CO"], nombres)]
    estado, dias = {}, []
    for dia in ("2026-12-01", "2026-12-02", "2026-12-03"):
        cliente = ClienteCT(llenas=False)
        ct.buscar(cliente, mapa, [("CO", "Colombia")], estado, 10, hoy=dia, max_fichas=0, barrido_paginas=0)
        dias.append([u.split("trabajo-de-")[1] for u in cliente.pedidas])
    primeros = {u.split("?")[0] for u in dias[0]}
    segundos = {u.split("?")[0] for u in dias[1]}
    assert len(primeros) == 2 and len(segundos) == 2 and not primeros & segundos  # dos nombres nuevos cada día
    assert all("?" not in u for u in dias[0] + dias[1])  # la primera vez de cada nombre, sin filtro
    assert all("pubdate=3" in u for u in dias[2])  # dos días después: solo lo publicado desde entonces
    assert ct.pubdate(1) == 1 and ct.pubdate(5) == 7 and ct.pubdate(16) is None and ct.pubdate(30) is None


def test_computrabajo_profundidad_primero_para_quien_va_grave():
    mapa = [_familia("cargo:a", ["CO"], ["Uno", "Dos", "Tres"]), _familia("cargo:b", ["MX"], ["Uno", "Dos", "Tres"])]
    cobertura.configurar_personas([
        {"familia": "cargo:a", "perfil": "leve", "lugares": ["CO"], "peso": 10, "gravedad": 0.1},
        {"familia": "cargo:b", "perfil": "grave", "lugares": ["MX"], "peso": 10, "gravedad": 1.0}])
    cliente = ClienteCT()
    ct.buscar(cliente, mapa, [("CO", "Colombia"), ("MX", "México")], {}, 7, hoy=HOY, max_fichas=0, barrido_paginas=0)
    busquedas = [u for u in cliente.pedidas if "/trabajo-de-" in u]
    primeras = [u for u in busquedas if "p=" not in u]
    # Página 1: 2 nombres para la leve (CO) y 3 para la grave (MX); nadie pierde su página 1.
    assert sum("co." in u for u in primeras) == 2 and sum("mx." in u for u in primeras) == 3
    assert "mx." in busquedas[5] and "p=2" in busquedas[5]  # las páginas siguientes, primero para la grave


def test_computrabajo_ficha_leida_cuenta_como_comprobacion():
    mapa = [_familia("cargo:a", ["CO"], ["Desarrollador"])]
    crudas, _ = ct.buscar(ClienteCT(llenas=False), mapa, [("CO", "Colombia")], {}, 1, hoy=HOY, max_fichas=1,
                          barrido_paginas=0)
    # Las tarjetas del listado falso no clasifican en un cargo del mapa: se fuerza una ficha con completar_descripciones.
    previas = [{"fuente": "Computrabajo", "enlace": "https://co.computrabajo.com/ofertas-de-trabajo/x-1", "titulo": "Dev",
                "empresa": "E", "visto_primera_vez": HOY, "fecha_publicacion": HOY}]
    ct.completar_descripciones(ClienteCT(), previas, 5, hoy=HOY)
    leida = jobposting.FICHAS["https://co.computrabajo.com/ofertas-de-trabajo/x-1"]
    assert leida["estado"] == "verificada" and leida["motivo"] == "ficha leída hoy"
    assert leida["destino"] == "https://co.computrabajo.com/ofertas-de-trabajo/x-1"
    cache = {}
    v = {"enlace": "https://co.computrabajo.com/ofertas-de-trabajo/x-1", "titulo": "Dev"}
    assert verificar_enlaces.incorporar([v], cache, jobposting.FICHAS) == 1
    assert cache[v["enlace"]]["estado"] == "verificada" and "linkedin" not in cache[v["enlace"]]["destino"]


def test_solo_cuenta_la_ficha_que_es_de_verdad_esa_oferta():
    class Resp:
        def __init__(self, url):
            self.url = url
    larga = "Buscamos persona para el equipo de producto. " * 10
    jobposting.anotar_leida(Resp("https://a/1"), "https://a/1", "", True)
    jobposting.anotar_leida(Resp("https://a/2"), "https://a/2", "corta", False)  # sin descripción completa
    jobposting.anotar_leida(Resp("https://a/otra"), "https://a/3", larga, False)  # redirigió a otra página
    jobposting.anotar_leida(Resp("https://a/4"), "https://a/4", larga, False, "Diseñador UX", "Contador público")
    jobposting.anotar_leida(Resp("https://a/5"), "https://a/5", larga + " Esta oferta ya no está disponible.", False)
    jobposting.anotar_leida(Resp("https://a/6?x=1"), "https://a/6", larga, False, "Diseñador UX", "Diseñador UX Senior")
    assert jobposting.FICHAS["https://a/1"]["estado"] == "rechazada"
    assert jobposting.FICHAS["https://a/1"]["motivo"] in verificar_enlaces.RECHAZOS
    assert set(jobposting.FICHAS) == {"https://a/1", "https://a/6"}
    assert jobposting.FICHAS["https://a/6"]["estado"] == "verificada"


# ── Elempleo ────────────────────────────────────────────────────────────────────────────────────────────────────────
def _listado_ee(n, base=0):
    items = [{"item": {"@id": f"https://www.elempleo.com/co/ofertas-trabajo/x-{base + i}", "name": f"Dev {base + i}"}}
             for i in range(n)]
    return ('<script type="application/ld+json">' + json.dumps({"@type": "ItemList", "itemListElement": items})
            + "</script>")


def test_elempleo_pagina_con_barra_y_busca_tres_nombres():
    pedidas = []

    class Cliente:
        def get(self, url, params=None):
            pedidas.append(url)
            return R(_listado_ee(20, base=len(pedidas) * 100))
    mapa = [{"id": "cargo:a", "consultas": ["Uno", "Dos", "Tres", "Cuatro"], "exactos": [], "similares": [],
             "cercanos": [], "paises_objetivo": ["CO"]}]
    _, stats = ee.buscar(Cliente(), mapa, {}, 5, hoy=HOY, max_fichas=0)
    assert len(pedidas) == 5 and all(not u.endswith(("/2", "/3")) for u in pedidas[:3])
    assert pedidas[3].endswith("/2") and pedidas[4].endswith("/2")
    assert len({u.rsplit("/trabajo-", 1)[1].split("/")[0] for u in pedidas}) == 3 and stats["paginas_extra"] == 2


def test_leer_fichas_anota_la_comprobacion():
    ficha = ('<script type="application/ld+json">' + json.dumps({
        "@type": "JobPosting", "title": "Dev", "description": "x" * 300, "datePosted": HOY,
        "hiringOrganization": {"name": "E"}}) + "</script>")

    class Cliente:
        def get(self, url, params=None):
            return R(ficha)
    jobposting.leer_fichas(Cliente(), [("https://www.elempleo.com/co/ofertas-trabajo/x-1", "Dev", "CO")], HOY,
                           "Elempleo", 5, lambda: 0, 0)
    assert jobposting.FICHAS["https://www.elempleo.com/co/ofertas-trabajo/x-1"]["estado"] == "verificada"


# ── Bumeran ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_bumeran_seis_nombres_nuevos_cada_dia():
    nombres = [f"Nombre {i}" for i in range(12)]
    mapa = [{"id": "cargo:a", "consultas": nombres, "exactos": [], "similares": [], "cercanos": [],
             "paises_objetivo": ["PE"], "lugares": [], "lugares_es": []}]
    class Cliente:
        def __init__(self):
            self.pedidas = set()

        def post_json(self, url, cuerpo, headers=None):
            self.pedidas.add(cuerpo["query"])
            return {"content": []}
    por_dia = []
    estado = {}
    for dia in ("2026-12-01", "2026-12-02"):
        cliente = Cliente()
        jobint.buscar(cliente, mapa, [("PE", "Perú")], estado, 50, hoy=dia, dormir=lambda s: None, barrido_paginas=0)
        por_dia.append(cliente.pedidas)
    assert len(por_dia[0]) == 6 and len(por_dia[1]) == 6 and not por_dia[0] & por_dia[1]  # todos en 2 días


# ── LinkedIn ────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_linkedin_pagina_1_de_todas_antes_que_las_2_y_3():
    tarjeta = ('<li><div class="base-card" data-entity-urn="urn:li:jobPosting:{i}"><a class="base-card__full-link" '
               'href="https://www.linkedin.com/jobs/view/x-{i}"></a><h3 class="base-search-card__title">Dev</h3>'
               '</div></li>')
    pedidas = []

    class Cliente:
        peticiones = bloqueos = 0

        def get(self, url, params=None, **k):
            pedidas.append(dict(params or {}))
            base = len(pedidas) * 100
            return R("".join(tarjeta.format(i=base + i) for i in range(10)))
    mapa = [{"id": f"cargo:{i}", "consultas": ["Dev"], "exactos": [], "similares": [], "cercanos": [],
             "lugares": [(f"L{i}", {"location": f"L{i}"})]} for i in range(3)]
    linkedin_publico.buscar(Cliente(), mapa, [], {}, 5, hoy=HOY, max_fichas=0)
    busquedas = [p for p in pedidas if "keywords" in p]
    assert [p["start"] for p in busquedas[:3]] == ["0", "0", "0"]
    assert [p["start"] for p in busquedas[3:5]] == ["10", "10"]  # después, las páginas 2 (por rondas)


# ── Refuerzo ────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_el_refuerzo_suma_computrabajo_bumeran_y_elempleo(monkeypatch):
    llamadas = Counter()

    def falsa(nombre):
        def f(*a, **k):
            llamadas[nombre] += 1
            # ronda 1: nombres que la noche no buscó
            assert k.get("desfase_terminos", 0) == 4 if nombre != "jobint" else k.get("ronda") == 1
            return [], {"busquedas": 0}
        return f
    monkeypatch.setattr(refuerzo.computrabajo, "buscar", falsa("ct"))
    monkeypatch.setattr(refuerzo.jobint, "buscar", falsa("jobint"))
    monkeypatch.setattr(refuerzo.elempleo, "buscar", falsa("ee"))
    monkeypatch.setattr(refuerzo.linkedin_publico, "buscar", lambda *a, **k: ([], {}))
    monkeypatch.setattr(refuerzo.indeed, "buscar", lambda *a, **k: ([], {}))
    monkeypatch.setattr(refuerzo.getonbrd, "buscar", lambda *a, **k: ([], {}))
    cfg = {"minutos_por_fuente": 3, "computrabajo_busquedas": 30, "jobint_busquedas": 30, "elempleo_busquedas": 10}
    _, salud = refuerzo.buscar([], [("CO", "Colombia")], {}, HOY, 1, cfg)
    assert llamadas == {"ct": 1, "jobint": 1, "ee": 1}
    assert {"Computrabajo", jobint.NOMBRE, "Elempleo"} <= set(salud)


def test_config_del_refuerzo_y_de_la_noche():
    from buscador import bodega
    c = bodega.config()
    assert c["refuerzo"]["indeed_busquedas"] == 60 and c["refuerzo"]["computrabajo_busquedas"] > 0
    assert c["presupuestos"]["computrabajo_fichas"] == 600 and c["presupuestos"]["elempleo_fichas"] == 200


# ── Salud de la Bodega completa ─────────────────────────────────────────────────────────────────────────────────────
def test_la_salud_completa_se_guarda_aparte_y_con_historial(tmp_path):
    for i in range(12):
        publicar.publicar(tmp_path, [], {"modo": "diario", "fecha": f"2026-11-{i + 10:02d}", "nuevas_hoy": i},
                          Counter(), completa=True)
    publicar.publicar(tmp_path, [], {"modo": "diario", "fecha": "2026-11-21", "nuevas_hoy": 99}, Counter())  # enfocada
    completa = json.loads((tmp_path / publicar.SALUD_COMPLETA).read_text(encoding="utf-8"))
    assert completa["nuevas_hoy"] == 11  # la pasada enfocada no la pisa
    assert json.loads((tmp_path / "datos/salud_bodega.json").read_text(encoding="utf-8"))["nuevas_hoy"] == 99
    historial = json.loads((tmp_path / publicar.HISTORIAL_COMPLETAS).read_text(encoding="utf-8"))
    assert len(historial) == publicar.DIAS_SALUD_COMPLETA and min(historial) == "2026-11-12"


def test_la_salud_completa_es_privada_y_lo_publico_solo_cifras():
    from buscador import estado_privado as ep
    assert publicar.HISTORIAL_COMPLETAS in ep.PRIVADOS
    assert publicar.SALUD_COMPLETA in ep.DIVIDIDOS and publicar.SALUD_COMPLETA in ep.PUBLICAR


# ── Gravedad de noche ───────────────────────────────────────────────────────────────────────────────────────────────
def test_la_gravedad_de_noche_se_mide_con_el_ultimo_dia():
    from panel import gravedad
    from panel.repositorio import configuracion_demo

    c = configuracion_demo()
    activos = [p for p in c["perfiles"]][:2]
    for p in activos:
        p["meta_diaria"] = 10

    class Repo:
        def ejecuciones(self):
            return [{"id": "ayer", "fecha": "2026-11-30"}, {"id": "antes", "fecha": "2026-11-29"}]

        def asignaciones_por_perfil(self, ids):
            return Counter({("ayer", activos[1]["id"]): 10})
    g = gravedad.calcular_noche(Repo(), {"configuracion": c}, HOY)
    assert g[activos[0]["id"]]["gravedad"] == 1 and g[activos[1]["id"]]["gravedad"] == 0
    assert gravedad.calcular_noche(Repo(), {"configuracion": c}, "2026-11-29") == {}  # sin un día anterior


def test_de_noche_la_gravedad_viaja_en_la_persona_sin_cambiar_el_peso():
    from panel import ejecutor
    from panel.repositorio import configuracion_demo, hoy

    c = configuracion_demo()
    pid = c["perfiles"][0]["id"]
    _, _, sin = ejecutor.preparar({"configuracion": c}, hoy())
    _, _, con = ejecutor.preparar({"configuracion": c}, hoy(), profundidad={pid: {"gravedad": 1.0, "prioridad": 1.0,
                                                                                 "vueltas": 3}})
    antes = {p["perfil"]: p for p in sin["personas_busqueda"]}
    despues = {p["perfil"]: p for p in con["personas_busqueda"]}
    assert despues[pid]["gravedad"] == 1.0 and despues[pid]["peso"] == antes[pid]["peso"]
    assert "vueltas" not in despues[pid]
    p = con["presupuestos"]
    _, _, foco = ejecutor.preparar({"configuracion": c}, hoy(), enfocar=[pid])
    f = foco["presupuestos"]
    for clave in ("indeed_busquedas", "computrabajo_busquedas", "elempleo_busquedas", "jobint_busquedas"):
        assert p[clave] > f[clave]  # la noche busca más hondo; «Buscar ahora» conserva sus presupuestos
    assert f["computrabajo_busquedas"] <= 90 and f["indeed_busquedas"] <= 72


def test_buscar_ahora_no_pide_dos_veces_la_misma_pagina():
    """Thermos (P-21.26): en «Buscar ahora» una combinación vuelve en varias vueltas; sus páginas siguientes se leen
    seguidas para que la vuelta siguiente continúe donde quedó y no repita las mismas."""
    cobertura.configurar_personas([{"familia": "cargo:a", "perfil": "p", "lugares": ["CO"], "peso": 10}])
    cobertura.configurar_faltantes(True)
    for nombres in (["Uno"], ["Uno", "Dos"]):
        cliente = ClienteCT()
        ct.buscar(cliente, [_familia("cargo:a", ["CO"], nombres)], [("CO", "Colombia")], {}, 90, hoy=HOY,
                  max_fichas=0, barrido_paginas=0)
        busquedas = [u for u in cliente.pedidas if "/trabajo-de-" in u]
        assert len(busquedas) == len(set(busquedas)) > 2

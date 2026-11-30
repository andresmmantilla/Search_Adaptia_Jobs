"""Computrabajo: lectura sin red de la búsqueda y la ficha, fechas sin confundir actualización con publicación."""
from buscador import bodega
from buscador.fuentes import computrabajo as ct

LISTADO = """
<article class="box_offer sel " data-id='0657B70A7568A0EE61373E686DCF3405' data-lc="x">
 <h2 class="fs18 fwB prB"> <a class="js-o-link fc_base" href="/ofertas-de-trabajo/oferta-de-trabajo-de-disenador-ux-ui-en-bogota-0657B70A7568A0EE61373E686DCF3405#lc=x"> Dise&#xF1;ador(a) UX/UI Senior </a></h2>
 <p class="dFlex vm_fx fs16 fc_base mt5"> <a class="fc_base t_ellipsis" href="https://co.computrabajo.com/empresas/x" offer-grid-article-company-url> Empresa Ejemplo S.A.S </a> </p>
 <p class="fs16 fc_base mt5"> <span class="mr10"> Bogot&#xE1;, D.C., Bogot&#xE1;, D.C. </span> </p>
 <div class="fs13 mt15"> <span class="dIB mr10"> <span class="icon i_home_office"></span> Presencial y remoto </span> </div>
 <p class="fs13 fc_aux mt15"> Hace 2 d&#xED;as </p>
</article>
<article class="box_offer " data-id='AA11BB22CC33DD44EE55FF6600112233' data-lc="y">
 <h2 class="fs18 fwB prB"> <a class="js-o-link fc_base" href="/ofertas-de-trabajo/oferta-de-trabajo-de-product-designer-remoto-AA11BB22CC33DD44EE55FF6600112233"> Product Designer </a></h2>
 <p class="dFlex vm_fx fs16 fc_base mt5"> <a class="fc_base" offer-grid-article-company-url> Otra Empresa </a> </p>
 <p class="fs16 fc_base mt5"> <span class="mr10"> Medell&#xED;n, Antioquia </span> </p>
 <div class="fs13 mt15"> <span class="dIB mr10"> <span class="icon i_home_office"></span> Remoto </span> </div>
</article>
"""
TEXTO = ("Buscamos diseñador de producto con experiencia en investigación de usuarios, prototipos y sistemas de diseño. "
         "Trabajarás con equipos de ingeniería y producto en una plataforma digital. ") * 3
FICHA = f"""<div class="mb40 pb40 bb1"><h2 class="fwB fs18 mb20">Descripción de la oferta</h2>
<div class="mbB"><span class="tag base mb10">Remoto</span></div><p class="mbB">{TEXTO}<br />Requisitos: 3 años.</p>
<p class="fc_aux fs13 mbB mtB">Palabras clave: ux</p><p class="fc_aux fs13">Hace 3 d&#xED;as</p></div>"""


def test_tarjetas_de_busqueda():
    filas = ct.tarjetas(LISTADO, "co")
    assert [f["id"] for f in filas] == ["0657B70A7568A0EE61373E686DCF3405", "AA11BB22CC33DD44EE55FF6600112233"]
    assert filas[0]["titulo"] == "Diseñador(a) UX/UI Senior" and filas[0]["empresa"] == "Empresa Ejemplo S.A.S"
    assert filas[0]["ciudad"] == "Bogotá, D.C., Bogotá, D.C." and filas[0]["modalidad"] == "Presencial y remoto"
    assert filas[0]["enlace"].startswith("https://co.computrabajo.com/ofertas-de-trabajo/") and "#" not in filas[0]["enlace"]


def test_ficha_fecha_y_cierre():
    descripcion, fecha, cerrada = ct.ficha(FICHA, "2026-11-12")
    assert "investigación de usuarios" in descripcion and "Palabras clave" not in descripcion
    assert fecha == "2026-11-09" and not cerrada
    _, fecha, _ = ct.ficha(FICHA.replace("Hace 3 d&#xED;as", "Hace 2 d&#xED;as (actualizada)"), "2026-11-12")
    assert fecha == ""  # una actualización no es la fecha de publicación
    con_datos = FICHA.replace("Hace 3 d&#xED;as", "Hace 1 d&#xED;a (actualizada)") + \
        '<script type="application/ld+json">{"@type": "JobPosting", "datePosted": "2026-11-05"}</script>'
    assert ct.ficha(con_datos, "2026-11-12")[1] == "2026-11-05"  # la publicación real, no la actualización
    assert ct.ficha("<p>Esta oferta ya no está disponible</p>", "2026-11-12")[2]


def test_fechas_relativas_y_modalidad():
    assert [ct.fecha_relativa(t, "2026-11-12") for t in ("Hace 5 horas", "Ayer", "Hace 1 mes", "Publicada")] == \
        ["2026-11-12", "2026-11-11", "2026-10-13", ""]
    assert ct.modalidad("Presencial y remoto") == (None, " (Híbrido)")
    assert ct.modalidad("Remoto") == (True, " (Remoto)") and ct.modalidad("") == (None, "")
    assert ct.slug("Diseñador UX/UI") == "disenador-ux-ui"


class Respuesta:
    def __init__(self, texto, codigo=200):
        self.text, self.status_code = texto, codigo


class Cliente:
    def __init__(self):
        self.pedidas = []

    def get(self, url, params=None):
        self.pedidas.append(url)
        return Respuesta(LISTADO if "/trabajo-de-" in url else FICHA)


def test_busqueda_completa_y_vacantes_utilizables():
    mapa = [{"id": "diseno-producto-ux", "consultas": ["Product Designer"], "exactos": [], "similares": [], "cercanos": []}]
    cliente, estado = Cliente(), {}
    crudas, stats = ct.buscar(cliente, mapa, [("CO", "Colombia"), ("ES", "España")], estado, 5, hoy="2026-11-12")
    assert stats["busquedas"] == 1 and stats["avisos"] == 2 and stats["con_descripcion"] == 2  # España no tiene sitio
    assert cliente.pedidas[0] == "https://co.computrabajo.com/trabajo-de-product-designer"
    assert not any("?" in u and "p=" not in u for u in cliente.pedidas)  # sin filtros bloqueados por robots.txt
    assert crudas[0]["ubicacion"] == "Bogotá, D.C., Bogotá, D.C., Colombia (Híbrido)" and crudas[1]["remoto"] is True
    assert estado["diseno-producto-ux@CO"] == "2026-11-12"
    vacantes, _, _ = bodega.limpiar([], crudas, "2026-11-12", 30, set(), set())
    v = next(x for x in vacantes if x["empresa"] == "Otra Empresa")
    assert v["paises"] == ["CO"] and v["modalidad"] == "remoto" and v["fuente"] == "Computrabajo"
    assert v["fecha_publicacion"] == "2026-11-09" and v["idioma"] == "es"


def test_bloqueos_seguidos_detienen_la_fuente():
    class Bloqueado:
        def __init__(self):
            self.n = 0

        def get(self, url, params=None):
            self.n += 1
            return Respuesta("", 403)
    mapa = [{"id": f"f{i}", "consultas": ["QA"], "exactos": [], "similares": [], "cercanos": []} for i in range(10)]
    cliente = Bloqueado()
    _, stats = ct.buscar(cliente, mapa, [("CO", "Colombia")], {}, 50, hoy="2026-11-12")
    assert cliente.n == 4 and stats["fallidas"] == 4


# ── P-17.1: remotas por cargo (`/trabajo-de-<cargo>-en-remoto`) ─────────────────────────────────────────────────────
# Primera tarjeta: respuesta real recortada de la búsqueda remota (28 nov; las 20 tarjetas traían «Remoto» con el icono
# `i_home`, no `i_home_office`). Segunda: tarjeta sintética sin marca de modalidad, que debe quedar sin modalidad.
LISTADO_REMOTO = """
<article class="box_offer sel " data-id='2E462883CC17D6DE61373E686DCF3405' data-blind="false" data-lc="ListOffers-Score4-0">
    <h2 class="fs18 fwB prB">
        <a class="js-o-link fc_base" href="/ofertas-de-trabajo/oferta-de-trabajo-de-desarrollador-java-en-bogota-dc-2E462883CC17D6DE61373E686DCF3405#lc=ListOffers-Score4-0">
            Desarrollador/a Java Jr
        </a>
    </h2>
    <p class="dFlex vm_fx fs16 fc_base mt5">
            <a class="fc_base t_ellipsis" href="https://co.computrabajo.com/empresas/x" target='_blank' offer-grid-article-company-url>
                Empresa Remota SAS
            </a>
    </p>
    <p class="fs16 fc_base mt5">
        <span class="mr10">
            Bogot&#xE1;, D.C., Bogot&#xE1;, D.C.
        </span>
    </p>
        <div class="fs13 mt15">
                <span class="dIB mr10">
                    <span class="icon i_home"></span>
                    Remoto
                </span>
        </div>
    <p class="fs13 fc_aux mt15">
        Hace  22  horas
    </p>
</article>
<article class="box_offer " data-id='BB11BB22CC33DD44EE55FF6600112233' data-lc="y">
 <h2 class="fs18 fwB prB"> <a class="js-o-link fc_base" href="/ofertas-de-trabajo/oferta-de-trabajo-de-desarrollador-BB11BB22CC33DD44EE55FF6600112233"> Desarrollador Backend </a></h2>
 <p class="dFlex vm_fx fs16 fc_base mt5"> <a class="fc_base" offer-grid-article-company-url> Sin Icono SAS </a> </p>
 <p class="fs16 fc_base mt5"> <span class="mr10"> Cali, Valle del Cauca </span> </p>
</article>
"""


def _familia(**extra):
    return dict({"id": "cargo:dev", "consultas": ["Desarrollador"], "exactos": [], "similares": [], "cercanos": [],
                 "paises_objetivo": ["CO", "MX"]}, **extra)


def test_tarjeta_remota_con_icono_i_home():
    filas = ct.tarjetas(LISTADO_REMOTO, "co")
    assert [f["modalidad"] for f in filas] == ["Remoto", ""]
    assert filas[0]["titulo"] == "Desarrollador/a Java Jr" and filas[0]["empresa"] == "Empresa Remota SAS"


def test_turno_remoto_solo_donde_alguien_acepta_remoto():
    # Lugares del panel: remoto en CO; en MX solo presencial (sin «REMOTO_MX»). Las regiones no cuentan como país.
    f = _familia(lugares=[("REMOTO_CO", {}), ("MX", {}), ("REMOTO_REGION_EUROPA", {}), ("REMOTO_MUNDO", {})])
    assert [c[2] for c in ct.combinaciones([f], {})] == ["CO", "CO:REMOTO", "MX"]
    # Sin lugares (modo heredado) no cambia nada.
    assert [c[2] for c in ct.combinaciones([_familia()], {})] == ["CO", "MX"]


def test_turno_remoto_en_espanol():
    f = _familia(consultas_es=["Desarrollador de software"], paises_es=["CO", "MX"],
                 lugares=[("REMOTO_CO", {}), ("REMOTO_MX", {})], lugares_es=[("REMOTO_CO", {}), ("MX", {})])
    lugares = [c[2] for c in ct.combinaciones([f], {})]
    assert lugares == ["CO", "CO:ES", "CO:REMOTO", "CO:ES:REMOTO", "MX", "MX:ES", "MX:REMOTO"]
    solo_es = _familia(consultas=["Desarrollador de software"], consultas_es=["Desarrollador de software"],
                       paises_es=[], lugares=[("REMOTO_CO", {})])
    assert [c[2] for c in ct.combinaciones([solo_es], {})] == ["CO", "CO:REMOTO", "MX"]
    # Títulos solo en español; quien acepta español en CO no acepta remoto: el turno remoto sigue, sin el de «:ES»
    # (como el turno general en MX cuando todos los títulos son en español).
    solo_es_sin_remoto = dict(solo_es, paises_es=["CO"], lugares_es=[("CO", {})])
    assert [c[2] for c in ct.combinaciones([solo_es_sin_remoto], {})] == ["CO:ES", "CO:REMOTO", "MX"]


def test_busqueda_remota_pide_la_ruta_en_remoto_y_marca_remoto():
    class ClienteRemoto(Cliente):
        def get(self, url, params=None):
            self.pedidas.append(url)
            if "/trabajo-de-" in url:
                return Respuesta(LISTADO_REMOTO if "-en-remoto" in url else "")
            return Respuesta(FICHA)

    f = _familia(paises_objetivo=["CO"], lugares=[("REMOTO_CO", {})])
    cliente, estado = ClienteRemoto(), {}
    crudas, stats = ct.buscar(cliente, [f], [("CO", "Colombia")], estado, 2, hoy="2026-11-12")
    busquedas = [u for u in cliente.pedidas if "/trabajo-de-" in u]
    assert sorted(busquedas) == ["https://co.computrabajo.com/trabajo-de-desarrollador",
                                 "https://co.computrabajo.com/trabajo-de-desarrollador-en-remoto"]
    assert stats["busquedas"] == 2  # el presupuesto (2) no sube
    assert stats["busquedas_remoto"] == 1 and stats["avisos_remoto"] == 2
    assert estado["cargo:dev@CO:REMOTO"] == "2026-11-12" and estado["cargo:dev@CO"] == "2026-11-12"
    por_empresa = {c["empresa"]: c for c in crudas}
    remota, sin_marca = por_empresa["Empresa Remota SAS"], por_empresa["Sin Icono SAS"]
    assert remota["remoto"] is True and remota["ubicacion"].endswith("Colombia (Remoto)")
    assert sin_marca["remoto"] is None and sin_marca["ubicacion"].endswith("Colombia")  # la ruta no inventa modalidad
    vacantes, _, _ = bodega.limpiar([], crudas, "2026-11-12", 30, set(), set())
    v = next(x for x in vacantes if x["empresa"] == "Empresa Remota SAS")
    assert v["modalidad"] == "remoto" and v["paises"] == ["CO"]


# ── P-19.3: rotación que cubre cada combinación cargo × país × modalidad ─────────────────────────────────────────────
def _con_personas(personas, funcion):
    from buscador import cobertura
    cobertura.configurar_personas(personas)
    try:
        return funcion()
    finally:
        cobertura.configurar_personas()


def _noches(familia, personas, dias, presupuesto, cliente_clase=None):
    """Búsquedas por noche (lugares) durante `dias` noches seguidas, con el mismo estado y sin red."""
    estado, por_noche = {}, []
    for d in range(dias):
        hoy = f"2026-11-{10 + d:02d}"
        cliente = (cliente_clase or ClienteVacio)()
        _con_personas(personas, lambda c=cliente, h=hoy: ct.buscar(c, [familia], [("CO", "Colombia"), ("MX", "México")],
                                                                   estado, presupuesto, hoy=h, max_fichas=0))
        por_noche.append({k for k, v in estado.items() if "#" not in k and not k.startswith("~") and v == hoy})
    return por_noche


class ClienteVacio(Cliente):
    def get(self, url, params=None):
        self.pedidas.append(url)
        return Respuesta("")


def test_combinacion_secundaria_no_se_queda_sin_buscar():
    # Una persona vive en CO (lugares principales: CO y su remoto) y también acepta MX. Con 2 búsquedas por noche, antes
    # el reparto repetía cada noche sus principales y «MX» no se buscaba nunca (hasta 28 días sin buscar en la medición).
    f = _familia(lugares=[("REMOTO_CO", {}), ("MX", {})])
    persona = {"familia": "cargo:dev", "perfil": "p1", "lugares": ["CO", "REMOTO_CO", "MX"], "peso": 10, "corto": False,
               "principales": ["CO", "REMOTO_CO"], "idiomas": ["es", "en"]}
    noches = _noches(f, [persona], 7, 2)
    todas = {"cargo:dev@CO", "cargo:dev@CO:REMOTO", "cargo:dev@MX"}
    assert all(len(n) == 2 for n in noches)  # el tope de búsquedas por noche no sube
    for ventana in range(len(noches) - ct.DIAS_SIN_BUSCAR + 1):
        buscadas = set().union(*noches[ventana:ventana + ct.DIAS_SIN_BUSCAR])
        assert buscadas == todas, f"ventana {ventana}: faltan {todas - buscadas}"


def test_la_vencida_de_quien_va_corto_va_antes_que_otra_igual_de_vieja():
    f = _familia(paises_objetivo=["CO", "MX"], lugares=[("CO", {}), ("MX", {})])
    personas = [{"familia": "cargo:dev", "perfil": "p1", "lugares": ["CO", "MX"], "peso": 10, "corto": False,
                 "principales": [], "idiomas": ["es", "en"]}]
    from buscador import cobertura
    combos = ct.combinaciones([f], {})
    estado = {"cargo:dev@CO": "2026-11-01", "cargo:dev@MX": "2026-11-01"}
    cobertura.configurar_primero({"cargo:dev": {"MX"}})
    try:
        orden = _con_personas(personas, lambda: [c[2] for c in ct.vencidas_primero(combos, estado, "2026-11-12")])
    finally:
        cobertura.configurar_primero()
    assert orden == ["MX", "CO"]
    # Lo buscado hace menos de DIAS_SIN_BUSCAR no se adelanta; sin personas (modo heredado) nada cambia.
    reciente = {"cargo:dev@CO": "2026-11-11", "cargo:dev@MX": "2026-11-11"}
    assert _con_personas(personas, lambda: ct.vencidas_primero(combos, reciente, "2026-11-12")) == combos
    assert ct.vencidas_primero(combos, estado, "2026-11-12") == combos


def test_un_bloqueo_sin_leer_nada_no_cuenta_como_busqueda_hecha():
    class Cae(Cliente):
        def get(self, url, params=None):
            self.pedidas.append(url)
            return Respuesta("", 429 if "/co." in url or "co.computrabajo" in url else 200)

    f = _familia(paises_objetivo=["CO", "MX"], lugares=[("MX", {})])
    estado = {}
    ct.buscar(Cae(), [f], [("CO", "Colombia"), ("MX", "México")], estado, 5, hoy="2026-11-12", max_fichas=0)
    assert "cargo:dev@CO" not in estado and estado["cargo:dev@MX"] == "2026-11-12"  # CO sigue pendiente


# ── P-21.21: barrido remoto del día sin palabra clave (`/empleos-en-remoto?pubdate=1`) ──────────────────────────────
def _tarjeta(n, titulo):
    aviso = f"{n:032X}"
    return (f"<article class=\"box_offer\" data-id='{aviso}'><h2><a class=\"js-o-link fc_base\" "
            f"href=\"/ofertas-de-trabajo/oferta-{aviso}\"> {titulo} </a></h2>"
            f"<div><span class=\"icon i_home\"></span> Remoto </span></div></article>")


class ClienteBarrido(Cliente):
    """Listado remoto del día de CO: 25 avisos (página 1 llena, página 2 con 5), 1 de cada 5 de un cargo buscado."""
    def get(self, url, params=None):
        self.pedidas.append(url)
        if "/empleos-en-remoto" in url:
            pagina = 2 if "p=2" in url else 1
            ids = range(20) if pagina == 1 else range(20, 25)
            return Respuesta("".join(_tarjeta(i, "Desarrollador Backend" if i % 5 == 0 else "Asesor call center")
                                     for i in ids))
        return Respuesta("" if "/trabajo-de-" in url else FICHA)


def test_el_barrido_remoto_lee_el_listado_del_dia_y_solo_guarda_lo_de_un_cargo():
    from buscador.cobertura import titulos_del_cargo
    f = _familia(paises_objetivo=["CO", "MX"], lugares=[("REMOTO_CO", {}), ("MX", {})])
    assert titulos_del_cargo([f])("Desarrollador Backend", f["id"]) and not titulos_del_cargo([f])("Asesor call center", f["id"])
    cliente = ClienteBarrido()
    crudas, stats = ct.buscar(cliente, [f], [("CO", "Colombia"), ("MX", "México")], {}, 12, hoy="2026-11-12")
    listado = [u for u in cliente.pedidas if "/empleos-en-remoto" in u]
    # Solo CO (en MX nadie acepta remoto); páginas hasta la que no se llena; cuentan en el tope de páginas.
    assert listado == ["https://co.computrabajo.com/empleos-en-remoto?pubdate=1",
                       "https://co.computrabajo.com/empleos-en-remoto?pubdate=1&p=2"]
    assert stats["barrido_remoto"] == {"paises": 1, "paginas": 2, "avisos": 25, "del_cargo": 5, "fallidas": 0}
    assert stats["busquedas"] <= 12 and stats["busquedas_remoto"] >= 2
    del_barrido = [c for c in crudas if c["titulo"] == "Desarrollador Backend"]
    # Se lee su ficha (descripción) y la modalidad sale de la tarjeta.
    assert len(del_barrido) == 5 and all(c["descripcion"] and c["remoto"] is True for c in del_barrido)
    assert not any(c["titulo"] == "Asesor call center" for c in crudas)
    assert all("/ofertas-de-trabajo/" not in u or "pubdate" not in u for u in cliente.pedidas)  # lo que prohíbe robots


def test_el_barrido_gasta_como_mucho_un_tercio_y_se_apaga_sin_remoto():
    f = _familia(paises_objetivo=["CO"], lugares=[("REMOTO_CO", {})])
    cliente = ClienteBarrido()
    _, stats = ct.buscar(cliente, [f], [("CO", "Colombia")], {}, 3, hoy="2026-11-12")
    assert stats["barrido_remoto"]["paginas"] == 1 and stats["busquedas"] <= 3
    sin_remoto = _familia(paises_objetivo=["CO"], lugares=[("CO", {})])
    cliente = ClienteBarrido()
    _, stats = ct.buscar(cliente, [sin_remoto], [("CO", "Colombia")], {}, 12, hoy="2026-11-12")
    assert "barrido_remoto" not in stats and not any("/empleos-en-remoto" in u for u in cliente.pedidas)


def test_un_bloqueo_del_barrido_no_corta_las_busquedas_por_cargo():
    class ListadoBloqueado(ClienteBarrido):
        def get(self, url, params=None):
            if "/empleos-en-remoto" in url:
                self.pedidas.append(url)
                return Respuesta("", 403)
            return super().get(url, params)
    paises = ["CO", "MX", "PE", "AR", "CL"]
    f = _familia(paises_objetivo=paises, lugares=[(f"REMOTO_{c}", {}) for c in paises])
    cliente = ListadoBloqueado()
    _, stats = ct.buscar(cliente, [f], [(c, c) for c in paises], {}, 30, hoy="2026-11-12")
    assert stats["barrido_remoto"]["fallidas"] == 4  # tras 4 bloqueos seguidos el barrido para
    assert any("/trabajo-de-" in u for u in cliente.pedidas)  # y las búsquedas por cargo siguen

"""P-20.2 (decisión de Oscar, 29 nov): consultas de posts «por región», iguales para todos, que corren antes de las de
cargo; y los posts completan hasta min(meta, 10) con hasta 4 «sin confirmar» por persona al día.

Sin red ni Apify de verdad (respuestas falsas) y sin datos de nadie: perfiles de la configuración de demostración."""
import pytest

from buscador import apify, bodega, contrato, entrega, familias, medicion_apify, normalizar, paises, refuerzo
from buscador.fuentes import publicaciones_apify as pa
from panel import afinidad, ejecutor
from panel.repositorio import configuracion_demo, hoy
from pruebas.panel.test_posts import VALIDAS, ClientePosts

ACTOR = "harvestapi/linkedin-post-search"
REGIONES = [{"idioma": "es", "region": "latam", "consulta": "es-latam"},
            {"idioma": "en", "region": "latam", "consulta": "en-latam"},
            {"idioma": "es", "region": "ES", "consulta": "es-espana"}]


def _dia(n):
    return f"2027-01-{n:02d}"


def _perfil(vive_en, modalidades=("remoto",), idiomas=("es", "en")):
    return {"vive_en": vive_en, "modalidades": list(modalidades), "idiomas": list(idiomas)}


# ── Qué consultas por región tocan ────────────────────────────────────────────────────────────────────────────────

def test_region_solo_si_alguien_corto_vive_ahi_acepta_remoto_y_habla_el_idioma():
    assert refuerzo.consultas_region(REGIONES, [_perfil("CO")]) == ["es-latam", "en-latam"]
    assert refuerzo.consultas_region(REGIONES, [_perfil("MX", idiomas=["es"])]) == ["es-latam"]
    assert refuerzo.consultas_region(REGIONES, [_perfil("ES", idiomas=["es"])]) == ["es-espana"]
    assert refuerzo.consultas_region(REGIONES, [_perfil("KE")]) == []  # ninguna región configurada para Kenia
    assert refuerzo.consultas_region(REGIONES, [_perfil("CO", modalidades=["presencial"])]) == []  # no acepta remoto
    assert refuerzo.consultas_region(None, [_perfil("CO")]) == []
    assert refuerzo.consultas_region([{"idioma": "es", "region": "atlantida", "consulta": "x"}], [_perfil("CO")]) == []


def test_las_consultas_por_region_de_la_config_no_llevan_pais_ni_ciudad():
    cfg = bodega.config()["apify"]
    regiones = cfg["posts_region"]
    assert len([r for r in regiones if r["idioma"] == "es"]) == 4 and len([r for r in regiones if r["idioma"] == "en"]) == 2
    for r in regiones:
        texto = normalizar.texto(r["consulta"])
        assert "latam" in texto or "latin america" in texto
        assert not paises._paises_nombrados(texto) and not paises.paises_en_texto(texto), r["consulta"]
    # Alternan idiomas al principio: si el tope corta la corrida, no se queda sin las de inglés.
    assert [r["idioma"] for r in regiones[:4]] == ["es", "en", "es", "en"]
    assert cfg["posts_region_posts"] == 0 and cfg["posts_region_por_consulta"] == 20  # Oscar, 1 dic: apagadas


# ── Reparto del presupuesto del día ────────────────────────────────────────────────────────────────────────────────

def _dos_corridas(diario):
    control = apify.Presupuesto({}, _dia(1), mensual=19, corrida=3, diario=diario)
    cuerpos = []

    class Cliente(ClientePosts):
        def post_json(self, url, cuerpo, headers=None, timeout=None):
            cuerpos.append(cuerpo)
            return super().post_json(url, cuerpo, headers, timeout)
    region, cargo = Cliente([]), Cliente([])
    _, _, s_region = pa.buscar_posts(region, ACTOR, [f"r{i}" for i in range(6)], VALIDAS, _dia(1), maximo=70,
                                     token="t", control_gasto=control, por_consulta=20)
    _, _, s_cargo = pa.buscar_posts(cargo, ACTOR, [f"c{i}" for i in range(12)], VALIDAS, _dia(1), maximo=300,
                                    token="t", control_gasto=control, minimo_por_consulta=5)
    return control, cuerpos, s_region, s_cargo


def test_plan_gratis_la_region_va_primero_y_no_se_gasta_en_migajas():
    control, cuerpos, s_region, s_cargo = _dos_corridas(0.16)
    # La región reserva su parte fija (70 posts + 6 consultas que podrían salir vacías + la corrida) con 20 por consulta.
    assert s_region["usd_reservado"] == pa.costo_posts(70, 6) == 0.156
    assert cuerpos[0]["maxPosts"] == 20 and len(cuerpos[0]["searchQueries"]) == 6
    # Lo que queda (0,004) no paga 5 posts de una consulta: la de cargo no corre ni reserva.
    assert len(cuerpos) == 1 and "no queda ritmo" in s_cargo["omitida"] and control.reservado == 0.156


def test_con_starter_el_mismo_codigo_reparte_el_resto_a_las_de_cargo():
    control, cuerpos, s_region, s_cargo = _dos_corridas(0.61)
    assert s_region["usd_reservado"] == 0.156
    assert len(cuerpos) == 2 and len(cuerpos[1]["searchQueries"]) == 12
    # 0,61 − 0,156 ≈ 0,454 → (0,454 − 0,01 − 0,012) / 0,002 ≈ 215 posts → 17 por consulta.
    assert s_cargo["usd_reservado"] == pytest.approx(0.454, abs=1e-5) and cuerpos[1]["maxPosts"] == 17
    assert control.reservado == pytest.approx(0.61, abs=1e-5)


def test_lo_que_queda_paga_menos_consultas_de_cargo():
    control = apify.Presupuesto({"mes": "2027-01", "reservas": {_dia(1): 0.12}}, _dia(1), mensual=5, diario=0.16)
    assert control.libre_hoy() == pytest.approx(0.04)
    # 0,04 paga 2 consultas con 5 posts cada una (0,01 + 2 × 0,011 = 0,032); 3 ya no (0,043).
    assert pa.consultas_que_caben(control.libre_hoy(), ["a", "b", "c", "d"], 5) == 2
    cliente = ClientePosts([])
    pa.buscar_posts(cliente, ACTOR, ["a", "b", "c", "d"], VALIDAS, _dia(1), maximo=300, token="t",
                    control_gasto=control, minimo_por_consulta=5)
    assert "maxTotalChargeUsd=0.04" in cliente.cargos[0]


def test_libre_hoy_respeta_mes_bloqueo_y_corrida():
    assert apify.Presupuesto({}, _dia(1), mensual=5, corrida=3, diario=0.16).libre_hoy() == pytest.approx(0.16)
    otro_mes = apify.Presupuesto({"mes": "2026-12", "reservas": {"2026-12-31": 5}}, _dia(1), mensual=5, diario=0.16)
    assert otro_mes.libre_hoy() == pytest.approx(0.16)
    lleno = apify.Presupuesto({"mes": "2027-01", "reservas": {_dia(2): 4.95}}, _dia(3), mensual=5, diario=0.16)
    assert lleno.libre_hoy() == pytest.approx(0.05)
    bloqueado = apify.Presupuesto({"mes": "2027-01", "reservas": {}, "bloqueado_tope": 5}, _dia(3), mensual=5)
    assert bloqueado.libre_hoy() == 0


# ── rescate_posts: región primero, mismas familias para todos los cortos, medición por tipo ───────────────────────

@pytest.fixture
def cfg():
    c = configuracion_demo()  # perfiles 0–2: Product Designer; 3: Frontend; 4: QA
    for p in c["perfiles"]:
        p.update(vive_en="CO", modalidades=["remoto"], idiomas=["es", "en"])
    return c


def test_rescate_corre_primero_la_region_y_despues_el_cargo(cfg, monkeypatch):
    llamadas = []

    def buscar_posts(consultas, validas, empresas_pais=None, region=False):
        llamadas.append((list(consultas), set(validas), region))
        post = {"id": "mismo", "tipo": "post"}
        return [], [post], {"consultas": len(consultas), "publicaciones": 3, "posts": 1, "usd_reservado": 0.1}
    with ejecutor.activar({"configuracion": cfg}, hoy()):
        roles = entrega.config()["roles"]
        ids = {r["id"]: [p["id"] for p in r.get("_perfiles") or []] for r in roles}
        diseno = next(r for r in roles if "Product Designer" in r.get("nombre", r["id"]) or
                      "diseno-producto-ux" in (r.get("familias") or []))
        otro = next(r for r in roles if r is not diseno and r.get("_perfiles"))

        def deficit(elegidas, roles_, hoy_, umbral=None):
            corto = {ids[diseno["id"]][0]: 5}  # bajo el umbral del rescate: hace gastar
            if umbral:
                corto[ids[otro["id"]][0]] = 3  # sobre 5 pero bajo min(meta, 10): solo amplía las familias
            return corto
        monkeypatch.setattr(entrega, "deficit_por_perfil", deficit)
        monkeypatch.setattr(contrato, "entregable_post", lambda post: "")
        _, stats, posts = refuerzo.rescate_posts([], {}, hoy(), entrega.config(), familias.mapa(), buscar_posts,
                                                 lambda a, b: a + b, regiones=REGIONES)
    assert [x[2] for x in llamadas] == [True, False]
    assert llamadas[0][0] == ["es-latam", "en-latam"]
    assert otro["familias"][0] in llamadas[0][1] and llamadas[0][1] == llamadas[1][1]
    assert len(posts) == 1  # el mismo post en las dos corridas cuenta una vez
    assert stats["por_tipo"]["region"] == {"consultas": 2, "publicaciones": 3, "fichas_formales": 0, "posts": 1}
    assert stats["por_tipo"]["cargo"]["posts"] == 0 and stats["publicaciones"] == 6
    assert stats["usd_reservado"] == 0.2 and stats["consultas"] == 2 + stats["por_tipo"]["cargo"]["consultas"]


def test_sin_regiones_el_rescate_sigue_como_antes(cfg):
    llamadas = []
    with ejecutor.activar({"configuracion": cfg}, hoy()):
        _, stats, _ = refuerzo.rescate_posts([], {}, hoy(), entrega.config(), familias.mapa(),
                                             lambda c, v, e=None: llamadas.append(c) or ([], [], {}),
                                             lambda a, b: a + b)
    assert len(llamadas) == 1 and "por_tipo" not in stats


def test_sin_credito_en_la_region_no_corre_la_de_cargo(cfg):
    llamadas = []

    def buscar_posts(consultas, validas, empresas_pais=None, region=False):
        llamadas.append(region)
        return [], [], {"credito_agotado": True, "aviso": apify.AVISO_SIN_CREDITO}
    with ejecutor.activar({"configuracion": cfg}, hoy()):
        _, stats, _ = refuerzo.rescate_posts([], {}, hoy(), entrega.config(), familias.mapa(), buscar_posts,
                                             lambda a, b: a + b, regiones=REGIONES)
    assert llamadas == [True] and stats["credito_agotado"]


def test_medicion_cuenta_posts_y_aptos_por_tipo(tmp_path):
    salud = {medicion_apify.SALUD_POSTS: {"usd_reservado": 0.15, "posts": 4, "por_tipo": {
        "region": {"consultas": 6, "publicaciones": 60, "fichas_formales": 1, "posts": 5},
        "cargo": {"consultas": 0, "publicaciones": 0, "fichas_formales": 0, "posts": 0}}}}
    corrida = medicion_apify.de_corrida(salud)
    assert corrida["posts_por_tipo"]["region"]["publicaciones"] == 60
    medicion_apify.anotar_corrida(tmp_path, _dia(1), corrida)
    datos = medicion_apify.anotar_corrida(tmp_path, _dia(2), corrida)
    mes = medicion_apify.del_mes(datos)
    assert mes["posts_por_tipo"]["region"] == {"consultas": 12, "publicaciones": 120, "fichas_formales": 2, "posts": 10}
    assert "posts por region: 120 traídos, 12 aptos" in medicion_apify.linea(datos)
    assert "posts por" not in medicion_apify.linea({"por_dia": {}})


# ── Tope por persona ───────────────────────────────────────────────────────────────────────────────────────────────

def test_tope_por_persona_sale_de_la_config():
    datos = afinidad._config_yaml()
    assert datos["cobertura"]["posts_hasta"] == afinidad.POSTS_HASTA == 10
    assert datos["cobertura"]["posts_sin_confirmar"] == afinidad.TOPE_POSTS_SIN_CONFIRMAR == 4
    assert [afinidad.tope_posts(m) for m in (None, 0, 3, 5, 7, 10, 25)] == [5, 5, 5, 5, 7, 10, 10]


def test_cifras_de_posts_invalidas_vuelven_al_contrato(monkeypatch):
    monkeypatch.setattr(afinidad, "_config_yaml", lambda: {"cobertura": {"posts_hasta": "diez", "posts_sin_confirmar": 0}})
    assert afinidad._cifras_posts() == (10, 4)


def test_si_falla_la_de_cargo_se_conserva_lo_pagado_en_la_region(cfg, monkeypatch):
    incorporadas = []

    def buscar_posts(consultas, validas, empresas_pais=None, region=False):
        if not region:
            raise RuntimeError("Reserva central no confirmada; no ejecutar Apify.")
        return [{"id": "ficha"}], [{"id": "post", "tipo": "post"}], {"consultas": len(consultas), "posts": 1,
                                                                    "fichas_formales": 1, "usd_reservado": 0.156}
    monkeypatch.setattr(contrato, "entregable_post", lambda post: "")
    with ejecutor.activar({"configuracion": cfg}, hoy()):
        _, stats, posts = refuerzo.rescate_posts([], {}, hoy(), entrega.config(), familias.mapa(), buscar_posts,
                                                 lambda a, b: incorporadas.extend(b) or a + b, regiones=REGIONES)
    assert [p["id"] for p in posts] == ["post"] and incorporadas == [{"id": "ficha"}]
    assert "error" not in stats and "Reserva central" in stats["aviso"] and stats["usd_reservado"] == 0.156
    assert stats["por_tipo"]["cargo"]["consultas"] == 0


def test_sin_regiones_un_error_sigue_subiendo_como_antes(cfg):
    def buscar_posts(consultas, validas, empresas_pais=None):
        raise RuntimeError("falla")
    with ejecutor.activar({"configuracion": cfg}, hoy()), pytest.raises(RuntimeError):
        refuerzo.rescate_posts([], {}, hoy(), entrega.config(), familias.mapa(), buscar_posts, lambda a, b: a + b)


def test_el_post_repetido_entre_corridas_no_se_cuenta_dos_veces(cfg, monkeypatch):
    def buscar_posts(consultas, validas, empresas_pais=None, region=False):
        return [], [{"id": "mismo", "tipo": "post"}], {"consultas": len(consultas), "posts": 1}
    monkeypatch.setattr(contrato, "entregable_post", lambda post: "")
    with ejecutor.activar({"configuracion": cfg}, hoy()):
        _, stats, posts = refuerzo.rescate_posts([], {}, hoy(), entrega.config(), familias.mapa(), buscar_posts,
                                                 lambda a, b: a + b, regiones=REGIONES)
    assert len(posts) == 1 and stats["posts"] == 1


def test_si_otra_corrida_reservo_entretanto_se_recortan_las_consultas():
    class Central(apify.Presupuesto):
        def libre_hoy(self):
            return 0.16  # estado viejo: cree que queda todo el día

    control = Central({"mes": "2027-01", "reservas": {_dia(1): 0.12}}, _dia(1), mensual=5, diario=0.16)
    cliente = ClientePosts([])
    cuerpos = []
    cliente.post_json = lambda url, cuerpo, headers=None, timeout=None: (
        cuerpos.append(cuerpo) or ClientePosts.post_json(cliente, url, cuerpo))
    pa.buscar_posts(cliente, ACTOR, [f"c{i}" for i in range(12)], VALIDAS, _dia(1), maximo=300, token="t",
                    control_gasto=control, minimo_por_consulta=5)
    # Solo se reservaron 0,04: caben 2 consultas con 5 posts cada una, no 12.
    assert len(cuerpos[0]["searchQueries"]) == 2 and cuerpos[0]["maxPosts"] >= 5


def test_opciones_de_la_config_reparten_el_dia_gratis_y_con_starter():
    cfg = bodega.config()["apify"]
    region, cargo = pa.opciones_posts(cfg, region=True), pa.opciones_posts(cfg)
    # Oscar, 1 dic: las consultas por región están apagadas (0) y todo el día que dejan los reclutadores va al cargo.
    assert region == {"maximo": 0, "por_consulta": 20, "minimo_por_consulta": 5}
    assert cargo == {"maximo": cfg["posts_rescate"], "minimo_por_consulta": 5}
    consultas = [r["consulta"] for r in cfg["posts_region"]]
    class Cliente(ClientePosts):
        def post_json(self, url, cuerpo, headers=None, timeout=None):
            self.cuerpos = [*getattr(self, "cuerpos", []), cuerpo]
            return super().post_json(url, cuerpo, headers, timeout)
    for diario, cargo_corre in ((0.16, True), (0.61, True)):
        control = apify.Presupuesto({}, _dia(1), mensual=19, corrida=3, diario=diario)
        de_region, de_cargo = Cliente([]), Cliente([])
        pa.buscar_posts(de_region, ACTOR, consultas, VALIDAS, _dia(1), token="t", control_gasto=control, **region)
        pa.buscar_posts(de_cargo, ACTOR, [f"c{i}" for i in range(12)], VALIDAS, _dia(1), token="t",
                        control_gasto=control, **cargo)
        assert not getattr(de_region, "cuerpos", [])  # apagadas: no gastan
        assert bool(getattr(de_cargo, "cuerpos", [])) == cargo_corre


def test_una_segunda_pasada_del_dia_no_corre_la_region_por_migajas():
    control = apify.Presupuesto({"mes": "2027-01", "reservas": {_dia(1): 0.155}}, _dia(1), mensual=5, diario=0.16)
    cliente = ClientePosts([])
    _, _, stats = pa.buscar_posts(cliente, ACTOR, ["r1", "r2"], VALIDAS, _dia(1), token="t", control_gasto=control,
                                  **pa.opciones_posts(dict(bodega.config()["apify"], posts_region_posts=70), region=True))
    assert cliente.cargos == [] and "no queda ritmo" in stats["omitida"]

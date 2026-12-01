"""P-21.38: Apify en plan gratis, semilla única de reclutadores en español, tope 300 y seguimiento rotativo.

Sin red ni Apify de verdad: clientes falsos y autores inventados (enlaces `-ficticio`)."""
import json
from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml

from buscador import apify, reclutadores as rc, semilla_reclutadores as sem
from buscador.fuentes import publicaciones_apify as pa
from panel.repositorio import hoy
from pruebas.panel.test_posts import BUENO, ClientePosts, _post
from pruebas.test_reclutadores import RegistroFalso, _fila

RAIZ = Path(__file__).resolve().parent.parent
CFG_TODO = yaml.safe_load((RAIZ / "datos/config.yaml").read_text(encoding="utf-8"))
CFG = CFG_TODO["apify"]
ESPANOL = "https://www.linkedin.com/in/reclutadora-ejemplo/"  # el autor de `test_posts._post`
INGLES = ("We are hiring! Looking for a Product Designer to work 100% remote from Colombia or Mexico. Experience with "
          "Figma and design systems required. Send me your CV by DM or to talent@example.com")
MAPA = [{"id": "diseno-producto-ux", "consultas_es": ["diseñador ux"], "consultas": ["product designer"]}]


def _dia(n, base=None):
    return (date.fromisoformat(base or hoy()) - timedelta(days=n)).isoformat()


def _perfil(**extra):
    return {"id": "p1", "vive_en": "CO", "modalidades": ["remoto"], "idiomas": ["es"], "puede_trabajar_en": ["MX"],
            "ciudades": ["Ciudad-Ficticia"], **extra}


ROLES = [{"id": "r1", "familias": ["diseno-producto-ux"], "_perfiles": [_perfil()]}]


# ── Plan gratis y reparto del mes ──────────────────────────────────────────────────────────────────────────────────

def test_config_en_plan_gratis_con_tope_300():
    assert CFG["tope_mensual_usd"] == 5 and CFG["ritmo_diario_usd"] == 0.16
    seg = CFG["seguimiento"]
    assert seg["autores_max"] == 300 == rc.MAX_AUTORES and seg["tope_dia_usd"] == 0.16
    assert seg["semilla"]["tope_usd"] == 1.5 and seg["semilla"]["dias"] == 30
    for frase in seg["semilla"]["frases"]:
        assert frase.count(" OR ") <= 4  # como mucho 5 términos por frase
    # Con el ritmo entero del plan gratis, el seguimiento cabe con unos 57 autores al día.
    gratis = apify.Presupuesto({}, "2026-12-01", mensual=5, diario=0.16)
    assert rc.cupo(gratis, seg) == 0.16 and rc.autores_que_caben(0.16, seg["posts_por_autor_dia"]) == 57


def test_repartir_nunca_pasa_del_mes():
    """Sin gasto extra, el ritmo es el de siempre; tras la semilla (1,5 el día 1), lo que queda se reparte entre los
    días que faltan. Ningún mes pasa de 5, aunque cada día se gaste todo su ritmo."""
    assert apify.Presupuesto({}, "2026-12-01", mensual=5, diario=0.16).repartir() == 0.16
    for mes, dias in (("2026-12", 31), ("2027-02", 28), ("2026-11", 30)):
        estado = {}
        for d in range(1, dias + 1):
            dia = f"{mes}-{d:02}"
            control = apify.Presupuesto(estado, dia, mensual=5, diario=0.16)
            control.repartir()
            if d == 1:  # la semilla, con su reserva aparte
                with apify.ReservaAparte(control, 1.5) as aparte:
                    assert aparte.reservar(1.5) == 1.5
                control = apify.Presupuesto(estado, dia, mensual=5, diario=0.16)
                control.repartir()
                control.diario += sem.ritmo_extra({"fecha": dia, "usd_reservado": 1.5}, dia)
            while control.reservar(0.05):
                pass
        assert sum(estado["reservas"].values()) <= 5 + 1e-9
        assert min(estado["reservas"].values()) > 0.1  # ningún día se queda sin nada
    control = apify.Presupuesto({"mes": "2026-12", "reservas": {"2026-12-01": 1.5, "2026-12-02": 0.16}},
                                "2026-12-03", mensual=5, diario=0.16)
    assert control.repartir() == pytest.approx((5 - 1.66) / 29, abs=1e-6)
    # Lo reservado hoy no cambia el resultado (es igual en todas las pasadas del día).
    hoy_lleno = apify.Presupuesto({"mes": "2026-12", "reservas": {"2026-12-01": 1.5, "2026-12-03": 0.1}},
                                  "2026-12-03", mensual=5, diario=0.16)
    assert hoy_lleno.repartir() == pytest.approx((5 - 1.5) / 29, abs=1e-6)


def test_ritmo_extra_y_semilla_reciente():
    assert sem.ritmo_extra({"fecha": hoy(), "usd_reservado": 1.2}, hoy()) == 1.2
    assert sem.ritmo_extra({"fecha": _dia(1), "usd_reservado": 1.2}, hoy()) == 0
    assert sem.ritmo_extra(None, hoy()) == 0 and sem.ritmo_extra({"fecha": hoy(), "usd_reservado": "x"}, hoy()) == 0
    assert sem.reciente({"fecha": _dia(5)}, hoy()) and not sem.reciente({"fecha": _dia(25)}, hoy())
    assert not sem.reciente(None, hoy()) and not sem.reciente({"fecha": "basura"}, hoy())


# ── Consultas ──────────────────────────────────────────────────────────────────────────────────────────────────────

def test_consultas_frases_por_lugares_por_cargos_sin_ciudades():
    perfiles = [_perfil(), _perfil(id="p2", vive_en="ES", modalidades=["presencial"], puede_trabajar_en=[]),
                _perfil(id="p3", vive_en="US", idiomas=["en"])]
    roles = [{"id": "r1", "familias": ["diseno-producto-ux"], "_perfiles": perfiles}]
    pares = sem._hablan_espanol(roles)
    assert [p["id"] for _, p in pares] == ["p1", "p2"]  # solo quien habla español
    lugares = sem.lugares([p for _, p in pares])
    assert lugares[:2] == ["remoto", "latam"] and set(lugares[2:]) == {"Colombia", "México", "España"}
    terminos = sem.terminos(pares, MAPA, 1)
    assert len(terminos) == 1
    frases = CFG["seguimiento"]["semilla"]["frases"]
    lista = sem.consultas(frases, terminos, lugares, 200)
    assert len(lista) == len(frases) * (1 + len(lugares)) * len(terminos) and len(set(lista)) == len(lista)
    # P-21.39 (corrida 46590916637): SIEMPRE con cargo, primero sin lugar; nunca frase × lugar sola.
    assert all(f'"{terminos[0]}"' in c for c in lista)
    assert lista[:len(frases)] == [f'{f} "{terminos[0]}"' for f in frases]
    assert lista[len(frases)] == f'{frases[0]} "{terminos[0]}" remoto'
    assert not any("Ciudad-Ficticia" in c or "United States" in c for c in lista)
    assert len(sem.consultas(frases, terminos, lugares, 7)) == 7
    assert sem.consultas(frases, [], lugares, 80) == []  # sin cargos no hay consultas
    # Con dos cargos, los dos salen antes que cualquier lugar.
    dos = sem.consultas(frases, ["product designer", "ux designer"], lugares, 200)
    assert all(" remoto" not in c for c in dos[:2 * len(frases)])


def test_posts_por_consulta_entre_20_y_40():
    cfg = CFG["seguimiento"]["semilla"]
    assert sem.posts_por_consulta(cfg) == 30 and cfg["posts_por_corrida"] >= 30
    assert sem.posts_por_consulta({"posts_por_consulta": 4}) == 20
    assert sem.posts_por_consulta({"posts_por_consulta": 400}) == 40 and sem.posts_por_consulta({}) == 30
    assert sem.posts_por_consulta({"posts_por_consulta": "x"}) == 30
    # Con el tope por defecto, la reserva fija por corrida alcanza para las `consultas_max`.
    corridas = -(-cfg["consultas_max"] // cfg["consultas_por_corrida"])
    assert corridas * pa.costo_posts(cfg["posts_por_corrida"], cfg["consultas_por_corrida"]) <= cfg["tope_usd"]


def test_entrada_por_fecha_sin_posted_limit_date():
    """P-21.39: con `postedLimitDate` y relevancia, una consulta tardó 162 s en vivo y la tanda pasó de 180 s
    (TIMED-OUT). La semilla pide la ventana con `postedLimit` y orden por fecha."""
    cuerpo = pa.entrada("harvestapi/linkedin-post-search", ["q"], 30, "2026-12-01", dias=30, por_fecha=True)
    assert cuerpo["postedLimit"] == "month" and cuerpo["sortBy"] == "date" and "postedLimitDate" not in cuerpo
    assert cuerpo["maxPosts"] == 30
    assert pa.entrada("harvestapi/linkedin-post-search", ["q"], 30, "2026-12-01", dias=7, por_fecha=True)[
        "postedLimit"] == "week"
    # La recuperación (P-21.17) sigue igual.
    assert "postedLimitDate" in pa.entrada("harvestapi/linkedin-post-search", ["q"], 30, "2026-12-01", dias=30)


# ── La semilla de punta a punta (sin red) ──────────────────────────────────────────────────────────────────────────

def _semilla(items_por_corrida, filas=None, tope_usd=None, cfg=None):
    registro = RegistroFalso(filas or {})
    control = apify.Presupuesto({}, hoy(), mensual=5, diario=0.16)
    llamadas, marcas = [], []

    def buscar(lista, validas, control_gasto, al_valer, **opciones):
        items = items_por_corrida[min(len(llamadas), len(items_por_corrida) - 1)]
        llamadas.append((list(lista), opciones))
        return pa.buscar_posts(ClientePosts(items), "harvestapi/linkedin-post-search", lista, validas, hoy(),
                               token="ficticio", control_gasto=control_gasto, al_valer=al_valer, **opciones)
    resumen = sem.sembrar(cfg or CFG, hoy(), ROLES, MAPA, registro, control, buscar,
                          sirve=lambda post: "Product Designer" in post["titulo"], marca=marcas.append, tope_usd=tope_usd)
    return resumen, registro, control, llamadas, marcas


def test_semilla_registra_solo_autores_con_oferta_valida_en_espanol():
    ingles = _post(INGLES, author={"linkedinUrl": "https://www.linkedin.com/in/recruiter-ficticio/"})
    basura = _post("Me encuentro en búsqueda de nuevas oportunidades como Product Designer, remoto desde México.",
                   author={"linkedinUrl": "https://www.linkedin.com/in/busca-empleo-ficticio/"})
    resumen, registro, control, llamadas, marcas = _semilla([[_post(BUENO), ingles, basura]])
    escritos = {f["enlace"]: f for lote in registro.escritas for f in lote}
    assert set(escritos) == {ESPANOL}  # ni el de la oferta en inglés ni el que busca empleo
    assert escritos[ESPANOL]["estado"] == "seguido" and escritos[ESPANOL]["idiomas"] == ["es"]
    assert resumen["ofertas_validas"] >= 2 and resumen["ofertas_en_espanol"] >= 1
    assert resumen["autores_nuevos"] == 1 and resumen["autores_registrados"] == 1
    # Ventana larga y su propio tope, dentro del mes; la marca se guardó con lo reservado.
    _, opciones = llamadas[0]
    assert opciones["dias"] == 30 and opciones["por_fecha"] and opciones["por_consulta"] == 30
    assert all(o["maximo"] == 30 and len(lista) <= 4 for lista, o in llamadas)  # cada corrida reserva 30 posts
    assert 0 < resumen["usd_reservado"] <= 1.5 and marcas[-1] == {"fecha": hoy(), "usd_reservado": resumen["usd_reservado"],
                                                       "autores_nuevos": 1}
    assert sem.cifras_salud(marcas[-1]) == {"semilla_fecha": hoy(), "semilla_autores_nuevos": 1,
                                            "semilla_usd_reservado": resumen["usd_reservado"]}
    assert sem.cifras_salud(None) == {} and sem.cifras_salud({"fecha": hoy(), "autores_nuevos": "x"}) == {
        "semilla_fecha": hoy()}
    assert sum(control.estado["reservas"].values()) == pytest.approx(resumen["usd_reservado"])
    # El resumen (lo que va a Actions) no lleva enlaces ni nombres.
    texto = json.dumps(resumen) + sem.texto_resumen(resumen)
    assert "linkedin" not in texto and "Ana" not in texto and "Rappi" not in texto


def test_semilla_nunca_pasa_de_su_tope_ni_del_mes():
    resumen, _, control, llamadas, _ = _semilla([[]])
    assert resumen["usd_reservado"] <= 1.5 + 1e-9 and sum(control.estado["reservas"].values()) <= 1.5 + 1e-9
    assert len(llamadas) >= 2  # tandas de 10 consultas
    resumen, _, control, _, _ = _semilla([[]], tope_usd=0.3)
    assert sum(control.estado["reservas"].values()) <= 0.3 + 1e-9
    # Con el mes casi gastado, la semilla solo usa lo que queda del mes.
    registro = RegistroFalso({})
    casi = apify.Presupuesto({"mes": hoy()[:7], "reservas": {_dia(0): 4.9}}, hoy(), mensual=5, diario=0.16)
    sem.sembrar(CFG, hoy(), ROLES, MAPA, registro, casi,
                lambda lista, validas, control_gasto, al_valer, **o: pa.buscar_posts(
                    ClientePosts([]), "harvestapi/linkedin-post-search", lista, validas, hoy(), token="ficticio",
                    control_gasto=control_gasto, al_valer=al_valer, **o))
    assert sum(casi.estado["reservas"].values()) <= 5 + 1e-9


def test_semilla_sin_saldo_real_en_apify_se_detiene_en_verde():
    """La cuenta tiene menos saldo que el tope: Apify responde 402 y la semilla se para sola con un aviso (sin avería),
    anotando lo que ya encontró."""
    class SinSaldo(ClientePosts):
        def post_json(self, url, cuerpo, headers=None, timeout=None):
            if self.cargos:
                self.ultimo_error = {"http": 402, "tipo": "not-enough-usage-to-run-paid-actor"}
                return None
            return super().post_json(url, cuerpo, headers, timeout)
    cliente = SinSaldo([_post(BUENO)])
    registro = RegistroFalso({})
    control = apify.Presupuesto({}, hoy(), mensual=5, diario=0.16)
    resumen = sem.sembrar(CFG_TODO["apify"], hoy(), ROLES, MAPA, registro, control,
                          lambda lista, validas, control_gasto, al_valer, **o: pa.buscar_posts(
                              cliente, "harvestapi/linkedin-post-search", lista, validas, hoy(), token="ficticio",
                              control_gasto=control_gasto, al_valer=al_valer, **o))
    assert resumen["credito_agotado"] and "error" not in resumen and "no es una avería" in resumen["aviso"]
    assert resumen["corridas"] == 1 and resumen["autores_registrados"] == 1  # lo de la primera tanda quedó anotado
    assert control.bloqueado  # el resto del mes no se intenta gastar


def test_un_fallo_a_mitad_deja_anotados_los_autores_ya_pagados_y_el_tope_tiene_techo():
    llamadas = []
    registro = RegistroFalso({})
    control = apify.Presupuesto({}, hoy(), mensual=5, diario=0.16)

    def buscar(lista, validas, control_gasto, al_valer, **o):
        llamadas.append(1)
        if len(llamadas) == 2:
            raise RuntimeError("Reserva central no confirmada; no ejecutar Apify.")
        return pa.buscar_posts(ClientePosts([_post(BUENO)]), "harvestapi/linkedin-post-search", lista, validas, hoy(),
                               token="ficticio", control_gasto=control_gasto, al_valer=al_valer, **o)
    with pytest.raises(RuntimeError):
        sem.sembrar(CFG, hoy(), ROLES, MAPA, registro, control, buscar)
    assert {f["enlace"] for lote in registro.escritas for f in lote} == {ESPANOL}
    # «15» por «1,5»: nunca más que tope_maximo_usd (2,5).
    resumen, _, control, _, _ = _semilla([[]], tope_usd=15)
    assert resumen["tope_usd"] == 2.5 and sum(control.estado["reservas"].values()) <= 2.5 + 1e-9


class ClienteQueFalla(ClientePosts):
    """Las primeras `fallos` corridas terminan en `estado` (TIMED-OUT, como la 2.ª de la corrida 46590916637)."""

    def __init__(self, items, fallos, estado="TIMED-OUT"):
        super().__init__(items)
        self.fallos, self.cuerpos, self.estado = fallos, [], estado

    def post_json(self, url, cuerpo, headers=None, timeout=None):
        self.cuerpos.append(cuerpo)
        if "/runs?" in url and len(self.cuerpos) <= self.fallos:
            self.cargos.append(url)
            if self.estado is None:  # Apify no confirmó el inicio (sin estado): no se relanza
                return None
            return {"data": {"id": "run", "status": self.estado, "defaultDatasetId": "d", "usageTotalUsd": 0.01}}
        return super().post_json(url, cuerpo, headers, timeout)


def _semilla_con_fallos(fallos, items=None, estado="TIMED-OUT"):
    cliente = ClienteQueFalla(items if items is not None else [_post(BUENO)], fallos, estado)
    registro = RegistroFalso({})
    control = apify.Presupuesto({}, hoy(), mensual=5, diario=0.16)
    roles = [{"id": "r1", "familias": ["diseno-producto-ux"], "_perfiles": [_perfil()]}]
    mapa = [dict(MAPA[0], consultas=["product designer", "ux designer", "product ux designer"])]
    resumen = sem.sembrar(CFG, hoy(), roles, mapa, registro, control,
                          lambda lista, validas, control_gasto, al_valer, **o: pa.buscar_posts(
                              cliente, "harvestapi/linkedin-post-search", lista, validas, hoy(), token="ficticio",
                              control_gasto=control_gasto, al_valer=al_valer, **o))
    return resumen, cliente, registro


def test_una_corrida_fallida_se_reintenta_con_menos_posts_y_la_semilla_sigue():
    resumen, cliente, registro = _semilla_con_fallos(1)
    assert "error" not in resumen and resumen["corridas_fallidas"] == 1 and resumen["tandas_perdidas"] == 0
    assert "TIMED-OUT ×1" in resumen["aviso"] and "al reintentar" in resumen["aviso"]
    assert resumen["usd_reportado"] >= 0.01 and "estados_fallidos" not in resumen  # lo cobrado por la fallida cuenta
    assert cliente.cuerpos[0]["maxPosts"] == 30 and cliente.cuerpos[1]["maxPosts"] == 15  # el reintento, la mitad
    assert cliente.cuerpos[1]["searchQueries"] == cliente.cuerpos[0]["searchQueries"]
    assert all(c["sortBy"] == "date" and "postedLimitDate" not in c for c in cliente.cuerpos)
    assert resumen["corridas"] == len(cliente.cuerpos) - 1 >= 2  # siguió con las demás tandas
    assert resumen["consultas"] == resumen["consultas_previstas"]
    assert {f["enlace"] for lote in registro.escritas for f in lote} == {ESPANOL}
    assert "Corridas de Apify fallidas | 1" in sem.texto_resumen(resumen)


def test_una_tanda_que_falla_dos_veces_se_salta_y_tres_seguidas_paran():
    resumen, cliente, _ = _semilla_con_fallos(2)
    assert resumen["tandas_perdidas"] == 1 and resumen["corridas_fallidas"] == 2 and resumen["corridas"] >= 1
    assert resumen["consultas"] == resumen["consultas_previstas"] - len(cliente.cuerpos[0]["searchQueries"])
    resumen, cliente, _ = _semilla_con_fallos(99, items=[])
    assert resumen["tandas_perdidas"] == sem.FALLOS_SEGUIDOS_MAX and resumen["corridas"] == 0
    assert len(cliente.cuerpos) == 2 * sem.FALLOS_SEGUIDOS_MAX and "se detuvo" in resumen["aviso"]
    assert "error" not in resumen and "se perdieron" in resumen["aviso"]


def test_un_error_sin_estado_no_se_relanza():
    """«Apify no confirmó el inicio» (o estado/dataset sin leer): la corrida pudo cobrar o seguir viva; no se relanza,
    la tanda se pierde y la semilla sigue."""
    resumen, cliente, _ = _semilla_con_fallos(1, estado=None)
    assert resumen["corridas_fallidas"] == 1 and resumen["tandas_perdidas"] == 1
    assert cliente.cuerpos[1]["searchQueries"] != cliente.cuerpos[0]["searchQueries"]  # pasó a la tanda siguiente
    assert "sin estado ×1" in resumen["aviso"] and resumen["corridas"] >= 1


def test_semilla_sin_perfiles_en_espanol_no_gasta():
    roles = [{"id": "r1", "familias": ["diseno-producto-ux"], "_perfiles": [_perfil(idiomas=["en"])]}]
    control = apify.Presupuesto({}, hoy(), mensual=5, diario=0.16)
    resumen = sem.sembrar(CFG, hoy(), roles, MAPA, RegistroFalso({}), control, lambda *a, **k: pytest.fail("no corre"))
    assert resumen["omitida"] and control.estado["reservas"] == {}


def test_semilla_sin_registro_no_gasta():
    class SinTabla(RegistroFalso):
        def leer(self):
            raise RuntimeError("falta la tabla reclutadores (SQL 025): «Preparar Supabase» la instala")
    control = apify.Presupuesto({}, hoy(), mensual=5, diario=0.16)
    with pytest.raises(RuntimeError):
        sem.sembrar(CFG, hoy(), ROLES, MAPA, SinTabla({}), control, lambda *a, **k: pytest.fail("no corre"))
    assert control.estado["reservas"] == {}


# ── Rotación del seguimiento ───────────────────────────────────────────────────────────────────────────────────────

def _autores(n, ofertas=lambda i: 0):
    filas = {}
    for i in range(n):
        enlace = f"https://www.linkedin.com/in/autor-ficticio-{i:03}/"
        k = ofertas(i)
        filas[enlace] = _fila(enlace, estado="seguido" if k else "candidato", ultima=1,
                              por_dia={_dia(1): [k, k]} if k else {})
        filas[enlace]["ultima_oferta"] = _dia(1)
    return filas


def test_rotacion_los_mejores_cada_dia_y_los_demas_por_turnos():
    """300 autores, 57 caben al día: los 29 de mejor historial todos los días y los demás rotan (nadie se queda sin
    revisar más de ~10 días)."""
    filas = _autores(300, ofertas=lambda i: 5 if i < 40 else 0)
    vistos, base = {}, hoy()
    for d in range(12):
        dia = (date.fromisoformat(base) + timedelta(days=d)).isoformat()
        elegidos = rc.rotar(filas, dia, set(), 57, 0.5)
        assert len(elegidos) == 57
        mejores = elegidos[:29]
        assert all(rc.puntaje(f, dia)[0] >= 1 for f in mejores) or d > 0
        for f in elegidos:
            f["seguido_en"] = dia
            vistos.setdefault(f["enlace"], []).append(d)
    assert len(vistos) == 300  # todos se revisaron en 12 días


def test_rotacion_sin_historial_reparte_por_antiguedad_y_nunca_bajas():
    filas = _autores(10)
    filas[next(iter(filas))]["estado"] = "baja"
    filas[list(filas)[1]]["seguido_en"] = hoy()  # ya consultado hoy
    primero = rc.rotar(filas, hoy(), set(), 3)
    assert len(primero) == 3 and not {f["enlace"] for f in primero} & set(list(filas)[:2])
    viejo = list(filas)[9]
    for f in filas.values():
        if f["estado"] != "baja" and f["enlace"] != viejo:
            f["seguido_en"] = _dia(1)
    filas[viejo]["seguido_en"] = _dia(8)
    assert rc.rotar(filas, hoy(), set(), 1)[0]["enlace"] == viejo  # el que hace más que no se consulta
    assert len(rc.rotar(filas, hoy(), set(), 100)) == 9  # todos menos la baja


def test_seguimiento_rotativo_nunca_pasa_de_016_y_da_cifras_por_autor(monkeypatch):
    monkeypatch.setattr(rc, "familias_cortas", lambda *a, **k: {"diseno-producto-ux"})
    filas = _autores(300, ofertas=lambda i: 3 if i < 50 else 0)
    registro = RegistroFalso(filas)
    seg = rc.Seguimiento(CFG, hoy(), registro)
    control, llamadas = apify.Presupuesto({}, hoy(), mensual=5, diario=0.16), []

    def buscar(enlaces, validas, empresas_pais, actor=None, **opciones):
        llamadas.append(list(enlaces))
        return pa.buscar_posts(ClientePosts([]), actor, enlaces, validas, hoy(), token="ficticio",
                               control_gasto=control, **opciones)
    seg.seguir([], {}, {"roles": []}, buscar, lambda v, n: v + n, control)
    assert len(llamadas[0]) == 57 and control.estado["reservas"][hoy()] <= 0.16
    assert seg.cifras["autores_vigentes"] == 300 and "posts_por_autor" in seg.cifras and "validas_por_autor" in seg.cifras


# ── Estado central como en la Bodega (fallo en vivo del 1 dic, corrida 46589673235) ───────────────────────────────

def test_estado_central_con_la_marca_de_instalacion_sin_variable(monkeypatch):
    """En vivo no hay variable ESTADO_SUPABASE_ACTIVO: la Bodega la deduce de la marca de la instalación automática
    (`preparar`). La semilla usa la misma regla, solo leyendo (sin migraciones)."""
    from buscador import preparar
    monkeypatch.delenv("ESTADO_SUPABASE_ACTIVO", raising=False)
    monkeypatch.setattr(preparar, "trasladada_rest", lambda sesion=None: False)
    monkeypatch.setattr(preparar, "marca", lambda sesion=None: {"migraciones": {"025": "a" * 64}})
    assert sem.central_activo() == (True, "")
    monkeypatch.setattr(preparar, "marca", lambda sesion=None: None)
    activo, motivo = sem.central_activo()
    assert not activo and "no gasta" in motivo
    monkeypatch.setattr(preparar, "trasladada_rest", lambda sesion=None: True)
    assert sem.central_activo() == (False, preparar.TRASLADADA)
    monkeypatch.setenv("ESTADO_SUPABASE_ACTIVO", "true")
    assert sem.central_activo() == (True, "")


def test_main_con_marca_de_instalacion_pasa_el_control_central(monkeypatch):
    """Sin la variable, `main` ya no se detiene en «sin estado central» si la instalación automática está hecha."""
    from buscador import preparar
    import panel.repositorio as repositorio
    monkeypatch.delenv("ESTADO_SUPABASE_ACTIVO", raising=False)
    monkeypatch.setenv("APIFY_TOKEN", "ficticio")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr(preparar, "trasladada_rest", lambda sesion=None: False)
    monkeypatch.setattr(preparar, "marca", lambda sesion=None: {"migraciones": {"025": "a" * 64}})

    class RepoFalso:
        def ajuste(self, clave):
            return {"fecha": hoy()}  # una semilla de hoy: se detiene en verde antes de gastar

        def operativa(self, fecha):
            return None
    monkeypatch.setattr(repositorio, "RepositorioSupabase", RepoFalso)
    assert sem.main([]) == 0

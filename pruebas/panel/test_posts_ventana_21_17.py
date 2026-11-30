"""P-21.17 (Oscar, 30 nov: «traer todas las ofertas posibles, de una vez»).
(1) Recuperación única: los posts de la ventana de quien va bajo su meta (su mayor «antigüedad máxima de publicación»,
    hasta 30 días), una sola vez y con una reserva aparte que no toca el ritmo del día.
(2) `_posts` acepta para cada persona los posts publicados dentro de su `antiguedad_dias` (hasta 30) y su enlace vale
    para compartir mientras el post siga en esa ventana."""
from datetime import date, datetime, timedelta, timezone

import pytest

from buscador import apify, catalogo, entrega, familias, refuerzo, vacante
from buscador.fuentes import publicaciones_apify as pa
from panel import afinidad, ejecutor
from panel.afinidad import MARCA_VENTANA_POST, enlace_utilizable, ventana_post
from panel.repositorio import configuracion_demo, hoy
from pruebas.panel.test_posts import BUENO, VALIDAS, ClientePosts, _post
from pruebas.postgrest_falso import como_postgrest


def _hace(dias):
    return (date.fromisoformat(hoy()) - timedelta(days=dias)).isoformat()


# ── (1) Recuperación única ────────────────────────────────────────────────────────────────────────────────────────

def test_entrada_con_dias_pide_la_fecha_exacta_y_sin_dias_las_24_h():
    normal = pa.entrada("harvestapi/linkedin-post-search", ["q"], 5, "2026-12-01")
    assert normal["postedLimit"] == "24h" and "postedLimitDate" not in normal
    larga = pa.entrada("harvestapi/linkedin-post-search", ["q"], 5, "2026-12-01", dias=14)
    assert larga["postedLimitDate"] == "2026-11-17" and larga["postedLimit"] == "month"
    assert larga["sortBy"] == "relevance"  # por fecha, solo llegarían los más nuevos (ya traídos por la diaria)


class ClienteCuerpo(ClientePosts):
    def post_json(self, url, cuerpo, headers=None, timeout=None):
        self.cuerpo = cuerpo
        return super().post_json(url, cuerpo, headers, timeout)


def test_buscar_posts_con_dias_descarta_lo_mas_viejo():
    item = lambda d, n: _post(BUENO + f" Ref {n}.", postedAt={"date": _hace(d) + "T10:00:00.000Z"},  # noqa: E731
                              linkedinUrl=f"https://www.linkedin.com/posts/r_hiring-activity-73912345678901234{n:02d}")
    cliente = ClienteCuerpo([item(10, 1), item(15, 2)])
    _, posts, stats = pa.buscar_posts(cliente, "harvestapi/linkedin-post-search", ["q"], VALIDAS, hoy(), token="t",
                                      control_gasto=apify.Presupuesto({}, hoy()), dias=14)
    assert cliente.cuerpo["postedLimitDate"] == _hace(14)
    assert [p["fecha_publicacion"] for p in posts] == [_hace(10)] and stats["descartadas"] == {"fuera del plazo": 1}


def test_reserva_aparte_no_toca_el_ritmo_del_dia():
    estado = {}
    control = apify.Presupuesto(estado, hoy(), mensual=19, corrida=3, diario=0.61)
    assert control.reservar(0.2) == 0.2
    with apify.ReservaAparte(control, 0.5) as aparte:
        assert aparte.libre_hoy() == 0.5  # nunca más que su tope, aunque al día le quede 0,41
        assert aparte.reservar(0.3) == 0.3 and aparte.reservar(0.4) == pytest.approx(0.2, abs=1e-5)
        assert aparte.reservar(0.1) == 0.0
    assert aparte.usado == pytest.approx(0.5, abs=1e-5)
    assert control.reservar(1) == pytest.approx(0.41, abs=1e-5)  # el día sigue con su 0,61 completo
    assert estado["reservas"][hoy()] == pytest.approx(1.11, abs=1e-5)


def test_reserva_aparte_respeta_el_tope_del_mes():
    control = apify.Presupuesto({"mes": hoy()[:7], "reservas": {"2000-01-01": 18.8}}, hoy(), mensual=19, diario=0.61)
    with apify.ReservaAparte(control, 0.5) as aparte:
        assert aparte.reservar(0.5) == pytest.approx(0.2, abs=1e-5)


def _opciones(dias=14):
    return {"dias": dias, "tope_usd": 0.5}


def test_recuperacion_una_sola_vez_con_la_marca_en_supabase_antes_de_apify():
    estado, llamadas, durable = {}, [], []
    marca = refuerzo.MarcaRecuperacion(estado, leer=lambda: None, guardar=durable.append)
    control = apify.Presupuesto({}, hoy(), mensual=19, diario=0.61)

    def correr(aparte):
        llamadas.append(aparte.reservar(0.3))
        assert durable and durable[-1]["usd_reservado"] == 0.3  # anotada antes de ejecutar en Apify
        return ["v"], {"posts": 3}, ["p"]
    assert refuerzo.recuperacion_pendiente(marca, _opciones())
    vacantes, stats, posts = refuerzo.recuperar_posts(marca, control, hoy(), _opciones(), correr)
    assert vacantes == ["v"] and posts == ["p"] and stats["hecha"] and stats["dias"] == 14
    assert estado[refuerzo.RECUPERACION_POSTS] == durable[-1] == {"fecha": hoy(), "dias": 14, "usd_reservado": 0.3}
    assert not refuerzo.recuperacion_pendiente(marca, _opciones())  # la corrida siguiente ya no la hace
    assert llamadas == [0.3] and control.diario == pytest.approx(0.91)  # 0,61 del día + lo usado aparte


def test_la_marca_de_supabase_vale_aunque_el_estado_de_la_corrida_fallida_se_perdiera():
    """Una avería guarda `estado` en el grupo «fallida»: la corrida siguiente lo ve vacío, pero la marca de Supabase
    evita pagar otra vez y le devuelve al ritmo de hoy lo reservado aparte."""
    guardada = {"fecha": hoy(), "dias": 14, "usd_reservado": 0.5}
    marca = refuerzo.MarcaRecuperacion({}, leer=lambda: guardada)
    assert not refuerzo.recuperacion_pendiente(marca, _opciones())
    assert marca.ritmo_extra(hoy()) == 0.5 and marca.ritmo_extra(_hace(-1)) == 0.0


def test_supabase_caido_no_tumba_la_marca():
    def falla(*_):
        raise RuntimeError("Supabase")
    marca = refuerzo.MarcaRecuperacion({}, leer=falla, guardar=falla)
    assert refuerzo.recuperacion_pendiente(marca, _opciones())
    marca.anotar({"fecha": hoy()})
    assert not refuerzo.recuperacion_pendiente(marca, _opciones())  # queda en el estado


def test_recuperacion_sin_reserva_queda_pendiente_y_con_error_tras_reservar_no_se_repite():
    marca = refuerzo.MarcaRecuperacion({})
    control = apify.Presupuesto({}, hoy(), mensual=19, diario=0.61)
    refuerzo.recuperar_posts(marca, control, hoy(), _opciones(), lambda a: ([], {"omitida": "nadie"}, []))
    assert refuerzo.recuperacion_pendiente(marca, _opciones())  # nadie iba bajo: se intenta en la próxima

    def falla(aparte):
        aparte.reservar(0.1)
        raise RuntimeError("Apify")
    with pytest.raises(RuntimeError):
        refuerzo.recuperar_posts(marca, control, hoy(), _opciones(), falla)
    assert not refuerzo.recuperacion_pendiente(marca, _opciones())  # lo reservado no se vuelve a pagar
    assert control.diario == pytest.approx(0.71)
    assert not refuerzo.recuperacion_pendiente(refuerzo.MarcaRecuperacion({}), {"tope_usd": 0})  # sin configurar


@pytest.fixture
def cfg():
    c = configuracion_demo()
    for p in c["perfiles"][1:3]:
        p["activo"] = False
    return c


def test_dias_de_la_recuperacion_son_los_de_quien_va_bajo(cfg):
    cfg["perfiles"][0]["antiguedad_dias"] = 21
    with ejecutor.activar({"configuracion": cfg}, hoy()):
        assert refuerzo.dias_recuperacion([], {}, hoy(), entrega.config(), tope=30) == 21
        assert refuerzo.dias_recuperacion([], {}, hoy(), entrega.config(), tope=14) == 14


# ── (2) Ventana de posts = la antigüedad máxima de la persona ─────────────────────────────────────────────────────

def test_ventana_post_va_con_la_antiguedad_del_perfil_hasta_30():
    assert ventana_post({"antiguedad_dias": 14}) == 14 and ventana_post({"antiguedad_dias": 7}) == 7
    assert ventana_post({"antiguedad_dias": 90}) == afinidad.ANTIGUEDAD_SISTEMA and ventana_post({}) == 14


def _asignar(cfg, antiguedad, dias_post, meta=10):
    """Una persona sin vacantes de hoy y un post apto publicado hace `dias_post` días (visto hoy, como lo deja la
    recuperación). Devuelve las asignaciones de posts de esa persona."""
    p = cfg["perfiles"][0]
    p["meta_diaria"], p["antiguedad_dias"] = meta, antiguedad
    with ejecutor.activar({"configuracion": cfg}, hoy()):
        item = _post(BUENO, postedAt={"date": _hace(dias_post) + "T10:00:00.000Z"})
        v, _ = pa.a_vacante(item, {f["id"] for f in familias.mapa()}, hoy())
        post = vacante.crear_post(v["titulo"], v["empresa"], v["enlace"], v["ubicacion"], v["descripcion"], v["fecha"],
                                  v["remoto"], v["contacto"], hoy())
    filas_catalogo = [catalogo.fila(post, post["vista_en"])]
    asignaciones = []

    class Repo:
        ejecucion = None

        @como_postgrest
        def pedir(self, metodo, ruta, **op):
            params = op.get("params") or {}
            if params.get("offset"):
                return []
            if ruta == "panel_ejecuciones":
                if metodo == "POST":
                    self.ejecucion = {"id": "e1", **op["json"]}
                elif metodo == "PATCH":
                    self.ejecucion.update(op["json"])
                return [self.ejecucion] if self.ejecucion else []
            if ruta == "catalogo_vacantes":
                return filas_catalogo
            if ruta == "panel_asignaciones" and metodo != "GET":
                asignaciones.extend(op["json"])
            return []
    ejecutor.registrar(Repo(), {"revision": 1, "configuracion": cfg}, hoy())
    return [a for a in asignaciones if a["perfil_id"] == p["id"] and {"tipo": "post"} in a["explicacion"]]


def test_perfil_de_14_dias_recibe_un_post_de_10_y_el_de_7_no(cfg):
    recibidos = _asignar(cfg, 14, 10)
    assert len(recibidos) == 1 and {MARCA_VENTANA_POST: 14} in recibidos[0]["explicacion"]
    assert _asignar(configuracion_demo_activa(), 7, 10) == []


def test_post_de_ayer_sigue_llegando_y_los_bordes_de_la_ventana(cfg):
    assert len(_asignar(cfg, 14, 1)) == 1
    assert _asignar(configuracion_demo_activa(), 30, 29)  # hasta 30 días
    assert _asignar(configuracion_demo_activa(), 7, 8) == []


def test_quien_ya_cumple_no_recibe_posts_aunque_esten_en_su_ventana(cfg, monkeypatch):
    """Quien ya llegó a su tope de posts no recibe un post de su ventana (la ventana no cambia nada para ella)."""
    monkeypatch.setattr(ejecutor.Completar, "objetivo_posts", lambda self, p: 0)
    assert _asignar(cfg, 14, 3) == []


def configuracion_demo_activa():
    c = configuracion_demo()
    for p in c["perfiles"][1:3]:
        p["activo"] = False
    return c


def _fila_post(publicado_hace, comprobado_hace, ventana=None):
    ahora = datetime.now(timezone.utc)
    post = vacante.crear_post("Product Designer", "Rappi",
                              "https://www.linkedin.com/posts/r_hiring-activity-7391234567890123456", "Colombia",
                              "Buscamos Product Designer remoto. Escríbeme por DM.", _hace(publicado_hace), True,
                              {"perfil": "https://www.linkedin.com/in/reclutadora-ejemplo"}, hoy(),
                              capturada=(ahora - timedelta(days=comprobado_hace)).isoformat())
    explicacion = [{"tipo": "post"}, *([{MARCA_VENTANA_POST: ventana}] if ventana else [])]
    return {"catalogo_vacantes": {"status": "active", "datos": post}, "explicacion": explicacion}, ahora


def test_post_vale_para_compartir_mientras_siga_en_la_ventana_de_la_persona():
    fila, ahora = _fila_post(10, 9, ventana=14)
    assert enlace_utilizable(fila, ahora)  # leído hace 9 días, publicado hace 10: dentro de sus 14
    fila, ahora = _fila_post(10, 9)
    assert not enlace_utilizable(fila, ahora)  # sin la marca (asignación anterior al cambio): sus 96 h de siempre
    fila, ahora = _fila_post(10, 9, ventana=7)
    assert not enlace_utilizable(fila, ahora)  # fuera de los 7 días de esa persona
    fila, ahora = _fila_post(1, 1, ventana=7)
    assert enlace_utilizable(fila, ahora)


# ── Fallo en vivo del 30 nov («Buscar ahora» 46527163635): ritmo del día gastado → la recuperación no corría ─────────

class CentralFalsa:
    """Imita `apify_reservar_ritmo` (SQL 023): least(monto, mes, día, corrida) y exige día ≤ mes."""

    def __init__(self, reservado_hoy):
        self.presupuesto = {"mes": hoy()[:7], "reservas": {hoy(): reservado_hoy}}
        self.ejecucion, self.corridas = "e1", 0.0

    def _validar_presupuesto(self, estado):
        assert isinstance(estado.get("reservas"), dict)

    def guardar_presupuesto(self, estado):
        pass

    def rpc(self, nombre, cuerpo):
        assert nombre == "apify_reservar_ritmo" and cuerpo["p_diario"] <= cuerpo["p_mensual"]
        reservas = self.presupuesto["reservas"]
        micro = lambda x: int(round(x * 1_000_000))  # noqa: E731
        n = max(0, min(cuerpo["p_monto"], cuerpo["p_mensual"] - micro(sum(reservas.values())),
                       cuerpo["p_diario"] - micro(reservas.get(hoy(), 0)), cuerpo["p_corrida"] - micro(self.corridas)))
        reservas[hoy()] = reservas.get(hoy(), 0) + n / 1_000_000
        self.corridas += n / 1_000_000
        return {"monto_micro": n, "estado": dict(self.presupuesto, reservas=dict(reservas))}


def _control(tipo, reservado_hoy):
    if tipo == "local":
        return apify.Presupuesto({"mes": hoy()[:7], "reservas": {hoy(): reservado_hoy}}, hoy(), mensual=19, corrida=3,
                                 diario=0.61)
    from buscador.estado_operativo import PresupuestoCentral
    return PresupuestoCentral(CentralFalsa(reservado_hoy), hoy(), 19, 3, 0.61)


@pytest.mark.parametrize("tipo", ["local", "central"])
@pytest.mark.parametrize("reservado_hoy", [0.61, 1.5])
def test_con_el_ritmo_del_dia_agotado_la_recuperacion_corre_con_su_reserva(tipo, reservado_hoy):
    control = _control(tipo, reservado_hoy)
    assert control.libre_hoy() == 0  # el ritmo del día (0,61) ya está gastado: la búsqueda diaria no corre
    marca, cliente = refuerzo.MarcaRecuperacion({}), ClienteCuerpo([_post(BUENO)])

    def correr(aparte):  # como `bodega`: consultas por región con su mínimo por consulta, con la reserva aparte
        _, posts, stats = pa.buscar_posts(cliente, "harvestapi/linkedin-post-search", ["q1", "q2"], VALIDAS, hoy(),
                                          maximo=120, token="t", control_gasto=aparte, por_consulta=20,
                                          minimo_por_consulta=5, dias=14)
        return [], stats, posts
    _, stats, posts = refuerzo.recuperar_posts(marca, control, hoy(), _opciones(), correr)
    assert "omitida" not in stats and stats["hecha"] and len(posts) == 1
    assert 0 < marca.valor["usd_reservado"] <= 0.5 and cliente.cuerpo["postedLimitDate"] == _hace(14)
    assert control.libre_hoy() == 0  # al salir, el ritmo del día sigue agotado (lo aparte no le suma ni le quita)

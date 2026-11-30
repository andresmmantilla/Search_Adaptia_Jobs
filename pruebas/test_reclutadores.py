"""P-20.3: registro privado de reclutadores y seguimiento diario de sus posts.

Sin red ni Apify de verdad: clientes y sesiones falsos, autores y empresas inventados (enlaces `-ficticio`). Se prueba:
el enlace canónico del autor, las reglas de alta/baja/borrado y el tope, el cupo del día (cuenta gratis = 0; Starter
= hasta 0,16, sin pasar de los topes), el actor de perfiles sin cookies, que sus posts van por el mismo filtro, que
nada de los autores llega a las cifras públicas y la migración 025 (privada, en el respaldo y en el traspaso)."""
import json
from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml

from buscador import apify, diagnostico_migraciones, estado_privado, medicion_apify, migraciones, reclutadores as rc, respaldo
from buscador.fuentes import publicaciones_apify as pa
from panel.repositorio import configuracion_demo, hoy
from pruebas.panel.test_posts import BUENO, VALIDAS, ClientePosts, _post

RAIZ = Path(__file__).resolve().parent.parent
PERSONA = "https://www.linkedin.com/in/autor-ficticio-001/"
EMPRESA = "https://www.linkedin.com/company/empresa-ficticia-sa/"
ACTOR = "harvestapi/linkedin-profile-posts"


def _dia(n):
    return (date.fromisoformat(hoy()) - timedelta(days=n)).isoformat()


def _fila(enlace=PERSONA, estado="seguido", ultima=0, por_dia=None, **extra):
    tipo = "empresa" if "/company/" in enlace else "persona"
    return {"enlace": enlace, "tipo": tipo, "estado": estado, "alta": _dia(max(ultima, 5)), "ultima_oferta": _dia(ultima),
            "seguido_en": None, "por_dia": por_dia if por_dia is not None else {_dia(ultima): [1, 1]},
            "familias": [], "idiomas": [], "regiones": [], **extra}


def _obs(ofertas=1, aptas=0, tipo="persona"):
    return {"tipo": tipo, "ofertas": ofertas, "aptas": aptas, "familias": ["diseno-producto-ux"], "idiomas": ["es"],
            "regiones": ["CO"]}


# ── Enlace del autor ───────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("url, esperado", [
    ("https://www.linkedin.com/in/autor-ficticio-001?miniProfileUrn=abc", (PERSONA, "persona")),
    ("https://es.linkedin.com/in/autor-ficticio-001/", (PERSONA, "persona")),
    ("http://linkedin.com/company/empresa-ficticia-sa", (EMPRESA, "empresa")),
    ("https://www.linkedin.com/in/ACoAAFicticio123/", ("https://www.linkedin.com/in/ACoAAFicticio123/", "persona")),
    ("https://www.linkedin.com/school/universidad-ficticia/", ("", "")),
    ("https://www.linkedin.com/in/autor-ficticio-001/details/experience/", ("", "")),
    ("https://linkedin.example.org/in/autor-ficticio-001/", ("", "")),
    ("javascript:alert(1)", ("", "")),
    ("", ("", "")),
])
def test_enlace_canonico_del_autor(url, esperado):
    assert rc.enlace_autor({"author": {"linkedinUrl": url}}) == esperado


# ── Reglas del registro ────────────────────────────────────────────────────────────────────────────────────────────

def test_alta_con_un_post_apto_o_con_dos_ofertas_en_14_dias():
    escribir, borrar, cifras = rc.actualizar({}, {PERSONA: _obs(aptas=1), EMPRESA: _obs(tipo="empresa")}, hoy())
    por = {f["enlace"]: f for f in escribir}
    assert por[PERSONA]["estado"] == "seguido" and por[EMPRESA]["estado"] == "candidato"
    assert por[PERSONA]["alta"] == por[PERSONA]["ultima_oferta"] == hoy() and por[PERSONA]["por_dia"] == {hoy(): [1, 1]}
    assert cifras == {"autores_registrados": 2, "autores_seguidos": 1, "altas": 1, "bajas": 0, "borrados": 0}
    assert not borrar
    # La segunda oferta válida de la empresa, otro día dentro de los 14, la da de alta.
    candidato = _fila(EMPRESA, estado="candidato", ultima=10, por_dia={_dia(10): [1, 0]})
    escribir, _, cifras = rc.actualizar({EMPRESA: candidato}, {EMPRESA: _obs(tipo="empresa")}, hoy())
    assert escribir[0]["estado"] == "seguido" and cifras["altas"] == 1
    # Fuera de los 14 días no basta.
    candidato = _fila(EMPRESA, estado="candidato", ultima=20, por_dia={_dia(20): [1, 0]})
    escribir, _, _ = rc.actualizar({EMPRESA: candidato}, {EMPRESA: _obs(tipo="empresa")}, hoy())
    assert escribir[0]["estado"] == "candidato" and escribir[0]["alta"] == _dia(20)


def test_dos_pasadas_del_mismo_dia_no_suman_el_mismo_post():
    fila = _fila(estado="candidato", ultima=0, por_dia={hoy(): [1, 0]})
    escribir, _, _ = rc.actualizar({PERSONA: fila}, {PERSONA: _obs(ofertas=1)}, hoy())
    assert escribir[0]["por_dia"] == {hoy(): [1, 0]} and escribir[0]["estado"] == "candidato"


def test_baja_a_30_dias_y_borrado_a_90_y_candidato_a_30():
    seguido_viejo = _fila(PERSONA, ultima=31)
    candidato_viejo = _fila("https://www.linkedin.com/in/autor-ficticio-002/", estado="candidato", ultima=31)
    baja_muy_vieja = _fila(EMPRESA, estado="baja", ultima=91)
    reciente = _fila("https://www.linkedin.com/in/autor-ficticio-003/", ultima=29)
    filas = {f["enlace"]: f for f in (seguido_viejo, candidato_viejo, baja_muy_vieja, reciente)}
    escribir, borrar, cifras = rc.actualizar(filas, {}, hoy())
    por = {f["enlace"]: f for f in escribir}
    assert borrar == {candidato_viejo["enlace"], EMPRESA}
    assert por[PERSONA]["estado"] == "baja" and por[PERSONA]["por_dia"] == {}  # recorta a 30 días
    assert reciente["enlace"] not in por  # sin cambios: no se reescribe
    assert cifras["bajas"] == 1 and cifras["borrados"] == 2 and cifras["autores_seguidos"] == 1
    # Una baja que vuelve a publicar una oferta apta vuelve a seguirse.
    escribir, _, cifras = rc.actualizar({PERSONA: dict(por[PERSONA])}, {PERSONA: _obs(aptas=1)}, hoy())
    assert escribir[0]["estado"] == "seguido" and cifras["altas"] == 1


def test_tope_de_autores_deja_los_de_mas_ofertas_utiles():
    filas = {f"https://www.linkedin.com/in/autor-ficticio-{i}/":
             _fila(f"https://www.linkedin.com/in/autor-ficticio-{i}/", ultima=1, por_dia={_dia(1): [i, i]})
             for i in range(1, 5)}
    escribir, _, cifras = rc.actualizar(filas, {}, hoy(), maximo=2)
    estados = {f["enlace"].split("-")[-1]: f["estado"] for f in escribir}
    assert estados == {"1/": "candidato", "2/": "candidato"} and cifras["autores_seguidos"] == 2


def test_consultados_hoy_no_se_vuelven_a_pagar_en_la_segunda_pasada():
    filas = {PERSONA: _fila(PERSONA, ultima=1), EMPRESA: _fila(EMPRESA, ultima=1, familias=["diseno-producto-ux"])}
    assert [f["enlace"] for f in rc.a_seguir(filas, hoy(), {"diseno-producto-ux"})] == [EMPRESA, PERSONA]
    escribir, _, _ = rc.actualizar(filas, {}, hoy(), consultados=[EMPRESA])
    assert [f["seguido_en"] for f in escribir] == [hoy()]
    filas[EMPRESA] = escribir[0]
    assert [f["enlace"] for f in rc.a_seguir(filas, hoy(), {"diseno-producto-ux"})] == [PERSONA]


# ── Presupuesto ────────────────────────────────────────────────────────────────────────────────────────────────────

CFG = yaml.safe_load((RAIZ / "datos/config.yaml").read_text(encoding="utf-8"))["apify"]


def test_cupo_cuenta_gratis_cero_y_starter_hasta_016():
    seg = CFG["seguimiento"]
    gratis = apify.Presupuesto({}, hoy(), mensual=5, diario=0.16)
    assert rc.cupo(gratis, seg) == 0
    starter = apify.Presupuesto({}, hoy(), mensual=19, diario=0.61)
    assert rc.cupo(starter, seg) == 0.16
    # Lo ya reservado hoy (p. ej. la búsqueda de una pasada anterior) cuenta: nunca se pasa del ritmo del día.
    usado = apify.Presupuesto({"mes": hoy()[:7], "reservas": {hoy(): 0.5}}, hoy(), mensual=19, diario=0.61)
    assert rc.cupo(usado, seg) == 0
    assert rc.autores_que_caben(0.16, seg["posts_por_autor_dia"]) == 57


def test_tope_limita_la_reserva_y_delega_el_resto():
    control = apify.Presupuesto({}, hoy(), mensual=19, diario=0.61)
    tope = rc.Tope(control, 0.16)
    assert tope.reservar(0.637) == 0.16 and tope.reservar(0.1) == 0.0
    assert not tope.bloqueado and tope.hoy == hoy() and control.estado["reservas"][hoy()] == 0.16


def test_entrada_del_actor_de_perfiles_sin_cookies_ni_compartidos():
    e = pa.entrada(ACTOR, [PERSONA, EMPRESA], 5, hoy())
    assert e == {"targetUrls": [PERSONA, EMPRESA], "maxPosts": 5, "postedLimit": "24h", "includeReposts": False,
                 "scrapeReactions": False, "scrapeComments": False}
    assert not any("cookie" in k.lower() or "session" in k.lower() for k in e)
    assert CFG["seguimiento"]["actor"] == ACTOR and CFG["seguimiento"]["build"] == "0.0.88"
    assert CFG["build_publicaciones"]  # los dos actores con build fijado


# ── Seguimiento de punta a punta (sin red) ─────────────────────────────────────────────────────────────────────────

class RegistroFalso:
    def __init__(self, filas):
        self.filas, self.escritas, self.borradas = filas, [], 0

    def leer(self):
        return {e: dict(f) for e, f in self.filas.items()}

    def borrar_viejas(self, hoy):
        self.borradas += 1

    def escribir(self, filas):
        self.escritas.extend(filas)


def _roles():
    p = configuracion_demo()["perfiles"][0]
    p["ubicaciones"] = [{"paises": ["CO"], "ciudades": [], "modalidades": ["remoto"]}]
    return [{"id": "cargo:ux", "familias": ["diseno-producto-ux"], "_perfiles": [p]}]


def test_seguimiento_con_starter_sigue_autores_y_los_anota(monkeypatch):
    monkeypatch.setattr(rc, "familias_cortas", lambda *a, **k: set(VALIDAS))
    registro = RegistroFalso({EMPRESA: _fila(EMPRESA, ultima=3), PERSONA: _fila(PERSONA, ultima=2)})
    seg = rc.Seguimiento(CFG, hoy(), registro)
    control = apify.Presupuesto({}, hoy(), mensual=19, diario=0.61)
    cliente, llamadas = ClientePosts([_post(BUENO)]), []

    def buscar(enlaces, validas, empresas_pais, control_autores, por_autor, maximo):
        llamadas.append((list(enlaces), por_autor, maximo))
        return pa.buscar_posts(cliente, ACTOR, enlaces, validas, hoy(), maximo=maximo, token="ficticio",
                               control_gasto=control_autores, al_valer=seg.observador.anotar, por_consulta=por_autor,
                               build=CFG["seguimiento"]["build"])
    vacantes, stats, posts = seg.seguir([], {}, {"roles": _roles()}, buscar, lambda v, n: v + n, control)
    assert len(posts) == 1 and llamadas[0][1:] == (5, 10) and set(llamadas[0][0]) == {EMPRESA, PERSONA}
    assert stats["autores_consultados"] == 2 and stats["ofertas_validas"] == 1 and stats["cupo_usd"] == 0.16
    # Reserva lo que pueden costar 2 autores × 5 posts (no todo el cupo) y ese es el tope que Apify no pasa.
    assert "build=0.0.88" in cliente.cargos[0] and "maxTotalChargeUsd=0.032" in cliente.cargos[0]
    assert control.estado["reservas"][hoy()] == pa.costo_posts(10, 2) == 0.032
    cifras = seg.guardar(_roles())
    assert cifras["aptos"] == 1 and cifras["autores_registrados"] == 3 and registro.borradas == 0
    por = {f["enlace"]: f for f in registro.escritas}
    nuevo = "https://www.linkedin.com/in/reclutadora-ejemplo/"  # el autor ficticio de `_post`
    assert por[nuevo]["estado"] == "seguido" and por[nuevo]["por_dia"] == {hoy(): [1, 1]}
    assert por[EMPRESA]["seguido_en"] == por[PERSONA]["seguido_en"] == hoy()
    # Las cifras para la salud y la medición no llevan ningún enlace ni nombre.
    publico = json.dumps(estado_privado.fuente_publica({**stats, **cifras}))
    assert "linkedin" not in json.dumps({**stats, **cifras}) and "linkedin" not in publico
    corrida = medicion_apify.de_corrida({medicion_apify.SALUD_RECLUTADORES: {**stats, **cifras}})
    assert corrida["reclutadores_consultados"] == 2 and corrida["reclutadores_aptos"] == 1
    assert corrida["usd_reservado"] == 0.032


def test_seguimiento_con_cuenta_gratis_no_corre_ni_reserva(monkeypatch):
    monkeypatch.setattr(rc, "familias_cortas", lambda *a, **k: pytest.fail("no hace falta calcular déficit"))
    seg = rc.Seguimiento(CFG, hoy(), RegistroFalso({PERSONA: _fila(PERSONA, ultima=1)}))
    control = apify.Presupuesto({}, hoy(), mensual=5, diario=0.16)
    _, stats, posts = seg.seguir([], {}, {"roles": []}, lambda *a: pytest.fail("no corre"), None, control)
    assert stats == {"omitida": rc.OMITIDA_SIN_CUPO} and posts == [] and control.estado["reservas"] == {}


def test_sin_registro_los_posts_se_buscan_igual():
    class Caido:
        def leer(self):
            raise rc.requests.ConnectionError("https://proyecto.supabase.co/rest/v1/reclutadores")
    seg = rc.Seguimiento(CFG, hoy(), Caido())
    _, stats, _ = seg.seguir([], {}, {"roles": []}, None, None, None)
    assert stats == {"omitida": "registro de reclutadores: ConnectionError"} and seg.guardar([]) == {}
    assert rc.Seguimiento(CFG, hoy(), None).seguir([], {}, {}, None, None, None)[1]["omitida"].startswith("sin credenciales")


def test_la_busqueda_tambien_anota_autores_de_ofertas_validas():
    obs = rc.Observador()
    pa.buscar_posts(ClientePosts([_post(BUENO), _post("Hola a todos, feliz lunes")]), "harvestapi/linkedin-post-search",
                    ["q"], VALIDAS, hoy(), token="ficticio", control_gasto=apify.Presupuesto({}, hoy()),
                    al_valer=obs.anotar)
    assert list(obs.autores) == ["https://www.linkedin.com/in/reclutadora-ejemplo/"] and obs.llamadas == 1


# ── Registro por la API REST (sesión falsa) ────────────────────────────────────────────────────────────────────────

class Respuesta:
    def __init__(self, estado=200, datos=None, texto=""):
        self.status_code, self._datos, self.text = estado, datos, texto

    def json(self):
        return self._datos


class SesionFalsa:
    def __init__(self, respuestas):
        self.respuestas, self.pedidas = list(respuestas), []

    def request(self, metodo, url, **op):
        self.pedidas.append((metodo, url, op))
        return self.respuestas.pop(0)


def test_registro_rest_lee_borra_por_fecha_y_escribe():
    sesion = SesionFalsa([Respuesta(200, [_fila()]), Respuesta(204), Respuesta(204), Respuesta(201)])
    r = rc.Registro("https://proyecto.supabase.co", "sb_secret_ficticia", sesion)
    assert list(r.leer()) == [PERSONA]
    r.borrar_viejas(hoy())
    r.escribir([_fila()])
    (_, leer, _), (m1, b1, _), (m2, b2, _), (m3, escribir, op) = sesion.pedidas
    assert m1 == m2 == "DELETE" and f"ultima_oferta=lt.{_dia(90)}" in b1 and f"estado=eq.candidato&ultima_oferta=lt.{_dia(30)}" in b2
    assert "linkedin" not in b1 + b2 + leer  # las peticiones de lectura y borrado no llevan enlaces de autores
    assert m3 == "POST" and "on_conflict=enlace" in escribir and op["json"][0]["enlace"] == PERSONA
    assert op["headers"]["apikey"] == "sb_secret_ficticia" and "merge-duplicates" in op["headers"]["Prefer"]


def test_registro_sin_tabla_o_con_error_no_muestra_datos():
    for respuesta, texto in ((Respuesta(404, {}, '{"code":"PGRST205"}'), "SQL 025"),
                             (Respuesta(500, {}, "fila privada"), "HTTP 500")):
        r = rc.Registro("https://proyecto.supabase.co", "clave", SesionFalsa([respuesta]))
        with pytest.raises(RuntimeError) as error:
            r.leer()
        assert texto in str(error.value) and "privada" not in str(error.value) and "supabase.co" not in str(error.value)


# ── Migración 025: privada, registrada, en el respaldo y en el traspaso ────────────────────────────────────────────

def test_migracion_025_privada_y_registrada():
    sql = (RAIZ / "supabase/migraciones/025_reclutadores.sql").read_text(encoding="utf-8")
    assert "enable row level security" in sql and "create policy" not in sql
    assert "revoke all on public.reclutadores from public, anon, authenticated, service_role;" in sql
    assert "grant select, insert, update, delete on public.reclutadores to service_role;" in sql
    for prohibido in ("nombre", "foto", "titular", "texto text", "content"):
        assert f" {prohibido} " not in sql.split("begin;")[1]
    assert "025" in diagnostico_migraciones.ENSAYABLES
    assert [m.version for m in migraciones.descubrir()][-1] == "025"
    # Entra en las copias cifradas y, por eso, en el traspaso a otro Supabase (que copia `respaldo.TABLAS`).
    assert "reclutadores" in respaldo.TABLAS and respaldo.TABLAS[-1] == "adaptia_migraciones"
    # Nunca en el estado que se publica ni en `trabajo/`.
    assert not any("reclutador" in a for a in (*estado_privado.PRIVADOS, *estado_privado.DIVIDIDOS))

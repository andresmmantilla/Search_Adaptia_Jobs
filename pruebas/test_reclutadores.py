"""P-20.3: registro privado de reclutadores y seguimiento diario de sus posts.

Sin red ni Apify de verdad: clientes y sesiones falsos, autores y empresas inventados (enlaces `-ficticio`). Se prueba:
el enlace canónico del autor, las reglas de alta/baja/borrado y el tope, el cupo del día (P-21.4: los autores
van primero, hasta 0,30 y solo lo que pueden costar, sin pasar de los topes; una vez al día), la marca «consultado hoy» guardada antes de pagar, el actor de
perfiles sin cookies, que sus posts van por el mismo filtro, que nada de los autores llega a las cifras públicas y la
migración 025 (privada, en el respaldo y en el traspaso)."""
import json
from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml

from buscador import apify, diagnostico_migraciones, estado_privado, medicion_apify, migraciones, reclutadores as rc, respaldo
from buscador.fuentes import publicaciones_apify as pa
from panel.repositorio import hoy
from pruebas.panel.test_posts import BUENO, VALIDAS, ClientePosts, _post

RAIZ = Path(__file__).resolve().parent.parent
PERSONA = "https://www.linkedin.com/in/autor-ficticio-001/"
EMPRESA = "https://www.linkedin.com/company/empresa-ficticia-sa/"
AUTOR_POST = "https://www.linkedin.com/in/reclutadora-ejemplo/"  # el autor ficticio de `test_posts._post`
ACTOR = "harvestapi/linkedin-profile-posts"
CFG = yaml.safe_load((RAIZ / "datos/config.yaml").read_text(encoding="utf-8"))["apify"]


def _dia(n):
    return (date.fromisoformat(hoy()) - timedelta(days=n)).isoformat()


def _fila(enlace=PERSONA, estado="seguido", ultima=0, por_dia=None, **extra):
    tipo = "empresa" if "/company/" in enlace else "persona"
    return {"enlace": enlace, "tipo": tipo, "estado": estado, "alta": _dia(max(ultima, 5)), "ultima_oferta": _dia(ultima),
            "seguido_en": None, "por_dia": por_dia if por_dia is not None else {_dia(ultima): [1, 1]},
            "familias": [], "idiomas": [], "regiones": [], **extra}


def _obs(ofertas=1, aptas=0, tipo="persona"):
    return rc.Autor(tipo, {f"post-{i}" for i in range(ofertas)}, {f"post-{i}" for i in range(aptas)},
                    ["diseno-producto-ux"], ["es"], ["CO"])


def _sirve(post):
    return "Product Designer" in post["titulo"]  # la regla del panel la pone bodega (`_encaja`); aquí, una fija


# ── Enlace del autor ───────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("url, esperado", [
    ("https://www.linkedin.com/in/autor-ficticio-001?miniProfileUrn=abc", (PERSONA, "persona")),
    ("https://es.linkedin.com/in/autor-ficticio-001/", (PERSONA, "persona")),
    ("http://linkedin.com/company/empresa-ficticia-sa", (EMPRESA, "empresa")),
    ("https://www.linkedin.com/company/empresa-ficticia-sa/posts", (EMPRESA, "empresa")),  # P-21.8: así la trae el actor
    ("https://www.linkedin.com/in/autor-ficticio-001/posts", ("", "")),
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
    assert set(por[PERSONA]) == set(rc.CAMPOS)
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
    assert borrar == {candidato_viejo["enlace"], EMPRESA} == {e for e, f in filas.items() if rc.vencida(f, hoy())}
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


def test_a_seguir_primero_las_familias_de_quien_va_corto_y_no_lo_consultado_hoy():
    otro = "https://www.linkedin.com/in/autor-ficticio-002/"
    filas = {PERSONA: _fila(PERSONA, ultima=1), EMPRESA: _fila(EMPRESA, ultima=1, familias=["diseno-producto-ux"]),
             otro: _fila(otro, ultima=1, seguido_en=hoy())}
    assert [f["enlace"] for f in rc.a_seguir(filas, hoy(), {"diseno-producto-ux"})] == [EMPRESA, PERSONA]


def test_a_seguir_todos_los_vigentes_seguidos_primero_y_nunca_las_bajas():
    """P-21.4: también los candidatos (después de los seguidos, aunque publiquen de las familias de quien va corto)."""
    cand, baja = "https://www.linkedin.com/in/autor-ficticio-003/", "https://www.linkedin.com/in/autor-ficticio-004/"
    filas = {PERSONA: _fila(PERSONA, ultima=1),
             cand: _fila(cand, estado="candidato", ultima=1, familias=["diseno-producto-ux"]),
             baja: _fila(baja, estado="baja", ultima=1, familias=["diseno-producto-ux"])}
    assert [f["enlace"] for f in rc.a_seguir(filas, hoy(), {"diseno-producto-ux"})] == [PERSONA, cand]


# ── Presupuesto ────────────────────────────────────────────────────────────────────────────────────────────────────

def test_cupo_los_autores_van_primero_hasta_030():
    seg = CFG["seguimiento"]
    assert seg["reserva_busqueda_usd"] == 0 and seg["tope_dia_usd"] == 0.16  # P-21.38: plan gratis (P-21.4: 0,30)
    gratis = apify.Presupuesto({}, hoy(), mensual=5, diario=0.16)
    assert rc.cupo(gratis, seg) == 0.16
    seg = dict(seg, tope_dia_usd=0.30)  # con Starter (P-21.4)
    starter = apify.Presupuesto({}, hoy(), mensual=19, diario=0.61)
    assert rc.cupo(starter, seg) == 0.30
    # Lo ya reservado hoy (p. ej. la búsqueda de una pasada anterior) cuenta: nunca se pasa del ritmo del día.
    usado = apify.Presupuesto({"mes": hoy()[:7], "reservas": {hoy(): 0.5}}, hoy(), mensual=19, diario=0.61)
    assert rc.cupo(usado, seg) == 0.11
    lleno = apify.Presupuesto({"mes": hoy()[:7], "reservas": {hoy(): 0.61}}, hoy(), mensual=19, diario=0.61)
    assert rc.cupo(lleno, seg) == 0
    assert rc.autores_que_caben(0.16, seg["posts_por_autor_dia"]) == 57
    # Con 57 autores se piden los posts cuya reserva cabe en 0,16 (nunca más que el cupo).
    assert rc.posts_para(0.16, 57, 5) == 46 and pa.costo_posts(46, 57) <= 0.16
    assert rc.posts_para(0.16, 2, 5) == 10 and pa.costo_posts(10, 2) == 0.032


def test_entrada_del_actor_de_perfiles_sin_cookies_ni_compartidos():
    e = pa.entrada(ACTOR, [PERSONA, EMPRESA], 5, hoy())
    assert e == {"targetUrls": [PERSONA, EMPRESA], "maxPosts": 5, "postedLimit": "24h", "includeReposts": False,
                 "scrapeReactions": False, "scrapeComments": False}
    assert not any("cookie" in k.lower() or "session" in k.lower() for k in e)
    assert CFG["seguimiento"]["actor"] == ACTOR and CFG["seguimiento"]["build"] == "0.0.88"
    assert CFG["build_publicaciones"]  # los dos actores con build fijado


# ── Seguimiento de punta a punta (sin red) ─────────────────────────────────────────────────────────────────────────

class RegistroFalso:
    def __init__(self, filas, fallar_escritura=False):
        self.filas, self.escritas, self.borradas, self.fallar = filas, [], 0, fallar_escritura

    def leer(self):
        return {e: dict(f) for e, f in self.filas.items()}

    def borrar_vencidas(self, hoy):
        self.borradas += 1

    def escribir(self, filas):
        if self.fallar:
            raise RuntimeError("registro de reclutadores: HTTP 503")
        self.escritas.append([dict(f) for f in filas])


def _starter():
    return apify.Presupuesto({}, hoy(), mensual=19, diario=0.61)


def test_seguimiento_con_starter_sigue_autores_y_los_anota(monkeypatch):
    monkeypatch.setattr(rc, "familias_cortas", lambda *a, **k: set(VALIDAS))
    registro = RegistroFalso({EMPRESA: _fila(EMPRESA, ultima=3), PERSONA: _fila(PERSONA, ultima=2)})
    starter = dict(CFG, seguimiento=dict(CFG["seguimiento"], tope_dia_usd=0.30))  # P-21.38: config en plan gratis
    seg = rc.Seguimiento(starter, hoy(), registro, sirve=_sirve)
    control, cliente, llamadas = _starter(), ClientePosts([_post(BUENO)]), []

    def buscar(enlaces, validas, empresas_pais, actor=None, **opciones):  # como `bodega._buscar_posts`
        llamadas.append((list(enlaces), actor, opciones))
        return pa.buscar_posts(cliente, actor, enlaces, validas, hoy(), token="ficticio", control_gasto=control,
                               al_valer=seg.observador.anotar, **opciones)
    vacantes, posts = seg.seguir([], {}, {"roles": []}, buscar, lambda v, n: v + n, control)
    enlaces, actor, opciones = llamadas[0]
    assert len(posts) == 1 and set(enlaces) == {EMPRESA, PERSONA} and actor == ACTOR
    assert opciones == {"build": "0.0.88", "maximo": 4, "por_consulta": 5, "minimo_por_consulta": 0}
    # La marca «consultado hoy» se guardó ANTES de llamar a Apify.
    assert {f["enlace"]: f["seguido_en"] for f in registro.escritas[0]} == {EMPRESA: hoy(), PERSONA: hoy()}
    # P-21.4: reserva lo que pueden costar 2 autores × 2 posts (no todo el cupo ni los 5 que se piden por autor) y ese
    # es el tope que Apify no pasa.
    assert "build=0.0.88" in cliente.cargos[0] and "maxTotalChargeUsd=0.02" in cliente.cargos[0]
    assert control.estado["reservas"][hoy()] == pa.costo_posts(4, 2) == 0.02
    cifras = seg.guardar()
    assert cifras["autores_consultados"] == 2 and cifras["ofertas_validas"] == 1 and cifras["aptos"] == 1
    assert cifras["cupo_usd"] == 0.30 and cifras["autores_registrados"] == 3 and registro.borradas == 0
    por = {f["enlace"]: f for f in registro.escritas[1]}
    assert por[AUTOR_POST]["estado"] == "seguido" and por[AUTOR_POST]["por_dia"] == {hoy(): [1, 1]}
    # Las cifras para la salud y la medición no llevan ningún enlace ni nombre.
    assert "linkedin" not in json.dumps(cifras) and "linkedin" not in json.dumps(estado_privado.fuente_publica(cifras))
    corrida = medicion_apify.de_corrida({medicion_apify.SALUD_RECLUTADORES: cifras})
    assert corrida["reclutadores_consultados"] == 2 and corrida["reclutadores_aptos"] == 1
    assert corrida["usd_reservado"] == 0.02
    # Segunda pasada del mismo día (con la marca ya guardada): no vuelve a pagar aunque quede cupo.
    seg2 = rc.Seguimiento(CFG, hoy(), RegistroFalso({EMPRESA: registro.escritas[0][0]}))
    seg2.seguir([], {}, {"roles": []}, lambda *a, **k: pytest.fail("ya corrió hoy"), None, control)
    assert seg2.cifras == {"omitida": rc.OMITIDA_YA_HOY}


def test_sin_marca_guardada_no_se_gasta(monkeypatch):
    monkeypatch.setattr(rc, "familias_cortas", lambda *a, **k: set(VALIDAS))
    seg = rc.Seguimiento(CFG, hoy(), RegistroFalso({PERSONA: _fila(PERSONA, ultima=1)}, fallar_escritura=True))
    control = _starter()
    _, posts = seg.seguir([], {}, {"roles": []}, lambda *a, **k: pytest.fail("no corre"), None, control)
    assert posts == [] and seg.cifras == {"error": "RuntimeError"} and control.estado["reservas"] == {}


def test_seguimiento_sin_ritmo_del_dia_no_corre_ni_reserva(monkeypatch):
    monkeypatch.setattr(rc, "familias_cortas", lambda *a, **k: pytest.fail("no hace falta calcular déficit"))
    seg = rc.Seguimiento(CFG, hoy(), RegistroFalso({PERSONA: _fila(PERSONA, ultima=1)}))
    control = apify.Presupuesto({"mes": hoy()[:7], "reservas": {hoy(): 0.61}}, hoy(), mensual=19, diario=0.61)
    _, posts = seg.seguir([], {}, {"roles": []}, lambda *a, **k: pytest.fail("no corre"), None, control)
    assert seg.cifras == {"omitida": rc.OMITIDA_SIN_CUPO} and posts == [] and control.estado["reservas"] == {hoy(): 0.61}


def test_reclutadores_primero_y_el_resto_del_dia_queda_para_las_consultas(monkeypatch):
    """P-21.4: con los 11 autores de hoy y el ritmo 0,61, el seguimiento va primero (seguidos y candidatos) y reserva
    solo 11 × 2 posts (0,065): quedan 0,545 para las consultas por región (su parte fija, 0,156) y las de cargo."""
    monkeypatch.setattr(rc, "familias_cortas", lambda *a, **k: set(VALIDAS))
    filas = {f"https://www.linkedin.com/in/autor-ficticio-{i:03}/":
             _fila(f"https://www.linkedin.com/in/autor-ficticio-{i:03}/", estado="seguido" if i < 6 else "candidato",
                   ultima=1) for i in range(11)}
    seg = rc.Seguimiento(CFG, hoy(), RegistroFalso(filas))
    control, llamadas = _starter(), []

    def buscar(enlaces, validas, empresas_pais, actor=None, **opciones):
        llamadas.append(list(enlaces))
        return pa.buscar_posts(ClientePosts([]), actor, enlaces, validas, hoy(), token="ficticio",
                               control_gasto=control, **opciones)
    seg.seguir([], {}, {"roles": []}, buscar, lambda v, n: v + n, control)
    assert len(llamadas[0]) == 11 and llamadas[0][:6] == sorted(filas)[:6]  # los 6 seguidos primero
    assert control.estado["reservas"][hoy()] == pa.costo_posts(22, 11) == 0.065
    region = pa.costo_posts(CFG["posts_region_posts"], len(CFG["posts_region"]))
    assert round(control.libre_hoy(), 3) == 0.545 and control.libre_hoy() - region > 0.38  # ≈ 185 posts de cargo


def test_un_fallo_tras_pagar_deja_el_gasto_en_las_cifras(monkeypatch):
    monkeypatch.setattr(rc, "familias_cortas", lambda *a, **k: set(VALIDAS))
    seg = rc.Seguimiento(CFG, hoy(), RegistroFalso({PERSONA: _fila(PERSONA, ultima=1)}))

    def buscar(*a, **k):
        return [{"titulo": "ficha"}], [], {"usd_reservado": 0.02, "publicaciones": 3}

    def incorporar(v, n):
        raise ValueError("fallo al incorporar")
    _, posts = seg.seguir([], {}, {"roles": []}, buscar, incorporar, _starter())
    cifras = seg.guardar()
    assert posts == [] and cifras["error"] == "ValueError" and cifras["usd_reservado"] == 0.02
    assert medicion_apify.de_corrida({medicion_apify.SALUD_RECLUTADORES: cifras})["usd_reservado"] == 0.02


def test_sin_registro_los_posts_se_buscan_igual():
    class Caido:
        def leer(self):
            raise rc.requests.ConnectionError("https://proyecto.supabase.co/rest/v1/reclutadores")
    seg = rc.Seguimiento(CFG, hoy(), Caido())
    assert seg.seguir([], {}, {"roles": []}, None, None, None) == ([], [])
    assert seg.guardar() == {"omitida": "registro de reclutadores: ConnectionError"}
    assert rc.Seguimiento(CFG, hoy(), None).guardar()["omitida"].startswith("sin registro")


def test_la_busqueda_tambien_anota_autores_de_ofertas_validas():
    obs = rc.Observador(_sirve)
    pa.buscar_posts(ClientePosts([_post(BUENO), _post("Hola a todos, feliz lunes")]), "harvestapi/linkedin-post-search",
                    ["q"], VALIDAS, hoy(), token="ficticio", control_gasto=apify.Presupuesto({}, hoy()),
                    al_valer=obs.anotar)
    assert list(obs.autores) == [AUTOR_POST] and obs.validas == obs.aptas == 1
    autor = obs.autores[AUTOR_POST]
    assert len(autor.ofertas) == len(autor.aptas) == 1 and autor.tipo == "persona"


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


def test_registro_rest_lee_escribe_y_borra_por_fecha():
    sesion = SesionFalsa([Respuesta(200, [_fila()]), Respuesta(201), Respuesta(204), Respuesta(204)])
    r = rc.Registro("https://proyecto.supabase.co", "sb_secret_ficticia", sesion)
    assert list(r.leer()) == [PERSONA]
    r.escribir([_fila()])
    r.borrar_vencidas(hoy())
    (_, leer, _), (metodo, escribir, op), (m1, b1, _), (m2, b2, _) = sesion.pedidas
    assert m1 == m2 == "DELETE" and b1.endswith(f"?ultima_oferta=lt.{_dia(90)}")
    assert b2.endswith(f"?estado=eq.candidato&ultima_oferta=lt.{_dia(30)}")
    assert "linkedin" not in b1 + b2 + leer  # las peticiones de lectura y borrado no llevan enlaces de autores
    assert metodo == "POST" and "on_conflict=enlace" in escribir and op["json"][0]["enlace"] == PERSONA
    assert set(op["json"][0]) == {*rc.CAMPOS, "actualizado_en"}
    assert op["headers"]["apikey"] == "sb_secret_ficticia" and "merge-duplicates" in op["headers"]["Prefer"]


def test_guardar_escribe_antes_de_borrar():
    orden = []

    class Registro(RegistroFalso):
        def escribir(self, filas):
            orden.append("escribir")

        def borrar_vencidas(self, hoy):
            orden.append("borrar")
    filas = {PERSONA: _fila(PERSONA, estado="candidato", ultima=40), EMPRESA: _fila(EMPRESA, estado="candidato", ultima=40)}
    seg = rc.Seguimiento(CFG, hoy(), Registro(filas))
    # El candidato viejo vuelve a publicar hoy: se reescribe con su fecha nueva antes del borrado por fecha.
    seg.observador.anotar({"author": {"linkedinUrl": PERSONA}, "linkedinUrl": "https://www.linkedin.com/posts/x"}, {})
    cifras = seg.guardar()
    assert orden == ["escribir", "borrar"] and cifras["borrados"] == 1 and cifras["autores_registrados"] == 1


def test_registro_sin_tabla_o_con_error_no_muestra_datos():
    for respuesta, texto in ((Respuesta(404, {}, '{"code":"PGRST205"}'), "SQL 025"),
                             (Respuesta(500, {}, "fila privada"), "HTTP 500")):
        r = rc.Registro("https://proyecto.supabase.co", "clave", SesionFalsa([respuesta]))
        with pytest.raises(RuntimeError) as error:
            r.leer()
        assert texto in str(error.value) and "privada" not in str(error.value) and "supabase.co" not in str(error.value)


def test_registro_abre_conexion_nueva_tras_un_rato_sin_uso(monkeypatch):
    # Ensayo del 1 dic: leído al empezar los posts y escrito 12 min después, con la conexión vieja: «error: registro
    # de reclutadores». Como `estado_operativo.Central.rpc` (v51): conexión nueva ANTES de pedir, sin reintento.
    class Sesion(SesionFalsa):
        cierres = 0

        def close(self):
            self.cierres += 1
    reloj = [1000.0]
    monkeypatch.setattr(rc.time, "monotonic", lambda: reloj[0])
    sesion = Sesion([Respuesta(200, [_fila()]), Respuesta(201), Respuesta(201)])
    r = rc.Registro("https://proyecto.supabase.co", "clave", sesion)
    r.leer()
    reloj[0] += rc.INACTIVIDAD - 1
    r.escribir([_fila()])
    assert sesion.cierres == 0                 # uso reciente: la misma conexión
    reloj[0] += rc.INACTIVIDAD + 1
    r.escribir([_fila()])
    assert sesion.cierres == 1 and len(sesion.pedidas) == 3  # se cerró antes de pedir y se pidió una sola vez


def test_el_motivo_del_fallo_llega_a_la_salud_publica():
    # La salud pública guarda de `error` solo lo de antes del primer «:»; el motivo tiene que quedar antes.
    for respuesta, motivo in ((Respuesta(400, {"code": "23514", "message": "fila privada"}), "HTTP 400 23514"),
                              (Respuesta(502, None), "HTTP 502")):
        r = rc.Registro("https://proyecto.supabase.co", "clave", SesionFalsa([respuesta]))
        with pytest.raises(RuntimeError) as error:
            r.escribir([_fila()])
        publica = estado_privado._sin_cargos({"error": str(error.value)})["error"]
        assert motivo in publica and "privada" not in publica


# ── Migración 025: privada, registrada, en el respaldo y en el traspaso ────────────────────────────────────────────

def test_migracion_025_privada_y_registrada():
    sql = (RAIZ / "supabase/migraciones/025_reclutadores.sql").read_text(encoding="utf-8")
    assert "enable row level security" in sql and "create policy" not in sql
    assert "revoke all on public.reclutadores from public, anon, authenticated, service_role;" in sql
    assert "grant select, insert, update, delete on public.reclutadores to service_role;" in sql
    for prohibido in ("nombre", "foto", "titular", "texto text", "content"):
        assert f" {prohibido} " not in sql.split("begin;")[1]
    assert "025" in diagnostico_migraciones.ENSAYABLES
    assert "025" in [m.version for m in migraciones.descubrir()]
    # Entra en las copias cifradas y, por eso, en el traspaso a otro Supabase (que copia `respaldo.TABLAS`).
    assert "reclutadores" in respaldo.TABLAS and respaldo.TABLAS[-1] == "adaptia_migraciones"
    # Nunca en el estado que se publica ni en `trabajo/`.
    assert not any("reclutador" in a for a in (*estado_privado.PRIVADOS, *estado_privado.DIVIDIDOS))

"""Contrato v16: bandeja «Por confirmar» — cola diaria, decisiones de un clic, reglas sin ubicaciones genéricas."""
import pytest
from fastapi.testclient import TestClient

from buscador import catalogo, tiempos, vacante
from panel import revision, servicio
from panel.api import crear_app
from panel.ejecutor import validar_version
from panel.repositorio import RepositorioDemo, configuracion_demo, hoy

TEXTO = ("We are looking for a Product Designer to join our team. We require 2 years of experience. English B2 "
         "required. Preferably based in Colombia or Mexico. We build digital products. ") * 3


def _fila(n, ubicacion, titulo="Product Designer", texto=TEXTO):
    v = vacante.crear(titulo, f"Empresa {n}", f"https://jobs.lever.co/e/{n}", "Lever", ubicacion=ubicacion,
                      descripcion=texto, fecha=hoy(), hoy=hoy(), remoto=True)
    v.update(paises=["AR", "CO", "MX"], confianza_pais="baja", nota_pais="remoto: confirmar región",
             verificacion={"estado": "verificada", "enlaces": [{"url": v["enlace"], "estado": "verificada",
                                                                "comprobada_en": tiempos.ahora()}]})
    f = catalogo.fila(v, hoy() + "T00:00:00Z")
    return {"id": f["id"], "datos": f["datos"], "description_full": f["description_full"]}


@pytest.fixture(autouse=True)
def _bandeja_sin_sugerencias_automaticas(monkeypatch):
    """Estas pruebas miran la bandeja; las sugerencias claras aplicadas solas (v32) se prueban aparte."""
    monkeypatch.setattr(revision, "APLICAR_SUGERENCIAS", False)


class Repo(RepositorioDemo):
    """La demostración con candidatas del catálogo y una bandeja vacía al empezar."""
    def __init__(self, candidatas):
        super().__init__()
        self.estado["revisiones"] = []
        self._candidatas = candidatas

    def candidatas_por_confirmar(self, desde):
        return self._candidatas

    def revisiones(self, estado=None, vacante_id=None, ligera=False):  # añade el catálogo como lo hace Supabase
        filas = super().revisiones(estado, vacante_id)
        por_id = {c["id"]: c for c in self._candidatas}
        return [dict(r, catalogo_vacantes={**por_id.get(r["vacante_id"], {}), "status": "archived",
                                           "reason": "elegibilidad regional por confirmar"}) for r in filas]


def _cfg():
    c = configuracion_demo()
    return validar_version({"revision": 1, "configuracion": c}), c


def test_cola_prioriza_faltantes_respeta_tope_y_filtros():
    cfg, c = _cfg()
    candidatas = [_fila(n, f"Remote Remoto {n}") for n in range(14)]
    ajena = _fila(99, "Remote Remoto x")
    ajena["datos"] = dict(ajena["datos"], titulo="Chef de cocina")  # no es del cargo de nadie
    candidatas.append(ajena)
    r = Repo(candidatas)
    estrictas = {p.id: 5 for p in cfg.perfiles}
    estrictas[cfg.perfiles[0].id] = 1  # el perfil 0 tiene faltantes
    resumen = revision.preparar_cola(r, cfg, hoy(), estrictas)
    pendientes = r.revisiones(estado="pendiente")
    assert resumen["por_confirmar"] == len(pendientes) == 14  # se guardan todas (para el CSV)
    vista = revision.listar(r, hoy())
    assert vista["total"] == revision.TOPE and vista["en_espera"] == 14  # el panel muestra solo las 10 más útiles
    assert resumen["por_confirmar_faltantes"] == 14
    assert all(p["perfiles"] and any(x["faltan"] for x in p["perfiles"]) for p in pendientes)
    assert candidatas[-1]["id"] not in {p["vacante_id"] for p in pendientes}
    assert "Colombia" in pendientes[0]["pista"] and set(pendientes[0]["sugerencia"]) == {"CO", "MX"}


def test_ubicacion_generica_nunca_crea_regla():
    assert revision.es_generica("Remote Remoto") and revision.es_generica("N/A") and revision.es_generica("Remote")
    assert not revision.es_generica("Sant Cugat del Vallès") and not revision.es_generica("Remote - MX")
    cfg, _ = _cfg()
    r = Repo([_fila(1, "Remote Remoto"), _fila(2, "Remote Remoto")])
    revision.preparar_cola(r, cfg, hoy(), {p.id: 0 for p in cfg.perfiles})
    vid = r.revisiones(estado="pendiente")[0]["vacante_id"]
    res = revision.decidir(r, vid, "sirve", ["CO"], aplicar_a_iguales=True)
    assert not res["regla"] and res["iguales"] == 0 and not r.reglas()


def test_aplicar_a_iguales_crea_regla_y_resuelve_las_demas_y_la_regla_actua_sola():
    cfg, c = _cfg()
    r = Repo([_fila(1, "Pueblo Nuevo Ejemplo"), _fila(2, "Pueblo Nuevo Ejemplo"), _fila(3, "Otro Lugar Ejemplo")])
    revision.preparar_cola(r, cfg, hoy(), {p.id: 0 for p in cfg.perfiles})
    pendientes = {p["vacante_id"]: p for p in r.revisiones(estado="pendiente")}
    assert len(pendientes) == 3
    lista = revision.listar(r, hoy())["pendientes"]
    assert next(x for x in lista if x["ubicacion"] == "Pueblo Nuevo Ejemplo")["iguales"] == 1
    primera = next(v for v, p in pendientes.items() if p["ubicacion"] == "pueblo nuevo ejemplo")
    res = revision.decidir(r, primera, "sirve", ["CO"], aplicar_a_iguales=True)
    assert res["regla"] and res["iguales"] == 1 and res["asignadas"] >= 2
    assert r.reglas()[0]["texto"] == "pueblo nuevo ejemplo" and r.reglas()[0]["resultado"] == {"paises": ["CO"]}
    assert len(r.revisiones(estado="pendiente")) == 1
    # Noche siguiente: una vacante nueva con la misma ubicación se decide sola con la regla.
    r._candidatas.append(_fila(4, "Pueblo Nuevo Ejemplo"))
    resumen = revision.preparar_cola(r, cfg, hoy(), {p.id: 0 for p in cfg.perfiles})
    nueva = r.revisiones(vacante_id=r._candidatas[-1]["id"])[0]
    assert resumen["resueltas_por_regla"] == 1 and nueva["estado"] == "confirmada" and nueva["paises"] == ["CO"]


def test_confirmada_aparece_lista_para_el_cliente_y_no_se_repite():
    cfg, c = _cfg()
    r = Repo([_fila(1, "Lugar Ejemplo")])
    revision.preparar_cola(r, cfg, hoy(), {p.id: 0 for p in cfg.perfiles})
    vid = r.revisiones(estado="pendiente")[0]["vacante_id"]
    assert revision.decidir(r, vid, "sirve", ["CO"])["asignadas"] >= 1
    cliente = c["perfiles"][0]["cliente_id"]
    ficha = next(v for v in servicio.resultados(r, cliente)["vacantes"] if v["id"] == vid)
    assert ficha["estado"] == "lista"
    for decision, paises in (("sirve", ["CO"]), ("no_sirve", [])):
        try:
            revision.decidir(r, vid, decision, paises)
            raise AssertionError("se decidió dos veces")
        except Exception as e:  # noqa: BLE001
            assert "ya se decidió" in str(e)


def test_validaciones_de_la_decision():
    r = RepositorioDemo()
    for paises in ([], ["XX"]):  # contrato v23: un país de fuera sí vale; uno inexistente o ninguno, no
        try:
            revision.decidir(r, "rev-demo-0", "sirve", paises)
            raise AssertionError("aceptó una decisión sin países válidos")
        except Exception as e:  # noqa: BLE001
            assert "país o una región" in str(e)
    assert revision.decidir(r, "rev-demo-1", "saltar")["decision"] == "saltar"
    assert r.revisiones(vacante_id="rev-demo-1")[0]["estado"] == "saltada"


def test_api_de_la_bandeja_en_demostracion():
    api = TestClient(crear_app(demo=True, repositorio=RepositorioDemo()))
    h = {"origin": "http://testserver"}
    datos = api.get("/api/revisiones").json()
    assert datos["total"] == 4 and datos["ayudan_faltantes"] == 3  # contrato v25: más una por funciones
    primera = datos["pendientes"][0]
    assert primera["pista"] and primera["clientes"]
    assert api.post(f"/api/revisiones/{primera['vacante_id']}", json={"decision": "otra"}, headers=h).status_code == 422
    ok = api.post(f"/api/revisiones/{primera['vacante_id']}", json={"decision": "sirve", "paises": ["CO"]}, headers=h)
    assert ok.status_code == 200 and ok.json()["asignadas"] >= 1
    assert api.get("/api/revisiones").json()["total"] == 3
    sin_origen = api.post("/api/revisiones/rev-demo-1", json={"decision": "saltar"})
    assert sin_origen.status_code in (401, 403)


class RepoCatalogo(Repo):
    """Registra lo que la bandeja cambia en el catálogo al decidir."""
    def __init__(self, candidatas):
        super().__init__(candidatas)
        self.catalogo_cambios, self.archivadas = {}, {}

    def actualizar_catalogo_datos(self, vacante_id, datos):
        self.catalogo_cambios[vacante_id] = datos

    def archivar_catalogo(self, vacante_id, razon):
        self.archivadas[vacante_id] = razon


def test_depuracion_completa_carga_todas_incluso_las_que_no_sirven_a_nadie():
    cfg, _ = _cfg()
    ajena = _fila(99, "Remote Remoto x")
    ajena["datos"] = dict(ajena["datos"], titulo="Chef de cocina")
    r = RepoCatalogo([_fila(n, f"Lugar Ejemplo {n}") for n in range(3)] + [ajena])
    resumen = revision.preparar_cola(r, cfg, hoy(), {p.id: 5 for p in cfg.perfiles}, completa=True)
    pendientes = {p["vacante_id"]: p for p in r.revisiones(estado="pendiente")}
    assert resumen["por_confirmar"] == 4 and ajena["id"] in pendientes
    assert pendientes[ajena["id"]]["motivo"] == revision.DEPURACION and not pendientes[ajena["id"]]["perfiles"]
    # La búsqueda de la noche siguiente no vence las cargadas para depurar.
    r._candidatas = []
    revision.preparar_cola(r, cfg, hoy(), {p.id: 5 for p in cfg.perfiles})
    estados = {p["vacante_id"]: p["estado"] for p in super(Repo, r).revisiones()}
    assert set(estados.values()) == {"pendiente"}  # también las que sirven a un cliente: las cargó la persona
    assert resumen["leidas_del_catalogo"] == 4 and resumen["fuera_por_idioma"] == 0


def test_decidir_actualiza_el_catalogo_al_momento_y_sin_perfiles_no_exige_busqueda():
    cfg, _ = _cfg()
    ajena = _fila(98, "Lugar Raro")
    ajena["datos"] = dict(ajena["datos"], titulo="Chef de cocina")
    otra = _fila(97, "Otro Raro")
    otra["datos"] = dict(otra["datos"], titulo="Chef de cocina")
    r = RepoCatalogo([ajena, otra])
    r.ejecucion = lambda fecha: None  # sin búsqueda del día
    revision.preparar_cola(r, cfg, hoy(), {}, completa=True)
    res = revision.decidir(r, ajena["id"], "sirve", ["EC"])
    assert res["asignadas"] == 0
    assert r.catalogo_cambios[ajena["id"]]["paises"] == ["EC"]
    revision.decidir(r, otra["id"], "no_sirve")
    assert r.archivadas[otra["id"]] == "descartada por el operador"


def test_decisiones_para_busqueda():
    filas = [{"vacante_id": "a", "estado": "confirmada", "motivo": "confirmada por operador", "paises": ["EC"]},
             {"vacante_id": "b", "estado": "descartada", "motivo": "otro país (operador)", "paises": []},
             {"vacante_id": "c", "estado": "descartada", "motivo": "no sirve (operador)", "paises": []},
             {"vacante_id": "d", "estado": "saltada", "motivo": "", "paises": []},
             {"vacante_id": "e", "estado": "vencida", "motivo": "", "paises": []}]
    assert revision.decisiones_para_busqueda(filas) == {
        "a": {"paises": ["EC"]}, "b": {"extranjero": True}, "c": {"descartada": True}}


def test_api_cargar_todas_en_demostracion():
    import time
    api = TestClient(crear_app(demo=True, repositorio=RepositorioDemo()))
    r = api.post("/api/revisiones/cargar", headers={"origin": "http://testserver"})
    assert r.status_code == 200 and r.json()["estado"] in ("en_curso", "listo")  # responde al instante
    for _ in range(100):
        estado = api.get("/api/revisiones/cargar").json()
        if estado["estado"] != "en_curso":
            break
        time.sleep(0.05)
    assert estado["estado"] == "listo" and estado["resultado"]["por_confirmar"] == 4  # la demostración conserva su bandeja (3 de ubicación + 1 por funciones)
    assert api.post("/api/revisiones/cargar").status_code in (401, 403)


def test_pendiente_que_el_sistema_ya_resolvio_sale_sola_de_la_bandeja():
    cfg, _ = _cfg()
    filas = [_fila(1, "Remote Remoto"), _fila(2, "Remote Remoto")]
    r = Repo(filas)
    revision.preparar_cola(r, cfg, hoy(), {p.id: 0 for p in cfg.perfiles}, completa=True)
    resuelta = filas[0]["id"]
    original = r.revisiones
    r.revisiones = lambda estado=None, vacante_id=None: [
        dict(x, catalogo_vacantes={**x["catalogo_vacantes"], "status": "active", "reason": None})
        if x["vacante_id"] == resuelta else x for x in original(estado, vacante_id)]
    revision.preparar_cola(r, cfg, hoy(), {p.id: 0 for p in cfg.perfiles})
    estados = {x["vacante_id"]: (x["estado"], x["motivo"]) for x in super(Repo, r).revisiones()}
    assert estados[resuelta] == ("vencida", revision.RESUELTA_SOLA)
    assert estados[filas[1]["id"]][0] == "pendiente"


def test_vacante_vieja_sin_ver_o_ya_resuelta_no_se_pregunta():
    from datetime import date, timedelta
    hoy_ = hoy()
    base = {"titulo": "Product Designer", "ubicacion": "Remote Remoto", "modalidad": "remoto",
            "_descripcion": "Preferably based in Colombia or Mexico."}
    assert revision._sin_revisar(dict(base, visto_ultima_vez=hoy_), hoy_) == ""
    viejo = (date.fromisoformat(hoy_) - timedelta(days=10)).isoformat()
    # P-15.1: no verse en las fuentes ya no la cierra (lo decide la comprobación del enlace); 31 días de publicada, sí.
    assert revision._sin_revisar(dict(base, visto_ultima_vez=viejo), hoy_) == ""
    vieja = (date.fromisoformat(hoy_) - timedelta(days=31)).isoformat()
    assert revision._sin_revisar(dict(base, fecha_publicacion=vieja), hoy_) == revision.POSIBLE_CIERRE
    assert revision._sin_revisar(dict(base, ubicacion="Inca"), hoy_) == revision.RESUELTA_SOLA
    assert revision._sin_revisar(dict(base, ubicacion="Harrisburg, PA"), hoy_) == revision.RESUELTA_SOLA


def test_regiones_que_elige_el_operador():
    assert len(revision.expandir(["LATAM"])) == 19 and revision.expandir(["LATAM_ES"])[-1] == "ES"
    sud_centro = revision.expandir(["SUD_CENTRO_MX"])
    assert {"AR", "CR", "MX"} <= set(sud_centro) and "BR" not in sud_centro and "ES" not in sud_centro
    assert set(revision.leer_paises("Sudamérica, Centroamérica o México")) == set(sud_centro)


def test_carga_en_segundo_plano_una_a_la_vez_y_con_avance():
    import threading
    import time
    cfg, _ = _cfg()
    r = RepoCatalogo([_fila(n, f"Lugar Ejemplo {n}") for n in range(45)])
    r.operativa = lambda fecha: {"revision": 1, "configuracion": configuracion_demo()}
    r.ejecucion = lambda fecha: None
    puerta = threading.Event()
    original = r.candidatas_por_confirmar

    def lenta(desde=None):
        puerta.wait(5)
        return original(desde)
    r.candidatas_por_confirmar = lenta
    primero = revision.iniciar_carga(r, hoy())
    segundo = revision.iniciar_carga(r, hoy())  # mientras corre no arranca otro
    assert primero["estado"] == segundo["estado"] == "en_curso"
    puerta.set()
    for _ in range(200):
        if revision.estado_carga()["estado"] != "en_curso":
            break
        time.sleep(0.05)
    final = revision.estado_carga()
    assert final["estado"] == "listo" and final["resultado"]["leidas_del_catalogo"] == 45
    assert final["avance"]["total"] == 45 and final["avance"]["leidas"] == 40  # avisa cada 20


def test_cada_vacante_se_evalua_una_vez_y_las_vencidas_van_en_lote(monkeypatch):
    cfg, _ = _cfg()
    filas = [_fila(n, f"Lugar Ejemplo {n}") for n in range(5)]
    r = Repo(filas)
    revision.preparar_cola(r, cfg, hoy(), {p.id: 0 for p in cfg.perfiles}, completa=True)
    llamadas, lotes = [], []
    original = revision._sin_revisar
    monkeypatch.setattr(revision, "_sin_revisar", lambda d, f: llamadas.append(d.get("ubicacion")) or original(d, f))
    r.vencer_revisiones = lambda ids, motivo="": lotes.append((list(ids), motivo))
    revision.preparar_cola(r, cfg, hoy(), {p.id: 0 for p in cfg.perfiles}, completa=True)
    assert len(llamadas) == len(set(llamadas)) == 5  # candidatas y pendientes guardadas: una sola vez cada una
    assert not lotes  # nada que vencer: ninguna petición


def test_consulta_de_dudosas_sin_espacios_y_conteos(monkeypatch):
    from types import SimpleNamespace
    from urllib.parse import urlencode
    from panel.repositorio import RepositorioSupabase
    monkeypatch.setattr("buscador.supabase.credenciales", lambda: ("https://prueba.supabase.co", "clave-ficticia"))
    vistas = []

    def request(metodo, url, **op):
        vistas.append(op["params"])
        return SimpleNamespace(status_code=200, content=b"[]", json=lambda: [])

    def get(url, **op):
        filtro = op["params"]
        total = {"reason": "7", "datos->>confianza_pais": "9"}.get(next((k for k in filtro if k not in ("select", "limit")), ""), "8306")
        return SimpleNamespace(status_code=206, headers={"Content-Range": "0-0/" + total})
    repo = RepositorioSupabase(SimpleNamespace(request=request, get=get))
    assert list(repo.candidatas_por_confirmar()) == []
    consulta = urlencode(vistas[0])
    assert " " not in vistas[0]["reason"] and "+" not in consulta.split("reason=")[1].split("&")[0]
    assert repo.conteo_dudosas() == {"catalogo": 8306, "por_confirmar": 7, "confianza_baja": 9}


def test_descargar_base_sin_las_sin_confirmar():
    import csv
    import io
    api = TestClient(crear_app(demo=True, repositorio=RepositorioDemo()))
    r = api.get("/api/base.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert r.headers["x-incluidas"] == "1" and r.headers["x-omitidas-sin-confirmar"] == "1"
    filas = list(csv.DictReader(io.StringIO(r.text.lstrip("﻿"))))
    assert [f["external_id"] for f in filas] == ["demo-1"]
    assert filas[0]["hire_countries"] == "CO" and "estado_en_catalogo" not in filas[0]
    descartada = {"catalogo_vacantes": {"reason": "descartada por el operador", "confianza": "alta"}}
    cerrada = {"catalogo_vacantes": {"reason": "vacante cerrada", "confianza": "alta"}}
    assert revision.sin_confirmar(descartada) and not revision.sin_confirmar(cerrada)


def test_base_ofertas_lee_mas_de_una_pagina_con_ids_numericos(monkeypatch):
    from types import SimpleNamespace
    from panel.repositorio import RepositorioSupabase
    monkeypatch.setattr("buscador.supabase.credenciales", lambda: ("https://prueba.supabase.co", "clave-ficticia"))
    todas = [{"id": n, "external_id": f"x{n}", "catalogo_vacantes": {"reason": None, "confianza": "alta"}}
             for n in range(1, 593)]  # 592 filas: más de una página de 500, como la base real

    def request(metodo, url, **op):
        desde = int(op["params"].get("id", "gt.0")[3:])
        lote = [f for f in todas if f["id"] > desde][:op["params"]["limit"]]
        return SimpleNamespace(status_code=200, content=b"[]", json=lambda: lote)
    repo = RepositorioSupabase(SimpleNamespace(request=request))
    assert len(repo.base_ofertas()) == 592
    texto, incluidas, omitidas, _ = revision.exportar_base(repo)
    assert incluidas == 592 and omitidas == 0 and texto.count("\n") == 593


def test_base_sigue_el_contrato_v1():
    import csv
    import io
    from buscador import contrato

    class R(RepositorioDemo):
        def base_ofertas(self):
            return [{"id": 7, "created_at": "2026-11-10T00:00:00+00:00", "external_id": "a", "job_title": "QA",
                     "company_name": "Lumen", "description_full": "Línea uno\nLínea dos", "hire_countries": ["CO", "MX"],
                     "language_requirements": [{"language": "en", "level": "B2", "required": True},
                                               {"language": "fr", "level": None, "required": False}],
                     "scraped_at": "2026-11-10T07:12:34.123456+00:00", "published_date": "2026-11-09",
                     "years_experience_min": 3, "enlaces_alternativos": ["https://a.example/1", "https://b.example/2"],
                     "catalogo_vacantes": {"reason": None, "confianza": "alta"}}]
    texto, incluidas, _, _ = revision.exportar_base(R())
    lector = csv.reader(io.StringIO(texto.lstrip("\ufeff")))
    cabecera = next(lector)
    assert cabecera == contrato.COLUMNAS + contrato.EXTRAS + ["numero"]  # v48: numero al final; orden del contrato, sin id/created_at/estado
    filas = [dict(zip(cabecera, f)) for f in lector]
    assert incluidas == 1 and len(filas) == 1  # el salto de línea va entre comillas: sigue siendo una sola fila
    f = filas[0]
    assert f["description_full"] == "Línea uno\nLínea dos"  # el texto no se altera
    assert f["hire_countries"] == "CO|MX" and f["language_requirements"] == "en:B2:1|fr::0"
    assert f["scraped_at"] == "2026-11-10T07:12:34Z" and f["published_date"] == "2026-11-09"
    assert f["years_experience_min"] == "3" and f["enlaces_alternativos"] == "https://a.example/1|https://b.example/2"
    assert f["salary_min"] == "" and f["external_id"] == "a"


def test_csv_general_y_por_cliente_del_dia_o_de_toda_la_base():
    """Reunión del 14 nov: el general de un día trae lo entregado y lo asignado ese día; el de un cliente, lo que el
    panel le asignó; la misma vacante sale en el archivo de cada cliente y una sola vez en el general."""
    import csv
    import io
    from datetime import datetime, timedelta
    api = TestClient(crear_app(demo=True, repositorio=RepositorioDemo()))
    uno, dos = [c["id"] for c in configuracion_demo()["clientes"]][:2]
    ayer = (datetime.fromisoformat(hoy()) - timedelta(days=1)).date().isoformat()

    def ids(r):
        return [f["external_id"] for f in csv.DictReader(io.StringIO(r.text.lstrip("\ufeff")))]
    general = api.get("/api/base.csv", params={"fecha": hoy()})
    assert ids(general) == ["demo-1"] and general.headers["x-omitidas-sin-confirmar"] == "1"
    assert 'filename="vacantes-' + hoy() + '-todas.csv"' in general.headers["content-disposition"]
    assert ids(api.get("/api/base.csv", params={"fecha": ayer})) == ["demo-3"]
    assert ids(api.get("/api/base.csv", params={"todo": "true"})) == ["demo-1", "demo-3"]
    # Por cliente: la de hoy y, con «toda la base», también la que recibió ayer.
    assert ids(api.get("/api/base.csv", params={"fecha": hoy(), "cliente": uno})) == ["demo-1"]
    assert ids(api.get("/api/base.csv", params={"todo": "true", "cliente": uno})) == ["demo-1", "demo-3"]
    r = api.get("/api/base.csv", params={"fecha": hoy(), "cliente": dos})
    assert ids(r) == ["demo-1"] and r.headers["x-omitidas-sin-confirmar"] == "1"
    assert "-cliente.csv" in r.headers["content-disposition"]
    assert api.get("/api/base.csv", params={"fecha": "14/11/2026"}).status_code == 422
    assert api.get("/api/base.csv", params={"cliente": "no-es-un-id"}).status_code == 422


def test_csv_por_cliente_cuenta_las_asignadas_sin_fila_en_ofertas():
    class R(RepositorioDemo):
        def vacantes_asignadas(self, fecha=None, cliente_id=None):
            return {"demo-v1", "post-sin-ficha"}
    texto, incluidas, omitidas, sin_fila = revision.exportar_base(R(), fecha=hoy(), cliente_id="c")
    assert incluidas == 1 and omitidas == 0 and sin_fila == 1 and "post-sin-ficha" not in texto


def test_ofertas_de_consulta_por_fecha_y_por_grupos_de_vacantes(monkeypatch):
    from types import SimpleNamespace
    from panel.repositorio import RepositorioSupabase
    monkeypatch.setattr("buscador.supabase.credenciales", lambda: ("https://prueba.supabase.co", "clave-ficticia"))
    pedidas = []

    def request(metodo, url, **op):
        pedidas.append((url.rsplit("/", 1)[-1], dict(op["params"])))
        return SimpleNamespace(status_code=200, content=b"[]", json=lambda: [])
    repo = RepositorioSupabase(SimpleNamespace(request=request))
    repo.ofertas_de(fecha="2026-11-14")
    assert pedidas[-1][1]["delivery_date"] == "eq.2026-11-14"
    pedidas.clear()
    repo.ofertas_de(vacante_ids=[f"v{n}" for n in range(250)])
    grupos = [p for t, p in pedidas if t == "ofertas"]
    assert len(grupos) == 3 and grupos[0]["vacante_id"].startswith('in.("v0","v1"')


def test_confirmar_con_varias_etiquetas_y_paises_de_fuera():
    """Contrato v23: «LATAM y EE. UU.» de una vez; los cubiertos van a `paises` y todos a `paises_mundo`."""
    d = revision.con_paises({"titulo": "QA"}, revision.expandir(["LATAM", "US"]))
    assert "CO" in d["paises"] and "US" not in d["paises"] and "US" in d["paises_mundo"]
    assert d["confianza_pais"] == "alta" and not d["alcance_mundial"]
    assert revision.con_paises({}, ["MUNDO"])["alcance_mundial"]


def test_sesion_trae_todos_los_paises():
    api = TestClient(crear_app(demo=True, repositorio=RepositorioDemo()))
    mundo = api.get("/api/session").json()["paises_mundo"]
    assert len(mundo) > 240 and {"codigo": "DE", "nombre": "Alemania"} in mundo


# ── Contrato v25: «Coincide por funciones» ────────────────────────────────────────────────────────────────────────

def test_funciones_sirve_sin_pais_asigna_y_aprende_el_titulo():
    r = RepositorioDemo()
    listado = revision.listar(r, hoy())["pendientes"]
    f = next(x for x in listado if x["vacante_id"] == "rev-demo-funciones")
    assert f["funciones"] and f["sugerida"] == "sirve"
    resultado = revision.decidir(r, "rev-demo-funciones", "sirve")  # sin elegir país
    assert resultado["asignadas"] == 1
    cargo_id = configuracion_demo()["cargos"][0]["id"]
    assert r.ajuste("titulos_aprendidos", {})[cargo_id] == ["Experience Lead"]


def test_funciones_no_sirve_no_archiva_la_vacante():
    r = RepositorioDemo()
    archivadas = []
    r.archivar_catalogo = lambda vid, razon: archivadas.append(vid)
    revision.decidir(r, "rev-demo-funciones", "no_sirve")
    assert archivadas == [] and r.revisiones(vacante_id="rev-demo-funciones")[0]["estado"] == "descartada"


def test_titulos_aprendidos_entran_como_similares():
    from panel import ejecutor
    cfg = configuracion_demo()
    cargo_id = cfg["cargos"][0]["id"]
    mapa, _, _ = ejecutor.preparar({"configuracion": cfg}, hoy(), {cargo_id: ["Experience Lead"]})
    fam = next(m for m in mapa if m["id"] == "cargo:" + cargo_id)
    assert "Experience Lead" in fam["similares"]
    with ejecutor.activar({"configuracion": cfg}, hoy(), {cargo_id: ["Experience Lead"]}):
        from buscador import familias
        assert familias.clasificar("Experience Lead")[0] == {"familia": "cargo:" + cargo_id, "coincidencia": "similar"}


def test_preparar_cola_agrega_las_de_funciones_solo_para_perfiles_compatibles():
    from panel.modelos import Configuracion
    cfg_dict = configuracion_demo()
    cfg_dict["cargos"][0]["funciones"] = ["user research", "wireframes", "figma", "design system"]
    cfg = Configuracion.model_validate(cfg_dict)
    rid = "cargo:" + cfg_dict["cargos"][0]["id"]
    texto = "Tareas: user research, wireframes, Figma y design system. " * 6

    def fila(vid, paises):
        return {"id": vid, "description_full": texto,
                "datos": {"id": vid, "titulo": "Experience Lead", "empresa": "Nexo", "ubicacion": "Remote",
                          "paises": paises, "paises_mundo": paises, "confianza_pais": "alta", "modalidad": "remoto",
                          "idioma": "en", "fecha_publicacion": hoy(), "anos_min": 2, "ingles": "intermedio",
                          "familias": [{"familia": rid, "coincidencia": "funciones"}]}}

    class R(RepositorioDemo):
        def candidatas_por_funciones(self, desde=None):
            return [fila("f-co", ["CO"]), fila("f-br", ["BR"])]  # la segunda no sirve a nadie (país)
    r = R()
    revision.preparar_cola(r, cfg, hoy(), {})
    nuevas = {x["vacante_id"]: x for x in r.revisiones() if x["vacante_id"].startswith("f-")}
    assert set(nuevas) == {"f-co"} and nuevas["f-co"]["motivo"] == revision.FUNCIONES
    assert "user research" in nuevas["f-co"]["pista"]
    assert {p["cargo_id"] for p in nuevas["f-co"]["perfiles"]} == {cfg_dict["cargos"][0]["id"]}


def test_v32_sugerencia_clara_se_aplica_sola_y_la_dudosa_espera(monkeypatch):
    monkeypatch.setattr(revision, "APLICAR_SUGERENCIAS", True)
    cfg, _ = _cfg()
    clara = _fila(1, "Remote Remoto x")  # «Preferably based in Colombia or Mexico»: países cubiertos, sin extranjeros
    dudosa = _fila(2, "Remote Remoto y", texto=("We are looking for a Product Designer to join our team. We require 2 "
                                                "years of experience. English B2 required. We build products. ") * 3)
    r = Repo([clara, dudosa])
    resumen = revision.preparar_cola(r, cfg, hoy(), {p.id: 0 for p in cfg.perfiles})
    estados = {x["vacante_id"]: x["estado"] for x in r.revisiones()}
    assert estados[clara["id"]] == "confirmada" and estados[dudosa["id"]] == "pendiente"
    assert resumen["resueltas_por_sugerencia"] == 1
    assert r.revisiones(vacante_id=clara["id"])[0]["motivo"] == "decidida por sugerencia clara"

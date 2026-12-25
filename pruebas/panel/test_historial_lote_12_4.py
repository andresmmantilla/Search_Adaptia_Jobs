"""P-21.31: lote estricto (12.15b) y lecturas de historial acotadas (12.4, E-REN T4).

12.15b: si no se puede leer lo que cada persona ya recibió, en esa pasada no se registra NADA (antes se registraba el
lote sin poder filtrarlo, y podía repetir una vacante que la persona ya tuvo por otro camino).
12.4: `_reutilizar` ya no baja 14 días de fichas completas (`select=*`): lee id, fecha y título y solo trae la ficha de
las que alguien que va corto podría recibir; `leer_entregas`/`leer_lote` por clave (sin OFFSET ni corte en una página
corta); `/api/cobertura` en una copia de 60 s. Mismos resultados: pruebas de equivalencia con la versión anterior."""
from datetime import date, datetime, timedelta, timezone
import json
import random

import pytest
from fastapi.testclient import TestClient

from buscador import familias, supabase, vacante
from panel import ejecutor, servicio
from panel.api import crear_app
from panel.repositorio import ErrorRepositorio, RepositorioDemo, configuracion_demo, hoy, paginar, por_ids
from panel.terminos import grado
from pruebas.panel.test_recibidas_sin_tope import PostgREST

TEXTO = ("We are hiring for our product team. You will run user research, design flows in Figma and work with "
         "engineering every day. ") * 6
REUTILIZAR = ejecutor._reutilizar  # la versión nueva (las pruebas la cambian por la anterior con monkeypatch)
TITULOS = ["Product Designer", "UX Designer", "Senior Product Designer", "Data Engineer", "Accountant",
           "Backend Developer", "UX Researcher", "Sales Manager", "UI Designer", "Nurse"]


def _vacante(n, titulo="Product Designer"):
    v = vacante.crear(titulo, f"Empresa {n}", f"https://jobs.lever.co/e/r-{n}", "Lever", ubicacion="Chicago, IL",
                      descripcion=TEXTO, fecha=hoy(), hoy=hoy(), remoto=None)
    if v is None:  # un título que la captura descarta
        return None
    ahora = datetime.now(timezone.utc).isoformat()
    v["verificacion"] = {"estado": "verificada",
                         "enlaces": [{"url": v["enlace"], "estado": "verificada", "comprobada_en": ahora}]}
    v["familias"] = familias.clasificar(v["titulo"], v["_descripcion"])
    return v


@pytest.fixture
def cfg():
    c = configuracion_demo()
    for p in c["perfiles"][1:]:
        p["activo"] = False
    c["perfiles"][0].update(vive_en="US", modalidades=["remoto", "hibrido", "presencial"], ciudades=["Chicago"],
                            idiomas=["es", "en"], ingles_maximo="native", ubicaciones=[], meta_diaria=10)
    return c


# ── 12.15b: lote estricto ───────────────────────────────────────────────────────────────────────────────────────────
def test_sin_poder_leer_lo_recibido_no_se_registra_nada_en_esa_pasada(cfg, capsys):
    p = cfg["perfiles"][0]
    del_lote = _vacante(1)
    lote = [{"vacante_id": del_lote["id"], "delivery_date": hoy(), "role_id": "cargo:" + cfg["cargos"][0]["id"],
             "match_grade": "exact", "snapshot": del_lote}]

    def caida(ruta, params):
        if ruta == "panel_asignaciones":
            def error():
                raise ErrorRepositorio()
            return error
        return None
    repo = PostgREST({"entregas_diarias": lote}, fallar=caida)
    ejecutor.registrar(repo, {"revision": 1, "configuracion": cfg}, hoy(), vacantes=[_vacante(2)], cache_enlaces={})
    assert repo.asignadas == []  # antes: la del lote se registraba sin poder saber si ya la tenía
    e = repo.ejecucion
    assert e["estado"] == "parcial" and e["resumen"]["historial_sin_leer"] is True
    assert e["resumen"]["asignaciones"] == 0 and e["resumen"]["vacantes"] == 1  # el lote del día sigue contado
    err = capsys.readouterr().err
    assert "[aviso] ejecutor:recibidas" in err and "no se registra nada" in err
    assert p["id"] not in err and p["cliente_id"] not in err


def test_una_pasada_posterior_sin_historial_no_pisa_lo_registrado_antes(cfg):
    del_lote = _vacante(1)
    lote = [{"vacante_id": del_lote["id"], "delivery_date": hoy(), "role_id": "cargo:" + cfg["cargos"][0]["id"],
             "match_grade": "exact", "snapshot": del_lote}]
    caer = []

    def caida(ruta, params):
        if caer and ruta == "panel_asignaciones":
            def error():
                raise ErrorRepositorio()
            return error
        return None
    repo = PostgREST({"entregas_diarias": lote}, fallar=caida)
    ejecutor.registrar(repo, {"revision": 1, "configuracion": cfg}, hoy())  # primera pasada: bien
    antes = {"estado": repo.ejecucion["estado"], **repo.ejecucion["resumen"]}
    assert antes["asignaciones"] == 1
    caer.append(True)
    ejecutor.registrar(repo, {"revision": 1, "configuracion": cfg}, hoy())  # segunda: sin historial
    assert len(repo.asignadas) == 1 and repo.ejecucion["estado"] == antes.pop("estado")
    assert repo.ejecucion["resumen"] == {**antes, "historial_sin_leer": True}


def test_con_la_lectura_bien_el_lote_se_registra_y_no_marca_nada(cfg):
    del_lote = _vacante(1)
    lote = [{"vacante_id": del_lote["id"], "delivery_date": hoy(), "role_id": "cargo:" + cfg["cargos"][0]["id"],
             "match_grade": "exact", "snapshot": del_lote}]
    repo = PostgREST({"entregas_diarias": lote})
    ejecutor.registrar(repo, {"revision": 1, "configuracion": cfg}, hoy())
    assert [a["vacante_id"] for a in repo.asignadas] == [del_lote["id"]]
    assert "historial_sin_leer" not in repo.ejecucion["resumen"]


# ── 12.4: `_reutilizar` con columnas justas ─────────────────────────────────────────────────────────────────────────
def _proyectar(fila, select):
    if select in (None, "", "*"):
        return dict(fila)
    salida = {}
    for campo in select.split(","):
        alias, _, ruta = campo.rpartition(":")
        texto = "->>" in ruta
        columna, *claves = ruta.replace("->>", "->").split("->")
        valor = fila.get(columna)
        for k in claves:
            valor = valor.get(k) if isinstance(valor, dict) else None
        if texto and valor is not None and not isinstance(valor, str):
            valor = json.dumps(valor)
        salida[alias or columna] = valor
    return salida


class Proyectado(PostgREST):
    """El PostgREST de prueba que además respeta `select` (columnas, `alias:col->>clave`), `in.(…)` y cuenta los
    bytes de cada respuesta de `entregas_diarias` de días anteriores."""

    def __init__(self, tablas):
        super().__init__(tablas)
        self.bytes = 0

    def pedir(self, metodo, ruta, **op):
        params = dict(op.get("params") or {})
        filtros_in = {k: v for k, v in params.items() if str(v).startswith("in.")}
        for k in filtros_in:
            params.pop(k)
        limite = params.pop("limit", None) if filtros_in else None  # el límite va después del filtro `in.`
        filas = super().pedir(metodo, ruta, **{**op, "params": params})
        if metodo != "GET" or not isinstance(filas, list):
            return filas
        for k, v in filtros_in.items():
            valores = set(v[4:-1].split(","))
            filas = [f for f in filas if str(f.get(k)) in valores]
        filas = filas[:limite] if limite is not None else filas
        filas = [_proyectar(f, params.get("select")) for f in filas]
        if ruta == "entregas_diarias" and str(params.get("delivery_date", "")).startswith("gte."):
            self.bytes += len(json.dumps(filas))
        return filas


def _reutilizar_anterior(repo, cfg, fecha, completar, filas, fila, operativos, recibidas, **_):
    """Copia fiel de `ejecutor._reutilizar` antes de la P-12.4 (tarea P-21.31): referencia de equivalencia. Se puede
    borrar cuando la versión nueva lleve un tiempo en producción sin diferencias."""
    from panel.afinidad import AMPLIACIONES, evaluar, evaluar_ampliada
    bajos = completar.bajos(cfg)
    if not bajos:
        return 0
    desde = (datetime.fromisoformat(fecha) - timedelta(days=ejecutor.DIAS_REUTILIZAR)).date().isoformat()
    previas = list(paginar(repo.pedir, "entregas_diarias", "vacante_id",
                           {"delivery_date": f"gte.{desde}", "select": "*"}))
    previas = sorted((r for r in previas if r.get("delivery_date", "") < fecha), key=lambda r: r["delivery_date"],
                     reverse=True)
    vistas_por_perfil = ejecutor._vistas(recibidas, filas, bajos)
    enviadas = {}
    for b in por_ids(repo.pedir, "panel_borradores", "cliente_id", (str(p.cliente_id) for _, p in bajos),
                     "id,cliente_id,vacantes"):
        enviadas.setdefault(b["cliente_id"], set()).update(b.get("vacantes") or [])
    añadidas = 0
    for cargo, p in bajos:
        raw = operativos[str(cargo.id)]
        vistas = vistas_por_perfil[str(p.id)] | enviadas.get(str(p.cliente_id), set())
        for row in previas:
            if not completar.falta(p):
                break
            if row["vacante_id"] in vistas or not grado(row["snapshot"].get("titulo") or "", raw, cercanos=True)[0]:
                continue
            if ejecutor._otro_oficio(row["snapshot"], raw):
                continue
            if not completar.cabe(p, row["vacante_id"]):
                continue
            match, extra = evaluar(row["snapshot"], p, fecha), [{"reutilizada": row["delivery_date"]}]
            if not match["compatible"]:
                nivel = next((n for n in AMPLIACIONES if evaluar_ampliada(row["snapshot"], p, fecha, n)["compatible"]),
                             None)
                if not nivel or not completar.cabe_ampliada(p):
                    continue
                match, extra = evaluar_ampliada(row["snapshot"], p, fecha, nivel), [*extra, {"ampliacion": nivel}]
            vistas.add(row["vacante_id"])
            completar.anotar(p, row["vacante_id"])
            filas.append(fila(row, p, str(cargo.id), match["pruebas"], extra))
            añadidas += 1
    return añadidas


def _escenario(semilla, cfg):
    """14 días de lotes con títulos variados, parte ya recibida por la persona y parte de hoy (no cuenta)."""
    azar = random.Random(semilla)
    p = cfg["perfiles"][0]
    previas, asignaciones = [], []
    for n in range(240):
        dias = azar.randint(0, 16)
        v = _vacante(1000 * semilla + n, azar.choice(TITULOS))
        if v is None:
            continue
        previas.append({"vacante_id": v["id"], "delivery_date": (date.fromisoformat(hoy()) - timedelta(days=dias))
                        .isoformat(), "role_id": "cargo:otro", "match_grade": azar.choice(["exact", "similar"]),
                        "selected_at": "2026-11-01T00:00:00+00:00", "snapshot": v})
        if azar.random() < 0.6:
            asignaciones.append({"id": f"a{semilla}-{n:05d}", "perfil_id": p["id"], "vacante_id": v["id"]})
    return {"entregas_diarias": previas, "panel_asignaciones": asignaciones}


def _correr(monkeypatch, cfg, tablas, reutilizar):
    monkeypatch.setattr(ejecutor, "_reutilizar", reutilizar)
    repo = Proyectado(json.loads(json.dumps(tablas)))
    ejecutor.registrar(repo, {"revision": 1, "configuracion": cfg}, hoy())
    return repo


@pytest.mark.parametrize("semilla", [1, 2, 3, 4])
def test_reutilizar_da_lo_mismo_que_antes_con_un_tercio_de_los_bytes(monkeypatch, cfg, semilla):
    tablas = _escenario(semilla, cfg)
    antes = _correr(monkeypatch, cfg, tablas, _reutilizar_anterior)
    despues = _correr(monkeypatch, cfg, tablas, REUTILIZAR)
    assert antes.asignadas and antes.asignadas == despues.asignadas  # mismas filas, mismo orden
    assert antes.ejecucion["resumen"]["reutilizadas"] == despues.ejecucion["resumen"]["reutilizadas"] > 0
    assert despues.bytes * 3 <= antes.bytes  # criterio (2) de T4: ÷3 o más


def test_una_ficha_que_no_llega_no_deja_reutilizar_con_datos_a_medias(monkeypatch, cfg, capsys):
    tablas = _escenario(7, cfg)
    repo = Proyectado(tablas)
    original = repo.pedir

    def sin_fichas(metodo, ruta, **op):
        filas = original(metodo, ruta, **op)
        if ruta == "entregas_diarias" and str((op.get("params") or {}).get("vacante_id", "")).startswith("in."):
            return filas[:-1]
        return filas
    repo.pedir = sin_fichas
    ejecutor.registrar(repo, {"revision": 1, "configuracion": cfg}, hoy())
    assert repo.ejecucion["resumen"]["reutilizadas"] == 0
    assert "[aviso] ejecutor:329" in capsys.readouterr().err


# ── 12.4: `leer_entregas` y `leer_lote` por clave ───────────────────────────────────────────────────────────────────
class Sesion:
    """`requests.Session` mínima sobre las tablas, con un máximo de filas por respuesta (`max-rows` de Supabase)."""

    def __init__(self, tablas, max_filas):
        self.tablas, self.max_filas, self.pedidos = tablas, max_filas, []

    def get(self, url, params=None, **op):
        tabla = url.rsplit("/", 1)[-1]
        params = dict(params or {})
        self.pedidos.append((tabla, params))
        clave = params["order"]
        filas = sorted(self.tablas[tabla], key=lambda f: f[clave])
        if "delivery_date" in params:
            filas = [f for f in filas if f["delivery_date"] == params["delivery_date"][3:]]
        if clave in params:
            filas = [f for f in filas if f[clave] > type(f[clave])(params[clave][3:])]
        filas = filas[:min(params["limit"], self.max_filas)]
        return type("R", (), {"status_code": 200, "json": lambda self: filas})()


def test_leer_entregas_lee_todo_por_clave_aunque_supabase_corte_cada_respuesta(monkeypatch):
    monkeypatch.setattr(supabase, "credenciales", lambda: ("https://x.supabase.co", "sb_secret_prueba"))
    entregas = [{"vacante_id": f"{n:016x}", "delivery_date": hoy() if n < 550 else "2026-11-01",
                 "enlace": f"https://jobs.lever.co/e/{n}", "role_id": "ux", "match_grade": "exact",
                 "selected_at": "2026-11-01T00:00:00+00:00", "snapshot": {"enlace": f"https://jobs.lever.co/e/{n}"}}
                for n in range(2300)]
    ofertas = [{"id": n, "offer_url": f"https://jobs.lever.co/v1/{n}", "delivery_date": "2026-10-01"}
               for n in range(1, 1500)]
    sesion = Sesion({"entregas_diarias": entregas, "ofertas": ofertas}, max_filas=300)
    memoria, lote = supabase.leer_entregas(hoy(), sesion)
    assert all(f"{n:016x}" in memoria for n in range(2300))  # antes: se cortaba en la primera página de 300
    assert sum(1 for k in memoria if "/v1/" in k) == 1499
    assert len(lote["elegidas"]["ux"]) == 550  # antes `limit: 500` cortaba un lote de hasta 600
    assert not any("offset" in p for _, p in sesion.pedidos)


def test_leer_entregas_falla_si_la_respuesta_es_rara(monkeypatch):
    monkeypatch.setattr(supabase, "credenciales", lambda: ("https://x.supabase.co", "sb_secret_prueba"))

    class Rota:
        def get(self, url, **op):
            return type("R", (), {"status_code": 200, "json": lambda self: [{"sin_clave": 1}]})()
    with pytest.raises(RuntimeError, match="memoria de entregas"):
        supabase.leer_entregas(hoy(), Rota())


# ── 12.4: copia de 60 s en `/api/cobertura` ─────────────────────────────────────────────────────────────────────────
def test_cobertura_en_copia_de_60_s_que_una_escritura_deja_vieja(monkeypatch):
    llamadas = []
    original = servicio.cobertura
    monkeypatch.setattr(servicio, "cobertura", lambda repo, fecha=None: llamadas.append(1) or original(repo, fecha))
    api = TestClient(crear_app(demo=True, repositorio=RepositorioDemo()))
    primera = api.get("/api/cobertura").json()
    assert api.get("/api/cobertura").json() == primera and len(llamadas) == 1  # la segunda sale de la copia
    api.post("/api/ajustes/titulos", json={}, headers={"origin": "http://testserver"})  # cualquier escritura (aunque falle) sube el sello
    api.get("/api/cobertura")
    assert len(llamadas) == 2

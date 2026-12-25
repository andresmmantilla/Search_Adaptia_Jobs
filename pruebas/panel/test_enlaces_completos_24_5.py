"""P-24.5: «siempre 6». Con 20 vacantes ficticias de 3 empresas, «Copiar WhatsApp» daba 6 con cualquier número (2 por
empresa, sin decirlo) y el CSV solo traía las filas de `ofertas` (6 de 20). Ahora: la pantalla dice por qué faltan, el
máximo por empresa se puede cambiar, el CSV añade en memoria las formales asignadas (rescatadas incluidas) y cuenta lo
que queda fuera por motivo, y «Todos los enlaces» trae las 20 con su estado. Sin datos reales."""
import csv
import io
from types import SimpleNamespace

from fastapi.testclient import TestClient

from buscador import contrato
from panel import revision, servicio
from panel.api import crear_app
from panel.repositorio import RepositorioDemo, configuracion_demo, hoy

EMPRESAS = ("Norte", "Orbita", "Forma")


# ── WhatsApp ────────────────────────────────────────────────────────────────────────────────────────────────────────

def _lista(n):
    return {"id": f"v{n:02}", "titulo": f"Product Designer {n}", "empresa": EMPRESAS[n % 3], "modalidad": "remoto",
            "enlace": f"https://example.org/empleos/{n}", "estado": "lista", "cargo_nombre": "Product Designer"}


def _copiar(**op):
    r = {"ejecucion": {"fecha": hoy()}, "clientes": [], "vacantes": [_lista(n) for n in range(20)]}
    return servicio.whatsapp(None, "c1", resultados=r, contactos=[], **op)


def test_whatsapp_da_6_por_defecto_y_dice_por_que():
    for cuantas in (6, 10, 15, 20):  # el «siempre 6» de Andrés: pida lo que pida
        s = _copiar(cuantas=cuantas)
        assert s["vacantes"] == 6 and s["sobran"] == 14
        assert s["fuera_por_empresa"] == (0 if cuantas == 6 else 14)  # con 6 el corte es por el número pedido
    s = _copiar(cuantas=20)
    assert s["resumen"] == "Van 6 de 20: 14 fuera por máximo de 2 por empresa."
    assert s["candidatas"] == 20 and s["por_empresa"] == 2 and "Tengo 14" in s["texto"]


def test_whatsapp_da_n_con_el_maximo_por_empresa_cambiado():
    s = _copiar(cuantas=20, por_empresa=7)
    assert s["vacantes"] == 20 and s["sobran"] == 0 and s["resumen"] == "Van 20 de 20."
    s = _copiar(cuantas=20, por_empresa=5)
    assert s["vacantes"] == 15 and s["resumen"] == "Van 15 de 20: 5 fuera por máximo de 5 por empresa."
    s = _copiar(cuantas=4, por_empresa=7)
    assert s["vacantes"] == 4 and s["resumen"] == "Van 4 de 20: 16 fuera porque pediste 4."
    s = _copiar(cuantas=5)  # los dos motivos a la vez
    assert s["vacantes"] == 5 and s["fuera_por_cuantas"] + s["fuera_por_empresa"] == 15


def test_api_whatsapp_recibe_el_maximo_por_empresa():
    api = TestClient(crear_app(demo=True, repositorio=RepositorioDemo()))
    cliente = configuracion_demo()["clientes"][0]["id"]
    normal = api.get(f"/api/whatsapp/{cliente}", params={"cuantas": 20}).json()
    assert normal["por_empresa"] == 2 and normal["vacantes"] == 10 and "por máximo de 2" in normal["resumen"]
    cuatro = api.get(f"/api/whatsapp/{cliente}", params={"cuantas": 20, "por_empresa": 4}).json()
    assert cuatro["por_empresa"] == 4 and cuatro["vacantes"] == 20
    for malo in (0, 51):
        assert api.get(f"/api/whatsapp/{cliente}", params={"por_empresa": malo}).status_code == 422


# ── CSV ─────────────────────────────────────────────────────────────────────────────────────────────────────────────

def _fila_ofertas(n, confianza="alta"):
    return {"id": n, "external_id": f"ext-{n}", "vacante_id": f"v{n:02}", "delivery_date": hoy(),
            "job_title": f"Product Designer {n}", "company_name": EMPRESAS[n % 3], "status": "active",
            "offer_url": f"https://example.org/empleos/{n}", "location": "Remote", "hire_countries": ["CO"],
            "catalogo_vacantes": {"reason": None, "status": "active", "confianza": confianza}}


def _catalogo(n, tipo="", confianza="alta", verificada=True):
    url = f"https://example.org/empleos/{n}"
    datos = {"id": f"v{n:02}", "titulo": f"Product Designer {n}", "empresa": EMPRESAS[n % 3], "paises": ["CO"],
             "confianza_pais": confianza, "modalidad": "remoto", "idioma": "es", "ubicacion": "Remoto, Colombia",
             "fecha_publicacion": hoy(), "enlace": url, "enlace_directo": "", "_capturada": hoy()}
    if tipo:
        datos.update(tipo=tipo, enlace=f"https://www.linkedin.com/posts/ejemplo-activity-70000000000000000{n:02}")
    if verificada:
        datos["verificacion"] = {"estado": "verificada", "enlaces": [{"url": datos["enlace"], "estado": "verificada"}]}
    return {"id": f"v{n:02}", "match_grade": "similar", "cargo_id": "cargo-pd", "cargo": "Product Designer",
            "panel_ejecuciones": {"fecha": hoy()},
            "catalogo_vacantes": {"id": f"v{n:02}", "status": "active", "reason": None, "datos": datos,
                                  "description_full": "Diseño de producto digital."}}


class Repo20:
    """20 asignadas hoy: 6 en `ofertas` (una con país sin confirmar), 8 formales rescatadas (no van a `ofertas`),
    1 formal sin confirmar, 3 posts, 1 sin enlace comprobado y 1 sin vacante en el catálogo. Solo lectura: si algo
    intentara escribir (en `ofertas` o donde sea) fallaría por no existir el método."""

    def __init__(self):
        self.ofertas = [_fila_ofertas(n) for n in range(5)] + [_fila_ofertas(5, confianza="baja")]
        detalle = [_catalogo(n) for n in range(6, 14)] + [_catalogo(14, confianza="baja")]
        detalle += [_catalogo(n, tipo="post") for n in (15, 16, 17)] + [_catalogo(18, verificada=False)]
        self.detalle = {d["catalogo_vacantes"]["id"]: {**d, "vacante_id": d["id"]} for d in detalle}
        self.pedidas = []

    def vacantes_asignadas(self, fecha=None, cliente_id=None):
        return {f"v{n:02}" for n in range(20)}

    def ofertas_de(self, fecha=None, vacante_ids=None):
        return [f for f in self.ofertas if (fecha and f["delivery_date"] == fecha) or f["vacante_id"] in
                set(vacante_ids or [])]

    def base_ofertas(self):
        return list(self.ofertas)

    def asignadas_detalle(self, vacante_ids, fecha=None, cliente_id=None):
        self.pedidas.append(sorted(vacante_ids))
        return [self.detalle[i] for i in vacante_ids if i in self.detalle]


def _leer(texto):
    lector = csv.reader(io.StringIO(texto.lstrip("\ufeff")))
    cabecera = next(lector)
    return cabecera, [dict(zip(cabecera, f)) for f in lector]


def test_csv_reproduce_el_6_de_20_y_ahora_cuenta_todas():
    repo = Repo20()
    antes = [dict(f) for f in repo.ofertas]
    for op in ({"fecha": hoy()}, {"fecha": hoy(), "cliente_id": "c1"}, {"todo": True},
               {"todo": True, "cliente_id": "c1"}):
        d = revision.exportar_base_detalle(repo, **op)
        assert d["incluidas"] == 13 and d["completadas"] == 8, op  # antes: 5 (6 filas, 1 sin confirmar)
        assert (d["sin_confirmar"], d["posts"], d["sin_fila"]) == (2, 3, 2), op
        assert d["incluidas"] + d["sin_confirmar"] + d["posts"] + d["sin_fila"] == 20, op
        cabecera, filas = _leer(d["texto"])
        assert cabecera == contrato.COLUMNAS + contrato.EXTRAS + ["numero"]  # columnas iguales
        ids = {f["vacante_id"] for f in filas}
        assert {"v06", "v13"} <= ids and not ids & {"v05", "v14", "v15", "v18", "v19"}
        rescatada = next(f for f in filas if f["vacante_id"] == "v06")
        assert rescatada["offer_url"] == "https://example.org/empleos/6"
        assert rescatada["search_tag"] == "Product Designer"
        assert rescatada["delivery_date"] == hoy() and rescatada["match_grade"] == "similar"
        assert rescatada["status"] == "active" and rescatada["external_id"]
    assert repo.ofertas == antes  # nunca se escribe en `ofertas`
    # Compatibilidad: (texto, incluidas, sin confirmar, posts + sin ficha).
    _, incluidas, omitidas, sin_fila = revision.exportar_base(repo, fecha=hoy())
    assert (incluidas, omitidas, sin_fila) == (13, 2, 5)


def test_api_csv_dice_cuantas_faltan_por_motivo_tambien_en_el_general():
    api = TestClient(crear_app(demo=True, repositorio=_Demo20()))
    r = api.get("/api/base.csv", params={"fecha": hoy()})
    h = r.headers
    assert (h["x-incluidas"], h["x-completadas"], h["x-omitidas-sin-confirmar"]) == ("13", "8", "2")
    assert (h["x-omitidas-posts"], h["x-omitidas-sin-ficha"], h["x-sin-fila"]) == ("3", "2", "5")


def test_todos_los_enlaces_trae_las_20_con_posts_y_dudosas_marcadas():
    api = TestClient(crear_app(demo=True, repositorio=_Demo20()))
    r = api.get("/api/enlaces.csv", params={"fecha": hoy()})
    assert r.status_code == 200 and f'filename="enlaces-{hoy()}-todas.csv"' in r.headers["content-disposition"]
    cabecera, filas = _leer(r.text)
    assert cabecera == ["titulo", "empresa", "enlace", "estado"] and len(filas) == 20 == int(r.headers["x-total"])
    estados = [f["estado"] for f in filas]
    assert estados.count("enlace comprobado") == 13
    assert estados.count("dudosa: país sin confirmar") == 2
    assert estados.count(revision.ESTADO_POST) == 3 and estados.count(revision.ESTADO_SIN_COMPROBAR) == 1
    assert estados.count(revision.ESTADO_SIN_CATALOGO) == 1
    post = next(f for f in filas if f["estado"] == revision.ESTADO_POST)
    assert post["enlace"].startswith("https://www.linkedin.com/posts/")
    assert api.get("/api/enlaces.csv", params={"fecha": "24/12/2026"}).status_code == 422
    assert api.get("/api/enlaces.csv", params={"cliente": "no-es-un-id"}).status_code == 422


class _Demo20(RepositorioDemo):
    def __init__(self):
        super().__init__()
        self._veinte = Repo20()

    def vacantes_asignadas(self, fecha=None, cliente_id=None):
        return self._veinte.vacantes_asignadas()

    def ofertas_de(self, fecha=None, vacante_ids=None):
        return self._veinte.ofertas_de(fecha, vacante_ids)

    def base_ofertas(self):
        return self._veinte.base_ofertas()

    def asignadas_detalle(self, vacante_ids, fecha=None, cliente_id=None):
        return self._veinte.asignadas_detalle(vacante_ids, fecha, cliente_id)


def test_supabase_lee_las_asignadas_en_grupos_una_por_vacante_y_sin_descripcion_de_posts(monkeypatch):
    from panel.repositorio import RepositorioSupabase
    monkeypatch.setattr("buscador.supabase.credenciales", lambda: ("https://prueba.supabase.co", "clave-ficticia"))
    pedidas = []
    asignaciones = [{"id": "a1", "vacante_id": "v1", "panel_ejecuciones": {"fecha": "2026-12-20"}, "cargo": "QA"},
                    {"id": "a2", "vacante_id": "v1", "panel_ejecuciones": {"fecha": "2026-12-23"}, "cargo": "QA"},
                    {"id": "a3", "vacante_id": "p1", "panel_ejecuciones": {"fecha": "2026-12-23"}, "cargo": "QA"}]
    catalogo = [{"id": "p1", "datos": {"tipo": "post"}}, {"id": "v1", "datos": {"titulo": "QA"}}]

    def request(metodo, url, **op):
        params = dict(op["params"])
        pedidas.append((metodo, url.rsplit("/", 1)[-1], params))
        tabla, desde = url.rsplit("/", 1)[-1], params.get("id", "gt.")[3:]
        filas = {"panel_ejecuciones": [{"id": "e1"}], "panel_asignaciones": asignaciones,
                 "catalogo_vacantes": catalogo}.get(tabla, [])
        if tabla == "panel_asignaciones":
            filas = sorted([f for f in filas if f["id"] > desde], key=lambda f: f["id"])
        if tabla == "catalogo_vacantes":  # sin páginas: un `id=gt.…` borraría el filtro `id=in.(…)`
            assert params["id"].startswith("in.(") and "order" not in params
            filas = [f for f in filas if f["id"] in params["id"]]
            if params["select"] == "id,description_full":
                filas = [{"id": f["id"], "description_full": "Texto"} for f in filas]
        return SimpleNamespace(status_code=200, content=b"[]", json=lambda: filas)
    repo = RepositorioSupabase(SimpleNamespace(request=request))
    salida = {a["vacante_id"]: a for a in repo.asignadas_detalle([f"v{n}" for n in range(150)] + ["p1"],
                                                                 fecha="2026-12-24", cliente_id="c1")}
    assert all(m == "GET" for m, _, _ in pedidas)  # solo lee
    grupos = [p for _, t, p in pedidas if t == "panel_asignaciones" and "gt." not in p.get("id", "")]
    assert len(grupos) == 2 and grupos[0]["ejecucion_id"] == "eq.e1" and grupos[0]["cliente_id"] == "eq.c1"
    assert "catalogo_vacantes" not in grupos[0]["select"]  # sin la vacante en cada asignación (Thermos)
    assert salida["v1"]["id"] == "a2"  # una por vacante: la del día más reciente
    assert salida["v1"]["catalogo_vacantes"]["description_full"] == "Texto"
    assert "description_full" not in salida["p1"]["catalogo_vacantes"]  # el post no baja su descripción
    descripciones = [p for _, t, p in pedidas if t == "catalogo_vacantes" and p["select"] == "id,description_full"]
    assert descripciones and all("p1" not in p["id"] for p in descripciones)

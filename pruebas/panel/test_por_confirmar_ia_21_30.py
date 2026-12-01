"""P-21.30: «Por confirmar» revisado por el Claude del cliente con un clic (flujo por_confirmar_claude.yml).
Listar sin datos personales; JSON inválido → no se aplica nada; aplicar = lo mismo que los botones del operador."""
import json
import re
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from panel import por_confirmar_ia as ia, revision
from panel.acciones import AccionesDemo
from panel.api import crear_app
from panel.repositorio import ErrorRepositorio, RepositorioDemo, configuracion_demo, hoy

RAIZ = Path(__file__).resolve().parents[2]
FLUJO = RAIZ / ".github" / "workflows" / "por_confirmar_claude.yml"
H = {"origin": "http://testserver"}


def _alias(repo):
    return ia.alias_perfiles(ia._version(repo, hoy()))


def _de(repo, vid):
    alias, _ = _alias(repo)
    return sorted(alias[p["perfil_id"]] for p in repo.revisiones(vacante_id=vid)[0]["perfiles"])


def _estados(repo):
    return {r["vacante_id"]: (r["estado"], r.get("motivo"), sorted(r.get("paises") or [])) for r in repo.revisiones()}


def test_listar_sin_datos_personales_y_con_perfiles_anonimos():
    r = RepositorioDemo()
    datos = ia.listar(r, hoy())
    texto = json.dumps(datos, ensure_ascii=False)
    cfg = configuracion_demo()
    for c in cfg["clientes"]:
        assert c["nombre"] not in texto and c["id"] not in texto
    for p in cfg["perfiles"]:
        assert p["id"] not in texto
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", texto) and "https://" not in texto
    assert set(datos) == {"lote", "fecha", "perfiles", "vacantes"} and len(datos["lote"]) == 8
    assert datos["perfiles"] and all(re.fullmatch(r"P\d{2}", a) for a in datos["perfiles"])
    for ficha in datos["perfiles"].values():  # solo cargo, países, modalidad e idiomas
        assert set(ficha) == {"cargo", "vive_en", "tambien_puede_trabajar_en", "modalidades", "idiomas", "ingles_hasta"}
    ids = {v["id"] for v in datos["vacantes"]}
    assert ids == {"rev-demo-0", "rev-demo-1", "rev-demo-2", "rev-demo-funciones"}
    assert {v["duda"] for v in datos["vacantes"]} == {"lugar", "cargo"}
    assert all(set(v["podria_servir_a"]) <= set(datos["perfiles"]) for v in datos["vacantes"])
    assert len(ia.listar(r, hoy(), tope=2)["vacantes"]) == 2


def test_tapa_correos_telefonos_y_enlaces():
    t = ia._sin_contacto("Escribe a rrhh@example.org o al +57 300 123 4567; ver https://x.org/a. Sueldo 1500 USD")
    assert "[correo]" in t and "[teléfono]" in t and "[enlace]" in t and "1500 USD" in t


@pytest.mark.parametrize("malo", [
    "no es json",
    {"lote": "x", "decisiones": []},  # lote corto
    {"decisiones": []},  # falta el lote
    "LOTE_OK_CON_CLAVE_EXTRA",
    "LOTE_OK_DECISION_RARA",
    "LOTE_OTRO",
    "UNA_BUENA_Y_UNA_MALA",
])
def test_json_invalido_no_aplica_nada(malo):
    r = RepositorioDemo()
    _, lote = _alias(r)
    buena = {"id": "rev-demo-0", "decision": "descartar", "confianza": "alta"}
    casos = {
        "LOTE_OK_CON_CLAVE_EXTRA": {"lote": lote, "decisiones": [{**buena, "extra": 1}]},
        "LOTE_OK_DECISION_RARA": {"lote": lote, "decisiones": [{**buena, "decision": "quizá"}]},
        "LOTE_OTRO": {"lote": "abcdef12", "decisiones": [buena]},
        "UNA_BUENA_Y_UNA_MALA": {"lote": lote, "decisiones": [buena, {"id": "rev-demo-2", "decision": "sirve",
                                                                       "confianza": "alta", "perfiles": ["P99"],
                                                                       "paises": ["CO"]}]},
    }
    antes = _estados(r)
    entrada = casos.get(malo, malo) if isinstance(malo, str) else malo
    with pytest.raises(ErrorRepositorio) as e:
        ia.aplicar(r, hoy(), json.dumps(entrada) if isinstance(entrada, dict) else entrada)
    assert e.value.estado == 422
    assert _estados(r) == antes  # nada se aplicó


def test_aplicar_es_lo_mismo_que_los_botones():
    """Las mismas decisiones por los botones (revision.decidir del operador) y por Claude dejan la bandeja igual."""
    con_botones, con_claude = RepositorioDemo(), RepositorioDemo()
    revision.decidir(con_botones, "rev-demo-2", "sirve", ["AR", "CO", "MX"], regenerar=False)
    revision.decidir(con_botones, "rev-demo-0", "no_sirve", regenerar=False)
    revision.decidir(con_botones, "rev-demo-funciones", "no_sirve", regenerar=False)
    _, lote = _alias(con_claude)
    resultado = ia.aplicar(con_claude, hoy(), json.dumps({"lote": lote, "decisiones": [
        {"id": "rev-demo-2", "decision": "sirve", "confianza": "alta", "perfiles": _de(con_claude, "rev-demo-2"),
         "paises": ["AR", "CO", "MX"], "motivo": "Dice LATAM"},
        {"id": "rev-demo-0", "decision": "descartar", "confianza": "alta", "motivo": "Es un curso"},
        {"id": "rev-demo-funciones", "decision": "solo_base", "confianza": "alta"},
        {"id": "rev-demo-1", "decision": "sirve", "confianza": "media", "perfiles": _de(con_claude, "rev-demo-1"),
         "paises": ["ES"]},  # confianza media: queda para el operador
    ]}))
    assert resultado["resueltas"] == 3 and resultado["dejadas"] == 1
    assert _estados(con_claude) == _estados(con_botones)
    assert _estados(con_claude)["rev-demo-1"][0] == "pendiente"
    a_botones = con_botones.estado.get("asignaciones_extra", [])
    a_claude = con_claude.estado.get("asignaciones_extra", [])
    assert [(a["perfil_id"], a["vacante_id"]) for a in a_claude] == [(a["perfil_id"], a["vacante_id"]) for a in a_botones]
    # Queda anotado quién confirmó (la etiqueta de la decisión es la del operador, como un clic).
    assert a_claude and all(e["confirmada"]["por"] == ia.AUTOR for a in a_claude for e in a["explicacion"]
                            if isinstance(e, dict) and "confirmada" in e)


def test_sirve_solo_para_los_perfiles_que_dice_claude():
    r = RepositorioDemo()
    alias, lote = _alias(r)
    de_2 = _de(r, "rev-demo-2")
    assert len(de_2) == 2
    ia.aplicar(r, hoy(), {"lote": lote, "decisiones": [
        {"id": "rev-demo-2", "decision": "sirve", "confianza": "alta", "perfiles": de_2[:1], "paises": ["LATAM"]}]})
    elegido = {pid for pid, a in alias.items() if a == de_2[0]}
    assert {a["perfil_id"] for a in r.estado.get("asignaciones_extra", [])} <= elegido


def test_solo_base_de_lugar_confirma_sin_asignar_y_lo_decidido_se_salta():
    r = RepositorioDemo()
    _, lote = _alias(r)
    revision.decidir(r, "rev-demo-0", "no_sirve", regenerar=False)  # el operador se adelantó
    res = ia.aplicar(r, hoy(), {"lote": lote, "decisiones": [
        {"id": "rev-demo-1", "decision": "solo_base", "confianza": "alta", "paises": ["US"]},
        {"id": "rev-demo-0", "decision": "descartar", "confianza": "alta"}]})
    assert res["resueltas"] == 1 and res["ya_decididas"] == 1 and res["asignadas"] == 0
    assert _estados(r)["rev-demo-1"] == ("confirmada", "confirmada por operador", ["US"])


def test_flujo_solo_lee_archivos_y_su_esquema_es_el_de_python():
    texto = FLUJO.read_text(encoding="utf-8")
    flujo = yaml.safe_load(texto)
    pasos = flujo["jobs"]["revisar"]["steps"]
    claude = next(p for p in pasos if str(p.get("uses", "")).startswith("anthropics/claude-code-action@"))
    assert claude["with"]["claude_code_oauth_token"] == "${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}"
    assert "anthropic_api_key" not in claude["with"]  # la suscripción, no la API de pago
    assert "env" not in claude  # Claude no recibe las claves de Supabase
    args = claude["with"]["claude_args"]
    assert "--allowedTools Read\n" in args and "Bash" in args.split("--disallowedTools", 1)[1]
    esquema = json.loads(re.search(r"--json-schema '(.+)'", args).group(1))
    modelo = ia.Respuesta.model_json_schema()
    item, item_py = esquema["properties"]["decisiones"]["items"], modelo["$defs"]["Decision"]
    assert esquema["required"] == modelo["required"] and item["required"] == item_py["required"]
    assert set(item["properties"]) == set(item_py["properties"])
    for campo in ("decision", "confianza"):
        assert item["properties"][campo]["enum"] == item_py["properties"][campo]["enum"]
    assert esquema["properties"]["decisiones"]["maxItems"] == ia.TOPE_MAXIMO
    assert set(flujo[True]) == {"workflow_dispatch"}  # solo a mano o desde el panel
    assert set(flujo[True]["workflow_dispatch"]["inputs"]) == {"tope", "resolver_todo", "forzar"}
    assert "contents: write" not in texto and "git push" not in texto


class _SinClaude:
    def estado(self, fresco=False):
        return {"en_curso": None, "ocupado": None, "ultima_pedida": None}


class _Acciones(_SinClaude):
    def __init__(self):
        self.lanzadas = 0

    def estado_claude(self):
        return {"estado": "corriendo", "creada": ""} if self.lanzadas else None

    def lanzar_claude(self):
        self.lanzadas += 1
        return {"lanzada": True}


def test_api_boton_oculto_sin_token_y_lanza_con_token():
    r = RepositorioDemo()
    acciones = _Acciones()
    api = TestClient(crear_app(demo=True, repositorio=r, acciones=acciones))
    assert api.get("/api/por-confirmar/claude").json() == {"disponible": False}  # el flujo aún no anotó el token
    r.guardar_ajuste(ia.CLAVE_ESTADO, {"configurado": False, "ultima": {"estado": "sin_token"}})
    assert api.get("/api/por-confirmar/claude").json() == {"disponible": False}
    r.guardar_ajuste(ia.CLAVE_ESTADO, {"configurado": True, "actualizado": "x",
                                       "ultima": {"estado": "lista", "resueltas": 3, "dejadas": 2}})
    e = api.get("/api/por-confirmar/claude").json()
    assert e["disponible"] and e["ultima"]["resueltas"] == 3 and e["corrida"] is None
    assert api.post("/api/por-confirmar/claude", headers=H).json() == {"lanzada": True} and acciones.lanzadas == 1
    assert api.get("/api/por-confirmar/claude").json()["corrida"]["estado"] == "corriendo"
    sin = TestClient(crear_app(demo=True, repositorio=RepositorioDemo(), acciones=_SinClaude()))
    assert sin.get("/api/por-confirmar/claude").json() == {"disponible": False}
    assert sin.post("/api/por-confirmar/claude", headers=H).status_code == 409


def test_demo_simula_la_revision():
    d = AccionesDemo()
    assert d.estado_claude() is None
    assert d.lanzar_claude() == {"lanzada": True} and d.estado_claude()["estado"] == "corriendo"
    with pytest.raises(ErrorRepositorio):
        d.lanzar_claude()


def test_una_de_confianza_baja_mal_armada_no_anula_las_de_alta():
    r = RepositorioDemo()
    _, lote = _alias(r)
    res = ia.aplicar(r, hoy(), {"lote": lote, "decisiones": [
        {"id": "rev-demo-0", "decision": "descartar", "confianza": "alta"},
        {"id": "rev-demo-2", "decision": "sirve", "confianza": "baja"}]})  # sin perfiles, pero no se iba a aplicar
    assert res["resueltas"] == 1 and res["dejadas"] == 1
    assert _estados(r)["rev-demo-2"][0] == "pendiente"


def test_sirve_de_cargo_aprende_solo_para_los_cargos_elegidos(monkeypatch):
    r = RepositorioDemo()
    rev = r.revisiones(vacante_id="rev-demo-funciones")[0]
    otro = {**rev["perfiles"][0], "perfil_id": "otro", "cargo_id": "cargo-ajeno"}
    r.actualizar_revision("rev-demo-funciones", {"perfiles": [*rev["perfiles"], otro]})
    aprendidos = []
    monkeypatch.setattr(revision, "aprender_titulo", lambda repo, fila: aprendidos.append(fila["perfiles"]))
    revision.decidir(r, "rev-demo-funciones", "sirve", regenerar=False, perfiles={rev["perfiles"][0]["perfil_id"]})
    assert [[p["cargo_id"] for p in ps] for ps in aprendidos] == [[rev["perfiles"][0]["cargo_id"]]]


def test_limites_de_consumo_del_flujo():
    flujo = yaml.safe_load(FLUJO.read_text(encoding="utf-8"))
    trabajo = flujo["jobs"]["revisar"]
    assert trabajo["timeout-minutes"] <= 15
    claude = next(p for p in trabajo["steps"] if str(p.get("uses", "")).startswith("anthropics/claude-code-action@"))
    args = claude["with"]["claude_args"]
    assert "--model claude-sonnet-5-5\n" in args
    assert int(re.search(r"--max-turns (\d+)", args).group(1)) <= 6
    assert "TOPE_DIA" in claude["if"]
    tope = next(p for p in trabajo["steps"] if "TOPE_DIA=si" in str(p.get("run", "")))
    assert "-ge 2" in tope["run"]
    assert ia.TOPE == 40 and ia.TOPE_MAXIMO == 80 and ia.LARGO_TEXTO <= 900


def test_maximo_dos_revisiones_al_dia():
    from datetime import datetime, timezone
    from panel import acciones as ac
    ahora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    hechas = [{"head_branch": "main", "created_at": ahora, "status": "completed", "conclusion": "success"}] * 2
    resumen = ac.resumen_claude(hechas, "main")
    assert resumen["hoy"] == 2 and resumen["maximo"] == ac.MAXIMO_DIA_CLAUDE == 2
    with pytest.raises(ErrorRepositorio) as e:
        ac._revisar_lanzamiento(resumen)
    assert "máximo" in e.value.mensaje
    ac._revisar_lanzamiento(ac.resumen_claude(hechas[:1], "main"))  # con 1 hoy, sí se puede
    d = AccionesDemo()
    d.DURACION = 0
    d.lanzar_claude()
    d.lanzar_claude()
    with pytest.raises(ErrorRepositorio):
        d.lanzar_claude()
    api = TestClient(crear_app(demo=True, repositorio=RepositorioDemo(), acciones=d))
    e = api.get("/api/por-confirmar/claude").json()
    assert e["hoy"] == 2 and e["maximo"] == 2


def test_listado_compacto_una_vacante_por_linea():
    datos = ia.listar(RepositorioDemo(), hoy())
    texto = ia.a_texto(datos)
    assert json.loads(texto) == datos
    assert len(texto.splitlines()) == len(datos["vacantes"]) + 2


def test_resolver_todo_aplica_media_y_baja_pero_no_las_dudosas():
    """Oscar, 1 dic: a mano, «resolver todo» aplica toda decisión que no sea «dudosa», con cualquier confianza."""
    r = RepositorioDemo()
    _, lote = _alias(r)
    res = ia.aplicar(r, hoy(), {"lote": lote, "decisiones": [
        {"id": "rev-demo-0", "decision": "descartar", "confianza": "media"},
        {"id": "rev-demo-1", "decision": "solo_base", "confianza": "baja", "paises": ["US"]},
        {"id": "rev-demo-2", "decision": "dudosa", "confianza": "baja"}]}, resolver_todo=True)
    assert res["resueltas"] == 2 and res["dejadas"] == 1
    estados = _estados(r)
    assert estados["rev-demo-0"][0] != "pendiente" and estados["rev-demo-1"][0] != "pendiente"
    assert estados["rev-demo-2"][0] == "pendiente"
    # sin el modo, las mismas de confianza media/baja no se aplican
    r2 = RepositorioDemo()
    res2 = ia.aplicar(r2, hoy(), {"lote": lote, "decisiones": [
        {"id": "rev-demo-0", "decision": "descartar", "confianza": "media"}]})
    assert res2["resueltas"] == 0 and _estados(r2)["rev-demo-0"][0] == "pendiente"


def test_resolver_todo_descarta_los_sirve_de_confianza_baja():
    """Oscar, 1 dic: lo dudoso se revisa bien y, si no está probado, no pasa a un cliente."""
    r = RepositorioDemo()
    _, lote = _alias(r)
    de_2 = _de(r, "rev-demo-2")
    res = ia.aplicar(r, hoy(), {"lote": lote, "decisiones": [
        {"id": "rev-demo-2", "decision": "sirve", "confianza": "baja", "perfiles": de_2[:1], "paises": ["LATAM"]}]},
        resolver_todo=True)
    assert res["resueltas"] == 1 and res["asignadas"] == 0
    assert _estados(r)["rev-demo-2"][0] != "pendiente"


def test_el_boton_resuelve_todo_por_defecto():
    flujo = yaml.safe_load(FLUJO.read_text(encoding="utf-8"))
    entradas = flujo[True]["workflow_dispatch"]["inputs"]
    assert entradas["resolver_todo"]["default"] is True and entradas["tope"]["default"] == "80"

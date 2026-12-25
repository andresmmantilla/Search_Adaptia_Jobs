"""P-13.1: el Vigía de avisos. Respuestas falsas de GitHub (JSON de `gh`) y de Supabase (conexión y Storage
simulados) y de la API de issues, sin red. Avisa al pasar cada umbral, calla debajo, un solo issue abierto y ningún
texto sale de la lista blanca."""
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re
from types import SimpleNamespace

import pytest
import yaml

from buscador import almacen_respaldos as ar, arranque, vigia

RAIZ = Path(__file__).resolve().parent.parent
AHORA = datetime(2026, 11, 28, 16, 0, tzinfo=timezone.utc)  # 11:00 de Bogotá
MB = 1_048_576


def _corrida(horas_atras, conclusion="success", estado="completed", rama="main", evento="workflow_dispatch"):
    creada = (AHORA - timedelta(hours=horas_atras)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"databaseId": 1, "status": estado, "conclusion": conclusion if estado == "completed" else "",
            "createdAt": creada, "event": evento, "headBranch": rama}


SANAS = {"bodega": [_corrida(3)], "captura": [_corrida(1)], "reloj": [_corrida(0.5)], "respaldo": [_corrida(100)]}


def _carpeta(tmp_path, corridas=None, flujos=None, commit=None, publicado="1000\n2000\n"):
    for clave, lista in {**SANAS, **(corridas or {})}.items():
        if lista is not None:
            (tmp_path / f"corridas_{clave}.json").write_text(json.dumps(lista), encoding="utf-8")
    estado = flujos if flujos is not None else [{"path": f".github/workflows/{f.archivo}", "state": "active"}
                                                for f in vigia.FLUJOS.values()]
    (tmp_path / "flujos.json").write_text(json.dumps(estado), encoding="utf-8")
    (tmp_path / "commit.txt").write_text(commit or (AHORA - timedelta(days=2)).isoformat(), encoding="utf-8")
    if publicado is not None:
        (tmp_path / "publicado.txt").write_text(publicado, encoding="utf-8")
    (tmp_path / "rama.txt").write_text("main\n", encoding="utf-8")
    return tmp_path


def _caducidades(tmp_path, entradas=()):
    ruta = tmp_path / "caducidades.yaml"
    ruta.write_text(yaml.safe_dump({"revisado": "2026-11-28", "caducidades": list(entradas)}), encoding="utf-8")
    return ruta


def _revisar(tmp_path, base=100 * MB, storage=200_000_000, entradas=(), **carpeta):
    (tmp_path / "datos").mkdir(parents=True)
    datos = _carpeta(tmp_path / "datos", **carpeta)
    return vigia.revisar(datos, AHORA, base=lambda: base, storage=lambda: storage,
                         caducidades=_caducidades(tmp_path, entradas))[0]


def _codigos(avisos):
    return sorted((a.codigo, a.urgente) for a in avisos)


# ── Todo en orden ───────────────────────────────────────────────────────────────────────────────────────────────────
def test_con_todo_bien_no_avisa(tmp_path):
    assert _revisar(tmp_path) == []


def test_la_lista_real_de_caducidades_es_valida_y_hoy_no_avisa():
    datos = yaml.safe_load(vigia.CADUCIDADES.read_text(encoding="utf-8"))
    assert datos["caducidades"] and vigia.de_caducidades(datos, date(2026, 11, 28)) == []
    for e in datos["caducidades"]:
        assert e["tipo"] in vigia.ANTELACION and re.fullmatch(vigia.TEXTO_LIBRE, e["nombre"])
        assert re.fullmatch(vigia.TEXTO_LIBRE, e["paso"])


# ── Umbrales: avisa al pasar, calla debajo ─────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("usado,esperado", [(399, []), (400, [False]), (474, [False]), (475, [True]), (520, [True])])
def test_base_avisa_al_80_y_urgente_al_95(tmp_path, usado, esperado):
    avisos = _revisar(tmp_path, base=usado * MB)
    assert [a.urgente for a in avisos if a.codigo == "base"] == esperado


@pytest.mark.parametrize("usado,esperado", [(799, []), (800, [False]), (950, [True])])
def test_storage_avisa_al_80_y_urgente_al_95(tmp_path, usado, esperado):
    avisos = _revisar(tmp_path, storage=usado * 1_000_000)
    assert [a.urgente for a in avisos if a.codigo == "storage"] == esperado


@pytest.mark.parametrize("mayor,esperado", [(79, []), (80, [False]), (96, [True])])
def test_publicado_avisa_por_el_archivo_mas_grande(tmp_path, mayor, esperado):
    avisos = _revisar(tmp_path, publicado=f"12\n{mayor * MB}\n-\n300\n")
    assert [a.urgente for a in avisos if a.codigo == "publicado"] == esperado


@pytest.mark.parametrize("dias,esperado", [(29, []), (30, [False]), (49, [False]), (50, [True])])
def test_dias_sin_commits_en_main(tmp_path, dias, esperado):
    avisos = _revisar(tmp_path, commit=(AHORA - timedelta(days=dias, hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"))
    assert [a.urgente for a in avisos if a.codigo == "commit"] == esperado


@pytest.mark.parametrize("tipo,faltan,esperado", [
    ("soporte", 181, []), ("soporte", 180, [("caduca", False)]), ("soporte", 30, [("caduca", True)]),
    ("clave", 31, []), ("clave", 30, [("caduca", True)]), ("clave", -1, [("caducado", True)]),
])
def test_caducidades_con_su_antelacion(tipo, faltan, esperado):
    hoy = date(2026, 11, 28)
    entrada = {"nombre": "Pieza ficticia", "tipo": tipo, "fecha": hoy + timedelta(days=faltan), "paso": "Haz algo."}
    assert _codigos(vigia.de_caducidades({"caducidades": [entrada]}, hoy)) == esperado


def test_una_fecha_con_hora_no_tumba_el_vigia():
    hoy = date(2026, 11, 28)
    entrada = {"nombre": "Token", "tipo": "clave", "fecha": datetime(2026, 12, 5, 10, 0), "paso": "Genera otro."}
    assert _codigos(vigia.de_caducidades({"caducidades": [entrada]}, hoy)) == [("caduca", True)]


def test_una_caducidad_con_texto_raro_no_sale_y_se_avisa_que_no_se_pudo_comprobar():
    hoy = date(2026, 11, 28)
    malas = [{"nombre": "x", "tipo": "clave", "fecha": hoy, "paso": "Escribe a alguien" + "@" + "ejemplo.com"},
             {"nombre": "x", "tipo": "clave", "fecha": hoy, "paso": "Abre https://sitio"},
             {"nombre": "x", "tipo": "otro", "fecha": hoy, "paso": "Paso."},
             {"nombre": "x", "tipo": "clave", "fecha": "mañana", "paso": "Paso."}]
    assert _codigos(vigia.de_caducidades({"caducidades": malas}, hoy)) == [("no_medido", False)]


# ── Corridas de GitHub ─────────────────────────────────────────────────────────────────────────────────────────────
def test_bodega_en_rojo_avisa_urgente_y_un_solo_aviso(tmp_path):
    avisos = _revisar(tmp_path, corridas={"bodega": [_corrida(2, "failure"), _corrida(30)]})
    assert [(a.codigo, a.urgente, a.valores["flujo"]) for a in avisos] == [("flujo_rojo", True, "bodega")]


def test_un_respaldo_de_la_bodega_que_no_trabajo_no_tapa_el_rojo(tmp_path):
    # La de la mañana publica y termina en AVERÍA; los horarios de respaldo terminan en verde sin trabajar.
    corridas = [_corrida(1, evento="schedule"), _corrida(2, evento="schedule"), _corrida(3, "failure")]
    assert _codigos(_revisar(tmp_path, corridas={"bodega": corridas})) == [("flujo_rojo", True)]
    # «Buscar ahora» (o el Reloj) después del rojo sí trabaja: lo tapa.
    corridas = [_corrida(1), _corrida(3, "failure", evento="schedule")]
    assert _revisar(tmp_path / "b", corridas={"bodega": corridas}) == []
    # Un rojo de hace más de 24 h ya no cuenta si después hubo verdes.
    corridas = [_corrida(2, evento="schedule"), _corrida(25, "failure")]
    assert _revisar(tmp_path / "c", corridas={"bodega": corridas}) == []


def test_bodega_que_no_termina_bien_en_30_horas_avisa_aunque_no_haya_rojo(tmp_path):
    avisos = _revisar(tmp_path, corridas={"bodega": [_corrida(31), _corrida(1, "cancelled"),
                                                     _corrida(0.2, estado="in_progress")]})
    assert _codigos(avisos) == [("flujo_parado", True)]


def _con_duracion(corrida, minutos):
    fin = datetime.fromisoformat(corrida["createdAt"].replace("Z", "+00:00")) + timedelta(minutes=minutos)
    return dict(corrida, startedAt=corrida["createdAt"], updatedAt=fin.strftime("%Y-%m-%dT%H:%M:%SZ"))


def test_una_bodega_verde_que_no_busco_no_tapa_un_dia_sin_busqueda(tmp_path):
    vacias = [_con_duracion(_corrida(h, evento="schedule"), 1) for h in (1, 2, 3)]
    real = _con_duracion(_corrida(31), 95)
    assert _codigos(_revisar(tmp_path, corridas={"bodega": [*vacias, real]})) == [("flujo_parado", True)]
    real = _con_duracion(_corrida(20), 95)
    assert _revisar(tmp_path / "b", corridas={"bodega": [*vacias, real]}) == []
    # Los demás flujos son cortos por naturaleza: una verde corta es buena.
    assert _revisar(tmp_path / "c", corridas={"captura": [_con_duracion(_corrida(1), 1)]}) == []


def test_vigia_yml_pide_las_fechas_con_las_que_se_reconoce_una_bodega_vacia():
    flujo = (Path(__file__).resolve().parent.parent / ".github/workflows/vigia.yml").read_text(encoding="utf-8")
    campos = next(linea for linea in flujo.splitlines() if linea.strip().startswith("campos="))
    assert "startedAt" in campos and "updatedAt" in campos


def test_captura_solo_avisa_con_dos_rojas_seguidas(tmp_path):
    assert _revisar(tmp_path, corridas={"captura": [_corrida(1, "failure"), _corrida(2)]}) == []
    avisos = _revisar(tmp_path / "b", corridas={"captura": [_corrida(1, "failure"), _corrida(2, "timed_out"), _corrida(3)]})
    assert _codigos(avisos) == [("flujo_rojo", False)]


def test_corridas_de_otra_rama_no_cuentan(tmp_path):
    avisos = _revisar(tmp_path, corridas={"reloj": [_corrida(0.5, "failure", rama="prueba")] * 3 + [_corrida(5)]})
    assert _codigos(avisos) == [("flujo_parado", False)]  # en main, el último relevo bueno fue hace 5 h


def test_flujo_desactivado_por_inactividad(tmp_path):
    flujos = [{"path": ".github/workflows/bodega.yml", "state": "disabled_inactivity"},
              {"path": ".github/workflows/reloj.yml", "state": "active"}]
    assert _codigos(_revisar(tmp_path, flujos=flujos)) == [("flujo_desactivado", True)]


def test_lo_que_no_se_pudo_leer_se_avisa_como_no_comprobado(tmp_path):
    def falla():
        raise RuntimeError("[DB_PASSWORD] detalle con postgres://usuario:clave@host")
    datos = _carpeta(tmp_path, corridas={"reloj": None}, publicado=None)
    (datos / "commit.txt").unlink()
    (datos / "flujos.json").write_text("no es json", encoding="utf-8")
    (datos / "salud_bodega.json").write_text("no es json", encoding="utf-8")
    avisos, hoy = vigia.revisar(datos, AHORA, base=falla, storage=falla,
                                caducidades=tmp_path / "no-existe.yaml", memoria_fuentes=tmp_path / "fuentes.json")
    assert sorted(a.valores["que"] for a in avisos) == sorted(vigia.NO_MEDIDO)
    texto = vigia.componer(avisos, hoy)
    assert "postgres" not in texto and "clave" not in texto and "@" not in texto


# ── Supabase simulado ──────────────────────────────────────────────────────────────────────────────────────────────
class ConexionFalsa:
    def __init__(self, tamano):
        self.tamano, self.sql = tamano, []

    def transaction(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql):
        self.sql.append(sql)
        return SimpleNamespace(fetchone=lambda: (self.tamano,))


def test_tamano_de_la_base_en_solo_lectura():
    conn = ConexionFalsa(420 * MB)
    assert vigia.tamano_base(conn) == 420 * MB
    assert conn.sql[0] == "set transaction read only" and "pg_database_size" in conn.sql[-1]


class StorageFalso:
    """Lista del bucket: dos copias semanales de 150 MB y una de instalación de 250 MB."""
    ARBOL = {"semanal/": ["2026-11-22_1", "2026-11-29_2"], "instalacion/": ["2026-11-27_3"]}

    def request(self, metodo, url, json=None, **k):
        prefijo = json["prefix"]
        if prefijo in self.ARBOL:
            lista = [{"name": n, "id": None} for n in self.ARBOL[prefijo]]
        elif prefijo.startswith(("semanal/", "instalacion/")):
            tamano = 150_000_000 if prefijo.startswith("semanal/") else 250_000_000
            lista = [{"name": "parte-000", "id": "x", "metadata": {"size": tamano}},
                     {"name": "manifiesto.json", "id": "x", "metadata": {"size": 0}}]
        else:
            lista = []
        return SimpleNamespace(status_code=200, json=lambda: lista[json["offset"]:])


def test_espacio_de_las_copias_con_storage_simulado():
    almacen = ar.Almacen("https://ficticio.supabase.co", "sb_secret_ficticia", sesion=StorageFalso(), pausa=0)
    usado = vigia.medir_storage(almacen)
    assert usado == 2 * 150_000_000 + 250_000_000
    assert vigia.por_uso("storage", usado, ar.CUOTA_GRATUITA) == []
    assert _codigos(vigia.por_uso("storage", usado + 300_000_000, ar.CUOTA_GRATUITA)) == [("storage", False)]


# ── Texto: lista blanca ────────────────────────────────────────────────────────────────────────────────────────────
def _todos():
    return ([vigia.Aviso("flujo_rojo", True, flujo=c) for c in vigia.FLUJOS]
            + [vigia.Aviso("flujo_parado", False, flujo=c, n=6) for c in vigia.FLUJOS]
            + [vigia.Aviso("flujo_desactivado", True, flujo=c) for c in vigia.FLUJOS]
            + [vigia.Aviso(c, False, pct=83) for c in ("base", "storage", "publicado")]
            + [vigia.Aviso("commit", False, dias=31)]
            + [vigia.Aviso("caduca", False, nombre="Python 3.12", fecha="2028-10-31", dias=170, paso="Pide algo.")]
            + [vigia.Aviso("caducado", True, nombre="Token", fecha="2027-11-27", paso="Genera otro.")]
            + [vigia.Aviso("no_medido", que=q) for q in vigia.NO_MEDIDO]
            + [vigia.Aviso(c, True, pct=96) for c in ("base_pro", "storage_pro")]          # P-18.6
            + [vigia.Aviso("fuente_cero", fuente="Torre", n=3)]
            + [vigia.Aviso("reactivar_fallo", True, flujo=c) for c in vigia.FLUJOS]          # P-18.8
            + [vigia.Aviso("linkedin_ritmo")]                                                # P-20.6
            + [vigia.Aviso("posts_fallidos", dias=2)])                                       # P-24.8


def test_cada_plantilla_encaja_en_la_lista_blanca_y_da_un_solo_paso():
    texto = vigia.componer(_todos(), date(2026, 11, 28))
    lineas = texto.splitlines()
    assert vigia.GENERICO not in lineas
    assert lineas[0] == f"Adaptia · Vigía 2026-11-28: {len(_todos())} avisos."
    assert all(l.count(" Paso: ") == 1 for l in lineas[1:])
    assert lineas[1].startswith("URGENTE")  # los urgentes primero


@pytest.mark.parametrize("aviso", [
    vigia.Aviso("flujo_rojo", flujo="Cliente Real S.A."),           # un nombre que no es de FLUJOS
    vigia.Aviso("base", pct="83 % — Bogotá"),                        # un valor que no es cifra
    vigia.Aviso("base", pct=83, cliente="Ana"),                      # un campo que no existe
    vigia.Aviso("caduca", nombre="x" + "@" + "y.com", fecha="2027-01-01", dias=3, paso="p"),
    vigia.Aviso("caduca", nombre="ok", fecha="pronto", dias=3, paso="p"),
    vigia.Aviso("no_medido", que="el error: HTTP 400 en /rest/v1/clientes"),
    vigia.Aviso("desconocido"),
    vigia.Aviso("fuente_cero", fuente="Ana Pérez", n=3),                # no es un texto escrito en el código
    vigia.Aviso("fuente_cero", fuente="Torre", n="3"),
    vigia.Aviso("caduca", nombre="ok", fecha="2027-01-01", dias=3, paso="p", fuente="Torre"),
])
def test_nada_fuera_de_la_lista_blanca_sale(aviso):
    texto = vigia.componer([aviso], date(2026, 11, 28))
    assert texto.splitlines()[1] == vigia.GENERICO


def test_texto_seguro_cambia_cualquier_linea_no_prevista():
    assert vigia.texto_seguro(["AVISO: La base de Supabase ocupa el 83 % de sus 500 MB. Paso: llama a Ana"]) == [vigia.GENERICO]


# ── Aviso en GitHub: un solo issue (API simulada) ──────────────────────────────────────────────────────────────────
class GitHubFalso:
    """Imita las rutas de la API de issues que usa el Vigía. `fallar` = estado HTTP que devuelve todo."""

    def __init__(self, fallar=None):
        self.issues, self.comentarios, self.etiquetas, self.llamadas, self.fallar = {}, [], set(), [], fallar

    def request(self, metodo, url, headers=None, json=None, params=None, timeout=None):
        ruta = url.split("/repos/dueno/repo", 1)[1]
        self.llamadas.append((metodo, ruta, dict(headers or {})))
        if self.fallar:
            return self._r(self.fallar)
        if metodo == "GET" and ruta == "/issues":
            abiertos = [{"number": n, **i} for n, i in sorted(self.issues.items())
                        if i["state"] == "open" and params["labels"] in i["labels"]]
            return self._r(200, abiertos + [{"number": 99, "title": vigia.TITULO, "pull_request": {}}])
        if metodo == "POST" and ruta == "/labels":
            if json["name"] in self.etiquetas:
                return self._r(422, {})
            self.etiquetas.add(json["name"])
            return self._r(201, {})
        if metodo == "POST" and ruta == "/issues":
            numero = len(self.issues) + 1
            self.issues[numero] = {"title": json["title"], "body": json["body"], "labels": json["labels"],
                                   "state": "open"}
            return self._r(201, {"number": numero})
        if metodo == "POST" and ruta.endswith("/comments"):
            self.comentarios.append((int(ruta.split("/")[2]), json["body"]))
            return self._r(201, {})
        if metodo == "PATCH":
            self.issues[int(ruta.split("/")[2])]["state"] = json["state"]
            return self._r(200, {})
        return self._r(404, {})

    @staticmethod
    def _r(estado, datos=None):
        return SimpleNamespace(status_code=estado, json=lambda: datos)


TOKEN = "token-ficticio-que-no-debe-salir"


@pytest.fixture
def entorno(monkeypatch):
    monkeypatch.setenv("GH_REPO", "dueno/repo")
    monkeypatch.setenv("GH_TOKEN", TOKEN)
    monkeypatch.setenv("AVISO_GITHUB_USUARIO", "persona-de-soporte")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)


def test_mencion_solo_con_un_usuario_valido(capsys):
    assert vigia.mencion("persona-de-soporte") == vigia.mencion("@persona-de-soporte") == "@persona-de-soporte"
    for malo in ("", None, "-guion", "a--b", "x" * 40, "a@b"):
        assert vigia.mencion(malo) == ""
    assert "AVISO_GITHUB_USUARIO" in capsys.readouterr().err


def test_mencion_varios_usuarios(capsys):
    assert vigia.mencion("uno, @dos tres,uno") == "@uno, @dos, @tres"
    assert capsys.readouterr().err == ""
    assert vigia.mencion("uno, a--b") == "@uno"
    err = capsys.readouterr().err
    assert "AVISO_GITHUB_USUARIO" in err and "a--b" not in err
    assert vigia.mencion(" , ") == ""
    assert "AVISO_GITHUB_USUARIO" in capsys.readouterr().err


def test_abre_comenta_solo_lo_nuevo_y_cierra_al_volver_a_verde(tmp_path, entorno, capsys):
    api, firma = GitHubFalso(), tmp_path / "firma.txt"
    cad = _caducidades(tmp_path)
    vueltas = iter(range(100))

    def correr(base, corridas=None):
        carpeta = tmp_path / f"d{next(vueltas)}"
        carpeta.mkdir()
        vigia.main(["--datos", str(_carpeta(carpeta, corridas=corridas)), "--firma", str(firma)], ahora=AHORA,
                   sesion=api, base=lambda: base, storage=lambda: 10, caducidades=cad)

    firma.write_text("", encoding="utf-8")                        # ayer todo en orden
    correr(100 * MB)
    assert api.issues == {} and api.comentarios == []             # en orden y sin issue: nada
    correr(420 * MB)                                              # aviso (no urgente): abre el issue SIN mención
    issue = api.issues[1]
    assert issue["title"] == "Atención: Adaptia" and issue["labels"] == ["vigia"] and issue["state"] == "open"
    assert "La base de Supabase ocupa el 84 %" in issue["body"] and "@" not in issue["body"]  # P-24.2
    correr(430 * MB)                                              # mismo aviso, otra cifra: no comenta
    assert api.comentarios == []
    correr(430 * MB, corridas={"bodega": [_corrida(2, "failure")]})  # entra un URGENTE: comenta con la mención
    assert len(api.issues) == 1 and api.comentarios[-1][0] == 1 and "Bodega nocturna" in api.comentarios[-1][1]
    assert api.comentarios[-1][1].endswith("Para @persona-de-soporte.")
    correr(430 * MB)                                              # P-24.2: solo desapareció uno: no comenta
    assert len(api.comentarios) == 1
    correr(100 * MB)                                              # P-24.2: todo en orden: cierra SIN comentario
    assert api.issues[1]["state"] == "closed" and len(api.comentarios) == 1
    correr(420 * MB)                                              # vuelve a fallar: issue nuevo
    assert len(api.issues) == 2 and api.issues[2]["state"] == "open"
    assert TOKEN not in capsys.readouterr().err
    assert all(h["Authorization"] == f"Bearer {TOKEN}" for _, _, h in api.llamadas)


def test_sin_firma_anterior_y_con_issue_abierto_comenta_por_si_acaso():
    api = GitHubFalso()
    github = vigia.GitHub("dueno/repo", TOKEN, api)
    assert vigia.avisar(github, "x", True, True, "@a") == "abierto"
    assert vigia.avisar(github, "x", True, True, "@a") == "comentado"
    assert vigia.avisar(github, "x", True, False, "@a") == "nada"
    assert vigia.avisar(github, "y", False, True) == "cerrado"
    assert vigia.avisar(github, "y", False, True) == "nada"
    assert api.etiquetas == {"vigia"} and len(api.comentarios) == 1      # P-24.2: el cierre no comenta
    assert "@a" not in api.comentarios[0][1] and "@a" not in api.issues[1]["body"]  # sin urgentes, sin mención


# ── P-24.2 (Oscar, 24 dic): la mención solo con URGENTES; sin comentar lo que desaparece ni «todo en orden» ─────────
def test_issue_sin_urgentes_se_abre_sin_mencion_y_con_urgente_con_mencion():
    api = GitHubFalso()
    github = vigia.GitHub("dueno/repo", TOKEN, api)
    assert vigia.avisar(github, "x", True, True, "@a") == "abierto"
    assert "@a" not in api.issues[1]["body"]
    vigia.avisar(github, "y", False, True)
    assert vigia.avisar(github, "z", True, True, "@a", urgente=True) == "abierto"
    assert api.issues[2]["body"].endswith("Para @a.")


def test_comenta_con_mencion_solo_si_entra_un_urgente():
    api = GitHubFalso()
    github = vigia.GitHub("dueno/repo", TOKEN, api)
    vigia.avisar(github, "x", True, True, "@a")
    assert vigia.avisar(github, "x2", True, True, "@a", urgente=True) == "comentado"   # el urgente ya estaba
    assert "@a" not in api.comentarios[-1][1]
    assert vigia.avisar(github, "x3", True, True, "@a", urgente=True, urgente_nuevo=True) == "comentado"
    assert api.comentarios[-1][1].endswith("Para @a.")


def test_todo_en_orden_cierra_sin_comentario():
    api = GitHubFalso()
    github = vigia.GitHub("dueno/repo", TOKEN, api)
    vigia.avisar(github, "x", True, True, "@a", urgente=True)
    assert vigia.avisar(github, "Adaptia · Vigía 2026-11-29: todo en orden.", False, True) == "cerrado"
    assert api.issues[1]["state"] == "closed" and api.comentarios == []


def test_si_solo_desaparece_un_aviso_no_hay_comentario():
    base, rojo = vigia.Aviso("base", pct=83), vigia.Aviso("flujo_rojo", True, flujo="bodega")
    anterior = vigia.firma([base, rojo])
    assert vigia.nuevos_avisos(anterior, [base]) == []                   # desapareció el rojo: nada nuevo
    assert vigia.nuevos_avisos(anterior, [vigia.Aviso("base", pct=90), rojo]) == []  # otra cifra: el mismo
    assert vigia.nuevos_avisos(vigia.firma([base]), [base, rojo]) == [rojo]
    assert vigia.nuevos_avisos(None, [base]) == [base]                    # sin firma anterior: todo es nuevo
    assert vigia.nuevos_avisos("", [base]) == [base]
    # La firma vieja (un solo sha256 de todos) de un único aviso es la misma huella: no se reenvía al actualizar.
    assert vigia.firma([base]) == vigia.firma([vigia.Aviso("base", pct=99)]) and " " not in vigia.firma([base])


def test_main_no_comenta_cuando_solo_desaparece_un_aviso(tmp_path, entorno):
    api, firma = GitHubFalso(), tmp_path / "firma.txt"
    cad = _caducidades(tmp_path)

    def correr(nombre, base, corridas=None):
        carpeta = tmp_path / nombre
        carpeta.mkdir()
        vigia.main(["--datos", str(_carpeta(carpeta, corridas=corridas)), "--firma", str(firma)], ahora=AHORA,
                   sesion=api, base=lambda: base, storage=lambda: 10, caducidades=cad)

    correr("a", 420 * MB, corridas={"bodega": [_corrida(2, "failure")]})   # urgente + aviso: abre con la mención
    assert api.issues[1]["body"].endswith("Para @persona-de-soporte.")
    correr("b", 420 * MB)                                                 # se fue el urgente: sin comentario
    assert api.comentarios == [] and api.issues[1]["state"] == "open"


def test_sin_usuario_abre_el_issue_sin_mencion_y_lo_dice(tmp_path, entorno, monkeypatch, capsys):
    monkeypatch.delenv("AVISO_GITHUB_USUARIO")
    api = GitHubFalso()
    datos = _carpeta(tmp_path, corridas={"bodega": [_corrida(2, "failure")]})
    vigia.main(["--datos", str(datos)], ahora=AHORA, sesion=api, base=lambda: MB, storage=lambda: 10,
               caducidades=_caducidades(tmp_path))
    assert "@" not in api.issues[1]["body"] and "Buscar ahora" in api.issues[1]["body"]
    assert "AVISO_GITHUB_USUARIO" in capsys.readouterr().err


def test_si_github_falla_la_corrida_queda_en_rojo_sin_el_token_y_sin_guardar_la_firma(tmp_path, entorno, capsys):
    firma = tmp_path / "firma.txt"
    firma.write_text("", encoding="utf-8")
    datos = _carpeta(tmp_path, corridas={"bodega": [_corrida(2, "failure")]})
    with pytest.raises(SystemExit) as salida:
        vigia.main(["--datos", str(datos), "--firma", str(firma)], ahora=AHORA, sesion=GitHubFalso(fallar=403),
                   base=lambda: MB, storage=lambda: 10, caducidades=_caducidades(tmp_path))
    assert salida.value.code == 1
    err = capsys.readouterr().err
    assert "HTTP 403" in err and TOKEN not in err and firma.read_text(encoding="utf-8") == ""


def test_el_cuerpo_del_issue_solo_lleva_lineas_de_la_lista_blanca():
    texto = vigia.componer(_todos(), date(2026, 11, 28))
    parrafos = vigia.cuerpo(texto, "@persona").split("\n\n")
    assert parrafos[-1] == "Para @persona."
    assert all(any(p.fullmatch(t) for p in vigia.PATRONES) for t in parrafos[:-1])


# ── Qué hacer: cada aviso enlaza su sección de docs/SI_ALGO_FALLA.md (P-18.3) ─────────────────────────────────────
GUIA = (RAIZ / vigia.GUIA).read_text(encoding="utf-8")
ANCLAS_GUIA = set(re.findall(r'<a id="([a-z0-9-]+)"></a>', GUIA))


def _reales():
    """Un aviso de cada tipo posible, con las entradas reales de datos/caducidades.yaml."""
    datos = yaml.safe_load((RAIZ / "datos" / "caducidades.yaml").read_text(encoding="utf-8"))
    return ([a for a in _todos() if a.codigo not in ("caduca", "caducado")]
            + [vigia.Aviso("caduca", nombre=e["nombre"], fecha="2027-01-01", dias=3, paso=e["paso"])
               for e in datos["caducidades"]]
            + [vigia.Aviso("caducado", True, nombre=e["nombre"], fecha="2026-01-01", paso=e["paso"])
               for e in datos["caducidades"]])


def test_cada_aviso_termina_con_su_seccion_de_la_guia_y_la_seccion_existe():
    lineas = vigia.componer(_reales(), date(2026, 11, 28)).splitlines()[1:]
    assert vigia.GENERICO not in lineas
    for linea in lineas:
        ancla = re.fullmatch(r".* Qué hacer: docs/SI_ALGO_FALLA\.md#([a-z0-9-]+)", linea).group(1)
        assert ancla in ANCLAS_GUIA, ancla


def test_la_guia_tiene_las_secciones_generales_y_sus_enlaces_internos_existen():
    assert {vigia.OTRO_AVISO, "version-anterior", "llamar-desarrollador", "calendario", "sin-aviso",
            "nunca"} <= ANCLAS_GUIA
    assert vigia.GENERICO.endswith(f"#{vigia.OTRO_AVISO}") and vigia.texto_seguro([vigia.GENERICO]) == [vigia.GENERICO]
    assert set(re.findall(r"\]\(#([a-z0-9-]+)\)", GUIA)) <= ANCLAS_GUIA


def test_un_codigo_sin_ancla_enlaza_la_seccion_general():
    assert vigia.ancla(vigia.Aviso("plantilla_nueva")) == vigia.OTRO_AVISO
    assert vigia.ancla(vigia.Aviso("flujo_rojo", flujo="bodega")) == "rojo-bodega"
    assert vigia._clave("Débian 12 (bookworm) del panel") == "debian-12-bookworm-del-panel"
    assert vigia._clave("«→()»") == "otra" and "caduca-otra" in ANCLAS_GUIA


def test_un_ancla_inventada_no_pasa_la_lista_blanca():
    buena = vigia.linea(vigia.Aviso("base", pct=83))
    for mala in (buena.replace("#base", "#base-x"), buena.replace("#base", "#BASE"),
                 buena.replace("docs/SI_ALGO_FALLA.md#base", "https://ejemplo.com")):
        assert vigia.texto_seguro([mala]) == [vigia.GENERICO]


def test_el_cuerpo_del_issue_enlaza_la_guia_arriba_y_cada_seccion():
    texto = vigia.componer(_reales(), date(2026, 11, 28))
    url = "https://github.com/dueno/repo/blob/main/docs/SI_ALGO_FALLA.md"
    parrafos = vigia.cuerpo(texto, "@persona", "dueno/repo").split("\n\n")
    assert parrafos[0] == f"Qué hacer con cada aviso, en español sencillo: [docs/SI_ALGO_FALLA.md]({url})."
    assert parrafos[1] == vigia.AYUDA_CLAUDE and "Claude" in parrafos[1]
    assert parrafos[-1] == "Para @persona."
    for p in parrafos[3:-1]:
        assert f"]({url}#" in p
        sin_enlace = re.sub(r"\[(docs/SI_ALGO_FALLA\.md#[a-z0-9-]+)\]\([^)]*\)", r"\1", p)
        assert any(patron.fullmatch(sin_enlace) for patron in vigia.PATRONES)
    assert vigia.cuerpo(texto, "", "no es un repo") == vigia.cuerpo(texto)  # repo inválido: sin enlaces


def test_el_issue_real_lleva_la_guia_y_el_cierre_no(tmp_path, entorno):
    api = GitHubFalso()
    github = vigia.GitHub("dueno/repo", TOKEN, api)
    vigia.avisar(github, vigia.componer([vigia.Aviso("base", pct=83)], date(2026, 11, 28)), True, True, "@a")
    assert api.issues[1]["body"].startswith("Qué hacer con cada aviso")
    vigia.avisar(github, "Adaptia · Vigía 2026-11-29: todo en orden.", False, True)
    assert api.comentarios == [] and api.issues[1]["state"] == "closed"  # P-24.2: cierra sin comentario


# ── El Reloj lo pide una vez al día ────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("hora,vigias,esperado", [
    (15, [], False),                                         # 10:00 de Bogotá: aún no
    (16, [], True),                                          # 11:00, hoy no corrió
    (16, [_corrida(1)], False),                              # ya corrió hoy
    (16, [_corrida(0.1, estado="queued")], False),           # en marcha
    (16, [_corrida(1, "cancelled")], True),                  # GitHub lo canceló: se vuelve a pedir
    (16, [_corrida(1, "cancelled")] * 3, False),             # pero no más de 3 veces
    (16, [{**_corrida(1, "cancelled"), "empezo": True}], False),  # cortada a medias: ya corrió
    (16, [_corrida(1, rama="otra")], True),                  # una prueba en otra rama no cuenta
    (16, [_corrida(20)], True),                              # el de ayer no cuenta
    (16, None, False),                                       # sin lista: nada a ciegas
])
def test_toca_vigia(hora, vigias, esperado):
    ahora = AHORA.replace(hour=hora, minute=0)
    assert arranque.toca_vigia(vigias, "main", ahora)[0] is esperado


def test_linea_de_comandos_del_reloj_para_el_vigia(tmp_path, capsys):
    (tmp_path / "v.json").write_text("[]", encoding="utf-8")
    arranque.main(["--avisos", str(tmp_path / "v.json"), "--rama", "main"], ahora=AHORA)
    assert capsys.readouterr().out == "avisos=true\natrasado=true\n"   # nunca corrió
    arranque.main(["--avisos", str(tmp_path / "no.json"), "--rama", "main"], ahora=AHORA)
    assert capsys.readouterr().out == "avisos=false\natrasado=true\n"  # no se sabe: no se pide a ciegas


# ── Flujos ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _flujo(nombre):
    return yaml.safe_load((RAIZ / ".github/workflows" / nombre).read_text(encoding="utf-8"))


def test_el_flujo_del_vigia_solo_lee_y_no_pega_valores_en_los_guiones():
    flujo = _flujo("vigia.yml")
    # P-18.8: `actions: write` solo para reactivar un flujo que GitHub apagó por inactividad («Enable a workflow»)
    assert flujo["permissions"] == {"actions": "write", "contents": "read", "issues": "write"}
    assert flujo[True]["schedule"] and "workflow_dispatch" in flujo[True]
    trabajo = flujo["jobs"]["vigia"]
    assert trabajo["if"] == "github.ref == 'refs/heads/main'" and trabajo["timeout-minutes"] <= 15
    pasos = {p.get("name"): p for p in trabajo["steps"]}
    reunir = pasos["Reunir el estado de GitHub"]["run"]
    for clave, f in vigia.FLUJOS.items():
        assert f"{clave}:{f.archivo}" in reunir
    assert "awk '{print $4}'" in reunir  # de `publicado` solo los tamaños, sin nombres de archivo
    revisar = pasos["Revisar y avisar"]
    assert revisar["env"]["AVISO_GITHUB_USUARIO"] == "${{ vars.AVISO_GITHUB_USUARIO }}"
    assert "secrets." not in json.dumps(revisar["env"]).replace("secrets.SUPABASE", "")  # solo las de Supabase
    assert "pip install --require-hashes" in json.dumps(trabajo)
    for paso in trabajo["steps"]:
        assert "${{" not in paso.get("run", "")


def test_el_reloj_pide_el_vigia_al_final_sin_cortar_la_cadena():
    trabajo = _flujo("reloj.yml")["jobs"]["relevo"]
    orden = [p.get("name") for p in trabajo["steps"]]
    paso = trabajo["steps"][orden.index("Pedir el Vigía de avisos")]
    assert orden.index("Pedir el siguiente relevo") < orden.index("Pedir el Vigía de avisos")
    assert paso["continue-on-error"] is True and paso["if"] == "steps.decidir.outputs.actuar == 'true'"
    assert "--avisos" in paso["run"] and "gh workflow run vigia.yml" in paso["run"] and "${{" not in paso["run"]


# ── P-18.6: límites según el plan de Supabase ──────────────────────────────────────────────────────────────────────
GB = 1024 * MB


@pytest.mark.parametrize("plan,esperado", [
    ("", ("base", 500 * MB, "storage", ar.CUOTA_GRATUITA)),
    ("free", ("base", 500 * MB, "storage", ar.CUOTA_GRATUITA)),
    ("PRO ", ("base_pro", 8 * GB, "storage_pro", 100 * 1000 ** 3)),
    ("enterprise", ("base", 500 * MB, "storage", ar.CUOTA_GRATUITA)),   # desconocido: los límites más bajos
])
def test_limites_segun_el_plan(plan, esperado, capsys):
    assert vigia.limites(plan) == esperado
    assert ("SUPABASE_PLAN" in capsys.readouterr().err) is (plan == "enterprise")


@pytest.mark.parametrize("plan,usado,esperado", [
    ("free", 420 * MB, [("base", False)]),
    ("pro", 420 * MB, []),                       # en Pro, 420 MB no es nada
    ("pro", int(6.5 * GB), [("base_pro", False)]),
    ("pro", int(7.7 * GB), [("base_pro", True)]),
])
def test_la_base_avisa_contra_el_limite_de_su_plan(tmp_path, plan, usado, esperado):
    (tmp_path / "datos").mkdir()
    avisos = vigia.revisar(_carpeta(tmp_path / "datos"), AHORA, base=lambda: usado, storage=lambda: 10,
                           caducidades=_caducidades(tmp_path), entorno={"SUPABASE_PLAN": plan})[0]
    assert _codigos(avisos) == esperado


def test_las_copias_avisan_contra_el_storage_del_plan_pro(tmp_path):
    (tmp_path / "datos").mkdir()
    avisos = vigia.revisar(_carpeta(tmp_path / "datos"), AHORA, base=lambda: MB, storage=lambda: 85 * 1000 ** 3,
                           caducidades=_caducidades(tmp_path), entorno={"SUPABASE_PLAN": "pro"})[0]
    assert _codigos(avisos) == [("storage_pro", False)]


def test_los_textos_dicen_el_limite_real_y_que_pro_cobra():
    libre = vigia.linea(vigia.Aviso("base", pct=83))
    pro = vigia.linea(vigia.Aviso("base_pro", pct=83))
    copias = vigia.linea(vigia.Aviso("storage_pro", pct=83))
    assert "500 MB" in libre and "8 GB" in pro and "100 GB" in copias
    assert "empieza a cobrar" in pro and "empieza a cobrar" in copias and "cobrar" not in libre
    assert pro.endswith("#base-pro") and copias.endswith("#storage-pro")
    assert vigia.texto_seguro([libre, pro, copias]) == [libre, pro, copias]


def test_el_inventario_usa_el_limite_del_plan(monkeypatch):
    from buscador import inventario
    filas = {"tablas": [], "tamano": [(400 * MB,)], "permisos_publicos": [], "funciones": [],
             "indices_duplicados": [], "foraneas_sin_indice": [], "indices_sin_uso": [], "vistas": []}
    monkeypatch.delenv("SUPABASE_PLAN", raising=False)
    libre = inventario.informe(filas)
    assert (libre["plan_supabase"], libre["limite_plan_mb"], libre["uso_del_limite"]) == ("free", 500, "80 %")
    monkeypatch.setenv("SUPABASE_PLAN", "pro")
    pro = inventario.informe(filas)
    assert (pro["plan_supabase"], pro["limite_plan_mb"], pro["uso_del_limite"]) == ("pro", 8192, "5 %")


# ── P-18.6: caducidades nuevas y la condición de la clave antigua ──────────────────────────────────────────────────
def test_condicion_de_la_clave_antigua_sin_mirar_su_valor():
    assert vigia.condiciones({"SUPABASE_SECRET_KEY": "sb_secret_ficticia"}) == {"clave_supabase_antigua": False}
    assert vigia.condiciones({"SUPABASE_SECRET_KEY": "eyJficticia"}) == {"clave_supabase_antigua": True}
    assert vigia.condiciones({}) == {"clave_supabase_antigua": None}   # no se sabe: cuenta


def test_la_clave_antigua_solo_avisa_si_se_usa_la_antigua():
    datos = {"caducidades": [{"nombre": "Clave antigua", "tipo": "clave", "fecha": "2027-01-01", "paso": "Cámbiala.",
                              "si": "clave_supabase_antigua"}]}
    hoy = date(2026, 12, 10)
    assert vigia.de_caducidades(datos, hoy, {"clave_supabase_antigua": False}) == []
    for valor in (True, None):
        assert _codigos(vigia.de_caducidades(datos, hoy, {"clave_supabase_antigua": valor})) == [("caduca", True)]
    datos["caducidades"][0]["si"] = "otra_cosa"                        # una condición inventada no se usa
    assert [a.valores.get("que") for a in vigia.de_caducidades(datos, hoy)] == ["caducidades"]


def test_las_caducidades_nuevas_estan_en_la_lista_real():
    datos = yaml.safe_load(vigia.CADUCIDADES.read_text(encoding="utf-8"))
    por_nombre = {e["nombre"]: e for e in datos["caducidades"]}
    antigua = next(e for n, e in por_nombre.items() if "service_role" in n)
    assert antigua["si"] == "clave_supabase_antigua" and antigua["tipo"] == "clave"
    token = next(e for n, e in por_nombre.items() if "GITHUB_ACCIONES_TOKEN" in n)
    # La fecha se cambia al renovar la llave: solo se comprueba que no sea anterior a la del traspaso.
    assert str(token["fecha"]) >= "2027-12-01" and token["tipo"] == "clave"
    # Con una sb_secret_ la clave antigua no avisa; el token avisa 30 días antes de su fecha.
    sin_antigua = {"clave_supabase_antigua": False}
    assert vigia.de_caducidades(datos, date(2026, 12, 2), sin_antigua) == []
    assert token["nombre"] not in [a.valores["nombre"] for a in vigia.de_caducidades(datos, date(2027, 10, 30))]
    assert token["nombre"] in [a.valores["nombre"] for a in vigia.de_caducidades(datos, date(2027, 11, 5), sin_antigua)]


# ── P-18.6: fuente en cero ─────────────────────────────────────────────────────────────────────────────────────────
def _salud(ejecucion, fuentes, **extra):
    return {"ejecucion_id": str(ejecucion), "modo": "diario", "consulta": "", "resultado": "CORTA",
            "fuentes": fuentes, **extra}


def test_una_fuente_en_cero_tres_busquedas_seguidas_avisa():
    memoria = None
    for i in (1, 2):
        avisos, memoria = vigia.de_fuentes(_salud(i, {"Torre": {"avisos": 0}, "Indeed": {"avisos": 900}}), memoria)
        assert avisos == []
    avisos, memoria = vigia.de_fuentes(_salud(3, {"Torre": {"avisos": 0}, "Indeed": {"avisos": 900}}), memoria)
    assert [(a.codigo, a.valores) for a in avisos] == [("fuente_cero", {"fuente": "Torre", "n": 3})]
    assert memoria == {"ejecucion": "3", "fecha": "", "ceros": {"Torre": 3}, "errores": {}}
    linea = vigia.linea(avisos[0])
    assert linea.startswith("AVISO: La fuente «Torre» no trajo ninguna vacante en las últimas 3 búsquedas")
    assert linea.endswith("#fuente-en-cero") and vigia.texto_seguro([linea]) == [linea]


def test_la_misma_busqueda_no_se_cuenta_dos_veces():
    memoria = {"ejecucion": "7", "ceros": {"Torre": 2}}         # memoria de P-18.6 (sin «fecha» ni «errores»)
    avisos, nueva = vigia.de_fuentes(_salud(7, {"Torre": {"avisos": 0}}), memoria)
    assert avisos == [] and nueva == dict(memoria, fecha="", errores={})


@pytest.mark.parametrize("stats,esperado", [
    ({"avisos": 5}, {}),                                   # trajo vacantes: vuelve a cero
    ({"avisos": 0}, {"Torre": 3}),
    ({"avisos": 0, "error": "Timeout"}, {"Torre": 2}),     # con error: no es «en cero sin error», no cambia
    ({"error": "Timeout", "segundos": 3}, {"Torre": 2}),   # P-21.33: el error sin `avisos` tampoco la olvida
    ({"avisos": 0, "omitida": "sin cargos"}, {"Torre": 2}),
    ({"avisos": 0, "busquedas": 0}, {"Torre": 2}),         # no buscó nada
    ({"avisos": 0, "bloqueada": True}, {"Torre": 2}),      # el portal la bloqueó: es un error
    ({"avisos": 0, "busquedas": 5, "fallidas": 5}, {"Torre": 2}),  # fallaron todas sus búsquedas
    ({"avisos": 0, "busquedas": 5, "fallidas": 1}, {"Torre": 3}),
    ({"busquedas": 4}, {}),                                # no informa avisos: no se vigila y se olvida
])
def test_que_cuenta_como_cero(stats, esperado):
    _, memoria = vigia.de_fuentes(_salud(9, {"Torre": stats}), {"ejecucion": "8", "ceros": {"Torre": 2}})
    assert memoria["ceros"] == esperado


@pytest.mark.parametrize("extra", [{"resultado": "AVERÍA"}, {"modo": "incremental"}, {"consulta": "(privada)"},
                                   {"ejecucion_id": ""}, {"ejecucion_id": "abc"}])
def test_solo_cuentan_las_busquedas_completas_que_no_se_averiaron(extra):
    memoria = {"ejecucion": "8", "fecha": "", "ceros": {"Torre": 2}, "errores": {}}
    avisos, nueva = vigia.de_fuentes(_salud(9, {"Torre": {"avisos": 0}}, **extra), memoria)
    assert avisos == [] and nueva == memoria


def test_buscar_ahora_para_quien_falta_no_cuenta_como_busqueda_completa():
    from buscador import bodega
    assert bodega.MOTIVO_FALTANTES.startswith(vigia.MOTIVO_FALTANTES)
    memoria = {"ejecucion": "8", "fecha": "", "ceros": {"Torre": 2}, "errores": {}}
    fuentes = {"Torre": {"avisos": 0}, "Portales de empresas": {"omitida": bodega.MOTIVO_FALTANTES}}
    avisos, nueva = vigia.de_fuentes(_salud(9, fuentes), memoria)
    assert avisos == [] and nueva == memoria


def test_una_fuente_con_un_nombre_que_no_esta_en_el_codigo_no_se_vigila():
    memoria = {"ejecucion": "1", "ceros": {"Ana Pérez": 5, "Torre": 1}}
    avisos, nueva = vigia.de_fuentes(_salud(2, {"Ana Pérez": {"avisos": 0}, "Torre": {"avisos": 0}}), memoria)
    assert avisos == [] and nueva["ceros"] == {"Torre": 2}
    assert "Torre" in vigia.fuentes_fijas() and "Portales de empresas" in vigia.fuentes_fijas()


def test_el_reporte_real_de_publicado_no_tiene_fuentes_en_cero_con_su_forma_actual():
    """La forma del reporte público (estado_privado.fuentes_publicas): LinkedIn (Apify) sin crédito sale con avisos 0
    y `omitida`, y no debe contar."""
    fuentes = {"LinkedIn (Apify)": {"busquedas": 0, "avisos": 0, "omitida": "presupuesto agotado"},
               "Torre": {"avisos": 27}, "Open Seat": {"nuevos": 0}}
    memoria = None
    for i in range(1, 6):
        avisos, memoria = vigia.de_fuentes(_salud(i, fuentes), memoria)
    assert avisos == [] and memoria["ceros"] == {}


# ── P-24.2: LinkedIn bajo el ritmo viejo, contado en la memoria de fuentes ──
def test_revisar_cuenta_linkedin_bajo_en_la_memoria(tmp_path):
    memoria = tmp_path / "fuentes.json"
    codigos = []
    for i in (1, 2, 3):
        carpeta = tmp_path / f"d{i}"
        carpeta.mkdir()
        _carpeta(carpeta)
        salud = {"modo": "diario", "ejecucion_id": str(i), "fecha": f"2026-12-{i:02d}",
                 "fuentes": {"LinkedIn": {"avisos": 200, "bloqueos_duros": 0}}}
        (carpeta / "salud_bodega.json").write_text(json.dumps(salud), encoding="utf-8")
        avisos = vigia.revisar(carpeta, AHORA, base=lambda: MB, storage=lambda: 10,
                               caducidades=_caducidades(tmp_path), memoria_fuentes=memoria)[0]
        codigos.append([a.codigo for a in avisos])
    assert codigos == [[], [], ["linkedin_bajo"]]
    assert json.loads(memoria.read_text(encoding="utf-8"))["linkedin_bajos"] == 3


# ── P-24.2: una fuente apagada se olvida; los bloqueos anotados cuentan como «bloqueada» ────────────────────────────
def test_una_fuente_apagada_se_olvida_y_su_aviso_se_cierra():
    from buscador import bodega
    assert f'{{"omitida": "{vigia.APAGADA}"}}' in Path(bodega.__file__).read_text(encoding="utf-8")
    memoria = {"ejecucion": "8", "fecha": "", "ceros": {"Jobgether": 5}, "errores": {"Jobgether": 3}}
    avisos, _ = vigia.de_fuentes(_salud(8, {"Jobgether": {"avisos": 0}}), memoria)   # ayer: avisaba
    assert [a.codigo for a in avisos] == ["fuente_error"]
    avisos, nueva = vigia.de_fuentes(_salud(9, {"Jobgether": {"omitida": vigia.APAGADA}}), memoria)
    assert avisos == [] and nueva["ceros"] == {} and nueva["errores"] == {}


@pytest.mark.parametrize("motivo", ["presupuesto agotado", "sin cargos"])
def test_una_fuente_sin_credito_no_se_olvida(motivo):
    memoria = {"ejecucion": "8", "fecha": "", "ceros": {"LinkedIn (Apify)": 3}, "errores": {}}
    avisos, nueva = vigia.de_fuentes(_salud(9, {"LinkedIn (Apify)": {"avisos": 0, "omitida": motivo}}), memoria)
    assert nueva["ceros"] == {"LinkedIn (Apify)": 3}
    assert [(a.codigo, a.valores["fuente"]) for a in avisos] == [("fuente_cero", "LinkedIn (Apify)")]


def test_jobgether_con_bloqueos_cuenta_como_bloqueada():
    """El 24 dic: 16 consultas bien, 4 fichas con 403/429 y 0 avisos. Antes decía «sin dar error»."""
    stats = {"consultas": 16, "consultas_fallidas": 0, "avisos": 0,
             "descartadas": {"bloqueos": 4, "viejas": 114, "sin_cargo": 217}}
    memoria = None
    for i in (1, 2):
        avisos, memoria = vigia.de_fuentes(_salud(i, {"Jobgether": stats}), memoria)
    assert [(a.codigo, a.valores) for a in avisos] == [("fuente_error", {"fuente": "Jobgether", "n": 2})]
    assert memoria["ceros"] == {}
    sin_bloqueos = dict(stats, descartadas={"bloqueos": 0})
    _, memoria = vigia.de_fuentes(_salud(3, {"Jobgether": sin_bloqueos}), None)
    assert memoria["ceros"] == {"Jobgether": 1} and memoria["errores"] == {}
    con_avisos = dict(stats, avisos=2)                                    # trajo algo: no es error
    _, memoria = vigia.de_fuentes(_salud(4, {"Jobgether": con_avisos}), None)
    assert memoria["ceros"] == {} and memoria["errores"] == {}


def test_revisar_lleva_la_memoria_de_las_fuentes(tmp_path):
    memoria = tmp_path / "fuentes.json"
    for i in (1, 2, 3):
        carpeta = tmp_path / f"d{i}"
        carpeta.mkdir()
        _carpeta(carpeta)
        (carpeta / "salud_bodega.json").write_text(json.dumps(_salud(i, {"Torre": {"avisos": 0}})), encoding="utf-8")
        avisos = vigia.revisar(carpeta, AHORA, base=lambda: MB, storage=lambda: 10,
                               caducidades=_caducidades(tmp_path), memoria_fuentes=memoria)[0]
    assert _codigos(avisos) == [("fuente_cero", False)]
    assert json.loads(memoria.read_text(encoding="utf-8")) == {"ceros": {"Torre": 3}, "ejecucion": "3", "fecha": "",
                                                               "errores": {}}
    sin_reporte = tmp_path / "d4"
    sin_reporte.mkdir()
    _carpeta(sin_reporte)                                   # sin el archivo (sin búsqueda completa): sigue el aviso
    assert _codigos(vigia.revisar(sin_reporte, AHORA, base=lambda: MB, storage=lambda: 10,
                                  caducidades=_caducidades(tmp_path), memoria_fuentes=memoria)[0]) == [
        ("fuente_cero", False)]


def test_el_aviso_de_la_fuente_no_se_repite_cada_dia_con_otra_cifra():
    tres = [vigia.Aviso("fuente_cero", fuente="Torre", n=3)]
    cuatro = [vigia.Aviso("fuente_cero", fuente="Torre", n=4)]
    otra = [vigia.Aviso("fuente_cero", fuente="Indeed", n=3)]
    assert vigia.firma(tres) == vigia.firma(cuatro) != vigia.firma(otra)


# ── P-18.6: el Reloj pide el Vigía si lleva 2 días sin terminar bien ───────────────────────────────────────────────
@pytest.mark.parametrize("vigias,esperado", [
    ([_corrida(30)], (False, False)),                                  # terminó bien ayer
    ([_corrida(50)], (True, True)),                                    # hace más de 2 días: se pide a cualquier hora
    ([_corrida(50), _corrida(2, "failure")], (True, True)),            # los rojos no cuentan como «corrió bien»
    ([_corrida(50), _corrida(0.1, estado="in_progress")], (False, True)),  # ya hay uno en marcha
    ([_corrida(50)] + [_corrida(h, "failure") for h in (1, 2, 3)], (False, True)),  # hoy ya 3 veces: no insiste
    ([], (True, True)),                                                # nunca corrió
    ([_corrida(1, rama="otra")], (True, True)),                        # una prueba en otra rama no cuenta
    (None, (False, None)),                                             # no se pudo leer: no se sabe
])
def test_vigia_atrasado(vigias, esperado):
    assert arranque.vigia_atrasado(vigias, "main", AHORA)[:2] == esperado


def test_linea_de_comandos_del_reloj_con_el_vigia_atrasado(tmp_path, capsys):
    (tmp_path / "v.json").write_text(json.dumps([_corrida(60)]), encoding="utf-8")
    arranque.main(["--avisos", str(tmp_path / "v.json"), "--rama", "main"], ahora=AHORA.replace(hour=12))
    salida = capsys.readouterr()
    assert salida.out == "avisos=true\natrasado=true\n" and "::warning::" in salida.err
    (tmp_path / "v.json").write_text(json.dumps([_corrida(3)]), encoding="utf-8")
    arranque.main(["--avisos", str(tmp_path / "v.json"), "--rama", "main"], ahora=AHORA)
    assert capsys.readouterr().out == "avisos=false\natrasado=false\n"


def test_el_reloj_avisa_en_su_registro_si_no_puede_comprobar_o_pedir_el_vigia():
    trabajo = _flujo("reloj.yml")["jobs"]["relevo"]
    paso = next(p for p in trabajo["steps"] if p.get("name") == "Pedir el Vigía de avisos")["run"]
    assert "exit 0" in paso and "::warning::No se pudo leer la lista del Vigía" in paso
    assert "atrasado=true" in paso and "::error::" in paso


def test_el_flujo_del_vigia_lleva_el_plan_la_memoria_de_fuentes_y_queda_en_rojo_si_falla():
    trabajo = _flujo("vigia.yml")["jobs"]["vigia"]
    pasos = {p.get("name"): p for p in trabajo["steps"]}
    revisar = pasos["Revisar y avisar"]
    assert revisar["env"]["SUPABASE_PLAN"] == "${{ vars.SUPABASE_PLAN }}" and "continue-on-error" not in revisar
    assert "--fuentes vigia-fuentes.json" in revisar["run"]
    assert "datos/salud_bodega.json" in pasos["Reunir el estado de GitHub"]["run"]
    assert "datos/salud_bodega_completa.json" in pasos["Reunir el estado de GitHub"]["run"]  # P-21.33
    assert pasos["Traer la cuenta de las fuentes en cero"]["with"]["path"] == "vigia-fuentes.json"
    guardar = pasos["Guardar la cuenta de las fuentes en cero"]
    assert guardar["with"]["path"] == "vigia-fuentes.json" and "always()" not in guardar.get("if", "")
    assert all("continue-on-error" not in p for p in trabajo["steps"])


# ── P-21.33: fuentes con error, partes de una fuente y la salud de la Bodega completa ─────────────────────────────
def _contar(saludes, memoria=None):
    avisos = []
    for salud in saludes:
        avisos, memoria = vigia.de_fuentes(salud, memoria)
    return avisos, memoria


def test_una_fuente_con_error_dos_dias_seguidos_avisa_y_un_dia_suelto_no():
    error = {"Jobgether": {"error": "ConnectTimeout: …", "segundos": 30}, "Torre": {"avisos": 5}}
    bien = {"Jobgether": {"avisos": 12, "consultas": 4, "consultas_fallidas": 0}, "Torre": {"avisos": 5}}
    avisos, memoria = _contar([_salud(1, error), _salud(2, bien), _salud(3, error)])
    assert avisos == [] and memoria["errores"] == {"Jobgether": 1}
    avisos, memoria = _contar([_salud(4, error)], memoria)
    assert [(a.codigo, a.valores) for a in avisos] == [("fuente_error", {"fuente": "Jobgether", "n": 2})]
    linea = vigia.linea(avisos[0])
    assert linea.startswith("AVISO: La fuente «Jobgether» dio error o quedó bloqueada en las últimas 2 búsquedas.")
    assert linea.endswith("#fuente-con-error") and vigia.texto_seguro([linea]) == [linea]
    assert _contar([_salud(5, bien)], memoria) == ([], {"ejecucion": "5", "fecha": "", "ceros": {}, "errores": {}})


@pytest.mark.parametrize("stats", [
    {"avisos": 0, "bloqueada": True},
    {"avisos": 0, "busquedas": 4, "fallidas": 4},
    {"avisos": 0, "consultas": 3, "consultas_fallidas": 3},              # Jobgether
    {"avisos": 0, "tableros": 40, "fallidos": 40},                       # Portales de empresas
    {"avisos": 0, "sitemaps": 2, "sitemaps_fallidos": 2},                # Torre
])
def test_que_cuenta_como_error(stats):
    _, memoria = _contar([_salud(1, {"Torre": stats})])
    assert memoria["errores"] == {"Torre": 1} and memoria["ceros"] == {}


def test_si_trajo_vacantes_no_es_error_aunque_la_bloquearan():
    """InfoJobs marca `bloqueada` al primer captcha aunque ya trajera páginas buenas: eso no es una fuente caída."""
    _, memoria = _contar([_salud(1, {"InfoJobs": {"busquedas": 5, "avisos": 80, "bloqueada": True}})],
                         {"ejecucion": "0", "errores": {"InfoJobs": 1}, "ceros": {"InfoJobs": 2}})
    assert memoria["errores"] == {} and memoria["ceros"] == {}


def test_con_error_no_avisa_tambien_por_cero():
    memoria = {"ejecucion": "1", "ceros": {"Torre": 5}, "errores": {"Torre": 1}}
    avisos, _ = vigia.de_fuentes(_salud(2, {"Torre": {"error": "HTTP 403"}}), memoria)
    assert [a.codigo for a in avisos] == ["fuente_error"]


def test_una_busqueda_por_dia():
    """«Buscar ahora» para todos el mismo día también es completa: no suma otro día."""
    cero = {"Torre": {"avisos": 0}}
    avisos, memoria = _contar([_salud(1, cero, fecha="2026-12-01"), _salud(2, cero, fecha="2026-12-01"),
                               _salud(3, cero, fecha="2026-12-02")])
    assert avisos == [] and memoria["ceros"] == {"Torre": 2} and memoria["fecha"] == "2026-12-02"
    avisos, _ = _contar([_salud(4, cero, fecha="2026-12-03")], memoria)
    assert [a.codigo for a in avisos] == ["fuente_cero"]


def _dia_con_barridos(i, barrido_ct):
    bumeran = {"portales": 2, "peticiones": 4, "avisos": 0, "del_cargo": 0, "completos": 2, "fallidas": 0}
    return _salud(i, {"Computrabajo": {"busquedas": 50, "fallidas": 0, "avisos": 400, "barrido_remoto": barrido_ct},
                      "Bumeran y portales hermanos": {"busquedas": 9, "fallidas": 0, "avisos": 30,
                                                      "barrido_remoto": bumeran}})


def test_el_barrido_remoto_se_vigila_aparte():
    caido = {"paises": 2, "paginas": 4, "avisos": 0, "del_cargo": 0, "fallidas": 4}
    avisos, memoria = _contar([_dia_con_barridos(i, caido) for i in (1, 2, 3)])
    assert [(a.codigo, a.valores["fuente"]) for a in avisos] == [
        ("fuente_error", "Computrabajo (barrido remoto)"), ("fuente_cero", "Bumeran y portales hermanos (barrido remoto)")]
    assert all(vigia.texto_seguro([vigia.linea(a)]) == [vigia.linea(a)] for a in avisos)
    # Sin barrido ese día (nadie acepta remoto en ese país): la parte no aparece y se olvida.
    sin = _salud(4, {"Computrabajo": {"busquedas": 50, "fallidas": 0, "avisos": 400}})
    assert _contar([sin], memoria)[1]["errores"] == {}


@pytest.mark.parametrize("sistema,esperado", [
    ({"tableros": 12, "leidos": 0, "fallidos": 12, "omitidos": 0, "avisos": 0}, "errores"),
    ({"tableros": 12, "leidos": 10, "fallidos": 2, "omitidos": 0, "avisos": 0}, "ceros"),
    ({"tableros": 2, "leidos": 2, "fallidos": 0, "omitidos": 0, "avisos": 0}, None),     # pocas empresas: no se sabe
    ({"tableros": 12, "leidos": 0, "fallidos": 0, "omitidos": 12, "avisos": 0}, None),   # tope de tiempo: no es avería
    ({"tableros": 12, "leidos": 10, "fallidos": 0, "omitidos": 0, "avisos": 40}, None),
])
def test_cada_sistema_de_portales_de_empresas_se_vigila_aparte(sistema, esperado):
    lever = {"tableros": 50, "leidos": 50, "fallidos": 0, "omitidos": 0, "avisos": 300}
    fuentes = {"Portales de empresas": {"tableros": 300, "fallidos": 12, "avisos": 900,
                                        "por_sistema": {"gupy": sistema, "lever": lever}}}
    _, memoria = _contar([_salud(1, fuentes)])
    for clave in ("ceros", "errores"):
        assert memoria[clave] == ({"Portales de empresas (gupy)": 1} if clave == esperado else {})


def test_solo_salen_nombres_fijos_tambien_en_las_partes():
    assert vigia.vigilado("Portales de empresas (hiringroom)")
    assert all(vigia.vigilado(f"{f} (barrido remoto)") for f in ("Computrabajo", "Bumeran y portales hermanos"))
    for nombre in ("Portales de empresas (Ana Pérez)", "Ana Pérez (barrido remoto)", "Portales de empresas (gupy) x",
                   "Torre (barrido remoto) (gupy)", None, 3):
        assert not vigia.vigilado(nombre)
    ficticia = {"tableros": 5, "leidos": 0, "fallidos": 5, "avisos": 0}
    fuentes = {"Portales de empresas": {"avisos": 3, "por_sistema": {"empresa ficticia": ficticia}}}
    _, memoria = _contar([_salud(1, fuentes), _salud(2, fuentes)])
    assert memoria["errores"] == {}
    assert vigia.linea(vigia.Aviso("fuente_error", fuente="Portales de empresas (Ana)", n=2)) == vigia.GENERICO


def test_las_fuentes_nuevas_se_vigilan_por_su_nombre():
    for nombre in ("Jobgether", "Trabajando", "Tecoloco", "Portales de empresas (gupy)",
                   "Portales de empresas (hiringroom)", "Portales de empresas (breezy)"):
        assert vigia.vigilado(nombre), nombre


def test_revisar_prefiere_la_salud_de_la_bodega_completa(tmp_path):
    memoria = tmp_path / "fuentes.json"
    carpeta = tmp_path / "d"
    carpeta.mkdir()
    _carpeta(carpeta)
    # La segunda pasada (enfocada) pisó salud_bodega.json con Torre en cero; la completa trae vacantes de Torre.
    (carpeta / "salud_bodega.json").write_text(json.dumps(_salud(8, {"Torre": {"avisos": 0}})), encoding="utf-8")
    (carpeta / "salud_bodega_completa.json").write_text(json.dumps(_salud(7, {"Torre": {"avisos": 9}})),
                                                        encoding="utf-8")
    vigia.revisar(carpeta, AHORA, base=lambda: MB, storage=lambda: 10, caducidades=_caducidades(tmp_path),
                  memoria_fuentes=memoria)
    assert json.loads(memoria.read_text(encoding="utf-8"))["ejecucion"] == "7"

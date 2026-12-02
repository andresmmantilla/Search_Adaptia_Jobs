"""Contrato v51: el «Reloj». Desde el 17 nov GitHub solo dispara los horarios de este repositorio cada 8 a 12 horas,
pero lo que se pide arranca al momento. El reloj es una cadena de relevos que esperan con el temporizador de un entorno
de GitHub y piden la captura de cada hora y la búsqueda de las 6:30 de Bogotá. Reglas en buscador/arranque.py."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml

from buscador import arranque

RAIZ = Path(__file__).resolve().parent.parent
AHORA = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)  # 7:00 de Bogotá
HECHA = {"meta_cumplida": False, "registro_confirmado": True, "pendientes_supabase": 0, "pasadas": 1}


def _corrida(minutos_atras, estado="completed", conclusion="success", evento="workflow_dispatch", numero=1,
             rama="main", ahora=AHORA):
    creada = (ahora - timedelta(minutes=minutos_atras)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"databaseId": numero, "status": estado, "conclusion": conclusion if estado == "completed" else "",
            "createdAt": creada, "event": evento, "headBranch": rama}


def _yo(minutos=30, numero=50, **campos):
    return _corrida(minutos, "in_progress", numero=numero, **campos)


# ── El relevo ────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_un_relevo_que_espero_su_media_hora_actua_y_pide_el_siguiente():
    actuar, seguir, motivo, falta = arranque.relevo(50, [_yo(), _corrida(60, numero=49)], "main", AHORA)
    assert (actuar, seguir, falta) == (True, True, False) and motivo


def test_sin_temporizador_el_relevo_no_hace_nada_y_no_sigue():
    # Un entorno recién creado no espera: la corrida empieza al momento. Sin este seguro la cadena giraría sin pausa.
    for minutos in (0, 1, 19):
        actuar, seguir, motivo, falta = arranque.relevo(50, [_yo(minutos)], "main", AHORA)
        assert (actuar, seguir, falta) == (False, False, True) and "ACTIVAR_RELOJ" in motivo
    assert arranque.relevo(50, [_yo(20)], "main", AHORA)[:2] == (True, True)


@pytest.mark.parametrize("otro,sigue", [
    (_corrida(10, "waiting", numero=51), False),      # el horario de respaldo dejó un relevo más nuevo: se queda ese
    (_corrida(1, "queued", numero=51), False),
    (_corrida(30, "in_progress", numero=51), False),
    (_corrida(30, "in_progress", numero=49), True),   # de dos que corren a la vez sigue el de número más alto: este
    (_corrida(45, "waiting", numero=49), True),
    (_corrida(10, "waiting", numero=51, rama="otra"), True),  # una prueba en otra rama no es otra cadena
    (_corrida(5, "completed", numero=51), True),
])
def test_nunca_dos_cadenas_pero_el_relevo_que_se_retira_si_cumple_con_lo_que_toca(otro, sigue):
    actuar, seguir, _, falta = arranque.relevo(50, [_yo(), otro], "main", AHORA)
    assert actuar is True and seguir is sigue and falta is False


@pytest.mark.parametrize("estado_a", ["in_progress", "waiting", "queued"])
@pytest.mark.parametrize("estado_b", ["in_progress", "waiting", "queued"])
def test_de_dos_relevos_vivos_sigue_exactamente_uno_los_vea_como_los_vea_cada_cual(estado_a, estado_b):
    # Cada relevo decide por su cuenta y puede ver al otro esperando o corriendo. Con una regla por estado, los dos
    # podían retirarse a la vez y la cadena se cortaba.
    a, b = _corrida(31, estado_a, numero=50), _corrida(30, estado_b, numero=51)
    sigue_a = arranque.relevo(50, [a, b], "main", AHORA)[1]
    sigue_b = arranque.relevo(51, [a, b], "main", AHORA)[1]
    assert (sigue_a, sigue_b) == (False, True)


@pytest.mark.parametrize("relojes,rama", [
    (None, "main"), ("roto", "main"), ([], "main"),          # sin lista o sin su propio registro
    ([_yo()], ""),                                             # sin rama principal
    ([_yo(rama="otra")], "main"),                              # lanzado fuera de la rama principal
    ([dict(_yo(), createdAt="ayer")], "main"),                 # fecha ilegible
])
def test_sin_datos_claros_el_relevo_no_hace_nada_a_ciegas(relojes, rama):
    assert arranque.relevo(50, relojes, rama, AHORA)[:2] == (False, False)


# ── La captura de cada hora ──────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("capturas,diarias,esperado", [
    ([], [], True),                                                           # nunca corrió
    ([_corrida(55)], [], True),
    ([_corrida(54)], [], False),                                              # el relevo de la media hora no repite
    ([_corrida(30, conclusion="cancelled"), _corrida(70)], [], True),         # una cancelada en la cola no cuenta
    ([_corrida(90), _corrida(5, "in_progress")], [], False),                  # ya hay una corriendo
    ([_corrida(90)], [_corrida(40, "in_progress")], False),                   # la búsqueda diaria ya captura
    ([_corrida(90)], [_corrida(2, "queued")], False),                         # pedirla cancelaría a la que espera
    ([_corrida(90)], [_corrida(200)], True),
    ([_corrida(10, rama="otra"), _corrida(90)], [], True),                    # una prueba en otra rama no cuenta
    (None, [], False), ([], None, False),                                     # sin listas no se pide a ciegas
])
def test_la_captura_se_pide_cada_hora_y_nunca_encima_de_otra(capturas, diarias, esperado):
    lanzar, motivo = arranque.toca_captura(capturas, diarias, "main", AHORA)
    assert lanzar is esperado and motivo


# ── La búsqueda diaria ───────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("dia,diarias,ahora,esperado", [
    (None, [], AHORA, True),                                                  # 7:00 de Bogotá y hoy no corrió
    (None, [], datetime(2026, 11, 27, 11, 30, tzinfo=timezone.utc), True),    # 6:30 en punto
    (None, [], datetime(2026, 11, 27, 11, 29, tzinfo=timezone.utc), False),   # aún no
    (None, [], datetime(2026, 11, 27, 23, 59, tzinfo=timezone.utc), True),    # 18:59 de Bogotá: aún se puede
    (None, [], datetime(2026, 11, 28, 0, 0, tzinfo=timezone.utc), False),     # 19:00: ya es tarde para empezarla
    (None, [], datetime(2026, 11, 27, 4, 0, tzinfo=timezone.utc), False),     # 23:00 del día anterior en Bogotá
    (HECHA, [], AHORA, False),                                                # ya terminó
    (None, [_corrida(20, "in_progress")], AHORA, False),                      # está corriendo
    (None, [_corrida(1, "queued")], AHORA, False),
    (None, [_corrida(25, conclusion="failure")], AHORA, False),               # falló: se revisa, no se repite sola
    (None, [_corrida(25, conclusion="cancelled")], AHORA, True),              # GitHub la canceló en la cola
    (None, [dict(_corrida(25, conclusion="cancelled"), empezo=False)], AHORA, True),
    # Cortada en marcha (tope de tiempo, o alguien la canceló): también termina «cancelled», pero sí empezó. No se
    # repite sola: con el tope de 150 minutos habría buscado tres veces seguidas.
    (None, [dict(_corrida(160, conclusion="cancelled"), empezo=True)], AHORA, False),
    (None, [_corrida(25, conclusion="cancelled", evento="schedule")], AHORA, True),
    (None, [_corrida(m, conclusion="cancelled") for m in (25, 20, 15)], AHORA, False),  # tres pedidas: no insiste
    (None, [_corrida(600, conclusion="failure")], AHORA, True),               # la de ayer (21:00 de Bogotá)
    (None, [_corrida(20, "in_progress", rama="otra")], AHORA, True),          # una prueba en otra rama
    (None, None, AHORA, False),                                               # sin lista no se lanza a ciegas
])
def test_la_busqueda_diaria_se_pide_a_las_6_30_una_vez_y_solo_si_no_corrio(dia, diarias, ahora, esperado):
    lanzar, motivo = arranque.toca_diaria(dia, diarias, "main", ahora)
    assert lanzar is esperado and motivo


def _vacia(hora, minuto, segundos=60):
    """Un horario del 2 dic 2026 (hora UTC) que llegó fuera de su ventana y terminó en verde sin buscar."""
    inicio = datetime(2026, 12, 2, hora, minuto, tzinfo=timezone.utc)
    texto, fin = (f"{i:%Y-%m-%dT%H:%M:%SZ}" for i in (inicio, inicio + timedelta(seconds=segundos)))
    return {"databaseId": hora * 100 + minuto, "status": "completed", "conclusion": "success", "event": "schedule",
            "headBranch": "main", "createdAt": texto, "startedAt": texto, "updatedAt": fin}


VACIAS = [_vacia(9, 13), _vacia(10, 50), _vacia(11, 21), _vacia(11, 56), _vacia(12, 35)]
DOS_DIC = datetime(2026, 12, 2, 12, 53, tzinfo=timezone.utc)  # 7:53 de Bogotá


def test_un_horario_en_verde_que_no_busco_no_deja_el_dia_sin_busqueda():
    # 2 dic: los cinco horarios llegaron fuera de su ventana y el Reloj dijo «la búsqueda de hoy ya corrió».
    assert arranque.toca_diaria(None, VACIAS[:3], "main", datetime(2026, 12, 2, 11, 53, tzinfo=timezone.utc))[0] is True
    assert arranque.toca_diaria(None, VACIAS, "main", DOS_DIC)[0] is True
    assert arranque.hace_falta_lanzar(None, VACIAS, "main", DOS_DIC)[0] is True  # el vigía de la captura, igual
    # Una que esperó en la cola detrás de una captura parece larga, pero tampoco buscó: nada quedó registrado.
    assert arranque.toca_diaria(None, [_vacia(11, 21, 1500)], "main", DOS_DIC)[0] is True


@pytest.mark.parametrize("pedida", [
    {"status": "in_progress", "conclusion": ""}, {"status": "queued", "conclusion": ""},
    {"conclusion": "success"}, {"conclusion": "failure"}, {"conclusion": "cancelled", "empezo": True}])
def test_con_horarios_vacios_la_busqueda_se_pide_una_sola_vez(pedida):
    real = dict(_vacia(11, 54), event="workflow_dispatch", **pedida)
    assert arranque.toca_diaria(None, [*VACIAS, real], "main", DOS_DIC)[0] is False
    assert arranque.toca_diaria(HECHA, VACIAS, "main", DOS_DIC)[0] is False  # ya hay una registrada


def test_lo_que_se_pide_solo_no_repite_una_busqueda_ya_terminada():
    # Si el Reloj o el vigía no pudieron leer el registro, piden de más; la Bodega lo relee y no busca otra vez.
    assert arranque.hace_falta_pasada(HECHA, "", "reintento", DOS_DIC) is False
    assert arranque.hace_falta_pasada(None, "", "reintento", DOS_DIC) is True
    flujos = RAIZ / ".github" / "workflows"
    assert "-f pasada=reintento" in (flujos / "incremental.yml").read_text(encoding="utf-8")
    assert "pasada=manual" not in (flujos / "reloj.yml").read_text(encoding="utf-8")


def test_la_segunda_no_toma_un_horario_vacio_por_la_primera():
    diez = datetime(2026, 12, 2, 16, 0, tzinfo=timezone.utc)  # 11:00 de Bogotá
    real = dict(_vacia(14, 0, 5700), event="workflow_dispatch")  # la primera de verdad, pedida a las 9:00
    assert arranque.toca_segunda(HECHA, [*VACIAS, real], "main", diez)[0] is True
    segunda = dict(_vacia(15, 40), event="workflow_dispatch")
    assert arranque.toca_segunda(HECHA, [*VACIAS, real, segunda], "main", diez)[0] is False


def test_reanudar_la_cadena_solo_cuando_no_queda_ningun_relevo_vivo():
    assert arranque.hace_falta_revivir([], "main")[0] is True
    assert arranque.hace_falta_revivir([_corrida(90)], "main")[0] is True
    assert arranque.hace_falta_revivir([_corrida(10, "waiting")], "main")[0] is False
    assert arranque.hace_falta_revivir([_corrida(10, "waiting", rama="otra")], "main")[0] is True
    assert arranque.hace_falta_revivir(None, "main")[0] is False and arranque.hace_falta_revivir([], "")[0] is False


# ── Línea de comandos y flujos ───────────────────────────────────────────────────────────────────────────────────────
NADA_MAS = {"segunda": "false", "reintento": "false", "anterior": "false", "mensajes": "false",
            "respaldo": "false", "repo_vivo": "false", "enfoque": "completo"}  # 7:00 de un viernes


def _salidas(texto):
    return dict(linea.split("=") for linea in texto.splitlines())


def _archivos(carpeta, relojes, diarias=(), capturas=()):
    for nombre, lista in (("relojes", relojes), ("diarias", diarias), ("capturas", capturas)):
        (carpeta / f"{nombre}.json").write_text(json.dumps(list(lista)), encoding="utf-8")
    return ["--trabajo", str(carpeta), "--reloj", str(carpeta), "--yo", "50", "--rama", "main"]


def test_linea_de_comandos_del_reloj(tmp_path, capsys):
    # 7:00 de Bogotá, hoy no ha corrido la búsqueda: se pide, y con ella no se pide también la captura (en la cola del
    # grupo «publicar» solo cabe una corrida en espera: la segunda cancelaría a la primera).
    arranque.main(_archivos(tmp_path, [_yo()]), ahora=AHORA)
    salida = capsys.readouterr()
    assert _salidas(salida.out) == {"actuar": "true", "seguir": "true", "captura": "false", "diaria": "true",
                                    "captura_sin_diaria": "true", **NADA_MAS, "falta_temporizador": "false"}
    assert "::notice::" in salida.err and "=" not in salida.err.replace("::", "")  # los motivos no van a GITHUB_OUTPUT

    # Con la búsqueda diaria en marcha no se pide ni otra ni la captura; la cadena sigue.
    arranque.main(_archivos(tmp_path, [_yo()], diarias=[_corrida(5, "in_progress")]), ahora=AHORA)
    assert _salidas(capsys.readouterr().out) == {"actuar": "true", "seguir": "true", "captura": "false", "diaria": "false",
                                                 "captura_sin_diaria": "false", **NADA_MAS, "falta_temporizador": "false"}

    # Con la búsqueda de hoy ya terminada (el registro del día lo dice), toca la captura de la hora.
    (tmp_path / "metricas_entrega.json").write_text(json.dumps({arranque.hoy_bogota(AHORA): HECHA}), encoding="utf-8")
    arranque.main(_archivos(tmp_path, [_yo()], diarias=[_corrida(100)], capturas=[_corrida(70)]), ahora=AHORA)
    assert _salidas(capsys.readouterr().out) == {"actuar": "true", "seguir": "true", "captura": "true", "diaria": "false",
                                                 "captura_sin_diaria": "true", **NADA_MAS, "falta_temporizador": "false"}

    # Sin temporizador: nada, y se dice como error.
    arranque.main(_archivos(tmp_path, [_yo(0)]), ahora=AHORA)
    salida = capsys.readouterr()
    assert _salidas(salida.out) == {"actuar": "false", "seguir": "false", "captura": "false", "diaria": "false",
                                    "captura_sin_diaria": "false", **NADA_MAS, "falta_temporizador": "true"}
    assert "::error::" in salida.err


def test_linea_de_comandos_para_reanudar_no_necesita_la_carpeta_de_trabajo(tmp_path, capsys):
    (tmp_path / "relojes.json").write_text("[]", encoding="utf-8")
    arranque.main(["--reloj-vivo", str(tmp_path / "relojes.json"), "--rama", "main"])
    assert capsys.readouterr().out == "revivir=true\n"
    (tmp_path / "relojes.json").write_text(json.dumps([_corrida(10, "waiting")]), encoding="utf-8")
    arranque.main(["--reloj-vivo", str(tmp_path / "relojes.json"), "--rama", "main"])
    assert capsys.readouterr().out == "revivir=false\n"
    arranque.main(["--reloj-vivo", str(tmp_path / "no-existe.json"), "--rama", "main"])
    assert capsys.readouterr().out == "revivir=false\n"


def _flujo(nombre):
    return yaml.safe_load((RAIZ / ".github/workflows" / nombre).read_text(encoding="utf-8"))


def test_el_flujo_del_reloj_espera_en_su_entorno_y_solo_puede_pedir_flujos():
    flujo = _flujo("reloj.yml")
    assert flujo["permissions"] == {"actions": "write", "contents": "read"}
    assert "concurrency" not in flujo  # no comparte la cola «publicar»: no cancela búsquedas ni capturas en espera
    trabajo = flujo["jobs"]["relevo"]
    assert trabajo["environment"] == "reloj" and trabajo["timeout-minutes"] <= 5
    pasos = {p.get("name"): p for p in trabajo["steps"]}
    decidir = pasos["Decidir qué toca"]["run"]
    assert '--yo "$GITHUB_RUN_ID"' in decidir and "--reloj" in decidir
    for lista in ("reloj.yml", "bodega.yml", "incremental.yml"):
        assert f"gh run list --workflow {lista}" in decidir
    # Las búsquedas canceladas se miran una a una: solo la que no llegó a empezar se vuelve a pedir.
    assert 'select(.conclusion == "cancelled")' in decidir and "empezo" in decidir and "|| pasos=1" in decidir
    siguiente = pasos["Pedir el siguiente relevo"]
    assert siguiente["if"] == "steps.decidir.outputs.seguir == 'true'"
    assert "for intento in 1 2 3" in siguiente["run"] and "origen=relevo" in siguiente["run"]
    orden = [p.get("name") for p in trabajo["steps"]]
    assert orden.index("Pedir el siguiente relevo") < orden.index("Pedir la búsqueda diaria")  # primero la cadena
    diaria = pasos["Pedir la búsqueda diaria"]["run"]
    assert "bodega.yml" in diaria and "prueba=false" in diaria
    assert '${extra:+-f "$extra"}' in diaria  # P-21.15: solo la segunda lleva `enfoque`
    captura = pasos["Pedir la captura horaria"]
    # A mano su valor por defecto es de prueba; `reloj=true` hace que cuente como la programada.
    assert "incremental.yml" in captura["run"] and "prueba=false" in captura["run"] and "reloj=true" in captura["run"]
    # Un flujo desactivado a propósito (para no buscar un día) no pone el relevo en rojo ni deja el día sin capturas.
    assert "::warning::" in diaria and "fallo=true" in diaria and "::warning::" in captura["run"]
    assert "steps.diaria.outputs.fallo == 'true' && steps.decidir.outputs.captura_sin_diaria == 'true'" in captura["if"]
    texto = json.dumps(flujo)
    assert "secrets." not in texto and "SUPABASE" not in texto  # no usa ninguna clave ni datos de clientes
    # Ningún valor calculado se pega dentro de un guion: va por variables de entorno.
    for paso in trabajo["steps"]:
        assert "${{" not in paso.get("run", "")


def test_una_busqueda_real_reanuda_el_reloj_con_el_permiso_minimo():
    bodega = _flujo("bodega.yml")
    trabajo = bodega["jobs"]["reloj"]
    assert trabajo["permissions"] == {"actions": "write", "contents": "read"}
    assert trabajo["if"] == "${{ !inputs.prueba }}"  # una corrida de prueba no arranca nada
    pasos = {p.get("name"): p for p in trabajo["steps"]}
    assert "--reloj-vivo" in pasos["Mirar si el reloj está parado"]["run"]
    reanudar = pasos["Reanudar el reloj"]
    assert reanudar["if"] == "steps.reloj.outputs.revivir == 'true'"
    assert "gh workflow run reloj.yml" in reanudar["run"] and "origen=reanudar" in reanudar["run"]
    assert "::warning::" in reanudar["run"] and "${{" not in reanudar["run"]  # un Reloj desactivado no la pone en rojo
    assert "secrets." not in json.dumps(trabajo)
    assert "permissions" not in bodega["jobs"]["bodega"]  # la búsqueda sigue sin permiso de lanzar flujos
    # El vigía no reanuda: cuando GitHub dispara un horario, el del propio Reloj hace ese trabajo. Su lista de corridas
    # trae el estado, que la regla compartida usa para saber si hay una búsqueda en marcha.
    vigia = json.dumps(_flujo("incremental.yml")["jobs"]["vigia"])
    assert "reloj.yml" not in vigia and "headBranch,status" in vigia
    assert _flujo("reloj.yml")[True]["schedule"]  # PyYAML lee «on» como True
    # Una captura pedida por el Reloj respeta la marca de «captura horaria activa», como la programada.
    captura = json.dumps(_flujo("incremental.yml")["jobs"]["captura"])
    assert "github.event_name == 'workflow_dispatch' && !inputs.reloj" in captura


# ── P-18.1: la segunda pasada, los borradores y la copia semanal ────────────────────────────────────────────────────
OCHO_35 = datetime(2026, 11, 27, 13, 35, tzinfo=timezone.utc)  # viernes, 8:35 de Bogotá


def _hoy(hora, minuto=0, estado="completed", conclusion="success", evento="workflow_dispatch", **campos):
    """Corrida creada hoy (27 nov) a esa hora de Bogotá."""
    creada = datetime(2026, 11, 27, hora, minuto, tzinfo=arranque.BOGOTA).astimezone(timezone.utc)
    return dict(_corrida(0, estado, conclusion, evento, ahora=creada), **campos)


PRIMERA = _hoy(6, 33)  # la que pidió el Reloj a las 6:33 y quedó CORTA
A_LAS_10 = datetime(2026, 11, 27, 15, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("dia,diarias,ahora,esperado", [
    (HECHA, [PRIMERA], OCHO_35, True),                                        # 1 pasada corta a las 8:35: se pide
    (HECHA, [PRIMERA], datetime(2026, 11, 27, 13, 29, tzinfo=timezone.utc), False),  # 8:29: aún no
    (HECHA, [PRIMERA], datetime(2026, 11, 27, 16, 59, tzinfo=timezone.utc), True),   # 11:59
    (HECHA, [PRIMERA], datetime(2026, 11, 27, 17, 0, tzinfo=timezone.utc), False),   # 12:00: fuera de la ventana
    (dict(HECHA, pasadas=2), [PRIMERA], OCHO_35, False),                      # ya van dos
    (dict(HECHA, pasadas=0), [], OCHO_35, False),                             # ninguna: eso es la primera (toca_diaria)
    (None, [], OCHO_35, False),
    (dict(HECHA, meta_cumplida=True), [PRIMERA], OCHO_35, True),              # P-21.16: decide la Bodega por persona
    (HECHA, [PRIMERA, _hoy(8, 31, "queued")], OCHO_35, False),                # ya pedida, en cola: no repite
    (HECHA, [PRIMERA, _hoy(8, 31, "in_progress", evento="schedule")], OCHO_35, False),  # el horario llegó a tiempo
    (HECHA, [PRIMERA, _hoy(8, 32)], OCHO_35, False),                          # ya pedida y terminada: no repite
    (HECHA, [PRIMERA, _hoy(8, 32, conclusion="failure", evento="schedule")], OCHO_35, False),  # falló: se revisa
    (HECHA, [PRIMERA, _hoy(8, 31, conclusion="failure", evento="schedule", startedAt="2026-11-27T13:31:00Z",
                           updatedAt="2026-11-27T13:33:00Z")], OCHO_35 + timedelta(minutes=30), True),  # en 2 min
    (HECHA, [PRIMERA, _hoy(8, 31, conclusion="failure", evento="schedule", startedAt="2026-11-27T13:31:00Z",
                           updatedAt="2026-11-27T14:20:00Z")], OCHO_35 + timedelta(hours=1), False),  # buscó y falló
    (HECHA, [PRIMERA, _hoy(8, 32, evento="schedule")], OCHO_35, True),        # horario que terminó sin trabajar
    (HECHA, [PRIMERA, _hoy(8, 31, conclusion="cancelled")], OCHO_35, True),   # GitHub la quitó de la cola
    (HECHA, [PRIMERA] + [_hoy(8, m, conclusion="cancelled") for m in (31, 32, 33)], OCHO_35, False),  # tope
    (HECHA, [_hoy(8, 40)], A_LAS_10, True),          # la primera de hoy se pidió a las 8:40 (cadena reanudada tarde)
    (HECHA, [_hoy(8, 40), _hoy(9, 30)], A_LAS_10, False),
    (HECHA, [_hoy(6, 30, conclusion="failure", evento="schedule")], OCHO_35, True),  # la primera falló y registró 1
    (HECHA, [_hoy(6, 30, conclusion="failure", evento="schedule"), _hoy(8, 32)], OCHO_35, False),
    (HECHA, [PRIMERA, _hoy(9, 0, headBranch="otra")], OCHO_35, True),               # una prueba en otra rama no cuenta
    (HECHA, None, OCHO_35, False),                                            # sin lista no se pide a ciegas
])
def test_la_segunda_pasada_la_pide_el_reloj_una_vez_y_solo_si_hace_falta(dia, diarias, ahora, esperado):
    lanzar, motivo = arranque.toca_segunda(dia, diarias, "main", ahora)
    assert lanzar is esperado and motivo


def test_con_una_captura_en_marcha_la_segunda_espera_al_relevo_siguiente():
    assert arranque.toca_segunda(HECHA, [PRIMERA], "main", OCHO_35, [_corrida(70, ahora=OCHO_35)])[0] is True
    assert arranque.toca_segunda(HECHA, [PRIMERA], "main", OCHO_35, [_corrida(2, "in_progress", ahora=OCHO_35)])[0] is False
    assert arranque.toca_segunda(HECHA, [PRIMERA], "main", OCHO_35, None)[0] is False


def test_linea_de_comandos_del_reloj_con_la_segunda(tmp_path, capsys):
    (tmp_path / "metricas_entrega.json").write_text(json.dumps({"2026-11-27": HECHA}), encoding="utf-8")
    argv = _archivos(tmp_path, [_yo(ahora=OCHO_35)], diarias=[PRIMERA], capturas=[_corrida(70, ahora=OCHO_35)])
    arranque.main(argv, ahora=OCHO_35)
    salidas = _salidas(capsys.readouterr().out)
    # Se pide la Bodega como segunda y, como siempre, sin la captura en el mismo relevo.
    assert (salidas["diaria"], salidas["segunda"], salidas["captura"]) == ("true", "true", "false")
    # Lo que bodega.yml decide al recibirla: trabaja (misma regla que el horario de las 8:30).
    arranque.main(["--trabajo", str(tmp_path), "--horario", "", "--pasada", "segunda"], ahora=OCHO_35)
    assert capsys.readouterr().out == "ejecutar=true\n"


@pytest.mark.parametrize("mensajes,diarias,ahora,esperado", [
    ([], [], datetime(2026, 11, 27, 15, 15, tzinfo=timezone.utc), True),      # 10:15 y hoy no corrió
    ([], [], datetime(2026, 11, 27, 15, 14, tzinfo=timezone.utc), False),     # aún no
    ([_hoy(10, 15, evento="schedule")], [], A_LAS_10 + timedelta(hours=1), False),  # ya corrió
    ([], [_hoy(10, 0, "in_progress")], A_LAS_10 + timedelta(hours=1), False),       # espera a la Bodega
    ([_hoy(10, 20, conclusion="cancelled")], [], A_LAS_10 + timedelta(hours=1), True),
    ([_corrida(60 * 24, ahora=A_LAS_10)], [], A_LAS_10 + timedelta(hours=1), True),  # la de ayer no cuenta
    (None, [], A_LAS_10 + timedelta(hours=1), False),
])
def test_los_borradores_se_piden_una_vez_al_dia_desde_las_10_15(mensajes, diarias, ahora, esperado):
    assert arranque.toca_mensajes(mensajes, diarias, "main", ahora)[0] is esperado


LUNES_6 = datetime(2026, 11, 30, 11, 0, tzinfo=timezone.utc)  # lunes 30 nov, 6:00 de Bogotá


@pytest.mark.parametrize("respaldos,otras,ahora,esperado", [
    ([], [], LUNES_6, True),                                                  # el horario del domingo no llegó
    ([], [], LUNES_6 - timedelta(minutes=1), False),                          # 5:59: aún no
    ([], [], LUNES_6 - timedelta(hours=12), False),                           # domingo: nunca (su horario llega tarde)
    ([], [], LUNES_6 + timedelta(days=1), False),                             # solo el lunes
    ([_corrida(60 * 18, evento="schedule", ahora=LUNES_6)], [], LUNES_6, False),  # llegó ayer a las 17:41: no doble
    ([_corrida(60 * 24 * 3, ahora=LUNES_6)], [], LUNES_6, False),             # corrió a mano esta semana
    ([_corrida(60 * 24 * 7, ahora=LUNES_6)], [], LUNES_6, True),              # la del lunes pasado no cuenta
    ([_corrida(1, "queued", ahora=LUNES_6)], [], LUNES_6, False),       # en cola
    ([], [_corrida(5, "in_progress", ahora=LUNES_6)], LUNES_6, False),  # su cola está ocupada: espera
    (None, [], LUNES_6, False),
])
def test_la_copia_semanal_se_pide_el_lunes_si_su_horario_del_domingo_no_llego(respaldos, otras, ahora, esperado):
    assert arranque.toca_respaldo(respaldos, otras, [], "main", ahora)[0] is esperado
    assert arranque.toca_respaldo(respaldos, [], otras, "main", ahora)[0] is esperado  # la captura también ocupa


def test_linea_de_comandos_del_reloj_con_borradores_y_copia(tmp_path, capsys):
    ahora = LUNES_6 + timedelta(hours=5)  # 11:00: también tocan los borradores
    (tmp_path / "metricas_entrega.json").write_text(json.dumps({"2026-11-30": dict(HECHA, pasadas=2)}),
                                                    encoding="utf-8")

    def correr(captura_hace, listas="[]"):
        argv = _archivos(tmp_path, [_yo(ahora=ahora)], capturas=[_corrida(captura_hace, ahora=ahora)])
        for nombre in ("mensajes", "respaldos"):
            (tmp_path / f"{nombre}.json").write_text(listas, encoding="utf-8")
        arranque.main(argv, ahora=ahora)
        return _salidas(capsys.readouterr().out)

    salidas = correr(30)
    assert (salidas["mensajes"], salidas["respaldo"], salidas["captura"]) == ("true", "true", "false")
    # Si esta hora toca la captura, la copia espera al relevo siguiente (en la cola de `publicar` cabe una).
    salidas = correr(70)
    assert (salidas["captura"], salidas["respaldo"]) == ("true", "false")
    # Sin sus listas (no se pudieron leer) no se piden.
    salidas = correr(30, "null")
    assert (salidas["mensajes"], salidas["respaldo"]) == ("false", "false")


def test_el_reloj_pide_la_segunda_los_borradores_y_la_copia_sin_permisos_nuevos():
    flujo = _flujo("reloj.yml")
    assert flujo["permissions"] == {"actions": "write", "contents": "read"}
    pasos = {p.get("name"): p for p in flujo["jobs"]["relevo"]["steps"]}
    decidir = pasos["Decidir qué toca"]["run"]
    assert 'mensajes.json" || echo null' in decidir and 'respaldos.json" || echo null' in decidir
    diaria = pasos["Pedir la búsqueda diaria"]
    assert diaria["env"]["SEGUNDA"] == "${{ steps.decidir.outputs.segunda }}" and 'pasada="$pasada"' in diaria["run"]
    otros = pasos["Pedir los borradores y la copia semanal"]
    assert otros["continue-on-error"] is True
    assert "gh workflow run mensajes.yml" in otros["run"] and "gh workflow run respaldo.yml" in otros["run"]
    bodega = _flujo("bodega.yml")
    entrada = bodega[True]["workflow_dispatch"]["inputs"]["pasada"]
    assert entrada["type"] == "choice" and entrada["default"] == "manual"
    assert set(entrada["options"]) <= set(arranque.PASADAS_PEDIDAS)
    decidir = next(p for p in bodega["jobs"]["bodega"]["steps"] if p.get("id") == "decidir")["run"]
    paso = next(p for p in bodega["jobs"]["bodega"]["steps"] if p.get("id") == "decidir")
    assert paso["env"]["PASADA"] == "${{ inputs.pasada }}" and '--pasada "$PASADA"' in decidir

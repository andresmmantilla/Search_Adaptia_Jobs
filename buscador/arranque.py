"""Arranque de la búsqueda diaria (18 nov). Ese día GitHub no lanzó ningún horario programado durante horas y la
búsqueda de las 6:30 de Bogotá no corrió. Aquí se responde, con una sola regla, «¿cuántas búsquedas diarias terminaron
hoy?», leyendo el registro de entregas (trabajo/metricas_entrega.json: solo fechas y conteos, sin datos de clientes):

- bodega.yml: cada horario dice qué pasada es (HORARIOS) y `--horario` imprime ejecutar=true/false;
- la «Captura horaria» (trabajo «vigia»): `--vigia` imprime lanzar=true/false para lanzar bodega.yml una vez;
- el «Reloj» (contrato v51, reloj.yml): desde el 17 nov GitHub solo dispara los horarios de este repositorio cada 8 a
  12 horas, pero lo que se pide (workflow_dispatch) arranca al momento. El reloj es una cadena de relevos: cada uno
  espera con el temporizador del entorno `reloj`, pide el siguiente y lanza lo que toque. `--reloj` imprime
  actuar/seguir/captura/diaria; `--reloj-vivo` imprime revivir=true/false para quien deba reanudar la cadena;
- el «Vigía de avisos» (P-13.1, vigia.yml; no es el vigía de la captura horaria): `--avisos` imprime avisos=true/false
  para que el Reloj lo pida una vez al día, y atrasado=true/false (P-18.6): si lleva más de 2 días sin terminar bien,
  el Reloj lo pide a cualquier hora y deja un aviso en su registro, para que el silencio nunca parezca «todo bien»;
- P-18.1 (29 nov): el Reloj pide también la SEGUNDA pasada (bodega.yml con `pasada=segunda`, que `--horario`/`--pasada`
  decide con la misma regla que el horario de las 8:30), el respaldo de borradores (mensajes.yml) y la copia semanal
  (respaldo.yml): sus horarios también llegan con horas de retraso. Un horario tardío ya no trabaja fuera de su ventana;
- P-18.2 (29 nov, degradación elegante): cada búsqueda completa que termina bien en la rama principal marca su commit
  con la etiqueta `ultima-buena` (bodega.yml). Si la de hoy termina en AVERÍA con otro código, el siguiente intento del
  día (la segunda pasada, o UN reintento si hoy solo hay esa corrida fallida) se pide con `--ref ultima-buena`, salvo
  que desde esa versión hayan cambiado las migraciones o el formato del estado privado (`version_para_reintento`).
- P-18.7 (29 nov, «Repo vivo»): GitHub apaga los horarios de un repositorio público tras 60 días sin actividad. El flujo
  repo-vivo.yml (días 1 y 15) pone la marca de fecha si el último commit de la rama principal tiene más de 20 días
  (`hace_falta_marca`); el Reloj lo pide si pasaron más de 25 y como mucho una vez al día (`toca_repo_vivo`).
- P-21.15 (30 nov, decisión de Oscar): la SEGUNDA pasada (la del Reloj y la de los horarios de las 8:30 y 9:30) busca
  SOLO para quienes siguen bajo su meta: va con `enfoque=faltantes` (`ENFOQUE_SEGUNDA`, `enfoque_de`). Si nadie va
  bajo su meta, bodega.yml no la hace (paso «Decidir», `panel.ejecutor --faltan-hoy`). La primera, el reintento tras
  una avería y lo pedido a mano siguen con el enfoque de siempre.
- P-21.16 (30 nov): «meta cumplida» del registro es POR CARGO; una persona puede ir bajo su meta en un cargo que
  cumple. Por eso esa marca ya no frena la segunda: el Reloj la pide igual (`toca_segunda`) y bodega.yml la deja
  correr con `cargos_cumplidos=true`: busca solo si `panel.ejecutor --faltan-hoy` dice que alguien sigue bajo su meta
  (la misma regla que «Buscar ahora → Solo los que van bajos»); si nadie o no se sabe, no busca.

- P-18.8 (29 nov, horarios vivos): GitHub no dice si el commit de «Repo vivo» cuenta como actividad. Por eso el Reloj y
  el Vigía leen el estado REAL de los flujos (`gh workflow list --all --json path,state`) y reactivan solos los que
  están en `disabled_inactivity` (`reactivar_flujos`, API «Enable a workflow»). Jamás uno `disabled_manually`: solo
  avisan si es de los clave. El Reloj reactiva a todos (también al Vigía, y a sí mismo si lo encuentra apagado
  mientras corre) y el Vigía también (al Reloj y a los demás), así ninguno depende solo de sí mismo.

Las capturas horarias que completan el lote (v43) escriben el registro con `pasadas` sin sumar: no cuentan."""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

BOGOTA = timezone(timedelta(hours=-5))
# Hora de Bogotá (hora, minuto) entre las que se puede pedir la búsqueda diaria de hoy.
DIARIA_DESDE = (6, 30)   # el Reloj (v51)
VIGIA_DESDE = (7, 0)     # el vigía no actúa antes: la principal (6:30) y su respaldo de las 7:15 pueden arrancar
DIARIA_HASTA = (19, 0)   # más tarde ya no se empieza: terminaría de noche y cerca del cambio de día
# Segunda pasada (P-18.1): desde las 8:30 (la primera de las 6:30 tarda ~100–120 min) y antes de las 12:00. Más tarde
# terminaría pasadas las 2 p. m., cuando el operador ya mandó los mensajes de la mañana; lo que falte a esa hora se
# completa con «Buscar ahora» (a mano, siempre trabaja). Vale igual para el horario y para lo que pide el Reloj.
SEGUNDA_DESDE = (8, 30)
SEGUNDA_HASTA = (12, 0)

# Reloj (v51)
ESPERA_MINIMA = 20       # minutos; un relevo que esperó menos corre en un entorno sin temporizador: no sigue
CADA_CAPTURA = 55        # minutos entre capturas horarias (el relevo llega cada 30)
AVISOS_DESDE = (10, 30)  # Vigía de avisos (P-13.1): la Bodega de las 6:30 y su segunda pasada ya terminaron
VIGIA_ATRASO = 48        # horas (P-18.6): un Vigía de avisos que no termina bien en 2 días se pide a cualquier hora
MAX_PEDIDAS = 3          # veces que el Reloj pide la búsqueda diaria en un día si GitHub la cancela en la cola
MENSAJES_DESDE = (10, 15)  # respaldo de borradores (mensajes.yml), su hora de siempre
# Copia semanal (respaldo.yml): su horario es el domingo a las 5:41 de Bogotá y llega hasta ~12 h tarde (17:41), así
# que nunca el lunes: el Reloj solo la pide el lunes, cuando ese horario ya no puede llegar y salir doble.
LUNES = 0
RESPALDO_DESDE = (6, 0)
# P-18.7: días sin commit en la rama principal a partir de los cuales el flujo «Repo vivo» pone su marca (20) y el Reloj
# lo pide por su cuenta (25, por si su propio horario se apagó). Muy por debajo de los 60 de GitHub y de los 30 del Vigía.
DIAS_MARCA = 20
DIAS_MARCA_RELOJ = 25
FALLO_CORTO = 15           # minutos: una corrida más corta no llegó a buscar (falló instalando o no le tocaba)

# P-18.2: la última versión buena es una etiqueta git que mueve bodega.yml («Marcar la última versión buena») tras
# cada búsqueda completa que termina COMPLETA o CORTA en la rama principal. Una Bodega pedida con `--ref ultima-buena`
# sale en GitHub con la etiqueta como rama (`con_version_anterior` la cuenta como de la rama principal).
MARCA_BUENA = "ultima-buena"
FALLO = frozenset({"failure", "timed_out", "startup_failure"})  # en rojo: AVERÍA o el flujo no pudo correr
# Si desde la versión buena cambió algo de esto, no se vuelve a ella: un código viejo contra una base o un estado
# privado nuevos puede dañar datos. Son la carpeta que aplica «Preparar Supabase» y el formato de `estado_trabajo`.
ESQUEMA = ("supabase/migraciones/", "buscador/estado_privado.py")

# P-21.15: la segunda pasada busca solo para quienes siguen bajo su meta (panel/ejecutor.py, contrato v45/v47).
ENFOQUE_SEGUNDA = "faltantes"
ENFOQUE_COMPLETO = "completo"

# Horario de bodega.yml → pasada. Un horario que no esté aquí es un error (no trabaja a ciegas).
HORARIOS = {
    "30 11 * * *": "primera",            # 6:30 de Bogotá
    "15 12 * * *": "primera",            # respaldo
    "50 12 * * *": "primera",            # respaldo
    "30 13 * * *": "segunda",            # 8:30 de Bogotá
    "30 14 * * *": "segunda-respaldo",   # 9:30 de Bogotá
}


def hoy_bogota(ahora=None):
    return (ahora or datetime.now(timezone.utc)).astimezone(BOGOTA).date().isoformat()


def leer_dia(trabajo, hoy):
    """El registro de hoy, o None si no existe o no se puede leer."""
    try:
        dia = json.loads((Path(trabajo) / "metricas_entrega.json").read_text(encoding="utf-8")).get(hoy)
    except (OSError, ValueError, AttributeError):
        return None
    return dia if isinstance(dia, dict) else None


def busquedas_diarias(dia):
    """Búsquedas diarias que terminaron la entrega del día. Un registro anterior al 18 nov (sin el campo) cuenta 1."""
    if not isinstance(dia, dict):
        return 0
    try:
        return int(dia.get("pasadas", 1) or 0)
    except (TypeError, ValueError):
        return 1


def falta_completar(dia):
    """Segunda pasada de la mañana: si la de hoy no cumplió la meta, no confirmó Supabase o no corrió."""
    return not (isinstance(dia, dict) and dia.get("meta_cumplida") and dia.get("registro_confirmado")
                and not dia.get("pendientes_supabase"))


# input `pasada` de bodega.yml → pasada. «reintento» (P-18.2, lo pide el Reloj tras una AVERÍA) sigue la regla de la
# primera: solo trabaja si hoy no terminó ninguna búsqueda diaria y antes de las 7:00 p. m.
PASADAS_PEDIDAS = {"": "", "manual": "", "segunda": "segunda", "reintento": "primera"}


def _hora(instante=None):
    local = (instante or datetime.now(timezone.utc)).astimezone(BOGOTA)
    return local.hour, local.minute


def pasada_de(horario, pasada=""):
    """«primera», «segunda», «segunda-respaldo» o "" (a mano) según el horario que lanzó bodega.yml o el input
    `pasada` de quien la pidió. Un horario o una pasada desconocidos son un error (no trabaja a ciegas)."""
    if horario:
        if horario not in HORARIOS:
            raise ValueError(f"Horario sin pasada en buscador/arranque.py: {horario!r}")
        return HORARIOS[horario]
    if pasada in PASADAS_PEDIDAS:
        return PASADAS_PEDIDAS[pasada]
    raise ValueError(f"Pasada desconocida en buscador/arranque.py: {pasada!r}")


SEGUNDAS = frozenset({"segunda", "segunda-respaldo"})


def registro_al_dia(dia):
    """P-21.15: ¿la entrega de hoy quedó confirmada en Supabase, sin pendientes? Solo entonces una segunda pasada en la
    que nadie sigue bajo su meta puede no trabajar: si no, corre igual, porque también reintenta lo pendiente."""
    return (isinstance(dia, dict) and bool(dia.get("registro_confirmado"))
            and not dia.get("pendientes_supabase"))


def es_segunda(horario, pasada=""):
    return pasada_de(horario, pasada) in SEGUNDAS


def enfoque_de(horario, pasada="", pedido=""):
    """P-21.15: el enfoque con que corre esta Bodega. La segunda pasada (horario de las 8:30/9:30 o `pasada=segunda`)
    va SIEMPRE enfocada en quienes siguen bajo su meta, aunque llegue `enfoque=completo` (el valor por defecto del
    input). Las demás, con lo pedido (`completo` en un horario, sin inputs)."""
    if es_segunda(horario, pasada):
        return ENFOQUE_SEGUNDA
    return pedido or ENFOQUE_COMPLETO


def hace_falta_pasada(dia, horario, pasada="", ahora=None, corridas=None, rama="", consulta_por_persona=False):
    """`horario`: el cron que lanzó bodega.yml; `pasada`: el input del mismo nombre si la pidió alguien (el Reloj pide
    «segunda» o «reintento»). Sin ninguno de los dos = a mano, que siempre trabaja.
    La primera que piden el Reloj y el vigía va con «reintento» (2 dic): no repite una que ya terminó.
    - primera (6:30 y sus respaldos, o «reintento»): solo si hoy no terminó ninguna búsqueda diaria (así una de las 6:30
      que GitHub lanza tarde no repite la que ya hizo un respaldo) y entre las 6:30 y las 7:00 p. m., como el Reloj;
    - segunda (8:30, su respaldo de las 9:30 o pedida): si falta completar, si hoy terminaron menos de dos (nunca una
      tercera) y solo entre las 8:30 y las 12:00. Con 8 a 12 h de retraso el horario ya no trabaja por la tarde.
    - P-18.2: un HORARIO no trabaja si hoy ya terminó en rojo una Bodega de la rama principal o de la versión anterior
      (`corridas`, la lista de `gh run list`; sin lista, como antes): tras un rojo, el siguiente intento lo decide el
      Reloj, con la última versión buena si se puede, y nunca hay un tercero. Así un respaldo que esperaba en la cola
      no repite el código que acaba de fallar.
    - P-21.16: con `consulta_por_persona` (quien llama pregunta después al panel por persona: bodega.yml con
      `--enfoque`), la meta por cargo ya no frena la segunda: lo decide el panel por persona."""
    pasada = pasada_de(horario, pasada)
    if not pasada:
        return True
    if horario and hoy_en_rojo(corridas, rama, ahora):
        print("::notice::Hoy ya terminó en rojo una búsqueda: el siguiente intento lo pide el Reloj (P-18.2).",
              file=sys.stderr)
        return False
    hechas, hora = busquedas_diarias(dia), _hora(ahora)
    if pasada == "primera":
        return hechas == 0 and DIARIA_DESDE <= hora < DIARIA_HASTA
    return (SEGUNDA_DESDE <= hora < SEGUNDA_HASTA and hechas < 2
            and (consulta_por_persona or falta_completar(dia)))


def _instante(texto):
    try:
        return datetime.fromisoformat(str(texto).replace("Z", "+00:00"))
    except ValueError:
        return None


def _fecha_bogota(texto):
    instante = _instante(texto)
    return hoy_bogota(instante) if instante else None


def hace_falta_lanzar(dia, corridas, rama, ahora=None):
    """Vigía (trabajo de la «Captura horaria»): la misma regla que el Reloj (`toca_diaria`), pero desde las 7:00 de
    Bogotá y sin insistir: si hoy ya se pidió una vez (a mano, por el vigía o por el Reloj), no pide otra."""
    return toca_diaria(dia, corridas, rama, ahora, desde=VIGIA_DESDE, max_pedidas=1)


def _numero(valor):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return 0


def _de_la_rama(corridas, rama):
    """Las corridas de la rama principal, o None si la lista no se pudo leer (no se decide a ciegas)."""
    if not isinstance(corridas, (list, tuple)) or not rama:
        return None
    return [c for c in corridas if isinstance(c, dict) and c.get("headBranch") == rama]


def _activa(c):
    """En cola, esperando su temporizador o corriendo. Una lista sin `status` (la del vigía antes de v51) se lee por
    `conclusion`, que GitHub deja vacía hasta que la corrida termina."""
    return c["status"] != "completed" if "status" in c else not c.get("conclusion")


def relevo(yo, relojes, rama, ahora=None):
    """¿Qué hace este relevo del reloj? Devuelve (actuar, seguir, motivo, falta_temporizador).
    - actuar: puede pedir la captura o la búsqueda que toque;
    - seguir: pide el siguiente relevo. De los relevos vivos (esperando o corriendo) sigue solo el de número más
      alto: así nunca se retiran todos a la vez y, si llegan a quedar dos cadenas, en la ronda siguiente queda una.
    Sin su propio registro, fuera de la rama principal o sin haber esperado (entorno sin temporizador: la cadena
    giraría sin pausa) no hace nada."""
    ahora = ahora or datetime.now(timezone.utc)
    lista = _de_la_rama(relojes, rama)
    mio = next((c for c in lista or [] if str(c.get("databaseId")) == str(yo)), None)
    creada = _instante(mio.get("createdAt")) if mio else None
    if creada is None:
        return False, False, "No se pudo leer este relevo en la rama principal: no se hace nada a ciegas.", False
    if (ahora - creada).total_seconds() < ESPERA_MINIMA * 60:
        return (False, False, "El entorno «reloj» no tiene su temporizador de espera (30 minutos): el reloj no "
                "sigue. Ver docs/ACTIVAR_RELOJ.md.", True)
    if any(_activa(c) and _numero(c.get("databaseId")) > _numero(yo) for c in lista):
        return True, False, "Hay un relevo del reloj más reciente en marcha: este no pide el siguiente.", False
    return True, True, "Relevo en hora: pide el siguiente.", False


def toca_captura(capturas, diarias, rama, ahora=None):
    """Captura horaria: si no hay una búsqueda diaria ni otra captura en marcha (una en cola cancelaría a la otra) y
    la última captura que no se canceló empezó hace `CADA_CAPTURA` minutos o más. Devuelve (lanzar, motivo)."""
    ahora = ahora or datetime.now(timezone.utc)
    capturas, diarias = _de_la_rama(capturas, rama), _de_la_rama(diarias, rama)
    if capturas is None or diarias is None:
        return False, "No se pudo leer la lista de corridas: no se pide la captura a ciegas."
    if any(_activa(c) for c in diarias):
        return False, "Hay una búsqueda diaria en marcha: ella ya captura."
    if any(_activa(c) for c in capturas):
        return False, "Ya hay una captura en marcha."
    hechas = [i for i in (_instante(c.get("createdAt")) for c in capturas if c.get("conclusion") != "cancelled") if i]
    if hechas and (ahora - max(hechas)).total_seconds() < CADA_CAPTURA * 60:
        return False, "La última captura es de hace menos de una hora."
    return True, "Toca la captura de esta hora."


def _cancelada_sin_empezar(c):
    """GitHub la quitó de la cola antes de que empezara: se puede volver a pedir. Una que se cortó en marcha (tope de
    tiempo, o alguien la canceló) también termina como `cancelled`: reloj.yml lo distingue mirando si su trabajo llegó
    a tener pasos y lo anota en `empezo`. Sin ese dato (la lista del vigía) vale lo de antes: no empezó."""
    return c.get("conclusion") == "cancelled" and c.get("empezo") is not True


def _horario_en_verde(c):
    """Un horario que terminó bien. Si hoy no hay ninguna búsqueda registrada, no buscó: llegó fuera de su ventana, decidió
    `ejecutar=false` y terminó en verde (2 dic: los cinco de ese día, y el Reloj creyó que la búsqueda ya había corrido)."""
    return c.get("event") == "schedule" and c.get("conclusion") == "success"


def toca_diaria(dia, diarias, rama, ahora=None, desde=DIARIA_DESDE, max_pedidas=MAX_PEDIDAS):
    """¿Se pide ahora la búsqueda diaria? Una sola regla para el Reloj y el vigía. Entre `desde` y `DIARIA_HASTA` (hora
    de Bogotá), si hoy no terminó ninguna y en la rama principal no hay una de hoy en marcha ni que haya corrido (bien,
    mal o cortada a medias: esas se revisan, no se repiten solas). Una que GitHub canceló en la cola antes de empezar
    no cuenta, pero no se pide más de `max_pedidas` veces al día. Tampoco cuenta un horario que terminó en verde sin
    buscar (`_horario_en_verde`). Devuelve (lanzar, motivo)."""
    ahora = ahora or datetime.now(timezone.utc)
    local = ahora.astimezone(BOGOTA)
    if (local.hour, local.minute) < desde:
        return False, "Aún es temprano: los horarios de la mañana pueden arrancar todavía."
    if (local.hour, local.minute) >= DIARIA_HASTA:
        return False, "Ya es tarde para empezar la búsqueda de hoy; si hace falta, se pide con «Buscar ahora»."
    lista = _de_la_rama(diarias, rama)
    if lista is None:
        return False, "No se pudo leer la lista de corridas o la rama principal: no se lanza nada a ciegas."
    if busquedas_diarias(dia) > 0:
        return False, "La búsqueda diaria de hoy ya terminó."
    hoy = hoy_bogota(ahora)
    de_hoy = [c for c in lista if _fecha_bogota(c.get("createdAt", "")) == hoy]
    if any(_activa(c) for c in de_hoy):
        return False, "La búsqueda diaria de hoy ya está en marcha."
    if any(not _cancelada_sin_empezar(c) and not _horario_en_verde(c) for c in de_hoy):
        return False, "La búsqueda diaria de hoy ya corrió; si falló o se cortó, se revisa antes de repetirla."
    if sum(c.get("event") == "workflow_dispatch" for c in de_hoy) >= max_pedidas:
        return False, "Hoy ya se pidió la búsqueda diaria (a mano, por el vigía o por el Reloj): no se insiste."
    return True, "Es la hora de la búsqueda diaria y hoy no ha corrido: se pide ahora."


def _de_hoy(lista, ahora):
    hoy = hoy_bogota(ahora)
    return [c for c in lista if _fecha_bogota(c.get("createdAt", "")) == hoy]


def _corta(c):
    """Una corrida que terminó en menos de `FALLO_CORTO` minutos (de `startedAt` a `updatedAt`) no llegó a buscar:
    falló al instalar o al decidir, o decidió que no tocaba. La espera en la cola cuenta
    como duración: una vacía que esperó mucho parece larga. Sin esas fechas se cuenta como intento (lo prudente)."""
    inicio, fin = _instante(c.get("startedAt", "")), _instante(c.get("updatedAt", ""))
    return bool(inicio and fin) and (fin - inicio).total_seconds() < FALLO_CORTO * 60


def _intento(c):
    """¿Cuenta como segunda pasada intentada? Empezó y se pidió (Reloj o «Buscar ahora»), o es un horario que terminó
    mal tras buscar. Un horario que terminó bien con una sola pasada hecha no trabajó (respaldo tardío)."""
    if _cancelada_sin_empezar(c):
        return False
    if c.get("event") == "workflow_dispatch":
        return True
    return c.get("conclusion") != "success" and not _corta(c)


def toca_segunda(dia, diarias, rama, ahora=None, capturas=()):
    """¿Pide ahora el Reloj la SEGUNDA pasada (P-18.1)? Entre `SEGUNDA_DESDE` y `SEGUNDA_HASTA`, si hoy terminó
    exactamente una búsqueda diaria, en la rama principal no hay una Bodega ni una captura en marcha o en cola (la
    segunda en espera la cancelaría, o la cancelaría a ella), y hoy no se intentó ya una segunda (`_intento`, entre las corridas creadas desde las 8:30 sin contar la primera pasada). Las que GitHub
    canceló en la cola no cuentan, pero no se pide más de `MAX_PEDIDAS` veces. Tampoco si hoy ya se reintentó tras
    una búsqueda en rojo (P-18.2: como mucho un intento más después de una AVERÍA). Devuelve (lanzar, motivo).
    P-21.16: ya no se frena porque cada CARGO llegó a su meta (`falta_completar`): una persona puede seguir bajo la suya
    en un cargo que cumple. Se pide igual y la Bodega decide por persona (`--faltan-hoy`); si
    nadie va bajo, termina en verde sin buscar y cuenta como intento (`_intento`): no se vuelve a pedir."""
    ahora = ahora or datetime.now(timezone.utc)
    if not SEGUNDA_DESDE <= _hora(ahora) < SEGUNDA_HASTA:
        return False, "Fuera de la ventana de la segunda pasada (8:30 a 12:00 de Bogotá)."
    lista = _de_la_rama(diarias, rama)
    if lista is None:
        return False, "No se pudo leer la lista de corridas o la rama principal: no se pide a ciegas."
    if busquedas_diarias(dia) != 1:
        return False, "Hoy no hay exactamente una búsqueda diaria terminada: no toca la segunda."
    if any(_activa(c) for c in lista):
        return False, "Hay una Bodega en marcha o en cola."
    capturas = _de_la_rama(capturas, rama)
    if capturas is None or any(_activa(c) for c in capturas):
        return False, "Hay una captura en marcha o no se pudo leer su lista: se pide en el relevo siguiente."
    de_hoy = sorted((c for c in _de_hoy(lista, ahora) if _instante(c.get("createdAt", ""))),
                    key=lambda c: _instante(c["createdAt"]))
    # La primera de hoy que llegó a empezar es la primera pasada: si fue antes de las 8:30 ya queda fuera por la hora.
    # Un horario en verde que no buscó (llegó fuera de su ventana) no es la primera pasada.
    primera = next((c for c in de_hoy if not _cancelada_sin_empezar(c)
                    and not (_horario_en_verde(c) and _corta(c))), None)
    candidatas = [c for c in de_hoy if c is not primera and _hora(_instante(c["createdAt"])) >= SEGUNDA_DESDE]
    if any(_intento(c) for c in candidatas):
        return False, "Hoy ya se intentó la segunda pasada; si falló o se cortó, se revisa antes de repetirla."
    if sum(c.get("event") == "workflow_dispatch" for c in candidatas) >= MAX_PEDIDAS:
        return False, "Hoy ya se pidió la segunda pasada varias veces: no se insiste."
    if _reintentada(de_hoy):
        return False, "Hoy ya se reintentó tras una búsqueda en rojo: no hay otro intento."
    if not falta_completar(dia):
        return True, ("Cada cargo llegó a su meta, pero puede haber personas bajo la suya: se pide la segunda y la "
                      "Bodega decide por persona (P-21.16).")
    return True, "La búsqueda de hoy quedó corta: se pide la segunda pasada."


# ---------------------------------------------------------------- P-18.2: volver a la última versión buena
def con_version_anterior(diarias, rama, buena=""):
    """Las Bodegas pedidas con `--ref ultima-buena` salen en GitHub con la etiqueta como rama: son la búsqueda de hoy,
    así que cuentan como de la rama principal (para no pedir otra encima) y llevan `anterior=True`. Por si GitHub
    mostrara la etiqueta de otra forma, también cuenta cualquiera de otra rama con el commit de la marca (lo prudente:
    de más, nunca de menos, para que el reintento no se repita)."""
    if not isinstance(diarias, (list, tuple)) or not rama:
        return diarias
    return [dict(c, headBranch=rama, anterior=True)
            if isinstance(c, dict) and c.get("headBranch") != rama
            and (c.get("headBranch") == MARCA_BUENA or (buena and c.get("headSha") == buena))
            else c for c in diarias]


def hoy_en_rojo(corridas, rama, ahora=None):
    """¿Terminó hoy en rojo una Bodega de la rama principal o de la versión anterior? Sin lista o sin rama, no."""
    lista = _de_la_rama(con_version_anterior(corridas, rama), rama)
    return bool(lista) and bool(_fallidas(_de_hoy(lista, ahora or datetime.now(timezone.utc))))


def _por_fecha(lista):
    return sorted((c for c in lista if _instante(c.get("createdAt", ""))), key=lambda c: _instante(c["createdAt"]))


def _fallidas(de_hoy):
    """Las de hoy que terminaron en rojo, en orden."""
    return [c for c in _por_fecha(de_hoy) if not _activa(c) and c.get("conclusion") in FALLO]


def _reintentada(de_hoy):
    """¿Hoy ya hubo un intento pedido después de una búsqueda en rojo (el reintento o la segunda del Reloj, o «Buscar
    ahora»)? Uno que GitHub quitó de la cola no cuenta."""
    fallidas = _fallidas(de_hoy)
    if not fallidas:
        return False
    desde = _instante(fallidas[0]["createdAt"])
    return any(c.get("event") == "workflow_dispatch" and not _cancelada_sin_empezar(c)
               and _instante(c["createdAt"]) > desde for c in _por_fecha(de_hoy))


def cambia_esquema(cambios):
    """¿Algún archivo cambiado desde la versión buena es de las migraciones o del formato del estado privado?"""
    return any(str(r).strip().replace("\\", "/").startswith(ESQUEMA) for r in cambios)


def version_para_reintento(fallida, buena, cambios):
    """¿Con qué código va el siguiente intento tras una búsqueda en rojo? Devuelve (version, motivo):
    - «anterior»: la de la marca `ultima-buena` (la nueva falló y la base y el estado privado no cambiaron desde ella);
    - «actual»: la rama principal, como hasta ahora, y se avisa: desde la buena cambiaron las migraciones o el formato
      del estado privado (`ESQUEMA`), o no se pudo comparar (`cambios` None): volver atrás podría dañar datos;
    - «ninguna»: no hay a dónde volver: no hay marca, no se sabe qué commit falló o falló el mismo de la marca (no es
      un cambio de código).
    `fallida`: commit de la corrida en rojo; `buena`: commit de la marca; `cambios`: archivos distintos entre la
    marca y la rama principal de hoy (la base ya tiene lo que esta aplicó)."""
    if not buena:
        return "ninguna", "Todavía no hay una versión buena marcada: no se vuelve atrás."
    if not fallida:
        return "ninguna", "No se sabe con qué versión falló la búsqueda: no se vuelve atrás."
    if fallida == buena:
        return "ninguna", "Falló la misma versión que la última vez terminó bien: no es un cambio de código."
    if cambios is None:
        return "actual", ("No se pudo comparar con la versión anterior: no se vuelve atrás; se reintenta con la "
                          "versión actual.")
    if cambia_esquema(cambios):
        return "actual", ("Desde la versión anterior cambiaron las migraciones o el formato del estado privado: no se "
                          "vuelve atrás (un código viejo contra una base nueva puede dañar datos); se reintenta con la "
                          "versión actual.")
    return "anterior", "La versión nueva terminó en avería: se reintenta con la versión anterior, la última que funcionó."


def version_tras_averia(diarias, rama, ahora=None, buena="", cambios=None):
    """Para la segunda pasada: si la primera búsqueda de hoy que terminó en rojo corrió con el código nuevo,
    (version, motivo) de `version_para_reintento`; sin ninguna en rojo, («actual», "") como siempre."""
    lista = _de_la_rama(diarias, rama) or []
    fallidas = [c for c in _fallidas(_de_hoy(lista, ahora or datetime.now(timezone.utc))) if not c.get("anterior")]
    if not fallidas:
        return "actual", ""
    return version_para_reintento(fallidas[0].get("headSha"), buena, cambios)


def toca_reintento(dia, diarias, rama, ahora=None, buena="", cambios=None):
    """¿Pide el Reloj UN reintento de la búsqueda diaria (P-18.2)? Entre las 6:30 a. m. y las 7:00 p. m., si hoy no
    terminó ninguna, no hay una Bodega en marcha o en cola y la única que llegó a buscar hoy terminó en rojo. Tras un
    rojo SIEMPRE hay exactamente un reintento: con la última versión buena si el commit que falló es otro y volver
    atrás es seguro (`version_para_reintento`); si no (mismo commit, sin marca o con el esquema cambiado), con la rama
    principal, como reintento de un fallo pasajero (un portal caído, un tropiezo de GitHub o de Supabase). Si el
    reintento también falla, hoy son dos y no se pide nada más. Las que terminaron bien sin trabajar (horarios de
    respaldo) no cuentan: con 0 hechas hoy, ninguna en verde llegó a entregar. Devuelve (lanzar, motivo, version)."""
    ahora = ahora or datetime.now(timezone.utc)
    if not DIARIA_DESDE <= _hora(ahora) < DIARIA_HASTA:
        return False, "Fuera de la hora de la búsqueda diaria: no se reintenta.", "actual"
    lista = _de_la_rama(diarias, rama)
    if lista is None:
        return False, "No se pudo leer la lista de corridas: no se reintenta a ciegas.", "actual"
    lista = [c for c in lista if _instante(c.get("createdAt", ""))]
    if busquedas_diarias(dia) > 0:
        return False, "Hoy ya terminó una búsqueda diaria: no hace falta reintentar.", "actual"
    if any(_activa(c) for c in lista):
        return False, "Hay una Bodega en marcha o en cola.", "actual"
    de_hoy = _de_hoy(lista, ahora)
    intentos = [c for c in de_hoy if not _cancelada_sin_empezar(c) and c.get("conclusion") != "success"]
    if len(intentos) != 1 or intentos[0].get("conclusion") not in FALLO:
        return False, "Solo se reintenta cuando hoy hay exactamente una búsqueda, y en rojo.", "actual"
    fallida = intentos[0]
    if fallida.get("anterior"):
        return False, "La versión anterior también falló: hoy no hay más intentos.", "actual"
    if _reintentada(de_hoy):
        return False, "Hoy ya se reintentó tras la búsqueda en rojo: no se insiste.", "actual"
    # Aquí todo lo pedido después del rojo lo quitó GitHub de la cola sin empezar (si no, `_reintentada`): tope.
    desde = _instante(fallida["createdAt"])
    pedidas = [c for c in _por_fecha(de_hoy) if c.get("event") == "workflow_dispatch"
               and _instante(c["createdAt"]) > desde]
    if len(pedidas) >= MAX_PEDIDAS:
        return False, "Hoy ya se pidió el reintento varias veces: no se insiste.", "actual"
    version, motivo = version_para_reintento(fallida.get("headSha"), buena, cambios)
    if version == "ninguna":
        return True, f"{motivo} Se reintenta una vez con la versión actual (fallo pasajero).", "actual"
    return True, motivo, version


def toca_flujo(corridas, rama, ahora=None, *, desde, nombre, dia_semana=None, dias=1, ocupado=()):
    """Una regla para lo que el Reloj pide una vez (Vigía de avisos, borradores, copia semanal): desde la hora `desde`
    de Bogotá (y solo el `dia_semana` dado, si lo hay), si en la rama principal no hay uno en marcha ni uno que haya
    corrido en los últimos `dias` días (1 = hoy). Uno que GitHub canceló en la cola cuenta como no corrido
    (`_cancelada_sin_empezar`), pero no se pide más de `MAX_PEDIDAS` veces al día. `ocupado`: otras listas de corridas
    que deben haber terminado antes (p. ej. las de su misma cola `publicar`: la que espera en la cola se cancelaría);
    si alguna está en marcha se espera al relevo siguiente. Devuelve (lanzar, motivo)."""
    ahora = ahora or datetime.now(timezone.utc)
    local = ahora.astimezone(BOGOTA)
    if dia_semana is not None and local.weekday() != dia_semana:
        return False, f"Hoy no es el día de {nombre}."
    if (local.hour, local.minute) < desde:
        return False, f"Aún es temprano para {nombre} (desde las {desde[0]}:{desde[1]:02d} de Bogotá)."
    lista = _de_la_rama(corridas, rama)
    otras = [_de_la_rama(o, rama) for o in ocupado]
    if lista is None or any(o is None for o in otras):
        return False, f"No se pudo leer la lista de corridas para {nombre}: no se pide a ciegas."
    if any(_activa(c) for c in lista):
        return False, f"Ya está en marcha {nombre}."
    if any(_activa(c) for o in otras for c in o):
        return False, f"Hay otra corrida en marcha antes que {nombre}: se pide en el relevo siguiente."
    primer_dia = (local.date() - timedelta(days=dias - 1)).isoformat()
    recientes = [c for c in lista if (_fecha_bogota(c.get("createdAt", "")) or "") >= primer_dia]
    if any(not _cancelada_sin_empezar(c) for c in recientes):
        return False, f"Ya corrió {nombre}."
    if sum(c.get("event") == "workflow_dispatch" for c in _de_hoy(lista, ahora)) >= MAX_PEDIDAS:
        return False, f"Hoy ya se pidió {nombre} varias veces: no se insiste."
    return True, f"Toca {nombre}."


def toca_vigia(vigias, rama, ahora=None):
    """Vigía de avisos (P-13.1): una vez al día desde las 10:30 de Bogotá (`toca_flujo`)."""
    return toca_flujo(vigias, rama, ahora, desde=AVISOS_DESDE, nombre="el Vigía de avisos")


def vigia_atrasado(vigias, rama, ahora=None):
    """P-18.6: ¿lleva el Vigía de avisos más de `VIGIA_ATRASO` horas sin terminar bien en la rama principal? Sin Vigía
    nadie se entera de nada y el silencio parece «todo bien». Devuelve (pedir, atrasado, motivo): `pedir` si está
    atrasado, no hay uno en marcha y hoy no se pidió ya `MAX_PEDIDAS` veces (si falla siempre, no se insiste sin fin).
    Una lista que no se puede leer no se da por buena: atrasado=None (no se sabe) y no se pide a ciegas."""
    ahora = ahora or datetime.now(timezone.utc)
    lista = _de_la_rama(vigias, rama)
    if lista is None:
        return False, None, "No se pudo leer la lista del Vigía de avisos: no se sabe si está corriendo."
    desde = ahora - timedelta(hours=VIGIA_ATRASO)
    if any(c.get("conclusion") == "success" and (_instante(c.get("createdAt")) or desde) > desde for c in lista):
        return False, False, "El Vigía de avisos terminó bien en los últimos 2 días."
    if any(_activa(c) for c in lista):
        return False, True, "El Vigía de avisos lleva más de 2 días sin terminar bien; hay uno en marcha."
    if sum(c.get("event") == "workflow_dispatch" for c in _de_hoy(lista, ahora)) >= MAX_PEDIDAS:
        return (False, True, "El Vigía de avisos lleva más de 2 días sin terminar bien y hoy ya se pidió varias "
                "veces: hay que mirar sus corridas en rojo (docs/SI_ALGO_FALLA.md#vigia-callado).")
    return True, True, "El Vigía de avisos lleva más de 2 días sin terminar bien: se pide ahora."


def toca_mensajes(mensajes, diarias, rama, ahora=None):
    """Respaldo de borradores (mensajes.yml): una vez al día desde las 10:15 de Bogotá y sin una Bodega en marcha (la
    segunda pasada prepara los suyos; este va después)."""
    return toca_flujo(mensajes, rama, ahora, desde=MENSAJES_DESDE, nombre="el respaldo de borradores",
                      ocupado=(diarias,))


def toca_respaldo(respaldos, diarias, capturas, rama, ahora=None):
    """Copia semanal (respaldo.yml): el lunes desde las 6:00 a. m. de Bogotá, si en los últimos 7 días no corrió (ni
    está en marcha o en cola). Su horario del domingo a las 5:41 llega hasta ~12 h tarde, pero nunca el lunes: así no
    sale doble (se guardan solo las 2 últimas: una doble borraría la de la semana anterior).
    Comparte la cola `publicar` con la Bodega y la captura."""
    return toca_flujo(respaldos, rama, ahora, desde=RESPALDO_DESDE, nombre="la copia semanal", dia_semana=LUNES,
                      dias=7, ocupado=(diarias, capturas))


def hace_falta_revivir(relojes, rama):
    """¿Hay que reanudar la cadena del reloj? Sí cuando no queda ningún relevo vivo en la rama principal."""
    lista = _de_la_rama(relojes, rama)
    if lista is None:
        return False, "No se pudo leer la lista de relevos: no se lanza nada a ciegas."
    if any(_activa(c) for c in lista):
        return False, "El reloj sigue en marcha."
    return True, "El reloj está parado: se reanuda."


def _antiguedad(fecha, ahora):
    """P-18.7: cuánto hace de `fecha` (ISO; sin zona horaria se toma como UTC), o None si no se puede leer."""
    instante = _instante(fecha) if fecha else None
    if instante is None:
        return None
    if instante.tzinfo is None:
        instante = instante.replace(tzinfo=timezone.utc)
    return ahora - instante


def hace_falta_marca(fecha_commit, ahora=None, dias=DIAS_MARCA):
    """P-18.7: ¿el último commit de la rama principal tiene MÁS de `dias` días (20 por defecto; con exactamente 20 aún
    no)? Una fecha ilegible no se da por buena: hace falta (poner la marca es inocuo; no ponerla, no). Devuelve
    (hace_falta, motivo)."""
    antiguedad = _antiguedad(fecha_commit, ahora or datetime.now(timezone.utc))
    if antiguedad is None:
        return True, "No se pudo leer la fecha del último commit: se pone la marca por prudencia."
    if antiguedad > timedelta(days=dias):
        return True, f"El último commit de la rama principal tiene más de {dias} días: se pone la marca."
    return False, f"Hay commits de los últimos {dias} días: no se hace nada."


def toca_repo_vivo(fecha_commit, repo_vivo, rama, ahora=None):
    """P-18.7: el Reloj pide el flujo «Repo vivo» si el último commit tiene más de `DIAS_MARCA_RELOJ` días (su horario
    también se apaga a los 60) y, como mucho, una vez al día (`toca_flujo`). Una fecha ilegible no se pide: el Vigía
    la avisa. Devuelve (lanzar, motivo)."""
    ahora = ahora or datetime.now(timezone.utc)
    antiguedad = _antiguedad(fecha_commit, ahora)
    if antiguedad is None:
        return False, "No se pudo leer la fecha del último commit: no se pide «Repo vivo» a ciegas."
    if antiguedad <= timedelta(days=DIAS_MARCA_RELOJ):
        return False, f"El último commit tiene {DIAS_MARCA_RELOJ} días o menos: «Repo vivo» no hace falta."
    return toca_flujo(repo_vivo, rama, ahora, desde=(0, 0), nombre="«Repo vivo»")


def marcar_revisado(texto, hoy):
    """P-18.7: el texto de datos/caducidades.yaml con la línea `revisado:` puesta en `hoy` (AAAA-MM-DD). Solo cambia esa
    línea. Sin la línea (o con más de una) no se toca nada y devuelve None."""
    lineas = texto.splitlines(keepends=True)
    posiciones = [i for i, linea in enumerate(lineas) if linea.startswith("revisado:")]
    if len(posiciones) != 1:
        return None
    vieja = lineas[posiciones[0]]
    fin = vieja[len(vieja.rstrip("\r\n")):]  # conserva su final de línea
    lineas[posiciones[0]] = f"revisado: {hoy}{fin}"
    return "".join(lineas)


# P-18.8: estados de un flujo en la API de GitHub («List repository workflows»: active, deleted, disabled_fork,
# disabled_inactivity, disabled_manually). Solo `disabled_inactivity` lo apagó GitHub; `disabled_manually` lo apagó una
# persona a propósito y no se toca nunca.
ACTIVO, INACTIVIDAD = "active", "disabled_inactivity"
CARPETA_FLUJOS = ".github/workflows/"
FLUJOS_CLAVE = frozenset({"bodega.yml", "reloj.yml", "vigia.yml", "respaldo.yml", "incremental.yml"})
_ARCHIVO = re.compile(r"[A-Za-z0-9_.-]+\.ya?ml")
_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


def _estados(flujos):
    """{archivo: estado} de `gh workflow list --all --json path,state`; solo los flujos de .github/workflows/."""
    salida = {}
    for f in flujos if isinstance(flujos, list) else []:
        if not isinstance(f, dict) or not isinstance(f.get("path"), str) or not f["path"].startswith(CARPETA_FLUJOS):
            continue
        archivo = f["path"][len(CARPETA_FLUJOS):]
        if _ARCHIVO.fullmatch(archivo):
            salida[archivo] = f.get("state")
    return salida


class ErrorReactivar(RuntimeError):
    """La API no aceptó la reactivación; solo lleva el estado HTTP, nunca el token."""


def reactivar_flujos(flujos, propio, habilitar):
    """P-18.8: reactiva con `habilitar(archivo)` (que lanza una excepción si no puede) cada flujo que GitHub apagó por
    inactividad, salvo `propio` si se da (quien corre esto no lo necesita: el Reloj y el Vigía pasan «», porque un
    relevo que corre mientras GitHub lo apaga sí puede reactivarse). Un flujo `disabled_manually` no se toca. Devuelve
    (reactivados, fallidos, apagados): `apagados` son los flujos clave que siguen apagados y que NO se reactivaron
    (a mano o con otro estado), para avisar. Cada reactivación deja una línea en el registro; solo salen nombres de
    archivo ya validados y el tipo del error, nunca el mensaje."""
    reactivados, fallidos, apagados = [], [], []
    for archivo, estado in sorted(_estados(flujos).items()):
        if archivo == propio or estado == ACTIVO:
            continue
        if estado == INACTIVIDAD:
            try:
                habilitar(archivo)
            except Exception as e:  # noqa: BLE001 — nunca se cae ni imprime el error: solo su tipo
                fallidos.append(archivo)
                print(f"::error::No se pudo reactivar «{archivo}», que GitHub apagó por inactividad "
                      f"({e if isinstance(e, ErrorReactivar) else type(e).__name__}).", file=sys.stderr)
            else:
                reactivados.append(archivo)
                print(f"::notice::Reactivado «{archivo}»: GitHub lo había apagado por inactividad.", file=sys.stderr)
        elif archivo in FLUJOS_CLAVE:
            apagados.append(archivo)
    return reactivados, fallidos, apagados


def habilitar_flujo(repo, token, archivo, abrir=urllib.request.urlopen):
    """«Enable a workflow»: PUT /repos/{repo}/actions/workflows/{archivo}/enable (204). Con el GITHUB_TOKEN del flujo
    pide `actions: write`. https://docs.github.com/en/rest/actions/workflows#enable-a-workflow"""
    if not _REPO.fullmatch(repo or "") or not token or not _ARCHIVO.fullmatch(archivo):
        raise ErrorReactivar("faltan GH_REPO o GH_TOKEN")
    pedido = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/actions/workflows/{archivo}/enable", method="PUT",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28"})
    try:
        with abrir(pedido, timeout=30) as r:
            estado = r.status
    except urllib.error.HTTPError as e:
        raise ErrorReactivar(f"HTTP {e.code}") from None
    except (urllib.error.URLError, OSError) as e:
        raise ErrorReactivar(type(e).__name__) from None
    if estado != 204:
        raise ErrorReactivar(f"HTTP {estado}")


def _leer_json(ruta):
    try:
        return json.loads(Path(ruta).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _si(valor):
    return "true" if valor else "false"


def _texto(ruta):
    try:
        return Path(ruta).read_text(encoding="utf-8")
    except OSError:
        return None


def _marca(carpeta):
    """buena.txt: el commit de `ultima-buena` (vacío si no existe); cambios.txt: los archivos distintos entre la marca
    y la rama principal (sin el archivo = no se pudo comparar)."""
    buena = (_texto(Path(carpeta) / "buena.txt") or "").strip()
    cambios = _texto(Path(carpeta) / "cambios.txt")
    return buena, None if cambios is None else [r.strip() for r in cambios.splitlines() if r.strip()]


def _reloj(carpeta, yo, rama, dia, ahora):
    """`--reloj CARPETA` con relojes.json, diarias.json y capturas.json (salidas de `gh run list --json …`), y
    mensajes.json y respaldos.json (si no se pudieron leer, esos dos no se piden), más buena.txt y cambios.txt
    (P-18.2, `_marca`). Todo se decide con un mismo instante."""
    nombres = ("relojes", "diarias", "capturas", "mensajes", "respaldos")
    relojes, diarias, capturas, mensajes, respaldos = (_leer_json(Path(carpeta) / f"{n}.json") for n in nombres)
    buena, cambios = _marca(carpeta)
    repo_vivo = _leer_json(Path(carpeta) / "repovivo.json")
    commit = (_texto(Path(carpeta) / "commit.txt") or "").strip()
    diarias = con_version_anterior(diarias, rama, buena)
    actuar, seguir, motivo, falta = relevo(yo, relojes, rama, ahora)
    print(f"::{'error' if falta else 'notice'}::{motivo}", file=sys.stderr)
    captura = diaria = segunda = reintento = captura_sin_diaria = borradores = copia = marca = False
    version = "actual"
    if actuar:
        diaria, motivo_diaria = toca_diaria(dia, diarias, rama, ahora)
        if not diaria:  # nunca tocan las dos: la primera pide 0 búsquedas hechas hoy y la segunda, 1
            segunda, motivo_segunda = toca_segunda(dia, diarias, rama, ahora, capturas)
            diaria, motivo_diaria = segunda, f"{motivo_diaria} Segunda pasada: {motivo_segunda}"
            if segunda:  # P-18.2: si la primera de hoy terminó en rojo, la segunda puede ir con la versión anterior
                version, motivo_version = version_tras_averia(diarias, rama, ahora, buena, cambios)
            else:  # el reintento pide 0 hechas hoy y la segunda, 1: tampoco tocan los dos
                reintento, motivo_version, version = toca_reintento(dia, diarias, rama, ahora, buena, cambios)
                diaria, motivo_diaria = reintento, f"{motivo_diaria} Reintento: {motivo_version}"
            if diaria and version == "anterior":
                print(f"::warning::{motivo_version} Versión anterior: {buena[:7]}.", file=sys.stderr)
            elif diaria and motivo_version:  # tras un rojo no se vuelve atrás: se avisa por qué
                print(f"::warning::{motivo_version}", file=sys.stderr)
        captura_sin_diaria, motivo_captura = toca_captura(capturas, diarias, rama, ahora)
        # Si toca la diaria no se pide la captura: en la cola del grupo solo cabe una en espera. `captura_sin_diaria`
        # es lo que se pide si la diaria no se pudo pedir (p. ej. su flujo está desactivado ese día).
        captura = captura_sin_diaria and not diaria
        print(f"::notice::Búsqueda diaria: {motivo_diaria}", file=sys.stderr)
        print(f"::notice::Captura horaria: {'Se pide la búsqueda diaria.' if diaria else motivo_captura}", file=sys.stderr)
        # Lo pedido en este relevo aún no sale en las listas: con una Bodega pedida, los borradores esperan al relevo
        # siguiente, y la copia semanal no entra en la cola `publicar` detrás de otra pedida (la cancelaría).
        borradores, motivo_borradores = toca_mensajes(mensajes, diarias, rama, ahora)
        copia, motivo_copia = toca_respaldo(respaldos, diarias, capturas, rama, ahora)
        if borradores and diaria:
            borradores, motivo_borradores = False, "Se acaba de pedir la Bodega: se piden en el relevo siguiente."
        if copia and (diaria or captura):
            copia, motivo_copia = False, "Se acaba de pedir otra corrida de su cola: se pide en el relevo siguiente."
        print(f"::notice::Borradores: {motivo_borradores}", file=sys.stderr)
        print(f"::notice::Copia semanal: {motivo_copia}", file=sys.stderr)
        marca, motivo_marca = toca_repo_vivo(commit, repo_vivo, rama, ahora)  # P-18.7
        print(f"::notice::Repo vivo: {motivo_marca}", file=sys.stderr)
    for nombre, valor in (("actuar", actuar), ("seguir", seguir), ("captura", captura), ("diaria", diaria),
                          ("segunda", segunda), ("reintento", reintento), ("anterior", diaria and version == "anterior"),
                          ("captura_sin_diaria", captura_sin_diaria),
                          ("mensajes", borradores), ("respaldo", copia), ("repo_vivo", marca),
                          ("falta_temporizador", falta)):
        print(f"{nombre}={_si(valor)}")
    # P-21.15: la segunda pasada se pide enfocada en quienes siguen bajo su meta; el reintento, como siempre (completo).
    print(f"enfoque={ENFOQUE_SEGUNDA if segunda else ENFOQUE_COMPLETO}")  # lo que pide «Pedir la búsqueda diaria»


def main(argv=None, ahora=None, habilitar=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--trabajo", default="", help="Carpeta trabajo/ de la rama publicado (no hace falta con --reloj-vivo)")
    modo = ap.add_mutually_exclusive_group(required=True)
    modo.add_argument("--horario", help="Cron que lanzó bodega.yml (vacío = a mano); imprime ejecutar=true/false")
    ap.add_argument("--pasada", default="", help="Con --horario vacío: el input `pasada` de bodega.yml (vacío o "
                    "«manual» = a mano, siempre trabaja; «segunda» = la regla de la segunda pasada; «reintento» = "
                    "la de la primera, P-18.2)")
    modo.add_argument("--vigia", metavar="CORRIDAS", help="JSON de gh run list; imprime lanzar=true/false")
    modo.add_argument("--reloj", metavar="CARPETA", help="Carpeta con relojes.json, diarias.json, capturas.json, "
                      "mensajes.json, respaldos.json, repovivo.json, commit.txt, buena.txt y cambios.txt; imprime actuar, seguir, captura, "
                      "diaria, segunda, reintento, anterior, captura_sin_diaria, mensajes, respaldo, repo_vivo y "
                      "falta_temporizador")
    modo.add_argument("--reloj-vivo", metavar="RELOJES", help="JSON de gh run list de reloj.yml; imprime revivir=…")
    modo.add_argument("--avisos", metavar="VIGIAS", help="JSON de gh run list de vigia.yml (Vigía de avisos); imprime "
                      "avisos=true/false y atrasado=true/false (P-18.6: más de 2 días sin terminar bien, o no se sabe)")
    modo.add_argument("--repo-vivo", metavar="FECHA_COMMIT", help="P-18.7: fecha ISO del último commit de la rama "
                      "principal; imprime hace_falta=true/false (más de 20 días). Con --marcar RUTA y hace_falta, "
                      "pone en ese archivo la línea `revisado:` con la fecha de hoy (UTC)")
    modo.add_argument("--reactivar", metavar="FLUJOS", help="P-18.8: JSON de `gh workflow list --all --json path,state`; "
                      "reactiva los flujos apagados por inactividad (nunca los apagados a mano) con GH_REPO y GH_TOKEN; "
                      "termina en rojo si alguno no se pudo reactivar")
    ap.add_argument("--propio", default="", help="Con --reactivar: el flujo que corre esto (no se reactiva a sí mismo)")
    ap.add_argument("--marcar", default="", help="Con --repo-vivo: datos/caducidades.yaml, para poner la marca")
    ap.add_argument("--rama", default="", help="Rama principal (con --vigia, --avisos y el reloj; vacía = no lanza)")
    ap.add_argument("--enfoque", default=None, help="P-21.15, con --horario: el input `enfoque` de bodega.yml (vacío "
                    "en un horario). Imprime además enfoque=… (`enfoque_de`) y consultar_meta=true/false (una segunda que trabaja: "
                    "bodega.yml mira si alguien sigue bajo su meta)")
    ap.add_argument("--corridas", default="", help="Con --horario: JSON de gh run list de bodega.yml (P-18.2: un "
                    "horario no trabaja si hoy ya terminó una en rojo; sin el archivo, como antes)")
    ap.add_argument("--yo", default="", help="Con --reloj: el número de esta corrida (GITHUB_RUN_ID)")
    args = ap.parse_args(argv)
    ahora = ahora or datetime.now(timezone.utc)
    if args.reactivar is not None:
        flujos = _leer_json(args.reactivar)
        if not isinstance(flujos, list):
            print("::warning::No se pudo leer el estado de los flujos: no se sabe si GitHub apagó alguno.", file=sys.stderr)
            return
        habilitar = habilitar or (lambda archivo: habilitar_flujo(os.environ.get("GH_REPO", ""),
                                                                  os.environ.get("GH_TOKEN", ""), archivo))
        reactivados, fallidos, apagados = reactivar_flujos(flujos, args.propio, habilitar)
        for archivo in apagados:
            print(f"::warning::«{archivo}» está apagado y no se reactiva solo (¿lo apagó una persona?).", file=sys.stderr)
        print(f"reactivados={','.join(reactivados)}")
        print(f"fallidos={','.join(fallidos)}")
        if fallidos:
            sys.exit(1)
        return
    if args.reloj_vivo is not None:
        revivir, motivo = hace_falta_revivir(_leer_json(args.reloj_vivo), args.rama)
        print(f"::notice::{motivo}", file=sys.stderr)
        print(f"revivir={_si(revivir)}")
        return
    if args.avisos is not None:
        vigias = _leer_json(args.avisos)
        lanzar, motivo = toca_vigia(vigias, args.rama, ahora)
        print(f"::notice::{motivo}", file=sys.stderr)
        pedir, atrasado, motivo_atraso = vigia_atrasado(vigias, args.rama, ahora)  # P-18.6
        print(f"::{'warning' if atrasado is not False else 'notice'}::{motivo_atraso}", file=sys.stderr)
        print(f"avisos={_si(lanzar or pedir)}")
        print(f"atrasado={_si(atrasado is not False)}")
        return
    if args.repo_vivo is not None:
        hace_falta, motivo = hace_falta_marca(args.repo_vivo, ahora)
        print(f"::notice::{motivo}", file=sys.stderr)
        if hace_falta and args.marcar:
            ruta = Path(args.marcar)
            with ruta.open(encoding="utf-8", newline="") as f:  # sin traducir los saltos de línea
                nuevo = marcar_revisado(f.read(), ahora.date().isoformat())
            if nuevo is None:
                print(f"::error::{ruta} no tiene una sola línea «revisado:»: no se pone la marca.", file=sys.stderr)
                sys.exit(1)
            ruta.write_text(nuevo, encoding="utf-8", newline="")
        print(f"hace_falta={_si(hace_falta)}")
        return
    dia = leer_dia(args.trabajo, hoy_bogota(ahora))
    if args.reloj is not None:
        return _reloj(args.reloj, args.yo, args.rama, dia, ahora)
    if args.vigia is not None:
        lanzar, motivo = hace_falta_lanzar(dia, _leer_json(args.vigia), args.rama, ahora)
        print(f"::notice::{motivo}", file=sys.stderr)
        print(f"lanzar={_si(lanzar)}")
        return
    corridas = _leer_json(args.corridas) if args.corridas else None
    # P-21.16: sin --enfoque (un bodega.yml anterior) no hay consulta por persona: se decide como antes, por cargo.
    consulta = args.enfoque is not None
    ejecutar = hace_falta_pasada(dia, args.horario, args.pasada, ahora, corridas, args.rama, consulta)
    print(f"ejecutar={_si(ejecutar)}")
    if args.enfoque is not None:  # P-21.15
        segunda = ejecutar and es_segunda(args.horario, args.pasada)
        print(f"enfoque={enfoque_de(args.horario, args.pasada, args.enfoque)}")
        print(f"consultar_meta={_si(segunda and registro_al_dia(dia))}")
        # P-21.16: todos los cargos cumplieron y la entrega quedó confirmada: solo busca si el panel dice que alguien
        # sigue bajo su meta; si no se sabe, gana la regla por cargo (no busca).
        print(f"cargos_cumplidos={_si(segunda and not falta_completar(dia))}")


if __name__ == "__main__":
    main()

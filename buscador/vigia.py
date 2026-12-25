"""Vigía de avisos (P-13.1, 28 nov): un solo canal para que los fallos y los límites le lleguen a UNA persona.

Hasta ahora ningún fallo le llegaba a nadie: no había ningún secreto `AVISO_*` y las corridas que lanza el Reloj tienen
como autor a `github-actions[bot]`, así que GitHub no avisa a ninguna persona. El Vigía no busca nada ni escribe en la
base: una vez al día (lo pide el Reloj, `arranque.toca_vigia`, y tiene un horario de respaldo) mira

- las últimas corridas de la Bodega, la Captura horaria, el Reloj y la Copia semanal en la rama principal: si la
  última terminó en rojo, si hace demasiado que no termina bien o si el flujo está desactivado;
- el tamaño de la base (`pg_database_size`, como `inventario.py`) y lo que ocupan las copias en el bucket `respaldos`
  (`almacen_respaldos.ocupado`) contra los límites del plan de Supabase (P-18.6, variable `SUPABASE_PLAN`, ver
  `inventario.PLANES`): 500 MB y 1 GB en el gratuito; 8 GB y 100 GB en Pro, donde pasarse cobra en vez de cortar;
- el archivo más grande de la rama `publicado` contra los 100 MB por archivo que admite GitHub;
- los días desde el último commit de `main` (GitHub apaga los horarios de un repo público a los 60 días sin
  actividad);
- `datos/caducidades.yaml`: fines de soporte y caducidad de claves (solo nombres y fechas, nunca valores). Una entrada
  con `si: clave_supabase_antigua` solo cuenta si `SUPABASE_SECRET_KEY` no es una `sb_secret_…` (P-18.6; el valor de
  la clave nunca se guarda ni se imprime);
- P-18.6: una fuente de la Bodega con 0 avisos y sin error en 3 búsquedas completas seguidas (`de_fuentes`, con el
  reporte agregado de la rama `publicado` y una memoria de cifras en la caché de Actions). P-21.33: también una fuente
  con error o bloqueada 2 días seguidos, y las partes de una fuente (cada sistema de «Portales de empresas» y los
  barridos remotos); lee `datos/salud_bodega_completa.json` (la Bodega completa, P-21.26) y, si aún no existe,
  `datos/salud_bodega.json`;
- P-18.8: el estado real de TODOS los flujos. Los que GitHub apagó por inactividad (`disabled_inactivity`) los
  reactiva solo (`arranque.reactivar_flujos`, API «Enable a workflow», permiso `actions: write`) y lo deja en el
  registro; uno `disabled_manually` no se toca y, si es de los clave, se avisa. Si no puede reactivar uno clave, aviso
  `reactivar_fallo`. El Reloj hace lo mismo con el Vigía, así ninguno depende solo de sí mismo;
- P-24.8: `posts_fallidos` de esa salud en 2 búsquedas completas seguidas (`de_posts_fallidos`).

Umbrales: aviso al 80 % y urgente al 95 %; 30 días sin commits; caducidades 180 días antes (soporte) o 30 (claves).

Avisa en GitHub, sin cuentas nuevas (decisión de Oscar, 28 nov): mantiene UN solo issue abierto «Atención: Adaptia»
(etiqueta `vigia`). Si entran avisos nuevos lo abre o le añade un comentario; solo menciona a la persona de la
variable de repositorio `AVISO_GITHUB_USUARIO` si hay un aviso URGENTE (P-24.2; sin la variable, no menciona a nadie y
lo dice en el registro). Si solo desaparecen avisos no comenta, y cuando todo vuelve a estar en orden lo cierra sin
comentario. Los mismos avisos de ayer no se repiten (`firma`).

**Privacidad:** el repo es PÚBLICO y el issue también. El texto se arma solo con plantillas fijas de este archivo (lista blanca
`PLANTILLAS`), cifras enteras, fechas `AAAA-MM-DD`, los nombres fijos de los flujos y el texto revisado de
`datos/caducidades.yaml`. Cada aviso termina con «Qué hacer: docs/SI_ALGO_FALLA.md#<ancla>» (P-18.3): el ancla sale
de `ANCLAS` (texto fijo) y solo admite letras minúsculas, cifras y guiones. Ningún mensaje de error, nombre de
cliente, lugar, cargo, URL ni valor de secreto entra nunca: `texto_seguro` comprueba cada línea contra la lista blanca
y, si una no encaja, la cambia por una genérica. Lo único que se añade después, en `cuerpo`, es fijo: la línea de
arriba con el enlace a la guía y los enlaces a sus secciones, armados con el GH_REPO validado.

Uso (vigia.yml): `python -m buscador.vigia --datos CARPETA`, con los JSON de `gh` que reúne el flujo.
"""
import argparse
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from typing import NamedTuple
import unicodedata

import requests
import yaml

from buscador import almacen_respaldos, inventario, migraciones, supabase
from buscador.arranque import (BOGOTA, _ARCHIVO, MARCA_BUENA, ErrorReactivar, _corta, _estados, _instante, _leer_json,
                               reactivar_flujos)

RAIZ = Path(__file__).resolve().parent.parent
CADUCIDADES = RAIZ / "datos" / "caducidades.yaml"
CONFIG = RAIZ / "datos" / "config.yaml"

AVISO, URGENTE = 0.80, 0.95
MIB = 1_048_576
LIMITE_PUBLICADO = 100 * 1_048_576       # GitHub rechaza el push de un archivo de más de 100 MiB
DIAS_SIN_COMMIT, DIAS_URGENTE_COMMIT = 30, 50  # GitHub apaga los horarios a los 60
ANTELACION = {"soporte": 180, "clave": 30}
URGENTE_DIAS = 30                        # una caducidad a 30 días o menos es urgente
FALLO = {"failure", "timed_out", "startup_failure"}
VENTANA_ROJO = 24                        # horas: un rojo de la Bodega que no tapó una búsqueda real posterior
ESPERA_STORAGE = 30                      # segundos por petición a Storage (el job tiene 15 minutos)

SOPORTE = "Avisa a soporte técnico con el enlace de este issue."
PRO = "Entra en Supabase → Organization → Billing y cambia el plan a Pro (o pide a soporte técnico el traspaso a la cuenta Pro del cliente)."
# P-18.6: en Pro, pasarse del espacio incluido no corta: Supabase cobra el exceso (o lo limita, con el tope de gasto).
EXCESO = "Avisa a soporte técnico con el enlace de este issue: hay que liberar espacio o aceptar el costo extra."


class Flujo(NamedTuple):
    archivo: str
    nombre: str           # el que se ve en GitHub → Actions
    horas: int            # sin terminar bien más de esto: «parado»
    seguidos: int         # rojos seguidos para avisar
    urgente: bool         # su rojo o su parada es urgente
    paso: str
    tapable: bool = False  # hay corridas que terminan en verde sin trabajar (respaldos de la Bodega)


FLUJOS = {
    "bodega": Flujo("bodega.yml", "Bodega nocturna", 30, 1, True,
                    "Entra en el panel y pulsa «Buscar ahora»; si vuelve a salir en rojo, avisa a soporte técnico "
                    "con el enlace de este issue.", tapable=True),
    "captura": Flujo("incremental.yml", "Captura horaria", 6, 2, False, SOPORTE),
    "reloj": Flujo("reloj.yml", "Reloj", 3, 3, False, "Entra en GitHub → Actions → Reloj y pulsa «Run workflow»."),
    "respaldo": Flujo("respaldo.yml", "Copia de seguridad semanal", 8 * 24, 1, True,
                      "Entra en GitHub → Actions → Copia de seguridad semanal y pulsa «Run workflow»."),
}
NO_MEDIDO = {"corridas": "el estado de las corridas", "flujos": "si los flujos están activos",
             "base": "el tamaño de la base", "storage": "el espacio de las copias",
             "publicado": "el tamaño de la rama «publicado»", "commit": "el último cambio de «main»",
             "caducidades": "la lista de caducidades", "fuentes": "las vacantes de cada fuente"}

# Lista blanca: lo único que puede salir. {n}/{pct}/{dias} = cifra entera, {fecha} = AAAA-MM-DD, {flujo} = nombre de
# FLUJOS, {paso_flujo} = su paso, {que} = valor de NO_MEDIDO, {nombre}/{paso} = texto de caducidades.yaml que cumple
# TEXTO_LIBRE.
PLANTILLAS = {
    "flujo_rojo": ("«{flujo}» terminó en rojo.", "{paso_flujo}"),
    "flujo_parado": ("«{flujo}» lleva más de {n} horas sin terminar bien.", "{paso_flujo}"),
    "flujo_desactivado": ("«{flujo}» está desactivado en GitHub.",
                          "Entra en GitHub → Actions → {flujo} y pulsa «Enable workflow»."),
    "base": ("La base de Supabase ocupa el {pct} % de sus 500 MB.", PRO),
    "storage": ("Las copias de seguridad ocupan el {pct} % de 1 GB de Storage.", PRO),
    "publicado": ("El archivo más grande de la rama «publicado» ocupa el {pct} % de los 100 MB que admite GitHub.",
                  SOPORTE),
    # P-18.7: normalmente el flujo «Repo vivo» lo evita solo; si llega este aviso, falló y se hace a mano.
    "commit": ("Hace {dias} días que no hay cambios en «main»: a los 60 GitHub apaga los horarios. Normalmente esto "
               "se hace solo; si te llega este aviso, el flujo «Repo vivo» falló.",
               "Entra en GitHub → datos/caducidades.yaml → lápiz, cambia «revisado» por la fecha de hoy y pulsa "
               "«Commit changes»."),
    "caduca": ("«{nombre}» caduca el {fecha} (faltan {dias} días).", "{paso}"),
    "caducado": ("«{nombre}» caducó el {fecha}.", "{paso}"),
    "no_medido": ("No se pudo comprobar {que}.", SOPORTE),
    # P-18.2: la Bodega corrió con la última versión buena (`de_version_anterior`).
    "version_anterior": ("La Bodega volvió a la versión anterior porque la nueva falló; el cliente sigue recibiendo "
                         "vacantes.", "Hace falta que un desarrollador revise el último cambio."),
    # P-18.2: la marca `ultima-buena` no existe o no se mueve aunque la Bodega termina bien (`de_marca`).
    "marca_parada": ("La Bodega no está guardando su última versión buena: si un cambio la rompe, no podrá volver "
                     "atrás sola.", "Llama a un desarrollador con el enlace de este issue."),
    # P-18.6: los límites del plan Pro (`SUPABASE_PLAN=pro`); «base» y «storage» son los del plan gratuito.
    "base_pro": ("La base de Supabase ocupa el {pct} % de los 8 GB que incluye el plan Pro: al pasarlos, Supabase "
                 "empieza a cobrar el exceso.", EXCESO),
    "storage_pro": ("Las copias de seguridad ocupan el {pct} % de los 100 GB de Storage que incluye el plan Pro: al "
                    "pasarlos, Supabase empieza a cobrar el exceso.", EXCESO),
    # P-18.6: una fuente que deja de traer vacantes sin dar error (`de_fuentes`).
    "fuente_cero": ("La fuente «{fuente}» no trajo ninguna vacante en las últimas {n} búsquedas, sin dar error.",
                    "Avisa a soporte técnico con el enlace de este issue: puede que ese portal haya cambiado."),
    # P-21.33: una fuente (o una parte de ella) que da error o queda bloqueada varios días seguidos (`de_fuentes`).
    "fuente_error": ("La fuente «{fuente}» dio error o quedó bloqueada en las últimas {n} búsquedas.",
                     "Avisa a soporte técnico con el enlace de este issue: puede que ese portal haya cambiado o nos "
                     "esté bloqueando."),
    # P-18.8: GitHub apagó un flujo por inactividad y el Vigía no pudo reactivarlo solo (`de_flujos`).
    "reactivar_fallo": ("«{flujo}» estaba apagado por GitHub por falta de actividad y no se pudo reactivar solo.",
                        "Entra en GitHub → Actions → {flujo} y pulsa «Enable workflow»."),
    # P-20.6 y P-24.2: LinkedIn tuvo un bloqueo duro en la última búsqueda completa (`de_ritmo_linkedin`). Una
    # devolución suelta del ritmo (solo por 429) ya no avisa.
    "linkedin_ritmo": ("En la última Bodega, LinkedIn nos bloqueó del todo (bloqueo duro).",
                       "Avisa a soporte técnico con el enlace de este issue; la guía dice cuándo apagar el ritmo nuevo."),
    # P-24.2: LinkedIn trajo menos que el ritmo viejo varias búsquedas completas seguidas (`de_linkedin_bajo`).
    "linkedin_bajo": ("LinkedIn trajo menos de {n} vacantes en cada una de las últimas {dias} búsquedas.",
                      "Avisa a soporte técnico con el enlace de este issue; la guía dice cuándo apagar el ritmo nuevo."),
    "posts_fallidos": ("La Bodega no pudo leer los posts de LinkedIn en las últimas {dias} búsquedas: esos días no se "
                       "asignó ningún post.", SOPORTE),
}
TEXTO_LIBRE = r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9 .,;:()«»→_\-]{1,160}"  # sin @ ni «/»: ni correos ni enlaces

# Qué hacer con cada aviso (P-18.3): la sección de docs/SI_ALGO_FALLA.md, la guía para quien no es técnico. {flujo} =
# clave de FLUJOS, {que} = clave de NO_MEDIDO, {clave} = el nombre de caducidades.yaml en minúsculas, sin tildes y con
# guiones (`_clave`). Un código de PLANTILLAS sin ancla aquí enlaza la sección general OTRO_AVISO.
GUIA = "docs/SI_ALGO_FALLA.md"
ANCLAS = {
    "flujo_rojo": "rojo-{flujo}", "flujo_parado": "parado-{flujo}", "flujo_desactivado": "desactivado-{flujo}",
    "base": "base", "storage": "storage", "publicado": "publicado", "commit": "commit",
    "caduca": "caduca-{clave}", "caducado": "caduca-{clave}", "no_medido": "no-medido-{que}",
    "version_anterior": "version-anterior", "marca_parada": "version-buena-sin-marca",  # P-18.2
    "base_pro": "base-pro", "storage_pro": "storage-pro", "fuente_cero": "fuente-en-cero",  # P-18.6
    "fuente_error": "fuente-con-error",  # P-21.33
    "reactivar_fallo": "reactivar-fallo",  # P-18.8
    "linkedin_ritmo": "linkedin-ritmo",  # P-20.6
    "linkedin_bajo": "linkedin-ritmo",  # P-24.2
    "posts_fallidos": "posts-sin-leer",  # P-24.8
}
OTRO_AVISO = "otro-aviso"
# Oscar (1 dic): el aviso recuerda que la guía se puede leer con Claude (sección «pedir-ayuda-a-claude» de la guía).
AYUDA_CLAUDE = ("Si un aviso no se entiende: abre Claude, pega este aviso y la sección de la guía que enlaza, y "
                "pídele los pasos uno por uno. Nunca pegues claves ni contraseñas.")
GENERICO = ("AVISO: el Vigía encontró algo que no sabe describir. Paso: " + SOPORTE
            + f" Qué hacer: {GUIA}#{OTRO_AVISO}")


class Aviso:
    """Un aviso: su código de PLANTILLAS, si es urgente y los valores que la plantilla rellena."""
    __slots__ = ("codigo", "urgente", "valores")

    def __init__(self, codigo, urgente=False, **valores):
        self.codigo, self.urgente, self.valores = codigo, urgente, valores

    def __repr__(self):
        return f"Aviso({self.codigo!r}, urgente={self.urgente}, {self.valores})"


# ---------------------------------------------------------------- comprobaciones (puras)
def limites(nombre_plan=None):
    """P-18.6: (código del aviso de la base, su límite en bytes, código del de Storage, su límite en bytes) según el
    plan de Supabase (`inventario.plan`: la variable `SUPABASE_PLAN`, «free» si falta)."""
    nombre = inventario.plan(nombre_plan)
    datos, sufijo = inventario.PLANES[nombre], "_pro" if nombre == "pro" else ""
    return "base" + sufijo, datos["base_mb"] * MIB, "storage" + sufijo, datos["storage"]


def por_uso(codigo, usado, limite):
    """Aviso desde el 80 % del límite; urgente desde el 95 %."""
    fraccion = usado / limite
    if fraccion < AVISO:
        return []
    return [Aviso(codigo, fraccion >= URGENTE, pct=int(100 * fraccion))]


def de_corridas(clave, corridas, rama, ahora):
    """Avisos de un flujo a partir de `gh run list --json …` (solo estados y fechas).
    En la Bodega (`tapable`) los horarios de respaldo terminan en verde sin trabajar cuando la de la mañana ya publicó,
    aunque esa haya terminado en rojo: un rojo de las últimas 24 horas solo lo tapa una corrida pedida
    (`workflow_dispatch`: «Buscar ahora» o el Reloj, que siempre trabajan) que terminó bien después.
    Para «parado» tampoco cuenta una verde de pocos minutos: no buscó (2 dic)."""
    f = FLUJOS[clave]
    lista = [c for c in corridas if isinstance(c, dict) and c.get("headBranch") == rama]
    terminadas = sorted((c for c in lista if c.get("status") == "completed"
                         and c.get("conclusion") not in ("cancelled", "skipped")),
                        key=lambda c: c.get("createdAt") or "", reverse=True)
    if f.tapable:
        rojas = [c for c in terminadas if c.get("conclusion") in FALLO
                 and (_instante(c.get("createdAt")) or ahora) > ahora - timedelta(hours=VENTANA_ROJO)]
        rojo = bool(rojas) and not any(c.get("conclusion") == "success" and c.get("event") == "workflow_dispatch"
                                       and (c.get("createdAt") or "") > (rojas[0].get("createdAt") or "")
                                       for c in terminadas)
    else:
        ultimas = terminadas[:f.seguidos]
        rojo = len(ultimas) == f.seguidos and all(c.get("conclusion") in FALLO for c in ultimas)
    if rojo:
        return [Aviso("flujo_rojo", f.urgente, flujo=clave)]  # si ya está en rojo, un solo aviso basta
    buenas = [i for i in (_instante(c.get("createdAt")) for c in terminadas if c.get("conclusion") == "success"
                          and not (f.tapable and _corta(c))) if i]
    if not buenas or (ahora - max(buenas)).total_seconds() > f.horas * 3600:
        return [Aviso("flujo_parado", f.urgente, flujo=clave, n=f.horas)]
    return []


def de_version_anterior(corridas, ahora):
    """P-18.2: una Bodega que el Reloj pidió con la versión anterior (`--ref ultima-buena`, GitHub la muestra con esa
    rama) y terminó bien en las últimas `VENTANA_ROJO` horas. `corridas`: las de la API de GitHub (`head_branch`…)."""
    desde = ahora - timedelta(hours=VENTANA_ROJO)
    for c in corridas or []:
        if not isinstance(c, dict):
            continue
        creada = _instante(c.get("created_at"))
        if c.get("head_branch") == MARCA_BUENA and c.get("conclusion") == "success" and creada and creada > desde:
            return [Aviso("version_anterior")]
    return []


DIAS_MARCA = 7  # P-18.2: una marca que no coincide con ninguna Bodega en verde de 7 días no se está moviendo


def de_marca(marca, corridas, rama, ahora):
    """P-18.2: la etiqueta `ultima-buena` (su commit, o None si no existe) debe ser el commit de alguna Bodega que
    terminó bien en los últimos `DIAS_MARCA` días, de la rama principal o de la versión anterior. Si hubo Bodegas en
    verde y ninguna tiene ese commit, la marca no se está moviendo: si un cambio rompe la Bodega, no habrá a dónde
    volver. Sin Bodegas en verde en esos días no se dice nada (ese problema ya lo avisa «parado» o «rojo»)."""
    desde = ahora - timedelta(days=DIAS_MARCA)
    verdes = []
    for c in corridas or []:
        if not isinstance(c, dict):
            continue
        creada = _instante(c.get("created_at"))
        if (c.get("head_branch") in (rama, MARCA_BUENA) and c.get("conclusion") == "success"
                and creada and creada > desde):
            verdes.append(c.get("head_sha"))
    return [Aviso("marca_parada")] if verdes and marca not in verdes else []


def de_flujos(flujos, reactivados=(), fallidos=()):
    """`gh workflow list --all --json path,state`: los flujos clave que no están activos. P-18.8: `reactivados` y
    `fallidos` son los archivos que el Vigía acaba de intentar reactivar (`arranque.reactivar_flujos`): uno reactivado
    ya no avisa (queda la línea en el registro); uno que GitHub apagó por inactividad y no se pudo reactivar da
    `reactivar_fallo`; el resto (apagado a mano, sin intento) sigue dando `flujo_desactivado`."""
    estados = _estados(flujos)
    avisos = []
    for clave, f in FLUJOS.items():
        if f.archivo not in estados or estados[f.archivo] == "active" or f.archivo in reactivados:
            continue
        avisos.append(Aviso("reactivar_fallo" if f.archivo in fallidos else "flujo_desactivado", True, flujo=clave))
    return avisos


def de_commit(fecha, ahora):
    instante = _instante(fecha) if fecha else None
    if instante is None:
        return [Aviso("no_medido", que="commit")]
    dias = (ahora - instante).days
    return [Aviso("commit", dias >= DIAS_URGENTE_COMMIT, dias=dias)] if dias >= DIAS_SIN_COMMIT else []


def de_publicado(tamanos):
    return por_uso("publicado", max(tamanos), LIMITE_PUBLICADO) if tamanos else []


def _fecha(valor):
    """Una fecha de YAML (también si alguien le puso hora) o un texto AAAA-MM-DD."""
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    return date.fromisoformat(str(valor))


# P-18.6: condiciones que una entrada de caducidades.yaml puede pedir con `si:`. True = la entrada cuenta; False = no
# aplica (no avisa); None = no se sabe (cuenta: lo prudente).
CONDICIONES = ("clave_supabase_antigua",)


def condiciones(entorno=None):
    """`clave_supabase_antigua`: hay `SUPABASE_SECRET_KEY` y no es una `sb_secret_…` (es la `service_role` antigua, que
    Supabase retira). Solo se mira cómo empieza; el valor no se guarda ni se imprime. Sin la clave: None."""
    clave = str((os.environ if entorno is None else entorno).get("SUPABASE_SECRET_KEY") or "").strip()
    return {"clave_supabase_antigua": not clave.startswith("sb_secret_") if clave else None}


def de_caducidades(datos, hoy, condicion=None):
    """Avisos de `datos/caducidades.yaml`. Una entrada con texto fuera de TEXTO_LIBRE, sin fecha válida o con un `si:`
    desconocido no se usa: se avisa de que la lista no se pudo comprobar (así nunca sale un texto no revisado). Una
    entrada cuyo `si:` vale False en `condicion` no aplica (p. ej. la clave antigua cuando ya se usa la nueva)."""
    salida, rota = [], False
    for e in (datos or {}).get("caducidades") or []:
        try:
            nombre, paso, tipo = str(e["nombre"]), str(e["paso"]), str(e["tipo"])
            faltan = (_fecha(e["fecha"]) - hoy).days
            fecha = _fecha(e["fecha"]).isoformat()
            antelacion = int(e.get("aviso_dias", ANTELACION[tipo]))
            si = e.get("si")
            if si is not None and si not in CONDICIONES:
                raise ValueError("si")
        except (KeyError, TypeError, ValueError, AttributeError):
            rota = True
            continue
        if si is not None and (condicion or {}).get(si) is False:
            continue
        if not (re.fullmatch(TEXTO_LIBRE, nombre) and re.fullmatch(TEXTO_LIBRE, paso)):
            rota = True
            continue
        if faltan < 0:
            salida.append(Aviso("caducado", True, nombre=nombre, fecha=fecha, paso=paso))
        elif faltan <= antelacion:
            salida.append(Aviso("caduca", faltan <= URGENTE_DIAS, nombre=nombre, fecha=fecha, dias=faltan, paso=paso))
    if rota:
        salida.append(Aviso("no_medido", que="caducidades"))
    return salida


# P-18.6: fuente en cero. El reporte de cada búsqueda completa (ya agregado: solo cifras y textos fijos por fuente) se pisa
# en cada Bodega y la rama no guarda historial, así que el Vigía lleva la cuenta en una memoria pequeña (vigia.yml la
# guarda en la caché de Actions): la última búsqueda contada y, por fuente, cuántas seguidas lleva con 0 avisos.
# P-21.33 (T5 de OPERACION.md): también cuántas seguidas lleva con error o bloqueada, y la fecha de la última contada
# (una por día: «Buscar ahora» para todos el mismo día no suma otra). Solo nombres fijos de fuentes y cifras.
FUENTE_CERO = 3
FUENTE_ERROR = 2    # P-21.33: dos días seguidos; un error suelto (un bloqueo de una noche) no avisa
LEIDOS_MINIMOS = 3  # P-21.33: un sistema de «Portales de empresas» con menos tableros leídos no cuenta como cero
_FUENTE = r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9 ()\-]{1,64}"  # P-21.33: 64 por las partes («… (barrido remoto)»)
_LITERAL = re.compile(r'"([^"\\\n]{1,40})"')
_PARTE = re.compile(r"(.+) \(([a-z ]{1,20})\)")
BARRIDO = "barrido remoto"
_fijas = None


def fuentes_fijas():
    """Los textos escritos tal cual, entre comillas, en `buscador/fuentes/*.py` y `buscador/bodega.py` (donde se
    nombran las fuentes: `NOMBRE = "Torre"`, `"Hireline": {…}`) que encajan en `_FUENTE`. El nombre de una fuente solo
    sale en el aviso si es uno de ellos: así nunca sale un texto que no esté escrito ahí, y una fuente nueva queda
    vigilada sin tocar ninguna lista."""
    global _fijas
    if _fijas is None:
        textos = set()
        for ruta in [*(RAIZ / "buscador" / "fuentes").glob("*.py"), RAIZ / "buscador" / "bodega.py"]:
            textos.update(_LITERAL.findall(ruta.read_text(encoding="utf-8", errors="ignore")))
        _fijas = frozenset(t for t in textos if re.fullmatch(_FUENTE, t))
    return _fijas


def _partes_fijas():
    """P-21.33: las partes que se vigilan aparte: el barrido remoto y los sistemas de `ats.SISTEMAS` (textos fijos)."""
    from buscador.fuentes import ats
    return frozenset([BARRIDO, *ats.SISTEMAS])


def vigilado(nombre):
    """Una fuente de `fuentes_fijas()` o una parte suya: «Computrabajo (barrido remoto)», «Portales de empresas (gupy)».
    Nada más puede salir en un aviso."""
    if not isinstance(nombre, str) or not re.fullmatch(_FUENTE, nombre):
        return False
    if nombre in fuentes_fijas():
        return True
    parte = _PARTE.fullmatch(nombre)
    return bool(parte and parte[1] in fuentes_fijas() and parte[2] in _partes_fijas())


def _cifra(valor):
    return isinstance(valor, int) and not isinstance(valor, bool)


# «Buscar ahora» para quien falta (contrato v47) publica su reporte como uno «diario», pero solo busca para unos
# perfiles: se reconoce porque deja fuentes con este motivo (`bodega.MOTIVO_FALTANTES`; una prueba lo comprueba).
MOTIVO_FALTANTES = "búsqueda para quien falta"
# P-24.2: el motivo con que la Bodega deja una fuente con su presupuesto en 0 en `config.yaml` (apagada a propósito;
# una prueba lo comprueba contra bodega.py). Otros `omitida` (Apify «presupuesto agotado») no la apagan.
APAGADA = "sin presupuesto"


def _busqueda_completa(salud):
    """La búsqueda completa del día: ni captura, ni búsqueda profunda, ni «para quien falta», ni AVERÍA."""
    fuentes = salud.get("fuentes")
    return (isinstance(fuentes, dict) and salud.get("modo") != "incremental" and not salud.get("consulta")
            and salud.get("resultado") != "AVERÍA"
            and not any(isinstance(s, dict) and str(s.get("omitida") or "").startswith(MOTIVO_FALTANTES)
                        for s in fuentes.values()))


# P-21.33: pares (pedidas, fallidas) con los que cada fuente cuenta sus peticiones; si fallaron todas, es un error.
_PARES_FALLO = (("busquedas", "fallidas"), ("consultas", "consultas_fallidas"), ("tableros", "fallidos"),
                ("sitemaps", "sitemaps_fallidos"))


def _fallaron_todas(stats):
    return any(_cifra(stats.get(p)) and _cifra(stats.get(f)) and stats[p] > 0 and stats[f] >= stats[p]
               for p, f in _PARES_FALLO)


def _bloqueos(stats):
    """P-24.2: bloqueos que la fuente anotó en sus descartes (Jobgether cuenta así sus 403/429)."""
    descartadas = stats.get("descartadas")
    bloqueos = descartadas.get("bloqueos") if isinstance(descartadas, dict) else None
    return bloqueos if _cifra(bloqueos) else 0


def _estado_fuente(stats):
    """«apagada» (P-24.2: su presupuesto está en 0 a propósito: se olvida y su aviso se cierra), «omitida» (no buscó
    por otro motivo, como Apify sin crédito: sus cuentas no cambian), «trajo» (avisos > 0), «error» (0 avisos y dio
    error, la bloquearon, anotó bloqueos o fallaron todas sus peticiones), «cero», o None (no informa avisos ni error:
    se olvida)."""
    if stats.get("omitida") == APAGADA:
        return "apagada"
    if stats.get("omitida"):
        return "omitida"
    avisos = stats.get("avisos")
    if _cifra(avisos) and avisos > 0:
        return "trajo"   # trajo vacantes aunque luego la bloquearan (InfoJobs marca `bloqueada` al primer captcha)
    if stats.get("error") or stats.get("bloqueada") or _bloqueos(stats) > 0 or _fallaron_todas(stats):
        return "error"
    if stats.get("busquedas") == 0:
        return "omitida"
    return "cero" if _cifra(avisos) else None


def _estado_barrido(b):
    """P-21.33: el barrido remoto sin palabra clave (Computrabajo cuenta `paginas`; Bumeran y hermanos, `peticiones`)."""
    pedidas = b.get("peticiones", b.get("paginas"))
    if not _cifra(pedidas) or not _cifra(b.get("avisos")) or pedidas == 0:
        return "omitida"
    if _cifra(b.get("fallidas")) and b["fallidas"] >= pedidas:
        return "error"
    return "cero" if b["avisos"] == 0 else "trajo"


def _estado_sistema(s):
    """P-21.33: un sistema de «Portales de empresas» (HiringRoom, Gupy, Breezy…): sin tableros leídos y con fallidos es
    un error; con 0 avisos y menos de LEIDOS_MINIMOS leídos no se sabe (pocas empresas pueden no tener vacantes)."""
    leidos, fallidos, avisos = s.get("leidos"), s.get("fallidos"), s.get("avisos")
    if not (_cifra(leidos) and _cifra(fallidos) and _cifra(avisos)):
        return None
    if leidos == 0:
        return "error" if fallidos > 0 else "omitida"
    if avisos > 0:
        return "trajo"
    return "cero" if leidos >= LEIDOS_MINIMOS else "omitida"


def _estados_fuentes(fuentes):
    """{nombre vigilado: estado} de cada fuente y de sus partes (el barrido remoto y cada sistema de `por_sistema`)."""
    estados = {}
    for nombre, stats in fuentes.items():
        if not isinstance(stats, dict) or nombre not in fuentes_fijas():
            continue
        estados[nombre] = _estado_fuente(stats)
        if isinstance(stats.get("barrido_remoto"), dict):
            estados[f"{nombre} ({BARRIDO})"] = _estado_barrido(stats["barrido_remoto"])
        sistemas = stats.get("por_sistema") if isinstance(stats.get("por_sistema"), dict) else {}
        for sistema, s in sistemas.items():
            if isinstance(s, dict):
                estados[f"{nombre} ({sistema})"] = _estado_sistema(s)
    return {n: e for n, e in estados.items() if e is not None and vigilado(n)}


def _cuentas(memoria, clave):
    previos = memoria.get(clave) if isinstance(memoria.get(clave), dict) else {}
    return {k: v for k, v in previos.items() if vigilado(k) and _cifra(v) and v > 0}


def de_fuentes(salud, memoria):
    """Avisos de fuentes en cero o con error, y la memoria nueva. `salud`: el reporte público de la última búsqueda
    completa; `memoria`: {"ejecucion": id de la última contada, "fecha": su día, "ceros": {fuente: seguidas con 0},
    "errores": {fuente: seguidas con error}} (la de P-18.6, sin «fecha» ni «errores», también vale). Una búsqueda
    cuenta una sola vez (por `ejecucion_id`), como mucho una por día (por `fecha`) y solo si es completa
    (`_busqueda_completa`). Por fuente y por parte (`_estados_fuentes`): 0 sin error suma un cero y borra los errores; con
    error suma un error y no toca los ceros; si trajo vacantes o está apagada (P-24.2), las dos vuelven a 0; si no
    buscó por otro motivo, no cambian. Una
    fuente que ya no sale en el reporte se olvida. Si una fuente ya avisa por error, no avisa también por cero."""
    memoria = memoria if isinstance(memoria, dict) else {}
    ceros, errores = _cuentas(memoria, "ceros"), _cuentas(memoria, "errores")
    ultima, ultima_fecha = str(memoria.get("ejecucion") or ""), str(memoria.get("fecha") or "")
    salud = salud if isinstance(salud, dict) else {}
    ejecucion, fecha = str(salud.get("ejecucion_id") or ""), str(salud.get("fecha") or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fecha):
        fecha = ""
    if (_busqueda_completa(salud) and re.fullmatch(r"\d{1,20}", ejecucion) and ejecucion != ultima
            and not (fecha and fecha == ultima_fecha)):
        nuevos_ceros, nuevos_errores = {}, {}
        for nombre, estado in _estados_fuentes(salud["fuentes"]).items():
            cero, error = ceros.get(nombre, 0), errores.get(nombre, 0)
            if estado == "cero":
                cero, error = cero + 1, 0
            elif estado == "error":
                error += 1
            elif estado in ("trajo", "apagada"):  # P-24.2: apagada a propósito: se olvida y su aviso se cierra
                cero = error = 0
            if cero:
                nuevos_ceros[nombre] = cero
            if error:
                nuevos_errores[nombre] = error
        ceros, errores, ultima, ultima_fecha = nuevos_ceros, nuevos_errores, ejecucion, fecha or ultima_fecha
    avisos = [Aviso("fuente_error", fuente=n, n=c) for n, c in sorted(errores.items()) if c >= FUENTE_ERROR]
    avisos += [Aviso("fuente_cero", fuente=n, n=c) for n, c in sorted(ceros.items())
               if c >= FUENTE_CERO and errores.get(n, 0) < FUENTE_ERROR]
    return avisos, {"ejecucion": ultima, "fecha": ultima_fecha, "ceros": ceros, "errores": errores}


def _linkedin(salud):
    salud = salud if isinstance(salud, dict) else {}
    stats = (salud.get("fuentes") or {}).get("LinkedIn") if _busqueda_completa(salud) else None
    return stats if isinstance(stats, dict) else {}


def de_ritmo_linkedin(salud):
    """P-20.6 y P-24.2: un aviso solo si la última búsqueda completa tuvo un bloqueo duro de LinkedIn (999, captcha,
    login o authwall). Una devolución del ritmo solo por 429 (`ritmo_devuelto` sin bloqueo duro) no es aviso."""
    duros = _linkedin(salud).get("bloqueos_duros")
    return [Aviso("linkedin_ritmo")] if _cifra(duros) and duros > 0 else []


LINKEDIN_BAJO = (400, 3)  # P-24.2: (mínimo de avisos, búsquedas seguidas) si `vigia_linkedin` falta o está mal


def umbral_linkedin(ruta=CONFIG):
    """P-24.2: (mínimo de avisos, búsquedas seguidas) de `datos/config.yaml` → `vigia_linkedin`; (400, 3) si falta o
    está mal escrito."""
    try:
        conf = (yaml.safe_load(Path(ruta).read_text(encoding="utf-8")) or {}).get("vigia_linkedin") or {}
        minimo, dias = conf.get("minimo", LINKEDIN_BAJO[0]), conf.get("dias", LINKEDIN_BAJO[1])
        if _cifra(minimo) and _cifra(dias) and minimo > 0 and dias > 0:
            return minimo, dias
    except (OSError, yaml.YAMLError, AttributeError):
        pass
    return LINKEDIN_BAJO


def de_linkedin_bajo(salud, bajos, contada, minimo, dias):
    """P-24.2: búsquedas completas seguidas en que LinkedIn trajo menos de `minimo` avisos. `bajos`: la cuenta anterior;
    `contada`: si esta búsqueda es nueva para el Vigía (la misma regla de `de_fuentes`: una vez por ejecución y día).
    Devuelve (avisos, cuenta nueva): avisa con `dias` o más seguidas; si LinkedIn no informa avisos, no cambia."""
    avisos = _linkedin(salud).get("avisos")
    bajos = _racha(bajos, contada and _cifra(avisos), _cifra(avisos) and avisos < minimo)
    return ([Aviso("linkedin_bajo", n=minimo, dias=bajos)] if bajos >= dias else []), bajos


def _racha(previa, cuenta, falla):
    """Búsquedas seguidas con un problema: si esta `cuenta`, suma 1 si `falla` o vuelve a 0; si no, queda igual."""
    previa = previa if _cifra(previa) and previa > 0 else 0
    return (previa + 1 if falla else 0) if cuenta else previa


POSTS_FALLIDOS_DIAS = 2  # P-24.8: un fallo suelto de la lectura de posts no avisa; dos búsquedas seguidas, sí


def de_posts_fallidos(salud, seguidos, contada):
    """P-24.8: como `de_linkedin_bajo`, con `posts_fallidos` > 0 de la salud (`publicar.anotar_salud`): la lectura de
    posts falló al asignar. Sin la cifra (no intentó posts), la cuenta no cambia."""
    salud = salud if isinstance(salud, dict) else {}
    fallidos = salud.get("posts_fallidos") if _busqueda_completa(salud) else None
    seguidos = _racha(seguidos, contada and _cifra(fallidos), _cifra(fallidos) and fallidos > 0)
    return ([Aviso("posts_fallidos", dias=seguidos)] if seguidos >= POSTS_FALLIDOS_DIAS else []), seguidos


# ---------------------------------------------------------------- texto (lista blanca)
_TIPOS = {"n": r"\d+", "pct": r"\d+", "dias": r"\d+", "fecha": r"\d{4}-\d{2}-\d{2}",
          "flujo": "|".join(re.escape(f.nombre) for f in FLUJOS.values()),
          "paso_flujo": "|".join(re.escape(f.paso) for f in FLUJOS.values()),
          "que": "|".join(re.escape(v) for v in NO_MEDIDO.values()),
          "nombre": TEXTO_LIBRE, "paso": TEXTO_LIBRE, "fuente": _FUENTE}
_TIPOS_ANCLA = {"flujo": "|".join(FLUJOS), "que": "|".join(NO_MEDIDO), "clave": r"[a-z0-9]+(?:-[a-z0-9]+)*"}


def _clave(nombre):
    """«Token de Claude (CLAUDE_CODE_OAUTH_TOKEN)» → «token-de-claude-claude-code-oauth-token»: solo a-z, 0-9 y «-».
    Un nombre sin letras ni cifras da «otra» (la sección «caduca-otra» de la guía)."""
    plano = unicodedata.normalize("NFKD", str(nombre)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", plano.lower()).strip("-") or "otra"  # sin letras: la sección general


def ancla(aviso):
    """La sección de la guía para este aviso (sin el «#»). `linea` la llama después de `_valores`, que ya validó
    `flujo` y `que`; y `texto_seguro` descarta la línea si el ancla resultante no está en la lista blanca."""
    v = aviso.valores
    return ANCLAS.get(aviso.codigo, OTRO_AVISO).format(flujo=v.get("flujo", ""), que=v.get("que", ""),
                                                       clave=_clave(v.get("nombre", "")))


def _patron(plantilla, tipos=_TIPOS):
    trozos = re.split(r"\{(\w+)\}", plantilla)
    return "".join(re.escape(t) if i % 2 == 0 else f"(?:{tipos[t]})" for i, t in enumerate(trozos))


def _patron_ancla(codigo):
    return _patron(ANCLAS.get(codigo, OTRO_AVISO), _TIPOS_ANCLA)


PATRONES = [re.compile(p) for p in (
    [r"Adaptia · Vigía \d{4}-\d{2}-\d{2}: (?:todo en orden|\d+ avisos?)\."]
    + [f"(?:AVISO|URGENTE): {_patron(que)} Paso: {_patron(paso)} Qué hacer: {re.escape(GUIA)}#{_patron_ancla(codigo)}"
       for codigo, (que, paso) in PLANTILLAS.items()]
    + [re.escape(GENERICO)])]


def _valores(aviso):
    """Solo tipos permitidos: cifras enteras, fechas y textos de las listas fijas. Lo demás lanza ValueError."""
    salida = {}
    for clave, valor in aviso.valores.items():
        if clave in ("n", "pct", "dias"):
            if not isinstance(valor, int) or isinstance(valor, bool):
                raise ValueError(clave)
            salida[clave] = str(valor)
        elif clave == "flujo":
            salida[clave], salida["paso_flujo"] = FLUJOS[valor].nombre, FLUJOS[valor].paso
        elif clave == "que":
            salida[clave] = NO_MEDIDO[valor]
        elif clave == "fuente":
            if not vigilado(valor):
                raise ValueError(clave)
            salida[clave] = valor
        elif clave in ("fecha", "nombre", "paso"):
            salida[clave] = str(valor)
        else:
            raise ValueError(clave)
    return salida


def linea(aviso):
    try:
        que, paso = PLANTILLAS[aviso.codigo]
        if not set(aviso.valores) <= set(re.findall(r"\{(\w+)\}", que + paso)):
            raise ValueError("campo que la plantilla no usa")  # P-18.6: ni un valor de más, aunque sea de otro tipo
        valores = _valores(aviso)
        return (f"{'URGENTE' if aviso.urgente else 'AVISO'}: {que.format(**valores)} Paso: {paso.format(**valores)}"
                f" Qué hacer: {GUIA}#{ancla(aviso)}")
    except (KeyError, ValueError, IndexError):
        return GENERICO


def texto_seguro(lineas):
    """Cada línea debe encajar entera en un patrón de la lista blanca; si no, se cambia por la genérica."""
    return [t if any(p.fullmatch(t) for p in PATRONES) else GENERICO for t in lineas]


def componer(avisos, hoy):
    avisos = sorted(avisos, key=lambda a: not a.urgente)
    cabecera = (f"Adaptia · Vigía {hoy.isoformat()}: "
                + (f"{len(avisos)} aviso{'s' if len(avisos) != 1 else ''}." if avisos else "todo en orden."))
    return "\n".join(texto_seguro([cabecera] + [linea(a) for a in avisos]))


def _huella(aviso):
    """Un sha256 corto de qué aviso es (sin las cifras, que cambian cada día)."""
    v = aviso.valores
    clave = f"{aviso.codigo}:{aviso.urgente}:{v.get('flujo') or v.get('que') or v.get('nombre') or v.get('fuente') or ''}"
    return hashlib.sha256(clave.encode("utf-8")).hexdigest()[:16]


def firma(avisos):
    """Qué avisos hay (sin las cifras): vacía si no hay ninguno. P-24.2: un sha256 corto por aviso, separados por
    espacios, para saber cuáles ENTRARON (la firma vieja de un solo aviso es la misma huella)."""
    return " ".join(sorted(set(_huella(a) for a in avisos)))


def nuevos_avisos(anterior, avisos):
    """P-24.2: los avisos que no estaban en la firma `anterior` (None = no se sabe: todos son nuevos). Si solo
    desaparecieron avisos, la lista queda vacía."""
    if anterior is None:
        return list(avisos)
    vistas = set(anterior.split())
    return [a for a in avisos if _huella(a) not in vistas]


# ---------------------------------------------------------------- mediciones con servicios
def tamano_base(conn):
    """Bytes de la base, en una transacción de solo lectura. La consulta es la de inventario.py; no se llama a
    `inventario.consultar` porque lanza todas las demás (tablas, índices, permisos) y el Vigía solo necesita esta."""
    with conn.transaction():
        conn.execute("set transaction read only")
        conn.execute("set local statement_timeout = '30s'")
        return int(conn.execute(inventario.CONSULTAS["tamano"]).fetchone()[0])


def medir_base():
    url = supabase.base(os.environ.get("SUPABASE_URL", ""))
    with migraciones.conexion(os.environ.get("SUPABASE_DB_URL", ""), url) as conn:
        return tamano_base(conn)


class _SesionCorta(requests.Session):
    """`almacen_respaldos` espera hasta 600 s por petición (subidas de 40 MiB). Para listar basta mucho menos: así un
    Storage colgado no agota el tope del job y el aviso del día sale igual (con «no se pudo comprobar»)."""

    def request(self, *a, **k):
        k["timeout"] = min(k.get("timeout") or ESPERA_STORAGE, ESPERA_STORAGE)
        return super().request(*a, **k)


def medir_storage(almacen=None):
    return almacen_respaldos.ocupado(almacen or almacen_respaldos.Almacen(sesion=_SesionCorta(), pausa=2))


def _medir(que, funcion, limite, avisos, codigo=None):
    """Mide `que` («base» o «storage») y avisa con `codigo` (el del plan: «base_pro»…; por defecto, `que`)."""
    try:
        avisos += por_uso(codigo or que, funcion(), limite)
    except Exception as e:  # noqa: BLE001 — nunca se cae ni imprime el error: solo su tipo
        print(f"::warning::No se pudo medir {que} ({type(e).__name__}).", file=sys.stderr)
        avisos.append(Aviso("no_medido", que=que))


# ---------------------------------------------------------------- aviso en GitHub (un issue)
TITULO, ETIQUETA = "Atención: Adaptia", "vigia"
API = "https://api.github.com"
_USUARIO = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}")  # reglas de nombres de usuario de GitHub
_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


class ErrorGitHub(RuntimeError):
    """La API de GitHub no respondió como se esperaba. Solo lleva el estado HTTP o el tipo de error, nunca el token."""


def mencion(usuarios):
    """`@u1, @u2` con los nombres válidos de GitHub de la variable (separados por comas o espacios); los inválidos se
    descartan con un aviso en el registro (sin copiar su texto); vacía si falta o ninguno es válido."""
    partes = [p.strip().lstrip("@") for p in re.split(r"[,\s]+", usuarios or "") if p.strip()]
    validos = list(dict.fromkeys(p for p in partes if _USUARIO.fullmatch(p)))
    if not validos:
        print("::warning::Falta la variable AVISO_GITHUB_USUARIO (o no trae ningún usuario de GitHub válido): el issue "
              "del Vigía se abre sin mencionar a nadie. Ver docs/OPERACION_Y_RECUPERACION.md §1.", file=sys.stderr)
    elif len(validos) < len(set(partes)):
        print("::warning::AVISO_GITHUB_USUARIO trae valores que no son usuarios de GitHub: se ignoran. "
              "Ver docs/OPERACION_Y_RECUPERACION.md §1.", file=sys.stderr)
    return ", ".join(f"@{u}" for u in validos)


def cuerpo(texto, arroba="", repo=""):
    """Markdown del issue: cada línea de la lista blanca como párrafo y, al final, la mención (si la hay).
    Con `repo` (dueño/nombre, el GH_REPO ya validado) arriba del todo va el enlace a la guía y cada «Qué hacer:
    docs/…#ancla» se vuelve un enlace a su sección; el texto que se lee no cambia."""
    lineas = texto.splitlines()
    if repo and _REPO.fullmatch(repo):
        url = f"https://github.com/{repo}/blob/main/{GUIA}"
        lineas = [f"Qué hacer con cada aviso, en español sencillo: [{GUIA}]({url}).", AYUDA_CLAUDE] + [
            re.sub(re.escape(GUIA) + r"#([a-z0-9-]+)", lambda m: f"[{m.group(0)}]({url}#{m.group(1)})", t)
            for t in lineas]
    return "\n\n".join(lineas + ([f"Para {arroba}."] if arroba else []))


class GitHub:
    def __init__(self, repo, token, sesion=None):
        if not _REPO.fullmatch(repo or "") or not token:
            raise ErrorGitHub("faltan GH_REPO o GH_TOKEN")
        self.repo, self.sesion = repo, sesion or requests.Session()
        self.cabeceras = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                          "X-GitHub-Api-Version": "2022-11-28"}

    def pedir(self, metodo, ruta, aceptar=(), **k):
        try:
            r = self.sesion.request(metodo, f"{API}/repos/{self.repo}{ruta}", headers=self.cabeceras, timeout=30, **k)
        except requests.RequestException as e:
            raise ErrorGitHub(type(e).__name__) from None
        if not (200 <= r.status_code < 300 or r.status_code in aceptar):
            raise ErrorGitHub(f"HTTP {r.status_code}")
        return r

    def abierto(self):
        """El número del issue abierto del Vigía (el más antiguo, si hubiera dos), o None."""
        lista = self.pedir("GET", "/issues", params={"state": "open", "labels": ETIQUETA, "per_page": 50,
                                                     "sort": "created", "direction": "asc"}).json()
        propios = [i for i in lista if isinstance(i, dict) and "pull_request" not in i and i.get("title") == TITULO]
        return propios[0]["number"] if propios else None

    def abrir(self, texto):
        self.pedir("POST", "/labels", aceptar=(422,),  # 422: la etiqueta ya existe
                   json={"name": ETIQUETA, "color": "d93f0b", "description": "Avisos del Vigía (buscador/vigia.py)"})
        return self.pedir("POST", "/issues", json={"title": TITULO, "body": texto, "labels": [ETIQUETA]}).json()["number"]

    def comentar(self, numero, texto):
        self.pedir("POST", f"/issues/{numero}/comments", json={"body": texto})

    def cerrar(self, numero):
        self.pedir("PATCH", f"/issues/{numero}", json={"state": "closed", "state_reason": "completed"})

    def bodegas_recientes(self):
        """P-18.2: las últimas Bodegas de cualquier rama, con su commit: vigia.yml solo reúne las de la rama principal y
        sin commit, y las que corren con la versión anterior salen con la etiqueta `ultima-buena` como rama."""
        return self.pedir("GET", "/actions/workflows/bodega.yml/runs",
                          params={"per_page": 100}).json().get("workflow_runs") or []

    def habilitar(self, archivo):
        """P-18.8: «Enable a workflow» (PUT, 204). Pide `actions: write`; `archivo` es el nombre del flujo (la API acepta
        el ID o el nombre del archivo). https://docs.github.com/en/rest/actions/workflows#enable-a-workflow"""
        if not _ARCHIVO.fullmatch(archivo):
            raise ErrorReactivar("flujo inválido")
        try:
            self.pedir("PUT", f"/actions/workflows/{archivo}/enable")
        except ErrorGitHub as e:  # el mismo tipo que `arranque.habilitar_flujo`: así el registro dice «HTTP 403»
            raise ErrorReactivar(str(e)) from None

    def marca_buena(self):
        """P-18.2: el commit de la etiqueta `ultima-buena`, o None si no existe (también si alguien la creó anotada)."""
        r = self.pedir("GET", f"/git/ref/tags/{MARCA_BUENA}", aceptar=(404,))
        if r.status_code == 404:
            return None
        objeto = r.json().get("object") or {}
        if objeto.get("type") == "tag":
            objeto = self.pedir("GET", f"/git/tags/{objeto.get('sha')}").json().get("object") or {}
        return objeto.get("sha")


def avisar(github, texto, hay_avisos, nuevos, arroba="", urgente=False, urgente_nuevo=False):
    """Un solo issue abierto. Devuelve lo que hizo: «abierto», «comentado», «cerrado» o «nada». P-24.2 (Oscar, 24 dic):
    la mención (`arroba`) solo va con avisos URGENTES, para que nadie quede suscrito a un issue sin urgentes.
    - con avisos y sin issue abierto: lo abre, con la mención solo si alguno es urgente (`urgente`);
    - con avisos e issue abierto: comenta solo si ENTRÓ un aviso (`nuevos`), con la mención solo si entró un urgente
      (`urgente_nuevo`); si solo desaparecieron avisos, no comenta;
    - sin avisos e issue abierto: lo cierra SIN comentario; sin issue, nada."""
    numero = github.abierto()
    if hay_avisos:
        if numero is None:
            github.abrir(cuerpo(texto, arroba if urgente else "", github.repo))
            return "abierto"
        if nuevos:
            github.comentar(numero, cuerpo(texto, arroba if urgente_nuevo else "", github.repo))
            return "comentado"
        return "nada"
    if numero is None:
        return "nada"
    github.cerrar(numero)
    return "cerrado"


# ---------------------------------------------------------------- línea de órdenes
def _texto(ruta):
    try:
        return Path(ruta).read_text(encoding="utf-8").strip()
    except OSError:
        return None


def _memoria(ruta):
    try:
        return json.loads(Path(ruta).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None  # la primera vez (o si la caché se perdió) se empieza a contar de cero


def revisar(carpeta, ahora=None, base=medir_base, storage=medir_storage, caducidades=CADUCIDADES, pedir_bodegas=None,
            pedir_marca=None, memoria_fuentes=None, entorno=None, habilitar=None):
    """Todos los avisos de hoy. `carpeta` trae lo que reúne vigia.yml con `gh` (ver el flujo); `base` y `storage`
    miden en bytes (en las pruebas, funciones falsas); `pedir_bodegas` y `pedir_marca` (P-18.2) dan las Bodegas
    recientes de cualquier rama y el commit de la marca `ultima-buena`
    (None = no se mira; si falla, solo se dice en el registro: el rojo de la Bodega ya se avisa por su lado).
    P-18.6: `memoria_fuentes` es el archivo de la memoria de fuentes en cero (se lee y se reescribe; None = no se
    mira); `entorno` (por defecto os.environ) da `SUPABASE_PLAN` y si la clave de Supabase es la antigua.
    P-18.8: `habilitar(archivo)` reactiva un flujo apagado por inactividad (None = no se intenta; en las pruebas, falso)."""
    entorno = os.environ if entorno is None else entorno
    ahora = ahora or datetime.now(timezone.utc)
    hoy = ahora.astimezone(BOGOTA).date()
    carpeta, avisos = Path(carpeta), []
    rama = _texto(carpeta / "rama.txt") or "main"
    corridas = {clave: _leer_json(carpeta / f"corridas_{clave}.json") for clave in FLUJOS}
    if any(not isinstance(v, list) for v in corridas.values()):
        avisos.append(Aviso("no_medido", que="corridas"))
    for clave, lista in corridas.items():
        if isinstance(lista, list):
            avisos += de_corridas(clave, lista, rama, ahora)
    flujos = _leer_json(carpeta / "flujos.json")
    if not isinstance(flujos, list):
        avisos.append(Aviso("no_medido", que="flujos"))
    else:
        hechos, fallidos = [], []
        if habilitar is not None:
            hechos, fallidos, _ = reactivar_flujos(flujos, "", habilitar)
        avisos += de_flujos(flujos, hechos, fallidos)
    avisos += de_commit(_texto(carpeta / "commit.txt"), ahora)
    publicado = _texto(carpeta / "publicado.txt")
    if publicado is None:
        avisos.append(Aviso("no_medido", que="publicado"))
    else:
        avisos += de_publicado([int(x) for x in publicado.split() if x.isdigit()])
    codigo_base, limite_base, codigo_storage, limite_storage = limites(entorno.get("SUPABASE_PLAN") or "")
    _medir("base", base, limite_base, avisos, codigo_base)
    _medir("storage", storage, limite_storage, avisos, codigo_storage)
    try:
        datos = yaml.safe_load(Path(caducidades).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        datos = None
    avisos += (de_caducidades(datos, hoy, condiciones(entorno)) if isinstance(datos, dict)
               else [Aviso("no_medido", que="caducidades")])
    if memoria_fuentes is not None:
        # P-21.33: la salud de la Bodega COMPLETA (P-21.26; no la pisan la segunda pasada ni «Buscar ahora» enfocado);
        # mientras `publicado` aún no la tenga, la de siempre.
        ruta = carpeta / "salud_bodega_completa.json"
        if not ruta.exists():
            ruta = carpeta / "salud_bodega.json"
        salud = _leer_json(ruta)
        if ruta.exists() and not isinstance(salud, dict):
            avisos.append(Aviso("no_medido", que="fuentes"))
        else:  # sin el archivo (aún no hay búsqueda completa, o no se pudo leer `publicado`: ya se avisa) no cuenta
            previa = _memoria(memoria_fuentes)
            previa = previa if isinstance(previa, dict) else {}
            nuevos, memoria = de_fuentes(salud, previa)
            # Rachas (P-24.2 LinkedIn bajo; P-24.8 posts sin leer): cuentan solo si de_fuentes contó esta búsqueda.
            contada = memoria["ejecucion"] != str(previa.get("ejecucion") or "")
            avisos += nuevos + de_ritmo_linkedin(salud)
            for clave, contar in (("linkedin_bajos", lambda n: de_linkedin_bajo(salud, n, contada, *umbral_linkedin())),
                                  ("posts_fallidos", lambda n: de_posts_fallidos(salud, n, contada))):
                suyos, cuenta = contar(previa.get(clave))  # una racha en 0 no se guarda
                avisos, memoria = avisos + suyos, {**memoria, **({clave: cuenta} if cuenta else {})}
            Path(memoria_fuentes).write_text(json.dumps(memoria, ensure_ascii=False, sort_keys=True),
                                             encoding="utf-8")
    if pedir_bodegas is not None:
        try:
            bodegas = pedir_bodegas()
            avisos += de_version_anterior(bodegas, ahora)
            if pedir_marca is not None:
                avisos += de_marca(pedir_marca(), bodegas, rama, ahora)
        except Exception as e:  # noqa: BLE001 — nunca se cae ni imprime el error: solo su tipo
            print(f"::warning::No se pudo mirar si la Bodega volvió a la versión anterior ({type(e).__name__}).",
                  file=sys.stderr)
    return avisos, hoy


def _api(sesion=None):
    return GitHub(os.environ.get("GH_REPO", ""), os.environ.get("GH_TOKEN", ""), sesion)


def main(argv=None, ahora=None, sesion=None, base=medir_base, storage=medir_storage, caducidades=CADUCIDADES):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--datos", required=True, help="Carpeta con lo que reúne vigia.yml (gh run list, etc.)")
    ap.add_argument("--fuentes", help="P-18.6: archivo con la memoria de fuentes en cero (cifras y nombres fijos); se "
                    "reescribe (vigia.yml lo guarda en la caché de Actions). Sin él no se mira esa comprobación.")
    ap.add_argument("--firma", help="Archivo con la firma de los avisos de la corrida anterior; se reescribe con la de "
                    "hoy (vigia.yml lo guarda en la caché de Actions). Sin él, unos avisos con el issue abierto se "
                    "comentan siempre.")
    args = ap.parse_args(argv)
    avisos, hoy = revisar(args.datos, ahora, base=base, storage=storage, caducidades=caducidades,
                          pedir_bodegas=lambda: _api(sesion).bodegas_recientes(),
                          pedir_marca=lambda: _api(sesion).marca_buena(), memoria_fuentes=args.fuentes,
                          habilitar=lambda archivo: _api(sesion).habilitar(archivo))
    texto = componer(avisos, hoy)
    print(texto)
    destino = os.environ.get("GITHUB_STEP_SUMMARY")
    if destino:
        with open(destino, "a", encoding="utf-8") as f:
            f.write("## Vigía de avisos\n\n" + texto.replace("\n", "\n\n") + "\n")
    nueva = firma(avisos)
    anterior = _texto(args.firma) if args.firma else None  # None = no se sabe qué avisos había
    entraron = nuevos_avisos(anterior, avisos)
    urgente = any(a.urgente for a in avisos)
    try:
        github = GitHub(os.environ.get("GH_REPO", ""), os.environ.get("GH_TOKEN", ""), sesion)
        hecho = avisar(github, texto, bool(avisos), bool(entraron),
                       mencion(os.environ.get("AVISO_GITHUB_USUARIO")) if urgente else "",
                       urgente=urgente, urgente_nuevo=any(a.urgente for a in entraron))
    except (ErrorGitHub, KeyError, TypeError, ValueError) as e:
        # En rojo: es la única forma de que se vea en Actions que el aviso no llegó.
        print(f"::error::El Vigía no pudo dejar el aviso en GitHub ({e if isinstance(e, ErrorGitHub) else type(e).__name__}).",
              file=sys.stderr)
        sys.exit(1)
    print(f"::notice::Issue del Vigía: {hecho}.", file=sys.stderr)
    if args.firma:
        Path(args.firma).write_text(nueva, encoding="utf-8")


if __name__ == "__main__":
    main()

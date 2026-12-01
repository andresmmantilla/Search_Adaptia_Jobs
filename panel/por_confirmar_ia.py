"""P-21.30 (Oscar, 1 dic): «Por confirmar» revisado por el Claude del operador con UN clic.

El botón «Revisar con Claude» del panel lanza `.github/workflows/por_confirmar_claude.yml`, que:
1. `python -m panel.por_confirmar_ia --listar --salida <archivo>`: las pendientes más útiles (tope `TOPE`) en JSON, con
   los perfiles ANONIMIZADOS (P01, P02…: cargo, países, modalidades e idiomas; sin nombres, correos ni teléfonos) y el
   texto de la vacante con correos, teléfonos y enlaces tapados.
2. Claude (suscripción del cliente, `CLAUDE_CODE_OAUTH_TOKEN`) lee ese archivo y `docs/POR_CONFIRMAR_CLAUDE.md` y
   devuelve las decisiones con el esquema fijo del flujo. Solo puede leer archivos: no tiene la base, ni red, ni git.
3. `python -m panel.por_confirmar_ia --aplicar <decisiones.json>`: valida con el esquema (si el JSON no lo cumple, no
   se aplica NADA) y aplica las de confianza alta con `revision.decidir`, la misma función de los botones de la
   bandeja, anotando «Claude (Andrés)». Las dudosas y las de confianza media o baja quedan pendientes para el operador.

Es la única excepción a «sin IA para juzgar» (CLAUDE.md, contrato §«Por confirmar con Claude»): solo esta bandeja, con
la suscripción del cliente y siempre con respaldo humano (lo que Claude no resuelve queda en la bandeja).
"""
import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from buscador import normalizar, paises
from panel import revision
from panel.repositorio import ErrorRepositorio, hoy

TOPE = 40            # por defecto de `--listar` sin `--tope`
TOPE_MAXIMO = 80     # Oscar, 1 dic: el botón del panel revisa hasta 80 (`tope` del flujo)
LARGO_TEXTO = 900    # caracteres del texto de cada vacante: con 40, la entrada queda en ≈ 15-20 mil tokens
AUTOR = "Claude (Andrés)"
CLAVE_ESTADO = "por_confirmar_claude"  # panel_ajustes: la última corrida (el panel muestra cuántas resolvió/dejó)
_CORREO = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_ENLACE = re.compile(r"(?:https?://|www\.)\S+", re.I)
_TELEFONO = re.compile(r"(?<![\w])\+?\d[\d ().-]{6,}\d(?![\w])")
_MODALIDAD = {"remoto": "remoto", "hibrido": "híbrido", "presencial": "presencial"}
_IDIOMA = {"es": "español", "en": "inglés"}


# ── Esquema de la respuesta (el mismo que `--json-schema` del flujo; pruebas/panel/test_por_confirmar_ia_21_30.py) ──
class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=3, max_length=80)
    decision: Literal["sirve", "solo_base", "descartar", "dudosa"]
    confianza: Literal["alta", "media", "baja"]
    perfiles: list[str] = Field(default_factory=list, max_length=30)
    paises: list[str] = Field(default_factory=list, max_length=60)
    motivo: str = Field(default="", max_length=300)


class Respuesta(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lote: str = Field(min_length=8, max_length=8)
    decisiones: list[Decision] = Field(max_length=TOPE_MAXIMO)


def _sin_contacto(texto):
    """Tapa correos, enlaces y teléfonos (el texto sale del panel hacia Claude)."""
    texto = _CORREO.sub("[correo]", texto or "")
    texto = _ENLACE.sub("[enlace]", texto)
    return _TELEFONO.sub(lambda m: m.group(0) if len(re.sub(r"\D", "", m.group(0))) < 8 else "[teléfono]", texto)


def _version(repo, fecha):
    from panel.ejecutor import validar_version
    version = repo.operativa(fecha)
    return validar_version(version) if version else None


def alias_perfiles(cfg):
    """({perfil_id: "P01"}, lote): perfiles activos ordenados por id; el lote es la huella de esa lista (si los perfiles
    cambian entre listar y aplicar, la respuesta se rechaza)."""
    ids = sorted(str(p.id) for p in (cfg.perfiles if cfg else []) if p.activo)
    lote = hashlib.sha256("|".join(ids).encode()).hexdigest()[:8]
    return {pid: f"P{n:02d}" for n, pid in enumerate(ids, start=1)}, lote


def ficha_perfil(perfil, cargos, nombres):
    """Solo lo necesario para decidir: cargo, países, modalidades e idiomas. Nada que identifique a la persona."""
    otros = [c for c in dict.fromkeys([*perfil.puede_trabajar_en, *perfil.paises_presenciales_extra])
             if c != perfil.vive_en]
    return {"cargo": cargos.get(str(perfil.cargo_id), ""), "vive_en": nombres.get(perfil.vive_en, perfil.vive_en),
            "tambien_puede_trabajar_en": [nombres.get(c, c) for c in otros],
            "modalidades": [_MODALIDAD.get(m, m) for m in perfil.modalidades],
            "idiomas": [_IDIOMA.get(i, i) for i in perfil.idiomas],
            "ingles_hasta": perfil.ingles_maximo if "en" in perfil.idiomas and perfil.ingles_maximo != "sin_filtro"
            else ""}


def _pendientes(repo):
    return sorted(repo.revisiones(estado="pendiente", ligera=True), key=lambda r: -(r.get("prioridad") or 0))


def listar(repo, fecha, tope=TOPE):
    """Lo que lee Claude: lote, perfiles anónimos y las pendientes más útiles (sin nombres, correos ni teléfonos)."""
    from panel.sugerir import sugerir
    cfg = _version(repo, fecha)
    alias, lote = alias_perfiles(cfg)
    nombres = {p["codigo"]: p["nombre"] for p in paises.mundo()["lista"]}
    cargos = {str(c.id): c.nombre for c in (cfg.cargos if cfg else [])}
    perfiles = {str(p.id): p for p in (cfg.perfiles if cfg else [])}
    elegidas = _pendientes(repo)[:tope]
    faltan = [r["vacante_id"] for r in elegidas if "description_full" not in (r.get("catalogo_vacantes") or {})]
    catalogo = repo.filas_catalogo(faltan) if faltan else {}
    vacantes, usados = [], set()
    for r in elegidas:
        datos = revision._datos_ligeros({**(r.get("catalogo_vacantes") or {}), **catalogo.get(r["vacante_id"], {})})
        quienes = sorted({alias[p["perfil_id"]] for p in r.get("perfiles") or [] if p.get("perfil_id") in alias})
        usados |= set(quienes)
        de_cargo = r.get("motivo") in revision.DUDAS_DE_CARGO
        s = sugerir(datos) if not de_cargo and datos.get("titulo") else {}
        lugar, _ = paises.ubicacion_a_mostrar(datos.get("ubicacion"))
        vacantes.append({
            "id": r["vacante_id"], "duda": "cargo" if de_cargo else "lugar", "motivo_de_la_duda": r.get("motivo", ""),
            "cargo_publicado": _sin_contacto(datos.get("titulo", "")),
            "empresa": _sin_contacto(datos.get("empresa", "")), "lugar": _sin_contacto(lugar),
            "modalidad": datos.get("modalidad", ""), "idioma_del_aviso": _IDIOMA.get(datos.get("idioma", ""), ""),
            "frase_del_aviso": _sin_contacto(r.get("pista", "") if de_cargo else (s.get("frase") or r.get("pista", ""))),
            "sugerencia_automatica": ({"decision": s["decision"], "paises": s.get("paises") or [],
                                       "por_que": s.get("motivo", "")} if s.get("decision") else None),
            "podria_servir_a": quienes,
            "texto": _sin_contacto(revision.extracto(datos.get("_descripcion") or "", LARGO_TEXTO))})
    fichas = {a: ficha_perfil(perfiles[pid], cargos, nombres) for pid, a in alias.items()
              if a in usados and pid in perfiles}
    return {"lote": lote, "fecha": fecha, "perfiles": dict(sorted(fichas.items())), "vacantes": vacantes}


def _paises(lista):
    """Códigos válidos para `decidir` (ISO2, LATAM, MUNDO o nombres), o None si alguno no se entiende."""
    validos = set(paises.mundo()["codigos"]) | set(paises.datos()["reconocidos"])
    codigos = []
    for crudo in lista:
        t = str(crudo).strip()
        if normalizar.texto(t) in ("mundo", "todo el mundo", "cualquier pais", "worldwide", "anywhere"):
            nuevos = ["MUNDO"]
        elif t.upper() in validos:
            nuevos = [t.upper()]
        else:
            nuevos = revision.leer_paises(t)
        if not nuevos or "?" in nuevos:
            return None
        codigos += [c for c in nuevos if c not in codigos]
    return codigos


def validar(repo, fecha, crudo, resolver_todo=False):
    """Revisa TODO antes de aplicar nada: el esquema, el lote y que cada entrada tenga sentido (perfiles de esa vacante,
    países reconocidos). Un solo error y no se aplica ninguna. Devuelve (decisiones listas, ya no pendientes)."""
    try:
        respuesta = Respuesta.model_validate(json.loads(crudo) if isinstance(crudo, str) else crudo)
    except (json.JSONDecodeError, ValidationError, TypeError) as e:
        raise ErrorRepositorio(f"La respuesta de Claude no cumple el esquema: {str(e).splitlines()[0][:200]}", 422) from None
    cfg = _version(repo, fecha)
    alias, lote = alias_perfiles(cfg)
    if respuesta.lote != lote:
        raise ErrorRepositorio("Los perfiles cambiaron desde que se listaron las pendientes: no se aplica nada.", 422)
    de_alias = {a: pid for pid, a in alias.items()}
    pendientes = {r["vacante_id"]: r for r in _pendientes(repo)}
    listas, ya_no, vistos, errores = [], [], set(), []
    for n, d in enumerate(respuesta.decisiones, start=1):
        if d.id in vistos:
            errores.append(f"entrada {n}: vacante repetida")
            continue
        vistos.add(d.id)
        if d.id not in pendientes:
            ya_no.append(d.id)  # la decidió el operador mientras tanto: no es un error de formato
            continue
        if d.decision == "dudosa" or (d.confianza != "alta" and not resolver_todo):
            continue  # no se aplica: queda para el operador (y un detalle suyo no anula las demás). Con
            # `resolver_todo` (Oscar, 1 dic, a mano) se aplica toda decisión que no sea «dudosa», con cualquier confianza.
        rev = pendientes[d.id]
        de_cargo = rev.get("motivo") in revision.DUDAS_DE_CARGO
        propios = {alias[p["perfil_id"]] for p in rev.get("perfiles") or [] if p.get("perfil_id") in alias}
        pedidos = sorted({p.strip().upper() for p in d.perfiles})
        codigos = _paises(d.paises)
        if d.decision == "sirve" and not pedidos:
            errores.append(f"entrada {n}: «sirve» sin perfiles")
        elif set(pedidos) - propios:
            errores.append(f"entrada {n}: perfiles que no son de esta vacante")
        elif codigos is None:
            errores.append(f"entrada {n}: país no reconocido")
        elif d.decision in ("sirve", "solo_base") and not de_cargo and not codigos:
            errores.append(f"entrada {n}: falta «paises»")
        else:
            decision = d.decision
            if resolver_todo and decision == "sirve" and d.confianza == "baja":
                decision = "descartar"  # Oscar, 1 dic: lo que no está probado no pasa a un cliente
            listas.append({"id": d.id, "decision": decision, "confianza": d.confianza, "de_cargo": de_cargo,
                           "perfil_ids": {de_alias[a] for a in pedidos}, "paises": codigos, "motivo": d.motivo})
    if errores:
        raise ErrorRepositorio("La respuesta de Claude tiene errores; no se aplica nada: " + "; ".join(errores[:5]), 422)
    return listas, ya_no


def aplicar(repo, fecha, crudo, comprobar=None, resolver_todo=False):
    """Valida todo y aplica solo las de confianza alta (no las dudosas) con `revision.decidir`, como los botones:
    sirve → «Sirve» con sus países, solo para los perfiles que dijo Claude · solo_base → «Sirve» sin perfiles (queda en
    la base con sus países) o, si la duda es el cargo, «No sirve» para ese cargo · descartar → «No sirve»."""
    listas, ya_no = validar(repo, fecha, crudo, resolver_todo)
    total = len(Respuesta.model_validate(json.loads(crudo) if isinstance(crudo, str) else crudo).decisiones)
    resultado = {"resueltas": 0, "asignadas": 0, "dejadas": total - len(listas) - len(ya_no),
                 "ya_decididas": len(ya_no), "fallidas": 0}
    for v in listas:
        if v["decision"] == "sirve":
            decision, codigos, solo = "sirve", v["paises"], v["perfil_ids"]
        elif v["decision"] == "solo_base" and not v["de_cargo"]:
            decision, codigos, solo = "sirve", v["paises"], set()
        else:
            decision, codigos, solo = "no_sirve", [], None
        try:
            r = revision.decidir(repo, v["id"], decision, codigos, False, fecha, "operador", comprobar,
                                 regenerar=False, perfiles=solo, autor=AUTOR)
        except ErrorRepositorio:  # se decidió en este momento desde el panel, o falta la búsqueda de hoy
            resultado["fallidas"] += 1
            continue
        resultado["resueltas"] += 1
        resultado["asignadas"] += r.get("asignadas", 0)
    if resultado["asignadas"]:
        try:  # los borradores de WhatsApp pendientes y sin editar se rehacen con las vacantes confirmadas
            from panel import borradores
            borradores.generar(repo, fecha)
        except Exception as e:  # noqa: BLE001 — las decisiones ya quedaron; el respaldo de Mensajes los rehace
            from buscador import registro
            registro.aviso("por_confirmar_ia:borradores", e)
    return resultado


def a_texto(datos):
    """JSON válido con una vacante por línea: compacto (menos tokens) y legible por partes con la herramienta Read."""
    cabeza = {k: v for k, v in datos.items() if k != "vacantes"}
    lineas = [json.dumps(v, ensure_ascii=False, separators=(",", ":")) for v in datos["vacantes"]]
    return (json.dumps(cabeza, ensure_ascii=False, separators=(",", ":"))[:-1] + ',"vacantes":[\n'
            + ",\n".join(lineas) + "\n]}\n")


def anotar(repo, **valores):
    """La última corrida en `panel_ajustes` (solo cifras y estado: nada de clientes)."""
    actual = dict(repo.ajuste(CLAVE_ESTADO, {}) or {})
    actual.update(valores, actualizado=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    repo.guardar_ajuste(CLAVE_ESTADO, actual)
    return actual


def main(argv=None):
    p = argparse.ArgumentParser(description="«Por confirmar» con Claude (P-21.30).")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--listar", action="store_true", help="escribe las pendientes anónimas en JSON")
    g.add_argument("--aplicar", metavar="DECISIONES_JSON", help="valida y aplica la respuesta de Claude")
    g.add_argument("--estado", choices=("sin_token", "fallo"), help="anota que la corrida no pudo revisar")
    p.add_argument("--salida", help="archivo para --listar (por defecto, la salida estándar)")
    p.add_argument("--tope", type=int, default=TOPE)
    p.add_argument("--resolver-todo", action="store_true",
                   help="aplica toda decisión que no sea «dudosa», con cualquier confianza (a mano, Oscar 1 dic)")
    a = p.parse_args(argv)
    from panel.repositorio import RepositorioSupabase
    repo, fecha = RepositorioSupabase(), hoy()
    if a.estado:
        # Sin token el botón se oculta; un fallo lo deja visible y el panel lo cuenta.
        anotar(repo, configurado=a.estado != "sin_token", ultima={"estado": a.estado, "fecha": fecha})
        print(f"Por confirmar con Claude: {a.estado}.")
        return 0
    if a.listar:
        datos = listar(repo, fecha, max(1, min(a.tope, TOPE_MAXIMO)))
        texto = a_texto(datos)
        if a.salida:
            with open(a.salida, "w", encoding="utf-8") as f:
                f.write(texto)
        else:
            sys.stdout.write(texto)
        print(f"Pendientes listadas: {len(datos['vacantes'])}.", file=sys.stderr)  # solo la cifra en el registro
        return 0
    with open(a.aplicar, encoding="utf-8") as f:
        crudo = f.read()
    from buscador import verificar_enlaces
    try:
        resultado = aplicar(repo, fecha, crudo, comprobar=verificar_enlaces.comprobar,
                            resolver_todo=a.resolver_todo)
    except ErrorRepositorio as e:
        anotar(repo, configurado=True, ultima={"estado": "rechazada", "fecha": fecha, "motivo": e.mensaje[:300]})
        print(f"No se aplicó nada: {e.mensaje}", file=sys.stderr)
        return 1
    except Exception:  # noqa: BLE001 — red o base caídas a mitad: el panel lo cuenta como fallo, no como éxito
        anotar(repo, configurado=True, ultima={"estado": "fallo", "fecha": fecha})
        raise
    anotar(repo, configurado=True, ultima={"estado": "lista", "fecha": fecha, **resultado})
    print("Por confirmar con Claude: " + ", ".join(f"{k} {v}" for k, v in resultado.items()) + ".")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

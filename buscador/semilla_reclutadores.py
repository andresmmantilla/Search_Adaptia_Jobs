"""Semilla de reclutadores (P-21.38, decisión de Oscar del 1 dic: Apify en PLAN GRATIS, USD 5 al mes).

Con USD 0,16 al día no alcanza para buscar posts a ciegas cada día. Lo más rentable es seguir a quien ya publica ofertas
(~61 % de sus posts son ofertas válidas, `buscador/reclutadores.py`). Esta búsqueda ÚNICA, a mano, solo sirve para
DESCUBRIR muchos de esos autores en español:

- Consultas (P-21.39): SIEMPRE frase de reclutador en español (`apify.seguimiento.semilla.frases`, cada una con como
  mucho 5 términos unidos con OR) × un cargo de los perfiles activos que hablan español (sus primeros términos de
  `refuerzo.terminos_post`): primero sin lugar (lo que más posts trae) y después × los lugares de esos perfiles (los
  países donde viven y donde aceptan trabajar, «latam» si alguno vive en LATAM y acepta remoto, «remoto» si alguno lo
  acepta). Nunca frase × lugar sin cargo: en la corrida 46590916637 esas consultas trajeron posts de cualquier oficio
  que el filtro descarta («sin cargo del mapa») y, con el país en la consulta, LinkedIn devuelve muy pocos. Solo textos
  fijos, nombres de países y cargos: nada de una persona (ni su ciudad).
- Ventana larga: los posts de los últimos `dias` con `postedLimit` y orden por fecha (`por_fecha`, P-21.39): con
  `postedLimitDate` y relevancia el actor tardaba 162 s por consulta y la tanda se pasaba de su tiempo (TIMED-OUT).
- Cada consulta pide `posts_por_consulta` (30, entre 20 y 40) posts; lo reservado en cada corrida de 4 consultas es
  fijo (`posts_por_corrida` = 30 posts): Apify nunca cobra más que eso (`maxTotalChargeUsd`) y casi ninguna consulta
  de frase × cargo trae tantos (medido el 1 dic: 2 a 4 posts al mes), así que el tope alcanza para las 80 consultas.
- Una corrida que Apify no completa (FAILED, TIMED-OUT, ABORTED) se reintenta UNA vez con la mitad de posts por
  consulta y de reserva; otro error no se relanza (la corrida pudo cobrar). Una tanda perdida no para la semilla: sigue
  con la siguiente (se para tras `FALLOS_SEGUIDOS_MAX` tandas seguidas perdidas, sin saldo o con la llave rechazada).
- Un autor (persona o página de empresa) entra al registro privado si publicó al menos una oferta VÁLIDA (el mismo filtro
  de `publicaciones_apify.buscar_posts`: ficha formal o post entregable) escrita en ESPAÑOL. Las reglas de alta, tope
  (300), baja y borrado son las de siempre (`reclutadores.actualizar`). Lo que se encontró no se entrega: la semilla
  solo descubre autores; sus ofertas nuevas llegan con el seguimiento diario.
- Gasto: una reserva aparte (`apify.ReservaAparte`) de hasta `tope_usd` (1,5), siempre dentro del tope del mes, con
  el control CENTRAL de Supabase (sin él no gasta). Lo que gaste se descuenta de los días que quedan del mes
  (`apify.Control.repartir`) y, el mismo día, no le quita su ritmo a la Bodega (`ritmo_extra`).
- La marca `semilla_reclutadores` de `panel_ajustes` ({fecha, usd_reservado}) se guarda ANTES de llamar a Apify; si una
  semilla corrió hace menos de `DIAS_ENTRE_SEMILLAS`, no se repite (salvo `--forzar`).
- Nada de los autores (enlaces, nombres, textos) sale de la tabla `reclutadores`: el resumen solo trae cifras.

Se lanza en Actions > «Semilla de reclutadores» > Run workflow (`.github/workflows/semilla_reclutadores.yml`).
"""
import argparse
from datetime import date
import os
import sys

from buscador import apify, etiquetas, paises, reclutadores
from buscador.fuentes import publicaciones_apify

MARCA = "semilla_reclutadores"
DIAS_ENTRE_SEMILLAS = 20  # una al mes como mucho (con margen): dos seguidas por error no gastan dos veces
TOPE_USD = 1.5
TOPE_MAXIMO_USD = 2.5
POSTS_POR_CONSULTA, POSTS_POR_CONSULTA_MIN, POSTS_POR_CONSULTA_MAX = 30, 20, 40
POSTS_POR_CORRIDA = 30  # lo que se reserva por corrida (Apify corta ahí: `maxTotalChargeUsd`)
POSTS_REINTENTO_MIN = 10  # el reintento pide la mitad de posts por consulta, nunca menos que esto
REINTENTABLES = frozenset({"FAILED", "TIMED-OUT", "ABORTED", "TIMEOUT"})  # Apify no completó la corrida
FALLOS_SEGUIDOS_MAX = 3  # tandas seguidas sin éxito (tras su reintento): Apify no está respondiendo, se para


def ritmo_extra(valor, hoy):
    """Lo que la semilla reservó hoy (0 si fue otro día): la Bodega lo suma a su ritmo de hoy, como con la recuperación,
    para que la reserva aparte no le quite el día."""
    valor = valor if isinstance(valor, dict) else {}
    try:
        return float(valor.get("usd_reservado") or 0) if valor.get("fecha") == hoy else 0.0
    except (TypeError, ValueError):
        return 0.0


def cifras_salud(valor):
    """Para la salud diaria del seguimiento: la fecha, los autores nuevos y los USD de la última semilla (solo cifras)."""
    valor = valor if isinstance(valor, dict) else {}
    if not valor.get("fecha"):
        return {}
    salida = {"semilla_fecha": str(valor["fecha"])[:10]}
    for k in ("autores_nuevos", "usd_reservado"):
        if isinstance(valor.get(k), (int, float)) and not isinstance(valor.get(k), bool):
            salida[f"semilla_{k}"] = valor[k]
    return salida


def reciente(valor, hoy, dias=DIAS_ENTRE_SEMILLAS):
    """¿Corrió una semilla hace menos de `dias`?"""
    try:
        fecha = date.fromisoformat(str((valor or {}).get("fecha") or ""))
    except (TypeError, ValueError, AttributeError):
        return False
    return (date.fromisoformat(hoy) - fecha).days < dias


def _hablan_espanol(roles):
    return [(rol, p) for rol in roles or () for p in rol.get("_perfiles") or ()
            if "es" in (p.get("idiomas") or ("es", "en"))]


def lugares(perfiles):
    """Los lugares de las consultas: «remoto» y «latam» (si tocan) y los países (su nombre) donde viven y donde aceptan
    trabajar los perfiles en español, el de más perfiles primero. Nunca una ciudad."""
    nombres = {p["codigo"]: p["nombre"] for p in paises.datos()["paises"]}
    latam = set((paises.regiones_busqueda().get("latam") or {}).get("miembros") or ()) or set(nombres)
    remotos = [p for p in perfiles if "remoto" in (p.get("modalidades") or ())]
    salida = ["remoto"] if remotos else []
    if any(p.get("vive_en") in latam for p in remotos):
        salida.append("latam")
    cuenta = {}
    for p in perfiles:
        for c in dict.fromkeys([p.get("vive_en"), *(p.get("puede_trabajar_en") or ()),
                                *(p.get("paises_presenciales_extra") or ())]):
            if c in nombres:
                cuenta[c] = cuenta.get(c, 0) + 1
    return salida + [nombres[c] for c in sorted(cuenta, key=lambda c: (-cuenta[c], c))]


def terminos(pares, mapa, por_cargo=1):
    """Los primeros `por_cargo` nombres en español de cada cargo de los perfiles en español (sin repetir)."""
    from buscador.refuerzo import terminos_post
    por_id = {f["id"]: f for f in mapa or ()}
    salida = []
    for rol, _ in pares:
        familia = por_id.get(next(iter(rol.get("familias") or []), None))
        for t in (terminos_post(familia, "es")[:max(0, int(por_cargo))] if familia else []):
            if t not in salida:
                salida.append(t)
    return salida


def consultas(frases, terminos_cargo, lugares_, maximo):
    """P-21.39: siempre frase × cargo. Por cargo, primero sus frases sin lugar y después × cada lugar; los cargos
    intercalados para que con `maximo` toquen todos (y todas las frases) antes que los lugares. Sin repetir. Sin cargos
    no hay consultas (una frase de reclutador sola trae posts de cualquier oficio)."""
    from buscador.refuerzo import _intercalar
    frases = [str(f).strip() for f in frases or () if str(f).strip()]
    por_cargo = [[f'{f} "{t}"' for f in frases] + [f'{f} "{t}" {lugar}' for lugar in lugares_ for f in frases]
                 for t in terminos_cargo]
    return _intercalar(por_cargo)[:max(0, int(maximo))]


def posts_por_consulta(cfg):
    """El `maxPosts` de cada consulta: `posts_por_consulta` (30), siempre entre 20 y 40. Pedir más no cuesta más: Apify
    cobra los posts que trae, y nunca más que lo reservado por corrida."""
    try:
        n = int(cfg.get("posts_por_consulta", POSTS_POR_CONSULTA))
    except (TypeError, ValueError):
        n = POSTS_POR_CONSULTA
    return max(POSTS_POR_CONSULTA_MIN, min(POSTS_POR_CONSULTA_MAX, n))


class SoloEspanol:
    """`al_valer` de `buscar_posts` que solo anota en el observador las ofertas válidas escritas en español."""

    def __init__(self, observador):
        self.observador, self.validas, self.en_espanol = observador, 0, 0

    def __call__(self, item, cruda, post=None):
        self.validas += 1
        texto = (cruda or {}).get("descripcion") or publicaciones_apify._campo(item or {}, "content", "text")
        idioma = (post or {}).get("idioma") or etiquetas.idioma(str(texto or ""))
        if idioma != "es":
            return
        self.en_espanol += 1
        self.observador.anotar(item, cruda, post)


def sembrar(cfg_apify, hoy, roles, mapa, registro, control, buscar, sirve=None, marca=None, tope_usd=None):
    """La semilla. `buscar(consultas, validas, control_gasto, al_valer, **opciones)` corre `buscar_posts` (opciones:
    maximo, por_consulta, dias). `marca(valor)` guarda la marca durable antes de gastar. Devuelve el resumen (solo
    cifras). Lanza si no puede leer o escribir el registro (eso es una avería de la semilla)."""
    cfg_seguimiento = (cfg_apify or {}).get("seguimiento") or {}
    cfg = cfg_seguimiento.get("semilla") or {}
    # El tope pedido en la corrida nunca pasa de `tope_maximo_usd` (2,5): un «15» por «1,5» no se come el mes.
    tope = min(float(cfg.get("tope_usd", TOPE_USD) if tope_usd is None else tope_usd),
               float(cfg.get("tope_maximo_usd", TOPE_MAXIMO_USD)))
    pares = _hablan_espanol(roles)
    lista = consultas(cfg.get("frases") or (), terminos(pares, mapa, cfg.get("terminos_por_cargo", 1)),
                      lugares([p for _, p in pares]), cfg.get("consultas_max", 80))
    validas = {f for rol in roles or () for f in (rol.get("familias") or [])[:1]}
    resumen = {"perfiles_en_espanol": len(pares), "consultas_previstas": len(lista), "tope_usd": tope, "corridas": 0,
               "consultas": 0, "publicaciones": 0, "ofertas_validas": 0, "ofertas_en_espanol": 0,
               "usd_reservado": 0.0, "usd_reportado": 0.0, "corridas_fallidas": 0, "tandas_perdidas": 0,
               "estados_fallidos": {}}
    if not lista or not validas:
        resumen["omitida"] = "sin perfiles activos en español o sin cargos que buscar"
        resumen.pop("estados_fallidos")
        return resumen
    filas = registro.leer()  # antes de gastar: sin registro no hay dónde anotar a nadie
    observador = reclutadores.Observador(sirve)
    al_valer = SoloEspanol(observador)
    tanda = max(1, int(cfg.get("consultas_por_corrida", 4)))
    por_consulta = posts_por_consulta(cfg)
    # Lo reservado por corrida (y lo más que Apify cobra en ella): `posts_por_corrida` posts (30).
    por_corrida = max(por_consulta, int(cfg.get("posts_por_corrida", POSTS_POR_CORRIDA)))

    def anotar_marca(usado):
        if marca:
            marca({"fecha": hoy, "usd_reservado": round(usado, 6)})

    aparte = apify.ReservaAparte(control, tope, al_reservar=anotar_marca)
    try:
        with aparte:
            _tandas(lista, tanda, por_consulta, por_corrida, validas, aparte, al_valer, buscar, resumen,
                    int(cfg.get("dias", 30)))
    finally:  # aunque algo falle a mitad, lo ya pagado deja sus autores anotados
        _aviso_fallos(resumen)
        _anotar(resumen, aparte, al_valer, observador, filas, registro, hoy, marca,
                int(cfg_seguimiento.get("autores_max", reclutadores.MAX_AUTORES)))
    return resumen


def _tandas(lista, tanda, por_consulta, por_corrida, validas, aparte, al_valer, buscar, resumen, dias):
    """Las corridas de Apify, de `tanda` consultas, hasta que se acabe la lista, el tope o el saldo. P-21.39: una tanda
    que no se completa se reintenta una vez (`_correr_tanda`); si se pierde, se sigue con la siguiente (tras
    `FALLOS_SEGUIDOS_MAX` tandas seguidas perdidas, se para con aviso)."""
    seguidos = 0
    for inicio in range(0, len(lista), tanda):
        parte = lista[inicio:inicio + tanda]
        stats = _correr_tanda(parte, por_consulta, por_corrida, validas, aparte, al_valer, buscar, resumen, dias)
        if stats is None:  # se paró (tope, saldo, llave): el aviso ya está en el resumen
            return
        if stats.get("error"):
            resumen["tandas_perdidas"] += 1
            seguidos += 1
            if seguidos >= FALLOS_SEGUIDOS_MAX:
                resumen["aviso"] = _unir(resumen.get("aviso"), f"{seguidos} tandas seguidas fallaron en Apify: la "
                                         "semilla se detuvo (lo encontrado hasta aquí quedó anotado)")
                return
            continue
        seguidos = 0
        resumen["corridas"] += 1
        resumen["consultas"] += int(stats.get("consultas") or len(parte))
        resumen["publicaciones"] += int(stats.get("publicaciones") or 0)


def _correr_tanda(parte, por_consulta, por_corrida, validas, aparte, al_valer, buscar, resumen, dias):
    """Una tanda: la corrida y, si Apify no la completó (`REINTENTABLES`), un reintento con la mitad de posts por
    consulta y de reserva. Devuelve las estadísticas de la última corrida, o None si la semilla debe parar. Otro error
    (inicio sin confirmar, estado o dataset sin leer: la corrida pudo cobrar o seguir viva) no se relanza."""
    mitad = max(POSTS_REINTENTO_MIN, por_consulta // 2)
    for cada_una, maximo in ((por_consulta, por_corrida), (mitad, max(mitad, por_corrida // 2))):
        if aparte.libre_hoy() < publicaciones_apify.costo_posts(min(cada_una, maximo), 1):
            resumen["aviso"] = _unir(resumen.get("aviso"), "se acabó el tope de la semilla")
            return None
        _, _, stats = buscar(parte, validas, aparte, al_valer, maximo=maximo, por_consulta=cada_una, dias=dias,
                             por_fecha=True)
        resumen["usd_reportado"] = round(resumen["usd_reportado"] + float(stats.get("usd_reportado") or 0), 6)
        corte = _motivo_corte(stats)
        if corte:
            clave, texto = corte
            resumen[clave] = _unir(resumen.get(clave), texto)
            if stats.get("credito_agotado"):
                resumen["credito_agotado"] = True
            return None
        if not stats.get("error"):
            return stats
        estado = str(stats.get("estado") or "sin estado")[:20]
        resumen["corridas_fallidas"] += 1
        resumen["estados_fallidos"][estado] = resumen["estados_fallidos"].get(estado, 0) + 1
        if estado not in REINTENTABLES:
            return stats
    return stats


def _aviso_fallos(resumen):
    """El aviso de las corridas que no se completaron (cuántas y con qué estado de Apify; solo cifras y textos
    fijos). Sin fallos, no deja rastro en el resumen."""
    estados = resumen.pop("estados_fallidos", None) or {}
    if not estados:
        return
    detalle = ", ".join(f"{k} ×{v}" for k, v in sorted(estados.items()))
    perdidas = resumen.get("tandas_perdidas", 0)
    resumen["aviso"] = _unir(resumen.get("aviso"), (
        f"{resumen['corridas_fallidas']} corrida(s) de Apify no se completaron ({detalle}); "
        + (f"{perdidas} tanda(s) se perdieron" if perdidas else "todas salieron al reintentar con menos posts")))


def _unir(previo, texto):
    return f"{previo}; {texto}"[:400] if previo else texto


def _motivo_corte(stats):
    """(«aviso» o «error», texto) si la semilla debe parar tras esta corrida; None si sigue. Solo una llave rechazada
    es una avería; sin saldo en Apify (402) se para en verde con aviso. P-21.39: el fallo de una corrida NO corta la
    semilla (se reintenta y se sigue, `_tandas`)."""
    if stats.get("omitida"):
        return "aviso", stats["omitida"]
    if stats.get("clave_invalida"):
        return "error", stats.get("error") or "Apify rechazó la clave (APIFY_TOKEN)"
    if stats.get("credito_agotado"):
        return "aviso", ("Apify no tiene más saldo este mes: la semilla se detuvo sola (no es una avería); lo encontrado "
                         "hasta aquí quedó anotado")
    return None


def _anotar(resumen, aparte, al_valer, observador, filas, registro, hoy, marca, autores_max):
    """Escribe en el registro los autores de las ofertas válidas en español y completa el resumen."""
    resumen["usd_reservado"] = round(aparte.usado, 6)  # lo reservado de verdad (un fallo no trae sus cifras)
    resumen.update(ofertas_validas=al_valer.validas, ofertas_en_espanol=al_valer.en_espanol,
                   autores_con_oferta_en_espanol=len(observador.autores))
    escribir, borrar, cifras = reclutadores.actualizar(filas, observador.autores, hoy, autores_max)
    if escribir:
        registro.escribir(escribir)
    if borrar:
        registro.borrar_vencidas(hoy)
    resumen.update(cifras, autores_nuevos=len(set(observador.autores) - set(filas)))
    if aparte.usado and marca:  # lo usado y los autores nuevos, para la salud diaria (la marca ya se guardó antes)
        marca({"fecha": hoy, "usd_reservado": round(aparte.usado, 6), "autores_nuevos": resumen["autores_nuevos"]})
    if resumen["publicaciones"]:
        resumen["validas_por_100_posts"] = round(100 * al_valer.validas / resumen["publicaciones"], 1)
    return resumen


def texto_resumen(resumen):
    """El resumen para Actions (solo cifras y textos fijos)."""
    filas = [("Perfiles activos en español", "perfiles_en_espanol"), ("Consultas previstas", "consultas_previstas"),
             ("Consultas hechas", "consultas"), ("Corridas de Apify fallidas", "corridas_fallidas"),
             ("Tandas perdidas (fallaron dos veces)", "tandas_perdidas"),
             ("Posts leídos", "publicaciones"), ("Ofertas válidas", "ofertas_validas"),
             ("Ofertas válidas en español", "ofertas_en_espanol"),
             ("Autores con oferta en español", "autores_con_oferta_en_espanol"), ("Autores nuevos", "autores_nuevos"),
             ("Autores en el registro", "autores_registrados"), ("Autores seguidos", "autores_seguidos"),
             ("USD reservados", "usd_reservado"), ("USD informados por Apify", "usd_reportado")]
    lineas = ["## Semilla de reclutadores (P-21.38)", "", "| Cifra | Valor |", "|---|---|"]
    lineas += [f"| {n} | {resumen.get(k, 0)} |" for n, k in filas]
    for k in ("omitida", "aviso", "error"):
        if resumen.get(k):
            lineas.append(f"\n**{k.capitalize()}:** {resumen[k]}")
    return "\n".join(lineas) + "\n"


def central_activo():
    """(activo, motivo): el estado central de Supabase está en uso, con la MISMA regla que la Bodega
    (`buscador.preparar`): la variable `ESTADO_SUPABASE_ACTIVO` o la marca de la instalación automática en
    `estado_operativo` (solo lectura por REST; sin migraciones ni respaldos). En vivo, la variable no existe: la pone en
    la Bodega el paso «Preparar Supabase» a partir de esa marca (fallo del 1 dic, corrida 46589673235)."""
    if os.environ.get("ESTADO_SUPABASE_ACTIVO", "").lower() == "true":
        return True, ""
    from buscador import preparar
    try:
        if preparar.trasladada_rest():
            return False, preparar.TRASLADADA
        if preparar.marca():
            return True, ""
    except RuntimeError as e:  # texto fijo, sin datos
        return False, str(e)
    return False, "sin estado central de Supabase (instalación automática sin hacer): la semilla no gasta sin él"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Semilla única de reclutadores en español (P-21.38)")
    ap.add_argument("--tope-usd", type=float, default=None, help="tope de esta semilla (por defecto, el de config)")
    ap.add_argument("--forzar", action="store_true", help=f"correr aunque haya otra de hace menos de {DIAS_ENTRE_SEMILLAS} días")
    args = ap.parse_args(argv)
    from buscador import bodega, entrega, familias
    from buscador.estado_operativo import Central
    from buscador.http import Cliente
    from panel import ejecutor
    from panel.repositorio import RepositorioSupabase, hoy as hoy_bogota

    def salir(resumen, codigo):
        texto = texto_resumen(resumen)
        print(texto)
        destino = os.environ.get("GITHUB_STEP_SUMMARY")
        if destino:
            with open(destino, "a", encoding="utf-8") as f:
                f.write(texto)
        return codigo

    token = os.environ.get("APIFY_TOKEN", "")
    if not token:
        return salir({"error": "falta el secreto APIFY_TOKEN"}, 1)
    activo, motivo = central_activo()
    if not activo:
        return salir({"error": motivo}, 1)
    hoy = hoy_bogota()
    try:
        repo = RepositorioSupabase()
        previa = repo.ajuste(MARCA)
        version = repo.operativa(hoy)
    except Exception as e:  # noqa: BLE001 — sin Supabase no se gasta nada
        return salir({"error": f"Supabase no respondió ({type(e).__name__})"}, 1)
    if reciente(previa, hoy) and not args.forzar:
        return salir({"omitida": f"ya corrió una semilla hace menos de {DIAS_ENTRE_SEMILLAS} días (marca «forzar» para repetirla)"}, 0)
    if not version:
        return salir({"omitida": "no hay una versión vigente del panel (sin perfiles activos)"}, 0)
    registro = reclutadores.Registro.abrir()
    if registro is None:
        return salir({"error": "faltan las credenciales de Supabase"}, 1)
    with ejecutor.activar(version, hoy):
        cfg = bodega.config()
        roles = entrega.config()["roles"]
        mapa = familias.mapa()
        central = Central({}, lambda datos: None)
        control = central.control_apify(hoy, *bodega._topes_apify(cfg))
        build = cfg["apify"].get("build_publicaciones") or None

        def buscar(lista, validas, control_gasto, al_valer, **opciones):
            return publicaciones_apify.buscar_posts(Cliente(), cfg["apify"].get("actor_publicaciones", ""), lista, validas,
                                                    hoy, token=token, control_gasto=control_gasto, build=build,
                                                    max_dias=cfg["dias_maximos"], al_valer=al_valer, **opciones)
        # Con «forzar» el mismo día, la marca suma lo de la semilla anterior de hoy (la Bodega lo suma a su ritmo).
        base = ritmo_extra(previa, hoy)

        def marca(valor):
            repo.guardar_ajuste(MARCA, dict(valor, usd_reservado=round(base + float(valor["usd_reservado"]), 6)))
        try:
            resumen = sembrar(cfg["apify"], hoy, roles, mapa, registro, control, buscar,
                              sirve=lambda v: any(bodega._encaja(v, rol, roles) for rol in roles),
                              marca=marca, tope_usd=args.tope_usd)
        except RuntimeError as e:  # el registro dice solo el tipo de fallo o el código HTTP
            return salir({"error": str(e)}, 1)
        except Exception as e:  # noqa: BLE001 — Supabase u otro fallo: solo el tipo, nunca datos
            return salir({"error": f"la semilla falló ({type(e).__name__})"}, 1)
    return salir(resumen, 1 if resumen.get("error") else 0)


if __name__ == "__main__":
    sys.exit(main())

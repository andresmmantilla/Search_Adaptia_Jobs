"""P-21.22 (decisión de Oscar, 30 nov): en las pasadas enfocadas («Buscar ahora» y la segunda del Reloj) el esfuerzo va
primero a quien está más grave. Gravedad = cuánto le falta hoy respecto a su umbral de aviso (min(meta, 10); la
Comunidad, min(meta, 5)): 1 con 0 recibidas, 0 si ya llegó al umbral aunque siga bajo su meta. Desempate: días
seguidos en 0 y días seguidos bajo el umbral antes de hoy (como «días seguidos bajo» de la cobertura, P-16.1).
Solo cambia el ORDEN y el REPARTO del esfuerzo (turnos, vueltas, consultas de posts, orden al completar); nunca las
reglas de selección ni el gasto. Sin IA: cuenta asignaciones."""
from panel import afinidad
from buscador import cobertura, registro

PISO = 0.25          # peso mínimo de quien ya tiene algunas: recibe después y menos, pero nunca queda fuera
DIAS_DESEMPATE = 7   # días anteriores que se miran para el desempate
VUELTAS_MAX = cobertura.VUELTAS_FALTANTES  # la más grave tiene todas; quien está en su umbral, una


def valor(recibidas, umbral):
    """Gravedad en [0, 1]: la fracción del umbral que le falta hoy."""
    umbral = max(1, int(umbral or 0))
    return round(max(0, umbral - int(recibidas or 0)) / umbral, 4)


def vueltas(gravedad):
    """Vueltas por combinación en la búsqueda enfocada: 3 con gravedad 1 (en 0), 2 a mitad de camino, 1 en su umbral."""
    return 1 + round(max(0.0, min(1.0, gravedad)) * (VUELTAS_MAX - 1))


def prioridad(g):
    """Número único para ordenar y pesar: la gravedad manda; los días seguidos solo desempatan (menos de 0,01)."""
    return round(g["gravedad"] + min(g.get("dias_en_cero", 0), DIAS_DESEMPATE) / 1000
                 + min(g.get("dias_bajo", 0), DIAS_DESEMPATE) / 10000, 6)


def factor_peso(g):
    """Multiplica el peso de turnos de la persona en el modo enfocado: 1,25 en 0; 0,55 con 7 de 10; 0,25 en su umbral."""
    return PISO + (g or {}).get("prioridad", 0)


def calcular(repo, version, fecha, ids, ejecuciones=None):
    """{perfil_id: {gravedad, prioridad, hoy, umbral, dias_en_cero, dias_bajo, vueltas}} de los perfiles `ids`. Hoy =
    lo asignado en la ejecución de hoy; los días anteriores, las últimas ejecuciones (como mucho `DIAS_DESEMPATE`).
    Si algo no se puede leer devuelve {} con un aviso sin datos de clientes: la pasada reparte como antes."""
    ids = {str(x) for x in ids or ()}
    if not ids:
        return {}
    try:
        from panel.ejecutor import validar_version
        cfg = validar_version(version)
        umbrales = afinidad.umbrales_aviso(cfg)
        todas = [e for e in (ejecuciones if ejecuciones is not None else repo.ejecuciones()) or []
                 if str(e.get("fecha", "")) <= fecha]
        de_hoy = [e for e in todas if str(e.get("fecha", "")) == fecha][:1]
        antes = [e for e in todas if str(e.get("fecha", "")) < fecha][:DIAS_DESEMPATE]
        conteo = repo.asignaciones_por_perfil([str(e["id"]) for e in de_hoy + antes])
        salida = {}
        for p in cfg.perfiles:
            pid = str(p.id)
            if pid not in ids:
                continue
            umbral = umbrales[p.id]
            hoy_n = conteo.get((str(de_hoy[0]["id"]), pid), 0) if de_hoy else 0
            g = {"gravedad": valor(hoy_n, umbral), "hoy": hoy_n, "umbral": umbral,
                 "dias_en_cero": _seguidos(antes, conteo, pid, lambda n: n == 0),
                 "dias_bajo": _seguidos(antes, conteo, pid, lambda n, u=umbral: n < u)}
            g["prioridad"] = prioridad(g)
            g["vueltas"] = vueltas(g["gravedad"])
            salida[pid] = g
        return salida
    except Exception as e:  # noqa: BLE001 — sin gravedad, la pasada enfocada reparte como antes
        registro.aviso("gravedad:calcular", e)
        return {}


def calcular_noche(repo, version, fecha):
    """P-21.26: la gravedad de TODAS las personas activas para la Bodega de la noche. A esa hora el día aún no tiene
    asignaciones (todas darían 1), así que se mide con el último día con ejecución: lo que recibió cada persona ese día
    frente a su umbral. Solo reparte la profundidad (páginas y nombres de más para quien va peor, `cobertura.gravedades`);
    no cambia los turnos ni quién recibe la primera página. {} si no hay días anteriores o algo no se puede leer."""
    try:
        from panel.ejecutor import validar_version
        ejecuciones = repo.ejecuciones() or []
        anterior = max((str(e.get("fecha", "")) for e in ejecuciones if str(e.get("fecha", "")) < fecha), default="")
        if not anterior:
            return {}
        ids = {str(p.id) for p in validar_version(version).perfiles_activos()}
        return calcular(repo, version, anterior, ids, ejecuciones=ejecuciones)
    except Exception as e:  # noqa: BLE001 — sin gravedad, la noche reparte como antes
        registro.aviso("gravedad:noche", e)
        return {}


def _seguidos(ejecuciones, conteo, pid, cumple):
    n = 0
    for e in ejecuciones:  # de la más reciente a la más antigua
        if not cumple(conteo.get((str(e["id"]), pid), 0)):
            break
        n += 1
    return n


def clave_orden(gravedades, pid):
    """Para `sorted`: primero la más grave (sin dato, al final)."""
    return -(gravedades.get(str(pid)) or {}).get("prioridad", -1)

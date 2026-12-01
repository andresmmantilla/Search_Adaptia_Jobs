"""LinkedIn: buscador público de empleos (sin sesión, sin cookie).

Cada familia del mapa se busca en cada país y en remoto para LATAM, con sus consultas unidas por OR (LinkedIn lo acepta:
probado el 28 oct 2026). Hay más combinaciones que las que caben en una noche sin que LinkedIn bloquee, así que cada
corrida toma las combinaciones que hace más tiempo no se revisan y les pide los avisos desde la última revisión
(entre 1 y 30 días). En unos días se cubre todo, y la bodega guarda 30 días.
"""
import html
import re
import time
from collections import Counter
from datetime import datetime, timedelta, timezone

from buscador import cobertura, enlaces, paises
from buscador import ficha as ficha_texto

NOMBRE = "LinkedIn"
BUSQUEDA = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
AVISO = "https://www.linkedin.com/jobs-guest/jobs/api/jobPosting/"
CERRADO = re.compile(r"No longer accepting applications|Ya no se aceptan solicitudes|closed-job", re.I)
# Contrato v39: lo que dijo cada ficha leída en esta búsqueda (abierta o cerrada, con la hora), para que valga como
# comprobación del enlace sin volver a preguntarle a LinkedIn. Enlace → {estado, motivo, comprobada_en}.
FICHAS = {}


def _anotar_ficha(enlace, titulo, pagina):
    from buscador import verificar_enlaces
    estado, motivo = verificar_enlaces.ficha_linkedin(pagina, titulo)
    if estado != "pendiente":
        FICHAS[enlace] = {"estado": estado, "motivo": motivo, "destino": AVISO + enlace.rstrip("/").rsplit("/", 1)[-1],
                          "comprobada_en": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")}
# Lugares de búsqueda además de cada país: remoto para toda la región
LUGARES_EXTRA = [("LATAM", {"location": "Latin America"}), ("REMOTO", {"location": "Latin America", "f_WT": "2"}),
                 ("REMOTO_MUNDO", {"location": "Worldwide", "f_WT": "2"}),
                 ("REMOTO_ES", {"location": "Spain", "f_WT": "2"})]


# P-20.6 (decisión de Oscar, 30 nov: PRUEBA con vuelta atrás; cambia la D-19 «mismo ritmo»). Un bloqueo duro es una
# respuesta que no es un freno pasajero: 999, una redirección al inicio de sesión o una página de captcha.
ESPERA_429_HOY = (45, 75)  # la espera de `http.Cliente` ante un 429: el ritmo de siempre de la Bodega y el refuerzo
_RUTA_LOGIN = re.compile(r"/(?:authwall|login|uas/login|checkpoint|signup)(?:[/?]|$)", re.I)
_CAPTCHA = re.compile(r"captcha|security verification|verify (?:you are|you're) human|quick security check", re.I)
_CONTENIDO = ("urn:li:jobPosting", "show-more-less-html__markup", "top-card-layout")
DEVUELTO_DURO = "bloqueo duro"
DEVUELTO_429 = "muchos 429"


def bloqueo_duro(r):
    """True si la respuesta es un bloqueo duro: 999, redirección a login/authwall o captcha (solo en una página sin
    tarjetas ni ficha y con 200, para no confundir un texto cualquiera ni el cuerpo de un 429 con un captcha)."""
    if r is None:
        return False
    if r.status_code == 999:
        return True
    destino = str(getattr(r, "url", "") or "")
    if _RUTA_LOGIN.search(destino.split("linkedin.com", 1)[-1]) and "linkedin.com" in destino:
        return True
    texto = getattr(r, "text", "") or ""
    return (r.status_code == 200 and not any(m in texto for m in _CONTENIDO)
            and bool(_CAPTCHA.search(texto[:20000])))


class Ritmo:
    """El ritmo de LinkedIn de toda una corrida (Bodega y refuerzo), de `datos/config.yaml` → `linkedin_ritmo`.

    Con `activo: true` usa el de la captura horaria: pausas `pausa` y, ante un 429, `espera_429` (en vez de 45–75 s);
    tras 4 429 seguidos descansa `descanso` segundos una sola vez por fase y, si vuelve a pasar, corta como siempre.
    Vuelta atrás sola: con un bloqueo duro, o con 429 en `devolver_si_429` (60 %) de las peticiones o más (desde
    `devolver_desde` peticiones), vuelve al ritmo de siempre el resto de la corrida y lo anota (`ritmo_devuelto`).
    Con `activo: false` (o sin la sección) todo es como antes: solo cuenta peticiones y bloqueos."""

    def __init__(self, opciones=None):
        o = opciones if isinstance(opciones, dict) else {}
        self.devuelto, self.motivo = False, ""
        try:
            self.pausa = tuple(float(x) for x in o.get("pausa") or (0.5, 1.0))
            self.espera_429 = tuple(float(x) for x in o.get("espera_429") or (5, 10))
            self.descanso = float(o.get("descanso", 150))
            self.umbral = float(o.get("devolver_si_429", 0.6))
            self.desde = int(o.get("devolver_desde", 20))
            if len(self.pausa) != 2 or len(self.espera_429) != 2:
                raise ValueError("pausa y espera_429 van como [mínimo, máximo]")
            self.activo = o.get("activo") is True
        except (TypeError, ValueError) as e:  # un valor mal escrito a mano no tumba la Bodega: ritmo de siempre
            from buscador import registro
            registro.aviso("linkedin:ritmo", e)
            self.pausa, self.espera_429, self.descanso, self.umbral, self.desde = (0.5, 1.0), (5, 10), 150.0, 0.6, 20
            self.activo = False
        self.peticiones = self.bloqueos_429 = self.bloqueos_duros = 0  # de toda la corrida

    @property
    def nuevo(self):
        return self.activo and not self.devuelto

    def cliente(self, pausa_de_hoy, **k):
        """Un `Cliente` con el ritmo que toca; recuerda el de siempre para poder volver a él."""
        from buscador.http import Cliente
        c = Cliente(pausa=tuple(pausa_de_hoy), **k)
        c.ritmo_de_hoy = (tuple(pausa_de_hoy), c.espera_429)
        self._ajustar(c)
        return c

    def _ajustar(self, cliente):
        if not hasattr(cliente, "ritmo_de_hoy"):
            return  # un cliente que no se creó aquí (la captura horaria, las pruebas) conserva su ritmo
        cliente.pausa, cliente.espera_429 = (self.pausa, self.espera_429) if self.nuevo else cliente.ritmo_de_hoy

    def pedir(self, cliente, url, **k):
        """`cliente.get` contando peticiones, 429 y bloqueos duros; devuelve (respuesta, si fue un bloqueo duro)."""
        p0, b0 = getattr(cliente, "peticiones", None), getattr(cliente, "bloqueos", None)
        r = cliente.get(url, **k)
        self.peticiones += cliente.peticiones - p0 if isinstance(p0, int) else 1
        self.bloqueos_429 += (cliente.bloqueos - b0 if isinstance(b0, int)
                              else int(r is not None and r.status_code == 429))
        duro = bloqueo_duro(r)
        self.bloqueos_duros += duro
        if self.nuevo:
            if duro:
                self.devolver(DEVUELTO_DURO, cliente)
            elif self.peticiones >= self.desde and self.bloqueos_429 >= self.umbral * self.peticiones:
                self.devolver(DEVUELTO_429, cliente)
        return r, duro

    def devolver(self, motivo, cliente=None):
        from buscador import registro
        self.devuelto, self.motivo = True, motivo
        if cliente is not None:
            self._ajustar(cliente)
        registro.aviso("linkedin:ritmo", RuntimeError(
            f"el ritmo nuevo de LinkedIn vuelve al de siempre el resto de la corrida ({motivo}: {self.bloqueos_429} "
            f"429 y {self.bloqueos_duros} bloqueos duros en {self.peticiones} peticiones). Qué hacer: "
            "docs/SI_ALGO_FALLA.md#linkedin-ritmo"))

    def descansar(self, cliente, fase, restante=None):
        """Tras 4 429 seguidos: True si descansó (una sola vez por fase, solo con el ritmo nuevo y si a la fase le quedan
        más de `descanso` segundos; `restante` None = sin límite de tiempo); False = cortar."""
        if not self.nuevo or fase.get("descansos") or (restante is not None and restante <= self.descanso):
            return False
        fase["descansos"] = 1
        getattr(cliente, "dormir", time.sleep)(self.descanso)
        return True

    def resumen(self):
        return {"ritmo_nuevo": self.activo, "ritmo_devuelto": self.devuelto, "ritmo_motivo": self.motivo}


def con_relectura(stats, cliente):
    """Las cifras de LinkedIn de toda la fuente (búsqueda, fichas y relectura) con el mismo cliente."""
    relectura = stats.get("relectura") or {}
    stats.update(peticiones=getattr(cliente, "peticiones", stats.get("peticiones", 0)),
                 bloqueos_429=getattr(cliente, "bloqueos", stats.get("bloqueos_429", 0)),
                 bloqueos_duros=stats.get("bloqueos_duros", 0) + relectura.get("bloqueos_duros", 0),
                 descansos=stats.get("descansos", 0) + relectura.get("descansos", 0),
                 segundos_relectura=relectura.get("segundos", 0))
    return stats


def texto_html(fragmento):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragmento or ""))).strip()


def tarjetas(pagina):
    """Avisos de una página de resultados: título, empresa, ubicación, fecha, enlace e id."""
    filas = []
    for tarjeta in re.split(r"<li[\s>]", pagina or ""):
        aviso = re.search(r"urn:li:jobPosting:(\d+)", tarjeta)
        if not aviso:
            continue

        def campo(patron, tarjeta=tarjeta):
            m = re.search(patron, tarjeta)
            return texto_html(m.group(1)) if m else ""

        fecha = re.search(r'datetime="(\d{4}-\d{2}-\d{2})"', tarjeta)
        filas.append({
            "id": aviso.group(1),
            "titulo": campo(r"base-search-card__title[^>]*>([\s\S]*?)</h3>"),
            "empresa": campo(r"base-search-card__subtitle[^>]*>([\s\S]*?)</h4>"),
            "ubicacion": campo(r"job-search-card__location[^>]*>([\s\S]*?)</span>"),
            "fecha": fecha.group(1) if fecha else "",
            "enlace": "https://www.linkedin.com/jobs/view/" + aviso.group(1),
        })
    return filas


def ficha(pagina):
    """(descripción completa, si ya no recibe postulaciones, enlace externo, remoto) de la página pública del aviso."""
    marca = re.search(r"show-more-less-html__markup[^>]*>([\s\S]*?)</div>", pagina or "")
    # Contrato v34: con sus saltos de línea, viñetas y negritas (antes quedaba en un solo párrafo).
    descripcion = ficha_texto.a_texto("<div>" + marca.group(1) + "</div>") if marca else ""
    # El enlace externo de postulación está detrás del inicio de sesión: el directo sale al juntar con la copia del
    # portal de la empresa. La modalidad remota sale de la búsqueda (filtro remoto) o de la descripción.
    return descripcion, bool(CERRADO.search(pagina or "")), "", None


def combinaciones(mapa, paises_activos):
    """Todas las combinaciones (familia, lugar) que se pueden buscar."""
    lugares = [(p, {"location": nombre}) for p, nombre in paises_activos] + LUGARES_EXTRA
    salida = [(f["id"], cobertura.consultas(f), clave, params) for f in mapa for clave, params in f.get("lugares", lugares)]
    # PR 1b: títulos en español en los lugares de los perfiles que solo aceptan avisos en español (modo panel).
    salida += [(f["id"], f["consultas_es"], clave + ":ES", params) for f in mapa if f.get("consultas_es")
               for clave, params in f.get("lugares_es", [])]
    return salida


POR_PAGINA = 10  # avisos por página de la búsqueda pública
# P-17.3: avisos de la tanda prioritaria cuya ficha se pidió hoy y no trajo descripción (un aviso borrado responde 200
# sin texto). Se guarda en el estado de LinkedIn para no pedirlos primero cada hora; mañana vuelven a la tanda.
RELEIDAS = "~relectura"


def abierta_a_pais_hispano(v):
    """P-17.3 (E-FUE T3): sin alcance mundial, abierta a un país hispano (LATAM o España, los cubiertos de
    `datos/paises.yaml`, sin Brasil: no es hispanohablante), con la misma regla de países que la entrega (`paises.abiertos`). La modalidad la mira quien
    llama."""
    abiertos, mundial, _ = paises.abiertos(v)
    return not mundial and bool(abiertos & (set(paises.datos()["codigos"]) - {"BR"}))


def remota_hispana(v):
    """Una vacante guardada remota y abierta a un país hispano."""
    return v.get("modalidad") == "remoto" and abierta_a_pais_hispano(v)


def consulta_or(consultas, maximo=4):
    """Las primeras consultas de la familia unidas por OR, entre comillas."""
    return " OR ".join(f'"{c}"' for c in consultas[:maximo])



def buscar(cliente, mapa, paises_activos, estado, presupuesto, hoy=None, max_fichas=250, max_dias=30,
           reloj=time.monotonic, limite_segundos=None, prioritarias=(), desfase_terminos=0, max_paginas=3,
           fraccion_busqueda=0.5, reserva=0.0, ritmo=None):
    """Recorre las combinaciones menos recientes hasta gastar el presupuesto de búsquedas.
    estado: dict {clave_combinacion: fecha ISO de la última revisión}; se actualiza aquí.
    `ritmo` (P-20.6): el `Ritmo` de la corrida; sin él, el de siempre (solo cuenta).
    Devuelve (vacantes crudas, estadísticas)."""
    hoy = hoy or datetime.now(timezone.utc).date().isoformat()
    ritmo = ritmo or Ritmo()
    inicio = reloj()
    p0, b0, duros = getattr(cliente, "peticiones", 0), getattr(cliente, "bloqueos", 0), 0
    fase_busqueda, fase_fichas = {}, {}
    # Contrato v37: buscar páginas solo hasta la mitad del tiempo; el resto es para leer fichas (sin descripción no se
    # entrega). El 16 nov se revisaron los 55 lugares pero solo se leyeron 40 fichas de 765 avisos.
    limite_busqueda = None if limite_segundos is None else limite_segundos * fraccion_busqueda
    # P-17.3: `reserva` es la parte final del tiempo que se deja a quien llama (la relectura de la captura horaria):
    # las fichas de lo buscado se detienen antes; las páginas de búsqueda conservan su parte.
    limite_fichas = None if limite_segundos is None else limite_segundos * (1 - reserva)
    todas = combinaciones(mapa, paises_activos)
    todas = cobertura.repartir(todas, estado, hoy, prioritarias)
    vistos, avisos = set(), []
    hechas = fallidas = seguidas = seguidas_429 = 0
    por_familia, por_lugar = {}, {}
    graves = cobertura.gravedades(todas)
    pendientes, paginas_extra = [], 0

    def sin_tiempo():
        return limite_busqueda is not None and reloj() - inicio >= limite_busqueda

    def puede_seguir():
        """False si se acabó el presupuesto o el tiempo de búsqueda, o tras 4 fallos seguidos (con el ritmo nuevo,
        P-20.6, un descanso por fase en vez de cortar)."""
        nonlocal seguidas, seguidas_429
        if hechas >= presupuesto or sin_tiempo():
            return False
        if seguidas >= 4:
            restante = None if limite_busqueda is None else limite_busqueda - (reloj() - inicio)
            if seguidas_429 < 4 or not ritmo.descansar(cliente, fase_busqueda, restante):
                return False
            seguidas = seguidas_429 = 0
        return True

    def pedir(b, familia, lugar, params, pagina):
        """Una página de resultados: True si se llenó (puede haber más), False si no, None si falló."""
        nonlocal hechas, fallidas, seguidas, seguidas_429, duros
        r, duro = ritmo.pedir(cliente, BUSQUEDA, params=dict(params, keywords=consulta_or(b.terminos),
                                                             f_TPR=f"r{b.dias * 86400}", start=str(pagina * 10)))
        duros += duro
        hechas += 1
        por_familia[familia] = por_familia.get(familia, 0) + 1
        por_lugar[lugar] = por_lugar.get(lugar, 0) + 1
        cobertura.anotar_busqueda("linkedin", familia, lugar)
        if r is None or r.status_code != 200:
            fallidas += 1
            seguidas += 1
            seguidas_429 = seguidas_429 + 1 if r is not None and r.status_code == 429 else 0
            return None
        seguidas = seguidas_429 = 0
        filas = tarjetas(r.text)
        for f in filas:
            if f["id"] not in vistos:
                vistos.add(f["id"])
                f["lugar_busqueda"] = lugar
                f["familia"] = familia
                avisos.append(f)
        cobertura.anotar_paginas(estado, b, hoy, pagina + 1, len(filas) < POR_PAGINA)
        return len(filas) >= POR_PAGINA

    def siguiente(dato, pagina):
        return pedir(*dato, pagina)

    # P-21.26 (E-COB): en anchura. Primero la página 1 de TODAS las combinaciones (antes, las 3 páginas de cada una
    # antes de pasar a la siguiente: con los 429 no se llegaba a todas); después las páginas 2 y 3 de las que se
    # llenaron, primero las de quien va más grave. Mismas peticiones y mismo tiempo.
    for c in todas:
        familia, consultas, lugar, params = c
        if not puede_seguir():
            break
        # Contrato v47: en modo faltantes, lo ya buscado hoy no se repite (otros términos o la página siguiente).
        b = cobertura.siguiente_busqueda(consultas, hoy, 4, f"{familia}@{lugar}", estado, desfase=desfase_terminos,
                                         max_dias=max_dias)
        if b is None:
            continue
        llena = pedir(b, familia, lugar, params, b.desde)
        if llena is None:
            continue
        cobertura.anotar_hecha(estado, b, hoy)
        if llena:
            item = (graves.get(id(c), 0), b.desde + 1, b.desde + max_paginas - 1, (b, familia, lugar, params))
        # En «Buscar ahora» la misma combinación vuelve en otras vueltas: sus páginas se leen seguidas, como
        # antes (si quedaran para el final, la vuelta siguiente pediría otra vez las mismas).
            if cobertura.modo_faltantes():
                paginas_extra += cobertura.paginas_siguientes([item], siguiente, puede_seguir)
            else:
                pendientes.append(item)
    paginas_extra += cobertura.paginas_siguientes(pendientes, siguiente, puede_seguir)
    segundos_busqueda = reloj() - inicio
    # Descripción completa y estado de los avisos: primero los de las familias prioritarias (la entrega diaria solo usa
    # avisos con descripción) y los remotos (ahí la descripción decide el país)
    # Contrato v36: por turnos entre los lugares buscados (la 1.ª de cada lugar, luego la 2.ª…), para que las búsquedas
    # de cada perfil (p. ej. Chicago o EE. UU.) también reciban fichas; antes casi todas iban a las remotas de LATAM.
    # Contrato v50: primero las fichas de los avisos cuyo título es de un cargo buscado. LinkedIn devuelve muchos que no
    # lo son (26 nov, Product Manager en Colombia: 82 de 320) y solo alcanza unas 290 peticiones por noche: el 25 nov se
    # leyeron 75 fichas de 818 avisos sin mirar el título, y los del cargo se quedaban sin descripción (sin ella no se
    # sabe el idioma ni se entrega). Los demás solo reciben ficha si sobra cupo (título genérico + descripción, v25).
    es_del_cargo = cobertura.titulos_del_cargo(mapa)  # también en una búsqueda profunda de un cargo fuera del mapa
    del_cargo = {a["id"] for a in avisos if es_del_cargo(a["titulo"], a["familia"])}
    turno, vistos_lugar = {}, Counter()
    for a in avisos:  # los turnos por lugar se cuentan aparte entre los del cargo y entre los demás
        clave = (a["id"] in del_cargo, a["lugar_busqueda"])
        turno[id(a)] = vistos_lugar[clave]
        vistos_lugar[clave] += 1
    # P-17.3: después del título, primero las remotas de un país hispano de un cargo de quien solo acepta español (sin
    # ficha no se sabe el idioma y a esas personas no les llega nada; E-FUE: 365 así en la bodega del 28 nov).
    solo_es = cobertura.familias_solo_espanol()
    hispanas = {a["id"] for a in avisos if a["id"] in del_cargo and "REMOTO" in a["lugar_busqueda"]
                and a["familia"] in solo_es
                and abierta_a_pais_hispano({**paises.elegibles(a["titulo"], a["ubicacion"], "", True),
                                            "ubicacion": a["ubicacion"]})}
    # Contrato v37: primero los avisos de los lugares de quien va corto.
    avisos.sort(key=lambda a: (a["id"] not in del_cargo, a["id"] not in hispanas, a["familia"] not in prioritarias,
                               not cobertura.va_primero(a["familia"], a["lugar_busqueda"]),
                               turno[id(a)], "REMOTO" not in a["lugar_busqueda"],
                               -(int((a["fecha"] or "0000-00-00").replace("-", "")))))
    crudas, con_ficha, cerradas, fichas_del_cargo, fichas_hispanas = [], 0, 0, 0, 0
    racha_429 = 0  # P-20.6: 429 seguidos de esta fase (`seguidas` viene de la búsqueda y cuenta cualquier fallo)
    for a in avisos:
        descripcion, cerrado, externo, remoto = "", False, "", None
        restante = None if limite_fichas is None else limite_fichas - (reloj() - inicio)
        queda = con_ficha < max_fichas and (restante is None or restante > 0)
        if queda and seguidas >= 4 and racha_429 >= 4 and ritmo.descansar(cliente, fase_fichas, restante):
            seguidas = racha_429 = 0  # P-20.6: con el ritmo nuevo, un descanso por fase en vez de cortar
        if queda and seguidas < 4:
            r, duro = ritmo.pedir(cliente, AVISO + a["id"])
            duros += duro
            if r is not None and r.status_code == 200:
                descripcion, cerrado, externo, remoto = ficha(r.text)
                _anotar_ficha(a["enlace"], a["titulo"], r.text)
                con_ficha += 1
                fichas_del_cargo += a["id"] in del_cargo
                fichas_hispanas += a["id"] in hispanas
                seguidas = racha_429 = 0
            elif r is not None and r.status_code == 429:
                seguidas += 1
                racha_429 += 1
        if cerrado:
            cerradas += 1
            continue
        if "REMOTO" in a["lugar_busqueda"]:
            remoto = True
        crudas.append({
            "titulo": a["titulo"], "empresa": a["empresa"], "ubicacion": a["ubicacion"], "descripcion": descripcion,
            "fecha": a["fecha"], "enlace": a["enlace"], "enlace_directo": externo if enlaces.sirve(externo) else "",
            "remoto": remoto, "fuente": NOMBRE,
            "_busqueda": f"{a['familia']}@{a['lugar_busqueda']}",  # contrato v40: de qué búsqueda salió
        })
    stats = {"busquedas": hechas, "fallidas": fallidas, "avisos": len(avisos), "con_descripcion": con_ficha,
             "del_cargo": len(del_cargo), "fichas_del_cargo": fichas_del_cargo,
             "remotas_hispanas": len(hispanas), "fichas_hispanas": fichas_hispanas,
             "cerradas": cerradas, "paginas_extra": paginas_extra, "combinaciones_revisadas": sum(1 for c in todas if estado.get(f"{c[0]}@{c[2]}") == hoy),
             "combinaciones_total": len(todas), "por_familia": por_familia, "por_lugar": por_lugar,
             # P-20.6: lo que se le pidió a LinkedIn y cómo respondió, y cuánto duró cada fase
             "peticiones": getattr(cliente, "peticiones", 0) - p0, "bloqueos_429": getattr(cliente, "bloqueos", 0) - b0,
             "bloqueos_duros": duros, "descansos": len(fase_busqueda) + len(fase_fichas),
             "segundos_busqueda": round(segundos_busqueda, 1),
             "segundos_fichas": round(reloj() - inicio - segundos_busqueda, 1), **ritmo.resumen()}
    return crudas, stats


def completar_descripciones(cliente, previas, max_fichas, hoy=None, max_dias=21, reloj=time.monotonic,
                            limite_segundos=None, prioritarias=(), estado=None, ritmo=None):
    """Relee la ficha pública de avisos de LinkedIn ya guardados que se quedaron sin descripción (LinkedIn limita cuántas
    fichas se leen por búsqueda). Sin descripción no se sabe el idioma y la vacante no se puede entregar.
    Por turnos entre las personas (`cobertura.por_necesidad`, v50); dentro de cada una, cargos prioritarios y recientes.
    P-17.3: antes que todo, las remotas de un país hispano sin idioma de un cargo de quien solo acepta español (en el
    mismo orden). `estado` (el de LinkedIn) recuerda las de esa tanda que hoy no trajeron descripción: no vuelven a ir
    primero hasta mañana. Devuelve (crudas con descripción, estadísticas); al unirlas
    con la copia guardada se conserva la descripción más larga."""
    hoy = hoy or datetime.now(timezone.utc).date().isoformat()
    ritmo = ritmo or Ritmo()
    inicio = reloj()
    b0, duros, fase = getattr(cliente, "bloqueos", 0), 0, {}
    desde = (datetime.fromisoformat(hoy) - timedelta(days=max_dias)).date().isoformat()
    def aviso_id(v):
        m = re.search(r"linkedin\.com/jobs/view/(\d+)", v.get("enlace") or "")
        return m.group(1) if m else ""
    candidatas = [v for v in previas if len(v.get("_descripcion") or "") < 200 and aviso_id(v)
                  and (v.get("fecha_publicacion") or v.get("visto_ultima_vez") or "") >= desde]
    candidatas.sort(key=lambda v: v.get("fecha_publicacion") or v.get("visto_primera_vez") or "", reverse=True)
    candidatas.sort(key=lambda v: not any(f["familia"] in prioritarias for f in v.get("familias", [])))  # estable
    candidatas = cobertura.por_necesidad(candidatas)  # contrato v50: por turnos entre personas, primero quien va corta
    solo_es = cobertura.familias_solo_espanol()
    sin_texto = {} if estado is None else {k: f for k, f in (estado.get(RELEIDAS) or {}).items() if f == hoy}
    if estado is not None:
        estado[RELEIDAS] = sin_texto
    primero = {id(v) for v in candidatas if not v.get("idioma") and remota_hispana(v) and aviso_id(v) not in sin_texto
               and {f.get("familia") for f in v.get("familias") or [] if isinstance(f, dict)} & solo_es}
    candidatas.sort(key=lambda v: id(v) not in primero)  # estable: dentro de cada tanda, el orden por necesidad
    crudas, leidas, cerradas, seguidas, peticiones, leidas_primero = [], 0, 0, 0, 0, 0
    for v in candidatas:
        if peticiones >= max_fichas or (limite_segundos is not None and reloj() - inicio >= limite_segundos):
            break
        if seguidas >= 4:  # P-20.6: con el ritmo nuevo, un descanso por fase en vez de cortar
            restante = None if limite_segundos is None else limite_segundos - (reloj() - inicio)
            if not ritmo.descansar(cliente, fase, restante):
                break
            seguidas = 0
        r, duro = ritmo.pedir(cliente, AVISO + aviso_id(v))
        duros += duro
        peticiones += 1
        if r is None or r.status_code != 200:
            bloqueo = r is not None and r.status_code == 429
            seguidas += 1 if bloqueo else 0
            if id(v) in primero and r is not None and not bloqueo:  # un 429 es de LinkedIn, no del aviso
                sin_texto[aviso_id(v)] = hoy
            continue
        seguidas = 0
        descripcion, cerrado, _, _ = ficha(r.text)
        _anotar_ficha(v["enlace"], v["titulo"], r.text)
        if cerrado:
            cerradas += 1
            continue
        if len(descripcion) < 200:
            if id(v) in primero:
                sin_texto[aviso_id(v)] = hoy
            continue
        leidas += 1
        leidas_primero += id(v) in primero
        crudas.append({"titulo": v["titulo"], "empresa": v["empresa"], "ubicacion": v.get("ubicacion", ""),
                       "descripcion": descripcion, "fecha": v.get("fecha_publicacion", ""), "enlace": v["enlace"],
                       "enlace_directo": "", "remoto": True if v.get("modalidad") == "remoto" else None,
                       "fuente": NOMBRE})
    return crudas, {"pendientes": len(candidatas), "peticiones": peticiones, "con_descripcion": leidas,
                    "cerradas": cerradas, "bloqueos_seguidos": seguidas,
                    "remotas_hispanas": len(primero), "hispanas_con_descripcion": leidas_primero,
                    "bloqueos_429": getattr(cliente, "bloqueos", 0) - b0, "bloqueos_duros": duros,
                    "descansos": len(fase), "segundos": round(reloj() - inicio, 1)}

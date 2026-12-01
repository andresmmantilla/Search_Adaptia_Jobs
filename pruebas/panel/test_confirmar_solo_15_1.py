"""P-15.1 (decisiones de Oscar, 29 nov): «Por confirmar» se vacía sola sin IA.

a) Lo que ya cumple todas las reglas duras de la persona se asigna solo (y nada que incumpla una regla dura).
b) Se descarta por la comprobación del enlace («cerrada»), no por días; un bloqueo no es cierre. Tope de 30 días.
Aprender: «No sirve» consistente del operador (cargo + título) deja de preguntarse. «No repetir» sigue igual.
"""
from datetime import datetime, timedelta, timezone

from buscador import verificar_enlaces
from panel import medir_confirmar, revision
from panel.ejecutor import validar_version
from panel.repositorio import RepositorioDemo, configuracion_demo, hoy

# Sin ningún lugar en el texto: la duda de lugar solo se resuelve con lo que diga el catálogo (`reason` y `paises`).
TEXTO = ("We are looking for a Product Designer to join our team. You will do user research and prototypes. We "
         "require 2 years of experience. English B2 required. We build digital products. ") * 3
PORTUGUES = ("Estamos procurando uma pessoa para o nosso time de produto. Você vai fazer pesquisa com usuários e "
             "protótipos. Necessário ter dois anos de experiência e trabalhar com a equipe. ") * 3


def _cfg():
    return validar_version({"revision": 1, "configuracion": configuracion_demo()})


def _verificada(url, horas=1):
    cuando = (datetime.now(timezone.utc) - timedelta(hours=horas)).isoformat()
    return {"estado": "verificada", "comprobada_en": cuando, "motivo": "ficha específica",
            "enlaces": [{"url": url, "estado": "verificada", "comprobada_en": cuando}]}


def _pendiente(vid, cfg, titulo="Product Designer", paises=("CO",), confianza=None, verificacion="fresca",
               motivo=revision.MOTIVO, reason=None, dias=0, idioma="en", perfil=0, texto=TEXTO):
    url = "https://jobs.lever.co/ejemplo/" + vid
    if reason is None and motivo in revision.DUDAS_DE_CARGO:
        reason = ""  # una duda de cargo ya tiene el lugar confirmado
    if confianza is None:  # como en el catálogo: «por confirmar» es confianza baja; resuelta, alta
        confianza = "baja" if reason is None else "alta"
    datos = {"id": vid, "titulo": titulo, "empresa": "Empresa " + vid, "ubicacion": "Remote",
             "paises": list(paises), "paises_mundo": list(paises), "confianza_pais": confianza,
             "modalidad": "remoto", "idioma": idioma, "fecha_publicacion": hoy(), "fecha_estimada": False,
             "anos_min": 2, "ingles": "intermedio", "enlace": url, "enlaces_alternativos": [url]}
    if verificacion == "fresca":
        datos["verificacion"] = _verificada(url)
    elif verificacion == "vieja":
        datos["verificacion"] = _verificada(url, horas=30)
    elif verificacion:
        datos["verificacion"] = verificacion
    p = cfg.perfiles[perfil]
    creada = (datetime.now(timezone.utc) - timedelta(days=dias)).isoformat()
    pista = "Funciones encontradas: user research" if motivo == revision.FUNCIONES else "Remote"
    if motivo == revision.FUNCIONES:
        datos["familias"] = [{"familia": "cargo:" + str(cfg.perfiles[perfil].cargo_id), "coincidencia": "funciones"}]
    return {"vacante_id": vid, "estado": "pendiente", "motivo": motivo, "pista": pista, "ubicacion": "remote colombia",
            "sugerencia": [], "paises": [], "prioridad": 100, "creada_en": creada,
            "perfiles": [{"perfil_id": str(p.id), "cliente_id": str(p.cliente_id), "cargo_id": str(p.cargo_id),
                          "faltan": True}],
            "catalogo_vacantes": {"id": vid, "datos": datos, "status": "active", "description_full": texto,
                                  "reason": revision.POR_CONFIRMAR if reason is None else reason}}


class Repo(RepositorioDemo):
    """Demostración con una bandeja propia. Con `candidatas`, el catálogo de hoy vuelve a traer las pendientes guardadas
    (siguen saliendo como candidatas); sin él, ninguna sale y vencen con la regla de siempre."""
    def __init__(self, filas, decisiones=(), candidatas=True):
        super().__init__()
        self.estado["revisiones"] = filas
        self._decisiones = list(decisiones)
        self.catalogo_actualizado = {}
        self.candidatas = candidatas

    def _del_catalogo(self, cumple):
        if not self.candidatas:
            return []
        return [{"id": r["vacante_id"], "datos": r["catalogo_vacantes"]["datos"],
                 "description_full": r["catalogo_vacantes"]["description_full"]}
                for r in self._revisiones() if cumple(r["catalogo_vacantes"])]

    def candidatas_por_confirmar(self, desde=None):
        return self._del_catalogo(lambda c: c.get("reason") == revision.POR_CONFIRMAR)

    def candidatas_por_funciones(self, desde=None, grado="funciones"):
        return self._del_catalogo(lambda c: any(f.get("coincidencia") == grado for f in c["datos"].get("familias") or []))

    def decisiones_cargo(self):
        return self._decisiones

    def actualizar_catalogo_datos(self, vacante_id, datos):
        self.catalogo_actualizado[vacante_id] = datos
        for r in self._revisiones():
            if r["vacante_id"] == vacante_id:
                r["catalogo_vacantes"]["datos"] = datos


def _estado(repo, vid):
    fila = next(r for r in repo._revisiones() if r["vacante_id"] == vid)
    return fila["estado"], fila["motivo"]


def _asignadas(repo, vid):
    return [a for a in repo.estado.get("asignaciones_extra", []) if a["vacante_id"] == vid]


def _preparar(repo, cfg, recibidas=None):
    return revision.preparar_cola(repo, cfg, hoy(), {p.id: 0 for p in cfg.perfiles},
                                  recibidas=recibidas if recibidas is not None else {str(p.id): set() for p in cfg.perfiles})


# ── a) aceptación automática ─────────────────────────────────────────────────────────────────────────────────────
def test_la_que_ya_cumple_todas_las_reglas_duras_se_asigna_sola():
    cfg = _cfg()
    # Su país ya quedó confirmado (el catálogo dejó de tenerla «por confirmar») y su enlace está abierto hoy.
    r = Repo([_pendiente("sola", cfg, reason="")])
    resumen = _preparar(r, cfg)
    assert _estado(r, "sola") == ("confirmada", revision.SOLA)
    [a] = _asignadas(r, "sola")
    assert a["perfil_id"] == str(cfg.perfiles[0].id) and a["match_grade"] == "exact"
    assert {"aceptada_sola": "reglas duras"} in a["explicacion"]
    # No queda marcada como aprobada por el operador: si después deja de encajar, se retira como cualquier otra (7.G).
    assert not any(isinstance(e, dict) and e.get("aprobada_por") for e in a["explicacion"])
    assert resumen["aceptadas_solas"] == 1 and resumen["por_confirmar"] == 0


def test_titulo_aprobado_despues_resuelve_la_duda_de_cargo_y_se_asigna_sola():
    cfg = _cfg()
    r = Repo([_pendiente("func", cfg, titulo="Experience Lead", motivo=revision.FUNCIONES, reason="")])
    _preparar(r, cfg)
    assert _estado(r, "func")[0] == "pendiente"  # el título no es del cargo: sigue esperando a la persona
    r.guardar_ajuste("titulos_aprendidos", {str(cfg.perfiles[0].cargo_id): ["Experience Lead"]})
    r.candidatas = False  # con el título aprobado ya no sale como «coincide por funciones»: se mira antes de vencer
    _preparar(r, cfg)
    assert _estado(r, "func") == ("confirmada", revision.SOLA) and len(_asignadas(r, "func")) == 1


def test_ninguna_que_incumple_una_regla_dura_se_asigna():
    cfg = _cfg()
    casos = {
        "lugar": _pendiente("lugar", cfg, confianza="baja"),               # país sin confirmar
        "otro_pais": _pendiente("otro_pais", cfg, paises=("BR",), reason=""),  # no abierta a su país
        "idioma": _pendiente("idioma", cfg, idioma="pt", reason="", texto=PORTUGUES),  # idioma que no acepta
        "cargo": _pendiente("cargo", cfg, titulo="Experience Lead", motivo=revision.FUNCIONES, reason=""),
        "sin_enlace": _pendiente("sin_enlace", cfg, verificacion=None, reason=""),  # sin comprobación
        "enlace_viejo": _pendiente("enlace_viejo", cfg, verificacion="vieja", reason=""),  # comprobada hace 30 h
    }
    r = Repo(list(casos.values()))
    resumen = _preparar(r, cfg)
    assert resumen["aceptadas_solas"] == 0
    assert all(not _asignadas(r, vid) for vid in casos)
    assert _estado(r, "lugar")[0] == "pendiente" and _estado(r, "cargo")[0] == "pendiente"


def test_no_repetir_sigue_igual():
    cfg = _cfg()
    perfil = str(cfg.perfiles[0].id)
    r = Repo([_pendiente("repetida", cfg, reason="")])
    # Ya la recibió (otro día): no se le vuelve a asignar; sin nadie más, sale como resuelta sin asignar.
    r.estado["asignaciones_extra"] = [{"perfil_id": perfil, "vacante_id": "repetida"}]
    _preparar(r, cfg, recibidas={perfil: set()})  # aunque la lectura de la búsqueda no la traiga, la base sí
    assert len(_asignadas(r, "repetida")) == 1
    assert _estado(r, "repetida") == ("vencida", revision.RESUELTA_SOLA)


def test_hasta_la_meta_como_sirve():
    cfg = _cfg()
    r = Repo([_pendiente("llena", cfg, reason="")])
    r.conteo_asignaciones = lambda ejecucion, ids: {i: 99 for i in ids}  # ya tiene su meta de hoy
    _preparar(r, cfg)
    assert not _asignadas(r, "llena") and _estado(r, "llena") == ("vencida", revision.RESUELTA_SOLA)


# ── b) descarte por la comprobación del enlace ───────────────────────────────────────────────────────────────────
def test_enlace_cerrado_se_descarta_y_un_bloqueo_no():
    cfg = _cfg()
    cerrada = {"estado": "rechazada", "motivo": "vacante cerrada", "enlaces": []}
    bloqueo = {"estado": "pendiente", "motivo": "bloqueo temporal (429)", "enlaces": []}
    r = Repo([_pendiente("cerrada", cfg, verificacion=cerrada), _pendiente("bloqueo", cfg, verificacion=bloqueo),
              _pendiente("funcion_cerrada", cfg, motivo=revision.FUNCIONES, verificacion=cerrada)])
    resumen = _preparar(r, cfg)
    assert _estado(r, "cerrada") == ("descartada", revision.CERRADA)
    assert _estado(r, "funcion_cerrada") == ("descartada", revision.CERRADA)
    assert _estado(r, "bloqueo")[0] == "pendiente"
    assert resumen["descartadas_por_enlace"] == 2


def test_la_regla_de_siempre_sigue_vence_a_los_7_dias_o_al_dejar_de_ser_candidata():
    cfg = _cfg()
    # Este repositorio no trae candidatas: ninguna sale hoy como candidata, así que vencen como siempre (sin motivo
    # nuevo), y la de enlace cerrado se descarta antes por su enlace.
    cerrada = {"estado": "rechazada", "motivo": "vacante cerrada", "enlaces": []}
    r = Repo([_pendiente("dos", cfg, dias=2), _pendiente("cerrada", cfg, dias=1, verificacion=cerrada)],
             candidatas=False)
    _preparar(r, cfg)
    assert _estado(r, "dos") == ("vencida", revision.MOTIVO)  # ya no sale como candidata
    assert _estado(r, "cerrada") == ("descartada", revision.CERRADA)
    r = Repo([_pendiente("uno", cfg, dias=1), _pendiente("ocho", cfg, dias=8)])  # siguen siendo candidatas
    _preparar(r, cfg)
    assert _estado(r, "uno")[0] == "pendiente" and _estado(r, "ocho") == ("vencida", revision.MOTIVO)


def test_cola_de_pendientes_solo_lo_que_hay_que_comprobar():
    url = "https://jobs.lever.co/e/1"
    base = {"titulo": "QA", "enlace": url}
    vacantes = [dict(base, id="fresca", verificacion=_verificada(url)),
                dict(base, id="vieja", verificacion=_verificada(url, horas=30)),
                dict(base, id="cerrada", verificacion={"estado": "rechazada"}),
                dict(base, id="sin", verificacion=None),
                dict(base, id="indeed", enlace="https://co.indeed.com/viewjob?jk=1")]
    assert [v["id"] for v in verificar_enlaces.cola_pendientes(vacantes)] == ["vieja", "sin"]


def test_comprobar_pendientes_guarda_el_veredicto_y_la_cerrada_se_descarta():
    cfg = _cfg()
    r = Repo([_pendiente("a", cfg, verificacion=None), _pendiente("b", cfg, verificacion=None)])

    def comprobar(url, titulo, ahora=None, **_):
        # La hora de la comprobación es la que `auditar` pasa (no el reloj): `comprobada_en` va en segundos enteros y,
        # con el reloj real, cruzar un segundo entre las dos lecturas la dejaba «del futuro» y la descartaba por vieja.
        cerrada = url.endswith("/a")
        return {"url": url, "estado": "rechazada" if cerrada else "pendiente",
                "motivo": "vacante cerrada" if cerrada else "bloqueo temporal (403)", "http": 200 if cerrada else 403,
                "comprobada_en": ahora.isoformat(timespec="seconds").replace("+00:00", "Z"), "destino": url,
                "saltos": 0, "ruta": []}
    cuenta = revision.comprobar_pendientes(r, {}, maximo=10, segundos=30, comprobar=comprobar)
    assert cuenta == {"pendientes_por_comprobar": 2, "pendientes_abiertas": 0, "pendientes_cerradas": 1}
    assert set(r.catalogo_actualizado) == {"a"}  # el 403 no se guarda como veredicto
    _preparar(r, cfg)
    assert _estado(r, "a") == ("descartada", revision.CERRADA) and _estado(r, "b")[0] == "pendiente"
    assert revision.comprobar_pendientes(r, {}, maximo=0, segundos=0) == {}  # la captura de cada hora no comprueba


# ── Aprender del operador ────────────────────────────────────────────────────────────────────────────────────────
def _decision(cargo, titulo, motivo, estado="descartada"):
    return {"estado": estado, "motivo": motivo, "pista": "Funciones encontradas: x", "perfiles": [{"cargo_id": cargo}],
            "catalogo_vacantes": {"titulo": titulo}}


def test_no_sirve_consistente_se_vuelve_regla_solo_con_el_minimo_y_sin_contrarias():
    no = revision.NO_SIRVE_AL_CARGO
    dos = [_decision("c1", "Experience Lead (Remote)", no), _decision("c1", "Experience Lead", no)]
    assert revision.rechazos_aprendidos(None, dos) == {("c1", "experience lead")}
    assert revision.rechazos_aprendidos(None, dos[:1]) == set()  # una sola no basta
    con_si = dos + [_decision("c1", "Experience Lead", "confirmada por operador", "confirmada")]
    assert revision.rechazos_aprendidos(None, con_si) == set()  # una contraria la anula
    lugar = [dict(d, pista="Remote") for d in dos]
    lugar[0]["motivo"] = lugar[1]["motivo"] = "no sirve (operador)"
    assert revision.rechazos_aprendidos(None, lugar) == set()  # las de lugar no enseñan nada del cargo

    class R:
        def ajuste(self, clave, defecto=None):
            return {"c1": ["Experience Lead"]}  # el título ya está aprobado para ese cargo
    assert revision.rechazos_aprendidos(R(), dos) == set()


def test_la_regla_aprendida_saca_la_pendiente_y_no_vuelve_a_preguntar():
    cfg = _cfg()
    cargo = str(cfg.perfiles[0].cargo_id)
    no = revision.NO_SIRVE_AL_CARGO
    r = Repo([_pendiente("func", cfg, titulo="Experience Lead", motivo=revision.FUNCIONES)],
             decisiones=[_decision(cargo, "Experience Lead", no), _decision(cargo, "Experience Lead - Remote", no)])
    _preparar(r, cfg)
    assert _estado(r, "func") == ("vencida", revision.NO_SIRVE_APRENDIDO) and not _asignadas(r, "func")


# ── Medición (solo cifras) ───────────────────────────────────────────────────────────────────────────────────────
def test_medicion_cuenta_motivos_y_pasa_la_lista_blanca():
    from buscador.diagnostico_entrega import lista_blanca
    cfg = _cfg()
    from panel.ejecutor import cargos_operativos
    r = Repo([])
    filas = [_pendiente("sola", cfg, reason=""), _pendiente("lugar", cfg, confianza="baja"),
             _pendiente("func", cfg, titulo="Experience Lead", motivo=revision.FUNCIONES),
             _pendiente("cerrada", cfg, verificacion={"estado": "rechazada"})]
    historial = [{"vacante_id": "x", "estado": "vencida", "motivo": revision.MOTIVO, "creada_en": hoy()}]
    salida = medir_confirmar.calcular(hoy(), cfg, cargos_operativos(r, cfg), {}, filas, historial, [])
    d = lista_blanca(salida)["detalle_por_confirmar"]
    assert d["pendientes_hoy"] == 4 and d["por_duda"]["funciones"] == 1
    assert d["por_resultado"]["cumple_todo"] == 1 and d["por_resultado"]["falta_cargo"] == 1
    assert d["despues"] == {"aceptadas_solas": 1, "descartadas_por_enlace": 1, "no_sirve_aprendido": 0, "quedan": 2}
    assert d["por_dia"][hoy()]["vencida_sin_candidata_o_7d"] == 1


def test_con_la_regla_aprendida_la_candidata_nueva_no_entra_a_la_bandeja():
    from panel.modelos import Configuracion
    c = configuracion_demo()
    c["cargos"][0]["funciones"] = ["user research", "wireframes", "figma", "design system"]
    cfg = Configuracion.model_validate(c)
    cargo = c["cargos"][0]["id"]
    texto = "Tareas: user research, wireframes, Figma y design system. " * 6

    def fila(vid):
        return {"id": vid, "description_full": texto,
                "datos": {"id": vid, "titulo": "Experience Lead", "empresa": "Nexo", "ubicacion": "Remote",
                          "paises": ["CO"], "paises_mundo": ["CO"], "confianza_pais": "alta", "modalidad": "remoto",
                          "idioma": "en", "fecha_publicacion": hoy(), "anos_min": 2, "ingles": "intermedio",
                          "familias": [{"familia": "cargo:" + cargo, "coincidencia": "funciones"}]}}

    class R(Repo):
        def candidatas_por_funciones(self, desde=None):
            return [fila("nueva")]
    no = revision.NO_SIRVE_AL_CARGO
    sin_regla = R([])
    revision.preparar_cola(sin_regla, cfg, hoy(), {})
    assert any(x["vacante_id"] == "nueva" for x in sin_regla._revisiones())  # sin regla, se pregunta
    con_regla = R([], decisiones=[_decision(cargo, "Experience Lead", no), _decision(cargo, "Experience Lead", no)])
    revision.preparar_cola(con_regla, cfg, hoy(), {})
    assert not any(x["vacante_id"] == "nueva" for x in con_regla._revisiones())


def test_decisiones_cargo_de_la_demostracion():
    r = RepositorioDemo()
    revision.decidir(r, "rev-demo-funciones", "no_sirve")
    [f] = [x for x in r.decisiones_cargo() if x["vacante_id"] == "rev-demo-funciones"]
    assert f["motivo"] == revision.NO_SIRVE_AL_CARGO and f["catalogo_vacantes"]["titulo"] == "Experience Lead"
    assert revision.duda_de_decidida(f) == "cargo"


def test_la_fila_sigue_para_quien_aun_esta_en_duda():
    cfg = _cfg()
    fila = _pendiente("mixta", cfg, titulo="Experience Lead", motivo=revision.FUNCIONES, reason="")
    otro = cfg.perfiles[3]  # de otro cargo: para él el título sigue sin ser del cargo
    fila["perfiles"].append({"perfil_id": str(otro.id), "cliente_id": str(otro.cliente_id),
                             "cargo_id": str(otro.cargo_id), "faltan": True})
    r = Repo([fila])
    r.guardar_ajuste("titulos_aprendidos", {str(cfg.perfiles[0].cargo_id): ["Experience Lead"]})
    _preparar(r, cfg)
    assert [a["perfil_id"] for a in _asignadas(r, "mixta")] == [str(cfg.perfiles[0].id)]
    estado = next(x for x in r._revisiones() if x["vacante_id"] == "mixta")
    assert estado["estado"] == "pendiente" and [p["perfil_id"] for p in estado["perfiles"]] == [str(otro.id)]


def test_del_minimo_a_la_meta_respeta_el_techo_y_comunidad_no_recibe_sola():
    """P-21.37: ya no hay techo manual; el tope es la meta del día de cada persona (contando todas las pasadas)."""
    from panel.modelos import Configuracion
    c = configuracion_demo()
    c["perfiles"][0]["meta_diaria"] = 10
    c["techo_diario"] = 3  # un borrador anterior: se ignora
    cfg = Configuracion.model_validate(c)
    assert cfg.techo_diario == 600

    class R(Repo):
        def asignadas_de(self, ejecucion_id):
            return {"x": {"v1", "v2", "v3"}}
    r = R([_pendiente("techo", cfg, reason="")])
    r.conteo_asignaciones = lambda ejecucion, ids: {i: 10 for i in ids}  # ya llegó a su meta hoy
    _preparar(r, cfg)
    assert not _asignadas(r, "techo")
    r2 = R([_pendiente("techo2", cfg, reason="")])
    r2.conteo_asignaciones = lambda ejecucion, ids: {i: 9 for i in ids}  # le falta una
    _preparar(r2, cfg)
    assert len(_asignadas(r2, "techo2")) == 1
    c["clientes"][0]["comunidad"] = True
    cfg3 = Configuracion.model_validate(c)
    r3 = Repo([_pendiente("comunidad", cfg3, reason="")])
    _preparar(r3, cfg3)
    assert not _asignadas(r3, "comunidad")

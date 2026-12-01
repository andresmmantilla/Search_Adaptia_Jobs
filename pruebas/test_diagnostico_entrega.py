"""P-16.1: medidor de entrega estable (solo lectura) con datos sintéticos: embudo por paso, causa, índice anónimo,
conteo de repeticiones de la 12.15 y lista blanca de lo que sale (nada de nombres, ids, ciudades, cargos ni metas)."""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
import json

import pytest

from buscador import diagnostico_entrega as de
from panel import contenido
from panel.terminos import grado
from panel.modelos import Configuracion
from panel.repositorio import configuracion_demo

FECHA = "2026-11-28"
RECIENTE = (date.fromisoformat(FECHA) - timedelta(days=2)).isoformat() + "T10:00:00+00:00"
VIEJA = (date.fromisoformat(FECHA) - timedelta(days=60)).isoformat() + "T10:00:00+00:00"
AHORA = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)
COMPROBADA = "2026-11-28T08:00:00+00:00"  # 4 h antes de AHORA: vigente


def fila(i, titulo="Product Designer", idioma="es", estado="verificada", motivo="", publicada=RECIENTE,
         modalidad="remoto", fuente="Computrabajo", **extra):
    """Una fila del catálogo tal como la devuelve el `select` de `CAMPOS_CATALOGO`."""
    return {"id": f"v{i}", "titulo": titulo, "paises": [], "paises_mundo": [], "alcance_mundial": True,
            "zona_utc": None, "ubicacion": "Remoto", "nota_pais": "", "confianza_pais": "alta",
            "modalidad": modalidad, "idioma": idioma, "publicada_en": publicada, "fecha_publicacion": None,
            "fecha_estimada": None, "ids_agrupados": [], "anos_min": None, "ingles": "", "requisito_ingles": None,
            "salario": None, "duplicada_de": None, "tipo": None, "verificacion": estado,
            "verificacion_motivo": motivo, "comprobada_en": COMPROBADA, "fuente": fuente, "fuentes": [fuente], **extra}


CATALOGO = [
    fila(1, visto_primera_vez=FECHA),                                 # pasa todo, nueva de hoy y se asignó hoy
    fila(2, visto_primera_vez="2026-11-20"),                          # ya la recibió otro día
    fila(3, estado="pendiente", motivo="presupuesto de comprobación agotado"),
    fila(4, estado="pendiente", motivo="acceso bloqueado"),
    fila(5, idioma="en"),                                             # solo acepta español
    fila(6, modalidad="presencial", ubicacion="Madrid, España", alcance_mundial=False, paises=["ES"]),
    fila(7, publicada=VIEJA),                                         # más de 30 días
    fila(8, titulo="Contador Público"),                               # otro cargo
    fila(9, estado="rechazada", motivo="página general sin vacante", fuente="LinkedIn (Apify)"),
    fila(10, comprobada_en="2026-11-25T08:00:00+00:00"),            # comprobada hace 3 días: ya no vale
    fila(11, estado="pendiente", motivo="sin comprobación directa", fuente="Indeed"),
    fila(12, idioma="", fuente="LinkedIn"),                           # sin idioma (sin descripción leída)
    fila(13, idioma="pt"),                                            # otro idioma
]


def _cfg(metas=(10, 10, 10, 10, 10), comunidad=False):
    crudo = configuracion_demo()
    for p, meta in zip(crudo["perfiles"], metas):
        p.update(meta_diaria=meta, idiomas=["es"], modalidades=["remoto"])
    if comunidad:
        crudo["clientes"][-1]["comunidad"] = True
    return Configuracion.model_validate(crudo)


def _cargos(cfg):
    return {str(c.id): contenido.cargo_operativo(c.model_dump(mode="json")) for c in cfg.cargos}


def test_embudo_cuenta_cada_paso_con_las_reglas_de_la_seleccion():
    cfg = _cfg()
    p = cfg.perfiles[0]
    cargo = _cargos(cfg)[str(p.cargo_id)]
    catalogo = [de._vacante(f) for f in CATALOGO]
    del_cargo = [v for v in catalogo if grado(v["titulo"], cargo, cercanos=True)[0]]
    por_fuente = defaultdict(Counter)
    pasos, enlace, lugares, nuevas, idiomas = de.embudo(del_cargo, p, FECHA, {"v2"}, {"v1"}, por_fuente, AHORA, FECHA)
    assert pasos == {"cargo": 12, "lugar": 11, "idioma": 8, "requisitos": 7, "enlace": 2, "no_recibida": 1,
                     "asignada": 1}
    assert enlace == {"sin_turno": 1, "bloqueo": 1, "rechazada": 1, "vencida": 1, "solo_vista": 1}
    assert lugares == {"modalidad": 1}
    # P-19.1: lo que pasa el lugar y no el idioma, partido (suma lugar - idioma)
    assert idiomas == {"idioma_ingles": 1, "idioma_desconocido": 1, "idioma_otro": 1}
    assert sum(idiomas.values()) == pasos["lugar"] - pasos["idioma"]
    assert por_fuente["LinkedIn"]["idioma_desconocido"] == 1 and por_fuente["LinkedIn"]["idioma"] == 0
    assert por_fuente["Computrabajo"]["idioma_ingles"] == por_fuente["Computrabajo"]["idioma_otro"] == 1
    assert nuevas == 1  # v1: vista por primera vez el día de la búsqueda y no recibida antes
    assert de.embudo(del_cargo, p, FECHA, {"v2"}, {"v1"}, None, AHORA)[3] == 0  # sin fecha de búsqueda no se cuenta
    assert por_fuente["_apify"]["cargo"] == 1 and por_fuente["_apify"]["enlace"] == 0
    assert por_fuente["Computrabajo"]["asignada"] == 1


def test_categoria_idioma():
    assert de.categoria_idioma("en") == "idioma_ingles"
    assert de.categoria_idioma("") == de.categoria_idioma(None) == "idioma_desconocido"
    assert de.categoria_idioma("pt") == de.categoria_idioma("es") == "idioma_otro"  # «es» para quien solo acepta inglés
    perfil_en = _cfg().perfiles[0].model_copy(update={"idiomas": ["en"]})
    cargo = _cargos(_cfg())[str(perfil_en.cargo_id)]
    del_cargo = [v for v in (de._vacante(f) for f in CATALOGO) if grado(v["titulo"], cargo, cercanos=True)[0]]
    idiomas = de.embudo(del_cargo, perfil_en, FECHA, set(), set(), None, AHORA)[4]
    assert idiomas == {"idioma_ingles": 0, "idioma_desconocido": 1, "idioma_otro": 9}


def test_causa_es_el_primer_paso_bajo_la_meta():
    base = {"cargo": 30, "lugar": 20, "idioma": 12, "requisitos": 12, "enlace": 3, "no_recibida": 3, "asignada": 3}
    assert de.causa_de(base, {"sin_turno": 8, "bloqueo": 1}, 10, 3) == ("capacidad", "enlace")
    assert de.causa_de(base, {"vencida": 5, "sin_turno": 1, "bloqueo": 4}, 10, 3) == ("capacidad", "enlace")
    assert de.causa_de(base, {"bloqueo": 8, "sin_turno": 1}, 10, 3) == ("sistema", "enlace")
    assert de.causa_de(base, {"solo_vista": 8, "sin_turno": 2}, 10, 3) == ("sistema", "enlace")
    assert de.causa_de({**base, "cargo": 4}, {}, 10, 3) == ("mercado", "cargo")
    assert de.causa_de({**base, "idioma": 2}, {}, 10, 2) == ("sistema", "idioma")
    assert de.causa_de({**base, "enlace": 12, "no_recibida": 12}, {}, 10, 4) == ("sistema", "asignada")
    # P-16.4: candidatas comprobadas que ya recibió; las nuevas no llegan a la meta → flujo del mercado
    assert de.causa_de({**base, "enlace": 12, "no_recibida": 4}, {}, 10, 4) == ("mercado_flujo", "no_recibida")
    assert de.causa_de(base, {}, 10, 10) == ("cumple", "")


def _datos(cfg):
    pids = [str(p.id) for p in cfg.perfiles]
    ejecuciones = [{"id": "e3", "fecha": FECHA}, {"id": "e2", "fecha": "2026-11-27"},
                   {"id": "e1", "fecha": "2026-11-26"}, {"id": "e0", "fecha": "2026-11-01"}]  # e0: fuera de los 14 días
    conteo = Counter({("e3", pids[0]): 1, ("e2", pids[0]): 0, ("e1", pids[0]): 3,
                      ("e3", pids[1]): 12, ("e2", pids[1]): 11, ("e1", pids[1]): 10, ("e0", pids[1]): 99})
    metas = {e["id"]: {pid: 10 for pid in pids} for e in ejecuciones}
    revisiones = [{"vacante_id": "r1", "motivo": "ubicación por confirmar", "creada_en": FECHA + "T05:00:00+00:00",
                   "perfiles": [{"perfil_id": pids[0], "cliente_id": "x", "cargo_id": "y", "faltan": True}]},
                  {"vacante_id": "r2", "motivo": "Coincide por funciones", "creada_en": "2026-11-15T05:00:00+00:00",
                   "perfiles": [{"perfil_id": pids[0]}, {"perfil_id": pids[2]}]}]
    return {"fecha": FECHA, "cfg": cfg, "cargos": _cargos(cfg), "catalogo": [de._vacante(f) for f in CATALOGO],
            "ejecuciones": ejecuciones, "conteo": conteo, "metas": metas,
            "recibidas": {pids[0]: {"v1", "v2"}}, "asignadas_hoy": {pids[0]: {"v1"}}, "revisiones": revisiones}


def test_calcular_mide_14_dias_y_ordena_de_quien_menos_recibe():
    cfg = _cfg(comunidad=True)
    r = de.calcular(**_datos(cfg), ahora=AHORA)
    assert r["busquedas_en_ventana"] == 3 and r["ultima_busqueda"] == FECHA
    assert r["totales"]["perfiles"] == 4 and r["totales"]["comunidad"] == 1
    assert [f["media"] for f in r["perfiles"][:4]] == [0.0, 0.0, 1.3, 11.0]  # de quien menos recibe a quien más
    primero = r["perfiles"][2]
    assert primero["por_dia"] == [3, 0, 1] and primero["media"] == 1.3 and primero["dias_en_0"] == 1
    assert primero["dias_bajo_5"] == 3 and primero["dias_bajo_meta"] == 3 and primero["hoy"] == 1
    assert primero["embudo"]["asignada"] == 1 and primero["nuevas_hoy"] == 1
    assert r["totales"]["nuevas_hoy"] == 3  # v1 es nueva para los 3 perfiles de clientes con ese cargo
    assert (primero["causa"], primero["paso"]) == ("sistema", "idioma")  # 11 pasan el lugar, 8 el idioma (meta 10)
    assert primero["idioma_motivos"] == {"idioma_ingles": 1, "idioma_desconocido": 1, "idioma_otro": 1}
    # P-19.1: totales y por fuente, solo de los 3 perfiles de clientes (la Comunidad no suma)
    assert r["idioma_motivos"] == {"idioma_ingles": 3, "idioma_desconocido": 3, "idioma_otro": 3}
    assert r["idioma_por_fuente"] == {"LinkedIn": {"idioma_ingles": 0, "idioma_desconocido": 3, "idioma_otro": 0},
                                      "Computrabajo": {"idioma_ingles": 3, "idioma_desconocido": 0, "idioma_otro": 3}}
    assert "idioma_desconocido 3" in de.resumen_md({**r, "repeticiones": {"disponible": False}})
    assert primero["por_confirmar"] == {"total": 2, "ubicacion": 1, "funciones": 1, "otro_oficio": 0}
    estable = next(f for f in r["perfiles"] if f["media"] == 11.0)
    assert estable["causa"] == "cumple" and estable["dias_bajo_meta"] == 0 and 99 not in estable["por_dia"]
    assert r["totales"]["estables_en_meta"] == 1 and r["totales"]["en_0_algun_dia"] == 3
    assert [f["indice"] for f in r["perfiles"]] == ["P01", "P02", "P03", "P04", "P05"]
    assert r["perfiles"][-1]["tipo"] == "comunidad"  # la Comunidad va al final y no entra en los totales
    assert r["por_confirmar"]["pendientes"] == 2 and r["por_confirmar"]["por_antiguedad_dias"]["8_o_mas"] == 1
    assert sum(c["faltan_hoy"] for c in r["causas"]) == r["totales"]["faltan_hoy"] == 9 + 10 + 10
    # 3 perfiles de clientes con el mismo cargo (Product Designer): cada par perfil-vacante cuenta una vez.
    assert r["apify"] == {"cargo": 3, "lugar": 3, "idioma": 3, "requisitos": 3, "enlace": 0, "no_recibida": 0,
                          "asignada": 0}
    assert r["enlace_sin_comprobar"]["rechazada"] == 3 and r["enlace_sin_comprobar"]["vencida"] == 3
    assert r["por_fuente"]["Indeed"]["requisitos"] == 3 and r["por_fuente"]["Indeed"]["enlace"] == 0
    assert r["grupos"]["solo_es+remoto"]["perfiles"] == 4


def test_lo_que_sale_no_dice_nombres_ids_ciudades_cargos_ni_metas():
    cfg = _cfg(metas=(7, 13, 10, 10, 10))
    r = de.calcular(**_datos(cfg), ahora=AHORA)
    r["repeticiones"] = {"disponible": False}
    r["avisos_internos"] = 0
    de.lista_blanca(r)
    texto = json.dumps(r, ensure_ascii=False) + de.resumen_md(r)
    prohibidos = [*(c.nombre for c in cfg.clientes), *(c.nombre for c in cfg.cargos), *(str(p.id) for p in cfg.perfiles),
                  *(str(c.id) for c in cfg.clientes), *(str(c.id) for c in cfg.cargos), "Madrid", "Contador",
                  "Designer", "UX", '"CO"', '"ES"', "v1", "r1"]
    assert not [x for x in prohibidos if x in texto]
    assert "meta_diaria" not in texto and "_faltan" not in texto and "_deficit" not in texto


@pytest.mark.parametrize("malo", [{"perfiles": [{"causa": "Product Designer"}]}, {"Bogotá": 1},
                                  {"por_dia": ["Cliente de ejemplo 01"]}, {"fecha": object()},
                                  {"primer_camino_y_repeticion": {"lote -> Ana": 1}}])
def test_lista_blanca_rechaza_texto_libre(malo):
    with pytest.raises(ValueError):
        de.lista_blanca(malo)


def test_textos_fijos():
    assert de.familia_fuente("LinkedIn (Apify)") == "LinkedIn (Apify)"
    assert de.familia_fuente("Laborum") == "Bumeran y hermanos" and de.familia_fuente("Greenhouse") == \
        "Portales de empresas"
    assert de.familia_fuente("Un portal nuevo de Lima") == "Otras"
    assert de.categoria_enlace({"_verificacion": "verificada", "_comprobada_en": COMPROBADA}, AHORA) == ""
    assert de.categoria_enlace({"_verificacion": "verificada", "_comprobada_en": ""}, AHORA) == "vencida"
    assert de.categoria_enlace({"_verificacion": "pendiente", "_motivo_enlace": "sin comprobación directa"}) == \
        "solo_vista"
    assert de.categoria_enlace({"_verificacion": "pendiente", "_motivo_enlace": "requiere iniciar sesión"}) == "bloqueo"
    assert de.categoria_enlace({"_verificacion": "pendiente", "_motivo_enlace": "contenido insuficiente"}) == \
        "no_comprobable"
    assert de.categoria_enlace({"_verificacion": ""}) == "sin_turno"
    assert de.camino([{"rescatada": "bodega"}]) == "rescate" and de.camino([{"tipo": "post"}]) == "post"
    assert de.camino([{"reutilizada": True}]) == "reutilizada" and de.camino([{"aprobada_por": "x"}]) == "sirve"
    assert de.camino([{"ampliacion": "empresa_4"}]) == "lote_ampliada" and de.camino(None) == "lote"
    assert de.camino([{"funciones": True}]) == "sirve"  # «Sirve» anterior a v49
    assert de.camino([{"funciones": "fuerte"}]) == "lote"  # el nivel de evidencia no es un «Sirve»


class Pedir:
    """PostgREST falso: filtra `in.(…)`, `eq.` y la página siguiente (`gt.`), ordena y corta como `paginar` espera."""

    def __init__(self, tablas):
        self.tablas, self.llamadas = tablas, []

    def __call__(self, metodo, ruta, params=None, **_):
        assert metodo == "GET"  # solo lectura
        self.llamadas.append(ruta)
        filas = list(self.tablas[ruta])
        orden = (params or {}).get("order")
        for campo, valor in (params or {}).items():
            if campo in ("select", "order", "limit"):
                continue
            if valor.startswith("in.("):
                filas = [f for f in filas if str(f[campo]) in valor[4:-1].split(",")]
            elif valor.startswith("eq."):
                filas = [f for f in filas if str(f.get(campo)) == valor[3:]]
            elif valor.startswith("gt."):
                filas = [f for f in filas if str(f[campo]) > valor[3:]]
            elif valor.startswith("gte."):
                filas = [f for f in filas if str(f.get(campo) or "") >= valor[4:]]
        if orden:
            filas.sort(key=lambda f: str(f[orden]))
        return filas[:int(params.get("limit", len(filas) or 1))] if orden else filas


ASIGNACIONES = [
    {"id": "a1", "perfil_id": "p1", "cliente_id": "c1", "vacante_id": "v1", "ejecucion_id": "e1",
     "creada_en": "2026-11-27T11:00:00", "explicacion": [{"grado": "exacto"}]},
    {"id": "a2", "perfil_id": "p1", "cliente_id": "c1", "vacante_id": "v1", "ejecucion_id": "e2",
     "creada_en": "2026-11-28T11:00:00", "explicacion": [{"rescatada": "bodega"}]},
    {"id": "a3", "perfil_id": "p2", "cliente_id": "c2", "vacante_id": "v1", "ejecucion_id": "e1",
     "creada_en": "2026-11-27T11:00:00", "explicacion": []},
    {"id": "a4", "perfil_id": "p1", "cliente_id": "c1", "vacante_id": "v3", "ejecucion_id": "e2",
     "creada_en": "2026-11-28T11:00:00", "explicacion": [{"reutilizada": True}]},
]


def test_repeticiones_por_camino_fecha_y_whatsapp():
    pedir = Pedir({"panel_ejecuciones": [{"id": "e1", "fecha": "2026-11-27"}, {"id": "e2", "fecha": "2026-11-28"}],
                   "panel_asignaciones": ASIGNACIONES,
                   "panel_borradores": [{"id": "b1", "cliente_id": "c1", "estado": "enviado", "vacantes": ["v1"]},
                                        {"id": "b2", "cliente_id": "c1", "estado": "enviado", "vacantes": ["v1", "v3"]},
                                        {"id": "b3", "cliente_id": "c2", "estado": "pendiente", "vacantes": ["v1"]}]})
    r = de.repeticiones(pedir)
    assert r["asignaciones_total"] == 4 and r["pares_distintos"] == 3 and r["pares_repetidos"] == 1
    assert r["filas_de_mas"] == 1 and r["perfiles_afectados"] == 1 and r["clientes_afectados"] == 1
    assert r["primer_camino_y_repeticion"] == {"lote -> rescate": 1}
    assert r["repeticiones_por_fecha"] == {"2026-11-28": 1}
    assert r["whatsapp"] == {"pares_repetidos_en_2_o_mas_borradores": 1, "pares_repetidos_enviados_2_o_mas_veces": 1}
    de.lista_blanca({"repeticiones": r})


class Repo:
    """Lo mínimo de RepositorioSupabase que usa `leer`, con datos sintéticos; `ajuste` falla con un texto privado."""

    def __init__(self, cfg):
        self.cfg = cfg
        pids = [str(p.id) for p in cfg.perfiles]
        self.pids = pids
        self.pedir = Pedir({
            "catalogo_vacantes": [{**f, "status": "active"} for f in CATALOGO],
            "panel_revisiones": [{"vacante_id": "r1", "estado": "pendiente", "motivo": "ubicación por confirmar",
                                  "creada_en": FECHA, "perfiles": [{"perfil_id": pids[0]}]}],
            "panel_ejecuciones": [{"id": "e1", "fecha": FECHA}],
            "panel_asignaciones": [{"id": "a1", "perfil_id": pids[0], "cliente_id": "c", "vacante_id": "v1",
                                    "ejecucion_id": "e1", "creada_en": FECHA, "explicacion": []}],
            "panel_borradores": []})

    def operativa(self, fecha):
        return {"revision": 4, "configuracion": self.cfg.model_dump(mode="json")}

    def ejecuciones(self):
        return [{"id": "e1", "fecha": FECHA, "revision": 4}]

    def versiones(self, revisiones):
        assert revisiones == [4]
        return {4: self.cfg.model_dump(mode="json")}

    def asignaciones_por_perfil(self, ids):
        return Counter({("e1", self.pids[0]): 1})

    def recibidas(self, perfil_ids):
        return {self.pids[0]: {"v1", "v2"}}

    def asignadas_de(self, ejecucion_id):
        return {self.pids[0]: {"v1"}}

    def ajuste(self, clave, defecto=None):
        raise RuntimeError("Cliente de ejemplo 01 en Bogotá")


def test_medir_lee_solo_y_no_imprime_los_avisos_internos(capsys):
    r = de.medir(Repo(_cfg()), FECHA, AHORA)
    salida = capsys.readouterr()
    assert "Bogotá" not in salida.out + salida.err and r["avisos_internos"] >= 1
    assert next(f for f in r["perfiles"] if f["hoy"] == 1)["embudo"]["asignada"] == 1 and r["repeticiones"]["pares_repetidos"] == 0


def test_main_si_falla_solo_dice_el_tipo(monkeypatch, capsys, tmp_path):
    import panel.repositorio as repositorio

    def roto():
        raise RuntimeError("clave sb_secret_xxx de Cliente de ejemplo 01")
    monkeypatch.setattr(repositorio, "RepositorioSupabase", roto)
    assert de.main(["--salida", str(tmp_path)]) == 1
    salida = capsys.readouterr().out
    assert "::error::" in salida and "RuntimeError" in salida and "Cliente" not in salida and "sb_secret" not in salida


# ── P-21.1: embudo de los posts ─────────────────────────────────────────────────────────────────────────────────────
TEXTO_POST = ("Estamos buscando Diseñador de Producto para trabajar 100% remoto desde Latam. Requisitos: Figma, "
              "investigación de usuarios y prototipado. Escríbeme por mensaje directo para postular.")


def _post(titulo="Diseñador de Producto", empresa="Acme", n=1, **extra):
    from buscador import catalogo, vacante
    v = vacante.crear_post(titulo, empresa, f"https://www.linkedin.com/posts/acme_{n}", "", TEXTO_POST,
                           "2026-11-28T10:00:00Z", None, {"perfil": "https://www.linkedin.com/in/x"}, FECHA)
    v.update(ubicacion_deducida="", ubicacion_sin_confirmar=False, **extra)
    fila_cat = catalogo.fila(v, "2026-11-28T12:00:00+00:00")
    return {"id": fila_cat["id"], "datos": fila_cat["datos"], "description_full": fila_cat["description_full"],
            "observed_at": fila_cat["observed_at"], "status": "active"}


def test_posts_embudo_por_perfil_y_por_dia():
    cfg = _cfg(metas=(10, 10, 10, 10, 10))
    pids = [str(p.id) for p in cfg.perfiles]
    apto, otro, viejo = _post(n=1), _post(n=2), _post(n=3)
    otro["datos"] = dict(otro["datos"], titulo="Contador Público")  # otro cargo
    viejo["observed_at"] = "2026-11-20T12:00:00+00:00"
    # P-21.17: fuera de la ventana más larga que mira el panel (publicado hace más de 30 días)
    viejo["datos"] = dict(viejo["datos"], fecha_publicacion="2026-10-20")
    sin_contacto = _post(n=4)
    sin_contacto["datos"] = dict(sin_contacto["datos"], contacto={})
    pedir = Pedir({"catalogo_vacantes": [{**apto, "datos->>tipo": "post"}, {**otro, "datos->>tipo": "post"},
                                         {**viejo, "datos->>tipo": "post"}, {**sin_contacto, "datos->>tipo": "post"}],
                   "panel_asignaciones": [{"id": "a1", "perfil_id": pids[0], "vacante_id": apto["id"],
                                           "ejecucion_id": "e1"},
                                          {"id": "a2", "perfil_id": pids[0], "vacante_id": "v1",
                                           "ejecucion_id": "e1"}]})
    posts = de.leer_posts(pedir, FECHA)
    assert len(posts) == 4 and {v["id"] for v in de.posts_recientes(posts, FECHA)} == {apto["id"], otro["id"]}
    r = de.resumen_posts(posts, de.leer_asignaciones_posts(pedir, posts), [{"id": "e1", "fecha": FECHA}], FECHA)
    assert r["por_dia"]["2026-11-28"] == {"en_catalogo": 3, "activos": 3, "entregables": 2, "asignaciones": 1,
                                          "perfiles_con_post": 1}
    assert r["por_dia"]["2026-11-20"]["en_catalogo"] == 1
    assert r["no_entregable"] == {"post_contacto": 1} and r["recientes"] == 2
    datos = _datos(cfg)
    datos["asignadas_hoy"] = {pids[0]: {"v1", apto["id"]}}
    salida = de.calcular(**datos, ahora=AHORA, posts=posts)
    pasos = [f["posts"] for f in salida["perfiles"]]
    assert sum(x["post_cargo"] for x in pasos) == 3  # los 3 perfiles de Product Designer; el de Contador no cuenta
    assert sum(x["post_asignado_hoy"] for x in pasos) == 1
    assert sum(x["post_sin_asignar"] for x in pasos) == 1  # apto para otro perfil corto y no le llegó
    assert all(isinstance(x["post_bajo_tope"], bool) for x in pasos)
    salida["posts"], salida["repeticiones"], salida["avisos_internos"] = r, {"disponible": False}, 0
    de.lista_blanca(salida)
    md = de.resumen_md(salida)
    assert "Posts de LinkedIn (P-21.1)" in md and "Acme" not in json.dumps(salida) + md


def test_post_apto_para_quien_ya_esta_en_su_tope_no_cuenta_como_sin_asignar():
    """P-21.5: en la medición 46478532616, P10 y la Comunidad (ya en su tope) salían con posts «sin asignar»; el
    panel no se los da a propósito. Ahora van a «en su tope» y «sin asignar» es solo lo que se pierde."""
    cfg = _cfg()
    posts = de.posts_recientes(de.leer_posts(Pedir({"catalogo_vacantes": [{**_post(), "datos->>tipo": "post"}]}),
                                             FECHA), FECHA)
    raw, p = _datos(cfg)["cargos"][str(cfg.perfiles[0].cargo_id)], cfg.perfiles[0]
    bajo = de.embudo_posts(posts, raw, p, FECHA, set(), set(), bajo_tope=True)
    en_tope = de.embudo_posts(posts, raw, p, FECHA, set(), set(), bajo_tope=False)
    assert (bajo["post_apto"], bajo["post_sin_asignar"], bajo["post_en_su_tope"]) == (1, 1, 0)
    assert (en_tope["post_apto"], en_tope["post_sin_asignar"], en_tope["post_en_su_tope"]) == (1, 0, 1)


def test_posts_reintenta_una_vez_y_avisa_sin_datos(monkeypatch, capsys):
    """1 dic: la sección de posts falló una vez justo al terminar la búsqueda. Se reintenta y el aviso solo dice el
    tipo de error y dónde saltó (el registro es público)."""
    llamadas = []

    def falla_una_vez(pedir, fecha):
        llamadas.append(fecha)
        if len(llamadas) == 1:
            raise RuntimeError("dato-privado-que-no-debe-salir")
        return []

    monkeypatch.setattr(de, "ESPERA_REINTENTO", 0)
    monkeypatch.setattr(de, "leer_posts", falla_una_vez)
    de.medir(Repo(_cfg()), FECHA, AHORA)
    salida = capsys.readouterr().out
    assert len(llamadas) == 2
    assert "::warning::Medición: la sección de posts no se pudo leer (intento 1 de 2): RuntimeError" in salida
    assert "dato-privado" not in salida


def test_un_post_raro_se_salta(monkeypatch, capsys):
    from buscador import vacante
    original = vacante.reetiquetar

    def rompe_uno(datos, **kw):
        if datos.get("titulo") == "roto":
            raise KeyError("x")
        return original(datos, **kw)

    monkeypatch.setattr(vacante, "reetiquetar", rompe_uno)
    filas = [{**_post(), "datos->>tipo": "post"}, {**_post(), "id": "f" * 16, "datos->>tipo": "post",
                                                    "datos": {**_post()["datos"], "titulo": "roto"}}]
    posts = de.leer_posts(Pedir({"catalogo_vacantes": filas}), FECHA)
    assert len(posts) == 1
    assert "un post del catálogo no se pudo releer (se salta): KeyError" in capsys.readouterr().out


def test_buscar_perfil_devuelve_solo_indices(capsys):
    """Oscar, 1 dic: encontrar el índice anónimo de un perfil por país donde vive + texto del cargo."""
    cfg = _cfg()
    r = de.medir(Repo(cfg), FECHA, AHORA, buscar=("", "zzz-no-existe"))
    assert r["coinciden"] == []
    p = cfg.perfiles[0]
    cargo = next(c for c in cfg.cargos if c.id == p.cargo_id)
    palabra = cargo.nombre.split()[0].upper()  # sin importar mayúsculas
    r = de.medir(Repo(cfg), FECHA, AHORA, buscar=(p.vive_en.lower(), palabra))
    assert r["coinciden"] and all(i.startswith("P") for i in r["coinciden"])
    r2 = de.medir(Repo(cfg), FECHA, AHORA, buscar=("ZZ", palabra))
    assert r2["coinciden"] == []
    assert "coinciden" not in de.medir(Repo(cfg), FECHA, AHORA)

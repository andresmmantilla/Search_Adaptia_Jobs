"""P-17.7: la comprobación de enlaces ya abre la ficha pública de LinkedIn (la misma que lee la búsqueda) y antes
descartaba su descripción. Ahora la guarda en la vacante que no la tenía, sin pedir nada más y sin cambiar el veredicto."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from buscador import vacante, verificar_enlaces as ve

AHORA = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)
URL = "https://www.linkedin.com/jobs/view/4321"
TITULO = "Diseñador de Producto Senior"
ES = ("Buscamos una persona para diseñar productos digitales con nuestro equipo, hacer investigación con usuarios, "
      "prototipos y pruebas de usabilidad. Trabajarás de forma remota desde Colombia con el área de producto y "
      "tecnología, y participarás en las decisiones del equipo. ") * 3
EN = ("We are looking for a designer to shape our digital products with the team, run user research, prototypes and "
      "usability tests. You will work remotely with product and engineering and take part in team decisions. ") * 3


def ficha(titulo=TITULO, texto=ES, cerrada=False, descripcion=True):
    return ('<section><h2 class="top-card-layout__title font-sans">' + titulo + "</h2>"
            + ('<figcaption class="closed-job__flavor--closed">No longer accepting applications</figcaption>'
               if cerrada else "")
            + (f'<div class="show-more-less-html__markup"><p>{texto}</p></div>' if descripcion else "")
            + "</section>")


class Sesion:
    def __init__(self, http=200, texto=""):
        self.http, self.texto, self.pedidas = http, texto, []

    def get(self, url, **op):
        self.pedidas.append(url)
        return SimpleNamespace(status_code=self.http, text=self.texto)


CASOS = [(200, ficha()), (200, ficha(texto=EN)), (200, ficha(cerrada=True)), (200, ficha("Data Engineer")),
         (200, ficha(descripcion=False)), (200, ficha(texto="Corta.")), (200, "<html>Otras vacantes</html>"),
         (429, ""), (404, ""), (500, "")]


@pytest.mark.parametrize("http,pagina", CASOS)
def test_mismo_veredicto_y_mismas_peticiones_con_o_sin_textos(http, pagina):
    antes, despues = Sesion(http, pagina), Sesion(http, pagina)
    sin = ve.comprobar(URL, TITULO, sesion=antes, ahora=AHORA)
    textos = {}
    con = ve.comprobar(URL, TITULO, sesion=despues, ahora=AHORA, textos=textos)
    assert con == sin  # el resultado (que el panel guarda tal cual) no cambia ni lleva la descripción
    assert despues.pedidas == antes.pedidas == [ve.LINKEDIN_FICHA + "4321"]  # 0 peticiones extra
    if sin["estado"] == "verificada" and pagina in (ficha(), ficha(texto=EN)):
        assert textos[(URL, TITULO)].startswith(("Buscamos", "We are"))
    else:  # cerrada, de otro aviso, sin texto, texto corto o bloqueo: nada que guardar
        assert textos == {}


def test_un_fallo_al_leer_el_texto_no_cambia_el_veredicto(monkeypatch):
    from buscador.fuentes import linkedin_publico

    def romper(_):
        raise ValueError("html raro")
    monkeypatch.setattr(linkedin_publico, "ficha", romper)
    textos = {}
    r = ve.comprobar(URL, TITULO, sesion=Sesion(200, ficha()), ahora=AHORA, textos=textos)
    assert r["estado"] == "verificada" and textos == {}


def test_auditar_sin_textos_llama_como_antes():
    def comprobar_viejo(u, titulo, *, ahora=None, plazo=None):  # sin `textos`: como los comprobadores del panel
        return {"url": u, "destino": u, "estado": "verificada", "motivo": "ficha de LinkedIn abierta",
                "comprobada_en": ahora.isoformat().replace("+00:00", "Z"), "http": 200, "saltos": 0, "ruta": [u]}
    v = _sin_descripcion()
    cache = {}
    assert ve.auditar([v], cache, segundos=5, comprobar_url=comprobar_viejo, ahora=AHORA) == 1
    assert v["verificacion"]["estado"] == "verificada" and v["_descripcion"] == ""
    assert set(cache[URL]) == {"url", "destino", "estado", "motivo", "comprobada_en", "http", "saltos", "ruta", "_titulo"}


def _sin_descripcion(titulo=TITULO, enlace=URL):
    v = vacante.crear(titulo, "Acme", enlace, "LinkedIn", ubicacion="Colombia", remoto=True, hoy="2026-11-28")
    assert v is not None and v["_descripcion"] == "" and not v["idioma"]
    return v


def test_incorporar_textos_rehace_las_etiquetas():
    v = _sin_descripcion()
    ident = id(v)
    ganadas = ve.incorporar_textos([v], {(URL, TITULO): ES})
    assert ganadas == [v] and id(ganadas[0]) == ident  # el mismo objeto que tienen la bodega y la selección
    assert v["_descripcion"] == ES and v["idioma"] == "es" and v["resumen"] == " ".join(ES.split())[:300]
    assert v["familias"] and v["id"] == _sin_descripcion()["id"]
    # Igual que si la descripción hubiera llegado por la relectura (`vacante.crear` con el texto).
    leida = vacante.crear(TITULO, "Acme", URL, "LinkedIn", ubicacion="Colombia", descripcion=ES, remoto=True,
                          hoy="2026-11-28")
    for campo in ("idioma", "ingles", "anos_min", "salario", "familias", "paises", "modalidad", "herramientas"):
        assert v[campo] == leida[campo], campo


def test_incorporar_textos_no_pisa_ni_guarda_sin_cargo(monkeypatch):
    con_texto = dict(_sin_descripcion(), _descripcion=EN)
    assert ve.incorporar_textos([con_texto], {(URL, TITULO): ES}) == [] and con_texto["_descripcion"] == EN
    otro_titulo = _sin_descripcion()
    assert ve.incorporar_textos([otro_titulo], {(URL, "Otro aviso"): ES}) == []  # el texto es de su título
    sin_cargo = _sin_descripcion()
    from buscador import familias
    monkeypatch.setattr(familias, "clasificar", lambda titulo, texto="": [])  # con el texto ya no es de ningún cargo
    assert ve.incorporar_textos([sin_cargo], {(URL, TITULO): ES}) == [] and sin_cargo["_descripcion"] == ""


def test_un_fallo_al_reetiquetar_deja_la_vacante_igual(monkeypatch):
    v = _sin_descripcion()
    copia = dict(v)

    def romper(_v, publicada=False):
        _v["idioma"] = "roto"
        raise KeyError("x")
    monkeypatch.setattr(vacante, "reetiquetar", romper)
    assert ve.incorporar_textos([v], {(URL, TITULO): ES}) == [] and v == copia


def test_preparar_guarda_la_descripcion_en_la_misma_corrida(monkeypatch):
    """Captura horaria: la vacante reciente sin descripción se comprueba como siempre; ahora además queda con su texto
    e idioma, y la misma corrida ya la puede entregar."""
    real = ve.comprobar
    sesiones = []

    def comprobar(u, titulo, **op):
        sesiones.append(Sesion(200, ficha()))
        return real(u, titulo, sesion=sesiones[-1], **op)
    monkeypatch.setattr(ve, "comprobar", comprobar)
    hoy = "2026-11-28"
    antes, despues = _sin_descripcion(), _sin_descripcion()
    from buscador import contrato
    assert contrato.entregable(antes) == "sin descripción completa"

    monkeypatch.setattr(ve, "incorporar_textos", lambda vacantes, textos: [])  # como antes de la P-17.7
    r_antes = ve.preparar([antes], {}, hoy, {}, incremental=True, cfg={"vacantes_por_captura": 4, "segundos_captura": 10})
    pedidas_antes = sum(len(s.pedidas) for s in sesiones)
    monkeypatch.undo()
    monkeypatch.setattr(ve, "comprobar", comprobar)
    sesiones.clear()
    r = ve.preparar([despues], {}, hoy, {}, incremental=True, cfg={"vacantes_por_captura": 4, "segundos_captura": 10})

    assert sum(len(s.pedidas) for s in sesiones) == pedidas_antes == 1  # la misma ficha, ninguna petición extra
    assert despues["verificacion"]["estado"] == antes["verificacion"]["estado"] == "verificada"
    assert despues["verificacion"]["motivo"] == antes["verificacion"]["motivo"]
    assert antes["_descripcion"] == "" and despues["_descripcion"] == ES.strip() and despues["idioma"] == "es"
    assert r_antes["descripciones_ganadas"] == 0
    assert r["descripciones_ganadas"] == 1 and r["descripciones_en_espanol"] == 1
    assert r["en_espanol_de_solo_espanol"] == 0  # sin personas de solo español en esta prueba
    assert contrato.entregable(despues, ("es",)) != "sin descripción completa"

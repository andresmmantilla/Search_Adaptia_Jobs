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


# (http, página, texto que se guarda): solo la ficha aprobada con 200+ caracteres de descripción da texto.
CASOS = [(200, ficha(), ES.strip()), (200, ficha(texto=EN), EN.strip()), (200, ficha(cerrada=True), None),
         (200, ficha("Data Engineer"), None), (200, ficha(descripcion=False), None), (200, ficha(texto="Corta."), None),
         (200, "<html>Otras vacantes</html>", None), (429, "", None), (404, "", None), (500, "", None)]


@pytest.mark.parametrize("http,pagina,esperado", CASOS)
def test_mismo_veredicto_y_mismas_peticiones_con_o_sin_textos(http, pagina, esperado):
    antes, despues = Sesion(http, pagina), Sesion(http, pagina)
    sin = ve.comprobar(URL, TITULO, sesion=antes, ahora=AHORA)
    textos = {}
    con = ve.comprobar(URL, TITULO, sesion=despues, ahora=AHORA, textos=textos)
    assert con == sin  # el resultado (que el panel guarda tal cual) no cambia ni lleva la descripción
    assert despues.pedidas == antes.pedidas == [ve.LINKEDIN_FICHA + "4321"]  # 0 peticiones extra
    assert textos == ({(URL, TITULO): esperado} if esperado else {})


def test_un_fallo_al_leer_el_texto_no_cambia_el_veredicto(monkeypatch):
    from buscador.fuentes import linkedin_publico

    def romper(_):
        raise ValueError("html raro")
    monkeypatch.setattr(linkedin_publico, "ficha", romper)
    textos = {}
    r = ve.comprobar(URL, TITULO, sesion=Sesion(200, ficha()), ahora=AHORA, textos=textos)
    assert r["estado"] == "verificada" and textos == {}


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


CFG = {"vacantes_por_captura": 4, "segundos_captura": 10}


def _captura(monkeypatch, sin_textos=False):
    """Una captura horaria con una vacante reciente de LinkedIn sin descripción. `sin_textos`: como antes de la P-17.7
    (la descripción no se guarda). Devuelve (vacante, resumen, peticiones a LinkedIn)."""
    real, sesiones = ve.comprobar, []

    def comprobar(u, titulo, **op):
        sesiones.append(Sesion(200, ficha()))
        return real(u, titulo, sesion=sesiones[-1], **op)
    monkeypatch.setattr(ve, "comprobar", comprobar)
    if sin_textos:
        monkeypatch.setattr(ve, "incorporar_textos", lambda vacantes, textos: [])
    v = _sin_descripcion()
    r = ve.preparar([v], {}, "2026-11-28", {}, incremental=True, cfg=CFG)
    return v, r, sum(len(s.pedidas) for s in sesiones)


def test_preparar_sin_textos_es_lo_de_antes(monkeypatch):
    v, r, pedidas = _captura(monkeypatch, sin_textos=True)
    assert pedidas == 1 and v["verificacion"]["estado"] == "verificada" and v["_descripcion"] == ""
    assert r["descripciones"]["ganadas"] == 0


def test_preparar_guarda_la_descripcion_en_la_misma_corrida(monkeypatch):
    """La vacante reciente sin descripción se comprueba como siempre (misma ficha, mismo veredicto) y además queda con
    su texto e idioma: la misma corrida ya la puede entregar."""
    from buscador import contrato
    v, r, pedidas = _captura(monkeypatch)
    assert pedidas == 1  # la misma ficha que antes: ninguna petición extra
    assert v["verificacion"]["estado"] == "verificada" and v["verificacion"]["motivo"] == "ficha de LinkedIn abierta"
    assert v["_descripcion"] == ES.strip() and v["idioma"] == "es"
    assert r["descripciones"] == {"ganadas": 1, "en_espanol": 1, "en_espanol_de_solo_espanol": 0}  # sin personas
    assert contrato.entregable(v, ("es",)) != "sin descripción completa"

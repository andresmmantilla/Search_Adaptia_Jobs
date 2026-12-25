"""P-20.6 (decisión de Oscar, 30 nov: PRUEBA con vuelta atrás). LinkedIn de la Bodega y del refuerzo con el ritmo de
la captura horaria (`datos/config.yaml` → `linkedin_ritmo`). Sin red: un reloj falso y respuestas falsas; ninguna
petición a LinkedIn."""
import hashlib
import json
from pathlib import Path

import pytest
import yaml

from buscador import cobertura, estado_privado, http, vigia
from buscador.fuentes import linkedin_publico
from buscador.fuentes.linkedin_publico import Ritmo

RAIZ = Path(__file__).resolve().parents[1]
NUEVO = {"activo": True, "pausa": [0.5, 1.0], "espera_429": [5, 10], "descanso": 150, "devolver_si_429": 0.6,
         "devolver_desde": 60}
FICHA = '<div class="show-more-less-html__markup">' + "Diseño de producto remoto. " * 20 + "</div>"
# Traza (peticiones con su hora y esperas) del código de main ANTES de P-20.6 en `_escenario()` con cliente
# `Cliente(pausa=(1.0, 2.5))`: 29 páginas, 30 fichas, 89 peticiones, 30 esperas de 60 s. Con `activo: false` debe salir
# idéntica.
HUELLA_DE_HOY = "5ef3430dd6a0859d"


class _R:
    def __init__(self, status, text="", url="https://www.linkedin.com/jobs-guest/jobs/api/x"):
        self.status_code, self.text, self.url = status, text, url


def _tarjetas(n0):
    return "".join(f'<li><div data-entity-urn="urn:li:jobPosting:{n0 + i}"><h3 class="base-search-card__title">'
                   f'Product Designer</h3><h4 class="base-search-card__subtitle">Acme</h4>'
                   f'<span class="job-search-card__location">Bogotá, Colombia</span></div></li>' for i in range(10))


class _Sesion:
    """La sesión HTTP del `Cliente`: cada petición tarda `red` s del reloj falso; `respuesta(n)` decide la n-ésima
    (None = 200 normal, o un código)."""

    def __init__(self, reloj, respuesta, red=0.3):
        self.reloj, self.respuesta, self.red, self.n, self.traza, self.ids = reloj, respuesta, red, 0, [], 10_000

    def get(self, url, params=None, **_):
        self.n += 1
        self.reloj[0] += self.red
        codigo = self.respuesta(self.n)
        if codigo is not None:
            self.traza.append((str(codigo), round(self.reloj[0], 2)))
            return _R(codigo)
        self.traza.append(("200", round(self.reloj[0], 2)))
        if "seeMoreJobPostings" in url:
            self.ids += 10
            return _R(200, _tarjetas(self.ids))
        return _R(200, FICHA)


def uno_de_cada_tres(n):
    return 429 if n % 3 == 1 else None


@pytest.fixture
def reloj(monkeypatch):
    """Reloj falso: las pausas y esperas del `Cliente` (y el descanso) lo adelantan; `uniform` da el punto medio."""
    ahora, esperas = [0.0], []

    def dormir(s):
        esperas.append(round(s, 2))
        ahora[0] += s
    monkeypatch.setattr(http.time, "sleep", dormir)
    monkeypatch.setattr(http.random, "uniform", lambda a, b: (a + b) / 2)
    cobertura.configurar_personas()
    yield ahora, esperas


def _escenario(reloj, cliente, ritmo=None, respuesta=uno_de_cada_tres, max_fichas=450, limite=1950):
    """Lo de la Bodega: 50 min × 0,65 = 1.950 s para buscar y leer fichas (975 s de búsqueda)."""
    ahora, esperas = reloj
    sesion = _Sesion(ahora, respuesta)
    cliente.sesion = sesion
    mapa = [{"id": f"f{i}", "consultas": [f"cargo {i}"]} for i in range(20)]
    activos = [(c, c) for c in ("CO", "MX", "AR", "CL", "PE")]
    _, stats = linkedin_publico.buscar(cliente, mapa, activos, {}, 450, hoy="2026-11-30", max_fichas=max_fichas,
                                       max_dias=30, reloj=lambda: ahora[0], limite_segundos=limite,
                                       **({"ritmo": ritmo} if ritmo is not None else {}))
    huella = hashlib.sha256(json.dumps([sesion.traza, esperas]).encode()).hexdigest()[:16]
    return stats, sesion, huella


def _utiles_en_busqueda(sesion, segundos=975):
    return sum(1 for codigo, t in sesion.traza if codigo == "200" and t <= segundos)


def test_activo_false_es_exactamente_el_ritmo_de_hoy(reloj):
    ritmo = Ritmo(dict(NUEVO, activo=False))
    cliente = ritmo.cliente((1.0, 2.5))
    assert (cliente.pausa, cliente.espera_429, cliente.timeout) == ((1.0, 2.5), (45, 75), 25)
    stats, sesion, huella = _escenario(reloj, cliente, ritmo)
    assert huella == HUELLA_DE_HOY  # mismas peticiones, a la misma hora, con las mismas esperas que antes
    assert (stats["busquedas"], stats["con_descripcion"], sesion.n) == (29, 30, 89)
    assert stats["descansos"] == 0 and not stats["ritmo_nuevo"] and not stats["ritmo_devuelto"]
    assert (stats["peticiones"], stats["bloqueos_429"], stats["bloqueos_duros"]) == (89, 30, 0)


@pytest.mark.parametrize("opciones", [None, {}, {"activo": "true"}, {"activo": 1}])
def test_sin_la_seccion_o_sin_un_true_claro_es_el_ritmo_de_hoy(reloj, opciones):
    ritmo = Ritmo(opciones)
    assert not ritmo.nuevo
    _, _, huella = _escenario(reloj, ritmo.cliente((1.0, 2.5)), ritmo)
    assert huella == HUELLA_DE_HOY


def test_ritmo_nuevo_lee_mas_de_150_paginas_utiles_en_975_s(reloj):
    ahora, _ = reloj
    _, antes, _ = _escenario(reloj, Ritmo().cliente((1.0, 2.5)), max_fichas=0)
    ahora[0] = 0.0
    ritmo = Ritmo(NUEVO)
    cliente = ritmo.cliente((1.0, 2.5))
    assert (cliente.pausa, cliente.espera_429) == ((0.5, 1.0), (5, 10))
    stats, despues, _ = _escenario(reloj, cliente, ritmo, max_fichas=0)
    assert _utiles_en_busqueda(antes) < 45   # hoy: unas 30 (en la Bodega real, unas 40)
    assert _utiles_en_busqueda(despues) > 150
    assert stats["bloqueos_429"] / stats["peticiones"] < 0.5 and not stats["ritmo_devuelto"]
    assert stats["segundos_busqueda"] >= 975 and stats["segundos_fichas"] == 0


def test_un_bloqueo_duro_devuelve_el_ritmo_de_hoy_el_resto_de_la_corrida(reloj, capsys):
    ritmo = Ritmo(NUEVO)
    cliente = ritmo.cliente((1.0, 2.5))
    stats, sesion, _ = _escenario(reloj, cliente, ritmo, respuesta=lambda n: 999 if n == 5 else None, limite=60)
    assert ritmo.devuelto and stats["ritmo_devuelto"] and stats["ritmo_motivo"] == linkedin_publico.DEVUELTO_DURO
    assert stats["bloqueos_duros"] == 1
    assert (cliente.pausa, cliente.espera_429) == ((1.0, 2.5), (45, 75))  # el resto de la fase, con el de hoy
    assert "#linkedin-ritmo" in capsys.readouterr().err
    # El refuerzo de la misma corrida recibe un cliente con el ritmo de hoy y no descansa
    otro = ritmo.cliente((1, 2.5))
    assert (otro.pausa, otro.espera_429) == ((1, 2.5), (45, 75)) and not ritmo.descansar(otro, {})


def test_muchos_429_devuelven_el_ritmo(reloj):
    ritmo = Ritmo(NUEVO)
    stats, _, _ = _escenario(reloj, ritmo.cliente((1.0, 2.5)), ritmo,
                             respuesta=lambda n: None if n % 3 == 0 else 429, limite=600)
    assert stats["ritmo_devuelto"] and stats["ritmo_motivo"] == linkedin_publico.DEVUELTO_429
    assert ritmo.peticiones >= 20 and ritmo.bloqueos_429 >= 0.6 * ritmo.peticiones


def test_pocas_peticiones_no_bastan_para_devolver(reloj):
    ritmo = Ritmo(NUEVO)
    cliente = ritmo.cliente((1.0, 2.5))
    cliente.sesion = _Sesion(reloj[0], lambda n: 429)
    ritmo.pedir(cliente, linkedin_publico.AVISO + "1")  # 2 peticiones, 2 429: el 100 %, pero menos de 20
    assert not ritmo.devuelto


def test_tras_4_429_seguidos_descansa_una_vez_por_fase_y_despues_corta(reloj):
    ahora, esperas = reloj
    ritmo = Ritmo(dict(NUEVO, devolver_desde=1000))  # aquí solo se mira el descanso

    def respuesta(n):  # 20 normales, 8 429 (4 páginas bloqueadas), 10 normales, y 429 sin fin
        return 429 if 21 <= n <= 28 or n > 38 else None
    stats, sesion, _ = _escenario(reloj, ritmo.cliente((1.0, 2.5)), ritmo, respuesta=respuesta, max_fichas=0)
    assert esperas.count(150) == 1 and stats["descansos"] == 1
    assert stats["fallidas"] == 8 and stats["busquedas"] == 38  # 20 + 4 + 10 + 4: tras el 2.º tramo, corta
    assert stats["segundos_busqueda"] < 975  # cortó antes de agotar su tiempo


def test_con_el_ritmo_de_hoy_4_429_seguidos_cortan_sin_descanso(reloj):
    _, esperas = reloj
    ritmo = Ritmo(dict(NUEVO, activo=False))
    stats, _, _ = _escenario(reloj, ritmo.cliente((1.0, 2.5)), ritmo,
                             respuesta=lambda n: 429 if n > 20 else None, max_fichas=0)
    assert 150 not in esperas and stats["descansos"] == 0 and stats["fallidas"] == 4


def test_no_descansa_si_a_la_fase_no_le_queda_tiempo_para_aprovecharlo(reloj):
    _, esperas = reloj
    ritmo = Ritmo(dict(NUEVO, devolver_desde=1000))
    # El refuerzo: 3 min, 90 s de búsqueda. Tras 4 429 seguidos ya no quedan 150 s: corta como siempre.
    stats, _, _ = _escenario(reloj, ritmo.cliente((1, 2.5)), ritmo, respuesta=lambda n: 429 if n > 4 else None,
                             max_fichas=0, limite=180)
    assert 150 not in esperas and stats["descansos"] == 0 and stats["fallidas"] == 4


def test_las_fichas_no_descansan_por_fallos_de_la_busqueda_que_no_son_429(reloj):
    _, esperas = reloj
    ritmo = Ritmo(dict(NUEVO, devolver_desde=1000))
    stats, sesion, _ = _escenario(reloj, ritmo.cliente((1.0, 2.5)), ritmo,
                                  respuesta=lambda n: 500 if n > 6 else None)
    assert 150 not in esperas and stats["descansos"] == 0
    assert stats["con_descripcion"] == 0 and sesion.n == 10  # 6 páginas + 4 fallos; sin fichas, como antes


@pytest.mark.parametrize("opciones", [{"activo": True, "descanso": None}, {"activo": True, "pausa": [1]},
                                      {"activo": True, "espera_429": "rápido"}])
def test_un_valor_mal_escrito_no_tumba_la_bodega_y_deja_el_ritmo_de_siempre(opciones, capsys):
    ritmo = Ritmo(opciones)
    assert not ritmo.nuevo and "linkedin:ritmo" in capsys.readouterr().err
    assert ritmo.cliente((1.0, 2.5)).espera_429 == (45, 75)


def test_la_relectura_cuenta_y_descansa_en_su_propia_fase(reloj):
    ahora, esperas = reloj
    ritmo = Ritmo(dict(NUEVO, devolver_desde=1000))
    cliente = ritmo.cliente((1.0, 2.5))
    cliente.sesion = _Sesion(ahora, lambda n: 429 if n <= 8 else None)
    previas = [{"titulo": "QA", "empresa": "Acme", "enlace": f"https://www.linkedin.com/jobs/view/{n}",
                "fecha_publicacion": "2026-11-29", "_descripcion": ""} for n in range(10)]
    _, stats = linkedin_publico.completar_descripciones(cliente, previas, 10, hoy="2026-11-30", reloj=lambda: ahora[0],
                                                        ritmo=ritmo)
    assert stats["descansos"] == 1 and esperas.count(150) == 1 and stats["bloqueos_429"] == 8
    assert stats["con_descripcion"] == 6 and stats["segundos"] > 150
    total = linkedin_publico.con_relectura({"relectura": stats, "bloqueos_duros": 0}, cliente)
    assert (total["peticiones"], total["bloqueos_429"], total["descansos"]) == (14, 8, 1)


@pytest.mark.parametrize("respuesta, duro", [
    (_R(999), True),
    (_R(200, "<html>Sign in</html>", "https://www.linkedin.com/authwall?trk=x"), True),
    (_R(200, "", "https://www.linkedin.com/uas/login?session_redirect=x"), True),
    (_R(200, "<form>Please complete this security verification (captcha)</form>"), True),
    (_R(200, FICHA + "<script>recaptcha</script>"), False),   # una ficha de verdad no es un captcha
    (_R(200, _tarjetas(1)), False),
    (_R(200, ""), False),                                      # fin de los resultados
    (_R(429), False),                                          # un freno pasajero, no un bloqueo duro
    (_R(429, "<p>captcha</p>"), False),                        # el cuerpo de un 429 tampoco
    (_R(200, "", "https://example.com/login"), False),         # otro sitio
    (None, False),
])
def test_que_es_un_bloqueo_duro(respuesta, duro):
    assert linkedin_publico.bloqueo_duro(respuesta) is duro


def test_config_trae_la_prueba_encendida_y_se_devuelve_con_un_valor():
    cfg = yaml.safe_load((RAIZ / "datos" / "config.yaml").read_text(encoding="utf-8"))["linkedin_ritmo"]
    assert cfg == NUEVO
    assert "activo: false" in (RAIZ / "docs" / "SI_ALGO_FALLA.md").read_text(encoding="utf-8")


def test_bodega_y_refuerzo_comparten_un_ritmo_por_corrida():
    """El refuerzo recibe el ritmo de la Bodega (si se devolvió, sigue devuelto) y la salud final lo anota."""
    bodega = (RAIZ / "buscador" / "bodega.py").read_text(encoding="utf-8")
    assert bodega.count("ritmo=ritmo_linkedin") == 3 and 'salud["LinkedIn"].update(ritmo_linkedin.resumen())' in bodega


def test_el_reporte_publico_conserva_las_cifras_y_el_motivo():
    stats = {"busquedas": 160, "peticiones": 300, "bloqueos_429": 90, "bloqueos_duros": 1, "descansos": 1,
             "segundos_busqueda": 975.0, "segundos_fichas": 975.0, "segundos_relectura": 1050.0, "ritmo_nuevo": True,
             "ritmo_devuelto": True, "ritmo_motivo": linkedin_publico.DEVUELTO_DURO,
             "relectura": {"peticiones": 40, "bloqueos_429": 9, "bloqueos_duros": 0, "descansos": 0, "segundos": 1050.0}}
    assert estado_privado.fuente_publica(stats) == stats


def test_el_vigia_avisa_solo_con_un_bloqueo_duro():
    """P-24.2: una devolución suelta (solo por 429) ya no avisa; un bloqueo duro sí."""
    salud = {"modo": "diario", "ejecucion_id": "1",
             "fuentes": {"LinkedIn": {"avisos": 300, "ritmo_devuelto": True, "bloqueos_duros": 1}}}
    avisos = vigia.de_ritmo_linkedin(salud)
    assert [a.codigo for a in avisos] == ["linkedin_ritmo"] and not avisos[0].urgente
    linea = vigia.linea(avisos[0])
    assert linea.endswith("Qué hacer: docs/SI_ALGO_FALLA.md#linkedin-ritmo") and "activo: false" not in linea
    assert vigia.texto_seguro([linea]) == [linea]
    solo_429 = {"avisos": 250, "ritmo_devuelto": True, "bloqueos_duros": 0, "ritmo_motivo": "muchos 429"}
    assert vigia.de_ritmo_linkedin({**salud, "fuentes": {"LinkedIn": solo_429}}) == []
    assert vigia.de_ritmo_linkedin({**salud, "fuentes": {"LinkedIn": {"ritmo_devuelto": False}}}) == []
    assert vigia.de_ritmo_linkedin({**salud, "modo": "incremental"}) == []
    assert vigia.de_ritmo_linkedin(None) == []


# ── P-24.2: LinkedIn avisa si trae menos de ~400 varias búsquedas completas seguidas ─────────────────────────────────
def _salud_li(i, avisos):
    return {"modo": "diario", "ejecucion_id": str(i), "fecha": f"2026-12-{i:02d}",
            "fuentes": {"LinkedIn": {"avisos": avisos, "bloqueos_duros": 0}}}


def test_umbral_de_linkedin_en_config(tmp_path):
    assert vigia.umbral_linkedin() == (400, 3)
    mal = tmp_path / "config.yaml"
    mal.write_text("vigia_linkedin: {minimo: muchos}", encoding="utf-8")
    assert vigia.umbral_linkedin(mal) == (400, 3)
    assert vigia.umbral_linkedin(tmp_path / "no_existe.yaml") == (400, 3)


def test_linkedin_bajo_avisa_a_las_tres_seguidas_y_se_va_al_subir():
    bajos = 0
    for i, cuantos in enumerate((350, 250, 380), start=1):
        avisos, bajos = vigia.de_linkedin_bajo(_salud_li(i, cuantos), bajos, True, 400, 3)
    assert bajos == 3 and [(a.codigo, a.valores) for a in avisos] == [("linkedin_bajo", {"n": 400, "dias": 3})]
    linea = vigia.linea(avisos[0])
    assert linea.startswith("AVISO: LinkedIn trajo menos de 400 vacantes en cada una de las últimas 3 búsquedas.")
    assert linea.endswith("#linkedin-ritmo") and vigia.texto_seguro([linea]) == [linea]
    assert vigia.de_linkedin_bajo(_salud_li(4, 300), bajos, False, 400, 3)[1] == 3   # la misma búsqueda no suma
    assert vigia.de_linkedin_bajo(_salud_li(4, 1000), bajos, True, 400, 3) == ([], 0)
    assert vigia.de_linkedin_bajo({**_salud_li(4, 100), "modo": "incremental"}, 2, True, 400, 3) == ([], 2)
    assert vigia.de_linkedin_bajo(_salud_li(4, 100), 1, True, 400, 3)[0] == []          # solo 2 seguidas


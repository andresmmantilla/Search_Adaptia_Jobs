"""P-21.2: todo post asignado a una persona sale en su WhatsApp.
(a) El mensaje deja hasta lo que `ejecutor._posts` completa con posts (min(meta, `POSTS_HASTA`)), no solo hasta 5.
(b) La lectura de un post vale para compartir mientras `_posts` lo puede asignar (antes 24 h, con una ventana de 2 días)."""
from datetime import date, datetime, timedelta, timezone

from buscador import vacante
from panel import afinidad, borradores, servicio
from panel.afinidad import enlace_utilizable
from panel.repositorio import hoy
from pruebas.panel.test_borradores import _v, repo  # noqa: F401 (fixture)

PERFIL = "https://www.linkedin.com/in/reclutadora-ejemplo"


def _post(n):
    return {**_v(n), "id": f"p{n:02}", "titulo": f"Post {n}", "empresa": "Misma empresa", "tipo": "post",
            "enlace": f"https://www.linkedin.com/posts/r_hiring-activity-73912345678901234{n:02}",
            "contacto": {"perfil": PERFIL}}


def _persona_meta_10():
    """3 vacantes formales + 7 posts asignados: lo que deja `_posts` a una persona con meta 10."""
    return [_v(1), _v(2), _v(3)] + [_post(n) for n in range(1, 8)]


# ── (a) El mensaje deja todos los posts asignados ───────────────────────────────────────────────────────────────

def test_con_posts_deja_todos_los_posts_que_se_asignan():
    assert afinidad.tope_posts(10) == 10 and afinidad.tope_posts(afinidad.POSTS_HASTA) == afinidad.POSTS_HASTA
    lista = borradores.con_posts(_persona_meta_10())
    assert [v["id"] for v in lista] == ["v01", "v02", "v03"] + [f"p{n:02}" for n in range(1, 8)]  # antes: 2 posts
    # Nunca pasa de lo que el operador eligió al copiar.
    assert [v["id"] for v in borradores.con_posts(_persona_meta_10(), maximo=4)] == ["v01", "v02", "v03", "p01"]


def test_borrador_diario_lleva_los_siete_posts(repo):  # noqa: F811
    r = repo({hoy(): _persona_meta_10()})
    borradores.generar(r)
    b = r.borradores(fecha=hoy())[0]
    assert len(b["vacantes"]) == 10 and sum(x.startswith("p") for x in b["vacantes"]) == 7
    assert b["texto"].count("📣 Post ·") == 7 and "Tengo" not in b["texto"]  # los posts no cuentan los 2 por empresa


def test_copiar_whatsapp_lleva_los_siete_posts():
    r = {"ejecucion": {"fecha": hoy()}, "clientes": [], "vacantes": _persona_meta_10()}
    salida = servicio.whatsapp(None, "c1", resultados=r, contactos=[])
    assert salida["vacantes"] == 10 and salida["texto"].count("📣 Post ·") == 7 and salida["sobran"] == 0
    tres = servicio.whatsapp(None, "c1", resultados=r, contactos=[], cuantas=3)
    assert tres["vacantes"] == 3 and tres["sobran"] == 7


# ── (b) La lectura del post vale mientras `_posts` lo puede asignar ─────────────────────────────────────────────

def _fila_post(capturada):
    post = vacante.crear_post("Product Designer", "Rappi",
                              "https://www.linkedin.com/posts/r_hiring-activity-7391234567890123456",
                              "Colombia", "Buscamos Product Designer remoto. Escríbeme por DM.", hoy(), True,
                              {"perfil": PERFIL}, hoy(), capturada=capturada.isoformat())
    assert post and post["tipo"] == "post"
    return {"catalogo_vacantes": {"status": "active", "datos": post}}


def _fila_ficha(comprobada):
    url = "https://www.linkedin.com/jobs/view/4100000001"
    return {"catalogo_vacantes": {"status": "active", "datos": {"enlace": url, "verificacion": {"enlaces": [
        {"url": url, "estado": "verificada", "comprobada_en": comprobada.isoformat()}]}}}}


def test_post_de_ayer_sigue_listo_para_compartir_y_la_ficha_no_cambia():
    ahora = datetime.now(timezone.utc)
    ayer = ahora - timedelta(hours=30)
    assert enlace_utilizable(_fila_post(ayer), ahora)  # antes: «por confirmar» y fuera del WhatsApp
    assert not enlace_utilizable(_fila_ficha(ayer), ahora)  # una ficha sigue con 24 h (contrato v31)
    assert enlace_utilizable(_fila_ficha(ahora - timedelta(hours=20)), ahora)
    assert not enlace_utilizable(_fila_post(ahora - timedelta(hours=afinidad.HORAS_COMPARTIR_POST + 1)), ahora)


def test_todo_post_que_posts_puede_asignar_sigue_vigente_hasta_el_final_del_dia():
    """El post más viejo que `_posts` toma el día `fecha` (visto a las 00:00 UTC de hace DIAS_POSTS días, leído hasta 2 h
    antes de subirlo) sigue «lista» al terminar ese día en Bogotá (UTC−5)."""
    fecha = date(2026, 12, 1)
    mas_viejo = datetime.combine(fecha - timedelta(days=afinidad.DIAS_POSTS), datetime.min.time(), timezone.utc)
    fin_del_dia_bogota = datetime.combine(fecha + timedelta(days=1), datetime.min.time(), timezone.utc) + timedelta(hours=5)
    assert enlace_utilizable(_fila_post(mas_viejo - timedelta(hours=2)), fin_del_dia_bogota)

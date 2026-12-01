"""Un fallo real debe identificarse sin divulgar el mensaje privado del servidor."""
from types import SimpleNamespace

import pytest

from buscador import supabase


@pytest.mark.parametrize("codigo,clase", [("57014","tiempo_consulta"),("42501","permisos"),("PGRST202","funcion_no_disponible")])
def test_error_rpc_se_clasifica_sin_exponer_detalles(monkeypatch,codigo,clase):
    monkeypatch.setattr(supabase,"credenciales",lambda: ("https://prueba.supabase.co","credencial-ficticia"))
    sesion=SimpleNamespace(post=lambda *a,**kw: SimpleNamespace(status_code=500,json=lambda:
        {"code":codigo,"message":"detalle privado de la base que no debe publicarse"}))
    resultado=supabase.reconciliar_ofertas(sesion, pausa=0)
    assert codigo in resultado["errores"][0] and clase in resultado["errores"][0]
    assert "detalle privado" not in str(resultado)


def _sesion(respuestas, llamadas):
    def post(*a, json=None, **kw):
        llamadas.append(json)
        codigo = respuestas[min(len(llamadas), len(respuestas)) - 1]
        if codigo is None:
            return SimpleNamespace(status_code=200, json=lambda: {"archivadas": 0, "filas_unicas": 3, "sin_identificar": 0})
        return SimpleNamespace(status_code=500, json=lambda: {"code": codigo, "message": "detalle privado"})
    return SimpleNamespace(post=post)


def test_tiempo_agotado_repite_el_tramo_con_la_mitad_y_queda_registrado(monkeypatch):
    monkeypatch.setattr(supabase, "credenciales", lambda: ("https://prueba.supabase.co", "credencial-ficticia"))
    llamadas = []
    r = supabase.reconciliar_ofertas(_sesion(["57014", None], llamadas), pausa=0)
    # Primer lote cortado y repetido desde el mismo punto con la mitad; el lote de ofertas empieza con su tamaño normal.
    assert len(llamadas) == 3 and not r.get("errores") and r["reintento_por_tiempo"] and r["filas_unicas"] == 3
    assert llamadas == [{"desde": "", "limite": 5000}, {"desde": "", "limite": 2500}, {"desde": 0, "limite": 500}]
    assert r["reintentos_por_tiempo"] == 1 and r["lotes"] == 2


def test_57014_persistente_agota_los_reintentos_y_sigue_siendo_averia(monkeypatch):
    """1 dic (Bodega 46581120502): dos 57014 seguidos ya no tumban la reconciliación, pero si Supabase sigue
    cortando, el error queda visible (AVERÍA) tras REINTENTOS_POR_TIEMPO, sin insistir más ni bajar del mínimo."""
    monkeypatch.setattr(supabase, "credenciales", lambda: ("https://prueba.supabase.co", "credencial-ficticia"))
    pausas = []
    monkeypatch.setattr("time.sleep", pausas.append)
    llamadas = []
    r = supabase.reconciliar_ofertas(_sesion(["57014"], llamadas), pausa=20)
    assert len(llamadas) == 1 + supabase.REINTENTOS_POR_TIEMPO and r["reintento_por_tiempo"]
    assert len(r["errores"]) == len(llamadas) and all("tiempo_consulta" in e for e in r["errores"])
    assert [c["limite"] for c in llamadas] == [5000, 2500, 1250, 625, 500] and {c["desde"] for c in llamadas} == {""}
    assert pausas == [20, 40, 60, 80]


def _sesion_cortes(cortes, llamadas):
    """SQL 021 ficticio con 1.200 ofertas: corta por tiempo (57014) las llamadas cuyo número está en `cortes`."""
    def post(url, json=None, **kw):
        funcion = url.rsplit("/", 1)[1]
        llamadas.append((funcion, dict(json)))
        if len(llamadas) in cortes:
            return SimpleNamespace(status_code=500, json=lambda: {"code": "57014", "message": "detalle privado"})
        if funcion == "reconciliar_referencias_lote":
            return SimpleNamespace(status_code=200, json=lambda: {"revisadas": 3, "siguiente": None})
        fin = min(json["desde"] + json["limite"], 1200)
        datos = {"archivadas": 1, "siguiente": fin if fin - json["desde"] == json["limite"] else None,
                 "filas_unicas": 1200, "sin_identificar": 0}
        return SimpleNamespace(status_code=200, json=lambda: datos)
    return SimpleNamespace(post=post)


def test_tras_un_corte_sigue_con_lotes_mas_chicos_sin_saltar_ofertas(monkeypatch):
    monkeypatch.setattr(supabase, "credenciales", lambda: ("https://prueba.supabase.co", "credencial-ficticia"))
    llamadas = []
    # Las dos primeras llamadas de ofertas se cortan (como en la Bodega del 1 dic); la tercera, con 125, pasa.
    r = supabase.reconciliar_ofertas(_sesion_cortes({2, 3}, llamadas), pausa=0)
    ofertas = [c[1] for c in llamadas if c[0] == "reconciliar_ofertas_lote"]
    assert ofertas[:3] == [{"desde": 0, "limite": 500}, {"desde": 0, "limite": 250}, {"desde": 0, "limite": 125}]
    # Sin huecos: cada tramo confirmado empieza donde terminó el anterior, hasta cubrir las 1.200.
    hechos = ofertas[2:]
    assert all(b["desde"] == a["desde"] + a["limite"] for a, b in zip(hechos, hechos[1:]))
    assert hechos[-1]["desde"] + hechos[-1]["limite"] >= 1200
    assert not r.get("errores") and r["reintentos_por_tiempo"] == 2 and r["lote_final"] == 125
    assert r["archivadas"] == len(hechos) and r["lotes"] == 1 + len(hechos)


@pytest.mark.parametrize("codigo", ["42501", "P0001"])
def test_otros_errores_no_se_reintentan(monkeypatch, codigo):
    monkeypatch.setattr(supabase, "credenciales", lambda: ("https://prueba.supabase.co", "credencial-ficticia"))
    llamadas = []
    r = supabase.reconciliar_ofertas(_sesion([codigo, None], llamadas), pausa=0)
    assert len(llamadas) == 1 and r["errores"] and "reintento_por_tiempo" not in r


def _sesion_lotes(paginas, llamadas):
    """Supabase ficticio con SQL 021: cada función devuelve sus páginas en orden."""
    def post(url, json=None, **kw):
        funcion = url.rsplit("/", 1)[1]
        llamadas.append((funcion, json))
        datos = paginas[funcion].pop(0)
        return SimpleNamespace(status_code=200 if "code" not in datos else 404, json=lambda: datos)
    return SimpleNamespace(post=post)


def test_reconciliacion_recorre_todos_los_lotes_y_suma_lo_archivado(monkeypatch):
    monkeypatch.setattr(supabase, "credenciales", lambda: ("https://prueba.supabase.co", "credencial-ficticia"))
    llamadas = []
    paginas = {"reconciliar_referencias_lote": [{"revisadas": 5000, "siguiente": "ff00"}, {"revisadas": 7, "siguiente": None}],
               "reconciliar_ofertas_lote": [{"archivadas": 2, "siguiente": 500, "filas_unicas": 9, "sin_identificar": 1},
                                            {"archivadas": 1, "siguiente": None, "filas_unicas": 8, "sin_identificar": 1}]}
    r = supabase.reconciliar_ofertas(_sesion_lotes(paginas, llamadas), pausa=0)
    assert r == {"archivadas": 3, "filas_unicas": 8, "sin_identificar": 1, "lotes": 4}
    assert [c[1]["desde"] for c in llamadas] == ["", "ff00", 0, 500]
    assert all(c[1]["limite"] <= 5000 for c in llamadas)


def test_sin_sql_021_usa_la_funcion_de_una_llamada(monkeypatch):
    monkeypatch.setattr(supabase, "credenciales", lambda: ("https://prueba.supabase.co", "credencial-ficticia"))
    llamadas = []
    paginas = {"reconciliar_referencias_lote": [{"code": "PGRST202", "message": "no existe"}],
               "reconciliar_ofertas": [{"archivadas": 0, "filas_unicas": 3, "sin_identificar": 0}]}
    r = supabase.reconciliar_ofertas(_sesion_lotes(paginas, llamadas), pausa=0)
    assert [c[0] for c in llamadas] == ["reconciliar_referencias_lote", "reconciliar_ofertas"]
    assert r == {"archivadas": 0, "filas_unicas": 3, "sin_identificar": 0}

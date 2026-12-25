"""P-24.9: la captura horaria de medianoche ya no reparte.

Causa (comprobada aquí): la captura horaria siempre registra por persona (`ejecutor.registrar`) y, además del lote del
día, completa a quien va bajo su meta con la reutilización de días anteriores, el rescate y los posts. Pasada la
medianoche el día nuevo aún no tiene lote ni asignaciones, así que todos «van cortos» y la captura de ~00:30 los
llenaba con vacantes de días anteriores (96, 94 y 100 los días 22 a 24 dic); la Bodega de las 6:30 encontraba las
metas casi llenas. No era la «configuración cambiada» (contrato v43): sin lote del día `revision_del_lote` es None y
la captura no arma lote. Ahora, antes de `HORA_CAPTURA_SIN_LOTE` (Bogotá), una captura sin lote del día no asigna nada;
desde esa hora, si la Bodega no corrió, la captura completa como siempre."""
from datetime import date, timedelta

import pytest

from panel import ejecutor
from panel.repositorio import configuracion_demo, hoy
from pruebas.panel.test_historial_lote_12_4 import Proyectado, _vacante


@pytest.fixture
def cfg():
    c = configuracion_demo()
    for p in c["perfiles"][2:]:
        p["activo"] = False
    for p in c["perfiles"][:2]:
        p.update(vive_en="US", modalidades=["remoto", "hibrido", "presencial"], ciudades=["Chicago"],
                 idiomas=["es", "en"], ingles_maximo="native", ubicaciones=[], meta_diaria=6)
    return c


class Supabase(Proyectado):
    """Lo de las pasadas queda en `panel_asignaciones` (lo recibido) y `asignadas_de` (lo de hoy), como en Supabase."""

    def __init__(self, tablas):
        super().__init__(tablas)
        self.version, self.lote_hoy = None, []

    def operativa(self, fecha):
        return self.version

    def ejecuciones(self):
        return [self.ejecucion] if self.ejecucion else []

    def pedir(self, metodo, ruta, **op):
        if metodo == "POST" and ruta == "panel_asignaciones":
            nuevas = [f for f in op["json"] if (f["perfil_id"], f["vacante_id"]) not in
                      {(a["perfil_id"], a["vacante_id"]) for a in self.asignadas}]
            self.tablas.setdefault("panel_asignaciones", []).extend(
                {"id": f"a{len(self.asignadas) + n:05d}", **f} for n, f in enumerate(nuevas))
            self.asignadas.extend(nuevas)
            return []
        return super().pedir(metodo, ruta, **op)

    def asignadas_de(self, ejecucion_id):
        salida = {}
        for a in self.asignadas:
            if a["ejecucion_id"] == ejecucion_id:
                salida.setdefault(a["perfil_id"], set()).add(a["vacante_id"])
        return salida


def _dias_anteriores(n=40):
    """Lotes de días anteriores (otros clientes): lo que la reutilización toma para completar."""
    ayer = (date.fromisoformat(hoy()) - timedelta(days=1)).isoformat()
    return [{"vacante_id": v["id"], "delivery_date": ayer, "role_id": "cargo:otro", "match_grade": "exact",
             "selected_at": "2026-11-01T00:00:00+00:00", "snapshot": v}
            for v in (_vacante(9000 + i) for i in range(n))]


def _lote_de_hoy(cfg, n=8):
    cargo = cfg["cargos"][0]["id"]
    return [{"vacante_id": v["id"], "delivery_date": hoy(), "role_id": "cargo:" + cargo, "match_grade": "exact",
             "snapshot": v} for v in (_vacante(100 + i) for i in range(n))]


def _captura(monkeypatch, tmp_path, repo, cfg, hora):
    """Una captura horaria por `ejecutor.correr` (la búsqueda en sí no corre: sin red ni fuentes)."""
    repo.version = {"revision": 1, "configuracion": cfg}
    monkeypatch.setattr(ejecutor, "hora_bogota", lambda: hora)
    monkeypatch.setattr(ejecutor.bodega, "correr", lambda salida, modo="diario", hoy=None, **k: {"modo": modo})
    ejecutor.correr(str(tmp_path), modo="incremental", repo=repo)


def _por_perfil(repo):
    conteo = {}
    for a in repo.asignadas:
        conteo.setdefault(a["perfil_id"], []).append(a["vacante_id"])
    return conteo


def test_la_configuracion_cambiada_no_es_la_causa(cfg, monkeypatch, tmp_path):
    """Hipótesis descartada: a medianoche la captura no cree que la configuración cambió (no arma lote)."""
    vistos, armar = [], []
    repo = Supabase({"entregas_diarias": _dias_anteriores()})
    monkeypatch.setattr(ejecutor, "registrar", lambda *a, **k: vistos.append((k["revision_lote"], k["esperar_lote"])))
    _captura(monkeypatch, tmp_path, repo, cfg, hora=0)
    assert vistos == [(None, True)]
    # Lo que ve la búsqueda (dentro de `activar`): la pasada no arma lote.
    monkeypatch.setattr(ejecutor.bodega, "correr", lambda salida, modo="diario", hoy=None, **k: armar.append(
        bool((ejecutor.bodega._config_operativa or {}).get("completar_lote"))) or {"modo": modo})
    ejecutor.correr(str(tmp_path), modo="incremental", repo=repo)
    assert armar == [False]


def test_configuracion_cambiada_de_madrugada_sigue_armando_lote(cfg, monkeypatch, tmp_path):
    """Contrato v43 intacto: con la configuración confirmada después del lote, la captura arma lote y reparte."""
    vistos = []
    repo = Supabase({"entregas_diarias": []})
    repo.ejecucion = {"id": "e1", "fecha": hoy(), "revision": 1, "estado": "parcial", "resumen": {"revision_del_lote": 0}}
    monkeypatch.setattr(ejecutor, "registrar", lambda *a, **k: vistos.append((k["revision_lote"], k["esperar_lote"])))
    _captura(monkeypatch, tmp_path, repo, cfg, hora=2)
    assert vistos == [(1, False)]


def test_bodega_con_lote_vacio_no_se_marca_como_espera(cfg, monkeypatch, tmp_path):
    """Si la Bodega ya corrió (aunque su lote saliera vacío y repartiera con reutilización), la captura no la espera."""
    repo = Supabase({"entregas_diarias": _dias_anteriores()})
    ejecutor.registrar(repo, {"revision": 1, "configuracion": cfg}, hoy(), revision_lote=1)
    antes = _por_perfil(repo)
    _captura(monkeypatch, tmp_path, repo, cfg, hora=7)
    assert _por_perfil(repo) == antes and "espera_lote" not in repo.ejecucion["resumen"]


def test_medianoche_sin_lote_del_dia_no_asigna_nada(cfg, monkeypatch, tmp_path):
    repo = Supabase({"entregas_diarias": _dias_anteriores()})
    _captura(monkeypatch, tmp_path, repo, cfg, hora=0)
    assert repo.asignadas == []  # antes: 12 (6 por persona) reutilizadas de días anteriores
    resumen = repo.ejecucion["resumen"]
    assert resumen["asignaciones"] == resumen["reutilizadas"] == resumen["rescatadas"] == resumen["posts"] == 0
    assert resumen["espera_lote"] is True and resumen["revision_del_lote"] is None
    assert repo.ejecucion["estado"] == "parcial"  # no queda «en curso»: «Aplicar hoy» no se bloquea


def test_despues_la_bodega_reparte_su_lote_completo(cfg, monkeypatch, tmp_path):
    repo = Supabase({"entregas_diarias": _dias_anteriores()})
    _captura(monkeypatch, tmp_path, repo, cfg, hora=1)
    repo.tablas["entregas_diarias"] += _lote_de_hoy(cfg)
    ejecutor.registrar(repo, repo.version, hoy(), revision_lote=1)  # la Bodega de las 6:30
    lote = {r["vacante_id"] for r in _lote_de_hoy(cfg)}
    for perfil, vacantes in _por_perfil(repo).items():
        assert len(vacantes) == 6 and set(vacantes) <= lote  # su meta, toda del lote del día


def test_sin_bodega_la_captura_siguiente_completa_sin_pasar_la_meta_ni_repetir(cfg, monkeypatch, tmp_path):
    repo = Supabase({"entregas_diarias": _dias_anteriores()})
    for hora in (0, 3, 6):
        _captura(monkeypatch, tmp_path, repo, cfg, hora=hora)
    assert repo.asignadas == []
    _captura(monkeypatch, tmp_path, repo, cfg, hora=ejecutor.HORA_CAPTURA_SIN_LOTE)  # la Bodega no corrió
    primera = _por_perfil(repo)
    assert len(primera) == 2 and all(len(v) == 6 for v in primera.values())
    assert "espera_lote" not in repo.ejecucion["resumen"]
    _captura(monkeypatch, tmp_path, repo, cfg, hora=ejecutor.HORA_CAPTURA_SIN_LOTE + 1)
    assert _por_perfil(repo) == primera  # nadie supera su meta ni recibe repetidas


def test_con_lote_del_dia_la_captura_de_madrugada_lo_registra(cfg, monkeypatch, tmp_path):
    """Si la Bodega dejó el lote pero no llegó a repartirlo, la captura lo registra y completa como siempre."""
    repo = Supabase({"entregas_diarias": _dias_anteriores() + _lote_de_hoy(cfg, n=3)})
    _captura(monkeypatch, tmp_path, repo, cfg, hora=2)
    conteo = _por_perfil(repo)
    assert all(len(v) == 6 for v in conteo.values()) and "espera_lote" not in repo.ejecucion["resumen"]


def test_registrar_sin_esperar_lote_sigue_igual(cfg):
    """La Bodega, «Buscar ahora» y el panel llaman a `registrar` sin `esperar_lote`: completan como siempre."""
    repo = Supabase({"entregas_diarias": _dias_anteriores()})
    ejecutor.registrar(repo, {"revision": 1, "configuracion": cfg}, hoy())
    assert all(len(v) == 6 for v in _por_perfil(repo).values()) and len(_por_perfil(repo)) == 2

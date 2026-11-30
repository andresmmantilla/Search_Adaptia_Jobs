"""P-21.16 (30 nov): «meta cumplida» del registro de entregas es POR CARGO. Si un cargo cumple en total pero una
PERSONA de ese cargo sigue bajo su meta, la segunda pasada debe correr igual (enfocada en ella). El Reloj ya no se frena
por la marca del cargo y bodega.yml decide por persona (`panel.ejecutor --faltan-hoy`): si nadie va bajo o no se sabe,
no busca. La primera, el reintento y lo pedido a mano no cambian."""
import json
from datetime import datetime, timezone

import pytest

from buscador import arranque
from pruebas.test_segunda_enfocada import BASH, OCHO_35, SEGUNDA_SI, _corrida, _decidir, _salidas

CUMPLIDA = {"meta_cumplida": True, "registro_confirmado": True, "pendientes_supabase": 0, "pasadas": 1}
CORTA = dict(CUMPLIDA, meta_cumplida=False)
POR_PERSONA = [*SEGUNDA_SI, "cargos_cumplidos=true"]  # todos los cargos cumplieron


@pytest.mark.parametrize("dia, esperado", [
    (CUMPLIDA, "true"), (CORTA, "false"),
    (dict(CUMPLIDA, pendientes_supabase=2), "false"), (dict(CUMPLIDA, registro_confirmado=False), "false"),
])
def test_cargos_cumplidos_solo_si_todos_cumplieron_y_quedo_confirmada(tmp_path, capsys, dia, esperado):
    (tmp_path / "metricas_entrega.json").write_text(json.dumps({"2026-11-27": dia}), encoding="utf-8")
    arranque.main(["--trabajo", str(tmp_path), "--horario", "", "--pasada", "segunda", "--enfoque", ""], ahora=OCHO_35)
    assert _salidas(capsys.readouterr().out)["cargos_cumplidos"] == esperado


def test_el_reloj_pide_la_segunda_aunque_los_cargos_cumplan():
    primera = _corrida(120, evento="schedule", numero=10)
    lanzar, motivo = arranque.toca_segunda(CUMPLIDA, [primera], "main", OCHO_35, [_corrida(70)])
    assert lanzar and "por persona" in motivo
    # …pero una sola vez: si la Bodega pedida no buscó (nadie bajo), cuenta como intento y no se repite.
    pedida = _corrida(5, numero=11)
    assert arranque.toca_segunda(CUMPLIDA, [primera, pedida], "main", OCHO_35, [_corrida(70)])[0] is False
    # Las reglas de siempre siguen: ni dos pasadas hechas ni fuera de la ventana.
    assert arranque.toca_segunda(dict(CUMPLIDA, pasadas=2), [primera], "main", OCHO_35, [])[0] is False
    tarde = datetime(2026, 11, 27, 17, 5, tzinfo=timezone.utc)
    assert arranque.toca_segunda(CUMPLIDA, [primera], "main", tarde, [])[0] is False


@pytest.mark.parametrize("horario, pasada", [("30 13 * * *", ""), ("30 14 * * *", ""), ("", "segunda")])
def test_bodega_deja_correr_la_segunda_por_persona(tmp_path, capsys, horario, pasada):
    (tmp_path / "metricas_entrega.json").write_text(json.dumps({"2026-11-27": CUMPLIDA}), encoding="utf-8")
    arranque.main(["--trabajo", str(tmp_path), "--horario", horario, "--pasada", pasada, "--enfoque", ""],
                  ahora=OCHO_35)
    assert _salidas(capsys.readouterr().out) == {"ejecutar": "true", "enfoque": "faltantes",
                                                 "consultar_meta": "true", "cargos_cumplidos": "true"}


def test_sin_enfoque_un_bodega_anterior_decide_por_cargo_como_antes(tmp_path, capsys):
    (tmp_path / "metricas_entrega.json").write_text(json.dumps({"2026-11-27": CUMPLIDA}), encoding="utf-8")
    arranque.main(["--trabajo", str(tmp_path), "--horario", "", "--pasada", "segunda"], ahora=OCHO_35)
    assert capsys.readouterr().out == "ejecutar=false\n"
    assert arranque.hace_falta_pasada(CUMPLIDA, "30 13 * * *", ahora=OCHO_35) is False
    assert arranque.hace_falta_pasada(CUMPLIDA, "30 13 * * *", ahora=OCHO_35, consulta_por_persona=True) is True


def test_primera_y_reintento_no_cambian(tmp_path, capsys):
    # Con una pasada hecha, la primera (y el reintento, que sigue su regla) no repiten aunque se pregunte por persona.
    assert arranque.hace_falta_pasada(CUMPLIDA, "30 11 * * *", ahora=OCHO_35, consulta_por_persona=True) is False
    assert arranque.hace_falta_pasada(CUMPLIDA, "", "reintento", OCHO_35, consulta_por_persona=True) is False
    (tmp_path / "metricas_entrega.json").write_text(json.dumps({"2026-11-27": CUMPLIDA}), encoding="utf-8")
    arranque.main(["--trabajo", str(tmp_path), "--horario", "", "--pasada", "manual", "--enfoque", "completo"],
                  ahora=OCHO_35)
    assert _salidas(capsys.readouterr().out) == {"ejecutar": "true", "enfoque": "completo",
                                                 "consultar_meta": "false", "cargos_cumplidos": "false"}


@pytest.mark.skipif(not BASH, reason="sin bash")
def test_por_persona_con_alguien_bajo_busca(tmp_path):
    salidas, llamadas = _decidir(tmp_path, POR_PERSONA, "bajo_meta=2")
    assert "--faltan-hoy" in llamadas and salidas["ejecutar"] == "true" and salidas["enfoque"] == "faltantes"


@pytest.mark.skipif(not BASH, reason="sin bash")
@pytest.mark.parametrize("bajo, falla", [("bajo_meta=0", False), ("bajo_meta=?", False), ("", True), ("raro", False)])
def test_por_persona_sin_nadie_bajo_o_sin_saberlo_no_busca(tmp_path, bajo, falla):
    salidas, _ = _decidir(tmp_path, POR_PERSONA, bajo, falla)
    assert salidas["ejecutar"] == "false"


@pytest.mark.skipif(not BASH, reason="sin bash")
@pytest.mark.parametrize("bajo, falla", [("bajo_meta=?", False), ("", True)])
def test_cargo_corto_sin_saberlo_sigue_buscando(tmp_path, bajo, falla):
    # Si algún cargo quedó corto (cargos_cumplidos=false o un arranque sin esa línea), «no se sabe» busca, como siempre.
    for i, decision in enumerate((SEGUNDA_SI, [*SEGUNDA_SI, "cargos_cumplidos=false"])):
        (tmp_path / str(i)).mkdir()
        salidas, _ = _decidir(tmp_path / str(i), decision, bajo, falla)
        assert salidas["ejecutar"] == "true"

"""P-21.33 (T8): la caché de comprobación de enlaces se guarda comprimida y se lee también la de antes (.json)."""
import gzip
import json

from buscador import bodega

CACHE = {"https://empresa.example/1": {"estado": "verificada", "comprobada_en": "2026-11-30T10:00:00Z"}}


def test_sin_cache_arranca_vacia(tmp_path):
    assert bodega.leer_verificacion(tmp_path) == {}


def test_lee_el_json_de_antes_si_aun_no_hay_gz(tmp_path):
    (tmp_path / "verificacion_enlaces.json").write_text(json.dumps(CACHE), encoding="utf-8")
    assert bodega.leer_verificacion(tmp_path) == CACHE


def test_guarda_en_gz_y_quita_el_json_de_antes(tmp_path):
    (tmp_path / "verificacion_enlaces.json").write_text(json.dumps({"vieja": {}}), encoding="utf-8")
    bodega.guardar_verificacion(tmp_path, CACHE)
    assert not (tmp_path / "verificacion_enlaces.json").exists()
    with gzip.open(tmp_path / "verificacion_enlaces.json.gz", "rt", encoding="utf-8") as f:
        assert json.load(f) == CACHE
    assert bodega.leer_verificacion(tmp_path) == CACHE
    assert not list(tmp_path.glob("*.tmp"))


def test_si_estan_los_dos_manda_el_gz(tmp_path):
    bodega.guardar_verificacion(tmp_path, CACHE)
    (tmp_path / "verificacion_enlaces.json").write_text(json.dumps({"vieja": {}}), encoding="utf-8")
    assert bodega.leer_verificacion(tmp_path) == CACHE


def test_ocupa_mucho_menos_que_el_json(tmp_path):
    grande = {f"https://empresa.example/{i}": {"estado": "verificada", "comprobada_en": "2026-11-30T10:00:00Z",
                                               "motivo": "ficha leída hoy"} for i in range(5000)}
    bodega.guardar_verificacion(tmp_path, grande)
    plano = len(json.dumps(grande, ensure_ascii=False, indent=1).encode("utf-8"))
    assert (tmp_path / "verificacion_enlaces.json.gz").stat().st_size * 5 < plano


def test_nadie_lee_ni_escribe_el_json_a_mano():
    """Todo pasa por `leer_verificacion`/`guardar_verificacion` (si no, un lector quedaría con la caché vieja)."""
    from pathlib import Path
    raiz = Path(bodega.__file__).resolve().parent.parent
    for ruta in [*raiz.glob("buscador/**/*.py"), *raiz.glob("panel/**/*.py")]:
        texto = ruta.read_text(encoding="utf-8")
        if ruta.name == "bodega.py":
            texto = texto.replace('VERIFICACION_ANTIGUA = "verificacion_enlaces.json"', "")
        assert '"verificacion_enlaces.json"' not in texto, ruta
        assert "/ \"verificacion_enlaces.json" not in texto, ruta

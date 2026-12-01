"""P-21.41 (R10): «Para que le lleguen más» no propone nombres que el cargo ya tiene en cercanos o excluidos."""
from types import SimpleNamespace

from panel import cobertura


def test_ampliaciones_no_repiten_cercanos_ni_excluidos(monkeypatch):
    monkeypatch.setattr(cobertura, "sugerir", lambda *a, **k: {
        "terminos_es": ["Especialista en Growth", "Marketing de crecimiento"],
        "terminos_base": ["Marketing", "Marketing digital"]})
    monkeypatch.setattr(cobertura, "_del_cargo", lambda base, raw: [])
    raw = {"terminos_exactos": ["Growth Marketing"], "terminos_similares": [],
           "terminos_cercanos": ["Marketing"], "terminos_excluidos": ["Marketing de crecimiento"]}
    salida = cobertura._ampliaciones_del_cargo(SimpleNamespace(nombre="Growth Marketing"), raw, {})
    propuestos = {clave: extra for clave, _accion, extra, _v in salida}
    assert propuestos == {"nombres_es": ["Especialista en Growth"], "oficio_base": ["Marketing digital"]}


def test_ampliaciones_sin_nada_nuevo_no_proponen(monkeypatch):
    monkeypatch.setattr(cobertura, "sugerir", lambda *a, **k: {"terminos_es": ["Growth Marketer"],
                                                                "terminos_base": ["Marketing"]})
    monkeypatch.setattr(cobertura, "_del_cargo", lambda base, raw: [])
    raw = {"terminos_exactos": ["Growth Marketer"], "terminos_similares": [], "terminos_cercanos": ["marketing"]}
    assert cobertura._ampliaciones_del_cargo(SimpleNamespace(nombre="Growth Marketing"), raw, {}) == []

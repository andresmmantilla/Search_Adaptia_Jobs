"""P-21.36 (auditorías E-UX y E-UI, 1 dic): textos del servidor que ve el operador."""
from pathlib import Path

from panel import acciones
from panel.repositorio import CONFLICTO

RAIZ = Path(__file__).resolve().parents[2]


def test_el_boton_recargar_reconoce_el_aviso_de_conflicto():
    # web/src/main.tsx añade «Recargar» a los avisos que traen esta frase: si cambia aquí, debe cambiar allí.
    main = (RAIZ / "web/src/main.tsx").read_text(encoding="utf-8")
    assert CONFLICTO.startswith("Otra persona lo cambió") and 'texto.includes("Otra persona lo cambió")' in main


def test_errores_de_github_sin_jerga_y_con_a_quien_avisar():
    texto = (RAIZ / "panel/acciones.py").read_text(encoding="utf-8")
    for jerga in ("revisa GITHUB_REPOSITORIO", "(GITHUB_ACCIONES_TOKEN):", "revisa que bodega.yml"):
        assert jerga not in texto
    assert "GITHUB" not in acciones.AVISA_LLAVE and "quien administra Adaptia" in acciones.AVISA_LLAVE
    guia = (RAIZ / "docs/SI_ALGO_FALLA.md").read_text(encoding="utf-8")
    assert "### «Buscar ahora» no aparece o da error" in guia  # el apartado que nombra el aviso


def test_textos_viejos_del_servidor():
    for archivo, viejo in (("panel/revision.py", "«Cargos y cupos»"), ("panel/revision.py", "búsqueda de la noche"),
                           ("panel/repositorio.py", "cambió en otra ventana")):
        assert viejo not in (RAIZ / archivo).read_text(encoding="utf-8")

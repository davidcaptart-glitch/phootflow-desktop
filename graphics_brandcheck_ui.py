"""«Comprobar marca» en Graphics (G2): el diseño abierto contra la marca activa con `brand_core.check`.

El diálogo es el común de Graphics, Flow y Vector (`brandcheck_ui`); aquí queda lo de Graphics con sus nombres de
siempre. Solo lee hasta que se pide corregir: «Corregir» arregla las incidencias elegidas que se pueden (colores al
más parecido de la paleta, fuentes a las de la marca: `check.fix`) en **un** paso del historial (Ctrl+Z lo deshace).
Doble clic en una incidencia lleva a su página y elige el elemento.
"""
from __future__ import annotations

import brandcheck_ui as BCK

ICON = BCK.ICON


def brand_for(view) -> dict | None:
    """La marca activa de brand_core (la de Graphics, Flow y BRAND STUDIO) o None."""
    return BCK.brand_for(view.cfg_dir)


def run_check(view, b: dict) -> list[dict]:
    return BCK.GraphicsHost(view).issues(b)


def fix_issues(view, b: dict, issues: list[dict]) -> int:
    """Corrige las incidencias que se pueden, en un solo paso del historial. Devuelve cuántas cambiaron algo."""
    return BCK.GraphicsHost(view).fix(b, issues)


class BrandCheckDialog(BCK.BrandCheckDialog):
    def __init__(self, view, b: dict):
        self.view = view
        super().__init__(view, BCK.GraphicsHost(view), b)


def open_dialog(view) -> BrandCheckDialog | None:
    b = brand_for(view)
    if b is None:
        return BCK.open_dialog(view, BCK.GraphicsHost(view), view.cfg_dir)
    dlg = BrandCheckDialog(view, b)
    dlg.show()
    return dlg

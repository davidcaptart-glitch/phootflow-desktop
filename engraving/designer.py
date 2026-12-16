"""ENGRAVING STUDIO · Designer: la misma VectorView del Shell dentro del espacio, bajo la banda común de los
workspaces (`workspaces.view_kit.BorrowBand`).

No hay editor propio: dibujo, texto (y «Convertir a contornos»), capas, grupos, alinear, distribuir, simetría,
Buscatrazos, importar arrastrando SVG o imágenes… son los de Vector. La banda dice qué pieza es y a qué tamaño
real, y da «Exportar SVG a tamaño real». La capa guía de la pieza (bloqueada) se ve en el lienzo y no se exporta.
"""
from __future__ import annotations

from PySide6.QtCore import Signal

import workspaces.view_kit as VK
from engraving import products as PR


class DesignerPage(VK.BorrowBand):
    """`back` = «Volver al trabajo»; `export_svg` = «Exportar SVG a tamaño real»."""

    export_svg = Signal()

    def __init__(self):
        super().__init__("engraving", "Volver al trabajo")
        self.b_export = self.option(VK.button(
            "  Exportar SVG a tamaño real…", "ghost", "save",
            "SVG con el ancho y el alto en mm, sin la guía de la pieza y con el texto en contornos: para LightBurn "
            "y otros programas de láser"))
        self.b_export.clicked.connect(self.export_svg.emit)

    def attach(self, view, project: dict) -> None:
        super().attach(view)
        self.update_info(project)

    def update_info(self, project: dict) -> None:
        p = project["product"]
        extra = "  ·  con rotativo: la mesa es el cilindro desarrollado" if PR.rotary(p) else ""
        self.set_text(project["name"], f"{p['name']}  ·  {PR.describe(p)}{extra}")

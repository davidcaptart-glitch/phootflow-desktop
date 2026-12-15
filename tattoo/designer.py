"""TATTOO STUDIO · Designer: la misma VectorView del Shell dentro del espacio, con una banda de Tattoo encima.

No hay editor propio. `DesignerPage.attach(vista, diseño, estilo)` coloca la vista prestada por el Shell
(`Shell.borrow_view`) bajo la banda y ajusta lo que Tattoo aporta al editor —ajustes, no herramientas—: el trazo de lo
que se dibuje (grosor en mm del estilo, remate y primer color de la paleta, sin relleno). `detach()` deja el
estilo de dibujo como estaba y suelta la vista para que el Shell la devuelva a su sitio.
"""
from __future__ import annotations

import copy

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QDoubleSpinBox, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget)

import icons as I
import tattoo.model as TM

QSS = """
QFrame#tatBand { background: #0B0F1A; border-bottom: 1px solid #1B2133; }
QLabel#tatBandTitle { font-weight: 600; }
"""


def stroke_style(style: dict) -> dict:
    """El estilo de dibujo que fija un estilo de Tattoo (claves del style de Vector)."""
    t = style["tools"]
    return {"stroke": (t.get("palette") or ["#000000"])[0], "stroke_w": round(t["stroke_mm"] * TM.MM_PX, 4),
            "cap": t["cap"], "join": "round" if t["cap"] == "round" else "miter", "fill": None}


class DesignerPage(QWidget):
    back = Signal()   # «Volver al proyecto»

    def __init__(self):
        super().__init__()
        self.setStyleSheet(QSS)
        self.view = None
        self._saved_style: dict | None = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        band = QFrame()
        band.setObjectName("tatBand")
        h = QHBoxLayout(band)
        h.setContentsMargins(10, 5, 10, 5)
        h.setSpacing(8)
        self.b_back = QPushButton("  Volver al proyecto")
        self.b_back.setObjectName("ghost")
        self.b_back.setIcon(I.icon("undo", 16))
        self.b_back.clicked.connect(self.back.emit)
        h.addWidget(self.b_back)
        self.title = QLabel("")
        self.title.setObjectName("tatBandTitle")
        h.addWidget(self.title)
        self.meta = QLabel("")
        self.meta.setObjectName("muted")
        h.addWidget(self.meta)
        h.addStretch(1)
        h.addWidget(QLabel("Trazo"))
        self.stroke = QDoubleSpinBox(decimals=2, minimum=0.05, maximum=20, singleStep=0.05, suffix=" mm")
        self.stroke.setToolTip("Grosor del trazo de lo que dibujes a partir de ahora (del estilo del diseño)")
        self.stroke.valueChanged.connect(self._set_stroke)
        h.addWidget(self.stroke)
        self.b_stencil = QPushButton("Crear stencil")
        self.b_stencil.setObjectName("ghost")
        self.b_stencil.setEnabled(False)
        self.b_stencil.setToolTip("Todavía no está en esta versión de TATTOO STUDIO")
        h.addWidget(self.b_stencil)
        v.addWidget(band)
        self.slot = QVBoxLayout()
        self.slot.setContentsMargins(0, 0, 0, 0)
        v.addLayout(self.slot, 1)

    def attach(self, view, design: dict, style: dict, project_name: str = "") -> None:
        self.view = view
        self.slot.addWidget(view)
        view.show()
        canvas = getattr(view, "canvas", None)
        if canvas is not None and self._saved_style is None:
            self._saved_style = copy.deepcopy(canvas.current_style)
        self.style = style
        size = design.get("size_mm")
        self.title.setText(design["name"])
        self.meta.setText("  ·  ".join(x for x in (project_name, style["name"],
                                                     f"{size[0]:g} × {size[1]:g} mm" if size else "",
                                                     TM.ZONES.get(design.get("zone", ""), "")) if x))
        lo, hi = style["tools"]["stroke_range_mm"]
        self.stroke.setToolTip(f"Grosor de lo que dibujes. El estilo {style['name']} va de {lo:g} a {hi:g} mm.")
        self.stroke.blockSignals(True)
        self.stroke.setValue(style["tools"]["stroke_mm"])
        self.stroke.blockSignals(False)
        if canvas is not None:
            canvas.current_style.update(stroke_style(style))

    def _set_stroke(self, mm: float) -> None:
        canvas = getattr(self.view, "canvas", None)
        if canvas is not None:
            canvas.current_style["stroke_w"] = round(mm * TM.MM_PX, 4)

    def detach(self):
        """Suelta la vista (la recoge el Shell) y devuelve su estilo de dibujo."""
        view, self.view = self.view, None
        if view is None:
            return None
        canvas = getattr(view, "canvas", None)
        if canvas is not None and self._saved_style is not None:
            canvas.current_style.clear()
            canvas.current_style.update(self._saved_style)
        self._saved_style = None
        self.slot.removeWidget(view)
        view.setParent(None)
        return view

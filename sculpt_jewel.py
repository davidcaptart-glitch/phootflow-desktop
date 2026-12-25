"""SCULPT con una joya delante (lámina 18 de Joyeria4, D-373): qué se puede tocar y qué no. Las gemas llevan candado y el hueco del dedo y las garras, una máscara
que no se quita (`jewelry.relief.floor`). Lo demás es el SCULPT de siempre."""
from __future__ import annotations

import numpy as np
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

import settings_link as SL
import theme as T

tr = SL.tr


#       por joya: lo que se esculpe, lo que no porque manda la medida, y lo que sujeta las piedras
HELD = {"ring": ("Aro, por fuera", "Dentro del aro (la talla)", "Gemas y garras"), "pendant": ("La pieza", "La anilla de la que cuelga", "Gemas y lo que las sujeta"),
        "earrings": ("La pieza", "Lo que entra en la oreja", "Gemas y lo que las sujeta"), "bracelet": ("La pieza, por fuera", "Lo que toca la muñeca", "Gemas y lo que las sujeta")}


class JewelCard(QFrame):
    def __init__(self, v):
        super().__init__()
        self.v = v
        self.setObjectName("scStep")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)
        self.names = []
        for name, how, color in (("Aro, por fuera", "Libre", T.OK), ("Dentro del aro (la talla)", "Bloqueado", T.TEXT_STRONG), ("Gemas y garras", "Bloqueadas", T.TEXT_STRONG)):
            h = QHBoxLayout()
            a, b = QLabel(tr(name)), QLabel(tr(how))
            b.setStyleSheet(f"color: {color}; font-weight: 700;")
            self.names.append(a)
            h.addWidget(a, 1)
            h.addWidget(b)
            lay.addLayout(h)
        t = QLabel(tr("La joya de FORMS no se toca: el relieve se guarda aparte, encima de ella. No se podrá cambiar con medidas."))
        t.setObjectName("muted")
        t.setWordWrap(True)
        lay.addWidget(t)
        self.hide()
        v.docChanged.connect(self.look)

    def look(self) -> None:
        j = self.v.model.doc.get("jewel")
        on = isinstance(j, dict) and any(p["id"] == j.get("part") for p in self.v.model.doc["parts"])
        self.setVisible(on)
        if on:
            what = HELD.get((j.get("ring") or {}).get("kind"), HELD["ring"])
            for a, name in zip(self.names, what):
                a.setText(tr(name))
            self.v.select(j["part"])


def locked(model, pid: str, mask: np.ndarray) -> np.ndarray:
    """Esa máscara, con lo que no se puede tocar de una joya siempre puesto."""
    if not model.doc.get("jewel"):
        return mask
    from jewelry.relief import floor
    low = floor(model.doc, pid, model.mesh(pid)["rest"])
    return mask if low is None else np.maximum(mask, low)

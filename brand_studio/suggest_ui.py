"""Ventana «Propuestas de color» de BRAND STUDIO: enseña lo que propone `brand_core.suggest` y solo cambia la marca
cuando se acepta una (como paleta o añadiendo sus colores), con deshacer en la vista. Kit común, sin estilos propios."""
from __future__ import annotations

import os

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QListWidget, QListWidgetItem, QPushButton,
                               QVBoxLayout)

import workspaces.view_kit as VK
from brand_core import suggest as SG


def strip_icon(colors: list[str], w: int = 120, h: int = 24) -> QIcon:
    pm = QPixmap(w, h)
    pm.fill(Qt.transparent)
    if colors:
        p = QPainter(pm)
        step = w / len(colors)
        for i, c in enumerate(colors):
            p.fillRect(int(i * step), 0, int(step + 1), h, QColor(c))
        p.end()
    return QIcon(pm)


class SuggestDialog(QDialog):
    """`accept_fn(propuesta, "palette"|"colors")` → HEX añadidos (la vista guarda y deja deshacer)."""

    def __init__(self, cfg: str, brand: dict, accept_fn, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Propuestas de color")
        self.resize(720, 520)
        self.cfg, self.b, self.accept_fn = cfg, brand, accept_fn
        self.images: list[str] = []
        v = QVBoxLayout(self)
        v.addWidget(VK.note("Calculadas en tu equipo a partir de la marca (armonías del color principal, neutros, "
                            "colores de los logotipos o de una imagen y variantes que cumplen el contraste). Nada "
                            "cambia hasta que aceptas una; Ctrl+Z lo deshace.", "muted"))
        self.list = QListWidget()
        self.list.setIconSize(QSize(120, 24))
        self.list.currentRowChanged.connect(lambda _r: self._why())
        v.addWidget(self.list, 1)
        self.why = VK.note("", "faint")
        v.addWidget(self.why)
        self.result = VK.note("", "muted")
        v.addWidget(self.result)
        r = QHBoxLayout()
        img = QPushButton("Colores de una imagen…")
        img.clicked.connect(self.add_image)
        r.addWidget(img)
        r.addStretch(1)
        self.b_pal = QPushButton("Añadir como paleta")
        self.b_pal.setObjectName("primary")
        self.b_pal.clicked.connect(lambda: self._accept("palette"))
        self.b_cols = QPushButton("Añadir sus colores a la marca")
        self.b_cols.clicked.connect(lambda: self._accept("colors"))
        close = QPushButton("Cerrar")
        close.clicked.connect(self.reject)
        for w in (self.b_pal, self.b_cols, close):
            r.addWidget(w)
        v.addLayout(r)
        self.refresh()

    def refresh(self) -> None:
        self.props = SG.proposals(self.cfg, self.b, self.images)
        self.list.clear()
        for p in self.props:
            it = QListWidgetItem(strip_icon(p["colors"]), f"{p['name']}  ·  {SG.KINDS.get(p['kind'], '')}")
            it.setToolTip("  ".join(p["colors"]))
            self.list.addItem(it)
        if not self.props:
            self.why.setText("Añade un color o un logotipo a la marca (o elige una imagen) para tener propuestas.")
        else:
            self.list.setCurrentRow(0)
        for w in (self.b_pal, self.b_cols):
            w.setEnabled(bool(self.props))

    def current(self) -> dict | None:
        r = self.list.currentRow()
        return self.props[r] if 0 <= r < len(self.props) else None

    def _why(self) -> None:
        p = self.current()
        self.why.setText(f"{'  '.join(p['colors'])}\n{p['why']}" if p else "")

    def add_image(self, path: str = "") -> None:
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Imagen para sacar colores", os.path.expanduser("~"),
                                                  "Imágenes (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)")
        if path:
            self.images.append(path)
            self.refresh()
            self.list.setCurrentRow(next((i for i, p in enumerate(self.props) if p["kind"] == "image"), 0))

    def _accept(self, mode: str) -> list[str]:
        p = self.current()
        if p is None:
            return []
        added = self.accept_fn(p, mode)
        self.result.setText(("Añadida la paleta «%s»." % p["name"]) if mode == "palette" and added else
                            f"Añadidos {len(added)} colores." if added else
                            "La marca ya tiene esos colores: no ha cambiado nada.")
        return added

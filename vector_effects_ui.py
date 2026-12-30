"""VECTOR: efectos de apariencia en la ventana — acciones rápidas y panel «Efectos» (`EffectsPanel(view)`).

El panel muestra los efectos del primer objeto elegido y los cambios se aplican a todos los elegidos (un arrastre
de un regulador = un paso del historial, `merge`). Los menús y el panel acoplado los pone la sesión de diseño.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QColorDialog, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
                               QListWidget, QListWidgetItem, QMenu, QPushButton, QSlider, QVBoxLayout, QWidget)

import vector_effects as VFX
import vector_model as VM


def _ids(view) -> list[str]:
    c = view.canvas
    return [i for i in c.sel if VM.find(c.doc, i)] if c.doc is not None else []


def add(view, kind: str) -> bool:
    ids = _ids(view)
    if not ids:
        view.canvas.message.emit("Elige uno o más objetos para añadirles un efecto")
        return False
    view.canvas.do(f"Añadir {VFX.TYPES[kind].lower()}", lambda tx: VFX.add(tx, view.canvas.doc, ids, kind))
    return True


def clear(view) -> bool:
    ids = [i for i in _ids(view) if (VM.find(view.canvas.doc, i)[0].get("fx"))]
    if not ids:
        view.canvas.message.emit("Lo elegido no tiene efectos")
        return False
    view.canvas.do("Quitar los efectos", lambda tx: VFX.remove(tx, view.canvas.doc, ids))
    return True


class EffectsPanel(QWidget):
    FIELDS = (("dx", "Desplazamiento X", -500, 500), ("dy", "Desplazamiento Y", -500, 500),
              ("blur", "Desenfoque", 0, 200), ("spread", "Extensión", 0, 200))

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self._busy = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.empty = QLabel("Elige un objeto para ver sus efectos")
        self.empty.setObjectName("muted")
        lay.addWidget(self.empty)
        self.list = QListWidget()
        self.list.setMaximumHeight(130)
        self.list.currentRowChanged.connect(self._show)
        self.list.itemChanged.connect(self._toggled)
        lay.addWidget(self.list)
        row = QHBoxLayout()
        self.b_add = QPushButton("Añadir")
        m = QMenu(self.b_add)
        for k, name in VFX.TYPES.items():
            m.addAction(name, lambda k=k: (add(self.view, k), self.refresh(), self.list.setCurrentRow(
                self.list.count() - 1)))
        self.b_add.setMenu(m)
        self.b_del = QPushButton("Quitar")
        self.b_del.clicked.connect(self._remove)
        self.b_up = QPushButton("▲")
        self.b_up.setToolTip("Subir (se pinta antes)")
        self.b_up.clicked.connect(lambda: self._move(-1))
        self.b_dn = QPushButton("▼")
        self.b_dn.setToolTip("Bajar (se pinta después)")
        self.b_dn.clicked.connect(lambda: self._move(1))
        for b in (self.b_add, self.b_del, self.b_up, self.b_dn):
            row.addWidget(b)
        lay.addLayout(row)
        self.form = QWidget()
        f = QFormLayout(self.form)
        f.setContentsMargins(0, 0, 0, 0)
        self.spins = {}
        for key, label, lo, hi in self.FIELDS:
            s = QDoubleSpinBox()
            s.setRange(lo, hi)
            s.setDecimals(1)
            s.setSuffix(" px")
            s.valueChanged.connect(lambda v, key=key: self._set(key, float(v)))
            self.spins[key] = s
            f.addRow(label, s)
        self.b_color = QPushButton()
        self.b_color.setProperty("ownColors", True)
        self.b_color.clicked.connect(self._pick_color)
        f.addRow("Color", self.b_color)
        self.opacity = QSlider(Qt.Horizontal)
        self.opacity.setRange(0, 100)
        self.opacity.valueChanged.connect(lambda v: self._set("opacity", v / 100.0))
        f.addRow("Opacidad", self.opacity)
        lay.addWidget(self.form)
        lay.addStretch(1)
        c = view.canvas
        c.selectionChanged.connect(self.refresh)
        c.docChanged.connect(self.refresh)
        self.refresh()

    # -------------------------------------------------------------- estado
    def node(self) -> dict | None:
        ids = _ids(self.view)
        return VM.find(self.view.canvas.doc, ids[0])[0] if ids else None

    def refresh(self) -> None:
        if self._busy:
            return
        self._busy = True
        try:
            n = self.node()
            row = self.list.currentRow()
            self.list.clear()
            fx = VFX.effects(n) if n else []
            for e in fx:
                it = QListWidgetItem(VFX.TYPES[e["type"]])
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
                it.setCheckState(Qt.Checked if e["on"] else Qt.Unchecked)
                self.list.addItem(it)
            self.empty.setVisible(n is None)
            self.b_add.setEnabled(n is not None)
            for b in (self.b_del, self.b_up, self.b_dn):
                b.setEnabled(bool(fx))
            if fx:
                self.list.setCurrentRow(min(max(row, 0), len(fx) - 1))
        finally:
            self._busy = False
        self._show(self.list.currentRow())

    def _effect(self) -> dict | None:
        n, i = self.node(), self.list.currentRow()
        fx = VFX.effects(n) if n else []
        return fx[i] if 0 <= i < len(fx) else None

    def _show(self, _row=None) -> None:
        e = self._effect()
        self.form.setVisible(e is not None)
        if e is None:
            return
        self._busy = True
        try:
            for key, s in self.spins.items():
                s.setVisible(key in e)
                lbl = self.form.layout().labelForField(s)
                if lbl is not None:
                    lbl.setVisible(key in e)
                if key in e:
                    s.setValue(float(e[key]))
            has_color = "color" in e
            self.b_color.setVisible(has_color)
            self.opacity.setVisible(has_color)
            for w in (self.b_color, self.opacity):
                lbl = self.form.layout().labelForField(w)
                if lbl is not None:
                    lbl.setVisible(has_color)
            if has_color:
                self.b_color.setText(e["color"])
                self.b_color.setStyleSheet(f"background:{e['color'][:7]};")
                self.opacity.setValue(round(e["opacity"] * 100))
        finally:
            self._busy = False

    # -------------------------------------------------------------- cambios
    def _set(self, key: str, value) -> None:
        if self._busy:
            return
        i, ids = self.list.currentRow(), _ids(self.view)
        if i < 0 or not ids:
            return
        self._busy = True
        try:
            self.view.canvas.do("Efecto", lambda tx: VFX.update(tx, self.view.canvas.doc, ids, i, **{key: value}),
                                merge=f"fx:{i}:{key}")
        finally:
            self._busy = False

    def _toggled(self, it: QListWidgetItem) -> None:
        n, i = self.node(), self.list.row(it)
        fx = VFX.effects(n) if n else []
        if self._busy or i >= len(fx) or fx[i].get("on", True) == (it.checkState() == Qt.Checked):      # solo si cambia la casilla
            return
        self._set("on", it.checkState() == Qt.Checked)

    def _pick_color(self) -> None:
        e = self._effect()
        if e is None:
            return
        c = QColorDialog.getColor(QColor(e["color"][:7]), self, "Color del efecto")
        if c.isValid():
            self._set("color", c.name().upper())
            self._show()

    def _remove(self) -> None:
        i, ids = self.list.currentRow(), _ids(self.view)
        if i >= 0 and ids:
            self.view.canvas.do("Quitar efecto", lambda tx: VFX.remove(tx, self.view.canvas.doc, ids, i))
            self.refresh()

    def _move(self, d: int) -> None:
        i, ids = self.list.currentRow(), _ids(self.view)
        if i < 0 or not ids:
            return
        self.view.canvas.do("Ordenar efectos", lambda tx: VFX.move(tx, self.view.canvas.doc, ids, i, i + d))
        self.refresh()
        self.list.setCurrentRow(max(0, min(self.list.count() - 1, i + d)))

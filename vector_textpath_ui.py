"""VECTOR: acciones de «Texto en trazado» para la ventana (VectorView).

La ventana solo tiene que llamarlas desde su menú, la barra de contexto o un atajo:

- `place(view)`: con una forma o trazado elegido, escribe un texto nuevo sobre él (y abre la edición); con un texto
  y una forma elegidos, pone ese texto sobre la forma. La forma se queda (se puede borrar: el texto guarda su curva).
- `options_dialog(view)`: posición del inicio, alineación, al otro lado y desplazamiento de la línea base del texto
  en trazado elegido, viéndolo en el lienzo; al aceptar es un solo paso del historial.
- `release(view)`: lo vuelve a un texto en línea y deja la curva como trazado debajo.

Sin estilos propios: hereda el tema de la ventana.
"""
from __future__ import annotations

import copy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                               QHBoxLayout, QSlider, QWidget)

import vector_model as VM
import vector_textpath as VTP

ALIGN = {"left": "Empieza en el punto", "center": "Centrado en el punto", "right": "Acaba en el punto"}


def _picked(c) -> tuple[dict | None, dict | None]:
    """(texto, forma) entre lo elegido."""
    text = shape = None
    for i in c.sel:
        n, _, _ = VM.find(c.doc, i)
        if n is None:
            continue
        if n.get("type") == "text" and text is None:
            text = n
        elif VTP.can_carry(n) and shape is None:
            shape = n
    return text, shape


def selected_text_on_path(c) -> dict | None:
    for i in c.sel:
        n, _, _ = VM.find(c.doc, i)
        if n is not None and VTP.get(n):
            return n
    return None


def place(view) -> str | None:
    c = view.canvas
    text, shape = _picked(c)
    if shape is None:
        c.message.emit("Texto en trazado: elige una forma o un trazado (y, si quieres, un texto)")
        return None
    if text is not None:
        tid = c.do("Texto en trazado", lambda tx: VTP.put_on_path(tx, c.doc, text["id"], shape["id"]))
        if tid:
            c.set_selection([tid])
        return tid
    st = copy.deepcopy(c.current_style)
    st["fill"] = st.get("fill") or "#05070F"
    st["stroke"], st["stroke_w"] = None, 0.0
    tid = c.do("Texto en trazado", lambda tx: VTP.put_on_path(tx, c.doc, None, shape["id"], "Texto", st,
                                                             dict(c.text_defaults)))
    if tid:
        c.start_text_edit(tid, select_all=True)
    return tid


def release(view) -> str | None:
    c = view.canvas
    n = selected_text_on_path(c)
    if n is None:
        c.message.emit("Elige un texto en trazado")
        return None
    pid = c.do("Soltar texto del trazado", lambda tx: VTP.release(tx, c.doc, n))
    c.set_selection([n["id"]])
    return pid


class TextPathDialog(QDialog):
    def __init__(self, view, n: dict):
        super().__init__(view)
        self.c, self.n = view.canvas, n
        op = VTP.get(n)
        self.closed = bool(op["subs"][0].get("closed"))
        self.tx = None
        self.setWindowTitle("Texto en trazado")
        f = QFormLayout(self)
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 1000)
        self.start = QDoubleSpinBox()
        self.start.setRange(0, 100)
        self.start.setDecimals(1)
        self.start.setSuffix(" %")
        self.start.setWrapping(self.closed)
        self.start.setValue(float(op.get("start", 0)) * 100)
        self.slider.setValue(round(self.start.value() * 10))
        h.addWidget(self.slider, 1)
        h.addWidget(self.start)
        self.align = QComboBox()
        for k, name in ALIGN.items():
            self.align.addItem(name, k)
        self.align.setCurrentIndex(max(0, self.align.findData(n.get("align", "left"))))
        self.flip = QCheckBox("Al otro lado de la curva")
        self.flip.setChecked(bool(op.get("flip")))
        self.flip.setToolTip("En un círculo: de fuera a dentro, y en sentido contrario")
        self.shift = QDoubleSpinBox()
        self.shift.setRange(-10000, 10000)
        self.shift.setDecimals(1)
        self.shift.setSuffix(" px")
        self.shift.setValue(float(op.get("shift", 0)))
        self.shift.setToolTip("Sube (positivo) o baja la línea base respecto a la curva")
        f.addRow("Punto de anclaje", row)
        f.addRow("Alineación", self.align)
        f.addRow("", self.flip)
        f.addRow("Desplazar la línea base", self.shift)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.slider.valueChanged.connect(lambda v: self.start.setValue(v / 10))
        self.start.valueChanged.connect(self._start_changed)
        self.align.currentIndexChanged.connect(self._update)
        self.flip.toggled.connect(self._update)
        self.shift.valueChanged.connect(self._update)

    def values(self) -> dict:
        return {"start": self.start.value() / 100, "flip": self.flip.isChecked(), "shift": self.shift.value(),
                "align": self.align.currentData()}

    def _start_changed(self, v: float) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(round(v * 10))
        self.slider.blockSignals(False)
        self._update()

    def _apply(self, tx) -> None:
        v = self.values()
        if v["align"] != self.n.get("align"):
            tx.set(self.n, "align", v["align"])
        VTP.set_params(tx, self.n, start=v["start"], flip=v["flip"], shift=v["shift"])

    def _drop(self) -> None:
        if self.tx is not None:
            self.tx.cancel()
            self.tx = None

    def _update(self, *_a) -> None:
        self._drop()
        self.tx = self.c.begin("Texto en trazado")
        self._apply(self.tx)
        self.c.touch()

    def accept(self) -> None:
        if self.tx is None:
            self.tx = self.c.begin("Texto en trazado")
            self._apply(self.tx)
        self.c.commit(self.tx)
        self.tx = None
        super().accept()

    def reject(self) -> None:
        self._drop()
        self.c.touch()
        super().reject()


def options_dialog(view) -> bool:
    c = view.canvas
    n = selected_text_on_path(c)
    if n is None:
        c.message.emit("Elige un texto en trazado")
        return False
    if c.edit_id:
        c.finish_text_edit()
    return TextPathDialog(view, n).exec() == QDialog.Accepted

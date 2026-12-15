"""VECTOR: acciones «Expandir trazo» y «Desplazar trazado…» para la ventana (VectorView).

La ventana solo tiene que llamarlas desde su menú o atajo: `expand(view)` y `offset_dialog(view)`. El diálogo de
desplazar enseña el resultado en el lienzo mientras se cambian los valores (una transacción que se deshace y se
rehace) y al aceptar queda como un solo paso del historial. Sin estilos propios: hereda el tema de la ventana.
"""
from __future__ import annotations

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout)

import vector_offset as VOF

DEFAULT = {"d": 10.0, "join": "miter", "miter": 4.0}
_last = dict(DEFAULT)


def expand(view) -> list[str]:
    """Expande el trazo de lo elegido. → ids de lo que queda (ya elegido)."""
    c = view.canvas
    if not c.sel:
        c.message.emit("Expandir trazo: elige antes algo con trazo")
        return []
    out = c.do("Expandir trazo", lambda tx: VOF.expand_stroke(tx, c.doc, c.sel)) or []
    if out:
        c.set_selection(out)
        c.message.emit(f"Trazo expandido: {len(out)} objeto{'s' if len(out) != 1 else ''}")
    else:
        c.message.emit("Lo elegido no tiene trazo que expandir")
    return out


def offset(view, d: float, join: str = "miter", miter: float = 4.0) -> list[str]:
    c = view.canvas
    out = c.do("Desplazar trazado", lambda tx: VOF.offset_path(tx, c.doc, c.sel, d, join, miter)) or []
    if out:
        c.set_selection(out)
    return out


class OffsetDialog(QDialog):
    def __init__(self, view):
        super().__init__(view)
        self.view, self.c = view, view.canvas
        self.ids = list(self.c.sel)
        self.tx = None
        self.out: list[str] = []
        self.setWindowTitle("Desplazar trazado")
        f = QFormLayout(self)
        self.d = QDoubleSpinBox()
        self.d.setRange(-10000, 10000)
        self.d.setDecimals(2)
        self.d.setSuffix(" px")
        self.d.setValue(_last["d"])
        self.d.setToolTip("Hacia fuera con valores positivos; hacia dentro, negativos")
        self.join = QComboBox()
        for k, name in VOF.JOINS.items():
            self.join.addItem(name, k)
        self.join.setCurrentIndex(max(0, self.join.findData(_last["join"])))
        self.miter = QDoubleSpinBox()
        self.miter.setRange(1, 50)
        self.miter.setDecimals(1)
        self.miter.setValue(_last["miter"])
        self.miter.setToolTip("Hasta cuántas veces la distancia puede salir una esquina en punta antes de biselarse")
        self.preview = QCheckBox("Vista previa")
        self.preview.setChecked(True)
        f.addRow("Distancia", self.d)
        f.addRow("Esquinas", self.join)
        f.addRow("Límite de la punta", self.miter)
        f.addRow("", self.preview)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        for w in (self.d, self.miter):
            w.valueChanged.connect(self._update)
        self.join.currentIndexChanged.connect(self._update)
        self.preview.toggled.connect(self._update)
        self._sync_miter()
        self._update()

    def values(self) -> tuple[float, str, float]:
        return float(self.d.value()), self.join.currentData(), float(self.miter.value())

    def _sync_miter(self) -> None:
        self.miter.setEnabled(self.join.currentData() == "miter")

    def _drop(self) -> None:
        if self.tx is not None:
            self.tx.cancel()
            self.tx = None
            self.out = []

    def _update(self, *_a) -> None:
        self._sync_miter()
        self._drop()
        if self.preview.isChecked():
            d, join, miter = self.values()
            self.tx = self.c.begin("Desplazar trazado")
            self.out = VOF.offset_path(self.tx, self.c.doc, self.ids, d, join, miter)
        self.c.touch()

    def accept(self) -> None:
        d, join, miter = self.values()
        _last.update(d=d, join=join, miter=miter)
        if self.tx is None:
            self.tx = self.c.begin("Desplazar trazado")
            self.out = VOF.offset_path(self.tx, self.c.doc, self.ids, d, join, miter)
        if self.out:
            self.c.commit(self.tx)
            self.c.set_selection(self.out)
        else:
            self._drop()
            self.c.touch()
            self.c.message.emit("No queda nada: hacia dentro, la distancia es mayor que la forma")
        self.tx = None
        super().accept()

    def reject(self) -> None:
        self._drop()
        self.c.touch()
        super().reject()


def offset_dialog(view) -> list[str]:
    """Pide distancia y esquinas con vista previa. → ids nuevos (vacío si se cancela)."""
    if not view.canvas.sel:
        view.canvas.message.emit("Desplazar trazado: elige antes uno o más objetos")
        return []
    dlg = OffsetDialog(view)
    dlg.exec()
    return dlg.out if dlg.result() == QDialog.Accepted else []

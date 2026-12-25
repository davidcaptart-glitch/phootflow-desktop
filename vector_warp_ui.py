"""VECTOR: deformar en la ventana — Objeto › Deformar, sus opciones y los puntos de la malla en el lienzo."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPen, QPolygonF
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QPushButton, QSlider, QSpinBox,
                               QWidget)

import theme as T
import vector_geom as VG
import vector_model as VM
import vector_warp as VWP

NO_PIX = "Las fotos y la pintura no se deforman aquí: elige dibujos y textos. Para una foto, usa EDITS"


def group_of(c) -> dict | None:
    return VWP.of(c.doc, c.sel) if c.doc is not None and c.sel else None


def _select(c, gid) -> None:
    c.warp_sel = set()
    c.set_selection([gid])


def apply(view, kind: str) -> str | None:
    """Mete lo elegido en ese sobre (o se lo cambia)."""
    c = view.canvas
    if not c.sel:
        c.message.emit("Deformar: elige antes un texto o un dibujo")
        return None
    g = group_of(c)
    ids = [g["id"]] if g else list(c.sel)
    if kind == "shape":
        gid, did = c._changed_by("Deformar con una forma", lambda tx: VWP.with_shape(tx, c.doc, ids))
        if not gid:
            c.message.emit("Elige lo que se deforma y, encima, una forma o un trazado que haga de molde")
            return None
    else:
        gid, did = c._changed_by(f"Deformar: {VWP.NAMES[kind]}", lambda tx: VWP.create(tx, c.doc, ids, kind))
        if not gid:
            c.message.emit(NO_PIX)
            return None
    _select(c, gid)
    if kind == "mesh":
        c.set_tool("direct")
        c.message.emit("Arrastra los puntos de la malla · Mayús: elegir varios")
    else:
        c.message.emit("Deformado: el texto y el dibujo se pueden seguir cambiando en Objeto › Deformar")
    return gid


def edit_content(view, on: bool | None = None) -> None:
    c = view.canvas
    g = group_of(c)
    if g is None:
        c.message.emit("Elige algo deformado")
        return
    on = not g["warp"].get("editing") if on is None else on
    c.do("Editar lo deformado" if on else "Volver a deformar", lambda tx: VWP.edit_content(tx, g, on))
    if on and len(g["children"]) == 1:
        c.set_selection([g["children"][0]["id"]])
    else:
        _select(c, g["id"])
    c.message.emit("Cambia el texto o el dibujo y pulsa Objeto › Deformar › «Terminar de editar»" if on else "")


def _op(view, label, fn) -> None:
    c = view.canvas
    g = group_of(c)
    if g is None:
        c.message.emit("Elige algo deformado")
        return
    c.do(label, lambda tx: fn(tx, g))
    _select(c, g["id"])


class OptionsDialog(QDialog):
    """Forma del sobre, cuánto se curva, perspectiva y puntos de la malla; se ve al momento y Cancelar lo deja como estaba."""

    def __init__(self, view, g: dict):
        super().__init__(view)
        self.view, self.g = view, g
        w = g["warp"]
        self.setWindowTitle("Deformar")
        f = QFormLayout(self)
        self.kind = QComboBox()
        for k, text in VWP.KINDS + (("mesh", "Malla"),) + ((("shape", "Con una forma"),) if w["kind"] == "shape" else ()):
            self.kind.addItem(text, k)
        self.kind.setCurrentIndex(self.kind.findData(w["kind"]))
        f.addRow("Forma", self.kind)
        self.bend, r1 = self._slider(w["bend"])
        self.h, r2 = self._slider(w["h"])
        self.v, r3 = self._slider(w["v_"])
        f.addRow("Curvar", r1)
        f.addRow("Perspectiva a los lados", r2)
        f.addRow("Perspectiva arriba y abajo", r3)
        self.cols, self.rows = QSpinBox(), QSpinBox()
        for s, k in ((self.cols, "cols"), (self.rows, "rows")):
            s.setRange(1, VWP.MAX_MESH)
            s.setValue(w.get(k, 3))
        f.addRow("Columnas de la malla", self.cols)
        f.addRow("Filas de la malla", self.rows)
        self.flat = QPushButton("Dejarlo recto")
        self.flat.clicked.connect(self._reset)
        f.addRow("", self.flat)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.tx = view.canvas.begin("Opciones de deformar")
        self.kind.currentIndexChanged.connect(self.apply)
        for s in (self.bend, self.h, self.v, self.cols, self.rows):
            s.valueChanged.connect(self.apply)
        self._enable()

    def _slider(self, v: float):
        s, lab, w = QSlider(Qt.Horizontal), QLabel(), QWidget()
        s.setRange(-100, 100)
        s.setMinimumWidth(180)
        s.setValue(round(v * 100))
        lab.setMinimumWidth(36)
        lab.setText(str(s.value()))
        s.valueChanged.connect(lambda x: lab.setText(str(x)))
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(s, 1)
        row.addWidget(lab)
        return s, w

    def _enable(self) -> None:
        k = self.kind.currentData()
        for s in (self.bend, self.h, self.v):
            s.setEnabled(k not in ("mesh", "shape"))
        for s in (self.cols, self.rows):
            s.setEnabled(k == "mesh")
        self.flat.setEnabled(k != "shape")

    def apply(self) -> None:
        k = self.kind.currentData()
        self._enable()
        if k == "mesh":
            VWP.set_params(self.tx, self.g, kind=k, cols=self.cols.value(), rows=self.rows.value())
        elif k != "shape":
            VWP.set_params(self.tx, self.g, kind=k, bend=self.bend.value() / 100, h=self.h.value() / 100, v_=self.v.value() / 100)
        self.view.canvas.warp_sel = set()
        self.view.canvas.touch()

    def _reset(self) -> None:
        for s in (self.bend, self.h, self.v):
            s.blockSignals(True)
            s.setValue(0)
            s.blockSignals(False)
        VWP.reset(self.tx, self.g)
        self.view.canvas.touch()

    def done(self, r: int) -> None:
        if self.tx is not None:
            tx, self.tx = self.tx, None
            c = self.view.canvas
            if r == QDialog.Accepted:
                c.commit(tx)
            else:
                tx.cancel()
                c.touch()
            _select(c, self.g["id"])
        super().done(r)


def options(view, run: bool = True) -> OptionsDialog | None:
    g = group_of(view.canvas)
    if g is None:
        view.canvas.message.emit("Elige algo deformado")
        return None
    dlg = OptionsDialog(view, g)
    view._warp_dlg = dlg
    if run:
        dlg.exec()
    return dlg


def handlers(view) -> dict:
    h = {"vector.warp." + k: (lambda k=k: apply(view, k)) for k in VWP.NAMES}
    h["vector.warp.options"] = lambda: options(view)
    h["vector.warp.edit"] = lambda: edit_content(view)
    h["vector.warp.expand"] = lambda: _op(view, "Convertir en trazados", VWP.expand)
    h["vector.warp.release"] = lambda: _op(view, "Quitar la deformación", VWP.release)
    return h


def fill_menu(view, m, entry) -> None:
    c = view.canvas
    sel, g = bool(c.sel), group_of(c)
    for k, _n in VWP.KINDS:
        entry(m, "vector.warp." + k, sel, checked=bool(g) and g["warp"]["kind"] == k)
    m.addSeparator()
    entry(m, "vector.warp.mesh", sel, checked=bool(g) and g["warp"]["kind"] == "mesh")
    entry(m, "vector.warp.shape", len(c.sel) >= 2)
    m.addSeparator()
    entry(m, "vector.warp.options", g is not None)
    entry(m, "vector.warp.edit", g is not None, text="Terminar de editar" if g and g["warp"].get("editing") else "")
    entry(m, "vector.warp.expand", g is not None)
    entry(m, "vector.warp.release", g is not None)


# ------------------------------------------------------------------ la malla en el lienzo (selección directa)

def _mesh(c) -> dict | None:
    g = group_of(c) if c.tool == "direct" else None
    return g if g and g["warp"]["kind"] == "mesh" and not g["warp"].get("editing") else None


def _screen(c, g) -> list[QPointF]:
    M = VG.mul(c.view(), VG.world_matrix(c.doc, g["id"]))
    return [QPointF(*VG.apply(M, *p)) for p in g["warp"]["pts"]]


def paint(c, p) -> None:
    g = _mesh(c)
    if g is None:
        return
    import numpy as np
    w = g["warp"]
    M = VG.mul(c.view(), VG.world_matrix(c.doc, g["id"]))
    f, (x0, y0, x1, y1) = VWP.mapping(w), w["box"]
    p.save()
    p.setPen(QPen(QColor(T.ACCENT), 1))
    p.setBrush(Qt.NoBrush)
    t = np.linspace(0, 1, 41)
    for n, axis in ((w["cols"], 0), (w["rows"], 1)):
        for i in range(n + 1):
            a, b = (np.full(41, i / n), t) if axis == 0 else (t, np.full(41, i / n))
            line = f(np.stack([x0 + a * (x1 - x0), y0 + b * (y1 - y0)], 1))
            p.drawPolyline(QPolygonF([QPointF(*VG.apply(M, *q)) for q in line.tolist()]))
    for i, q in enumerate(_screen(c, g)):
        p.setBrush(QColor(T.ACCENT) if i in c.warp_sel else QColor(T.WHITE))
        p.drawEllipse(QRectF(q.x() - 4.5, q.y() - 4.5, 9, 9))
    p.restore()


def press(c, sx, sy, wx, wy, mods) -> bool:
    g = _mesh(c)
    if g is None:
        return False
    pts = _screen(c, g)
    i = min(range(len(pts)), key=lambda k: math.hypot(pts[k].x() - sx, pts[k].y() - sy))
    if math.hypot(pts[i].x() - sx, pts[i].y() - sy) > 8:
        return False
    if mods & Qt.ShiftModifier:
        c.warp_sel ^= {i}
        c.update()
        c.drag = {"mode": "warp", "tx": None}
        return True
    if i not in c.warp_sel:
        c.warp_sel = {i}
    c.drag = {"mode": "warp", "tx": c.begin("Mover la malla"), "gid": g["id"], "i": i, "start": (wx, wy),
              "pts": [list(q) for q in g["warp"]["pts"]], "W": VG.world_matrix(c.doc, g["id"])}
    c.update()
    return True


def drag(c, d, wx, wy, mods) -> None:
    if d["tx"] is None:
        return
    g = VM.find(c.doc, d["gid"])[0]
    ax, ay = VG.apply(d["W"], *d["pts"][d["i"]])
    x, y = ax + wx - d["start"][0], ay + wy - d["start"][1]
    if not mods & Qt.ControlModifier:
        x, y = c.snap_pt(x, y, exclude_ids=[g["id"]])
    lx, ly = VG.apply(VG.inv(d["W"]), x, y)
    dx, dy = lx - d["pts"][d["i"]][0], ly - d["pts"][d["i"]][1]
    VWP.set_points(d["tx"], g, [[q[0] + dx, q[1] + dy] if k in c.warp_sel else q for k, q in enumerate(d["pts"])])
    c.touch()

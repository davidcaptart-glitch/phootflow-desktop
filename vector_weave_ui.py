"""VECTOR: entrelazar trazos en la ventana — Objeto › Entrelazar, sus opciones y los cruces que se pinchan (selección directa)."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QPen
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QPushButton

import graphics as GR
import theme as T
import vector_geom as VG
import vector_model as VM
import vector_weave as VWV


def group_of(c) -> dict | None:
    return VWV.of(c.doc, c.sel) if c.doc is not None and c.sel else None


def _paper(c, g: dict) -> str:
    """El color de la mesa donde está: con él la separación no se nota."""
    b = VG.world_bbox(c.doc, g["id"])
    if b:
        x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        for a in c.doc.get("artboards", ()):
            if a["x"] <= x <= a["x"] + a["w"] and a["y"] <= y <= a["y"] + a["h"] and isinstance(a.get("bg"), str) and a["bg"]:
                return a["bg"]
    return "#FFFFFF"


def create(view) -> str | None:
    c = view.canvas
    if not c.sel:
        c.message.emit("Entrelazar: elige antes los trazos que se cruzan")
        return None
    if group_of(c):
        c.message.emit("Ya está entrelazado: pincha un cruce para cambiar quién pasa por encima")
        return None

    def do(tx):
        gid = VWV.create(tx, c.doc, list(c.sel))
        if gid:
            g = VM.find(c.doc, gid)[0]
            VWV.set_params(tx, g, color=_paper(c, g))
        return gid
    gid, _did = c._changed_by("Entrelazar", do)
    if not gid:
        c.message.emit("No hay cruces que entrelazar: elige trazos o formas que se crucen (las fotos y la pintura no valen)")
        return None
    c.set_selection([gid])
    c.set_tool("direct")
    c.message.emit("Pincha un cruce para cambiar quién pasa por encima · los dibujos se siguen moviendo y cambiando")
    return gid


def _op(view, label, fn) -> None:
    c = view.canvas
    g = group_of(c)
    if g is None:
        c.message.emit("Elige algo entrelazado")
        return
    c.do(label, lambda tx: fn(tx, g))
    c.set_selection([g["id"]])


class OptionsDialog(QDialog):
    """Separación y su color; se ve al momento y Cancelar lo deja como estaba."""

    def __init__(self, view, g: dict):
        super().__init__(view)
        self.view, self.g = view, g
        self.setWindowTitle("Entrelazar")
        f = QFormLayout(self)
        self.gap = QDoubleSpinBox()
        self.gap.setRange(0, 1000)
        self.gap.setDecimals(1)
        self.gap.setSuffix(" px")
        self.gap.setValue(g["weave"]["gap"])
        self.gap.setToolTip("El borde que se deja junto al trazo que pasa por encima. Un nudo de un solo trazo lo necesita para verse")
        f.addRow("Separación", self.gap)
        self.color = GR.ColorButton(g["weave"]["color"], allow_none=False)
        self.color.setToolTip("Del color del fondo: así parece que el trazo de debajo se corta")
        f.addRow("Color de la separación", self.color)
        self.inv, self.alt = QPushButton("Invertir todos los cruces"), QPushButton("Volver a alternar")
        self.inv.clicked.connect(lambda: self._run(VWV.invert))
        self.alt.clicked.connect(lambda: self._run(VWV.alternate))
        if not VWV.crossings(VWV.strands(g)):                    # se han separado: no hay nada que invertir
            for b in (self.inv, self.alt):
                b.setEnabled(False)
                b.setToolTip("Ahora mismo estos dibujos no se cruzan")
        f.addRow("", self.inv)
        f.addRow("", self.alt)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.tx = view.canvas.begin("Opciones de entrelazar")
        self.gap.setKeyboardTracking(False)
        self.gap.valueChanged.connect(lambda v: self._run(lambda tx, g: VWV.set_params(tx, g, gap=float(v))))
        self.color.changed.connect(lambda v: self._run(lambda tx, g: VWV.set_params(tx, g, color=v or "#FFFFFF")))

    def _run(self, fn) -> None:
        if self.tx is not None:
            fn(self.tx, self.g)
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
            c.set_selection([self.g["id"]])
        super().done(r)


def options(view, run: bool = True) -> OptionsDialog | None:
    g = group_of(view.canvas)
    if g is None:
        view.canvas.message.emit("Elige algo entrelazado")
        return None
    dlg = OptionsDialog(view, g)
    view._weave_dlg = dlg
    if run:
        dlg.exec()
    return dlg


def handlers(view) -> dict:
    return {"vector.weave.create": lambda: create(view), "vector.weave.options": lambda: options(view),
            "vector.weave.invert": lambda: _op(view, "Invertir los cruces", VWV.invert),
            "vector.weave.alternate": lambda: _op(view, "Volver a alternar los cruces", VWV.alternate),
            "vector.weave.expand": lambda: _op(view, "Convertir el entrelazado en trazados", VWV.expand),
            "vector.weave.release": lambda: _op(view, "Quitar el entrelazado", VWV.release)}


def fill_menu(view, m, entry) -> None:
    c = view.canvas
    g = group_of(c)
    entry(m, "vector.weave.create", bool(c.sel) and g is None)
    m.addSeparator()
    for k in ("options", "invert", "alternate"):
        entry(m, "vector.weave." + k, g is not None)
    m.addSeparator()
    for k in ("expand", "release"):
        entry(m, "vector.weave." + k, g is not None)


# ------------------------------------------------------------------ los cruces en el lienzo

def _screen(c) -> tuple[dict | None, list[QPointF]]:
    g = group_of(c) if c.tool == "direct" else None
    if g is None:
        return None, []
    M = VG.mul(c.view(), VG.world_matrix(c.doc, g["id"]))
    return g, [QPointF(*VG.apply(M, *x["p"])) for x in g["weave"]["x"]]


def paint(c, p) -> None:
    _g, pts = _screen(c)
    p.save()
    p.setPen(QPen(QColor(T.ACCENT), 2))
    p.setBrush(QColor(T.WHITE))
    for q in pts:
        p.drawEllipse(QRectF(q.x() - 5, q.y() - 5, 10, 10))
    p.restore()


def press(c, sx: float, sy: float) -> bool:
    g, pts = _screen(c)
    near = [(math.hypot(q.x() - sx, q.y() - sy), i) for i, q in enumerate(pts)]
    if not near or min(near)[0] > 8:
        return False
    c.do("Cambiar un cruce", lambda tx: VWV.flip(tx, g, min(near)[1]))
    return True


def stale(c) -> set | None:
    """Mientras se arrastra algo de dentro, los cruces de antes no se pintan: se rehacen al soltar."""
    if not c.drag or not c.sel or c.doc is None:
        return None
    g = VWV.of(c.doc, c.sel)
    pg = VWV.patch_of(g) if g and g["id"] not in c.sel else None
    return {pg["id"]} if pg else None

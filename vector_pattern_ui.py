"""VECTOR: el patrón en la ventana — acciones de Objeto › Patrón, sus opciones y las muestras del panel «Muestras»."""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPen, QColor, QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout, QGridLayout, QLabel, QPushButton,
                               QToolButton, QWidget)

import theme as T
import vector_model as VM
import vector_ops as VO
import vector_paint as VP
import vector_pattern as VPT


def install(view) -> None:
    def changed(pats):
        """Lo próximo que se dibuje también lleva el patrón al día."""
        f = view.canvas.current_style.get("fill")
        for pat in pats:
            if VP.is_pattern(f) and f["id"] == pat["id"]:
                view.canvas.current_style["fill"] = dict(f, tile=pat["tile"], arr=pat["arr"], name=pat["name"])
    VPT.install(view.history, lambda: view.doc, changed)


def selected_fill(c) -> dict | None:
    """El patrón que rellena lo elegido (el primero)."""
    for n in VO.leaves(c.doc, c.sel) if c.doc is not None and c.sel else ():
        f = (n.get("style") or {}).get("fill")
        if VP.is_pattern(f):
            return f
    return None


def selected_source(c) -> dict | None:
    for i in (c.sel if c.doc is not None else ()):
        n = VM.find(c.doc, i)[0]
        for g in [n] + VM.parent_chain(c.doc, i)[::-1]:
            if g and g.get("pattern_src"):
                return g
    return None


def current(c) -> dict | None:
    """El patrón del que se habla: el de lo elegido, el del motivo elegido o el único que hay."""
    f = selected_fill(c)
    if f:
        return f
    pats = VPT.patterns(c.doc) if c.doc is not None else []
    g = selected_source(c)
    if g:
        return next((p for p in pats if p["id"] == g["pattern_src"]["id"]), None)
    return pats[0] if len(pats) == 1 else None


def create(view) -> str | None:
    c = view.canvas
    if not c.sel:
        c.message.emit("Crear patrón: elige antes el dibujo que se va a repetir")
        return None
    gid = c.do("Crear patrón", lambda tx: VPT.create(tx, c.doc, list(c.sel)))
    if gid:
        c.set_selection([gid])
        c.message.emit("Patrón creado: elige una forma y rellénala con él. Lo que cambies en este motivo cambia en todas")
    return gid


def fill(view, pid: str = "") -> int:
    c = view.canvas
    pats = VPT.patterns(c.doc)
    pat = next((p for p in pats if p["id"] == pid), None) if pid else (current(c) or (pats[-1] if pats else None))
    if pat is None:
        c.message.emit("Este dibujo no tiene patrones: elige algo y pulsa «Crear patrón»")
        return 0
    if not c.sel:
        c.current_style["fill"] = pat
        view._refresh_panels()
        c.message.emit(f"Lo próximo que dibujes se rellena con «{pat['name']}»")
        return 0
    k = c.do(f"Rellenar con {pat['name']}", lambda tx: VPT.fill(tx, c.doc, list(c.sel), pat)) or 0
    if k:
        c.current_style["fill"] = pat
        view._refresh_panels()
    else:
        c.message.emit("Elige una forma, un trazado o un texto que no sea el propio motivo")
    return k


def edit(view) -> str | None:
    """Va al motivo; si se borró, lo vuelve a poner en el centro de la vista."""
    c = view.canvas
    pat = current(c)
    if pat is None:
        c.message.emit("Elige algo relleno con un patrón")
        return None
    src = VPT.sources(c.doc, pat["id"])
    if src:
        gid = src[0]["id"]
    else:
        x, y = c.to_world(c.width() / 2, c.height() / 2)
        gid = c.do("Poner el motivo", lambda tx: VPT.place_source(tx, c.doc, pat["id"], c.active_layer, x, y))
    c.set_selection([gid])
    c.message.emit("Este es el motivo: Ctrl+clic para entrar en él. Lo que sobresale por un lado entra por el otro")
    return gid


class OptionsDialog(QDialog):
    """Baldosa y reparto (para todos los que usan el patrón) y tamaño, giro y sitio (solo lo elegido). Se ve al momento;
    Cancelar lo deja como estaba."""

    def __init__(self, view, pat: dict):
        super().__init__(view)
        self.view, self.pid, self.steps = view, pat["id"], 0
        self.setWindowTitle(f"Patrón: {pat['name']}")
        c = view.canvas
        self.use = selected_fill(c)
        f = QFormLayout(self)
        lab = QLabel("En todo lo que lleva este patrón")
        lab.setObjectName("vecField")
        f.addRow(lab)
        self.arr = QComboBox()
        for k, text in VPT.ARRS:
            self.arr.addItem(text, k)
        self.arr.setCurrentIndex(self.arr.findData(pat["arr"]))
        f.addRow("Reparto", self.arr)
        t = pat["tile"]
        self.w, self.h = self._spin(0.1, 1e5, t["w"], " px"), self._spin(0.1, 1e5, t["h"], " px")
        f.addRow("Ancho de la baldosa", self.w)
        f.addRow("Alto de la baldosa", self.h)
        self.fit = QPushButton("Ajustar al dibujo")
        self.fit.clicked.connect(self._fit)
        f.addRow("", self.fit)
        lab = QLabel("Solo en lo elegido")
        lab.setObjectName("vecField")
        f.addRow(lab)
        u = self.use or dict(pat, scale=1.0, angle=0.0, dx=0.0, dy=0.0)
        self.scale = self._spin(1, 10000, u["scale"] * 100, " %")
        self.angle = self._spin(-360, 360, u["angle"], "°")
        self.dx, self.dy = self._spin(-1e5, 1e5, u["dx"], " px"), self._spin(-1e5, 1e5, u["dy"], " px")
        for text, s in (("Tamaño", self.scale), ("Giro", self.angle), ("Mover en horizontal", self.dx), ("Mover en vertical", self.dy)):
            s.setEnabled(self.use is not None)
            f.addRow(text, s)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.tx = c.begin("Opciones del patrón")
        self.arr.currentIndexChanged.connect(self.apply)
        for s in (self.w, self.h, self.scale, self.angle, self.dx, self.dy):
            s.valueChanged.connect(self.apply)

    def _spin(self, lo, hi, v, suffix) -> QDoubleSpinBox:
        s = QDoubleSpinBox()
        s.setRange(lo, hi)
        s.setDecimals(1)
        s.setSuffix(suffix)
        s.setKeyboardTracking(False)
        s.setValue(v)
        return s

    def _fit(self) -> None:
        pat = next(p for p in VPT.patterns(self.view.doc) if p["id"] == self.pid)
        x, y, w, h = VPT.fit_box(pat["tile"]["children"])
        VPT.set_tile(self.tx, self.view.doc, self.pid, x=x, y=y)
        for s, v in ((self.w, w), (self.h, h)):
            s.blockSignals(True)
            s.setValue(v)
            s.blockSignals(False)
        self.apply()

    def apply(self) -> None:
        c = self.view.canvas
        VPT.set_tile(self.tx, c.doc, self.pid, w=self.w.value(), h=self.h.value(), arr=self.arr.currentData())
        if self.use is not None:
            VPT.set_use(self.tx, c.doc, list(c.sel), scale=self.scale.value() / 100, angle=self.angle.value(),
                        dx=self.dx.value(), dy=self.dy.value())
        c.touch()

    def done(self, r: int) -> None:
        c = self.view.canvas
        if self.tx is not None:
            tx, self.tx = self.tx, None
            if r == QDialog.Accepted:
                c.commit(tx)
                f = selected_fill(c)
                if f:
                    c.current_style["fill"] = f
            else:
                tx.cancel()
                c.touch()
            self.view._refresh_panels()
        super().done(r)


def options(view, run: bool = True) -> OptionsDialog | None:
    pat = current(view.canvas)
    if pat is None:
        view.canvas.message.emit("Elige algo relleno con un patrón, o su motivo")
        return None
    dlg = OptionsDialog(view, pat)
    view._pattern_dlg = dlg
    if run:
        dlg.exec()
    return dlg


def handlers(view) -> dict:
    return {"vector.pattern.create": lambda: create(view), "vector.pattern.fill": lambda: fill(view),
            "vector.pattern.edit": lambda: edit(view), "vector.pattern.options": lambda: options(view)}


def icon(pat: dict, size: int = 28) -> QIcon:
    return QIcon(QPixmap.fromImage(VPT.swatch(pat, size, size)))


def fill_menu(view, m, entry) -> None:
    c = view.canvas
    pats = VPT.patterns(c.doc)
    entry(m, "vector.pattern.create", bool(c.sel))
    w = m.addMenu("Rellenar con")
    w.setEnabled(bool(pats))
    for p in pats:
        w.addAction(icon(p), p["name"], lambda pid=p["id"]: fill(view, pid))
    m.addSeparator()
    entry(m, "vector.pattern.edit", current(c) is not None)
    entry(m, "vector.pattern.options", current(c) is not None)


class PatternGrid(QWidget):
    """Los patrones del dibujo en el panel «Muestras»: clic = rellenar lo elegido."""
    picked = Signal(str)
    COLS = 6

    def __init__(self):
        super().__init__()
        self.g = QGridLayout(self)
        self.g.setContentsMargins(0, 0, 0, 0)
        self.g.setSpacing(4)
        self.g.setColumnStretch(self.COLS, 1)
        self.key = None
        self.btns: list[QToolButton] = []

    def set_doc(self, doc: dict) -> bool:
        pats = VPT.patterns(doc)
        key = [(p["id"], p["name"], p["arr"], p["tile"]["sig"]) for p in pats]
        if key != self.key:
            self.key = key
            for b in self.btns:
                b.setParent(None)
                b.deleteLater()
            self.btns = []
            for i, p in enumerate(pats):
                b = QToolButton(self)
                b.setObjectName("vecTool")
                b.setIcon(icon(p))
                b.setIconSize(QSize(28, 28))
                b.setToolTip(f"{p['name']}: rellenar lo elegido")
                b.clicked.connect(lambda _=False, pid=p["id"]: self.picked.emit(pid))
                self.g.addWidget(b, i // self.COLS, i % self.COLS)
                self.btns.append(b)
        return bool(pats)


def paint_source(c, p) -> None:
    """Con el motivo (o algo de dentro) elegido: el borde de su baldosa y cómo sigue alrededor, atenuado."""
    g = selected_source(c)
    if g is None:
        return
    import vector_geom as VG
    import vector_render as VR
    from PySide6.QtGui import QPainterPath
    s = g["pattern_src"]
    t = QRectF(s["x"], s["y"], s["w"], s["h"])
    p.save()
    p.setTransform(VR.qtransform(VG.mul(c.view(), VG.world_matrix(c.doc, g["id"]))), True)
    if not c.drag:
        ring = QPainterPath()
        ring.addRect(t.adjusted(-s["w"], -s["h"], s["w"], s["h"]))
        hole = QPainterPath()
        hole.addRect(t)
        p.setOpacity(0.35)
        VPT.paint(p, ring.subtracted(hole), VPT._from_source(g), (s["x"], s["y"], 0, 0))
        p.setOpacity(1.0)
    pen = QPen(QColor(T.ACCENT), 1.5, Qt.DashLine)
    pen.setCosmetic(True)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawRect(t)
    p.restore()

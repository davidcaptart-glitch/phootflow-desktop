"""Ventana de prueba de FORMS (prueba de concepto: no está en el carril ni la abre PhootFlow).

    python -m forms.proof_view [pieza.pfform]

El visor común de 3D en cuatro vistas, con «Empujar»: se arrastra una cara plana (o se arrastra un poco, se escribe la
medida y se pulsa Intro), Esc suelta y Ctrl quita el imán. Ctrl+Z y Ctrl+Y. El motor trabaja en otro hilo: la ventana no
se queda parada.
"""
from __future__ import annotations

import sys
import threading

import numpy as np
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QLabel, QListWidget, QMainWindow, QPushButton, QVBoxLayout, QWidget

import brand_icons as BI
import theme as T
from render3d import gizmo as GZ
from render3d import scene as SC
from render3d.viewer import SceneViewer
from render3d.views import ORDERS, VIEWS

from . import doc as D
from . import gestures as G
from . import session as SS

MESH = {"deflection": 0.05, "angle": 10.0}


class FormsViewer(SceneViewer):
    """El visor común más el gesto de empujar una cara."""
    pushed = Signal(int, float)                              # nº de cara, mm

    def __init__(self, parent=None):
        super().__init__(parent)
        self.shown: G.Shown | None = None
        self.select_by = "face"
        self.push_on = True
        self._push: G.Push | None = None
        self._face = -1
        self._typed = ""

    def show_result(self, r: dict | None, refit: bool = False) -> None:
        self.shown = G.Shown(r) if r and r.get("mesh") else None
        self._push = None
        self.set_scene(self.shown.scene()[0] if self.shown else SC.new_scene(), refit)

    # --- empujar
    def _part_ray(self, x, y):
        """El rayo del cursor en los ejes de la pieza."""
        got = self.layout3d.ray(x, y, self.width(), self.height())
        if not got:
            return None
        inv = np.linalg.inv(G.ZUP)[:3, :3]
        return inv @ got[1], inv @ got[2]

    def begin_push(self, x: float, y: float) -> bool:
        hit = self.pick(x, y) if self.shown and self.push_on else None
        if not hit or self.shown.faces[hit["face"]]["kind"] != "plane":
            return False
        self._face, self._typed = hit["face"], ""
        self._push = G.Push(self.shown.faces[self._face], np.linalg.inv(G.ZUP)[:3, :3] @ hit["point"], 1.0)
        pos, tri = self.shown.prism(self._face)
        self.sc["nodes"] = [n for n in self.sc["nodes"] if n["id"] != "previa"]
        mat = SC.add_material(self.sc, SC.material(color=BI.ACCENT["forms"]))
        SC.add_object(self.sc, SC.prim(pos, tri, mat=mat, face=np.zeros(len(tri), int)), "Vista previa", oid="previa")
        self._move_preview()
        self.select([], [(hit["node"], hit["prim"], hit["face"])])
        self._dirty = True
        return True

    def _move_preview(self) -> None:
        d = self._push.d if self._push else 0.0
        m = G.ZUP @ G.stretch(self._push.face["frame"], d if abs(d) > 1e-6 else 1e-3)
        SC.node(self.sc, "previa")["matrix"] = m.tolist()
        self.set_option("xray", d < 0)                       # hacia dentro, lo que se quita se ve a través de la pieza
        self.update()

    def drag_push(self, x: float, y: float, magnet: bool = True) -> None:
        ray = self._part_ray(x, y)
        if self._push and ray:
            self._push.to(*ray, magnet)
            self._move_preview()

    def end_push(self, d: float | None = None) -> None:
        """Suelta: con `d`, esa medida exacta."""
        if self._push is None:
            return
        got, face = self._push.d if d is None else d, self._face
        self.cancel_push()
        if abs(got) > 1e-9:
            self.pushed.emit(face, got)

    def cancel_push(self) -> None:
        self._push, self._typed = None, ""
        self.set_option("xray", False)
        self.sc["nodes"] = [n for n in self.sc["nodes"] if n["id"] != "previa"]
        self._dirty = True
        self.update()

    def mousePressEvent(self, e) -> None:
        x, y = e.position().x(), e.position().y()
        lay = self.layout3d
        if (e.button() == Qt.LeftButton and not self._press and not lay.splitter(x, y, self.width(), self.height())
                and self._push is None and self.begin_push(x, y)):
            self.set_active(lay.at(x, y, self.width(), self.height()))
            self._press = {"push": True, "button": e.button(), "at": (x, y), "moved": False}
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:
        if self._press and self._press.get("push"):
            self._press["moved"] = True
            if self._push:
                self.drag_push(e.position().x(), e.position().y(), not e.modifiers() & Qt.ControlModifier)
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e) -> None:
        if self._press and self._press.get("push"):
            moved, self._press = self._press["moved"], None
            if self._push and not self._typed and moved:
                self.end_push()
            elif self._push and not moved and not self._typed:
                pass                                         # un clic: la cara queda cogida para escribir la medida
            return
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e) -> None:
        t = e.text()
        if self._push is None:
            return super().keyPressEvent(e)
        if e.key() == Qt.Key_Escape:
            self.cancel_push()
        elif e.key() in (Qt.Key_Return, Qt.Key_Enter):
            v = GZ.number(self._typed)
            if v is not None:
                self.end_push(v)
        elif e.key() == Qt.Key_Backspace:
            self._typed = self._typed[:-1]
        elif t and t in "0123456789,.-":
            self._typed += t
            v = GZ.number(self._typed)
            if v is not None:
                self._push.d = v
                self._move_preview()
        else:
            return super().keyPressEvent(e)
        self.update()

    def paint_over(self, p) -> None:
        for i, (x, y, w, h) in self.layout3d.rects(self.width(), self.height()).items():
            p.setPen(QColor(T.MUTED))
            p.drawText(QRectF(x + 8, y + 6, w, 18), Qt.AlignLeft, VIEWS[ORDERS[self.layout3d.order][i]][0])
            if self._push:
                tip = G.ZUP[:3, :3] @ (self._push.p + self._push.n * self._push.d)
                q, ok = GZ.project(self.layout3d.cams[i], w, h, tip)
                if ok[0]:
                    text = GZ.show(self._push.d) if not self._typed else self._typed + " mm"
                    box = QRectF(x + q[0, 0] + 12, y + q[0, 1] - 24, 14 + 8 * len(text), 22)
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(T.CHROME))
                    p.drawRoundedRect(box, 5, 5)
                    p.setPen(QColor(T.TEXT))
                    p.drawText(box, Qt.AlignCenter, text)


class ProofWindow(QMainWindow):
    ready = Signal(object)

    def __init__(self, engine, doc: dict | None = None):
        super().__init__()
        self.setWindowTitle("FORMS · prueba de concepto")
        self.s = SS.Session(engine, doc, MESH)
        self.v = FormsViewer(self)
        self.v.set_mode("quad")
        self.busy = False
        side = QWidget(self)
        side.setFixedWidth(250)
        col = QVBoxLayout(side)
        self.tree, self.say = QListWidget(), QLabel("")
        self.say.setWordWrap(True)
        self.say.setObjectName("warn")
        quad = QPushButton("Una vista / cuatro")
        quad.clicked.connect(lambda: self.v.set_mode("one" if self.v.layout3d.mode == "quad" else "quad"))
        for w in (QLabel("Operaciones"), self.tree, self.say, quad):
            col.addWidget(w)
        mid = QWidget(self)
        row = QHBoxLayout(mid)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(side)
        row.addWidget(self.v, 1)
        self.setCentralWidget(mid)
        self.v.pushed.connect(self.push)
        self.ready.connect(self._ready)
        QShortcut(QKeySequence.Undo, self, activated=lambda: self.run(self.s.undo))
        QShortcut(QKeySequence.Redo, self, activated=lambda: self.run(self.s.redo))

    def run(self, fn, refit: bool = False) -> None:
        """`fn` en otro hilo; al acabar se enseña lo que haya. Mientras trabaja no se empieza otro."""
        if self.busy:
            return
        self.busy = True
        self.say.setText("Calculando…")

        def go():
            err = ""
            try:
                fn()
            except (G.GestureError, ValueError) as e:
                err = str(e)
            self.ready.emit((err, refit))
        threading.Thread(target=go, daemon=True).start()

    def push(self, i: int, d: float) -> None:
        face = self.v.shown.faces[i]
        self.run(lambda: self.s.change("Empujar", lambda doc: G.push(doc, face, d)))

    def _ready(self, msg) -> None:
        err, refit = msg
        self.busy = False
        self.v.show_result(self.s.shown, refit)
        bad = {f["feature"]: f["message"] for f in self.s.failed}
        self.tree.clear()
        for f in self.s.part["features"]:
            m = f.get("distance", f.get("radius", f.get("diameter", "")))
            self.tree.addItem(f"{'✕ ' if f['id'] in bad else ''}{D.NAMES[f['type']]} {m}")
        self.say.setText(err or self.s.error or "\n".join(bad.values()))


def main() -> int:
    from PySide6.QtWidgets import QApplication

    from .engine import Engine
    app = QApplication(sys.argv)
    app.setStyleSheet(T.QSS)
    if len(sys.argv) > 1:
        doc = D.load(sys.argv[1])
    else:
        from sketch2d import model as M
        doc, sk = D.new_form("Bloque"), M.new_sketch()
        part = D.first(doc)
        p = [M.add_point(sk, *q) for q in ((0, 0), (60, 0), (60, 40), (0, 40))]
        for i in range(4):
            M.add_line(sk, p[i], p[(i + 1) % 4])
        D.add(part, "extrude", sketch=D.add(part, "sketch", plane="XY", sketch=sk), op="new", distance=12)
    with Engine() as e:
        w = ProofWindow(e, doc)
        w.resize(1280, 800)
        w.show()
        w.run(w.s.rebuild, True)
        code = app.exec()
        w.v.release_gl()
    return code


if __name__ == "__main__":
    sys.exit(main())

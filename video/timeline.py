"""La línea de tiempo de VIDEO: regla, pista principal, títulos y sonidos. Clic = elegir y llevar el cursor; arrastrar un trozo =
cambiarlo de sitio; tirar de un borde = acortarlo o alargarlo. No sabe de archivos: pide los cambios a la vista."""
from __future__ import annotations

from fractions import Fraction as F

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

import shell_buttons as B
import theme as T
import video.model as M
import video.ops as O
import video.sound as S

RULER, GAP = 24, 4
ROW = {"video": 58, "title": 28, "audio": 30}
EDGE = 7                      # px de un borde que se agarran
SNAP_PX = 8
FILL = {"video": "#1f3a5c", "title": "#43356f", "audio": "#1f5344"}


def clock(t, tenths: bool = False) -> str:
    s = float(t)
    m, s = divmod(s, 60)
    return f"{int(m)}:{int(s * 10) / 10:04.1f}".replace(".", ",") if tenths else f"{int(m)}:{int(s):02d}"


class Timeline(QWidget):
    picked = Signal(str)          # el trozo elegido, «» = ninguno
    seeked = Signal(object)
    dropped = Signal(list, object)

    def __init__(self, view, tone: str):
        super().__init__(view)
        self.view, self.tone = view, tone
        self.scale, self.off = 40.0, 0.0            # px por segundo; px desplazados
        self.sel, self.t = "", F(0)
        self.drag = None
        self.mark = None                             # dónde caería lo que se arrastra (px)
        self.thumbs: dict[str, QImage] = {}
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.ClickFocus)
        self.setAcceptDrops(True)
        self.setAccessibleName("Línea de tiempo")

    # ------------------------------------------------------------- medidas
    def rows(self) -> list[tuple[dict, float, float]]:
        out, y = [], float(RULER)
        order = [t for k in ("title", "video", "audio") for t in M.tracks(self.view.doc, k)]
        for t in order:
            if t["clips"] or t is M.main_track(self.view.doc):
                out.append((t, y, ROW[t["kind"]]))
                y += ROW[t["kind"]] + GAP
        return out

    def wanted_height(self) -> int:
        r = self.rows()[-1]
        return int(r[1] + r[2] + 6)

    def x(self, t) -> float:
        return 12 + float(t) * self.scale - self.off

    def time(self, x: float) -> F:
        return max(F(0), M.near((x - 12 + self.off) / self.scale))

    def fit(self) -> None:
        d = float(M.duration(self.view.doc))
        self.scale = min(120.0, max(2.0, (self.width() - 40) / d)) if d else 40.0
        self.off = 0.0
        self.update()

    def zoom(self, k: float, x: float | None = None) -> None:
        x = self.x(self.t) if x is None else x
        t = (x - 12 + self.off) / self.scale
        self.scale = min(600.0, max(1.0, self.scale * k))
        self._scroll(t * self.scale + 12 - x)

    def _scroll(self, off: float) -> None:
        self.off = max(0.0, min(off, max(0.0, float(M.duration(self.view.doc)) * self.scale + 80 - self.width())))
        self.update()

    def set_time(self, t, follow: bool) -> None:
        self.t = t
        x = self.x(t)
        if follow and not self.drag and not 12 <= x <= self.width() - 30:
            self._scroll(float(t) * self.scale - self.width() * 0.15)
        self.update()

    def box(self, c: dict, y: float, h: float) -> QRectF:
        return QRectF(self.x(c["start"]), y, max(3.0, float(c["dur"]) * self.scale - 2), h)

    def hit(self, p) -> tuple[dict | None, str]:
        """(trozo, «start» | «end» | «in» | «out» | «body»)."""
        for t, y, h in self.rows():
            for c in t["clips"]:
                r = self.box(c, y, h)
                if c["id"] == self.sel and r.width() > 60:
                    for q, part in zip(self.dots(c, r), ("in", "out")):
                        if abs(p.x() - q.x()) <= 8 and abs(p.y() - q.y()) <= 8:
                            return c, part
        for t, y, h in self.rows():
            if not y <= p.y() < y + h:
                continue
            best = None
            for c in reversed(t["clips"]):
                r = self.box(c, y, h)
                if r.left() - 3 <= p.x() <= r.right() + 3:
                    e = min(EDGE, r.width() / 3)
                    part = "start" if p.x() < r.left() + e else "end" if p.x() > r.right() - e else "body"
                    if c["id"] == self.sel:
                        return c, part
                    best = best or (c, part)
            if best:
                return best
        return None, ""

    def dots(self, c: dict, r: QRectF) -> tuple[QPointF, QPointF]:
        """Los puntos que se arrastran para la entrada y la salida suaves."""
        a, b = float(c["fade_in"]) * self.scale, float(c["fade_out"]) * self.scale
        lo, hi = r.left() + 16, r.right() - 16
        return QPointF(min(hi, max(lo, r.left() + a)), r.top() + 7), QPointF(max(lo, min(hi, r.right() - b)), r.top() + 7)

    def _wave(self, p: QPainter, c: dict, r: QRectF) -> None:
        m = self.view.doc["media"].get(c.get("media"))
        w = self.view.sounds.peaks.get(m["path"]) if m and m["kind"] != "photo" else None
        if w is None or not len(w) or r.width() < 8:
            return
        x0, x1 = int(max(r.left(), 0)), int(min(r.right(), self.width()))
        if x1 <= x0:
            return
        s = (np.arange(x0, x1 + 1) - r.left()) / self.scale + float(c["in"])          # segundo del archivo en cada px
        i = np.clip((s * S.PEAKS).astype(int), 0, len(w) - 1)
        got = np.maximum.reduceat(w, i[:-1]) * min(1.0, c["volume"])
        music = m["kind"] == "audio"
        h, base = (r.height() - 6, r.bottom() - 3) if music else (15, r.bottom() - 2)
        path = QPainterPath(QPointF(x0, base))
        for x, v in zip(range(x0, x1), np.sqrt(got)):                                   # raíz: lo flojo también se ve
            path.lineTo(x, base - float(v) * h)
        path.lineTo(x1, base)
        col = QColor(T.TEXT_STRONG)
        col.setAlpha(70)
        p.fillPath(path, col)

    def _fades(self, p: QPainter, c: dict, r: QRectF) -> None:
        a, b = float(c["fade_in"]) * self.scale, float(c["fade_out"]) * self.scale
        for w, x, side in ((a, r.left(), 1), (b, r.right(), -1)):
            if w > 1:
                q = QPainterPath(QPointF(x, r.bottom()))
                q.lineTo(x, r.top())
                q.lineTo(x + side * w, r.top())
                p.fillPath(q, QColor(0, 0, 0, 120))

    # ------------------------------------------------------------- pintar
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, doc = self.width(), self.view.doc
        step = next((s for s in (1, 2, 5, 10, 15, 30, 60, 120, 300, 600) if s * self.scale >= 64), 1200)
        p.setFont(T.ui_font(T.UI_TEXT, 13, 500))
        s = int(max(0, (self.off - 12) / self.scale) // step) * step
        while self.x(s) < w:
            p.setPen(QColor(T.EDGE))
            p.drawLine(QPointF(self.x(s), RULER - 6), QPointF(self.x(s), RULER - 1))
            p.setPen(QColor(T.TEXT_SOFT))
            p.drawText(QPointF(self.x(s) + 4, 16), clock(s))
            s += step
        lost = {m["id"] for m in self.view.lost}
        for t, y, h in self.rows():
            steps = M.transitions(t) if t["kind"] == "video" else []
            for i, c in enumerate(t["clips"]):
                r = self.box(c, y, h)
                if r.right() < 0 or r.left() > w:
                    continue
                path = B.frame_path(r, 7, 9 if r.width() > 26 else 0)
                bad = c.get("media") in lost
                p.setPen(Qt.NoPen)
                p.fillPath(path, QColor("#4a2024" if bad else FILL[t["kind"]]))
                left = r.left() + 9
                p.save()
                p.setClipPath(path)
                im = self.thumbs.get(c["id"]) if t["kind"] == "video" else None
                if im is not None and r.width() > 34:
                    iw = min(r.width(), h * im.width() / im.height())
                    p.drawImage(QRectF(r.left(), y, iw, h), im, QRectF(0, 0, im.width() * iw / (h * im.width() / im.height()), im.height()))
                    left = r.left() + iw + 8
                if steps and steps[i]:                     # el paso: una cuña al principio
                    d = float(steps[i]) * self.scale
                    q = QPainterPath(QPointF(r.left(), y + h))
                    q.lineTo(r.left() + d, y)
                    q.lineTo(r.left(), y)
                    p.fillPath(q, QColor(0, 0, 0, 130))
                self._wave(p, c, r)
                self._fades(p, c, r)
                if c["id"] == self.sel and r.width() > 60:     # que el punto de la entrada no tape el nombre
                    left = max(left, self.dots(c, r)[0].x() + 9)
                room = r.right() - left - 8
                if room > 20:
                    name = c["text"].replace("\n", " ") if t["kind"] == "title" else doc["media"][c["media"]].get("name", "")
                    p.setPen(QColor(T.TEXT_STRONG))
                    p.setFont(T.ui_font(T.UI_TEXT, 13, 600))
                    fm = p.fontMetrics()
                    word = ("⚠ Falta · " if bad else "") + name
                    p.drawText(QPointF(left, y + (22 if t["kind"] == "video" else h / 2 + 5)), fm.elidedText(word, Qt.ElideRight, int(room)))
                    if t["kind"] == "video":
                        p.setPen(QColor(T.TEXT_SOFT))
                        p.setFont(T.ui_font(T.UI_TEXT, 13))
                        p.drawText(QPointF(left, y + 42), p.fontMetrics().elidedText(clock(c["dur"], True), Qt.ElideRight, int(room)))
                p.restore()
                on = c["id"] == self.sel
                p.setPen(QPen(QColor(self.tone if on else T.EDGE_HOVER), 2.5 if on else 1))
                p.drawPath(path)
                if on and r.width() > 60:                 # los puntos de entrada y salida suaves
                    p.setPen(QPen(QColor(T.CHROME), 1.5))
                    p.setBrush(QColor(T.WHITE))
                    for q in self.dots(c, r):
                        p.drawEllipse(q, 4.5, 4.5)
                    p.setBrush(Qt.NoBrush)
                if on and r.width() > 24:                 # por dónde se tira
                    p.setPen(QPen(QColor(self.tone), 3, Qt.SolidLine, Qt.RoundCap))
                    for x in (r.left() + 5, r.right() - 5):
                        p.drawLine(QPointF(x, y + h * .32), QPointF(x, y + h * .68))
        if self.mark is not None:
            p.setPen(QPen(QColor(self.tone), 3))
            p.drawLine(QPointF(self.mark, RULER), QPointF(self.mark, self.height() - 4))
        x = self.x(self.t)
        p.setPen(QPen(QColor(T.TEXT_STRONG), 2))
        p.drawLine(QPointF(x, 6), QPointF(x, self.height()))
        p.setBrush(QColor(T.TEXT_STRONG))
        p.setPen(Qt.NoPen)
        p.drawPolygon([QPointF(x - 6, 2), QPointF(x + 6, 2), QPointF(x, 11)])
        p.end()

    # ------------------------------------------------------------- ratón
    def _near(self, t: F, skip: str) -> F:
        """Pegado al cursor o al borde de otro trozo si está a menos de `SNAP_PX`."""
        pts = [self.t, F(0)] + [v for tr in self.view.doc["tracks"] for c in tr["clips"] if c["id"] != skip for v in (c["start"], M.end(c))]
        best = min(pts, key=lambda v: abs(v - t))
        return best if abs(float(best - t)) * self.scale <= SNAP_PX else t

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        c, part = self.hit(e.position())
        if c is None:
            if e.position().y() > RULER:
                self.choose("")
            self.drag = {"what": "seek"}
            self.seeked.emit(self.time(e.position().x()))
            return
        self.choose(c["id"])
        tr = M.find(self.view.doc, c["id"])[0]
        self.drag = {"what": part, "id": c["id"], "x": e.position().x(), "start": c["start"], "dur": c["dur"], "main": bool(tr.get("magnetic")), "moved": False,
                     "in": c["fade_in"], "out": c["fade_out"]}

    def choose(self, cid: str) -> None:
        if cid != self.sel:
            self.sel = cid
            self.picked.emit(cid)
        self.update()

    def mouseMoveEvent(self, e):
        d, p, ed = self.drag, e.position(), self.view.ed
        if d is None:
            part = self.hit(p)[1]
            self.setCursor(Qt.SizeHorCursor if part and part != "body" else Qt.PointingHandCursor if part else Qt.ArrowCursor)
            return
        if d["what"] == "seek":
            self.seeked.emit(self.time(p.x()))
            return
        if not d["moved"] and abs(p.x() - d["x"]) < 4:
            return
        d["moved"] = True
        by = M.near((p.x() - d["x"]) / self.scale)
        if d["what"] in ("in", "out"):
            v = max(F(0), d[d["what"]] + (by if d["what"] == "in" else -by))
            ed.preview(O.set_fades, d["id"], **{"fade_" + d["what"]: min(v, d["dur"])})
        elif d["what"] in ("start", "end"):
            at = d["start"] + (d["dur"] if d["what"] == "end" else 0) + by
            if not (d["main"] and d["what"] == "start") and not e.modifiers() & Qt.ControlModifier:
                by += self._near(at, d["id"]) - at
            ed.preview(O.trim, d["id"], d["what"], by)
        elif d["main"]:
            i = O.index_at(self.view.doc, self.time(p.x()), skip=d["id"])
            rest = [c for c in M.main_track(self.view.doc)["clips"] if c["id"] != d["id"]]
            d["to"] = i
            self.mark = self.x(rest[i]["start"] if i < len(rest) else M.end(rest[-1]) if rest else 0) - 1
        else:
            at = d["start"] + by
            if not e.modifiers() & Qt.ControlModifier:
                a, b = self._near(at, d["id"]), self._near(at + d["dur"], d["id"]) - d["dur"]
                at = a if a != at else b
            ed.preview(O.move_to, d["id"], at)
        self.update()

    def mouseReleaseEvent(self, _e):
        d, self.drag, self.mark = self.drag, None, None
        if d and d.get("moved"):
            if d["what"] == "body" and d["main"]:
                self.view.act("Mover", O.move, d["id"], d["to"])
            else:
                self.view.ed.settle({"body": "Mover", "in": "Entrada suave", "out": "Salida suave"}.get(d["what"], "Cortar por el borde"))
        elif d and d["what"] == "body":
            self.seeked.emit(self.time(d["x"]))
        self.update()

    def cancel_drag(self) -> bool:
        if not self.drag:
            return False
        self.drag = self.mark = None
        self.view.ed.drop()
        self.update()
        return True

    def wheelEvent(self, e):
        d = e.angleDelta().y() or e.angleDelta().x()
        if e.modifiers() & Qt.ControlModifier:
            self.zoom(1.2 ** (d / 120), e.position().x())
        else:
            self._scroll(self.off - d)
        e.accept()

    # ------------------------------------------------------------- soltar archivos
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        self.mark = e.position().x()
        self.update()
        e.acceptProposedAction()

    def dragLeaveEvent(self, _e):
        self.mark = None
        self.update()

    def dropEvent(self, e):
        self.mark = None
        self.dropped.emit([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()], self.time(e.position().x()))
        e.acceptProposedAction()

"""La canción a la vista: sus partes, los compases y las pistas con sus trozos (dibujo aprobado `entorno_video_C/music_1_compose.png`). Se pinta entera
aquí; todo cambio lo hace la vista (`music.view.ComposeView`) con `music.ops`."""
from __future__ import annotations

from collections import OrderedDict

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

import music.model as M
import music.starts as MS
import shell_buttons as B
import theme as T

HEAD = 226
SEC, BAR = 30, 20                       # la fila de las partes y la de los números
EDGE = 9                                # px: para agarrar el final de un trozo


def mix(a: str, b: str, t: float) -> QColor:
    return QColor(B._mix(a, b, t))


def cut(r: QRectF, c: float = 8) -> QPainterPath:
    """Recto y con la esquina de abajo a la derecha cortada, como el resto."""
    return B.cut_path(r, min(c, r.width() / 2, r.height() / 2))


class Time(QWidget):
    """Un dibujo con el tiempo de la canción a lo ancho: pasos ↔ píxeles, acercar, desplazar y la línea de lo que suena."""
    seeked = Signal(int)                    # paso

    def __init__(self, view):
        super().__init__()
        self.view, self.scale, self.off, self.t = view, .05, 0.0, 0
        self.head = HEAD
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.NoFocus)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    @property
    def doc(self) -> dict:
        return self.view.doc

    def touch(self) -> bool:
        return self.view.mode() == "touch"

    def last(self) -> int:
        """Hasta dónde se puede ir: la canción y dos compases para seguir."""
        b = M.bar(self.doc)
        return max(M.length(self.doc) + 2 * b, 8 * b)

    def x(self, step: float) -> float:
        return self.head + step * self.scale - self.off

    def step(self, x: float) -> float:
        return max(0.0, (x - self.head + self.off) / self.scale)

    def zoom(self, k: float, x: float | None = None) -> None:
        x = self.x(self.t) if x is None else x
        s = self.step(x)
        self.scale = min(1.2, max((self.width() - self.head) / self.last() * .9, self.scale * k))
        self.scroll(s * self.scale + self.head - x)

    def scroll(self, off: float) -> None:
        self.off = max(0.0, min(off, self.last() * self.scale + self.head + 16 - self.width()))
        self.update()

    def show_step(self, s: float, follow: bool = False) -> None:
        x, w = self.x(s), self.width() - self.head
        if not self.head <= x <= self.width() - (10 if follow else w * .1):
            self.scroll(s * self.scale - (0 if follow else w * .1))

    def set_time(self, step: float, follow: bool) -> None:
        self.t = step
        if follow:
            self.show_step(step, True)
        self.update()

    def wheelEvent(self, e):
        d = e.angleDelta().y() or e.angleDelta().x()
        if e.modifiers() & Qt.ControlModifier:
            self.zoom(1.0015 ** d, e.position().x())
        elif e.modifiers() & Qt.ShiftModifier or e.angleDelta().x():
            self.scroll(self.off - d)
        else:
            self.lower(-d)
        e.accept()

    def lower(self, by: float) -> None:
        """Arriba y abajo."""

    def every(self) -> int:
        """Cada cuántos compases va un número, para que no se pisen."""
        w = M.bar(self.doc) * self.scale
        return next((n for n in (1, 2, 4, 8, 16, 32) if n * w >= 46), 64)

    def paint_time(self, p: QPainter, top: float, low: float) -> None:
        x = self.x(self.t)
        if self.head <= x <= self.width():
            p.setPen(QPen(QColor(T.TEXT_STRONG), 2))
            p.drawLine(QPointF(x, top), QPointF(x, low))

    def label(self, p, r: QRectF, text: str, color, px=13, weight=600, align=Qt.AlignVCenter | Qt.AlignLeft) -> None:
        f = T.ui_font(T.UI_TEXT, px, weight)
        p.setFont(f)
        p.setPen(QColor(color))
        p.drawText(r, align, QFontMetricsF(f).elidedText(text, Qt.ElideRight, r.width()))


_waves: OrderedDict = OrderedDict()


def wave(pcm, key) -> np.ndarray | None:
    """El dibujo de un sonido: el máximo de cada centésima, de 0 a 1."""
    got = _waves.get(key)
    if got is None and pcm is not None and len(pcm):
        n = len(pcm) // 480 * 480
        if not n:
            return None
        got = np.abs(np.asarray(pcm[:n, 0], np.int32)).reshape(-1, 480).max(1) / 32768
        _waves[key] = got
        while len(_waves) > 24:
            _waves.popitem(last=False)
    return got


class Song(Time):
    beside, big = False, True               # lo que mira `video.room.Room`

    def __init__(self, view):
        super().__init__(view)
        self.sel, self.track, self.section = "", "", ""       # trozo, pista y parte elegidos
        self.down = 0.0                                       # cuánto se han subido las pistas
        self.fitted, self.drag, self.hot = True, None, None
        self.piece: tuple | None = None                       # el trozo que se va a exportar, en pasos
        self.setAccessibleName("Las pistas de la canción")

    # ------------------------------------------------------------- medidas
    def row(self) -> float:
        n = max(1, len(self.doc["tracks"]))
        full = 72 if self.touch() else 58
        return max(52 if self.touch() else 40, min(full, (self.height() - SEC - BAR - self.more()) / n))

    def more(self) -> int:
        return 46 if self.touch() else 34

    def wanted_height(self) -> int:
        return SEC + BAR + len(self.doc["tracks"]) * (72 if self.touch() else 58) + self.more() + 6

    def top_of(self, i: int) -> float:
        return SEC + BAR + 2 + i * self.row() - self.down

    def lower(self, by: float) -> None:
        self.down = max(0.0, min(self.down + by, SEC + BAR + 2 + len(self.doc["tracks"]) * self.row() + self.more() - self.height()))
        self.update()

    def fit(self) -> None:
        self.fitted, self.off = True, 0.0
        self.scale = (self.width() - self.head - 14) / self.last()
        self.update()

    def zoom(self, k: float, x: float | None = None) -> None:
        self.fitted = False
        super().zoom(k, x)

    def resizeEvent(self, _e):
        self.fit() if self.fitted else self.scroll(self.off)
        self.lower(0)

    def box(self, i: int, p: dict) -> QRectF:
        a, z = self.x(p["start"]), self.x(M.part_end(self.doc, p))
        return QRectF(a + 1, self.top_of(i) + 2, max(4.0, z - a - 2), self.row() - 5)

    def switch(self, i: int, k: int) -> QRectF:
        """Los botones de una pista: 0 = callarla, 1 = oír solo esa."""
        s = 36 if self.touch() else 25
        return QRectF(self.head - 14 - (2 - k) * (s + 4), self.top_of(i) + (self.row() - 1 - s) / 2, s, s)

    def grid(self) -> int:
        """De un compás en un compás; de cerca, de pulso en pulso."""
        return M.bar(self.doc) if M.BEAT * self.scale < 14 else M.BEAT * 4 // self.doc["unit"]

    # ------------------------------------------------------------- qué hay ahí
    def at(self, q) -> tuple:
        """(qué, cuál…): seek · section · head · mute · solo · part · edge · empty · more · none"""
        x, y = q.x(), q.y()
        if y < SEC + BAR:
            if x < self.head:
                return ("none",)
            if y < SEC:
                s = self.step(x)
                sec = next((c for c in self.doc["sections"] if c["start"] <= s < c["start"] + c["len"]), None)
                if sec:
                    return "section", sec["id"]
            return ("seek",)
        i = int((y - SEC - BAR - 2 + self.down) // self.row())
        if i >= len(self.doc["tracks"]):
            return ("more",) if x < self.head and y < self.top_of(len(self.doc["tracks"])) + self.more() else ("none",)
        t = self.doc["tracks"][i]
        if x < self.head:
            for k, name in enumerate(("mute", "solo")):
                if self.switch(i, k).adjusted(-2, -6, 2, 6).contains(QPointF(q)):
                    return name, t["id"]
            return "head", t["id"]
        for p in t["parts"]:
            r = self.box(i, p)
            if r.x() - 1 <= x <= r.right() + 1:
                e = EDGE * (2 if self.touch() else 1)
                return ("edge" if x > r.right() - min(e, r.width() / 3) else "part"), p["id"], t["id"]
        return "empty", t["id"]

    # ------------------------------------------------------------- ratón, dedo y lápiz
    def mousePressEvent(self, e):
        self.view.setFocus()
        q, got = e.position(), self.at(e.position())
        kind = got[0]
        if e.button() == Qt.RightButton:
            self.view.choose(got)
            return self.view.song_menu(got, e.globalPosition().toPoint())
        if e.button() != Qt.LeftButton:
            return
        if kind == "more":
            return self.view.add_menu(e.globalPosition().toPoint())
        if kind in ("mute", "solo"):
            return self.view.toggle(got[1], kind)
        self.view.choose(got)
        if kind in ("seek", "section"):
            self.drag = {"kind": "seek"}
            self.seeked.emit(self.near(q.x()))
        elif kind in ("part", "edge"):
            t, p = M.find_part(self.doc, got[1])
            self.drag = {"kind": kind, "id": p["id"], "x": q.x(), "start": p["start"], "end": M.part_end(self.doc, p), "row": self.doc["tracks"].index(t), "moved": False}
        elif kind == "empty":
            if self.view.tool == "pencil":
                self.view.new_part(got[1], int(self.step(q.x()) // M.bar(self.doc)) * M.bar(self.doc))
            else:
                self.seeked.emit(self.near(q.x()))

    def near(self, x: float) -> int:
        return min(M.snap(self.step(x), self.grid()), self.last())

    def mouseMoveEvent(self, e):
        q, d = e.position(), self.drag
        if d is None:
            k = self.at(q)[0]
            self.setCursor(Qt.SizeHorCursor if k == "edge" else Qt.PointingHandCursor if k not in ("none", "empty") else Qt.ArrowCursor)
            hot = self.at(q)[:2] if k in ("mute", "solo", "more") else None
            if hot != self.hot:
                self.hot = hot
                self.update()
            return
        if d["kind"] == "seek":
            return self.seeked.emit(self.near(q.x()))
        if not d["moved"] and abs(q.x() - d["x"]) < 5 and not (d["kind"] == "part" and abs(self.row_at(q.y()) - d["row"])):
            return
        d["moved"] = True
        by = (q.x() - d["x"]) / self.scale
        if d["kind"] == "part":
            i = self.row_at(q.y())
            tid = self.doc["tracks"][i]["id"]
            self.view.drag_part(d["id"], max(0, M.snap(d["start"] + by, self.grid())), tid)
        else:
            self.view.drag_length(d["id"], max(self.grid(), M.snap(d["end"] + by, self.grid()) - d["start"]))

    def row_at(self, y: float) -> int:
        return max(0, min(len(self.doc["tracks"]) - 1, int((y - SEC - BAR - 2 + self.down) // self.row())))

    def mouseReleaseEvent(self, _e):
        d, self.drag = self.drag, None
        if d and d.get("moved"):
            self.view.settle("Mover un trozo" if d["kind"] == "part" else "Alargar o acortar un trozo")

    def cancel_drag(self) -> bool:
        d, self.drag = self.drag, None
        if d and d.get("moved"):
            self.view.ed.drop()
            return True
        return False

    def mouseDoubleClickEvent(self, e):
        got = self.at(e.position())
        if got[0] == "empty":
            self.view.new_part(got[1], int(self.step(e.position().x()) // M.bar(self.doc)) * M.bar(self.doc))
        elif got[0] == "head":
            self.view.show_page("track")
        elif got[0] == "section":
            self.view.show_page("parts")
        elif got[0] == "part":
            self.view.look_at(got[1])

    def leaveEvent(self, _e):
        self.hot = None
        self.update()

    # ------------------------------------------------------------- pintar
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        doc, tone, w = self.doc, self.view.tone(), self.width()
        n, b, rows = len(doc["tracks"]), M.bar(doc), self.row()
        low = min(self.height(), self.top_of(n))
        p.setClipRect(QRectF(0, SEC + BAR, w, self.height()))
        for i, t in enumerate(doc["tracks"]):
            self._head(p, i, t, tone)
        y = self.top_of(n)
        r = QRectF(5, y + 2, self.head - 14, self.more() - 6)
        if self.hot and self.hot[0] == "more":
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.SURFACE_3))
            p.drawRoundedRect(r, 9, 9)
        self.label(p, r.adjusted(16, 0, 0, 0), "＋  Añadir una pista", T.TEXT_SOFT, 14, 500)
        # la rejilla
        p.setClipRect(QRectF(self.head, 0, w - self.head, self.height()))
        end = self.x(M.length(doc))
        every = self.every()
        p.setPen(QPen(QColor(T.LINE), 1))
        k = int(self.step(self.head) // b)
        while (x := self.x(k * b)) < w:
            if k % every == 0:
                p.setPen(QPen(QColor(T.LINE), 1))
                p.drawLine(QPointF(x, SEC + 4), QPointF(x, low))
                self.label(p, QRectF(x + 5, SEC, 40, BAR), str(k + 1), T.MUTED, 12, 500)
            k += 1
        for s in doc["sections"]:
            x0, x1 = self.x(s["start"]), self.x(s["start"] + s["len"])
            on = s["start"] <= self.t < s["start"] + s["len"]
            r = QRectF(x0 + 1, 2, max(3, x1 - x0 - 2), SEC - 5)
            p.setPen(QPen(QColor(T.TEXT_STRONG), 1.5) if s["id"] == self.section else Qt.NoPen)
            p.setBrush(QColor(tone if on else T.SURFACE_4))
            p.drawPath(cut(r))
            self.label(p, r.adjusted(10, 0, -4, 0), s["name"], B.on_fill(tone) if on else T.TEXT, 13.5)
        p.setClipRect(QRectF(self.head, SEC + BAR, w - self.head, self.height()))
        for i, t in enumerate(doc["tracks"]):
            if self.top_of(i) + rows < SEC + BAR or self.top_of(i) > self.height():
                continue
            quiet = self.view.quiet(t)
            for part in t["parts"]:
                r = self.box(i, part)
                if r.right() >= self.head and r.x() <= w:
                    self._part(p, r, t, part, quiet)
        if end < w:                                                   # lo que queda detrás de la canción, más apagado
            c = QColor(T.SURFACE)
            c.setAlphaF(.55)
            p.fillRect(QRectF(end, SEC + BAR, w - end, low - SEC - BAR), c)
        loop = self.piece or (self.view.loop_steps() if self.view.looping else None)
        if loop:
            p.setClipRect(QRectF(self.head, 0, w - self.head, self.height()))
            x0, x1 = self.x(loop[0]), self.x(loop[1])
            c = QColor(B.tone_of(tone))
            p.setPen(QPen(c, 2))
            p.drawLine(QPointF(x0, SEC + BAR - 1), QPointF(x1, SEC + BAR - 1))
            for x in (x0, x1):
                p.drawLine(QPointF(x, SEC + 2), QPointF(x, SEC + BAR + 3))
            if self.piece:
                c.setAlphaF(.12)
                p.fillRect(QRectF(x0, SEC + BAR, x1 - x0, low - SEC - BAR), c)
        p.setClipRect(QRectF(self.head - 7, 0, w, self.height()))
        x = self.x(self.t)
        if self.head - 1 <= x <= w:
            p.setPen(QPen(QColor(T.TEXT_STRONG), 2))
            p.drawLine(QPointF(x, SEC), QPointF(x, low))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.TEXT_STRONG))
            p.drawPolygon(QPolygonF([QPointF(x - 6, SEC - 4), QPointF(x + 6, SEC - 4), QPointF(x + 6, SEC + 1), QPointF(x, SEC + 8), QPointF(x - 6, SEC + 1)]))
        p.end()

    def _head(self, p, i: int, t: dict, tone: str) -> None:
        y, h, c = self.top_of(i), self.row() - 5, MS.color(t)
        on = t["id"] == self.track
        r = QRectF(5.5, y + 2.5, self.head - 15, h - 1)
        p.setPen(QPen(QColor(B.tone_of(tone) if on else T.LINE), 1.8 if on else 1))
        p.setBrush(mix(tone, T.SURFACE, .8) if on else QColor(T.SURFACE_2))
        p.drawRoundedRect(r, 9, 9)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c))
        p.drawRoundedRect(QRectF(6.5, y + 9, 4, h - 14), 2, 2)
        pm = B.task_icon(MS.icon(t), 24, c)
        p.drawPixmap(QPointF(20, y + 2 + (h - 24) / 2), pm)
        end = self.switch(i, 0).x()
        self.label(p, QRectF(54, y + 2, end - 60, h), self.view.track_name(t), T.TEXT_STRONG, 15)
        for k, (key, letter) in enumerate((("mute", "M"), ("solo", "S"))):
            q, lit = self.switch(i, k), t[key]
            fill = T.WARN if key == "mute" else tone
            p.setPen(QPen(QColor(T.EDGE_HOVER if self.hot == (key, t["id"]) else T.LINE), 1))
            p.setBrush(QColor(fill if lit else T.SURFACE_3))
            p.drawRoundedRect(q, 6, 6)
            self.label(p, q, letter, B.on_fill(fill) if lit else T.TEXT_SOFT, 13, 600, Qt.AlignCenter)

    def _part(self, p, r: QRectF, t: dict, part: dict, quiet: bool) -> None:
        c, sel = MS.color(t), part["id"] == self.sel
        if quiet:
            c = B._mix(c, T.MUTED, .75)
        body = cut(r, 9)
        p.setPen(QPen(QColor(T.TEXT_STRONG) if sel else mix(c, T.SURFACE, .3), 2 if sel else 1))
        p.setBrush(mix(c, T.SURFACE, .62))
        p.drawPath(body)
        p.save()
        p.setClipPath(body, Qt.IntersectClip)
        ink = QColor(B.tone_of(c))
        if "media" in part:
            self._wave(p, r, part, ink)
        else:
            self._notes(p, r, t, part, ink)
        p.restore()

    def _notes(self, p, r: QRectF, t: dict, part: dict, ink) -> None:
        ns = part["notes"]
        if not ns:
            return
        lo, hi = min(n["pitch"] for n in ns), max(n["pitch"] for n in ns)
        span, h = max(hi - lo, 7), r.height() - 16
        th = min(5.0, max(2.0, h / (span + 1)))
        p.setPen(Qt.NoPen)
        p.setBrush(ink)
        k, left, right = M.turn(part), max(r.x(), self.head), min(r.right(), self.width())
        for a in range(0, part["len"], k):
            x0 = self.x(part["start"] + a)
            if x0 > right:
                break
            if self.x(part["start"] + a + k) < left:
                continue
            if a and self.scale * k > 12:
                c = QColor(ink)
                c.setAlphaF(.35)
                p.fillRect(QRectF(x0, r.y(), 1, r.height()), c)
            for n in ns:
                if n["at"] < k and a + n["at"] < part["len"]:
                    w = max(2.0, min(n["len"], k - n["at"], part["len"] - a - n["at"]) * self.scale - 1)
                    y = r.y() + 8 + (h - th) * ((hi - n["pitch"]) / span if hi - lo >= 7 else (hi - n["pitch"]) / span + (1 - (hi - lo) / span) / 2)
                    p.drawRect(QRectF(x0 + n["at"] * self.scale, y, w, th))

    def _wave(self, p, r: QRectF, part: dict, ink) -> None:
        m = self.doc["media"][part["media"]]
        got = self.view.wave_of(m)
        mid = r.center().y()
        if got is None:
            miss = M.media_state(m) == "missing"
            self.label(p, r.adjusted(10, 0, -8, 0), f"⚠  Falta «{m['name']}»" if miss else m["name"], T.TEXT, 13, 500)
            return
        p.setPen(QPen(ink, 2.2, Qt.SolidLine, Qt.RoundCap))
        rate = 480                                                      # muestras por dato
        x, right = max(r.x() + 4, self.head), min(r.right() - 3, self.width())
        first = M.at(self.doc, part["start"])
        x = r.x() + 4 + max(0, int((x - r.x() - 4) // 4)) * 4           # siempre en los mismos sitios: al desplazar no tiembla
        while x < right:
            a = (M.at(self.doc, max(0, int(self.step(x)))) - first + part["in"]) // rate
            z = (M.at(self.doc, max(0, int(self.step(x + 4)))) - first + part["in"]) // rate
            v = got[max(0, a):max(a + 1, z)]
            h = max(1.0, float(v.max() if len(v) else 0) * (r.height() - 14) / 2)
            p.drawLine(QPointF(x, mid - h), QPointF(x, mid + h))
            x += 4

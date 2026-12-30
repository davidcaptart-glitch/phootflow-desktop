"""La mesa de mezcla: una tira por pista con lo que marca, su volumen, a qué lado suena, cuánta sala lleva, y callarla u oír solo esa."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

import music.model as M
import music.starts as MS
import shell_buttons as B
import theme as T
from music.song_ui import mix

MIN_W, MAX_W = 118, 250
TOP, LOW = 40, 132                        # el nombre; y lo de debajo de la barra


def db(v: float) -> str:
    return "nada" if v < .001 else f"{20 * math.log10(v):+.1f} dB".replace(".", ",").replace("+0,0", "0,0").replace("-", "−")


def side(v: float) -> str:
    n = round(abs(v) * 100)
    return "en el centro" if not n else f"{n} a la {'derecha' if v > 0 else 'izquierda'}"


class Desk(QWidget):
    def __init__(self, view):
        super().__init__()
        self.view, self.drag, self.marks = view, None, {}
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setAccessibleName("Mesa de mezcla")

    def sizeHint(self):
        return QSize(self.need(), 300)

    minimumSizeHint = sizeHint

    def need(self) -> int:
        return (len(self.view.doc["tracks"]) + 1) * MIN_W + 16

    def strip(self, i: int) -> QRectF:
        n = len(self.view.doc["tracks"]) + 1
        w = min(MAX_W, (self.width() - 16) / n)
        x = (self.width() - w * n) / 2
        return QRectF(x + i * w + 4, 4, w - 8, self.height() - 12)

    def parts(self, i: int) -> dict:
        """Los sitios de cada mando de una tira."""
        r = self.strip(i)
        h = r.height() - TOP - LOW
        c, row = r.center().x(), 36 if self.view.mode() == "touch" else 27
        y = r.bottom() - LOW + 26
        return {"fader": QRectF(c - 34, r.y() + TOP, 40, h), "meter": QRectF(c + 14, r.y() + TOP + 4, 12, h - 8),
                "pan": QRectF(r.x() + 12, y, r.width() - 24, 26), "room": QRectF(r.x() + 12, y + 30, r.width() - 24, 26),
                "mute": QRectF(c - 4 - row * 1.3, r.bottom() - row - 9, row * 1.3, row), "solo": QRectF(c + 4, r.bottom() - row - 9, row * 1.3, row)}

    def set_levels(self, got: dict) -> None:
        """Sube al momento y baja despacio."""
        now = {k: max(v) for k, v in got.items() if k}
        now |= {"all0": got[""][0], "all1": got[""][1]} if "" in got else {}
        self.marks = {k: max(now.get(k, 0.0), self.marks.get(k, 0.0) * .86) for k in {*now, *self.marks}}
        self.marks = {k: v for k, v in self.marks.items() if v > .001}
        self.update()

    # ------------------------------------------------------------- mover
    def at(self, q) -> tuple[int, str]:
        for i in range(len(self.view.doc["tracks"])):
            if self.strip(i).contains(QPointF(q)):
                pad = 5 if self.view.mode() == "touch" else 2
                return i, next((k for k, r in self.parts(i).items() if k != "meter" and r.adjusted(-pad, -pad, pad, pad).contains(QPointF(q))), "")
        return -1, ""

    @staticmethod
    def value_at(k: str, r: QRectF, q) -> float:
        if k == "fader":                                        # a tres cuartos, tal cual; arriba del todo, el doble
            f = 1 - max(0.0, min(1.0, (q.y() - r.y() - 9) / (r.height() - 18)))
            return round((f / .75) ** 2 if f <= .75 else 1 + (f - .75) * 4, 3)
        f = max(0.0, min(1.0, (q.x() - r.x() - 6) / (r.width() - 12)))
        if k == "pan":
            return 0.0 if abs(f - .5) < .04 else round(f * 2 - 1, 2)
        return round(f, 2)

    @staticmethod
    def place(v: float) -> float:
        return .75 * math.sqrt(v) if v <= 1 else .75 + (v - 1) / 4

    def mousePressEvent(self, e):
        self.view.setFocus()
        i, k = self.at(e.position())
        if i < 0:
            return
        t = self.view.doc["tracks"][i]
        self.view.choose(("head", t["id"]))
        if e.button() == Qt.RightButton:
            return self.view.song_menu(("head", t["id"]), e.globalPosition().toPoint())
        if k in ("mute", "solo"):
            return self.view.toggle(t["id"], k)
        if k:
            self.drag = (i, k)
            self.mouseMoveEvent(e)

    KEYS = {"fader": "volume", "pan": "pan", "room": "room"}

    def mouseMoveEvent(self, e):
        if not self.drag:
            self.setCursor(Qt.PointingHandCursor if self.at(e.position())[1] else Qt.ArrowCursor)
            return
        i, k = self.drag
        self.view.drag_track(self.KEYS[k], self.value_at(k, self.parts(i)[k], e.position()))

    def mouseReleaseEvent(self, _e):
        d, self.drag = self.drag, None
        if d:
            self.view.settle({"fader": "Volumen", "pan": "Izquierda o derecha", "room": "Sala"}[d[1]])

    def mouseDoubleClickEvent(self, e):
        i, k = self.at(e.position())
        if k in self.KEYS:
            self.drag = None
            self.view.ed.drop()
            self.view.set_track(**{self.KEYS[k]: {"fader": 1.0}.get(k, 0.0)})

    # ------------------------------------------------------------- pintar
    def _text(self, p, r, s, color, px=13, weight=500, align=Qt.AlignCenter) -> None:
        f = T.ui_font(T.UI_TEXT, px, weight)
        p.setFont(f)
        p.setPen(QColor(color))
        p.drawText(r, align, QFontMetricsF(f).elidedText(s, Qt.ElideRight, r.width()))

    def _meter(self, p, r: QRectF, v: float, color: str) -> None:
        """De −48 dB arriba, en escalones: ámbar cerca del tope, rojo si se pasa."""
        n = max(4, int(r.height() // 7))
        lit = 0 if v <= .004 else round(n * max(0.0, min(1.0, 1 + 20 * math.log10(v) / 48)))
        p.setPen(Qt.NoPen)
        for j in range(n):
            q = j / n
            c = T.DANGER if q >= .985 else T.WARN if q > .88 else color
            p.setBrush(QColor(c) if j < lit else QColor(T.SURFACE_4))
            p.drawRect(QRectF(r.x(), r.bottom() - (j + 1) * r.height() / n + 1, r.width(), r.height() / n - 2))

    def _bar(self, p, r: QRectF, name: str, value: str, a: float, b: float, ink) -> None:
        self._text(p, QRectF(r.x(), r.y(), r.width(), 16), name, T.TEXT_SOFT, 12.5, 500, Qt.AlignLeft | Qt.AlignVCenter)
        if r.width() > 130:
            self._text(p, QRectF(r.x() + 60, r.y(), r.width() - 60, 16), value, T.TEXT_STRONG, 12.5, 600, Qt.AlignRight | Qt.AlignVCenter)
        y, x = r.bottom() - 4, lambda f: r.x() + 6 + (r.width() - 12) * f
        p.setPen(QPen(QColor(T.EDGE_HOVER), 3, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(x(0), y), QPointF(x(1), y))
        if abs(a - b) > .005:
            p.setPen(QPen(ink, 3, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(x(a), y), QPointF(x(b), y))
        p.setPen(QPen(QColor(T.SURFACE), 1))
        p.setBrush(QColor(T.TEXT_STRONG))
        p.drawEllipse(QPointF(x(b), y), 6, 6)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        v, tone = self.view, self.view.tone()
        for i, t in enumerate(v.doc["tracks"]):
            r, c, on, z = self.strip(i), MS.color(t), t["id"] == v.tl.track, self.parts(i)
            ink = QColor(B.tone_of(tone))
            p.setPen(QPen(ink if on else QColor(T.LINE), 1.8 if on else 1))
            p.setBrush(mix(tone, T.SURFACE, .88) if on else QColor(T.SURFACE_2))
            p.drawPath(B.frame_path(r.adjusted(.5, .5, -.5, -.5), 10, 12))
            p.fillRect(QRectF(r.x() + 12, r.y() + 32, r.width() - 24, 3), QColor(c))
            p.drawPixmap(QPointF(r.x() + 12, r.y() + 7), B.task_icon(MS.icon(t), 20, c))
            self._text(p, QRectF(r.x() + 38, r.y() + 5, r.width() - 46, 24), v.track_name(t), T.TEXT_STRONG, 14, 600, Qt.AlignLeft | Qt.AlignVCenter)
            f = z["fader"]
            x, y0, h = f.center().x(), f.y() + 9, f.height() - 18
            p.setPen(QPen(QColor(T.SURFACE_4), 6, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(x, y0), QPointF(x, y0 + h))
            p.setPen(QPen(QColor(T.EDGE), 1))
            p.drawLine(QPointF(x - 14, y0 + h * .25), QPointF(x + 14, y0 + h * .25))       # tal cual
            self._meter(p, z["meter"], 0.0 if v.quiet(t) else self.marks.get(t["id"], 0.0), B.tone_of(c))
            y = y0 + h * (1 - self.place(t["volume"]))
            p.setPen(QPen(QColor(T.SURFACE), 1))
            p.setBrush(QColor(T.TEXT_STRONG))
            p.drawPath(B.cut_path(QRectF(x - 16, y - 9, 32, 18), 5))
            self._text(p, QRectF(r.x(), r.bottom() - LOW + 4, r.width(), 20), db(t["volume"]), T.TEXT_STRONG, 14, 600)
            self._bar(p, z["pan"], "Lado", side(t["pan"]), .5, (t["pan"] + 1) / 2, ink)
            self._bar(p, z["room"], "Sala", f"{round(t['room'] * 100)} %", 0, t["room"], ink)
            for k, s in (("mute", "M"), ("solo", "S")):
                fill = T.WARN if k == "mute" else tone
                p.setPen(QPen(QColor(T.LINE), 1))
                p.setBrush(QColor(fill if t[k] else T.SURFACE_3))
                p.drawRoundedRect(z[k], 7, 7)
                self._text(p, z[k], s, B.on_fill(fill) if t[k] else T.TEXT_SOFT, 13, 600)
        r = self.strip(len(v.doc["tracks"]))
        p.setPen(QPen(QColor(T.LINE), 1))
        p.setBrush(QColor(T.SURFACE_2))
        p.drawPath(B.frame_path(r.adjusted(.5, .5, -.5, -.5), 10, 12))
        self._text(p, QRectF(r.x() + 8, r.y() + 5, r.width() - 16, 24), "Todo", T.TEXT_STRONG, 14, 600)
        for k, dx in ((0, -14), (1, 4)):
            self._meter(p, QRectF(r.center().x() + dx, r.y() + TOP + 4, 12, r.height() - TOP - 60), self.marks.get("all" + str(k), 0.0), B.tone_of(tone))
        self._text(p, QRectF(r.x() + 6, r.bottom() - 46, r.width() - 12, 40), "Nunca pasa de −1 dB", T.TEXT_SOFT, 12.5, 500, Qt.AlignCenter | Qt.TextWordWrap)
        p.end()

"""Los dibujos pequeños de la pieza soldada: la sección de cada perfil, cómo se encuentran dos trozos, las placas, el cordón con su símbolo y el
reparto en barras. Todo pintado a mano con los colores de `theme.py`."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QToolTip, QWidget

import render_icons as RI
import theme as T
from forms import weld as W
from forms import weld_pick as WP
from forms_canvas import ACCENT
from forms_weld_canvas import LETTERS, SEAM

A, B = LETTERS[0], LETTERS[1]


def _pix(w: int, h: int):
    pm = QPixmap(w * 2, h * 2)
    pm.setDevicePixelRatio(2.0)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    return pm, p


def section(profile: dict, side: int = 26, color: str = T.TEXT_STRONG) -> QPixmap:
    """La sección tal como es, encajada; una pared muy fina se engorda para que se vea."""
    s = W.section(profile)
    pm, p = _pix(side, side)
    k = (side - 5) / max(s["w"], s["h"])
    path = QPainterPath()
    path.setFillRule(Qt.OddEvenFill)
    xs, ys = [q[0] for q in s["pts"]], [q[1] for q in s["pts"]]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    for lp in (s["pts"], *s["holes"]):
        path.addPolygon(QPolygonF([QPointF(side / 2 + (x - cx) * k, side / 2 - (y - cy) * k) for x, y in lp]))
        path.closeSubpath()
    p.setPen(QPen(QColor(color), 1.1))
    p.setBrush(QColor(color))
    p.drawPath(path)
    p.end()
    return pm


def _poly(p, pts, color) -> None:
    p.setPen(QPen(QColor(T.CHROME), 1))
    p.setBrush(QColor(color))
    p.drawPolygon(QPolygonF([QPointF(*q) for q in pts]))


@lru_cache(64)
def art(what: str) -> QPixmap:
    """`what`: miter, a, b, butt, cope · gusset, cap, foot · fillet, bead_butt."""
    pm, p = _pix(56, 42)
    if what == "miter":
        _poly(p, [(6, 6), (52, 6), (52, 18), (18, 18)], A)
        _poly(p, [(6, 6), (18, 18), (18, 38), (6, 38)], B)
    elif what == "a":
        _poly(p, [(6, 6), (52, 6), (52, 18), (6, 18)], A)
        _poly(p, [(6, 19), (18, 19), (18, 38), (6, 38)], B)
    elif what == "b":
        _poly(p, [(6, 6), (18, 6), (18, 38), (6, 38)], B)
        _poly(p, [(19, 6), (52, 6), (52, 18), (19, 18)], A)
    elif what == "butt":
        _poly(p, [(6, 6), (52, 6), (52, 18), (6, 18)], B)
        _poly(p, [(22, 19), (34, 19), (34, 38), (22, 38)], A)
    elif what == "cope":
        path = QPainterPath(QPointF(20, 38))
        path.lineTo(20, 16)
        path.quadTo(28, 25, 36, 16)
        path.lineTo(36, 38)
        path.closeSubpath()
        p.setPen(QPen(QColor(T.CHROME), 1))
        p.setBrush(QColor(A))
        p.drawPath(path)
        p.setBrush(QColor(B))
        p.drawEllipse(QRectF(17, 2, 22, 18))
    elif what == "gusset":
        _poly(p, [(6, 5), (52, 5), (52, 14), (6, 14)], T.EDGE_HOVER)
        _poly(p, [(6, 14), (15, 14), (15, 39), (6, 39)], T.EDGE_HOVER)
        _poly(p, [(15, 14), (38, 14), (15, 37)], ACCENT)
    elif what == "cap":
        _poly(p, [(6, 15), (44, 15), (44, 28), (6, 28)], T.EDGE_HOVER)
        _poly(p, [(45, 14), (49, 14), (49, 29), (45, 29)], ACCENT)
    elif what == "foot":
        _poly(p, [(22, 4), (34, 4), (34, 32), (22, 32)], T.EDGE_HOVER)
        _poly(p, [(11, 32), (45, 32), (45, 37), (11, 37)], ACCENT)
    elif what == "fillet":
        _poly(p, [(6, 29), (50, 29), (50, 37), (6, 37)], T.EDGE_HOVER)
        _poly(p, [(24, 5), (32, 5), (32, 29), (24, 29)], T.EDGE_HOVER)
        _poly(p, [(24, 18), (24, 29), (13, 29)], SEAM)
        _poly(p, [(32, 18), (32, 29), (43, 29)], SEAM)
    elif what == "bead_butt":
        _poly(p, [(5, 15), (26, 15), (26, 27), (5, 27)], T.EDGE_HOVER)
        _poly(p, [(30, 15), (51, 15), (51, 27), (30, 27)], T.EDGE_HOVER)
        _poly(p, [(24, 13), (32, 13), (29.5, 27), (26.5, 27)], SEAM)
    p.end()
    return pm


def draw_symbol(p: QPainter, x: float, y: float, s: dict, k: float = 1.0) -> None:
    """El símbolo de ISO 2553 (sistema A) con la punta de la flecha en (x, y): línea llena, la de trazos si es por un lado, y el triángulo o las dos
    rayas con su grosor a la izquierda y su largo a la derecha."""
    pen = QPen(QColor(T.TEXT_STRONG), 1.6 * k)
    p.setPen(pen)
    x0, y0 = x + 34 * k, y - 26 * k
    p.drawLine(QPointF(x, y), QPointF(x0, y0))
    p.setBrush(QColor(T.TEXT_STRONG))
    p.drawPolygon(QPolygonF([QPointF(x, y), QPointF(x + 9 * k, y - 3 * k), QPointF(x + 5 * k, y - 8 * k)]))
    p.drawLine(QPointF(x0, y0), QPointF(x0 + 128 * k, y0))
    if not s["both"]:
        p.setPen(QPen(QColor(T.TEXT_STRONG), 1.2 * k, Qt.DashLine))
        p.drawLine(QPointF(x0, y0 + 5 * k), QPointF(x0 + 128 * k, y0 + 5 * k))
    f = QFont(p.font())
    f.setPixelSize(round(13 * k))
    f.setBold(True)
    p.setFont(f)
    mx = x0 + 52 * k
    for side in ((-1, 1) if s["both"] else (-1,)):
        p.setPen(QPen(QColor(SEAM), 1.6 * k))
        if s["kind"] == "fillet":
            p.setBrush(Qt.NoBrush)
            p.drawPolygon(QPolygonF([QPointF(mx, y0), QPointF(mx, y0 + side * 14 * k), QPointF(mx + 14 * k, y0)]))
        else:
            for d in (0, 7):
                p.drawLine(QPointF(mx + d * k, y0), QPointF(mx + d * k, y0 + side * 14 * k))
        p.setPen(QColor(RI.STRONG))
        top = y0 - 19 * k if side < 0 else y0 + 3 * k
        p.drawText(QRectF(mx - 52 * k, top, 46 * k, 16 * k), Qt.AlignRight | Qt.AlignVCenter, s["size"])
        p.drawText(QRectF(mx + 20 * k, top, 80 * k, 16 * k), Qt.AlignLeft | Qt.AlignVCenter, s["text"])


class Symbol(QWidget):
    def __init__(self, s: dict):
        super().__init__()
        self.s = s
        self.setFixedHeight(66)
        self.setAccessibleName(f"{W.BEADS[s['kind']]}, {s['size']}, {s['text']}" + (", por los dos lados" if s["both"] else ""))

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(T.LINE), 1))
        p.setBrush(QColor(T.CHROME))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 10, 10)
        draw_symbol(p, max(12, self.width() / 2 - 92), 56, self.s)
        p.end()


def draw_bar(p: QPainter, r: QRectF, bar: float, b: dict, color_of, ink: str = T.CHROME, rest: str = T.EDGE) -> list[tuple]:
    """Una barra con sus trozos; devuelve [(rectángulo, letra, largo)]."""
    out, x, k = [], r.x(), r.width() / bar
    p.setPen(QPen(QColor(rest), 1))
    p.setBrush(QBrush(QColor(rest), Qt.BDiagPattern))
    p.drawRect(r)
    for letter, mm in b["pieces"]:
        q = QRectF(x, r.y(), max(1.0, mm * k), r.height())
        p.setPen(QPen(QColor(ink), 1))
        p.setBrush(QColor(color_of(letter)))
        p.drawRect(q)
        fm = p.fontMetrics()
        text = next((t for t in (f"{letter} · {WP.num(mm)}", letter) if fm.horizontalAdvance(t) + 6 < q.width()), "")
        p.setPen(QColor(T.CHROME))
        p.drawText(q, Qt.AlignCenter, text)
        out.append((q, letter, mm))
        x += (mm + b.get("kerf", 0)) * k
    return out


class Bars(QWidget):
    """«Cómo salen de las barras», una fila por barra."""
    ROW = 26

    def __init__(self, color_of):
        super().__init__()
        self.plan: list[dict] = []
        self.color_of = color_of
        self.at: list[tuple] = []
        self.setMouseTracking(True)

    def rows(self) -> list[tuple]:
        many = len(self.plan) > 1
        out = []
        for g in self.plan:
            if many and g["bars"]:
                out.append((g, None, 0))
            out += [(g, {**b, "kerf": g["kerf"]}, n) for n, b in enumerate(g["bars"], 1)]
        return out

    def show_plan(self, plan: list[dict]) -> None:
        self.plan = plan
        self.setFixedHeight(self.ROW * max(1, len(self.rows())))
        self.setAccessibleName("; ".join(f"Barra {n}: " + ", ".join(f"{k} {WP.num(v)}" for k, v in b["pieces"]) + f", sobran {WP.num(b['left'])} mm"
                                         for _g, b, n in self.rows() if b))
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(400, self.height())

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        f = QFont(p.font())
        f.setPixelSize(11)
        p.setFont(f)
        self.at = []
        for k, (g, b, n) in enumerate(self.rows()):
            y = k * self.ROW
            p.setPen(QColor(T.MUTED))
            if b is None:
                p.drawText(QRectF(0, y, self.width(), self.ROW), Qt.AlignVCenter, f"{g['size']} · {g['material']} · barra de {WP.num(g['bar'])} mm")
                continue
            p.drawText(QRectF(0, y, 56, self.ROW), Qt.AlignVCenter, f"Barra {n}")
            self.at += draw_bar(p, QRectF(58, y + 3, max(60, self.width() - 58 - 118), self.ROW - 7), g["bar"], b, self.color_of)
            p.setPen(QColor(T.TEXT_STRONG))
            p.drawText(QRectF(self.width() - 112, y, 112, self.ROW), Qt.AlignVCenter, f"sobran {WP.num(b['left'])} mm")
        p.end()

    def mouseMoveEvent(self, e) -> None:
        got = next(((k, v) for r, k, v in self.at if r.contains(e.position())), None)
        QToolTip.showText(e.globalPosition().toPoint(), f"{got[0]} · {WP.num(got[1])} mm" if got else "", self)

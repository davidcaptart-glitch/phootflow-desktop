"""El asa común de FORMS (lámina `forms_arrastrar.png`): un punto blanco donde se puede tirar; con el ratón encima, un aro y dos flechas; cogida, llena y con la
medida que se puede escribir. Si no cabe, en rojo y con el motivo. La pinta igual quien la necesite: el croquis abierto y las operaciones."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainterPath, QPen, QPolygonF

import settings_link as SL
import render_icons as RI
import theme as T

R, HELD = 6.0, 12.0                                            # radio en reposo y cogida, en px
REACH = 14                                                     # px a los que se coge


def _arrow(p, at: QPointF, u, r: float, color) -> None:
    """Dos flechas a los lados, en la dirección `u` de la pantalla."""
    n = (-u[1], u[0])
    for s in (1, -1):
        tip, back = r + 13, r + 5
        tri = QPolygonF([QPointF(at.x() + s * u[0] * a + n[0] * b, at.y() + s * u[1] * a + n[1] * b) for a, b in ((tip, 0), (back, 6), (back, -6))])
        p.setPen(QPen(QColor(T.CHROME), 3.0))
        p.setBrush(QColor(color))
        p.drawPolygon(tri)
        p.setPen(Qt.NoPen)
        p.drawPolygon(tri)


def _ring(p, at: QPointF, r: float, a0: float, color) -> None:
    """Para girar: un arco con sus dos puntas en vez de dos flechas."""
    box = QRectF(at.x() - r - 9, at.y() - r - 9, 2 * (r + 9), 2 * (r + 9))
    p.setBrush(Qt.NoBrush)
    for c, w in ((T.CHROME, 5.0), (color, 2.4)):
        p.setPen(QPen(QColor(c), w))
        q = QPainterPath()
        q.arcMoveTo(box, a0 - 60)
        q.arcTo(box, a0 - 60, 120)
        p.drawPath(q)


def paint(p, at, color, state: str = "", dirs=(), bad: bool = False) -> None:
    """`state`: "" en reposo, "over" con el ratón encima, "held" cogida. `dirs` = direcciones de pantalla en las que tira; "turn" = gira."""
    q = QPointF(float(at[0]), float(at[1]))
    col = T.DANGER_TEXT if bad else color
    r = HELD if state == "held" else R
    if state:
        if dirs == "turn":
            _ring(p, q, r, 90, col)
        else:
            for u in dirs:
                k = math.hypot(*u)
                if k > 1e-6:
                    _arrow(p, q, (float(u[0]) / k, float(u[1]) / k), r + (0 if state == "held" else 2), col)
    p.setPen(QPen(QColor(T.CHROME), 5.0))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(q, r, r)
    p.setPen(QPen(QColor(col if state else T.CHROME), 2.6 if state else 1.4))
    p.setBrush(QColor(col if state == "held" else RI.STRONG))
    p.drawEllipse(q, r, r)
    p.setBrush(Qt.NoBrush)


def label(p, w: float, h: float, at, text: str, color, sub: str = "", why: str = "") -> None:
    """La medida al lado del asa cogida; debajo, el paso del imán o por qué no cabe."""
    lines = [("▲ " if why else "") + text] + ([SL.tr(why)] if why else [sub] if sub else [])
    col = T.DANGER_TEXT if why else color
    old = p.font()
    big = p.font()
    big.setBold(True)
    big.setPixelSize(15)
    p.setFont(big)
    wide = p.fontMetrics().horizontalAdvance(lines[0]) + 22
    p.setFont(old)
    if len(lines) > 1:
        wide = max(wide, p.fontMetrics().horizontalAdvance(lines[1]) + 22)
    high = 28 + (18 if len(lines) > 1 else 0)
    x = min(max(float(at[0]) + 26, 4), w - wide - 4)
    y = min(max(float(at[1]) - high - 16, 4), h - high - 4)
    box = QRectF(x, y, wide, high)
    p.setPen(QPen(QColor(col), 1.8))
    p.setBrush(QColor(T.CHROME))
    p.drawRoundedRect(box, 7, 7)
    p.setFont(big)
    p.setPen(QColor(RI.STRONG))
    p.drawText(QRectF(x, y, wide, 28), Qt.AlignCenter, lines[0])
    p.setFont(old)
    if len(lines) > 1:
        p.setPen(QColor(T.DANGER_TEXT if why else T.TEXT_SOFT))
        p.drawText(QRectF(x, y + 24, wide, 18), Qt.AlignCenter, lines[1])
    p.setBrush(Qt.NoBrush)


def before(canvas, p, cam, w, h) -> None:
    """La pieza de antes, a rayas blancas, mientras se tira."""
    if canvas.shown and len(canvas.shown.lines) <= 400:
        canvas.many(p, cam, w, h, canvas.shown.lines, T.CHROME, 3.4)
        canvas.many(p, cam, w, h, canvas.shown.lines, RI.STRONG, 1.2, Qt.DashLine)

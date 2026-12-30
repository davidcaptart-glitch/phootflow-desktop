"""PORTRAIT STUDIO: el dibujo de cada toma (Qt): un marco con su proporción y, dentro, cuánto se ve de la persona.

El modelo no guarda qué foto es de cada toma, así que la ficha enseña lo que hay que conseguir. El plano sale del título con
las palabras de siempre («primer plano», «cuerpo entero», «perfil»…); si no dice ninguno, plano medio."""
from __future__ import annotations

import re
import unicodedata

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap

import theme

# plano -> (palabras, alto de la cabeza y hueco encima, en partes del alto del marco); manda el primero que aparezca
PLANS = (("eyes", r"ojos|labios|maquillaje", 1.5, -.34), ("detail", r"detalle|manos|joya|zapato", .95, -.62),
         ("group", r"todos|juntos|familia|hermanos|grupo|equipo", .2, .2), ("pair", r"pareja|padres|abuelos|novios", .26, .16),
         ("profile", r"perfil|silueta", .46, .14), ("full", r"cuerpo entero|de pie|look completo", .115, .08),
         ("wide", r"entorno|ambiente|puesto de trabajo|localizacion|paisaje|amplio|editorial horizontal", .1, .2),
         ("knee", r"americano|tres cuartos de cuerpo", .165, .08), ("half", r"medio|cintura|brazos", .27, .1),
         ("head", r"headshot|primer plano|primerisimo|cara|rostro|busto", .47, .13))
SIZE = 320, 180


def plan_of(title: str) -> str:
    t = "".join(c for c in unicodedata.normalize("NFD", title.lower()) if not unicodedata.combining(c))
    return next((k for k, words, *_ in PLANS if re.search(rf"\b(?:{words})", t)), "half")


def _person(p: QPainter, x: float, top: float, head: float, color: QColor, side: bool = False) -> None:
    """Una persona de frente o de perfil: `head` = alto de la cabeza; mide siete cabezas y media, como manda el dibujo."""
    w = head * .76
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawEllipse(QRectF(x - w / 2, top, w, head))
    if side:                                                   # la nariz dice hacia dónde mira
        n = QPainterPath(QPointF(x + w * .42, top + head * .4))
        n.lineTo(x + w * .68, top + head * .62)
        n.lineTo(x + w * .4, top + head * .68)
        p.drawPath(n)
    sh, y = head * (.62 if side else .98), top + head * 1.24
    p.drawRect(QRectF(x - w * .24, top + head * .8, w * .48, head * .6))
    body = QPainterPath(QPointF(x - w * .22, y - head * .06))
    body.cubicTo(x - sh, y, x - sh * 1.02, y + head * .1, x - sh * 1.05, y + head * .7)
    body.lineTo(x - sh * .98, y + head * 2.6)
    body.lineTo(x - sh * .66, y + head * 2.6)
    body.lineTo(x - sh * .6, y + head * 6.1)
    body.lineTo(x - sh * .1, y + head * 6.1)
    body.lineTo(x, y + head * 3)
    body.lineTo(x + sh * .1, y + head * 6.1)
    body.lineTo(x + sh * .6, y + head * 6.1)
    body.lineTo(x + sh * .66, y + head * 2.6)
    body.lineTo(x + sh * .98, y + head * 2.6)
    body.lineTo(x + sh * 1.05, y + head * .7)
    body.cubicTo(x + sh * 1.02, y + head * .1, x + sh, y, x + w * .22, y - head * .06)
    p.drawPath(body)


@theme.picture
def pixmap(key: str) -> QPixmap:
    """`key` = «proporción|título»."""
    ratio, _, title = key.partition("|")
    try:
        a, b = (float(x) for x in ratio.split(":"))
        k = min(2.4, max(.42, a / b))
    except (ValueError, ZeroDivisionError):
        k = .8
    kind = plan_of(title)
    _k, _words, head, gap = next(x for x in PLANS if x[0] == kind)
    W, H = SIZE
    h = min(H - 8.0, (W - 8) / k)
    r = QRectF((W - h * k) / 2, (H - h) / 2, h * k, h)
    pm = QPixmap(W, H)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    room = QPainterPath()
    room.addRoundedRect(r, 8, 8)
    p.fillPath(room, QColor(theme.SURFACE_3))
    p.setClipPath(room)
    ink, back = QColor(theme.MUTED), QColor(theme.FAINT)
    room_c = QColor(theme.SURFACE_3)                             # más apagado, pero liso: transparente se ven las piezas
    back = QColor(*(round(f * .5 + g * .5) for f, g in zip(back.getRgb()[:3], room_c.getRgb()[:3])))
    x, top, hd = r.center().x(), r.top() + h * gap, h * head
    if kind == "group":
        for dx, s, c in ((-.3, .9, back), (.3, .9, back), (-.11, 1, ink), (.13, .72, ink)):
            _person(p, x + r.width() * dx, r.top() + h * (gap + (1 - s) * .5), hd * s, c)
    elif kind == "pair":
        _person(p, x + r.width() * .15, top, hd, back)
        _person(p, x - r.width() * .15, top + h * .05, hd, ink)
    else:
        _person(p, r.left() + r.width() / 3 if kind == "wide" else x, top, hd, ink, kind == "profile")
        if kind == "eyes":
            p.setBrush(QColor(theme.SURFACE_3))
            for s in (-1, 1):
                p.drawEllipse(QPointF(x + s * hd * .15, r.top() + h * .36), hd * .075, hd * .035)
            p.drawEllipse(QPointF(x, r.top() + h * .76), hd * .12, hd * .04)
        if kind == "wide":
            p.fillRect(QRectF(r.left(), r.bottom() - h * .07, r.width(), h * .07), back)
    p.setClipping(False)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(theme.FAINT), 3))
    p.drawPath(room)
    p.end()
    return pm

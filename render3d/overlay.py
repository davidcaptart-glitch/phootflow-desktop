"""Lo que el visor común pinta encima de la escena con QPainter: el asa, sus guías, las medidas y el cubo de orientación."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF, QTransform

import theme as T
from render3d import gizmo as GZ
from render3d import shots as SH

COLORS = {"x": QColor("#E5484D"), "y": QColor("#52B65B"), "z": QColor("#4C86EE")}       # los de los ejes del suelo
CUBE = 38.0                                  # medio lado del cubo, en px
CORNER = 64.0                                # su centro, desde la esquina de arriba a la derecha
FACES = {"right": (0, 1, "Derecha"), "left": (0, -1, "Izquierda"), "top": (1, 1, "Arriba"), "bottom": (1, -1, "Abajo"),
         "front": (2, 1, "Frente"), "back": (2, -1, "Detrás")}
# u y v (a la derecha y hacia arriba) de cada cara vista desde fuera
_UV = {"right": ((0, 0, -1), (0, 1, 0)), "left": ((0, 0, 1), (0, 1, 0)), "top": ((1, 0, 0), (0, 0, -1)),
       "bottom": ((1, 0, 0), (0, 0, 1)), "front": ((1, 0, 0), (0, 1, 0)), "back": ((-1, 0, 0), (0, 1, 0))}


def _poly(q) -> QPolygonF:
    return QPolygonF([QPointF(float(a), float(b)) for a, b in q])


def cube_faces(cam, w: int, h: int) -> list[tuple[str, np.ndarray, float]]:
    """[(vista, cuatro esquinas en px, cuánto mira hacia aquí)] de las caras que se ven, o nada si no cabe."""
    if w < 260 or h < 200:
        return []
    ax, c, out = cam.axes(), np.array([w - CORNER, CORNER]), []
    for name, (i, s, _t) in FACES.items():
        n = np.eye(3)[i] * s
        front = float(ax[2] @ n)
        if front > 0.02:
            u, v = (np.array(k, float) for k in _UV[name])
            p = np.array([n - u + v, n + u + v, n + u - v, n - u - v]) @ ax.T * (CUBE / 1.3)
            out.append((name, c + p[:, :2] * [1, -1], front))
    return sorted(out, key=lambda f: f[2])


def cube_hit(cam, w: int, h: int, x: float, y: float) -> str | None:
    for name, q, _f in reversed(cube_faces(cam, w, h)):
        if _poly(q).containsPoint(QPointF(x, y), Qt.OddEvenFill):
            return name
    return None


def _cube(p: QPainter, cam, w: int, h: int) -> None:
    f = QFont(p.font())
    f.setPixelSize(21)
    f.setBold(True)
    for name, q, front in cube_faces(cam, w, h):
        fill = QColor(T.SURFACE_2)
        fill = fill.lighter(round(110 + 60 * front))
        fill.setAlpha(225)
        p.setPen(QPen(QColor(T.EDGE_HOVER), 1))
        p.setBrush(fill)
        p.drawPolygon(_poly(q))
        if front > 0.3:                                # de canto no se lee
            tr = QTransform()
            if QTransform.quadToQuad(_poly([(0, 0), (100, 0), (100, 100), (0, 100)]), _poly(q), tr):
                p.save()
                p.setTransform(tr, True)
                p.setFont(f)
                p.setPen(QColor(T.TEXT))
                p.drawText(QRectF(0, 0, 100, 100), Qt.AlignCenter, FACES[name][2])
                p.restore()


def _label(p: QPainter, at: QPointF, text: str, w: int, h: int) -> None:
    fm = p.fontMetrics()
    r = QRectF(at.x() + 14, at.y() + 12, fm.horizontalAdvance(text) + 14, fm.height() + 6)
    r.moveLeft(max(2.0, min(r.left(), w - r.width() - 2)))
    r.moveTop(max(2.0, min(r.top(), h - r.height() - 2)))
    bg = QColor(T.SURFACE_2)
    bg.setAlpha(235)
    p.setPen(QPen(QColor(T.EDGE_HOVER), 1))
    p.setBrush(bg)
    p.drawRoundedRect(r, 5, 5)
    p.setPen(QColor(T.TEXT))
    p.drawText(r, Qt.AlignCenter, text)


def _gizmo(p: QPainter, hs: list[dict], tool: str, hot: str | None) -> None:
    for o in hs:
        c = QColor(T.TEXT) if o["id"] == "all" else COLORS[o["id"]] if o["id"] in COLORS else COLORS[({*"xyz"} - {*o["id"]}).pop()]
        if hot == o["id"]:
            c = QColor("#FFD23F")
        pen, q = QPen(c, 3 if o["kind"] == "line" else 2.4), o["pts"]
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        if o["kind"] == "ring":
            for i in range(len(q) - 1):
                if o["front"][i] and o["front"][i + 1]:
                    p.drawLine(QPointF(*map(float, q[i])), QPointF(*map(float, q[i + 1])))
        elif o["kind"] == "quad":
            fill = QColor(c)
            fill.setAlpha(90)
            p.setPen(QPen(c, 1))
            p.setBrush(fill)
            p.drawPolygon(_poly(q))
        elif o["kind"] == "dot":
            p.setPen(QPen(QColor(T.BG), 1))
            p.setBrush(c)
            p.drawEllipse(QPointF(*map(float, q[0])), 5, 5)
        else:
            a, b = q
            p.drawLine(QPointF(*map(float, a)), QPointF(*map(float, b)))
            d = (b - a) / max(np.linalg.norm(b - a), 1e-9)
            n = np.array([-d[1], d[0]])
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawPolygon(_poly([b + d * 12, b + n * 6, b - n * 6] if tool == "move" else [b + n * 5 + d * 5, b - n * 5 + d * 5, b - n * 5 - d * 5, b + n * 5 - d * 5]))


def _guides(p: QPainter, d: GZ.Drag, cam, w: int, h: int) -> None:
    p.setPen(QPen(QColor(T.ACCENT), 1, Qt.DashLine))
    reach = GZ.mm_per_px(cam, h, d.at) * max(w, h)
    for i, v in d.guides:
        c = d.at + d.ax @ d.amount
        c = c + d.ax[:, i] * (v - d.ax[:, i] @ c)
        for j in range(3):
            if j != i:
                e = d.ax[:, j] * reach
                q, ok = GZ.project(cam, w, h, [c - e, c + e])
                if ok.all():
                    p.drawLine(QPointF(*map(float, q[0])), QPointF(*map(float, q[1])))


def _frame(p: QPainter, size, w: int, h: int, thirds: bool, clear=(0, 0)) -> None:
    """El encuadre de la toma: lo de fuera, atenuado."""
    r = QRectF(*SH.frame_rect(w, h, size, clear=clear))
    out = QPainterPath()
    out.addRect(QRectF(0, 0, w, h))
    out.addRect(r)
    p.fillPath(out, QColor(0, 0, 0, 120))
    if thirds:
        p.setPen(QPen(QColor(255, 255, 255, 70), 1))
        for a, b, c, d in SH.thirds(r.x(), r.y(), r.width(), r.height()):
            p.drawLine(QPointF(a, b), QPointF(c, d))
    p.setPen(QPen(QColor(255, 255, 255, 200), 1))
    p.setBrush(Qt.NoBrush)
    p.drawRect(r)


def paint(p: QPainter, v) -> None:
    """Todo lo de encima, vista por vista (`v` = el `SceneViewer`)."""
    p.setRenderHint(QPainter.Antialiasing)
    f = QFont(p.font())
    f.setPixelSize(12)
    p.setFont(f)
    for i, (x, y, w, h) in v.layout3d.rects(v.width(), v.height()).items():
        cam = v.layout3d.cams[i]
        p.save()
        p.setClipRect(x, y, w, h)
        p.translate(x, y)
        if v.shot and i == v.layout3d.main and not cam.ortho:
            _frame(p, v.shot["size"], w, h, v.thirds, v.clear)
        d, mine = v._drag, v._press and v._press.get("pane") == i
        if v._live and d.guides:
            _guides(p, d, cam, w, h)
        hs = v.handles(i)
        _gizmo(p, hs, v.tool, d.handle if v._live else None)
        if hs and d is not None and (v._text or (v._live and mine)) and i == v.layout3d.active:
            at, ok = GZ.project(cam, w, h, v.pivot())
            if ok[0]:
                _label(p, QPointF(*map(float, at[0])), (v._text + "▏") if v._text else d.text(), w, h)
        if v.points:
            q, ok = GZ.project(cam, w, h, v.points)
            if ok.all():
                pts = [QPointF(*map(float, k)) for k in q]
                p.setPen(QPen(QColor(T.ACCENT), 1.6))
                p.setBrush(QColor(T.BG))
                if len(pts) == 2:
                    p.drawLine(*pts)
                for k in pts:
                    p.drawEllipse(k, 3.5, 3.5)
                if len(pts) == 2:
                    _label(p, (pts[0] + pts[1]) / 2, GZ.show(float(np.linalg.norm(v.points[1] - v.points[0]))), w, h)
        if v.around_point is not None:                 # alrededor de qué se gira
            q, ok = GZ.project(cam, w, h, [v.around_point])
            if ok[0]:
                c = QPointF(*map(float, q[0]))
                p.setBrush(Qt.NoBrush)
                for color, wide in ((T.BG, 4.0), (T.ACCENT, 1.8)):
                    p.setPen(QPen(QColor(color), wide))
                    p.drawEllipse(c, 6, 6)
                    p.drawPoint(c)
        if v.cube and not cam.ortho:
            p.translate(-v.cube_off[0], v.cube_off[1])
            _cube(p, cam, w, h)
        p.restore()

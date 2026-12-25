"""Lienzo para retocar un recorte a mano (`cutout_edit.MaskEditor`), pensado también para una tableta con lápiz.

- Pincel que añade o quita (Alt cambia mientras se pulsa; la goma o el botón del lápiz quitan), con tamaño, dureza y
  presión del lápiz (interruptor y curva de `draw.input`, por `draw.qt_input`). Modos: normal, «pegado al borde»,
  «pelo» y duro (píxel a píxel).
- Lazo (bordes rectos) y «Tocar» (una persona, balón u objeto entra o sale entero).
- Rueda = acercar hasta el píxel; barra espaciadora o botón central = mover; con el dedo: dos dedos mueven y amplían,
  un dedo no pinta (la mano apoyada no cuenta).
- Fondos: cancha, blanco, negro, color vivo o lo quitado en rojo sobre la foto; mantener «O» = la foto original.
- Repinta solo el rectángulo que cambia, a la resolución con que se trabaja."""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

import cutout_edit as CE

BACKS = ("court", "white", "black", "vivid", "red")
BACK_NAMES = {"court": "Cancha", "white": "Blanco", "black": "Negro", "vivid": "Color vivo", "red": "Rojo sobre la foto"}
BRUSH, LASSO, TOUCH = "brush", "lasso", "touch"


def pressure_factor(pressure: float) -> float:
    """Cuánto del radio pinta el lápiz con esa presión (0..1): común a los pinceles de recorte."""
    return 0.25 + 0.75 * max(0.0, min(1.0, float(pressure)))


class BrushCanvas(QWidget):
    changed = Signal()                     # algo del recorte cambió (para habilitar deshacer, contar…)
    view_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WA_AcceptTouchEvents, True)
        self.setAttribute(Qt.WA_TabletTracking, True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(320, 240)
        self.ed: CE.MaskEditor | None = None
        self.mode = CE.ADD
        self.kind = CE.PLAIN
        self.tool = BRUSH
        self.size_px = 30.0                # radio en píxeles de la pantalla
        self.hardness = 0.75
        self.use_pressure = True
        self.back = "court"
        self.show_original = False
        self.scale, self.off = 1.0, QPointF(0, 0)
        self._img = self._comp = None
        self._bg = None
        self._last = None                  # último punto del trazo (imagen) y su radio y fuerza
        self._panning = None
        self._space = False
        self._alt = False
        self._pen_near = False
        self._lasso: list[tuple[float, float]] = []
        self._cursor = None
        self._touch0 = None
        self._input = None
        try:
            from draw.qt_input import TabletInput
            self._input = TabletInput()
        except Exception:                  # noqa: BLE001 - sin el motor de dibujo, la presión tal cual
            self._input = None

    # ------------------------------------------------------------------ datos
    def set_editor(self, ed: CE.MaskEditor):
        self.ed = ed
        h, w = ed.h, ed.w
        self._rgb = ed.rgb
        self._orig = QImage(np.ascontiguousarray(ed.rgb).data, w, h, w * 3, QImage.Format_RGB888).copy()
        self._comp_arr = np.zeros((h, w, 4), np.uint8)
        self._comp_arr[..., 3] = 255
        self._make_bg()
        self.refresh(clean=True)
        self.fit()

    def _make_bg(self):
        h, w = self.ed.h, self.ed.w
        if self.back == "court":
            import cv2
            import champions as CH
            s = min(1.0, 900 / max(w, h))
            small = CH.paint(max(2, int(w * s)), max(2, int(h * s)), "basket")
            bg = cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)
        elif self.back == "poster" and getattr(self, "poster_bg", None) is not None:
            bg = self.poster_bg                      # el cartel detrás, solo para ver: no se guarda en nada
        elif self.back == "red":
            bg = (self._rgb.astype(np.float32) * 0.45 + np.array([235, 20, 30], np.float32) * 0.55).astype(np.uint8)
        else:
            c = {"white": (255, 255, 255), "black": (0, 0, 0), "vivid": (255, 0, 255)}.get(self.back, (0, 0, 0))
            bg = np.empty((h, w, 3), np.uint8)
            bg[:] = c
        self._bg = bg

    def set_back(self, back: str):
        self.back = back
        if self.ed is not None:
            self._make_bg()
            self.refresh()

    def refresh(self, box=None, clean: bool = True):
        """Recompone (todo o solo `box`) con el fondo elegido. `clean`: sin el cerco de color del fondo viejo en el
        borde (como saldrá al aplicar); mientras se pinta no, para ir rápido: se limpia al soltar."""
        if self.ed is None:
            return
        if box is None:
            box = (0, 0, self.ed.w, self.ed.h)
        x0, y0, x1, y1 = box
        a = self.ed.alpha(box)[..., None]
        fg = self._rgb[y0:y1, x0:x1].astype(np.float32)
        if clean:
            import group_cutout as GC
            sig = max(2.0, max(self.ed.w, self.ed.h) / 300.0)
            p = int(sig * 4)
            X0, Y0, X1, Y1 = max(0, x0 - p), max(0, y0 - p), min(self.ed.w, x1 + p), min(self.ed.h, y1 + p)
            dc = GC.decontaminate(self._rgb[Y0:Y1, X0:X1], self.ed.alpha((X0, Y0, X1, Y1)), sig)
            fg = dc[y0 - Y0:y1 - Y0, x0 - X0:x1 - X0].astype(np.float32)
        out = fg * a + self._bg[y0:y1, x0:x1].astype(np.float32) * (1 - a)
        o = np.clip(out + 0.5, 0, 255).astype(np.uint8)
        self._comp_arr[y0:y1, x0:x1, 0] = o[..., 2]       # BGRA para Format_RGB32
        self._comp_arr[y0:y1, x0:x1, 1] = o[..., 1]
        self._comp_arr[y0:y1, x0:x1, 2] = o[..., 0]
        self._comp = QImage(self._comp_arr.data, self.ed.w, self.ed.h, self.ed.w * 4, QImage.Format_RGB32)
        self.update()

    # ------------------------------------------------------------------ vista
    def fit(self):
        if self.ed is None:
            return
        s = min(self.width() / self.ed.w, self.height() / self.ed.h) * 0.98
        self.scale = max(1e-3, s)
        self.off = QPointF((self.width() - self.ed.w * s) / 2, (self.height() - self.ed.h * s) / 2)
        self.update()
        self.view_changed.emit()

    def to_img(self, p) -> tuple[float, float]:
        return ((p.x() - self.off.x()) / self.scale, (p.y() - self.off.y()) / self.scale)

    def zoom_at(self, p: QPointF, f: float):
        s = min(40.0, max(0.02, self.scale * f))       # hasta ver cada píxel grande
        x, y = self.to_img(p)
        self.scale = s
        self.off = QPointF(p.x() - x * s, p.y() - y * s)
        self.update()
        self.view_changed.emit()

    def center_on(self, x: float, y: float, scale: float | None = None):
        if scale:
            self.scale = scale
        self.off = QPointF(self.width() / 2 - x * self.scale, self.height() / 2 - y * self.scale)
        self.update()
        self.view_changed.emit()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.ed is not None and e.oldSize().width() <= 0:
            self.fit()

    # ------------------------------------------------------------------ pintar
    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#05070F"))
        if self.ed is None:
            return
        p.setRenderHint(QPainter.SmoothPixmapTransform, self.scale < 2)
        r = QRectF(self.off.x(), self.off.y(), self.ed.w * self.scale, self.ed.h * self.scale)
        p.drawImage(r, self._orig if self.show_original else self._comp)
        if self._lasso:
            path = QPainterPath()
            pts = [QPointF(self.off.x() + x * self.scale, self.off.y() + y * self.scale) for x, y in self._lasso]
            path.moveTo(pts[0])
            for q in pts[1:]:
                path.lineTo(q)
            if self._cursor is not None:
                path.lineTo(self._cursor)
            p.setPen(QPen(QColor("#FFFFFF"), 1.5, Qt.DashLine))
            p.drawPath(path)
        if self._cursor is not None and self.tool == BRUSH:
            add = self._mode_now() == CE.ADD
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor("#33D17A" if add else "#FF4D4D"), 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(self._cursor, self.size_px, self.size_px)

    # ------------------------------------------------------------------ trazos
    def _mode_now(self, eraser: bool = False) -> str:
        m = self.mode
        if self._alt or eraser:
            m = CE.REMOVE if m == CE.ADD else CE.ADD if not eraser else CE.REMOVE
        return m

    def _radius_img(self, pressure: float) -> float:
        r = self.size_px / self.scale
        if self.use_pressure:
            r *= pressure_factor(pressure)
        return max(0.5, r)

    def _press(self, pos, pressure=1.0, eraser=False):
        if self.ed is None:
            return
        x, y = self.to_img(pos)
        if self.tool == TOUCH:
            box = self.ed.toggle_at(x, y)
            if box:
                self.refresh(box)
                self.changed.emit()
            return
        if self.tool == LASSO:
            self._lasso.append((x, y))
            self.update()
            return
        kind = self.kind
        hard = 1.0 if kind == "hard" else self.hardness
        self.ed.begin(self._mode_now(eraser), CE.PLAIN if kind == "hard" else kind)
        r = self._radius_img(pressure)
        box = self.ed.dab(x, y, r, hard, 1.0)
        self._last = (x, y, r, hard)
        if box:
            self.refresh(box, clean=False)

    def _move(self, pos, pressure=1.0):
        if self._last is None or self.ed is None:
            return
        x, y = self.to_img(pos)
        x0, y0, r0, hard = self._last
        r = self._radius_img(pressure)
        box = self.ed.line((x0, y0), (x, y), r0, hard, 1.0, 1.0, r)
        self._last = (x, y, r, hard)
        if box:
            self.refresh(box, clean=False)

    def _release(self):
        if self._last is None or self.ed is None:
            return
        self._last = None
        box = self.ed.end()
        if box:
            self.refresh(box, clean=True)
        self.changed.emit()

    def close_lasso(self, mode=None):
        if len(self._lasso) >= 3 and self.ed is not None:
            box = self.ed.lasso(self._lasso, mode or self._mode_now())
            if box:
                self.refresh(box)
            self.changed.emit()
        self._lasso = []
        self.update()

    def undo(self):
        if self.ed is not None:
            box = self.ed.undo()
            if box:
                self.refresh(box)
                self.changed.emit()

    def redo(self):
        if self.ed is not None:
            box = self.ed.redo()
            if box:
                self.refresh(box)
                self.changed.emit()

    # ------------------------------------------------------------------ eventos: ratón
    def mousePressEvent(self, e):
        if self._pen_near and e.source() != Qt.MouseEventNotSynthesized:
            return                           # el ratón que Windows saca del lápiz o del dedo
        if e.button() == Qt.MiddleButton or (e.button() == Qt.LeftButton and self._space):
            self._panning = (e.position(), QPointF(self.off))
            return
        if e.button() == Qt.LeftButton and e.source() == Qt.MouseEventNotSynthesized:
            self._press(e.position())
        elif e.button() == Qt.RightButton and self.tool == LASSO:
            self.close_lasso()

    def mouseMoveEvent(self, e):
        self._cursor = e.position()
        if self._panning is not None:
            p0, off0 = self._panning
            self.off = off0 + (e.position() - p0)
            self.view_changed.emit()
        elif e.buttons() & Qt.LeftButton and e.source() == Qt.MouseEventNotSynthesized:
            self._move(e.position())
        self.update()

    def mouseReleaseEvent(self, e):
        if self._panning is not None:
            self._panning = None
            return
        if e.button() == Qt.LeftButton:
            self._release()

    def mouseDoubleClickEvent(self, e):
        if self.tool == LASSO:
            self.close_lasso()

    def wheelEvent(self, e):
        self.zoom_at(e.position(), 1.2 ** (e.angleDelta().y() / 120))

    def leaveEvent(self, _e):
        self._cursor = None
        self.update()

    # ------------------------------------------------------------------ lápiz
    def tabletEvent(self, e):
        t = e.type()
        pos = e.position()
        pr = float(e.pressure())
        if self._input is not None:
            try:
                pr = self._input.pressure(e)
            except Exception:              # noqa: BLE001
                pass
        from draw.qt_input import is_eraser, buttons_mask
        eraser = is_eraser(e) or bool(buttons_mask(e))       # la goma o un botón del lápiz quitan
        self._cursor = pos
        self._pen_near = True
        if t == QEvent.TabletPress:
            if self._space:
                self._panning = (pos, QPointF(self.off))
            else:
                self._press(pos, pr, eraser)
        elif t == QEvent.TabletMove:
            if self._panning is not None:
                p0, off0 = self._panning
                self.off = off0 + (pos - p0)
                self.view_changed.emit()
            elif e.buttons() or pr > 0:
                self._move(pos, pr)
        elif t == QEvent.TabletRelease:
            self._panning = None
            self._release()
        self.update()
        e.accept()

    def event(self, e):
        t = e.type()
        if t in (QEvent.TabletEnterProximity,):
            self._pen_near = True
        elif t == QEvent.TabletLeaveProximity:
            self._pen_near = False
        elif t in (QEvent.TouchBegin, QEvent.TouchUpdate, QEvent.TouchEnd):
            self._touch(e)
            return True
        return super().event(e)

    # ------------------------------------------------------------------ dedos: dos para mover y ampliar
    def _touch(self, e):
        pts = [p for p in e.points()]
        if len(pts) < 2 or e.type() == QEvent.TouchEnd:
            self._touch0 = None                # un dedo (o la mano) no pinta
            e.accept()
            return
        a, b = pts[0].position(), pts[1].position()
        mid = (a + b) / 2
        dist = math.hypot(a.x() - b.x(), a.y() - b.y())
        if self._touch0 is None:
            self._touch0 = (mid, dist, self.scale, QPointF(self.off), self.to_img(mid))
        else:
            m0, d0, s0, off0, img0 = self._touch0
            s = min(40.0, max(0.02, s0 * dist / max(1.0, d0)))
            self.scale = s
            self.off = QPointF(mid.x() - img0[0] * s, mid.y() - img0[1] * s)
            self.update()
            self.view_changed.emit()
        e.accept()

    def tablet_gesture(self, point: QPointF, dx: float, dy: float, factor: float) -> bool:
        """Dos dedos desde el puente de la tableta: mover (dx, dy en píxeles de pantalla) y ampliar `factor`
        alrededor de `point`."""
        if self.ed is None:
            return False
        self.off = QPointF(self.off.x() + dx, self.off.y() + dy)
        if factor and abs(factor - 1.0) > 1e-4:
            self.zoom_at(QPointF(point), float(factor))
        else:
            self.update()
            self.view_changed.emit()
        return True

    # ------------------------------------------------------------------ teclado
    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key_Space and not e.isAutoRepeat():
            self._space = True
        elif k == Qt.Key_Alt:
            self._alt = True
            self.update()
        elif k == Qt.Key_O and not e.isAutoRepeat():
            self.show_original = True
            self.update()
        elif k in (Qt.Key_Return, Qt.Key_Enter) and self.tool == LASSO:
            self.close_lasso()
        elif k == Qt.Key_Escape and self._lasso:
            self._lasso = []
            self.update()
        elif k == Qt.Key_BracketLeft:
            self.size_px = max(1.0, self.size_px / 1.2)
            self.update()
        elif k == Qt.Key_BracketRight:
            self.size_px = min(400.0, self.size_px * 1.2)
            self.update()
        else:
            super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        k = e.key()
        if k == Qt.Key_Space and not e.isAutoRepeat():
            self._space = False
        elif k == Qt.Key_Alt:
            self._alt = False
            self.update()
        elif k == Qt.Key_O and not e.isAutoRepeat():
            self.show_original = False
            self.update()
        else:
            super().keyReleaseEvent(e)

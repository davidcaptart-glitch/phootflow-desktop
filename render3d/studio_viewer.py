"""El visor de RENDER: el común (`render3d.viewer`) con lo suyo encima.

- **Vista en vivo:** cuando se deja de tocar, la imagen de verdad (`render3d.still`) con pocas muestras tapa el visor; al
  mover algo vuelve la vista rápida. La exposición medida se usa en las dos.
- **Luces:** se ven como su forma, se eligen con un clic y se arrastran alrededor de lo que se fotografía, siempre mirándolo.
- **Modos de un clic** (`mode`): «paint» pone un material, «dropper» lo copia y «focus» enfoca ahí; con «shine» la luz sigue al cursor. El módulo decide qué hace.
- **Zona** (modo «region»): se arrastra un recuadro sobre el encuadre de la toma; un clic la quita. Con zona, la vista en vivo
  solo pinta esa parte.
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF

import brand_icons as BI
import theme as T
from render3d import gizmo as GZ
from render3d import lights as LT
from render3d import plate as PL
from render3d import scene as SC
from render3d import shots as SH
from render3d import still as ST
from render3d.camera import look_at
from render3d.viewer import DRAG, SceneViewer

ACCENT = BI.ACCENT["render"]
WAIT = 260                                   # ms sin tocar nada antes de la vista en vivo
SAMPLES = 72
MODES = ("paint", "dropper", "focus", "region", "shine")


def light_corners(li: dict, at) -> np.ndarray:
    """Las cuatro esquinas de una luz de área en el mundo."""
    d = np.asarray(li["dir"], float)
    d = d / np.linalg.norm(d)
    x, y, _z = look_at(-d, np.zeros(3), (0, 1, 0) if abs(d[1]) < 0.95 else (0, 0, 1))[:3, :3]
    a, b = x * li["size"][0] / 2, y * li["size"][1] / 2
    return np.array([at - a - b, at + a - b, at + a + b, at - a + b])


class StudioViewer(SceneViewer):
    cad = True
    hitWith = Signal(str, object)            # (modo, lo tocado)
    shineAt = Signal(object, object, bool)   # (lo tocado, hacia dónde se mira, si ya se ha soltado)
    lightPicked = Signal(str)
    lightMoved = Signal(str, bool)           # (luz, ¿ya se ha soltado?)
    regionDrawn = Signal(object)             # [x0, y0, x1, y1] en partes del encuadre, o None = quitarla
    escaped = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.r.opts["tone"] = "neutral"
        self.mode = ""
        self.live = True
        self.shot_like: dict | None = None   # exposición, tono y diafragma de la toma, también fuera de la cámara
        self.show_lights = False
        self.note = ""                       # se lee siempre abajo a la izquierda de lo que se ve
        self.light = ""                      # la elegida
        self._grab_light: dict | None = None
        self._shine: tuple | None = None     # lo último tocado con «shine»
        self._band: list | None = None       # la zona que se está arrastrando: [x0, y0, x1, y1] del encuadre
        self._live_img: QImage | None = None
        self._live_rect = QRectF()
        self.cameraChanged.connect(lambda _i: self.touch())
        self.layoutChanged.connect(self.touch)
        self._timer = QTimer(self, interval=WAIT, singleShot=True, timeout=self._make_live)

    # --- vista en vivo
    def touch(self) -> None:
        """Algo ha cambiado: fuera la imagen de antes y a esperar."""
        self._live_img = None
        self._timer.start()
        self.update()

    def set_live(self, on: bool) -> None:
        self.live = bool(on)
        self.touch()

    def set_scene(self, sc, refit=True) -> None:
        super().set_scene(sc, refit)
        self.touch()

    def set_shot(self, shot) -> None:
        super().set_shot(shot)
        self.touch()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.touch()

    def _seen(self) -> tuple[dict, QRectF] | None:
        """(la toma que se ve en la vista principal, su hueco en el visor)."""
        i = self.layout3d.main
        rect = self.layout3d.rects(self.width(), self.height()).get(i)
        cam = self.layout3d.cams[i]
        if rect is None or cam.ortho or rect[2] < 8 or rect[3] < 8:
            return None
        x, y, w, h = rect
        base = self.shot or self.shot_like or {}
        if self.shot:
            a, b, w, h = SH.frame_rect(w, h, self.shot["size"], clear=self.clear)
            return {**self.shot, "view": self.shot_view()}, QRectF(x + a, y + b, w, h)
        size = [max(SH.MIN_PX, round(w)), max(SH.MIN_PX, round(h))]
        base = {**base, "region": None}                      # la zona es del encuadre: sin él no hay
        focal = SH.SENSOR * min(1.0, size[1] / size[0]) / 2 / math.tan(math.radians(cam.fov) / 2)
        return SH.clean({**base, "view": cam.state(), "focal": focal, "size": size, "fstop": 0}), QRectF(x, y, w, h)

    def _panes(self, w: int, h: int) -> list:
        """Por la cámara, tu foto detrás también mientras se mueve algo, con la rejilla del suelo para casar la perspectiva."""
        out, s = super()._panes(w, h), self.shot
        if not (PL.photo(s) or PL.shadow(s)) or not self.sc:
            return out
        main = self.layout3d.cams[self.layout3d.main]
        for k, (cam, rect, own) in enumerate(out):
            if cam is main and not cam.ortho:
                j = w / max(self.width(), 1)
                x, y, a, b = SH.frame_rect(rect[2] / j, rect[3] / j, s["size"], clear=self.clear)
                more = {"plate": (s["plate"], x * j, rect[3] - (y + b) * j, a * j, b * j), "grid": True} if PL.photo(s) else {}
                if PL.shadow(s) and SC.bbox(self.sc) is not None:
                    c, r, floor = LT.subject(self.sc)
                    more["catch"] = floor, PL.shadow(s), c, r
                out[k] = (cam, rect, {**(own or {}), **more})
        return out

    def _make_live(self) -> None:
        got = self._seen() if self.r.ok and self.isVisible() and self.sc and not self._press else None
        if got is None or SC.bbox(self.sc) is None:
            return
        shot, rect = got
        k = self.devicePixelRatioF()
        size = max(8, round(rect.width() * k)), max(8, round(rect.height() * k))
        if shot["region"]:
            x, y, w, h = SH.region_px(shot["region"], *size)
            rect = QRectF(rect.x() + x * rect.width() / size[0], rect.y() + y * rect.height() / size[1],
                          w * rect.width() / size[0], h * rect.height() / size[1])
        self.makeCurrent()
        opts, hidden = dict(self.r.opts), self.r.hidden
        opts["exposure"], opts["tone"] = 0.0, shot["tone"]
        try:
            self._sync()
            s = ST.Still(self.r, self.sc, shot, SAMPLES if self.live else 1, size, hidden)
            opts["exposure"] = s.exposure
            while self.live and s.step():
                pass
            self._live_img, self._live_rect = (s.image() if self.live else None), rect
            s.release()
        except (RuntimeError, MemoryError):                  # sin sitio en la tarjeta: queda la vista rápida
            self._live_img = None
        finally:
            self.r.opts, self.r.hidden, self.r.sample = opts, hidden, None
            self._dirty = self._sel_dirty = True
            self.doneCurrent()
        self.update()

    def paint_under(self, p: QPainter) -> None:
        if self._live_img is None:
            return
        if self._live_img.hasAlphaChannel():                 # cuadros: ahí no hay nada
            p.save()
            p.setClipRect(self._live_rect)
            p.fillRect(self._live_rect, QColor(T.TEXT_SOFT))
            p.fillRect(self._live_rect, _checker())
            p.restore()
        p.drawImage(self._live_rect, self._live_img)

    # --- lo de encima
    def light_at(self, li: dict) -> np.ndarray:
        """Dónde se dibuja: el sol no está en ningún sitio, se pone a una distancia que se vea."""
        if li["type"] != "sun":
            return np.asarray(li["pos"], float)
        c, r, _f = LT.subject(self.sc)
        d = np.asarray(li["dir"], float)
        return c - d / np.linalg.norm(d) * r * 3

    def paint_over(self, p: QPainter) -> None:
        if not self.sc:
            return
        accent = QColor(ACCENT)
        for i, (x, y, w, h) in self.layout3d.rects(self.width(), self.height()).items():
            cam = self.layout3d.cams[i]
            p.save()
            p.setClipRect(x, y, w, h)
            p.translate(x, y)
            box = SC.bbox(self.sc, SC.children(self.sc, self.nodes)) if self.nodes and self._live_img is not None else None
            if box is not None:
                q, ok = GZ.project(cam, w, h, [[a, b, c] for a in (box[0][0], box[1][0]) for b in (box[0][1], box[1][1]) for c in (box[0][2], box[1][2])])
                if ok.all():
                    p.setPen(QPen(accent, 1.4, Qt.DashLine))
                    p.setBrush(Qt.NoBrush)
                    p.drawRect(QRectF(QPointF(*q.min(axis=0)), QPointF(*q.max(axis=0))))
            if self.show_lights:
                c, _r, _f = LT.subject(self.sc)
                for li in self.sc["lights"]:
                    at = self.light_at(li)
                    q, ok = GZ.project(cam, w, h, [at, c])
                    if not ok.all():
                        continue
                    mine = li["id"] == self.light
                    col = QColor(li["color"]) if li["on"] else QColor(T.FAINT)
                    p.setPen(QPen(accent if mine else QColor(255, 255, 255, 110), 1.4 if mine else 1, Qt.DotLine))
                    p.drawLine(QPointF(*q[0]), QPointF(*q[1]))
                    p.setPen(QPen(accent if mine else QColor(T.WHITE), 2 if mine else 1.2))
                    if li["type"] == "area":
                        e, seen = GZ.project(cam, w, h, light_corners(li, at))
                        if seen.all():
                            f = QColor(col)
                            f.setAlpha(50)
                            p.setBrush(f)
                            p.drawPolygon(QPolygonF([QPointF(*k) for k in e]))
                    p.setBrush(col)
                    p.setPen(QPen(accent if mine else QColor(T.CHROME), 2))
                    p.drawEllipse(QPointF(*q[0]), 6, 6)
            p.restore()
        self._paint_region(p, accent)
        self._paint_note(p)

    def _paint_note(self, p: QPainter) -> None:
        r = self.frame() or QRectF(*self.layout3d.rects(self.width(), self.height()).get(self.layout3d.main, (0, 0, 0, 0)))
        if not self.note or r.width() < 60:
            return
        p.save()
        f = p.font()
        f.setPixelSize(11)
        f.setBold(True)
        p.setFont(f)
        t = p.fontMetrics().elidedText(self.note, Qt.ElideRight, int(r.width() - 40))
        b = QRectF(r.x() + 12, r.bottom() - 34, p.fontMetrics().horizontalAdvance(t) + 16, 22)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(10, 12, 16, 215))
        p.drawRoundedRect(b, 7, 7)
        p.setPen(QColor(T.WHITE))
        p.drawText(b, Qt.AlignCenter, t)
        p.restore()

    # --- la zona
    def frame(self) -> QRectF | None:
        """El encuadre de la toma en el visor; None si no se mira por la cámara."""
        rect = self.layout3d.rects(self.width(), self.height()).get(self.layout3d.main)
        if not self.shot or rect is None or self.layout3d.cams[self.layout3d.main].ortho:
            return None
        a, b, w, h = SH.frame_rect(rect[2], rect[3], self.shot["size"], clear=self.clear)
        return QRectF(rect[0] + a, rect[1] + b, w, h)

    def _paint_region(self, p: QPainter, accent: QColor) -> None:
        f, r = self.frame(), None
        if f is not None:
            r = [*map(min, self._band[:2], self._band[2:]), *map(max, self._band[:2], self._band[2:])] if self._band else self.shot.get("region")
        if not r:
            return
        box = QRectF(f.x() + r[0] * f.width(), f.y() + r[1] * f.height(), (r[2] - r[0]) * f.width(), (r[3] - r[1]) * f.height())
        p.save()
        p.setPen(QPen(accent, 1.6, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawRect(box)
        w, h = SH.region_px(r, *self.shot["size"])[2:]
        text = f"{w} × {h}"
        at = p.fontMetrics().boundingRect(text).size()
        tag = QRectF(box.x(), max(f.y(), box.y() - at.height() - 6), at.width() + 14, at.height() + 4)
        p.fillRect(tag, QColor(5, 7, 15, 200))
        p.setPen(QColor(T.WHITE))
        p.drawText(tag, Qt.AlignCenter, text)
        p.restore()

    def _in_frame(self, x: float, y: float) -> list[float]:
        f = self.frame()
        return [min(1.0, max(0.0, (x - f.x()) / f.width())), min(1.0, max(0.0, (y - f.y()) / f.height()))]

    # --- ratón
    def light_under(self, x: float, y: float) -> tuple[str, int] | None:
        i = self.layout3d.at(x, y, self.width(), self.height())
        if i is None or not self.show_lights or not self.sc:
            return None
        a, b, w, h = self.layout3d.rects(self.width(), self.height())[i]
        best = (14.0, None)
        for li in self.sc["lights"]:
            q, ok = GZ.project(self.layout3d.cams[i], w, h, [self.light_at(li)])
            d = math.hypot(q[0][0] - (x - a), q[0][1] - (y - b)) if ok[0] else 1e9
            best = min(best, (d, li["id"]), key=lambda t: t[0])
        return (best[1], i) if best[1] else None

    def mousePressEvent(self, e) -> None:
        x, y = e.position().x(), e.position().y()
        if self.mode == "region" and e.button() == Qt.LeftButton and self.frame() is not None:
            self._band = self._in_frame(x, y) * 2
            return
        if self.mode == "shine" and e.button() == Qt.LeftButton and not self._press and self._shine_to(x, y):
            return
        got = self.light_under(x, y) if e.button() == Qt.LeftButton and not self._press and not self.mode else None
        if got:
            li = next(v for v in self.sc["lights"] if v["id"] == got[0])
            self.light = got[0]
            c, r, _f = LT.subject(self.sc)
            v = self.light_at(li) - c
            dist = max(float(np.linalg.norm(v)), 1.0)
            back = self.layout3d.cams[got[1]].axes()[2]
            self._grab_light = {"li": li, "x": x, "y": y, "c": c, "dist": dist, "moved": False, "side": 1 if v @ back >= 0 else -1,
                                "yaw": math.degrees(math.atan2(v[0], v[2])), "pitch": math.degrees(math.asin(max(-1.0, min(1.0, v[1] / dist))))}
            self.lightPicked.emit(got[0])
            self.update()
            return
        super().mousePressEvent(e)

    def _shine_to(self, x: float, y: float) -> bool:
        hit, ray = self.pick(x, y), self.layout3d.ray(x, y, self.width(), self.height())
        nd = SC.node(self.sc, hit["node"]) if hit else None
        if nd is None or nd.get("role") == "backdrop":
            return False
        self._shine = hit, ray[2]
        self.shineAt.emit(*self._shine, False)
        self.touch()
        return True

    def mouseMoveEvent(self, e) -> None:
        if self._shine:
            self._shine_to(e.position().x(), e.position().y())
            return
        if self._band:
            self._band[2:] = self._in_frame(e.position().x(), e.position().y())
            self.update()
            return
        g = self._grab_light
        if g:
            dx, dy = e.position().x() - g["x"], e.position().y() - g["y"]
            if g["moved"] or abs(dx) + abs(dy) >= DRAG:
                g["moved"] = True
                LT.place(g["li"], g["c"], g["yaw"] + dx * 0.4 * g["side"], max(-85.0, min(89.0, g["pitch"] - dy * 0.3)), g["dist"])
                self.touch()
                self.lightMoved.emit(g["li"]["id"], False)
            return
        if self._press and self._press.get("moved"):
            self._live_img = None
        super().mouseMoveEvent(e)
        if self.mode and not self._press:
            self.setCursor(Qt.CrossCursor)
        if self._press and self._press.get("gizmo"):
            self.touch()

    def mouseReleaseEvent(self, e) -> None:
        if self._shine and e.button() == Qt.LeftButton:
            got, self._shine = self._shine, None
            self.shineAt.emit(*got, True)
            return
        if self._band and e.button() == Qt.LeftButton:
            band, self._band = self._band, None
            self.regionDrawn.emit(SH.region(band))
            self.update()
            return
        g, self._grab_light = self._grab_light, None
        if g:
            if g["moved"]:
                self.lightMoved.emit(g["li"]["id"], True)
            return
        super().mouseReleaseEvent(e)

    def _click(self, x: float, y: float, add: bool) -> None:
        if self.mode:
            self.hitWith.emit(self.mode, self.pick(x, y))
        else:
            super()._click(x, y, add)

    def set_mode_click(self, mode: str) -> None:
        self.mode, self._band = mode if mode in MODES else "", None
        self.setCursor(Qt.CrossCursor if self.mode else Qt.ArrowCursor)

    # --- teclas: con un asa en la mano los números son la medida, no las vistas
    def event(self, e) -> bool:
        if e.type() == e.Type.ShortcutOverride and self._drag is not None and self.tool in GZ.TOOLS and e.text() \
                and e.text() in "0123456789,.-" and not e.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key_Escape and self.mode:
            self.escaped.emit()
            return
        super().keyPressEvent(e)


def _checker():
    from PySide6.QtGui import QBrush, QPixmap
    pm = QPixmap(16, 16)
    pm.fill(QColor("#C9CCD4"))
    p = QPainter(pm)
    p.fillRect(0, 0, 8, 8, QColor("#E9EBF0"))
    p.fillRect(8, 8, 8, 8, QColor("#E9EBF0"))
    p.end()
    return QBrush(pm)

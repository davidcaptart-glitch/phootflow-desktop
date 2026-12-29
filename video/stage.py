"""El vídeo que se ve, y tocarlo en la propia imagen (como D-507): el título se arrastra y se agranda por sus esquinas; el trozo elegido se
encuadra arrastrando la imagen y tirando de sus esquinas o con la rueda. Las cuentas son las del pintor (`paint.title_image`, `paint.crop_box`).

`Full` = lo mismo a pantalla completa, solo para ver."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

import theme as T
import video.model as M
import video.ops as O
import video.paint as P

GRAB, SNAP = 14, 8                 # px de una esquina que se agarran; px a los que se pega al centro
SIZES = (3, 30)
ZOOM = 4.0


def _view(doc: dict, c: dict) -> dict:
    return M.clean_frame(c["frame"].get(doc["format"]))


def tint(color: str, k: float) -> QColor:
    """Un color del programa (`theme`) sobre el de los paneles: `k` = cuánto. Así, al cambiar el tema, cambia con él."""
    a, b = QColor(T.SURFACE), QColor(color)
    return QColor(*(round(x + (y - x) * k) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])))


def veil(color: str, alpha: int) -> QColor:
    c = QColor(color)
    c.setAlpha(alpha)
    return c


def reach(view) -> float:
    """Cuánto más lejos se coge lo pequeño con lo que se está usando: un dedo no acierta donde el ratón."""
    shell = view._shell()
    f, inp = getattr(shell, "frame_c", None), getattr(getattr(shell, "menus", None), "input", None)
    mode = getattr(f, "mode", "") if getattr(f, "on", False) else getattr(inp, "active", "")
    return {"touch": 1.8, "pen": 1.3}.get(mode, 1.0)


class Stage(QWidget):
    def __init__(self, view, tone: str):
        super().__init__(view)
        self.v, self.tone = view, tone
        self.drag = None
        self.guides: list[str] = []
        self._box = (None, None)
        self.setMouseTracking(True)
        self.setAccessibleName("El vídeo")

    # ------------------------------------------------------------- dónde está cada cosa
    def picture(self) -> QRectF:
        fw, fh = M.FORMATS[self.v.doc["format"]]
        k = min(self.width() / fw, self.height() / fh)
        w, h = max(2, int(fw * k)), max(2, int(fh * k))
        return QRectF((self.width() - w) // 2, (self.height() - h) // 2, w, h)

    def title_box(self, c: dict) -> QRectF | None:
        r = self.picture()
        key = (c["text"], tuple(sorted((k, str(v)) for k, v in c["style"].items())), r.width(), r.height())
        if self._box[0] != key:
            got = P.title_image(c["text"], c["style"], int(r.width()), int(r.height()))
            self._box = (key, got and (got[1], got[2], got[0].shape[1], got[0].shape[0]))
        b = self._box[1]
        return QRectF(r.x() + b[0], r.y() + b[1], b[2], b[3]) if b else None

    def _over(self):
        import video.over as OV
        if self.v.overlays is None:
            self.v.overlays = OV.Overlays()
        return self.v.overlays

    def motion_box(self, c: dict) -> QRectF:
        import video.over as OV
        r = self.picture()
        x, y, w, h = OV.box(self.v.doc["media"][c["media"]], c["place"], r.width(), r.height())
        return QRectF(r.x() + x, r.y() + y, w, h)

    def shown(self) -> tuple[list[dict], dict | None]:
        """(títulos que se ven, de arriba abajo; el trozo que se ve encima)."""
        doc, t = self.v.doc, self.v.player.t
        ts = [c for tr in M.tracks(doc, "title") for c in tr["clips"] if c["start"] <= t < M.end(c)][::-1]
        top = None
        for tr in M.tracks(doc, "video"):
            got = P.layers(tr, t)
            top = got[-1][0] if got else top
        return ts, top

    def target(self) -> tuple[str, dict | None]:
        """Lo elegido, si se ve ahora: («title» | «motion» | «video», trozo)."""
        kind, c = self.v.picked()
        ts, top = self.shown()
        return (kind, c) if c is not None and (any(c is x for x in ts) or c is top) else ("", None)

    def frame_of(self) -> QRectF | None:
        """El marco con esquinas de lo elegido."""
        kind, c = self.target()
        if kind == "title":
            return self.title_box(c)
        if kind == "motion":
            return self.motion_box(c) & QRectF(self.rect())
        return self.picture() if kind == "video" else None

    def corner(self, p) -> bool:
        r = self.frame_of()
        far = GRAB * reach(self.v)
        return r is not None and any(math.hypot(p.x() - q.x(), p.y() - q.y()) <= far for q in _corners(r, self.target()[0]))

    def under(self, p) -> dict | None:
        ts, top = self.shown()
        for c in ts:
            if "place" in c:
                try:
                    if self.picture().contains(p) and self._over().hit(self.v.doc["media"][c["media"]], c, self.v.player.t, self.picture(), p):
                        return c
                except (M.VideoError, OSError):
                    pass
                continue
            b = self.title_box(c)
            if b is not None and b.contains(p):
                return c
        return top if self.picture().contains(p) else None

    # ------------------------------------------------------------- pintar
    def paintEvent(self, _e):
        p = QPainter(self)
        if not M.frames(self.v.doc):
            p.end()
            return
        r = self.picture()
        p.fillRect(r, Qt.black)
        if self.v.im is not None:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(r, self.v.im)
        p.setRenderHint(QPainter.Antialiasing)
        vo = self.v.sound.voice
        if vo.state == "counting" and vo.left:               # cuenta atrás, grande y sobre el vídeo
            c, k = r.center(), min(r.width(), r.height()) * .17
            p.setPen(Qt.NoPen)
            p.setBrush(veil(T.CHROME, 190))
            p.drawEllipse(c, k, k)
            p.setPen(QColor(T.WHITE))
            p.setFont(T.ui_font(T.UI_TITLE, max(20, int(k)), 600))
            p.drawText(QRectF(c.x() - k, c.y() - k, 2 * k, 2 * k), Qt.AlignCenter, str(vo.left))
        if self.v.player.playing or vo.state != "closed":
            p.end()
            return
        d = self.drag
        if d and d["moved"] and d["kind"] == "video":        # hasta dónde llega la foto, y tercios para encuadrar
            whole = self._whole(d["id"])
            if whole is not None:
                _line(p, self.tone, lambda: p.drawRect(whole), Qt.DashLine)
            for k in (1, 2):
                _line(p, T.WHITE, lambda k=k: p.drawLine(QPointF(r.x() + r.width() * k / 3, r.y()), QPointF(r.x() + r.width() * k / 3, r.bottom())))
                _line(p, T.WHITE, lambda k=k: p.drawLine(QPointF(r.x(), r.y() + r.height() * k / 3), QPointF(r.right(), r.y() + r.height() * k / 3)))
        for g in self.guides:
            a, b = (QPointF(r.center().x(), r.y()), QPointF(r.center().x(), r.bottom())) if g == "x" else \
                (QPointF(r.x(), r.center().y()), QPointF(r.right(), r.center().y()))
            _line(p, self.tone, lambda a=a, b=b: p.drawLine(a, b))
        box, kind = self.frame_of(), self.target()[0]
        if box is not None:
            p.setBrush(Qt.NoBrush)
            _line(p, self.tone, lambda: p.drawRect(box.adjusted(1, 1, -1, -1)), width=2)
            for q in _corners(box, kind):
                p.setPen(QPen(QColor(T.CHROME), 1.5))
                p.setBrush(QColor(T.WHITE))
                p.drawEllipse(q, 6, 6)
        p.end()

    def _whole(self, cid: str) -> QRectF | None:
        c = M.find(self.v.doc, cid)[2]
        fr, m, r = _view(self.v.doc, c), self.v.doc["media"][c["media"]], self.picture()
        if fr["fit"] == "whole" or not m.get("w"):
            return None
        x, y, cw, ch = P.crop_box(m["w"], m["h"], r.width(), r.height(), fr)
        k = r.width() / cw
        return QRectF(r.x() - x * k, r.y() - y * k, m["w"] * k, m["h"] * k)

    # ------------------------------------------------------------- ratón
    def mousePressEvent(self, e):
        self.v.setFocus()
        if e.button() != Qt.LeftButton or not M.frames(self.v.doc):
            return
        self.v.player.stop()
        p = e.position()
        corner = self.corner(p)
        if not corner:
            c = self.under(p)
            k, now = self.target()
            if k == "motion" and (c is None or "text" not in c) and self.frame_of().contains(p):
                c = now                                    # la elegida se agarra también por lo transparente
            self.v.tl.choose(c["id"] if c else "")
        kind, c = self.target()
        if c is None:
            return
        self.drag = {"kind": kind, "id": c["id"], "corner": corner, "p": p, "moved": False, "box": self.frame_of()}
        if kind == "title":
            r, b = self.picture(), self.drag["box"]
            if b is None:
                self.drag = None
                return
            at = {"left": b.x(), "center": b.center().x(), "right": b.right()}[c["style"]["align"]]     # donde se ve, no donde se pidió
            self.drag.update(x=(at - r.x()) / r.width(), y=(b.center().y() - r.y()) / r.height(), size=c["style"]["size"])
        elif kind == "motion":
            self.drag.update(c["place"], box=self.motion_box(c))
        else:
            self.drag.update(_view(self.v.doc, c), m=self.v.doc["media"][c["media"]])

    def mouseMoveEvent(self, e):
        p, d = e.position(), self.drag
        if d is None:
            box = self.frame_of()
            if self.corner(p):
                c = box.center()
                self.setCursor(Qt.SizeFDiagCursor if (p.x() < c.x()) == (p.y() < c.y()) else Qt.SizeBDiagCursor)
            else:
                self.setCursor(Qt.SizeAllCursor if self.under(p) is not None else Qt.ArrowCursor)
            return
        dx, dy = p.x() - d["p"].x(), p.y() - d["p"].y()
        if not d["moved"] and math.hypot(dx, dy) < 4 * reach(self.v):
            return
        d["moved"] = True
        c, r = d["box"].center(), self.picture()
        grow = math.hypot(p.x() - c.x(), p.y() - c.y()) / max(8.0, math.hypot(d["p"].x() - c.x(), d["p"].y() - c.y()))
        self.guides = []
        if d["kind"] == "title":
            if d["corner"]:
                size = min(SIZES[1], max(SIZES[0], d["size"] * grow))
                self.v.ed.preview(O.set_text, d["id"], size=round(size, 2), x=d["x"], y=d["y"])
            else:
                free = e.modifiers() & Qt.ControlModifier
                if not free and abs(d["box"].center().x() + dx - r.center().x()) < SNAP:
                    dx = r.center().x() - d["box"].center().x()
                    self.guides.append("x")
                if not free and abs(d["box"].center().y() + dy - r.center().y()) < SNAP:
                    dy = r.center().y() - d["box"].center().y()
                    self.guides.append("y")
                self.v.ed.preview(O.set_text, d["id"], x=d["x"] + dx / r.width(), y=d["y"] + dy / r.height())
        elif d["kind"] == "motion":
            if d["corner"]:
                size = d["size"] * grow
                self.v.ed.preview(O.set_place, d["id"], size=1.0 if abs(size - 1) < .02 else size)
            else:
                x, y, free = d["x"] + dx / r.width(), d["y"] + dy / r.height(), e.modifiers() & Qt.ControlModifier
                if not free and abs(x - .5) * r.width() < SNAP:
                    x = .5
                    self.guides.append("x")
                if not free and abs(y - .5) * r.height() < SNAP:
                    y = .5
                    self.guides.append("y")
                self.v.ed.preview(O.set_place, d["id"], x=x, y=y)
        elif d["corner"]:
            self.v.ed.preview(O.set_frame, d["id"], zoom=min(ZOOM, max(1.0, d["zoom"] * grow)), fit="fill")
        elif d["fit"] == "fill" and d["m"].get("w"):
            _x, _y, cw, ch = P.crop_box(d["m"]["w"], d["m"]["h"], r.width(), r.height(), d)
            fx, fy, k = d["m"]["w"] - cw, d["m"]["h"] - ch, cw / r.width()
            self.v.ed.preview(O.set_frame, d["id"], x=d["x"] - dx * k / fx if fx > 1 else d["x"], y=d["y"] - dy * k / fy if fy > 1 else d["y"])
        self.update()

    def mouseReleaseEvent(self, _e):
        d, self.drag, self.guides = self.drag, None, []
        if d and d["moved"]:
            self.v.ed.settle({("title", True): "Tamaño del título", ("title", False): "Mover el título", ("motion", True): "Tamaño de la animación",
                               ("motion", False): "Mover la animación"}.get((d["kind"], d["corner"]), "Encuadre"))
        self.update()

    def cancel_drag(self) -> bool:
        if not self.drag:
            return False
        self.drag, self.guides = None, []
        self.v.ed.drop()
        self.update()
        return True

    def mouseDoubleClickEvent(self, e):
        c = self.under(e.position())
        self.cancel_drag()
        if c is not None:
            self.v.tl.choose(c["id"])
            if "place" in c:
                self.v.edit_motion(c["id"])
                return
            self.v.show_page("text" if "text" in c else "clip")
            if "text" in c:
                self.v.text.setFocus()
                self.v.text.selectAll()

    def wheelEvent(self, e):
        """Encima del trozo elegido, amplía. Varias vueltas seguidas son un solo paso."""
        kind, c = self.target()
        if kind == "video" and not self.drag and self.picture().contains(e.position()):
            fr = _view(self.v.doc, c)
            z = min(ZOOM, max(1.0, (fr["zoom"] if fr["fit"] == "fill" else 1.0) * 1.1 ** (e.angleDelta().y() / 120)))
            if z != fr["zoom"]:
                self.v.ed.do("Encuadre", O.set_frame, c["id"], zoom=z, fit="fill", key="rueda")
        e.accept()


def _corners(r: QRectF, kind: str) -> list[QPointF]:
    k = 0 if kind == "title" else 9                       # las de la imagen, por dentro: que no las corte el borde
    r = r.adjusted(k, k, -k, -k)
    return [r.topLeft(), r.topRight(), r.bottomLeft(), r.bottomRight()]


def _line(p: QPainter, color: str, draw, style=Qt.SolidLine, width: float = 1) -> None:
    """Con filo oscuro: se ve sobre lo claro y sobre lo oscuro."""
    for c, w in ((veil(Qt.black, 150), width + 2), (QColor(color), width)):
        p.setPen(QPen(c, w, style))
        draw()


class Full(QWidget):
    """Pantalla completa. Esc, F o doble clic: volver. Los mandos salen al mover el ratón."""

    def __init__(self, view, keys):
        super().__init__(None)
        self.v = view
        self.setWindowTitle("PhootFlow")
        self.setStyleSheet("background: black;")
        self.setMouseTracking(True)
        self.quiet = QTimer(self)
        self.quiet.setSingleShot(True)
        self.quiet.setInterval(2500)
        self.quiet.timeout.connect(self._rest)
        self.busy = True
        keys(self)
        self.quiet.start()

    def _rest(self) -> None:
        self.busy = False
        self.setCursor(Qt.BlankCursor)
        self.update()

    def picture(self) -> QRectF:
        fw, fh = self.v.shape()
        k = min(self.width() / fw, self.height() / fh)
        return QRectF((self.width() - fw * k) / 2, (self.height() - fh * k) / 2, fw * k, fh * k)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), Qt.black)
        if self.v.im is not None:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(self.picture(), self.v.im)
        if self.busy:
            p.setRenderHint(QPainter.Antialiasing)
            p.setFont(T.ui_font(T.UI_TEXT, 15, 600))
            text = f"{self.v.l_time.text()}   ·   Espacio: ver o parar   ·   Esc: volver"
            w = p.fontMetrics().horizontalAdvance(text) + 36
            r = QRectF((self.width() - w) / 2, self.height() - 70, w, 42)
            c = QColor(T.SURFACE)
            c.setAlpha(240)
            p.setBrush(c)
            p.setPen(QColor(T.EDGE_HOVER))
            p.drawRoundedRect(r, 14, 14)
            p.setPen(QColor(T.TEXT_STRONG))
            p.drawText(r, Qt.AlignCenter, text)
        p.end()

    def resizeEvent(self, _e):
        self.v._ask()

    def mouseMoveEvent(self, _e):
        self.busy = True
        self.unsetCursor()
        self.quiet.start()
        self.update()

    def mouseDoubleClickEvent(self, _e):
        self.v.full_screen(False)

    def closeEvent(self, e):
        self.v._full_gone(self)
        e.accept()

"""Miniaturas de fotos bajo demanda y rejilla que solo pinta lo visible (Qt), para CELEBRATION · Selección.

- `Thumbs`: lee en hilos las miniaturas que se piden al pintar (las últimas pedidas, primero; lo que ya no hace falta
  se olvida) y guarda las más recientes. Nunca lee en el hilo de la ventana.
- `Large`: la foto en grande, en un hilo: el JPG de la entrega de Events, el que lleva el RAW o la propia imagen,
  solo para mirarla.
- `PhotoGrid`: fotos en filas de igual tamaño dentro de una zona desplazable. Con 10.000 fotos pinta las de la vista.
"""
from __future__ import annotations

import math
import os
import threading
from collections import OrderedDict

from PySide6.QtCore import QBuffer, QByteArray, QObject, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QImageReader, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

import icons as I
import shell_inside_old as OLD
import theme

SIDE = 420                # lado con el que se guardan en memoria
KEEP = 300                # miniaturas en memoria (≈ 0,35 MB cada una)
WAITING = 160             # pedidas sin leer: más atrás ya no se ven
WORKERS = 2


def read_image(path: str, side: int) -> QImage:
    r = QImageReader(path)
    r.setAutoTransform(True)
    s = r.size()
    if s.isValid() and max(s.width(), s.height()) > side:
        r.setScaledSize(s.scaled(side, side, Qt.KeepAspectRatio))
    return r.read()


class Thumbs(QObject):
    ready = Signal(str)
    _got = Signal(str, QImage)

    def __init__(self, parent=None, side: int = SIDE):
        super().__init__(parent)
        self.side = side
        self.done: OrderedDict = OrderedDict()
        self.want: OrderedDict = OrderedDict()
        self.busy: set = set()
        self.reads = 0
        self.cond = threading.Condition()
        self.threads: list = []
        self.stopped = False
        self._got.connect(self._store)

    def get(self, path: str) -> QPixmap | None:
        """La miniatura, o None mientras se lee (`ready` avisa). Un QPixmap nulo = no se puede leer."""
        if not path:
            return QPixmap()
        pm = self.done.get(path)
        if pm is not None:
            self.done.move_to_end(path)
            return pm
        with self.cond:
            if path not in self.busy:
                self.want[path] = True
                self.want.move_to_end(path)
                while len(self.want) > WAITING:
                    self.want.popitem(last=False)
                self.cond.notify()
        if not self.threads and not self.stopped:
            self.threads = [threading.Thread(target=self._work, daemon=True) for _ in range(WORKERS)]
            for t in self.threads:
                t.start()
        return None

    def _work(self) -> None:
        while True:
            with self.cond:
                while not self.want and not self.stopped:
                    self.cond.wait()
                if self.stopped:
                    return
                path, _ = self.want.popitem(last=True)
                self.busy.add(path)
            img = read_image(path, self.side)
            if self.stopped:
                return
            try:
                self._got.emit(path, img)
            except RuntimeError:              # la ventana ya no existe
                return

    def _store(self, path: str, img: QImage) -> None:
        with self.cond:
            self.busy.discard(path)
        self.reads += 1
        self.done[path] = QPixmap.fromImage(img) if not img.isNull() else QPixmap()
        while len(self.done) > KEEP:
            self.done.popitem(last=False)
        self.ready.emit(path)

    def stop(self) -> None:
        with self.cond:
            self.stopped = True
            self.want.clear()
            self.cond.notify_all()


# ------------------------------------------------------------------ foto en grande
def large_image(path: str, delivery: str = "", side: int = 1800) -> QImage:
    """Para mirarla en grande sin revelarla: la entrega si existe, el JPG de dentro del RAW o la imagen."""
    for p in (delivery, path):
        if p and os.path.isfile(p):
            img = read_image(p, side)
            if not img.isNull():
                return img
    if os.path.isfile(path):
        try:
            import rawpy
            with rawpy.imread(path) as r:
                th = r.extract_thumb()
            if th.format == rawpy.ThumbFormat.JPEG:
                buf = QBuffer()
                buf.setData(QByteArray(th.data))
                buf.open(QBuffer.ReadOnly)
                rd = QImageReader(buf)
                rd.setAutoTransform(True)
                img = rd.read()
                return img.scaled(side, side, Qt.KeepAspectRatio, Qt.SmoothTransformation) \
                    if max(img.width(), img.height()) > side else img
        except Exception:  # noqa: BLE001 — se queda la miniatura
            pass
    return QImage()


class Large(QObject):
    ready = Signal(str, QImage)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cur = ""

    def ask(self, key: str, path: str, delivery: str = "") -> None:
        self.cur = key

        def work():
            if self.cur != key:
                return
            img = large_image(path, delivery)
            try:
                if self.cur == key and not img.isNull():
                    self.ready.emit(key, img)
            except RuntimeError:
                pass
        threading.Thread(target=work, daemon=True).start()


# ------------------------------------------------------------------ pintar
def cover(p: QPainter, r: QRectF, pm: QPixmap | None, radius: float = 6, dim: float = 1.0) -> None:
    """La foto llenando el hueco, con las esquinas redondas; sin foto, el hueco."""
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)
    p.fillPath(path, QColor(theme.SURFACE_2))
    if pm is None or pm.isNull():
        if pm is not None:
            I.icon("image", 20).paint(p, QRect(int(r.center().x()) - 10, int(r.center().y()) - 10, 20, 20))
        return
    k = max(r.width() / pm.width(), r.height() / pm.height())
    w, h = r.width() / k, r.height() / k
    top = (pm.height() - h) * (0.3 if pm.height() > pm.width() else 0.5)     # de una vertical, lo de arriba
    p.save()
    p.setClipPath(path)
    p.setOpacity(dim)
    p.drawPixmap(r, pm, QRectF((pm.width() - w) / 2, top, w, h))
    p.restore()


class Tile:
    """Lo que enseña una casilla. `state`: proposed | chosen | other | out (apagadas) | plain."""
    __slots__ = ("key", "thumb", "state", "caption", "time", "burst", "fav", "tip", "actions")

    def __init__(self, key, thumb, state, caption="", time="", burst=0, fav=False, tip="", actions=True):
        self.key, self.thumb, self.state, self.caption, self.time = key, thumb, state, caption, time
        self.burst, self.fav, self.tip, self.actions = burst, fav, tip, actions


class PhotoGrid(QWidget):
    """Señales: `opened` (la foto), `chosen` (✓), `left` (✕) y `burst` (la insignia de la ráfaga)."""
    opened = Signal(str)
    chosen = Signal(str)
    left = Signal(str)
    burst = Signal(str)
    asked = Signal(str, QPointF)            # clic derecho

    GAP, CAP = 12, 22
    max_w = 400
    THEMED = ("accent",)

    def __init__(self, thumbs: Thumbs, accent: str, min_w: int = 190):
        super().__init__()
        self.thumbs, self.accent, self.min_w = thumbs, QColor(accent), min_w
        self.tiles: list[Tile] = []
        self.hover = -1
        self.focus = -1
        self.painted = 0
        self._where: dict = {}
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        thumbs.ready.connect(self._thumb_ready)

    # tamaño
    def cols(self) -> int:
        """Las que caben; si hay pocas fotos, menos columnas y más grandes."""
        fit = max(1, (self.width() + self.GAP) // (self.min_w + self.GAP))
        return min(fit, max(len(self.tiles), 1, math.ceil((self.width() + self.GAP) / (self.max_w + self.GAP))))

    def cell(self) -> tuple[float, float]:
        w = (self.width() - self.GAP * (self.cols() - 1)) / self.cols()
        return w, round(w * 2 / 3)

    def rect_of(self, i: int) -> QRectF:
        w, h = self.cell()
        c = self.cols()
        return QRectF((i % c) * (w + self.GAP), (i // c) * (h + self.CAP + self.GAP), w, h)

    def _resize(self) -> None:
        n, c = len(self.tiles), self.cols()
        _, h = self.cell()
        rows = (n + c - 1) // c
        want = int(rows * (h + self.CAP + self.GAP))
        if want != self.height() or self.minimumHeight() != want:
            self.setFixedHeight(want)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        if e.oldSize().width() != e.size().width():
            self._resize()

    def set_tiles(self, tiles: list[Tile]) -> None:
        self.tiles = tiles
        self._where = {}
        for i, t in enumerate(tiles):
            self._where.setdefault(t.thumb, []).append(i)
        self.hover = -1
        self.focus = min(self.focus, len(tiles) - 1)
        self._resize()
        self.update()

    def _thumb_ready(self, path: str) -> None:
        for i in self._where.get(path, ()):
            self.update(self.rect_of(i).toAlignedRect())

    # pintar
    def buttons(self, i: int) -> dict:
        """Zonas que se pulsan de una casilla: {«in» | «out» | «burst»: rect}."""
        t, r = self.tiles[i], self.rect_of(i)
        out = {}
        if t.actions and t.state in ("proposed", "chosen"):
            out["out"] = QRectF(r.right() - 34, r.bottom() - 34, 28, 28)
            if t.state == "proposed":
                out["in"] = QRectF(r.right() - 67, r.bottom() - 34, 28, 28)
        if t.burst > 1:
            out["burst"] = QRectF(r.left() + 6, r.top() + 6, 40, 20)
        return out

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        _, h = self.cell()
        step, c = h + self.CAP + self.GAP, self.cols()
        a = max(0, int(e.rect().top() // step)) * c
        b = min(len(self.tiles), (int(e.rect().bottom() // step) + 1) * c)
        self.painted = b - a
        for i in range(a, b):
            self._paint(p, i)

    def _paint(self, p: QPainter, i: int) -> None:
        t, r = self.tiles[i], self.rect_of(i)
        dim = 1.0 if t.state in ("proposed", "chosen", "plain") or i == self.hover else 0.45
        cover(p, r, self.thumbs.get(t.thumb), 6, dim)
        ok = QColor(theme.OK)
        if t.state in ("proposed", "chosen") or i == self.focus and self.hasFocus():
            pen = QPen(ok if t.state == "chosen" else QColor(OLD.tone(self, self.accent.name())), 2)
            if t.state == "proposed":
                pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 6, 6)
        f = QFont(self.font())
        f.setPointSizeF(8)
        p.setFont(f)
        for k, z in self.buttons(i).items():
            p.setPen(Qt.NoPen)
            if k == "burst":
                p.setBrush(QColor(5, 7, 15, 200))
                p.drawRoundedRect(z, 5, 5)
                I.icon("layers", 12).paint(p, QRect(int(z.x()) + 6, int(z.y()) + 4, 12, 12))
                p.setPen(QColor(theme.TEXT_STRONG))
                p.drawText(z.adjusted(20, 0, -4, 0), Qt.AlignCenter, str(t.burst))
                continue
            p.setBrush(ok if k == "in" else QColor(5, 7, 15, 215))
            p.drawRoundedRect(z, 6, 6)
            p.setPen(QPen(QColor(theme.INK if k == "in" else theme.TEXT_STRONG), 2, Qt.SolidLine, Qt.RoundCap,
                          Qt.RoundJoin))
            m = z.center()
            if k == "in":
                p.drawPolyline([m + QPointF(-5, 0), m + QPointF(-1.5, 4), m + QPointF(5.5, -4)])
            else:
                p.drawLine(m + QPointF(-4, -4), m + QPointF(4, 4))
                p.drawLine(m + QPointF(4, -4), m + QPointF(-4, 4))
        if t.fav:
            p.setPen(QColor(theme.WARN))
            f.setPointSizeF(12)
            p.setFont(f)
            p.drawText(QRectF(r.right() - 26, r.top() + 4, 20, 20), Qt.AlignCenter, "★")
            f.setPointSizeF(8)
            p.setFont(f)
        cap = QRectF(r.left(), r.bottom() + 2, r.width(), self.CAP - 4)
        p.setPen({"proposed": QColor(OLD.tone(self, self.accent.name())), "chosen": ok}.get(t.state, QColor(theme.MUTED)))
        room = int(cap.width()) - (p.fontMetrics().horizontalAdvance(t.time) + 8 if t.time else 0)
        p.drawText(cap, Qt.AlignLeft | Qt.AlignVCenter, p.fontMetrics().elidedText(t.caption, Qt.ElideRight, room))
        p.setPen(QColor(theme.MUTED))
        p.drawText(cap, Qt.AlignRight | Qt.AlignVCenter, t.time)

    # ratón y teclado
    def index_at(self, pos) -> int:
        w, h = self.cell()
        c = int(pos.x() // (w + self.GAP))
        i = int(pos.y() // (h + self.CAP + self.GAP)) * self.cols() + c
        return i if 0 <= c < self.cols() and 0 <= i < len(self.tiles) and self.rect_of(i).contains(pos) else -1

    def zone_at(self, pos) -> tuple[int, str]:
        i = self.index_at(pos)
        if i < 0:
            return -1, ""
        return i, next((k for k, z in self.buttons(i).items() if z.contains(pos)), "")

    def mouseMoveEvent(self, e) -> None:
        i, z = self.zone_at(e.position())
        if i != self.hover:
            self.hover = i
            self.update()
        self.setCursor(Qt.PointingHandCursor if i >= 0 else Qt.ArrowCursor)
        tip = {"in": "Elegir", "out": "Dejar fuera", "burst": "Ver las de la ráfaga"}.get(
            z, self.tiles[i].tip if i >= 0 else "")
        if tip:
            QToolTip.showText(e.globalPosition().toPoint(), tip, self)

    def leaveEvent(self, e) -> None:
        self.hover = -1
        self.update()

    def mousePressEvent(self, e) -> None:
        i, z = self.zone_at(e.position())
        if i < 0:
            return
        self.focus = i
        key = self.tiles[i].key
        if e.button() == Qt.RightButton:
            self.asked.emit(key, e.globalPosition())
        elif e.button() == Qt.LeftButton:
            {"in": self.chosen, "out": self.left, "burst": self.burst}.get(z, self.opened).emit(key)

    def keyPressEvent(self, e) -> None:
        step = {Qt.Key_Left: -1, Qt.Key_Right: 1, Qt.Key_Up: -self.cols(), Qt.Key_Down: self.cols()}.get(e.key())
        if not self.tiles:
            return super().keyPressEvent(e)
        if step is not None:
            self.focus = max(0, min(len(self.tiles) - 1, self.focus + step))
            self.update()
            area = self.parent()
            while area is not None and not hasattr(area, "ensureVisible"):
                area = area.parent()
            if area is not None:
                q = self.mapTo(area.widget(), self.rect_of(self.focus).center().toPoint())
                area.ensureVisible(q.x(), q.y(), 20, 120)
        elif self.focus >= 0 and e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.opened.emit(self.tiles[self.focus].key)
        elif self.focus >= 0 and e.key() == Qt.Key_P:
            self.chosen.emit(self.tiles[self.focus].key)
        elif self.focus >= 0 and e.key() == Qt.Key_X:
            self.left.emit(self.tiles[self.focus].key)
        else:
            super().keyPressEvent(e)

    def sizeHint(self) -> QSize:
        return QSize(600, max(1, self.height()))

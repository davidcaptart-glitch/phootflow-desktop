"""Las fotos de un trabajo, en grande (Qt): `PhotoWall` reparte las que haya para que llenen su hueco (cuantas menos, más grandes; con muchas, se
desplaza) sobre la rejilla de `celebration.thumbs`, que lee en hilos y pinta solo lo visible. `fit_icons` hace lo mismo con una lista de iconos de
siempre, sin tocar cómo se elige en ella. `beside` y `column`: lo grande a un lado y sus datos al otro, hasta abajo."""
from __future__ import annotations

import math
from collections import OrderedDict

from PySide6.QtCore import QEvent, QObject, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFontMetricsF, QImage, QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QListWidget, QScrollArea, QVBoxLayout, QWidget

import celebration.thumbs as CT
import theme as T

SIDE, KEEP = 720, 110                                          # lado con el que se guardan y cuántas (≈ 1,4 MB cada una)


class BigThumbs(CT.Thumbs):
    """`read(ruta, lado) -> QImage`: cada espacio sabe cómo mirar lo suyo (un RAW, un TIFF de 16 bits…)."""

    def __init__(self, parent=None, read=None, side: int = SIDE):
        super().__init__(parent, side)
        self.read = read or (lambda p, s: CT.large_image(p, side=s))

    def _work(self) -> None:
        while True:
            with self.cond:
                while not self.want and not self.stopped:
                    self.cond.wait()
                if self.stopped:
                    return
                path, _ = self.want.popitem(last=True)
                self.busy.add(path)
            try:
                img = self.read(path, self.side)
            except Exception:  # noqa: BLE001 - una foto que no se puede leer deja su hueco
                img = QImage()
            if self.stopped:
                return
            try:
                self._got.emit(path, img)
            except RuntimeError:                               # la ventana ya no existe
                return

    def _store(self, path: str, img: QImage) -> None:
        super()._store(path, img)
        while len(self.done) > KEEP:
            self.done.popitem(last=False)

    def forget(self) -> None:
        self.done = OrderedDict()


class _Grid(CT.PhotoGrid):
    THEMED = ("accent", "badges")                              # {foto: (texto, color)}

    def __init__(self, wall, thumbs, accent: str, min_w: int):
        self.wall = wall
        self._plan = (1, 0.0)
        super().__init__(thumbs, accent, min_w)
        self.badges: dict = {}                                 # clave → (texto, color)

    def plan(self) -> None:
        """El reparto en que salen más grandes sin desplazarse; si ni así llegan a `min_w`, las que quepan a lo ancho."""
        W, H, n = self.wall.width() - 4, self.wall.height() - 4, max(1, len(self.tiles))
        fit = max(1, (W + self.GAP) // (self.min_w + self.GAP))
        best = (0.0, 1)
        for c in range(1, min(fit, n) + 1):
            rows = math.ceil(n / c)
            w = min((W - self.GAP * (c - 1)) / c, (H / rows - self.CAP - self.GAP) * 1.5)
            best = max(best, (w, c))
        self._plan = (best[1], best[0]) if best[0] >= self.min_w * .8 else (fit, 0.0)

    def cols(self) -> int:
        return self._plan[0]

    def cell(self) -> tuple[float, float]:
        c, w = self._plan
        w = w or (self.width() - self.GAP * (c - 1)) / c
        return w, round(w * 2 / 3)

    def _left(self) -> float:
        w, _h = self.cell()
        c = min(self.cols(), max(1, len(self.tiles)))
        return max(0.0, (self.width() - c * w - (c - 1) * self.GAP) / 2)

    def rect_of(self, i: int) -> QRectF:
        return super().rect_of(i).translated(self._left(), 0)

    def index_at(self, pos) -> int:
        return next((i for i in self._near(pos.y()) if self.rect_of(i).contains(pos)), -1)

    def _near(self, y: float):
        _w, h = self.cell()
        a = max(0, int(y // (h + self.CAP + self.GAP))) * self.cols()
        return range(a, min(len(self.tiles), a + self.cols()))

    def _resize(self) -> None:
        self.plan()
        super()._resize()
        self.update()

    def _paint(self, p: QPainter, i: int) -> None:
        super()._paint(p, i)
        b = self.badges.get(self.tiles[i].key)
        if not b:
            return
        r, fm = self.rect_of(i), QFontMetricsF(self.font())
        t = fm.elidedText(b[0], Qt.ElideRight, r.width() - 34)
        z = QRectF(r.left() + 8, r.top() + 8, fm.horizontalAdvance(t) + 18, fm.height() + 6)
        p.setFont(self.font())
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.SURFACE))
        p.drawRoundedRect(z, 6, 6)
        p.setPen(QColor(b[1]))
        p.drawText(z, Qt.AlignCenter, t)


class PhotoWall(QScrollArea):
    """`grid` es la rejilla: sus señales (`opened`, `asked`…) y sus casillas (`celebration.thumbs.Tile`)."""

    def __init__(self, thumbs, accent: str, min_w: int = 220, name: str = "Fotos"):
        super().__init__()
        self.setFrameShape(QFrame.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMinimumHeight(190)
        self.setAccessibleName(name)
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 0, 0, 0)
        self.grid = _Grid(self, thumbs, accent, min_w)
        v.addWidget(self.grid)
        v.addStretch(1)
        self.setWidget(body)

    def set_tiles(self, tiles, badges: dict | None = None) -> None:
        self.grid.badges = badges or {}
        self.grid.set_tiles(tiles)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.grid._resize()


class _Fit(QObject):
    def __init__(self, lst: QListWidget, low: int, ratio: float, foot: int, high: int):
        super().__init__(lst)
        self.lst, self.low, self.ratio, self.foot, self.high = lst, low, ratio, foot, high
        self.soon = QTimer(self, singleShot=True, interval=0, timeout=self.lay)
        lst.viewport().installEventFilter(self)
        lst.model().rowsInserted.connect(lambda *_: self.soon.start())
        lst.model().rowsRemoved.connect(lambda *_: self.soon.start())
        self.align = QTimer(self, singleShot=True, interval=120, timeout=lst.scheduleDelayedItemsLayout)
        lst.model().dataChanged.connect(lambda *_: self.align.start())             # cada miniatura que llega cambia la medida de lo suyo y torcía la fila
        lst.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

    def eventFilter(self, _o, e) -> bool:
        if e.type() == QEvent.Resize:
            self.soon.start()
        return False

    def lay(self) -> None:
        W, H, n = self.lst.width() - 22, self.lst.height() - 8, max(1, self.lst.count())
        most = max(1, W // self.low)
        cols = next((c for c in range(1, most + 1) if math.ceil(n / c) * (min(W // c, self.high) * self.ratio + self.foot) <= H), most)
        w = min(W // cols, self.high)
        cell = QSize(w, round(w * self.ratio) + self.foot)
        if cell != self.lst.gridSize():
            self.lst.setIconSize(QSize(w - 18, round((w - 18) * self.ratio)))
            self.lst.setGridSize(cell)
        self.align.start()


def fit_icons(lst: QListWidget, low: int = 190, ratio: float = .67, foot: int = 44, high: int = 420) -> None:
    """Los iconos de la lista crecen hasta llenar su hueco; nunca más pequeños que `low`."""
    lst._fit = _Fit(lst, low, ratio, foot, high)


def column(*parts, width: int = 330) -> QScrollArea:
    """Los datos de al lado: si no caben de alto se desplazan ellos, y lo grande sigue entero. `parts` = (pieza, cuánto crece)."""
    s = QScrollArea()
    s.setWidgetResizable(True)
    s.setFrameShape(QFrame.NoFrame)
    s.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    w = QWidget()
    v = QVBoxLayout(w)
    v.setContentsMargins(0, 0, 0, 64)                          # al llegar abajo, la mascota no tapa el último botón
    v.setSpacing(14)
    for x, k in parts:
        v.addWidget(x, k)
    s.setWidget(w)
    s.setMinimumWidth(width)
    return s


def beside(page, *parts) -> None:
    """Dos partes lado a lado que llegan hasta abajo de la página (`view_kit.Page`)."""
    h = QHBoxLayout()
    h.setSpacing(16)
    for x, k in parts:
        h.addWidget(x, k)
    page.add(h, 1)
    page.fill()
    page.lay.setContentsMargins(28, 18, 28, 18)

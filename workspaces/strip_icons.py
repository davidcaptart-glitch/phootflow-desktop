"""Miniaturas de la tira de un espacio (`view_layout.ItemStrip`) sin frenar la ventana.

`fill` pone los elementos al momento con las miniaturas que ya se tienen; las demás se cargan de una en una, solo las que
están a la vista y en ratos cortos, también al desplazarse. Con miles de elementos la tira sale igual de rápido.
"""
from __future__ import annotations

import time
import weakref

from PySide6.QtCore import QEvent, QObject, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QLabel, QSizePolicy

import icons as I
import theme

SLICE = 0.012           # segundos seguidos cargando antes de devolver el turno a la ventana
KEEP = 400              # miniaturas en memoria


@theme.picture
def blank(name: str) -> QIcon:
    """El hueco de un elemento sin foto: su icono, pequeño y apagado, en el centro."""
    pm = QPixmap(160, 90)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.drawPixmap(66, 31, I.icon(name, 28, theme.FAINT).pixmap(28, 28))
    p.end()
    return QIcon(pm)


@theme.picture
def frame_pixmap(ratio: str) -> QPixmap:
    """El encuadre de una toma que aún no tiene foto: un marco con su proporción («4:5»)."""
    try:
        a, b = (float(x) for x in ratio.replace(",", ".").split(":"))
        k = min(3.0, max(1 / 3, a / b))
    except (ValueError, ZeroDivisionError):
        return blank("studio_photo").pixmap(160, 90)
    h = min(74.0, 120 / k)
    pm = QPixmap(160, 90)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(theme.FAINT), 1.6))
    p.drawRoundedRect(QRectF(80 - h * k / 2, 45 - h / 2, h * k, h), 4, 4)
    p.end()
    return pm


_every: "weakref.WeakSet[LazyIcons]" = weakref.WeakSet()


def _recolor(was: str, _now: str) -> None:
    """Al cambiar de noche a día, los dibujos guardados se vuelven a pedir; las fotos no llevan color del tema y se quedan."""
    import theme_live
    for x in list(_every):
        x.cache = {k: pm for k, pm in x.cache.items() if pm is None or theme.pic_key(pm) not in theme._made}
        x.placeholder = theme_live._again(x.placeholder, was) or x.placeholder


theme.on_change(_recolor)


class LazyIcons(QObject):
    """`load(ruta) -> QPixmap | None`; cada elemento trae la ruta (o clave) de su foto, «» si no tiene."""

    def __init__(self, strip, load, placeholder: QIcon | None = None):
        super().__init__(strip)
        self.strip, self.load, self.placeholder = strip, load, placeholder
        self.cache: dict[str, QPixmap | None] = {}
        self.keys: list[str] = []
        self.timer = QTimer(self, interval=0, timeout=self.step)
        self.items = None
        _every.add(self)
        strip.list.verticalScrollBar().valueChanged.connect(lambda _v: self.timer.start())
        strip.list.viewport().installEventFilter(self)

    def fill(self, items, current: str = "") -> None:
        """`items` = [(id, nombre, detalle, clave de la foto[, aviso])]. Si no ha cambiado nada, solo marca el elegido."""
        items = [tuple(x) for x in items]
        if items == self.items and self.strip.list.count() == len(items):
            if self.strip.current() != current:
                self.strip.set_current(current)
            return
        self.items = items
        self.keys = [x[3] for x in items]
        self.strip.set_items([(i, n, s, self.cache.get(k) or self.placeholder, *r) for i, n, s, k, *r in items], current)
        self.timer.start()

    def _pending(self):
        lst = self.strip.list
        if not lst.isVisible():
            return
        area = lst.viewport().rect()
        first = lst.indexAt(area.topLeft())
        row = max(0, first.row())
        while row < min(lst.count(), len(self.keys)):
            r = lst.visualItemRect(lst.item(row))
            if r.top() > area.bottom():
                return
            if self.keys[row] and self.keys[row] not in self.cache:
                yield row
            row += 1

    def step(self) -> None:
        t = time.perf_counter()
        for row in self._pending():
            k = self.keys[row]
            if len(self.cache) >= KEEP:
                self.cache.pop(next(iter(self.cache)))
            try:
                pm = self.load(k)
            except Exception:  # noqa: BLE001 - una miniatura que no se puede hacer no para la tira
                pm = None
            self.cache[k] = pm if pm is not None and not pm.isNull() else None
            if self.cache[k] is not None:
                for i, key in enumerate(self.keys):
                    if key == k and i < self.strip.list.count():
                        self.strip.list.item(i).setData(Qt.DecorationRole, QIcon(self.cache[k]))
            if time.perf_counter() - t > SLICE:
                return                          # sigue en la próxima vuelta
        self.timer.stop()

    def eventFilter(self, _o, e):
        if e.type() in (QEvent.Show, QEvent.Resize):
            self.timer.start()
        return False


class FitLabel(QLabel):
    """Una vista previa entera en el sitio que haya: se reduce con el panel, nunca se corta."""

    def __init__(self, w: int, h: int):
        super().__init__()
        self._pm = QPixmap()
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(w, h)

    def setPixmap(self, pm: QPixmap) -> None:
        self._pm = pm
        self._fit()

    def _fit(self) -> None:
        pm = self._pm
        if not pm.isNull() and (pm.width() > self.width() or pm.height() > self.height()):
            pm = pm.scaled(self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        super().setPixmap(pm)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if not self._pm.isNull():
            self._fit()


def fit_to_current(frame) -> None:
    """Solo la página a la vista pide su ancho: sin esto, una página ancha escondida sumada a la tira y a las
    propiedades ensanchaba la ventana entera (a 1366 px se salía de la pantalla)."""
    def sync(_key: str = "") -> None:
        cur = frame.pages.currentWidget()
        for i in range(frame.pages.count()):
            w = frame.pages.widget(i)
            sp = w.sizePolicy()
            want = QSizePolicy.Preferred if w is cur else QSizePolicy.Ignored
            if sp.horizontalPolicy() != want:
                sp.setHorizontalPolicy(want)
                w.setSizePolicy(sp)
    frame.pageChanged.connect(sync)
    sync()

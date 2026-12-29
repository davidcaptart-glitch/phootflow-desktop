"""La tablet como pantalla y lápiz de PhootFlow, la ventana (D-388, D-416; la conexión, en `tablet_core`).

- `Screen` = lo que se ve: la ventana de PhootFlow con sus diálogos, menús y ayudas. Se lee del dibujo que Qt ya tiene hecho de **sus**
  ventanas (`backingStore`), nunca de la pantalla: el escritorio y los demás programas no pueden salir. Los diálogos de Windows (abrir o
  guardar un archivo) tampoco se ven: ésos, en el PC.
- `Hands` = el lápiz y los dedos: eventos de tableta de Qt entregados a esa ventana (`QTabletEvent`, con presión, inclinación, goma y botón);
  si el control no los quiere, el mismo gesto como ratón, igual que hace Qt con una tableta de verdad. No pasa por Windows
  (`InjectSyntheticPointerInput` iría a lo que hubiera encima en ese momento, fuera de PhootFlow o no).
- Dos dedos: `tablet_gesture(punto, dx, dy, factor) -> bool` si el lienzo lo tiene; si no, botón central y rueda, como con el ratón.
- `install(shell)` pone el botón «Tablet» en la barra. Apagado de fábrica: hasta elegir cable o wifi no hay nada escuchando.
"""
from __future__ import annotations

import math
import sys
import threading
import time
from collections import deque

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QContextMenuEvent, QImage, QInputDevice, QMouseEvent, QPointingDevice, QTabletEvent, QWheelEvent
from PySide6.QtWidgets import (QAbstractScrollArea, QApplication, QDialog, QGraphicsView, QLabel, QPushButton, QToolButton,
                               QVBoxLayout, QWidget)

import icons
import tablet_core as TC
import theme as T
from input_auto import REMOTE
from settings_link import tr

FLOATS = (Qt.Popup, Qt.ToolTip, Qt.Tool, Qt.SplashScreen)
PACE = .009                              # s entre imágenes, como mínimo
RETRY, LOOK_AGAIN = ("none", "allow"), 2000         # lo que se arregla en la tablet: se vuelve a mirar cada tanto (ms)
FIT = 1500                               # ancho de la ventana con la forma de la tablet
DOUBLE_S, DOUBLE_PX = .4, 12
ZOOM_STEP, ZOOM_STEP_CTRL = 1.3, 1.17


# ---------------------------------------------------------------------- lo que se ve
def _kind(w: QWidget):
    return w.windowType()


class Screen:
    """La ventana `main` y lo que PhootFlow abre encima, en una sola imagen BGRA."""

    def __init__(self, main: QWidget):
        self.main, self.rect, self.k = main, QRect(), 1.0

    def windows(self) -> list[QWidget]:
        """De abajo arriba."""
        top, act, modal = [self.main], QApplication.activeWindow(), QApplication.activeModalWidget()
        extra = [w for w in QApplication.topLevelWidgets() if w is not self.main and w.isVisible() and not w.isMinimized()
                 and QWidget.width(w) > 1 and (isinstance(w, QDialog) or _kind(w) in FLOATS) and not w.testAttribute(Qt.WA_DontShowOnScreen)]
        rank = {Qt.Popup: 3, Qt.ToolTip: 4}
        pop = QApplication.activePopupWidget()
        extra.sort(key=lambda w: (rank.get(_kind(w), 0), w is pop, w is modal, w is act))
        return top + extra

    def visible(self) -> bool:
        return self.main.isVisible() and not self.main.isMinimized()

    @staticmethod
    def geometry(w: QWidget) -> QRect:
        return QRect(QWidget.mapToGlobal(w, QPoint(0, 0)), QWidget.size(w))      # sin fiarse de `w.size`: hay diálogos que lo usan para otra cosa

    def grab(self):
        """Matriz BGRA propia, o None si aún no hay nada dibujado. Rápido: copia lo que Qt ya pintó, no lo repinta."""
        import cv2
        import numpy as np
        if not self.visible():
            return None
        ws = self.windows()
        r = QRect(self.geometry(self.main))
        for w in ws[1:]:
            if isinstance(w, QDialog) and _kind(w) not in FLOATS:
                r = r.united(self.geometry(w))
        k = self.main.devicePixelRatioF()
        self.rect, self.k = r, k
        W, H = round(r.width() * k), round(r.height() * k)
        if len(ws) == 1:                                    # lo normal: solo la ventana, una copia y ya
            a = self._pixels(self.main)
            return None if a is None else a.copy()
        out, some = np.empty((H, W, 4), np.uint8), False
        if r != self.geometry(self.main):                   # un diálogo sale por fuera: detrás, el fondo de PhootFlow
            out.view(np.uint32).fill(0xFF05070F)
        for w in ws:
            a = self._pixels(w)
            if a is None:
                continue
            some = some or w is self.main
            kw = w.devicePixelRatioF()
            if abs(kw - k) > .01:
                a = cv2.resize(a, None, fx=k / kw, fy=k / kw, interpolation=cv2.INTER_AREA)
            g = self.geometry(w)
            x, y = round((g.x() - r.x()) * k), round((g.y() - r.y()) * k)
            x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + a.shape[1]), min(H, y + a.shape[0])
            if x1 > x0 and y1 > y0:
                out[y0:y1, x0:x1] = a[y0 - y:y1 - y, x0 - x:x1 - x]
        return out if some else None

    @staticmethod
    def _pixels(w: QWidget):
        import numpy as np
        bs, h = w.backingStore(), w.windowHandle()
        if bs is None or h is None or not h.isExposed() or bs.size().isEmpty():
            return None                                     # aún sin pintar: en Windows, pedirle el dibujo aquí tumba el programa
        d = bs.paintDevice()
        four = (QImage.Format_RGB32, QImage.Format_ARGB32, QImage.Format_ARGB32_Premultiplied)
        im = d if isinstance(d, QImage) and d.format() in four else w.grab().toImage().convertToFormat(QImage.Format_RGB32)
        if im.isNull():
            return None
        a = np.frombuffer(im.constBits(), np.uint8, im.sizeInBytes()).reshape(im.height(), im.bytesPerLine() // 4, 4)[:, :im.width()]
        if im is not d:
            a = a.copy()                                    # la imagen es de aquí y se borra al salir
        G = getattr(sys.modules.get("PySide6.QtOpenGLWidgets"), "QOpenGLWidget", None)
        gl = [c for c in w.findChildren(G) if c.isVisible()] if G else ()
        if gl:                                              # las vistas 3D se pintan aparte: su hueco está vacío
            a = a.copy()
            k = w.devicePixelRatioF()
            for c in gl:
                f = c.grabFramebuffer().convertToFormat(QImage.Format_RGB32)
                if f.isNull():
                    continue
                b = np.frombuffer(f.constBits(), np.uint8, f.sizeInBytes()).reshape(f.height(), f.bytesPerLine() // 4, 4)[:, :f.width()]
                p = c.mapTo(w, QPoint(0, 0)) * k
                x, y = max(0, p.x()), max(0, p.y())
                h, n = min(b.shape[0], a.shape[0] - y), min(b.shape[1], a.shape[1] - x)
                if h > 0 and n > 0:
                    a[y:y + h, x:x + n] = b[:h, :n]
        return a

    def spot(self, nx: float, ny: float) -> QPointF:
        """De la imagen (0..1) al punto de la pantalla del PC, siempre dentro de ella."""
        r = self.rect
        return QPointF(r.x() + min(max(nx, 0.0), 1.0) * (r.width() - 1), r.y() + min(max(ny, 0.0), 1.0) * (r.height() - 1))

    def at(self, g: QPointF) -> QWidget | None:
        """La ventana de PhootFlow que hay ahí; None si no hay o si un diálogo la tiene bloqueada."""
        p = g.toPoint()
        w = next((w for w in reversed(self.windows()) if _kind(w) != Qt.ToolTip and self.geometry(w).contains(p)), None)
        modal = QApplication.activeModalWidget()
        if w is None or modal is None or _kind(w) == Qt.Popup:
            return w
        a = w
        while a is not None and a is not modal:
            a = a.parentWidget()
        return w if a is modal else None


# ---------------------------------------------------------------------- lápiz y dedos
def _device(kind) -> QPointingDevice:
    C = QInputDevice.Capability
    d = QPointingDevice(REMOTE, 0x5046 + (kind == QPointingDevice.PointerType.Eraser), QInputDevice.DeviceType.Stylus, kind,
                        C.Position | C.Pressure | C.XTilt | C.YTilt | C.Hover, 1, 2)
    return d


def _nums(a, n: int) -> list[float] | None:
    if not isinstance(a, list) or len(a) < n:
        return None
    try:
        v = [float(x) for x in a[:n]]
    except (TypeError, ValueError):
        return None
    return v if all(math.isfinite(x) for x in v) else None


class Hands:
    def __init__(self, screen: Screen):
        self.s = screen
        self.pen = _device(QPointingDevice.PointerType.Pen)
        self.eraser = _device(QPointingDevice.PointerType.Eraser)
        self.q: deque = deque()
        self.win: QWidget | None = None                     # la ventana donde empezó el trazo
        self.button = Qt.NoButton
        self.tab = False                                    # Qt tiene un trazo de lápiz empezado
        self.g = QPointF()
        self.dev = self.pen
        self.click = (0.0, QPointF(), Qt.NoButton)
        self.two: dict | None = None
        self.over = [0.0, 0.0]                              # lo que falta para la siguiente fila al desplazar
        self.last = 0                                       # el último gesto entregado: vuelve con la imagen (el retraso)
        self.max_p = 0.0

    # -------------------------------------------------------------- lo que llega
    def take(self, m: dict) -> None:
        """Entrega un mensaje de la tablet. Lo que no tenga sentido se ignora."""
        t = m.get("t")
        if t == "pen":
            self._pen(m)
        elif t == "tap":
            a = _nums(m.get("a"), 2)
            if a:
                self._tap(self.s.spot(*a), Qt.RightButton if m.get("b") == 2 else Qt.LeftButton)
        elif t == "one":
            a, d = _nums(m.get("a"), 2), _nums(m.get("d"), 2)
            if a and d:
                self._scroll(self.s.spot(*a), d[0] * self.s.rect.width(), d[1] * self.s.rect.height())
        elif t == "two":
            self._two(m)

    def drain(self) -> None:
        """Lo que espera, en orden. Un clic puede abrir un menú o un diálogo que no vuelve hasta cerrarse: lo siguiente entra por dentro."""
        while self.q:
            self.take(self.q.popleft())

    def _pen(self, m: dict) -> None:
        pts = [p for p in (_nums(a, 5) for a in (m.get("a") if isinstance(m.get("a"), list) else [])[:32]) if p]
        k, held = m.get("k"), m.get("b") if isinstance(m.get("b"), int) else 0
        if not pts:
            return
        if len(self.q) > 24 and k == "move":                # vamos por detrás: menos puntos, el trazo sigue siendo el mismo
            pts = pts[1::2] or pts[-1:]
        i = m.get("i")
        self.last = i if isinstance(i, int) and 0 < i < 1 << 32 else self.last
        g = self.s.spot(pts[-1][0], pts[-1][1])
        if k == "down":
            self.lift()
            self.win = self.s.at(g)
            if self.win is None:
                return
            self.dev = self.eraser if m.get("e") else self.pen
            self.button = Qt.RightButton if held & 2 else Qt.LeftButton
            self._go(QEvent.TabletPress, g, pts[-1], self.button)
        elif k == "move" and self.win is not None:
            for p in pts:
                if self.win is None:
                    break
                self._go(QEvent.TabletMove, self.s.spot(p[0], p[1]), p, self.button)
        elif k == "up":
            self.g = g if self.win is not None else self.g
            self.lift()
        elif k == "hover" and self.win is None:
            w = self.s.at(g)
            if w is not None:
                self.win, self.dev = w, self.pen
                self._go(QEvent.TabletMove, g, [*pts[-1][:2], 0.0, *pts[-1][3:]], Qt.NoButton)
                self.win = None

    def lift(self) -> None:
        """Suelta lo que esté apretado, también si la tablet se va a mitad de un trazo."""
        if self.win is not None:
            b, self.button = self.button, Qt.NoButton
            self._go(QEvent.TabletRelease, self.g, [0, 0, 0.0, 0, 0], Qt.NoButton, b)
            self.win = None

    def _alive(self) -> bool:
        try:
            return self.win is not None and self.win.isVisible() and self.win.windowHandle() is not None
        except RuntimeError:                                # se cerró a mitad del trazo
            return False

    def _go(self, t, g: QPointF, p, held, which=None) -> None:
        if not self._alive():
            self.win = None
            self._free()
            return
        self.g = g
        w, h = self.win, self.win.windowHandle()
        which = held if which is None and t == QEvent.TabletPress else which or Qt.NoButton
        pos = QPointF(g) - QPointF(w.mapToGlobal(QPoint(0, 0)))
        pr = min(max(p[2], 0.0), 1.0)
        self.max_p = max(self.max_p, pr)
        if QApplication.activePopupWidget() is None or self.tab:        # con un menú abierto, Qt lo lleva todo por el ratón
            self.tab = t == QEvent.TabletPress or self.tab and t != QEvent.TabletRelease
            e = QTabletEvent(t, self.dev, pos, g, pr, max(-60.0, min(60.0, p[3])), max(-60.0, min(60.0, p[4])), 0.0, 0.0, 0.0, Qt.NoModifier, which, held)
            e.setTimestamp(int(time.monotonic() * 1000))
            e.ignore()
            QApplication.sendEvent(h, e)
            if e.isAccepted():
                return
        self._mouse(w, {QEvent.TabletPress: QEvent.MouseButtonPress, QEvent.TabletMove: QEvent.MouseMove}.get(t, QEvent.MouseButtonRelease), g, which, held)

    def _free(self) -> None:
        """Qt guarda quién recibió el lápiz hasta que se levanta: si esa ventana se cerró antes, hay que decírselo o se queda con el siguiente trazo."""
        if self.tab:
            self.tab = False
            h = self.s.main.windowHandle()
            if h is not None:
                QApplication.sendEvent(h, QTabletEvent(QEvent.TabletRelease, self.dev, QPointF(), QPointF(), 0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
                                                       Qt.NoModifier, Qt.LeftButton, Qt.NoButton))

    def _mouse(self, w: QWidget, t, g: QPointF, which, held) -> None:
        now = time.monotonic()
        if t == QEvent.MouseButtonPress:
            was, at, b = self.click
            near = (g - at).manhattanLength() < DOUBLE_PX
            twice = b == which and now - was < DOUBLE_S and near
            self.click = (0.0, g, Qt.NoButton) if twice else (now, QPointF(g), which)
            if twice:
                t = QEvent.MouseButtonDblClick
        try:
            h = w.windowHandle()
            if h is None:
                return
            pos = QPointF(g) - QPointF(w.mapToGlobal(QPoint(0, 0)))
        except RuntimeError:
            return
        e = QMouseEvent(t, pos, pos, g, which, held, Qt.NoModifier, self.dev)
        e.setTimestamp(int(now * 1000))
        QApplication.sendEvent(h, e)
        if t == QEvent.MouseButtonRelease and which == Qt.RightButton:      # el menú del botón derecho lo pide Qt antes de llegar aquí
            try:
                QApplication.sendEvent(h, QContextMenuEvent(QContextMenuEvent.Mouse, pos.toPoint(), g.toPoint()))
            except RuntimeError:
                pass

    # -------------------------------------------------------------- dedos
    def _tap(self, g: QPointF, b) -> None:
        self.lift()
        w = self.s.at(g)
        if w is None:
            return
        self.dev = self.pen
        self._mouse(w, QEvent.MouseMove, g, Qt.NoButton, Qt.NoButton)
        self._mouse(w, QEvent.MouseButtonPress, g, b, b)
        self._mouse(w, QEvent.MouseButtonRelease, g, b, Qt.NoButton)

    def _child(self, g: QPointF) -> tuple[QWidget | None, QWidget | None]:
        w = self.s.at(g)
        return (w, w.childAt(w.mapFromGlobal(g.toPoint())) or w) if w is not None else (None, None)

    def _wheel(self, c: QWidget, g: QPointF, dx: float, dy: float, mods=Qt.NoModifier) -> None:
        if dx or dy:
            e = QWheelEvent(QPointF(c.mapFromGlobal(g)), g, QPoint(), QPoint(round(dx), round(dy)), Qt.NoButton, mods, Qt.NoScrollPhase, False)
            QApplication.sendEvent(c, e)

    def _scroll(self, g: QPointF, dx: float, dy: float) -> None:
        """Un dedo que arrastra: desplaza la lista que tiene debajo, a su mismo paso. En un lienzo no hace nada (ni pinta ni amplía)."""
        c = self._child(g)[1]
        a = c
        while a is not None and not isinstance(a, QAbstractScrollArea):
            if _own_wheel(a):
                return
            a = None if a.isWindow() else a.parentWidget()
        if a is None or isinstance(a, QGraphicsView) or (_own_wheel(a) and a.width() > 400 and a.height() > 400):
            return
        for bar, d, n in ((a.verticalScrollBar(), dy, a.viewport().height()), (a.horizontalScrollBar(), dx, a.viewport().width())):
            if d and bar.maximum() > bar.minimum():         # las listas por filas cuentan en filas, no en píxeles
                i = bar.orientation() == Qt.Vertical
                was = self.over[i]
                now = (was if was * d >= 0 else 0.0) + d * bar.pageStep() / max(1, n)
                s = int(now)
                self.over[i] = now - s
                bar.setValue(bar.value() - s)

    def _two(self, m: dict) -> None:
        k, a = m.get("k"), _nums(m.get("a"), 2)
        if k == "start" and a:
            self._two_end()
            self.lift()
            g = self.s.spot(*a)
            w, c = self._child(g)
            if c is None or QApplication.activePopupWidget() is not None:
                return
            own = c
            while own is not None and not hasattr(own, "tablet_gesture"):
                own = None if own.isWindow() else own.parentWidget()
            v = c
            while v is not None and not (_own_wheel(v) or isinstance(v, QAbstractScrollArea)):
                v = None if v.isWindow() else v.parentWidget()
            view = isinstance(v, QGraphicsView)
            canvas = v is not None and (view or not isinstance(v, QAbstractScrollArea)) and v.width() > 200
            ctrl = view or type(v).__name__ == "VectorCanvas"
            self.two = {"w": w, "c": c, "own": own, "canvas": canvas, "ctrl": ctrl, "g": g, "z": 0.0, "mid": False}
        elif k == "move" and a and self.two:
            d, g = self.two, self.s.spot(*a)
            z = _nums([m.get("z", 1)], 1)
            z = min(max(z[0], .5), 2.0) if z else 1.0
            dx, dy = g.x() - d["g"].x(), g.y() - d["g"].y()
            d["g"] = g
            try:
                if d["own"] is not None and d["own"].tablet_gesture(QPointF(d["own"].mapFromGlobal(g)), dx, dy, z):
                    return
                if not d["canvas"]:
                    return self._scroll(g, dx, dy)
                step = math.log(ZOOM_STEP_CTRL if d["ctrl"] else ZOOM_STEP)
                d["z"] += math.log(z)
                if abs(d["z"]) >= step:
                    s = math.copysign(1, d["z"])
                    d["z"] -= s * step
                    self._mid(d, g, False)
                    self._wheel(d["c"], g, 0, 120 * s, Qt.ControlModifier if d["ctrl"] else Qt.NoModifier)
                if dx or dy:
                    self._mid(d, g, True)
            except RuntimeError:
                self.two = None
        elif k == "end":
            self._two_end()

    def _mid(self, d: dict, g: QPointF, on: bool) -> None:
        self.dev = self.pen
        if on and not d["mid"]:
            self._mouse(d["w"], QEvent.MouseButtonPress, g, Qt.MiddleButton, Qt.MiddleButton)
        elif on:
            self._mouse(d["w"], QEvent.MouseMove, g, Qt.NoButton, Qt.MiddleButton)
        elif d["mid"]:
            self._mouse(d["w"], QEvent.MouseButtonRelease, g, Qt.MiddleButton, Qt.NoButton)
        self.click = (0.0, QPointF(), Qt.NoButton)
        d["mid"] = on

    def _two_end(self) -> None:
        d, self.two = self.two, None
        if d and d["mid"]:
            self._mid(d, d["g"], False)

    def rest(self) -> None:
        self.q.clear()
        self._two_end()
        self.lift()


def _own_wheel(w: QWidget) -> bool:
    """¿Tiene su propia rueda (un lienzo de PhootFlow) o la de Qt?"""
    return any("wheelEvent" in c.__dict__ for c in type(w).__mro__ if not c.__module__.startswith(("PySide6", "Shiboken", "builtins")))


# ---------------------------------------------------------------------- todo junto
class Tablet(QObject):
    """`cable()` o `wifi()` para abrir, `accept(sí)`, `close()`. `changed` = algo que enseñar; lo que hay, en `state` y `why`."""

    changed = Signal()
    _said = Signal(str, object, object)
    _net = Signal(object, str, object)

    OFF, BUSY, WAIT, ASK, ON, LOST = "off", "busy", "wait", "ask", "on", "lost"

    def __init__(self, main: QWidget, adb=None, look=None, address=None):
        super().__init__(main)
        self.main = main
        self.screen, self.hands = Screen(main), Hands(Screen(main))
        self.hands.s = self.screen
        self._adb, self._look, self._address = adb, look, address
        self.link: TC.Link | None = None
        self.state, self.why, self.way, self.ask, self.name, self.test = self.OFF, "", "", ("", ""), "", None
        self.wall = ""
        self._home = None                                   # cómo estaba la ventana antes de `fit`
        self.dirty, self.echo, self.min = False, 0, False
        self._soon, self._shot, self._looking = False, 0.0, False
        self._said.connect(self._on)
        self._net.connect(self._ready)
        self.beat = QTimer(self, interval=250, timeout=self._beat)
        self._watched: set[int] = set()

    # -------------------------------------------------------------- abrir y cerrar
    def cable(self) -> None:
        self.close()
        self.way = "cable"
        self._adb = self._adb or TC.Adb()
        if not self._adb.exe:
            return self._put(self.OFF, "noadb")
        self._open("127.0.0.1")
        if self.link:
            self.plug()

    def plug(self, quiet: bool = False) -> None:
        """Busca la tablet en el cable y le abre la página. Se repite sola (`quiet`) mientras falte conectarla o permitirlo."""
        ln, adb = self.link, self._adb
        if ln is None:
            return
        if not ln.fresh() and self.state != self.ON:
            ln.again()
        if quiet:
            if self.state != self.WAIT or self.why not in RETRY:
                return
            self._looking = True
        else:
            self._put(self.BUSY)
        url = ln.url()
        threading.Thread(target=lambda: self._tell(self._net, ln, adb.connect(ln.port, url), None), daemon=True).start()

    def wifi(self) -> None:
        self.close()
        self.way = "wifi"
        self._put(self.BUSY)
        from live import pcnet, receive
        look, where = self._look or pcnet.look, self._address or receive.pc_address

        def ask():
            a = where()
            self._tell(self._net, None, a, look(a))
        threading.Thread(target=ask, daemon=True).start()

    @staticmethod
    def _tell(sig, *a) -> None:
        try:
            sig.emit(*a)
        except RuntimeError:                                # la ventana ya no está
            pass

    def _ready(self, ln, what: str, net) -> None:
        looking, self._looking = self._looking, False
        if ln is not self.link or self.state != self.BUSY and not (looking and self.state == self.WAIT):
            return
        if ln is not None:                                  # el cable
            why = "" if what == "ok" else what
            if not looking or why != self.why:
                self._put(self.WAIT, why)
            if why in RETRY:
                QTimer.singleShot(LOOK_AGAIN, self, lambda: self.plug(True) if ln is self.link else None)
            return
        if what in ("", "127.0.0.1"):
            return self._put(self.OFF, "nonet")
        if net.get("public"):
            return self._put(self.OFF, "public")
        self.wall = net.get("wall", "")
        self._open(what)
        if self.link:
            self._put(self.WAIT)

    def _open(self, address: str) -> None:
        ln: list = []
        try:
            self.link = TC.Link(lambda k, d: self._tell(self._said, k, d, ln[0]) if ln else None, address)
        except (OSError, ValueError):
            self.link = None
            return self._put(self.OFF, "port")
        ln.append(self.link)
        self.beat.start()

    def accept(self, yes: bool) -> None:
        if self.link and self.state == self.ASK:
            self._put(self.BUSY if yes else self.WAIT)
            self.link.answer(yes)

    def close(self, why: str = "") -> None:
        ln, self.link = self.link, None
        self.beat.stop()
        if self._home is not None:
            self.fit()
        self._unwatch()
        self.hands.rest()
        if ln:
            ln.close()
            if self.way == "cable" and self._adb:
                threading.Thread(target=self._adb.close, daemon=True).start()
        self.test = None
        if self.state != self.OFF or why:
            self._put(self.OFF, why)

    def _put(self, state: str, why: str = "") -> None:
        self.state, self.why = state, why
        self.changed.emit()

    # -------------------------------------------------------------- lo que cuenta la conexión (ya en el hilo de la ventana)
    def _on(self, k: str, d, ln) -> None:
        if ln is not self.link or ln is None:
            return
        if k == "msg":
            if d.get("t") == "test":
                self.test = {x: d.get(x) for x in ("kind", "p", "tilt", "erase", "button", "hz")}
                return self.changed.emit()
            if d.get("t") == "fit":
                return self.fit()
            self.hands.q.append(d)
            self.hands.drain()
            if self.link is not None:
                self._later()
        elif k == "ready":
            if self.dirty:
                self._later()
        elif k == "ask":
            self.ask = d
            self._put(self.ASK)
        elif k == "in":
            self.name, self.dirty, self.min, self.echo = d, True, False, 0
            self._watch()
            self._put(self.ON)
            self._later()
        elif k == "all":
            self._mark()
        elif k == "refused":
            ln.again()
            self._put(self.WAIT, "refused")
        elif k == "out":
            self.hands.rest()
            self._put(self.LOST)
        elif k == "closed":
            self.close("bad" if d == "bad" else "")

    # -------------------------------------------------------------- mandar la imagen
    def _watch(self) -> None:
        for w in self.screen.windows():
            if id(w) not in self._watched:
                self._watched.add(id(w))
                w.installEventFilter(self)
                w.destroyed.connect(lambda _=None, i=id(w): self._watched.discard(i))

    def _unwatch(self) -> None:
        for w in QApplication.topLevelWidgets():
            if id(w) in self._watched:
                w.removeEventFilter(self)
        self._watched.clear()

    def eventFilter(self, _o, e) -> bool:  # noqa: N802
        t = e.type()
        if t == QEvent.UpdateRequest:
            self.echo = self.hands.last                     # lo ya entregado entra en este dibujo
            self._mark()
        elif t in (QEvent.Hide, QEvent.Show, QEvent.Move, QEvent.Resize):
            self._mark()
        return False

    def _mark(self) -> None:
        self.dirty = True
        self._later()

    def _later(self) -> None:
        if not self._soon:
            self._soon = True
            QTimer.singleShot(0, self._shoot)

    def _shoot(self) -> None:
        self._soon = False
        st = self.link.stream if self.link else None
        if st is None or not self.dirty or not st.ready():
            return
        now = time.monotonic()
        if now - self._shot < PACE:                         # la pantalla de la tablet no va más deprisa
            self._soon = True
            return QTimer.singleShot(4, self._shoot)
        self._shot = now
        im = self.screen.grab()
        if im is not None:
            self.dirty = False
            st.offer(im, self.echo)

    def _beat(self) -> None:
        """Por si algo cambió sin avisar (vistas 3D, un menú nuevo), y lo que no se mueve solo."""
        ln = self.link
        if ln is None:
            return
        if self.state == self.WAIT and not ln.fresh() and ln.asking is None:
            return self.close("old")
        if self.state != self.ON:
            return
        self._watch()
        gone = not self.screen.visible()
        if gone != self.min and ln.sock:
            self.min = gone
            s = ln.sock
            threading.Thread(target=lambda: _quiet(s, on=gone), daemon=True).start()
        self._mark()
        self.changed.emit()

    def fit(self) -> None:
        """La ventana toma la forma de la tablet, para que todo se vea más grande; otra vez, o al desconectar, vuelve a como estaba."""
        m, st = self.main, self.link.stream if self.link else None
        if self._home is not None:
            geo, state = self._home
            self._home = None
            m.setWindowState(state)
            if not state & (Qt.WindowMaximized | Qt.WindowFullScreen):
                m.setGeometry(geo)
            return
        if st is None or not all(st.size) or m.isMinimized() or m.screen() is None:
            return
        a = m.screen().availableGeometry()
        w = min(FIT, a.width())
        h = round(w * st.size[1] / st.size[0])
        if h > a.height() - 40:
            w, h = round((a.height() - 40) * w / h), a.height() - 40
        self._home = (m.normalGeometry() if m.isMaximized() else m.geometry(), m.windowState())
        m.setWindowState(Qt.WindowNoState)
        m.setGeometry(a.x() + (a.width() - w) // 2, a.y() + 32 + max(0, a.height() - 32 - h) // 2, w, h)

    def numbers(self) -> tuple[float | None, float]:
        st = self.link.stream if self.link else None
        return (st.latency(), st.fps()) if st else (None, 0.0)


def _quiet(s, on: bool) -> None:
    try:
        s.text(t="min", on=on)
    except TC.Closed:
        pass


# ---------------------------------------------------------------------- botón y panel
WHY = {
    "noadb": "Para el cable hace falta «adb», de Google, y no está en este PC. Prueba por la wifi de casa.",
    "none": "Conecta la tablet con el cable. Solo la primera vez, prepárala así:\n\n"
            "1. En la tablet, abre Ajustes › Acerca de la tablet y toca 7 veces «Número de compilación».\n"
            "2. Vuelve a Ajustes y busca «Depuración por USB». Actívala.\n"
            "3. Cuando la tablet pregunte, marca «Permitir siempre» y toca «Permitir».\n\n"
            "Sigo buscándola: al encontrarla, PhootFlow se abre solo en ella. Si la acabas de activar y no sale, quita y pon el cable.",
    "allow": "Ya veo la tablet. En ella, marca «Permitir siempre desde este ordenador» y toca «Permitir». Después sigue sola.",
    "many": "Hay varios aparatos conectados. Deja solo la tablet.",
    "error": "El cable no responde. Desconéctalo, vuelve a conectarlo y busca otra vez.",
    "nonet": "Este PC no está en ninguna red.",
    "public": "Windows tiene esta red como pública, y ahí no lo abro: la pantalla va sin cifrar.\n\n"
              "Si es la de tu casa, díselo a Windows: Configuración › Red e Internet › Propiedades de la red › «Red privada». Después, vuelve a intentarlo.\n\n"
              "Si no es tuya, usa el cable.",
    "port": "No se puede abrir la conexión en este PC.",
    "bad": "Alguien ha probado claves que no valen. Lo he cerrado.",
    "old": "El código ha caducado sin usarse.",
    "refused": "No la has aceptado. Este código es nuevo.",
}


def _text(t: str = "", name: str = "muted") -> QLabel:
    x = QLabel(t)
    x.setObjectName(name)
    x.setTextFormat(Qt.PlainText)
    x.setWordWrap(True)
    return x


class Panel(QDialog):
    def __init__(self, tab: Tablet, parent: QWidget):
        super().__init__(parent)
        from live.ui_kit import QrView
        self.t = tab
        self.setWindowTitle(tr("Tablet"))
        self.setFixedWidth(360)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(10)
        self.head, self.info = _text(name="h2"), _text()
        self.qr = QrView(220)
        self.num = _text()
        self.num.setAlignment(Qt.AlignCenter)
        self.num.setStyleSheet(f"font-size: 40px; font-weight: 700; color: {T.TEXT_STRONG};")
        self.pen = _text()
        self.b1, self.b2, self.b3 = QPushButton(), QPushButton(), QPushButton()
        self.b1.setObjectName("primary")
        v.addWidget(self.head)
        v.addWidget(self.info)
        v.addWidget(self.qr, 0, Qt.AlignHCenter)
        v.addWidget(self.num)
        v.addWidget(self.pen)
        for b in (self.b1, self.b2, self.b3):
            b.setAutoDefault(False)
            v.addWidget(b)
        self.do = [None, None, None]
        for i, b in enumerate((self.b1, self.b2, self.b3)):
            b.clicked.connect(lambda _=False, i=i: self.do[i] and self.do[i]())
        tab.changed.connect(self.show_state)
        self.show_state()

    def _set(self, head: str, info: str = "", *buttons, qr: str = "", num: str = "", pen: str = "") -> None:
        self.head.setText(tr(head))
        for w, t in ((self.info, info), (self.num, num), (self.pen, pen)):
            w.setText(t)
            w.setVisible(bool(t))
            w.setMinimumHeight(w.heightForWidth(self.width() - 36) if t else 0)      # si no, un texto largo sale cortado
        self.qr.set(qr)
        self.qr.setVisible(bool(qr))
        for i, b in enumerate((self.b1, self.b2, self.b3)):
            t, fn = buttons[i] if i < len(buttons) else ("", None)
            b.setText(tr(t))
            b.setVisible(bool(t))
            self.do[i] = fn

    def show_state(self) -> None:
        t = self.t
        why = tr(WHY.get(t.why, ""))
        if t.state == t.OFF:
            self._set("Usa tu tablet como pantalla y lápiz", why or tr("Verás en ella la ventana de PhootFlow y podrás pintar con su lápiz. No se instala nada."),
                      ("Por la wifi de casa", t.wifi), ("Por cable", t.cable))
        elif t.state == t.BUSY:
            self._set("Un momento…", tr("Buscando la tablet…") if t.way == "cable" else tr("Mirando la red…"), ("", None), ("Cancelar", t.close))
        elif t.state == t.WAIT and t.way == "cable":
            self._set("Por cable", why or tr("Se ha abierto Chrome en la tablet. Si no lo ves, enfoca este código con ella."), *([("Buscar otra vez", t.plug)] if why else [("", None)]),
                      ("Cancelar", t.close), qr="" if why and t.why != "refused" else t.link.url())
        elif t.state == t.WAIT:
            wall = {"ask": tr("Si Windows pregunta si dejas pasar a PhootFlow (o Python), pulsa «Permitir»: es para que la tablet pueda entrar."), "no": tr("Windows no deja entrar a PhootFlow en esta red. Usa el cable.")}.get(t.wall, "")
            self._set("Por la wifi de casa", "\n".join(x for x in (why, tr("Enfoca el código con la cámara de la tablet, en la misma wifi."), wall,
                      tr("Va sin cifrar: solo en una red de confianza.")) if x), ("", None), ("Cancelar", t.close), qr=t.link.url())
        elif t.state == t.ASK:
            self._set("¿Es tu tablet?", tr("Quiere entrar «{}». Acéptala solo si en ella sale este número:").format(t.ask[1]),
                      ("Aceptar", lambda: t.accept(True)), ("No es la mía", lambda: t.accept(False)), num=t.ask[0])
        elif t.state == t.LOST:
            self._set("Se ha cortado", tr("La tablet vuelve sola en cuanto pueda. Si no, mira el cable o la wifi."),
                      *([("Buscar otra vez", t.plug)] if t.way == "cable" else [("", None)]), ("Desconectar", t.close))
        else:
            ms, fps = t.numbers()
            line = tr("{} · {} fotogramas por segundo").format(tr("Por cable") if t.way == "cable" else tr("Por wifi, sin cifrar"), round(fps))
            if ms is not None:
                line = tr("Retraso: {} ms").format(round(ms)) + "\n" + line
            self._set("Conectada: {}".format(t.name), line, ("", None), ("Desconectar", t.close), pen=self._pen())
        self.adjustSize()

    def _pen(self) -> str:
        d = self.t.test
        if not d:
            return tr("Para ver si el lápiz mide la presión, toca «Probar el lápiz» en la tablet.")
        if d.get("kind") != "pen":
            return tr("En la prueba no se ha usado el lápiz.")
        hz = d.get("hz")
        return " · ".join([tr("Presión: sí") if d.get("p") else tr("Presión: no cambia"), tr("Inclinación: sí") if d.get("tilt") else tr("Inclinación: no")]
                          + ([tr("Goma: sí")] if d.get("erase") else []) + ([tr("{} puntos/s").format(hz)] if isinstance(hz, int) and hz else []))


class Button(QToolButton):
    def __init__(self, tab: Tablet, shell: QWidget):
        super().__init__()
        self.t, self.shell, self.panel, self._was, self._on, self._hit = tab, shell, None, None, False, 0
        self.setObjectName("tabletBtn")
        self.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.setIconSize(QSize(14, 14))
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(tr("Ver PhootFlow en tu tablet y usar su lápiz"))
        self.clicked.connect(self.open)
        tab.changed.connect(self.show_state)
        self.show_state()

    def set_hit(self, px: int) -> None:
        """Alto mínimo para el dedo o el lápiz (0 = el de siempre)."""
        self._hit = px
        self.setIconSize(QSize(18, 18) if px else QSize(14, 14))
        self.show_state()

    def show_state(self) -> None:
        t = self.t
        ms = t.numbers()[0] if t.state == t.ON else None
        text = tr("Tablet") + (f" · {round(ms)} ms" if ms is not None else "")
        c = T.OK if t.state == t.ON else T.WARN if t.state in (t.LOST, t.ASK) else T.MUTED
        if (text, c, self._hit) != self._was:
            self._was = (text, c, self._hit)
            self.setText(text)
            self.setIcon(icons.icon("tablet", 18 if self._hit else 14, c))
            self.setStyleSheet(f"QToolButton#tabletBtn {{ border: 0; background: transparent; color: {c}; font-size: {14 if self._hit else 11.5}px; padding: 3px 6px;"
                               f"{f' min-height: {self._hit - 6}px; min-width: {self._hit - 12}px;' if self._hit else ''} }}"
                               f" QToolButton#tabletBtn:hover {{ color: {T.TEXT}; }}")
        on = t.state == t.ON
        if on and not self._on and self.panel is not None:
            self.panel.hide()                               # en la tablet taparía el trabajo
        self._on = on
        if t.state == t.ASK and self.isVisible() and (self.panel is None or not self.panel.isVisible()):
            self.open()

    def open(self) -> None:
        if self.panel is None:
            self.panel = Panel(self.t, self.shell)
        self.panel.show()
        self.panel.raise_()


def install(shell) -> Button:
    """El botón «Tablet» en la barra de menús, y en Ctrl+K."""
    t = Tablet(shell)
    b = Button(t, shell)
    shell.tablet, shell.tablet_btn = t, b
    shell.menus.add_right(b)
    app = QApplication.instance()
    if app is not None:
        app.aboutToQuit.connect(t.close)
    from actions import bind as AB, registry as R
    R.load_builtin()
    AB.bind(R.SHELL, {"shell.tablet.open": b.open})
    return b

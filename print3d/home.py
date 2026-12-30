"""El inicio de Impresión 3D (Qt): tus trabajos en grande, dibujados como están en su bandeja, y lo que falta para empezar.

`HomePage(vista)`: `list` son los trabajos (`fill`), `steps` lo de la máquina, el material y las piezas (`tell`). Sin ningún trabajo, esos tres pasos son tarjetas
grandes con su dibujo. El dibujo de cada trabajo se hace en el hilo de la vista (`cover`) y se guarda en su carpeta (`portada.png`) hasta que el trabajo cambie.
Los dibujos de los pasos salen de formas hechas aquí: no son de ninguna marca."""
from __future__ import annotations

import math
import os
import time

import numpy as np
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QListWidget, QStackedWidget, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget

import theme as T
import workspaces.view_kit as VK

from . import job as J
from . import picture as PI
from . import piece as P
from . import stage as S
from . import ui_kit as U

NOTE, PIC = Qt.UserRole + 1, Qt.UserRole + 2
W, H = 720, 480                                                # el dibujo de un trabajo
LOW, FOOT = 250, 56
COVER, MOST = "portada.png", 12                                # con más piezas, las primeras


# ---------------------------------------------------------------- dibujos
def _join(parts: list) -> tuple:
    n, ps, ts = 0, [], []
    for p, t in parts:
        ps.append(np.asarray(p, float))
        ts.append(np.asarray(t) + n)
        n += len(p)
    return np.concatenate(ps), np.concatenate(ts)


def cover(cfg: str, doc: dict) -> np.ndarray | None:
    """La primera bandeja, o las piezas en fila si aún no hay ninguna. None sin piezas. En cualquier hilo."""
    parts = []
    by = {x["id"]: x for x in doc["pieces"]}
    tray = next((t for t in doc["trays"] if t), None)
    if tray:
        got = {}
        from . import plate as PL
        for o in tray[:MOST]:
            x = by[o["id"]]
            if x["id"] not in got:
                p, t = J.mesh(cfg, doc, x)
                got[x["id"]] = (P.drop(p), t)
            p, t = got[x["id"]]
            r, d = PL.pose(o, x["size"])
            parts.append((p @ np.asarray(r, float).T + d, t))
    else:
        at = 0.0
        for x in doc["pieces"][:4]:
            p, t = J.mesh(cfg, doc, x)
            p = P.drop(p)
            lo, hi = p.min(axis=0), p.max(axis=0)
            parts.append((p + [at - lo[0], -(lo[1] + hi[1]) / 2, 0], t))
            at += hi[0] - lo[0] + 6
    return PI.draw(*_join(parts), W, H, yaw=-30, pitch=24, bed=S.BED, fill=0.97) if parts else None


def _stamp() -> str:
    return T.THEME["id"]


def read_cover(row: dict) -> QPixmap | None:
    """El guardado, si es de ahora y de este aspecto."""
    f = os.path.join(os.path.dirname(row["path"]), COVER)
    try:
        if os.path.getmtime(f) < os.path.getmtime(row["path"]):
            return None
    except OSError:
        return None
    pm = QPixmap(f)
    return pm if not pm.isNull() and pm.toImage().text("aspecto") == _stamp() else None


def keep_cover(row: dict, pm: QPixmap) -> None:
    im = pm.toImage()
    im.setText("aspecto", _stamp())
    im.save(os.path.join(os.path.dirname(row["path"]), COVER))    # si no se puede, se vuelve a dibujar otro día


def _box(x, y, z, w, d, h) -> tuple:
    p = np.array([[a, b, c] for c in (z, z + h) for a, b in ((x, y), (x + w, y), (x + w, y + d), (x, y + d))], float)
    return p, np.array([[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7], *[f for i in range(4) for f in ([i, (i + 1) % 4, 4 + (i + 1) % 4], [i, 4 + (i + 1) % 4, 4 + i])]])


def _spin(profile, at=(0.0, 0.0), n: int = 64) -> tuple:
    """Un perfil (radio, alto) cerrado sobre el eje, girado."""
    a = np.arange(n) * 2 * np.pi / n
    p = np.concatenate([np.column_stack([r * np.cos(a) + at[0], r * np.sin(a) + at[1], np.full(n, float(z))]) for r, z in profile])
    i, j = np.arange(n), (np.arange(n) + 1) % n
    return p, np.concatenate([np.concatenate([np.column_stack([k * n + i, k * n + j, k * n + n + j]), np.column_stack([k * n + i, k * n + n + j, k * n + n + i])]) for k in range(len(profile) - 1)])


def _shapes(what: int) -> tuple:
    if what == 0:                                              # una máquina cualquiera: base, dos columnas, travesaño y su plataforma
        return _join([_box(0, 0, 0, 90, 74, 14), _box(4, 32, 14, 7, 9, 88), _box(79, 32, 14, 7, 9, 88), _box(4, 32, 102, 82, 9, 7), _box(11, 30, 62, 68, 13, 7),
                      _box(39, 24, 50, 13, 14, 20), _box(16, 8, 17, 58, 58, 3)])
    if what == 1:                                              # un bote y una bobina
        return _join([_spin([(0, 0), (19, 0), (20, 2), (20, 44), (17, 50), (9, 55), (9, 58), (11, 58), (11, 68), (0, 68)]),
                      _spin([(8, 0), (28, 0), (28, 4), (17, 4), (17, 26), (28, 26), (28, 30), (8, 30), (8, 0)], (58, 4))])
    return _join([_spin([(0, 0), (15, 0), (15, 5), (11, 9), (7, 18), (5, 30), (9, 33), (5, 35)] + [(9.5 * math.cos(a), 43 + 9.5 * math.sin(a)) for a in np.linspace(-1.0, math.pi / 2, 12)]),
                  _box(24, -13, 0, 24, 24, 24), _spin([(8, 0), (17, 0), (17, 12), (8, 12), (8, 0)], (72, 0))])


# ---------------------------------------------------------------- los trabajos
class _Card(QStyledItemDelegate):
    def __init__(self, parent, color: str):
        super().__init__(parent)
        self.color = color

    def paint(self, p: QPainter, o, i) -> None:
        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = QRectF(o.rect).adjusted(7, 7, -7, -7)
        on, over = bool(o.state & QStyle.State_Selected), bool(o.state & QStyle.State_MouseOver)
        p.setPen(QPen(QColor(self.color if on else T.EDGE_HOVER if over else T.LINE), 2 if on else 1))
        p.setBrush(QColor(T.SURFACE))
        p.drawRoundedRect(r, 12, 12)
        room, pic = r.adjusted(12, 10, -12, -FOOT), i.data(PIC)
        if isinstance(pic, QPixmap) and not pic.isNull():
            k = min(room.width() / pic.width(), room.height() / pic.height())
            w, h = pic.width() * k, pic.height() * k
            p.drawPixmap(QRectF(room.center().x() - w / 2, room.center().y() - h / 2, w, h), pic, QRectF(pic.rect()))
        elif i.data(Qt.DecorationRole) is not None:
            i.data(Qt.DecorationRole).paint(p, QRectF(room.center().x() - 24, room.center().y() - 24, 48, 48).toRect())
        elif pic:
            p.setPen(QColor(T.MUTED))
            p.drawText(room, Qt.AlignCenter | Qt.TextWordWrap, pic)
        f = QFont(o.font)
        f.setBold(True)
        name, _s, more = i.data(Qt.DisplayRole).partition("  ·  ")
        line = QRectF(r.left() + 14, room.bottom() + 4, r.width() - 28, 22)
        for font, color, text in ((f, T.TEXT_STRONG, name), (o.font, T.TEXT, " · ".join(x for x in (more, i.data(NOTE)) if x))):
            p.setFont(font)
            p.setPen(QColor(color))
            p.drawText(line, Qt.AlignVCenter, QFontMetrics(font).elidedText(text, Qt.ElideRight, int(line.width())))
            line.translate(0, 21)
        p.restore()

    def sizeHint(self, _o, _i) -> QSize:
        return self.parent().gridSize()


@T.picture
def step_picture(k: int) -> QPixmap:
    """El dibujo de cada paso: 0 la impresora, 1 el material, 2 las piezas."""
    return U.pixmap(PI.draw(*_shapes(k), 560, 420, yaw=-30, pitch=22, bed=S.BED))


class Jobs(QListWidget):
    """Los trabajos llenan el sitio: cuantos menos, más grandes; muchos, se desplazan."""

    def __init__(self, color: str):
        super().__init__()
        self.setObjectName("grid")
        self.setViewMode(QListWidget.IconMode)
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setUniformItemSizes(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.setMouseTracking(True)
        self.setMinimumHeight(220)
        self.setAccessibleName("Trabajos")
        self.setItemDelegate(_Card(self, color))
        self.model().rowsInserted.connect(self.lay)
        self.model().modelReset.connect(self.lay)

    def lay(self, *_a) -> None:
        w, h, n = self.width() - 6, self.height() - 6, max(1, self.count())

        def seen(c: int) -> float:                             # lo ancho que se ve un dibujo de 3 a 2 con tantas columnas
            return min(w / c, (h / math.ceil(n / c) - FOOT) * W / H)
        cols = max(range(1, max(1, w // LOW) + 1), key=seen)
        fits = seen(cols) >= LOW * .8
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff if fits else Qt.ScrollBarAlwaysOn)      # que su sitio no quite una columna
        if fits:
            cell = QSize(w // cols, h // math.ceil(n / cols))
        else:
            w -= 14
            cols = max(1, w // (LOW + 40))
            cell = QSize(w // cols, w // cols * H // W + FOOT)
        if cell != self.gridSize():
            self.setGridSize(cell)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.lay()


class _Pic(QWidget):
    THEMED = ("pm",)

    def __init__(self, pm: QPixmap):
        super().__init__()
        self.pm = pm
        self.setMinimumHeight(90)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        k = min(self.width() / self.pm.width(), self.height() / self.pm.height())
        w, h = self.pm.width() * k, self.pm.height() * k
        p.drawPixmap(QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h), self.pm, QRectF(self.pm.rect()))


# ---------------------------------------------------------------- la página
class HomePage(VK.Page):
    def __init__(self, view):
        super().__init__("Tus trabajos", "Prepara tus piezas y ábrelas en el programa de tu impresora. PhootFlow no la enciende ni habla con ella.")
        self.v = view
        self.b_open = self.ghost("Abrir", "open", "Abre el trabajo elegido")
        self.primary("  Nuevo trabajo", "plus").clicked.connect(lambda: view.new_project())
        self.list = Jobs(view.color)
        self.list.itemActivated.connect(lambda it: view.open_project(it.data(Qt.UserRole)))
        self.b_open.clicked.connect(lambda: self.list.currentItem() and view.open_project(self.list.currentItem().data(Qt.UserRole)))
        VK.needs(self.list, self.b_open, tip="Elige antes un trabajo")
        self.stack = QStackedWidget()
        work = QWidget()
        h = QHBoxLayout(work)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(16)
        h.addWidget(self.list, 1)
        side = QWidget()
        side.setFixedWidth(280)
        self.side = QVBoxLayout(side)
        self.side.setContentsMargins(0, 7, 0, 0)
        self.side.setSpacing(10)
        h.addWidget(side)
        big = QWidget()
        self.big = QHBoxLayout(big)
        self.big.setContentsMargins(0, 0, 0, 0)
        self.big.setSpacing(16)
        self.stack.addWidget(work)
        self.stack.addWidget(big)
        self.add(self.stack, 1)
        self.fill()

    def theme_changed(self) -> None:
        self.v.repaint_covers()

    def tell(self, any_job: bool, steps: list) -> None:
        """`steps`: [(hecho, título, frase, botón, función)]."""
        self.set_title("Tus trabajos" if any_job else "Tu primer trabajo")
        self.b_open.setVisible(any_job)
        self.stack.setCurrentIndex(0 if any_job else 1)
        VK.clear_layout(self.side)
        VK.clear_layout(self.big)
        for k, (done, title, text, label, fn) in enumerate(steps):
            if any_job:
                self.side.addWidget(U.Notice("ok" if done else "info", title, text, ((label, fn),)))
            else:
                self.big.addWidget(self._step(k, done, title, text, label, fn), 1)
        self.side.addStretch(1)

    def _step(self, k: int, done: bool, title: str, text: str, label: str, fn) -> QFrame:
        f = QFrame()
        f.setObjectName("p3Step")
        f.setStyleSheet(f"QFrame#p3Step {{ background: {T.SURFACE}; border: 1px solid {T.OK if done else T.LINE}; border-radius: 12px; }}")
        v = QVBoxLayout(f)
        v.setContentsMargins(18, 14, 18, 16)
        v.setSpacing(6)
        v.addWidget(_Pic(step_picture(k)), 1)
        t = QLabel(f"{k + 1} · {title}")
        t.setStyleSheet(f"color: {T.TEXT_STRONG}; font-size: 17px; font-weight: 700;")
        t.setWordWrap(True)
        s = QLabel(text)
        s.setWordWrap(True)
        b = VK.button(label, "ghost", "check" if done else None)
        b.clicked.connect(lambda _=False: fn())
        for w in (t, s, b):
            v.addWidget(w)
        return f


def when(t: float) -> str:
    d = time.localtime(t)
    now = time.localtime()
    return "hoy, " + time.strftime("%H:%M", d) if d[:3] == now[:3] else time.strftime("%d/%m/%Y", d)

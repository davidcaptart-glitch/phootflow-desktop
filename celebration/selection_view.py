"""Sección «Selección» de CELEBRATION STUDIO (Qt; lámina aprobada D-320). Lógica en `celebration.curation`.

- «Por momentos»: a la izquierda, los momentos con lo que se propone de cada uno; en el centro, las propuestas y las
  demás. «La historia»: lo elegido, momento a momento, en tres órdenes (el del tipo de evento, por la hora, el mío).
- Nada se elige solo: elegir o dejar fuera es siempre un clic, y todo se deshace con Ctrl+Z. No cambia las estrellas ni
  las descartadas de Events y no mueve ningún archivo.
- Con 10.000 fotos: la caché de Events se lee en un hilo (y solo si ha cambiado) y las rejillas pintan y leen solo las
  miniaturas que se ven (`celebration.thumbs`).
"""
from __future__ import annotations

import copy
import os
import threading

from PySide6.QtCore import QObject, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QListWidget, QListWidgetItem, QMenu, QPushButton, QScrollArea, QStackedWidget, QStyle,
                               QStyledItemDelegate, QVBoxLayout, QWidget)

import celebration.curation as CU
import celebration.model as CM
import celebration.photos as CPH
import celebration.thumbs as CT
import icons as I
import shell_inside_old as OLD
import theme
import workspaces.photo_sessions as PS
import workspaces.view_kit as VK

ROLE = Qt.UserRole
NONE_ROW = "·sin"                     # la fila «Sin momento»
REST = (("burst", "Una por ráfaga"), ("all", "Todas"), ("discarded", "Descartadas en EVENTS"),
        ("out", "Las que he dejado fuera"))
BIG_BURST = 24                       # de una ráfaga más larga, las demás van en rejilla
FEMININE = {"boda", "comunion", "quinceanera", "pedida", "despedida", "graduacion", "familiar", "fiesta_privada",
            "otra"}


def plural(n: int, one: str, many: str) -> str:
    return f"{n:,} {one if n == 1 else many}".replace(",", ".")


def _hm(p: dict, secs: bool = False) -> str:
    return p["time"].strftime("%H:%M:%S" if secs else "%H:%M") if p.get("time") else "sin hora"


def _label(text: str, name: str = "", wrap: bool = True) -> QLabel:
    lab = QLabel(text)
    if name == "h2":
        lab.setStyleSheet(f"color: {theme.TEXT_STRONG}; font-weight: 600;")
    elif name:
        lab.setObjectName(name)
    lab.setWordWrap(wrap)
    return lab


def _color(lab: QLabel, color: str) -> QLabel:
    lab.setStyleSheet(f"color: {color};")
    return lab


def _scroll(margins=(22, 14, 22, 20)) -> tuple[QScrollArea, QVBoxLayout]:
    a = QScrollArea()
    a.setWidgetResizable(True)
    a.setFrameShape(QFrame.NoFrame)
    a.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    body = QWidget()
    lay = QVBoxLayout(body)
    lay.setContentsMargins(*margins)
    lay.setSpacing(12)
    a.setWidget(body)
    return a, lay


class _Reader(QObject):
    done = Signal(int, object, object)


class RowDelegate(QStyledItemDelegate):
    """Una fila de momentos: hora (o número), nombre y, a la derecha, lo que hay, con el nombre de su color en `theme`."""

    def sizeHint(self, opt, idx) -> QSize:
        return QSize(180, max(32, opt.fontMetrics.height() + 16))

    def paint(self, p, opt, idx) -> None:
        left, name, right, color, strong = idx.data(ROLE + 1)
        r = opt.rect
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        sel = opt.state & QStyle.State_Selected
        if sel or opt.state & QStyle.State_MouseOver:
            c = QColor(OLD.tone(opt.widget) if sel else theme.SURFACE_3)
            c.setAlphaF(0.16 if sel else 1)
            p.fillRect(r, c)
        if sel:
            p.fillRect(QRect(r.left(), r.top(), 2, r.height()), QColor(OLD.tone(opt.widget)))
        f = QFont(opt.font)
        p.setFont(f)
        fm = opt.fontMetrics
        w = fm.horizontalAdvance(right) + 6
        p.setPen(QColor(getattr(theme, color)))
        p.drawText(r.adjusted(0, 0, -12, 0), Qt.AlignRight | Qt.AlignVCenter, right)
        p.setPen(QColor(theme.MUTED))
        p.drawText(r.adjusted(12, 0, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, left)
        f.setWeight(QFont.DemiBold if strong else QFont.Normal)
        p.setFont(f)
        x = 58 if left or strong else 12
        p.setPen(QColor(theme.TEXT_STRONG if strong else theme.MUTED))
        box = r.adjusted(x, 0, -w - 14, 0)
        p.drawText(box, Qt.AlignLeft | Qt.AlignVCenter, p.fontMetrics().elidedText(name, Qt.ElideRight, box.width()))
        p.restore()


class Photo(QWidget):
    """Una foto: su miniatura y, si llega, la grande. `fit` = entera; si no, llenando el hueco."""

    def __init__(self, thumbs: CT.Thumbs, path: str, fit: bool = False, border: str = ""):
        super().__init__()
        self.thumbs, self.path, self.fit, self.border = thumbs, path, fit, border
        self.big: QPixmap | None = None
        thumbs.ready.connect(self._ready)

    def _ready(self, path: str) -> None:
        if path == self.path:
            self.update()

    def set_photo(self, path: str) -> None:
        self.path, self.big = path, None
        self.update()

    def set_big(self, pm: QPixmap) -> None:
        self.big = pm
        self.update()

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        pm = self.big or self.thumbs.get(self.path)
        r = QRectF(self.rect())
        if self.fit and pm is not None and not pm.isNull():
            s = pm.size().scaled(self.size(), Qt.KeepAspectRatio)
            r = QRectF((self.width() - s.width()) / 2, (self.height() - s.height()) / 2, s.width(), s.height())
        CT.cover(p, r, pm, 8)
        if self.border:
            p.setPen(QPen(QColor(self.border), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 8, 8)


class Strip(QWidget):
    """Tira de una línea con las fotos de alrededor de la que se mira."""
    picked = Signal(str)
    W, GAP = 92, 6

    def __init__(self, thumbs: CT.Thumbs):
        super().__init__()
        self.thumbs = thumbs
        self.rows: list = []                 # (clave, miniatura, color del borde)
        self.cur = 0
        self.setFixedHeight(64)
        thumbs.ready.connect(lambda _p: self.update())

    def set_rows(self, rows: list, cur: int) -> None:
        self.rows, self.cur = rows, cur
        self.update()

    def _first(self) -> tuple[int, int]:
        n = max(1, (self.width() + self.GAP) // (self.W + self.GAP))
        return max(0, min(self.cur - n // 2, len(self.rows) - n)), n

    def paintEvent(self, e) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        a, n = self._first()
        for k, (_key, th, color) in enumerate(self.rows[a:a + n]):
            r = QRectF(k * (self.W + self.GAP) + 1, 1, self.W - 2, self.height() - 2)
            here = a + k == self.cur
            CT.cover(p, r, self.thumbs.get(th), 5, 1.0 if here else 0.7)
            if here or color:
                p.setPen(QPen(QColor(OLD.tone(self) if here else color), 2))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(r, 5, 5)

    def mousePressEvent(self, e) -> None:
        a, n = self._first()
        i = a + int(e.position().x() // (self.W + self.GAP))
        if a <= i < min(len(self.rows), a + n):
            self.picked.emit(self.rows[i][0])


class StoryDelegate(QStyledItemDelegate):
    """Un momento de la historia: asa, número, nombre y la tira de lo elegido."""

    def __init__(self, sec: "SelectionSection"):
        super().__init__()
        self.sec = sec

    def sizeHint(self, opt, idx) -> QSize:
        return QSize(300, 74)

    def paint(self, p, opt, idx) -> None:
        mid = idx.data(ROLE)
        name, ps = self.sec.story_rows.get(mid, ("", []))
        r = QRectF(opt.rect).adjusted(0, 4, -4, -4)
        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        sel = bool(opt.state & QStyle.State_Selected)
        p.setPen(QPen(QColor(OLD.tone(opt.widget) if sel else theme.LINE), 1))
        p.setBrush(QColor(theme.SURFACE_2))
        p.drawRoundedRect(r, 8, 8)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.MUTED))
        for i in range(6):
            p.drawEllipse(QPointF(r.left() + 13 + 5 * (i % 2), r.center().y() - 6 + 6 * (i // 2)), 1.3, 1.3)
        f = QFont(opt.font)
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        p.setPen(QColor(OLD.tone(opt.widget, theme.ACCENT_HOVER)))
        p.drawText(QRectF(r.left() + 26, r.top(), 26, r.height()), Qt.AlignCenter, str(idx.row() + 1))
        p.setPen(QColor(theme.TEXT_STRONG))
        fm = p.fontMetrics()
        p.drawText(QRectF(r.left() + 60, r.center().y() - fm.height(), 180, fm.height()), Qt.AlignLeft,
                   fm.elidedText(name, Qt.ElideRight, 178))
        p.setFont(opt.font)
        p.setPen(QColor(theme.MUTED if ps else theme.FAINT))
        p.drawText(QRectF(r.left() + 60, r.center().y() + 1, 180, fm.height()), Qt.AlignLeft,
                   plural(len(ps), "foto", "fotos") if ps else "nada elegido")
        h, x = r.height() - 14, r.left() + 250
        w = h * 1.5
        fits = max(0, int((r.right() - 8 - x + 6) // (w + 6)))
        show = len(ps) if len(ps) <= fits else max(0, fits - 1)
        for i, ph in enumerate(ps[:show]):
            box = QRectF(x + i * (w + 6), r.top() + 7, w, h)
            CT.cover(p, box, self.sec.thumbs.get(ph["thumb"]), 5)
            p.setPen(QPen(QColor(theme.OK), 1.5))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(box, 5, 5)
        if show < len(ps) and fits:
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(x + show * (w + 6), r.top(), w, r.height()), Qt.AlignCenter, f"+{len(ps) - show}")
        p.restore()


class Fullscreen(QDialog):
    """La historia, foto a foto, a pantalla completa. ← → pasan; Esc sale."""

    def __init__(self, sec: "SelectionSection", rows: list, start: int = 0):
        super().__init__(sec.page)
        self.setWindowTitle("La historia")
        self.setObjectName("root")
        self.sec, self.rows, self.i = sec, rows, start
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 10)
        self.photo = Photo(sec.thumbs, "", fit=True)
        self.text = _label("", "muted")
        self.text.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.photo, 1)
        lay.addWidget(self.text)
        self.large = CT.Large(self)
        self.large.ready.connect(lambda k, img: self.photo.set_big(QPixmap.fromImage(img))
                                 if self.rows and k == self.rows[self.i][1]["key"] else None)
        self.show_at(start)

    def show_at(self, i: int) -> None:
        if not self.rows:
            return
        self.i = max(0, min(len(self.rows) - 1, i))
        name, p = self.rows[self.i]
        self.photo.set_photo(p["thumb"])
        self.text.setText(f"{name}  ·  {self.i + 1} de {len(self.rows)}  ·  ← → para pasar, Esc para salir")
        self.large.ask(p["key"], *self.sec.files_of(p))

    def keyPressEvent(self, e) -> None:
        if e.key() in (Qt.Key_Right, Qt.Key_Down, Qt.Key_Space, Qt.Key_PageDown):
            self.show_at(self.i + 1)
        elif e.key() in (Qt.Key_Left, Qt.Key_Up, Qt.Key_PageUp):
            self.show_at(self.i - 1)
        else:
            super().keyPressEvent(e)

    def mousePressEvent(self, e) -> None:
        self.show_at(self.i + (1 if e.position().x() > self.width() / 3 else -1))


class SelectionSection(QObject):
    """La sección: `page` va al marco del espacio. `sync` = leer sin hilo (pruebas). `loaded` = fotos leídas."""
    loaded = Signal()

    def __init__(self, view, sync: bool = False):
        super().__init__(view)
        self.v, self.sync = view, sync
        self.thumbs = CT.Thumbs(self)
        self.large = CT.Large(self)
        self.large.ready.connect(self._large_ready)
        self.reader = _Reader(self)
        self.reader.done.connect(self._read_done)
        self.gen, self.sig, self.reading = 0, None, False
        self._clear_data()
        self.mode, self.moment, self.cur, self.burst_n = "moment", None, "", 0
        self.rest = "burst"
        self.marked: set = set()             # en «Sin momento»: las que se van a pasar
        self.last_out: tuple | None = None   # (la quitada, la que entra o None)
        self.page = self._build()

    @property
    def doc(self) -> dict | None:
        return self.v.doc

    # ------------------------------------------------------------------ construcción
    def _build(self) -> QWidget:
        page = QWidget()
        h = QHBoxLayout(page)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        left = QFrame()
        left.setObjectName("sidebar")
        left.setFixedWidth(250)
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 10, 0, 6)
        lv.setSpacing(6)
        head = QHBoxLayout()
        head.setContentsMargins(12, 0, 12, 0)
        self.l_title = _label("Momentos", "h2", False)
        self.l_what = _label("propuestas", "faint", False)
        head.addWidget(self.l_title)
        head.addStretch(1)
        head.addWidget(self.l_what)
        lv.addLayout(head)
        self.list = QListWidget()
        self.list.setItemDelegate(RowDelegate(self.list))
        self.list.setFrameShape(QFrame.NoFrame)
        self.list.setMouseTracking(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.currentItemChanged.connect(self._row_changed)
        self.list.itemClicked.connect(self._row_clicked)
        lv.addWidget(self.list, 1)
        self.side = left
        h.addWidget(self.v.float_list(left, self.list, "Momentos"))
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        self.bar = QWidget()
        b = QHBoxLayout(self.bar)
        b.setContentsMargins(22, 12, 22, 4)
        b.setSpacing(10)
        seg = QFrame()
        seg.setObjectName("segBar")
        sh = QHBoxLayout(seg)
        sh.setContentsMargins(2, 2, 2, 2)
        sh.setSpacing(2)
        self.seg = {}
        for k, t in (("moment", "Por momentos"), ("story", "La historia")):
            x = QPushButton(t)
            x.setObjectName("seg")
            x.setCheckable(True)
            x.setAutoExclusive(True)
            x.setCursor(Qt.PointingHandCursor)
            x.clicked.connect(lambda _=False, k=k: self.set_mode(k))
            sh.addWidget(x)
            self.seg[k] = x
        b.addWidget(seg)
        self.b_chosen = VK.button("", "flat", None, "Ver lo elegido, momento a momento")
        self.b_chosen.clicked.connect(lambda: self.set_mode("done"))
        self.l_prop = _label("", "muted", False)
        self.b_miss = VK.button("", "small", "warn", "Lo que conviene mirar antes de dar por buena la selección")
        self.b_miss.clicked.connect(lambda: self.set_mode("missing"))
        self.b_full = VK.button("Ver a pantalla completa", "ghost", "image")
        self.b_full.clicked.connect(self.fullscreen)
        b.addWidget(self.b_chosen)
        b.addWidget(self.l_prop)
        b.addStretch(1)
        b.addWidget(self.b_miss)
        b.addWidget(self.b_full)
        right.addWidget(self.bar)
        self.stack = QStackedWidget()
        right.addWidget(self.stack, 1)
        h.addLayout(right, 1)
        self.stack.addWidget(self._moment_page())
        self.stack.addWidget(self._photo_page())
        self.p_burst, self.burst_lay = _scroll()
        self.stack.addWidget(self.p_burst)
        self.stack.addWidget(self._story_page())
        self.p_info, self.info_lay = _scroll()
        self.stack.addWidget(self.p_info)
        return page

    def _grid(self, min_w: int = 190) -> CT.PhotoGrid:
        g = CT.PhotoGrid(self.thumbs, theme.ACCENT, min_w)
        g.chosen.connect(self.choose)
        g.left.connect(self.leave)
        g.burst.connect(self.open_burst)
        g.asked.connect(self._menu)
        return g

    def _moment_page(self) -> QWidget:
        self.p_moment, lay = _scroll()
        row = QHBoxLayout()
        self.m_title = _label("", "h1", False)
        self.m_sub = _label("", "muted")
        self.b_accept = VK.button("", "primary")
        self.b_accept.clicked.connect(self.accept)
        self.b_move = VK.button("", "ghost", "clock")
        self.b_move.clicked.connect(lambda: self._move_menu(self._to_move(), self.b_move))
        row.addWidget(self.m_title)
        row.addWidget(self.m_sub, 1)
        row.addWidget(self.b_move)
        row.addWidget(self.b_accept)
        lay.addLayout(row)
        self.out_m = QVBoxLayout()
        lay.addLayout(self.out_m)
        self.g_top = self._grid()
        self.g_top.opened.connect(self.open_photo)
        lay.addWidget(self.g_top)
        rr = QHBoxLayout()
        self.r_title = _label("Las demás", "h2", False)
        self.r_sub = _label("", "muted")
        self.f_rest = QComboBox()
        for k, t in REST:
            self.f_rest.addItem(t, k)
        self.f_rest.currentIndexChanged.connect(self._rest_changed)
        rr.addWidget(self.r_title)
        rr.addWidget(self.r_sub, 1)
        rr.addWidget(self.f_rest)
        lay.addLayout(rr)
        self.g_rest = self._grid()
        self.g_rest.opened.connect(self._rest_clicked)
        lay.addWidget(self.g_rest)
        lay.addStretch(1)
        return self.p_moment

    def _photo_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(22, 10, 22, 16)
        lay.setSpacing(10)
        row = QHBoxLayout()
        self.d_back = VK.button("", "ghost")
        self.d_back.clicked.connect(self.back)
        self.d_pos = _label("", "h2", False)
        self.d_name = _label("", "muted", False)
        row.addWidget(self.d_back)
        row.addWidget(self.d_pos)
        row.addStretch(1)
        row.addWidget(self.d_name)
        lay.addLayout(row)
        mid = QHBoxLayout()
        mid.setSpacing(18)
        self.d_photo = Photo(self.thumbs, "", fit=True)
        self.d_photo.setMinimumSize(320, 240)
        mid.addWidget(self.d_photo, 1)
        side = QWidget()
        side.setFixedWidth(270)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 0)
        self.d_state = _label("", "h2")
        self.d_why = QVBoxLayout()
        sv.addWidget(self.d_state)
        sv.addLayout(self.d_why)
        self.d_choose = VK.button("Elegir", "ghost", "check", "Tecla P")
        self.d_choose.setStyleSheet(f"background: {theme.OK}; color: {theme.CHROME}; font-weight: 600;")
        self.d_choose.setIcon(I.icon("check", 16, theme.CHROME))
        self.d_choose.clicked.connect(lambda: self.choose(self.cur))
        self.d_leave = VK.button("Dejar fuera", "ghost", "x", "Tecla X")
        self.d_leave.clicked.connect(lambda: self.leave(self.cur))
        self.d_undecide = VK.button("Dejarla sin decidir", "ghost")
        self.d_undecide.clicked.connect(lambda: self.undecide(self.cur))
        self.d_burst = VK.button("", "ghost", "layers")
        self.d_burst.clicked.connect(lambda: self.open_burst(self.cur))
        self.d_move = VK.button("Pasar a otro momento…", "ghost", "clock")
        self.d_move.clicked.connect(lambda: self._move_menu([self.cur], self.d_move))
        for b in (self.d_choose, self.d_leave, self.d_undecide, self.d_burst, self.d_move):
            b.setMinimumHeight(34)
            sv.addWidget(b)
        sv.addStretch(1)
        mid.addWidget(side)
        lay.addLayout(mid, 1)
        self.strip = Strip(self.thumbs)
        self.strip.picked.connect(self.open_photo)
        lay.addWidget(self.strip)
        self.out_d = QVBoxLayout()
        lay.addLayout(self.out_d)
        w.setFocusPolicy(Qt.StrongFocus)
        w.keyPressEvent = self._photo_key
        self.p_photo = w
        return w

    def _story_page(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(22, 10, 22, 14)
        row = QHBoxLayout()
        row.addWidget(_label("Orden", "muted", False))
        self.order = {}
        for k in ("profile", "time", "own"):
            b = QPushButton(CM.STORY_ORDERS[k])
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=k: self.set_order(k))
            self.order[k] = b
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(_label("Dentro de cada momento, por la hora", "faint", False))
        lay.addLayout(row)
        self.story_rows: dict = {}
        self.story = QListWidget()
        self.story.setFrameShape(QFrame.NoFrame)
        self.story.setItemDelegate(StoryDelegate(self))
        self.story.setDragDropMode(QAbstractItemView.InternalMove)
        self.story.setDefaultDropAction(Qt.MoveAction)
        self.story.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.story.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.story.model().rowsMoved.connect(lambda *_a: self._story_moved())
        self.story.itemDoubleClicked.connect(lambda it: self.open_moment(it.data(ROLE)))
        self.story.keyPressEvent = self._story_key
        self.thumbs.ready.connect(lambda _p: self.story.viewport().update() if self.mode == "story" else None)
        lay.addWidget(self.story, 1)
        self.story_note = _label("Arrastra un momento para cambiarlo de sitio (o Alt+↑ y Alt+↓): el orden pasa a ser "
                                 "«El mío». No cambia la hora ni el nombre de ninguna foto.", "muted")
        lay.addWidget(self.story_note)
        return w

    # ------------------------------------------------------------------ datos
    def _clear_data(self) -> None:
        self.photos: list = []
        self.by_key: dict = {}
        self.assigned: dict = {}
        self.groups: dict = {}
        self.seqs: dict = {}
        self.sizes: dict = {}
        self.scores: dict = {}
        self.prop: dict = {}
        self._prop_of: tuple | None = None

    def _signature(self) -> tuple | None:
        if self.doc is None:
            return None
        out = [self.doc["id"]]
        for s in self.doc["sources"]:
            work = os.path.join(PS.out_dir(s), ".phootflow")
            for n in ("analisis.json", "revision.json"):
                try:
                    st = os.stat(os.path.join(work, n))
                    out.append((s["id"], st.st_mtime, st.st_size))
                except OSError:
                    out.append((s["id"], 0, 0))
            out.append(tuple(sorted(s["offsets"].items())))
        return tuple(out)

    def reload(self) -> None:
        """Al entrar en la sección (o al deshacer): vuelve a leer Events solo si algo ha cambiado."""
        sig = self._signature()
        if sig is None:
            self.sig = None
            self._clear_data()
            return
        if sig == self.sig and not self.reading:
            self.assign_again()
            return
        if self.sig is None or self.sig[0] != sig[0]:
            self._clear_data()
            self.mode, self.moment, self.last_out = "moment", None, None
        self.gen += 1
        self.sig, self.reading = sig, True
        gen, part = self.gen, {"sources": copy.deepcopy(self.doc["sources"])}

        def work():
            try:
                photos = CPH.collect(part)
                seqs = CU.sequences(photos)
            except Exception:  # noqa: BLE001 — una caché rara no puede dejar la página leyendo para siempre
                photos, seqs = [], {}
            try:
                self.reader.done.emit(gen, photos, seqs)
            except RuntimeError:
                pass
        if self.sync:
            work()
        else:
            self.refresh()
            threading.Thread(target=work, daemon=True).start()

    def _read_done(self, gen: int, photos: list, seqs: dict) -> None:
        if gen != self.gen or self.doc is None:
            return
        self.reading = False
        self.photos, self.seqs, self.sizes = photos, seqs, CU.seq_sizes(seqs)
        self.by_key = {p["key"]: p for p in photos}
        self.assign_again()

    def assign_again(self) -> None:
        """Reparto por momentos y notas de cada foto (cambian si cambia la cronología o se pasa una foto)."""
        self.assigned = CPH.assign(self.doc, self.photos)
        self.groups = {}
        for p in self.photos:
            self.groups.setdefault(self.assigned[p["key"]], []).append(p)
        self.scores = CU.score(self.doc, self.photos, self.assigned)
        self.refresh()
        self.loaded.emit()

    def _propose(self) -> None:
        """La propuesta solo cambia si cambia lo decidido o el reparto: mirar otro momento no la rehace."""
        now = (self.assigned, dict(self.doc["selection"]), [m["status"] for m in self.doc["moments"]])
        if self._prop_of is None or self._prop_of[0] is not now[0] or self._prop_of[1:] != now[1:]:
            self.prop = CU.propose(self.doc, self.photos, self.assigned, self.scores, self.seqs)
            self._prop_of = now

    def pending(self, mid: str) -> list:
        return [k for k in self.prop.get(mid, ()) if self.doc["selection"].get(k) != "in"]

    def picked(self, mid: str) -> list:
        sel = self.doc["selection"]
        return [p for p in self.groups.get(mid, ()) if sel.get(p["key"]) == "in"]

    def moment_name(self, mid) -> str:
        m = CM.item(self.doc, "moments", mid) if mid and mid != NONE_ROW else None
        return m["name"] if m else "Sin momento"

    def files_of(self, p: dict) -> tuple[str, str]:
        s = CM.source(self.doc, p["source"])
        if s is None:
            return "", ""
        stem, ext = os.path.splitext(p["name"])
        out = os.path.join(PS.out_dir(s), "Entrega", "Color")
        done = next((f for f in (os.path.join(out, stem + ".jpg"), os.path.join(out, f"{stem}_{ext[1:]}.jpg"))
                     if os.path.isfile(f)), "")
        return os.path.join(s["folder"], p["name"]), done

    # ------------------------------------------------------------------ pintar todo
    def refresh(self) -> None:
        d = self.doc
        if d is None:
            return
        self._propose()
        chosen = sum(d["selection"].get(p["key"]) == "in" for p in self.photos)
        props = sum(len(self.pending(m)) for m in self.prop)
        ready = bool(self.photos and d["moments"]) and not self.reading
        self.side.setVisible(ready)
        self.bar.setVisible(ready)
        if not ready:
            self._fill_empty()
            return
        ids = {m["id"] for m in d["moments"]} | {NONE_ROW}
        if self.moment not in ids:
            self.moment = next((m["id"] for m in d["moments"] if self.pending(m["id"])), d["moments"][0]["id"])
        if self.mode in ("photo",) and self.cur not in self.by_key:
            self.mode = "moment"
        self.b_chosen.setText(plural(chosen, "elegida", "elegidas"))
        self.b_chosen.setStyleSheet(f"color: {theme.OK}; font-weight: 600;")
        self.l_prop.setText(plural(props, "propuesta", "propuestas"))
        _color(self.l_prop, theme.ACCENT_HOVER if props else theme.MUTED)
        miss = CU.missing(d, self.photos, self.assigned)
        n = len(miss["empty"]) + bool(miss["no_moment"]) + len(self._unread())
        self.b_miss.setVisible(bool(n))
        self.b_miss.setText(f"Lo que falta · {n}")
        self.b_full.setVisible(self.mode == "story" and chosen > 0)
        self.seg["story" if self.mode == "story" else "moment"].setChecked(True)
        self._fill_list(props)
        {"moment": self._fill_moment, "photo": self._fill_photo, "burst": self._fill_burst,
         "story": self._fill_story, "missing": lambda: self._fill_missing(miss),
         "done": lambda: self._fill_done(chosen)}[self.mode]()

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.last_out = None
        self.refresh()

    def _show(self, w: QWidget) -> None:
        self.stack.setCurrentWidget(w)

    def _fill_list(self, props: int) -> None:
        d, story = self.doc, self.mode == "story"
        rows = []
        if story:
            ms = self._story_moments()
            for i, m in enumerate(ms):
                n = len(self.picked(m["id"]))
                rows.append((m["id"], str(i + 1), m["name"], str(n) if n else "—", "MUTED", bool(n)))
        else:
            for m in d["moments"]:
                n, q = len(self.picked(m["id"])), len(self.pending(m["id"]))
                if m["status"] == "omitido":
                    right, color = "no hubo", "FAINT"
                elif not self.groups.get(m["id"]):
                    right, color = "sin fotos", "CROSS_WARN" if m["priority"] == "alta" else "FAINT"
                elif n:
                    right, color = f"✓ {n}" + (f" · {q}" if q else ""), "OK"
                else:
                    right, color = str(q) if q else "—", "ACCENT_HOVER" if q else "FAINT"
                rows.append((m["id"], m["start"], m["name"], right, color, m["status"] != "omitido"))
            none = len(self.groups.get(CPH.NO_MOMENT, ()))
            if none:
                rows.append((NONE_ROW, "", "Sin momento", plural(none, "foto", "fotos"), "CROSS_WARN", False))
        self.l_title.setText(f"La historia · {plural(len(rows), 'momento', 'momentos')}" if story else "Momentos")
        self.l_what.setText("" if story else "propuestas" if props else "elegidas")
        L = self.list
        L.blockSignals(True)
        if [L.item(i).data(ROLE) for i in range(L.count())] != [r[0] for r in rows]:
            L.clear()
            for r in rows:
                it = QListWidgetItem()
                it.setData(ROLE, r[0])
                L.addItem(it)
        for i, r in enumerate(rows):
            L.item(i).setData(ROLE + 1, r[1:])
            L.item(i).setToolTip(r[2])
        at = next((i for i, r in enumerate(rows) if r[0] == self.moment), -1)
        if self.mode in ("missing", "done"):
            at = -1
        L.setCurrentRow(at)
        if at < 0:
            L.clearSelection()
        L.blockSignals(False)

    def _row_changed(self, it, _old=None) -> None:
        if it is None:
            return
        if self.mode == "story":
            self.moment = it.data(ROLE)
            row = next((i for i in range(self.story.count()) if self.story.item(i).data(ROLE) == self.moment), 0)
            self.story.setCurrentRow(row)
            self.story.scrollToItem(self.story.item(row))
        else:
            self.open_moment(it.data(ROLE))

    def _row_clicked(self, it) -> None:
        if self.mode in ("photo", "burst", "missing", "done"):
            self.open_moment(it.data(ROLE))

    def open_moment(self, mid: str) -> None:
        if mid != self.moment:
            self.p_moment.verticalScrollBar().setValue(0)
        self.moment, self.mode, self.last_out = mid, "moment", None
        self.marked.clear()
        self.refresh()

    # ------------------------------------------------------------------ un momento
    def _tile(self, p: dict, proposed: set) -> CT.Tile:
        k, sel = p["key"], self.doc["selection"].get(p["key"])
        if sel == "in":
            state, cap = "chosen", "Elegida"
        elif k in proposed:
            state, cap = "proposed", "Propuesta"
        elif sel == "out":
            state, cap = "out", "La has dejado fuera"
        elif not p["keep"]:
            state, cap = "other", "Descartada en EVENTS"
        else:
            state, cap = "other", "No propuesta"
        s = self.scores.get(k, {"why": [], "issues": []})
        return CT.Tile(k, p["thumb"], state, cap, _hm(p), self.sizes.get(self.seqs.get(k), 0), p["fav"],
                       "\n".join([p.get("title") or p["name"]] + s["why"] + s["issues"]))

    def _shown(self) -> list:
        """Lo que se ve arriba: elegidas y propuestas de este momento, por la hora."""
        prop = set(self.prop.get(self.moment, ()))
        return [p for p in self.groups.get(self.moment, ()) if p["key"] in prop
                or self.doc["selection"].get(p["key"]) == "in"]

    def _fill_moment(self) -> None:
        d, mid = self.doc, self.moment
        m = CM.item(d, "moments", mid) if mid != NONE_ROW else None
        ps = self.groups.get(CPH.NO_MOMENT if mid == NONE_ROW else mid, [])
        if m is not None and (not ps or m["status"] == "omitido"):
            self._fill_no_photos(m)
            return
        self._fill_out(self.out_m)
        self.m_title.setText(self.moment_name(mid))
        if mid == NONE_ROW:
            self.marked &= {p["key"] for p in ps}
            self.m_sub.setText(plural(len(ps), "foto", "fotos") + " · por su hora no encajan en la cronología. "
                               "Marca las que van juntas y pásalas a su momento.")
            self.b_accept.hide()
            self.b_move.show()
            self.b_move.setText(f"Pasar {len(self.marked)} a un momento…" if self.marked else
                                "Pasarlas todas a un momento…")
            for w in (self.r_title, self.r_sub, self.f_rest, self.g_top):
                w.hide()
            tiles = []
            for p in ps:
                t = self._tile(p, set())
                t.actions = False
                if p["key"] in self.marked:
                    t.state, t.caption = "proposed", "Marcada"
                elif t.state == "other" and p["keep"]:
                    t.caption = p.get("title") or p["name"]
                tiles.append(t)
            self.g_rest.set_tiles(tiles)
            self._show(self.p_moment)
            return
        for w in (self.r_title, self.r_sub, self.f_rest, self.g_top):
            w.show()
        self.b_move.hide()
        shown = self._shown()
        prop = set(self.prop.get(mid, ()))
        n, q = len(self.picked(mid)), len(self.pending(mid))
        self.m_sub.setText(plural(len(ps), "foto", "fotos") + " · " + (
            f"{plural(n, 'elegida', 'elegidas')}" + (f" · quedan {q} propuestas" if q > 1 else
                                                     " · queda 1 propuesta" if q else "") if n else
            f"el programa propone {q}" if q else "no queda ninguna que proponer"))
        self.b_accept.setVisible(q > 0)
        self.b_accept.setText(f"Elegir las {q} propuestas" if q > 1 else "Elegir la propuesta")
        self.g_top.set_tiles([self._tile(p, prop) for p in shown])
        self._fill_rest(ps, shown, prop)
        self._show(self.p_moment)

    def _fill_rest(self, ps: list, shown: list, prop: set) -> None:
        keys = {p["key"] for p in shown}
        rest = [p for p in ps if p["key"] not in keys]
        sel = self.doc["selection"]
        if self.rest == "discarded":
            show = [p for p in rest if not p["keep"]]
        elif self.rest == "out":
            show = [p for p in rest if sel.get(p["key"]) == "out"]
        elif self.rest == "burst":
            show = CU.one_per_seq(rest, self.scores, self.seqs, keys)
        else:
            show = rest
        more = f" · se ven {len(show)}" if len(show) != len(rest) else ""
        self.r_sub.setText(f"{len(rest)}{more} · pulsa una para elegirla tú" if rest else "No hay más en este momento")
        self.g_rest.set_tiles([self._tile(p, prop) for p in show])

    def _rest_changed(self) -> None:
        self.rest = self.f_rest.currentData()
        if self.doc is not None and self.mode == "moment" and self.photos:
            self._fill_moment()

    def _rest_clicked(self, key: str) -> None:
        if self.moment == NONE_ROW:
            self.marked ^= {key}
            self._fill_moment()
        else:
            self.choose(key)

    def _fill_out(self, lay) -> None:
        """«Dejas una fuera»: la que sale, la que entra y por qué, con Deshacer."""
        VK.clear_layout(lay)
        if not self.last_out:
            return
        old, new = (self.by_key.get(k) for k in self.last_out)
        if old is None:
            return
        card = VK.Card()
        card.lay.setContentsMargins(12, 10, 12, 10)
        row = QHBoxLayout()
        row.setSpacing(12)

        def mini(p, cap, color):
            box = QVBoxLayout()
            ph = Photo(self.thumbs, p["thumb"], border=color)
            ph.setFixedSize(108, 72)
            box.addWidget(ph)
            box.addWidget(_color(_label(f"{cap} · {_hm(p)}", "", False), color or theme.MUTED))
            row.addLayout(box)
        mini(old, "Fuera", "")
        n = len(self.prop.get(self.moment, ()))
        if new is not None:
            row.addWidget(_label("→", "muted", False))
            mini(new, "Propuesta", theme.ACCENT_HOVER)
            same = self.seqs.get(new["key"]) is not None and self.seqs.get(new["key"]) == self.seqs.get(old["key"])
            bits = (["otra de la misma ráfaga"] if same else []) + (["con ★ en Events"] if new["fav"] else [])
            text = f"Entra otra en su lugar, para que sigan siendo {n}" + (": " + ", ".join(bits) if bits else "") + "."
        else:
            text = "No queda otra que proponer en este momento."
        tx = QVBoxLayout()
        tx.addWidget(_label("Dejas una fuera", "h2"))
        tx.addWidget(_label(text + " La que has quitado no se vuelve a proponer.", "muted"))
        tx.addStretch(1)
        row.addLayout(tx, 1)
        b = VK.button("Deshacer", "ghost", "undo")
        b.clicked.connect(self.v.undo)
        row.addWidget(b)
        card.add(row)
        lay.addWidget(card)

    # ------------------------------------------------------------------ decidir
    def _commit(self, label: str) -> None:
        self.v._changed(label)

    def choose(self, key: str) -> None:
        if key not in self.by_key:
            return
        was = self._shown_keys()
        CM.set_pick(self.doc, [key], "in")
        self.last_out = None
        self._commit("Elegir una foto")
        self._after(key, was)

    def leave(self, key: str) -> None:
        if key not in self.by_key:
            return
        was = self._shown_keys()
        new = CU.leave_out(self.doc, self.photos, self.assigned, key, self.scores, self.seqs)
        self.last_out = (key, new)
        self._commit("Dejar fuera una foto")
        self._after(key, was)

    def undecide(self, key: str) -> None:
        CM.set_pick(self.doc, [key], None)
        self.last_out = None
        self._commit("Dejar sin decidir")
        self.refresh()

    def accept(self) -> None:
        q = len(self.pending(self.moment))
        if not q:
            return
        CU.accept(self.doc, self.prop, self.moment)
        self.last_out = None
        self._commit(f"Elegir {q} propuestas")
        self._maybe_done()

    def _shown_keys(self) -> list:
        return [p["key"] for p in self._shown()] if self.moment != NONE_ROW else []

    def _after(self, key: str, was: list) -> None:
        """Mirando una a una, tras decidir pasa a la siguiente por decidir."""
        if self.mode != "photo":
            self.refresh()
            return
        self._propose()
        todo = set(self.pending(self.moment))
        i = was.index(key) if key in was else -1
        nxt = next((k for k in was[i + 1:] + was[:max(0, i)] if k in todo), None) or next(iter(todo), None)
        if nxt:
            self.cur = nxt
        else:
            self.mode = "moment"
        self.refresh()

    def _maybe_done(self) -> None:
        """Elegida la última propuesta de todas, el resumen."""
        self.refresh()
        if not any(self.pending(m) for m in self.prop):
            self.set_mode("done")

    # ------------------------------------------------------------------ una foto
    def open_photo(self, key: str) -> None:
        if key not in self.by_key:
            return
        self.cur, self.mode, self.last_out = key, "photo", None
        self.moment = self.assigned.get(key) or NONE_ROW
        self.refresh()
        self.p_photo.setFocus()

    def back(self) -> None:
        self.mode = "moment"
        self.refresh()

    def _fill_photo(self) -> None:
        p = self.by_key[self.cur]
        rows = self._shown() if self.moment != NONE_ROW else []
        if p not in rows:
            rows = sorted(rows + [p], key=lambda x: (x["time"] is None, str(x["time"])))
        i = rows.index(p)
        sel = self.doc["selection"].get(self.cur)
        prop = self.cur in self.prop.get(self.moment, ())
        self.d_back.setText(f"‹ Volver a {self.moment_name(self.moment)}")
        self.d_pos.setText(f"{i + 1} de {len(rows)}")
        self.d_name.setText(f"{p['name']} · {_hm(p, True)}")
        self.d_photo.set_photo(p["thumb"])
        self.large.ask(p["key"], *self.files_of(p))
        self.d_state.setText("Elegida" if sel == "in" else "La has dejado fuera" if sel == "out" else
                             "Por qué se propone" if prop else "No se propone")
        VK.clear_layout(self.d_why)
        why, bad = CU.explain(p, self.scores, self.seqs, self.sizes, prop)
        if not p["keep"]:
            bad = ["Descartada en EVENTS" + (f": {p['reason']}" if p["reason"] else "")] + \
                  [x for x in bad if not x.startswith("Descartada")]
        for text, icon, color in [(t, "✓", theme.OK) for t in why] + [(t, "!", theme.WARN) for t in bad]:
            r = QHBoxLayout()
            r.addWidget(_color(_label(icon, "", False), color), 0, Qt.AlignTop)
            r.addWidget(_label(text), 1)
            self.d_why.addLayout(r)
        if not why and not bad and not prop:
            self.d_why.addWidget(_label("No tiene pegas: hay otras más nítidas o con ★ en este momento.", "muted"))
        if self.moment != NONE_ROW:
            self.d_why.addWidget(_label(f"Se compara solo con las demás fotos de «{self.moment_name(self.moment)}», "
                                        "no con las de todo el día.", "muted"))
        self.d_choose.setVisible(sel != "in")
        self.d_leave.setVisible(sel != "out")
        self.d_undecide.setVisible(bool(sel))
        n = self.sizes.get(self.seqs.get(self.cur), 0)
        self.d_burst.setVisible(n > 1)
        self.d_burst.setText(f"Ver las {n} de la ráfaga")
        self.strip.set_rows([(x["key"], x["thumb"], theme.OK if self.doc["selection"].get(x["key"]) == "in" else "")
                             for x in rows], i)
        self._strip_keys = [x["key"] for x in rows]
        self._fill_out(self.out_d)
        self._show(self.p_photo)

    def _large_ready(self, key: str, img) -> None:
        if self.mode == "photo" and key == self.cur:
            self.d_photo.set_big(QPixmap.fromImage(img))

    def _photo_key(self, e) -> None:
        k = e.key()
        if k in (Qt.Key_Left, Qt.Key_Right):
            i = self._strip_keys.index(self.cur) + (1 if k == Qt.Key_Right else -1)
            if 0 <= i < len(self._strip_keys):
                self.open_photo(self._strip_keys[i])
        elif k == Qt.Key_P:
            self.choose(self.cur)
        elif k == Qt.Key_X:
            self.leave(self.cur)
        elif k == Qt.Key_Escape:
            self.back()
        else:
            QWidget.keyPressEvent(self.p_photo, e)

    # ------------------------------------------------------------------ ráfagas
    def bursts(self) -> list:
        """Las ráfagas del momento, por la hora."""
        return list(dict.fromkeys(self.seqs[p["key"]] for p in self.groups.get(
            CPH.NO_MOMENT if self.moment == NONE_ROW else self.moment, ()) if p["key"] in self.seqs))

    def open_burst(self, key: str) -> None:
        if key in self.seqs:
            self.moment = self.assigned.get(key) or NONE_ROW
            self.burst_n, self.mode, self.last_out = self.seqs[key], "burst", None
            self.p_burst.verticalScrollBar().setValue(0)
            self.refresh()

    def _go_burst(self, step: int) -> None:
        bs = self.bursts()
        i = bs.index(self.burst_n) + step if self.burst_n in bs else 0
        if 0 <= i < len(bs):
            self.burst_n = bs[i]
            self.refresh()

    def _fill_burst(self) -> None:
        lay = self.burst_lay
        VK.clear_layout(lay)
        ps = [p for p in self.photos if self.seqs.get(p["key"]) == self.burst_n]
        bs = self.bursts()
        i = bs.index(self.burst_n) if self.burst_n in bs else 0
        row = QHBoxLayout()
        b = VK.button(f"‹ Volver a {self.moment_name(self.moment)}")
        b.clicked.connect(self.back)
        row.addWidget(b)
        row.addWidget(_label(f"Ráfaga de {len(ps)} fotos", "h1", False))
        row.addWidget(_label(f"{_hm(ps[0], True)} – {_hm(ps[-1], True)}" if ps else "", "muted", False), 1)
        for text, step, on in (("‹ Ráfaga anterior", -1, i > 0), ("Siguiente ›", 1, i < len(bs) - 1)):
            b = VK.button(text)
            b.setEnabled(on)
            b.clicked.connect(lambda _=False, s=step: self._go_burst(s))
            row.addWidget(b)
        lay.addLayout(row)
        prop = set(self.prop.get(self.moment, ()))
        grid = QGridLayout()
        grid.setSpacing(12)
        cols = max(1, (self.stack.width() - 54) // 250)
        for j, p in enumerate(ps[:BIG_BURST]):
            grid.addWidget(self._burst_card(p, p["key"] in prop), j // cols, j % cols)
        for c in range(cols):
            grid.setColumnStretch(c, 1)
        lay.addLayout(grid)
        if len(ps) > BIG_BURST:
            g = self._grid()
            g.opened.connect(self.choose)
            lay.addWidget(g)
            g.set_tiles([self._tile(p, prop) for p in ps[BIG_BURST:]])
        lay.addWidget(_label("El programa propone una por ráfaga. Una ráfaga son fotos seguidas de la misma cámara, a "
                             f"{CU.SEQ_SECONDS} segundos o menos y casi iguales. Puedes quedarte con más de una.",
                             "muted"))
        total = sum(self.sizes.values())
        lay.addWidget(_label(f"{plural(len(self.sizes), 'ráfaga', 'ráfagas')} en toda la celebración, con "
                             f"{total} de las {plural(len(self.photos), 'foto', 'fotos')}. Al "
                             "revisar por ráfagas no ves cinco veces lo mismo.", "faint"))
        lay.addStretch(1)
        self._show(self.p_burst)

    def _burst_card(self, p: dict, prop: bool) -> QWidget:
        sel = self.doc["selection"].get(p["key"])
        card = VK.Card()
        card.lay.setContentsMargins(8, 8, 8, 10)
        ph = Photo(self.thumbs, p["thumb"], border=theme.OK if sel == "in" else theme.ACCENT if prop else "")
        ph.setFixedHeight(150)
        ph.setMinimumWidth(180)
        card.add(ph)
        t = self._tile(p, {p["key"]} if prop else set())
        card.add(_color(_label(f"{t.caption} · {_hm(p, True)}", "", False),
                        {"chosen": theme.OK, "proposed": theme.ACCENT_HOVER}.get(t.state, theme.MUTED)))
        why, bad = CU.explain(p, self.scores, self.seqs, self.sizes, prop)
        for text, icon, color in [(x, "✓", theme.OK) for x in why] + [(x, "!", theme.WARN) for x in bad]:
            r = QHBoxLayout()
            r.addWidget(_color(_label(icon, "", False), color), 0, Qt.AlignTop)
            r.addWidget(_label(text, "muted"), 1)
            card.add(r)
        card.lay.addStretch(1)
        b = VK.button("Dejar fuera" if sel == "in" else "Elegir esta", "ghost", "x" if sel == "in" else "check")
        b.clicked.connect(lambda _=False, k=p["key"], s=sel: self.leave(k) if s == "in" else self.choose(k))
        card.add(b)
        return card

    # ------------------------------------------------------------------ pasar de momento
    def _to_move(self) -> list:
        return [k for k in self.marked] or [p["key"] for p in self.groups.get(CPH.NO_MOMENT, ())]

    def _moments_menu(self, menu: QMenu, keys: list) -> None:
        now = {self.assigned.get(k) for k in keys}
        for m in self.doc["moments"]:
            if m["status"] != "omitido" and now != {m["id"]}:
                menu.addAction(f"{m['start'] or '--:--'}  {m['name']}",
                               lambda k=list(keys), i=m["id"]: self.move(k, i))
        if now != {CPH.NO_MOMENT}:
            menu.addSeparator()
            menu.addAction("Ninguno", lambda k=list(keys): self.move(k, ""))

    def _move_menu(self, keys: list, button: QWidget) -> None:
        m = QMenu(self.page)
        self._moments_menu(m, keys)
        m.exec(button.mapToGlobal(button.rect().bottomLeft()))

    def _menu(self, key: str, pos) -> None:
        m = QMenu(self.page)
        sel = self.doc["selection"].get(key)
        m.addAction("Verla en grande", lambda: self.open_photo(key))
        if sel != "in":
            m.addAction(I.icon("check", 16), "Elegir", lambda: self.choose(key))
        if sel != "out":
            m.addAction(I.icon("x", 16), "Dejar fuera", lambda: self.leave(key))
        if sel:
            m.addAction("Dejarla sin decidir", lambda: self.undecide(key))
        m.addSeparator()
        self._moments_menu(m.addMenu("Pasar a otro momento"), [key])
        n = self.seqs.get(key)
        if n is not None:
            ks = [k for k, v in self.seqs.items() if v == n]
            self._moments_menu(m.addMenu(f"Pasar la ráfaga ({len(ks)}) a otro momento"), ks)
        m.exec(pos.toPoint())

    def move(self, keys: list, mid: str) -> None:
        """Pasa fotos a otro momento («» = ninguno). No cambia su hora ni el archivo."""
        CM.assign_photos(self.doc, keys, mid)
        self.marked.clear()
        self.last_out = None
        if self.mode == "photo":
            self.mode = "moment"
        self._commit("Pasar fotos a un momento")
        if self.moment == NONE_ROW and not any(k for k in self.assigned if self.assigned[k] == CPH.NO_MOMENT
                                               and k not in keys):
            self.moment = mid or self.moment
        self.assign_again()

    # ------------------------------------------------------------------ lo que falta
    def skip(self, mid: str, on: bool = True) -> None:
        CU.skip_moment(self.doc, mid, on)
        self._commit("No hubo «" + self.moment_name(mid) + "»" if on else "Contar con el momento")
        self.v._refresh_tables("moments")
        self.assign_again()

    def _unread(self) -> list:
        have = {p["source"] for p in self.photos}
        return [s for s in self.doc["sources"] if s["id"] not in have]

    def _ask_card(self, title: str, text: str, buttons: list, icon: str = "warn", warn: bool = True) -> QWidget:
        c = VK.Card()
        row = QHBoxLayout()
        row.setSpacing(14)
        ic = QLabel()
        ic.setPixmap(I.icon(icon, 22, theme.CROSS_WARN if warn else theme.MUTED).pixmap(22, 22))
        row.addWidget(ic)
        tx = QVBoxLayout()
        tx.addWidget(_label(title, "h2"))
        tx.addWidget(_label(text, "muted"))
        row.addLayout(tx, 1)
        for t, fn in buttons:
            b = VK.button(t)
            b.clicked.connect(lambda _=False, f=fn: f())
            row.addWidget(b)
        c.add(row)
        return c

    def _empty_card(self, m: dict, where: list) -> QWidget:
        name = m["name"]
        if m["status"] == "omitido":
            return self._ask_card(f"No hubo «{name}»", "No se propone nada y no sale en la historia.",
                                  [("Sí que hubo", lambda: self.skip(m["id"], False))], "info", False)
        text = "Puede que estén en " + " o en ".join(
            f"{o['name']} ({plural(n, 'foto', 'fotos')})" for o, n in where) + \
            ". Ábrelo y, con el botón derecho sobre una foto, pásala a su momento." if where else \
            "No hay ninguna foto a su hora. Si se hicieron, revisa la hora del momento en Cronología."
        title = f"«{name}» es importante y no tiene fotos" if m["priority"] == "alta" else f"«{name}» no tiene fotos"
        btn = [(f"Ver {o['name']}", lambda i=o["id"]: self._see(i)) for o, _n in where] or \
            [("Ir a Cronología", lambda: self.v.show_section("timeline"))]
        return self._ask_card(title, text, btn + [(f"No hubo {name[:1].lower() + name[1:]}",
                                                   lambda: self.skip(m["id"]))])

    def _see(self, mid: str, rest: str = "all") -> None:
        self.f_rest.setCurrentIndex(self.f_rest.findData(rest))
        self.open_moment(mid)

    def _fill_no_photos(self, m: dict) -> None:
        lay = self.info_lay
        VK.clear_layout(lay)
        lay.addWidget(_label(m["name"], "h1"))
        lay.addWidget(self._empty_card(m, CU.elsewhere(self.doc, self.assigned, m["id"])))
        lay.addStretch(1)
        self._show(self.p_info)

    def _fill_missing(self, miss: dict) -> None:
        lay = self.info_lay
        VK.clear_layout(lay)
        lay.addWidget(_label("Antes de dar por buena la selección", "h1"))
        for s in self._unread():
            lay.addWidget(self._ask_card(f"La sesión «{s['label']}» falta por analizar",
                                         "Está enlazada, pero EVENTS no la ha analizado todavía: sus fotos no cuentan.",
                                         [("Abrir en EVENTS", lambda s=s: self.v.photos.open_in_events(s))], "search"))
        for m, where in miss["empty"]:
            lay.addWidget(self._empty_card(m, where))
        n = miss["no_moment"]
        if n:
            lay.addWidget(self._ask_card(
                f"{plural(n, 'foto no es', 'fotos no son')} de ningún momento",
                "Por su hora no encajan en la cronología. Mientras no tengan momento, no se proponen.",
                [("Pasarlas a un momento…", lambda: self.open_moment(NONE_ROW))], "clock"))
        n = miss["discarded"]
        if n:
            first = next((m["id"] for m in self.doc["moments"] if m["status"] != "omitido"
                          and any(not p["keep"] for p in self.groups.get(m["id"], ()))), None)
            lay.addWidget(self._ask_card(
                f"{plural(n, 'descartada', 'descartadas')} en EVENTS no se "
                f"{'propone' if n == 1 else 'proponen'}",
                "Siguen a la vista en cada momento, apagadas. Puedes elegir una si quieres.",
                [("Verlas", lambda: self._see(first, "discarded"))] if first else [], "image", False))
        if lay.count() == 1:
            lay.addWidget(VK.note("No falta nada: todos los momentos importantes tienen fotos.", "empty"))
        lay.addStretch(1)
        self._show(self.p_info)

    def _fill_empty(self) -> None:
        d, lay = self.doc, self.info_lay
        VK.clear_layout(lay)
        lay.addWidget(_label("Selección", "h1"))
        if self.reading:
            lay.addWidget(VK.note("Leyendo lo que Events sabe de las fotos…", "empty"))
        elif not d["sources"]:
            lay.addWidget(self._ask_card("Aún no hay fotos", "Enlaza la sesión de la celebración y vuelve aquí.",
                                         [("Ir a Fotos", lambda: self.v.show_section("photos"))], "image", False))
        elif not self.photos:
            lay.addWidget(self._ask_card("Faltan por analizar",
                                         "La sesión está enlazada, pero EVENTS no la ha analizado todavía.",
                                         [("Abrir en EVENTS",
                                           lambda: self.v.photos.open_in_events(d["sources"][0]))], "search", False))
        else:
            lay.addWidget(self._ask_card("Sin cronología", "Sin momentos no hay nada que proponer. Puedes empezar con "
                                         "los del tipo de evento.",
                                         [("Ir a Cronología", lambda: self.v.show_section("timeline"))], "clock",
                                         False))
        lay.addStretch(1)
        self._show(self.p_info)

    def _fill_done(self, chosen: int) -> None:
        d, lay = self.doc, self.info_lay
        VK.clear_layout(lay)
        ms = [(m, self.picked(m["id"])) for m in d["moments"] if m["status"] != "omitido"]
        ms = [(m, ps) for m, ps in ms if ps]
        left = sum(len(self.pending(m)) for m in self.prop)
        row = QHBoxLayout()
        tx = QVBoxLayout()
        tx.addWidget(_label(f"{plural(chosen, 'foto elegida', 'fotos elegidas')} de {len(self.photos)}", "h1"))
        tx.addWidget(_label(plural(len(ms), "momento", "momentos") +
                            (f" · quedan {plural(left, 'propuesta', 'propuestas')} por decidir" if left else ""),
                            "muted"))
        row.addLayout(tx, 1)
        b = VK.button("Ver la historia", "primary")
        b.clicked.connect(lambda: self.set_mode("story"))
        b.setEnabled(chosen > 0)
        row.addWidget(b, 0, Qt.AlignTop)
        lay.addLayout(row)
        band = VK.Card()
        band.add(_color(_label("✓ Nada se ha movido ni borrado     ✓ Tus estrellas de EVENTS no cambian     "
                               "✓ Puedes cambiarla cuando quieras"), theme.OK))
        lay.addWidget(band)
        extra = CU.loose(d, self.photos, self.assigned)
        if extra:
            lay.addWidget(self._ask_card(
                f"{plural(len(extra), 'elegida no está', 'elegidas no están')} en ningún momento",
                "No salen en la historia hasta que las pases a uno.",
                [("Verlas", lambda: self.open_moment(self.assigned.get(extra[0]["key"]) or NONE_ROW))]))
        if ms:
            tiles = [CT.Tile(m["id"], ps[0]["thumb"], "chosen", m["name"], str(len(ps)), actions=False)
                     for m, ps in ms]
            g = CT.PhotoGrid(self.thumbs, theme.ACCENT)
            g.opened.connect(self.open_moment)
            lay.addWidget(g)
            g.set_tiles(tiles)
        else:
            lay.addWidget(VK.note("Todavía no has elegido ninguna. En «Por momentos» tienes lo que se propone.",
                                  "empty"))
        lay.addWidget(self._ask_card("Llevarla a una Galería",
                                     "Para que la vean y digan cuáles quieren. El álbum se hace en «Álbum».",
                                     [("Ir a Galería", lambda: self.v.show_section("gallery")),
                                      ("Ir a Álbum", lambda: self.v.show_section("album"))] if chosen else [],
                                     "image", False))
        lay.addStretch(1)
        self._show(self.p_info)

    # ------------------------------------------------------------------ la historia
    def _kinds(self) -> list:
        p = self.v._profiles().get(self.doc["profile"]) or {}
        return p.get("story") or []

    def _story_moments(self) -> list:
        return CU.story_moments(self.doc, self._kinds())

    def _fill_story(self) -> None:
        t = CM.TYPES[self.doc["type"]][0].lower()
        self.order["profile"].setText(f"El de {'una' if self.doc['type'] in FEMININE else 'un'} {t}")
        for k, b in self.order.items():
            b.setChecked(k == self.doc["story_order"])
        ms = self._story_moments()
        self.story_rows = {m["id"]: (m["name"], self.picked(m["id"])) for m in ms}
        S = self.story
        S.blockSignals(True)
        if [S.item(i).data(ROLE) for i in range(S.count())] != [m["id"] for m in ms]:
            S.clear()
            for m in ms:
                it = QListWidgetItem()
                it.setData(ROLE, m["id"])
                it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled)
                it.setToolTip(m["name"])
                S.addItem(it)
        S.blockSignals(False)
        S.viewport().update()
        self._show(self.stack.widget(3))

    def set_order(self, order: str) -> None:
        if order == "own" and not self.doc["story"]:
            CM.set_story(self.doc, [m["id"] for m in self._story_moments()])
        CM.set_story_order(self.doc, order)
        self._commit("Orden de la historia")
        self.refresh()

    def _story_moved(self) -> None:
        self.set_story([self.story.item(i).data(ROLE) for i in range(self.story.count())])

    def set_story(self, ids: list) -> None:
        CM.set_story(self.doc, ids)
        self._commit("Mover un momento en la historia")
        self.refresh()

    def _story_key(self, e) -> None:
        if e.modifiers() & Qt.AltModifier and e.key() in (Qt.Key_Up, Qt.Key_Down):
            i = self.story.currentRow()
            j = i + (1 if e.key() == Qt.Key_Down else -1)
            ids = [self.story.item(n).data(ROLE) for n in range(self.story.count())]
            if 0 <= i < len(ids) and 0 <= j < len(ids):
                ids[i], ids[j] = ids[j], ids[i]
                self.set_story(ids)
                self.story.setCurrentRow(j)
            return
        QListWidget.keyPressEvent(self.story, e)

    def story_photos(self) -> list:
        """[(nombre del momento, foto)] en el orden de la historia."""
        return [(m["name"], p) for m in self._story_moments() for p in self.picked(m["id"])]

    def fullscreen(self) -> None:
        rows = self.story_photos()
        if rows:
            start = next((i for i, (_n, p) in enumerate(rows) if self.assigned.get(p["key"]) == self.moment), 0)
            Fullscreen(self, rows, start).showFullScreen()

    def stop(self) -> None:
        self.gen += 1
        self.thumbs.stop()

"""Página «Álbum» de CELEBRATION STUDIO (Qt; lámina aprobada D-330). Lógica en `celebration.album`.

Pantallas: tamaño y estilo · el álbum en dobles páginas · una doble página · apertura o portada · lo que ha cambiado · PDF
para imprenta. A la izquierda, los capítulos. Las páginas se pintan aquí con las fotos en pequeño (`thumbs`, en hilos y solo
lo que se ve): ni abrir ni rehacer una página dependen de las fotos que tenga la sesión. Lo lento (preparar fotos, PDF)
va en un hilo con su barra y Cancelar. Nada se rehace solo."""
from __future__ import annotations

import os

from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QProgressBar, QPushButton, QSizePolicy,
                               QStackedWidget, QVBoxLayout, QWidget)

import celebration.album as CA
import celebration.delivery as CD
import celebration.thumbs as CT
import flow_model as FM
import flow_story as ST
import graphics_engine as G
import shell_inside_old as OLD
import theme
import workspaces.view_kit as VK
from celebration.gallery_view import _Job, _n
from celebration.selection_view import ROLE, RowDelegate, _label, _scroll
from textos import coma

PORTADA = "·portada"
SHOWN = 6                    # avisos de imprenta a la vista antes de «Ver los que faltan»


# ------------------------------------------------------------------ pintar páginas
def _photo(p: QPainter, r: QRectF, pm, fx=.5, fy=.5, zoom=1.0) -> None:
    if pm is None or pm.isNull():
        p.fillRect(r, QColor("#d5d7dd"))
        return
    x, y, w, h = G.cover_box(pm.width(), pm.height(), r.width(), r.height(), zoom, fx, fy)
    p.drawPixmap(r, pm, QRectF(x, y, w, h))


def paint_page(p: QPainter, box: QRectF, a: CA.Album, i: int, thumbs: CT.Thumbs, sel: str = "") -> None:
    """La página i en `box`: las fotos del álbum, en pequeño; lo demás, con el pintor de siempre."""
    d = a.d
    pg = d["pages"][i]
    w, h = FM.page_size(d, pg)
    k = box.width() / w
    p.save()
    p.setClipRect(box, Qt.IntersectClip)
    p.fillRect(box, G.qcolor(pg.get("bg", "#FFFFFF")))
    p.translate(box.topLeft())
    p.scale(k, k)
    mark = None
    for el in FM.flat_elements(d, i):
        if el.get("hidden"):
            continue
        p.save()
        p.setTransform(G.element_transform(el), True)
        if el.get("type") == "image" and el.get("path"):
            r = QRectF(0, 0, el["w"], el["h"])
            _photo(p, r, thumbs.get(el["path"]), el.get("fx", .5), el.get("fy", .5), el.get("zoom", 1.0))
            if el["id"] == sel:
                mark = QRectF(el["x"], el["y"], el["w"], el["h"])
        elif el.get("type") in ("text", "shape"):
            G.paint_element(p, el, None, img_px=k)
        else:                                                  # lo añadido en FLOW que aquí no se dibuja
            p.fillRect(QRectF(0, 0, el.get("w", 0), el.get("h", 0)), QColor(0, 0, 0, 24))
        p.restore()
    if mark is not None:
        p.setPen(QPen(QColor(theme.ACCENT), 3 / k))
        p.setBrush(Qt.NoBrush)
        p.drawRect(mark.adjusted(1 / k, 1 / k, -1 / k, -1 / k))
    p.restore()


class Spreads(QWidget):
    """El álbum en dobles páginas: pinta y lee solo las que se ven."""
    opened = Signal(int)
    GAP, CAP = 22, 24

    def __init__(self, sec):
        super().__init__()
        self.sec, self.items, self.sel, self.painted = sec, [], -1, 0
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        sec.thumbs.ready.connect(lambda _p: self.update())

    def set_items(self) -> None:
        a = self.sec.a
        self.items = [s for s in FM.spreads(a.d) if s] if a else []
        self._fit()
        self.update()

    def geo(self) -> tuple[int, float, float]:
        d = self.sec.a.d
        cols = max(1, min(4, self.width() // 280))
        w = (self.width() - self.GAP * (cols - 1)) / cols
        return cols, w, w / 2 * d["h"] / d["w"]

    def _fit(self) -> None:
        if self.sec.a is None:
            return
        c, _w, h = self.geo()
        self.setFixedHeight(int((len(self.items) + c - 1) // c * (h + self.CAP + self.GAP)))

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        if e.oldSize().width() != e.size().width():
            self._fit()

    def rect_of(self, n: int) -> QRectF:
        c, w, h = self.geo()
        return QRectF(n % c * (w + self.GAP), n // c * (h + self.CAP + self.GAP), w, h)

    def paintEvent(self, e) -> None:
        if self.sec.a is None or not self.items:
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        c, _w, h = self.geo()
        step = h + self.CAP + self.GAP
        lo, hi = max(0, int(e.rect().top() // step)) * c, (int(e.rect().bottom() // step) + 1) * c
        self.painted = 0
        for n in range(lo, min(hi, len(self.items))):
            self.painted += 1
            r = self.rect_of(n)
            paint_spread(p, r, self.sec.a, self.items[n], self.sec.thumbs)
            if n == self.sel:
                p.setPen(QPen(QColor(OLD.tone(self)), 2))
                p.setBrush(Qt.NoBrush)
                p.drawRect(r.adjusted(-2, -2, 2, 2))
            p.setPen(QColor(theme.MUTED))
            p.drawText(QRectF(r.left(), r.bottom() + 3, r.width(), self.CAP), Qt.AlignHCenter | Qt.AlignTop,
                       pages_text(self.sec.a, self.items[n]))

    def mousePressEvent(self, e) -> None:
        for n in range(len(self.items)):
            if self.rect_of(n).contains(e.position()):
                self.opened.emit(n)
                return


def pages_text(a: CA.Album, pages: list[int]) -> str:
    if a.kind(pages[0]) == "cover":
        return "Portada"
    return " – ".join(str(i + 1) for i in pages)


def boxes(r: QRectF, a: CA.Album, pages: list[int]) -> list[tuple[int, QRectF]]:
    """Dónde va cada página de la doble: una suelta, en su lado (la portada, en el centro)."""
    w = r.width() / 2
    if len(pages) == 1:
        x = r.center().x() - w / 2 if a.kind(pages[0]) == "cover" else r.left() + (0 if FM.is_left(a.d, pages[0]) else w)
        return [(pages[0], QRectF(x, r.top(), w, r.height()))]
    return [(i, QRectF(r.left() + n * w, r.top(), w, r.height())) for n, i in enumerate(pages)]


def paint_spread(p, r: QRectF, a, pages, thumbs, sel: str = "") -> None:
    bs = boxes(r, a, pages)
    for i, b in bs:
        paint_page(p, b, a, i, thumbs, sel)
    if len(bs) == 2:
        p.setPen(QPen(QColor(0, 0, 0, 70), 1))
        p.drawLine(QPointF(r.center().x(), r.top()), QPointF(r.center().x(), r.bottom()))


class SpreadView(QWidget):
    """Una doble página en grande (o una página suelta): se pulsa una foto para marcarla."""
    picked = Signal(int, str)

    def __init__(self, sec, height: int = 420):
        super().__init__()
        self.sec, self.pages, self.sel, self.max_h = sec, [], "", height
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        sec.big.ready.connect(lambda _p: self.update())

    def show_pages(self, pages: list[int], sel: str = "") -> None:
        self.pages, self.sel = pages, sel
        self._fit()
        self.update()

    def ratio(self) -> float:
        d = self.sec.a.d
        return d["w"] * (2 if len(self.pages) == 2 else 1) / d["h"]

    def _fit(self) -> None:
        if self.sec.a and self.pages:
            self.setFixedHeight(int(min(self.max_h, max(60, self.width() / self.ratio()))))

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        if e.oldSize().width() != e.size().width():
            self._fit()

    def layout_boxes(self) -> list[tuple[int, QRectF]]:
        w = min(self.width(), self.height() * self.ratio())
        x = (self.width() - w) / 2
        k = w / len(self.pages)
        return [(i, QRectF(x + n * k, 0, k, w / self.ratio())) for n, i in enumerate(self.pages)]

    def paintEvent(self, _e) -> None:
        if not self.sec.a or not self.pages:
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        for i, b in self.layout_boxes():
            paint_page(p, b, self.sec.a, i, self.sec.big, self.sel)
            if i != self.pages[0]:
                p.setPen(QPen(QColor(0, 0, 0, 70), 1))
                p.drawLine(b.topLeft(), b.bottomLeft())

    def at(self, pos) -> tuple[int, str]:
        a = self.sec.a
        for i, b in self.layout_boxes() if a and self.pages else []:
            if b.contains(pos):
                k = b.width() / FM.page_size(a.d, a.d["pages"][i])[0]
                q = (pos - b.topLeft()) / k
                for e in reversed(a.frames(i)):
                    if QRectF(e["x"], e["y"], e["w"], e["h"]).contains(q):
                        return i, e["id"]
                return i, ""
        return -1, ""

    def mousePressEvent(self, e) -> None:
        i, eid = self.at(e.position())
        if i >= 0:
            self.picked.emit(i, eid)


class Choice(QPushButton):
    """Tarjeta que se elige: un dibujo arriba, el nombre y una línea."""

    def __init__(self, draw, name: str, sub: str = "", h: int = 120, side: bool = False):
        super().__init__()
        self.draw, self.name, self.sub, self.side = draw, name, sub, side
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(h)
        self.setAccessibleName(name)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_sub(self, t: str) -> None:
        self.sub = t
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        on = self.isChecked()
        c = QColor(OLD.tone(self))
        c.setAlphaF(.14)
        p.setBrush(c if on else QColor(theme.SURFACE_3 if self.underMouse() else theme.SURFACE_2))
        p.setPen(QPen(QColor(OLD.tone(self) if on or self.hasFocus() else theme.LINE), 2 if on else 1))
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.drawRoundedRect(r, 10, 10)
        f = QFont(self.font())
        if self.side:
            z = QRectF(r.left() + 8, r.top() + 8, r.height() - 16, r.height() - 16)
            self.draw(p, z)
            p.setPen(QColor(theme.TEXT))
            p.drawText(r.adjusted(r.height() + 2, 4, -6, -4), Qt.AlignVCenter | Qt.TextWordWrap, self.name)
            return
        self.draw(p, QRectF(r.left() + 14, r.top() + 12, r.width() - 28, r.height() - 64))
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT_STRONG))
        p.drawText(QRectF(r.left(), r.bottom() - 48, r.width(), 20), Qt.AlignCenter, self.name)
        p.setFont(self.font())
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(r.left() + 6, r.bottom() - 27, r.width() - 12, 18), Qt.AlignCenter,
                   p.fontMetrics().elidedText(self.sub, Qt.ElideRight, int(r.width()) - 12))


# ------------------------------------------------------------------ la sección
class AlbumSection(QObject):
    def __init__(self, view):
        super().__init__(view)
        self.v, self.sel = view, view.selection
        self.sync = False
        self.job: _Job | None = None
        self.a: CA.Album | None = None
        self.error = ""
        self.doc_id = self.album_id = ""
        self.rows: list = []                      # las que tocan al álbum (todas las elegidas o solo las del cliente)
        self.picked: list = []                    # todas las elegidas
        self.scope_k = "picked"
        self.by_key: dict = {}
        self.scores: dict = {}
        self.hearts: set = set()
        self.notes: list = []
        self.size, self.density = "30x30", "normal"
        self.aspects: dict = {}
        self.pages: list[int] = []
        self.cur = (-1, "")                       # página y foto marcada
        self.op = 0
        self.issues: list = []
        self.all_issues = False
        self.thumbs, self.big = CT.Thumbs(self, 420), CT.Thumbs(self, 1400)
        self.page = self._build()
        self.sel.loaded.connect(self._loaded)

    @property
    def doc(self):
        return self.v.doc

    # ------------------------------------------------------------------ construcción
    def _build(self) -> QWidget:
        w = QWidget()
        root = QVBoxLayout(w)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.body = QWidget()
        h = QHBoxLayout(self.body)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        self.side = QWidget()
        self.side.setFixedWidth(220)
        sv = QVBoxLayout(self.side)
        sv.setContentsMargins(12, 12, 8, 12)
        sv.addWidget(_label("Capítulos", "h2"))
        self.list = QListWidget()
        self.list.setFrameShape(QFrame.NoFrame)
        self.list.setItemDelegate(RowDelegate(self.list))
        self.list.setMouseTracking(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.itemClicked.connect(lambda it: self.go_chapter(it.data(ROLE)))
        sv.addWidget(self.list, 1)
        sv.addWidget(_label("El orden y los nombres vienen de «La historia», en Selección.", "muted"))
        h.addWidget(self.v.float_list(self.side, self.list, "Capítulos"))
        self.stack = QStackedWidget()
        self.screens = {}
        for k, fn in (("create", self._b_create), ("album", self._b_album), ("page", self._b_page),
                      ("opener", self._b_opener), ("notes", self._b_notes), ("pdf", self._b_pdf)):
            area, lay = _scroll((24, 20, 24, 24))
            fn(lay)
            lay.addStretch(1)
            self.screens[k] = area
            self.stack.addWidget(area)
        h.addWidget(self.stack, 1)
        root.addWidget(self.body, 1)
        self.strip = QWidget()
        s = QHBoxLayout(self.strip)
        s.setContentsMargins(24, 8, 24, 8)
        self.strip_l = _label("", "h2", False)
        self.strip_b = QProgressBar()
        self.strip_b.setTextVisible(False)
        self.strip_b.setFixedHeight(6)
        self.b_cancel = VK.button("Cancelar", "ghost")
        self.b_cancel.clicked.connect(self._cancel)
        s.addWidget(self.strip_l)
        s.addWidget(self.strip_b, 1)
        s.addWidget(self.b_cancel)
        self.strip.hide()
        root.addWidget(self.strip)
        return w

    def _head(self, lay, title: str, *right, back: str = "", to=None):
        h = QHBoxLayout()
        h.setSpacing(8)
        if back:
            b = VK.button("‹ " + back, "ghost")
            b.clicked.connect(lambda: (to or (lambda: self.show("album")))())
            h.addWidget(b)
        t = _label(title, "", False)
        t.setObjectName("h1")
        h.addWidget(t)
        sub = _label("", "muted", False)
        h.addWidget(sub)
        h.addStretch(1)
        for b in right:
            h.addWidget(b)
        lay.addLayout(h)
        return t, sub

    def _undo_btn(self) -> QPushButton:
        b = VK.button("Deshacer", "ghost", "undo", "Deshace el último cambio del álbum")
        b.clicked.connect(self.undo)
        self.undos = getattr(self, "undos", []) + [b]
        return b

    def _b_create(self, lay) -> None:
        self.b_back = VK.button("‹ Volver al álbum", "ghost")
        self.b_back.clicked.connect(lambda: self.show("album"))
        lay.addWidget(self.b_back, 0, Qt.AlignLeft)
        self._head(lay, "Álbum")[1].setText("Con las fotos que has elegido y en el orden de tu historia")
        lay.addWidget(self._cap("Tamaño"))
        row = QHBoxLayout()
        row.setSpacing(10)
        self.c_size = {}
        for k, (name, sub, _p) in {**CA.SIZES, "": ("A medida…", "Ancho y alto en cm", "")}.items():
            c = Choice(lambda p, r, k=k: self._draw_size(p, r, k), name, sub, 116)
            c.clicked.connect(lambda _=False, k=k: self.set_size(k))
            row.addWidget(c)
            self.c_size[k] = c
        lay.addLayout(row)
        self.custom = QWidget()
        cr = QHBoxLayout(self.custom)
        cr.setContentsMargins(0, 0, 0, 0)
        self.sp = []
        for t, val in (("Ancho", 25), ("Alto", 25)):
            s = QDoubleSpinBox()
            s.setRange(CA.MIN_MM / 10, CA.MAX_MM / 10)
            s.setDecimals(1)
            s.setSuffix(" cm")
            s.setValue(val)
            s.valueChanged.connect(lambda _v: self.set_size(""))
            cr.addWidget(_label(t, "", False))
            cr.addWidget(s)
            self.sp.append(s)
        cr.addStretch(1)
        lay.addWidget(self.custom)
        lay.addWidget(self._cap("Estilo"))
        row = QHBoxLayout()
        row.setSpacing(10)
        self.c_style = {}
        for k, (name, sub) in CA.STYLES.items():
            c = Choice(lambda p, r, k=k: self._draw_style(p, r, k), name, sub, 210)
            c.clicked.connect(lambda _=False, k=k: self.set_style(k))
            row.addWidget(c)
            self.c_style[k] = c
        lay.addLayout(row)
        c = VK.Card()
        r = QHBoxLayout()
        self.sum = _label("", "h2")
        r.addWidget(self.sum, 1)
        self.b_create = VK.button("Crear el álbum", "primary")
        self.b_create.clicked.connect(self.create)
        r.addWidget(self.b_create)
        c.add(r)
        self.loss = c.add(_label("", "muted"))
        self.who = QWidget()
        r = QHBoxLayout(self.who)
        r.setContentsMargins(0, 0, 0, 0)
        self.who_b = {}
        for k in ("picked", "client"):
            b = QPushButton()
            b.setObjectName("chip")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=k: self.set_scope(k))
            r.addWidget(b)
            self.who_b[k] = b
        r.addStretch(1)
        c.add(self.who)
        self.c_sum = c
        lay.addWidget(c)
        lay.addWidget(_label("Se maqueta solo y luego cambias lo que quieras. Las fotos salen con tu edición y los originales "
                             "no se tocan.", "muted"))
        self.c_none = VK.Card()
        r = QHBoxLayout()
        self.none = _label("", "h2")
        r.addWidget(self.none, 1)
        self.b_sel = VK.button("Ir a Selección", "ghost")
        self.b_sel.clicked.connect(lambda: self.v.show_section("selection"))
        r.addWidget(self.b_sel)
        self.c_none.add(r)
        lay.addWidget(self.c_none)
        self.thumbs.ready.connect(lambda _p: [c.update() for c in self.c_style.values()] if self.at("create") else None)

    @staticmethod
    def _cap(t: str) -> QLabel:
        lab = QLabel(t.upper())
        lab.setObjectName("cardTitle")
        return lab

    def _b_album(self, lay) -> None:
        self.b_style = VK.button("Tamaño y estilo…", "ghost")
        self.b_style.clicked.connect(self.open_style)
        self.b_pdf = VK.button("PDF para imprenta…", "primary", "export")
        self.b_pdf.clicked.connect(self.open_pdf)
        _t, self.al_sub = self._head(lay, "Álbum", self._undo_btn(), self.b_style, self.b_pdf)
        self.c_warn = VK.Card()
        r = QHBoxLayout()
        self.warn = _label("", "warn")
        r.addWidget(self.warn, 1)
        self.b_warn = VK.button("Ver qué ha cambiado", "ghost")
        self.b_warn.clicked.connect(lambda: self.show("notes"))
        r.addWidget(self.b_warn)
        self.c_warn.add(r)
        lay.addWidget(self.c_warn)
        self.c_busy = self._busy_card()
        lay.addWidget(self.c_busy)
        self.spreads = Spreads(self)
        self.spreads.opened.connect(self.open_spread)
        lay.addWidget(self.spreads)

    def _busy_card(self) -> VK.Card:
        c = VK.Card()
        r = QHBoxLayout()
        r.addWidget(_label("El álbum tiene cambios sin guardar en FLOW. Guárdalos allí o descártalos; hasta entonces, aquí "
                           "solo puedes mirarlo.", "warn"), 1)
        b = VK.button("Ir a FLOW", "ghost", "flow")
        b.clicked.connect(self.open_flow)
        r.addWidget(b)
        c.add(r)
        return c

    def _b_page(self, lay) -> None:
        b1, b2 = VK.button("‹", "ghost", None, "Doble página anterior"), VK.button("›", "ghost", None, "Doble página siguiente")
        b1.clicked.connect(lambda: self.step(-1))
        b2.clicked.connect(lambda: self.step(1))
        self.pg_t, _s = self._head(lay, "", b1, b2, self._undo_btn(), back="Todas las páginas")
        self.c_touch = VK.Card()
        r = QHBoxLayout()
        self.touch = _label("", "warn")
        r.addWidget(self.touch, 1)
        self.b_keep = VK.button("Dejarla como está", "ghost")
        self.b_keep.clicked.connect(lambda: self._want(None))
        self.b_redo = VK.button("Rehacerla", "ghost")
        self.b_redo.clicked.connect(self._redo_anyway)
        r.addWidget(self.b_redo)
        r.addWidget(self.b_keep)
        self.c_touch.add(r)
        self.want: int | None = None
        row = QHBoxLayout()
        row.setSpacing(18)
        self.spread = SpreadView(self)
        self.spread.picked.connect(self.pick)
        row.addWidget(self.spread, 1, Qt.AlignTop)
        col = QWidget()
        col.setFixedWidth(210)
        cv = QVBoxLayout(col)
        cv.setContentsMargins(0, 0, 0, 0)
        self.forms_t = self._cap("Esta página · otras formas")
        cv.addWidget(self.forms_t)
        self.forms = QVBoxLayout()
        self.forms.setSpacing(8)
        cv.addLayout(self.forms)
        self.forms_n = _label("", "muted")
        cv.addWidget(self.forms_n)
        cv.addStretch(1)
        row.addWidget(col)
        lay.addLayout(row)
        lay.addWidget(self.c_touch)
        self.c_swap = VK.Card("Cambiar la foto marcada por otra")
        r = QHBoxLayout()
        self.scope = {}
        for k, t in (("chapter", "De este capítulo"), ("all", "De todas las elegidas")):
            b = QPushButton(t)
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.clicked.connect(self._fill_swap)
            r.addWidget(b)
            self.scope[k] = b
        self.scope["chapter"].setChecked(True)
        r.addStretch(1)
        self.c_swap.add(r)
        self.swap = CT.PhotoGrid(self.sel.thumbs, theme.ACCENT, 120)
        self.swap.opened.connect(self.replace)
        self.c_swap.add(self.swap)
        self.swap_n = self.c_swap.add(_label("", "muted"))
        lay.addWidget(self.c_swap)

    def _b_opener(self, lay) -> None:
        self.op_t, _s = self._head(lay, "", self._undo_btn(), back="Todas las páginas")
        row = QHBoxLayout()
        row.setSpacing(24)
        self.op_view = SpreadView(self, 460)
        self.op_view.setMinimumWidth(320)
        row.addWidget(self.op_view, 2, Qt.AlignTop)
        col = QVBoxLayout()
        self.op_sub = _label("", "muted")
        col.addWidget(self.op_sub)
        g = QGridLayout()
        self.e_title, self.e_sub = QLineEdit(), QLineEdit()
        self.l_sub = _label("Debajo", "", False)
        for n, (lab, e, role) in enumerate(((_label("Título", "", False), self.e_title, "title"),
                                            (self.l_sub, self.e_sub, "subtitle"))):
            g.addWidget(lab, n, 0)
            g.addWidget(e, n, 1)
            e.editingFinished.connect(lambda e=e, role=role: self._titled(e, role))
        col.addLayout(g)
        self.op_grid = CT.PhotoGrid(self.sel.thumbs, theme.ACCENT, 130)
        self.op_grid.opened.connect(self.replace)
        col.addWidget(self.op_grid)
        col.addStretch(1)
        row.addLayout(col, 3)
        lay.addLayout(row)

    def _b_notes(self, lay) -> None:
        self.no_t, _s = self._head(lay, "", self._undo_btn(), back="Todas las páginas")
        lay.addWidget(_label("Nada se rehace solo: tú decides qué hacer con cada cosa.", "muted"))
        self.no_lay = QVBoxLayout()
        self.no_lay.setSpacing(12)
        lay.addLayout(self.no_lay)

    def _b_pdf(self, lay) -> None:
        self._head(lay, "PDF para imprenta", self._undo_btn(), back="Volver al álbum")
        row = QHBoxLayout()
        row.setSpacing(24)
        col = QVBoxLayout()
        col.setSpacing(10)
        r = QHBoxLayout()
        r.addWidget(_label("Imprenta", "", False))
        self.prof = QComboBox()
        self.prof.activated.connect(lambda _i: self._profile_changed())
        r.addWidget(self.prof, 1)
        col.addLayout(r)
        self.even = QCheckBox("Esta imprenta pide páginas pares")
        self.even.setToolTip("Se guarda en el perfil de la imprenta. Al revisar, te ofrece añadir la que falte.")
        self.even.clicked.connect(self.set_even)
        col.addWidget(self.even)
        col.addWidget(self._cap("Lo que se ha revisado"))
        self.pf = QVBoxLayout()
        self.pf.setSpacing(8)
        col.addLayout(self.pf)
        r = QHBoxLayout()
        self.b_save = VK.button("Guardar el PDF…", "primary")
        self.b_save.clicked.connect(self.save_pdf)
        r.addWidget(self.b_save)
        self.pf_n = _label("", "muted")
        r.addWidget(self.pf_n, 1)
        col.addLayout(r)
        row.addLayout(col, 3)
        right = QVBoxLayout()
        self.pf_view = SpreadView(self, 380)
        self.pf_view.setMinimumWidth(260)
        right.addWidget(self.pf_view)
        self.pf_cap = _label("", "muted")
        self.pf_cap.setAlignment(Qt.AlignCenter)
        right.addWidget(self.pf_cap)
        right.addStretch(1)
        row.addLayout(right, 2)
        lay.addLayout(row)
        c = VK.Card()
        r = QHBoxLayout()
        t = QVBoxLayout()
        t.addWidget(_label("¿Quieres retocarlo a mano?", "h2"))
        self.fl_n = _label("", "muted")
        t.addWidget(self.fl_n)
        r.addLayout(t, 1)
        self.b_flow = VK.button("Retocar en FLOW", "ghost", "flow")
        self.b_flow.clicked.connect(self.open_flow)
        r.addWidget(self.b_flow)
        c.add(r)
        lay.addWidget(c)

    # ------------------------------------------------------------------ dibujos de las tarjetas
    def _custom(self) -> str:
        return "{:g}x{:g}mm".format(*(round(s.value() * 10, 1) for s in self.sp))

    def _draw_size(self, p, r: QRectF, k: str) -> None:
        w, h = CA.size_mm(k or self._custom())
        s = r.height() / max(300.0, h) if k else min(r.height() / h, r.width() / w)
        p.fillRect(QRectF(r.center().x() - w * s / 2, r.bottom() - h * s, w * s, h * s), QColor(theme.TEXT_STRONG))

    def _draw_style(self, p, r: QRectF, k: str) -> None:
        w, h = CA.size_mm(self.size)
        s = min(r.width() / (2 * w), r.height() / h)
        x, y = r.center().x() - w * s, r.center().y() - h * s / 2
        big = max(CA.chapters(self.rows, self.doc), key=lambda c: len(c["rows"]), default=None) if self.doc else None
        rows = big["rows"] if big else []
        d = CA.blank("", self.size)
        _a, _b, aw, ah = ST.area(d, 0)
        ps = [{"aspect": self._aspect(q), "score": 0.0, "row": q} for q in rows] or \
            [{"aspect": 1.5, "score": 0.0, "row": None}] * 8
        pl = ST.plan(ps, aw / ah, k, 0)[:2]
        for n in range(2):
            box = QRectF(x + n * w * s, y, w * s - 1, h * s)
            p.fillRect(box, QColor("#ffffff"))
            f = box.width() / d["w"]
            for ph, cell in zip(pl[n]["photos"], pl[n]["cells"]) if n < len(pl) else ():
                cx, cy, cw, ch = (v * f for v in ST.cell_box(d, 0, cell))
                _photo(p, QRectF(box.left() + cx, box.top() + cy, cw, ch),
                       self.thumbs.get(ph["row"]["thumb"]) if ph["row"] and ph["row"]["thumb"] else None)

    def _aspect(self, row: dict) -> float:
        k = row["key"]
        if k not in self.aspects:
            self.aspects[k] = 1.5
            for f in (row["thumb"], row["path"]):
                try:
                    w, h = CA.img_size(f)
                    self.aspects[k] = w / h
                    break
                except (OSError, ValueError, AttributeError):
                    continue
        return self.aspects[k]

    # ------------------------------------------------------------------ leer
    def at(self, key: str) -> bool:
        return self.stack.currentWidget() is self.screens[key]

    def reload(self) -> None:
        if self.doc is not None:
            self.sel.reload()

    def _loaded(self) -> None:
        if self.v.frame.current() == "album":
            self.refresh()

    def refresh(self) -> None:
        d = self.doc
        if d is None or self.job is not None:
            return
        e = CA.entry_of(d)
        if (d["id"], e and e["id"]) != (self.doc_id, self.album_id):
            self.doc_id, self.album_id, self.a, self.error = d["id"], e and e["id"], None, ""
            self.aspects, self.pages = {}, []
            if e:
                try:
                    self.a = CA.Album.open(self.v.cfg, e)
                    self.size, self.density = self.a.info["size"], self.a.info["density"]
                except (CA.AlbumError, OSError, ValueError) as x:
                    self.error = str(x)
            self.stack.setCurrentWidget(self.screens["album" if self.a else "create"])
        elif self.a:
            try:
                self.a.reload()
            except (OSError, ValueError) as x:
                self.a, self.error = None, str(x)
                self.stack.setCurrentWidget(self.screens["create"])
        self.picked = CD.rows(d, self.sel.photos, self.sel.assigned, self.sel._kinds())
        self.hearts = CD.hearts(self.picked) if d["galleries"] or self.a and self._scope() == "client" else set()
        if self.a:
            self.scope_k = self._scope()
        elif not self.hearts:
            self.scope_k = "picked"
        self._scoped()
        self.scores = CA.score_of(self.sel.photos, self.sel.scores)
        want = {k: "in" for k in [r["key"] for r in self.picked] + (self.a.used() if self.a else [])}
        self.by_key = {r["key"]: r for r in CD.rows(dict(d, selection=want), self.sel.photos, self.sel.assigned)}
        for r in self.picked:
            self.by_key[r["key"]] = r
        self.recheck()
        self.show(next(k for k in self.screens if self.at(k)))

    def _scope(self) -> str:
        return self.a.info.get("scope", "picked")

    def _scoped(self) -> None:
        self.rows = [r for r in self.picked if self.scope_k != "client" or r["key"] in self.hearts]

    def set_scope(self, k: str) -> None:
        self.scope_k = k
        self._scoped()
        self._f_create()

    def recheck(self) -> None:
        """Lo que ha cambiado respecto a la Selección, la edición y los permisos."""
        self.notes = self.a.changes(self.doc, self.rows, self.by_key, [r["key"] for r in self.picked]) if self.a else []

    def show(self, key: str) -> None:
        if key != "create" and self.a is None:
            key = "create"
        n = len(self.a.d["pages"]) if self.a else 0
        if key == "page" and (not self.pages or max(self.pages) >= n) or key == "opener" and (
                self.op >= n or self.a.kind(self.op) not in ("opener", "cover")):
            key = "album"
        self.stack.setCurrentWidget(self.screens[key])
        self.side.setVisible(self.a is not None and key not in ("create", "pdf"))
        busy = self.a is not None and self.a.busy()
        for b in self.undos:
            b.setEnabled(bool(self.a and self.a.back) and not busy)
        self._fill_side()
        getattr(self, "_f_" + key)()
        for k in ("page", "opener", "notes", "create"):
            if key == k:
                self.screens[k].widget().setEnabled(not (busy and k != "create"))

    def _fill_side(self) -> None:
        self.list.clear()
        if not self.a:
            return
        cur = self.pages[0] if self.at("page") and self.pages else self.op if self.at("opener") else -1
        dots = {c for x in self.notes for c in x["chapters"]}
        lines = [(PORTADA, "", "Portada", "", theme.MUTED)]
        lines += [(c["chapter"], str(n), c["name"], ("● " if c["chapter"] in dots else "") + str(c["photos"]),
                   theme.WARN if c["chapter"] in dots else theme.MUTED) for n, c in enumerate(self.a.index(), 1)]
        here = (self.a.d["pages"][cur].get("cel") or {}).get("chapter") or PORTADA if cur >= 0 else ""
        for k, left, name, right, color in lines:
            it = QListWidgetItem()
            it.setData(ROLE, k)
            it.setData(ROLE + 1, (left, name, right, color, False))
            it.setToolTip(name)
            self.list.addItem(it)
            if k == here:
                self.list.setCurrentItem(it)

    # ------------------------------------------------------------------ 1 · tamaño y estilo
    def set_size(self, k: str) -> None:
        self.size = k or self._custom()
        self._f_create()

    def set_style(self, k: str) -> None:
        self.density = k
        self._f_create()

    def open_style(self) -> None:
        self.size, self.density = self.a.info["size"], self.a.info["density"]
        if self.size not in CA.SIZES:
            for s, v in zip(self.sp, CA.size_mm(self.size)):
                s.blockSignals(True)
                s.setValue(v / 10)
                s.blockSignals(False)
        self.show("create")

    def _source(self) -> list[dict]:
        """Lo que se maqueta: lo elegido o, con el álbum hecho, sus fotos."""
        if not self.a:
            return self.rows
        out = []
        for c in self.a.index():
            for i in c["pages"]:
                if i != c["opener"]:
                    out += [dict(self.by_key[k], moment=c["chapter"]) for e in self.a.frames(i)
                            if (k := self.a.key(e)) in self.by_key]
        return out

    def _f_create(self) -> None:
        rows, has = self._source(), self.a is not None
        self.b_back.setVisible(has)
        self.custom.setVisible(self.size not in CA.SIZES)
        for k, c in self.c_size.items():
            c.setChecked(k == (self.size if self.size in CA.SIZES else ""))
            c.update()
        asp = {r["key"]: self._aspect(r) for r in rows}
        est = {}
        for k, c in self.c_style.items():
            est[k] = CA.estimate(self.doc, rows, self.scores, self.size, k, asp)
            c.setChecked(k == self.density)
            c.set_sub(f"{CA.STYLES[k][1]}" + (f" · {est[k]['pages']} páginas" if rows else ""))
        e = est[self.density]
        self.sum.setText(f"{_n(len(rows))} · {_n(len(CA.chapters(rows, self.doc)), 'capítulo', 'capítulos')} · "
                         f"{e['pages']} páginas")
        lost = round(e["loss"] * 100)
        self.loss.setText(f"A {CA.size_name(self.size)}, de cada foto se recorta de media un {lost} %." if lost else
                          f"A {CA.size_name(self.size)} las fotos entran casi enteras.")
        self.c_sum.setVisible(bool(rows))
        self.who.setVisible(not has and 0 < len(self.hearts) < len(self.picked))     # favoritas del cliente → álbum
        for k, t in (("picked", f"Todas las elegidas · {len(self.picked)}"),
                     ("client", f"Solo las que ha pedido el cliente · {len(self.hearts)}")):
            self.who_b[k].setText(t)
            self.who_b[k].setChecked(k == self.scope_k)
        self.b_create.setText("Aplicar" if has else "Crear el álbum")
        self.b_create.setEnabled(not has or (self.size, self.density) != (self.a.info["size"], self.a.info["density"]))
        self.c_none.setVisible(not rows or bool(self.error))
        self.none.setText((self.error + " Puedes crear otro.") if self.error else
                          "Todavía no has elegido fotos. El álbum se hace con las de «Selección».")
        self.b_sel.setVisible(not rows)

    def create(self) -> None:
        d, size, den, sc, cfg, scope = self.doc, self.size, self.density, dict(self.scores), self.v.cfg, self.scope_k
        rows = self._source()
        if not rows:
            return
        if self.a:
            t = sum(self.a.touched(i) for i in range(len(self.a.d["pages"])))
            if not self.v._ask("Se vuelven a colocar las mismas fotos, con sus capítulos, aperturas y títulos. Se pierden las "
                               "formas de página que hayas cambiado" + (" y lo retocado en FLOW" if t else "") +
                               ". Antes se guarda una versión. ¿Seguir?"):
                return
        if self.a:
            import celebration.photos as CPH
            if CPH.lost_text(d):                              # rehacerlo ahora dejaría fuera las que no se encuentran
                return self._fail(CPH.lost_text(d))
        a, by = self.a, dict(self.by_key)
        need = [by[k] for k in a.used() if k in by] if a else rows

        def done(files, err):
            if err:
                return self._fail(err)
            if a:
                self._do(lambda: a.restyle(size, den, by, files, sc))
            else:
                try:
                    self.a, e = CA.create(cfg, d, rows, files, sc, size, den, scope)
                except (CA.AlbumError, OSError) as x:
                    return self._fail(str(x))
                d["albums"].append(e)
                self.album_id, self.error = e["id"], ""
                self.v._changed("Crear el álbum")
                self.v.save_now()
            self.recheck()
            self.show("album")
        self._start(lambda pr, ca: CA.prepare_all(cfg, d, need, pr, ca), len(need), "Preparando las fotos", done)

    # ------------------------------------------------------------------ 2 · el álbum entero
    def _f_album(self) -> None:
        a = self.a
        idx = a.index()
        self.al_sub.setText(f"{CA.size_name(a.info['size'])} · {CA.STYLES[a.info['density']][0]} · "
                            f"{_n(len(a.places()))} · {_n(len(idx), 'capítulo', 'capítulos')} · {len(a.d['pages'])} páginas")
        self.c_busy.setVisible(a.busy())
        self.b_style.setEnabled(not a.busy())
        self.c_warn.setVisible(bool(self.notes) and not a.busy())
        new = [self._note_text(n)[0].lower() for n in self.notes if n["kind"] != "person"]
        who = [f"{n['name']} " + ("no tiene permiso de imagen" if n["why"] == "no da permiso" else n["why"]) for n in self.notes if n["kind"] == "person"]
        self.warn.setText(" ".join((["Algo ha cambiado desde que hiciste el álbum: " + "; ".join(new) + "."] if new else []) +
                                   (["Para que lo sepas: " + "; ".join(who) + "."] if who else [])))
        self.b_warn.setText("Ver qué ha cambiado" if new else "Ver en qué fotos")
        self.spreads.set_items()

    def go_chapter(self, mid: str) -> None:
        self.open_page(0 if mid == PORTADA else next(c["pages"][0] for c in self.a.index() if c["chapter"] == mid))

    def open_spread(self, n: int) -> None:
        self.spreads.sel = n
        pages = self.spreads.items[n]
        if len(pages) == 1 or all(self.a.kind(i) in ("cover", "opener") for i in pages):
            return self.open_page(pages[0])
        self.pages, self.cur = pages, (-1, "")
        self.show("page")

    def open_page(self, i: int, eid: str = "") -> None:
        if self.a.kind(i) in ("cover", "opener"):
            self.op = i
            return self.show("opener")
        self.pages = next(s for s in FM.spreads(self.a.d) if i in s)
        self.cur = (i, eid)
        self.show("page")

    # ------------------------------------------------------------------ 3 · una doble página
    def step(self, by: int) -> None:
        sp = [s for s in FM.spreads(self.a.d) if s]
        n = max(0, min(len(sp) - 1, sp.index(self.pages) + by))
        self.pages, self.cur = sp[n], (-1, "")
        if len(sp[n]) == 1 and self.a.kind(sp[n][0]) in ("cover", "opener"):
            return self.open_page(sp[n][0])
        self.show("page")

    def _f_page(self) -> None:
        a = self.a
        i, eid = self.cur
        if i not in self.pages:
            i = next((j for j in self.pages if a.kind(j) == "photos"), self.pages[0])
        fr = a.frames(i)
        if eid not in [e["id"] for e in fr]:
            eid = fr[0]["id"] if fr else ""
        self.cur, self.want = (i, eid), None
        name = a.d["pages"][i].get("section") or "Álbum"
        self.pg_t.setText(f"{name} · " + ("página " if len(self.pages) == 1 else "páginas ") +
                          " y ".join(str(j + 1) for j in self.pages))
        self.spread.show_pages(self.pages, eid)
        self._fill_forms()
        self._fill_swap()
        self._want(None)

    def _fill_forms(self) -> None:
        VK.clear_layout(self.forms)
        a, i = self.a, self.cur[0]
        forms, now = a.forms(i), a.form(i)
        for n, (name, cells) in enumerate(forms):
            c = Choice(lambda p, r, cells=cells: self._draw_form(p, r, cells), name, "", 74, True)
            c.setChecked(n == now)
            c.clicked.connect(lambda _=False, n=n: self.redo(n))
            self.forms.addWidget(c)
        self.forms_t.setText(f"PÁGINA {i + 1} · OTRAS FORMAS")
        self.forms_n.setText("" if len(forms) > 1 else "Con una sola foto no hay otra forma." if len(forms) == 1 else
                             "Es la apertura del capítulo: púlsala para cambiar su foto." if a.kind(i) == "opener" else
                             "Esta página la hiciste en FLOW: se cambia allí.")
        self.forms_n.setVisible(len(forms) < 2)

    def _draw_form(self, p, r: QRectF, cells) -> None:
        a, i = self.a, self.cur[0]
        d = a.d
        if i >= len(d["pages"]):
            return
        k = min(r.width() / d["w"], r.height() / d["h"])
        o = QPointF(r.center().x() - d["w"] * k / 2, r.center().y() - d["h"] * k / 2)
        p.fillRect(QRectF(o.x(), o.y(), d["w"] * k, d["h"] * k), QColor("#ffffff"))
        for e, c in zip(a.frames(i), cells):
            x, y, w, h = (v * k for v in ST.cell_box(d, i, c))
            _photo(p, QRectF(o.x() + x, o.y() + y, w, h), self.thumbs.get(e["path"]))

    def pick(self, i: int, eid: str) -> None:
        if self.a.kind(i) in ("opener", "cover"):
            return self.open_page(i)
        self.cur = (i, eid)
        self._f_page()

    def redo(self, n: int) -> None:
        if self.a.touched(self.cur[0]):
            self._fill_forms()
            return self._want(n)
        if n != self.a.form(self.cur[0]):
            self._do(lambda: self.a.redo_page(self.cur[0], n))
        self.show("page")

    def _want(self, n: int | None) -> None:
        self.want = n
        self.touch.setText("Esta página la retocaste en FLOW. Si la rehaces aquí, se pierde cómo colocaste las fotos. Se "
                           "guarda antes una versión.")
        self.c_touch.setVisible(n is not None)

    def _redo_anyway(self) -> None:
        n = self.want
        if n is not None:
            self._do(lambda: self.a.redo_page(self.cur[0], n))
            self.show("page")

    def _tiles(self, rows: list[dict], cur: str) -> list[CT.Tile]:
        place = self.a.places()
        return [CT.Tile(r["key"], r["thumb"], "proposed" if r["key"] == cur else "plain",
                        f"pág. {place[r['key']] + 1}" if r["key"] in place else "no está", tip=r["title"], actions=False)
                for r in rows]

    def _chapter_rows(self, i: int) -> list[dict]:
        mid = (self.a.d["pages"][i].get("cel") or {}).get("chapter")
        mine = {self.a.key(e) for c in self.a.index() if c["chapter"] == mid for j in c["pages"] for e in self.a.frames(j)}
        return sorted((r for r in self.by_key.values() if r["moment"] == mid or r["key"] in mine),
                      key=lambda r: (r["time"] is None, str(r["time"] or ""), r["key"]))

    def _fill_swap(self) -> None:
        i, eid = self.cur
        el = next((e for e in self.a.frames(i) if e["id"] == eid), None)
        self.c_swap.setVisible(el is not None)
        if el is not None:
            rows = self.picked if self.scope["all"].isChecked() else self._chapter_rows(i)
            self.swap.set_tiles(self._tiles(rows, self.a.key(el)))
            self.swap_n.setText("Si la que eliges ya está en el álbum, las dos se cambian de sitio: ninguna se repite ni se "
                                "pierde.")

    def replace(self, key: str) -> None:
        i, eid = (self.op, self.a.frames(self.op)[0]["id"]) if self.at("opener") else self.cur
        row, a, cfg, d = self.by_key.get(key), self.a, self.v.cfg, self.doc
        el = next((e for e in a.frames(i) if e["id"] == eid), None)
        if row is None or el is None or a.key(el) == key:
            return

        def done(files, err):
            if err:
                return self._fail(err)
            self._do(lambda: a.replace(i, eid, row, files))
            self.recheck()
            self.show("opener" if a.kind(i) in ("opener", "cover") else "page")
        self._start(lambda pr, ca: CA.prepare_all(cfg, d, [row], pr, ca), 1, "Preparando la foto", done)

    # ------------------------------------------------------------------ 4 · apertura y portada
    def _f_opener(self) -> None:
        a, i = self.a, self.op
        cover = a.kind(i) == "cover"
        t = a.title(i)
        self.op_t.setText("Portada" if cover else f"Apertura de «{t}»")
        self.op_sub.setText("Puedes elegir cualquiera de las del álbum. Sigue también en su página de dentro." if cover else
                            "Elige la foto que abre el capítulo. Sigue también en su página de dentro.")
        self.e_title.setText(t)
        self.e_sub.setText(a.title(i, "subtitle").strip())
        self.e_sub.setVisible(cover)
        self.l_sub.setVisible(cover)
        self.op_view.show_pages([i])
        fr = a.frames(i)
        rows = self.picked if cover else self._chapter_rows(i)
        self.op_grid.set_tiles(self._tiles(rows, a.key(fr[0]) if fr else ""))

    def _titled(self, e: QLineEdit, role: str) -> None:
        t = e.text().strip()
        if self.at("opener") and self.a and t != self.a.title(self.op, role).strip():
            if not t and role == "title":
                e.setText(self.a.title(self.op))
                return
            self._do(lambda: self.a.set_title(self.op, t or " ", role))
            self.show("opener")

    # ------------------------------------------------------------------ 5 · lo que ha cambiado
    def _note_text(self, n: dict) -> tuple[str, str]:
        ks, k = n["keys"], n["kind"]
        names = {c["chapter"]: c["name"] for c in self.a.index()}
        names = {**{m["id"]: m["name"] for m in self.doc["moments"]}, **names}
        ch = ", ".join(f"«{names.get(c, '')}»" for c in n["chapters"][:3])
        if k == "new":
            return f"{_n(len(ks), 'foto nueva', 'fotos nuevas')} en la Selección", f"Elegidas después de hacer el álbum: en {ch}."
        if k == "gone":
            pl = sorted({self.a.places()[x] + 1 for x in ks if x in self.a.places()})
            where = f"Sigue{'n' if len(ks) > 1 else ''} en " + (f"la página {pl[0]}" if len(pl) == 1 else "las páginas " + ", ".join(
                map(str, pl[:8]))) if pl else "Solo está en una apertura o en la portada"
            return f"{_n(len(ks), 'foto ya no está elegida', 'fotos ya no están elegidas')}", where + "."
        if k == "edited":
            return _n(len(ks), "foto tiene una edición más nueva", "fotos tienen una edición más nueva"), \
                "Se cambia solo la foto; la página se queda igual."
        if k == "order":
            return "Ha cambiado el orden de la historia" if n["moved"] else "Ha cambiado el nombre de un capítulo", \
                f"En la Selección: {ch}." if ch else ""
        return f"{n['name']} no tiene permiso de imagen", \
            ("Sale" if n["sure"] else "Puede salir") + f" en {_n(len(ks))} del álbum. Es un aviso: tú decides si se imprimen."

    def _f_notes(self) -> None:
        VK.clear_layout(self.no_lay)
        self.no_t.setText("Algo ha cambiado desde que hiciste el álbum" if any(n["kind"] != "person" for n in self.notes)
                          else "Para que lo revises")
        if not self.notes:
            self.no_lay.addWidget(VK.note("Nada por decidir: el álbum está al día.", "empty"))
        act = {"new": ("Añadirlas al capítulo", self.add_new), "gone": ("Cambiarla por otra", self.show_first),
               "edited": ("Ponerlas al día", self.update_photos), "order": ("Ponerlo como en la historia", self.follow),
               "person": ("Ver las fotos", self.show_first)}
        for n in self.notes:
            t, sub = self._note_text(n)
            c = VK.Card()
            r = QHBoxLayout()
            r.setSpacing(12)
            for k in n["keys"][:3]:
                q = self.by_key.get(k)
                if q and q["thumb"]:
                    lab = Mini(self.sel.thumbs, q["thumb"])
                    r.addWidget(lab)
            tx = QVBoxLayout()
            tx.addWidget(_label(t, "h2"))
            tx.addWidget(_label(sub, "muted"))
            r.addLayout(tx, 1)
            name, fn = act[n["kind"]]
            for b, f in ((VK.button(name, "ghost"), fn), (VK.button("Dejarlo así", "ghost"), self.leave)):
                b.clicked.connect(lambda _=False, f=f, n=n: f(n))
                r.addWidget(b)
            c.add(r)
            self.no_lay.addWidget(c)

    def leave(self, n: dict) -> None:
        self._do(lambda: self.a.leave(n, self.doc, self.rows, self.by_key))
        self._after_note()

    def _after_note(self) -> None:
        self.recheck()
        self.show("notes" if self.notes else "album")

    def show_first(self, n: dict) -> None:
        pl = self.a.places()
        k = next((k for k in n["keys"] if k in pl), None)
        if k is None:
            i = next(i for i in range(len(self.a.d["pages"])) if any(self.a.key(e) in n["keys"] for e in self.a.frames(i)))
            return self.open_page(i)
        self.open_page(pl[k], next(e["id"] for e in self.a.frames(pl[k]) if self.a.key(e) == k))

    def add_new(self, n: dict) -> None:
        a, d, rows, sc = self.a, self.doc, list(self.rows), dict(self.scores)
        self._with_files(n["keys"], lambda files: a.add(n["keys"], d, rows, files, sc))

    def update_photos(self, n: dict) -> None:
        self._with_files(n["keys"], lambda files: self.a.update_photos(n["keys"], files))

    def follow(self, _n) -> None:
        self._do(lambda: self.a.follow_story(self.doc, self.rows))
        self._after_note()

    def _with_files(self, keys, fn) -> None:
        cfg, d, need = self.v.cfg, self.doc, [self.by_key[k] for k in keys]

        def done(files, err):
            if err:
                return self._fail(err)
            self._do(lambda: fn(files))
            self._after_note()
        self._start(lambda pr, ca: CA.prepare_all(cfg, d, need, pr, ca), len(need), "Preparando las fotos", done)

    # ------------------------------------------------------------------ 6 · PDF
    def _profiles(self):
        import production as PR
        return PR.Profiles(self.v.cfg)

    def profile(self) -> dict:
        return self._profiles().get(self.prof.currentData() or "")

    def open_pdf(self) -> None:
        import production as PR
        cur = PR.spec(self.a.d).get("profile", PR.GENERIC_ID)
        self.all_issues = False
        self._fill_profiles(cur)
        self.show("pdf")

    def _fill_profiles(self, cur: str) -> None:
        self.prof.clear()
        for p in self._profiles().all():
            self.prof.addItem(p["name"], p["id"])
        self.prof.setCurrentIndex(max(0, self.prof.findData(cur)))

    def _own_profile(self) -> dict:
        """El perfil elegido para cambiarlo; el genérico no se toca: pasa a uno propio, «Mi imprenta»."""
        p = self.profile()
        if p.get("builtin"):
            p = dict(p, id="", name="Mi imprenta", builtin=False)
        return p

    def _save_profile(self, p: dict) -> None:
        p = self._profiles().save(p)
        self._fill_profiles(p["id"])
        self._profile_changed()

    def _profile_changed(self) -> None:
        import production as PR
        pid = self.prof.currentData()

        def fn():
            self.a._begin()
            PR.spec(self.a.d)["profile"] = pid
            self.a._end()
        if PR.spec(self.a.d).get("profile", PR.GENERIC_ID) != pid:
            self._do(fn)
        self.show("pdf")

    def set_even(self, on: bool) -> None:
        self._save_profile(dict(self._own_profile(), page_multiple=2 if on else 1))

    def choose_icc(self) -> None:
        import production as PR
        f, _ = QFileDialog.getOpenFileName(self.page, "Perfil de color de tu imprenta", "", "Perfil ICC (*.icc *.icm)")
        if not f:
            return
        i = PR.icc_info(f)
        if not i["ok"] or i["space"] != "CMYK":
            self.v._info("Ese archivo no es un perfil de color de imprenta (CMYK).")
            return
        self._save_profile(dict(self._own_profile(), icc=f))

    def _f_pdf(self) -> None:
        import production as PR
        if not self.prof.count():
            self._fill_profiles(PR.spec(self.a.d).get("profile", PR.GENERIC_ID))
        prof = self.profile()
        mult = int(prof.get("page_multiple") or 1)
        self.even.setChecked(mult > 1 and mult % 2 == 0)
        self.even.setEnabled(mult <= 2)
        self.even.setText("Esta imprenta pide páginas pares" if mult <= 2 else f"Esta imprenta pide múltiplos de {mult} páginas")
        self.issues = [x for x in self.a.check(prof) if not self._quiet(x)]
        self.issues.sort(key=lambda x: {"error": 0, "warning": 1}.get(x["level"], 2))
        VK.clear_layout(self.pf)
        n = len(self.issues) if self.all_issues else SHOWN
        for x in self.issues[:n]:
            self.pf.addWidget(self._issue_card(x, prof))
        if len(self.issues) > n:
            b = VK.button(f"Ver los {len(self.issues) - n} avisos que faltan", "ghost")
            b.clicked.connect(self._more)
            self.pf.addWidget(b, 0, Qt.AlignLeft)
        if not {x["code"] for x in self.issues} & {"bleed", "no_bleed", "safe_area", "pages", "page_size", "dimensions"}:
            c = VK.Card()
            c.add(_label("✓ Sangrado, márgenes y número de páginas, bien", "h2"))
            c.add(_label(f"{len(self.a.d['pages'])} páginas de {CA.size_name(self.a.info['size'])}, con "
                         f"{PR.px_to_mm(self.a.d, self.a.d['layout']['bleed']):.0f} mm de sangrado.", "muted"))
            self.pf.addWidget(c)
        first = next((x["page"] for x in self.issues if x.get("page") is not None), 0)
        self._look(first)
        why = CA.pdf_blocked()
        bad = any(x["level"] == "error" for x in self.issues)
        self.b_save.setEnabled(not why)
        self.pf_n.setText(why or ("Con un aviso rojo te pregunta antes de guardar." if bad else ""))
        no = self.flow_reason()
        self.b_flow.setEnabled(not no)
        self.b_flow.setToolTip(no)
        self.fl_n.setText(no + " El álbum y el PDF los haces igual desde aquí." if no else
                          "Se abre en FLOW, página a página, y vuelves aquí cuando acabes.")

    def _more(self) -> None:
        self.all_issues = True
        self._f_pdf()

    def _quiet(self, x: dict) -> bool:
        """Lo que no le sirve a nadie: el velo de las aperturas y las páginas en blanco puestas a propósito."""
        if x["code"] == "empty":
            return self.a.kind(x["page"]) == "blank"
        if x["code"] == "transparency":
            _pg, el = FM.find(self.a.d, x["element"])
            return bool(el) and el.get("name") == "Velo"
        return False

    def _issue_card(self, x: dict, prof: dict) -> VK.Card:
        c = VK.Card()
        r = QHBoxLayout()
        t = QVBoxLayout()
        title, sub = x["message"], ""
        if x["code"] == "dpi":
            _pg, el = FM.find(self.a.d, x["element"])
            name = f"la foto {el.get('name', '')}" if el else "una foto"
            ppp = x["message"].split(" a ")[-1].split(" ppp")[0]
            title = f"Página {x['page'] + 1}: {name} " + ("se verá borrosa" if x["level"] == "error" else "va justa")
            sub = (f"{ppp} ppp a este tamaño, y el mínimo son {coma(prof.get('min_dpi', 150)):g}." if x["level"] == "error" else
                   f"{ppp} ppp. Se recomiendan {coma(prof.get('rec_dpi', 300)):g}; se puede imprimir.")
        elif x["code"] == "icc":
            title = "Falta el perfil de color de tu imprenta"
            sub = "Sin él, los colores del papel pueden variar un poco. Pídeselo a tu imprenta."
        lab = _label({"error": "✕ ", "warning": "! "}.get(x["level"], "") + title, "h2")
        lab.setStyleSheet(f"color: {dict(error=theme.DANGER, warning=theme.WARN).get(x['level'], theme.TEXT)}; font-weight: 600;")
        t.addWidget(lab)
        if sub:
            t.addWidget(_label(sub, "muted"))
        r.addLayout(t, 1)
        b = None
        if x["code"] == "icc":
            b = VK.button("Elegir…", "ghost")
            b.clicked.connect(self.choose_icc)
        elif x["code"] == "pages" and (n := self.a.missing_pages(prof)):
            b = VK.button(f"Añadir {_n(n, 'página', 'páginas')} en blanco", "ghost", None, "Al final del álbum")
            b.clicked.connect(lambda: (self._do(lambda: self.a.add_blank(n)), self.show("pdf")))
        elif x.get("page") is not None:
            b = VK.button("Ir a la página", "ghost")
            b.clicked.connect(lambda: self.open_page(x["page"], x.get("element") or ""))
        if b:
            r.addWidget(b)
        c.add(r)
        if x.get("page") is not None:
            c.mousePressEvent = lambda _e: self._look(x["page"], x.get("element") or "")
            c.setCursor(Qt.PointingHandCursor)
        return c

    def _look(self, i: int, eid: str = "") -> None:
        self.pf_view.show_pages([i], eid or next((x["element"] for x in self.issues if x.get("page") == i), "") or "")
        self.pf_cap.setText(f"Página {i + 1}")

    def _ask_path(self) -> str:
        name = "".join(ch for ch in self.doc["name"] if ch not in '\\/:*?"<>|').strip() or "Celebración"
        f, _ = QFileDialog.getSaveFileName(self.page, "Guardar el PDF", os.path.join(os.path.expanduser("~"),
                                                                                     f"Álbum {name}.pdf"), "PDF (*.pdf)")
        return f

    def save_pdf(self) -> None:
        bad = [x for x in self.issues if x["level"] == "error"]
        if CA.pdf_blocked():
            return
        if bad and not self.v._ask(f"Hay {_n(len(bad), 'aviso rojo', 'avisos rojos')} sin arreglar. La imprenta puede "
                                   "rechazarlo o salir mal. ¿Guardar el PDF igual?"):
            return
        f = self._ask_path()
        if not f:
            return
        a, prof = self.a, self.profile()

        def done(rep, err):
            if err:
                return self._fail(err)
            if rep is None:
                self.v.saved_lbl.setText("PDF cancelado: no se ha guardado nada")
                return
            self.v._info(f"PDF guardado: {rep['pages']} páginas, con marcas de corte y sangrado.\n{f}" +
                         ("" if rep["ok"] else "\n\nAl comprobarlo: " + "; ".join(rep["errors"])) +
                         (f"\n\n{rep['cmyk_note']}" if rep.get("cmyk_note") else ""))
        self._start(lambda pr, ca: a.export_pdf(f, prof, lambda i, n: (pr(i, n), not ca())[1]), len(a.d["pages"]),
                    "Guardando el PDF · página", done)

    # ------------------------------------------------------------------ FLOW
    def flow_reason(self) -> str:
        ent = getattr(self.v.host, "_entitlements", None)
        return CA.flow_reason(ent()) if callable(ent) else ""

    def open_flow(self) -> None:
        h = self.v.host
        no = self.flow_reason()
        if no:
            self.v._info(no)
        elif h is None or not hasattr(h, "open_in"):
            self.v._info("FLOW se abre desde la ventana principal de PhootFlow.")
        else:
            h.open_in("flow", self.a.path, "ws:celebration", True)

    # ------------------------------------------------------------------ trabajo
    def undo(self) -> bool:
        if self.a is None or not self.a.undo():
            return False
        self.size, self.density = self.a.info["size"], self.a.info["density"]
        self.recheck()
        self.show(next(k for k in self.screens if self.at(k)))
        return True

    def _do(self, fn) -> None:
        try:
            fn()
        except (CA.AlbumError, OSError) as x:
            self._fail(str(x))

    def _fail(self, text: str) -> None:
        if text == "Cancelado.":
            self.v.saved_lbl.setText("Cancelado")
        else:
            self.v._info(text)

    def _start(self, fn, n: int, label: str, done) -> None:
        if self.job is not None:
            return
        j = self.job = _Job(fn)
        if self.sync:
            j.run()
            self.job = None
            return done(j.result, j.error)
        doc = self.doc
        self.strip_b.setRange(0, max(1, n))
        self.strip_b.setValue(0)
        self.strip_l.setText(f"{label} · 0 de {n}")
        self.b_cancel.setEnabled(True)
        self.strip.show()
        self.body.setEnabled(False)

        def step(a, b):
            self.strip_b.setValue(a)
            self.strip_l.setText(f"{label} · {a} de {b}")

        def fin():
            self.job = None
            self.strip.hide()
            self.body.setEnabled(True)
            if doc is self.doc:
                done(j.result, j.error)
            else:
                self.refresh()
        j.progress.connect(step)
        j.finished.connect(fin)
        j.start()

    def _cancel(self) -> None:
        if self.job:
            self.job.stop = True
            self.b_cancel.setEnabled(False)

    def stop(self) -> None:
        if self.job is not None:
            self.job.stop = True
            self.job.wait(8000)
        self.thumbs.stop()
        self.big.stop()


class Mini(QWidget):
    def __init__(self, thumbs, path: str):
        super().__init__()
        self.thumbs, self.path = thumbs, path
        self.setFixedSize(QSize(84, 56))
        thumbs.ready.connect(self._r)

    def _r(self, p: str) -> None:
        if p == self.path:
            self.update()

    def paintEvent(self, _e) -> None:
        CT.cover(QPainter(self), QRectF(self.rect()), self.thumbs.get(self.path), 5)

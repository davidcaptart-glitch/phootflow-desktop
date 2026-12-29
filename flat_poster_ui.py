"""«Convertir un cartel en diseño» en GRAPHICS (D-510, lámina CartelPlano_repaso): repasar los textos leídos y crear el diseño.

Una pantalla más de `GraphicsView.root_stack`, con las piezas de `shell_inside`: el cartel al centro (`Board`), los textos a la derecha y los pasos abajo.
Vale con el marco nuevo encendido y apagado (`room`: encendido, `graphics_frame` dice qué sitio dejan sus grupos).
El motor es `flat_poster`; leer y rehacer el fondo van en un hilo y se cancelan (`Job`); las letras parecidas, en el hilo principal, un texto cada vez."""
from __future__ import annotations

import copy
import os
import re
import threading

import numpy as np
from PySide6.QtCore import QEvent, QObject, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QKeySequence, QPainter, QPen, QPixmap, QPolygonF, QShortcut, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (QAbstractButton, QFileDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit, QProgressBar, QSizePolicy, QTextEdit,
                               QWidget)

import flat_fonts as FF
import flat_poster as FP
import flat_reader as FR
import shell_buttons as B
import shell_inside as IN
import theme as T
from settings_link import tr
from textos import claro

EXT = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".heif", ".avif")
FILTER = "Carteles (*.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff *.heic *.heif *.avif)"
TABS = (("review", "Repasar"), ("result", "Cómo quedará"), ("original", "Cartel original"))


def _ask_open(view) -> str:
    return QFileDialog.getOpenFileName(view, tr("Convertir un cartel en diseño"), getattr(view, "folder", "") or "", FILTER)[0]


def _warn(view, title: str, text: str) -> None:
    QMessageBox.warning(view, title, text)


def _sure(view, title: str, text: str, yes: str) -> bool:
    m = QMessageBox(QMessageBox.Question, title, text, QMessageBox.NoButton, view)
    a = m.addButton(yes, QMessageBox.AcceptRole)
    m.addButton(tr("Seguir aquí"), QMessageBox.RejectRole)
    m.exec()
    return m.clickedButton() is a


def pixmap(bgr: np.ndarray) -> QPixmap:
    h, w = bgr.shape[:2]
    rgb = np.ascontiguousarray(bgr[..., ::-1])
    return QPixmap.fromImage(QImage(rgb.data, w, h, 3 * w, QImage.Format_RGB888).copy())


class Job(QObject):
    """Un trabajo en un hilo. `fn(progress, cancelled)`; `done(resultado, error)` en el hilo de la ventana, salvo que se haya parado."""
    step = Signal(int, int)
    end = Signal(object, object)

    def __init__(self, fn, done, step=None):
        super().__init__()
        self.stop = threading.Event()
        self.fn, self.done = fn, done
        if step is not None:
            self.step.connect(lambda n, m: None if self.stop.is_set() else step(n, m))
        self.end.connect(self._end)
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        try:
            r, e = self.fn(lambda n, m: self.step.emit(int(n), int(m)), self.stop.is_set), None
        except BaseException as ex:  # noqa: BLE001 - llega a la ventana y se dice
            r, e = None, ex
        self.end.emit(r, e)

    def _end(self, r, e):
        if not self.stop.is_set():
            self.done(r, e)

    def close(self, limit: float = 0.0):
        self.stop.set()
        if limit:
            self.thread.join(limit)


def question(p: FP.Piece) -> str:
    """La pregunta corta de la ficha: «¿Es 8,50 €?», «¿Es un 1?»."""
    for d in p.doubts:
        if d.why == FP.PRICE:
            n = re.search(r"\d[\d.,]*\s*$", p.text[:d.a])
            return tr("¿Es {t}?").format(t=f"{n.group().strip()} €" if n else "€")
        if d.hint.isdigit() and len(d.hint) == 1:
            return tr("¿Es un {t}?").format(t=d.hint)
        if d.hint and d.why != FP.TWICE:                    # de dos lecturas distintas no se sabe cuál es la buena
            return tr("¿Es «{t}»?").format(t=d.hint)
    return tr("Míralo")


# ------------------------------------------------------------------ el cartel
class Board(QWidget):
    """El cartel con los recuadros de sus textos, o las cuatro esquinas de la foto. Rueda = acercar; arrastrar con él acercado = moverlo."""
    picked = Signal(object)
    marked = Signal(tuple)
    cornered = Signal()

    def __init__(self, page):
        super().__init__(page)
        self.page, self.pm = page, None
        self.free = QRect()
        self.zoom, self.off = 1.0, QPointF()
        self.pieces, self.sel, self.boxes = [], None, True
        self.corners, self.grab_at = None, -1
        self.marking, self.drawn, self.pan = False, None, None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(tr("El cartel"))

    def set_image(self, pm: QPixmap | None, keep: bool = False) -> None:
        self.pm = pm
        if not keep:
            self.zoom, self.off = 1.0, QPointF()
        self.update()

    def set_free(self, r: QRect) -> None:
        if r != self.free:
            self.free = r
            self.update()

    def view(self) -> tuple[float, QPointF]:
        """(píxeles de pantalla por píxel del cartel, dónde cae su esquina)."""
        w, h, f = self.pm.width(), self.pm.height(), QRectF(self.free)
        k = min(f.width() / w, f.height() / h, 2.0) * self.zoom
        return k, QPointF(f.center().x() - w * k / 2 + self.off.x(), f.center().y() - h * k / 2 + self.off.y())

    def to_view(self, x, y) -> QPointF:
        k, o = self.view()
        return QPointF(o.x() + x * k, o.y() + y * k)

    def to_image(self, p) -> tuple[float, float]:
        k, o = self.view()
        return (p.x() - o.x()) / k, (p.y() - o.y()) / k

    def poly(self, p: FP.Piece) -> QPolygonF:
        k, _o = self.view()
        q = copy.copy(p)
        q.w, q.h = p.w + 10 / k, p.h + 10 / k
        return QPolygonF([self.to_view(x, y) for x, y in q.corners()])

    def paintEvent(self, _e):
        g = QPainter(self)
        g.fillRect(self.rect(), QColor(T.BG))
        if self.pm is None or self.free.width() < 40 or self.free.height() < 40:
            g.end()
            return
        g.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        k, o = self.view()
        g.drawPixmap(QRectF(o.x(), o.y(), self.pm.width() * k, self.pm.height() * k), self.pm, QRectF(self.pm.rect()))
        tone = QColor(IN.tone_of(self))
        if self.corners is not None:
            q = QPolygonF([self.to_view(x, y) for x, y in self.corners])
            for c, w in ((QColor(T.CHROME), 5), (tone, 2.5)):
                g.setPen(QPen(c, w))
                g.setBrush(Qt.NoBrush)
                g.drawPolygon(q)
            for i, x in enumerate(q):
                g.setPen(QPen(QColor(T.WHITE), 3))
                g.setBrush(tone)
                g.drawEllipse(x, 12 if i == self.grab_at else 9, 12 if i == self.grab_at else 9)
        elif self.boxes:
            for p in self.pieces:
                here = p is self.sel
                c = QColor(T.WARN) if p.pending() else QColor(T.TEXT_SOFT) if p.stays() else tone
                pen = QPen(c, 3 if here else 1.6, Qt.DashLine if p.hand or p.stays() else Qt.SolidLine)
                g.setBrush(Qt.NoBrush)
                g.setPen(QPen(QColor(T.CHROME), 5 if here else 3.6))
                g.drawPolygon(self.poly(p))
                g.setPen(pen)
                g.drawPolygon(self.poly(p))
            if self.drawn is not None:
                g.setPen(QPen(QColor(T.CHROME), 4))
                g.drawRect(self.drawn)
                g.setPen(QPen(tone, 2, Qt.DashLine))
                g.drawRect(self.drawn)
        g.end()

    def at(self, pos) -> FP.Piece | None:
        found = [p for p in self.pieces if self.poly(p).containsPoint(QPointF(pos), Qt.OddEvenFill)]
        return min(found, key=lambda p: p.w * p.h, default=None)

    def _corner(self, pos) -> int:
        d = [(self.to_view(x, y) - pos).manhattanLength() for x, y in self.corners]
        i = int(np.argmin(d))
        return i if d[i] < 44 else -1

    def mousePressEvent(self, e):
        if self.pm is None or e.button() not in (Qt.LeftButton, Qt.MiddleButton):
            return
        pos = e.position()
        if self.corners is not None and e.button() == Qt.LeftButton:
            self.grab_at = self._corner(pos)
            self.update()
            if self.grab_at >= 0:
                return
        if self.marking and e.button() == Qt.LeftButton:
            self.drawn = QRectF(pos, pos)
            return
        self.pan = pos, QPointF(self.off), False

    def mouseMoveEvent(self, e):
        pos = e.position()
        if self.grab_at >= 0:
            x, y = self.to_image(pos)
            self.corners[self.grab_at] = min(max(0, x), self.pm.width()), min(max(0, y), self.pm.height())
            self.update()
        elif self.drawn is not None:
            self.drawn.setBottomRight(pos)
            self.update()
        elif self.pan is not None:
            a, off, moved = self.pan
            if moved or (pos - a).manhattanLength() > 6:
                self.pan = a, off, True
                if self.zoom > 1:
                    self.off = off + pos - a
                    self.update()
        elif self.pm is not None and self.free.width() > 40:
            hot = self.corners is None and self.boxes and not self.marking and self.at(pos) is not None or self.corners is not None and self._corner(pos) >= 0
            self.setCursor(Qt.CrossCursor if self.marking else Qt.PointingHandCursor if hot else Qt.ArrowCursor)

    def mouseReleaseEvent(self, e):
        if self.grab_at >= 0:
            self.grab_at = -1
            self.update()
            self.cornered.emit()
        elif self.drawn is not None:
            r, self.drawn = self.drawn.normalized(), None
            self.update()
            if r.width() > 8 and r.height() > 8:
                self.marked.emit((*self.to_image(r.topLeft()), *self.to_image(r.bottomRight())))
        elif self.pan is not None:
            moved, self.pan = self.pan[2], None
            if not moved and self.corners is None and self.boxes and e.button() == Qt.LeftButton:
                p = self.at(e.position())
                if p is not None:
                    self.picked.emit(p)

    def mouseDoubleClickEvent(self, _e):
        self.zoom, self.off = 1.0, QPointF()
        self.update()

    def wheelEvent(self, e):
        if self.pm is None:
            return
        x, y = self.to_image(e.position())
        self.zoom = min(8.0, max(1.0, self.zoom * 1.0015 ** e.angleDelta().y()))
        if self.zoom == 1.0:
            self.off = QPointF()
        else:
            self.off += e.position() - self.to_view(x, y)
        self.update()

    def show_piece(self, p: FP.Piece) -> None:
        """Con el cartel acercado, lo elegido entra en lo que se ve."""
        if self.zoom > 1 and self.pm is not None and not self.free.contains(self.poly(p).boundingRect().toRect()):
            self.off += QRectF(self.free).center() - self.to_view(p.cx, p.cy)
        self.update()


# ------------------------------------------------------------------ las piezas del panel
class Field(QPlainTextEdit):
    """Lo que pone, con lo dudoso en ámbar y subrayado. Las líneas son las del cartel."""

    def __init__(self, p: FP.Piece, blank: str, wide: int, mode: str):
        super().__init__()
        self.p, self.wide, self.hit = p, wide - 26, IN.HIT.get(mode, 34)
        self.font_ = T.ui_font(T.UI_TEXT, 17 if mode == "touch" else 16, 400)
        self.setPlainText(p.text)
        self.setPlaceholderText(blank)
        self.setTabChangesFocus(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setAccessibleName(blank)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumWidth(1)
        self.mark()
        self.fit()

    def fit(self) -> None:
        """El alto que pide lo escrito (hasta seis líneas), sin esperar a pintarse."""
        m = QFontMetricsF(self.font_)
        h = m.boundingRect(QRectF(0, 0, self.wide, 1e5), int(Qt.TextWordWrap | Qt.TextWrapAnywhere), self.toPlainText() or "A").height()
        self.setFixedHeight(int(max(self.hit + 4, min(6 * m.lineSpacing(), h) + 22)))

    def mark(self) -> None:
        out = []
        for d in [] if self.p.seen else self.p.doubts:
            if d.why == FP.HAND:
                continue
            s = QTextEdit.ExtraSelection()
            f = QTextCharFormat()
            f.setForeground(QColor(T.WARN))
            f.setUnderlineColor(QColor(T.WARN))
            f.setUnderlineStyle(QTextCharFormat.SingleUnderline)
            f.setFontWeight(QFont.DemiBold)
            c = QTextCursor(self.document())
            c.setPosition(d.a)
            c.setPosition(min(d.b, len(self.toPlainText())), QTextCursor.KeepAnchor)
            s.cursor, s.format = c, f
            out.append(s)
        self.setExtraSelections(out)


class Sample(QAbstractButton):
    """Una letra parecida, escrita con ella."""

    def __init__(self, text: str, font: tuple, on: bool):
        super().__init__()
        self.sample, self.fam = " ".join(text.split())[:9].strip() or "Aa", font
        self.setCheckable(True)
        self.setChecked(on)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(font[0])
        self.setToolTip(font[0])
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self):
        return QSize(80, 62 if IN.mode_of(self) != "touch" else 70)

    minimumSizeHint = sizeHint

    def paintEvent(self, _e):
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        tone, r = QColor(IN.tone_of(self)), QRectF(self.rect()).adjusted(1, 1, -1, -1)
        g.setPen(QPen(tone if self.isChecked() else QColor(T.TEXT_STRONG if self.hasFocus() else T.EDGE_HOVER), 2 if self.isChecked() or self.hasFocus() else 1))
        g.setBrush(QColor(T.SURFACE_3 if self.underMouse() else T.SURFACE))
        g.drawRoundedRect(r, 9, 9)
        f = QFont(self.fam[0])
        f.setBold(self.fam[1])
        f.setItalic(self.fam[2])
        f.setPixelSize(22)
        w = QFontMetricsF(f).horizontalAdvance(self.sample)
        f.setPixelSize(max(9, int(22 * min(1.0, (r.width() - 14) / max(1, w)))))
        g.setFont(f)
        g.setPen(QColor(T.TEXT_STRONG))
        g.drawText(r.adjusted(4, 4, -4, -22), Qt.AlignCenter, self.sample)
        f = T.ui_font(T.UI_TEXT, 13, 500)
        g.setFont(f)
        g.setPen(QColor(B.ink_of(IN.tone_of(self)) if self.isChecked() else T.TEXT_SOFT))
        g.drawText(r.adjusted(4, r.height() - 24, -4, -4), Qt.AlignCenter, QFontMetricsF(f).elidedText(self.fam[0], Qt.ElideRight, r.width() - 10))
        g.end()


class Strip(QWidget):
    """El trozo del cartel donde está el texto."""

    def __init__(self, bgr: np.ndarray, p: FP.Piece, wide: int):
        super().__init__()
        self.pm = pixmap(FP.crop(bgr, p, max(6.0, p.h * .12)))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumWidth(1)
        self.setFixedHeight(int(min(110, max(34, wide * self.pm.height() / max(1, self.pm.width())))))

    def paintEvent(self, _e):
        g = QPainter(self)
        g.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        k = min(self.width() / self.pm.width(), self.height() / self.pm.height())
        w, h = self.pm.width() * k, self.pm.height() * k
        g.fillRect(self.rect(), QColor(T.CHROME))
        g.drawPixmap(QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h), self.pm, QRectF(self.pm.rect()))
        g.end()


class Row(QAbstractButton):
    """Un texto del cartel, cerrado: lo que pone, su color, su letra y, si hay duda, la pregunta."""

    def __init__(self, p: FP.Piece, fn):
        super().__init__()
        self.p = p
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.clicked.connect(lambda _=False: fn(p))
        self.setAccessibleName(", ".join(x for x in (" ".join(p.text.split()) or tr("Sin escribir"), self.under(), self.ask()) if x))

    def ask(self) -> str:
        return question(self.p) if self.p.pending() else ""

    def under(self) -> str:
        p = self.p
        if p.keep or p.stays() and not p.pending():
            return tr("Se queda en la imagen")
        f = p.font or (p.fonts[0] if p.fonts else ())
        return f[0] if f else ""

    def sizeHint(self):
        return QSize(120, 72 if IN.mode_of(self) == "touch" else 58)

    minimumSizeHint = sizeHint

    def paintEvent(self, _e):
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        p, r = self.p, QRectF(self.rect())
        wait = p.pending()
        g.setPen(Qt.NoPen)
        g.setBrush(QColor(T.WARN if wait else T.SURFACE_4))
        g.drawRoundedRect(r, 9, 9)
        g.setBrush(QColor(T.SURFACE_3 if self.underMouse() else T.SURFACE_2))
        g.drawRoundedRect(r.adjusted(4, 0, 0, 0), 8, 8)
        if self.hasFocus():
            g.setPen(QPen(QColor(T.TEXT_STRONG), 1.5))
            g.setBrush(Qt.NoBrush)
            g.drawRoundedRect(r.adjusted(1, 1, -1, -1), 8, 8)
        touch = IN.mode_of(self) == "touch"
        big, low = T.ui_font(T.UI_TEXT, 17 if touch else 15, 600), T.ui_font(T.UI_TEXT, 14, 400)
        a = QRectF(18, 7, r.width() - 30, r.height() / 2 - 5)
        b = QRectF(18, r.height() / 2, r.width() - 30, r.height() / 2 - 7)
        g.setFont(big)
        g.setPen(QColor(T.TEXT_SOFT if p.stays() and not wait else T.TEXT_STRONG))
        text = " · ".join(" ".join(x.split()) for x in p.text.split("\n") if x.strip()) or tr("Sin escribir")
        g.drawText(a, Qt.AlignVCenter | Qt.AlignLeft, QFontMetricsF(big).elidedText(text, Qt.ElideRight, a.width()))
        ask, x = self.ask(), b.left()
        room = b.width()
        if ask:
            f = T.ui_font(T.UI_TEXT, 14, 600)
            g.setFont(f)
            g.setPen(QColor(T.WARN))
            ask = QFontMetricsF(f).elidedText(ask, Qt.ElideRight, room * .62)
            room -= QFontMetricsF(f).horizontalAdvance(ask) + 10
            g.drawText(b, Qt.AlignVCenter | Qt.AlignRight, ask)
        if not p.stays() or wait:
            g.setPen(QPen(QColor(T.TEXT_SOFT), 1))
            g.setBrush(QColor(p.color))
            g.drawRoundedRect(QRectF(x + .5, b.center().y() - 6.5, 13, 13), 3.5, 3.5)
            x, room = x + 21, room - 21
        g.setFont(low)
        g.setPen(QColor(T.TEXT_SOFT))
        g.drawText(QRectF(x, b.top(), room, b.height()), Qt.AlignVCenter | Qt.AlignLeft, QFontMetricsF(low).elidedText(self.under(), Qt.ElideRight, room))
        g.end()


# ------------------------------------------------------------------ la pantalla
class FlatPage(QWidget):
    """Estados (`state`): «wait» (leyendo, rehaciendo o bajando), «corners» (es una foto), «review» y «none» (sin textos o sin lector)."""

    def __init__(self, view, path: str):
        super().__init__()
        import edits_engine  # noqa: F401 - se carga en el hilo principal
        import shell_frame as SF
        self.view, self.path, self.name = view, path, os.path.splitext(os.path.basename(path))[0]
        self.came = view.root_stack.currentWidget()
        self.im = self.photo = self.out = None               # el cartel, la foto de la que salió y cómo quedará (imagen, tapados a lo simple, de qué)
        self.pieces, self.sel, self.tab, self.state = [], None, "review", "wait"
        self.past, self.next, self.typing = [], [], None
        self.job, self.area = None, None
        self.board = Board(self)
        self.board.picked.connect(self.open)
        self.board.marked.connect(self.mark)
        self.side = IN.Side("", 360)
        self.side.setParent(self)
        self.count = QLabel()
        self.count.setObjectName("inSoft")
        self.side.head.addWidget(self.count)
        self.top, self.low = SF.Group(self, tr("Qué se ve")), SF.Group(self, tr("Pasos"))
        self.low.square = True
        self.top.square = True
        self.tabs, self.steps = {}, {}
        for g, box in ((self.top, "t_lay"), (self.low, "s_lay")):
            h = QHBoxLayout(g)
            h.setContentsMargins(6, 6, 6, 6)
            h.setSpacing(4)
            setattr(self, box, h)
        for k, word in TABS:
            b = B.WordButton(tr(word), "", "graphics")
            b.clicked.connect(lambda _=False, k=k: self.show_tab(k))
            self.tabs[k] = b
            self.t_lay.addWidget(b)
        for k, word, tip, fn in (("mark", "Marcar un texto", "Dibuja un recuadro sobre un texto que falte y escribe lo que pone", self.toggle_mark),
                                 ("next", "Siguiente", "El siguiente texto por mirar", self.go_next), ("cancel", "Cancelar", "Dejarlo sin crear nada", self.cancel),
                                 ("main", "Crear el diseño", "", self.main)):
            b = B.WordButton(tr(word), "", "graphics", tr(tip) if tip else "")
            b.clicked.connect(lambda _=False, fn=fn: fn())
            self.steps[k] = b
            self.s_lay.addWidget(b)
        self.steps["main"].set_on(True)
        self.low.show()
        self.fonts = QTimer(self, interval=0)
        self.fonts.timeout.connect(self._one_font)
        self.later = QTimer(self, singleShot=True, interval=500)
        self.later.timeout.connect(self._reread)
        self.fams = None
        for keys, fn in ((QKeySequence.Undo, self.undo), (QKeySequence.Redo, self.redo), (QKeySequence("Ctrl+Shift+Z"), self.redo), (QKeySequence("Escape"), self.esc)):
            QShortcut(keys, self, fn, context=Qt.WidgetWithChildrenShortcut)
        self.dress()
        self.wait(tr("Abriendo el cartel…"))
        self.start(lambda p, c: FP.open_image(path), self._opened)

    # ------------------------------------------------------------ vestir y colocar
    def dress(self) -> None:
        fc = getattr(self.view.window(), "frame_c", None)
        on = fc is not None and fc.on
        self.mode = fc.mode if on and fc.mode in ("mouse", "pen", "touch") else "mouse"
        key, env = ((fc.key() or "graphics"), fc.shade("graphics")) if on else ("graphics", "")
        IN.dress(self, key, env, self.mode)
        for b in (*self.tabs.values(), *self.steps.values()):
            b.set_key(key, env)
            b.set_mode({"pen": "pick_pen", "touch": "pick_touch"}.get(self.mode, "pick") if b in self.tabs.values() else self.mode)
        self.side.setFixedWidth({"touch": 400}.get(self.mode, 390 if self.width() >= 1700 else 360 if self.width() >= 1200 else 320))

    def room(self, d: dict | None = None, fc=None) -> None:
        """`d` = el sitio libre que da el marco (`Deck.area`), con sus grupos si la vista ocupa la ventana; None = el marco está apagado."""
        self.area = d, fc
        W, H, e = self.width(), self.height(), 16
        if W < 60:
            return
        self.dress()
        for g, lay in ((self.top, self.t_lay), (self.low, self.s_lay)):
            lay.invalidate()
            g.resize(lay.sizeHint())
        at = self.mapTo(d["host"], self.rect().topLeft()) if d else None
        tx, ty, left, right, bottom = (W - self.top.width()) // 2, e, e, W - e, H - e
        if fc is not None:                                    # con los grupos del marco: arriba, entre el nombre y Exportar; si no cabe, debajo
            a, b = fc.left.geometry().right() + 12 - at.x(), fc.right.x() - 12 - at.x()
            ty = fc.left.y() - at.y()
            if b - a >= self.top.width():
                tx = max(a, min(tx, b - self.top.width()))
                y = max(fc.left.geometry().bottom() - at.y(), ty + self.top.height()) + 13
            else:
                y = fc.left.geometry().bottom() - at.y() + 13
                ty, y = y, y + self.top.height() + 10
            left = d["left"] + 4 - at.x()
            self.low.move((W - self.low.width()) // 2, fc.low_right.geometry().bottom() + 1 - at.y() - self.low.height())
            lo, hi = fc.low_left.geometry().right() + 12 - at.x() if fc.has_left else left, fc.low_right.x() - 12 - at.x()
            if fc.mode != "pen" and hi - lo >= self.low.width():
                self.low.move(max(lo, min(self.low.x(), hi - self.low.width())), self.low.y())
            elif self.low.width() > hi - lo:                  # no cabe entre ellos: encima
                self.low.move(self.low.x(), fc.low_right.y() - at.y() - self.low.height() - 8)
        else:
            y = e + self.top.height() + 12
            self.low.move((W - self.low.width()) // 2, H - e - self.low.height())
        self.top.move(max(8, tx), ty)
        tall = (fc.low_right.y() - at.y() if fc is not None else self.low.y()) - 12 - y
        if fc is None or self.low.geometry().right() > right - self.side.width():
            tall = min(tall, self.low.y() - 12 - y)
        self.side.setMaximumHeight(max(120, tall))
        self.side.layout().activate()
        self.side.setGeometry(right - self.side.width(), y, self.side.width(), max(120, min(tall, self._side_h())))
        self.side._moved.start()                              # la mascota se aparta del panel, también si solo cambia de sitio
        bottom = self.low.y() - 14
        self.board.setGeometry(self.rect())
        self.board.set_free(QRect(left + 4, y, max(40, right - self.side.width() - 20 - left), max(40, bottom - y)))
        for g in (self.side, self.top, self.low):
            g.raise_()

    def _side_h(self) -> int:
        lay, w = self.side.layout(), self.side.width()
        return lay.totalHeightForWidth(w) if lay.hasHeightForWidth() else lay.totalSizeHint().height()

    def again(self) -> None:
        if self.area is not None:
            fr = getattr(self.view, "flat_room", None)       # el marco vuelve a medir; sin él, sola
            fr() if fr is not None else self.room(None)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.area = self.area or (None, None)
        QTimer.singleShot(0, self, self.again)

    def showEvent(self, e):
        super().showEvent(e)
        self.area = self.area or (None, None)
        QTimer.singleShot(0, self, self.again)
        QTimer.singleShot(250, self, self.again)

    def event(self, e):
        if e.type() == QEvent.LayoutRequest:
            QTimer.singleShot(0, self, self.again)
        return super().event(e)

    # ------------------------------------------------------------ el trabajo de fondo
    def start(self, fn, done) -> None:
        if self.job is not None:
            self.job.close()
        self.job = Job(fn, done, self._step)

    def _step(self, n: int, m: int) -> None:
        if self.state == "wait":
            self.bar.setRange(0, max(1, m))
            self.bar.setValue(n)

    def wait(self, title: str, text: str = "") -> None:
        self.state = "wait"
        self.clear(title)
        if text:
            self.side.body.addWidget(IN.text(text))
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.setStyleSheet(f"QProgressBar {{ background: {T.SURFACE_3}; border: 0; border-radius: 3px; }}"
                               f"QProgressBar::chunk {{ background: {IN.tone_of(self)}; border-radius: 3px; }}")
        self.side.body.addWidget(self.bar)
        self.buttons()

    def clear(self, title: str, count: str = "") -> None:
        for lay in (self.side.body, self.side.foot):
            while lay.count():
                it = lay.takeAt(0)
                w = it.widget()
                if w is not None:
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()
                elif it.layout() is not None:
                    while it.layout().count():
                        x = it.layout().takeAt(0).widget()
                        if x is not None:
                            x.hide()
                            x.deleteLater()
        self.side.set_name(title)
        self.count.setText(count)
        self.count.setVisible(bool(count))

    def buttons(self) -> None:
        """Los pasos de abajo y el selector, según el estado."""
        s, on = self.steps, self.state
        n = sum(p.pending() for p in self.pieces)
        go = sum(not p.stays() for p in self.pieces)
        s["mark"].setVisible(on == "review")
        s["next"].setVisible(on == "review")
        s["main"].setVisible(on in ("review", "corners"))
        s["mark"].set_on(self.board.marking)
        s["next"].set_value(tr("{n} por mirar").format(n=n) if n else tr("todo mirado"))
        s["next"].setEnabled(n > 0)
        s["main"].set_word(self._straight() if on == "corners" else tr("Crear el diseño"))
        s["main"].set_value("" if on == "corners" else (tr("1 texto") if go == 1 else tr("{n} textos").format(n=go)))
        s["main"].setEnabled(on == "corners" or go > 0)
        self.top.setVisible(on == "review")
        for k, b in self.tabs.items():
            b.set_on(k == self.tab)
        if self.side.body.count():
            self.again()

    @staticmethod
    def _straight() -> str:
        return tr("Enderezar") if FR.reader().why() else tr("Enderezar y leer")

    # ------------------------------------------------------------ abrir, enderezar, leer
    def _opened(self, r, e) -> None:
        if e is not None:
            _warn(self.view, tr("Convertir un cartel en diseño"), tr("No se ha podido abrir {f}: {e}").format(f=os.path.basename(self.path), e=claro(e)))
            return self.leave()
        self.photo, camera = r
        self.board.set_image(pixmap(self.photo))
        q = FP.guess_corners(self.photo)
        if q is not None or camera:
            return self.ask_corners(q)
        self.read(self.photo)

    def ask_corners(self, q=None) -> None:
        self.state, self.sel = "corners", None
        h, w = self.photo.shape[:2]
        if q is None:
            q = [[.08 * w, .08 * h], [.92 * w, .08 * h], [.92 * w, .92 * h], [.08 * w, .92 * h]]
        self.board.pieces = []
        self.board.set_image(pixmap(self.photo))
        self.board.corners = [tuple(map(float, x)) for x in q]
        self.clear(tr("Parece la foto de un cartel"))
        b = self.side.body
        b.addWidget(IN.text(tr("Pon cada punto en una esquina del cartel. Así se lee mejor.")))
        b.addWidget(IN.button(self._straight(), self.straighten, "inMain"))
        b.addWidget(IN.button(tr("Leer tal cual"), lambda: self.read(self.photo)))
        self.buttons()

    def straighten(self) -> None:
        self.read(FP.straighten(self.photo, self.board.corners))

    def read(self, im: np.ndarray) -> None:
        self.board.corners = None
        self.im, self.pieces, self.sel, self.out = im, [], None, None
        self.past, self.next = [], []
        self.board.pieces = []
        self.board.set_image(pixmap(im))
        rd = FR.reader()
        self.wait(tr("Leyendo los textos…"), tr("Lo leo dos veces y comparo. Nada sale de tu equipo."))
        self.start(lambda p, c: ("", *FP.read_poster(im, rd, p, c)) if not rd.why() else (rd.why(), im, [], 0), self._read)

    def _read(self, r, e) -> None:
        if e is not None:
            return self.nothing(tr("No se ha podido leer"), claro(e))
        why, self.im, pieces, turned = r
        if turned:
            self.board.set_image(pixmap(self.im))
        if not pieces:
            return self.nothing(tr("No puedo leer los textos"), FR.why_text()) if why else self.nothing(tr("No encuentro ningún texto"), tr("Puedes marcarlos tú y escribir lo que pone."))
        self.pieces = sorted(pieces, key=lambda p: (p.cy - p.h / 2, p.cx))
        self.review()
        self.find_fonts()

    def nothing(self, title: str, text: str) -> None:
        self.state = "none"
        self.clear(title)
        b = self.side.body
        b.addWidget(IN.text(text))
        b.addWidget(IN.button(tr("Marcar los textos a mano"), lambda: (self.review(), self.toggle_mark()), "inMain"))
        b.addWidget(IN.button(tr("Ponerlo entero como imagen"), self.whole))
        b.addWidget(IN.button(tr("Probar con otra imagen"), self.other))
        self.buttons()

    def whole(self) -> None:
        self.leave()
        self.view.upload_new(self.path)

    def other(self) -> None:
        p = _ask_open(self.view)
        if p:
            open_flat(self.view, p)

    # ------------------------------------------------------------ las letras
    def find_fonts(self) -> None:
        if any(not p.fonts for p in self.pieces):
            self.fonts.start()

    def _one_font(self) -> None:
        if self.fams is None:
            self.fams = FF.families(self.view.cfg_dir)
            return
        p = next((x for x in ([self.sel] if self.sel in self.pieces else []) + self.pieces if not x.fonts), None)
        if p is None:
            self.fonts.stop()
            return
        p.fonts = FF.rank(self.im, p, self.fams)
        if p is self.sel and self.state == "review":
            self._samples()
        for r in self.side.inner.findChildren(Row):
            if r.p is p:
                r.update()

    def _reread(self) -> None:
        if self.sel in self.pieces and not self.sel.font and self.sel.text.strip():
            self.sel.fonts = []
            self._samples()
            self.find_fonts()

    def all_fonts(self) -> None:
        while any(not p.fonts for p in self.pieces):
            self._one_font()
        self.fonts.stop()

    # ------------------------------------------------------------ repasar
    def review(self) -> None:
        self.state, self.tab = "review", "review"
        self.board.boxes = True
        self.refresh()

    def refresh(self) -> None:
        self.board.pieces, self.board.sel = self.pieces, self.sel
        self.board.update()
        if self.tab == "review":
            self._list()
        self.buttons()

    def _list(self) -> None:
        n, more = len(self.pieces), sum(p.pending() for p in self.pieces)
        words = tr("1 texto") if n == 1 else tr("{n} textos").format(n=n)
        self.clear(tr("Textos del cartel"), words + (" · " + tr("{n} por mirar").format(n=more) if more else ""))
        self.count.setStyleSheet(f"color: {T.WARN if more else T.TEXT_SOFT};")
        at = None
        for p in self.pieces:
            w = self._card(p) if p is self.sel else Row(p, self.open)
            at = w if p is self.sel else at
            self.side.body.addWidget(w)
        if not self.pieces:
            self.side.body.addWidget(IN.text(tr("Pulsa «Marcar un texto» y dibuja un recuadro sobre cada uno.")))
        self.side.foot.addWidget(IN.text(tr(FP.CARE)))
        if self.photo is not None and self.im is self.photo:
            self.side.body.addWidget(IN.button(tr("Es una foto torcida: enderezar"), self.ask_corners, "inQuiet"))
        if at is not None:
            QTimer.singleShot(60, at, lambda: self.side.sc.verticalScrollBar().setValue(max(0, at.y() - 34)))

    def _card(self, p: FP.Piece) -> QFrame:
        f, v = IN.card(12, 8)
        f.setObjectName("flatCard")
        f.setStyleSheet(f"QFrame#flatCard {{ background: {T.SURFACE_2}; border: 0; border-left: 4px solid {T.WARN if p.pending() else IN.tone_of(self)}; border-radius: 9px; }}"
                        f"QPlainTextEdit {{ {T.ui_css(T.UI_TEXT)} font-size: {17 if self.mode == 'touch' else 16}px; background: {T.CHROME}; color: {T.TEXT_STRONG};"
                        f" border: 1px solid {IN.tone_of(self)}; border-radius: 9px; padding: 4px 7px; }}")
        head = QHBoxLayout()
        head.setSpacing(8)
        if p.pending():
            a = IN.text(tr("Míralo"), "inStrong", False)
            a.setStyleSheet(f"color: {T.WARN};")
            head.addWidget(a, 0, Qt.AlignTop)
        why = tr("Lo has marcado tú") if p.hand and p.text.strip() else tr(FP.WHY[p.doubts[0].why]) if p.doubts and not p.seen and not p.keep else (
            tr("Se queda en la imagen: no se podrá cambiar") if p.keep else tr("Mirado") if p.seen else tr("Las dos lecturas dicen lo mismo"))
        self.why = IN.text(why)
        head.addWidget(self.why, 1)
        v.addLayout(head)
        wide = self.side.width() - 58
        v.addWidget(Strip(self.im, p, wide))
        if p.keep:
            v.addWidget(IN.button(tr("Pasarlo a texto"), lambda: self.change(lambda: setattr(p, "keep", False))))
            return f
        self.field = Field(p, tr("Escribe lo que pone"), wide, self.mode)
        self.field.textChanged.connect(lambda: self.typed(p))
        v.addWidget(self.field)
        for d in p.doubts if not p.seen else []:
            if d.hint:
                q = copy.copy(p)
                q.doubts = [d]
                word = tr("La otra lectura: {t}").format(t=d.hint) if d.why == FP.TWICE else tr("Sí, {t}").format(t=question(q).strip("¿?").replace(tr("Es "), tr("es "), 1))
                v.addWidget(IN.button(word, lambda d=d: self.hint(p, d), "", tr("Lo cambia en el texto")))
        self.f_head = IN.section(tr("Letra más parecida"))
        v.addWidget(self.f_head)
        self.f_row = QHBoxLayout()
        self.f_row.setSpacing(6)
        v.addLayout(self.f_row)
        self._samples()
        h = QHBoxLayout()
        h.setSpacing(6)
        self.ok = IN.button(tr("Usar este texto") if p.hand else tr("Está bien"), lambda: self.accept(p), "inMain")
        self.ok.setEnabled(bool(p.text.strip()))
        h.addWidget(self.ok, 1)
        h.addWidget(IN.button(tr("Dejar en la imagen"), lambda: self.keep(p), "", tr("Se queda como está en el fondo: no se podrá cambiar")), 1)
        v.addLayout(h)
        return f

    def _samples(self) -> None:
        p = self.sel
        while self.f_row.count():
            w = self.f_row.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        self.f_head.setText(tr("Letra más parecida") if p.fonts else tr("Buscando letras parecidas…"))
        now = p.font or (p.fonts[0] if p.fonts else ())
        for x in p.fonts:
            b = Sample(p.text, x, x == now)
            b.clicked.connect(lambda _=False, x=x: self.change(lambda: setattr(p, "font", x)))
            self.f_row.addWidget(b, 1)

    def open(self, p: FP.Piece | None) -> None:
        if self.board.marking:
            self.toggle_mark()
        self.typing = None
        self.sel = p if p is not self.sel else None
        if self.sel is not None:
            self.board.show_piece(p)
        self.refresh()

    def go_next(self) -> None:
        i = self.pieces.index(self.sel) + 1 if self.sel in self.pieces else 0
        p = next((x for x in self.pieces[i:] + self.pieces[:i] if x.pending()), None)
        if p is not None:
            if self.tab != "review":
                self.show_tab("review")
            self.sel = None
            self.open(p)

    # ------------------------------------------------------------ cambiar y deshacer
    def _snap(self):
        return copy.deepcopy(self.pieces), self.pieces.index(self.sel) if self.sel in self.pieces else -1

    def remember(self) -> None:
        self.past.append(self._snap())
        del self.past[:-100]
        self.next, self.typing = [], None

    def change(self, fn) -> None:
        self.remember()
        fn()
        self.refresh()

    def hint(self, p: FP.Piece, d: FP.Doubt) -> None:
        self.remember()
        FP.take_hint(p, d)
        if not p.font:
            p.fonts = []
        self.refresh()
        self.find_fonts()

    def typed(self, p: FP.Piece) -> None:
        text = self.field.toPlainText()
        if text == p.text:
            return
        if self.typing is not p:                              # escribir seguido en un texto es un solo paso
            self.remember()
            self.typing = p
        FP.retext(p, text)
        p.seen = False
        self.field.mark()
        self.field.fit()
        self.ok.setEnabled(bool(text.strip()))
        if not p.font:                                        # con otras letras, la comparación es otra
            self.later.start()
        self.board.update()
        self.buttons()

    def accept(self, p: FP.Piece) -> None:
        self.remember()
        p.seen = True
        self.sel = None
        self.refresh()
        self.go_next()

    def keep(self, p: FP.Piece) -> None:
        self.remember()
        if p.hand and not p.text.strip():                     # un recuadro vacío no dice nada: se quita
            self.pieces = [x for x in self.pieces if x is not p]
        p.keep = True
        self.sel = None
        self.refresh()

    def can_undo(self) -> bool:
        return bool(self.past)

    def can_redo(self) -> bool:
        return bool(self.next)

    def _back(self, a: list, b: list) -> None:
        if self.state != "review" or not a:
            return
        b.append(self._snap())
        self.pieces, i = a.pop()
        self.sel, self.typing = self.pieces[i] if i >= 0 else None, None
        if self.tab != "review":
            return self.show_tab(self.tab)
        self.refresh()
        self.find_fonts()

    def undo(self) -> None:
        self._back(self.past, self.next)

    def redo(self) -> None:
        self._back(self.next, self.past)

    # ------------------------------------------------------------ marcar a mano
    def toggle_mark(self) -> None:
        if self.tab != "review":
            self.show_tab("review")
        self.board.marking = not self.board.marking
        self.board.drawn = None
        self.board.setCursor(Qt.CrossCursor if self.board.marking else Qt.ArrowCursor)
        if self.board.marking:
            self.sel = None
        self.refresh()

    def mark(self, box: tuple) -> None:
        self.board.marking = False
        im, rd = self.im, FR.reader()
        self.start(lambda p, c: FP.hand_piece(im, box, rd), self._marked)

    def _marked(self, p, e) -> None:
        if e is not None or p is None:
            return self.refresh()
        self.remember()
        self.pieces = sorted([*self.pieces, p], key=lambda q: (q.cy - q.h / 2, q.cx))
        self.sel = p
        self.refresh()
        self.field.setFocus()
        self.field.selectAll()
        self.find_fonts()

    # ------------------------------------------------------------ cómo quedará
    def _sig(self):
        return tuple((round(p.cx), round(p.cy), round(p.w), round(p.h)) for p in self.pieces if not p.stays())

    def show_tab(self, k: str) -> None:
        if self.state == "wait":
            return
        self.tab, self.board.marking = k, False
        self.board.boxes = k == "review"
        if k == "original":
            self.board.set_image(pixmap(self.im), True)
            self.clear(tr("Cartel original"))
            self.side.body.addWidget(IN.text(tr("Así está en tu archivo. No se toca.")))
            return self.buttons()
        if k == "review":
            self.board.set_image(pixmap(self.im), True)
            return self.refresh()
        self.background(self._result)

    def background(self, then) -> None:
        """El cartel sin los textos: lo que ya está hecho vale si los textos son los mismos."""
        self.all_fonts()
        if self.out is not None and self.out[2] == self._sig():
            return then()
        im, ps, sig = self.im, copy.deepcopy(self.pieces), self._sig()
        self.wait(tr("Rehaciendo el fondo…"), tr("Lo que había detrás de cada texto."))

        def done(r, e):
            self.state = "review"
            if e is not None:
                _warn(self.view, tr("Convertir un cartel en diseño"), claro(e))
                return self.show_tab("review")
            self.out = (*r, sig)
            then()
        self.start(lambda p, c: FP.clean(im, ps, None, p, c), done)

    def _texts(self, d: dict) -> list[dict]:
        return [FF.element(d, p) for p in self.pieces if not p.stays()]

    def _result(self) -> None:
        import graphics_engine as G
        self.state, self.tab, self.board.boxes = "review", "result", False
        h, w = self.im.shape[:2]
        d = G.new_design(w, h, "px")
        d["elements"] = self._texts(d)
        pm = pixmap(self.out[0])
        g = QPainter(pm)
        g.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        for el in d["elements"]:
            g.save()
            g.translate(el["x"] + el["w"] / 2, el["y"] + el["h"] / 2)
            g.rotate(el.get("rot", 0))
            g.translate(-el["w"] / 2, -el["h"] / 2)
            G.paint_element(g, el, self.view.canvas.cache)
            g.restore()
        g.end()
        self.board.set_image(pm, True)
        self.clear(tr("Cómo quedará"))
        n, stay = len(d["elements"]), sum(p.stays() for p in self.pieces)
        b = self.side.body
        b.addWidget(IN.text(tr("1 texto que podrás cambiar.") if n == 1 else tr("{n} textos que podrás cambiar.").format(n=n)))
        if stay:
            b.addWidget(IN.text(tr("1 se queda en la imagen.") if stay == 1 else tr("{n} se quedan en la imagen.").format(n=stay)))
        if self.out[1]:
            b.addWidget(IN.notice("warn", tr("Detrás de algún texto el fondo puede notarse"), tr("Con el relleno bueno queda mejor. Se baja una vez y trabaja en tu equipo."),
                                  IN.button(tr("Bajarlo (208 MB)"), self.get_fill)))
        b.addWidget(IN.text(tr("Si la letra no es la que quieres, en el diseño puedes elegir cualquier otra.")))
        self.buttons()

    def get_fill(self) -> None:
        import edits_engine as EE

        def fetch(progress, cancelled):
            def say(a, b):
                if cancelled():
                    raise FP.Cancelled()
                progress(a // 1_000_000, b // 1_000_000)
            EE.ensure_lama(say)

        def done(_r, e):
            self.state = "review"
            if e is not None:
                _warn(self.view, tr("Bajar el relleno"), claro(e))
            else:
                self.out = None
            self.show_tab("result")
        self.wait(tr("Bajando el relleno…"), tr("208 MB, solo la primera vez."))
        self.start(fetch, done)

    # ------------------------------------------------------------ acabar
    def main(self) -> None:
        if self.state == "corners":
            return self.straighten()
        if self.state == "review" and any(not p.stays() for p in self.pieces):
            self.background(self.create)

    def create(self) -> None:
        import graphics_engine as G
        v, h, w = self.view, *self.im.shape[:2]
        left = sum(p.pending() for p in self.pieces)
        try:
            back = FP.save_back(self.out[0], v.ddir)
        except OSError as e:
            _warn(v, tr("Convertir un cartel en diseño"), claro(e))
            return self.show_tab("review")
        d = FP.build(back, (w, h), self._texts(G.new_design(w, h, "px")), self.name)
        self.leave(back=False)
        v._start(d)
        v.save_now()
        v.refresh_mine()
        n = len(d["elements"]) - 1
        v.status_msg((tr("Cartel convertido: 1 texto que ya puedes cambiar.") if n == 1 else tr("Cartel convertido: {n} textos que ya puedes cambiar.").format(n=n)) + " "
                     + (tr("Quedaban {n} por mirar: repásalos.").format(n=left) if left else tr("El archivo original no se ha tocado.")))

    def esc(self) -> None:
        if self.board.marking:
            self.toggle_mark()
        elif self.sel is not None and self.state == "review" and self.tab == "review":
            self.open(self.sel)

    def cancel(self) -> None:
        if self.state == "wait" and self.pieces:               # lo que se está haciendo; lo repasado sigue
            self.job.close()
            self.state = "review"
            return self.show_tab("review")
        if self.past and not _sure(self.view, tr("Dejar el cartel"), tr("Lo que has repasado se pierde. El archivo original no se toca."), tr("Dejarlo")):
            return
        self.leave()

    def leave(self, back: bool = True) -> None:
        v = self.view
        self.shut()
        if v.root_stack.currentWidget() is self:
            v.root_stack.setCurrentWidget(self.came if back and self.came is not None else v.editor)
        v.root_stack.removeWidget(self)
        if v.flat_page is self:
            v.flat_page = None
        self.hide()
        self.deleteLater()

    def shut(self, limit: float = 0.0) -> None:
        self.fonts.stop()
        self.later.stop()
        if self.job is not None:
            self.job.close(limit)


# ------------------------------------------------------------------ las puertas
def here(view) -> FlatPage | None:
    """La pantalla, si es la que se ve."""
    p = getattr(view, "flat_page", None)
    return p if p is not None and view.root_stack.currentWidget() is p else None


def open_flat(view, path: str = "") -> None:
    """Archivo › Convertir un cartel en diseño… Si hay uno a medias (se pasó a otra cosa sin cancelarlo), vuelve a él."""
    if not path and getattr(view, "flat_page", None) is not None and here(view) is None:
        return view.root_stack.setCurrentWidget(view.flat_page)
    path = path or _ask_open(view)
    if not path:
        return
    old = getattr(view, "flat_page", None)
    came = view.root_stack.currentWidget()
    if old is not None:
        came = old.came if came is old else came
        old.leave()
    view.root_stack.setCurrentWidget(came)
    view.save_now()
    page = view.flat_page = FlatPage(view, path)
    view.root_stack.addWidget(page)
    view.root_stack.setCurrentWidget(page)


def stop(view, limit: float = 10.0) -> None:
    """Al cerrar GRAPHICS."""
    for p in (getattr(view, "flat_page", None), getattr(view, "_flat_offer", None)):
        if p is not None:
            p.shut(limit)


class Offer(QFrame):
    """Al soltar una imagen que parece un cartel: una línea sobre el lienzo que se puede dejar pasar. La imagen ya está puesta, como siempre."""

    def __init__(self, view, path: str):
        super().__init__(view.canvas)
        self.view, self.path = view, path
        self.setObjectName("inCard")
        self.hide()
        rd = FR.reader()
        self.job = Job(lambda p, c: FP.looks_flat(FP.open_image(path)[0], rd), self._seen)

    def _seen(self, yes, _e) -> None:
        if not yes:
            return self.shut()
        fc = getattr(self.view.window(), "frame_c", None)
        on = fc is not None and fc.on
        IN.dress(self, "graphics", fc.shade("graphics") if on else "", fc.mode if on and fc.mode in ("pen", "touch") else "mouse")
        self.setStyleSheet(self.styleSheet() + f"QFrame#inCard {{ border: 1px solid {T.EDGE_HOVER}; }}")
        h = QHBoxLayout(self)
        h.setContentsMargins(14, 7, 7, 7)
        h.setSpacing(10)
        h.addWidget(IN.text(tr("Parece un cartel con textos."), "", False))
        h.addWidget(IN.button(tr("Convertir en diseño"), self._go, "inMain", tr("Lee los textos para poder cambiarlos. La imagen que has puesto sigue en tu diseño")))
        h.addWidget(IN.button("×", self.shut, "inQuiet", tr("No, gracias")))
        self.adjustSize()
        self.place()
        self.show()
        self.raise_()
        self.view.canvas.installEventFilter(self)
        QTimer.singleShot(25000, self, self.shut)

    def place(self) -> None:
        """Abajo del lienzo: arriba está la barra de lo elegido."""
        c = self.view.canvas
        fc = getattr(self.view.window(), "frame_c", None)
        x, y = (c.width() - self.width()) // 2, c.height() - self.height() - 46
        if fc is not None and fc.on:
            import shell_frame_tasks as FT
            d = next((d for d in FT.decks(fc.shell) if d.view is self.view and getattr(d, "hole", None) is not None), None)
            if d is not None:
                at = c.mapTo(d.host, c.rect().topLeft()) if d.host is not c else c.rect().topLeft()
                x, y = d.hole.center().x() - self.width() // 2 - at.x(), d.hole.bottom() - self.height() - 6 - at.y()
        self.move(x, y)

    def eventFilter(self, _o, e):
        if e.type() == QEvent.Resize:
            self.place()
        return False

    def _go(self) -> None:
        self.shut()
        open_flat(self.view, self.path)

    def shut(self, limit: float = 0.0) -> None:
        self.job.close(limit)
        if self.view._flat_offer is self:
            self.view._flat_offer = None
        self.hide()
        self.deleteLater()


def offer(view, path: str) -> None:
    """Tras soltar una imagen: se mira en un hilo y solo se dice algo si parece un cartel."""
    if not path.lower().endswith(EXT) or FR.reader().why():
        return
    old = getattr(view, "_flat_offer", None)
    if old is not None:
        old.shut()
    view._flat_offer = Offer(view, path)

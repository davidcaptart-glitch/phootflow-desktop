"""«Diario», la tercera pantalla de inicio (D-461, lámina Inicio_tercera B): lo que has hecho, día a día.

A la izquierda, los trabajos por días con buscador (los mismos de «Últimos trabajos», `recent_works`) y sus avisos; a la derecha, el elegido
en grande con «Seguir»; debajo, «Tus atajos» (en Manual) y una fila para empezar algo nuevo. ↑ ↓ mueven, Intro o doble clic abren.

Es una página de `shell_welcome_ui.WelcomeScreen`: lo que se elige sale por su señal `act`. Pone primero la pantalla y las listas llegan después
sin mover nada. Lo que se dice de cada trabajo (`facts`, `tags`) lo lee `diary` en el hilo de `recent_works_ui`.
"""
from __future__ import annotations

import os
import time
from dataclasses import replace
from datetime import date, timedelta

from PySide6.QtCore import QEvent, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLineEdit, QListView, QMenu, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QStackedWidget,
                               QStyle, QStyleOptionViewItem, QVBoxLayout, QWidget)

import brand_icons as BI
import recent_works as RW
import recent_works_ui as RWU
import settings_link as SL
import shell_shortcuts_ui as SSU
import shell_welcome as W
import shell_inside_old as OLD
import theme as T
import sistema

tr = SL.tr
DAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
STARTS = (("event", "Un evento de fotos"), ("edit", "Editar unas fotos"), ("design", "Un diseño gráfico"), ("vector", "Un logo"), ("album", "Un álbum"))
FIRST = (("event", "Un evento de fotos", "Elige la carpeta y PhootFlow separa, edita y prepara la entrega.", "Elegir carpeta…"),
         ("design", "Un diseño", "Cartel, invitación o publicación, desde una plantilla.", "Empezar"),
         ("vector", "Un logo o un dibujo", "Con pluma y pincel, o a partir de una imagen.", "Empezar"))
TAG = {"new": T.ACCENT_HOVER, "warn": T.WARN, "check": T.VIOLET_LIGHT}

QSS = f"""
QFrame#dyList {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 10px; }}
QLabel#dyName {{ color: {T.TEXT_STRONG}; font-size: 15pt; font-weight: 700; }}
QLabel#dyMain {{ color: {T.TEXT_STRONG}; font-size: 10pt; }}
QLabel#dyNew {{ color: {T.ACCENT_HOVER}; font-size: 9.5pt; }}
QLabel#dyWarn {{ color: {T.WARN}; font-size: 9.5pt; }}
QFrame#dyFirst {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 10px; }}
QPushButton#dyBtn {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 7px; color: {T.TEXT_SOFT}; min-height: 32px; padding: 0 14px; }}
QPushButton#dyBtn:hover, QPushButton#dyBtn:focus {{ border-color: {T.ACCENT}; color: {T.lit()}; }}
QPushButton#dyBtn::menu-indicator {{ image: none; }}
"""


def when_text(ts: float, today: date) -> str:
    """Hoy y ayer, la hora; esta semana, el día; antes, la fecha."""
    if ts <= 0:
        return ""
    d = date.fromtimestamp(ts)
    if d >= today - timedelta(days=1):
        return time.strftime("%H:%M", time.localtime(ts))
    if d >= today - timedelta(days=today.weekday()):
        return DAYS[d.weekday()]
    return time.strftime("%d/%m/%Y", time.localtime(ts))


class _Model(RWU.Model):
    """`ctl` = la página: sirve también para los encargos a la IA y sin `recent_works` (la muestra de la entrada)."""

    def sub(self, r):
        locked, note = self.ctl.look(r)
        when = when_text(r.when, date.fromtimestamp(self.now))
        return locked, r.sub + (f" · {when}" if when else "") + (f" · {note}" if note else "")


class _Paint(RWU.Paint):
    """La fila de «Últimos trabajos» con su aviso a la derecha."""

    def paint(self, p, o, i):
        x = i.data(Qt.UserRole)
        if isinstance(x, str):
            super().paint(p, o, i)
            return
        o = QStyleOptionViewItem(o)
        full = QRect(o.rect)
        if o.state & (QStyle.State_Selected | QStyle.State_MouseOver):
            p.save()
            p.setRenderHint(QPainter.Antialiasing)
            on = bool(o.state & QStyle.State_Selected)
            p.setPen(QColor(OLD.tone(o.widget)) if on else Qt.NoPen)
            p.setBrush(QColor(T.SURFACE_3 if on else T.SURFACE_2))
            p.drawRoundedRect(QRectF(full).adjusted(1, 1, -1, -1), 8, 8)
            p.restore()
            o.state &= ~(QStyle.State_Selected | QStyle.State_MouseOver)
        tag = i.model().ctl.tag(x)
        if tag:
            f = QFont(o.font)
            f.setPointSizeF(8)
            m = QFontMetrics(f)
            text = m.elidedText(tag[0], Qt.ElideRight, max(60, full.width() * 2 // 5))
            box = QRectF(0, 0, m.horizontalAdvance(text) + 18, 20)
            box.moveCenter(QRectF(full).center())
            box.moveRight(full.right() - 9.5)
            p.save()
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QColor(T.TEXT_STRONG if tag[1] == "new" and OLD.frame_of(o.widget) is not None else TAG[tag[1]]))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(box, 10, 10)
            p.setFont(f)
            p.drawText(box, Qt.AlignCenter, text)
            p.restore()
            o.rect = QRect(full.x(), full.y(), int(box.x()) - full.x() - 2, full.height())
        super().paint(p, o, i)


class _Foot(QWidget):
    """El pie de la vista previa: alto fijo (al cambiar de trabajo la imagen no salta), y el que pidan sus botones con el dedo."""

    def __init__(self, col):
        super().__init__()
        self.col = col
        self.setFixedHeight(120)

    def event(self, e):
        out = super().event(e)
        if e.type() in (QEvent.LayoutRequest, QEvent.Show):
            h = max(120, self.col.minimumSize().height())
            if h != self.height():
                self.setFixedHeight(h)
        return out


class _Big(QWidget):
    """La vista previa: llena la caja si casi no se corta; si no, entera."""

    def __init__(self):
        super().__init__()
        self.pm: QPixmap | None = None
        self.icon, self.dim, self.env = "", False, ""
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set(self, pm, icon: str, dim: bool, env: str = "") -> None:
        self.pm, self.icon, self.dim, self.env = pm, icon, dim, env
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        box = self.rect()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.SURFACE_2))
        p.drawRoundedRect(box, 10, 10)
        if self.pm is None or self.pm.isNull():
            if self.icon:
                pic = SSU.picture(self.icon, 72, self.dim, self.env)
                p.drawPixmap(box.center().x() - 36, box.center().y() - 36, pic)
            return
        w, h = self.pm.width(), self.pm.height()
        a, b = w / h, box.width() / max(1, box.height())
        if min(a, b) / max(a, b) > 0.55:
            RWU.rounded(p, self.pm, box, 10)
            return
        k = min(box.width() / w, (box.height() - 16) / h)
        r = QRect(0, 0, max(1, int(w * k)), max(1, int(h * k)))
        r.moveCenter(box.center())
        RWU.rounded(p, self.pm, r, 6)


class _Chips(QWidget):
    """Las que quepan enteras; las demás, en «Más…»: nunca ensancha la ventana."""

    def __init__(self, chips: list, more):
        super().__init__()
        self.chips, self.more = chips, more
        for c in (*chips, more):
            c.setParent(self)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumWidth(more.sizeHint().width())
        self._tall()

    def _tall(self) -> None:
        self.setFixedHeight(max(max(c.sizeHint().height(), c.minimumHeight()) for c in (*self.chips, self.more)))

    def event(self, e):                 # con otra letra o con el dedo, los botones crecen: su fila, con ellos
        if e.type() in (QEvent.LayoutRequest, QEvent.Show):
            self._tall()
            self.resizeEvent(None)
        return super().event(e)

    def resizeEvent(self, _e):
        x, room = 0, self.width() - self.more.sizeHint().width() - 8
        for c in self.chips:
            w = c.sizeHint().width()
            fits = x + w <= room
            c.setVisible(fits)
            if fits:
                c.setGeometry(x, 0, w, self.height())
                x += w + 8
            else:
                room = -1
        self.more.setGeometry(x, 0, self.more.sizeHint().width(), self.height())


class DiaryPage(QWidget):
    def __init__(self, scr):
        super().__init__()
        import shell_welcome_ui as WU
        self.scr = scr
        self.cur: W.Recent | None = None
        self.wait = False                                     # el foco pasa a la lista en cuanto llegue
        self.setStyleSheet(QSS)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFocusPolicy(Qt.NoFocus)
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(26, 18, 26, 10)
        v.setSpacing(12)
        v.addWidget(scr._head(tr("Tu diario"), tr("Lo que has hecho, día a día. Muévete con las flechas y pulsa Intro para abrir.")))
        mid = QHBoxLayout()
        mid.setSpacing(18)
        mid.addWidget(self._left(WU), 2)
        right = QVBoxLayout()
        right.setSpacing(12)
        self.side = QStackedWidget()
        self.side.addWidget(QWidget())                        # leyendo: nada que luego cambie de sitio
        self.side.addWidget(self._detail(WU))
        self.side.addWidget(self._first(WU))
        right.addWidget(self.side, 1)
        scr._shortcuts(right, "diary")
        mid.addLayout(right, 3)
        v.addLayout(mid, 1)
        v.addLayout(self._start(WU))
        v.addWidget(scr._footer())
        scroll.setWidget(body)
        outer.addWidget(scroll)
        self.fill()

    # ---- piezas
    def _left(self, WU) -> QFrame:
        box = QFrame()
        box.setObjectName("dyList")
        box.setMinimumWidth(300)
        box.setMaximumWidth(560)
        v = QVBoxLayout(box)
        v.setContentsMargins(10, 10, 10, 8)
        v.setSpacing(6)
        self.find = QLineEdit()
        self.find.setObjectName("rwFind")
        self.find.setStyleSheet(RWU.QSS)
        self.find.setPlaceholderText(tr("Buscar por nombre"))
        self.find.setAccessibleName(tr("Buscar por nombre"))
        self.find.setClearButtonEnabled(True)
        self.find.textChanged.connect(self.fill)
        self.find.returnPressed.connect(self.open)
        self.find.installEventFilter(self)
        v.addWidget(self.find)
        self.note = WU._label("", "wcMuted", True)
        self.note.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.note.setContentsMargins(4, 8, 4, 0)
        v.addWidget(self.note, 1)
        self.list = QListView()
        self.list.setObjectName("rwList")
        self.list.setStyleSheet(RWU.QSS)
        self.list.setMouseTracking(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.list.setAccessibleName(tr("Tu diario"))
        self.list.setMinimumHeight(180)
        self.model = _Model(self)
        self.list.setModel(self.model)
        self.list.setItemDelegate(_Paint(self.list))
        self.list.selectionModel().currentChanged.connect(lambda i, _o: self._pick(i))
        self.list.doubleClicked.connect(lambda _i: self.open())
        self.list.installEventFilter(self)
        v.addWidget(self.list, 1)
        self.more = QPushButton(tr("Ver todos ›"))
        self.more.setObjectName("wcLink")
        self.more.setCursor(Qt.PointingHandCursor)
        self.more.setToolTip(tr("Buscar por nombre y por fecha"))
        self.more.clicked.connect(lambda: self.scr.works is not None and self.scr.works.show_panel(self.more))
        v.addWidget(self.more, 0, Qt.AlignLeft)
        return box

    def _detail(self, WU) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        self.big = _Big()
        v.addWidget(self.big, 1)
        h = QHBoxLayout()
        h.setSpacing(18)
        t = QVBoxLayout()
        t.setSpacing(3)
        self.where = WU._label("", "wcMuted")
        self.name = SSU.Elide("Ág", "dyName")
        self.main = SSU.Elide("Ág", "dyMain")
        self.extra = SSU.Elide("Ág", "wcMuted")
        self.notice = SSU.Elide("Ág", "dyNew")
        for x in (self.where, self.name, self.main, self.extra, self.notice):
            t.addWidget(x)
        t.addStretch(1)
        h.addLayout(t, 1)
        c = QVBoxLayout()
        c.setSpacing(6)
        self.b_go = QPushButton(tr("Seguir"))
        self.b_go.setObjectName("primary")
        self.b_go.setMinimumHeight(34)
        self.b_go.clicked.connect(self.open)
        self.b_else = QPushButton(tr("Abrir en otro sitio ▾"))
        self.b_else.setMenu(QMenu(self.b_else))
        self.b_else.menu().aboutToShow.connect(self._elsewhere)
        self.b_dir = QPushButton(tr("Ver la carpeta"))
        self.b_dir.clicked.connect(self.show_folder)
        for b in (self.b_go, self.b_else, self.b_dir):
            b.setCursor(Qt.PointingHandCursor)
            b.setFixedWidth(180)
            c.addWidget(b)
        for b in (self.b_else, self.b_dir):
            b.setObjectName("dyBtn")
        c.addStretch(1)
        h.addLayout(c)
        foot = _Foot(c)
        foot.setLayout(h)
        h.setContentsMargins(0, 0, 0, 0)
        v.addWidget(foot)
        return w

    def _first(self, WU) -> QWidget:
        """El primer día: por dónde empezar."""
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(12)
        self.first = {}
        for n, (iid, title, text, go) in enumerate(FIRST):
            f = QFrame()
            f.setObjectName("dyFirst")
            f.setFixedHeight(250)
            v = QVBoxLayout(f)
            v.setContentsMargins(18, 18, 18, 18)
            v.setSpacing(8)
            st, why = self.scr._state(W.INTENT[iid])
            v.addWidget(WU._pic(W.INTENT[iid].icon, 40, st == "lock"))
            t = WU._label(tr(title), "dyName", True)
            t.setStyleSheet("font-size: 12pt;")
            v.addWidget(t)
            v.addWidget(WU._label(tr(text), "wcLead", True))
            v.addStretch(1)
            b = QPushButton(("🔒  " if st == "lock" else "") + tr(go))
            b.setObjectName("primary" if n == 0 else "dyBtn")
            b.setMinimumHeight(34)
            b.setToolTip(why)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=iid: self.scr.act.emit("intent", i))
            v.addWidget(b, 0, Qt.AlignLeft)
            self.first[iid] = b
            h.addWidget(f, 1, Qt.AlignTop)
        return w

    def _start(self, WU) -> QHBoxLayout:
        h = QHBoxLayout()
        h.setSpacing(10)
        h.addWidget(WU._label(tr("Empezar algo nuevo"), "wcMuted"))
        self.chips = {}
        for iid, text in STARTS:
            it = W.INTENT[iid]
            st, why = self.scr._state(it)
            b = QPushButton(("🔒 " if st == "lock" else " ") + tr(text))
            b.setIcon(WU.icon_pixmap(it.icon, 16, st == "lock"))
            b.setObjectName("wcChip")
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(why or it.text)
            b.clicked.connect(lambda _=False, i=iid: self.scr.act.emit("intent", i))
            self.chips[iid] = b
        self.b_more = QPushButton(tr("Más…"))
        self.b_more.setObjectName("wcChip")
        self.b_more.setCursor(Qt.PointingHandCursor)
        self.b_more.setToolTip(tr("Todo lo que puedes empezar"))
        self.b_more.clicked.connect(lambda: self.start_menu().exec(self.b_more.mapToGlobal(self.b_more.rect().topLeft())))
        h.addWidget(_Chips(list(self.chips.values()), self.b_more), 1)
        self.scr._open_buttons(h, primary=False)
        return h

    def start_menu(self) -> QMenu:
        """Todas las opciones de siempre y los espacios."""
        import shell_welcome_ui as WU
        m = QMenu(self)
        for it in W.INTENTS:
            st, _why = self.scr._state(it)
            a = m.addAction(WU.icon_pixmap(it.icon, 16, st == "lock"), ("🔒  " if st == "lock" else "") + it.title)
            a.triggered.connect(lambda _=False, i=it.id: self.scr.act.emit("intent", i))
        m.addSeparator()
        m.addAction(tr("Ver todos los espacios…")).triggered.connect(lambda: self.scr.act.emit("spaces", None))
        return m

    # ---- lo que pide la lista
    def look(self, r) -> tuple[bool, str]:
        return self.scr._look(r)

    def pic(self, r):
        return self.scr.works.pic(r) if self.scr.works is not None and r.kind != "order" else None

    def tag(self, r):
        """(texto, clase de `TAG`, frase) de su aviso, o None."""
        if r.kind == "order":
            return tr("Por validar"), "check"
        return self.scr.works.tags.get(r.path) if self.scr.works is not None else None

    # ---- lo que se ve
    def fill(self, *_a) -> None:
        rows = self.scr.recents
        text = self.find.text()
        got = RW.find(rows, text)
        keep = self._key(self.cur) if self.cur is not None else None
        at = self.list.verticalScrollBar().value()
        self.model.fill(got)
        self.list.setVisible(bool(got))
        self.note.setVisible(not got)
        self.more.setVisible(self.scr.works is not None and bool(rows))
        if not got:
            self.note.setText(tr("Ningún trabajo con ese nombre.") if rows else tr("Buscando tus trabajos…") if self.scr.reading else
                              tr("Aún nada: lo que hagas saldrá aquí, día a día."))
            self.cur = None
            self.side.setCurrentIndex(0 if rows or self.scr.reading else 2)
            return
        items = self.model.items
        i = next((n for n, x in enumerate(items) if not isinstance(x, str) and self._key(x) == keep), -1)
        if i < 0:
            i = next((n for n, x in enumerate(items) if not isinstance(x, str) and not x.missing), 1)
        self.list.setCurrentIndex(self.model.index(i))
        self.list.verticalScrollBar().setValue(at)
        if self.wait and self.window().focusWidget() is self.find and not text:       # la lista acaba de llegar y nadie ha empezado a escribir
            self.list.setFocus()
        self.wait = False
        self.refresh()

    @staticmethod
    def _key(r) -> tuple:
        return r.kind, r.path or r.ref

    def _pick(self, i) -> None:
        x = i.data(Qt.UserRole) if i.isValid() else None
        if x is not None and not isinstance(x, str):
            self.cur = x
            self.refresh()

    def refresh(self) -> None:
        """El trabajo elegido, en grande."""
        r = self.cur
        if r is None:
            return
        self.side.setCurrentIndex(1)
        locked, note = self.look(r)
        f = self.scr.works.fact(r) if self.scr.works is not None and r.kind != "order" and not r.missing else {}
        self.big.set(None if locked or r.missing else self._large(r), r.icon, locked or r.missing, BI.env_of_work(r.icon, r.path))
        when = when_text(r.when, date.today())
        if r.when > 0 and date.fromtimestamp(r.when) >= date.today() - timedelta(days=1):
            when = (tr("hoy") if date.fromtimestamp(r.when) >= date.today() else tr("ayer")) + ", " + when
        self.where.setText(r.sub + (f" · {when}" if when else ""))
        self._say(self.name, r.name)
        self._say(self.main, ("🔒  " if locked else "") + note if note else f.get("main", ""), "dyWarn" if note else "dyMain")
        self._say(self.extra, "" if note else f.get("more", ""))
        tag = self.tag(r) if r.kind != "order" and not note else None
        self._say(self.notice, tag[2] if tag else "", "dyWarn" if tag and tag[1] == "warn" else "dyNew")
        self.b_go.setText(tr("Revisar") if r.kind == "order" else tr("Seguir"))
        self.b_go.setEnabled(not r.missing)
        self.b_else.setVisible(r.kind == "session" and not r.missing and not locked)
        self.b_dir.setVisible(bool(r.path) and not r.missing)

    def _large(self, r):
        big = self.scr.works.large(r) if self.scr.works is not None and r.kind != "order" else None
        return big if big is not None else self.pic(r)

    @staticmethod
    def _say(lb, text: str, name: str = "") -> None:
        if name and name != lb.objectName():
            lb.setObjectName(name)
            lb.style().unpolish(lb)
            lb.style().polish(lb)
        lb.setText(text)
        lb.setAccessibleName(text)
        lb.update()

    def pictured(self, path: str) -> None:
        self.list.viewport().update()
        if self.cur is not None and path in ("", self.cur.path):       # «» = los avisos, que son de todos
            self.refresh()

    # ---- qué se hace
    def open(self, *_a) -> None:
        if self.cur is not None and not self.cur.missing:
            self.scr.act.emit("recent", self.cur)

    def _elsewhere(self) -> None:
        m = self.b_else.menu()
        m.clear()
        for env in ("events", "studio", "edits"):
            if self.cur is not None and env != self.cur.target:
                r = replace(self.cur, target=env)
                import shell_welcome_ui as WU
                m.addAction(WU.icon_pixmap(env, 16), W.MODULE_NAMES[env]).triggered.connect(lambda _=False, r=r: self.scr.act.emit("recent", r))

    def show_folder(self) -> None:
        p = os.path.normpath(self.cur.path)
        if not os.path.exists(p):
            QMessageBox.information(self, tr("Ver la carpeta"), tr("No se encuentra: se ha movido o borrado."))
            return
        (sistema.open_path if os.path.isdir(p) else sistema.reveal)(p)

    def focus(self) -> None:
        self.wait = not self.model.items
        (self.list if self.model.items else self.find).setFocus()

    def eventFilter(self, w, e):
        if e.type() == QEvent.KeyPress:
            k = e.key()
            if w is self.find and k in (Qt.Key_Down, Qt.Key_Up) and self.model.items:
                self.list.setFocus()
                self._step(1 if k == Qt.Key_Down else -1)
                return True
            if w is self.list:
                if k in (Qt.Key_Return, Qt.Key_Enter):
                    self.open()
                    return True
                if k in (Qt.Key_Down, Qt.Key_Up) and not e.modifiers() & (Qt.ControlModifier | Qt.AltModifier):
                    self._step(1 if k == Qt.Key_Down else -1)
                    return True
        return super().eventFilter(w, e)

    def _step(self, by: int) -> None:
        """Al trabajo de al lado, saltando los títulos de los días."""
        i = self.list.currentIndex().row() + by
        while 0 <= i < len(self.model.items) and isinstance(self.model.items[i], str):
            i += by
        if 0 <= i < len(self.model.items):
            self.list.setCurrentIndex(self.model.index(i))
        elif by < 0:
            self.list.scrollToTop()

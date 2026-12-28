"""Lo que se abre desde el nombre del trabajo en el marco nuevo (D-500, lámina `final/nombre.png`): lo abierto, los últimos trabajos,
buscar, filtrar por módulo y por fecha, «Seguir en», abrir y nuevo.

Los trabajos, sus miniaturas y cómo se abren son los de siempre: `recent_works` y su `Ctl` (`shell.recent_works`). Aquí solo se enseñan.
Lo usa `shell_frame.Frame` (`open_pop("name")`); con el marco apagado esto no existe y sigue la lista de «Últimos trabajos ▴»."""
from __future__ import annotations

import time
import unicodedata
from datetime import date

from PySide6.QtCore import QDate, QEvent, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import (QButtonGroup, QDateEdit, QFrame, QHBoxLayout, QLabel, QLineEdit, QListView, QPushButton, QScrollArea, QStyle,
                               QStyledItemDelegate, QVBoxLayout, QWidget)

import brand_icons as BI
import recent_works as RW
import recent_works_ui as RWU
import shell_buttons as B
import shell_shortcuts_ui as SSU
import shell_welcome as W
import theme as T
import ui
from settings_link import tr

MONTHS = "ene feb mar abr may jun jul ago sep oct nov dic".split()
DAYS = "lunes martes miércoles jueves viernes sábado domingo".split()
THUMB = QSize(84, 56)
NEW = ("file.new", "file.new_canvas", "file.new_print")        # lo que cada módulo llama «nuevo»


def dims(mode: str) -> dict:
    if mode == "touch":
        return {"find": 54, "chip": 48, "open": 56, "row": 74, "font": 17, "side": 280}
    return {"find": 40, "chip": 36 if mode == "pen" else 32, "open": 46, "row": 68, "font": 15, "side": 262}


def qss(d: dict) -> str:
    text, f = T.ui_css(T.UI_TEXT), d["font"]
    return f"""
QLineEdit#snFind {{ {text} font-size: {f}px; background: {T.SURFACE_3}; border: 1px solid {T.EDGE_HOVER}; border-radius: 9px;
    color: {T.TEXT_STRONG}; padding: 0 10px; min-height: {d['find'] - 2}px; max-height: {d['find'] - 2}px; }}
QLineEdit#snFind:focus {{ border: 2px solid {T.TEXT_STRONG}; padding: 0 9px; min-height: {d['find'] - 4}px; max-height: {d['find'] - 4}px; }}
QPushButton#snChip {{ {text} font-size: {f}px; font-weight: 500; color: {T.TEXT_STRONG}; background: {T.SURFACE_3};
    border: 2px solid transparent; border-radius: 9px; padding: 0 9px; min-height: {d['chip'] - 4}px; max-height: {d['chip'] - 4}px; }}
QPushButton#snChip:hover {{ border-color: {T.EDGE_HOVER}; }}
QPushButton#snChip:checked {{ background: {T.TEXT_STRONG}; color: {B.INK}; font-weight: 600; }}
QPushButton#snChip:focus {{ border-color: {T.TEXT_STRONG}; }}
QPushButton#snChip:checked:focus {{ border-color: {T.ACCENT_HOVER}; }}
QLabel#snSec {{ {T.ui_css(T.UI_TITLE)} font-size: 14px; font-weight: 600; color: {T.TEXT_SOFT}; padding: 5px 0 2px 0; }}
QLabel#snSoft {{ {text} font-size: 13px; color: {T.TEXT_SOFT}; }}
QListView#snList {{ background: transparent; border: 0; outline: 0; }}
QListView#snList QScrollBar:vertical {{ width: {22 if d['row'] > 70 else 8}px; }}
QDateEdit {{ {text} font-size: {f}px; min-height: {d['chip'] - 4}px; }}
"""


def when_short(ts: float, today: date | None = None) -> str:
    """«12:24» hoy y ayer, «lunes» esta semana, «14 nov» y «14 nov 2025» antes: el día ya lo dice su grupo."""
    if ts <= 0:
        return ""
    t, d, h = today or date.today(), date.fromtimestamp(ts), time.localtime(ts)
    if (t - d).days <= 1:
        return f"{h.tm_hour}:{h.tm_min:02d}"
    if (t - d).days <= t.weekday():
        return tr(DAYS[d.weekday()])
    return f"{d.day} {tr(MONTHS[d.month - 1])}" + (f" {d.year}" if d.year != t.year else "")


def _flat(c: str) -> str:
    return "".join(x for x in unicodedata.normalize("NFKD", c.lower()) if not unicodedata.combining(x))[:1] or " "


def marks(name: str, text: str) -> list[tuple[int, int]]:
    """Los trozos [a, b) del nombre que casan con lo buscado, sin tildes ni mayúsculas, sin solaparse."""
    flat, on = "".join(_flat(c) for c in name), [False] * len(name)
    for w in "".join(_flat(c) for c in text).split():
        i = flat.find(w)
        while i >= 0:
            on[i:i + len(w)] = [True] * len(w)
            i = flat.find(w, i + len(w))
    out, a = [], None
    for i, v in enumerate([*on, False]):
        if v and a is None:
            a = i
        elif not v and a is not None:
            out.append((a, i))
            a = None
    return out


class Paint(QStyledItemDelegate):
    """Una fila: miniatura, nombre, el logo y el nombre de su sitio, y cuándo a la derecha."""

    def __init__(self, panel: "NamePanel"):
        super().__init__()                    # sin padre: con él, al cerrar el panel se borraba dos veces y el programa caía
        self.panel = panel

    def logo(self, r, size: int, dim: bool):
        """El de su módulo, en el color del entorno en que se trabajó."""
        if r.icon in BI.MODULES and not dim:
            return BI.pixmap(r.icon, size, env=self.panel.frame.work_env(r.target, r.path))
        return SSU.picture(r.icon, size, dim)

    def sizeHint(self, _o, i):
        return QSize(100, 32 if isinstance(i.data(Qt.UserRole), str) else self.panel.d["row"])

    def paint(self, p, o, i):
        x, m, size = i.data(Qt.UserRole), i.model(), self.panel.d["font"]
        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        if isinstance(x, str):
            p.setFont(T.ui_font(T.UI_TITLE, 14, 600))
            p.setPen(QColor(T.TEXT_SOFT))
            p.drawText(o.rect.adjusted(1, 5, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, tr(x))
            p.restore()
            return
        locked, why = m.ctl.look(x)
        dim = locked or x.missing
        box = QRectF(o.rect).adjusted(1, 1, -7, -1)
        if o.state & (QStyle.State_Selected | QStyle.State_MouseOver):
            on = bool(o.state & QStyle.State_Selected)
            p.setPen(QPen(QColor(T.TEXT_STRONG), 2) if on else Qt.NoPen)
            p.setBrush(QColor(T.SURFACE_3))
            p.drawRoundedRect(box, 9, 9)
        t = QRect(QRect(o.rect.x() + 9, o.rect.y() + (o.rect.height() - THUMB.height()) // 2, 0, 0).topLeft(), THUMB)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.SURFACE_2))
        p.drawRoundedRect(t, 6, 6)
        pm = None if dim else m.ctl.pic(x)
        if pm is not None:
            RWU.rounded(p, pm, t, 6)
        else:
            p.drawPixmap(t.center().x() - 14, t.center().y() - 14, self.logo(x, 30, dim))
        left, mid = t.right() + 13, o.rect.center().y()
        fs = T.ui_font(T.UI_TEXT, 14, 500)
        when = when_short(x.when)
        right = int(box.right()) - 10
        p.setFont(fs)
        p.setPen(QColor(T.TEXT_SOFT))
        p.drawText(QRect(left, o.rect.y(), right - left, o.rect.height()), Qt.AlignRight | Qt.AlignVCenter, when)
        room = right - left - QFontMetricsF(fs).horizontalAdvance(when) - 12
        f = T.ui_font(T.UI_TEXT, size, 600)
        fm = QFontMetricsF(f)
        name = fm.elidedText(x.name, Qt.ElideRight, room)
        base = mid - 6
        p.setFont(f)
        p.setPen(QColor(T.TEXT_SOFT if dim else T.TEXT_STRONG))
        p.drawText(QPointF(left, base), name)
        for a, b in marks(name, self.panel.e_find.text()):                 # lo encontrado, en claro con la letra oscura
            xa = left + fm.horizontalAdvance(name[:a])
            r = QRectF(xa - 1, base - fm.ascent(), fm.horizontalAdvance(name[a:b]) + 2, fm.height())
            p.fillRect(r, QColor(T.TEXT_STRONG))
            p.setPen(QColor(B.INK))
            p.drawText(QPointF(xa, base), name[a:b])
        p.drawPixmap(left, mid + 5, self.logo(x, 17, dim))
        p.setFont(fs)
        p.setPen(QColor(T.WARN if x.missing and not locked else T.TEXT_SOFT))
        note = x.sub + (f" · {why}" if why else "")
        p.drawText(QRectF(left + 24, mid + 3, room - 24, 20), Qt.AlignLeft | Qt.AlignVCenter,
                   QFontMetricsF(fs).elidedText(note, Qt.ElideRight, room - 24))
        p.restore()


def sec(text: str) -> QLabel:
    w = QLabel(text)
    w.setObjectName("snSec")
    return w


class NamePanel(QWidget):
    """`side` = lo de la derecha, que pone el marco (abiertos, seguir en, empezar): al buscar se esconde."""

    def __init__(self, frame, side: QWidget):
        super().__init__()
        self.frame, self.ctl, self.d = frame, frame.shell.recent_works, dims(frame.mode)
        self.period, self.place_ = "all", ""
        self.side = QScrollArea()                              # con el dedo y la pantalla baja no cabe entera: se desplaza
        self.side.setWidgetResizable(True)
        self.side.setFrameShape(QFrame.NoFrame)
        self.side.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.side.setFocusPolicy(Qt.NoFocus)
        self.side.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget#snSide { background: transparent; }")
        side.setObjectName("snSide")
        self.side.setWidget(side)
        self.setStyleSheet(qss(self.d))
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        self.e_find = QLineEdit()
        self.e_find.setObjectName("snFind")
        self.e_find.setPlaceholderText(tr("Buscar por nombre"))
        self.e_find.setAccessibleName(tr("Buscar por nombre"))
        self.e_find.setClearButtonEnabled(True)
        self.e_find.addAction(B.sign("lupa", 18), QLineEdit.LeadingPosition)
        self.e_find.textChanged.connect(self.fill)
        self.e_find.installEventFilter(self)
        v.addWidget(self.e_find)
        self.w_places = QWidget()
        self.f_places = ui.FlowLayout(self.w_places, 6)
        self.g_places = QButtonGroup(self)
        self.places: dict[str, QPushButton] = {}
        v.addWidget(self.w_places)
        w = QWidget()
        f = ui.FlowLayout(w, 6)
        g = QButtonGroup(self)
        self.periods: dict[str, QPushButton] = {}
        for k, name in RW.PERIODS:
            b = self.periods[k] = self._chip(tr("Cualquier día") if k == "all" else tr(name), g)
            b.setChecked(k == "all")
            b.clicked.connect(lambda _=False, k=k: self.set_period(k))
            f.addWidget(b)
        v.addWidget(w)
        self.dates = QWidget()
        h = QHBoxLayout(self.dates)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        now = QDate.currentDate()
        self.d_a, self.d_b = QDateEdit(now.addMonths(-1)), QDateEdit(now)
        for text, e in ((tr("Desde"), self.d_a), (tr("Hasta"), self.d_b)):
            e.setCalendarPopup(True)
            e.setDisplayFormat("dd/MM/yyyy")
            e.setAccessibleName(text)
            e.dateChanged.connect(self.fill)
            h.addWidget(sec(text))
            h.addWidget(e)
        h.addStretch(1)
        self.dates.hide()
        v.addWidget(self.dates)
        line = QFrame()
        line.setObjectName("mcLine")
        line.setFixedHeight(1)
        v.addWidget(line)
        h = QHBoxLayout()
        h.setSpacing(0)
        box = QVBoxLayout()
        box.setSpacing(6)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setMinimumHeight(60)
        box.addWidget(self.note)
        self.list = QListView()
        self.list.setObjectName("snList")
        self.list.setMouseTracking(True)
        self.list.setFocusPolicy(Qt.NoFocus)                    # el foco se queda en Buscar: ↑ ↓ eligen desde ahí
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.list.setCursor(Qt.PointingHandCursor)
        self.list.setAccessibleName(tr("Últimos trabajos"))
        self.model = RWU.Model(self.ctl)
        self.list.setModel(self.model)
        self.paint_ = Paint(self)
        self.list.setItemDelegate(self.paint_)
        self.list.clicked.connect(self.pick)
        box.addWidget(self.list, 1)
        h.addLayout(box, 1)
        self.cut = QFrame()
        self.cut.setObjectName("mcLine")
        self.cut.setFixedWidth(1)
        h.addSpacing(6)
        h.addWidget(self.cut)
        h.addSpacing(15)
        self.side.setFixedWidth(self.d["side"] + 8)
        h.addWidget(self.side)
        v.addLayout(h, 1)
        self.keys = QLabel("↑ ↓  " + tr("elegir") + "      Intro  " + tr("abrir") + "      Esc  " + tr("cerrar"))
        self.keys.setObjectName("snSoft")
        self.keys.setVisible(frame.mode != "touch")
        v.addWidget(self.keys)
        self.ctl.changed.connect(self._again)
        self.ctl.pictured.connect(self._pictured)
        self._again()
        self.ctl.refresh()

    def _chip(self, text: str, group) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("snChip")
        b.setCheckable(True)
        b.setCursor(Qt.PointingHandCursor)
        b.setFocusPolicy(Qt.TabFocus)
        f = T.ui_font(T.UI_TEXT, self.d["font"], 600)            # el ancho del elegido, que va más grueso
        b.setMinimumWidth(int(QFontMetricsF(f).horizontalAdvance(text)) + 26)
        group.addButton(b)
        return b

    # ---- qué se ve
    def _again(self) -> None:
        """Ha llegado la lista: los módulos que tienen algo y las filas, sin perder lo elegido."""
        keys = ["", *RW.places(self.ctl.all)]
        if keys != list(self.places):
            for b in self.places.values():
                self.g_places.removeButton(b)
                self.f_places.removeWidget(b)
                b.hide()
                b.deleteLater()
            self.places = {}
            self.place_ = self.place_ if self.place_ in keys else ""
            for k in keys:
                b = self.places[k] = self._chip(tr("Todos") if not k else tr("Espacios") if k == "spaces" else W.MODULE_NAMES[k], self.g_places)
                if k in BI.MODULES:
                    b.setText(" " + b.text())
                    b.setIcon(BI.qicon(k, 18, env=self.frame.shade(k)))
                    b.setIconSize(QSize(18, 18))
                    b.setMinimumWidth(b.minimumWidth() + 27)
                b.setChecked(k == self.place_)
                b.clicked.connect(lambda _=False, k=k: self.set_place(k))
                self.f_places.addWidget(b)
                b.show()
            self.w_places.updateGeometry()
        self.w_places.setVisible(len(keys) > 2)
        self.fill(keep=True)

    def _pictured(self, _path: str) -> None:
        self.list.viewport().update()

    def set_place(self, k: str) -> None:
        self.place_ = k
        self.places[k].setChecked(True)
        self.fill()

    def set_period(self, k: str) -> None:
        self.period = k
        self.periods[k].setChecked(True)
        self.dates.setVisible(k == "between")
        self.fill()

    def fill(self, *_a, keep: bool = False) -> None:
        cur = self.list.currentIndex().data(Qt.UserRole) if keep else None
        text = self.e_find.text()
        days = RW.span(self.period, a=self.d_a.date().toPython(), b=self.d_b.date().toPython())
        rows = RW.find(self.ctl.all, text, days, self.place_)
        self.model.fill(rows)
        self.list.setVisible(bool(rows))
        self.note.setVisible(not rows)
        if not rows:
            self.note.setText(tr("Buscando tus trabajos…") if not self.ctl.read else
                              tr("Aún no hay trabajos: lo que hagas saldrá aquí.") if not self.ctl.all else
                              tr("Ningún trabajo con ese nombre en esas fechas.") if text.strip() and days else
                              tr("Ningún trabajo con ese nombre.") if text.strip() else tr("Ningún trabajo en esas fechas."))
        wide = not text.strip() and not self.narrow()
        self.side.setVisible(wide)
        self.cut.setVisible(wide)
        self.select(cur if cur in self.model.items else self._first(rows, text))

    def narrow(self) -> bool:
        return self.frame.root.width() < 900

    def _first(self, rows: list, text: str):
        """Lo marcado al abrir: el trabajo anterior al que tienes delante; buscando, el primero."""
        if text.strip():
            return rows[0] if rows else None
        here = (self.frame.b_name.property("mcName") or ("", ""))[0]
        env = self.frame.shell.env
        return next((r for r in rows if not (r.name == here and r.target == env) and not r.missing), rows[0] if rows else None)

    def select(self, r) -> None:
        if r in self.model.items:
            i = self.model.index(self.model.items.index(r))
            self.list.setCurrentIndex(i)
            self.list.scrollTo(i)
            self.e_find.setAccessibleDescription(i.data(Qt.AccessibleTextRole) or "")

    def move_sel(self, d: int) -> None:
        got = [x for x in self.model.items if not isinstance(x, str)]
        if got:
            cur = self.list.currentIndex().data(Qt.UserRole)
            i = got.index(cur) + d if cur in got else 0
            self.select(got[max(0, min(len(got) - 1, i))])
            if i <= 0:
                self.list.scrollToTop()

    # ---- abrir
    def pick(self, i=None) -> None:
        r = (i or self.list.currentIndex()).data(Qt.UserRole)
        if r is not None and not isinstance(r, str):
            ctl = self.ctl
            self.frame.leave(lambda: ctl.open(r))

    def eventFilter(self, w, e):
        if e.type() == QEvent.KeyPress:
            k = e.key()
            if k in (Qt.Key_Down, Qt.Key_Up):
                self.move_sel(1 if k == Qt.Key_Down else -1)
                return True
            if k in (Qt.Key_Return, Qt.Key_Enter):
                self.pick()
                return True
        return super().eventFilter(w, e)

    def escape(self) -> bool:
        """Esc borra lo escrito; si no hay nada, lo cierra el marco."""
        if self.e_find.text():
            self.e_find.clear()
            self.e_find.setFocus()
            return True
        return False

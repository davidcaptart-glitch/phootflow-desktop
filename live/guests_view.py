"""«Invitados» (Qt): la galería a la que entran los invitados con un código (lámina LiveInvitados, D-375). Motor en `guests.py`.

Tres vistas en una página: antes de abrir (y «Ajustes de la galería»), abierta y la bandeja. Reglas:

- Sin servidor lo dice y no deja abrir: nada parece publicado sin estarlo. Lo preparado se guarda en el evento.
- Lo que escribe un invitado se enseña siempre como texto llano (`ui_kit.Plain`).
- `look`, `answer` y `accept` usan la red: van de uno en uno en `self.net`, nunca en el hilo de la ventana.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time

from PySide6.QtCore import (QAbstractListModel, QDate, QModelIndex, QObject, QRect, QRectF, QRunnable, QSize, Qt, QThreadPool, QTime, QTimer,
                            Signal)
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap, QTextCharFormat
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QCalendarWidget, QDialog, QDialogButtonBox, QFrame,
                               QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListView, QMenu, QMessageBox, QPushButton,
                               QSizePolicy, QStyle, QStyledItemDelegate, QTimeEdit, QToolButton, QVBoxLayout, QWidget)

import icons as I
import theme as T
from assistant_ui import AVOID
from settings_link import tr
from ui import FlowLayout
from workspaces import view_kit as VK

from . import guests as G
from . import store as ST
from .now_view import _Load, _Loaded
from .ui_kit import CHIP, LIVE, Dot, Figure, Note, Option, Plain, QrView, Switch, ago, count, font, qr_image

MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
WHY = {"yo": "Salgo yo", "menor": "Es un menor", "otro": "Otro motivo"}
STATES = {"queue": "en cola", "pick": "sin elegir", "off": "quitada", "wall": "quitada", "gone": "la pidieron quitar", "blocked": "no sale",
          "up": "subiendo", "stuck": "quitándose", "failed": "no se puede"}
ERRORS = {"keys": "Falta la clave de esta galería en el equipo. Se guardó con otro usuario de Windows o en otro PC.",
          "clave": "El servidor no reconoce la clave de esta galería.", "off": "La galería de invitados está sin encender en este equipo.",
          "photo": "Lo que ha llegado no es una foto que se pueda abrir.", "not_found": "Ya no está: se ha resuelto en otro sitio."}
SHOWN = 4                                                   # fotos de invitados a la vista


def day(ts: float, year: bool = False) -> str:
    d = dt.datetime.fromtimestamp(ts)
    return f"{d.day} de {MONTHS[d.month - 1]}" + (f" de {d.year}" if year else "")


def error_text(code: str) -> str:
    return tr(ERRORS[code]) if code in ERRORS else tr("El servidor ha contestado con un error ({c}).").format(c=code)


def sorted_moments(rows: list[dict]) -> list[dict]:
    """En orden de fiesta: el día empieza a las 6, así que el baile de las 00:30 va detrás de la cena. Los que no tienen hora, al final."""
    def key(m):
        try:
            h, n = (m.get("from") or "").split(":")
            return ((int(h) - 6) % 24) * 60 + int(n)
        except ValueError:
            return 1 << 20
    return sorted(rows, key=key)


def _about_path(cfg: str) -> str:
    return os.path.join(cfg, "directo", "invitados", "estudio.json")


def about(cfg: str) -> dict:
    """Tu estudio y tu contacto, de la última galería."""
    try:
        with open(_about_path(cfg), encoding="utf-8") as f:
            d = json.load(f)
        return {k: str(d.get(k) or "") for k in ("studio", "contact")}
    except (OSError, ValueError, AttributeError):
        return {"studio": "", "contact": ""}


def save_about(cfg: str, **kw) -> None:
    try:
        os.makedirs(os.path.dirname(_about_path(cfg)), exist_ok=True)
        ST.write_atomic(_about_path(cfg), json.dumps(dict(about(cfg), **kw), ensure_ascii=False).encode("utf-8"))
    except OSError:
        pass


def print_cards(printer, link: str, title: str, studio: str) -> None:
    """Cuatro tarjetas por hoja, con líneas de corte. Vale para una impresora o un PDF."""
    p = QPainter(printer)
    r = QRectF(p.viewport())
    p.setPen(QPen(QColor("#999999"), max(1, r.width() / 2000), Qt.DashLine))
    p.drawLine(int(r.center().x()), int(r.top()), int(r.center().x()), int(r.bottom()))
    p.drawLine(int(r.left()), int(r.center().y()), int(r.right()), int(r.center().y()))
    im = qr_image(link)
    w, h = r.width() / 2, r.height() / 2
    for i in range(4):
        b = QRectF(r.x() + (i % 2) * w, r.y() + (i // 2) * h, w, h).adjusted(w * .07, h * .05, -w * .07, -h * .05)
        p.setPen(QColor("#000000"))
        f = p.font()
        f.setPixelSize(max(8, int(h * .055)))
        f.setBold(True)
        while p.fontMetrics().horizontalAdvance(title) > b.width() and f.pixelSize() > h * .03:
            f.setPixelSize(int(f.pixelSize() * .92))
            p.setFont(f)
        p.setFont(f)
        p.drawText(QRectF(b.x(), b.y(), b.width(), h * .16), Qt.AlignCenter | Qt.TextWordWrap, title)
        side = min(b.width(), h * .56)
        side = max(1, int(side / im.width())) * im.width()
        p.drawImage(QRectF(b.center().x() - side / 2, b.y() + h * .17, side, side), im)
        f.setBold(False)
        f.setPixelSize(max(8, int(h * .036)))
        p.setFont(f)
        p.drawText(QRectF(b.x(), b.y() + h * .17 + side, b.width(), h * .1), Qt.AlignCenter | Qt.TextWordWrap,
                   tr("Enfoca el código con el móvil y mira las fotos"))
        p.setPen(QColor("#555555"))
        p.drawText(QRectF(b.x(), b.bottom() - h * .06, b.width(), h * .06), Qt.AlignCenter, studio)
    p.end()


class _Said(QObject):
    done = Signal(object, object, str)


class _Job(QRunnable):
    def __init__(self, token, fn, to: _Said):
        super().__init__()
        self.token, self.fn, self.to = token, fn, to

    def run(self):
        got, why = None, ""
        try:
            got = self.fn()
        except G.Offline:
            why = "offline"
        except G.GuestError as e:
            why = e.code
        except Exception as e:                              # el disco, LIBRARY…: se dice, no se cae
            why = type(e).__name__
        try:
            self.to.done.emit(self.token, got, why)
        except RuntimeError:                                # la ventana ya se ha cerrado
            pass


ROW = Qt.UserRole


class PhotoModel(QAbstractListModel):
    def __init__(self):
        super().__init__()
        self.rows: list[dict] = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def data(self, i, role=Qt.DisplayRole):
        r = self.rows[i.row()]
        if role == ROW:
            return r
        if role in (Qt.ToolTipRole, Qt.AccessibleTextRole):
            name = (tr("De «{n}»").format(n=r["name"]) if r["name"] else tr("De un invitado")) if r["guest"] else r["name"]
            return name + (" · " + tr(STATES[r["state"]]) if r["state"] in STATES else "")
        return None

    def set_rows(self, rows: list[dict]) -> bool:
        """True si ha tenido que rehacer la lista (se pierde lo elegido)."""
        if [r["key"] for r in rows] == [r["key"] for r in self.rows]:
            changed = [i for i, (a, b) in enumerate(zip(self.rows, rows)) if a != b]
            self.rows = rows
            for i in changed:
                self.dataChanged.emit(self.index(i), self.index(i))
            return False
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()
        return True


class PhotoDelegate(QStyledItemDelegate):
    def __init__(self, page):
        super().__init__(page)
        self.page = page

    def sizeHint(self, _o, _i):
        return self.page.cell

    def paint(self, p, opt, i):
        r = i.data(ROW)
        box = QRectF(opt.rect).adjusted(4, 4, -4, -4)
        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.SURFACE_3))
        p.drawRoundedRect(box, 8, 8)
        pm = self.page.thumb(r)
        if pm is not None and not pm.isNull():
            s = pm.size().scaled(box.size().toSize(), Qt.KeepAspectRatio)
            at = QRect(0, 0, s.width(), s.height())
            at.moveCenter(box.center().toPoint())
            p.drawPixmap(at, pm)
        text = STATES.get(r["state"], "")
        if text:
            c = QColor(T.INK)
            c.setAlphaF(.62)
            p.setBrush(c)
            p.drawRoundedRect(box, 8, 8)
            p.setPen(QColor(T.WHITE))
            p.setFont(font(self.page, 12, True))
            p.drawText(box, Qt.AlignCenter | Qt.TextWordWrap, tr(text))
        if opt.state & QStyle.State_Selected:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(LIVE), 3))
            p.drawRoundedRect(box.adjusted(1.5, 1.5, -1.5, -1.5), 8, 8)
            p.setBrush(QColor(LIVE))
            p.setPen(Qt.NoPen)
            d = QRectF(box.right() - 28, box.top() + 6, 22, 22)
            p.drawEllipse(d)
            p.drawPixmap(d.toRect().adjusted(4, 4, -4, -4), I.pixmap("check", 14, T.WHITE))
        p.restore()


class NamesDialog(QDialog):
    """Los momentos (con su hora) o las mesas y grupos: cambiar el nombre, añadir y quitar."""

    def __init__(self, parent, title: str, rows: list[dict], timed: bool):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(430)
        self.timed, self.rows = timed, []
        v = QVBoxLayout(self)
        v.addWidget(VK.note(tr("Cada foto va al último momento que ya había empezado. Los de después de medianoche van al final.") if timed else
                            tr("«Mesa 4», «Familia», «Amigos del cole»… Luego se eligen las fotos y se ponen en su grupo."), "muted"))
        self.box = QVBoxLayout()
        v.addLayout(self.box)
        b = VK.button(tr("Añadir otro"), "ghost", "plus")
        b.setMinimumHeight(40)
        b.setAutoDefault(False)
        b.clicked.connect(lambda: self.add({}, True))
        v.addWidget(b, 0, Qt.AlignLeft)
        v.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(tr("Guardar"))
        bb.button(QDialogButtonBox.Cancel).setText(tr("Cancelar"))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        for r in rows:
            self.add(r)
        self.add({}, True)

    def add(self, r: dict, focus: bool = False) -> None:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        name = QLineEdit(r.get("name", ""))
        name.setMaxLength(60)
        name.setMinimumHeight(40)
        name.setPlaceholderText(tr("Ceremonia") if self.timed else tr("Mesa 1"))
        name.setAccessibleName(tr("Nombre"))
        h.addWidget(name, 1)
        at = None
        if self.timed:
            at = QTimeEdit(QTime.fromString(r.get("from") or "", "HH:mm") if r.get("from") else QTime.currentTime())
            at.setDisplayFormat("HH:mm")
            at.setMinimumHeight(40)
            at.setAccessibleName(tr("Desde qué hora"))
            h.addWidget(QLabel(tr("desde las")))
            h.addWidget(at)
        x = VK.button("", "flat", "x", tr("Quitar"))
        x.setAccessibleName(tr("Quitar"))
        x.setAutoDefault(False)
        x.setFixedSize(40, 40)
        h.addWidget(x)
        row = (w, name, at, r.get("id", ""))
        x.clicked.connect(lambda: (self.rows.remove(row), w.hide(), w.deleteLater()))
        self.rows.append(row)
        self.box.addWidget(w)
        if focus:
            name.setFocus()

    def value(self) -> list[dict]:
        out = [{"name": n.text().strip(), **({"id": i} if i else {}), **({"from": at.time().toString("HH:mm")} if at else {})}
               for _w, n, at, i in self.rows if n.text().strip()]
        return sorted_moments(out) if self.timed else out


class Bits:
    """Piezas y diálogos de las páginas de invitados (servidor, nube y wifi)."""

    @staticmethod
    def _columns(*cards) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(14)
        for c, stretch, wide in cards:
            c.lay.setContentsMargins(14, 14, 14, 14)
            c.setMinimumWidth(wide)
            if not stretch:
                c.setFixedWidth(wide)
            h.addWidget(c, stretch)
        return w

    @staticmethod
    def _head(card, text: str) -> QLabel:
        lab = QLabel(text.upper())
        lab.setObjectName("cardTitle")
        return card.add(lab)

    def _chips(self, card, items, fn) -> dict:
        w = QWidget()
        f = FlowLayout(w)
        out, group = {}, QButtonGroup(self)
        for k, text in items:
            b = self._chip(text)
            b.clicked.connect(lambda _=False, k=k: fn(k))
            group.addButton(b)
            f.addWidget(b)
            out[k] = b
        card.add(w)
        return out

    @staticmethod
    def _chip(text: str) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("chip")
        b.setCheckable(True)
        b.setStyleSheet(CHIP)
        b.setCursor(Qt.PointingHandCursor)
        return b

    def _button(self, text: str, kind: str = "ghost", icon: str | None = None, fn=None, h: int = 40, tip: str = "") -> QPushButton:
        b = VK.button(text, kind, icon, tip)
        b.setMinimumHeight(h)
        if fn:
            b.clicked.connect(lambda _=False: fn())
        return b

    def _toggle(self, card, title: str, text: str, on: bool) -> Switch:
        h = QHBoxLayout()
        v = QVBoxLayout()
        v.setSpacing(1)
        t = QLabel(title)
        t.setWordWrap(True)
        v.addWidget(t)
        if text:
            v.addWidget(VK.note(text, "muted"))
        h.addLayout(v, 1)
        sw = Switch(on, title)
        h.addWidget(sw)
        card.add(h)
        return sw

    # ------------------------------------------------------------------ diálogos (sustituibles en pruebas)
    def _ask(self, title: str, text: str, yes: str, no: str = "") -> bool:
        b = QMessageBox(QMessageBox.Question, title, text, parent=self)
        ok = b.addButton(yes, QMessageBox.AcceptRole)
        b.setDefaultButton(b.addButton(no or tr("Cancelar"), QMessageBox.RejectRole))
        b.exec()
        return b.clickedButton() is ok

    def _ask_text(self, title: str, label: str) -> str:
        text, ok = QInputDialog.getText(self, title, label)
        return text if ok else ""

    def _ask_date(self, at: float) -> float | None:
        d = QDialog(self)
        d.setWindowTitle(tr("¿Hasta qué día?"))
        v = QVBoxLayout(d)
        cal = QCalendarWidget()
        cal.setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
        cal.setMinimumSize(400, 310)
        cal.setStyleSheet("QAbstractItemView, QAbstractItemView::item { padding: 0; }")     # el relleno de las tablas no dejaba sitio a los días
        weekend = QTextCharFormat()
        weekend.setForeground(QColor(T.DANGER))                 # el rojo de Qt no se lee de noche
        for day in (Qt.Saturday, Qt.Sunday):
            cal.setWeekdayTextFormat(day, weekend)
        for name, sign, tip in (("prevmonth", "‹", tr("Mes anterior")), ("nextmonth", "›", tr("Mes siguiente"))):
            b = cal.findChild(QToolButton, "qt_calendar_" + name)      # las flechas de Qt son negras: de noche no se ven
            if b is not None:
                b.setToolButtonStyle(Qt.ToolButtonTextOnly)
                b.setText(sign)
                b.setToolTip(tip)
                b.setStyleSheet(f"color: {T.TEXT_STRONG}; font-size: 20px; font-weight: 700;")
        cal.setMinimumDate(QDate.currentDate().addDays(1))
        cal.setMaximumDate(QDate.currentDate().addDays(365))
        cal.setSelectedDate(dt.date.fromtimestamp(at))
        v.addWidget(cal)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(tr("Elegir"))
        bb.button(QDialogButtonBox.Cancel).setText(tr("Cancelar"))
        bb.accepted.connect(d.accept)
        bb.rejected.connect(d.reject)
        v.addWidget(bb)
        got = self._exec(d) == QDialog.Accepted
        q = cal.selectedDate()
        d.deleteLater()
        return dt.datetime(q.year(), q.month(), q.day(), 23, 59).timestamp() if got else None

    def _warn(self, text: str) -> None:
        QMessageBox.warning(self, "PhootFlow", text)

    def _exec(self, dlg) -> int:
        return dlg.exec()


class GuestsPage(Bits, VK.Page):
    show_photo = Signal(str)                                # «Ver»: abrirla en Revisar
    changed = Signal()                                      # el enlace o lo que espera: la sala y la navegación lo enseñan
    wall_qr = Signal(bool)

    def __init__(self, cfg: str):
        super().__init__(tr("Galería para los invitados"), "")
        self.cfg, self.s, self.g, self.name = cfg, None, None, ""
        self.view, self.filter, self.at = "", "", 0         # setup | open | inbox
        self.days: int | None = G.DAYS                      # None = la fecha no se toca
        self.marks_pm: dict = {}
        self.cell = QSize(170, 118)
        self._thumbs: dict[tuple, QPixmap | None] = {}
        self._looks: dict[str, QPixmap | None] = {}
        self._busy: set[str] = set()
        self._filling = self._was_open = False
        self._sig: dict[str, object] = {}
        self._was = (-1, None)
        self.on_wall = lambda: False
        self.loaded = _Loaded()
        self.loaded.done.connect(self._thumb_ready)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.said_ = _Said()
        self.said_.done.connect(self._net_done)
        self.net = QThreadPool(self)
        self.net.setMaxThreadCount(1)
        self.status = Dot("")
        self.head_row.addWidget(self.status, 0, Qt.AlignVCenter)
        self.b_side = self.ghost("")
        self.b_side.setMinimumHeight(40)
        self.b_side.clicked.connect(self._side)
        self.alerts = QVBoxLayout()
        self.alerts.setSpacing(8)
        self.add(self.alerts)
        self.w = {"setup": self._setup(), "open": self._open(), "inbox": self._inbox()}
        for w in self.w.values():
            self.add(w, 1)
        self.fill()
        self.timer = QTimer(self, interval=5000, timeout=self.refresh)
        self._go("setup")

    # ------------------------------------------------------------------ construcción
    def _setup(self) -> QWidget:
        a, b, c = VK.Card(tr("El evento")), VK.Card(tr("Qué fotos ven")), VK.Card(tr("Marca de agua"))
        self.f: dict[str, QLineEdit] = {}

        def field(k, title):
            v = QVBoxLayout()
            v.setSpacing(3)
            lab = QLabel(title)
            lab.setObjectName("muted")
            e = self.f[k] = QLineEdit()
            e.setMaxLength(120)
            e.setMinimumHeight(36)
            e.setAccessibleName(title)
            e.textChanged.connect(self._typed)
            e.editingFinished.connect(self._save_draft)
            lab.setBuddy(e)
            v.addWidget(lab)
            v.addWidget(e)
            return v
        a.add(field("title", tr("Título")))
        h = QHBoxLayout()
        h.addLayout(field("date", tr("Fecha")), 13)
        h.addLayout(field("place", tr("Lugar")), 10)
        a.add(h)
        a.add(field("studio", tr("Tu estudio")))
        a.add(field("contact", tr("Contacto para los invitados")))
        self._head(a, tr("Cuánto tiempo"))
        self.c_days = self._chips(a, ((7, tr("7 días")), (30, tr("30 días")), (0, tr("Otra fecha…"))), self._pick_days)
        self.ends = VK.note("", "muted")
        a.add(self.ends)
        a.lay.addStretch(1)

        group = QButtonGroup(self)
        self.o_which = {}
        for k, title, text in ((G.KEPT, tr("Las que conservo"), tr("Salen solas en cuanto las conservas.")), (G.FAV, tr("Solo mis favoritas"), ""),
                               (G.HAND, tr("Las que elija una a una"), "")):
            o = self.o_which[k] = Option(title, text)
            group.addButton(o)
            o.clicked.connect(self._save_draft)
            b.add(o)
        b.add(Note("ok", tr("Nunca sale lo que no has mirado"), tr("Ni lo descartado, ni quien ha dicho que no.")))
        self._head(b, tr("Qué pueden hacer"))
        self.sw_down = self._toggle(b, tr("Descargar"), tr("copia reducida, nunca el original"), True)
        self.sw_up = self._toggle(b, tr("Enviarte sus fotos"), tr("las revisas tú antes de que se vean"), False)
        for sw in (self.sw_down, self.sw_up):
            sw.clicked.connect(self._save_draft)
        b.lay.addStretch(1)

        self.sample = QLabel()
        self.sample.setAlignment(Qt.AlignCenter)
        self.sample.setFixedHeight(150)
        self.sample.setAccessibleName(tr("Cómo queda la marca de agua"))
        c.add(self.sample)
        self.c_mark = self._chips(c, ((G.CLEAN, tr("Sin marca")), (G.CORNER, tr("Esquina")), (G.TILED, tr("Repetida"))),
                                  lambda _k: (self._sample(), self._save_draft()))
        self.before = self._head(c, tr("Antes de abrir"))
        self.legal = Note("warn", tr("Texto de privacidad sin revisar"), tr("Es un borrador. Que lo vea un abogado antes de usarlo con invitados."))
        c.add(self.legal)
        self.off = Note("no", tr("Aún no se puede abrir"), tr(
            "Falta encender el servidor de PhootFlow. Lo que prepares aquí se queda guardado; no se publica nada."))
        c.add(self.off)
        c.lay.addStretch(1)
        self.missing = VK.note("", "warn")
        c.add(self.missing)
        self.b_open = self._button(tr("Abrir la galería"), "primary", fn=self.open_gallery, h=44)
        c.add(self.b_open)
        self.b_text = VK.note("", "faint")
        c.add(self.b_text)
        return self._columns((a, 11, 250), (b, 13, 260), (c, 10, 250))

    def _open(self) -> QWidget:
        a, b, c = VK.Card(), VK.Card(), VK.Card(tr("Mesas y grupos"))
        self.qr = QrView(206)
        a.lay.addWidget(self.qr, 0, Qt.AlignHCenter)
        self.qr_text = VK.note(tr("Este código abre la galería"), "muted")
        self.qr_text.setAlignment(Qt.AlignCenter)
        a.add(self.qr_text)
        self.b_print = self._button(tr("Imprimir para las mesas…"), "primary", fn=self.print_codes)
        self.b_wall = self._button(tr("Poner en la pantalla del evento"), fn=self._toggle_wall)
        self.b_copy = self._button(tr("Copiar el enlace"), fn=self.copy_link)
        for x in (self.b_print, self.b_wall, self.b_copy):
            a.add(x)
        a.lay.addStretch(1)
        self.b_link = self._button(tr("Cambiar el enlace…"), fn=self.new_link)
        a.add(self.b_link)
        a.add(VK.note(tr("Si se lo ha pasado quien no debía. El de antes deja de valer, y hay que imprimir otra vez."), "faint"))

        h = QHBoxLayout()
        self.n_out, self.n_wait, self.n_time = Figure(tr("publicadas"), T.OK), Figure(tr("en cola")), Figure(tr("desde la primera"))
        for x in (self.n_out, self.n_wait, self.n_time):
            h.addWidget(x, 1)
        b.add(h)
        self.chips_w = QWidget()
        self.chips_f = FlowLayout(self.chips_w)
        b.add(self.chips_w)
        self.model = PhotoModel()
        self.list = QListView()
        self.list.setModel(self.model)
        self.list.setItemDelegate(PhotoDelegate(self))
        self.list.setViewMode(QListView.IconMode)
        self.list.setMovement(QListView.Static)
        self.list.setResizeMode(QListView.Adjust)
        self.list.setUniformItemSizes(True)
        self.list.setSelectionMode(QAbstractItemView.MultiSelection)
        self.list.setFrameShape(QFrame.NoFrame)
        self.list.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)   # el ancho útil no baila
        self.list.setMinimumHeight(250)
        self.list.setProperty(AVOID, True)
        self.list.setAccessibleName(tr("Fotos de la galería"))
        self.list.setStyleSheet("QListView { background: transparent; border: none; }")
        self.list.selectionModel().selectionChanged.connect(lambda *_: self._picked())
        b.add(self.list, 1)
        self.empty = VK.note("", "empty")
        b.add(self.empty)
        h = QHBoxLayout()
        self.b_off = self._button("", fn=self._off)
        self.b_group = self._button(tr("Poner en una mesa…"), fn=self._group_menu)
        self.sel = VK.note("", "muted")
        self.sel.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        h.addWidget(self.b_off)
        h.addWidget(self.b_group)
        h.addWidget(self.sel, 1)
        b.add(h)

        self.groups = QVBoxLayout()
        self.groups.setSpacing(0)
        c.add(self.groups)
        c.add(self._button(tr("+ Grupo"), fn=lambda: self.edit_names("groups"), h=36))
        self._head(c, tr("Bandeja"))
        self.tray = Note("plain", "")
        c.add(self.tray)
        self.b_tray = self._button(tr("Abrir la bandeja"), fn=lambda: self._go("inbox"))
        c.add(self.b_tray)
        self._head(c, tr("Se cierra"))
        self.until = QLabel()
        self.until.setWordWrap(True)
        c.add(self.until)
        self.b_more = self._button(tr("Alargar 30 días"), fn=self.extend, h=36)
        c.add(self.b_more)
        c.lay.addStretch(1)
        self.b_close = self._button(tr("Cerrar ya…"), fn=self.close_gallery)
        self.b_close.setStyleSheet(f"QPushButton {{ color: {T.DANGER}; border: 1px solid {T.DANGER}; }}")
        c.add(self.b_close)
        return self._columns((a, 0, 240), (b, 1, 300), (c, 0, 226))

    def _inbox(self) -> QWidget:
        a, b = VK.Card(), VK.Card()
        self.ask_head = self._head(a, "")
        self.ask_photo = QLabel()
        self.ask_photo.setAlignment(Qt.AlignCenter)
        self.ask_photo.setMinimumHeight(150)
        self.ask_photo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.ask_photo.setAccessibleName(tr("La foto que piden quitar"))
        a.add(self.ask_photo, 1)
        self.ask_info, self.ask_note, self.ask_contact = Plain("", "muted"), Plain(), Plain("", "muted")
        self.ask_contact.setTextInteractionFlags(Qt.TextSelectableByMouse)
        for x in (self.ask_info, self.ask_note, self.ask_contact):
            a.add(x)
        self.ask_rule = VK.note(tr("Si la quitas, desaparece de la galería y queda marcada para no compartirla en otro sitio. Tu original no se borra."),
                                "muted")
        a.add(self.ask_rule)
        self.ask_said = VK.note("", "warn")
        a.add(self.ask_said)
        h = QHBoxLayout()
        self.b_yes = self._button(tr("Quitar de la galería"), "primary", fn=lambda: self.answer(True), h=44)
        self.b_no = self._button(tr("Dejarla"), fn=lambda: self.answer(False), h=44)
        self.b_next = self._button(tr("Siguiente ›"), "flat", fn=self._next, h=44)
        for x in (self.b_yes, self.b_no):
            h.addWidget(x, 1)
        h.addWidget(self.b_next)
        a.add(h)
        self.up_head = self._head(b, "")
        self.ups = QGridLayout()
        self.ups.setSpacing(12)
        b.add(self.ups)
        self.up_more = VK.note("", "muted")
        b.add(self.up_more)
        b.add(Note("ok", tr("Nadie las ve hasta que aceptas"), tr("Si dices que no, se borra la copia que te llegó.")))
        b.add(VK.note(tr("Las que aceptes se guardan aparte, en la carpeta «Invitados», y salen en la galería como una más, sin tu marca de agua."), "muted"))
        b.lay.addStretch(1)
        self.sw_more = self._toggle(b, tr("Seguir aceptando fotos de invitados"), "", False)
        self.sw_more.clicked.connect(lambda: self.g and self.g.configure(upload=self.sw_more.isChecked()))
        return self._columns((a, 10, 320), (b, 12, 340))

    # ------------------------------------------------------------------ evento
    def bind(self, session, guests=None, name: str = "") -> None:
        if self.s is not None:
            self._save_draft()
        self.pool.clear()
        self.net.clear()
        self.s, self.g, self.name = session, guests, name
        self._thumbs.clear()
        self._looks.clear()
        self._busy.clear()
        self._sig.clear()
        self.filter, self.at, self._was, self._was_open = "", 0, (-1, None), False
        self.model.set_rows([])
        self.timer.start() if session else self.timer.stop()
        if session is None:
            return
        st = guests.state()
        self._fill_setup()
        self._go("open" if st["open"] else "setup")

    def waiting(self) -> bool:
        """Queda alguna petición a medias (la ventana espera antes de soltar el evento)."""
        return self.net.activeThreadCount() > 0

    def badge(self) -> int:
        st = self.g.state() if self.g else {}
        return st.get("requests", 0) + st.get("uploads", 0) if st.get("open") else 0

    def _go(self, view: str) -> None:
        self.view = view
        for k, w in self.w.items():
            w.setVisible(k == view)
        if view == "setup" and self.g is not None:
            self._fill_setup()
        self.verticalScrollBar().setValue(0)
        self.refresh()
        QTimer.singleShot(0, self, self._cells)

    def _side(self) -> None:
        if self.view == "open":
            self._go("setup")
        else:
            self._go("open")

    def refresh(self) -> None:
        if self.g is None:
            return
        now = (self.badge(), "" if self.g.state().get("closing") else self.g.link())
        if now != self._was:
            self._was = now
            self.changed.emit()
        if not self.isVisible():                                # con cada foto que llega: lo demás, al mirarla
            return
        st = self.g.state()
        if self._was_open and not st["open"]:                   # se acaba de cerrar, aquí o porque caducó
            self._was_open = False
            return self._go("setup")
        self._was_open = st["open"]
        if self.view == "inbox":
            self.set_title(tr("Bandeja"), tr("Lo que piden los invitados. Decides tú, una a una."))
        else:
            self.set_title(tr("Galería para los invitados"), tr("Lo que conservas va saliendo solo.") if self.view == "open" and st["which"] == G.KEPT else
                           tr("Escanean un código y ven las fotos en su móvil. Sin instalar nada."))
        self.b_side.setVisible(st["open"])
        self.b_side.setText(tr("Ajustes de la galería") if self.view == "open" else tr("‹ Volver a la galería"))
        self.status.setVisible(self.view != "inbox")
        self.status.say(*((tr("Cerrando…"), T.MUTED) if st.get("closing") else (tr("Abierta"), T.OK) if st["open"] and st["created"] else
                          (tr("Esperando conexión"), T.CROSS_WARN) if st["open"] else (tr("Cerrada"), T.MUTED) if st["closed"] else (tr("Apagada"), T.MUTED)))
        self._alerts(st)
        getattr(self, "_show_" + self.view)(st)

    # ------------------------------------------------------------------ avisos, solo el que toca
    def _alerts(self, st: dict) -> None:
        rows, bad = [], []
        if st["open"]:
            if st["closing"]:
                n = st["published"]
                rows.append(("plain", tr("Cerrando…"), (tr("Se borran las {n} copias. ").format(n=n) if n else "") + (
                    tr("Sin conexión: se hará al volver, aunque cierres PhootFlow y lo abras otro día.") if st["offline"] else tr("Tarda un momento.")), ()))
            elif st["expired"]:
                rows.append(("warn", tr("El plazo ha terminado"), tr("Los invitados ya no la ven y el servidor borra las copias."), ()))
            else:
                if st["offline"]:
                    n = st["waiting"]
                    rows.append(("warn", tr("Sin conexión"), (tr("Hay {q} en cola. ").format(q=count(n, "foto", "fotos")) if n else "") +
                                 tr("Todo sale solo cuando vuelva; no pierdes nada. Los invitados siguen viendo las que ya estaban."), ()))
                elif st["error"]:
                    rows.append(("no", tr("La galería no avanza"), error_text(st["error"]), ()))
                if st["ends_soon"]:
                    left = G.days_left(st["until"])
                    rows.append(("warn", tr("Se borra hoy") if not left else tr("Se borra mañana") if left == 1 else tr("Se borra en {n} días").format(n=left),
                                 tr("La galería se cierra el {d}. Tus fotos no se tocan.").format(d=day(st["until"])),
                                 ((tr("Alargar 30 días"), self.extend), (tr("Dejar que se borre"), self._let_go))))
                if st["unread"]:
                    rows.append(("no", tr("No sale nada nuevo"), tr("No se ha podido comprobar quién ha dicho que no: {e}").format(e=" ".join(st["unread"])), ()))
            if self.view == "open":
                bad = [(r["key"], r["guest"] and tr("De un invitado") or r["name"], r["why"] if r["state"] == "blocked" else
                        tr("La pidió quitar un invitado.") if r["state"] == "gone" else tr("La has quitado tú de la pantalla del evento."), r["guest"])
                       for r in self.g.listing() if r["state"] in ("blocked", "wall", "gone")]
        elif st["closed"]:
            rows.append(("ok", tr("Cerrada"), tr("Ya no queda ninguna copia en internet. Lo que alguien se descargó sigue siendo suyo. Abajo puedes abrir "
                                                 "una nueva, con otro código."), ()))
        sig = ([r[:3] for r in rows], bad)
        if sig == self._sig.get("alerts"):                      # rehacerlos quitaría el botón que se está pulsando
            return
        self._sig["alerts"] = sig
        VK.clear_layout(self.alerts)
        for kind, title, text, acts in rows:
            self.alerts.addWidget(Note(kind, title, text, *[self._button(t, "primary" if i == 0 else "ghost", fn=fn, h=36)
                                                            for i, (t, fn) in enumerate(acts)]))
        if bad:
            c = VK.Card()
            c.lay.setContentsMargins(14, 10, 14, 10)
            c.lay.setSpacing(4)
            t = QLabel(tr("1 foto no sale, y por qué") if len(bad) == 1 else tr("{n} fotos no salen, y por qué").format(n=len(bad)))
            t.setStyleSheet(f"color: {T.TEXT_STRONG}; font-weight: 600;")
            c.add(t)
            for key, name, why, guest in bad[:3]:
                h = QHBoxLayout()
                n = Plain(name)
                n.setFixedWidth(120)
                h.addWidget(n)
                h.addWidget(Plain(why, "muted"), 1)
                if not guest:
                    h.addWidget(self._button(tr("Ver"), fn=lambda k=key: self.show_photo.emit(k), h=32))
                c.add(h)
            if len(bad) > 3:
                c.add(self._button(tr("Ver las {n}").format(n=len(bad)), "flat", fn=lambda: self._filter("no"), h=32))
            self.alerts.addWidget(c)

    # ------------------------------------------------------------------ antes de abrir, y sus ajustes
    def _fill_setup(self) -> None:
        st = self.g.state()
        last = about(self.cfg)
        draft = (self.s.store.get("meta", "guest_draft") if self.s.store else None) or {}
        if st["open"]:
            ev, d = st["event"], st
        else:
            whens = [p.when for p in list(self.s.photos.values()) if p.when]
            t = (min(w.replace(tzinfo=None) for w in whens) if whens else dt.datetime.now()).timestamp()
            ev = dict({"title": self.name, "date": day(t, True), "place": "", **last}, **draft.get("event", {}))
            d = dict({"which": G.KEPT, "download": True, "upload": False, "mark": G.CORNER}, **draft)
        self._filling = True
        for k, e in self.f.items():
            e.setText(ev.get(k, ""))
            e.setCursorPosition(0)
        self.o_which[d["which"]].setChecked(True)
        self.sw_down.setChecked(d["download"])
        self.sw_up.setChecked(d["upload"])
        self.c_mark.get(d["mark"], self.c_mark[G.CORNER]).setChecked(True)
        self.days = None if st["open"] else draft.get("days", G.DAYS)
        self._filling = False
        self._show_days()
        self._sample()
        self._typed()

    def _values(self) -> dict:
        return {"event": {k: e.text().strip() for k, e in self.f.items()}, "which": next(k for k, o in self.o_which.items() if o.isChecked()),
                "download": self.sw_down.isChecked(), "upload": self.sw_up.isChecked(), "mark": next(k for k, b in self.c_mark.items() if b.isChecked())}

    def _save_draft(self) -> None:
        if self._filling or self.g is None or not self.s.store or self.g.is_open():
            return
        d = dict(self._values(), days=self.days)
        if d != self.s.store.get("meta", "guest_draft"):
            self.s.store.put("meta", "guest_draft", d)
            try:
                self.s.store.flush()
            except OSError:
                pass

    def _typed(self) -> None:
        if self._filling or self.g is None:
            return
        lost = [n for k, n in (("title", tr("el título")), ("studio", tr("tu estudio"))) if not self.f[k].text().strip()]
        self.missing.setText(tr("Falta {x}.").format(x=tr(" y ").join(lost)) if lost else "")
        self.missing.setVisible(bool(lost))
        self._show_setup(self.g.state())
        if self.sender() is self.f["studio"]:
            self._sample()

    def _show_setup(self, st: dict) -> None:
        on = st["open"]
        self.before.setVisible(not on)
        self.legal.setVisible(not on)
        self.off.setVisible(not st["enabled"])
        self.b_open.setText(tr("Guardar los cambios") if on else tr("Abrir la galería"))
        self.b_open.setEnabled(self.missing.isHidden() and st["enabled"] and not st.get("closing"))
        self.b_text.setText(tr("Cambiar la marca vuelve a subir las copias.") if on else tr("Nada sale a internet hasta que pulses aquí."))

    def _pick_days(self, n: int) -> None:
        if not n:
            t = self._ask_date(self.g.state().get("until") if self.g.is_open() else time.time() + (self.days or G.DAYS) * 86400)
            if t is None:
                return self._show_days()
            n = max(1, min(366, round((t - time.time()) / 86400 + .5)))
        self.days = n
        self._show_days()
        self._save_draft()

    def _show_days(self) -> None:
        group = self.c_days[7].group()
        group.setExclusive(False)
        for k, b in self.c_days.items():
            b.setChecked(self.days is not None and (k == self.days or (k == 0 and self.days not in (7, 30))))
        group.setExclusive(True)
        until = self.g.state().get("until") if self.days is None and self.g else time.time() + (self.days or G.DAYS) * 86400
        self.ends.setText(tr("El {d} las copias se borran solas. Tus originales no se tocan.").format(d=day(until)))

    def _sample(self) -> None:
        """Una foto tuya (o un fondo) con la marca de verdad, la misma que se quema en las copias."""
        import cv2
        import numpy as np

        from protection import profiles as PP
        from protection import watermark as WM
        if self.g is None or self._filling:
            return
        rows = self.s.wall("kept")
        if "sample" not in self.marks_pm or (self.marks_pm["sample"][0] != self.s.out or (rows and not self.marks_pm["sample"][1])):
            im = None
            if rows:
                raw = np.fromfile(rows[0]["path"], np.uint8) if os.path.isfile(rows[0]["path"]) else np.zeros(0, np.uint8)
                got = cv2.imdecode(raw, cv2.IMREAD_REDUCED_COLOR_4) if raw.size else None
                if got is not None:
                    k = 300 / max(got.shape[0], got.shape[1] * .5)
                    im = cv2.cvtColor(cv2.resize(got, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
            real = im is not None
            if im is None:
                y, x = np.mgrid[0:300, 0:520].astype(np.float32)
                im = np.stack([90 + x * .12, 60 + y * .16, 120 + (520 - x) * .13], -1).astype(np.uint8)
            self.marks_pm["sample"] = (self.s.out, real, im)
        im = self.marks_pm["sample"][2]
        v = self._values()
        try:
            im = WM.apply(im, PP.get(v["mark"], self.cfg)["marks"], {"studio": v["event"]["studio"] or tr("Tu estudio")})
        except Exception:                                   # es una muestra
            pass
        im = np.ascontiguousarray(im)
        q = QImage(im.data, im.shape[1], im.shape[0], im.shape[1] * 3, QImage.Format_RGB888).copy()
        pm = QPixmap.fromImage(q).scaled(QSize(max(200, self.sample.width()), 150) * self.devicePixelRatioF(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        pm.setDevicePixelRatio(self.devicePixelRatioF())
        self.sample.setPixmap(pm)

    def open_gallery(self) -> None:
        v = self._values()
        try:
            if self.g.is_open():
                self.g.configure(**v, **({"days": self.days} if self.days else {}))
            else:
                self.g.open(v.pop("event"), days=self.days or G.DAYS, download=v["download"], upload=v["upload"], which=v["which"], mark=v["mark"])
                self.g.start()
                self.s.store.put("meta", "guest_draft", None)
        except (G.GuestError, OSError, RuntimeError) as e:
            return self._warn(error_text(getattr(e, "code", type(e).__name__)))
        ev = self.g.state()["event"]
        save_about(self.cfg, studio=ev["studio"], contact=ev["contact"])
        self._go("open")

    # ------------------------------------------------------------------ abierta
    def _show_open(self, st: dict) -> None:
        link = self.g.link()
        self.qr.set(link, tr("El código sale en cuanto haya conexión") if not st["created"] else tr("Cambiando el enlace: hace falta conexión"))
        self.qr_text.setVisible(bool(link))
        for b in (self.b_print, self.b_wall, self.b_copy, self.b_link):
            b.setEnabled(bool(link))
        self.b_wall.setText(tr("Quitar de la pantalla del evento") if link and self.on_wall() else tr("Poner en la pantalla del evento"))
        live = not st["closing"] and not st["expired"]
        for b in (self.b_more, self.b_close):
            b.setEnabled(live)
        self.n_out.value.setText(str(st["published"]))
        self.n_wait.value.setText(str(st["waiting"]))
        m = int((time.time() - st["first"]) / 60) if st["first"] else None
        self.n_time.value.setText("—" if m is None else f"{m} min" if m < 120 else f"{m // 60} h" if m < 2880 else tr("{n} días").format(n=m // 1440))
        rows = self.g.listing()
        self._chips_row(st, rows)
        want = self._wanted(rows)
        if self.model.set_rows(want):
            self._picked()
        self.list.setVisible(bool(want))
        self.empty.setVisible(not want)
        QTimer.singleShot(0, self, self._cells)
        self.empty.setText(tr("Aún no hay ninguna. Salen aquí según las conserves.") if not rows else tr("Aquí no hay ninguna."))
        self._picked()
        n = {g["id"]: sum(g["id"] in r["groups"] for r in rows) for g in st["groups"]}
        sig = [(g["id"], g["name"], n[g["id"]]) for g in st["groups"]]
        if sig != self._sig.get("groups"):
            self._sig["groups"] = sig
            VK.clear_layout(self.groups)
            for i, name, k in sig:
                b = VK.button("", "flat")
                b.setMinimumHeight(34)
                b.setAccessibleName(f"{name}, {count(k, 'foto', 'fotos')}")
                h = QHBoxLayout(b)
                h.setContentsMargins(2, 0, 2, 0)
                a, z = Plain(name), QLabel(count(k, "foto", "fotos"))
                z.setObjectName("muted")
                for x in (a, z):
                    x.setAttribute(Qt.WA_TransparentForMouseEvents)
                a.setWordWrap(False)
                h.addWidget(a, 1)
                h.addWidget(z)
                b.setToolTip(tr("Ver sus fotos"))
                b.clicked.connect(lambda _=False, i=i: self._filter("g:" + i))
                self.groups.addWidget(b)
            if not sig:
                self.groups.addWidget(VK.note(tr("Para que cada mesa encuentre las suyas."), "muted"))
        r, u = st["requests"], st["uploads"]
        self.tray.say(tr("Nada por mirar") if not r + u else tr("1 cosa por mirar") if r + u == 1 else tr("{n} cosas por mirar").format(n=r + u),
                      " ".join(x for x in (tr("Piden quitar {q}.").format(q=count(r, "foto", "fotos")) if r else "",
                                           tr("Quieren añadir {n}.").format(n=u) if u else "") if x))
        self.tray.color = T.CROSS_WARN if r + u else T.MUTED
        self.tray.update()
        left = G.days_left(st["until"])
        self.until.setText(f"{day(st['until'])} · <b>" + (tr("hoy") if not left else tr("queda 1 día") if left == 1 else tr("quedan {n} días").format(n=left)) + "</b>")

    def _chips_row(self, st: dict, rows: list[dict]) -> None:
        n = {k: sum(r["state"] in v for r in rows) for k, v in (("pick", ("pick",)), ("off", ("off",)), ("no", ("blocked", "wall", "gone")))}
        items = [("", tr("Todas"))] + [("m:" + m["id"], m["name"] + (" · " + m["from"] if m.get("from") else "")) for m in st["moments"]]
        items += [(k, f"{t} ({n[k]})") for k, t in (("pick", tr("Sin elegir")), ("off", tr("Quitadas")), ("no", tr("No salen"))) if n[k] or self.filter == k]
        if self.filter.startswith("g:"):
            items += [("g:" + g["id"], g["name"]) for g in st["groups"] if "g:" + g["id"] == self.filter]
        if self.filter not in [k for k, _t in items]:
            self.filter = ""
        sig = (items, self.filter)
        if sig == self._sig.get("chips"):
            return
        self._sig["chips"] = sig
        VK.clear_layout(self.chips_f)
        for k, text in items:
            b = self._chip(text)
            b.setChecked(k == self.filter)
            b.clicked.connect(lambda _=False, k=k: self._filter(k))
            self.chips_f.addWidget(b)
        b = self._button(tr("+ Momento"), fn=lambda: self.edit_names("moments"), h=36)
        self.chips_f.addWidget(b)
        self.chips_w.updateGeometry()

    def _wanted(self, rows: list[dict]) -> list[dict]:
        f = self.filter
        if f == "pick" or f == "off":
            return [r for r in rows if r["state"] == f]
        if f == "no":
            return [r for r in rows if r["state"] in ("blocked", "wall", "gone")]
        live = [r for r in rows if r["state"] in ("out", "queue")]
        return [r for r in live if not f or (r["moment"] == f[2:] if f[0] == "m" else f[2:] in r["groups"])]

    def _filter(self, k: str) -> None:
        self.filter = k
        self._sig.pop("chips", None)
        self.list.clearSelection()
        QTimer.singleShot(0, self, self.refresh)            # el chip pulsado se rehace: después de su clic

    def picked(self) -> list[str]:
        return [self.model.rows[i.row()]["key"] for i in self.list.selectionModel().selectedIndexes() if i.row() < len(self.model.rows)]

    def _picked(self) -> None:
        n = len(self.picked())
        self.b_off.setText(tr("Publicar") if self.filter == "pick" else tr("Volver a ponerlas") if self.filter == "off" else tr("Quitar de la galería"))
        self.b_off.setVisible(self.filter != "no")
        self.b_group.setVisible(self.filter != "no")
        self.b_off.setEnabled(bool(n))
        self.b_group.setEnabled(bool(n))
        self.sel.setText(tr("elige una o varias fotos") if not n else tr("1 elegida") if n == 1 else tr("{n} elegidas").format(n=n))

    def _off(self) -> None:
        keys = self.picked()
        if not keys:
            return
        self.g.choose(keys) if self.filter == "pick" else self.g.hide(keys, self.filter != "off")
        self.list.clearSelection()
        self.refresh()

    def _group_menu(self) -> None:
        keys = self.picked()
        rows = [r for r in self.model.rows if r["key"] in keys]
        m = QMenu(self)
        for g in self.g.state()["groups"]:
            a = m.addAction(g["name"].replace("&", "&&"))
            a.setCheckable(True)
            on = bool(rows) and all(g["id"] in r["groups"] for r in rows)
            a.setChecked(on)
            a.triggered.connect(lambda _=False, i=g["id"], on=on: self.put_in_group(keys, i, not on))
        if m.actions():
            m.addSeparator()
        m.addAction(tr("Otra mesa o grupo…")).triggered.connect(lambda: self._new_group(keys))
        m.exec(self.b_group.mapToGlobal(self.b_group.rect().topLeft()))

    def _new_group(self, keys: list[str]) -> None:
        name = self._ask_text(tr("Otra mesa o grupo"), tr("Nombre")).strip()[:60]
        if not name:
            return
        self.g.configure(groups=self.g.state()["groups"] + [{"name": name}])
        self.put_in_group(keys, next(g["id"] for g in self.g.state()["groups"] if g["name"] == name))

    def put_in_group(self, keys: list[str], group: str, on: bool = True) -> None:
        self.g.tag(keys, group, on=on)
        self.list.clearSelection()
        self.refresh()

    def edit_names(self, what: str) -> None:
        timed = what == "moments"
        d = NamesDialog(self, tr("Momentos") if timed else tr("Mesas y grupos"), self.g.state()[what], timed)
        if self._exec(d) == QDialog.Accepted:
            self.g.configure(**{what: d.value()})
            self._sig.pop("chips", None)
            QTimer.singleShot(0, self, self.refresh)
        d.deleteLater()

    def copy_link(self) -> None:
        QApplication.clipboard().setText(self.g.link())
        self.b_copy.setText(tr("Copiado"))
        QTimer.singleShot(1800, self, lambda: self.b_copy.setText(tr("Copiar el enlace")))

    def _toggle_wall(self) -> None:
        self.wall_qr.emit(not self.on_wall())
        self.refresh()

    def new_link(self) -> None:
        if self._ask(tr("¿Cambiar el enlace?"), tr("El código de ahora deja de funcionar para todos, también para quien ya está dentro. Hay que "
                                                  "repartir el nuevo e imprimir otra vez."), tr("Cambiar el enlace")):
            self.g.new_link()
            self.refresh()

    def extend(self) -> None:
        self.g.extend()
        QTimer.singleShot(0, self, self.refresh)

    def _let_go(self) -> None:
        self.g.let_go()
        QTimer.singleShot(0, self, self.refresh)

    def close_gallery(self) -> None:
        n = self.g.state()["published"]
        if self._ask(tr("¿Cerrar la galería ya?"), tr("Los invitados dejan de verla y se borran {q}. Tus fotos no se tocan. Lo que alguien haya "
                                                     "descargado ya no se puede recuperar.").format(q=count(n, "copia", "copias")),
                     tr("Cerrar y borrar las copias"), tr("Seguir abierta")):
            self.g.close()
            self.refresh()

    def print_codes(self) -> None:
        from PySide6.QtGui import QPageSize
        from PySide6.QtPrintSupport import QPrinter, QPrintPreviewDialog
        pr = QPrinter(QPrinter.HighResolution)
        pr.setPageSize(QPageSize(QPageSize.A4))
        ev, link = self.g.state()["event"], self.g.link()
        d = QPrintPreviewDialog(pr, self)
        d.setWindowTitle(tr("Códigos para las mesas"))
        d.paintRequested.connect(lambda to: print_cards(to, link, ev["title"], ev["studio"]))
        self._exec(d)
        d.deleteLater()

    # ------------------------------------------------------------------ miniaturas
    def thumb(self, r: dict) -> QPixmap | None:
        k = (r["key"], r["version"])
        if k not in self._thumbs:
            if len(self._thumbs) > 1500:
                self._thumbs.clear()
            self._thumbs[k] = None
            self.pool.start(_Load(k, r["path"], self.cell * self.devicePixelRatioF(), self.loaded))
        return self._thumbs[k]

    def _thumb_ready(self, k, img: QImage) -> None:
        if k in self._thumbs:
            self._thumbs[k] = QPixmap.fromImage(img)
            self.list.viewport().update()
            if self.view == "inbox":
                self._ask_picture()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self, self._cells)

    def showEvent(self, e):
        super().showEvent(e)
        if self.view == "setup" and not self.marks_pm.get("sample", ("", False))[1]:
            QTimer.singleShot(0, self, self._sample)            # ya puede haber una foto tuya que enseñar
        QTimer.singleShot(0, self, self._cells)

    def _cells(self) -> None:
        """Las que quepan por fila, llenando el ancho."""
        w = self.list.viewport().width() - 2
        n = max(2, w // 165)
        s = QSize(w // n, max(80, (w // n) * 2 // 3))
        if w > 100 and s != self.cell:
            self.cell = s
            self.list.setGridSize(s)
            self.list.doItemsLayout()
        if self.view == "inbox":
            self._ask_picture()

    # ------------------------------------------------------------------ la bandeja
    def _show_inbox(self, st: dict) -> None:
        rows = self.g.inbox()
        self.asks, ups = [r for r in rows if r["kind"] == "remove"], [r for r in rows if r["kind"] == "upload"]
        self.at = min(self.at, max(0, len(self.asks) - 1))
        r = self.asks[self.at] if self.asks else None
        self.ask_head.setText((tr("Piden quitar esta foto") + f" · {self.at + 1} " + tr("de") + f" {len(self.asks)}" if r else tr("Piden quitar")).upper())
        for x in (self.ask_info, self.ask_rule, self.b_yes, self.b_no):
            x.setVisible(r is not None)
        self.b_next.setVisible(len(self.asks) > 1)
        self.ask_note.setVisible(bool(r and r["note"]))
        self.ask_contact.setVisible(bool(r and r["contact"]))
        if r:
            ph = self.s.photos.get(r["photo"])
            self.ask_info.setText(" · ".join(x for x in (tr(WHY[r["why"]]), ago(time.time() - r["at"]) if r["at"] else "", ph.name if ph else "",
                                                         tr("ya no la ve nadie mientras decides") if r["hidden"] else "") if x))
            self.ask_note.setText("«" + r["note"] + "»")
            self.ask_contact.setText(tr("Contacto: {c}").format(c=r["contact"]))
            for b in (self.b_yes, self.b_no):
                b.setEnabled(r["key"] not in self._busy)
        else:
            self.ask_said.hide()
        self._ask_picture()
        self.up_head.setText((tr("Quieren añadir estas") + f" · {len(ups)}" if ups else tr("Quieren añadir")).upper())
        self.up_more.setText(tr("Y {n} más, cuando decidas estas.").format(n=len(ups) - SHOWN) if len(ups) > SHOWN else "" if ups else
                             tr("No hay ninguna por mirar."))
        self.up_more.setVisible(bool(self.up_more.text()))
        sig = [(u["key"], u["key"] in self._busy, u["key"] in self._looks and self._looks[u["key"]] is not None, self._sig.get("e:" + u["key"])) for u in ups[:SHOWN]]
        if sig != self._sig.get("ups"):
            self._sig["ups"] = sig
            VK.clear_layout(self.ups)
            for i, u in enumerate(ups[:SHOWN]):
                self.ups.addWidget(self._upload(u), i // 2, i % 2)
        self.sw_more.setChecked(st["upload"])

    def _upload(self, u: dict) -> QWidget:
        k, w = u["key"], QFrame()
        w.setObjectName("wsCard")
        v = QVBoxLayout(w)
        v.setContentsMargins(10, 10, 10, 10)
        pic = QLabel(tr("Trayéndola…"))
        pic.setObjectName("muted")
        pic.setAlignment(Qt.AlignCenter)
        pic.setWordWrap(True)
        pic.setFixedHeight(120)
        pic.setMinimumWidth(130)
        if k not in self._looks:
            self._looks[k] = None
            self._run(("look", k), lambda: self.g.look(k))
        elif self._looks[k] is not None:
            pm = self._looks[k].scaled(QSize(230, 120) * self.devicePixelRatioF(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            pm.setDevicePixelRatio(self.devicePixelRatioF())
            pic.setPixmap(pm)
        why = self._sig.get("e:" + k)
        if why:
            pic.setText(tr("Sin conexión: no se ha podido traer.") if why == "offline" else error_text(why))
        v.addWidget(pic)
        v.addWidget(Plain(tr("De «{n}»").format(n=u["name"]) if u["name"] else tr("Sin nombre")))
        if u["at"]:
            v.addWidget(Plain(ago(time.time() - u["at"]), "muted"))
        h = QHBoxLayout()
        yes = self._button(tr("Aceptar"), fn=lambda: self.accept(k, True))
        yes.setStyleSheet(f"QPushButton:enabled {{ color: {T.OK}; border: 1px solid {T.OK}; }}")
        no = self._button(tr("No"), fn=lambda: self.accept(k, False))
        yes.setEnabled(k not in self._busy and self._looks[k] is not None)      # nunca se acepta sin haberla visto
        no.setEnabled(k not in self._busy)
        h.addWidget(yes, 1)
        h.addWidget(no, 1)
        v.addLayout(h)
        if why:
            v.addWidget(self._button(tr("Volver a intentarlo"), "flat", fn=lambda: self._again(k), h=32))
        return w

    def _again(self, k: str) -> None:
        self._looks.pop(k, None)
        self._sig.pop("e:" + k, None)
        QTimer.singleShot(0, self, self.refresh)

    def _ask_picture(self) -> None:
        r = self.asks[self.at] if self.g is not None and getattr(self, "asks", None) else None
        if r is None:
            return self.ask_photo.setText(tr("Nadie ha pedido quitar ninguna."))
        k = r["photo"]
        path = ""
        if k in self.s.photos and (self.s.rec.get(k) or {}).get("out"):
            path = os.path.join(self.s.dir, self.s.rec[k]["out"])
        elif u := self.s.store.get("guest_uploads", k) if k else None:
            path = os.path.join(self.g.dir, u["file"])
        if not path:
            return self.ask_photo.setText(tr("Esa foto ya no está en la galería."))
        t = ("big", k)
        if t not in self._thumbs:
            self._thumbs[t] = None
            self.pool.start(_Load(t, path, QSize(900, 700), self.loaded))
        pm = self._thumbs[t]
        if pm is None or pm.isNull():
            return self.ask_photo.setText(tr("Abriéndola…") if pm is None else tr("No se puede abrir la foto."))
        pm = pm.scaled(self.ask_photo.size() * self.devicePixelRatioF(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        pm.setDevicePixelRatio(self.devicePixelRatioF())
        self.ask_photo.setPixmap(pm)

    def _next(self) -> None:
        self.at = (self.at + 1) % max(1, len(self.asks))
        self.ask_said.hide()
        self.refresh()

    def answer(self, remove: bool) -> None:
        k = self.asks[self.at]["key"]
        self._busy.add(k)
        self._run(("answer", k, remove), lambda: self.g.answer(k, remove))
        self.refresh()

    def accept(self, k: str, yes: bool) -> None:
        self._busy.add(k)
        self._run(("accept", k), lambda: self.g.accept(k, yes))
        QTimer.singleShot(0, self, self.refresh)

    def _run(self, token: tuple, fn) -> None:
        self.net.start(_Job((self.g, *token), fn, self.said_))

    def _net_done(self, token, got, why: str) -> None:
        if token[0] is not self.g or self.g is None:        # era de otro evento
            return
        _g, what, k, *more = token
        self._busy.discard(k)
        if what == "look":
            pm = QPixmap()
            if got and pm.loadFromData(got):
                self._looks[k] = pm
            elif why != "not_found":
                self._sig["e:" + k] = why or "photo"
        elif why and why != "not_found":
            text = tr("Sin conexión. Vuelve a intentarlo cuando la haya.") if why == "offline" else error_text(why)
            if what == "answer":
                if more[0]:                                 # aquí ya está quitada, pase lo que pase con la red
                    text = tr("Ya no volverá a salir y está marcada para no compartirse.") + " " + text
                self.ask_said.setText(text)
                self.ask_said.show()
            else:
                self._sig["e:" + k] = why
        elif what == "answer":
            self.ask_said.hide()
        self.refresh()

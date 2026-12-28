"""«Últimos trabajos» en la ventana (D-451): la lista de `recent_works` en dos sitios, con las piezas de «Atajos».

- «Últimos trabajos ▴» en la barra de abajo, junto a «Atajos ▴», en todos los módulos y modos. `Panel` sale hacia arriba: buscador por
  nombre, filtro por fecha y la lista por días. Un clic abre; Esc o un clic fuera lo cierra.
- La pantalla de inicio enseña los primeros en lugar de «Continuar» (`Ctl.feed`), y «Ver todos ›» abre el mismo panel.

`shell.recent_works` = `Ctl`. La lista y las miniaturas se leen en un hilo; mientras, se ve la de la última vez. Abrir guarda antes lo que
haya y deja vuelta, como los atajos (`shell_shortcuts.jump`).
"""
from __future__ import annotations

import os
import queue
import threading
import time
import traceback
from collections import OrderedDict

from PySide6.QtCore import (QAbstractListModel, QDate, QModelIndex, QObject, QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal)
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QImage, QImageReader, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QApplication, QButtonGroup, QDateEdit, QFrame, QHBoxLayout, QLabel, QLineEdit, QListView, QMessageBox, QPushButton,
                               QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

import brand_icons as BI
import icons as I
import recent_works as RW
import settings_link as SL
import shell_shortcuts as K
import shell_shortcuts_ui as SSU
import shell_welcome as W
import theme as T

tr = SL.tr
PANEL_W, ROW_H, HEAD_H, LIST_H = 470, 52, 28, 430
BIG_WAIT, BIG_KEEP = 200, 12            # ms parado en un trabajo antes de pintarlo en grande, y cuántos se guardan
TW, TH = 60, 40                        # miniatura
HOME = 6                               # los que como mucho enseña el inicio

QSS = SSU.QSS + f"""
QLineEdit#rwFind {{ background: {T.SURFACE_2}; border: 1px solid {T.LINE}; border-radius: 8px; color: {T.TEXT_STRONG}; padding: 0 10px; min-height: 36px; }}
QLineEdit#rwFind:focus {{ border-color: {T.ACCENT}; }}
QListView#rwList {{ background: transparent; border: 0; outline: 0; }}
"""


class _Reader(QObject):
    """Un hilo para leer la lista y las miniaturas. No crea nada de la ventana."""
    rows = Signal(object)
    thumb = Signal(str, QImage)
    tags = Signal(object)
    fact = Signal(str, object)
    big = Signal(str, float, QImage)

    def __init__(self, cfg: str):
        super().__init__()
        self.cfg = cfg
        self.q: queue.LifoQueue = queue.LifoQueue()      # lo último pedido (lo que se ve ahora), primero
        self.asked: set[str] = set()
        self.now: tuple | None = None                    # (ruta, fecha) que se quiere en grande: lo demás ya no hace falta
        self.off = False
        self.t: threading.Thread | None = None

    def want(self, job) -> None:
        if self.off:
            return
        if self.t is None:
            self.t = threading.Thread(target=self._run, name="ultimos-trabajos", daemon=True)
            self.t.start()
        self.q.put(job)

    def picture(self, r) -> None:
        if r.path not in self.asked:
            self.asked.add(r.path)
            self.want(r)

    def stop(self) -> None:
        self.off = True
        self.q.put(None)
        if self.t is not None:
            self.t.join(3)

    def _run(self) -> None:
        while not self.off:
            job = self.q.get()
            if job is None:
                return
            try:
                if isinstance(job, str):
                    got = RW.collect(self.cfg, job)
                    if not self.off:
                        self.rows.emit(got)
                        import diary
                        self.tags.emit(diary.tags(self.cfg, got))
                elif isinstance(job, tuple):
                    what, r = job
                    if what == "fact":
                        import diary
                        self.fact.emit(r.path, diary.facts(self.cfg, r))
                    elif self.now == (r.path, r.when):
                        import diary_preview as DP
                        src = DP.render(r)
                        im = src if isinstance(src, QImage) else self._image(src, DP.SIDE)
                        if im is not None and not im.isNull() and not self.off:
                            self.big.emit(r.path, r.when, im)
                else:
                    im = self._image(RW.picture(self.cfg, job))
                    if im is not None and not self.off:
                        self.thumb.emit(job.path, im)
            except RuntimeError:                         # la ventana ya se ha cerrado
                return
            except Exception:  # noqa: BLE001
                traceback.print_exc()

    @staticmethod
    def _image(src, side: int = 400) -> QImage | None:
        if src is None:
            return None
        if isinstance(src, bytes):
            im = QImage.fromData(src)
        else:
            rd = QImageReader(src)
            rd.setAutoTransform(True)
            s = rd.size()
            if s.isValid() and s.width() > 0:
                k = min(1.0, side / max(s.width(), s.height()))
                rd.setScaledSize(QSize(max(1, int(s.width() * k)), max(1, int(s.height() * k))))
            im = rd.read()
            del rd                                        # suelta el archivo
        return None if im.isNull() else im


class Ctl(QObject):
    changed = Signal()                                    # ha llegado la lista
    pictured = Signal(str)                                # ha llegado algo de esa ruta: su miniatura o lo que se dice de él
    noted = Signal()                                      # han llegado los avisos

    opener = None        # con el marco nuevo encendido, los trabajos están en el nombre (`shell_name`): lo abre él

    def __init__(self, shell, cfg: str):
        super().__init__(shell)
        self.shell, self.cfg = shell, cfg
        self.all: list[W.Recent] = []
        self.read = False                                 # ya se ha leído una vez
        self.pics: dict[str, QPixmap] = {}
        self.tags: dict[str, tuple] = {}                  # {ruta: (aviso, clase, frase)}, para «Diario» (`diary.tags`)
        self.facts: dict[str, dict] = {}                  # {ruta: {main, more}} (`diary.facts`)
        self._told: set[str] = set()                      # los pedidos desde la última lectura
        self._old: set[str] = set()                       # han cambiado: su miniatura se vuelve a pedir
        self.bigs: OrderedDict[str, tuple] = OrderedDict()   # {ruta: (fecha, imagen)}: las últimas en grande (`diary_preview`)
        self._big_of = None
        self._big_t = QTimer(self, singleShot=True, interval=BIG_WAIT)
        self._big_t.timeout.connect(lambda: self.reader.want(("big", self._big_of)))
        self.panel: Panel | None = None
        self.reader = _Reader(cfg)
        self.reader.rows.connect(self._rows, Qt.QueuedConnection)
        self.reader.thumb.connect(self._thumb, Qt.QueuedConnection)
        self.reader.tags.connect(self._tags, Qt.QueuedConnection)
        self.reader.fact.connect(self._fact, Qt.QueuedConnection)
        self.reader.big.connect(self._big, Qt.QueuedConnection)
        QApplication.instance().aboutToQuit.connect(self.reader.stop)

    # ---- la lista
    def refresh(self) -> None:
        self.reader.want(self._folder())

    def _folder(self) -> str:
        try:
            return self.shell.events.src.text().strip()
        except Exception:  # noqa: BLE001
            return getattr(self.shell, "folder", "") or ""

    def _rows(self, rows) -> None:
        was = {r.path: r.when for r in self.all}
        self._old |= {r.path for r in rows if r.path in was and was[r.path] != r.when}
        self._told.clear()
        self.all, self.read = rows, True
        self.changed.emit()

    def _thumb(self, path: str, im: QImage) -> None:
        self.pics[path] = QPixmap.fromImage(im)
        self.pictured.emit(path)

    def pic(self, r) -> QPixmap | None:
        """Su miniatura si ya está; si no, se pide."""
        pm = self.pics.get(r.path)
        if r.path in self._old:                           # se ha trabajado en él: la de antes vale hasta que llegue la nueva
            self._old.discard(r.path)
            self.reader.asked.discard(r.path)
            pm = None
        if pm is None:
            self.reader.picture(r)
        return self.pics.get(r.path)

    def _tags(self, got) -> None:
        self.tags = got
        self.noted.emit()

    def _fact(self, path: str, got) -> None:
        self.facts[path] = got
        self.pictured.emit(path)

    def fact(self, r) -> dict:
        """Lo que se dice de él, si ya se sabe; se lee otra vez con cada lista nueva."""
        if r.path not in self._told:
            self._told.add(r.path)
            self.reader.want(("fact", r))
        return self.facts.get(r.path, {})

    def large(self, r) -> QPixmap | None:
        """Su vista previa grande, si ya está (la de antes vale mientras llega la nueva). Se pide al pararse en él, no al pasar."""
        got = self.bigs.get(r.path)
        if got is not None:
            self.bigs.move_to_end(r.path)
        if got is None or got[0] != r.when:
            if self.reader.now != (r.path, r.when):
                self.reader.now, self._big_of = (r.path, r.when), r
                self._big_t.start()
        else:
            self.reader.now = None
        return got[1] if got else None

    def _big(self, path: str, when: float, im: QImage) -> None:
        self.bigs[path] = (when, QPixmap.fromImage(im))
        self.bigs.move_to_end(path)
        while len(self.bigs) > BIG_KEEP:
            self.bigs.popitem(last=False)
        self.pictured.emit(path)

    def look(self, r) -> tuple[bool, str]:
        """(con candado, qué pasa si se pulsa hoy). Barato."""
        ok, why = K._access(r.target, self.shell._entitlements())
        if not ok:
            return True, why
        return (False, tr("No se encuentra: se ha movido o borrado")) if r.missing else (False, "")

    # ---- abrir
    def open(self, r) -> bool:
        self.close_panel()
        locked, why = self.look(r)
        if locked:
            self._tell(why)
            return False
        if not os.path.exists(r.path):
            self._tell(tr("No se encuentra «{n}»: se ha movido o borrado. Si está en un disco que no has conectado, conéctalo y vuelve a "
                          "probar.\n\n{p}").format(n=r.name, p=r.path))
            return False
        sc = getattr(self.shell, "shortcuts", None)
        if sc is not None and not sc._safe():
            return False
        folder = r.kind == "session" and r.target != "events"         # la carpeta se trabajó por última vez en Studio o en Edits
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            got = K.jump(self.shell, {"name": r.name, "target": r.target,
                                      "start": {"kind": "stay"} if folder else {"kind": "file", "value": r.path}})
            if folder and got.ok:
                getattr(self.shell, r.target).open_folder(r.path)
        finally:
            QApplication.restoreOverrideCursor()
        if got.notes:
            self._tell("\n".join(got.notes))
        return got.ok

    def _tell(self, text: str) -> None:
        QMessageBox.information(self.shell, tr("Últimos trabajos"), text)

    # ---- dónde se ve
    def button(self) -> "BarButton | None":
        return getattr(getattr(getattr(self.shell, "history_host", None), "bar", None), "works", None)

    def show_panel(self, near: QWidget | None = None) -> None:
        if self.opener is not None:
            return self.opener()
        if self.panel is None:
            self.panel = Panel(self)
        self.panel.pop(near)

    def toggle(self) -> None:
        if self.panel is not None and self.panel.isVisible():
            self.close_panel()
        else:
            self.show_panel()

    def close_panel(self) -> None:
        if self.panel is not None:
            self.panel.hide()


def install(shell, cfg: str) -> Ctl | None:
    """Al montar el Shell. Un fallo aquí deja PhootFlow como estaba."""
    try:
        c = shell.recent_works = Ctl(shell, cfg)
        b = c.button()
        if b is not None:
            b.clicked.connect(c.toggle)
        from actions import bind as AB, registry as R
        import diary
        c.log = diary.listen(cfg)                         # lo revisado cada día, para «Diario»
        AB.bind(R.SHELL, {"shell.works.show": c.show_panel})
        AB.set_palette_source("works", lambda: [
            ("open", tr("Seguir con › {n}").format(n=r.name), f"ultimos trabajos reciente {r.sub}", lambda r=r: c.open(r)) for r in c.all[:20]])
        return c
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return None


# ------------------------------------------------------------------ la barra de abajo
class BarButton(SSU.BarButton):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setIcon(I.icon("open", 14, T.ACCENT_HOVER))
        self.setToolTip(tr("Últimos trabajos: vuelve a lo que has hecho en cualquier módulo o espacio"))
        self.setAccessibleName(tr("Últimos trabajos"))

    def set_narrow(self, on: bool) -> None:
        self.narrow = on
        self.setText("" if on else tr("Últimos trabajos") + " " + ("▾" if self.property("open") else "▴"))


# ------------------------------------------------------------------ la lista
class Model(QAbstractListModel):
    """Títulos de día (str) y trabajos (Recent), ya filtrados."""

    def __init__(self, ctl: Ctl):
        super().__init__()
        self.ctl = ctl
        self.items: list = []

    def fill(self, rows: list[W.Recent]) -> None:
        self.beginResetModel()
        self.items = [x for name, got in RW.groups(rows) for x in (name, *got)]
        self.now = time.time()
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.items)

    def flags(self, i):
        x = self.items[i.row()] if i.isValid() else ""
        return Qt.NoItemFlags if isinstance(x, str) else Qt.ItemIsEnabled | Qt.ItemIsSelectable

    def data(self, i, role=Qt.DisplayRole):
        if not i.isValid():
            return None
        x = self.items[i.row()]
        if role == Qt.UserRole:
            return x
        if isinstance(x, str):
            return tr(x) if role in (Qt.DisplayRole, Qt.AccessibleTextRole) else None
        if role in (Qt.DisplayRole, Qt.AccessibleTextRole):
            return f"{x.name}. {self.sub(x)[1]}"
        if role == Qt.ToolTipRole:
            return f"{x.name}\n{self.sub(x)[1]}\n{x.path}"
        return None

    def sub(self, r) -> tuple[bool, str]:
        locked, note = self.ctl.look(r)
        when = W.when_text(r.when, self.now)
        return locked, r.sub + (f" · {when}" if when else "") + (f" · {note}" if note else "")


def rounded(p: QPainter, pm: QPixmap, box: QRect, r: float = 5) -> None:
    """La imagen llena la caja, centrada, con las esquinas redondeadas."""
    path = QPainterPath()
    path.addRoundedRect(QRectF(box), r, r)
    p.save()
    p.setClipPath(path, Qt.IntersectClip)
    k = max(box.width() / pm.width(), box.height() / pm.height())
    w, h = pm.width() * k, pm.height() * k
    p.drawPixmap(QRectF(box.x() + (box.width() - w) / 2, box.y() + (box.height() - h) / 2, w, h), pm, QRectF(pm.rect()))
    p.restore()


class Paint(QStyledItemDelegate):
    def sizeHint(self, _o, i):
        return QSize(100, HEAD_H if isinstance(i.data(Qt.UserRole), str) else ROW_H)

    def paint(self, p, o, i):
        x, m = i.data(Qt.UserRole), i.model()
        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        f = QFont(o.font)
        if isinstance(x, str):
            f.setBold(True)
            f.setPointSizeF(8.5)
            p.setFont(f)
            p.setPen(QColor(T.MUTED))
            p.drawText(o.rect.adjusted(6, 6, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, tr(x).upper())
            p.restore()
            return
        locked, sub = m.sub(x)
        on, over = bool(o.state & QStyle.State_Selected), bool(o.state & QStyle.State_MouseOver)
        box = QRectF(o.rect).adjusted(1, 1, -1, -1)
        if on or over:
            p.setPen(QColor(T.ACCENT) if on else Qt.NoPen)
            p.setBrush(QColor(T.SURFACE_2))
            p.drawRoundedRect(box, 8, 8)
        t = QRect(o.rect.x() + 6, o.rect.y() + (o.rect.height() - TH) // 2, TW, TH)
        pm = None if x.missing or locked else m.ctl.pic(x)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.SURFACE_3))
        p.drawRoundedRect(t, 5, 5)
        dim = x.missing or locked
        env = BI.env_of_work(x.icon, x.path)
        if pm is not None:
            rounded(p, pm, t)
            p.drawPixmap(t.x() + 3, t.y() + 3, SSU.picture(x.icon, 16, env=env))
        else:
            p.drawPixmap(t.center().x() - 11, t.center().y() - 11, SSU.picture(x.icon, 24, dim, env))
        left = t.right() + 12
        w = o.rect.right() - left - (30 if locked else 8)
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        p.setPen(QColor(T.MUTED if dim else T.TEXT_STRONG))
        p.drawText(QRect(left, o.rect.y() + 7, w, 19), Qt.AlignVCenter, QFontMetrics(f).elidedText(x.name, Qt.ElideRight, w))
        f.setWeight(QFont.Normal)
        f.setPointSizeF(8.5)
        p.setFont(f)
        p.setPen(QColor(T.WARN if x.missing and not locked else T.MUTED))
        p.drawText(QRect(left, o.rect.y() + 26, w, 18), Qt.AlignVCenter, QFontMetrics(f).elidedText(sub, Qt.ElideRight, w))
        if locked:
            p.drawText(QRect(o.rect.right() - 28, o.rect.y(), 24, o.rect.height()), Qt.AlignCenter, "🔒")
        p.restore()


class Panel(QFrame):
    """Hacia arriba desde su botón (o debajo del enlace del inicio). Ventana emergente: no ocupa sitio."""
    paintEvent = SSU.Panel.paintEvent

    def __init__(self, ctl: Ctl):
        super().__init__(ctl.shell, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.ctl = ctl
        self.setObjectName("scPanel")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet(QSS)
        self.setFixedWidth(PANEL_W)
        self.near: QWidget | None = None
        self.period = "all"
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(8)
        title = QLabel(tr("Últimos trabajos"))
        title.setObjectName("scTitle")
        v.addWidget(title)
        self.b_back = QPushButton()
        self.b_back.setObjectName("scBack")
        self.b_back.clicked.connect(self._go_back)
        v.addWidget(self.b_back)
        self.e_find = QLineEdit()
        self.e_find.setObjectName("rwFind")
        self.e_find.setPlaceholderText(tr("Buscar por nombre"))
        self.e_find.setAccessibleName(tr("Buscar por nombre"))
        self.e_find.setClearButtonEnabled(True)
        self.e_find.textChanged.connect(self.fill)
        self.e_find.returnPressed.connect(self._first)
        self.e_find.installEventFilter(self)
        v.addWidget(self.e_find)
        h = QHBoxLayout()
        h.setSpacing(6)
        self.grp = QButtonGroup(self)
        self.chip: dict[str, QPushButton] = {}
        for k, name in RW.PERIODS:
            b = QPushButton(tr(name))
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setChecked(k == "all")
            b.clicked.connect(lambda _=False, k=k: self.set_period(k))
            self.grp.addButton(b)
            self.chip[k] = b
            h.addWidget(b)
        h.addStretch(1)
        v.addLayout(h)
        self.dates = QWidget()
        d = QHBoxLayout(self.dates)
        d.setContentsMargins(0, 0, 0, 0)
        d.setSpacing(8)
        today = QDate.currentDate()
        self.d_a, self.d_b = QDateEdit(today.addMonths(-1)), QDateEdit(today)
        for text, w in ((tr("Desde"), self.d_a), (tr("Hasta"), self.d_b)):
            lb = QLabel(text)
            lb.setObjectName("scSub")
            d.addWidget(lb)
            w.setCalendarPopup(True)
            w.setDisplayFormat("dd/MM/yyyy")
            w.setMinimumHeight(32)
            w.setAccessibleName(text)
            w.dateChanged.connect(self.fill)
            d.addWidget(w, 1)
        v.addWidget(self.dates)
        self.dates.hide()
        self.note = QLabel()
        self.note.setObjectName("scSub")
        self.note.setWordWrap(True)
        self.note.setMinimumHeight(44)
        v.addWidget(self.note)
        self.list = QListView()
        self.list.setObjectName("rwList")
        self.list.setMouseTracking(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.list.setCursor(Qt.PointingHandCursor)
        self.list.setAccessibleName(tr("Últimos trabajos"))
        self.model = Model(ctl)
        self.list.setModel(self.model)
        self.list.setItemDelegate(Paint(self.list))
        self.list.clicked.connect(self._pick)
        self.list.installEventFilter(self)
        v.addWidget(self.list, 1)
        ctl.changed.connect(self._again)
        ctl.pictured.connect(lambda _p: self.list.viewport().update())

    # ---- qué se ve
    def set_period(self, k: str) -> None:
        self.period = k
        self.chip[k].setChecked(True)
        self.dates.setVisible(k == "between")
        self.fill()

    def fill(self, *_a) -> None:
        days = RW.span(self.period, a=self.d_a.date().toPython(), b=self.d_b.date().toPython())
        text = self.e_find.text()
        rows = RW.find(self.ctl.all, text, days)
        self.model.fill(rows)
        self.list.setVisible(bool(rows))
        self.note.setVisible(not rows)
        if not rows:
            self.note.setText(tr("Buscando tus trabajos…") if not self.ctl.read else
                              tr("Aún no hay trabajos: lo que hagas saldrá aquí.") if not self.ctl.all else
                              tr("Ningún trabajo con ese nombre en esas fechas.") if text.strip() and days else
                              tr("Ningún trabajo con ese nombre.") if text.strip() else tr("Ningún trabajo en esas fechas."))

    def _again(self) -> None:
        if self.isVisible():
            cur = self.list.currentIndex().data(Qt.UserRole)
            at = self.list.verticalScrollBar().value()
            self.fill()
            self.list.verticalScrollBar().setValue(at)
            if cur in self.model.items:
                self.list.setCurrentIndex(self.model.index(self.model.items.index(cur)))

    # ---- abrir y cerrar
    def pop(self, near: QWidget | None = None) -> None:
        self.near = near if isinstance(near, QWidget) else None
        self.e_find.clear()
        self.set_period("all")
        back = K.way_back(self.ctl.shell)
        self.b_back.setVisible(bool(back))
        self.b_back.setText("‹  " + QFontMetrics(self.b_back.font()).elidedText(back, Qt.ElideRight, PANEL_W - 90))
        self.ctl.refresh()
        self.place()
        self.show()
        self.raise_()
        self.e_find.setFocus(Qt.PopupFocusReason)
        b = self.ctl.button()
        if b is not None:
            b.set_open(True)

    def place(self) -> None:
        """Alto fijo: al escribir, el panel no salta."""
        anchor = self.near or self.ctl.button() or self.ctl.shell
        scr = (anchor.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        top = anchor.mapToGlobal(QPoint(0, 0))
        up = self.near is None
        room = (top.y() - scr.top() if up else scr.bottom() - top.y() - anchor.height()) - 16
        if not up and room < 320:                          # el enlace del inicio está abajo del todo
            up, room = True, top.y() - scr.top() - 16
        self.setFixedHeight(max(260, min(room, LIST_H + 170)))
        x = max(scr.left() + 6, min(top.x() + anchor.width() - PANEL_W, scr.right() - PANEL_W - 6))
        self.move(x, top.y() - self.height() - 8 if up else top.y() + anchor.height() + 6)

    def hideEvent(self, e):
        super().hideEvent(e)
        b = self.ctl.button()
        if b is not None:
            b.set_open(False)

    def _go_back(self) -> None:
        self.hide()
        sc = getattr(self.ctl.shell, "shortcuts", None)
        if sc is not None:
            sc.back()

    def _pick(self, i) -> None:
        x = i.data(Qt.UserRole)
        if x is not None and not isinstance(x, str):
            self.ctl.open(x)

    def _first(self) -> None:
        r = next((x for x in self.model.items if not isinstance(x, str)), None)
        if r is not None:
            self.ctl.open(r)

    def eventFilter(self, w, e):
        if e.type() == e.Type.KeyPress:
            k = e.key()
            if w is self.e_find and k == Qt.Key_Down and self.model.items:
                self.list.setFocus()
                self.list.setCurrentIndex(self.model.index(1))
                return True
            if w is self.list and k in (Qt.Key_Return, Qt.Key_Enter):
                self._pick(self.list.currentIndex())
                return True
            if w is self.list and k == Qt.Key_Up and self.list.currentIndex().row() <= 1:
                self.e_find.setFocus()
                return True
        return super().eventFilter(w, e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.hide()
        else:
            super().keyPressEvent(e)

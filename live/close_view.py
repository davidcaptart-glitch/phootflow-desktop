"""«Cerrar el evento» (Qt), lámina 6 (D-221): primero lo que cambiaría; nada pasa hasta aceptarlo. O foto a foto.

El resumen lo calcula `closing.plan` en un hilo (4 s con 500 fotos, 16 s con 2000), con Cancelar. Volver aquí después de
decidir algo solo rehace las cuentas (`closing.refresh`). Lo que llegue después del resumen no cambia lo que se está leyendo:
se dice, y al aceptar se trata como llegado tras cerrar.
"""
from __future__ import annotations

import os

from PySide6.QtCore import QAbstractListModel, QModelIndex, QObject, QRect, QRectF, QRunnable, QSize, Qt, QThread, QThreadPool, Signal
from PySide6.QtGui import QColor, QFontMetrics, QImage, QKeySequence, QPainter, QPainterPath, QPixmap, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QListView, QProgressBar, QPushButton, QScrollArea,
                               QStackedWidget, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

import icons as I
import theme as T
from settings_link import tr
from workspaces import view_kit as VK

from . import closing as K
from . import develop as D
from . import session as L
from .now_view import KEY, NowPage, PhotoView
from .review_view import PROPOSED, TODO
from .ui_kit import LIVE, BigButton, Option, count, font, rgba
from textos import claro
import sistema

EVERY, CHANGE, PROPOSE = "all", "change", "proposed"
WHAT = {K.RESCUE: "se recupera", K.CROP: "el recorte", K.LIGHT: "la luz", K.LOOK: "el color"}
WHY = {"blurry": "movida", "eyes": "ojos cerrados", "repeated": "repetida"}


class PlanThread(QThread):
    step = Signal(int, int)
    ready = Signal(object)
    failed = Signal(str)

    def __init__(self, session, parent=None):
        super().__init__(parent)
        self.session, self.cancel = session, False

    def run(self):
        try:
            p = K.plan(self.session, progress=lambda a, b: self.step.emit(a, b), cancelled=lambda: self.cancel)
        except Exception as e:
            return self.failed.emit(claro(e))
        if p is not None and not self.cancel:
            self.ready.emit(p)


class _Made(QObject):
    done = Signal(object, QImage, str)


class _Render(QRunnable):
    def __init__(self, plan, key: str, aspect: str, side: int, token, to: _Made):
        super().__init__()
        self.a, self.token, self.to = (plan, key, aspect, side), token, to

    def run(self):
        img, why = QImage(), ""
        try:
            a = (K.render(*self.a) * 255 + 0.5).astype("uint8").copy()
            img = QImage(a.data, a.shape[1], a.shape[0], a.shape[1] * 3, QImage.Format_RGB888).copy()
        except Exception as e:                                  # sin la vista se puede decidir igual
            why = claro(e)
        try:
            self.to.done.emit(self.token, img, why)
        except RuntimeError:
            pass


class Pics(QWidget):
    """Las fotos de las que habla una línea: las que quepan, y cuántas más hay."""
    H, W = 132, 176

    def __init__(self, pics: list, total: int):
        super().__init__()
        self.pics, self.total = pics, total
        self.setFixedHeight(self.H)
        self.setAccessibleName(count(total, "foto", "fotos"))

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        n = min(len(self.pics), max(1, (self.width() + 8) // (self.W + 8)))
        for i, pm in enumerate(self.pics[:n]):
            box = QRectF(i * (self.W + 8), 0, self.W, self.H)
            path = QPainterPath()
            path.addRoundedRect(box, 8, 8)
            p.setClipPath(path)
            s = QSize(pm.size()).scaled(box.size().toSize(), Qt.KeepAspectRatioByExpanding)
            p.drawPixmap(QRect(round(box.center().x() - s.width() / 2), round((box.height() - s.height()) * .2), s.width(), s.height()), pm)
            if i == n - 1 and self.total > n:
                veil = QColor(T.INK)
                veil.setAlphaF(.6)
                p.fillRect(box, veil)
                p.setPen(QColor(T.WHITE))
                p.setFont(font(self, 20, True))
                p.drawText(box, Qt.AlignCenter, f"+{self.total - n + 1}")
        p.end()


class Line(QFrame):
    """Una línea del resumen: qué pasaría, por qué, sus fotos y un botón para verlo."""

    def __init__(self, icon: str, color: str, title: str, text: str, button: str = "", fn=None, pics: list = (), total: int = 0):
        super().__init__()
        self.setObjectName("wsCard")
        box = QVBoxLayout(self)
        box.setContentsMargins(18, 16, 16, 16)
        box.setSpacing(14)
        h = QHBoxLayout()
        h.setSpacing(12)
        box.addLayout(h)
        if pics:
            box.addWidget(Pics(list(pics), total))
        pic = QLabel()
        pic.setPixmap(I.pixmap(icon, 22, color))
        h.addWidget(pic, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(3)
        self.title = QLabel(title)
        self.title.setStyleSheet(f"color: {T.TEXT_STRONG}; font-weight: 600; font-size: 12pt;")
        self.title.setWordWrap(True)
        self.text = VK.note(text, "muted")
        col.addWidget(self.title)
        col.addWidget(self.text)
        h.addLayout(col, 1)
        if button:
            self.b = VK.button(button, "ghost")
            self.b.setMinimumHeight(44)
            self.b.clicked.connect(lambda: fn())
            h.addWidget(self.b, 0, Qt.AlignVCenter)


class _Rows(QAbstractListModel):
    def __init__(self):
        super().__init__()
        self.rows: list[dict] = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def data(self, i, role=Qt.DisplayRole):
        if i.isValid():
            r = self.rows[i.row()]
            if role == KEY:
                return r
            if role in (Qt.ToolTipRole, Qt.AccessibleTextRole):
                return f"{r['name']} · {r['sub']}"
        return None

    def set_rows(self, rows: list[dict]) -> None:
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()


class _RowPainter(QStyledItemDelegate):
    def __init__(self, page):
        super().__init__(page)
        self.page = page

    def sizeHint(self, _o, _i):
        return QSize(280, 54)

    def paint(self, p, opt, i):
        r, w = i.data(KEY), self.page
        box = QRectF(opt.rect).adjusted(2, 2, -2, -2)
        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        if opt.state & QStyle.State_Selected:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.SURFACE_3))
            p.drawRoundedRect(box, 8, 8)
            p.fillRect(QRectF(box.x(), box.y() + 6, 3, box.height() - 12), QColor(LIVE))
        elif r["proposed"]:                                     # sin decidir: en ámbar y discontinua
            pen = p.pen()
            pen.setColor(QColor(T.CROSS_WARN))
            pen.setStyle(Qt.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(box, 8, 8)
        p.setOpacity(0.55 if r["fixed"] else 1)
        pic = QRectF(box.x() + 10, box.y() + 6, 56, 38)
        path = QPainterPath()
        path.addRoundedRect(pic, 5, 5)
        p.setClipPath(path)
        p.fillRect(pic, QColor(T.SURFACE_2))
        pm = w.thumb(r)
        if pm is not None:
            s = QSize(pm.size()).scaled(pic.size().toSize(), Qt.KeepAspectRatioByExpanding)
            p.drawPixmap(QRectF(pic.center().x() - s.width() / 2, pic.center().y() - s.height() / 2, s.width(), s.height()).toRect(), pm)
        p.setClipping(False)
        right = box.right() - 10
        if r["fixed"]:
            p.drawPixmap(int(right) - 16, int(box.center().y()) - 8, I.pixmap("lock", 16, T.MUTED))
            right -= 24
        elif r["tag"]:
            f = font(w, 12)
            tw = QFontMetrics(f).horizontalAdvance(r["tag"])
            p.setFont(f)
            p.setPen(QColor(r["color"]))
            p.drawText(QRectF(right - tw, box.y(), tw, box.height()), Qt.AlignVCenter | Qt.AlignRight, r["tag"])
            right -= tw + 8
        x = pic.right() + 10
        for text, px, color, y in ((r["name"], 13, T.TEXT_STRONG, 7), (r["sub"], 11, T.MUTED, 25)):
            f = font(w, px)
            p.setFont(f)
            p.setPen(QColor(color))
            p.drawText(QRectF(x, box.y() + y, right - x, 18), Qt.AlignVCenter | Qt.AlignLeft,
                       QFontMetrics(f).elidedText(text, Qt.ElideRight, int(right - x)))
        p.restore()


class ClosePage(QWidget):
    go = Signal(str)                    # a otra página del espacio
    review = Signal(str)                # a «Revisar», con un filtro
    stay = Signal()                     # «Seguir en directo»
    accepted = Signal(object)           # el Plan ya aplicado: a revelar la entrega
    warn = Signal(str)

    thumb = NowPage.thumb

    def __init__(self):
        super().__init__()
        self.s = self.plan = self.job = None
        self.per: dict[str, str] = {}
        self.filter, self.key, self._again = EVERY, "", False
        self._thumbs: dict = {}
        self._views: dict = {}
        self.made = _Made()
        self.made.done.connect(self._view_ready)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.pool.setExpiryTimeout(-1)                          # siempre el mismo hilo: los detectores son de cada hilo
        self.pages = QStackedWidget()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.pages)
        for w in (self._wait_page(), self._summary_page(), self._one_page()):
            self.pages.addWidget(w)
        for seq, fn in (("Left", lambda: self.step(-1)), ("Right", lambda: self.step(1)),
                        ("P", lambda: self.decide(True)), ("X", lambda: self.decide(False))):
            QShortcut(QKeySequence(seq), self, fn, context=Qt.WidgetWithChildrenShortcut).setAutoRepeat(seq in ("Left", "Right"))
        self.setFocusPolicy(Qt.StrongFocus)

    # ------------------------------------------------------------------ construcción
    def _head(self, title: str, sub: str, buttons: list) -> QHBoxLayout:
        h = QHBoxLayout()
        h.setSpacing(10)
        col = QVBoxLayout()
        col.setSpacing(4)
        t = QLabel(title)
        t.setObjectName("h1")
        col.addWidget(t)
        col.addWidget(VK.note(sub, "muted"))
        h.addLayout(col, 1)
        for b in buttons:
            b.setMinimumHeight(44)
            h.addWidget(b, 0, Qt.AlignTop)
        return h

    def _wait_page(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setAlignment(Qt.AlignCenter)
        self._wait = v
        v.setSpacing(14)
        self.wait_text = QLabel("")
        self.wait_text.setObjectName("h1")
        self.wait_text.setAlignment(Qt.AlignCenter)
        self.wait_text.setWordWrap(True)
        self.wait_sub = VK.note("", "muted")
        self.wait_sub.setAlignment(Qt.AlignCenter)
        self.wait_sub.setFixedWidth(420)                        # centrada, una nota con salto de línea calcula mal su alto y se corta
        self.wait_bar = QProgressBar()
        self.wait_bar.setFixedWidth(420)
        self.b_cancel = VK.button(tr("Cancelar"), "ghost")
        self.b_cancel.setMinimumHeight(44)
        self.b_cancel.clicked.connect(self.cancel)
        for x in (self.wait_text, self.wait_sub, self.wait_bar, self.b_cancel):
            v.addWidget(x, 0, Qt.AlignHCenter)
        return w

    def _summary_page(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        self._sum = v
        v.setSpacing(14)
        stay = VK.button(tr("Seguir en directo"), "ghost", "back")
        stay.clicked.connect(self.stay)
        self.b_each = VK.button(tr("Revisar foto a foto"), "ghost", "review")
        self.b_each.clicked.connect(lambda: self.open_each(EVERY))
        self.b_accept = VK.button(tr("Aceptar todo y cerrar"), "primary")
        self.b_accept.clicked.connect(self.accept)
        v.addLayout(self._head(tr("Cerrar el evento"), tr("Esto es lo que cambiaría. Nada pasa hasta que lo aceptes."),
                               [stay, self.b_each, self.b_accept]))
        self.newer = QFrame()
        self.newer.setObjectName("liveNewer")
        self.newer.setStyleSheet(f"QFrame#liveNewer {{ background: {rgba(T.CROSS_WARN, .12)}; border: 1px solid {T.CROSS_WARN};"
                                 "border-radius: 10px; }")
        h = QHBoxLayout(self.newer)
        h.setContentsMargins(14, 6, 8, 6)
        self.newer_text = QLabel("")
        self.newer_text.setWordWrap(True)
        b = VK.button(tr("Volver a calcular"), "ghost", "refresh")
        b.setMinimumHeight(44)
        b.clicked.connect(self.start)
        h.addWidget(self.newer_text, 1)
        h.addWidget(b)
        self.newer.hide()
        v.addWidget(self.newer)

        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        mid = QVBoxLayout(inner)                                # con poco que decir, centrado en alto
        mid.setContentsMargins(0, 0, 0, 0)
        mid.addStretch(1)
        row = QHBoxLayout()
        mid.addLayout(row)
        mid.addStretch(1)
        row.setSpacing(16)
        self.lines = QVBoxLayout()
        self.lines.setSpacing(8)
        left = QVBoxLayout()
        left.addLayout(self.lines)
        left.addStretch(1)
        row.addLayout(left, 1)
        side = QWidget()
        side.setFixedWidth(340)
        c = QVBoxLayout(side)
        c.setContentsMargins(0, 0, 0, 0)
        c.setSpacing(12)
        box = QFrame()
        box.setObjectName("liveSafe")
        box.setStyleSheet(f"QFrame#liveSafe {{ background: {rgba(T.OK, .08)}; border: 1px solid {T.OK}; border-radius: 12px; }}")
        b = QVBoxLayout(box)
        b.setContentsMargins(14, 12, 14, 12)
        t = QLabel(tr("Lo que has decidido a mano no se toca"))
        t.setStyleSheet(f"color: {T.OK}; font-weight: 600;")
        t.setWordWrap(True)
        self.safe = VK.note("", "muted")
        b.addWidget(t)
        b.addWidget(self.safe)
        c.addWidget(box)
        late = VK.Card(tr("Si llega una foto después de cerrar"))
        late.add(VK.note(tr("La carpeta se sigue mirando {n} min.").format(n=K.WATCH_MINUTES), "muted"))
        self.late_group = QButtonGroup(self)
        self.late: dict[str, Option] = {}
        for k, name, text in ((L.ASK, tr("Avisarme y decidir yo"), tr("Se guarda y se avisa; no se revela ni se entrega sola")),
                              (L.ADD, tr("Añadirlas al evento"), tr("Se revelan solas; para entregarlas, se vuelve a cerrar")),
                              (L.STOP, tr("Dejar de mirar al cerrar"), "")):
            o = self.late[k] = Option(name, text)
            o.setChecked(k == L.ASK)
            self.late_group.addButton(o)
            late.add(o)
        c.addWidget(late)
        c.addStretch(1)
        row.addWidget(side)
        area.setWidget(inner)
        v.addWidget(area, 1)
        return w

    def _one_page(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setSpacing(14)
        back = VK.button(tr("Volver al resumen"), "ghost", "back")
        back.clicked.connect(self.show_summary)
        self.b_apply = VK.button(tr("Aplicar lo marcado y cerrar"), "primary")
        self.b_apply.clicked.connect(self.accept)
        head = self._head(tr("Cerrar el evento · foto a foto"),
                          tr("Lo que cambia en cada una. Lo decidido a mano aparece con candado."), [back, self.b_apply])
        v.addLayout(head)
        row = QHBoxLayout()
        row.setSpacing(0)
        left = QFrame()
        left.setObjectName("filmstrip")
        c = QVBoxLayout(left)
        chips = QHBoxLayout()
        chips.setSpacing(6)
        self.chips: dict[str, QPushButton] = {}
        group = QButtonGroup(self)
        for k in (EVERY, CHANGE, PROPOSE):
            b = QPushButton()
            b.setCheckable(True)
            b.setMinimumHeight(44)
            b.setFocusPolicy(Qt.NoFocus)
            b.setStyleSheet(f"QPushButton {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 10px;"
                            f"color: {T.TEXT}; padding: 0 10px; }}"
                            f"QPushButton:checked {{ background: {LIVE}; border-color: {LIVE}; color: {T.WHITE}; }}"
                            f"QPushButton:disabled {{ color: {T.FAINT}; }}")
            b.clicked.connect(lambda _=False, k=k: self.set_filter(k))
            group.addButton(b)
            chips.addWidget(b)
            self.chips[k] = b
        chips.addStretch(1)
        c.addLayout(chips)
        self.model = _Rows()
        self.list = QListView()
        self.list.setModel(self.model)
        self.list.setItemDelegate(_RowPainter(self))
        self.list.setUniformItemSizes(True)
        self.list.setFrameShape(QFrame.NoFrame)
        self.list.setFocusPolicy(Qt.NoFocus)
        self.list.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.list.setStyleSheet("QListView { background: transparent; border: none; }")
        self.list.setAccessibleName(tr("Las fotos del evento y cómo se entregan"))
        self.list.clicked.connect(lambda i: self.show_key(i.data(KEY)["key"]))
        c.addWidget(self.list, 1)
        row.addWidget(left)
        right = QVBoxLayout()
        right.setSpacing(12)
        two = QHBoxLayout()
        two.setSpacing(12)
        self.a, self.b = PhotoView(), PhotoView()
        two.addWidget(self.a, 1)
        two.addWidget(self.b, 1)
        right.addLayout(two, 1)
        self.about = VK.note("", "muted")
        self.about.setAlignment(Qt.AlignCenter)
        right.addWidget(self.about)
        pick = QHBoxLayout()
        pick.setSpacing(10)
        self.b_live = BigButton(tr("Como se vio en directo"), "eye", "", T.OK, 52)
        self.b_even = BigButton(tr("Igualada con la sesión"), "sync", "", T.OK, 52)
        self.b_live.clicked.connect(lambda: self.choose(K.LIVE))
        self.b_even.clicked.connect(lambda: self.choose(K.SESSION))
        self.b_out = BigButton(tr("Descartar"), "x", "X", T.DANGER, 52, tr("Descartar (X). No se borra ni se mueve nada"))
        self.b_keep = BigButton(tr("Conservar"), "check", "P", T.OK, 52)
        self.b_out.clicked.connect(lambda: self.decide(False))
        self.b_keep.clicked.connect(lambda: self.decide(True))
        pick.addStretch(1)
        for b in (self.b_live, self.b_even, self.b_out, self.b_keep):
            b.setMaximumWidth(270)
            pick.addWidget(b, 4)
        for b in (self.b_live, self.b_even):
            b.setCheckable(True)
        pick.addStretch(1)
        right.addLayout(pick)
        row.addLayout(right, 1)
        v.addLayout(row, 1)
        self._one = v, head, left, right
        self.set_air(None)
        return w

    def set_air(self, m) -> None:
        """Lo que tapa el marco por cada lado: la lista llega a los bordes y lo que se usa se aparta."""
        l, t, r, b = m or (0, 0, 0, 0)
        self._wait.setContentsMargins(l, t, r, b)
        self._sum.setContentsMargins(26 + l, 20 + t, 26 + r, 12 + b)
        v, head, left, right = self._one
        v.setContentsMargins(0, 16 + t, 0, 0)
        head.setContentsMargins(26 + l, 0, 26 + r, 0)
        left.setFixedWidth(330 + l)
        left.layout().setContentsMargins(12 + l, 12, 6, 8 + b)
        right.setContentsMargins(18, 0, 18 + r, 12 + b)

    # ------------------------------------------------------------------ el resumen
    def bind(self, session) -> None:
        """Otro evento (o ninguno). Espera a lo que esté haciendo con el anterior."""
        self._again = False
        if self.job is not None:
            self.job.cancel = True
            self.job.wait()
            self.job = None
        self.pool.clear()
        self.pool.waitForDone()
        self.s, self.plan, self.per, self.key = session, None, {}, ""
        self._thumbs.clear()
        self._views.clear()
        self.late[L.ASK].setChecked(True)

    def enter(self) -> None:
        """Al llegar a la página: el resumen de antes con las cuentas al día, o uno nuevo."""
        if self.s is None:
            return
        if self.plan is None or K.arrived_since(self.plan):
            return self.start()
        self._recount()
        self.show_summary()

    def _recount(self) -> None:
        self.per = K.refresh(self.plan, self.per)

    def start(self) -> None:
        self.plan, self.per = None, {}
        self._views.clear()
        self.pages.setCurrentIndex(0)
        lost = self.s.status()["folder_lost"]
        self.wait_bar.setVisible(not lost)
        self.wait_text.setText(tr("La carpeta no responde") if lost else tr("Preparando el resumen…"))
        self.wait_sub.setText(tr("Para cerrar hace falta la carpeta del evento. Lo ya recibido está a salvo.") if lost else
                              tr("Se repasa el evento entero para igualar las fotos. Lo que llegue mientras tanto espera; no se pierde."))
        self.b_cancel.setText(tr("Volver") if lost else tr("Cancelar"))
        if lost:
            return
        self.wait_bar.setRange(0, 0)
        if self.job is not None:                                # el que se canceló aún no ha soltado el directo
            self._again = True
            return
        job = self.job = PlanThread(self.s, self)
        job.step.connect(self._plan_step)
        job.ready.connect(self._plan_ready)
        job.failed.connect(self._plan_failed)
        job.finished.connect(lambda: self._plan_over(job))
        job.start()

    def cancel(self) -> None:
        self._again = False
        if self.job is not None:
            self.job.cancel = True
        self.go.emit("now")

    def _plan_step(self, a: int, b: int) -> None:
        self.wait_bar.setRange(0, b)
        self.wait_bar.setValue(a)

    def _plan_over(self, job) -> None:
        if self.job is job:
            self.job = None
            if self._again:
                self._again = False
                self.start()

    def _plan_failed(self, why: str) -> None:
        if self.sender() is self.job and not self.job.cancel:
            self.wait_bar.hide()
            self.wait_text.setText(tr("No se ha podido preparar el resumen"))
            self.wait_sub.setText(why + ". " + tr("El directo sigue; no se ha cambiado nada."))
            self.b_cancel.setText(tr("Volver"))

    def _plan_ready(self, p) -> None:
        if self.sender() is self.job and not self.job.cancel:
            self.plan = p
            self._recount()                                     # lo decidido mientras se calculaba
            self.show_summary()

    def tick(self) -> None:
        """El motor avisa: ¿ha llegado algo que este resumen no tiene?"""
        if self.plan is None or self.pages.currentIndex() == 0:
            return
        n = len(K.arrived_since(self.plan))
        self.newer.setVisible(bool(n))
        if n:
            self.newer_text.setText((tr("Ha llegado 1 foto después de este resumen.") if n == 1 else
                                     tr("Han llegado {n} fotos después de este resumen.").format(n=n)) + " " +
                                    (tr("Si cierras ahora, no entra: se trata como llegada después de cerrar.") if n == 1 else
                                     tr("Si cierras ahora, no entran: se tratan como llegadas después de cerrar.")))

    def show_summary(self) -> None:
        p, c = self.plan, self.plan.counts()
        VK.clear_layout(self.lines)

        rows = self.s.listing()

        def line(*a, of: list = ()):
            pics = [x for x in (self.thumb(r) for r in of[:12]) if x is not None]
            self.lines.addWidget(Line(*a, pics=pics, total=len(of)))
        new = [r for r in rows if not r["reviewed"] and r["state"] not in (L.LATE, L.LEFT, L.ASIDE, L.FAILED)]
        out = {os.path.basename(ph.path) for ph in p.photos if ph.keep and not ph.error}
        look = tr("Aspecto: «Igualada con toda la sesión» (o foto a foto, «Como se vio en directo»).")
        if c["changes"]:
            look += " " + (tr("1 se verá algo distinta de como la viste.") if c["changes"] == 1 else
                           tr("{n} se verán algo distintas de como las viste.").format(n=c["changes"]))
            live = sum(self._aspect(x) == K.LIVE for x in p.changes)
            if live:
                look += " " + tr("{n} marcadas «Como se vio en directo».").format(n=live)
        line("image", LIVE, tr("Revelar {n} a tamaño completo").format(n=count(c["deliver"], "foto", "fotos")),
             tr("Las del directo eran provisionales y pequeñas: nunca van en la entrega.") + " " + look + " " +
             tr("Tarda un rato: puedes pararlo, cerrar PhootFlow y seguir otro día."), tr("Ver foto a foto"),
             lambda: self.open_each(CHANGE if c["changes"] else EVERY), of=[r for r in rows if r["key"] in out])
        if c["unseen"]:
            line("eye", T.TEXT, tr("{a} y {b} que no has mirado se entregan").format(
                a=count(c["deliver"] - c["unseen"], "conservada", "conservadas"), b=c["unseen"]),
                tr("Se entregan igual, salvo que las descartes."), tr("Verlas ahora"), lambda: self.review.emit(TODO), of=new)
        if c["proposed"]:
            line("warn", T.CROSS_WARN, count(c["proposed"], "propuesta de descartar sin decidir", "propuestas de descartar sin decidir"),
                 tr("Se quedan como propuestas y se entregan. Puedes verlas ahora o después en Events."), tr("Verlas ahora"),
                 lambda: self.review.emit(PROPOSED), of=[r for r in new if r["proposal"]])
        bad = p.damaged + p.unreadable
        if bad:
            names = ", ".join(bad[:4]) + (tr(" y {n} más").format(n=len(bad) - 4) if len(bad) > 4 else "")
            line("warn", T.DANGER, count(len(bad), "archivo que no se puede leer", "archivos que no se pueden leer"),
                 names + ". " + tr("No se entregan; los originales no se tocan."), tr("Verlos"), lambda: self._reveal(bad[0]))
        if p.missing:
            line("warn", T.DANGER, count(len(p.missing), "foto ya no está en la carpeta", "fotos ya no están en la carpeta"),
                 tr("No se entregan. PhootFlow no las ha movido ni borrado."))
        if c["aside"]:
            line("eye_off", T.MUTED, count(c["aside"], "apartada por quemada o negra", "apartadas por quemadas o negras"),
                 tr("No se entregan, salvo que las conserves en «Revisar»."), tr("Verlas ahora"), lambda: self.review.emit(TODO))
        if c["late"]:
            line("clock", T.CROSS_WARN, count(c["late"], "foto llegó después del cierre anterior",
                                              "fotos llegaron después del cierre anterior"),
                 tr("No entran mientras no las añadas."), tr("Decidir"), lambda: self.go.emit("panel"))
        if c["redo"]:
            line("refresh", T.TEXT, count(c["redo"], "ya entregada se vuelve a revelar", "ya entregadas se vuelven a revelar"),
                 tr("Han cambiado desde el cierre anterior. La nueva sustituye a la de antes en «Editadas»."))
        if self.s.faces.on:
            line("lock", T.TEXT, tr("Se borrarán los datos de caras de este evento"), tr("Lo que haya en «Personas» de Events no cambia."))
        self.safe.setText(tr("{d}, {k}, {f} y {r} a mano o en Studio. El candado protege tu decisión y tus ajustes: todas se "
                             "entregan a tamaño completo, las retocadas con tu retoque.").format(
            d=count(c["discarded"], "descartada", "descartadas"), k=count(c["deliver"] - c["unseen"], "conservada", "conservadas"),
            f=count(sum(r["fav"] for r in rows), "favorita", "favoritas"), r=count(c["locked"], "ajustada", "ajustadas")))
        for b in (self.b_accept, self.b_each, self.b_apply):
            b.setEnabled(bool(c["total"]))
            b.setToolTip("" if c["total"] else tr("Aún no ha llegado ninguna foto"))
        if not c["total"]:
            VK.clear_layout(self.lines)
            line("image", T.MUTED, tr("Todavía no hay fotos que entregar"), tr("Cuando lleguen, vuelve aquí para cerrar el evento."))
        self.pages.setCurrentIndex(1)
        self.tick()
        self.setFocus()

    def _reveal(self, name: str) -> None:
        sistema.reveal(os.path.join(self.s.folder, name))

    # ------------------------------------------------------------------ foto a foto
    def _aspect(self, change: dict) -> str:
        return self.per.get(change["key"], change["aspect"])

    def _each(self) -> list[dict]:
        p, out = self.plan, []
        change = {c["key"]: c for c in p.changes}
        for ph in p.photos:
            k = os.path.basename(ph.path)
            r = {"key": k, "name": ph.name, "change": change.get(k), "proposed": k in p.proposed, "fixed": False, "tag": "",
                 "color": T.MUTED, "gone": not ph.keep or bool(ph.error)}
            if ph.error:
                r.update(sub=tr("No se puede leer"), fixed=True)
            elif not ph.keep:
                r.update(sub=tr("Descartada a mano") if ph.reviewed else tr("Apartada: {why}").format(why=ph.reason), fixed=True)
            elif k in p.locked:
                r.update(sub=tr("Tu retoque, a tamaño completo") if D.retouched(self.s.folder, ph.path)
                         else tr("Ajustada a mano: como la dejaste"), fixed=True)
            elif r["change"]:
                live = self._aspect(r["change"]) == K.LIVE
                r.update(sub=tr("Como en directo") if live else tr("Igualada"), tag=tr("en directo") if live else tr("igualada"),
                         color=T.OK if live else T.MUTED)
            else:
                r.update(sub=tr("Igual que en directo"))
            if r["proposed"]:
                why = WHY.get(L.LiveSession._why_code(p.proposed[k]), p.proposed[k])
                r.update(sub=r["sub"] + " · " + tr("¿descartar? ({why})").format(why=tr(why)), tag=tr("decidir"), color=T.CROSS_WARN)
            out.append(r)
        return out

    def open_each(self, which: str = EVERY) -> None:
        self.pages.setCurrentIndex(2)
        self.set_filter(which)
        self.setFocus()

    def set_filter(self, which: str) -> None:
        self.filter = which
        self._fill()

    def _fill(self) -> None:
        rows = self._each()
        sets = {EVERY: rows, CHANGE: [r for r in rows if r["change"]], PROPOSE: [r for r in rows if r["proposed"]]}
        if not sets[self.filter]:
            self.filter = EVERY
        for k, name in ((EVERY, tr("Todas")), (CHANGE, tr("Cambian")), (PROPOSE, tr("Propuestas"))):
            self.chips[k].setText(f"{name} {len(sets[k])}")
            self.chips[k].setEnabled(bool(sets[k]))
            self.chips[k].setToolTip("" if sets[k] else tr("Al cerrar no cambia ninguna foto") if k == CHANGE else tr("No se propone descartar ninguna"))
            self.chips[k].setChecked(k == self.filter)
        at = max(0, self._row())
        self.model.set_rows(sets[self.filter])
        if self.model.rows:
            keys = [r["key"] for r in self.model.rows]
            self.show_key(self.key if self.key in keys else keys[min(at, len(keys) - 1)])

    def _row(self) -> int:
        return next((i for i, r in enumerate(self.model.rows) if r["key"] == self.key), -1)

    def step(self, by: int) -> None:
        i = self._row() + by
        if self.pages.currentIndex() == 2 and 0 <= i < len(self.model.rows):
            self.show_key(self.model.rows[i]["key"])

    def show_key(self, key: str) -> None:
        self.key = key
        i = self._row()
        r = self.model.rows[i]
        at = self.model.index(i)
        self.list.setCurrentIndex(at)
        self.list.scrollTo(at)
        c = r["change"]
        self.b.setVisible(bool(c))
        for b in (self.b_live, self.b_even):
            b.setVisible(bool(c))
        for b in (self.b_out, self.b_keep):
            b.setVisible(r["proposed"])
        where = f"{r['name']} · " + tr("{i} de {n}").format(i=i + 1, n=len(self.model.rows)) + " · " + tr("← → pasan de foto")
        if c:
            live = self._aspect(c) == K.LIVE
            self.b_live.setChecked(live)
            self.b_even.setChecked(not live)
            self.a.caption, self.b.caption = tr("Como se vio en directo"), tr("Igualada con toda la sesión")
            what = [tr(WHAT[w]) for w in c["what"]]
            self.about.setText(where + " · " + tr("cambia: {what}").format(what=", ".join(what)) + " · " +
                               tr("las dos se entregan a tamaño completo"))
        else:
            self.a.caption = r["sub"]
            self.about.setText(where)
        self.pool.clear()
        for view, aspect in ((self.a, K.LIVE), (self.b, K.SESSION)) if c else ((self.a, ""),):
            token = (id(self.plan), key, aspect)
            pm = self._views.get(token)
            view.message = ""
            view.pm = pm if pm is not None else self._quick(r)
            view.update()
            if pm is None and c:
                side = int(max(self.a.width(), self.a.height(), 400) * self.devicePixelRatioF())
                self.pool.start(_Render(self.plan, key, aspect, side, token, self.made))

    def _quick(self, r: dict) -> QPixmap:
        """Lo que haya ya: el JPG del directo o la miniatura."""
        out = next((x["out"] for x in self.s.listing() if x["key"] == r["key"]), "") if not r["change"] else ""
        pm = QPixmap(out) if out else QPixmap()
        if pm.isNull() and self.s.photos[r["key"]].thumb:
            pm.loadFromData(self.s.photos[r["key"]].thumb)
        return pm

    def _view_ready(self, token, img: QImage, why: str) -> None:
        if self.plan is None or token[0] != id(self.plan):
            return
        if not img.isNull():
            while len(self._views) > 24:
                self._views.pop(next(iter(self._views)))
            self._views[token] = QPixmap.fromImage(img)
        if token[1] == self.key:
            view = self.a if token[2] == K.LIVE else self.b
            if img.isNull():
                view.mark = tr("No se ha podido preparar esta vista")
                view.setToolTip(why)
            else:
                view.mark, view.pm = "", self._views[token]
            view.update()

    def choose(self, aspect: str) -> None:
        self.per[self.key] = aspect
        self._fill()

    def decide(self, keep: bool) -> None:
        r = self.model.rows[self._row()] if self.pages.currentIndex() == 2 and self._row() >= 0 else None
        if not r or not r["proposed"]:
            return
        try:
            self.s.decide(r["key"], keep=keep)
        except OSError as e:
            return self.warn.emit(tr("No se ha podido guardar: {e}").format(e=claro(e)))
        self._recount()
        self._fill()

    # ------------------------------------------------------------------ aceptar
    def accept(self) -> None:
        late = next(k for k, o in self.late.items() if o.isChecked())
        if self.s.status()["folder_lost"]:
            return self.warn.emit(tr("La carpeta no responde. No se ha cerrado nada."))
        self.pool.clear()
        self.pool.waitForDone()
        try:
            self._recount()
            K.accept(self.plan, per=self.per, late=late)
        except OSError as e:
            return self.warn.emit(tr("No se ha podido cerrar: {e}. El evento sigue abierto.").format(e=claro(e)))
        p, self.plan, self.per = self.plan, None, {}
        self.accepted.emit(p)

"""«En directo» (Qt): la última foto grande, las cifras arriba, un solo aviso y la tira «Llegando» (lámina 2 A, D-217)."""
from __future__ import annotations

import os
import time

from PySide6.QtCore import (QAbstractListModel, QModelIndex, QObject, QPoint, QRect, QRectF, QRunnable, QSize, Qt, QThreadPool,
                            QTimer, Signal)
from PySide6.QtGui import QColor, QFontMetrics, QImage, QImageReader, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QListView, QScrollArea, QStyledItemDelegate, QStyle, QVBoxLayout,
                               QWidget)

import icons as I
import theme as T
from assistant_ui import AVOID
from settings_link import tr
from textos import claro

from . import alerts as A
from . import session as L
from .ui_kit import LIVE, AlertBand, BigButton, Figure, ago, font, gb
import sistema

GUARD_MS = 600                  # recién entrada otra foto, un toque a esta velocidad iba para la anterior
KEY = Qt.UserRole + 1
LOW = 700                       # con menos alto de página (un portátil), los botones van a 44 px
FEW = 300                       # con sitio para menos fotos que estas, la fila «Disco» se pone ámbar


class _Loaded(QObject):
    done = Signal(object, QImage)


class _Load(QRunnable):
    """Lee el JPG del directo ya reducido a lo que ocupa en pantalla, fuera del hilo de la ventana."""

    def __init__(self, token, path: str, size: QSize, to: _Loaded):
        super().__init__()
        self.token, self.path, self.size, self.to = token, path, size, to

    def run(self):
        r = QImageReader(self.path)
        full = r.size()
        if full.isValid():
            r.setScaledSize(full.scaled(self.size, Qt.KeepAspectRatio))
        img = r.read()
        try:
            self.to.done.emit(self.token, img)
        except RuntimeError:                                    # la ventana ya se ha cerrado
            pass


class PhotoView(QWidget):
    """La foto grande con su pie. Mientras no está el JPG se ve la miniatura del análisis."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 220)
        self.pm, self.caption, self.message, self.mark = QPixmap(), "", "", ""
        self.shift, self.hint = 0, ("", "")                     # arrastrada con el dedo (en «Revisar»): cuánto y qué hará

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect())
        clip = QPainterPath()
        clip.addRoundedRect(r, 10, 10)
        p.setClipPath(clip)
        p.fillRect(r, QColor(T.BG))
        shown = r
        if self.pm.isNull():
            p.setPen(QColor(T.MUTED))
            p.setFont(font(self, 15))
            p.drawText(r.adjusted(24, 24, -24, -24), Qt.AlignCenter | Qt.TextWordWrap, self.message)
        else:
            s = QSize(self.pm.size()).scaled(self.size(), Qt.KeepAspectRatio)
            at = QRect(QPoint((self.width() - s.width()) // 2 + self.shift, (self.height() - s.height()) // 2), s)
            p.drawPixmap(at, self.pm)
            shown = QRectF(at)                                  # el pie va sobre la foto, no en el hueco de al lado
        for text, top, color in ((self.caption, False, T.WHITE), (self.mark, True, T.CROSS_WARN)):
            if not text:
                continue
            f = font(self, 13, top)
            fm = QFontMetrics(f)
            text = fm.elidedText(text, Qt.ElideRight, int(shown.width()) - 44)
            box = QRectF(shown.x() + 12, shown.y() + 12 if top else shown.bottom() - 40, fm.horizontalAdvance(text) + 20, 28)
            bg = QColor(T.CHROME if top else T.INK)             # bajo la letra blanca, siempre oscuro; bajo la ámbar, el del tema
            bg.setAlphaF(0.78)
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(box, 8, 8)
            p.setPen(QColor(color))
            p.setFont(f)
            p.drawText(box, Qt.AlignCenter, text)
        if self.hint[0]:
            f = font(self, 18, True)
            box = QRectF(0, 0, QFontMetrics(f).horizontalAdvance(self.hint[0]) + 48, 52)
            box.moveCenter(r.center())
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(self.hint[1]))
            p.drawRoundedRect(box, 12, 12)
            p.setPen(QColor(T.CHROME))
            p.setFont(f)
            p.drawText(box, Qt.AlignCenter, self.hint[0])
        p.end()


class ArrivalModel(QAbstractListModel):
    """Lo recibido, lo último primero."""

    def __init__(self):
        super().__init__()
        self.rows: list[dict] = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def data(self, i, role=Qt.DisplayRole):
        if not i.isValid():
            return None
        r = self.rows[i.row()]
        if role == KEY:
            return r
        if role in (Qt.ToolTipRole, Qt.AccessibleTextRole):
            return f"{r['name']} · {state_words(r)}"
        return None

    def set_rows(self, rows: list[dict]) -> None:
        old, new = [r["key"] for r in self.rows], [r["key"] for r in rows]
        if old == new:
            self.rows = rows
            if rows:
                self.dataChanged.emit(self.index(0), self.index(len(rows) - 1))
        elif len(new) > len(old) and new[len(new) - len(old):] == old:       # lo normal: entran por delante
            self.beginInsertRows(QModelIndex(), 0, len(new) - len(old) - 1)
            self.rows = rows
            self.endInsertRows()
            self.dataChanged.emit(self.index(0), self.index(len(rows) - 1))
        else:
            self.beginResetModel()
            self.rows = rows
            self.endResetModel()

    def row_of(self, key: str) -> int:
        return next((i for i, r in enumerate(self.rows) if r["key"] == key), -1)


def state_words(r: dict) -> str:
    if r["reviewed"]:
        return tr("conservada") if r["keep"] else tr("descartada")
    return {L.QUEUED: tr("en cola"), L.WORKING: tr("revelando…"), L.FAILED: tr("no se ha podido revelar"),
            L.ASIDE: tr("apartada: {why}").format(why=r["reason"]), L.LATE: tr("llegó después de cerrar"),
            L.LEFT: tr("fuera del evento"), L.SKIPPED: tr("saltada")}.get(
        r["state"], tr("se propone descartarla: {why}").format(why=r["proposal"]) if r["proposal"] else tr("por revisar"))


class ArrivalDelegate(QStyledItemDelegate):
    W, H = 104, 70

    def __init__(self, page):
        super().__init__(page)
        self.page = page

    def sizeHint(self, _o, _i):
        return QSize(self.W + 8, self.H + 8)

    def paint(self, p, opt, i):
        r = i.data(KEY)
        box = QRectF(opt.rect.x() + 4, opt.rect.y() + 4, self.W, self.H)
        p.save()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(box, 6, 6)
        p.setClipPath(path)
        p.fillRect(box, QColor(T.SURFACE_2))
        pm = self.page.thumb(r)
        if pm is not None:
            s = QSize(pm.size()).scaled(box.size().toSize(), Qt.KeepAspectRatioByExpanding)
            p.drawPixmap(QRectF(box.center().x() - s.width() / 2, box.center().y() - s.height() / 2, s.width(), s.height()).toRect(), pm)
        out = r["reviewed"] and not r["keep"]
        busy = {L.QUEUED: tr("en cola"), L.WORKING: tr("revelando…"), L.FAILED: tr("no se pudo"), L.ASIDE: tr("apartada"),
                L.LATE: tr("tardía"), L.LEFT: tr("fuera")}.get(r["state"], "") if not r["reviewed"] else ""
        if r["state"] in (L.QUEUED, L.WORKING) and r["version"]:
            busy = ""                                           # ya se ve; solo se está rehaciendo
        if busy or out:
            c = QColor(T.INK)
            c.setAlphaF(0.6)
            p.fillRect(box, c)
        if busy:
            p.setFont(font(self.page, 12))
            p.setPen(QColor(T.WHITE))
            p.drawText(box, Qt.AlignCenter, busy)
        elif r["proposal"] and not r["reviewed"]:
            self._tag(p, box, tr("¿descartar?"), T.CROSS_WARN, T.CHROME, right=True)
        elif r["key"] in self.page.fresh and not r["reviewed"]:
            self._tag(p, box, tr("NUEVA"), T.WHITE, LIVE, right=False)
        if r["reviewed"]:
            d = QRectF(box.right() - 21, box.bottom() - 21, 16, 16)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.DANGER if out else T.OK))
            p.drawEllipse(d)
            p.drawPixmap(d.toRect().adjusted(2, 2, -2, -2), I.pixmap("x" if out else "check", 12, T.WHITE if out else T.CHROME))
        if r["fav"]:
            p.drawPixmap(int(box.x()) + 5, int(box.bottom()) - 21, I.pixmap("star", 16, T.SNAP))
        p.setClipping(False)
        if opt.state & QStyle.State_Selected:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(T.TEXT_STRONG), 2))
            p.drawRoundedRect(box.adjusted(-2, -2, 2, 2), 8, 8)
        p.restore()

    def _tag(self, p, box, text, ink, bg, right):
        f = font(self.page, 11, True)
        w = QFontMetrics(f).horizontalAdvance(text) + 10
        r = QRectF(box.right() - w - 5 if right else box.x() + 5, box.y() + 5, w, 17)
        p.setPen(QPen(QColor(ink), 1) if right else Qt.NoPen)
        p.setBrush(QColor(bg))
        p.drawRoundedRect(r, 4, 4)
        p.setFont(f)
        p.setPen(QColor(ink))
        p.drawText(r, Qt.AlignCenter, text)


class NowPage(QWidget):
    """La página. `bind(session)` la conecta; `refresh()` la pone al día (lo llama la vista con cada aviso del motor)."""

    go = Signal(str)            # «event»: ir a cambiar la carpeta o el estilo
    edit = Signal(str)          # «Retocar en Studio»: la ruta de la foto
    decided = Signal()          # se ha decidido o deshecho algo: la sala lo nota ya
    receive = Signal()          # «Recibir fotos»: de la cámara o del móvil
    wall_photo = Signal(str)    # quitar de la pantalla del evento, o volver a poner

    def __init__(self):
        super().__init__()
        self.s = None
        self.key, self.follow, self.swapped = "", True, 0.0
        self.fresh: set[str] = set()                            # llegadas y aún sin ver en grande
        self._known: set[str] = set()
        self._thumbs: dict[tuple, QPixmap] = {}
        self._shown: tuple = ()
        self._said_until = 0.0
        self.clock = time.monotonic
        self.wall = None                                        # `WallPage`: cómo está la pantalla del evento
        self.loaded = _Loaded()
        self.loaded.done.connect(self._image_ready)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self._build()
        self.timer = QTimer(self, interval=1000, timeout=self._second)
        for seq, fn in (("P", lambda: self.decide(keep=True)), ("X", lambda: self.decide(keep=False)), ("F", self.toggle_fav),
                        ("R", self.retouch), ("Left", lambda: self.step(1)), ("Right", lambda: self.step(-1)),
                        ("End", self.go_last), ("Q", self.toggle_wall), ("Space", self.toggle_pause), ("Ctrl+Z", self.undo)):
            q = QShortcut(QKeySequence(seq), self, fn, context=Qt.WidgetWithChildrenShortcut)
            q.setAutoRepeat(seq in ("Left", "Right"))           # dejar la tecla puesta no decide varias fotos
        self.setFocusPolicy(Qt.StrongFocus)

    # ------------------------------------------------------------------ construcción
    def _build(self) -> None:
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.band = AlertBand()
        self.band.action.connect(self._alert_action)
        top = QFrame()
        top.setObjectName("topbar")
        h = QHBoxLayout(top)
        h.setContentsMargins(4, 0, 14, 0)
        h.setSpacing(0)
        self.f_live = Figure("")
        self.f_in = Figure(tr("recibidas"))
        self.f_work = Figure(tr("revelándose"))
        self.f_todo = Figure(tr("por revisar"), T.CROSS_WARN)
        for f in (self.f_live, self.f_in, self.f_work, self.f_todo):
            h.addWidget(f)
        h.addStretch(1)
        self.b_pause = BigButton(tr("Pausar"), "pause", "Espacio", height=48)
        self.b_pause.setSizePolicy(self.b_pause.sizePolicy().Policy.Fixed, self.b_pause.sizePolicy().Policy.Fixed)
        self.b_pause.clicked.connect(self.toggle_pause)
        self.b_receive = BigButton(tr("Recibir fotos"), "camera", height=48, tip=tr("De la cámara por Wi-Fi, o de un móvil con un código"))
        self.b_receive.setSizePolicy(self.b_pause.sizePolicy())
        self.b_receive.clicked.connect(lambda: self.receive.emit())
        h.addWidget(self.b_receive)
        h.addSpacing(8)
        h.addWidget(self.b_pause)
        v.addWidget(top)
        v.addWidget(self.band)

        mid = QHBoxLayout()
        mid.setSpacing(16)
        self.photo = PhotoView()
        mid.addWidget(self.photo, 1)
        side = QWidget()
        c = QVBoxLayout(side)
        c.setContentsMargins(0, 0, 0, 0)
        c.setSpacing(10)
        self.col = c
        self.b_keep = BigButton(tr("Conservar"), "check", "P", T.OK)
        self.b_out = BigButton(tr("Descartar"), "x", "X", T.DANGER, tip=tr("Descartar (X). No se borra ni se mueve nada"))
        self.b_fav = BigButton(tr("Favorita"), "star", "F", T.SNAP, 48)
        self.b_edit = BigButton(tr("Retocar en Studio"), "studio", "R", height=48)
        self.b_keep.clicked.connect(lambda: self.decide(keep=True))
        self.b_out.clicked.connect(lambda: self.decide(keep=False))
        self.b_fav.clicked.connect(self.toggle_fav)
        self.b_edit.clicked.connect(self.retouch)
        for b in (self.b_keep, self.b_out, self.b_fav, self.b_edit):
            c.addWidget(b)
        self.b_wall = BigButton(tr("Quitar de la pantalla"), "eye_off", "Q", height=48,
                                tip=tr("Desaparece al momento de la sala (Q). No la descarta ni la borra"))
        self.b_wall.clicked.connect(self.toggle_wall)
        c.addWidget(self.b_wall)
        self.said = QLabel("")
        self.said.setObjectName("muted")
        self.said.setWordWrap(True)
        c.addWidget(self.said)
        self.b_undo = BigButton(tr("Deshacer"), "undo", "Ctrl+Z", height=44)
        self.b_undo.clicked.connect(self.undo)
        c.addWidget(self.b_undo)
        c.addStretch(1)
        self.b_last = BigButton(tr("Ir a la última"), "refresh", "Fin", LIVE, 48)
        self.b_last.clicked.connect(self.go_last)
        c.addWidget(self.b_last)
        box = QFrame()
        box.setObjectName("wsCard")
        g = QGridLayout(box)
        g.setContentsMargins(12, 10, 12, 10)
        g.setVerticalSpacing(7)
        self.state_grid = g
        self.state: dict[str, QLabel] = {}
        for i, (k, name) in enumerate((("folder", tr("Carpeta")), ("disk", tr("Disco")), ("wall", tr("Pantalla")), ("more", tr("Avisos")))):
            val = QLabel("")
            val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            g.addWidget(QLabel(name), i, 0)
            g.addWidget(val, i, 1)
            self.state[k] = val
        c.addWidget(box)
        c.addStretch(1)                                         # abajo queda sitio para la mascota: no tapa el estado
        self.tall = [(b, b.height()) for b in side.findChildren(BigButton)]
        area = QScrollArea()                                    # en un portátil el estado se ve bajando; los botones, siempre
        area.setWidget(side)
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setFocusPolicy(Qt.NoFocus)
        area.setFixedWidth(236)
        mid.addWidget(area)
        v.addLayout(mid, 1)

        strip = QFrame()
        strip.setObjectName("filmstrip")
        strip.setProperty(AVOID, True)                          # la mascota no tapa las que llegan
        sh = QHBoxLayout(strip)
        sh.setSpacing(8)
        cap = QLabel(tr("Llegando"))
        cap.setObjectName("meta")
        sh.addWidget(cap)
        self.model = ArrivalModel()
        self.list = QListView()
        self.list.setModel(self.model)
        self.list.setItemDelegate(ArrivalDelegate(self))
        self.list.setFlow(QListView.LeftToRight)
        self.list.setWrapping(False)
        self.list.setUniformItemSizes(True)
        self.list.setFrameShape(QFrame.NoFrame)
        self.list.setHorizontalScrollMode(QListView.ScrollPerPixel)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setFocusPolicy(Qt.NoFocus)
        self.list.setMouseTracking(True)
        self.list.setAccessibleName(tr("Fotos que han llegado, la última primero"))
        self.list.setStyleSheet("QListView { background: transparent; border: none; }")
        self.list.clicked.connect(lambda i: self.show_key(i.data(KEY)["key"]))
        sh.addWidget(self.list, 1)
        v.addWidget(strip)
        self._edges(top, 64, (4, 14), mid, (18, 16, 18, 10), strip, 96, (18, 10))

    # ------------------------------------------------------------------ hasta los bordes
    def _edges(self, *parts) -> None:
        self._parts = parts
        self.set_air(None)

    def set_air(self, m) -> None:
        """Lo que tapa el marco por cada lado (izquierda, arriba, derecha, abajo): los fondos llegan a los bordes y lo que se usa se aparta."""
        l, t, r, b = m or (0, 0, 0, 0)
        top, high, sides, mid, room, strip, tall, ends = self._parts
        top.setFixedHeight(high + t)
        top.layout().setContentsMargins(sides[0] + l, t, sides[1] + r, 0)
        self.band.layout().setContentsMargins(16 + l, 4, 12 + r, 4)
        mid.setContentsMargins(room[0] + l, room[1], room[2] + r, room[3])
        strip.setFixedHeight(tall + b)
        strip.layout().setContentsMargins(ends[0] + l, 0, ends[1] + r, b)
        self._fit()
        QTimer.singleShot(150, self, self._show_photo)

    # ------------------------------------------------------------------ sesión
    def bind(self, session) -> None:
        self.s = session
        self.key, self.follow, self._shown = "", True, ()
        self._thumbs.clear()
        self.fresh.clear()
        self._known = {r["key"] for r in session.listing()} if session else set()     # lo de antes no es nuevo
        self.said.setText("")
        self.photo.pm, self.photo.caption, self.photo.mark = QPixmap(), "", ""
        self.timer.start() if session else self.timer.stop()
        self.refresh()

    def refresh(self) -> None:
        if self.s is None:
            self.model.set_rows([])
            self.band.clear()
            return
        rows = sorted(self.s.listing(), key=lambda r: -r["seq"])    # por llegada: dos cámaras pueden no ir a la misma hora
        now = {r["key"] for r in rows}
        self.fresh = (self.fresh | (now - self._known)) & now
        self._known = now
        bar, was = self.list.horizontalScrollBar(), len(self.model.rows)
        at = bar.value()
        self.model.set_rows(rows)
        if self.follow:
            last = next((r["key"] for r in rows if r["version"]), "")
            if last and last != self.key:
                self._set_key(last, auto=bool(self.key))
        elif self.key not in now:                               # se ha unido a su RAW o ya no está
            self.follow, self.key = True, ""
            return self.refresh()
        if at and len(rows) > was:                              # quien mira hacia atrás no pierde el sitio
            self.list.doItemsLayout()
            bar.setValue(at + (len(rows) - was) * (ArrivalDelegate.W + 8))
        self._show_photo()
        self._second()

    def row(self) -> dict | None:
        i = self.model.row_of(self.key)
        return self.model.rows[i] if i >= 0 else None

    def _second(self) -> None:
        """Cifras, edades y el aviso: una vez por segundo aunque no pase nada."""
        if self.s is None or not self.isVisible():
            return
        st = self.s.status()
        idle = st["paused"] or bool(st["hold"])
        self.f_live.value.setText("● " + (tr("En pausa") if st["paused"] else tr("Parado") if st["hold"] or st["folder_lost"]
                                          else tr("Cerrado") if st["closed"] else tr("En directo")))
        self.f_live.tint(T.MUTED if idle or st["closed"] else LIVE, 15)
        self.f_live.label.setText(tr("última foto {t}").format(t=ago(st["last_age"])) if st["last_age"] is not None
                                  else tr("esperando la primera foto"))
        self.f_in.value.setText(str(st["photos"]))
        self.f_in.label.setText(tr("recibida") if st["photos"] == 1 else tr("recibidas"))
        self.f_work.value.setText(str(st[L.QUEUED] + st[L.WORKING]))
        self.f_todo.value.setText(str(st["to_review"]))
        stuck = bool(st["folder_lost"] or st["hold"])           # parado por una causa: «Pausar» lo contradiría
        self.b_pause.set_look(*((tr("Seguir"), "play") if st["paused"] else (tr("Reintentar"), "refresh") if stuck
                                else (tr("Pausar"), "pause")))
        self.b_pause.setToolTip(tr("Volver a mirar ya la carpeta y el disco (Espacio)") if stuck and not st["paused"]
                                else self.b_pause.text() + " (" + tr("Espacio") + ")")
        self.b_pause.setVisible(not st["closed"] or st["paused"])
        lost = bool(st["folder_lost"])
        self._state("folder", tr("no responde") if lost else tr("bien"), T.DANGER if lost else T.OK)
        few = st["room_for"] is not None and st["room_for"] < FEW
        self._state("disk", gb(st["free"]) + (" · " + tr("~{n} fotos").format(n=st["room_for"]) if few else ""),
                    T.DANGER if st["hold"] else T.CROSS_WARN if few else T.MUTED)
        if self.wall is not None:
            self._state("wall", *self.wall.summary())
        a = st["alert"]
        more = max(0, sum(not n["seen"] for n in self.s.notices) - (1 if a and a["id"] else 0))
        self._state("more", tr("{n} más").format(n=more) if more else tr("ninguno más") if a else tr("ninguno"), T.MUTED)
        if a:
            self.alert = a
            self.band.show_alert(*A.words(a, st))
        else:
            self.band.clear()
        self.b_undo.setEnabled(self.s.can_undo())
        if self.said.text() and self.clock() > self._said_until:
            self.said.setText("")
        self._caption()

    def _state(self, key: str, text: str, color: str) -> None:
        self.state[key].setText(text)
        self.state[key].setStyleSheet(f"color: {color};")

    # ------------------------------------------------------------------ la foto grande
    def _set_key(self, key: str, auto: bool = False) -> None:
        self.key = key
        self.fresh.discard(key)
        if auto:
            self.swapped = self.clock()
        i = self.model.row_of(key)
        if i >= 0:
            self.list.setCurrentIndex(self.model.index(i))
            if not auto:
                self.list.scrollTo(self.model.index(i))

    def show_key(self, key: str) -> None:
        """Mirar esta. Solo mueve; si es la última, se sigue a las que lleguen."""
        self._set_key(key)
        last = next((r["key"] for r in self.model.rows if r["version"]), "")
        self.follow = key == last
        self.swapped = 0.0
        self._show_photo()
        self._second()

    def step(self, by: int) -> None:
        """← una anterior, → una más nueva."""
        i = self.model.row_of(self.key)
        if i >= 0 and 0 <= i + by < len(self.model.rows):
            self.show_key(self.model.rows[i + by]["key"])

    def go_last(self) -> None:
        self.follow = True
        self.swapped = 0.0
        last = next((r["key"] for r in self.model.rows if r["version"]), "")
        if last:
            self.show_key(last)

    def thumb(self, r: dict) -> QPixmap | None:
        ph = self.s.photos.get(r["key"]) if self.s else None
        if ph is None or not ph.thumb:
            return None
        k = (r["key"], hash(ph.thumb))
        if k not in self._thumbs:
            if len(self._thumbs) > 400:                         # las que se ven y sus vecinas: con 2000 no crece
                self._thumbs.clear()
            pm = QPixmap()
            pm.loadFromData(ph.thumb)
            self._thumbs[k] = pm.scaledToHeight(140, Qt.SmoothTransformation) if pm.height() > 140 else pm
        return self._thumbs[k]

    def _show_photo(self) -> None:
        r = self.row()
        ok = bool(r) and r["state"] not in (L.LATE, L.LEFT)
        for b in (self.b_keep, self.b_out, self.b_fav, self.b_edit):
            b.setEnabled(ok)
        for b, on in ((self.b_keep, ok and r["reviewed"] and r["keep"]), (self.b_out, ok and r["reviewed"] and not r["keep"]),
                      (self.b_fav, ok and r["fav"])):
            b.setCheckable(True)
            b.setChecked(bool(on))
        self.b_last.setVisible(bool(r) and not self.follow)
        self._wall_button()
        if not r:
            self.photo.message = tr("Todo listo. La primera foto que llegue a la carpeta aparecerá aquí.")
            self.photo.pm = QPixmap()
            self._caption()
            self.photo.update()
            return
        want = (r["key"], r["version"], self.photo.size() * self.devicePixelRatioF())
        if want != self._shown:
            same = self._shown[:1] == want[:1]
            self._shown = want
            if not same:                                        # la miniatura al momento; la grande, en cuanto se lea
                pm = QPixmap()
                ph = self.s.photos.get(r["key"])
                if ph is not None and ph.thumb:
                    pm.loadFromData(ph.thumb)
                self.photo.pm = pm
            self.photo.message = state_words(r)
            if r["out"]:
                self.pool.clear()
                self.pool.start(_Load(want, r["out"], want[2], self.loaded))
        self._caption()
        self.photo.update()

    def _wall_button(self) -> None:
        if not hasattr(self, "b_wall"):                         # «Revisar» no la tiene: se quita desde «En directo»
            return
        role = self.wall.role(self.key) if self.wall is not None else ""
        self.b_wall.setVisible(bool(role))
        self.b_wall.set_look(*((tr("Volver a ponerla"), "eye") if role == "hidden" else (tr("Quitar de la pantalla"), "eye_off")))

    def toggle_wall(self) -> None:
        role = self.wall.role(self.key) if self.wall is not None else ""
        if role and hasattr(self, "b_wall") and not self._just_swapped():
            self.wall_photo.emit(self.key)
            self._tell(self.row()["name"] + ": " + (tr("vuelve a la pantalla") if role == "hidden" else
                                                    tr("quitada de la pantalla. Sigue conservada")))
            self._wall_button()

    def _image_ready(self, token, img: QImage) -> None:
        if token == self._shown and not img.isNull():
            self.photo.pm = QPixmap.fromImage(img)
            self.photo.update()

    def _caption(self) -> None:
        r = self.row()
        if not r:
            self.photo.caption = self.photo.mark = ""
            return
        style = getattr(self.s, "style_label", "") or tr("estilo básico")
        bits = [r["name"], state_words(r)]
        if r["version"] and not r["reviewed"]:
            bits[1] = tr("versión rápida con «{s}»").format(s=style)
        new = (bits[0] + " · " + bits[1], tr("¿Descartar? {why}").format(why=r["proposal"]) if r["proposal"] and not r["reviewed"] else "")
        if new != (self.photo.caption, self.photo.mark):
            self.photo.caption, self.photo.mark = new
            self.photo.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()
        QTimer.singleShot(150, self, self._show_photo)

    def _fit(self) -> None:
        low = self.height() - self._parts[0].height() - self._parts[5].height() < LOW - 176      # sin la barra de arriba ni la tira
        if hasattr(self, "tall"):
            for b, h in self.tall:
                b.setFixedHeight(44 if low else h)
            self.col.setSpacing(6 if low else 10)
            self.state_grid.setContentsMargins(12, 10, 52 if low else 12, 10)      # sin sitio debajo, la mascota se queda a su derecha
        else:                                                   # «Revisar»: las teclas ya van en cada botón; el alto, para la foto
            self.tip.setVisible(not low)

    def showEvent(self, e):
        super().showEvent(e)
        self.setFocus()
        QTimer.singleShot(0, self, self.refresh)

    # ------------------------------------------------------------------ decidir
    def _tell(self, text: str) -> None:
        self.said.setText(text)
        self._said_until = self.clock() + 6

    def _just_swapped(self) -> bool:
        """Acaba de entrar otra foto: ese toque iba para la anterior. No se decide sobre una que no has mirado."""
        if self.swapped and (self.clock() - self.swapped) * 1000 < GUARD_MS:
            self._tell(tr("Acaba de entrar otra foto: pulsa otra vez si es para esta."))
            return True
        return False

    def decide(self, **kw) -> bool:
        r = self.row()
        if not r or not self.b_keep.isEnabled() or self._just_swapped():
            self._show_photo()
            return False
        try:
            self.s.decide(r["key"], **kw)
        except OSError as e:
            self._tell(tr("No se ha podido guardar: {e}").format(e=claro(e)))
            self.refresh()
            return False
        self.decided.emit()
        name = r["name"]
        self._tell(name + ": " + (tr("favorita") if kw.get("fav") else tr("ya no es favorita") if "fav" in kw
                                  else tr("conservada") if kw["keep"] else tr("descartada. No se borra nada")))
        self.refresh()
        return True

    def toggle_fav(self) -> None:
        r = self.row()
        if r:
            self.decide(fav=not r["fav"])

    def undo(self) -> None:
        if self.s is None:
            return
        try:
            key = self.s.undo()
        except OSError as e:
            return self._tell(tr("No se ha podido deshacer: {e}").format(e=claro(e)))
        self.decided.emit()
        self.refresh()
        if key:
            self._tell(tr("Deshecho: {n}").format(n=self.s.photos[key].name))
            self.show_key(key)

    def retouch(self) -> None:
        r = self.row()
        if r and self.b_edit.isEnabled() and not self._just_swapped():
            self.edit.emit(self.s.photos[r["key"]].path)

    def toggle_pause(self) -> None:
        if self.s is None:
            return
        st = self.s.status()
        if st["paused"]:
            self.s.resume()
        elif st["folder_lost"] or st["hold"]:
            self._alert_action("check")
        elif not st["closed"]:
            self.s.pause()
        self._second()

    # ------------------------------------------------------------------ el aviso
    def _alert_action(self, what: str) -> None:
        a, s = self.s.alert() if what == "check" and self.s else self.alert, self.s
        if s is None or not a:
            return
        path = os.path.join(s.folder, os.path.basename((a.get("data") or {}).get("file") or a.get("about") or ""))
        if what == "resume":
            s.resume()
        elif what == "check":
            s.poke()
            self._tell(tr("Mirando la carpeta…"))
        elif what in ("folder", "style"):
            self.go.emit("event")
        elif what == "free":
            sistema.open_storage_settings()                     # qué borrar lo decide la persona
        elif what == "show" and os.path.exists(path):
            sistema.reveal(path)
        elif what == "retry":
            s.retry([a["about"]])
        elif what == "add_late":
            s.add_late()
        elif what == "leave_late":
            s.leave_out()
        if what in ("ack", "style", "retry") and a["id"]:
            s.ack(a["id"])
        self.refresh()

"""La forma de los módulos del entorno Video (D-493, D-503): el trabajo a toda ventana y, encima, los grupos. `Room` pone lo que es igual en todos
(grupos, panel, línea de tiempo, avisos, deshacer, guardar, abrir y cerrar) y cada módulo, lo suyo (`video.view`, `motion.view`).

Lo que pone el módulo: `TASKS`, `PARTS`, `SAMPLES`, `PANELS`, `STORE`, `EDITOR`, `M` (su modelo), los nombres, y `has`, `press`, `_begin`, `_changed`, `_sync`,
`_ask`, `fill_name`, `open_doc`. Con el marco, sus grupos los sustituye `video_frame.VideoDeck`."""
from __future__ import annotations

import os

from PySide6.QtCore import QPointF, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QInputDialog, QLabel, QMenu, QMessageBox, QPushButton, QSlider, QStackedWidget, QVBoxLayout, QWidget

import shell_buttons as B
import shell_frame as SF
import shell_frame_tasks as FT
import theme as T
from video.model import VideoError
from video.stage import Full

TONE = B.color_of("video", "PF-VID")               # Video, azules (D-503)
GAP, TOP = SF.EDGE_GAP, 76
FULL = "⚠  No se puede guardar {}: comprueba el espacio del disco."


def _tone(b, tone: str = TONE) -> None:
    b._color = tone
    if hasattr(b, "_ink"):
        b._ink = B.ink_of(tone)


@T.picture
def _step_icon(way: int) -> QPixmap:
    """Una imagen atrás (-1) o adelante (1): triángulo y raya."""
    pm = QPixmap(38, 38)
    pm.setDevicePixelRatio(2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(9.5, 9.5)
    p.scale(way, 1)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(T.TEXT_STRONG))
    p.drawPolygon([QPointF(-4, -5.5), QPointF(4, 0), QPointF(-4, 5.5)])
    p.drawRect(-7, -5, 2, 11)
    p.end()
    return pm


class Row(QWidget):
    """Un mando: nombre, cifra y barra. `live` mientras se mueve y `done` al soltar; doble clic, a su valor de partida."""
    live, done = Signal(int), Signal()

    def __init__(self, name: str, lo: int, hi: int, start: int = 0, unit=lambda v: f"{v:+d}" if v else "0"):
        super().__init__()
        self.start, self.unit = start, unit
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 2, 6, 2)
        v.setSpacing(0)
        h = QHBoxLayout()
        self.num = QLabel()
        self.num.setObjectName("vNum")
        h.addWidget(QLabel(name), 1)
        h.addWidget(self.num)
        v.addLayout(h)
        self.bar = QSlider(Qt.Horizontal)
        self.bar.setRange(lo, hi)
        self.bar.setAccessibleName(name)
        self.bar.setMinimumHeight(22)
        self.bar.valueChanged.connect(self._moved)
        self.bar.sliderReleased.connect(self.done)
        self.bar.installEventFilter(self)
        v.addWidget(self.bar)
        self.quiet = False
        self.set(start)

    def set(self, x: int) -> None:
        self.quiet = True
        self.bar.setValue(int(x))
        self.num.setText(self.unit(self.bar.value()))
        self.quiet = False

    def _moved(self, x: int) -> None:
        self.num.setText(self.unit(x))
        if not self.quiet:
            self.live.emit(x)
            if not self.bar.isSliderDown():
                self.done.emit()

    def eventFilter(self, _w, e):
        if e.type() == e.Type.MouseButtonDblClick:
            self.bar.setSliderDown(False)
            self.bar.setValue(self.start)
            return True
        if e.type() == e.Type.ShortcutOverride and e.key() in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Home, Qt.Key_End):
            e.accept()                                # con el mando enfocado, las flechas son suyas
            return True
        if e.type() == e.Type.Wheel:                  # la rueda desplaza, no cambia valores sin querer
            e.ignore()
            return True
        return False


class _Page(QWidget):
    """Una página del panel: pide alto solo si es la que se ve."""

    def __init__(self, stack):
        super().__init__()
        self.of = stack

    def heightForWidth(self, w: int) -> int:
        return super().heightForWidth(w) if self.of.currentWidget() is self else 0


def _secs(v: int) -> str:
    return f"{v / 10:.1f} s".replace(".", ",")


class Room(QWidget):
    closed = Signal()
    renamed = Signal()                    # otro documento abierto, u otro nombre
    mc = None                             # los mandos del marco (`video_frame.VideoDeck`), cuando los pone el programa
    marco_flota = False
    gone = False
    TONE = TONE                           # el color del módulo (CINEMATICS pone el suyo)
    PARTS: tuple = ()
    starters: list = []                   # los otros botones del inicio
    SAMPLES: dict = {}
    open_page, part, pick, full = "", "", None, None
    _said, _told = None, None

    def has(self) -> bool:
        """¿Hay algo que ver?"""
        raise NotImplementedError

    def tone(self) -> str:
        return self.TONE

    def _css(self) -> str:
        text = T.ui_css(T.UI_TEXT)
        return FT.css(self.TONE) + f"""
QWidget#videoView {{ background: {T.BG}; }}
QLabel {{ {text} color: {T.TEXT_STRONG}; font-size: 15px; background: transparent; }}
QLabel#vSoft {{ color: {T.TEXT_SOFT}; font-size: 14px; }}
QLabel#vClock {{ font-size: 15px; font-weight: 600; }}
QWidget#mcPanel QLabel#vNum {{ font-weight: 600; }}
QWidget#mcPanel QLabel#vSec {{ {T.ui_css(T.UI_TITLE)} color: {T.TEXT_SOFT}; padding-top: 10px; }}
QWidget#mcPanel QComboBox {{ min-height: 32px; border: 1px solid {T.SURFACE_3}; border-radius: 9px; background: {T.SURFACE_3}; padding: 0 10px; color: {T.TEXT_STRONG}; }}
QComboBox QAbstractItemView {{ background: {T.SURFACE_2}; color: {T.TEXT_STRONG}; selection-background-color: {T.SURFACE_4}; }}
QComboBox QAbstractItemView::item {{ min-height: 28px; padding: 0 8px; }}
QComboBox QAbstractItemView::item:selected {{ background: {T.SURFACE_4}; border: 0; color: {T.TEXT_STRONG}; }}
QComboBox {{ combobox-popup: 0; }}
QPlainTextEdit {{ {text} font-size: 15px; border: 1px solid {T.EDGE_HOVER}; border-radius: 9px; background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; padding: 6px;
    selection-background-color: {self.TONE}; selection-color: {T.INK}; }}
QPlainTextEdit:focus {{ border-color: {self.TONE}; }}
QSlider::groove:horizontal {{ height: 4px; background: {T.EDGE}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {self.TONE}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; background: {T.TEXT_STRONG}; }}
QSlider:focus {{ border: 1px solid {T.EDGE_HOVER}; border-radius: 6px; }}
QMenu {{ {text} font-size: 14px; background: {T.SURFACE_2}; color: {T.TEXT_STRONG}; border: 1px solid {T.EDGE_HOVER}; }}
QMenu::item {{ padding: 7px 22px; }} QMenu::item:selected {{ background: {T.SURFACE_4}; }} QMenu::item:disabled {{ color: {T.MUTED}; }}
"""

    # ------------------------------------------------------------- montar
    def _groups(self) -> None:
        name, export = self.HEAD
        self.b_name = self._frame_button(self._name_menu, "", "", name, arrow=True, weight=600)
        self.b_export = self._frame_button(self.export, "Exportar", "export", export, primary=True)
        self.left = self._group("Lo abierto", self.b_name)
        self.right = self._group("Exportar", self.b_export)
        self.b_undo = self._frame_button(self.undo, "", "undo", "Deshacer (Ctrl+Z)")
        self.b_redo = self._frame_button(self.redo, "", "redo", "Rehacer (Ctrl+Y)")
        self.low = self._group("Deshacer", self.b_undo, self.b_redo)
        self.b_play = self._frame_button(self.player.toggle, "", "play", "Ver o parar (Espacio)", name="Ver")
        self.b_back = self._frame_button(lambda: self.step(-1), "", _step_icon(-1), "Una imagen atrás (←)")
        self.b_next = self._frame_button(lambda: self.step(1), "", _step_icon(1), "Una imagen adelante (→)")
        self.b_full = self._frame_button(self.full_screen, "", "expand", "Ver a pantalla completa (F)")
        self.l_time = QLabel()
        self.l_time.setObjectName("vClock")
        self.line = SF.Group(self, "Línea de tiempo")
        self.line.cut = 14
        v = QVBoxLayout(self.line)
        v.setContentsMargins(5, 5, 5, 5)
        head = QHBoxLayout()                           # los mandos de ver, en el centro
        head.setContentsMargins(10, 0, 0, 0)
        head.setSpacing(2)
        side = QWidget()
        q = QHBoxLayout(side)
        q.setContentsMargins(0, 0, 0, 0)
        self.l_busy = QLabel()
        self.l_busy.setObjectName("vSoft")
        q.addStretch(1)
        q.addWidget(self.l_busy)
        q.addWidget(self.b_full)
        head.addWidget(self.l_time, 1)
        for b in (self.b_back, self.b_play, self.b_next):
            head.addWidget(b)
        head.addWidget(side, 1)
        v.setSpacing(2)
        v.addLayout(head)
        v.addWidget(self.tl, 1)
        self.bar = SF.Group(self, "Tareas")
        self.bar.cut, self.bar.square = 18, True
        h = QHBoxLayout(self.bar)
        h.setContentsMargins(6, 6, 7, 7)
        h.setSpacing(0)
        self.bt: dict[str, FT.Task] = {}
        for s in self.TASKS:
            if s is None:
                h.addWidget(SF._line(True, 30))
                continue
            b = self.bt[s[0]] = FT.Task(s[1], "", None, s[2], samples=[(s[1], x) for x in self.SAMPLES.get(s[0], ())])
            _tone(b, self.TONE)
            b.setAccessibleName(s[1])
            b.clicked.connect(lambda _=False, k=s[0]: self.press(k))
            h.addWidget(b)
        if self.PARTS:
            self.pick = SF.Group(self, "Parte de la barra de tareas")
            self.pick.cut, self.pick.square = 14, True
            h = QHBoxLayout(self.pick)
            h.setContentsMargins(5, 0, 5, 0)
            h.setSpacing(0)
            self.picks = {}
            for k, word, _t in self.PARTS:
                b = self.picks[k] = B.WordButton(word)
                _tone(b, self.TONE)
                b.clicked.connect(lambda _=False, k=k: self.set_part(k))
                h.addWidget(b)
        self.notice = SF.Group(self, "Aviso")
        h = QHBoxLayout(self.notice)
        h.setContentsMargins(16, 0, 6, 0)
        h.setSpacing(10)
        self.l_notice = QLabel()
        self.b_notice = B.FrameButton("")
        self.b_notice.clicked.connect(lambda _=False: self._notice_do())
        self.b_later = B.FrameButton("Ahora no")
        self.b_later.clicked.connect(lambda _=False: self._notice_later())
        self.b_later.hide()
        h.addWidget(self.l_notice, 1)
        h.addWidget(self.b_later)
        h.addWidget(self.b_notice)
        self.notice.setFixedHeight(46)
        self._notice_do = self._notice_later = lambda: None
        self.start = QWidget(self)
        v = QVBoxLayout(self.start)
        v.setSpacing(10)
        v.addStretch(1)
        self._begin(v)
        v.addStretch(1)
        for g in (self.left, self.right, self.low, self.line, self.bar, self.pick):
            if g is not None:
                g.show()

    def _begin(self, v: QVBoxLayout) -> None:
        """Lo que se ve al centro cuando no hay nada."""

    def _begin_text(self, v: QVBoxLayout, title: str, text: str, word: str, go) -> B.WordButton:
        a, b, c = QLabel(title), QLabel(text), B.WordButton(word)
        a.setStyleSheet(f"{T.ui_css(T.UI_TITLE)} font-size: 26px; font-weight: 600;")
        b.setObjectName("vSoft")
        _tone(c, self.TONE)
        c.set_on(True)
        c.clicked.connect(lambda _=False: go())
        for w in (a, b, c):
            v.addWidget(w, 0, Qt.AlignHCenter)
        return c

    def _panel(self) -> None:
        self.panel = SF.Group(self, "Ajustes")
        self.panel.cut = 18
        self.panel.setObjectName("mcPanel")
        v = QVBoxLayout(self.panel)
        v.setContentsMargins(15, 11, 9, 16)
        h = QHBoxLayout()
        self.p_title = QLabel()
        self.p_title.setObjectName("mcPTitle")
        shut = QPushButton("×")
        shut.setObjectName("mcSmall")
        shut.setAccessibleName("Cerrar el panel")
        shut.clicked.connect(lambda: self.show_page(""))
        h.addWidget(self.p_title, 1)
        h.addWidget(shut)
        v.addLayout(h)
        self.stack = QStackedWidget()
        v.addWidget(self.stack, 1)
        self.rows: dict[str, Row] = {}
        self.page: dict[str, QWidget] = {}

    def _page(self, key: str) -> QVBoxLayout:
        w = self.page[key] = _Page(self.stack)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(6)
        self.stack.addWidget(w)
        return lay

    @staticmethod
    def _section(lay, text: str) -> QLabel:
        q = QLabel(text)
        q.setObjectName("vSec")
        lay.addWidget(q)
        return q

    hist = property(lambda self: self.ed.history)

    @property
    def doc(self) -> dict:
        return self.ed.doc

    def _group(self, name: str, *buttons) -> SF.Group:
        g = SF.Group(self, name)
        h = QHBoxLayout(g)
        h.setContentsMargins(6, 0, 6, 0)
        h.setSpacing(2)
        for b in buttons:
            h.addWidget(b)
        g.setFixedHeight(46)
        return g

    def _frame_button(self, fn, *a, **k) -> B.FrameButton:
        b = B.FrameButton(*a, **k)
        _tone(b, self.TONE)
        b.clicked.connect(lambda _=False: fn())
        return b

    @staticmethod
    def _put_keys(w, keys: dict) -> None:
        for k, fn in keys.items():
            s = QShortcut(QKeySequence(k), w)
            s.setContext(Qt.WidgetWithChildrenShortcut)
            s.activated.connect(fn)

    def canvas(self) -> QRect:
        """Lo que queda para el vídeo: nunca debajo de un grupo."""
        if self.mc is not None:
            return self.mc.free
        right = self.width() - GAP - (self.panel.width() + 14 if self.panel.isVisibleTo(self) else 0)
        left = GAP + self.lay_side(QRect(GAP, TOP, right - GAP, self.line.y() - TOP - 14))
        return QRect(left, TOP, right - left, self.line.y() - TOP - 14)

    def lay_side(self, r: QRect) -> int:
        """La columna de la izquierda, si el módulo tiene, dentro de `r`; devuelve lo que ocupa de ancho."""
        return 0

    def lay_picture(self, r: QRect) -> None:
        """El vídeo (o el inicio), en su hueco."""
        self.start.setGeometry(r)
        moved = self.stage.geometry() != r
        self.stage.setGeometry(r)
        self.stage.setVisible(self.has())
        if moved:
            self._ask()

    def resizeEvent(self, _e=None):
        if self.mc is not None:
            self.mc.place()
            self.update()
            return
        w, h = self.width(), self.height()
        for g in (self.left, self.right, self.low, self.bar, self.notice):
            g.layout().activate()
        if self.pick is not None:
            self.pick.layout().activate()
            pw = self.pick.layout().sizeHint().width()
            self.pick.setGeometry((w - pw) // 2, GAP, pw, 46)
        self.left.setGeometry(GAP, GAP, self.left.layout().sizeHint().width(), 46)
        rw = self.right.layout().sizeHint().width()
        self.right.setGeometry(w - GAP - rw, GAP, rw, 46)
        low = self.low.layout().sizeHint().width()
        self.low.setGeometry(GAP, h - GAP - 46, low, 46)
        bw = self.bar.layout().sizeHint().width()
        a, b = GAP + low + 12, w - GAP
        up = 0 if b - a >= bw else 52                  # estrecha: las tareas, encima de deshacer
        x = max(a, min((w - bw) // 2, b - bw)) if not up else max(4, (w - bw) // 2)
        self.bar.setGeometry(x, h - GAP - 68 - up, bw, 68)
        th = min(self.tl.wanted_height(), max(96, h * 2 // 5 if self.tl.big else h // 3)) + 46
        tall = self.tl.beside and bool(self.open_page)    # el panel, a todo lo alto, y la línea de tiempo a su lado
        self.line.setGeometry(GAP, self.bar.y() - 14 - th, w - 2 * GAP - (314 if tall else 0), th)
        self.panel.setGeometry(w - GAP - 300, TOP, 300, max(120, (self.line.geometry().bottom() + 1 if tall else self.line.y() - 14) - TOP))
        self._place_notice()
        self.start.setGeometry(self.canvas())
        self.stage.setGeometry(self.canvas())
        self.stage.setVisible(self.has())
        self._ask()
        self.update()

    def picture(self) -> QRect:
        """Dónde se ve el vídeo, en px de la ventana."""
        r = self.stage.picture().toRect()
        return r.translated(self.stage.pos())

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T.BG))
        p.end()

    def step(self, n: int) -> None:
        self.player.stop()
        self.player.seek(self.player.t + n * self.M.frame_dur(self.doc))

    def full_screen(self, on: bool | None = None) -> None:
        on = self.full is None if on is None else on
        if on and self.full is None and self.has():
            self.full = Full(self, self._play_keys)
            self.full.setGeometry(self.screen().geometry())
            self.full.showFullScreen()
            self.full.activateWindow()
            self.full.setFocus()
        elif not on and self.full is not None:
            self.full.close()

    def _full_gone(self, w) -> None:
        self.full = None
        w.deleteLater()
        self._ask()

    def _notices(self) -> None:
        self._show_notice(*(self._said or ("", "", None)))

    def _show_notice(self, text: str, word: str = "", do=None, alert: bool = False, later=None) -> None:
        """`later` = lo que hace «Ahora no», si se puede dejar para luego."""
        self._notice_later = later or (lambda: None)
        if (text, word) == self._told and self.notice.isVisibleTo(self) == bool(text):
            self._notice_do = do or (lambda: None)
            return
        self._told = (text, word)
        self.l_notice.setText(text)
        self.l_notice.setStyleSheet(f"color: {T.DANGER_TEXT}; font-weight: 600;" if alert else "")
        self.b_notice.set_text(word)
        self.b_later.setVisible(bool(later))
        self._notice_do = do or (lambda: None)
        self.notice.setVisible(bool(text))
        if text:
            self.notice.layout().activate()
            self._place_notice()
            self.notice.raise_()

    _said, _told = None, None

    def _place_notice(self) -> None:
        """Arriba, entre los dos grupos, para no tapar el vídeo; si no cabe, debajo."""
        if self.mc is not None:
            return self.mc.place_notice()
        w, a, b = self.notice.layout().sizeHint().width(), (self.pick or self.left).geometry().right() + 13, self.right.x() - 12
        if b - a >= w:
            self.notice.setGeometry(b - w, GAP, w, 46)
        else:
            w = min(w, self.width() - 2 * GAP)
            self.notice.setGeometry((self.width() - w) // 2, TOP, w, 46)

    def set_part(self, part: str) -> None:
        """Otra parte de la barra de tareas, si el módulo tiene más de una."""

    def menu_of(self, key: str):
        """Quién llena el menú de esa tarea, si es un menú."""
        return None

    def say(self, text: str, word: str = "Cerrar", do=None) -> None:
        def go():
            self._said = None
            self._notices()
            if do:
                do()
        self._said = (text, word, go)
        self._notices()

    def _try(self, fn):
        try:
            return fn()
        except VideoError as e:
            self.ed.drop()
            self.say(str(e))
            return None

    def act(self, label: str, fn, *a, **k):
        if self._said and self._said[1] == "Cerrar":    # un aviso que solo informa se va con lo siguiente que haces
            self._said = None
        out = self._try(lambda: self.ed.do(label, fn, *a, **k))
        self._sync()
        return out

    # ------------------------------------------------------------- sacar (`video.export.Export` y los que salen de él)
    job, job_from, MODULE = None, "", "video"

    def _job_state(self, on: bool) -> None:
        """Lo que se para mientras se saca."""

    def run_job(self, e) -> None:
        self.save()
        self.job_from = self.path                      # al acabar puede haber otro abierto
        self.job = e.start()
        self._job_state(True)
        self.poll = QTimer(self)
        self.poll.setInterval(150)
        self.poll.timeout.connect(self._export_step)
        self.poll.start()
        self._sync()

    def job_notice(self) -> tuple:
        return f"{self.job.stage or 'Preparando'} · {round(self.job.progress * 100)} %", "Cancelar", self.job.cancel

    def _export_step(self) -> None:
        e = self.job
        if e.state == "running":
            self._notices()
            return
        self.poll.stop()
        self.job = None
        self._job_state(False)
        if e.state == "done":
            import export_visible as EV
            if not os.path.isdir(e.path) and getattr(e, "noted", False) is not True:      # una carpeta de imágenes no es una pieza de Library
                EV.note_exports([e.path], derived_from=self.job_from or None, module=self.MODULE)
            self.say(f"✓  Guardado: {os.path.basename(e.path)}", "Abrir la carpeta", lambda: self._show(e.path if os.path.isdir(e.path) else os.path.dirname(e.path)))
        elif e.state == "failed":
            self.say("⚠  " + e.error)
        self._sync()

    def may_drop_job(self) -> bool:
        return self.job is None or QMessageBox.question(self, self.TITLE, f"Se está guardando {self.WHAT}. ¿Lo cancelas y cierras?",
                                                              QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def drop_job(self) -> None:
        if self.job is not None:
            self.poll.stop()                           # si no, sigue mirando un trabajo que ya no está
            self.job.cancel()
            self.job.wait(20)
            self.job = None
            self._job_state(False)

    @staticmethod
    def _show(folder: str) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    def theme_changed(self) -> None:
        """De noche a día o al revés: el panel se vuelve a medir, que su hoja acaba de cambiar."""
        if self.mc is not None:
            self.mc.soon.start()

    def undo(self) -> None:
        if not self.tl.cancel_drag() and not self.stage.cancel_drag():
            self.ed.undo()

    def redo(self) -> None:
        self.ed.redo()

    def _autosave(self) -> None:
        if self.ed.history.dirty():
            try:
                self.STORE.autosave(self.cfg, self.doc)
            except OSError:
                self.say(FULL.format(self.WHAT))

    def save(self) -> bool:
        if not self.ed.history.dirty():
            return True
        try:
            self.STORE.save(self.cfg, self.doc)
        except OSError:
            self.say(FULL.format(self.WHAT))
            return False
        self.save_soon.stop()
        self.ed.history.mark_saved()
        return True

    @property
    def path(self) -> str:
        """El archivo del vídeo abierto; "" si aún no se ha guardado."""
        p = self.STORE.path_of(self.cfg, self.doc["id"])
        return p if os.path.isfile(p) else ""

    def new_doc(self) -> None:
        if self.save():
            self.open_doc(self.new_project())

    def new_project(self) -> dict:
        return self.M.new_project()

    def open_project(self, pid: str) -> bool:
        ok = self.save()
        if ok:
            doc = self.STORE.recover(self.cfg, pid, self.STORE.load(self.cfg, pid), lambda: QMessageBox.question(
                self, self.TITLE, "PhootFlow se cerró sin guardar los últimos cambios. ¿Los recuperas?") == QMessageBox.Yes)
            self.open_doc(doc)
        return ok

    def _name_menu(self) -> None:
        m = QMenu(self)
        self.fill_name(m)
        m.exec(self.b_name.mapToGlobal(self.b_name.rect().bottomLeft()))

    def rename(self) -> None:
        import shell_rename as SRN
        if SRN.here(self, self.doc["name"], self.set_name):
            return
        name, ok = QInputDialog.getText(self, self.NAMING, "Nombre:", text=self.doc["name"])
        if ok and name.strip():
            self.set_name(name.strip())

    def set_name(self, name: str) -> None:
        self.act("Cambiar el nombre", lambda d: d.update(name=name))
        self.renamed.emit()
        self.resizeEvent()

    def mousePressEvent(self, e):
        self.setFocus()
        super().mousePressEvent(e)

    def closeEvent(self, e):
        if self.gone:
            e.accept()
        elif self.may_close():
            self.shutdown()
            e.accept()
        else:
            e.ignore()

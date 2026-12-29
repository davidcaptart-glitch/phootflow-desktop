"""VIDEO, la pantalla mínima del Editor con el marco C (D-479, D-481, D-493; NORMAS_C.md): el vídeo a toda ventana y, encima, los grupos.

Arriba, el nombre y «Formato · Exportar»; abajo, la línea de tiempo y la barra de tareas; a la derecha, el panel de la tarea. Todo botón hace
algo del motor. Usa las piezas del marco (`shell_frame.Group`, `shell_buttons`), no copias.

**Apagada** hasta que David la vea: `wanted(ajustes)` = QSettings `video/encendido` o la variable `PHOOTFLOW_VIDEO`. El Shell aún no la conoce;
mientras, `python -m video` la abre sola si está encendida."""
from __future__ import annotations

import os
from fractions import Fraction as F

from PySide6.QtCore import QPoint, QPointF, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractButton, QApplication, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QInputDialog, QLabel, QMenu, QMessageBox, QPlainTextEdit,
                               QPushButton, QSlider, QStackedWidget, QVBoxLayout, QWidget)

import shell_buttons as B
import shell_frame as SF
import shell_frame_tasks as FT
import theme as T
import video.export as X
import video.light as LI
import video.media as MD
import video.model as M
import video.ops as O
from video.make_ui import Bring, MakeDialog, look
from video.paint import title_image
from video.player import Copies, Player, Renderer, Sounds
import video_actions as VA
import video.sound_ui as SU
import video.voice as VO
from video.stage import Full, Stage
from video.store import STORE
from video.timeline import Timeline, clock

KEY, ENV_VAR = "video/encendido", "PHOOTFLOW_VIDEO"
TONE = "#4FB0FF"               # Video, azules (D-503)
GAP, TOP = SF.EDGE_GAP, 76
FMT = {"16:9": "Horizontal", "9:16": "Vertical", "1:1": "Cuadrado"}
TASKS = [("add", "Añadir", "Fotos y vídeos de tu equipo (Ctrl+I)"), ("music", "Música", "Una canción o un sonido de tu equipo"),
         ("text", "Texto", "Escribir un título donde está el cursor"), None,
         ("split", "Partir", "Partir por el cursor (S)"),
         ("remove", "Quitar", "Quitar del vídeo lo elegido (Supr). El archivo no se toca"), None,
         ("clip", "Trozo", "Duración, entrada, salida y encuadre"), ("step", "Paso", "Cómo se pasa del trozo anterior a este"),
         ("color", "Color", "Luz, temperatura, contraste, color y estilo"),
         ("format", "Formato", "La forma del vídeo. Cada una recuerda su encuadre"), ("sound", "Volumen", "Cuánto suena lo elegido"),
         ("record", "Grabar", "Grabar tu voz viendo el vídeo"), ("mix", "Pistas", "El volumen, el lado y el nivel de cada pista"),
         ("clean", "Limpiar", "Quitar ruido y graves, igualar y aclarar la voz elegida"), ("level", "Nivel", "Con qué volumen sale el vídeo entero")]
# el selector de arriba: lo que no está en ninguna parte sale siempre
PARTS = (("cut", "Montar", ("add", "text", "clip", "step", "color", "format")), ("sound", "Sonido", ("record", "mix", "clean", "level")))
SAMPLES = {"record": ("88:88",), "mix": ("88",), "clean": ("sí",), "level": ("Tal como está", "Televisión"), "clip": ("888,8 s",), "step": ("Por negro",), "sound": ("200 %",), "format": ("16:9",)}      # lo más largo que enseñan: el ancho no baila
STEPS = {"": "Corte", "dissolve": "Suave", "black": "Por negro"}
PANELS = {"text": "Texto", "clip": "Trozo", "step": "Paso", "color": "Color", "sound": "Volumen", "record": "Grabar voz", "mix": "Pistas", "clean": "Limpiar", "level": "Nivel final"}


def wanted(settings) -> bool:
    v = os.environ.get(ENV_VAR, "").strip()
    return SF._bool(v) if v else SF._bool(settings.value(KEY))


def _tone(b) -> None:
    b._color = TONE
    if hasattr(b, "_ink"):
        b._ink = B.ink_of(TONE)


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


class VideoView(QWidget):
    closed = Signal()
    renamed = Signal()                    # otro vídeo abierto, u otro nombre
    mc = None                             # los mandos del marco (`video_frame.VideoDeck`), cuando los pone el programa
    marco_flota = False

    def __init__(self, cfg: str, doc: dict | None = None):
        super().__init__()
        T.load_ui_fonts()
        self.cfg, self.im, self.open_page, self.job, self.full = cfg, None, "", None, None
        self.part, self.sound = PARTS[0][0], None
        self.lost: list = []
        self.bringing, self.count = None, (0, 0)
        self.setObjectName("videoView")
        self.setMinimumSize(980, 620)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAcceptDrops(True)
        self.setStyleSheet(self._css())
        X.clean_leftovers(cfg)
        LI.clean(cfg)
        self.ed = O.Editor(doc or M.new_project())
        self.ed.on_change.append(self._changed)
        self.player = Player(cfg, lambda: self.ed.doc, self)
        self.player.moved.connect(self._at)
        self.player.state.connect(self._playing)
        self.render, self.sounds, self.copies = Renderer(self, cfg), Sounds(cfg, self), Copies(cfg, self)
        self.render.ready.connect(self._ready)
        self.sounds.changed.connect(self._heard)
        self.sounds.told.connect(lambda: self.sound.fill() if self.open_page == "clean" else None)
        self.render.start()
        self.sounds.start()
        self.copies.changed.connect(self._sync)
        self.copies.start()
        QApplication.instance().aboutToQuit.connect(self.shutdown)      # salir sin cerrar la ventana: también guarda y para lo suyo
        self.sharp = QTimer(self)                      # al parar de moverse, la imagen del original
        self.sharp.setSingleShot(True)
        self.sharp.setInterval(180)
        self.sharp.timeout.connect(lambda: self._ask(False))
        self.save_soon = QTimer(self)
        self.save_soon.setSingleShot(True)
        self.save_soon.setInterval(2000)
        self.save_soon.timeout.connect(self._autosave)
        self._groups()
        self._pages()
        self._keys()
        self._changed(first=True)
        self.setFocus()
        VA.attach(self)

    @staticmethod
    def tone() -> str:
        return TONE

    def lost_paths(self) -> set:
        return {m["path"] for m in self.lost}

    @property
    def doc(self) -> dict:
        return self.ed.doc

    # ------------------------------------------------------------- montar
    def _css(self) -> str:
        text = T.ui_css(T.UI_TEXT)
        return FT.css(TONE) + SU.css(TONE) + f"""
QWidget#videoView {{ background: {T.BG}; }}
QLabel {{ {text} color: {T.TEXT_STRONG}; font-size: 15px; background: transparent; }}
QLabel#vSoft {{ color: {T.TEXT_SOFT}; font-size: 14px; }}
QLabel#vClock {{ font-size: 15px; font-weight: 600; }}
QWidget#mcPanel QLabel#vNum {{ font-weight: 600; }}
QWidget#mcPanel QLabel#vSec {{ {T.ui_css(T.UI_TITLE)} color: {T.TEXT_SOFT}; padding-top: 10px; }}
QWidget#mcPanel QComboBox {{ min-height: 32px; border: 1px solid {T.SURFACE_3}; border-radius: 9px; background: {T.SURFACE_3}; padding: 0 10px; color: {T.TEXT_STRONG}; }}
QComboBox QAbstractItemView {{ background: {T.SURFACE_2}; color: {T.TEXT_STRONG}; selection-background-color: {T.SURFACE_4}; }}
QPlainTextEdit {{ {text} font-size: 15px; border: 1px solid {T.EDGE_HOVER}; border-radius: 9px; background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; padding: 6px; }}
QPlainTextEdit:focus {{ border-color: {TONE}; }}
QSlider::groove:horizontal {{ height: 4px; background: {T.EDGE}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {TONE}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; background: {T.WHITE}; }}
QSlider:focus {{ border: 1px solid {T.EDGE_HOVER}; border-radius: 6px; }}
QMenu {{ {text} font-size: 14px; background: {T.SURFACE_2}; color: {T.TEXT_STRONG}; border: 1px solid {T.EDGE_HOVER}; }}
QMenu::item {{ padding: 7px 22px; }} QMenu::item:selected {{ background: {T.SURFACE_4}; }} QMenu::item:disabled {{ color: {T.MUTED}; }}
"""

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
        _tone(b)
        b.clicked.connect(lambda _=False: fn())
        return b

    def _groups(self) -> None:
        self.b_name = self._frame_button(self._name_menu, "", "", "El vídeo abierto: cambiarle el nombre, otro nuevo o los de antes", arrow=True, weight=600)
        self.b_export = self._frame_button(self.export, "Exportar", "export", "Guardar el vídeo en MP4 (Ctrl+E)", primary=True)
        self.left = self._group("Vídeo abierto", self.b_name)
        self.right = self._group("Exportar", self.b_export)
        self.b_undo = self._frame_button(self.undo, "", "undo", "Deshacer (Ctrl+Z)")
        self.b_redo = self._frame_button(self.redo, "", "redo", "Rehacer (Ctrl+Y)")
        self.low = self._group("Deshacer", self.b_undo, self.b_redo)
        self.stage = Stage(self, TONE)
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
        self.tl = Timeline(self, TONE)
        self.tl.seeked.connect(self.player.seek)
        self.tl.picked.connect(lambda _id: self._sync())
        self.tl.dropped.connect(lambda ps, t: self.bring(ps, t))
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
        for s in TASKS:
            if s is None:
                h.addWidget(SF._line(True, 30))
                continue
            b = self.bt[s[0]] = FT.Task(s[1], "", None, s[2], samples=[(s[1], x) for x in SAMPLES.get(s[0], ())])
            _tone(b)
            b.setAccessibleName(s[1])
            b.clicked.connect(lambda _=False, k=s[0]: self.press(k))
            h.addWidget(b)
        self.pick = SF.Group(self, "Parte de la barra de tareas")
        self.pick.cut, self.pick.square = 14, True
        h = QHBoxLayout(self.pick)
        h.setContentsMargins(5, 0, 5, 0)
        h.setSpacing(0)
        self.picks = {}
        for k, word, _t in PARTS:
            b = self.picks[k] = B.WordButton(word)
            _tone(b)
            b.clicked.connect(lambda _=False, k=k: self.set_part(k))
            h.addWidget(b)
        self.notice = SF.Group(self, "Aviso")
        h = QHBoxLayout(self.notice)
        h.setContentsMargins(16, 0, 6, 0)
        h.setSpacing(10)
        self.l_notice = QLabel()
        self.b_notice = B.FrameButton("")
        self.b_notice.clicked.connect(lambda _=False: self._notice_do())
        h.addWidget(self.l_notice, 1)
        h.addWidget(self.b_notice)
        self.notice.setFixedHeight(46)
        self._notice_do = lambda: None
        self.start = QWidget(self)
        v = QVBoxLayout(self.start)
        v.setSpacing(10)
        a, b = QLabel("Empieza tu vídeo"), QLabel("Trae fotos y vídeos, o suéltalos aquí. No se copian ni se cambian.")
        a.setStyleSheet(f"{T.ui_css(T.UI_TITLE)} font-size: 26px; font-weight: 600;")
        b.setObjectName("vSoft")
        self.b_start = B.WordButton("Añadir fotos y vídeos")
        _tone(self.b_start)
        self.b_start.set_on(True)
        self.b_start.clicked.connect(lambda _=False: self.press("add"))
        v.addStretch(1)
        for w in (a, b, self.b_start):
            v.addWidget(w, 0, Qt.AlignHCenter)
        h = QHBoxLayout()
        h.addStretch(1)
        self.b_session = self._frame_button(self.session_menu, "Desde una sesión de Events", "", "Eliges fotos y vídeos de una sesión y sale montado", arrow=True)
        self.b_library = self._frame_button(self.make_from_library, "Desde Library", "", "Eliges fotos y vídeos de Library y sale montado")
        h.addWidget(self.b_session)
        h.addWidget(self.b_library)
        h.addStretch(1)
        v.addLayout(h)
        v.addStretch(1)
        for g in (self.left, self.right, self.low, self.line, self.bar, self.pick):
            g.show()

    def _pages(self) -> None:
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

        def page(key):
            w = self.page[key] = _Page(self.stack)
            lay = QVBoxLayout(w)
            lay.setContentsMargins(0, 4, 0, 0)
            lay.setSpacing(6)
            self.stack.addWidget(w)
            return lay

        def row(lay, key, name, lo, hi, start, label, fn, **kw):
            r = self.rows[key] = Row(name, lo, hi, start, **kw)
            r.live.connect(lambda x: self._try(lambda: self.ed.preview(fn, self.tl.sel, x)))
            r.done.connect(lambda: self.ed.settle(label))
            lay.addWidget(r)

        def sec(lay, text):
            q = QLabel(text)
            q.setObjectName("vSec")
            lay.addWidget(q)

        def pct(v):
            return f"{v} %"
        p = page("text")
        self.text = QPlainTextEdit()
        self.text.setFixedHeight(92)
        self.text.setAccessibleName("El texto del título")
        self.text.textChanged.connect(self._typed)
        p.addWidget(self.text)
        self.b_two = QPushButton("Ponerlo en dos líneas")
        self.b_two.setToolTip("Lo parte por el medio. Vale para todas las formas del vídeo")
        self.b_two.clicked.connect(lambda: self.act("Dos líneas", O.set_text, self.tl.sel, self.two_lines()))
        p.addWidget(self.b_two)
        self.font_box = QComboBox()
        self.font_box.setAccessibleName("Letra")
        self.font_box.activated.connect(lambda _i: self.act("Letra", O.set_text, self.tl.sel, font=self.font_box.currentText()))
        p.addWidget(self.font_box)
        self.b_ink = QPushButton("Color de la letra…")
        self.b_ink.clicked.connect(self._ink_color)
        p.addWidget(self.b_ink)
        row(p, "size", "Tamaño", 3, 30, 9, "Tamaño del título", lambda d, c, x: O.set_text(d, c, size=x), unit=str)
        self.b_pos = QPushButton("Posición  ›")
        self.b_pos.setCheckable(True)
        self.b_pos.setToolTip("También se arrastra en la propia imagen")
        self.b_pos.toggled.connect(self._show_pos)
        p.addWidget(self.b_pos)
        row(p, "tx", "De izquierda a derecha", 0, 100, 50, "Mover el título", lambda d, c, x: O.set_text(d, c, x=x / 100), unit=pct)
        row(p, "ty", "De arriba abajo", 0, 100, 82, "Mover el título", lambda d, c, x: O.set_text(d, c, y=x / 100), unit=pct)
        self._show_pos(False)
        p.addStretch(1)
        p = page("clip")
        self.b_join = QPushButton("Unir con el siguiente")
        self.b_join.setToolTip("Vuelve a juntar lo que se partió (Ctrl+J)")
        self.b_join.clicked.connect(lambda: self.press("join"))
        p.addWidget(self.b_join)
        row(p, "dur", "Duración", 1, 200, 40, "Duración", lambda d, c, x: O.set_duration(d, [c], F(x, 10)), unit=_secs)
        row(p, "fin", "Entrada suave", 0, 50, 0, "Entrada suave", lambda d, c, x: O.set_fades(d, c, fade_in=F(x, 10)), unit=_secs)
        row(p, "fout", "Salida suave", 0, 50, 0, "Salida suave", lambda d, c, x: O.set_fades(d, c, fade_out=F(x, 10)), unit=_secs)
        self.frame_box = QWidget()
        q = QVBoxLayout(self.frame_box)
        q.setContentsMargins(0, 0, 0, 0)
        self.frame_name = QLabel()
        self.frame_name.setObjectName("vSec")
        q.addWidget(self.frame_name)
        self.whole = QCheckBox("Entera, con franjas")
        self.whole.clicked.connect(lambda on: self.act("Encuadre", O.set_frame, self.tl.sel, fit="whole" if on else "fill"))
        q.addWidget(self.whole)
        row(q, "zoom", "Acercar", 100, 400, 100, "Encuadre", lambda d, c, x: O.set_frame(d, c, zoom=x / 100), unit=pct)
        row(q, "fx", "De izquierda a derecha", 0, 100, 50, "Encuadre", lambda d, c, x: O.set_frame(d, c, x=x / 100), unit=pct)
        row(q, "fy", "De arriba abajo", 0, 100, 50, "Encuadre", lambda d, c, x: O.set_frame(d, c, y=x / 100), unit=pct)
        b = QPushButton("Volver al centro")
        b.clicked.connect(lambda: self.act("Encuadre", O.set_frame, self.tl.sel, x=.5, y=.5, zoom=1.0, fit="fill"))
        q.addWidget(b)
        p.addWidget(self.frame_box)
        p.addStretch(1)
        p = page("step")
        self.steps = {}
        for k, name in (("", "Corte"), ("dissolve", "Paso suave"), ("black", "Por negro")):
            b = self.steps[k] = QPushButton(name)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=k: self.act("Paso", O.set_transition, self.tl.sel, k, F(self.rows["step"].bar.value(), 10)))
            p.addWidget(b)
        row(p, "step", "Duración del paso", 1, 30, 5, "Paso", self._step_dur, unit=_secs)
        self.l_step = QLabel()
        self.l_step.setObjectName("vSoft")
        self.l_step.setWordWrap(True)
        p.addWidget(self.l_step)
        p.addStretch(1)
        p = page("color")
        self.look = QComboBox()
        self.look.setAccessibleName("Estilo")
        self.look.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.look.setMinimumContentsLength(8)
        import luts
        self.look.addItem("Sin estilo", "")
        for name, path in luts.builtin():
            self.look.addItem(name, path)
        self.look.activated.connect(lambda _i: self.act("Estilo", O.set_color, [self.tl.sel], look=self.look.currentData()))
        p.addWidget(self.look)
        row(p, "amount", "Cantidad de estilo", 0, 100, 100, "Estilo", lambda d, c, x: O.set_color(d, [c], amount=x), unit=pct)
        for k, name in zip(M.COLOR_KEYS, ("Luz", "Temperatura", "Contraste", "Color")):
            row(p, k, name, -100, 100, 0, name, lambda d, c, x, k=k: O.set_color(d, [c], **{k: x}))
        b = QPushButton("Poner a todos")
        b.setToolTip("El mismo color en todos los vídeos y las fotos")
        b.clicked.connect(self._color_all)
        p.addWidget(b)
        p.addStretch(1)
        p = page("sound")
        row(p, "vol", "Volumen", 0, 200, 100, "Volumen", lambda d, c, x: O.set_volume(d, c, x / 100), unit=pct)
        self.voice = QCheckBox("Aquí se habla: baja la música")
        self.voice.clicked.connect(lambda on: self.act("Aquí se habla" if on else "Aquí no se habla", O.set_voice, self.tl.sel, on))
        p.addWidget(self.voice)
        self.l_sound = QLabel()
        self.l_sound.setObjectName("vSoft")
        self.l_sound.setWordWrap(True)
        p.addWidget(self.l_sound)
        self.b_line = QPushButton("Punto de volumen en el cursor")
        self.b_line.setToolTip("Con dos o más, el volumen va de uno a otro. También con doble clic sobre la onda, en Sonido")
        self.b_line.clicked.connect(self._point_here)
        p.addWidget(self.b_line)
        self.b_flat = QPushButton("Quitar los puntos")
        self.b_flat.clicked.connect(lambda: self.act("Quitar los puntos", O.clear_points, self.tl.sel))
        p.addWidget(self.b_flat)
        p.addStretch(1)
        self.sound = SU.Pages(self, page, sec)

    def _keys(self) -> None:
        self.put_keys(self)
        self._play_keys(self)
        for b in self.panel.findChildren(QAbstractButton):
            b.setFocusPolicy(Qt.TabFocus)              # un clic no se queda con el Espacio

    def put_keys(self, w) -> None:
        """Las teclas de montar, en `w` y lo que lleva dentro."""
        self._put_keys(w, {"S": lambda: self.press("split"), "Delete": lambda: self.press("remove"), "Backspace": lambda: self.press("remove"),
                              "Ctrl+J": lambda: self.press("join"), "Ctrl+I": lambda: self.press("add"), "Ctrl+Z": self.undo, "Ctrl+Y": self.redo,
                              "Ctrl+Shift+Z": self.redo, "Ctrl+E": self.export, "Ctrl+S": self.save, "Ctrl++": lambda: self.tl.zoom(1.4),
                              "Ctrl+-": lambda: self.tl.zoom(1 / 1.4), "Ctrl+0": self.tl.fit, "Esc": self._esc})

    @staticmethod
    def _put_keys(w, keys: dict) -> None:
        for k, fn in keys.items():
            s = QShortcut(QKeySequence(k), w)
            s.setContext(Qt.WidgetWithChildrenShortcut)
            s.activated.connect(fn)

    def _play_keys(self, w) -> None:
        self._put_keys(w, {"Space": self._space, "Left": lambda: self.step(-1), "Right": lambda: self.step(1), "Home": lambda: self.player.seek(0),
                           "End": lambda: self.player.seek(M.duration(self.doc)), "F": self.full_screen})
        if w is not self:
            self._put_keys(w, {"Esc": lambda: self.full_screen(False)})

    def _space(self) -> None:
        if self.sound.voice.state in (VO.COUNTING, VO.RECORDING):
            self.sound.voice.stop()
            return
        b = QApplication.focusWidget()
        if self.full is None and isinstance(b, QAbstractButton):
            b.click()                                  # llegó con Tab: Espacio lo pulsa
        else:
            self.player.toggle()

    # ------------------------------------------------------------- colocar
    def canvas(self) -> QRect:
        """Lo que queda para el vídeo: nunca debajo de un grupo."""
        if self.mc is not None:
            return self.mc.free
        right = self.width() - GAP - (self.panel.width() + 14 if self.panel.isVisibleTo(self) else 0)
        return QRect(GAP, TOP, right - GAP, self.line.y() - TOP - 14)

    def lay_picture(self, r: QRect) -> None:
        """El vídeo (o el inicio), en su hueco."""
        self.start.setGeometry(r)
        moved = self.stage.geometry() != r
        self.stage.setGeometry(r)
        self.stage.setVisible(M.frames(self.doc) > 0)
        if moved:
            self._ask()

    def resizeEvent(self, _e=None):
        if self.mc is not None:
            self.mc.place()
            self.update()
            return
        w, h = self.width(), self.height()
        for g in (self.left, self.right, self.low, self.bar, self.notice, self.pick):
            g.layout().activate()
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
        tall = self.tl.big and bool(self.open_page)    # Sonido: el panel, a todo lo alto, y la línea de tiempo a su lado
        self.line.setGeometry(GAP, self.bar.y() - 14 - th, w - 2 * GAP - (314 if tall else 0), th)
        self.panel.setGeometry(w - GAP - 300, TOP, 300, max(120, (self.line.geometry().bottom() + 1 if tall else self.line.y() - 14) - TOP))
        self._place_notice()
        self.start.setGeometry(self.canvas())
        self.stage.setGeometry(self.canvas())
        self.stage.setVisible(M.frames(self.doc) > 0)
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

    # ------------------------------------------------------------- imagen, hora y sonido
    def _ask(self, light: bool = True) -> None:
        if not M.frames(self.doc):
            self.im = None
            return
        w = self.full or self.stage
        r, dpr = w.picture(), w.devicePixelRatioF()
        k = min(1.0, 1080 / max(1, min(r.width(), r.height()) * dpr))
        self.render.ask(self.doc, self.player.t, max(2, int(r.width() * dpr * k)), max(2, int(r.height() * dpr * k)), light=light)
        if light and not self.player.playing:
            self.sharp.start()

    def _ready(self, what, im) -> None:
        tag, _t, doc = what
        if tag == "view":
            self.im, self.im_of = im, doc
            if self.want_thumb and doc is self.doc:
                self.want_thumb = False
                VA.late_thumb(self)
            (self.full or self.stage).update()
        else:
            self.tl.thumbs[tag[1]] = im
            self.tl.update()

    def _at(self, t) -> None:
        self._ask()
        self.tl.set_time(t, self.player.playing)
        self.bt["split"].setEnabled(self._cut_at() is not None)
        if self.open_page == "sound":
            self.b_line.setEnabled(self._point_at() is not None)
        self.l_time.setText(f"{clock(t, True)} / {clock(M.duration(self.doc), True)}")

    def _playing(self, on: bool) -> None:
        self.b_play.set_icon("pause" if on else "play")
        self.copies.hold(on or self.job is not None)
        if not on:
            self._ask()
        self.stage.update()

    def step(self, n: int) -> None:
        self.player.stop()
        self.player.seek(self.player.t + n * M.frame_dur(self.doc))

    def full_screen(self, on: bool | None = None) -> None:
        on = self.full is None if on is None else on
        if on and self.full is None and M.frames(self.doc):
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

    def _heard(self) -> None:
        self.player.refresh_sound()
        self._gain()
        self.tl.update()
        self._sync()

    def _thumbs(self) -> None:
        have = {}
        for c in M.main_track(self.doc)["clips"]:
            sig = (c["id"], c["media"], c["in"], tuple(sorted((k, str(v)) for k, v in c["color"].items())), str(c["frame"]))
            have[c["id"]] = sig
            if self._sigs.get(c["id"]) != sig:
                solo = dict(self.doc, tracks=[M.new_track("video", clips=[dict(c, start=F(0), fade_in=F(0), fade_out=F(0))])])
                fw, fh = M.FORMATS[self.doc["format"]]
                self.render.ask(solo, F(0), max(2, round(116 * fw / fh)), 116, ("thumb", c["id"]))
        self.tl.thumbs = {k: v for k, v in self.tl.thumbs.items() if k in have}
        self._sigs = have

    _sigs: dict = {}

    # ------------------------------------------------------------- todo cambio acaba aquí
    def _gain(self) -> None:
        """El nivel final que se oye: el último medido hasta que esté el nuevo. Se mide solo si hace falta."""
        final = self.doc.get("final")
        if not final:
            self.player.gain = None
        if self.ed._base is not None:
            return
        if final or self.open_page == "level":
            import video.sound as S
            got = self.sounds.levels.get(S.signature(self.doc))
            if got is None:
                self.sounds.measure(self.doc)
            elif final:
                self.player.gain = got["gain"]
        else:
            self.sounds.measure(None)

    def _changed(self, first: bool = False) -> None:
        self.lost = M.missing(self.doc)
        ids = {c["id"] for t in self.doc["tracks"] for c in t["clips"]}
        if self.tl.sel and self.tl.sel not in ids:
            self.tl.sel = ""
        self.start.setVisible(not ids)
        if self.ed._base is None:                      # al soltar, no a cada paso del arrastre
            self._thumbs()
            self.sounds.want(self.doc)
            self.copies.want(self.doc)
            if not first:
                self.save_soon.start()
        self._gain()
        if self.player.t >= max(F(1, 1000), M.duration(self.doc)):
            self.player.seek(M.duration(self.doc))
        self._sync()
        self.resizeEvent()
        self._at(self.player.t)
        self.tl.update()

    def _sync(self) -> None:
        """Botones y panel, según lo elegido."""
        self.stage.update()
        kind, c = self.picked()
        clips = M.main_track(self.doc)["clips"]
        i = next((n for n, x in enumerate(clips) if x is c), -1)
        m = self.doc["media"].get(c["media"]) if c and c.get("media") else None
        can = {"add": True, "music": True, "text": True, "split": self._cut_at() is not None, "remove": c is not None,
               "format": True, "clip": c is not None,
               "step": i > 0, "color": kind == "video", "sound": bool(m and m["kind"] != "photo"), "record": True,
               "mix": M.frames(self.doc) > 0, "clean": bool(m and m["kind"] != "photo"), "level": M.frames(self.doc) > 0}
        away = [t for k, _w, ts in PARTS if k != self.part for t in ts]
        for k, b in self.bt.items():
            b.setEnabled(can[k])
            b.setVisible(k not in away)
        for k, b in self.picks.items():
            b.set_on(k == self.part)
        for k in PARTS[1][2]:
            self.bt[k].set_value(self.sound.value(k))
        if self.tl.big:
            self.tl.put_heads()
        tr = c.get("trans") if c else None
        self.bt["clip"].set_value(_secs(round(c["dur"] * 10)) if c else "")
        self.bt["step"].set_value(STEPS[tr["kind"] if tr else ""] if i > 0 else "")
        self.bt["format"].set_value(self.doc["format"])
        self.b_join.setVisible(0 <= i < len(clips) - 1 and O.can_join(self.doc, c["id"], clips[i + 1]["id"]))
        self.bt["sound"].set_value(f"{round(c['volume'] * 100)} %" if can["sound"] else "")
        if self.open_page and not can[self.open_page] or self.open_page == "text" and kind != "title":
            self.show_page("")
        for k, b in self.bt.items():
            b.set_on(k == self.open_page)
        self.b_name.set_text(self.b_name.fontMetrics().elidedText(self.doc["name"], Qt.ElideRight, 260))
        self.b_undo.setEnabled(self.ed.history.can_undo())
        self.b_redo.setEnabled(self.ed.history.can_redo())
        self.b_export.setEnabled(M.frames(self.doc) > 0 and self.job is None)
        for b in (self.b_back, self.b_play, self.b_next, self.b_full):
            b.setEnabled(M.frames(self.doc) > 0)
        n = len(self.copies.todo)
        self.l_busy.setText("" if not n else "Preparando el vídeo para verlo con soltura…")
        self._notices()
        if c and self.open_page:
            self._fill(kind, c, m, i)
        if self.open_page:
            self.sound.fill()
        if self.mc is not None:
            self.mc.soon.start()

    def _fill(self, kind, c, m, i) -> None:
        R = self.rows
        if kind == "title":
            st = c["style"]
            if self.text.toPlainText() != c["text"]:
                self.text.blockSignals(True)
                self.text.setPlainText(c["text"])
                self.text.blockSignals(False)
            self.b_two.setVisible(bool(self.two_lines()))
            if not self.font_box.count():
                from video.paint import fonts
                self.font_box.addItems(list(fonts()))
            self.font_box.setCurrentText(st["font"])
            for k, v in (("size", st["size"]), ("tx", st["x"] * 100), ("ty", st["y"] * 100)):
                R[k].set(round(v))
        R["dur"].set(round(c["dur"] * 10))
        R["fin"].set(round(c["fade_in"] * 10))
        R["fout"].set(round(c["fade_out"] * 10))
        self.frame_box.setVisible(kind == "video")
        if kind == "video":
            fr = M.clean_frame(c["frame"].get(self.doc["format"]))
            self.frame_name.setText(f"Encuadre en {FMT[self.doc['format']].lower()}")
            self.whole.setChecked(fr["fit"] == "whole")
            for k, v in (("zoom", fr["zoom"]), ("fx", fr["x"]), ("fy", fr["y"])):
                R[k].set(round(v * 100))
                R[k].setEnabled(fr["fit"] == "fill")
            for k in (*M.COLOR_KEYS, "amount"):
                R[k].set(round(c["color"][k]))
            self.look.setCurrentIndex(max(0, self.look.findData(c["color"]["look"])))
            R["amount"].setVisible(bool(c["color"]["look"]))
            tr = c.get("trans")
            for k, b in self.steps.items():
                b.setChecked(k == (tr["kind"] if tr else ""))
            R["step"].setEnabled(bool(tr))
            if tr:
                R["step"].set(round(tr["dur"] * 10))
                real = M.transitions(M.main_track(self.doc))[i]
                self.l_step.setText(f"Dura {_secs(round(real * 10))}: el trozo no da para más." if real < tr["dur"] else "")
            else:
                self.l_step.setText("")
        if "volume" in c:
            R["vol"].set(round(c["volume"] * 100))
            self.voice.setVisible(c.get("role") != "music")
            self.voice.setChecked(bool(c.get("voice")))
            n = len(c.get("points") or [])
            self.b_line.setEnabled(self._point_at() is not None)
            self.b_flat.setVisible(n > 0)
            self.b_flat.setText("Quitar los puntos" if n != 1 else "Quitar el punto")
            p = m["path"] if m else ""
            self.l_sound.setText(self.sounds.failed.get(p) or ("Preparando el sonido…" if p in self.sounds.todo else self._mute(p)))

    def _mute(self, path: str) -> str:
        import video.sound as S
        try:
            return "" if os.path.getsize(S.cache_path(self.cfg, path)) else "Este vídeo no tiene sonido."
        except OSError:
            return ""

    def _point_at(self):
        """El segundo del archivo elegido que hay bajo el cursor, si suena ahí."""
        _k, c = self.picked()
        t = self.player.t
        return c["in"] + t - c["start"] if c and "volume" in c and c["start"] <= t < M.end(c) else None

    def _point_here(self) -> None:
        import sound_core.levels as SL
        import numpy as np
        t, c = self._point_at(), self.picked()[1]
        if t is not None:
            pts = c.get("points")
            self.act("Punto de volumen", O.set_point, c["id"], t, float(SL.envelope(pts, np.array([float(t)]))[0]) if pts else 1.0)
            self.set_part("sound")                         # donde se ve y se mueve
            self.show_page("sound")

    def set_part(self, part: str) -> None:
        """Montar o Sonido: cambia la barra y la línea de tiempo."""
        if part == self.part:
            return
        if self.open_page and self.open_page not in [t for k, _w, ts in PARTS if k == part for t in ts] and any(self.open_page in ts for _k, _w, ts in PARTS):
            self.show_page("")
        self.part = part
        self.tl.set_big(part == "sound")
        if self.mc is not None:
            self.mc.set_part(part)
        self._sync()
        self.resizeEvent()

    def voice_changed(self) -> None:
        """El micrófono se abre, se cierra o cuenta: se dice siempre arriba, esté abierto el panel que esté."""
        vo = self.sound.voice
        busy = vo.state in (VO.COUNTING, VO.RECORDING)
        for w in (self.tl, self.b_back, self.b_next, self.b_play, self.b_full):
            w.setEnabled(not busy and (w is self.tl or M.frames(self.doc) > 0))
        self.bt["record"].set_value(self.sound.value("record"))
        self.stage.update()
        self._notices()
        if self.mc is not None and not self.mc.soon.isActive():
            self.mc.soon.start()

    def _mic_notice(self):
        vo = self.sound.voice if self.sound is not None else None
        if vo is None or vo.state == VO.CLOSED:
            return None
        if vo.state == VO.TESTING:
            return "●  Micrófono abierto", "Cerrar", vo.close
        if vo.state == VO.COUNTING:
            return f"●  Micrófono abierto · empieza en {vo.left}", "Dejarlo", vo.stop
        return f"●  Grabando · {SU._clock(vo.seconds)}", "Parar", vo.stop

    def _notices(self) -> None:
        text, word, do = "", "", None
        mic = self._mic_notice()
        if mic:
            text, word, do = mic
        elif self.job is not None:
            e = self.job
            text, word, do = f"{e.stage or 'Sacando el vídeo'} · {round(e.progress * 100)} %", "Cancelar", e.cancel
        elif self.bringing is not None:
            text, word, do = f"Leyendo {self.count[0] + 1} de {self.count[1]}…", "Cancelar", self.bringing.cancel
        elif self.lost:
            n = len(self.lost)
            text = f"⚠  No se encuentra «{self.lost[0].get('name')}»." if n == 1 else f"⚠  No se encuentran {n} archivos de este vídeo."
            word, do = "Buscar…", self.relink
        elif self._said:
            text, word, do = self._said
        if (text, word) == self._told and self.notice.isVisibleTo(self) == bool(text):
            self._notice_do = do or (lambda: None)
            return
        self._told = (text, word)
        self.l_notice.setText(text)
        self.l_notice.setStyleSheet(f"color: {T.DANGER_TEXT}; font-weight: 600;" if mic else "")
        self.b_notice.set_text(word)
        self._notice_do = do or (lambda: None)
        self.notice.setVisible(bool(text))
        if text:
            self.notice.layout().activate()
            self._place_notice()
            self.notice.raise_()

    def _place_notice(self) -> None:
        """Arriba, entre los dos grupos, para no tapar el vídeo; si no cabe, debajo."""
        if self.mc is not None:
            return self.mc.place_notice()
        w, a, b = self.notice.layout().sizeHint().width(), self.pick.geometry().right() + 13, self.right.x() - 12
        if b - a >= w:
            self.notice.setGeometry(b - w, GAP, w, 46)
        else:
            w = min(w, self.width() - 2 * GAP)
            self.notice.setGeometry((self.width() - w) // 2, TOP, w, 46)

    _said, _told = None, None

    def say(self, text: str, word: str = "Cerrar", do=None) -> None:
        def go():
            self._said = None
            self._notices()
            if do:
                do()
        self._said = (text, word, go)
        self._notices()

    # ------------------------------------------------------------- mandos
    def picked(self) -> tuple[str, dict | None]:
        try:
            t, _i, c = M.find(self.doc, self.tl.sel)
            return t["kind"], c
        except M.VideoError:
            return "", None

    def _try(self, fn):
        try:
            return fn()
        except M.VideoError as e:
            self.ed.drop()
            self.say(str(e))
            return None

    def act(self, label: str, fn, *a, **k):
        out = self._try(lambda: self.ed.do(label, fn, *a, **k))
        self._sync()
        return out

    # el historial de abajo (`video_actions.RecipeHistory`)
    im_of, want_thumb, job_from = None, False, ""
    hist = property(lambda self: self.ed.history)

    def undo(self) -> None:
        if not self.tl.cancel_drag() and not self.stage.cancel_drag():
            self.ed.undo()

    def redo(self) -> None:
        self.ed.redo()

    def _esc(self) -> None:
        if self.sound.voice.state != VO.CLOSED:
            self.sound.voice.stop()
            return
        if not self.tl.cancel_drag() and not self.stage.cancel_drag():
            if self.open_page:
                self.show_page("")
            else:
                self.tl.choose("")

    def show_page(self, key: str) -> None:
        was, self.open_page = self.open_page, key
        self.sound.left_page(was, key)
        part = next((k for k, _w, ts in PARTS if key in ts), self.part)
        if part != self.part:
            self.set_part(part)
        if key == "record" and was != key:
            self.sound.find_mics()
        if key == "level" and was != key:
            self._gain()
        self.panel.setVisible(bool(key) and self.mc is None)
        if key:
            self.p_title.setText(PANELS[key])
            self.stack.setCurrentWidget(self.page[key])
        if self.mc is not None:
            self.mc.follow()
        self._sync()
        self.resizeEvent()

    def _cut_at(self) -> str | None:
        """Lo que se partiría: lo elegido si el cursor está dentro; si no, el trozo de la principal que se ve."""
        t = self.player.t
        _k, c = self.picked()
        for x in ([c] if c else []) + M.main_track(self.doc)["clips"]:
            if x["start"] < t < M.end(x):
                return x["id"]
        return None

    def can_join(self) -> tuple | None:
        """El trozo elegido y el siguiente, si se partieron de lo mismo."""
        clips = M.main_track(self.doc)["clips"]
        i = next((n for n, c in enumerate(clips[:-1]) if c["id"] == self.tl.sel), None)
        ok = i is not None and O.can_join(self.doc, clips[i]["id"], clips[i + 1]["id"])
        return (clips[i]["id"], clips[i + 1]["id"]) if ok else None

    def press(self, key: str) -> None:
        if key in self.bt and not self.bt[key].isEnabled():
            return
        if key == "add":
            import engine as E
            exts = sorted({*MD.VIDEO_EXT, *E.IMG_EXT, *E.RAW_EXT})
            ps = QFileDialog.getOpenFileNames(self, "Añadir fotos y vídeos", "", f"Fotos y vídeos ({' '.join('*' + e for e in exts)})")[0]
            self.bring(ps)
        elif key == "music":
            ps = QFileDialog.getOpenFileNames(self, "Añadir música", "", f"Sonido ({' '.join('*' + e for e in MD.AUDIO_EXT)})")[0]
            self.bring(ps[:1])
        elif key == "split":
            got = self.act("Partir", O.split, self._cut_at(), self.player.t)
            if got:
                self.tl.choose(got[1]["id"])
        elif key == "join":
            two = self.can_join()
            if two:
                self.act("Unir", O.join, *two)
        elif key == "format":
            self._format_menu()
        elif key == "remove":
            self.act("Quitar", O.remove, [self.tl.sel])
        elif key == "text" and self.picked()[0] != "title":
            c = self.act("Añadir título", O.add_title, "Escribe aquí", self.player.t)
            if c:
                self.tl.choose(c["id"])
                self.player.seek(c["start"] + c["dur"] / 2)
                self.show_page("text")
                self.text.setFocus()
                self.text.selectAll()
        else:
            self.show_page("" if self.open_page == key else key)

    def add_files(self, paths: list[str], at=None) -> int:
        """Los pone en el vídeo, en su orden, en un solo paso, esperando a leerlos. Desde la ventana, `bring`."""
        b = Bring(self.cfg, paths)
        b.run()
        return self._put(b, at)

    def bring(self, paths: list[str], at=None, then=None) -> None:
        """Lee los archivos en un hilo y los pone (o los da a `then`). Uno cada vez."""
        if not paths or self.bringing is not None:
            return
        b = self.bringing = Bring(self.cfg, paths, self)
        self.count = (0, len(paths))
        b.step.connect(lambda i, n: (setattr(self, "count", (i, n)), self._notices()))
        b.finished.connect(lambda: self._brought(b, at, then))
        b.start()
        self._notices()

    def _brought(self, b, at, then) -> None:
        self.bringing = None
        if not b.stop:
            then(b) if then else self._put(b, at)
        self._notices()
        b.deleteLater()

    def _put(self, b, at=None) -> int:
        """Lo leído, al vídeo. Lo que no se puede usar se dice y lo demás entra."""
        recs, bad, last = b.recs, b.bad, []

        def put(doc):
            i = None if at is None else O.index_at(doc, at)
            for r in recs:
                mid = O.add_media(doc, r)
                if r["kind"] == "audio":
                    last.append(O.add_sound(doc, mid, F(0)))
                else:
                    last.append(O.add_clip(doc, mid, i))
                    i = None if i is None else i + 1
        if recs:
            was = bool(M.main_track(self.doc)["clips"])
            self.act("Añadir", put)
            if last:
                self.tl.choose(last[0]["id"])
            if not was:
                self.tl.fit()
        self._say_bad(bad)
        return len(recs)

    def _say_bad(self, bad: list[str]) -> None:
        if bad:
            self.say(bad[0] if len(bad) == 1 else f"{len(bad)} archivos no se pueden usar. {bad[0]}")

    # ------------------------------------------------------------- hacer un vídeo con lo que ya tienes
    def session_menu(self) -> None:
        """Las sesiones de Events que conoce Library, o cualquier carpeta."""
        import video.gather as G
        m = QMenu(self)
        for d in G.sessions(self.cfg)[:12]:
            m.addAction(os.path.basename(d).replace("&", "&&"), lambda d=d: self.make_from_session(d)).setToolTip(d)
        if m.actions():
            m.addSeparator()
        m.addAction("Otra carpeta…", lambda: self.make_from_session(QFileDialog.getExistingDirectory(self, "La carpeta de la sesión")))
        m.setToolTipsVisible(True)
        m.exec(self.cursor().pos())

    def make_from_session(self, folder: str) -> None:
        import video.gather as G
        if folder:
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                items = G.from_session(folder)
            except OSError:
                items = []
            finally:
                QApplication.restoreOverrideCursor()
            self.make_from(items, os.path.basename(os.path.normpath(folder)))

    def make_from_library(self) -> None:
        from ai_order_files_ui import LibraryPicker
        d = LibraryPicker(self.cfg, self)
        if d.exec():
            rows = [d.rows[li.data(Qt.UserRole)] for li in d.grid.selectedItems()]
            items = [{"path": r["path"], "name": r["name"], "kind": MD.kind_of(r["path"]), "fav": False, "thumb": ""} for r in rows]
            items = [x for x in items if x["kind"] in ("photo", "video")]
            self.make_from(items, "", list(range(len(items))))
            if not items:
                self.say("Lo que has elegido no son fotos ni vídeos.")

    def make_from(self, items: list[dict], name: str = "", marked: list[int] | None = None) -> None:
        """`items` = [{path, name, kind, fav, thumb}]. Se eligen y se ordenan, y sale un vídeo nuevo."""
        if not items:
            self.say("En esa carpeta no hay fotos ni vídeos.")
            return
        d = MakeDialog(items, TONE, self._css(), marked, self.doc["format"], self)
        if d.exec():
            self.make_with(d.chosen(), d.seconds, name, d.shape)

    def make_with(self, paths: list[str], seconds, name: str = "", fmt: str = "16:9") -> None:
        import video.gather as G

        def go(b):
            if b.recs and self.save():
                self.open_doc(G.make(b.recs, seconds or None, name, fmt))
                self.ed.history.mark_unsaved()
                self.save()
            self._say_bad(b.bad)
        self.bring(paths, then=go)

    def _show_pos(self, on: bool) -> None:
        self.b_pos.setText("Posición  " + ("⌄" if on else "›"))
        for k in ("tx", "ty"):
            self.rows[k].setVisible(on)

    def two_lines(self) -> str:
        """El título elegido partido en dos, si es de una línea y va justo de ancho en esta forma; si no, «»."""
        kind, c = self.picked()
        if kind != "title" or "\n" in c["text"].strip() or " " not in c["text"].strip():
            return ""
        w, h = M.size_for(self.doc["format"], 540)
        got = title_image(c["text"], c["style"], w, h)
        if got is None or got[0].shape[1] < w * .8:
            return ""
        words = c["text"].split()
        i = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))))
        return " ".join(words[:i]) + "\n" + " ".join(words[i:])

    def _typed(self) -> None:
        if self.picked()[0] == "title":
            self._try(lambda: self.ed.do("Escribir", O.set_text, self.tl.sel, self.text.toPlainText(), key="texto"))

    def _ink_color(self) -> None:
        from PySide6.QtWidgets import QColorDialog
        c = QColorDialog.getColor(QColor(self.picked()[1]["style"]["color"]), self, "Color de la letra")
        if c.isValid():
            self.act("Color de la letra", O.set_text, self.tl.sel, color=c.name())

    def _step_dur(self, doc, cid, x) -> None:
        O.set_transition(doc, cid, M.find(doc, cid)[2]["trans"]["kind"], F(x, 10))

    def _color_all(self) -> None:
        col = self.picked()[1]["color"]
        ids = [c["id"] for t in M.tracks(self.doc, "video") for c in t["clips"]]
        self.act("Color a todos", O.set_color, ids, **{k: col[k] for k in (*M.COLOR_KEYS, "look", "amount")})

    def _format_menu(self) -> None:
        m = QMenu(self)
        self.fill_format(m)
        b = self.bt["format"]
        m.exec(b.mapToGlobal(QPoint(0, -m.sizeHint().height() - 8)))

    def fill_format(self, m: QMenu) -> None:
        for f, name in FMT.items():
            a = m.addAction(f"{name} · {f}", lambda f=f: self.act("Formato", O.set_format, f))
            a.setCheckable(True)
            a.setChecked(f == self.doc["format"])

    def relink(self) -> None:
        for m in list(self.lost):
            p = QFileDialog.getOpenFileName(self, f"¿Dónde está «{m.get('name')}»?")[0]
            if not p:
                return

            def go(p=p, m=m):
                r = look(p, self.cfg)
                self.ed.do("Volver a enlazar", O.relink, m["id"], r)
            self._try(go)

    # ------------------------------------------------------------- guardar y abrir
    def _autosave(self) -> None:
        if self.ed.history.dirty():
            try:
                STORE.autosave(self.cfg, self.doc)
            except OSError:
                self.say("⚠  No se puede guardar el vídeo: comprueba el espacio del disco.")

    def save(self) -> bool:
        if not self.ed.history.dirty():
            return True
        try:
            STORE.save(self.cfg, self.doc)
        except OSError:
            self.say("⚠  No se puede guardar el vídeo: comprueba el espacio del disco.")
            return False
        self.save_soon.stop()
        self.ed.history.mark_saved()
        return True

    def put_back(self, doc: dict) -> None:
        """El mismo vídeo en otro momento de su historial: Ctrl+Z empieza de nuevo desde ahí."""
        self.sound.voice.close()
        saved, name = self.ed.history.saved, self.doc["name"]
        self.player.stop()
        self.ed = O.Editor(doc)
        self.ed.history.saved = saved
        self.ed.on_change.append(self._changed)
        self._changed()
        if name != self.doc["name"]:
            self.renamed.emit()

    def open_doc(self, doc: dict) -> None:
        self.sound.voice.close()
        self.player.stop()
        self.ed = O.Editor(doc)
        self.ed.on_change.append(self._changed)
        self.player.t, self.tl.sel, self.tl.thumbs, self._sigs = F(0), "", {}, {}
        self.show_page("")
        self._changed(first=True)
        self.tl.fit()
        self.renamed.emit()

    def new_doc(self) -> None:
        if self.save():
            self.open_doc(M.new_project())

    @property
    def path(self) -> str:
        """El archivo del vídeo abierto; "" si aún no se ha guardado."""
        p = STORE.path_of(self.cfg, self.doc["id"])
        return p if os.path.isfile(p) else ""

    @property
    def fresh(self) -> bool:
        return not M.frames(self.doc)

    def open_path(self, path: str) -> bool:
        """Un montaje de aquí, o uno de fuera, que entra como otro (nunca pisa); fotos y vídeos sueltos, al que está abierto."""
        if os.path.splitext(path)[1].lower() != M.EXT:
            self.bring([path])
            return True
        try:
            home = os.path.dirname(os.path.abspath(path))
            if os.path.normcase(os.path.dirname(home)) == os.path.normcase(os.path.abspath(STORE.projects_dir(self.cfg))):
                try:
                    STORE.read(path)
                except ValueError:                       # uno de aquí, dañado: su última versión buena
                    STORE.repair(self.cfg, os.path.basename(home))
            pid = STORE.import_file(self.cfg, path)["id"]
            return pid == self.doc["id"] and bool(self.path) or self.open_project(pid)
        except (OSError, ValueError, KeyError, TypeError) as e:
            import errores
            errores.report(e, accion="video.abrir")
            self.say(f"No se ha podido abrir «{os.path.basename(path)}»: el archivo no se puede leer.")
            return False

    def open_project(self, pid: str) -> bool:
        ok = self.save()
        if ok:
            doc = STORE.recover(self.cfg, pid, STORE.load(self.cfg, pid), lambda: QMessageBox.question(
                self, "Vídeo", "PhootFlow se cerró sin guardar los últimos cambios de este vídeo. ¿Los recuperas?") == QMessageBox.Yes)
            self.open_doc(doc)
        return ok

    def _name_menu(self) -> None:
        m = QMenu(self)
        self.fill_name(m)
        m.exec(self.b_name.mapToGlobal(self.b_name.rect().bottomLeft()))

    def fill_name(self, m: QMenu) -> None:
        """Lo del vídeo entero: su nombre, otro nuevo o los de antes."""
        m.addAction("Cambiar el nombre…", self.rename)
        m.addAction("Vídeo nuevo", self.new_doc)
        m.addAction("Hacer un vídeo de una sesión de Events…", self.session_menu)
        m.addAction("Hacer un vídeo con lo de Library…", self.make_from_library)
        old = [r for r in STORE.list_projects(self.cfg) if r["id"] != self.doc["id"]][:12]
        if old:
            m.addSeparator()
            for r in old:
                m.addAction(r["name"].replace("&", "&&"), lambda r=r: self.open_project(r["id"]))

    def rename(self) -> None:
        name, ok = QInputDialog.getText(self, "Nombre del vídeo", "Nombre:", text=self.doc["name"])
        if ok and name.strip():
            self.act("Cambiar el nombre", lambda d: d.update(name=name.strip()))
            self.renamed.emit()
            self.resizeEvent()

    # ------------------------------------------------------------- exportar
    def export(self) -> None:
        if not self.b_export.isEnabled():
            if self.job is None:                             # el Exportar del marco siempre se puede pulsar
                self.say("Aún no hay nada que exportar: añade fotos o vídeos.")
            return
        why = X.check(self.doc)
        if why:
            self.say("⚠  " + " ".join(why))
            return
        import free_export_ui as FEU
        if not FEU.ask(self, "video"):                       # versión gratuita (D-274): qué sale limitado, una vez
            return
        import export_visible as EV
        from PySide6.QtCore import QStandardPaths
        folder = QStandardPaths.writableLocation(QStandardPaths.MoviesLocation)
        p = QFileDialog.getSaveFileName(self, "Guardar el vídeo", os.path.join(folder, EV.safe_name(self.doc["name"]) + ".mp4"), "Vídeo MP4 (*.mp4)",
                                        options=QFileDialog.DontConfirmOverwrite)[0]     # nunca pisa: si ya hay uno, «(2)»
        if p:
            self.export_to(p)

    def export_to(self, path: str) -> None:
        self.sound.voice.close()
        self.player.stop()
        self.save()
        self.job_from = self.path                      # al acabar puede haber otro abierto
        self.job = X.Export(self.doc, path, self.cfg).start()
        self.copies.hold(True)
        self.poll = QTimer(self)
        self.poll.setInterval(150)
        self.poll.timeout.connect(self._export_step)
        self.poll.start()
        self._sync()

    def _export_step(self) -> None:
        e = self.job
        if e.state == X.RUNNING:
            self._notices()
            return
        self.poll.stop()
        self.job = None
        self.copies.hold(False)
        if e.state == X.DONE:
            import export_visible as EV
            EV.note_exports([e.path], derived_from=self.job_from or None, module="video")
            self.say(f"✓  Guardado: {os.path.basename(e.path)}", "Abrir la carpeta", lambda: self._show(os.path.dirname(e.path)))
        elif e.state == X.FAILED:
            self.say("⚠  " + e.error)
        self._sync()

    @staticmethod
    def _show(folder: str) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))

    # ------------------------------------------------------------- soltar y cerrar
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.bring([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])
        e.acceptProposedAction()

    def mousePressEvent(self, e):
        self.setFocus()
        super().mousePressEvent(e)

    def save_now(self) -> bool:
        """Al dejar el módulo o soltarlo: suelta el micrófono, para de verse y se guarda."""
        self.sound.voice.close()
        self.player.stop()
        return not M.frames(self.doc) or self.save()

    def may_close(self) -> bool:
        """¿Se puede cerrar? Pregunta si se está sacando un vídeo y guarda."""
        if self.job is not None and QMessageBox.question(self, "Vídeo", "Se está guardando un vídeo. ¿Lo cancelas y cierras?") != QMessageBox.Yes:
            return False
        return self.save_now()

    def closeEvent(self, e):
        if self.gone:
            e.accept()
        elif self.may_close():
            self.shutdown()
            e.accept()
        else:
            e.ignore()

    gone = False

    def shutdown(self) -> None:
        if self.gone:
            return
        self.sound.voice.close()
        self.gone = True
        if self.job is not None:
            self.job.cancel()
            self.job.wait(20)
            self.job = None
        self.save_now()
        self.save_soon.stop()
        self.full_screen(False)
        if self.bringing is not None:
            self.bringing.cancel()
            self.bringing.wait()
        self.player.stop()
        self.render.finish()
        self.sounds.finish()
        self.copies.finish()
        self.closed.emit()


def main() -> int:
    """`python -m video`: la pantalla sola, si está encendida."""
    import sys

    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    if not wanted(QSettings("PhootFlow", "PhootFlow")):
        print(f"VIDEO está apagado. Para verlo: {ENV_VAR}=1")
        return 1
    from storage import home as H
    app = QApplication(sys.argv[:1])
    v = VideoView(H.data())
    v.setWindowTitle("PhootFlow · Video")
    v.resize(1600, 900)
    v.show()
    return app.exec()

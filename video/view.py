"""VIDEO, la pantalla mínima del Editor con el marco C (D-479, D-481, D-493; NORMAS_C.md): el vídeo a toda ventana y, encima, los grupos.

Arriba, el nombre y «Formato · Exportar»; abajo, la línea de tiempo y la barra de tareas; a la derecha, el panel de la tarea. Todo botón hace
algo del motor. Usa las piezas del marco (`shell_frame.Group`, `shell_buttons`), no copias.

**Apagada** hasta que David la vea: `wanted(ajustes)` = QSettings `video/encendido` o la variable `PHOOTFLOW_VIDEO`. El Shell aún no la conoce;
mientras, `python -m video` la abre sola si está encendida."""
from __future__ import annotations

import os
from fractions import Fraction as F

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractButton, QApplication, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QMenu, QMessageBox, QPlainTextEdit,
                               QPushButton, QVBoxLayout, QWidget)

import shell_frame as SF
import shell_inside as IN
import theme as T
import video.export as X
import video.light as LI
import video.media as MD
import video.model as M
import video.ops as O
import video.podcast_ui as PU
from video.make_ui import Bring, MakeDialog, look
from video.paint import title_image
from video.player import Copies, Player, Renderer, Sounds
import video_actions as VA
import video.sound_ui as SU
import video.voice as VO
from video.stage import Stage
from video.room import TONE, Room, Row, _secs
from video.store import STORE
from video.timeline import Timeline, clock

# lo propio de estas páginas; lo demás, `shell_inside`
PAGES = f"""
QLabel#vSoft {{ color: {T.TEXT_SOFT}; font-size: 14px; }}
QLabel#vNum {{ font-weight: 600; }}
QLabel#vSec {{ {T.ui_css(T.UI_TITLE)} font-size: 14px; font-weight: 600; color: {T.TEXT_SOFT}; padding: 8px 0 0 0; }}
"""
KEY, ENV_VAR = "video/encendido", "PHOOTFLOW_VIDEO"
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
BOTH = ("music", "split", "remove", "sound")
PARTS = (("cut", "Montar", ("add", "text", "clip", "step", "color", "format", *BOTH)), ("sound", "Sonido", ("record", "mix", "clean", "level", *BOTH)))
SAMPLES = {"record": ("88:88",), "mix": ("88",), "clean": ("sí",), "level": ("Tal como está", "Televisión"), "clip": ("888,8 s",), "step": ("Por negro",), "sound": ("200 %",), "format": ("16:9",)}      # lo más largo que enseñan: el ancho no baila
STEPS = {"": "Corte", "dissolve": "Suave", "black": "Por negro"}
PANELS = {"text": "Texto", "clip": "Trozo", "step": "Paso", "color": "Color", "sound": "Volumen", "record": "Grabar voz", "mix": "Pistas", "clean": "Limpiar", "level": "Nivel final",
          "pcams": "Cámaras", "pmics": "Voces", "ptalk": "Quién habla", "pquiet": "Silencios", "pshots": "Planos"}


def wanted(settings) -> bool:
    v = os.environ.get(ENV_VAR, "").strip()
    return SF._bool(v) if v else SF._bool(settings.value(KEY))


def shape_of(recs: list[dict]) -> str:
    """La forma de lo que se trae, si todo lo que se ve es igual de vertical o de cuadrado: un vídeo del móvil no entra recortado. "" si no."""
    got = set()
    for r in recs:
        if r["kind"] in ("video", "photo") and r.get("w") and r.get("h"):
            k = r["w"] / r["h"]
            got.add("9:16" if k < .8 else "1:1" if .95 < k < 1.05 else "")
    return got.pop() if len(got) == 1 else ""


class VideoView(Room):
    TASKS, PARTS, SAMPLES, PANELS, STORE, EDITOR, M = TASKS, PARTS, SAMPLES, PANELS, STORE, O.Editor, M
    HEAD = ("El vídeo abierto: cambiarle el nombre, otro nuevo o los de antes", "Guardar el vídeo en MP4 (Ctrl+E)")
    WHAT, TITLE, NAMING = "el vídeo", "Vídeo", "Nombre del vídeo"

    def __init__(self, cfg: str, doc: dict | None = None):
        super().__init__()
        T.load_ui_fonts()
        self.cfg, self.im, self.open_page, self.job, self.full = cfg, None, "", None, None
        self.part, self.sound, self.pod = self.PARTS[0][0], None, None
        self.lost: list = []
        self.motions: dict = {}                        # original de una animación → cómo está (`video.over.state`)
        self.editing, self.later = "", set()           # la que se ha ido a editar a MOTION; las que se han dejado para luego
        self.overlays = None
        self.bringing, self.count = None, (0, 0)
        self.setObjectName("videoView")
        self.setMinimumSize(980, 620)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAcceptDrops(True)
        self.setStyleSheet(self._css())
        X.clean_leftovers(cfg)
        LI.clean(cfg)
        self.ed = O.Editor(doc or self.new_project())
        self.ed.on_change.append(self._changed)
        self.player = Player(cfg, lambda: self.seen, self)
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
        self._attach()

    def _attach(self) -> None:
        VA.attach(self)

    @property
    def seen(self) -> dict:
        """El vídeo que se ve: el montaje o, en Podcast, los planos de la charla."""
        return self.pod.seen() if self.pod is not None and self.part == "pod" else self.ed.doc

    def has(self) -> bool:
        return self.pod.has() if self.part == "pod" else M.frames(self.doc) > 0

    def shape(self) -> tuple[int, int]:
        return M.FORMATS[self.doc["format"]]

    def lost_paths(self) -> set:
        return {m["path"] for m in self.lost}

    # ------------------------------------------------------------- montar
    def _css(self) -> str:
        return super()._css() + SU.css(TONE) + PU.css(TONE)

    def _groups(self) -> None:
        self.stage = Stage(self, TONE)
        self.tl = Timeline(self, TONE)
        self.tl.seeked.connect(self.player.seek)
        self.tl.picked.connect(lambda _id: self._sync())
        self.tl.dropped.connect(lambda ps, t: self.bring(ps, t))
        super()._groups()

    def _begin(self, v) -> None:
        self.b_start = self._begin_text(v, "Empieza tu vídeo", "Trae fotos y vídeos, o suéltalos aquí. No se copian ni se cambian.", "Añadir fotos y vídeos",
                                        lambda: self.press("pcams" if self.part == "pod" else "add"))
        h = QHBoxLayout()
        h.addStretch(1)
        self.b_session = self._frame_button(self.session_menu, "Desde una sesión de Events", "", "Eliges fotos y vídeos de una sesión y sale montado", arrow=True)
        self.b_library = self._frame_button(self.make_from_library, "Desde Library", "", "Eliges fotos y vídeos de Library y sale montado")
        h.addWidget(self.b_session)
        h.addWidget(self.b_library)
        self.starters = [self.b_session, self.b_library]
        self.l_start = [v.itemAt(i).widget() for i in range(v.count()) if isinstance(v.itemAt(i).widget(), QLabel)]
        h.addStretch(1)
        v.addLayout(h)

    def _begin_words(self) -> None:
        pod = self.part == "pod"
        for q, t in zip(self.l_start, ("Monta tu podcast", "Trae los vídeos de cada cámara y el sonido de cada micrófono: se ponen a la vez solos.") if pod else
                        ("Empieza tu vídeo", "Trae fotos y vídeos, o suéltalos aquí. No se copian ni se cambian.")):
            q.setText(t)
        self.b_start.set_word("Elegir cámaras y micrófonos" if pod else "Añadir fotos y vídeos")
        for b in self.starters:
            b.setVisible(not pod)

    def _pages(self) -> None:
        self._panel()
        self.stack.setStyleSheet(PAGES + SU.css(TONE) + PU.css(TONE))
        IN.dress(self.stack, "video", "PF-VID")
        page, sec = self._page, self._section

        def row(lay, key, name, lo, hi, start, label, fn, **kw):
            r = self.rows[key] = Row(name, lo, hi, start, **kw)
            r.live.connect(lambda x: self._try(lambda: self.ed.preview(fn, self.tl.sel, x)))
            r.done.connect(lambda: self.ed.settle(label))
            lay.addWidget(r)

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
        self.font_box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)      # el nombre más largo no decide lo ancho del panel
        self.font_box.setMinimumContentsLength(8)
        self.font_box.setAccessibleName("Letra")
        self.font_box.activated.connect(lambda _i: self.act("Letra", O.set_text, self.tl.sel, font=self.font_box.currentText()))
        p.addWidget(self.font_box)
        self.b_ink = QPushButton("Color de la letra…")
        self.b_ink.clicked.connect(self._ink_color)
        p.addWidget(self.b_ink)
        row(p, "size", "Tamaño", 3, 30, 9, "Tamaño del título", lambda d, c, x: O.set_text(d, c, size=x), unit=str)
        self.b_pos, q = self._fold(p, "Posición", "También se arrastra en la propia imagen")
        row(q, "tx", "De izquierda a derecha", 0, 100, 50, "Mover el título", lambda d, c, x: O.set_text(d, c, x=x / 100), unit=pct)
        row(q, "ty", "De arriba abajo", 0, 100, 82, "Mover el título", lambda d, c, x: O.set_text(d, c, y=x / 100), unit=pct)
        p.addStretch(1)
        p = page("clip")
        self.b_join = QPushButton("Unir con el siguiente")
        self.b_join.setToolTip("Vuelve a juntar lo que se partió (Ctrl+J)")
        self.b_join.clicked.connect(lambda: self.press("join"))
        p.addWidget(self.b_join)
        row(p, "dur", "Duración", 1, 200, 40, "Duración", lambda d, c, x: O.set_duration(d, [c], F(x, 10)), unit=_secs)
        h = QHBoxLayout()                              # lo más usado cabe sin desplazarse también a 1366: las dos juntas y la posición, plegada
        h.setSpacing(8)
        p.addLayout(h)
        row(h, "fin", "Entrada", 0, 50, 0, "Entrada suave", lambda d, c, x: O.set_fades(d, c, fade_in=F(x, 10)), unit=_secs)
        row(h, "fout", "Salida", 0, 50, 0, "Salida suave", lambda d, c, x: O.set_fades(d, c, fade_out=F(x, 10)), unit=_secs)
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
        for k, tip in (("fin", "Entrada suave"), ("fout", "Salida suave")):
            self.rows[k].setToolTip(tip + ": aparece o se va poco a poco")
            self.rows[k].bar.setAccessibleName(tip)
            self.rows[k].bar.setMinimumWidth(40)
        self.b_frame, q = self._fold(q, "Posición", "También se arrastra en la propia imagen")
        row(q, "fx", "De izquierda a derecha", 0, 100, 50, "Encuadre", lambda d, c, x: O.set_frame(d, c, x=x / 100), unit=pct)
        row(q, "fy", "De arriba abajo", 0, 100, 50, "Encuadre", lambda d, c, x: O.set_frame(d, c, y=x / 100), unit=pct)
        b = QPushButton("Volver al centro")
        b.clicked.connect(lambda: self.act("Encuadre", O.set_frame, self.tl.sel, x=.5, y=.5, zoom=1.0, fit="fill"))
        q.addWidget(b)
        p.addWidget(self.frame_box)
        self.motion_box = QWidget()
        q = QVBoxLayout(self.motion_box)
        q.setContentsMargins(0, 0, 0, 0)
        self.l_motion = QLabel()
        self.l_motion.setObjectName("vSoft")
        self.l_motion.setWordWrap(True)
        self.b_motion = QPushButton("Editar en Motion")
        self.b_motion.setToolTip("Se abre en Motion con este vídeo detrás. Al volver, aquí ya está cambiada")
        self.b_motion.clicked.connect(lambda: self.edit_motion(self.tl.sel))
        self.b_shot = QPushButton("Editar en Cinematics")
        self.b_shot.setToolTip("Se abre su rodaje. Lo que cambies se trae desde allí, con «A Video»")
        self.b_shot.clicked.connect(lambda: self.edit_shot(self.doc["media"][self.picked()[1]["media"]]["orig"]))
        self.frame_box.layout().addWidget(self.b_shot)
        self.b_fresh = QPushButton("Actualizar")
        self.b_fresh.clicked.connect(lambda: self.update_motion([self.doc["media"][self.picked()[1]["media"]]["orig"]]))
        row(q, "msize", "Tamaño", 5, 200, 100, "Tamaño de la animación", lambda d, c, x: O.set_place(d, c, size=x / 100), unit=pct)
        for w in (self.b_motion, self.b_fresh, self.l_motion):
            q.addWidget(w)
        self.b_place, q = self._fold(q, "Posición", "También se arrastra en la propia imagen")
        row(q, "mx", "De izquierda a derecha", 0, 100, 50, "Mover la animación", lambda d, c, x: O.set_place(d, c, x=x / 100), unit=pct)
        row(q, "my", "De arriba abajo", 0, 100, 50, "Mover la animación", lambda d, c, x: O.set_place(d, c, y=x / 100), unit=pct)
        p.addWidget(self.motion_box)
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
        self.look.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)      # el nombre más largo no decide lo ancho del panel
        self.look.setMinimumContentsLength(8)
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
        self.b_song = QPushButton("Editar en Music")
        self.b_song.setToolTip("Se abre la canción. Al volver, tú decides si aquí se cambia")
        self.b_song.clicked.connect(lambda: self.edit_song(self.doc["media"][self.picked()[1]["media"]]["orig"]))
        p.addWidget(self.b_song)
        self.b_newer = QPushButton("Actualizar")
        self.b_newer.clicked.connect(lambda: self.update_songs([self.doc["media"][self.picked()[1]["media"]]["orig"]]))
        p.addWidget(self.b_newer)
        self.b_line = QPushButton("Punto de volumen en el cursor")
        self.b_line.setToolTip("Con dos o más, el volumen va de uno a otro. También con doble clic sobre la onda, en Sonido")
        self.b_line.clicked.connect(self._point_here)
        p.addWidget(self.b_line)
        self.b_flat = QPushButton("Quitar los puntos")
        self.b_flat.clicked.connect(lambda: self.act("Quitar los puntos", O.clear_points, self.tl.sel))
        p.addWidget(self.b_flat)
        p.addStretch(1)
        self.sound = SU.Pages(self, page, sec)
        self.pod = PU.Pod(self, page, sec)

    def _keys(self) -> None:
        self.put_keys(self)
        self._play_keys(self)
        for b in self.panel.findChildren(QAbstractButton):
            b.setFocusPolicy(Qt.TabFocus)              # un clic no se queda con el Espacio

    def put_keys(self, w) -> None:
        """Las teclas de montar, en `w` y lo que lleva dentro."""
        self._put_keys(w, {"S": lambda: self.press("split"), "Delete": lambda: self.press("remove"), "Backspace": lambda: self.press("remove"),
                              "Ctrl+J": lambda: self.press("join"), "Ctrl+I": lambda: self.press("add"), "Ctrl+Z": self.undo, "Ctrl+Y": self.redo,
                              "Ctrl+Shift+Z": self.redo, "Ctrl+E": self.export, "Ctrl+S": self.save, "Ctrl++": lambda: self.line_now().zoom(1.4),
                              "Ctrl+-": lambda: self.line_now().zoom(1 / 1.4), "Ctrl+0": lambda: self.line_now().fit(), "Esc": self._esc})

    def _play_keys(self, w) -> None:
        self._put_keys(w, {"Space": self._space, "Left": lambda: self.step(-1), "Right": lambda: self.step(1), "Home": lambda: self.player.seek(0),
                           "End": lambda: self.player.seek(M.duration(self.seen)), "F": self.full_screen})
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
    def line_now(self):
        return self.pod.line if self.part == "pod" else self.tl

    def lay_side(self, r) -> int:
        return self.pod.lay(r)

    def lay_picture(self, r) -> None:
        super().lay_picture(r)
        self.pod.place_offer()

    def resizeEvent(self, _e=None):
        super().resizeEvent(_e)
        if self.pod is not None:
            self.pod.place_offer()

    # ------------------------------------------------------------- imagen, hora y sonido
    def _ask(self, light: bool = True) -> None:
        if not M.frames(self.seen):
            self.im = None
            return
        w = self.full or self.stage
        r, dpr = w.picture(), w.devicePixelRatioF()
        k = min(1.0, 1080 / max(1, min(r.width(), r.height()) * dpr))
        self.render.ask(self.seen, self.player.t, max(2, int(r.width() * dpr * k)), max(2, int(r.height() * dpr * k)), light=light)
        if light and not self.player.playing:
            self.sharp.start()

    def _ready(self, what, im) -> None:
        tag, _t, doc = what
        if tag[0] == "cam":
            self.pod.got(tag[1], im)
        elif tag == "view":
            self.im, self.im_of = im, doc
            if self.want_thumb and doc is self.seen:
                self.want_thumb = False
                VA.late_thumb(self)
            (self.full or self.stage).update()
        else:
            self.tl.thumbs[tag[1]] = im
            self.tl.update()

    def _at(self, t) -> None:
        self._ask()
        if self.part == "pod":
            self.pod.moved(t)
            self.l_time.setText(f"{clock(t, True)} / {clock(M.duration(self.seen), True)}")
            return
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
        self.pod.sync()
        self.stage.update()

    def _heard(self) -> None:
        self.player.refresh_sound()
        self._gain()
        self.tl.update()
        self.pod.line.update()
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
        final = self.doc.get("final") if self.part != "pod" else None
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
        self.start.setVisible(not self.has())
        self._begin_words()
        if self.ed._base is None:                      # al soltar, no a cada paso del arrastre
            self._thumbs()
            self._want_sound()
            self.copies.want(self.doc)
            if not first:
                self.save_soon.start()
        self._gain()
        if self.player.t >= max(F(1, 1000), M.duration(self.seen)):
            self.player.seek(M.duration(self.seen))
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
               "step": i > 0, "color": kind == "video", "sound": bool(m and m["kind"] not in M.SILENT), "record": True,
               "mix": M.frames(self.doc) > 0, "clean": bool(m and m["kind"] not in M.SILENT), "level": M.frames(self.doc) > 0}
        pod, mine = self.part == "pod", next(ts for k, _w, ts in self.PARTS if k == self.part)
        can.update({k: self.pod.can(k) for k in (*PU.PAGES, "pedit")} if pod else {})
        away = [t for _k, _w, ts in self.PARTS for t in ts if t not in mine]
        for k, b in self.bt.items():
            b.setEnabled(can.get(k, True))
            b.setVisible(k not in away)
        for k, b in self.picks.items():
            b.set_on(k == self.part)
        if pod:
            self.bt["pedit"].set_value(self.pod.value("pedit"))
        else:
            for k in PARTS[1][2]:
                self.bt[k].set_value(self.sound.value(k))
            tr = c.get("trans") if c else None
            self.bt["clip"].set_value(_secs(round(c["dur"] * 10)) if c else "")
            self.bt["step"].set_value(STEPS[tr["kind"] if tr else ""] if i > 0 else "")
            self.bt["format"].set_value(self.doc["format"])
            self.bt["sound"].set_value(f"{round(c['volume'] * 100)} %" if can["sound"] else "")
        if self.tl.big:
            self.tl.put_heads()
        self.b_join.setVisible(0 <= i < len(clips) - 1 and O.can_join(self.doc, c["id"], clips[i + 1]["id"]))
        if self.open_page and not can.get(self.open_page, True) or self.open_page == "text" and kind != "title":
            self.show_page("")
        for k, b in self.bt.items():
            b.set_on(k == self.open_page)
        self.pod.sync()
        self.stage.setAttribute(Qt.WA_TransparentForMouseEvents, pod)
        self.b_name.set_text(self.b_name.fontMetrics().elidedText(self.doc["name"], Qt.ElideRight, 260))
        self.b_undo.setEnabled(self.ed.history.can_undo())
        self.b_redo.setEnabled(self.ed.history.can_redo())
        self.b_export.setEnabled(self.has() and self.job is None and self.pod.work is None)
        for b in (self.b_back, self.b_play, self.b_next, self.b_full):
            b.setEnabled(self.has())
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
        self.motion_box.setVisible(kind == "motion")
        if kind == "motion":
            for k, v in (("msize", c["place"]["size"]), ("mx", c["place"]["x"]), ("my", c["place"]["y"])):
                R[k].set(round(v * 100))
            now = self.motions.get(m["orig"], "ok")
            self.b_fresh.setVisible(now == "changed")
            self.l_motion.setText({"changed": "Ha cambiado en Motion. Aquí sigue como estaba.",
                                   "missing": "El original ya no está. Aquí se guarda una copia: al editarla se recupera."}.get(now, ""))
            self.l_motion.setVisible(now != "ok")
        if kind == "video":
            self.b_shot.setVisible(any(x is m for x in self.shots()))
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
            song = bool(m) and any(x is m for x in self.songs())
            now = self.motions.get(m["orig"], "ok") if song else "ok"
            self.b_song.setVisible(song and now != "missing")
            self.b_newer.setVisible(now == "changed")
            if song and not self.l_sound.text():
                self.l_sound.setText({"changed": "Ha cambiado en Music. Aquí sigue como estaba.",
                                      "missing": "La canción ya no está en Music. Aquí se guarda su sonido."}.get(now, ""))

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

    def _want_sound(self) -> None:
        self.sounds.want(self.doc)
        if self.pod.has() and self.part == "pod":
            seen, doc = self.seen, self.doc
            ears = [{"id": m, "media": m, "start": F(0), "in": F(0), "dur": F(1), "volume": 1.0} for m in {s["media"] for _i, s in self.pod.line.voices()} if doc["media"][m].get("sound", True)]
            self.sounds.want(dict(seen, tracks=[*seen["tracks"], M.new_track("audio", clips=ears)]))      # y la onda de cada voz

    def part_for(self, last: str) -> str:
        """La parte con la que empieza el marco: la última que se usó."""
        return last if last in [k for k, _w, _t in self.PARTS] else self.part

    def set_part(self, part: str) -> None:
        """Montar o Sonido: cambia la barra y la línea de tiempo."""
        if part == self.part or part not in [k for k, _w, _t in self.PARTS]:
            return
        if self.open_page and self.open_page not in [t for k, _w, ts in self.PARTS if k == part for t in ts] and any(self.open_page in ts for _k, _w, ts in self.PARTS):
            self.show_page("")
        self.player.stop()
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
            w.setEnabled(not busy and (w is self.tl or self.has()))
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
            text, word, do = self.job_notice()
        elif self.pod.work is not None:
            text, word, do = self.pod.notice()
        elif self.bringing is not None:
            text, word, do = f"Leyendo {self.count[0] + 1} de {self.count[1]}…", "Cancelar", self.bringing.cancel
        elif self.lost:
            n = len(self.lost)
            text = f"⚠  No se encuentra «{self.lost[0].get('name')}»." if n == 1 else f"⚠  No se encuentran {n} archivos de este vídeo."
            word, do = "Buscar…", self.relink
        elif self._said:
            text, word, do = self._said
        elif self.part != "pod" and self.doc.get("podcast") and not M.frames(self.doc) and hasattr(self.window(), "switch"):
            text, word, do = "Este trabajo es una charla: ahora se hace en Podcast.", "Abrir en Podcast", self.to_podcast
        elif old := self._old_motions():
            name = next((m["name"] for m in self.doc["media"].values() if m.get("orig") == old[0]), "")
            if shots := [o for o in old if isinstance(o, tuple)]:
                name = next((m["name"] for m in self.shots() if (m["orig"], m["shot"]) == shots[0]), "")
                self._show_notice(f"«{name}» ha cambiado en Cinematics." if len(shots) == 1 else f"{len(shots)} planos han cambiado en Cinematics.", "Actualizar",
                                  lambda: self.edit_shot(shots[0][0], [s for o, s in shots if o == shots[0][0]]), later=lambda: (self.later.update(shots), self._sync()))
                return
            if songs := [o for o in old if o in {m["orig"] for m in self.songs()}]:
                name = next(m["name"] for m in self.songs() if m["orig"] == songs[0])
                self._show_notice(f"«{name}» ha cambiado en Music." if len(songs) == 1 else f"{len(songs)} canciones han cambiado en Music.", "Actualizar",
                                  lambda: self.update_songs(songs), later=lambda: (self.later.update(songs), self._sync()))
                return
            text = f"«{name}» ha cambiado en Motion." if len(old) == 1 else f"{len(old)} animaciones han cambiado en Motion."
            self._show_notice(text, "Actualizar", lambda: self.update_motion(old), later=lambda: (self.later.update(old), self._sync()))
            return
        self._show_notice(text, word, do, alert=bool(mic))

    # ------------------------------------------------------------- mandos
    def picked(self) -> tuple[str, dict | None]:
        try:
            t, _i, c = M.find(self.doc, self.tl.sel)
            return "motion" if "place" in c else t["kind"], c
        except M.VideoError:
            return "", None

    # el historial de abajo (`video_actions.RecipeHistory`)
    im_of, want_thumb = None, False

    def _esc(self) -> None:
        if self.sound.voice.state != VO.CLOSED:
            self.sound.voice.stop()
            return
        if not self.tl.cancel_drag() and not self.stage.cancel_drag() and not self.pod.line.cancel_drag():
            if self.open_page:
                self.show_page("")
            else:
                self.tl.choose("")

    def show_page(self, key: str) -> None:
        was, self.open_page = self.open_page, key
        self.sound.left_page(was, key)
        part = self.part if any(k == self.part and key in ts for k, _w, ts in self.PARTS) else next((k for k, _w, ts in self.PARTS if key in ts), self.part)
        if part != self.part:
            self.set_part(part)
        if key == "record" and was != key:
            self.sound.find_mics()
        if key == "level" and was != key:
            self._gain()
        self.panel.setVisible(bool(key) and self.mc is None)
        if key:
            self.p_title.setText(self.PANELS[key])
            self.stack.setCurrentWidget(self.page[key])
            self.pod.fill()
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
        if key == "pcams" and not self.pod.has():
            return self.pod.setup()
        if key in self.bt and not self.bt[key].isEnabled():
            return
        if key == "pedit":
            self.to_montar()
        elif key == "add":
            self.from_disk()
        elif key == "music":
            self._music_menu() if self._my_songs() else self._music_file()      # con canciones hechas en MUSIC, se elige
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
        b = Bring(self.cfg, paths, songs=self.STORE.song_dir(self.cfg, self.doc["id"]))
        b.run()
        return self._put(b, at)

    def bring(self, paths: list[str], at=None, then=None) -> None:
        """Lee los archivos en un hilo y los pone (o los da a `then`). Uno cada vez."""
        for p in [p for p in paths if p.lower().endswith(".pfmotion")]:
            self.add_motion(p, at)
        paths = [p for p in paths if not p.lower().endswith(".pfmotion")]
        if not paths or self.bringing is not None:
            return
        b = self.bringing = Bring(self.cfg, paths, self, self.STORE.song_dir(self.cfg, self.doc["id"]))
        pid = self.doc["id"]
        self.count = (0, len(paths))
        b.step.connect(lambda i, n: (setattr(self, "count", (i, n)), self._notices()))
        b.finished.connect(lambda: self._brought(b, at, then, pid))
        b.start()
        self._notices()

    def _brought(self, b, at, then, pid) -> None:
        self.bringing = None
        if pid != self.doc["id"]:                      # se ha abierto otro vídeo: el sonido de una canción se quedó en la carpeta del suyo
            b.recs = [r for r in b.recs if not r.get("song")]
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
            turned = "" if was or self.ed.history.undo_stack else shape_of(recs)      # solo al estrenarlo: lo que se eligió manda
            turned = turned if turned != self.doc["format"] else ""
            self.act("Añadir", lambda doc: (put(doc), turned and O.set_format(doc, turned)))
            if turned:
                self.say(f"El montaje se ha puesto en {turned}, como lo que has traído. Se cambia en Formato.")
            if last:
                self.tl.choose(last[0]["id"])
            if not was:
                self.tl.fit()
        self._say_bad(bad)
        return len(recs)

    # ------------------------------------------------------------- animaciones de MOTION encima del vídeo
    def _keep_motion(self, path: str) -> dict | None:
        import motion.paint as MP
        import video.over as OV
        MP.load_fonts(self.cfg)
        try:
            return self._try(lambda: OV.keep(self.STORE.motion_dir(self.cfg, self.doc["id"]), path))
        except OSError:
            self.say("No se ha podido guardar la animación con el vídeo: puede que no quede sitio en el disco.")
            return None

    def add_motion(self, path: str, at=None) -> dict | None:
        """La pone encima del vídeo donde está el cursor, con su fondo transparente."""
        rec = self._keep_motion(path)
        if rec is None:
            return None
        self.player.stop()
        empty = not self.has()
        if empty and rec["w"] != rec["h"]:
            self.act("Formato", O.set_format, "16:9" if rec["w"] > rec["h"] else "9:16")
        c = self.act("Poner la animación", O.add_motion, rec, self.player.t if at is None else at)
        if c:
            self.tl.choose(c["id"])
            self.show_page("clip")
            if empty:
                self.tl.fit()
        return c

    def motion_clips(self, orig: str) -> list[dict]:
        """Los trozos que salieron de esa animación."""
        key = os.path.normcase(os.path.abspath(orig)) if orig else None
        return [c for t in M.tracks(self.doc, "title") for c in t["clips"] if "place" in c and os.path.normcase(self.doc["media"][c["media"]].get("orig") or "") == key]

    def look_motions(self) -> None:
        """Mira si han cambiado en MOTION. La que se fue a editar desde aquí se pone al día; las demás, se avisa."""
        import video.over as OV
        ms = [self.doc["media"][i] for i in M.used_media(self.doc) if self.doc["media"][i]["kind"] == "motion"]
        self.motions = {m["orig"]: OV.state(m) for m in ms}
        shots = self.shots()
        if shots:
            import cinematics.to_video as TV
            self.motions.update({(m["orig"], m["shot"]): TV.state(m) for m in shots})
        if songs := self.songs():
            import video.songs as SG
            for m in songs:                            # dos copias de la misma, de días distintos: con una vieja basta para avisar
                if self.motions.get(m["orig"], "ok") == "ok":
                    self.motions[m["orig"]] = SG.state(m)
        back, self.editing = self.editing, ""
        if back and self.motions.get(back) == "changed":
            self.update_motion([back])
        else:
            self._sync()

    def update_motion(self, origs: list[str]) -> None:
        recs = [r for r in map(self._keep_motion, origs) if r]
        if recs:
            self.act("Actualizar la animación", lambda d: [O.update_motion(d, r) for r in recs])
            self.look_motions()

    # ------------------------------------------------------------- canciones de MUSIC (`video.songs`)
    def songs(self) -> list[dict]:
        """Las fichas de las canciones que se usan, solo si MUSIC está encendido."""
        import music
        return [m for m in (self.doc["media"][i] for i in M.used_media(self.doc)) if m.get("song")] if music.on() else []

    def update_songs(self, origs: list[str]) -> None:
        """Las trae como están ahora, en un solo paso de Ctrl+Z."""
        def put(b):
            if b.recs:
                self.act("Actualizar la canción", lambda d: [O.update_song(d, r) for r in b.recs])
            self._say_bad(b.bad)
            self.look_motions()
        self.player.stop()
        self.bring(origs, then=put)

    def edit_song(self, orig: str) -> None:
        shell = self._shell()
        if shell is None or not os.path.isfile(orig):
            self.say("La canción ya no está en Music. Aquí se guarda su sonido." if shell else "Para eso hay que abrir Video dentro de PhootFlow.")
            return
        self.player.stop()
        if self.save():
            shell.open_in("music", orig, "video", True)

    def _my_songs(self) -> list[dict]:
        import music
        if not music.on():
            return []
        from music.store import STORE as SS
        return SS.list_projects(self.cfg)[:12]

    def fill_music(self, m: QMenu) -> None:
        for r in self._my_songs():
            m.addAction(r["name"].replace("&", "&&"), lambda p=r["path"]: self.bring([p]))
        m.addSeparator()
        m.addAction("Un archivo del equipo…", self._music_file)

    def _music_menu(self) -> None:
        m = QMenu(self)
        self.fill_music(m)
        b = self.bt["music"]
        m.exec(b.mapToGlobal(QPoint(0, -m.sizeHint().height() - 8)))

    def _music_file(self) -> None:
        ps = QFileDialog.getOpenFileNames(self, "Añadir música", "", f"Sonido ({' '.join('*' + e for e in MD.AUDIO_EXT)})")[0]
        self.bring(ps[:1])

    # ------------------------------------------------------------- planos de CINEMATICS (`cinematics.to_video`)
    def put_shots(self, cards: list[dict]) -> None:
        """Planos ya hechos, en orden y enlazados: el que ya estaba se pone al día en su sitio, y los demás van detrás."""
        if self.bringing is not None:                  # está leyendo otra cosa: en cuanto acabe
            QTimer.singleShot(200, lambda: self.put_shots(cards))
            return
        by = {os.path.normcase(os.path.abspath(c["path"])): c for c in cards}

        def put(b):
            for r in b.recs:
                r.update(by[os.path.normcase(os.path.abspath(r["path"]))])
            old = [r for r in b.recs if O.shot_clips(self.doc, r["orig"], r["shot"])]
            if old:
                self.act("Actualizar los planos", lambda d: [O.update_shot(d, r) for r in old])
            b.recs = [r for r in b.recs if r not in old]
            if b.recs or b.bad:
                self._put(b)
            self.look_motions()
        self.bring([c["path"] for c in cards], then=put)

    def shots(self) -> list[dict]:
        """Las fichas de los planos de CINEMATICS que se usan, solo si CINEMATICS está encendido."""
        import video_shell as VS
        return [m for m in (self.doc["media"][i] for i in M.used_media(self.doc)) if m.get("shot")] if VS.has("ws:cinematics") else []

    def edit_shot(self, orig: str, sids: list[str] | None = None) -> None:
        """Se abre su rodaje. Con `sids`, además, se ponen al día esos planos."""
        shell = self._shell()
        if shell is None or not os.path.isfile(orig):
            self.say("El rodaje ya no está. Aquí se queda el plano como estaba." if shell else "Para eso hay que abrir Video dentro de PhootFlow.")
            return
        self.player.stop()
        if self.save() and shell.open_in("ws:cinematics", orig, "video", True) and sids:
            shell._ws_views()["ws:cinematics"].film.to_video(sids, next((m["quality"] for m in self.shots() if m["shot"] in sids and m.get("quality")), "normal"))

    def _old_motions(self) -> list[str]:
        songs = {m["orig"] for m in self.songs()}
        return [o for o, s in self.motions.items() if s == "changed" and o not in self.later and (o in songs or isinstance(o, tuple) or not o.lower().endswith(".pfmusic"))]

    def _shell(self):
        return next((w for w in (self.window(), *QApplication.topLevelWidgets()) if hasattr(w, "open_in") and hasattr(w, "made")), None)

    def edit_motion(self, cid: str) -> None:
        """Se abre en MOTION con este vídeo detrás; al volver, aquí ya está cambiada."""
        shell = self._shell()
        c = M.find(self.doc, cid)[2]
        m = self.doc["media"][c["media"]]
        if shell is None:
            self.say("Para eso hay que abrir el Editor dentro de PhootFlow.")
            return
        orig = m["orig"]
        if not os.path.isfile(orig):                   # el original se borró: vuelve desde la copia que se guarda aquí
            from motion.store import STORE as MS
            try:
                d = MS.import_file(self.cfg, m["path"])
            except (OSError, ValueError):
                self.say(f"No se puede recuperar «{m['name']}».")
                return
            new = MS.path_of(self.cfg, d["id"])
            self.act("Recuperar la animación", lambda doc: [x.update(orig=new) for x in doc["media"].values() if x.get("orig") == orig])
            orig = new
        self.player.stop()
        if not self.save():
            return
        self.editing = orig
        if shell.open_in("motion", orig, "video", True):
            shell.motion.show_behind(cid)

    def showEvent(self, e):
        super().showEvent(e)
        if self.sound is not None:
            self.look_motions()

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
        import shell_inside_old as OLD
        OLD.wear(d, "video")                            # con el marco nuevo, como lo demás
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
        d = MakeDialog(items, TONE, IN.mode_of(self.stack), marked, self.doc["format"], self)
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

    @staticmethod
    def _fold(lay, name: str, tip: str) -> tuple:
        """Lo que se toca menos, plegado: (el botón que lo abre, su columna)."""
        b, box = QPushButton(name + "  ›"), QWidget()
        b.setObjectName("inQuiet")
        b.setCheckable(True)
        b.setToolTip(tip)
        b.setAccessibleName(name)
        q = QVBoxLayout(box)
        q.setContentsMargins(0, 0, 0, 0)
        box.hide()

        def show(on: bool) -> None:
            b.setText(name + ("  ⌄" if on else "  ›"))
            box.setVisible(on)
        b.toggled.connect(show)
        lay.addWidget(b)
        lay.addWidget(box)
        return b, q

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

    def menu_of(self, key: str):
        if key == "music":
            return self.fill_music if self._my_songs() else None
        return {"format": self.fill_format, "add": self.fill_add}.get(key)

    def fill_add(self, m: QMenu) -> None:
        m.addAction("Fotos y vídeos…\tCtrl+I", self.from_disk)
        self.fill_motion(m.addMenu("Una animación de Motion"))

    def fill_motion(self, m: QMenu) -> None:
        from motion.store import STORE as MS
        rows = MS.list_projects(self.cfg)[:12]
        for r in rows:
            m.addAction(r["name"].replace("&", "&&"), lambda p=r["path"]: self.add_motion(p))
        if not rows:
            m.addAction("Aún no hay ninguna: se hacen en Motion").setEnabled(False)

    def from_disk(self) -> None:
        import engine as E
        exts = sorted({*MD.VIDEO_EXT, *E.IMG_EXT, *E.RAW_EXT})
        self.bring(QFileDialog.getOpenFileNames(self, "Añadir fotos y vídeos", "", f"Fotos y vídeos ({' '.join('*' + e for e in exts)})")[0])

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
        self.pod.close()
        self.player.stop()
        self.ed = O.Editor(doc)
        self.ed.on_change.append(self._changed)
        self.player.t, self.tl.sel, self.tl.thumbs, self._sigs = F(0), "", {}, {}
        self.editing, self.later = "", set()
        self.show_page("")
        PU.sweep(self.cfg, self.doc, self.STORE)
        self._changed(first=True)
        self.tl.fit()
        self.pod.line.fit()
        self.look_motions()
        self.renamed.emit()

    @property
    def fresh(self) -> bool:
        return not M.frames(self.doc) and not self.doc.get("podcast")

    def open_path(self, path: str) -> bool:
        """Un montaje de aquí, o uno de fuera, que entra como otro (nunca pisa); fotos y vídeos sueltos, al que está abierto."""
        if os.path.splitext(path)[1].lower() != self.STORE.ext:
            self.bring([path])
            return True
        try:
            home = os.path.dirname(os.path.abspath(path))
            if os.path.normcase(os.path.dirname(home)) == os.path.normcase(os.path.abspath(self.STORE.projects_dir(self.cfg))):
                try:
                    self.STORE.read(path)
                except ValueError:                       # uno de aquí, dañado: su última versión buena
                    self.STORE.repair(self.cfg, os.path.basename(home))
            pid = self.STORE.import_file(self.cfg, path)["id"]
            return pid == self.doc["id"] and bool(self.path) or self.open_project(pid)
        except (OSError, ValueError, KeyError, TypeError) as e:
            import errores
            errores.report(e, accion="video.abrir")
            self.say(f"No se ha podido abrir «{os.path.basename(path)}»: el archivo no se puede leer.")
            return False

    # -------------------------------------------------------------- PODCAST
    def fill_talk(self, m: QMenu) -> None:
        import podcast
        if podcast.on():
            m.addAction("Volver a la charla en Podcast" if self.doc.get("podcast") else "Llevar los vídeos y las voces a Podcast…", self.to_podcast).setEnabled(
                bool(self.doc.get("podcast") or self.talk_files()))

    def talk_files(self) -> list[str]:
        """Lo que puede ser una charla: los vídeos y los sonidos del montaje, sin canciones de MUSIC ni animaciones."""
        used = M.used_media(self.doc)
        return [m["path"] for k, m in self.doc["media"].items() if k in used and m["kind"] in ("video", "audio") and not m.get("song") and not m.get("own")]

    def to_podcast(self) -> bool:
        """La charla de este montaje, en PODCAST. Si aún no la hay, se eligen allí las cámaras y los micrófonos; este montaje no cambia."""
        shell, paths, pid = self.window(), self.talk_files(), self.doc.get("podcast_from") or self.doc["id"]
        talk = bool(self.doc.get("podcast"))
        if not (talk or paths) or not hasattr(shell, "switch"):
            self.say("Añade antes los vídeos de las cámaras o el sonido de los micrófonos.")
            return False
        if not self.save() or not shell.switch("ws:podcast"):
            return False
        return shell._ws_views()["ws:podcast"].film.come(pid if talk else "", paths)

    def fill_name(self, m: QMenu) -> None:
        """Lo del vídeo entero: su nombre, otro nuevo o los de antes."""
        m.addAction("Cambiar el nombre…", self.rename)
        m.addAction("Vídeo nuevo", self.new_doc)
        m.addAction("Hacer un vídeo de una sesión de Events…", self.session_menu)
        m.addAction("Hacer un vídeo con lo de Library…", self.make_from_library)
        m.addSeparator()
        self.fill_talk(m)
        m.addAction("Llevar el montaje a otro programa…", self.export_edit).setEnabled(self.has() and self.job is None)
        old = [r for r in self.STORE.list_projects(self.cfg) if r["id"] != self.doc["id"]][:12]
        if old:
            m.addSeparator()
            for r in old:
                m.addAction(r["name"].replace("&", "&&"), lambda r=r: self.open_project(r["id"]))

    # ------------------------------------------------------------- exportar
    def out(self) -> dict:
        """Lo que sale al exportar."""
        return self.doc

    def export(self) -> None:
        if not self.b_export.isEnabled():
            if self.job is None:                             # el Exportar del marco siempre se puede pulsar
                self.say("Aún no hay nada que exportar: añade fotos o vídeos.")
            return
        if self._old_motions():                        # sin contestar al aviso: que se sepa cuál va a salir
            self.look_motions()
        why = X.check(self.out())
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

    def export_edit(self) -> None:
        """El montaje en OTIO: los cortes, no el vídeo. Dice antes lo que no va."""
        if self.job is not None or not self.has():
            self.say("Aún no hay nada que exportar: añade fotos o vídeos." if self.job is None else "Espera a que acabe lo que se está guardando.")
            return
        if self._old_motions():
            self.look_motions()
        import export_visible as EV
        import video.interchange as IC
        off = IC.lost(self.out())
        text = "Se guarda un archivo OTIO con los cortes, las pistas y los pasos suaves. Tus fotos y vídeos no se copian: tienen que seguir en su sitio."
        if off:
            text += "\n\nNo va:\n" + "\n".join("·  " + x for x in off)
        if QMessageBox.information(self, "Llevar el montaje a otro programa", text, QMessageBox.Ok | QMessageBox.Cancel, QMessageBox.Ok) != QMessageBox.Ok:
            return
        from PySide6.QtCore import QStandardPaths
        folder = QStandardPaths.writableLocation(QStandardPaths.MoviesLocation)
        p = QFileDialog.getSaveFileName(self, "Guardar el montaje", os.path.join(folder, EV.safe_name(self.doc["name"]) + IC.EXT), "Montaje OTIO (*.otio)",
                                        options=QFileDialog.DontConfirmOverwrite)[0]
        if p:
            self.run_job(IC.Export(self.out(), p))

    def export_to(self, path: str) -> None:
        self.sound.voice.close()
        self.player.stop()
        self.run_job(X.Export(self.out(), path, self.cfg))

    def _job_state(self, on: bool) -> None:
        self.copies.hold(on)

    # ------------------------------------------------------------- soltar y cerrar
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        ps = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        e.acceptProposedAction()
        if self.part == "pod":
            QTimer.singleShot(0, lambda: self.pod.setup(ps))      # la ventana, cuando acabe de soltarse
        else:
            self.bring(ps)

    def save_now(self) -> bool:
        """Al dejar el módulo o soltarlo: suelta el micrófono, para de verse y se guarda."""
        self.sound.voice.close()
        self.player.stop()
        return self.fresh or self.save()

    def may_close(self) -> bool:
        """¿Se puede cerrar? Pregunta si se está sacando un vídeo y guarda."""
        return self.may_drop_job() and self.save_now()

    def shutdown(self) -> None:
        if self.gone:
            return
        self.sound.voice.close()
        self.gone = True
        self.drop_job()
        self.save_now()
        self.save_soon.stop()
        self.full_screen(False)
        self.pod.close()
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

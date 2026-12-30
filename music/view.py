"""COMPOSE, la ventana (dirección C; dibujo aprobado `laminas_noche/entorno_video_C/music_1_compose.png`): la canción arriba, las notas de la pista
elegida (o la mesa de mezcla) debajo y el panel de la tarea a la derecha. La forma es la común de `video.room.Room`; los mandos, los de `shell_inside`.

Está detrás del interruptor de MUSIC (`music.wanted`, `video_shell`). Todo cambio pasa por `music.ops` y se deshace con Ctrl+Z."""
from __future__ import annotations

import os
import random
import time

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtWidgets import (QAbstractButton, QApplication, QFileDialog, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu, QStackedWidget,
                               QVBoxLayout, QWidget)

import music.export as X
import music.harmony as H
import music.loops as LP
import music.mix as MX
import music.model as M
import music.ops as O
import music.starts as MS
import music.synth as Y
import shell_buttons as B
import shell_frame as SF
import shell_inside as IN
import theme as T
from music.desk_ui import Desk, db, side
from music.jobs import Export, Read
from music.live import Live
from music.notes_ui import Keys, Notes
from music.player import Player
from music.song_ui import Song, wave
from music.sounds import EXTS
from music.start_ui import Start
from music.store import STORE
from sound_core import RATE
from video.room import GAP, TOP, Room

GRIDS = {"8": ("1/8", M.BEAT // 2), "16": ("1/16", M.BEAT // 4), "free": ("Libre", 0)}
TASKS = (("pick", "Elegir", "Elegir y mover trozos y notas; arrastrando en un hueco se eligen varias"),
         ("pencil", "Lápiz", "Escribir notas donde pulses, y trozos nuevos arriba"), None,
         ("track", "Pistas", "La pista elegida: su nombre, su instrumento, su volumen, y añadir otras"),
         ("sound", "Añadir sonido", "Una grabación, una voz o una música de tu equipo, en su propia pista"),
         ("loops", "Ritmos", "Ritmos, bajos y acompañamientos ya hechos, y los tuyos"),
         ("notes", "Notas", "La rejilla, la fuerza y la altura de las notas elegidas"),
         ("chords", "Acordes", "Los acordes de la canción, uno a uno o varios de golpe"), None,
         ("play", "Tocar", "Tocar el instrumento con el ratón, los dedos o el teclado, y grabarlo"), None,
         ("tempo", "Pulsos", "Lo rápida que va, el compás y el metrónomo"),
         ("key", "Tono", "En qué tono está: decide los acordes que se proponen"),
         ("parts", "Partes", "Intro, verso, estribillo…"),
         ("split", "Partir", "Partir en dos el trozo elegido, por la línea (Ctrl+B)"))
PARTS = (("song", "Canción", ("pick", "pencil", "track", "loops", "notes", "chords", "play", "tempo", "key", "parts", "split")),
         ("mix", "Mezcla", ("track", "sound", "tempo", "parts")))
SAMPLES = {"track": ("12",), "notes": ("Libre",), "chords": ("Solb maj7",), "tempo": ("120",), "key": ("Solb m",)}
PANELS = {"track": "Pista", "loops": "Ritmos", "notes": "Notas", "chords": "Acordes", "play": "Tocar", "tempo": "Pulsos y compás", "key": "Tono",
          "parts": "Partes de la canción", "export": "Exportar la canción"}
SECTIONS = ("Intro", "Verso", "Estribillo", "Puente", "Solo", "Final")
SPLITS = {"24": 24, "16": 16}
EMPTY = "Aún no hay canción: elige cómo empezar."


def clock(s: float) -> str:
    return f"{int(s // 60)}:{int(s % 60):02d},{int(s * 10 % 10)}"


def _pct(v: float) -> str:
    return f"{round(v * 100)} %"


class _Player(Player):
    """El de siempre, con el botón que pone la forma común."""

    def __init__(self, view, pcm):
        super().__init__(view, pcm)
        self.toggle = view.play_or_stop


class _Stage(QWidget):
    """En COMPOSE no hay imagen: el sitio que la forma común reserva para ella."""

    def cancel_drag(self) -> bool:
        return False

    def picture(self):
        return self.rect()


class ComposeView(Room):
    TASKS, PARTS, SAMPLES, PANELS, STORE, EDITOR, M = TASKS, PARTS, SAMPLES, PANELS, STORE, O.Editor, M
    HEAD = ("La canción abierta: su nombre, otra nueva o las de antes", "Exportar la canción (Ctrl+E)")
    TONE = B.color_of("music", "PF-MUS")
    MODULE = "music"
    WHAT, TITLE, NAMING = "la canción", "Compose", "Nombre de la canción"
    part = "song"

    def __init__(self, cfg: str, doc: dict | None = None):
        super().__init__()
        T.load_ui_fonts()
        self.cfg = cfg
        self.setObjectName("videoView")
        self.setMinimumSize(980, 620)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAcceptDrops(True)
        self.setStyleSheet(self._css())
        self.pcm = MX.files(cfg)
        self.tool, self.grid, self.looping, self._filling = "pick", GRIDS["16"][1], False, False
        self.where, self.each, self.taking, self.reading = "8", 1, None, None
        self.bits, self.taps, self.asked, self.later = 24, [], set(), set()
        self.live, self.live_on, self.live_of, self.lit = None, False, "", set()
        self.ed = O.Editor(doc or M.new_project())
        self.ed.on_change.append(self._changed)
        self.player = _Player(self, self.pcm)
        self.player.playing.connect(self._playing)
        self.player.failed.connect(lambda why: self.say("⚠  " + why))
        self.beat = QTimer(self, interval=33)
        self.beat.timeout.connect(self._tick)
        self.save_soon = QTimer(self, singleShot=True, interval=2000)
        self.save_soon.timeout.connect(self._autosave)
        QApplication.instance().aboutToQuit.connect(self.shutdown)
        self.stage = _Stage(self)
        self.tl = Song(self)
        self.notes = Notes(self)
        self.desk = Desk(self)
        self.keys = Keys(self)
        self.keys.on.connect(self.note_on)
        self.keys.off.connect(self.note_off)
        for w in (self.tl, self.notes):
            w.seeked.connect(self.seek)
        self._groups()
        self._pages()
        self._keys()
        self._changed(first=True)
        self.setFocus()
        import music_actions as MA
        MA.attach(self)

    # ------------------------------------------------------------- lo abierto
    fresh = property(lambda self: not self.doc["tracks"])

    def has(self) -> bool:
        return bool(self.doc["tracks"])

    def mode(self) -> str:
        return self.mc.fc.mode or "mouse" if self.mc is not None else "mouse"

    def the_track(self) -> dict | None:
        ts = self.doc["tracks"]
        return next((t for t in ts if t["id"] == self.tl.track), ts[0] if ts else None)

    def the_part(self) -> dict | None:
        return next((p for t in self.doc["tracks"] for p in t["parts"] if p["id"] == self.tl.sel), None)

    def track_name(self, t: dict) -> str:
        if t["name"]:
            return t["name"]
        if t["kind"] == "audio":
            return next((os.path.splitext(self.doc["media"][p["media"]]["name"])[0] for p in t["parts"]), "Sonido")
        return Y.instrument(t["instrument"]).name

    def quiet(self, t: dict) -> bool:
        """¿No se oye? (callada, o hay otra sola)."""
        return t not in MX.heard(self.doc)

    def step_now(self) -> int:
        return M.step_at(self.doc, self.player.position())

    def bar_now(self) -> int:
        b = M.bar(self.doc)
        return self.step_now() // b * b

    def wave_of(self, m: dict):
        return wave(self.pcm(m), (m["path"], m.get("size"), m.get("mtime")))

    def sounding(self) -> set:
        """Las notas que se están tocando ahora mismo."""
        return self.lit

    # ------------------------------------------------------------- montar
    def _css(self) -> str:
        return super()._css() + f"""
QLabel#mStart {{ {T.ui_css(T.UI_TITLE)} font-size: 30px; font-weight: 600; }}
QLabel#mHead {{ {T.ui_css(T.UI_TITLE)} font-size: 17px; font-weight: 600; }}"""

    def _begin(self, v) -> None:
        v.setContentsMargins(0, 0, 0, 0)
        for i in range(v.count() - 1, -1, -1):              # sin los huecos de la forma común: el inicio llena el sitio
            v.takeAt(i)
        self.first = Start(self)
        self.starters = self.first.buttons
        v.addWidget(self.first, 100)

    def _groups(self) -> None:
        super()._groups()
        self.b_full.hide()
        for b, tip in ((self.b_back, "Un compás atrás (←)"), (self.b_next, "Un compás adelante (→)"), (self.b_play, "Escuchar o parar (Espacio)")):
            b.setToolTip(tip)
            b.setAccessibleName(tip.split(" (")[0])
        self.b_loop = self._frame_button(self.toggle_loop, "Repetir", "", "Repetir el trozo elegido, la parte donde está la línea o la canción entera (Ctrl+L)")
        self.b_click = self._frame_button(self.toggle_click, "Metrónomo", "", "Marcar los pulsos mientras suena; nunca sale al exportar")
        self.b_fit = self._frame_button(self.tl.fit, "Ver entera", "", "La canción de principio a fin (Ctrl+0)")
        self.l_bar = QLabel()
        self.l_bar.setObjectName("vClock")
        h = self.b_full.parentWidget().layout()
        h.setSpacing(2)
        for w in (self.b_fit, self.b_loop, self.b_click):
            h.addWidget(w)
        h.addSpacing(10)
        h.addWidget(self.l_bar)
        h.addSpacing(10)
        # el de abajo: las notas, el teclado o la mesa
        self.board = SF.Group(self, "Notas y mezcla")
        self.board.cut = 14
        v = QVBoxLayout(self.board)
        v.setContentsMargins(5, 5, 5, 5)
        v.setSpacing(4)
        self.b_head = QWidget()
        h = QHBoxLayout(self.b_head)
        h.setContentsMargins(10, 2, 6, 0)
        h.setSpacing(12)
        self.l_board, self.l_hint = QLabel(), QLabel()
        self.l_board.setObjectName("mHead")
        self.l_hint.setObjectName("vSoft")
        self.l_hint.setMinimumWidth(1)
        self.seg_grid = IN.Segments([(k, n) for k, (n, _g) in GRIDS.items()], "16", False)
        self.seg_grid.setAccessibleName("Rejilla de las notas")
        self.seg_grid.changed.connect(self.set_grid)
        IN.dress(self.seg_grid, "music", "PF-MUS")
        h.addWidget(self.l_board)
        h.addWidget(self.l_hint, 1)
        h.addWidget(self.seg_grid)
        self.b_stack = QStackedWidget()
        self.b_stack.addWidget(self.notes)
        self.b_stack.addWidget(self.desk)
        v.addWidget(self.b_head)
        v.addWidget(self.b_stack, 1)
        v.addWidget(self.keys)
        self.keys.hide()

    def _page_text(self, lay, s: str) -> QLabel:
        w = IN.text(s)
        lay.addWidget(w)
        return w

    def _slider(self, key, name, lo, hi, start, step, fmt, fn, label) -> IN.Slider:
        """Un mando ligado al motor: `fn(valor, ya)`; mientras se arrastra se ve, y al soltar es un paso."""
        s = self.rows[key] = IN.Slider(name, lo, hi, start, step=step, fmt=fmt)

        def go(v, final):
            self._try(lambda: self.ed.preview(fn, v))
            if final:
                self.ed.settle(label)
        s.changed.connect(go)
        return s

    @staticmethod
    def _grid_of(lay, buttons, n: int) -> None:
        g = QGridLayout()
        g.setSpacing(6)
        for i, b in enumerate(buttons):
            g.addWidget(b, i // n, i % n)
        lay.addLayout(g)

    @staticmethod
    def _pair(lay, *ws) -> None:
        h = QHBoxLayout()
        h.setSpacing(6)
        for w in ws:
            h.addWidget(w, 1)
        lay.addLayout(h)

    @staticmethod
    def _choice(name: str, fn, tip: str = "") -> QAbstractButton:
        b = IN.button(name, fn, tip=tip)
        b.setCheckable(True)
        return b

    def _pages(self) -> None:
        self._panel()
        IN.dress(self.stack, "music", "PF-MUS")
        track = lambda k: lambda d, v: O.set_track(d, self.the_track()["id"], **{k: v})      # noqa: E731
        # pista
        p = self._page("track")
        self.e_name = QLineEdit()
        self.e_name.setAccessibleName("El nombre de la pista")
        self.e_name.editingFinished.connect(self._named)
        p.addWidget(self.e_name)
        self.s_ins = IN.section("Instrumento")
        p.addWidget(self.s_ins)
        self.b_ins = {k: self._choice(i.name, lambda k=k: self.set_instrument(k)) for k, i in Y.INSTRUMENTS.items()}
        self.w_ins = QWidget()
        g = QVBoxLayout(self.w_ins)
        g.setContentsMargins(0, 0, 0, 0)
        self._grid_of(g, self.b_ins.values(), 2)
        p.addWidget(self.w_ins)
        p.addWidget(IN.section("Cómo suena"))
        p.addWidget(self._slider("volume", "Volumen", 0, 2, 1, .01, db, track("volume"), "Volumen"))
        p.addWidget(self._slider("pan", "Lado", -1, 1, 0, .01, side, track("pan"), "Izquierda o derecha"))
        p.addWidget(self._slider("room", "Sala", 0, 1, 0, .01, _pct, track("room"), "Sala"))
        self.w_audio = QWidget()                                   # el trozo de sonido elegido
        g = QVBoxLayout(self.w_audio)
        g.setContentsMargins(0, 0, 0, 0)
        g.addWidget(IN.section("El trozo elegido"))
        one = lambda k, by=1: lambda d, v: O.set_audio(d, self.tl.sel, **{k: v * by})      # noqa: E731
        secs = lambda v: f"{v:.1f} s".replace(".", ",") if v else "no"      # noqa: E731
        g.addWidget(self._slider("p_volume", "Volumen", 0, 2, 1, .01, db, one("volume"), "Volumen del trozo"))
        g.addWidget(self._slider("p_in", "Entra poco a poco", 0, 8, 0, .1, secs, one("fade_in", RATE), "Entrar poco a poco"))
        g.addWidget(self._slider("p_out", "Se apaga poco a poco", 0, 8, 0, .1, secs, one("fade_out", RATE), "Apagarse poco a poco"))
        p.addWidget(self.w_audio)
        self.b_up, self.b_down = IN.button("Subirla", lambda: self.shift_track(-1)), IN.button("Bajarla", lambda: self.shift_track(1))
        self._pair(p, self.b_up, self.b_down)
        self.b_more = IN.button("Añadir otra pista…", lambda: self.add_menu(self.b_more.mapToGlobal(self.b_more.rect().bottomLeft())))
        p.addWidget(self.b_more)
        p.addWidget(IN.button("Quitar esta pista", self.remove_track, "inQuiet"))
        p.addStretch(1)
        # ritmos
        p = self._page("loops")
        self.l_loops = self._page_text(p, "")
        self.seg_where = IN.Segments((("8", "8 compases"), ("section", "Esta parte"), ("all", "Toda")), "8")
        self.seg_where.changed.connect(lambda k: (setattr(self, "where", k), self._fill()))
        p.addWidget(self.seg_where)
        self.l_span = self._page_text(p, "")
        self.w_loops = QVBoxLayout()
        self.w_loops.setSpacing(6)
        p.addLayout(self.w_loops)
        self.b_keep = IN.button("Guardar el trozo como mío…", self.keep_loop, tip="Para ponerlo en otras canciones")
        p.addWidget(self.b_keep)
        p.addStretch(1)
        self._loops_of = None
        # notas
        p = self._page("notes")
        self.l_notes = self._page_text(p, "")
        p.addWidget(self._slider("vel", "Fuerza", 1, 127, 100, 1, "{:.0f}".format, lambda d, v: self._each_part(d, lambda pid, ids: O.set_notes(d, pid, ids, vel=int(v))), "Fuerza de las notas"))
        self.w_notes = [IN.button("Octava arriba", lambda: self.move_notes(0, 12)), IN.button("Octava abajo", lambda: self.move_notes(0, -12)),
                        IN.button("Más largas", lambda: self.stretch_notes(2)), IN.button("Más cortas", lambda: self.stretch_notes(.5))]
        self._grid_of(p, self.w_notes, 2)
        self.b_square = IN.button("Cuadrarlas con la rejilla", self.square, tip="Cada una, a su línea más cercana")
        p.addWidget(self.b_square)
        p.addWidget(IN.button("Elegir todas las de la pista", self.all_notes))
        self.b_nonotes = IN.button("Quitar las elegidas", self.remove_notes, "inQuiet")
        p.addWidget(self.b_nonotes)
        p.addStretch(1)
        # acordes
        p = self._page("chords")
        self.l_chord = self._page_text(p, "")
        self.seg_each = IN.Segments((("half", "Medio compás"), ("1", "Uno"), ("2", "Dos")), "1")
        self.seg_each.changed.connect(lambda k: (setattr(self, "each", .5 if k == "half" else int(k)), self.notes.update()))
        p.addWidget(self.seg_each)
        self.s_chords = IN.section("")
        p.addWidget(self.s_chords)
        self.w_chords = QGridLayout()
        self.w_chords.setSpacing(6)
        p.addLayout(self.w_chords)
        self.e_chord = QLineEdit()
        self.e_chord.setPlaceholderText("Otro: La m7, Sol sus4…")
        self.e_chord.setAccessibleName("Otro acorde")
        self.e_chord.returnPressed.connect(lambda: self.put_chord(self.e_chord.text()) and self.e_chord.clear())
        p.addWidget(self.e_chord)
        self.b_nochord = IN.button("Quitar el de aquí", self.remove_chord, "inQuiet")
        p.addWidget(self.b_nochord)
        self.b_follow = IN.button("Volver a poner acompañamientos", self.follow_chords, "inMain", "Con los acordes de ahora. Lo que hayas escrito o cambiado a mano se queda como está")
        p.addWidget(self.b_follow)
        p.addWidget(IN.section("Cuatro de golpe, desde aquí"))
        self.w_prog = QVBoxLayout()
        self.w_prog.setSpacing(6)
        p.addLayout(self.w_prog)
        p.addStretch(1)
        self._chords_of = None
        # tocar
        p = self._page("play")
        self.l_live = self._page_text(p, "")
        self.b_take = IN.button("Grabar lo que toco", self.toggle_take, "inMain", "Suena la canción y lo que toques queda escrito en la pista (Ctrl+R)")
        p.addWidget(self.b_take)
        self.l_take = self._page_text(p, "")
        self._pair(p, IN.button("Más grave", lambda: self.keys.set_octave(self.keys.octave - 1), tip="Octava abajo (Z)"),
                   IN.button("Más agudo", lambda: self.keys.set_octave(self.keys.octave + 1), tip="Octava arriba (X)"))
        self.c_click = IN.check("Metrónomo", False, lambda _on: self._filling or self.toggle_click())
        p.addWidget(self.c_click)
        p.addStretch(1)
        # pulsos
        p = self._page("tempo")
        p.addWidget(self._slider("bpm", "Pulsos por minuto", M.MIN_BPM, M.MAX_BPM, 120, 1, "{:.0f}".format, lambda d, v: O.set_song(d, bpm=v), "Pulsos"))
        self.b_tap = IN.button("Marcar el pulso", self.tap, tip="Púlsalo varias veces siguiendo el ritmo")
        p.addWidget(self.b_tap)
        p.addWidget(IN.section("Compás"))
        self.seg_bar = IN.Segments((("2/4", "2/4"), ("3/4", "3/4"), ("4/4", "4/4"), ("6/8", "6/8")), "4/4")
        self.seg_bar.changed.connect(lambda k: self.act("Compás", O.set_song, beats=int(k[0]), unit=int(k[2])))
        p.addWidget(self.seg_bar)
        self.c_click2 = IN.check("Metrónomo mientras suena", False, lambda _on: self._filling or self.toggle_click())
        p.addWidget(self.c_click2)
        self._page_text(p, "Las notas siguen al pulso. Una grabación dura siempre lo mismo.")
        p.addStretch(1)
        # tono
        p = self._page("key")
        p.addWidget(IN.section("Toda la canción"))
        self._pair(p, IN.button("Más grave", lambda: self.act("Bajar la canción", O.transpose, -1), tip="Un semitono, con sus acordes y su tono"),
                   IN.button("Más aguda", lambda: self.act("Subir la canción", O.transpose, 1), tip="Un semitono, con sus acordes y su tono"))
        p.addWidget(IN.section("Tono"))
        self.seg_mode = IN.Segments((("", "Mayor"), ("m", "Menor")), "")
        self.seg_mode.changed.connect(lambda k: self.set_key(minor=k == "m"))
        p.addWidget(self.seg_mode)
        self.b_key = [self._choice(n, lambda i=i: self.set_key(root=i)) for i, n in enumerate(H.SHARP)]
        self._grid_of(p, self.b_key, 4)
        self._page_text(p, "El tono decide los acordes que se proponen y marca sus notas en el teclado. Cambiarlo aquí no mueve lo escrito.")
        p.addStretch(1)
        # partes
        p = self._page("parts")
        self.l_part = self._page_text(p, "")
        self.seg_len = IN.Segments((("4", "4 compases"), ("8", "8"), ("16", "16")), "8")
        p.addWidget(self.seg_len)
        self._grid_of(p, [IN.button(n, lambda n=n: self.put_section(n)) for n in SECTIONS], 2)
        self.e_part = QLineEdit()
        self.e_part.setPlaceholderText("Otro nombre")
        self.e_part.setAccessibleName("Otro nombre para la parte")
        self.e_part.returnPressed.connect(lambda: self.put_section(self.e_part.text()) and self.e_part.clear())
        p.addWidget(self.e_part)
        self.s_order = IN.section("Ordenar, con su música")
        p.addWidget(self.s_order)
        self.b_before, self.b_after = IN.button("Antes", lambda: self.move_section(-1), tip="Cambia el sitio con la parte de delante"), \
            IN.button("Después", lambda: self.move_section(1), tip="Cambia el sitio con la parte de detrás")
        self._pair(p, self.b_before, self.b_after)
        self.b_again = IN.button("Repetirla detrás", self.repeat_section, tip="Otra igual a continuación; el resto se corre")
        self.b_cut = IN.button("Quitarla con su música", self.cut_section, tip="Lo de detrás ocupa su sitio")
        self.b_nopart = IN.button("Quitar solo el nombre", self.remove_section, "inQuiet", "La música se queda")
        for x in (self.b_again, self.b_cut, self.b_nopart):
            p.addWidget(x)
        p.addStretch(1)
        # exportar
        p = self._page("export")
        self.l_long = self._page_text(p, "")
        self.b_hear = IN.button("Escucharla entera", self.hear_all)
        p.addWidget(self.b_hear)
        self.b_level = IN.button("Igualar el volumen", self.level, tip="Sube o baja todas las pistas a la vez, hasta el de las canciones de partida. Se deshace")
        p.addWidget(self.b_level)
        p.addWidget(IN.section("Calidad"))
        self.seg_bits = IN.Segments((("24", "Estudio, 24 bits"), ("16", "CD, 16 bits")), "24")
        self.seg_bits.changed.connect(lambda k: setattr(self, "bits", SPLITS[k]))
        p.addWidget(self.seg_bits)
        self.b_save = IN.button("Guardar el WAV…", self.save_wav, "inMain")
        p.addWidget(self.b_save)
        p.addStretch(1)

    def _keys(self) -> None:
        self.put_keys(self)
        for b in self.panel.findChildren(QAbstractButton):
            b.setFocusPolicy(Qt.TabFocus)

    def put_keys(self, w) -> None:
        self._put_keys(w, {"Space": self._space, "Left": lambda: self.step(-1), "Right": lambda: self.step(1), "Home": lambda: self.seek(0),
                           "End": lambda: self.seek(M.length(self.doc)), "Delete": self.remove, "Backspace": self.remove, "Ctrl+D": self.duplicate,
                           "Ctrl+B": self.split, "Ctrl+L": self.toggle_loop, "Ctrl+R": self.toggle_take, "Ctrl+I": self.from_disk, "Ctrl+A": self.all_notes,
                           "Up": lambda: self.move_notes(0, 1), "Down": lambda: self.move_notes(0, -1), "Ctrl+Up": lambda: self.move_notes(0, 12),
                           "Ctrl+Down": lambda: self.move_notes(0, -12), "Ctrl+Z": self.undo, "Ctrl+Y": self.redo, "Ctrl+Shift+Z": self.redo, "Ctrl+E": self.export,
                           "Ctrl+S": self.save, "Ctrl++": lambda: self.tl.zoom(1.4), "Ctrl+-": lambda: self.tl.zoom(1 / 1.4), "Ctrl+0": self.tl.fit, "Esc": self._esc})

    def _space(self) -> None:
        b = QApplication.focusWidget()
        b.click() if isinstance(b, QAbstractButton) and self.isAncestorOf(b) else self.play_or_stop()

    def _esc(self) -> None:
        if self.tl.cancel_drag() or self.notes.cancel_drag():
            return
        if self.taking is not None:
            self.toggle_take()
        elif self.open_page:
            self.show_page("")
        elif self.notes.sel:
            self.notes.pick([])
        else:
            self.tl.sel = ""
            self._sync()

    # ------------------------------------------------------------- el teclado del ordenador, para tocar
    def _letter(self, e) -> int | None:
        return self.keys.letters().get(e.text().lower()) if self.keys.isVisible() and not e.modifiers() & (Qt.ControlModifier | Qt.AltModifier) else None

    def event(self, e):
        if e.type() == e.Type.ShortcutOverride and (self._letter(e) is not None or self.keys.isVisible() and e.text().lower() in ("z", "x")):
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        p = self._letter(e)
        if p is not None:
            if not e.isAutoRepeat():
                self.keys.hold(e.key(), p)
        elif self.keys.isVisible() and e.text().lower() in ("z", "x") and not e.isAutoRepeat():
            self.keys.set_octave(self.keys.octave + (1 if e.text().lower() == "x" else -1))
        else:
            super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if e.key() in self.keys.held and not e.isAutoRepeat():
            self.keys.hold(e.key(), None)
        else:
            super().keyReleaseEvent(e)

    def focusOutEvent(self, e):
        self.keys.release_all()
        super().focusOutEvent(e)

    # ------------------------------------------------------------- escuchar
    def seek(self, step: float) -> None:
        self.player.seek(M.at(self.doc, int(max(0, step))))
        self._at()

    def step(self, n: int) -> None:
        b = M.bar(self.doc)
        s = self.step_now()
        self.seek((s // b + 1) * b if n > 0 else (max(0, s - 1) // b) * b)

    def loop_steps(self) -> tuple[int, int]:
        """Lo que se repite: el trozo elegido, la parte donde está la línea, o todo."""
        p = self.the_part()
        if p:
            return p["start"], M.part_end(self.doc, p)
        s = next((s for s in self.doc["sections"] if s["id"] == self.tl.section), None) or \
            next((s for s in self.doc["sections"] if s["start"] <= self.tl.t < s["start"] + s["len"]), None)
        return (s["start"], s["start"] + s["len"]) if s else (0, max(M.length(self.doc), M.bar(self.doc)))

    def _long(self, doc: dict) -> dict:
        """Al grabar lo que se toca, la canción no se acaba: sigue contando para seguir tocando."""
        if self.taking is None:
            return doc
        d = M.clone(doc)
        d["sections"].append({"id": "take", "name": "·", "start": 0, "len": M.length(doc) + 200 * M.bar(doc)})
        return d

    def play(self, step: int | None = None, loop: tuple | None = None) -> None:
        if not self.has():
            return self.say(EMPTY)
        if loop is None and self.looping and self.taking is None:
            loop = self.loop_steps()
        s = self.step_now() if step is None else step
        if loop is None and self.taking is None and s >= M.length(self.doc):
            s = 0
        if loop and not loop[0] <= s < loop[1]:
            s = loop[0]
        self.player.play(self._long(self.doc), M.at(self.doc, s), tuple(M.at(self.doc, x) for x in loop) if loop else None)

    def play_or_stop(self) -> None:
        if self.taking is not None:
            self.toggle_take()
        elif self.player.on:
            self.player.stop()
        else:
            self.play()

    def toggle_loop(self) -> None:
        self.looping = not self.looping
        self.b_loop.set_on(self.looping)
        if self.player.on and self.taking is None:
            self.play()
        self.tl.update()

    def toggle_click(self) -> None:
        self.player.click = not self.player.click
        self.b_click.set_on(self.player.click)
        self._fill()

    def _playing(self, on: bool) -> None:
        self.b_play.set_icon("pause" if on else "play")
        self.beat.start() if on else self.beat.stop()
        if not on:
            if self.taking is not None:
                self._take_done()
            self.desk.set_levels({})
            self.desk.marks = {}
        self._at()

    def _tick(self) -> None:
        self._at()
        if self.b_stack.currentWidget() is self.desk:
            self.desk.set_levels(self.player.levels())

    def _at(self) -> None:
        """La línea, en lo que se oye ahora."""
        a = self.player.position()
        s, b, n = M.step_at(self.doc, a), M.bar(self.doc), M.length(self.doc)
        busy = self.player.on and self.tl.drag is None and self.notes.drag is None
        self.tl.set_time(s, busy)
        self.notes.set_time(s, busy)
        self.l_time.setText(f"{clock(a / RATE)} / {clock(M.at(self.doc, n) / RATE)}")
        self.l_bar.setText(f"Compás {s // b + 1} de {max(n // b, s // b + 1)}")

    def _ask(self) -> None:
        """La forma común pide repintar la imagen: aquí no hay."""

    # ------------------------------------------------------------- elegir
    def choose(self, got: tuple) -> None:
        """Lo que se ha tocado en la canción (`Song.at`)."""
        kind, was = got[0], self.tl.track
        if kind in ("part", "edge"):
            self.tl.sel, self.tl.track, self.tl.section = got[1], got[2], ""
        elif kind in ("head", "empty"):
            self.tl.sel, self.tl.track, self.tl.section = "", got[1], ""
        elif kind == "section":
            self.tl.sel, self.tl.section = "", got[1]
        elif kind == "seek":
            self.tl.section = ""
        if self.tl.track != was:
            self.notes.follow()
            self._instrument()
        self._sync()
        if kind in ("part", "edge"):
            self._show_part()

    def _show_part(self) -> None:
        """Las notas del trozo elegido, a la vista: si abajo se está viendo otro sitio, va a su principio."""
        p, n = self.the_part(), self.notes
        if p and n.width() > 200 and not (n.x(p["start"]) < n.width() - 80 and n.x(M.part_end(self.doc, p)) > n.head + 40):
            n.scroll(p["start"] * n.scale)

    def look_at(self, pid: str) -> None:
        """Doble clic en un trozo: sus notas, de cerca."""
        _t, p = M.find_part(self.doc, pid)
        if self.part == "mix":
            self.set_part("song")
        ln = min(p["len"], 8 * M.bar(self.doc)) if "len" in p else M.part_end(self.doc, p) - p["start"]
        self.notes.scale = max(.02, (self.notes.width() - self.notes.head) / ln)
        self.notes.scroll(p["start"] * self.notes.scale)
        self.notes.follow()

    def pick_tool(self, tool: str) -> None:
        self.tool = tool
        self._sync()

    def set_grid(self, k: str) -> None:
        self.grid = GRIDS[k][1]
        self.seg_grid.set(k)
        self._sync()
        self.notes.update()

    def grid_name(self) -> str:
        return next(n for n, g in GRIDS.values() if g == self.grid)

    # ------------------------------------------------------------- cambiar
    def _try(self, fn):
        try:
            return fn()
        except M.MusicError as e:
            self.ed.drop()
            self.say(str(e))
            return None

    def _drag(self, fn, *a) -> None:
        """Mientras se arrastra: si ahí no cabe, se queda donde cabía."""
        try:
            self.ed.preview(fn, *a)
        except M.MusicError:
            pass

    def settle(self, label: str) -> None:
        self.ed.settle(label)

    def drag_part(self, pid: str, start: int, tid: str) -> None:
        self._drag(O.move_part, pid, start, tid)
        self.tl.track = next(t["id"] for t in self.doc["tracks"] if any(p["id"] == pid for p in t["parts"]))

    def drag_length(self, pid: str, length: int) -> None:
        self._drag(O.set_length, pid, length)

    def drag_track(self, key: str, value: float) -> None:
        self._drag(lambda d: O.set_track(d, self.the_track()["id"], **{key: value}))

    def set_track(self, **kw) -> None:
        self.act({"volume": "Volumen", "pan": "Izquierda o derecha", "room": "Sala"}.get(next(iter(kw)), "Pista"), O.set_track, self.the_track()["id"], **kw)

    def toggle(self, tid: str, key: str) -> None:
        t = M.find_track(self.doc, tid)
        name = ("Callar" if not t[key] else "Volver a oír") if key == "mute" else ("Oír solo esta" if not t[key] else "Oír todas")
        self.act(name, O.set_track, tid, **{key: not t[key]})

    def _each_part(self, d: dict, fn) -> None:
        """`fn(trozo, notas elegidas suyas)`."""
        for t in d["tracks"]:
            for p in t["parts"]:
                ids = [n["id"] for n in p.get("notes", ()) if n["id"] in self.notes.sel]
                if ids:
                    fn(p["id"], ids)

    def notes_picked(self) -> None:
        if self.open_page == "notes":
            self._fill()

    def add_note(self, step: int, length: int, pitch: int) -> list:
        t = self.the_track()
        self.peek(pitch)
        ids = self.act("Añadir una nota", O.lay_notes, t["id"], [dict(at=step, len=length, pitch=pitch, vel=96)])
        return ids or []

    def drag_notes(self, steps: int, tones: int) -> None:
        self._drag(lambda d: self._each_part(d, lambda pid, ids: O.move_notes(d, pid, ids, steps, tones)))

    def drag_notes_len(self, length: int) -> None:
        self._drag(lambda d: self._each_part(d, lambda pid, ids: O.set_notes(d, pid, ids, len=length)))

    def drag_force(self, vel: int) -> None:
        self._drag(lambda d: self._each_part(d, lambda pid, ids: O.set_notes(d, pid, ids, vel=vel)))

    def _on_notes(self, label: str, fn) -> None:
        if self.notes.sel:
            self.act(label, lambda d: self._each_part(d, lambda pid, ids: fn(d, pid, ids)))

    def move_notes(self, steps: int, tones: int) -> None:
        ps = [n["pitch"] for n in self.notes.chosen()]
        if ps and 0 <= min(ps) + tones and max(ps) + tones <= 127:
            self._on_notes("Mover notas", lambda d, pid, ids: O.move_notes(d, pid, ids, steps, tones))
            self.peek(ps[0] + tones)

    def stretch_notes(self, k: float) -> None:
        def go(d, pid, ids):
            for n in list(M.find_part(d, pid)[1]["notes"]):
                if n["id"] in ids:
                    O.set_notes(d, pid, [n["id"]], len=max(M.BEAT // 16, round(n["len"] * k)))
        self._on_notes("Largo de las notas", go)

    def square(self) -> None:
        self._on_notes("Cuadrar con la rejilla", lambda d, pid, ids: O.square_notes(d, pid, ids, self.grid or M.BEAT // 4))

    def all_notes(self) -> None:
        if self.has() and self.part == "song":
            self.notes.pick(list(dict.fromkeys(n["id"] for n in self.notes.items)))

    def remove_notes(self) -> None:
        self._on_notes("Quitar notas", O.remove_notes)

    def remove(self) -> None:
        """Supr: las notas elegidas; si no hay, el trozo."""
        if self.notes.chosen() and self.part == "song":
            self.remove_notes()
        elif self.the_part():
            self.act("Quitar un trozo", O.remove_part, self.tl.sel)

    def duplicate(self) -> None:
        if self.the_part():
            p = self.act("Duplicar un trozo", O.duplicate_part, self.tl.sel)
            if p:
                self.tl.sel = p["id"]
                self.tl.show_step(p["start"])
                self._sync()

    def split(self) -> None:
        p = self.the_part()
        if p is None:
            return self.say("Elige antes el trozo que quieres partir.")
        self.act("Partir", O.split_part, p["id"], M.snap(self.step_now(), self.grid) if self.grid else self.step_now())

    def new_part(self, tid: str, start: int) -> None:
        if M.find_track(self.doc, tid)["kind"] == "audio":
            return self.say("Esta pista es de sonido: suelta aquí un archivo, o añade una pista de notas.")
        self.choose(("empty", tid))
        p = self.act("Añadir un trozo", O.add_part, tid, start, M.bar(self.doc))
        if p:
            self.tl.sel = p["id"]
            self._sync()

    # ------------------------------------------------------------- pistas
    def new_track(self, instrument: str) -> None:
        t = self.act("Añadir una pista", O.add_track, instrument=instrument, name=Y.instrument(instrument).name, volume=MS.START.get(instrument, .7))
        if t:
            self.choose(("head", t["id"]))
            self.show_page("loops")

    def fill_add(self, m: QMenu) -> None:
        for k, i in Y.INSTRUMENTS.items():
            m.addAction(i.name, lambda k=k: self.new_track(k))
        m.addSeparator()
        m.addAction("Un sonido del equipo…\tCtrl+I", self.from_disk)

    def add_menu(self, at) -> None:
        m = QMenu(self)
        self.fill_add(m)
        m.exec(at)

    def set_instrument(self, key: str) -> None:
        t = self.the_track()
        if (t["instrument"] == M.DRUMS) != (key == M.DRUMS) and any(p["notes"] for p in t["parts"]):
            self._fill()
            return self.say("La batería usa otras notas: para cambiar, añade una pista nueva.")
        old = Y.instrument(t["instrument"]).name
        self.act("Instrumento", O.set_track, t["id"], instrument=key, **({"name": Y.instrument(key).name} if t["name"] in ("", old) else {}))
        self._instrument()

    def _named(self) -> None:
        t = self.the_track()
        if t and self.e_name.text().strip() and self.e_name.text().strip() != self.track_name(t):
            self.act("Nombre de la pista", O.set_track, t["id"], name=self.e_name.text().strip())

    def shift_track(self, by: int) -> None:
        t = self.the_track()
        i = self.doc["tracks"].index(t) + by
        if 0 <= i < len(self.doc["tracks"]):
            self.act("Ordenar las pistas", O.move_track, t["id"], i)

    def remove_track(self) -> None:
        t = self.the_track()
        i = self.doc["tracks"].index(t)
        self.act("Quitar una pista", O.remove_track, t["id"])
        ts = self.doc["tracks"]
        if ts:
            self.choose(("head", ts[min(i, len(ts) - 1)]["id"]))
        else:
            self.show_page("")

    # ------------------------------------------------------------- ritmos
    def span(self) -> tuple[int, int]:
        """Dónde se pone lo ya hecho."""
        b, n = M.bar(self.doc), M.length(self.doc)
        if self.where == "all":
            return 0, max([n, *(-(-(c["start"] + c["len"]) // b) * b for c in self.doc["chords"])]) or 8 * b
        if self.where == "section":
            s = next((s for s in self.doc["sections"] if s["id"] == self.tl.section or not self.tl.section and s["start"] <= self.tl.t < s["start"] + s["len"]), None)
            if s:
                return s["start"], s["len"]
        return self.bar_now(), 8 * b

    def put_loop(self, lid: str) -> None:
        t, (a, n) = self.the_track(), self.span()
        if lid in LP.TUNES and not any(c["start"] < a + n and a < c["start"] + c["len"] for c in self.doc["chords"]):
            return self.say("Sigue los acordes de la canción, y ahí no hay ninguno.", "Poner acordes", lambda: self.show_page("chords"))

        def go(d):
            O.clear_track(d, t["id"], a, a + n)
            return O.add_loop(d, t["id"], a, n, lid, self.cfg, made)
        made = LP.vary(lid, random.SystemRandom()) if lid in LP.DRUMS or lid in LP.TUNES else None
        p = self.act("Poner un ritmo", go)
        if p:
            self.tl.sel = p["id"]
            self._sync()
            self._show_part()
            gap = next((i for i in range(a, a + n, M.bar(self.doc)) if not any(c["start"] < i + M.bar(self.doc) and i < c["start"] + c["len"] for c in self.doc["chords"])), None)
            if lid in LP.TUNES and gap is not None:
                self.say(f"En el compás {gap // M.bar(self.doc) + 1} no hay acorde: ahí no suena.", "Poner acordes", lambda: (self.seek(gap), self.show_page("chords")))

    def keep_loop(self) -> None:
        p = self.the_part()
        t = self.the_track()
        name, ok = QInputDialog.getText(self, "Guardar como mío", "Nombre:", text=self.track_name(t))
        if ok and name.strip():
            LP.save(self.cfg, name.strip(), t["instrument"], M.turn(p), p["notes"])
            self._loops_of = None
            self._fill()

    def _drop_loop(self, lid: str, b, at) -> None:
        m = QMenu(self)
        m.addAction("Quitarlo de los míos", lambda: (LP.discard(self.cfg, lid), setattr(self, "_loops_of", None), self._fill()))
        m.exec(b.mapToGlobal(at))

    # ------------------------------------------------------------- acordes, partes, pulsos y tono
    def chord_len(self) -> int:
        return int(M.bar(self.doc) * self.each)

    def put_chord(self, name: str) -> bool:
        at = self.notes.chord
        c = self.act("Acorde", O.set_chord, at, self.chord_len(), name)
        if not c:
            return False
        self.notes.chord = at + self.chord_len()
        self.notes.show_step(self.notes.chord)
        self.hear_chord(c["name"])
        self._fill()
        return True

    def hear_chord(self, name: str) -> None:
        ps = H.voicing(H.parse(name))
        for p in ps:
            self.note_on(p, 84, False)
        QTimer.singleShot(700, lambda: [self.note_off(p) for p in ps])

    def follow_chords(self) -> None:
        """Un clic y un solo paso de Ctrl+Z."""
        n = self.act("Volver a poner los acompañamientos", O.follow_chords)
        if n:
            self.say("✓  El acompañamiento ya sigue los acordes de ahora." if n == 1 else f"✓  {n} trozos de acompañamiento ya siguen los acordes de ahora.")

    def remove_chord(self) -> None:
        self.act("Quitar un acorde", O.clear_chords, self.notes.chord, self.chord_len())

    def put_progression(self, degrees) -> None:
        names, at = [H.name_of(c) for c in H.progression(self.the_key(), degrees)], self.notes.chord
        self.act("Cuatro acordes", O.put_progression, at, names)
        self.notes.chord = at + len(names) * M.bar(self.doc)
        self.notes.show_step(self.notes.chord)
        self._fill()

    def the_key(self):
        return H.key_of(self.doc["key"]) or H.key_of("Do")

    def set_key(self, root: int | None = None, minor: bool | None = None) -> None:
        k = H.key_of(self.doc["key"])
        root = (k.root if k else 0) if root is None else root
        minor = bool(k and k.kind) if minor is None else minor
        name = H.name_of(H.Chord(root, "m" if minor else ""))
        self.act("Tono", lambda d: O.set_song(d, key=name))            # `key` a secas se lo queda el historial (funde pasos)

    def tap(self) -> None:
        now = time.perf_counter()
        self.taps = [t for t in self.taps if now - t < 6 and (now - self.taps[-1]) < 2][-7:] + [now]
        n = len(self.taps)
        self.b_tap.setText(f"Sigue el ritmo: {n} de 4" if n < 4 else "Marcar el pulso")
        QTimer.singleShot(2100, self, lambda: self.b_tap.setText("Marcar el pulso") if self.taps[-1:] == [now] else None)
        if len(self.taps) >= 4:
            gaps = sorted(b - a for a, b in zip(self.taps, self.taps[1:]))
            self.act("Pulsos", O.set_song, bpm=max(M.MIN_BPM, min(M.MAX_BPM, round(60 / gaps[len(gaps) // 2]))))

    def picked_section(self) -> dict | None:
        return next((s for s in self.doc["sections"] if s["id"] == self.tl.section), None)

    def put_section(self, name: str) -> bool:
        s = self.picked_section()
        a, n = (s["start"], s["len"]) if s else (self.bar_now(), int(self.seg_len.value()) * M.bar(self.doc))
        got = self.act("Parte de la canción", O.set_section, a, n, name)
        if got:
            self.tl.section = got["id"] if s else ""
            if not s:
                self.seek(a + n)                              # la siguiente, detrás
            self._sync()
        return bool(got)

    def remove_section(self) -> None:
        self.act("Quitar una parte", O.remove_section, self.tl.section)
        self.tl.section = ""
        self._sync()

    def _ordered(self, start: int) -> None:
        """Tras ordenar: la línea, en la parte movida, y esa sigue elegida."""
        self.tl.sel = ""
        self.tl.section = next((s["id"] for s in self.doc["sections"] if s["start"] == start), "")
        self.seek(start)
        self._sync()

    def move_section(self, by: int) -> None:
        s = self.picked_section()
        if s is None:
            return self.say("Pulsa antes una parte de la canción, arriba: intro, verso…")
        self.player.stop()
        if self.act("Ordenar las partes", lambda d: O.move_section(d, s["id"], by) or True):
            now = next((x for x in self.doc["sections"] if x["id"] == s["id"]), None)
            self._ordered(now["start"] if now else 0)

    def repeat_section(self) -> None:
        s = self.picked_section()
        if s is None:
            return self.say("Pulsa antes una parte de la canción, arriba: intro, verso…")
        self.player.stop()
        got = self.act("Repetir una parte", O.repeat_section, s["id"])
        if got:
            self._ordered(got["start"])

    def cut_section(self) -> None:
        s = self.picked_section()
        if s is None:
            return self.say("Pulsa antes una parte de la canción, arriba: intro, verso…")
        self.player.stop()
        if self.act("Quitar una parte con su música", lambda d: O.cut_section(d, s["id"]) or True):
            self._ordered(s["start"])

    # ------------------------------------------------------------- tocar
    def _instrument(self) -> None:
        """El de la pista elegida, en lo que suena al tocar."""
        t = self.the_track()
        if self.live is not None and t and t["kind"] == "notes" and self.live_of != t["instrument"]:
            self.live_of = t["instrument"]
            self.keys.release_all()
            self.live.start(self.live_of)

    def _open_live(self) -> bool:
        t = self.the_track()
        if not t or t["kind"] != "notes":
            return False
        if self.live is None:
            self.live = Live(self)
            self.live.ready.connect(self._live_ready)
            self.live.failed.connect(self._live_failed)
            self.live_of = t["instrument"]
            self.live.start(self.live_of)
        return self.live is not None

    def _live_ready(self, _key: str) -> None:
        self.live_on = True
        self._sync()                                          # otro texto, otro alto: el panel se vuelve a medir

    def _live_failed(self, why: str) -> None:
        self._close_live()
        self.say("⚠  " + why)
        self._fill()

    def _close_live(self) -> None:
        live, self.live, self.live_on, self.live_of = self.live, None, False, ""
        if live is not None:
            live.stop()
            live.deleteLater()

    def note_on(self, pitch: int, vel: int = 100, mine: bool = True) -> None:
        """`mine` = lo toca la persona (si se está grabando, se apunta); un acorde de muestra, no."""
        if self._open_live():
            self.live.on(pitch, vel, self.player.position() if self.taking is not None and mine else None)
            self.lit = self.lit | {pitch}
            self.notes.update()

    def note_off(self, pitch: int) -> None:
        if self.live is not None:
            self.live.off(pitch, self.player.position() if self.taking is not None else None)
        self.lit = self.lit - {pitch}
        self.notes.update()

    def peek(self, pitch: int) -> None:
        """Que se oiga la nota que se pone o se mueve."""
        if self.has() and not self.player.on:
            self.note_on(pitch, 84, False)
            QTimer.singleShot(260, lambda: self.note_off(pitch))

    def toggle_take(self) -> None:
        """Grabar lo que se toca: empieza un compás antes, para entrar a tiempo."""
        if self.taking is not None:
            self.player.stop()
            return
        t = self.the_track()
        if not t or t["kind"] != "notes":
            return self.say("Elige antes una pista de notas." if self.has() else EMPTY)
        self.show_page("play")
        self.player.stop()
        a = self.bar_now()
        self.taking = {"track": t["id"], "from": a, "click": self.player.click}
        self.player.click = True
        if self._open_live():
            self.live.take(0)
        self.play(max(0, a - M.bar(self.doc)))
        self.setFocus()
        self._sync()

    def _take_done(self) -> None:
        got, self.taking = self.taking, None
        self.player.click = got["click"]
        self.b_click.set_on(self.player.click)
        presses = self.live.take(self.player.position()) if self.live is not None else []
        ns = [n for n in O.played(self.doc, presses, self.grid) if n["at"] >= got["from"]]
        if ns and any(t["id"] == got["track"] for t in self.doc["tracks"]):
            ids = self.act("Lo que has tocado", O.lay_notes, got["track"], ns)
            if ids:
                self.notes.pick(ids)
                self.say(f"✓  {len(ns)} notas escritas en «{self.track_name(M.find_track(self.doc, got['track']))}».")
        elif presses:
            self.say("Lo que has tocado iba antes de empezar: entra cuando la línea llegue a su compás.")
        self.player.seek(M.at(self.doc, got["from"]))
        self._sync()

    # ------------------------------------------------------------- empezar, traer y abrir
    def begin(self, style: str) -> None:
        c = self.first.cards[style]
        self.act("Empezar una canción", lambda d: (MS.begin(d, c.song), MS.level(d)))
        c.renew()                                             # la próxima, otra
        self._opened()
        self.play(0)

    def blank(self) -> None:
        def go(d):
            O.set_song(d, key="Do")
            t = O.add_track(d, instrument="piano", name="Piano", volume=.7)
            O.add_part(d, t["id"], 0, 4 * M.bar(d))
        self.act("Empezar en blanco", go)
        self._opened()
        self.show_page("play")

    def _opened(self) -> None:
        ts = self.doc["tracks"]
        self.tl.track = next((t["id"] for t in ts if t["kind"] == "notes" and t["instrument"] != M.DRUMS), ts[0]["id"] if ts else "")
        self.tl.sel = self.tl.section = ""
        self.tl.fitted = True
        self.notes.scale, self.notes.off, self.notes.chord = .05, 0.0, 0
        self.resizeEvent()
        self.tl.fit()
        self.notes.scale = max(.02, (self.notes.width() - self.notes.head) / (8 * M.bar(self.doc)))
        self.notes.follow()
        self._sync()
        self._read_missing()

    def from_disk(self) -> None:
        self.bring(QFileDialog.getOpenFileNames(self, "Añadir un sonido", "", "Sonidos y vídeos (" + " ".join("*" + e for e in EXTS) + ")")[0])

    def bring(self, paths, start: int | None = None) -> None:
        """Sonidos del equipo, cada uno en su pista. Se enlazan: el archivo no se copia ni se cambia."""
        ok = [p for p in paths if os.path.splitext(p)[1].lower() in EXTS]
        if len(ok) < len(list(paths)):
            self.say("Aquí entran grabaciones y músicas: WAV, MP3, M4A, FLAC, OGG o AIFF, y el sonido de un MP4 o un MOV.")
        if ok:
            at = self.bar_now() if start is None else start
            self._read(ok, lambda got: self._brought(got, at))

    def _read(self, paths, then) -> None:
        if self.reading is not None:
            return self.say("Espera a que acabe de leerse el sonido anterior.")
        r = self.reading = Read(self.cfg, paths, self)
        of = self.doc["id"]

        def done():
            self.reading = None
            r.deleteLater()
            if not self.gone and of == self.doc["id"]:
                then(r.got)
                self._sync()
        r.finished.connect(done)
        r.start()
        self._notices()

    def _brought(self, got, at: int) -> None:
        good = [r for _p, r, _w in got if r]

        def put(d):
            for r in good:
                t = O.add_track(d, "audio", name=os.path.splitext(r["name"])[0])
                O.add_audio(d, t["id"], at, r)
            return t["id"]
        if good:
            first = not self.has()
            tid = self.act("Añadir un sonido", put)
            if tid:
                if first:
                    self._opened()
                self.choose(("head", tid))
        bad = [w for _p, r, w in got if not r]
        if bad:
            self.say("⚠  " + bad[0])

    def lost(self) -> list[dict]:
        """Los sonidos que ya no están en su sitio."""
        return [m for m in self.doc["media"].values() if M.media_state(m) == "missing"]

    def find_sound(self, m: dict) -> None:
        p = QFileDialog.getOpenFileName(self, f"¿Dónde está «{m['name']}»?", "", "Sonidos y vídeos (" + " ".join("*" + e for e in EXTS) + ")")[0]
        if p:
            self._read([p], lambda got: self.act("Buscar un sonido", O.relink, m["id"], got[0][1]) if got[0][1] else self.say("⚠  " + got[0][2]))

    def _read_missing(self) -> None:
        """Lo que está en su sitio pero aún no en la caché, para poder dibujar su onda."""
        want = [m["path"] for m in self.doc["media"].values() if self.pcm(m) is None and m["path"] not in self.asked and M.media_state(m) != "missing"]
        if want and self.reading is None:
            self.asked |= set(want)
            self._read(want, lambda _got: self.tl.update())

    def dragEnterEvent(self, e):
        from library.link import MIME
        if e.mimeData().hasUrls() or e.mimeData().hasFormat(MIME):
            e.acceptProposedAction()

    def dropEvent(self, e):
        from vector_canvas import dropped_paths
        q = self.tl.mapFrom(self, e.position().toPoint())
        b = M.bar(self.doc)
        paths = dropped_paths(e.mimeData())
        songs = [p for p in paths if p.lower().endswith(M.EXT)]
        if songs:
            self.open_path(songs[0])
        else:
            self.bring(paths, int(self.tl.step(q.x()) // b) * b if self.has() and self.tl.rect().contains(q) and q.x() > self.tl.head else None)
        e.acceptProposedAction()

    def open_doc(self, doc: dict) -> None:
        self.player.stop()
        self._said = None                                         # lo que se dijo era de la otra canción
        self.ed = O.Editor(doc)
        self.ed.on_change.append(self._changed)
        self.player.seek(0)
        self.later = set()
        self.show_page("")
        self._changed(first=True)
        self._opened()
        self.renamed.emit()

    def put_back(self, doc: dict) -> None:
        """La misma canción en otro momento de su historial: Ctrl+Z empieza de nuevo desde ahí."""
        saved, name = self.ed.history.saved, self.doc["name"]
        self.player.stop()
        self.ed = O.Editor(doc)
        self.ed.history.saved = saved
        self.ed.on_change.append(self._changed)
        self._changed()
        if name != self.doc["name"]:
            self.renamed.emit()

    def open_path(self, path: str) -> bool:
        """Una canción de aquí o de fuera (entra como otra: nunca pisa); un sonido, a la que está abierta."""
        if os.path.splitext(path)[1].lower() != M.EXT:
            self.bring([path])
            return True
        try:
            home = os.path.dirname(os.path.abspath(path))
            if os.path.normcase(os.path.dirname(home)) == os.path.normcase(os.path.abspath(STORE.projects_dir(self.cfg))):
                try:
                    STORE.read(path)
                except ValueError:                           # una de aquí, dañada: su última versión buena
                    STORE.repair(self.cfg, os.path.basename(home))
            pid = STORE.import_file(self.cfg, path)["id"]
            return pid == self.doc["id"] and bool(self.path) or self.open_project(pid)
        except (OSError, ValueError, KeyError, TypeError) as e:
            import errores
            errores.report(e, accion="music.abrir")
            self.say(f"No se ha podido abrir «{os.path.basename(path)}»: el archivo no se puede leer.")
            return False

    def fill_name(self, m: QMenu) -> None:
        m.addAction("Cambiar el nombre…", self.rename)
        m.addAction("Canción nueva", self.new_doc)
        old = [r for r in STORE.list_projects(self.cfg) if r["id"] != self.doc["id"]][:12]
        if old:
            m.addSeparator()
            for r in old:
                m.addAction(r["name"].replace("&", "&&"), lambda r=r: self.open_project(r["id"]))

    # ------------------------------------------------------------- menús
    def song_menu(self, got: tuple, at) -> None:
        m = QMenu(self)
        if got[0] in ("part", "edge"):
            m.addAction("Partir por la línea\tCtrl+B", self.split)
            m.addAction("Duplicar\tCtrl+D", self.duplicate)
            m.addSeparator()
            m.addAction("Quitar\tSupr", lambda: self.act("Quitar un trozo", O.remove_part, got[1]))
        elif got[0] in ("head", "mute", "solo"):
            m.addAction("Instrumento, volumen y nombre…", lambda: self.show_page("track"))
            m.addAction("Subirla", lambda: self.shift_track(-1))
            m.addAction("Bajarla", lambda: self.shift_track(1))
            m.addSeparator()
            m.addAction("Quitar esta pista", self.remove_track)
        elif got[0] == "empty":
            b, s = M.bar(self.doc), self.tl.step(self.tl.mapFromGlobal(at).x())
            if M.find_track(self.doc, got[1])["kind"] == "notes":
                m.addAction("Un trozo vacío aquí", lambda: self.new_part(got[1], int(s // b) * b))
                m.addAction("Un ritmo ya hecho…", lambda: (self.seek(int(s // b) * b), self.show_page("loops")))
            else:
                m.addAction("Un sonido del equipo aquí…", self.from_disk)
        elif got[0] == "section":
            m.addAction("Cambiarle el nombre…", lambda: self.show_page("parts"))
            i = next((i for i, s in enumerate(self.doc["sections"]) if s["id"] == got[1]), 0)
            m.addAction("Ponerla antes", lambda: self.move_section(-1)).setEnabled(i > 0)
            m.addAction("Ponerla después", lambda: self.move_section(1)).setEnabled(i < len(self.doc["sections"]) - 1)
            m.addAction("Repetirla detrás", self.repeat_section)
            m.addSeparator()
            m.addAction("Quitarla con su música", self.cut_section)
            m.addAction("Quitar solo el nombre", self.remove_section)
        else:
            m.addAction("Poner aquí una parte…", lambda: self.show_page("parts"))
        m.exec(at)

    def notes_menu(self, at) -> None:
        m = QMenu(self)
        m.addAction("Octava arriba\tCtrl+↑", lambda: self.move_notes(0, 12))
        m.addAction("Octava abajo\tCtrl+↓", lambda: self.move_notes(0, -12))
        m.addAction("Cuadrarlas con la rejilla", self.square)
        m.addAction("Fuerza y largo…", lambda: self.show_page("notes"))
        m.addSeparator()
        m.addAction("Quitar\tSupr", self.remove_notes)
        m.exec(at)

    # ------------------------------------------------------------- las tareas y el panel
    def press(self, key: str) -> None:
        if not self.bt[key].isEnabled():
            return
        if key in ("pick", "pencil"):
            self.pick_tool(key)
        elif key == "split":
            self.split()
        elif key == "sound":
            self.from_disk()
        else:
            self.show_page("" if self.open_page == key else key)

    def set_part(self, part: str) -> None:
        """Canción (con las notas debajo) o Mezcla (con la mesa)."""
        if part == self.part:
            return
        self.part = part
        if self.open_page and self.open_page not in next(ts for k, _w, ts in PARTS if k == part) and self.open_page != "export":
            self.show_page("")
        self._board()
        self._sync()
        self.resizeEvent()

    def part_for(self, last: str) -> str:
        """Con qué parte se entra: la última usada."""
        return last or self.part

    def go_part(self, part: str) -> None:
        """Lo mismo, desde una acción: el selector del marco va con ello."""
        self.mc.choose(part) if self.mc is not None else self.set_part(part)

    def _board(self) -> None:
        mix = self.part == "mix"
        self.b_stack.setCurrentWidget(self.desk if mix else self.notes)
        self.seg_grid.setVisible(not mix)
        self.keys.setVisible(self.open_page == "play" and not mix)

    def show_page(self, key: str) -> None:
        was, self.open_page = self.open_page, key
        home = [k for k, _w, ts in PARTS if key in ts]
        if home and self.part not in home:
            self.set_part(home[0])
        if key == "play" and was != key:
            self._open_live()
        if key == "chords" and was != key:
            b, n = M.bar(self.doc), M.length(self.doc)
            self.notes.chord = self.bar_now()
            if self.notes.chord >= n:                             # al final de todo: el primer compás que aún no tiene
                self.notes.chord = next((i for i in range(0, n, b) if not any(c["start"] <= i < c["start"] + c["len"] for c in self.doc["chords"])), self.notes.chord)
            self.notes.show_step(self.notes.chord)
        if was == "play" and key != "play":
            if self.taking is not None:
                self.player.stop()
            self.keys.release_all()
        self._board()
        self.panel.setVisible(bool(key) and self.mc is None)
        if key:
            self.p_title.setText(PANELS[key])
            self.stack.setCurrentWidget(self.page[key])
        self._sync()
        if self.mc is not None:
            self.mc.follow()
        self.resizeEvent()

    # ------------------------------------------------------------- todo cambio acaba aquí
    def _changed(self, first: bool = False) -> None:
        self.notes.read()
        if not self.has():
            self.first.fill()
        if self.ed._base is not None:                         # mientras se arrastra, solo lo que cambia
            self.tl.update()
            self.desk.update()
            self._fill()
            return
        ids = {p["id"] for t in self.doc["tracks"] for p in t["parts"]}
        self.tl.sel = self.tl.sel if self.tl.sel in ids else ""
        self.tl.section = self.tl.section if any(s["id"] == self.tl.section for s in self.doc["sections"]) else ""
        if not any(t["id"] == self.tl.track for t in self.doc["tracks"]):
            self.tl.track = self.doc["tracks"][0]["id"] if self.doc["tracks"] else ""
            self.notes.follow()
        if not first:
            self.save_soon.start()
        if self.player.on:
            self.player.set_doc(self._long(self.doc)) if self.has() else self.player.stop()
        if self.tl.fitted:
            self.tl.fit()
        self._sync()
        self.resizeEvent()
        self._at()

    def _sync(self) -> None:
        has, t, p = self.has(), self.the_track(), self.the_part()
        notes = has and t["kind"] == "notes"
        can = {"split": p is not None, "loops": notes, "notes": notes, "play": notes, "sound": True}
        for k, b in self.bt.items():
            b.setEnabled(has and can.get(k, True))
            b.set_on(k == self.open_page or k == self.tool)
        k = H.key_of(self.doc["key"])
        c = next((c for c in self.doc["chords"] if c["start"] <= self.tl.t < c["start"] + c["len"]), None)
        for key, v in (("track", str(len(self.doc["tracks"]))), ("notes", self.grid_name()), ("chords", c["name"] if c else ""), ("tempo", f"{self.doc['bpm']:g}".replace(".", ",")),
                       ("key", H.name_of(k) if k else "")):
            self.bt[key].set_value(v if has else "")
        self.b_name.set_text(self.b_name.fontMetrics().elidedText(self.doc["name"], Qt.ElideRight, 260))
        self.b_undo.setEnabled(self.ed.history.can_undo())
        self.b_redo.setEnabled(self.ed.history.can_redo())
        self.b_export.setEnabled(has and self.job is None)
        if has:
            mix = self.part == "mix"
            self.l_board.setText("Mezcla" if mix else f"{'Golpes' if t.get('instrument') == M.DRUMS else 'Notas' if notes else 'Sonido'} · {self.track_name(t)}")
            self.l_hint.setText("" if mix or not notes else "Pulsa para escribir una nota" if self.tool == "pencil" else "Doble clic escribe o quita una nota")
        if self.open_page and self.open_page != "export" and not self.bt[self.open_page].isEnabled():
            return self.show_page("")
        self._fill()
        self._notices()
        for w in (self.tl, self.notes, self.desk, self.keys):
            w.update()
        if self.mc is not None:
            self.mc.soon.start()

    def _notices(self) -> None:
        lost = self.lost()
        if self.job is not None:
            self._show_notice(*self.job_notice())
        elif self._said:
            self._show_notice(*self._said)
        elif self.reading is not None:
            self._show_notice("Leyendo el sonido…", "Dejarlo", lambda: setattr(self.reading, "over", True))
        elif lost:
            self._show_notice(f"⚠  Falta «{lost[0]['name']}»: no está en su sitio" + (f", y {len(lost) - 1} más." if len(lost) > 1 else "."), "Buscarlo…", lambda: self.find_sound(lost[0]), True)
        elif self.open_page != "chords" and self.has() and (old := O.behind(self.doc)) and set(old) - self.later:      # en Acordes, el botón está en el panel
            self._show_notice("Los acompañamientos llevan los acordes de antes.", "Volver a ponerlos", self.follow_chords, later=lambda: (self.later.update(old), self._sync()))
        else:
            self._show_notice("")

    def _fill(self) -> None:
        """El panel abierto, al día."""
        key, t = self.open_page, self.the_track()
        if not key or t is None:
            return
        self._filling = True
        b = M.bar(self.doc)
        if key == "track":
            if not self.e_name.hasFocus():
                self.e_name.setText(self.track_name(t))
            for w in (self.s_ins, self.w_ins):
                w.setVisible(t["kind"] == "notes")
            for k, x in self.b_ins.items():
                x.setChecked(k == t.get("instrument"))
            for k in ("volume", "pan", "room"):
                self.rows[k].set(t[k])
            q = self.the_part()
            self.w_audio.setVisible(bool(q and "media" in q))
            if q and "media" in q:
                for k, v in (("p_volume", q["volume"]), ("p_in", q["fade_in"] / RATE), ("p_out", q["fade_out"] / RATE)):
                    self.rows[k].set(v)
            i = self.doc["tracks"].index(t)
            self.b_up.setEnabled(i > 0)
            self.b_down.setEnabled(i < len(self.doc["tracks"]) - 1)
        elif key == "loops":
            self._fill_loops(t, b)
        elif key == "notes":
            ns = self.notes.chosen()
            self.l_notes.setText("Elige notas abajo: pulsa una, o arrastra para coger varias." if not ns else
                                 f"{H.note_name(ns[0]['pitch']) if t['instrument'] != M.DRUMS else Y.KIT[Y._piece(ns[0]['pitch'])][0]}, elegida." if len(ns) == 1 else f"{len(ns)} notas elegidas.")
            for w in (*self.w_notes, self.b_square, self.b_nonotes, self.rows["vel"]):
                w.setEnabled(bool(ns))
            for w in self.w_notes[:2]:
                w.setVisible(t["instrument"] != M.DRUMS)
            if ns:
                self.rows["vel"].set(round(sum(n["vel"] for n in ns) / len(ns)))
        elif key == "chords":
            self._fill_chords(b)
        elif key == "play":
            what = "Toca las piezas con el ratón, los dedos o las letras A S D F G H J K L." if t["instrument"] == M.DRUMS else \
                "Toca con el ratón, los dedos o las letras: de la A a la Ñ, las blancas; las de encima, las negras."
            self.l_live.setText(what if self.live_on or self.live is None else "Preparando el sonido…")
            on = self.taking is not None
            self.b_take.setText("Parar y escribirlo" if on else "Grabar lo que toco")
            self.l_take.setText(f"Entra en el compás {self.taking['from'] // b + 1}." if on else f"Se escribe en «{self.track_name(t)}» desde el compás {self.bar_now() // b + 1}, con la rejilla en {self.grid_name()}.")
            self.c_click.setChecked(self.player.click)
        elif key == "tempo":
            self.rows["bpm"].set(self.doc["bpm"])
            k = f"{self.doc['beats']}/{self.doc['unit']}"
            self.seg_bar.set(k) if k in self.seg_bar.b else self.seg_bar.none()
            self.c_click2.setChecked(self.player.click)
        elif key == "key":
            k = H.key_of(self.doc["key"])
            for i, x in enumerate(self.b_key):
                x.setChecked(bool(k) and k.root == i)
            self.seg_mode.set("m" if k and k.kind else "")
        elif key == "parts":
            s = self.picked_section()
            self.l_part.setText(f"«{s['name']}», del compás {s['start'] // b + 1} al {(s['start'] + s['len']) // b}. Elige otro nombre para ella." if s else
                                f"Se pone desde el compás {self.bar_now() // b + 1}, donde está la línea.")
            self.seg_len.setVisible(s is None)
            for w in (self.s_order, self.b_before, self.b_after, self.b_again, self.b_cut, self.b_nopart):
                w.setVisible(s is not None)
            i = self.doc["sections"].index(s) if s else 0
            self.b_before.setEnabled(i > 0)
            self.b_after.setEnabled(i < len(self.doc["sections"]) - 1)
        elif key == "export":
            self._fill_export(b)
        self._filling = False

    @staticmethod
    def _empty(lay) -> None:
        while lay.count():
            w = lay.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()

    def _fill_loops(self, t: dict, b: int) -> None:
        a, n = self.span()
        self.seg_where.b["section"].setEnabled(bool(self.doc["sections"]))
        self.l_loops.setText(f"Para «{self.track_name(t)}». Pulsa uno y se pone en lugar de lo que haya ahí en esta pista. Cada vez que lo pulsas sale distinto.")
        self.l_span.setText(f"Del compás {a // b + 1} al {(a + n) // b}.")
        p = self.the_part()
        self.b_keep.setVisible(bool(p and p.get("notes")))
        kind = "drums" if t["instrument"] == M.DRUMS else "bass" if t["instrument"] == "bass" else "chords"
        if self._loops_of == kind:
            return
        self._loops_of = kind
        self._empty(self.w_loops)
        rows = [(k, v[0]) for k, v in LP.DRUMS.items()] if kind == "drums" else [(k, v[0]) for k, v in LP.TUNES.items() if v[1] == kind]
        mine = [x for x in LP.own(self.cfg) if (x["instrument"] == M.DRUMS) == (kind == "drums")]
        for k, name in rows:
            self.w_loops.addWidget(IN.button(name, lambda k=k: self.put_loop(k)))
        if mine:
            self.w_loops.addWidget(IN.section("Los míos"))
        for x in mine:
            q = IN.button(x["name"], lambda k=x["id"]: self.put_loop(k), tip="Botón derecho: quitarlo")
            q.setContextMenuPolicy(Qt.CustomContextMenu)
            q.customContextMenuRequested.connect(lambda at, q=q, k=x["id"]: self._drop_loop(k, q, at))
            self.w_loops.addWidget(q)

    def _fill_chords(self, b: int) -> None:
        at = self.notes.chord
        c = next((c for c in self.doc["chords"] if c["start"] <= at < c["start"] + c["len"]), None)
        self.l_chord.setText(f"Compás {at // b + 1}" + (f", ahora {c['name']}." if c else ", sin acorde.") + " Al poner uno, pasa al siguiente.")
        self.b_nochord.setEnabled(c is not None)
        self.b_follow.setVisible(bool(O.behind(self.doc)))
        key = self.the_key()
        if self._chords_of == key:
            return
        self._chords_of = key
        self.s_chords.setText(f"Los de {H.name_of(key)}")
        self._empty(self.w_chords)
        self._empty(self.w_prog)
        for i, c in enumerate(H.chords_in(key)):
            n = H.name_of(c)
            self.w_chords.addWidget(IN.button(n, lambda n=n: self.put_chord(n)), i // 4, i % 4)
        for name, degrees in H.PROGRESSIONS["minor" if key.kind else "major"]:
            self.w_prog.addWidget(IN.button("   ".join(H.name_of(c) for c in H.progression(key, degrees)), lambda d=degrees: self.put_progression(d), tip=name))

    # ------------------------------------------------------------- exportar
    def export(self) -> None:
        if not self.has():
            return self.say(EMPTY)
        if self.job is None:
            self.show_page("export")

    def _fill_export(self, b: int) -> None:
        self.l_long.setText(f"Dura {clock(M.at(self.doc, M.length(self.doc)) / RATE)}.")
        self.b_save.setEnabled(self.job is None)

    def level(self) -> None:
        if self.act("Igualar el volumen", MS.level, self.pcm):
            self.say("✓  Volumen igualado. La mezcla entre pistas sigue igual.")
        else:
            self.say("Aún no suena nada: no hay volumen que igualar.")

    def hear_all(self) -> None:
        self.play(0, ())

    def save_wav(self) -> None:
        import free_export_ui as FEU
        miss = X.missing(self.doc, self.pcm)
        if miss and self.lost():
            return self.say("⚠  Falta un sonido: búscalo o quítalo antes de exportar.")
        if not FEU.ask(self, "music"):
            return
        safe = "".join(c for c in self.doc["name"] if c not in '<>:"/\\|?*').strip(" .") or "Canción"
        path = QFileDialog.getSaveFileName(self, "Exportar la canción", os.path.join(os.path.expanduser("~"), "Music", safe + ".wav"), "Sonido WAV (*.wav)")[0]
        if path:
            self.export_to(path)

    def export_to(self, path: str) -> None:
        self.player.stop()
        self.run_job(Export(self.doc, path if path.lower().endswith(".wav") else path + ".wav", self.cfg, self.bits))

    # ------------------------------------------------------------- colocar
    def resizeEvent(self, _e=None):
        if not hasattr(self, "board"):
            return
        super().resizeEvent(_e)
        if self.mc is None:
            r = QRect(GAP, TOP, self.width() - 2 * GAP - (314 if self.open_page else 0), self.bar.y() - 14 - TOP)
            self.lay_song(r)

    def lay_picture(self, _r: QRect) -> None:
        """La forma común coloca aquí el vídeo; en COMPOSE lo hace `lay_song`."""

    def lay_song(self, r: QRect) -> None:
        """La canción arriba y lo de abajo en lo que queda, hasta los bordes."""
        has = self.has()
        self.stage.hide()
        self.start.setGeometry(r)
        if hasattr(self.start, "fit"):                             # mientras se crea la vista, aún es el de todas
            self.start.fit(r.height())
        self.start.setVisible(not has)
        self.line.setVisible(has)
        self.board.setVisible(has)
        if not has:
            return
        head = {"touch": 62, "pen": 54}.get(self.mode(), 46)
        low = 0 if self.board_tucked else self.keys_h() + (200 if self.keys.isVisibleTo(self.board) else 236)
        want = self.tl.wanted_height() + head + 6
        top = max(150, min(want, r.height() * (46 if self.part == "song" else 44 if r.height() > 700 else 32) // 100, r.height() - low - 12))
        self.line.setGeometry(r.x(), r.y(), r.width(), top)
        self.board.setGeometry(r.x(), r.y() + top + 12, r.width(), r.height() - top - 12)
        self.keys.setFixedHeight(self.keys_h() or 1)
        tall = {"touch": 44, "pen": 38}.get(self.mode(), 34)
        self.b_head.setFixedHeight(tall + 6)
        self.l_hint.setVisible(r.width() > 720)
        for b in (self.b_fit, self.b_loop, self.b_click):
            b.setVisible(r.width() > 760 or b is not self.b_fit)

    board_tucked = False

    def keys_h(self) -> int:
        if not self.keys.isVisibleTo(self.board):
            return 0
        return max(104, min(190 if self.mode() == "touch" else 160, self.height() // 6))

    # ------------------------------------------------------------- guardar y cerrar
    def save_now(self) -> bool:
        self.player.stop()
        self.keys.release_all()
        self._close_live()
        return self.fresh and not self.path or self.save()

    def may_close(self) -> bool:
        return self.may_drop_job() and self.save_now()

    def hideEvent(self, e):
        """Otro módulo delante: deja de sonar y suelta el altavoz."""
        super().hideEvent(e)
        if not self.gone and not self.isVisible():
            self.player.stop()
            self.keys.release_all()
            self._close_live()

    def shutdown(self) -> None:
        if self.gone:
            return
        self.drop_job()
        self.save_now()
        self.gone = True
        self.save_soon.stop()
        self.beat.stop()
        if self.reading is not None:
            self.reading.over = True
            self.reading.wait()
        self.player.finish()
        self.closed.emit()

"""MOTION, la ventana (dirección C; dibujo aprobado `laminas_noche/entorno_video_C/motion.png`): el lienzo en el centro, la línea de tiempo debajo y
el panel de la tarea a la derecha. La forma es la de todo el entorno Video (`video.room.Room`); los mandos del panel, los de `shell_inside`.

Está detrás del interruptor de VIDEO (`video_shell`). `python -m motion` la abre sola si está encendido."""
from __future__ import annotations

import os
from fractions import Fraction as F

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFontDatabase, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractButton, QApplication, QColorDialog, QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QInputDialog, QLineEdit, QMenu,
                               QPlainTextEdit, QPushButton, QSizePolicy, QVBoxLayout)

import motion.export as X
import motion.link as L
import motion.model as M
import motion.moves as MV
import motion.ops as O
import motion.paint as P
import shell_inside as IN
import theme as T
from motion.curve import Curve
from motion.brought import WIDTH, Brought
from motion.player import Photos, Player, Work
from motion.stage import Stage
from motion.store import STORE
from motion.timeline import Lanes, clock
from video.room import TONE, Room

TASKS = [("add", "Añadir", "Fotos, dibujos de Vector y diseños de Graphics (Ctrl+I)"), ("text", "Texto", "Escribir un texto donde está el cursor (T)"),
         ("shape", "Forma", "Un rectángulo, un círculo, una estrella o una línea"), None,
         ("move", "Movimiento", "Cómo entra, qué hace mientras está y cómo sale"), ("keys", "Puntos", "Posición, tamaño, giro y opacidad, y dónde cambian"),
         ("ease", "Curva", "Cómo se va de un punto al siguiente"), ("time", "Duración", "Cuándo empieza lo elegido y cuánto dura"), None,
         ("bg", "Fondo", "Transparente o de un color"), ("editor", "Al Editor", "Ponerla encima de tu vídeo, sin dejar de poder cambiarla")]
SAMPLES = {"move": ("Letra a letra",), "keys": ("88",), "ease": ("A tu gusto",), "time": ("88,8 s",), "bg": ("Transparente",), "editor": ("Enlazado",)}
PANELS = {"text": "Texto", "shape": "Forma", "move": "Movimiento", "keys": "Puntos", "ease": "Curva", "time": "Duración", "editor": "Al Editor"}
SHAPES = {"rect": "Rectángulo", "ellipse": "Círculo", "triangle": "Triángulo", "star": "Estrella", "line": "Línea"}
FMT = {"16:9": "Horizontal", "9:16": "Vertical", "1:1": "Cuadrado"}
UNIT = {"pos": ("px", 1), "size": ("%", 100), "rot": ("°", 1), "op": ("%", 100)}
AMOUNT = {("in", "grow"): ("Desde", 100, .4), ("in", "turn"): ("Giro", 360, None), ("loop", "fade"): ("Cuánto se apaga", 100, None),
          ("loop", "grow"): ("Cuánto crece", 100, None), ("loop", "turn"): ("Balanceo", 180, None), ("loop", "letters"): ("Cuánto suben", 100, None)}
START = {("in", "grow"): 100, ("in", "turn"): 180, ("loop", "fade"): 60, ("loop", "grow"): 8, ("loop", "turn"): 6, ("loop", "letters"): 12}


def _secs(v: float) -> str:
    return f"{v:.1f} s".replace(".", ",")


def _num(text: str) -> float | None:
    try:
        return float(text.replace(",", ".").strip(" px%°"))
    except ValueError:
        return None


class Card(QAbstractButton):
    """Un movimiento preparado: su dibujo y su nombre."""

    def __init__(self, kind: str):
        super().__init__()
        self.kind = kind
        self.setText(MV.KINDS[kind])
        self.setAccessibleName(MV.KINDS[kind])
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAttribute(Qt.WA_Hover)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self):
        return QSize(88, 92 if IN.mode_of(self) == "touch" else 78)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        ok, on = self.isEnabled(), self.isChecked()
        tone = QColor(IN.tone_of(self) if ok else T.MUTED)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(T.TEXT_STRONG) if self.hasFocus() else tone if on else QColor(T.EDGE_HOVER), 2 if on or self.hasFocus() else 1))
        p.setBrush(QColor(T.SURFACE_4 if on else T.SURFACE_3 if self.underMouse() and ok else T.SURFACE_2))
        p.drawRoundedRect(r, 10, 10)
        p.setPen(QColor(T.TEXT_STRONG if ok else T.MUTED))
        p.setFont(T.ui_font(T.UI_TEXT, 13, 500))
        p.drawText(QRectF(0, self.height() - 27, self.width(), 20), Qt.AlignCenter, self.text())
        p.translate(self.width() / 2, (self.height() - 24) / 2 + 2)
        self._sign(p, tone)
        p.end()

    def _sign(self, p, tone) -> None:
        def pen(o, w=2.2):
            c = QColor(tone)
            c.setAlphaF(o)
            p.setPen(QPen(c, w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
        k = self.kind
        if k in ("slide", "fade"):
            for i, (x, o) in enumerate(((-30, .35), (-18, .6)) if k == "slide" else ((-31, .35), (-10, .65))):
                pen(o, 1.8)
                p.drawRoundedRect(QRectF(x, -11, 20 if k == "fade" else 24, 22), 4, 4)
            p.setPen(Qt.NoPen)
            p.setBrush(tone)
            p.drawRoundedRect(QRectF(4, -12, 28, 24) if k == "slide" else QRectF(12, -12, 20, 24), 5, 5)
        elif k == "grow":
            for s, o in ((1, 1), (.62, .7), (.28, .45)):
                pen(o)
                p.drawRoundedRect(QRectF(-20 * s, -14 * s, 40 * s, 28 * s), 4 * s, 4 * s)
        elif k == "turn":
            pen(1, 2.6)
            p.drawArc(QRectF(-14, -14, 28, 28), 40 * 16, 290 * 16)
            p.drawPolyline([QPointF(12, -17), QPointF(12, -8), QPointF(3, -8)])
        elif k == "letters":
            p.setFont(T.ui_font(T.UI_TITLE, 19, 700))
            for i, (ch, o) in enumerate(zip("ABC", (1, .65, .3))):
                c = QColor(tone)
                c.setAlphaF(o)
                p.setPen(c)
                p.drawText(QPointF(-25 + i * 18, 9 - i * 5), ch)
        else:
            pen(1, 2.6)
            path = QPainterPath(QPointF(-28, 9))
            path.cubicTo(QPointF(-14, -26), QPointF(-8, -12), QPointF(0, 2))
            path.cubicTo(QPointF(7, 14), QPointF(18, 4), QPointF(27, -11))
            p.drawPath(path)


class MotionView(Room):
    TASKS, SAMPLES, PANELS, STORE, EDITOR, M = TASKS, SAMPLES, PANELS, STORE, O.Editor, M
    HEAD = ("La animación abierta: su nombre, su medida, otra nueva o las de antes", "Exportar la animación (Ctrl+E)")
    MODULE = "motion"
    WHAT, TITLE, NAMING = "la animación", "Motion", "Nombre de la animación"

    def __init__(self, cfg: str, doc: dict | None = None):
        super().__init__()
        T.load_ui_fonts()
        P.load_fonts(cfg)
        import graphics_engine as G
        self.cfg, self.moment = cfg, "in"
        self.setObjectName("videoView")
        self.setMinimumSize(980, 620)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAcceptDrops(True)
        self.setStyleSheet(self._css())
        self.painter = P.Painter(G.ImageCache(base_limit=24))
        self._im, self._im_of = None, None
        self.ready: dict = {}                          # foto → ancho/alto, o None si no se puede leer
        self.reading, self._then = None, None
        self.jobs, self.work = [], None                # lo que se lee aparte: [(encargo, qué hacer con ello, si se dice)]
        self.found: dict = {}                          # (original, hoja) → cómo está ahora (`motion.link.look`)
        self.behind_on, self.behind_id = False, ""     # el vídeo del Editor detrás, y en qué trozo está puesta
        self.backer, self.back_im, self.ahead = None, None, None
        self.later: set = set()                        # cambios que se han dejado para luego
        self.ed = O.Editor(doc or M.new_project())
        self.ed.on_change.append(self._changed)
        self.player = Player(lambda: self.ed.doc, self)
        self.player.moved.connect(self._at)
        self.player.state.connect(self._playing)
        QApplication.instance().aboutToQuit.connect(self.shutdown)
        QApplication.instance().applicationStateChanged.connect(self._back)
        self.save_soon = QTimer(self, singleShot=True, interval=2000)
        self.save_soon.timeout.connect(self._autosave)
        self.stage = Stage(self, TONE)
        self.tl = Lanes(self, TONE)
        self.tl.seeked.connect(self.player.seek)
        self.tl.picked.connect(self._picked)
        self._groups()
        self.side = Brought(self)
        self._pages()
        self._keys()
        self._changed(first=True)
        self.look()
        self.setFocus()
        import motion_actions as MA
        MA.attach(self)

    # ------------------------------------------------------------- lo abierto
    fresh = property(lambda self: not self.doc["layers"])

    def has(self) -> bool:
        return bool(self.doc["layers"])

    def shape(self) -> tuple[int, int]:
        return self.doc["w"], self.doc["h"]

    def chosen(self) -> list[dict]:
        return [c for c in self.doc["layers"] if c["id"] in self.tl.sel]

    def one(self) -> dict | None:
        """La única capa elegida."""
        cs = self.chosen()
        return cs[0] if len(cs) == 1 else None

    def _kind(self) -> str:
        c = self.one()
        return c["content"]["type"] if c and c["kind"] == "el" else ""

    # ------------------------------------------------------------- montar
    def _begin(self, v) -> None:
        self.b_start = self._begin_text(v, "Empieza tu animación", "Escribe un título, pon una forma o suelta aquí una foto o un dibujo. El fondo es transparente.",
                                        "Añadir un texto", lambda: self.press("text"))
        h = QHBoxLayout()
        h.addStretch(1)
        self.starters = [self._frame_button(self.shape_menu_at, "Una forma", "", "Rectángulo, círculo, triángulo, estrella o línea", arrow=True),
                         self._frame_button(self.photos, "Una foto", "", "Una foto o un PNG de tu equipo"),
                         self._frame_button(self.add_menu_at, "De Vector o Graphics", "", "Un logo, un dibujo o un cartel: llega por capas y sigue enlazado", arrow=True)]
        for b in self.starters:
            h.addWidget(b)
        h.addStretch(1)
        v.addLayout(h)

    def _slider(self, key, name, lo, hi, start, step, fmt, fn, label) -> IN.Slider:
        """Un mando ligado al motor: `fn(doc, valor)`; mientras se arrastra se ve, y al soltar es un paso."""
        s = self.rows[key] = IN.Slider(name, lo, hi, start, step=step, fmt=fmt)

        def go(v, final):
            self._try(lambda: self.ed.preview(fn, v))
            if final:
                self.ed.settle(label)
        s.changed.connect(go)
        return s

    def _pages(self) -> None:
        self._panel()
        IN.dress(self.stack, "motion", "PF-VID")
        px = "{:.0f} px".format
        pct = "{:.0f} %".format

        def move(**kw):
            return lambda d, v: O.set_move(d, self.tl.sel, self.moment, **{k: f(v) for k, f in kw.items()})
        # texto
        p = self._page("text")
        self.text = QPlainTextEdit()
        self.text.setFixedHeight(84)
        self.text.setTabChangesFocus(True)
        self.text.setAccessibleName("El texto")
        self.text.textChanged.connect(self._typed)
        p.addWidget(self.text)
        self.font_box = QComboBox()
        self.font_box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)      # el nombre más largo no decide lo ancho del panel
        self.font_box.setMinimumContentsLength(8)
        self.font_box.setAccessibleName("Letra")
        self.font_box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.font_box.activated.connect(lambda _i: self._content("Letra", font=self.font_box.currentText()))
        p.addWidget(self.font_box)
        p.addWidget(self._slider("font", "Tamaño de la letra", 8, 400, 108, 1, px, lambda d, v: O.set_content(d, self.tl.sel[0], size=v), "Tamaño de la letra"))
        h = QHBoxLayout()
        self.b_bold = IN.button("Negrita", lambda: self._content("Negrita", bold=self.b_bold.isChecked()))
        self.b_bold.setCheckable(True)
        self.b_ink = IN.button("Color…", lambda: self._color("color", "Color de la letra"))
        h.addWidget(self.b_bold)
        h.addWidget(self.b_ink)
        p.addLayout(h)
        p.addStretch(1)
        # forma
        p = self._page("shape")
        self.b_fill = IN.button("Color de dentro…", lambda: self._color("fill", "Color de dentro"))
        self.b_edge = IN.button("Color del borde…", lambda: self._color("stroke", "Color del borde"))
        p.addWidget(self.b_fill)
        p.addWidget(self._slider("w", "Ancho", 2, 4000, 100, 1, px, lambda d, v: O.set_content(d, self.tl.sel[0], w=v), "Ancho"))
        p.addWidget(self._slider("h", "Alto", 2, 4000, 100, 1, px, lambda d, v: O.set_content(d, self.tl.sel[0], h=v), "Alto"))
        p.addWidget(self._slider("radius", "Esquinas redondas", 0, 300, 0, 1, px, lambda d, v: O.set_content(d, self.tl.sel[0], radius=v), "Esquinas"))
        p.addWidget(self._slider("edge", "Borde", 0, 80, 0, 1, px, lambda d, v: O.set_content(d, self.tl.sel[0], stroke_w=v), "Borde"))
        p.addWidget(self.b_edge)
        p.addStretch(1)
        # movimiento
        p = self._page("move")
        self.seg = IN.Segments(MV.MOMENTS.items(), "in")
        self.seg.changed.connect(self._moment)
        p.addWidget(self.seg)
        p.addWidget(IN.section("Ya preparados"))
        g = QGridLayout()
        g.setSpacing(6)
        self.cards = {}
        for i, k in enumerate(MV.KINDS):
            c = self.cards[k] = Card(k)
            c.clicked.connect(lambda _=False, k=k: self.set_move(k))
            g.addWidget(c, i // 3, i % 3)
        p.addLayout(g)
        self.move_box = QVBoxLayout()
        self.move_box.setSpacing(6)
        p.addLayout(self.move_box)
        self.move_box.addWidget(self._slider("mdur", "Duración", .1, 10, .7, .1, _secs, move(dur=float), "Duración del movimiento"))
        self.dirs = IN.Segments((("left", "←"), ("right", "→"), ("up", "↑"), ("down", "↓")))
        self.dirs.changed.connect(lambda k: self.set_move("", dir=k))
        self.move_box.addWidget(self.dirs)
        self.move_box.addWidget(self._slider("dist", "Recorrido", 0, 2000, 288, 1, px, move(dist=float), "Recorrido"))
        self.amount = {}
        for key, (name, top, _s) in AMOUNT.items():
            deg = key[1] == "turn"
            s = self._slider("".join(key), name, 0, top, START[key], 1, "{:.0f}°".format if deg else pct, move(amount=(float if deg else lambda v: v / 100)), name)
            self.amount[key] = s
            self.move_box.addWidget(s)
        self.spin = IN.check("Dar vueltas enteras", False, lambda on: self.set_move("", spin=on) if not self._filling else None)
        self.move_box.addWidget(self.spin)
        self.l_curve = IN.section("Curva")
        self.move_box.addWidget(self.l_curve)
        self.curve, self.eases = self._curve_box(self.move_box, lambda d, e: O.set_move(d, self.tl.sel, self.moment, ease=e), "out")
        self.b_nomove = IN.button("Quitar el movimiento", lambda: self.act("Quitar el movimiento", O.clear_move, self.tl.sel, self.moment), "inQuiet")
        self.move_box.addWidget(self.b_nomove)
        p.addStretch(1)
        # puntos
        p = self._page("keys")
        self.l_keys = IN.text("")
        p.addWidget(self.l_keys)
        self.vals, self.diamonds = {}, {}
        for prop, name in M.PROPS.items():
            h = QHBoxLayout()
            h.setSpacing(6)
            lb = IN.text(name, "", False)
            lb.setFixedWidth(76)
            h.addWidget(lb)
            self.vals[prop] = []
            for i, axis in enumerate(("de lado", "de alto") if prop == "pos" else ("",)):
                e = QLineEdit()
                e.setAccessibleName(f"{name} {axis}".strip())
                e.setAlignment(Qt.AlignRight)
                e.setStyleSheet("padding: 0 7px;")
                e.editingFinished.connect(lambda e=e, prop=prop: self._written(prop, e))
                self.vals[prop].append(e)
                h.addWidget(e, 1)
            b = self.diamonds[prop] = QPushButton("◇")
            b.setCheckable(True)
            b.setFixedWidth(36)
            b.setStyleSheet("padding: 0;")
            b.setFocusPolicy(Qt.TabFocus)
            b.clicked.connect(lambda _=False, prop=prop: self.toggle_key(prop))
            h.addWidget(b)
            p.addLayout(h)
        h = QHBoxLayout()
        self.b_prev, self.b_after = IN.button("Punto anterior", lambda: self.next_key(-1)), IN.button("Punto siguiente", lambda: self.next_key(1))
        h.addWidget(self.b_prev)
        h.addWidget(self.b_after)
        p.addLayout(h)
        self.b_clear = IN.button("Quitar todos los puntos", self.clear_keys, "inQuiet", "Se queda como se ve ahora")
        p.addWidget(self.b_clear)
        p.addStretch(1)
        # curva
        p = self._page("ease")
        self.l_ease = IN.text("")
        p.addWidget(self.l_ease)
        self.kcurve, self.keases = self._curve_box(p, lambda d, e: O.set_ease(d, *self.tl.key, e), "smooth")
        p.addStretch(1)
        # duración
        p = self._page("time")
        p.addWidget(self._slider("start", "Empieza", 0, 30, 0, .1, _secs, lambda d, v: O.shift(d, self.tl.sel[:1], M.near(v) - self._was()["start"]), "Cuándo empieza"))
        p.addWidget(self._slider("dur", "Dura", .1, 30, 4, .1, _secs, lambda d, v: O.trim(d, self.tl.sel[0], "right", M.near(v) - self._was()["dur"]), "Duración"))
        self.b_whole = IN.button("De principio a fin", self.whole, tip="Que esté todo el rato que dura la animación")
        p.addWidget(self.b_whole)
        self.l_whole = IN.text("")
        p.addWidget(self.l_whole)
        p.addStretch(1)
        # al Editor
        p = self._page("editor")
        self.l_editor = IN.text("")
        self.b_editor = IN.button("Llevar al Editor", self.to_editor, "inMain")
        self.b_again = IN.button("Ponerla otra vez", lambda: self.to_editor(True), tip="Otra copia, donde está el cursor del Editor")
        self.c_behind = IN.check("Ver detrás el vídeo", False, self.set_behind, "Solo para guiarte: no sale con la animación")
        for w in (self.l_editor, self.b_editor, self.b_again, self.c_behind):
            p.addWidget(w)
        p.addStretch(1)

    _filling = False

    def _was(self) -> dict:
        """La capa como estaba al empezar a arrastrar."""
        return M.find(self.ed._base or self.doc, self.tl.sel[0])

    def _curve_box(self, lay, fn, smooth: str):
        c, s = Curve(), IN.Segments((("linear", "Recta"), (smooth, "Suave"), ("bounce", "Rebote")))

        def go(e, final):
            self._try(lambda: self.ed.preview(fn, e))
            if final:
                self.ed.settle("Curva")
        c.changed.connect(go)
        s.changed.connect(lambda k: go(k, True))
        lay.addWidget(c)
        lay.addWidget(s)
        return c, s

    def _keys(self) -> None:
        self.put_keys(self)
        self._play_keys(self)
        for b in self.panel.findChildren(QAbstractButton):
            b.setFocusPolicy(Qt.TabFocus)

    def put_keys(self, w) -> None:
        self._put_keys(w, {"Delete": self.remove, "Backspace": self.remove, "Ctrl+D": self.duplicate, "Ctrl+G": self.group, "Ctrl+Shift+G": self.ungroup,
                           "Ctrl+I": self.from_disk, "T": lambda: self.press("text"), "Ctrl+Z": self.undo, "Ctrl+Y": self.redo, "Ctrl+Shift+Z": self.redo,
                           "Ctrl+E": self.export, "Ctrl+S": self.save, "Ctrl++": lambda: self.tl.zoom(1.4), "Ctrl+-": lambda: self.tl.zoom(1 / 1.4),
                           "Ctrl+0": self.tl.fit, "Esc": self._esc})

    def _play_keys(self, w) -> None:
        self._put_keys(w, {"Space": self._space, "Left": lambda: self.step(-1), "Right": lambda: self.step(1), "Home": lambda: self.player.seek(0),
                           "End": lambda: self.player.seek(self.player.last()), "F": self.full_screen})
        if w is not self:
            self._put_keys(w, {"Esc": lambda: self.full_screen(False)})

    def _space(self) -> None:
        b = QApplication.focusWidget()
        b.click() if self.full is None and isinstance(b, QAbstractButton) else self.player.toggle()

    def _esc(self) -> None:
        if self.tl.cancel_drag() or self.stage.cancel_drag():
            return
        if self.open_page:
            self.show_page("")
        else:
            c = self.one()
            self.tl.choose([c["parent"]] if c and c["parent"] else [])

    # ------------------------------------------------------------- imagen
    @property
    def im(self) -> QImage | None:
        """La imagen de ahora, al tamaño en que se ve. Se pinta al pedirla, y solo si ha cambiado algo."""
        if not self.has():
            return None
        w = self.full or self.stage
        r, dpr = w.picture(), w.devicePixelRatioF()
        a, b = max(2, round(r.width() * dpr)), max(2, round(r.height() * dpr))
        skip = self._unread()
        key = (self.player.t, a, b, skip)
        if self._im is None or self._im_of[0] is not self.doc or self._im_of[1] != key:
            self._im, self._im_of = self.painter.frame(self.doc, self.player.t, a, b, skip=skip), (self.doc, key)
        return self._im

    def _ask(self) -> None:
        (self.full or self.stage).update()

    def _photos(self) -> dict:
        """{capa: foto} de lo que enseña una foto."""
        return {c["id"]: c["content"]["path"] for c in self.doc["layers"] if c["kind"] == "el" and c["content"]["type"] == "image" and c["content"].get("path")}

    def _unread(self) -> tuple:
        return tuple(i for i, p in self._photos().items() if self.ready.get(p) is None)

    def _read(self, paths=(), then=None) -> None:
        """Lee fotos en un hilo (las que falten del documento, más `paths`)."""
        if self.reading is not None:
            return
        want = [p for p in dict.fromkeys([*paths, *self._photos().values()]) if p not in self.ready]
        if not want:
            return then() if then else None
        self.reading = Photos(self.painter.photos, want, self)
        self.reading.finished.connect(lambda r=self.reading: self._have(r, then))
        self.reading.start()
        self._notices()

    def _have(self, r, then) -> None:
        self.reading = None
        self.ready.update(r.read)
        r.deleteLater()
        if self.gone:
            return
        self._im = None
        if then:
            then()
        self.side.sync()
        self._notices()
        self._ask()
        self._read()

    def _look_ahead(self, t) -> None:
        """Con más fotos de las que caben en memoria, las que van a entrar se leen antes de que hagan falta."""
        if self.ahead is not None or self.reading is not None:
            return
        got, soon = self.painter.photos.base, self._photos()
        want = [p for p in dict.fromkeys(soon[c["id"]] for c in self.doc["layers"] if c["id"] in soon and t <= M.end(c) and c["start"] <= t + 3)
                if p not in got and self.ready.get(p)]
        if want:
            self.ahead = Photos(self.painter.photos, want, self)
            self.ahead.finished.connect(self._ahead_done)
            self.ahead.start()

    def _ahead_done(self) -> None:
        self.ahead.deleteLater()
        self.ahead = None

    def _at(self, t) -> None:
        self._look_ahead(t)
        self._ask()
        self._ask_behind()
        self.tl.set_time(t, self.player.playing)
        self.l_time.setText(f"{clock(t)} / {clock(M.duration(self.doc))}")
        if not self.player.playing and self.open_page in ("keys", "ease"):
            self._fill()

    def _playing(self, on: bool) -> None:
        self.b_play.set_icon("pause" if on else "play")
        self._ask()
        if not on:
            self._sync()

    # ------------------------------------------------------------- todo cambio acaba aquí
    def _changed(self, first: bool = False) -> None:
        self.tl.tidy()
        self.start.setVisible(not self.has())
        if self.ed._base is None:
            if not first:
                self.save_soon.start()
            if self.tl.fitted:
                self.tl.fit()
            self._read()
            if any(k not in self.found for k in L.linked(self.doc)):
                self.look()
        if self.player.t > self.player.last():
            self.player.seek(self.player.last())
        self._sync()
        if self.ed._base is None:
            self.resizeEvent()
        self._at(self.player.t)

    def lay_side(self, r) -> int:
        """«Traído», si hay algo enlazado y sitio. Si no cabe, lo mismo está en el botón derecho de su capa."""
        on = r.width() >= 860 and r.height() >= 240 and bool(self.side.cards)
        self.side.setVisible(on)
        if not on:
            return 0
        self.side.setGeometry(r.x(), r.y(), WIDTH, min(r.height(), self.side.wanted()))
        return WIDTH + 14

    def _picked(self) -> None:
        kind = self._kind()
        if self.open_page in ("text", "shape") and kind in ("text", "shape") and kind != self.open_page:
            self.show_page(kind)
        else:
            self._sync()
            self.resizeEvent()

    def _sync(self) -> None:
        if self.ed._base is not None:                  # mientras se arrastra, solo lo que cambia
            if self.open_page:
                self._fill()
            self._ask()
            self.tl.update()
            return
        cs, c = self.chosen(), self.one()
        free = bool(cs) and not any(x["locked"] for x in cs)
        can = {"add": True, "text": True, "shape": True, "bg": True, "move": free, "keys": c is not None and free, "ease": c is not None and free, "time": c is not None and free,
               "editor": self.has()}
        for k, b in self.bt.items():
            b.setEnabled(can[k])
        m = c["moves"].get(self.moment) or next(iter(c["moves"].values()), None) if c else None
        self.bt["move"].set_value(MV.KINDS[m["kind"]] if m else "")
        n = sum(len(k) for k in c["keys"].values()) if c else 0
        self.bt["keys"].set_value(str(n) if n else "")
        k = self.tl.key_of()
        self.bt["ease"].set_value(self._ease_name(k["ease"]) if k else "")
        self.bt["time"].set_value(_secs(float(c["dur"])) if c else "")
        self.bt["editor"].set_value("Enlazado" if self.in_editor() else "")
        self.bt["bg"].set_value("Color" if self.doc["bg"] else "Transparente")
        if self.open_page and (not can[self.open_page] or self.open_page in ("text", "shape") and self._kind() != self.open_page):
            self.show_page("")
        for key, b in self.bt.items():
            b.set_on(key == self.open_page)
        self.b_name.set_text(self.b_name.fontMetrics().elidedText(self.doc["name"], Qt.ElideRight, 260))
        self.b_undo.setEnabled(self.ed.history.can_undo())
        self.b_redo.setEnabled(self.ed.history.can_redo())
        self.b_export.setEnabled(self.has() and self.job is None)
        for b in (self.b_back, self.b_play, self.b_next, self.b_full):
            b.setEnabled(self.has())
        if self.open_page:
            self._fill()
        self.side.sync()
        self._notices()
        self._ask()
        self.tl.update()
        if self.mc is not None:
            self.mc.soon.start()

    @staticmethod
    def _ease_name(e) -> str:
        return MV.EASE_NAMES[e] if isinstance(e, str) else "A tu gusto"

    def _fill(self) -> None:
        self._filling = True
        try:
            getattr(self, "_fill_" + self.open_page)(self.one())
        finally:
            self._filling = False

    def _fill_text(self, c) -> None:
        b = c["content"]
        if self.text.toPlainText() != b["text"]:
            self.text.blockSignals(True)
            self.text.setPlainText(b["text"])
            self.text.blockSignals(False)
        if not self.font_box.count():
            self.font_box.addItems([f for f in QFontDatabase.families() if QFontDatabase.isSmoothlyScalable(f)])
        self.font_box.setCurrentText(b["font"])
        self.rows["font"].set(b["size"])
        self.b_bold.setChecked(bool(b.get("bold")))
        self._dab(self.b_ink, b["color"])

    def _fill_shape(self, c) -> None:
        b = c["content"]
        for k, v in (("w", b["w"]), ("h", b["h"]), ("radius", b.get("radius") or 0), ("edge", b.get("stroke_w") or 0)):
            self.rows[k].set(v)
        self.rows["radius"].setVisible(b["shape"] == "rect")
        self.b_fill.setVisible(b["shape"] != "line")
        self._dab(self.b_fill, b["fill"])
        self._dab(self.b_edge, b["stroke"])

    @staticmethod
    def _dab(b, color: str) -> None:
        """La muestra del color, en su botón."""
        from PySide6.QtGui import QIcon, QPainter, QPixmap
        pm = QPixmap(16, 16)
        pm.fill(QColor(P._qt_color(color)) if isinstance(color, str) else QColor(T.MUTED))
        p = QPainter(pm)                                 # con borde: el blanco se ve de día y el negro, de noche
        p.setPen(QColor(T.MUTED))
        p.drawRect(0, 0, 15, 15)
        p.end()
        b.setIcon(QIcon(pm))

    def _fill_move(self, c) -> None:
        cs = self.chosen()
        self.seg.set(self.moment)
        ms = [x["moves"].get(self.moment) for x in cs]
        m = ms[0] if ms and all(x and x["kind"] == ms[0]["kind"] for x in ms if ms[0]) and all(ms) else None
        words = all(x["kind"] == "el" and x["content"]["type"] == "text" for x in cs)
        for k, b in self.cards.items():
            b.setChecked(bool(m) and m["kind"] == k)
            b.setEnabled(k != "letters" or words)
            b.setToolTip("Solo para textos" if k == "letters" and not words else "")
        k = m["kind"] if m else ""
        for w, on in ((self.rows["mdur"], bool(m)), (self.dirs, k in ("slide", "turn")), (self.rows["dist"], k == "slide"), (self.spin, k == "turn" and self.moment == "loop"),
                      (self.b_nomove, any(ms)), *((w, w_ in self.eased()) for w, w_ in ((self.l_curve, k), (self.curve, k), (self.eases, k)))):
            w.setVisible(on)
        at = ("in" if self.moment == "out" else self.moment, k)
        for key, s in self.amount.items():
            s.setVisible(key == at and not (k == "turn" and m.get("spin")))
        if not m:
            return
        self.rows["mdur"].set(m["dur"])
        turn = k == "turn"
        for b, on in zip(self.dirs.b.values(), (True, True, not turn, not turn)):
            b.setVisible(on)
        come = self.moment == "in"
        for k, name, a, b in (("left", "la izquierda", "→", "←"), ("right", "la derecha", "←", "→"), ("up", "arriba", "↓", "↑"), ("down", "abajo", "↑", "↓")):
            b = {"left": "↺", "right": "↻"}.get(k, "") if turn else a if come else b     # la flecha dice hacia dónde se mueve
            name = f"Girar hacia {name}" if turn else f"{'Desde' if come else 'Hacia'} {name}"
            self.dirs.b[k].setText(b)
            self.dirs.b[k].setAccessibleName(name)
            self.dirs.b[k].setToolTip(name)
        self.dirs.set(m["dir"] if not turn else {"up": "left", "down": "right"}.get(m["dir"], m["dir"]))
        W, H = self.shape()
        self.rows["dist"].set(MV.distance(m, W, H) if self.moment != "loop" or m["dist"] is not None else .02 * (W if MV.DIRS[m["dir"]][0] else H))
        if at in self.amount:
            a = m["amount"]
            self.amount[at].set(START[at] if a is None else a if turn else a * 100)
        self.spin.setChecked(m["spin"])
        self.l_curve.setText("Curva · " + self._ease_name(m["ease"]))
        self.curve.set(m["ease"])
        self.eases.set(m["ease"]) if isinstance(m["ease"], str) and m["ease"] in self.eases.b else self.eases.none()

    def eased(self) -> tuple:
        """Los movimientos con curva: mientras está, va y viene solo."""
        return () if self.moment == "loop" else tuple(MV.KINDS)

    def _fill_keys(self, c) -> None:
        t = self.player.t
        lt = float(t - c["start"])
        for prop, es in self.vals.items():
            v = M.value(c, prop, lt)
            unit, k = UNIT[prop]
            for e, x in zip(es, v if prop == "pos" else (v,)):
                if not e.hasFocus() or not e.isModified():
                    e.setText(f"{round(x * k, 1):g} {unit}".replace(".", ","))
            on = any(c["start"] + q["t"] == t for q in c["keys"].get(prop, ()))
            b = self.diamonds[prop]
            b.setChecked(on)
            b.setText("◆" if on else "◇")
            b.setToolTip("Quitar este punto" if on else "Poner un punto aquí: lo que cambies después irá de este al siguiente")
            b.setAccessibleName(f"{M.PROPS[prop]}: {'quitar el punto' if on else 'poner un punto'}")
        ts = self._times(c)
        self.l_keys.setText("Cada rombo guarda cómo está en ese momento. Mueve el cursor, cambia algo y se mueve solo de uno a otro." if not ts else
                            f"{len(ts)} momentos con puntos. Con puntos, lo que cambies vale para donde está el cursor." if len(ts) > 1 else
                            "Un punto. Lleva el cursor a otro momento y cambia algo: se pondrá otro.")
        self.b_clear.setVisible(bool(ts))
        self.b_prev.setEnabled(any(x < t for x in ts))
        self.b_after.setEnabled(any(x > t for x in ts))

    @staticmethod
    def _times(c) -> list:
        return sorted({c["start"] + k["t"] for ks in c["keys"].values() for k in ks})

    def _fill_ease(self, c) -> None:
        k = self.tl.key_of()
        ks = c["keys"].get(self.tl.key[1], []) if k else []
        last = bool(k) and ks[-1]["t"] == k["t"]
        for w in (self.kcurve, self.keases):
            w.setVisible(bool(k) and not last)
        if not k:
            self.l_ease.setText("Elige un punto (un rombo) en la línea de tiempo: la curva dice cómo se va de ese al siguiente.")
            return
        self.l_ease.setText(f"{M.PROPS[self.tl.key[1]]} · " + ("es el último punto: después ya no cambia." if last else f"del punto de {clock(self.tl.key[2])} al siguiente."))
        self.kcurve.set(k["ease"])
        name = "smooth" if k["ease"] == "out" else k["ease"]
        self.keases.set(name) if isinstance(name, str) else self.keases.none()

    def _fill_editor(self, _c) -> None:
        there = self.in_editor()
        self.l_editor.setText(f"Está puesta en «{there[0].doc['name']}». Allí sigue como estaba hasta que la actualices." if there else
                              "Se pone encima de tu vídeo, donde está el cursor, " + ("con su color de fondo." if self.doc["bg"] else "con el fondo transparente.") +
                              " La abres desde allí y sigue editable.")
        self.b_editor.setText("Actualizarla en el Editor" if there else "Llevar al Editor")
        self.b_again.setVisible(bool(there))
        self.c_behind.setVisible(bool(there))
        self.c_behind.setChecked(self.behind_on)

    def _fill_time(self, c) -> None:
        for k, v in (("start", c["start"]), ("dur", c["dur"])):
            s = self.rows[k]
            s.hi = max(30.0, float(v))
            s.set(float(v))
        self.l_whole.setText(f"La animación entera dura {_secs(float(M.duration(self.doc)))}: lo que tarda en acabar la última capa.")

    # ------------------------------------------------------------- avisos
    def _notices(self) -> None:
        lost = [p for p in self._photos().values() if p in self.ready and self.ready[p] is None]
        if self.job is not None:
            self._show_notice(*self.job_notice())
        elif self.reading is not None:
            self._show_notice("Leyendo las fotos…", "Esconder", lambda: self.notice.hide())
        elif self.work is not None and self.work.told:
            self._show_notice(self.work.told, "Esconder", lambda: self.notice.hide())
        elif self._said:
            self._show_notice(*self._said)
        elif lost:
            self._show_notice(f"⚠  No se encuentra «{os.path.basename(lost[0])}»." if len(lost) == 1 else f"⚠  No se encuentran {len(lost)} fotos.", "Buscar…", self.relink)
        elif (old := self._old_links()):
            names = [M.layer_name(gs[0]) for gs in old.values()]
            self._show_notice(f"«{names[0]}» ha cambiado en su original." if len(old) == 1 else f"{len(old)} originales han cambiado.", "Actualizar", lambda: self.update_links(list(old)),
                              later=lambda: self._not_now(old))
        else:
            self._show_notice("")

    def relink(self) -> None:
        for lid, p in list(self._photos().items()):
            if p in self.ready and self.ready[p] is None:
                q = QFileDialog.getOpenFileName(self, f"¿Dónde está «{os.path.basename(p)}»?")[0]
                if not q:
                    return
                self.act("Volver a enlazar", O.set_content, lid, path=q)

    # ------------------------------------------------------------- tareas
    def menu_of(self, key: str):
        """Las tareas que son un menú, y quién lo llena."""
        return {"add": self.fill_add, "bg": self.fill_bg, "shape": None if self._kind() == "shape" else self.fill_shape}.get(key)

    def show_page(self, key: str) -> None:
        self.open_page = key
        self.panel.setVisible(bool(key) and self.mc is None)
        if key:
            self.p_title.setText(PANELS[key])
            self.stack.setCurrentWidget(self.page[key])
        if self.mc is not None:
            self.mc.follow()
        self._sync()
        self.resizeEvent()

    def press(self, key: str) -> None:
        if not self.bt[key].isEnabled():
            return
        fill = self.menu_of(key)
        if fill:
            m = QMenu(self)
            fill(m)
            m.exec(self.bt[key].mapToGlobal(QPoint(0, -m.sizeHint().height() - 8)))
        elif key == "text" and self._kind() != "text":
            self.new_text()
        else:
            self.show_page("" if self.open_page == key else key)

    def _put(self, label: str, fn, *a, **k) -> dict | None:
        """Añade algo donde está el cursor, lo elige y lo enseña."""
        self.player.stop()
        start = self.player.t if self.player.t < self.player.last() else F(0)
        c = self.act(label, fn, *a, start, **k)
        if c:
            if self.player.t < c["start"]:                  # el cursor se había quedado entre dos imágenes: que se vea lo que se acaba de poner
                self.player.seek(c["start"])
            self.tl.choose([c["id"]])
        return c

    def new_text(self, text: str = "Escribe aquí") -> None:
        if self._put("Añadir un texto", O.add_text, text):
            self.show_page("text")
            self.text.setFocus()
            self.text.selectAll()

    def new_shape(self, shape: str) -> None:
        if self._put("Añadir una forma", O.add_shape, shape, fill=TONE, stroke="#FFFFFF" if shape != "line" else TONE):
            self.show_page("shape")

    def fill_shape(self, m: QMenu) -> None:
        for k, name in SHAPES.items():
            m.addAction(name, lambda k=k: self.new_shape(k))

    def shape_menu_at(self) -> None:
        m = QMenu(self)
        self.fill_shape(m)
        b = self.starters[0]
        m.exec(b.mapToGlobal(b.rect().bottomLeft()))

    def fill_bg(self, m: QMenu) -> None:
        a = m.addAction("Transparente", lambda: self.act("Fondo transparente", O.set_background, ""))
        a.setCheckable(True)
        a.setChecked(not self.doc["bg"])
        a = m.addAction("Un color…", self._bg_color)
        a.setCheckable(True)
        a.setChecked(bool(self.doc["bg"]))

    def _bg_color(self) -> None:
        c = QColorDialog.getColor(QColor(self.doc["bg"] or "#0B1A30"), self, "Color del fondo")
        if c.isValid():
            self.act("Color del fondo", O.set_background, c.name())

    def bring(self, paths) -> None:
        """Fotos del equipo, una capa por cada una. Se enlazan: el archivo no se copia ni se cambia."""
        import engine as E
        paths = list(paths)
        links = [p for p in paths if L.kind_of(p)]
        ok = [p for p in paths if os.path.splitext(p)[1].lower() in (*E.IMG_EXT, *E.RAW_EXT)]
        if len(ok) + len(links) < len(paths):
            self.say("Aquí entran fotos, dibujos de Vector o SVG y diseños de Graphics.")
        for p in links:
            self.bring_link(p)
        if ok and self.reading is None:
            for p in ok:
                if self.ready.get(p, 0) is None:
                    del self.ready[p]                  # la última vez no se pudo: se mira otra vez
            self._read(ok, lambda: self._brought(ok))

    def _brought(self, paths) -> None:
        good = [p for p in paths if self.ready.get(p)]
        start = self.player.t if self.player.t < self.player.last() else F(0)

        def put(doc):
            return [O.add_image(doc, p, self.ready[p], start)["id"] for p in good]
        ids = self.act("Añadir fotos" if len(good) > 1 else "Añadir una foto", put) if good else None
        if ids:
            self.tl.choose(ids)
        bad = [os.path.basename(p) for p in paths if p not in good]
        if bad:
            self.say(f"No se puede leer «{bad[0]}»." if len(bad) == 1 else f"No se pueden leer {len(bad)} fotos.")

    # ------------------------------------------------------------- lo enlazado (motion.link)
    def photos(self) -> None:
        import engine as E
        exts = " ".join("*" + e for e in sorted({*E.IMG_EXT, *E.RAW_EXT}))
        self.bring(QFileDialog.getOpenFileNames(self, "Añadir fotos", "", f"Fotos ({exts})")[0])

    def from_disk(self) -> None:
        import engine as E
        exts = " ".join("*" + e for e in sorted({*E.IMG_EXT, *E.RAW_EXT, *L.EXTS}))
        self.bring(QFileDialog.getOpenFileNames(self, "Añadir", "", f"Fotos, dibujos y diseños ({exts})")[0])

    def fill_add(self, m: QMenu) -> None:
        m.addAction("Una foto…", self.photos)
        for title, rows, folder, ext in ((("Un dibujo de Vector"), *self._made("vector"), "Dibujos (*.pfvector *.svg)"), ("Un diseño de Graphics", *self._made("graphics"), "Diseños (*.json)")):
            s = m.addMenu(title)
            for name, path in rows:
                s.addAction(name.replace("&", "&&"), lambda p=path: self.bring([p]))
            if rows:
                s.addSeparator()
            s.addAction("Buscar en el equipo…", lambda f=folder, e=ext, t=title: self.bring([p for p in [QFileDialog.getOpenFileName(self, t, f, e)[0]] if p]))
        m.addSeparator()
        m.addAction("Cualquier archivo…\tCtrl+I", self.from_disk)

    def _made(self, kind: str) -> tuple[list, str]:
        """([(nombre, ruta)] de los últimos, su carpeta)."""
        if kind == "vector":
            import vector_model as VM
            folder, ext = VM.docs_dir(self.cfg), VM.EXT
        else:
            import graphics_engine as G
            folder, ext = G.designs_dir(self.cfg), ".json"
        try:
            found = sorted(((e.stat().st_mtime, e.path) for e in os.scandir(folder) if e.is_file() and e.name.lower().endswith(ext)), reverse=True)
        except OSError:
            return [], folder
        rows = []
        for _t, p in found[:24]:
            name = os.path.splitext(os.path.basename(p))[0]
            if kind == "graphics":
                from fashion_design import design_name
                if name in ("marca", "calcos"):        # no son diseños
                    continue
                name = design_name(p)
            rows.append((name, p))
        return rows[:12], folder

    def add_menu_at(self) -> None:
        m = QMenu(self)
        self.fill_add(m)
        b = self.starters[2]
        m.exec(b.mapToGlobal(b.rect().bottomLeft()))

    def _job(self, fn, then, told: str = "") -> None:
        """Hace `fn` en un hilo, uno detrás de otro; `then(lo que da)` en la ventana, si sigue abierto lo mismo."""
        self.jobs.append((fn, then, told, self.doc["id"]))
        self._next_job()

    def _next_job(self) -> None:
        if self.work is not None or not self.jobs or self.gone:
            return
        fn, then, told, of = self.jobs.pop(0)
        self.work = Work(fn, self)
        self.work.told = told
        self.work.finished.connect(lambda w=self.work: self._job_done(w, then, of))
        self.work.start()
        self._notices()

    def _job_done(self, w, then, of) -> None:
        if self.gone:
            return
        if self.ed._base is not None:                  # a mitad de un arrastre: al soltar
            QTimer.singleShot(150, lambda: self._job_done(w, then, of))
            return
        self.work = None
        w.deleteLater()
        if of == self.doc["id"]:
            if w.error:
                self.say(w.error)
            else:
                then(w.out)
        self._notices()
        self._next_job()

    def bring_link(self, path: str) -> None:
        """Un dibujo o un diseño: por capas y enlazado, donde está el cursor."""
        name = os.path.basename(path)
        many = self._try(lambda: L.sheets(path))
        if not many:
            return
        sheet = ""
        if len(many) > 1:
            names = [f"{i + 1} · {n}" for i, (_k, n) in enumerate(many)]
            got, ok = QInputDialog.getItem(self, "¿Cuál traes?", f"«{name}» tiene {len(many)}:", names, 0, False)
            if not ok:
                return
            sheet = many[names.index(got)][0]
        self._job(lambda: L.read(path, sheet, self.cfg), self._linked, f"Leyendo «{name}»…")

    def _linked(self, src) -> None:
        L.note(src)
        self.found[src.orig, src.sheet] = src.sig
        if self._put(f"Traer «{src.name}»", L.add, src) and src.whole:
            self.say(f"«{src.name}» tiene más de {L.MAX_PIECES} piezas: ha llegado de una. Para moverlas por separado, agrúpalas antes en Vector.")

    def link_state(self, link: dict) -> str:
        return L.state(link, self.found.get((link["orig"], str(link.get("sheet") or "")), ""))

    def look(self) -> None:
        """Mira si los originales han cambiado (en un hilo; sin releer los que siguen igual) y si las fotos siguen en su sitio."""
        gone = [p for p in self._photos().values() if self.ready.get(p) and not os.path.isfile(p)]
        if gone:
            self.ready.update(dict.fromkeys(gone))
            self._notices()
        keys = list(L.linked(self.doc))
        if keys and not any(j[2] == "" for j in self.jobs):
            cfg = self.cfg
            self._job(lambda: {k: L.look(*k, cfg) for k in keys}, self._looked)

    def _looked(self, now: dict) -> None:
        if any(self.found.get(k) != v for k, v in now.items()):
            self.found.update(now)
            self._sync()
            self.resizeEvent()

    def _back(self, state) -> None:
        if state == Qt.ApplicationActive and self.isVisible() and not self.gone:
            self.look()

    def showEvent(self, e):
        super().showEvent(e)
        self._like_video()
        self.look()

    def new_doc(self) -> None:
        super().new_doc()
        self._like_video()

    def _like_video(self) -> None:
        """Una animación por estrenar toma la forma y el ritmo del vídeo que hay en el Editor: es para ponerla encima."""
        shell = self._shell()
        v = shell.made("video") if shell is not None and hasattr(shell, "made") else None
        if v is None or not v.has() or self.has() or self.path or self.ed.history.undo_stack:
            return
        import video.model as VM
        w, h = VM.FORMATS[v.doc["format"]]
        if (w, h, v.doc["fps"]) != (self.doc["w"], self.doc["h"], self.doc["fps"]):
            self.put_back(dict(self.doc, w=w, h=h, fps=v.doc["fps"]))

    def _old_links(self) -> dict:
        """Los que han cambiado y no se han dejado para luego."""
        return {k: gs for k, gs in L.linked(self.doc).items() if self.link_state(gs[0]["link"]) == "changed" and (k, self.found[k]) not in self.later}

    def _not_now(self, old: dict) -> None:
        self.later |= {(k, self.found[k]) for k in old}
        self._notices()

    def link_do(self, key: tuple, state: str) -> None:
        self.update_links([key]) if state == "changed" else self.find_link(key)

    def update_links(self, keys: list) -> None:
        for k in keys:
            self._job(lambda k=k: L.read(*k, self.cfg), lambda src, k=k: self._updated(k, src), f"Leyendo «{os.path.basename(k[0])}»…")

    def find_link(self, key: tuple) -> None:
        """El original está en otro sitio: se busca, y se trae como esté ahora."""
        name = os.path.basename(key[0])
        ext = os.path.splitext(name)[1]
        p = QFileDialog.getOpenFileName(self, f"¿Dónde está «{name}»?", os.path.dirname(key[0]), f"*{ext}")[0]
        if p:
            self._job(lambda: L.read(p, key[1], self.cfg), lambda src: self._updated(key, src), f"Leyendo «{os.path.basename(p)}»…")

    def _updated(self, key: tuple, src) -> None:
        gs = L.linked(self.doc).get(key)
        if not gs:
            return
        L.note(src)
        self.found[src.orig, src.sheet] = src.sig
        self.player.stop()
        rep = self.act(f"Actualizar «{M.layer_name(gs[0])}»", L.refresh, [g["id"] for g in gs], src)
        if rep:
            self.say(L.told(M.layer_name(gs[0]), rep))

    def choose_link(self, key: tuple) -> None:
        ids = [g["id"] for g in L.linked(self.doc).get(key, ())]
        if ids:
            self.tl.choose(ids[:1])

    def _shell(self):
        w = self.parentWidget()
        while w is not None and not hasattr(w, "open_in"):
            w = w.parentWidget()
        return w or next((x for x in QApplication.topLevelWidgets() if hasattr(x, "open_in") and hasattr(x, "env_btn")), None)

    def edit_link(self, key: tuple) -> None:
        """Abre el original en su módulo; al volver, se mira si ha cambiado."""
        shell, env = self._shell(), L.KINDS[L.kind_of(key[0])][1]
        if shell is None or not os.path.isfile(key[0]):
            self.say("Para eso hay que abrir Motion dentro de PhootFlow." if shell is None else f"No se encuentra «{os.path.basename(key[0])}».")
            return
        self.save_now()
        shell.open_in(env, key[0], "motion", True)

    def fill_link(self, m: QMenu, key: tuple) -> None:
        gs = L.linked(self.doc)[key]
        state, kind = self.link_state(gs[0]["link"]), gs[0]["link"]["kind"]
        if state in ("missing", "broken"):
            m.addAction("Buscar el original…", lambda: self.find_link(key))
        else:
            m.addAction("Actualizar desde el original", lambda: self.update_links([key])).setEnabled(state == "changed")
        if kind != "svg":
            m.addAction(f"Editar en {kind.capitalize()}", lambda: self.edit_link(key)).setEnabled(state != "missing")
        m.addAction("Quitar el enlace", lambda: self.act("Quitar el enlace", L.unlink, [g["id"] for g in gs]))

    def link_menu(self, key: tuple, at) -> None:
        m = QMenu(self)
        self.fill_link(m, key)
        m.exec(at)

    # ------------------------------------------------------------- movimiento
    def _moment(self, k: str) -> None:
        self.moment = k
        self._sync()
        self.resizeEvent()

    def set_move(self, kind: str = "", **values) -> None:
        self.act(MV.KINDS.get(kind, "Movimiento"), O.set_move, self.tl.sel, self.moment, kind, **values)
        self.resizeEvent()
        if kind:
            self.show_move()

    def show_move(self) -> None:
        """Se ve al momento lo que se acaba de elegir."""
        cs = self.chosen()
        c = min(cs, key=lambda c: c["start"])
        a, b = (F(v).limit_denominator(1000) for v in MV.spans(c["moves"], float(c["dur"])))
        if self.moment == "in":
            self.player.play(c["start"], M.snap(self.doc, c["start"] + a))
        elif self.moment == "out":
            self.player.play(M.end(c) - b, M.end(c))
        else:
            self.player.play(c["start"] + a, min(M.end(c) - b, c["start"] + a + F(c["moves"]["loop"]["dur"]).limit_denominator(1000)))

    # ------------------------------------------------------------- puntos
    def _written(self, prop: str, e: QLineEdit) -> None:
        if not e.isModified():
            return
        e.setModified(False)
        c, n = self.one(), _num(e.text())
        if c is None:
            return
        if n is None:
            self.say("Ahí va un número.")
            self._fill()
            return
        n /= UNIT[prop][1]
        if prop == "pos":
            v = list(M.value(c, "pos", float(self.player.t - c["start"])))
            v[self.vals["pos"].index(e)] = n
            n = v
        self.act(M.PROPS[prop], O.set_value, c["id"], prop, self.player.t, n)

    def toggle_key(self, prop: str) -> None:
        c, t = self.one(), self.player.t
        if any(c["start"] + k["t"] == t for k in c["keys"].get(prop, ())):
            self.act("Quitar un punto", O.drop_key, c["id"], prop, t)
        elif self.act("Poner un punto", lambda d: O.add_key(d, c["id"], prop, t) or True):
            self.tl.choose_key(c["id"], prop, t)

    def next_key(self, way: int) -> None:
        ts = [x for x in self._times(self.one()) if (x > self.player.t if way > 0 else x < self.player.t)]
        if ts:
            self.player.seek(ts[0] if way > 0 else ts[-1])

    def clear_keys(self) -> None:
        c, t = self.one(), self.player.t
        self.act("Quitar los puntos", lambda d: [O.clear_keys(d, c["id"], p, t) for p in list(c["keys"])])

    def key_menu(self, at) -> None:
        lid, prop, t = self.tl.key
        m = QMenu(self)
        m.addAction("Quitar este punto", lambda: self.act("Quitar un punto", O.drop_key, lid, prop, t))
        m.addAction("Su curva…", lambda: self.show_page("ease"))
        m.exec(at)

    # ------------------------------------------------------------- capas
    def edit(self, lid: str) -> None:
        """Doble clic: a cambiar lo que es."""
        kind = self._kind()
        self.show_page(kind if kind in ("text", "shape") else "move")
        if kind == "text":
            self.text.setFocus()
            self.text.selectAll()

    def _content(self, label: str, **values) -> None:
        if not self._filling and self.one():
            self.act(label, O.set_content, self.tl.sel[0], **values)

    def _typed(self) -> None:
        if self._kind() == "text":
            self._try(lambda: self.ed.do("Escribir", O.set_content, self.tl.sel[0], text=self.text.toPlainText(), key="texto"))

    def _color(self, key: str, title: str) -> None:
        old = self.one()["content"].get(key)
        c = QColorDialog.getColor(QColor(P._qt_color(old)) if isinstance(old, str) else QColor(TONE), self, title, QColorDialog.ShowAlphaChannel)
        if c.isValid():
            self._content(title, **{key: c.name() if c.alpha() == 255 else f"{c.name()}{c.alpha():02x}"})

    def whole(self) -> None:
        c, end = self.one(), M.duration(self.doc)

        def go(doc):
            O.trim(doc, c["id"], "left", -c["start"])
            O.trim(doc, c["id"], "right", end - M.end(M.find(doc, c["id"])))
        self.act("De principio a fin", go)

    def remove(self) -> None:
        if self.tl.key and self.open_page in ("keys", "ease", ""):
            self.act("Quitar un punto", O.drop_key, *self.tl.key)
        elif self.tl.sel:
            self.act("Quitar", O.remove, list(self.tl.sel))

    def duplicate(self) -> None:
        ids = self.act("Duplicar", O.duplicate, list(self.tl.sel)) if self.tl.sel else None
        if ids:
            self.tl.choose(ids)

    def group(self) -> None:
        if len(self.tl.sel) > 1:
            g = self.act("Juntar en un grupo", O.group, list(self.tl.sel), self.player.t)
            if g:
                self.tl.choose([g["id"]])

    def ungroup(self) -> None:
        c = self.one()
        if c and c["kind"] == "group":
            ids, tied = [x["id"] for x in M.children(self.doc, c["id"])], bool(c.get("link"))
            kept = self.act("Soltar el grupo", O.ungroup, c["id"], self.player.t)
            if kept is not None:
                self.tl.choose(ids)
                if not kept:
                    self.say("El grupo se movía entero: al soltarlo, ese movimiento se ha quitado. Ctrl+Z lo devuelve.")
                elif tied:
                    self.say("Sus capas quedan sueltas y ya no avisan si cambia el original. Ctrl+Z las vuelve a juntar.")

    def raise_layer(self, by: int) -> None:
        c = self.one()
        if c:
            i = M.children(self.doc, c["parent"]).index(c)
            self.act("Subir" if by > 0 else "Bajar", O.order, c["id"], max(0, i + by))

    def rename_layer(self, lid: str) -> None:
        c = M.find(self.doc, lid)
        name, ok = QInputDialog.getText(self, "Nombre de la capa", "Nombre:", text=M.layer_name(c))
        if ok:
            self.act("Cambiar el nombre", O.set_layer, lid, name=name)

    def fill_layer(self, m: QMenu) -> None:
        cs, c = self.chosen(), self.one()
        key = next((k for k, gs in L.linked(self.doc).items() if c in gs), None)
        if key:
            self.fill_link(m, key)
            m.addSeparator()
        if c:
            m.addAction("Cambiar el nombre…", lambda: self.rename_layer(c["id"]))
        m.addAction("Duplicar\tCtrl+D", self.duplicate)
        if len(cs) > 1:
            m.addAction("Juntar en un grupo\tCtrl+G", self.group)
        if c and c["kind"] == "group":
            m.addAction("Soltar el grupo\tCtrl+Mayús+G", self.ungroup)
        if c:
            n, i = len(M.children(self.doc, c["parent"])), M.children(self.doc, c["parent"]).index(c)
            for name, by, ok in (("Subir una", 1, i < n - 1), ("Bajar una", -1, i > 0), ("Traer delante de todo", n, i < n - 1), ("Llevar detrás de todo", -n, i > 0)):
                m.addAction(name, lambda by=by: self.raise_layer(by)).setEnabled(ok)
        off = all(x["hidden"] for x in cs)
        m.addAction("Enseñar" if off else "Esconder", lambda: self._each("Enseñar" if off else "Esconder", hidden=not off))
        lock = all(x["locked"] for x in cs)
        m.addAction("Desbloquear" if lock else "Bloquear", lambda: self._each("Desbloquear" if lock else "Bloquear", locked=not lock))
        m.addSeparator()
        m.addAction("Quitar\tSupr", lambda: self.act("Quitar", O.remove, list(self.tl.sel))).setEnabled(not any(x["locked"] for x in cs))

    def _each(self, label: str, **kw) -> None:
        self.act(label, lambda d: [O.set_layer(d, i, **kw) for i in self.tl.sel])

    def layer_menu(self, at) -> None:
        m = QMenu(self)
        self.fill_layer(m)
        m.exec(at)

    # ------------------------------------------------------------- el documento
    def fill_name(self, m: QMenu) -> None:
        m.addAction("Cambiar el nombre…", self.rename)
        s = m.addMenu("Medida")
        for k, name in FMT.items():
            w, h = M.FORMATS[k]
            a = s.addAction(f"{name} · {w} × {h}", lambda w=w, h=h: self.act("Medida", O.set_size, w, h))
            a.setCheckable(True)
            a.setChecked((w, h) == self.shape())
        if self.tl.sel:
            self.fill_layer(m.addMenu("Lo elegido"))
        m.addAction("Animación nueva", self.new_doc)
        old = [r for r in STORE.list_projects(self.cfg) if r["id"] != self.doc["id"]][:12]
        if old:
            m.addSeparator()
            for r in old:
                m.addAction(r["name"].replace("&", "&&"), lambda r=r: self.open_project(r["id"]))

    def open_doc(self, doc: dict) -> None:
        self.player.stop()
        self.ed = O.Editor(doc)
        self.ed.on_change.append(self._changed)
        self.player.t, self.tl.sel, self.tl.key, self.tl.opened, self._im = F(0), [], None, set(), None
        self.tl.fitted = True
        self.painter.forget()
        self.later = set()
        self.behind_on, self.behind_id, self.back_im = False, "", None
        self.show_page("")
        self._changed(first=True)
        self.look()
        self.renamed.emit()

    def put_back(self, doc: dict) -> None:
        """La misma animación en otro momento de su historial: Ctrl+Z empieza de nuevo desde ahí."""
        saved, name = self.ed.history.saved, self.doc["name"]
        self.player.stop()
        self.ed = O.Editor(doc)
        self.ed.history.saved = saved
        self.ed.on_change.append(self._changed)
        self._changed()
        if name != self.doc["name"]:
            self.renamed.emit()

    def open_path(self, path: str) -> bool:
        """Una animación de aquí o de fuera (entra como otra: nunca pisa); una foto, a la que está abierta."""
        if os.path.splitext(path)[1].lower() != M.EXT:
            self.bring([path])
            return True
        try:
            home = os.path.dirname(os.path.abspath(path))
            if os.path.normcase(os.path.dirname(home)) == os.path.normcase(os.path.abspath(STORE.projects_dir(self.cfg))):
                try:
                    STORE.read(path)
                except ValueError:                       # una de aquí, dañada: su última versión buena
                    STORE.repair(self.cfg, os.path.basename(home))
            pid = STORE.import_file(self.cfg, path)["id"]
            return pid == self.doc["id"] and bool(self.path) or self.open_project(pid)
        except (OSError, ValueError, KeyError, TypeError) as e:
            import errores
            errores.report(e, accion="motion.abrir")
            self.say(f"No se ha podido abrir «{os.path.basename(path)}»: el archivo no se puede leer.")
            return False

    # ------------------------------------------------------------- exportar
    def export(self) -> None:
        if not self.has():
            self.say("Aún no hay nada que exportar: añade un texto, una forma o una foto.")
        elif self.job is None:
            m = QMenu(self)
            self.fill_export(m)
            m.exec(self.cursor().pos())

    def fill_export(self, m: QMenu) -> None:
        m.setToolTipsVisible(True)
        clear = not self.doc["bg"]
        for how, name, tip in (("mp4", "Vídeo MP4, con el fondo negro…" if clear else "Vídeo MP4…", "Para enseñarla o subirla. Un MP4 no puede ser transparente"),
                               ("mov", "Vídeo MOV con transparencia…", "Para montarla encima de un vídeo en otro programa. Ocupa bastante más"),
                               ("png", "Imágenes PNG sueltas con transparencia…", "Una por fotograma, en una carpeta")):
            m.addAction(name, lambda how=how: self.export_as(how)).setToolTip(tip)

    def export_as(self, how: str) -> None:
        why = X.check(self.doc, how)
        if why:
            self.say("⚠  " + " ".join(why))
            return
        import export_visible as EV
        import free_export_ui as FEU
        from PySide6.QtCore import QStandardPaths
        if not FEU.ask(self, "video"):
            return
        folder, name = QStandardPaths.writableLocation(QStandardPaths.MoviesLocation), EV.safe_name(self.doc["name"])
        if how == "png":
            d = QFileDialog.getExistingDirectory(self, "Dónde poner la carpeta con las imágenes", folder)
            p = d and os.path.join(d, name)
        else:
            p = QFileDialog.getSaveFileName(self, "Guardar la animación", os.path.join(folder, name + X.HOW[how]), f"Vídeo (*{X.HOW[how]})", options=QFileDialog.DontConfirmOverwrite)[0]
        if p:
            self.export_to(p, how)

    def export_to(self, path: str, how: str = "mp4") -> None:
        self.player.stop()
        self.run_job(X.Export(self.doc, path, self.cfg, how))

    # ------------------------------------------------------------- el Editor (`video.over`)
    def in_editor(self) -> tuple | None:
        """(la vista del Editor, el trozo de su vídeo donde está puesta esta animación), si lo está."""
        shell = self._shell()
        v = shell.made("video") if shell is not None and hasattr(shell, "made") else None
        cs = v.motion_clips(self.path) if v is not None and self.path else []
        return (v, next((c for c in cs if c["id"] == self.behind_id), cs[0])) if cs else None

    def to_editor(self, again: bool = False) -> None:
        """Encima del vídeo que hay abierto en el Editor, donde está su cursor. Si ya está puesta, allí se pone al día."""
        import shell_open as SO
        shell = self._shell()
        if shell is None or not hasattr(shell, "made"):
            self.say("Para eso hay que abrir Motion dentro de PhootFlow.")
            return
        self.player.stop()
        if not self.save():
            return
        path, there = self.path, self.in_editor()
        if there and not again:
            there[0].editing = os.path.abspath(path)           # al enseñarse, se pone al día sola
        trip = SO.trip(shell)
        if not (SO.go_back(shell) if trip and trip["desde"] == "video" and trip["destino"] == "motion" else shell.switch("video")):
            return
        v = shell.video
        if there and not again:
            v.look_motions()
            v.tl.choose(there[1]["id"])
        else:
            v.add_motion(path)

    def show_behind(self, cid: str) -> None:
        """Se ha venido desde el Editor a cambiar la del trozo `cid`: su vídeo, detrás."""
        self.behind_id = cid
        self.set_behind(True)

    def set_behind(self, on: bool) -> None:
        self.behind_on, self.back_im = bool(on), None
        self._ask_behind()
        self._sync()

    def _ask_behind(self) -> None:
        there = self.in_editor() if self.behind_on else None
        if not there:
            self.back_im = None
            return
        import video.model as VM
        import video.over as OV
        v, c = there
        if self.backer is None:
            from video.player import Renderer
            self.backer = Renderer(self, self.cfg)
            self.backer.ready.connect(self._behind_ready)
            self.backer.start()
        doc = dict(v.doc, tracks=[dict(t, clips=[x for x in t["clips"] if x["id"] != c["id"]]) for t in v.doc["tracks"]])
        r, (fw, fh) = self.stage.picture(), VM.FORMATS[doc["format"]]
        x, y, a, _b = OV.box({"w": self.doc["w"], "h": self.doc["h"]}, c["place"], fw, fh)
        s = r.width() / a                                       # px de la ventana por px del vídeo
        self.back_at = QRectF(r.x() - x * s, r.y() - y * s, fw * s, fh * s)
        k = min(1.0, 1080 / (min(fw, fh) * s)) * s
        t = min(max(F(0), c["start"] + self.player.t - c["in"]), max(F(0), VM.duration(v.doc) - VM.frame_dur(v.doc)))
        self.backer.ask(doc, t, max(2, int(fw * k)), max(2, int(fh * k)), light=self.player.playing)

    def _behind_ready(self, _what, im) -> None:
        if self.behind_on:
            self.back_im = im
            self.stage.update()

    # ------------------------------------------------------------- soltar y cerrar
    def dragEnterEvent(self, e):
        from library.link import MIME
        if e.mimeData().hasUrls() or e.mimeData().hasFormat(MIME):
            e.acceptProposedAction()

    def dropEvent(self, e):
        from vector_canvas import dropped_paths
        self.bring(dropped_paths(e.mimeData()))
        e.acceptProposedAction()

    def save_now(self) -> bool:
        self.player.stop()
        return not self.has() and not self.path or self.save()

    def may_close(self) -> bool:
        return self.may_drop_job() and self.save_now()

    def shutdown(self) -> None:
        if self.gone:
            return
        self.gone = True
        self.drop_job()
        self.save_now()
        if self.backer is not None:
            self.backer.finish()
        self.save_soon.stop()
        self.full_screen(False)
        self.jobs.clear()
        if self.work is not None:
            self.work.wait()
        for r in (self.reading, self.ahead):
            if r is not None:
                r.over = True
                r.wait()
        self.closed.emit()


def main() -> int:
    """`python -m motion`: la pantalla sola, si VIDEO está encendido."""
    import sys

    from PySide6.QtCore import QSettings

    from storage import home as H
    from video_shell import ENV_VAR, wanted
    if not wanted(QSettings("PhootFlow", "PhootFlow")):
        print(f"VIDEO está apagado. Para verlo: {ENV_VAR}=1")
        return 1
    app = QApplication(sys.argv[:1])
    v = MotionView(H.data())
    v.setWindowTitle("PhootFlow · Motion")
    v.resize(1600, 900)
    v.show()
    return app.exec()

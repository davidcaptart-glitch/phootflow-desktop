"""CINEMATICS, la ventana (dirección C; dibujos aprobados `laminas_noche/cinematics_C`, D-515): la escena a toda ventana y, encima, los planos y el panel de
la cámara. La forma es la de VIDEO y MOTION (`video.room.Room`); el visor, el de RENDER; los mandos, los de `shell_inside`.

Está detrás de su interruptor (`cinematics_shell`)."""
from __future__ import annotations

import os
from fractions import Fraction as F

import numpy as np
from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QApplication, QColorDialog, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QMenu, QMessageBox,
                               QSizePolicy, QVBoxLayout, QWidget)

import cinematics.anim as A
import cinematics.bring as BR
import cinematics.camera as C
import cinematics.film as X
import cinematics.clash as CL
import cinematics.mech as ME
import cinematics.mech_tools as MT
import cinematics.mech_view as MP
import cinematics.model as M
import cinematics.ops as O
import cinematics.to_video as TV
import motion.moves as MV
import shell_buttons as B
import shell_inside as IN
import theme as T
from cinematics.lanes import CinemaLanes
from cinematics.stage import Stage, when
from cinematics.store import STORE
from motion.curve import Curve
from motion.player import Player, Work
from motion.timeline import clock
from render3d import lights as LT
from render3d import model_import as MI
from render3d import scene as SC
from render3d import scene_doc as SD
from render3d import shots as SH
from video.room import Room, _tone

TONE = "#8FF0C4"
TASKS = [("select", "Elegir", "Elegir objetos y mover la vista"), ("move", "Colocar", "Mover, girar o cambiar de tamaño lo elegido, a esta hora si ya se mueve, o para todo el rodaje"),
         ("anim", "Movimiento", "Que lo elegido gire, se desplace, suba o aparezca, por puntos"), None,
         ("shots", "Planos", "Los planos del rodaje, en orden"), ("camera", "Cámara", "Cómo se mueve la cámara en este plano, su objetivo y cuánto dura"),
         ("lights", "Luces", "Las luces de la escena"), ("env", "Entorno", "El fondo y la luz de alrededor"), None,
         ("preview", "Vista previa", "Ver el rodaje entero por la cámara"), ("format", "Formato", "La medida del vídeo")]
SAMPLES = {**MP.SAMPLES, "clash": ("88",), "motor": ("88 rpm",), "anim": ("88",), "shots": ("88",), "camera": ("200 mm",), "lights": ("88",), "format": ("16:9",)}
PANELS = {**MP.PANELS, "clash": "Choques", "motor": "Motor", "anim": "Movimiento", "shots": "Planos", "camera": "Cámara", "lights": "Luces", "env": "Entorno", "scene": "La escena", "export": "Exportar", "video": "A Video"}
MECH = [("motor", "Motor", "Que una pieza gire o corra y mueva lo que lleva unido"), ("clash", "Choques", "Qué piezas se meten una en otra al moverse, y cuándo"), *MP.TASKS[2:], None]
MECH[1:1] = MP.TASKS[:2]
PARTS = (("cinema", "Cinema", ("anim", "shots", "camera", "lights", "env", "format")), ("mech", "Mechanics", ("motor", "clash", *MP.PANELS)))      # el selector sale con el primer mecanismo
TO_VIDEO = ("video", "A Video", "Los planos, en orden, al vídeo que montas en Video")
CARDS = {"still": "camara_quieta", "in": "camara_acercar", "side": "camara_lado", "around": "camara_rodear", "follow": "camara_seguir", "hand": "camara_mano"}
TIPS = {"still": "La cámara no se mueve", "in": "Se acerca a lo que mira, o se aleja", "side": "Se desliza hacia un lado", "around": "Da la vuelta alrededor",
        "follow": "Se queda en su sitio y no pierde de vista un objeto", "hand": "Por los puntos que tú pongas"}
WAYS = {"in": (("1", "Acercar"), ("-1", "Alejar")), "side": (("1", "A la derecha"), ("-1", "A la izquierda")), "around": (("1", "Hacia un lado"), ("-1", "Hacia el otro"))}
ANIM = {"turn": ("girar", "Da vueltas sobre sí mismo"), "slide": ("objeto_desplazar", "Se va hacia un lado"), "lift": ("objeto_subir", "Sube, o baja"),
        "show": ("escalar", "Crece desde nada, o se va"), "hand": ("puntos_clave", "Por los puntos que tú pongas")}
A_WAYS = {"turn": (("1", "Hacia un lado"), ("-1", "Hacia el otro")), "slide": (("1", "A la derecha"), ("-1", "A la izquierda")), "lift": (("1", "Subir"), ("-1", "Bajar")),
          "show": (("1", "Aparecer"), ("-1", "Desaparecer"))}
FMT = {"16:9": "Horizontal", "9:16": "Vertical", "1:1": "Cuadrado"}
STOPS = (0, 16, 11, 8, 5.6, 4, 2.8, 2, 1.4)            # de nítido a muy desenfocado
ENVS = {"studio": "Estudio", "outdoor": "Exterior", "showroom": "Exposición"}
BRING = {"scene": "De Render", "part": "De Forms", "figure": "De Sculpt", "garment": "De Fashion", "vehicle": "De Signage"}
FILES = "Modelos 3D (*.glb *.gltf *.obj *.stl *.ply *.3mf)"
THUMB_H = 44


def _wait(s: float) -> str:
    return f"{round(s)} s" if s < 90 else f"{round(s / 60)} min"


def _secs(v: float) -> str:
    return f"{v:.1f} s".replace(".", ",")


def _stop(i: float) -> str:
    f = STOPS[int(i)]
    return "Todo nítido" if not f else f"f/{f:g}".replace(".", ",")


class Card(QAbstractButton):
    """Un movimiento preparado: su dibujo y su nombre."""

    def __init__(self, name: str, icon: str, tip: str):
        super().__init__()
        self.icon_name = icon
        self.setText(name)
        self.setAccessibleName(name)
        self.setToolTip(tip)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAttribute(Qt.WA_Hover)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self):
        return QSize(80, 92 if IN.mode_of(self) == "touch" else 78)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on, tone = self.isChecked(), IN.tone_of(self)
        p.setPen(QPen(QColor(T.TEXT_STRONG if self.hasFocus() else tone if on else T.EDGE_HOVER), 2 if on or self.hasFocus() else 1))
        p.setBrush(QColor(T.SURFACE_4 if on else T.SURFACE_3 if self.underMouse() else T.SURFACE_2))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 10, 10)
        p.drawPixmap(QPoint((self.width() - 32) // 2, (self.height() - 24 - 32) // 2 + 3), B.task_icon(self.icon_name, 32, tone))
        p.setPen(QColor(T.TEXT_STRONG))
        p.setFont(T.ui_font(T.UI_TEXT, 13, 500))
        p.drawText(QRectF(0, self.height() - 26, self.width(), 20), Qt.AlignCenter, self.text())
        p.end()


class CinemaView(MP.MechPages, Room):
    TASKS, PARTS, SAMPLES, PANELS, STORE, EDITOR, M = [*TASKS[:2], *MECH, *TASKS[2:]], PARTS, SAMPLES, PANELS, STORE, O.Editor, M
    TONE = TONE
    HEAD = ("El rodaje abierto: su nombre, traer algo más, otro nuevo o los de antes", "Exportar el vídeo (Ctrl+E)")
    MODULE = "cinematics"
    WHAT, TITLE, NAMING = "el rodaje", "Cinematics", "Nombre del rodaje"
    im_of = property(lambda self: self.doc)

    def __init__(self, cfg: str, doc: dict | None = None):
        super().__init__()
        import video_shell as VS
        if VS.has("video"):
            self.TASKS = [*self.TASKS, TO_VIDEO]
        self.part = PARTS[0][0]
        T.load_ui_fonts()
        self.cfg = cfg
        self.setObjectName("videoView")
        self.setMinimumSize(980, 620)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAcceptDrops(True)
        self.setStyleSheet(self._css())
        self.sc, self.serial, self._of, self.notes = None, 0, None, []
        self.jobs, self.work = [], None                # lo que se lee aparte: [(encargo, qué hacer con ello, si se dice, de qué rodaje)]
        self.links: dict = {}                          # modelo → cómo está su original
        self.later: set = set()                        # cambios que se han dejado para luego
        self.thumbs: dict = {}                         # plano → (lo que enseña, su imagen)
        self.light, self._steer, self._filling = "", False, False
        self.stamp, self._posed = 0, None              # cada cambio, un número; y la escena a la hora de ahora
        self._film_queue = None
        self.clash, self._clash_key, self._clash_work, self._clash_stop = None, None, None, []      # lo que se toca, de qué rodaje es, y quien lo busca
        self.ed = O.Editor(doc or M.new_project())
        self.ed.on_change.append(self._changed)
        self.blobs = STORE.blobs(cfg, self.doc["id"])
        self.player = Player(lambda: self.ed.doc, self, M)
        self.player.moved.connect(self._at)
        self.player.state.connect(self._playing)
        QApplication.instance().aboutToQuit.connect(self.shutdown)
        QApplication.instance().applicationStateChanged.connect(self._back)
        self.save_soon = QTimer(self, singleShot=True, interval=2000)
        self.save_soon.timeout.connect(self._autosave)
        self.steady = QTimer(self, singleShot=True, interval=450)      # al dejar de mover la cámara (la rueda no avisa de que acaba)
        self.steady.timeout.connect(self._steered)
        self.clash_soon = QTimer(self, singleShot=True, interval=500)
        self.clash_soon.timeout.connect(self._find_clash)
        self.look_soon = QTimer(self, singleShot=True, interval=350)
        self.look_soon.timeout.connect(self._next_thumb)
        self.stage = Stage(self, TONE)
        self.guard = QWidget(self)
        self.guard.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.guard.setAttribute(Qt.WA_NoSystemBackground)
        self.guard.setProperty("assistantAvoid", True)          # = assistant_ui.AVOID
        self.guard.hide()
        self.stage.cameraChanged.connect(self._camera)
        self.stage.released.connect(self._steered)
        self.stage.selectionChanged.connect(lambda _n, _f: self._sync())
        self.stage.transformed.connect(self._placed)
        self.stage.toolChanged.connect(lambda _t: self._sync())
        self.stage.glFailed.connect(lambda e: self.say("⚠  Este equipo no puede enseñar la escena en 3D: " + e))
        self.tl = CinemaLanes(self, TONE)
        self.tl.seeked.connect(self.player.seek)
        self.tl.picked.connect(self._sync)
        self._groups()
        self._pages()
        self._keys()
        self._changed(first=True)
        self.look()
        self.setFocus()
        import cinematics_actions as CA
        CA.attach(self)

    # ------------------------------------------------------------- lo abierto
    fresh = property(lambda self: not self.has())

    def has(self) -> bool:
        return bool(self.doc["shots"] or M.objects(self.doc))

    def shape(self) -> tuple[int, int]:
        return self.doc["w"], self.doc["h"]

    def here(self) -> tuple | None:
        """(el plano que tiene el cursor, cuánto lleva)."""
        return M.shot_at(self.doc, self.player.t) if self.doc["shots"] else None

    def shot(self) -> dict | None:
        got = self.here()
        return got and got[0]

    def now(self) -> dict | None:
        """La toma de este instante."""
        got = self.here()
        return got and C.look(self.doc, got[0], got[1], self.posed())

    def posed(self, t=None) -> dict | None:
        """La escena a la hora del cursor, o a esa. Sus objetos son copias: el visor los mueve al arrastrar sin tocar el proyecto."""
        if self.sc is None:
            return None
        key = (self.player.t if t is None else M.T(t), self.stamp)
        if self._posed is None or self._posed[0] != key:
            sc = A.pose(self.doc, self.sc, key[0])
            got = key, sc if sc is not self.sc else {**sc, "nodes": [dict(n) for n in sc["nodes"]]}
            if t is not None:
                return got[1]
            self._posed = got
        return self._posed[1]

    def _pose(self) -> None:
        """Lleva al visor la escena de este instante."""
        sc = self.posed()
        if sc is not None and self.stage.sc is not sc and not self.stage._live:
            self.stage.set_scene(sc, refit=False)

    def picked(self) -> list[str]:
        return list(self.stage.nodes)

    def marks_state(self) -> tuple[list[str], str]:
        """Las horas de los puntos a la vista, y cuál está elegido."""
        s = self.shot()
        k = self.tl.key_of()
        return [when(self.doc, s, q) for q, _at in self.stage.marks()], k["id"] if k else ""

    @property
    def im(self) -> QImage | None:
        """La imagen de la cámara, para la pantalla completa y el historial."""
        s = self.now()
        if s is None or self.sc is None:
            return None
        if self.full is not None:
            r, k = self.full.picture(), self.full.devicePixelRatioF()
            w, h = r.width() * k, r.height() * k
        else:
            w, h = 480, 480 * self.doc["h"] / self.doc["w"]
        im = self.stage.frame_image(s, max(2, round(w)), max(2, round(h)))
        return None if im.isNull() else im

    # ------------------------------------------------------------- montar
    def _begin(self, v) -> None:
        self.b_start = self._begin_text(v, "¿Qué quieres rodar?", "Tráelo de donde ya lo tienes. Todo llega enlazado: si cambias el original, te avisa y tú decides.",
                                        "Una escena de Render", lambda: self.bring("scene"))
        h = QHBoxLayout()
        h.addStretch(1)
        self.starters = [self._frame_button(lambda k=k: self.bring(k), name, "", tip) for k, name, tip in (
            ("part", "De Forms", "Una pieza o un ensamblaje"), ("figure", "De Sculpt", "Una figura"), ("garment", "De Fashion", "Una prenda ya vestida"))]
        self.starters.append(self._frame_button(self.from_disk, "Un archivo…", "", "GLB, OBJ, STL, PLY o 3MF de tu equipo (Ctrl+I)"))
        for b in self.starters:
            h.addWidget(b)
        h.addStretch(1)
        v.addLayout(h)

    def _pages(self) -> None:
        self._panel()
        IN.dress(self.stack, "cinematics", "PF-3D")
        # planos
        p = self._page("shots")
        self.shot_box = QVBoxLayout()
        self.shot_box.setSpacing(6)
        p.addLayout(self.shot_box)
        self.b_shot = IN.button("Plano nuevo desde lo que se ve", self.add_shot, "inMain", "La cámara se pone donde estás mirando ahora (N)")
        p.addWidget(self.b_shot)
        h = QHBoxLayout()
        self.b_twice, self.b_drop = IN.button("Duplicar", self.duplicate, tip="Ctrl+D"), IN.button("Quitar el plano", self.remove_shot, "inQuiet")
        h.addWidget(self.b_twice)
        h.addWidget(self.b_drop)
        p.addLayout(h)
        p.addWidget(IN.text("Arrástralos en la línea de tiempo para cambiar el orden."))
        p.addStretch(1)
        # cámara
        p = self._page("camera")
        self.eye = IN.Segments((("out", "Desde fuera"), ("in", "Por la cámara")), "out")
        self.eye.changed.connect(lambda k: self.set_through(k == "in"))
        p.addWidget(self.eye)
        g = QGridLayout()
        g.setSpacing(6)
        self.cards = {}
        for i, k in enumerate(M.MOVES):
            c = self.cards[k] = Card(M.MOVES[k], CARDS[k], TIPS[k])
            c.clicked.connect(lambda _=False, k=k: self.set_move(k))
            g.addWidget(c, i // 3, i % 3)
        p.addLayout(g)
        self.ways = {}
        for k, items in WAYS.items():
            w = self.ways[k] = IN.Segments(items, "1")
            w.changed.connect(lambda way, k=k: self.set_move(k, int(way)))
            p.addWidget(w)
        self.aim = self._combo("A quién sigue", lambda i: self.act("A quién sigue la cámara", O.set_target, self.shot()["id"], aim=i))
        self.r_aim = IN.row("Sigue a", self.aim)
        p.addLayout(self.r_aim)
        p.addWidget(self._slider("focal", "Objetivo", 14, 200, 50, 1, "{:.0f} mm".format, lambda d, v: O.set_lens(d, self._sid, focal=v), "Objetivo"))
        p.addWidget(self._slider("dur", "Duración", .5, 30, 4, .5, _secs, lambda d, v: O.set_dur(d, self._sid, M.near(v)), "Duración del plano"))
        p.addWidget(self._slider("blur", "Desenfoque del fondo", 0, len(STOPS) - 1, 0, 1, _stop, lambda d, v: O.set_lens(d, self._sid, fstop=STOPS[int(v)]), "Desenfoque del fondo"))
        self.focus = self._combo("Qué sale nítido", lambda i: self.act("Enfocar", O.set_target, self.shot()["id"], focus_on=i))
        self.r_focus = IN.row("Enfoca a", self.focus)
        p.addLayout(self.r_focus)
        self.l_curve = IN.section("Curva")
        p.addWidget(self.l_curve)
        self.curve, self.eases = Curve(), IN.Segments((("linear", "Recta"), ("smooth", "Suave"), ("bounce", "Rebote")))
        self.curve.changed.connect(self._eased)
        self.eases.changed.connect(lambda k: self._eased(k, True))
        p.addWidget(self.curve)
        p.addWidget(self.eases)
        h = QHBoxLayout()
        self.b_key = IN.button("Poner un punto", self.add_key, tip="La cámara, como está ahora, a esta hora (K)")
        self.b_nokey = IN.button("Quitar el punto", self.remove_key, "inQuiet")
        h.addWidget(self.b_key)
        h.addWidget(self.b_nokey)
        p.addLayout(h)
        self.l_keys = IN.text("")
        p.addWidget(self.l_keys)
        p.addStretch(1)
        # movimiento
        p = self._page("anim")
        self.l_none = IN.text("Toca algo en la escena. Otro toque en lo mismo coge solo esa parte.")
        p.addWidget(self.l_none)
        self.anim_box = QWidget()
        q = QVBoxLayout(self.anim_box)
        q.setContentsMargins(0, 0, 0, 0)
        q.setSpacing(p.spacing())
        p.addWidget(self.anim_box)
        g = QGridLayout()
        g.setSpacing(6)
        self.anims = {}
        for i, (k, (icon, tip)) in enumerate(ANIM.items()):
            c = self.anims[k] = Card(A.MOVES[k], icon, tip)
            c.clicked.connect(lambda _=False, k=k: self.set_anim(k))
            g.addWidget(c, i // 3, i % 3)
        q.addLayout(g)
        self.a_ways = {}
        for k, items in A_WAYS.items():
            w = self.a_ways[k] = IN.Segments(items, "1")
            w.changed.connect(lambda way, k=k: self.set_anim(k, int(way)))
            q.addWidget(w)
        q.addWidget(self._slider("turns", "Vueltas", .25, 10, 1, .25, lambda v: f"{v:g}".replace(".", ","), lambda d, v: A.set_amount(d, self._on, v * 360), "Vueltas"))
        q.addWidget(self._slider("far", "Cuánto", 0, 100, 10, 1, lambda v: f"{v:g} mm".replace(".", ","), lambda d, v: A.set_amount(d, self._on, v), "Cuánto se mueve"))
        self.l_acurve = IN.section("Curva")
        q.addWidget(self.l_acurve)
        self.acurve, self.aeases = Curve(), IN.Segments((("linear", "Recta"), ("smooth", "Suave"), ("bounce", "Rebote")))
        self.acurve.changed.connect(self._anim_eased)
        self.aeases.changed.connect(lambda k: self._anim_eased(k, True))
        q.addWidget(self.acurve)
        q.addWidget(self.aeases)
        h = QHBoxLayout()
        self.b_point = IN.button("Poner un punto", self.add_point, tip="Tal como está ahora, a esta hora")
        self.b_nopoint = IN.button("Quitar el punto", self.remove_point, "inQuiet")
        h.addWidget(self.b_point)
        h.addWidget(self.b_nopoint)
        q.addLayout(h)
        self.b_noanim = IN.button("Quitar el movimiento", self.remove_anim, "inQuiet")
        q.addWidget(self.b_noanim)
        self.l_points = IN.text("")
        q.addWidget(self.l_points)
        p.addStretch(1)
        # motor
        p = self._page("motor")
        self.motor_of = self._combo("Qué mueve el motor", self.pick_motor)
        p.addWidget(IN.section("La pieza"))
        p.addWidget(self.motor_of)
        self.b_motor = IN.button("Poner el motor", self.add_motor, "inMain", tip="Durante el plano del cursor")
        p.addWidget(self.b_motor)
        self.motor_box = QWidget()
        q = QVBoxLayout(self.motor_box)
        q.setContentsMargins(0, 0, 0, 0)
        q.setSpacing(p.spacing())
        p.addWidget(self.motor_box)
        q.addWidget(self._slider("speed", "Velocidad", 1, 240, 30, 1, lambda v: f"{v:g}".replace(".", ",") + " " + self._unit, self._speed, "Velocidad del motor"))
        q.addWidget(IN.section("Sentido"))
        self.m_way = IN.Segments((("1", "Izquierda"), ("-1", "Derecha")), "1")
        self.m_way.changed.connect(lambda _k: self._filling or self.act("Sentido del motor", self._turn_round))
        q.addWidget(self.m_way)
        q.addWidget(IN.section("Lo que mueve"))
        self.l_moves = IN.text("", "")
        q.addWidget(self.l_moves)
        self.l_stop = IN.text("", "inStrong")
        q.addWidget(self.l_stop)
        self.near_box = QVBoxLayout()
        self.near_box.setSpacing(6)
        q.addLayout(self.near_box)
        self.b_nomotor = IN.button("Quitar el motor", self.remove_motor, "inQuiet")
        q.addWidget(self.b_nomotor)
        self.l_motor = IN.text("")
        p.addWidget(self.l_motor)
        p.addWidget(IN.text("Las uniones y los topes son los de Forms. Solo es movimiento: no calcula fuerzas ni si aguanta."))
        p.addStretch(1)
        # choques
        p = self._page("clash")
        self.l_clash = IN.text("", "")
        p.addWidget(self.l_clash)
        self.clash_box = QVBoxLayout()
        self.clash_box.setSpacing(10)
        p.addLayout(self.clash_box)
        self.l_blind = IN.text("")
        p.addWidget(self.l_blind)
        p.addWidget(IN.text("Mira si las piezas del mecanismo se meten una en otra. No calcula fuerzas ni si aguantan."))
        p.addStretch(1)
        self._mech_pages()
        # luces
        p = self._page("lights")
        self.light_box = QVBoxLayout()
        self.light_box.setSpacing(6)
        p.addLayout(self.light_box)
        self.l_light = IN.section("")
        p.addWidget(self.l_light)
        p.addWidget(self._slider("ev", "Fuerza", -5, 5, 0, .1, lambda v: f"{v:+.1f} EV".replace(".", ","), lambda d, v: self._light(d, ev=v), "Fuerza de la luz"))
        p.addWidget(self._slider("kelvin", "Color", 2000, 10000, 5600, 100, "{:.0f} K".format, lambda d, v: self._light(d, kelvin=v), "Color de la luz"))
        self.l_when = IN.text("")
        p.addWidget(self.l_when)
        h = QHBoxLayout()
        self.b_lit = IN.button("Encender aquí", lambda: self.light_at(True), tip="Se enciende a la hora del cursor")
        self.b_dark = IN.button("Apagar aquí", lambda: self.light_at(False), tip="Se apaga a la hora del cursor")
        h.addWidget(self.b_lit)
        h.addWidget(self.b_dark)
        p.addLayout(h)
        self.b_same = IN.button("Siempre igual", lambda: self.act("La luz, siempre igual", A.remove, self.light), "inQuiet")
        p.addWidget(self.b_same)
        p.addWidget(IN.section("Ya preparadas"))
        self.recipes = QComboBox()
        self.recipes.setAccessibleName("Luces ya preparadas")
        self.recipes.addItem("Cambiar todas por…", "")
        for r in LT.recipes():
            self.recipes.addItem(r["name"], r["id"])
        self.recipes.activated.connect(lambda _i: self._recipe())
        p.addWidget(self.recipes)
        p.addStretch(1)
        # entorno
        p = self._page("env")
        self.envs = IN.Segments(ENVS.items(), "studio")
        self.envs.changed.connect(lambda k: self.act("Entorno", self._env, kind=k))
        p.addWidget(self.envs)
        p.addWidget(self._slider("strength", "Luz de alrededor", 0, 300, 100, 5, "{:.0f} %".format, lambda d, v: self._env(d, strength=v / 100), "Luz de alrededor"))
        p.addWidget(self._slider("turn", "Girar la luz de alrededor", 0, 355, 0, 5, "{:.0f}°".format, lambda d, v: self._env(d, rotation=v), "Girar el entorno"))
        self.c_floor = IN.check("Fondo infinito", False, self._backdrop, "Un suelo y una pared sin esquina, del tamaño de la escena")
        p.addWidget(self.c_floor)
        self.b_floor = IN.button("Color del fondo…", self._floor_color)
        p.addWidget(self.b_floor)
        p.addStretch(1)
        # la escena
        p = self._page("scene")
        self.scene_box = QVBoxLayout()
        self.scene_box.setSpacing(8)
        p.addLayout(self.scene_box)
        self.b_bring = IN.button("Traer…", self.bring_menu_at)
        p.addWidget(self.b_bring)
        p.addStretch(1)
        # exportar
        p = self._page("export")
        self.x_what = IN.Segments((("all", "Todo"), ("one", "Este plano")), "all")
        self.x_quality = IN.Segments(X.QUALITY.items(), "normal")
        for title, w in (("Qué", self.x_what), ("Calidad", self.x_quality)):
            p.addWidget(IN.section(title))
            w.changed.connect(lambda _k: self._fill())
            p.addWidget(w)
        self.l_export = IN.text("")
        p.addWidget(self.l_export)
        self.b_film = IN.button("Guardar el MP4…", self.export_film, "inMain")
        p.addWidget(self.b_film)
        self.b_still = IN.button("Solo la imagen de ahora…", self.export_still)
        p.addWidget(self.b_still)
        p.addStretch(1)
        # a VIDEO
        p = self._page("video")
        self.v_what = IN.Segments((("all", "Todos"), ("one", "Este plano")), "all")
        self.v_quality = IN.Segments(X.QUALITY.items(), "normal")
        for title, w in (("Qué planos", self.v_what), ("Calidad", self.v_quality)):
            p.addWidget(IN.section(title))
            w.changed.connect(lambda _k: self._fill())
            p.addWidget(w)
        self.l_video = IN.text("")
        p.addWidget(self.l_video)
        self.b_video = IN.button("Llevar a Video", lambda: self.to_video(), "inMain")
        p.addWidget(self.b_video)
        p.addWidget(IN.text("Quedan enlazados: si cambias un plano aquí, Video te avisa y tú decides."))
        p.addStretch(1)

    def _slider(self, key, name, lo, hi, start, step, fmt, fn, label) -> IN.Slider:
        """Un mando ligado al motor: mientras se arrastra se ve, y al soltar es un paso."""
        s = self.rows[key] = IN.Slider(name, lo, hi, start, step=step, fmt=fmt)

        def go(v, final):
            if self._filling:
                return
            if self.ed._base is None:
                self._sid, self._on = (self.shot() or {}).get("id", ""), next(iter(self.picked()), "")
            self._try(lambda: self.ed.preview(fn, v))
            if final:
                self.ed.settle(label)
        s.changed.connect(go)
        return s

    _sid = _on = ""
    _unit = "rpm"

    @staticmethod
    def _combo(name: str, fn) -> QComboBox:
        c = QComboBox()
        c.setAccessibleName(name)
        c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        c.activated.connect(lambda _i: fn(c.currentData()))
        return c

    def _eased(self, e, final: bool) -> None:
        if self.ed._base is None:
            self._sid = self.shot()["id"]
        self._try(lambda: self.ed.preview(O.set_ease, self._sid, e))
        if final:
            self.ed.settle("Curva de la cámara")

    def _anim_eased(self, e, final: bool) -> None:
        if self.ed._base is None:
            self._on = self.picked()[0]
        got = self.tl.point_of()
        self._try(lambda: self.ed.preview(A.set_ease, self._on, e, got[1]["id"] if got else ""))
        if final:
            self.ed.settle("Curva del movimiento")

    def _keys(self) -> None:
        self.put_keys(self)
        self._play_keys(self)
        for b in self.panel.findChildren(QAbstractButton):
            b.setFocusPolicy(Qt.TabFocus)

    def put_keys(self, w) -> None:
        self._put_keys(w, {"Delete": self.remove, "Backspace": self.remove, "Ctrl+D": self.duplicate, "Ctrl+I": self.from_disk, "N": self.add_shot, "K": self.add_key,
                           "C": lambda: self.set_through(not self.stage.through), "Ctrl+Z": self.undo, "Ctrl+Y": self.redo, "Ctrl+Shift+Z": self.redo, "Ctrl+E": self.export,
                           "Ctrl+S": self.save, "Ctrl++": lambda: self.tl.zoom(1.4), "Ctrl+-": lambda: self.tl.zoom(1 / 1.4), "Ctrl+0": self.see_all, "Esc": self._esc})

    def _play_keys(self, w) -> None:
        self._put_keys(w, {"Space": self._space, "Left": lambda: self.step(-1), "Right": lambda: self.step(1), "Home": lambda: self.player.seek(0),
                           "End": lambda: self.player.seek(self.player.last()), "F": self.full_screen})
        if w is not self:
            self._put_keys(w, {"Esc": lambda: self.full_screen(False)})

    def _space(self) -> None:
        b = QApplication.focusWidget()
        b.click() if self.full is None and isinstance(b, QAbstractButton) else self.player.toggle() if self.doc["shots"] else None

    def _esc(self) -> None:
        if self.tl.cancel_drag() or self.stage.cancel_drag():
            return
        if self.player.playing:
            self.player.stop()
        elif self.stage.tool != "select":
            self.stage.set_tool("select")
        elif self.open_page:
            self.show_page("")
        elif self.stage.through:
            self.set_through(False)
        else:
            self.stage.select()

    # ------------------------------------------------------------- lo que se ve
    def _ask(self) -> None:
        if self.full is not None:
            self.full.update()
        else:
            self.stage.show_shot() if self.stage.through and not self._steer else self.stage.update()

    def _at(self, t) -> None:
        self._pose()
        self._ask()
        self.tl.set_time(t, self.player.playing)
        self.l_time.setText(f"{clock(t)} / {clock(M.duration(self.doc))}")
        s = self.shot()
        if s is not None and s["id"] != self._seen and not self.player.playing:
            self._sync()
        elif not self.player.playing and self.open_page in ("camera", "anim", "lights"):
            self._fill()

    _seen = ""

    def _playing(self, on: bool) -> None:
        self.b_play.set_icon("pause" if on else "play")
        self._ask()
        if not on:
            if self._preview and self.full is None:
                self.set_through(self._was_through)
            self._preview = False
            self._sync()

    _preview = _was_through = False

    def preview(self) -> None:
        """Todo el rodaje, por la cámara; al acabar se vuelve a donde se estaba."""
        if self.player.playing:
            self.player.stop()
            return
        self._was_through = self.stage.through
        self.set_through(True)
        self._preview = True
        self.player.seek(0)
        self.player.toggle()

    def set_through(self, on: bool) -> None:
        if on != self.stage.through and (self.doc["shots"] or not on):
            self._steered()
            self.stage.look_through(on)
            self.resizeEvent()
            self._sync()

    def see_all(self) -> None:
        self.set_through(False)
        self.stage.wide = True
        try:
            self.stage.fit()
        finally:
            self.stage.wide = False
        self.stage._left = ""                          # pidió verlo todo: que no se vuelva a acercar solo
        self.tl.fit()

    def lay_picture(self, r: QRect) -> None:
        """El visor va a todo lo ancho hasta la línea de tiempo; `r` es lo que queda a la vista."""
        self.start.setGeometry(r)
        low = self.line.y() - 8 if self.line.isVisibleTo(self) and self.stage.through else self.height()      # el encuadre va centrado en su hueco
        self.stage.setGeometry(0, 0, self.width(), max(120, low))
        self.stage.set_free(QRect(r))
        self.stage.clear = (max(r.x(), self.width() - r.right()) + 4, max(r.y(), self.stage.height() - r.bottom()) + 4)
        self.stage.cube_off = (max(0, self.width() - r.right() - 8), max(0, r.y() - 8))
        self.stage.setVisible(self.has())
        self._shield()
        self._ask()

    def _shield(self) -> None:
        """El recuadro de la cámara se pinta dentro del visor: esto, que no se ve ni se toca, le dice a la mascota que ahí no se ponga."""
        r = self.stage.inset() if self.has() else None
        if r is not None:
            self.guard.setGeometry(r.toAlignedRect().translated(self.stage.pos()))
            self.guard.raise_()
        self.guard.setVisible(r is not None)

    def resizeEvent(self, _e=None):
        super().resizeEvent(_e)
        if self.mc is None:
            self.lay_picture(self.canvas())

    # ------------------------------------------------------------- todo cambio acaba aquí
    def _resolve(self) -> None:
        d = self.doc["scene"]
        if self._of is not d and (self._of is None or self._of != d):
            first = self.sc is None or not self.sc["nodes"]
            self.sc, self.notes = SD.resolve(d, self.blobs)
            self.serial += 1
            self._posed = None
            self.stage.set_scene(self.posed(), refit=first)
        elif self._of is not d:                        # iguales, pero son otros objetos: el visor cambia los suyos al arrastrar
            self.sc, self.notes = SD.resolve(d, self.blobs)
            self._posed = None
        self._of = d
        self._pose()

    def _changed(self, first: bool = False) -> None:
        self.stamp += 1
        self._resolve()
        self.tl.tidy()
        self.start.setVisible(not self.has())
        if self.ed._base is None:
            if not first:
                self.save_soon.start()
            if self.tl.fitted:
                self.tl.fit()
            self.look_soon.start()
        if self.player.t > self.player.last():
            self.player.seek(self.player.last())
        if self.stage.through and not self.doc["shots"]:
            self.stage.look_through(False)
        self._sync()
        if self.ed._base is None:
            self.resizeEvent()
        self._at(self.player.t)

    def _sync(self) -> None:
        if self.ed._base is not None:                  # mientras se arrastra, solo lo que cambia
            if self.open_page and not self._steer:
                self._fill()
            self._ask()
            self.tl.update()
            return
        s = self.shot()
        self._seen = s["id"] if s else ""
        self._path_serial()
        some, tool = self.has(), self.stage.tool
        if self.part == "mech" and not self.doc["mechs"]:
            self.set_part("cinema")
            return
        if self.mc is not None and self.mc.part != self.part:
            self.mc.set_part(self.part)
        away = [t for k, _w, ts in PARTS if k != self.part for t in ts]
        for k, b in self.bt.items():
            b.setVisible(k not in away)
        for k, b in self.picks.items():
            b.set_on(k == self.part)
        self._shield()
        self.pick.setVisible(self.mc is None and bool(self.doc["mechs"]))
        motors = [tr for tr in self.doc["tracks"] if tr["what"] == "motor"]
        self.bt["motor"].set_value(A.say_speed(self.doc, motors[0]) if len(motors) == 1 else str(len(motors) or ""))
        self._ask_clash()
        self.bt["clash"].set_value(str(len(self.clash["hits"])) if self.clash and self.clash["hits"] else "")
        self.bt["joints"].set_value(str(len(MT.joints(self.doc))) if self.doc["mechs"] else "")
        can = {**dict.fromkeys(MP.PANELS, bool(self.doc["mechs"])), "clash": bool(motors), "motor": bool(self.doc["mechs"] and self.doc["shots"]), "move": bool(self.picked()), "anim": self.doc["shots"] != [], "camera": s is not None, "shots": some, "preview": bool(self.doc["shots"]), "select": some, "lights": some, "env": some, "video": bool(self.doc["shots"])}
        for k, b in self.bt.items():
            b.setEnabled(can.get(k, True))
        self.bt["shots"].set_value(str(len(self.doc["shots"]) or ""))
        self.bt["anim"].set_value(str(sum(tr["what"] == "object" for tr in self.doc["tracks"]) or ""))
        self.bt["camera"].set_value(f"{self.now()['focal']:.0f} mm" if s else "")
        self.bt["lights"].set_value(str(len(self.doc["scene"]["lights"]) or ""))
        self.bt["format"].set_value(next((k for k, z in M.FORMATS.items() if z == self.shape()), f"{self.doc['w']} × {self.doc['h']}"))
        if self.open_page and not some or self.open_page == "camera" and s is None:
            self.show_page("")
            return
        for key, b in self.bt.items():
            b.set_on(key == self.open_page or key == "select" and tool == "select" or key == "move" and tool != "select")
        self.b_name.set_text(self.b_name.fontMetrics().elidedText(self.doc["name"], Qt.ElideRight, 260))
        self.b_undo.setEnabled(self.ed.history.can_undo())
        self.b_redo.setEnabled(self.ed.history.can_redo())
        self.b_export.setEnabled(bool(self.doc["shots"]) and self.job is None)
        for b in (self.b_back, self.b_play, self.b_next, self.b_full):
            b.setEnabled(bool(self.doc["shots"]))
        if self.open_page:
            self._fill()
        self._notices()
        self._ask()
        self.tl.update()
        if self.mc is not None:
            self.mc.soon.start()

    def _path_serial(self) -> None:
        """El recorrido se vuelve a calcular con cada cambio."""
        self.stage._path_of = None

    def _fill(self) -> None:
        self._filling = True
        try:
            getattr(self, "_fill_" + self.open_page)()
        finally:
            self._filling = False

    @staticmethod
    def _empty(lay) -> None:
        while lay.count():
            it = lay.takeAt(0)
            if it.widget() is not None:
                it.widget().hide()
                it.widget().deleteLater()
            elif it.layout() is not None:
                CinemaView._empty(it.layout())

    def _fill_shots(self) -> None:
        s = self.shot()
        key = [(x["id"], M.label(self.doc, x), x["dur"]) for x in self.doc["shots"]], s and s["id"]
        if key != self._shots_of:
            self._shots_of = key
            self._empty(self.shot_box)
            for x in self.doc["shots"]:
                b = IN.button(f"{M.label(self.doc, x)}   ·   {_secs(float(x['dur']))}".replace("&", "&&"), lambda i=x["id"]: self.go_shot(i))
                b.setCheckable(True)
                b.setChecked(s is not None and x["id"] == s["id"])
                b.setStyleSheet("text-align: left;")
                self.shot_box.addWidget(b)
        for b in (self.b_twice, self.b_drop):
            b.setEnabled(s is not None)

    _shots_of = _lights_of = _scene_of = None

    def _names(self, box: QComboBox, none: str, on: str) -> None:
        rows = [("", none)] + [(n["id"], n["name"]) for n in M.objects(self.doc)]
        if [(box.itemData(i), box.itemText(i)) for i in range(box.count())] != rows:
            box.clear()
            for i, name in rows:
                box.addItem(name, i)
        box.setCurrentIndex(max(0, box.findData(on)))

    @staticmethod
    def _show_row(lay, on: bool) -> None:
        for i in range(lay.count()):
            if lay.itemAt(i).widget() is not None:
                lay.itemAt(i).widget().setVisible(bool(on))

    def _fill_camera(self) -> None:
        s, now = self.shot(), self.now()
        self._title("camera")
        self.eye.set("in" if self.stage.through else "out")
        for k, c in self.cards.items():
            c.setChecked(k == s["move"])
        for k, w in self.ways.items():
            w.setVisible(k == s["move"])
            w.set("1" if self._way(s, k) > 0 else "-1")
        self._names(self.aim, "Nadie", s["aim"])
        self._show_row(self.r_aim, s["move"] == "follow" or bool(s["aim"]))
        self._names(self.focus, "Lo que mira", s["focus_on"])
        self._show_row(self.r_focus, now["fstop"] > 0)
        self.rows["focal"].set(now["focal"])
        self.rows["dur"].set(float(s["dur"]))
        self.rows["blur"].set(min(range(len(STOPS)), key=lambda i: abs(STOPS[i] - now["fstop"])))
        many = len(s["keys"]) > 1
        for w in (self.l_curve, self.curve, self.eases):
            w.setVisible(many)
        self.curve.set(s["ease"])
        name = s["ease"] if isinstance(s["ease"], str) else ""
        self.l_curve.setText("Curva · " + (MV.EASE_NAMES.get(name) or "A tu gusto"))
        self.eases.set(name) if name in self.eases.b else self.eases.none()
        k = self.tl.key_of() or next((q for q in s["keys"] if q["t"] == self.here()[1]), None)
        self.b_nokey.setVisible(many)
        self.b_nokey.setEnabled(k is not None)
        self.l_keys.setText(f"{len(s['keys'])} puntos. Lleva el cursor a otra hora, mira por la cámara y muévela: se pone otro solo." if many else
                            "Elige cómo se mueve, o pon puntos tú: la cámara irá de uno a otro.")

    def _fill_anim(self) -> None:
        on = self.picked()
        nid = on[0] if len(on) == 1 else ""
        self._title("anim")
        tr = A.track(self.doc, nid) if nid else None
        motor = tr is not None and tr["what"] == "motor"
        self.l_none.setText("Esta pieza la mueve un motor: está en Mechanics." if motor else "Toca algo en la escena. Otro toque en lo mismo coge solo esa parte.")
        self.l_none.setVisible(not nid or motor)
        self.anim_box.setVisible(bool(nid) and not motor)
        if not nid or motor:
            return
        got, point = A.amount(tr) if tr else None, self.tl.point_of()
        for k, c in self.anims.items():
            c.setChecked(tr is not None and tr["move"] == k)
        for k, w in self.a_ways.items():
            w.setVisible(got is not None and tr["move"] == k)
            w.set("-1" if got and got[0] < 0 else "1")
        self.rows["turns"].setVisible(got is not None and tr["move"] == "turn")
        self.rows["far"].setVisible(got is not None and tr["move"] in ("slide", "lift"))
        if got and tr["move"] == "turn":
            self.rows["turns"].set(got[1] / 360)
        elif got and tr["move"] != "show":
            if self.ed._base is None:
                most = A.usual(self.sc, nid, tr["move"]) * 5
                self.rows["far"].hi, self.rows["far"].step = max(most, got[1]), max(1.0, float(f"{most / 200:.1g}"))
            self.rows["far"].set(got[1])
        many = tr is not None and len(tr["keys"]) > 1
        for w in (self.l_acurve, self.acurve, self.aeases):
            w.setVisible(many)
        if many:
            k = point[1] if point and point[0] is tr and point[1] is not tr["keys"][-1] else tr["keys"][0]
            name = k["ease"] if isinstance(k["ease"], str) else ""
            self.acurve.set(k["ease"])
            self.l_acurve.setText("Curva · " + (MV.EASE_NAMES.get(name) or "A tu gusto"))
            self.aeases.set(name) if name in self.aeases.b else self.aeases.none()
        self.b_nopoint.setVisible(tr is not None)
        self.b_nopoint.setEnabled(tr is not None and self._point_here(tr) is not None)
        self.b_noanim.setVisible(tr is not None)
        self.l_points.setText("Elige cómo se mueve durante este plano, o pon un punto." if tr is None else
                              f"{len(tr['keys'])} puntos. Lleva el cursor a otra hora y colócalo: se pone otro solo." if many else
                              "Un punto. Lleva el cursor a otra hora y colócalo: se moverá de uno a otro.")

    def _fill_motor(self) -> None:
        able = ME.movable(self.doc)
        nid = next((n for n, _d in able if n in self.picked()), "")
        d, tr = next((d for n, d in able if n == nid), None), A.track(self.doc, nid) if nid else None
        box = self.motor_of
        if [box.itemData(i) for i in range(1, box.count())] != [n for n, _d in able]:
            box.clear()
            box.addItem("Elige una pieza…", "")
            for n, e in able:
                box.addItem(e["name"], n)
        box.setCurrentIndex(max(0, box.findData(nid)))
        on = tr is not None and tr["what"] == "motor"
        self.b_motor.setVisible(d is not None and not on)
        self.motor_box.setVisible(on)
        self.l_motor.setVisible(not on)
        self.l_motor.setText("Ninguna pieza puede girar ni correr: en Forms, déjale libre un giro o un movimiento." if not able else
                             "Elígela aquí o tócala en la escena." if d is None else "Gira durante este plano." if d["kind"] == "turn" else "Corre durante este plano.")
        if not on:
            return
        m, bar = A.motor(self.doc, tr), self.rows["speed"]
        self._unit = m["unit"]
        bar.setEnabled(m["speed"] is not None)
        if self.ed._base is None:
            bar.hi = max(240.0 if m["kind"] == "turn" else 200.0, m["speed"] or 0)
        bar.set(m["speed"] or 0)
        for k, w in (("1", "Izquierda"), ("-1", "Derecha")) if m["kind"] == "turn" else (("1", "Adelante"), ("-1", "Atrás")):
            self.m_way.b[k].setText(w)
        self.m_way.set(str(m["way"]))
        self.l_moves.setText("\n".join(self.moves_words(tr)))
        stop = A.stops(self.doc, tr) if self.ed._base is None else None
        if self.ed._base is None:
            self.l_stop.setVisible(stop is not None)
        if stop:
            self.l_stop.setText(f"Llega a su tope a {clock(stop[0])} y ahí se queda.")
        self._cards_of_clash(self.near_box, [h for h in (self.clash or {"hits": []})["hits"] if h["motor"] == tr["on"]][:1])

    # ------------------------------------------------------------- choques
    def _ask_clash(self) -> None:
        """Con un motor puesto y en Mechanics, se buscan solos; lo de antes deja de valer en cuanto cambia algo."""
        moving = any(tr["what"] == "motor" for tr in self.doc["tracks"])
        now = CL.key(self.doc, (self.doc["id"], self.serial)) if moving and self.sc is not None else None
        if now == self._clash_key:
            return
        self._clash_key, self.clash = now, None
        for s in self._clash_stop:
            s.append(True)
        if now is not None:
            self.clash_soon.start()

    def _find_clash(self) -> None:
        if self.gone or self._clash_key is None or self.clash is not None or self._clash_work is not None:
            return
        if self.part != "mech":                        # en Cinema no se gasta en ello: al volver a Mechanics
            self.clash_soon.start(1500)
            return
        doc, sc, key, stop = M.clone(self.doc), self.sc, self._clash_key, []
        self._clash_stop = [stop]
        w = self._clash_work = Work(lambda: CL.find(doc, sc, lambda: bool(stop)), self)
        w.finished.connect(lambda: self._clash_found(w, key))
        w.start()

    def _clash_found(self, w, key) -> None:
        self._clash_work = None
        w.deleteLater()
        if self.gone:
            return
        if key != self._clash_key:                     # ha cambiado mientras tanto: otra vez
            self.clash_soon.start()
            return
        self.clash = w.out or {"hits": [], "blind": [], "why": w.error}
        self._sync()

    def _fill_clash(self) -> None:
        got = self.clash
        hits = got["hits"] if got else []
        self.l_clash.setText("Buscando si algo se toca…" if got is None else got.get("why") or
                             ("Nada se toca en todo el rodaje." if not hits else "Un choque" if len(hits) == 1 else f"{len(hits)} choques"))
        self._cards_of_clash(self.clash_box, hits)
        blind = got["blind"] if got else []
        self.l_blind.setVisible(bool(blind))
        self.l_blind.setText("No se ha podido comparar, porque su forma no está cerrada: " + ", ".join(blind))

    def _cards_of_clash(self, lay, hits: list[dict]) -> None:
        if getattr(lay, "of", None) == [id(h) for h in hits]:
            return
        self._empty(lay)
        lay.of = [id(h) for h in hits]
        for h in hits:
            card = QFrame()
            card.setObjectName("clash")
            card.setStyleSheet(f"#clash {{ border: 1px solid {T.DANGER}; border-radius: 10px; background: {T.veil(T.DANGER, .15)}; }}")
            v = QVBoxLayout(card)
            v.setContentsMargins(12, 10, 12, 10)
            v.addWidget(IN.text(self.clash_words(h), ""))
            row = QHBoxLayout()
            row.addWidget(IN.button("Ver", lambda h=h: self.see_clash(h)))
            row.addWidget(IN.button("Parar ahí", lambda h=h: self.stop_at_clash(h), tip="El motor se para justo antes de tocar"))
            row.addStretch(1)
            v.addLayout(row)
            lay.addWidget(card)

    def clash_words(self, h: dict) -> str:
        d = ME.driver_of(self.doc, h["motor"])
        how = "" if d is None else f", con el motor a {abs(h['amount']):.0f}" + ("°" if d["kind"] == "turn" else " mm")
        return f"«{h['names'][0]}» toca «{h['names'][1]}» a {clock(h['t0'])}{how}."

    def see_clash(self, h: dict) -> None:
        self.player.stop()
        self.set_through(False)
        self.player.seek(h["t0"])

    def stop_at_clash(self, h: dict) -> None:
        self.player.stop()
        self.act("Parar el motor antes del choque", CL.stop_at, h)

    def clashes_now(self) -> list[dict]:
        return [h for h in (self.clash or {"hits": []})["hits"] if h["t0"] <= self.player.t < h["t1"]] if self.part == "mech" else []

    def moves_words(self, tr: dict) -> list[str]:
        """Cada pieza que va con ese motor, y a qué velocidad si se sabe."""
        _mid, cid, m = ME.find(self.doc, tr["on"])
        did, speed = ME.driver_of(self.doc, tr["on"])["id"], A.motor(self.doc, tr)
        ratio, out = m.ratios(did), []
        for k in sorted(ME.moved(m, did), key=lambda k: (k != cid, k not in ratio, k not in m.card["wheels"], m.names[k])):
            teeth = m.card["wheels"].get(k, {}).get("teeth")
            name = m.names[k] + (f" · {teeth} dientes" if teeth and "dientes" not in m.names[k] else "")
            if speed["speed"] and (k in ratio or k == cid):
                r = ratio.get(k, 1.0)
                name += f"  —  {speed['speed'] * abs(r):.3g} {speed['unit']}".replace(".", ",") + (" al revés" if r < 0 else "")
            out.append(name)
        return out

    def pick_motor(self, nid: str) -> None:
        if not self._filling:
            self.stage.select([nid] if nid else [])

    def _speed(self, d: dict, v: float) -> None:
        A.set_speed(d, self._on, v, A.motor(d, A.track(d, self._on))["way"])

    def _turn_round(self, d: dict) -> None:
        nid = self.picked()[0]
        m = A.motor(d, A.track(d, nid))
        if m["speed"] is None:
            raise M.CinemaError("Este motor está hecho a mano: cambia sus puntos.")
        A.set_speed(d, nid, m["speed"], -m["way"])

    def add_motor(self) -> None:
        nid = next(iter(self.picked()), "")
        if not nid or not self.doc["shots"]:
            self.say("Toca antes la pieza que hará girar el motor.")
            return
        self.player.stop()
        a = M.start(self.doc, self.shot()["id"])
        self.act("Poner un motor", A.set_motor, nid, a, a + self.shot()["dur"])

    def remove_motor(self) -> None:
        nid = next(iter(self.picked()), "")
        tr = A.track(self.doc, nid) if nid else None
        if tr is None or tr["what"] != "motor":
            self.say("Toca antes la pieza que lleva el motor.")
            return
        self.act("Quitar el motor", A.remove, nid)

    def _title(self, key: str) -> None:
        for w in (self.p_title, getattr(self.mc and self.mc.panel, "title", None)):
            if w is not None:
                w.setText(self.page_title(key))

    def _way(self, s: dict, move: str) -> int:
        """Hacia dónde va un movimiento preparado."""
        if move != s["move"] or len(s["keys"]) < 2:
            return 1
        a, b = (SH.camera(C.as_shot(self.doc, s, s["keys"][i])) for i in (0, -1))
        d = a.dist - b.dist if move == "in" else (b.target - a.target) @ a.axes()[0] if move == "side" else b.yaw - a.yaw
        return -1 if d < 0 else 1

    def _fill_lights(self) -> None:
        ls = self.doc["scene"]["lights"]
        if self.light not in {li["id"] for li in ls}:
            self.light = ls[0]["id"] if ls else ""
        key = [(li["id"], li["name"], li.get("on", True)) for li in ls], self.light
        if key != self._lights_of:
            self._lights_of = key
            self._empty(self.light_box)
            for li in ls:
                h = QHBoxLayout()
                on = IN.check("", li.get("on", True), lambda v, i=li["id"]: self.act("Encender" if v else "Apagar", self._light, i, on=bool(v)))
                on.setAccessibleName(f"Encender «{li['name']}»")
                b = IN.button(li["name"].replace("&", "&&"), lambda i=li["id"]: self.pick_light(i))
                b.setCheckable(True)
                b.setChecked(li["id"] == self.light)
                b.setStyleSheet("text-align: left;")
                h.addWidget(on)
                h.addWidget(b, 1)
                self.light_box.addLayout(h)
        li = next((x for x in ls if x["id"] == self.light), None)
        tr = A.track(self.doc, self.light)
        for w in (self.l_light, self.rows["ev"], self.rows["kelvin"], self.l_when, self.b_lit, self.b_dark):
            w.setVisible(li is not None)
        self.b_same.setVisible(tr is not None)
        self.l_when.setText("Igual durante todo el rodaje." if tr is None else {"on": "Se enciende a ", "off": "Se apaga a "}[tr["move"]] + clock(tr["keys"][0]["t"]) + "."
                            if tr["move"] != "hand" else f"Cambia {len(tr['keys'])} veces.")
        if li:
            self.l_light.setText(li["name"])
            self.rows["ev"].set(li["ev"])
            self.rows["kelvin"].set(li.get("kelvin") or LT.DAYLIGHT)

    def _fill_env(self) -> None:
        d = self.doc["scene"]
        env, back = d["env"], LT.backdrop(d)
        self.envs.set(env["kind"]) if env["kind"] in self.envs.b else self.envs.none()
        self.rows["strength"].set(env["strength"] * 100)
        self.rows["turn"].set(env["rotation"])
        self.c_floor.setChecked(back is not None)

    def _fill_scene(self) -> None:
        rows = [(i, m["name"], (m.get("source") or {}).get("kind", "file"), self.links.get(i, "ok")) for i, m in self.doc["scene"]["models"].items()]
        if rows == self._scene_of:
            return
        self._scene_of = rows
        self._empty(self.scene_box)
        for mid, name, kind, state in rows:
            where = BR.WHERE.get(kind, "un archivo")
            f, lay = IN.card()
            lay.addWidget(IN.text(name, "inStrong"))
            lay.addWidget(IN.text({"ok": f"De {where} · al día", "modified": f"Ha cambiado en {where}", "missing": f"Ya no está en {where}", "copied": f"De {where} · suelto"}[state]
                                  if kind != "file" else "De un archivo"))
            h = QHBoxLayout()
            if state == "modified":
                h.addWidget(IN.button("Actualizar", lambda m=mid: self.update_links([m]), "inMain"))
            if kind in BR.OPENS and state in ("ok", "modified"):
                h.addWidget(IN.button("Abrirlo", lambda m=mid: self.open_source(m), tip=f"En {where}; al volver, te dice si ha cambiado"))
            h.addWidget(IN.button("Quitar", lambda m=mid: self.act("Quitar de la escena", BR.remove, [self.doc["scene"]["models"][m]["root"]]), "inQuiet"))
            h.addStretch(1)
            lay.addLayout(h)
            self.scene_box.addWidget(f)
        if not rows:
            self.scene_box.addWidget(IN.text("Aún no hay nada."))

    def _fill_export(self) -> None:
        s = self.shot()
        self.x_what.setVisible(len(self.doc["shots"]) > 1)
        sid = s["id"] if self.x_what.value() == "one" and s else ""
        dur = float(M.find(self.doc, sid)["dur"] if sid else M.duration(self.doc))
        left = X.left(self.cfg, self.x_quality.value(), self.doc, sid)
        much = _wait(left)
        w, h = X.MO.video_size(self.shape())
        self.l_export.setText(f"{_secs(dur)} · {w} × {h} · tardará unos {much} en este equipo. Puedes seguir trabajando.")
        self.b_film.setEnabled(self.job is None)
        self.b_still.setEnabled(self.job is None)

    def _fill_video(self) -> None:
        s, many = self.shot(), len(self.doc["shots"]) > 1
        self.v_what.setVisible(many)
        q = self.v_quality.value()
        cards = self._cards([s["id"]] if self.v_what.value() == "one" and s else None, q)
        todo = [c for c in cards if not TV.made(c)]
        n, w = len(cards), sum(X.left(self.cfg, q, self.doc, c["shot"]) for c in todo)
        name = "Un plano" if n == 1 else f"{n} planos"
        self.l_video.setText(f"{name} · ya {'está hecho' if n == 1 else 'están hechos'}." if not todo else
                             f"{name}{'' if len(todo) == n else f', {n - len(todo)} ya hechos'} · hacer lo que falta tardará unos {_wait(w)}. Puedes seguir trabajando.")
        self.b_video.setText("Llevar a Video" if not todo else "Hacer los planos" if len(todo) > 1 else "Hacer el plano")
        self.b_video.setEnabled(self.job is None and bool(cards))

    # ------------------------------------------------------------- tareas
    def set_part(self, part: str) -> None:
        """Cinema o Mechanics: cambia la barra, y la línea de tiempo enseña lo que sigue a cada motor. Sin mecanismo no hay Mechanics."""
        if part == "mech" and not self.doc["mechs"]:
            part = "cinema"
        if self.mc is not None and self.mc.part != part:
            self.part = part
            self.mc.set_part(part)
        self.part = part
        if self.open_page and any(self.open_page in ts for k, _w, ts in PARTS if k != part):
            self.show_page("")
        self._sync()
        self.resizeEvent()

    def menu_of(self, key: str):
        return {"format": self.fill_format, "move": self.fill_place}.get(key)

    def show_page(self, key: str) -> None:
        part = next((k for k, _w, ts in PARTS if key in ts), self.part)
        if part != self.part:
            self.set_part(part)
        self.open_page = key
        self.panel.setVisible(bool(key) and self.mc is None)
        if key:
            self.p_title.setText(self.page_title(key))
            self.stack.setCurrentWidget(self.page[key])
        if self.mc is not None:
            self.mc.follow()
        self._sync()
        self.resizeEvent()

    def page_title(self, key: str) -> str:
        if key == "anim" and len(self.picked()) == 1:
            n = SC.node(self.doc["scene"], self.picked()[0])
            return n["name"] if n else PANELS[key]
        s = self.shot() if key == "camera" else None
        return f"Plano {self.doc['shots'].index(s) + 1}" if s else PANELS[key]

    def press(self, key: str) -> None:
        if not self.bt[key].isEnabled():
            return
        fill = self.menu_of(key)
        if fill:
            m = QMenu(self)
            fill(m)
            m.exec(self.bt[key].mapToGlobal(QPoint(0, -m.sizeHint().height() - 8)))
        elif key == "select":
            self.stage.set_tool("select")
            self._sync()
        elif key == "preview":
            self.preview()
        else:
            self.show_page("" if self.open_page == key else key)

    def fill_format(self, m: QMenu) -> None:
        for k, name in FMT.items():
            w, h = M.FORMATS[k]
            a = m.addAction(f"{name} · {k} · {w} × {h}", lambda w=w, h=h: self.act("Medida", O.set_format, w, h))
            a.setCheckable(True)
            a.setChecked((w, h) == self.shape())

    def fill_place(self, m: QMenu) -> None:
        for k, name in (("move", "Mover"), ("rotate", "Girar"), ("scale", "Cambiar de tamaño")):
            a = m.addAction(name, lambda k=k: self.place_tool(k))
            a.setCheckable(True)
            a.setChecked(self.stage.tool == k)
        m.addSeparator()
        m.addAction("Apoyar en el suelo", self.to_floor)

    def place_tool(self, tool: str) -> None:
        self.player.stop()
        self.stage.set_tool(tool)
        self._sync()

    def _placed(self, got: dict) -> None:
        after, t = got["after"], self.player.t
        self.act(got["label"], lambda d: [A.set_pose(d, self.sc, i, t, m) for i, m in after.items()] and None)
        self._posed = None                             # si no ha valido, vuelve a su sitio
        self._pose()

    def to_floor(self) -> None:
        def go(d):
            for i in ids:
                b = C.box(now, i, wm)
                if b is not None:
                    down = np.eye(4)
                    down[1, 3] = -float(b[0][1])
                    up = np.asarray(wm.get(SC.node(now, i).get("parent"), np.eye(4)), float)
                    A.set_pose(d, self.sc, i, t, np.linalg.inv(up) @ down @ wm[i])
        ids, t, now = self.picked(), self.player.t, self.posed()
        wm = SC.world_matrices(now)
        self.act("Apoyar en el suelo", go)

    # ------------------------------------------------------------- planos y cámara
    def add_shot(self) -> None:
        if not self.has():
            return self.say("Trae antes algo que rodar.")
        s = self.shot()
        new = self.act("Plano nuevo", lambda d: O.add_shot(d, self.sc, self.stage.view_now(), s["id"] if s else "", focal=self.now()["focal"] if s else 50.0))
        if new:
            self.go_shot(new["id"])

    def duplicate(self) -> None:
        s = self.shot()
        if s:
            new = self.act("Duplicar el plano", O.duplicate_shot, s["id"])
            self.go_shot(new["id"])

    def remove_shot(self) -> None:
        s = self.shot()
        if s:
            self.act("Quitar el plano", O.remove_shot, s["id"])

    def remove(self) -> None:
        """Lo elegido: un punto de la cámara o un objeto."""
        if self.tl.key_of() is not None:
            self.remove_key()
        elif self.tl.point_of() is not None:
            self.remove_point()
        elif self.picked():
            self.act("Quitar de la escena", BR.remove, self.picked())

    def go_shot(self, sid: str) -> None:
        self.player.stop()
        self.tl.choose([])
        self.player.seek(M.start(self.doc, sid))
        self._sync()

    def rename_shot(self, sid: str) -> None:
        s = M.find(self.doc, sid)
        name, ok = QInputDialog.getText(self, "Nombre del plano", "Nombre:", text=s["name"])
        if ok:
            self.act("Nombre del plano", O.rename_shot, sid, name)

    def set_move(self, move: str, way: int = 1) -> None:
        if self._filling:
            return
        s = self.shot()
        target = ""
        if move == "follow":
            target = s["aim"] or next(iter(self.picked()), "") or next((n["id"] for n in M.objects(self.doc)), "")
        self.act(f"Cámara: {M.MOVES[move]}", O.set_move, s["id"], move, target, way)

    def go_key(self, kid: str) -> None:
        s = self.shot()
        k = next(k for k in s["keys"] if k["id"] == kid)
        self.player.stop()
        self.player.seek(M.start(self.doc, s["id"]) + k["t"])
        self.tl.choose_key(s["id"], kid)

    def add_key(self) -> None:
        got = self.here()
        if got is None:
            return
        self.player.stop()
        s, t = got
        # desde fuera, donde ya pasa la cámara; por la cámara, tal como está
        k = self.act("Punto de cámara", lambda d: O.add_key(d, s["id"], t, self.stage.shot_view() if self.stage.through else None, self.sc))
        if k:
            self.tl.choose_key(s["id"], k["id"])

    def remove_key(self) -> None:
        got = self.here()
        if got is None:
            return
        s, t = got
        k = self.tl.key_of() or next((q for q in s["keys"] if q["t"] == t), None)
        if k:
            self.act("Quitar un punto de cámara", O.remove_key, self.tl.key[0] if self.tl.key_of() else s["id"], k["id"])

    def _camera(self, _pane: int) -> None:
        """Se ha movido la vista. Por la cámara, se mueve el plano."""
        if not self.stage.through:
            return
        if self.player.playing:
            self.player.stop()
        got = self.here()
        if got is None:
            return
        self._steer = True
        s, t = got
        view = self.stage.shot_view()
        self._try(lambda: self.ed.preview(O.set_view, s["id"], t, view, self.sc))
        self.steady.start()

    def _steered(self) -> None:
        """Se ha dejado de mover: es un paso."""
        self.steady.stop()
        if self._steer and self.stage._press is None:
            self._steer = False
            self.ed.settle("Mover la cámara")

    def shot_menu(self, at) -> None:
        m = QMenu(self)
        self.fill_shot(m)
        m.exec(at)

    def fill_shot(self, m: QMenu) -> None:
        s = self.shot()
        if s is None:
            return
        if self.tl.key_of() is not None:
            m.addAction("Quitar este punto", self.remove_key).setEnabled(len(s["keys"]) > 1)
            m.addSeparator()
        m.addAction("Mirar por la cámara" if not self.stage.through else "Mirar desde fuera", lambda: self.set_through(not self.stage.through))
        m.addAction("Poner un punto de cámara aquí", self.add_key)
        m.addSeparator()
        m.addAction("Cambiar el nombre…", lambda: self.rename_shot(s["id"]))
        m.addAction("Duplicar", self.duplicate)
        m.addAction("Quitar el plano", self.remove_shot)

    # ------------------------------------------------------------- lo que se mueve
    def is_picked(self, tr: dict) -> bool:
        return tr["on"] == self.light and self.open_page == "lights" if tr["what"] == "light" else tr["on"] in self.picked()

    def pick_track(self, tr: dict) -> None:
        if tr["what"] == "light":
            self.light = tr["on"]
            self.show_page("lights")
        else:
            self.stage.select([tr["on"]])
            if self.open_page and tr["what"] != "behind":
                self.show_page("motor" if tr["what"] == "motor" else "anim")

    def _one(self) -> str:
        """El objeto elegido; sin ninguno, lo dice."""
        on = self.picked()
        if len(on) != 1:
            self.say("Toca antes lo que quieres mover.")
            return ""
        return on[0]

    def set_anim(self, move: str, way: int = 1) -> None:
        """Durante el plano del cursor; si ya se movía, en sus mismas horas."""
        nid = "" if self._filling or not self.doc["shots"] else self._one()
        if not nid:
            return
        self.player.stop()
        tr, s = A.track(self.doc, nid), self.shot()
        a = M.start(self.doc, s["id"])
        a, b = (tr["keys"][0]["t"], tr["keys"][-1]["t"]) if tr and len(tr["keys"]) > 1 else (a, a + s["dur"])
        got = A.amount(tr) if tr and tr["move"] == move and move != "show" else None
        self.act(f"{SC.node(self.doc['scene'], nid)['name']}: {A.MOVES[move]}", A.set_move, self.sc, nid, move, a, b, way, got[1] if got else None)

    def _point_here(self, tr: dict) -> dict | None:
        got = self.tl.point_of()
        return got[1] if got and got[0]["id"] == tr["id"] else next((k for k in tr["keys"] if k["t"] == self.player.t), None)

    def add_point(self) -> None:
        nid = self.light if self.open_page == "lights" else self._one()
        if nid and self.doc["shots"]:
            self.player.stop()
            k = self.act("Punto", A.add_key, self.sc, nid, self.player.t)
            if k:
                self.tl.choose_key(A.track(self.doc, nid)["id"], k["id"])

    def remove_point(self) -> None:
        got = self.tl.point_of()
        tr = got[0] if got else A.track(self.doc, next(iter(self.picked()), ""))
        k = self._point_here(tr) if tr else None
        if k:
            self.act("Quitar un punto", A.remove_key, tr["id"], k["id"])

    def remove_anim(self) -> None:
        nid = self._one()
        if nid:
            self.act("Quitar el movimiento", A.remove, nid)

    def light_at(self, yes: bool) -> None:
        if not any(li["id"] == self.light for li in self.doc["scene"]["lights"]):
            self.light = next((li["id"] for li in self.doc["scene"]["lights"]), "")
        if self.light:
            self.act("Encender la luz" if yes else "Apagar la luz", A.switch, self.light, self.player.t, yes)

    def track_menu(self, at) -> None:
        m, got = QMenu(self), self.tl.point_of()
        tr = got[0] if got else None
        if got:
            m.addAction("Quitar este punto", self.remove_point)
        on = tr["on"] if tr else self.light if self.open_page == "lights" and not self.picked() else next(iter(self.picked()), self.light)
        m.addAction("Quitar todo el movimiento", lambda: self.act("Quitar el movimiento", A.remove, on))
        m.exec(at)

    # ------------------------------------------------------------- luces y entorno
    def pick_light(self, i: str) -> None:
        self.light = i
        self._sync()

    def _light(self, doc, i: str = "", **kw) -> None:
        li = next(x for x in doc["scene"]["lights"] if x["id"] == (i or self.light))
        if "kelvin" in kw:
            LT.set_kelvin(li, kw.pop("kelvin"))
        li.update(kw)
        if li.get("model"):
            li["own"] = True                           # al actualizar la escena de Render, esta se queda como aquí

    def _recipe(self) -> None:
        rid = self.recipes.currentData()
        self.recipes.setCurrentIndex(0)
        if rid:
            self.act("Luces ya preparadas", BR.set_lights, self.sc, self.blobs, rid)

    @staticmethod
    def _env(doc, **kw) -> None:
        d = doc["scene"]
        d["env"] = SC.environment({**d["env"], **kw})

    def _backdrop(self, on: bool) -> None:
        if not self._filling:
            self.act("Fondo infinito", lambda d: BR.set_floor(d["scene"], self.sc, self.blobs) if on else LT.remove_backdrop(d["scene"]))

    def _floor_color(self) -> None:
        c = QColorDialog.getColor(QColor("#E8E8E6"), self, "Color del fondo")
        if c.isValid():
            def go(d):
                if LT.backdrop(d["scene"]) is not None:
                    BR.set_floor(d["scene"], self.sc, self.blobs, c.name())
                else:
                    self._env(d, bg=c.name())
            self.act("Color del fondo", go)

    # ------------------------------------------------------------- traer
    def fill_bring(self, m: QMenu) -> None:
        for k, name in BRING.items():
            m.addAction(name + "…", lambda k=k: self.bring(k))
        m.addAction("Un archivo…", self.from_disk)

    def bring_menu_at(self) -> None:
        m = QMenu(self)
        self.fill_bring(m)
        m.exec(self.cursor().pos())

    def _choose(self, title: str, items: list[str]) -> int:
        got, ok = QInputDialog.getItem(self, "Cinematics", title, items, 0, False)
        return items.index(got) if ok else -1

    def bring(self, kind: str) -> None:
        rows, where = BR.rows(self.cfg, kind), BR.WHERE[kind]
        if not rows:
            self.say(f"Aún no hay nada en {where} que traer.")
            return
        names, seen = [], {}
        for r in rows:                                 # dos con el mismo nombre se distinguen
            n = r["name"] if r.get("project_name") in ("", None, r["name"], "RENDER") else f"{r['name']}  ·  {r['project_name']}"
            seen[n] = seen.get(n, 0) + 1
            names.append(n if seen[n] == 1 else f"{n} ({seen[n]})")
        i = self._choose(f"¿Qué traes de {where}?", names)
        if i >= 0:
            self.bring_row(rows[i])

    def bring_row(self, row: dict) -> None:
        cfg = self.cfg
        self._job(lambda: BR.read(cfg, row), lambda got: self._arrive(f"Traer «{got['name']}»", BR.add, got), f"Trayendo «{row['name']}»…")

    def _arrive(self, label: str, fn, *a) -> None:
        got = self.act(label, lambda d: fn(d, self.blobs, *a))
        if got:
            self.stage.fit()
            if got[1]:
                self.say(got[1][0] if len(got[1]) == 1 else f"{got[1][0]} Y {len(got[1]) - 1} avisos más.")
            self.renamed.emit()

    def from_disk(self) -> None:
        for p in QFileDialog.getOpenFileNames(self, "Traer un archivo 3D", "", FILES)[0]:
            self.add_file(p)

    def add_file(self, path: str, units: str | None = None) -> None:
        name = os.path.basename(path)
        try:
            info = MI.probe(path)
        except (ValueError, OSError) as e:
            self.say(f"⚠  «{name}»: {e}")
            return
        if info["ask_units"] and units is None:
            us = sorted(MI.UNITS, key=lambda u: u != info["suggest"])
            i = self._choose("Este archivo no dice en qué unidades está. ¿Cuánto mide?", [
                f"{u}  →  {' × '.join(f'{x:.4g}'.replace('.', ',') for x in MI.size_mm(info, u))} mm" + ("  (lo más probable)" if u == info["suggest"] else "") for u in us])
            if i < 0:
                return
            units = us[i]
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self._arrive(f"Traer «{name}»", BR.add_file, path, units)
        except (ValueError, OSError) as e:
            self.say(f"⚠  «{name}»: {e}")
        finally:
            QApplication.restoreOverrideCursor()

    def _job(self, fn, then, told: str = "") -> None:
        """Hace `fn` en un hilo, uno detrás de otro; `then(lo que da)` en la ventana, si sigue abierto lo mismo."""
        self.jobs.append((fn, then, told, self.doc["id"]))
        self._next_job()

    def _next_job(self) -> None:
        if self.work is not None or not self.jobs or self.gone:
            return
        fn, then, told, of = self.jobs.pop(0)

        def safe():
            try:
                return fn()
            except LookupError as e:                   # el original ya no está: se dice tal cual
                raise M.CinemaError(str(e)) from e
        self.work = Work(safe, self)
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
            self.say(w.error) if w.error else then(w.out)
        self._notices()
        self._next_job()

    # ------------------------------------------------------------- enlazado
    def look(self) -> None:
        """Mira si los originales han cambiado (en un hilo)."""
        if self.doc["scene"]["models"] and not any(j[2] == "" for j in self.jobs):
            cfg, doc = self.cfg, self.doc
            self._job(lambda: {m: BR.state(cfg, doc, m) for m in list(doc["scene"]["models"])}, self._looked)

    def _looked(self, now: dict) -> None:
        if now != self.links:
            self.later &= {m for m, s in now.items() if s == "modified"}
            self.links = now
            self._sync()

    def _old(self) -> list[str]:
        return [m for m, s in self.links.items() if s == "modified" and m in self.doc["scene"]["models"] and m not in self.later]

    def update_links(self, mids: list) -> None:
        for mid in mids:
            cfg, src, name = self.cfg, dict(BR.source(self.doc, mid)), self.doc["scene"]["models"][mid]["name"]

            def then(got, mid=mid, name=name):
                notes = self.act(f"Actualizar «{name}»", lambda d: BR.update(d, self.blobs, mid, got))
                self.links[mid] = "ok"
                if notes:
                    self.say(notes[0])
                self._sync()
            self._job(lambda src=src: BR.read(cfg, src), then, f"Actualizando «{name}»…")

    def _not_now(self, mids) -> None:
        self.later |= set(mids)
        self._notices()

    def open_source(self, mid: str) -> None:
        s, shell = BR.source(self.doc, mid), self._shell()
        if shell is None:
            return self.say(f"Ábrelo en {BR.WHERE[s['kind']]}.")
        self.save()
        shell.open_in(BR.OPENS[s["kind"]], s["path"], "cinematics", True)

    def _shell(self):
        w = self.window()
        return w if hasattr(w, "open_in") else None

    def _back(self, state) -> None:
        if state == Qt.ApplicationActive and self.isVisible() and not self.gone:
            self.look()

    def showEvent(self, e):
        super().showEvent(e)
        self.look()
        self.look_soon.start()

    def _notices(self) -> None:
        if self.job is not None:
            self._show_notice(*self.job_notice())
        elif self.work is not None and self.work.told:
            self._show_notice(self.work.told, "Esconder", lambda: self.notice.hide())
        elif self._said:
            self._show_notice(*self._said)
        elif (old := self._old()):
            name = self.doc["scene"]["models"][old[0]]["name"]
            self._show_notice(f"«{name}» ha cambiado en {BR.WHERE[BR.source(self.doc, old[0])['kind']]}." if len(old) == 1 else f"{len(old)} originales han cambiado.", "Actualizar",
                              lambda: self.update_links(old), later=lambda: self._not_now(old))
        elif self.notes:
            self._show_notice("⚠  " + self.notes[0])
        elif self._half:
            h = self._half[0]
            self._show_notice(f"«{h['name']}» se quedó a medias.", "Seguir", lambda: self._go_on(h["id"]), later=lambda: self._leave(h["id"]))
        else:
            self._show_notice("")

    # ------------------------------------------------------------- las imágenes de la línea de tiempo
    def _thumb_key(self, s: dict):
        t = M.start(self.doc, s["id"])
        return self.serial, s["look"], s["aim"], s["focus_on"], s["keys"][0], self.shape(), [(tr["on"], A.value(tr, t)) for tr in self.doc["tracks"]]

    def thumb_of(self, s: dict) -> QPixmap | None:
        return (self.thumbs.get(s["id"]) or (None, None))[1]

    def _thumb(self, s: dict, w: float) -> QPixmap | None:
        now = self.posed(M.start(self.doc, s["id"]))
        return self.stage.thumb(C.look(self.doc, s, 0, now), w, THUMB_H, now)

    def _next_thumb(self) -> None:
        """Una cada vez, para no parar la ventana."""
        if self.gone or not self.isVisible() or not self.stage.r.ok or self.ed._base is not None or self.player.playing:
            return
        self.thumbs = {s["id"]: self.thumbs[s["id"]] for s in self.doc["shots"] if s["id"] in self.thumbs}
        for s in self.doc["shots"]:
            key = self._thumb_key(s)
            if (self.thumbs.get(s["id"]) or (None,))[0] != key:
                w, h = self.shape()
                self.thumbs[s["id"]] = key, self._thumb(s, min(110, THUMB_H * w / h))
                self.tl.update()
                self.look_soon.start(30)
                return

    # ------------------------------------------------------------- lo abierto y los demás
    def fill_name(self, m: QMenu) -> None:
        self.fill_bring(m.addMenu("Traer"))
        m.addAction("Lo que hay en la escena", lambda: self.show_page("scene")).setEnabled(self.has())
        if self.doc["shots"]:
            self.fill_shot(m.addMenu("Este plano"))
        m.addSeparator()
        m.addAction("Cambiar el nombre…", self.rename)
        m.addAction("Rodaje nuevo", self.new_doc)
        old = [r for r in STORE.list_projects(self.cfg) if r["id"] != self.doc["id"]][:12]
        if old:
            m.addSeparator()
            for r in old:
                m.addAction(r["name"].replace("&", "&&"), lambda r=r: self.open_project(r["id"]))

    def _use(self, doc: dict) -> None:
        self.player.stop()
        self.steady.stop()
        self._steer = False
        self.ed = O.Editor(doc)
        self.ed.on_change.append(self._changed)

    def open_doc(self, doc: dict) -> None:
        self._use(doc)
        self.blobs = STORE.blobs(self.cfg, self.doc["id"])
        self.stage.look_through(False)
        self.stage._back = None
        self.stage.select()
        self.sc, self._of, self.links, self.later, self.thumbs, self.light = None, None, {}, set(), {}, ""
        self._shots_of = self._lights_of = self._scene_of = self._said = None
        self.player.t, self.tl.key, self.tl.fitted = F(0), None, True
        self.show_page("")
        self._changed(first=True)
        self.stage.fit()
        self.look()
        self.renamed.emit()

    def put_back(self, doc: dict) -> None:
        """El mismo rodaje en otro momento de su historial: Ctrl+Z empieza de nuevo desde ahí."""
        saved, name = self.ed.history.saved, self.doc["name"]
        self._use(doc)
        self.ed.history.saved = saved
        self._changed()
        if name != self.doc["name"]:
            self.renamed.emit()

    def open_path(self, path: str) -> bool:
        """Un rodaje de aquí o de fuera (entra como otro: nunca pisa); un modelo o una pieza, al que está abierto."""
        ext = os.path.splitext(path)[1].lower()
        if ext != M.EXT:
            return self.add_path(path)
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
            errores.report(e, accion="cinematics.abrir")
            self.say(f"No se ha podido abrir «{os.path.basename(path)}»: el archivo no se puede leer.")
            return False

    def add_path(self, path: str) -> bool:
        """Un archivo cualquiera: si es de otro módulo, enlazado; si es un modelo, copiado."""
        full = os.path.normcase(os.path.abspath(path))
        kind = {".pfscene": "scene", ".pfpart": "part", ".pfasm": "part", ".pfform": "part", ".pfsculpt": "figure", ".pffashion": "garment", ".pfsignage": "vehicle"}.get(
            os.path.splitext(path)[1].lower())
        if kind:
            row = next((r for r in BR.rows(self.cfg, kind) if os.path.normcase(os.path.abspath(r["path"])) == full), None)
            if row is None:
                self.say(f"«{os.path.basename(path)}» no se puede traer: ábrelo y guárdalo antes en {BR.WHERE[kind]}.")
                return False
            self.bring_row(row)
        else:
            self.add_file(path)
        return True

    # ------------------------------------------------------------- exportar
    @property
    def films(self) -> X.FilmQueue:
        if self._film_queue is None:
            self._film_queue = X.FilmQueue(self.cfg)
        return self._film_queue

    @property
    def _half(self) -> list[dict]:
        """Lo que se quedó a medias la otra vez; se mira una sola vez."""
        if self._pending is None:
            folder = os.path.join(self.cfg, "cinematics", "cola")
            self._pending = self.films.pending() if os.path.isdir(folder) else []
        return self._pending

    _pending = None

    # ------------------------------------------------------------- a VIDEO (`cinematics.to_video`)
    def _cards(self, sids: list[str] | None, quality: str) -> list[dict]:
        return [TV.card(self.cfg, self.doc, s["id"], quality) for s in self.doc["shots"] if sids is None or s["id"] in sids]

    def to_video(self, sids: list[str] | None = None, quality: str = "") -> None:
        """Hace los planos que falten y los lleva, en orden y enlazados. Los que ya están hechos no se repiten."""
        import video_shell as VS
        if not VS.has("video") or self.job is not None:
            return
        s = self.shot()
        if sids is None and self.v_what.value() == "one" and len(self.doc["shots"]) > 1 and s:
            sids = [s["id"]]
        self.player.stop()
        if not self.save():
            return
        cards = self._cards(sids, quality or self.v_quality.value())
        if not cards:
            self.say("Ese plano ya no está en el rodaje." if sids else "Aún no hay planos que llevar.")
        elif all(map(TV.made, cards)):
            self.put_in_video(cards)
        else:
            self.run_job(X.Export(self.films, self.doc, cards=cards))

    def _export_step(self) -> None:
        e = self.job
        super()._export_step()
        cards = e.cards if self.job is None and e.state == "done" else []
        if cards:                                      # no te saca de donde estés
            self.say("✓  El plano está listo." if len(cards) == 1 else f"✓  {len(cards)} planos listos.", "Ponerlo en Video" if len(cards) == 1 else "Ponerlos en Video",
                     lambda: self.put_in_video(cards))

    def put_in_video(self, cards: list[dict]) -> None:
        import shell_open as SO
        shell = next((w for w in (self.window(), *QApplication.topLevelWidgets()) if hasattr(w, "open_in") and hasattr(w, "made")), None)
        if shell is None:
            self.say("Para eso hay que abrir Cinematics dentro de PhootFlow.")
            return
        self._said = None
        self._sync()
        trip = SO.trip(shell)
        if SO.go_back(shell) if trip and trip["desde"] == "video" and trip["destino"] == "cinematics" else shell.switch("video"):
            shell.view("video").put_shots(cards)

    def _go_on(self, jid: str) -> None:
        self._pending = [h for h in self._half if h["id"] != jid]
        self.run_job(X.Export(self.films, resume=jid))

    def _leave(self, jid: str) -> None:
        self._pending = [h for h in self._half if h["id"] != jid]
        self.films.discard(jid)
        self._notices()

    def export(self) -> None:
        if not self.doc["shots"]:
            self.say("Aún no hay nada que exportar: trae algo que rodar.")
        else:
            self.show_page("export")

    def _where(self, name: str, title: str, ext: str) -> str:
        import export_visible as EV
        import free_export_ui as FEU
        from PySide6.QtCore import QStandardPaths
        if not FEU.ask(self, "cinematics"):
            return ""
        folder = QStandardPaths.writableLocation(QStandardPaths.MoviesLocation if ext == "mp4" else QStandardPaths.PicturesLocation)
        return QFileDialog.getSaveFileName(self, title, os.path.join(folder, f"{EV.safe_name(name)}.{ext}"), f"*.{ext}", options=QFileDialog.DontConfirmOverwrite)[0]

    def export_film(self) -> None:
        s = self.shot()
        one = self.x_what.value() == "one" and len(self.doc["shots"]) > 1
        p = self._where(f"{self.doc['name']} · {M.label(self.doc, s)}" if one else self.doc["name"], "Guardar el vídeo", "mp4")
        if p:
            self.export_to(p, self.x_quality.value(), s["id"] if one else "")

    def export_still(self) -> None:
        p = self._where(f"{self.doc['name']} · {clock(self.player.t).replace(':', '-')}", "Guardar la imagen", "png")
        if p:
            self.export_to(p, self.x_quality.value(), kind="image")

    def export_to(self, path: str, quality: str = "normal", sid: str = "", kind: str = "film") -> None:
        self.player.stop()
        self.run_job(X.Export(self.films, self.doc, os.path.dirname(path), os.path.splitext(os.path.basename(path))[0], quality, sid, kind, self.player.t))

    # ------------------------------------------------------------- soltar, guardar y cerrar
    def dragEnterEvent(self, e):
        from library.link import MIME
        if e.mimeData().hasUrls() or e.mimeData().hasFormat(MIME):
            e.acceptProposedAction()

    def dropEvent(self, e):
        from vector_canvas import dropped_paths
        for p in dropped_paths(e.mimeData()):
            self.open_path(p)
        e.acceptProposedAction()

    def save_now(self) -> bool:
        self.player.stop()
        self._steered()
        return not self.has() and not self.path or self.save()

    def may_drop_job(self) -> bool:
        """Lo que se está sacando no se pierde: sigue la próxima vez."""
        return self.job is None or QMessageBox.question(self, self.TITLE, "Se está haciendo el vídeo. Si cierras, se queda a medias y te lo ofrece al volver. ¿Cierras?") == QMessageBox.Yes

    def drop_job(self) -> None:
        if self._film_queue is not None:
            self._film_queue.shutdown()
        self.job = None

    def may_close(self) -> bool:
        return self.may_drop_job() and self.save_now()

    def shutdown(self) -> None:
        if self.gone:
            return
        self.gone = True
        self.drop_job()
        self.save_now()
        for s in self._clash_stop:
            s.append(True)
        for t in (self.save_soon, self.steady, self.look_soon, self.clash_soon):
            t.stop()
        self.full_screen(False)
        self.jobs.clear()
        for w in (self.work, self._clash_work):
            if w is not None:
                w.wait()
        self.stage.release_gl()
        self.closed.emit()

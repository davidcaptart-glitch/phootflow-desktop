"""ANIMATE en la ventana de CINEMATICS (lámina `1_cinematics_animate`, D-552): el esqueleto de una figura, posarla arrastrando y los movimientos ya hechos.

`AnimatePages` se suma a `cinematics.view.CinemaView`: pone las páginas, y lo que se pinta y se arrastra sobre la escena (`stage` lo llama). Es la parte
«Animate» del selector de arriba; las posturas son recorridos de huesos (`anim`), así que la línea de tiempo, la curva y deshacer son los de siempre."""
from __future__ import annotations

import time

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QAbstractButton, QGridLayout, QHBoxLayout, QInputDialog, QMenu, QSizePolicy, QVBoxLayout, QWidget

import cinematics.anim as A
import cinematics.model as M
import cinematics.poses as P
import cinematics.rig as R
import motion.moves as MV
import shell_inside as IN
import theme as T
from motion.curve import Curve
from motion.timeline import clock, veil
from render3d import gizmo as GZ
from render3d import scene as SC

PART = ("animate", "Animate", ("select", "skeleton", "pose", "moves", "keys", "curve", "preview"))
TASKS = [None, ("skeleton", "Esqueleto", "Ponerle huesos a una figura y colocar sus articulaciones"), ("pose", "Posar", "Colocar la figura, a esta hora"), None,
         ("moves", "Movimientos", "Andar, saltar o saludar, y cosas que flotan, se balancean, botan o vibran"), ("keys", "Puntos", "Las horas en que hay una postura"),
         ("curve", "Curva", "Cómo pasa de una postura a la siguiente")]
PANELS = {"skeleton": "Esqueleto", "pose": "Posar", "moves": "Movimientos", "keys": "Puntos", "curve": "Curva"}
SAMPLES = {"skeleton": ("88",), "keys": ("88",), "moves": ("Balancear",), "curve": ("Rebote",)}
ENDS = {"waist": "hips", "chest": "waist", "neck": "chest", "head": "neck", "top": "head", "hip_l": "hips", "hip_r": "hips", "shoulder_l": "chest", "shoulder_r": "chest",
        "elbow_l": "arm_l", "elbow_r": "arm_r", "wrist_l": "forearm_l", "wrist_r": "forearm_r", "hand_l": "hand_l", "hand_r": "hand_r", "knee_l": "thigh_l", "knee_r": "thigh_r",
        "ankle_l": "shin_l", "ankle_r": "shin_r", "toe_l": "foot_l", "toe_r": "foot_r"}      # tirar de una articulación gira el hueso que acaba en ella
PULLS = {"wrist_l": "hand_l", "wrist_r": "hand_r", "ankle_l": "foot_l", "ankle_r": "foot_r"}
HANGS = ("arm", "forearm", "hand", "thigh", "shin")
CARDS = {"walk": "posturas", "jump": "objeto_subir", "wave": "cuerpo", "breathe": "inflar", "float": "desplazar", "sway": "angulo", "bounce": "recorrido", "shake": "pulsos"}
LOOP_TIPS = {"float": "Sube y baja despacio", "sway": "Se inclina a un lado y a otro", "bounce": "Da botes", "shake": "Tiembla"}
FIGURE_TIPS = {"walk": "Un paso detrás de otro, con los brazos", "jump": "Coge impulso, salta y cae", "wave": "Saluda con la mano", "breathe": "De pie, respirando"}


def signs(bone: str) -> tuple[int, int, int]:
    """Hacia dónde es «adelante», «hacia fuera» y «girar» en los giros de un hueso (`rig.TURN`)."""
    side = -1 if bone.endswith("_r") else 1
    return (-1 if bone[:-2] in HANGS else 1), side, side


class PoseCard(QAbstractButton):
    """Una postura: la figura en alambre y su nombre."""

    def __init__(self, d: dict):
        super().__init__()
        self.d = d
        self.setText(d["name"])
        self.setAccessibleName("Postura: " + d["name"])
        self.setToolTip(d["name"] + (". Clic derecho para quitarla" if d["mine"] else ""))
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAttribute(Qt.WA_Hover)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        pose = {**d["pose"], "move": [0, 0, 0]}
        j = R.joints(P.STRAIGHT, pose)
        a = np.radians(32)
        self.at = {k: (v[0] * np.cos(a) + v[2] * np.sin(a), -v[1]) for k, v in j.items()}

    def sizeHint(self):
        return QSize(80, 104 if IN.mode_of(self) == "touch" else 94)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        tone, w = IN.tone_of(self), self.width()
        p.setPen(QPen(QColor(tone if self.isDown() else T.TEXT_STRONG if self.hasFocus() else T.EDGE_HOVER), 2 if self.isDown() or self.hasFocus() else 1))
        p.setBrush(QColor(T.SURFACE_3 if self.underMouse() else T.SURFACE_2))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 10, 10)
        xs, ys = zip(*self.at.values())
        box = QRectF(10, 9, w - 20, self.height() - 38)
        k = min(box.width() / max(60, max(xs) - min(xs)), box.height() / max(150, max(ys) - min(ys)))
        mid = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
        to = {n: QPointF(box.center().x() + (x - mid[0]) * k, box.center().y() + (y - mid[1]) * k) for n, (x, y) in self.at.items()}
        ink = QColor(T.TEXT_STRONG)
        for far in (True, False):                                                       # el lado de atrás, más apagado
            c = QColor(T.MUTED if far else ink)
            p.setPen(QPen(c, 3.6, Qt.SolidLine, Qt.RoundCap))
            for b, (_n, a, z) in R.BONES.items():
                if b.endswith("_r") == far and b not in ("neck", "head"):
                    p.drawLine(to[a], to[z])
            if not far:
                p.drawLine(to["shoulder_l"], to["neck"])
        p.setPen(Qt.NoPen)
        p.setBrush(ink)
        p.drawEllipse((to["head"] + to["top"]) / 2, 12 * k, 12 * k)
        p.setPen(ink)
        p.setFont(T.ui_font(T.UI_TEXT, 13, 500))
        p.drawText(QRectF(4, self.height() - 25, w - 8, 20), Qt.AlignCenter, p.fontMetrics().elidedText(self.text(), Qt.ElideRight, w - 10))
        p.end()


class AnimatePages:
    bone, held = "arm_r", None                       # el hueso elegido; y la postura copiada
    _limb = _over = None                             # lo que se está arrastrando, y lo que hay debajo del ratón

    def animating(self) -> bool:
        return self.part == "animate" and not self.MECH

    def set_part(self, part: str) -> None:
        """Cinema o Animate: cambia la barra y la línea de tiempo."""
        if part == self.part or part not in [k for k, _w, ts in self.PARTS if ts]:
            return
        self.limb_cancel()
        self.part = part
        mine = next(ts for k, _w, ts in self.PARTS if k == part)
        if self.open_page and self.open_page not in mine and any(self.open_page in ts for _k, _w, ts in self.PARTS):
            self.show_page("")
        for k, b in self.bt.items():
            b.setVisible(k in mine or not any(k in ts for _k, _w, ts in self.PARTS))
        self.tl.choose([])
        self.tl.down = 0
        self.stage._sel_dirty = True
        self._pose()
        self.resizeEvent()
        self._sync()

    def part_for(self, last: str) -> str:
        return last if last in ("cinema", "animate") else self.part

    def go_part(self, part: str) -> None:
        """Como tocar el selector de arriba."""
        if self.mc is not None:
            self.mc.choose(part)
        self.set_part(part)

    def rigs(self) -> dict:
        return self.doc.get("rigs") or {}

    def root(self) -> str:
        """Lo elegido; si es parte de una figura con esqueleto, la figura, y si la lleva dentro y es la única, también."""
        on = self.picked()
        by = {n["id"]: n for n in self.doc["scene"]["nodes"]}
        i = up = on[0] if len(on) == 1 else ""
        while up in by and up not in self.rigs():
            up = by[up].get("parent")
        inside = [k for k in self.rigs() if k in SC.children(self.doc["scene"], [i])] if up not in by and i in by else []
        return up if up in by else inside[0] if len(inside) == 1 else i if i in by else ""

    def _person(self, i: str) -> tuple[str, dict | None]:
        """(quién, su esqueleto): lo elegido si parece una persona de pie, o lo más alto que lleve dentro y lo parezca."""
        got = [(k, R.guess(self.sc, k)) for k in (i, *(n["id"] for n in self.sc["nodes"] if n["id"] in SC.children(self.sc, [i]) - {i}))]
        if got[0][1] is not None:
            return got[0]
        tall = lambda g: g[1]["joints"]["top"][1] - g[1]["joints"]["toe_l"][1]
        return max((g for g in got if g[1] is not None), key=tall, default=(i, None))

    def figure(self) -> str:
        """La figura con esqueleto de la que se habla: la elegida, o la única."""
        i = self.root()
        return i if i in self.rigs() else next(iter(self.rigs())) if len(self.rigs()) == 1 and not self.picked() else ""

    def figure_open(self) -> bool:
        return self.animating() and bool(self.figure())

    def still(self) -> str:
        """La figura que se ve en reposo: mientras se colocan sus huesos."""
        return self.figure() if self.animating() and self.open_page == "skeleton" else ""

    def limbs(self) -> dict:
        i = self.figure()
        return A.limbs(self.doc, i, self.player.t) if i and i != self.still() else {}

    # ------------------------------------------------------------- páginas
    def _animate_pages(self) -> None:
        # esqueleto
        p = self._page("skeleton")
        self.l_rig = IN.text("")
        p.addWidget(self.l_rig)
        self.b_rig = IN.button("Ponerle esqueleto", self.add_rig, "inMain", "17 huesos, colocados solos; luego se corrigen")
        p.addWidget(self.b_rig)
        self.c_same = IN.check("Mover igual los dos lados", True, lambda *_: None, "Lo que haces en un brazo o una pierna, también en el otro")
        p.addWidget(self.c_same)
        self.b_again = IN.button("Volver a colocarlo solo", self.add_rig)
        self.b_norig = IN.button("Quitar el esqueleto", self.drop_rig, "inQuiet", "Con sus posturas")
        p.addWidget(self.b_again)
        p.addWidget(self.b_norig)
        p.addWidget(IN.text("Las caras (hablar, sonreír, parpadear), Próximamente."))
        p.addStretch(1)
        # posar
        p = self._page("pose")
        self.l_pose = IN.text("")
        p.addWidget(self.l_pose)
        self.b_rig2 = IN.button("Ponerle esqueleto", self.add_rig, "inMain")
        p.addWidget(self.b_rig2)
        self.pose_box = QWidget()
        q = QVBoxLayout(self.pose_box)
        q.setContentsMargins(0, 0, 0, 0)
        q.setSpacing(p.spacing())
        p.addWidget(self.pose_box)
        self.l_bone = IN.section("")
        q.addWidget(self.l_bone)
        for i, (key, name) in enumerate((("b_front", "Adelante y atrás"), ("b_out", "Hacia fuera"), ("b_turn", "Girar"))):
            q.addWidget(self._slider(key, name, -180, 180, 0, 1, "{:.0f}°".format, lambda d, v, i=i: self._turned(d, i, v), "Girar un hueso"))
        self.c_pull = IN.check("La mano tira del brazo", True, lambda *_: None, "Al arrastrar una mano o un pie, el codo o la rodilla se doblan solos")
        self.c_both = IN.check("Lo mismo en el otro, al revés", False, lambda *_: None)
        q.addWidget(self.c_pull)
        q.addWidget(self.c_both)
        q.addWidget(IN.section("Posturas"))
        self.pose_grid = QGridLayout()
        self.pose_grid.setSpacing(6)
        q.addLayout(self.pose_grid)
        h = QHBoxLayout()
        h.addWidget(IN.button("Guardar esta", self.keep_pose, "inMain", "Para ponerla en otra hora, o en otra figura"))
        h.addWidget(IN.button("Dar la vuelta", self.flip_pose, tip="Lo del lado izquierdo, al derecho"))
        q.addLayout(h)
        q.addWidget(IN.text("Toca un punto del cuerpo y arrástralo. La postura se queda en la hora del cursor."))
        p.addStretch(1)
        # movimientos
        from cinematics.view import Card
        p = self._page("moves")
        self.l_moves = IN.text("")
        p.addWidget(self.l_moves)
        self.move_cards = {}
        for names, tips in (({k: v[0] for k, v in P.CYCLES.items()}, FIGURE_TIPS), ({k: A.MOVES[k] for k in A.LOOPS}, LOOP_TIPS)):
            box = QWidget()
            g = QGridLayout(box)
            g.setContentsMargins(0, 0, 0, 0)
            g.setSpacing(6)
            for i, (k, name) in enumerate(names.items()):
                c = self.move_cards[k] = Card(name, CARDS[k], tips[k])
                c.clicked.connect(lambda _=False, k=k: self.set_moves(k))
                g.addWidget(c, i // 2, i % 2)
            p.addWidget(box)
            if names.keys() & P.CYCLES.keys():
                self.cycle_box = box
            else:
                self.loop_box = box
        p.addWidget(self._slider("every", "Una vuelta dura", .1, 8, 1, .05, lambda v: f"{v:.2f} s".replace(".", ","), lambda d, v: self._retimed(d, every=v), "Duración de la vuelta"))
        p.addWidget(self._slider("much", "Cuánto", .3, 1.6, 1, .05, lambda v: f"{v * 100:.0f} %", lambda d, v: self._retimed(d, much=v), "Cuánto se mueve"))
        p.addWidget(self._slider("loop_far", "Cuánto", .1, 100, 10, .1, self._loop_says, lambda d, v: self._retimed(d, much=v), "Cuánto se mueve"))
        self.c_go = IN.check("Avanza de verdad", True, lambda v: None if self._filling else self._go_changed(bool(v)), "Sin marcar, anda en el sitio")
        p.addWidget(self.c_go)
        self.b_nomove = IN.button("Quitar el movimiento", self.drop_moves, "inQuiet")
        p.addWidget(self.b_nomove)
        self.l_loop = IN.text("")
        p.addWidget(self.l_loop)
        p.addStretch(1)
        # puntos
        p = self._page("keys")
        self.l_keys2 = IN.text("")
        p.addWidget(self.l_keys2)
        h = QHBoxLayout()
        self.b_before, self.b_after = IN.button("‹ Anterior", lambda: self.go_pose(-1)), IN.button("Siguiente ›", lambda: self.go_pose(1))
        h.addWidget(self.b_before)
        h.addWidget(self.b_after)
        p.addLayout(h)
        self.b_hold = IN.button("Poner un punto aquí", self.hold_pose, "inMain", "La figura, tal como está, a esta hora")
        p.addWidget(self.b_hold)
        h = QHBoxLayout()
        self.b_copy, self.b_paste = IN.button("Copiar la postura", self.copy_pose), IN.button("Pegarla aquí", self.paste_pose)
        h.addWidget(self.b_copy)
        h.addWidget(self.b_paste)
        p.addLayout(h)
        self.b_clear = IN.button("Quitar la de esta hora", self.clear_pose, "inQuiet")
        p.addWidget(self.b_clear)
        p.addStretch(1)
        # curva
        p = self._page("curve")
        self.l_pcurve = IN.text("")
        p.addWidget(self.l_pcurve)
        self.k_who = IN.Segments((("all", "Todo el cuerpo"), ("one", "Este hueso")), "all")
        self.k_who.changed.connect(lambda _k: self._fill())
        p.addWidget(self.k_who)
        self.pcurve, self.peases = Curve(), IN.Segments((("linear", "Recta"), ("smooth", "Suave"), ("bounce", "Rebote")))
        self.pcurve.changed.connect(self._pose_eased)
        self.peases.changed.connect(lambda k: self._pose_eased(k, True))
        p.addWidget(self.pcurve)
        p.addWidget(self.peases)
        p.addStretch(1)

    def _animate_says(self) -> tuple[dict, dict]:
        """(qué tareas se pueden usar, la cifra de cada una)."""
        i, some = self.figure(), self.has() and bool(self.doc["shots"])
        ks = A.track(self.doc, f"{i}/{self.bone}") if i else None
        return ({"skeleton": self.has(), "pose": some, "moves": some, "keys": some and bool(i), "curve": some and bool(i) and len(A.hours(self.doc, i)) > 1},
                {"skeleton": "17" if i else "", "keys": str(len(A.hours(self.doc, i)) or "") if i else "", "moves": self._move_name(),
                 "curve": MV.EASE_NAMES.get(self._ease_now()[1], "") if ks and len(ks["keys"]) > 1 and isinstance(self._ease_now()[1], str) else ""})

    def _move_name(self) -> str:
        i = self.figure()
        if i:
            return P.CYCLES.get((self.rigs()[i].get("move") or {}).get("kind"), ("",))[0]
        tr = A.track(self.doc, self.root()) if self.root() else None
        return A.MOVES[tr["move"]] if tr and tr["move"] in A.LOOPS else ""

    def _animate_title(self, key: str) -> str:
        i = self.figure()
        return R.BONES[self.bone][0] if key == "pose" and i else SC.node(self.doc["scene"], i or self.root())["name"] if key == "moves" and (i or self.root()) else PANELS[key]

    def _who(self, label, more: str) -> str:
        """Dice qué hacer cuando no hay figura; devuelve el objeto elegido."""
        i, on = self.figure(), self.root()
        name = SC.node(self.doc["scene"], on)["name"] if on else ""
        label.setText(more if i else f"«{name}» aún no tiene esqueleto." if on else "Toca una figura en la escena.")
        return on

    # --- esqueleto
    def _fill_skeleton(self) -> None:
        i = self.figure()
        on = self._who(self.l_rig, "17 huesos. Mira que cada punto esté en su sitio y arrastra el que no. La figura se ve en reposo.")
        self.b_rig.setVisible(not i)
        self.b_rig.setEnabled(bool(on))
        for w in (self.c_same, self.b_again, self.b_norig):
            w.setVisible(bool(i))

    def add_rig(self) -> None:
        i = self.figure() or self.root()
        if not i:
            return self.say("Toca antes la figura.")
        i, rig = self._person(i)
        if rig is None:
            return self.say("No parece una persona de pie: el esqueleto se coloca solo en figuras de pie, con los brazos sueltos y mirando al frente.")
        self.player.stop()
        self.act("Esqueleto", lambda d: A.set_rig(d, i, {**d.get("rigs", {}).get(i, {}), **rig}))
        self.stage.select([i])
        self.show_page("skeleton")

    def _asked(self) -> bool:
        """Hay una figura de la que hablar; si no, lo dice."""
        if not self.figure():
            self.say("Toca antes una figura con esqueleto.")
        return bool(self.figure())

    def drop_rig(self) -> None:
        if self._asked():
            self.act("Quitar el esqueleto", A.set_rig, self.figure(), None)

    # --- posar
    _poses_of = None

    def _fill_pose(self) -> None:
        i = self.figure()
        on = self._who(self.l_pose, "")
        self.l_pose.setVisible(not i)
        self.b_rig2.setVisible(not i)
        self.b_rig2.setEnabled(bool(on))
        self.pose_box.setVisible(bool(i))
        self._title("pose")
        if not i:
            return
        self.l_bone.setText(f"Postura a {clock(self.player.t)}")
        turn = self.limbs().get(self.bone, [0.0, 0.0, 0.0])
        side = self.bone[-2:] in ("_l", "_r")
        for k, v, s in zip(("b_front", "b_out", "b_turn"), turn, signs(self.bone)):
            self.rows[k].set((v * s + 180) % 360 - 180)
        self.rows["b_out"].name = "Hacia fuera" if side else "Hacia un lado"
        self.rows["b_out"].update()
        self.c_both.setVisible(side)
        self._fill_poses()

    def _fill_poses(self) -> None:
        rows = P.every(self.cfg)
        key = [(d["id"], d["name"]) for d in rows]
        if key == self._poses_of:
            return
        self._poses_of = key
        self._empty(self.pose_grid)
        for n, d in enumerate(rows):
            c = PoseCard(d)
            c.clicked.connect(lambda _=False, d=d: self.set_pose(d))
            if d["mine"]:
                c.setContextMenuPolicy(Qt.CustomContextMenu)
                c.customContextMenuRequested.connect(lambda at, c=c, d=d: self._pose_menu(c.mapToGlobal(at), d))
            self.pose_grid.addWidget(c, n // 3, n % 3)

    def _pose_menu(self, at, d: dict) -> None:
        m = QMenu(self)
        m.addAction("Quitar esta postura", lambda: self.drop_pose(d))
        m.exec(at)

    def drop_pose(self, d: dict) -> None:
        P.drop(self.cfg, d["id"])
        self._sync()

    def _turned(self, d, i: int, v: float) -> None:
        nid = self.figure()
        turn = list(A.limbs(d, nid, self.player.t).get(self.bone, [0.0, 0.0, 0.0]))
        turn[i] = v * signs(self.bone)[i]
        self._bend(d, nid, {self.bone: turn})

    def _bend(self, d, nid: str, pose: dict) -> None:
        """Esos huesos así; con «Lo mismo en el otro», también los del otro lado."""
        if self.c_both.isChecked():
            pose = {**pose, **{b: v for b, v in R.flipped({b: v for b, v in pose.items() if b[-2:] in ("_l", "_r")}).items()}}
        A.set_limbs(d, nid, self.player.t, pose)

    def _whole(self, label: str, pose: dict) -> None:
        """La figura entera en esa postura, a esta hora."""
        i = self.figure()
        if not i or not self.doc["shots"]:
            return self.say("Toca antes una figura con esqueleto.")
        self.player.stop()
        self.act(label, A.set_limbs, i, self.player.t, {**{b: [0.0] * 3 for b in R.ORDER}, "move": [0.0] * 3, **pose})

    def set_pose(self, d: dict) -> None:
        i = self.figure()
        if i:
            self._whole("Postura: " + d["name"], P.to_rig(d["pose"], self.rigs()[i]))

    def flip_pose(self) -> None:
        self._whole("Dar la vuelta a la postura", R.flipped(self.limbs()))

    def keep_pose(self) -> None:
        i = self.figure()
        name, ok = QInputDialog.getText(self, "Guardar la postura", "Nombre:")
        if ok and i:
            P.save(self.cfg, name, self.limbs(), self.rigs()[i], time.time())
            self._sync()

    # --- movimientos
    def _loop_says(self, v: float) -> str:
        tr = A.track(self.doc, self.root()) if self.root() else None
        return f"{v:.0f}°" if tr and tr["move"] == "sway" else f"{v:.3g} mm".replace(".", ",")

    def _fill_moves(self) -> None:
        self._title("moves")
        i, on = self.figure(), self.root()
        got = self.rigs()[i].get("move") if i else None
        tr = A.track(self.doc, on) if on and not i else None
        loop = A.loop_of(tr) if tr and tr["move"] in A.LOOPS else None
        self.cycle_box.setVisible(bool(i))
        self.loop_box.setVisible(bool(on) and not i)
        for k, c in self.move_cards.items():
            c.setChecked(bool(got and got["kind"] == k or loop and tr["move"] == k))
        self.rows["every"].setVisible(bool(got or loop))
        self.rows["much"].setVisible(bool(got))
        self.rows["loop_far"].setVisible(bool(loop))
        self.c_go.setVisible(bool(i) and (not got or got["kind"] == "walk"))
        self.b_nomove.setVisible(bool(i and A.bones(self.doc, i) or loop))
        if got or loop:
            lo, hi = P.CYCLES[got["kind"]][2] if got else (A.LOOPS[tr["move"]] / 3, A.LOOPS[tr["move"]] * 3)
            if self.ed._base is None:
                self.rows["every"].lo, self.rows["every"].hi = lo, hi
            self.rows["every"].set(got["every"] if got else loop[1])
        if got:
            self.rows["much"].set(got["much"])
            self.c_go.setChecked(got["go"])
        if loop:
            if self.ed._base is None:
                most = 60.0 if tr["move"] == "sway" else A.usual(self.sc, on, tr["move"]) * 4
                self.rows["loop_far"].hi, self.rows["loop_far"].step = max(most, loop[0]), float(f"{max(most, .1) / 200:.1g}")
            self.rows["loop_far"].set(loop[0])
        self.l_moves.setVisible(not on and not i)
        self.l_moves.setText("Toca una figura con esqueleto para que ande, salte o salude; o cualquier objeto, para que flote, se balancee, bote o vibre.")
        self.l_loop.setVisible(bool(i or on))
        self.l_loop.setText("Se repite durante todo el plano. Puedes retocar cualquier postura: cambia en todas las vueltas." if got else "Se repite durante todo el plano." if loop else
                            "Se pone en todo este plano y sustituye a sus posturas." if i else "Se pone en todo este plano.")

    def _span(self) -> tuple:
        s = self.shot()
        a = M.start(self.doc, s["id"])
        return a, a + s["dur"]

    def set_moves(self, kind: str) -> None:
        if not self.doc["shots"]:
            return
        self.player.stop()
        i, (a, b) = self.figure(), self._span()
        if kind in A.LOOPS:
            on = self.root() or self._one()
            if on:
                self.act(f"{SC.node(self.doc['scene'], on)['name']}: {A.MOVES[kind]}", A.set_move, self.sc, on, kind, a, b)
        elif not i:
            self.say("Toca antes una figura con esqueleto.")
        else:
            self.act(f"{SC.node(self.doc['scene'], i)['name']}: {P.CYCLES[kind][0]}", A.set_cycle, self.sc, i, kind, a, b, None, 1.0, kind == "walk" and self.c_go.isChecked())

    def _retimed(self, d, every: float | None = None, much: float | None = None) -> None:
        i = self.figure()
        if not i:
            return A.set_loop(d, self.sc, self.root(), much, every)
        m = d["rigs"][i].get("move")
        if m:
            A.set_cycle(d, self.sc, i, m["kind"], m["from"], m["to"], m["every"] if every is None else every, m["much"] if much is None else much, m["go"])

    def _go_changed(self, go: bool) -> None:
        i = self.figure()
        m = self.rigs()[i].get("move") if i else None
        if m:
            self.act("Avanzar al andar" if go else "Andar en el sitio", A.set_cycle, self.sc, i, m["kind"], m["from"], m["to"], m["every"], m["much"], go)

    def drop_moves(self) -> None:
        i = self.figure()
        if i or self.root():
            self.act("Quitar el movimiento", *((A.clear_figure, i) if i else (A.remove, self.root())))

    # --- puntos
    def _fill_keys(self) -> None:
        i = self.figure()
        hs = A.hours(self.doc, i) if i else []
        here = M.snap(self.doc, self.player.t)
        self.l_keys2.setText("Toca una figura con esqueleto." if not i else "Aún no hay ninguna postura." if not hs else
                             f"{len(hs)} {'hora' if len(hs) == 1 else 'horas'} con postura. " + (f"Estás en la {hs.index(here) + 1}." if here in hs else "Aquí no hay ninguna."))
        self.b_before.setEnabled(any(h < here for h in hs))
        self.b_after.setEnabled(any(h > here for h in hs))
        self.b_hold.setEnabled(bool(i))
        self.b_copy.setEnabled(bool(i))
        self.b_paste.setEnabled(bool(i) and self.held is not None)
        self.b_clear.setEnabled(here in hs)

    def go_pose(self, way: int) -> None:
        here, hs = M.snap(self.doc, self.player.t), A.hours(self.doc, self.figure())
        to = [h for h in hs if (h - here) * way > 0]
        if to:
            self.player.stop()
            self.player.seek(min(to) if way > 0 else max(to))

    def hold_pose(self) -> None:
        i = self.figure()
        if i and not A.bones(self.doc, i):
            return self.say("La figura está recta: colócala y el punto se pone solo.")
        if i:
            self.player.stop()
            self.act("Punto de postura", A.set_limbs, i, self.player.t, {})

    def copy_pose(self) -> None:
        i = self.figure()
        if i:
            self.held = P.from_rig(self.limbs(), self.rigs()[i])
            self._sync()

    def paste_pose(self) -> None:
        i = self.figure()
        if i and self.held is not None:
            self._whole("Pegar la postura", P.to_rig(self.held, self.rigs()[i]))

    def clear_pose(self) -> None:
        if self._asked():
            self.act("Quitar la postura", A.clear_hour, self.figure(), self.player.t)

    # --- curva
    def _eased_keys(self, d) -> list[dict]:
        """Los puntos de los que sale el trozo en el que está el cursor."""
        i, out = self.figure(), []
        for tr in A.bones(d, i) if i else ():
            if (self.k_who.value() == "all" or A.limb(tr["on"])[1] == self.bone) and len(tr["keys"]) > 1:
                t = A.turn_time(tr, self.player.t)
                out.append(max((k for k in tr["keys"][:-1] if k["t"] <= t), key=lambda k: k["t"], default=tr["keys"][0]))
        return out

    def _ease_now(self) -> tuple[list, object]:
        ks = self._eased_keys(self.doc)
        return ks, (ks[0]["ease"] if ks else "smooth")

    def _fill_curve(self) -> None:
        ks, e = self._ease_now()
        for w in (self.pcurve, self.peases):
            w.setVisible(bool(ks))
        name = e if isinstance(e, str) else ""
        self.l_pcurve.setText(f"De la postura de {clock(ks[0]['t'])} a la siguiente · {MV.EASE_NAMES.get(name) or 'A tu gusto'}" if ks else
                              f"{R.BONES[self.bone][0]} no se mueve." if self.k_who.value() == "one" else "Hacen falta dos posturas, a horas distintas.")
        if ks:
            self.pcurve.set(e)
            self.peases.set(name) if name in self.peases.b else self.peases.none()

    def _pose_eased(self, e, final: bool) -> None:
        def go(d):
            for k in self._eased_keys(d):
                k["ease"] = MV.clean_ease(e)
        self._try(lambda: self.ed.preview(go))
        if final:
            self.ed.settle("Curva de la postura")

    # ------------------------------------------------------------- sobre la escena
    def rig_points(self) -> dict:
        """{articulación: dónde está en el mundo ahora}."""
        i = self.figure() if self.animating() else ""
        if not i or self.sc is None:
            return {}
        w = np.asarray(SC.world_matrices(self.posed())[i], float)
        return {k: w[:3, :3] @ v + w[:3, 3] for k, v in R.joints(self.rigs()[i], self.limbs()).items()}

    def joint_at(self, x: float, y: float) -> tuple | None:
        """(articulación, cámara, x0, y0, ancho, alto) de la que está debajo."""
        pts = self.rig_points()
        if not pts or self.stage.through and self.player.playing:
            return None
        best = None
        for cam, x0, y0, w, h in self.stage.panes():
            if not (x0 <= x < x0 + w and y0 <= y < y0 + h):
                continue
            q, ok = GZ.project(cam, w, h, list(pts.values()))
            for n, (k, at) in enumerate(zip(pts, q)):
                far = float(np.hypot(at[0] + x0 - x, at[1] + y0 - y))
                if ok[n] and far < 15 and (best is None or far < best[0]):
                    best = far, (k, cam, x0, y0, w, h)
        return best and best[1]

    def limb_press(self, x: float, y: float) -> bool:
        got = self.joint_at(x, y)
        if got is None:
            return False
        self.player.stop()
        k = got[0]
        self.stage.select([self.figure()])
        self.bone = "hips" if k == "hips" else ENDS[k]
        self.tl.reveal(f"{self.figure()}/{self.bone}")
        at = self.rig_points()[k]
        self._limb = {"joint": k, "pane": got[1:], "at": at, "from": (x, y), "pose": self.limbs(), "rest": self.open_page == "skeleton", "moved": False}
        self._sync()
        return True

    def limb_move(self, x: float, y: float) -> bool:
        d = self._limb
        if d is None:
            got = self.joint_at(x, y) if self.animating() else None
            now = got and got[0]
            if now != self._over:
                self._over = now
                self.stage.setCursor(Qt.OpenHandCursor if now else Qt.ArrowCursor)
                self.stage.update()
            return False
        if not d["moved"] and abs(x - d["from"][0]) + abs(y - d["from"][1]) < 4:
            return True
        d["moved"] = True
        cam, x0, y0, w, h = d["pane"]
        a, way = cam.ray(x - x0, y - y0, w, h)                       # donde el ratón corta el plano que pasa por ese punto y mira a la cámara
        a0, way0 = cam.ray(d["from"][0] - x0, d["from"][1] - y0, w, h)
        n = cam.axes()[2]
        cut = lambda o, v: o + v * float((d["at"] - o) @ n) / float(v @ n)
        to = d["at"] + cut(a, way) - cut(a0, way0)
        i = self.figure()
        m = np.asarray(SC.world_matrices(self.posed())[i], float)
        to = np.linalg.solve(m[:3, :3], to - m[:3, 3])
        self._try(lambda: self.ed.preview(self._placed_joint if d["rest"] else self._dragged, i, d, to))
        return True

    def _placed_joint(self, doc, i: str, d: dict, to) -> None:
        """Una articulación en su sitio de la figura en reposo."""
        rig = doc["rigs"][i]
        rig = {**rig, "joints": {**rig["joints"], d["joint"]: [round(float(v), 3) for v in to]}}
        doc["rigs"][i] = R.mirrored(rig, d["joint"]) if self.c_same.isChecked() else rig

    def _dragged(self, doc, i: str, d: dict, to) -> None:
        """La postura que deja esa articulación donde se la lleva."""
        rig, pose, k = doc["rigs"][i], dict(d["pose"]), d["joint"]
        now = R.joints(rig, pose)
        if k == "hips":
            pose["move"] = [float(v) for v in np.asarray(pose.get("move") or [0, 0, 0], float) + to - now[k]]
            return A.set_limbs(doc, i, self.player.t, {"move": pose["move"]})
        if k in PULLS and self.c_pull.isChecked():
            new = R.pull(rig, pose, PULLS[k], to)
            return self._bend(doc, i, {b: new[b] for b in R.PULL[PULLS[k]]})
        b = ENDS[k]
        at = now[R.BONES[b][1]]
        if np.linalg.norm(to - at) < 1e-6:
            return
        ms = R.solve(rig, pose)
        up = ms[R.UP[b]][:3, :3] if R.UP[b] else np.eye(3)
        self._bend(doc, i, {b: R.turns(up.T @ R._between(now[k] - at, to - at) @ ms[b][:3, :3])})

    def limb_release(self) -> bool:
        d, self._limb = self._limb, None
        if d is None:
            return False
        if d["moved"]:
            self.ed.settle("Colocar " + R.JOINTS[d["joint"]][0].lower() if d["rest"] else "Posar: " + R.BONES[self.bone][0].lower())
        self._sync()
        return True

    def limb_cancel(self) -> bool:
        if self._limb is None:
            return False
        self._limb = None
        self.ed.drop()
        self._sync()
        return True

    def paint_rig(self, p: QPainter, cam, w: int, h: int) -> None:
        """Los huesos y las articulaciones, encima de la figura."""
        pts = {} if self.player.playing else self.rig_points()
        if not pts:
            return
        q, ok = GZ.project(cam, w, h, list(pts.values()))
        at = {k: QPointF(*map(float, v)) for k, v, o in zip(pts, q, ok) if o}
        tone, dark, light = QColor(self.TONE), QColor(T.INK), QColor(T.WHITE)
        ys = [v.y() for v in at.values()] or [0]
        big = max(3.5, min(6.0, (max(ys) - min(ys)) / 45)) * (1.5 if IN.mode_of(self.stage) == "touch" else 1.0)      # en una figura pequeña, sin taparla
        p.save()
        for chosen in (False, True):
            for b, (_n, a, z) in R.BONES.items():
                if (b == self.bone) != chosen or a not in at or z not in at:
                    continue
                u, v = at[a], at[z]
                way = v - u
                long = max(1.0, (way.x() ** 2 + way.y() ** 2) ** .5)
                side = QPointF(-way.y(), way.x()) / long * min(6.0, long * .14)
                waist = u + way * .2
                fill = QColor(tone if chosen else light)
                fill.setAlpha(235 if chosen else 200)
                p.setPen(QPen(dark, 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.setBrush(fill)
                p.drawPolygon(QPolygonF([u, waist + side, v, waist - side]))
        held = self._limb and self._limb["joint"]
        mine = R.BONES[self.bone][1:] if self.bone != "hips" else ("hips",)
        for k, c in at.items():
            p.setPen(QPen(dark, 1.6))
            p.setBrush(tone if k in mine else light)
            z = big * (1.2 if k in (held, self._over) else 1.0)
            p.drawEllipse(c, z, z)
        k = held or self._over
        if k in at:
            c = at[k]
            p.setBrush(Qt.NoBrush)
            for ink, wide in ((veil(T.INK, 110), 4.6), (tone, 2.4)):
                p.setPen(QPen(ink, wide))
                p.drawEllipse(c, 24, 24)
            text = R.JOINTS[k][0] + ("" if held else ": arrástrala")
            p.setFont(T.ui_font(T.UI_TEXT, 14, 600))
            tw = p.fontMetrics().horizontalAdvance(text) + 22
            r = QRectF(min(c.x() + 34, w - tw - 6), c.y() - 15, tw, 30)
            if r.x() < c.x() + 26:
                r.moveRight(c.x() - 34)
            p.setPen(QPen(tone, 1.4))
            p.setBrush(QColor(T.SURFACE))
            p.drawRoundedRect(r, 7, 7)
            p.setPen(QColor(T.TEXT_STRONG))
            p.drawText(r, Qt.AlignCenter, text)
        p.restore()

"""«Modelo 3D», la página del modelo para calcar (Qt; láminas 10 a 12 de Ilustracion2, D-374): cuerpo y postura, luz, y ropa y calco.

`ModelPage(owner)`: `owner` es la `IllustrationView`. El modelo va en `doc["model"]` (`tracing.clean`) y lo pinta `tracing.Painter`, que
solo sabe pintar el cuerpo vestido. Lo lento (leer el cuerpo y llevar una postura del dibujo al esqueleto) va en un hilo; pintar, en el de
la ventana, a ratos. Mientras se arrastra se ve al momento en basto y luego fino."""
from __future__ import annotations

import copy
import json
import math
import threading

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import (QButtonGroup, QGridLayout, QHBoxLayout, QLabel, QProgressBar, QStackedWidget, QVBoxLayout, QWidget)

import avisos
import icons as I
import theme as T
import ui as UI
import workspaces.view_kit as VK
from body3d import bodies as BB
from body3d import figure as BF
from body3d import pose as BP
from body3d import source
from illustration import anatomy as AN
from illustration import body as BO
from illustration import guide as GD
from illustration import scene as SC
from illustration import tracing as TR
from illustration.parts import Bar, PicCard
from textos import claro

STEPS = (("pose", "Postura"), ("light", "Luz"), ("trace", "Calco"))
FINE, ROUGH = 24, 2                                                # muestras de la imagen quieta y mientras se mueve


class _Work(QObject):
    """Lo lento, fuera de la ventana."""
    warmed = Signal(str, object)                                   # "" o por qué no, y la ficha del cuerpo
    fitted = Signal(str, object)                                   # clave, {"pose", "yaw", "from"}
    step = Signal(int, int)
    installed = Signal(str)


class ModelStage(QWidget):
    """El modelo en el papel. Arrastrar un punto mueve esa parte; arrastrar fuera de los puntos, da la vuelta alrededor."""
    changed = Signal(dict, str)                                    # lo que cambia del modelo y cómo se llama
    dropped = Signal()
    picked = Signal(str)
    VIEW = QRectF(330, 330, SC.SIDE - 660, SC.SIDE - 480)

    def __init__(self, page: ModelPage):
        super().__init__()
        self.page, self.edit, self.floor = page, True, True
        self.view: TR.View | None = None
        self.img = self.mine = None
        self.opacity = 1.0
        self.hot = self.drag = ""
        self.focus_key = "codo.R"
        self._from = None
        self.setMouseTracking(True)
        self.setMinimumSize(320, 260)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("El modelo 3D: arrastra un punto para moverlo")

    def k(self) -> float:
        return min((self.width() - 20) / self.VIEW.width(), (self.height() - 20) / self.VIEW.height())

    def to_view(self, x, y) -> QPointF:
        k, c = self.k(), self.VIEW.center()
        return QPointF(self.width() / 2 + (x - c.x()) * k, self.height() / 2 + (y - c.y()) * k)

    def to_paper(self, q) -> tuple[float, float]:
        k, c = self.k(), self.VIEW.center()
        return (q.x() - self.width() / 2) / k + c.x(), (q.y() - self.height() / 2) / k + c.y()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        a, k = self.to_view(0, 0), self.k()
        full = QRectF(a.x(), a.y(), SC.SIDE * k, SC.SIDE * k)
        paper = full.intersected(QRectF(self.rect()).adjusted(6, 6, -6, -6))
        p.fillRect(paper, QColor(SC.PAPER))
        p.setClipRect(paper)
        if self.floor and self.edit:
            y = self.to_view(0, SC.FLOOR).y()
            p.setPen(QPen(QColor(GD.COLOR), 1.2, Qt.DashLine))
            p.drawLine(QPointF(paper.left(), y), QPointF(paper.right(), y))
        if self.img is not None:
            p.setOpacity(self.opacity)
            p.drawImage(full, self.img)
            p.setOpacity(1.0)
        if self.mine is not None and not self.edit:
            p.drawImage(full, self.mine)
        if self.view is None:
            p.setPen(QColor("#5B6070"))
            p.drawText(paper, Qt.AlignCenter | Qt.TextWordWrap, self.page.waiting)
        elif self.edit:
            if self.drag or self.img is None:                      # los huesos van con el ratón; la imagen llega un poco después
                p.setPen(QPen(QColor(GD.COLOR), 2, Qt.SolidLine, Qt.RoundCap))
                for one, two in self.view.links():
                    p.drawLine(self.to_view(*one), self.to_view(*two))
            for h, q in self.view.handles().items():
                on = h in (self.drag, self.hot, self.focus_key)
                p.setPen(QPen(QColor("#1B1E2B" if on else GD.COLOR), 1.8))
                p.setBrush(QColor(T.WARN if h == self.focus_key else GD.COLOR if on else "white"))
                p.drawEllipse(self.to_view(*q), 6.0 if on else 4.4, 6.0 if on else 4.4)
        p.end()

    def _near(self, q) -> str:
        best = "", 13.0
        for h, z in (self.view.handles().items() if self.view and self.edit else ()):
            z = self.to_view(*z)
            d = math.hypot(z.x() - q.x(), z.y() - q.y())
            if d < best[1]:
                best = h, d
        return best[0]

    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.LeftButton or self.view is None or not self.edit:
            return
        self.drag = self._near(e.position())
        self._from = e.position(), copy.deepcopy(self.page.m)
        if self.drag:
            self.focus_key = self.drag
            self.picked.emit(self.drag)
        self.update()

    def mouseMoveEvent(self, e) -> None:
        if self._from is None:
            h = self._near(e.position())
            if h != self.hot:
                self.hot = h
                self.setCursor(Qt.OpenHandCursor if h else Qt.ArrowCursor)
                self.update()
            return
        d, was = e.position() - self._from[0], self._from[1]
        if self.drag:
            k = self.k()
            self.changed.emit(TR.pull_tip(was, self.drag, (d.x() / k, d.y() / k)), f"Mover: {TR.say(self.drag).lower()}")
        else:
            self.changed.emit({"yaw": was["yaw"] - d.x() * .5, "pitch": min(TR.PITCH[1], max(TR.PITCH[0], was["pitch"] + d.y() * .35))}, "Dar la vuelta")

    def mouseReleaseEvent(self, _e) -> None:
        was, self._from, self.drag = self._from, None, ""
        if was:
            self.dropped.emit()
        self.update()

    def keyPressEvent(self, e) -> None:
        d = {Qt.Key_Left: (-15, 0), Qt.Key_Right: (15, 0), Qt.Key_Up: (0, 10), Qt.Key_Down: (0, -10)}.get(e.key())
        if d and self.view is not None and self.edit:
            m = self.page.m
            self.changed.emit({"yaw": m["yaw"] + d[0], "pitch": min(TR.PITCH[1], max(TR.PITCH[0], m["pitch"] + d[1]))}, "Dar la vuelta")
            self.dropped.emit()
        else:
            super().keyPressEvent(e)


class LightBall(QWidget):
    """La bola de la luz: el punto amarillo es la luz. Dentro de la bola, delante del modelo; fuera, detrás."""
    moved = Signal(float, float)
    dropped = Signal()

    def __init__(self):
        super().__init__()
        self.yaw, self.pitch = 32.0, 52.0
        self.setFixedHeight(176)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("De dónde viene la luz")

    def set(self, yaw: float, pitch: float) -> None:
        self.yaw, self.pitch = yaw, pitch
        self.update()

    R = 54.0

    def spot(self) -> QPointF:
        a, b = math.radians(self.yaw), math.radians(self.pitch)
        x, y, z = math.sin(a) * math.cos(b), math.sin(b), math.cos(a) * math.cos(b)
        r = self.R * math.degrees(math.acos(max(-1.0, min(1.0, z)))) / 90 / max(1e-6, math.hypot(x, y))
        r = min(r, 1.55 * self.R / max(1e-6, math.hypot(x, y)))
        return QPointF(self.width() / 2 + x * r, self.height() / 2 - y * r)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c, s = QPointF(self.width() / 2, self.height() / 2), self.spot()
        d = s - c
        far = math.hypot(d.x(), d.y())
        k = min(1.0, .72 * self.R / far) if far else 1.0
        g = QRadialGradient(c + d * k, self.R * 1.9)
        front = far <= self.R * 1.02
        g.setColorAt(0, QColor("#F4EFE4" if front else "#8E8B86"))
        g.setColorAt(.45 if front else .2, QColor("#A9A49A" if front else "#4A4B52"))
        g.setColorAt(1, QColor("#33353D"))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawEllipse(c, self.R, self.R)
        p.setPen(QPen(QColor(T.LINE), 1, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(c, self.R * 1.5, self.R * 1.5)
        p.setPen(QPen(QColor("white" if self.hasFocus() else "#1B1E2B"), 2))
        p.setBrush(QColor("#FFC93C"))
        p.drawEllipse(s, 8, 8)
        p.end()

    def _to(self, q) -> None:
        x, y = q.x() - self.width() / 2, self.height() / 2 - q.y()
        r = math.hypot(x, y)
        t, f = math.radians(min(150.0, 90 * r / self.R)), math.atan2(y, x)
        a, b, c = math.sin(t) * math.cos(f), math.sin(t) * math.sin(f), math.cos(t)
        self.moved.emit(math.degrees(math.atan2(a, c)), math.degrees(math.asin(max(-1.0, min(1.0, b)))))

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.LeftButton:
            self._to(e.position())

    def mouseMoveEvent(self, e) -> None:
        if e.buttons() & Qt.LeftButton:
            self._to(e.position())

    def mouseReleaseEvent(self, _e) -> None:
        self.dropped.emit()

    def keyPressEvent(self, e) -> None:
        d = {Qt.Key_Left: (-10, 0), Qt.Key_Right: (10, 0), Qt.Key_Up: (0, 8), Qt.Key_Down: (0, -8)}.get(e.key())
        if d:
            self.moved.emit(self.yaw + d[0], max(-88.0, min(88.0, self.pitch + d[1])))
            self.dropped.emit()
        else:
            super().keyPressEvent(e)


class ModelPage(QWidget):
    done = Signal()                                                # «Seguir dibujando»

    def __init__(self, owner):
        super().__init__()
        from illustration import view as V
        self.V, self.owner = V, owner
        self.m = TR.clean({"pose": TR.BB_STAND})
        self.painter: TR.Painter | None = None
        self.ready = self._loading = self._closed = False
        self.waiting = "Preparando el cuerpo…"
        self._fits: dict[str, dict] = {}
        self._asked: set[str] = set()
        self._jobs: list[tuple] = []
        self._thumbs: dict[str, QPixmap] = {}
        self._queue: list[tuple] = []
        self._want = ""                                            # la postura del dibujo que se está calculando para ponerla
        self._label = "Cambiar el modelo"
        self._why = ""
        self.work = _Work()
        self.work.warmed.connect(self._warmed)
        self.work.fitted.connect(self._fitted)
        self.work.installed.connect(self._installed)
        self.rough = QTimer(self, singleShot=True, interval=0, timeout=lambda: self._render(ROUGH))
        self.fine = QTimer(self, singleShot=True, interval=260, timeout=lambda: self._render(FINE))
        self.pump = QTimer(self, singleShot=True, interval=15, timeout=self._next_thumb)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.root = QStackedWidget()
        v.addWidget(self.root)
        self.root.addWidget(self._missing_page())
        self.steps = {"pose": self._pose_step(), "light": self._light_step(), "trace": self._trace_step()}
        for w in self.steps.values():
            self.root.addWidget(w)
        self.step = "pose"

    # ---------------------------------------------------------------- sin el cuerpo en el equipo
    def _missing_page(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addStretch(1)
        self.miss_title = self.V._lab("Falta el cuerpo 3D", "h1", False)
        self.miss_text = self.V._lab("", "muted")
        self.miss_text.setFixedWidth(460)                          # a su ancho natural Qt la cortaba en la primera línea
        self.miss_text.setAlignment(Qt.AlignHCenter)
        self.miss_bar = QProgressBar()
        self.miss_bar.setMaximumWidth(360)
        self.miss_bar.hide()
        self.b_get = VK.button("Descargar el cuerpo", "primary")
        self.b_get.clicked.connect(self._download)
        for x in (self.miss_title, self.miss_text, self.miss_bar, self.b_get):
            v.addWidget(x, 0, Qt.AlignHCenter)
        v.addStretch(1)
        return w

    def _miss(self, title: str, text: str, get: bool = False) -> None:
        self.miss_title.setText(title)
        self.miss_text.setText(text)
        self.miss_text.setMinimumHeight(self.miss_text.heightForWidth(460))
        self.b_get.setVisible(get)
        self.root.setCurrentIndex(0)

    def _download(self) -> None:
        self.b_get.hide()
        self.miss_bar.show()
        self.miss_bar.setRange(0, 0)
        self.miss_text.setText("Descargando… Solo esta vez.")
        self.work.step.connect(lambda a, b: (self.miss_bar.setRange(0, b), self.miss_bar.setValue(a)))

        def run():
            try:
                source.install(progress=self.work.step.emit, cancelled=lambda: self._closed)
                text = "" if source.ready() else "La descarga no se ha completado. Vuelve a intentarlo."
            except Exception as e:  # noqa: BLE001 — sin red, disco lleno…: se dice y se puede repetir
                text = str(e) or "No se ha podido descargar."
            self._say(self.work.installed, text)
        threading.Thread(target=run, daemon=True).start()

    def _installed(self, error: str) -> None:
        self.miss_bar.hide()
        if error:
            self._miss("Falta el cuerpo 3D", error, True)
        else:
            self.open()

    def _say(self, signal, *a) -> None:
        """Desde un hilo: si la página ya se ha cerrado, nada."""
        if not self._closed:
            try:
                signal.emit(*a)
            except RuntimeError:
                pass

    # ---------------------------------------------------------------- abrir
    def open(self) -> None:
        """Al entrar en la página."""
        if not source.ready():
            return self._miss("Falta el cuerpo 3D", "Es el cuerpo que comparten los módulos de PhootFlow. Se descarga una sola vez (45 MB) y se queda en "
                                                     "este equipo.", True)
        if self.painter is None:
            self.painter = TR.Painter()
        if not self.painter.ok:
            return self._miss("Aquí no se puede ver el modelo", self.painter.why)
        doc = self.owner.doc
        self.m = copy.deepcopy(doc["model"]) if doc and doc["model"] else self._first()
        self.go(self.step)
        char = copy.deepcopy(doc["character"]) if doc else None
        self._why = BO.can_be_3d(char) if char else ""
        if self.ready:
            self.m["spec"] = TR.follow(self.m, char)
            self._after()
        else:
            m = copy.deepcopy(self.m)

            def run():
                try:
                    from body3d import wear as W
                    m["spec"] = TR.follow(m, char)
                    W.model(TR.figure(m), m["pose"])
                    self._say(self.work.warmed, "", m["spec"])
                except Exception as e:  # noqa: BLE001 — archivos dañados…: se dice
                    self._say(self.work.warmed, claro(e), None)
            threading.Thread(target=run, daemon=True).start()

    def _first(self) -> dict:
        c = self.owner.doc["character"] if self.owner.doc else None
        man = bool(c) and any(x in c["look"]["with"] for x in ("barba", "bigote"))
        return TR.clean({"spec": BB.start("male" if man else "female"), "pose": TR.BB_STAND, "yaw": -20})

    def _warmed(self, error: str, spec) -> None:
        if error:
            return self._miss("No se puede abrir el cuerpo", error, True)
        self.ready = True
        self.m["spec"] = spec
        self._after()

    def _after(self) -> None:
        doc = self.owner.doc
        if doc and doc["model"]:                                   # las medidas del personaje pueden haber cambiado
            self._write()
        self._refresh()
        for p in AN.poses():
            self._ask(p)
        doc = self.owner.doc
        if doc and not doc["model"] and doc["character"]:          # la primera vez, en la postura de tu personaje
            self.use_character_pose(False)

    def close(self) -> None:
        self._closed = True
        for t in (self.rough, self.fine, self.pump):
            t.stop()
        if self.painter is not None and self.painter.ok:
            self.painter.close()
        self.painter = None

    def go(self, step: str) -> None:
        self.step = step
        self.root.setCurrentWidget(self.steps[step])
        for w in self.steps.values():
            for k, c in w.step_chips.items():
                c.setChecked(k == step)
        if self.ready:
            self._refresh()

    # ---------------------------------------------------------------- la postura del dibujo, en un hilo
    @staticmethod
    def _key(p: dict, face: dict | None = None) -> str:
        p = AN.clean_pose(p)
        f = face or {}
        return json.dumps([{k: v for k, v in p.items() if k not in ("id", "name", "len", "up")}, round(f.get("yaw", 0), 1), round(f.get("pitch", 0), 1)], sort_keys=True)

    def _ask(self, p: dict, face: dict | None = None) -> str:
        k = self._key(p, face)
        if k in self._fits or k in self._asked:
            return k
        if BO.quick(p):
            self._fits[k] = TR.posed(p, face)
            return k
        self._asked.add(k)
        self._jobs.append((k, p, face))
        if len(self._jobs) == 1:                                   # un solo hilo: que no compitan entre sí
            threading.Thread(target=self._work_off, daemon=True).start()
        return k

    def _work_off(self) -> None:
        while self._jobs and not self._closed:
            k, p, face = self._jobs[0]
            try:
                r = TR.posed(p, face)
            except Exception:  # noqa: BLE001 — sin esa postura se sigue; no es para parar
                r = None
            self._say(self.work.fitted, k, r)
            self._jobs.pop(0)

    def _fitted(self, k: str, r) -> None:
        self._asked.discard(k)
        if r is None:
            return
        self._fits[k] = r
        self._cards()
        if k == self._want:
            self._want = ""
            was = self.m
            self._set({"pose": r["pose"], "yaw": r["yaw"], "from": r["from"]}, "Postura del modelo")
            self._commit()
            if self.m == was and self.ready and self._asked_for:
                avisos.say(self.stage, "El modelo ya está en esa postura.")

    def use_pose(self, p: dict, face: dict | None = None, asked: bool = True) -> None:
        k = self._ask(p, face)
        self._want, self._asked_for = k, asked
        if k in self._fits:
            self._fitted(k, self._fits[k])

    def use_character_pose(self, asked: bool = True) -> None:
        c = self.owner.doc["character"]
        self.use_pose(c["pose"], c["face"], asked)

    # ---------------------------------------------------------------- 1 · cuerpo y postura
    def _shell(self, left: int, right: int, step: str):
        w = self.V._Three(left, right)
        w.step_chips = {}
        g = QButtonGroup(w)
        for k, n in STEPS:
            c = w.step_chips[k] = self.V._chip(n, "", k == step, lambda k=k: self.go(k))
            g.addButton(c)
            w.bar.addWidget(c)
        w.bar.addWidget(QLabel("  "))
        return w

    def _pose_step(self) -> QWidget:
        V, w = self.V, self._shell(232, 236, "pose")
        w.left.addWidget(V._head("Cuerpo"))
        r, g = QHBoxLayout(), QButtonGroup(w)
        r.setSpacing(6)
        self.sexes = {}
        for k, n in BF.SEX.items():
            c = self.sexes[k] = V._chip(n, "", False, lambda k=k: self._body(BB.with_sex(self.m["spec"], k), "Cambiar de cuerpo"))
            g.addButton(c)
            r.addWidget(c)
        r.addStretch(1)
        w.left.addLayout(r)
        r = QHBoxLayout()
        r.setSpacing(6)
        self.kinds = {}
        for k in TR.BODIES:
            c = self.kinds[k] = PicCard("", size=(62, 132))
            c.clicked.connect(lambda _=False, k=k: self._body(BB.start(self.m["spec"]["sex"], k, self.m["spec"]), "Cambiar de cuerpo"))
            r.addWidget(c)
        w.left.addLayout(r)

        def about(a, b):
            return lambda v: "normal" if abs(v - .5) < .06 else ("" if abs(v - .5) > .22 else "algo ") + (a if v < .5 else b)
        self.b_tall = Bar("Altura", BF.HEIGHTS[0] / 10, BF.HEIGHTS[1] / 10, lambda v: f"{v:.0f} cm", 1)
        self.b_fat = Bar("Peso", 0, 1, about("fino", "grueso"), .02)
        self.b_muscle = Bar("Músculo", 0, 1, about("poco", "mucho"), .02)
        for b, k, n, f in ((self.b_tall, "height_mm", "Altura", 10), (self.b_fat, "weight", "Peso", 1), (self.b_muscle, "muscle", "Músculo", 1)):
            b.changed.connect(lambda v, k=k, n=n, f=f, b=b: self._body(dict(self.m["spec"], **{k: v * f}), n, not b.s.isSliderDown()))
            b.s.sliderReleased.connect(lambda n=n: self._body(self.m["spec"], n))
            w.left.addWidget(b)
        self.like_head = V._head("Proporciones")
        w.left.addWidget(self.like_head)
        r, g = UI.FlowLayout(spacing=6), QButtonGroup(w)
        self.likes = {}
        for k, n, tip in ((True, "De mi personaje", "La cabeza, los hombros, los brazos y las piernas miden lo que en tu dibujo"),
                          (False, "De persona", "Las de una persona de verdad")):
            c = self.likes[k] = V._chip(n, tip, False, lambda k=k: self._like(k))
            g.addButton(c)
            r.addWidget(c)
        w.left.addLayout(r)
        w.left.addStretch(1)
        self.l_adult = V._lab("Solo personas adultas.", "faint")
        w.left.addWidget(self.l_adult)
        self.stage = ModelStage(self)
        self.stage.changed.connect(self._set)
        self.stage.dropped.connect(self._commit)
        self.stage.picked.connect(lambda _h: self._joint())
        self.c_floor = V._chip("Suelo", "La línea donde pisa", True, self._floor)
        w.bar.addWidget(self.c_floor)
        w.bar.addStretch(1)
        for n, yaw in (("De frente", 0.0), ("De lado", -90.0)):
            b = VK.button(n, "ghost", None, "Arrastra fuera de los puntos para verlo desde cualquier sitio")
            b.clicked.connect(lambda _=False, y=yaw: (self._set({"yaw": y, "pitch": 4.0}, "Dar la vuelta"), self._commit()))
            w.bar.addWidget(b)
        w.mid.addWidget(self.stage, 1)
        w.mid.addWidget(V._lab("Arrastra un punto para moverlo, o el papel para dar la vuelta", "muted", False), 0, Qt.AlignHCenter)
        w.right.addWidget(V._head("Postura"))
        self.b_mine = VK.button("La de mi personaje", "ghost", "person", "El modelo se pone como lo tienes en «Posturas»")
        self.b_mine.clicked.connect(self.use_character_pose)
        w.right.addWidget(self.b_mine)
        g = QGridLayout()
        g.setSpacing(6)
        self.pose_cards = {}
        for i, p in enumerate(AN.poses()):
            c = self.pose_cards[p["id"]] = PicCard(p["name"], size=(98, 104))
            c.pose = p
            c.clicked.connect(lambda _=False, p=p: self.use_pose(p))
            g.addWidget(c, i // 2, i % 2)
        w.right.addLayout(g)
        self.j_head = V._head("Afinar")
        w.right.addWidget(self.j_head)
        self.tune = [Bar(" ", 0, 100, lambda v: f"{v:.0f}°", 1) for _ in range(2)]
        for i, b in enumerate(self.tune):
            b.changed.connect(lambda v, i=i, b=b: self._tuned(i, v, not b.s.isSliderDown()))
            b.s.sliderReleased.connect(self._commit)
            w.right.addWidget(b)
        w.right.addStretch(1)
        w.primary.setText("Siguiente: la luz")
        w.primary.clicked.connect(lambda: self.go("light"))
        return w

    def _floor(self) -> None:
        self.stage.floor = self.c_floor.isChecked()
        self.stage.update()

    def _body(self, spec: dict, label: str, commit: bool = True) -> None:
        m = dict(self.m, spec=BF.clean(spec))
        self._set({"spec": TR.follow(m, self.owner.doc and self.owner.doc["character"]) if commit else m["spec"]}, label)
        if commit:
            self._commit()

    def _like(self, on: bool) -> None:
        self.m["like"] = on
        self._body(self.m["spec"], "Proporciones del modelo")

    def _joint(self) -> None:
        """Los reguladores del punto elegido."""
        h = self.stage.focus_key
        ks = TR.controls_of(h)
        self.j_head.setText(f"AFINAR · {TR.say(h).upper()}")
        for b, k in zip(self.tune, list(ks) + [None] * 2):
            b.setVisible(k is not None)
            if k is None:
                continue
            stem = k[:-1] if k.endswith((".L", ".R")) else k
            b.set_range(*TR.limits(k))
            b.set_title({"arm_out.": "Hacia fuera", "arm_forward.": "Hacia delante", "leg_out.": "Hacia fuera", "leg_forward.": "Hacia delante",
                         "elbow.": "Cuánto se dobla", "knee.": "Cuánto se dobla", "nod": "Hacia delante", "look": "Giro", "side": "De lado",
                         "bend": "Hacia delante"}.get(stem, BP.CONTROLS[stem][0]))
            b.set(TR.value(self.m, k))

    def _tuned(self, i: int, v: float, commit: bool) -> None:
        if self._loading:
            return
        k = TR.controls_of(self.stage.focus_key)[i]
        self._set(TR.put(self.m, k, v), f"Mover: {TR.say(self.stage.focus_key).lower()}")
        if commit:
            self._commit()

    # ---------------------------------------------------------------- 2 · la luz
    def _light_step(self) -> QWidget:
        V, w = self.V, self._shell(1, 236, "light")
        w.left_w.hide()
        w.layout().setContentsMargins(12, 0, 0, 0)
        w.bar.addStretch(1)
        w.mid.addWidget(V._lab("¿De dónde viene la luz?", "h1", False))
        w.mid.addWidget(V._lab("La misma postura con cuatro luces", "muted", False))
        g = QGridLayout()
        g.setSpacing(10)
        self.lights = {}
        for i, (k, (n, sub, _y, _p)) in enumerate(TR.LIGHTS.items()):
            c = self.lights[k] = PicCard(n, None, sub, (260, 200))
            c.setSizePolicy(c.sizePolicy().horizontalPolicy(), c.sizePolicy().Policy.Expanding)
            c.setMinimumHeight(140)                                 # a 768 px de alto caben las cuatro sin agrandar la ventana
            c.clicked.connect(lambda _=False, k=k: (self._set({"light": list(TR.LIGHTS[k][2:])}, f"Luz {TR.LIGHTS[k][0].lower()}"), self._commit()))
            g.addWidget(c, i // 2, i % 2)
        w.mid.addLayout(g, 1)
        w.right.addWidget(V._head("Luz"))
        self.ball = LightBall()
        self.ball.moved.connect(lambda a, b: self._set({"light": [a, b]}, "Mover la luz"))
        self.ball.dropped.connect(self._commit)
        w.right.addWidget(self.ball)
        w.right.addWidget(V._lab("Arrastra el punto amarillo alrededor de la bola. Fuera de ella, la luz viene de detrás.", "muted"))
        self.b_power = Bar("Fuerza", 0, 1, lambda v: "poca" if v < .34 else "alta" if v > .66 else "media", .02)
        self.b_hard = Bar("Sombras", 0, 1, lambda v: "suaves" if v < .4 else "marcadas" if v > .7 else "medias", .02)
        self.b_rest = Bar("Luz del resto", 0, 1, lambda v: "nada" if v < .03 else "poca" if v < .4 else "mucha" if v > .7 else "media", .02)
        for b, k, n in ((self.b_power, "power", "Fuerza de la luz"), (self.b_hard, "hard", "Sombras"), (self.b_rest, "rest", "Luz del resto")):
            b.changed.connect(lambda v, k=k, n=n, b=b: self._slide(k, v, n, not b.s.isSliderDown()))
            b.s.sliderReleased.connect(self._commit)
            w.right.addWidget(b)
        w.right.addWidget(V._head("Así queda"))
        self.lit = PicCard("", size=(200, 190))
        self.lit.setEnabled(False)
        self.lit.setAccessibleName("Así queda la luz")
        w.right.addWidget(self.lit)
        w.right.addStretch(1)
        w.primary.setText("Siguiente: el calco")
        w.primary.clicked.connect(lambda: self.go("trace"))
        return w

    def _slide(self, k: str, v: float, label: str, commit: bool) -> None:
        if self._loading:
            return
        self._set({k: v}, label)
        if commit:
            self._commit()

    # ---------------------------------------------------------------- 3 · ropa y calco
    def _trace_step(self) -> QWidget:
        V, w = self.V, self._shell(244, 250, "trace")
        w.left.addWidget(V._head("Ropa del modelo"))
        self.wear_card = PicCard("Ropa interior", size=(180, 190))
        self.wear_card.clicked.connect(lambda: self.wear_card.setChecked(True))
        w.left.addWidget(self.wear_card)
        b = self.b_fashion = VK.button("De Fashion · Próximamente", "ghost", None, "FASHION aún no viste a este cuerpo: solo a los suyos, por tallas")
        b.setEnabled(False)
        w.left.addWidget(b)
        w.left.addWidget(V._lab("FASHION aún no viste a este cuerpo. Cuando pueda, elegirás la prenda aquí.", "muted"))
        w.left.addStretch(1)
        g = QButtonGroup(w)
        self.looks = {}
        for k, n in TR.LOOKS.items():
            c = self.looks[k] = V._chip(n, "", False, lambda k=k: (self._set({"look": k}, TR.LOOKS[k]), self._commit()))
            g.addButton(c)
            w.bar.addWidget(c)
        w.bar.addStretch(1)
        self.paper = ModelStage(self)
        self.paper.edit = False
        self.paper.setAccessibleName("Tu dibujo encima del modelo")
        w.mid.addWidget(self.paper, 1)
        w.right.addWidget(V._head("Capas"))
        self.l_mine = w_mine = V._lab("", "")
        w.right.addWidget(w_mine)
        r = QHBoxLayout()
        r.addWidget(V._lab("<b>Modelo 3D</b><br>con candado, no sale al guardar"), 1)
        lock = QLabel()
        lock.setPixmap(I.icon("lock", 15).pixmap(15, 15))
        r.addWidget(lock)
        w.right.addLayout(r)
        self.c_on = V._chip("Se ve al dibujar", "Quítalo para ver solo lo tuyo", True, lambda: (self._set({"on": self.c_on.isChecked()}, "Ver u ocultar el modelo"), self._commit()))
        w.right.addWidget(self.c_on, 0, Qt.AlignLeft)
        self.b_op = Bar("Cuánto se ve", .05, 1, lambda v: f"{round(v * 100)} %", .05)
        self.b_op.changed.connect(lambda v: self._slide("opacity", v, "Cuánto se ve el modelo", not self.b_op.s.isSliderDown()))
        self.b_op.s.sliderReleased.connect(self._commit)
        w.right.addWidget(self.b_op)
        w.right.addWidget(V._head("Si cambias el modelo"))
        n = VK.Notice("warn")
        n.say("Tu dibujo no cambia", "La postura nueva se pone debajo; lo que ya has dibujado se queda igual.")
        w.right.addWidget(n)
        n = VK.Notice("ok")
        n.say("El dibujo es tuyo", "El modelo solo ayuda. Nunca sale en la imagen final.")
        w.right.addWidget(n)
        self.b_off = VK.button("Quitar el modelo", "ghost", None, "Tu dibujo se queda igual")
        self.b_off.clicked.connect(self.remove)
        w.right.addWidget(self.b_off, 0, Qt.AlignLeft)
        w.right.addStretch(1)
        w.primary.setText("Seguir dibujando")
        w.primary.clicked.connect(self._finish)
        return w

    def _finish(self) -> None:
        self._write()
        self._commit()
        self.done.emit()

    def remove(self) -> None:
        if self.owner.doc and self.owner.doc["model"]:
            self.owner.doc["model"] = None
            self.owner._commit("Quitar el modelo")
        self.m = self._first()
        self.go("pose")

    # ---------------------------------------------------------------- cambios
    def _write(self) -> None:
        if self.owner.doc is not None:
            self.owner.doc["model"] = TR.clean(self.m)

    def _set(self, new: dict, label: str = "") -> None:
        """Cambia el modelo y lo enseña; `_commit` lo apunta en el historial."""
        if self.owner.doc is None or self._loading or not self.ready:
            return
        self.m = TR.clean({**self.m, **new})
        self._write()
        self._label = label or self._label
        self._refresh()

    def _commit(self) -> None:
        if self.owner.doc is not None and self.owner.doc["model"]:
            self.owner._commit(self._label)

    def swapped(self) -> None:
        """Deshacer, rehacer u otro proyecto."""
        self._want = ""
        if self.owner.doc and self.ready:
            self.m = copy.deepcopy(self.owner.doc["model"]) if self.owner.doc["model"] else self._first()
            self._refresh()

    # ---------------------------------------------------------------- enseñar
    def _refresh(self) -> None:
        m, spec = self.m, self.m["spec"]
        self._loading = True
        for st in (self.stage, self.paper):
            st.view = TR.View(m)
        self.sexes[spec["sex"]].setChecked(True)
        preset = BB.preset_of(spec)
        for k, c in self.kinds.items():
            n = TR.BODIES[k][spec["sex"] == "female"]
            c.setChecked(k == preset)
            if c.title != n:
                c.title = n
                c.setAccessibleName(n)
                c.update()
        self.b_tall.set(spec["height_mm"] / 10)
        self.b_fat.set(spec["weight"])
        self.b_muscle.set(spec["muscle"])
        char = bool(self.owner.doc and self.owner.doc["character"])
        self.b_mine.setVisible(char)
        self.like_head.setVisible(char)
        for k, c in self.likes.items():
            c.setVisible(char)
            c.setEnabled(not (k and self._why))
            c.setChecked(k == (m["like"] and not self._why))
        self.l_adult.setText(self._why or "Solo personas adultas.")
        self._joint()
        li = TR.light_of(m)
        for k, c in self.lights.items():
            c.setChecked(k == li)
        self.ball.set(*m["light"])
        for b, k in ((self.b_power, "power"), (self.b_hard, "hard"), (self.b_rest, "rest"), (self.b_op, "opacity")):
            b.set(m[k])
        self.b_op.setEnabled(m["look"] != "entero")
        self.looks[m["look"]].setChecked(True)
        self.c_on.setChecked(m["on"])
        self.wear_card.setChecked(True)
        self.b_off.setEnabled(bool(self.owner.doc and self.owner.doc["model"]))
        self.paper.opacity = 1.0 if m["look"] == "entero" else m["opacity"]
        if self.step == "trace":
            names = self.owner._painted()
            self.paper.mine = SC.picture(self.owner_drawing(), .4, "paint") if names else None
            self.l_mine.setText("<b>Mi dibujo</b><br>" + (", ".join(names) if names else "aquí dibujas tú"))
        self._loading = False
        self._cards()
        self.rough.start()
        self.fine.start()

    def owner_drawing(self) -> dict:
        from illustration import model as IM
        return IM.load_drawing(self.owner._pdir())

    def _render(self, samples: int) -> None:
        st = {"pose": self.stage, "trace": self.paper}.get(self.step)
        if self.painter is None or not self.painter.ok or not self.isVisible():
            return
        if st is not None:
            side = max(200, min(2000, round(SC.SIDE * st.k() * st.devicePixelRatioF())))
            st.img = self.painter.picture(self.m, side, samples, None if st is self.paper else False)
            st.view = self.painter.view(self.m)
            st.update()
        elif samples == ROUGH:
            r = self.lit.devicePixelRatioF()
            self._put(self.lit, self.painter.crop(self.m, int(200 * r), int(190 * r), 8), r)

    # las tarjetas, una a una para que la ventana siga viva
    def _cards(self) -> None:
        self._queue = []
        look = {k: self.m[k] for k in ("power", "hard", "rest")}
        if self.step == "pose":
            for k, c in self.kinds.items():
                self._card(c, {"spec": BB.start(self.m["spec"]["sex"], k), "pose": TR.BB_STAND, "yaw": -20})
            for i, c in self.pose_cards.items():
                c.setChecked(i == self.m["from"])
                f = self._fits.get(self._key(c.pose))
                if f:
                    self._card(c, {"spec": BB.start(self.m["spec"]["sex"]), "pose": f["pose"], "yaw": f["yaw"]})
        elif self.step == "light":
            for k, c in self.lights.items():
                self._card(c, {**self.m, **look, "light": list(TR.LIGHTS[k][2:])})
        else:
            self._card(self.wear_card, {**self.m, "pitch": 4.0})
        self.pump.start()

    def _card(self, c: PicCard, m: dict) -> None:
        self._queue.append((c, TR.clean(m)))

    @staticmethod
    def _put(c: PicCard, im, r: float) -> None:
        pm = QPixmap.fromImage(im)

        def make(w, h, dpr, pm=pm):
            out = QPixmap(round(w * dpr), round(h * dpr))
            out.setDevicePixelRatio(dpr)
            out.fill(QColor(SC.PAPER))
            p = QPainter(out)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            k = min(w / pm.width(), h / pm.height())
            p.drawPixmap(QRectF((w - pm.width() * k) / 2, h - pm.height() * k, pm.width() * k, pm.height() * k), pm, QRectF(pm.rect()))
            p.end()
            return out
        c.refresh(make)

    def _next_thumb(self) -> None:
        if not self._queue or self.painter is None or not self.painter.ok:
            return
        if not self.isVisible() or self.stage.drag or self.rough.isActive() or self.fine.isActive():
            return self.pump.start(120)
        c, m = self._queue.pop(0)
        r = c.devicePixelRatioF()
        w, h = max(20, round((c.width() - 4) * r)), max(20, round((c.height() - 28) * r))
        key = json.dumps([m["spec"], m["pose"], m["yaw"], m["pitch"], m["light"], m["power"], m["hard"], m["rest"], w, h], sort_keys=True)
        im = self._thumbs.get(key)
        if im is None:
            im = self.painter.crop(m, w, h, 8)
            if len(self._thumbs) > 80:
                self._thumbs.clear()
            self._thumbs[key] = im
        if getattr(c, "_shown", None) != key:
            c._shown = key
            self._put(c, im, r)
        self.pump.start()

    def image(self, m: dict):
        """El papel entero, para la capa del dibujo. None si aquí no se puede pintar."""
        if not source.ready():
            return None
        if self.painter is None:
            self.painter = TR.Painter()
        return self.painter.picture(m, 1600, 48) if self.painter.ok else None

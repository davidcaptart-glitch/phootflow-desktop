"""El asistente en pantalla (Qt): la mascota del modo Híbrido con su distintivo y su nube, abajo a la derecha del Shell.

- Solo en Híbrido (`ai_mode.shows_assistant`) y si Ajustes › Asistente no lo tiene «Oculto». En «A demanda» se ve la
  mascota pequeña y la nube sale al pulsarla; en «Proactivo» la nube sale sola con las sugerencias (frenos en
  `assistant_prefs.can_suggest`).
- `show_state(AssistantState)`: pose de la mascota (`Mascot.pose_of`), con la transición una vez si la hay (al revés
  con «#rev»; sin transiciones con «Reducir movimiento»), distintivo común (`Mascot.badge`) y nube con el mensaje.
- Al pulsarla se abre el bocadillo (`assistant_bubble`) y se le escribe: saluda, contesta, enseña y hace (`assistant_chat`, D-538).
- Nube de sugerencia: «Ahora no», «No sugerir esto» y «Cambiar en Ajustes ›». Nube de error: «Entendido».
- Sin motor todavía: `demo(shell)` recorre los estados con `assistant_state.Simulator` (Ctrl+K «Asistente: probar los
  estados»)."""
from __future__ import annotations

import time

from PySide6.QtCore import QEvent, QObject, QPoint, QPropertyAnimation, QRect, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QBitmap, QCursor, QGuiApplication, QImage, QMovie, QRegion
from PySide6.QtWidgets import (QAbstractButton, QAbstractSlider, QAbstractSpinBox, QComboBox, QGraphicsOpacityEffect,
                               QGraphicsView, QLabel, QLineEdit, QListView, QVBoxLayout, QWidget)

import assistant_prefs as AP
import assistant_state as AS
import mascots as MS
import theme as T
from assistant_bubble import Bubble

BADGE_ICON = {"waves": "waves", "dots": "dots", "bulb": "bulb", "hand": "hand", "check": "check", "warn": "warn"}
BADGE_COLOR = {"error": "DANGER", "completed": "OK", "waiting_approval": "WARN"}      # nombres de `theme`: se leen al pintar
SIZE = 96
BESIDE = "assistantBeside" # el marco nuevo la pone en su grupo de abajo a la derecha: encogida, va a su izquierda
AVOID = "assistantAvoid"   # propiedad de lo que la mascota no debe tapar (los módulos la ponen en sus botones)
CONTROLS = (QAbstractButton, QAbstractSlider, QAbstractSpinBox, QComboBox, QLineEdit)   # nunca debajo de la mascota
SMALL = 30                # sobre un lienzo se encoge y baja a la barra de abajo: no tapa el dibujo
CANVAS = "assistantCanvas"   # propiedad para decir a mano que algo es (True) o no es (False) un lienzo
DOCK = "hsBar"            # la barra «Historial ▴ · Colaboración ▴» de abajo del Shell
BUBBLE_MS = 7000          # encogida, la nube se recoge sola; el distintivo del aviso se queda hasta atenderlo
PERCH = 88                # con el marco nuevo: lo que mide lo que se ve de ella (72 en ventanas de menos de 1500), y nunca menos de 44
PERCH_NARROW, PERCH_MIN = 72, 44
WATCH_MS = 60             # cada cuánto mira dónde está el puntero (solo con el marco nuevo): sin escuchar todos los eventos del programa
NEAR, FAR = 14, 34        # se aparta al entrar en su zona y vuelve al salir de una algo mayor: sin parpadeos
BUSY_S, REST_S = 4.0, 1.6    # se sigue trabajando hasta 4 s después de soltar; quieto 1,6 s, vuelve
EDGE = 4                  # fotogramas junto al principio de un bucle en los que se puede salir de él sin que se note
HURRY = 250               # % de velocidad con que acaba el gesto antes de cambiar de postura
SIT_MS = 700              # sentada un momento al guardar el ordenador, antes de levantarse a contarlo
SLIDE_MS = 450            # el ordenador ocupa más: se corre despacio, sin dar un salto
WALL, ROOM, GAP = 160, 320, 10      # un panel mide más de esto de alto; el hueco que se mira para el bocadillo; el aire entre los dos
PLACE_MS = 1500           # repaso del sitio mientras se ve: lo marcado aparece y se mueve con el módulo

def _qss() -> str:
    return f"""
QLabel#asBadge {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 13px; }}
"""


def _reduced(settings) -> bool:
    import mascots_ui as MU
    return AP.reduced(settings, MU.reduce_motion())


_BOXES: dict = {}


def body_box(mascot, pose: str):
    """Qué parte de la imagen ocupa el dibujo en una postura: (izquierda, arriba, derecha, abajo) de 0 a 1 y ancho/alto."""
    path = mascot.media(pose) if mascot else ""
    if path not in _BOXES:
        im = QImage(path) if path else QImage()
        r = QRegion(QBitmap.fromImage(im.createAlphaMask())).boundingRect() if im.hasAlphaChannel() else im.rect()
        _BOXES[path] = None if im.isNull() or r.isEmpty() else (
            r.left() / im.width(), r.top() / im.height(), (r.right() + 1) / im.width(), (r.bottom() + 1) / im.height(), im.width() / im.height())
    return _BOXES[path]


class Assistant(QWidget):
    """Mascota + distintivo + nube, flotando sobre el Shell (no roba el foco ni tapa el clic fuera de sí)."""

    seen = Signal()

    def __init__(self, shell, cfg_dir: str = ""):
        super().__init__(shell)
        import mascots_ui as MU
        self.shell = shell
        self.cfg = cfg_dir
        self.setStyleSheet(_qss())
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.mascot = MS.get(cfg_dir, MS.chosen(shell.s))
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        self.bubble = Bubble()
        self.bubble.later.connect(self._later)
        self.bubble.mute.connect(self._mute)
        self.bubble.seen.connect(self._seen)
        v.addWidget(self.bubble, 0, Qt.AlignRight)
        holder = self.holder = QWidget()
        self.side = self.big = SIZE
        self.home = (24, 34)                # lo que queda a su derecha y debajo; con el marco nuevo, `fit`
        self.small = False
        self._fold = QTimer(self, singleShot=True, interval=BUBBLE_MS, timeout=self._fold_bubble)
        holder.setFixedSize(SIZE, SIZE)
        self.view = MU.MascotView(self.mascot, SIZE, "idle", holder)
        self.view.setGeometry(0, 0, SIZE, SIZE)
        self.view.setCursor(Qt.PointingHandCursor)
        self.view.mousePressEvent = lambda e: self.toggle_bubble()
        self.badge = QLabel(holder)
        self.badge.setObjectName("asBadge")
        self.badge.setFixedSize(26, 26)
        self.badge.setAlignment(Qt.AlignCenter)
        self.badge.move(SIZE - 26, 0)
        v.addWidget(holder, 0, Qt.AlignRight)
        self.state = AS.AssistantState("idle", time.time())
        self.pose = "idle"
        self.tiny = SMALL                   # encogida; junto a una barra que llega hasta ella, menos
        self.kind = ""                      # clase de la sugerencia en curso (para «No sugerir esto»)
        self.framed = False                 # con el marco nuevo se sienta encima del grupo de abajo a la derecha (`perch`)
        self.body = PERCH
        self.away = False
        self._hand = {"at": None, "moved": 0.0, "worked": 0.0, "down": False, "own": False, "out": 0.0}
        self._watch = QTimer(self, interval=WATCH_MS, timeout=self._look)
        self.bubble_open = False
        self.last_suggestion = 0.0
        self._movie: QMovie | None = None
        self._rev = QTimer(self)
        self._rev.timeout.connect(self._rev_step)
        self.want = "idle"                  # adónde va; `pose` es la postura en la que está
        self._step = ""                     # la transición que se ve ahora
        self._held = False                  # parada mientras se dibuja encima
        self._sit = QTimer(self, singleShot=True, interval=SIT_MS, timeout=self._go)
        self._slide = QVariantAnimation(self, duration=SLIDE_MS)
        self._slide.valueChanged.connect(self._slid)
        self._off = None                    # del borde derecho de su hueco al origen de la imagen (`_trim`)
        from assistant_chat import Chat
        self.chat = Chat(self)
        self.show_state(self.state)

    # ------------------------------------------------------------------ estado
    def set_mascot(self, mid: str) -> None:
        self.mascot = MS.get(self.cfg, mid)
        self._stop_transition()
        self._sit.stop()
        self.pose = self.want = "idle"
        self.view.set_mascot(self.mascot, "idle")
        self._off = None
        self._trim()
        self.show_state(self.state)

    def show_state(self, st: AS.AssistantState, kind: str = "") -> None:
        self.state = st
        self.kind = kind or self.kind
        self._pose_state(st.state)
        text = st.message or ""
        auto = st.state in ("suggesting", "waiting_approval", "error", "completed")
        if text and (auto or self.bubble_open):
            self.bubble.set_content(self.mascot.name if self.mascot else "", st.state, text)
            self.bubble.show()
            self._fold.start()
        elif not self.bubble_open:
            self.bubble.hide()
        self._place()

    def talk(self, state: str) -> None:
        """Lo que hace mientras se habla con ella: contar algo («speaking»), trabajar, haber acabado o descansar. No toca lo que dice."""
        self.state = AS.AssistantState("idle" if state == "speaking" else state, time.time())
        if state == "speaking":
            self._pose_state("idle")
            self._go_pose("speaking" if self.mascot and "speaking" in self.mascot.poses else "idle")
        else:
            self._pose_state(state)
        self._place()

    def _pose_state(self, state: str) -> None:
        """La postura y el distintivo de un estado."""
        import icons
        m = self.mascot
        self._go_pose(m.pose_of(state) if m else "idle")
        b = m.badge(state) if m else ""
        if b:
            self._badge = (BADGE_ICON.get(b, b), getattr(T, BADGE_COLOR.get(state, "ACCENT_HOVER")))
            self.badge.setPixmap(icons.pixmap(self._badge[0], self._badge_px(), self._badge[1]))
        self.badge.setVisible(bool(b))

    def toggle_bubble(self) -> None:
        """Clic en la mascota: abre el bocadillo, saluda y se le puede escribir; otro clic lo cierra."""
        if self.bubble.isVisible():
            self.chat.close()
        else:
            self._fold.stop()                # abierta a propósito: se queda
            self.chat.open()
            self._place()

    # ------------------------------------------------------------------ vídeos encadenados por postura (D-538)
    def _go_pose(self, pose: str) -> None:
        """Lleva la mascota a `pose` pasando por las transiciones que haga falta. Lo que esté a medias se ve entero, y al acabar se
        mira otra vez adónde hay que ir: así nunca salta."""
        self.want = pose
        if _reduced(self.shell.s) or not self.isVisible():
            self._settle(pose)
        elif self._movie is None and not self._sit.isActive():
            self._next()

    def _settle(self, pose: str) -> None:
        """La pone en su pose sin transición."""
        self._stop_transition()
        self._sit.stop()
        same = pose == self.pose and self.view.pose == pose
        self.pose = pose
        if not same:
            self.view.pose = ""
            self.view.show_pose(pose)
        self._trim()

    def _next(self) -> None:
        """El siguiente tramo del camino, cuando el bucle de ahora vuelva a su principio."""
        if self.pose == self.want:
            if self.view.pose != self.pose:
                self._settle(self.pose)
            return
        way = self.mascot.route(self.pose, self.want) if self.mascot else []
        if not way:
            self._settle(self.want)
            return
        mv = self.view.movie
        if self.view.pose == self.pose and mv is not None and mv.state() != QMovie.NotRunning and mv.frameCount() > 1 and mv.currentFrameNumber() > EDGE:
            if mv.speed() != HURRY:
                mv.setSpeed(HURRY)                   # termina el gesto, deprisa
                mv.frameChanged.connect(self._at_edge)
            return
        self._play_once(way[0])

    def _at_edge(self, i: int) -> None:
        mv = self.view.movie
        if mv is not None and self.sender() in (None, mv) and (i >= mv.frameCount() - 1 or i <= EDGE):
            mv.frameChanged.disconnect(self._at_edge)
            mv.setSpeed(100)
            if self.pose != self.want and self._movie is None:
                mv.setPaused(True)
                QTimer.singleShot(0, self, self._go)

    def _go(self) -> None:
        if self._movie is None:
            way = self.mascot.route(self.pose, self.want) if self.mascot and self.pose != self.want else []
            if way:
                self._play_once(way[0])
            else:
                self._settle(self.want)

    def _play_once(self, step: str) -> None:
        path, reverse = self.mascot.transition(*step.split(">", 1))
        self._stop_transition()
        self._step = step
        mv = QMovie(path)
        if not mv.isValid() or mv.frameCount() < 2:
            self._end_transition()
            return
        mv.jumpToFrame(0)
        self._native = mv.currentImage().size()
        self.view._stop()                    # el bucle de antes no sigue pintando por debajo
        self._movie = mv
        self.view.pose = "transition"
        self._trim()
        if reverse:                          # hacia atrás QMovie no reduce el fotograma: se reduce aquí
            self._frame = mv.frameCount() - 1
            mv.jumpToFrame(self._frame)
            self._show_frame()
            self._rev.start(max(20, mv.nextFrameDelay() or 42))
        else:
            self._scale_clip()
            self.view.play(mv)
            mv.frameChanged.connect(self._clip_frame)
            mv.start()

    def _scale_clip(self) -> None:
        fs, px = self._native, round(self.side * self.view.ratio())
        if fs.height() > 0:
            self._movie.setScaledSize(QSize(round(fs.width() * px / fs.height()), px))

    def _clip_frame(self, i: int) -> None:
        if self._movie is not None and i >= self._movie.frameCount() - 1:
            self._movie.setPaused(True)
            QTimer.singleShot(0, self, self._end_transition)

    def _rev_step(self) -> None:
        if self._held:
            return
        self._frame -= 1
        if self._movie is None or self._frame < 0:
            self._end_transition()
            return
        self._movie.jumpToFrame(self._frame)
        self._show_frame()

    def _show_frame(self) -> None:
        pm = self._movie.currentPixmap()
        if not pm.isNull():
            r = self.view.ratio()
            pm = pm.scaledToHeight(round(self.side * r), Qt.SmoothTransformation)
            pm.setDevicePixelRatio(r)
            self.view.setPixmap(pm)

    def _end_transition(self) -> None:
        if not self._step:
            return
        was, self.pose = self._step.split(">", 1)
        self._stop_transition()
        if self.pose != self.want and self.pose == "idle" and was == "working":
            self._loop()                     # un momento sentada antes de levantarse a contarlo
            self._sit.start()
        elif self.pose != self.want:
            self._go()
        else:
            self._loop()

    def _loop(self) -> None:
        self.view.pose = ""
        self.view.show_pose(self.pose)
        self._trim()

    def _stop_transition(self) -> None:
        self._rev.stop()
        self._step = ""
        if self._movie is not None:
            self._movie.stop()
            self.view.setMovie(None)
            self._movie.deleteLater()
            self._movie = None

    # ------------------------------------------------------------------ botones de la nube
    def _later(self) -> None:
        self.bubble_open = False
        self.bubble.hide()
        self.show_state(AS.AssistantState("idle", time.time()))

    def _mute(self) -> None:
        if self.kind:
            AP.mute(self.shell.s, self.kind)
        self._later()

    def _seen(self) -> None:
        self.seen.emit()
        self._later()

    def suggest(self, kind: str, text: str, busy: bool = False) -> bool:
        """Saca una sugerencia si los frenos lo permiten (proactivo, no silenciada, sin trazo en curso, intervalo)."""
        if not AP.can_suggest(self.shell.s, kind, self.last_suggestion, busy):
            return False
        self.last_suggestion = time.time()
        self.show_state(AS.AssistantState("suggesting", time.time(), message=text), kind)
        return True

    # ------------------------------------------------------------------ sitio
    def _badge_px(self) -> int:
        return 9 if self.small else 15

    def _fold_bubble(self) -> None:
        """Sobre un lienzo la nube no se queda encima del dibujo: el aviso sigue en el distintivo, y un clic la abre."""
        if self.small and self.bubble.isVisible() and not self.bubble_open:
            self.bubble.hide()
            self._place()

    def _set_small(self, on: bool) -> None:
        side = self.tiny if on else self.big
        if on == self.small and side == self.side:
            return
        import icons
        self.small, self.side = on, side
        self.holder.setFixedSize(self.side, self.side)
        self.view.setGeometry(0, 0, self.side, self.side)
        self.view.h = self.side
        self._off = None
        if self._movie is None:
            self._loop()
        else:                               # a medias de un vídeo: sigue por donde va, al tamaño nuevo
            if not self._rev.isActive():
                self._scale_clip()
            self._trim()
        b = 15 if on else 26
        self.badge.setFixedSize(b, b)
        self.badge.setStyleSheet(f"border-radius: {b // 2}px;")
        self.badge.move(self.holder.width() - b, 0)
        if getattr(self, "_badge", None):
            self.badge.setPixmap(icons.pixmap(self._badge[0], self._badge_px(), self._badge[1]))
        self.view.setToolTip(self.mascot.name if on and self.mascot else "")
        self.layout().activate()

    def fit(self, big: int, home: tuple[int, int]) -> None:
        """Su tamaño y su sitio en reposo (los pone el marco nuevo)."""
        if (big, home) != (self.big, self.home):
            self.big, self.home = big, home
            if not self.small:
                self._set_small(False)

    # -------------------------------------------------------------- con el marco nuevo
    def perch(self, base: int, home: tuple[int, int]) -> None:
        """Con el marco nuevo: `base` px (por el tamaño elegido en Ajustes) de mascota a la vista, también sobre un lienzo, encima del grupo de abajo a la derecha."""
        new, self.base = not self.framed, base
        body = max(PERCH_MIN, round(base * AP.size_factor(self.shell.s)))
        self.framed, self.home = True, home
        self.view.sharp = True
        if new or body != self.body:
            self.body = body
            self.small, self.big = False, self._side_for(body)
            self.side = 0
            self._set_small(False)
        if not self._watch.isActive():
            self._watch.start()

    def unperch(self) -> None:
        if not self.framed:
            return
        self.framed = self.view.sharp = False
        self._watch.stop()
        self._step_aside(False)
        self.side = 0

    def _side_for(self, body: int) -> int:
        """El alto de la imagen para que la mascota (sin el aire de su imagen) mida `body`."""
        r = body_box(self.mascot, "idle")
        return round(body / max(0.5, r[3] - r[1])) if r else body

    def _box(self):
        """La parte de la imagen que ocupa ahora; en una transición, la de sus dos posturas."""
        got = [b for b in (body_box(self.mascot, k) for k in (self._step.split(">") if self._step else [self.pose])) if b]
        if not got:
            return 0.0, 0.0, 1.0, 1.0, 1.0
        return min(b[0] for b in got), min(b[1] for b in got), max(b[2] for b in got), max(b[3] for b in got), got[0][4]

    def _trim(self) -> None:
        """Con el marco nuevo ocupa lo que mide su dibujo en esa postura, no un cuadrado: ni sale cortada ni tapa de más. Al cambiar de
        ancho (el ordenador) se corre poco a poco hasta su sitio."""
        self._slide.stop()
        if not self.framed:
            self.view.setGeometry(0, 0, self.side, self.side)
            return
        r = self._box()
        full = round(self.side * r[4])
        x0, x1 = max(0.0, r[0] - 0.04), min(1.0, r[2] + (0.12 if "working" in self._step else 0.04))      # el destello con que sale y se va el ordenador
        wide = max(30, round((x1 - x0) * full))
        self._goal = (full, wide, -round(x0 * full) - wide)
        old, new = self._off, self._goal[2]
        if old is None or old == new or _reduced(self.shell.s) or not self.isVisible() or self.layout().itemAt(1).alignment() & Qt.AlignLeft:
            self._put(wide, new)
            return
        self._slide.setStartValue(old)
        self._slide.setEndValue(new)
        self._put(max(wide, -old), old)
        self._slide.start()

    def _slid(self, off) -> None:
        full, wide, new = self._goal
        self._put(wide if off == new else max(wide, -int(off)), int(off))

    def _put(self, wide: int, off: int) -> None:
        self._off = off
        if self.holder.width() != wide or self.holder.height() != self.side:
            self.holder.setFixedSize(wide, self.side)
            self.badge.move(wide - self.badge.width(), 0)
            self.layout().activate()
            if self.framed and self.isVisible():
                right = self.geometry().right()
                self.adjustSize()
                self.move(right + 1 - self.width(), self.y())
                self._cut()                  # con el bocadillo abierto no cambia de tamaño: el recorte se rehace igual
        self.view.setGeometry(off + wide, 0, self._goal[0], self.side)

    def _perch(self, p, seen: list) -> None:
        """Encima de su grupo. Lo que haya ahí (la barra del módulo, un panel, un botón) la sube o la corre de lado; solo si no cabe
        se encoge, y nunca por debajo de `PERCH_MIN`."""
        g = next((w for w in seen if w.property(BESIDE)), None)
        left = g is not None and g.property(BESIDE) == "right"
        boxes = [] if g is None else [QRect(g.mapTo(p, QPoint(0, 0)), g.size())]
        home = boxes[0] if boxes else QRect(p.width() - self.home[0] - 1, p.height() - self.home[1], 1, 1)
        for w in seen:
            if w.property(AVOID) or isinstance(w, CONTROLS):
                q = w.visibleRegion().boundingRect()
                if q.width() > 2 and q.height() > 2:
                    boxes.append(QRect(w.mapTo(p, q.topLeft()), q.size()))
        steps = [self.body] + [b for b in (PERCH_NARROW, 58, PERCH_MIN) if b < self.body]
        for body in steps:
            side = self._side_for(body)
            if side != self.side:
                self.big = side
                self._set_small(False)
            self.adjustSize()
            sz = self.holder.size() if self.bubble_open else self.sizeHint()      # abierto a propósito, el bocadillo no la mueve de su sitio
            at = self._seat(p, home, boxes, sz, left)
            if at is not None:
                break
        self._lean(left)
        if self.bubble_open:
            at = at if at is not None else QPoint(home.left() if left else home.right() + 1 - sz.width(), home.top() - sz.height())
            by = self._beside(p, at, sz, seen, left)
            if by:                                           # al lado del panel, apoyada en lo que haya allí debajo
                at = self._seat(p, home.translated(at.x() + by - (home.left() if left else home.right() + 1 - sz.width()), 0), boxes, sz, left) or at + QPoint(by, 0)
            self._hold(p, at, left)
            return
        self.resize(sz)
        self.move(at if at is not None else QPoint(*self._clear_of(p, QRect(home.right() - sz.width(), home.top() - sz.height(), sz.width(), sz.height()), seen)))
        self.raise_()

    def _beside(self, p, at: QPoint, one, seen: list, left: bool) -> int:
        """Cuánto hay que correrla para que el bocadillo quede al lado de un panel del módulo y no encima. 0 si no lo hay o no cabría.
        Se mira con un alto fijo: que la conversación crezca no la mueve."""
        w, h = self.bubble.width(), max(self.bubble.height(), ROOM)
        x = start = at.x() if left else at.x() + one.width() - w
        walls = [q for q in (QRect(b.mapTo(p, QPoint(0, 0)), b.size()) for b in seen if b.property(AVOID)) if q.height() > WALL]
        for q in sorted(walls, key=lambda q: q.left(), reverse=not left):
            if q.intersects(QRect(x, at.y() - h, w, h)):
                x = q.right() + 1 + GAP if left else q.left() - w - GAP
        return x - start if 0 <= x and x + w <= p.width() else 0

    def _hold(self, p, at: QPoint, left: bool = False) -> None:
        """La mascota en `at` y el bocadillo encima de ella, sin salirse de la ventana; el pico la señala."""
        self.adjustSize()
        sz, one = self.sizeHint(), self.holder.size()
        mid = one.width() // 2
        x = at.x() if left else at.x() + one.width() - sz.width()
        if x < 4 and not left:                               # pegada a la izquierda: crece hacia el otro lado
            left, x = True, at.x()
            self._lean(True)
        self.bubble.tail_left, self.bubble.tail_at = left, max(24, min(mid, 60))
        self.resize(sz)
        self.move(max(0, x), max(0, at.y() + one.height() - sz.height()))
        self.bubble.update()
        self.raise_()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._cut()

    def _cut(self) -> None:
        """A los lados de la mascota, debajo del bocadillo, se puede seguir pulsando lo que hay detrás."""
        if self.bubble.isVisible() and self.bubble.width() > self.holder.width():
            self.layout().activate()
            self.setMask(QRegion(self.bubble.geometry()).united(QRegion(self.holder.geometry())))
        else:
            self.clearMask()

    @staticmethod
    def _seat(p, home: QRect, boxes: list, sz, left: bool) -> QPoint | None:
        """El hueco más cercano a su grupo, apoyada en lo que tenga debajo. None si no lo hay a mano."""
        w, h = sz.width(), sz.height()
        x0 = home.left() if left else home.right() + 1 - w
        for off in range(0, max(1, p.width() * 3 // 5), 12):
            x = x0 + off if left else x0 - off
            if x < 0 or x + w > p.width():
                break
            col = [b for b in boxes if b.left() < x + w + 4 and b.right() > x - 4]
            y = home.top()
            for b in sorted(col, key=lambda b: -b.top()):        # sube lo justo por encima de las barras de abajo
                if b.height() < 110 and b.bottom() > y - h and b.top() < y and b.top() > home.top() - 90:
                    y = b.top()
            r = QRect(x - 4, y - h, w + 8, h - 2)
            if r.top() > 0 and not any(b.intersects(r) for b in col):
                return QPoint(x, y - h)
        return None

    def _zone(self, extra: int) -> QRect:
        return QRect(self.mapToGlobal(QPoint(0, 0)), self.size()).adjusted(-extra, -extra, extra, extra)

    def _look(self) -> None:
        """¿Se está trabajando cerca? Solo mira el puntero: ni filtra eventos ni toca lo que se dibuja."""
        if self.isVisible():
            menus = getattr(self.shell, "menus", None)
            pen = getattr(getattr(menus, "input", None), "active", "") == "pen"
            self._notice(QCursor.pos(), QGuiApplication.mouseButtons() != Qt.NoButton, time.monotonic(), pen)

    def _notice(self, at: QPoint, down: bool, now: float, pen: bool = False) -> None:
        m = self._hand
        inside = self._zone(FAR if self.away else NEAR).contains(at)
        if at != m["at"]:
            m["at"], m["moved"] = QPoint(at), now
            if pen and not inside:                         # el lápiz trabaja aunque no se vean sus pulsaciones
                m["worked"] = now
        if down and not m["down"]:
            m["own"] = not self.away and self._zone(0).contains(at)      # un clic tranquilo sobre ella es suyo
        m["down"] = down
        if down and not m["own"]:
            m["worked"] = now
        busy = now - m["worked"] < BUSY_S and m["worked"] > 0
        self._held = self.away or (down and not m["own"])                       # mientras se arrastra, toda la fluidez para el dibujo
        mv = self._movie if self._movie is not None and not self._rev.isActive() else self.view.movie
        if mv is not None and mv.state() != QMovie.NotRunning:
            mv.setPaused(self._held)
        if not self.away:
            if inside and busy and (down or not self.bubble.isVisible()) and not m["own"] and not self.chat.busy:
                self._step_aside(True)
        elif not down and (not inside or now - m["moved"] > REST_S):
            m["out"] = m["out"] or now
            if now - m["out"] > 0.4:
                m["worked"] = 0.0 if inside else m["worked"]
                self._step_aside(False)
        else:
            m["out"] = 0.0

    def _step_aside(self, on: bool) -> None:
        if on == self.away:
            return
        self.away = on
        self._hand["out"] = 0.0
        self.setAttribute(Qt.WA_TransparentForMouseEvents, on)
        fx = self.graphicsEffect()
        if fx is None:
            fx = QGraphicsOpacityEffect(self)
            self.setGraphicsEffect(fx)
        a = self._fade = QPropertyAnimation(fx, b"opacity", self)
        a.setDuration(0 if _reduced(self.shell.s) else 140)
        a.setStartValue(fx.opacity())
        a.setEndValue(0.0 if on else 1.0)
        if not on:
            a.finished.connect(lambda: None if self.away else self.setGraphicsEffect(None))      # a la vista, sin efecto: no cuesta nada
        a.start()

    def _over_canvas(self, p, seen: list) -> bool:
        """¿Caería encima de un lienzo a su tamaño normal?"""
        z = self.big
        x, y = self._clear_of(p, QRect(p.width() - z - self.home[0], p.height() - z - self.home[1], z, z), seen)
        r = QRect(x, y, z, z)
        for w in seen:
            if _is_canvas(w):
                g = w.visibleRegion().boundingRect()
                if QRect(w.mapTo(p, g.topLeft()), g.size()).intersects(r):
                    return True
        return False

    def _dock(self, p, seen: list) -> bool:
        """Encogida, en la barra de abajo y a la izquierda de sus botones. False si no hay barra o no cabe."""
        bar = next((w for w in seen if w.objectName() == DOCK), None)
        if bar is None:
            g = next((w for w in seen if w.property(BESIDE)), None)
            if g is None:
                return False
            at = g.mapTo(p, QPoint(0, 0))
            right = g.property(BESIDE) == "right"
            mid = at.y() + g.height() // 2                    # el sitio que deja la barra del módulo: nunca la roza
            boxes = [q for q in (QRect(w.mapTo(p, QPoint(0, 0)), w.size()) for w in seen if w.property(AVOID)) if q.top() < mid + SMALL and q.bottom() > mid - SMALL]
            if right:
                room = min([q.left() for q in boxes if q.left() > at.x() + g.width() - 1] or [p.width()]) - at.x() - g.width()
            else:
                room = at.x() - max([q.right() for q in boxes if q.right() < at.x() + 1] or [0])
            over = room < 18 + 18                             # ni la más pequeña: encima del grupo
            tiny = SMALL if over else min(SMALL, room - 18)
            if tiny != self.tiny:
                self.tiny = tiny
                self._set_small(True)
            self.adjustSize()
            sz = self.sizeHint()
            self.resize(sz)
            self._lean(right)
            sz = self.sizeHint()
            x = at.x() + g.width() + 10 if right else at.x() - sz.width() - 10
            y = at.y() + (g.height() + tiny) // 2 - sz.height()
            if over:
                x, y = (at.x() if right else at.x() + g.width() - sz.width()), at.y() - 4 - sz.height()
            self.move(max(0, x), max(0, y))
            self.raise_()
            return True
        if self.tiny != SMALL:                            # la barra de siempre: su tamaño de siempre
            self.tiny = SMALL
            self._set_small(True)
        kids = []
        for w in seen:
            if w.parentWidget() is bar:                  # de una etiqueta estirada cuenta su texto, no el hueco que ocupa
                wide = min(w.width(), w.sizeHint().width() if w.text() else 0) if isinstance(w, QLabel) else w.width()
                if wide:
                    kids.append(QRect(w.mapTo(p, QPoint(0, 0)), QSize(wide, w.height())))
        g = QRect(bar.mapTo(p, QPoint(0, 0)), bar.size())
        y = g.center().y() - SMALL // 2 + 1
        for x in range(g.right() - SMALL - 8, g.left(), -4):
            if not any(k.intersects(QRect(x - 8, y, SMALL + 16, SMALL)) for k in kids):
                self.adjustSize()
                sz = self.sizeHint()
                self.resize(sz)
                self.move(max(0, x + SMALL - sz.width()), max(0, y + SMALL - sz.height()))
                self.raise_()
                return True
        return False

    def _lean(self, left: bool) -> None:
        """La nube crece hacia la derecha si la mascota está a la derecha de su grupo (Lápiz)."""
        a = Qt.AlignLeft if left else Qt.AlignRight
        for w in (self.bubble, self.holder):
            self.layout().setAlignment(w, a)

    def _place(self) -> None:
        p = self.parentWidget()
        if p is None:
            return
        self._lean(False)
        seen = _on_screen(p)
        if self.framed:
            self._perch(p, seen)
            self._cut()
            return
        self._set_small(self._over_canvas(p, seen))
        if self.small and self._dock(p, seen):
            self._cut()
            return
        self.adjustSize()
        if self.bubble_open:                                 # abierto a propósito, el bocadillo no la mueve de su sitio
            one = self.holder.size()
            at = self._clear_of(p, QRect(p.width() - one.width() - self.home[0], p.height() - one.height() - self.home[1], one.width(), one.height()), seen)
            self._hold(p, QPoint(*at) + QPoint(self._beside(p, QPoint(*at), one, seen, False), 0))
            self._cut()
            return
        sz = self.sizeHint()
        self.resize(sz)
        x, y = p.width() - sz.width() - self.home[0], p.height() - sz.height() - self.home[1]
        x, y = self._clear_of(p, QRect(x, y, sz.width(), sz.height()), seen)
        self.move(max(0, x), max(0, y))
        self.raise_()

    @staticmethod
    def _clear_of(p, r: QRect, seen: list) -> tuple[int, int]:
        """Dónde no tapa nada de lo que un módulo marca con la propiedad AVOID. Un panel alto de un lado (Propiedades,
        Referencias, la ficha de Events) la aparta a su izquierda con 16 px de aire; un botón o una tarjeta de la
        esquina (como «Capas ▴» de Vector), la sube hasta quedar encima con 8 px."""
        x, y = r.x(), r.y()
        marked = [w for w in seen if w.property(AVOID)]
        tall = lambda g: g.height() > 2 * r.height() and g.height() > p.height() // 2   # noqa: E731
        boxes = [QRect(w.mapTo(p, QPoint(0, 0)), w.size()) for w in marked]
        for g in sorted((g for g in boxes if tall(g)), key=lambda g: -g.right()):   # de derecha a izquierda
            if g.intersects(QRect(x, y, r.width(), r.height())):
                x = g.left() - r.width() - 16
        for g in boxes:
            if not tall(g) and g.intersects(QRect(x, y, r.width(), r.height())):
                y = g.top() - r.height() - 8
        return Assistant._off_controls(p, QRect(x, y, r.width(), r.height()), boxes, seen)

    @staticmethod
    def _off_controls(p, r: QRect, marked: list, seen: list) -> tuple[int, int]:
        """Aunque el módulo no marque nada: ningún botón, deslizador ni casilla queda debajo. Si en su sitio hay uno, el
        hueco libre más cercano; si no hay ninguno (ventana muy pequeña), donde menos tapa."""
        boxes = []
        for w in seen:
            if isinstance(w, CONTROLS):
                g = w.visibleRegion().boundingRect()              # lo que se ve: sin lo que esconde un panel con barra
                if g.width() > 2 and g.height() > 2:
                    boxes.append(QRect(w.mapTo(p, g.topLeft()), g.size()))
        near = [g.adjusted(-6, -6, 6, 6) for g in boxes]
        over = lambda q: sum(i.width() * i.height() for i in (q.intersected(g) for g in near) if not i.isEmpty())  # noqa: E731
        if not over(r):
            return r.x(), r.y()
        near += marked
        spots = sorted(((r.x() - x) ** 2 + (r.y() - y) ** 2, x, y) for x in range(r.x(), -1, -16)
                       for y in range(p.height() - r.height() - 8, 0, -16))
        best = None
        for _d, x, y in spots:
            c = over(QRect(x, y, r.width(), r.height()))
            if not c:
                return x, y
            if best is None or c < best[0]:
                best = (c, x, y)
        return best[1:] if best else (r.x(), r.y())


def _is_canvas(w) -> bool:
    """Una zona de trabajo grande que se pinta sola (dibujo, foto, plancha, 3D): lo marcado manda; si no, por lo que es."""
    mark = w.property(CANVAS)
    if mark is not None:
        return bool(mark)
    if w.width() < 240 or w.height() < 180:
        return False
    if isinstance(w, QGraphicsView) or w.inherits("QOpenGLWidget"):
        return True
    if isinstance(w, QListView):                         # una rejilla de fotos
        return w.viewMode() == QListView.IconMode
    return w.layout() is None and not w.inherits("QAbstractScrollArea") and any(
        "paintEvent" in c.__dict__ for c in type(w).__mro__ if not c.__module__.startswith(("PySide6", "Shiboken")))


def _on_screen(p) -> list:
    """Lo que se ve de la ventana, sin la mascota. No entra en lo oculto: los otros módulos son miles de widgets."""
    out, todo = [], [p]
    while todo:
        for w in todo.pop().children():
            if isinstance(w, QWidget) and w.isVisible() and not w.isWindow() and not isinstance(w, Assistant):
                out.append(w)
                todo.append(w)
    return out


class _Follow(QObject):
    def __init__(self, a: Assistant):
        super().__init__(a)
        self.a = a

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Resize:
            self.a._place()
        return False


def refresh(shell) -> None:
    """Enseña u oculta la mascota según el modo y Ajustes › Asistente."""
    import ai_mode as AM
    a = getattr(shell, "assistant", None)
    if a is None:
        return
    on = AM.shows_assistant(AM.get(shell.s)) and MS.behavior(shell.s) != MS.HIDDEN
    orders = getattr(shell, "ai_orders", None)
    if orders is not None and orders.shown():     # en el encargo a la IA ya está en la conversación
        on = False
    if a.framed:
        a.perch(a.base, a.home)
    else:
        a.fit(round(SIZE * AP.size_factor(shell.s)), (24, 34))
    if on and a.mascot is not None and a.mascot.id != MS.chosen(shell.s):
        a.set_mascot(MS.chosen(shell.s))
    a.setVisible(on)
    if on:
        a._place()


def install(shell, cfg_dir: str = "") -> Assistant:
    a = Assistant(shell, cfg_dir)
    shell.assistant = a
    shell.installEventFilter(_Follow(a))
    t = QTimer(a)
    t.setInterval(PLACE_MS)
    t.timeout.connect(lambda: a.isVisible() and QGuiApplication.mouseButtons() == Qt.NoButton and a._place())   # nunca a mitad de un trazo
    t.start()
    try:
        import ai_mode_ui as AMU
        AMU.on_change(shell, lambda _m: refresh(shell))
    except Exception:
        pass
    refresh(shell)
    return a


def demo(shell) -> bool:
    """Recorre los estados de prueba con la mascota elegida (sin IA). Devuelve False si no se ve el asistente."""
    a = getattr(shell, "assistant", None)
    if a is None:
        return False
    import ai_mode as AM
    if not AM.shows_assistant(AM.get(shell.s)):
        import ai_mode_ui as AMU
        AMU.set_mode(shell, AM.HYBRID)
    a.show()
    sim = AS.Simulator()
    t = QTimer(a)

    def tick():
        st = sim.state()
        if st is None:
            t.stop()
            t.deleteLater()
            a.show_state(AS.AssistantState("idle", time.time()))
            refresh(shell)
            return
        if st.state != a.state.state or st.message != a.state.message:
            a.show_state(st, "demo")
    t.timeout.connect(tick)
    t.start(200)
    tick()
    return True

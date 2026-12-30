"""Las notas de la pista elegida, en el tiempo de la canción: el teclado a la izquierda, la rejilla, los acordes debajo y la fuerza de cada una. Y el
teclado grande para tocar (`Keys`). Solo pinta y dice lo que se pide; los cambios los hace la vista."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

import music.harmony as H
import music.model as M
import music.starts as MS
import music.synth as Y
import shell_buttons as B
import theme as T
from music.song_ui import Time, mix

BLACK = {1, 3, 6, 8, 10}
CHORDS, FORCE = 26, 54


def piano(black: bool) -> str:
    """Las teclas de un piano son las mismas de noche y de día: las blancas, claras, y las negras, oscuras."""
    return T.THEMES[T.NIGHT]["colors"]["SURFACE_3" if black else "FACE_1"]
KEYS = "awsedftgyhujkolpñ"                   # el teclado del ordenador, como un piano: de Do a Mi


class Notes(Time):
    def __init__(self, view):
        super().__init__(view)
        self.sel: list[str] = []
        self.items: list[dict] = []
        self.drag, self.held, self.last_len = None, None, M.BEAT // 2
        self.chord = 0                                        # el paso donde se está poniendo un acorde
        self.top = 84.0                                       # la nota más aguda que se ve
        self.setAccessibleName("Las notas de la pista")

    # ------------------------------------------------------------- qué se ve
    @property
    def track(self) -> dict | None:
        return self.view.the_track()

    def drums(self) -> bool:
        t = self.track
        return bool(t) and t.get("instrument") == M.DRUMS

    def rows(self) -> list[int]:
        """Las alturas, de arriba abajo."""
        return sorted(Y.KIT, key=lambda k: (k not in (36, 38, 39, 42, 46), -k)) if self.drums() else list(range(108, 20, -1))

    def row_h(self) -> float:
        if self.drums():
            return max(20.0, min(48.0, self.floor() / len(Y.KIT)))
        return 30.0 if self.touch() else 21.0

    def force_h(self) -> int:
        """La fila de la fuerza se quita cuando no hay alto para ver las notas (el teclado abierto en una pantalla baja)."""
        return FORCE if self.height() >= 270 else 0

    def floor(self) -> float:
        """Dónde acaba la rejilla."""
        return self.height() - CHORDS - self.force_h()

    def y(self, pitch: int) -> float:
        if self.drums():
            r = self.rows()
            return r.index(Y._piece(pitch)) * self.row_h()
        return (self.top - pitch) * self.row_h()

    def pitch(self, y: float) -> int:
        if self.drums():
            r = self.rows()
            return r[max(0, min(len(r) - 1, int(y // self.row_h())))]
        return max(21, min(108, int(self.top - y // self.row_h())))

    def lower(self, by: float) -> None:
        if not self.drums():
            self.top = max(21 + int(self.floor() / self.row_h()), min(108, self.top - round(by / 40)))
            self.update()

    def follow(self) -> None:
        """Otra pista: que se vean sus notas."""
        self.sel = []
        self.read()
        ps = [n["pitch"] for n in self.items if self.head <= self.x(n["at"]) <= self.width()] or [n["pitch"] for n in self.items]
        if ps and not self.drums():
            n = self.floor() / self.row_h()
            self.top = round((max(ps) + min(ps)) / 2 + n / 2)
            if self.top < max(ps):
                self.top = max(ps) + 1
        self.lower(0)

    def read(self) -> None:
        """Las notas de la pista, puestas en la canción; las vueltas de un bucle, como eco de la suya."""
        t, out = self.track, []
        for p in t["parts"] if t and t["kind"] == "notes" else ():
            k = M.turn(p)
            for r in range(0, p["len"], k):
                for n in p["notes"]:
                    if n["at"] < k and r + n["at"] < p["len"]:
                        out.append({"id": n["id"], "pid": p["id"], "at": p["start"] + r + n["at"], "len": min(n["len"], k - n["at"], p["len"] - r - n["at"]),
                                    "pitch": n["pitch"], "vel": n["vel"], "echo": r > 0})
        self.items = out
        there = {n["id"] for n in out}
        self.sel = [i for i in self.sel if i in there]
        self.update()

    def chosen(self) -> list[dict]:
        return [n for n in self.items if n["id"] in self.sel and not n["echo"]]

    def resizeEvent(self, e):
        if e.oldSize().width() <= 0 or self.scale <= .051:
            self.scale = (self.width() - self.head) / (8 * M.bar(self.doc))
        self.scroll(self.off)
        self.lower(0)

    def grid(self) -> int:
        return self.view.grid

    # ------------------------------------------------------------- ratón, dedo y lápiz
    def box(self, n: dict) -> QRectF:
        return QRectF(self.x(n["at"]) + 1, self.y(n["pitch"]) + 1.5, max(4.0, n["len"] * self.scale - 2), self.row_h() - 3)

    def note_at(self, q) -> dict | None:
        pad = 5 if self.touch() else 0
        return next((n for n in reversed(self.items) if self.box(n).adjusted(-pad, -pad, pad, pad).contains(QPointF(q))), None)

    def _editable(self) -> bool:
        t = self.track
        return bool(t) and t["kind"] == "notes"

    def mousePressEvent(self, e):
        self.view.setFocus()
        q = e.position()
        if not self._editable():
            if q.x() > self.head and e.button() == Qt.LeftButton:
                self.seeked.emit(M.snap(self.step(q.x()), M.BEAT))
            return
        if q.y() >= self.floor() + CHORDS:
            return self._press_force(q)
        if q.y() >= self.floor():
            if q.x() > self.head:
                b = M.bar(self.doc)
                c = next((c for c in self.doc["chords"] if c["start"] <= self.step(q.x()) < c["start"] + c["len"]), None)
                self.chord = c["start"] if c else int(self.step(q.x()) // b) * b
                self.view.show_page("chords")
                self.update()
            return
        if q.x() < self.head:
            self.held = self.pitch(q.y())
            self.view.note_on(self.held)
            return self.update()
        n = self.note_at(q)
        if e.button() == Qt.RightButton:
            if n:
                if n["id"] not in self.sel:
                    self.pick([n["id"]])
                self.view.notes_menu(e.globalPosition().toPoint())
            return
        if n:
            if e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier):
                self.pick([i for i in self.sel if i != n["id"]] if n["id"] in self.sel else [*self.sel, n["id"]])
            elif n["id"] not in self.sel:
                self.pick([n["id"]])
            r = self.box(n)
            edge = q.x() > r.right() - min(18 if self.touch() else 8, r.width() / 3)
            self.last_len = n["len"]
            self.drag = {"kind": "len" if edge else "move", "q": q, "n": n, "steps": 0, "tones": 0, "moved": False}
        elif self.view.tool == "pencil":
            self.add(q)
        else:
            if not e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier):
                self.pick([])
            self.drag = {"kind": "band", "q": q, "to": q, "was": list(self.sel), "moved": False}

    def add(self, q) -> None:
        g = self.grid()
        s = int(self.step(q.x()) // g) * g if g else round(self.step(q.x()))
        ids = self.view.add_note(s, max(self.last_len if not self.drums() else M.BEAT // 4, g or 1), self.pitch(q.y()))
        if ids:
            self.pick(ids)
            n = next(n for n in self.items if n["id"] == ids[0])
            self.drag = {"kind": "len", "q": q, "n": n, "steps": 0, "tones": 0, "moved": False}

    def pick(self, ids) -> None:
        self.sel = list(ids)
        self.view.notes_picked()
        self.update()

    def mouseMoveEvent(self, e):
        q, d = e.position(), self.drag
        if d is None:
            if self.held is not None and q.x() < self.head and self.pitch(q.y()) != self.held:      # deslizar por el teclado
                self.view.note_off(self.held)
                self.held = self.pitch(q.y())
                self.view.note_on(self.held)
                self.update()
                return
            n = self.note_at(q) if q.y() < self.floor() and q.x() > self.head else None
            edge = n and q.x() > self.box(n).right() - 8
            hand = q.x() < self.head and q.y() < self.floor() or q.x() > self.head and self.floor() <= q.y() < self.floor() + CHORDS
            self.setCursor(Qt.SizeHorCursor if edge else Qt.PointingHandCursor if n or hand else Qt.CrossCursor if self.view.tool == "pencil" and self._editable() else Qt.ArrowCursor)
            return
        if d["kind"] == "band":
            d["to"], d["moved"] = q, True
            r = QRectF(d["q"], q).normalized()
            self.sel = list(dict.fromkeys([*d["was"], *(n["id"] for n in self.items if r.intersects(self.box(n)))]))
            self.view.notes_picked()
            return self.update()
        if d["kind"] == "force":
            return self._force(q)
        g = self.grid()
        if not d["moved"] and (q - d["q"]).manhattanLength() < 5:
            return
        by = (q.x() - d["q"].x()) / self.scale
        if d["kind"] == "len":
            d["moved"] = True
            ln = M.snap(d["n"]["len"] + by, g) if g else round(d["n"]["len"] + by)
            self.last_len = max(g or M.BEAT // 16, ln)
            self.view.drag_notes_len(self.last_len)
        else:
            steps, tones = (M.snap(by, g) if g else round(by)), self.pitch(q.y()) - self.pitch(d["q"].y())
            if (steps, tones) != (d["steps"], d["tones"]):
                if tones != d["tones"]:
                    self.view.peek(d["n"]["pitch"] + tones)
                d.update(steps=steps, tones=tones, moved=True)
                self.view.drag_notes(steps, tones)

    def mouseReleaseEvent(self, _e):
        if self.held is not None:
            self.view.note_off(self.held)
            self.held = None
            self.update()
        d, self.drag = self.drag, None
        if d and d["moved"] and d["kind"] != "band":
            self.view.settle({"move": "Mover notas", "len": "Alargar o acortar notas", "force": "Fuerza de las notas"}[d["kind"]])
        self.update()

    def cancel_drag(self) -> bool:
        d, self.drag = self.drag, None
        if d and d["moved"] and d["kind"] != "band":
            self.view.ed.drop()
            return True
        return False

    def mouseDoubleClickEvent(self, e):
        q = e.position()
        if self._editable() and q.x() > self.head and q.y() < self.floor():
            n = self.note_at(q)
            if n:
                self.drag = None
                self.pick([n["id"]])
                self.view.remove_notes()
            else:
                self.add(q)
        else:
            self.mousePressEvent(e)

    def _press_force(self, q) -> None:
        """La fuerza se cambia arrastrando arriba y abajo en la barrita de su nota; con varias elegidas, todas."""
        near = min((n for n in self.items if not n["echo"]), key=lambda n: (abs(self.x(n["at"]) + 4 - q.x()), n["id"] not in self.sel), default=None)
        if near and abs(self.x(near["at"]) + 4 - q.x()) < (18 if self.touch() else 10):
            if near["id"] not in self.sel:
                self.pick([near["id"]])
            self.drag = {"kind": "force", "moved": False}
            self._force(q)

    def _force(self, q) -> None:
        self.drag["moved"] = True
        self.view.drag_force(max(1, min(127, round((self.height() - 6 - q.y()) / (FORCE - 14) * 127))))

    # ------------------------------------------------------------- pintar
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        t = self.track
        if t is None:
            return p.end()
        if t["kind"] == "audio":
            self._audio(p, t)
            return p.end()
        doc, w, h, floor = self.doc, self.width(), self.row_h(), self.floor()
        color, tone = MS.color(t), self.view.tone()
        key = H.key_of(doc["key"])
        inside = set(H.scale(key)) if key else set()
        p.setClipRect(QRectF(0, 0, w, floor))
        sounding = self.view.sounding()
        for pitch in self.rows():
            y = self.y(pitch)
            if y + h < 0 or y > floor:
                continue
            black = not self.drums() and pitch % 12 in BLACK
            p.fillRect(QRectF(self.head, y, w - self.head, h), QColor(T.SURFACE if black == (T.THEME["id"] == T.NIGHT) else T.SURFACE_2))
            p.setPen(QPen(QColor(T.LINE), 1))
            p.drawLine(QPointF(self.head, y + h), QPointF(w, y + h))
            self._key(p, pitch, y, h, black, pitch in sounding, tone, not key or pitch % 12 in inside)
        p.setClipRect(QRectF(self.head, 0, w - self.head, self.height()))
        b, pulse = M.bar(doc), M.BEAT * 4 // doc["unit"]
        fine = self.grid() if self.grid() and self.grid() * self.scale >= 7 else pulse if pulse * self.scale >= 7 else b
        s = int(self.step(self.head) // fine) * fine
        soft = mix(T.LINE, T.SURFACE_2, .55)
        while (x := self.x(s)) < w:
            p.setPen(QPen(QColor(T.EDGE) if s % b == 0 else QColor(T.LINE) if s % pulse == 0 else soft, 1))
            p.drawLine(QPointF(x, 0), QPointF(x, floor))
            s += fine
        p.setClipRect(QRectF(self.head, 0, w - self.head, floor))
        for part in t["parts"]:                                         # dónde hay trozo: una raya de su color arriba
            x0, x1 = self.x(part["start"]), self.x(M.part_end(doc, part))
            p.fillRect(QRectF(x0 + 1, 0, x1 - x0 - 2, 3), QColor(color))
        ink = QColor(B.tone_of(color))
        for n in self.items:
            r = self.box(n)
            if r.right() < self.head or r.x() > w or r.bottom() < 0 or r.y() > floor:
                continue
            on = n["id"] in self.sel
            c = QColor(T.TEXT_STRONG) if on else mix(ink.name(), T.SURFACE_2, .55 if n["echo"] else .32 * (1 - n["vel"] / 127))
            p.setPen(QPen(QColor(T.SURFACE), 1))
            p.setBrush(c)
            p.drawRoundedRect(r, 4, 4)
        d = self.drag
        if d and d["kind"] == "band" and d["moved"]:
            c = QColor(B.tone_of(tone))
            p.setPen(QPen(c, 1))
            c.setAlphaF(.15)
            p.setBrush(c)
            p.drawRect(QRectF(d["q"], d["to"]).normalized())
        if not self.items:
            self.label(p, QRectF(self.head, 0, w - self.head, floor), "Haz doble clic donde quieras una nota, o coge el lápiz y arrastra", T.TEXT_SOFT, 15, 500, Qt.AlignCenter)
        self._chords(p, floor, w, tone)
        if self.force_h():
            self._forces(p, floor + CHORDS, w, ink)
        p.setClipRect(QRectF(self.head, 0, w - self.head, self.height()))
        self.paint_time(p, 0, floor)
        p.end()

    def _key(self, p, pitch: int, y: float, h: float, black: bool, on: bool, tone: str, inside: bool) -> None:
        on = on or pitch == self.held
        fill = tone if on else T.SURFACE_3 if self.drums() else piano(black)
        r = QRectF(9, y + 1, (self.head - 22) * (.62 if black else 1), h - 2)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(fill))
        p.drawRoundedRect(r, 3, 3)
        if self.drums():
            self.label(p, r.adjusted(10, 0, -8, 0), Y.KIT[pitch][0], B.on_fill(tone) if on else T.TEXT, 13)
        elif not black:
            self.label(p, r.adjusted(0, 0, -9, 0), H.note_name(pitch), B.on_fill(fill), 12, 700 if inside else 400, Qt.AlignVCenter | Qt.AlignRight)

    def _chords(self, p, y: float, w: float, tone: str) -> None:
        p.setClipRect(QRectF(0, y, w, CHORDS))
        self.label(p, QRectF(12, y, self.head - 20, CHORDS), "Acordes", T.TEXT_SOFT, 13, 500)
        p.setClipRect(QRectF(self.head, y, w - self.head, CHORDS))
        ink = B.ink_of(tone)
        if self.view.open_page == "chords":
            x0, x1 = self.x(self.chord), self.x(self.chord + self.view.chord_len())
            p.setPen(QPen(QColor(B.tone_of(tone)), 1.5))
            p.setBrush(mix(tone, T.SURFACE, .82))
            p.drawRoundedRect(QRectF(x0 + 1.5, y + 2, x1 - x0 - 3, CHORDS - 4), 6, 6)
        for c in self.doc["chords"]:
            x0, x1 = self.x(c["start"]), self.x(c["start"] + c["len"])
            if x1 > self.head and x0 < w:
                self.label(p, QRectF(max(x0, self.head) + 7, y, max(8.0, x1 - max(x0, self.head) - 8), CHORDS), c["name"], ink, 14)
        if not self.doc["chords"]:
            self.label(p, QRectF(self.head + 8, y, w, CHORDS), "Pulsa aquí para poner los acordes de la canción", T.MUTED, 13, 500)

    def _forces(self, p, y: float, w: float, ink) -> None:
        p.setClipRect(QRectF(0, y, w, FORCE))
        self.label(p, QRectF(12, y, self.head - 20, FORCE), "Fuerza de cada nota", T.TEXT_SOFT, 13, 500)
        p.setClipRect(QRectF(self.head, y, w - self.head, FORCE))
        for on in (False, True):
            p.setPen(QPen(QColor(T.TEXT_STRONG) if on else ink, 5, Qt.SolidLine, Qt.RoundCap))
            for n in self.items:
                if (n["id"] in self.sel) == on and not n["echo"]:
                    x = self.x(n["at"]) + 4
                    if self.head <= x <= w:
                        p.drawLine(QPointF(x, self.height() - 7), QPointF(x, self.height() - 7 - n["vel"] / 127 * (FORCE - 14)))

    def _audio(self, p, t: dict) -> None:
        """Una pista de sonido: su onda, en grande."""
        w, h, b = self.width(), self.height() - 8, M.bar(self.doc)
        color = MS.color(t)
        self.label(p, QRectF(14, 0, self.head - 28, h), "El sonido, en su sitio de la canción", T.TEXT_SOFT, 13.5, 500, Qt.AlignVCenter | Qt.TextWordWrap)
        p.setClipRect(QRectF(self.head, 0, w - self.head, h))
        p.fillRect(QRectF(self.head, 0, w - self.head, h), QColor(T.SURFACE_2))
        k = int(self.step(self.head) // b)
        while (x := self.x(k * b)) < w:
            p.setPen(QPen(QColor(T.LINE), 1))
            p.drawLine(QPointF(x, 0), QPointF(x, h))
            self.label(p, QRectF(x + 6, 4, 60, 18), str(k + 1), T.MUTED, 12, 500)
            k += 1
        for part in t["parts"]:
            r = QRectF(self.x(part["start"]) + 1, 24, max(4.0, self.x(M.part_end(self.doc, part)) - self.x(part["start"]) - 2), h - 34)
            if r.right() > self.head and r.x() < w:
                p.setPen(QPen(QColor(T.TEXT_STRONG) if part["id"] == self.view.tl.sel else mix(color, T.SURFACE, .3), 1.5))
                p.setBrush(mix(color, T.SURFACE, .7))
                p.drawRoundedRect(r, 8, 8)
                self.view.tl.__class__._wave(self, p, r, part, QColor(B.tone_of(color)))
        self.paint_time(p, 0, h)


class Keys(QWidget):
    """El teclado para tocar, con el ratón, varios dedos o las letras del ordenador; con la batería, sus piezas."""
    on, off = Signal(int, int), Signal(int)                 # nota y fuerza; nota

    def __init__(self, view):
        super().__init__()
        self.view, self.octave = view, 4                    # Do4 a la izquierda de las letras
        self.held: dict = {}                                # quién (ratón, dedo o tecla) → nota
        self.setAttribute(Qt.WA_AcceptTouchEvents)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName("Teclado para tocar")
        self.setCursor(Qt.PointingHandCursor)

    def drums(self) -> bool:
        return (self.view.the_track() or {}).get("instrument") == M.DRUMS

    def boxes(self) -> list[tuple[int, QRectF, bool]]:
        """(nota, sitio, negra), las blancas primero."""
        w, h = self.width() - 18, self.height() - 10
        if self.drums():
            ps = [36, 38, 39, 42, 46, 45, 47, 50, 49, 51]
            k = w / len(ps)
            return [(p, QRectF(9 + i * k + 2, 4, k - 4, h), False) for i, p in enumerate(ps)]
        first = 12 * (self.octave + 1) - 12 * (1 if w >= 700 else 0)
        n = 4 if w >= 1100 else 3 if w >= 700 else 2
        whites = [p for p in range(first, first + 12 * n + 1) if p % 12 not in BLACK]
        k, out, black = w / len(whites), [], []
        for i, p in enumerate(whites):
            out.append((p, QRectF(9 + i * k + 1, 4, k - 2, h), False))
            if (p + 1) % 12 in BLACK and i < len(whites) - 1:
                black.append((p + 1, QRectF(9 + (i + 1) * k - k * .29, 4, k * .58, h * .6), True))
        return out + black

    def pitch_at(self, q) -> int | None:
        return next((p for p, r, _b in reversed(self.boxes()) if r.contains(QPointF(q))), None)

    def letters(self) -> dict[str, int]:
        if self.drums():
            return dict(zip("asdfghjkl", [36, 38, 39, 42, 46, 45, 47, 50, 49]))
        return {c: 12 * (self.octave + 1) + i for i, c in enumerate(KEYS)}

    def hold(self, who, pitch: int | None, vel: int = 100) -> None:
        was = self.held.pop(who, None)
        if was is not None and was != pitch:
            self.off.emit(was)
        if pitch is not None:
            self.held[who] = pitch
            if was != pitch:
                self.on.emit(pitch, vel)
        self.update()

    def release_all(self) -> None:
        for who in list(self.held):
            self.hold(who, None)

    def set_octave(self, n: int) -> None:
        self.release_all()
        self.octave = max(2, min(6, n))
        self.update()

    @staticmethod
    def force(r: QRectF, y: float) -> int:
        """Más abajo en la tecla, más fuerte."""
        return int(60 + 60 * max(0.0, min(1.0, (y - r.y()) / r.height())))

    def _hit(self, who, q) -> None:
        p = self.pitch_at(q)
        r = next((r for k, r, _b in self.boxes() if k == p), None)
        self.hold(who, p, self.force(r, q.y()) if r else 100)

    def event(self, e):
        if e.type() in (e.Type.TouchBegin, e.Type.TouchUpdate, e.Type.TouchEnd, e.Type.TouchCancel):
            for q in e.points():
                gone = q.state() == q.State.Released or e.type() == e.Type.TouchCancel
                self.hold(q.id(), None) if gone else self._hit(q.id(), q.position())
            e.accept()
            return True
        return super().event(e)

    def mousePressEvent(self, e):
        self.view.setFocus()
        if e.button() == Qt.LeftButton:
            self._hit("mouse", e.position())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self._hit("mouse", e.position())

    def mouseReleaseEvent(self, _e):
        self.hold("mouse", None)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        tone, down, drums = self.view.tone(), set(self.held.values()), self.drums()
        names = {v: k.upper() for k, v in self.letters().items()}
        for pitch, r, black in self.boxes():
            fill = tone if pitch in down else T.SURFACE_3 if drums else piano(black)
            p.setPen(QPen(QColor(T.EDGE), 1))
            p.setBrush(QColor(fill))
            p.drawPath(B.frame_path(r, 7, 8) if drums else B.frame_path(r, 5, 5))
            ink = B.on_fill(fill) if pitch in down else T.TEXT_STRONG if drums else piano(not black)
            p.setPen(QColor(ink))
            p.setFont(T.ui_font(T.UI_TEXT, 13, 600))
            if drums:
                p.drawText(r.adjusted(4, 6, -4, -26), Qt.AlignCenter | Qt.TextWordWrap, Y.KIT[pitch][0])
            elif pitch % 12 == 0:
                p.drawText(r.adjusted(0, 0, 0, -24), Qt.AlignHCenter | Qt.AlignBottom, H.note_name(pitch))
            if pitch in names:
                p.setFont(T.ui_font(T.UI_TEXT, 12, 500))
                p.drawText(r.adjusted(0, 0, 0, -6), Qt.AlignHCenter | Qt.AlignBottom, names[pitch])
        p.end()

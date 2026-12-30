"""PODCAST en la ventana de VIDEO (D-509, lámina `podcast`): la tercera parte del selector. Es el mismo vídeo, el mismo deshacer y el mismo guardar.

A la izquierda, las cámaras; en el centro, el plano de ese momento y, si nadie lo ha decidido, la propuesta; abajo, la voz de cada uno, quién habla y los
planos. «Al Editor» lo pasa a la línea de tiempo de siempre. El motor es `video.podcast`; aquí no se decide nada.

`Work` = leer, poner a la vez, escuchar y mezclar, en un hilo y sobre una copia: entra en el vídeo al acabar, en un solo paso, y cancelar no deja nada."""
from __future__ import annotations

import os
import uuid
from fractions import Fraction as F

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractButton, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

import qt_threads as QTH
import shell_buttons as B
import shell_frame as SF
import shell_inside as IN
import theme as T
import video.media as MD
import video.model as M
import video.ops as O
import video.podcast as P
import video.podcast_teams as PT
import video.sound as S
from sound_core import RATE
from video.stage import tint, veil
from video.store import STORE
from video.timeline import RULER, clock

HEAD, GAP = 140, 4
TALK, SHOT, LEAST, MOST = 26, 46, 24, 46              # alto de «Quién habla», de «Planos» y de cada voz
WIDE, ALL = "Plano general", "Todos juntos"           # la cámara y el micrófono que no son de nadie
PAGES = ("pcams", "pmics", "ptalk", "pquiet", "pshots")
MIX = "charla-"                                       # el sonido de la charla, junto a las voces grabadas del vídeo


def color(doc: dict, person: str) -> str:
    """El de cada persona, siempre el mismo; el general, violeta. El ámbar es de lo propuesto."""
    ids = [p["id"] for p in doc["podcast"]["people"]]
    return (T.ACCENT_HOVER, T.OK, T.TECH, T.CROSS_WARN, T.FACE_2)[ids.index(person) % 5] if person in ids else T.VIOLET_LIGHT


def css(tone: str) -> str:
    return f"""
QDoubleSpinBox {{ min-height: 32px; border: 1px solid {T.EDGE_HOVER}; border-radius: 9px; background: {T.SURFACE_3}; color: {T.TEXT_STRONG}; padding: 0 8px; font-size: 14px; }}
QDoubleSpinBox:focus {{ border-color: {tone}; }}
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0; border: 0; }}
"""


def cam_name(doc: dict, media: str) -> str:
    """«Ana», «General»; si alguien tiene varias cámaras, «Ana 2»."""
    cams = doc["podcast"]["cams"]
    c = next(c for c in cams if c["media"] == media)
    same = [x["media"] for x in cams if x["person"] == c["person"]]
    word = P.name_of(doc, c["person"]) if c["person"] else "General"
    return word if len(same) == 1 else f"{word} {same.index(media) + 1}"


def _sec(doc: dict, f: int) -> F:
    return f * M.frame_dur(doc)


# ------------------------------------------------------------------ el trabajo largo
class Work(QThread):
    """`rows` = [(«cam»|«mic», persona, ruta)] para empezar de nuevo; None = otra vez con lo que hay (`line` = poniéndolas a la vez también)."""
    told = Signal()

    def __init__(self, view, rows: list | None, line: bool = True):
        super().__init__(view)
        QTH.stop_at_exit(self)
        from sound_core.read_qt import ready
        ready()
        self.cfg, self.doc, self.rows, self.line = view.cfg, M.clone(view.doc), rows, line
        self.stage, self.progress, self.error, self.stop, self.bad = "Preparando", 0.0, "", False, []

    def cancel(self) -> None:
        self.stop = True

    def finish(self) -> None:
        self.stop = True
        self.wait()

    def _say(self, stage: str, a: float, b: float):
        def go(k: float = 0.0):
            now = a + (b - a) * min(1.0, k)
            if stage != self.stage or now - self.progress >= .01:
                self.stage, self.progress = stage, now
                self.told.emit()
        go()
        return go

    def run(self) -> None:
        import sound_core.many as Y
        import sound_core.read_qt as RQ
        try:
            self._go(RQ)
        except (Y.Cancelled, RQ.Cancelled, InterruptedError):
            self.stop = True
        except M.VideoError as e:
            self.error = str(e)
        except OSError as e:
            self.error = "No queda espacio en el disco para el sonido de la charla." if getattr(e, "errno", 0) == 28 else "No se ha podido leer uno de los archivos o guardar el sonido."
        except Exception as e:  # noqa: BLE001 - se dice en la ventana y el vídeo queda como estaba
            import errores
            errores.report(e, accion="podcast.preparar")
            self.error = "No se ha podido preparar la charla. El vídeo está como estaba."

    def _go(self, RQ) -> None:
        import wave
        from sound_core.files import SoundError
        doc, over = self.doc, lambda: self.stop
        if self.rows is not None:
            self._new(doc)
        pod, pcms = doc["podcast"], {}
        every = [doc["media"][m] for m in dict.fromkeys(s["media"] for s in pod["cams"] + pod["mics"])]
        for i, m in enumerate(every):
            say = self._say(f"Leyendo {i + 1} de {len(every)}", .45 * i / len(every), .45 * (i + 1) / len(every))
            try:
                p = RQ.decode(m["path"], self.cfg, say, over)
                n = os.path.getsize(p) // 4
                pcms[m["id"]] = np.memmap(p, np.int16, "r", shape=(n, 2)) if n else None
            except SoundError:
                pcms[m["id"]] = None

        def pcm(m):
            return pcms.get(m["id"])
        if self.line:
            self.bad = P.line_up(doc, pcm, self._say("Poniendo a la vez", .45, .72), over)
        self._say("Escuchando quién habla", .72, .8)
        P.listen(doc, pcm)
        if over():
            raise InterruptedError
        P.propose(doc)
        pod.pop("stale", None)
        old, pod["sound"] = pod["sound"], ""
        if any(x is not None for x in pcms.values()):
            folder = STORE.voice_dir(self.cfg, doc["id"])
            os.makedirs(folder, exist_ok=True)
            out = os.path.join(folder, f"{MIX}{uuid.uuid4().hex[:8]}.wav")
            try:
                P.mix(doc, pcm, out, self._say("Mezclando las voces", .8, 1), over)
                rec = MD.probe(out)
                with wave.open(out) as w:
                    rec["duration"] = F(w.getnframes(), RATE)
            except BaseException:
                if os.path.exists(out):
                    os.remove(out)
                raise
            pod["sound"] = O.add_media(doc, dict(rec, own=os.path.basename(out), name="Sonido de la charla"))
            if old and old not in {c.get("media") for t in doc["tracks"] for c in t["clips"]}:
                doc["media"].pop(old, None)

    def _new(self, doc: dict) -> None:
        was, got = doc.get("podcast"), {"cam": [], "mic": []}
        for i, (kind, person, path) in enumerate(self.rows):
            self._say(f"Mirando {i + 1} de {len(self.rows)}", 0, 0)
            if not os.path.isfile(path):
                raise M.VideoError(f"«{os.path.basename(path)}» ya no está ahí.")
            old = next((m for m in doc["media"].values() if os.path.normcase(m["path"]) == os.path.normcase(os.path.abspath(path))), None)
            if old is None or M.media_state(old) != "ok":
                from video.make_ui import look
                rec = look(path, self.cfg, lambda: self.stop)
                old = doc["media"][O.add_media(doc, rec)]
            if kind == "mic" and old["kind"] == "video" and not old.get("sound", True):
                raise M.VideoError(f"«{os.path.basename(path)}» no tiene sonido: no vale como micrófono.")
            got[kind].append((old["id"], person))
        pod = P.new(doc, got["cam"], got["mic"])
        if was:                                                       # lo que ya se había decidido a mano y sigue valiendo
            hand = {s["media"]: s for s in was["cams"] + was["mics"] if s.get("hand")}
            for s in pod["cams"] + pod["mics"]:
                h = hand.get(s["media"])
                if h and was["ref"] == pod["ref"]:
                    s.update(offset=h["offset"], drift=h["drift"], ok=True, why="", hand=True)
            cams = {c["media"] for c in pod["cams"]}
            if was["ref"] == pod["ref"]:
                pod["shots"] = [dict(s) for s in was["shots"] if s["state"] != P.PROPOSED and s["cam"] in cams]
                pod["quiet"] = [dict(q) for q in was["quiet"] if q["off"]]
            pod["sound"] = was["sound"]
            if was.get("built") is not None:
                pod["built"] = was["built"]


# ------------------------------------------------------------------ elegir los archivos
class Setup(QDialog):
    """Qué es cada archivo y de quién. `rows()` = lo que espera `Work`."""

    def __init__(self, view, rows: list[tuple[str, str, str]]):
        super().__init__(view)
        self.cfg, self.items = view.cfg, []
        self.setWindowTitle("Cámaras y micrófonos")
        self.resize(820, 560)
        self.setStyleSheet(f"QDialog {{ background: {T.SURFACE}; }}" + IN.css(view.TONE, view.mc.fc.mode or "mouse" if view.mc else "mouse")
                           + f"QPushButton#inMain:disabled {{ background: {T.SURFACE_3}; border-color: {T.SURFACE_3}; color: {T.MUTED}; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(12)
        h = QHBoxLayout()
        h.addWidget(IN.title("Di de quién es cada cámara y cada micrófono"), 1)
        h.addWidget(self._button("Añadir archivos…", self.pick))
        v.addLayout(h)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        w = QWidget()
        self.list = QVBoxLayout(w)
        self.list.setContentsMargins(0, 0, 8, 0)
        self.list.setSpacing(6)
        self.list.addStretch(1)
        self.scroll.setWidget(w)
        v.addWidget(self.scroll, 1)
        self.empty = IN.text("Trae los vídeos de cada cámara y, si tienes, el sonido de cada micrófono. Se graban por separado: aquí se ponen a la vez por lo que se oye.")
        v.addWidget(self.empty)
        h = QHBoxLayout()
        h.addWidget(IN.text("Equipo", wrap=False))
        self.team = QComboBox()
        self.team.setAccessibleName("Equipo guardado")
        self.team.setMinimumWidth(190)
        self.team.activated.connect(lambda _i: self.use_team())
        h.addWidget(self.team)
        self.b_keep = self._button("Guardar equipo…", self.keep_team, "Recuerda quién lleva cada cámara y cada micrófono, para la próxima charla")
        self.b_drop = self._button("Borrar equipo", self.drop_team)
        h.addWidget(self.b_keep)
        h.addWidget(self.b_drop)
        h.addStretch(1)
        v.addLayout(h)
        h = QHBoxLayout()
        self.note = IN.text("")
        h.addWidget(self.note, 1)
        h.addWidget(self._button("Cancelar", self.reject))
        self.go = self._button("Poner a la vez", self.accept)
        self.go.setObjectName("inMain")
        h.addWidget(self.go)
        v.addLayout(h)
        self._teams()
        for k, person, path in rows:
            self._row(k, person, path)
        self._count()

    def _button(self, text: str, fn, tip: str = "") -> QPushButton:
        b = QPushButton(text)
        b.setAutoDefault(False)
        b.setToolTip(tip)
        b.clicked.connect(lambda _=False: fn())
        return b

    def pick(self) -> None:
        exts = sorted({*MD.VIDEO_EXT, *MD.AUDIO_EXT})
        self.add(QFileDialog.getOpenFileNames(self, "Cámaras y micrófonos", "", f"Vídeo y sonido ({' '.join('*' + e for e in exts)})")[0])

    def add(self, paths: list[str]) -> None:
        have = {os.path.normcase(r["path"]) for r in self.items}
        for p in paths:
            kind = MD.kind_of(p)
            if kind in ("video", "audio") and os.path.normcase(p) not in have:
                self._row("cam" if kind == "video" else "mic", "", p)
                have.add(os.path.normcase(p))
        self._count()

    def _row(self, kind: str, person: str, path: str) -> None:
        w = QFrame()
        w.setObjectName("inCard")
        h = QHBoxLayout(w)
        h.setContentsMargins(12, 8, 8, 8)
        h.setSpacing(8)
        name = QLabel(os.path.basename(path))
        name.setToolTip(path)
        name.setMinimumWidth(60)
        name.setSizePolicy(name.sizePolicy().Policy.Ignored, name.sizePolicy().verticalPolicy())
        what, who = QComboBox(), QComboBox()
        if MD.kind_of(path) == "video":
            what.addItem("Cámara", "cam")
            what.addItem("Solo su sonido", "mic")
            what.setCurrentIndex(kind == "mic")
        else:
            what.addItem("Micrófono", "mic")
            what.setEnabled(False)
        what.setAccessibleName(f"Qué es {os.path.basename(path)}")
        what.setFixedWidth(150)
        who.setEditable(True)
        who.setInsertPolicy(QComboBox.NoInsert)
        who.setAccessibleName(f"De quién es {os.path.basename(path)}")
        who.setFixedWidth(210)
        it = {"path": path, "what": what, "who": who, "w": w}
        what.activated.connect(lambda _i: (self._names(), self._count()))
        who.editTextChanged.connect(lambda _t: self._count())
        who.lineEdit().editingFinished.connect(self._names)
        shut = self._button("×", lambda: self._drop(it))
        shut.setAccessibleName(f"Quitar {os.path.basename(path)}")
        shut.setFixedWidth(36)
        for x in (name, what, who, shut):
            h.addWidget(x, 1 if x is name else 0)
        self.items.append(it)
        self.list.insertWidget(self.list.count() - 1, w)
        it["person"] = person
        self._names()
        who.setCurrentText(person or self._none(it))

    def _none(self, it) -> str:
        return WIDE if it["what"].currentData() == "cam" else ALL

    def _drop(self, it) -> None:
        self.items.remove(it)
        it["w"].hide()
        it["w"].deleteLater()
        self._count()

    def who(self, it) -> str:
        t = it["who"].currentText().strip()
        return "" if t in (WIDE, ALL) else t

    def _names(self) -> None:
        """Lo que ofrece cada lista: los nombres ya escritos. Lo que pone se queda."""
        names = list(dict.fromkeys(x for x in (self.who(it) for it in self.items) if x))
        for it in self.items:
            now, box = self.who(it), it["who"]
            box.blockSignals(True)
            box.clear()
            box.addItems([self._none(it), *names])
            box.setCurrentText(now or self._none(it))
            box.blockSignals(False)

    def rows(self) -> list[tuple[str, str, str]]:
        return [(it["what"].currentData(), self.who(it), it["path"]) for it in self.items]

    def _count(self) -> None:
        rows = self.rows()
        cams, mics = sum(r[0] == "cam" for r in rows), sum(r[0] == "mic" for r in rows)
        known = any(r[1] for r in rows)
        self.empty.setVisible(not rows)
        self.go.setEnabled(cams > 0)
        self.b_keep.setEnabled(known)
        self.note.setText("Hace falta al menos una cámara." if not cams else
                          "Sin nombres se ponen a la vez, pero no se sabe quién habla." if not known else
                          f"{cams} {'cámara' if cams == 1 else 'cámaras'} y {mics} {'micrófono' if mics == 1 else 'micrófonos'}.")

    # ------------------------------------------------------------- equipos
    def _teams(self, now: str = "") -> None:
        self.teams = PT.load(self.cfg)
        self.team.clear()
        self.team.addItem("Elegir…" if self.teams else "Aún no hay ninguno")
        self.team.addItems([t["name"] for t in self.teams])
        self.team.setCurrentText(now) if now else self.team.setCurrentIndex(0)
        self.team.setEnabled(bool(self.teams))
        self.b_drop.setVisible(bool(self.teams))
        self.b_drop.setEnabled(self.team.currentIndex() > 0)

    def use_team(self) -> None:
        i = self.team.currentIndex() - 1
        self.b_drop.setEnabled(i >= 0)
        if i < 0:
            return
        got = PT.match(self.teams[i], [(r[0], r[2]) for r in self.rows()])
        for it, p in zip(self.items, got):
            if p is not None:
                it["who"].setCurrentText(p or self._none(it))
        self._names()
        self._count()

    def keep_team(self) -> None:
        now = self.team.currentText() if self.team.currentIndex() > 0 else ""
        name, ok = QInputDialog.getText(self, "Guardar equipo", "Nombre del equipo:", text=now)
        if ok and name.strip():
            try:
                PT.save(self.cfg, name, self.rows())
            except (M.VideoError, OSError) as e:
                self.note.setText(str(e) if isinstance(e, M.VideoError) else "No se ha podido guardar el equipo: comprueba el espacio del disco.")
                return
            self._teams(name.strip())

    def drop_team(self) -> None:
        name = self.team.currentText()
        if QMessageBox.question(self, "Equipos", f"¿Borrar el equipo «{name}»? Tus archivos no se tocan.") == QMessageBox.Yes:
            PT.delete(self.cfg, name)
            self._teams()


# ------------------------------------------------------------------ las cámaras
class Cam(QAbstractButton):
    """Una cámara en su momento: clic = ese plano es suyo."""

    def __init__(self, pod, media: str):
        super().__init__(pod.column)
        self.pod, self.media, self.im, self.where = pod, media, None, None
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(lambda _=False: pod.use_cam(media))

    def put(self, name: str, state: str, on: bool, offer: bool, tone: str, can: bool) -> None:
        self.name, self.state, self.on, self.offer, self.tone = name, state, on, offer, tone
        self.setEnabled(can)
        self.setAccessibleName(f"Cámara: {name}, {state}")
        self.setToolTip(f"Poner a {name} en este plano" if can else "Esta cámara no estaba grabando en este momento")
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        w, h = self.width(), self.height() - 25
        r = QRectF(1.5, 1.5, w - 3, h - 3)
        path = B.frame_path(r, 8, 11)
        p.fillPath(path, QColor(T.SURFACE_2))
        if self.im is not None:
            p.save()
            p.setClipPath(path)
            z = QSize(self.im.size()).scaled(int(r.width()) + 1, int(r.height()) + 1, Qt.KeepAspectRatioByExpanding)
            p.drawImage(QRectF(r.center().x() - z.width() / 2, r.center().y() - z.height() / 2, z.width(), z.height()), self.im)
            p.restore()
        if not self.isEnabled():
            p.fillPath(path, veil(T.BG, 170))
        edge = self.on or self.hasFocus() or self.underMouse()
        p.setPen(QPen(QColor(self.pod.v.TONE if self.on else T.TEXT_STRONG if edge else T.EDGE), 3 if self.on else 1.5 if edge else 1))
        p.drawPath(path)
        tag = "Se ve" if self.on else "Propuesta" if self.offer else ""
        if tag:
            p.setFont(T.ui_font(T.UI_TEXT, 13, 600))
            q = QRectF(9, 9, p.fontMetrics().horizontalAdvance(tag) + 16, 22)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(self.pod.v.TONE) if self.on else veil(T.BG, 225))
            p.drawRoundedRect(q, 11, 11)
            p.setPen(QColor(B.on_fill(self.pod.v.TONE) if self.on else T.WARN))
            p.drawText(q, Qt.AlignCenter, tag)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self.tone))
        p.drawEllipse(QPointF(6, h + 13), 5, 5)
        p.setFont(T.ui_font(T.UI_TEXT, 14, 400))
        p.setPen(QColor(T.TEXT_SOFT))
        sw = p.fontMetrics().horizontalAdvance(self.state)
        p.drawText(QRectF(w - sw - 1, h, sw + 1, 25), Qt.AlignVCenter, self.state)
        p.setFont(T.ui_font(T.UI_TEXT, 14, 600))
        p.setPen(QColor(T.TEXT_STRONG))
        room = w - sw - 26
        p.drawText(QRectF(17, h, room, 25), Qt.AlignVCenter, p.fontMetrics().elidedText(self.name, Qt.ElideRight, int(room)))
        p.end()


# ------------------------------------------------------------------ la línea de tiempo de la charla
class Line(QWidget):
    """La voz de cada uno, quién habla y los planos. El borde entre dos planos se arrastra; clic en cualquier sitio lleva ahí."""

    def __init__(self, pod):
        super().__init__(pod.v)
        self.pod, self.v = pod, pod.v
        self.scale, self.off, self.t, self.fitted, self.drag = 12.0, 0.0, F(0), True, None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.ClickFocus)
        self.setAccessibleName("Línea de tiempo de la charla")

    def length(self) -> float:
        return float(_sec(self.v.doc, P.length(self.v.doc))) if self.pod.has() else 0.0

    def wanted_height(self) -> int:
        return RULER + self._n() * (MOST + GAP) + TALK + GAP + SHOT + 6

    def _n(self) -> int:
        return max(1, len(self.voices()))

    def voices(self) -> list[tuple[str, dict]]:
        """(persona, su micrófono o su cámara); si no hay nombres, lo que oye a todos."""
        if not self.pod.has():
            return []
        pod = self.v.doc["podcast"]
        out = []
        for p in pod["people"]:
            s = next((s for s in pod["mics"] + pod["cams"] if s["person"] == p["id"] and s["ok"] and self.v.doc["media"][s["media"]].get("sound", True)), None)
            if s:
                out.append((p["id"], s))
        return out or [("", next((s for s in pod["mics"] if s["ok"]), next(c for c in pod["cams"] if c["media"] == pod["ref"])))]

    def rows(self) -> tuple[float, float, float]:
        """(alto de cada voz, y de «Quién habla», y de «Planos»)."""
        n = self._n()
        h = max(8.0, min(MOST, (self.height() - RULER - TALK - SHOT - GAP - 4) / n - GAP))
        y = RULER + n * (h + GAP)
        return h, y, y + TALK + GAP

    # ------------------------------------------------------------- escala
    def x(self, t) -> float:
        return HEAD + float(t) * self.scale - self.off

    def time(self, x: float) -> F:
        return max(F(0), M.near((x - HEAD + self.off) / self.scale))

    def frame(self, x: float) -> int:
        return int(self.time(x) * M.fps_of(self.v.doc))

    def fit(self) -> None:
        n = self.length()
        if n:
            self.scale = min(120.0, max(.02, (self.width() - HEAD - 16) / n))
        self.off, self.fitted = 0.0, True
        self.update()

    def zoom(self, k: float, x: float | None = None) -> None:
        x = max(HEAD, self.x(self.t)) if x is None else max(HEAD, x)
        t = (x - HEAD + self.off) / self.scale
        low = min(120.0, (self.width() - HEAD - 16) / max(1.0, self.length()))
        self.scale = min(300.0, max(low, self.scale * k))
        self.fitted = self.scale <= low
        self._scroll(t * self.scale + HEAD - x)

    def _scroll(self, off: float) -> None:
        self.off = max(0.0, min(off, max(0.0, self.length() * self.scale + HEAD + 16 - self.width())))
        self.update()

    def set_time(self, t, follow: bool) -> None:
        self.t = t
        if not self.drag and not HEAD <= self.x(t) <= self.width() - 16:
            self._scroll(float(t) * self.scale - (self.width() - HEAD) * (.15 if follow else .5))
        self.update()

    def resizeEvent(self, _e):
        self.fit() if self.fitted else self._scroll(self.off)

    # ------------------------------------------------------------- pintar
    def _word(self, p, r: QRectF, a: str, b: str = "", ink: str = "") -> None:
        room = int(min(r.right(), self.width()) - max(r.left(), HEAD)) - 14
        if room < 14:
            return
        x = max(r.left(), HEAD) + 8
        p.setFont(T.ui_font(T.UI_TEXT, 13, 600))
        p.setPen(QColor(T.TEXT_STRONG))
        p.drawText(QRectF(x, r.top() + (4 if b else 0), room, 18 if b else r.height()), Qt.AlignVCenter, p.fontMetrics().elidedText(a, Qt.ElideRight, room))
        if b:
            p.setFont(T.ui_font(T.UI_TEXT, 13))
            p.setPen(QColor(ink or T.TEXT_SOFT))
            p.drawText(QRectF(x, r.top() + 22, room, 18), Qt.AlignVCenter, p.fontMetrics().elidedText(b, Qt.ElideRight, room))

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.pod.has():
            p.end()
            return
        doc, pod, w = self.v.doc, self.v.doc["podcast"], self.width()
        d = float(M.frame_dur(doc))
        h, y1, y2 = self.rows()
        voices = self.voices()
        names = [(P.name_of(doc, i) if i else "Sonido", color(doc, i)) for i, _s in voices]
        for k, (name, tone) in enumerate(names):
            y = RULER + k * (h + GAP)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(tone))
            p.drawEllipse(QPointF(9, y + h / 2), 5, 5)
            p.setPen(QColor(T.TEXT_STRONG))
            p.setFont(T.ui_font(T.UI_TEXT, 14, 600))
            p.drawText(QRectF(20, y, HEAD - 28, h), Qt.AlignVCenter, p.fontMetrics().elidedText(name, Qt.ElideRight, HEAD - 28))
        p.setPen(QColor(T.TEXT_STRONG))
        p.setFont(T.ui_font(T.UI_TEXT, 14, 600))
        p.drawText(QRectF(4, y1, HEAD - 12, TALK), Qt.AlignVCenter, "Quién habla")
        p.drawText(QRectF(4, y2 + 3, HEAD - 12, 20), Qt.AlignVCenter, "Planos")
        n = sum(s["state"] == P.PROPOSED for s in pod["shots"])
        p.setFont(T.ui_font(T.UI_TEXT, 13))
        p.setPen(QColor(T.WARN if n else T.TEXT_SOFT))
        p.drawText(QRectF(4, y2 + 22, HEAD - 12, 20), Qt.AlignVCenter, (f"{n} propuesto" + "s" * (n != 1)) if n else "todos decididos")
        p.setClipRect(QRectF(HEAD, 0, w - HEAD, self.height()))
        step = next((s for s in (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1200) if s * self.scale >= 64), 3600)
        p.setFont(T.ui_font(T.UI_TEXT, 13, 500))
        s = int(max(0, self.off / self.scale) // step) * step
        while self.x(s) < w:
            p.setPen(QColor(T.EDGE))
            p.drawLine(QPointF(self.x(s), RULER - 6), QPointF(self.x(s), RULER - 1))
            p.setPen(QColor(T.TEXT_SOFT))
            if self.x(s) + 8 + p.fontMetrics().horizontalAdvance(clock(s)) <= w:
                p.drawText(QPointF(self.x(s) + 4, 16), clock(s))
            s += step
        for k, ((_i, slot), (_n, tone)) in enumerate(zip(voices, names)):
            self._wave(p, slot, QRectF(HEAD, RULER + k * (h + GAP), w - HEAD, h), tone)

        def box(a, b, y, hh):
            return QRectF(self.x(a * d), y, max(1.5, (b - a) * d * self.scale - 1.5), hh)
        for a, b, who in pod["talk"]:
            r = box(a, b, y1, TALK)
            if r.right() >= HEAD and r.left() <= w:
                p.fillPath(B.frame_path(r, 5, 0) if r.width() > 12 else _plain(r), tint(color(doc, who), .5) if who else tint(T.FACE_3, .5))
                self._word(p, r, P.name_of(doc, who) if who else "Varios")
        here = P.shot_at(doc, self.pod.frame())
        for i, s in enumerate(pod["shots"]):
            r = box(s["a"], s["b"], y2, SHOT)
            if r.right() < HEAD or r.left() > w:
                continue
            tone, new = color(doc, P._cam(doc, s["cam"])["person"]), s["state"] == P.PROPOSED
            path = B.frame_path(r, 6, 0) if r.width() > 14 else _plain(r)
            p.setBrush(Qt.NoBrush)
            p.fillPath(path, tint(tone, .22 if new else .5))
            if r.width() > 5:
                p.setPen(QPen(QColor(self.v.TONE), 2.5) if i == here else QPen(QColor(T.WARN), 1.5, Qt.DashLine) if new else QPen(QColor(T.EDGE_HOVER), 1))
                p.drawPath(path)
            self._word(p, r, cam_name(doc, s["cam"]), {P.PROPOSED: "propuesto", P.ACCEPTED: "✓ aceptado"}.get(s["state"], "✓ a mano"), T.WARN if new else "")
        for q in pod["quiet"]:                                       # encima de todo: lo que se quita se ve quitado
            r = QRectF(self.x(q["a"] * d), RULER, max(2.0, (q["b"] - q["a"]) * d * self.scale), y2 + SHOT - RULER)
            if r.right() < HEAD or r.left() > w:
                continue
            if q["off"]:
                p.fillRect(r, veil(T.BG, 190))
                p.setPen(QPen(QColor(T.DANGER_TEXT), 1.5))
                p.drawLine(r.bottomLeft(), r.topRight())
            else:
                p.fillRect(QRectF(r.left(), y1, r.width(), TALK), QColor(T.SURFACE_2))
                p.setPen(QPen(QColor(T.EDGE_HOVER), 1, Qt.DotLine))
                p.setBrush(Qt.NoBrush)
                p.drawRect(QRectF(r.left(), y1 + .5, r.width(), TALK - 1))
        x = self.x(self.t)
        p.setPen(QPen(QColor(T.TEXT_STRONG), 2))
        p.drawLine(QPointF(x, 6), QPointF(x, self.height()))
        p.setBrush(QColor(T.TEXT_STRONG))
        p.setPen(Qt.NoPen)
        p.drawPolygon([QPointF(x - 6, 2), QPointF(x + 6, 2), QPointF(x, 11)])
        p.end()

    def _wave(self, p, slot: dict, r: QRectF, tone: str) -> None:
        mid = r.center().y()
        w = self.v.sounds.peaks.get(self.v.doc["media"][slot["media"]]["path"])
        x1 = min(r.right(), self.x(self.length()))
        p.setPen(QPen(tint(tone, .5), 1))
        p.drawLine(QPointF(r.left(), mid), QPointF(max(r.left(), x1), mid))
        if w is None or not len(w) or x1 <= r.left() + 2:
            return
        px = np.arange(int(r.left()), int(x1) + 1)
        t = (px - HEAD + self.off) / self.scale
        i = (t * (1 + slot["drift"]) + slot["offset"]) * S.PEAKS
        good = (i[:-1] >= 0) & (i[:-1] < len(w))
        i = np.clip(i.astype(int), 0, len(w) - 1)
        got = np.minimum(1, np.sqrt(np.maximum.reduceat(w, i[:-1]) / max(.02, float(w.max())))) * good * (r.height() / 2 - 1)      # cada uno a su tamaño: se ve quién habla, no quién grabó más alto
        path = QPainterPath(QPointF(px[0], mid))
        for x, v in zip(px, got):
            path.lineTo(x, mid - v)
        for x, v in zip(px[-2::-1], got[::-1]):
            path.lineTo(x, mid + v)
        p.fillPath(path, QColor(tone))

    # ------------------------------------------------------------- ratón
    def edge(self, p) -> int:
        """El plano cuyo final está bajo el ratón; −1 = ninguno."""
        if not self.pod.has() or p.x() < HEAD or not self.rows()[2] <= p.y() <= self.rows()[2] + SHOT:
            return -1
        d, shots = float(M.frame_dur(self.v.doc)), self.v.doc["podcast"]["shots"]
        far = 12 if self.pod.touch() else 5
        got = [(abs(self.x(s["b"] * d) - p.x()), i) for i, s in enumerate(shots[:-1])]
        return min(got)[1] if got and min(got)[0] <= far else -1

    def quiet_at(self, p) -> int:
        if not self.pod.has() or p.x() < HEAD:
            return -1
        f = self.frame(p.x())
        return next((i for i, q in enumerate(self.v.doc["podcast"]["quiet"]) if q["a"] <= f < q["b"]), -1)

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton or not self.pod.has() or e.position().x() < HEAD:
            return
        i = self.edge(e.position())
        if i >= 0:
            self.drag = {"cut": i, "moved": False}
            return
        self.drag = {"cut": -1}
        self.v.player.seek(self.time(e.position().x()))

    def mouseMoveEvent(self, e):
        if self.drag is None:
            y1 = self.rows()[1]
            q = self.quiet_at(e.position()) if y1 <= e.position().y() < y1 + TALK else -1
            self.setCursor(Qt.SizeHorCursor if self.edge(e.position()) >= 0 else Qt.ArrowCursor)
            self.setToolTip("Silencio: doble clic para quitarlo o recuperarlo" if q >= 0 else "")
            return
        if self.drag["cut"] < 0:
            self.v.player.seek(self.time(e.position().x()))
            return
        self.drag["moved"] = True
        i, f = self.drag["cut"], self.frame(e.position().x())
        try:
            self.v.ed.preview(P.move_cut, i, f)
        except M.VideoError:
            pass                                                     # más allá esa cámara no grababa: se queda donde estaba

    def mouseReleaseEvent(self, _e):
        d, self.drag = self.drag, None
        if d and d["cut"] >= 0 and d["moved"]:
            self.v.ed.settle("Mover el cambio de plano")

    def cancel_drag(self) -> bool:
        d, self.drag = self.drag, None
        if d and d["cut"] >= 0:
            self.v.ed.drop()
            return True
        return False

    def mouseDoubleClickEvent(self, e):
        i = self.quiet_at(e.position())
        if i >= 0:
            self.pod.strike(i)

    def wheelEvent(self, e):
        n = e.angleDelta().y() or e.angleDelta().x()
        if e.modifiers() & Qt.ControlModifier:
            self.zoom(1.2 if n > 0 else 1 / 1.2, e.position().x())
        else:
            self._scroll(self.off - n)
        e.accept()


def _plain(r: QRectF) -> QPainterPath:
    q = QPainterPath()
    q.addRect(r)
    return q


# ------------------------------------------------------------------ todo junto
class Pod:
    def __init__(self, view, page, sec):
        self.v, self.work, self.cams, self._seen = view, None, {}, (None, None)
        self.line = Line(self)
        self.line.hide()
        view.line.layout().addWidget(self.line, 1)
        self.column = SF.Group(view, "Cámaras")
        self.column.hide()
        self.offer = SF.Group(view, "Plano propuesto")
        h = QHBoxLayout(self.offer)
        h.setContentsMargins(16, 0, 7, 0)
        h.setSpacing(8)
        self.l_offer = QLabel()
        self.b_yes = B.FrameButton("Aceptar", "", "Aceptar este plano (Intro)", weight=600)
        self.b_no = B.FrameButton("", "", "Quedarse con la cámara de antes")
        for b in (self.b_yes, self.b_no):
            b._color = view.TONE
            b._ink = B.ink_of(view.TONE)
        self.b_yes.set_on(True)
        self.b_yes.clicked.connect(lambda _=False: self.accept())
        self.b_no.clicked.connect(lambda _=False: self.refuse())
        h.addWidget(self.l_offer, 1)
        h.addWidget(self.b_yes)
        h.addWidget(self.b_no)
        self.offer.setFixedHeight(46)
        self.offer.hide()
        self.pics = QTimer(view)                                      # las cámaras, al parar de moverse
        self.pics.setSingleShot(True)
        self.pics.setInterval(160)
        self.pics.timeout.connect(self._ask)
        self._pages(page, sec)
        view._put_keys(view, {"Return": lambda: self.on() and self.accept(), "Enter": lambda: self.on() and self.accept(),
                              **{str(i + 1): (lambda i=i: self.on() and self._nth(i)) for i in range(9)}})

    # ------------------------------------------------------------- lo que hay
    def on(self) -> bool:
        return self.v.part == "pod"

    def has(self) -> bool:
        return bool(self.v.doc.get("podcast"))

    def touch(self) -> bool:
        return bool(self.v.mc) and self.v.mc.fc.mode == "touch"

    def seen(self) -> dict:
        """El vídeo que se ve en esta parte (`video.podcast.seen`), hecho una vez por cada cambio."""
        doc = self.v.doc
        if not self.has():
            return doc
        if self._seen[0] is not doc:
            self._seen = (doc, P.seen(doc))
        return self._seen[1]

    def frame(self) -> int:
        return M.frame_at(self.v.doc, self.v.player.t)

    def value(self, key: str) -> str:
        if not self.has():
            return ""
        doc, pod = self.v.doc, self.v.doc["podcast"]
        if key == "pcams":
            return str(len(pod["cams"]))
        if key == "pmics":
            return str(len(pod["mics"])) if pod["mics"] else "las cámaras"
        if key == "ptalk":
            f = self.frame()
            who = next((x for a, b, x in pod["talk"] if a <= f < b), None)
            return "" if who is None else P.name_of(doc, who) if who else "Varios"
        if key == "pquiet":
            return str(len(pod["quiet"]))
        if key == "pshots":
            n = sum(s["state"] == P.PROPOSED for s in pod["shots"])
            return (f"{n} propuesto" + "s" * (n != 1)) if n else "decididos"
        return {"": "", "ok": "al día", "old": "ha cambiado"}[P.built(doc)]

    def can(self, key: str) -> bool:
        return self.work is None if key == "pcams" else self.has() and (self.work is None or key != "pedit")

    # ------------------------------------------------------------- los paneles
    def _pages(self, page, sec) -> None:
        def say(lay) -> QLabel:
            q = QLabel()
            q.setObjectName("vSoft")
            q.setWordWrap(True)
            lay.addWidget(q)
            return q

        def push(lay, text, fn, tip="") -> QPushButton:
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False: fn())
            lay.addWidget(b)
            return b
        self.boxes, self.again, self.l_slots = {}, [], {}
        for key in ("pcams", "pmics"):
            p = page(key)
            self.l_slots[key] = say(p)
            self.boxes[key] = QVBoxLayout()
            self.boxes[key].setSpacing(8)
            p.addLayout(self.boxes[key])
            push(p, "Cambiar cámaras y micrófonos…", self.setup, "Añadir, quitar o decir de quién es cada archivo; y los equipos guardados")
            self.again.append(push(p, "Escuchar otra vez", lambda: self.start(None, False), "Vuelve a oír quién habla y a mezclar las voces, con las cámaras y los micrófonos donde están ahora"))
            p.addStretch(1)
        self.slots: dict[str, dict] = {}
        p = page("ptalk")
        self.l_talk = say(p)
        self.names = QVBoxLayout()
        p.addLayout(self.names)
        self.people: list[tuple[str, QLineEdit, QLabel]] = []
        p.addStretch(1)
        p = page("pquiet")
        self.l_quiet = say(p)
        self.b_all = push(p, "", lambda: self.strike(None))
        self.b_one = push(p, "", lambda: self.strike(self._quiet()))
        self.b_goto = push(p, "Ir al siguiente silencio", self.next_quiet)
        p.addStretch(1)
        p = page("pshots")
        self.l_shots = say(p)
        two = QHBoxLayout()
        two.setSpacing(6)
        self.b_here = push(two, "Aceptar este", lambda: self.accept(P.shot_at(self.v.doc, self.frame())))
        self.b_every = push(two, "Aceptar todos", self.accept_all)
        p.addLayout(two)
        self.b_ripe = push(p, "Volver a proponer", self.propose, "Lo aceptado y lo puesto a mano se queda")
        self.l_change = sec(p, "Desde aquí hasta el final del plano")
        self.changes = QGridLayout()
        self.changes.setSpacing(6)
        p.addLayout(self.changes)
        self.turns: dict[str, QPushButton] = {}
        p.addStretch(1)

    def _slot_card(self, key: str, s: dict) -> dict:
        w = QFrame()
        w.setObjectName("vCard")
        v = QVBoxLayout(w)
        v.setContentsMargins(11, 8, 11, 9)
        v.setSpacing(3)
        name, state, h = QLabel(), QLabel(), QHBoxLayout()
        name.setObjectName("vCardName")
        state.setObjectName("vSoft")
        state.setWordWrap(True)
        spin = QDoubleSpinBox()
        spin.setRange(-36000, 36000)
        spin.setDecimals(2)
        spin.setSingleStep(.04)
        spin.setSuffix(" s después")
        spin.setKeyboardTracking(False)
        spin.setMinimumHeight(32)
        spin.setFixedWidth(116)
        spin.wheelEvent = lambda e: e.ignore()
        spin.valueChanged.connect(lambda x, m=s["media"]: self._offset(m, -x))
        tip = "Cuánto después que la cámara que marca el tiempo. En negativo, antes"
        spin.setToolTip(tip)
        h.addWidget(QLabel("Empezó"), 1)
        h.addWidget(spin)
        v.addWidget(name)
        v.addWidget(state)
        v.addLayout(h)
        self.boxes[key].addWidget(w)
        return {"w": w, "name": name, "state": state, "spin": spin}

    def _offset(self, media: str, x: float) -> None:
        def go(doc):
            P.set_offset(doc, media, x)
            doc["podcast"]["stale"] = True
        self.v.act("Poner a la vez a mano", go)

    def _fill_slots(self, key: str) -> None:
        doc, pod = self.v.doc, self.v.doc["podcast"]
        rows = pod["cams" if key == "pcams" else "mics"]
        mine = {key + s["media"]: s for s in rows}
        for k in [k for k in self.slots if k.startswith(key) and k not in mine]:
            w = self.slots.pop(k)["w"]
            w.hide()
            w.deleteLater()
        for k, s in mine.items():
            c = self.slots.get(k) or self.slots.setdefault(k, self._slot_card(key, s))
            m = doc["media"][s["media"]]
            c["name"].setText(cam_name(doc, s["media"]) if key == "pcams" else P.name_of(doc, s["person"]) if s["person"] else ALL)
            ref = s["media"] == pod["ref"]
            c["state"].setText(f"{m['name']}\n" + ("Marca el tiempo de las demás." if ref else "✓ Puesta a mano" if s.get("hand") else "✓ A la vez por el sonido" if s["ok"]
                                                 else f"⚠ No se ha podido: {s['why'] or 'no suena igual que las demás'}."))
            c["spin"].setAccessibleName(f"Cuánto después empezó a grabar {m['name']}")
            for i in range(c["w"].layout().itemAt(2).layout().count()):
                c["w"].layout().itemAt(2).layout().itemAt(i).widget().setVisible(not ref)
            if not c["spin"].hasFocus() or abs(c["spin"].value() + s["offset"]) > .006:
                c["spin"].blockSignals(True)
                c["spin"].setValue(-s["offset"])
                c["spin"].blockSignals(False)
        lost = [s for s in rows if not s["ok"]]
        self.l_slots[key].setText("Sin micrófonos: se usa el sonido de las cámaras." if not rows else
                                  "Lo que no se ha podido poner a la vez no se usa hasta que escribas cuándo empezó." if lost else "")
        self.l_slots[key].setVisible(bool(self.l_slots[key].text()))
        for b in self.again:
            b.setVisible(bool(pod.get("stale")))
            b.setEnabled(self.work is None)

    def _fill_talk(self) -> None:
        doc, got = self.v.doc, P.said(self.v.doc)
        whole = sum(s for _i, s in got) or 1
        ids = [i for i, _s in got if i]
        if [x[0] for x in self.people] != ids:
            for _i, e, q in self.people:
                for w in (e, q):
                    w.hide()
                    w.deleteLater()
            self.people = []
            for i in ids:
                e, q = QLineEdit(), QLabel()
                e.setAccessibleName("Nombre")
                e.setToolTip("Cambiarle el nombre")
                e.setMinimumHeight(34)
                q.setObjectName("vSoft")
                e.editingFinished.connect(lambda i=i, e=e: self._rename(i, e))
                self.names.addWidget(e)
                self.names.addWidget(q)
                self.people.append((i, e, q))
        for i, e, q in self.people:
            s = dict(got)[i]
            if not e.hasFocus():
                e.setText(P.name_of(doc, i))
            q.setText(f"Habla {clock(s)} · {round(s / whole * 100)} %")
        many = dict(got)[""]
        self.l_talk.setText("Di de quién es cada micrófono y se sabrá quién habla." if not ids else
                            "Se sabe por el volumen de cada micrófono: no se guarda nada de las voces." + (f" Varios a la vez: {clock(many)}." if many >= 1 else ""))

    def _rename(self, i: str, e: QLineEdit) -> None:
        if self.has() and e.text().strip() != P.name_of(self.v.doc, i):
            self.v.act("Cambiar el nombre", P.rename, i, e.text())
            e.setText(P.name_of(self.v.doc, i))

    def _quiet(self) -> int:
        f = self.frame()
        return next((i for i, q in enumerate(self.v.doc["podcast"]["quiet"]) if q["a"] - 1 <= f < q["b"]), -1)

    def _fill_quiet(self) -> None:
        doc, qs = self.v.doc, self.v.doc["podcast"]["quiet"]
        off = [q for q in qs if q["off"]]
        gone = float(_sec(doc, sum(q["b"] - q["a"] for q in off)))
        self.l_quiet.setText("No hay silencios largos." if not qs else
                             f"{len(qs)} {'silencio' if len(qs) == 1 else 'silencios'} de más de {str(P.PAUSE).replace('.', ',')} s."
                             + (f" {len(off)} fuera: el vídeo dura {clock(gone, True)} menos." if off else " Lo grabado no cambia: se recuperan cuando quieras."))
        full = len(off) == len(qs)
        self.b_all.setText("Recuperar todos" if full else f"Quitar los silencios largos · {len(qs) - len(off)}")
        i = self._quiet()
        self.b_one.setText("Recuperar este" if i >= 0 and qs[i]["off"] else "Quitar solo este")
        self.b_one.setEnabled(i >= 0)
        for b in (self.b_all, self.b_one, self.b_goto):
            b.setVisible(bool(qs))

    def _fill_shots(self) -> None:
        doc, pod = self.v.doc, self.v.doc["podcast"]
        i, n = P.shot_at(doc, self.frame()), sum(s["state"] == P.PROPOSED for s in pod["shots"])
        self.l_shots.setText(f"{len(pod['shots'])} planos, {n} por decidir. «Al Editor» lleva también los propuestos." if n else f"{len(pod['shots'])} planos, todos decididos.")
        new = i >= 0 and pod["shots"][i]["state"] == P.PROPOSED
        self.b_here.setEnabled(new)
        self.b_every.setText(f"Todos · {n}" if n else "Todos")
        self.b_every.setEnabled(n > 0)
        cams = [c["media"] for c in pod["cams"]]
        if list(self.turns) != cams:
            for b in self.turns.values():
                b.hide()
                b.deleteLater()
            self.turns = {}
            for m in cams:
                b = QPushButton()
                b.setCheckable(True)
                b.clicked.connect(lambda _=False, m=m: self.from_here(m))
                self.changes.addWidget(b, len(self.turns) // 2, len(self.turns) % 2)
                self.turns[m] = b
        f = self.frame()
        for m, b in self.turns.items():
            b.setText(cam_name(doc, m))
            b.setChecked(i >= 0 and pod["shots"][i]["cam"] == m)
            b.setEnabled(i >= 0 and P.covers(doc, P._cam(doc, m), f, pod["shots"][i]["b"]))

    # ------------------------------------------------------------- al día
    def sync(self) -> None:
        """Todo cambio, y cada vez que se mueve el cursor."""
        v, on = self.v, self.on()
        if v.line.layout().indexOf(self.line) < 0:
            v.line.layout().addWidget(self.line, 1)
        self.line.setVisible(on)
        v.tl.setVisible(not on)
        shows = on and self.has()
        self.column.setVisible(shows)
        if not shows:
            self.offer.hide()
            return
        doc, pod, f = v.doc, v.doc["podcast"], self.frame()
        cams = [c["media"] for c in pod["cams"]]
        if list(self.cams) != cams:
            for b in self.cams.values():
                b.hide()
                b.deleteLater()
            self.cams = {m: Cam(self, m) for m in cams}
            for b in self.cams.values():
                b.show()
            self._lay_cams()
        i, k = P.shot_at(doc, f), P.next_offer(doc, f)
        now = pod["shots"][i] if i >= 0 else {"cam": pod["ref"], "a": f, "b": f + 1}
        who = next((x for a, b, x in pod["talk"] if a <= f < b), None)
        for m, b in self.cams.items():
            c = P._cam(doc, m)
            can = P.covers(doc, c, now["a"], now["b"])
            b.put(cam_name(doc, m), "no grababa" if not P.covers(doc, c, f, f + 1) else "general" if not c["person"] else "habla ahora" if c["person"] == who else "escucha",
                  now["cam"] == m, k >= 0 and k != i and pod["shots"][k]["cam"] == m, color(doc, c["person"]), can)
        self._offer(k, i)
        for key in PAGES:
            v.bt[key].set_value(self.value(key))
        self.fill()
        if not v.player.playing:
            self.pics.start()
        self.line.update()

    def fill(self) -> None:
        key = self.v.open_page
        if self.has() and key in PAGES:
            self._fill_slots(key) if key in self.l_slots else {"ptalk": self._fill_talk, "pquiet": self._fill_quiet, "pshots": self._fill_shots}[key]()

    def _offer(self, k: int, here: int) -> None:
        doc, shots = self.v.doc, self.v.doc["podcast"]["shots"]
        self.offer.setVisible(k >= 0 and not self.v.player.playing and self.work is None)
        if k < 0:
            return
        s, c = shots[k], P._cam(doc, shots[k]["cam"])
        self.k = k
        why = f"habla {P.name_of(doc, c['person'])}: su cámara" if c["person"] else "se ve a todos: el general"
        self.said = (f"Propuesta en {clock(_sec(doc, s['a']))}", why)
        prev = shots[k - 1]["cam"] if k else ""
        can = bool(prev) and prev != s["cam"] and P.covers(doc, P._cam(doc, prev), s["a"], s["b"])
        self.b_no.setVisible(can)
        if can:
            self.b_no.set_text(f"Seguir con {cam_name(doc, prev)}")
        self.place_offer()

    # ------------------------------------------------------------- colocar
    def width(self, room: int) -> int:
        """Lo que ocupa la columna de cámaras."""
        return 0 if not (self.on() and self.has()) or room < 520 else 236 if room >= 1100 else 176

    def lay(self, r) -> int:
        w = self.width(r.width())
        self.column.setVisible(w > 0)
        if not w:
            return 0
        self.column.setGeometry(r.x(), r.y(), w, r.height())
        self._lay_cams()
        return w + 14

    def _lay_cams(self) -> None:
        n, w, h = len(self.cams), self.column.width() - 20, self.column.height() - 16
        if not n or w < 20:
            return
        cols = 1
        while cols < 3 and h / -(-n // cols) < 80:                 # muchas cámaras: en dos o tres columnas antes que minúsculas
            cols += 1
        rows, cw = -(-n // cols), (w - (cols - 1) * 8) // cols
        ch = min((h - (rows - 1) * 6) // rows, cw * 9 // 16 + 25)
        for i, b in enumerate(self.cams.values()):
            b.setGeometry(10 + (i % cols) * (cw + 8), 9 + (i // cols) * (ch + 6), cw, ch)
        self.pics.start()

    def place_offer(self) -> None:
        """Al pie del vídeo, sin salirse."""
        if self.offer.isHidden():
            return
        g, lay = self.v.stage.geometry(), self.offer.layout()
        head, why = self.said
        fixed = sum(b.sizeHint().width() + 8 for b in (self.b_yes, self.b_no) if not b.isHidden()) + 26
        room = g.width() - 16 - fixed
        fm = self.l_offer.fontMetrics()
        text = next((t for t in (f"{head} · {why}", why[0].upper() + why[1:], head) if fm.horizontalAdvance(t) + 14 <= room), "")
        self.l_offer.setText(text)
        self.l_offer.setToolTip(f"{head} · {why}")
        lay.activate()
        w = min(g.width() - 8, fixed + fm.horizontalAdvance(text) + 14)
        self.offer.setGeometry(g.x() + (g.width() - w) // 2, g.bottom() - 46 - 10, w, 46)
        self.offer.raise_()

    # ------------------------------------------------------------- la imagen de cada cámara
    def _ask(self) -> None:
        v = self.v
        if not (self.on() and self.has()) or self.column.isHidden():
            return
        doc, f = v.doc, self.frame()
        d = M.frame_dur(doc)
        t = f * d
        for m, b in self.cams.items():
            c = P._cam(doc, m)
            if not P.covers(doc, c, f, f + 1):
                b.im = b.where = None
                b.update()
                continue
            pos = M.near(float(t) + c["offset"] + c["drift"] * float(t)) if m != doc["podcast"]["ref"] else t
            where = (f, float(pos), b.width())
            if b.where == where or b.width() < 20:
                continue
            b.where = where
            solo = dict(doc, podcast=None, tracks=[M.new_track("video", clips=[{"id": "cam", "media": m, "in": max(F(0), pos), "dur": d, "start": F(0), "volume": 1.0, "fade_in": F(0),
                                                                            "fade_out": F(0), "color": M.clean_color({}), "frame": {}}])])
            k, (fw, fh) = b.devicePixelRatioF(), M.FORMATS[doc["format"]]
            v.render.ask(solo, F(0), int(b.width() * k), max(2, int(b.width() * k * fh / fw)), ("cam", m), light=True)

    def got(self, media: str, im: QImage) -> None:
        if media in self.cams:
            self.cams[media].im = im
            self.cams[media].update()

    def moved(self, t) -> None:
        """El cursor se ha movido. Al reproducir, lo que está quitado se salta."""
        self.line.set_time(t, self.v.player.playing)
        if self.has() and self.on():
            f = self.frame()
            q = next((q for q in self.v.doc["podcast"]["quiet"] if q["off"] and q["a"] <= f < q["b"]), None)
            if q and self.v.player.playing:
                n = P.length(self.v.doc)
                if q["b"] >= n - 1:
                    self.v.player.stop()
                else:
                    QTimer.singleShot(0, lambda: self.v.player.playing and self.v.player.seek(_sec(self.v.doc, q["b"])))
        self.sync()

    # ------------------------------------------------------------- mandos
    def setup(self, paths: list[str] = ()) -> None:
        if self.work is not None:
            return
        d = Setup(self.v, self.rows())
        d.add(list(paths))
        if d.exec() == QDialog.Accepted:
            self.start(d.rows())
        d.deleteLater()

    def rows(self) -> list[tuple[str, str, str]]:
        if not self.has():
            return []
        doc, pod = self.v.doc, self.v.doc["podcast"]
        return [(k, P.name_of(doc, s["person"]) if s["person"] else "", doc["media"][s["media"]]["path"]) for k, ss in (("cam", pod["cams"]), ("mic", pod["mics"])) for s in ss]

    def start(self, rows: list | None, line: bool = True) -> None:
        if self.work is not None or rows is None and not self.has():
            return
        self.v.player.stop()
        w = self.work = Work(self.v, rows, line)
        w.told.connect(self.v._notices)
        w.finished.connect(lambda: self._done(w))
        w.start()
        self.v._sync()

    def notice(self) -> tuple | None:
        w = self.work
        return None if w is None else (f"{w.stage} · {round(w.progress * 100)} %", "Cancelar", w.cancel)

    def _done(self, w) -> None:
        if self.work is not w:
            return
        self.work = None
        v = self.v
        if not w.stop and not w.error and v.doc["id"] == w.doc["id"]:
            new = w.doc

            def put(doc):
                pod = M.clone(new)["podcast"]
                for m in {s["media"] for s in pod["cams"] + pod["mics"]} | ({pod["sound"]} - {""}):
                    doc["media"].setdefault(m, new["media"][m])
                doc["podcast"] = pod
                if not any(t["clips"] for t in doc["tracks"]):
                    doc["fps"] = new["fps"]
            v.act("Preparar la charla", put)
            if w.rows is not None:
                self.line.fit()
                v.player.seek(0)
            if w.bad:
                names = ", ".join(f"«{v.doc['media'][s['media']]['name']}»" for s in w.bad)
                v.say(f"⚠  No se {'ha' if len(w.bad) == 1 else 'han'} podido poner a la vez {names}: escribe cuándo empezó.", "Verlo",
                      lambda: v.show_page("pcams" if any(s["media"] in self.cams for s in w.bad) else "pmics"))
            else:
                n = sum(s["state"] == P.PROPOSED for s in v.doc["podcast"]["shots"])
                v.say(f"✓  Todo a la vez. {n} {'plano propuesto' if n == 1 else 'planos propuestos'}.")
        elif w.error and not w.stop:
            v.say("⚠  " + w.error)
        v._sync()
        w.deleteLater()

    def close(self) -> None:
        """Otro vídeo, o se cierra: lo que se estuviera preparando se deja, sin restos."""
        w, self.work = self.work, None
        if w is not None:
            w.finish()

    def accept(self, i: int | None = None) -> None:
        if not self.has() or self.work is not None:
            return
        i = P.next_offer(self.v.doc, self.frame()) if i is None else i
        if i >= 0 and self.v.doc["podcast"]["shots"][i]["state"] == P.PROPOSED:
            self.v.act("Aceptar el plano", P.accept, i)
            self.next()

    def next(self) -> None:
        """A la siguiente propuesta: decidir es darle a Intro."""
        k = P.next_offer(self.v.doc, self.frame())
        if k >= 0:
            self.v.player.seek(_sec(self.v.doc, self.v.doc["podcast"]["shots"][k]["a"]))

    def refuse(self) -> None:
        shots = self.v.doc["podcast"]["shots"]
        if 0 < self.k < len(shots):
            self.v.act("Seguir con la misma cámara", P.set_cam, self.k, shots[self.k - 1]["cam"])
            self.next()

    def accept_all(self) -> None:
        self.v.act("Aceptar todos los planos", P.accept)

    def propose(self) -> None:
        self.v.act("Volver a proponer", P.propose)

    def use_cam(self, media: str) -> None:
        i = P.shot_at(self.v.doc, self.frame())
        if i >= 0:
            self.v.act("Cambiar de cámara", P.set_cam, i, media)

    def _nth(self, i: int) -> None:
        if self.has() and i < len(self.cams) and list(self.cams.values())[i].isEnabled():
            self.use_cam(list(self.cams)[i])

    def from_here(self, media: str) -> None:
        f, i = self.frame(), P.shot_at(self.v.doc, self.frame())
        if i >= 0:
            self.v.act("Cambiar de cámara desde aquí", P.show, f, self.v.doc["podcast"]["shots"][i]["b"], media)

    def strike(self, i: int | None) -> None:
        qs = self.v.doc["podcast"]["quiet"]
        if i is None:
            off = not all(q["off"] for q in qs)
            self.v.act("Quitar los silencios" if off else "Recuperar los silencios", P.strike, None, off)
        elif 0 <= i < len(qs):
            self.v.act("Recuperar un silencio" if qs[i]["off"] else "Quitar un silencio", P.strike, i, not qs[i]["off"])

    def next_quiet(self) -> None:
        f, qs = self.frame(), self.v.doc["podcast"]["quiet"]
        q = next((q for q in qs if q["a"] > f), qs[0] if qs else None)
        if q:
            self.v.player.seek(_sec(self.v.doc, q["a"]))

    def to_editor(self, stay: bool = False) -> bool:
        """Los planos y el sonido, a la línea de tiempo. False = se ha dejado."""
        v = self.v
        if not self.has() or self.work is not None:
            return False
        state = P.built(v.doc)
        if state != "ok":
            if state and P.touched(v.doc) and QMessageBox.question(v, "Podcast", "En Montar has cambiado los planos que se llevaron. ¿Los cambio por los de ahora? "
                                                                  "Los títulos y la música se quedan. Se puede deshacer.") != QMessageBox.Yes:
                return False
            if v.act("Pasar al Editor", P.build) is None:
                return False
        if not stay:
            v.set_part("cut")
            v.tl.fit()
            v.say("✓  La charla está en Montar. Aquí puedes poner títulos y música." if state != "ok" else "Ya estaba en Montar.")
        return True


def sweep(cfg: str, doc: dict) -> None:
    """Las mezclas de antes que este vídeo ya no usa: se vuelven a hacer y ocupan mucho."""
    d = STORE.voice_dir(cfg, doc["id"])
    keep = {m.get("own") for m in doc["media"].values()}
    try:
        for n in os.listdir(d):
            if n.startswith(MIX) and n not in keep:
                os.remove(os.path.join(d, n))
    except OSError:
        pass

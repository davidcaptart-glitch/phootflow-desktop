"""La página Sonido del Editor: la cabecera de cada pista (`Head`), los medidores (`Vu`) y los paneles Grabar, Pistas, Limpiar y Nivel (`Pages`).

Todo pasa por `video.ops` (Ctrl+Z lo deshace) y nada cambia un archivo: la limpieza es una copia en la caché y el nivel se calcula al sacar el vídeo."""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QHBoxLayout, QInputDialog, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget)

import shell_buttons as B
import sound_core.clean as SC
import sound_core.levels as SL
import theme as T
import video.model as M
import video.ops as O
import video.sound as S
import video.voice as VO
from video.stage import reach

ROLE = (("voice", "Voz"), ("music", "Música"), ("ambient", "Sonido"))
LOW = -48.0                        # dB del principio del medidor
LEVELS = (("", "Tal como está", "Sin cambios. Solo se cuida que no cruja"),
          ("social", "Redes", "−14 LUFS: vídeos y música en internet"),
          ("voice", "Voz", "−16 LUFS: entrevistas y podcast"),
          ("tv", "Televisión", "−23 LUFS: la norma europea"))


def _db(v: float) -> str:
    return f"{v:.1f}".replace(".", ",").replace("-", "−")


class Vu(QWidget):
    """El nivel, en horizontal: del color del módulo, ámbar cerca del tope y rojo al llegar. La raya es el pico y se queda un momento."""

    def __init__(self, tone: str, name: str = "Nivel", two: bool = True):
        super().__init__()
        self.tone, self.two = tone, two
        self.v, self.top, self.hold = (0.0, 0.0), 0.0, 0
        self.setFixedHeight(10 if two else 8)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName(name)
        self.setToolTip("Cuánto suena. En rojo, se pasa")

    def put(self, v) -> None:
        v = tuple(max(a, b * .75) for a, b in zip(v, self.v)) if v else (0.0, 0.0)
        top = max(v)
        if top >= self.top or self.hold <= 0:
            self.top, self.hold = top, 24
        self.hold -= 1
        if v != self.v or top != self.top:
            self.v = v if max(v) > 1e-4 else (0.0, 0.0)
            self.update()

    def clear(self) -> None:
        self.v, self.top, self.hold = (0.0, 0.0), 0.0, 0
        self.update()

    def _x(self, v: float) -> float:
        return min(1.0, max(0.0, 1 - SL.db(v) / LOW)) * self.width()

    def paintEvent(self, _e):
        p = QPainter(self)
        n = 2 if self.two else 1
        h = (self.height() - (n - 1) * 2) / n
        mid, hot = self._x(SL.lin(-9)), self._x(SL.lin(-1))
        for i in range(n):
            y = i * (h + 2)
            p.fillRect(QRectF(0, y, self.width(), h), QColor(T.SURFACE_4))
            x = self._x(self.v[i] if self.two else max(self.v))
            for a, b, c in ((0, mid, self.tone), (mid, hot, T.WARN), (hot, self.width(), T.DANGER)):
                if x > a:
                    p.fillRect(QRectF(a, y, min(x, b) - a, h), QColor(c))
        if self.top > 1e-3:
            x = self._x(self.top)
            p.fillRect(QRectF(min(x, self.width() - 2), 0, 2, self.height()), QColor(T.DANGER if self.top >= .891 else T.TEXT_STRONG))
        p.end()


class Flag(QPushButton):
    """«Mudo» o «Solo»: pequeño, y encendido lleva el color y la palabra en negrita."""

    def __init__(self, word: str, tip: str, color: str):
        super().__init__(word)
        self.color = color
        self.setCheckable(True)
        self.setToolTip(tip)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def sizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 18, 26)

    minimumSizeHint = sizeHint

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on, r = self.isChecked(), QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(T.TEXT_STRONG if self.hasFocus() else self.color if on else T.EDGE_HOVER), 1.4 if self.hasFocus() else 1))
        p.setBrush(QColor(self.color if on else T.SURFACE_4 if self.underMouse() else T.SURFACE_3))
        p.drawPath(B.frame_path(r, 6, 5))
        p.setPen(QColor(B.INK if on else T.TEXT_SOFT))
        p.setFont(T.ui_font(T.UI_TEXT, 13, 700 if on else 500))
        p.drawText(self.rect(), Qt.AlignCenter, self.text())
        p.end()


class Head(QWidget):
    """La cabecera de una pista en la línea de tiempo: nombre, nivel, «Mudo» y «Solo». Clic = elegirla en «Pistas»; doble clic, su nombre."""

    def __init__(self, view, parent, tid: str):
        super().__init__(parent)
        self.v, self.tid = view, tid
        self.name = QLabel(self)
        self.vu = Vu(view.tone())
        self.vu.setParent(self)
        self.mute, self.solo = Flag("Mudo", "Que esta pista no suene", T.WARN), Flag("Solo", "Oír solo esta pista", T.OK)
        for b, k in ((self.mute, "mute"), (self.solo, "solo")):
            b.setParent(self)
            b.clicked.connect(lambda on, k=k: view.act({"mute": "Pista muda" if on else "Pista con sonido", "solo": "Solo esta pista" if on else "Todas las pistas"}[k],
                                                       O.set_track, self.tid, **{k: on}))
        self.setCursor(Qt.PointingHandCursor)

    def show_track(self, t: dict, name: str) -> None:
        self.full = name
        self.mute.setChecked(t["mute"])
        self.solo.setChecked(bool(t.get("solo")))
        self.setAccessibleName("Pista " + name)
        self.setToolTip(f"{name}. Doble clic, otro nombre")
        self.resizeEvent()
        self.update()

    def resizeEvent(self, _e=None):
        w, h = self.width(), self.height()
        bw = self.mute.sizeHint().width() + self.solo.sizeHint().width() + 4
        big = reach(self.v) > 1.5                       # con el dedo, a un lado y a todo lo alto
        tall = h >= 68 and not big
        room = w - 20 if tall else w - 26 - bw
        self.name.setGeometry(10, 6 if tall else 4, room, 22)
        self.name.setText(self.name.fontMetrics().elidedText(getattr(self, "full", ""), Qt.ElideRight, room))
        x, y = (10, 31) if tall else (w - 8 - bw, (h - 26) // 2)
        a, b, bh = self.mute.sizeHint().width(), self.solo.sizeHint().width(), 26
        if big:
            b = max(44, b)
            x, bh = w - 9 - a - 4 - b, min(48, h - 6)
            y = (h - bh) // 2
        for f, at, wide in ((self.mute, x, a), (self.solo, x + a + 4, b)):
            f.setStyleSheet("QPushButton { min-height: 0; min-width: 0; padding: 0; }" if big else "")
            f.setGeometry(at, y, wide, bh)
        self.vu.setGeometry(10, h - 16 if tall else h - 17, room, 10)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.v.sound.track == self.tid and self.v.open_page == "mix"
        p.setPen(QPen(QColor(self.v.tone() if on else T.EDGE), 1))
        p.setBrush(QColor(T.SURFACE_3))
        p.drawPath(B.frame_path(QRectF(self.rect()).adjusted(.5, .5, -4.5, -.5), 7, 8))
        if on:
            p.fillRect(QRectF(.5, 6, 4, self.height() - 12), QColor(self.v.tone()))
        p.end()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.v.sound.pick_track(self.tid)

    def mouseDoubleClickEvent(self, _e):
        self.v.sound.rename(self.tid)


class Strip(QFrame):
    """Una pista en «Pistas»: nombre, nivel, volumen y panorama."""

    def __init__(self, pages, tid: str):
        from video.room import Row
        super().__init__()
        v = pages.v
        self.tid = tid
        self.setObjectName("vCard")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(11, 8, 8, 9)
        lay.setSpacing(4)
        h = QHBoxLayout()
        h.setSpacing(4)
        self.name = QLabel()
        self.name.setObjectName("vCardName")
        self.name.setMinimumWidth(20)
        self.mute, self.solo = Flag("Mudo", "Que esta pista no suene", T.WARN), Flag("Solo", "Oír solo esta pista", T.OK)
        for b, k in ((self.mute, "mute"), (self.solo, "solo")):
            b.clicked.connect(lambda on, k=k: v.act({"mute": "Pista muda" if on else "Pista con sonido", "solo": "Solo esta pista" if on else "Todas las pistas"}[k],
                                                    O.set_track, tid, **{k: on}))
        h.addWidget(self.name, 1)
        h.addWidget(self.mute)
        h.addWidget(self.solo)
        lay.addLayout(h)
        self.vu = Vu(v.tone())
        lay.addWidget(self.vu)
        self.vol = Row("Volumen", 0, 200, 100, unit=lambda x: f"{x} %")
        self.pan = Row("Panorama", -100, 100, 0, unit=lambda x: "centro" if not x else f"{abs(x)} {'izq.' if x < 0 else 'der.'}")
        for r, k, label in ((self.vol, "volume", "Volumen de la pista"), (self.pan, "pan", "Panorama")):
            r.live.connect(lambda x, k=k: v._try(lambda: v.ed.preview(O.set_track, tid, **{k: x / 100})))
            r.done.connect(lambda label=label: v.ed.settle(label))
            lay.addWidget(r)

    def fill(self, t: dict, name: str, on: bool) -> None:
        self.name.setText(name)
        self.mute.setChecked(t["mute"])
        self.solo.setChecked(bool(t.get("solo")))
        self.vol.set(round(t["volume"] * 100))
        self.pan.set(round(t.get("pan", 0) * 100))
        if self.property("on") != on:
            self.setProperty("on", on)
            self.style().unpolish(self)
            self.style().polish(self)


def css(tone: str) -> str:
    return f"""
QFrame#vCard {{ background: {T.SURFACE_2}; border: 1px solid {T.EDGE}; border-radius: 11px; }}
QFrame#vCard[on="true"] {{ border-color: {tone}; }}
QFrame#vCard QLabel#vCardName {{ {T.ui_css(T.UI_TITLE)} font-size: 16px; font-weight: 600; }}
QWidget#mcPanel QLabel#vBig {{ {T.ui_css(T.UI_TITLE)} font-size: 30px; font-weight: 600; color: {T.TEXT_STRONG}; }}
QWidget#mcPanel QLabel#vWarn {{ color: {T.WARN}; font-size: 14px; }}
"""


class Pages:
    """Los paneles de Sonido, dentro de los de la vista (`page(clave)` da su columna y `row` un mando con deshacer)."""

    def __init__(self, view, page, sec):
        self.v, self.track, self.strips = view, "", {}
        self.voice = VO.Voice(view)
        self.voice.changed.connect(self.sync_voice)
        self.voice.changed.connect(view.voice_changed)
        self._record(page("record"), sec)
        self._mix(page("mix"), sec)
        self._clean(page("clean"), sec)
        self._level(page("level"), sec)
        self.beat = QTimer(view)
        self.beat.setInterval(50)
        self.beat.timeout.connect(self._meters)
        view.player.state.connect(lambda on: self.beat.start() if on else self._still())

    def _button(self, lay, text: str, fn, tip: str = "", check: bool = False) -> QPushButton:
        b = QPushButton(text)
        b.setToolTip(tip)
        b.setCheckable(check)
        b.clicked.connect(fn if check else lambda _=False: fn())
        lay.addWidget(b)
        return b

    def _soft(self, lay, text: str = "", name: str = "vSoft") -> QLabel:
        q = QLabel(text)
        q.setObjectName(name)
        q.setWordWrap(True)
        lay.addWidget(q)
        return q

    # ------------------------------------------------------------- grabar
    def _record(self, lay, sec) -> None:
        v, vo = self.v, self.voice
        self.dev = QComboBox()
        self.dev.setAccessibleName("Micrófono")
        self.dev.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.dev.setMinimumContentsLength(8)
        self.dev.activated.connect(self._device)
        lay.addWidget(self.dev)
        self.l_none = self._soft(lay, "No hay ningún micrófono. Conecta uno y vuelve a abrir este panel.", "vWarn")
        self.mic_vu = Vu(v.tone(), "Nivel del micrófono", two=False)
        self.mic_vu.setFixedHeight(12)
        lay.addSpacing(4)
        lay.addWidget(self.mic_vu)
        self.l_mic = self._soft(lay)
        self.b_rec = B.WordButton("Grabar", "", "", "Graba desde el cursor, viendo el vídeo", wide=True)
        _tone(self.b_rec, v.tone())
        self.b_rec.clicked.connect(lambda _=False: vo.stop() if vo.state in (VO.COUNTING, VO.RECORDING) else vo.record())
        lay.addWidget(self.b_rec)
        self.b_test = self._button(lay, "Probar el nivel", vo.test, "Abre el micrófono solo para ver cuánto suena. No guarda nada")
        sec(lay, "Cuenta atrás")
        h = QHBoxLayout()
        h.setSpacing(6)
        self.counts = {}
        for n, name in ((0, "No"), (3, "3 s"), (5, "5 s")):
            b = self.counts[n] = QPushButton(name)
            b.setCheckable(True)
            b.setAccessibleName(f"Cuenta atrás: {name}")
            b.clicked.connect(lambda _=False, n=n: (setattr(vo, "count", n), self.sync_voice()))
            h.addWidget(b, 1)
        lay.addLayout(h)
        self.hear = QCheckBox("Oír el vídeo mientras grabo")
        self.hear.setToolTip("Solo con cascos: con altavoces, el sonido del vídeo se cuela en la voz")
        self.hear.clicked.connect(lambda on: setattr(vo, "hear", on))
        lay.addWidget(self.hear)
        self.l_hear = self._soft(lay, "Solo con cascos: si no, se cuela en la voz.")
        self.takes_box = QWidget()
        q = QVBoxLayout(self.takes_box)
        q.setContentsMargins(0, 0, 0, 0)
        q.setSpacing(6)
        sec(q, "Tomas de esta voz")
        self.takes_lay = QVBoxLayout()
        self.takes_lay.setSpacing(4)
        q.addLayout(self.takes_lay)
        self.b_again = self._button(q, "Grabar otra toma", lambda: vo.record(v.tl.sel), "Desde donde empieza esta. Las demás se guardan")
        lay.addWidget(self.takes_box)
        self._soft(lay, "Se guarda en la carpeta de este vídeo y no sale de tu equipo.")
        lay.addStretch(1)
        self._takes = None

    def find_mics(self) -> None:
        """Qué micrófonos hay (sin abrir ninguno)."""
        try:
            got = self.voice.devices()
        except Exception:  # noqa: BLE001 - un sistema sin sonido
            got = []
        self.dev.clear()
        for k, name in got:
            self.dev.addItem(name, k)
        i = self.dev.findData(self.voice.device)
        self.dev.setCurrentIndex(max(0, i))
        self.voice.device = self.dev.currentData() or ""
        self.dev.setVisible(bool(got))
        self.l_none.setVisible(not got)
        self.sync_voice()

    def _device(self, _i) -> None:
        self.voice.device = self.dev.currentData() or ""
        if self.voice.state == VO.TESTING:                 # se cambia mientras se prueba: se abre el nuevo
            self.voice.close()
            self.voice.test()

    def sync_voice(self) -> None:
        vo, any_ = self.voice, self.dev.count() > 0
        busy = vo.state in (VO.COUNTING, VO.RECORDING)
        self.mic_vu.put((vo.level, vo.level)) if vo.state != VO.CLOSED else self.mic_vu.clear()
        self.l_mic.setText("El micrófono está cerrado." if vo.state == VO.CLOSED else "Demasiado fuerte: aléjate o baja el micrófono." if vo.level >= .98 else
                           "Habla como vas a grabar: que llegue a la zona ámbar solo a ratos." if vo.state == VO.TESTING else "Grabando." if vo.state == VO.RECORDING else "Prepárate.")
        self.b_test.setText("Cerrar el micrófono" if vo.state == VO.TESTING else "Probar el nivel")
        self.b_test.setEnabled(any_ and not busy)
        self.dev.setEnabled(not busy)
        for n, b in self.counts.items():
            b.setChecked(n == vo.count)
            b.setEnabled(not busy)
        self.b_rec.set_word("Parar" if busy else "Grabar")
        self.b_rec.set_value(f"{vo.left}" if vo.state == VO.COUNTING else _clock(vo.seconds) if vo.state == VO.RECORDING else "")
        self.b_rec.set_on(True)
        self.b_rec.setEnabled(any_)
        self.b_again.setEnabled(any_ and not busy)

    def _fill_takes(self, c) -> None:
        got = VO.takes(self.v.doc, c)
        self.takes_box.setVisible(bool(got))
        now = (c["id"], c["media"], [g[0] for g in got]) if got else None
        if now == self._takes:
            return
        self._takes = now
        _empty(self.takes_lay)
        for mid, name, dur in got:
            h = QHBoxLayout()
            h.setSpacing(4)
            on = mid == c["media"]
            b = QPushButton(f"{'✓  ' if on else ''}{name} · {_clock(float(dur))}")
            b.setCheckable(True)
            b.setChecked(on)
            b.setToolTip("Esta es la que se oye" if on else "Quedarse con esta")
            b.clicked.connect(lambda _=False, m=mid: self.v.act("Elegir toma", O.use_take, c["id"], m) or self._again())
            h.addWidget(b, 1)
            if not on:
                x = QPushButton("×")
                x.setObjectName("mcSmall")
                x.setAccessibleName(f"Quitar {name} de la lista")
                x.setToolTip("Quitarla de la lista. El archivo sigue en la carpeta del vídeo")
                x.clicked.connect(lambda _=False, m=mid: self.v.act("Quitar la toma", O.drop_take, c["id"], m))
                h.addWidget(x)
            self.takes_lay.addLayout(h)

    def _again(self) -> None:
        self._takes = None
        self.fill()

    # ------------------------------------------------------------- pistas
    def _mix(self, lay, sec) -> None:
        h = QHBoxLayout()
        q = QLabel("Todo junto")
        q.setObjectName("vNum")
        self.l_top = QLabel()
        self.l_top.setObjectName("vSoft")
        h.addWidget(q, 1)
        h.addWidget(self.l_top)
        lay.addLayout(h)
        self.vu = Vu(self.v.tone(), "Nivel de todo junto")
        self.vu.setFixedHeight(14)
        lay.addWidget(self.vu)
        lay.addSpacing(6)
        self.strip_lay = QVBoxLayout()
        self.strip_lay.setSpacing(8)
        lay.addLayout(self.strip_lay)
        self._soft(lay, "Arrastra un sonido hacia arriba o hacia abajo para cambiarlo de pista.")
        lay.addStretch(1)
        self.high = 0.0

    def pick_track(self, tid: str) -> None:
        self.track = tid
        self.v.show_page("mix")
        s = self.strips.get(tid)
        if s is not None and self.v.mc is not None:
            self.v.mc.scroll.ensureWidgetVisible(s)

    def rename(self, tid: str) -> None:
        now = O.track_names(self.v.doc).get(tid, "")
        name, ok = QInputDialog.getText(self.v, "Nombre de la pista", "Nombre:", text=now)
        if ok:
            self.v.act("Nombre de la pista", O.set_track, tid, name=name)

    def _fill_strips(self) -> None:
        doc = self.v.doc
        ts = [t for t in doc["tracks"] if t["kind"] != "title" and t["clips"]]
        if list(self.strips) != [t["id"] for t in ts]:
            _empty(self.strip_lay)
            self.strips = {}
            for t in ts:
                s = self.strips[t["id"]] = Strip(self, t["id"])
                self.strip_lay.addWidget(s)
        names = O.track_names(doc)
        for t in ts:
            self.strips[t["id"]].fill(t, names[t["id"]], t["id"] == self.track)

    def _meters(self) -> None:
        v = self.v
        if v.part != "sound" and v.open_page != "mix":
            return
        p = v.player
        got = {} if p.quiet else p.mix.levels(v.doc, S.at(p.now()), S.RATE // 20)
        for k, h in v.tl.heads.items():
            h.vu.put(got.get(k, (0.0, 0.0)))
        for k, s in self.strips.items():
            s.vu.put(got.get(k, (0.0, 0.0)))
        all_ = got.get("", (0.0, 0.0))
        self.vu.put(all_)
        self.high = max(self.high, *all_)
        self.l_top.setText("" if self.high < 1e-3 else f"pico {_db(SL.db(self.high))} dB")

    def _still(self) -> None:
        self.beat.stop()
        self.high = 0.0
        for w in (self.vu, *(h.vu for h in self.v.tl.heads.values()), *(s.vu for s in self.strips.values())):
            w.clear()

    # ------------------------------------------------------------- limpiar
    def _clean(self, lay, sec) -> None:
        from video.room import Row
        v = self.v
        self.b_fix = B.WordButton("Arreglar la voz", "", "", "Quita ruido y graves, iguala y aclara, de una vez", wide=True)
        _tone(self.b_fix, v.tone())
        self.b_fix.clicked.connect(lambda _=False: self._fix())
        lay.addWidget(self.b_fix)
        self.b_before = self._button(lay, "Oír el antes", self.before, "Para comparar: sin limpiar ni igualar. No cambia nada", check=True)
        self.l_clean = self._soft(lay)
        self.rows = {}
        for k, name, label in (("noise", "Quitar ruido", "Quitar ruido"), ("even", "Igualar la voz", "Igualar la voz"), ("voice", "Aclarar la voz", "Aclarar la voz")):
            r = self.rows[k] = Row(name, 0, 100, 0, unit=lambda x: f"{x}" if x else "no")
            r.live.connect(lambda x, k=k: v._try(lambda: v.ed.preview(O.set_clean, [v.tl.sel], **{k: x})))
            r.done.connect(lambda label=label: v.ed.settle(label))
            lay.addWidget(r)
        self.low = QCheckBox("Cortar los graves")
        self.low.setToolTip("Viento, golpes en la mesa y tráfico, por debajo de 80 Hz")
        self.low.clicked.connect(lambda on: v.act("Cortar los graves", O.set_clean, [v.tl.sel], rumble=SC.RUMBLE if on else 0))
        lay.addWidget(self.low)
        self.b_none = self._button(lay, "Dejarlo como estaba", lambda: v.act("Quitar la limpieza", O.set_clean, [v.tl.sel], **SC.OFF))
        sec(lay, "Entre trozos")
        self.b_alike = self._button(lay, "Igualar el volumen", self.alike, "Que unos no suenen más fuerte que otros. No cambia los archivos")
        self.b_unlike = self._button(lay, "Quitar el igualado", lambda: v.act("Quitar el igualado", O.set_even, {i: 1.0 for i in self._evened()}))
        self.l_alike = self._soft(lay)
        self._soft(lay, "Quita el ruido seguido: ventilador, soplido o zumbido. El eco y la gente hablando detrás se quedan.")
        lay.addStretch(1)

    def _fix(self) -> None:
        on = self.picked().get("clean") and all(self.picked()["clean"][k] == x for k, x in SC.FIX.items())
        self.v.act("Quitar la limpieza" if on else "Arreglar la voz", O.set_clean, [self.v.tl.sel], **(SC.OFF if on else SC.FIX))

    def picked(self) -> dict:
        return self.v.picked()[1] or {}

    def before(self, on: bool) -> None:
        self.v.player.mix.raw = on
        self.b_before.setChecked(on)
        self.b_before.setText("Oyendo el antes" if on else "Oír el antes")
        t = self.v.player.t
        if self.v.player.playing:
            self.v.player.seek(t)                             # que se note ya, no dos décimas después

    def group(self) -> tuple[list[str], str]:
        """Los trozos que se igualan entre sí: los de la misma clase que el elegido."""
        kind, c = self.v.picked()
        doc = self.v.doc
        if not c or "volume" not in c:
            return [], ""
        if kind == "audio":
            ids = [x["id"] for t in M.tracks(doc, "audio") for x in t["clips"] if x["role"] == c["role"]]
            return ids, {"voice": "las voces", "music": "las canciones", "ambient": "los sonidos"}[c["role"]]
        return [x["id"] for t in M.tracks(doc, "video") for x in t["clips"] if doc["media"][x["media"]]["kind"] == "video"], "los vídeos"

    def _evened(self) -> list[str]:
        doc = self.v.doc
        return [i for i in self.group()[0] if M.find(doc, i)[2].get("even")]

    def alike(self) -> None:
        ids, _n = self.group()
        doc, cfg = self.v.doc, self.v.cfg
        self.b_alike.setEnabled(False)
        self.l_alike.setText("Escuchando cada trozo…")

        def done(got):
            alive = {c["id"] for t in self.v.doc["tracks"] for c in t["clips"]}
            got = {k: g for k, g in got.items() if k in alive}
            if got:
                self.v.act("Igualar el volumen", O.set_even, got)
            self.fill()
            if not got:
                self.l_alike.setText("No hay dos trozos que suenen lo bastante para igualarlos.")
        self.v.sounds.ask(lambda stop: S.alike(S.Mixer.cached(cfg), doc, ids, stop), done)

    # ------------------------------------------------------------- nivel final
    def _level(self, lay, sec) -> None:
        self._soft(lay, "Con qué volumen sale el vídeo entero. Lo que oyes aquí es lo que se guarda.")
        self.targets = {}
        for k, name, tip in LEVELS:
            b = self.targets[k] = QPushButton(name)
            b.setCheckable(True)
            b.setToolTip(tip)
            b.setAccessibleDescription(tip)
            b.clicked.connect(lambda _=False, k=k: self.v.act("Nivel final", O.set_final, k))
            lay.addWidget(b)
        self.l_target = self._soft(lay)
        sec(lay, "Así saldrá")
        self.l_out = self._soft(lay, "", "vBig")
        self.l_level = self._soft(lay)
        self.l_level_warn = self._soft(lay, "", "vWarn")
        lay.addStretch(1)

    def _fill_level(self) -> None:
        v, doc = self.v, self.v.doc
        k = (doc.get("final") or {}).get("target", "")
        for n, b in self.targets.items():
            b.setChecked(n == k)
        self.l_target.setText(next(tip for n, _w, tip in LEVELS if n == k) + ".")
        got, sig = None, S.signature(doc)
        if S.needed(doc):
            got = v.sounds.levels.get(sig)
        warn = ""
        if not S.needed(doc):
            self.l_out.setText("–")
            self.l_level.setText("Este vídeo no tiene sonido.")
        elif got is None:
            self.l_out.setText("…")
            self.l_level.setText("Escuchando el vídeo entero…")
        elif got["before"] < SL.QUIET:
            self.l_out.setText("–")
            self.l_level.setText("Casi no hay sonido: no se sube, porque solo subiría el ruido.")
        else:
            self.l_out.setText(f"{_db(got['after'])} LUFS")
            text = f"Pico más alto: {_db(got['after_peak'])} dB."
            if got["gain"]:
                text = f"Estaba en {_db(got['before'])}: {'sube' if got['gain'] > 0 else 'baja'} {_db(abs(got['gain']))} dB. " + text
            self.l_level.setText(text)
            if got["gain"] is None and got["before_peak"] > 0:
                warn = "⚠  Hay momentos que se pasan. Al guardarlo se aplastan para que no crujan; mejor baja alguna pista o elige un nivel."
            elif k and got["after"] < S.TARGETS[k][0] - 1:
                warn = "⚠  No llega del todo: hay golpes muy fuertes o el resto está muy bajo. Iguala la voz en «Limpiar»."
        self.l_level_warn.setText(warn)
        self.l_level_warn.setVisible(bool(warn))

    # ------------------------------------------------------------- al día
    def fill(self) -> None:
        """Lo que enseña el panel abierto, según lo elegido."""
        v, key = self.v, self.v.open_page
        _k, c = v.picked()
        if key == "record":
            self._fill_takes(c)
        elif key == "mix":
            self._fill_strips()
        elif key == "level":
            self._fill_level()
        elif key == "clean" and c and "volume" in c:
            how = c.get("clean") or SC.OFF
            for k, r in self.rows.items():
                r.set(how[k])
            self.low.setChecked(bool(how["rumble"]))
            on = all(how[k] == x for k, x in SC.FIX.items())
            self.b_fix.set_on(on)
            self.b_fix.set_value("puesto" if on else "")
            self.b_none.setEnabled(bool(c.get("clean")))
            m = v.doc["media"][c["media"]]
            q = S.clean_path(v.cfg, m["path"], c["clean"]) if c.get("clean") and m["path"] not in v.lost_paths() else ""
            self.b_before.setEnabled(bool(c.get("clean") or c.get("even")))
            self.l_clean.setText("" if not q else v.sounds.failed.get(q) and "No se ha podido limpiar: suena como estaba." or
                                 (f"Limpiando… {round(v.sounds.share * 100)} %" if q in v.sounds.clean else "Limpio. El original no cambia."))
            ids, name = self.group()
            self.b_alike.setEnabled(len(ids) > 1)
            self.b_unlike.setVisible(bool(self._evened()))
            g = c.get("even")
            self.l_alike.setText(f"Este {'sube' if g > 1 else 'baja'} {_db(abs(SL.db(g)))} dB para sonar como los demás." if g else
                                 f"Para {name} entre sí." if len(ids) > 1 else "Hace falta más de un trozo.")

    def value(self, key: str) -> str:
        """Lo que enseña su tarea debajo de la palabra."""
        vo, doc = self.voice, self.v.doc
        if key == "record":
            return _clock(vo.seconds) if vo.state == VO.RECORDING else str(vo.left) if vo.state == VO.COUNTING else ""
        if key == "mix":
            n = sum(1 for t in doc["tracks"] if t["kind"] != "title" and t["clips"])
            return str(n) if n else ""
        if key == "clean":
            c = self.picked()
            return "" if "volume" not in c else "sí" if c.get("clean") else "–"
        k = (doc.get("final") or {}).get("target", "")
        return next(w for n, w, _t in LEVELS if n == k) if k else "–"

    def left_page(self, was: str, now: str) -> None:
        if was == "clean" and now != "clean" and self.b_before.isChecked():
            self.before(False)
        if was == "record" and now != "record" and self.voice.state == VO.TESTING:
            self.voice.close()


def _tone(b, tone: str) -> None:
    b._color, b._ink = tone, B.ink_of(tone)


def _clock(s: float) -> str:
    return f"{int(s) // 60}:{int(s) % 60:02d}"


def _empty(lay) -> None:
    while lay.count():
        it = lay.takeAt(0)
        if it.widget():
            it.widget().hide()
            it.widget().deleteLater()
        elif it.layout():
            _empty(it.layout())

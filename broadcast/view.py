"""La pantalla de Broadcast: empezar (Una pantalla o Multipantalla, D-556), «Mi plató», la mesa (sencilla o avanzada) y lo grabado.

`Cast(cfg, host)` es una vista suelta: la pone en su sitio `module.BroadcastView` y le pide `to_editor(ficha)`. No abre nada hasta que se
pulsa «Encender». Lo que aún no existe (emitir, destinos, chat y aparatos) se dice con palabras: ningún botón que no haga nada."""
from __future__ import annotations

import os
import time

import numpy as np
from PySide6.QtCore import QEvent, QRectF, QStandardPaths, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton,
                               QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

import broadcast.battery as BT
import broadcast.finish as FI
import broadcast.mix as X
import broadcast.plato as P
import broadcast.ready as RD
import broadcast.sources as SR
import broadcast.ui as U
import shell_buttons as B
import shell_inside as IN
import theme as T
from broadcast.link import Desk, Finish

WAYS = (("solo", "Solo"), ("offer", "Propone"), ("hand", "Yo"))
WHAT = {"solo": "Enseña a quien habla y, de vez en cuando, a todos. Si tocas una escena, mandas tú.",
        "offer": "Te dice cuál pondría. Cambia cuando tú lo aceptas.",
        "hand": "Solo cambia cuando tú lo pides."}
SOON = "Próximamente: emitir en internet, varios sitios a la vez, chat, y el móvil o la tableta como mando."


def clock(s: float) -> str:
    s = int(s)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}"


def clear(lay) -> None:
    while lay.count():
        it = lay.takeAt(0)
        w = it.widget()
        if w is not None:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        elif it.layout() is not None:
            clear(it.layout())


def box(*ws, spacing: int = 8) -> QHBoxLayout:
    h = QHBoxLayout()
    h.setSpacing(spacing)
    for w in ws:
        h.addStretch(w) if isinstance(w, int) else h.addLayout(w) if hasattr(w, "addWidget") else h.addWidget(w)
    return h


class Sheet(QFrame):
    """El trabajo, al centro: la forma del marco, y se desplaza si no cabe."""

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(4, 4, 4, 4)
        self.sc = QScrollArea()
        self.sc.setWidgetResizable(True)
        self.sc.setFrameShape(QFrame.NoFrame)
        self.sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.sc.setFocusPolicy(Qt.NoFocus)
        self.inner = QWidget()
        self.body = QVBoxLayout(self.inner)
        self.body.setContentsMargins(16, 12, 16, 14)
        self.body.setSpacing(10)
        self.sc.setWidget(self.inner)
        v.addWidget(self.sc)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(T.SURFACE))
        p.setPen(QPen(QColor(T.EDGE_HOVER), 1))
        p.drawPath(B.frame_path(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 14, 18))
        p.end()


class Cast(QWidget):
    changed = Signal()                               # algo que se enseña fuera (la barra, el aviso)
    to_editor = Signal(dict)
    KEYS = {Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter, Qt.Key_R, Qt.Key_T, *range(Qt.Key_1, Qt.Key_9 + 1)}

    def __init__(self, cfg: str, parent=None):
        super().__init__(parent)
        self.cfg, self.p, self.next, self.told = cfg, P.last(cfg), "", ""
        self.top: dict = {}
        self.seen: dict = {}
        self.shots: dict = {}
        self.small: dict = {}
        self.job: Finish | None = None
        self.gone = False
        self.trial: dict | None = None               # la prueba «que hable Ana»
        self.queue: list[str] = []
        self.rec: dict | None = None                 # la grabación que se enseña
        self.tv: U.Tv | None = None
        self.said: dict | None = None
        self.cams, self.mics = [], []
        self.lit = 0.0
        self.desk = Desk(cfg, self)
        self.desk.changed.connect(self._state)
        self.desk.said.connect(self._said)
        self.desk.died.connect(lambda why: self._said({"kind": "error", "text": why}))
        self.desk.stopped.connect(self._ended)
        self.setObjectName("cast")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.stack = QStackedWidget()
        v.addWidget(self.stack)
        self.pages, self.where = {}, ""
        for k, fn in (("begin", self._begin), ("set", self._set), ("desk", self._desk), ("done", self._done)):
            self.pages[k] = w = fn()
            self.stack.addWidget(w)
        self.save_soon = QTimer(self, singleShot=True, interval=500)
        self.save_soon.timeout.connect(self.save)
        self.paint_on = QTimer(self, interval=40)
        self.paint_on.timeout.connect(self._pictures)
        self.power = BT.Watch()                      # la batería de este equipo
        self.power_on = QTimer(self, interval=30000)
        self.power_on.timeout.connect(self._power)
        self.dress()
        self.go("begin" if self.p is None else "desk" if self.p["one"] else "set")

    def dress(self) -> None:
        for w in self.pages.values():
            w.setStyleSheet(U.sheet())
            w.setProperty("inSheet", None)
            IN.dress(w, "video", "PF-VID")

    # ------------------------------------------------------------ dónde se está
    def go(self, where: str) -> None:
        if where in ("set", "desk") and self.p is None:
            where = "begin"
        self.where = where
        self.stack.setCurrentWidget(self.pages[where])
        if where == "set":
            self.fill_set()
        elif where == "desk":
            self.fill_desk()
        elif where == "done":
            self.fill_done()
        self._views()
        self._state()
        self.changed.emit()

    def look_for(self) -> None:
        """Qué hay conectado, sin abrir nada."""
        self.cams, self.mics = SR.cams(), SR.mics()

    def showEvent(self, e):
        super().showEvent(e)
        self.paint_on.start()
        self.look_for()
        if self.p is None and self.cams:                 # la primera vez: tu cámara y tu micrófono, ya elegidos (y apagados)
            self.one_screen()
        if self.p is not None and P.rejoin(self.p, self.cams, self.mics):
            self.save()
        if left := [r for r in FI.pending(self.cfg) if r["folder"] not in self.queue and (self.job is None or self.job.folder != r["folder"])
                    and not (self.desk.recording and r["folder"] == self.desk.state.get("folder"))]:
            for r in left:                           # se quedó a medias la última vez: se acaba sola
                self.finish(r["folder"], show=False)
        self.go(self.where)

    def hideEvent(self, e):
        super().hideEvent(e)
        self.paint_on.stop()

    # ------------------------------------------------------------ el plató
    def change(self, fill: bool = True) -> None:
        """Algo del plató ha cambiado: se guarda y la mesa se entera."""
        self.p = P.normalize(self.p)
        self.small.clear()
        self.save_soon.start()
        self.desk.send(plato=self.p)
        if fill:
            {"set": self.fill_set, "desk": self.fill_desk}.get(self.where, lambda: None)()
        self._state()
        self.changed.emit()

    def save(self) -> None:
        self.save_soon.stop()
        if self.p is not None:
            try:
                P.save(self.cfg, self.p)
            except OSError as e:
                self._said({"kind": "error", "text": f"No se ha podido guardar el plató ({e.strerror or e})."})

    def choose(self, i: str) -> None:
        got = next((p for p in P.all_of(self.cfg) if p["id"] == i), None)
        if got is None or self.desk.recording:
            return
        self.save()
        self.off()
        self.p, self.next, self.top = got, "", {}
        P.rejoin(self.p, self.cams, self.mics)
        self.save()
        self.go("desk" if got["one"] else "set")

    def one_screen(self) -> None:
        if self.desk.recording:
            return self._said({"kind": "error", "text": "Se está grabando. Termina antes de cambiar."})
        self.look_for()
        if not self.cams:
            return self._said({"kind": "error", "text": "No se encuentra ninguna cámara. Conéctala y prueba otra vez."})
        self.save()
        self.off()
        old = next((p for p in P.all_of(self.cfg) if p["one"]), None)
        self.p = old or P.one(self.cams[0], self.mics[0] if self.mics else None)
        self.top, self.next = {}, ""
        P.rejoin(self.p, self.cams, self.mics)
        for x, have in ((self.p["cams"], self.cams), (self.p["mics"], self.mics)):      # la de siempre no está: la que haya
            if x and have and x[0]["dev"] not in {i for i, _n in have}:
                x[0]["dev"] = have[0][0]
        self.save()
        self.go("desk")

    def many_screens(self) -> None:
        if self.desk.recording:
            return self._said({"kind": "error", "text": "Se está grabando. Termina antes de cambiar."})
        self.look_for()
        old = [p for p in P.all_of(self.cfg) if not p["one"]]
        if old:
            return self.choose(old[0]["id"])
        self.new_set()

    def new_set(self) -> None:
        self.look_for()
        self.save()
        self.off()
        n = sum(not p["one"] for p in P.all_of(self.cfg))
        self.p = P.new("Mi plató" + (f" {n + 1}" if n else ""), self.cams[:3], self.mics[:2] if SR.simulated() else self.mics[:1])
        self.top, self.next = {}, ""
        self.save()
        self.go("set")

    def rename(self) -> None:
        s, ok = QInputDialog.getText(self, "Mi plató", "Nombre del plató", text=self.p["name"])
        if ok and s.strip():
            self.p["name"] = s.strip()
            self.change()

    def forget(self) -> None:
        if QMessageBox.question(self, "Mi plató", f"¿Quitar el plató «{self.p['name']}»?\n\nLo que hayas grabado con él se queda en su carpeta.") != QMessageBox.Yes:
            return
        self.off()
        self.save_soon.stop()
        P.forget(self.cfg, self.p["id"])
        self.p = P.last(self.cfg)
        self.go("begin" if self.p is None else "desk" if self.p["one"] else "set")

    # ------------------------------------------------------------ encender, grabar y parar
    def on(self) -> None:
        """Aquí, y solo aquí, se abren las cámaras y los micrófonos."""
        if self.desk.on or self.p is None:
            return

        def go(yes: bool) -> None:
            if not yes:
                return self._said({"kind": "error", "text": "El sistema no da permiso para la cámara o el micrófono. Dáselo a PhootFlow en sus ajustes de privacidad."})
            self.said, self.top, self.shots, self.lit = None, {}, {}, time.monotonic()
            try:
                self.desk.start(self.p)
            except OSError as e:
                return self._said({"kind": "error", "text": f"No se ha podido encender ({e.strerror or e})."})
            self._views()
            self._state()
            self.power = BT.Watch()
            self.power_on.start()
            self._power()
        SR.ask(self, go)

    def _power(self) -> None:
        """La batería, cada medio minuto con las cámaras encendidas: se avisa una vez, sin sonido y nunca en lo que sale."""
        if not self.desk.on:
            return self.power_on.stop()
        for key, text in self.power.put(BT.read()):
            self._said({"kind": "error" if key == "last" else "warn", "text": text, "close": key == "last"})
        if self.power.end() and self.desk.recording and self.desk.state.get("state") == "recording":
            self.stop()
            self._said({"kind": "error", "text": "Al equipo no le queda batería. Se ha terminado la grabación para no perderla: enchúfalo."})

    def off(self) -> None:
        self.close_tv()
        self.desk.close()
        self.shots = {}
        for w in (*self.set_pics.values(), *self.scene_pics.values(), self.big, self.nxt):
            w.im = None
            w.update()

    def rows(self) -> list[dict]:
        import live.wall_view as WV
        kind, more = BT.lasts(self.power.now)
        return RD.look(self.p, self.desk.state, self.top, max(0, len(WV.displays()) - 1)) + ([{"kind": kind, "text": "Este equipo", "more": more}] if more else [])

    def folder(self) -> str:
        return self.p["folder"] or os.path.join(QStandardPaths.writableLocation(QStandardPaths.MoviesLocation), "PhootFlow")

    def record(self) -> None:
        if self.desk.recording:
            return self.stop()
        if not self.desk.state.get("cams"):
            return
        bad = [r for r in self.rows() if r["kind"] == "error"]
        if bad and QMessageBox.question(self, "Antes de grabar", "Hay algo que no está bien:\n\n" + "\n".join(f"·  {r['text']}: {r['more']}" for r in bad)
                                        + "\n\n¿Grabar de todas formas?") != QMessageBox.Yes:
            return
        import export_visible as EV
        base = f"{EV.safe_name(self.p['title'] or self.p['name'])} {time.strftime('%Y-%m-%d %H.%M')}"
        path, n = os.path.join(self.folder(), base), 2
        while os.path.exists(path):
            path, n = os.path.join(self.folder(), f"{base} ({n})"), n + 1
        self.said = None
        self.desk.record(path, self.p["title"] or self.p["name"])

    def stop(self) -> None:
        self.b_rec.setEnabled(False)
        self.desk.stop()

    def _ended(self, folder: str) -> None:
        self.finish(folder)

    def finish(self, folder: str, show: bool = True) -> None:
        if FI.info(folder) is None:
            return
        if show:
            self.rec = dict(FI.info(folder), folder=folder)
        self.queue.append(folder)
        self._next_job()
        if show and self.where in ("desk", "set"):
            self.go("done")

    def _next_job(self) -> None:
        if self.job is not None or not self.queue:
            return
        self.job = Finish(self.queue.pop(0), self)
        self.job.went.connect(self._went)
        self.job.done.connect(self._finished)
        self.job.start()

    def _went(self, k: float) -> None:
        if self.where == "done" and self.job is not None and self.rec and self.rec["folder"] == self.job.folder:
            self.d_bar.put(k)

    def _finished(self, got, why: str) -> None:
        folder, self.job = self.job.folder, None
        if got is None:
            self._said({"kind": "error", "text": f"No se ha podido terminar de guardar: {why} Lo grabado sigue en su carpeta."})
        elif self.rec is None or self.rec["folder"] == folder:
            self.rec = got
        if got is not None and got.get("cut"):
            self._said({"kind": "warn", "text": f"«{got.get('name')}» se quedó a medias. Se ha recuperado hasta {clock(got['frames'] / got['fps'])}."})
        self._next_job()
        if self.where == "done":
            self.fill_done()
        self.changed.emit()

    # ------------------------------------------------------------ la otra pantalla
    def screens_menu(self) -> None:
        import live.wall_view as WV
        m = QMenu(self)
        here = self.window().screen()
        rows = [d for d in WV.displays() if d["screen"] is not here]
        if self.tv is not None:
            m.addAction("Dejar de enseñarlo", self.close_tv)
            m.addSeparator()
        for d in rows:
            m.addAction(d["name"], lambda d=d: self.open_tv(d))
        if not rows:
            m.addAction("No hay otra pantalla conectada").setEnabled(False)
        b = self.sender() if isinstance(self.sender(), QWidget) else self
        m.exec(b.mapToGlobal(b.rect().bottomLeft()))

    def open_tv(self, d: dict) -> None:
        self.close_tv()
        self.p["tv"] = d["id"]
        self.save_soon.start()
        self.tv = U.Tv(d["geo"], d["screen"])
        self.tv.gone.connect(self._tv_gone)
        self.tv.show()
        self._views()
        self._state()

    def close_tv(self) -> None:
        if self.tv is not None:
            self.tv.close()

    def _tv_gone(self) -> None:
        w, self.tv = self.tv, None
        if w is not None:
            w.deleteLater()
        self._views()
        self._state()

    def _views(self) -> None:
        """Las imágenes, del tamaño al que se ven: ni un píxel de más."""
        big = (1280, 720) if self.tv is not None else (960, 540) if self.where == "desk" and self.p and self.p["simple"] else (640, 360)
        self.desk.send(views={"prog": big, "cams": True})

    # ------------------------------------------------------------ cambiar de escena
    def pick(self, scene: str) -> None:
        """Una escena pulsada: sale ya; en la vista avanzada con «Yo», se prepara y sale con «Cambiar»."""
        if not self.desk.on:
            return
        if self.where == "desk" and not self.p["simple"] and self.p["mode"] == "hand" and scene != self.desk.state.get("scene"):
            self.next = scene
            return self._state()
        self.desk.send(scene=scene)

    def cut(self) -> None:
        to = self.desk.state.get("offer") or self.next
        if self.desk.state.get("offer"):
            self.desk.send(accept=True)
        elif to:
            self.desk.send(scene=to)
        self.next = ""

    def title(self, i: str) -> None:
        self.desk.send(title="" if self.desk.state.get("title") == i else i)

    def event(self, e):
        if e.type() == QEvent.ShortcutOverride and not e.modifiers() and e.key() < Qt.Key_F1:      # Espacio, flechas y letras son de la mesa, no de montar
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        k = e.key()
        if self.where != "desk" or e.modifiers() or e.isAutoRepeat() or k not in self.KEYS:
            return super().keyPressEvent(e)
        if Qt.Key_1 <= k <= Qt.Key_9:
            if k - Qt.Key_1 < len(self.p["scenes"]):
                self.pick(self.p["scenes"][k - Qt.Key_1]["id"])
        elif k == Qt.Key_T:
            if self.p["titles"]:
                self.title(self.desk.state.get("title") or self.p["titles"][0]["id"])
        elif k == Qt.Key_R:
            if not self.desk.recording:              # empezar, sí; terminar, solo con su botón
                self.record()
        else:
            self.cut()

    # ------------------------------------------------------------ montar las pantallas
    def _side(self, name: str) -> IN.Side:
        return IN.Side(name)

    def _begin(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addStretch(2)
        t = QLabel("Conecta una cámara")
        t.setObjectName("castBig")
        v.addWidget(t, 0, Qt.AlignHCenter)
        v.addWidget(IN.text("No se encuentra ninguna. Cuando la conectes, no se encenderá hasta que tú lo pidas.", wrap=False), 0, Qt.AlignHCenter)
        v.addSpacing(16)
        v.addWidget(IN.button("Buscar otra vez", self.one_screen, "inMain"), 0, Qt.AlignHCenter)
        self.b_said = QVBoxLayout()
        v.addLayout(box(1, self.b_said, 1))
        v.addSpacing(10)
        v.addWidget(IN.text(SOON, wrap=False), 0, Qt.AlignHCenter)
        v.addStretch(3)
        return w

    def _set(self) -> QWidget:
        self.sheet = Sheet()
        self.set_pics, self.set_bars, self.set_state = {}, {}, {}
        s = self.s_side = self._side("Antes de empezar")
        self.s_note, self.s_rows, self.s_auto = QVBoxLayout(), QVBoxLayout(), QVBoxLayout()
        self.s_rows.setSpacing(4)
        s.body.addLayout(self.s_note)
        s.body.addLayout(self.s_rows)
        s.body.addLayout(self.s_auto)
        self.b_on = IN.button("Encender cámaras y micrófonos", lambda: self.on() if not self.desk.on else self.go("desk"), "inMain")
        self.b_off = IN.button("Apagar", self.off, "inQuiet")
        s.foot.addWidget(self.b_on)
        s.foot.addWidget(self.b_off)
        return IN.aside(self.sheet, s)

    def fill_set(self) -> None:
        p, b = self.p, self.sheet.body
        at = self.sheet.sc.verticalScrollBar().value()
        clear(b)
        self.set_pics, self.set_bars, self.set_state = {}, {}, {}
        rec = self.desk.recording
        name = QPushButton(f"{p['name']}  ▾")
        name.setAccessibleName("Elegir otro plató")
        name.clicked.connect(lambda: self._plato_menu(name))
        self.l_back = IN.text("", "castOk", False)
        b.addLayout(box(IN.title("Mi plató"), name, self.l_back, 1))
        away = P.away(p, self.cams, self.mics)
        self.l_back.setText("Todo está en su sitio" if not away else "Falta: " + ", ".join(away))
        self.l_back.setObjectName("castWarn" if away else "castOk")
        b.addWidget(IN.section("Cámaras"))
        g = QGridLayout()
        g.setSpacing(12)
        for k, c in enumerate(p["cams"]):
            g.addLayout(self._cam_card(c, rec), 0, k)
            g.setColumnStretch(k, 1)
        for k in range(len(p["cams"]), 3):
            g.setColumnStretch(k, 1)
        b.addLayout(g)
        if not p["cams"]:
            b.addWidget(IN.text("Aún no hay ninguna. Conéctala y añádela."))
        add = IN.button("Añadir cámara…", lambda: self._add_menu(add, "cams"))
        add.setEnabled(not rec and len(p["cams"]) < P.MAX_CAMS)
        b.addLayout(box(add, 1))
        b.addWidget(IN.section("Micrófonos"))
        if len(p["mics"]) > 1:
            b.addWidget(IN.text("Pon en cada uno el nombre de quien lo lleva, igual que en su cámara: así se sabe a quién enseñar."))
        for m in p["mics"]:
            b.addLayout(self._mic_row(m, rec))
        add2 = IN.button("Añadir micrófono…", lambda: self._add_menu(add2, "mics"))
        add2.setEnabled(not rec and len(p["mics"]) < P.MAX_MICS)
        b.addLayout(box(add2, 1))
        b.addWidget(IN.section("Escenas"))
        b.addWidget(IN.text("Lo que puedes enseñar. Cada cámara ya tiene la suya."))
        for s in p["scenes"]:
            if s["kind"] != "cam":
                b.addLayout(self._scene_row(s))
        two = IN.button("Dos cámaras a la vez…", lambda: self._two_menu(two))
        two.setEnabled(len(p["cams"]) > 1 and len(p["scenes"]) < P.MAX_SCENES)
        card = IN.button("Cartel", self._add_card)
        card.setEnabled(len(p["scenes"]) < P.MAX_SCENES)
        b.addLayout(box(two, card, 1))
        b.addWidget(IN.section("Rótulos"))
        for t in p["titles"]:
            b.addLayout(self._title_row(t))
        b.addLayout(box(IN.button("Añadir rótulo", self._add_title), 1))
        b.addWidget(IN.text(SOON))
        b.addStretch(1)
        self._fill_auto()
        for w in self.sheet.inner.findChildren(QComboBox):
            w.installEventFilter(self)
        QTimer.singleShot(0, self, lambda: self.sheet.sc.verticalScrollBar().setValue(at))
        self.seen.clear()

    def eventFilter(self, o, e):
        if e.type() == QEvent.Wheel and isinstance(o, QComboBox):          # la rueda desplaza la hoja, no cambia de aparato
            e.ignore()
            return True
        return super().eventFilter(o, e)

    def _edit(self, d: dict, key: str, hint: str, wide: int = 0) -> QLineEdit:
        e = QLineEdit(d.get(key) or "")
        e.setPlaceholderText(hint)
        e.setAccessibleName(hint)
        if wide:
            e.setMaximumWidth(wide)

        def done():
            if e.text().strip() != (d.get(key) or ""):
                d[key] = e.text().strip()
                self.change(False)
        e.editingFinished.connect(done)
        return e

    def _devices(self, row: dict, have: list, rec: bool, name: str) -> QComboBox:
        q = QComboBox()
        q.setAccessibleName(name)
        q.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        q.setMinimumContentsLength(8)
        for i, n in have:
            q.addItem(n, i)
        if row["dev"] not in {i for i, _n in have}:
            q.addItem((row.get("name") if "delay" in row else "") or "No está conectado", row["dev"])
        q.setCurrentIndex(q.findData(row["dev"]))
        q.setEnabled(not rec)

        def pick(_i):
            row["dev"] = q.currentData()
            if "delay" in row:
                row["name"] = q.currentText()
            row.pop("dev_name", None)
            P.rejoin(self.p, self.cams, self.mics)
            self.change()
        q.activated.connect(pick)
        return q

    def _drop(self, what: str, i: str, rec: bool, name: str) -> QPushButton:
        x = IN.button("Quitar", lambda: (P.drop(self.p, what, i), self.change()), "inQuiet")
        x.setAccessibleName(f"Quitar {name}")
        x.setEnabled(not rec)
        return x

    def _cam_card(self, c: dict, rec: bool) -> QVBoxLayout:
        v = QVBoxLayout()
        v.setSpacing(6)
        pic = self.set_pics[c["id"]] = U.Pic(least=150)
        pic.setMaximumWidth(420)
        v.addWidget(pic)
        v.addWidget(self._devices(c, self.cams, rec, "Qué cámara es"))
        v.addLayout(box(self._edit(c, "person", "Todos, o el nombre de quien sale"), self._drop("cams", c["id"], rec, c["name"])))
        lb = self.set_state[c["id"]] = IN.text("", "inSoft", False)
        v.addWidget(lb)
        return v

    def _mic_row(self, m: dict, rec: bool) -> QHBoxLayout:
        bar = self.set_bars[m["id"]] = U.Meter()
        h = box(self._edit(m, "person", "De quién es", 170), spacing=12)
        h.addWidget(self._devices(m, self.mics, rec, "Qué micrófono es"), 2)
        h.addWidget(bar, 3)
        h.addWidget(self._drop("mics", m["id"], rec, "este micrófono"))
        return h

    def _scene_row(self, s: dict) -> QHBoxLayout:
        if s["kind"] == "two":
            return box(IN.text(P.scene_name(self.p, s), "", False), IN.text("a la vez", wrap=False), 1, self._drop("scenes", s["id"], False, "esta escena"))
        return box(self._edit(s, "name", "Nombre", 130), self._edit(s, "title", "Lo que dice"), self._edit(s, "sub", "Y debajo, en pequeño"), self._drop("scenes", s["id"], False, "este cartel"))

    def _title_row(self, t: dict) -> QHBoxLayout:
        return box(self._edit(t, "a", "Nombre"), self._edit(t, "b", "Quién es, o de qué se habla"), self._drop("titles", t["id"], False, "este rótulo"))

    def _add_title(self) -> None:
        self.p["titles"].append({"id": P._id("t"), "a": "", "b": ""})
        self.change()

    def _add_card(self) -> None:
        self.p["scenes"].append({"id": P._id("s"), "kind": "card", "name": "Cartel", "title": "", "sub": "", "cams": []})
        self.change()

    def _two_menu(self, b) -> None:
        m = QMenu(self)
        cs = self.p["cams"]
        for i, a in enumerate(cs):
            for c in cs[i + 1:]:
                s = {"kind": "two", "name": "", "cams": [a["id"], c["id"]]}
                m.addAction(P.scene_name(self.p, s), lambda s=s: self._put_two(s))
        m.exec(b.mapToGlobal(b.rect().bottomLeft()))

    def _put_two(self, s: dict) -> None:
        at = next((i for i, x in enumerate(self.p["scenes"]) if x["kind"] == "card"), len(self.p["scenes"]))
        self.p["scenes"].insert(at, dict(s, id=P._id("s")))
        self.change()

    def _add_menu(self, b, what: str) -> None:
        self.look_for()
        have, used = getattr(self, what), {x["dev"] for x in self.p[what]}
        m = QMenu(self)
        for i, n in have:
            if i not in used:
                m.addAction(n.replace("&", "&&"), lambda i=i, n=n: ((P.add_cam(self.p, i, n, f"Persona {len(self.p['cams'])}") if what == "cams" else
                                                                     P.add_mic(self.p, i, f"Persona {len(self.p['mics']) + 1}")), self.change()))
        if m.isEmpty():
            m.addAction("No hay ninguna otra conectada" if what == "cams" else "No hay ningún otro conectado").setEnabled(False)
        m.exec(b.mapToGlobal(b.rect().bottomLeft()))

    def _plato_menu(self, b) -> None:
        m = QMenu(self)
        for p in P.all_of(self.cfg):
            a = m.addAction(p["name"].replace("&", "&&"), lambda i=p["id"]: self.choose(i))
            a.setCheckable(True)
            a.setChecked(p["id"] == self.p["id"])
            a.setEnabled(not self.desk.recording)
        m.addSeparator()
        for word, fn in (("Otro plató…", self.new_set), ("Una pantalla", self.one_screen), ("Cambiar el nombre…", self.rename), ("Quitar este plató…", self.forget)):
            m.addAction(word, fn).setEnabled(not self.desk.recording)
        m.exec(b.mapToGlobal(b.rect().bottomLeft()))

    def _segments(self, items, on: str, fn, name: str) -> IN.Segments:
        s = IN.Segments(items, on)
        s.setAccessibleName(name)
        s.changed.connect(fn)
        return s

    def _mode(self, k: str) -> None:
        self.p["mode"], self.next = k, ""
        self.change()

    def _fill_auto(self) -> None:
        p, b = self.p, self.s_auto
        clear(b)
        b.setSpacing(8)
        self._ways(b)
        who = P.people(p)
        if len(who) > 1:
            q = QComboBox()
            q.setAccessibleName("Quién presenta")
            q.addItem("Nadie en especial", "")
            for x in who:
                q.addItem(x, x)
            q.setCurrentIndex(max(0, q.findData(p["host"])))
            q.activated.connect(lambda _i: self._put("host", q.currentData()))
            b.addLayout(IN.row("Presenta", q, 80))
            self.b_trial = IN.button("Probar las voces…", self.start_trial, "", "Cada uno habla unos segundos y se aprende cómo suena en su micrófono")
            b.addWidget(self.b_trial)
            self.l_trial = IN.text("Voces probadas." if all(any(m["level"] is not None for m in p["mics"] if m["person"] == x) for x in who) else
                                   "Hazlo una vez: así acierta mejor aunque un micrófono oiga también al otro.")
            b.addWidget(self.l_trial)
        b.addWidget(IN.section("Cómo se graba"))
        rec = self.desk.recording
        size = self._segments((("1080", "1080"), ("720", "720")), p["size"], lambda k: self._put("size", k), "Tamaño")
        fps = self._segments((("25", "25"), ("30", "30")), str(p["fps"]), lambda k: self._put("fps", int(k)), "Imágenes por segundo")
        size.setEnabled(not rec)
        fps.setEnabled(not rec)
        b.addLayout(IN.row("Tamaño", size))
        b.addLayout(IN.row("Por segundo", fps))
        c = IN.check("Cada cámara, también aparte", p["each"], lambda on: self._put("each", on), "Así puedes cambiar los planos después, en Montar")
        c.setEnabled(not rec)
        b.addWidget(c)
        b.addWidget(IN.check("Paso suave entre escenas", p["soft"], lambda on: self._put("soft", on)))
        place = IN.button("Dónde se guarda…", self.choose_folder, "", self.folder())
        place.setEnabled(not rec)
        tv = IN.button("Verlo en otra pantalla…", self.screens_menu)
        b.addWidget(place)
        b.addWidget(tv)

    def _ways(self, b) -> None:
        """Quién cambia. Con dos personas o más, por la voz; con una sola, a mano o cada cierto tiempo."""
        p = self.p
        if len(P.people(p)) > 1:
            b.addWidget(IN.section("Quién cambia de cámara"))
            b.addWidget(self._segments(WAYS, p["mode"], self._mode, "Quién cambia de cámara"))
            self.l_mode = IN.text(P.can_auto(p) if p["mode"] != "hand" and P.can_auto(p) else WHAT[p["mode"]])
            b.addWidget(self.l_mode)
        elif len(p["cams"]) > 1:
            b.addWidget(IN.section("Cambiar de cámara"))
            b.addWidget(self._segments((("0", "Yo"), ("10", "10 s"), ("20", "20 s"), ("40", "40 s")), str(p["turn"]), lambda k: self._put("turn", int(k)), "Cada cuánto cambia de cámara"))
            b.addWidget(IN.text("Solo cambia cuando tú lo pides." if not p["turn"] else f"Otro ángulo cada {p['turn']} segundos. Si tocas una escena, empieza a contar desde ahí."))

    # ---- la prueba «que hable Ana»
    def start_trial(self) -> None:
        if not self.desk.state.get("voices"):
            return self._said({"kind": "warn", "text": "Enciende antes las cámaras y los micrófonos."})
        self.trial = {"left": P.people(self.p), "got": [], "bad": []}
        self.b_trial.setEnabled(False)
        self._trial_step()

    def _trial_step(self) -> None:
        """Cada estado de la mesa (10 por segundo) mientras dura la prueba: dos segundos de voz por persona."""
        t = self.trial
        if t is None:
            return
        v = self.desk.state.get("voices") or {}
        if not self.desk.on or not set(t["left"]) <= set(v):
            self.trial = None
            return self.fill_set() if self.where == "set" else None
        who = t["left"][0]
        if max(v.values()) > -55:
            t["got"].append(dict(v))
        self.l_trial.setText(f"Que hable {who}, solo. {min(100, 5 * len(t['got']))} %")
        if len(t["got"]) < 20:
            return
        mean = {x: float(np.median([g[x] for g in t["got"]])) for x in v}
        loud = max(mean, key=mean.get)
        if loud != who and mean[loud] > mean[who] + 3:
            t["bad"].append(f"{who} se oye más en el micrófono de {loud}")
        else:
            for m in self.p["mics"]:
                if m["person"] == who:
                    m["level"] = round(min(0.0, mean[who]), 1)
        t["left"], t["got"] = t["left"][1:], []
        if t["left"]:
            return
        self.trial = None
        self.said = {"kind": "warn", "text": ". ".join(t["bad"]) + ". Mira si los nombres de los micrófonos están cambiados."} if t["bad"] else \
                    {"kind": "ok", "text": "Voces probadas: ya sabe cómo suena cada uno."}
        self.change()

    def follow(self, who: str) -> None:
        self.desk.send(follow="" if self.desk.state.get("follow") == who else who)

    def _put(self, key: str, v) -> None:
        self.p[key] = v
        self.change()

    def choose_folder(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Dónde se guarda lo grabado", self.folder())
        if d:
            self._put("folder", d)

    # ---- la mesa
    def _desk(self) -> QWidget:
        self.big, self.nxt = U.Pic(), U.Pic()
        self.scene_pics: dict = {}
        self.desk_bars: dict = {}
        self.title_btn: dict = {}
        self.centre = Sheet()
        s = self.d_side = self._side("")
        self.b_rec = IN.button("Grabar", self.record, "castRec")
        self.l_rec = IN.text("", "inSoft")
        s.foot.addWidget(self.b_rec)
        s.foot.addWidget(self.l_rec)
        return IN.aside(self.centre, s)

    def fill_desk(self) -> None:
        p, b, s = self.p, self.centre.body, self.d_side.body
        for w in (self.big, self.nxt):
            w.setParent(None)
        clear(b)
        clear(s)
        self.scene_pics, self.desk_bars, self.title_btn = {}, {}, {}
        b.setContentsMargins(12, 10, 12, 12)
        s.addWidget(self._segments((("yes", "Sencillo"), ("no", "Avanzado")), "yes" if p["simple"] else "no", lambda k: self._put("simple", k == "yes"), "Cómo se ve la mesa"))
        self.d_note = QVBoxLayout()
        s.addLayout(self.d_note)
        if p["simple"]:
            b.addWidget(self.big, 0, Qt.AlignHCenter)
        else:
            self.b_cut = IN.button("Cambiar", self.cut, "inMain", "Espacio")
            self.b_soft = IN.check("Suave", p["soft"], lambda on: self._put("soft", on))
            mid = QVBoxLayout()
            mid.addStretch(1)
            mid.addWidget(self.b_cut)
            mid.addWidget(self.b_soft, 0, Qt.AlignHCenter)
            mid.addStretch(1)
            h = QHBoxLayout()
            h.setSpacing(12)
            h.addStretch(1)
            h.addWidget(self.nxt)
            h.addLayout(mid)
            h.addWidget(self.big)
            h.addStretch(1)
            b.addLayout(h)
        self.big.show()
        self.nxt.setVisible(not p["simple"])
        if len(p["scenes"]) > 1 and not (p["one"] and p["simple"]):
            b.addWidget(IN.section("Escenas"))
            cols = 6
            g = QGridLayout()
            g.setSpacing(8)
            for k, x in enumerate(p["scenes"]):
                w = self.scene_pics[x["id"]] = U.Pic(live=True, least=84)
                w.setMaximumWidth(210)
                w.clicked.connect(lambda i=x["id"]: self.pick(i))
                g.addWidget(w, k // cols, k % cols)
            for k in range(cols):
                g.setColumnStretch(k, 1)
            b.addLayout(g)
        b.addStretch(1)
        rec = self.desk.recording
        self.l_why, self.follow_btn = None, {}
        if p["one"]:
            s.addWidget(self._edit(p, "title", "Título"))
            for row, have, name in ((p["cams"][:1], self.cams, "Cámara"), (p["mics"][:1], self.mics, "Micrófono")):
                for x in row:
                    q = self._devices(x, have, rec, name)
                    s.addLayout(IN.row(name, q, 80))
                    q.installEventFilter(self)
            if len(self.cams) > 1 and not rec:
                s.addWidget(IN.button(f"Hay {len(self.cams)} cámaras: usarlas a la vez", self.many_screens, "inQuiet"))
        if p["mics"]:
            s.addWidget(IN.section("Sonido"))
        for m in p["mics"]:
            bar = self.desk_bars[m["id"]] = U.Meter()
            off = IN.button("Callado" if m["mute"] else "Callar", lambda m=m: self._mute(m), "castOn" if m["mute"] else "")
            off.setAccessibleName(f"{'Volver a oír a' if m['mute'] else 'Callar a'} {m['person'] or 'todos'}")
            if m["person"]:
                nm = IN.text(m["person"], "", False)
                nm.setFixedWidth(84)
                nm.setText(nm.fontMetrics().elidedText(m["person"], Qt.ElideRight, 80))
                s.addLayout(box(nm, bar, off))
            else:
                s.addLayout(box(bar, off))
            if not p["simple"]:
                g = IN.Slider("Volumen", -20, 20, m["gain"], 0, 1, lambda v: f"{v:+.0f} dB" if round(v) else "0 dB")
                g.changed.connect(lambda v, end, m=m: self._gain(m, v, end))
                s.addWidget(g)
        if not p["one"]:
            self._ways(s)
            if len(P.people(p)) > 1 and not P.can_auto(p):
                self.l_why = self.l_mode
                h = QHBoxLayout()
                h.setSpacing(6)
                for x in P.people(p):
                    self.follow_btn[x] = IN.button(f"Seguir a {x}", lambda x=x: self.follow(x), "", "Se queda con esa persona hasta que lo quites o toques otra escena")
                    h.addWidget(self.follow_btn[x])
                s.addLayout(h)
        s.addWidget(IN.section("Rótulos"))
        for t in p["titles"]:
            if t["a"] or t["b"]:
                x = self.title_btn[t["id"]] = IN.button(t["a"] or t["b"], lambda i=t["id"]: self.title(i), "", t["b"])
                s.addWidget(x)
        s.addWidget(IN.button("Nuevo rótulo…", self.new_title, "inQuiet"))
        s.addWidget(IN.button("Verlo en otra pantalla…", self.screens_menu, "inQuiet"))
        self.b_on2 = IN.button("Apagar cámaras y micrófonos", lambda: self.off(), "inQuiet")
        s.addWidget(self.b_on2)
        self.seen.clear()
        self._fit_big()

    def _mute(self, m: dict) -> None:
        m["mute"] = not m["mute"]
        self.change()

    def _gain(self, m: dict, v: float, end: bool) -> None:
        m["gain"] = v
        if end:
            self.change(False)

    def new_title(self) -> None:
        a, ok = QInputDialog.getText(self, "Rótulo", "Nombre")
        if not ok or not a.strip():
            return
        b, ok = QInputDialog.getText(self, "Rótulo", "Debajo, en pequeño (puede quedarse vacío)")
        if ok:
            self.p["titles"].append({"id": P._id("t"), "a": a.strip(), "b": b.strip()})
            self.change()

    def _fit_big(self) -> None:
        """La imagen grande, lo que deje la fila de escenas: que la mesa quepa sin desplazarse."""
        if self.where != "desk" or self.p is None:
            return
        w, h = self.centre.width() - 36, self.centre.height() - 34
        rows = (len(self.scene_pics) + 5) // 6
        if rows:
            h -= 36 + rows * (round(min(210, (w - 40) / 6) * 9 / 16) + 8)
        wide = max(200, min(w if self.p["simple"] else (w - 160) // 2, round(max(120, h) * 16 / 9)))
        for x in (self.big, self.nxt):
            x.setFixedWidth(wide)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self, self._fit_big)

    # ---- lo grabado
    def _done(self) -> QWidget:
        self.done_sheet = Sheet()
        s = self.done_side = self._side("Grabaciones")
        self.done_list = QVBoxLayout()
        s.body.addLayout(self.done_list)
        s.foot.addWidget(IN.button("Volver a la mesa", lambda: self.go("desk")))
        return IN.aside(self.done_sheet, s)

    def fill_done(self) -> None:
        b = self.done_sheet.body
        clear(b)
        clear(self.done_list)
        every = FI.recordings(self.cfg)
        if self.rec is not None:
            self.rec = next((r for r in every if r["folder"] == self.rec["folder"]), self.rec)
        r = self.rec = self.rec or (every[0] if every else None)
        for x in every[:12]:
            when = time.strftime("%d/%m · %H:%M", time.localtime(float(x.get("when") or 0)))
            q = IN.button(f"{x.get('name')}\n{when} · {clock(x['frames'] / x['fps']) if x['frames'] else 'a medias'}", lambda x=x: self._show(x), "inQuiet")
            q.setMinimumHeight(48)
            if r and x["folder"] == r["folder"]:
                q.setObjectName("")
            self.done_list.addWidget(q)
        self.d_bar = IN.Level(0.0)
        if r is None:
            self.done_list.addWidget(IN.text("Aún no has grabado nada."))
            b.addWidget(IN.title("Aquí verás lo que grabes"))
            b.addStretch(1)
            return
        work = (self.job is not None and self.job.folder == r["folder"]) or r["folder"] in self.queue
        t = QLabel("Terminando de guardar…" if work else "Guardado en tu equipo")
        t.setObjectName("castBig")
        b.addWidget(t)
        secs = r["frames"] / r["fps"] if r["frames"] else 0
        b.addWidget(IN.text(f"{r.get('name')} · {clock(secs)}" if secs else str(r.get("name"))))
        if work:
            b.addWidget(self.d_bar)
            b.addWidget(IN.text("Ya está a salvo. Puedes seguir con otra cosa."))
        if r.get("why"):
            b.addWidget(IN.notice("warn", r["why"]))
        lost = [n for n in (next((x["name"] for x in r["plato"]["cams"] if x["id"] == i), "") or next((f"El micrófono de {x['person'] or 'todos'}" for x in r["plato"]["mics"] if x["id"] == i), "")
                            for i in r.get("lost") or {}) if n]
        if lost:
            b.addWidget(IN.notice("warn", "Se perdió la señal un rato: " + ", ".join(lost), "Lo demás está entero."))
        if (r.get("missed") or 0) > r["fps"]:
            b.addWidget(IN.notice("warn", f"El equipo no dio abasto: faltan {r['missed']} imágenes sueltas", "Se repite la anterior. La próxima vez, cierra otros programas o graba a 720."))
        if r.get("kept"):
            b.addWidget(IN.notice("warn", "Algunos archivos se han quedado en AVI", "Se ven y se montan igual. " + "; ".join(f"{k}: {v}" for k, v in r["kept"].items())))
        go = IN.button("Llevar a Montar", lambda: self.to_editor.emit(r), "inMain", "Un vídeo nuevo, con los cambios de cámara, los rótulos y el sonido ya puestos")
        see = IN.button("Verlo", lambda: self._open(r, True))
        where = IN.button("Abrir la carpeta", lambda: self._open(r, False))
        go.setEnabled(not work)
        see.setEnabled(not work)
        for q in (go, see, where):
            q.setMinimumWidth(130)
        b.addSpacing(4)
        b.addLayout(box(go, see, where, 1))
        b.addWidget(IN.section("Los archivos"))
        kinds = {"program": "Lo que se vio, con sus cambios y su sonido", "cam": "La cámara entera", "mic": "Solo esa voz", "mix": "Todas las voces juntas"}
        for f in r["files"]:
            path = os.path.join(r["folder"], f["file"])
            if os.path.exists(path):
                b.addLayout(box(IN.text(f["file"], "", False), IN.text(kinds.get(f["kind"], ""), wrap=False), 1,
                                IN.text(f"{os.path.getsize(path) / 1e6:.0f} MB".replace(".", ","), wrap=False), spacing=14))
        b.addWidget(IN.text(r["folder"]))
        b.addStretch(1)

    def _show(self, r: dict) -> None:
        self.rec = r
        self.fill_done()

    def _open(self, r: dict, program: bool) -> None:
        import sistema
        f = next((os.path.join(r["folder"], x["file"]) for x in r["files"] if x["kind"] == "program"), "")
        if not (sistema.open_path(f if program else r["folder"])):
            self._said({"kind": "error", "text": "No se encuentra: puede que se haya movido."})

    # ------------------------------------------------------------ al día
    def _said(self, n: dict) -> None:
        self.said = n
        self._notes()
        self.changed.emit()

    def _answer(self, n: dict) -> QWidget:
        ok = IN.button("Entendido", lambda: (setattr(self, "said", None), self._notes()))
        bye = next((s for s in reversed(self.p["scenes"]) if s["kind"] == "card"), None) if self.p else None
        if not n.get("close") or not self.desk.recording:
            return ok
        w = QWidget()                                    # queda poca batería y se está grabando: despedirse y acabar bien
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        if bye:
            v.addWidget(IN.button("Escena de despedida", lambda: self.desk.send(scene=bye["id"])))
        v.addWidget(IN.button("Terminar bien", self.stop, "inMain"))
        v.addWidget(ok)
        return w

    def _notes(self) -> None:
        for lay, k in ((self.b_said, "begin"), (self.s_note, "set"), (getattr(self, "d_note", None), "desk")):
            if lay is None or k != self.where:
                continue
            clear(lay)
            if self.said:
                n = self.said
                lay.addWidget(IN.notice(n["kind"], n["text"], "", self._answer(n)))

    def _state(self) -> None:
        if self.p is None or not hasattr(self, "b_rec"):
            return
        st, p, on = self.desk.state, self.p, self.desk.on
        live = bool(st.get("cams"))
        for i, v in (st.get("levels") or {}).items():
            self.top[i] = max(v, self.top.get(i, -99.0)) if time.monotonic() - self.lit > 3 else -99.0
        if (self.told, self.where) != (now := repr(self.said), self.where) or self.where != getattr(self, "_told_at", ""):
            self.told, self._told_at = now, self.where
            self._notes()
        self._trial_step()
        if self.where == "set":
            for i, b in self.set_bars.items():
                b.put(st.get("levels", {}).get(i, -99.0))
            for c in p["cams"]:
                s = st.get("cams", {}).get(c["id"])
                lb, w = self.set_state.get(c["id"]), self.set_pics.get(c["id"])
                if lb is not None:
                    lb.setText("" if s is None else "✓  Conectada" if s["ok"] else "Sin imagen" + (f": {s['why']}" if s["why"] else ""))
                    w.look(c["person"] or "Todos", "", "", "" if s and s["ok"] else "Encendiendo…" if on and not s else "Apagada" if not on else "Sin imagen")
            rows = self.rows() if live else []
            sig = repr(rows) + str(on)
            if sig != getattr(self, "_rows", "") or not self.s_rows.count():
                self._rows = sig
                clear(self.s_rows)
                if not live:
                    self.s_rows.addWidget(IN.text("Encendiendo…" if on else "Al encender se comprueba todo: cámaras, micrófonos y sitio en el disco."))
                for r in rows:
                    self.s_rows.addLayout(self._check_row(r))
            self.b_on.setText("Ir a la mesa" if on else "Encender cámaras y micrófonos")
            self.b_on.setEnabled(bool(p["cams"]) and (live or not on))
            self.b_off.setVisible(on and not self.desk.recording)
        elif self.where == "desk":
            self._desk_state(st, p, on, live)
        self._outside()

    @staticmethod
    def _check_row(r: dict) -> QHBoxLayout:
        s = QLabel()
        s.setPixmap(IN.mark(r["kind"]))
        s.setFixedWidth(18)
        t = QVBoxLayout()
        t.setSpacing(0)
        t.addWidget(IN.text(r["text"], ""))
        if r["more"]:
            t.addWidget(IN.text(r["more"]))
        h = box(s, spacing=8)
        h.setAlignment(s, Qt.AlignTop)
        h.addLayout(t, 1)
        return h

    def _desk_state(self, st: dict, p: dict, on: bool, live: bool) -> None:
        rec, scene, offer = st.get("state") in ("starting", "recording"), st.get("scene", ""), st.get("offer", "")
        s = P.scene(p, scene)
        dark = "" if live else "Encendiendo…" if on else ("La cámara está apagada" if p["one"] else "Las cámaras están apagadas")
        self.big.look(("Sale: " if not p["one"] else "") + P.scene_name(p, s) if live and not p["one"] else "", U.OUT if rec else "", "", dark)
        if not p["simple"]:
            if self.next == scene:
                self.next = ""
            nxt = offer or self.next
            self.nxt.look(("Propone: " if offer else "Después: ") + P.scene_name(p, P.scene(p, nxt)) if nxt else "Lo siguiente", U.NEXT if nxt else "", "",
                          "" if nxt and live else "Toca una escena y la verás aquí antes de que salga" if p["mode"] == "hand" else "Aquí verás lo que propone" if p["mode"] == "offer"
                          else "Cambia solo. Si tocas una escena, sale al momento.")
            self.b_cut.setEnabled(bool(nxt) and live)
        for k, x in enumerate(p["scenes"]):
            w = self.scene_pics.get(x["id"])
            if w is not None:
                w.look(P.scene_name(p, x), U.OUT if live and x["id"] == scene else U.NEXT if x["id"] == (offer or self.next) else "", str(k + 1) if k < 9 else "",
                       "" if live or x["kind"] == "card" else "Apagada")
        for m in p["mics"]:
            if m["id"] in self.desk_bars:
                self.desk_bars[m["id"]].put(st.get("levels", {}).get(m["id"], -99.0), m["mute"])
        for i, b in self.title_btn.items():
            t = next((t for t in p["titles"] if t["id"] == i), None)
            put = st.get("title") == i
            if t and b.objectName() != ("castOn" if put else ""):
                b.setObjectName("castOn" if put else "")
                b.setText(("Quitar: " if put else "") + (t["a"] or t["b"]))
                b.style().unpolish(b)
                b.style().polish(b)
            b.setEnabled(live)
        if self.l_why is not None:
            self.l_why.setText(st.get("why") or WHAT[p["mode"]])
        for x, b in self.follow_btn.items():
            on_it = st.get("follow") == x
            b.setEnabled(live)
            if b.objectName() != ("castOn" if on_it else ""):
                b.setObjectName("castOn" if on_it else "")
                b.style().unpolish(b)
                b.style().polish(b)
        stopping = st.get("state") == "stopping"
        self.b_rec.setText("Guardando…" if stopping else "Terminar" if rec else "Grabar" if on else "Encender la cámara" if p["one"] else "Encender")
        self.b_rec.setObjectName("castRec" if on else "inMain")
        if self.b_rec.property("was") != on:
            self.b_rec.setProperty("was", on)
            self.b_rec.style().unpolish(self.b_rec)
            self.b_rec.style().polish(self.b_rec)
        self.b_rec.setEnabled(not stopping and (live or not on) and bool(p["cams"]))
        free = float(st.get("free") or 0)
        slow = st.get("missed", 0) > p["fps"]
        self.l_rec.setText("El equipo va muy justo: cierra otros programas." if slow else f"{clock(st.get('seconds', 0))} · Queda sitio para {RD.left(p, free)}." if rec and free else
                           f"Cabe {RD.left(p, free)}. No sale a internet: se queda aquí." if live and free else "Nada se graba ni sale de tu equipo hasta que tú lo digas.")
        self.b_on2.setVisible(on and not rec and not stopping)

    def _outside(self) -> None:
        key = (self.desk.on, self.desk.state.get("state"), int(self.desk.state.get("seconds") or 0))
        if key != getattr(self, "_key", None):
            self._key = key
            self.changed.emit()

    # ------------------------------------------------------------ las imágenes
    def _pictures(self) -> None:
        if not self.desk.on or self.p is None:
            return
        n, a = self.desk.picture(0, self.seen.get("prog", 0))
        self.seen["prog"] = n
        if a is not None:
            if self.where == "desk":
                self.big.put(a)
            if self.tv is not None:
                self.tv.put(a)
        fresh = set()
        for k, c in enumerate(self.p["cams"]):
            n, a = self.desk.picture(1 + k, self.seen.get(c["id"], 0))
            self.seen[c["id"]] = n
            if a is not None:
                self.shots[c["id"]] = a
                fresh.add(c["id"])
        if self.where == "set":
            for i in fresh & set(self.set_pics):
                self.set_pics[i].put(self.shots[i])
        elif self.where == "desk":
            nxt = self.desk.state.get("offer") or self.next
            for x in self.p["scenes"]:
                i = x["id"]
                w = self.scene_pics.get(i)
                if w is not None and (fresh & set(x["cams"]) or w.im is None):
                    w.put(self.scene_picture(x))
                if i == nxt and not self.p["simple"] and (fresh & set(x["cams"]) or getattr(self, "_nx", "") != i):
                    self._nx = i
                    self.nxt.put(self.scene_picture(x))

    def scene_picture(self, x: dict) -> np.ndarray | None:
        if x["kind"] == "card":
            if x["id"] not in self.small:
                self.small[x["id"]] = X.bgr(X.card(x["title"] or x["name"], x["sub"], 640, 360))
            return self.small[x["id"]]
        got = [self.shots.get(c) for c in x["cams"]]
        if any(a is None for a in got):
            return None
        if x["kind"] == "cam":
            return got[0]
        w = got[0].shape[1]
        return np.hstack([a[:, w // 4:w // 4 + w // 2] for a in got])

    # ------------------------------------------------------------ irse
    def may_close(self) -> bool:
        if not self.desk.recording:
            return True
        return QMessageBox.question(self, "Se está grabando", "Se está grabando. ¿Terminar y guardar?") == QMessageBox.Yes

    def shutdown(self) -> None:
        if self.gone:
            return
        self.gone = True
        self.paint_on.stop()
        self.save()
        self.close_tv()
        self.desk.stopped.disconnect(self._ended)    # lo que quede por pasar a MP4 se acaba la próxima vez
        self.desk.close()

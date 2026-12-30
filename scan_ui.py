"""«Escanear»: del móvil o de unas fotos a un modelo 3D (Qt). Una sola ventana para todos los accesos (LIBRARY, SCULPT, PRODUCT y TATTOO).

    open_scan(shell, "object")          # la trae delante si ya está abierta

Tus escaneos → Las fotos (QR, archivos, vídeo o `.pfscan`) → Haciendo el modelo → El modelo (tamaño, dónde faltan fotos, abrir y exportar). Todo lo que tarda va en
un hilo con Cancelar; se puede seguir trabajando en PhootFlow. De fábrica solo hay «Objeto»: rostro y antebrazo se encienden aquí, piden permiso
cada vez y no salen de `scan.store`, donde van cifrados.
"""
from __future__ import annotations

import os

import numpy as np
from PySide6.QtCore import QSettings, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPalette, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QGridLayout, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QProgressBar, QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

import icons as I
import qt_threads
import theme as T
import workspaces.view_kit as VK
from scan import package as PK
from scan import receive as RX
from scan import session as SE
from scan import store as ST
from scan.build import Cancelled
from scan.cameras import ScanError
from textos import claro

TITLE = "Escanear"
KINDS = (("object", "Objeto", "part3d", "Una taza, un zapato, una pieza. Mate y con dibujo sale mejor; con brillo o transparente, mal."),
         ("forearm", "Antebrazo", "lock", "De la muñeca al codo, para probar un tatuaje. Privado."), ("face", "Rostro", "lock", "Tu cara, para esculpir. Privado."))
PHOTOS = "Fotos (*.jpg *.jpeg *.png *.webp *.tif *.tiff *.heic *.heif *.hif)"
PRIVATE_ON = "escaneo/personas"
WHATS = (("height", "El alto"), ("width", "El ancho mayor, visto desde arriba"), ("points", "Entre dos puntos que marco"))
LIST, TAKE, WORK, SHOW = range(4)


class Job(QThread):
    step = Signal(float, str)
    ended = Signal(object, str)               # el resultado y, si ha fallado, por qué; cancelado = (None, "")

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn, self.off = fn, False
        qt_threads.finish_on_quit(self, self.cancel)

    def cancel(self) -> None:
        self.off = True

    def run(self) -> None:
        try:
            got = self.fn(lambda x, t: self.step.emit(float(x), t), lambda: self.off)
        except Cancelled:
            self.ended.emit(None, "")
        except (ScanError, OSError, RuntimeError, MemoryError) as e:
            self.ended.emit(None, str(e) if isinstance(e, ScanError) else claro(e))
        except Exception as e:  # noqa: BLE001 — un fallo nuestro tampoco puede dejar la ventana esperando
            import traceback
            traceback.print_exc()
            self.ended.emit(None, f"No se ha podido terminar. Las fotos siguen guardadas. ({type(e).__name__})")
        else:
            self.ended.emit(got, "")


def qr_pixmap(a: np.ndarray, side: int) -> QPixmap:
    a = np.ascontiguousarray(a)
    im = QImage(a.data, a.shape[1], a.shape[0], a.shape[1], QImage.Format_Grayscale8).copy()
    return QPixmap.fromImage(im).scaled(side, side, Qt.KeepAspectRatio, Qt.FastTransformation)


class PermissionDialog(QDialog):
    """El permiso de una persona, cada vez. Sin las dos casillas no se sigue."""

    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(TITLE)
        self.setMinimumWidth(480)
        v = QVBoxLayout(self)
        t = QLabel(f"Escanear {SE.KINDS_SAY[kind]} de una persona")
        t.setObjectName("h1")
        v.addWidget(t)
        v.addWidget(VK.note("Es un dato personal. Se guarda cifrado en este PC, no se sube a ninguna nube, no lo ve la IA y no se puede compartir. Puedes borrarlo para siempre "
                            "cuando quieras.", "muted"))
        self.who = QLineEdit()
        self.who.setPlaceholderText("De quién es (opcional)")
        self.adult = QCheckBox("Es una persona adulta")
        self.agrees = QCheckBox("Ha dado su permiso para este escaneo")
        for w in (self.who, self.adult, self.agrees):
            v.addWidget(w)
        self.bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.bb.button(QDialogButtonBox.Ok).setText("Continuar")
        self.bb.button(QDialogButtonBox.Cancel).setText("Cancelar")
        self.bb.accepted.connect(self.accept)
        self.bb.rejected.connect(self.reject)
        v.addWidget(self.bb)
        for w in (self.adult, self.agrees):
            w.toggled.connect(self._sync)
        self._sync()

    def _sync(self, *_a) -> None:
        self.bb.button(QDialogButtonBox.Ok).setEnabled(self.adult.isChecked() and self.agrees.isChecked())

    def consent(self) -> dict:
        return ST.consent(self.who.text(), self.adult.isChecked(), self.agrees.isChecked())


class ScanWindow(QWidget):
    arrived = Signal(str)                     # lo que cuenta el hilo de la red, pasado al de la ventana
    done = Signal(str)                        # un escaneo con su modelo ya guardado

    def theme_changed(self) -> None:
        pal = self.palette()
        pal.setColor(QPalette.Window, QColor(T.BG))
        self.setPalette(pal)

    def __init__(self, cfg_dir: str, shell=None, parent=None):
        super().__init__(parent, Qt.Window)
        self.cfg, self.shell, self.s = cfg_dir, shell, ST.Store(cfg_dir)
        self.qs = QSettings("PhootFlow", "PhootFlow")
        self.sid, self.job, self.rx = "", None, None
        self.viewer = None
        self._ends = None
        self.setWindowTitle(TITLE)
        self.theme_changed()
        self.setAutoFillBackground(True)
        self.resize(980, 680)
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 20, 24, 18)
        v.setSpacing(12)
        h = QHBoxLayout()
        self.b_back = VK.button("Tus escaneos", "ghost", "folder")
        self.b_back.clicked.connect(self.show_list)
        self.head = QLabel(TITLE)
        self.head.setObjectName("h1")
        h.addWidget(self.head, 1)
        h.addWidget(self.b_back)
        v.addLayout(h)
        self.stack = QStackedWidget()
        for w in (self._list(), self._take(), self._work(), self._show()):
            self.stack.addWidget(w)
        v.addWidget(self.stack, 1)
        self.arrived.connect(self._arrived)
        self.clock = QTimer(self, interval=1000)
        self.clock.timeout.connect(self._tick)
        self.show_list()

    # ------------------------------------------------------------------ avisos (se sustituyen en las pruebas)
    def _say(self, text: str) -> None:
        QMessageBox.information(self, TITLE, text)

    def _ask(self, text: str, yes: str) -> bool:
        b = QMessageBox(QMessageBox.Question, TITLE, text, parent=self)
        ok = b.addButton(yes, QMessageBox.AcceptRole)
        b.setDefaultButton(b.addButton("Cancelar", QMessageBox.RejectRole))
        b.exec()
        return b.clickedButton() is ok

    def _permission(self, kind: str) -> dict | None:
        d = PermissionDialog(kind, self)
        return d.consent() if d.exec() == QDialog.Accepted else None

    def _files(self, title: str, flt: str, many: bool = False) -> list[str]:
        if many:
            return QFileDialog.getOpenFileNames(self, title, "", flt)[0]
        p = QFileDialog.getOpenFileName(self, title, "", flt)[0]
        return [p] if p else []

    # ------------------------------------------------------------------ 1. tus escaneos
    def _list(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        v.addWidget(VK.note("Haz fotos con cualquier móvil dando la vuelta y sal con un modelo 3D a tamaño real y con color. Todo se hace en este PC.", "muted"))
        g = QHBoxLayout()
        g.setSpacing(10)
        self.cards = {}
        for k, name, icon, text in KINDS:
            c = VK.Card()
            t = QLabel(name)
            t.setObjectName("h1")
            c.add(t)
            c.add(VK.note(text, "muted"), 1)
            b = VK.button("Escanear", "primary" if k == "object" else "ghost", icon)
            b.setAccessibleName(f"Escanear {name.lower()}")
            b.clicked.connect(lambda _=False, x=k: self.new(x))
            c.add(b)
            self.cards[k] = (c, b)
            g.addWidget(c, 1)
        v.addLayout(g)
        self.people = QCheckBox("Permitir escanear a personas (rostro y antebrazo)")
        self.people.setChecked(self.qs.value(PRIVATE_ON, False, bool))
        self.people.toggled.connect(self.set_people)
        v.addWidget(self.people)
        self.rows = QListWidget()
        self.rows.setAccessibleName("Tus escaneos")
        self.rows.setSpacing(2)
        self.rows.itemActivated.connect(lambda i: self.open(i.data(Qt.UserRole)))
        self.rows.currentItemChanged.connect(lambda *_: self._list_buttons())
        v.addWidget(self.rows, 1)
        h = QHBoxLayout()
        self.b_open = VK.button("Abrir", "ghost", "open")
        self.b_open.clicked.connect(lambda: self.open(self._row()))
        self.b_name = VK.button("Cambiar el nombre…", "ghost")
        self.b_name.clicked.connect(self.rename)
        self.b_del = VK.button("Borrar para siempre…", "ghost", "trash")
        self.b_del.clicked.connect(lambda: self.delete(self._row()))
        for b in (self.b_open, self.b_name, self.b_del):
            h.addWidget(b)
        h.addStretch(1)
        v.addLayout(h)
        return w

    def set_people(self, on: bool) -> None:
        if on and not self._ask("Un rostro o un cuerpo son datos personales. Se guardarán cifrados en este PC, se pedirá permiso cada vez y solo valen para personas adultas.\n\n"
                                "De momento es solo para ti: con clientes, hasta que lo revise un abogado, no.", "Permitirlo"):
            self.people.blockSignals(True)
            self.people.setChecked(False)
            self.people.blockSignals(False)
            on = False
        self.qs.setValue(PRIVATE_ON, on)
        self._people()

    def _people(self) -> None:
        for k in PK.PRIVATE:
            self.cards[k][1].setEnabled(self.people.isChecked())

    def _row(self) -> str:
        i = self.rows.currentItem()
        return i.data(Qt.UserRole) if i else ""

    def _list_buttons(self) -> None:
        i = self.rows.currentItem()
        self.b_open.setEnabled(bool(i) and not i.data(Qt.UserRole + 1))
        self.b_name.setEnabled(bool(i) and not i.data(Qt.UserRole + 1))
        self.b_del.setEnabled(bool(i))

    def show_list(self) -> None:
        if self.job is not None:
            return
        self._quiet()
        self.sid = ""
        self.head.setText(TITLE)
        self.b_back.hide()
        self.rows.clear()
        for d in self.s.listing():
            size = d.get("size")
            state = d.get("error") if not d["kind"] else (_size(size) if size else "Falta ponerle una medida" if d.get("report") else f"{len(d['photos'])} fotos, sin modelo")
            i = QListWidgetItem(I.icon("lock" if d["kind"] in PK.PRIVATE or not d["kind"] else "part3d", 18),
                                f"{d['name']}   ·   {PK.KINDS.get(d['kind'], '')}   ·   {state}" if d["kind"] else f"{d['name']}   ·   {state}")
            i.setData(Qt.UserRole, d["id"])
            i.setData(Qt.UserRole + 1, "" if d["kind"] else "roto")
            self.rows.addItem(i)
        if self.rows.count():
            self.rows.setCurrentRow(0)
        self._list_buttons()
        self._people()
        self.stack.setCurrentIndex(LIST)

    def new(self, kind: str) -> bool:
        if self.job is not None:
            return False
        ok = None
        if kind in PK.PRIVATE:
            if not self.people.isChecked():
                self._say("Escanear a personas está apagado. Enciéndelo abajo de las tarjetas.")
                return False
            ok = self._permission(kind)
            if ok is None:
                return False
        try:
            self.sid = self.s.create(kind, permission=ok)
        except (ScanError, OSError, RuntimeError) as e:
            self._say(claro(e))
            return False
        self.show_take()
        return True

    def open(self, sid: str) -> None:
        if not sid or self.job is not None:
            return
        try:
            d = self.s.load(sid)
        except ScanError as e:
            self._say(str(e))
            return
        self.sid = sid
        if self.s.has(sid, SE.RAW):
            self.show_model()
        else:
            self.show_take()
        self.head.setText(d["name"])

    def rename(self) -> None:
        sid = self._row()
        if not sid:
            return
        name, ok = QInputDialog.getText(self, TITLE, "Nombre", text=self.s.load(sid)["name"])
        if ok and name.strip():
            d = self.s.change(sid, name=name.strip()[:80])
            if d.get("measure"):
                SE.size(self.s, sid, d["measure"], d.get("check"))                           # el nombre también va dentro del GLB
            self.show_list()

    def delete(self, sid: str) -> None:
        if sid and self._ask("Se borran las fotos y el modelo de este PC, sin pasar por la Papelera. Lo que ya hayas exportado o abierto en otro módulo no se toca. No se puede deshacer.",
                             "Borrar para siempre"):
            try:
                self.s.delete(sid)
            except (ScanError, OSError) as e:
                self._say(claro(e))
            self.show_list()

    # ------------------------------------------------------------------ 2. las fotos
    def _take(self) -> QWidget:
        w = QWidget()
        g = QGridLayout(w)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(14)
        a = VK.Card("Desde el móvil")
        self.qr = QLabel()
        self.qr.setAlignment(Qt.AlignCenter)
        self.qr.setMinimumSize(300, 300)
        self.qr.setAccessibleName("Código QR para el móvil")
        a.add(self.qr)
        self.qr_say = VK.note("", "muted")
        self.qr_say.setTextInteractionFlags(Qt.TextSelectableByMouse)
        a.add(self.qr_say)
        self.b_qr = VK.button("Enseñar otro código", "ghost", "refresh")
        self.b_qr.clicked.connect(self.listen)
        a.lay.addStretch(1)
        a.add(self.b_qr)
        g.addWidget(a, 0, 0, 2, 1)
        b = VK.Card("Desde este PC")
        for text, icon, fn in (("Elegir las fotos…", "image", self.pick_photos), ("Sacarlas de un vídeo…", "events", self.pick_video),
                               ("Abrir un archivo del móvil (.pfscan)…", "open", self.pick_package)):
            x = VK.button(text, "ghost", icon)
            x.clicked.connect(lambda _=False, f=fn: f())
            b.add(x)
        b.add(VK.note("Se copian; las tuyas no se tocan. A la copia se le quita la ubicación.", "muted"))
        g.addWidget(b, 0, 1)
        c = VK.Card("Las fotos")
        self.count = QLabel("")
        self.count.setObjectName("h1")
        self.count.setWordWrap(True)
        c.add(self.count)
        self.came = VK.note("", "muted")
        c.add(self.came)
        self.guide = QVBoxLayout()
        c.lay.addLayout(self.guide)
        c.lay.addStretch(1)
        self.b_make = VK.button("Hacer el modelo", "primary", "part3d")
        self.b_make.clicked.connect(self.make)
        c.add(self.b_make)
        g.addWidget(c, 1, 1)
        g.setColumnStretch(0, 1)
        g.setColumnStretch(1, 1)
        g.setRowStretch(1, 1)
        return w

    def show_take(self) -> None:
        self._quiet()
        d = self.s.load(self.sid)
        self.head.setText(d["name"])
        self.b_back.show()
        self.came.setText("")
        self.stack.setCurrentIndex(TAKE)
        self._photos()
        self._fill_weak(self.guide, d, 3)
        self.listen()

    def _photos(self) -> None:
        d = self.s.load(self.sid)
        n, made = len(d["photos"]), d.get("made") or 0
        why = SE.ready(self.s, self.sid)
        self.count.setText("Aún no hay fotos" if not n else f"{n} fotos" + (f", {n - made} nuevas" if made and n > made else ""))
        self.b_make.setText("Rehacer el modelo" if made else "Hacer el modelo")
        self.b_make.setEnabled(not why and self.job is None)
        if why:
            self.came.setText(why)

    def listen(self) -> None:
        """Enseña un código nuevo. Se cierra al salir de esta página, al terminar el envío o al caducar."""
        self._quiet()
        kind = self.s.load(self.sid)["kind"]
        self.rx = RX.Receiver(lambda k, _d: self.arrived.emit(k), (kind,))
        try:
            self.rx.start()
        except ScanError as e:
            self.rx = None
            self.qr.setText("")
            self.qr_say.setText(str(e))
            return
        ST.Pairs(self.cfg).keep(self.rx.pair, self.rx.key)
        self.qr.setPixmap(qr_pixmap(self.rx.qr(), 300))
        self.clock.start()
        self._tick()

    def _tick(self) -> None:
        if self.rx is None:
            return
        left = int(self.rx.left)
        if left <= 0:
            self._quiet()
            self.qr_say.setText("El código ha caducado. Pide otro.")
            return
        private = self.s.load(self.sid)["kind"] in PK.PRIVATE
        how = "Léelo desde la app de PhootFlow, en «Escanear»: las fotos van cifradas." if private else "Apunta con la cámara del móvil, o léelo desde la app de PhootFlow."
        self.qr_say.setText(f"{how} El móvil y el PC tienen que estar en la misma Wi-Fi. Si Windows pregunta, permite las redes privadas. Vale {left // 60 + 1} min más.")

    def _quiet(self) -> None:
        r, self.rx = self.rx, None
        self.clock.stop()
        if r is not None:
            r.stop()
        if hasattr(self, "qr"):
            self.qr.clear()

    def _arrived(self, kind: str) -> None:
        if self.rx is None:
            return
        a = self.rx.arrival()
        if a is None:
            return
        self.came.setText(a.text() if kind == "done" else f"Llegando: {len(a.photos)} de {a.expected}…")
        if kind == "done":
            self._quiet()
            self.qr_say.setText("Ya han llegado. Para enviar más, pide otro código.")
            self._added(SE.add_arrival(self.s, self.sid, a))

    def _added(self, r: dict) -> None:
        self._photos()
        t = f"{r['new']} fotos nuevas." if r["new"] else "No hay ninguna foto nueva."
        if r.get("same"):
            t += f" {r['same']} ya estaban."
        if r["bad"]:
            t += f" {len(r['bad'])} no han servido: " + ", ".join(f"{n} ({w})" for n, w in r["bad"][:5]) + ("…" if len(r["bad"]) > 5 else ".")
        why = SE.ready(self.s, self.sid)
        self.came.setText("\n".join([t, *r.get("notes", []), *([why] if why else [])]))

    def pick_photos(self) -> None:
        ps = self._files("Las fotos del objeto", PHOTOS, True)
        if ps:
            self.run("Copiando las fotos", lambda p, c: SE.add_photos(self.s, self.sid, ps, p, c), self._back_to_take)

    def pick_video(self) -> None:
        ps = self._files("El vídeo", "Vídeos (*.mp4 *.mov *.m4v *.mkv *.webm)")
        if ps:
            self.run("Buscando las mejores imágenes del vídeo", lambda p, c: SE.add_video(self.s, self.sid, ps[0], p, c), self._back_to_take)

    def pick_package(self) -> None:
        ps = self._files("El archivo del móvil", "Escaneo de PhootFlow (*.pfscan)")
        if ps:
            self.run("Abriendo el archivo", lambda _p, _c: SE.add_arrival(self.s, self.sid, PK.read(ps[0], ST.Pairs(self.cfg).key)), self._back_to_take)

    def _back_to_take(self, r) -> None:
        self.show_take()
        if r is not None:
            self._added(r)

    # ------------------------------------------------------------------ 3. trabajando
    def _work(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addStretch(1)
        self.doing = QLabel("")
        self.doing.setObjectName("h1")
        self.doing.setAlignment(Qt.AlignCenter)
        v.addWidget(self.doing)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        v.addWidget(self.bar)
        self.while_ = VK.note("Suele tardar varios minutos. Puedes seguir trabajando en PhootFlow: esta ventana puede quedarse detrás.", "muted")
        self.while_.setAlignment(Qt.AlignCenter)
        v.addWidget(self.while_)
        self.b_stop = VK.button("Cancelar", "ghost", "stop")
        self.b_stop.clicked.connect(self.stop)
        h = QHBoxLayout()
        h.addStretch(1)
        h.addWidget(self.b_stop)
        h.addStretch(1)
        v.addLayout(h)
        v.addStretch(2)
        return w

    def run(self, text: str, fn, then, long: bool = False) -> None:
        if self.job is not None:
            return
        self._quiet()
        self.doing.setText(text)
        self.bar.setValue(0)
        self.while_.setVisible(long)
        self.b_stop.setEnabled(True)
        self.b_back.hide()
        self.stack.setCurrentIndex(WORK)
        j = self.job = Job(fn)

        def end(got, err):
            self.job = None
            j.wait()
            then(got)
            if err:
                self._say(err)
        self._ends = end                                                                     # sin esta referencia, la conexión se queda sin a quién llamar
        j.step.connect(self._step)
        j.ended.connect(self._ended)
        j.start()

    def _step(self, x: float, text: str) -> None:
        if self.job is not None and not self.job.off:
            self.bar.setValue(int(x * 1000))
            self.doing.setText(text)

    def _ended(self, got, err: str) -> None:
        f, self._ends = self._ends, None
        if f is not None:
            f(got, err)

    def stop(self) -> None:
        if self.job is not None:
            self.job.cancel()
            self.b_stop.setEnabled(False)
            self.doing.setText("Cancelando… Lo hecho hasta ahora se guarda")

    def make(self) -> None:
        def then(got):
            if got is None:
                self.show_take()
            else:
                self.show_model()
                self.done.emit(self.sid)
        self.run("Preparando", lambda p, c: SE.make(self.s, self.sid, p, c), then, True)

    # ------------------------------------------------------------------ 4. el modelo
    def _show(self) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(14)
        self.place = QVBoxLayout()
        h.addLayout(self.place, 1)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFixedWidth(360)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        side = QWidget()
        v = QVBoxLayout(side)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(12)
        c = VK.Card("Tamaño real")
        self.size_say = QLabel("")
        self.size_say.setObjectName("h1")
        self.size_say.setWordWrap(True)
        c.add(self.size_say)
        self.what, self.mm = QComboBox(), self._mm()
        self.what2, self.mm2 = QComboBox(), self._mm()
        for k, t in WHATS:
            self.what.addItem(t, k)
        self.what2.addItem("Ninguna", "")
        for k, t in WHATS[:2]:
            self.what2.addItem(t, k)
        c.add(VK.note("Una medida que conozcas", "muted"))
        c.add(self.what)
        c.add(self.mm)
        self.mark = VK.note("Marca los dos puntos en el modelo.", "warn")
        c.add(self.mark)
        c.add(VK.note("Otra, para comprobar", "muted"))
        c.add(self.what2)
        c.add(self.mm2)
        self.b_size = VK.button("Poner el tamaño", "primary", "check")
        self.b_size.clicked.connect(self.put_size)
        c.add(self.b_size)
        v.addWidget(c)
        self.what.currentIndexChanged.connect(lambda _i: self._measuring())
        self.what2.currentIndexChanged.connect(lambda _i: self._measuring())
        for m in (self.mm, self.mm2):
            m.valueChanged.connect(lambda _v: self._measuring())
        c = VK.Card("Cómo ha salido")
        self.told = VK.note("", "muted")
        c.add(self.told)
        self.weak = QVBoxLayout()
        c.lay.addLayout(self.weak)
        self.b_more = VK.button("Añadir fotos", "ghost", "plus", "Solo se trabaja con las nuevas")
        self.b_more.clicked.connect(self.show_take)
        c.add(self.b_more)
        v.addWidget(c)
        c = VK.Card("Abrir o guardar")
        self.outs = {}
        for k, text, icon in (("sculpt", "Abrir en SCULPT", "part3d"), ("render", "Abrir en RENDER", "part3d"), ("tattoo", "Probar un tatuaje en él", "part3d"),
                              ("library", "Verlo en LIBRARY", "library"), ("export", "Exportar en GLB…", "export")):
            b = VK.button(text, "ghost", icon)
            b.clicked.connect(lambda _=False, x=k: self.out(x))
            self.outs[k] = b
            c.add(b)
        self.locked = VK.note("Privado: no se abre en LIBRARY, SCULPT ni RENDER, porque desde allí se puede compartir o enseñar a la IA.", "muted")
        c.add(self.locked)
        v.addWidget(c)
        v.addStretch(1)
        area.setWidget(side)
        h.addWidget(area)
        return w

    @staticmethod
    def _mm() -> QDoubleSpinBox:
        s = QDoubleSpinBox(decimals=1, minimum=0, maximum=5000, value=0, suffix=" mm")
        s.setSpecialValueText("Escribe los milímetros")
        return s

    def show_model(self) -> None:
        self._quiet()
        d = self.s.load(self.sid)
        self.head.setText(d["name"])
        self.b_back.show()
        self.stack.setCurrentIndex(SHOW)
        for c, m, x in ((self.what, self.mm, d.get("measure")), (self.what2, self.mm2, d.get("check"))):
            for w in (c, m):
                w.blockSignals(True)
            c.setCurrentIndex(max(0, c.findData("points" if (x or {}).get("points") else (x or {}).get("what", ""))))
            m.setValue((x or {}).get("mm") or 0)
            for w in (c, m):
                w.blockSignals(False)
        self.marked = (d.get("measure") or {}).get("points")
        self._view()
        self._told(d)

    def _told(self, d: dict) -> None:
        size = d.get("size")
        self.size_say.setText(_size(size) if size else "Aún no tiene tamaño")
        self.told.setText("\n\n".join(SE.say(d)))
        self._fill_weak(self.weak, d, 5)
        private = d["kind"] in PK.PRIVATE
        for k, b in self.outs.items():
            b.setVisible(not private or k in ("export", "tattoo") and not (k == "tattoo" and d["kind"] == "face"))
            b.setEnabled(bool(size) and (k == "export" or self.shell is not None))
            b.setToolTip("" if size else "Antes hay que poner una medida")
        self.locked.setVisible(private)
        self._measuring()

    def _view(self) -> None:
        if self.viewer is None:
            from render3d.viewer import SceneViewer
            self.viewer = SceneViewer()
            self.viewer.measured.connect(self._marked)
            self.place.addWidget(self.viewer, 1)
        try:
            self.viewer.set_scene(SE.view_scene(self.s, self.sid))
        except ScanError as e:
            self._say(str(e))

    def _measuring(self) -> None:
        pts = self.what.currentData() == "points"
        self.mark.setVisible(pts)
        if self.viewer is not None:
            self.viewer.set_tool("measure" if pts else "select")
        self.mark.setText("Marca dos puntos en el modelo." if not self.marked else "Puntos marcados. Vuelve a pulsar en el modelo para cambiarlos.")
        same = self.what2.currentData() == self.what.currentData()
        two = bool(self.what2.currentData())
        self.mm2.setVisible(two)
        self.b_size.setEnabled(self.mm.value() > 0 and not (pts and not self.marked) and not same and (not two or self.mm2.value() > 0))

    def _marked(self, m) -> None:
        if m and self.what.currentData() == "points" and self.sid:
            self.marked = SE.points_measure(self.s, self.sid, m["a"], m["b"], 1)["points"]
            self._measuring()

    def put_size(self) -> None:
        pts = self.what.currentData() == "points"
        m = {"mm": self.mm.value(), **({"points": self.marked} if pts else {"what": self.what.currentData()})}
        k = self.what2.currentData()
        try:
            d = SE.size(self.s, self.sid, m, {"what": k, "mm": self.mm2.value()} if k else None)
        except (ScanError, OSError) as e:
            self._say(claro(e))
            return
        self._view()
        self._told(d)
        if d["kind"] not in PK.PRIVATE:
            from library import exports as LE
            LE.record_export(SE.model_file(self.s, self.sid), module="scan", cfg_dir=self.cfg)

    def _fill_weak(self, lay, d: dict, most: int) -> None:
        """Dónde faltan fotos, con la foto de al lado para saber dónde ponerse."""
        VK.clear_layout(lay)
        for z in ((d.get("report") or {}).get("weak") or [])[:most]:
            w = QWidget()
            h = QHBoxLayout(w)
            h.setContentsMargins(0, 0, 0, 0)
            im = QLabel()
            im.setFixedSize(72, 72)
            im.setAlignment(Qt.AlignCenter)
            p = QPixmap()
            try:
                p.loadFromData(self.s.get(self.sid, "fotos/" + z["near"]))
            except ScanError:
                pass
            if not p.isNull():
                im.setPixmap(p.scaled(72, 72, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            how = "" if z["why"] == "bad" else " Ponte como en esta foto y " + ("rodea el objeto hacia tu derecha." if z["turn"] > 0 else
                                                                              "sube la cámara." if z["tilt"] > 0 else "baja la cámara.")
            h.addWidget(im)
            h.addWidget(VK.note(z["text"] + how, "muted"), 1)
            lay.addWidget(w)

    def out(self, where: str) -> None:
        d = self.s.load(self.sid)
        try:
            if where == "export":
                self.export(d)
                return
            if where == "tattoo":
                if not self.shell.open_in("ws:tattoo", None):
                    return
                view = self.shell._ws_views()["ws:tattoo"]
                if d["kind"] == "object":
                    ok = view.bring_scan("object", SE.model_file(self.s, self.sid), d["name"])
                else:
                    with SE.lent(self.s, self.sid) as p:
                        ok = view.bring_scan(d["kind"], p, d["name"])
                if ok:
                    self.shell.window().raise_()
                else:
                    self._say("Abre o crea antes un proyecto en TATTOO STUDIO y vuelve a pulsarlo.")
                return
            path = SE.model_file(self.s, self.sid)
            if self.shell.open_in(where, path):
                self.shell.window().raise_()
        except (ScanError, OSError) as e:
            self._say(claro(e))

    def export(self, d: dict) -> None:
        import free_export as FE
        import free_export_ui as FEU
        if FEU.deny(self, "sculpt", FE.PRINT, "Exportar el escaneo en 3D (GLB)"):
            return
        private = d["kind"] in PK.PRIVATE
        if private and not self._ask("Este escaneo es de una persona. Al guardarlo fuera deja de estar cifrado y ya no se borra desde aquí.", "Exportarlo"):
            return
        p, _ = QFileDialog.getSaveFileName(self, "Exportar el modelo", d["name"] + ".glb", "GLB (*.glb)")
        if p:
            self.s.export(self.sid, p, agreed=private)
            if not private:
                import export_visible as EV
                EV.note_exports([p], SE.model_file(self.s, self.sid), "scan")

    # ------------------------------------------------------------------
    def closeEvent(self, e) -> None:
        if self.job is not None:                                                             # sigue trabajando detrás; al volver a abrir, está donde estaba
            e.ignore()
            self.hide()
            return
        self._quiet()
        super().closeEvent(e)

    def shutdown(self) -> None:
        self._quiet()
        if self.job is not None:
            self.job.cancel()
            self.job.wait()


def _size(v) -> str:
    return " × ".join(f"{x:.0f}" if x >= 100 else f"{x:.1f}".replace(".", ",") for x in v) + " mm (ancho, alto y fondo)"


def _cfg(shell) -> str:
    import library_ui as LU
    return LU._cfg_dir(shell)


def open_scan(shell, kind: str = "", sid: str = "") -> ScanWindow:
    """La única ventana de escaneo. `kind` empieza uno nuevo; `sid` abre uno guardado."""
    w = getattr(shell, "scan_window", None)
    if w is None:
        w = ScanWindow(_cfg(shell), shell, shell)
        shell.scan_window = w
    w.show()
    w.raise_()
    w.activateWindow()
    if w.job is None:
        if sid:
            w.open(sid)
        elif kind:
            w.new(kind)
        else:
            w.show_list()
    return w

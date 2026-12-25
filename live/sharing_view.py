"""«Invitados» (Qt): cómo les llegan las fotos a los invitados (lámina «Invitados por la wifi», PC 1 a 3; D-395, D-400).

Dos caminos con la misma página: «Por internet, con tu nube» (motor `cloud.Cloud`) y «Por la wifi del local» (aún por hacer: se ve y no se
puede elegir). La galería con servidor propio (`guests_view.GuestsPage`) queda aparte, para cuando se encienda.

- La red (espacio, conectar) nunca va en el hilo de la ventana. Subir lo hace el motor en el suyo.
- Cada aviso sale solo cuando pasa, con lo que se puede hacer.
- La caducidad la aplica PhootFlow al abrirse, y se dice así.
"""
from __future__ import annotations

import os
import threading
import time

from PySide6.QtCore import QObject, QSize, Qt, QThreadPool, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListView, QScrollArea, QVBoxLayout, QWidget)

import event_presets as EP
import event_presets_ui as PU
import theme as T
from assistant_ui import AVOID
from settings_link import open_settings, tr
from ui import FlowLayout
from workspaces import view_kit as VK

from . import cloud as N
from .guests_view import Bits, PhotoDelegate, PhotoModel, about, day, print_cards, save_about
from .now_view import _Load, _Loaded
from .ui_kit import Dot, Figure, Note, Option, Plain, QrView, count

MAKE_ROOM = "https://drive.google.com/drive/quota"
TELL_THEM = ("Si no te deja descargar las fotos, es Google: cuando baja mucha gente a la vez, frena las descargas un rato, a veces horas. "
             "Mientras tanto puedes verlas. Prueba más tarde con el mismo enlace.")
SAMPLE = 480                                                # píxeles de la foto con que se enseñan los presets


def size(n: float | None) -> str:
    """En GB de los de Google (mil millones), para que coincida con lo que se lee en Drive."""
    if n is None:
        return "—"
    if n < 10 ** 9 and n >= 0 and n < 10 ** 8:
        return f"{n / 10 ** 6:.1f}".replace(".", ",") + " MB" if n < 10 ** 7 else f"{n / 10 ** 6:.0f} MB"
    return f"{n / 10 ** 9:.1f}".replace(".", ",") + " GB"


class Bar(QWidget):
    """El sitio de Drive: lo ocupado y, encima, lo que van a ocupar las fotos."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(10)
        self.used = self.more = 0.0
        self.bad = False

    def set(self, used: float, more: float, bad: bool) -> None:
        self.used, self.more, self.bad = min(1, used), min(1, more), bad
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor(T.SURFACE_3))
        a = round(w * self.used)
        p.fillRect(0, 0, a, h, QColor(T.MUTED))
        p.fillRect(a, 0, min(w - a, max(3 if self.more else 0, round(w * self.more))), h, QColor(T.DANGER if self.bad else T.OK))
        p.end()


class _Session:
    """El primer «preset»: el que ya llevan las fotos de la sesión."""
    id, missing, mono = "", (), False

    def __init__(self, look: str):
        self.name = tr("Como en la sesión")
        self.desc = EP.label(look) if look and look != "Natural" else tr("tal como las revelas")


class _Said(QObject):
    done = Signal(object, object, str, str)                 # qué, resultado, código de error, detalle


class PresetsDialog(QDialog):
    """«Ver todos…»: los presets de color, sobre una foto del evento."""

    def __init__(self, parent, lib: EP.Library, picture, chosen: str, event: str):
        super().__init__(parent)
        self.setWindowTitle(tr("Con qué preset les llegan"))
        self.resize(860, 620)
        self.lib, self.picture, self.chosen, self.kind = lib, picture, chosen, event
        v = QVBoxLayout(self)
        self.find = QLineEdit()
        self.find.setPlaceholderText(tr("Buscar un preset"))
        self.find.setAccessibleName(tr("Buscar un preset"))
        self.find.setMinimumHeight(40)
        self.find.textChanged.connect(self.fill)
        v.addWidget(self.find)
        w = QWidget()
        f = FlowLayout(w)
        g = QButtonGroup(self)
        for k, name in [("", tr("Todos"))] + [(k, tr(n)) for k, n in EP.EVENTS.items()] + [("*", tr("Los míos"))]:
            b = Bits._chip(name)
            b.setChecked(k == event)
            b.clicked.connect(lambda _=False, k=k: self.show_event(k))
            g.addButton(b)
            f.addWidget(b)
        v.addWidget(w)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.NoFrame)
        v.addWidget(self.area, 1)
        self.cards: list[PU.Card] = []
        self.fill()

    def show_event(self, k: str) -> None:
        self.kind = k
        self.fill()

    def fill(self) -> None:
        text = self.find.text().strip()
        rows = self.lib.search(text) if text else self.lib.mine() if self.kind == "*" else self.lib.by_event(self.kind) if self.kind else self.lib.all()
        w = QWidget()
        g = QGridLayout(w)
        g.setSpacing(10)
        self.cards = []
        for i, p in enumerate(p for p in rows if p.spec and p.id != "look:Natural"):
            c = PU.Card(p, self.picture, small=True)
            c.setFixedHeight(130)
            c.mark(p.id == self.chosen)
            c.chosen.connect(self._pick)
            g.addWidget(c, i // 5, i % 5)
            self.cards.append(c)
        if not self.cards:
            g.addWidget(VK.note(tr("Aquí no hay ninguno."), "empty"), 0, 0)
        g.setRowStretch(g.rowCount(), 1)
        self.area.setWidget(w)

    def _pick(self, pid: str) -> None:
        self.chosen = pid
        self.accept()


class SharePage(Bits, VK.Page):
    show_photo = Signal(str)
    changed = Signal()                                      # el enlace: la sala lo enseña
    wall_qr = Signal(bool)

    def __init__(self, cfg: str):
        super().__init__(tr("Fotos para los invitados"), "")
        self.cfg, self.s, self.c, self.name = cfg, None, None, ""
        self.view = ""                                      # setup | open
        self.pid, self.pct, self.days = "", PU.DEFAULT_PCT, N.DAYS
        self.space: dict | None = None
        self.space_why = ""
        self.linking = False                                # se está dando permiso en el navegador
        self._editing = self._filling = False
        self._was = None
        self._sig: dict = {}
        self._thumbs: dict[tuple, QPixmap | None] = {}
        self._base = None                                   # la foto de muestra, revelada sin ningún look
        self._base_lk = threading.Lock()
        self.cell = QSize(150, 100)
        self.on_wall = lambda: False
        self.has_client = lambda: N.gdrive.Drive(self.cfg).has_client()
        self.is_connected = lambda: N.connected(self.cfg)
        self.connect_drive = lambda: N.gdrive.Drive(self.cfg).connect()
        self.painter = PU.Painter(self)
        self.painter.ready.connect(lambda _k: self._repaint())
        self.loaded = _Loaded()
        self.loaded.done.connect(self._thumb_ready)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.said_ = _Said()
        self.said_.done.connect(self._net_done, Qt.QueuedConnection)
        self.status = Dot("")
        self.head_row.addWidget(self.status, 0, Qt.AlignVCenter)
        self.b_side = self.ghost(tr("‹ Volver"))
        self.b_side.setMinimumHeight(40)
        self.b_side.clicked.connect(lambda: self._go("open"))
        self.alerts = QVBoxLayout()
        self.alerts.setSpacing(8)
        self.add(self.alerts)
        self.w = {"setup": self._setup(), "open": self._opened()}
        for w in self.w.values():
            self.add(w, 1)
        self.fill()
        self.timer = QTimer(self, interval=5000, timeout=self.refresh)
        self._go("setup")

    # ------------------------------------------------------------------ construcción
    def _setup(self) -> QWidget:
        a, b, c = VK.Card(), VK.Card(), VK.Card()
        self._head(a, tr("Cómo las ven"))
        g = QButtonGroup(self)
        self.o_cloud = Option(tr("Por internet, con tu nube"), tr("La recomendada. En cualquier sitio, con un solo código."))
        self.o_wifi = Option(tr("Por la wifi del local"), tr("Si no hay cobertura."), tr("Próximamente"))
        for o in (self.o_cloud, self.o_wifi):
            g.addButton(o)
            a.add(o)
        self.o_cloud.setChecked(True)
        self.o_wifi.setEnabled(False)
        self._head(a, tr("Tu nube"))
        self.acc = Note("plain", "Google Drive")
        a.add(self.acc)
        self.b_connect = self._button(tr("Conectar Google Drive…"), fn=self.link_drive, h=44)
        a.add(self.b_connect)
        self.connect_text = VK.note("", "muted")
        a.add(self.connect_text)
        a.add(VK.note(tr("OneDrive y Dropbox vendrán después."), "faint"))
        a.lay.addStretch(1)

        self._head(b, tr("Con qué preset les llegan"))
        self.looks = QHBoxLayout()
        self.looks.setSpacing(8)
        b.add(self.looks)
        self.cards: list[PU.Card] = []
        b.add(self._button(tr("Ver todos…"), fn=self.all_presets, h=36))
        self.power = PU.Intensity(self.pct)
        self.power.changed.connect(self._powered)
        b.add(self.power)
        self.look_text = VK.note("", "muted")
        b.add(self.look_text)
        self.sw_mark = self._toggle(b, tr("Marca pequeña en la esquina"), "", True)
        self.sw_mark.clicked.connect(self._typed)
        self.studio = QLineEdit()
        self.studio.setMaxLength(80)
        self.studio.setMinimumHeight(36)
        self.studio.setPlaceholderText(tr("Tu nombre o el de tu estudio"))
        self.studio.setAccessibleName(tr("Lo que pone la marca"))
        self.studio.textChanged.connect(self._typed)
        b.add(self.studio)
        self.size_head = self._head(b, tr("Cuánto va a ocupar"))
        h = QHBoxLayout()
        self.f_all, self.f_each = Figure(""), Figure("")
        for x in (self.f_all, self.f_each):
            h.addWidget(x, 1)
        b.add(h)
        self.bar = Bar()
        b.add(self.bar)
        self.bar_text = VK.note("", "muted")
        b.add(self.bar_text)
        self.fits = QVBoxLayout()
        b.add(self.fits)
        b.lay.addStretch(1)

        self._head(c, tr("Qué fotos suben"))
        self.c_which = self._chips(c, ((N.KEPT, tr("Las que conservo")), (N.FAV, tr("Favoritas"))), lambda _k: self._typed())
        c.add(VK.note(tr("Las descartadas y las que no has mirado, nunca."), "muted"))
        self.days_box = QWidget()
        d = VK.Card()
        d.setObjectName("")
        d.lay.setContentsMargins(0, 0, 0, 0)
        QVBoxLayout(self.days_box).setContentsMargins(0, 0, 0, 0)
        self.days_box.layout().addWidget(d)
        self._head(d, tr("Hasta cuándo"))
        self.c_days = self._chips(d, ((7, tr("7 días")), (30, tr("30 días")), (0, tr("Otro…"))), self._pick_days)
        self.ends = VK.note("", "muted")
        d.add(self.ends)
        c.add(self.days_box)
        c.add(Note("warn", tr("Quien tenga el enlace, las ve"), tr("También si se lo pasan a otra persona. No pide contraseña.")))
        c.lay.addStretch(1)
        self.missing = VK.note("", "warn")
        c.add(self.missing)
        self.b_open = self._button(tr("Abrir para los invitados"), "primary", fn=self.open_it, h=44)
        c.add(self.b_open)
        self.open_text = VK.note("", "faint")
        c.add(self.open_text)
        return self._columns((a, 10, 250), (b, 13, 300), (c, 9, 240))

    def _opened(self) -> QWidget:
        a, b, c = VK.Card(), VK.Card(), VK.Card()
        self._head(a, tr("Un solo código"))
        self.qr = QrView(230)
        a.lay.addWidget(self.qr, 0, Qt.AlignHCenter)
        t = QLabel(tr("Con la cámara del móvil"))
        t.setAlignment(Qt.AlignCenter)
        t.setStyleSheet(f"color: {T.TEXT_STRONG}; font-weight: 600;")
        a.add(t)
        n = VK.note(tr("Vale con sus datos o con cualquier wifi. No hay que conectarse a nada antes."), "muted")
        n.setAlignment(Qt.AlignCenter)
        a.add(n)
        a.lay.addStretch(1)
        self.b_print = self._button(tr("Imprimir el cartel…"), "primary", fn=self.print_codes, h=44)
        self.b_copy = self._button(tr("Copiar el enlace"), fn=lambda: self._copy(self.c.link(), self.b_copy))
        self.b_wall = self._button("", fn=self._toggle_wall)
        for x in (self.b_print, self.b_copy, self.b_wall):
            a.add(x)

        h = QHBoxLayout()
        self.n_out, self.n_wait, self.n_size = Figure(tr("subidas"), T.OK), Figure(tr("esperan")), Figure(tr("ocupan"))
        for x in (self.n_out, self.n_wait, self.n_size):
            h.addWidget(x, 1)
        b.add(h)
        self._head(b, tr("Las últimas"))
        self.model = PhotoModel()
        self.list = QListView()
        self.list.setModel(self.model)
        self.list.setItemDelegate(PhotoDelegate(self))
        self.list.setViewMode(QListView.IconMode)
        self.list.setMovement(QListView.Static)
        self.list.setResizeMode(QListView.Adjust)
        self.list.setUniformItemSizes(True)
        self.list.setSelectionMode(QAbstractItemView.MultiSelection)
        self.list.setFrameShape(QFrame.NoFrame)
        self.list.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.list.setMinimumHeight(220)
        self.list.setProperty(AVOID, True)
        self.list.setAccessibleName(tr("Fotos para los invitados"))
        self.list.setStyleSheet("QListView { background: transparent; border: none; }")
        self.list.selectionModel().selectionChanged.connect(lambda *_: self._picked())
        b.add(self.list, 1)
        self.empty = VK.note(tr("Aún no hay ninguna. Suben solas según las conserves."), "empty")
        b.add(self.empty)
        h = QHBoxLayout()
        self.b_off = self._button("", fn=self._off)
        self.sel = VK.note("", "muted")
        h.addWidget(self.b_off)
        h.addWidget(self.sel, 1)
        b.add(h)
        for name in ("look", "room"):
            h = QHBoxLayout()
            h.addWidget(VK.note(tr("Preset") if name == "look" else tr("Tu Drive"), "muted"))
            x = Plain()
            x.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            setattr(self, "v_" + name, x)
            h.addWidget(x, 1)
            if name == "look":
                self.b_look = self._button(tr("Cambiar…"), fn=lambda: self._go("setup"), h=36)
                h.addWidget(self.b_look)
            b.add(h)
        self.good = Note("ok", tr("Va bien"), tr("Suben solas mientras sigues trabajando."))
        b.add(self.good)

        self._head(c, tr("Hasta cuándo"))
        self.until = QLabel()
        self.until.setWordWrap(True)
        c.add(self.until)
        self.b_more = self._button(tr("Alargar 30 días"), fn=self.extend)
        self.b_date = self._button(tr("Otra fecha…"), fn=self.other_date)
        c.add(self.b_more)
        c.add(self.b_date)
        c.add(VK.note(tr("Ese día se quita el acceso en cuanto abras PhootFlow."), "faint"))
        self._head(c, tr("Lo que ven ellos"))
        c.add(VK.note(tr("Una carpeta de Google Drive con el nombre del evento. La pantalla es de Google: allí las miran y las descargan."), "muted"))
        self.b_see = self._button(tr("Verla como un invitado ›"), fn=lambda: self._open_url(self.c.link()))
        c.add(self.b_see)
        self._head(c, tr("Quién las ve"))
        c.add(VK.note(tr("Cualquiera que tenga el enlace."), "muted"))
        self.b_slow = self._button(tr("¿Te dicen que no se descargan?"), "flat", fn=self._slow)
        c.add(self.b_slow)
        c.lay.addStretch(1)
        self.b_pause = self._button("", fn=lambda: (self.c.pause(not self.c.state()["paused"]), self.refresh()))
        c.add(self.b_pause)
        self.b_close = self._button(tr("Quitar el acceso…"), fn=self.close_it)
        self.b_close.setStyleSheet(f"QPushButton:enabled {{ color: {T.DANGER}; border: 1px solid {T.DANGER}; }}")
        c.add(self.b_close)
        return self._columns((a, 0, 262), (b, 1, 320), (c, 0, 250))

    # ------------------------------------------------------------------ evento
    def bind(self, session, cloud=None, name: str = "") -> None:
        if self.s is not None:
            self._save_draft()
        self.pool.clear()
        self.painter.clear()
        self.s, self.c, self.name = session, cloud, name
        self._base, self.space, self.space_why, self._was = None, None, "", None
        self._thumbs.clear()
        self._sig.clear()
        self.model.set_rows([])
        self.slow = False
        self.timer.start() if session else self.timer.stop()
        if session is not None:
            self._go("open" if cloud.is_open() else "setup")

    def stop(self) -> None:
        self.painter.stop()

    def _go(self, view: str) -> None:
        self.view = view
        for k, w in self.w.items():
            w.setVisible(k == view)
        if self.c is not None:
            if view == "setup":
                self._fill_setup()
            if self.isVisible():
                self._ask_space()
        self.verticalScrollBar().setValue(0)
        self.refresh()
        QTimer.singleShot(0, self, self._cells)

    def link(self) -> str:
        return self.c.link() if self.c is not None else ""

    def refresh(self) -> None:
        if self.c is None:
            return
        link = self.c.link()
        if link != self._was:
            self._was = link
            self.changed.emit()
        if not self.isVisible():
            return
        st = self.c.state()
        if self.view == "open" and not st["open"]:          # se acaba de cerrar, aquí o porque caducó
            return self._go("setup")
        self.set_title(tr("Fotos para los invitados"), tr("Las que conservas van subiendo solas, ya reveladas.") if self.view == "open" and st["which"] == N.KEPT else
                       tr("Tus favoritas van subiendo solas, ya reveladas.") if self.view == "open" else
                       tr("Las ven y se las guardan en el móvil, ya con tu preset. Sin instalar nada."))
        self.b_side.setVisible(self.view == "setup" and st["open"])
        self.status.say(*((tr("Quitando el acceso…"), T.CROSS_WARN) if st["closing"] else (tr("En pausa"), T.CROSS_WARN) if st["open"] and st["paused"] else
                          (tr("Abierta por internet"), T.OK) if st["shared"] and st["open"] else (tr("Abriendo…"), T.CROSS_WARN) if st["open"] else
                          (tr("Cerrada"), T.MUTED)))
        self._alerts(st)
        self._show_setup(st) if self.view == "setup" else self._show_open(st)

    # ------------------------------------------------------------------ avisos: cada uno cuando toca
    def _alerts(self, st: dict) -> None:
        rows = []
        n = st["waiting"]
        q = count(n, "foto", "fotos")
        if st["open"]:
            if st["closing"]:
                rows.append(("no", tr("Sigue abierta"), tr("La carpeta de encima, «Invitados» o «PhootFlow», está compartida en tu Drive y la deja abierta. "
                                                           "Quita ese acceso en Drive; PhootFlow lo vuelve a comprobar."), ((tr("Abrir Drive ›"), self._my_drive),))
                            if st["error"] == "shared" else
                            ("warn", tr("Quitando el acceso…"), tr("Hace falta internet. Se quita en cuanto vuelva, aunque cierres PhootFlow y lo abras otro día. Hasta "
                                                                   "entonces el enlace sigue abriendo.") if st["offline"] or st["error"] else tr("Tarda un momento."), ()))
            if st["error"] == "auth":
                rows.append(("no", tr("Drive pide que entres otra vez"), tr("Has cambiado la contraseña o has quitado el permiso. La carpeta sigue abierta; lo nuevo espera."),
                             ((tr("Volver a conectar…"), self.link_drive),)))
            elif st["error"] == "folder":
                rows.append(("no", tr("La carpeta ya no está en tu Drive"), tr("La has borrado o has entrado con otra cuenta. Los invitados no ven nada. Quita el acceso y "
                                                                               "ábrela otra vez: saldrá otro código."), ()))
            elif st["error"] and st["error"] != "shared":
                rows.append(("no", tr("No avanza"), st["detail"], ()))
            elif st["offline"] and not st["closing"]:
                rows.append(("warn", tr("Este PC se ha quedado sin internet"), (tr("Hay {q} en espera. ").format(q=q) if n else "") +
                             tr("En cuanto vuelva, sigue sola por donde iba. No hagas nada."), ()))
            if st["full"]:
                miss = (st["space"] or {}).get("missing") or 0
                acts = ((tr("Subirlas más pequeñas"), self._smaller),) if st["px"] != N.SMALL else ()
                rows.append(("no", tr("No caben en tu Drive"), (tr("Faltan {g}. ").format(g=size(miss)) if miss else "") +
                             tr("Las {n} ya subidas se siguen viendo; el resto espera.").format(n=st["uploaded"]) if st["uploaded"] != 1 else
                             tr("La que ya ha subido se sigue viendo; el resto espera."),
                             acts + ((tr("Hacer sitio en Drive ›"), lambda: self._open_url(MAKE_ROOM)), (tr("Ya hay sitio"), self._retry))))
            if st["stuck"]:
                rows.append(("no", tr("1 foto quitada sigue a la vista") if len(st["stuck"]) == 1 else tr("{n} fotos quitadas siguen a la vista").format(n=len(st["stuck"])),
                             tr("Drive no ha confirmado que ya no se vean. PhootFlow lo reintenta solo hasta comprobarlo."), ()))
            if st["unread"]:
                rows.append(("no", tr("No sale nada nuevo"), tr("No se ha podido comprobar quién ha dicho que no: {e}").format(e=" ".join(st["unread"])), ()))
            if st["blocked"] and self.view == "open":
                why = "\n".join(f"{self.s.photos[k].name}: {w}" for k, w in list(st["blocked"].items())[:3] if k in self.s.photos)
                rows.append(("plain", tr("1 foto no sale, y por qué") if len(st["blocked"]) == 1 else tr("{n} fotos no salen, y por qué").format(n=len(st["blocked"])), why, ()))
            if st["failed"] and self.view == "open":
                rows.append(("warn", tr("1 foto no se ha podido preparar") if len(st["failed"]) == 1 else tr("{n} fotos no se han podido preparar").format(n=len(st["failed"])),
                             next(iter(st["failed"].values())), ()))
            if self.slow and self.view == "open":
                rows.append(("warn", tr("¿Te dicen que no se descargan?"), tr("Si mucha gente baja a la vez, Google frena las descargas un rato, a veces horas. No depende de "
                                                                             "PhootFlow. Verlas suele seguir funcionando."), ((tr("Copiar un texto para avisarles"), self._tell_them),)))
        elif st["closed"]:
            rows.append(("ok", tr("Acceso quitado"), (tr("Se cumplió la fecha. ") if st["why"] == "caducado" else "") +
                         tr("El código y el enlace ya no abren. Las fotos se quedan en tu Drive hasta que las borres tú. Si la abres otra vez, saldrá otro código."), ()))
        sig = [r[:3] for r in rows]
        if sig == self._sig.get("alerts"):                  # rehacerlos quitaría el botón que se está pulsando
            return
        self._sig["alerts"] = sig
        VK.clear_layout(self.alerts)
        for kind, title, text, acts in rows:
            self.alerts.addWidget(Note(kind, title, text, *[self._button(t, "primary" if i == 0 else "ghost", fn=fn, h=36) for i, (t, fn) in enumerate(acts)]))

    # ------------------------------------------------------------------ prepararlo
    def _fill_setup(self) -> None:
        st = self.c.state()
        d = st if st["open"] else dict({"which": N.KEPT, "look": "", "mark": N.CORNER, "studio": about(self.cfg)["studio"], "days": N.DAYS},
                                       **((self.s.store.get("meta", "cloud_draft") if self.s.store else None) or {}))
        self._filling = True
        look = d["look"]
        self.lib = EP.Library(self.cfg)
        self.lib.all()
        self.pid, self.pct = "", PU.DEFAULT_PCT
        if EP.is_preset(look):
            self.pid, _sig, self.pct = EP.parse(look)
        elif look:
            self.pid, self.pct = "look:" + look, 100
        if self.pid and self.lib.get(self.pid) is None:
            self.pid = ""
        self.power.set(self.pct)
        self.c_which[d["which"]].setChecked(True)
        self.sw_mark.setChecked(d["mark"] != N.CLEAN)
        self.studio.setText(d["studio"])
        self.days = d.get("days", N.DAYS)
        self.days_box.setVisible(not st["open"])
        self._filling = False
        self._show_days()
        self._show_looks()
        self._typed()

    def event_kind(self) -> str:
        return EP.event_of_style(self.s.st.style_name) or EP.event_of_style(self.s.suggested)

    def _show_looks(self) -> None:
        """Lo de la sesión, y dos más: la elegida siempre a la vista."""
        rows = [p for p in self.lib.for_session(self.event_kind(), 8) if p.spec and not p.mono][:2]
        cur = self.lib.get(self.pid) if self.pid else None
        if cur and cur.id not in [p.id for p in rows]:
            rows = [cur, *rows[:1]]
        VK.clear_layout(self.looks)
        self.cards = []
        for p in [_Session(self.s.st.look), *rows]:
            c = PU.Card(p, self.picture, small=True)
            c.setMinimumWidth(84)
            c.mark(p.id == self.pid)
            c.chosen.connect(self.choose_look)
            self.looks.addWidget(c, 1)
            self.cards.append(c)
        self.power.setVisible(bool(self.pid))
        self.look_text.setText(tr("Sustituye al preset de la sesión, no se suma. Las que tienen el suyo propio o un retoque salen como las dejaste.") if self.pid else
                               tr("Salen con el mismo aspecto con que las revisas."))

    def choose_look(self, pid: str) -> None:
        self.pid = pid
        QTimer.singleShot(0, self, self._show_looks)        # la tarjeta pulsada se rehace: después de su clic
        self._save_draft()

    def _powered(self, n: int) -> None:
        self.pct = n
        self._repaint()
        self._save_draft()

    def all_presets(self) -> None:
        d = PresetsDialog(self, self.lib, self.picture, self.pid, self.event_kind())
        self.painter.ready.connect(d.update)
        if self._exec(d) == QDialog.Accepted:
            self.pid = d.chosen
            self._show_looks()
            self._save_draft()
        d.deleteLater()

    def look(self) -> str:
        p = self.lib.get(self.pid) if self.pid else None
        return p.look(self.pct) if p else ""

    def _sample(self) -> tuple[str, object] | None:
        """(clave, foto) con que se enseñan los presets: una tuya conservada; si no hay, cualquiera."""
        keys = [r["key"] for r in self.s.wall("kept")] or [k for k, r in list(self.s.rec.items()) if r.get("out")]
        return next(((k, self.s.photos[k]) for k in keys if k in self.s.photos), None)

    def picture(self, preset, _i: int = 0) -> QPixmap | None:
        got = self._sample() if self.s is not None else None
        if got is None:
            return None
        key, ph = got
        s = self.s
        if not preset.id:
            path = os.path.join(s.dir, (s.rec.get(key) or {}).get("out") or "")
            return self.painter.image(("", key, (s.rec.get(key) or {}).get("at")), lambda: PU.fit(_read(path), SAMPLE))
        pct = self.pct if preset.id == self.pid else PU.DEFAULT_PCT
        look = preset.look(pct)
        return self.painter.image((look, key), lambda: EP.apply(self._natural(s, key, ph), look))

    def _natural(self, s, key: str, ph):
        """La foto de muestra sin ningún look: así cada preset se ve como va a salir."""
        import copy
        import dataclasses

        import engine as E

        from . import develop as D
        with self._base_lk:
            if self._base is None or self._base[0] != key:
                p = copy.copy(ph)
                p.look = "Natural"
                self._base = key, D.develop(p, dataclasses.replace(s.st, portrait=False, bokeh=E.Settings().bokeh), s.folder, SAMPLE, f"{ph.path}#muestra")
            return self._base[1]

    def _repaint(self) -> None:
        for c in self.cards:
            c.update()

    def _typed(self) -> None:
        if self._filling or self.c is None:
            return
        self.studio.setVisible(self.sw_mark.isChecked())
        self._save_draft()
        self._show_setup(self.c.state())

    def _values(self) -> dict:
        return {"which": next(k for k, b in self.c_which.items() if b.isChecked()), "look": self.look(), "studio": self.studio.text().strip(),
                "mark": N.CORNER if self.sw_mark.isChecked() else N.CLEAN}

    def _save_draft(self) -> None:
        if self._filling or self.c is None or not self.s.store or self.c.is_open():
            return
        d = dict(self._values(), days=self.days)
        if d != self.s.store.get("meta", "cloud_draft"):
            self.s.store.put("meta", "cloud_draft", d)
            if d["look"]:
                EP.remember(self.s.wd, [d["look"]])
            try:
                self.s.store.flush()
            except OSError:
                pass

    def _show_setup(self, st: dict) -> None:
        on = self.is_connected()
        self.acc.say("Google Drive", tr("Esperando a que des permiso en tu navegador…") if self.linking else tr("Conectado") if on else tr("Sin conectar"))
        self.acc.color = T.OK if on and not self.linking else T.MUTED
        self.acc.update()
        self.b_connect.setText(tr("Cambiar de cuenta…") if on else tr("Conectar Google Drive…"))
        self.b_connect.setEnabled(not self.linking)
        self.connect_text.setText(tr("Se abre tu navegador y das permiso allí. PhootFlow solo ve lo que sube él."))
        sp = self.space or {}
        px = N.PX
        self.f_all.value.setText(size(sp.get("need") or N.EXPECT * N.EACH[px]))
        self.f_all.label.setText(tr("unas {n} fotos").format(n=f"{sp.get('photos') or N.EXPECT:,}".replace(",", ".")))
        self.f_each.value.setText(size(N.EACH[px]))
        self.f_each.label.setText(tr("cada una, a {n} px").format(n=px))
        lim = sp.get("limit")
        self.bar.setVisible(bool(lim))
        if lim:
            self.bar.set(sp["used"] / lim, sp["need"] / lim, not sp["fits"])
        self.bar_text.setText(tr("Ya ocupado {a} · Te quedan {b} de {c}").format(a=size(sp["used"]), b=size(sp["free"]), c=size(lim)) if lim else
                              tr("Tu cuenta no tiene límite de sitio.") if self.space else
                              tr("Al conectar tu Drive se ve si caben.") if not on else tr("Mirando el sitio que te queda…") if not self.space_why else
                              tr("No se ha podido mirar el sitio que te queda."))
        note = ("ok", tr("Cabe de sobra"), tr("Suben copias ya editadas. Tus originales no salen del PC."), "") if sp.get("fits") else \
            ("warn", tr("Puede que no quepan"), tr("Faltan {g}. Suben las que quepan y el resto espera hasta que hagas sitio.").format(g=size(sp["missing"])), "x") if self.space else None
        if note != self._sig.get("fits"):
            self._sig["fits"] = note
            VK.clear_layout(self.fits)
            if note:
                self.fits.addWidget(Note(note[0], note[1], note[2], *([self._button(tr("Hacer sitio en Drive ›"), fn=lambda: self._open_url(MAKE_ROOM), h=36)] if note[3] else [])))
        lost = tr("Escribe qué pone la marca, o quítala.") if self.sw_mark.isChecked() and not self.studio.text().strip() else \
            tr("Conecta antes tu Google Drive.") if not on and not st["open"] else ""
        self.missing.setText(lost)
        self.missing.setVisible(bool(lost))
        self.b_open.setText(tr("Guardar los cambios") if st["open"] else tr("Abrir para los invitados"))
        self.b_open.setEnabled(not lost and not self.linking and not st["closing"])
        self.open_text.setText(tr("Cambiar el preset o la marca vuelve a subir las copias. El código sigue siendo el mismo.") if st["open"] else
                               tr("Nada sale a internet hasta que pulses aquí."))

    def _pick_days(self, n: int) -> None:
        if not n:
            t = self._ask_date(time.time() + (self.days or N.DAYS) * N.DAY)
            if t is None:
                return self._show_days()
            n = max(1, min(366, round((t - time.time()) / N.DAY + .5)))
        self.days = n
        self._show_days()
        self._save_draft()

    def _show_days(self) -> None:
        g = self.c_days[7].group()
        g.setExclusive(False)
        for k, b in self.c_days.items():
            b.setChecked(k == self.days or (k == 0 and self.days not in (7, 30)))
        g.setExclusive(True)
        self.ends.setText(tr("Hasta el {d}. Ese día se quita el acceso en cuanto abras PhootFlow.").format(d=day(time.time() + self.days * N.DAY)))

    def open_it(self) -> None:
        v = self._values()
        try:
            if self.c.is_open():
                self.c.configure(**v)
            else:
                self.c.open(self.name, days=self.days, **v)
                self.c.start()
                self.s.store.put("meta", "cloud_draft", None)
        except (N.Trouble, OSError, RuntimeError) as e:
            return self._warn(tr("No se ha podido abrir: {e}").format(e=e))
        if v["studio"]:
            save_about(self.cfg, studio=v["studio"])
        self._go("open")

    # ------------------------------------------------------------------ abierta
    def _show_open(self, st: dict) -> None:
        link = self.c.link()
        self.qr.set(link, tr("El código ya no vale") if st["closing"] else tr("El código sale en cuanto haya conexión"))
        for b in (self.b_print, self.b_copy, self.b_wall, self.b_see):
            b.setEnabled(bool(link))
        self.b_wall.setText(tr("Quitar de la pantalla") if link and self.on_wall() else tr("En la pantalla del evento"))
        self.n_out.value.setText(str(st["uploaded"]))
        self.n_wait.value.setText(str(st["waiting"]))
        self.n_size.value.setText(size(st["bytes"]))
        rows = [dict(r, guest=False) for r in reversed(self.c.listing())]
        if self.model.set_rows(rows):
            self._picked()
        self.list.setVisible(bool(rows))
        self.empty.setVisible(not rows)
        self.v_look.setText(EP.label(st["look"]) if st["look"] else tr("El de la sesión"))
        sp = st["space"] or self.space
        self.v_room.setText(tr("sin límite") if sp and sp["free"] is None else tr("te quedan {g}").format(g=size(sp["free"])) if sp else "—")
        ok = st["shared"] and not (st["offline"] or st["error"] or st["full"] or st["stuck"] or st["unread"] or st["closing"] or st["paused"])
        self.good.setVisible(ok)
        self.b_pause.setText(tr("Seguir subiendo") if st["paused"] else tr("Pausar la subida"))
        for b in (self.b_pause, self.b_close, self.b_more, self.b_date, self.b_look):
            b.setEnabled(not st["closing"])
        left = st["left"]
        self.until.setText(tr("Sin fecha: no se quita solo.") if left is None else f"<b>{day(st['until'])}</b> · " +
                           (tr("hoy") if not left else tr("queda 1 día") if left == 1 else tr("quedan {n} días").format(n=left)))
        self._picked()
        QTimer.singleShot(0, self, self._cells)

    def picked(self) -> list[dict]:
        return [self.model.rows[i.row()] for i in self.list.selectionModel().selectedIndexes() if i.row() < len(self.model.rows)]

    def _picked(self) -> None:
        rows = self.picked()
        self.b_off.setEnabled(bool(rows))
        self._back = bool(rows) and all(r["state"] == "off" for r in rows)
        self.b_off.setText(tr("Volver a ponerlas") if self._back else tr("Quitarlas…") if len(rows) > 1 else tr("Quitarla…"))
        self.sel.setText(tr("elige una o varias fotos") if not rows else tr("1 elegida") if len(rows) == 1 else tr("{n} elegidas").format(n=len(rows)))

    def _off(self) -> None:
        rows = self.picked()
        keys = [r["key"] for r in rows]
        if not keys:
            return
        if not self._back and not self._ask(tr("¿Quitarla?") if len(keys) == 1 else tr("¿Quitar {n} fotos?").format(n=len(keys)),
                                            tr("Sale de la carpeta y va a la papelera de tu Drive. Quien ya la descargó, la conserva. Tu foto no se toca.")
                                            if len(keys) == 1 else
                                            tr("Salen de la carpeta y van a la papelera de tu Drive. Quien ya las descargó, las conserva. Tus fotos no se tocan."),
                                            tr("Quitarla") if len(keys) == 1 else tr("Quitarlas")):
            return
        self.c.hide(keys, not self._back)
        self.list.clearSelection()
        self.refresh()

    def close_it(self) -> None:
        if self._ask(tr("¿Quitar el acceso?"), tr("El código y el enlace dejan de abrir. Las fotos se quedan en tu Drive hasta que las borres tú."),
                     tr("Quitar el acceso"), tr("Dejarlo abierto")):
            self.c.close()
            self.refresh()

    def extend(self) -> None:
        self.c.extend(30)
        QTimer.singleShot(0, self, self.refresh)

    def other_date(self) -> None:
        t = self._ask_date(self.c.state()["until"] or time.time() + N.DAYS * N.DAY)
        if t is not None:
            self.c.set_until(t)
            self.refresh()

    def _smaller(self) -> None:
        self.c.smaller()
        QTimer.singleShot(0, self, self.refresh)

    def _retry(self) -> None:
        self.c.retry()
        self._ask_space()

    def _slow(self) -> None:
        self.slow = not self.slow
        self.refresh()
        self.verticalScrollBar().setValue(0)

    def _tell_them(self) -> None:
        self._copy(tr(TELL_THEM), self.sender())

    def _copy(self, text: str, b) -> None:
        QApplication.clipboard().setText(text)
        if b is not None:
            old = b.text()
            b.setText(tr("Copiado"))
            QTimer.singleShot(1800, b, lambda: b.setText(old))

    def _toggle_wall(self) -> None:
        self.wall_qr.emit(not self.on_wall())
        self.refresh()

    def print_codes(self) -> None:
        from PySide6.QtGui import QPageSize
        from PySide6.QtPrintSupport import QPrinter, QPrintPreviewDialog
        pr = QPrinter(QPrinter.HighResolution)
        pr.setPageSize(QPageSize(QPageSize.A4))
        st, link = self.c.state(), self.c.link()
        d = QPrintPreviewDialog(pr, self)
        d.setWindowTitle(tr("El cartel con el código"))
        d.paintRequested.connect(lambda to: print_cards(to, link, st["title"], st["studio"]))
        self._exec(d)
        d.deleteLater()

    def _my_drive(self) -> None:
        self._open_url("https://drive.google.com/drive/my-drive")

    def _open_url(self, url: str) -> None:
        QDesktopServices.openUrl(QUrl(url))

    # ------------------------------------------------------------------ la red, en su hilo
    def _run(self, what: tuple, fn) -> None:
        to = self.said_

        def go():
            got, code, detail = None, "", ""
            try:
                got = fn()
            except Exception as e:  # noqa: BLE001 - se dice en la página
                t = N.trouble(e)
                code, detail = t.code, str(t)
            try:
                to.done.emit(what, got, code, detail)
            except RuntimeError:                            # la ventana ya se ha cerrado
                pass
        threading.Thread(target=go, name="invitados-red", daemon=True).start()

    def _ask_space(self) -> None:
        if self.is_connected():
            c = self.c
            self._run(("space", c), lambda: c.space())

    def link_drive(self) -> None:
        if self.linking:
            return
        if not self.has_client():                           # primero hace falta la credencial: se pone una vez, en Ajustes
            if not open_settings("storage", "drive"):
                self._warn(tr("Falta configurar Google Drive: Ajustes › Almacenamiento y nube."))
            return
        self.linking = True
        self.refresh()
        self._run(("connect", self.c), self.connect_drive)

    def _net_done(self, what, got, code: str, detail: str) -> None:
        kind, c = what
        if kind == "connect":
            self.linking = False
            if code:
                self._warn(tr("No se ha conectado con Google Drive: {e}").format(e=detail))
            elif self.c is not None:
                self.c.retry()
                self._ask_space()
        elif c is self.c:
            self.space, self.space_why = got, code
        self.refresh()

    # ------------------------------------------------------------------ miniaturas
    def thumb(self, r: dict) -> QPixmap | None:
        k = (r["key"], r["version"])
        if k not in self._thumbs:
            if len(self._thumbs) > 1500:
                self._thumbs.clear()
            self._thumbs[k] = None
            self.pool.start(_Load(k, r["path"], self.cell * self.devicePixelRatioF(), self.loaded))
        return self._thumbs[k]

    def _thumb_ready(self, k, img) -> None:
        if k in self._thumbs:
            self._thumbs[k] = QPixmap.fromImage(img)
            self.list.viewport().update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, self, self._cells)

    def showEvent(self, e):
        super().showEvent(e)
        if self.c is not None:                              # al mirarla, no al abrir el evento
            self._ask_space()
        QTimer.singleShot(0, self, self.refresh)
        QTimer.singleShot(0, self, self._cells)

    def _cells(self) -> None:
        w = self.list.viewport().width() - 2
        n = max(2, w // 150)
        s = QSize(w // n, max(70, (w // n) * 2 // 3))
        if w > 100 and s != self.cell:
            self.cell = s
            self.list.setGridSize(s)
            self.list.doItemsLayout()


def _read(path: str):
    import cv2
    import numpy as np
    a = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_REDUCED_COLOR_2)
    return cv2.cvtColor(a, cv2.COLOR_BGR2RGB)

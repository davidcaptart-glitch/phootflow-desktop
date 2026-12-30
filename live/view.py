"""PhootFlow en directo: la ventana (Qt). Láminas aprobadas D-217 y D-221; motor en `live/session.py`.

`LiveView(cfg_dir, host)` con el kit común de los espacios (`workspaces/view_kit`). Registrado en
`live/workspace.py` como espacio en desarrollo, sin alta en las licencias (D-212).

- Panel: el evento abierto, la entrega tras cerrar, las fotos tardías y los últimos.
- Evento: «Empezar un evento» (dónde llegan las fotos, con qué estilo, qué pasa con cada una). Abierto uno, cambia el estilo.
- En directo: `now_view.NowPage`.
- Revisar: `review_view.ReviewPage`. Cerrar el evento: `close_view.ClosePage`, fuera de la navegación.
- Pantalla del evento: `wall_view.WallPage`. Invitados: `guests_view.GuestsPage`, sobre `guests.Guests` (sigue publicando aunque el evento
  esté cerrado). Recibir fotos: `receive_view.ReceivePage`, dentro de «En directo», sobre `receive.Desk`.

El motor avisa desde sus hilos (`on_change`); `_Bridge` lo pasa al hilo de la ventana, un aviso a la vez.
"""
from __future__ import annotations

import os
import threading
import time

from PySide6.QtCore import QEventLoop, QObject, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QImageReader, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QApplication, QButtonGroup, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QMenu, QMessageBox, QProgressBar, QProgressDialog, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

import icons as I
import session_presets as SP
import shell_buttons
import theme as T
from settings_link import tr
from ui import FlowLayout
from workspaces import photo_sessions as PSS
from workspaces import view_kit as VK

from . import deliver as DL
from . import events as EV
from . import cloud as CL
from . import guests as GU
from . import receive as RC
from . import session as L
from . import store as ST
from . import wifi as WF
from .close_view import ClosePage, PlanThread
from .guests_view import GuestsPage
from .sharing_view import SharePage
from .now_view import NowPage
from .receive_view import PHONE, ReceivePage
from .review_view import ALL, ReviewPage
from .wall_view import WallPage
from .workspace import LIVE_STUDIO as SPACE
from .ui_kit import LIVE, Option, Plain, Step, Strip, Switch, Tag, ago, count, gb
from textos import claro
import sistema

APP = "PhootFlow"


class _Bridge(QObject):
    changed = Signal()

    def __init__(self):
        super().__init__()
        self._waiting = False

    def poke(self) -> None:
        """Desde cualquier hilo. Si la ventana va con retraso, los avisos no se amontonan."""
        if not self._waiting:
            self._waiting = True
            self.changed.emit()

    def taken(self) -> None:
        self._waiting = False


class _SetupHost(QWidget):
    """Lo que «¿Cómo quieres editar esta sesión?» pide a Events, sin tocar Events: solo enseña y devuelve valores."""

    def __init__(self, parent, folder: str, out: str, values: dict, preset: str):
        super().__init__(parent)
        self.hide()
        self.src, self._out, self._values, self.preset_name = QLineEdit(folder), out, values, preset

    def out_dir(self) -> str:
        return self._out

    def snapshot(self) -> dict:
        return dict(self._values)

    def reload_presets(self, _name="") -> None:
        pass


@T.picture
def _dot_icon(name: str) -> QIcon:
    """El icono de la sección con el punto rojo: el directo está en marcha."""
    pm = QPixmap(I.pixmap(name, 18))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(LIVE))
    p.drawEllipse(11, 0, 7, 7)
    p.end()
    return QIcon(pm)


class DeliverThread(QThread):
    step = Signal(int, int)
    ended = Signal(dict)
    failed = Signal(str)

    def __init__(self, session, photos: list, st, parent=None):
        super().__init__(parent)
        self.a, self.cancel = (session, photos, st), False

    def run(self):
        try:
            self.ended.emit(DL.run(*self.a, lambda k, n: self.step.emit(k, n), lambda: self.cancel))
        except Exception as e:
            self.failed.emit(claro(e))


def _left(seconds: float) -> str:
    m = int(seconds / 60 + 0.5)
    return tr("menos de 1 min") if m < 1 else tr("{n} min").format(n=m) if m < 60 else tr("{h} h {m} min").format(h=m // 60, m=m % 60)


class GuestWays(QStackedWidget):
    """La página «Invitados»: con tu nube o, si está encendido, el servidor propio (D-395: para cuando PhootFlow esté a la venta)."""

    def __init__(self, share: SharePage, server: GuestsPage):
        super().__init__()
        self.addWidget(share)
        self.addWidget(server)

    def choose(self, server: bool) -> None:
        self.setCurrentIndex(int(bool(server)))

    def refresh(self) -> None:
        for i in range(self.count()):                           # también sin mirarla: el código de la sala
            self.widget(i).refresh()


class LiveView(QWidget):
    def __init__(self, cfg_dir: str, host=None, session_kw: dict | None = None):
        super().__init__()
        self.cfg, self.host, self._kw = cfg_dir, host, dict(session_kw or {})
        self.s: L.LiveSession | None = None
        self.guests: GU.Guests | None = None                    # la galería de invitados del evento abierto
        self.cloud: CL.Cloud | None = None                      # las fotos para los invitados en el Drive del fotógrafo
        self.wifi: WF.Wifi | None = None                        # las mismas, por la wifi del local
        self.wifi_kw: dict = {}
        self.cloud_drive = None                                 # las pruebas ponen aquí un Drive simulado
        self.desk: RC.Desk | None = None                        # lo que llega de la cámara y del móvil
        self.desk_kw: dict = {}
        self.info: dict = {}                                    # {name, preset, values, propose} del evento abierto
        self.folder, self.values, self.preset = "", {}, ""      # lo elegido en «Evento»
        self.delivery: DeliverThread | None = None
        self.preparing: PlanThread | None = None                # «Seguir revelando» otro día: primero se repasa la sesión
        self._accepted: tuple | None = None                     # (fotos, ajustes) del cierre recién aceptado
        self._said = ""                                         # cómo acabó la entrega
        self.bridge = _Bridge()
        self.bridge.changed.connect(self._changed, Qt.QueuedConnection)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.frame = VK.WorkspaceFrame(SPACE)
        v.addWidget(self.frame)
        self.stripe = Strip()
        self.frame.layout().insertWidget(1, self.stripe)
        self.b_events_menu = self.frame.header_left(VK.button(tr("Eventos"), "ghost", "folder", tr("Empezar un evento o seguir con uno de antes")))
        self.events_menu = QMenu(self.b_events_menu)
        self.events_menu.aboutToShow.connect(self._fill_events)
        self.b_events_menu.setMenu(self.events_menu)
        self.title = self.frame.header_left(QLineEdit())        # el nombre del evento: se cambia aquí, arriba o en «Evento»
        self.title.setObjectName("wsTitle")
        self.title.setMinimumWidth(240)
        self.title.setPlaceholderText(tr("Sin evento"))
        self.title.setAccessibleName(tr("Nombre del evento"))
        self.title.setEnabled(False)
        self.title.editingFinished.connect(self._title_done)
        self.frame.add_page("panel", tr("Panel"), "info", self._panel_page())
        self.frame.add_page("event", tr("Evento"), "folder", self._event_page())
        self.now = NowPage()
        self.now.go.connect(self.frame.go)
        self.now.edit.connect(self.open_studio)
        self.frame.add_page("now", tr("En directo"), "eye", self.now)
        self.review = ReviewPage()
        self.review.go.connect(self.frame.go)
        self.review.edit.connect(self.open_studio)
        self.review.close_event.connect(self.open_close)
        self.frame.add_page("review", tr("Revisar"), "review", self.review)
        self.close_page = ClosePage()
        self.close_page.go.connect(self.frame.go)
        self.close_page.stay.connect(self.stay_live)
        self.close_page.review.connect(self.open_review)
        self.close_page.accepted.connect(self._closed)
        self.close_page.warn.connect(lambda t: self._warn(t))
        self.frame.add_hidden("close", self.close_page)
        self.wall = WallPage(self.cfg)
        self.frame.add_page("wall", tr("Pantalla del evento"), "monitor", self.wall)
        self.now.wall = self.wall
        self.now.wall_photo.connect(self.wall.toggle_photo)
        for p in (self.now, self.review):
            p.decided.connect(self.wall.sync)
        self.wall.changed.connect(self.now._second)
        self.wall.changed.connect(self.now._wall_button)
        self.gpage = GuestsPage(self.cfg)
        self.gpage.show_photo.connect(self.show_in_review)
        self.gpage.changed.connect(self._guests_changed)
        self.gpage.wall_qr.connect(lambda on: self.wall.set("qr", on))
        self.gpage.on_wall = lambda: bool(self.wall.opts["qr"])
        self.share = SharePage(self.cfg)
        self.share.changed.connect(self._guests_changed)
        self.share.wall_qr.connect(lambda on: self.wall.set("qr", on))
        self.share.on_wall = self.gpage.on_wall
        self.ways = GuestWays(self.share, self.gpage)           # con tu nube; o la del servidor propio, si algún día se enciende
        self.frame.add_page("guests", tr("Invitados"), "qr", self.ways)
        self.badge = QLabel("", self.frame.nav.viewport())      # cuántas cosas hay en la bandeja
        self.badge.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.badge.setAlignment(Qt.AlignCenter)
        self.badge.setStyleSheet(f"background: {T.DANGER}; color: {T.WHITE}; border-radius: 9px; padding: 1px 6px; font-weight: 700;")
        self.badge.hide()
        self.receive = ReceivePage()
        self.receive.back.connect(lambda: self.frame.go("now"))
        self.receive.card.connect(self.add_card)
        self.frame.add_hidden("receive", self.receive)
        self.now.receive.connect(self.open_receive)
        for k in ("now", "review", "wall", "guests"):
            self.frame.set_enabled(k, False)
        self.frame.pageChanged.connect(self._page)
        self.frame.nav.itemClicked.connect(self._nav_again)
        self.air: tuple | None = None
        self.frame.go("panel")
        self._fill_event()
        self._refresh_panel()
        QApplication.instance().aboutToQuit.connect(self.shutdown)

    # ------------------------------------------------------------------ el marco
    @property
    def doc(self) -> dict | None:
        """El evento abierto, para el nombre de arriba."""
        return {"name": self.info["name"]} if self.s is not None and self.info else None

    def _title_done(self) -> None:
        n = self.title.text().strip()
        if self.s is None or n == self.info.get("name"):
            return
        self.name.setText(n or self.info["name"])
        self._renamed()

    def _fill_events(self) -> None:
        m = self.events_menu
        m.clear()
        m.addAction(I.icon("plus", 18), tr("Empezar un evento"), self.new_event)
        rows = [e for e in EV.recent(self.cfg) if os.path.isdir(e["folder"]) and (self.s is None or not EV._same(e["folder"], self.s.folder))][:8]
        if rows:
            m.addSeparator()
        for e in rows:
            m.addAction((e.get("name") or EV.default_name(e["folder"])).replace("&", "&&"), lambda e=e: self.resume_event(e))

    def set_air(self, m) -> None:
        """Lo que ocupa el marco nuevo por cada lado (`space_frame`): las páginas de la foto llegan a los bordes; las demás se apartan. None = apagado."""
        self.air = None if m is None else tuple(m)
        self.stripe.setVisible(m is None)
        self._lay_air()

    def _lay_air(self) -> None:
        page, air = self.frame.pages.currentWidget(), self.air or (0, 0, 0, 0)
        full = hasattr(page, "set_air")
        if full:
            page.set_air(air)
        self.frame.pages.setContentsMargins(*((0, 0, 0, 0) if full else air))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.frame.current() == "panel" and self._big() != self._was_big:
            self._refresh_panel()

    # ------------------------------------------------------------------ Panel
    def _big(self) -> bool:
        return self.height() >= 900

    def _panel_page(self) -> QWidget:
        page = VK.Page(tr("Live Studio"), tr("Cada foto que llega a una carpeta se revela sola, y decides mientras disparas."))
        page.primary(tr("Empezar un evento"), "plus").clicked.connect(self.new_event)
        page.lay.insertStretch(1, 1)                            # con poco que enseñar, centrado en alto
        self._covers: dict = {}
        self._rows_were = self._was_big = None
        self.c_now = page.card()
        self.now_pic = QLabel()
        now = QVBoxLayout()
        now.setSpacing(10)
        head = QLabel(tr("Ahora").upper())
        head.setObjectName("cardTitle")
        self.now_name = QLabel("")
        self.now_name.setObjectName("h1")
        self.now_text = VK.note("", "muted")
        now.addStretch(1)
        now.addWidget(head)
        now.addWidget(self.now_name)
        now.addWidget(self.now_text)
        now.addSpacing(6)
        row = QHBoxLayout()
        self.b_open = VK.button(tr("Ver en directo"), "ghost", "eye")
        self.b_open.clicked.connect(self.stay_live)
        self.b_close = VK.button(tr("Cerrar el evento…"), "ghost", "check", tr("Enseña lo que cambiaría. Nada pasa hasta aceptarlo"))
        self.b_close.clicked.connect(self.open_close)
        self.b_stop = VK.button(tr("Dejar de recibir"), "ghost", "stop",
                                tr("Cierra el directo sin entregar nada. Se puede seguir cuando quieras donde estaba"))
        self.b_stop.clicked.connect(self.stop_event)
        for b in (self.b_open, self.b_close, self.b_stop):
            b.setMinimumHeight(44)
            row.addWidget(b)
        row.addStretch(1)
        now.addLayout(row)
        now.addStretch(1)
        both = QHBoxLayout()
        both.setSpacing(24)
        both.addWidget(self.now_pic)
        both.addLayout(now, 1)
        self.c_now.add(both)
        self.c_late = page.card(tr("Después de cerrar"))
        self.late_text = VK.note("", "warn")
        self.c_late.add(self.late_text)
        row = QHBoxLayout()
        for text, fn in ((tr("Añadir al evento"), lambda: self._late(True)), (tr("Dejar fuera"), lambda: self._late(False))):
            b = VK.button(text, "ghost")
            b.setMinimumHeight(44)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch(1)
        self.c_late.add(row)
        self.c_gone = page.card(tr("Galerías que se borran pronto"))
        self.gone_box = QVBoxLayout()
        self.c_gone.add(self.gone_box)
        self.c_out = page.card(tr("Entrega"))
        self.out_name = QLabel("")
        self.out_name.setObjectName("h1")
        self.out_text = VK.note("", "muted")
        self.out_bar = QProgressBar()
        self.c_out.add(self.out_name)
        self.c_out.add(self.out_text)
        self.c_out.add(self.out_bar)
        row = QHBoxLayout()
        self.b_halt = VK.button(tr("Parar"), "ghost", "pause", tr("Termina las que tiene a medias. Se puede seguir otro día"))
        self.b_halt.clicked.connect(self.halt_delivery)
        self.b_go_on = VK.button(tr("Seguir revelando"), "ghost", "play")
        self.b_go_on.clicked.connect(self.resume_delivery)
        self.b_folder = VK.button(tr("Abrir la carpeta"), "ghost", "folder")
        self.b_folder.clicked.connect(lambda: self._show_folder(os.path.join(self.s.out, "Entrega")))
        self.b_events = VK.button(tr("Abrir en Events"), "ghost", "events", tr("Para el ZIP de originales, la nube y lo demás"))
        self.b_events.clicked.connect(self.open_events)
        for b in (self.b_halt, self.b_go_on, self.b_folder, self.b_events):
            b.setMinimumHeight(44)
            row.addWidget(b)
        row.addStretch(1)
        self.c_out.add(row)
        self.c_how = page.card()
        row = QHBoxLayout()
        row.setSpacing(40)
        self.how_pics = []
        for n, art, title, text in ((1, "camara", tr("Elige dónde llegan"), tr("La carpeta donde la cámara o su programa deja las fotos. También una tarjeta, la wifi o el móvil.")),
                               (2, "aprobar", tr("Dispara y decide"), tr("Cada foto se revela sola con tu estilo. Conservas, descartas o marcas, y las enseñas en la sala.")),
                               (3, "entrega", tr("Cierra y entrega"), tr("Todo se revela a tamaño completo en su carpeta. Tus originales no se tocan."))):
            col = QVBoxLayout()
            col.setSpacing(12)
            col.addSpacing(12)
            pic = QLabel()
            self.how_pics.append((pic, art))
            col.addWidget(pic)
            col.addSpacing(8)
            t = QLabel(title)
            t.setObjectName("h1")
            col.addWidget(Step(n))
            col.addWidget(t)
            col.addWidget(VK.note(text, "muted"))
            col.addSpacing(12)
            col.addStretch(1)
            row.addLayout(col, 1)
        self.c_how.add(row)
        self.c_last = page.card(tr("Últimos eventos"))
        self.last_box = FlowLayout(spacing=16)
        self.c_last.add(self.last_box)
        return page

    def _refresh_panel(self) -> None:
        on, big = self.s is not None, self._big()
        if big != self._was_big:
            self._was_big = big
            side = 120 if big else 80
            for lab, art in self.how_pics:
                lab.setPixmap(shell_buttons.task_icon(art, side, LIVE))
        room = big and not (on and self.s.closed())             # cerrado, la entrega también tiene que caber
        if on:
            self.now_pic.setPixmap(self._cover(self.s.folder, *((450, 300) if room else (300, 200) if big else (240, 160))))
        for c in (self.c_now, self.c_late, self.c_out):
            c.setVisible(on)
        if on:
            st = self.s.status()
            changed = DL.changed_since(self.s) if st["closed"] else 0
            self.b_open.setText(tr("Seguir en directo") if st["closed"] else tr("Ver en directo"))
            self.b_close.setText(tr("Volver a cerrar…") if st["closed"] else tr("Cerrar el evento…"))
            self.b_close.setVisible(not st["closed"] or bool(changed))
            self.b_close.setEnabled(not self._delivering())
            self._refresh_out(st, changed)
            self.now_name.setText(self.info["name"])
            bits = [count(st["photos"], "foto recibida", "fotos recibidas"), tr("{n} por revisar").format(n=st["to_review"]),
                    count(st["favourites"], "favorita", "favoritas")]
            doing = (tr("Cerrado; se sigue mirando la carpeta") if st["watching"] else tr("Cerrado")) if st["closed"] else (
                tr("En pausa") if st["paused"] else tr("La carpeta no responde") if st["folder_lost"] else
                tr("Parado: queda poco disco") if st["hold"] else tr("Recibiendo fotos"))
            self.now_text.setText(doing + " · " + " · ".join(bits))
        soon = [r for r in GU.expiring(self.cfg) if not on or not EV._same(r["folder"], self.s.folder)]
        self.c_gone.setVisible(bool(soon))
        VK.clear_layout(self.gone_box)
        for r in soon:
            h = QHBoxLayout()
            t = QLabel(tr("«{n}»: {d}. Ábrelo para alargarla.").format(n=r["title"], d=tr("hoy") if not r["left"] else tr("en 1 día") if r["left"] == 1
                                                                      else tr("en {n} días").format(n=r["left"])))
            t.setTextFormat(Qt.PlainText)
            t.setWordWrap(True)
            h.addWidget(t, 1)
            b = VK.button(tr("Abrir el evento"), "ghost", "play")
            b.setMinimumHeight(44)
            b.setEnabled(os.path.isdir(r["folder"]))
            b.clicked.connect(lambda _=False, f=r["folder"]: self.open_guests(f))
            h.addWidget(b)
            self.gone_box.addLayout(h)
        rows = [e for e in EV.recent(self.cfg) if not on or not EV._same(e["folder"], self.s.folder)][:8]
        self.c_how.setVisible(not on and not rows)              # la primera vez, qué va a pasar; después, tus eventos
        self.c_last.setVisible(bool(rows))
        were = [room, [(e["folder"], e.get("name"), e.get("at"), os.path.isdir(e["folder"])) for e in rows]]
        if were != self._rows_were:                             # mientras llegan fotos, las tarjetas no se rehacen
            self._rows_were = were
            VK.clear_layout(self.last_box)
            for e in rows:
                self.last_box.addWidget(self._recent_card(e, room))

    def _refresh_out(self, st: dict, changed: int) -> None:
        """Las tarjetas de después de cerrar: tardías y entrega."""
        n = st["late"]
        self.c_late.setVisible(bool(n))
        self.late_text.setText(tr("Llegó 1 foto después de cerrar. No se revela ni se entrega sola.") if n == 1 else
                               tr("Llegaron {n} fotos después de cerrar. No se revelan ni se entregan solas.").format(n=n))
        busy, state = self._delivering(), DL.state(self.s)
        self.c_out.setVisible(bool(state) or busy)
        if not state and not busy:
            return
        left = DL.left(self.s)
        self.out_bar.setVisible(busy)
        self.b_halt.setVisible(busy and self.delivery is not None)
        self.b_halt.setEnabled(busy and not (self.delivery and self.delivery.cancel))
        self.b_go_on.setVisible(not busy and state == DL.PENDING and not changed)
        self.b_folder.setVisible(os.path.isdir(os.path.join(self.s.out, "Entrega")))
        self.b_events.setVisible(not busy)
        if busy:
            return
        self.out_name.setText(tr("Entrega lista") if state == DL.DONE else
                              tr("Falta 1 foto por revelar a tamaño completo") if left == 1 else
                              tr("Falta terminar la entrega") if not left else
                              tr("Faltan {n} fotos por revelar a tamaño completo").format(n=left))
        text = self._said or (tr("Está en {d}").format(d=PSS.short(os.path.join(self.s.out, "Entrega"), 3)) if state == DL.DONE else
                              tr("Lo ya hecho no se repite."))
        if changed:
            text += " " + (tr("Has cambiado o añadido 1 foto después de cerrar") if changed == 1 else
                           tr("Has cambiado o añadido {n} fotos después de cerrar").format(n=changed)) + ": " + tr(
                "no cuenta hasta volver a cerrar.")
        self.out_text.setText(text)
        self.out_text.setToolTip(os.path.join(self.s.out, "Entrega"))

    def _recent_card(self, e: dict, big: bool) -> QFrame:
        """Un evento de otro día: su foto en grande, cuándo fue y seguir con él."""
        w, tall = (324, 216) if big else (236, 150)
        card = QFrame()
        card.setObjectName("liveEvent")
        card.setStyleSheet(f"QFrame#liveEvent {{ background: {T.SURFACE_3}; border-radius: 12px; }}")
        card.setFixedWidth(w + 20)
        v = QVBoxLayout(card)
        v.setContentsMargins(10, 10, 10, 10)
        v.setSpacing(4)
        h = QHBoxLayout()
        here = os.path.isdir(e["folder"])
        name = Plain(e.get("name") or EV.default_name(e["folder"]))
        name.setStyleSheet(f"color: {T.TEXT_STRONG}; font-weight: 600; font-size: 12pt;")
        where = QLabel((ago(time.time() - e["at"]) if e.get("at") else "") + " · " + PSS.short(e["folder"]) +
                       ("" if here else " · " + tr("la carpeta no está. Si la has movido, elígela en «Evento»: sigue donde estaba")))
        where.setWordWrap(True)
        where.setToolTip(e["folder"])
        where.setObjectName("meta")
        where.setTextInteractionFlags(Qt.TextSelectableByMouse)
        pic = QLabel()
        pic.setPixmap(self._cover(e["folder"] if here else "", w, tall))
        v.addWidget(pic)
        v.addSpacing(4)
        v.addWidget(name)
        v.addWidget(where)
        v.addStretch(1)
        v.addSpacing(4)
        v.addLayout(h)
        h.setSpacing(8)
        b = VK.button(tr("Seguir"), "ghost", "play")
        b.setMinimumHeight(44)
        b.setEnabled(here)
        b.clicked.connect(lambda _=False, e=e: self.resume_event(e))
        x = VK.button("", "flat", "x", tr("Quitar de la lista. No borra nada de la carpeta"))
        x.setFixedSize(44, 44)
        x.setAccessibleName(tr("Quitar de la lista"))
        x.clicked.connect(lambda _=False, e=e: (EV.forget(self.cfg, e["folder"]), self._refresh_panel()))
        h.addWidget(b, 1)
        h.addWidget(x)
        return card

    def _cover(self, folder: str, w: int, h: int) -> QPixmap:
        """La última foto del evento que se reveló en directo; sin ninguna, su dibujo."""
        path, at = "", 0.0
        try:
            with os.scandir(os.path.join(folder, "Editadas", L.DIR)) as d:
                for x in d if folder else ():
                    if x.name.lower().endswith(".jpg") and x.stat().st_mtime > at:
                        path, at = x.path, x.stat().st_mtime
        except OSError:
            pass
        old = self._covers.get((folder, w, h))
        if old is not None and old[0] == (path, at):
            return old[1]
        pm = self._draw_cover(path, w, h)
        if path or not folder:
            self._covers[(folder, w, h)] = (path, at), pm
        return pm

    @staticmethod
    def _draw_cover(path: str, w: int, h: int) -> QPixmap:
        pm = QPixmap(w, h)
        pm.fill(Qt.transparent)
        im = QImage()
        try:
            if path:
                rd = QImageReader(path)
                rd.setAutoTransform(True)
                s = rd.size().scaled(w, h, Qt.KeepAspectRatioByExpanding)
                rd.setScaledSize(s)
                im = rd.read()
        except OSError:
            pass
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        shape = QPainterPath()
        shape.addRoundedRect(0, 0, w, h, 9, 9)
        p.setClipPath(shape)
        p.fillRect(0, 0, w, h, QColor(T.SURFACE_3))
        if im.isNull():
            p.drawPixmap((w - 40) // 2, (h - 40) // 2, I.pixmap("image", 40, T.MUTED))
        else:
            p.drawImage((w - im.width()) // 2, -round((im.height() - h) * .2), im)      # de una vertical, la parte de las caras
        p.end()
        return pm

    # ------------------------------------------------------------------ Evento
    def _card(self, row: QHBoxLayout, n: int, title: str) -> VK.Card:
        c = VK.Card()
        h = QHBoxLayout()
        h.setSpacing(9)
        t = QLabel(title)
        t.setObjectName("h1")
        t.setWordWrap(True)
        h.addWidget(Step(n))
        h.addWidget(t, 1)
        c.add(h)
        c.setMinimumWidth(270)
        row.addWidget(c, 1)
        return c

    def _switch_row(self, card, title: str, text: str, on: bool, live: bool = True, tag: str = "") -> Switch:
        h = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        a = QLabel(title)
        a.setWordWrap(True)
        col.addWidget(a)
        if text:
            col.addWidget(VK.note(text, "muted"))
        h.addLayout(col, 1)
        if tag:
            h.addWidget(Tag(tag))
        sw = Switch(on, title)
        sw.setEnabled(live)
        h.addWidget(sw)
        card.add(h)
        return sw

    def _event_page(self) -> QWidget:
        page = self.ev_page = VK.Page(tr("Empezar un evento"), tr("Tres cosas y a trabajar. Todo se puede cambiar durante el evento."))
        self.b_start = page.primary(tr("Empezar a recibir fotos"))
        self.b_start.setMinimumHeight(44)
        self.b_start.clicked.connect(self.start_event)
        self.ev_error = page.add(VK.note("", "warn"))
        self.ev_error.hide()
        row = QHBoxLayout()
        row.setSpacing(16)
        page.add(row)

        c = self._card(row, 1, tr("¿Dónde llegan las fotos?"))
        h = QHBoxLayout()
        self.path = QLineEdit()
        self.path.setReadOnly(True)
        self.path.setMinimumHeight(44)
        self.path.setPlaceholderText(tr("Elige la carpeta"))
        self.b_pick = VK.button(tr("Elegir…"), "ghost", "folder")
        self.b_pick.setMinimumHeight(44)
        self.b_pick.clicked.connect(self.pick_folder)
        h.addWidget(self.path, 1)
        h.addWidget(self.b_pick)
        c.add(h)
        self.checks = VK.note("", "muted")
        c.add(self.checks)
        self.name = QLineEdit()
        self.name.setMinimumHeight(40)
        self.name.setPlaceholderText(tr("Nombre del evento"))
        self.name.setAccessibleName(tr("Nombre del evento"))
        self.name.editingFinished.connect(self._renamed)
        c.add(self.name)
        o1 = Option(tr("Una carpeta donde la cámara o su programa dejan las fotos"),
                    tr("Por cable con el programa de la cámara o tarjeta con Wi-Fi: si llegan a la carpeta, valen"))
        o1.setChecked(True)
        o2 = Option(tr("Controlar la cámara desde PhootFlow"), tr("Sony primero"), tr("Próximamente"))
        o2.setEnabled(False)
        o2.setToolTip(tr("Próximamente"))
        for o in (o1, o2):
            c.add(o)
        c.add(VK.note(tr("RAW + JPG gemelos = una foto. Nunca se mueve ni se borra nada."), "faint"))
        self.b_card = VK.button(tr("Copiar también desde una tarjeta…"), "ghost", "down")
        self.b_card.setMinimumHeight(44)
        self.b_card.setToolTip(tr("Copia a la carpeta del evento lo que haya y lo que vaya llegando. De la tarjeta no se borra nada"))
        self.b_card.clicked.connect(self.add_card)
        c.add(self.b_card)
        self.b_receive = VK.button(tr("Recibir de la cámara o del móvil ›"), "ghost", "camera")
        self.b_receive.setMinimumHeight(44)
        self.b_receive.setToolTip(tr("Por la Wi-Fi: la cámara, si tiene «Transferencia FTP», o cualquier móvil con un código"))
        self.b_receive.clicked.connect(self.open_receive)
        c.add(self.b_receive)
        c.lay.addStretch(1)

        c = self._card(row, 2, tr("¿Con qué estilo?"))
        self.style_box = QVBoxLayout()
        self.style_box.setSpacing(6)
        c.add(self.style_box)
        self.style_group = QButtonGroup(self)
        c.add(VK.note(tr("Se cambia en cualquier momento; lo ya revelado se rehace solo, detrás de lo que llegue."), "muted"))
        b = VK.button(tr("Abrir «¿Cómo editar esta sesión?» ›"), "flat")
        b.setMinimumHeight(44)
        b.clicked.connect(self.open_setup)
        c.add(b)
        c.lay.addStretch(1)

        c = self._card(row, 3, tr("¿Qué pasa con cada foto?"))
        self._switch_row(c, tr("Revelar con el estilo al llegar"), tr("Primero una versión rápida; la definitiva, al cerrar el evento"),
                         True, live=False).setToolTip(tr("Siempre. Para parar un rato, «Pausar»"))
        self.sw_propose = self._switch_row(c, tr("Proponer descartar las movidas, repetidas y con ojos cerrados"),
                                           tr("Se marcan en la tira; decides tú. Nada se retira solo"), True)
        self.sw_propose.toggled.connect(self._propose_changed)
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {T.LINE};")
        c.add(line)
        self.b_wall = VK.button(tr("Pantalla del evento ›"), "ghost", "monitor", tr("Las fotos en otra pantalla o un proyector"))
        self.b_wall.setMinimumHeight(44)
        self.b_wall.clicked.connect(lambda: self.frame.go("wall"))
        c.add(self.b_wall)
        self.b_guests = VK.button(tr("Galería para los invitados ›"), "ghost", "qr", tr("Escanean un código y ven en su móvil las fotos que tú conservas"))
        self.b_guests.setMinimumHeight(44)
        self.b_guests.clicked.connect(lambda: self.frame.go("guests"))
        c.add(self.b_guests)
        self.published = VK.note("", "muted")
        c.add(self.published)
        c.lay.addStretch(1)
        return page

    def _fill_event(self) -> None:
        """Pone la página de acuerdo con lo elegido y con si hay un evento en marcha."""
        on = self.s is not None
        self.ev_page.set_title(tr("Evento en marcha") if on else tr("Empezar un evento"),
                               tr("Los cambios se aplican al momento.") if on
                               else tr("Tres cosas y a trabajar. Todo se puede cambiar durante el evento."))
        self.b_start.setText(tr("Volver al directo") if on else tr("Empezar a recibir fotos"))
        self.b_start.setEnabled(on or bool(self.folder))
        self.b_start.setToolTip("" if on or self.folder else tr("Elige antes la carpeta donde llegan las fotos"))
        for b in (self.b_wall, self.b_guests):
            b.setToolTip("" if on else tr("Se abre en cuanto empieces a recibir fotos"))
        self.b_card.setVisible(on and not self.s.closed())
        self.b_wall.setEnabled(on)
        self.b_guests.setEnabled(on)
        self.b_receive.setVisible(on)
        self.published.setText(tr("La galería está abierta: sale lo que has elegido en «Invitados», en copias reducidas.") if on and
                               (self.guests and self.guests.is_open() or self.cloud and self.cloud.is_open()) else tr(
                                   "Los invitados las ven por la wifi del local, en copias reducidas. Nada sale a internet.") if on and self.wifi and self.wifi.link() else tr("Ahora mismo no se publica nada: todo se queda en este equipo."))
        self.path.setText(PSS.short(self.folder))
        self.path.setToolTip(self.folder)
        self.path.setCursorPosition(len(self.folder))              # lo que distingue una carpeta es el final
        chk = EV.check_folder(self.folder) if self.folder else None
        self.checks.setVisible(bool(chk))
        if chk:
            self.checks.setText("✓ " + tr("Se puede escribir") + "   ✓ " + tr("{n} libres").format(n=gb(chk["free"]))
                                if chk["ok"] else "✕ " + chk["why"])
            self.checks.setStyleSheet(f"color: {T.OK if chk['ok'] else T.DANGER};")
            if not on:
                self.b_start.setEnabled(chk["ok"])
        self._fill_styles()

    def _fill_styles(self) -> None:
        for b in self.style_group.buttons():
            self.style_group.removeButton(b)
        VK.clear_layout(self.style_box)
        rows: list[tuple[str, str, dict]] = []                  # (nombre, explicación, valores)
        last = next((e for e in EV.recent(self.cfg) if e.get("values") and not (self.folder and EV._same(e["folder"], self.folder))), None)
        for name, p in SP.all_presets(self.cfg).items():
            rows.append((name, SP.describe(p), {k: v for k, v in p.items() if not k.startswith("_")}))
        if last:
            rows.append((tr("El del último evento"), last.get("name", ""), last["values"]))
        if self.values and self.preset not in [r[0] for r in rows]:
            rows.insert(0, (self.preset or tr("Elegido a mano"), tr("Lo que has puesto en «¿Cómo editar esta sesión?»"), self.values))
        if not self.values:
            self.preset, self.values = rows[0][0], dict(EV.base_values(), **rows[0][2])
        for name, text, values in rows:
            o = Option(name, text if len(text) < 90 else text[:88].rsplit(" ", 1)[0] + "…")
            o.setToolTip(text)
            o.setChecked(name == self.preset)
            self.style_group.addButton(o)
            o.clicked.connect(lambda _=False, n=name, v=values: self.set_style(n, dict(EV.base_values(), **v)))
            self.style_box.addWidget(o)

    # ------------------------------------------------------------------ elegir
    def new_event(self) -> None:
        if self.s is not None and not self._ask(tr("¿Empezar otro evento?"), tr(
                "«{n}» deja de recibir fotos. No se pierde nada: se puede seguir donde estaba.").format(n=self.info["name"])):
            return
        self.stop_event()
        self.folder, self.values, self.preset = "", {}, ""
        self.name.clear()
        self._fill_event()
        self.frame.go("event")

    def pick_folder(self) -> None:
        d = self._choose_dir(tr("La carpeta donde llegan las fotos"), self.folder)
        if not d or (self.s is not None and EV._same(d, self.s.folder)):
            return
        if self.s is not None:
            if not self._ask(tr("¿Cambiar de carpeta?"), tr(
                    "Es otro evento: «{n}» deja de recibir fotos y se queda guardado como está.").format(n=self.info["name"])):
                return
            keep = self.values, self.preset
            self.stop_event()
            self.values, self.preset = keep
        self.folder = os.path.normpath(d)
        was = EV.saved(self.folder)                             # un evento ya empezado: con su nombre y su estilo, no con otros
        self.name.setText(was.get("name") or EV.default_name(d))
        if was.get("values"):
            self.preset, self.values = was.get("preset", ""), was["values"]
            self.sw_propose.setChecked(bool(was.get("propose", True)))
        self._fill_event()

    def set_style(self, preset: str, values: dict) -> None:
        if (preset, values) == (self.preset, self.values):
            return
        self.preset, self.values = preset, values
        if self.s is not None:
            self.s.set_settings(EV.settings_from(values, self.cfg))
            for n in [n for n in self.s.notices if n["kind"] == "scene"]:
                self.s.ack(n["id"])
            self._save_info()
        self._fill_styles()

    def open_setup(self) -> None:
        """El panel de Events, con los valores de aquí: no toca lo que haya abierto en Events."""
        import session_setup_ui as SSUI
        out = os.path.join(self.folder, "Editadas") if self.folder else ""
        host = _SetupHost(self, self.folder, out, dict(EV.base_values(), **self.values), self.preset)
        dlg = SSUI.SessionSetupDialog(host, self.cfg)
        for b in dlg.findChildren(QPushButton):                 # abre los ajustes de Events: aquí no pinta nada
            if QPushButton.text(b).strip() == "Más ajustes":     # alguna tarjeta tapa `text` con su etiqueta
                b.hide()
        if self._exec(dlg) == QDialog.Accepted:
            self.set_style(dlg.preset_name or tr("Elegido a mano"), dlg.values())
        host.deleteLater()                                      # con su diálogo

    def _propose_changed(self, on: bool) -> None:
        if self.s is not None:
            self.s.set_propose(on)
            self._save_info()
            self._changed()

    def _renamed(self) -> None:
        if self.s is not None and self.name.text().strip():
            self._save_info()
            self.title.setText(self.info["name"])
            self._refresh_panel()

    def add_card(self) -> None:
        d = self._choose_dir(tr("La tarjeta o carpeta de la que copiar"), "")
        if not d or self.s is None:
            return
        a, b = os.path.normcase(os.path.abspath(d)), os.path.normcase(self.s.folder)
        if a == b or b.startswith(a.rstrip("\\/") + os.sep) or a.startswith(b + os.sep):
            return self._warn(tr("Esa carpeta es la del evento, está dentro de ella o la contiene. Elige la de la tarjeta."))
        self.s.add_source(d)
        self.frame.go("now")

    # ------------------------------------------------------------------ empezar y parar
    def start_event(self) -> bool:
        if self.s is not None:
            self.frame.go("now")
            return True
        return self._open(self.folder, self.name.text().strip(), self.preset, self.values, self.sw_propose.isChecked())

    def resume_event(self, e: dict) -> bool:
        """Seguir un evento donde estaba, con su estilo."""
        if self.s is not None:
            if not self._ask(tr("¿Cambiar de evento?"), tr("«{n}» deja de recibir fotos. Se puede seguir donde estaba.").format(
                    n=self.info["name"])):
                return False
            self.stop_event()
        return self._open(e["folder"], e.get("name", ""), e.get("preset", ""), e.get("values") or {}, e.get("propose", True))

    def _open(self, folder: str, name: str, preset: str, values: dict, propose: bool) -> bool:
        self.ev_error.hide()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        s = None
        try:
            values = values or EV.base_values()
            s = L.LiveSession(folder, st=EV.settings_from(values, self.cfg), on_change=self.bridge.poke, **self._kw)
            s.propose = propose
            s.open()                                            # aquí, no en un hilo: los detectores se crean en el principal
        except (OSError, ST.InUse) as e:
            self.ev_error.setText(tr("No se ha podido empezar: {e}").format(e=claro(e)))
            self.ev_error.show()
            self.folder, self.values, self.preset = folder, values, preset
            self.name.setText(name or EV.default_name(folder))
            self._fill_event()
            self.frame.go("event")
            return False
        finally:
            QApplication.restoreOverrideCursor()
        self.s, self.folder, self.values, self.preset = s, folder, values, preset
        self.name.setText(name or EV.default_name(folder))
        self.sw_propose.blockSignals(True)
        self.sw_propose.setChecked(propose)
        self.sw_propose.blockSignals(False)
        self._save_info()
        self.title.setText(self.info["name"])
        self.title.setEnabled(True)
        self._accepted, self._said = None, ""
        for page in (self.now, self.review, self.close_page):
            page.bind(s)
        self.wall.bind(s, self.info["name"])
        self.guests = GU.Guests(self.cfg, s, on_change=self.bridge.poke)
        self.desk = RC.Desk(self.cfg, s, self.info["name"], self.bridge.poke, **self.desk_kw)
        self.receive.bind(s, self.desk)
        self.gpage.bind(s, self.guests, self.info["name"])
        self.cloud = CL.Cloud(self.cfg, s, self.cloud_drive, self.bridge.poke)
        self.wifi = WF.Wifi(self.cfg, s, self.bridge.poke, **self.wifi_kw)
        self.share.bind(s, self.cloud, self.info["name"], self.wifi)
        self.ways.choose(GU.enabled(self.cfg) and not self.cloud.is_open() and not self.wifi.is_open() or self.guests.is_open())
        if self.cloud.is_open():
            self.cloud.start()
        if self.guests.is_open():
            self.guests.start()
        for k in ("now", "review", "wall", "guests"):
            self.frame.set_enabled(k, True)
        self.frame.nav.item(self.frame.keys().index("now")).setIcon(_dot_icon("eye"))
        self._fill_event()
        self._refresh_panel()
        s.start()
        self.frame.go("panel" if s.closed() else "now")
        return True

    def _save_info(self) -> None:
        self.info = {"name": self.name.text().strip() or EV.default_name(self.folder), "preset": self.preset,
                     "values": self.values, "propose": self.sw_propose.isChecked()}
        self.s.style_label = self.preset
        self.wall.set_name(self.info["name"])
        self.s.store.put("meta", "event", self.info)
        try:
            self.s.store.flush()
            EV.remember(self.cfg, self.folder, self.info)
        except OSError as e:
            self._warn(tr("No se ha podido guardar el evento: {e}").format(e=claro(e)))

    def stop_event(self, quiet: bool = False) -> None:
        """Deja de recibir y guarda. No entrega nada (eso es cerrar el evento)."""
        if self.s is None:
            return
        self.s.on_change = None
        QApplication.setOverrideCursor(Qt.WaitCursor)           # termina las fotos que tenga a medias
        try:
            for job in (self.preparing, self.delivery):
                if job is not None:
                    job.cancel = True
                    self._wait(job.wait)
            self.preparing = self.delivery = None
            for page in (self.receive, self.wall, self.now, self.review, self.close_page):
                page.bind(None)
            g, d, c, w = self.guests, self.desk, self.cloud, self.wifi
            self.guests = self.desk = self.cloud = self.wifi = None
            self.gpage.bind(None)
            self.share.bind(None)
            self._guests_changed()

            def off():                                          # lo que esté subiendo o llegando acaba su trozo
                d.stop()
                g.stop()
                c.stop()
                w.stop()
            halt = threading.Thread(target=off, daemon=True)
            halt.start()
            self._wait(lambda ms: (halt.join(ms / 1000), not halt.is_alive() and not self.gpage.waiting())[1])
            s, self.s = self.s, None
            why = ""
            halt = threading.Thread(target=s.stop, daemon=True)
            halt.start()
            self._wait(lambda ms: (halt.join(ms / 1000), not halt.is_alive())[1])
            try:
                s.close()
            except OSError as e:                                # sin la carpeta: lo decidido ya estaba guardado, foto a foto
                why = claro(e)
        finally:
            QApplication.restoreOverrideCursor()
        self.title.setText("")
        self.title.setEnabled(False)
        self.frame.nav.item(self.frame.keys().index("now")).setIcon(I.icon("eye", 18))
        for k in ("now", "review", "wall", "guests"):
            self.frame.set_enabled(k, False)
        if self.frame.current() in ("close", "receive"):
            self.frame.go("panel")
        self._fill_event()
        self._refresh_panel()
        if why and not quiet:
            self._warn(tr("El evento ha parado, pero no se ha podido guardar del todo: {e}. Lo que decidiste está a salvo; el "
                          "resto se repasa al seguirlo.").format(e=why))

    def _wait(self, done) -> None:
        """Espera a que acaben las fotos a medias (una de 24 MP a tamaño completo tarda) sin que la ventana parezca colgada."""
        if done(300):
            return
        box = QProgressDialog(tr("Terminando las fotos que están a medias…"), "", 0, 0, self.window())
        box.setWindowTitle(tr("En directo"))
        box.setCancelButton(None)
        box.setWindowModality(Qt.ApplicationModal)
        box.setMinimumDuration(0)
        box.show()
        while not done(40):
            QApplication.processEvents(QEventLoop.ExcludeUserInputEvents)
        box.hide()
        box.deleteLater()

    # ------------------------------------------------------------------ puesta al día
    def _changed(self) -> None:
        self.bridge.taken()
        if self.s is None:
            return
        self.wall.sync()                                        # la sala, siempre: se mire la página que se mire
        page = self.frame.current()
        if page == "panel":
            self._refresh_panel()
        elif page == "close":
            self.close_page.tick()
        elif self.isVisible() and page in ("now", "review"):
            self.frame.page(page).refresh()
        if page == "receive":
            self.receive.refresh()
        self.ways.refresh()                                     # también sin mirarla: el código de la sala y lo que espera

    def _page(self, key: str) -> None:
        self._lay_air()
        if key == "receive":                                    # sigue marcado «En directo»: es parte de él
            nav = self.frame.nav
            nav.blockSignals(True)
            nav.setCurrentRow(self.frame.keys().index("now"))
            nav.blockSignals(False)
        if key == "panel":
            self._refresh_panel()
        elif key == "event":
            self._fill_event()
        elif key in ("now", "review", "guests", "receive"):
            QTimer.singleShot(0, self, self.frame.page(key).refresh)

    # ------------------------------------------------------------------ invitados y recibir
    def _guests_changed(self) -> None:
        n, g = self.gpage.badge(), self.guests
        link, net = self.share.codes()
        self.wall.set_link(link or (g.link() if g is not None and not g.state().get("closing") else ""), net)
        self.badge.setText(str(n) if n < 100 else "99+")
        self.badge.adjustSize()
        r = self.frame.nav.visualItemRect(self.frame.nav.item(self.frame.keys().index("guests")))
        self.badge.move(r.right() - self.badge.width() - 10, r.center().y() - self.badge.height() // 2)
        self.badge.setVisible(bool(n))

    def open_guests(self, folder: str) -> None:
        e = next((e for e in EV.recent(self.cfg) if EV._same(e["folder"], folder)), None) or {"folder": folder}
        if self.resume_event(e):
            self.frame.go("guests")

    def _nav_again(self, it) -> None:
        """Pulsar «En directo» desde «Recibir fotos», que ya lo tiene marcado, vuelve al directo."""
        if self.frame.current() == "receive" and self.frame.nav.row(it) == self.frame.keys().index("now"):
            self.frame.go("now")

    def open_receive(self, tab: str = "") -> None:
        if self.s is not None:
            if tab == PHONE:
                self.receive.show_tab(PHONE)
            self.frame.go("receive")

    def show_in_review(self, key: str) -> None:
        self.open_review()
        self.review.show_key(key)
    # ------------------------------------------------------------------ revisar y cerrar
    def open_review(self, which: str = ALL) -> None:
        self.review.set_filter(which)
        self.frame.go("review")

    def open_close(self) -> None:
        if self.s is None:
            return
        if self._delivering():
            return self._warn(tr("Se está revelando la entrega. Espera a que acabe o párala, y vuelve a cerrar."))
        self.frame.go("close")
        self.close_page.enter()

    def export_current(self) -> None:
        """«Exportar» de arriba: aquí se entrega al cerrar el evento; ya cerrado, su entrega está en el Panel."""
        if self.s is None:
            self.frame.go("panel")
            return self._warn(tr("No hay ningún evento abierto. Empieza uno o sigue con uno de los últimos."))
        if self.s.closed() and not DL.changed_since(self.s) or self._delivering():
            self.frame.go("panel")
            return self._refresh_panel()
        self.open_close()

    def stay_live(self) -> None:
        """«Seguir en directo»: si ya se había cerrado, lo que llegue vuelve a entrar como siempre."""
        if self.s.closed():
            if not self._ask(tr("¿Seguir en directo?"), tr("Lo que llegue vuelve a entrar en el evento. Para entregarlo, se cierra "
                                                          "otra vez; lo ya entregado se queda como está.")):
                return
            try:
                self.s.reopen()
            except OSError as e:
                return self._warn(tr("No se ha podido guardar: {e}").format(e=claro(e)))
        self.frame.go("now")

    def _closed(self, plan) -> None:
        """Aceptado: a revelar la entrega a tamaño completo, sin parar lo demás."""
        self._accepted = plan.photos, plan.st
        self.s.resume()                                         # la pausa era del directo, no de lo que llegue después
        self.frame.go("panel")
        try:
            DL.start(self.s)
        except OSError as e:
            return self._warn(tr("El evento está cerrado, pero la entrega no ha empezado: {e}").format(e=claro(e)))
        self._deliver(*self._accepted)

    def _delivering(self) -> bool:
        return self.delivery is not None or self.preparing is not None

    def _deliver(self, photos: list, st) -> None:
        import engine as E
        E.prepare_detectors(st.workers)                         # en el hilo principal
        self._said, self._began = "", None
        job = self.delivery = DeliverThread(self.s, photos, st, self)
        job.step.connect(self._delivered_some)
        job.ended.connect(self._delivery_ended)
        job.failed.connect(lambda why: self._delivery_ended({"why": why}))
        self.out_name.setText(tr("Revelando a tamaño completo…"))
        self.out_text.setText("")
        self.out_bar.setRange(0, 0)
        job.start()
        self._refresh_panel()

    def _delivered_some(self, k: int, n: int) -> None:
        if self._began is None:
            self._began = time.monotonic(), k
        t0, k0 = self._began
        self.out_bar.setRange(0, max(1, n))
        self.out_bar.setValue(k)
        self.out_name.setText(tr("Revelando a tamaño completo: {k} de {n}").format(k=k, n=n))
        eta = ""
        if k - k0 >= 2 and k < n:                               # con una sola no se sabe
            left = (time.monotonic() - t0) / (k - k0) * (n - k)
            eta = (tr("Queda menos de 1 min.") if left < 30 else tr("Quedan unos {t}.").format(t=_left(left))) + " "
        self.out_text.setText(tr("Parando: termina las que tiene a medias…") if self.delivery and self.delivery.cancel else
                              eta + tr("Puedes seguir con otra cosa."))

    def _delivery_ended(self, r: dict) -> None:
        job, self.delivery = self.delivery, None
        if job is not None:
            job.wait()
        if self.s is None:
            return
        if r.get("why"):
            self._said = tr("Se ha parado: {why}. Lo ya hecho no se repite.").format(why=r["why"])
        elif r["stopped"] == "disk":
            self._said = tr("Queda poco disco. Libera sitio y sigue: lo ya hecho no se repite.")
        elif r["errors"]:
            names = list(r["errors"])
            self._said = tr("No se han podido revelar: {f}. Los originales no se tocan.").format(
                f=", ".join(names[:4]) + (tr(" y {n} más").format(n=len(names) - 4) if len(names) > 4 else ""))
        elif r.get("retired"):
            self._said = tr("1 foto que descartaste ha salido de la entrega: está en «Retiradas».") if r["retired"] == 1 else tr(
                "{n} fotos que descartaste han salido de la entrega: están en «Retiradas».").format(n=r["retired"])
        self._refresh_panel()

    def halt_delivery(self) -> None:
        if self.delivery is not None:
            self.delivery.cancel = True
            self.out_text.setText(tr("Parando: termina las que tiene a medias…"))
            self.b_halt.setEnabled(False)

    def resume_delivery(self) -> None:
        """Seguir donde se quedó. Otro día no hay nada en memoria: se repasa la sesión, sin decidir nada."""
        if self.s is None or self._delivering():
            return
        if self._accepted and not DL.changed_since(self.s):
            return self._deliver(*self._accepted)
        job = self.preparing = PlanThread(self.s, self)
        job.ready.connect(self._ready_again)
        job.failed.connect(lambda why: setattr(self, "_said", tr("No se ha podido seguir: {why}").format(why=why)))
        job.finished.connect(self._prepared)
        self.out_name.setText(tr("Preparando la entrega…"))
        self.out_text.setText("")
        self.out_bar.setRange(0, 0)
        job.start()
        self._refresh_panel()

    def _ready_again(self, plan) -> None:
        self._accepted = plan.photos, plan.st

    def _prepared(self) -> None:
        job, self.preparing = self.preparing, None
        if self.s is not None and job is not None and not job.cancel and self._accepted:
            self._deliver(*self._accepted)
        else:
            self._refresh_panel()

    def _late(self, add: bool) -> None:
        try:
            self.s.add_late() if add else self.s.leave_out()
        except OSError as e:
            self._warn(tr("No se ha podido guardar: {e}").format(e=claro(e)))
        self._refresh_panel()

    def _show_folder(self, path: str) -> None:
        try:
            sistema.open_path(path if os.path.isdir(path) else self.s.folder)
        except OSError as e:
            self._warn(tr("No se puede abrir la carpeta: {e}").format(e=claro(e)))

    def open_events(self) -> None:
        if self.host is None or not hasattr(self.host, "open_session_file"):
            return self._warn(tr("Desde aquí no se puede abrir Events."))
        folder = self.s.folder
        self.stop_event()                                       # Events y el directo no escriben a la vez en la misma sesión
        self.host.open_session_file(folder)

    def open_studio(self, path: str) -> None:
        """Retocar en Studio con ida y vuelta: al guardar, el directo la vuelve a revelar con el retoque."""
        if self.host is None or not hasattr(self.host, "open_in"):
            return self._warn(tr("Desde aquí no se puede abrir Studio."))
        import studio_engine as SE
        ph = self.s.photos[os.path.basename(path)]
        style = ph.live_style or self.s.st.style                # lo mismo que hace la revisión de Events, con el estilo de aquí
        init = SE.from_style(SE.auto_settings(ph, cam=False), style)
        if style.get("cube"):
            init.update(lut=style["cube"], lut_strength=int(100 * float(style.get("cube_strength", 1.0))))
        self.host.open_in("studio", path, SPACE.env, True, init=init)

    # ------------------------------------------------------------------ contrato con el Shell
    def save_now(self) -> None:
        """Al salir del espacio: el directo sigue recibiendo; lo decidido ya está guardado."""

    def shutdown(self) -> None:
        self.share.stop()
        self.stop_event(quiet=True)                             # nada impide cerrar el programa

    # ------------------------------------------------------------------ diálogos (sustituibles en pruebas)
    def _choose_dir(self, title: str, start: str) -> str:
        return QFileDialog.getExistingDirectory(self, title, start)

    def _ask(self, title: str, text: str) -> bool:
        return QMessageBox.question(self, title, text) == QMessageBox.Yes

    def _warn(self, text: str) -> None:
        QMessageBox.warning(self, APP, text)

    def _exec(self, dlg) -> int:
        return dlg.exec()

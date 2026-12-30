"""«Pantalla del evento» (Qt): lo que ven los invitados en el proyector y sus mandos en PhootFlow (lámina 4, D-217).

Tres piezas: `Stage` (qué se ve ahora; lo pintan igual la sala y la vista previa), `WallWindow` (la ventana de la sala: solo
fotos y tu marca, nunca avisos, nombres de archivo ni controles) y `WallPage` (los mandos).

Reglas: lo que deja de poder verse desaparece en el acto, sin fundido; la ventana sale sin quitar el foco al trabajo; si se
desconecta su pantalla se esconde antes de que Windows la lleve a la principal, y vuelve sola cuando esa pantalla vuelve.
"""
from __future__ import annotations

import time

from PySide6.QtCore import QObject, QPointF, QRect, QRectF, QSize, QSizeF, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QImage, QPainter, QPixmap
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

import icons as I
import theme as T
from assistant_ui import AVOID
from settings_link import tr
from workspaces import view_kit as VK

from . import wall as W
from .now_view import _Load, _Loaded
from .ui_kit import LIVE, BigButton, Option, Switch, qr_image
import sistema

FADE_S = 0.8
TITLE_S = 5.0
FRAME_MS = 33
ZOOM = 0.06                     # «Acercar despacio»: de 94 % a 100 %; nunca recorta la foto
BLACK = "#000000"
ROOM = T.fixed(T.NIGHT)            # lo que ve la sala es igual con el programa de noche o de día


def awake(on: bool) -> None:
    """Que la pantalla no se apague ni salte el salvapantallas mientras hay público."""
    sistema.keep_awake(on, screen=True)


def displays() -> list[dict]:
    """Las pantallas conectadas: {id, name, geo, dpr, screen}."""
    import shell_detach as SD
    scr, _primary = SD.screens()
    out = []
    for q in QGuiApplication.screens():
        sid, g, k = SD.qscreen_id(q), q.geometry(), q.devicePixelRatio()
        out.append({"id": sid, "geo": g, "dpr": k, "screen": q,
                    "name": f"{SD.screen_label(sid, scr)} · {round(g.width() * k)} × {round(g.height() * k)}"})
    return out


def _same_display(a: str, b: str) -> bool:
    """El mismo monitor aunque vuelva con otra resolución."""
    return bool(a) and a.rsplit("@", 1)[0] == b.rsplit("@", 1)[0]


def brand_logo(cfg_dir: str) -> dict | None:
    """{path, name, light}: el logotipo de la marca activa para fondo oscuro; `light` = solo vale sobre blanco."""
    try:
        from brand_core import applications as BA
        from brand_core import kit as BK
        from brand_core import model as BM
        b = BK.active(cfg_dir)
        lg = BM.logo_for(b, "dark") if b else None
        got = BA.logo_png(cfg_dir, b, lg) if lg else None
        return {"path": got[0], "name": b["name"], "light": lg["background"] == "light"} if got else None
    except Exception:                                           # sin marca se sigue: el logo es un adorno
        return None


class Stage(QObject):
    """Lo que se está viendo. `tick()` cada segundo o antes; `sync()` cuando cambia algo en el evento."""

    repaint = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.s, self.opts, self.pl = None, dict(W.DEFAULTS), W.Playlist()
        self.clock = time.monotonic
        self.size = QSize(1920, 1080)
        self.running = self.frozen = self.black = False
        self.cur = self.prev = None                             # (clave, versión, QPixmap)
        self.since = self.due = self.title_until = 0.0
        self.name = ""
        self.logo, self.logo_light = QPixmap(), False
        self.net, self.net_qr = "", None                        # el de la wifi, si hace falta entrar en ella antes
        self.link, self.qr = "", None                           # el código de la galería de invitados
        self._want: tuple | None = None
        self._cut = False
        self._failed = 0
        self.loaded = _Loaded()
        self.loaded.done.connect(self._ready)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.anim = QTimer(self, interval=FRAME_MS, timeout=self._frame)

    def bind(self, session, opts: dict, name: str) -> None:
        self.pool.clear()
        self.anim.stop()
        self.s, self.opts, self.name = session, opts, name
        self.pl.reset()
        self.running = self.frozen = self.black = False
        self.cur = self.prev = self._want = None
        self.sync()

    # ------------------------------------------------------------------ qué toca
    def sync(self) -> None:
        """Al día con lo decidido. Una foto que ya no puede salir se va ahora mismo."""
        if self.s is None:
            return
        self.pl.update(self.s.wall(self.opts["which"]), self.opts["ahead"])
        items = self.pl.items
        if self.prev and self.prev[0] not in items:
            self.prev = None
        if self._want and self._want[0] not in items:
            self._want = None
        if self.cur and self.cur[0] not in items:
            self.cur = self.prev = None
            self._cut = True                                    # la siguiente entra sin fundido
            self.repaint.emit()
        if self.cur is None:
            if self._want is None and items:
                self.advance()
        elif self._want is None and items[self.cur[0]]["version"] != self.cur[1]:
            self._load(self.cur[0])                             # se ha vuelto a revelar
        if self.running and not self.frozen and self.pl.first and self.cur and self.due > self.since + self.min_s():
            self.due = max(self.clock(), self.since + self.min_s())     # una nueva no espera el turno entero

    def min_s(self) -> float:
        return min(3.0, self.opts["every"])

    def restart(self) -> None:
        """Otro «qué se ve»: la vuelta empieza de nuevo."""
        self.pl.reset()
        self._want = None
        self.sync()

    def advance(self) -> None:
        k = self.pl.next()
        if self.cur and k == self.cur[0] and len(self.pl.order) > 1:
            k = self.pl.next()
        self.due = self.clock() + self.opts["every"]
        if k and not (self.cur and k == self.cur[0]):
            self._load(k)

    def _load(self, key: str) -> None:
        i = self.pl.items[key]
        self._want = (key, i["version"], QSize(self.size))
        self.pool.clear()
        self.pool.start(_Load(self._want, i["path"], self.size, self.loaded))

    def _ready(self, token, img: QImage) -> None:
        if token != self._want:
            return
        self._want = None
        key, version, _size = token
        if key not in self.pl.items:
            return
        if img.isNull():                                        # la carpeta no responde: se queda la que hay, sin decir nada
            self._failed += 1
            if self._failed < min(5, len(self.pl.items)):
                self.advance()
            return
        self._failed = 0
        again = bool(self.cur) and self.cur[0] == key
        soft = not self._cut and self.opts["effect"] != W.CUT and self.running and not self.black
        self.prev = self.cur if soft else None
        self.cur, self._cut = (key, version, QPixmap.fromImage(img)), False
        if not again:
            self.since = max(self.clock(), self.title_until)    # el nombre del evento no le quita tiempo a la primera
            self.due = self.since + self.opts["every"]
            self._fade_from = self.since if soft else self.since - FADE_S
        self.prev = None if again else self.prev
        self._animate()
        self.repaint.emit()

    _fade_from = 0.0
    _held = 0.0                                                 # cuándo se congeló

    def tick(self) -> None:
        if self.s is None:
            return
        self.sync()
        if self.running and not self.frozen and not self.black and self._want is None and self.clock() >= max(self.due, self.title_until):
            self.advance()

    # ------------------------------------------------------------------ mandos
    def run(self, on: bool) -> None:
        self.running, self.frozen, self.black = on, False, False
        now = self.clock()
        self.title_until = now + TITLE_S if on and self.opts["title"] and self.name else 0.0
        self.since, self._fade_from, self.prev = max(now, self.title_until), self.title_until or now - FADE_S, None
        self.due = self.since + self.opts["every"]
        self._animate()
        self.repaint.emit()

    def freeze(self, on: bool) -> None:
        now = self.clock()
        if on and not self.frozen:
            self._held = now
        elif not on and self.frozen:
            self.since += now - self._held                      # sigue donde estaba
            self.due = now + self.opts["every"]
        self.frozen = on
        self._animate()

    def set_black(self, on: bool) -> None:
        self.black = on
        if not on:
            now = self.clock()
            self.prev, self.due = None, now + self.opts["every"]
            if now >= self.title_until:
                self._fade_from = now - FADE_S                  # entera ya: si el fundido acababa de empezar, seguiría negro
        self._animate()
        self.repaint.emit()

    def set_logo(self, path: str, light: bool) -> None:
        self.logo, self.logo_light = QPixmap(path) if path else QPixmap(), light
        self.repaint.emit()

    def set_link(self, link: str, net: str = "") -> None:
        if (link, net) != (self.link, self.net):
            self.link, self.qr = link, qr_image(link) if link else None
            self.net, self.net_qr = net, qr_image(net) if link and net else None
            self.repaint.emit()

    def _busy(self) -> bool:
        now = self.clock()
        return self.running and not self.black and (now < self.title_until + FRAME_MS / 500 or now - self._fade_from < FADE_S + .05 or (
            self.opts["effect"] == W.ZOOM and self.cur is not None and not self.frozen))

    def _animate(self) -> None:
        if self._busy():
            self.anim.start()

    def _frame(self) -> None:
        if not self._busy():
            self.anim.stop()
            self.prev = None
        self.repaint.emit()

    def left(self) -> int:
        return max(0, round(max(self.due, self.title_until) - self.clock()))

    # ------------------------------------------------------------------ pintar
    def paint(self, p: QPainter, r: QRectF, font: QFont) -> None:
        """Lo mismo en la sala y en la vista previa. Aquí no se escribe nada más que el nombre del evento."""
        p.fillRect(r, QColor(BLACK))
        if self.black:
            return
        p.save()
        p.setClipRect(r)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        now = self.clock()
        if now < self.title_until or (self.cur is None and self.opts["title"] and self.name and self.running):
            self._title(p, r, font)
        elif self.cur:
            a = min(1.0, max(0.0, (now - self._fade_from) / FADE_S))
            if self.prev and a < 1:
                self._photo(p, r, self.prev[2], 1 - a, 1.0 if self.opts["effect"] == W.ZOOM else None)
            self._photo(p, r, self.cur[2], a, self._zoom(now))
        if self.opts["logo"] and not self.logo.isNull():
            self._logo(p, r)
        if self.opts["qr"] and self.qr is not None and self.running:
            self._code(p, r)
        p.restore()

    def _zoom(self, now: float) -> float | None:
        if self.opts["effect"] != W.ZOOM:
            return None
        t = ((self._held if self.frozen else now) - self.since) / (self.opts["every"] + FADE_S)
        return min(1.0, max(0.0, t)) if self.running else 1.0

    @staticmethod
    def _photo(p, r, pm: QPixmap, alpha: float, t: float | None) -> None:
        s = QSizeF(pm.size()).scaled(r.size(), Qt.KeepAspectRatio)
        if t is not None:
            s *= 1 - ZOOM * (1 - t)
        box = QRectF(QPointF(0, 0), s)
        box.moveCenter(r.center())
        p.setOpacity(alpha)
        p.drawPixmap(box if t is not None else QRectF(box.toRect()), pm, QRectF(pm.rect()))
        p.setOpacity(1)

    def _title(self, p, r, font) -> None:
        f = QFont(font)
        f.setWeight(QFont.DemiBold)
        size = r.height() / 11
        f.setPixelSize(max(8, int(size)))
        wide = QFontMetrics(f).boundingRect(self.name).width()
        if wide > r.width() * .86:
            f.setPixelSize(max(8, int(size * r.width() * .86 / wide)))
        p.setFont(f)
        p.setPen(QColor(ROOM["WHITE"]))
        p.drawText(r, Qt.AlignCenter, self.name)

    def _code(self, p, r) -> None:
        """Abajo a la derecha, a un quinto del alto: se lee desde unos metros. Sin texto, como todo en la sala. Por la wifi son dos: primero
        el de la red, a la izquierda, con su dibujo encima."""
        pad, x = r.height() * .037, r.right()
        p.save()
        for im, icon in ((self.qr, "image"), (self.net_qr, "wifi")):
            if im is None:
                continue
            n = im.width()
            side = r.height() * .22
            side = max(1, int(side / n)) * n if side >= n else side     # módulos enteros: bordes limpios
            p.setRenderHint(QPainter.SmoothPixmapTransform, side < n)
            x -= pad + side
            p.drawImage(QRectF(QRectF(x, r.bottom() - pad - side, side, side).toRect()), im)
            if self.net_qr is not None:
                k = r.height() * .06
                b = QRectF(x + (side - k) / 2, r.bottom() - pad - side - k * 1.25, k, k)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(0, 0, 0, 150))
                p.drawEllipse(b.adjusted(-k * .1, -k * .1, k * .1, k * .1))
                p.setRenderHint(QPainter.SmoothPixmapTransform)
                p.drawPixmap(b.adjusted(k * .15, k * .15, -k * .15, -k * .15).toRect(), I.pixmap(icon, 64, ROOM["WHITE"]))
        p.restore()

    def _logo(self, p, r) -> None:
        k = r.height() / 1080
        s = QSizeF(self.logo.size()).scaled(QSizeF(360 * k, 72 * k), Qt.KeepAspectRatio)
        pad = 14 * k
        box = QRectF(r.x() + 48 * k, r.bottom() - 40 * k - s.height() - 2 * pad, s.width() + 2 * pad, s.height() + 2 * pad)
        bg = QColor(ROOM["WHITE" if self.logo_light else "INK"])
        bg.setAlphaF(.92 if self.logo_light else .45)
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(box, 14 * k, 14 * k)
        inner = box.adjusted(pad, pad, -pad, -pad)
        pm = self.logo
        if inner.width() < pm.width() / 2:                      # en la vista previa: reducido bien, sin dientes
            pm = pm.scaled(inner.size().toSize() * p.device().devicePixelRatioF(), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        p.drawPixmap(inner, pm, QRectF(pm.rect()))


class WallWindow(QWidget):
    """La ventana de la sala. Sin barra, sin cursor, sin menú. Esc = negro."""

    strayed = Signal()          # ya no está en su pantalla
    closed = Signal()

    def __init__(self, stage: Stage, geo: QRect, screen=None):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.stage, self.geo = stage, QRect(geo)
        self.setWindowTitle("PhootFlow")
        self.setAttribute(Qt.WA_ShowWithoutActivating)          # quien está trabajando no pierde el foco
        self.setAttribute(Qt.WA_QuitOnClose, False)             # cerrar PhootFlow la cierra, no al revés
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setCursor(Qt.BlankCursor)
        self.setContextMenuPolicy(Qt.PreventContextMenu)
        if screen is not None:
            self.setScreen(screen)
        self.setGeometry(self.geo)
        stage.repaint.connect(self.update)

    def place(self, geo: QRect) -> None:
        self.geo = QRect(geo)
        self.setGeometry(self.geo)

    def moveEvent(self, e):
        super().moveEvent(e)
        if self.isVisible() and not self.geo.contains(self.geometry().center()):
            self.hide()                                         # Windows la ha llevado a otra pantalla
            self.strayed.emit()

    def paintEvent(self, _e):
        p = QPainter(self)
        self.stage.paint(p, QRectF(self.rect()), self.font())
        p.end()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.stage.set_black(True)
        e.accept()

    def closeEvent(self, e):
        super().closeEvent(e)
        self.closed.emit()


class Preview(QWidget):
    def __init__(self, stage: Stage):
        super().__init__()
        self.stage = stage
        self.setMinimumSize(240, 135)
        self.setAccessibleName(tr("Lo que se está viendo en la pantalla del evento"))
        stage.repaint.connect(self.update)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return round(w * self.stage.size.height() / max(1, self.stage.size.width()))

    def sizeHint(self):
        return QSize(400, self.heightForWidth(400))

    def paintEvent(self, _e):
        p = QPainter(self)
        s = QSizeF(self.stage.size).scaled(QSizeF(self.size()), Qt.KeepAspectRatio)
        r = QRectF(QPointF(0, 0), s)
        r.moveCenter(QRectF(self.rect()).center())
        self.stage.paint(p, r, self.font())
        p.end()


OFF, ON, LOST = "off", "on", "lost"


class WallPage(VK.Page):
    """Los mandos. `bind(sesión, nombre)`, `sync()` con cada aviso del motor; `changed` = ha cambiado algo que otros enseñan."""

    changed = Signal()

    def __init__(self, cfg_dir: str):
        super().__init__(tr("Pantalla del evento"), tr("Lo que ven los invitados en la sala: solo fotos y tu marca."))
        self.cfg, self.s, self.opts = cfg_dir, None, dict(W.DEFAULTS)
        self.state, self.win, self.target = OFF, None, ""
        self.logo: dict | None = None
        self.stage = Stage(self)
        self.stage.repaint.connect(self._words)
        self._build()
        app = QGuiApplication.instance()
        app.screenRemoved.connect(self._screen_removed)         # llega antes de que Qt lleve la ventana a la principal
        app.screenAdded.connect(lambda _s: QTimer.singleShot(400, self, self._screens))
        self.timer = QTimer(self, interval=500, timeout=self._tick)
        self._fill()

    # ------------------------------------------------------------------ construcción
    def _head(self, card: VK.Card, text: str) -> None:
        lab = QLabel(text)
        lab.setObjectName("h1")
        lab.setWordWrap(True)
        card.add(lab)

    def _build(self) -> None:
        a, b, c = self.row("", "", "", stretches=(4, 3, 4))
        self._head(a, tr("Se está viendo"))
        self.preview = Preview(self.stage)
        a.add(self.preview)
        self.said = VK.note("", "muted")
        a.add(self.said)
        self.b_drop = VK.button(tr("Quitar esta foto"), "ghost", "eye_off", tr("Desaparece al momento de la sala. No la descarta ni la borra"))
        self.b_drop.setMinimumHeight(44)
        self.b_drop.clicked.connect(self.drop_current)
        a.add(self.b_drop)
        self.screens_box = QVBoxLayout()
        self.screens_box.setSpacing(6)
        a.add(self.screens_box)
        self.screens_group = QButtonGroup(self)
        self._listed: list | None = None
        self.no_screen = VK.note(tr("Conecta otra pantalla o un proyector. Si ya lo está y no sale aquí, pulsa Windows + P y elige "
                                    "«Ampliar»."), "muted")
        a.add(self.no_screen)
        h = QHBoxLayout()
        h.setSpacing(8)
        self.b_on = BigButton(tr("Encender"), "eye", color=T.OK, height=48)
        self.b_freeze = BigButton(tr("Congelar"), "pause", height=48, tip=tr("Deja fija la foto que se ve"))
        self.b_black = BigButton(tr("Negro"), "monitor", height=48, tip=tr("Pantalla en negro. También con Esc en la propia pantalla"))
        for x, fn in ((self.b_on, self.toggle), (self.b_freeze, self.toggle_freeze), (self.b_black, self.toggle_black)):
            x.setCheckable(True)
            x.clicked.connect(fn)
            h.addWidget(x)
        a.add(h)
        a.lay.addStretch(1)

        self._head(b, tr("¿Qué se ve?"))
        self.which = {}
        group = QButtonGroup(self)
        for k, title, text in (
                (W.KEPT, tr("Las que conservo"), tr("También las favoritas. Lo más seguro: nada sale sin tu visto bueno")),
                (W.FAV, tr("Solo las favoritas (★)"), ""),
                (W.ALL, tr("Todas al llegar"), tr("También sin haberlas mirado. No salen las descartadas, las apartadas ni las que se "
                                                  "propone descartar"))):
            o = self.which[k] = Option(title, text)
            group.addButton(o)
            o.clicked.connect(lambda _=False, k=k: self.set("which", k))
            b.add(o)
        self.hidden = VK.note("", "muted")
        b.add(self.hidden)
        self.b_back = VK.button(tr("Volver a ponerlas"), "ghost", "undo")
        self.b_back.setMinimumHeight(44)
        self.b_back.clicked.connect(self.show_all)
        b.add(self.b_back)
        b.lay.addStretch(1)

        self._head(c, tr("Cómo se ve"))
        c.setProperty(AVOID, True)                              # la mascota no tapa los interruptores
        self.chips: dict[tuple, QPushButton] = {}
        self._chips(c, tr("Transición"), "effect", ((W.FADE, tr("Fundido")), (W.CUT, tr("Corte")), (W.ZOOM, tr("Acercar despacio"))))
        self._chips(c, tr("Cada"), "every", tuple((n, tr("{n} s").format(n=n)) for n in W.CHOICES["every"]))
        self._chips(c, tr("Nuevas"), "ahead", ((True, tr("Saltan delante")), (False, tr("Esperan su turno"))))
        self.sw_logo, self.logo_text = self._switch(c, tr("Tu logo"), "logo")
        self.sw_qr, _t = self._switch(c, tr("QR de la galería"), "qr", tr("Solo con la galería de invitados abierta"))
        self.sw_title, _t = self._switch(c, tr("Nombre del evento al empezar"), "title")
        c.lay.addStretch(1)

    def _chips(self, card, name: str, key: str, items: tuple) -> None:
        card.add(VK.note(name, "muted"))
        h = QHBoxLayout()
        h.setSpacing(6)
        group = QButtonGroup(self)
        for v, text in items:
            b = QPushButton(text)
            b.setCheckable(True)
            b.setMinimumHeight(44)
            b.setAccessibleName(f"{name}: {text}")
            b.setStyleSheet(f"QPushButton {{ background: {T.SURFACE}; border: 1px solid {T.EDGE}; border-radius: 10px;"
                            f"color: {T.TEXT}; padding: 0 12px; }} QPushButton:focus {{ border-color: {LIVE}; }}"
                            f"QPushButton:checked {{ background: {LIVE}; border-color: {LIVE}; color: {T.WHITE}; }}")
            b.clicked.connect(lambda _=False, v=v: self.set(key, v))
            group.addButton(b)
            h.addWidget(b)
            self.chips[key, v] = b
        h.addStretch(1)
        card.add(h)

    def _switch(self, card, title: str, key: str, text: str = "") -> tuple[Switch, QLabel]:
        h = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        t = QLabel(title)
        t.setWordWrap(True)
        sub = VK.note(text, "muted")
        col.addWidget(t)
        col.addWidget(sub)
        sub.setVisible(bool(text))
        h.addLayout(col, 1)
        sw = Switch(False, title)
        if key:
            sw.toggled.connect(lambda on: self.set(key, on))
        h.addWidget(sw)
        card.add(h)
        return sw, sub

    # ------------------------------------------------------------------ sesión y ajustes
    def bind(self, session, name: str = "") -> None:
        self.turn_off()
        self.s = session
        self.stage.link, self.stage.qr = "", None
        self.opts = W.load(self.cfg, session) if session else dict(W.DEFAULTS)
        self.stage.bind(session, self.opts, name)
        self.timer.start() if session else self.timer.stop()
        self._read_logo()
        self._fill()

    def set_link(self, link: str, net: str = "") -> None:
        """El enlace para los invitados y, si es por la wifi, su código; «» = no hay o ya no vale, y el código sale de la sala en el acto."""
        if (link, net) != (self.stage.link, self.stage.net):
            self.stage.set_link(link, net)
            self._fill()

    def set_name(self, name: str) -> None:
        self.stage.name = name

    def set(self, key: str, value) -> None:
        if self.s is None or self.opts[key] == value:
            return
        self.opts[key] = value                                  # la misma lista que usa `Stage`
        if key == "which":
            self.stage.restart()
        elif key in ("every", "effect"):
            self.stage.due = self.stage.clock() + self.opts["every"]
            self.stage._animate()
        self._save()
        self._fill()
        self.stage.repaint.emit()

    def _save(self) -> None:
        try:
            W.save(self.cfg, self.s, self.opts)
        except OSError:                                         # vale ahora; se guardará con lo siguiente del evento
            pass

    def _read_logo(self) -> None:
        self.logo = brand_logo(self.cfg)
        self.stage.set_logo(self.logo["path"] if self.logo else "", bool(self.logo and self.logo["light"]))

    def _fill(self) -> None:
        for k, o in self.which.items():
            o.setChecked(k == self.opts["which"])
        for (key, v), b in self.chips.items():
            b.setChecked(self.opts[key] == v)
        for sw, key in ((self.sw_logo, "logo"), (self.sw_title, "title"), (self.sw_qr, "qr")):
            sw.blockSignals(True)
            sw.setChecked(bool(self.opts[key]) and (key != "logo" or self.logo is not None) and (key != "qr" or bool(self.stage.link)))
            sw.blockSignals(False)
            sw.update()
        self.sw_logo.setEnabled(self.logo is not None)
        self.sw_logo.setToolTip("" if self.logo is not None else tr("Tu marca activa no tiene un logotipo: se pone en Graphics › Marca"))
        self.sw_qr.setEnabled(bool(self.stage.link))
        self.sw_qr.setToolTip("" if self.stage.link else tr("Solo con la galería de invitados abierta"))
        self.logo_text.setText(tr("{n} · de tu marca").format(n=self.logo["name"]) if self.logo else
                               tr("Tu marca activa no tiene un logotipo. Se pone en Graphics › Marca"))
        self.logo_text.show()
        self._screens()
        self._words()

    # ------------------------------------------------------------------ quitar y volver a poner
    def role(self, key: str) -> str:
        """Para «En directo»: "" (apagada o esa foto no toca), "shown" (puede salir) o "hidden" (quitada a mano)."""
        if self.s is None or self.state == OFF:
            return ""
        return "hidden" if key in self.s.wall_hidden() else "shown" if key in self.stage.pl.items else ""

    def toggle_photo(self, key: str) -> None:
        if self.s is None:
            return
        self.s.wall_hide(key, key not in self.s.wall_hidden())
        self.sync()
        self.changed.emit()

    def drop_current(self) -> None:
        if self.stage.cur and self.stage.cur[0] not in self.s.wall_hidden():
            self.toggle_photo(self.stage.cur[0])

    def show_all(self) -> None:
        for k in self.s.wall_hidden():
            self.s.wall_hide(k, False)
        self.sync()
        self.changed.emit()

    def sync(self) -> None:
        if self.s is not None:
            self.stage.sync()
            self._words()

    def _tick(self) -> None:
        self.stage.tick()
        if self.state != OFF:
            self._screens()
        self._words()

    # ------------------------------------------------------------------ encender y las pantallas
    def _where(self) -> tuple[list[dict], dict | None]:
        """(pantallas donde puede salir, la elegida). Nunca aquella en la que está PhootFlow."""
        here = self.window().frameGeometry().center()
        free = [d for d in displays() if not d["geo"].contains(here)]
        want = self.target if self.state != OFF else self.opts["screen"]
        got = next((d for d in free if d["id"] == want), None) or next((d for d in free if _same_display(d["id"], want)), None)
        return free, got or (free[0] if free and self.state == OFF else None)

    def _screens(self) -> None:
        """Pone de acuerdo la lista, la ventana de la sala y lo que hay conectado."""
        free, got = self._where()
        if self.state == ON and got is None:
            self._lose()                                        # se ha ido, o PhootFlow está ahora encima de ella
        elif self.state == LOST and got is not None:
            self._show(got)
        elif self.state == ON and self.win and got["geo"] != self.win.geo:
            self._size(got)
            self.win.place(got["geo"])
        now = [(d["id"], d["name"]) for d in free]
        if now != self._listed:
            self._listed = now
            for b in self.screens_group.buttons():
                self.screens_group.removeButton(b)
            VK.clear_layout(self.screens_box)
            for d in free:
                o = Option(d["name"])
                o.setProperty("sid", d["id"])
                self.screens_group.addButton(o)
                o.clicked.connect(lambda _=False, i=d["id"]: self.set_screen(i))
                self.screens_box.addWidget(o)
        for o in self.screens_group.buttons():
            o.setChecked(bool(got) and o.property("sid") == got["id"])
        self.no_screen.setVisible(not free)
        self.b_on.setEnabled(self.s is not None and (bool(free) or self.state != OFF))
        self.b_on.setToolTip("" if self.b_on.isEnabled() else tr("Conecta antes otra pantalla o un proyector"))

    def set_screen(self, sid: str) -> None:
        if self.s is None:
            return
        self.opts["screen"] = sid
        self._save()
        if self.state != OFF:
            self.target = sid
            d = next((d for d in displays() if d["id"] == sid), None)
            if d:
                self._show(d)
        self._screens()

    def _size(self, d: dict) -> None:
        g = d["geo"].size() * d["dpr"]
        if g != self.stage.size:
            self.stage.size = g
            self.preview.updateGeometry()
            if self.stage.cur and self.stage.cur[0] in self.stage.pl.items:
                self.stage._load(self.stage.cur[0])             # a la medida de esta pantalla

    def _show(self, d: dict) -> None:
        self._size(d)
        self._drop_window()
        self.state, self.target = ON, d["id"]
        self.win = WallWindow(self.stage, d["geo"], d["screen"])
        self.win.strayed.connect(self._lose, Qt.QueuedConnection)
        self.win.closed.connect(self.turn_off, Qt.QueuedConnection)
        self.win.show()
        self.changed.emit()

    def _drop_window(self) -> None:
        w, self.win = self.win, None
        if w is not None:
            w.closed.disconnect(self.turn_off)
            w.hide()
            w.deleteLater()

    def _lose(self) -> None:
        """La pantalla ya no está: la ventana se va sin saltar a la de trabajo y el directo ni se entera."""
        if self.state == ON:
            self.state = LOST
            self._drop_window()
            self._words()
            self.changed.emit()

    def _screen_removed(self, screen) -> None:
        if self.win is not None and self.win.geo.contains(screen.geometry().center()):
            self.win.hide()
            self._lose()
        self._listed = None

    def turn_on(self) -> bool:
        if self.s is None or self.state != OFF:
            return False
        _free, got = self._where()
        if got is None:
            return False
        self.opts["screen"] = got["id"]
        self._save()
        self._read_logo()                                       # por si se acaba de poner en la marca
        self.stage.sync()
        self.stage.run(True)
        awake(True)
        self._show(got)
        self._fill()
        return True

    def turn_off(self) -> None:
        if self.state == OFF:
            return
        self.state, self.target = OFF, ""
        self._drop_window()
        self.stage.run(False)
        awake(False)
        self._screens()
        self._words()
        self.changed.emit()

    def toggle(self) -> None:
        self.turn_off() if self.state != OFF else self.turn_on()
        self._words()

    def toggle_freeze(self) -> None:
        self.stage.freeze(not self.stage.frozen)
        self._words()

    def toggle_black(self) -> None:
        self.stage.set_black(not self.stage.black)
        self._words()

    # ------------------------------------------------------------------ lo que se dice aquí (nunca en la sala)
    def summary(self) -> tuple[str, str]:
        """(texto, color) para la fila «Pantalla» de «En directo»."""
        if self.state == LOST:
            return tr("no sale"), T.DANGER
        if self.state == OFF:
            return tr("apagada"), T.MUTED
        return (tr("en negro"), T.CROSS_WARN) if self.stage.black else (tr("congelada"), T.CROSS_WARN) if self.stage.frozen else (
            tr("encendida"), T.OK)

    def _words(self) -> None:
        on, st, n = self.state != OFF, self.stage, len(self.stage.pl.items)
        many = tr("1 foto en la lista") if n == 1 else tr("{n} fotos en la lista").format(n=n)
        if self.state == LOST:
            text = tr("PhootFlow está en esa pantalla: muévelo a otra y las fotos vuelven a salir.") if any(
                _same_display(d["id"], self.target) for d in displays()) else tr(
                "La pantalla se ha desconectado. El directo sigue; al volver a conectarla, sale sola.")
        elif not on:
            text = tr("Apagada") + " · " + many
        elif st.black:
            text = tr("En negro") + " · " + many
        elif not n:
            text = tr("Aún no hay ninguna que enseñar: la sala está en negro") + (
                " " + tr("con tu logo.") if self.opts["logo"] and not st.logo.isNull() else ".")
        elif st.frozen:
            text = tr("Congelada en esta foto") + " · " + many
        elif n == 1:
            text = many
        else:
            text = tr("Siguiente en {n} s").format(n=st.left()) + " · " + many
        if text != self.said.text():
            self.said.setText(text)
            self.said.setStyleSheet(f"color: {T.DANGER};" if self.state == LOST else "")
        self.b_on.set_look(*((tr("Apagar"), "eye_off") if on else (tr("Encender"), "eye")))
        self.b_on.setChecked(on)
        for b, val, a, z in ((self.b_freeze, st.frozen, (tr("Congelar"), "pause"), (tr("Seguir"), "play")),
                             (self.b_black, st.black, (tr("Negro"), "monitor"), (tr("Quitar negro"), "monitor"))):
            b.set_look(*(z if val else a))
            b.setChecked(val)
            b.setEnabled(on)
        self.b_drop.setEnabled(bool(st.cur) and not st.black)
        gone = len(self.s.wall_hidden()) if self.s else 0
        self.hidden.setVisible(bool(gone))
        self.b_back.setVisible(bool(gone))
        self.b_back.setText(tr("Volver a ponerla") if gone == 1 else tr("Volver a ponerlas"))
        self.hidden.setText(tr("Has quitado 1 foto de la pantalla.") if gone == 1 else
                            tr("Has quitado {n} fotos de la pantalla.").format(n=gone))

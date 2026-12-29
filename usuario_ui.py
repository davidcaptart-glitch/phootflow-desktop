"""El botón del usuario arriba a la derecha y su menú (D-447/D-448, lámina Usuario). `install(shell, cfg_dir)` desde
`shell_wiring.place_header`. El botón mide 26 px y es el último de la fila de menús; en ventana estrecha se quita la
palabra «Espacio» para que el ancho mínimo no crezca. Todo lo que se lee del disco va en el hilo de `Watch`."""
from __future__ import annotations

import os
import threading
import time

from PySide6.QtCore import QEvent, QObject, QPoint, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (QAbstractButton, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QListWidget, QMenu, QMessageBox, QPushButton,
                               QToolButton, QVBoxLayout, QWidget)

import icons as I
import theme as T
import usuario as U

LOOK_EVERY = 5.0          # s: mirar solo las fechas de los archivos
READ_EVERY = 60.0         # s: volver a leerlo todo aunque nada haya cambiado
DOTS = {U.OK: T.OK, U.WARN: T.WARN, U.OFF: T.MUTED}
def qss(frame: bool) -> str:
    """Se lee al abrir el menú (el tema de ese momento). `frame` = con el marco nuevo, su letra y su tamaño."""
    big, mid, low = (16, 14, 13) if frame else (14, 12.5, 11.5)
    font = f"QLabel, QPushButton {{ {T.ui_css(T.UI_TEXT)} }}" if frame else ""
    return font + f"""
QLabel#usName {{ color: {T.TEXT_STRONG}; font-size: {big}px; font-weight: 600; background: transparent; }}
QLabel#usTitle {{ color: {T.TEXT_STRONG}; font-size: {mid}px; font-weight: 600; background: transparent; }}
QLabel#usSub {{ color: {T.MUTED}; font-size: {low}px; background: transparent; }}
QPushButton#usRow, QPushButton#usItem {{ border: 0; border-radius: 6px; background: transparent; text-align: left; }}
QPushButton#usItem {{ padding: 6px 10px; color: {T.TEXT}; font-size: {mid}px; }}
QPushButton#usRow:hover, QPushButton#usItem:hover, QPushButton#usRow:focus, QPushButton#usItem:focus
    {{ background: {T.SURFACE_3}; outline: 0; }}
QLabel#usLink {{ color: {T.TEXT_STRONG}; font-weight: 600; font-size: {low}px; background: transparent; }}
QFrame#usLine {{ background: {T.LINE}; border: 0; max-height: 1px; min-height: 1px; }}
QPushButton#usItemMain {{ border: 0; border-radius: 6px; text-align: left; padding: 6px 10px; font-size: {mid}px;
    font-weight: 600; color: {T.TEXT_STRONG}; background: {T.SURFACE_2}; }}
QPushButton#usItemMain:hover, QPushButton#usItemMain:focus {{ background: {T.SURFACE_3}; outline: 0; }}
"""


ENTER_QSS = f"""
QPushButton#userEnter {{ height: 24px; min-height: 24px; padding: 0 12px; border: 1px solid {T.ACCENT};
    border-radius: 6px; background: transparent; color: {T.TEXT_STRONG}; font-size: 12px; font-weight: 600; }}
QPushButton#userEnter:hover, QPushButton#userEnter:focus {{ background: {T.SURFACE_3}; outline: 0; }}
"""


_pics: dict = {}


def picture(cfg_dir: str) -> QPixmap | None:
    """Su foto o el logo de su estudio (D-537); None = sin imagen. Se vuelve a leer si cambia el archivo."""
    path = U.image_path(cfg_dir) if cfg_dir else ""
    if not path:
        return None
    try:
        key = (path, os.stat(path).st_mtime_ns)
    except OSError:
        return None
    if key not in _pics:
        _pics.clear()
        _pics[key] = QPixmap(path)
    return None if _pics[key].isNull() else _pics[key]


def paint_avatar(p: QPainter, r: QRectF, initial: str, pm: QPixmap | None = None) -> None:
    """Su foto o logo en un círculo; sin él, las iniciales sobre el degradado de la casa; sin nombre, una silueta."""
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    if pm is not None:
        z = round(r.width() * p.device().devicePixelRatioF())
        b = QBrush(pm.scaled(z, z, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        k = r.width() / z
        b.setTransform(QTransform().translate(r.x(), r.y()).scale(k, k))
        p.setPen(QPen(QColor(T.EDGE_HOVER), 1))
        p.setBrush(b)
        p.drawEllipse(r)
        return
    p.setPen(Qt.NoPen)
    if initial:
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor(T.ACCENT_FILL))
        g.setColorAt(1, QColor(T.VIOLET))
        p.setBrush(g)
        p.drawEllipse(r)
        f = QFont(p.font())
        f.setPixelSize(round(r.height() * (.48 if len(initial) < 2 else .4)))
        f.setWeight(QFont.Bold)
        p.setFont(f)
        p.setPen(QColor("#ffffff"))
        p.drawText(r, Qt.AlignCenter, initial)
        return
    p.setBrush(QColor(T.SURFACE_4))
    p.drawEllipse(r)
    s = round(r.height() * .58)
    I.icon("person", s, T.TEXT_SOFT).paint(p, r.adjusted(*(2 * [(r.width() - s) / 2] + 2 * [-(r.width() - s) / 2]))
                                           .toRect())


class Avatar(QWidget):
    def __init__(self, initial: str, size: int = 38, pm: QPixmap | None = None):
        super().__init__()
        self.initial, self.pm = initial, pm
        self.setFixedSize(size, size)

    def paintEvent(self, e):
        p = QPainter(self)
        paint_avatar(p, QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), self.initial, self.pm)
        p.end()


class UserButton(QToolButton):
    """La inicial, con un punto que dice cómo van las copias."""
    SIDE = 26

    def __init__(self):
        super().__init__()
        self.setObjectName("userButton")
        self.cfg = ""                      # de dónde sale su imagen
        self.setFixedSize(self.SIDE, self.SIDE)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.snap = U.Snapshot()
        self.set_snapshot(self.snap)

    def set_snapshot(self, s: U.Snapshot) -> None:
        self.snap = s
        state = next((r.title for r in s.rows if r.kind == "copies"), "") or next(
            (r.title for r in s.rows if r.kind == "cloud"), "")
        warn = next((r.title for r in s.rows if r.dot == U.WARN), "")
        text = " · ".join(x for x in (s.name or "Tu usuario", warn or state) if x)
        self.setToolTip(text)
        self.setAccessibleName("Tu usuario: " + text)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        z = self.height()
        box = QRectF((self.width() - z) / 2, 0, z, z).adjusted(1, 1, -1, -1)          # con aire a los lados, entre sus dos líneas
        paint_avatar(p, box, self.snap.initial, picture(self.cfg))
        if self.underMouse() or self.hasFocus():
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(T.TEXT_STRONG), 1.4))
            p.drawEllipse(box)
        p.setPen(QPen(QColor(T.CHROME), 2))
        p.setBrush(QColor(DOTS[self.snap.dot]))
        p.drawEllipse(QRectF(box.right() - 8, z - 10, 9, 9))
        p.end()


class Watch(QObject):
    """Un hilo que mira las fechas cada pocos segundos y vuelve a leer cuando algo cambia. La ventana solo recibe."""
    ready = Signal(object)

    def __init__(self, cfg_dir: str, read=None):
        super().__init__()
        self.cfg, self.read = cfg_dir, read or U.snapshot
        self.name, self.offline = "", False
        self.account = None                # la cuenta viva de la ventana: solo ella sabe si la sesión caducó
        self._wake, self._stop = threading.Event(), threading.Event()
        self.thread = threading.Thread(target=self._run, name="phootflow-usuario", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def ask(self, name: str | None = None, offline: bool | None = None) -> None:
        """Leer ya (al abrir el menú, al cambiar el nombre o la conexión)."""
        if name is not None:
            self.name = name
        if offline is not None:
            self.offline = offline
        self._wake.set()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def _run(self) -> None:
        seen, at = None, 0.0
        while not self._stop.is_set():
            forced = self._wake.is_set()
            self._wake.clear()
            try:
                sig = U.signature(self.cfg)
                if forced or sig != seen or time.monotonic() - at > READ_EVERY:
                    seen, at = sig, time.monotonic()
                    snap = self.read(self.cfg, self.name, self.offline, account=self.account)
                    if not self._stop.is_set():
                        self.ready.emit(snap)
            except RuntimeError:                       # la ventana ya se ha ido
                return
            except Exception:  # noqa: BLE001
                pass
            self._wake.wait(LOOK_EVERY)


def _label(text: str, name: str, wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName(name)
    lb.setWordWrap(wrap)
    lb.setTextFormat(Qt.PlainText)
    lb.setAttribute(Qt.WA_TransparentForMouseEvents)
    return lb


class _Dot(QWidget):
    def __init__(self, kind: str):
        super().__init__()
        self.c = QColor(DOTS[kind])
        self.setFixedSize(9, 18)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(self.c)
        p.drawEllipse(QRectF(0.5, 5, 8, 8))
        p.end()


class RowButton(QPushButton):
    """Una fila del menú: punto, título y frase; toda la fila se pulsa."""

    def __init__(self, r: U.Row):
        super().__init__()
        self.row = r
        self.setObjectName("usRow")
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(f"{r.title}. {r.sub}")
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 6, 10, 6)
        h.setSpacing(9)
        h.addWidget(_Dot(r.dot), 0, Qt.AlignTop)
        v = QVBoxLayout()
        v.setSpacing(1)
        self.title = _label(r.title, "usTitle", True)
        self.sub = _label(r.sub, "usSub", True)
        v.addWidget(self.title)
        v.addWidget(self.sub)
        h.addLayout(v, 1)
        if r.link:
            h.addWidget(_label(r.link, "usLink"), 0, Qt.AlignTop)

    def sizeHint(self) -> QSize:
        w = Menu.WIDTH - 14
        return QSize(w, self.layout().totalHeightForWidth(w) if self.layout().hasHeightForWidth()
                     else self.layout().sizeHint().height())

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()


class Menu(QFrame):
    WIDTH = 316

    def __init__(self, ctl: "Ctl"):
        super().__init__(ctl.shell, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.ctl = ctl
        self.setObjectName("usMenu")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedWidth(self.WIDTH)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(7, 12, 7, 7)
        self.v.setSpacing(1)
        self.items: dict[str, QAbstractButton] = {}

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(T.EDGE), 1))
        p.setBrush(QColor(T.SURFACE))
        box = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        if self.ctl.left:                                  # la forma de los paneles del marco nuevo
            import shell_buttons as B
            p.drawPath(B.frame_path(box, 14, 18))
        else:
            p.drawRoundedRect(box, 10, 10)
        p.end()

    def fill(self) -> None:
        s = self.ctl.snap
        self.setStyleSheet(qss(self.ctl.left))
        keep = next((k for k, b in self.items.items() if b.hasFocus()), "")
        while self.v.count():
            it = self.v.takeAt(0)
            if it.widget() is not None:
                it.widget().hide()
                it.widget().deleteLater()
        self.items = {}
        head = QWidget()
        h = QHBoxLayout(head)
        h.setContentsMargins(10, 0, 10, 8)
        h.setSpacing(11)
        h.addWidget(Avatar(s.initial, 60, picture(self.ctl.cfg)), 0, Qt.AlignTop)
        c = QVBoxLayout()
        c.setSpacing(0)
        c.addStretch(1)
        c.addWidget(_label(s.name or "Tu usuario", "usName", True))
        c.addWidget(_label(s.sub, "usSub", True))
        c.addStretch(1)
        h.addLayout(c, 1)
        self.v.addWidget(head)
        b = QPushButton("Cambiar foto o logo…")
        b.setObjectName("usItemMain")
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda: self.do("picture"))
        self.v.addWidget(b)
        self.v.addSpacing(4)
        self.items["picture"] = b
        for r in s.rows:
            b = RowButton(r)
            b.clicked.connect(lambda _=False, k=r.kind: self.do(k))
            self.v.addWidget(b)
            self.items[r.kind] = b
        line = QFrame()
        line.setObjectName("usLine")
        self.v.addWidget(line)
        for key, text in self.ctl.entries():
            b = QPushButton(text)
            b.setObjectName("usItemMain" if key == "enter" else "usItem")   # sin sesión, «Entrar» destaca
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.do(k))
            self.v.addWidget(b)
            self.items[key] = b
        self.adjustSize()
        if keep in self.items:
            self.items[keep].setFocus()

    def do(self, key: str) -> None:
        self.close()
        self.ctl.do(key)

    def keyPressEvent(self, e):
        step = {Qt.Key_Down: 1, Qt.Key_Up: -1}.get(e.key())
        if step and self.items:
            bs = list(self.items.values())
            i = next((i for i, b in enumerate(bs) if b.hasFocus()), -1 if step > 0 else 0)
            bs[(i + step) % len(bs)].setFocus(Qt.TabFocusReason)
            return
        super().keyPressEvent(e)

    def hideEvent(self, e):
        self.ctl.closed_at = time.monotonic()
        super().hideEvent(e)


class MissingDialog(QDialog):
    """«Ver ›»: qué archivos faltan por copiar y por qué."""

    def __init__(self, items, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Lo que falta por copiar")
        self.resize(560, 380)
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(10)
        t = QLabel("Ya no falta nada por copiar." if not items else "Estos archivos están en este equipo y todavía no "
                   "en tu copia. No se ha perdido nada.")
        t.setWordWrap(True)
        v.addWidget(t)
        self.list = QListWidget()
        self.list.setTextElideMode(Qt.ElideMiddle)
        for path, why in items:
            self.list.addItem(f"{os.path.basename(path)}  ·  {why}")
            self.list.item(self.list.count() - 1).setToolTip(path)
        self.list.setVisible(bool(items))
        v.addWidget(self.list, 1)
        h = QHBoxLayout()
        h.addStretch(1)
        ok = QPushButton("Cerrar")
        ok.setObjectName("primary")
        ok.clicked.connect(self.accept)
        h.addWidget(ok)
        v.addLayout(h)


class Ctl(QObject):
    """Lo que une el botón, el menú y el hilo. `do(clave)` = lo que hace cada entrada."""
    listed = Signal(object)

    def __init__(self, shell, cfg_dir: str, read=None):
        super().__init__(shell)
        self.shell, self.cfg = shell, cfg_dir
        self.snap = U.Snapshot()
        self.closed_at = 0.0
        self.offline = False
        self.left = False              # el círculo está arriba a la izquierda, entre la P y el nombre (`place_left`)
        self.lock = None               # la clave de este equipo (usuario_clave_ui); sin llave no se ve
        self.account = None            # las pantallas de la cuenta (usuario_cuenta_ui), solo con servidor
        self.button = UserButton()
        self.button.cfg = cfg_dir
        self.menu = Menu(self)
        self.button.clicked.connect(self.toggle)
        self.enter_btn = QPushButton("Entrar")         # con servidor de cuentas y sin sesión: entrar de un clic
        self.enter_btn.setObjectName("userEnter")
        self.enter_btn.setStyleSheet(ENTER_QSS)
        self.enter_btn.setCursor(Qt.PointingHandCursor)
        self.enter_btn.setToolTip("Entra con tu cuenta PhootFlow")
        self.enter_btn.clicked.connect(lambda: self.do("enter"))
        self.enter_btn.hide()
        shell.menus.layout().addWidget(self.enter_btn)
        shell.menus.layout().addWidget(self.button)
        shell.menus.installEventFilter(self)
        self.watch = Watch(cfg_dir, read)
        self.watch.name = self.name()
        self.watch.ready.connect(self.show_snapshot)
        self.listed.connect(self._show_missing)
        self.dialog = None
        self._net()

    def start(self) -> None:
        self.watch.start()

    def stop(self) -> None:
        self.watch.stop()

    def name(self) -> str:
        return str(self.shell.s.value("user_name", "") or "").strip()

    # ---- conexión: lo dice Windows, sin llamar a ningún sitio
    def _net(self) -> None:
        self.net = None
        try:
            from PySide6.QtNetwork import QNetworkInformation as N
            if N.loadBackendByFeatures(N.Feature.Reachability):
                self.net = N.instance()
                self.net.reachabilityChanged.connect(lambda r: self.set_offline(r == N.Reachability.Disconnected))
                self.offline = self.net.reachability() == N.Reachability.Disconnected
                self.watch.offline = self.offline
        except Exception:  # noqa: BLE001 - sin ese dato no se dice nada de la conexión
            pass

    def set_offline(self, off: bool) -> None:
        if off != self.offline:
            self.offline = off
            self.watch.ask(offline=off)

    # ---- pintar
    def show_snapshot(self, s: U.Snapshot) -> None:
        if s.account == U.REVOKED and not s.name:
            s.name = self.snap.name                 # la sesión caducó, pero sigue siendo la misma persona
        self.snap = s
        self.button.set_snapshot(s)
        self.fit()
        if self.lock is not None:
            if s.account in (U.SIGNED_OUT, U.REVOKED):
                self.lock.gone()                    # salió o se cerró desde la web: la clave se pedirá (D-464)
            elif s.name:
                self.lock.welcome()
        if self.menu.isVisible():
            self.menu.fill()
            self._place()

    def entries(self) -> list[tuple[str, str]]:
        out = self._entries()
        if self.lock is not None:
            at = next((i for i, (k, _t) in enumerate(out) if k == "settings"), len(out) - 1) + 1
            out[at:at] = self.lock.entries()
        return out

    def _entries(self) -> list[tuple[str, str]]:
        out = [] if self.snap.name else [("name", "Pon tu nombre…")]
        if self.snap.account != U.NO_SERVER and self.account is not None:
            acc = self.account.entries(self.snap)
            first = [e for e in acc if e[0] == "enter"]          # sin sesión, «Entrar» el primero
            return first + out + [e for e in acc if e[0] != "enter"]
        return out + [("licence_open", "Licencia y espacios…"), ("storage", "Almacenamiento y nube…"),
                      ("other_pc", "Ya uso PhootFlow en otro equipo…"), ("settings", "Ajustes")]

    def place_left(self, layout, at: int) -> None:
        """D-537: el marco nuevo lo pone entre la P y el nombre del trabajo; `place_back` lo devuelve a la fila de menús."""
        self.left = True
        layout.insertWidget(at, self.button)
        self.button.show()

    def place_back(self) -> None:
        if self.left:
            self.left = False
            self.button.setFixedSize(UserButton.SIDE, UserButton.SIDE)
            self.shell.menus.layout().addWidget(self.button)
            self.button.show()

    # ---- su foto o su logo
    def pick_picture(self) -> None:
        if picture(self.cfg) is not None:
            m = QMenu(self.shell)
            m.addAction("Elegir otra imagen…", self._choose_picture)
            m.addAction("Quitarla y ver mis iniciales" if self.snap.initial else "Quitarla", self._drop_picture)
            m.exec(self.button.mapToGlobal(QPoint(0, self.button.height() + 14)))
        else:
            self._choose_picture()

    def _choose_picture(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self.shell, "Tu foto o el logo de tu estudio", "",
                                              "Imágenes (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)")
        if path:
            self.use_picture(path)

    def use_picture(self, path: str) -> bool:
        try:
            U.set_image(self.cfg, path)
        except Exception:  # noqa: BLE001 - dañada, no es una imagen o no se puede escribir
            QMessageBox.warning(self.shell, "Tu foto", "No se ha podido usar esa imagen. Prueba con otra en JPG o PNG.")
            return False
        self._pictured()
        return True

    def _drop_picture(self) -> None:
        U.drop_image(self.cfg)
        self._pictured()

    def _pictured(self) -> None:
        self.button.update()
        self.open_menu()                                   # para que se vea en grande

    def toggle(self) -> None:
        if self.menu.isVisible() or time.monotonic() - self.closed_at < .25:   # el mismo clic que lo ha cerrado
            self.menu.close()
            return
        self.open_menu()

    def open_menu(self) -> None:
        self.watch.ask(name=self.name())
        self.menu.fill()
        self._place()
        self.menu.show()
        self.menu.setFocus()

    def _place(self) -> None:
        b = self.button
        left = self.left and b.window() is self.shell                        # arriba a la izquierda (marco nuevo): se abre hacia la derecha
        p = b.mapToGlobal(QPoint(0 if left else b.width() - self.menu.width(), b.height() + (14 if left else 5)))
        scr = b.screen().availableGeometry()
        self.menu.move(max(scr.left() + 4, min(p.x(), scr.right() - self.menu.width() - 4)),
                       max(scr.top(), min(p.y(), scr.bottom() - self.menu.height())))

    def eventFilter(self, o, e):
        if o is getattr(self.shell, "menus", None) and e.type() in (QEvent.Resize, QEvent.LayoutRequest):
            self.fit()
        return False

    def wants_enter(self) -> bool:
        """¿Se enseña «Entrar»? Con servidor de cuentas y sin sesión (o caducada)."""
        return self.account is not None and self.snap.account in (U.SIGNED_OUT, U.REVOKED)

    def fit(self) -> None:
        """En ventana estrecha primero se quita la palabra «Espacio» (su botón se queda) y después «Entrar» (sigue el
        primero en el menú del círculo): el ancho mínimo de la ventana no crece."""
        strip = getattr(self.shell, "menus", None)
        if strip is None:
            return
        lb, eb = getattr(self.shell, "ws_label", None), self.enter_btn
        parts = [(eb, strip.layout().spacing(), self.wants_enter())]
        if lb is not None and hasattr(strip, "extra"):
            parts.append((lb, strip.extra.spacing(), True))
        bare = strip.layout().minimumSize().width() - sum(
            w.sizeHint().width() + sp for w, sp, _ in parts if not w.isHidden())
        room = strip.width() - 24 - bare
        for w, sp, wanted in parts:                          # por orden: «Entrar» antes que «Espacio»
            show = wanted and room >= w.sizeHint().width() + sp
            if show:
                room -= w.sizeHint().width() + sp
            if show == w.isHidden():
                w.setVisible(show)

    # ---- hacer
    def do(self, key: str) -> None:
        import settings_link as SL
        if key == "lock" and self.lock is not None:
            return self.lock.lock()
        if self.account is not None and self.account.do(key):
            return
        if key == "picture":
            self.pick_picture()
        elif key == "copies":
            if next((r.link for r in self.snap.rows if r.kind == "copies"), ""):
                self.see_missing()
            else:
                SL.open_settings("storage")
        elif key in ("licence", "licence_open"):
            if self.snap.account == U.NO_SERVER:
                import license as LIC
                LIC.show_status(self.shell)
                self.watch.ask()
            else:
                SL.open_settings("account")
        elif key in ("cloud", "storage"):
            SL.open_settings("storage")
        elif key == "other_pc":
            SL.open_settings("storage", "other_pc")
        elif key == "settings":
            SL.open_settings()
        elif key == "name":
            SL.open_settings("general", "user_name")

    def see_missing(self) -> None:
        def go():
            try:
                items = U.missing(self.cfg)
            except Exception:  # noqa: BLE001
                items = []
            try:
                self.listed.emit(items)
            except RuntimeError:
                pass
        threading.Thread(target=go, daemon=True, name="phootflow-faltan").start()

    def _show_missing(self, items) -> None:
        self.dialog = MissingDialog(items, self.shell)
        self.dialog.open()


def install(shell, cfg_dir: str, read=None) -> Ctl:
    shell.user = ctl = Ctl(shell, cfg_dir, read)
    try:
        import usuario_cuenta_ui
        usuario_cuenta_ui.install(ctl)         # con servidor de cuentas: entrar, salir, sesión caducada
        import usuario_clave_ui
        usuario_clave_ui.install(ctl)          # apagado hasta que cifre (storage.vault.ENABLED)
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
    QTimer.singleShot(0, ctl.start)
    from PySide6.QtWidgets import QApplication
    if QApplication.instance() is not None:
        QApplication.instance().aboutToQuit.connect(ctl.stop)
    try:
        from actions import bind as AB, registry as R
        AB.bind(R.SHELL, {"shell.user.menu": ctl.open_menu})
    except Exception:  # noqa: BLE001
        pass
    return ctl

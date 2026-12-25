"""Las pantallas de la cuenta que salen del usuario de arriba a la derecha (D-448, lámina Usuario), solo con servidor de
cuentas configurado: la de entrar al abrir (`EntryDialog`, en lugar de pedir la clave a secas), entrar desde el menú,
sesión caducada, sin conexión y salir con copias pendientes. La contraseña nunca se escribe aquí: siempre el navegador.

`Screens(ctl)` se engancha a `usuario_ui.Ctl`: `entries(snap)` = lo que añade al menú y `do(clave)` = lo que hace."""
from __future__ import annotations

import threading
import time
import webbrowser

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

import cuenta_phootflow as CP
import cuenta_ui as CU
import theme as T
import usuario as U

CHECK_MS = 5 * 60 * 1000      # ¿sigue viva la sesión?
QSS = CU.QSS + f"""
QFrame#usCard {{ background: {T.SURFACE}; border: 1px solid {T.EDGE}; border-radius: 10px; }}
QFrame#usCard[warn="true"] {{ border: 1px solid {T.WARN}; }}
QLabel#usHead {{ color: {T.TEXT_STRONG}; font-size: 14px; font-weight: 600; background: transparent; }}
QLabel#usHead[warn="true"] {{ color: {T.WARN}; }}
QLabel#usBody {{ color: {T.TEXT_SOFT}; font-size: 12.5px; background: transparent; }}
QLabel#usBig {{ color: {T.TEXT_STRONG}; font-size: 21px; font-weight: 600; background: transparent; }}
QPushButton#usChoice, QPushButton#usChoiceMain {{ text-align: left; border-radius: 8px; border: 1px solid {T.EDGE};
    background: {T.SURFACE}; }}
QPushButton#usChoice:hover, QPushButton#usChoice:focus {{ border: 1px solid {T.ACCENT}; }}
QPushButton#usChoiceMain {{ border: 0; background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {T.ACCENT},
    stop:1 {T.VIOLET}); }}
QPushButton#usChoiceMain:focus {{ border: 2px solid {T.TEXT_STRONG}; }}
QLabel#usChoiceT {{ color: {T.TEXT_STRONG}; font-size: 13.5px; font-weight: 600; background: transparent; }}
QLabel#usChoiceS {{ color: {T.TEXT_SOFT}; font-size: 12px; background: transparent; }}
"""


def _label(text: str, name: str, warn: bool = False) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName(name)
    lb.setProperty("warn", warn)
    lb.setWordWrap(True)
    return lb


def _primary(text: str) -> QPushButton:
    return CU._button(text, "cuMain")


class _Bridge(QObject):
    """De un hilo a la ventana: done(tarea, resultado, error)."""
    done = Signal(str, object, object)

    def run(self, task: str, fn) -> None:
        def go():
            try:
                r, e = fn(), None
            except Exception as ex:  # noqa: BLE001 - se enseña el texto, nunca la traza
                r, e = None, ex
            try:
                self.done.emit(task, r, e)
            except RuntimeError:                  # la ventana ya se ha cerrado
                pass
        threading.Thread(target=go, daemon=True, name="usuario-" + task).start()


# ------------------------------------------------------------------ entrar al abrir
class Choice(QPushButton):
    def __init__(self, title: str, sub: str, main: bool = False):
        super().__init__()
        self.setObjectName("usChoiceMain" if main else "usChoice")
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(f"{title}. {sub}")
        self.setFixedHeight(60)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 9, 18, 9)
        v.setSpacing(1)
        for t, n in ((title, "usChoiceT"), (sub, "usChoiceS")):
            lb = QLabel(t)
            lb.setObjectName(n)
            lb.setAttribute(Qt.WA_TransparentForMouseEvents)
            v.addWidget(lb)


class EntryDialog(QDialog):
    """«Entra en PhootFlow»: Entrar, Crear cuenta, «Ya uso PhootFlow en otro equipo» o la clave de licencia. Se acepta
    solo cuando este equipo puede trabajar (`license.evaluate().ok`)."""

    def __init__(self, st=None, parent=None, *, account=None, settings=None, open_url=None, ask_key=None):
        super().__init__(parent)
        import license as LIC
        self.LIC = LIC
        self.settings = settings
        self.open_url = open_url or webbrowser.open
        self.ask_key = ask_key or self._ask_key
        self.acc = account or LIC._account()
        inner = self.acc.browser if account is not None else None
        self.bridge = _Bridge()
        self.bridge.done.connect(self._done)

        def browser(url):                          # en el hilo de sign_in: la dirección llega por señal
            self.bridge.done.emit("url", url, None)
            (inner or webbrowser.open)(url)
        self.acc.browser = browser
        self.cancel: threading.Event | None = None
        self.url, self.deadline = "", 0.0
        self.setWindowTitle("PhootFlow")
        self.setStyleSheet(QSS)
        self.setFixedWidth(500)
        root = QVBoxLayout(self)
        root.setContentsMargins(38, 30, 38, 26)
        self.stack = QStackedWidget()
        root.addWidget(self.stack)
        self.stack.addWidget(self._choices(st))
        self.stack.addWidget(self._waiting())
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)

    def _choices(self, st) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        import engine as E
        pm = QPixmap(E.asset("mark.png"))
        if not pm.isNull():
            lb = QLabel()
            lb.setPixmap(pm.scaledToHeight(40, Qt.SmoothTransformation))
            v.addWidget(lb)
        v.addWidget(_label("Entra en PhootFlow", "usBig"))
        v.addWidget(_label("Tu licencia, tu nube y tu trabajo, contigo.", "usBody"))
        self.msg = _label("", "usHead", True)
        self.msg.hide()
        v.addWidget(self.msg)
        self.b_enter = Choice("Entrar", "Ya tengo cuenta", True)
        self.b_enter.clicked.connect(lambda: self.enter(False))
        self.b_new = Choice("Crear cuenta", "La primera vez en un PC, 30 días con todo abierto")
        self.b_new.clicked.connect(self.create)
        self.b_other = Choice("Ya uso PhootFlow en otro equipo", "Entra y trae aquí tu trabajo")
        self.b_other.clicked.connect(lambda: self.enter(True))
        self.new_url = CU.web_url(self.acc.cfg_dir, "/registro")
        for b in (self.b_enter, self.b_new, self.b_other):
            v.addWidget(b)
        self.b_new.setVisible(bool(self.new_url))
        v.addWidget(_label("Se abre tu navegador. PhootFlow nunca te pide la contraseña.", "usBody"))
        self.b_key = CU._button("Tengo una clave de licencia", "cuLink")
        self.b_key.clicked.connect(self._key)
        v.addWidget(self.b_key, 0, Qt.AlignLeft)
        v.addStretch(1)
        if st is not None and st.codigo != "sin_licencia" and st.mensaje:
            self.say(st.mensaje)
        return w

    def _waiting(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        v.addStretch(1)
        v.addWidget(_label("Sigue en tu navegador", "usBig"))
        v.addWidget(_label("Entra allí y pulsa «Permitir». Al terminar, PhootFlow sigue solo.", "usBody"))
        self.left = _label("", "cuFaint")
        v.addWidget(self.left)
        h = QHBoxLayout()
        h.setSpacing(10)
        self.b_reopen = CU._button("Volver a abrir el navegador")
        self.b_reopen.clicked.connect(lambda: self.url and self.open_url(self.url))
        self.b_copy = CU._button("Copiar el enlace", "cuLink")
        self.b_copy.clicked.connect(self._copy)
        self.b_cancel = CU._button("Cancelar")
        self.b_cancel.clicked.connect(self.stop_waiting)
        h.addWidget(self.b_reopen)
        h.addWidget(self.b_copy)
        h.addStretch(1)
        h.addWidget(self.b_cancel)
        v.addLayout(h)
        v.addStretch(2)
        return w

    def say(self, text: str) -> None:
        self.msg.setText(text)
        self.msg.setVisible(bool(text))

    def _copy(self) -> None:
        if self.url:
            QGuiApplication.clipboard().setText(self.url)
            self.b_copy.setText("Enlace copiado")

    def _tick(self) -> None:
        s = max(0, int(self.deadline - time.monotonic()))
        self.left.setText(f"Esperando {s // 60}:{s % 60:02d} más")

    def create(self) -> None:
        self.open_url(self.new_url)
        self.say("Crea la cuenta en tu navegador. Cuando la tengas, pulsa «Entrar».")

    def enter(self, other: bool) -> None:
        if self.cancel is not None:
            return
        self.other = other
        self.say("")
        self.cancel = threading.Event()
        self.deadline = time.monotonic() + CP.SIGN_IN_TIMEOUT
        self._tick()
        self.timer.start(1000)
        self.stack.setCurrentIndex(1)
        c = self.cancel
        self.bridge.run("enter", lambda: self.LIC.activate_account(cancel=c, account=self.acc))

    def stop_waiting(self) -> None:
        if self.cancel is not None:
            self.cancel.set()

    def _done(self, task: str, r, error) -> None:
        if task == "url":
            self.url = r
            return
        cancelled = self.cancel is not None and self.cancel.is_set()
        self.cancel = None
        self.timer.stop()
        self.stack.setCurrentIndex(0)
        if cancelled:
            return self.say("")
        if error is not None:
            return self.say(str(error) if isinstance(error, self.LIC.ErrorLicencia)
                            else "No se ha podido entrar. Inténtalo otra vez.")
        if not r.ok:
            return self.say(r.mensaje)
        if self.settings is not None:
            self.settings.setValue("entrada/other_pc", bool(self.other))
        self.accept()

    def _ask_key(self) -> bool:
        A, _ = self.LIC._dialog_classes()
        d = A(self.LIC.Estado(False, "sin_licencia", "Escribe tu clave de activación para empezar."), self)
        d.hide_account()                          # ya se ha ofrecido aquí: una sola pantalla de entrar
        return d.exec() == QDialog.Accepted

    def _key(self) -> None:
        if self.ask_key() and self.LIC.evaluate().ok:
            self.accept()

    def reject(self) -> None:
        self.stop_waiting()
        super().reject()


# ------------------------------------------------------------------ tarjetas junto al botón
class Card(QFrame):
    """Un aviso debajo del botón del usuario, dentro de la ventana: no quita el foco ni corta lo que se hace."""

    def __init__(self, shell, button, title: str, body: str, buttons, warn: bool = False):
        super().__init__(shell)
        self.button = button
        self.setObjectName("usCard")
        self.setProperty("warn", warn)
        self.setAttribute(Qt.WA_StyledBackground)
        self.setStyleSheet(QSS)
        self.setFixedWidth(330)
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 14, 18, 14)
        v.setSpacing(8)
        v.addWidget(_label(title, "usHead", warn))
        v.addWidget(_label(body, "usBody"))
        h = QHBoxLayout()
        h.setSpacing(8)
        self.buttons = {}
        for text, fn, main in buttons:
            b = _primary(text) if main else CU._button(text)
            b.clicked.connect(lambda _=False, f=fn: (self.dismiss(), f and f()))
            h.addWidget(b)
            self.buttons[text] = b
        h.addStretch(1)
        v.addLayout(h)
        shell.installEventFilter(self)
        self.place()
        self.show()
        self.raise_()

    def place(self) -> None:
        self.resize(self.width(), self.layout().totalHeightForWidth(self.width()))
        p = self.button.mapTo(self.parentWidget(), QPoint(self.button.width() - self.width(),
                                                          self.button.height() + 6))
        self.move(max(4, p.x()), p.y())

    def dismiss(self) -> None:
        self.hide()
        self.deleteLater()

    def eventFilter(self, o, e):
        if e.type() == QEvent.Resize:
            QTimer.singleShot(0, self, self.place)
        return False


class LeaveDialog(QDialog):
    """«Faltan 12 archivos por subir»: subir y salir, salir ya o quedarse. No se borra nada en ningún caso."""

    def __init__(self, ctl, pending: int, size: int = 0, parent=None):
        super().__init__(parent)
        self.ctl, self.total = ctl, pending
        self.uploading = False
        self.setWindowTitle("Salir de tu cuenta")
        self.setStyleSheet(QSS)
        self.setFixedWidth(460)
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 20, 24, 18)
        v.setSpacing(10)
        self.head = _label(f"{'Falta' if pending == 1 else 'Faltan'} {U.files(pending)} por subir", "usHead", True)
        v.addWidget(self.head)
        mb = f"Son {max(1, round(size / 1e6))} MB. " if size else ""
        self.body = _label(mb + "Si sales ahora se quedan en este equipo y se suben más adelante. No se borra nada.",
                           "usBody")
        v.addWidget(self.body)
        self.bar = QProgressBar()
        self.bar.setRange(0, max(1, pending))
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.hide()
        v.addWidget(self.bar)
        h = QHBoxLayout()
        h.setSpacing(10)
        self.b_up = _primary("Subir y salir")
        self.b_up.clicked.connect(self.upload)
        self.b_now = CU._button("Salir ya")
        self.b_now.clicked.connect(self.accept)
        self.b_no = CU._button("Cancelar", "cuLink")
        self.b_no.clicked.connect(self.reject)
        for b in (self.b_up, self.b_now, self.b_no):
            h.addWidget(b)
        h.addStretch(1)
        v.addLayout(h)
        if ctl.offline:
            self.b_up.setEnabled(False)
            self.body.setText("No hay conexión, así que ahora no se pueden subir. Se quedan en este equipo y se suben "
                              "más adelante. No se borra nada.")
        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: ctl.watch.ask())
        ctl.watch.ready.connect(self._news)

    def upload(self) -> None:
        self.uploading = True
        self.b_up.setEnabled(False)
        self.b_up.setText("Subiendo…")
        self.bar.show()

        def go(cfg=self.ctl.cfg):
            from storage import hooks as SH
            SH.start(cfg)
        threading.Thread(target=go, daemon=True, name="usuario-subir").start()
        self.timer.start(1500)

    def _news(self, s: U.Snapshot) -> None:
        if not self.uploading:
            return
        self.bar.setValue(max(0, self.total - s.pending))
        bad = next((r for r in s.rows if r.kind == "copies" and r.title.startswith("No se ha")), None)
        if s.pending:
            self.head.setText(f"{'Falta' if s.pending == 1 else 'Faltan'} {U.files(s.pending)} por subir")
        elif bad is not None:
            self._stop()
            self.head.setText(bad.title)
            self.body.setText("Siguen en este equipo. Puedes salir igual o ver cuáles son en tu menú.")
        else:
            self.accept()

    def _stop(self) -> None:
        self.uploading = False
        self.timer.stop()
        self.b_up.hide()

    def done(self, r: int) -> None:
        self.uploading = False
        self.timer.stop()
        try:
            self.ctl.watch.ready.disconnect(self._news)
        except (RuntimeError, TypeError):
            pass
        super().done(r)


# ------------------------------------------------------------------ lo que se engancha al menú
class Screens(QObject):
    def __init__(self, ctl, *, account: CP.Account | None = None, open_url=None):
        super().__init__(ctl)
        self.ctl, self.shell = ctl, ctl.shell
        self.acc = account or CU.shared(ctl.cfg)
        self.open_url = open_url or webbrowser.open
        self.inner = self.acc.browser if account is not None else None
        self.bridge = _Bridge()
        self.bridge.done.connect(self._done)
        self.acc.listeners.append(lambda ev: self.bridge.done.emit("event", ev, None))
        ctl.watch.account = self.acc
        self.busy = False
        self.wait: CU.WaitDialog | None = None
        self.leave: LeaveDialog | None = None
        self.card: Card | None = None
        self.told = ""                             # qué aviso se ha enseñado ya (una vez cada uno)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check)
        self.timer.start(CHECK_MS)
        ctl.watch.ready.connect(self.news)
        QTimer.singleShot(8000, self, self.check)

    # ---- el menú
    def entries(self, s: U.Snapshot) -> list[tuple[str, str]]:
        if s.account == U.SIGNED_IN:
            out = [("my_account", "Mi cuenta ↗")] if CU.web_url(self.ctl.cfg) else []
            return out + [("settings", "Ajustes…"), ("leave", "Salir")]
        out = [("enter", "Volver a entrar" if s.account == U.REVOKED else "Entrar")]
        if s.account == U.SIGNED_OUT and CU.web_url(self.ctl.cfg):
            out.append(("create", "Crear cuenta ↗"))
        return out + [("other_pc", "Ya uso PhootFlow en otro equipo…"), ("settings", "Ajustes…")]

    def do(self, key: str) -> bool:
        fn = {"enter": self.enter, "leave": self.ask_leave,
              "create": lambda: self.open_url(CU.web_url(self.ctl.cfg, "/registro")),
              "my_account": lambda: self.open_url(CU.web_url(self.ctl.cfg))}.get(key)
        if fn is None:
            return False
        fn()
        return True

    # ---- entrar
    def _browser(self, url: str) -> None:
        self.bridge.done.emit("url", url, None)
        (self.inner or webbrowser.open)(url)

    def enter(self) -> None:
        if self.busy:
            return
        self.busy = True
        self.wait = CU.WaitDialog(self.shell, CP.SIGN_IN_TIMEOUT)
        c = self.wait.cancel
        self.acc.browser = self._browser
        self.bridge.run("enter", lambda: self.acc.sign_in(cancel=c))
        self.wait.open()

    # ---- salir
    def ask_leave(self) -> None:
        if self.busy:
            return
        self.busy = True
        self.bridge.run("pending", lambda: U.pending_uploads(self.ctl.cfg))   # lo de ahora, no lo del último repaso

    def _leave(self, n: int, size: int) -> None:
        if n:
            self.leave = LeaveDialog(self.ctl, n, size, self.shell)
            self.leave.finished.connect(lambda r: r == QDialog.Accepted and self.sign_out())
            self.leave.open()
        else:
            self.sign_out()

    def sign_out(self) -> None:
        self.busy = True
        self.bridge.run("sign_out", self.acc.sign_out)

    # ---- la sesión y la conexión
    def check(self) -> None:
        if not self.busy and not self.ctl.offline:
            def go():
                if self.acc.status() == CP.SIGNED_IN:
                    self.acc.fetch_person()
            self.bridge.run("check", go)

    def news(self, s: U.Snapshot) -> None:
        state = "revoked" if s.account == U.REVOKED else "offline" if self.ctl.offline else ""
        if state == self.told:
            return
        if self.card is not None:
            try:
                self.card.dismiss()
            except RuntimeError:                    # ya se cerró al pulsar
                pass
            self.card = None
        self.told = state
        b = self.ctl.button
        if state == "revoked":
            self.card = Card(self.shell, b, "Tu sesión ha caducado", "Entra otra vez con tu cuenta. Tu licencia y tus "
                             "archivos no cambian, y puedes seguir trabajando.",
                             [("Volver a entrar", self.enter, True), ("Ahora no", None, False)], True)
        elif state == "offline":
            self.card = Card(self.shell, b, "Sin conexión", "Sigues con tu última sesión. Lo que hagas se guarda aquí y "
                             "se copia al volver internet.", [("Entendido", None, False)])

    def _done(self, task: str, r, error) -> None:
        if task == "url":
            if self.wait is not None:
                self.wait.url = r
            return
        if task in ("check", "event"):             # también lo hecho en Ajustes o en la entrada
            self.ctl.watch.ask()
            return
        self.busy = False
        if task == "pending":
            return self._leave(*(r or (self.ctl.snap.pending, 0)))
        if task == "enter" and self.wait is not None:
            d, self.wait = self.wait, None
            d.timer.stop()
            d.done(QDialog.Accepted if error is None else QDialog.Rejected)
        text = "" if isinstance(error, CP.Cancelled) else CU.AccountBox._text(task, r, error)
        if text:
            self._info("Tu cuenta", text)
        self.ctl.watch.ask()

    def _info(self, title: str, text: str) -> None:        # se sustituye en las pruebas
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.information(self.shell, title, text)


def install(ctl, **kw) -> Screens | None:
    """Solo con servidor de cuentas en `cuenta.json`; sin él, None y el menú se queda como está."""
    try:
        if not CP.Account(ctl.cfg).enabled():
            return None
    except Exception:  # noqa: BLE001
        return None
    ctl.account = Screens(ctl, **kw)
    return ctl.account

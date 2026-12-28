"""Entrar con correo y contraseña dentro de PhootFlow (D-466): una sola ventana para todos los sitios — «Entra en
PhootFlow», la primera vez, «Volver a entrar», «Otra persona…», cambiar de usuario y la clave olvidada. El navegador
solo para crear la cuenta o recuperar la contraseña, y si la cuenta tiene un segundo factor.

La contraseña: campo oculto, va solo en la petición de `Account.sign_in_password` (https a nuestro servidor), nunca se
guarda ni sale en un mensaje, y se borra del campo al enviar. Un único aviso para correo o contraseña mal.

- `LoginForm(account)`: la pieza (señal `signed(persona)`), para meterla en otra ventana.
- `ask(parent, account, …)` → la persona o None: la ventana sola.
- `staged(account, carpeta)`: la cuenta de paso para entrar con otra persona sin tocar la sesión de ahora, con la misma
  clave pública e identificador que la de verdad (sin ellos, el servidor real responde 401)."""
from __future__ import annotations

import threading
import webbrowser

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

import cuenta_phootflow as CP
import cuenta_ui as CU
import theme as T
import usuario_cuenta_ui as UC

QSS = UC.QSS + f"""
QLineEdit#ceField {{ background: {T.SURFACE_2}; color: {T.TEXT_STRONG}; border: 1px solid {T.EDGE}; border-radius: 8px;
    padding: 9px 13px; font-size: 14px; }}
QLineEdit#ceField:focus {{ border: 1px solid {T.ACCENT}; }}
QLineEdit#ceField[warn="true"] {{ border: 1px solid {T.WARN}; }}
"""
MESSAGES = {
    CP.WrongCredentials: "El correo o la contraseña no son correctos.",
    CP.NotConfirmed: "Confirma tu correo para entrar: te enviamos un enlace al crear la cuenta.",
    CP.TooMany: "Demasiados intentos. Espera unos minutos o entra con el navegador.",
    CP.SecondFactor: "Tu cuenta tiene un segundo paso de seguridad. Entra con el navegador.",
    CP.Offline: "Sin conexión con tu cuenta. Para entrar hace falta internet.",
}


def staged(account, folder: str, browser=None):
    """Una cuenta en una carpeta de paso que habla con el mismo servidor y igual que `account`."""
    a = CP.Account(folder, account.server, browser=browser or account.browser, opener=account.opener,
                   client_id=account.client_id)
    a.anon = account.anon
    a.tells = False
    return a


def message(e: BaseException) -> str:
    """El aviso para la persona; nunca el texto de una excepción que no sea nuestra."""
    for kind, text in MESSAGES.items():
        if isinstance(e, kind):
            return text
    if isinstance(e, CP.AccountError):
        return str(e).rstrip(".") + "."
    return "No se ha podido entrar. Inténtalo otra vez."


def _field(name: str, hidden: bool = False) -> QLineEdit:
    e = QLineEdit()
    e.setObjectName("ceField")
    e.setAccessibleName(name)
    if hidden:
        e.setEchoMode(QLineEdit.Password)
        e.setInputMethodHints(Qt.ImhHiddenText | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase)
    return e


class LoginForm(QWidget):
    """Correo, contraseña y «Entrar». `signed(persona)` al entrar; `busy` mientras se comprueba."""
    signed = Signal(object)

    def __init__(self, account, *, title: str = "Entra en PhootFlow", sub: str = "", email: str = "",
                 open_url=None, parent=None):
        super().__init__(parent)
        self.acc = account
        self.open_url = open_url or webbrowser.open
        self.busy = False
        self.cancel: threading.Event | None = None
        self.bridge = UC._Bridge()
        self.bridge.done.connect(self._done)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        if title:
            v.addWidget(UC._label(title, "usBig"))
        if sub:
            v.addWidget(UC._label(sub, "usBody"))
        v.addWidget(UC._label("Correo", "usBody"))
        self.f_email = _field("Correo")
        self.f_email.setText(email)
        v.addWidget(self.f_email)
        v.addWidget(UC._label("Contraseña", "usBody"))
        self.f_pass = _field("Contraseña", True)
        v.addWidget(self.f_pass)
        self.msg = UC._label("", "usHead", True)
        self.msg.hide()
        v.addWidget(self.msg)
        self.b_enter = UC._primary("Entrar")
        self.b_enter.setDefault(True)
        self.b_enter.clicked.connect(self.enter)
        self.f_email.returnPressed.connect(lambda: self.f_pass.setFocus())
        self.f_pass.returnPressed.connect(self.enter)
        self.b_web = CU._button("Entrar con el navegador")
        self.b_web.clicked.connect(self.enter_in_browser)
        self.b_web.hide()
        h = QHBoxLayout()
        h.setSpacing(10)
        h.addWidget(self.b_enter)
        h.addWidget(self.b_web)
        h.addStretch(1)
        v.addLayout(h)
        self.b_forgot = CU._button("He olvidado mi contraseña", "cuLink")
        self.b_forgot.clicked.connect(lambda: self._web("/recuperar"))
        self.b_new = CU._button("Crear cuenta", "cuLink")
        self.b_new.clicked.connect(lambda: self._web("/registro"))
        h = QHBoxLayout()
        h.setSpacing(14)
        h.addWidget(self.b_forgot)
        h.addWidget(self.b_new)
        h.addStretch(1)
        v.addLayout(h)
        has_web = bool(CU.web_url(account.cfg_dir))
        self.b_forgot.setVisible(has_web)
        self.b_new.setVisible(has_web)
        v.addWidget(UC._label("Tu contraseña va solo a tu cuenta PhootFlow y no se guarda en este equipo.", "cuFaint"))
        (self.f_pass if email else self.f_email).setFocus()
        import cuenta_codigo_ui                       # aquí: solo hace falta al entrar
        cuenta_codigo_ui.attach(self)                 # con móvil puesto, pide el código en este mismo sitio (D-491)

    def _web(self, path: str) -> None:
        url = CU.web_url(self.acc.cfg_dir, path)
        if url:
            self.open_url(url)

    def say(self, text: str, field: QLineEdit | None = None) -> None:
        self.msg.setText(text)
        self.msg.setVisible(bool(text))
        for f in (self.f_email, self.f_pass):
            warn = f is field and bool(text)
            if f.property("warn") != warn:
                f.setProperty("warn", warn)
                f.style().polish(f)

    def _set_busy(self, on: bool) -> None:
        self.busy = on
        for w in (self.b_enter, self.b_web, self.f_email, self.f_pass):
            w.setEnabled(not on)
        self.b_enter.setText("Comprobando…" if on else "Entrar")

    def enter(self) -> None:
        if self.busy:
            return
        email, pw = self.f_email.text().strip(), self.f_pass.text()
        if "@" not in email:
            return self.say("Escribe el correo de tu cuenta.", self.f_email)
        if not pw:
            return self.say("Escribe tu contraseña.", self.f_pass)
        self.f_pass.clear()                            # se borra del campo al enviar
        self.say("")
        self._set_busy(True)
        self.bridge.run("password", lambda: self.acc.sign_in_password(email, pw))

    def enter_in_browser(self) -> None:
        """Con segundo factor: como antes, en el navegador."""
        if self.busy:
            return
        self._set_busy(True)
        self.cancel = threading.Event()
        c = self.cancel
        self.say("Sigue en tu navegador: entra allí y pulsa «Permitir».")
        self.bridge.run("browser", lambda: self.acc.sign_in(cancel=c))

    def stop(self) -> None:
        if self.cancel is not None:
            self.cancel.set()

    def _done(self, task: str, r, error) -> None:
        self._set_busy(False)
        self.cancel = None
        if error is None:
            self.say("")
            return self.signed.emit(r)
        if isinstance(error, CP.Cancelled):
            return self.say("")
        self.b_web.setVisible(isinstance(error, (CP.SecondFactor, CP.TooMany)) or self.b_web.isVisible())
        self.say(message(error), self.f_pass if isinstance(error, CP.WrongCredentials) else None)
        self.f_pass.setFocus()


class LoginDialog(QDialog):
    def __init__(self, account, parent=None, **kw):
        super().__init__(parent)
        self.person = None
        self.setWindowTitle("PhootFlow")
        self.setStyleSheet(QSS)
        self.setFixedWidth(480)
        v = QVBoxLayout(self)
        v.setContentsMargins(36, 30, 36, 24)
        self.form = LoginForm(account, **kw)
        self.form.signed.connect(self._signed)
        v.addWidget(self.form)

    def _signed(self, p) -> None:
        self.person = p
        self.accept()

    def reject(self) -> None:
        if self.form.busy and self.form.cancel is None:
            return                                     # comprobando la contraseña: un momento
        self.form.stop()
        super().reject()


def ask(parent, account, **kw):
    """La ventana de entrar; la persona o None si se cierra."""
    d = LoginDialog(account, parent, **kw)
    return d.person if d.exec() == QDialog.Accepted else None

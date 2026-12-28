"""El código del móvil dentro de PhootFlow (D-491, trozo C; lámina «Entrar en dos pasos» 2): tras la contraseña, si la
cuenta tiene una app de códigos, «Escribe el código» con seis casillas, «Seguir» y «No tengo el móvil».

El código va solo en la petición de `Account.sign_in_code` con el vale del servidor; nunca se guarda ni sale en un
mensaje, y las casillas se vacían al enviar. El alta del móvil y la recuperación sin él se hacen en la web de la cuenta
(Supabase empieza y acaba el alta desde la misma dirección de internet): aquí solo se abre.

- `CodeForm(account, needed)`: la pieza. Señales `signed(persona)` y `restart()` (el vale caducó: otra vez la contraseña).
- `attach(login_form)`: engancha la pieza en un `cuenta_entrar_ui.LoginForm` sin tocarlo: cuando la contraseña da
  `CodeNeeded`, la pieza ocupa el sitio del formulario y, al acabar, el formulario emite `signed` como siempre.
- `ask(parent, account, needed)` → la persona o None: la ventana sola.
- `NoticeLabel(account)`: el aviso para activarlo (`CP.two_step_notice`), leído en un hilo; vacío = oculto."""
from __future__ import annotations

import time
import webbrowser

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

import cuenta_phootflow as CP
import cuenta_ui as CU
import theme as T
import usuario_cuenta_ui as UC

QSS = UC.QSS + f"""
QLineEdit#ccDigit {{ background: {T.SURFACE_2}; color: {T.TEXT_STRONG}; border: 1px solid {T.EDGE}; border-radius: 8px;
    font-size: 22px; font-weight: 600; }}
QLineEdit#ccDigit:focus {{ border: 1px solid {T.ACCENT}; }}
QLineEdit#ccDigit[warn="true"] {{ border: 1px solid {T.WARN}; }}
"""
DIGITS = 6
MESSAGES = {
    CP.WrongCode: "Ese código no vale. Escribe el que sale ahora en tu app: cambia cada 30 segundos.",
    CP.CodeExpired: "Ha pasado demasiado tiempo. Vuelve a escribir tu contraseña.",
    CP.TooMany: "Demasiados intentos. Espera unos minutos y vuelve a probar.",
    CP.Offline: "Sin conexión con tu cuenta. Para entrar hace falta internet.",
}


def message(e: BaseException) -> str:
    """El aviso para la persona; nunca el texto de una excepción que no sea nuestra."""
    for kind, text in MESSAGES.items():
        if isinstance(e, kind):
            return text
    if isinstance(e, CP.AccountError):
        return str(e).rstrip(".") + "."
    return "No se ha podido comprobar el código. Inténtalo otra vez."


class _Digit(QLineEdit):
    """Una casilla: una cifra, salta sola a la siguiente; Retroceso en una vacía vuelve a la anterior; pegar seis
    cifras las reparte."""
    def __init__(self, form: "CodeForm", i: int):
        super().__init__()
        self.form, self.i = form, i
        self.setObjectName("ccDigit")
        self.setAccessibleName(f"Cifra {i + 1} de {DIGITS}")
        self.setAlignment(Qt.AlignCenter)
        self.setFixedSize(52, 58)
        self.setInputMethodHints(Qt.ImhDigitsOnly | Qt.ImhNoPredictiveText)
        self.textEdited.connect(self._edited)

    def _edited(self, text: str) -> None:
        digits = "".join(c for c in text if c.isdigit())
        if len(digits) > 1:                         # pegado o escrito de golpe
            self.form.fill(digits, self.i)
            return
        self.setText(digits)
        if digits:
            self.form.focus(self.i + 1)
        self.form.changed()

    def keyPressEvent(self, e) -> None:  # noqa: N802 - Qt
        if e.key() == Qt.Key_Backspace and not self.text() and self.i > 0:
            self.form.digits[self.i - 1].clear()
            self.form.focus(self.i - 1)
            return
        if e.key() == Qt.Key_Left and self.i > 0:
            return self.form.focus(self.i - 1)
        if e.key() == Qt.Key_Right:
            return self.form.focus(self.i + 1)
        super().keyPressEvent(e)


class CodeForm(QWidget):
    """«Escribe el código». `signed(persona)` al entrar; `restart()` si hay que volver a la contraseña."""
    signed = Signal(object)
    restart = Signal()

    def __init__(self, account, needed: CP.CodeNeeded, *, open_url=None, parent=None):
        super().__init__(parent)
        self.acc = account
        self.ticket = needed.ticket
        self.open_url = open_url or webbrowser.open
        self.busy = False
        self.expired = ""
        self.bridge = UC._Bridge()
        self.bridge.done.connect(self._done)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        v.addWidget(UC._label("Escribe el código", "usBig"))
        v.addWidget(UC._label("Abre tu app de códigos. Cambia cada 30 segundos.", "usBody"))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.digits = [_Digit(self, i) for i in range(DIGITS)]
        for d in self.digits:
            row.addWidget(d)
        row.addStretch(1)
        v.addLayout(row)
        self.msg = UC._label("", "usHead", True)
        self.msg.hide()
        v.addWidget(self.msg)
        self.b_go = UC._primary("Seguir")
        self.b_go.setDefault(True)
        self.b_go.setEnabled(False)
        self.b_go.clicked.connect(self.send)
        h = QHBoxLayout()
        h.addWidget(self.b_go)
        h.addStretch(1)
        v.addLayout(h)
        self.b_nophone = CU._button("No tengo el móvil", "cuLink")
        self.b_nophone.clicked.connect(self.no_phone)
        self.b_nophone.setVisible(bool(CU.web_url(account.cfg_dir)))
        self.b_back = CU._button("Volver a la contraseña", "cuLink")
        self.b_back.clicked.connect(self.restart.emit)
        h = QHBoxLayout()
        h.setSpacing(14)
        h.addWidget(self.b_nophone)
        h.addWidget(self.b_back)
        h.addStretch(1)
        v.addLayout(h)
        v.addWidget(UC._label("El código solo se comprueba en tu cuenta PhootFlow y no se guarda en este equipo.",
                              "cuFaint"))
        QTimer.singleShot(0, lambda: self.focus(0))

    # ---- casillas
    def code(self) -> str:
        return "".join(d.text() for d in self.digits)

    def focus(self, i: int) -> None:
        if 0 <= i < DIGITS:
            self.digits[i].setFocus()
            self.digits[i].selectAll()

    def fill(self, digits: str, start: int = 0) -> None:
        if len(digits) >= DIGITS:
            start = 0
        for k, c in enumerate(digits[:DIGITS - start]):
            self.digits[start + k].setText(c)
        self.focus(min(start + len(digits), DIGITS - 1))
        self.changed()

    def changed(self) -> None:
        full = len(self.code()) == DIGITS
        self.b_go.setEnabled(full and not self.busy)
        if self.msg.isVisible():
            self.say("")
        if full and not self.busy:
            self.send()                             # al escribir la sexta, sigue solo

    def say(self, text: str) -> None:
        self.msg.setText(text)
        self.msg.setVisible(bool(text))
        for d in self.digits:
            if d.property("warn") != bool(text):
                d.setProperty("warn", bool(text))
                d.style().polish(d)

    def clear(self) -> None:
        for d in self.digits:
            d.clear()
        self.focus(0)

    # ---- enviar
    def send(self) -> None:
        code = self.code()
        if self.busy or len(code) != DIGITS:
            return
        self.busy = True
        for d in self.digits:
            d.clear()                               # se vacían al enviar
            d.setEnabled(False)
        self.b_go.setEnabled(False)
        self.b_back.setEnabled(False)                # mientras se comprueba, la pieza no se puede quitar
        self.b_go.setText("Comprobando…")
        self.bridge.run("code", lambda: self.acc.sign_in_code(self.ticket, code))

    def _done(self, _task: str, r, error) -> None:
        self.busy = False
        for d in self.digits:
            d.setEnabled(True)
        self.b_back.setEnabled(True)
        self.b_go.setText("Seguir")
        if error is None:
            self.say("")
            return self.signed.emit(r)
        if isinstance(error, CP.CodeExpired):
            self.say(message(error))
            self.expired = message(error)           # lo que dice la contraseña al volver
            return self.restart.emit()
        self.say(message(error))
        self.focus(0)

    def no_phone(self) -> None:
        """Sin el móvil: en la web (código guardado, cambiar de móvil o pedir la retirada)."""
        url = CU.web_url(self.acc.cfg_dir, "/entrar")
        if url:
            self.open_url(url)


def attach(login_form) -> None:
    """Engancha el código en un `cuenta_entrar_ui.LoginForm` sin cambiarlo. Una línea al final de su `__init__`
    (o donde se cree): `cuenta_codigo_ui.attach(self)`. Si la contraseña da `CodeNeeded`, el formulario se oculta, la
    pieza del código ocupa su sitio y `login_form.signed` sale como siempre; con el vale caducado, vuelve el formulario."""
    if getattr(login_form, "_code_attached", False):
        return
    login_form._code_attached = True
    original = login_form._done

    def done(task, r, error):
        if isinstance(error, CP.CodeNeeded):
            login_form._set_busy(False)
            login_form.say("")
            _show_code(login_form, error)
            return
        original(task, r, error)

    login_form.bridge.done.disconnect(login_form._done)
    login_form._done = done
    login_form.bridge.done.connect(done)


def _show_code(login_form, needed: CP.CodeNeeded) -> None:
    host = login_form.parentWidget()
    lay = host.layout() if host is not None else None
    form = CodeForm(login_form.acc, needed, open_url=login_form.open_url, parent=host)
    if lay is not None:
        lay.insertWidget(max(0, lay.indexOf(login_form)), form)
    login_form.hide()
    if host is not None:
        form.show()                                 # ya con padre: creada con la ventana a la vista sale oculta
    login_form._code_form = form

    def back():
        said = getattr(form, "expired", "")          # solo si caducó; «Volver» a secas, nada
        form.hide()
        form.deleteLater()
        login_form._code_form = None
        login_form.show()
        login_form.say(said)
        login_form.f_pass.setFocus()

    def signed(p):
        form.hide()
        form.deleteLater()
        login_form._code_form = None
        login_form.show()
        login_form.signed.emit(p)

    form.restart.connect(back)
    form.signed.connect(signed)


class CodeDialog(QDialog):
    def __init__(self, account, needed: CP.CodeNeeded, parent=None, open_url=None):
        super().__init__(parent)
        self.person = None
        self.setWindowTitle("PhootFlow")
        self.setStyleSheet(QSS)
        self.setFixedWidth(480)
        v = QVBoxLayout(self)
        v.setContentsMargins(36, 30, 36, 24)
        self.form = CodeForm(account, needed, open_url=open_url)
        self.form.signed.connect(self._signed)
        self.form.restart.connect(self.reject)
        v.addWidget(self.form)

    def _signed(self, p) -> None:
        self.person = p
        self.accept()

    def reject(self) -> None:
        if self.form.busy:
            return                                  # comprobando el código: un momento
        super().reject()


def ask(parent, account, needed: CP.CodeNeeded, open_url=None):
    """La ventana del código; la persona o None (cerrada o el vale caducó: hay que volver a la contraseña)."""
    d = CodeDialog(account, needed, parent, open_url)
    return d.person if d.exec() == QDialog.Accepted else None


_NOTICE_BRIDGE = None                               # uno para siempre: un hilo nunca emite en algo ya borrado
_WAITING: dict = {}                                 # id -> NoticeLabel que espera


def _notice_bridge():
    global _NOTICE_BRIDGE
    if _NOTICE_BRIDGE is None:
        _NOTICE_BRIDGE = UC._Bridge()
        _NOTICE_BRIDGE.done.connect(_notice_back)
    return _NOTICE_BRIDGE


def _notice_back(task: str, state, error) -> None:
    w = _WAITING.pop(task, None)
    try:
        import shiboken6
        alive = w is not None and shiboken6.isValid(w)
    except ImportError:
        alive = w is not None
    if alive:
        w._done(task, state, error)


NOTICE_TTL = 10 * 60                                # s: lo leído vale para las ventanas que se vuelven a pintar
_NOTICES: dict = {}                                 # carpeta de la cuenta -> (cuándo, aviso)


class NoticeLabel(QWidget):
    """El aviso para activar los dos pasos, con «Abrir la web de tu cuenta». Se lee en un hilo al crearse y con
    `refresh()` (como mucho cada NOTICE_TTL; `force` lo salta); sin aviso (o sin sesión, red o la 023), oculto."""
    def __init__(self, account, parent=None, open_url=None):
        super().__init__(parent)
        self.acc = account
        self.open_url = open_url or webbrowser.open
        self.notice: dict | None = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.text = UC._label("", "usHead", True)
        v.addWidget(self.text)
        self.b_web = CU._button("Abrir la web de tu cuenta", "cuLink")
        self.b_web.clicked.connect(self._web)
        h = QHBoxLayout()
        h.addWidget(self.b_web)
        h.addStretch(1)
        v.addLayout(h)
        self.hide()
        self.refresh()

    def refresh(self, force: bool = False) -> None:
        if self.acc.status() != CP.SIGNED_IN:
            return self._show(None)
        seen = _NOTICES.get(self.acc.cfg_dir)
        if seen and not force and time.monotonic() - seen[0] < NOTICE_TTL:
            return self._show(seen[1])
        task = "aviso-%d" % id(self)
        _WAITING[task] = self
        _notice_bridge().run(task, self.acc.two_step_state)

    def _done(self, _t, state, error) -> None:
        n = None if error else CP.two_step_notice(state)
        if not error and state is not None:
            _NOTICES[self.acc.cfg_dir] = (time.monotonic(), n)
        self._show(n)

    def _show(self, n: dict | None) -> None:
        self.notice = n
        if not n:
            return self.hide()
        self.text.setText(n["text"])
        self.text.setProperty("warn", n["kind"] == "required")
        self.text.style().polish(self.text)
        self.b_web.setVisible(bool(CU.web_url(self.acc.cfg_dir)))
        self.show()

    def _web(self) -> None:
        url = CU.web_url(self.acc.cfg_dir, (self.notice or {}).get("path", "/"))
        if url:
            self.open_url(url)

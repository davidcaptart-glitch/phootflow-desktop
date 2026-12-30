"""Ajustes › Cuenta y licencia › «Cuenta PhootFlow» (IDENTITY, pantallas aprobadas D-261).

Sobre `cuenta_phootflow` (sin Qt). Sin servidor en `cuenta.json` no se crea nada: `install` devuelve None y la sección
sigue como siempre. La cuenta nunca hace falta para editar: aquí solo se entra, se sale y se ve el estado.

Estados: sin sesión (entrar), esperando al navegador (`WaitDialog`, con cancelar, volver a abrir y copiar el
enlace), con sesión (persona, este equipo, gestionar en la web, salir aquí o en todos) y sesión que ya no vale
(`REVOKED_TEXT`). Todo lo que habla con el servidor va en un hilo (`_Worker`); la ventana nunca espera a la red.
Cada `CHECK_MS` (y al mostrarse) se pregunta al servidor quién eres: si la sesión se cerró desde la web, se nota.
"""
from __future__ import annotations

import os
import threading
import time
import webbrowser

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout,
                               QWidget)

import cuenta_phootflow as CP
import theme as T

CHECK_MS = 5 * 60 * 1000          # cada cuánto se comprueba que la sesión sigue viva
# Debajo de «Tu sesión ya no es válida» (los motivos de CP.REVOKED_TEXT, sin repetir el título; nunca acusa de robo).
REVOKED_BODY = {
    "ended": "Se cerró en otro sitio o caducó. Tu licencia y tus archivos no cambian.",
    "lost": "La conexión se cortó mientras se renovaba y el servidor ya no la acepta. Tu licencia y tus archivos no "
            "cambian.",
}

QSS = f"""
QFrame#cuCard {{ background: {T.SURFACE}; border: 1px solid {T.LINE}; border-radius: 10px; }}
QFrame#cuCard[warn="true"] {{ border-color: {T.veil(T.WARN, 0.45)}; }}
QLabel#cuTitle {{ color: {T.TEXT_STRONG}; font-size: 13.5px; font-weight: 600; }}
QLabel#cuWarn {{ color: {T.WARN}; font-size: 13.5px; font-weight: 600; }}
QLabel#cuText {{ color: {T.MUTED}; font-size: 12.5px; }}
QLabel#cuFaint {{ color: {T.FAINT}; font-size: 12px; }}
QLabel#cuOk {{ color: {T.OK}; font-size: 12.5px; }}
QLabel#cuAvatar {{ color: {T.WHITE}; font-size: 18px; font-weight: 700; border-radius: 10px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {T.ACCENT_FILL}, stop:1 {T.VIOLET}); }}
QPushButton#cuBtn {{ min-height: 32px; border: 1px solid {T.EDGE}; border-radius: 8px; background: transparent;
    color: {T.TEXT_SOFT}; font-size: 12.5px; font-weight: 600; padding: 0 14px; }}
QPushButton#cuBtn:hover, QPushButton#cuBtn:focus {{ border-color: {T.EDGE_HOVER}; color: {T.lit()}; }}
QPushButton#cuMain {{ min-height: 34px; border: 0; border-radius: 8px; color: {T.WHITE}; font-size: 13px;
    font-weight: 600; padding: 0 18px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {T.ACCENT_FILL}, stop:1 {T.VIOLET}); }}
QPushButton#cuMain:focus {{ border: 2px solid {T.WHITE}; padding: 0 16px; }}
QPushButton#cuMain:disabled {{ background: {T.SURFACE_3}; color: {T.MUTED}; }}
QPushButton#cuLink {{ border: 0; background: transparent; color: {T.MUTED}; font-size: 12.5px;
    text-decoration: underline; padding: 0 2px; }}
QPushButton#cuLink:hover, QPushButton#cuLink:focus {{ color: {T.lit()}; }}
QDialog#cuWait {{ background: {T.SURFACE}; }}
"""


def _label(text: str, name: str, wrap: bool = True) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName(name)
    lb.setWordWrap(wrap)
    lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lb


def _button(text: str, name: str = "cuBtn") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(name)
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.StrongFocus)
    return b


def web_url(cfg_dir: str, path: str = "") -> str:
    """La web de la cuenta: `web` de cuenta.json (https) o, si no hay, el propio servidor."""
    cfg = CP.read_config(cfg_dir)
    base = cfg.get("web") or cfg.get("server") or ""
    try:
        base = CP.check_server(base)
    except CP.AccountError:
        return ""
    return base.rstrip("/") + path


class _Worker(QObject):
    """Corre una función en un hilo y avisa en el de la ventana: done(tarea, resultado, error)."""
    done = Signal(str, object, object)

    def run(self, task: str, fn) -> None:
        def go():
            try:
                r, e = fn(), None
            except Exception as ex:            # se enseña el texto, nunca la traza
                r, e = None, ex
            try:
                self.done.emit(task, r, e)
            except RuntimeError:               # la ventana ya se ha cerrado
                pass
        threading.Thread(target=go, daemon=True, name="cuenta-" + task).start()


class WaitDialog(QDialog):
    """«Sigue en tu navegador»: esperando a que la persona entre y pulse «Permitir»."""

    def __init__(self, parent, timeout: float):
        super().__init__(parent)
        self.setObjectName("cuWait")
        self.setWindowTitle("Iniciar sesión con PhootFlow")
        self.setModal(True)
        self.setStyleSheet(QSS)
        self.url = ""
        self.deadline = time.monotonic() + timeout
        self.cancel = threading.Event()
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 22, 24, 20)
        v.setSpacing(10)
        v.addWidget(_label("Sigue en tu navegador", "cuTitle"))
        self.text = _label("Hemos abierto la web de tu cuenta. Entra y pulsa «Permitir». Al terminar, PhootFlow "
                           "sigue solo.", "cuText")
        v.addWidget(self.text)
        self.left = _label("", "cuFaint")
        v.addWidget(self.left)
        h = QHBoxLayout()
        h.setSpacing(10)
        self.reopen = _button("Volver a abrir el navegador")
        self.reopen.clicked.connect(lambda: self.url and webbrowser.open(self.url))
        h.addWidget(self.reopen)
        self.copy = _button("Copiar el enlace", "cuLink")
        self.copy.clicked.connect(self._copy)
        h.addWidget(self.copy)
        h.addStretch(1)
        self.cancel_btn = _button("Cancelar")
        self.cancel_btn.clicked.connect(self.reject)
        h.addWidget(self.cancel_btn)
        v.addLayout(h)
        self.setMinimumWidth(460)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(1000)
        self._tick()
        self.cancel_btn.setFocus()

    def _tick(self) -> None:
        s = max(0, int(self.deadline - time.monotonic()))
        self.left.setText(f"Esperando {s // 60}:{s % 60:02d} más")

    def _copy(self) -> None:
        if self.url:
            QGuiApplication.clipboard().setText(self.url)
            self.copy.setText("Enlace copiado")

    def reject(self) -> None:
        self.cancel.set()
        super().reject()


_SHARED: dict[str, CP.Account] = {}


def shared(cfg_dir: str) -> CP.Account:
    """La misma cuenta para toda la ventana (Ajustes, la entrada y el usuario de arriba): entrar, salir o caducar en
    un sitio se ve en los demás. Se rehace si cambia el servidor de `cuenta.json`."""
    k = os.path.normcase(os.path.abspath(cfg_dir))
    fresh = CP.Account(cfg_dir)
    if k not in _SHARED or _SHARED[k].server != fresh.server:
        _SHARED[k] = fresh
    return _SHARED[k]


class AccountBox(QWidget):
    """El bloque de la cuenta. `refresh()` lo vuelve a pintar; `check()` pregunta al servidor en un hilo."""
    changed = Signal(str)            # estado nuevo (para pruebas y para quien escuche)

    def __init__(self, cfg_dir: str, account: CP.Account | None = None, parent=None, *, ask=None, open_url=None):
        super().__init__(parent)
        self.cfg = cfg_dir
        self.worker = _Worker()
        self.own_browser = account is None
        self.acc = account or shared(cfg_dir)
        if account is not None and account.browser is not None:
            inner = account.browser
            account.browser = lambda url: (self.worker.done.emit("url", url, None), inner(url))
        self.ask = ask or self._ask
        self.open_url = open_url or webbrowser.open
        self.setStyleSheet(QSS)
        self.worker.done.connect(self._done)
        self.dialog: WaitDialog | None = None
        self.message = ""                # aviso de la última acción (sin red, cancelado…)
        self.busy = False
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(0, 6, 0, 6)
        self.v.setSpacing(10)
        self.acc.listeners.append(lambda ev: self.worker.done.emit("event", ev, None))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check)
        self.timer.start(CHECK_MS)
        self.refresh()

    # ---- navegador
    def _remember(self, url: str) -> None:
        if self.dialog is not None:
            self.dialog.url = url

    def _open_browser(self, url: str) -> None:    # en el hilo de sign_in: la URL llega a la ventana por señal
        self.worker.done.emit("url", url, None)
        webbrowser.open(url)

    # ---- pintar
    def _clear(self) -> None:
        while self.v.count():
            it = self.v.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()                       # ya: deleteLater espera al bucle de eventos
                w.deleteLater()
            elif it.layout() is not None:
                QWidget().setLayout(it.layout())

    def _card(self, warn: bool = False) -> tuple[QFrame, QVBoxLayout]:
        f = QFrame()
        f.setObjectName("cuCard")
        f.setProperty("warn", warn)
        v = QVBoxLayout(f)
        v.setContentsMargins(20, 16, 20, 16)
        v.setSpacing(8)
        self.v.addWidget(f)
        return f, v

    def state(self) -> str:
        return self.acc.status()

    def refresh(self) -> None:
        self._clear()
        st = self.state()
        if st == CP.SIGNED_IN:
            self._signed_in()
        else:
            if st == CP.REVOKED:
                _f, v = self._card(warn=True)
                v.addWidget(_label("Tu sesión ya no es válida", "cuWarn"))
                v.addWidget(_label(REVOKED_BODY.get(self.acc.revoked_reason, REVOKED_BODY["ended"]), "cuText"))
            self._signed_out(again=st == CP.REVOKED)
        if self.message:
            self.v.addWidget(_label(self.message, "cuFaint"))
        self.changed.emit(st)

    def _signed_out(self, again: bool = False) -> None:
        _f, v = self._card()
        v.addWidget(_label("Entra con tu cuenta", "cuTitle"))
        v.addWidget(_label("Para compartir con tus clientes, trabajar en equipo y no tener que escribir la clave. Tu "
                           "licencia sigue funcionando igual: la cuenta no es obligatoria.", "cuText"))
        h = QHBoxLayout()
        h.setSpacing(12)
        self.sign_in_btn = _button("Volver a iniciar sesión" if again else "Iniciar sesión con PhootFlow", "cuMain")
        self.sign_in_btn.setEnabled(not self.busy)
        self.sign_in_btn.clicked.connect(self.sign_in)
        h.addWidget(self.sign_in_btn)
        url = web_url(self.cfg, "/registro")
        if url:
            b = _button("Crear una cuenta ↗", "cuLink")
            b.clicked.connect(lambda: self.open_url(url))
            h.addWidget(b)
        h.addStretch(1)
        v.addLayout(h)
        v.addWidget(_label("Se abrirá tu navegador. La contraseña nunca se escribe en el programa.", "cuFaint"))

    def _signed_in(self) -> None:
        p = self.acc.person()
        _f, v = self._card()
        h = QHBoxLayout()
        h.setSpacing(16)
        name = (p.name or p.email or "?") if p else "?"
        av = QLabel(name[:1].upper())
        av.setObjectName("cuAvatar")
        av.setFixedSize(48, 48)
        av.setAlignment(Qt.AlignCenter)
        h.addWidget(av)
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(_label(name, "cuTitle"))
        mail = (p.email if p else "") + (" · confirmado" if p and p.email_verified else "")
        col.addWidget(_label(mail, "cuOk" if p and p.email_verified else "cuText"))
        h.addLayout(col, 1)
        url = web_url(self.cfg)
        if url:
            b = _button("Gestionar mi cuenta ↗")
            b.clicked.connect(lambda: self.open_url(url))
            h.addWidget(b, 0, Qt.AlignVCenter)
        v.addLayout(h)
        import cuenta_codigo_ui as CC                # aquí: cuenta_codigo_ui importa este módulo
        self.two_step = CC.NoticeLabel(self.acc, _f, open_url=self.open_url)   # D-491: activarlo, si toca
        v.addWidget(self.two_step)
        _f, v = self._card()
        h = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(_label("Este equipo", "cuTitle"))
        dev = self.acc._session().get("device") if self.acc._session() else None
        col.addWidget(_label(f"«{dev['name']}» · dado de alta en tu cuenta" if dev and dev.get("name")
                             else "Se dará de alta en tu cuenta al volver la conexión", "cuText"))
        h.addLayout(col, 1)
        if url:
            b = _button("Dispositivos y sesiones ↗", "cuLink")
            b.clicked.connect(lambda: self.open_url(web_url(self.cfg, "/dispositivos")))
            h.addWidget(b, 0, Qt.AlignVCenter)
        v.addLayout(h)
        h = QHBoxLayout()
        h.setSpacing(10)
        self.out_btn = _button("Cerrar sesión")
        self.out_btn.clicked.connect(self.sign_out)
        self.all_btn = _button("Cerrar sesión en todos mis dispositivos…")
        self.all_btn.clicked.connect(self.sign_out_everywhere)
        for b in (self.out_btn, self.all_btn):
            b.setEnabled(not self.busy)
            h.addWidget(b)
        h.addStretch(1)
        self.v.addLayout(h)

    # ---- acciones
    def sign_in(self) -> None:
        if self.busy:
            return
        self.busy = True
        self.message = ""
        self.dialog = WaitDialog(self, CP.SIGN_IN_TIMEOUT)
        cancel = self.dialog.cancel
        if self.own_browser:                       # la cuenta es de toda la ventana: el enlace, a quien lo ha pedido
            self.acc.browser = self._open_browser
        self.worker.run("sign_in", lambda: self.acc.sign_in(cancel=cancel))
        self.refresh()
        self.dialog.open()

    def sign_out(self) -> None:
        self.busy = True
        self.worker.run("sign_out", self.acc.sign_out)
        self.refresh()

    def sign_out_everywhere(self) -> None:
        if not self.ask("Cerrar sesión en todos tus dispositivos",
                        "Se cerrará la sesión de tu cuenta en todos los equipos, móviles y navegadores, también "
                        "aquí. Tus licencias y tus archivos no cambian."):
            return
        self.busy = True
        self.worker.run("sign_out_all", self.acc.sign_out_everywhere)
        self.refresh()

    def check(self) -> None:
        """¿Sigue viva la sesión? (se cerró desde la web, se suspendió la cuenta…) Sin red no cambia nada."""
        if self.busy or self.state() != CP.SIGNED_IN:
            return
        self.worker.run("check", self.acc.fetch_person)

    def _ask(self, title: str, text: str) -> bool:
        r = QMessageBox.question(self, title, text, QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel)
        return r == QMessageBox.Yes

    def _done(self, task: str, result, error) -> None:
        if task == "url":
            self._remember(result)
            return
        if task == "event":
            if result in ("revoked", "signed_out", "signed_in") and not self.busy:
                self.refresh()
            return
        if task != "check":
            self.busy = False
        if task == "sign_in" and self.dialog is not None:
            d, self.dialog = self.dialog, None
            d.timer.stop()
            d.done(QDialog.Accepted if error is None else QDialog.Rejected)
        self.message = self._text(task, result, error)
        self.refresh()

    @staticmethod
    def _text(task: str, result, error) -> str:
        if error is None:
            if task == "sign_out" and result is False:
                return CP.PENDING_TEXT + "."
            return ""
        if isinstance(error, CP.Cancelled):
            return "No se ha iniciado sesión: se canceló o pasó el tiempo."
        if isinstance(error, CP.Offline):
            return "Sin conexión con el servidor de cuentas. Tu licencia y tus archivos siguen igual."
        if isinstance(error, CP.AccountInactive):
            return "Tu cuenta PhootFlow no está activa. Mira tu correo o entra en la web de tu cuenta."
        if isinstance(error, CP.SessionRevoked):
            return ""
        return str(error) if isinstance(error, CP.AccountError) else "No se pudo hacer. Inténtalo otra vez."


def install(page, cfg_dir: str) -> AccountBox | None:
    """Pone «Cuenta PhootFlow» al principio de la sección. Sin servidor configurado, nada (None)."""
    try:
        if not CP.Account(cfg_dir).enabled():
            return None
    except Exception:
        return None
    g = page.group("Cuenta PhootFlow")
    box = AccountBox(cfg_dir)
    g.add_widget(box)
    return box

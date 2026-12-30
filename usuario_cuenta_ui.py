"""Las pantallas de la cuenta que salen del usuario de arriba a la derecha (D-448, lámina Usuario), solo con servidor de
cuentas configurado: la de entrar al abrir (`EntryDialog`, en lugar de pedir la clave a secas), entrar desde el menú,
sesión caducada, sin conexión, salir con copias pendientes, «¿Quién va a trabajar?» y «Este trabajo, ¿es tuyo?». La contraseña nunca se escribe aquí: siempre el navegador.

`Screens(ctl)` se engancha a `usuario_ui.Ctl`: `entries(snap)` = lo que añade al menú y `do(clave)` = lo que hace."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import threading
import time
import webbrowser

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import (QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

import cuenta_phootflow as CP
import cuenta_ui as CU
import shell_buttons as B
import shell_inside_old as OLD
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
QPushButton#usChoiceMain {{ border: 0; background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {T.ACCENT_FILL},
    stop:1 {T.VIOLET}); }}
QPushButton#usChoiceMain:focus {{ border: 2px solid {T.TEXT_STRONG}; }}
QPushButton#usPerson {{ background: {T.SURFACE}; border: 1px solid {T.EDGE}; border-radius: 10px; }}
QPushButton#usPerson:hover, QPushButton#usPerson:focus {{ border: 1px solid {T.TEXT_SOFT}; }}
QPushButton#usPerson:checked {{ border: 2px solid {T.ACCENT}; }}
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
        self.main = main
        self._ink()

    def event(self, e):
        out = super().event(e)
        if e.type() in (QEvent.Show, QEvent.StyleChange):
            self._ink()
        return out

    def _ink(self) -> None:
        """Las letras del botón lleno: las que se leen sobre su color (blanco de noche y negro de día con el marco nuevo)."""
        if not getattr(self, "main", False):
            return
        tone = OLD.tone(self, "")
        css = f"color: {B.on_fill(tone) if tone else T.WHITE};"
        for lb in self.findChildren(QLabel):
            if lb.styleSheet() != css:
                lb.setStyleSheet(css)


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
        self.stack.addWidget(self._form())
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)

    def _choices(self, st) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        import marca_app as MA
        pm = MA.picture(40)
        if not pm.isNull():
            lb = QLabel()
            lb.setPixmap(pm)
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
        v.addWidget(_label("Entras aquí mismo con tu correo y tu contraseña.", "usBody"))
        self.b_key = CU._button("Tengo una clave de licencia", "cuLink")
        self.b_key.clicked.connect(self._key)
        v.addWidget(self.b_key, 0, Qt.AlignLeft)
        v.addStretch(1)
        if st is not None and st.codigo != "sin_licencia" and st.mensaje:
            self.say(st.mensaje)
        return w

    def _form(self) -> QWidget:
        """Correo y contraseña dentro del programa (D-466); «Volver» a las opciones."""
        import cuenta_entrar_ui as CE
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)
        self.login = CE.LoginForm(self.acc, open_url=self.open_url)
        self.login.signed.connect(self._signed)
        v.addWidget(self.login)
        back = CU._button("Volver", "cuLink")
        back.clicked.connect(lambda: not self.login.busy and self.stack.setCurrentIndex(0))
        v.addWidget(back, 0, Qt.AlignLeft)
        v.addStretch(1)
        self.setStyleSheet(QSS + CE.QSS)
        return w

    def _signed(self, _person) -> None:
        """Ya hay sesión: la licencia de la cuenta (la prueba, la primera vez), en un hilo."""
        self.cancel = threading.Event()
        c = self.cancel
        self.bridge.run("enter", lambda: self.LIC.activate_account(cancel=c, account=self.acc))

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
        """«Entrar» y «Ya uso PhootFlow en otro equipo»: correo y contraseña aquí mismo."""
        if self.cancel is not None:
            return
        self.other = other
        self.say("")
        self.stack.setCurrentIndex(2)
        self.login.f_email.setFocus()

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
        first_person(self.acc)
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
        if self.login.busy and self.login.cancel is None:
            return                                 # comprobando la contraseña
        self.login.stop()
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
        self.body = _label(mb + "Si sales ahora se quedan en este equipo y se suben cuando vuelvas a entrar. No se borra nada.",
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
                              "cuando vuelvas a entrar. No se borra nada.")
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._count)
        self.bridge = _Bridge()
        self.bridge.done.connect(self._counted)
        self.counting = False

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

    def _count(self) -> None:
        if not self.counting:                      # contar puede tardar más que el reloj: de uno en uno
            self.counting = True
            self.bridge.run("count", lambda c=self.ctl.cfg: (U.left_to_upload(c)[0], sum(
                why != "En espera" for _p, why in U.missing(c))))

    def _counted(self, _task: str, r, error) -> None:
        self.counting = False
        if not self.uploading or error is not None:
            return
        n, bad = r
        self.bar.setValue(max(0, self.total - n))
        if n:
            self.head.setText(f"{'Falta' if n == 1 else 'Faltan'} {U.files(n)} por subir")
        elif bad:
            self._stop()
            self.head.setText(f"No se {'ha' if bad == 1 else 'han'} podido copiar {U.files(bad)}")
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
        super().done(r)


# ------------------------------------------------------------------ las personas del equipo (D-447)
OTHER = "+"                  # «Otra persona»


def first_person(acc) -> bool:
    """La primera persona que entra en un equipo sin trabajo de antes se queda con la carpeta de siempre, sin preguntar."""
    try:
        PE = U.people(acc.cfg_dir)
        p = acc.person()
        if PE is None or p is None or PE.current(acc.cfg_dir) or U.unclaimed(acc.cfg_dir):
            return False
        PE.adopt(acc.cfg_dir, p.id, p.name or p.email.split("@")[0], True)
        return True
    except Exception:  # noqa: BLE001 - no deja a nadie sin entrar
        return False


def relaunch() -> None:
    """Abre PhootFlow otra vez; la ventana de ahora ya se ha cerrado."""
    if getattr(sys, "frozen", False):
        import subprocess
        import updater
        subprocess.Popen([sys.executable], creationflags=updater._DETACHED, close_fds=True)
    else:
        import updater
        updater.restart_source()


class Person(QPushButton):
    def __init__(self, key: str, name: str, sub: str):
        super().__init__()
        import usuario_ui as UU
        self.key, self.name = key, name
        self.setObjectName("usPerson")
        self.setCursor(Qt.PointingHandCursor)
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setAccessibleName(f"{name}. {sub}")
        self.setFixedSize(178, 148)
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 16, 10, 12)
        v.setSpacing(3)
        a = UU.Avatar("+" if key == OTHER else U.initials(name), 50)
        a.setAttribute(Qt.WA_TransparentForMouseEvents)
        v.addWidget(a, 0, Qt.AlignHCenter)
        v.addSpacing(6)
        for t, n in ((name, "usChoiceT"), (sub, "usChoiceS")):
            lb = QLabel(self.fontMetrics().elidedText(t, Qt.ElideRight, 150))
            lb.setObjectName(n)
            lb.setTextFormat(Qt.PlainText)
            lb.setAlignment(Qt.AlignCenter)
            lb.setAttribute(Qt.WA_TransparentForMouseEvents)
            v.addWidget(lb)


class PeopleDialog(QDialog):
    """«¿Quién va a trabajar?»: se elige y se confirma en el navegador. Aquí no cambia nada."""

    def __init__(self, people: list, current: str | None, me: str, left: tuple = (0, 0), parent=None):
        super().__init__(parent)
        self.me = me
        self.setWindowTitle("Cambiar de usuario")
        self.setStyleSheet(QSS)
        v = QVBoxLayout(self)
        v.setContentsMargins(26, 22, 26, 20)
        v.setSpacing(14)
        v.addWidget(_label("¿Quién va a trabajar?", "usBig"))
        g = QGridLayout()
        g.setSpacing(12)
        self.cards = [Person(p["id"], p["name"], "Trabaja ahora" if p["id"] == current else U.when(p["last"])) for p in people]
        self.cards.append(Person(OTHER, "Otra persona", "Entrar con su cuenta"))
        for i, c in enumerate(self.cards):
            g.addWidget(c, i // 3, i % 3, Qt.AlignLeft)
            c.setEnabled(c.key != current)
            c.toggled.connect(lambda _on: self._say())
        v.addLayout(g)
        self.text = _label("", "usBody")
        v.addWidget(self.text)
        n, _size = left
        self.left = _label(f"{'Falta' if n == 1 else 'Faltan'} {U.files(n)} por subir a tu nube. "
                           f"{'Se queda' if n == 1 else 'Se quedan'} en este equipo y se {'sube' if n == 1 else 'suben'} cuando vuelvas a entrar.", "usHead", True)
        self.left.setVisible(bool(n))
        v.addWidget(self.left)
        h = QHBoxLayout()
        h.setSpacing(10)
        self.b_go = _primary("Seguir en el navegador")
        self.b_go.clicked.connect(self.accept)
        self.b_no = CU._button("Cancelar", "cuLink")
        self.b_no.clicked.connect(self.reject)
        h.addWidget(self.b_go)
        h.addWidget(self.b_no)
        h.addStretch(1)
        v.addLayout(h)
        self.cards[next(i for i, c in enumerate(self.cards) if c.isEnabled())].setChecked(True)
        self._say()

    def chosen(self) -> Person | None:
        return next((c for c in self.cards if c.isChecked()), None)

    def _say(self) -> None:
        c = self.chosen()
        if c is None:
            return
        who = "esa persona" if c.key == OTHER else c.name
        self.text.setText(f"Se guarda y se cierra lo de {self.me or 'ahora'}, y PhootFlow se abre otra vez con lo de {who}. Antes, "
                          f"{who} confirma en el navegador que es su cuenta.")


class AskDialog(QDialog):
    """Una pregunta con sus respuestas en botones; `answer` = la clave de la que se pulsa, o "" si se cierra."""

    def __init__(self, title: str, head: str, body: str, answers, parent=None):
        super().__init__(parent)
        self.answer = ""
        self.setWindowTitle(title)
        self.setStyleSheet(QSS)
        self.setFixedWidth(480)
        v = QVBoxLayout(self)
        v.setContentsMargins(26, 22, 26, 20)
        v.setSpacing(12)
        self.head, self.body = _label(head, "usBig"), _label(body, "usBody")
        v.addWidget(self.head)
        v.addWidget(self.body)
        h = QHBoxLayout()
        h.setSpacing(10)
        self.buttons = {}
        for i, (key, text) in enumerate(answers):
            b = _primary(text) if i == 0 else CU._button(text)
            b.clicked.connect(lambda _=False, k=key: self._pick(k))
            h.addWidget(b)
            self.buttons[key] = b
        h.addStretch(1)
        v.addLayout(h)

    def _pick(self, key: str) -> None:
        self.answer = key
        self.accept()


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
        self.later = None                          # «Salir» o «Cambiar» pulsado mientras se termina de entrar
        self.wait: CU.WaitDialog | None = None
        self.login = None                          # la ventana de entrar abierta (cuenta_entrar_ui)
        self.leave: LeaveDialog | None = None
        self.card: Card | None = None
        self.dialog: QDialog | None = None         # «¿Quién va a trabajar?» o «¿es tuyo?»
        self.asked = ""                            # a quién se le ha preguntado ya de quién es esto
        self.relaunch = relaunch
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
            change = [("change", "Cambiar de usuario…")] if U.people(self.ctl.cfg) else []
            return out + [("settings", "Ajustes…")] + change + [("leave", "Salir")]
        out = [("enter", "Volver a entrar" if s.account == U.REVOKED else "Entrar")]
        if s.account == U.SIGNED_OUT and CU.web_url(self.ctl.cfg):
            out.append(("create", "Crear cuenta ↗"))
        PE = U.people(self.ctl.cfg)
        if PE and len(PE.people(self.ctl.cfg)) > 1:
            out.append(("change", "Cambiar de usuario…"))
        return out + [("other_pc", "Ya uso PhootFlow en otro equipo…"), ("settings", "Ajustes…")]

    def do(self, key: str) -> bool:
        fn = {"enter": self.enter, "leave": self.ask_leave, "change": self.ask_change,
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
        """«Entrar» y «Volver a entrar»: correo y contraseña en la ventana común (D-466)."""
        if self.busy:
            return
        import cuenta_entrar_ui as CE
        self.busy = True
        p = self.acc.person()
        again = self.ctl.snap.account == U.REVOKED
        d = self.login = CE.LoginDialog(self.acc, self.shell, title="Vuelve a entrar" if again else "Entra en PhootFlow",
                                        email=p.email if (again and p) else "", open_url=self.open_url)
        d.finished.connect(lambda r, d=d: self._login_done("enter", d))
        d.open()

    def _login_done(self, task: str, d) -> None:
        if self.login is d:
            self.login = None
        self._done(task, d.person, None if d.person is not None else CP.Cancelled("cancelado"))

    def _entering(self) -> bool:
        """¿Se está entrando? Lo que se pida mientras tanto (salir, cambiar de usuario) se hace al acabar, no se pierde."""
        return self.wait is not None or self.login is not None

    # ---- salir
    def ask_leave(self) -> None:
        if self.busy:
            self.later = self.ask_leave if self._entering() else None
            return
        self.busy = True
        self.bridge.run("pending", lambda: U.left_to_upload(self.ctl.cfg))   # lo de ahora, no lo del último repaso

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

    # ---- cambiar de usuario
    def ask_change(self) -> None:
        if self.busy:
            self.later = self.ask_change if self._entering() else None
            return
        if U.people(self.ctl.cfg) is None:
            return
        self.busy = True
        self.bridge.run("change", lambda: U.left_to_upload(self.ctl.cfg))

    def _people(self, left: tuple) -> None:
        PE = U.people(self.ctl.cfg)
        d = self.dialog = PeopleDialog(PE.people(self.ctl.cfg), PE.current(self.ctl.cfg), self.ctl.snap.name, left, self.shell)
        d.finished.connect(lambda r, d=d: r == QDialog.Accepted and self.confirm(d.chosen()))
        d.open()

    def confirm(self, who: Person) -> None:
        """La persona entra en el navegador en una carpeta aparte: si se cancela, la de ahora sigue como estaba."""
        from storage import home as H
        if self.busy:
            return
        self.busy = True
        base = os.path.join(H.base(), H.USERS_DIR)
        os.makedirs(base, exist_ok=True)
        stage = tempfile.mkdtemp(prefix=".entrando-", dir=base)
        import cuenta_entrar_ui as CE
        acc = CE.staged(self.acc, stage, browser=self._browser)       # la misma clave pública e identificador
        self.stage = (acc, who.key, who.name)
        title = "Entra con tu cuenta" if who.key == OTHER else f"Entra como {who.name}"
        d = self.login = CE.LoginDialog(acc, self.shell, title=title, open_url=self.open_url)
        d.finished.connect(lambda r, d=d: self._login_done("confirm", d))
        d.open()

    def _drop_stage(self, close: bool = True) -> None:
        """Fuera la carpeta de paso; la sesión que no se va a usar se cierra también en el servidor."""
        acc, self.stage = self.stage[0], None

        def go():
            try:
                if close:
                    acc.sign_out(_quiet=True)
            finally:
                shutil.rmtree(acc.cfg_dir, ignore_errors=True)
        threading.Thread(target=go, daemon=True, name="usuario-paso").start()

    def _confirmed(self, p: CP.Person) -> None:
        from storage import home as H
        PE = U.people(self.ctl.cfg)
        _acc, key, name = self.stage
        uid, mine = H._safe(p.id), p.name or p.email.split("@")[0]
        if uid == PE.current(self.ctl.cfg):
            self._drop_stage()
            return self._info("Cambiar de usuario", f"En el navegador ha entrado {mine}, que ya está trabajando. Para entrar con otra "
                              "cuenta, cierra antes esa sesión en la web de la cuenta.")
        if key not in (OTHER, uid):
            return self._ask("Cambiar de usuario", f"Ha entrado {mine}", f"Habías elegido a {name}. ¿Abrir PhootFlow con lo de {mine}?",
                             [("go", f"Abrir lo de {mine}"), ("", "Cancelar")],
                             lambda a: self._own_or_go(uid, mine) if a else self._drop_stage())
        self._own_or_go(uid, mine)

    def _own_or_go(self, uid: str, name: str) -> None:
        """Una persona nueva y trabajo de antes sin dueño: puede ser suyo."""
        PE = U.people(self.ctl.cfg)
        if U.unclaimed(self.ctl.cfg) and uid not in {x["id"] for x in PE.people(self.ctl.cfg)}:
            return self._ask_own(name, lambda a: self.move(uid, name, a == "mine") if a else self._drop_stage())
        self.move(uid, name, None)

    def _ask_own(self, name: str, then) -> None:
        self._ask("PhootFlow", "Este trabajo, ¿es tuyo?", f"En este equipo ya hay trabajo hecho antes de usar cuentas. Si es tuyo, "
                  f"{name}, sigues con él. Si no, empiezas con lo tuyo aparte: no se borra ni se cambia nada, y espera a su dueño.",
                  [("mine", "Es mío"), ("apart", "No es mío")], then)

    def _ask(self, title: str, head: str, body: str, answers, then) -> None:
        d = self.dialog = AskDialog(title, head, body, answers, self.shell)
        d.finished.connect(lambda _r, d=d: then(d.answer))
        d.open()

    def move(self, uid: str, name: str, mine: bool | None) -> bool:
        """Guarda y cierra, deja puesta a la otra persona con su sesión y abre PhootFlow otra vez. Si la ventana no se cierra
        (hay algo sin guardar y se cancela), no cambia nada."""
        from storage import home as H
        from storage import people as PE
        cfg, staged = self.ctl.cfg, getattr(self, "stage", None)
        acc = staged[0] if staged else self.acc
        if not self.shell.close():
            if staged:
                self._drop_stage()
            return False
        text = ""
        try:
            root = PE.switch(cfg, uid, name) if mine is None else PE.adopt(cfg, uid, name, mine)
            os.makedirs(root, exist_ok=True)
            src, dst = os.path.join(acc.cfg_dir, CP.SECRET), os.path.join(root, CP.SECRET)
            if os.path.exists(src) and os.path.normcase(src) != os.path.normcase(dst):
                old = CP.Account(root, acc.server)
                old.tells = False
                if old.status() == CP.SIGNED_IN:
                    old.sign_out(_quiet=True)              # un equipo, una sesión por persona
                os.replace(src, dst)
        except Exception as e:  # noqa: BLE001 - la ventana ya está cerrada: se abre otra vez pase lo que pase
            from textos import claro
            text = claro(e)
        if staged:
            self.stage = None
            shutil.rmtree(acc.cfg_dir, ignore_errors=True)
        if text:
            self._info("Cambiar de usuario", f"No se ha podido cambiar: {text}. PhootFlow se abre otra vez.")
        self.relaunch()
        return not text

    def settle(self) -> None:
        """Quien acaba de entrar, ¿de quién es lo que hay abierto? Se pregunta una vez cada vez que se abre PhootFlow."""
        from storage import home as H
        PE, p = U.people(self.ctl.cfg), self.acc.person()
        if PE is None or p is None or self.busy or self.asked == p.id or (self.dialog is not None and self.dialog.isVisible()):
            return
        uid, name, cur = H._safe(p.id), p.name or p.email.split("@")[0], PE.current(self.ctl.cfg)
        if cur == uid:
            return
        self.asked = p.id
        if cur is None:
            if not U.unclaimed(self.ctl.cfg):
                first_person(self.acc)
                return
            return self._ask_own(name, lambda a: self._mine(uid, name) if a == "mine" else a and self.move(uid, name, False))
        owner = next((x["name"] for x in PE.people(self.ctl.cfg) if x["id"] == cur), "otra persona")
        self._ask("PhootFlow", f"Hola, {name}", f"Lo que hay abierto es de {owner}, y no se sube a tu nube. ¿Abrir PhootFlow con lo tuyo? "
                  f"Lo de {owner} se guarda y se queda como está.", [("go", "Abrir lo mío"), ("leave", "Salir de mi cuenta")],
                  lambda a: self.move(uid, name, None) if a == "go" else a and self.sign_out())

    def _mine(self, uid: str, name: str) -> None:
        U.people(self.ctl.cfg).adopt(self.ctl.cfg, uid, name, True)
        self.ctl.watch.ask()

    # ---- la sesión y la conexión
    def check(self) -> None:
        if not self.busy and not self.ctl.offline:
            def go():
                if self.acc.status() == CP.SIGNED_IN:
                    self.acc.fetch_person()
            self.bridge.run("check", go)

    def news(self, s: U.Snapshot) -> None:
        if s.account == U.SIGNED_IN:
            self.settle()
        elif s.account == U.SIGNED_OUT:
            self.invite()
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

    INVITED = "entrada/aviso_cuenta"

    def invite(self) -> None:
        """Quien trabaja con clave de licencia y sin sesión: una vez, un aviso que no bloquea, «Entra con tu cuenta»."""
        st = getattr(self.shell, "s", None)
        if st is None or self.card is not None or st.value(self.INVITED, False) in (True, "true"):
            return
        try:
            import license as LIC
            d = LIC._load()
            if not d.get("clave") or d.get("via") == "cuenta":
                return
        except Exception:  # noqa: BLE001
            return
        st.setValue(self.INVITED, True)
        b = self.ctl.enter_btn if not self.ctl.enter_btn.isHidden() else self.ctl.button
        self.card = Card(self.shell, b, "Entra con tu cuenta", "Tu licencia, tu nube y tus copias, contigo en cualquier "
                         "equipo. Tu clave de licencia sigue valiendo.",
                         [("Entrar", self.enter, True), ("Ahora no", None, False)])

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
        if task == "change":
            return self._people(r or (0, 0))
        if task in ("enter", "confirm") and self.wait is not None:
            d, self.wait = self.wait, None
            d.timer.stop()
            d.done(QDialog.Accepted if error is None else QDialog.Rejected)
        text = "" if isinstance(error, CP.Cancelled) else CU.AccountBox._text(task, r, error)
        if text:
            self._info("Tu cuenta", text)
        if task == "confirm":
            self.later = None
            return self._confirmed(r) if error is None else self._drop_stage(False)
        later, self.later = self.later, None
        if later is not None and task == "enter" and error is None:
            later()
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

"""La clave de este equipo (D-449/D-450, lámina Desbloqueo) sobre `storage.vault`: pedirla al abrir, crearla, el código de
recuperación, la clave olvidada y bloquear a mano o cuando se bloquea Windows.

**Pedir la clave al abrir y cifrar son dos cosas** (D-449/D-450): la clave se pide siempre que la carpeta de la persona
tenga una (`ready`), y se crea al entrar con la cuenta por primera vez en este equipo (`due`). Cifrar lo que ya hay sigue
apagado (`storage.vault.ENABLED`) hasta que se active con copia comprobada; mientras tanto los textos lo dicen (`sealed`):
la clave impide abrir PhootFlow, no que se miren los archivos desde Windows. La llave de datos que se crea ya es la que
cifrará después: no habrá que cambiar la clave. Sin cuenta configurada y sin clave, todo como antes.

- `at_start(cfg, opening)` desde `app.main`, antes del Shell (también al abrir un archivo con doble clic): True = seguir;
  False = no se ha abierto. Otra persona y la clave olvidada sin código: entrar con la cuenta en la ventana común
  (`account_sign_in`, `cuenta_entrar_ui`, D-466), en una carpeta de paso; la contraseña no se guarda.
- `install(ctl)` desde `usuario_ui.install`: `Lock` = «Bloquear» del menú, Windows bloqueado y el tiempo sin usarlo.
- `KeyDialog.create_for(...)`: crear la clave (lo llamará la activación).

Bloqueado: `Cover` tapa cada ventana (también las sueltas y las que salgan después) y el diálogo de la clave no se cierra sin
ella. Lo que se exporta o se copia sigue."""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import sys
import tempfile

from PySide6.QtCore import (QAbstractNativeEventFilter, QCoreApplication, QEvent, QMimeData, QObject, Qt, QTimer,
                            Signal)
from PySide6.QtGui import QColor, QGuiApplication, QPainter
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QStackedWidget,
                               QVBoxLayout, QWidget)

import cuenta_phootflow as CP
import cuenta_ui as CU
import theme as T
import usuario as U
import usuario_cuenta_ui as UC

CODE_PENDING = "codigo_pendiente"     # se creó un código y no se llegó a confirmar que se guardó: se da otro
AFTER_KEY = "security/lock_after"     # minutos sin usar el equipo; 0 = no
AFTER = (0, 5, 15, 30)
QSS = UC.QSS + f"""
QLineEdit#ukField {{ background: {T.SURFACE_2}; color: {T.TEXT_STRONG}; border: 1px solid {T.EDGE}; border-radius: 8px;
    padding: 9px 13px; font-size: 14px; }}
QLineEdit#ukField:focus {{ border: 1px solid {T.ACCENT}; }}
QLineEdit#ukField[warn="true"] {{ border: 1px solid {T.WARN}; }}
QLabel#ukCode {{ color: {T.TEXT_STRONG}; font-family: Consolas; font-size: 20px; font-weight: 600; background: transparent;
    border: 1px dashed {T.VIOLET}; border-radius: 9px; padding: 14px; }}
QLabel#ukWarn {{ color: {T.WARN}; font-size: 12.5px; background: transparent; }}
QLabel#ukOk {{ color: {T.OK}; font-size: 12.5px; background: transparent; }}
QCheckBox {{ color: {T.TEXT_SOFT}; font-size: 12.5px; background: transparent; }}
"""
_VAULTS: dict = {}
KEYFILE = "llave.json"
NOT_YET = ("Por ahora la clave solo impide abrir PhootFlow en este equipo: quien mire tus archivos desde Windows los "
           "puede ver.")


# ------------------------------------------------------------------ la llave de cada persona
def _keyfile_person(cfg_dir: str) -> str | None:
    """La persona con la que se creó la llave (va dentro de lo que la abre: hay que usar la misma)."""
    try:
        with open(os.path.join(cfg_dir, KEYFILE), encoding="utf-8") as f:
            p = json.load(f).get("person")
        return p if isinstance(p, str) else None
    except (OSError, ValueError, AttributeError):
        return None


def vault_of(cfg_dir: str, person: str | None = None):
    """La misma llave (abierta o cerrada) para todo el programa: la de `storage.vault.of`, que usa también la puerta."""
    from storage import people as PE
    from storage import vault as V
    k = os.path.normcase(os.path.abspath(cfg_dir))
    if k not in _VAULTS:
        v = V._open_vaults.get(k)
        if v is None:
            who = person if person is not None else _keyfile_person(cfg_dir)
            v = V.Vault(cfg_dir, who if who is not None else PE.current(cfg_dir) or "")
            with V._of_lock:
                v = V._open_vaults.setdefault(k, v)
        _VAULTS[k] = v
    return _VAULTS[k]


def ready(cfg_dir: str) -> bool:
    """¿Hay que pedir la clave de esta carpeta? Siempre que tenga una (esté o no cifrado lo de dentro). Sin archivo de
    llave no se importa ni `cryptography`."""
    return os.path.isfile(os.path.join(cfg_dir, KEYFILE))


def sealed(cfg_dir: str) -> bool:
    """¿Está ya cifrado lo de esta carpeta? Hasta entonces los textos no dicen que la clave guarde los archivos."""
    if not os.path.isfile(os.path.join(cfg_dir, "cifrado.json")):
        return False
    from storage import vault as V
    return V.ENABLED


def account_of(cfg_dir: str):
    """La cuenta de esta carpeta (se cambia en las pruebas)."""
    return CP.Account(cfg_dir)


def due(cfg_dir: str, account=None) -> bool:
    """¿Hay que crear la clave al abrir? Sin clave todavía, con la cuenta configurada y una sesión en este equipo. Sin
    conexión también: solo mira lo guardado."""
    if ready(cfg_dir):
        return False
    try:
        acc = account if account is not None else account_of(cfg_dir)
        return acc.enabled() and acc.status() == CP.SIGNED_IN
    except Exception:  # noqa: BLE001 - una cuenta ilegible no deja a nadie fuera
        return False


def remembered_text(until: float) -> str:
    import datetime
    t = datetime.datetime.fromtimestamp(until)
    months = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
              "noviembre", "diciembre")
    return f"{t.day} de {months[t.month - 1]}"


def people_here(cfg_dir: str) -> int:
    try:
        from storage import people as PE
        return len(PE.people(cfg_dir))
    except Exception:  # noqa: BLE001
        return 1


def may_remember(cfg_dir: str, account=None) -> bool:
    """¿Se puede recordar la clave en este equipo (D-464)? No con más de una persona (comparten la sesión de Windows) ni
    sin sesión de la cuenta (salió, o se cerró desde la web). Si no, lo recordado se olvida ya."""
    ok = people_here(cfg_dir) <= 1
    if ok and account is not None:
        try:
            ok = not account.enabled() or account.status() == CP.SIGNED_IN
        except Exception:  # noqa: BLE001
            ok = False
    if not ok and ready(cfg_dir):
        vault_of(cfg_dir).forget()
    return ok


def hello_here() -> bool:
    try:
        from storage import vault as V
        return V.HELLO.available()
    except Exception:  # noqa: BLE001
        return False


def _mark(cfg_dir: str, on: bool) -> None:
    p = os.path.join(cfg_dir, CODE_PENDING)
    if on:
        with open(p, "w", encoding="utf-8"):
            pass
    elif os.path.exists(p):
        os.remove(p)


def code_page(code: str, name: str, closed: bool = False) -> str:
    """Lo que se imprime o se guarda. `closed` = el trabajo ya está cifrado con esta llave."""
    why = (" Sin la clave y sin este código nadie puede abrir tu trabajo, tampoco nosotros." if closed else "")
    return (f"PhootFlow · código de recuperación{' de ' + name if name else ''}\n\n{code}\n\n"
            f"Sirve para entrar si olvidas tu clave en este equipo.{why}\nGuárdalo fuera de este PC: en papel o en el "
            "móvil. No se lo des a nadie.\n")


# ------------------------------------------------------------------ el diálogo
def _head(name: str, offline: bool) -> QWidget:
    import usuario_ui as UU
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(12)
    h.addWidget(UU.Avatar(next((c.upper() for c in name if c.isalnum()), ""), 44))
    h.addWidget(UC._label(name or "PhootFlow", "usBig"), 1)
    return w


def _field(name: str, hidden: bool = True) -> QLineEdit:
    e = QLineEdit()
    e.setObjectName("ukField")
    e.setAccessibleName(name)
    if hidden:
        e.setEchoMode(QLineEdit.Password)
    return e


class KeyDialog(QDialog):
    """Una página cada vez: unlock, create, code, forgot y lost. Se acepta solo con la llave abierta. `locked` = no se puede
    cerrar (bloqueado con PhootFlow abierto)."""
    other = Signal(str)             # se ha elegido a otra persona (al abrir); "" = otra, que entra con su cuenta
    leave = Signal(str)             # sin clave aún: "out" = salir de la cuenta, "license" = la clave de licencia

    def __init__(self, vault, name: str = "", *, people=(), locked: bool = False, opening: bool = False,
                 offline: bool = False, page: str = "unlock", parent=None, account=None, first: bool = False,
                 remember: bool = False):
        super().__init__(parent)
        from storage import vault as V
        self.V, self.vault, self.name, self.locked = V, vault, name, locked
        self.offline, self.account, self.first = offline, account, first
        self.remember = remember                   # escrita bien: se recuerda en este equipo (D-464)
        self.closed = sealed(vault.folder)
        self.web = bool(account is not None and account.enabled())
        self.busy, self.code = False, ""
        self.bridge = UC._Bridge()
        self.bridge.done.connect(self._done)
        self.setWindowTitle("PhootFlow")
        self.setStyleSheet(QSS)
        self.setFixedWidth(520)
        if locked:
            self.setWindowFlag(Qt.WindowCloseButtonHint, False)
        root = QVBoxLayout(self)
        root.setContentsMargins(34, 28, 34, 24)
        self.stack = QStackedWidget()
        root.addWidget(self.stack)
        self.pages = {}
        for key, w in (("unlock", self._unlock_page(people, opening)), ("create", self._create_page()),
                       ("code", self._code_page()), ("forgot", self._forgot_page()), ("lost", self._lost_page())):
            self.pages[key] = w
            self.stack.addWidget(w)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.show_page(page)
        self._tick()

    @classmethod
    def create_for(cls, vault, name: str = "", parent=None) -> "KeyDialog":
        return cls(vault, name, page="create", parent=parent)

    def show_page(self, key: str) -> None:
        self.page = key
        self.stack.setCurrentWidget(self.pages[key])
        f = {"unlock": self.f_key, "create": self.f_new, "code": self.f_tail, "forgot": self.f_code}.get(key)
        if f is not None:
            f.setFocus()
        for b, k in ((self.b_open, "unlock"), (self.b_next, "create"), (self.b_saved, "code"), (self.b_code, "forgot")):
            b.setDefault(k == key)
        self.adjustSize()

    @staticmethod
    def _box() -> tuple[QWidget, QVBoxLayout]:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(11)
        return w, v

    @staticmethod
    def _line(v, *ws) -> None:
        h = QHBoxLayout()
        h.setSpacing(10)
        for w in ws:
            h.addWidget(w)
        h.addStretch(1)
        v.addLayout(h)

    # ---- abrir
    def _unlock_page(self, people, opening: bool) -> QWidget:
        w, v = self._box()
        self.cards = []
        if len(people) > 1:
            self.t_unlock = UC._label("¿Quién eres?", "usBig")
            v.addWidget(self.t_unlock)
            h = QHBoxLayout()
            h.setSpacing(12)
            for i, p in enumerate(people[:3]):
                c = UC.Person(p["id"], p["name"], "La última vez" if i == 0 else U.when(p["last"]))
                c.setFixedSize(142, 140)
                c.setChecked(i == 0)
                if i:
                    c.clicked.connect(lambda _=False, k=p["id"]: self.other.emit(k))
                h.addWidget(c)
                self.cards.append(c)
            h.addStretch(1)
            v.addLayout(h)
        else:
            v.addWidget(_head(self.name, self.offline))
        if opening:
            v.addWidget(UC._label("Después se abrirá el archivo que has pulsado.", "usBody"))
        v.addWidget(UC._label("Clave de este equipo", "usBody"))
        self.f_key = _field("Clave de este equipo")
        v.addWidget(self.f_key)
        self.m_key = UC._label("", "ukWarn")
        self.m_key.hide()
        v.addWidget(self.m_key)
        self.m_safe = UC._label("Nunca se borra nada por fallar.", "ukOk")
        self.m_safe.hide()
        v.addWidget(self.m_safe)
        self.b_open = UC._primary("Abrir")
        self.b_open.clicked.connect(self.open_with_key)
        self.b_hello = CU._button("Usar Windows Hello")
        self.b_hello.clicked.connect(self.open_with_hello)
        self.b_hello.setVisible(self.vault.exists() and self.vault.has_hello())
        self._line(v, self.b_open, self.b_hello)
        self.b_forgot = CU._button("He olvidado mi clave", "cuLink")
        self.b_forgot.clicked.connect(lambda: self.show_page("forgot"))
        self._line(v, self.b_forgot)
        if self.web:
            self.b_someone = CU._button("Otra persona…", "cuLink")
            self.b_someone.setToolTip("Entra con su cuenta")
            self.b_someone.clicked.connect(lambda: self.other.emit(""))
            self._line(v, self.b_someone)
        if self.offline:
            v.addWidget(UC._label("Sin internet se abre igual: la clave se comprueba en este equipo.", "usBody"))
        v.addStretch(1)
        return w

    def _go(self, task: str, fn) -> None:
        """En un hilo: comprobar la clave tarda a propósito, y Windows Hello espera a la persona."""
        if not self.busy:
            self.busy = True
            self._tick()
            self.bridge.run(task, fn)

    def open_with_key(self) -> None:
        text = self.f_key.text()
        if text:
            self._go("key", lambda: self.vault.unlock(text))

    def open_with_hello(self) -> None:
        self._go("hello", self.vault.unlock_with_hello)

    def _tick(self) -> None:
        s = self.vault.wait() if self.vault.exists() else 0
        can = s <= 0 and not self.busy
        for b in (self.b_open, self.b_code, self.b_hello):
            b.setEnabled(can)
        self.b_next.setEnabled(not self.busy)
        if s > 0:
            text = f"Espera {int(s + .999)} s antes de volver a probar."
            self._say(self.m_key, self.f_key, text)
            self._say(self.m_code, self.f_code, text)
            self.timer.start(500)
        elif self.timer.isActive():
            self.timer.stop()
            self._say(self.m_key, self.f_key, "Ya puedes probar otra vez.")
            self._say(self.m_code, self.f_code, "Ya puedes probar otra vez.")

    def _say(self, label: QLabel, field: QLineEdit, text: str) -> None:
        label.setText(text)
        label.setVisible(bool(text))
        if field.property("warn") != bool(text):
            field.setProperty("warn", bool(text))
            field.style().polish(field)
        if label is self.m_key:
            self.m_safe.setVisible(bool(text))
        self.adjustSize()

    # ---- crear
    def _create_page(self) -> QWidget:
        w, v = self._box()
        v.addWidget(UC._label("Crea tu clave", "usBig"))
        v.addWidget(UC._label("Es solo para este equipo. No es la contraseña de tu cuenta.", "usBody"))
        if self.first:
            v.addWidget(UC._label("Desde ahora PhootFlow te la pedirá cada vez que lo abras aquí, también sin internet.",
                                  "usBody"))
        if not self.closed:
            v.addWidget(UC._label(NOT_YET, "cuFaint"))
        v.addWidget(UC._label(f"Clave nueva · {self.V.MIN_PASSWORD} letras o números, o más", "usBody"))
        self.f_new = _field("Clave nueva")
        v.addWidget(self.f_new)
        v.addWidget(UC._label("Otra vez", "usBody"))
        self.f_again = _field("Clave nueva, otra vez")
        v.addWidget(self.f_again)
        self.c_hello = QCheckBox("Abrir también con Windows Hello (cara, huella o PIN)")
        self.c_hello.setVisible(False)
        v.addWidget(self.c_hello)
        self.m_new = UC._label("", "ukWarn")
        self.m_new.hide()
        v.addWidget(self.m_new)
        self.b_next = UC._primary("Siguiente")
        self.b_next.clicked.connect(self.create_key)
        self._line(v, self.b_next)
        if self.first:
            self.b_out = CU._button("Salir de mi cuenta", "cuLink")
            self.b_out.clicked.connect(lambda: self._leave("out"))
            self.b_license = CU._button("Tengo una clave de licencia", "cuLink")
            self.b_license.clicked.connect(lambda: self._leave("license"))
            self._line(v, self.b_out, self.b_license)
        v.addStretch(1)
        self.bridge.run("hello?", hello_here)          # preguntar a Windows puede tardar
        return w

    def create_key(self) -> None:
        a, b = self.f_new.text(), self.f_again.text()
        if len(a) < self.V.MIN_PASSWORD:
            return self._say(self.m_new, self.f_new, f"La clave necesita {self.V.MIN_PASSWORD} letras o números, o más.")
        if a != b:
            return self._say(self.m_new, self.f_again, "Las dos claves no son iguales.")
        self._say(self.m_new, self.f_new, "")
        hello = self.c_hello.isVisibleTo(self) and self.c_hello.isChecked()

        def go():
            v = self.vault
            _mark(v.folder, True)
            if v.exists():                              # clave olvidada: ya se ha entrado con el código
                v.change_password(a)
                code = v.new_recovery_code()
            else:
                code = v.create(a)
            why = ""
            if hello and not v.has_hello():
                try:
                    v.add_hello()
                except self.V.Cancelled:
                    why = "Has cerrado Windows Hello: por ahora se abre solo con tu clave."
                except Exception:  # noqa: BLE001 - la clave ya está puesta: Hello es un extra
                    why = "Windows Hello no ha respondido: por ahora se abre solo con tu clave."
            return code, why
        self._go("create", go)

    def _leave(self, how: str) -> None:
        if not self.busy:
            self.leave.emit(how)
            QDialog.reject(self)

    # ---- el código
    def _code_page(self) -> QWidget:
        w, v = self._box()
        v.addWidget(UC._label("Guarda este código", "usBig"))
        v.addWidget(UC._label("Sin tu clave y sin este código, nadie puede abrir tu trabajo. Nosotros tampoco." if self.closed
                              else "Te deja entrar si olvidas tu clave. Más adelante también será la forma de recuperar tu "
                              "trabajo, así que guárdalo bien.", "ukWarn"))
        self.l_code = UC._label("", "ukCode")
        self.l_code.setAlignment(Qt.AlignCenter)
        v.addWidget(self.l_code)
        self.b_print, self.b_file, self.b_copy = (CU._button(t) for t in ("Imprimir", "Guardar…", "Copiar"))
        self.b_print.clicked.connect(self.print_code)
        self.b_file.clicked.connect(self.save_code)
        self.b_copy.clicked.connect(self.copy_code)
        self._line(v, self.b_print, self.b_file, self.b_copy)
        self.m_note = UC._label("", "usBody")
        self.m_note.hide()
        v.addWidget(self.m_note)
        v.addWidget(UC._label("Escribe las cuatro últimas letras para seguir", "usBody"))
        self.f_tail = _field("Las cuatro últimas letras del código", False)
        self.f_tail.setMaxLength(4)
        self.f_tail.setFixedWidth(130)
        self.m_tail = UC._label("", "ukWarn")
        self.m_tail.hide()
        v.addWidget(self.f_tail)
        v.addWidget(self.m_tail)
        self.b_saved = UC._primary("Ya lo he guardado")
        self.b_saved.clicked.connect(self.code_saved)
        self._line(v, self.b_saved)
        v.addWidget(UC._label("No lo dejes solo en este PC: en papel o en el móvil.", "usBody"))
        return w

    def show_code(self, code: str, note: str = "") -> None:
        self.code = code
        g = code.split("-")
        self.l_code.setText("-".join(g[:3]) + "\n" + "-".join(g[3:]))
        self.note(note)
        self.show_page("code")

    def note(self, text: str) -> None:
        self.m_note.setText(text)
        self.m_note.setVisible(bool(text))
        self.adjustSize()

    def copy_code(self) -> None:
        """Sin que se quede en el historial del portapapeles de Windows ni se copie a otros equipos."""
        m = QMimeData()
        m.setText(self.code)
        for k in ("ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory", "CanUploadToCloudClipboard"):
            m.setData(f'application/x-qt-windows-mime;value="{k}"', b"\0\0\0\0")
        QGuiApplication.clipboard().setMimeData(m)
        self.note("Copiado. Pégalo en un sitio que no sea solo este PC.")

    def _ask_file(self) -> str:
        from PySide6.QtWidgets import QFileDialog
        return QFileDialog.getSaveFileName(self, "Guardar el código", "Código de PhootFlow.txt", "Texto (*.txt)")[0]

    def save_code(self) -> None:
        p = self._ask_file()
        if not p:
            return
        try:
            with open(p, "w", encoding="utf-8-sig") as f:
                f.write(code_page(self.code, self.name, self.closed))
            self.note("Guardado. Si está en este PC, llévalo también a otro sitio.")
        except OSError:
            self.note("No se ha podido guardar ahí. Elige otro sitio, imprímelo o apúntalo.")

    def print_code(self) -> None:
        from PySide6.QtGui import QTextDocument
        from PySide6.QtPrintSupport import QPrintDialog, QPrinter
        pr = QPrinter()
        if QPrintDialog(pr, self).exec() == QDialog.Accepted:
            d = QTextDocument()
            d.setPlainText(code_page(self.code, self.name, self.closed))
            d.print_(pr)
            self.note("Enviado a la impresora. Comprueba que ha salido bien antes de seguir.")

    def code_saved(self) -> None:
        if not self.V.confirm_tail(self.code, self.f_tail.text()):
            return self._say(self.m_tail, self.f_tail, "No coinciden con las del código. Míralo otra vez.")
        _mark(self.vault.folder, False)
        self.code = ""
        self.l_code.clear()
        self._finish()

    # ---- olvidada
    def _forgot_page(self) -> QWidget:
        w, v = self._box()
        v.addWidget(UC._label("Entra con tu código", "usBig"))
        v.addWidget(UC._label("El que guardaste al crear la clave.", "usBody"))
        self.f_code = _field("Código de recuperación", False)
        self.f_code.setPlaceholderText("XXXX-XXXX-…")
        v.addWidget(self.f_code)
        self.m_code = UC._label("", "ukWarn")
        self.m_code.hide()
        v.addWidget(self.m_code)
        self.b_code = UC._primary("Seguir")
        self.b_code.clicked.connect(self.open_with_code)
        back = CU._button("Volver", "cuLink")
        back.clicked.connect(lambda: self.show_page("unlock"))
        self.b_lost = CU._button("Tampoco tengo el código", "cuLink")
        self.b_lost.clicked.connect(lambda: self.show_page("lost"))
        self._line(v, self.b_code, back, self.b_lost)
        v.addWidget(UC._label("Después creas otra clave y te damos un código nuevo. El viejo deja de valer. Tu trabajo sigue "
                              "igual.", "usBody"))
        self.b_web = CU._button("Entrar con mi cuenta")
        self.b_web.clicked.connect(self.forgot_with_account)
        self.m_web = UC._label("", "ukWarn")
        self.m_web.hide()
        self.can_web = self.web and self.vault.can_reset()
        if self.can_web:
            v.addWidget(UC._label("¿Sin el código? Entra con el correo y la contraseña de tu cuenta. Necesita internet.",
                                  "usBody"))
            self._line(v, self.b_web)
            v.addWidget(self.m_web)
        v.addStretch(1)
        return w

    def forgot_with_account(self) -> None:
        """Clave olvidada: la persona entra con su cuenta. Si es la dueña de esta clave, se aparta la vieja (nunca se
        borra) y crea otra. Solo sin nada cifrado: con lo cifrado, el código."""
        if self.busy or not self.can_web:
            return
        mine = self.account.person() if self.account is not None else None
        got = account_sign_in(self, self.account, "Entra con tu cuenta", mine.email if mine else "")
        if got is None:
            return
        acc, p = got
        drop_stage(acc)
        if not same_person(self.vault, p, self.account):
            return self._say(self.m_web, self.f_code, "Ha entrado otra cuenta, no la de esta clave. Entra con la tuya.")
        try:
            self.vault.reset()
        except self.V.VaultError as e:
            return self._say(self.m_web, self.f_code, str(e) + ".")
        self._say(self.m_web, self.f_code, "")
        _mark(self.vault.folder, False)
        self.show_page("create")

    def open_with_code(self) -> None:
        text = self.f_code.text().strip()
        if text:
            self._go("code", lambda: self.vault.unlock_with_code(text))

    def _lost_page(self) -> QWidget:
        w, v = self._box()
        if not self.closed:
            v.addWidget(UC._label("Puedes crear otra clave", "usBig"))
            v.addWidget(UC._label("Entra con tu cuenta y crea una clave nueva. Tu trabajo sigue como está."
                                  if self.web else "Sin el código y sin cuenta, esta clave no se puede cambiar desde "
                                  "PhootFlow. Tu trabajo sigue como está en su carpeta.", "usBody"))
            back = CU._button("Volver", "cuLink")
            back.clicked.connect(lambda: self.show_page("forgot"))
            self._line(v, back)
            v.addStretch(1)
            return w
        v.addWidget(UC._label("No se puede abrir", "usBig"))
        v.addWidget(UC._label("Lo que está cifrado en este equipo no lo puede abrir nadie.", "usBody"))
        v.addWidget(UC._label("✓ Lo que esté en tu nube se puede volver a traer.", "ukOk"))
        v.addWidget(UC._label("✓ Tus fotos originales siguen en su carpeta.", "ukOk"))
        v.addWidget(UC._label("Lo que solo estaba aquí no se recupera, pero no se borra, por si aparece el código.", "ukWarn"))
        back = CU._button("Volver", "cuLink")
        back.clicked.connect(lambda: self.show_page("forgot"))
        self._line(v, back)
        v.addStretch(1)
        return w

    # ---- respuestas
    def _done(self, task: str, r, error) -> None:
        if task == "hello?":
            self.c_hello.setVisible(bool(r))
            self.c_hello.setChecked(bool(r))
            return
        self.busy = False
        if task == "create":
            if error is not None:
                self._say(self.m_new, self.f_new, str(error) if isinstance(error, self.V.VaultError)
                          else "No se ha podido guardar la clave. Inténtalo otra vez.")
            else:
                self.f_new.clear()
                self.f_again.clear()
                self.show_code(*r)
            return self._tick()
        if error is None:
            self.f_key.clear()
            self.f_code.clear()
            if task == "code":
                self._tick()
                return self.show_page("create")
            if os.path.exists(os.path.join(self.vault.folder, CODE_PENDING)):
                return self._go("again", self.vault.new_recovery_code) if task != "again" else self.show_code(
                    r, "La otra vez no llegaste a guardar tu código. Este es nuevo; el anterior ya no vale.")
            return self._finish()
        label, field = (self.m_code, self.f_code) if task == "code" else (self.m_key, self.f_key)
        if isinstance(error, self.V.Cancelled):
            text = ""
        elif isinstance(error, self.V.WrongKey) and task == "key":
            text = "Esa no es tu clave. Prueba otra vez. Tras cinco fallos hay que esperar 30 segundos, y cada vez un poco más."
        elif isinstance(error, self.V.WrongKey) and task == "code":
            text = "Ese no es tu código. Míralo otra vez: son seis grupos de cuatro."
        elif isinstance(error, self.V.VaultError):
            text = str(error) + "."
        else:
            text = "No se ha podido comprobar. Inténtalo otra vez."
        self._say(label, field, text)
        field.selectAll()
        field.setFocus()
        self._tick()

    def _finish(self) -> None:
        self.locked = False
        if self.remember and self.vault.unlocked:
            self.vault.remember()
        self.accept()

    def reject(self) -> None:
        """Ni Esc ni la × abren nada; con la llave ya abierta y el código sin confirmar, tampoco se sigue."""
        if self.locked or self.busy:
            return
        if self.vault.unlocked:
            self.vault.lock()
        super().reject()

    def closeEvent(self, e):
        if self.locked or self.busy:
            return e.ignore()
        super().closeEvent(e)


# ------------------------------------------------------------------ al abrir
def _offline() -> bool:
    try:
        from PySide6.QtNetwork import QNetworkInformation as N
        N.loadBackendByFeatures(N.Feature.Reachability)
        return N.instance() is not None and N.instance().reachability() == N.Reachability.Disconnected
    except Exception:  # noqa: BLE001
        return False


def account_sign_in(parent, account, title: str = "Entra con tu cuenta", email: str = ""):
    """Entrar con la cuenta (correo y contraseña, D-466) en una carpeta de paso: la sesión de ahora no se toca.
    (cuenta de paso, persona) o None si se cierra."""
    import cuenta_entrar_ui as CE
    from storage import home as H
    base = os.path.join(H.base(), H.USERS_DIR)
    os.makedirs(base, exist_ok=True)
    stage = tempfile.mkdtemp(prefix=".entrando-", dir=base)
    acc = CE.staged(account, stage)
    p = CE.ask(parent, acc, title=title, email=email)
    if p is None:
        shutil.rmtree(stage, ignore_errors=True)
        return None
    return acc, p


def drop_stage(acc, close: bool = True) -> None:
    """Fuera la carpeta de paso; la sesión que no se va a usar se cierra también en el servidor (en un hilo)."""
    import threading

    def go():
        try:
            if close:
                acc.sign_out(_quiet=True)
        except Exception:  # noqa: BLE001
            pass
        finally:
            shutil.rmtree(acc.cfg_dir, ignore_errors=True)
    threading.Thread(target=go, daemon=True, name="clave-paso").start()


def same_person(vault, p, account) -> bool:
    """¿La persona que ha entrado es la dueña de esta llave?"""
    from storage import home as H
    want = vault.person
    if not want:
        mine = account.person() if account is not None else None
        want = mine.id if mine is not None else ""
    return bool(want) and H._safe(p.id) == H._safe(want)


def _someone_else(cfg_dir: str, acc, relaunch) -> bool | None:
    """«Otra persona»: entra con su cuenta; su carpeta queda puesta con su sesión y PhootFlow se abre otra vez (le pedirá
    su clave, o crearla). None = cancelado o ha entrado quien ya está: se vuelve a la clave."""
    from storage import home as H
    from storage import people as PE
    got = account_sign_in(None, acc, "¿Quién va a trabajar?", "")
    if got is None:
        return None
    stage, p = got
    uid, name = H._safe(p.id), p.name or p.email.split("@")[0]
    if uid == PE.current(cfg_dir) or (not PE.current(cfg_dir) and same_person(vault_of(cfg_dir), p, acc)):
        drop_stage(stage)
        return None
    root = PE.switch(cfg_dir, uid, name)
    os.makedirs(root, exist_ok=True)
    src, dst = os.path.join(stage.cfg_dir, CP.SECRET), os.path.join(root, CP.SECRET)
    try:
        old = CP.Account(root, acc.server)
        old.tells = False
        if old.status() == CP.SIGNED_IN:
            old.sign_out(_quiet=True)                  # un equipo, una sesión por persona
        os.replace(src, dst)
    finally:
        shutil.rmtree(stage.cfg_dir, ignore_errors=True)
    (relaunch or UC.relaunch)()
    return False


def _license_key() -> bool:
    import license as LIC
    A, _ = LIC._dialog_classes()
    d = A(LIC.Estado(False, "sin_licencia", "Escribe tu clave de activación para empezar."))
    try:
        d.hide_account()
    except Exception:  # noqa: BLE001
        pass
    return d.exec() == QDialog.Accepted and LIC.evaluate().ok


def _who(cfg_dir: str, acc) -> str:
    from storage import people as PE
    cur = PE.current(cfg_dir)
    name = next((p["name"] for p in PE.people(cfg_dir) if p["id"] == cur), "")
    if not name and acc is not None:
        p = acc.person()
        name = (p.name or p.email.split("@")[0]) if p is not None else ""
    return name


entered_remembered: str | None = None       # carpeta que se abrió con la clave recordada (para avisar una vez)


def at_start(cfg_dir: str, opening: bool = False, relaunch=None, account=None) -> bool:
    """Antes de crear la ventana. True = seguir (sin clave que pedir, o con ella abierta). Al elegir a otra persona se deja
    puesta su carpeta y PhootFlow se abre otra vez, que pedirá la de ella. Sin clave y con sesión de la cuenta: crearla."""
    try:
        acc = account if account is not None else account_of(cfg_dir)
    except Exception:  # noqa: BLE001
        acc = None
    if ready(cfg_dir):
        if may_remember(cfg_dir, acc) and vault_of(cfg_dir).unlock_remembered():
            global entered_remembered
            entered_remembered = cfg_dir           # la ventana dirá quién ha entrado (Lock.welcome)
            return True
        return _ask_key(cfg_dir, opening, relaunch, acc)
    if acc is not None and due(cfg_dir, acc):
        return _new_key(cfg_dir, opening, relaunch, acc)
    return True


def _ask_key(cfg_dir: str, opening: bool, relaunch, acc) -> bool:
    from storage import home as H
    from storage import people as PE
    while True:
        cur = PE.current(cfg_dir)
        with_key = [p for p in PE.people(cfg_dir) if p["id"] == cur or ready(H.user_root(uid=p["id"]))]
        with_key.sort(key=lambda p: p["id"] != cur)
        d = KeyDialog(vault_of(cfg_dir), _who(cfg_dir, acc), people=with_key, opening=opening, offline=_offline(),
                      account=acc, remember=may_remember(cfg_dir, acc))
        chosen = []
        d.other.connect(lambda uid, d=d: (chosen.append(uid), QDialog.reject(d)))
        if d.exec() == QDialog.Accepted:
            return True
        if not chosen:
            return False
        if chosen[0]:
            if ready(H.user_root(uid=chosen[0])):
                vault_of(H.user_root(uid=chosen[0])).forget()     # al cambiar de persona, siempre su clave
            PE.switch(cfg_dir, chosen[0])
            (relaunch or UC.relaunch)()
            return False
        r = _someone_else(cfg_dir, acc, relaunch)
        if r is not None:
            return r


def _new_key(cfg_dir: str, opening: bool, relaunch, acc) -> bool:
    """Primera vez con la cuenta en este equipo: crear la clave. Cerrar = no se entra; «Salir de mi cuenta» y «Tengo una
    clave de licencia» siempre dejan salir de aquí, para que un fallo del servidor no deje a nadie fuera (D-448)."""
    while True:
        d = KeyDialog(vault_of(cfg_dir), _who(cfg_dir, acc), page="create", opening=opening, offline=_offline(),
                      account=acc, first=True, remember=may_remember(cfg_dir, acc))
        left = []
        d.leave.connect(left.append)
        if d.exec() == QDialog.Accepted:
            return True
        if not left:
            return False
        if left[0] == "license" and not _license_key():
            continue
        try:
            acc.sign_out()                             # borra lo de este equipo aunque no haya conexión
        except Exception:  # noqa: BLE001
            pass
        if left[0] == "license":
            return True
        import license as LIC
        if not LIC.ensure():
            return False
        return at_start(cfg_dir, opening, relaunch, account_of(cfg_dir))


# ------------------------------------------------------------------ bloquear
class Cover(QWidget):
    """Tapa una ventana entera por dentro: no se ve ni se toca lo que hay."""

    def __init__(self, window: QWidget):
        super().__init__(window)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.title = window.windowTitle()                 # el título puede llevar el nombre de un cliente
        window.setWindowTitle("PhootFlow")
        window.installEventFilter(self)
        self.setGeometry(window.rect())
        self.show()
        self.raise_()

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T.BG))
        p.setPen(QColor(T.MUTED))
        p.drawText(self.rect(), Qt.AlignCenter, "PhootFlow está bloqueado")
        p.end()

    def eventFilter(self, o, e):
        if e.type() == QEvent.Resize:
            self.setGeometry(o.rect())
        elif e.type() == QEvent.ChildAdded:
            QTimer.singleShot(0, self, self.raise_)
        return False

    def remove(self) -> None:
        w = self.parentWidget()
        w.removeEventFilter(self)
        if w.windowTitle() == "PhootFlow":
            w.setWindowTitle(self.title)
        self.hide()
        self.deleteLater()


class _Session(QAbstractNativeEventFilter):
    """Windows avisa a la ventana cuando se bloquea la sesión (Win+L)."""
    CHANGE, LOCKED = 0x02B1, 7

    def __init__(self, hwnd: int, fn):
        super().__init__()
        self.hwnd, self.fn = hwnd, fn
        self.on = bool(ctypes.windll.wtsapi32.WTSRegisterSessionNotification(ctypes.c_void_p(hwnd), 0))

    def nativeEventFilter(self, kind, message):
        try:
            from ctypes import wintypes
            m = wintypes.MSG.from_address(int(message))
            if m.message == self.CHANGE and m.wParam == self.LOCKED:
                self.fn()
        except Exception:  # noqa: BLE001 - nunca frena los avisos de Windows
            pass
        return False, 0

    def stop(self) -> None:
        if self.on:
            self.on = False
            ctypes.windll.wtsapi32.WTSUnRegisterSessionNotification(ctypes.c_void_p(self.hwnd))


def idle_seconds() -> float:
    """Cuánto hace que nadie toca el ratón ni el teclado de este equipo."""
    if sys.platform != "win32":
        return 0.0

    class Info(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint), ("time", ctypes.c_uint)]
    i = Info(ctypes.sizeof(Info), 0)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(i)):
        return 0.0
    return ((ctypes.windll.kernel32.GetTickCount() - i.time) & 0xFFFFFFFF) / 1000


class Lock(QObject):
    """«Bloquear» y el bloqueo solo. `entries()` = lo que añade al menú."""

    def __init__(self, ctl):
        super().__init__(ctl)
        self.ctl, self.shell = ctl, ctl.shell
        self.covers: list[Cover] = []
        self.dialog: KeyDialog | None = None
        self.locked = False
        self.idle = idle_seconds
        self.session = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.check)
        self.timer.start(20_000)
        self.card = None
        QTimer.singleShot(0, self, self._listen)

    def welcome(self) -> None:
        """Abierto con la clave recordada: un aviso que no bloquea dice quién ha entrado y hasta cuándo."""
        global entered_remembered
        if entered_remembered != self.ctl.cfg:
            return
        entered_remembered = None
        until = vault_of(self.ctl.cfg).remembered_until()
        if until is None:
            return
        who = self.ctl.snap.name or "tú"
        try:
            self.card = UC.Card(self.shell, self.ctl.button, f"Has entrado como {who}",
                                f"Este equipo recuerda tu clave hasta el {remembered_text(until)}. Si no eres {who}, "
                                "pulsa «Bloquear».", [("Bloquear", self.lock, False), ("Vale", None, True)])
        except Exception:  # noqa: BLE001 - el aviso no debe impedir trabajar
            self.card = None

    def gone(self) -> None:
        """La sesión de la cuenta ya no está (salió, o se cerró desde la web): la clave se pedirá la próxima vez."""
        if ready(self.ctl.cfg):
            vault_of(self.ctl.cfg).forget()

    def _listen(self) -> None:
        """Solo si hay llave: sin ella no se escucha nada."""
        if self.session is None and sys.platform == "win32" and QGuiApplication.platformName() == "windows" \
                and ready(self.ctl.cfg):
            self.session = _Session(int(self.shell.winId()), lambda: QTimer.singleShot(0, self, self.windows_locked))
            QCoreApplication.instance().installNativeEventFilter(self.session)
            QCoreApplication.instance().aboutToQuit.connect(self.session.stop)

    def check(self) -> None:
        self._listen()
        if self.ctl.snap.account in (U.SIGNED_OUT, U.REVOKED):
            self.gone()
        try:
            after = int(self.shell.s.value(AFTER_KEY, 0) or 0)
        except (TypeError, ValueError):
            after = 0
        if after in AFTER[1:] and self.idle() >= after * 60:
            self.lock(forget=False)

    def entries(self) -> list[tuple[str, str]]:
        return [("lock", "Bloquear")] if ready(self.ctl.cfg) else []

    def windows_locked(self) -> None:
        """Windows se ha bloqueado (D-450). Con la clave recordada y en plazo no se pide: al volver ya se ha escrito la
        de Windows, y al abrir PhootFlow entraría solo igual. Sin recordar (o con varias personas), se pide."""
        if may_remember(self.ctl.cfg, self.ctl.account.acc if self.ctl.account is not None else None) \
                and vault_of(self.ctl.cfg).remembered_until() is not None:
            return
        self.lock(forget=False)

    def lock(self, forget: bool = True) -> None:
        """«Bloquear» (y el tiempo sin usarlo, con `forget=False`). «Bloquear» olvida además la clave recordada."""
        if self.locked or not ready(self.ctl.cfg):
            return
        if forget:
            vault_of(self.ctl.cfg).forget()
        self.locked = True
        for w in QApplication.topLevelWidgets():
            self._cover(w)
        vault_of(self.ctl.cfg).lock()
        QApplication.instance().installEventFilter(self)
        self._ask()

    def _cover(self, w) -> None:
        if w is self.dialog or not w.isVisible() or not w.isWindow() or any(c.parentWidget() is w for c in self.covers):
            return
        if w.windowType() in (Qt.Popup, Qt.ToolTip):
            w.close()
        else:
            self.covers.append(Cover(w))

    def _ask(self) -> None:
        """La clave va siempre encima de lo último que se haya abierto: si no, un aviso que sale solo no dejaría entrar."""
        old, self.dialog = self.dialog, None
        if old is not None:
            if old.busy or old.page != "unlock":              # a medias: no se le quita de las manos
                self.dialog = old
                return
            old.locked = False
            old.finished.disconnect()
            old.done(QDialog.Rejected)
            old.deleteLater()
        acc = self.ctl.account.acc if self.ctl.account is not None else None
        d = self.dialog = KeyDialog(vault_of(self.ctl.cfg), self.ctl.snap.name, locked=True, offline=self.ctl.offline,
                                    parent=QApplication.activeModalWidget() or self.shell,
                                    remember=may_remember(self.ctl.cfg, acc))
        d.setWindowModality(Qt.ApplicationModal)
        d.finished.connect(lambda _r: self._opened())
        d.show()
        d.activateWindow()

    def eventFilter(self, o, e):
        if e.type() == QEvent.Show and self.locked and isinstance(o, QWidget) and o.isWindow() and o is not self.dialog \
                and not (self.dialog is not None and self.dialog.isAncestorOf(o)):
            QTimer.singleShot(0, self, lambda: self._new_window(o))
        return False

    def _new_window(self, w) -> None:
        try:
            if not self.locked or w is self.dialog or w.parentWidget() is self.dialog:
                return
            self._cover(w)
            if w.isModal() and w.isVisible():
                self._ask()
        except RuntimeError:                                  # ya se ha ido
            pass

    def _opened(self) -> None:
        if not vault_of(self.ctl.cfg).unlocked:
            self.dialog = None
            return self._ask()
        self.locked = False
        QApplication.instance().removeEventFilter(self)
        for c in self.covers:
            try:
                c.remove()
            except RuntimeError:
                pass
        self.covers = []
        self.dialog = None


def install(ctl) -> Lock:
    ctl.lock = Lock(ctl)
    return ctl.lock


# ------------------------------------------------------------------ Ajustes › Cuenta y licencia (D-464)
ASK_CHOICES = ((0, "Siempre"), (7, "Cada 7 días"), (15, "Cada 15 días"), (30, "Cada 30 días"))


def settings_rows(page, cfg_dir: str):
    """Grupo «Clave de este equipo» con «Pedir la clave». Sin llave, nada (None)."""
    if not ready(cfg_dir):
        return None
    import app_settings_ui as ASU
    v = vault_of(cfg_dir)
    g = page.group("Clave de este equipo")
    c = ASU.select(ASK_CHOICES, v.remember_days)
    several = people_here(cfg_dir) > 1
    desc = ("En este equipo trabaja más de una persona: la clave se pide cada vez que se abre PhootFlow." if several else
            "Escrita una vez, este equipo la recuerda y PhootFlow entra solo hasta que toque pedirla. Quien use tu misma "
            "cuenta de Windows entra esos días. «Bloquear» o salir de tu cuenta la vuelven a pedir.")

    def chosen(_i):
        try:
            v.set_remember_days(int(c.currentData()))
        except Exception:  # noqa: BLE001
            pass
    c.currentIndexChanged.connect(chosen)
    c.setEnabled(not several)
    return g.add("Pedir la clave", desc, c, key="ask_key")

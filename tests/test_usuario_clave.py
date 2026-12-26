"""La clave de este equipo (D-449/D-450): se pide al abrir aunque aún no se cifre nada (y los textos lo dicen), se crea al
entrar con la cuenta, con llaves de mentira, el servidor de cuentas falso y sin llamar nunca a Windows Hello de verdad."""
import ctypes
import os
import shutil
import sys
import tempfile
import json
import threading
import unittest
import urllib.request
from ctypes import wintypes
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QMainWindow, QMessageBox  # noqa: E402

try:
    from storage import vault as V
    from tests.test_storage_vault import FakeHello
except ImportError as e:
    raise unittest.SkipTest(f"sin cryptography: {e}")
import usuario_clave_ui as UK  # noqa: E402
import usuario_ui as UU  # noqa: E402
from storage import home as H  # noqa: E402
from storage import people as PE  # noqa: E402
import cuenta_phootflow as CP  # noqa: E402
import license as LIC  # noqa: E402
from tests.fake_cuenta_server import FakeAuth  # noqa: E402
from tests.test_usuario_cuenta import FakeShell, wait  # noqa: E402

FAST = {"memory_cost": 64, "iterations": 1, "lanes": 1}
KEY = "luz2026"


class Base(unittest.TestCase):
    on = True

    def setUp(self):
        tmp = tempfile.mkdtemp(prefix="clave_")
        self.addCleanup(shutil.rmtree, tmp, True)
        self.hello = FakeHello()
        self.hello.available = lambda: False
        for p in (mock.patch.dict(os.environ, {"APPDATA": os.path.join(tmp, "Roaming"), "USERPROFILE": tmp}),
                  mock.patch.object(V, "HELLO", self.hello), mock.patch.object(V, "ENABLED", self.on),
                  mock.patch.object(V, "ARGON", FAST)):
            p.start()
            self.addCleanup(p.stop)
        UK._VAULTS.clear()
        self.addCleanup(UK._VAULTS.clear)
        V._open_vaults.clear()
        self.addCleanup(V._open_vaults.clear)
        self.cfg = H.data()
        os.makedirs(self.cfg)
        self.now = [1000.0]

    def key(self, cfg=None):
        v = UK.vault_of(cfg or self.cfg)
        v.clock = lambda: self.now[0]
        code = v.create(KEY)
        v.lock()
        return v, code

    def dialog(self, v, **kw):
        d = UK.KeyDialog(v, "Ana Luz", **kw)
        d.show()
        self.addCleanup(lambda: (setattr(d, "locked", False), QDialog.reject(d)))
        return d

    def pending(self):
        return os.path.exists(os.path.join(self.cfg, UK.CODE_PENDING))


class Off(Base):
    """El cifrado apagado (como hoy): la clave se pide igual, y nada dice que guarde los archivos."""
    on = False

    def test_asked_even_while_nothing_is_encrypted(self):
        self.key()
        with mock.patch.object(UK.KeyDialog, "exec", lambda d: QDialog.Rejected):
            self.assertFalse(UK.at_start(self.cfg))
        sh = FakeShell(self.cfg)
        ctl = UU.Ctl(sh, self.cfg)
        UK.install(ctl)
        self.assertIn("lock", [k for k, _t in ctl.entries()])

    def test_the_texts_do_not_promise_what_is_not_done(self):
        v = UK.vault_of(self.cfg)
        d = UK.KeyDialog.create_for(v)
        d.show()
        self.addCleanup(d.close)
        words = " ".join(x.text() for x in d.findChildren(QLabel)).lower()
        self.assertIn(UK.NOT_YET.lower(), words)
        self.assertNotIn("nadie puede abrir tu trabajo", words)
        for w in ("cifrad", "protegid"):
            self.assertNotIn(w, words)
        self.assertNotIn("nadie puede abrir", UK.code_page("ABCD", "Ana"))

    def test_the_real_switch_is_off(self):
        import re
        with open(V.__file__, encoding="utf-8") as f:
            self.assertRegex(f.read(), re.compile(r"^ENABLED = False", re.M),
                             "Al encenderlo: que cifre de verdad y que exista la forma de activarlo en Ajustes")


class Dialog(Base):
    def test_open(self):
        v, _c = self.key()
        d = self.dialog(v)
        d.f_key.setText(KEY)
        QTest.keyClick(d.f_key, Qt.Key_Return)
        self.assertTrue(wait(lambda: d.result() == QDialog.Accepted))
        self.assertTrue(v.unlocked)
        self.assertEqual(d.f_key.text(), "")

    def test_wrong_five_times_waits(self):
        v, _c = self.key()
        d = self.dialog(v)
        for i in range(5):
            d.f_key.setText("no es")
            d.b_open.click()
            self.assertTrue(wait(lambda: not d.busy))
            self.assertFalse(v.unlocked)
            if i == 0:
                self.assertIn("Esa no es tu clave", d.m_key.text())
                self.assertTrue(d.m_safe.isVisible())
                self.assertTrue(d.b_open.isEnabled())
        self.assertIn("Espera 30 s", d.m_key.text())
        self.assertFalse(d.b_open.isEnabled() or d.b_code.isEnabled())
        self.now[0] += 31
        self.assertTrue(wait(lambda: d.b_open.isEnabled()))
        d.f_key.setText(KEY)
        d.b_open.click()
        self.assertTrue(wait(lambda: d.result() == QDialog.Accepted))

    def test_create_and_keep_the_code(self):
        v = UK.vault_of(self.cfg)
        d = UK.KeyDialog.create_for(v, "Ana Luz")
        d.show()
        d.f_new.setText("corta")
        d.b_next.click()
        self.assertIn("6 letras", d.m_new.text())
        d.f_new.setText(KEY)
        d.f_again.setText(KEY + "x")
        d.b_next.click()
        self.assertIn("no son iguales", d.m_new.text())
        self.assertFalse(v.exists())
        d.f_again.setText(KEY)
        d.b_next.click()
        self.assertTrue(wait(lambda: d.page == "code"))
        code = d.code
        self.assertEqual(d.l_code.text().replace("\n", "-"), code)
        self.assertTrue(self.pending())
        d.f_tail.setText("0000" if code[-4:] != "0000" else "1111")
        d.b_saved.click()
        self.assertFalse(d.m_tail.isHidden())
        d.copy_code()
        self.assertEqual(QApplication.clipboard().text(), code)
        p = os.path.join(self.cfg, "codigo.txt")
        d._ask_file = lambda: p
        d.save_code()
        with open(p, encoding="utf-8-sig") as f:
            self.assertIn(code, f.read())
        d.f_tail.setText(code[-4:].lower())
        d.b_saved.click()
        self.assertEqual(d.result(), QDialog.Accepted)
        self.assertFalse(self.pending())
        self.assertEqual((d.code, d.l_code.text()), ("", ""))
        v.lock()
        v.unlock_with_code(code)

    def test_code_never_confirmed_gives_another_next_time(self):
        v = UK.vault_of(self.cfg)
        d = UK.KeyDialog.create_for(v)
        d.show()
        d.f_new.setText(KEY)
        d.f_again.setText(KEY)
        d.b_next.click()
        self.assertTrue(wait(lambda: d.page == "code"))
        first = d.code
        d.reject()                                                                # se cierra sin guardarlo
        self.assertFalse(v.unlocked)
        d = self.dialog(v)
        d.f_key.setText(KEY)
        d.b_open.click()
        self.assertTrue(wait(lambda: d.page == "code"))
        self.assertNotEqual(d.code, first)
        self.assertIn("anterior ya no vale", d.m_note.text())

    def test_forgotten(self):
        v, code = self.key()
        d = self.dialog(v)
        d.b_forgot.click()
        d.f_code.setText("nada")
        d.b_code.click()
        self.assertTrue(wait(lambda: not d.busy))
        self.assertIn("seis grupos de cuatro", d.m_code.text())
        d.f_code.setText(code.lower().replace("-", " "))
        d.b_code.click()
        self.assertTrue(wait(lambda: d.page == "create"))
        self.assertNotEqual(d.result(), QDialog.Accepted)
        d.f_new.setText("otra-clave")
        d.f_again.setText("otra-clave")
        d.b_next.click()
        self.assertTrue(wait(lambda: d.page == "code"))
        self.assertNotEqual(d.code, code)
        d.f_tail.setText(d.code[-4:])
        d.b_saved.click()
        self.assertEqual(d.result(), QDialog.Accepted)
        v.lock()
        v.unlock("otra-clave")
        v.lock()
        self.assertRaises(V.WrongKey, v.unlock_with_code, code)

    def test_no_key_no_code_says_the_truth(self):
        v, _c = self.key()
        with open(os.path.join(self.cfg, "cifrado.json"), "w") as f:
            f.write("{}")                                                         # ya cifrado (encendido en la prueba)
        d = self.dialog(v)
        d.b_forgot.click()
        d.b_lost.click()
        text = " ".join(x.text() for x in d.pages["lost"].findChildren(QLabel))
        self.assertIn("no lo puede abrir nadie", text)
        self.assertIn("no se borra", text)

    def test_hello(self):
        self.hello.available = lambda: True
        v = UK.vault_of(self.cfg)
        d = UK.KeyDialog.create_for(v)
        d.show()
        self.assertTrue(wait(lambda: d.c_hello.isVisible()))
        d.f_new.setText(KEY)
        d.f_again.setText(KEY)
        d.b_next.click()
        self.assertTrue(wait(lambda: d.page == "code"))
        self.assertTrue(v.has_hello())
        d.f_tail.setText(d.code[-4:])
        d.b_saved.click()
        v.lock()
        d = self.dialog(v)
        self.hello.cancel = True
        d.b_hello.click()
        self.assertTrue(wait(lambda: not d.busy))
        self.assertTrue(d.m_key.isHidden())                                       # cerrar Hello no es un fallo
        self.hello.cancel = False
        d.b_hello.click()
        self.assertTrue(wait(lambda: d.result() == QDialog.Accepted))

    def test_damaged_key_is_said(self):
        v, _c = self.key()
        with open(v.path, "w") as f:
            f.write("{")
        d = self.dialog(v)
        d.f_key.setText(KEY)
        d.b_open.click()
        self.assertTrue(wait(lambda: not d.busy))
        self.assertIn("no se puede leer", d.m_key.text())


class Start(Base):
    def test_no_key_goes_on(self):
        self.assertTrue(UK.at_start(self.cfg))

    def run_start(self, act, **kw):
        made = []
        real = UK.KeyDialog.exec

        def fake(d):
            made.append(d)
            act(d)
            return real(d)
        with mock.patch.object(UK.KeyDialog, "exec", fake):
            return UK.at_start(self.cfg, **kw), made[0]

    def test_key_and_close(self):
        self.key()
        ok, d = self.run_start(lambda d: (d.f_key.setText(KEY), d.open_with_key()), opening=True)
        self.assertTrue(ok)
        self.assertIn("archivo que has pulsado", " ".join(x.text() for x in d.findChildren(QLabel)))
        UK.vault_of(self.cfg).lock()
        UK.vault_of(self.cfg).forget()                                            # como tras «Bloquear»
        from PySide6.QtCore import QTimer
        ok, _d = self.run_start(lambda d: QTimer.singleShot(50, d.reject))
        self.assertFalse(ok)

    def test_another_person_opens_theirs(self):
        PE.adopt(self.cfg, "ana", "Ana Luz", True)
        leo = PE.switch(self.cfg, "leo", "Leo Mar")
        os.makedirs(leo, exist_ok=True)
        V.Vault(leo, "leo").create("clave-de-leo")
        PE.switch(self.cfg, "ana")
        PE.switch(self.cfg, "eva", "Eva")                                         # sin clave: no sale aquí
        PE.switch(self.cfg, "ana")
        self.key()
        from PySide6.QtCore import QTimer
        again = []
        ok, d = self.run_start(lambda d: QTimer.singleShot(50, d.cards[1].click), relaunch=lambda: again.append(H.data()))
        self.assertEqual([c.name for c in d.cards], ["Ana Luz", "Leo Mar"])
        self.assertFalse(ok)
        self.assertEqual(again, [leo])
        self.assertFalse(UK.vault_of(self.cfg).unlocked)


class Locking(Base):
    def make(self):
        self.v, _c = self.key()
        self.v.unlock(KEY)
        sh = FakeShell(self.cfg)
        sh.setWindowTitle("Boda de Eva · PhootFlow")
        sh.show()
        ctl = UU.Ctl(sh, self.cfg)
        ctl.set_offline(False)
        lk = UK.install(ctl)
        self.addCleanup(sh.close)
        self.addCleanup(self.free, lk)
        return sh, ctl, lk

    def free(self, lk):
        if lk.locked:
            self.v.unlock(KEY)
            lk.dialog.locked = False
            lk.dialog.done(QDialog.Accepted)

    def open(self, lk):
        lk.dialog.f_key.setText(KEY)
        lk.dialog.b_open.click()
        self.assertTrue(wait(lambda: not lk.locked))

    def test_lock_covers_every_window(self):
        sh, ctl, lk = self.make()
        other = QMainWindow()
        other.resize(300, 200)
        other.show()
        self.addCleanup(other.close)
        self.assertIn(("lock", "Bloquear"), ctl.entries())
        ctl.do("lock")
        self.assertFalse(self.v.unlocked)
        self.assertEqual({c.parentWidget() for c in lk.covers}, {sh, other})
        self.assertEqual(sh.windowTitle(), "PhootFlow")
        sh.resize(900, 500)
        APP_wait = wait(lambda: lk.covers[0].parentWidget().size() == lk.covers[0].size())
        self.assertTrue(APP_wait)
        px = sh.grab().toImage()
        self.assertEqual(px.pixelColor(10, 10), px.pixelColor(px.width() - 10, 10))
        d = lk.dialog
        QTest.keyClick(d, Qt.Key_Escape)
        d.close()
        self.assertTrue(d.isVisible() and lk.locked)
        self.assertIs(QApplication.activeModalWidget(), d)
        self.open(lk)
        self.assertEqual(sh.windowTitle(), "Boda de Eva · PhootFlow")
        self.assertEqual(lk.covers, [])

    def test_a_notice_that_appears_while_locked_does_not_trap(self):
        sh, _ctl, lk = self.make()
        lk.lock()
        first = lk.dialog
        box = QMessageBox(QMessageBox.Information, "Exportar", "Boda de Eva: 120 fotos", QMessageBox.Ok, sh)
        box.open()
        self.assertTrue(wait(lambda: lk.dialog is not first and lk.dialog.isVisible()))
        self.assertIs(QApplication.activeModalWidget(), lk.dialog)
        self.assertIn(box, {c.parentWidget() for c in lk.covers})
        self.open(lk)
        self.assertTrue(box.isVisible())                                          # sigue ahí, sin contestar
        box.close()

    def test_time_without_using_it(self):
        sh, _ctl, lk = self.make()
        lk.idle = lambda: 6 * 60.0
        lk.check()
        self.assertFalse(lk.locked)                                               # apagado de fábrica
        sh.s.setValue(UK.AFTER_KEY, 5)
        lk.check()
        self.assertTrue(lk.locked)

    @unittest.skipUnless(sys.platform == "win32", "Windows")
    def test_windows_locked(self):
        got = []
        f = UK._Session.__new__(UK._Session)
        UK.QAbstractNativeEventFilter.__init__(f)
        f.fn = lambda: got.append(1)
        for w in (8, 7):                                                          # desbloqueado, bloqueado
            m = wintypes.MSG(message=0x02B1, wParam=w)
            self.assertEqual(f.nativeEventFilter(b"", ctypes.addressof(m)), (False, 0))
        self.assertEqual(got, [1])
        self.assertGreaterEqual(UK.idle_seconds(), 0)


if __name__ == "__main__":
    unittest.main()


class WithAccount(Base):
    """Con la cuenta configurada contra el servidor falso: crearla al entrar, pedirla después, olvidada y otra persona."""
    on = False

    def setUp(self):
        super().setUp()
        self.fake = FakeAuth()
        self.addCleanup(self.fake.close)
        with open(os.path.join(self.cfg, CP.CONFIG), "w", encoding="utf-8") as f:
            json.dump({"server": self.fake.url}, f)
        self.opened = []
        self.again = []
        p = mock.patch.object(UK, "_offline", lambda: False)
        p.start()
        self.addCleanup(p.stop)
        from tests.login_helper import auto_login                               # correo y contraseña (D-466)
        self.enterContext(auto_login(email=lambda: self.fake.user["email"]))

    def browser(self, url):
        self.opened.append(url)
        threading.Thread(target=lambda: urllib.request.urlopen(self.fake.approve(url), timeout=5).read(),
                         daemon=True).start()

    def account(self, cfg=None):
        return CP.Account(cfg or self.cfg, browser=self.browser)

    def signed(self, cfg=None):
        a = self.account(cfg)
        a.tells = False
        a.sign_in()
        return a

    def start(self, act, **kw):
        made = []
        real = UK.KeyDialog.exec

        def fake(d):
            made.append(d)
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, lambda: self._act(act, d, len(made)))
            return real(d)
        kw.setdefault("relaunch", lambda: self.again.append(H.data()))
        with mock.patch.object(UK.KeyDialog, "exec", fake):
            return UK.at_start(self.cfg, account=kw.pop("account", None) or self.account(), **kw), made

    def _act(self, act, d, n):
        """Lo que hace la persona; si una comprobación falla, el diálogo se cierra (no se queda esperando)."""
        try:
            act(d, n)
        except BaseException as e:
            self.failed = e
            d.locked = d.busy = False
            QDialog.reject(d)

    def run(self, result=None):
        self.failed = None
        return super().run(result)

    def tearDown(self):
        if self.failed is not None:
            raise self.failed

    def create(self, d, key=KEY):
        d.f_new.setText(key)
        d.f_again.setText(key)
        d.b_next.click()
        self.assertTrue(wait(lambda: d.page == "code"))
        d.f_tail.setText(d.code[-4:])
        d.b_saved.click()

    def test_no_account_no_key_as_always(self):
        os.remove(os.path.join(self.cfg, CP.CONFIG))
        with mock.patch.object(UK.KeyDialog, "exec", side_effect=AssertionError):
            self.assertTrue(UK.at_start(self.cfg))

    def test_signed_out_no_key_as_always(self):
        with mock.patch.object(UK.KeyDialog, "exec", side_effect=AssertionError):
            self.assertTrue(UK.at_start(self.cfg, account=self.account()))

    def test_first_time_creates_it_then_asks_after_locking(self):
        self.signed()
        ok, made = self.start(lambda d, n: self.create(d))
        self.assertTrue(ok)
        self.assertEqual(made[0].page, "code")
        self.assertTrue(UK.ready(self.cfg))
        UK.vault_of(self.cfg).lock()
        with mock.patch.object(UK.KeyDialog, "exec", side_effect=AssertionError):  # recordada (D-464): entra sola
            self.assertTrue(UK.at_start(self.cfg, account=self.account()))
        self.assertTrue(UK.vault_of(self.cfg).unlocked)
        UK.vault_of(self.cfg).lock()
        UK.vault_of(self.cfg).forget()                                            # «Bloquear»

        def wrong_then_right(d, n):                                               # «volver a abrir»: la pide
            self.assertEqual(d.page, "unlock")
            for _ in range(5):
                d.f_key.setText("no-es-esa")
                d.open_with_key()
                wait(lambda: not d.busy)
            self.assertIn("Espera", d.m_key.text())
            self.assertFalse(d.b_open.isEnabled())
            self.now_wait(d)
        ok, made = self.start(wrong_then_right, opening=True)
        self.assertTrue(ok)
        self.assertIn("archivo que has pulsado", " ".join(x.text() for x in made[0].findChildren(QLabel)))

    # ---- la clave recordada (D-464)
    def remembered(self):
        """Ana con sesión, crea su clave (queda recordada) y se cierra PhootFlow."""
        acc = self.signed()
        ok, _made = self.start(lambda d, n: self.create(d), account=acc)
        self.assertTrue(ok)
        v = UK.vault_of(self.cfg)
        v.lock()
        self.assertIsNotNone(v.remembered_until())
        return acc, v

    def asks(self, acc):
        """¿Se pide la clave al abrir? (se cierra la ventana sin escribirla)."""
        UK.entered_remembered = None
        ok, made = self.start(lambda d, n: QDialog.reject(d), account=acc)
        return bool(made) and not ok

    def test_remembered_enters_alone_and_says_who(self):
        acc, v = self.remembered()
        with mock.patch.object(UK.KeyDialog, "exec", side_effect=AssertionError):
            self.assertTrue(UK.at_start(self.cfg, account=acc))
        self.assertTrue(v.unlocked)
        self.assertEqual(UK.entered_remembered, self.cfg)
        sh = FakeShell(self.cfg)
        sh.show()
        self.addCleanup(sh.close)
        ctl = UU.Ctl(sh, self.cfg)
        lk = UK.install(ctl)
        ctl.snap.name = "Ana Luz"
        lk.welcome()
        self.assertIsNotNone(lk.card)
        self.assertIn("Has entrado como Ana Luz", " ".join(x.text() for x in lk.card.findChildren(QLabel)))
        self.assertFalse(lk.card.isWindow())                                      # no bloquea
        self.assertIsNone(UK.entered_remembered)                                  # una vez

    def test_signed_out_or_closed_from_the_web_asks(self):
        acc, v = self.remembered()
        acc._dead("ended")                                                        # la sesión se cerró desde la web
        self.assertTrue(self.asks(acc))
        self.assertIsNone(v.remembered_until())
        acc = self.signed()
        v.unlock(KEY)
        v.remember()
        v.lock()
        acc.sign_out()
        self.assertTrue(self.asks(acc))

    def test_two_people_always_asked(self):
        acc, v = self.remembered()
        PE.adopt(self.cfg, "ana", "Ana Luz", True)
        PE.switch(self.cfg, "leo", "Leo Mar")
        PE.switch(self.cfg, "ana")
        self.assertTrue(self.asks(acc))
        self.assertIsNone(v.remembered_until())
        v.unlock(KEY)
        self.assertFalse(UK.may_remember(self.cfg, acc))

    def test_windows_lock_and_bloquear(self):
        acc, v = self.remembered()
        v.unlock(KEY)
        sh = FakeShell(self.cfg)
        sh.show()
        self.addCleanup(sh.close)
        ctl = UU.Ctl(sh, self.cfg)
        lk = UK.install(ctl)
        ctl.account = mock.Mock(acc=acc)
        lk.windows_locked()                                                       # recordada y en plazo: no se pide
        self.assertFalse(lk.locked)
        self.assertTrue(v.unlocked)
        lk.lock()                                                                 # «Bloquear»: se pide y se olvida
        self.assertTrue(lk.locked)
        self.assertIsNone(v.remembered_until())
        v.unlock(KEY)
        lk.dialog.locked = False
        lk.dialog.done(QDialog.Accepted)
        self.assertTrue(wait(lambda: not lk.locked))
        lk.windows_locked()                                                       # ya sin recordar: se pide
        self.assertTrue(lk.locked)
        v.unlock(KEY)
        lk.dialog.locked = False
        lk.dialog.done(QDialog.Accepted)

    def test_settings_row(self):
        acc, v = self.remembered()
        from app_settings_ui import Page
        p = Page("account")
        r = UK.settings_rows(p, self.cfg)
        from PySide6.QtWidgets import QComboBox
        c = r.findChild(QComboBox)
        c.setCurrentIndex(c.findData(30))
        self.assertEqual(v.remember_days, 30)
        c.setCurrentIndex(c.findData(0))
        self.assertIsNone(v.remembered_until())                                   # «Siempre»: olvidada ya
        PE.adopt(self.cfg, "ana", "Ana Luz", True)
        PE.switch(self.cfg, "leo", "Leo Mar")
        PE.switch(self.cfg, "ana")
        p2 = Page("account")
        r = UK.settings_rows(p2, self.cfg)
        self.assertIn("más de una persona", r.desc.text())

    def now_wait(self, d):
        v = d.vault
        real = v.clock
        v.clock = lambda: real() + 400                                            # pasada la espera
        try:
            d._tick()
            d.f_key.setText(KEY)
            d.open_with_key()
            self.assertTrue(wait(lambda: d.result() == QDialog.Accepted))
        finally:
            v.clock = real
        self.assertTrue(v.unlocked)

    def test_closing_the_new_key_does_not_enter_but_you_can_leave(self):
        self.signed()
        from PySide6.QtCore import QTimer
        ok, _m = self.start(lambda d, n: QTimer.singleShot(20, d.close))
        self.assertFalse(ok)
        self.assertFalse(UK.ready(self.cfg))
        with mock.patch.object(LIC, "ensure", return_value=True):
            ok, made = self.start(lambda d, n: d.b_out.click())
        self.assertTrue(ok)
        self.assertEqual(len(made), 1)
        self.assertEqual(self.account().status(), CP.SIGNED_OUT)
        self.assertFalse(UK.ready(self.cfg))

    def test_licence_key_also_lets_you_in(self):
        self.signed()
        with mock.patch.object(UK, "_license_key", return_value=True):
            ok, _m = self.start(lambda d, n: d.b_license.click())
        self.assertTrue(ok)
        self.assertEqual(self.account().status(), CP.SIGNED_OUT)

    def test_without_internet(self):
        self.signed()
        self.fake.close()
        self.addCleanup(lambda: None)
        ok, made = self.start(lambda d, n: self.create(d))
        self.assertTrue(ok)
        UK.vault_of(self.cfg).lock()
        ok, _m = self.start(lambda d, n: (d.f_key.setText(KEY), d.open_with_key()))
        self.assertTrue(ok)

    def mine(self):
        PE.adopt(self.cfg, H._safe(self.fake.user["id"]), "Ana", True)
        self.signed()
        v = UK.vault_of(self.cfg)
        code = v.create(KEY)
        v.lock()
        return v, code

    def test_forgotten_with_the_account(self):
        v, code = self.mine()

        def act(d, n):
            d.b_forgot.click()
            self.assertTrue(d.b_web.isVisible())
            d.forgot_with_account()
            self.assertEqual(d.page, "create")
            self.create(d, "clave-nueva")
        ok, _m = self.start(act)
        self.assertTrue(ok)
        self.assertEqual(self.fake.count("/auth/v1/oauth/authorize"), 0)         # sin navegador (D-466)
        olds = [f for f in os.listdir(self.cfg) if f.startswith("llave.olvidada-")]
        self.assertEqual(len(olds), 1)                                            # la vieja se aparta, no se borra
        v.lock()
        v.unlock("clave-nueva")
        v.lock()
        self.assertRaises(V.WrongKey, v.unlock_with_code, code)
        self.assertFalse([f for f in os.listdir(H.base()) if f.startswith(".entrando-")]
                         if os.path.isdir(H.base()) else [])

    def test_forgotten_with_another_account_changes_nothing(self):
        v, _c = self.mine()
        self.fake.user = dict(self.fake.user, id="99999999-2222-3333-4444-555555555555", email="leo@ejemplo.test")
        seen = []

        def act(d, n):
            d.b_forgot.click()
            d.forgot_with_account()
            seen.append((d.page, d.m_web.text()))
            QDialog.reject(d)
        ok, _m = self.start(act)
        self.assertFalse(ok)
        self.assertEqual(seen[0][0], "forgot")
        self.assertIn("otra cuenta", seen[0][1])
        self.assertTrue(v.exists())

    def test_forgotten_with_everything_encrypted_needs_the_code(self):
        v, _c = self.mine()
        with open(os.path.join(self.cfg, "cifrado.json"), "w") as f:
            f.write("{}")
        seen = []

        def act(d, n):
            d.b_forgot.click()
            seen.append(d.b_web.isVisible())
            QDialog.reject(d)
        self.start(act)
        self.assertEqual(seen, [False])
        self.assertRaises(V.VaultError, v.reset)

    def test_two_people_on_one_pc(self):
        self.mine()
        self.fake.user = dict(self.fake.user, id="99999999-2222-3333-4444-555555555555", email="leo@ejemplo.test",
                              user_metadata={"nombre_publico": "Leo"})
        ok, _m = self.start(lambda d, n: d.b_someone.click())
        self.assertFalse(ok)
        leo = H.user_root(uid=H._safe(self.fake.user["id"]))
        self.assertEqual(self.again, [leo])
        self.assertEqual(PE.current(self.cfg), H._safe(self.fake.user["id"]))
        self.assertEqual(CP.Account(leo).status(), CP.SIGNED_IN)                  # su sesión, en su carpeta
        self.assertEqual(self.account().status(), CP.SIGNED_IN)                   # la de Ana sigue en la suya
        self.assertTrue(UK.due(leo, CP.Account(leo)))                             # al abrir, Leo crea la suya
        self.assertTrue(UK.ready(self.cfg))
        self.assertFalse(UK.ready(leo))

"""El usuario con servidor de cuentas (D-448), contra el servidor falso: la pantalla de entrar, el menú, la sesión
caducada, sin conexión, salir con copias pendientes y el «Hola» de la entrada. Nada sale de este equipo."""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QWidget  # noqa: E402

import cuenta_phootflow as CP  # noqa: E402
import license as LIC  # noqa: E402
import usuario as U  # noqa: E402
import usuario_cuenta_ui as UC  # noqa: E402
import usuario_ui as UU  # noqa: E402
from tests.fake_cuenta_server import PASSWORD, FakeAuth  # noqa: E402
from tests.login_helper import auto_login  # noqa: E402

APP = QApplication.instance() or QApplication([])


def wait(cond, timeout=15.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        APP.processEvents()
        if cond():
            return True
        time.sleep(.01)
    return False


class FakeShell(QMainWindow):
    """Lo que el usuario usa del Shell: la fila de menús y los ajustes."""

    def __init__(self, cfg):
        super().__init__()
        import shell_bars as SB
        self.s = QSettings(os.path.join(cfg, "a.ini"), QSettings.IniFormat)
        w = QWidget()
        h = QHBoxLayout(w)
        self.menus = SB.MenuStrip()
        self.ws_label = QLabel("Espacio")
        self.menus.add_right(self.ws_label)
        h.addWidget(self.menus)
        self.setCentralWidget(w)
        self.resize(1200, 700)


class Base(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp(prefix="usuario_")
        self.addCleanup(shutil.rmtree, self.cfg, True)
        self.fake = FakeAuth()
        self.addCleanup(self.fake.close)
        with open(os.path.join(self.cfg, CP.CONFIG), "w", encoding="utf-8") as f:
            json.dump({"server": self.fake.url, "web": "https://cuenta.phootflow.test"}, f)
        self.opened = []
        p = mock.patch.object(LIC, "STORE", os.path.join(self.cfg, "licencia.json"))
        p.start()
        self.addCleanup(p.stop)

    def account(self, approve=True):
        def browser(url):
            self.opened.append(url)
            if approve:
                threading.Thread(target=lambda: urllib.request.urlopen(self.fake.approve(url), timeout=5).read(),
                                 daemon=True).start()
        return CP.Account(self.cfg, browser=browser)


class Menu(Base):
    def make(self, signed=True, approve=True):
        acc = self.account(approve)
        if signed:
            acc.sign_in()
        sh = FakeShell(self.cfg)
        sh.show()
        ctl = UU.Ctl(sh, self.cfg)
        sh.user = ctl
        ctl.set_offline(False)
        scr = UC.install(ctl, account=acc, open_url=self.opened.append)
        scr._info = lambda *a: self.opened.append(a)
        ctl.start()
        self.addCleanup(sh.close)
        self.addCleanup(ctl.stop)
        self.assertTrue(wait(lambda: ctl.snap.account != U.NO_SERVER))
        return ctl, scr

    def keys(self, ctl):
        return [k for k, _t in ctl.entries()]

    def test_no_server_nothing(self):
        os.remove(os.path.join(self.cfg, CP.CONFIG))
        sh = FakeShell(self.cfg)
        ctl = UU.Ctl(sh, self.cfg)
        self.assertIsNone(UC.install(ctl))
        self.assertEqual(self.keys(ctl), ["name", "licence_open", "storage", "other_pc", "settings"])
        self.assertFalse(LIC._first_dialog(LIC.Estado(False, "sin_licencia", "x")).windowTitle() == "PhootFlow")

    def test_sign_in_and_out_from_the_menu(self):
        ctl, scr = self.make(signed=False)
        self.assertEqual(self.keys(ctl), ["enter", "name", "create", "other_pc", "settings"])   # «Entrar», el primero
        self.assertFalse(ctl.enter_btn.isHidden())                               # y a la vista en la barra
        ctl.do("create")
        self.assertEqual(self.opened, ["https://cuenta.phootflow.test/registro"])
        with auto_login():
            ctl.enter_btn.click()                                                # de un clic, sin navegador
            self.assertTrue(wait(lambda: ctl.snap.account == U.SIGNED_IN))
        self.assertEqual(self.fake.count("/auth/v1/oauth/authorize"), 0)
        self.assertTrue(wait(lambda: ctl.enter_btn.isHidden()))
        self.assertTrue(ctl.snap.name)
        self.assertIn("@", ctl.snap.sub)
        self.assertEqual(self.keys(ctl), ["my_account", "settings", "leave"])     # cambiar de usuario: sin motor, no
        ctl.do("leave")
        self.assertTrue(wait(lambda: ctl.snap.account == U.SIGNED_OUT))
        self.assertIsNone(scr.leave)                                             # nada pendiente: sin preguntar

    def test_enter_button_never_widens_the_window(self):
        ctl, scr = self.make(signed=False)
        strip = ctl.shell.menus
        ctl.shell.resize(1300, 700)
        self.assertTrue(wait(lambda: not ctl.enter_btn.isHidden()))
        self.assertEqual(ctl.enter_btn.text(), "Entrar")
        for w in (1000, 650, 420, 390, 370, 340, 300):
            ctl.shell.resize(w, 700)
            wait(lambda: False, .15)
            self.assertTrue(ctl.enter_btn.isHidden() or strip.width() >= strip.layout().minimumSize().width(), w)
        self.assertTrue(ctl.enter_btn.isHidden())                                # estrecha: se quita
        self.assertEqual(self.keys(ctl)[0], "enter")                             # y sigue el primero en el menú
        ctl.shell.resize(1300, 700)
        self.assertTrue(wait(lambda: not ctl.enter_btn.isHidden()))

    def test_licence_key_users_are_invited_once(self):
        with open(LIC.STORE, "w", encoding="utf-8") as f:
            json.dump({"clave": "PF-PRUEBA-0000"}, f)
        ctl, scr = self.make(signed=False)
        self.assertTrue(wait(lambda: scr.card is not None))
        self.assertIn("Entra con tu cuenta", " ".join(x.text() for x in scr.card.findChildren(QLabel)))
        self.assertFalse(scr.card.isWindow())                                    # no bloquea
        scr.card.buttons["Ahora no"].click()
        ctl.shell.close()
        ctl, scr = self.make(signed=False)
        wait(lambda: False, .6)
        self.assertIsNone(scr.card)                                              # una sola vez

    def test_cancel_leaves_everything(self):
        ctl, scr = self.make(signed=False, approve=False)
        with auto_login(cancel=True):
            ctl.do("enter")
            self.assertTrue(wait(lambda: not scr.busy))
        self.assertEqual(scr.acc.status(), CP.SIGNED_OUT)
        self.assertFalse([x for x in self.opened if isinstance(x, tuple)])       # cancelar no es un error

    def test_expired_session_card_never_takes_the_focus(self):
        ctl, scr = self.make()
        box = QLineEdit(ctl.shell)
        box.show()
        box.setFocus()
        scr.acc._dead("ended")
        ctl.watch.ask()
        self.assertTrue(wait(lambda: scr.card is not None))
        self.assertFalse(scr.card.isWindow())
        self.assertIs(ctl.shell.focusWidget(), box)
        self.assertEqual((ctl.snap.dot, ctl.snap.sub), (U.WARN, "Tu sesión ha caducado"))
        self.assertGreaterEqual(scr.card.x(), 0)
        self.assertLessEqual(scr.card.geometry().right(), ctl.shell.width())
        self.assertEqual(self.keys(ctl)[0], "enter")
        self.assertTrue(ctl.snap.name)                                           # sigue siendo quien era
        first = scr.card
        first.buttons["Ahora no"].click()
        ctl.watch.ask()
        wait(lambda: False, .5)
        self.assertIs(scr.card, first)                                           # no insiste
        seen = []
        with auto_login(seen=seen):
            ctl.do("enter")
            self.assertTrue(wait(lambda: ctl.snap.account == U.SIGNED_IN))
        self.assertEqual(seen[0].form.f_email.text(), self.fake.user["email"])  # «Vuelve a entrar»: el correo, puesto

    def test_signing_out_in_settings_is_seen_here(self):
        import cuenta_ui as CU
        self.account().sign_in()
        sh = FakeShell(self.cfg)
        ctl = UU.Ctl(sh, self.cfg)
        scr = UC.install(ctl)
        ctl.start()
        self.addCleanup(ctl.stop)
        box = CU.AccountBox(self.cfg)
        self.assertIs(box.acc, scr.acc)
        self.assertTrue(wait(lambda: ctl.snap.account == U.SIGNED_IN))
        box.sign_out()
        self.assertTrue(wait(lambda: ctl.snap.account == U.SIGNED_OUT))

    def test_offline_card_goes_away_alone(self):
        ctl, scr = self.make()
        ctl.set_offline(True)
        self.assertTrue(wait(lambda: scr.card is not None))
        self.assertEqual(ctl.snap.account, U.SIGNED_IN)                          # se sigue con la última sesión
        ctl.set_offline(False)
        self.assertTrue(wait(lambda: scr.card is None))

    def queue(self, n):
        from storage import config as SC
        from storage import sync as SY
        cfg = SC.load(self.cfg)
        cfg["accounts"] = [{"id": "gdrive", "provider": "gdrive", "label": "Google Drive", "root": "root", "extra": {}}]
        SC.save(self.cfg, cfg)
        q = SY.SyncQueue(self.cfg)
        items = []
        for i in range(n):
            p = os.path.join(self.cfg, f"f{i}.jpg")
            with open(p, "wb") as f:
                f.write(b"x" * 2_000_000)
            items.append({"file_id": str(i), "local_path": p, "remote_path": f"PhootFlow/f{i}.jpg", "size": 2_000_000})
        q.enqueue("upload", items, "gdrive")
        q.close()
        return [x["local_path"] for x in items]

    def test_leave_with_pending_copies(self):
        ctl, scr = self.make()
        files = self.queue(3)
        ctl.do("leave")
        self.assertTrue(wait(lambda: scr.leave is not None))                     # lo mira en ese momento
        self.assertEqual(scr.leave.head.text(), "Faltan 3 archivos por subir")
        self.assertIn("6 MB", scr.leave.body.text())
        self.assertIn("No se borra nada", scr.leave.body.text())
        scr.leave.b_no.click()
        wait(lambda: False, .2)
        self.assertEqual(scr.acc.status(), CP.SIGNED_IN)
        scr.leave = None
        ctl.do("leave")
        self.assertTrue(wait(lambda: scr.leave is not None))
        scr.leave.b_now.click()
        self.assertTrue(wait(lambda: scr.acc.status() == CP.SIGNED_OUT))
        self.assertTrue(all(os.path.exists(f) for f in files))
        self.assertEqual(U.pending_uploads(self.cfg)[0], 3)                      # siguen en la cola

    def test_upload_and_leave_waits_for_the_copies(self):
        ctl, scr = self.make()
        self.queue(2)
        wait(lambda: ctl.snap.pending == 2)
        ctl.do("leave")
        self.assertTrue(wait(lambda: scr.leave is not None))
        started = []
        with mock.patch("storage.hooks.start", lambda c: started.append(c)):
            scr.leave.b_up.click()
            self.assertTrue(wait(lambda: started))
        self.assertEqual(scr.acc.status(), CP.SIGNED_IN)
        import sqlite3
        from storage import sync as SY
        db = sqlite3.connect(os.path.join(self.cfg, SY.FILE))
        db.execute("update task set state='done'")
        db.commit()
        db.close()
        self.assertTrue(wait(lambda: scr.acc.status() == CP.SIGNED_OUT))

    def test_leave_offline_does_not_offer_to_upload(self):
        ctl, scr = self.make()
        self.queue(1)
        ctl.set_offline(True)
        ctl.do("leave")
        self.assertTrue(wait(lambda: scr.leave is not None))
        self.assertFalse(scr.leave.b_up.isEnabled())
        self.assertEqual(scr.leave.head.text(), "Falta 1 archivo por subir")
        scr.leave.reject()


class Entry(Base):
    def dialog(self, approve=True, result=None, st=None, **kw):
        acc = self.account(approve)
        s = QSettings(os.path.join(self.cfg, "e.ini"), QSettings.IniFormat)

        def activate(cancel=None, account=None):
            assert account.status() == CP.SIGNED_IN                             # ya entró con su contraseña
            if isinstance(result, Exception):
                raise result
            return result or LIC.Estado(True, "activa", "ok")
        p = mock.patch.object(LIC, "activate_account", activate)
        p.start()
        self.addCleanup(p.stop)
        d = UC.EntryDialog(st or LIC.Estado(False, "sin_licencia", "x"), account=acc, settings=s,
                           open_url=self.opened.append, **kw)
        d.show()
        self.addCleanup(d.close)
        return d, s

    def fill(self, d, password=PASSWORD):
        d.login.f_email.setText(self.fake.user["email"])
        d.login.f_pass.setText(password)
        d.login.b_enter.click()

    def test_password_inside_the_program(self):
        d, _s = self.dialog()
        d.b_enter.click()
        self.assertEqual(d.stack.currentIndex(), 2)
        self.assertEqual(d.login.f_pass.echoMode(), QLineEdit.Password)
        d.login.f_pass.setText("no-es-esa")
        d.login.f_email.setText(self.fake.user["email"])
        d.login.b_enter.click()
        self.assertEqual(d.login.f_pass.text(), "")                              # se borra al enviar
        self.assertTrue(wait(lambda: not d.login.busy))
        self.assertIn("correo o la contraseña", d.login.msg.text())
        self.assertNotIn("no-es-esa", d.login.msg.text())
        self.assertEqual(self.opened, [])                                        # ni navegador

    def test_enter(self):
        for b, other in (("b_enter", False), ("b_other", True)):
            d, s = self.dialog()
            getattr(d, b).click()
            self.fill(d)
            self.assertTrue(wait(lambda: d.result() == QDialog.Accepted))
            self.assertEqual(str(s.value("entrada/other_pc")).lower(), str(other).lower())
            CP.Account(self.cfg).sign_out()

    def test_back_error_and_new_account(self):
        d, _s = self.dialog(approve=False)
        d.b_enter.click()
        d.login.b_new.click()
        self.assertEqual(self.opened[-1], "https://cuenta.phootflow.test/registro")
        d.login.b_forgot.click()
        self.assertEqual(self.opened[-1], "https://cuenta.phootflow.test/recuperar")
        d, _s = self.dialog(result=LIC.ErrorLicencia("No hay conexión con el servidor de licencias."))
        d.b_enter.click()
        self.fill(d)
        self.assertTrue(wait(lambda: "No hay conexión" in d.msg.text()))
        self.assertEqual(d.stack.currentIndex(), 0)

    def test_second_factor_offers_the_browser(self):
        self.fake.mfa = True
        d, _s = self.dialog()
        d.b_enter.click()
        self.fill(d)
        self.assertTrue(wait(lambda: not d.login.busy and d.login.msg.text()))
        self.assertIn("segundo paso", d.login.msg.text())
        self.assertFalse(d.login.b_web.isHidden())

    def test_the_key_still_works(self):
        """Entrar no es obligatorio: con la clave se entra igual, y la ventana de la clave no ofrece otra vez la cuenta."""
        d, _s = self.dialog(ask_key=lambda: True)
        with mock.patch.object(LIC, "evaluate", lambda *a: LIC.Estado(True, "activa", "ok")):
            d.b_key.click()
        self.assertEqual(d.result(), QDialog.Accepted)
        A, _ = LIC._dialog_classes()
        k = A(LIC.Estado(False, "sin_licencia", "x"))
        self.assertIsNotNone(k.b_account)
        k.hide_account()
        self.assertTrue(k.b_account.isHidden() and k.l_account.isHidden())

    def test_which_window_opens(self):
        self.assertIsInstance(LIC._first_dialog(LIC.Estado(False, "sin_licencia", "x")), UC.EntryDialog)
        self.assertNotIsInstance(LIC._first_dialog(LIC.Estado(False, "revocada", "x", clave="PF-1")), UC.EntryDialog)
        with mock.patch.object(UC, "EntryDialog", side_effect=RuntimeError):     # si fallara, la clave de siempre
            self.assertIsNotNone(LIC._first_dialog(LIC.Estado(False, "sin_licencia", "x")).key)

    def test_hello_is_the_same_page(self):
        import entrada_ui as EU
        s = QSettings(os.path.join(self.cfg, "h.ini"), QSettings.IniFormat)
        scr = EU.EntryScreen(s, self.cfg)
        self.addCleanup(scr.close)
        scr.show()
        self.assertEqual(scr.current(), "account")
        self.assertFalse(scr.hello.isVisible())
        self.account().sign_in()
        scr.account_box.acc = CP.Account(self.cfg)
        scr.account_box.refresh()
        self.assertTrue(scr.hello.isVisible())
        self.assertFalse(scr.account_box.isVisible())
        self.assertTrue(scr.acc_title.text().startswith("Hola, "))
        asked = []
        with mock.patch.object(scr.storage, "other_pc", lambda: asked.append(1)):
            scr.hello_drive.click()
        self.assertEqual(asked, [1])
        self.assertFalse(scr.hello_drive.isEnabled())
        with mock.patch.object(scr.storage, "_done"), mock.patch.object(scr, "_info"):
            scr.storage.bridge.done.emit("drive", True)
        self.assertTrue(scr.hello_drive.isEnabled())
        scr.hello_skip.click()
        self.assertEqual(scr.current(), "where")


if __name__ == "__main__":
    unittest.main()

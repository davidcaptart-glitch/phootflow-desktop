"""La pantalla del código (cuenta_codigo_ui, D-491 trozo C) contra el servidor falso, offscreen: enganchada a la ventana
de entrar de verdad (cuenta_entrar_ui sin cambiarla), las casillas, el código mal, el vale caducado, «No tengo el móvil»
y el aviso para activarlo."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget  # noqa: E402

import cuenta_codigo_ui as CC  # noqa: E402
import cuenta_entrar_ui as CE  # noqa: E402
import cuenta_phootflow as CP  # noqa: E402
from fake_cuenta_server import PASSWORD, FakeAuth  # noqa: E402

APP = QApplication.instance() or QApplication([])


def wait(cond, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        APP.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return False


class CodeScreen(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp(prefix="codigo_ui_")
        self.addCleanup(shutil.rmtree, self.cfg, True)
        self.fake = FakeAuth()
        self.addCleanup(self.fake.close)
        self.fake.totp = "123456"
        with open(os.path.join(self.cfg, CP.CONFIG), "w", encoding="utf-8") as f:
            f.write('{"server": "%s", "web": "https://cuenta.ejemplo.test"}' % self.fake.url)
        self.acc = CP.Account(self.cfg, self.fake.url, browser=lambda url: self.fail("sin navegador"))
        self.opened = []
        self.host = QWidget()
        lay = QVBoxLayout(self.host)
        self.login = CE.LoginForm(self.acc, open_url=self.opened.append)
        lay.addWidget(self.login)
        CC.attach(self.login)
        CC.attach(self.login)                                   # dos veces no hace nada
        self.got = []
        self.login.signed.connect(self.got.append)
        self.host.show()
        self.addCleanup(self.host.deleteLater)

    def password(self) -> CC.CodeForm:
        self.login.f_email.setText("ana@ejemplo.test")
        self.login.f_pass.setText(PASSWORD)
        self.login.enter()
        self.assertTrue(wait(lambda: getattr(self.login, "_code_form", None) is not None))
        form = self.login._code_form
        self.assertFalse(self.login.isVisible())
        self.assertTrue(form.isVisible())
        return form

    def type(self, form: CC.CodeForm, code: str) -> None:
        for i, c in enumerate(code):
            form.digits[i].setText(c)
            form.digits[i].textEdited.emit(c)

    def test_password_then_code(self):
        form = self.password()
        self.assertEqual(self.acc.status(), CP.SIGNED_OUT)             # con la contraseña sola, nada
        self.type(form, "12345")
        self.assertFalse(form.b_go.isEnabled())
        self.type(form, "123456")                                       # la sexta sigue sola
        self.assertTrue(wait(lambda: self.got))
        self.assertEqual(self.got[0].id, self.fake.user["id"])
        self.assertTrue(self.login.isVisible())
        self.assertEqual(self.acc.status(), CP.SIGNED_IN)

    def test_paste_fills_all(self):
        form = self.password()
        form.digits[0].setText("12 34 56")
        form.digits[0].textEdited.emit("12 34 56")
        self.assertTrue(wait(lambda: self.got))

    def test_wrong_code_says_so_and_empties(self):
        form = self.password()
        self.type(form, "000000")
        self.assertTrue(wait(lambda: form.msg.isVisible() and not form.busy))
        self.assertIn("no vale", form.msg.text())
        self.assertEqual(form.code(), "")
        self.assertNotIn("000000", form.msg.text())
        self.assertEqual(self.got, [])

    def test_expired_goes_back_to_the_password(self):
        form = self.password()
        for v in self.fake.vales.values():
            v["at"] -= 301
        self.type(form, "123456")
        self.assertTrue(wait(lambda: self.login.isVisible()))
        self.assertIn("contraseña", self.login.msg.text())
        self.assertEqual(self.got, [])

    def test_no_phone_opens_the_web(self):
        form = self.password()
        form.no_phone()
        self.assertEqual(self.opened, ["https://cuenta.ejemplo.test/entrar"])

    def test_back_to_password(self):
        form = self.password()
        self.type(form, "000000")
        self.assertTrue(wait(lambda: form.msg.isVisible() and not form.busy))
        form.b_back.click()
        self.assertTrue(wait(lambda: self.login.isVisible()))
        self.assertFalse(self.login.msg.isVisibleTo(self.host))        # el «no vale» no pasa a la contraseña

    def test_without_the_new_server_as_before(self):
        self.fake.totp = None
        self.fake.mfa = True
        self.login.f_email.setText("ana@ejemplo.test")
        self.login.f_pass.setText(PASSWORD)
        self.login.enter()
        self.assertTrue(wait(lambda: self.login.msg.isVisible()))
        self.assertIn("navegador", self.login.msg.text())
        self.assertIsNone(getattr(self.login, "_code_form", None))


class Notice(unittest.TestCase):
    def setUp(self):
        CC._NOTICES.clear()
        self.cfg = tempfile.mkdtemp(prefix="aviso_ui_")
        self.addCleanup(shutil.rmtree, self.cfg, True)
        self.fake = FakeAuth()
        self.addCleanup(self.fake.close)
        with open(os.path.join(self.cfg, CP.CONFIG), "w", encoding="utf-8") as f:
            f.write('{"server": "%s", "web": "https://cuenta.ejemplo.test"}' % self.fake.url)
        self.acc = CP.Account(self.cfg, self.fake.url, browser=lambda url: self.fail("sin navegador"))

    def test_hidden_without_anything_to_say(self):
        w = CC.NoticeLabel(self.acc)                                    # sin sesión
        self.assertTrue(w.isHidden())
        self.acc.sign_in_password("ana@ejemplo.test", PASSWORD)
        w.refresh()
        wait(lambda: False, 0.5)
        self.assertTrue(w.isHidden())                                   # sin la 023 en el servidor

    def test_required(self):
        self.acc.sign_in_password("ana@ejemplo.test", PASSWORD)
        self.fake.state = {"paso": "activar", "tiene": False, "codigos": 0, "modo": "todos"}
        opened = []
        w = CC.NoticeLabel(self.acc, open_url=opened.append)
        self.assertTrue(wait(lambda: w.notice is not None))
        self.assertEqual(w.notice["kind"], "required")
        self.assertIn("código del móvil", w.text.text())
        w.b_web.click()
        self.assertEqual(opened, ["https://cuenta.ejemplo.test/"])
        n = self.fake.count("/functions/v1/cuenta")
        again = CC.NoticeLabel(self.acc)                                # repintar no vuelve a preguntar
        self.assertEqual(again.notice["kind"], "required")
        self.assertEqual(self.fake.count("/functions/v1/cuenta"), n)

    def test_in_ajustes(self):
        import cuenta_ui as CU
        self.acc.sign_in_password("ana@ejemplo.test", PASSWORD)
        self.fake.state = {"paso": "ok", "tiene": True, "codigos": 0, "modo": "con_factor"}
        box = CU.AccountBox(self.cfg, self.acc, open_url=lambda u: None)
        self.addCleanup(box.deleteLater)
        self.assertTrue(wait(lambda: getattr(box, "two_step", None) is not None and box.two_step.notice is not None))
        self.assertEqual(box.two_step.notice["kind"], "codes")


if __name__ == "__main__":
    unittest.main()

"""Cambiar de usuario y «Este trabajo, ¿es tuyo?» (D-447/D-448) con el motor de verdad (`storage.people`), datos de prueba
y el servidor falso. PhootFlow no se vuelve a abrir: se apunta que se habría abierto."""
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
import cuenta_phootflow as CP  # noqa: E402
import usuario as U  # noqa: E402
import usuario_cuenta_ui as UC  # noqa: E402
import usuario_ui as UU  # noqa: E402
from storage import home as H  # noqa: E402
from storage import people as PE  # noqa: E402
from tests.fake_cuenta_server import USER, FakeAuth  # noqa: E402
from tests.test_usuario_cuenta import FakeShell, wait  # noqa: E402

LEO = {**USER, "id": "22222222-2222-4222-8222-222222222222", "email": "leo@example.test",
       "user_metadata": {"full_name": "Leo Mar", "name": "Leo Mar"}}


class Switching(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.mkdtemp(prefix="cambiar_")
        self.addCleanup(shutil.rmtree, tmp, True)
        p = mock.patch.dict(os.environ, {"APPDATA": os.path.join(tmp, "Roaming"), "USERPROFILE": os.path.join(tmp, "Usuario")})
        p.start()
        self.addCleanup(p.stop)
        H._left.clear()
        PE._cache.clear()
        self.addCleanup(H._left.clear)
        self.addCleanup(PE._cache.clear)
        self.cfg = H.data()
        os.makedirs(self.cfg, exist_ok=True)
        self.fake = FakeAuth()
        self.addCleanup(self.fake.close)
        with open(os.path.join(self.cfg, CP.CONFIG), "w", encoding="utf-8") as f:
            json.dump({"server": self.fake.url, "web": "https://cuenta.phootflow.test"}, f)
        self.approve, self.told, self.again = True, [], []
        from tests.login_helper import auto_login                               # entrar: correo y contraseña (D-466)
        self.enterContext(auto_login(email=lambda: self.fake.user["email"], cancel=lambda: not self.approve))

    def browser(self, url):
        if self.approve:
            threading.Thread(target=lambda: urllib.request.urlopen(self.fake.approve(url), timeout=5).read(),
                             daemon=True).start()

    def work(self):
        d = os.path.join(self.cfg, "vectores")
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, "logo.pfvector")
        with open(p, "w", encoding="utf-8") as f:
            f.write("{}")
        return p

    def make(self, signed=True):
        acc = CP.Account(self.cfg, browser=self.browser)
        if signed:
            acc.sign_in()
        sh = FakeShell(self.cfg)
        sh.show()
        ctl = UU.Ctl(sh, self.cfg)
        ctl.set_offline(False)
        scr = UC.install(ctl, account=acc, open_url=lambda u: None)
        scr._info = lambda *a: self.told.append(a)
        scr.relaunch = lambda: self.again.append(H.data())
        ctl.start()
        self.addCleanup(sh.close)
        self.addCleanup(ctl.stop)
        self.assertTrue(wait(lambda: ctl.snap.account != U.NO_SERVER))
        return ctl, scr

    def ana(self):
        """Ana, dueña de lo que hay."""
        self.file = self.work()
        acc = CP.Account(self.cfg, browser=self.browser)
        acc.sign_in()
        PE.adopt(self.cfg, acc.person().id, acc.person().name, True)
        self.ana_id = H._safe(acc.person().id)
        return self.make(signed=False)

    def pick(self, ctl, scr, key):
        scr.dialog = None
        ctl.do("change")
        self.assertTrue(wait(lambda: scr.dialog is not None))
        d = scr.dialog
        next(c for c in d.cards if c.key == key).click()
        d.b_go.click()
        return d

    def stages(self):
        d = os.path.join(H.base(), H.USERS_DIR)
        return [n for n in (os.listdir(d) if os.path.isdir(d) else []) if n.startswith(".entrando-")]

    # ---- quién es el dueño
    def test_first_person_without_work_is_never_asked(self):
        ctl, scr = self.make()
        self.assertTrue(wait(lambda: PE.current(self.cfg)))
        self.assertIsNone(scr.dialog)
        self.assertEqual(H.data(), self.cfg)

    def test_a_connected_drive_counts_as_somebody(self):
        with open(os.path.join(self.cfg, "drive_token.bin"), "wb") as f:
            f.write(b"x")
        self.assertTrue(U.unclaimed(self.cfg))                                   # no se le da a nadie sin preguntar

    def test_is_it_yours_yes(self):
        p = self.work()
        ctl, scr = self.make()
        self.assertTrue(wait(lambda: scr.dialog is not None))
        self.assertEqual(scr.dialog.head.text(), "Este trabajo, ¿es tuyo?")
        self.assertIn("no se borra", scr.dialog.body.text())
        scr.dialog.buttons["mine"].click()
        self.assertTrue(PE.current(self.cfg))
        self.assertEqual((H.data(), self.again), (self.cfg, []))                 # sigue donde estaba, sin reiniciar
        self.assertTrue(os.path.exists(p))
        scr.dialog = None
        ctl.watch.ask()
        wait(lambda: False, .6)
        self.assertIsNone(scr.dialog)                                            # una sola vez

    def test_is_it_yours_no(self):
        p = self.work()
        ctl, scr = self.make()
        self.assertTrue(wait(lambda: scr.dialog is not None))
        scr.dialog.buttons["apart"].click()
        self.assertEqual(len(self.again), 1)
        self.assertNotEqual(self.again[0], self.cfg)
        self.assertTrue(os.path.exists(p))                                       # lo de antes, intacto
        self.assertFalse(os.path.exists(os.path.join(self.cfg, CP.SECRET)))      # y sin la sesión de quien no es
        self.assertEqual(CP.Account(H.data()).status(), CP.SIGNED_IN)            # ya ha entrado en lo suyo
        self.assertTrue(U.unclaimed(H.data()))                                   # sigue esperando a su dueño

    def test_closing_the_question_changes_nothing(self):
        self.work()
        _ctl, scr = self.make()
        self.assertTrue(wait(lambda: scr.dialog is not None))
        scr.dialog.reject()
        self.assertIsNone(PE.current(self.cfg))
        self.assertTrue(U.unclaimed(self.cfg))                                   # se preguntará al abrir otra vez

    # ---- cambiar
    def test_switch_and_come_back(self):
        ctl, scr = self.ana()
        self.assertIn("change", [k for k, _t in ctl.entries()])
        self.fake.user = LEO
        d = self.pick(ctl, scr, UC.OTHER)
        self.assertFalse(next(c for c in d.cards if c.key == self.ana_id).isEnabled())
        self.assertTrue(wait(lambda: self.again))
        leo = H.data()
        self.assertNotEqual(leo, self.cfg)
        self.assertFalse(ctl.shell.isVisible())                                  # se cerró guardando
        self.assertEqual(CP.Account(leo).person().name, "Leo Mar")
        self.assertEqual(CP.Account(self.cfg).person().id, USER["id"])           # la de Ana sigue siendo suya
        self.assertEqual(os.listdir(os.path.dirname(self.file)), ["logo.pfvector"])
        self.assertFalse(self.stages())
        self.assertIsNone(PE.may_upload(leo))
        self.cfg = leo                                                           # abierto otra vez, con Leo
        ctl, scr = self.make(signed=False)
        self.fake.user = dict(USER)
        self.pick(ctl, scr, self.ana_id)
        self.assertTrue(wait(lambda: len(self.again) == 2))
        self.assertEqual(self.again[1], H.base())
        self.assertTrue(os.path.exists(self.file))

    def test_cancel_the_sign_in(self):
        ctl, scr = self.ana()
        self.approve = False
        self.pick(ctl, scr, UC.OTHER)
        self.assertTrue(wait(lambda: not scr.busy and not self.stages()))
        self.assertEqual((H.data(), self.again, self.told), (self.cfg, [], []))
        self.assertEqual(scr.acc.status(), CP.SIGNED_IN)
        self.assertTrue(ctl.shell.isVisible())

    def test_the_same_person_signs_in_again(self):
        ctl, scr = self.ana()
        self.pick(ctl, scr, UC.OTHER)
        self.assertTrue(wait(lambda: self.told))
        self.assertIn("ya está trabajando", self.told[0][1])
        self.assertTrue(wait(lambda: not self.stages()))
        self.assertEqual((H.data(), self.again), (self.cfg, []))
        self.assertEqual(scr.acc.status(), CP.SIGNED_IN)

    def test_somebody_else_confirms(self):
        ctl, scr = self.ana()
        PE._users()
        d = H.users()
        d["users"]["eva"] = {"name": "Eva", "since": time.time()}
        H._write_users(H.base(), d)
        self.fake.user = LEO
        self.pick(ctl, scr, "eva")
        self.assertTrue(wait(lambda: isinstance(scr.dialog, UC.AskDialog)))
        self.assertIn("Ha entrado Leo Mar", scr.dialog.head.text())
        scr.dialog.buttons[""].click()
        self.assertTrue(wait(lambda: not self.stages()))
        self.assertEqual((H.data(), self.again), (self.cfg, []))

    def test_unsaved_work_can_stop_it(self):
        ctl, scr = self.ana()
        self.fake.user = LEO
        ctl.shell.closeEvent = lambda e: e.ignore()                              # «hay algo sin guardar» › Cancelar
        self.pick(ctl, scr, UC.OTHER)
        self.assertTrue(wait(lambda: scr.stage is None and not scr.busy and not self.stages()))
        self.assertEqual((H.data(), self.again), (self.cfg, []))
        self.assertEqual(PE.current(self.cfg), self.ana_id)
        del ctl.shell.closeEvent

    def test_pending_is_said_before_switching(self):
        ctl, scr = self.ana()
        with mock.patch.object(PE, "pending", lambda cfg: {"files": 1, "bytes": 5, "text": ""}):
            ctl.do("change")
            self.assertTrue(wait(lambda: scr.dialog is not None))
        self.assertEqual(scr.dialog.left.text(), "Falta 1 archivo por subir a tu nube. Se queda en este equipo y se sube cuando "
                                                 "vuelvas a entrar.")
        scr.dialog.b_no.click()

    def test_another_person_signs_in_from_the_menu(self):
        """Ana salió y entra Leo con «Entrar»: lo abierto es de Ana, y se dice."""
        ctl, scr = self.ana()
        scr.acc.sign_out()
        self.fake.user = LEO
        ctl.do("enter")
        self.assertTrue(wait(lambda: scr.dialog is not None))
        self.assertIn("no se sube a tu nube", scr.dialog.body.text())
        self.assertEqual(PE.may_upload(self.cfg), PE.OTHER)
        scr.dialog.buttons["go"].click()
        self.assertTrue(wait(lambda: self.again))
        self.assertEqual(CP.Account(H.data()).person().name, "Leo Mar")
        self.assertEqual(CP.Account(self.cfg).status(), CP.SIGNED_OUT)


class Words(unittest.TestCase):
    def test_when(self):
        now = time.mktime((2026, 12, 26, 12, 0, 0, 0, 0, -1))                    # sábado
        self.assertEqual(U.when(now - 3600, now), "Entró hoy")
        self.assertEqual(U.when(now - 4 * 86400, now), "Entró el martes")
        self.assertTrue(U.when(now - 40 * 86400, now).startswith("Entró el 16 "))


if __name__ == "__main__":
    unittest.main()


class Staged(unittest.TestCase):
    """La cuenta de paso (cambiar de usuario, otra persona, clave olvidada) habla con el servidor igual que la de verdad:
    con la misma clave pública e identificador (sin ellos, el servidor real responde 401)."""

    def test_staged_account_keeps_anon_and_client_id(self):
        import cuenta_entrar_ui as CE
        tmp = tempfile.mkdtemp(prefix="paso_")
        self.addCleanup(shutil.rmtree, tmp, True)
        cfg, stage = os.path.join(tmp, "a"), os.path.join(tmp, "b")
        os.makedirs(cfg)
        os.makedirs(stage)
        fake = FakeAuth()
        self.addCleanup(fake.close)
        fake.apikey = "sb_publishable_de_prueba"
        with open(os.path.join(cfg, CP.CONFIG), "w", encoding="utf-8") as f:
            json.dump({"server": fake.url, "anon": fake.apikey, "client_id": "id-de-prueba"}, f)
        real = CP.Account(cfg)
        a = CE.staged(real, stage)
        self.assertEqual((a.anon, a.client_id, a.server), (real.anon, "id-de-prueba", real.server))
        self.assertFalse(os.path.exists(os.path.join(stage, CP.CONFIG)))
        self.assertFalse(a.tells)
        from tests.fake_cuenta_server import PASSWORD
        self.assertEqual(a.sign_in_password(USER["email"], PASSWORD).id, USER["id"])   # sin 401
        bare = CP.Account(stage, real.server)                                     # como antes: sin la clave pública
        self.assertRaises(CP.AccountError, bare.sign_in_password, USER["email"], PASSWORD)

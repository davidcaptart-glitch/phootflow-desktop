"""Entrar con correo y contraseña desde el propio programa (D-466), contra el servidor falso: la sesión, cada fallo con
su aviso, renovar y salir por su ruta, y que la contraseña no quede en ningún sitio. Nada sale de este equipo."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cuenta_phootflow as CP  # noqa: E402
from tests.fake_cuenta_server import PASSWORD, FakeAuth  # noqa: E402


class Password(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp(prefix="contrasena_")
        self.addCleanup(shutil.rmtree, self.cfg, True)
        self.fake = FakeAuth()
        self.addCleanup(self.fake.close)
        self.acc = CP.Account(self.cfg, self.fake.url, browser=lambda url: self.fail("sin navegador"))

    def everything_on_disk(self) -> bytes:
        out = b""
        for d, _s, names in os.walk(self.cfg):
            for n in names:
                with open(os.path.join(d, n), "rb") as f:
                    out += f.read()
        sess = CP.SecretFile(os.path.join(self.cfg, CP.SECRET)).read()
        return out + json.dumps(sess).encode()

    def test_enter_renew_and_leave_without_a_browser(self):
        p = self.acc.sign_in_password(" ANA@ejemplo.test ", PASSWORD)
        self.assertEqual(p.id, self.fake.user["id"])
        self.assertEqual(self.acc.status(), CP.SIGNED_IN)
        self.assertEqual(self.acc._session()["via"], "password")
        self.assertEqual(self.fake.count("/auth/v1/oauth/token"), 0)
        self.assertIsNotNone(self.acc.device())                                  # el dispositivo, igual
        self.assertNotIn(PASSWORD.encode(), self.everything_on_disk())           # nunca guardada
        old = self.acc._session()["access_token"]
        self.assertNotEqual(self.acc.access_token(force=True), old)              # renovar: por la ruta de Auth
        self.assertEqual(self.fake.count("/auth/v1/token"), 1)
        self.assertEqual(self.fake.count("/auth/v1/oauth/token"), 0)
        self.assertTrue(self.acc.sign_out())
        self.assertEqual(self.acc.status(), CP.SIGNED_OUT)

    def test_each_failure_says_what_happened_and_never_the_password(self):
        cases = []
        for setup, email, pw, err in (
                (lambda: None, "ana@ejemplo.test", "no-es-esta", CP.WrongCredentials),
                (lambda: None, "nadie@ejemplo.test", PASSWORD, CP.WrongCredentials),
                (lambda: setattr(self.fake, "unconfirmed", True), "ana@ejemplo.test", PASSWORD, CP.NotConfirmed),
                (lambda: setattr(self.fake, "mfa", True), "ana@ejemplo.test", PASSWORD, CP.SecondFactor)):
            self.fake.unconfirmed = self.fake.mfa = False
            self.fake.tries.clear()
            setup()
            with self.assertRaises(err) as e:
                self.acc.sign_in_password(email, pw)
            cases.append(str(e.exception))
            self.assertNotIn(pw, str(e.exception))
            self.assertNotIn(pw, repr(e.exception.__context__) if e.exception.__context__ else "")
            self.assertEqual(self.acc.status(), CP.SIGNED_OUT)
        self.assertEqual(cases[0], cases[1])                                     # no dice cuál de los dos falla

    def test_too_many_and_offline(self):
        for _ in range(5):
            self.assertRaises(CP.WrongCredentials, self.acc.sign_in_password, "ana@ejemplo.test", "x")
        self.assertRaises(CP.TooMany, self.acc.sign_in_password, "ana@ejemplo.test", PASSWORD)
        self.fake.close()
        self.assertRaises(CP.Offline, CP.Account(self.cfg, self.fake.url).sign_in_password, "ana@ejemplo.test", PASSWORD)

    def test_a_password_session_closed_elsewhere_ends_here(self):
        self.acc.sign_in_password("ana@ejemplo.test", PASSWORD)
        for f in self.fake.families:
            self.fake.families[f] = False
        self.assertRaises(CP.SessionRevoked, self.acc.access_token, True)
        self.assertEqual(self.acc.status(), CP.REVOKED)

    def test_an_old_oauth_session_still_renews_its_way(self):
        def browser(url):
            import threading
            import urllib.request
            threading.Thread(target=lambda: urllib.request.urlopen(self.fake.approve(url), timeout=5).read(),
                             daemon=True).start()
        acc = CP.Account(self.cfg, self.fake.url, browser=browser)
        acc.sign_in()
        self.assertEqual(acc._session()["via"], "oauth")
        acc.access_token(force=True)
        self.assertEqual(self.fake.count("/auth/v1/token"), 0)
        self.assertEqual(self.fake.count("/auth/v1/oauth/token"), 2)


if __name__ == "__main__":
    unittest.main()

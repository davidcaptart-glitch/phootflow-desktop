"""Dos pasos en el programa (D-491, trozo C), contra el servidor falso: la contraseña da un vale y no una sesión, el
código lo cambia por la sesión, cada fallo con su aviso, y nada del código ni del vale queda en el disco. También el
aviso para activarlo (`two_step_notice`). Nada sale de este equipo."""
import datetime
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cuenta_phootflow as CP  # noqa: E402
from tests.fake_cuenta_server import PASSWORD, FakeAuth  # noqa: E402

EMAIL = "ana@ejemplo.test"


class Code(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp(prefix="codigo_")
        self.addCleanup(shutil.rmtree, self.cfg, True)
        self.fake = FakeAuth()
        self.addCleanup(self.fake.close)
        self.fake.totp = "123456"
        self.acc = CP.Account(self.cfg, self.fake.url, browser=lambda url: self.fail("sin navegador"))

    def on_disk(self) -> bytes:
        out = b""
        for d, _s, names in os.walk(self.cfg):
            for n in names:
                with open(os.path.join(d, n), "rb") as f:
                    out += f.read()
        sess = CP.SecretFile(os.path.join(self.cfg, CP.SECRET)).read()
        return out + json.dumps(sess).encode()

    def ticket(self) -> CP.CodeNeeded:
        with self.assertRaises(CP.CodeNeeded) as c:
            self.acc.sign_in_password(EMAIL, PASSWORD)
        return c.exception

    def test_server_without_020_sends_to_the_browser(self):
        self.fake.sin_020 = True
        with self.assertRaises(CP.SecondFactor) as c:
            self.acc.sign_in_password(EMAIL, PASSWORD)
        self.assertIn("navegador", str(c.exception))
        self.assertNotIsInstance(c.exception, CP.CodeNeeded)

    def test_password_gives_a_ticket_not_a_session(self):
        t = self.ticket()
        self.assertIsInstance(t, CP.SecondFactor)                       # lo de antes sigue sirviendo
        self.assertTrue(t.ticket.startswith("v1."))
        self.assertEqual(t.expires, 300)
        self.assertEqual(self.acc.status(), CP.SIGNED_OUT)
        self.assertNotIn(t.ticket.encode(), self.on_disk())

    def test_the_code_gives_the_session(self):
        t = self.ticket()
        p = self.acc.sign_in_code(t.ticket, " 123 456 ")
        self.assertEqual(p.id, self.fake.user["id"])
        self.assertEqual(self.acc.status(), CP.SIGNED_IN)
        self.assertIsNotNone(self.acc.device())
        disk = self.on_disk()
        for secret in (b"123456", t.ticket.encode(), PASSWORD.encode()):
            self.assertNotIn(secret, disk)

    def test_each_failure_says_what_to_do(self):
        t = self.ticket()
        with self.assertRaises(CP.WrongCode) as e:
            self.acc.sign_in_code(t.ticket, "000000")
        self.assertNotIn("000000", str(e.exception))
        for bad in ("12345", "abcdef", ""):
            self.assertRaises(CP.WrongCode, self.acc.sign_in_code, t.ticket, bad)
        self.assertEqual(self.fake.count("/functions/v1/cuenta"), 2)       # lo mal escrito no llega al servidor
        self.acc.sign_in_code(t.ticket, "123456")
        self.acc.sign_out()
        self.assertRaises(CP.CodeExpired, self.acc.sign_in_code, t.ticket, "123456")   # un vale, una vez
        self.fake.vales[self.ticket().ticket]["at"] -= 301
        last = list(self.fake.vales)[-1]
        self.assertRaises(CP.CodeExpired, self.acc.sign_in_code, last, "123456")

    def test_without_the_new_server_it_is_as_before(self):
        self.fake.totp = None
        self.fake.mfa = True
        with self.assertRaises(CP.SecondFactor) as e:
            self.acc.sign_in_password(EMAIL, PASSWORD)
        self.assertNotIsInstance(e.exception, CP.CodeNeeded)

    def test_state(self):
        self.fake.totp = None
        self.acc.sign_in_password(EMAIL, PASSWORD)
        self.assertIsNone(self.acc.two_step_state())                    # sin la 023 en el servidor
        self.fake.state = {"paso": "ok", "tiene": False, "codigos": 0, "modo": "todos",
                           "obligatorio_desde": "2027-01-20T00:00:00Z", "retirada": None}
        st = self.acc.two_step_state()
        self.assertEqual(st["modo"], "todos")
        self.assertEqual(CP.two_step_notice(st, datetime.datetime(2027, 1, 10, tzinfo=datetime.timezone.utc))["kind"],
                         "soon")


class Notice(unittest.TestCase):
    now = datetime.datetime(2027, 1, 10, 12, tzinfo=datetime.timezone.utc)

    def n(self, **st):
        return CP.two_step_notice(st, self.now)

    def test_cases(self):
        self.assertIsNone(CP.two_step_notice(None))
        self.assertIsNone(self.n(paso="ok", tiene=True, codigos=7))
        self.assertIsNone(self.n(paso="ok", tiene=False, modo="con_factor"))      # no obligatorio: nada que avisar
        self.assertEqual(self.n(paso="activar")["kind"], "required")
        self.assertEqual(self.n(paso="poner_movil")["kind"], "required")
        self.assertEqual(self.n(paso="ok", tiene=True, codigos=0)["kind"], "codes")
        s = self.n(paso="ok", tiene=False, obligatorio_desde="2027-01-11T00:00:00Z")
        self.assertEqual(s["kind"], "soon")
        self.assertIn("1 día ", s["text"])
        self.assertIn("20 días", self.n(paso="ok", tiene=False, obligatorio_desde="2027-01-30T00:00:00Z")["text"])
        self.assertEqual(self.n(paso="ok", tiene=False, obligatorio_desde="2027-01-01T00:00:00Z")["kind"], "required")
        self.assertIsNone(self.n(paso="ok", tiene=False, obligatorio_desde="mañana"))
        self.assertEqual(self.n(paso="activar")["path"], "/")


if __name__ == "__main__":
    unittest.main()

"""«¿En qué vas a trabajar?»: una vez, solo lo que se puede elegir, y con el gratuito manda quien lo lleva."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

import derechos as D  # noqa: E402
import env_choice as EC  # noqa: E402
import shell_welcome_host as WH  # noqa: E402
from tests.shell_frame_case import FrameCase, pump  # noqa: E402

ENVS = D.ENTORNOS_APP


class Ent:
    rule = True

    def __init__(self, paid=(), now=None):
        self.has, self.now = list(paid), now

    def free_info(self):
        return {"gratuito": self.now, "tiene": self.has, "turnos": None}


class Choices(unittest.TestCase):
    def test_without_the_rule_only_locks_count(self):
        k = EC.choices(ENVS, None, lambda m: m in ("forms", "sculpt", "render", "fashion"))
        self.assertEqual(k, {"PF-PHO": EC.OPEN, "PF-CRV": EC.OPEN, "PF-FSH": EC.OPEN, "PF-3D": EC.NO})

    def test_free_and_paid_never_mix(self):
        def no(_m):
            return False
        self.assertEqual(set(EC.choices(ENVS, Ent(), no).values()), {EC.FREE})
        self.assertEqual([c for c, k in EC.choices(ENVS, Ent(now="PF-CRV"), no).items() if k == EC.FREE], ["PF-CRV"])
        self.assertEqual([c for c, k in EC.choices(ENVS, Ent(paid=("PF-CRV",), now="PF-CRV"), no).items() if k != EC.NO], ["PF-CRV"])
        k = EC.choices(ENVS, Ent(paid=("PF-3D",)), no)
        self.assertEqual((k["PF-3D"], k["PF-PHO"]), (EC.PAID, EC.NO))


class Screen(FrameCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(EC.drop, self.sh)
        self.then = []

    def ask(self, kinds=None):
        with mock.patch.object(EC, "_kinds", return_value=kinds or {c: EC.OPEN for c in ENVS}):
            ok = EC.ask(self.sh, lambda: (self.then.append(1), WH.show(self.sh)))
        pump(10)
        return ok

    def test_off_never_asks(self):
        self.assertFalse(self.ask())
        self.assertIsNone(getattr(self.sh, "env_choice", None))

    def test_asked_once_and_it_changes_the_environment(self):
        f = self.on()
        self.assertTrue(self.ask())
        scr = self.sh.env_choice
        self.assertTrue(EC.is_shown(self.sh) and WH.is_shown(self.sh) and not f.b_export.isVisible())
        self.assertEqual(scr.chosen(), f.environment())                 # empieza en el de lo que hay
        self.assertFalse(any(scr.cards[n].isEnabled() for n in ("Music",)))
        scr.cards["PF-3D"].click()
        self.assertIn("3D Design", scr.go.text())
        self.assertNotEqual(f.environment(), "PF-3D")                   # hasta el botón no cambia nada
        scr.go.click()
        pump(10)
        self.assertEqual((f.environment(), self.then, EC.is_shown(self.sh)), ("PF-3D", [1], False))
        self.assertFalse(self.ask())

    def test_with_the_keyboard(self):
        f = self.on()
        self.ask()
        scr = self.sh.env_choice
        scr.cards["PF-PHO"].setChecked(True)
        scr.cards["PF-PHO"].setFocus()
        QTest.keyClick(scr.cards["PF-PHO"], Qt.Key_Right)
        self.assertEqual(scr.chosen(), "PF-CRV")
        QTest.keyClick(scr.cards["PF-CRV"], Qt.Key_Return)
        pump(10)
        self.assertEqual(f.environment(), "PF-CRV")

    def test_one_possible_is_not_a_question(self):
        f = self.on()
        self.assertFalse(self.ask({c: EC.PAID if c == "PF-FSH" else EC.NO for c in ENVS}))
        self.assertEqual(f.environment(), "PF-FSH")

    def test_the_free_one_waits_for_the_yes(self):
        import entorno_gratuito_ui as EGU
        f = self.on()
        self.ask({c: EC.FREE for c in ENVS})
        scr, got = self.sh.env_choice, []
        self.assertIn("gratis", scr.go.text())
        scr.cards["PF-CRV"].click()
        with mock.patch.object(EGU, "pick", lambda _s, code, done: got.append((code, done)) or True):
            scr.go.click()
        self.assertTrue(EC.is_shown(self.sh) and not self.then)         # sin conexión o con un «no», aquí se sigue
        got[0][1]()
        self.assertEqual((got[0][0], f.environment(), self.then), ("PF-CRV", "PF-CRV", [1]))

    def test_choosing_it_elsewhere_counts(self):
        f = self.on()
        f._pick_env("PF-FSH")
        self.assertFalse(self.ask())

    def test_it_fits_a_laptop(self):
        self.on()
        self.sh.resize(1366, 768)
        pump(10)
        w = self.sh.width()
        self.ask()
        self.assertEqual((self.sh.width(), self.sh.env_choice.scroll.verticalScrollBar().maximum()), (w, 0))

    def test_after_the_first_time_entry(self):
        self.on()
        self.sh.first_run = None
        with mock.patch.object(EC, "_kinds", return_value={c: EC.OPEN for c in ENVS}):
            WH._first_run_done(self.sh)
        self.assertTrue(EC.is_shown(self.sh))
        self.sh.env_choice.go.click()
        pump(10)
        self.assertIs(self.sh.stack.currentWidget(), self.sh.welcome)


if __name__ == "__main__":
    unittest.main()

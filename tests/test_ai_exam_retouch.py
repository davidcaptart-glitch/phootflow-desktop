"""La tanda de retoques del examen (D-426): parte de un diseño hecho y comprueba también lo que NO debía cambiar.
Proveedor falso; diseños inventados."""
import tests._qt_env  # noqa: E402,F401

import tempfile
import unittest

from ai_system import battery as BT
from ai_system import budget as BU
from ai_system import exam as X
from ai_system import providers as PV
from tests.test_ai_errand import call, setUpModule, tearDownModule  # noqa: F401


def case(cid):
    return next(c for c in X.cases("retoque") if c["id"] == cid)


def turn(*calls):
    return PV.Turn(stop=PV.TOOLS, calls=list(calls))


class Retouch(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        BU.Budget(self.cfg).set_limits(1.0, 10.0)

    def run_case(self, cid, script):
        return BT.run_case(self.cfg, case(cid), PV.FakeProvider(script), "graphics")

    def test_separate_round_with_its_own_fingerprint(self):
        self.assertEqual(len(X.cases("retoque")), 8)
        self.assertTrue(X.frozen())
        self.assertEqual(X.RUN_AS["retoque"], "graphics")

    def test_only_the_format_changes(self):
        r = self.run_case("rt-formato-historia", [turn(call("graphics__doc__resize", size="Story / Reel")),
                                                  turn(call("finish", summary="En formato historia."))])
        self.assertTrue(r["ok"], r["why"])

    def test_every_start_design_is_clean(self):
        import graphics_ai_core as GC
        for c in X.cases("retoque"):
            d = BT.start_design(c["start"])
            errs = [i for i in GC.check(d, GC.Ctx())["issues"] if i["severity"] == "error"]
            self.assertEqual(errs, [], c["id"])

    def test_an_unasked_color_fails(self):
        import copy
        d = BT.start_design(case("rt-formato-historia")["start"])
        sub = next(e["id"] for e in BT._elements(d) if e.get("text") == "Temporada 26-27")
        real = BT.start_design
        BT.start_design = lambda spec: copy.deepcopy(d)
        self.addCleanup(setattr, BT, "start_design", real)
        script = [turn(call("graphics__doc__resize", size="Story / Reel"),
                       call("graphics__el__set_color", id=sub, color="#FF0000")),
                  turn(call("finish", summary="Hecho.")), turn(call("finish", summary="Hecho."))]
        r = self.run_case("rt-formato-historia", script)
        self.assertFalse(r["ok"])
        self.assertTrue(any("cambió el color de «Temporada 26-27»" in w for w in r["why"]), r["why"])

    def test_what_was_asked_is_checked(self):
        r = self.run_case("rt-equipo-grande", [turn(call("finish", summary="Nada."))])
        self.assertTrue(any("no está más grande" in w for w in r["why"]), r["why"])


if __name__ == "__main__":
    unittest.main()

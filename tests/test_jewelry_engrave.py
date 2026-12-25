"""Grabar en una joya: con «Grabar y relieve» de FORMS (`relief_art`, `forms.relief`), sin motor propio (D-383, D-386)."""
import math
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"))
from PySide6.QtWidgets import QApplication  # noqa: E402

import relief_art as RA  # noqa: E402
from forms import doc as D  # noqa: E402
from forms import engine as E  # noqa: E402
from forms import relief as FR  # noqa: E402
from jewelry import checks as C  # noqa: E402
from jewelry import hand as HD  # noqa: E402
from jewelry import make as MK  # noqa: E402
from jewelry import project as PJ  # noqa: E402
from jewelry import rings as R  # noqa: E402
from jewelry import shop as SH  # noqa: E402
from jewelry import words as W  # noqa: E402
from tests import forms_parts as P  # noqa: E402

APP = QApplication.instance() or QApplication([])
MM = {"polish_out": 0.1, "polish_in": 0.05, "extra": 0.4, "seat_mode": "cut", "band": 1.0, "thin": 0.8}


def shop():
    s = SH.new("Prueba")
    for k, v in MM.items():
        SH.put(s, k, v)
    for m in ("silver925",):
        SH.put(s, "shrink", 1.5, m)
        SH.put(s, "density", 10.3, m)
    return s


def write(engine, ring, at, words, size, depth=0.3, on=False, **kw):
    """La joya con esas letras en la cara que pasa por `at` (ejes de FORMS), como lo haría FORMS."""
    part = D.clean_part(D.first(R.document(ring)))
    a = P.call(engine, part)
    f = min((f for f in a["topology"]["faces"] if f.get("ref")), key=lambda f: math.dist(f["center"], at))
    art = RA.text(words, size)
    D.add(part, "relief", face=f["ref"], p=list(at if on else f["center"]), art=art, shapes=FR.packed(RA.regions(art)), name="Grabar", **{**FR.START, "depth": depth, **kw})
    return HD.take(ring, part, None, R.SINKS[0])[0], f


class Datos(unittest.TestCase):
    def test_what_is_said(self):
        ring = R.clean({"kind": "bracelet", "base": "plate"})
        cut = lambda left, past=False: ({"what": "Ana", "left": left, "past": past},)  # noqa: E731
        say = lambda c, lim: [(i.code, i.level) for i in C.engraved(ring, c, lim)]  # noqa: E731
        self.assertEqual(say(cut(1.1), {"thin": 0.8}), [])
        self.assertEqual(say(cut(0.5), {"thin": 0.8}), [("engrave", C.ASK)])
        self.assertEqual(say(cut(0.5), {}), [("engrave", C.MISSING)])
        self.assertEqual(say(cut(0.0), {}), [("engrave", C.STOP)])
        self.assertEqual(say(cut(1.1, True), {"thin": 0.8}), [("engrave_past", C.ASK)])
        self.assertEqual(say(cut(None), {}), [])                                               # en relieve no quita metal
        for c, lim in ((cut(0.5), {"thin": 0.8}), (cut(0.5), {}), (cut(0.0), {}), (cut(1.0, True), {})):
            for i in C.engraved(ring, c, lim):
                self.assertTrue(all(W.issue(i)))
                self.assertIn(i.code, W.WHY)


@unittest.skipUnless(P.HAS, P.WHY)
class DeVerdad(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()
        cls.addClassCleanup(cls.e.close)

    def job(self, ring):
        return MK.Job(self.e, {**PJ.new(ring=ring), "ring": ring}, shop())

    def test_every_flat_piece(self):
        for kind, base, at, size in (("pendant", "medal", (0, 0, 9), 3.0), ("pendant", "medal", (0, 0, -9), 3.0), ("pendant", "bar", (0, 0, 9), 1.0), ("pendant", "blank", (0, 0, 9), 3.0),
                                     ("bracelet", "plate", (0, 0, 9), 3.0), ("earrings", "blank", (0, 0, 9), 2.0)):
            with self.subTest(kind=kind, base=base, at=at):
                bare = R.clean({"kind": kind, "base": base, "metal": "silver925"})
                ring, _f = write(self.e, bare, at, "Ana", size)
                self.assertEqual(HD.rows(ring)[1:], [("Grabar", "FORMS", "forms")])
                a, b = self.job(bare), self.job(ring)
                self.assertLess(b.finished().volume, a.finished().volume - 0.1)
                gone = [x.finished().parts[""].volume for x in (a, b)]
                deep = [x.cast().parts[""].volume for x in (a, b)]
                self.assertAlmostEqual((deep[0] - deep[1]) / (gone[0] - gone[1]), 0.4 / 0.3, 2)       # en la cera, lo que se irá al pulir de más
                self.assertAlmostEqual(b.finished().cuts[0]["left"], bare["body"]["t"] - 0.3, 3)
                with tempfile.TemporaryDirectory() as d:
                    b.write_print(os.path.join(d, "a.stl"))

    def test_inside_a_ring_in_two_sizes(self):
        bare = R.clean({"size": 54, "metal": "silver925", "band": {"type": "flat", "width": 4, "thick": 1.8}})
        ring, _f = write(self.e, bare, (0, 0, -R.values(bare)["radio"]), "Ana 2027", 1.6, 0.25, on=True)
        k = next(x for x in HD.form(ring)["extras"] if x["type"] == "relief")
        self.assertTrue(HD.inside(ring, k["p"]))
        self.assertFalse(HD.inside(ring, [0, 0, R.values(bare)["aro_fuera"]]))
        took = []
        for size in (54.0, 60.0):
            r = R.resized(ring, size)
            q = next(x for x in HD.form(r)["extras"] if x["type"] == "relief")["p"]
            self.assertAlmostEqual(math.hypot(q[0], q[2]), R.values(r)["radio"], 6)
            with_, no = self.job(r), self.job(HD.without(r, form_too=True))
            took.append(no.finished().volume - with_.finished().volume)
            self.assertGreater(no.cast().volume - with_.cast().volume, 1.15 * took[-1])
            self.assertAlmostEqual(with_.finished().cuts[0]["left"], 1.55, 2)
            self.assertAlmostEqual(MK.inner_size(with_.finished().pos), size, delta=0.02)
        self.assertAlmostEqual(took[0], took[1], delta=0.03 * took[0])                         # las mismas letras en otra talla

    def test_on_a_bangle_and_on_a_ring(self):
        for bare, at in ((R.clean({"kind": "bracelet", "base": "closed", "metal": "silver925"}), "radio_frente"), (R.clean({"metal": "silver925", "band": {"type": "flat", "width": 4, "thick": 1.8}}), "aro_fuera")):
            v = R.values(bare)
            z = v[at] + (v["grueso"] - v["centro"] if at == "radio_frente" else 0)
            ring, _f = write(self.e, bare, (0, 0, z), "Ana", 1.6, 0.25, on=True, way="straight" if at == "radio_frente" else "wrap")
            a, b = self.job(bare).finished(), self.job(ring).finished()
            self.assertLess(b.volume, a.volume - 0.1)
            r = R.resized(ring, bare["size"] + 6)
            self.assertLess(self.job(r).finished().volume, self.job(HD.without(r, form_too=True)).finished().volume - 0.1)

    def test_too_deep_is_said(self):
        bare = R.clean({"kind": "bracelet", "base": "plate", "metal": "silver925"})
        ring, _f = write(self.e, bare, (0, 0, 9), "Ana", 3.0, 0.8)
        got = [i for i in self.job(ring).issues() if i.code == "engrave"]
        self.assertEqual([(i.level, round(i.value, 2)) for i in got], [(C.ASK, 0.6)])


if __name__ == "__main__":
    unittest.main()

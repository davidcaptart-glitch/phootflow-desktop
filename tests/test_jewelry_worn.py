"""«Verla puesta» (Joyeria5, D-383): dónde cae cada joya en el maniquí y la pantalla de Fotos."""
import os
import tempfile
import unittest
from unittest import mock

import numpy as np
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QPushButton

from body3d import source as BS
from jewelry import look as L
from jewelry import photos as P
from jewelry import pieces as PC
from jewelry import quick as Q
from jewelry import rings as R
from jewelry import worn as WN
from tests.test_jewelry_pieces_view import Pieces as _Pieces


def put(kind, base, **kw):
    r = R.clean({"kind": kind, "base": base, **kw})
    metal, _g = WN._own(r, Q.mesh(r))
    w = WN.ON[kind](r, metal)
    return r, w, np.concatenate([(m[0] - w["from"]) @ w["m"] + w["at"] for m in metal])


class Rules(unittest.TestCase):
    def test_a_ring_is_not_worn_yet_and_a_very_long_chain_neither(self):
        self.assertFalse(WN.possible(R.clean({})))
        with self.assertRaises(ValueError):
            WN.scene(R.clean({}), {})
        r = R.clean({"kind": "pendant", "base": "bezel"})
        with self.assertRaises(ValueError):
            WN._on_neck({**r, "size": 1100.0}, [])

    def test_a_pair_wears_only_one(self):
        r = R.clean({"kind": "earrings", "base": "stud"})
        metal, gems = WN._own(r, Q.mesh(r))
        pts = np.concatenate([m[0] for m in metal])
        self.assertLess(np.ptp(pts[:, 0]), PC.width(r) + 1.5)
        self.assertLess(abs(pts[:, 0].mean()), 1.0)
        self.assertEqual(len(gems), 1)


@unittest.skipUnless(BS.ready(), "sin los archivos del cuerpo")
class OnTheBody(unittest.TestCase):
    def test_the_chain_keeps_its_length_hangs_lower_when_longer_and_stays_outside(self):
        pos, nrm = WN._neck()["all"]
        low = 1e9
        for n in (*WN.CHAINS, 1000):
            c = WN._drape(float(n), 0.7)
            self.assertLess(abs(WN._long(c) / n - 1), 0.03, n)
            self.assertLess(c[0][1], low)
            low = c[0][1]
            self.assertAlmostEqual(c[0][0], 0, delta=1.0)
            q = WN._near(c, pos)
            self.assertGreater(np.einsum("ij,ij->i", c - pos[q], nrm[q]).min(), -0.8, n)
        with self.assertRaises(ValueError):
            WN._drape(300.0, 0.7)

    def test_every_pendant_rests_on_the_chest_without_going_in(self):
        pos, nrm = WN._neck()["all"]
        for base in PC.BASES["pendant"]:
            _r, w, pts = put("pendant", base)
            q = WN._near(pts, pos)
            d = np.einsum("ij,ij->i", pts - pos[q], nrm[q])
            self.assertGreater(d.min(), -0.3, base)
            self.assertLess(d.min(), 4.0, base)
            self.assertLess(pts[:, 1].min(), w["at"][1], base)

    def test_every_earring_is_at_the_lobe_and_hangs_down(self):
        hole, _out = WN._ear()
        for base in PC.BASES["earrings"]:
            _r, _w, pts = put("earrings", base)
            self.assertLess(np.linalg.norm(pts - hole, axis=1).min(), 5.0, base)
        for base in ("hook", "hoop", "long"):
            _r, _w, pts = put("earrings", base)
            self.assertLess(pts[:, 1].mean(), hole[1] - 3, base)

    def test_every_bracelet_goes_round_the_wrist_it_was_made_for(self):
        for base in PC.BASES["bracelet"]:
            for size in (150.0, 180.0):
                r, w, pts = put("bracelet", base, size=size)
                skin, o = w["skin"][0], w["at"]
                axis = w["m"][1]
                near = lambda p: p[np.abs((p - o) @ axis) < 3]  # noqa: E731
                flat = lambda p: np.column_stack([(p - o) @ w["m"][0], (p - o) @ w["m"][2]])  # noqa: E731
                arm = flat(near(skin))
                arm = arm[np.hypot(*arm.T) < 60]
                room = WN._rim(flat(pts), np.min) - WN._rim(WN._even(WN._hull(np.column_stack([arm, arm[:, 0] * 0]), np.zeros(3), np.array([1.0, 0, 0]), np.array([0, 1.0, 0])), 720), np.max)
                self.assertGreater(np.nanmin(room), -0.6, (base, size))
                girth = WN._long(WN._hull(np.column_stack([arm, arm[:, 0] * 0]), np.zeros(3), np.array([1.0, 0, 0]), np.array([0, 1.0, 0])))
                self.assertLess(abs(girth / r["size"] - 1), 0.12, (base, size))

    def test_the_scene_carries_body_shirt_and_jewel(self):
        r = R.clean({"kind": "pendant", "base": "bezel"})
        sc = WN.scene(r, Q.mesh(r), "white")
        self.assertEqual({o["id"] for o in sc["nodes"]}, {"body", "shirt", "chain", "ring", "stone"})
        for k in WN.VIEWS:
            self.assertEqual(WN.shot(sc, r, k, (300, 200))["size"], [300, 200])


class Screen(_Pieces):
    """La pantalla, con un maniquí de mentira."""

    def setUp(self):
        super().setUp()
        self.asked = []

        def worn(ring, shirt, bg, sizes, each, bad):
            self.asked.append((ring["size"], shirt, bg))
            for k, (w, h) in sizes.items():
                im = QImage(w, h, QImage.Format_RGB32)
                im.fill(0)
                each(k, im)
        self.v.worn = worn
        self.ready = True
        p = mock.patch.object(WN, "ready", lambda: self.ready)
        p.start()
        self.addCleanup(p.stop)

    def buttons(self):
        return [b.text() for b in self.v.photos.side.findChildren(QPushButton)]

    def open(self, kind, base):
        v = self.start(kind, base)
        v.resize(1200, 760)
        v.show()
        v.frame.go("photos")
        v.photos._set("on", True)
        return v.photos

    def test_each_jewel_goes_to_its_place(self):
        for kind, where in (("pendant", "Cuello"), ("earrings", "Oreja"), ("bracelet", "Muñeca")):
            p = self.open(kind, next(iter(PC.BASES[kind])))
            self.wait(lambda: self.asked)
            self.assertIs(p.currentWidget(), p.worn)
            self.assertIn(where, self.buttons())
            self.assertIn("Sin maniquí", self.buttons())
            self.assertEqual("La cadena".upper() in self.texts(p.side), kind == "pendant")
            self.assertEqual(p.next()[0], "Hacer las 3 fotos")
            self.asked.clear()

    def test_chain_and_shirt_paint_again_and_chain_is_the_jewels_own(self):
        p = self.open("pendant", "bezel")
        self.wait(lambda: self.asked)
        self.v.edit(lambda x: x.update(size=600.0), "La cadena")
        self.wait(lambda: self.asked[-1][0] == 600.0)
        p._set("shirt", "white")
        self.wait(lambda: self.asked[-1][1] == "white")
        self.v.undo()
        self.assertEqual(self.v.ring["size"], 450.0)

    def test_without_the_mannequin_nothing_downloads_alone(self):
        self.ready = False
        with mock.patch.object(BS, "install") as got:
            p = self.open("earrings", "stud")
            self.assertIn("Bajarlo", self.buttons())
            self.assertIn("45 MB", self.texts(p.side))
            self.assertEqual(p.next()[0], "")
            got.assert_not_called()

    def test_a_ring_has_no_mannequin(self):
        self.v.new_project({})
        self.wait(self.v.solid_ok)
        self.v.frame.go("photos")
        self.v.photos._set("on", True)
        self.assertIs(self.v.photos.currentWidget(), self.v.photos.every)
        self.assertNotIn("Sin maniquí", self.buttons())

    def test_the_three_photos_are_labelled_and_named(self):
        p, got = self.open("pendant", "bezel"), []
        with mock.patch.object(p, "run", lambda tasks, done: got.extend(tasks)):
            self.v.ask_folder = lambda t: tempfile.gettempdir()
            p.make_worn()
        self.assertEqual([t["what"] for t in got], ["worn-main", "worn-near", "worn-side"])
        self.assertEqual(len({t["name"] for t in got}), 3)

    def test_photos_show_what_was_made_by_hand(self):
        """Lo grabado o esculpido está en los trozos del motor, no en el dibujo rápido."""
        self.start("pendant", "medal")
        seen = []
        real = L.scene
        with mock.patch.object(L, "scene", lambda parts, r, **k: seen.append(parts) or real(parts, r, **k)):
            P.scene(self.v.ring, parts=self.v.parts("finished")[0])
        self.assertIs(seen[0], self.v.parts("finished")[0])


for _k in [k for k in dir(_Pieces) if k.startswith("test_")]:   # las de la otra ventana no se repiten aquí
    setattr(Screen, _k, None)
del _Pieces

if __name__ == "__main__":
    unittest.main()

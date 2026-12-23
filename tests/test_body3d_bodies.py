"""Los cuerpos de partida, medidos en mm, y los guardados con nombre."""
import os
import tempfile
import unittest

import numpy as np

from body3d import bodies as BB
from body3d import figure as F
from body3d import source as BS
from body3d import wear as W


class Saved(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.cfg = t.name

    def test_save_rename_and_put_away(self):
        self.assertEqual(BB.listing(self.cfg), [])
        a = BB.save(self.cfg, "  Luis ", BB.start("male", "strong", {"height_mm": 1820}))
        BB.save(self.cfg, "Ana", BB.start("female"))
        self.assertEqual([(b["name"], b["spec"]["height_mm"]) for b in BB.listing(self.cfg)], [("Ana", 1660), ("Luis", 1820)])
        b = BB.save(self.cfg, "luis", BB.start("male", "slim"))                              # el mismo nombre: se pone al día
        self.assertEqual((b["id"], len(BB.listing(self.cfg))), (a["id"], 2))
        BB.remove(self.cfg, a["id"])
        self.assertEqual([x["name"] for x in BB.listing(self.cfg)], ["Ana"])
        self.assertTrue(os.path.isfile(os.path.join(BB.folder(self.cfg), "quitados", a["id"] + ".json")))

    def test_only_adults_with_a_name(self):
        with self.assertRaises(F.BodyError):
            BB.save(self.cfg, "x", {"sex": "male", "height_mm": 1200})
        with self.assertRaises(F.BodyError):
            BB.save(self.cfg, "  ", {})
        os.makedirs(BB.folder(self.cfg))
        for n, t in (("a", "{"), ("b", '{"name": "x", "spec": {"height_mm": 900}}'), ("c", "[]")):
            with open(os.path.join(BB.folder(self.cfg), n + ".json"), "w", encoding="utf-8") as f:
                f.write(t)
        self.assertEqual(BB.listing(self.cfg), [])
        self.assertEqual(len(os.listdir(BB.folder(self.cfg))), 3)                            # no se tocan

    def test_start_keeps_the_rest(self):
        s = BB.start("female", "medium", {"height_mm": 1700, "shape": {"arm": 0.4}, "bust": 0.8})
        self.assertEqual((s["height_mm"], s["shape"], s["bust"], BB.preset_of(s)), (1700, {"arm": 0.4}, 0.8, "medium"))
        self.assertEqual(BB.preset_of({**s, "weight": 0.52}), "")
        self.assertEqual(BB.with_sex(s, "male")["height_mm"], 1700)
        self.assertEqual(BB.with_sex(BB.start("female"), "male")["height_mm"], F.HEIGHT["male"])


@unittest.skipUnless(BS.ready(), "sin los archivos del cuerpo")
class Measured(unittest.TestCase):
    def test_strong_is_not_muscular(self):
        """«Musculado» es seco (más pecho y brazo, menos cintura); «Fuerte», ancho. En mm, para que se vea."""
        for sex, chest, arm, waist in (("male", 100, 40, 15), ("female", 50, 15, 60)):
            a, b = (F.figure(BB.start(sex, k)).measures() for k in ("strong", "muscular"))
            self.assertGreater(b["chest"] - a["chest"], chest, sex)
            self.assertGreater(b["arm"] - a["arm"], arm, sex)
            self.assertGreater(a["waist"] - b["waist"], waist, sex)

    def test_five_are_different(self):
        for sex in F.SEX:
            m = {k: F.figure(BB.start(sex, k)).measures() for k in BB.PRESETS}
            for x in ("waist", "arm"):
                self.assertLess(m["slim"][x], m["medium"][x] - 15)
                self.assertGreater(m["heavy"][x], m["medium"][x] + 35)
            self.assertGreater(m["heavy"]["waist"], m["strong"]["waist"] + 80)

    def test_firm_lifts_and_bust_grows(self):
        def tip(**kw):
            f = F.figure({"sex": "female", "bust": 0.9, **kw})
            p = f.v[:f.base.nb]
            q = p[(p[:, 1] > 1000) & (p[:, 1] < 1350) & (np.abs(p[:, 0]) < 200)]
            return q[q[:, 2].argmax()]
        self.assertGreater(tip(firm=1.0)[1], tip(firm=0.0)[1] + 40)                          # firme = más alto: «caída» es lo contrario
        self.assertGreater(F.figure({"sex": "female", "bust": 0.9}).measures()["chest"], F.figure({"sex": "female", "bust": 0.1}).measures()["chest"] + 20)

    def test_same_skin_in_the_other_body(self):
        b = F.base()
        kits = {s: W._kit(b, s) for s in F.SEX}
        for was, now in (("male", "female"), ("female", "male")):
            n, hidden = len(kits[was].tri), 0
            for t in range(0, n, n // 400):
                x = W.across(b, t, was, now)
                if x is None:
                    hidden += 1
                    continue
                self.assertEqual(x % 8, t % 8)
                self.assertEqual(list(kits[now].skin[x // 8]), list(kits[was].skin[t // 8]))
                self.assertEqual(W.across(b, x, now, was), t)
            self.assertLess(hidden, 60)


if __name__ == "__main__":
    unittest.main()

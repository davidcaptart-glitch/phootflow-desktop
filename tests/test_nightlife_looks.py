"""NIGHTLIFE: los looks de la noche en las fotos de un evento (nightlife/looks.py), con fotos sintéticas y Events de verdad."""
import json
import os
import shutil
import tempfile
import unittest

import tests._qt_env  # noqa: F401
from tests.test_celebration_recorrido import analyze
from tests.test_nightlife_recorrido import camera

import night_looks as NL
import nightlife.looks as LK
import nightlife.model as NM
import nightlife.photos as NP
import ratings as RT
import studio_engine as SE
from workspaces import photo_delivery as FD


class Looks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.base, True)
        camera(os.path.join(cls.base, "Ana"), 4, "SONY", "ILCE-6700", 1)
        analyze(os.path.join(cls.base, "Ana"))

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.src = os.path.join(self.dir, "Ana")
        shutil.copytree(os.path.join(self.base, "Ana"), self.src)
        self.cfg = os.path.join(self.dir, "cfg")
        d = NM.new_event("Neón", "club", "2026-11-14")
        NM.link_session(d, self.src)
        self.rows = NP.collect(d)
        self.assertEqual(len(self.rows), 4)

    def st(self, i=0):
        with open(RT.settings_path(self.rows[i]["path"]), encoding="utf-8") as f:
            return json.load(f)

    def test_catalogo_y_propios(self):
        cat = LK.catalog(self.cfg)
        self.assertEqual((len(cat), {r["kind"] for r in cat}), (len(NL.PRESETS) + len(NL.COLORS), {"preset", "color"}))
        mixed = LK.combine(NL.preset("Neón y bloom"), (NL.preset("Flash directo de club"), ["flash"]))
        self.assertEqual((mixed["flash_mode"], mixed["bloom"]), ("direct", 50))
        a, b = LK.save_own(self.cfg, "Mi sala", dict(mixed, exposure=2, crop=[0, 0, 1, 1])), LK.save_own(self.cfg, "Mi sala", mixed)
        self.assertNotEqual(a, b)
        own = LK.find(self.cfg, "own:" + a)["look"]
        self.assertEqual(own, mixed)                       # ni exposición ni recorte
        self.assertRaises(ValueError, LK.save_own, self.cfg, "Vacío", {"exposure": 1})
        self.assertRaises(ValueError, LK.apply, self.cfg, self.rows, "No existe")

    def test_poner_graduar_y_quitar(self):
        RT.write(self.rows[0]["path"], rating=4)
        self.assertEqual(FD.finished(self.rows[0])[0], "base")
        res = LK.apply(self.cfg, self.rows, "Neón y bloom", k=50)
        self.assertEqual((len(res["done"]), res["skipped"]), (4, []))
        s = self.st()
        self.assertEqual((s["bloom"], s["grain_model"], s["rating"], s["_events_override"]), (25, "organic", 4, True))
        self.assertEqual(FD.finished(self.rows[0])[0], "studio")          # así sale en galería y entrega
        self.assertEqual(LK.in_use(self.rows), {"Neón y bloom": 4})
        LK.apply(self.cfg, self.rows, "Neón y bloom", k=100)               # desde cómo estaba, no encima de lo anterior
        self.assertEqual(self.st()["bloom"], 50)
        LK.apply(self.cfg, self.rows, "Concierto rojo")                    # otro look no deja restos del primero
        s = self.st()
        self.assertEqual((s["bloom"], s["halation"], s["rating"]), (0, 40, 4))
        self.assertEqual(LK.settings_with(self.cfg, self.rows[0], NL.preset("Concierto rojo"))["halation"], 40)
        LK.remove(self.rows)
        self.assertEqual(self.st(), {"rating": 4})
        self.assertFalse(os.path.exists(RT.settings_path(self.rows[1]["path"])))

    def test_lo_tuyo_de_studio_manda(self):
        p = self.rows[0]["path"]
        SE.save(self.src, p, SE.new_settings(exposure=0.6, contrast=12, crop=[0.1, 0, 0.9, 1]))
        first = self.st()
        LK.apply(self.cfg, self.rows[:1], "Neón y bloom")
        s = self.st()
        self.assertEqual((s["exposure"], s["crop"], s["contrast"]), (0.6, [0.1, 0, 0.9, 1], 15))
        s["bloom"] = 11
        SE.save(self.src, p, s)                                            # retocado a mano después
        LK.remove(self.rows[:1])
        s = self.st()
        self.assertEqual((s["bloom"], s["contrast"], s["exposure"]), (11, 12, 0.6))
        SE.save(self.src, p, first)
        res = LK.apply(self.cfg, self.rows[:1], "Neón y bloom", k=0)       # al 0 % no hay look
        self.assertEqual((res["done"], self.st()), ([], first))

    def test_deshacer_no_pisa_lo_de_despues(self):
        res = LK.apply(self.cfg, self.rows[:2], "Luz de sodio")
        s = self.st(1)
        s["exposure"] = 1.5
        SE.save(self.src, self.rows[1]["path"], s)
        self.assertEqual(LK.undo(res["undo"]), [self.rows[1]["name"]])
        self.assertFalse(os.path.exists(RT.settings_path(self.rows[0]["path"])))
        self.assertEqual(self.st(1)["exposure"], 1.5)

    def test_con_edits_y_lo_que_no_se_toca(self):
        import edits_engine as EE
        docs = [EE.new_doc(base=SE.new_settings(exposure=0.8)), EE.new_doc(base=dict(EE.ORIGINAL))]
        for r, doc in zip(self.rows, docs):
            EE.add_layer(doc, "text", text="Neón")
            EE.save(self.src, r["path"], doc)
        p = self.rows[0]["path"]
        RT.write(p, client=1)                              # el corazón no es un revelado: sigue el de Edits
        self.assertEqual(EE.base_settings(self.src, p, EE.load(self.src, p))["exposure"], 0.8)
        bad = RT.settings_path(self.rows[2]["path"])
        with open(bad, "w") as f:
            f.write("{roto")
        res = LK.apply(self.cfg, self.rows, "Neón y bloom")
        self.assertEqual((len(res["done"]), [n for n, _w in res["skipped"]]), (2, [r["name"] for r in self.rows[1:3]]))
        self.assertIn("Edits", res["skipped"][0][1])
        s = EE.base_settings(self.src, p, EE.load(self.src, p))
        self.assertEqual((s["exposure"], s["bloom"], s["client"]), (0.8, 50, 1))      # debajo de sus capas
        with open(bad) as f:
            self.assertEqual(f.read(), "{roto")
        LK.remove(self.rows[:1])
        s = EE.base_settings(self.src, p, EE.load(self.src, p))
        self.assertEqual((s["exposure"], s["bloom"]), (0.8, 0))

    def test_se_revela(self):
        import cv2
        LK.apply(self.cfg, self.rows[:1], "B/N de flash")
        dest = os.path.join(self.dir, "x.jpg")
        self.assertEqual(FD.render(self.rows[0], dest, 400), "studio")
        im = cv2.imread(dest).astype(int)
        self.assertLess(abs(im[..., 0] - im[..., 2]).mean(), 3)


if __name__ == "__main__":
    unittest.main()

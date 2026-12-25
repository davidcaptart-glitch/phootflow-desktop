"""Motor de packs (D-406): huecos enlazados, a mano, datos nuevos sin pisar, lo que falta y lo que no cabe."""
import os
import shutil
import tempfile
import unittest

from packs import engine as PE
from packs import match_data as MD
from tests.test_sports_match import club, ids


def data(score="3-1", **kw):
    doc, e = club()
    a = ids(doc)
    e.update(score=score, **kw)
    e["match"] = {"lineup": [{"athlete": i} for i in a[:11]], "mvp": a[7], "mvp_note": "2 goles",
                  "scorers": [{"athlete": a[7], "minute": 12}, {"athlete": a[7], "minute": 58},
                              {"athlete": a[5], "minute": 77}]}
    return MD.from_sports(doc, e)


class TestPack(unittest.TestCase):
    def test_bound_values(self):
        d = data()
        self.assertEqual((d["date"], d["score"], d["club_short"]), ("Sábado 16 de mayo", "3-1", "Ribera"))
        self.assertEqual(len(d["lineup"]), 11)
        self.assertEqual(d["scorers_us"], ["Vega 12' 58'", "Soler 77'"])
        p = PE.new_pack("match", "grada", d)
        self.assertEqual(PE.value(p, "resultado", "score"), "3-1")
        self.assertEqual(PE.value(p, "previa", "title"), "Día de partido")
        self.assertEqual(sorted(p["pieces"]), ["alineacion", "mvp", "previa", "resultado", "resumen"])
        self.assertEqual(PE.normalize(p)["pieces"], p["pieces"])

    def test_new_data_never_overwrites_hand(self):
        p = PE.new_pack("match", "grada", data())
        PE.set_hand(p, "resultado", "title", "¡Remontada!")
        PE.set_hand(p, "resumen", "score", "3 a 1")
        new = data("4-1")
        rows = {r["key"]: r for r in PE.pending(p, new)}
        self.assertEqual((rows["score"]["old"], rows["score"]["new"]), ("3-1", "4-1"))
        self.assertEqual(rows["score"]["pieces"], ["resultado"])
        self.assertEqual(rows["score"]["kept"], [("resumen", "score")])
        self.assertEqual(PE.value(p, "resultado", "score"), "3-1")       # pending no toca nada
        PE.apply(p, new, keys=["score"], pieces=["resultado"])
        self.assertEqual(PE.value(p, "resultado", "score"), "4-1")
        self.assertEqual(PE.value(p, "resumen", "score"), "3 a 1")
        self.assertEqual(PE.value(p, "resultado", "title"), "¡Remontada!")
        PE.relink(p, "resumen", "score")
        self.assertEqual(PE.value(p, "resumen", "score"), "4-1")
        self.assertEqual(PE.pending(p, new), [])

    def test_one_by_one(self):
        p = PE.new_pack("match", "grada", data())
        new = data("4-1")
        PE.apply(p, new, pieces=["resultado"])
        self.assertEqual(PE.value(p, "resumen", "score"), "3-1")
        self.assertEqual(PE.pending(p)[0]["pieces"], ["resumen"])

    def test_missing_and_leave(self):
        p = PE.new_pack("match", "grada", data(time=""))
        m = [x for x in PE.missing(p) if x["key"] == "time"]
        self.assertEqual(len(m), 1)
        self.assertIn("no un «00:00»", m[0]["text"])
        self.assertEqual(m[0]["action"], "Poner la hora")
        PE.leave(p, "previa", "time")
        self.assertFalse([x for x in PE.missing(p) if x["key"] == "time"])
        PE.set_on(p, "mvp", False)
        self.assertFalse([x for x in PE.missing(p) if x["piece"] == "mvp"])

    def test_long_name(self):
        p = PE.new_pack("match", "grada", data(rival="Unión Valdehierro del Monte"))
        f = PE.fit("RIBERA", 400, 60)
        self.assertTrue(f["ok"] and f["size"] == 60)
        boxes = {("previa", "rival", "post"): (420, 70)}
        warn = PE.long_names(p, boxes)
        self.assertEqual(warn[0]["suggest"], "Valdehierro")
        PE.set_short_name(p, "Valdehierro")
        self.assertEqual(PE.value(p, "previa", "rival"), "Valdehierro")
        self.assertFalse(PE.long_names(p, boxes))
        self.assertEqual(p["data"]["rival"], "Unión Valdehierro del Monte")   # el dato no cambia

    def test_template(self):
        cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, cfg, True)
        p = PE.new_pack("match", "cronica", data())
        PE.set_hand(p, "resultado", "title", "¡Remontada!")
        PE.set_hand(p, "resultado", "score", "3 a 1")
        PE.move(p, "mvp", "photo", [0.1, 0.1, 0.5, 0.5])
        PE.set_photos(p, "mvp", ["C:/fotos/vega.jpg"])
        path = PE.save_template(cfg, p, "Jornada Ribera 2026")
        t = PE.list_templates(cfg, "match")[0]
        self.assertTrue(os.path.exists(path))
        self.assertEqual((t["name"], t["style"], t["data"], t["photos"]), ("Jornada Ribera 2026", "cronica", {}, {}))
        self.assertEqual(PE.value(t, "resultado", "title"), "¡Remontada!")
        self.assertIsNone(t["pieces"]["resultado"]["slots"]["score"]["hand"])     # un dato a mano no se guarda
        self.assertEqual(t["pieces"]["mvp"]["slots"]["photo"]["box"], [0.1, 0.1, 0.5, 0.5])
        n = PE.from_template(t, data("2-0"))
        self.assertEqual(PE.value(n, "resultado", "score"), "2-0")
        self.assertEqual(PE.value(n, "resultado", "title"), "¡Remontada!")

    def test_no_publish_in_data(self):
        doc, e = club()
        nieto = next(a for a in doc["athletes"] if a["name"] == "Sergio Nieto")
        e["match"] = {"lineup": [{"athlete": nieto["id"]}], "mvp": nieto["id"]}
        d = MD.from_sports(doc, e)
        self.assertEqual((d["lineup"][0]["label"], d["mvp"]), ("N.º 11", "N.º 11"))
        self.assertNotIn("Nieto", repr(d))


if __name__ == "__main__":
    unittest.main()

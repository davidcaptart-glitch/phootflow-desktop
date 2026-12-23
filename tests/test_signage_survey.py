"""SIGNAGE: medir el vehículo de verdad (signage.survey)."""
import copy
import itertools
import json
import math
import os
import tempfile
import unittest

import numpy as np

from signage import catalog as C
from signage import mesh3d as M3
from signage import sheet as SH
from signage import survey as SV
from tests.test_signage_vehicle3d import Base as Car

DAY = "2026-12-20"


def measure(v, face, panels=None, truth=None, by="Luis"):
    """Mide lo que pide `suggest` en un vehículo «de verdad» (`truth` = {punto: [u, v]}; por defecto, el mismo dibujo), ajusta y confirma."""
    truth = truth or copy.deepcopy(v["survey"]["points"][face])
    panels = panels or SV.panels_of(v, face)
    for p in panels:
        ids = v["survey"]["corners"][p]
        for a, b in SV.suggest(v, face, ids):
            SV.add(v, face, "dist", a, b, math.dist(truth[a], truth[b]), by, DAY)
        a, b = max(itertools.combinations(ids, 2), key=lambda q: math.dist(truth[q[0]], truth[q[1]]))
        SV.add(v, face, "dist", a, b, math.dist(truth[a], truth[b]), by, DAY, check=True)
    for a, b in SV.joined(v, face, panels):
        SV.add(v, face, "dist", a, b, math.dist(truth[a], truth[b]), by, DAY)
    SV.fit(v, face)
    SV.confirm(v, face, panels, by, DAY)


class Medir(unittest.TestCase):
    def setUp(self):
        self.base = C.Catalog(None).get("van_medium_generic")
        self.v = SV.from_generic(self.base, "Furgoneta de Ana")
        self.v["survey"]["tol_mm"] = 4

    def real(self):
        """La de verdad: más larga, algo más baja y no del todo a escuadra."""
        return {k: [u * 1.03 + w * .01, w * .985 + 6 * math.sin(u / 700)] for k, (u, w) in self.v["survey"]["points"]["left"].items()}

    def test_starts_with_nothing_checked(self):
        self.assertEqual((self.v["origin"], self.v["id"]), ("measured", "furgoneta-de-ana"))
        self.assertEqual(C.ready_panels(self.v, "left"), set())
        self.assertEqual(len([t for t in SV.todo(self.v, "left") if "fijar la forma" in t]), 3)
        with self.assertRaisesRegex(ValueError, "fijar la forma"):
            SV.confirm(self.v, "left", ["door_front_l"], "Ana", DAY)

    def test_the_drawing_becomes_the_real_one(self):
        truth = self.real()
        measure(self.v, "left", truth=truth)
        got = self.v["survey"]["points"]["left"]
        for a, b in itertools.combinations(got, 2):                                       # también las que nadie midió
            self.assertAlmostEqual(math.dist(got[a], got[b]), math.dist(truth[a], truth[b]), delta=.1)
        self.assertEqual((SV.todo(self.v, "left"), C.face_precision(self.v, "left")), ([], "measured"))
        self.assertEqual(C.face_precision(self.v, "right"), "illustrative")                 # solo la que se ha medido
        self.assertEqual(C.problems(self.v), [])
        for k in SV.panels_of(self.v, "left"):                                             # las esquinas del dibujo siguen siendo las medidas
            for c in self.v["survey"]["corners"][k]:
                self.assertLess(min(math.dist(q, got[c]) for q in self.v["panels"][k]["poly_mm"]), SV.SAME_MM + .1)
        self.assertGreater(len(M3.vehicle_mesh(self.v)["pieces"]), 20)

    def test_four_sides_are_not_enough(self):
        ids = self.v["survey"]["corners"]["fender_front_l"]
        pts = self.v["survey"]["points"]["left"]
        self.assertEqual(len(ids), 4)
        for a, b in zip(ids, ids[1:] + ids[:1]):
            SV.add(self.v, "left", "dist", a, b, math.dist(pts[a], pts[b]), "Ana", DAY)
        left = SV.suggest(self.v, "left", ids)
        self.assertEqual(len(left), 1)
        self.assertIn(set(left[0]), ({ids[0], ids[2]}, {ids[1], ids[3]}))
        for n, k in enumerate(ids[:3]):                                                    # o tres alturas: con dos aún puede estar girado
            self.assertEqual(len(SV.suggest(self.v, "left", ids)), 1, n)
            SV.add(self.v, "left", "height", k, None, pts[k][1], "Ana", DAY)
        self.assertEqual(SV.suggest(self.v, "left", ids), [])
        self.assertEqual([m["code"] for m in SV.missing(self.v, "left", "fender_front_l")], ["check"])

    def test_a_wrong_reading_is_seen(self):
        measure(self.v, "left", ["fender_front_l"])
        self.assertEqual(C.ready_panels(self.v, "left"), {"fender_front_l"})
        m = next(m for m in self.v["survey"]["measures"] if m["check"])
        m["mm"] += 30
        got = SV.missing(self.v, "left", "fender_front_l")
        self.assertEqual([(x["code"], x["measure"]) for x in got], [("off", m["id"])])
        self.assertIn("30 mm", got[0]["message"])
        self.assertEqual(C.ready_panels(self.v, "left"), set())

    def test_anything_that_changes_undoes_it(self):
        measure(self.v, "left")
        ok = copy.deepcopy(self.v)
        p = "door_front_l"

        def after(fn):
            v = copy.deepcopy(ok)
            fn(v)
            return SV.state(v, "left", p), C.face_precision(SV._refresh(v), "left")
        self.assertEqual(after(lambda v: None), ("ready", "measured"))
        zone = lambda v: next(z for z in v["zones"] if z.get("panel") == p)  # noqa: E731
        for fn in (lambda v: v["panels"][p]["poly_mm"][3].__setitem__(0, v["panels"][p]["poly_mm"][3][0] + 1),
                   lambda v: zone(v)["poly_mm"][0].__setitem__(1, 5), lambda v: v["survey"].update(tol_mm=8),
                   lambda v: next(m for m in v["survey"]["measures"] if not m["check"] and {m["a"], m["b"]} <= set(v["survey"]["corners"][p])).update(when="2026-12-21")):
            self.assertEqual(after(fn), ("changed", "illustrative"))
        self.assertEqual(after(lambda v: v["survey"].update(tol_mm=None)), ("todo", "illustrative"))
        self.assertEqual(after(lambda v: v["survey"].update(measures=[])), ("todo", "illustrative"))
        v = copy.deepcopy(ok)
        v["survey"]["tol_mm"] = 8
        self.assertIn("Luis", " ".join(SV.todo(v, "left")))

    def test_two_good_panels_badly_placed(self):
        a, b = "fender_front_l", "side_panel_l"
        for p in (a, b):
            measure(self.v, "left", [p])
        self.v["survey"]["measures"] = [m for m in self.v["survey"]["measures"] if any({m["a"], m["b"]} <= set(self.v["survey"]["corners"][p]) for p in (a, b))]
        self.assertEqual(SV.ready(self.v, "left"), {a, b})
        self.assertEqual(len(SV.joined(self.v, "left", [a, b])), 3)
        self.assertEqual(SV.joined(self.v, "left", [a]), [])

    def test_who_when_and_how_much(self):
        for by, when, mm in (("", DAY, 9), ("Ana", "", 9), ("Ana", "ayer", 9), ("Ana", "2999-01-01", 9), ("Ana", DAY, 0), ("Ana", DAY, "x"), ("Ana", DAY, float("nan"))):
            with self.assertRaises(ValueError):
                SV.add(self.v, "left", "dist", "p1", "p2", mm, by, when)
        self.assertEqual(self.v["survey"]["measures"], [])

    def test_nonsense_moves_nothing(self):
        before = copy.deepcopy(self.v["faces"])
        SV.add(self.v, "left", "dist", "p1", "p13", 30, "Ana", DAY)
        with self.assertRaisesRegex(ValueError, "dobla"):
            SV.fit(self.v, "left")
        self.assertEqual(self.v["faces"], before)

    def test_saved_and_read(self):
        with tempfile.TemporaryDirectory() as cfg:
            measure(self.v, "left", truth=self.real())
            path = SV.save(cfg, self.v)
            got = C.Catalog(cfg).get(self.v["id"])
            self.assertEqual((got["sha256"], got["model_version"], C.face_precision(got, "left")), (self.v["sha256"], 1, "measured"))
            self.assertEqual(C.ready_panels(got, "left"), SV.ready(self.v, "left"))
            SV.save(cfg, got)
            self.assertEqual(got["model_version"], 1)                                       # guardar lo mismo no es otra versión
            SV.add(got, "left", "height", "p1", None, SV.value(got, {"face": "left", "kind": "height", "a": "p1"}) + 40, "Ana", DAY)
            SV.fit(got, "left")
            SV.save(cfg, got)
            self.assertEqual(got["model_version"], 2)
            with open(path, encoding="utf-8") as h:                                         # escribir «medida» a mano no sirve
                d = json.load(h)
            d["precision"] = {"vehicle": "measured", "faces": {"right": "measured"}}
            with open(path, "w", encoding="utf-8") as h:
                json.dump(d, h)
            again = C.Catalog(cfg).get(self.v["id"])
            self.assertEqual((C.face_precision(again, "right"), again["precision"]["vehicle"]), ("illustrative", "illustrative"))


class Foto(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        import cv2
        self.f = os.path.join(self.d.name, "lado.png")
        cv2.imwrite(self.f, np.full((400, 900, 3), 90, np.uint8))

    def px(self, q, k=.15, ang=math.radians(3)):
        """mm → píxeles de una foto algo torcida."""
        q = np.asarray(q, float) * [k, -k]
        return (q @ np.array([[math.cos(ang), math.sin(ang)], [-math.sin(ang), math.cos(ang)]]) + [450, 330]).tolist()

    def test_from_a_side_photo(self):
        mm = [[-2000, 300], [2000, 300], [2000, 1800], [-1200, 1800], [-2000, 1000]]
        v = SV.from_photo(self.f, "Foto", "left", self.px(mm), (*self.px([[-1500, 400], [1500, 400]]), 3000, "Ana", DAY), ground=self.px([[-2200, 0], [2200, 0]]))
        got = np.array(v["faces"]["left"]["outline_mm"])
        np.testing.assert_allclose(got, mm, atol=.01)                                       # derecha, en mm y desde el suelo
        self.assertEqual(C.ready_panels(v, "left"), set())
        self.assertEqual(len(v["survey"]["measures"]), 1)
        v["survey"]["tol_mm"] = 5
        measure(v, "left")
        self.assertEqual(C.ready_panels(v, "left"), {"left_1"})
        with tempfile.TemporaryDirectory() as cfg:
            SV.save(cfg, v)
            self.assertEqual(C.face_precision(C.Catalog(cfg).get("foto"), "left"), "measured")

    def test_a_bad_scale(self):
        with self.assertRaisesRegex(ValueError, "juntos"):
            SV.from_photo(self.f, "Foto", "left", [[0, 0], [500, 0], [500, 300]], ([10, 10], [15, 10], 100, "Ana", DAY))


class Lamina(Car):
    def test_the_art_stays_and_says_what_fell_out(self):
        u0, _v0, _u1, v1 = self.v["faces"]["left"]["rect_mm"]
        self.rect("left", 0, 1500, 500, 300)
        self.rect("left", u0 + 5, 700, 300, 100)                                            # junto al morro
        d = SH.load_face(self.cfg, self.p["id"], self.var["id"], "left")
        el = {e["id"]: (e["x"], e["y"], e["w"], e["h"]) for e in SH.art_elements(d)}
        near = next(k for k, e in el.items() if e[0] < 50)
        v = SV.from_generic(self.v, "Más corta")
        SV.add(v, "left", "along", "p1", "p11", SV.value(v, {"face": "left", "kind": "along", "a": "p1", "b": "p11"}) * .97, "Ana", DAY)
        SV.fit(v, "left")
        SV.save(self.cfg, v)
        got = [x for x in SH.adopt(self.cfg, self.p, v) if x["element"]]
        self.assertEqual({(x["face"], x["element"]) for x in got}, {("left", near)})
        self.assertRegex(got[0]["message"], r"fuera de la cara en un \d+ %")
        d2 = SH.load_face(self.cfg, self.p["id"], self.var["id"], "left")
        n0, _a, _b, n1 = v["faces"]["left"]["rect_mm"]
        for e in SH.art_elements(d2):
            x, y, w, h = el[e["id"]]
            np.testing.assert_allclose((e["x"] + n0, n1 - e["y"], e["w"], e["h"]), (x + u0, v1 - y, w, h), atol=.01)      # mismo sitio, mismo tamaño
        self.assertFalse(SH.is_stale(d2, v))
        self.assertEqual(self.p["vehicle"]["id"], v["id"])
        self.assertEqual([x for x in SH.adopt(self.cfg, self.p, v) if x["element"]], [])     # lo ya dicho no se repite

    def test_approved_is_not_touched(self):
        self.rect("left", 0, 1500, 500, 300)
        self.var["approved"] = 1.0
        f = SH.face_path(self.cfg, self.p["id"], self.var["id"], "left")
        before = open(f, "rb").read()
        got = SH.adopt(self.cfg, self.p, SV.from_generic(self.v, "Otra"))
        self.assertIn("aprobada", got[0]["message"])
        self.assertEqual(open(f, "rb").read(), before)


del Car


if __name__ == "__main__":
    unittest.main()

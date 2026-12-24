"""SIGNAGE: producción desde la lámina (signage.produce)."""
import os
import re
import threading
import unittest
from unittest import mock

import numpy as np

import graphics_engine as G
import production as PR
from signage import catalog as C
from signage import parametric as P
from signage import produce as PD
from signage import sheet as SH
from signage import survey as SV
from tests.test_signage_survey import measure
from tests.test_signage_vehicle3d import Base

FONTS = {"arial"}


class Recorte(unittest.TestCase):
    def test_a_concave_shape_gives_loose_pieces(self):
        u = [(0, 0), (30, 0), (30, 20), (20, 20), (20, 5), (10, 5), (10, 20), (0, 20)]             # una U
        got = PD.half(u, 1, 10, 1)
        self.assertEqual(len(got), 2)                                                              # las dos puntas, sin tira que las una
        self.assertAlmostEqual(sum(abs(P.area(q)) for q in got), 200)
        self.assertEqual(len(PD.half(u, 1, 10, -1)), 1)
        self.assertEqual(PD.half(u, 1, 30, 1), [])
        self.assertEqual(PD.half(u, 0, -1, 1), [[tuple(map(float, p)) for p in u]])

    def test_no_area_is_lost(self):
        rng = np.random.default_rng(3)
        for _ in range(60):
            a = np.sort(rng.uniform(0, 2 * np.pi, 14))
            r = rng.uniform(20, 100, 14)
            poly = list(zip(r * np.cos(a), r * np.sin(a)))
            for axis in (0, 1):
                at = float(rng.uniform(-40, 40))
                got = PD.half(poly, axis, at, 1) + PD.half(poly, axis, at, -1)
                self.assertAlmostEqual(sum(abs(P.area(q)) for q in got), abs(P.area(poly)), places=6)


class Produccion(Base):
    def setUp(self):
        super().setUp()
        self.pro = {**PR.generic_profile(), "id": "taller", "name": "Mi taller"}
        self.p["production"]["tiling"].update(roll_mm=1370.0, overlap_mm=20.0, excess_mm=10.0, direction="v")
        self.rect("left", -900, 1500, 800, 300)

    def measured(self, faces=("left",)):
        """La misma forma, medida de verdad: un genérico no puede ser nunca de producción."""
        old, v = self.v, SV.from_generic(self.v, "La de la prueba")
        v["survey"]["tol_mm"] = 3
        for f in faces:
            measure(v, f)
        SV.save(self.cfg, v)
        self.v = C.Catalog(self.cfg).get(v["id"])
        self.assertEqual({f: C.face_precision(self.v, f) for f in faces}, dict.fromkeys(faces, "measured"))
        self.assertEqual([round(x, 6) for x in self.v["faces"]["left"]["rect_mm"]], [round(x, 6) for x in old["faces"]["left"]["rect_mm"]])
        self.assertEqual([x for x in SH.adopt(self.cfg, self.p, self.v) if x["element"]], [])

    def check(self, **k):
        self.var["approved"] = 1.0
        return PD.check(self.cfg, self.p, self.var, self.pro, fonts=FONTS, **k)

    def make(self, **k):
        self.var["approved"] = 1.0
        return PD.produce(self.cfg, self.p, self.var, self.pro, fonts=FONTS, **k)

    def codes(self, f):
        return {i["code"] for i in f.issues}

    def test_an_unverified_face_is_never_ready(self):
        """Ni aunque la lámina diga otra cosa: manda la ficha de ahora."""
        self.face("left", lambda d: d["signage"].update(precision="oem"))
        f = self.check()["left"]
        self.assertFalse(f.ready)
        self.assertIn("unverified_geometry", self.codes(f))
        with mock.patch.object(PR, "_stamp", wraps=PR._stamp) as stamp:
            rec = self.make()
        self.assertEqual(stamp.call_count, f.plan["count"])                                        # en cada paño
        self.assertFalse(rec["ready"] or rec["faces"]["left"]["ready"])
        names = os.listdir(rec["folder"])
        self.assertEqual([n for n in names if n.endswith((".dxf", ".svg", ".eps"))], [])
        self.assertTrue(all(n.startswith("PRUEBA_") for n in names if n.endswith(".pdf")))
        self.assertTrue(os.path.basename(rec["folder"]).startswith("PRUEBA"))
        with open(os.path.join(rec["folder"], "informe.txt"), encoding="utf-8") as h:
            t = h.read()
        self.assertIn(PD.MARK, t)
        self.assertNotIn("APTA PARA PRODUCCIÓN\n", t.replace(PD.MARK, ""))

    def test_a_measured_face_comes_out_whole(self):
        self.measured()
        f = self.check()["left"]
        self.assertEqual((f.errors, f.ready), ([], True))
        with mock.patch.object(PR, "_stamp") as stamp:
            rec = self.make()
        stamp.assert_not_called()
        self.assertTrue(rec["ready"])
        n = f.plan["count"]
        self.assertGreater(n, 2)
        files = rec["faces"]["left"]["files"]
        self.assertEqual(files[n + 1:], ["Lateral izquierdo_vinilo.pdf", "Lateral izquierdo_vinilo.svg", "Lateral izquierdo_vinilo.dxf", PD.MOUNTING])
        with open(os.path.join(rec["folder"], files[-3]), encoding="utf-8") as h:
            self.assertRegex(h.read()[:400], r'width="[\d.]+mm"')
        pdf = PR.inspect_pdf(os.path.join(rec["folder"], files[0]))
        self.assertEqual(pdf["pages"], n)
        # los paños cubren la cara entera y se montan lo que dice el solape
        ps = f.plan["panels"]
        u0, v0, u1, v1 = self.v["faces"]["left"]["rect_mm"]
        self.assertAlmostEqual(ps[0]["x"], -10)
        self.assertAlmostEqual(ps[-1]["x"] + ps[-1]["w"], u1 - u0 + 10, places=3)
        for a, b in zip(ps, ps[1:]):
            self.assertAlmostEqual(a["x"] + a["w"] - b["x"], 20 + 2 * 10)
            self.assertLessEqual(a["w"], 1370 + 1e-6)
        # y los cortes, juntos, son el contorno: ni falta ni sobra (el solape y el material de más se cuentan dos veces)
        got = 0.0
        for k, p in enumerate(ps):
            with open(os.path.join(rec["folder"], files[k + 1])) as h:
                t = h.read()
            polys = [re.findall(r"VERTEX\n8\nCutContour\n10\n(\S+)\n20\n(\S+)", b) for b in t.split("POLYLINE")[1:]]
            polys = [np.array(q, float) for q in polys if q]
            self.assertTrue(polys)
            for q in polys:
                self.assertTrue((q > -.01).all() and (q[:, 0] < p["w"] + .01).all() and (q[:, 1] < p["h"] + .01).all())
                got += abs(P.area(q.tolist()))
        poly = [(u - u0, v1 - w) for u, w in self.v["faces"]["left"]["outline_mm"]]
        twice = sum(abs(P.area(q)) for a, b in zip(ps, ps[1:]) for q in PD.inside(poly, b["x"], -99, a["x"] + a["w"], 9999))
        self.assertAlmostEqual(got, abs(P.area(poly)) + twice, delta=5)

    def test_only_the_measured_faces(self):
        self.measured(("left",))
        self.rect("right", 0, 1500, 500, 300)
        rec = self.make()
        self.assertEqual({f: x["ready"] for f, x in rec["faces"].items()}, {"left": True, "right": False})
        self.assertFalse(rec["ready"])
        self.assertTrue(rec["faces"]["right"]["files"][0].startswith("PRUEBA_"))
        self.assertEqual(len(rec["faces"]["right"]["files"]), 1)

    def test_only_what_was_measured(self):
        """El diseño está en dos paneles y solo se ha medido uno: prueba. Si el diseño se queda en el medido, apta, y se corta solo ese panel."""
        v = SV.from_generic(self.v, "A medias")
        v["survey"]["tol_mm"] = 3
        measure(v, "left", ["side_panel_l"])
        SV.save(self.cfg, v)
        self.v = C.Catalog(self.cfg).get("a-medias")
        SH.adopt(self.cfg, self.p, self.v)
        self.assertEqual(C.face_precision(self.v, "left"), "illustrative")
        self.assertEqual(PD.used_panels(SH.load_face(self.cfg, self.p["id"], self.var["id"], "left"), self.v, "left"), ["door_front_l", "side_panel_l"])
        f = self.check()["left"]
        self.assertFalse(f.ready)
        self.assertIn("Puerta delantera", " ".join(f.errors))
        self.assertFalse(self.make()["ready"])
        self.face("left", lambda d: [e.update(x=e["x"] + 900) for e in SH.art_elements(d)])
        f = self.check()["left"]
        self.assertEqual((f.ready, f.errors), (True, []))
        self.assertIn("partial", self.codes(f))
        rec = self.make()
        got = 0.0
        for n, x in zip(f.plan["panels"], rec["faces"]["left"]["files"][1:]):
            with open(os.path.join(rec["folder"], x)) as h:
                for b in h.read().split("POLYLINE")[1:]:
                    q = np.array(re.findall(r"VERTEX\n8\nCutContour\n10\n(\S+)\n20\n(\S+)", b), float)
                    got += abs(P.area(q.tolist())) if len(q) else 0
        self.assertGreater(got, abs(P.area(self.v["panels"]["side_panel_l"]["poly_mm"])) - 5)
        self.assertLess(got, abs(P.area(self.v["faces"]["left"]["outline_mm"])) * .95)

    def test_an_error_takes_away_the_ready(self):
        self.measured()
        for spoil, code in ((lambda d: d["signage"].update(sha256="otra"), "stale_sheet"),
                            (lambda d: d["elements"].insert(0, {**G.shape_el(d, "rect", x=9, y=9, w=99, h=99), "type": "image", "path": "Z:/no.png"}), "image_missing")):
            old = SH.load_face(self.cfg, self.p["id"], self.var["id"], "left")
            self.face("left", spoil)
            f = self.check()["left"]
            self.assertFalse(f.ready)
            self.assertIn(code, self.codes(f))
            SH.save_face(self.cfg, self.p["id"], self.var["id"], old)
        self.p["vehicle"]["sha256"] = "otra"
        self.assertIn("vehicle_changed", self.codes(self.check()["left"]))

    def test_the_shop_decides_the_roll(self):
        self.measured()
        t = self.p["production"]["tiling"]
        t.update(roll_mm=None, overlap_mm=None)
        f = self.check()["left"]
        self.assertIn("rollo", " ".join(f.errors))
        with self.assertRaisesRegex(ValueError, "rollo"):
            self.make()
        self.assertFalse(os.path.isdir(PD.SS.output_dir(self.cfg, self.p["id"])))
        self.pro["panels"] = {**PR.PANEL_DEFAULTS, "roll_mm": 1520.0}
        self.assertIn("overlap", self.codes(self.check()["left"]))
        self.pro["panels"]["overlap_mm"] = 15.0
        self.assertTrue(self.check()["left"].ready)

    def test_what_gets_split(self):
        u0, v0, u1, v1 = self.v["faces"]["left"]["rect_mm"]
        gap = next(g for g in self.v["gaps"] if g["face"] == "left")
        a = np.mean(gap["line_mm"], axis=0)
        self.rect("left", a[0] - 200, a[1] + 100, 400, 200)
        self.rect("left", u0, v1, u1 - u0, v1 - v0, "#102030")                                     # un fondo puede cruzarlo todo
        f = self.check(stretch_max=0.05)["left"]
        by = {}
        for i in f.issues:
            by.setdefault(i["code"], []).append(i)
        self.assertIn("over_gap", by)
        els = SH.load_face(self.cfg, self.p["id"], self.var["id"], "left")["elements"]
        self.assertNotIn(els[0]["id"], {i["element"] for c in ("over_gap", "over_join", "high_stretch", "face_seam", "in_no_print") for i in by.get(c, [])})
        self.rect("left", u0 - 100, 1400, 400, 200)
        self.assertIn("face_seam", self.codes(self.check()["left"]))

    def test_long_strips_go_to_scale(self):
        self.measured()
        self.p["production"]["tiling"]["direction"] = "h"
        f = self.check()["left"]
        long = f.plan["panels"][0]["w"]
        rec = self.make()
        pdf = PR.inspect_pdf(os.path.join(rec["folder"], rec["faces"]["left"]["files"][0]))
        self.assertEqual(f.scale, 10 if long + 24 > PD.MAX_PAGE_MM else 1)
        big = PD.page_doc(SH.load_face(self.cfg, self.p["id"], self.var["id"], "left"), "x", 10)
        u0, v0, u1, v1 = self.v["faces"]["left"]["rect_mm"]
        self.assertAlmostEqual(PR.trim_mm(big)[0], u1 - u0, places=2)                               # a escala mide lo mismo de verdad
        self.assertAlmostEqual(PR.trim_mm(big, real=False)[0], (u1 - u0) / 10, places=3)
        self.assertEqual(pdf["pages"], f.plan["count"])

    def test_later_it_says_if_it_changed(self):
        self.measured()
        rec = self.make()
        st = lambda: PD.state(self.cfg, self.p, rec, self.pro)  # noqa: E731
        self.assertEqual(st(), "ok")
        self.face("left", lambda d: d.update(name="Otro nombre"))
        self.assertEqual(st(), "ok")
        again = self.make()
        self.assertNotEqual(again["folder"], rec["folder"])                                        # nunca encima
        self.rect("left", 0, 900, 50, 50)
        self.assertEqual(st(), "modified")
        os.remove(os.path.join(rec["folder"], rec["faces"]["left"]["files"][0]))
        self.assertEqual(st(), "missing")

    def test_the_paint_of_the_van_is_not_ink(self):
        d = SH.load_face(self.cfg, self.p["id"], self.var["id"], "left")
        d["bg"] = "#1c3f77"
        self.assertEqual(PD.page_doc(d, "x", paint="#1C3F77")["pages"][0]["bg"], "#FFFFFF")
        self.assertEqual(PD.page_doc(d, "x", paint="#FFFFFF")["pages"][0]["bg"], "#1c3f77")

    def test_not_in_the_free_version(self):
        import free_export as FE
        with mock.patch.object(FE, "blocked", return_value="No va en la gratuita") as b, self.assertRaisesRegex(PermissionError, "gratuita"):
            self.make()
        self.assertEqual(b.call_args.args[:2], ("graphics", FE.PRINT))
        self.assertFalse(os.path.isdir(PD.SS.output_dir(self.cfg, self.p["id"])))

    def test_cancelled_leaves_nothing(self):
        stop = threading.Event()
        stop.set()
        with self.assertRaises(InterruptedError):
            self.make(cancel=stop)
        self.assertEqual(os.listdir(PD.SS.output_dir(self.cfg, self.p["id"])), [])


del Base


if __name__ == "__main__":
    unittest.main()

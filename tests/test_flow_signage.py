"""Cartelería y rotulación en FLOW: los grupos a la vista al crear (production.SIGN_GROUPS) sin duplicar el
catálogo, la medida orientativa que se ajusta y la de norma que no."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import production as PR  # noqa: E402


class GroupsTest(unittest.TestCase):
    def test_groups_point_to_catalog_without_duplicates(self):
        names = [it[0] for items in PR.CATEGORIES.values() for it in items]
        self.assertEqual(len(names), len(set(names)))
        for grp, items in PR.SIGN_GROUPS.items():
            for n in items:
                self.assertIn(n, names, n)
        for n in PR.ORIENTATIVE:
            self.assertIn(n, names)
        for name in ("Póster A3", "Póster 50×70", "Póster 70×100", "Póster A0"):
            self.assertNotIn(name, PR.ORIENTATIVE)

    def test_sign_products(self):
        rows = {r["name"]: r for r in PR.sign_products("Rotulación y gran formato")}
        self.assertEqual(rows["Valla 8×3 m"]["scale"], 10.0)
        self.assertTrue(rows["Lona PVC 300×100"]["orientative"])
        posters = {r["name"]: r for r in PR.sign_products("Cartelería")}
        self.assertEqual((posters["Póster A2"]["w_mm"], posters["Póster A2"]["h_mm"]), (420.0, 594.0))
        self.assertEqual(posters["Póster A2"]["scale"], 1.0)
        self.assertEqual(posters["Mupi 118,5×175"]["category"], "Gran formato")

    def test_custom_size_keeps_nominal(self):
        d = PR.new_print_document("Mupi 118,5×175", w_mm=1200, h_mm=1760)
        sp = PR.spec(d)
        self.assertEqual(sp["nominal_mm"], [1185, 1750])
        self.assertIn("soporte", sp["orientative"])
        d2 = PR.new_print_document("Mupi 118,5×175")
        self.assertNotIn("nominal_mm", PR.spec(d2))
        self.assertGreater(d["w"], d2["w"])


class FlowDialogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_group_dialog_creates_custom_size(self):
        import flow
        cfg = tempfile.mkdtemp()
        v = flow.FlowView(cfg)
        from PySide6.QtWidgets import QComboBox, QDoubleSpinBox

        def accept(dlg):
            combos = dlg.findChildren(QComboBox)
            self.assertEqual(combos[0].currentText(), "Rotulación y gran formato")
            combos[1].setCurrentText("Lona PVC 300×100")
            w, h = dlg.findChildren(QDoubleSpinBox)[:2]
            self.assertTrue(w.isEnabled())
            w.setValue(4000)
            h.setValue(1000)
            return True
        v.new_print_document("Rotulación y gran formato", accept=accept)
        sp = PR.spec(v.doc)
        self.assertEqual(sp["product"], "Lona PVC 300×100")
        self.assertEqual(sp["nominal_mm"], [3000, 1000])

        def accept_iso(dlg):
            combos = dlg.findChildren(QComboBox)
            combos[1].setCurrentText("Póster A2")
            self.assertFalse(dlg.findChildren(QDoubleSpinBox)[0].isEnabled())
            return True
        v.new_print_document("Cartelería", accept=accept_iso)
        self.assertEqual(PR.spec(v.doc)["product"], "Póster A2")
        self.assertNotIn("nominal_mm", PR.spec(v.doc))


class PanelPlanTest(unittest.TestCase):
    ST = {"roll_mm": 1600, "overlap_mm": 30, "excess_mm": 0, "overlap_print": "both", "direction": "auto"}

    def test_no_roll_no_split(self):
        plan = PR.panel_plan(8000, 3000, {})
        self.assertFalse(plan["ok"])
        self.assertIn("taller", plan["reason"])

    def test_equal_panels_cover_everything(self):
        plan = PR.panel_plan(8000, 3000, self.ST, bleed_mm=10)
        self.assertTrue(plan["ok"])
        self.assertEqual(plan["direction"], "h")          # 3020 de alto: 2 paños; 8020 de ancho: 6
        pn = plan["panels"]
        self.assertEqual(plan["count"], 2)
        for a in pn:
            self.assertLessEqual(a["h"], 1600 + 1e-6)
            self.assertAlmostEqual(a["w"], 8020)
        self.assertAlmostEqual(pn[0]["y"], -10)
        self.assertAlmostEqual(pn[-1]["y"] + pn[-1]["h"], 3010)
        self.assertAlmostEqual(pn[0]["y"] + pn[0]["h"] - pn[1]["y"], 30)   # solape
        self.assertEqual({round(a["h"], 6) for a in pn}, {round(pn[0]["h"], 6)})

    def test_direction_and_excess(self):
        st = dict(self.ST, direction="v", excess_mm=20)
        plan = PR.panel_plan(5000, 1000, st)
        n = plan["count"]
        self.assertEqual(n, 4)            # útil 1560: (5000 - 30) / 1530 → 4
        for a in plan["panels"]:
            self.assertLessEqual(a["w"], 1600 + 1e-6)
            self.assertAlmostEqual(a["h"], 1040)

    def test_overlap_on_one(self):
        plan = PR.panel_plan(3000, 1000, dict(self.ST, direction="v", overlap_print="one"))
        pn = plan["panels"]
        self.assertIsNotNone(pn[0]["blank"])
        self.assertIsNone(pn[-1]["blank"])
        a, b = pn[0]["blank"]
        self.assertAlmostEqual(b - a, 30)
        self.assertAlmostEqual(b, pn[0]["x"] + pn[0]["w"])

    def test_overlap_does_not_fit(self):
        plan = PR.panel_plan(3000, 1000, dict(self.ST, roll_mm=100, overlap_mm=60, excess_mm=30))
        self.assertFalse(plan["ok"])

    def test_settings_profile_then_doc(self):
        prof = PR.normalize_profile({"panels": {"roll_mm": 1370, "overlap_mm": 20}})
        d = PR.new_print_document("Valla 8×3 m")
        self.assertEqual(PR.panel_settings(prof, d)["roll_mm"], 1370)
        PR.spec(d)["panels"] = {"overlap_print": "one"}
        st = PR.panel_settings(prof, d)
        self.assertEqual((st["roll_mm"], st["overlap_print"]), (1370, "one"))
        self.assertIsNone(PR.generic_profile()["panels"]["roll_mm"])


class PanelPdfTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_pdf_one_page_per_panel_vector(self):
        import graphics_engine as G
        d = PR.new_print_document("Valla 8×3 m")
        d["pages"][0]["elements"].append(G.shape_el(d, "rect", x=10, y=10, w=d["w"] * 0.9, h=300, fill="#c03030"))
        prof = PR.generic_profile()
        st = {"roll_mm": 1600, "overlap_mm": 30, "overlap_print": "one", "direction": "v"}
        path = os.path.join(tempfile.mkdtemp(), "p.pdf")
        r = PR.export_panels_pdf(d, 0, path, G.ImageCache(), prof, st)
        self.assertTrue(r["ok"], r.get("errors"))
        self.assertEqual(r["pages"], r["plan"]["count"])
        self.assertGreater(r["plan"]["count"], 1)
        with open(path, "rb") as f:
            data = f.read()
        self.assertNotIn(b"/Subtype /Image", data)     # el rectángulo sigue en vector
        self.assertTrue(all(r["trim_pt"]))
        self.assertTrue(r["ok"], r["errors"])

    def test_flow_export_dialog(self):
        import flow
        import flow_panels_ui as FPU
        from PySide6.QtWidgets import QDoubleSpinBox, QFormLayout, QWidget
        v = flow.FlowView(tempfile.mkdtemp())
        v.new_print_document("Rotulación y gran formato",
                             accept=lambda dlg: (dlg.findChildren(type(dlg.findChildren(QDoubleSpinBox)[0]))
                                                 and True))
        self.assertEqual(PR.spec(v.doc)["product"], "Lona PVC 300×100")

        def accept(dlg):
            roll, ov = dlg.findChildren(QDoubleSpinBox)[:2]
            roll.setValue(800)
            ov.setValue(25)
            self.assertIn("2 paños", dlg.findChildren(flow.QLabel)[-1].text())
            return True
        path = os.path.join(tempfile.mkdtemp(), "lona.pdf")
        reps = FPU.export(v, [0], PR.generic_profile(), path, accept=accept)
        self.assertEqual(reps[0]["plan"]["count"], 2)
        self.assertTrue(os.path.exists(path))
        self.assertEqual(PR.spec(v.doc)["panels"]["overlap_mm"], 25)
        v.undo()
        self.assertNotIn("panels", PR.spec(v.doc))
        # el perfil del taller guarda sus ajustes
        holder = QWidget()
        holder.form = QFormLayout(holder)
        FPU.add_profile_rows(holder)
        FPU.load_profile(holder, {"panels": {"roll_mm": 1370, "overlap_print": "one"}})
        p = {}
        FPU.store_profile(holder, p)
        self.assertEqual((p["panels"]["roll_mm"], p["panels"]["overlap_print"]), (1370, "one"))

    def test_no_roll_writes_nothing(self):
        d = PR.new_print_document("Valla 8×3 m")
        path = os.path.join(tempfile.mkdtemp(), "p.pdf")
        r = PR.export_panels_pdf(d, 0, path, None, PR.generic_profile())
        self.assertFalse(r["ok"])
        self.assertFalse(os.path.exists(path))


class FinishingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_eyelet_positions(self):
        pts = PR.eyelet_positions(3000, 1000, 25, 500)
        self.assertIn((25, 25), pts)
        self.assertIn((2975, 975), pts)
        self.assertEqual(len(pts), len(set(pts)))
        xs = sorted(x for x, y in pts if y == 25)
        self.assertLessEqual(max(b - a for a, b in zip(xs, xs[1:])), 500 + 1e-6)
        self.assertEqual(len(PR.eyelet_positions(3000, 1000, 25, 500, "t")), len(xs))

    def test_eyelets_and_hem_at_scale(self):
        d = PR.new_print_document("Valla 8×3 m", scale=10)
        els = PR.add_eyelets(d, 0, 12, 25, 500)
        self.assertTrue(all(e["tech"] == "eyelet" for e in els))
        e = els[0]
        self.assertAlmostEqual(PR.px_to_mm(d, e["w"]) * 10, 12, places=3)
        self.assertAlmostEqual(PR.px_to_mm(d, e["x"]) * 10, 25 - 6, places=3)
        hems = PR.add_hem(d, 0, 30, "tb")
        self.assertEqual([h["hem_side"] for h in hems], ["t", "b"])
        paths = [p for p in PR._tech_paths(d, 0) if p[0] == "hem"]
        self.assertAlmostEqual(paths[0][1][0][0][1] * 10, 30, places=3)

    def test_spot_names_from_profile(self):
        prof = PR.normalize_profile({"spots": {"die": "Thru-cut"}, "cut": {"spot": "Contour"}})
        names = PR.spot_names(prof)
        self.assertEqual((names["die"], names["cut"], names["hem"]), ("Thru-cut", "Contour", "Hem"))
        d = PR.new_print_document("Vinilo de escaparate 100×150")
        PR.add_tech_shape(d, 0, "die", "rect", 10, 10, 100, 100)
        path = os.path.join(tempfile.mkdtemp(), "t.pdf")
        PR.export_tech_pdf(d, 0, path, prof)
        with open(path, "rb") as f:
            self.assertIn(b"/Separation /Thru-cut", f.read())
        dxf = PR.export_tech_dxf(d, 0, os.path.join(tempfile.mkdtemp(), "t.dxf"), prof)
        with open(dxf, encoding="ascii") as f:
            self.assertIn("Thru-cut", f.read())

    def test_mirror_flips_art_and_cut(self):
        import graphics_engine as G
        d = PR.new_print_document("Vinilo de escaparate 100×150")
        w = d["w"]
        d["pages"][0]["elements"].append(G.shape_el(d, "rect", x=0, y=0, w=w * 0.2, h=d["h"] * 0.2,
                                                    fill="#ff0000"))
        PR.add_tech_shape(d, 0, "cut", "rect", 0, 0, w * 0.2, 100)
        before = PR._tech_paths(d, 0)[0][1][0]
        PR.spec(d)["mirror"] = True
        after = PR._tech_paths(d, 0)[0][1][0]
        tw = PR.trim_mm(d, 0, real=False)[0]
        self.assertAlmostEqual(min(x for x, _ in after), tw - max(x for x, _ in before), places=3)
        # en el PDF el rojo queda a la derecha
        from PySide6.QtGui import QImage
        prof = PR.generic_profile()
        prof["color"] = "rgb"
        path = os.path.join(tempfile.mkdtemp(), "m.pdf")
        r = PR.export_print_pdf(d, path, G.ImageCache(), prof, marks=False, res=72)
        self.assertTrue(r["ok"], r["errors"])
        import flow_render as FR
        from PySide6.QtGui import QPainter
        img = QImage(200, 300, QImage.Format_RGB32)
        img.fill(0xFFFFFF)
        p = QPainter(img)
        p.scale(200 / w, 200 / w)
        PR._mirror(p, d, 0)
        FR.paint_page(p, d, 0, G.ImageCache(), elements=PR.artwork_elements(d, 0))
        p.end()
        self.assertEqual(img.pixelColor(195, 10).red(), 255)
        self.assertEqual(img.pixelColor(195, 10).green(), 0)
        self.assertEqual(img.pixelColor(5, 10).green(), 255)

    def test_flow_buttons(self):
        import flow
        import flow_panels_ui as FPU
        v = flow.FlowView(tempfile.mkdtemp())
        v.new_print_document("Rotulación y gran formato", accept=lambda dlg: True)
        n = len(v.doc["pages"][0]["elements"])
        els = FPU.add_eyelets(v, accept=lambda dlg: True)
        self.assertTrue(els)
        self.assertEqual(len(v.doc["pages"][0]["elements"]), n + len(els))
        self.assertEqual(len(FPU.add_hem(v, accept=lambda dlg: True)), 4)
        self.assertTrue(FPU.toggle_mirror(v))
        self.assertTrue(PR.spec(v.doc)["mirror"])
        v.undo()
        self.assertNotIn("mirror", PR.spec(v.doc))


class DistanceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_figures(self):
        self.assertAlmostEqual(PR.distance_ppi(1.0), 3438 / (1000 / 25.4), places=3)    # ≈ 87 ppp a 1 m
        self.assertLess(PR.distance_ppi(10), 10)
        self.assertAlmostEqual(PR.distance_letter_mm(10), 83, places=3)

    def test_preflight_by_distance_and_hem(self):
        import graphics_engine as G
        d = PR.new_print_document("Lona PVC 300×100")
        txt = G.text_el(d, "Oferta") if hasattr(G, "text_el") else None
        self.assertIsNotNone(txt)
        txt.update(x=PR.mm_to_px(d, 100), y=PR.mm_to_px(d, 5), size=PR.mm_to_px(d, 20))   # mayúscula ≈ 14 mm
        d["pages"][0]["elements"].append(txt)
        codes = {r["code"] for r in PR.preflight(d, PR.generic_profile(), G.ImageCache())}
        self.assertNotIn("view_text", codes)          # sin distancia no se juzga
        PR.spec(d)["view_m"] = 10
        issues = PR.preflight(d, PR.generic_profile(), G.ImageCache())
        view = [r for r in issues if r["code"] == "view_text"]
        self.assertEqual(len(view), 1)
        self.assertIn("manda tu taller", view[0]["message"])
        self.assertTrue(any(r["code"] == "view_distance" and "1 minuto de arco" in r["message"] for r in issues))
        PR.add_hem(d, 0, 30, "t")
        self.assertTrue(any(r["code"] == "hem" for r in PR.preflight(d, PR.generic_profile(), G.ImageCache())))
        PR.spec(d)["view_m"] = 1
        codes = {r["code"] for r in PR.preflight(d, PR.generic_profile(), G.ImageCache())}
        self.assertNotIn("view_text", codes)

    def test_flow_sets_distance(self):
        import flow
        import flow_panels_ui as FPU
        v = flow.FlowView(tempfile.mkdtemp())
        v.new_print_document("Cartelería", accept=lambda dlg: True)
        FPU.set_view_distance(v, 3)
        self.assertEqual(PR.view_distance_m(v.doc), 3.0)
        FPU.set_view_distance(v, 0)
        self.assertIsNone(PR.view_distance_m(v.doc))


class CampaignTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def _poster(self):
        import graphics_engine as G
        d = PR.new_print_document("Póster 50×70")
        d["name"] = "Concierto"
        bg = G.shape_el(d, "rect", x=0, y=0, w=d["w"], h=d["h"], fill="#202060")
        t = G.text_el(d, "CONCIERTO")
        t.update(x=d["w"] * 0.1, y=d["h"] * 0.05, w=d["w"] * 0.8)
        d["pages"][0]["elements"] += [bg, t]
        PR.add_tech_shape(d, 0, "cut", "rect", 0, 0, 100, 100)
        return d

    def test_make_size_is_own_document(self):
        import flow_campaign as FC
        src = self._poster()
        d = FC.make_size(src, "Valla 8×3 m", source_path="x.pfflow")
        self.assertNotEqual(d["id"], src["id"])
        self.assertEqual(PR.spec(d)["product"], "Valla 8×3 m")
        self.assertEqual(PR.spec(d)["scale"], 10.0)
        els = d["pages"][0]["elements"]
        self.assertFalse([e for e in els if e.get("tech")])
        bg = els[0]
        self.assertAlmostEqual(bg["w"], d["w"], delta=1)          # el fondo llena la medida nueva
        self.assertAlmostEqual(bg["h"], d["h"], delta=1)
        self.assertEqual(PR.spec(d)["campaign"]["sig"], FC.artwork_sig(src))
        self.assertEqual(src["pages"][0]["elements"][0]["w"], src["w"])   # el origen no cambia

    def test_state_warns_never_redoes(self):
        import flow_campaign as FC
        import flow_store as FS
        cfg = tempfile.mkdtemp()
        src = self._poster()
        sp = FS.save(cfg, src, FS.doc_path(cfg, src["id"]))
        d = FC.make_size(src, "Mupi 118,5×175", source_path=sp)
        self.assertEqual(FC.state(d)["kind"], "current")
        PR.spec(src)["view_m"] = 3                          # cambiar el perfil o la distancia no desfasa
        FS.save(cfg, src, sp)
        self.assertEqual(FC.state(d)["kind"], "current")
        src["pages"][0]["elements"][1]["text"] = "CONCIERTO 2"
        FS.save(cfg, src, sp)
        before = json_copy(d)
        st = FC.state(d)
        self.assertEqual(st["kind"], "outdated")
        self.assertIn("No se rehace sola", FC.message(st))
        self.assertEqual(d, before)
        os.remove(sp)
        self.assertEqual(FC.state(d)["kind"], "missing")

    def test_flow_make_sizes(self):
        import flow
        import flow_panels_ui as FPU
        v = flow.FlowView(tempfile.mkdtemp())
        v.new_print_document("Cartelería", accept=lambda dlg: True)
        v.doc["pages"][0]["elements"] += self._poster()["pages"][0]["elements"][:2]
        v.commit("arte")
        paths = FPU.make_sizes(v, [("Póster A2", None, None), ("Lona PVC 300×100", 4000, 1000)])
        self.assertEqual(len(paths), 2)
        self.assertEqual(len(PR.spec(v.doc)["campaign_sizes"]), 2)
        self.assertIn("2 medida", v.campaign_lbl.text())
        v.open_path(paths[1])
        self.assertEqual(PR.spec(v.doc)["nominal_mm"], [3000, 1000])
        self.assertIn("al día", v.campaign_lbl.text())
        self.assertTrue(v.campaign_open.isVisibleTo(v) or not v.isVisible())


class TemplatesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_sign_templates_pass_their_distance(self):
        import flow_templates as TP
        import graphics_engine as G
        ids = [t[0] for t in TP.TEMPLATES if t[2] == "Cartelería y rotulación"]
        self.assertEqual(set(ids), {"cartel_evento", "lona", "rollup"})
        for tid in ids:
            with self.subTest(tid):
                d = TP.create(tid)
                self.assertTrue(PR.view_distance_m(d))
                issues = PR.preflight(d, PR.generic_profile(), G.ImageCache())
                self.assertFalse([r for r in issues if r["code"] in ("view_text", "small_text")],
                                 [r["message"] for r in issues])
        self.assertEqual(PR.spec(TP.create("lona"))["scale"], 10.0)


def json_copy(d):
    import json
    return json.loads(json.dumps(d))


if __name__ == "__main__":
    unittest.main()

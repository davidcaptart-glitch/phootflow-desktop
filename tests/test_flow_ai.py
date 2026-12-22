"""Las herramientas de FLOW para la IA (`flow_ai_core`, `flow_ai`): leer, comprobar con su arreglo y cambiar
elementos con las de Graphics, sin cambiar nada si fallan. Documentos sintéticos, sin red."""
import copy
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402  (offscreen + fuentes de Windows)
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import flow_ai_core as C  # noqa: E402
import flow_model as FM  # noqa: E402
import flow_templates as FTP  # noqa: E402
import flow_text as FT  # noqa: E402
import graphics_engine as G  # noqa: E402
import production as PR  # noqa: E402


def snap(doc):
    return json.dumps(doc, sort_keys=True, default=str)


def rules(out, sev=("error", "warn")):
    return [x["rule"] for x in out["issues"] if x["severity"] in sev]


class Base(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.ctx = C.Ctx(cfg_dir=self.cfg)

    def tearDown(self):
        shutil.rmtree(self.cfg, ignore_errors=True)

    def call(self, doc, tool, **p):
        return C.apply(tool, doc, self.ctx, **p)


class ReadTest(Base):
    def test_read_template(self):
        d = FTP.create("revista_boda")
        out = self.call(d, "flow.doc.read")["document"]
        self.assertEqual(out["unit"], "mm")
        self.assertEqual((out["width"], out["height"]), (210.0, 297.0))
        self.assertEqual(len(out["pages"]), 4)
        self.assertEqual(out["layout"]["columns"], 2)
        self.assertIn("titulo", [s["id"] for s in out["styles"]["para"]])
        self.assertEqual(len(out["stories"]), 1)
        self.assertEqual(out["pages"][3]["empty_frames"], 4)
        doc1 = self.call(d, "flow.doc.read", page=1)["document"]
        self.assertNotIn("elements", doc1["pages"][0])                    # con page, solo los de esa página
        one = doc1["pages"][1]["elements"]
        self.assertTrue(any(e.get("story") for e in one))
        self.assertTrue(any(e.get("style") == "titulo" for e in one))

    def test_templates_list(self):
        out = self.call(None, "flow.templates.list")
        self.assertIn("cartel_evento", [t["id"] for t in out["templates"]])
        self.assertIn("Álbum 30×30 cm", [p["name"] for p in out["presets"]])

    def test_bad_page(self):
        d = FTP.create("menu")
        with self.assertRaises(C.ToolError):
            self.call(d, "flow.doc.read", page=7)


class CheckTest(Base):
    def test_templates_are_clean(self):
        """Las plantillas de Flow pasan su propia comprobación (sin errores ni avisos)."""
        for t in FTP.TEMPLATES:
            d = FTP.create(t[0])
            FM.normalize(d)
            out = self.call(d, "flow.doc.check")
            self.assertEqual(rules(out), [], t[0])

    def test_check_changes_nothing(self):
        d = FTP.create("cartel_evento")
        before = snap(d)
        self.call(d, "flow.doc.check")
        self.assertEqual(snap(d), before)

    def test_bleed_and_safe_area_fixes(self):
        d = PR.new_print_document("Póster A3", name="Prueba")
        w, h = d["w"], d["h"]
        band = FM.add_shape(d, 0, "rect", x=0, y=h * .8, w=w, h=h * .2, fill="#203060")
        t = FM.add_text(d, 0, "Al borde", "body")
        t.update(x=1.0, y=h * .4, color="#05070F")
        out = self.call(d, "flow.doc.check")
        fixes = {x["rule"]: x["fix"] for x in out["issues"] if x.get("fix")}
        self.assertEqual(fixes["no_bleed"], {"tool": "flow.el.to_bleed", "params": {"id": band["id"]}})
        self.assertEqual(fixes["safe_area"]["tool"], "flow.el.set_box")
        for f in fixes.values():
            self.call(d, f["tool"], **f["params"])
        self.assertLess(band["x"], 0)
        self.assertGreater(band["y"] + band["h"], h)
        again = rules(self.call(d, "flow.doc.check"))
        self.assertNotIn("no_bleed", again)
        self.assertNotIn("safe_area", again)

    def test_overset_fix_continues_story(self):
        d = FTP.create("revista_boda")
        sid = next(iter(d["stories"]))
        FT.set_story_text(d, d["stories"][sid], FTP.SAMPLE * 60)
        FT.reflow(d)
        out = self.call(d, "flow.doc.check")
        fix = next(x["fix"] for x in out["issues"] if x["rule"] == "overset")
        self.assertEqual(fix, {"tool": "flow.text.continue", "params": {"story": sid}})
        n = len(d["pages"])
        res = self.call(d, fix["tool"], **fix["params"])
        self.assertGreater(res["added_pages"], 0)
        self.assertEqual(len(d["pages"]), n + res["added_pages"])
        self.assertFalse(res["overflow"])
        self.assertNotIn("overset", rules(self.call(d, "flow.doc.check")))

    def test_contrast_measured_on_page_with_fix(self):
        d = PR.new_print_document("Póster A3", name="Contraste")
        FM.add_shape(d, 0, "rect", x=-50, y=-50, w=d["w"] + 100, h=d["h"] + 100, fill="#14142A")
        t = FM.add_text(d, 0, "Oscuro sobre oscuro", "title")
        t.update(x=d["w"] * .2, y=d["h"] * .4, w=d["w"] * .6, color="#202040", size=G.mm_to_px(20))
        out = self.call(d, "flow.doc.check")
        fix = next(x["fix"] for x in out["issues"] if x["rule"] == "text_contrast")
        self.assertEqual(fix["tool"], "flow.el.set_color")
        self.call(d, fix["tool"], **fix["params"])
        self.assertNotIn("text_contrast", rules(self.call(d, "flow.doc.check")))

    def test_screen_document_has_no_print_checks(self):
        d = FTP.create("propuesta")
        self.assertEqual([r for r in rules(self.call(d, "flow.doc.check"), ("error", "warn", "info"))
                          if r in ("bleed", "no_bleed", "icc", "dpi")], [])

    def test_text_on_empty_frame_waits_for_photo(self):
        d = FTP.create("cartel_evento")
        out = self.call(d, "flow.doc.check")
        self.assertIn("empty_frame", rules(out, ("info",)))
        self.assertNotIn("text_contrast", rules(out))


class ElementTest(Base):
    def test_graphics_tool_on_its_page(self):
        d = FTP.create("revista_boda")
        title = next(e for e in d["pages"][1]["elements"] if e.get("type") == "text" and not e.get("story"))
        out = self.call(d, "flow.el.set_color", id=title["id"], color="#8A1538")
        self.assertEqual(out["page"], 1)
        self.assertEqual(title["color"], "#8A1538")
        self.assertEqual(self.ctx.page, 1)
        out = self.call(d, "flow.el.set_box", id=title["id"], x=30, y=20)
        self.assertAlmostEqual(out["element"]["x"], 30.0)
        self.assertAlmostEqual(title["x"], G.mm_to_px(30))

    def test_failure_changes_nothing(self):
        d = FTP.create("revista_boda")
        before = snap(d)
        with self.assertRaises(C.ToolError):
            self.call(d, "flow.el.set_color", id="nope", color="#000000")
        with self.assertRaises(Exception):
            self.call(d, "flow.el.set_color", id=d["pages"][0]["elements"][1]["id"], color="azulito")
        self.assertEqual(snap(d), before)

    def test_master_element_is_not_changed_from_a_page(self):
        d = FTP.create("revista_boda")
        m = d["masters"][0]
        el = G.text_el(C.page_view(d, 0, []), "Folio", "body")
        m["elements"].append(el)
        with self.assertRaises(C.ToolError) as cm:
            self.call(d, "flow.el.set_color", id=el["id"], color="#000000")
        self.assertIn("maestra", str(cm.exception))

    def test_group_across_pages_refused(self):
        d = FTP.create("revista_boda")
        a = d["pages"][0]["elements"][1]["id"]
        b = d["pages"][1]["elements"][0]["id"]
        with self.assertRaises(C.ToolError):
            self.call(d, "flow.el.group", ids=f"{a},{b}")


class WindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import flow
        import flow_store as FS
        cls.cfg = tempfile.mkdtemp()
        cls.v = flow.FlowView(cls.cfg)
        doc = FTP.create("revista_boda")
        FM.normalize(doc)
        cls.v.load_doc(doc, FS.doc_path(cls.cfg, doc["id"]))

    @classmethod
    def tearDownClass(cls):
        cls.v.close()
        cls.v.deleteLater()
        APP.processEvents()
        shutil.rmtree(cls.cfg, ignore_errors=True)

    def test_run_is_one_undo_step(self):
        from actions import bind as AB
        import flow_ai
        v = self.v
        title = next(e for e in v.doc["pages"][1]["elements"] if e.get("type") == "text" and not e.get("story"))
        before = copy.deepcopy(title)
        self.assertIsNotNone(AB.handler("flow.el.set_color"))           # enlazada con las demás de Flow
        out = flow_ai.run(v, "flow.el.set_color", id=title["id"], color="#8A1538")
        self.assertEqual(v.page, 1)
        self.assertEqual(FM.find(v.doc, title["id"])[1]["color"], "#8A1538")
        self.assertIn("element", out)
        v.undo()
        self.assertEqual(FM.find(v.doc, title["id"])[1]["color"], before["color"])

    def test_read_needs_no_undo(self):
        import flow_ai
        n = self.v.hist.can_undo()
        out = flow_ai.run(self.v, "flow.doc.read")
        self.assertIn("document", out)
        self.assertEqual(self.v.hist.can_undo(), n)


if __name__ == "__main__":
    unittest.main()

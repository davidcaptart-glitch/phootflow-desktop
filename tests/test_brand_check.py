"""BRAND STUDIO fase 5 (motor): coherencia de marca sin corregir sola; corregir solo al pedirlo."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from PySide6.QtCore import Qt  # noqa: E402

import graphics_engine as G  # noqa: E402
from brand_core import applications as BA  # noqa: E402
from brand_core import check as CK  # noqa: E402
from brand_core import model as BM  # noqa: E402
from brand_core import store as BS  # noqa: E402


class TestCheck(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        b = BS.create(self.dir, "Café", colors=[BM.new_color("#1D3B8A", "Azul"),
                                                 BM.new_color("#F2C14E", "Oro", "secondary")])
        BM.set_fonts(b, "Georgia", "Arial")
        self.b = b

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_colors_fonts_contrast_and_fix(self):
        d = G.new_design(1080, 1080)
        d["elements"].append(G.text_el(d, "Hola", "title", color="#FF0000", font="Comic Sans MS"))
        codes = {i["code"] for i in CK.check(d, self.b)}
        self.assertTrue({"colors_only_palette", "fonts_only_brand"} <= codes)
        before = G.ensure_pages(dict(d))["elements"][0]["color"]
        self.assertEqual(before, "#FF0000")                      # check no toca nada
        for i in CK.check(d, self.b, only=["colors_only_palette", "fonts_only_brand"]):
            self.assertTrue(CK.fix(d, i, self.b))
        self.assertEqual(CK.check(d, self.b, only=["colors_only_palette", "fonts_only_brand"]), [])
        self.assertIn("text_contrast", {i["code"] for i in CK.check(d, self.b)})

    def test_rules_configurable(self):
        self.assertTrue(CK.set_rule(self.b, "colors_only_palette", enabled=False))
        self.assertFalse(CK.set_rule(self.b, "colors_only_palette", enabled=False))
        d = G.new_design(100, 100)
        d["elements"].append(G.shape_el(d, "rect", fill="#00FF00"))
        self.assertNotIn("colors_only_palette", {i["code"] for i in CK.check(d, self.b)})
        CK.set_rule(self.b, "colors_only_palette", enabled=True, tolerance_de=500)
        self.assertNotIn("colors_only_palette", {i["code"] for i in CK.check(d, self.b)})


    def test_save_keeps_backup_and_flow_versions(self):
        import flow_model as FM
        import flow_store as FS
        d = G.new_design(100, 100)
        d["elements"].append(G.text_el(d, "x", color="#FF0000", font="Arial"))
        path = G.save(d, G.designs_dir(self.dir))
        i = next(i for i in CK.check(d, self.b) if i["code"] == "colors_only_palette")
        d2 = CK.load(path)
        self.assertTrue(CK.fix(d2, i, self.b))
        CK.save(self.dir, d2, path, self.b)
        self.assertEqual(len(os.listdir(os.path.join(BA.cache_dir(self.dir, self.b), "copias"))), 1)
        self.assertNotIn("colors_only_palette", {x["code"] for x in CK.check(CK.load(path), self.b)})
        doc = FM.new_document("F", preset_name="Manual A4")
        doc["pages"][0]["bg"] = "#00FF00"
        fp = FS.save(self.dir, doc)
        issue = next(i for i in CK.check(CK.load(fp), self.b) if i["code"] == "colors_only_palette")
        self.assertEqual(issue["data"]["key"], "bg")
        doc = CK.load(fp)
        self.assertTrue(CK.fix(doc, issue, self.b))
        CK.save(self.dir, doc, fp, self.b)
        self.assertTrue(FS.versions(self.dir, doc["id"]))
        self.assertEqual(CK.load(fp)["pages"][0]["bg"].upper(), "#F2C14E")


class TestView(unittest.TestCase):
    def setUp(self):
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QMessageBox
        import brand_studio.view as BV
        self.dir = tempfile.mkdtemp()
        b = BS.create(self.dir, "Café", colors=[BM.new_color("#1D3B8A", "Azul")])
        BM.set_fonts(b, "Georgia", "Arial")
        self.b = BS.save(self.dir, b)
        self.opened = []

        class Host:
            def open_from_flow(host, env, path):
                self.opened.append((env, path))

        self._q, self._i = QMessageBox.question, QMessageBox.information
        QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
        QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
        self.v = BV.BrandStudioView(self.dir, Host(), QSettings(os.path.join(self.dir, "b.ini"),
                                                                QSettings.IniFormat))
        self.v._fill_pick(self.b["id"])
        self.v._open_selected()

    def tearDown(self):
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.question, QMessageBox.information = self._q, self._i
        self.v.close()
        self.v.deleteLater()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_rules_check_fix_open(self):
        v = self.v
        self.assertFalse(v.frame.is_locked("consistency"))
        self.assertEqual(v.ck_rules.count(), len(CK.RULES))
        v.ck_rules.setCurrentRow(0)
        v.ck_rules.item(0).setCheckState(Qt.Unchecked)
        self.assertFalse(CK.rules(v.b)[0]["enabled"])
        v.ck_rules.item(0).setCheckState(Qt.Checked)
        d = G.new_design(1080, 1080)
        d["elements"].append(G.text_el(d, "Hola", "title", color="#FF0000", font="Comic Sans MS"))
        d["brand"] = BM.ref(v.b)
        G.save(d, G.designs_dir(self.dir))
        res = v.run_check()
        codes = [i["code"] for _p, i in res]
        self.assertIn("fonts_only_brand", codes)
        v.ck_list.setCurrentRow(codes.index("fonts_only_brand"))
        self.assertTrue(v.fix_issue())
        self.assertNotIn("fonts_only_brand", [i["code"] for _p, i in v._ck_results])
        v.ck_list.setCurrentRow(0)
        v.open_issue()
        self.assertEqual(self.opened[-1][0], "graphics")


if __name__ == "__main__":
    unittest.main()

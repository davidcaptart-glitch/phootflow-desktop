"""BRAND STUDIO fase 2: el manual de marca como documento de Flow (generar, qué cambiaría, actualizar sin pisar lo
hecho a mano, manual aprobado guardado, PDF con preflight) y la sección «Manual» de la vista. Sin fotos ni red."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.environ.get("QT_QPA_PLATFORM") == "offscreen" and os.path.isdir(os.path.join(os.environ.get("WINDIR", ""),
                                                                                    "Fonts")):
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ["WINDIR"], "Fonts"))

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import flow_assets as FA  # noqa: E402
import flow_store as FS  # noqa: E402
import vector_model as VM  # noqa: E402
from brand_core import guidelines as GL  # noqa: E402
from brand_core import logos as BL  # noqa: E402
from brand_core import model as BM  # noqa: E402
from brand_core import store as BS  # noqa: E402


def _keys(doc):
    return [e.get("bg_key") for p in doc["pages"] for e in p["elements"]]


class Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")
        os.makedirs(self.cfg)
        b = BS.create(self.cfg, "Café Norte", colors=[BM.new_color("#1D3B8A", "Azul"),
                                                       BM.new_color("#F2C14E", "Oro", "secondary")])
        b["identity"].update(tagline="Café de verdad", description="Tostadores desde 1990.", values=["Calidad"])
        BM.set_fonts(b, "Georgia", "Arial")
        path = BL.new_logo_document(self.cfg, b, "Logo")
        d = VM.load(path)
        d["root"]["children"][0]["children"].append(VM.rect(0, 0, 800, 400, st=VM.style(fill="#1D3B8A")))
        VM.save(d, path)
        lg = BM.new_logo(FA.asset_record(path, "vector"))
        lg["clear_space"], lg["min"] = {"unit": "pct", "value": 10}, {"mm": 20, "px": 120}
        b["logos"].append(lg)
        self.b = BS.save(self.cfg, b)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)


class TestBuild(Tmp):
    def test_sections_and_linked_data(self):
        doc = GL.build(self.b)
        secs = [p["brand_section"] for p in doc["pages"]]
        for sid in ("cover", "index", "intro", "logo", "protection", "misuse", "colors", "tints", "type",
                    "hierarchy"):
            self.assertIn(sid, secs)
        for sid in ("variants", "resources", "rules"):    # sin datos: sin páginas
            self.assertNotIn(sid, secs)
        keys = _keys(doc)
        self.assertIn(f"colors.{self.b['colors'][0]['id']}.swatch", keys)
        self.assertIn("cover.logo", keys)
        self.assertTrue(all(not GL.edited(e) for p in doc["pages"] for e in p["elements"]))
        logo_id = self.b["logos"][0]["asset"]["id"]
        self.assertIn(logo_id, doc["assets"])              # el logotipo va por referencia, como en Flow
        self.assertEqual(doc["brand"]["id"], self.b["id"])
        self.assertIn("fp", doc["brand"])
        idx = next(e for p in doc["pages"] for e in p["elements"] if e.get("bg_key") == "index.list")
        self.assertIn("Paleta de color", idx["text"])
        self.assertEqual(GL.changes_text(GL.changes(doc, self.b)), "El manual ya está al día con la marca.")

    def test_only_chosen_sections(self):
        doc = GL.build(self.b, ("cover", "colors"))
        self.assertEqual({p["brand_section"] for p in doc["pages"]}, {"cover", "colors"})

    def test_print_color_warning_always_present(self):
        doc = GL.build(self.b, ("colors",))
        note = next(e for p in doc["pages"] for e in p["elements"] if e.get("bg_key") == "colors.note")
        self.assertIn("ICC", note["text"])


class TestUpdate(Tmp):
    def test_update_keeps_hand_edits_and_added_content(self):
        g = GL.create_manual(self.cfg, self.b)
        self.b = BS.save(self.cfg, self.b)
        self.assertEqual(GL.state(g, self.b), "current")      # guardar la lista de manuales no lo desfasa
        doc = GL.load_manual(g)
        tag = next(e for p in doc["pages"] for e in p["elements"] if e.get("bg_key") == "intro.tagline")
        tag["text"] = "Escrito a mano"
        doc["pages"][2]["elements"].append({"id": "mio", "type": "text", "text": "nota", "x": 0, "y": 0, "w": 9,
                                            "h": 9})
        extra = {"id": "pextra", "name": "", "master": None, "bg": "#FFFFFF", "elements": [], "notes": "",
                 "section": ""}
        doc["pages"].insert(3, extra)                       # página añadida a mano detrás de «La marca»
        FS.save(self.cfg, doc, g["doc"], version=False)
        self.b["colors"][0]["hex"] = "#0A2A6A"
        self.b["identity"]["tagline"] = "Nuevo eslogan"
        self.b = BS.save(self.cfg, self.b)
        self.assertEqual(GL.state(g, self.b), "outdated")
        rep = GL.changes(GL.load_manual(g), self.b)
        self.assertEqual(rep["colors"]["status"], "changed")
        self.assertEqual(rep["intro"]["kept"], 1)
        self.assertEqual(FS.read(g["doc"])["pages"][2]["elements"][-1]["id"], "mio")   # changes no toca nada
        GL.update_manual(self.cfg, g, self.b)
        doc = GL.load_manual(g)
        els = [e for p in doc["pages"] for e in p["elements"]]
        self.assertTrue(any(e.get("text") == "Escrito a mano" for e in els))
        self.assertTrue(any(e.get("id") == "mio" for e in els))
        self.assertEqual(doc["pages"][3]["id"], "pextra")
        sw = next(e for e in els if e.get("bg_key") == f"colors.{self.b['colors'][0]['id']}.swatch")
        self.assertEqual(sw["fill"], "#0A2A6A")
        self.assertEqual(GL.state(g, self.b), "current")
        self.assertTrue(FS.versions(self.cfg, doc["id"]))   # antes de actualizar se guardó una versión

    def test_new_data_adds_section_and_removed_data_drops_it(self):
        g = GL.create_manual(self.cfg, self.b)
        self.b["notes"] = "No usar sobre fotos con mucho detalle."
        rep = GL.changes(GL.load_manual(g), self.b)
        self.assertEqual(rep["rules"]["status"], "new")
        GL.update_manual(self.cfg, g, self.b)
        self.assertIn("rules", [p["brand_section"] for p in GL.load_manual(g)["pages"]])
        self.b["notes"] = ""
        self.assertEqual(GL.changes(GL.load_manual(g), self.b)["rules"]["status"], "removed")

    def test_approved_manual_is_kept_as_version(self):
        g = GL.create_manual(self.cfg, self.b)
        g["status"] = "approved"
        self.b["colors"][1]["hex"] = "#000000"
        GL.update_manual(self.cfg, g, self.b)
        self.assertEqual(g["status"], "draft")
        self.assertTrue(os.path.isfile(g["approved_version"]))
        old = FS.restore_version(g["approved_version"])
        sw = next(e for p in old["pages"] for e in p["elements"]
                  if e.get("bg_key") == f"colors.{self.b['colors'][1]['id']}.swatch")
        self.assertEqual(sw["fill"], "#F2C14E")             # el aprobado sigue como estaba

    def test_missing_document(self):
        g = GL.create_manual(self.cfg, self.b)
        os.remove(g["doc"])
        self.assertEqual(GL.state(g, self.b), "missing")
        with self.assertRaises(ValueError):
            GL.update_manual(self.cfg, g, self.b)


class TestPdf(Tmp):
    def test_export_with_preflight(self):
        g = GL.create_manual(self.cfg, self.b, ("cover", "colors"))
        out = os.path.join(self.dir, "manual.pdf")
        r, issues = GL.export_pdf(g, out)
        self.assertTrue(os.path.isfile(out))
        self.assertEqual(r["pages"], 2)
        self.assertTrue(r["ok"])
        self.assertIn("bleed", {i["code"] for i in issues})             # para imprenta, sí
        r, issues = GL.export_pdf(g, out, target="screen")
        self.assertTrue(r["ok"])
        self.assertFalse({"bleed", "icc", "profile"} & {i["code"] for i in issues})

    def test_el_manual_no_se_avisa_de_si_mismo(self):
        from brand_core import check as CK
        g = GL.create_manual(self.cfg, self.b)
        doc = GL.load_manual(g)
        self.assertEqual([i["message"] for i in CK.check(doc, self.b)], [])
        t = next(e for pg in doc["pages"] for e in pg["elements"] if e.get("bg_key") and e["type"] == "text")
        t["color"] = "#00FF7F"                                          # lo que cambia el usuario, sí
        own = CK.check(doc, self.b)
        self.assertLessEqual({i["element"] for i in own}, {t["id"], ""})  # "" = la licencia de su fuente
        self.assertIn("colors_only_palette", {i["code"] for i in own})


class TestView(Tmp):
    def setUp(self):
        super().setUp()
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QMessageBox
        import brand_studio.view as BV
        self.opened = []

        class Host:
            def open_from_flow(host, env, path):
                self.opened.append((env, path))

        self._q = QMessageBox.question
        QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
        self._i = QMessageBox.information
        QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
        self.v = BV.BrandStudioView(self.cfg, Host(),
                                    QSettings(os.path.join(self.dir, "b.ini"), QSettings.IniFormat))
        self.v._fill_pick(self.b["id"])
        self.v._open_selected()

    def tearDown(self):
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.question, QMessageBox.information = self._q, self._i
        self.v.close()
        self.v.deleteLater()
        super().tearDown()

    def test_create_update_open(self):
        self.assertEqual(self.v.m_list.count(), 0)
        self.v.create_manual()
        self.assertEqual(self.v.m_list.count(), 1)
        g = self.v._cur_manual()
        self.assertEqual(BS.load(self.cfg, self.b["id"])["guidelines"][0]["id"], g["id"])
        self.assertEqual(GL.state(g, self.v.b), "current")
        self.v.m_status.setCurrentIndex(self.v.m_status.findData("approved"))
        self.v._manual_set_status()
        self.assertEqual(self.v._cur_manual()["status"], "approved")
        self.v.b["colors"][0]["hex"] = "#222222"
        self.v._changed("Color")
        self.v.save_now()
        self.assertEqual(GL.state(self.v._cur_manual(), self.v.b), "outdated")
        self.v.update_manual()
        g = self.v._cur_manual()
        self.assertEqual((g["status"], GL.state(g, self.v.b)), ("draft", "current"))
        self.v.open_manual()
        self.assertEqual(self.opened[-1], ("flow", g["doc"]))
        self.v.remove_manual()
        self.assertEqual(self.v.m_list.count(), 0)
        self.assertTrue(os.path.isfile(g["doc"]))             # quitarlo de la lista no borra el documento


if __name__ == "__main__":
    unittest.main()

"""BRAND STUDIO fase 3: aplicaciones de marca como diseños de Graphics (crear, enlazar colores/fuentes/textos/logo,
avisar cuando la marca cambia, actualizar sin pisar lo hecho a mano, copia si está aprobada), registro de usos y la
sección «Aplicaciones» de la vista. Sin fotos ni red."""
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import flow_assets as FA  # noqa: E402
import graphics_engine as G  # noqa: E402
import vector_model as VM  # noqa: E402
from brand_core import applications as BA  # noqa: E402
from brand_core import logos as BL  # noqa: E402
from brand_core import model as BM  # noqa: E402
from brand_core import refs as RF  # noqa: E402
from brand_core import store as BS  # noqa: E402


def _els(d):
    return [e for p in d["pages"] for e in p["elements"]]


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _by(d, key):
    return next(e for e in _els(d) if e.get("brand") == key)


class Tmp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")
        os.makedirs(self.cfg)
        b = BS.create(self.cfg, "Café Norte", colors=[BM.new_color("#1D3B8A", "Azul"),
                                                       BM.new_color("#F2C14E", "Oro", "secondary")])
        b["identity"]["tagline"] = "Café de verdad"
        BM.set_fonts(b, "Georgia", "Arial")
        for k, v in dict(person="Ana Ruiz", role="Dirección", phone="600 000 000", email="hola@cafe.test",
                         web="cafe.test", address="Calle Mayor 1").items():
            BA.set_contact(b, k, v)
        path = BL.new_logo_document(self.cfg, b, "Logo")
        d = VM.load(path)
        d["root"]["children"][0]["children"].append(VM.rect(0, 0, 800, 400, st=VM.style(fill="#1D3B8A")))
        VM.save(d, path)
        b["logos"].append(BM.new_logo(FA.asset_record(path, "vector")))
        self.b = BS.save(self.cfg, b)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)


class TestCreate(Tmp):
    def test_every_kind_is_a_graphics_design(self):
        for kind in BA.KINDS:
            g = BA.create(self.cfg, self.b, kind)
            self.assertEqual(g["target"]["module"], "graphics")
            self.assertTrue(g["target"]["path"].startswith(G.designs_dir(self.cfg)))
            d = BA.load_design(g)
            self.assertEqual(d["brand"]["id"], self.b["id"])
            self.assertEqual(BA.state(g, self.b), ("current", []), kind)
            self.assertTrue(any(e.get("brand") == "logo" for e in _els(d)), kind)
        self.assertEqual(len(BA.entries(self.b)), len(BA.KINDS))
        card = BA.load_design(BA.entries(self.b)[0])
        self.assertEqual(len(card["pages"]), 2)                 # anverso y reverso
        self.assertEqual(_by(card, "person")["text"], "Ana Ruiz")
        self.assertEqual(_by(card, "person")["font"], "Georgia")
        self.assertIn("cafe.test", _by(card, "contact")["text"])

    def test_logo_rendered_to_png_with_its_aspect(self):
        d = BA.build(self.cfg, self.b, "letterhead")
        lg = _by(d, "logo")
        self.assertTrue(lg["path"].endswith(".png") and os.path.isfile(lg["path"]))
        ab = VM.load(self.b["logos"][0]["asset"]["path"])["artboards"][0]
        self.assertAlmostEqual(lg["w"] / lg["h"], ab["w"] / ab["h"], delta=0.02)    # la mesa del logotipo

    def test_empty_contact_is_not_placed(self):
        BA.set_contact(self.b, "person", "")
        d = BA.build(self.cfg, self.b, "business_card")
        self.assertFalse(any(e.get("brand") == "person" for e in _els(d)))

    def test_template_with_brand(self):
        name = BA.templates()[0][1]
        g = BA.create(self.cfg, self.b, BA.TEMPLATE, template=name)
        d = BA.load_design(g)
        pal = [c.upper() for c in BM.palette(self.b)]
        cols = [e[k][:7].upper() for e in _els(d) for k in ("fill", "color")
                if isinstance(e.get(k), str) and len(e[k].lstrip("#")) >= 6 and not e[k].endswith("00")]
        self.assertTrue(cols and all(c in pal for c in cols))
        self.assertTrue(all(e["font"] in ("Georgia", "Arial") for e in _els(d) if e["type"] == "text"))

    def test_note_when_logo_not_for_dark_background(self):
        d = BA.build(self.cfg, self.b, "social_square")
        self.assertTrue(any("fondos oscuros" in n for n in d["brand_application"]["notes"]))


class TestUpdate(Tmp):
    def _change_brand(self):
        self.b["colors"][0]["hex"] = "#8A1D3B"
        BM.set_fonts(self.b, "Verdana", "Arial")
        BA.set_contact(self.b, "web", "nuevo.test")
        self.b = BS.save(self.cfg, self.b)

    def test_outdated_changes_and_update_keep_hand_edits(self):
        g = BA.create(self.cfg, self.b, "business_card")
        d = BA.load_design(g)
        bar = next(e for e in d["pages"][0]["elements"] if e.get("name") == "Franja")
        bar["fill"] = "#00FF00"                                  # cambiado a mano
        _by(d, "person_role")["text"] = "Gerente"                # cambiado a mano
        G.save(d, os.path.dirname(g["target"]["path"]))
        self._change_brand()
        st, areas = BA.state(g, self.b)
        self.assertEqual(st, "outdated")
        self.assertEqual(set(areas), {"colors", "fonts", "texts"})
        before = _read(g["target"]["path"])
        self.assertTrue(BA.changes(self.cfg, g, self.b))
        self.assertEqual(_read(g["target"]["path"]), before)   # changes no toca nada
        ng, rep = BA.update_application(self.cfg, g, self.b)
        self.assertIs(ng, g)
        self.assertTrue(rep["colors"] and rep["fonts"] and rep["texts"])
        d = BA.load_design(g)
        self.assertEqual(BA.state(g, self.b)[0], "current")
        self.assertEqual(d["pages"][1]["bg"].upper(), "#8A1D3B")
        self.assertEqual(next(e for e in d["pages"][0]["elements"] if e.get("name") == "Franja")["fill"], "#00FF00")
        self.assertEqual(_by(d, "person")["font"], "Verdana")
        self.assertEqual(_by(d, "person_role")["text"], "Gerente")
        self.assertIn("nuevo.test", _by(d, "contact")["text"])
        copies = os.listdir(os.path.join(BA.cache_dir(self.cfg, self.b), "copias"))
        self.assertEqual(len(copies), 1)

    def test_approved_is_never_modified(self):
        g = BA.create(self.cfg, self.b, "social_square")
        g["status"] = "approved"
        self._change_brand()
        before = _read(g["target"]["path"])
        ng, _rep = BA.update_application(self.cfg, g, self.b)
        self.assertNotEqual(ng["id"], g["id"])
        self.assertEqual(ng["status"], "draft")
        self.assertEqual(ng["replaces"], g["id"])
        self.assertEqual(_read(g["target"]["path"]), before)
        self.assertEqual(BA.state(g, self.b)[0], "outdated")
        self.assertEqual(BA.state(ng, self.b)[0], "current")

    def test_new_logo_file_is_swapped(self):
        g = BA.create(self.cfg, self.b, "letterhead")
        old = _by(BA.load_design(g), "logo")["path"]
        lp = self.b["logos"][0]["asset"]["path"]
        d = VM.load(lp)
        d["root"]["children"][0]["children"].append(VM.rect(0, 0, 400, 400, st=VM.style(fill="#F2C14E")))
        VM.save(d, lp)
        os.utime(lp, (os.path.getmtime(lp) + 5,) * 2)
        self.b["logos"][0]["asset"] = FA.asset_record(lp, "vector")
        self.b = BS.save(self.cfg, self.b)
        self.assertIn("logos", BA.state(g, self.b)[1])
        _ng, rep = BA.update_application(self.cfg, g, self.b)
        self.assertEqual(rep["logos"], 1)
        self.assertNotEqual(_by(BA.load_design(g), "logo")["path"], old)

    def test_missing_and_remove(self):
        g = BA.create(self.cfg, self.b, "poster")
        os.remove(g["target"]["path"])
        self.assertEqual(BA.state(g, self.b)[0], "missing")
        self.assertRaises(FileNotFoundError, BA.update_application, self.cfg, g, self.b)
        self.assertTrue(BA.remove(self.b, g["id"]))
        self.assertEqual(BA.entries(self.b), [])


class TestRefs(Tmp):
    def test_uses_and_summary(self):
        self.assertIn("Ningún", RF.summary(self.cfg, self.b))
        g = BA.create(self.cfg, self.b, "social_story")
        other = G.new_design(100, 100)
        G.save(other, G.designs_dir(self.cfg))                   # no usa la marca
        us = RF.uses(self.cfg, self.b)
        self.assertEqual([(u["module"], u["kind"], u["app"]) for u in us], [("graphics", "application", g["id"])])
        self.b["colors"][0]["hex"] = "#000000"
        self.b = BS.save(self.cfg, self.b)
        self.assertEqual(RF.uses(self.cfg, self.b)[0]["stale"], ["colors"])
        self.assertIn("quedado atrás", RF.summary(self.cfg, self.b))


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

        self._q, self._i = QMessageBox.question, QMessageBox.information
        QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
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

    def test_section_unlocked(self):
        self.assertIn("applications", self.v.frame.keys())
        self.assertFalse(self.v.frame.is_locked("applications"))
        self.v.frame.go("applications")
        self.assertEqual(self.v.frame.current(), "applications")

    def test_create_status_update_open_remove(self):
        v = self.v
        self.assertEqual(v.ap_contact["person"].text(), "Ana Ruiz")
        v.ap_contact["phone"].setText("611 111 111")
        v.ap_contact["phone"].editingFinished.emit()
        self.assertEqual(BA.contact(v.b)["phone"], "611 111 111")
        v.ap_kind.setCurrentIndex(v.ap_kind.findData("business_card"))
        g = v.create_app()
        self.assertEqual(v.ap_list.count(), 1)
        self.assertEqual(BS.load(self.cfg, v.b["id"])["applications"][0]["id"], g["id"])
        v.ap_status.setCurrentIndex(v.ap_status.findData("approved"))
        v._app_set_status()
        self.assertEqual(BA.entry(v.b, g["id"])["status"], "approved")
        v.b["colors"][0]["hex"] = "#8A1D3B"
        v._changed("color")
        v.save_now()
        v._fill_apps(g["id"])
        self.assertIn(BA.STATE["outdated"], v.ap_list.item(0).text())
        v.update_app()                                           # aprobada → copia nueva
        self.assertEqual(v.ap_list.count(), 2)
        v.open_app()
        self.assertEqual(self.opened[-1][0], "graphics")
        self.assertTrue(os.path.isfile(self.opened[-1][1]))
        v.remove_app()
        self.assertEqual(v.ap_list.count(), 1)
        v._fill_dash()
        end = time.monotonic() + 20                      # se mira en otro hilo
        while "Mirando" in v.d_used.text() and time.monotonic() < end:
            app.processEvents()
        self.assertIn("Graphics", v.d_used.text())

    def test_template_from_view(self):
        g = self.v.create_app(BA.TEMPLATE)
        self.assertEqual(g["kind"], BA.TEMPLATE)
        self.assertEqual(g["template"], self.v.ap_tpl.currentData())


if __name__ == "__main__":
    unittest.main()

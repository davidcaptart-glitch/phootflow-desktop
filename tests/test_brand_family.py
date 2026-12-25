"""BRAND STUDIO fase 6: familias de marcas (herencia) y paquete de marca / portal con un Drive falso."""
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import datetime as dt  # noqa: E402

from brand_core import applications as BA  # noqa: E402
from brand_core import family as BF  # noqa: E402
from brand_core import model as BM  # noqa: E402
from brand_core import package as PK  # noqa: E402
from brand_core import store as BS  # noqa: E402


class FakeDrive:
    def __init__(self):
        self.items, self.perms, self.trashed, self.n = {}, {}, set(), 0

    def _id(self):
        self.n += 1
        return f"f{self.n}"

    def ensure_folder(self, name, parent):
        for k, v in self.items.items():
            if v == ("folder", name, parent):
                return k
        k = self._id()
        self.items[k] = ("folder", name, parent)
        return k

    def upload(self, path, parent, progress=None):
        k = self._id()
        with open(path, "rb") as f:
            self.items[k] = ("file", os.path.basename(path), parent, f.read())
        return k

    def update_content(self, fid, path):
        with open(path, "rb") as f:
            self.items[fid] = self.items[fid][:3] + (f.read(),)
        return fid

    def share_link(self, fid, role="reader"):
        self.perms[fid] = role
        return f"https://drive.example/{fid}"

    def unshare(self, fid):
        return 1 if self.perms.pop(fid, None) else 0

    def trash(self, fid):
        self.trashed.add(fid)

    def connected(self):
        return True


class TestFamily(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        m = BS.create(self.dir, "Madre", colors=[BM.new_color("#112233", "Azul")])
        BM.set_fonts(m, "Georgia", "Arial")
        BA.set_contact(m, "web", "madre.example")
        self.m = BS.save(self.dir, m)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_child_inherits_and_follows_parent(self):
        c = BS.create(self.dir, "Hija", parent=self.m["id"])
        self.assertEqual(BM.palette(c), ["#112233"])
        self.assertEqual(BM.fonts_for(c)["title"], "Georgia")
        self.assertEqual(BA.contact(c)["web"], "madre.example")
        self.assertEqual(BF.source(c)["name"], "Madre")
        self.assertEqual(BS.load_raw(self.dir, c["id"])["colors"], [])   # no se copia
        r = BM.ref(c)
        c["identity"]["tagline"] = "Hola"
        c = BS.save(self.dir, c)
        self.assertEqual(BS.load_raw(self.dir, c["id"])["colors"], [])   # guardar otra cosa no lo copia
        self.m["colors"].append(BM.new_color("#445566"))
        BS.save(self.dir, self.m)
        c = BS.load(self.dir, c["id"])
        self.assertEqual(BM.palette(c), ["#112233", "#445566"])
        self.assertIn("colors", BM.stale(r, c))   # sus documentos se ven desfasados

    def test_edit_detaches_and_uncheck_keeps_copy(self):
        c = BS.create(self.dir, "Hija", parent=self.m["id"])
        c["colors"].append(BM.new_color("#FF0000"))
        c = BS.save(self.dir, c)
        self.assertNotIn("colors", c["inherit"])
        self.assertEqual(BM.palette(BS.load_raw(self.dir, c["id"])), ["#112233", "#FF0000"])
        self.assertTrue(BF.set_inherit(c, "typography", False))
        c = BS.save(self.dir, c)
        self.assertEqual(BM.fonts_for(BS.load_raw(self.dir, c["id"]))["title"], "Georgia")
        self.assertTrue(BF.set_inherit(c, "colors", True))
        c = BS.save(self.dir, c)
        self.assertEqual(BM.palette(c), ["#112233"])   # vuelve a heredar; lo suyo se queda en el archivo
        self.assertEqual(BM.palette(BS.load_raw(self.dir, c["id"])), ["#112233", "#FF0000"])

    def test_three_levels_cycles_and_delete(self):
        c = BS.create(self.dir, "Hija", parent=self.m["id"])
        n = BS.create(self.dir, "Nieta", parent=c["id"])
        self.assertEqual(BM.palette(n), ["#112233"])
        loader = lambda i: BS.load_raw(self.dir, i)  # noqa: E731
        self.assertTrue(BF.would_cycle(self.m["id"], n["id"], loader))
        self.assertFalse(BF.would_cycle(n["id"], self.m["id"], loader))
        self.m["parent"] = n["id"]
        with self.assertRaises(ValueError):
            BS.save(self.dir, self.m)
        BS.delete(self.dir, self.m["id"])
        c = BS.load(self.dir, c["id"])
        self.assertEqual(c["parent"], "")
        self.assertEqual(BM.palette(BS.load_raw(self.dir, c["id"])), ["#112233"])   # se queda con la copia
        self.assertEqual(BM.palette(BS.load(self.dir, n["id"])), ["#112233"])
        rows = BS.list_brands(self.dir)
        self.assertEqual([d for d, _r in BF.tree(rows)], [0, 1])

    def test_default_inherit(self):
        b = BM.new_brand("X", colors=[BM.new_color("#000000")])
        self.assertNotIn("colors", BF.default_inherit(b))
        self.assertIn("typography", BF.default_inherit(b))


class TestPackage(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        b = BS.create(self.dir, "Café Sol", colors=[BM.new_color("#C0392B", "Rojo"), BM.new_color("#F2C14E", "Sol")])
        b["colors"][0]["cmyk"] = {"c": 0, "m": 80, "y": 80, "k": 10, "source": "manual"}
        b["colors"][0]["refs"] = [{"system": "Pantone", "code": "1795 C", "verified": False}]
        BM.set_fonts(b, "Georgia", "Arial")
        from PIL import Image
        logo = os.path.join(self.dir, "logo.png")
        Image.new("RGBA", (200, 100), (200, 0, 0, 255)).save(logo)
        import flow_assets as FA
        b["logos"].append(BM.new_logo(FA.asset_record(logo, "brand")))
        self.b = BS.save(self.dir, b)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_ase_roundtrip(self):
        data = PK.ase_bytes([("Rojo", "#C0392B"), ("Ñandú", "#00FF00")])
        self.assertEqual(PK.read_ase(data), [("Rojo", "#C0392B"), ("Ñandú", "#00FF00")])

    def test_build(self):
        app_entry = BA.create(self.dir, self.b, "social_square")
        app_entry["status"] = "approved"
        pkg = PK.build(self.dir, self.b)
        self.assertTrue(os.path.isfile(pkg["zip"]))
        with zipfile.ZipFile(pkg["zip"]) as z:
            names = set(z.namelist())
        for need in ("LEEME.txt", "Paleta/paleta.ase", "Paleta/paleta.css", "Paleta/paleta.png",
                     "Tipografia/tipografia.txt"):
            self.assertIn(need, names)
        self.assertTrue(any(n.startswith("Logotipos/") for n in names))
        self.assertTrue(any(n.startswith("Plantillas/") and n.endswith(".png") for n in names))
        self.assertFalse(any(n.lower().endswith((".ttf", ".otf")) for n in names))   # nunca fuentes
        with open(os.path.join(pkg["folder"], "Paleta", "paleta.txt"), encoding="utf-8") as f:
            txt = f.read()
        self.assertIn("SIN COMPROBAR", txt)
        self.assertIn("No hay manual", " ".join(pkg["notes"]))
        self.assertEqual(PK.packages(self.b)[0]["id"], pkg["id"])
        self.b = BS.save(self.dir, self.b)
        self.assertEqual(PK.packages(BS.load(self.dir, self.b["id"]))[0]["id"], pkg["id"])
        self.assertFalse(PK.outdated(self.b, pkg))   # guardar no es cambiar la marca
        self.b["colors"][0]["hex"] = "#010203"
        self.assertTrue(PK.outdated(self.b, pkg))
        with self.assertRaises(ValueError):
            PK.build(self.dir, self.b, contents=())

    def test_share_update_stop(self):
        drive = FakeDrive()
        pkg = PK.build(self.dir, self.b, contents=("palette", "fonts"))
        s = PK.share_package(drive, self.b, pkg, expires="2026-12-31")
        self.assertEqual(drive.perms[s["folder_id"]], "reader")
        self.assertIn("Descargar todo.zip", s["files"])
        self.assertIn("Paleta/paleta.ase", s["files"])
        self.assertEqual(PK.status(s, dt.date(2026, 12, 1)), "active")
        self.assertEqual(PK.status(s, dt.date(2027, 1, 1)), "expired")
        self.assertEqual(len(PK.due(self.b, dt.date(2027, 1, 1))), 1)
        self.assertIn(s["folder_id"], drive.perms)   # caducar no cierra nada solo
        pkg2 = PK.build(self.dir, self.b, contents=("palette",))
        fid = s["files"]["Paleta/paleta.ase"]
        PK.update_share(drive, self.b, s["id"], pkg2)
        self.assertEqual(s["files"]["Paleta/paleta.ase"], fid)   # mismo archivo, mismo enlace
        self.assertNotIn("Tipografia/tipografia.txt", s["files"])
        self.assertTrue(drive.trashed)
        with self.assertRaises(ValueError):
            PK.set_expiry(self.b, s["id"], "31/12/2026")
        self.assertEqual(PK.stop_share(drive, self.b, s["id"]), 1)
        self.assertEqual(PK.status(s), "stopped")
        with self.assertRaises(ValueError):
            PK.update_share(drive, self.b, s["id"], pkg2)
        self.assertTrue(PK.forget_share(self.b, s["id"]))


class TestView(unittest.TestCase):
    def setUp(self):
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QMessageBox
        import brand_studio.view as BV
        self.dir = tempfile.mkdtemp()
        m = BS.create(self.dir, "Madre", colors=[BM.new_color("#112233", "Azul")])
        BM.set_fonts(m, "Georgia", "Arial")
        self.m = BS.save(self.dir, m)
        self.c = BS.create(self.dir, "Hija", parent=self.m["id"])
        self._q, self._i = QMessageBox.question, QMessageBox.information
        QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
        QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
        self.v = BV.BrandStudioView(self.dir, None, QSettings(os.path.join(self.dir, "b.ini"), QSettings.IniFormat))
        self.v._fill_pick(self.c["id"])
        self.v._open_selected()

    def tearDown(self):
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.question, QMessageBox.information = self._q, self._i
        self.v.close()
        self.v.deleteLater()
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_inherit_checkboxes(self):
        v = self.v
        self.assertTrue(all(cb.isChecked() and cb.isEnabled() for cb in v.i_inh.values()))
        self.assertIn("Madre", v.i_from.text())
        self.assertFalse(v.inh_notes["colors"].isHidden())
        v.i_inh["colors"].setChecked(False)
        self.assertNotIn("colors", v.b["inherit"])
        self.assertEqual(BM.palette(BS.load_raw(self.dir, self.c["id"])), ["#112233"])
        self.assertTrue(v.inh_notes["colors"].isHidden())
        v.i_parent.setCurrentIndex(v.i_parent.findData(""))
        v._set_relation()
        self.assertEqual(v.b["inherit"], [])
        self.assertFalse(any(cb.isEnabled() for cb in v.i_inh.values()))

    def test_portal(self):
        v = self.v
        self.assertFalse(v.frame.is_locked("portal"))
        for k, cb in v.pt_contents.items():
            cb.setChecked(k in ("palette", "fonts"))
        pkg = v.build_package()
        self.assertEqual(v.pt_pkgs.count(), 1)
        self.assertTrue(os.path.isfile(pkg["zip"]))
        drive = FakeDrive()
        v._drive_obj = drive
        v._bg.run = lambda tag, fn: v._drive_done(tag, fn())      # sin hilo
        v.pt_expires.setText("2099-01-01")
        v.share_pkg()
        self.assertEqual(v.pt_shares.count(), 1)
        PK.shares(v.b)[0]["expires"] = "2000-01-01"
        self.assertTrue(any("caducó" in w for w in v.warnings()))
        v.pt_shares.setCurrentRow(0)
        v.copy_link()
        from PySide6.QtWidgets import QApplication
        self.assertTrue(QApplication.clipboard().text().startswith("https://drive.example/"))
        sid = v._cur_share()["id"]
        PK.stop_share(drive, v.b, sid)
        v._changed("x")
        v.save_now()
        self.assertEqual(PK.status(PK.share(BS.load(self.dir, self.c["id"]), sid)), "stopped")


if __name__ == "__main__":
    unittest.main()

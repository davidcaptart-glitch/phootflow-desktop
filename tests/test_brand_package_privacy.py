"""Paquete de marca y privacidad de LIBRARY: un recurso aprobado que LIBRARY no deja publicar no entra en el paquete.
Cuál y por qué se ve en PhootFlow (`withheld`); dentro del ZIP solo cuántos. Archivos sintéticos."""
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401

import flow_assets as FA  # noqa: E402
from brand_core import model as BM  # noqa: E402
from brand_core import package as PK  # noqa: E402
from brand_core import store as BS  # noqa: E402
from library import catalog as C  # noqa: E402


class PackagePrivacy(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.dir = tempfile.mkdtemp()
        b = BS.create(self.dir, "Café Sol", colors=[BM.new_color("#C0392B", "Rojo")])
        self.paths = []
        for n, rgb in (("equipo.jpg", (120, 80, 40)), ("local.jpg", (40, 90, 160))):   # dos fotos distintas: una
            p = os.path.join(self.dir, n)                                              # copia idéntica de «equipo»
            Image.new("RGB", (40, 30), rgb).save(p)                                    # tampoco saldría
            self.paths.append(p)
            r = BM.new_resource(FA.asset_record(p, "brand"), "photo")
            r["status"] = "approved"
            b["assets"].append(r)
        self.b = BS.save(self.dir, b)
        cat = C.Catalog.for_cfg(self.dir, with_adapters=False)
        for p in self.paths:
            cat.add_asset(p)
        luis = cat.create_entity("person", "Luis Pérez")["ref"]       # sin consentimiento para publicar
        cat.relate(cat.by_path(self.paths[0])["ref"], "depicts", luis)
        cat.close()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_no_entra_y_el_motivo_no_va_en_el_zip(self):
        pkg = PK.build(self.dir, self.b, contents=("assets",))
        with zipfile.ZipFile(pkg["zip"]) as z:
            names = z.namelist()
            readme = z.read("LEEME.txt").decode("utf-8")
            blob = b"".join(z.read(n) for n in names if n.endswith(".txt")).decode("utf-8")
        self.assertTrue(any(n.endswith("local.jpg") for n in names))
        self.assertFalse(any(n.endswith("equipo.jpg") for n in names))
        self.assertIn("1 recurso no se incluye por privacidad", readme)
        self.assertNotIn("Luis", blob)                                   # ni quién sale ni el motivo
        self.assertNotIn("equipo", blob)
        self.assertEqual([w["name"] for w in pkg["withheld"]], ["equipo.jpg"])
        self.assertIn("Luis Pérez", pkg["withheld"][0]["why"])           # el detalle, en PhootFlow

    def test_una_copia_identica_tampoco_entra(self):
        shutil.copyfile(self.paths[0], self.paths[1])                    # «local» = la misma foto que «equipo»
        pkg = PK.build(self.dir, self.b, contents=("assets",))
        with zipfile.ZipFile(pkg["zip"]) as z:
            self.assertFalse(any(n.endswith(".jpg") for n in z.namelist()))
        self.assertEqual(sorted(w["name"] for w in pkg["withheld"]), ["equipo.jpg", "local.jpg"])

    def test_se_ve_en_el_portal(self):
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication, QMessageBox
        QApplication.instance() or QApplication([])
        import brand_studio.view as BV
        info = QMessageBox.information
        QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
        try:
            v = BV.BrandStudioView(self.dir, None, QSettings(os.path.join(self.dir, "b.ini"), QSettings.IniFormat))
            v._fill_pick(self.b["id"])
            v._open_selected()
            for k, cb in v.pt_contents.items():
                cb.setChecked(k == "assets")
            v.build_package()
            v.pt_pkgs.setCurrentRow(0)
            v._pkg_info()
            txt = v.pt_pkg_info.text()
            self.assertIn("No van en el paquete", txt)
            self.assertIn("equipo.jpg", txt)
            self.assertIn("Luis Pérez", txt)
            v.deleteLater()
        finally:
            QMessageBox.information = info

    def test_sin_libreria_sale_como_siempre(self):
        os.remove(C.default_path(self.dir))
        pkg = PK.build(self.dir, self.b, contents=("assets",))
        with zipfile.ZipFile(pkg["zip"]) as z:
            self.assertEqual(sum(n.endswith(".jpg") for n in z.namelist()), 2)
        self.assertEqual(pkg["withheld"], [])


if __name__ == "__main__":
    unittest.main()

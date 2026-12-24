"""SIGNAGE STUDIO · las seis pantallas de la lámina SignageProduccion (D-340), con el rótulo inventado de `tests/signage_norte.py`.
Sin red, sin diálogos y sin los ajustes del equipo. Lo que necesita OpenGL se comprueba con ventana (`QT_QPA_PLATFORM=windows`)."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from signage import model as SM  # noqa: E402
from signage import sheet as SH  # noqa: E402
from signage import stage3d as S3  # noqa: E402
from signage import store as SS  # noqa: E402
from signage import vehicle3d as V3  # noqa: E402
from signage.view import SignageView  # noqa: E402
from tests import signage_norte as N  # noqa: E402

GL = app.platformName() != "offscreen"


def differ(a: QImage, b: QImage) -> float:
    """Cuánto cambian dos imágenes (media por canal, 0…255)."""
    import numpy as np
    import export_formats as EF
    x, y = (EF.qimage_to_array(i.convertToFormat(QImage.Format_RGB888))[..., :3].astype(float) for i in (a, b))
    return float(np.abs(x - y).mean())


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = tempfile.mkdtemp()
        cls.pid = N.project(cls.src)["id"]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.src, ignore_errors=True)

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")
        shutil.copytree(self.src, self.cfg)
        self.v = SignageView(self.cfg, ask=False, settings=QSettings(os.path.join(self.dir, "s.ini"), QSettings.IniFormat))
        self.v.resize(1291, 700)
        self.v.show()
        self.v.open_project(self.pid)
        app.processEvents()

    def tearDown(self):
        self.v.shutdown()
        self.v.hide()
        self.v.deleteLater()
        app.processEvents()
        shutil.rmtree(self.dir, ignore_errors=True)

    @property
    def doc(self):
        return self.v.doc

    def go(self, key):
        self.v.show_section(key)
        app.processEvents()
        return self.v.frame.pages.currentWidget()


class Plato(unittest.TestCase):
    """El plató, sin ventana: fondo, cámaras, marcas y acabado."""

    @classmethod
    def setUpClass(cls):
        cls.cfg = tempfile.mkdtemp()
        cls.doc = N.project(cls.cfg, two=False)
        cls.car = V3.open_car(cls.cfg, cls.doc["id"], cls.doc["active_variant"])
        S3.dress(cls.car)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.cfg, ignore_errors=True)

    def test_fondo_y_camaras(self):
        n = len(self.car.scene["nodes"])
        S3.dress(self.car)
        self.assertEqual(len(self.car.scene["nodes"]), n)                       # una vez
        lo, hi = S3.box(self.car)
        self.assertAlmostEqual(float(hi[2] - lo[2]), 5000, delta=5)             # el fondo no cuenta
        for key, *_ in S3.VIEWS:
            c = S3.camera(self.car, key)
            self.assertGreater(c.eye()[1], 0)

    def test_esconder(self):
        a, b = S3.hidden(self.car, ["left"]), S3.hidden(self.car, [], extras=False)
        self.assertEqual(len(a), 1)
        self.assertEqual(len(b), 10)                                            # 2 retrovisores y 4 ruedas con su llanta
        self.assertFalse(a & b)

    def test_marcas_sin_tocar_el_rotulo(self):
        before = dict(self.car.scene["textures"])
        sc = S3.shown(self.car, joints=True, zones=True)
        self.assertEqual(self.car.scene["textures"], before)
        self.assertIsNot(sc, self.car.scene)
        self.assertGreater(len(sc["textures"]), len(before))
        self.assertIs(S3.shown(self.car), self.car.scene)

    def test_acabado(self):
        from render3d import link as L
        doc = SS.STORE.load(self.cfg, self.doc["id"])
        SM.set_variant(doc, doc["active_variant"], finish="matte")
        SS.STORE.save(self.cfg, doc)
        got = self.car.refresh()
        self.assertEqual((got["faces"], got["vehicle"], got["finish"]), ([], False, True))
        paint = next(m for m in self.car.scene["materials"].values() if m["name"] == "Pintura")
        self.assertEqual((paint["roughness"], paint["clearcoat"]), L.FINISH["matte"])
        SM.set_variant(doc, doc["active_variant"], finish="nada")
        self.assertEqual(SM.active_variant(doc)["finish"], "gloss")


class Vista3D(Base):
    def test_la_pagina(self):
        p = self.go("look3d")
        self.assertEqual([p.pick.itemText(i) for i in range(p.pick.count())], ["Propuesta A", "Propuesta B"])
        self.assertEqual(set(p.eyes), {"left", "right", "rear", "front", "top"})
        self.assertIn("5,00 × 1,95 × 1,95 m", p.foot.text())
        self.assertEqual(self.v.frame._locked, {"real_photo"})
        p.set_finish("satin")
        self.assertEqual(SM.active_variant(self.doc)["finish"], "satin")
        self.v.undo()
        self.assertEqual(SM.active_variant(self.doc)["finish"], "gloss")
        self.v.activate_variant(self.doc["variants"][1]["id"])
        self.assertEqual(p.pick.currentText(), "Propuesta B")
        self.v.set_status("approved")                                           # bloqueada: el acabado también
        p.set_finish("matte")
        self.assertEqual(SM.active_variant(self.doc)["finish"], "gloss")
        self.assertFalse(p.fins["matte"].isEnabled())

    def test_que_falta(self):
        self.v.new_project("Vacío")
        p = self.go("look3d")
        self.assertIn("no tiene vehículo", p.lack_text.text())
        self.assertFalse(p.body.isVisibleTo(p))
        p.lack_go.click()
        self.assertEqual(self.v.frame.current(), "vehicle")

    @unittest.skipUnless(GL, "necesita OpenGL: QT_QPA_PLATFORM=windows")
    def test_en_3d(self):
        p = self.go("look3d")
        app.processEvents()
        self.assertTrue(p.view.r.ok)
        one = p.view.grab_image(1)
        p.c_zones.setChecked(True)
        two = p.view.grab_image(1)
        self.assertGreater(differ(one, two), 0.5)
        p.c_zones.setChecked(False)
        p.toggle("left", False)
        self.assertGreater(differ(one, p.view.grab_image(1)), 1)
        p.toggle("left", True)
        self.assertLess(differ(one, p.view.grab_image(1)), 0.2)
        p.look("rear")
        self.assertTrue(p.shots["rear"].isChecked())
        p._minis()
        self.assertFalse(p.shots["left"].pix.isNull())
        # cambiar la lámina se ve aquí al volver
        d = SH.load_face(self.cfg, self.pid, self.doc["active_variant"], "rear")
        d["bg"] = "#C02020"
        d["elements"] = [e for e in d["elements"] if e.get("name") != "Logotipo"]
        SH.save_face(self.cfg, self.pid, self.doc["active_variant"], d)
        was = p.view.grab_image(1)
        self.go("design")
        self.go("look3d")
        self.assertGreater(differ(was, p.view.grab_image(1)), 0.5)
        path = p.save_image(os.path.join(self.dir, "foto"), size=(480, 300), samples=4)
        self.assertTrue(path.endswith("foto.jpg") and os.path.getsize(path) > 3000)
        self.assertEqual({s["key"]: s["state"] for s in SM.pipeline(self.doc)}["preview"], "done")


if __name__ == "__main__":
    unittest.main()

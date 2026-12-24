"""Guardar en una carpeta y sacar a otros programas, desde la ventana de FORMS (D-287, D-288)."""
import os
import shutil
import tempfile
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

import forms_files as FF
from forms import assembly as A
from forms import doc as D
from forms import engine as E
from forms import out as O
from forms import package as PK
from forms import store as ST
from tests import forms_parts as P
from tests.test_forms_combine import box
from tests.test_forms_view import wait

APP = QApplication.instance() or QApplication([])


def picture() -> QImage:
    im = QImage(64, 64, QImage.Format_RGB32)
    im.fill(QColor("#3366AA"))
    return im


@unittest.skipUnless(P.HAS, P.WHY)
class Archivos(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def setUp(self):
        import forms_view as FV
        self.t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.t, True)
        self.w = self.window(FV)

    def window(self, FV):
        cfg = os.path.join(self.t, f"cfg{len(os.listdir(self.t))}")
        os.makedirs(cfg)
        w = FV.FormsView(cfg, self.e)
        w.said = []
        w._info = w._warn = w.said.append
        self.addCleanup(w.shutdown)
        w.resize(1200, 760)
        w.show()
        wait(60)
        return w

    def idle(self, v=None):
        self.assertTrue(wait(until=lambda: not (v or self.w).busy))
        wait(20)

    def put(self, w=None):
        w = w or self.w
        w.change("Caja", lambda p: box(p, 0, 0, 60, 40, 20), True)
        self.idle(w)

    def test_thumbnail_is_not_lost(self):
        """Con el 3D tapado también sale; si el equipo no puede pintarla, se queda la que tenía el archivo."""
        w = self.w
        self.put()
        p = os.path.join(self.t, "Tapa.pfpart")
        w._save_path = lambda *a: p
        with mock.patch.object(w.v, "grab_image", lambda *a, **k: picture()):
            w.v.setVisible(False)
            w.save_as()
            self.idle()
        first = PK.read(p)["png"]
        self.assertTrue(first)
        with mock.patch.object(w.v, "grab_image", lambda *a, **k: QImage()):
            w.change("Alto", lambda d: d["features"][-1].update(distance=30))
            self.idle()
            w.save_now(True)
            self.idle()
            got = PK.read(p)
            self.assertEqual((D.first(got["doc"])["features"][-1]["distance"], got["png"]), (30, first))
            self.assertIsNone(w._last_png(p, "otra"))          # la de otro documento no vale

    def test_save_change_and_open_elsewhere(self):
        w = self.w
        if not w.v.r.ok:                                       # sin tarjeta gráfica (offscreen) el visor no pinta
            w.v.grab_image = lambda *a, **k: picture()
        self.assertEqual(w.save_as(), "")                      # vacía: no pregunta nada
        self.put()
        self.assertIn("Solo en PhootFlow", w.ui.name.toolTip())
        w._save_path = lambda title, name, flt: os.path.join(self.t, "Mi soporte")          # sin extensión: se pone la suya
        p = w.save_as()
        self.idle()
        self.assertEqual((os.path.basename(p), w.said), ("Mi soporte.pfpart", []))
        got = PK.read(p)
        self.assertTrue(got["step"].startswith(b"ISO-10303-21"))
        self.assertTrue(got["png"])
        self.assertIn("está al día", w.ui.name.toolTip())
        w.change("Alto", lambda d: d["features"][-1].update(distance=30))
        self.idle()
        self.assertIn("le faltan los últimos cambios", w.ui.name.toolTip())
        w.save_now(True)                                       # Ctrl+S: también el de fuera
        self.idle()
        self.assertIn("está al día", w.ui.name.toolTip())
        self.assertEqual(D.first(PK.read(p)["doc"])["features"][-1]["distance"], 30)
        d = PK.read(p)["doc"]                                  # alguien lo cambia en la carpeta compartida: no se pisa sin preguntar
        D.first(d)["features"][-1]["distance"] = 5
        PK.write(p, d, self.t)
        for says in (False, True):
            w._ask = lambda t: (w.said.append(t), says)[1]
            w.save_now(True)
            self.idle()
            self.assertIn("ha cambiado fuera", w.said.pop())
            self.assertEqual(D.first(PK.read(p)["doc"])["features"][-1]["distance"], 30 if says else 5)
        # otro equipo
        import forms_view as FV
        o = self.window(FV)
        self.assertTrue(o.open_path(p))
        self.idle(o)
        self.assertAlmostEqual(o.s.shown["body"]["volume"], 60 * 40 * 30, places=4)
        self.assertEqual(o.said, [])
        inside = os.path.join(w.cfg, "forms", "proyectos", "x.pfpart")
        w._save_path = lambda *a: inside
        self.assertEqual(w.save_as(), "")
        self.assertIn("elige otra tuya", w.said[-1])

    def test_formats_dialog_and_free(self):
        w = self.w
        w.export_dialog()
        self.assertEqual(w.said, [])                           # sin volumen, solo lo dice abajo
        self.put()
        d = FF.FormatDialog(w, "Soporte", True)
        self.assertEqual((list(d.rows), d.ext()), ([".step", ".igs", ".stl", ".3mf", ".obj", ".glb", ".dxf"], ".step"))
        self.assertEqual(set(d.rows) - {".dxf"}, {x[1] for x in O.ABOUT})
        d.deleteLater()
        for ext in (".igs", ".glb"):
            w._format = lambda ext=ext: ext
            w._save_path = lambda t, name, flt: os.path.join(self.t, os.path.basename(name))
            w.export_dialog()
            self.idle()
            self.assertIn("vuelto a leer", w.said[-1])
            self.assertIn("No viajan los pasos" if ext == ".igs" else "Se pierden los pasos", w.said[-1])
            self.assertTrue(os.path.isfile(os.path.join(self.t, w.s.doc["name"] + ext)))
        import free_export as FE
        import free_export_ui as FEU
        with mock.patch.object(FE, "blocked", lambda *a, **k: "No en la gratuita"), mock.patch.object(FEU, "_show", lambda *a: 0):
            w._format = lambda: self.fail("no debería preguntar")
            w.export_dialog()
            p = os.path.join(self.t, "gratis.pfpart")
            w._save_path = lambda *a: p
            w.save_as()                                        # lo propio se guarda igual, sin el sólido para otros
            self.idle()
        got = PK.read(p)
        self.assertEqual((got["step"], got["doc"]["name"]), (None, w.s.doc["name"]))

    def test_assembly(self):
        w = self.w
        self.put()
        w.new_assembly_with()
        self.assertTrue(wait(until=lambda: w.asm and not w.asm.busy and w.asm.doc["copies"]))
        a = w.asm
        a._info = a._warn = w.said.append
        p = os.path.join(self.t, "Montaje.pfasm")
        a._save_path = lambda *x: p
        a.save_as()
        self.idle(a)
        self.assertEqual(w.said, [])
        self.assertTrue(A.is_assembly(p))
        self.assertEqual(PK.read(p)["manifest"]["step"]["recipe"], PK.recipe_sig(a.doc))
        self.assertIn("está al día", a.ui.name.toolTip())
        a._format = lambda: ".step"
        a._save_path = lambda *x: os.path.join(self.t, "m.step")
        a.export_dialog()
        self.idle(a)
        self.assertIn("vuelto a leer", w.said[-1])
        import forms_view as FV
        o = self.window(FV)
        self.assertTrue(o.open_path(p))
        self.assertTrue(wait(until=lambda: o.asm and not o.asm.busy))
        self.assertIn("ya la tienes en FORMS", o.said[-1])
        self.assertEqual(len(ST.listing(o.cfg)), 1)
        with open(os.path.join(self.t, "malo.pfasm"), "wb") as f:
            f.write(b"\0" * 400)
        self.assertFalse(o.open_path(os.path.join(self.t, "malo.pfasm")))
        self.assertIn("No se puede abrir «malo.pfasm»", o.said[-1])


if __name__ == "__main__":
    unittest.main()

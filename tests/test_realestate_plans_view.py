"""REAL ESTATE · página «Planos» (lámina RealEstateEntrega, D-339): poner el plano a escala con una medida,
comprobarla con otra, marcar las estancias arrastrando y ajustar sus esquinas; PDF y SVG; la suma frente al documento.
Planos sintéticos; la ventana real a 1366 px."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401

from PySide6.QtCore import QSettings  # noqa: E402

import realestate.model as RM  # noqa: E402
import realestate.plans as PL  # noqa: E402
import realestate.store as RS  # noqa: E402
from tests.test_realestate_plans import plan_png  # noqa: E402

DXF_FURN = """0\nSECTION\n2\nHEADER\n9\n$INSUNITS\n70\n4\n0\nENDSEC\n0\nSECTION\n2\nENTITIES
0\nLINE\n8\nMUROS\n10\n0\n20\n0\n11\n5000\n21\n0
0\nLINE\n8\nMUROS\n10\n5000\n20\n0\n11\n5000\n21\n4000
0\nCIRCLE\n8\nMOBILIARIO\n10\n2500\n20\n2000\n40\n600
0\nENDSEC\n0\nEOF\n"""


class Engine(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.res = os.path.join(self.dir, "res")
        os.makedirs(self.res)
        self.png = os.path.join(self.dir, "planta.png")
        plan_png(self.png)
        self.doc = RM.new_property("Piso calle Olmo")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_scale_check_and_who(self):
        p = PL.import_plan(self.doc, self.png, self.res)
        PL.calibrate(p, [50, 50], [450, 50], 8, who="David")       # 50 px por metro
        self.assertEqual(p["scale"]["who"], "David")
        self.assertIsNotNone(p["scale"]["when"])
        st = PL.check_measure(p, [50, 50], [50, 238], "3,74")      # 188 px = 3,76 m en el plano
        self.assertAlmostEqual(st["plan_m"], 3.76)
        self.assertTrue(st["ok"], "2 cm: cuadra")
        st = PL.check_measure(p, [50, 50], [50, 238], "3,2")
        self.assertFalse(st["ok"], "56 cm: no cuadra")
        doc2 = RM.normalize(self.doc)                               # se guarda y se relee igual
        self.assertEqual(PL.plan(doc2, p["id"])["check"]["m"], 3.2)

    def test_rect_rooms_corners_and_sums(self):
        p = PL.import_plan(self.doc, self.png, self.res)
        PL.calibrate(p, [50, 50], [450, 50], 8)
        r = PL.add_rect_room(p, [450, 350], [50, 50], "Salón comedor", "salon")
        self.assertEqual((r["rect"], r["area_m2"], r["area_source"]), (True, 48.0, PL.SCALE_SRC))
        self.assertEqual(PL.dims_m(p, r), (8.0, 6.0))
        PL.move_corner(p, r["id"], 2, [350, 300])                  # la esquina de abajo a la derecha
        self.assertEqual(r["poly"], [[50, 50], [350, 50], [350, 300], [50, 300]], "sigue siendo un rectángulo")
        self.assertEqual(r["area_m2"], 30.0, "la superficie sigue a las esquinas")
        t = PL.add_rect_room(p, [450, 50], [850, 150], "Terraza", "terraza")
        tot = PL.totals(self.doc)
        self.assertEqual((tot["inside_m2"], tot["outside_m2"]), (30.0, 16.0), "la terraza, aparte")
        PL.set_area(p, r["id"], 29.5, "medida con láser")           # la suya manda y no se pisa al mover
        PL.move_corner(p, r["id"], 2, [360, 300])
        self.assertEqual(r["area_m2"], 29.5)
        PL.calibrate(p, [50, 50], [450, 50], 4)                     # otra escala: lo del plano se rehace
        self.assertEqual(t["area_m2"], 4.0)
        self.assertEqual(r["area_m2"], 29.5)

    def test_sum_against_the_document(self):
        p = PL.import_plan(self.doc, self.png, self.res)
        PL.calibrate(p, [50, 50], [450, 50], 8)
        PL.add_rect_room(p, [50, 50], [450, 350], "Salón", "salon")
        self.assertIsNone(PL.compare_document(self.doc), "sin superficie del documento no se compara")
        RM.set_fact(self.doc, "usable_m2", 47.9, "Nota simple")
        self.assertIsNone(PL.compare_document(self.doc), "0,2 %: cuadra")
        RM.set_fact(self.doc, "usable_m2", 46, "Nota simple")
        c = PL.compare_document(self.doc)
        self.assertEqual((c["sum"], c["value"], c["source"]), (48.0, 46, "Nota simple"))
        self.assertEqual(self.doc["facts"]["usable_m2"], 46, "la suma nunca pisa el dato del documento")

    def test_pdf_and_svg_plans(self):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QPageSize, QPainter, QPdfWriter
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication(sys.argv)          # la de ventanas: las pruebas de abajo la usan
        pdf = os.path.join(self.dir, "plano_olmo.pdf")
        w = QPdfWriter(pdf)
        w.setPageSize(QPageSize(QPageSize.A4))
        pa = QPainter(w)
        pa.fillRect(QRectF(500, 500, 6000, 4000), QColor("#202020"))
        pa.end()
        try:
            p = PL.import_plan(self.doc, pdf, self.res)
        except ValueError as e:
            self.skipTest(f"sin el lector de PDF de Windows: {e}")
        self.assertTrue(os.path.isfile(p["image"]) and p["image"].startswith(self.res))
        a = PL.render(self.doc, p)
        self.assertGreater((a.mean(axis=2) < 80).mean(), 0.05, "la página se ve")
        self.assertGreater((a.mean(axis=2) > 240).mean(), 0.3, "lo transparente, sobre blanco")
        svg = os.path.join(self.dir, "plano.svg")
        with open(svg, "w", encoding="utf-8") as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"><rect x="20" y="20" width="360" '
                    'height="260" fill="none" stroke="#000" stroke-width="6"/>'
                    '<script>alert(1)</script></svg>')
        q = PL.import_plan(self.doc, svg, self.res)
        b = PL.render(self.doc, q)
        self.assertGreater(b.shape[1], 1000)
        self.assertLess(b.mean(), 254, "las paredes se ven")
        bad = os.path.join(self.dir, "roto.pdf")
        with open(bad, "wb") as f:
            f.write(b"%PDF-1.4 no es un pdf")
        n = len(self.doc["items"])
        with self.assertRaises(ValueError):
            PL.import_plan(self.doc, bad, self.res)
        self.assertEqual(len(self.doc["items"]), n, "un PDF que no se lee no deja nada apuntado")

    def test_furniture_only_in_dxf(self):
        p = PL.import_plan(self.doc, self.png, self.res)
        with self.assertRaises(ValueError):
            PL.set_show(self.doc, p, "furniture", False)
        dxf = os.path.join(self.dir, "plano.dxf")
        with open(dxf, "w") as f:
            f.write(DXF_FURN)
        q = PL.import_plan(self.doc, dxf, self.res)
        import cv2
        import numpy as np
        before = cv2.imdecode(np.fromfile(q["image"], np.uint8), cv2.IMREAD_GRAYSCALE)
        PL.set_show(self.doc, q, "furniture", False)
        after = cv2.imdecode(np.fromfile(q["image"], np.uint8), cv2.IMREAD_GRAYSCALE)
        self.assertGreater((before < 128).sum(), (after < 128).sum(), "el círculo de MOBILIARIO se quita")
        self.assertTrue(os.path.isfile(dxf), "el DXF de partida no se toca")
        PL.set_show(self.doc, q, "names", False)
        self.assertFalse(q["show"]["names"])


class Window(unittest.TestCase):
    """La página en la ventana real, a 1366 × 768."""

    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def test_scale_check_rooms_and_save(self):
        from realestate.view import RealEstateView
        cfg = tempfile.mkdtemp()
        png = os.path.join(cfg, "planta.png")
        plan_png(png)
        v = RealEstateView(cfg, None)
        v.qs = QSettings(os.path.join(cfg, "t.ini"), QSettings.IniFormat)
        msgs = []
        v._info = msgs.append
        doc = RM.new_property("Piso calle Olmo")
        RM.set_fact(doc, "usable_m2", 40, "Nota simple")
        RS.STORE.save(cfg, doc)
        v._set_doc(doc)
        v.resize(1366, 768)
        v.show()
        v.show_section("plans")
        pg = v.extra["plans"]
        self.assertEqual(pg.b_main.text(), "Abrir el plano…")
        self.assertFalse(pg.b_undo.isEnabled(), "aún no hay nada que deshacer")
        pg.open_file(png)
        self.assertEqual(pg.page.h1.text(), "Poner el plano a escala")
        pg._primary()
        self.assertIn("escala", msgs[-1], "sin escala no se pasa a las estancias")
        pg.canvas.lineDrawn.emit([50.0, 50.0], [450.0, 50.0])      # una pared de 8 m
        pg.meters.setText("8")
        pg._set_scale()
        p = pg.plan()
        self.assertAlmostEqual(p["scale"]["px_per_m"], 50.0)
        pg.canvas.lineDrawn.emit([50.0, 50.0], [50.0, 238.0])      # la segunda medida
        self.assertEqual(pg.ck_plan.text(), "3,76 m")
        pg.ck_real.setText("3,74")
        pg._set_check()
        self.assertIn("Cuadra: 2 cm", pg.ck_state.text())
        self.assertEqual(pg.src_file.text(), "planta.png")
        pg._primary()
        self.assertEqual(pg.page.h1.text(), "Estancias")
        self.assertEqual(pg.b_main.text(), "Guardar el plano…")
        pg._ask_room = lambda cur: ("Salón comedor", "salon")
        pg.canvas.roomDrawn.emit([50.0, 50.0], [450.0, 350.0])
        self.assertEqual(pg.rooms.count(), 1)
        self.assertIn("8,00 × 6,00", pg.rooms.item(0).text())
        self.assertIn("48 m²", pg.rooms.item(0).text().replace(",0", ""))
        self.assertTrue(pg.compare.isVisibleTo(pg.page), "48 frente a los 40 de la nota simple")
        self.assertIn("«Nota simple» dice 40", pg.compare_lbl.text())
        pg._ack()
        self.assertFalse(pg.compare.isVisibleTo(pg.page), "«Entendido» lo quita")
        rid = pg.plan()["rooms"][0]["id"]
        pg.canvas.cornerMoved.emit(rid, 2, [350.0, 300.0])
        self.assertEqual(pg.plan()["rooms"][0]["area_m2"], 30.0)
        v.undo()
        self.assertEqual(PL.plan(v.doc, pg.plan()["id"])["rooms"][0]["area_m2"], 48.0, "Deshacer vuelve la esquina")
        # con el ratón: elegirla en la lista, «Nombre y medida…» y «Quitar»
        from unittest import mock

        from PySide6.QtWidgets import QInputDialog
        pg.canvas.sel = ""
        pg.b_edit.setEnabled(False)
        pg.b_del.setEnabled(False)
        pg.rooms.itemClicked.emit(pg.rooms.item(0))
        self.assertTrue(pg.b_edit.isEnabled() and pg.b_del.isEnabled())
        with mock.patch.object(pg, "_ask_room", lambda _n: ("Comedor", pg.plan()["rooms"][0]["room"])), \
                mock.patch.object(QInputDialog, "getText", lambda *_a, **_k: ("31,5", True)):
            pg.b_edit.click()
        self.assertEqual((pg.plan()["rooms"][0]["name"], pg.plan()["rooms"][0]["area_m2"]), ("Comedor", 31.5), msgs)
        pg.b_del.click()
        self.assertEqual(pg.plan()["rooms"], [])
        self.assertTrue(pg.b_undo.isEnabled())
        v.undo()
        v.undo()
        self.assertEqual(pg.plan()["rooms"][0]["area_m2"], 48.0)
        self.assertFalse(pg.chips["furniture"].isEnabled(), "en una imagen los muebles no se quitan")
        pg.chips["colors"].setChecked(False)
        self.assertFalse(pg.plan()["show"]["colors"])
        pg.save_plan()
        self.assertTrue(any(x["process"].get("op") == "plan" for x in RM.items(v.doc, "plan")))
        self.assertIn("no se ha tocado", msgs[-1])
        self.assertLessEqual(v.minimumSizeHint().width(), 1366 - 72, "cabe a 1366 px con el carril")
        v.shutdown()
        v.close()
        v.deleteLater()
        self.app.processEvents()
        shutil.rmtree(cfg, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()

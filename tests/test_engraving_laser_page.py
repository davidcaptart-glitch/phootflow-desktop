"""ENGRAVING STUDIO, páginas «Vista previa» y «Láser» (lámina EngravingLaser, pantallas 1 a 4, D-341). Todo inventado y sin
ninguna máquina: aquí solo se escriben archivos en una carpeta temporal."""
import os
import re
import time
import unittest
from unittest import mock

from tests.test_engraving_gcode import BLUE, GREEN, LASER, RED, Case, app, fill, line, rect

import numpy as np
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel, QMessageBox, QPushButton

from engraving import gcode as GC
from engraving import machine as MC
from engraving import materials as MT
from engraving import model as EM
from engraving import operations as OP
from engraving import preview as PV
from engraving import store as ES
from engraving import toolpath as TP

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestMotor(Case):
    def near(self, plan):
        return [i for i in plan.issues if i["code"] == "near_cut"]

    def test_muy_cerca_del_corte(self):
        W, H = self.size
        cut = rect(2, 2, W - 4, H - 4, line(GREEN))
        p = self.plan(self.design([rect(5, 20, 10, 10, fill(RED)), cut]))
        i, = self.near(p)
        self.assertEqual((i["level"], i["text"].split(": ")[1]), ("warn", "muy cerca del corte, a 3 mm"))
        self.assertAlmostEqual(i["at"][0], 5, 0)                                    # dice dónde, en mm de la pieza
        self.assertTrue(19 <= i["at"][1] <= 31)
        self.assertTrue(p.ok)                                                       # avisa, no impide
        self.assertEqual(self.near(self.plan(self.design([rect(12, 14, 10, 10, fill(RED)), cut]))), [])
        i, = self.near(self.plan(self.design([rect(1, 20, 10, 10, fill(RED)), cut])))
        self.assertIn("a menos de 1 mm", i["text"])
        self.assertEqual(self.near(self.plan(self.design([rect(1, 20, 10, 10, fill(RED))]))), [])  # sin corte, nada

    def test_aviso_de_un_material_apto(self):
        self.doc["material"] = OP.snapshot(MT.new_material("Tabla", "contrachapado"))
        p = self.plan(self.design([rect(12, 14, 10, 10, fill(RED))]))
        self.assertIn("cola", next(i for i in p.issues if i["code"] == "material")["detail"])
        self.assertTrue(p.ok)

    def test_lo_que_se_ve_es_lo_que_se_quema(self):
        p = self.plan(self.design([rect(20, 10, 30, 20, fill(RED)), rect(70, 10, 20, 20, line(BLUE))]))
        for k in (3, 8, 20):                                                        # a cualquier tamaño, la misma superficie
            b = PV.burn(p, k)
            self.assertAlmostEqual(b[:, :round(60 * k)].sum() / k ** 2, 600, delta=25)
            self.assertGreater(b[round(20 * k), round(35 * k)], .8)
            self.assertEqual(b[round(20 * k), round(80 * k)], 0)                    # el recuadro es solo una línea
        z = PV.burn(p, 10, (18, 8, 12, 7))
        self.assertEqual(z.shape, (70, 120))
        self.assertEqual((z[5, 5], z[50, 60] > .8), (0, True))
        for m in (None, {"type": "pizarra"}, {"type": "contrachapado"}):
            im = PV.paint(z, m, 10)
            self.assertEqual((im.shape, im.dtype), ((70, 120, 3), np.uint8))
        self.assertTrue(all(len(t["look"]) == 3
                            for t in MT.types() if t["laser"] in ("ok", "caution") and t["id"] != "otro"))

    def test_recorrido_en_el_tiempo(self):
        p = self.plan(self.full())
        t = PV.Track(p)
        self.assertAlmostEqual(t.total, p.seconds, 3)
        for s in (0, t.total * .1, t.total * .5, t.total * .9, t.total):            # igual que el motor
            a = TP.at(p, s)
            x, y = t.head(s)
            self.assertAlmostEqual(x + p.place[0], a["x"], 2)
            self.assertAlmostEqual(p.place[1] + p.size[1] - y, a["y"], 2)
        c = {"done": (255, 0, 0), "todo": (9, 9, 9), "off": (0, 0, 255)}
        red = [int((t.draw(600, 200, s, c)[..., 0] > 100).sum()) for s in (0, t.total / 2, t.total)]
        self.assertEqual(red[0], 0)
        self.assertTrue(red[0] < red[1] < red[2])
        self.assertGreater(max(t.every.values()), 1)


class TestPaginas(Case):
    def setUp(self):
        super().setUp()
        from engraving import view as EV
        self.v = EV.EngravingView(self.cfg)
        self.v.qs = QSettings(os.path.join(self.dir, "q.ini"), QSettings.IniFormat)
        self.b, self.p, self.la = self.v.bench, self.v.preview_page, self.v.laser_page
        self.b.sync = self.la.sync = True
        self.asked = []
        for n, val in (("question", QMessageBox.Yes), ("warning", None)):
            m = mock.patch.object(QMessageBox, n, side_effect=lambda *a, v=val, **k: self.asked.append(a[2]) or v)
            m.start()
            self.addCleanup(m.stop)

    def tearDown(self):
        self.v.shutdown()
        self.v.close()
        self.v.deleteLater()
        super().tearDown()

    def open(self, machine=True):
        if machine:
            self.doc["machine"] = MC.Library(self.cfg).save(dict(LASER))
        ES.save(self.cfg, self.doc)
        self.v.open_project(self.doc["id"])
        self.doc = self.v.doc

    def cards(self, kind=None):
        out = [self.la.cards.itemAt(i).widget() for i in range(self.la.cards.count())]
        return [w for w in out if kind is None or w.kind == kind]

    def titles(self, kind=None):
        return [w.t.text() for w in self.cards(kind)]

    def test_vista_previa(self):
        self.full()
        self.open()
        self.v.show_section("preview")
        self.assertEqual(self.p.ops.count(), 4 * 5)
        self.assertRegex(self.p.total.text(), "^Un[ao]s ")
        self.assertIn("no medido", self.p.total.text())
        self.assertIn("las has puesto tú", self.p.source.t.text())
        self.p.resize(1100, 620)
        before = self.p.zoom.pixmap().toImage()
        self.p._pick(50, 10)
        self.assertNotEqual(self.p.zoom.pixmap().toImage(), before)
        self.p.chips["design"].click()
        self.assertFalse(self.p.stage.grab().isNull())
        self.p.chips["path"].click()
        self.assertEqual(self.p.h1.text(), "Recorrido")
        self.assertIn("FOTOS", self.p.c_part.title.text())
        self.p.bar.moved.emit(self.b.track.total)
        self.assertIn("TRAZO", self.p.c_part.title.text())                          # el corte, lo último
        self.assertEqual(len(self.p.bar.marks), 3)
        self.p.top_chips["result"].click()
        self.assertEqual(self.p.h1.text(), "Vista previa")

    def test_se_ve_pasar(self):
        self.full()
        self.open()
        self.v.show()
        self.v.show_section("preview")
        self.p.show_mode("path")
        self.p.toggle()
        t = time.time()
        while self.p.now == 0 and time.time() - t < 5:
            app.processEvents()
        self.assertGreater(self.p.now, 0)
        self.p.show_mode("result")                                                  # al salir, se para
        self.assertFalse(self.p.timer.isActive())

    def test_valores_que_faltan_y_de_pruebas(self):
        self.full()
        o = self.doc["operations"][1]
        o["speed"] = None
        self.open()
        self.v.show_section("preview")
        self.assertIn("Sin potencia o velocidad", self.p.source.t.text())
        self.assertEqual(self.p.ops.count(), 3 * 5)                                 # lo que no los tiene no se inventa
        self.v.show_section("laser")
        w, = self.cards("error")
        self.assertIn("falta la velocidad", w.t.text())
        self.assertFalse(self.la.b_file.isEnabled())
        w.b.click()
        self.assertEqual((self.v.frame.current(), self.v.ops_page._selected()), ("operations", o["id"]))
        for x in self.v.doc["operations"]:
            x.update(speed=1000, source="test")
        self.v.show_section("preview")
        self.assertIn("elegiste tú en la rejilla de prueba", self.p.source.t.text())
        self.v.show_section("laser")
        self.assertEqual(self.titles("error"), [])
        self.assertIn("Las 4 operaciones tienen potencia y velocidad", self.titles("ok"))

    def test_revision(self):
        self.full()
        self.doc["material"] = OP.snapshot(MT.new_material("PVC blanco", "pvc"))
        self.open()
        self.v.show_section("laser")
        self.assertIn("PVC blanco: no se debe grabar ni cortar con láser", self.titles("error"))
        self.assertFalse(self.la.b_file.isEnabled())
        self.la.go("file")
        self.assertFalse(self.la.b_save.isEnabled())
        self.v.doc["material"] = OP.snapshot(MT.new_material("Metacrilato", "acrilico_transparente"))
        self.v.show_section("panel")
        self.v.show_section("laser")
        self.assertIn("nada impide seguir", self.la.p_review.sub.text())
        self.assertIn("El corte va el último y está cerrado", self.titles("ok"))
        w = next(w for w in self.cards("warn") if w.t.text() == "Metacrilato")
        self.assertEqual(w.b.text(), "Entendido")
        w.b.click()
        self.assertNotIn("Metacrilato", self.titles())
        near = next(w for w in self.cards("warn") if "muy cerca del corte" in w.t.text())
        near.b.click()
        self.assertIsNotNone(self.la.r_stage.ring)                                  # lo señala en la pieza

    def test_sitio_en_la_mesa(self):
        self.full()
        self.doc["place"] = [390, 0]
        self.open()
        self.v.show_section("laser")
        self.assertTrue(self.titles("error"))
        next(w for w in self.cards("error") if w.b.text() == "Centrarla").b.click()
        self.assertIsNone(self.v.doc["place"])
        self.assertEqual(self.titles("error"), [])
        self.assertAlmostEqual(self.b.plan.place[0], (400 - self.b.plan.size[0]) / 2, 3)
        self.la.go("file")
        self.la.xy[0].setValue(30)
        self.assertEqual(self.b.plan.place[0], 30)
        self.v.undo()
        self.assertIsNone(self.v.doc["place"])
        self.v.doc["machine"] = self.b.lib.save(dict(self.v.doc["machine"], w_mm=100))   # una mesa donde no cabe
        self.v.show_section("panel")
        self.v.show_section("laser")
        self.assertNotIn("Centrarla", [w.b.text() for w in self.cards()])           # ya está centrada: no serviría

    def test_la_maquina_empieza_vacia(self):
        self.full()
        self.open(machine=False)
        self.v.show_section("laser")
        self.assertIn("Faltan datos de tu láser", self.titles("error"))
        self.assertTrue(self.la.b_file.isEnabled())                                 # se arregla allí
        self.la.b_file.click()
        la = self.la
        self.assertTrue(all(la.m[k].text() == "—" for k in ("w_mm", "h_mm", "max_speed", "s_max", "accel")))
        self.assertEqual(la.m_mode.currentText(), "No lo sé")
        self.assertFalse(la.b_save.isEnabled())
        self.assertEqual(self.b.lib.all(), [])                                      # mirar no crea ningún láser
        for k in ("w_mm", "h_mm", "max_speed", "s_max", "accel"):
            la.m[k].setValue(LASER[k])
        self.assertFalse(la.b_save.isEnabled())                                     # sin saber lo del modo láser, no
        la.m_mode.setCurrentIndex(1)
        la.m_mode.activated.emit(1)
        self.assertTrue(la.b_save.isEnabled())
        self.assertIn("G21", la.code.toPlainText())
        self.assertFalse(la.n_ok.isHidden())
        m, = self.b.lib.all()
        self.assertEqual((m["w_mm"], m["laser_mode"]), (400, True))
        self.v.undo()                                                               # y el láser guardado lo sigue
        self.assertIsNone(self.b.lib.all()[0]["laser_mode"])
        self.assertFalse(la.b_save.isEnabled())
        la._delete_machine()
        self.assertEqual((self.b.lib.all(), self.v.doc["machine"]), ([], None))

    def test_guardar(self):
        self.full()
        self.open()
        self.v.show_section("laser")
        la = self.la
        la.go("file")
        self.assertIn("No pone nada en marcha", la.s_note.text())
        self.assertIn("trozo que te sobre", la.n_first.t.text())
        out = os.path.join(self.dir, "a.gcode")
        la.ask_path = lambda: ""
        la.b_save.click()
        self.assertEqual(self.v.doc["exports"], [])
        la.ask_path = lambda: out
        la.b_save.click()
        with open(out, encoding="ascii") as f:
            text = f.read()
        self.assertTrue(GC.read(text, LASER).safe)
        self.assertEqual(self.v.doc["exports"][-1]["format"], "gcode")
        self.assertEqual(ES.load(self.cfg, self.v.doc["id"])["exports"][-1]["path"], out)
        self.assertEqual({s["key"]: s["state"] for s in EM.pipeline(self.v.doc)}["laser"], "done")
        la.each_chips[True].click()
        self.assertEqual(len(la.names()), 4)
        la.ask_folder = lambda: self.dir
        la.b_save.click()
        self.assertTrue(all(os.path.isfile(os.path.join(self.dir, n)) for n in la.names()))
        self.assertEqual(self.asked, [])
        la.b_save.click()                                                           # ya están: pregunta
        self.assertIn("¿Sustituir?", self.asked[-1])

    def test_no_se_guarda_lo_que_no_pasa_o_no_toca(self):
        self.full()
        self.open()
        self.v.show_section("laser")
        la = self.la
        la.ask_path = lambda: os.path.join(self.dir, "a.gcode")
        with mock.patch("engraving.gcode.locked", return_value="El archivo para el láser no está en la versión gratuita."):
            la.go("file")
            self.assertFalse(la.b_save.isEnabled())
            self.assertIn("versión gratuita", la.s_note.text())
        real = GC.write
        with mock.patch("engraving.gcode.write", lambda *a: real(*a).replace("G0", "G1", 3)):
            la.go("file")
            self.assertFalse(la.n_bad.isHidden())
            self.assertFalse(la.b_save.isEnabled())
        self.assertFalse(os.path.exists(os.path.join(self.dir, "a.gcode")))

    def test_en_un_hilo_y_si_se_cambia_de_trabajo(self):
        self.full()
        self.b.sync = self.la.sync = False
        self.open()

        def wait(ok):
            t = time.time()
            while not ok() and time.time() - t < 20:
                app.processEvents()
                time.sleep(.005)
            self.assertTrue(ok())
        self.v.show_section("laser")
        self.assertFalse(self.la.b_file.isEnabled())
        self.v.doc["operations"][0]["power"] = 11                                   # mientras calcula: vale lo último
        self.v.show_section("preview")
        wait(lambda: self.b.fresh and not self.b.busy)
        self.assertEqual(self.b.plan.legs[0].op["power"], 11)
        self.v.show_section("laser")
        self.la.go("file")
        wait(self.la.b_save.isEnabled)
        out, first = os.path.join(self.dir, "b.gcode"), self.v.doc["id"]
        self.la.ask_path = lambda: out
        self.la.b_save.click()
        other = EM.new_project("Otro", "placa_id", self.cfg)
        ES.save(self.cfg, other)
        self.v.open_project(other["id"])
        wait(lambda: self.la.job is None)
        self.assertEqual(self.v.doc["exports"], [])
        self.assertEqual(ES.load(self.cfg, first)["exports"][-1]["path"], out)

    def test_sin_diseno(self):
        doc = EM.new_project("Vacío", "placa_id", self.cfg)
        ES.save(self.cfg, doc)
        self.v.open_project(doc["id"])
        for k in ("preview", "laser"):
            self.v.show_section(k)
            self.assertFalse(self.v.grab().isNull())
        self.assertIn("Primero crea el diseño", self.la.p_review.sub.text())

    def test_cabe_a_1366(self):
        self.full()
        self.open()
        self.v.resize(1290, 620)                                                    # lo que deja el Shell a 1366 × 768
        self.v.show()
        self.v.show_section("preview")
        pages = [self.p]
        app.processEvents()
        self.assertLessEqual(self.p.widget().minimumSizeHint().width(), self.p.viewport().width())
        self.v.show_section("laser")
        for k, page in (("review", self.la.p_review), ("file", self.la.p_file)):
            self.la.go(k)
            app.processEvents()
            self.assertLessEqual(page.widget().minimumSizeHint().width(), page.viewport().width(), k)
        b = self.la.b_save                                                          # «Guardar…», sin tener que bajar
        self.assertLess(b.mapTo(self.la.p_file.viewport(), QPoint(0, b.height())).y(), self.la.p_file.viewport().height() + 1)
        bar = self.p.bar
        self.v.show_section("preview")
        self.p.show_mode("path")
        app.processEvents()
        QTest.mouseClick(bar, Qt.LeftButton, pos=QPoint(bar.width() // 2, 14))
        self.assertAlmostEqual(self.p.now, self.b.track.total / 2, delta=self.b.track.total * .02)
        self.assertTrue(pages)

    def test_nada_se_conecta(self):
        """D-341: el USB queda para más adelante. Ni puerto serie, ni red, ni botón de conectar."""
        for n in os.listdir(os.path.join(ROOT, "engraving")):
            if n.endswith(".py"):
                with open(os.path.join(ROOT, "engraving", n), encoding="utf-8") as f:
                    src = f.read()
                self.assertNotRegex(src, r"(?m)^\s*(import|from)\s+(serial|usb|socket|PySide6\.QtSerialPort|bleak)", n)
                self.assertNotIn("Conectar…", src, n)
                self.assertNotIn("Leerlos de la máquina", src, n)
        self.open()
        self.v.show_section("preview")                                              # sin nada que grabar todavía
        self.assertIn("Aún no hay nada", self.p.stage.note)
        self.v.show_section("laser")
        self.la.go("file")
        texts = [w.text() for w in self.la.p_file.findChildren(QLabel)]
        self.assertIn("Enviarlo por USB · Próximamente", texts)
        self.assertFalse([b for b in self.la.findChildren(QPushButton) if re.search("USB|onectar", b.text())])


if __name__ == "__main__":
    unittest.main()

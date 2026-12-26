"""TATTOO de principio a fin con la ventana y el VECTOR de verdad: proyecto, diseños, tamaño real, Designer, versiones, duplicar, carpeta
movida, archivo dañado, cerrar y volver; y del 3D, entrar, colocar y volver, sobre un cilindro (ningún cuerpo)."""
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import aislar  # noqa: E402

aislar.activate()
import tests._qt_env  # noqa: E402,F401

import tattoo_shapes as T  # noqa: E402
from PIL import Image  # noqa: E402
from PySide6.QtCore import QEvent, QSettings, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QInputDialog, QMessageBox, QStackedWidget  # noqa: E402

APP = QApplication.instance() or QApplication([])

import tattoo.model as TM  # noqa: E402
import tattoo.placement as PL  # noqa: E402
import tattoo.store as TS  # noqa: E402
import tattoo.view as TV  # noqa: E402
import vector  # noqa: E402
import vector_model as VM  # noqa: E402
from render3d import scene as SC  # noqa: E402
from render3d import scene_glb as SG  # noqa: E402

SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="40mm" height="30mm" viewBox="0 0 40 30"><path d="M5 5H35V25H5Z"/></svg>'


class Host:
    """Lo que el Shell hace con la vista de VECTOR: prestarla y recogerla."""

    def __init__(self, cfg):
        self.cfg, self.vector, self.holder, self.stack, self.opened = cfg, None, None, QStackedWidget(), []

    def open_from_flow(self, env, path):
        self.opened.append((env, path))
        return True

    def borrow_view(self, _env, holder):
        if self.vector is None:
            self.vector = vector.VectorView(self.cfg)
            self.stack.addWidget(self.vector)
        if self.holder is None:
            self.holder = holder
            self.stack.removeWidget(self.vector)
        return self.vector

    def return_views(self):
        h, self.holder = self.holder, None
        if h is not None:
            h.release_view("vector", self.vector)
            self.stack.addWidget(self.vector)

    def stroke(self, mm=20):
        with self.vector.history.begin("Trazo") as tx:
            tx.insert(VM.layers(self.vector.doc)[0]["children"], 0,
                      VM.rect(20, 20, mm * TM.MM_PX, mm * TM.MM_PX, 0, VM.style(fill="#112233")))

    def shapes(self):
        return len(VM.layers(self.vector.doc)[0]["children"])


class RecorridoTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.cfg = os.path.join(self.dir, "cfg")
        os.makedirs(self.cfg)
        self.host, self.said = Host(self.cfg), []
        names = [(QMessageBox, n) for n in ("question", "information", "warning")] + [(QInputDialog, n) for n in ("getText", "getItem")] + \
            [(QFileDialog, n) for n in ("getOpenFileName", "getOpenFileNames")] + [(TV.NewDesignDialog, "exec")]
        for o, n in names:
            self.addCleanup(setattr, o, n, getattr(o, n))
        QMessageBox.question = staticmethod(lambda _p, _t, m, *a, **k: (self.said.append(m), QMessageBox.Yes)[1])
        for n in ("information", "warning"):
            setattr(QMessageBox, n, staticmethod(lambda _p, _t, m, *a, **k: (self.said.append(m), QMessageBox.Ok)[1]))
        TV.NewDesignDialog.exec = lambda d: (d.name.setText("Rosa"), d.w.setValue(60), d.h.setValue(90), QDialog.Accepted)[-1]
        self.v = self.window()

    def tearDown(self):
        self.shut()
        if self.host.vector is not None:
            self.host.vector.deleteLater()
        self.host.stack.deleteLater()
        APP.sendPostedEvents(None, QEvent.DeferredDelete)

    def window(self):
        v = TV.TattooView(self.cfg, self.host)
        v.qs = QSettings(os.path.join(self.dir, "s.ini"), QSettings.IniFormat)
        v.resize(1500, 900)
        v.show()
        v.activateWindow()
        APP.processEvents()
        return v

    def shut(self):
        self.v.shutdown()
        self.v.hide()
        self.v.deleteLater()
        APP.processEvents()

    def project(self, name):
        QInputDialog.getText = staticmethod(lambda *a, **k: (name, True))
        self.v.new_project()
        return self.v.doc["id"]

    def files(self, *paths):
        QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: (list(paths), ""))
        QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (paths[0], ""))

    def path(self, d=None):
        return TM.design_asset(self.v.doc, d or self.v._cur_design())["path"]

    def test_dibujar_deshacer_guardar_y_duplicar(self):
        v, h = self.v, self.host
        one = self.project("Uno")
        v.new_design()
        self.assertEqual((v.frame.current(), v.designer.stroke.value()), ("designer", v.designer.style["tools"]["stroke_mm"]))
        h.stroke()
        canvas = h.vector.canvas
        canvas.setFocus()
        for key, n in ((Qt.Key_Z, 0), (Qt.Key_Y, 1)):                      # las teclas son del dibujo, no se pisan con las de TATTOO
            QTest.keyClick(canvas, key, Qt.ControlModifier)
            self.assertEqual(h.shapes(), n)
        self.assertEqual(len(v.doc["designs"]), 1)
        QTest.keyClick(canvas, Qt.Key_S, Qt.ControlModifier)
        self.assertFalse(h.vector.history.dirty)
        h.stroke(10)
        v.duplicate_project()                                              # con el dibujo abierto y sin guardar
        self.assertNotEqual(v.doc["id"], one)
        self.assertEqual((v.frame.current(), h.holder), ("designs", None))
        self.assertEqual(len(VM.layers(VM.load(self.path()))[0]["children"]), 2)
        v.open_design()
        h.stroke(5)
        v.close_designer()
        first = TS.load(self.cfg, one)
        self.assertEqual(len(VM.layers(VM.load(TM.design_asset(first, first["designs"][0])["path"]))[0]["children"]), 2)
        v._set_design(zone="calf")
        v.open_design()
        h.stroke(6)
        v.close_designer()
        v.undo()                                                           # lo dibujado no sale como «ha cambiado»
        self.assertEqual((v._cur_design()["zone"], set(TM.links(v.doc).values())), ("", {"ok"}))

    def test_tamano_real(self):
        v, h = self.v, self.host
        self.project("Medidas")
        v.new_design()
        h.stroke(20)
        v.close_designer()
        self.assertEqual(v._cur_design()["size_mm"], [60, 90])
        self.assertFalse(v.b_size.isVisibleTo(v))
        w = PL.drawn_mm(self.path())[1][0]
        m = {"kind": "object", "adult": False, "placements": []}
        at = {"face": 0, "bary": [1, 0, 0], "up": [0, 1, 0]}
        clean, PL._clean = PL._clean, dict
        try:
            self.assertAlmostEqual(PL.place(v.doc, m, v._cur_design()["id"], at)["size_mm"][0], w, places=3)      # 20 mm dibujados son 20 mm
            v.d_w.setValue(120)
            v._set_size()
            self.assertIn("60 × 90 mm", v.d_size.text())
            self.assertAlmostEqual(PL.place(v.doc, m, v._cur_design()["id"], at)["size_mm"][0], 2 * w, places=3)  # el doble de mesa, el doble de tatuaje
        finally:
            PL._clean = clean
        v.b_size.click()
        self.assertEqual(v._cur_design()["size_mm"], [60, 90])
        v.open_design()
        with h.vector.history.begin("Mesa") as tx:
            tx.set(h.vector.doc["artboards"][0], "w", 100 * TM.MM_PX)
        v.close_designer()
        self.assertEqual(v._cur_design()["size_mm"], [100, 90])

    def test_un_svg_se_retoca_en_una_copia(self):
        v, svg = self.v, os.path.join(self.dir, "ancla.svg")
        with open(svg, "w") as f:
            f.write(SVG)
        self.project("SVG")
        self.files(svg)
        v.add_files()
        self.assertEqual(v._cur_design()["size_mm"], [40, 30])
        v.open_design()
        self.host.stroke(5)
        v.close_designer()
        p = self.path()
        self.assertTrue(p.startswith(TS.designs_dir(self.cfg, v.doc["id"])) and p.endswith(".pfvector"))
        self.assertGreater(len(VM.layers(VM.load(p))[0]["children"]), 0)
        with open(svg) as f:
            self.assertEqual(f.read(), SVG)

    def test_cada_cliente_lo_suyo(self):
        v = self.v
        one = self.project("Uno")
        v.show_section("project")
        v._set_client("alias", "Ana")
        v._refresh_project()
        v.alias.setFocus()
        two = self.project("Dos")
        self.assertEqual((v.alias.text(), v.doc["client"]["alias"]), ("", ""))
        v.show_section("project")
        v.name.setText("Dos bis")
        v.alias.setText("Bea")
        v.open_project(one)                                                # escrito sin salir del campo
        d = TS.load(self.cfg, two)
        self.assertEqual((d["name"], d["client"]["alias"], v.doc["client"]["alias"]), ("Dos bis", "Bea", "Ana"))
        v.alias.setText("Ana P.")
        self.shut()                                                        # cerrar y volver
        self.v = v = self.window()
        end = time.time() + 5
        while v.doc is None and time.time() < end:
            APP.processEvents()
        self.assertEqual((v.doc["name"], v.doc["client"]["alias"]), ("Uno", "Ana P."))

    def test_carpeta_movida_versiones_danado_y_copia(self):
        v = self.v
        pid = self.project("Manga")
        a = os.path.join(self.dir, "Clientes", "ref")
        os.makedirs(a)
        refs = [os.path.join(a, f"r{i}.png") for i in range(4)]
        for p in refs:
            Image.new("RGB", (60, 90), "#336699").save(p)
        self.files(*refs)
        v.add_files()
        os.rename(os.path.join(self.dir, "Clientes"), os.path.join(self.dir, "Archivo"))
        v.hide()
        v.show()                                                           # al volver a TATTOO ya se ve
        self.assertTrue(all("⚠" in v.d_list.item(i).text() for i in range(4)))
        v.d_list.setCurrentRow(0)
        self.files(refs[0].replace("Clientes", "Archivo"))
        v._relink()
        self.assertEqual(set(TM.links(v.doc).values()), {"ok"})
        self.assertIn("otros 3", v.saved_lbl.text())
        with open(os.path.join(self.dir, "nota.txt"), "w") as f:
            f.write("x")
        self.files(f.name)
        v._relink()
        self.assertIn("no es un diseño", self.said[-1])

        v.new_design()
        self.host.stroke()
        v.close_designer()
        QInputDialog.getText = staticmethod(lambda *a, **k: ("Primera", True))
        v.save_version()
        v._set_design(status="aprobado")
        v.save_version()
        names = []
        QInputDialog.getItem = staticmethod(lambda _p, _t, _l, x, *a: (names.extend(x), x[1])[1:] + (True,))
        v.open_versions()                                                  # dos del mismo minuto y nombre: se coge la elegida
        self.assertEqual(len(set(names)), len(names))
        self.assertEqual((v._cur_design()["status"], set(TM.links(v.doc).values())), ("idea", {"ok"}))
        v.undo()
        self.assertEqual(v._cur_design()["status"], "aprobado")
        v.save_now()

        out = os.path.join(self.dir, "usb")
        shutil.copytree(TS.project_dir(self.cfg, pid), out)
        self.assertTrue(v.open_path(os.path.join(out, TS.PROJECT_FILE)))
        self.assertNotEqual(v.doc["id"], pid)
        self.assertTrue(self.path(v.doc["designs"][-1]).startswith(TS.designs_dir(self.cfg, v.doc["id"])))   # el dibujo, el suyo

        with open(TS.path_of(self.cfg, pid), "w") as f:
            f.write("{roto")
        v._fill_projects()
        self.assertTrue(any("dañado" in v.proj_list.item(i).text() for i in range(v.proj_list.count())))
        v.open_project(pid)
        self.assertEqual((v.doc["id"], len(v.doc["designs"])), (pid, 5))
        self.assertTrue(any("dañado" in n for n in os.listdir(TS.project_dir(self.cfg, pid))))
        self.assertEqual(TS.damaged(self.cfg), [])

    def test_las_versiones_con_nombre_no_se_tiran(self):
        doc = TM.new_project("V")
        TS.save(self.cfg, doc, version=False)
        TS.snapshot(self.cfg, doc, "La buena")
        for _ in range(TS.KEEP_VERSIONS + 5):
            TS.snapshot(self.cfg, doc)
        vs = TS.versions(self.cfg, doc["id"])
        self.assertIn("La buena", [x["label"] for x in vs])
        self.assertLessEqual(len(vs), TS.KEEP_VERSIONS + 1)

    def test_eliminar_con_el_dibujo_abierto_y_recuperar(self):
        v = self.v
        pid = self.project("Fuera")
        v.new_design()
        self.host.stroke()
        v.delete_project()
        self.assertIsNone(v.doc)
        self.assertFalse(os.path.exists(TS.project_dir(self.cfg, pid)))
        QInputDialog.getItem = staticmethod(lambda _p, _t, _l, x, *a: (x[0], True))
        v.restore_deleted()
        self.assertEqual(v.doc["id"], pid)
        self.assertEqual(len(VM.layers(VM.load(self.path(v.doc["designs"][0])))[0]["children"]), 1)

    def test_estilo_a_medias(self):
        v = self.v
        v.show_section("styles")
        v.s_list.setCurrentRow(2)
        self.assertEqual(self.said, [])
        v.s_stroke.setValue(1.11)
        v.s_list.setCurrentRow(5)
        self.assertIn("no lo has guardado", self.said[-1])
        self.assertEqual(v.s_list.currentRow(), 5)
        v.s_palette.setText("#000000, rojo")
        v.s_mode.setCurrentIndex(v.s_mode.findData("color"))
        v.b_s_save.click()
        self.assertIn("«rojo»", v.saved_lbl.text())
        v.s_list.setCurrentRow(2)
        self.assertEqual((v.s_stroke.value(), len(self.said)), (1.11, 1))

    # ------------------------------------------------------------------ 3D: entrar, colocar y volver
    def ready(self):
        t, end = self.v.try3d, time.time() + 40
        while time.time() < end:
            APP.processEvents()
            r = t.last
            if r is not None and r["gen"] == t.gen and not r["quick"] and t.engine.idle() and not t.settle:
                APP.processEvents()
                return
            time.sleep(0.005)
        self.fail("el 3D no termina")

    def test_del_dibujo_al_3d_y_vuelta(self):
        v, h = self.v, self.host
        pid = self.project("En 3D")
        v.new_design()
        h.stroke(20)
        v.close_designer()
        glb = os.path.join(self.dir, "tubo.glb")
        pos, tri = T.cylinder()
        sc = SC.new_scene()
        SC.add_object(sc, [SC.prim(pos, tri, mat=SC.add_material(sc, SC.material(name="Tubo")))], "Tubo")
        SG.export(glb, sc)
        m = PL.add_map(v.doc, glb, "object", False)
        v._changed("Añadir dónde probarlo")
        t = v.try3d
        t.mode = "3d"
        v.try_in_3d()
        self.ready()
        self.assertTrue(t.canvas.carry)
        t._moved({"anchor": t.canvas.stage.hit((0, 0, 500), (0, 0, -1))}, False)
        t._release("Colocar un tatuaje")
        self.ready()
        p = v.doc["bodymaps"][0]["placements"][0]
        self.assertAlmostEqual(p["size_mm"][0], 20, delta=0.3)              # a su tamaño, no al de la mesa
        t.set_mode("both")
        self.ready()
        self.assertIs(t.vector, h.vector)
        h.stroke(20)
        h.vector.setFocus()
        v.duplicate_project()                                              # con el dibujo al lado
        self.ready()
        copy = v.doc["designs"][0]
        self.assertEqual(len(VM.layers(VM.load(self.path(copy)))[0]["children"]), 2)
        self.assertTrue(t.vector is not None and os.path.samefile(t.vector.path, self.path(copy)))
        v.show_section("design")
        self.assertIsNone(t.vector)
        self.assertIsNone(h.holder)
        v.open_project(pid)
        back = v.doc["bodymaps"][0]
        self.assertEqual((back["id"], back["placements"][0]["anchor"], set(TM.links(v.doc).values())), (m["id"], p["anchor"], {"ok"}))
        self.assertEqual(self.said, [])


if __name__ == "__main__":
    unittest.main()

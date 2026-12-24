"""LIBRARY · página «3D» y ficha «MODELO 3D» (D-244, fase 1), con la pantalla real y archivos sintéticos."""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest

import tests._qt_env  # noqa: F401  (offscreen + fuentes de Windows)

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import library_ui as LU  # noqa: E402
from library import catalog as C  # noqa: E402
from library import models3d as M  # noqa: E402
from library import schema as S  # noqa: E402
from tests import test_library_models3d as T  # noqa: E402


class Host:
    def __init__(self):
        self.opened = []

    def open_from_flow(self, env, path):
        self.opened.append((env, path))

    def switch(self, target):
        return True


class ModelsPageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        self.dir = os.path.join(self.tmp, "modelos")
        os.makedirs(self.dir)
        T.write_glb(os.path.join(self.dir, "silla.glb"))
        T.write_stl_binary(os.path.join(self.dir, "pieza.stl"))
        with open(os.path.join(self.dir, "tapa.step"), "w", encoding="utf-8") as f:
            f.write(T.STEP)
        with open(os.path.join(self.dir, "x.fbx"), "wb") as f:
            f.write(b"FBX")
        self.cat = C.Catalog(C.default_path(self.cfg), S.Schema(self.cfg))
        self.host = Host()
        self.win = LU.LibraryScreen(self.cfg, self.host, catalog=self.cat)
        self.msgs = []
        self.win.info = self.msgs.append
        self.win.ask = lambda _t: True
        self.win.sync_refresh = True
        self.page = self.win.models_page
        self.page.sync = True
        self.page.engine_factory = None              # sin motor de sólidos, salvo donde se prueba

    def tearDown(self):
        self.win.shutdown()
        self.win.deleteLater()
        app.processEvents()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def names(self):
        g = self.page.grid
        return sorted(g.item(i).text() for i in range(g.count()))

    def test_vacia_dice_que_hacer(self):
        self.win.go("models")
        self.assertFalse(self.page.grid.isVisibleTo(self.win))
        self.assertIn("Añadir carpeta", self.page.empty.text())

    def test_dos_vistas_y_filtros(self):
        M.add_folder(self.cfg, self.dir)
        self.win.go("models")
        self.assertEqual(self.names(), ["pieza.stl", "silla.glb", "tapa.step", "x.fbx"])
        self.page.set_view("forms")
        self.assertEqual(self.names(), ["tapa.step"])
        self.page.set_view("sculpt")
        self.assertEqual(self.names(), ["pieza.stl", "silla.glb"])
        self.assertEqual(self.page.view_btn["forms"].text(), "FORMS 3D · 1")
        self.assertEqual(self.page.view_btn["sculpt"].text(), "SCULPT 3D · 2")     # el FBX no es de ninguna vista
        self.assertEqual(self.page.view_btn[""].text(), "Todos · 4")
        self.page.set_view("")
        self.page.q.setText("silla")
        self.assertEqual(self.names(), ["silla.glb"])
        self.page.q.setText("")
        M.set_rights(self.cat, C.asset_id(os.path.join(self.dir, "silla.glb")), "cc0")
        self.page.lic.setCurrentIndex(1)                       # se puede compartir
        self.assertEqual(self.names(), ["silla.glb"])
        self.page.lic.setCurrentIndex(2)                       # solo uso privado
        self.assertNotIn("silla.glb", self.names())

    def test_ficha_unidades_y_licencia(self):
        M.add_folder(self.cfg, self.dir)
        self.win.go("models")
        aid = C.asset_id(os.path.join(self.dir, "pieza.stl"))
        self.win.pick_asset(aid)
        sec = self.win.panel.model3d
        self.assertFalse(sec.isHidden())
        self.assertIn("12 triángulos", sec.facts.text())
        self.assertIn("(sin unidades)", sec.facts.text())
        self.assertIn("cerrada", sec.facts.text())
        self.assertFalse(sec.units.isHidden())
        self.assertIn("RENDER aún no lo abre", sec.opens.text())
        self.assertIn("solo uso privado", sec.state.text())
        self.assertIn("No se puede publicar", self.win.panel.privacy.text())
        sec.units.setCurrentIndex(sec.units.findData("cm"))
        sec._set_units()
        self.assertIn("10 × 10 × 10 mm", sec.facts.text())
        sec.lic.setCurrentIndex(sec.lic.findData("cc-by"))
        sec.author.setText("Ana")
        sec.url.setText("https://ejemplo.com/pieza")
        sec.save()
        a = self.cat.asset(aid)
        self.assertTrue(a["perms"]["share"])
        self.assertIn("Hay que citar: Ana", sec.credit.text())
        self.assertTrue(self.win.panel.privacy.isHidden())
        sec.url.setText("ftp://raro")
        sec.save()
        self.assertTrue(self.msgs and "http" in self.msgs[-1])

    def test_con_motor_mide_y_lo_cierra(self):
        engines = []

        def factory():
            engines.append(T.FakeEngine())
            return engines[-1]
        self.page.engine_factory = factory
        M.add_folder(self.cfg, self.dir)
        self.win.go("models")
        self.assertEqual(len(engines), 1)
        self.assertTrue(engines[0].closed)                     # el proceso del motor no se queda vivo
        self.assertIn("1 sólido medido", self.page.hint.text())
        self.win.pick_asset(C.asset_id(os.path.join(self.dir, "tapa.step")))
        txt = self.win.panel.model3d.facts.text()
        self.assertIn("3 piezas", txt)
        self.assertIn("2 de 3 cerradas", txt)
        self.assertNotIn("cerrada:", txt)
        self.assertNotIn("elige cuál entra", self.win.panel.model3d.notes.text())

    def test_hilo_cierra_el_motor_al_parar(self):
        eng = T.FakeEngine(wait=60)
        M.add_folder(self.cfg, self.dir)
        th = LU.MU.ScanThread(self.cat, self.cfg, None, lambda: eng)
        th.start()
        import time
        end = time.time() + 30
        while not eng.calls and time.time() < end:              # hasta que esté midiendo de verdad
            time.sleep(0.01)
        self.assertTrue(eng.calls)
        th.stop()
        self.assertTrue(th.wait(30000))
        self.assertTrue(eng.closed)

    def test_figura_de_sculpt(self):
        mod = T.TestModuleDocs("test_figura_con_ficha_y_miniatura")
        mod.setUp()
        self.addCleanup(mod.tearDown)
        win = LU.LibraryScreen(mod.cfg, self.host, catalog=mod.cat)
        self.addCleanup(win.deleteLater)
        win.sync_refresh = True
        win.models_page.sync, win.models_page.engine_factory = True, None
        win.go("models")
        win.models_page.set_view("sculpt")
        g = win.models_page.grid
        self.assertEqual([g.item(i).text() for i in range(g.count())], [mod.cat.find(types=["model3d.figure"])[0]["name"]])
        a = mod.cat.find(types=["model3d.figure"])[0]
        win.pick_asset(a["id"])
        self.assertIn("Se abre en SCULPT", win.panel.model3d.opens.text())
        self.assertEqual(win.panel.model3d.lic.currentData(), "own")
        self.assertIn("se puede compartir", win.panel.model3d.state.text())
        win.shutdown()

    def test_abrir_en_su_modulo(self):
        M.add_folder(self.cfg, self.dir)
        self.win.go("models")
        for name, env in (("silla.glb", "render"), ("tapa.step", "forms")):
            aid = C.asset_id(os.path.join(self.dir, name))
            self.win.pick_asset(aid)
            self.assertIn({"render": "Render", "forms": "Forms"}[env], self.win.panel.b_open.text())
            self.win.open_asset(aid)
            self.assertEqual(self.host.opened[-1], (env, os.path.join(self.dir, name)))
        self.win.pick_asset(C.asset_id(os.path.join(self.dir, "x.fbx")))
        self.assertIn("No se abre", self.win.panel.model3d.notes.text())

    def test_dejar_de_mirar_no_borra(self):
        M.add_folder(self.cfg, self.dir)
        self.win.go("models")
        files = sorted(os.listdir(self.dir))
        self.page.remove_folder(self.dir)
        self.assertEqual(self.names(), [])
        self.assertEqual(sorted(os.listdir(self.dir)), files)

    def test_una_foto_no_tiene_ficha_3d(self):
        p = os.path.join(self.tmp, "f.png")
        from PySide6.QtGui import QImage
        img = QImage(8, 8, QImage.Format_RGB32)
        img.fill(0)
        img.save(p)
        a = self.cat.add_asset(p, type="photo")
        self.win.pick_asset(a["id"])
        self.assertTrue(self.win.panel.model3d.isHidden())


if __name__ == "__main__":
    unittest.main()

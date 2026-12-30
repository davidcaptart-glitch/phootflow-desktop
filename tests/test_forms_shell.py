"""FORMS dentro del Shell: carril, puerta, menús, abrir archivos, historial, LIBRARY y qué pasa sin su motor."""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu  # noqa: E402

import brand_icons as BI  # noqa: E402
import entitlements as ENT  # noqa: E402
import shell_open as SO  # noqa: E402
import shell_wiring as SW  # noqa: E402
from actions import bind as AB  # noqa: E402
from forms import doc as D  # noqa: E402
from forms import installer as IN  # noqa: E402
from forms import store as ST  # noqa: E402
from tests import forms_parts as P  # noqa: E402

app = QApplication.instance() or QApplication([])


class EnElShell(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(cls.tmp.cleanup)
        import history_shell as HSH
        cls.addClassCleanup(HSH.stop)
        cls.old, A.CFG_DIR = A.CFG_DIR, os.path.join(cls.tmp.name, "cfg")
        cls.addClassCleanup(lambda: setattr(A, "CFG_DIR", cls.old))
        A.make_app()
        A.Shell.remember_start = False
        cls.sh = A.Shell()
        cls.addClassCleanup(cls.sh.deleteLater)
        cls.addClassCleanup(cls.sh.close)
        cls.v = cls.sh.forms
        cls.said = []
        cls.sh._notify = lambda _t, text: cls.said.append(text)
        cls.sh._entitlements = lambda: ENT.Entitlements(None)
        cls.sh.apply_rights()
        cls.v._warn = cls.v._info = cls.said.append
        cls.pk = cls.v.engine.packages
        assert not cls.v.engine.running                         # crear la ventana no arranca el motor

    def setUp(self):
        self.v._ask = lambda t: False                          # sin nadie delante, una pregunta de verdad se quedaría esperando para siempre
        self.said.clear()
        self.v.engine.packages, self.v.own = self.pk, True
        self.v.new_doc()
        self.idle()
        self.sh.switch("events", quiet=True)
        self.starts = self.v.engine.starts

    def idle(self):
        end = time.time() + 60
        while time.time() < end:
            app.processEvents()
            if not self.v.busy:
                break
            time.sleep(.01)
        app.processEvents()
        self.assertFalse(self.v.busy)

    def no_engine(self):
        self.v.own, self.v.engine.packages = False, None
        self.v.look_engine()

    def saved(self, name="Placa"):
        d = D.new_form(name, P.plate()[0])
        ST.STORE.save(self.v.cfg, d)
        return ST.STORE.path_of(self.v.cfg, d["id"]), d["id"]

    def test_rail_for_everyone(self):
        self.assertNotIn("forms", BI.COMING)
        self.assertNotIn("forms", self.sh.rail.coming_buttons)
        ent = self.sh._entitlements
        self.addCleanup(lambda: (setattr(self.sh, "_entitlements", ent), self.sh.apply_rights()))
        self.sh._entitlements = lambda: ENT.Entitlements({"environment.events.access": None})
        self.sh.apply_rights()
        b = self.sh.env_btn["forms"]
        self.assertFalse(b.property("locked"))
        b.click()
        self.assertEqual(self.sh.env, "forms")
        self.assertIs(self.sh.stack.currentWidget(), self.v)
        self.assertEqual(self.v.engine.starts, self.starts)     # entrar tampoco lo arranca

    def test_without_engine_it_says_so(self):
        path, _ = self.saved("Intacta")
        with open(path, "rb") as f:
            before = f.read()
        self.no_engine()
        self.assertTrue(self.sh.switch("forms"))
        ui = self.v.ui
        self.assertEqual(ui.pages.currentIndex(), 1)
        self.assertIn("Falta el motor", ui.c_title.text())
        self.assertIn("intactas", ui.c_text.text())
        self.assertFalse(ui.c_put.isHidden())
        self.assertIn("59 MB", ui.c_where.text())
        self.assertFalse(any(s.isEnabled() for s in self.v.shortcuts))
        AB.run("forms.draw.rect")
        AB.run("forms.file.new")
        self.assertEqual(self.v.tool, "select")
        self.sh.open_in(None, path)
        self.assertIn("«Intacta» no se ha abierto", ui.c_file.text())
        with open(path, "rb") as f:
            self.assertEqual(f.read(), before)
        m = QMenu()
        SW._fill_photo_extras(self.sh, m)
        self.assertFalse(m.actions())                           # ninguna entrada que no haga nada
        self.sh.export_current()                                # y «Exportar» del carril dice por qué no
        self.assertIn("no puede exportar", self.said[-1])
        ui.c_again.click()
        self.assertIn("sigue sin estar", ui.c_err.text())
        self.assertEqual(self.v.engine.starts, self.starts)

    def until(self, ok):
        end = time.time() + 20
        while time.time() < end and not ok():
            app.processEvents()
            time.sleep(.01)
        self.assertTrue(ok())

    def test_install_from_here(self):
        """Solo al pulsar; se puede cancelar; un fallo se dice y deja probar otra vez; al acabar se trabaja sin reabrir."""
        self.no_engine()
        p = mock.patch.object(IN, "unavailable", lambda: "")         # también en un Mac, donde aún no se ofrece
        p.start()
        self.addCleanup(p.stop)
        self.sh.switch("forms")
        ui, asked = self.v.ui, []

        def slow(_dest, progress, cancel):
            asked.append(1)
            progress(.4, "Descargando…")
            cancel.wait(20)
            raise IN.InstallError("cancelled")
        with mock.patch.object(IN, "install", slow):
            self.assertEqual(asked, [])
            ui.c_put.click()
            self.until(lambda: ui.c_prog.value() == 40)
            self.assertIn("40 %", ui.c_where.text())
            self.assertTrue(ui.c_put.isHidden())
            self.v.install_engine()                             # dos a la vez, no
            self.sh.switch("events", quiet=True)                # se puede seguir con otra cosa
            self.sh.switch("forms")
            self.assertEqual(ui.c_prog.value(), 40)
            ui.c_stop.click()
            self.until(lambda: not self.v.installing)
        self.assertEqual(asked, [1])
        self.assertIn("No se ha instalado nada", ui.c_err.text())
        self.assertFalse(ui.c_put.isHidden())
        with mock.patch.object(IN, "install", mock.Mock(side_effect=IN.InstallError("offline", "sin red"))):
            ui.c_put.click()
            self.until(lambda: not self.v.installing)
        self.assertIn("conexión", ui.c_err.text())
        self.assertEqual(ui.c_err.toolTip(), "sin red")
        if self.pk is None:
            return
        with mock.patch.object(IN, "install", lambda *_: self.pk):
            ui.c_put.click()
            self.until(lambda: not self.v.installing)
        self.assertEqual((self.v.why, ui.pages.currentIndex()), ("", 0))
        self.assertTrue(all(s.isEnabled() for s in self.v.shortcuts))

    def test_on_a_mac_it_is_said_before_any_download(self):
        self.no_engine()
        ui = self.v.ui
        with mock.patch.object(IN, "unavailable", lambda: "mac"):
            self.sh.switch("forms")
            ui.cover_show()
            self.assertIn("Mac", ui.c_title.text())
            self.assertIn("No se descarga nada", ui.c_where.text())
            self.assertTrue(ui.c_put.isHidden() and ui.c_again.isHidden())
        with mock.patch.object(IN, "unavailable", lambda: ""):
            ui.cover_show()
        self.assertFalse(ui.c_put.isHidden())

    def test_an_engine_that_does_not_start_is_said(self):
        if self.pk is None:
            self.skipTest("sin motor")
        self.sh.switch("forms")
        self.v.engine.broken = "bloqueado"
        self.v.busyChanged.emit(False)
        self.until(lambda: self.v.ui.pages.currentIndex() == 1)
        self.assertIn("no arranca", self.v.ui.c_title.text())
        self.assertIn("de nuevo", self.v.ui.c_put.text())
        self.v.ui.c_again.click()
        self.assertEqual(self.v.ui.pages.currentIndex(), 0)

    def test_library_knows_the_pieces(self):
        from library import catalog as C
        from library import link as LK
        from library import modules as LM
        path, _ = self.saved("Con origen")
        step = os.path.join(self.tmp.name, "origen.step")
        with open(step, "w") as f:
            f.write("ISO-10303-21;")
        a = LM.FormsAdapter(self.v.cfg)
        self.assertIn(path, a.files())
        doc = a.load(path)
        doc["parts"][0]["sources"] = [{"id": "s1", "path": step}]
        self.assertEqual(a.used(doc), [step])
        self.assertGreater(a.meta(doc)["operations"], 0)
        cat = C.Catalog.for_cfg(self.v.cfg, False)
        self.addCleanup(cat.close)
        for p in (step, path):
            aid = cat.add_asset(p)
            t = LK.open_target(cat, aid if isinstance(aid, str) else aid["id"])
            self.assertEqual((t.kind, t.env), ("env", "forms"), p)

    @unittest.skipUnless(P.HAS, P.WHY)
    def test_open_tab_menus_and_history(self):
        import history.live as HL
        path, pid = self.saved()
        self.assertTrue(self.sh.open_in(None, path))
        self.idle()
        self.assertEqual((self.sh.env, self.v.s.doc["id"]), ("forms", pid))
        self.assertEqual(SW._doc_title(self.sh, "forms"), "Placa")
        self.assertEqual(self.sh.tabs.tabs["forms"].name.text(), "Placa")
        self.assertEqual(SO.current_ref(self.sh), path)
        for fill, want in ((SW._fill_photo_extras, "Guardar para otros programas"), (SW._fill_window_extras, "Atajos de FORMS")):
            m = QMenu()
            fill(self.sh, m)
            self.assertIn(want, " ".join(a.text() for a in m.actions()))
        # el historial del Shell: cambiar, deshacer con la pila vacía y volver
        tr = HL.tracker("forms")
        self.assertIsNotNone(tr)
        self.v.set_color("#112233")
        self.idle()
        tr.flush()
        self.v._set_doc(ST.STORE.load(self.v.cfg, pid) if self.v.save_now() else None, False)     # como recién abierta
        self.idle()
        self.assertEqual(self.v.part["color"], "#112233")
        self.v.undo()
        self.idle()
        self.assertNotEqual(self.v.part.get("color"), "#112233")
        self.v.redo()
        self.idle()
        self.assertEqual(self.v.part["color"], "#112233")
        # el de las recetas de Academy
        h = AB.history("forms")
        tok = h.token()
        self.v.set_color("#445566")
        self.idle()
        self.assertTrue(h.rollback(tok))
        self.idle()
        self.assertEqual(self.v.part["color"], "#112233")
        self.v.undo()                                            # un paso más, que se deshace
        self.idle()
        self.assertEqual(self.v.part["color"], "#445566")

    @unittest.skipUnless(P.HAS and os.environ.get("QT_QPA_PLATFORM") != "offscreen", P.WHY + " o sin ventanas")
    @unittest.skipUnless(P.HAS, P.WHY)
    def test_to_render_and_sculpt_with_its_material(self):
        from tests.test_forms_look import two
        from tests.test_forms_mass_view import shoot
        v, sh = self.v, self.sh
        lib = {m["name"]: m for m in v.materials().all()}
        wood, steel = (next(n for n, m in lib.items() if n.startswith(k)) for k in ("Roble", "Acero"))
        d = two()
        D.first(d)["material"], D.first(d)["materials"] = wood, {"f4": steel}
        ST.STORE.save(v.cfg, d)
        sh.switch("forms")
        v._set_doc(d, False)
        self.idle()

        def until(ok):
            end = time.time() + 90
            while not ok() and time.time() < end:
                app.processEvents()
                time.sleep(.005)
            self.assertTrue(ok(), self.said)
        rv = sh.render
        rv._warn = rv._info = self.said.append
        self.assertTrue(v.to_render())
        until(lambda: sh.env == "render" and any(m["source"].get("item") == d["id"] for m in rv.doc["models"].values()))
        used = {rv.doc["materials"][q["mat"]]["name"] for m in rv.doc["meshes"].values() for q in m["prims"]}
        self.assertLessEqual({wood, steel}, used)
        shoot(sh, "ll_render")
        mid = next(iter(rv.doc["models"]))
        self.assertTrue(SO.go_back(sh, False))
        self.assertEqual(sh.env, "forms")
        v.change("Otro grosor", lambda p: D.get(p, "f4").update(distance=50.0))
        self.idle()
        v.to_render()                                            # otra vez: la misma, al día
        until(lambda: sh.env == "render" and rv.states.get(mid) == "ok")
        self.assertEqual(list(rv.doc["models"]), [mid])
        SO.go_back(sh, False)
        before = v.s.doc
        sv = sh.sculpt
        sv._warn = sv._info = self.said.append
        self.assertTrue(v.to_sculpt())
        until(lambda: sh.env == "sculpt" and len(sv.model.doc["parts"]) == 2 and not sv.busy)
        self.assertEqual((sv.model.doc["name"], self.said), ("Tablero", []))
        self.assertIs(v.s.doc, before)
        shoot(sh, "ll_sculpt")

    @unittest.skipUnless(P.HAS, P.WHY)
    def test_a_closed_contour_goes_from_vector_and_back(self):
        import math

        import vector_technical_contours_ui as VCU
        import vector_technical_draw as TD
        import vector_technical_ui as VTEU
        from forms import gestures as G
        from tests.test_forms_mass_view import shoot
        v, sh = self.v, self.sh
        self.assertTrue(sh.switch("vector"))
        vec = sh.vector
        vec.new_doc() if hasattr(vec, "new_doc") else None
        VTEU.new_layer(vec)
        lay = VCU.VCO.active_layer(vec.doc, vec.canvas.active_layer)
        # una placa de 60 × 40 con un lado en medio círculo y un taladro: líneas, arco y círculo de verdad
        vec._do("dibujar", lambda tx: TD.add_entities(tx, vec.doc, lay, [
            {"type": "line", "a": [0, 0], "b": [60, 0]}, {"type": "arc", "c": [60, 20], "r": 20, "a0": -math.pi / 2, "sweep": math.pi},
            {"type": "line", "a": [60, 40], "b": [0, 40]}, {"type": "line", "a": [0, 40], "b": [0, 0]}, {"type": "circle", "c": [20, 20], "r": 5}]))
        panel = vec.contours_panel
        panel.refresh()
        self.assertTrue(panel.forms.isEnabled(), panel.why.text())
        shoot(sh, "vf_vector")
        panel.forms.click()
        self.idle()
        self.assertEqual((sh.env, self.said, v.tool), ("forms", [], "push"))
        f = v.part["features"][0]
        kinds = sorted(e["type"] for e in f["sketch"]["entities"] if e["type"] != "point")
        self.assertEqual((f["type"], kinds), ("sketch", ["arc", "circle", "line", "line", "line"]))      # exacto: ni una curva aproximada
        self.assertTrue(v.change("Empujar", lambda p: D.add(p, "extrude", sketch=f["id"], distance=10.0)))
        self.idle()
        area = 60 * 40 + math.pi * 400 / 2 - math.pi * 25
        self.assertAlmostEqual(v.s.shown["body"]["volume"], area * 10, delta=1e-3)
        self.assertTrue(v.open_sketch(f["id"]))                  # y se cambia en su sitio
        v.finish_sketch()
        self.idle()
        shoot(sh, "vf_forms")
        band = v.ui.trip
        self.assertTrue(band.showing())
        self.assertEqual((band.b_yes.text(), band.b_no.isVisibleTo(band)), ("‹ Volver a VECTOR", False))
        band.b_yes.click()
        app.processEvents()
        self.idle()
        self.assertIsNone(SO.trip(sh))
        self.assertEqual(sh.env, "vector")
        # otra vez con el dibujo cambiado: la misma pieza, al día, sin otro croquis
        n, pid = len(v.part["features"]), v.s.doc["id"]
        vec._do("otro taladro", lambda tx: TD.add_entities(tx, vec.doc, lay, [{"type": "circle", "c": [45, 20], "r": 5}]))
        asked = []
        v._ask = lambda t: asked.append(t) or False
        self.addCleanup(v.__dict__.pop, "_ask", None)
        self.assertTrue(VCU.to_forms(vec))
        self.idle()
        self.assertEqual(asked, [])                              # aquí no se había cambiado: no hay nada que preguntar
        self.assertEqual((sh.env, v.s.doc["id"], len(v.part["features"])), ("forms", pid, n))
        self.assertAlmostEqual(v.s.shown["body"]["volume"], (area - math.pi * 25) * 10, delta=1e-3)
        # y si se ha cambiado en FORMS, pregunta antes de llevárselo por delante
        hole = next(e["id"] for e in v.part["features"][0]["sketch"]["entities"] if e["type"] == "circle")
        v.change("Radio", lambda p: next(e for e in p["features"][0]["sketch"]["entities"] if e["id"] == hole).update(r=8.0))
        self.idle()
        was = v.s.doc
        vec._do("más", lambda tx: TD.add_entities(tx, vec.doc, lay, [{"type": "circle", "c": [45, 8], "r": 2}]))
        VCU.to_forms(vec)
        self.idle()
        self.assertEqual((len(asked), v.s.doc is was), (1, True))
        SO.go_back(sh)
        # abierto: no se mueve de aquí y dice por qué
        vec._do("suelta", lambda tx: TD.add_entities(tx, vec.doc, lay, [{"type": "line", "a": [80, 80], "b": [95, 80]}]))
        said = []
        with mock.patch("vector_hooks._info", lambda _v, _t, text: said.append(text)):
            self.assertFalse(VCU.to_forms(vec))
        self.assertEqual(sh.env, "vector")
        self.assertIn("No se puede llevar aún", said[0])

    @unittest.skipUnless(P.HAS, P.WHY + ": sin él las herramientas de dibujo no se activan")
    def test_numbers_are_the_measure_while_drawing(self):
        self.sh.resize(1500, 900)
        self.sh.show()
        self.addCleanup(self.sh.hide)
        self.sh.switch("forms")
        QTest.qWait(200)
        self.v.v.setFocus()
        self.v.set_tool("fillet")
        mode = self.v.v.layout3d.cams[self.v.v.layout3d.active].ortho
        QTest.keyClicks(self.v.v, "7")
        self.assertEqual(self.v.v._typed, "7")
        self.assertEqual(self.v.v.layout3d.cams[self.v.v.layout3d.active].ortho, mode)
        QTest.keyClick(self.v.v, Qt.Key_Escape)


if __name__ == "__main__":
    unittest.main()

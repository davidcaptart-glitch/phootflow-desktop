"""FORMS y sus vecinos, dentro del Shell de verdad: a RENDER, SCULPT, IMPRESIÓN 3D y VECTOR, con vuelta; STEP y conjunto de por medio."""
import os
import time
import unittest

import tests._qt_env  # noqa: F401
from PySide6.QtWidgets import QApplication

import shell_open as SO
from forms import doc as D
from forms import importer as IM
from forms import store as ST
from tests import forms_parts as P
from tests import test_forms_shell as FS
from tests.test_forms_combine import box

app = QApplication.instance()


@unittest.skipUnless(P.HAS, P.WHY)
class Viajes(unittest.TestCase):
    setUpClass = FS.EnElShell.__dict__["setUpClass"]
    setUp, idle, until = FS.EnElShell.setUp, FS.EnElShell.idle, FS.EnElShell.until

    def pump(self, ok, sec=60):
        end = time.time() + sec
        while time.time() < end and not ok():
            app.processEvents()
            time.sleep(.01)
        self.assertTrue(ok(), self.said)

    def block(self, h=20):
        self.sh.switch("forms")
        self.assertTrue(self.v.change("Bloque", lambda p: box(p, 0, 0, 60, 40, h), True))
        self.idle()

    def test_render_and_back_then_changed(self):
        sh, v = self.sh, self.v
        self.block()
        self.assertTrue(v.to_render())
        r = sh.render
        r._warn = r._info = self.said.append
        self.assertEqual(sh.env, "render")
        self.pump(lambda: r.doc["models"])
        self.pump(lambda: r.scene_ready() if hasattr(r, "scene_ready") else True)
        self.assertTrue(SO.trip(sh))
        SO.go_back(sh, False)
        self.pump(lambda: sh.env == "forms")
        self.assertTrue(v.change("Otro", lambda p: box(p, 100, 0, 20, 20, 5), True))
        self.idle()
        self.assertTrue(v.to_render())
        self.pump(lambda: sh.env == "render")
        self.assertEqual(len(r.doc["models"]), 1)              # la misma, al día: no otra copia
        self.pump(lambda: sum(1 for n in r.doc["nodes"] if n["mesh"]) == 2)       # llega en otro hilo: sin esperarla, el aviso salía en la prueba siguiente
        self.assertEqual(self.said, [])

    def test_sculpt_and_back(self):
        sh, v = self.sh, self.v
        self.block()
        self.assertTrue(v.to_sculpt())
        self.idle()
        self.assertEqual(sh.env, "sculpt")
        s = sh.sculpt
        s._warn = s._info = self.said.append
        self.pump(lambda: s.model.doc["parts"] and not s.busy)
        before = v.s.doc
        SO.go_back(sh, False)
        self.pump(lambda: sh.env == "forms")
        self.assertIs(v.s.doc, before)
        self.assertEqual(self.said, [])

    def test_print3d_takes_it(self):
        from render3d import link as LK
        sh, v = self.sh, self.v
        self.block()
        v.save_now()
        row = next(r for r in LK.pieces(v.cfg) if r["path"] == v.path())
        self.assertTrue(sh.switch("ws:print3d"))
        p = sh.stack.currentWidget()
        p.ask = False
        p._warn = p._info = self.said.append
        p.new_project(go=False)
        p.add_linked(row)
        self.pump(lambda: p.doc and p.doc["pieces"] and not p.run.busy())
        size = [round(x, 1) for x in p.doc["pieces"][0].get("size") or ()]
        if size:
            self.assertEqual(sorted(size), [20, 40, 60])
        self.assertEqual(self.said, [])
        self.assertTrue(sh.switch("forms"))

    def test_the_two_halves_to_print3d(self):
        """Partida en dos: van las dos piezas a un trabajo nuevo, cada una con su nombre; y el trozo de prueba, a otro."""
        sh, v = self.sh, self.v
        self.assertTrue(sh.switch("ws:print3d"))
        p = sh.stack.currentWidget()
        p.ask = False
        p._warn = p._info = self.said.append
        self.block()
        v.s.doc["name"] = "Bloque"
        v.set_tool("split")
        self.pump(v.split_ready)
        self.idle()
        v.apply()
        self.idle()
        fid = v.spl["done"]
        self.assertTrue(v.to_print(fid))
        self.assertEqual(sh.env, "ws:print3d")
        self.pump(lambda: p.doc and len(p.doc["pieces"]) == 2 and not p.run.busy())
        self.assertEqual([x["name"] for x in p.doc["pieces"]], ["Bloque · izquierda", "Bloque · derecha"])
        first = p.doc["id"]
        SO.go_back(sh, False)
        self.pump(lambda: sh.env == "forms")
        self.assertTrue(v.to_print(fid, True))
        self.pump(lambda: p.doc["id"] != first and len(p.doc["pieces"]) == 2 and not p.run.busy())
        self.assertEqual(p.doc["name"], "Prueba del encaje")
        self.assertEqual(self.said, [])

    def test_a_whole_piece_and_an_assembly_to_print3d(self):
        """Sin partirla, desde «Archivo» o Ctrl+K: la pieza a un trabajo nuevo; y el ensamblaje, cada pieza por su lado."""
        from actions import bind as AB
        sh, v = self.sh, self.v
        self.assertTrue(sh.switch("ws:print3d"))
        p = sh.stack.currentWidget()
        p.ask = False
        p._warn = p._info = self.said.append
        self.assertTrue(sh.switch("forms"))
        self.block()
        v.s.doc["name"] = "Bloque"
        AB.run("forms.file.to_print", external=False)
        self.assertEqual(sh.env, "ws:print3d")
        self.pump(lambda: p.doc and len(p.doc["pieces"]) == 1 and not p.run.busy())
        self.assertEqual((p.doc["name"], p.doc["pieces"][0]["from"]["item"]), ("Bloque", v.s.doc["id"]))
        first = p.doc["id"]
        SO.go_back(sh, False)
        self.pump(lambda: sh.env == "forms")
        v.new_assembly_with()
        self.pump(lambda: v.asm and not v.asm.busy and v.asm.doc["copies"])
        a = v.asm
        a._warn = a._info = self.said.append
        a.a.add_copy(a.doc["parts"][0]["id"], [1, 0, 0, 90, 0, 1, 0, 0, 0, 0, 1, 0])
        a.reload()
        self.pump(lambda: not a.busy)
        AB.run("forms.file.to_print", external=False)
        self.assertEqual(sh.env, "ws:print3d")
        self.pump(lambda: p.doc["id"] != first and len(p.doc["pieces"]) >= 1 and not p.run.busy())
        self.assertEqual((sum(x.get("qty", x.get("count", 1)) for x in p.doc["pieces"]), self.said), (2, []))

    def test_step_out_in_and_joined(self):
        """La pieza sale en STEP, entra en un conjunto con su receta y el conjunto sale en STEP."""
        v = self.v
        self.block()
        out = os.path.join(self.tmp.name, "pieza ñ.step")
        v.export(out)
        self.idle()
        self.assertIn("el volumen coincide", self.said[-1])
        v.new_assembly_with()
        self.pump(lambda: v.asm and not v.asm.busy and v.asm.doc["copies"])
        a = v.asm
        a._warn = a._info = self.said.append
        a.add_file(out)
        self.pump(lambda: not a.busy and len(a.doc["copies"]) == 2)
        both = os.path.join(self.tmp.name, "conjunto.step")
        a.export(both)
        self.pump(lambda: not a.busy and os.path.isfile(both))
        self.assertTrue(v.leave_assembly())
        got = [r["name"] for r in ST.listing(v.cfg)]
        self.assertTrue(got)

    def test_a_lost_body_comes_back(self):
        """El cuerpo importado falta o está a ceros: vuelve solo desde el original; sin él, se dice y nada más se pierde."""
        import shutil
        v = self.v
        self.block()
        out = os.path.join(self.tmp.name, "cuerpo.step")
        v.export(out)
        self.idle()
        v.new_doc()
        self.idle()
        v._choose_body = lambda r: (0, "new", False)
        self.addCleanup(v.__dict__.pop, "_choose_body", None)
        asked = []
        v._ask = lambda t: asked.append(t)                     # si se reconocen sus operaciones: no. Sin esto, la pregunta se queda esperando
        self.addCleanup(v.__dict__.pop, "_ask", None)
        self.assertTrue(v.open_path(out))
        self.idle()
        self.assertEqual(len(asked), 1)
        v.save_now()
        pid = v.s.doc["id"]
        folder = os.path.join(ST.STORE.project_dir(v.cfg, pid), "cuerpos")

        def recipe():
            return [{k: x for k, x in f.items() if k != "file"} for f in v.part["features"]]
        want = recipe()
        for how in ("falta", "ceros", "sin original"):
            v.new_doc()
            self.idle()
            v.engine.kill()                                    # que no lo tenga ya en memoria
            if how == "ceros":
                with open(os.path.join(folder, os.listdir(folder)[0]), "wb") as f:
                    f.write(bytes(900))
            else:
                shutil.rmtree(folder)
            if how == "sin original":
                os.remove(out)
            self.assertTrue(v.open_id(pid))
            self.idle()
            self.assertEqual(recipe(), want)
            self.assertEqual([f["code"] for f in v.s.failed], ["lost"] if how == "sin original" else [], (how, self.said, v.part["sources"], IM.lost(v.part, v.s.files)))
            if how != "sin original":
                self.assertAlmostEqual(v.s.shown["body"]["volume"], 60 * 40 * 20, delta=.01)
        self.assertEqual(len(asked), 1)                        # recuperarlo no pregunta nada

    def test_a_recognized_piece_loses_its_bodies(self):
        """Reconocida y sin sus cuerpos guardados: se abre igual y, al quitar lo reconocido, vuelve la que se trajo."""
        import shutil

        from forms import recognize as RZ
        v = self.v
        self.block()
        out = os.path.join(self.tmp.name, "bloque.step")
        v.export(out)
        self.idle()
        v.new_doc()
        self.idle()
        v._choose_body, v._ask = (lambda r: (0, "new", False)), (lambda t: True)
        for k in ("_choose_body", "_ask"):
            self.addCleanup(v.__dict__.pop, k, None)
        self.assertTrue(v.open_path(out))
        self.idle()
        self.assertTrue(RZ.found(v.part))
        v.save_now()
        pid = v.s.doc["id"]
        v.new_doc()
        self.idle()
        v.engine.kill()
        shutil.rmtree(os.path.join(ST.STORE.project_dir(v.cfg, pid), "cuerpos"))
        self.assertTrue(v.open_id(pid))
        self.idle()
        self.assertEqual(v.s.failed, [])
        self.assertAlmostEqual(v.s.shown["body"]["volume"], 60 * 40 * 20, delta=.01)
        shutil.rmtree(os.path.join(ST.STORE.project_dir(v.cfg, pid), "cuerpos"), True)
        v.unrecognize(next(f["id"] for f in v.part["features"] if f["type"] == "extrude"))      # una sola, también sin el cuerpo
        self.idle()
        self.assertEqual(([f["type"] for f in v.part["features"]], v.s.failed), (["import"], []))
        v.undo()
        self.idle()
        self.assertTrue(RZ.found(v.part))
        v.engine.kill()
        shutil.rmtree(os.path.join(ST.STORE.project_dir(v.cfg, pid), "cuerpos"))
        v.unrecognize()
        self.idle()
        self.assertEqual(([f["type"] for f in v.part["features"]], v.s.failed), (["import"], []))
        self.assertAlmostEqual(v.s.shown["body"]["volume"], 60 * 40 * 20, delta=.01)

    def test_moved_original(self):
        """El STEP de partida se mueve: la pieza sigue entera y lo dice."""
        v = self.v
        self.block()
        out = os.path.join(self.tmp.name, "original.step")
        v.export(out)
        self.idle()
        v.new_doc()
        self.idle()
        v._choose_body = lambda r: (0, "new", False)
        self.addCleanup(v.__dict__.pop, "_choose_body", None)
        self.assertTrue(v.open_path(out))
        self.idle()
        self.assertTrue(D.has_body(v.part))
        os.rename(out, out + ".movido")
        v.save_now()
        pid = v.s.doc["id"]
        v.new_doc()
        self.idle()
        self.assertTrue(v.open_id(pid))
        self.idle()
        f = next(f for f in v.part["features"] if f["type"] == "import")
        self.assertEqual(v.source_of(f)[1], "missing")
        self.assertAlmostEqual(v.s.shown["body"]["volume"], 60 * 40 * 20, delta=.01)
        self.said.clear()
        v.refresh_import(f["id"])
        self.idle()
        self.assertEqual(len(self.said), 1)
        self.assertNotIn("Errno", self.said[0])


if __name__ == "__main__":
    unittest.main()

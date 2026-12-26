"""FORMS, repaso de cierre: lo que se rompe de verdad (disco lleno, archivo ocupado o dañado, cerrar a mitad), con la ventana real."""
import errno
import os
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401
from forms import doc as D
from forms import store as ST
from tests.test_forms_combine import box
from tests import forms_parts as P
from tests import test_forms_view as TV
from tests.test_forms_view import wait
from workspaces import project_store as PS


class Lleno:
    """El disco se llena: no se puede escribir ningún documento."""

    def __enter__(self):
        self.p = mock.patch.object(PS.FS, "_write_json", side_effect=OSError(errno.ENOSPC, "No space left on device"))
        return self.p.__enter__()

    def __exit__(self, *a):
        return self.p.__exit__(*a)


class Almacen(unittest.TestCase):
    def setUp(self):
        import shutil
        import tempfile
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)
        self.d = D.new_form("Soporte")
        box(D.first(self.d), 0, 0, 10, 10, 10)
        ST.STORE.save(self.cfg, self.d)
        self.id = self.d["id"]

    def test_a_busy_file_is_not_a_damaged_one(self):
        path = ST.STORE.path_of(self.cfg, self.id)
        with mock.patch.object(ST.PK, "load_json", side_effect=PermissionError(errno.EACCES, "ocupado", path)), self.assertRaises(ValueError) as c:
            ST.open(self.cfg, self.id)
        self.assertIn("no se ha tocado nada", str(c.exception))
        self.assertEqual([n for n in os.listdir(os.path.dirname(path)) if "dañado" in n], [])
        self.assertEqual(ST.open(self.cfg, self.id)[1], "")

    def test_a_zeroed_file_goes_back_to_the_last_good_one(self):
        path = ST.STORE.path_of(self.cfg, self.id)
        with open(path, "r+b") as f:
            n = len(f.read())
            f.seek(0)
            f.write(bytes(n))
        doc, note = ST.open(self.cfg, self.id)
        self.assertEqual(len(D.first(doc)["features"]), 2)
        self.assertIn("dañado", note)

    def test_versions_with_a_name_are_never_thrown_away(self):
        ST.STORE.snapshot(self.cfg, self.d, "Antes de cortar")
        for _k in range(ST.STORE.keep_versions + 5):
            ST.STORE.snapshot(self.cfg, self.d)
        got = ST.STORE.versions(self.cfg, self.id)
        self.assertIn("Antes de cortar", [v["label"] for v in got])
        self.assertLessEqual(len(got), ST.STORE.keep_versions + 2)

    def test_the_backup_takes_the_bodies_too(self):
        folder = os.path.join(ST.STORE.project_dir(self.cfg, self.id), "cuerpos")
        os.makedirs(folder)
        open(os.path.join(folder, "a.brep"), "w").close()
        with mock.patch("storage.hooks.after_save") as up:
            ST.STORE.save(self.cfg, self.d)
        self.assertEqual([os.path.basename(p) for p in up.call_args.args[0]], ["proyecto.pfpart", "a.brep"])

    def test_linked_originals_are_found_on_another_computer(self):
        with mock.patch("storage.paths.fix_doc") as fix:
            ST.STORE.load(self.cfg, self.id)
        fix.assert_called_once()


class ListaDeCorte(unittest.TestCase):
    def test_all_or_nothing(self):
        import tempfile

        import forms_weld_pdf as WD
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "lista.pdf")
            cut = {"rows": [], "plates": [], "kg": 0}
            WD.write(path, "Banco", {}, cut, [], None)
            with open(path, "rb") as f:
                before = f.read()
            self.assertTrue(before.startswith(b"%PDF"))
            with open(path, "rb"), self.assertRaises(OSError):          # abierto en otro programa
                WD.write(path, "Otro", {}, cut, [], None)
            def half(p, *_a):
                with open(p, "wb") as f:
                    f.write(before[:500])
            with mock.patch.object(WD, "_write", half), self.assertRaises(OSError):
                WD.write(path, "Otro", {}, cut, [], None)
            with open(path, "rb") as f:
                self.assertEqual(f.read(), before)
            self.assertEqual(os.listdir(d), ["lista.pdf"])


@unittest.skipUnless(P.HAS and os.environ.get("QT_QPA_PLATFORM") != "offscreen", P.WHY + " o sin OpenGL")
class Roturas(unittest.TestCase):
    setUpClass, tearDownClass = TV.Ventana.__dict__["setUpClass"], TV.Ventana.__dict__["tearDownClass"]
    setUp, tearDown, idle, vol = TV.Ventana.setUp, TV.Ventana.tearDown, TV.Ventana.idle, TV.Ventana.vol

    def block(self, h=20):
        self.w.change("Bloque", lambda p: box(p, 0, 0, 60, 40, h), True)
        self.idle()

    def test_disk_full_loses_nothing(self):
        w, asked = self.w, []
        self.block()
        w._ask = lambda t: (asked.append(t), False)[1]
        doc = w.s.doc
        with Lleno():
            self.assertFalse(w.save_now())
            self.assertFalse(w.save_now())
            self.assertEqual(len([t for t in self.said if "el disco está lleno" in t]), 1)        # en grande, una vez
            self.assertTrue(w._save.isActive())                                                # y se volverá a intentar
            w.new_doc()
            self.assertFalse(w.open_id("otra"))
            w.new_weld()
            self.assertIs(w.s.doc, doc)
            self.assertEqual(len(asked), 3)
            self.assertIn("¿Seguir?", asked[0])
        self.assertTrue(w.save_now())
        self.assertEqual(D.first(ST.STORE.load(self.cfg, doc["id"]))["features"], w.part["features"])
        w.new_doc()
        self.assertIsNot(w.s.doc, doc)

    def test_closing_with_the_disk_full_can_be_tried_again(self):
        w, tries = self.w, []
        self.block()
        full = Lleno()
        full.__enter__()

        def ask(t):
            tries.append(t)
            full.__exit__(None, None, None)                    # el usuario hace sitio
            return True
        w._ask = ask
        w.shutdown()
        self.assertEqual(len(tries), 1)
        self.assertTrue(os.path.isfile(w.path()))

    def test_an_assembly_with_the_disk_full(self):
        w = self.w
        self.block()
        w.new_assembly_with()
        self.assertTrue(wait(until=lambda: not (w.busy or w.asm and w.asm.busy)))
        a, asked = w.asm, []
        a._ask = lambda t: (asked.append(t), False)[1]
        a._warn = self.said.append
        a.do("Otra copia", lambda x: x.add_copy(x.doc["copies"][0]["id"] and x.doc["parts"][0]["id"]))
        self.assertTrue(wait(until=lambda: not a.busy))
        with Lleno():
            self.assertFalse(w.leave_assembly())
            self.assertIs(w.asm, a)
        self.assertEqual(len(asked), 1)
        self.assertTrue(w.leave_assembly())

    def test_closing_while_it_computes(self):
        w = self.w
        self.block()
        w.save_now()
        w.change("Otro", lambda p: box(p, 100, 0, 20, 20, 5))
        w.shutdown()
        self.assertTrue(wait(20000, until=lambda: not w.busy))
        doc, note = ST.open(self.cfg, w.s.doc["id"])
        self.assertEqual(note, "")
        self.assertIn(len(D.first(doc)["features"]), (2, 4))

    def test_file_outside_folder_gone_and_damaged(self):
        import shutil
        w = self.w
        self.block()
        d = os.path.join(self.cfg, "fuera")
        os.makedirs(d)
        p = os.path.join(d, "Pieza.pfpart")
        w.publish(p)
        self.idle()
        w._after_save()                                        # nada ha cambiado: se vuelve a escribir igual
        self.idle()
        with open(p, "r+b") as f:
            f.truncate(200)
        self.said.clear()
        self.assertFalse(w.open_path(p))
        self.assertIn("No se puede abrir", self.said[-1])
        self.assertNotIn("zip", self.said[-1].lower())
        shutil.rmtree(d)
        self.said.clear()
        w.save_now(True)
        self.idle()
        self.assertIn("no está", self.said[0])

    def test_undo_everything_and_reopen(self):
        w = self.w
        self.block()
        w.change("Otro bloque", lambda p: box(p, 80, 0, 10, 10, 10))
        self.idle()
        v = self.vol
        while w.s._undo:
            w.undo()
            self.idle()
        self.assertFalse(D.has_body(w.part))
        while w.s._redo:
            w.redo()
            self.idle()
        self.assertAlmostEqual(self.vol, v, places=3)
        w.save_now()
        pid = w.s.doc["id"]
        w.new_doc()
        self.idle()
        self.assertTrue(w.open_id(pid))
        self.idle()
        self.assertAlmostEqual(self.vol, v, places=3)


if __name__ == "__main__":
    unittest.main()

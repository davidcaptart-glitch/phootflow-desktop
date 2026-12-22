"""RENDER dentro del Shell: carril, puerta, menús, enlaces con los demás módulos e historial."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtWidgets import QApplication, QMenu  # noqa: E402

import entitlements as ENT  # noqa: E402
import shell_open as SO  # noqa: E402
import shell_wiring as SW  # noqa: E402
from tests.test_render_view import model  # noqa: E402

app = QApplication.instance() or QApplication([])


class EnElShell(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        cls.tmp = tempfile.TemporaryDirectory()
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
        cls.v = cls.sh.render
        cls.said = []
        cls.sh._notify = lambda _t, text: cls.said.append(text)
        cls.sh._entitlements = lambda: ENT.Entitlements(None)
        cls.sh.apply_rights()
        cls.v._warn = cls.v._info = cls.said.append
        cls.v.bg.sync = True
        cls.v.ui.samples.failed = True
        cls.glb = model(os.path.join(cls.tmp.name, "pieza.glb"))

    def setUp(self):
        self.v.new_scene()
        self.sh.switch("events", quiet=True)

    def test_boton_del_carril_para_todos(self):
        b = self.sh.env_btn["render"]
        ent = self.sh._entitlements
        self.addCleanup(lambda: (setattr(self.sh, "_entitlements", ent), self.sh.apply_rights()))
        self.sh._entitlements = lambda: ENT.Entitlements({"environment.events.access": None})
        self.assertTrue(ENT.Entitlements({}).can_enter("render"))
        self.sh.apply_rights()
        self.assertFalse(b.property("locked"))
        self.assertTrue(self.sh.env_btn["vector"].property("locked"))
        b.click()
        self.assertEqual(self.sh.env, "render")
        self.assertIs(self.sh.stack.currentWidget(), self.v)

    def test_abrir_un_glb_pone_la_pestana_y_se_puede_llevar(self):
        self.assertTrue(self.sh.open_in(None, self.glb))
        self.assertEqual(self.sh.env, "render")
        self.assertFalse(self.v.empty)
        self.v.save_now()
        self.assertEqual(SW._doc_title(self.sh, "render"), "pieza")
        self.assertEqual(SO.current_ref(self.sh), self.v.path())
        self.sh.switch("graphics", quiet=True)
        pid = self.v.doc["id"]
        self.v.new_scene()
        import render3d.scene_doc as SD
        self.assertTrue(self.sh.open_in(None, SD.STORE.path_of(self.v.cfg, pid)))
        self.assertEqual(self.v.doc["id"], pid)

    def test_menus_con_lo_de_render(self):
        self.sh.switch("render")
        for fill in (SW._fill_photo_extras, SW._fill_window_extras):
            m = QMenu()
            fill(self.sh, m)
            names = [a.text() for a in m.actions() if a.text()]
            self.assertTrue(any(n in " ".join(names) for n in ("Importar un modelo 3D", "Atajos de RENDER")), names)

    def test_enviar_la_prenda_abierta(self):
        f = self.sh.fashion
        if f.cur() is None:
            import fashion_doc as FD
            import fashion_garments as FG
            f.doc = f.doc or FD.new_project("Prueba")
            f.doc["active"] = FD.add_garment(f.doc, FG.catalog(f.cfg)["tee-classic"])["id"]
            FD.save(f.cfg, f.doc)
        import fashion_layout as FAL
        self.sh.switch("fashion")
        self.assertTrue(FAL.to_render(f, self.sh))
        self.assertEqual(self.sh.env, "render")
        m = next(iter(self.v.doc["models"].values()))
        self.assertEqual([m["source"]["kind"], m["source"]["item"]], ["garment", f.cur()["id"]])
        self.assertTrue(SO.go_back(self.sh))
        self.assertEqual(self.sh.env, "fashion")

    def test_enviar_el_vehiculo_abierto(self):
        import signage.catalog as C
        import signage.model as SM
        self.assertTrue(self.sh.switch("ws:signage"))
        sv = self.sh.stack.currentWidget()
        sv.ask = False
        doc = SM.new_project("Flota")
        SM.set_vehicle(doc, C.Catalog(sv.cfg).get("van_l2_generic") or C.Catalog(sv.cfg).all()[0])
        from signage.store import STORE
        STORE.save(sv.cfg, doc)
        sv._set_doc(doc)
        self.assertFalse(sv.b_render.isHidden())
        self.assertTrue(sv.to_render(), self.said)
        self.assertEqual(self.sh.env, "render")
        m = next(iter(self.v.doc["models"].values()))
        self.assertEqual([m["source"]["kind"], m["source"]["item"]], ["vehicle", SM.active_variant(sv.doc)["id"]])

    def test_historial_apunta_y_vuelve(self):
        import history_shell as HSH
        from history import live as HL
        tr = HL.tracker("render")
        if tr is None:
            self.skipTest("historial apagado")
        self.sh.switch("render")
        self.v.open_path(self.glb)
        n = len(self.v.doc["lights"])
        self.v.add_light("spot")
        tr.flush()
        fid, _t = tr.current()
        self.assertIsNotNone(fid)
        self.assertTrue(HL.undo("render"))
        self.assertEqual(len(self.v.doc["lights"]), n)
        self.assertTrue(HSH)


if __name__ == "__main__":
    unittest.main()

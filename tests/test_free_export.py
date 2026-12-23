"""Versión gratuita al exportar (D-269…D-274): el que decide (`entitlements`, el `uso` del token) y la pieza que
aplica marca y tamaño (`free_export`). Imágenes sintéticas; nada sale del equipo."""
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

import derechos as D  # noqa: E402
import entitlements as EN  # noqa: E402
import free_export as FE  # noqa: E402


def ent_of(*productos, uso=True):
    """Lo que daría el token v2 de una licencia con estos productos (con o sin `uso`)."""
    contratos = [{"id": p, "producto": p, "composicion_id": f"{p}@1", "estado": "activa", "inicio": None,
                  "fin_periodo": None, "gracia_hasta": None} for p in productos]
    r = D.resolve({"estado": "activa"}, contratos, [], D.catalog_v1(), time.time())
    return EN.Entitlements(r["derechos"], r["productos"], D.uso(r) if uso else None)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(FE.set_source, None)

    def use(self, ent):
        FE.set_source(lambda: ent)

    def img(self, name, w=4000, h=3000, mode="RGB"):
        a = np.full((h, w, 4 if mode == "RGBA" else 3), 200, np.uint8)
        p = os.path.join(self.tmp, name)
        Image.fromarray(a, mode).save(p)
        return p


class Decide(Base):
    def test_old_tokens_and_legacy_are_as_today(self):
        for e in (EN.Entitlements(None), ent_of("PF-PHO", uso=False)):
            for env in D.ENVIRONMENTS:
                self.assertEqual(e.mode(env), "completo")
                self.assertIsNone(e.limits(env))
        self.assertFalse(ent_of("PF-PHO", uso=False).can_enter("graphics"))        # sin `uso`, como hoy: cerrado

    def test_paid_family_complete_rest_free_and_open(self):
        e = ent_of("PF-PHO")
        self.assertEqual([e.mode(x) for x in ("events", "studio", "edits")], ["completo"] * 3)
        self.assertEqual(e.mode("graphics"), "gratuita")
        self.assertTrue(e.can_enter("graphics"))                                    # se abre
        self.assertEqual(e.limits("graphics")["export_max_px"], 2048)
        from workspaces import gate as WG
        self.assertTrue(WG.env_access("fashion", e).ok)

    def test_3d_open_free_unless_their_grant(self):
        """D-281: FORMS, SCULPT y RENDER se abren siempre; con `uso`, en gratuita salvo con su derecho."""
        e = ent_of("PF-ALL")
        for env in D.FREE_ENVIRONMENTS:
            self.assertTrue(e.can_enter(env))
            self.assertEqual(e.mode(env), "gratuita")
        for old in (EN.Entitlements(None), ent_of("PF-ALL", uso=False)):            # las licencias de hoy: igual
            self.assertEqual({old.mode(x) for x in D.FREE_ENVIRONMENTS}, {"completo"})
        founder = EN.Entitlements({**e.grants, D.env_grant("forms"): None}, e.productos, e.uso)
        self.assertEqual(founder.mode("forms"), "completo")
        self.assertEqual(founder.mode("sculpt"), "gratuita")
        self.use(e)
        self.assertIn("3D DESIGN", FE.notice("forms"))

    def test_spaces_stay_closed_in_free(self):
        from workspaces import registry as R
        R.load_builtin()
        e = ent_of("PF-PHO")
        ws = next((w for w in R.all_workspaces() if "graphics" in (w.requires or ())), None)
        if ws is None:
            self.skipTest("ningún espacio pide Graphics")
        self.assertFalse(R.access(ws, e).ok)


class Apply(Base):
    def test_complete_touches_nothing(self):
        self.use(ent_of("PF-PHO"))
        p = self.img("a.png")
        before = open(p, "rb").read()
        self.assertEqual(FE.finish("studio", [p]), [])
        self.assertEqual(open(p, "rb").read(), before)
        self.assertEqual(FE.notice("studio"), "")
        self.assertEqual(FE.blocked("studio", FE.PRINT), "")

    def test_free_reduces_and_marks_images(self):
        self.use(ent_of("PF-PHO"))
        for name, mode in (("a.jpg", "RGB"), ("b.png", "RGBA"), ("c.tif", "RGB")):
            p = self.img(name, mode=mode)
            self.assertEqual(FE.finish("graphics", [p]), [p])
            with Image.open(p) as im:
                self.assertEqual(max(im.size), 2048)
                self.assertEqual(im.mode, mode)
                a = np.asarray(im.convert("RGB"))
            self.assertGreater(int(a.std()), 0, name)                               # la marca rompe el gris liso
        small = self.img("s.png", 800, 600)
        FE.finish("graphics", small)
        with Image.open(small) as im:
            self.assertEqual(im.size, (800, 600))                                   # nunca amplía

    def test_folder_and_hidden_work_dirs(self):
        self.use(ent_of("PF-PHO"))
        d = os.path.join(self.tmp, "salida")
        os.makedirs(os.path.join(d, ".phootflow"))
        os.rename(self.img("x.png"), os.path.join(d, "x.png"))
        hidden = os.path.join(d, ".phootflow", "cache.png")
        os.rename(self.img("y.png"), hidden)
        self.assertEqual(FE.finish("flow", [d]), [os.path.join(d, "x.png")])
        with Image.open(hidden) as im:
            self.assertEqual(im.size, (4000, 3000))

    def test_print_and_vector_blocked_with_family(self):
        self.use(ent_of("PF-PHO"))
        why = FE.blocked("graphics", FE.PRINT, "El PDF de imprenta")
        self.assertIn("no está en la versión gratuita", why)
        self.assertIn("PHOOTFLOW", why)                                             # qué lo quita
        self.assertTrue(FE.blocked_path("vector", "dibujo.svg"))
        self.assertEqual(FE.blocked_path("vector", "dibujo.png"), "")
        self.assertEqual(FE.blocked("vector", FE.OWN), "")
        self.assertIn("2048 px", FE.notice("vector"))

    def test_video_marked(self):
        import cv2
        self.use(ent_of("PF-PHO"))
        p = os.path.join(self.tmp, "v.mp4")
        w = cv2.VideoWriter(p, cv2.VideoWriter_fourcc(*"mp4v"), 30, (2560, 1440))
        for _ in range(5):
            w.write(np.full((1440, 2560, 3), 90, np.uint8))
        w.release()
        FE.finish("graphics", p)
        cap = cv2.VideoCapture(p)
        ok, a = cap.read()
        cap.release()
        self.assertTrue(ok)
        self.assertEqual(max(a.shape[:2]), 2048)
        self.assertGreater(int(a.std()), 0)


class Hooks(Base):
    """Los enganches: el motor de Events, el «después de exportar» común y las ventanas."""

    def test_events_engine_and_note_exports(self):
        import engine as E
        import export_visible as EXV
        self.use(ent_of("PF-CRV"))                                                 # Events en gratuita
        st = E.Settings()
        st.sizes = ["max"]
        out = E.save_sizes(np.full((3000, 4000, 3), 0.7, np.float32), self.tmp, "foto", st)
        with Image.open(out[0]) as im:
            self.assertEqual(max(im.size), 2048)
        p = self.img("g.png")
        EXV.note_exports([p], None, "fashion")                                     # Fashion en gratuita con PF-CRV
        with Image.open(p) as im:
            self.assertEqual(max(im.size), 2048)
        q = self.img("h.png")
        EXV.note_exports([q], None, "graphics")                                    # Graphics completo con PF-CRV
        with Image.open(q) as im:
            self.assertEqual(max(im.size), 4000)

    def test_windows_say_it_once_and_tag_entries(self):
        import tests._qt_env  # noqa: F401
        from PySide6.QtGui import QAction
        from PySide6.QtWidgets import QApplication
        import free_export_ui as FEU
        QApplication.instance() or QApplication([])
        self.use(ent_of("PF-PHO"))
        said = []
        FEU.ask_fn = lambda t, x, b: (said.append(x), 0)[1]
        self.addCleanup(setattr, FEU, "ask_fn", None)
        FEU._told.discard("vector")
        self.assertTrue(FEU.ask(None, "vector"))
        self.assertTrue(FEU.ask(None, "vector"))
        self.assertEqual(len(said), 1)                                             # sin insistir
        self.assertIn("marca de PhootFlow", said[0])
        self.assertTrue(FEU.deny(None, "vector", FE.PRINT, "Guardar en DXF"))
        self.assertIn("Guardar en DXF no está", said[-1])
        a = QAction("Exportar PDF…\tCtrl+P")
        FEU.tag(a, "vector", FE.PRINT, "El PDF de imprenta")
        self.assertEqual(a.text(), "Exportar PDF…" + FEU.SUFFIX + "\tCtrl+P")
        self.assertIn("no está en la versión gratuita", a.toolTip())
        self.assertTrue(FEU.ask(None, "studio"))                                   # completo: nada que decir
        b = QAction("Exportar PDF…")
        FEU.tag(b, "studio", FE.PRINT)
        self.assertEqual(b.text(), "Exportar PDF…")


if __name__ == "__main__":
    unittest.main()

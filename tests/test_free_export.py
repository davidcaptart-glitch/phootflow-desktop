"""Versión gratuita al exportar (D-269…D-274): el que decide (`entitlements`, el `uso` del token) y la pieza que
aplica el tamaño (`free_export`). Imágenes sintéticas; nada sale del equipo."""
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

    def test_free_reduces_without_mark(self):
        """D-289: sin marca. Un gris liso sigue liso; tampoco con un token antiguo que diga «marca: true»."""
        self.use(ent_of("PF-PHO"))
        for name, mode in (("a.jpg", "RGB"), ("b.png", "RGBA"), ("c.tif", "RGB")):
            p = self.img(name, mode=mode)
            self.assertEqual(FE.finish("graphics", [p]), [p])
            with Image.open(p) as im:
                self.assertEqual(max(im.size), 2048)
                self.assertEqual(im.mode, mode)
                a = np.asarray(im.convert("RGB"))
            self.assertLessEqual(int(a.std()), 1, name)                             # nada pintado encima
        old = ent_of("PF-PHO")
        old.uso = {**old.uso, "limites": {**old.uso["limites"], "marca": True}}
        self.use(old)
        p = self.img("viejo_token.png")
        FE.finish("graphics", [p])
        with Image.open(p) as im:
            self.assertLessEqual(int(np.asarray(im.convert("RGB")).std()), 1)
        small = self.img("s.png", 800, 600)
        FE.finish("graphics", small)
        with Image.open(small) as im:
            self.assertEqual(im.size, (800, 600))                                   # nunca amplía

    def test_never_twice_and_never_what_was_there(self):
        """Pasar dos veces no cambia nada; una carpeta (con un JPG ajeno dentro) no se toca; lo viejo, tampoco."""
        self.use(ent_of("PF-PHO"))
        d = os.path.join(self.tmp, "salida")
        os.makedirs(d)
        foreign = os.path.join(d, "ajeno.jpg")
        os.rename(self.img("ajeno.jpg"), foreign)
        with open(foreign, "rb") as f:
            before = f.read()
        self.assertEqual(FE.finish("flow", [d]), [])                               # una carpeta: nada
        old = self.img("viejo.png")
        os.utime(old, (time.time() - 2 * FE.FRESH_S,) * 2)
        self.assertEqual(FE.finish("flow", [old, foreign + ".no"]), [])           # escrito antes: no es de esta
        os.utime(foreign, (time.time(),) * 2)                                     # aunque parezca nuevo y se pase,
        new = self.img("nuevo.jpg")
        self.assertEqual(FE.finish("flow", [new]), [new])
        with open(new, "rb") as f:
            once = f.read()
        self.assertEqual(FE.finish("flow", [new]), [])
        with open(new, "rb") as f:
            self.assertEqual(f.read(), once)
        with open(foreign, "rb") as f:
            self.assertEqual(f.read(), before)

    def test_failure_removes_the_copy_and_says_it(self):
        self.use(ent_of("PF-PHO"))
        p = self.img("x.png")
        real = FE._limit_image
        FE._limit_image = lambda *_a: (_ for _ in ()).throw(MemoryError("sin memoria"))
        self.addCleanup(setattr, FE, "_limit_image", real)
        with self.assertRaises(FE.LimitError) as cm:
            FE.finish("graphics", [p])
        self.assertFalse(os.path.exists(p))                                        # nunca a tamaño completo en silencio
        self.assertIn("x.png", str(cm.exception))
        said = []
        self.addCleanup(setattr, FE, "on_error", FE.on_error)
        FE.on_error = said.append
        import export_visible as EXV
        q = self.img("y.png")
        EXV.note_exports([q], None, "graphics")                                    # no tumba: lo dice
        self.assertFalse(os.path.exists(q))
        self.assertIn("y.png", said[0])

    def test_tiff16_exif_orientation_png_alpha_and_icc(self):
        import cv2
        from PIL import ImageCms
        self.use(ent_of("PF-PHO"))
        icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        # TIFF de 16 bits con perfil: sigue en 16 bits, con el perfil
        t = os.path.join(self.tmp, "a.tif")
        import color_spaces as CS
        CS.write_tiff16(t, np.full((3000, 4000, 3), 30000, np.uint16), icc)
        FE.finish("graphics", [t])
        a = cv2.imread(t, cv2.IMREAD_UNCHANGED)
        self.assertEqual((a.dtype, max(a.shape[:2])), (np.dtype("uint16"), 2048))
        self.assertEqual(int(a.mean()), 30000)                                    # sin marca, mismo tono
        with Image.open(t) as im:
            self.assertEqual(im.info.get("icc_profile"), icc)
        # JPG apaisado en el archivo pero de pie por el Exif: sale de pie, sin girar dos veces, con su perfil
        j = os.path.join(self.tmp, "b.jpg")
        ex = Image.Exif()
        ex[0x0112] = 6
        ex[0x010F] = "Camara"
        Image.fromarray(np.full((3000, 4000, 3), 120, np.uint8)).save(j, exif=ex.tobytes(), icc_profile=icc)
        FE.finish("graphics", [j])
        with Image.open(j) as im:
            self.assertEqual(im.size, (1536, 2048))                                 # de pie
            self.assertEqual(im.getexif().get(0x0112), 1)
            self.assertEqual(im.getexif().get(0x010F), "Camara")                     # el Exif sigue
            self.assertEqual(im.info.get("icc_profile"), icc)
        # PNG con transparencia y perfil
        p = os.path.join(self.tmp, "c.png")
        a = np.zeros((3000, 4000, 4), np.uint8)
        a[..., 3] = 0
        a[1000:2000, 1000:3000] = (200, 50, 50, 255)
        Image.fromarray(a, "RGBA").save(p, icc_profile=icc)
        FE.finish("graphics", [p])
        with Image.open(p) as im:
            self.assertEqual((im.mode, max(im.size)), ("RGBA", 2048))
            self.assertEqual(im.getpixel((5, 5))[3], 0)                             # lo transparente, igual
            self.assertEqual(im.info.get("icc_profile"), icc)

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
        self.assertIn("2048 px", said[0])
        self.assertNotIn("marca", said[0])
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

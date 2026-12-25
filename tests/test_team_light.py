"""La luz del equipo del cartel, cambiada en STUDIO, sin perder el recorte. Imágenes sintéticas."""
import os
import tempfile
import unittest

import numpy as np

import tests._qt_env  # noqa: F401


class TestTeamLight(unittest.TestCase):
    def test_refresh_keeps_mask(self):
        from PIL import Image
        import studio_engine as SE
        import team_light as TL
        tmp = tempfile.mkdtemp()
        src = os.path.join(tmp, "grupo.png")
        rgb = np.full((120, 200, 3), 70, np.uint8)
        rgb[20:110, 60:140] = (120, 100, 90)
        Image.fromarray(rgb).save(src)
        a = np.zeros((120, 200), np.float32)
        a[20:110, 60:140] = 1
        el = {"type": "image", "path": "", "champ": {"role": "team"}}
        TL.remember(el, src, a, tmp)
        self.assertTrue(TL.can_edit(el))
        self.assertFalse(TL.stale(el))
        SE.save(tmp, src, dict(SE.DEFAULTS, exposure=1.0))          # «en STUDIO»: más luz
        self.assertTrue(TL.stale(el))
        self.assertEqual(TL.refresh(el, tmp), "")
        self.assertFalse(TL.stale(el))
        with Image.open(el["path"]) as im:
            out = np.asarray(im.convert("RGBA"))
        self.assertEqual(out.shape[:2], (90, 80))                    # el mismo recorte
        self.assertTrue((out[..., 3] > 250).all())
        self.assertGreater(out[..., :3].mean(), 120)                 # con la luz nueva
        SE.save(tmp, src, dict(SE.DEFAULTS, exposure=1.0, crop=[0.1, 0.1, 0.9, 0.9]))
        self.assertIn("recortada o girada", TL.refresh(el, tmp))
        with Image.open(el["path"]) as im:
            self.assertEqual(im.size, (80, 90))                      # entera: el recorte sigue casando


    def test_view_updates_on_return(self):
        from PIL import Image
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])  # noqa: F841
        import graphics
        import graphics_engine as G
        import studio_engine as SE
        import team_light as TL
        cfg = tempfile.mkdtemp()
        src = os.path.join(cfg, "grupo.png")
        Image.fromarray(np.full((80, 120, 3), 90, np.uint8)).save(src)
        v = graphics.GraphicsView(cfg)
        self.addCleanup(v.shutdown)
        d = G.design_from_preset(G.TEMPLATE_SIZE["Equipo de la temporada"])
        G.apply_template(d, "Equipo de la temporada")
        v.load_design(d)
        team = next(e for e in v.d["elements"] if (e.get("champ") or {}).get("role") == "team")
        team["type"] = "image"
        TL.remember(team, src, np.ones((80, 120), np.float32), cfg)
        team["path"] = src
        self.assertEqual(v.refresh_team_light(), 0)
        SE.save(cfg, src, dict(SE.DEFAULTS, exposure=0.8))
        self.assertEqual(v.refresh_team_light(), 1)                  # al volver de STUDIO
        team = next(e for e in v.d["elements"] if (e.get("champ") or {}).get("role") == "team")
        self.assertNotEqual(team["path"], src)

    def _poster(self, cfg):
        from PIL import Image
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])  # noqa: F841
        import graphics
        import graphics_engine as G
        import team_light as TL
        src = os.path.join(cfg, "grupo.png")
        rgb = np.full((300, 400, 3), 60, np.uint8)
        rgb[40:280, 50:350] = (150, 110, 90)
        Image.fromarray(rgb).save(src)
        a = np.zeros((300, 400), np.float32)
        a[40:280, 50:350] = 1
        v = graphics.GraphicsView(cfg)
        self.addCleanup(v.shutdown)
        d = G.design_from_preset("Pantalla 4:3")
        G.apply_template(d, "Equipo de la temporada · pantalla 4:3")
        v.load_design(d)
        team = next(e for e in v.d["elements"] if (e.get("champ") or {}).get("role") == "team")
        TL.remember(team, src, a, cfg)
        team.update(type="image", path=src, x=300.0, y=500.0, w=600.0, h=480.0, rot=4.0)   # movido a mano
        team["champ"]["trim"] = [50, 40, 350, 280]
        v.rebuild()
        v.commit()
        return v, team

    def test_retouch_from_poster_one_undo_keeps_place(self):
        import team_light as TL
        cfg = tempfile.mkdtemp()
        v, team = self._poster(cfg)
        seen = {}

        def brush(rgb, a8, poster):                     # el pincel: quita una franja de la derecha
            seen["poster"] = poster.shape
            out = a8.copy()
            out[:, 300:] = 0
            return out
        mask0, path0, box0 = team["champ"]["mask"], team["path"], {k: team[k] for k in ("x", "y", "w", "h", "rot")}
        self.assertTrue(v.retouch_team(dialog=brush))
        self.assertEqual(seen["poster"][:2], (300, 400))                 # «Sobre el cartel», a la escala de la foto
        team = next(e for e in v.d["elements"] if (e.get("champ") or {}).get("role") == "team")
        self.assertNotEqual(team["champ"]["mask"], mask0)
        self.assertEqual(TL._read_l(mask0)[:, 300:].max(), 255)          # la de antes no se ha pisado
        self.assertEqual(team["champ"]["trim"], [50, 40, 300, 280])
        self.assertAlmostEqual(team["x"], box0["x"], 3)                  # donde estaba: mismo sitio, escala y giro
        self.assertAlmostEqual(team["y"], box0["y"], 3)
        self.assertAlmostEqual(team["w"], box0["w"] * 250 / 300, 3)
        self.assertEqual(team["rot"], 4.0)
        roles = [(e.get("champ") or {}).get("role") for e in v.d["elements"]]
        self.assertEqual(roles.count("shadow"), 1)
        # otra vez seguido: ahora quita también arriba
        self.assertTrue(v.retouch_team(dialog=lambda rgb, a8, p: np.where(np.arange(300)[:, None] < 100, 0, a8)
                                       .astype(np.uint8)))
        team = next(e for e in v.d["elements"] if (e.get("champ") or {}).get("role") == "team")
        self.assertEqual(team["champ"]["trim"], [50, 100, 300, 280])
        self.assertAlmostEqual(team["w"], box0["w"] * 250 / 300, 3)
        roles = [(e.get("champ") or {}).get("role") for e in v.d["elements"]]
        self.assertEqual(roles.count("shadow"), 1)
        # un Ctrl+Z = un repaso entero (con su máscara)
        v.undo()
        team = next(e for e in v.d["elements"] if (e.get("champ") or {}).get("role") == "team")
        self.assertEqual(team["champ"]["trim"], [50, 40, 300, 280])
        v.undo()
        team = next(e for e in v.d["elements"] if (e.get("champ") or {}).get("role") == "team")
        self.assertEqual((team["champ"]["mask"], team["path"]), (mask0, path0))
        self.assertAlmostEqual(team["w"], box0["w"], 3)

    def test_double_click_team_opens_brush_other_photos_crop(self):
        cfg = tempfile.mkdtemp()
        v, team = self._poster(cfg)
        calls = []
        v.retouch_team = lambda el=None, **k: calls.append(("pincel", el["id"]))
        v.start_crop = lambda el: calls.append(("recortar", el["id"]))
        v.items[team["id"]].mouseDoubleClickEvent(None)
        bg = next(e for e in v.d["elements"] if (e.get("champ") or {}).get("role") == "bg")
        v.items[bg["id"]].mouseDoubleClickEvent(None)
        self.assertEqual(calls, [("pincel", team["id"]), ("recortar", bg["id"])])

    def test_retouch_cancel_and_missing(self):
        import team_light as TL
        cfg = tempfile.mkdtemp()
        v, team = self._poster(cfg)
        before = __import__("json").dumps(v.d, sort_keys=True, default=str)
        self.assertFalse(v.retouch_team(dialog=lambda *a: None))          # cancelar: nada cambia
        self.assertEqual(__import__("json").dumps(v.d, sort_keys=True, default=str), before)
        import graphics_view_tools as GVT
        msgs = []
        old = GVT.QMessageBox.information
        GVT.QMessageBox.information = staticmethod(lambda *a: msgs.append(a[2]))
        try:
            os.remove(team["champ"]["src"])
            self.assertFalse(v.retouch_team(dialog=lambda *a: self.fail("no se abre el pincel vacío")))
        finally:
            GVT.QMessageBox.information = old
        self.assertIn("foto original", msgs[0])
        self.assertIn("foto original", TL.retouch_problem(team))


if __name__ == "__main__":
    unittest.main()

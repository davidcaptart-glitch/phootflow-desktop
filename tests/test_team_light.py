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


if __name__ == "__main__":
    unittest.main()

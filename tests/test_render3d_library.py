"""LIBRARY conoce las escenas 3D: los modelos y fotos 360° que llevan y en qué escenas se usa cada uno."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from library import catalog as C  # noqa: E402
from library import modules as M  # noqa: E402
from render3d import hdr as HD  # noqa: E402
from render3d import model_import as MI  # noqa: E402
from render3d import scene_doc as SD  # noqa: E402
from render3d import scene_glb as SG  # noqa: E402
from tests.test_render3d_doc import model  # noqa: E402
from tests.test_render3d_hdr import enc, sky  # noqa: E402


class Biblioteca(unittest.TestCase):
    def test_scenes_and_where_a_model_is_used(self):
        with tempfile.TemporaryDirectory() as d:
            cfg, out = os.path.join(d, "cfg"), os.path.join(d, "mis modelos")
            os.makedirs(out)
            glb, hdr = SG.export(os.path.join(out, "anillo.glb"), model()), os.path.join(out, "cielo.hdr")
            with open(hdr, "wb") as f:
                f.write(enc(sky(False, 64)))
            paths = []
            for name in ("Anillo en estudio", "Anillo en exterior"):
                doc = SD.new_doc(name)
                blobs = SD.STORE.blobs(cfg, doc["id"])
                MI.add_model(doc, blobs, glb)
                if name.endswith("exterior"):
                    HD.set_photo(doc, blobs, hdr)
                paths.append(SD.STORE.save(cfg, doc))
            with open(os.path.join(cfg, "render", "proyectos", "suelto.txt"), "w") as f:
                f.write("x")
            cat = C.Catalog.for_cfg(cfg)
            cat.refresh()
            ref = C.asset_ref(C.asset_id(glb))
            self.assertEqual({r["name"] for r in cat.usage(ref)["used_in"]}, {"Anillo en estudio", "Anillo en exterior"})
            self.assertEqual(len(cat.usage(C.asset_ref(C.asset_id(hdr)))["used_in"]), 1)
            a = cat.asset(C.asset_id(paths[0]))
            self.assertEqual((a["type"], a["meta"]["objects"], cat.schema.root(a["type"])), ("model3d.scene", 1, "model3d"))
            self.assertEqual(cat.asset(C.asset_id(glb))["type"], "model3d")
            cat.close()

    def test_it_is_one_of_the_modules(self):
        self.assertIn(M.RenderAdapter, M.MODULE_ADAPTERS)

    def test_a_damaged_scene_is_skipped(self):
        with tempfile.TemporaryDirectory() as cfg:
            os.makedirs(p := os.path.join(cfg, "render", "proyectos", "x"))
            with open(os.path.join(p, "proyecto.pfscene"), "wb") as f:
                f.write(bytes(100))
            a = M.RenderAdapter(cfg)
            self.assertEqual(a.read(a.files()[0])["assets"], [])


if __name__ == "__main__":
    unittest.main()

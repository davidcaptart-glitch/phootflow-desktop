"""RENDER, tanda 1 de las fichas 3D: fondo degradado, luz donde tocas, sombra con tu imagen y halo."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

import export_formats as EF  # noqa: E402
from render3d import lights as LT  # noqa: E402
from render3d import pbr  # noqa: E402
from render3d import scene as SC  # noqa: E402
from render3d import scene_doc as SD  # noqa: E402
from render3d import still as ST  # noqa: E402
from tests.test_render3d_still import card, shot  # noqa: E402
from tests.test_render_view import Base  # noqa: E402

OFF = pbr.SceneOffscreen()
UP = {"kind": "up", "a": "#2040C0", "b": "#E0D0A0"}


def img(sc, s, n=16, **k) -> np.ndarray:
    return EF.qimage_to_array(ST.render(OFF, sc, s, n, **k)).astype(int)


def rgb(h: str) -> list[int]:
    return [int(h[i:i + 2], 16) for i in (1, 3, 5)]


class Datos(unittest.TestCase):
    def test_a_scene_without_it_is_written_as_before(self):
        self.assertNotIn("grad", SC.environment({}))
        self.assertNotIn("grad", SC.environment({"grad": {"kind": "otra"}}))
        self.assertEqual(SC.environment({"grad": {"kind": "up", "a": "#abcdef", "b": "x"}})["grad"], {"kind": "up", "a": "#ABCDEF", "b": "#8E9299"})
        self.assertEqual(SD.normalize({**SD.new_doc("x"), "env": {"grad": UP}})["env"]["grad"], UP)


@unittest.skipUnless(OFF.ok, "sin OpenGL 3.3")
class Degradado(unittest.TestCase):
    def scene(self, g=None):
        sc = SC.new_scene()
        card(sc, "#808080", 20)
        sc["env"] = SC.environment({"grad": g})
        return sc

    def test_the_colours_are_the_ones_chosen(self):
        sc = self.scene(UP)
        a = img(sc, shot(sc))
        np.testing.assert_allclose(a[1, 5][:3], rgb(UP["a"]), atol=3)
        np.testing.assert_allclose(a[-2, 5][:3], rgb(UP["b"]), atol=3)
        g = {"kind": "center", "a": "#FFFFFF", "b": "#202020"}
        a = img(sc := self.scene(g), shot(sc))
        np.testing.assert_allclose(a[0, 0][:3], rgb(g["b"]), atol=3)
        self.assertGreater(a[70, 100][0], 200)

    def test_a_zone_is_a_piece_of_the_whole(self):
        for g in (UP, {**UP, "kind": "center"}):
            sc = self.scene(g)
            s = shot(sc)
            whole, part = img(sc, s), img(sc, {**s, "region": [0.5, 0.0, 1.0, 0.5]})
            np.testing.assert_allclose(part, whole[:100, 100:], atol=1)

    def test_transparent_has_no_background(self):
        sc = self.scene(UP)
        self.assertEqual(img(sc, shot(sc, transparent=True))[2, 2][3], 0)

    def test_on_the_backdrop_it_is_painted_and_nothing_else_changes(self):
        def make(g):
            sc = self.scene(g)
            p = LT.backdrop_prim(20.0)
            p["mat"] = SC.add_material(sc, SC.material("matte", color="#E9E6E1", double_sided=True))
            m = np.eye(4)
            m[1, 3] = -11
            n = SC.add_object(sc, p, "Fondo", m)
            SC.node(sc, n)["role"] = "backdrop"
            return sc
        plain, g = make(None), make(UP)
        a, b = img(plain, shot(plain, half=30, auto=False)), img(g, shot(g, half=30, auto=False))
        self.assertGreater(b[10, 100][2] - b[10, 100][0], 40)                       # arriba, azul
        self.assertGreater(b[190, 100][0], b[190, 100][2])                          # el suelo, arena
        np.testing.assert_allclose(a[100, 100], b[100, 100], atol=3)                # la pieza, igual


@unittest.skipUnless(OFF.ok, "sin OpenGL 3.3")
class Ventana(Base):
    def load(self):
        self.v.import_file(self.path)
        self.wait(lambda: not self.v.empty)
        return self.v

    def test_choose_change_and_undo(self):
        v = self.load()
        v.ui.show_tab("light")
        before = dict(v.doc["env"])
        v.ready_gradient("sky")
        self.assertEqual(v.doc["env"]["grad"]["kind"], "up")
        self.assertFalse(v.ui.b_box.isHidden())
        self.assertEqual(v.ui.b_names[0].text(), "Arriba")
        v.swap_gradient()
        self.assertEqual(v.doc["env"]["grad"]["a"], "#E6EEF3")
        v.set_gradient("center")
        self.assertEqual((v.doc["env"]["grad"]["a"], v.ui.b_names[0].text()), ("#E6EEF3", "En el centro"))
        v.set_gradient("")
        self.assertEqual(v.doc["env"], before)
        self.assertTrue(v.ui.b_box.isHidden())
        v.set_gradient("up")
        self.assertEqual(v.doc["env"]["grad"]["a"], "#E6EEF3")                      # recuerda el último
        for _ in range(5):
            v.undo()
        self.assertEqual(v.doc["env"], before)


if __name__ == "__main__":
    unittest.main()

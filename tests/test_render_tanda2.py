"""RENDER, tanda 2 de las fichas 3D: a qué piezas da cada luz."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np  # noqa: E402
from PySide6.QtCore import QSize, Qt  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])
from render3d import lights as LT  # noqa: E402
from render3d import pbr  # noqa: E402
from render3d import scene as SC  # noqa: E402
from render3d import scene_doc as SD  # noqa: E402
from render3d import views as VW  # noqa: E402
from tests.test_render3d_viewer import ball  # noqa: E402
from tests.test_render_view import Base, model  # noqa: E402

OFF = pbr.SceneOffscreen()


def tearDownModule():
    OFF.close()


def two(rough=0.4) -> dict:
    """Dos bolas sobre un suelo, con un sol de frente y casi sin entorno."""
    sc = SC.new_scene()
    mat = SC.add_material(sc, SC.material(color="#606060", roughness=rough))
    floor = SC.add_material(sc, SC.material(color="#B0B0B0", roughness=0.9))
    for name, x in (("a", -70.0), ("b", 70.0)):
        m = np.eye(4)
        m[0, 3] = x
        SC.add_object(sc, {**ball(40, 32), "mat": mat}, name, m, oid=name)
    q = np.array([[-300, -40, -300], [300, -40, -300], [300, -40, 300], [-300, -40, 300]], float)
    SC.add_object(sc, SC.prim(q, np.array([[0, 2, 1], [0, 3, 2]]), np.tile([0.0, 1, 0], (4, 1)), np.zeros((4, 2)), floor), "suelo", oid="suelo")
    sc["lights"] = [SC.light("sun", id="sol", dir=[0.0, -1, -0.8], intensity=6)]
    sc["env"]["strength"] = 0.02
    return sc


@unittest.skipUnless(OFF.ok, "sin OpenGL 3.3")
class PorPieza(unittest.TestCase):
    def shot(self, sc) -> np.ndarray:
        c = VW.ViewCamera("persp")
        c.fit((np.array([-140.0, -40, -60]), np.array([140.0, 40, 60])), 2.0)
        c.pitch = 35
        im = OFF.render(sc, c, QSize(320, 160), opts={"grid": False}).convertToFormat(QImage.Format_RGBA8888)
        return np.frombuffer(im.constBits(), np.uint8).reshape(160, 320, 4)[..., :3].astype(int).copy()

    def changed(self, was, now):
        """La parte de la izquierda y de la derecha que cambia."""
        d = np.abs(now - was).max(-1) > 3
        return d[:, :160].mean(), d[:, 160:].mean()

    def test_each_thing_on_its_own(self):
        sc = two()
        was, li = self.shot(sc), sc["lights"][0]
        for what in SC.SKIP:
            LT.keep_off(li, "a", what)
            left, right = self.changed(was, self.shot(sc))
            self.assertGreater(left, 0.005, what)
            self.assertLess(right, 0.004, what)
            LT.keep_off(li, "a", what, False)
            self.assertNotIn("skip", li)
        np.testing.assert_array_equal(self.shot(sc), was)

    def test_what_each_one_takes_away(self):
        sc = two()
        was, li = self.shot(sc), sc["lights"][0]
        LT.keep_off(li, "a", "shine")
        now = self.shot(sc)
        self.assertTrue((now <= was + 1).all())                           # solo quita
        self.assertGreater(now[:, :160].max(), 60)                          # y le sigue dando
        LT.keep_off(li, "a", "shine", False)
        LT.keep_off(li, "a", "shadow")
        now = self.shot(sc)
        self.assertTrue((now >= was - 1).all())                           # donde había sombra, luz

    def test_a_group_takes_what_it_carries(self):
        sc = two()
        g = SC.add_node(sc, None, "Grupo")
        for n in sc["nodes"]:
            if n["name"] in "ab":
                n["parent"] = g
        LT.keep_off(sc["lights"][0], g, "light")
        self.assertEqual(SC.kept_off(sc, sc["lights"][0], "light"), {g, "a", "b"})


class Ventana(Base):
    def test_from_the_list(self):
        v = self.v
        v.import_file(self.path)

        if not v.doc["lights"]:
            v.add_light("area")
        li = v.doc["lights"][0]
        v.select("light", li["id"])
        ui, nid = v.ui, v.doc["nodes"][0]["id"]
        ui.show_tab("light")
        self.assertEqual(ui.l_parts.text(), "A qué piezas da: todas")
        ui.l_parts.click()
        t = ui.l_list
        t._hit(t.topLevelItem(0), 1)
        li = v.doc["lights"][0]
        self.assertEqual(li["skip"], {"light": [nid]})
        self.assertEqual(ui.l_parts.text(), "A qué piezas da: todas menos 1")
        self.assertFalse(t.topLevelItem(0).data(2, Qt.UserRole + 1))          # sin luz no hay brillo que quitar
        v.undo()
        self.assertNotIn("skip", v.doc["lights"][0])
        self.assertTrue(t.topLevelItem(0).data(1, Qt.UserRole))


class Documento(unittest.TestCase):
    def test_only_written_when_used_and_forgotten_with_the_piece(self):
        self.assertNotIn("skip", SC.light("sun"))
        self.assertNotIn("skip", SC.light("sun", skip={"light": [], "otra": ["x"]}))
        doc = SD.normalize({"nodes": [{"id": "n1", "name": "A"}, {"id": "n2", "name": "B"}],
                            "lights": [{"id": "l1", "type": "sun", "skip": {"light": ["n1", "nadie"], "shadow": ["n2"]}}]})
        self.assertEqual(doc["lights"][0]["skip"], {"light": ["n1"], "shadow": ["n2"]})
        SD.remove_nodes(doc, ["n2"])
        self.assertEqual(doc["lights"][0]["skip"], {"light": ["n1"]})
        SD.remove_nodes(doc, ["n1"])
        self.assertNotIn("skip", doc["lights"][0])


if __name__ == "__main__":
    unittest.main()

"""RENDER, tanda 3 de las fichas 3D: la toma por capas, el despiece y el corte, los acabados y el giro para la web."""
import os
import unittest

import numpy as np

from render3d import layers as LY
from render3d import queue as Q
from render3d import scene as SC
from render3d import shots as SH
from render3d import still as ST
from tests.test_render_tanda2 import OFF
from tests.test_render_view import Base

GL = unittest.skipUnless(OFF.ok, "sin OpenGL")


def run(sc, t):
    OFF.gl.make_current()
    try:
        return Q.KINDS[t["kind"]](Q.Run(OFF, sc, t, lambda: None, lambda _f: None, lambda _i: None))
    finally:
        OFF.gl.done()


@GL
class Capas(Base):
    def test_el_psd_trae_la_imagen_y_sus_piezas(self):
        from psd_tools import PSDImage
        v = self.v
        self.assertTrue(v.open_path(self.path))
        v.edit_shot(size=[240, 180])
        sc = v.sc
        t = Q.task(v.shot(), self.cfg, "draft", "psd", name="Capas")
        p = run(sc, t)
        self.assertTrue(p.endswith("Capas.psd"))
        d = PSDImage.open(p)
        self.assertEqual(d.size, (240, 180))
        by = {x.name: x for x in d.descendants()}
        self.assertEqual([x.name for x in d if x.visible], ["Imagen"])                         # todo lo demás, apagado
        for n in ("Bola", "Peana", "Entorno", "Profundidad (blanco, lo cercano)"):
            self.assertIn(n, by)
        t["format"] = "png"                                                                    # y la imagen es la de siempre
        from PIL import Image
        want = np.asarray(Image.open(run(sc, t)).convert("RGB")).astype(int)
        got = np.asarray(by["Imagen"].topil().convert("RGB")).astype(int)
        self.assertLessEqual(np.abs(want - got).max(), 1)
        a = {}                                                                                 # los recortes: donde está cada cosa, sin pisarse
        for n in ("Bola", "Peana"):
            c = Image.new("L", d.size)
            c.paste(by[n].topil().getchannel("A"), by[n].offset)
            a[n] = np.asarray(c).astype(int)
        self.assertGreater((a["Bola"] > 250).sum(), 200)
        self.assertLessEqual((a["Bola"] + a["Peana"]).max(), 258)
        ys = [np.average(np.arange(180), weights=a[n].sum(axis=1)) for n in ("Bola", "Peana")]
        self.assertLess(*ys)
        z = np.asarray(by["Profundidad (blanco, lo cercano)"].topil().convert("L"))
        self.assertGreater(z.max(), 150)
        self.assertLess(z[0, 0], 5)

    def test_despues_la_siguiente_imagen_es_la_normal(self):
        """Lo que se cambia para sacar las capas no se queda puesto."""
        v = self.v
        v.open_path(self.path)
        v.edit_shot(size=[160, 120])
        a = ST.render(OFF, v.sc, v.shot(), 6)
        run(v.sc, Q.task(v.shot(), self.cfg, "draft", "psd"))
        self.assertEqual(ST.render(OFF, v.sc, v.shot(), 6), a)

    def test_en_la_ventana(self):
        v = self.v
        v.open_path(self.path)
        self.assertGreaterEqual(v.ui.fmt.findData("psd"), 0)
        v.set_output(format="psd")
        self.assertEqual(v.ui.fmt.currentData(), "psd")
        v.edit_shot(size=[160, 120])
        v.set_output(quality="draft")
        self.assertTrue(v.render())
        self.wait(lambda: v.job().is_final)
        self.assertTrue(v.renders()[0]["path"].endswith(".psd"))
        from render_panels import thumb
        self.assertFalse(thumb(v.renders()[0]["path"], 100).isNull())


class Piezas(unittest.TestCase):
    def test_muchas_piezas_van_por_modelo(self):
        from tests.test_render3d_viewer import solid
        sc = SC.new_scene()
        top = SC.add_node(sc, None, "Motor")
        for k in range(LY.MOST + 5):
            SC.add_object(sc, solid(), f"t{k}", parent=top)
        self.assertEqual([n for n, _i in LY.objects(sc)], ["Motor"])


if __name__ == "__main__":
    unittest.main()

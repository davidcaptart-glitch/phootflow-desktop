"""Plantilla «Campeones»: fondo pintado, el equipo en su sitio y los colores del club. Sin fotos reales."""
import os
import unittest

import numpy as np

import tests._qt_env  # noqa: F401
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

import champions as CH


def _team(w=900, h=500):
    """Un «equipo» sintético: dos filas de rectángulos con hueco entre ellos y transparente alrededor."""
    a = np.zeros((h, w, 4), np.uint8)
    for k in range(5):
        a[60:420, 80 + k * 160:180 + k * 160] = (230, 190, 30, 255)
    for k in range(4):
        a[300:470, 150 + k * 160:250 + k * 160] = (40, 60, 200, 255)
    return a


class TestChampions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_paint(self):
        for kind in CH.KINDS:
            img = CH.paint(300, 300, kind)
            self.assertEqual(img.shape, (300, 300, 3))
            hz = int(CH.HORIZON * 300)
            self.assertGreater(img[hz + 40:].mean(), img[hz - 60:hz - 10].mean())   # suelo con luz, grada oscura
        a = CH.paint(200, 200, "basket", ["#FF0000", "#FFFFFF"])
        b = CH.paint(200, 200, "basket", ["#00FF00", "#FFFFFF"])
        self.assertFalse(np.array_equal(a, b))                                     # la zona pintada sigue al club

    def test_story_layout(self):
        self.assertLess(CH.layout(1080, 1920)[1], 0.82)        # los pies, fuera de la caja de responder
        self.assertEqual(CH.layout(1080, 1080), (CH.HORIZON, CH.FLOOR))

    def test_template_and_team(self):
        import tempfile
        import graphics_engine as G
        tmp = tempfile.mkdtemp()
        for name in ("Equipo de la temporada", "Equipo de la temporada 4:5", "Equipo de la temporada · historia",
                     "Equipo de la temporada · cartel A3", "Equipo de la temporada (fútbol)", "Campeones"):
            self.assertIn(name, G.TEMPLATES)
        d = G.design_from_preset(G.TEMPLATE_SIZE["Equipo de la temporada · historia"])
        G.apply_template(d, "Equipo de la temporada · historia")
        roles = [(e.get("champ") or {}).get("role") for e in d["elements"]]
        self.assertEqual(roles, ["bg", "shade", "word", "sub", "rule", "rule", "team", "crest", "tag", "year"])
        self.assertLess(roles.index("word"), roles.index("team"))                 # la palabra, detrás del equipo
        by = {r: e for r, e in zip(roles, d["elements"])}
        self.assertAlmostEqual(by["crest"]["x"], 55, delta=1)                     # lo aprobado en 1080 × 1920
        self.assertAlmostEqual(by["crest"]["y"], 95, delta=1)
        el = by["team"]
        floor = el["y"] + el["h"]
        under = CH.place_team(d, el, _team(), tmp)
        self.assertAlmostEqual(el["y"] + el["h"] * CH.feet_line(CH.trim(_team())[..., 3]), floor, delta=1.0)
        self.assertEqual([u["champ"]["role"] for u in under], ["shadow", "reflection"])
        self.assertTrue(all(os.path.exists(u["path"]) for u in under))
        self.assertIn("bright", el.get("adj", {}))
        bg = d["elements"][0]
        old = bg["path"]
        self.assertTrue(CH.recolor(d, ["#C8102E", "#FFFFFF"]))
        self.assertNotEqual(bg["path"], old)
        tag = next(e for e in d["elements"] if (e.get("champ") or {}).get("role") == "tag")
        self.assertEqual(tag["fill"], "#C8102E")

    def test_shadow_under_feet(self):
        sh = CH.contact_shadow(_team()[..., 3])
        self.assertEqual(sh.shape[2], 4)
        col = sh[..., 3].max(0).astype(float)
        self.assertGreater(col[200], col[10])                    # bajo los pies, no en el aire de los lados
        mid = col[80:820]
        self.assertGreater(mid.max() - mid.min(), 20)            # nace de cada par de pies: no es una raya recta
        self.assertLess(col[0], col.max() * 0.5)                 # y se difumina en los extremos



class TestWideGround(unittest.TestCase):
    def test_seated_and_standing_get_contact_shadow_and_edge_from_inside(self):
        import champions as CH
        a = np.zeros((1000, 900, 4), np.uint8)
        a[100:980, 100:250] = (40, 60, 160, 255)                 # de pie: pies abajo del todo
        a[400:800, 500:700] = (40, 60, 160, 255)                 # sentado: apoya más arriba (en el banco)
        a[975:980, 100:250, :3] = (220, 170, 60)                  # filo del parqué en el borde de los pies
        a[975:980, 100:250, 3] = 140
        sh, kh, p = CH.ground_shadow(a[..., 3])
        self.assertGreater(kh, 1.0)
        self.assertGreater(sh[985, 175 + p, 3], 120)              # bajo los zapatos
        self.assertGreater(sh[805, 600 + p, 3], 120)              # bajo quien se sienta: no flota
        self.assertLess(sh[300, 400 + p, 3], 30)                   # lejos de todo, nada
        rf, kr, q = CH.column_reflection(a)
        self.assertGreater(rf[990, 175 + q, 3], 0)
        a[100:980, 0:250] = (40, 60, 160, 255)                     # alguien pegado al lado de la caja
        for img in (CH.ground_shadow(a[..., 3])[0], CH.column_reflection(a)[0]):
            b = img[..., 3]
            self.assertEqual(int(max(b[0].max(), b[-1].max(), b[:, 0].max(), b[:, -1].max())), 0)   # sin corte
        e = CH.edge_from_inside(a)
        self.assertLess(int(e[977, 175, 0]), 150)                  # el filo ya no es amarillo: es el de dentro


class Miniaturas(unittest.TestCase):
    app = QApplication.instance() or QApplication([])


    def test_the_ready_ones_are_up_to_date(self):
        """Las de «Equipo de la temporada» vienen hechas: si cambia la plantilla, `python tools/captura_plantillas.py miniaturas`."""
        import graphics_engine as G
        import graphics_home as GH
        names = [n for n in G.TEMPLATES if n.startswith("Equipo de la temporada")]
        self.assertGreaterEqual(len(names), 7)

        def grey(q):
            q = q.scaled(64, 64).convertToFormat(QImage.Format_RGB32)
            return np.frombuffer(bytes(q.constBits()), np.uint8).reshape(64, 64, 4)[..., :3].astype(float)
        for n in names:
            self.assertTrue(os.path.isfile(GH._ready_thumb(n)), n)
            got = GH.template_thumb(n, 190)
            self.assertEqual(max(got.width(), got.height()), 190)
            self.assertLess(abs(grey(got) - grey(GH.template_thumb(n, 190, True))).mean(), 6, n)

    def test_small_does_not_stay(self):
        import champions as CH
        with self.assertRaises(ValueError), CH.small(300):
            self.assertEqual(CH._LONG[0], 300)
            raise ValueError
        self.assertEqual(CH._LONG[0], CH.SIDE)

if __name__ == "__main__":
    unittest.main()

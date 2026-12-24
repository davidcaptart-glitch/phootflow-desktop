"""Motor común de «Grabar y relieve»: textos y dibujos a contornos (D-386, D-392)."""
import math
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"))
from PySide6.QtGui import QPainterPath  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import relief_art as RA  # noqa: E402

APP = QApplication.instance() or QApplication([])


def lines(*ls, width=2.0, size=100.0, **how):
    """Dibujo de líneas dado en mm para un ancho de 100."""
    return {"kind": "drawing", "size": size, "line": {"width": width, **how},
            "lines": [{"closed": c, "segs": [[[x / 100 for x in a], [x / 100 for x in b]] for a, b in zip(p, p[1:] + (p[:1] if c else []))]} for p, c in ls]}


class Texto(unittest.TestCase):
    def test_alto_centro_y_huecos(self):
        r = RA.regions(RA.text("HO8", 15))
        self.assertAlmostEqual(RA.size(RA.regions(RA.text("H", 15)))[1], 15, 2)
        self.assertEqual(sorted(len(x["holes"]) for x in r), [0, 1, 2])
        b = RA._path([x["outer"] for x in r]).boundingRect()
        self.assertAlmostEqual(b.center().x(), 0, 5)
        self.assertAlmostEqual(b.center().y(), 0, 5)
        for x in r:
            self.assertGreater(RA._area(x["outer"]), 0)
            self.assertTrue(all(RA._area(h) < 0 for h in x["holes"]))

    def test_del_derecho(self):
        """La y va hacia arriba: en una L, el pie queda abajo."""
        p = RA.points(RA.regions(RA.text("L", 10))[0]["outer"])
        self.assertGreater(p[p[:, 1] < -3].max(0)[0], p[p[:, 1] > 0].max(0)[0] + 1)

    def test_vacio_y_medidas_malas(self):
        for a in ({"kind": "text", "text": " "}, {"kind": "text", "text": "A", "size": 0}, {"kind": "text", "text": "A", "size": float("nan")}, {"kind": "x"}):
            with self.assertRaises(ValueError):
                RA.regions(a)

    def test_trazo(self):
        fino, gordo = (RA.stroke(RA.regions(RA.text("I", 20, weight=w))) for w in (400, 900))
        self.assertLess(fino, gordo)
        a = RA.text("Taller", 3, weight=400)
        w = RA.stroke(RA.regions(a))
        b = RA.widen(a, w * 1.8)
        self.assertGreaterEqual(RA.stroke(RA.regions(b)), w * 1.8 * 0.95)


class Lineas(unittest.TestCase):
    BAR = ([[-50, 0], [50, 0]], False)
    BOX = ([[-50, -20], [50, -20], [50, 20], [-50, 20]], True)

    def area(self, *ls, **k):
        return RA.area(RA.regions(lines(*ls, **k)))

    def test_abierta(self):
        self.assertAlmostEqual(self.area(self.BAR, ends="flat"), 200, delta=0.5)
        self.assertAlmostEqual(self.area(self.BAR), 200 + math.pi, delta=0.5)
        for way in ("left", "right"):
            self.assertAlmostEqual(self.area(self.BAR, ends="flat", open=way), 200, delta=0.5)

    def test_cada_lado_es_su_lado(self):
        for way, y in (("left", 1), ("right", -1)):
            bar = QPainterPath()
            bar.lineTo(100, 0)
            p = RA._one_side(bar, 2, 1.0 if way == "left" else -1.0, False).boundingRect()
            self.assertAlmostEqual(p.center().y(), y, 3)

    def test_cerrada(self):
        self.assertAlmostEqual(self.area(self.BOX, closed="in", ends="flat"), 4000 - 96 * 36, delta=2)
        self.assertAlmostEqual(self.area(self.BOX, closed="out", ends="flat"), 104 * 44 - 4000, delta=2)
        self.assertAlmostEqual(self.area(self.BOX, closed="center", ends="flat"), 102 * 42 - 98 * 38, delta=2)
        self.assertEqual(len(RA.regions(lines(self.BOX))[0]["holes"]), 1)

    def test_grosor_medido(self):
        for w in (0.5, 2.0, 6.0):
            self.assertAlmostEqual(RA.stroke(RA.regions(lines(self.BAR, width=w))), w, delta=0.12 * w)

    def test_dos_que_se_juntan(self):
        two = [([[-50, 0], [50, 0]], False), ([[-50, 3], [50, 3]], False)]
        self.assertIsNone(RA.touch(lines(*two, width=2)))
        self.assertAlmostEqual(RA.touch(lines(*two, width=4)), 2.8, delta=0.15)


class Traer(unittest.TestCase):
    def svg(self, body):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = os.path.join(d.name, "Montaña.svg")
        with open(p, "w", encoding="utf-8") as f:
            f.write(f'<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="50mm" viewBox="0 0 100 50">{body}</svg>')
        return p

    def test_rellenos_y_lineas(self):
        art, said = RA.load(self.svg('<rect x="0" y="0" width="100" height="50" fill="#000"/><circle cx="50" cy="25" r="10" fill="#fff"/>'))
        self.assertEqual((art["name"], said, art["lines"]), ("Montaña", [], []))
        self.assertAlmostEqual(art["size"], 100, 1)
        r = RA.regions(art)
        self.assertEqual((len(r), len(r[0]["holes"])), (1, 1))
        self.assertAlmostEqual(RA.area(r), 5000 - math.pi * 100, delta=5)
        art, _ = RA.load(self.svg('<path d="M10 40 L50 10 L90 40" fill="none" stroke="#000"/><circle cx="20" cy="10" r="5" fill="none" stroke="#000"/>'))
        self.assertEqual([x["closed"] for x in art["lines"]], [False, True])
        art["line"]["width"] = 2
        self.assertEqual(len(RA.regions(art)), 2)

    def test_nada_que_grabar(self):
        with self.assertRaises(ValueError):
            RA.load(self.svg(""))
        with self.assertRaises(ValueError):
            RA.load("foto.jpg")

    def test_dibujo_de_vector(self):
        import vector_model as VM
        d = VM.new_document()
        lay = VM.out_layers(d)[0]
        lay["children"].append(VM.rect(0, 0, 96, 48))
        lay["children"][-1]["style"].update(fill="#112233", stroke=None)
        art, _ = RA.from_doc(d)
        self.assertAlmostEqual(art["size"], 25.4, 2)
        self.assertAlmostEqual(RA.size(RA.regions(art))[1], 12.7, 2)


if __name__ == "__main__":
    unittest.main()

"""Cartel plano → diseño (D-510): el motor, con un cartel dibujado aquí y un lector de mentira; con el de Windows, si está."""
import os
import subprocess
import sys
import tempfile
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402
from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])
import flat_fonts as FF  # noqa: E402
import flat_poster as F  # noqa: E402
import flat_reader as R  # noqa: E402
import graphics_engine as G  # noqa: E402

W, H = 1000, 1250
TEXTS = (("NUEVO EN LA BARRA", "Poppins", 38, 60, 60, "#3A1233"), ("Sol de tarde", "Pacifico", 120, 60, 120, "#3A1233"),
         ("Ron blanco\nMaracuyá\nHierbabuena", "Poppins", 44, 560, 440, "#3A1233"), ("8,50 €", "Oswald", 110, 560, 850, "#3A1233"),
         ("Del 1 de junio hasta\nque se acabe la fruta", "Poppins", 34, 560, 1040, "#3A1233"))


def poster(only=None) -> np.ndarray:
    d = G.new_design(W, H, "px", bg="#FF8A5B")
    d["elements"].append(G.shape_el(d, "rect", x=0, y=720, w=W, h=530, fill="#FFE0BF"))
    d["elements"].append(G.shape_el(d, "ellipse", x=90, y=430, w=330, h=600, fill="#E8344E"))
    for i, (t, f, size, x, y, c) in enumerate(TEXTS if only is None else only):
        d["elements"].append(G.text_el(d, t, font=f, size=size, color=c, align="left", x=x, y=y, w=900, bold=False))
    q = G.render_image(d, G.ImageCache(), 1.0, True).convertToFormat(QImage.Format_RGB32)
    return np.frombuffer(q.constBits(), np.uint8).reshape(q.height(), q.bytesPerLine() // 4, 4)[:, :q.width(), :3].copy()


def words(k=1.0, change=()):
    """Lo que leería un lector perfecto, con los cambios que se le pidan."""
    change, out = dict(change), []
    for t, f, size, x, y, _c in TEXTS:
        el = G.text_el(G.new_design(W, H), t, font=f, size=size, align="left", x=x, y=y, w=900, bold=False)
        lays, _h = G._text_layout(el)
        for lay in lays:
            for i in range(lay.lineCount()):
                ln, row = lay.lineAt(i), []
                s = lay.text()[ln.textStart():ln.textStart() + ln.textLength()]
                at = 0
                for w in s.split():
                    a = s.index(w, at)
                    at = a + len(w)
                    x0, x1 = (ln.cursorToX(ln.textStart() + v)[0] for v in (a, at))
                    y0 = y + ln.y() + ln.ascent() - size * .78
                    row.append(R.Word(change.get(w, w), ((x + x0) * k, y0 * k, (x1 - x0) * k, size * .82 * k)))
                out.append(row)
    return out


class Fake:
    """Da una lectura a la primera vez y otra a la segunda; la tercera (la imagen forzada), vacía."""

    def __init__(self, first=(), second=(), why=""):
        self.first, self.second, self.n, self._why = first, second, 0, why

    def why(self):
        return self._why

    def read(self, im):
        self.n += 1
        if self.n > 2:
            return R.Read()
        return R.Read(words(im.shape[1] / W, self.first if self.n == 1 else self.second))


class Reglas(unittest.TestCase):
    def test_rules(self):
        for text, want in (("8,50 e", ("e", "€")), ("35 C, diez plazas", ("C", "€")), ("Del I de junio", ("I", "1")), ("del l al 7 de mayo", ("l", "1")),
                           ("20:OO", ("20:OO", "20:00")), ("Todo 10 que buscas", ("10", "lo")), ("El blanco se 10 dejamos", ("10", "lo")), ("El primer café 10 ponemos nosotros", ("10", "lo")), ("agtün04", ("agtün04", "")), ("/iótaciac", ("/iótaciac", "")), ("'ROSA o azul?", ("'", "¿")), ("Equipos de 3 0 4", ("0", "o")),
                           ("mirtotr,cs", ("mirtotr,cs", "")), ("galle|as", ("galle|as", ""))):
            got = F.rules(text)
            self.assertEqual([(text[d.a:d.b], d.hint) for d in got], [want], text)

    def test_good_texts_are_left_alone(self):
        for t in ("8,50 €", "Sábado 9 de mayo, 11:30", "Sub-14, sub-18 y absoluta", "250 g · Mejor antes de 03/28", "ana@ejemplo.com · 600 000 000", "#17483F",
                  "300 ml", "Entrada 3€ y 2x1", "Estudio Alba, calle Luna 12", "10 años", "Plazas para 10 niños, de 10 a 12", "fotosdevera.example/vera"):
            self.assertEqual(F.rules(t), [], t)

    def test_retext(self):
        p = F.Piece("8,50 e y Del I de junio", 0, 0, 10, 10)
        p.doubts = F.rules(p.text)
        self.assertEqual(len(p.doubts), 2)
        F.take_hint(p, p.doubts[0])
        self.assertEqual(p.text, "8,50 € y Del I de junio")
        self.assertEqual([p.text[d.a:d.b] for d in p.doubts], ["I"])
        F.retext(p, "Hoy, 8,50 € y Del I de junio")                         # escribir delante no mueve la duda de sitio
        self.assertEqual([p.text[d.a:d.b] for d in p.doubts], ["I"])
        F.retext(p, p.text.replace("Del I", "Del 1"))
        self.assertFalse(p.pending())

    def test_stays(self):
        p = F.Piece("y..oo", 0, 0, 10, 10, doubts=[F.Doubt(0, 5, F.ONCE)], ghost=True)
        self.assertTrue(p.stays() and p.pending())                         # un dibujo que parecía letra no se toca si nadie lo mira
        p.seen = True
        self.assertFalse(p.stays() or p.pending())
        self.assertTrue(F.Piece("  ", 0, 0, 1, 1).stays())
        self.assertTrue(F.Piece("Hola", 0, 0, 1, 1, keep=True).stays())


class Leer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.im = poster()
        cls.fams = [f for f in FF.families()]

    def read(self, first=(), second=()):
        return F.read_poster(self.im, Fake(first, second))

    def test_pieces(self):
        before = self.im.copy()
        im, ps, turned = self.read()
        self.assertEqual(turned, 0)
        self.assertEqual(sorted(p.text for p in ps), sorted(t[0] for t in TEXTS))
        self.assertFalse(any(p.pending() for p in ps))
        self.assertTrue(all(F._far(p.color, "#3A1233") < 12 for p in ps), [p.color for p in ps])
        self.assertTrue((self.im == before).all())

    def test_the_euro_nobody_read(self):
        """El lector se deja el «€» suelto: se ve que falta un signo del color y del alto de la cifra, y se pregunta."""
        rd = Fake()
        read = rd.read

        def blind(im):
            r = read(im)
            r.lines = [[w for w in ln if w.text != "€"] for ln in r.lines]
            return r
        rd.read = blind
        _im, ps, _t = F.read_poster(self.im, rd)
        p = next(p for p in ps if p.text.startswith("8,50"))
        self.assertEqual((p.text, [(p.text[d.a:d.b], d.why) for d in p.doubts]), ("8,50 €", [("€", F.PRICE)]))
        back, _n = F.clean(self.im, ps, ai=False)
        self.assertLessEqual(int(np.abs(back.astype(int) - poster(only=())).max()), 2)

    def test_two_readings_disagree(self):
        _im, ps, _t = self.read(second=(("tarde", "tardo"), ("€", "e")))
        p = next(p for p in ps if p.text.startswith("Sol"))
        self.assertEqual([(p.text[d.a:d.b], d.why, d.hint) for d in p.doubts], [("tarde", F.TWICE, "tardo")])
        self.assertTrue(p.pending() and not p.stays())
        self.assertEqual(sum(p.pending() for p in ps), 2)

    def test_the_font_is_among_the_three(self):
        _im, ps, _t = self.read()
        by = {t[0]: t[1] for t in TEXTS}
        for p in ps:
            got = [f for f, _b, _i in FF.rank(self.im, p, self.fams)]
            self.assertEqual(len(got), 3)
            self.assertIn(by[p.text], got)

    def test_the_design_looks_like_the_poster(self):
        im, ps, _t = self.read()
        for p in ps:
            p.fonts = FF.rank(im, p, self.fams)
        back, simple = F.clean(im, ps, ai=False)
        self.assertEqual(simple, 0)                                        # todo liso: exacto, sin rellenos
        self.assertLessEqual(int(np.abs(back.astype(int) - poster(only=())).max()), 2)
        with tempfile.TemporaryDirectory() as tmp:
            path = F.save_back(back, tmp)
            d = F.build(path, (W, H), [], "Sol de tarde")
            d["elements"] += [FF.element(d, p) for p in ps]
            self.assertEqual((d["w"], d["h"], d["name"]), (W, H, "Sol de tarde"))
            self.assertTrue(d["elements"][0]["locked"])
            for e, p in zip(d["elements"][1:], ps):
                self.assertEqual((e["type"], e["text"]), ("text", p.text))
                b = G.text_outline(e).boundingRect().translated(e["x"], e["y"])
                want = QRectF(p.cx - p.w / 2, p.cy - p.h / 2, p.w, p.h)
                self.assertLess(abs(b.left() - want.left()), .12 * p.h + 4, p.text)
                self.assertLess(abs(b.center().y() - want.center().y()), 3, p.text)
                self.assertLess(abs(b.height() / want.height() - 1), .12, p.text)

    def test_kept_in_the_image(self):
        im, ps, _t = self.read()
        p = next(p for p in ps if p.text == "NUEVO EN LA BARRA")
        p.keep = True
        back, _n = F.clean(im, ps, ai=False)
        q = p.corners().astype(int)
        self.assertTrue((back[q[0][1]:q[2][1], q[0][0]:q[2][0]] == im[q[0][1]:q[2][1], q[0][0]:q[2][0]]).all())

    def test_a_drawing_beside_the_text_survives(self):
        """La letra monta sobre un círculo grande: se quita la letra y el círculo sigue."""
        im = np.full((500, 900, 3), 240, np.uint8)
        cv2.circle(im, (720, 250), 220, (30, 120, 250), -1)
        clean = im.copy()
        cv2.putText(im, "3x3", (150, 330), cv2.FONT_HERSHEY_DUPLEX, 7, (180, 50, 30), 22, cv2.LINE_AA)
        p = F.Piece("3x3", 370, 250, 460, 190, rows=[(0, 0, 460, 190)])
        back, _n = F.clean(im, [p], ai=False)
        self.assertLess(np.abs(back.astype(int) - clean)[:, 620:].mean(), 1.0)
        self.assertGreater((np.abs(back.astype(int) - clean).max(2) < 40).mean(), .985)

    def test_cancel(self):
        with self.assertRaises(F.Cancelled):
            F.read_poster(self.im, Fake(), cancelled=lambda: True)

    def test_by_hand(self):
        p = F.hand_piece(self.im, (40, 110, 900, 320), Fake(why=R.MAC))
        self.assertEqual((p.text, p.pending(), p.stays(), p.hand), ("", True, True, True))
        self.assertEqual(len(p.rows), 1)
        F.retext(p, "Sol de tarde")
        self.assertFalse(p.stays())
        self.assertIn("Pacifico", [f for f, _b, _i in FF.rank(self.im, p, self.fams)])
        p = F.hand_piece(self.im, (550, 430, 900, 645))                     # tres líneas que casi se tocan: el tamaño sale del ancho
        F.retext(p, "Ron blanco\nMaracuyá\nHierbabuena")
        p.fonts = [("Poppins", False, False)]
        self.assertLess(abs(FF.element(G.new_design(W, H), p)["size"] - 44), 2.5)
        self.assertIsNone(F.hand_piece(self.im, (10, 10, 12, 400)))


class Foto(unittest.TestCase):
    def shot(self):
        im = poster()
        wall = np.full((1500, 1400, 3), (150, 140, 128), np.uint8)
        q = np.float32([[260, 180], [1120, 260], [1080, 1290], [220, 1380]])
        M = cv2.getPerspectiveTransform(np.float32([[0, 0], [W, 0], [W, H], [0, H]]), q)
        a = cv2.warpPerspective(im, M, (1400, 1500), flags=cv2.INTER_AREA)
        m = cv2.warpPerspective(np.full(im.shape[:2], 255, np.uint8), M, (1400, 1500))
        wall[m > 127] = a[m > 127]
        return cv2.GaussianBlur(wall, (0, 0), 1), q

    def test_corners(self):
        im, q = self.shot()
        got = F.guess_corners(im)
        self.assertIsNotNone(got)
        self.assertLess(np.abs(got - q).max(), 14)
        up = F.straighten(im, q)
        k = cv2.resize(poster(), up.shape[1::-1], interpolation=cv2.INTER_AREA)
        self.assertLess(np.abs(up.astype(int) - k).mean(), 6)
        self.assertLess(np.abs(F.order(q[[2, 0, 3, 1]]) - q).max(), .01)

    def test_a_poster_is_not_a_photo(self):
        self.assertIsNone(F.guess_corners(poster()))
        im = np.full((900, 700, 3), 230, np.uint8)
        cv2.rectangle(im, (90, 90), (610, 800), (60, 60, 200), -1)          # un recuadro derecho es parte del dibujo
        self.assertIsNone(F.guess_corners(im))
        im = np.full((900, 700, 3), 230, np.uint8)                          # ni un letrero de esquinas redondas
        cv2.rectangle(im, (90, 200), (610, 600), (60, 60, 200), -1)
        cv2.rectangle(im, (90, 200), (610, 600), (60, 60, 200), 60, cv2.LINE_AA)
        self.assertIsNone(F.guess_corners(im))

    def test_turned_piece(self):
        p = F.Piece("x", 300, 200, 100, 40, rot=90)
        q = p.corners()
        self.assertTrue(np.allclose(sorted(q[:, 0]), [280, 280, 320, 320], atol=.01) and np.allclose(sorted(q[:, 1]), [150, 150, 250, 250], atol=.01))
        el = FF.element(G.new_design(600, 400), F.Piece("Hola", 300, 200, 200, 80, rot=30, rows=[(0, 0, 200, 80)], fonts=[("Poppins", False, False)]))
        self.assertEqual(el["rot"], 30)

    def test_open_never_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = os.path.join(tmp, "ñ cartel.png")
            cv2.imencode(".png", np.dstack([poster(), np.full((H, W), 255, np.uint8)]))[1].tofile(f)
            was = os.stat(f).st_mtime_ns, np.fromfile(f, np.uint8).tobytes()
            im, camera = F.open_image(f)
            self.assertEqual((im.shape, camera), ((H, W, 3), False))
            self.assertEqual((os.stat(f).st_mtime_ns, np.fromfile(f, np.uint8).tobytes()), was)
            self.assertEqual(os.listdir(tmp), ["ñ cartel.png"])


class Puerta(unittest.TestCase):
    def tearDown(self):
        R.use(None)

    def test_on_a_mac(self):
        """En un Mac nada falla: no hay lector, se dice y se marca a mano."""
        code = "import sys; sys.platform='darwin'; import flat_reader as R, numpy as np; r=R.reader(); print(r.why(), r.read(np.zeros((9,9,3),np.uint8)).lines, 'winrt' in sys.modules)"
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.assertEqual(out.stdout.strip(), "mac [] False", out.stderr)
        R.use(R.NoReader(R.MAC))
        self.assertIn("Mac", R.why_text())
        self.assertIn("a mano", R.why_text())
        R.use(R.NoReader(R.NO_SPANISH))
        self.assertIn("español", R.why_text())

    def test_without_the_packages(self):
        r = R.WindowsReader()
        keep = {k: sys.modules.get(k) for k in ("winrt.windows.media.ocr", "winrt.windows.globalization")}
        try:
            for k in keep:
                sys.modules[k] = None
            self.assertEqual((r.why(), r.read(np.zeros((9, 9, 3), np.uint8)).lines), (R.MISSING, []))
        finally:
            for k, v in keep.items():
                sys.modules.pop(k) if v is None else sys.modules.__setitem__(k, v)

    def test_is_it_a_poster(self):
        self.assertTrue(F.looks_flat(poster(), Fake()))
        self.assertFalse(F.looks_flat(poster(), Fake(why=R.MAC)))
        shirt = Fake()
        shirt.read = lambda im: R.Read([[R.Word("7", (400, 400, 60, 90))], [R.Word("Bar", (20, 20, 50, 16))]])
        self.assertFalse(F.looks_flat(poster(), shirt))

    @unittest.skipIf(R.reader().why(), "sin el lector de Windows en español")
    def test_the_real_one(self):
        _im, ps, turned = F.read_poster(poster(), R.reader())
        text = " ".join(p.text for p in ps).replace("\n", " ")
        for w in ("NUEVO", "blanco", "junio", "fruta"):
            self.assertIn(w, text)
        _im, ps, turned = F.read_poster(cv2.rotate(poster(), cv2.ROTATE_90_CLOCKWISE), R.reader())
        self.assertEqual(turned, -90)
        self.assertIn("junio", " ".join(p.text for p in ps))


if __name__ == "__main__":
    unittest.main()

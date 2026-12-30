"""El lector de DWG, con dibujos inventados (`dwg_maker`): lo mismo que da el DXF, en cada versión, y lo que se
rechaza. La comprobación con dibujos reales de licencia libre se hace fuera del repositorio."""
import math
import os
import random
import struct
import tempfile
import unittest

from sketch2d import dwg as W
from sketch2d import dxf as D
from sketch2d import geom as GE
from tests.dwg_maker import Dwg

ALL = (2000, 2004, 2007, 2010, 2013, 2018)


def of(sk, kind):
    return [e for e in sk["entities"] if e["type"] == kind]


class DwgTest(unittest.TestCase):
    def sample(self, v, units=4):
        d = Dwg(v, units)
        d.line((0.0, 0.0), (100.0, 0.0), "Corte ñ")
        d.line((100.0, 0.0), (100.0, 50.0), line=3)                    # con su tipo de línea detrás de la capa
        d.circle((30.0, 20.0), 5.5, "Taladros")
        d.arc((0.0, 0.0), 10.0, 350.0, 80.0)
        d.poly([(0.0, 0.0), (10.0, 0.0), (10.0, 10.0)], (0.0, 1.0, 0.0), closed=True)
        d.old_poly([(0.0, 0.0), (4.0, 0.0), (4.0, 4.0)], (0.0, 0.5, 0.0))
        d.ellipse((1.0, 2.0), (20.0, 0.0), 0.5)
        d.dim((0.0, 0.0), (100.0, 0.0), (0.0, -10.0), 100.0, "<> mm")
        d.other()
        return d

    def test_every_version_gives_the_same_drawing(self):
        for v in ALL:
            with self.subTest(v):
                sk, rep = W.parse(self.sample(v).data())
                self.assertEqual((rep["units"], rep["version"], rep["needs_units"]), ("mm", v, False))
                self.assertEqual({k: len(of(sk, k)) for k in ("line", "circle", "arc", "ellipse")},
                                 {"line": 5, "circle": 1, "arc": 3, "ellipse": 1})
                self.assertEqual({e["layer"] for e in sk["entities"] if e.get("layer")}, {"0", "Corte ñ", "Taladros"})
                self.assertEqual(of(sk, "circle")[0]["r"], 5.5)
                self.assertAlmostEqual(GE.curve(sk, of(sk, "arc")[0]).sweep, math.radians(90))
                self.assertEqual(rep["skipped"], {"TOLERANCE": 1})
                self.assertEqual([(q["type"], q["value"], q["text"]) for q in sk["dims"]], [("linear", 100.0, "<> mm")])

    def test_blocks_grids_and_the_paper(self):
        for v in ALL:
            with self.subTest(v):
                d = Dwg(v)
                d.where = d.block("Tornillo", (1.0, 1.0))
                d.circle((1.0, 1.0), 2.0)
                d.where = "*Paper_Space"
                d.line((0.0, 0.0), (1.0, 1.0))
                d.where = "*Model_Space"
                d.insert("Tornillo", (10.0, 0.0), (2.0, 2.0), 90.0)
                d.insert("Tornillo", (0.0, 0.0), ang=90.0, grid=(3, 2, 10.0, 20.0))
                sk, rep = W.parse(d.data())
                got = {(round(c.c[0], 6) + 0.0, round(c.c[1], 6) + 0.0, c.r) for c in
                       (GE.curve(sk, e) for e in of(sk, "circle"))}
                grid = {(-20.0 * r + 0.0, 10.0 * c, 2.0) for r in range(2) for c in range(3)}
                self.assertEqual(got, grid | {(10.0, 0.0, 4.0)})
                self.assertEqual(rep["inserts"], 7)
                self.assertFalse(of(sk, "line"))
                self.assertTrue(any("1 elementos en las presentaciones" in n for n in rep["notes"]))

    def cards(self, d):
        dr = W._Drawing(W._File(d.data()))
        blocks, model, bad, _ = dr.cards()
        self.assertEqual((bad, dr.cut), ({}, False))
        return dr, blocks, model

    def close(self, tags, want):
        got = dict(tags)
        for k, x in want.items():
            if isinstance(x, float):
                self.assertAlmostEqual(got[k], x)
            else:
                self.assertEqual(got.get(k), x, k)

    def test_texts_and_their_letters(self):
        for v in ALL:
            with self.subTest(v):
                d = Dwg(v)
                d.style("Rótulo", "arialbd.ttf", "Arial", 0x2000022)
                d.text("Ø 12 año", (1.0, 2.0), 3.5)
                d.text("a^b", (1.0, 2.0), 5.0, 30.0, (4.0, 2.0), (4, 2), 0.8, 15.0, 2, "Rótulo", "Textos")
                d.mtext("{\\H2x;Uno}\\Pdos", (5.0, 6.0), 2.5, 40.0, 5, (0.0, 1.0), 1.5, "Rótulo")
                dr, _, m = self.cards(d)
                self.assertEqual([c[0] for c in m], ["TEXT", "TEXT", "MTEXT"])
                self.close(m[0][1], {1: "Ø 12 año", 10: 1.0, 20: 2.0, 40: 3.5, 7: "Standard", 230: 1.0, 8: "0"})
                self.assertFalse({11, 21, 41, 50, 51, 71, 72, 73} & {c for c, _ in m[0][1]})
                self.close(m[1][1], {1: "a^ b", 11: 4.0, 21: 2.0, 40: 5.0, 41: 0.8, 50: 30.0, 51: 15.0, 71: 2, 72: 4, 73: 2,
                                     7: "Rótulo", 8: "Textos"})
                self.close(m[2][1], {1: "{\\H2x;Uno}\\Pdos", 10: 5.0, 20: 6.0, 40: 2.5, 41: 40.0, 71: 5, 11: 0.0, 21: 1.0,
                                     44: 1.5, 7: "Rótulo"})
                self.assertEqual(dr.styles, {"STANDARD": {"file": "arial.ttf", "family": "Arial", "bold": False, "italic": False},
                                             "RÓTULO": {"file": "arialbd.ttf", "family": "Arial", "bold": True, "italic": False}})
                self.assertEqual(W.parse(d.data())[1]["styles"], dr.styles)

    def test_the_title_block_data_go_next_to_their_insert(self):
        for v in ALL:
            with self.subTest(v):
                d = Dwg(v)
                d.where = d.block("Cajetín")
                d.line((0.0, 0.0), (1.0, 0.0))
                d.where = "*Model_Space"
                d.insert("Cajetín", (10.0, 0.0), data=[("TITULO", "Placa", (11.0, 1.0), 4.0), ("REV", "B", (12.0, 1.0), 2.0),
                                                       ("OCULTO", "x", (0.0, 0.0), 2.0, True)])
                d.insert("Cajetín", (50.0, 0.0))
                _, _, m = self.cards(d)
                self.assertEqual([c[0] for c in m], ["INSERT", "ATTRIB", "ATTRIB", "ATTRIB", "INSERT"])
                self.close(m[1][1], {1: "Placa", 2: "TITULO", 10: 11.0, 20: 1.0, 40: 4.0, 70: 0, 7: "Standard"})
                self.assertEqual([dict(c[1])[70] for c in m[1:4]], [0, 0, 1])

    def test_arrows_with_a_note(self):
        for v in ALL:
            with self.subTest(v):
                d = Dwg(v)
                d.leader([(0.0, 0.0), (30.0, 30.0)])                    # llega inclinada: con su tramo recto junto al texto
                d.leader([(0.0, 0.0), (-30.0, 30.0)], back=True)
                d.leader([(0.0, 0.0), (30.0, 30.0), (60.0, 30.0)], tip=False)
                d.leader([(0.0, 0.0), (30.0, 30.0)], note=3)
                dr, _, m = self.cards(d)
                pts = [list(zip([x for c, x in t if c == 10], [x for c, x in t if c == 20])) for _, t, _ in m]
                self.assertEqual(pts, [[(0.0, 0.0), (27.0, 30.0), (30.0, 30.0)], [(0.0, 0.0), (-27.0, 30.0), (-30.0, 30.0)],
                                       [(0.0, 0.0), (30.0, 30.0), (60.0, 30.0)], [(0.0, 0.0), (30.0, 30.0)]])
                self.assertEqual([dict(c[1])[71] for c in m], [1, 1, 0, 1])
                self.assertEqual([dict(c[1])[3] for c in m], ["ISO-25"] * 4)
                self.assertEqual(dr.arrows(), {"ISO-25": 3.0, "": 2.5})

    def test_arrows_with_several_lines(self):
        for v in ALL:
            with self.subTest(v):
                d = Dwg(v)
                d.multileader("Taladro\\PØ 5", (50.0, 32.0), 3.5, [[(0.0, 0.0)], [(5.0, 0.0), (10.0, 9.0)]], (40.0, 30.0))
                dr = W._Drawing(W._File(d.data()))
                dr.classes = {500: "MULTILEADER"}
                _, m, bad, _ = dr.cards()
                self.assertEqual(bad, {})
                t = m[0][1]
                self.close(t[:[c for c, _ in t].index(302)], {41: 3.5, 140: 4.0, 304: "Taladro\\PØ 5", 12: 50.0, 22: 32.0, 13: 1.0, 43: 50.0, 171: 1})
                self.assertEqual(t[[c for c, _ in t].index(302):],
                                 [(302, "LEADER{"), (10, 40.0), (20, 30.0), (11, 1.0), (21, 0.0), (40, 8.0),
                                  (304, "LEADER_LINE{"), (10, 0.0), (20, 0.0), (305, "}"),
                                  (304, "LEADER_LINE{"), (10, 5.0), (20, 0.0), (10, 10.0), (20, 9.0), (305, "}"), (303, "}")])

    def test_the_own_tip_of_an_arrow(self):
        raw = b"\2\0" + b"\x46\x29\0" + b"\x28" + struct.pack("<d", 7.0)
        self.assertEqual(W._own_tip(raw), [(1070, "41"), (1040, 7.0)])
        self.assertEqual(W._own_tip(raw[:-1]) + W._own_tip(b""), [])

    def test_a_dimension_says_which_block_draws_it(self):
        for v in ALL:
            with self.subTest(v):
                d = Dwg(v)
                for k in ("*D1", "*D1b"):
                    d.where = d.block(k)
                    d.line((0.0, -10.0), (100.0, -10.0))
                    d.mtext("100", (50.0, -9.0), anchor=8)
                    d.solid((0.0, -10.0), (3.0, -9.5), (3.0, -10.5), (3.0, -10.5))
                d.where = "*Model_Space"
                d.dim((0.0, 0.0), (100.0, 0.0), (0.0, -10.0), 100.0, block="*D1b")
                d.dim((0.0, 0.0), (100.0, 0.0), (0.0, -10.0), 100.0)
                _, blocks, m = self.cards(d)
                self.assertEqual([dict(c[1]).get(2) for c in m], ["*D1b", None])
                self.assertEqual([c[0] for c in blocks["*D1b"]["ents"]], ["LINE", "MTEXT", "SOLID"])
                self.close(blocks["*D1b"]["ents"][2][1], {10: 0.0, 11: 3.0, 21: -9.5, 12: 3.0, 22: -10.5, 13: 3.0})

    def test_curves_through_points(self):
        pts = [(0.0, 0.0), (10.0, 30.0), (80.0, 40.0), (100.0, 0.0), (110.0, 30.0)]
        for v in ALL:
            with self.subTest(v):
                d = Dwg(v)
                d.spline(fit=pts)
                sk, rep = W.parse(d.data())
                c = GE.curve(sk, of(sk, "bspline")[0])
                for p in pts:
                    self.assertLess(math.dist(c.point(c.nearest(p)[0]) if isinstance(c.nearest(p), tuple)
                                              else c.point(c.nearest(p)), p), 1e-6)
                self.assertFalse(any("margen" in n for n in rep["notes"]))
        d = Dwg(2018)
        d.spline(fit=pts, slack=0.5)
        self.assertTrue(any("margen" in n for n in W.parse(d.data())[1]["notes"]))

    def test_the_curve_through_points_has_no_kinks(self):
        for closed in (False, True):
            for how in (0, 1, 2):
                ks, ps = W.through([(0, 0, 0), (10, 30, 0), (80, 40, 5), (100, 0, 0)], (0, 0, 0), (0, 0, 0), how, closed)
                self.assertEqual(len(ks), len(ps) + 4)
                f = lambda x, s: [W._clamp and _boor(ks, ps, x, s)][0]
                for k in sorted(set(ks))[1:-1]:                      # curvatura igual a los dos lados de cada nudo
                    e = (ks[-1] - ks[0]) * 1e-3
                    a = [f(k, -1), f(k - e, -1), f(k - 2 * e, -1)]
                    b = [f(k, 1), f(k + e, 1), f(k + 2 * e, 1)]
                    da = [(x - 2 * y + z) / e ** 2 for x, y, z in zip(*a)]
                    db = [(x - 2 * y + z) / e ** 2 for x, y, z in zip(*b)]
                    top = max(1e-6, *map(abs, da))
                    self.assertLess(max(abs(x - y) for x, y in zip(da, db)) / top, 0.05)

    def test_a_periodic_curve(self):
        d = Dwg(2013)
        poles = [(40.0, 0.0), (50.0, -5.0), (65.0, 0.0), (65.0, 20.0), (50.0, 25.0), (40.0, 20.0)]
        d.spline(knots=[float(i) for i in range(7)], poles=poles, periodic=True)
        sk, _ = W.parse(d.data())
        c = GE.curve(sk, of(sk, "bspline")[0])
        a, b = c.point(c.t0), c.point(c.t1)
        start = [(poles[3][k] + 4 * poles[4][k] + poles[5][k]) / 6 for k in (0, 1)]
        self.assertLess(math.dist(a, start) + math.dist(a, b), 1e-9)

    def test_units_are_asked_never_guessed(self):
        for v in ALL:
            raw = self.sample(v, 0).data()
            sk, rep = W.parse(raw)
            self.assertIsNone(sk)
            self.assertTrue(rep["needs_units"])
            self.assertIn("DWG", rep["notes"][0])
            sk, rep = W.parse(raw, units="cm")
            self.assertEqual(of(sk, "circle")[0]["r"], 55.0)
            self.assertEqual(W.parse(self.sample(v, 1).data())[1]["units"], "in")

    def bad(self, code, raw):
        with self.assertRaises(W.DwgError) as c:
            W.parse(raw, units="mm")
        self.assertEqual(c.exception.code, code)
        return str(c.exception)

    def test_what_is_not_opened_says_what_to_do(self):
        for v in (2004, 2007, 2018):
            d = self.sample(v)
            d.locked = 1
            self.assertIn("contraseña", self.bad("password", d.data()))
        good = self.sample(2018).data()
        for v in (b"AC1009", b"AC1014"):
            self.assertIn("DXF", self.bad("version", v + good[6:]))
        self.assertIn("no conoce", self.bad("version", b"AC1099" + good[6:]))
        self.bad("damaged", b"%PDF-1.7")
        self.bad("damaged", good[:len(good) // 2])
        hurt = bytearray(good)
        hurt[0x140] ^= 1
        self.assertIn("suma de control", self.bad("damaged", bytes(hurt)))

    def test_the_two_compressions(self):
        # 2004: 4 letras, copiar 10 de 4 atrás (se repite), 1 letra y fin
        self.assertEqual(W._unpack(b"\x01abcd" + bytes([0x21 + 7, 3 << 2 | 1, 0]) + b"z\x11", 99), b"abcd" + b"abcdabcdab" + b"z")
        # 2007: 8 letras (0 + 8), copiar 4 de 2 atrás y una letra detrás
        self.assertEqual(W._unpack21(bytes([0]) + b"abcdefgh" + bytes([0x41, 0x01]) + b"z", 99), b"abcdefgh" + b"ghgh" + b"z")
        # 18 letras: van barajadas
        src = bytes(range(18))
        self.assertEqual(sorted(W._unpack21(bytes([10]) + src, 99)), sorted(src))
        for f, bad in ((W._unpack, b"\x01abcd\x28\xff\xff"), (W._unpack21, b"\0abcdefgh\x4f\xf8z"), (W._unpack, b"\0\0")):
            with self.assertRaises(W.DwgError):
                f(bad, 99)

    def test_a_damaged_2000_file_says_something_is_missing(self):
        d = self.sample(2000)
        raw = bytearray(d.data())
        i = raw.index(d.objs[d.blocks["*Model_Space"][2][2]][0])        # el círculo
        raw[i + 12] ^= 0x10
        sk, rep = W.parse(bytes(raw))
        self.assertTrue(any("dañado en parte" in n for n in rep["notes"]))
        self.assertFalse(of(sk, "circle"))

    def test_an_impossible_angle_does_not_hang(self):
        d = Dwg(2018)
        d.add(35, lambda b, s: b.BD(0.0, 0.0, 0.0, 9.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.5, 1e300, 0.0))
        self.assertEqual(W.parse(d.data())[1]["skipped"], {W.DAMAGED: 1})

    def test_broken_files_never_crash(self):
        random.seed(7)
        for v in ALL:
            d = self.sample(v)
            d.text("Uno", to=(1.0, 1.0), align=(1, 2))
            d.mtext("Dos")
            d.leader([(0.0, 0.0), (30.0, 30.0)])
            d.insert(d.block("C"), (0.0, 0.0), data=[("T", "Tres", (0.0, 0.0), 1.0)])
            good = d.data()
            f = W._File(good)
            for _ in range(60):
                b = bytearray(good)
                for _ in range(random.choice((1, 6, 40))):
                    b[random.randrange(6, len(b))] = random.randrange(256)
                try:
                    W.parse(bytes(b), units="mm")
                except D.DxfError:
                    pass
                b = bytearray(f.objects)
                for _ in range(4):
                    b[random.randrange(len(b))] = random.randrange(256)
                g = W._File(good)
                g.objects = bytes(b)
                try:
                    dr = W._Drawing(g)
                    blocks, model, bad, _ = dr.cards()
                    D.build(blocks, model, 1.0)
                except D.DxfError:
                    pass

    def test_limits_and_cancel(self):
        d = Dwg(2018)
        d.where = d.block("A")
        d.insert("A", (0.0, 0.0))
        d.where = "*Model_Space"
        d.insert("A", (0.0, 0.0))
        with self.assertRaisesRegex(D.DxfError, "a sí mismo"):
            W.parse(d.data())
        d = Dwg(2018)
        d.where = d.block("B")
        d.line((0.0, 0.0), (1.0, 0.0))
        d.where = "*Model_Space"
        d.insert("B", (0.0, 0.0), grid=(30000, 30000, 1.0, 1.0))
        with self.assertRaisesRegex(D.DxfError, "El DWG inserta"):
            W.parse(d.data())
        with self.assertRaises(D.DxfCancelled):
            W.parse(self.sample(2010).data(), progress=lambda a, b: False)

    def test_reading_from_disk_changes_nothing(self):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "a.dwg")
            raw = self.sample(2018).data()
            with open(p, "wb") as f:
                f.write(raw)
            self.assertEqual(len(W.read(p)[0]["dims"]), 1)
            self.assertEqual(os.listdir(t), ["a.dwg"])
            with open(p, "rb") as f:
                self.assertEqual(f.read(), raw)


def _boor(ks, ps, x, side):
    """El punto de la cúbica en x, tomando el tramo de ese lado."""
    s = max(i for i in range(3, len(ps)) if (ks[i] <= x if side > 0 else ks[i] < x) and ks[i] < ks[i + 1])
    b = [list(ps[i]) for i in range(s - 3, s + 1)]
    for r in range(1, 4):
        for i in range(3, r - 1, -1):
            k = s - 3 + i
            a = (x - ks[k]) / (ks[k + 4 - r] - ks[k])
            b[i] = [(1 - a) * p + a * q for p, q in zip(b[i - 1], b[i])]
    return b[3]


if __name__ == "__main__":
    unittest.main()

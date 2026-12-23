"""FORMS: desplegar chapas (D-266), contra cuentas hechas a mano. Piezas sintéticas."""
import math
import os
import tempfile
import unittest

from forms import doc as D
from forms import engine as E
from forms import export as X
from forms import importer as I
from forms import sheet as S
from sketch2d import geom as GE
from sketch2d import model as M
from tests import forms_parts as P

Q = math.pi / 2
KF = 0.4


def rect(x, y, w, h):
    sk = M.new_sketch()
    p = [M.add_point(sk, *q) for q in ((x, y), (x + w, y), (x + w, y + h), (x, y + h))]
    for i in range(4):
        M.add_line(sk, p[i], p[(i + 1) % 4])
    return sk


def disc(x, y, r):
    sk = M.new_sketch()
    M.add_circle(sk, M.add_point(sk, x, y), r)
    return sk


def add(d, sk, plane, distance, op="new", both=False, **kw):
    """`both` = la mitad a cada lado del plano."""
    f = D.add(d, "sketch", plane=plane, sketch=sk, **({"offset": -distance / 2} if both else {}))
    return D.add(d, "extrude", sketch=f, op=op, distance=distance, **kw)


def folded(path, t=2.0, wide=40):
    d = D.new_part("Chapa")
    add(d, S.profile(path, t), "XZ", wide)
    return d


def kinds(sk, layer=S.CUT):
    out = {}
    for e in M.curves(sk):
        if e.get("layer") == layer:
            out[e["type"]] = out.get(e["type"], 0) + 1
    return out


class Cuentas(unittest.TestCase):
    """Sin motor."""

    def test_widths(self):
        self.assertAlmostEqual(S.width(Q, 2, 2, {"k": 0.44}), Q * 2.88, 12)
        self.assertAlmostEqual(S.width(Q, 2, 2, {"bd": 3.5}), 2 * 4 - 3.5, 12)             # 2 · (r + t) · tan 45° − descuento
        # otro radio: por fuera mide lo mismo, así que cada ala pierde (r' − r) · tan 45°
        self.assertAlmostEqual(S.width(Q, 2, 2, {"k": 0.44, "r": 3}), Q * 3.88 - 2, 12)
        self.assertAlmostEqual(S.width(math.pi, 1, 2, {"k": 0.4}), math.pi * 1.8, 12)
        for bad in ({"k": 0}, {"k": 0.6}, {"r": -1}):
            with self.assertRaises(ValueError):
                S.width(Q, 2, 2, bad)
        with self.assertRaises(ValueError):
            S.width(math.pi, 1, 2, {"bd": 1})

    def test_profile(self):
        from sketch2d import profile as PF
        for path in ([46, (90, 2), 26], [20, (-90, 1), 10, (135, 3), 15], [30, (180, 1), 20]):
            pr = PF.profiles(S.profile(path, 2))
            self.assertTrue(pr.ok, path)
            want = sum(s * 2 if not isinstance(s, tuple) else math.radians(abs(s[0])) * (s[1] + 1) * 2 for s in path)
            self.assertAlmostEqual(PF.region_area(pr, pr.regions[0]), want, 9)
        with self.assertRaises(ValueError):
            S.profile([10, (90, 0), 10], 2)


@unittest.skipUnless(P.HAS, P.WHY)
class Desplegar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine(test=True)

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def read(self, d, files=None):
        return S.read(self.e, D.plan(d, files=files))

    def open(self, d, side=0, rule=None, **kw):
        return S.unfold(self.read(d), rule or {"k": KF}, side=side, **kw)

    def codes(self, u):
        return {n["code"] for n in u["notes"]}

    def near(self, got, want, tol=1e-5):
        self.assertEqual(len(got), len(want))
        for a, b in zip(got, want):
            self.assertLess(abs(a - b), tol, (got, want))

    def test_angle(self):
        d = folded([46, (90, 2), 26])
        sh = self.read(d)
        self.assertLess(abs(sh["t"] - 2), 1e-6)
        w = Q * (2 + KF * 2)
        for side in (0, 1):
            u = S.unfold(sh, {"k": KF}, side=side)
            self.assertTrue(u["exact"], u["notes"])
            self.near(sorted(u["size"]), sorted([46 + w + 26, 40]))
            self.assertEqual(kinds(u["sketch"]), {"line": 4})                  # el borde es una sola línea aunque cruce el pliegue
            b, = u["bends"]
            self.near([b["angle"], b["r"], b["width"], b["deduction"]], [90, 2, w, 8 - w])
            (p, q), = b["line"]
            self.assertLess(abs(math.dist(p, q) - 40), 1e-6)
            x = p[0] if abs(p[0] - q[0]) < 1e-6 else p[1]
            self.assertLess(min(abs(x - (46 + w / 2)), abs(x - (26 + w / 2))), 1e-5)
        self.assertEqual({S.unfold(sh, side=s)["bends"][0]["dir"] for s in (0, 1)}, {"up", "down"})
        # con su descuento y con otro radio, mide lo que dice la cuenta
        self.near([max(S.unfold(sh, {"bd": 3.7})["size"])], [50 + 30 - 3.7])
        self.near([max(S.unfold(sh, {"k": KF, "r": 3})["size"])], [45 + 25 + Q * 3.8])
        self.near([max(S.unfold(sh, {"k": KF}, {1: {"bd": 3.7}})["size"])], [76.3])

    def test_z_and_odd_angles(self):
        u = self.open(folded([30, (90, 1), 20, (-45, 3), 25], 1.5))
        self.assertTrue(u["exact"], u["notes"])
        self.near([max(u["size"])], [75 + Q * (1 + KF * 1.5) + Q / 2 * (3 + KF * 1.5)])
        self.assertEqual({b["dir"] for b in u["bends"]}, {"up", "down"})
        self.assertEqual(sorted(round(b["angle"], 6) for b in u["bends"]), [45, 90])

    def test_hem(self):
        u = self.open(folded([40, (180, 1), 15]))
        self.assertTrue(u["exact"], u["notes"])
        self.near([max(u["size"])], [55 + math.pi * (1 + KF * 2)])
        self.assertIsNone(u["bends"][0]["deduction"])

    def test_holes(self):
        d = folded([46, (90, 2), 26])
        add(d, disc(20, -20, 5), "XY", 10, "cut", both=True)
        u = self.open(d)
        self.assertTrue(u["exact"], u["notes"])
        c = next(e for e in M.curves(u["sketch"]) if e["type"] == "circle")
        self.assertLess(abs(c["r"] - 5), 1e-9)
        w = Q * (2 + KF * 2)
        self.assertLess(abs(u["area"] - ((72 + w) * 40 - math.pi * 25)), 1e-4)

    def test_hole_across_a_bend(self):
        d = folded([46, (90, 2), 26])
        add(d, rect(40, -30, 30, 20), "XY", 20, "cut", both=True)                # una ventana que se lleva parte del pliegue
        u = self.open(d)
        self.assertTrue(u["ok"], u["notes"])
        self.assertEqual(len(u["bends"][0]["line"]), 2)                          # la línea de pliegue se interrumpe
        self.near(sorted(math.dist(*x) for x in u["bends"][0]["line"]), [10, 10])
        d = folded([46, (90, 2), 26])
        add(d, disc(46, -20, 6), "XY", 6, "cut", both=True)
        u = self.open(d)
        self.assertTrue(u["ok"], u["notes"])
        self.assertFalse(u["exact"])                                             # redondo en la pieza doblada, no en la chapa
        self.assertIn("curved", self.codes(u))

    def test_hole_on_a_bend_of_a_box_ends_soon(self):
        """La pieza con la que Diseño vio que no terminaba (23/12/2026)."""
        import time
        d = D.new_part()
        add(d, rect(0, 0, 120, 80), "XY", 1.5)
        es = [self.edge(d, p) for p in ((60, 0, 1.5), (120, 40, 1.5), (60, 80, 1.5), (0, 40, 1.5))]
        D.add(d, "flange", edges=es, length=25, radius=2)
        add(d, disc(120, 40, 7), "XY", 10, "cut", both=True)
        sh = self.read(d)
        for side in (0, 1):
            t = time.perf_counter()
            u = S.unfold(sh, {"k": 0.44}, side=side)
            self.assertLess(time.perf_counter() - t, 5)
            self.assertTrue(u["ok"], u["notes"])
            self.assertEqual(self.codes(u), {"curved", "slanted"})               # también entra en el ala, en oblicuo
            self.assertEqual(len(u["bends"]), 4)

    def test_same_number_on_both_sides_and_where_each_note_is(self):
        d = D.new_part()
        add(d, rect(0, 0, 120, 80), "XY", 1.5)
        for p, up in (((60, 0, 1.5), 25), ((120, 40, 0), 18), ((0, 40, 1.5), 31)):       # la segunda, hacia abajo
            D.add(d, "flange", edges=[self.edge(d, p)], length=up, radius=2)
        add(d, disc(60, 0, 4), "XY", 10, "cut", both=True)
        sh = self.read(d)
        one, two = (S.unfold(sh, side=k) for k in (0, 1))
        for a, b in zip(sorted(one["size"]), sorted(two["size"])):
            self.assertAlmostEqual(a, b, 6)
        for a, b in zip(one["bends"], two["bends"]):
            self.assertEqual((a["n"], round(a["r"], 6)), (b["n"], round(b["r"], 6)))
            self.assertNotEqual(a["dir"], b["dir"])
            self.assertLess(math.dist(a["line3"][0][0], b["line3"][0][0]) - 1.5, 1e-6)      # el mismo pliegue, por la otra cara
        self.assertEqual([b["dir"] for b in S.unfold(sh, side=S.inside(sh))["bends"]].count("up"), 2)
        self.assertEqual(S.folds(sh), {n: (90.0, 2.0) for n in (1, 2, 3)})
        note = next(n for n in one["notes"] if n["code"] == "curved")
        self.assertEqual(len(note["at3"]), len(note["at2"]))
        for p in note["at3"]:                                  # está en el agujero, y en el dibujo también
            self.assertLess(math.hypot(p[0] - 60, p[1]), 4.6)
        self.assertEqual(one["holes"], 1)
        own = S.unfold(sh, bends={1: {"bd": 3.2}}, but=1)
        self.assertEqual(own["plain"], one["size"])
        self.assertNotEqual(own["size"], own["plain"])
        self.assertEqual([b["own"] for b in own["bends"]], [True, False, False])

    def test_sharp_fold_says_where(self):
        d = D.new_part()
        add(d, rect(0, 0, 120, 80), "XY", 1.5)
        add(d, rect(120, 0, 1.5, 80), "XY", 25, "add")
        u = S.unfold(self.read(d))
        n = next(n for n in u["notes"] if n["code"] == "odd")
        self.assertEqual((n["kind"], n["at3"]), ("sharp", [[121.5, 40.0, 0.0]]))
        self.assertAlmostEqual(math.dist(*n["line2"]), 80, 6)
        self.assertEqual([round(v, 6) for v in u["size"]], [121.5, 80])

    def test_it_ends_in_time_or_is_cancelled(self):
        """En la ventana se despliega en el proceso del motor: con plazo y con Cancelar, y después sigue funcionando."""
        import threading
        import time
        d = D.new_part()
        add(d, rect(0, 0, 120, 80), "XY", 1.5)
        D.add(d, "flange", edges=[self.edge(d, (60, 0, 1.5))], length=25, radius=2)
        sh = self.read(d)
        far = S.unfold_in(self.e, sh, {"k": 0.4}, {1: {"bd": 3}})
        self.assertEqual(far["size"], S.unfold(sh, {"k": 0.4}, {1: {"bd": 3}})["size"])
        with self.assertRaisesRegex(ValueError, "más de 0 y como mucho 0,5"):
            S.unfold_in(self.e, sh, {"k": 0.9})
        t = time.perf_counter()

        class Stuck:                                           # un desplegado que no acabaría nunca
            @staticmethod
            def call(_op, data, *a):
                return self.e.call("_hang", data, *a)
        with self.assertRaisesRegex(ValueError, "se ha parado"):
            S.unfold_in(Stuck, sh, seconds=1)
        stop = threading.Event()
        stop.set()
        with self.assertRaises(E.EngineError) as e:
            S.unfold_in(Stuck, sh, cancel=stop)
        self.assertEqual(e.exception.code, "cancelled")
        self.assertLess(time.perf_counter() - t, 20)
        self.assertTrue(S.unfold_in(self.e, sh)["ok"])

    def test_u_and_tray(self):
        w = Q * (2 + KF * 2)
        u = self.open(folded([20, (90, 2), 100, (90, 2), 20], wide=60))
        self.assertTrue(u["exact"], u["notes"])
        self.near(sorted(u["size"]), [60, 140 + 2 * w])
        self.assertEqual(len({b["dir"] for b in u["bends"]}), 1)
        # bandeja: el fondo y cuatro alas, con las esquinas abiertas
        d = D.new_part("Bandeja")
        for plane, long, wide in (("XZ", 100, 60), ("YZ", 60, 100)):
            sk = S.profile([(90, 2), long, (90, 2)], 2)                          # el pliegue del principio sube desde el fondo
            _shift(sk, *_base(sk, long))
            add(d, sk, plane, wide, "new" if plane == "XZ" else "add", both=True)
        u = self.open(d)
        self.assertTrue(u["exact"], u["notes"])
        self.near(sorted(u["size"]), sorted([100 + 2 * w, 60 + 2 * w]))
        self.assertEqual((len(u["bends"]), kinds(u["sketch"])), (4, {"line": 12}))

    def test_step_round_trip_anywhere_in_space(self):
        d = folded([46, (90, 2), 26, (-60, 4), 18])
        with tempfile.TemporaryDirectory() as t:
            f = os.path.join(t, "chapa.step")
            X.export(self.e, d, f)
            r = I.look(self.e, f)
            part = D.new_part()
            I.bring(part, r, 0, t)
            D.add(part, "rotate", about=[13, -7, 5], turns=[{"axis": "X", "angle": 31}, {"axis": "Z", "angle": 47}])
            u = S.unfold(self.read(part, t), {"k": KF})
        self.assertTrue(u["exact"], u["notes"])
        self.near([max(u["size"])], [90 + Q * 2.8 + math.radians(60) * 4.8])

    def test_it_is_not_mirrored(self):
        """Tres agujeros que no se pueden confundir con su espejo. Por dentro del pliegue («arriba») se ve la base desde arriba."""
        d = folded([46, (90, 2), 26])
        at = {3.0: (10, -10), 2.0: (35, -12), 1.0: (12, -32)}
        for r, (x, y) in at.items():
            add(d, disc(x, y, r), "XY", 6, "cut", both=True)

        def turn(p):
            a, b, c = (p[r] for r in (3.0, 2.0, 1.0))
            return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        for side in (0, 1):
            u = self.open(d, side)
            got = {round(e["r"], 6): M.xy(u["sketch"], e["c"]) for e in M.curves(u["sketch"]) if e["type"] == "circle"}
            self.assertAlmostEqual(turn(got), turn(at) * (1 if u["bends"][0]["dir"] == "up" else -1), 4)

    def test_to_vector_and_dxf(self):
        import vector_model as VM
        import vector_technical as VTE
        import vector_technical_dxf as VTD
        from forms import sheet_out as SO
        from sketch2d import dxf
        d = folded([46, (90, 2), 26])
        add(d, disc(20, -20, 5), "XY", 10, "cut", both=True)
        u = self.open(d)
        with tempfile.TemporaryDirectory() as t:
            p = SO.save_vector(u, "Escuadra", t)
            self.assertNotEqual(p, SO.save_vector(u, "Escuadra", t))              # nunca pisa
            doc = VM.load(p)
            sk, _ = VTD.drawing_sketch(doc)
            f = os.path.join(t, "escuadra.dxf")
            self.assertEqual(SO.save_dxf(u, f)["approx"], 0)
            back, rep = dxf.read(f)
        layer = [n["name"] for n in doc["root"]["children"]]
        self.assertEqual(sorted(layer), sorted([S.CUT, u["bends"][0]["dir"] == "up" and S.UP or S.DOWN, SO.NOTES]))
        self.assertEqual(sum(VTE.is_technical(n) for n in doc["root"]["children"]), 2)
        for g in doc["root"]["children"]:                       # los pliegues no se confunden con el corte
            if g["name"] != SO.NOTES:
                self.assertEqual({bool(n["style"].get("dash")) for n in g["children"]}, {g["name"] != S.CUT})
        note = next(n for n in doc["root"]["children"] if n["name"] == SO.NOTES)["children"][0]
        (x0, y0), (x1, y1) = u["bends"][0]["line"][0]
        ox, oy = next(n for n in doc["root"]["children"] if VTE.is_technical(n))["sketch_meta"]["origin"]
        px = VTE.PX_PER_MM
        self.assertLess(math.dist(note["transform"][4:], (ox + (x0 + x1) / 2 * px, oy - (y0 + y1) / 2 * px)), 3 * px)       # junto a su línea
        self.assertRegex(note["text"], r"^1 · 90° (arriba|abajo) · R 2$")
        for got in (sk, back):
            box = GE.bbox(got)
            self.near(sorted((box[2] - box[0], box[3] - box[1])), sorted(u["size"]))
            self.assertEqual(sorted(e["type"] for e in M.curves(got)), ["circle"] + ["line"] * 5)
        self.assertEqual({e["layer"] for e in M.curves(back)}, {S.CUT, u["bends"][0]["dir"] == "up" and S.UP or S.DOWN})
        self.assertEqual(SO.rows(u)[1][:4], ["1", "90°", SO.DIR[u["bends"][0]["dir"]], "2 mm"])
        with self.assertRaises(ValueError):
            SO.save_dxf({**u, "ok": False, "notes": [{"stop": True, "text": "no"}]}, f)

    def edge(self, d, p):
        return P.edge(P.call(self.e, d), p)["ref"]

    def test_flanges_from_scratch(self):
        """Una bandeja hecha en FORMS: placa y cuatro pestañas de 20 por fuera, y un labio de vuelta en una."""
        d = D.new_part("Bandeja")
        D.set_param(d, "ala", 20)
        add(d, rect(0, 0, 100, 60), "XY", 2)
        es = [self.edge(d, p) for p in ((50, 0, 2), (100, 30, 2), (50, 60, 2), (0, 30, 2))]
        D.add(d, "flange", edges=es, length="ala", radius=2)
        r = P.call(self.e, d)
        self.assertEqual(r["failed"], [])
        self.near([z - a for a, z in zip(*r["body"]["bbox"])], [108, 68, 20])       # por fuera: 2 · (r + t) más, y 20 de alto
        w = Q * (2 + KF * 2)
        u = self.open(d)
        self.assertTrue(u["exact"], u["notes"])
        self.near(sorted(u["size"]), [60 + 2 * (w + 16), 100 + 2 * (w + 16)])
        # otra pestaña sobre la pestaña, 45° hacia dentro y separada de las esquinas
        D.add(d, "flange", edges=[self.edge(d, (50, -2, 20))], length=12, radius=1, angle=45, **{"from": 10, "to": 5})
        r = P.call(self.e, d)
        self.assertEqual(r["failed"], [])
        u = self.open(d)
        self.assertTrue(u["exact"], u["notes"])
        self.assertEqual(sorted(round(b["angle"]) for b in u["bends"]), [45, 90, 90, 90, 90])
        more = Q / 2 * (1 + KF * 2) + 12 - 3 * math.tan(Q / 4)
        self.near([min(u["size"])], [60 + 2 * (w + 16) + more])
        self.near([math.dist(*b["line"][0]) for b in u["bends"] if b["angle"] < 50], [85])
        D.set_param(d, "ala", 25)                                                # cambia la medida y el desplegado la sigue
        self.near([max(self.open(d)["size"])], [100 + 2 * (w + 21)])

    def test_flanges_that_cannot_be(self):
        for kw, word in (({"length": 3, "radius": 2}, "más corta que su pliegue: mide como poco 4 mm"), ({"length": 20, "radius": 0}, "mayor que cero"),
                         ({"length": 20, "radius": 2, "angle": 180}, "menos de 180"), ({"length": 20, "radius": 2, "from": 100}, "se comen")):
            d = D.new_part()
            add(d, rect(0, 0, 100, 60), "XY", 2)
            D.add(d, "flange", edges=[self.edge(d, (50, 0, 2))], **kw)
            self.assertIn(word, P.call(self.e, d)["failed"][0]["message"])
        d = D.new_part()
        add(d, rect(0, 0, 100, 60), "XY", 2)
        add(d, rect(0, -5, 100, 4), "XY", 30, "add")                             # algo justo donde cae: suelto, y la pestaña lo atraviesa
        r = P.call(self.e, d)
        D.add(d, "flange", edges=[P.edge(r, (50, 0, 2))["ref"]], length=20, radius=2)
        self.assertIn("choca", P.call(self.e, d)["failed"][0]["message"])

    def test_what_is_not_exact_is_said(self):
        # un pliegue sin radio
        d = D.new_part()
        sk = M.new_sketch()
        p = [M.add_point(sk, *q) for q in ((0, 0), (50, 0), (50, 30), (48, 30), (48, 2), (0, 2))]
        for i in range(6):
            M.add_line(sk, p[i], p[(i + 1) % 6])
        add(d, sk, "XZ", 40)
        u = self.open(d)
        self.assertEqual((u["ok"], [n.get("kind") for n in u["notes"]]), (False, ["sharp"]))
        # un tubo cerrado
        d = D.new_part()
        sk = disc(0, 0, 20)
        M.add_circle(sk, M.add_point(sk, 0, 0), 18)
        add(d, sk, "XY", 50)
        with self.assertRaisesRegex(ValueError, "tubo cerrado"):
            self.open(d)
        # una cazoleta embutida y un cono
        for path, turn, word in (([30, (90, 3), 20], 0, "torus"), ([40], 0.6, "cónica")):
            d = D.new_part()
            sk = S.profile(path, 2)
            for e in sk["entities"]:
                if e["type"] == "point" and turn:
                    x, y = e["p"]
                    e["p"] = [20 + x * math.cos(turn) - y * math.sin(turn), x * math.sin(turn) + y * math.cos(turn)]
            D.add(d, "revolve", sketch=D.add(d, "sketch", plane="XZ", sketch=sk), axis="Y")
            if turn:
                with self.assertRaisesRegex(ValueError, word):
                    self.open(d)
            else:
                u = self.open(d)
                self.assertEqual((u["ok"], [n.get("kind") for n in u["notes"]]), (False, [word]))
        # un perfil cuadrado cerrado
        d = D.new_part()
        sk = S.profile([20, (90, 2), 40, (90, 2), 40, (90, 2), 40, (90, 2), 20], 2)
        sk["entities"] = [e for e in sk["entities"] if e["type"] == "point" or not _cap(sk, e)]
        add(d, sk, "XZ", 50)
        self.assertIn("ring", self.codes(self.open(d)))
        # un bloque
        d = D.new_part()
        add(d, rect(0, 0, 20, 20), "XY", 15)
        self.assertIn("thick", self.codes(self.open(d)))

    def test_overlap_when_opened(self):
        """Dos alas en los lados de una esquina hacia dentro: dobladas caben, abiertas caen en el mismo sitio."""
        d = D.new_part()
        add(d, rect(-60, -60, 60, 60), "XY", 2)
        for plane, offset in (("XZ", -50), ("YZ", 10)):
            sk = S.profile([60, (90, 2), 38], 2)
            for e in sk["entities"]:
                if e["type"] == "point":
                    e["p"][0] -= 60
            f = D.add(d, "sketch", plane=plane, offset=offset, sketch=sk)
            D.add(d, "extrude", sketch=f, op="add", distance=40)
        add(d, rect(-60, 0, 60, 10), "XY", 2, "add")
        add(d, rect(0, -60, 10, 60), "XY", 2, "add")
        u = self.open(d)
        self.assertEqual((u["ok"], self.codes(u)), (False, {"overlap"}), u["notes"])

    def test_pocket_and_countersink_are_said(self):
        d = folded([46, (90, 2), 26])
        add(d, rect(5, -35, 20, 20), "XY", 1, "cut")                             # un rebaje de media chapa por debajo
        for side in (0, 1):
            self.assertFalse(self.open(d, side)["ok"])
        d = folded([46, (90, 2), 26])
        sk = M.new_sketch()                                                      # un avellanado: un cono que gira en su eje
        p = [M.add_point(sk, *q) for q in ((20, -1), (23, -1), (27, 3), (20, 3))]
        ln = [M.add_line(sk, p[i], p[(i + 1) % 4]) for i in range(4)]
        f = D.add(d, "sketch", plane="XZ", offset=20, sketch=sk)
        D.add(d, "revolve", sketch=f, op="cut", axis=ln[3])
        got = [self.open(d, side) for side in (0, 1)]
        self.assertTrue(all(u["ok"] and self.codes(u) == {"slanted"} for u in got), [u["notes"] for u in got])
        r = sorted(next(e["r"] for e in M.curves(u["sketch"]) if e["type"] == "circle") for u in got)
        self.near(r, [4, 6])


def _base(sk, long):
    pts = [e["p"] for e in sk["entities"] if e["type"] == "point" and not e.get("construction")]
    e = max((e for e in M.curves(sk) if e["type"] == "line"), key=lambda e: math.dist(M.xy(sk, e["a"]), M.xy(sk, e["b"])))
    del pts
    a, b = M.xy(sk, e["a"]), M.xy(sk, e["b"])
    return a, b


def _shift(sk, a, b):
    """Lleva el tramo recto largo a estar tumbado y centrado, con la chapa hacia arriba."""
    u = -math.atan2(b[1] - a[1], b[0] - a[0])
    c, s = math.cos(u), math.sin(u)
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    for e in sk["entities"]:
        if e["type"] == "point":
            x, y = e["p"][0] - mx, e["p"][1] - my
            e["p"] = [c * x - s * y, s * x + c * y]


def _cap(sk, e):
    return e["type"] == "line" and abs(GE.curve(sk, e).length() - 2) < 1e-9


if __name__ == "__main__":
    unittest.main()

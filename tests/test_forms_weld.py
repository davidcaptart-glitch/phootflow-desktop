"""La pieza soldada (D-282): cortes, lista, barras y cordones (sin OCCT) y los sólidos que salen (con el motor)."""
import copy
import json
import math
import os
import shutil
import tempfile
import unittest

from forms import assembly as A
from forms import doc as D
from forms import engine as E
from forms import kinds as K
from forms import out as O
from forms import package as PK
from forms import profiles as PF
from forms import store as ST
from forms import weld as W
from sketch2d import model as SK
from tests import forms_parts as P

LIB = PF.Library(tempfile.gettempdir() + "/no-hay-nada-aqui")


def prof(q):
    return LIB.search(q)[0]


def table(q="40x40x3"):
    """El bastidor de mesa de la lámina: 11 trozos, 4 pies y 4 cartelas."""
    d = W.new_doc("Bastidor de mesa")
    w, t = d["parts"][0]["weld"], prof(q)
    c = [(0, 0), (1200, 0), (1200, 600), (0, 600)]
    top = [W.add_line(w, (*c[i], 760), (*c[(i + 1) % 4], 760)) for i in range(4)]
    legs = [W.add_line(w, (*p, 0), (*p, 760)) for p in c]
    short = [W.add_line(w, (x, 0, 200), (x, 600, 200)) for x in (0, 1200)]
    long = W.add_line(w, (0, 300, 200), (1200, 300, 200))
    at = W.outside(w, top + legs + short)
    m = {}
    for ls, names in ((top, ["Marco, lado largo", "Marco, lado corto"] * 2), (legs, ["Pata"] * 4)):
        for x, n in zip(ls, names):
            m[x] = W.add_member(w, x, t, at[x], name=n)
    for x in short:
        m[x] = W.add_member(w, x, t, (at[x][0], 0), name="Travesaño corto")
    m[long] = W.add_member(w, long, t, name="Travesaño largo")
    for i, x in enumerate(legs):
        W.add_plate(w, "foot", member=m[x], end="a", size=[80, 80], t=5)
        W.add_plate(w, "gusset", members=[m[x], m[top[0 if i < 2 else 2]]], size=[60, 60], t=5)
    return d, w, {"top": [m[x] for x in top], "legs": [m[x] for x in legs], "short": [m[x] for x in short], "long": m[long]}


def two(q1, q2=None, a=(-500, 0, 0), b=(0, 0, 500), **k):
    """Dos trozos que acaban en el origen."""
    d = W.new_doc()
    w = d["parts"][0]["weld"]
    m1 = W.add_member(w, W.add_line(w, a, (0, 0, 0)), prof(q1), **k)
    m2 = W.add_member(w, W.add_line(w, (0, 0, 0), b), prof(q2 or q1), **k)
    return d, w, m1, m2


class Cuentas(unittest.TestCase):
    def test_the_frame_of_the_sheet(self):
        _, w, m = table()
        s = W.solve(w)
        self.assertEqual(s["errors"], {})
        c = W.cutlist(w, s)
        got = {r["name"]: (r["count"], r["length"], *r["angles"]) for r in c["rows"]}
        self.assertEqual(got, {"Marco, lado largo": (2, 1200, "45°", "45°"), "Marco, lado corto": (2, 600, "45°", "45°"), "Pata": (4, 715, "90°", "90°"),
                               "Travesaño corto": (2, 520, "90°", "90°"), "Travesaño largo": (1, 1120, "90°", "90°")})
        self.assertEqual([(r["name"], r["count"]) for r in c["plates"]], [("Pie", 4), ("Cartela", 4)])
        self.assertAlmostEqual(sum(r["kg"] for r in c["rows"]), 27.9, 1)
        self.assertAlmostEqual(c["kg"], 29.2, 1)
        b, = W.bars(w, c)
        self.assertEqual((len(b["bars"]), b["too_long"]), (2, []))
        self.assertEqual((W.left([1200, 1200, 1120, 715, 715, 600], 6000, 3), W.left([715, 715, 600, 520, 520], 6000, 3)), (432, 2915))
        self.assertGreaterEqual(max(x["left"] for x in b["bars"]), 2915)          # la propuesta no es peor que la de la lámina

    def test_another_profile_keeps_the_outside(self):
        _, w, m = table()
        for x in list(w["members"]):
            W.add_member(w, x["line"], prof("50x50x3"), x["align"], name=x["name"])
        self.assertEqual(list(w["profiles"]), [prof("50x50x3")["id"]])
        c = W.cutlist(w, W.solve(w))
        self.assertEqual({r["name"]: r["length"] for r in c["rows"]}, {"Marco, lado largo": 1200, "Marco, lado corto": 600, "Pata": 705,
                                                                       "Travesaño corto": 500, "Travesaño largo": 1100})

    def test_corners(self):
        d, w, a, b = two("40x40x3", align=(0, 1))
        self.assertEqual([m["ends"] for m in w["members"]], [{}, {}])               # solos, a inglete
        s = W.solve(w)
        self.assertEqual([m.angles[k][1] for m, k in ((s["members"][a], 1), (s["members"][b], 0))], [45, 45])
        W.find(w, a)["ends"]["b"] = {"type": "over", "to": [b]}
        W.find(w, b)["ends"]["a"] = {"type": "butt", "to": [a], "gap": 2}
        s = W.solve(w)
        self.assertEqual((s["members"][a].length, s["members"][b].length), (520, 498))

    def test_mitre_of_two_widths(self):
        _, w, a, b = two("60x40x3", "40x40x3")
        for i, e, o in ((a, "b", b), (b, "a", a)):
            W.find(w, i)["ends"][e] = {"type": "miter", "with": o}
        s = W.solve(w)
        self.assertEqual(s["errors"], {})
        n1, n2 = s["members"][a].cuts["b"][0][1], s["members"][b].cuts["a"][0][1]
        self.assertAlmostEqual(W.dot(n1, n2), -1)                                   # el mismo plano, visto de cada lado
        self.assertNotAlmostEqual(s["members"][a].angles[1][1], 45, 1)

    def test_same_piece_seen_from_both_sides(self):
        w = W.new_weld()
        for y, (p, q) in ((0, (0, 700)), (300, (700, 0))):                          # dos iguales dibujados al revés, con bisel solo en una punta
            i = W.add_member(w, W.add_line(w, (p, y, 0), (q, y, 0)), prof("L 50x5"), name="Riel")
            W.find(w, i)["ends"] = {"a": {"type": "free"}, "b": {"type": "free"}}
        self.assertEqual([r["count"] for r in W.cutlist(w, W.solve(w))["rows"]], [2])
        _, w, m = table()                                                           # los ingletes de un ángulo en L no se dan la vuelta
        for x in list(w["members"]):
            if x["id"] in m["top"]:
                W.add_member(w, x["line"], prof("L 40x40x4"), (0, 0))
        w["plates"] = []
        rows = [r for r in W.cutlist(w, W.solve(w))["rows"] if r["size"].startswith("Ángulo")]
        self.assertEqual(sum(r["count"] for r in rows), 4)

    def test_problems_are_said(self):
        w = W.new_weld()
        a = W.add_member(w, W.add_line(w, (0, 0, 0), (30, 0, 0)), prof("40x40x3"))
        for x in (0, 30):
            W.add_member(w, W.add_line(w, (x, -200, 0), (x, 200, 0)), prof("40x40x3"))
        self.assertIn("No queda trozo", W.solve(w)["errors"][a])
        with self.assertRaisesRegex(ValueError, "dos puntos"):
            W.add_line(w, (0, 0, 0), (0, 0, 0))
        with self.assertRaisesRegex(ValueError, "entre 1 y"):
            W.split(w, a, 500)
        g = W.add_plate(w, "cap", member=a, end="a", t=-3)
        self.assertTrue(W.solve(w)["errors"][g])

    def test_remove_takes_what_hangs_from_it(self):
        _, w, m = table()
        leg = m["legs"][0]
        W.add_bead(w, leg, m["short"][0])
        W.find(w, m["short"][0])["ends"]["a"] = {"type": "butt", "to": [leg]}
        gone = W.remove(w, leg)
        self.assertEqual(len(gone), 4)                                              # el trozo, su pie, su cartela y su cordón
        self.assertEqual(W.find(w, m["short"][0])["ends"], {})
        W.clean(copy.deepcopy(w))
        self.assertEqual(W.solve(w)["errors"], {})

    def test_too_long_and_split(self):
        w = W.new_weld()
        a = W.add_member(w, W.add_line(w, (0, 0, 0), (7100, 0, 0)), prof("40x40x3"), name="Larguero")
        W.add_plate(w, "cap", member=a, end="b", t=3)
        b, = W.bars(w, W.cutlist(w, W.solve(w)))
        self.assertEqual((b["bars"], b["too_long"]), ([], ["A"]))
        n = W.split(w, a, 4000)
        s = W.solve(w)
        self.assertEqual(s["errors"], {})
        self.assertEqual([s["members"][k].length for k in (a, n)], [4000, 3097])
        self.assertEqual(w["plates"][0]["member"], n)

    def test_bars(self):
        plan, out = W.nest([("A", 3000.0)] * 2, 6000, 3)                            # 6003 con los dos cortes: no caben, y 6000 con uno, tampoco
        self.assertEqual(len(plan), 2)
        plan, _ = W.nest([("A", 2998.5)] * 2, 6000, 3)
        self.assertEqual([p["left"] for p in plan], [0])
        self.assertEqual(W.nest([], 6000, 3), ([], []))
        import random
        r = random.Random(4)
        ps = [(str(i), round(r.uniform(200, 2500), 1)) for i in range(60)]
        plan, out = W.nest(ps, 6000, 3)
        self.assertEqual(sorted(p for b in plan for p in b["pieces"]), sorted(ps))
        for b in plan:
            self.assertLessEqual(sum(v for _, v in b["pieces"]) + 3 * (len(b["pieces"]) - 1), 6000 + 1e-6)
        self.assertLessEqual(len(plan), math.ceil(sum(v + 3 for _, v in ps) / 6000) + 1)

    def test_beads(self):
        ln = [[[0, 0, 0], [100, 0, 0]], [[0, 5, 0], [100, 5, 0]]]
        b = {"type": "fillet", "size": 3, "both": True, "len": None, "pitch": None}
        self.assertEqual(W.lay(b, ln)[1], 200)
        self.assertEqual(W.symbol(b, ln), {"kind": "fillet", "both": True, "size": "a3", "text": "100"})
        b["pitch"] = {"len": 30, "gap": 40}
        runs, total = W.lay(b, ln)
        self.assertEqual((len(runs), total, runs[0]), (4, 120, [[0, 0, 0], [30, 0, 0]]))
        self.assertEqual(W.symbol(b, ln)["text"], "2×30(40)")
        self.assertEqual(W.lay({**b, "pitch": None, "len": 60}, ln)[0][0], [[20, 0, 0], [80, 0, 0]])

    def test_document(self):
        d, w, _ = table()
        self.assertEqual(K.of(d), "weld")
        e = D.clean(json.loads(D.dumps(d)))
        self.assertEqual(e["parts"][0]["weld"], json.loads(json.dumps(w)))
        self.assertEqual(len(D.bodies(e["parts"][0])), 19)
        for break_ in (lambda x: x["lines"].append({"id": "l99", "a": "n1", "b": "n999"}), lambda x: x["members"].append(x["members"][0]),
                       lambda x: x["points"].update(n1=[1, 2]), lambda x: x.update(points=[])):
            bad = json.loads(D.dumps(d))
            break_(bad["parts"][0]["weld"])
            with self.assertRaises(ValueError):
                D.clean(bad)

    def test_parameters(self):
        d, w, a, b = two("40x40x3")
        p = d["parts"][0]
        D.set_param(p, "largo", 800)
        k = next(k for k, v in w["points"].items() if v == [-500, 0, 0])
        w["points"][k] = ["-largo", 0, 0]
        self.assertAlmostEqual(W.solve(w, D.values(p))["members"][a].long, 800)


@unittest.skipUnless(P.HAS, P.WHY)
class Solidos(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def make(self, d, ok=True, **k):
        r = self.e.call("rebuild", {**D.plan(D.first(d)), "topology": True, "mesh": None, **k})
        if ok:
            self.assertEqual(r["failed"], [])
            self.assertTrue(r["body"]["valid"])
        return r

    def check(self, d):
        """Que lo que mide y pesa la lista es lo que mide y pesa el sólido."""
        w = d["parts"][0]["weld"]
        r, s = self.make(d), W.solve(w)
        self.assertEqual(s["errors"], {})
        by = {b["id"]: b for b in r["bodies"]}
        for i, me in s["members"].items():
            self.assertEqual(by[i]["solids"], 1)
            v = by[i]["volume"] / me.sec["area"]
            self.assertLess(abs(v - me.net), 1e-3 * me.net + 1e-6 if not (me.copes["a"] or me.copes["b"]) else 0.02 * me.net, i)
            box = by[i]["bbox"]
            k = max(range(3), key=lambda k: abs(me.d[k]))
            if abs(me.d[k]) > 1 - 1e-9:
                self.assertAlmostEqual(box[1][k] - box[0][k], me.length, delta=0.05 if me.copes["a"] or me.copes["b"] else 1e-3)
        for i, p in s["plates"].items():
            if not p.get("fold"):
                self.assertAlmostEqual(by[i]["volume"], p["area"] * p["t"], 3)
        return r

    def hits(self, r, d):
        """Ningún trozo se mete en otro: el volumen de todos juntos es la suma."""
        w = d["parts"][0]["weld"]
        ids = D.bodies(d["parts"][0])
        e = copy.deepcopy(d)
        D.add(D.first(e), "combine", op="union", target=ids[0], tools=ids[1:], pieces=True)
        w2 = self.make(e)
        self.assertAlmostEqual(w2["body"]["volume"] / r["body"]["volume"], 1, 6)
        return w

    def test_table(self):
        d, w, m = table()
        r = self.check(d)
        self.hits(r, d)
        self.assertEqual([round(c, 6) for c in (*r["body"]["bbox"][0], *r["body"]["bbox"][1])], [-20, -20, 0, 1220, 620, 760])
        part = D.first(d)
        feet = [g["id"] for g in w["plates"] if g["type"] == "foot"]
        bot = next(f for f in r["topology"]["faces"] if f["body"] == feet[1] and f["kind"] == "plane" and f["frame"]["n"][2] < -0.9)
        D.add(part, "skim", face=bot["ref"], distance=0.5)
        up = next(f for f in r["topology"]["faces"] if f["body"] == m["top"][0] and f["kind"] == "plane" and f["frame"]["n"][2] > 0.9)
        sk, fr = SK.new_sketch(), up["frame"]
        for x, y in ((300, 20), (900, 20), (300, 580), (900, 580)):
            v = W.sub((x, y, 760), fr["o"])
            SK.add_point(sk, W.dot(v, fr["x"]), W.dot(v, fr["y"]))
        s = D.add(part, "sketch", plane={"face": up["ref"]}, sketch=sk)
        D.add(part, "hole", sketch=s, diameter=6.5, depth=None)
        r2 = self.make(d)
        size = [round(b - a, 6) for a, b in zip(*r2["body"]["bbox"])]
        self.assertEqual(size, [1240, 640, 759.5])                                  # la medida final de la lámina
        gone = r["body"]["volume"] - r2["body"]["volume"]
        self.assertAlmostEqual(gone, 4 * 6400 * 0.5 + 4 * 2 * 3 * math.pi * 3.25 ** 2, 2)    # dos paredes por taladro y nada de lo de abajo
        D.get(part, bot and "f1")["distance"] = 900
        self.assertIn("f1", [f["feature"] for f in self.make(d, ok=False)["failed"]])

    def test_a_hole_in_the_air_is_said(self):
        d, w, a, b = two("40x40x3")
        r = self.make(d)
        f = next(f for f in r["topology"]["faces"] if f["body"] == a and f["kind"] == "plane" and f["frame"]["n"][2] < -0.9)
        sk = SK.new_sketch()
        SK.add_point(sk, 0, 400)
        s = D.add(D.first(d), "sketch", plane={"face": f["ref"]}, sketch=sk)
        D.add(D.first(d), "hole", sketch=s, diameter=6, depth=None)
        self.assertIn("no toca", self.make(d, ok=False)["failed"][0]["message"])

    def test_round_tube_copies_the_other(self):
        """Tubo redondo adaptado a otro: a escuadra y a 45°, del mismo diámetro y más fino."""
        for q, to in (("tubo redondo 33,7x2,6", (0, 0, 500)), ("tubo redondo 48,3x3", (0, 0, 500)), ("tubo redondo 33,7x2,6", (350, 0, 350))):
            d = W.new_doc()
            w = d["parts"][0]["weld"]
            big = W.add_member(w, W.add_line(w, (-400, 0, 0), (400, 0, 0)), prof("tubo redondo 48,3x3"))
            br = W.add_member(w, W.add_line(w, (0, 0, 0), to), prof(q))
            s = W.solve(w)
            self.assertEqual(s["members"][br].m_end["a"]["type"], "cope")
            r = self.check(d)
            self.hits(r, d)
            i = {b["id"]: b for b in r["bodies"]}[br]
            top = 24.15 if to[0] == 0 else None
            if top:                                                                # llega hasta abrazar el costado
                y = (33.7 if "33" in q else 48.3) / 2
                self.assertAlmostEqual(i["bbox"][0][2], math.sqrt(max(0, 24.15 ** 2 - y * y)), 1)
            W.add_bead(w, big, br, "fillet", 3)
            r = self.make(d)
            long = W.lay(w["beads"][0], r["seams"][w["beads"][0]["id"]])[1]
            self.assertGreater(long, math.pi * 33)
            self.assertIn("adaptado", W.cutlist(w, W.solve(w))["rows"][1]["angles"][0])

    def test_brace(self):
        d, w, m = table()
        i = W.add_member(w, W.add_line(w, (0, 300, 200), (300, 300, 760)), prof("pletina 40x5"), name="Tirante")
        W.find(w, i)["ends"]["b"] = {"type": "free"}
        r = self.check(d)
        self.hits(r, d)

    def test_beams_angles_and_channels(self):
        for q in ("IPE 120", "HEB 100", "UPN 100", "L 50x5", "T 50", "pletina 50x5"):
            with self.subTest(q):
                d, w, a, b = two(q)
                self.hits(self.check(d), d)
        d = W.new_doc()                                                             # una viga contra el alma de otra, copiando sus alas
        w = d["parts"][0]["weld"]
        W.add_member(w, W.add_line(w, (-400, 0, 0), (400, 0, 0)), prof("IPE 160"))
        b = W.add_member(w, W.add_line(w, (0, 0, 0), (0, 500, 0)), prof("IPE 160"))
        W.find(w, b)["ends"]["a"] = {"type": "cope", "to": [w["members"][0]["id"]]}
        r = self.make(d)
        self.hits(r, d)
        lo = {x["id"]: x for x in r["bodies"]}[b]["bbox"][0][1]
        self.assertAlmostEqual(lo, 5.0 / 2, 3)                                      # llega hasta el alma

    def test_plates(self):
        d = W.new_doc()
        w = d["parts"][0]["weld"]
        a = W.add_member(w, W.add_line(w, (0, 0, 0), (0, 0, 800)), prof("60x40x3"))
        b = W.add_member(w, W.add_line(w, (0, 0, 400), (500, 0, 400)), prof("40x40x3"))
        W.add_plate(w, "cap", member=a, end="b", t=3)
        W.add_plate(w, "foot", member=a, end="a", size=[120, 100], t=8, holes={"d": 9, "edge": 15, "n": 4})
        W.add_plate(w, "side", member=b, side="y+", at=300, size=[80, 40], t=4, holes={"d": 6, "edge": 12, "n": 2})
        for flip in (None, [1, 0]):
            W.add_plate(w, "gusset", members=[a, b], size=[50, 70], t=4, snip=8, flip=flip)
        r = self.check(d)
        self.hits(r, d)
        self.assertAlmostEqual(r["body"]["bbox"][1][2], 800, 6)                     # la tapa y el pie no alargan la pieza
        self.assertAlmostEqual(r["body"]["bbox"][0][2], 0, 6)
        g = w["plates"]
        for i in (0, 1):
            W.add_bead(w, a, g[i]["id"], ("butt", "fillet")[i])
        W.add_bead(w, a, g[3]["id"])
        r = self.make(d)
        self.assertAlmostEqual(W.lay(w["beads"][1], r["seams"][w["beads"][1]["id"]])[1], 200 - 8 * 6 + 2 * math.pi * 6, delta=0.2)
        w["plates"].append({"id": "g99", "type": "foot", "member": a, "end": "a", "size": [40, 40], "t": 4, "holes": {"d": 30, "edge": 5}})
        self.assertIn("no caben", W.solve(w)["errors"]["g99"])

    def test_folded_gusset(self):
        d, w, m = table()
        w["plates"] = [g for g in w["plates"] if g["type"] == "foot"]
        i = W.add_plate(w, "gusset", members=[m["legs"][0], m["top"][0]], size=[100, 80], t=2, fold=True, flange=15)
        r = self.check(d)
        self.hits(r, d)
        part = W.solve(w)["plates"][i]["recipe"]
        own = {b["id"]: b for b in r["bodies"]}[i]
        alone = self.e.call("rebuild", {**D.plan(part), "topology": False, "mesh": None})
        self.assertAlmostEqual(alone["body"]["volume"], own["volume"], 3)
        kg = next(x for x in W.cutlist(w, W.solve(w))["plates"] if "plegada" in x["name"])["kg"]
        self.assertAlmostEqual(kg, own["volume"] * 7.85e-6, 3)

    def test_beads_and_gaps(self):
        d, w, m = table()
        inner = {i: [f"{i}/side/{e}" for e in me.sec["inner"]] for i, me in W.solve(w)["members"].items()}
        r = self.make(d, touch=inner)
        pairs = {(t["a"], t["b"]): t["kinds"] for t in r["touch"]}
        self.assertEqual(len(pairs), 4 + 8 + 4 + 2 + 4 + 8)                         # ingletes, patas, travesaños, pies y cartelas
        self.assertEqual(set(pairs[m["top"][0], m["top"][1]]), {"butt", "fillet"})
        leg, top = m["legs"][0], m["top"][0]
        k = W.add_bead(w, leg, top, "butt")
        self.assertIn("en ángulo", self.make(d, ok=False)["failed"][0]["message"])
        W.remove(w, k)
        k = W.add_bead(w, leg, m["long"])
        got = self.make(d, ok=False)["failed"][0]
        self.assertEqual(got["code"], "gap")
        self.assertIn("No se tocan: hay ", got["message"])
        W.remove(w, k)
        W.find(w, m["long"])["ends"]["a"] = {"type": "butt", "to": [m["short"][0]], "gap": 8}
        W.add_bead(w, m["long"], m["short"][0])
        self.assertIn("8 mm", self.make(d, ok=False)["failed"][0]["message"])

    def test_one_side(self):
        d, w, m = table()
        g = next(x for x in w["plates"] if x["type"] == "gusset")
        k = W.add_bead(w, g["id"], m["legs"][0], both=False)
        one = W.lay(W.find(w, k), self.make(d)["seams"][k])[1]
        W.find(w, k)["both"] = True
        self.assertAlmostEqual(one, 60, 3)
        self.assertGreater(W.lay(W.find(w, k), self.make(d)["seams"][k])[1], 2 * one)

    def test_out_and_file(self):
        """Va y vuelve en STEP con el nombre de cada trozo, y en su archivo .pfweld."""
        cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, cfg, True)
        d, w, m = table()
        ST.STORE.save(cfg, d)
        path = os.path.join(cfg, "bastidor.step")
        O.save(self.e, O.tree(d, ST.STORE.project_dir(cfg, d["id"])), path)
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
        self.assertEqual(text.count("MANIFOLD_SOLID_BREP("), 19)
        for n in ("Pata 1", "Pata 4", "Pie 2"):
            self.assertIn(n, text)
        path = os.path.join(cfg, "bastidor.pfweld")
        r = O.package(self.e, ST.STORE, cfg, d, path)
        self.assertEqual((r["step"], r["notes"]), (True, []))
        got = PK.read(path, ("step",))
        self.assertEqual((got["manifest"]["kind"], got["stale"]), ("weld", False))
        self.assertEqual(got["doc"]["parts"][0]["weld"], json.loads(json.dumps(w)))

    def test_inside_an_assembly(self):
        """Entra como una sola pieza, y sus trozos no se mueven por su cuenta."""
        cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, cfg, True)
        d, w, m = table()
        ST.STORE.save(cfg, d)
        a = A.new("Mesa")
        A.STORE.save(cfg, a)
        folder = A.STORE.project_dir(cfg, a["id"])
        A.add_form(cfg, a, folder, d["id"])
        pid = a["parts"][0]["id"]
        got = self.e.call("rebuild", {**A.plan(a, folder, pid), "topology": False, "mesh": None})
        self.assertEqual((got["failed"], got["body"]["solids"]), ([], 19))


if __name__ == "__main__":
    unittest.main()

"""FORMS: ¿los redondeos siguen en su arista al cambiar una cota? (§9.1 y §9.5)

Lo que tiene que salir de cada cambio está escrito a mano, con las medidas de la pieza y sin mirar lo que dice el
motor: el punto medio de la arista redondeada (o el centro, si es un arco), o `DICE` si la arista ya no existe o ya no es
la misma y hay que decirlo. Cuatro resultados: bien, dicho (falla y tenía que decirlo), parada de más (falla y no hacía
falta: molesta, pero se ve) y **mal**: redondea otra arista sin decir nada. El umbral es 0 mal; > 5 % para el plan.
"""
import copy
import math
import random
import unittest

from forms import doc as D
from forms import engine as E
from forms import session as SS
from sketch2d import edit as ED
from sketch2d import model as M
from tests import forms_parts as P

DICE = "dice"
TOL = 1e-6


def params(d, **kw):
    for k, v in kw.items():
        D.set_param(d, k, v)


def base(e, **kw):
    d = D.new_part()
    params(d, ancho=60, alto=40, grueso=8, **kw)
    sk, p, ln = P.rect_sketch()
    s = D.add(d, "sketch", sketch=sk)
    D.add(d, "extrude", sketch=s, op="new", distance="grueso")
    top = {"face": P.face(P.call(e, d), "f2/end")["ref"]}
    return d, top


def fillet(e, d, r, near):
    return D.add(d, "fillet", radius=r, edges=[P.edge(P.call(e, d), near)["ref"]])


def slotted(e):
    """Placa con una ranura de lado a lado, elegida la mitad izquierda de su borde."""
    d, top = base(e, sx=25, sw=10, sd=3)
    s = D.add(d, "sketch", plane=top, sketch=P.rect_sketch(25, -5, 10, 60, "sw", "alto + 20", None, None)[0])
    sk = P.rect_sketch(25, -5, 10, 60, "sw", "alto + 20")[0]
    # la esquina de la ranura, con su cota desde el origen
    fix = next(c for c in sk["constraints"] if c["type"] == "fixed")
    corner = fix["of"][0]
    sk["constraints"].remove(fix)
    o = M.add_point(sk, 0, 0, construction=True)
    M.add_constraint(sk, "fixed", [o])
    a = M.add_point(sk, -50, 0, construction=True)            # de lejos: la ranura puede pasar al otro lado del cero
    M.add_constraint(sk, "fixed", [a])
    M.add_dim(sk, "horizontal", [a, corner], value={"expr": "50 + sx"}, driving=True)
    M.add_dim(sk, "vertical", [o, corner], value=5, driving=True)
    D.get(d, s)["sketch"] = sk
    D.add(d, "extrude", sketch=s, op="cut", back=True, distance="-sd")
    ids = [fillet(e, d, 1, (12.5, 0, 8)), fillet(e, d, 3, (60, 40, 4)), fillet(e, d, 0.5, (25, 20, 5))]
    return d, ids


def bossed(e):
    """Placa con un tetón a ras de su lado izquierdo: las dos caras son una."""
    d, top = base(e, bx=0, by=10, bl=20, bh=6)
    sk = P.rect_sketch(0, 10, 10, 20, "10", "bl")[0]
    fix = next(c for c in sk["constraints"] if c["type"] == "fixed")
    corner = fix["of"][0]
    sk["constraints"].remove(fix)
    a = M.add_point(sk, -50, -50, construction=True)
    M.add_constraint(sk, "fixed", [a])
    M.add_dim(sk, "horizontal", [a, corner], value={"expr": "50 + bx"}, driving=True)
    M.add_dim(sk, "vertical", [a, corner], value={"expr": "50 + by"}, driving=True)
    s = D.add(d, "sketch", plane=top, sketch=sk)
    D.add(d, "extrude", sketch=s, op="add", distance="bh")
    ids = [fillet(e, d, 1, (0, 20, 14)), fillet(e, d, 2, (0, 0, 4)), fillet(e, d, 0.5, (0, 6, 8))]
    return d, ids


def half_moon(e):
    """Media luna: dos aristas verticales iguales (misma recta, mismo arco)."""
    d = D.new_part()
    params(d, R=20, grueso=8)
    sk = M.new_sketch()
    c, a, b = M.add_point(sk, 0, 0), M.add_point(sk, 0, -20), M.add_point(sk, 0, 20)
    M.add_line(sk, b, a)
    arc = M.add_arc(sk, c, a, b, True)
    M.add_constraint(sk, "fixed", [c])
    M.add_constraint(sk, "vertical", [c, a])
    M.add_constraint(sk, "vertical", [c, b])
    M.add_dim(sk, "radius", [arc], value={"expr": "R"}, driving=True)
    s = D.add(d, "sketch", sketch=sk)
    D.add(d, "extrude", sketch=s, op="new", distance="grueso")
    return d, [fillet(e, d, 2, (0, 20, 4))]


def two_holes(e):
    d, top = base(e, x1=20, x2=40, diam=10)
    sk, _ = P.circle_sketch([((20, "x1"), (20, "20"), None), ((40, "x2"), (20, "20"), None)])
    s = D.add(d, "sketch", plane=top, sketch=sk)
    D.add(d, "hole", sketch=s, diameter="diam", depth=None)
    return d, [fillet(e, d, 1, (15, 20, 8))]


# pieza, cambio y dónde tiene que quedar cada redondeo
VEINTE = [
    (slotted, {"ancho": 90}, [(12.5, 0, 8), (90, 40, 4), (25, 20, 5)]),
    (slotted, {"grueso": 5}, [(12.5, 0, 5), (60, 40, 2.5), (25, 20, 2)]),
    (slotted, {"sx": 10}, [(5, 0, 8), (60, 40, 4), (10, 20, 5)]),
    (slotted, {"sx": 48}, [(24, 0, 8), (60, 40, 4), (48, 20, 5)]),
    (slotted, {"sw": 30}, [(12.5, 0, 8), (60, 40, 4), (25, 20, 5)]),
    (slotted, {"sd": 8}, [(12.5, 0, 8), (60, 40, 4), DICE]),                  # corta la placa en dos: no hay fondo
    (slotted, {"sx": -4}, [DICE, (60, 40, 4), DICE]),                         # la mitad izquierda desaparece
    (slotted, {"sx": 55}, [(27.5, 0, 8), (60, 40, 2.5), (55, 20, 5)]),        # la derecha se queda en 5 mm de alto
    (slotted, {"alto": 22}, [(12.5, 0, 8), (60, 22, 4), (25, 11, 5)]),
    (slotted, {"sw": 0.5}, [(12.5, 0, 8), (60, 40, 4), (25, 20, 5)]),
    (bossed, {"bx": 5}, [(5, 20, 14), (0, 0, 4), DICE]),                      # ya no está a ras; el borde es otro, entero
    (bossed, {"by": 0}, [(0, 10, 14), (0, 0, 6.5), DICE]),                    # a ras por delante (y 1 mm del redondeo)
    (bossed, {"bh": 2}, [(0, 20, 10), (0, 0, 4), (0, 6, 8)]),
    (bossed, {"bl": 30}, [(0, 25, 14), (0, 0, 4), (0, 6, 8)]),                # a ras por detrás
    (half_moon, {"R": 35}, [(0, 35, 4)]),
    (half_moon, {"grueso": 20}, [(0, 20, 10)]),
    (two_holes, {"x2": 27}, [("c", 20, 20, 8)]),                              # los dos agujeros se juntan
    (two_holes, {"x1": 4}, [("c", 4, 20, 8)]),                                # el agujero rompe el borde
    (two_holes, {"diam": 14}, [("c", 20, 20, 8)]),
    (two_holes, {"x1": 52}, [("c", 52, 20, 8)]),                              # pasa al otro lado del segundo
]


def at_random(e, n: int, seed: int = 1) -> dict:
    """`n` placas ranuradas con todas las medidas al azar a la vez, contra las cuentas de dónde queda cada arista."""
    rnd, (d0, ids), out = random.Random(seed), slotted(e), {}
    for _ in range(n):
        v = {"ancho": rnd.uniform(20, 120), "alto": rnd.uniform(15, 80), "grueso": rnd.uniform(4, 20),
             "sx": rnd.uniform(-15, 130), "sw": rnd.uniform(1, 60), "sd": rnd.uniform(0.6, 22)}
        d = copy.deepcopy(d0)
        params(d, **v)
        r = P.call(e, d)
        g, W, H, x, w, s = v["grueso"], v["ancho"], v["alto"], v["sx"], v["sw"], v["sd"]
        cuts = x < W and x + w > 0
        right = g if x + w < W or not cuts else g - s              # alto que queda en el lado derecho
        want = [(x / 2, 0, g) if 0 < x < W else DICE,
                (W, H, right / 2) if right > 0 else DICE,
                # los redondeos de antes le pueden comer una punta: cuenta su recta, que no comparte con otra arista
                (x, None, g - s) if 0 < x < W and s < g else DICE]
        for i, q in zip(ids, want):
            k = verdict(r, i, q)
            out[k] = out.get(k, 0) + 1
            if k == "mal":
                out.setdefault("cuáles", []).append((v, i, r["rounds"].get(i)))
    return out


def verdict(r: dict, fid: str, want) -> str:
    bad = {f["feature"] for f in r["failed"]}
    if fid in bad:
        return "dicho" if want == DICE else "parada de más"
    got = r["rounds"].get(fid) or []
    if want == DICE or not got:
        return "mal"
    if want[0] == "c":
        ok = all(g["kind"] == "circle" and math.dist(g["center"], want[1:]) < TOL for g in got)
    else:
        ok = len(got) == 1 and all(w is None or abs(q[k] - w) < 1e-3 for q in (*got[0]["ends"], got[0]["mid"])
                                   for k, w in enumerate(want) if w is None or q is got[0]["mid"] or None in want)
    return "bien" if ok else "mal"


def twenty(e) -> list[dict]:
    out, made = [], {}
    for make, change, want in VEINTE:
        if make not in made:
            made[make] = make(e)
        d, ids = copy.deepcopy(made[make][0]), made[make][1]
        first = P.call(e, d)
        assert not first["failed"], first["failed"]
        params(d, **change)
        r = P.call(e, d)
        out.append({"part": make.__name__, "change": change, "valid": r["body"]["valid"],
                    "got": [verdict(r, i, w) for i, w in zip(ids, want)],
                    "said": [f"{f['feature']}: {f['message']}" for f in r["failed"]], "ms": r["ms"]})
    return out


def count(rows) -> dict:
    n = {}
    for r in rows:
        for g in r["got"]:
            n[g] = n.get(g, 0) + 1
    return n


# ---------------------------------------------------------------------------------------------- §9.5
def link(L=60.0, R=15.0):
    """Placa de cadena: extremos redondos, un agujero concéntrico en cada uno y una ranura tangente en medio."""
    sk = M.new_sketch()
    ids = {}

    def stadium(x1, x2, r, tag):
        c1, c2 = M.add_point(sk, x1, 0), M.add_point(sk, x2, 0)
        a, b, c, d = (M.add_point(sk, *q) for q in ((x1, r), (x1, -r), (x2, -r), (x2, r)))
        ids[tag + "arc1"], ids[tag + "low"] = M.add_arc(sk, c1, a, b), M.add_line(sk, b, c)
        ids[tag + "arc2"], ids[tag + "up"] = M.add_arc(sk, c2, c, d), M.add_line(sk, d, a)
        for k in ("low", "up"):
            M.add_constraint(sk, "horizontal", [ids[tag + k]])
            for g in ("arc1", "arc2"):
                M.add_constraint(sk, "tangent", [ids[tag + g], ids[tag + k]])
        return c1, c2
    o1, o2 = stadium(0, L, R, "")
    s1, s2 = stadium(L / 2 - 8, L / 2 + 8, 3, "s_")
    M.add_constraint(sk, "fixed", [o1])
    M.add_constraint(sk, "horizontal", [o1, o2])
    M.add_constraint(sk, "horizontal", [o1, s1])
    for tag, c, r in (("h1", o1, 6), ("h2", o2, 6)):
        ids[tag] = M.add_circle(sk, M.add_point(sk, *M.xy(sk, c)), r)
        M.add_constraint(sk, "concentric", [ids[tag], ids["arc1" if tag == "h1" else "arc2"]])
        M.add_dim(sk, "radius", [ids[tag]], value={"expr": tag}, driving=True)
    for kind, of, v in (("linear", [o1, o2], "L"), ("radius", [ids["arc1"]], "R"), ("radius", [ids["s_arc1"]], "w"),
                        ("horizontal", [o1, s1], "L / 2 - s"), ("linear", [s1, s2], "2 * s")):
        M.add_dim(sk, kind, of, value={"expr": v}, driving=True)
    return sk, ids


def linked(e):
    d = D.new_part()
    params(d, L=60, R=15, h1=6, h2=6, w=3, s=8, grueso=5)
    sk, ids = link()
    s = D.add(d, "sketch", sketch=sk)
    D.add(d, "extrude", sketch=s, op="new", distance="grueso")
    fs = [fillet(e, d, 1, (30, -15, 5)), fillet(e, d, 0.8, (-6, 0, 5)), fillet(e, d, 0.5, (30, -3, 5))]
    return d, ids, fs


QUINCE = [{"L": 85}, {"L": 45}, {"L": 60.001}, {"R": 22}, {"R": 11}, {"h1": 9.5}, {"h1": 2}, {"h2": 10}, {"w": 5.5},
          {"w": 1}, {"s": 3}, {"s": 12}, {"grueso": 12}, {"R": 5}, {"s": 25}]
ROTOS = {13, 14}                    # el agujero se sale del contorno; la ranura se mete en los agujeros


def drop(sk: dict, eid: str) -> None:
    sk["entities"] = [x for x in sk["entities"] if x["id"] != eid]
    for k in ("constraints", "dims"):
        sk[k] = [x for x in sk[k] if eid not in x["of"]]


def link_volume(v: dict) -> float:
    """Volumen de la pieza sin redondeos."""
    a = (math.pi * v["R"] ** 2 + 2 * v["R"] * v["L"] - math.pi * (v["h1"] ** 2 + v["h2"] ** 2)
         - math.pi * v["w"] ** 2 - 4 * v["w"] * v["s"])
    return a * v["grueso"]


@unittest.skipUnless(P.HAS, P.WHY)
class Plano(unittest.TestCase):
    """Un croquis acotado que cambia, se parte y se rompe: nunca un error callado."""

    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()
        cls.doc, cls.ids, cls.fs = linked(cls.e)

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def session(self):
        s = SS.Session(self.e, D.new_form("Pieza", copy.deepcopy(self.doc)))
        self.assertEqual(s.rebuild()["failed"], [])
        return s

    def low(self, r, k, want_y, z, length):
        """El redondeo k está en las líneas de y = want_y y las cubre enteras."""
        g = r["rounds"][self.fs[k]]
        self.assertTrue(all(abs(x["mid"][1] - want_y) < TOL and abs(x["mid"][2] - z) < TOL and x["kind"] == "line"
                            for x in g), g)
        self.assertAlmostEqual(sum(x["length"] for x in g), length, delta=TOL)

    def test_fifteen_dimensions(self):
        for i, ch in enumerate(QUINCE):
            with self.subTest(ch):
                s = self.session()
                good = s.shown
                r = s.change("Cambiar la cota", lambda d: params(d, **ch))
                v = D.plan(s.part)["values"]
                if i in ROTOS:
                    self.assertTrue(s.stale)
                    self.assertIs(s.shown, good)
                    self.assertEqual(r["failed"][0]["feature"], "f2")
                    self.assertIn("se cruzan en", r["failed"][0]["message"])
                    self.assertEqual(len(r["failed"][0]["where"]), 3)
                    s.undo()
                    self.assertEqual((s.failed, s.stale), ([], False))
                    continue
                self.assertEqual(r["failed"], [])
                self.low(r, 0, -v["R"], v["grueso"], v["L"])
                self.low(r, 2, -v["w"], v["grueso"], 2 * v["s"])
                rim = r["rounds"][self.fs[1]]
                self.assertEqual([x["kind"] for x in rim], ["circle"])
                self.assertAlmostEqual(rim[0]["radius"], v["h1"], delta=TOL)
                self.assertLess(math.dist(rim[0]["center"], (0, 0, v["grueso"])), TOL)
                plain = P.call(self.e, {**s.part, "features": s.part["features"][:2]})
                self.assertLess(abs(plain["body"]["volume"] / link_volume(v) - 1), 1e-8)
                for name, r_ in (("h1", v["h1"]), ("h2", v["h2"]), ("arc1", v["R"]), ("s_arc2", v["w"])):
                    f = P.face(plain, f"f2/side/{self.ids[name]}")
                    self.assertEqual(f["kind"], "cylinder")
                    self.assertAlmostEqual(f["radius"], r_, delta=1e-6)

    def test_five_lines_cut_in_two(self):
        for name in ("low", "up", "s_low", "s_up", "arc1"):
            with self.subTest(name):
                s = self.session()

                def cut(d):
                    f = D.get(d, "f1")
                    f["sketch"], rep = ED.split(f["sketch"], self.ids[name], [0.3])
                    self.assertEqual(len(rep["added"]) >= 1, True)
                r = s.change("Partir la línea", cut)
                self.assertEqual(r["failed"], [], r["failed"])
                self.low(r, 0, -15, 5, 60)
                self.low(r, 2, -3, 5, 16)
                self.assertAlmostEqual(r["rounds"][self.fs[1]][0]["radius"], 6, delta=TOL)
                self.assertAlmostEqual(r["body"]["volume"], self.session().result["body"]["volume"], delta=1e-4)

    def test_five_lines_deleted(self):
        for name, breaks in (("low", True), ("s_low", True), ("arc2", True), ("h1", False), ("h2", False)):
            with self.subTest(name):
                s = self.session()
                good = s.shown
                r = s.change("Borrar", lambda d: drop(D.get(d, "f1")["sketch"], self.ids[name]))
                bad = [f["feature"] for f in r["failed"]]
                if breaks:                                          # contorno abierto: el último bueno y el punto
                    self.assertEqual(bad[0], "f2")
                    self.assertIsNotNone(r["failed"][0]["where"])
                    self.assertTrue(s.stale)
                    self.assertIs(s.shown, good)
                else:
                    self.assertEqual(bad, [self.fs[1]] if name == "h1" else [])
                    self.assertFalse(s.stale)
                    self.low(r, 0, -15, 5, 60)
                self.assertEqual(s.undo(), "Borrar")
                self.assertEqual((s.failed, s.stale), ([], False))

    def test_the_engine_dies_and_nothing_is_lost(self):
        s = self.session()
        good, doc = s.shown, copy.deepcopy(s.doc)
        self.e.packages, ok = "C:/no/existe", self.e.packages
        self.e.kill()
        try:
            self.assertIsNone(s.change("Cambiar la cota", lambda d: params(d, L=70)))
            self.assertTrue(s.error and s.stale)
            self.assertIs(s.shown, good)
        finally:
            self.e.packages = ok
        s.undo()
        self.assertEqual((s.doc, s.error, s.stale), (doc, "", False))


@unittest.skipUnless(P.HAS, P.WHY)
class Cambios(unittest.TestCase):
    def test_twenty_dimension_changes(self):
        with E.Engine() as e:
            rows = twenty(e)
        self.assertEqual(len(rows), 20)
        self.assertTrue(all(r["valid"] for r in rows))
        n = count(rows)
        self.assertNotIn("mal", n, [r for r in rows if "mal" in r["got"]])

    def test_at_random(self):
        with E.Engine() as e:
            n = at_random(e, 25)
        self.assertNotIn("mal", n, n.get("cuáles"))


if __name__ == "__main__":
    with E.Engine() as eng:
        rows = twenty(eng)
        print("al azar:", at_random(eng, 200, 7))
    for r in rows:
        print(f"{r['part']:<10} {str(r['change']):<16} {'sí' if r['valid'] else 'NO'}  {', '.join(r['got'])}"
              + (f"   [{'; '.join(r['said'])}]" if r["said"] else ""))
    print(count(rows))

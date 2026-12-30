"""El mecanismo de CINEMATICS (`engineering.mech`), casi todo sin motor de sólidos: bisagra con topes, biela y manivela, y engranes."""
import json
import math
import time
import unittest
from fractions import Fraction as F

import numpy as np

import cinematics.anim as AN
import cinematics.bring as BR
import engineering.clash as CL
import cinematics.model as M
from engineering import mech as X
from cinematics.store import STORE
from forms import assembly as A
from forms import gear_asm as GA
from forms import gear_pair as GP
from forms import joints as J
from render3d import scene_doc as SD
from tests.test_forms_assembly import Base
from tools.captura_cinematics import gearbox


def box(x=0.0, y=0.0, z=0.0):
    return [1.0, 0, 0, x, 0, 1.0, 0, y, 0, 0, 1.0, z]


def card(at, still, joints, limits=None, wheels=None, tied=()):
    c = {"at": at, "names": {k: k.title() for k in at}, "still": list(still), "nodes": {}, "joints": [X._plain(X.asdict(j)) for j in joints], "limits": limits or {},
         "wheels": wheels or {}, "tied": [list(t) for t in tied]}
    return json.loads(json.dumps(c))                                    # como vuelve del disco


Z, X_ = (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)


def pin(i, a, b, pa, pb):
    """Un pasador: mismo eje y misma cara."""
    return [J.Joint(i + "e", "axes", a, b, pa, Z, pb, Z), J.Joint(i + "c", "faces", a, b, pa, Z, pb, Z, flip=True)]


def angle(m):
    return math.degrees(math.atan2(m[1, 0], m[0, 0]))


class Mechanism(unittest.TestCase):
    def test_a_hinge_stops_at_its_limits(self):
        js = [*pin("h", "marco", "tapa", (0, 0, 0), (0, 0, 0)), J.Joint("a", "angle", "marco", "tapa", na=X_, nb=X_, value=0.0, turn=Z)]
        m = X.Mech(card({"marco": box(), "tapa": box()}, ["marco"], js, {"a": [0, 110]}))
        d, = m.drivers()
        self.assertEqual((d["id"], d["copy"], d["kind"], d["lo"], d["hi"]), ("j:a", "tapa", "turn", 0, 110))
        for ask, get in ((40, 40), (110, 110), (300, 110), (-30, 0)):
            poses, amount = m.at("j:a", ask)
            self.assertEqual(amount, get)
            self.assertAlmostEqual(angle(poses["tapa"]), get, places=4)
            self.assertTrue(np.allclose(poses["marco"], X._box(box())))

    def slider(self, crank=20.0, rod=60.0):
        """Biela y manivela: la manivela gira en el origen y el pistón va por X."""
        at = {"base": box(), "manivela": box(), "biela": box(crank), "piston": box(crank + rod)}
        js = [*pin("m", "base", "manivela", (0, 0, 0), (0, 0, 0)), *pin("b", "manivela", "biela", (crank, 0, 0), (0, 0, 0)), *pin("p", "biela", "piston", (rod, 0, 0), (0, 0, 0)),
              J.Joint("g", "axes", "base", "piston", (0, 0, 0), X_, (0, 0, 0), X_)]
        return X.Mech(card(at, ["base"], js))

    def test_a_crank_moves_its_piston(self):
        m, r, k = self.slider(), 20.0, 60.0
        d = next(d for d in m.drivers() if d["copy"] == "manivela")
        self.assertEqual(d["kind"], "turn")
        s = np.sign(d["d"][2])
        t0 = time.time()
        for a in (10, 90, 180, 200, 270, 355, 360, 725, 3600 + 90, -135):
            poses, got = m.at(d["id"], a)
            self.assertEqual(got, a)
            t = math.radians(a * s)
            want = r * math.cos(t) + math.sqrt(k * k - (r * math.sin(t)) ** 2)
            self.assertAlmostEqual(poses["piston"][0, 3], want, places=2, msg=str(a))
        self.assertLess(time.time() - t0, 10)                          # menos de medio segundo en un equipo libre

    def test_it_says_how_far_it_goes(self):
        """Con la biela corta la manivela no da la vuelta: se para donde ya no puede."""
        m = self.slider(40.0, 30.0)
        d = next(d for d in m.drivers() if d["copy"] == "manivela")
        poses, got = m.at(d["id"], 300)
        self.assertAlmostEqual(got, math.degrees(math.asin(30 / 40)), delta=.6)
        again = m.at(d["id"], 1000)[1]
        self.assertEqual(got, again)

    def test_gears_and_what_they_carry(self):
        """20 y 48 dientes: la grande va 2,4 veces más despacio, al revés, y lleva su palanca."""
        d = 68.0
        g = J.Joint("e", "gear", "pinon", "rueda", (0, 0, 0), Z, (0, 0, 0), Z, xa=X_, xb=X_, mesh={"kind": "spur", "za": 20, "zb": 48, "k": -20, "c": 0.0, "d": d})
        w = lambda z: {"id": "f1", "rack": False, "teeth": z, "frame": [[0, 0, 0], [1, 0, 0], [0, 0, 1]]}  # noqa: E731
        fix = J.Joint("t", "fixed", "rueda", "palanca", rel=[1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 5.0])
        at = {"base": box(), "pinon": box(), "rueda": box(d), "palanca": box(d, 0, 5)}
        m = X.Mech(card(at, ["base"], [g, fix], wheels={"pinon": w(20), "rueda": w(48)}, tied=[("rueda", "palanca")]))
        did = next(d["id"] for d in m.drivers() if d["copy"] == "pinon")
        self.assertAlmostEqual(m.ratios(did)["rueda"], -20 / 48)
        poses, got = m.at(did, 7200 + 240)
        self.assertEqual(got, 7440)
        for k in ("rueda", "palanca"):
            self.assertAlmostEqual((angle(poses[k]) + 7440 / 2.4 + 180) % 360 - 180, 0, places=3)
        self.assertAlmostEqual(poses["palanca"][0, 3], d, places=6)

    def test_nothing_loose_gets_a_motor(self):
        m = X.Mech(card({"a": box(), "b": box(9)}, ["a"], [J.Joint("t", "fixed", "a", "b", rel=box(9))]))
        self.assertEqual(m.drivers(), [])
        self.assertEqual(m.at("t:b", 50)[1], 0.0)


class FromForms(Base):
    """Un par de engranajes de FORMS, traído con sus uniones."""

    def test_a_gear_pair_comes_and_turns(self):
        self.s = A.Assembly(self.e, self.cfg)
        (a, b), _j = self.s.change("Engranajes", lambda d: GA.add_pair(self.cfg, d, self.s.folder, GP.fresh("spur")))
        A.STORE.save(self.cfg, self.s.doc)
        row = next(r for r in BR.rows(self.cfg, "part") if r["path"].endswith(".pfasm"))
        got = BR.read(self.cfg, row)
        doc = M.new_project("Par")
        blobs = STORE.blobs(self.cfg, doc["id"])
        mid, notes = BR.add(doc, blobs, got)
        self.assertEqual(notes, [])
        STORE.save(self.cfg, doc)
        doc = STORE.load(self.cfg, doc["id"])
        self.assertIn(mid, doc["mechs"])
        able = X.movable(doc)
        self.assertEqual(sorted(d["copy"] for _n, d in able), sorted([a, b]))
        nid = X.node_of(doc, mid, a)
        AN.set_motor(doc, nid, 0, 2, 30)
        sc = SD.resolve(doc["scene"], blobs)[0]
        at = lambda t: {n["id"]: np.array(n["matrix"], float) for n in AN.pose(doc, sc, t)["nodes"]}  # noqa: E731
        was, half, turn = at(0), at(F(1, 2)), at(2)
        self.assertTrue(np.allclose(was[nid], turn[nid], atol=1e-6))              # 30 rpm: en 2 s, una vuelta
        r = np.linalg.inv(was[nid]) @ half[nid]
        self.assertAlmostEqual(np.trace(r[:3, :3]), 1, places=6)                  # a medio segundo, un cuarto de vuelta
        self.assertAlmostEqual(np.linalg.norm(r[:3, 3]), 0, places=5)             # sobre su eje
        other = X.node_of(doc, mid, b)
        self.assertGreater(np.abs(half[other] - was[other]).max(), .05)
        with self.assertRaisesRegex(M.CinemaError, "Ya la mueve"):
            AN.set_motor(doc, other, 0, 2)
        AN.set_speed(doc, nid, 60, -1)
        got = AN.motor(doc, doc["tracks"][0])
        self.assertEqual((round(got["speed"], 6), got["way"], AN.words(doc, doc["tracks"][0])), (60, -1, "Motor · 60 rpm"))

    def test_joints_limits_trace_and_gap(self):
        """Lo que dicen Uniones, Límites, Recorrido y Medir de un ensamblaje de FORMS de verdad."""
        import engineering.mech_tools as MT
        gearbox(self.cfg)
        doc = M.new_project("Medidas")
        blobs = STORE.blobs(self.cfg, doc["id"])
        mid, _n = BR.add(doc, blobs, BR.read(self.cfg, next(r for r in BR.rows(self.cfg, "part") if r["name"] == "Reductor")))
        sc = SD.resolve(doc["scene"], blobs)[0]
        rows = MT.joints(doc)
        self.assertEqual(sorted(r["title"] for r in rows), ["Engrane", "Fija", "Fija"])
        self.assertEqual(sorted(next(r for r in rows if r["teeth"])["teeth"]), [20, 48])
        self.assertTrue(all(all(r["nodes"]) for r in rows))
        by = {n["name"]: n["id"] for n in sc["nodes"] if n["mesh"]}
        lever, stop = X.node_of(doc, mid, X.find(doc, by["Palanca"])[1]), X.node_of(doc, mid, X.find(doc, by["Tope"])[1])
        self.assertIsNone(MT.trace(doc, sc, lever))                              # sin motor no hay recorrido
        nid = next(n for n, d in X.movable(doc) if "20" in d["name"])
        AN.set_motor(doc, nid, 0, 4, 36)                                         # 2,4 vueltas: la palanca, una entera
        way = MT.trace(doc, sc, lever)
        r = way["size"][0] / 2
        self.assertAlmostEqual(way["length"], 2 * 3.14159 * r, delta=r * .1)
        self.assertLess(way["size"][1], 1e-6)                                    # gira tumbada: no sube
        self.assertIsNone(MT.trace(doc, sc, stop))
        a = MT.arrow(doc, sc, doc["tracks"][0], 1)
        self.assertEqual(a["way"].shape, (40, 3))
        self.assertEqual(MT.gap(doc, sc, lever, stop)["least"], 0)               # se tocan
        self.assertEqual(MT.gap(doc, sc, lever, nid, now=1)["why"], "")
        MT.set_limits(doc, nid, 0, 100)
        self.assertTrue(MT.is_own(doc, nid))
        self.assertAlmostEqual(AN.stops(doc, doc["tracks"][0])[1], 100, places=3)
        self.assertEqual(CL.find(doc, sc)["hits"], [])                           # con el límite puesto ya no llega
        self.assertGreater(MT.gap(doc, sc, lever, stop)["least"], 1)
        again = M.normalize(M.to_json(doc))
        self.assertEqual(MT.limits(again, nid), (0, 100))                        # se guarda con el rodaje
        BR.update(doc, blobs, mid, BR.read(self.cfg, next(r for r in BR.rows(self.cfg, "part") if r["name"] == "Reductor")))
        self.assertEqual(MT.limits(doc, nid), (0, 100))                          # y sigue al ponerlo al día
        MT.set_limits(doc, nid, None, None)
        self.assertEqual((MT.is_own(doc, nid), MT.limits(doc, nid)), (False, (None, None)))

    def test_clashes(self):
        """La palanca choca con el tope, se dice cuándo, y parar ahí lo quita. Los dientes que engranan no cuentan."""
        gearbox(self.cfg)
        doc = M.new_project("Choque")
        blobs = STORE.blobs(self.cfg, doc["id"])
        BR.add(doc, blobs, BR.read(self.cfg, next(r for r in BR.rows(self.cfg, "part") if r["name"] == "Reductor")))
        sc = SD.resolve(doc["scene"], blobs)[0]
        self.assertEqual(CL.find(doc, sc), {"hits": [], "blind": []})             # sin motor no hay nada que mirar
        nid = next(n for n, d in X.movable(doc) if "20" in d["name"])
        AN.set_motor(doc, nid, 0, 4, 30)
        got = CL.find(doc, sc)
        hit, = got["hits"]
        self.assertEqual((hit["names"], got["blind"]), (["Palanca", "Tope"], []))
        self.assertTrue(100 < hit["amount"] < 130 and hit["t0"] < hit["t1"] < 2)
        CL.stop_at(doc, hit)
        self.assertEqual(CL.find(doc, sc)["hits"], [])
        self.assertAlmostEqual(AN.motor(doc, doc["tracks"][0])["speed"], 30)      # la misma velocidad: solo acaba antes
        k = AN.value(doc["tracks"][0], 3)["amount"]
        self.assertTrue(hit["amount"] - 10 < k < hit["amount"])


if __name__ == "__main__":
    unittest.main()

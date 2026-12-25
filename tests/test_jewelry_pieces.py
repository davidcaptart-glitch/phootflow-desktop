"""Colgantes, pendientes y pulseras (Joyeria5, D-383): recetas, dibujo rápido, avisos, sólido, archivos y ficha."""
import copy
import math
import os
import tempfile
import unittest

import numpy as np

from forms import engine as E
from forms import export as X
from jewelry import checks as C
from jewelry import checks_pieces as CP
from jewelry import fixes as F
from jewelry import gems as G
from jewelry import hand as HD
from jewelry import look as L
from jewelry import make as MK
from jewelry import pieces as PC
from jewelry import project as PJ
from jewelry import quick as Q
from jewelry import quick_pieces as QP
from jewelry import rings as R
from jewelry import versions as V
from jewelry import words as W
from tests.forms_parts import circle_sketch
from tests.test_jewelry_make import full

EVERY = [(k, b) for k, v in PC.BASES.items() for b in v]


def piece(kind, base, **kw):
    return R.clean({"kind": kind, "base": base, "metal": "silver925", **kw})


def cloud(parts):
    return np.concatenate([x[0] for x in parts.values()])


class Recetas(unittest.TestCase):
    def test_every_base_is_complete_and_stable(self):
        for k, b in EVERY:
            with self.subTest(k, base=b):
                r = piece(k, b)
                self.assertEqual(R.clean(r), r)
                self.assertTrue(R.title(r))
                self.assertGreater(CP.grams(r), 0.1)
                self.assertTrue(np.isfinite(cloud(Q.mesh(r))).all())
                self.assertEqual(G.total(r), len(R.stones_at(r)))

    def test_a_ring_is_still_a_ring(self):
        r = R.clean({"size": 54, "stone": {"w": 6.5}})
        self.assertNotIn("kind", r)
        self.assertFalse(PC.ours(r))

    def test_what_cannot_be_is_said(self):
        for text, kw in (("No conozco la joya", {"kind": "tiara"}), ("No conozco la base", {"kind": "pendant", "base": "x"}), ("no lleva piedra central", {"kind": "pendant", "base": "medal", "stone": {"w": 5}}),
                         ("no le queda hueco", {"kind": "pendant", "fit": {"type": "fixed", "h": 2.6, "t": 1.2}}), ("no deja pasar", {"kind": "bracelet", "base": "links", "body": {"wire": 3.4}}),
                         ("no caben delante", {"kind": "bracelet", "base": "open", "groups": [{"count": 60}]}), ("La cadena va de", {"kind": "pendant", "size": 20})):
            with self.subTest(text), self.assertRaisesRegex(ValueError, text):
                R.clean(kw)

    def test_the_wrist_is_the_one_measured(self):
        """El óvalo de la muñeca mide de contorno lo que da la cinta."""
        for mm in (140.0, 165.0):
            r = piece("bracelet", "closed", size=mm, body={"ease": 0})
            v = PC.values(r)
            self.assertAlmostEqual(math.pi * (v["radio_frente"] + v["radio_lado"]), mm, 6)
            half, thick = PC.wrist(mm)
            self.assertAlmostEqual(half / thick, PC.OVAL, 6)
            self.assertAlmostEqual(v["radio_lado"] + v["centro"], half, 6)

    def test_links_fill_the_wrist(self):
        for b in ("links", "plate"):
            r = piece("bracelet", b, size=154.0, fit={"clasp": 14})
            self.assertLessEqual(abs(PC.closed(r) - (154 + r["body"]["ease"])), PC.pitch(r) * (1 if b == "plate" else 0.5) + 1e-9)
        self.assertEqual(PC.count(piece("bracelet", "plate")) % 2, 0)

    def test_links_go_one_through_the_next(self):
        """Cada eslabón pasa por el siguiente sin atravesarlo: sus hilos no se tocan y quedan enganchados."""
        r = piece("bracelet", "links")
        a, b = [(m, at) for _k, m, at in PC.layout(r)[8:10]]
        d = r["body"]
        turn = np.linspace(-math.pi / 2, math.pi / 2, 60)
        half, straight = (d["w"] - d["wire"]) / 2, (d["l"] - d["w"]) / 2
        right = np.stack([straight + half * np.cos(turn), half * np.sin(turn), 0 * turn], 1)
        end, start = right @ a[0] + a[1], (right * [-1, 1, 1]) @ b[0] + b[1]
        near = np.linalg.norm(end[:, None] - start[None], axis=2).min()
        self.assertGreater(near, d["wire"] - 0.1)                # en la curva de la muñeca se arriman unas centésimas
        self.assertLess(near, d["wire"] + 0.9)

    def test_a_pair_is_mirrored_and_its_stones_too(self):
        r = piece("earrings", "stud")
        p = cloud(Q.mesh(r))
        self.assertAlmostEqual(p[:, 0].min(), -p[:, 0].max(), 6)
        self.assertEqual([round(float(np.linalg.det(q["m"])), 6) for q in R.stones_at(r)], [1.0, 1.0])
        self.assertEqual(PC.many(piece("earrings", "stud", fit={"pair": "one"})), 1)

    def test_told_names_everything_that_is_cast(self):
        for k, b in EVERY:
            rows = dict(PC.told(piece(k, b)))
            self.assertIn("Base", rows)
            self.assertTrue(PC.simply(piece(k, b)))


class Avisos(unittest.TestCase):
    def codes(self, r, limits=None):
        return {i.code: i.level for i in C.ring(r, limits)}

    def test_unknown_is_never_good(self):
        self.assertEqual(self.codes(piece("pendant", "medal"))["chain"], C.MISSING)
        self.assertEqual(self.codes(piece("earrings", "stud"))["weight"], C.MISSING)
        self.assertEqual(self.codes(piece("bracelet", "closed"))["hand"], C.MISSING)

    def test_the_chain_and_its_clasp(self):
        r = piece("pendant", "medal", fit={"chain": 1.9, "end": 3.5})
        got = self.codes(r)
        self.assertNotIn("chain", got)
        self.assertEqual(got["end"], C.ASK)
        i = next(i for i in C.ring(r) if i.code == "end")
        fixed, h = F.fix(r, i, {})
        self.assertGreater(h, r["fit"]["h"])
        self.assertNotIn("end", self.codes(fixed))
        self.assertEqual(self.codes(piece("pendant", "medal", fit={"chain": 3.0}))["chain"], C.STOP)

    def test_a_pendant_hangs_straight_after_the_fix(self):
        r = piece("pendant", "prongs", stone={"w": 8})
        self.assertGreater(abs(CP.lean(r)), CP.LEAN)
        i = next(i for i in C.ring(r) if i.code == "lean")
        self.assertLess(abs(CP.lean(F.fix(r, i, {})[0])), 0.5)
        self.assertLess(abs(CP.lean(piece("pendant", "medal"))), 0.1)

    def test_weight_is_of_one_ear(self):
        two, one = piece("earrings", "hoop", fit={"most": 1.0}), piece("earrings", "hoop", fit={"most": 1.0, "pair": "one"})
        self.assertAlmostEqual(CP.grams(two), CP.grams(one), 6)
        self.assertEqual(self.codes(two)["weight"], C.ASK)
        self.assertNotIn("weight", self.codes(piece("earrings", "hoop", fit={"most": 9.0})))

    def test_a_rigid_bracelet_has_to_go_on(self):
        self.assertEqual(self.codes(piece("bracelet", "open"))["wrist"], C.ASK)
        r = piece("bracelet", "closed", fit={"hand": 200.0})
        self.assertEqual(self.codes(r)["hand"], C.STOP)
        i = next(i for i in C.ring(r) if i.code == "hand")
        self.assertNotIn("hand", self.codes(F.fix(r, i, {})[0]))

    def test_words_for_each(self):
        for k, b in EVERY:
            r = piece(k, b, fit={"pendant": {"chain": 9.0}, "earrings": {"most": 0.2}, "bracelet": {"hand": 300.0}}[k])
            for i in C.ring(r, {"thin": 2.0, "band": 3.0, "wall": 2.0, "prong": 2.0, "air": 3.0}):
                self.assertTrue(all(W.issue(i)))
                self.assertIn(C.base(i.code)[0], W.WHY if i.level != C.MISSING else {**W.WHY, i.code: 0})
            spots = Q.spots(r)
            self.assertTrue(all(len(q) == 3 and np.isfinite(q).all() for q in spots.values()))

    def test_every_issue_can_be_shown_on_the_piece(self):
        """«Ir al sitio» funciona con todos los avisos que no son de un dato que falta."""
        for k, b in EVERY:
            r = piece(k, b, fit={"pendant": {"chain": 9.0}, "earrings": {"most": 0.2}, "bracelet": {"hand": 300.0}}[k])
            spots = Q.spots(r)
            for i in C.ring(r, {"thin": 2.0, "band": 3.0, "wall": 2.0, "prong": 2.0, "air": 3.0}):
                if i.level != C.MISSING:
                    self.assertIn(i.code, spots, (k, b))


class Escena(unittest.TestCase):
    def test_scene_of_each(self):
        for k, b in EVERY:
            r = piece(k, b)
            sc = L.scene(Q.mesh(r), r)
            self.assertEqual(sum(o["name"] == "Piedra" for o in sc["nodes"]), G.total(r))

    def test_project_goes_and_comes(self):
        with tempfile.TemporaryDirectory() as cfg:
            d = PJ.new(ring=piece("pendant", "drop"))
            self.assertEqual(d["kind"], "pendant")
            PJ.STORE.save(cfg, d)
            got = PJ.STORE.load(cfg, d["id"])
            self.assertEqual(got["ring"], d["ring"])
            self.assertEqual(got["sizes"], [])


@unittest.skipUnless(E.find(), "sin el motor de FORMS")
class Solido(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.engine.close()

    def job(self, r, **kw):
        return MK.Job(self.engine, PJ.new("Prueba", r), full(**kw))

    def test_solid_is_the_drawing_and_the_files_measure_right(self):
        for k, b in EVERY:
            if b == "prongs":
                continue                                       # la más lenta: va en su prueba
            with self.subTest(k, base=b), tempfile.TemporaryDirectory() as tmp:
                r = piece(k, b)
                j = self.job(r)
                s = j.finished()
                a, q = np.ptp(s.pos, axis=0), np.ptp(cloud(Q.mesh(r)), axis=0)
                self.assertLess(np.abs(a - q).max(), 0.08)
                self.assertGreater(j.cast().volume, s.volume)
                self.assertEqual(sum(PC.counts(r).values()), len(PC.layout(r)))
                got = j.write_print(os.path.join(tmp, "a.stl"))
                self.assertEqual(got["pieces"], len(PC.layout(r)))
                self.assertAlmostEqual(got["size"], V.sizes(r, j.shop)["print"], delta=0.05)
                self.assertTrue(X.check(*X.read_stl(got["path"]))["closed"])

    def test_prongs_and_the_row(self):
        for r in (piece("pendant", "prongs"), piece("bracelet", "open", groups=[{"count": 5}])):
            j = self.job(r)
            self.assertGreater(j.cast().volume, j.finished().volume)

    def test_the_lean_drawn_is_the_lean_of_the_solid(self):
        r = piece("pendant", "prongs", stone={"w": 8})
        s = self.job(r).finished().parts[""]
        v, c = CP.centre(s.pos, s.tri)
        dens, ct = CP.dense(r) / 1000, G.stones(r)[0][0]
        from jewelry import stones as ST
        w = sum(ST.carats(ct)) / 2 * CP.CARAT
        pos, tri, _n = ST.mesh(ct, girdle=True)
        g = CP.centre(pos, tri)[1] @ PC.stones(r)[0]["m"] + PC.stones(r)[0]["at"]
        mid = (c * v * dens + g * w) / (v * dens + w)
        y, z = CP.pivot(r)
        self.assertAlmostEqual(math.degrees(math.atan2(z - mid[2], y - mid[1])), CP.lean(r), delta=1.0)

    def test_what_is_made_in_forms_comes_back(self):
        """Una medida cambiada en FORMS vuelve a su mando."""
        r = piece("pendant", "blank")
        part = copy.deepcopy(R.base(r))
        part["params"]["ancho"] = {"value": 16.0}
        got, said = HD.take(r, part, None, 0.0)
        self.assertEqual(got["body"]["w"], 16.0)
        self.assertEqual(said["named"], ["ancho"])

    def test_a_blank_base_goes_through_forms_and_sculpt(self):
        """La base genérica (D-383): en FORMS se le hace un agujero, en SCULPT se esculpe, y las dos cosas siguen al cambiar una medida aquí."""
        from forms import doc as D
        from jewelry import relief as RL
        from sculpt import brush as B
        from sculpt import store as SST
        #      dónde se taladra (plano, sitio, hacia dónde) y dónde se esculpe (desde, hacia)
        cases = {"pendant": (("XY", (0.0, -6.0)), "h", 24.0, (3.0, 2.0, 20.0), (0, 0, -1.0)),
                 "earrings": (("XY", (-2.8, -3.0)), "h", 14.0, (2.0, 1.0, 20.0), (0, 0, -1.0)),
                 "bracelet": (("XY", (0.0, 0.0)), "width", 6.0, (0.0, 1.5, 60.0), (0, 0, -1.0))}
        for kind, ((plane, c), knob, new, eye, way) in cases.items():
            with self.subTest(kind), tempfile.TemporaryDirectory() as cfg:
                r = piece(kind, "blank")
                part = D.clean_part(D.first(R.document(r)))
                body = next(f["id"] for f in part["features"] if f["type"] in ("extrude", "revolve") and f.get("op", "new") == "new")
                sk = D.add(part, "sketch", plane=plane, sketch=circle_sketch([((c[0], str(c[0])), (c[1], str(c[1])), (0.9, "0.9"))])[0], name="Agujero")
                D.add(part, "extrude", sketch=sk, distance=80, op="cut", body=body)
                r2, said = HD.take(r, part, {}, 0.0)
                self.assertTrue(HD.form(r2), said)
                doc = PJ.new("Prueba", r2)
                plain, holed = self.job(r).finished().volume, MK.Job(self.engine, doc, full(), cfg=cfg)
                self.assertLess(holed.finished().volume, plain - 0.5)
                m = RL.figure(r2, holed.rough(), "Base")
                SST.save(cfg, m)
                m, note = SST.open(cfg, m.doc["id"])
                self.assertFalse(note)
                pid = m.doc["jewel"]["part"]
                s = B.Sculptor(m, pid)
                h = s.pick(np.array(eye), np.array(way))
                st = s.stroke(B.Brush("draw", 0.8, 0.7), h["point"], h["normal"])
                for k in range(8):
                    h = s.pick(np.array(eye) + [-0.15 * k, 0, 0], np.array(way))
                    st.move(h["point"], h["normal"])
                st.end()
                relief, lost = RL.take(m)
                self.assertGreater(relief.height, 0.03)
                sha = RL.save(cfg, relief)
                r3 = R.clean({**r2, "hand": {**r2["hand"], "relief": sha}})
                bare = holed.finished().volume
                got = MK.Job(self.engine, {**doc, "ring": r3}, full(), cfg=cfg).finished()
                self.assertGreater(got.volume, bare)
                self.assertTrue(X.check(got.pos, got.tri)["closed"])
                r4 = copy.deepcopy(r3)
                r4["body"][knob] = new                          # y otra medida después
                r4 = R.clean(r4)
                self.assertTrue(HD.form(r4) and HD.relief(r4))
                j = MK.Job(self.engine, {**doc, "ring": r4}, full(), cfg=cfg)
                self.assertGreater(j.finished().volume, got.volume)
                got = j.write_print(os.path.join(cfg, "b.stl"))
                self.assertTrue(X.check(*X.read_stl(got["path"]))["closed"])


if __name__ == "__main__":
    unittest.main()

"""Piezas para láser (D-300): contornos y brutos de resultado conocido, con el motor (si no, se salta), y las propuestas."""
import collections
import json
import math
import os
import tempfile
import unittest

import vector_history as VH
import vector_model as VM
from forms import assembly as A
from forms import doc as D
from forms import engine as E
from forms import gestures as G
from forms import holes as HO
from forms import laser as L
from forms import laser_link as LK
from forms import laser_out as LO
from forms import session as SS
from forms.shops import Shops
from forms.store import STORE
from sketch2d import dxf
from sketch2d import profile as PF
from tests import forms_parts as P
from tests.test_forms_sheet import folded
from tests.test_forms_weld import table

PI, M8 = math.pi, HO.with_thread(HO.plain(), "M", "M8")
SHOP = {"plates": [5.0, 10.0, 12.0, 15.0, 20.0], "max": 20.0, "edge": None, "face": None}


def loops(sk):
    """(área de fuera, [áreas de dentro]) de lo que se corta."""
    r = PF.profiles({**sk, "entities": [e for e in sk["entities"] if e.get("layer") != L.MARKS]})
    a = sorted((abs(x.area) for x in r.loops), reverse=True)
    return a[0], a[1:]


class Tallers(unittest.TestCase):
    def test_what_the_shop_has(self):
        with tempfile.TemporaryDirectory() as t:
            s = Shops(t)
            sid = s.add("Láser García")["id"]
            self.assertEqual(s.laser(sid, "Acero"), {"plates": [], "max": None, "edge": None, "face": None})
            s.set_laser(sid, "Acero", [20, 5, 5, 10], 20, 3, 1)
            s.set_laser(sid, "Aluminio", [8], None, 2, 0)
            self.assertEqual(s.laser(sid, "Acero"), {"plates": [5, 10, 20], "max": 20, "edge": 2, "face": 0})      # las creces, del taller entero
            self.assertEqual(s.laser(sid, "Aluminio")["max"], None)
            self.assertEqual(s.laser(sid, "Latón")["plates"], [])
            for bad in ({"plates": [0]}, {"plates": [900]}, {"most": -1}, {"edge": 99}):
                with self.assertRaises(ValueError):
                    s.set_laser(sid, "Acero", **{"plates": [1], **bad})
            f = L.least(s, sid, "Acero")
            self.assertEqual(f(10), (10.0, False))
            s.save(sid, "Acero", 10, {"hole": 6})
            self.assertEqual((f(10), f(12)), ((6, True), (12.0, False)))

    def test_only_what_is_worth(self):
        self.assertEqual(L.clean({"n": [0, 0, 0], "edges": "x", "off": [[1, 2], 3], "edge": -1, "face": True, "plate": 1e9, "do": {"a": "cut", "b": "rm"}}), {"off": [[1.0, 2.0]], "do": {"a": "cut"}})
        self.assertEqual(L.clean(None), {})


@unittest.skipUnless(P.HAS, P.WHY)
class ConMotor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def session(self, w, h, t):
        d = D.new_form("Pieza")
        p = D.first(d)
        G.draw_rect(p, "XY", (0, 0), (w, h))
        D.add(p, "extrude", sketch="f1", distance=float(t))
        s = SS.Session(self.e, d, {"deflection": .2, "angle": 15})
        s.rebuild()
        return s

    def do(self, s, fn):
        s.change("x", fn)
        self.assertFalse(s.failed)

    def edges(self, s, ok):
        return [x["ref"] for x in s.shown["topology"]["edges"] if ok(x)]

    def top(self, s, z):
        return max((f for f in s.shown["topology"]["faces"] if f["kind"] == "plane" and abs(f["center"][2] - z) < 1e-6), key=lambda f: f["area"])

    def drill(self, s, z, at, d, **k):
        self.do(s, lambda p: G.drill(p, self.top(s, z), at, d, **k) and None)

    def run_it(self, s, own=None, shop=SHOP, hole=None, n=None):
        plan = D.plan(s.part)
        o = L.look(self.e, plan, "", n)
        p = L.propose(o, own, shop, hole)
        return o, p, L.cut(self.e, plan, "", o, p, 7850)

    def bracket(self):
        """La de la lámina: 140 × 90 × 16, esquinas R 12, un eje de 25, dos pasantes de 18, cuatro roscas M8 y un rebaje de 6."""
        s = self.session(140, 90, 16)
        self.do(s, lambda p: D.add(p, "fillet", radius=12.0, edges=self.edges(s, lambda x: abs(x["length"] - 16) < 1e-6)) and None)

        def pocket(p):
            G.draw_rect(p, self.top(s, 16), (45, 25), (95, 65))
            D.add(p, "extrude", sketch=p["features"][-1]["id"], distance=-6.0, op="cut")
        self.do(s, pocket)
        self.drill(s, 10, (70, 45), 25)
        for x in (20, 120):
            self.drill(s, 16, (x, 45), 18)
        for x in (32, 108):
            for y in (18, 72):
                self.drill(s, 16, (x, y), M8["diameter"], thread=M8["thread"])
        return s

    def test_a_plate_goes_out_finished(self):
        s = self.session(60, 40, 5)
        self.drill(s, 5, (30, 20), 20)
        o, p, r = self.run_it(s)
        self.assertTrue(p["flat"])
        self.assertEqual((p["dir"], p["plate"], p["stop"], p["grow"]), ("top", 5.0, "", [0.0] * 4))
        self.assertTrue(r["ok"])
        out, (hole,) = loops(r["sketch"])
        self.assertAlmostEqual(out, 2400, places=6)
        self.assertAlmostEqual(hole, 100 * PI, places=6)
        self.assertAlmostEqual(r["weight"], r["piece_weight"], places=9)
        self.assertAlmostEqual(r["weight"], (2400 - 100 * PI) * 5 * 7850e-9, places=9)
        kinds = collections.Counter(e["type"] for e in r["sketch"]["entities"])
        self.assertEqual((kinds["line"], kinds["circle"]), (4, 1))                         # líneas y círculos de verdad, no puntitos

    def test_the_blank_of_a_machined_part(self):
        s = self.bracket()
        o, p, r = self.run_it(s, hole=lambda t: (12.0, True))
        self.assertFalse(p["flat"])
        self.assertEqual((p["need"], p["plate"], p["dir"], p["edges"]), (18.0, 20.0, "top", "all"))
        self.assertTrue(r["ok"], r["why"])
        self.assertAlmostEqual(r["size"][0], 146, places=6)
        self.assertAlmostEqual(r["size"][1], 96, places=6)
        out, holes = loops(r["sketch"])
        self.assertAlmostEqual(out, 146 * 96 - (4 - PI) * 15 ** 2, places=4)               # las esquinas crecen: de R 12 a R 15
        self.assertEqual([round(math.sqrt(4 * a / PI), 6) for a in holes], [25, 18, 18])
        arcs = [e for e in r["sketch"]["entities"] if e["type"] == "arc"]
        self.assertEqual(len(arcs), 4)
        names = {t["name"]: (t["do"], [x["id"] for x in t["options"]]) for t in p["things"]}
        self.assertEqual(names["Rebaje de 6 mm"][0], "none")
        self.assertEqual(names["4 roscas M8"], ("none", ["cut", "mark", "none"]))          # Ø 6,8 no llega al Ø 12 del taller
        self.assertEqual(names["2 agujeros Ø 18"], ("cut", ["cut", "less", "mark", "none"]))
        self.assertAlmostEqual(o["volume"], ((140 * 90 - (4 - PI) * 144) * 16 - 50 * 40 * 6 - PI * (12.5 ** 2 * 10 + 2 * 81 * 16 + 4 * (M8["diameter"] / 2) ** 2 * 16)), places=3)
        # el del eje, más pequeño; los otros, sin hacer
        key = {t["name"]: t["key"] for t in p["things"]}
        _o, p, r = self.run_it(s, {"do": {key["Agujero Ø 25"]: "less", key["2 agujeros Ø 18"]: "none", key["Rebaje de 6 mm"]: "mark"}}, hole=lambda t: (12.0, True))
        _out, holes = loops(r["sketch"])
        self.assertEqual([round(math.sqrt(4 * a / PI), 6) for a in holes], [22])
        self.assertEqual((r["ok"], r["marks"]), (True, 1))
        self.assertEqual(sum(e.get("layer") == L.MARKS and e["type"] == "line" for e in r["sketch"]["entities"]), 2)

    def test_edges_chosen_by_hand(self):
        s = self.session(100, 50, 10)
        o, p, r = self.run_it(s, {"how": "raw", "edges": "some", "off": [[50.0, 0.0]], "face": 0})
        self.assertEqual(sorted(p["grow"]), [0, 3, 3, 3])
        self.assertEqual([round(x, 6) for x in r["size"]], [106, 53])
        self.assertAlmostEqual(loops(r["sketch"])[0], 106 * 53, places=6)
        self.assertTrue(r["ok"])
        _o, p, r = self.run_it(s, {"how": "raw", "edges": "none"})
        self.assertAlmostEqual(loops(r["sketch"])[0], 5000, places=6)
        self.assertTrue(r["ok"])

    def test_a_thin_plate_lets_the_part_out(self):
        s = self.session(100, 50, 16)
        _o, p, r = self.run_it(s, {"plate": 15})
        self.assertFalse(r["ok"])
        self.assertAlmostEqual(r["out"], 5000, places=3)                                    # 0,5 mm por cada cara
        self.assertIn("0,5 mm", r["why"])
        _o, p, r = self.run_it(s, {"plate": 16.5, "how": "raw"})
        self.assertTrue(r["ok"])
        self.assertIn("tight", [n["code"] for n in p["notes"]])

    def test_the_other_ways_and_what_the_shop_cannot(self):
        s = self.session(60, 60, 40)
        o, p, r = self.run_it(s)
        self.assertEqual((p["need"], p["plate"]), (42.0, 42.0))
        self.assertEqual({n["code"] for n in p["notes"]} & {"thick", "max"}, {"thick", "max"})
        self.assertTrue(r["ok"])                                                            # se puede sacar para otra máquina
        _o, p, r = self.run_it(s, n=(0, -1, 0))
        self.assertEqual((p["dir"], p["h"], [round(x, 6) for x in r["size"]]), ("front", 60.0, [66.0, 46.0]))
        # sin cifras no se descarta nada, y se dice
        _o, p, r = self.run_it(s, shop=None)
        self.assertEqual((p["flat"], p["plate"], [n["code"] for n in p["notes"]]), (True, 40.0, ["no_plates"]))

    def test_round_and_rounded(self):
        d = D.new_form("Eje")
        p = D.first(d)
        G.draw_circle(p, "XZ", (0, 0), 12.5)
        D.add(p, "extrude", sketch="f1", distance=220.0)
        s = SS.Session(self.e, d, {"deflection": .2, "angle": 15})
        s.rebuild()
        o, p, r = self.run_it(s, shop=None)
        self.assertIn("barra de Ø 25", next(n["text"] for n in p["notes"] if n["code"] == "bar"))
        self.assertTrue(o["exact"] and r["ok"])
        # un canto redondeado: el contorno sigue siendo exacto y hay que mecanizarlo
        s = self.session(80, 50, 10)
        self.do(s, lambda p: D.add(p, "fillet", radius=3.0, edges=self.edges(s, lambda x: abs(x["mid"][2] - 10) < 1e-6)) and None)
        for n, size in ((None, (86, 56)), ((0, -1, 0), (86, 16)), ((1, 0, 0), (56, 16))):
            o, p, r = self.run_it(s, n=n)
            self.assertTrue(o["exact"] and r["ok"] and not p["flat"], n)
            self.assertEqual([round(x, 5) for x in r["size"]], list(size))

    def test_small_holes_threads_and_sinks(self):
        s = self.session(100, 60, 10)
        self.drill(s, 10, (20, 20), 5)
        self.drill(s, 10, (50, 30), 9, head={"type": "sink", "d": 18.0, "angle": 90.0, "h": 4.5})
        self.drill(s, 10, (80, 40), 12, depth=4.0)
        o, p, r = self.run_it(s, hole=lambda t: (8.0, True))
        self.assertTrue(p["flat"])
        got = {t["name"]: (t["do"], [x["id"] for x in t["options"]]) for t in p["things"]}
        self.assertEqual(got["Agujero Ø 5"], ("mark", ["cut", "mark", "none"]))             # más pequeño de lo que corta el taller
        self.assertEqual(got["Avellanado Ø 9"], ("cut", ["cut", "mark", "none"]))
        self.assertEqual(got["Agujero ciego Ø 12"], ("mark", ["mark", "none"]))
        self.assertEqual((r["ok"], r["marks"], len(loops(r["sketch"])[1])), (True, 2, 1))
        with tempfile.TemporaryDirectory() as t:
            f = t + "/a.dxf"
            dxf.write(r["sketch"], f)
            sk, _rep = dxf.read(f)
            self.assertEqual({e.get("layer") for e in sk["entities"] if e["type"] != "point"}, {"CORTE", "MARCAS"})

    # ------------------------------------------------------------------------------------------ listas y salidas
    def rows(self, doc, folder="", shop=SHOP):
        return L.twins([L.one(self.e, t, shop, None, 7850) for t in L.targets(doc, folder)])

    def test_a_welded_frame(self):
        d, w, _m = table()
        rows = self.rows(d)
        no = [r for r in rows if r["kind"] == "no"]
        self.assertEqual((len(no), {r["why"] for r in no}), (11, {"Son tubo: van en la lista de corte"}))
        got = {r["name"].split(" ")[0]: (r["kind"], r["t"], r["count"], [round(x, 3) for x in r["size"]], r["say"]) for r in rows if r["kind"] != "no"}
        self.assertEqual(got["Pie"], ("flat", 5.0, 4, [80, 80], "Tal cual"))
        self.assertEqual(got["Cartela"][:3], ("flat", 5.0, 4))
        self.assertEqual(len(got), 2)
        foot = next(r for r in rows if r["name"].startswith("Pie"))
        self.assertAlmostEqual(foot["weight"], 80 * 80 * 5 * 7850e-9, places=9)
        with tempfile.TemporaryDirectory() as t:
            by = LO.save(rows, t, "piece")
            self.assertEqual(sorted(os.path.basename(p).split(" ·")[0].split(" ")[0] for p in by), ["Cartela", "Pie", "lista.csv"])
            self.assertTrue(all("x4.dxf" in p for p in by[:-1]))
            again = LO.save(rows, t, "thickness")                                           # no pisa la lista de antes
            self.assertEqual([os.path.basename(p) for p in again], ["Acero S235 · 5 mm.dxf", "lista (2).csv"])
            sk, _r = dxf.read(again[0])
            self.assertEqual(len(PF.profiles(sk).loops), 8)                                 # las cuatro de cada una
            self.assertFalse(PF.profiles(sk).issues)
        doc = LO.to_vector(rows, "Bastidor")
        self.assertEqual([g["name"] for g in doc["root"]["children"]], ["Acero S235 · 5 mm", "Rótulos"])
        self.assertEqual(sum(n["type"] == "text" for n in doc["root"]["children"][1]["children"]), 4)

    def test_the_drawing_knows_when_the_part_changes(self):
        s = self.session(60, 40, 5)
        self.drill(s, 5, (30, 20), 20)
        with tempfile.TemporaryDirectory() as t:
            STORE.save(t, s.doc)
            folder = STORE.project_dir(t, s.doc["id"])
            doc = LO.to_vector(LK.rows(self.e, s.doc, folder, t), "Placa", s.doc, folder)
            self.assertIsNone(LK.changed(doc, t))
            hist = VH.History()
            self.do(s, lambda p: next(f for f in p["features"] if f["type"] == "hole").__setitem__("diameter", 25))
            STORE.save(t, s.doc)
            got = LK.changed(doc, t)
            p, = got["pieces"]
            rows = LK.rows(self.e, got["doc"], got["folder"], t)
            self.assertEqual(LK.differs(p, rows[0]), [("Agujeros", "Ø 20", "Ø 25")])
            before = json.dumps(doc, sort_keys=True)
            tx = hist.begin("Dejar")
            LK.leave(tx, doc, got["pieces"], got["now"])
            tx.commit()
            self.assertIsNone(LK.changed(doc, t))                                           # dejarla así vale hasta el próximo cambio
            hist.undo()
            self.assertEqual(json.dumps(doc, sort_keys=True), before)
            self.assertFalse(LK.touched(doc, p))
            n = VM.find(doc, p["nodes"][0])[0]
            old, n["transform"] = n["transform"], [1, 0, 0, 1, 9, 0]
            self.assertTrue(LK.touched(doc, p))
            n["transform"] = old
            tx = hist.begin("Actualizar")
            self.assertTrue(LK.update(tx, doc, p, rows, got["now"]))
            tx.commit()
            self.assertIsNone(LK.changed(doc, t))
            self.assertEqual(p["facts"]["Agujeros"], "Ø 25")
            self.assertEqual(sum(len(g["children"]) for g in VM.layers(doc)), 5 + 2)         # 4 líneas y un círculo, y su rótulo: sin restos
            hist.undo()
            self.assertEqual(json.dumps(doc, sort_keys=True), before)
            STORE.delete(t, s.doc["id"])
            self.assertIsNone(LK.changed(doc, t))                                           # la pieza ya no está: el dibujo se queda

    def test_a_folded_sheet_goes_unfolded(self):
        d = D.new_form("Chapa")
        d["parts"][0].update({k: v for k, v in folded([46, (90, 2), 26]).items() if k in ("features", "next")})
        row, = self.rows(d, shop=None)
        self.assertEqual((row["kind"], row["t"], row["say"]), ("sheet", 2.0, "Desplegada · 1 pliegue"))
        self.assertEqual(round(min(row["size"]), 3), 40)

    def test_an_assembly_counts_the_copies(self):
        s = self.session(60, 40, 5)
        with tempfile.TemporaryDirectory() as t:
            STORE.save(t, s.doc)
            a = A.Assembly(self.e, t, None, {"deflection": .2, "angle": 15})
            cid = a.add_form(s.doc["id"])
            pid = next(c["part"] for c in a.doc["copies"] if c["id"] == cid) if any(c["id"] == cid for c in a.doc["copies"]) else cid
            a.add_copy(pid)
            a.add_copy(pid)
            row, = self.rows(a.doc, a.folder)
            self.assertEqual((row["count"], row["kind"], row["t"]), (3, "flat", 5.0))

    def test_too_thick_and_round_are_said(self):
        s = self.session(60, 60, 40)
        row, = self.rows(s.doc)
        self.assertEqual(row["kind"], "no")
        self.assertIn("20", row["why"])
        s.doc["parts"][0]["laser"] = {"": {"how": "raw"}}                                    # se puede sacar igual
        row, = self.rows(s.doc)
        self.assertEqual(row["kind"], "raw")
        self.assertEqual(D.clean_part(s.doc["parts"][0])["laser"], {"": {"how": "raw"}})


if __name__ == "__main__":
    unittest.main()

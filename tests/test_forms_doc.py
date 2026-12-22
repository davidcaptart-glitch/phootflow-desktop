"""FORMS: la receta en JSON y el sólido que sale de ella (§9.1)."""
import copy
import json
import math
import os
import tempfile
import unittest

import tests._qt_env  # noqa: F401
from PySide6.QtWidgets import QApplication

from forms import doc as D
from forms import engine as E
from forms import source as SR
from sketch2d import edit as ED
from sketch2d import model as M
from sketch2d import profile as PR
from tests import forms_parts as P


APP = QApplication.instance() or QApplication([])          # los contornos de un texto necesitan las letras de Qt


def rel(a, b):
    return abs(a - b) / abs(b)


class Receta(unittest.TestCase):
    def test_saved_as_json_and_back(self):
        part, _, _ = P.plate()
        d = D.new_form("Placa", part)
        d["algo_nuevo"], part["otro"], d["joints"] = {"x": 1}, [2], [{"id": "j9", "type": "de mañana"}]
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "a.pfform")
            D.save({**d, "next": 10}, p)
            self.assertEqual(os.listdir(t), ["a.pfform"])
            self.assertEqual(D.load(p), {**d, "next": 10})
        far = {"id": "c5", "part": "p1", "m": [2, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]}
        flip = {"id": "c5", "part": "p1", "m": [-1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]}
        for bad in ({}, [], {**d, "version": None}, {**d, "parts": []}, {**d, "params": 3}, {**d, "id": "../fuera"},
                    {**d, "parts": [{**part, "features": [{"id": "f1"}, {"id": "f1"}]}]},
                    {**d, "copies": [{"id": "c1", "part": "p7"}]}, {**d, "copies": [far]}, {**d, "copies": [flip]}):
            with self.assertRaises(ValueError):
                D.clean(bad)
        with self.assertRaises(D.Newer):
            D.clean({**d, "version": 99})
        got = D.clean({**d, "next": 1, "parts": [{**part, "next": 1}]})       # un id nunca se repite
        self.assertEqual((got["next"], D.first(got)["next"]), (10, 3))

    def test_a_recipe_from_the_first_version(self):
        part, _, _ = P.plate()
        old = {"format": D.FORMAT, "version": 1, "units": "mm", "name": "Placa", "mio": 5, "engine": {"name": "occt"},
               **{k: part[k] for k in ("next", "params", "sources", "features")}}
        keep = copy.deepcopy(old)
        d = D.clean(old)
        self.assertEqual(old, keep)
        self.assertEqual((d["version"], d["name"], d["mio"], len(d["parts"])), (2, "Placa", 5, 1))
        self.assertEqual(D.plan(D.first(d)), D.plan(part))
        self.assertEqual([(c["part"], c["fixed"], c["m"]) for c in d["copies"]], [("p1", True, D.HERE)])
        self.assertNotIn("features", d)
        self.assertEqual(D.clean(old)["id"], d["id"])
        self.assertEqual(D.clean(copy.deepcopy(d)), d)

    def test_shared_parameters(self):
        part = D.new_part()
        D.set_param(part, "alto", 5)
        self.assertEqual(D.values(part, {"alto": {"value": 1}, "grosor": {"value": 3}}), {"alto": 5, "grosor": 3})

    def test_the_sketch_is_checked_before_extruding(self):
        d = D.new_part()
        sk = M.new_sketch()
        c = M.add_point(sk, 0, 0)
        a = M.add_arc(sk, c, M.add_point(sk, 5, 0), M.add_point(sk, 0, 5))
        M.get(sk, M.get(sk, a)["e"])["p"] = [0, 5.4]                 # el fin ya no está a su radio
        s = D.add(d, "sketch", sketch=sk)
        D.add(d, "extrude", sketch=s, distance=3)
        st = D.plan(d)["steps"]
        self.assertIn("no están a la misma distancia", st[0]["error"])
        self.assertIn("Su croquis", st[1]["error"])

    def test_bad_numbers_stay_in_their_step(self):
        d, _, _ = P.plate()
        d["features"][1]["distance"] = "no_existe * 2"
        st = D.plan(d)["steps"]
        self.assertNotIn("error", st[0])
        self.assertIn("no_existe", st[1]["error"])
        with self.assertRaises(ValueError):
            D.set_param(d, "grueso", "ancho +")
        self.assertEqual(d["params"]["grueso"], {"value": 8.0})


@unittest.skipUnless(P.HAS, P.WHY)
class Solido(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def full(self):
        """Croquis → extrusión → agujero en su cara → redondeo de una arista vertical y del borde del agujero."""
        d, p, ln = P.plate()
        r = P.call(self.e, d)
        sk, (c,) = P.circle_sketch([((20, "cx"), (15, "cy"), None)])
        self.c = c
        s = D.add(d, "sketch", plane={"face": P.face(r, "f2/end")["ref"]}, sketch=sk)
        D.add(d, "hole", sketch=s, diameter="diam", depth=None)
        r = P.call(self.e, d)
        D.add(d, "fillet", radius="r", edges=[P.edge(r, (0, 0, 4))["ref"]])
        return d

    def expect(self, v):
        return (v["ancho"] * v["alto"] - math.pi * v["diam"] ** 2 / 4 - (1 - math.pi / 4) * v["r"] ** 2) * v["grueso"]

    def test_sketch_extrude_hole_fillet_and_a_new_dimension(self):
        d = self.full()
        for ch in ({}, {"ancho": 95.5}, {"grueso": 3.25}, {"diam": 6.5, "r": 4}, {"cx": 41.125}):
            for k, v in ch.items():
                D.set_param(d, k, v)
            v = D.plan(d)["values"]
            r = P.call(self.e, d)
            self.assertEqual(r["failed"], [])
            self.assertTrue(r["body"]["valid"])
            self.assertLess(rel(r["body"]["volume"], self.expect(v)), 1e-9)
            hole = P.face(r, f"f4/side/{self.c}")
            self.assertEqual(hole["kind"], "cylinder")                # sigue siendo un cilindro exacto
            self.assertAlmostEqual(2 * hole["radius"], v["diam"], delta=1e-9)
            self.assertAlmostEqual(hole["center"][0], v["cx"], delta=1e-6)
            self.assertAlmostEqual(P.face(r, "f5/round/k1")["radius"], v["r"], delta=1e-9)
            self.assertLess(math.hypot(*r["rounds"]["f5"][0]["mid"][:2]), 1e-9)

    def test_every_kind_of_curve(self):
        """Volumen = área exacta del contorno × distancia, con arcos, elipse y B-spline, y con isla y agujero."""
        d = D.new_part()
        sk = M.new_sketch()
        a, b, c, e = (M.add_point(sk, *q) for q in ((0, 0), (40, 0), (40, 20), (0, 20)))
        M.add_line(sk, a, b)
        M.add_arc(sk, M.add_point(sk, 40, 10), b, c, True)
        M.add_bspline(sk, [(40, 20), (30, 32), (10, 8), (0, 20)])
        M.add_arc(sk, M.add_point(sk, 0, 10), a, e, False)
        M.add_ellipse(sk, M.add_point(sk, 12, 10), (6, 2), 0.5)
        M.add_circle(sk, M.add_point(sk, 30, 9), 6)
        M.add_circle(sk, M.get(sk, sk["entities"][-1]["id"])["c"], 2)
        pr = PR.profiles(sk)
        self.assertTrue(pr.ok, pr.issues)
        area = sum(PR.region_area(pr, r) for r in pr.regions)
        s = D.add(d, "sketch", sketch=sk)
        D.add(d, "extrude", sketch=s, op="new", distance=7)
        for plane in ("XY", "XZ", "YZ"):
            d["features"][0]["plane"] = plane
            r = P.call(self.e, d)
            self.assertEqual(r["failed"], [])
            self.assertTrue(r["body"]["valid"])
            self.assertLess(rel(r["body"]["volume"], area * 7), 1e-9)
        d["features"][1]["distance"] = -7
        self.assertLess(rel(P.call(self.e, d)["body"]["volume"], area * 7), 1e-9)

    def test_add_cut_and_names_after_joining(self):
        """Un tetón a ras de un lado: las dos caras del mismo plano pasan a ser una, con los nombres de las dos."""
        d, _, ln = P.plate()
        r = P.call(self.e, d)
        top = {"face": P.face(r, "f2/end")["ref"]}
        sk, _, l2 = P.rect_sketch(0, 0, 10, 10, "10", "10")
        s = D.add(d, "sketch", plane=top, sketch=sk)
        D.add(d, "extrude", sketch=s, op="add", distance=5)
        r = P.call(self.e, d)
        self.assertLess(rel(r["body"]["volume"], 60 * 40 * 8 + 500), 1e-9)
        P.face(r, f"f2/side/{ln[0]}", f"f4/side/{l2[0]}")
        s = D.add(d, "sketch", plane=top, sketch=P.rect_sketch(20, 10, 10, 10, "10", "10")[0])
        D.add(d, "extrude", sketch=s, op="cut", through=True, back=True, distance=0)
        r = P.call(self.e, d)
        self.assertEqual(r["failed"], [])
        self.assertLess(rel(r["body"]["volume"], 60 * 40 * 8 + 500 - 800), 1e-9)

    def test_a_failure_is_said_and_the_rest_goes_on(self):
        d = self.full()
        r = P.call(self.e, d)
        more = P.edge(r, (60, 40, 4))["ref"]
        D.add(d, "fillet", radius=1.5, edges=[more])
        D.set_param(d, "r", 45)                                     # no cabe
        r = P.call(self.e, d)
        self.assertEqual([f["feature"] for f in r["failed"]], ["f5"])
        self.assertIn("No cabe", r["failed"][0]["message"])
        self.assertTrue(r["body"]["valid"])
        P.face(r, "f6/round/k1")
        D.set_param(d, "r", 2)                                      # se repara volviendo atrás
        self.assertEqual(P.call(self.e, d)["failed"], [])

    def test_a_line_cut_in_two_is_followed(self):
        d = self.full()
        r = P.call(self.e, d)
        D.add(d, "fillet", radius=1, edges=[P.edge(r, (60, 20, 8))["ref"]])   # toda la arista de arriba, a la derecha
        self.assertEqual(P.call(self.e, d)["failed"], [])
        sk = d["features"][0]["sketch"]
        line = M.get(sk, "e6")
        self.assertEqual(M.xy(sk, line["a"])[0], 60)
        # se parte la línea: la mitad de arriba es hija suya
        new, rep = ED.split(sk, "e6", [0.5])
        for x in new["dims"]:
            x["driving"] = False                                    # sus cotas eran de la línea entera
        new["constraints"] = []
        d["features"][0]["sketch"] = new
        self.assertEqual(M.get(new, rep["added"][0])["from"], "e6")
        r = P.call(self.e, d)
        self.assertEqual(r["failed"], [])
        self.assertEqual(round(sum(x["length"] for x in r["rounds"]["f6"]), 6), 40)

    def test_ellipses_and_faces_that_are_not_flat_are_refused(self):
        d = self.full()
        r = P.call(self.e, d)
        s = D.add(d, "sketch", plane={"face": P.face(r, f"f4/side/{self.c}")["ref"]}, sketch=M.new_sketch())
        r = P.call(self.e, d)
        self.assertEqual([f["feature"] for f in r["failed"]], [s])
        self.assertIn("no es plana", r["failed"][0]["message"])

    def test_from_a_vector_svg_with_text(self):
        """El recorrido del §9.1: SVG con contorno, dos agujeros, un arco y un texto."""
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="80mm" height="50mm" viewBox="0 0 80 50">'
               '<rect x="5" y="5" width="70" height="40" rx="6"/><circle cx="15" cy="15" r="3.5"/>'
               '<circle cx="65" cy="15" r="3.5"/><path d="M 30 18 A 10 10 0 0 1 50 18 Z"/>'
               '<text x="25" y="36" font-family="Arial" font-size="12">PF</text></svg>')
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "placa.svg")
            with open(p, "w", encoding="utf-8") as f:
                f.write(svg)
            d = D.new_part()
            s = SR.from_file(d, p)
            self.assertEqual(SR.state(d["sources"][0]), "ok")
        self.assertEqual(SR.state(d["sources"][0]), "missing")         # el sólido sigue con su copia del croquis
        D.add(d, "extrude", sketch=s, op="new", distance=4)
        pr = PR.profiles(d["features"][0]["sketch"])
        area = sum(PR.region_area(pr, r) for r in pr.regions)
        r = P.call(self.e, d)
        self.assertEqual(r["failed"], [])
        self.assertTrue(r["body"]["valid"])
        self.assertLess(rel(r["body"]["volume"], area * 4), 1e-7)
        cyl = [f["radius"] for f in r["topology"]["faces"] if f["kind"] == "cylinder"]
        self.assertEqual(sum(abs(x - 3.5) < 1e-6 for x in cyl), 2)      # llegan como círculos
        self.assertEqual(sum(abs(x - 6) < 1e-6 for x in cyl), 4)

    def test_linked_to_a_vector_drawing(self):
        import vector_model as VM
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "a.pfvector")
            vd = VM.new_document(400, 300)
            body = VM.rect(40, 40, 200, 120)
            vd["root"]["children"] = [VM.group([body, VM.ellipse(100, 100, 20, 20)], "Capa 1", layer=True)]

            def write():
                with open(p, "w", encoding="utf-8") as f:
                    json.dump(vd, f)
            write()
            d = D.new_part()
            s = SR.from_file(d, p)
            D.add(d, "extrude", sketch=s, op="new", distance=5)
            r = P.call(self.e, d)
            v0 = r["body"]["volume"]
            k = 25.4 / 96
            self.assertLess(rel(v0, (200 * 120 - math.pi * 400) * k * k * 5), 1e-9)
            corner = next(x for x in r["topology"]["edges"] if x["kind"] == "line" and abs(x["mid"][2] - 2.5) < 1e-9)
            D.add(d, "fillet", radius=1, edges=[corner["ref"]])
            write()
            self.assertEqual(SR.state(d["sources"][0]), "ok")            # guardar sin cambiar no avisa
            vd["root"]["children"][0]["children"][0]["w"] = 260
            write()
            self.assertEqual(SR.state(d["sources"][0]), "modified")
            before = copy.deepcopy(d)
            new = SR.refresh(d, "s1")
            self.assertEqual(d, before)                                 # nada cambia hasta aceptarlo
            r = P.call(self.e, new)
            self.assertEqual(r["failed"], [])
            self.assertLess(rel(r["body"]["volume"],
                                (260 * 120 - math.pi * 400) * k * k * 5 - (1 - math.pi / 4) * 5), 1e-9)


if __name__ == "__main__":
    unittest.main()

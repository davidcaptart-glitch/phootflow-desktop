"""Pasar una pieza de FORMS a otros programas con sus operaciones (`cad_write`). Piezas inventadas; lo de FreeCAD, solo si está."""
import copy
import dataclasses
import math
import os
import tempfile
import unittest
from unittest import mock

from cad_read import registry as R
from cad_read import solid
from cad_read.errors import CadError
from cad_write import freecad as F
from cad_write import tree as T
from forms import doc as D
from forms import engine as E
from sketch2d import model as M
from tests import forms_parts as P
from tests import freecad_run as FR


def wrap(part):
    return D.new_form(part["name"], part)


def script(doc):
    d = tempfile.mkdtemp(prefix="pf_cw_")
    t = T.describe(doc, d)
    shapes = {s["id"]: T.shape_text(s, d) for s in t["steps"] if s["type"] == "shape"}
    return t, F.write(t, shapes | {"": T.shape_text(t["steps"][-1], d)})


class Off(unittest.TestCase):
    def test_apagado_y_no_se_enciende(self):
        self.assertEqual(R.state("freecad", R.WRITE), R.OFF)
        with self.assertRaises(CadError) as e:
            R.turn("freecad", R.WRITE, True)
        self.assertEqual(e.exception.code, "waiting")
        with self.assertRaises(CadError) as e:
            T.save({}, "x.FCMacro")
        self.assertEqual(e.exception.code, "write_off")
        self.assertEqual(R.state("freecad", R.READ), R.MISSING)

    def test_cuentas(self):
        self.assertEqual(F.formula("alto / 2 + max(1, b)", {"alto": "p_alto", "b": "p_b"}), "((p_alto / 2) + max(1; p_b))")
        self.assertEqual(F.alias("Año"), "p_Ano")
        self.assertEqual(F.alias("x", ["p_x"]), "p_x_2")
        for bad in ("__import__('os')", "otro + 1"):
            with self.assertRaises(CadError):
                F.formula(bad, {})


@unittest.skipUnless(P.HAS, P.WHY)
class Tree(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()
        cls.addClassCleanup(cls.e.close)

    def top(self, d):
        return {"face": P.face(P.call(self.e, d), "f2/end")["ref"]}

    def full(self):
        d, *_ = P.plate(grueso=12)
        sk, _ = P.circle_sketch([((20, "cx"), (15, "cy"), None), ((45, "ancho - cy"), (15, "cy"), None)])
        f = D.add(d, "sketch", plane=self.top(d), sketch=sk)
        D.add(d, "hole", sketch=f, diameter={"expr": "diam"}, depth=None, head={"type": "bore", "d": 16, "h": 4})
        r = P.call(self.e, d)
        D.add(d, "fillet", radius={"expr": "r"}, edges=[P.edge(r, (0, 0, 6))["ref"], P.edge(r, (60, 40, 6))["ref"]])
        r = P.call(self.e, d)
        D.add(d, "chamfer", distance=1.5, edges=[next(e for e in r["topology"]["edges"] if e["kind"] == "line" and abs(e["mid"][1] - 40) < 1e-6
                                                      and abs(e["mid"][2] - 12) < 1e-6)["ref"]])
        return d

    def pocket(self):
        d, *_ = P.plate(grueso=12)
        sk = M.new_sketch()
        a = [M.add_point(sk, *q) for q in ((20, 15), (40, 15), (40, 25), (20, 25), (40, 20), (20, 20))]
        ids = [M.add_line(sk, a[0], a[1]), M.add_arc(sk, a[4], a[1], a[2]), M.add_line(sk, a[2], a[3]), M.add_arc(sk, a[5], a[3], a[0])]
        for i in range(4):
            M.add_constraint(sk, "tangent", [ids[i], ids[(i + 1) % 4]])
        M.add_constraint(sk, "horizontal", [ids[0]])
        M.add_constraint(sk, "horizontal", [a[4], a[5]])
        M.add_constraint(sk, "fixed", [a[5]])
        M.add_dim(sk, "horizontal", [a[5], a[4]], value={"expr": "cx"}, driving=True)
        M.add_dim(sk, "radius", [ids[1]], value={"expr": "diam / 2"}, driving=True)
        D.add(d, "extrude", sketch=D.add(d, "sketch", plane=self.top(d), sketch=sk), op="cut", distance={"expr": "-grueso / 3"})
        s2, ids = P.circle_sketch([((50, "ancho - 10"), (8, "8"), (3, "3")), ((10, "10"), (32, "32"), (2, "2"))])
        g = D.add(d, "sketch", plane=self.top(d), sketch=s2)
        D.add(d, "extrude", sketch=g, op="cut", through=True, back=True, distance=1, pick=[ids[0]])
        D.add(d, "hole", sketch=g, centers=[ids[1]], diameter=4, depth=5)
        return d

    def side(self):
        d, *_ = P.plate(grueso=20)
        for x, r in ((59, (7, "7")), (70, None)):
            face = next(f for f in P.call(self.e, d)["topology"]["faces"] if f.get("frame") and abs(f["frame"]["n"][0] - 1) < 1e-9 and f["frame"]["o"][0] > x)
            sk, _ = P.circle_sketch([((20, "alto / 2"), (10, "grueso / 2"), r)])
            f = D.add(d, "sketch", plane={"face": face["ref"]}, sketch=sk)
            if r:
                D.add(d, "extrude", sketch=f, op="add", distance="cy")
            else:
                D.add(d, "hole", sketch=f, diameter=5, depth=10, head={"type": "sink", "d": 9, "angle": 90})
        return d

    def test_descripcion(self):
        t = T.describe(wrap(self.full()), tempfile.mkdtemp(prefix="pf_cw_"))
        self.assertEqual([s["type"] for s in t["steps"]], ["sketch", "extrude", "sketch", "hole", "fillet", "chamfer"])
        self.assertEqual((t["lost"], t["params"]["ancho"]["value"], t["steps"][1]["distance"]), ([], 60, {"value": 12.0, "expr": "grueso"}))
        self.assertEqual([len(s["edges"]) for s in t["steps"][4:]], [2, 1])
        self.assertTrue(t["steps"][4]["refs"] and t["steps"][2]["ref"]["face"])
        self.assertAlmostEqual(t["steps"][1]["after"]["volume"], 60 * 40 * 12, 6)
        self.assertLess(t["steps"][3]["after"]["volume"], 60 * 40 * 12 - 2 * math.pi * 25 * 8)

    def shelled(self):
        """Vaciada (no se pasa) y luego taladrada por abajo (sí): (pieza, cuántas operaciones van en la forma)."""
        d, *_ = P.plate(grueso=12)
        top = self.top(d)
        D.add(d, "shell", thickness=2, faces=[top["face"]])
        n = len(d["features"])
        bottom = {"face": P.face(P.call(self.e, d), "f2/start")["ref"]}
        sk, _ = P.circle_sketch([((20, "cx"), (-15, "cy"), None)])
        D.add(d, "hole", sketch=D.add(d, "sketch", plane=bottom, sketch=sk), diameter=4, depth=None)
        return d, n

    def test_lo_que_no_pasa_va_como_forma(self):
        d, n = self.shelled()
        t = T.describe(wrap(d), tempfile.mkdtemp(prefix="pf_cw_"))
        self.assertEqual([s["type"] for s in t["steps"]], ["shape", "sketch", "hole"])
        self.assertEqual((len(t["steps"][0]["of"]), len(t["lost"])), (n, 1))
        self.assertIn("todavía no se pasa", t["lost"][0]["why"])

    def test_guion_es_python_y_se_puede_guardar_encendido(self):
        p = R.KNOWN["freecad"]
        path = os.path.join(tempfile.mkdtemp(prefix="pf_cw_"), "Pieza ñ.FCMacro")
        with mock.patch.dict(R.KNOWN, freecad=dataclasses.replace(p, write=dataclasses.replace(p.write, waiting=""))):
            r = T.save(wrap(self.pocket()), path)
        self.assertEqual((r["version"], r["lost"]), ("26.3", []))
        with open(path, encoding="utf-8") as f:
            compile(f.read(), path, "exec")

    # --- en FreeCAD de verdad
    def same(self, part, changes=(), kinds=()):
        """Rehace la pieza en FreeCAD, cambia allí cada parámetro y compara con FORMS haciendo lo mismo, en los dos sentidos."""
        t, text = script(wrap(part))
        names = F.Script(t, {}).names
        r = FR.run(text, [[["param", names[k], v]] for k, v in changes])
        self.assertNotIn("error", r)
        self.assertTrue(r["ok"], r["notes"])
        q = copy.deepcopy(part)
        for n, out in enumerate(r["runs"]):
            if n:
                D.set_param(q, *changes[n - 1])
            work = tempfile.mkdtemp(prefix="pf_cw_")
            want = T.describe(wrap(q), work)["steps"][-1]["after"]
            self.assertEqual((out["valid"], out["bad"]), (True, []))
            self.assertLess(abs(out["volume"] - want["volume"]), 1e-6 * want["volume"], n)
            self.assertLessEqual(solid.run({"apart": [[want["file"]], [out["path"]]]}, work)["apart"][0], 0.01)
        for k in kinds:
            self.assertIn("PartDesign::" + k, r["kinds"])
        return r

    @unittest.skipUnless(FR.HAS, FR.WHY)
    def test_freecad_completa(self):
        self.same(self.full(), [("ancho", 90), ("diam", 8), ("grueso", 15)], ("Pad", "Hole", "Fillet", "Chamfer"))

    @unittest.skipUnless(FR.HAS, FR.WHY)
    def test_freecad_cortes(self):
        self.same(self.pocket(), [("diam", 8), ("grueso", 18), ("ancho", 75)], ("Pocket", "Hole"))

    @unittest.skipUnless(FR.HAS, FR.WHY)
    def test_freecad_cara_de_lado(self):
        self.same(self.side(), [("cy", 22), ("grueso", 24), ("ancho", 80)])

    @unittest.skipUnless(FR.HAS, FR.WHY)
    def test_freecad_con_forma(self):
        r = self.same(self.shelled()[0], kinds=("Hole",))
        self.assertIn("Vaciar", " ".join(r["notes"]))

    @unittest.skipUnless(FR.HAS, FR.WHY)
    def test_freecad_si_no_cuadra_deja_la_forma(self):
        t, _ = script(wrap(self.full()))
        t["steps"][3]["diameter"]["value"], t["steps"][3]["diameter"]["expr"] = 9.0, None
        d = tempfile.mkdtemp(prefix="pf_cw_")
        r = FR.run(F.write(t, {"": T.shape_text(t["steps"][-1], d)}))
        self.assertFalse(r["ok"])
        self.assertIn("el volumen no cuadra", " ".join(r["notes"]))
        self.assertLess(abs(r["runs"][0]["volume"] - t["steps"][-1]["after"]["volume"]), 1e-3)


if __name__ == "__main__":
    unittest.main()

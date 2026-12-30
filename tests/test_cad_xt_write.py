"""El escritor de Parasolid (D-521, D-545): lo que escribe, y que nuestro lector lo recupera igual. No demuestra que lo abra otro programa."""
import dataclasses
import math
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cad_read import brep, occt_neutral, solid, xt, xt_write
from cad_read import convert as C
from cad_read import registry as R
from cad_read.errors import CadError
from tests import forms_parts as FP


def tube(shell: int = 0, r: float = 5.0, flip: bool = False) -> dict:
    """Un cilindro como lo da `occt_neutral`: sin costura, con dos vueltas enteras sin vértices."""
    def ring(z):
        return {"curve": {"type": "circle", "p": [0, 0, z], "axis": [0, 0, 1], "x": [1, 0, 0], "r": r}, "flip": False, "a": None, "b": None,
                "tol": 0.0, "range": [0, math.tau]}
    side = {"type": "cylinder", "p": [0, 0, 0], "axis": [0, 0, 1], "x": [1, 0, 0], "r": r}
    lid = {"type": "plane", "p": [0, 0, 20], "axis": [0, 0, 1], "x": [1, 0, 0]}
    return {"vertices": [], "edges": [ring(0.0), ring(20.0)], "faces": [
        {"surface": side, "flip": flip, "shell": shell, "loops": [[[0, True]], [[1, False]]]},
        {"surface": lid, "flip": flip, "shell": shell, "loops": [[[1, True]]]},
        {"surface": {**lid, "p": [0, 0, 0]}, "flip": not flip, "shell": shell, "loops": [[[0, False]]]}]}


class TestText(unittest.TestCase):
    def test_the_file_says_who_wrote_it(self):
        b = xt_write.write([tube()])
        head, _, rest = b.partition(b"**END_OF_HEADER")
        self.assertIn(b"APPL=PhootFlow;", head)
        self.assertIn(b"SCH=SCH_1200000_12006;", head)
        for other in (b"SolidWorks", b"Siemens", b"NX", b"Solid Edge", b"Unigraphics"):
            self.assertNotIn(other.lower(), b.lower())
        self.assertIn(b"T51 : TRANSMIT FILE created by modeller version 1200000", rest)

    def test_the_version_is_data_and_the_oldest_goes_first(self):
        self.assertEqual(xt_write.write([tube()]), xt_write.write([tube()], "12.0"))
        self.assertEqual(xt_write.OLDEST, "12.0")
        self.assertEqual([v["id"] for v in R.versions("parasolid")], list(xt_write.VERSIONS))
        with mock.patch.dict(xt_write.VERSIONS, {"99.0": (9900000, "SCH_9900000_99000")}):
            b = xt_write.write([tube()], "99.0")
        self.assertIn(b"SCH=SCH_9900000_99000;", b)
        self.assertNotIn(b"1200000", b)
        with self.assertRaises(CadError) as e:
            xt_write.write([tube()], "7.0")
        self.assertEqual(e.exception.code, "no_version")

    def test_lines_never_lose_a_space(self):
        for line in xt_write.write([tube()]).split(b"\n")[:-2]:            # el último da igual
            self.assertLessEqual(len(line), 80)
            self.assertFalse(line.endswith(b" ") and line.strip())
        self.assertEqual(xt_write._lines("a" * 79 + " b ").replace("\n", ""), "a" * 79 + " b ")

    def test_topology_as_the_reference_asks(self):
        x = xt.read(xt_write.write([tube()]))
        body = x.get(1)
        self.assertEqual((body.kind, body["body_type"], body["state"]), ("BODY", 1, 1))
        void, full = x.chain(body["region"])
        self.assertEqual((void["type"], full["type"]), ("V", "S"))              # la primera, el vacío de fuera
        self.assertEqual((x.get(void["shell"])["body"], x.get(full["shell"])["body"]), (0, 1))
        self.assertEqual(body["shell"], full["shell"])
        self.assertEqual(len(list(x.chain(x.get(full["shell"])["face"]))), 3)
        self.assertEqual(len(list(x.chain(x.get(void["shell"])["front_face"], "next_front"))), 3)
        ids = [n["node_id"] for n in x.nodes.values() if n.get("node_id")]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(max(ids), body["highest_node_id"])
        for e in x.chain(body["edge"]):
            self.assertEqual(x.get(e["fin"])["sense"], "+")

    def test_several_bodies_and_closed_hollows(self):
        x = xt.read(xt_write.write([tube(), tube(r=3.0)]))
        self.assertEqual((x.get(1).kind, x.get(1)["n_entries"], len(brep.solids(x))), ("POINTER_LIS_BLOCK", 2, 2))
        big, small = tube(), tube(1, 2.0, True)
        for f in small["faces"]:
            f["loops"] = [[[i + 2, not d] for i, d in reversed(q)] for q in f["loops"]]
        both = {"vertices": [], "edges": big["edges"] + small["edges"], "faces": big["faces"] + small["faces"]}
        x = xt.read(xt_write.write([both]))
        self.assertEqual([r["type"] for r in x.chain(x.get(1)["region"])], ["V", "S", "V"])

    def test_an_edge_belongs_to_two_faces(self):
        a, b = (0, 0, 0, True), (1, 0, 0, False)
        occt_neutral._two([a, b])
        for bad, why in (([a, b, a, b], "se toca a sí misma"), ([a], "no separa"), ([a, a], "no separa")):
            with self.assertRaisesRegex(ValueError, why):
                occt_neutral._two(bad)

    def test_what_does_not_fit_is_refused(self):
        far = tube()
        far["faces"][0]["surface"]["p"] = [0, 0, 600_000.0]
        for bad, code in (([], "no_solid"), ([far], "too_big")):
            with self.assertRaises(CadError) as e:
                xt_write.write(bad)
            self.assertEqual(e.exception.code, code)


@unittest.skipUnless(FP.HAS, FP.WHY)
class TestThereAndBack(unittest.TestCase):
    """Con el interruptor puesto a la fuerza: en el programa está apagado y no se puede encender."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        p = R.KNOWN["parasolid"]
        cls.on = mock.patch.dict(R.KNOWN, parasolid=dataclasses.replace(p, write=dataclasses.replace(p.write, versions=(R.Version("12.0", "prueba"),))))
        cls.on.start()
        cls.engine = FP.E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.engine.close()
        cls.on.stop()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def trip(self, source: str) -> dict:
        r = C.convert(source, source + ".x_t", "parasolid", engine=self.engine)
        self.assertLess(r["difference"]["apart"], 1e-3)
        self.assertEqual(r["version"], "12.0")
        return r

    def step(self, name: str, make: str) -> str:
        """Una forma hecha con OCCT en su proceso, guardada en STEP."""
        import subprocess
        packages = FP.E.find()
        path = os.path.join(self.dir, name + ".step")
        code = ("import sys;sys.path.insert(0,sys.argv[1])\nfrom OCP.gp import *\nfrom OCP.BRepPrimAPI import *\nfrom OCP.BRepAlgoAPI import *\n"
                f"from OCP.STEPControl import *\ns={make}\nw=STEPControl_Writer();w.Transfer(s,STEPControl_AsIs);w.Write(sys.argv[2])")
        with FP.E.clean_dlls():
            subprocess.run([FP.E.python_of(packages), "-I", "-c", code, packages, path], check=True, capture_output=True)
        return path

    def test_round_things_without_seams(self):
        at = "gp_Ax2(gp_Pnt(3,4,5),gp_Dir(1,2,3))"
        for name, make, volume in (
                ("bola", f"BRepPrimAPI_MakeSphere({at},7.).Shape()", 4 / 3 * math.pi * 343),
                ("rosco", f"BRepPrimAPI_MakeTorus({at},9.,2.).Shape()", 2 * math.pi ** 2 * 9 * 4),
                ("punta", f"BRepPrimAPI_MakeCone({at},5.,0.,9.).Shape()", math.pi * 25 * 3),
                ("cono", f"BRepPrimAPI_MakeCone({at},5.,2.,9.).Shape()", math.pi * 3 * (25 + 10 + 4))):
            with self.subTest(name):
                self.assertAlmostEqual(self.trip(self.step(name, make))["volume"] / volume, 1, delta=1e-6)

    def test_a_crossing_that_is_not_exact_goes_with_its_tolerance(self):
        src = self.step("cruce", "BRepAlgoAPI_Cut(BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0,0,-20),gp_Dir(0,0,1)),6.,40.).Shape(),"
                                 "BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(-20,1,0),gp_Dir(1,0,0)),4.,40.).Shape()).Shape()")
        self.trip(src)

    def test_a_part_made_in_forms(self):
        from forms import doc as D
        from forms import out
        from tests.test_forms_out import box
        doc = D.new_form("Placa")
        box(D.first(doc), 0, 0, 60, 40, 20)
        path = os.path.join(self.dir, "placa.step")
        out.save(self.engine, out.tree(doc, self.dir), path)
        r = self.trip(path)
        self.assertEqual(r["format"], "parasolid")
        self.assertAlmostEqual(r["volume"], 48000, delta=1e-2)
        with open(path + ".x_t", "rb") as f:
            self.assertEqual(len(solid.brep.solids(xt.read(f.read()))), r["solids"])


if __name__ == "__main__":
    unittest.main()

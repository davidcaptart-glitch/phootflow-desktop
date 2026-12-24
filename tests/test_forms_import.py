"""FORMS: traer STEP e IGES como cuerpo. Archivos sintéticos hechos aquí mismo."""
import collections
import copy
import math
import os
import shutil
import tempfile
import threading
import unittest

import numpy as np

from forms import doc as D
from forms import engine as E
from forms import export as X
from forms import gestures as G
from forms import importer as I
from forms import session as SS
from tests import forms_parts as P

BODY = 40 * 30 * 10 - math.pi * 25 * 10


@unittest.skipUnless(P.HAS, P.WHY)
class Importar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine(test=True)
        cls.t = tempfile.TemporaryDirectory()
        r = cls.e.call("_samples", {"gap": 0.005})
        for n in ("conjunto.step", "caras.igs", "abierta.igs", "separada.igs"):
            shutil.copy(os.path.join(r["dir"], n), cls.t.name)

    @classmethod
    def tearDownClass(cls):
        cls.e.close()
        cls.t.cleanup()

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.f = self.dir.name

    def file(self, n):
        return os.path.join(self.t.name, n)

    def session(self, part):
        s = SS.Session(self.e, D.new_form("X", part), {"deflection": 0.1, "angle": 15}, self.f)
        s.rebuild()
        self.assertEqual((s.error, s.failed), ("", []))
        return s

    def test_a_step_assembly_and_working_on_it(self):
        r = I.look(self.e, self.file("conjunto.step"))
        self.assertEqual([(b["name"], b["color"], b["valid"], b["tol"]) for b in r["bodies"]],
                         [("Tapa grande ñ", "#FF0000", True, None)] + [("Clavija", "#0000FF", True, None)] * 2)
        self.assertIn("trae 3 cuerpos", I.notes(r)[0])
        self.assertEqual(I.describe(r["bodies"][0]), "Tapa grande ñ · 40 × 30 × 10 mm · sólido")
        self.assertEqual(sorted(tuple(round(v, 4) for v in b["bbox"][0]) for b in r["bodies"][1:]),
                         [(97, -25, -3), (97, -3, 0)])                          # la copia, girada en su sitio
        part = D.new_part()
        f = I.bring(part, r, 0, self.f)
        s = self.session(part)
        self.assertLess(abs(s.shown["body"]["volume"] / BODY - 1), 1e-9)
        top = next(x for x in s.shown["topology"]["faces"] if x["kind"] == "plane" and x["frame"]["n"] == [0, 0, 1])
        s.change("Empujar", lambda d: G.push(d, top, 5))                        # encima se trabaja como en cualquiera
        self.assertEqual(s.failed, [])
        self.assertLess(abs(s.shown["body"]["volume"] / (BODY * 1.5) - 1), 1e-9)
        rep = X.export(self.e, s.part, os.path.join(self.f, "fuera.step"), files=self.f)
        self.assertLess(rep["error"], 1e-6)
        os.remove(os.path.join(self.f, *D.get(s.part, f)["file"].split("/")))     # sin su copia se dice
        self.e.call("forget")
        self.assertEqual([x["code"] for x in s.rebuild()["failed"]][0], "lost")

    def test_the_biggest_one_not_being_a_solid_is_said(self):
        b = {"name": "", "color": "", "valid": True, "repaired": False, "tol": 0.01, "free": 0, "area": 5, "bbox": [[0, 0, 0], [1, 2, 3.5]]}
        r = {"format": "IGES", "unit": "MM", "bodies": [b, {**b, "valid": False, "area": 90, "bbox": [[0, 0, 0], [80, 50, 3]]}]}
        self.assertIn("El más grande (Cuerpo 2, 80 × 50 × 3 mm) está cerrado, pero no es un sólido válido", "\n".join(I.notes(r)))
        self.assertEqual(I.why(b), "")
        self.assertNotIn("más grande", "\n".join(I.notes({**r, "bodies": [b, b]})))

    def test_iges_is_sewn(self):
        r = I.look(self.e, self.file("caras.igs"))
        self.assertEqual((len(r["bodies"]), r["unit"]), (1, "MM"))
        b = r["bodies"][0]
        self.assertTrue(b["valid"])
        self.assertLess(abs(b["volume"] / BODY - 1), 1e-6)
        self.assertEqual((b["kinds"], b["exact"]), ({"plane": 6, "cylinder": 1}, True))      # llegan como B-spline
        part = D.new_part()
        I.bring(part, r, 0, self.f)
        s = self.session(part)
        faces = s.shown["topology"]["faces"]
        normals = sorted(tuple(round(c) + 0 for c in x["frame"]["n"]) for x in faces if x["kind"] == "plane")
        self.assertEqual(normals, sorted([(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)]))
        top = next(x for x in faces if x["kind"] == "plane" and x["frame"]["n"][2] > 0.9)
        self.assertEqual(len(s.shown["topology"]["edges"]), 14)                   # sin trozos sueltos
        s.change("Cortar", lambda d: G.pull(d, G.draw_rect(d, top, (2, 2), (8, 8)), -4))
        self.assertEqual(s.failed, [])
        self.assertLess(abs(s.shown["body"]["volume"] / (BODY - 144) - 1), 1e-6)
        cyl = next(x for x in s.shown["topology"]["faces"] if x["kind"] == "cylinder")
        self.assertAlmostEqual(cyl["radius"], 5, 6)

    def test_the_gap_decides_the_tolerance(self):
        r = I.look(self.e, self.file("separada.igs"))
        b = r["bodies"][0]
        self.assertEqual((len(r["bodies"]), b["tol"], b["free"], b["valid"]), (1, 0.01, 0, True))
        self.assertIn("0,01 mm", " ".join(I.notes(r)))
        self.assertIn("cosido a 0,01 mm", I.describe(b))

    def test_an_open_one_is_only_a_reference(self):
        r = I.look(self.e, self.file("abierta.igs"))
        b = r["bodies"][0]
        self.assertFalse(b["valid"])
        self.assertTrue(b["free"] and len(b["open"]) == b["free"] and "solo como referencia" in I.describe(b))
        part = D.new_part()
        f = I.bring(part, r, 0, self.f)
        self.assertTrue(D.get(part, f)["ref"])
        s = self.session(part)
        self.assertIsNone(s.shown["body"])
        self.assertGreater(s.shown["refs"][f]["tris"], 10)

    def test_refresh_keeps_the_faces_that_are_the_same(self):
        path = os.path.join(self.f, "pieza.step")
        d, _, _ = P.plate()
        X.export(self.e, d, path)
        part = D.new_part()
        f = I.bring(part, I.look(self.e, path), 0, self.f)
        s = self.session(part)
        s.change("Redondear", lambda p: G.round_edges(p, [P.edge(s.shown, (0, 0, 4))], 1))
        s.change("Redondear", lambda p: G.round_edges(p, [P.edge(s.shown, (60, 40, 4))], 2))
        self.assertEqual(I.state(part["sources"][0]), "ok")
        sk, _ = P.circle_sketch([((20, "cx"), (15, "cy"), None)])                # el original gana un taladro
        D.add(d, "hole", sketch=D.add(d, "sketch", sketch=sk, offset=8), diameter="diam", depth=None)
        X.export(self.e, d, path)
        self.assertEqual(I.state(part["sources"][0]), "modified")
        before = copy.deepcopy(s.part)
        new, rep = I.refresh(self.e, s.part, f, self.f)
        self.assertEqual(s.part, before)
        self.assertEqual(rep, {"same": 4, "new": 3, "gone": 2})                   # las dos tapas ahora tienen un agujero
        s.change("Actualizar", lambda p: p.update(new))
        self.assertEqual(s.failed, [])                                            # los redondeos van entre paredes
        self.assertEqual(len(s.shown["rounds"]), 2)
        D.set_param(d, "ancho", 70)                                               # una pared se mueve: se dice
        X.export(self.e, d, path)
        new, rep = I.refresh(self.e, s.part, f, self.f)
        s.change("Actualizar", lambda p: p.update(new))
        self.assertTrue(s.failed and all(x["code"] in ("lost", "doubt") for x in s.failed))
        os.remove(path)
        self.assertEqual(I.state(s.part["sources"][0]), "missing")

    def test_a_plate_full_of_holes_and_cancelling(self):
        n = 12
        at = self.e.call("_holes", {"n": n, "boxes": 201})["dir"]
        for x in ("chapa.step", "muchos.step"):
            shutil.copy(os.path.join(at, x), self.f)
        said = []
        r = I.look(self.e, os.path.join(self.f, "chapa.step"), lambda v, s: said.append((v, s)))
        b = r["bodies"][0]
        self.assertEqual((b["valid"], b["repaired"], b["kinds"]), (True, False, {"plane": 6, "cylinder": n * n}))
        self.assertAlmostEqual(b["volume"], 3 * ((6 * n) ** 2 - n * n * math.pi * 4), delta=1e-3)
        self.assertEqual([v for v, _ in said], sorted(v for v, _ in said))         # el avance no vuelve atrás
        s = self.session(D.new_part())
        stop = threading.Event()
        stop.set()
        with self.assertRaises(E.EngineError):                                    # cancelar al ponerla: no ha pasado nada
            s.change("Importar", lambda p: I.bring(p, r, 0, self.f), cancel=stop)
        self.assertEqual((s.part["features"], s._undo, s.error), ([], [], ""))
        s.change("Importar", lambda p: I.bring(p, r, 0, self.f))
        tp = s.shown["topology"]
        self.assertEqual((s.failed, len(tp["faces"]), len(tp["edges"])), ([], n * n + 6, 2 * n * n + 12))
        rim = next(e for e in tp["edges"] if e["kind"] == "circle")
        self.assertEqual((rim["ref"]["of"], "twins" in rim["ref"]), (1, False))    # cada borde se distingue de los demás
        s.change("Redondear", lambda p: G.round_edges(p, [rim], 0.5))
        self.assertEqual(s.failed, [])
        with self.assertRaises(E.EngineError) as c:                               # se dice sin más, y con palabras
            I.look(self.e, os.path.join(self.f, "muchos.step"))
        self.assertEqual(str(c.exception), "El archivo trae 201 cuerpos: como mucho 200")

    def same(self, a, b, tol=1e-7):
        """Dos resultados del motor, iguales: nombres y referencias, tal cual; medidas, a `tol`."""
        if isinstance(a, dict):
            self.assertEqual(set(a), set(b))
            for k in a:
                self.same(a[k], b[k], tol)
        elif isinstance(a, (list, tuple)):
            self.assertEqual(len(a), len(b))
            for x, y in zip(a, b):
                self.same(x, y, tol)
        elif isinstance(a, float) and isinstance(b, (int, float)):
            self.assertLessEqual(abs(a - b), tol * max(1.0, abs(a)))
        else:
            self.assertEqual(a, b)

    def test_reusing_gives_the_same_as_starting_over(self):
        """Una chapa con cientos de agujeros, cambiada de muchas maneras: lo que sale aprovechando lo calculado es lo mismo que haciéndolo todo."""
        n = 18
        shutil.copy(os.path.join(self.e.call("_holes", {"n": n, "boxes": 1})["dir"], "chapa.step"), self.f)
        r = I.look(self.e, os.path.join(self.f, "chapa.step"))
        s = self.session(D.new_part())
        s.change("Importar", lambda p: I.bring(p, r, 0, self.f))

        def face(z):
            return max((f for f in s.shown["topology"]["faces"] if f["kind"] == "plane" and abs(f["frame"]["n"][2] - z) < 1e-9), key=lambda f: f["area"])

        def at(f, p):
            q = [a - b for a, b in zip(p, f["frame"]["o"])]
            return tuple(sum(a * b for a, b in zip(q, f["frame"][k])) for k in "xy")

        def rim(top=True):
            return next(e for e in s.shown["topology"]["edges"] if e["kind"] == "circle" and e["ref"] and abs(e["center"][2] - 3 * top) < 1e-6)

        def corner():
            return next(e for e in s.shown["topology"]["edges"] if e["kind"] == "line" and e["ref"] and abs(e["length"] - 3) < 1e-6)
        steps = [
            ("ciego", lambda p: G.drill(p, face(1), at(face(1), (6, 6, 3)), 1.0, 1.5)),
            ("pasante", lambda p: G.drill(p, face(1), at(face(1), (12, 6, 3)), 1.2)),
            ("mordiendo a otro", lambda p: G.drill(p, face(1), at(face(1), (15, 11.2, 3)), 1.6)),
            ("en el borde", lambda p: G.drill(p, face(1), at(face(1), (0, 6, 3)), 1.0)),
            ("esquina", lambda p: G.round_edges(p, [corner()], 0.6)),
            ("boca", lambda p: G.bevel(p, [rim()], 0.3)),
            ("más gruesa", lambda p: G.push(p, face(-1), 1.0)),
            ("otra medida", lambda p: next(f for f in p["features"] if f["type"] == "hole").update(diameter=1.4)),
        ]
        patched = {}
        for name_, fn in steps:
            with self.subTest(name_):
                fast = s.change(name_, fn)
                self.assertEqual((s.error, s.failed), ("", []))
                self.e.call("forget")
                slow = s.rebuild()
                self.assertTrue(slow["body"]["valid"])
                for k in ("body", "bodies", "topology"):
                    self.same(fast[k], slow[k])
                self.assertEqual(len(fast["mesh"]["faces"]), len(slow["mesh"]["faces"]))
                a, b = (G.Shown(x) for x in (fast, slow))
                for x in (a, b):                                                # la malla, cerrada y con el volumen de la pieza
                    t = x.pos[x.tri].astype(float)
                    v = float((t[:, 0] * np.cross(t[:, 1], t[:, 2])).sum() / 6)
                    self.assertAlmostEqual(v / slow["body"]["volume"], 1, delta=2e-3)
                    name = {}
                    k = np.array([name.setdefault(tuple(np.round(q, 3)), len(name)) for q in x.pos.tolist()])[x.tri]
                    k = k[(k[:, 0] != k[:, 1]) & (k[:, 1] != k[:, 2]) & (k[:, 2] != k[:, 0])]
                    way = collections.Counter(p for t in k.tolist() for p in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])))
                    self.assertEqual([p for p in way if way[p] != way[p[::-1]]], [])     # cada lado, con su pareja: ni rendijas ni solapes
                patched[name_] = fast["mesh"]["patched"]
                self.assertEqual(slow["mesh"]["patched"], 0)
        self.assertGreaterEqual(sum(1 for v in patched.values() if v), 6, patched)      # y de verdad se ha aprovechado

    def test_what_changed_is_really_checked(self):
        """Comprobar solo lo que cambia no da por bueno lo que no lo es: lo dudoso se mira entero."""
        r = self.e.call("_spoiled", {"n": 18})
        self.assertEqual({k: r[k] for k in ("good", "crossed", "outside", "inside", "open")},
                         {"good": [True, True], "crossed": [False, False], "outside": [False, False], "inside": [False, False], "open": [False, False]})

    def test_typing_shows_the_tool_and_stops_the_sum(self):
        part = D.new_part()
        shutil.copy(os.path.join(self.e.call("_holes", {"n": 18, "boxes": 1})["dir"], "chapa.step"), self.f)
        r = I.look(self.e, os.path.join(self.f, "chapa.step"))
        s = self.session(part)
        s.change("Importar", lambda p: I.bring(p, r, 0, self.f))
        top = next(f for f in s.shown["topology"]["faces"] if f["kind"] == "plane" and f["frame"]["n"][2] > 0.9)
        q = [a - b for a, b in zip((6, 6, 3), top["frame"]["o"])]
        c = tuple(sum(a * b for a, b in zip(q, top["frame"][k])) for k in "xy")
        s.change("Agujero", lambda p: G.drill(p, top, c, 1.0, 1.5))
        fid, doc, shown = s.part["features"][-1]["id"], copy.deepcopy(s.doc), s.shown
        got = s.peek(lambda p: D.get(p, fid).update(diameter=2.0), fid)
        pos = G.refs({"dir": got["dir"], "tool": {"t": got["tool"]}}, "tool")["t"][0]
        self.assertAlmostEqual(float(np.ptp(pos[:, 0])), 2.0, delta=0.05)          # la broca de 2 mm, sin tocar la pieza
        self.assertEqual((s.doc, s.shown is shown), (doc, True))
        edge = next(e for e in s.shown["topology"]["edges"] if e["kind"] == "line" and e["ref"])
        s.change("Redondeo", lambda p: G.round_edges(p, [edge], 0.5))
        self.assertIsNone(s.peek(lambda p: None, s.part["features"][-1]["id"]))     # un redondeo no tiene herramienta que enseñar
        pid, soft, n = self.e.pid, threading.Event(), len(s._undo)
        soft.set()
        with self.assertRaises(E.EngineError) as e:
            s.change("Medida", lambda p: D.get(p, fid).update(diameter=1.8), soft=soft)
        self.assertEqual((e.exception.code, self.e.pid), ("cancelled", pid))       # el motor sigue vivo, con lo que sabe
        self.assertEqual((D.get(s.part, fid)["diameter"], len(s._undo), s.stale), (1.8, n + 1, True))      # y lo escrito, escrito
        s.rebuild()
        self.assertEqual((s.stale, s.failed), (False, []))

    def test_bad_files(self):
        for n, data in (("a.step", b"\0" * 900), ("b.igs", b"hola"), ("c.obj", b"")):
            p = os.path.join(self.f, n)
            with open(p, "wb") as f:
                f.write(data)
            with self.assertRaises((ValueError, E.EngineError)):
                I.look(self.e, p)
        part = D.new_part()
        for bad in ("../../x.brep", "cuerpos/../x.brep", "C:/x.brep", None):
            part["features"] = [{"id": "f1", "type": "import", "file": bad}]
            self.assertIn("mal apuntado", D.plan(part, files=self.f)["steps"][0]["error"])


if __name__ == "__main__":
    unittest.main()

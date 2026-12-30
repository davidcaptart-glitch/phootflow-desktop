"""FORMS: reconocer operaciones en una pieza traída (D-530): agujeros, chaflanes, redondeos, extrusiones y cortes. Piezas hechas aquí mismo."""
import copy
import math
import os
import tempfile
import threading
import unittest

from forms import doc as D
from forms import engine as E
from forms import export as X
from forms import gestures as G
from forms import importer as I
from forms import package as PK
from forms import recognize as R
from forms import session as SS
from forms import sketch_guess as SG
from forms import solve as SO
from tests import forms_parts as P


def lines(ps):
    return [{"k": "line", "a": a, "b": b} for a, b in zip(ps, ps[1:] + ps[:1])]


def box(x, y, w, h):
    return [lines([(x, y), (x + w, y), (x + w, y + h), (x, y + h)])]


class Croquis(unittest.TestCase):
    """El croquis que se propone para un contorno, sin motor."""

    def test_relaciones_y_cotas_justas(self):
        slot = [{"k": "line", "a": (0, -5), "b": (30, -5)}, {"k": "arc", "a": (30, -5), "b": (30, 5), "c": (30, 0), "ccw": True},
                {"k": "line", "a": (30, 5), "b": (0, 5)}, {"k": "arc", "a": (0, 5), "b": (0, -5), "c": (0, 0), "ccw": True}]
        hole = [{"k": "circle", "c": (45, 30), "r": 20}]
        for loops, ties, dims in (([slot], {"tangent", "horizontal", "fixed"}, [5, 30]), ([*box(0, 0, 90, 60), hole], {"midpoint", "horizontal", "vertical", "fixed"}, [40, 60, 90]),
                                  ([lines([(0, 0), (40, 0), (10, 30)])], {"horizontal", "fixed"}, None)):
            sk = SG.relate(SG.draw(loops))
            rep = SO.solve(sk)[1]
            self.assertEqual((rep.ok, rep.dof, rep.redundant), (True, 0, []))
            self.assertEqual({c["type"] for c in sk["constraints"]}, ties)
            if dims:
                self.assertEqual(sorted(d["value"] for d in sk["dims"]), dims)


@unittest.skipUnless(P.HAS, P.WHY)
class Reconocer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine(test=True)
        cls.t = tempfile.TemporaryDirectory()
        cls.step = os.path.join(cls.t.name, "soporte.step")
        s = cls.start()
        p = s.part
        for c in ((10, 10), (70, 10), (70, 40), (10, 40)):
            G.drill(p, cls.top(s), c, 6.0)
        G.drill(p, cls.top(s), (40, 25), 20.0, 8.0)                         # un avellanado: ancho y ciego, y otro más fino que lo atraviesa
        s.rebuild()
        G.drill(p, min(cls.ups(s), key=lambda f: f["center"][2]), (40, 25), 10.0)
        s.rebuild()
        G.round_edges(p, [x for x in s.shown["topology"]["edges"] if x["kind"] == "line" and abs(x["ends"][0][2] - x["ends"][1][2]) > 15], 5.0)
        s.rebuild()
        G.bevel(p, [x for x in s.shown["topology"]["edges"] if x["kind"] == "circle" and abs(x["radius"] - 10) < 1e-6 and x["mid"][2] > 19], 1.0)
        s.rebuild()
        G.round_edges(p, [next(x for x in s.shown["topology"]["edges"] if x["kind"] == "line" and x["mid"][2] > 19.9)], 2.0)
        s.rebuild()
        assert not s.failed, s.failed
        cls.volume = s.shown["body"]["volume"]
        X.export(cls.e, p, cls.step)

    @classmethod
    def tearDownClass(cls):
        cls.e.close()
        cls.t.cleanup()

    @classmethod
    def start(cls, w=80, h=50, z=20):
        p = D.new_part("Soporte")
        sk = P.rect_sketch(w=w, h=h, dw=str(w), dh=str(h))[0]
        D.add(p, "extrude", sketch=D.add(p, "sketch", plane="XY", sketch=sk), op="new", distance=z)
        s = SS.Session(cls.e, D.new_form("Soporte", p), {"deflection": 0.2, "angle": 15}, cls.t.name)
        s.rebuild()
        return s

    @staticmethod
    def ups(s):
        return [f for f in s.shown["topology"]["faces"] if f.get("frame") and f["frame"]["n"][2] > 0.9]

    @classmethod
    def top(cls, s):
        return max(cls.ups(s), key=lambda f: f["center"][2])

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def bring(self, path=None):
        part = D.new_part("Traída")
        fid = I.bring(part, I.look(self.e, path or self.step), 0, self.dir.name)
        return part, fid

    def session(self, part):
        s = SS.Session(self.e, D.new_form("X", part), {"deflection": 0.2, "angle": 15}, self.dir.name)
        s.rebuild()
        self.assertEqual((s.error, s.failed), ("", []))
        return s

    def test_todo_vuelve_a_ser_una_operacion_y_se_puede_cambiar(self):
        part, fid = self.bring()
        was = copy.deepcopy(part)
        got = R.propose(self.e, part, fid, self.dir.name)
        self.assertEqual(part, was)                                          # proponer no toca la pieza
        self.assertEqual(R.say(got["ops"]), "1 extrusión, 6 agujeros, 1 chaflán y 5 redondeos")
        self.assertEqual(R.left(got), "")
        self.assertEqual([(o["type"], round(o["size"], 4), o["n"]) for o in got["ops"]],
                         [("extrude", 20, 1), ("hole", 20, 1), ("hole", 6, 4), ("hole", 10, 1), ("chamfer", 1, 1), ("fillet", 5, 4), ("fillet", 2, 1)])
        new = got["part"]
        s = self.session(new)
        self.assertAlmostEqual(s.shown["body"]["volume"], self.volume, delta=1e-3)
        self.assertTrue(D.get(new, fid)["off"])                              # la que se trajo se guarda, apagada: el bloque sale de su croquis
        four = next(f for f in new["features"] if f["type"] == "hole" and f["diameter"] == 6)
        sk = D.get(new, four["sketch"])["sketch"]
        self.assertEqual((len(sk["entities"]), len(sk["dims"]), len(sk["constraints"])), (4, 4, 3))     # el primero fijo; los demás, a su distancia o alineados
        s.change("Diámetro", lambda p: D.get(p, four["id"]).update(diameter=8))
        self.assertEqual(s.failed, [])
        self.assertLess(s.shown["body"]["volume"], self.volume - 4 * math.pi * 7 * 19)
        self.assertTrue(R.touched(s.part))

    def test_deshacer_entero_o_una_a_una(self):
        part, fid = self.bring()
        was = copy.deepcopy(part)
        new = R.propose(self.e, part, fid, self.dir.name)["part"]
        self.assertEqual((R.found(new), R.target(new), R.touched(new)), (fid, "", False))
        back = copy.deepcopy(new)
        R.undo(back, fid)
        self.assertEqual({k: v for k, v in back.items() if k != "next"}, {k: v for k, v in was.items() if k != "next"})
        self.assertEqual(R.target(back), fid)                                # y se puede volver a pedir
        one = next(f for f in new["features"] if f["type"] == "hole" and f["diameter"] == 6)
        got = R.undo_one(self.e, new, one["id"], self.dir.name)
        self.assertEqual(R.say(got["ops"]), "1 extrusión, 2 agujeros, 1 chaflán y 5 redondeos")
        self.assertAlmostEqual(self.session(got["part"]).shown["body"]["volume"], self.volume, delta=1e-3)
        got = R.undo_one(self.e, got["part"], next(f["id"] for f in got["part"]["features"] if f["type"] == "chamfer"), self.dir.name)
        self.assertNotIn("chaflán", R.say(got["ops"]))                       # y la anterior sigue sin volver
        self.assertEqual([o["size"] for o in got["ops"] if o["type"] == "hole"], [10])     # el ancho acaba en ese chaflán: se queda con él
        mine = copy.deepcopy(new)
        D.add(mine, "fillet", radius=1, edges=[])
        with self.assertRaisesRegex(ValueError, "encima"):
            R.undo(mine, fid)

    def test_lo_guardado_lleva_las_dos_formas(self):
        part, fid = self.bring()
        new = R.propose(self.e, part, fid, self.dir.name)["part"]
        names = PK.needs(D.new_form("X", new), self.dir.name)
        self.assertIn(D.get(part, fid)["file"], names)
        self.assertIn(D.get(new, fid)["file"], names)

    def test_si_no_hay_nada_o_no_toca_se_dice(self):
        s = self.start()
        flat = os.path.join(self.dir.name, "cuña.step")
        p = D.new_part("Cuña")                                               # una pirámide truncada: ni detalles ni paredes rectas
        D.add(p, "extrude", sketch=D.add(p, "sketch", plane="XY", sketch=P.rect_sketch(w=80, h=50, dw="80", dh="50")[0]), op="new", distance=20)
        D.add(p, "draft", faces="sides", angle=10, plane="XY")
        X.export(self.e, p, flat)
        part, fid = self.bring(flat)
        self.assertEqual(R.propose(self.e, part, fid, self.dir.name), {"part": None, "ops": [], "left": {"fillet": 0, "chamfer": 0, "hole": 0}})
        self.assertIn("traída", R.can(s.part, s.part["features"][0]["id"]))
        D.add(part, "fillet", radius=1, edges=[])
        self.assertIn("encima", R.can(part, fid))
        self.assertEqual(R.target(part), "")

    def made(self, *ops):
        """Una pieza hecha con esos croquis, exportada, traída y reconocida."""
        p = D.new_part("P")
        for loops, plane, off, op, dist in ops:
            D.add(p, "extrude", sketch=D.add(p, "sketch", plane=plane, offset=off, sketch=SG.draw(loops)), op=op, distance=dist)
        path = os.path.join(self.dir.name, "p.step")
        X.export(self.e, p, path)
        part, fid = self.bring(path)
        return part, fid, R.propose(self.e, part, fid, self.dir.name)

    def test_extrusiones_y_cortes_con_sus_croquis_acotados(self):
        part, fid, got = self.made((box(0, 0, 80, 50), "XY", 0, "new", 30), (box(5, 5, 70, 40), "XY", 30, "cut", -26),
                                   ([[{"k": "circle", "c": (20, 25), "r": 6}]], "XY", 4, "add", 15), (box(15, 10, 20, 10), "YZ", 0, "cut", 6))
        self.assertEqual(R.say(got["ops"]), "2 extrusiones y 2 cortes")
        new = got["part"]
        for f in new["features"]:
            if f["type"] == "sketch":
                rep = SO.solve(f["sketch"])[1]
                self.assertEqual((rep.ok, rep.dof, rep.redundant), (True, 0, []))        # todo acotado, y nada de más
        s = self.session(new)
        was = s.shown["body"]["volume"]
        low = next(f for f in new["features"] if f["type"] == "extrude" and f["distance"] == -26)
        s.change("Hondo", lambda p: D.get(p, low["id"]).update(distance=-20))
        self.assertEqual(s.failed, [])
        self.assertGreater(s.shown["body"]["volume"], was + 5000)
        back = copy.deepcopy(new)
        R.undo(back, fid)
        self.assertEqual({k: v for k, v in back.items() if k != "next"}, {k: v for k, v in part.items() if k != "next"})
        one = R.undo_one(self.e, new, next(o["id"] for o in got["ops"] if D.get(new, o["id"])["seen"] == "whole"), self.dir.name)
        self.assertNotIn("off", D.get(one["part"], fid))                     # el bloque vuelve a ser el que se trajo; lo demás sigue
        self.assertEqual(R.say(one["ops"]), "1 extrusión y 2 cortes")
        self.assertAlmostEqual(self.session(one["part"]).shown["body"]["volume"], was, delta=1e-3)

    def test_con_una_cara_pintada_el_cuerpo_se_queda(self):
        part, fid = self.bring()
        part["paint"] = {"faces": [{"id": "x1", "ref": {"names": [f"{fid}/face/1"]}, "color": "#FF0000", "at": 1}]}
        got = R.propose(self.e, part, fid, self.dir.name)
        self.assertEqual(R.say(got["ops"]), "6 agujeros, 1 chaflán y 5 redondeos")
        self.assertNotIn("off", D.get(got["part"], fid))
        self.assertEqual(len(D.get(got["part"], fid)["faces"]), 6)

    def test_un_perfil_en_l_es_una_sola_extrusion(self):
        ele = [(0, 0), (50, 0), (50, 8), (8, 8), (8, 40), (0, 40)]
        _p, _f, got = self.made(([lines(ele)], "XZ", 0, "new", 30))
        self.assertEqual([(o["type"], o["size"]) for o in got["ops"]], [("extrude", 30)])
        sk = next(f for f in got["part"]["features"] if f["type"] == "sketch")
        self.assertEqual((sk["plane"], sorted(d["value"] for d in sk["sketch"]["dims"])), ("XZ", [32, 40, 42, 50]))

    def test_si_la_pieza_no_sale_igual_no_se_propone(self):
        part, fid = self.bring()
        real, was = self.e.call, copy.deepcopy(part)
        self.addCleanup(lambda: setattr(self.e, "call", real))
        self.e.call = lambda op, *a, **k: {"same": False, "failed": []} if op == "compare" else real(op, *a, **k)
        with self.assertRaisesRegex(ValueError, "se queda como estaba"):
            R.propose(self.e, part, fid, self.dir.name)
        self.assertEqual(part, was)

    def test_la_que_no_se_puede_poner_se_queda_como_forma_y_las_demas_no(self):
        part, fid = self.bring()
        real = R._write

        def write(p, op, *a):
            if op["type"] == "chamfer":
                raise ValueError("no")
            real(p, op, *a)
        R._write = write
        self.addCleanup(lambda: setattr(R, "_write", real))
        got = R.propose(self.e, part, fid, self.dir.name)
        self.assertEqual({o["type"] for o in got["ops"]}, {"hole", "fillet"})
        self.assertIn("1 chaflán", R.left(got))
        self.assertAlmostEqual(self.session(got["part"]).shown["body"]["volume"], self.volume, delta=1e-3)
        self.assertNotIn("skip", D.get(got["part"], fid))                    # no es algo que haya pedido nadie

    def test_un_intento_que_no_acaba_se_salta(self):
        calls = []

        class Motor:
            def call(self, op, data, seconds, progress, cancel):
                calls.append(list(data["avoid"]))
                if len(calls) < 3:
                    with open(data["log"], "w", encoding="utf-8") as f:
                        f.write(f"fillet 0.4 {len(calls)}")
                    if not cancel.wait(5):
                        raise AssertionError("nadie lo ha parado")
                    raise E.EngineError("cancelled")
                return {"ops": []}
        was, R.STALL = R.STALL, 0.2
        self.addCleanup(lambda: setattr(R, "STALL", was))
        self.assertEqual(R._look(Motor(), {}, lambda *_: None, None, []), {"ops": []})
        self.assertEqual(calls, [[], ["fillet 0.4 1"], ["fillet 0.4 1", "fillet 0.4"]])
        calls.clear()
        stop = threading.Event()
        stop.set()                                                           # cancelar es cancelar: no se vuelve a intentar
        with self.assertRaises(E.EngineError):
            R._look(Motor(), {}, lambda *_: None, stop, [])
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()

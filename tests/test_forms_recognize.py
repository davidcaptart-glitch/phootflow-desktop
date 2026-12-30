"""FORMS: reconocer operaciones en una pieza traída (D-530): agujeros, chaflanes, redondeos, extrusiones, cortes, revoluciones, vaciados, repeticiones y simetrías. Piezas hechas aquí mismo."""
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
        flat = os.path.join(self.dir.name, "jarrón.step")
        p = D.new_part("Jarrón")                                             # de lados curvos: ni detalles ni nada recto
        ks = [D.add(p, "sketch", plane="XY", offset=z, sketch=SG.draw([box(-w / 2, -w / 2, w, w)[0]])) for z, w in ((0, 40), (30, 60), (70, 30))]
        D.add(p, "loft", op="new", sections=[{"sketch": k} for k in ks])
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

    def turned(self, plane, ps, axis):
        """Una pieza torneada: ese perfil, alrededor de ese eje."""
        p = D.new_part("T")
        D.add(p, "revolve", sketch=D.add(p, "sketch", plane=plane, sketch=SG.draw([lines(ps)])), axis=axis, angle=360, op="new")
        return p

    def seen(self, p, *more):
        for loops, plane, off, op, dist in more:
            D.add(p, "extrude", sketch=D.add(p, "sketch", plane=plane, offset=off, sketch=SG.draw(loops)), op=op, distance=dist)
        path = os.path.join(self.dir.name, f"{p['next']}.step")
        X.export(self.e, p, path)
        part, fid = self.bring(path)
        return part, fid, R.propose(self.e, part, fid, self.dir.name)

    def only(self, part, kind):
        return next(f for f in part["features"] if f["type"] == kind)

    def test_una_pieza_torneada_es_una_revolucion(self):
        shapes = (("XZ", [(0, 0), (12, 0), (12, 20), (8, 24), (8, 50), (0, 50)], "Y"), ("XY", [(0, 10), (40, 10), (40, 16), (20, 21), (20, 25), (0, 25)], "X"),
                  ("XY", [(5, 0), (30, 0), (20, 10), (30, 20), (5, 20)], "Y"))
        for plane, ps, axis in shapes:
            part, fid, got = self.seen(self.turned(plane, ps, axis))
            self.assertIn("1 revolución", R.say(got["ops"]))
            self.assertIn("una revolución", R.scan(self.e, part, fid, self.dir.name))
            sk = self.only(got["part"], "sketch")
            rep = SO.solve(sk["sketch"])[1]
            self.assertEqual((sk["plane"], rep.ok, rep.dof, rep.redundant), (plane, True, 0, []))
            s = self.session(got["part"])
            was = s.shown["body"]["volume"]
            d = max(sk["sketch"]["dims"], key=lambda d: d["value"])
            s.change("Más larga", lambda p: next(x for x in D.get(p, sk["id"])["sketch"]["dims"] if x["id"] == d["id"]).update(value=d["value"] + 5))
            self.assertEqual(s.failed, [])
            self.assertGreater(s.shown["body"]["volume"], was + 100)
        part, _f, got = self.seen(self.turned("XZ", [(4, 0), (10, 0), (10, 30), (4, 30)], "Y"))
        self.assertEqual(R.say(got["ops"]), "1 extrusión y 1 agujero")       # un tubo se entiende mejor así

    def test_una_brida_con_agujeros_en_circulo(self):
        at = [(30 * math.cos(k * math.pi / 3), 30 * math.sin(k * math.pi / 3)) for k in range(6)]
        part, fid, got = self.seen(self.turned("XZ", [(12, 0), (40, 0), (40, 10), (20, 10), (20, 35), (12, 35)], "Y"), ([[{"k": "circle", "c": c, "r": 4}] for c in at], "XY", 10, "cut", -20))
        self.assertEqual(R.say(got["ops"]), "1 revolución, 7 agujeros y 1 repetición")
        new = got["part"]
        self.assertEqual(sorted(o["n"] for o in R.ops(new)), [1, 1, 1, 6])
        ring = self.only(new, "circular")
        one = D.get(new, ring["of"][0])
        self.assertEqual([d["value"] for d in D.get(new, one["sketch"])["sketch"]["dims"]], [30])
        s = self.session(new)
        was = s.shown["body"]["volume"]
        s.change("Ocho", lambda p: D.get(p, ring["id"]).update(count=8))
        self.assertAlmostEqual(s.shown["body"]["volume"], was - 2 * math.pi * 16 * 10, delta=1e-2)
        back = R.undo_one(self.e, new, ring["id"], self.dir.name)            # sin la repetición: los seis en un croquis
        self.assertEqual(R.say(back["ops"]), "1 revolución y 7 agujeros")
        self.assertAlmostEqual(self.session(back["part"]).shown["body"]["volume"], was, delta=1e-3)
        whole = copy.deepcopy(new)
        R.undo(whole, fid)
        self.assertEqual({k: v for k, v in whole.items() if k != "next"}, {k: v for k, v in part.items() if k != "next"})

    def test_un_vaciado_con_su_pared(self):
        def cup(floor):
            p = D.new_part("Caja")
            return self.seen(p, (box(0, 0, 80, 50), "XY", 0, "new", 30), (box(3, 3, 74, 44), "XY", 30, "cut", floor - 30), ([[{"k": "circle", "c": (20, 25), "r": 5}]], "XY", floor, "add", 10))
        _p, _f, got = cup(3)
        self.assertEqual(R.say(got["ops"]), "2 extrusiones y 1 vaciado")
        s = self.session(got["part"])
        was = s.shown["body"]["volume"]
        s.change("Pared", lambda p: self.only(p, "shell").update(thickness=5))
        self.assertEqual(s.failed, [])
        self.assertGreater(s.shown["body"]["volume"], was + 10000)
        one = R.undo_one(self.e, got["part"], self.only(got["part"], "shell")["id"], self.dir.name)
        self.assertEqual(R.say(one["ops"]), "2 extrusiones y 1 corte")
        _p, _f, got = cup(6)                                                 # el fondo, más grueso que la pared: no es un vaciado
        self.assertEqual(R.say(got["ops"]), "2 extrusiones y 1 corte")

    def test_lo_repetido_y_lo_igual_a_los_dos_lados(self):
        base = (box(0, 0, 100, 60), "XY", 0, "new", 6)
        dots = [[{"k": "circle", "c": (10 + 20 * i, 10 + 20 * j), "r": 3}] for i in range(5) for j in range(3)]
        _p, _f, got = self.seen(D.new_part("R"), base, (dots, "XY", 6, "cut", -10))
        g = self.only(got["part"], "linear")
        self.assertEqual((g["dir"], g["step"], g["count"], g["dir2"], g["step2"], g["count2"]), ("X", 20, 5, "Y", 20, 3))
        _p, _f, got = self.seen(D.new_part("R"), base, (dots[:-1], "XY", 6, "cut", -10))      # falta uno: cada uno en su sitio
        self.assertEqual(R.say(got["ops"]), "1 extrusión y 14 agujeros")
        _p, _f, got = self.seen(D.new_part("R"), base, ([*box(8, 10, 10, 20), *box(82, 10, 10, 20)], "XY", 6, "cut", -4))
        self.assertEqual((R.say(got["ops"]), self.only(got["part"], "mirror")["offset"]), ("1 extrusión, 2 cortes y 1 simetría", 50))
        _p, _f, got = self.seen(D.new_part("R"), (box(0, 0, 60, 40), "XY", 0, "new", 30), (box(10, 8, 20, 14), "XZ", 0, "add", 12), (box(10, 8, 20, 14), "XZ", -40, "add", -12))
        m = self.only(got["part"], "mirror")
        self.assertEqual((R.say(got["ops"]), m["plane"], m["offset"]), ("3 extrusiones y 1 simetría", "XZ", -20))
        s = self.session(got["part"])
        s.change("Más", lambda p: D.get(p, m["of"][0]).update(distance=20))
        self.assertAlmostEqual(s.shown["body"]["volume"], 60 * 40 * 30 + 2 * 20 * 14 * 20, delta=1e-3)

    def test_si_con_la_repeticion_no_sale_va_cada_uno_en_su_sitio(self):
        real = R.RP.within
        R.RP.within = lambda *a: {**m, "step": 19} if (m := real(*a)) else None
        self.addCleanup(lambda: setattr(R.RP, "within", real))
        _p, _f, got = self.seen(D.new_part("R"), (box(0, 0, 100, 20), "XY", 0, "new", 6), ([[{"k": "circle", "c": (10 + 20 * i, 10), "r": 3}] for i in range(5)], "XY", 6, "cut", -10))
        self.assertEqual(R.say(got["ops"]), "1 extrusión y 5 agujeros")

    @staticmethod
    def way(p, *ps, plane="XY", off=0):
        return D.add(p, "sketch", plane=plane, offset=off, sketch=SG.draw([[{"k": "line", "a": a, "b": b} for a, b in zip(ps, ps[1:])]]))

    def tied(self, part):
        """Ningún croquis se queda con algo suelto."""
        return [SO.solve(f["sketch"])[1].dof for f in part["features"] if f["type"] == "sketch"]

    def back(self, part, fid, new):
        new = copy.deepcopy(new)
        R.undo(new, fid)
        self.assertEqual({k: v for k, v in new.items() if k != "next"}, {k: v for k, v in part.items() if k != "next"})

    def test_un_tubo_doblado(self):
        p = D.new_part("Tubo")
        D.add(p, "tube", op="new", diameter=16, wall=2, bend=30, sketch=self.way(p, (0, 0), (80, 0), (80, 60), (140, 100)))
        part, fid, got = self.seen(p)
        self.assertEqual((R.say(got["ops"]), R.scan(self.e, part, fid, self.dir.name)), ("1 tubo", "un tubo"))
        new = got["part"]
        t = self.only(new, "tube")
        self.assertEqual((t["diameter"], t["wall"], self.tied(new)), (16, 2, [0]))
        s = self.session(new)
        was = s.shown["body"]["volume"]
        s.change("Pared", lambda q: self.only(q, "tube").update(wall=3))
        self.assertAlmostEqual(s.shown["body"]["volume"] / was, (8 ** 2 - 5 ** 2) / (8 ** 2 - 6 ** 2), places=6)
        self.back(part, fid, new)

    def test_un_tubo_que_no_va_por_un_plano(self):
        p = D.new_part("Tubo")
        D.add(p, "tube", op="new", diameter=10, bend=20, bends={"3": 25}, points=[[0, 0, 0], [100, 0, 0], [100, 80, 0], [100, 80, 90]])
        _p, _f, got = self.seen(p)
        t = self.only(got["part"], "tube")
        self.assertEqual((t["points"], t["bend"], t["bends"]), ([[0, 0, 0], [100, 0, 0], [100, 80, 0], [100, 80, 90]], 20, {"3": 25}))

    def test_un_codo_de_media_vuelta(self):
        for up in (True, False):
            p = D.new_part("U")
            y = 40 if up else -40
            sk = SG.draw([[{"k": "line", "a": (0, 0), "b": (50, 0)}, {"k": "arc", "a": (50, 0), "b": (50, y), "c": (50, y / 2), "ccw": up}, {"k": "line", "a": (50, y), "b": (10, y)}]])
            D.add(p, "tube", op="new", diameter=8, sketch=D.add(p, "sketch", plane="YZ", offset=7, sketch=sk))
            _p, _f, got = self.seen(p)
            self.assertEqual((R.say(got["ops"]), self.tied(got["part"])), ("1 tubo", [0]))

    def test_un_barrido(self):
        p = D.new_part("Barra")
        ps = [(8 * math.cos(k * math.pi / 3), 8 * math.sin(k * math.pi / 3)) for k in range(6)]
        a = D.add(p, "sketch", plane="YZ", offset=-10, sketch=SG.draw([lines(ps)]))
        D.add(p, "sweep", op="new", profile={"sketch": a}, sketch=self.way(p, (-10, 0), (60, 0), (60, 50), (110, 90)), bend=25)
        part, fid, got = self.seen(p)
        self.assertEqual((R.say(got["ops"]), R.scan(self.e, part, fid, self.dir.name)), ("1 barrido", "un barrido"))
        self.assertEqual(self.tied(got["part"]), [0, 0])
        s = self.session(got["part"])
        self.back(part, fid, got["part"])
        s.change("Otra forma", lambda q: D.get(q, self.only(q, "sweep")["profile"]["sketch"])["sketch"]["dims"][0].update(value=10))
        self.assertFalse(s.failed)

    def test_una_transicion_con_un_agujero(self):
        p = D.new_part("Tolva")
        ks = [D.add(p, "sketch", plane="XY", offset=z, sketch=SG.draw([b])) for z, b in ((0, box(0, 0, 80, 60)[0]), (50, box(20, 15, 30, 30)[0]))]
        D.add(p, "loft", op="new", ruled=True, sections=[{"sketch": k} for k in ks])
        part, fid, got = self.seen(p, ([[{"k": "circle", "c": (35, 30), "r": 5}]], "XY", 50, "cut", -60))
        self.assertEqual((R.say(got["ops"]), R.scan(self.e, part, fid, self.dir.name)), ("1 transición y 1 agujero", "una transición con 1 agujero"))
        self.assertEqual(self.tied(got["part"])[:2], [0, 0])
        s = self.session(got["part"])
        s.change("Más alta", lambda q: D.get(q, self.only(q, "loft")["sections"][1]["sketch"]).update(offset=60))
        self.assertFalse(s.failed)
        self.assertAlmostEqual(s.shown["body"]["bbox"][1][2] if "bbox" in s.shown["body"] else 60, 60, delta=0.1)
        self.back(part, fid, got["part"])

    def test_una_barra_doblada_no_parece_torneada(self):
        p = D.new_part("L")
        a = D.add(p, "sketch", plane="YZ", sketch=SG.draw([lines([(0, 0), (20, 0), (20, 4), (4, 4), (4, 15), (0, 15)])]))
        D.add(p, "sweep", op="new", profile={"sketch": a}, sketch=self.way(p, (0, 0), (60, 0), (60, 70)), bend=30)
        part, fid, got = self.seen(p)
        self.assertEqual((R.say(got["ops"]), R.scan(self.e, part, fid, self.dir.name)), ("2 extrusiones y 3 redondeos", "extrusiones con 3 redondeos"))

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

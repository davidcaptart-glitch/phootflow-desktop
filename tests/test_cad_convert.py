"""El conversor CAD (D-519) y su registro de programas, con piezas inventadas en `xt_maker`."""
import dataclasses
import json
import math
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cad_read import bridge as B
from cad_read import convert as C
from cad_read import registry as R
from cad_read import solid
from cad_read.errors import WORDS, CadError
from forms import engine as FE
from tests import xt_maker as M


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = t.name
        self.addCleanup(self.reset)
        self.reset()

    def reset(self):
        R._off.clear()
        R._file = ""

    def file(self, name, *streams):
        p = os.path.join(self.dir, name)
        with open(p, "wb") as f:
            f.write(M.sldprt(*streams))
        return p

    def to(self, name):
        return os.path.join(self.dir, name)

    def fails(self, code, fn, *a, **k):
        with self.assertRaises(CadError) as e:
            fn(*a, **k)
        self.assertEqual(e.exception.code, code)
        self.assertIn(code, WORDS)


class TestRegistry(Base):
    def test_six_programs_and_nobody_writes(self):
        self.assertEqual(list(R.PROGRAMS), ["solidworks", "catia", "nx", "creo", "inventor", "solidedge"])
        self.assertEqual({r["write"]["state"] for r in R.table()}, {R.MISSING})
        self.assertEqual([r["id"] for r in R.table() if r["read"]["state"] == R.ON], ["solidworks", "nx", "inventor", "solidedge"])

    def test_reading_and_writing_are_two_switches(self):
        R.turn("solidworks", R.READ, False)
        self.assertEqual((R.state("solidworks", R.READ), R.state("solidworks", R.WRITE)), (R.OFF, R.MISSING))
        p = self.file("a.sldprt", M.box().data())
        for fn in (solid.read_part, solid.read_configs):
            self.fails("read_off", fn, p)
        self.fails("read_off", solid.open_part, p, self.dir)
        self.fails("read_off", C.convert, p, self.to("a.step"))
        R.turn("solidworks", R.READ, True)
        self.assertEqual(len(solid.read_part(p)), 1)

    def test_what_does_not_exist_cannot_be_turned_on(self):
        for p in R.PROGRAMS:
            self.fails("no_writer", R.turn, p, R.WRITE, True)
            self.fails("no_writer", R.require, p, R.WRITE)
        self.fails("no_reader", R.turn, "catia", R.READ, True)
        self.fails("unknown_program", R.require, "otro", R.READ)

    def test_the_switches_are_kept_and_a_doctored_file_turns_nothing_on(self):
        R.load(self.dir)
        R.turn("solidworks", R.READ, False)
        R.load(self.dir)
        self.assertEqual(R.state("solidworks", R.READ), R.OFF)
        for text in ('{"off": [], "on": [["catia", "write"]], "catia": {"write": "encendido"}}', "{", "[]", '{"off": [3]}', '{"off": [["x", "y"]]}'):
            with open(self.to(R.FILE), "w") as f:
                f.write(text)
            R.load(self.dir)
            self.assertEqual({R.state(p, R.WRITE) for p in R.PROGRAMS}, {R.MISSING})
            self.assertEqual(R.state("catia", R.READ), R.MISSING)

    def test_extensions(self):
        self.assertEqual([p.id for p in R.of("Pieza.PRT.12")], ["nx", "creo"])
        self.assertEqual([p.id for p in R.of("a.SLDPRT")], ["solidworks"])
        self.assertEqual([[p.id for p in R.of("a" + e)] for e in (".step", ".IGS", ".stl", ".x_t", ".X_B")], [["step"], ["iges"], ["stl"], ["parasolid"], ["parasolid"]])

    def test_neutral_formats_have_their_own_two_switches(self):
        got = {r["id"]: (r["read"]["state"], r["write"]["state"]) for r in R.table(R.NEUTRAL)}
        self.assertEqual(got, {"step": (R.ON, R.ON), "iges": (R.ON, R.ON), "stl": (R.MISSING, R.ON), "parasolid": (R.ON, R.OFF)})
        R.turn("stl", R.WRITE, False)
        R.turn("parasolid", R.READ, False)
        self.fails("write_off", C.convert, self.file("a.sldprt", M.box().data()), self.to("a.stl"), "stl")
        self.fails("read_off", solid.read_parasolid, self.to("a.x_t"))
        self.fails("not_proven", R.turn, "parasolid", R.WRITE, True)          # hecho, pero sin probar en otro programa
        self.fails("write_off", C.convert, self.to("a.sldprt"), self.to("b.x_t"), "parasolid")
        self.fails("not_proven", R.version, "parasolid")                      # tampoco se ofrece su versión
        self.fails("no_version", R.version, "parasolid", "1.0")
        self.assertEqual((R.version("step"), R.versions("step")), ("", []))
        self.assertEqual([(v["id"], v["proven"]) for v in R.versions("parasolid")], [("12.0", False)])
        p = R.KNOWN["parasolid"]
        some = (R.Version("12.0"), R.Version("13.0", "uno"), R.Version("14.0", "otro"))
        with mock.patch.dict(R.KNOWN, parasolid=dataclasses.replace(p, write=dataclasses.replace(p.write, versions=some))):
            self.assertEqual((R.version("parasolid"), R.version("parasolid", "14.0")), ("13.0", "14.0"))      # la más antigua de las probadas
            self.fails("not_proven", R.version, "parasolid", "12.0")
        self.fails("write_off", C.convert, self.to("a.sldprt"), self.to("b.x_b"), "step")
        self.fails("write_off", C.convert_many, [], self.dir, "parasolid")
        self.fails("no_reader", C.convert, self.to("a.stl"), self.to("b.step"))


class TestNobodyWritesNative(Base):
    """Se intenta escribir el formato de cada programa por cada entrada: nunca sale un archivo."""

    def test_every_way_in(self):
        src = self.file("a.sldprt", M.box().data())
        made = self.to("hecho.step")
        with open(made, "wb") as f:
            f.write(b"x")
        before = sorted(os.listdir(self.dir))
        for p in R.PROGRAMS.values():
            for ext in p.parts + p.assemblies:
                for name in ("b" + ext, "b" + ext.upper()):
                    self.fails("no_writer", C.convert, src, self.to(name), "step")
                    self.fails("no_writer", C.convert, src, self.to(name), "iges")
                    self.fails("no_writer", C.convert, src, self.to(name), p.id)
                    self.fails("no_writer", C._deliver, made, self.to(name), "step")
                self.fails("no_writer", C.convert, src, self.to("b.step"), ext)
                self.fails("no_writer", C.convert_many, [src], self.dir, ext)
            self.fails("no_writer", C.convert, src, self.to("b.step"), p.id)
            self.fails("no_writer", C.convert_many, [src], self.dir, p.id)
        self.fails("no_writer", C.convert, src, self.to("b.prt.4"), "step")
        self.fails("bad_format", C.convert, src, self.to("b.txt"), "step")
        self.fails("bad_format", C.convert, src, self.to("b.igs"), "step")
        self.fails("bad_format", C.convert, src, self.to("b.step"), "dwg")
        self.assertEqual(sorted(os.listdir(self.dir)), before)

    def test_forms_does_not_write_them_either(self):
        from forms import out
        self.assertFalse({e for p in R.PROGRAMS.values() for e in p.parts + p.assemblies} & set(out.FORMATS))


class TestRefuses(Base):
    def test_programs_without_reader_and_other_files(self):
        for name, code in (("a.CATPart", "no_reader"), ("a.prt", "no_file"), ("a.ipt", "no_file"), ("a.par", "no_file"), ("a.txt", "bad_source"),
                           ("a.sldasm", "assembly"), ("no_esta.sldprt", "no_file")):
            self.fails(code, C.convert, self.to(name), self.to("b.step"))

    def test_never_over_a_file(self):
        src, dst = self.file("a.sldprt", M.box().data()), self.to("b.step")
        with open(dst, "w") as f:
            f.write("mío")
        self.fails("exists", C.convert, src, dst)
        self.fails("exists", C._deliver, src, dst, "step")
        with open(dst) as f:
            self.assertEqual(f.read(), "mío")
        self.fails("no_folder", C.convert, src, self.to("no/b.step"))

    def test_a_difference_stops_it(self):
        s = {"volume": 100.0, "area": 50.0, "box": [0.0] * 6, "valid": True, "open": 0}
        self.assertEqual(C.compare([s], [dict(s, volume=-100.0)])["volume"], 0)
        for bad in ({"volume": 100.01}, {"area": 50.01}, {"box": [0.0] * 5 + [0.02]}, {"valid": False}, {"open": 2}):
            self.fails("not_same", C.compare, [s], [{**s, **bad}])
        self.fails("not_same", C.compare, [s], [s, s])


@unittest.skipUnless(FE.find(), "sin motor de sólidos")
class TestConvert(Base):
    def test_step_and_iges(self):
        src = self.file("cilindro ñ.sldprt", M.cylinder().data())
        with open(src, "rb") as f:
            before = f.read()
        for name, fmt in (("c.step", "step"), ("c.igs", "iges")):
            r = C.convert(src, self.to(name), fmt)
            self.assertEqual((r["solids"], r["unit"], r["format"]), (1, "mm", fmt))
            s = solid.run({"path": self.to(name)}, tempfile.mkdtemp(dir=self.dir))["solids"][0]
            self.assertAlmostEqual(abs(s["volume"]), 500 * math.pi, delta=1e-3)
            self.assertAlmostEqual(s["box"][5], 20, delta=1e-4)
        with open(self.to("c.step")) as f:
            self.assertRegex(f.read(), r"SI_UNIT\s*\(\s*\.MILLI\.\s*,\s*\.METRE\.")
        with open(src, "rb") as f:
            self.assertEqual(f.read(), before)

    def test_loose_parasolid_text_and_binary(self):
        for name, data in (("a.x_t", M.text(M.cylinder())), ("b.X_B", M.cylinder().data(what=""))):
            with open(self.to(name), "wb") as f:
                f.write(data)
            r = C.convert(self.to(name), self.to(name[0] + ".step"))
            self.assertAlmostEqual(r["volume"], 500 * math.pi, delta=1e-3)

    def test_stl_is_triangles_with_a_chosen_precision(self):
        src, got = self.file("c.sldprt", M.cylinder().data()), {}
        for q in C.QUALITY:
            r = got[q] = C.convert(src, self.to(q + ".stl"), "stl", quality=q)
            self.assertTrue(any("triángulos" in s for s in r["lost"]) and any("milímetros" in s for s in r["lost"]))
            self.assertEqual(os.path.getsize(self.to(q + ".stl")), 84 + 50 * r["tris"])
        self.assertLess(got["draft"]["tris"], got["normal"]["tris"])
        self.assertLess(got["normal"]["tris"], got["fine"]["tris"])
        self.assertGreater(got["draft"]["difference"]["volume"], got["fine"]["difference"]["volume"])
        self.fails("bad_quality", C.convert, src, self.to("x.stl"), "stl", quality="otra")

    def test_from_step_to_the_others(self):
        C.convert(self.file("c.sldprt", M.cylinder().data()), self.to("c.step"))
        for name, fmt in (("d.igs", "iges"), ("d.stl", "stl")):
            self.assertAlmostEqual(C.convert(self.to("c.step"), self.to(name), fmt)["volume"], 500 * math.pi, delta=1e-2)
        C.convert(self.to("d.igs"), self.to("e.step"))
        with open(self.to("mal.step"), "w") as f:
            f.write("esto no es un STEP")
        self.fails("engine", C.convert, self.to("mal.step"), self.to("f.step"))

    def test_the_open_of_forms_gets_the_same_answer_as_with_a_step(self):
        from forms import doc as D
        from forms import importer as IM
        engine = FE.Engine()
        self.addCleanup(engine.close)
        src = self.file("dos.sldprt", M.box().data(), M.cylinder().data())
        with open(self.to("c.x_t"), "wb") as f:
            f.write(M.text(M.cylinder()))
        C.convert(self.to("c.x_t"), self.to("c.step"))
        a, b = IM.look(engine, self.to("c.step")), B.look(engine, self.to("c.x_t"))
        self.assertLessEqual(set(a), set(b))
        self.assertLessEqual(set(a["bodies"][0]), set(b["bodies"][0]))
        two = B.look(engine, src)
        self.assertEqual([q["name"] for q in two["bodies"]], ["dos · configuración 1", "dos · configuración 2"])
        doc = D.new_form("prueba")
        IM.bring(D.first(doc), two, 1, self.dir)
        self.assertEqual(IM.state(D.first(doc)["sources"][0]), "ok")
        self.assertEqual(IM.lost(D.first(doc), self.dir), [])
        self.assertTrue(B.takes("x.CATPart") and not B.takes("x.step"))
        self.assertEqual(B.extensions(), (".sldprt", ".prt", ".ipt", ".par", ".psm", ".x_t", ".x_b"))
        self.fails("no_reader", B.look, engine, self.to("x.CATPart"))
        self.fails("no_file", B.look, engine, self.to("x.sldprt"))
        stop = threading.Event()
        stop.set()
        self.fails("cancelled", B.look, engine, src, cancel=stop)

    def test_a_tired_engine_gets_a_second_try(self):
        src, real, calls = self.file("a.sldprt", M.box().data()), FE.Engine.call, []

        def tired(engine, op, *a, **k):
            calls.append(op)
            if calls.count("write") <= self.falls and op == "write":
                raise FE.EngineError("crashed")
            return real(engine, op, *a, **k)
        with mock.patch.object(FE.Engine, "call", tired):
            self.falls = 1
            self.assertEqual(C.convert(src, self.to("a.step"))["solids"], 1)
            calls.clear()
            self.falls = 9
            self.fails("engine", C.convert, src, self.to("b.step"))
        self.assertEqual(calls.count("write"), 2)
        self.assertFalse(os.path.exists(self.to("b.step")))

    def test_how_far_apart_two_shapes_are(self):
        p = self.file("a.sldprt", M.box().data())
        C.convert(p, self.to("a.step"))
        s = solid.open_part(p, self.dir)["solids"][0]
        self.assertLess(max(solid.run({"apart": [[s["path"]], self.to("a.step")]}, self.dir)["apart"]), 1e-6)

    def test_two_shapes_in_one_file(self):
        src = self.file("d.sldprt", M.box().data(), M.cylinder().data(), M.box().data() + b"")
        self.fails("configs", C.convert, src, self.to("d.step"))
        self.fails("no_config", C.convert, src, self.to("d.step"), config=3)
        self.assertAlmostEqual(C.convert(src, self.to("d.step"), config=1)["volume"], 6000, delta=1e-6)

    def test_a_batch_goes_on_and_says_what_failed(self):
        ok = self.file("a.sldprt", M.box().data())
        two = self.file("dos.sldprt", M.box().data(), M.half_ball().data())
        bad = self.to("rota.sldprt")
        with open(bad, "wb") as f:
            f.write(b"nada")
        r = C.convert_many([ok, bad, two, self.to("x.CATPart"), ok], self.dir, "step")
        self.assertEqual([os.path.basename(d["path"]) for d in r["done"]],
                         ["a.step", "dos (configuración 1 de 2).step", "dos (configuración 2 de 2).step", "a-2.step"])
        self.assertEqual([f["code"] for f in r["failed"]], ["not_sldprt", "no_reader"])
        self.assertTrue(all(d["lost"] and os.path.isfile(d["path"]) for d in r["done"]))
        json.dumps(r)

    def test_nothing_is_left_when_what_was_written_does_not_match(self):
        src = self.file("a.sldprt", M.box().data())
        with mock.patch.object(C, "compare", side_effect=CadError("not_same")):
            self.fails("not_same", C.convert, src, self.to("a.step"))
        self.assertEqual(os.listdir(self.dir), ["a.sldprt"])

    def test_cancelled_before_starting(self):
        stop = threading.Event()
        stop.set()
        r = C.convert_many([self.file("a.sldprt", M.box().data())], self.dir, cancel=stop)
        self.assertEqual((r["done"], r["failed"][0]["code"]), ([], "cancelled"))


if __name__ == "__main__":
    unittest.main()

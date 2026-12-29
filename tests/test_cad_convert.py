"""El conversor CAD (D-519) y su registro de programas, con piezas inventadas en `xt_maker`."""
import json
import math
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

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
        self.assertEqual([r["id"] for r in R.table() if r["read"]["state"] == R.ON], ["solidworks"])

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
        self.assertEqual(R.of("a.step"), [])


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
        for name, code in (("a.CATPart", "no_reader"), ("a.prt", "no_reader"), ("a.ipt", "no_reader"), ("a.par", "no_reader"), ("a.txt", "bad_source"),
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
        s = {"volume": 100.0, "area": 50.0, "box": [0.0] * 6, "centre": [0.0] * 3, "valid": True, "open": 0}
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

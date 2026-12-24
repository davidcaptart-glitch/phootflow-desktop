"""FORMS: el motor de sólidos en su proceso (§9.1, n.º 15 del §11.1). Sin el motor instalado se saltan casi todas."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from forms import clock as CK
from forms import engine as E

HAS = E.find() is not None


def alive(pid: int) -> bool:
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True,
                         errors="replace").stdout
    return str(pid) in out


def digest(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class Tiempos(unittest.TestCase):
    """El registro de lo que tarda de más (`forms.clock`)."""

    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        p = mock.patch.dict(os.environ, {"APPDATA": t.name})
        p.start()
        self.addCleanup(p.stop)

    def test_only_what_is_slow_and_where_it_went(self):
        self.assertFalse(CK.note({"op": "rebuild", "total": 2.0, "work": 1.9, "cpu": 1.8}))
        self.assertEqual(CK.read(), [])
        with mock.patch.object(CK, "memory", return_value={"ram": 9000, "commit": 9000}):
            for r, said in (
                    ({"total": 62.0, "work": 61.5, "cpu": 60.0}, "Calculando"),
                    ({"total": 70.0, "work": 69.5, "cpu": 9.0}, "a mitad del cálculo, 60 s sin procesador"),
                    ({"total": 65.0, "start": 62.0, "start_cpu": 1.0, "work": 2.0, "cpu": 2.0}, "Arrancando el motor, 61 s"),
                    ({"total": 66.0, "files": 61.0, "work": 4.0, "cpu": 4.0}, "sus archivos, 61 s"),
                    ({"total": 66.0, "queue": 60.0, "work": 5.0, "cpu": 5.0}, "otro trabajo del motor, 60 s"),
                    ({"total": 66.0, "files": 0.1, "work": 5.0, "cpu": 5.0}, "es cosa de PhootFlow")):
                self.assertTrue(CK.note({"op": "rebuild", **r}))
                self.assertIn(said, CK.read()[-1]["why"])
        with mock.patch.object(CK, "memory", return_value={"ram": 300, "commit": 200}):
            CK.note({"op": "rebuild", "total": 70.0, "work": 69.5, "cpu": 9.0})
        self.assertIn("casi sin memoria", CK.read()[-1]["why"])

    def test_it_stays_small_and_survives_a_cut(self):
        for i in range(CK.KEEP + 5):
            CK.note({"op": str(i), "total": 30.0, "work": 30.0, "cpu": 30.0})
        self.assertLessEqual(len(CK.read()), CK.KEEP)
        with open(CK.path(), "a", encoding="utf-8") as f:
            f.write('{"op": "a med')
        self.assertEqual(CK.read()[-1]["op"], str(CK.KEEP + 4))
        CK.note({"op": "después", "total": 30.0, "work": 30.0, "cpu": 30.0})
        self.assertEqual(CK.read()[-1]["op"], "después")
        with mock.patch.object(CK, "path", return_value="Z:/no/existe/x.jsonl"):
            self.assertFalse(CK.note({"op": "x", "total": 99.0}))              # no poder apuntarlo no estorba


class SinMotor(unittest.TestCase):
    def test_in_the_exe_without_its_python_it_opens_nothing(self):
        """Ahí `sys.executable` es PhootFlow.exe: lanzarlo abriría otra ventana."""
        with tempfile.TemporaryDirectory() as d, mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(E.subprocess, "Popen") as popen:
            os.mkdir(os.path.join(d, "OCP"))
            with self.assertRaises(E.EngineError) as c:
                E.Engine(d).start()
            with mock.patch.dict(os.environ, {E.ENV: d, "APPDATA": d}):
                self.assertIsNone(E.find())
                os.mkdir(os.path.join(d, "python"))
                open(E.own_python(d), "wb").close()
                self.assertEqual(E.find(), d)
        self.assertEqual(c.exception.code, "missing")
        popen.assert_not_called()

    def test_an_engine_for_another_python_is_not_used(self):
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(os.path.join(d, "OCP"))
            open(os.path.join(d, "OCP", "OCP.cp399-win_amd64.pyd"), "wb").close()
            self.assertIsNone(E.python_of(d))
            open(os.path.join(d, "OCP", f"OCP.cp{sys.version_info[0]}{sys.version_info[1]}-win_amd64.pyd"), "wb").close()
            self.assertEqual(E.python_of(d), sys.executable)

    def test_missing_engine_is_said(self):
        e = E.Engine()
        e.packages = None
        with self.assertRaises(E.EngineError) as c:
            e.call("check")
        self.assertEqual(c.exception.code, "missing")

    def test_a_folder_without_the_engine_does_not_start(self):
        with tempfile.TemporaryDirectory() as d, E.Engine(d) as e, self.assertRaises(E.EngineError) as c:
            e.start()
        self.assertEqual(c.exception.code, "start")
        self.assertIn("OCP", c.exception.detail)
        self.assertIn("OCP", e.broken)


@unittest.skipUnless(HAS, "sin el motor de sólidos (PHOOTFLOW_OCCT)")
class Motor(unittest.TestCase):
    def setUp(self):
        self.e = E.Engine(test=True)
        self.addCleanup(self.e.close)

    def test_a_wait_that_is_not_ours_is_noted(self):
        """El motor parado sin calcular, como cuando el equipo no le deja: queda dicho, sin nombres ni carpetas."""
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"APPDATA": d}):
            self.e.start()
            self.e.call("check")
            self.assertEqual([r for r in CK.read() if r["op"] == "check" and r["total"] < CK.IDLE], [])
            self.e.call("_hang", {"seconds": CK.IDLE + 0.6, "path": "C:/secreto/boda.step"})
            r = CK.read()[-1]
            self.assertEqual(r["op"], "_hang")
            self.assertIn("sin procesador", r["why"])
            self.assertGreater(r["work"], CK.IDLE)
            self.assertLess(r["cpu"], 1)
            with open(CK.path(), encoding="utf-8") as f:
                self.assertNotIn("secreto", f.read())

    def test_starts_and_measures(self):
        r = self.e.call("check")
        self.assertTrue(r["valid"])
        self.assertAlmostEqual(r["volume"], r["expected"], delta=1e-6)
        self.assertEqual(self.e.info["engine"], "occt")
        self.assertLess(self.e.start_ms, 15000)                    # el umbral (3 s) se mide con el equipo libre
        pid = self.e.pid
        self.e.call("check")
        self.assertEqual(self.e.pid, pid)               # el mismo proceso para todo

    def test_killing_it_half_way_leaves_all_as_it_was(self):
        with tempfile.TemporaryDirectory() as d:
            doc = os.path.join(d, "pieza.pfform")
            with open(doc, "w", encoding="utf-8") as f:
                json.dump({"format": "phootflow-form"}, f)
            sha = digest(doc)
            got = []
            kill = lambda v, s: subprocess.run(["taskkill", "/F", "/PID", str(self.e.pid)],  # noqa: E731
                                               capture_output=True)
            with self.assertRaises(E.EngineError) as c:
                self.e.call("_hang", {"format": "phootflow-form"},
                            progress=lambda v, s: (got.append(v), kill(v, s)))
            self.assertEqual((c.exception.code, got), ("crashed", [0.5]))
            self.assertEqual(digest(doc), sha)
        self.assertTrue(self.e.call("check")["valid"])   # arranca otro solo
        self.assertEqual(self.e.starts, 2)

    def test_a_real_crash(self):
        with self.assertRaises(E.EngineError) as c:
            self.e.call("_crash")
        self.assertIn(c.exception.code, ("crashed", "failed"))
        self.assertTrue(self.e.call("check")["valid"])

    def test_too_long_and_cancel(self):
        self.e.start()
        t = time.monotonic()
        with self.assertRaises(E.EngineError) as c:
            self.e.call("_hang", seconds=0.5)
        self.assertEqual(c.exception.code, "timeout")
        self.e.start()
        pid, ev = self.e.pid, threading.Event()
        threading.Timer(0.3, ev.set).start()
        with self.assertRaises(E.EngineError) as c:
            self.e.call("_hang", cancel=ev)
        self.assertEqual(c.exception.code, "cancelled")
        self.assertFalse(alive(pid))
        self.assertLess(time.monotonic() - t, 15)

    def test_memory_has_a_ceiling(self):
        self.e.mb = 600
        with self.assertRaises(E.EngineError) as c:
            self.e.call("_hog", seconds=30)
        self.assertIn(c.exception.code, ("failed", "crashed"))   # MemoryError o cierre: nunca se come el equipo

    def test_an_unknown_job_fails_without_stopping(self):
        pid = self.e.start()["pid"]
        with self.assertRaises(E.EngineError):
            self.e.call("no_existe")
        self.assertTrue(self.e.call("check")["valid"])
        self.assertEqual(self.e.pid, self.e._p.pid)
        self.assertTrue(alive(pid))

    def test_it_dies_with_phootflow(self):
        code = ("import sys,os;sys.path.insert(0,sys.argv[1]);from forms import engine as E;"
                "e=E.Engine();e.start();print(e.pid,flush=True);os._exit(3)")
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        out = subprocess.run([sys.executable, "-c", code, root], capture_output=True, text=True, timeout=60).stdout
        pid = int(out.strip())
        for _ in range(40):
            if not alive(pid):
                break
            time.sleep(0.1)
        self.assertFalse(alive(pid))


if __name__ == "__main__":
    unittest.main()

"""El guion que pasa la batería (`tools/bateria.py`), con módulos de prueba falsos en una carpeta temporal."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import bateria as B  # noqa: E402

BROKEN = """test_a (tests.test_x.X.test_a) ... FAIL
======================================================================
FAIL: test_a (tests.test_x.X.test_a)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "x.py", line 3, in test_a
AssertionError: 1 != 2

----------------------------------------------------------------------
Ran 3 tests in 0.1s

FAILED (failures=1, skipped=1)
"""


class Fake:
    """Un proceso que tarda dos miradas y acaba como diga `ends`."""
    ends: dict = {}
    live = most = most_win = 0
    order: list = []

    def __init__(self, module, out, again=False, detail=False, plat="", limit=0):
        self.module, self.plat, self.again, self.tmp, self.left = module, plat, again, "", 2
        Fake.order.append((module, again))
        Fake.live += 1
        Fake.most = max(Fake.most, Fake.live)

    def poll(self, limit):
        self.left -= 1
        if self.left:
            return None
        Fake.live -= 1
        state = Fake.ends.get(self.module, [B.OK])[int(self.again):][0]
        return {"state": state, "tests": 2, "skipped": 0, "secs": 1.0, "cpu": 0.5, "platform": self.plat, "why": ["x"], "log": "l"}

    def kill(self):
        Fake.order.append((self.module, "cortado"))


class Pure(unittest.TestCase):
    def setUp(self):
        Fake.ends, Fake.order, Fake.live, Fake.most = {}, [], 0, 0

    def test_names(self):
        with tempfile.TemporaryDirectory() as d:
            for n in ("test_uno", "test_uno_dos", "test_tres", "ayuda"):
                open(os.path.join(d, n + ".py"), "w").close()
            self.assertEqual(B.modules((), d), ["test_tres", "test_uno", "test_uno_dos"])
            self.assertEqual(B.modules(["uno"], d), ["test_uno"])                 # el nombre exacto gana al trozo
            self.assertEqual(B.modules(["dos", "tests/test_tres.py"], d), ["test_tres", "test_uno_dos"])
            with self.assertRaises(SystemExit) as e:
                B.modules(["cuatro"], d)
            self.assertIn("cuatro", str(e.exception))

    def test_what_needs_a_window_gets_one(self):
        """Los módulos de verdad: el que se salta pruebas sin OpenGL o sin ventanas va con ventanas, o pasarían por buenas sin haberse hecho."""
        import re
        out = []
        for m in B.modules():
            with open(os.path.join(B.TESTS, m + ".py"), encoding="utf-8") as f:
                src = f.read()
            if re.search(r'skip\w*\(.*(OpenGL|offscreen|sin ventanas)', src) and not B.ONLY_OFF.search(src) and B.platform(m) != "windows":
                out.append(m)
        self.assertEqual(out, [] if sys.platform == "win32" else out)
        self.assertEqual(B.platform("test_forms_view"), "windows" if sys.platform == "win32" else "offscreen")

    def test_reading_the_log(self):
        self.assertEqual(B.read_result(1, BROKEN), (B.FAIL, 3, 1))
        self.assertEqual(B.read_result(0, "Ran 4 tests in 2.0s\n\nOK\n"), (B.OK, 4, 0))
        self.assertEqual(B.read_result(0xC0000005, "test_a (tests.test_x.X.test_a) ... ")[0], B.CRASH)
        self.assertEqual(B.read_result(None, "")[0], B.LATE)
        self.assertEqual(B.read_result(5, "Ran 0 tests in 0.0s\n\nNO TESTS RAN\n")[0], B.EMPTY)
        self.assertEqual(B.reasons(BROKEN), ["test_a · AssertionError: 1 != 2"])
        self.assertEqual(B.reasons("test_a (tests.test_x.X.test_a) ... ok\ntest_b (tests.test_x.X.test_b) ... "), ["iba por test_b"])

    def test_once_again_and_alone(self):
        Fake.ends = {"b": [B.FAIL, B.OK], "c": [B.CRASH, B.FAIL]}
        with tempfile.TemporaryDirectory() as d:
            res = B.run_all(list("abcde"), 3, 2, 10, d, {"e": 99}, plat="offscreen", start=Fake, say=lambda s: None)
        self.assertEqual(Fake.most, 3)
        self.assertEqual(Fake.order[0], ("e", False))                             # los largos, primero
        self.assertEqual([o for o in Fake.order if o[1]], [("b", True), ("c", True)])
        self.assertEqual({m: B.verdict(d) for m, d in res.items()}, {"a": B.OK, "b": "inestable", "c": B.CRASH, "d": B.OK, "e": B.OK})
        text = B.summary(res, 60)
        self.assertIn("5 módulos, 10 pruebas (0 saltadas) en 1.0 min: 1 fallan, 1 inestables", text)
        self.assertLess(text.index("FALLAN"), text.index("INESTABLES"))

    def test_few_windows_at_once(self):
        with tempfile.TemporaryDirectory() as d:
            B.run_all(list("abcd"), 4, 1, 10, d, plat="windows", start=Fake, say=lambda s: None)
        self.assertEqual(Fake.most, 1)

    def test_interrupted_leaves_none_running(self):
        class Stops(Fake):
            def poll(self, limit):
                raise KeyboardInterrupt
        with tempfile.TemporaryDirectory() as d, self.assertRaises(KeyboardInterrupt):
            B.run_all(["a"], 1, 1, 10, d, plat="offscreen", start=Stops, say=lambda s: None)
        self.assertIn(("a", "cortado"), Fake.order)

    def test_total_time_cuts_and_says_what_was_left(self):
        """Con tope para toda la batería: lo que sigue se corta, lo que falta sale «sin pasar» y nada se repite."""
        class Never(Fake):
            def poll(self, limit):
                return None
        now = [0.0]

        def clock():
            now[0] += 1.0
            return now[0]
        said = []
        with tempfile.TemporaryDirectory() as d:
            res = B.run_all(list("abc"), 2, 2, 1000, d, plat="offscreen", start=Never, say=said.append, total=30, clock=clock)
        self.assertEqual({m: r["state"] for m, r in res.items()}, {"a": B.LATE, "b": B.LATE, "c": B.NOT_RUN})
        self.assertIn("toda la batería", res["a"]["why"][0])
        self.assertEqual([o for o in Fake.order if o[1] is True], [])                 # sin repetir: no queda tiempo
        self.assertIn(("a", "cortado"), Fake.order)
        self.assertEqual(B.verdict(res["c"]), B.NOT_RUN)
        self.assertIn("FALLAN", B.summary(res, 30))

    def test_heartbeat_says_who_is_slow_and_where(self):
        class Slow(Fake):
            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                self.left, self.t0 = 4, 0.0
                self.log = os.path.join(d, self.module + ".log")
                with open(self.log, "w", encoding="utf-8") as f:
                    f.write("test_a (tests.test_x.X.test_a) ... ok\ntest_b (tests.test_x.X.test_b) ... ")
        now = [0.0]

        def clock():
            now[0] += 50.0
            return now[0]
        said = []
        with tempfile.TemporaryDirectory() as d:
            B.run_all(["a"], 1, 1, 10_000, d, plat="offscreen", start=Slow, say=said.append, beat=100, clock=clock)
        self.assertTrue(any("Siguen: a (" in s and "en test_b" in s for s in said), said)

    def test_where_it_got_stuck(self):
        root = B.ROOT
        log = ("test_a (tests.test_x.X.test_a) ... \nTimeout (0:09:40)!\n"
               "Thread 0x0001 (most recent call first):\n  File \"C:\\Py\\Lib\\threading.py\", line 320 in wait\n\n"
               "Thread 0x0002 (most recent call first):\n"
               f'  File "C:\\Py\\Lib\\site-packages\\PySide6\\x.py", line 9 in exec\n'
               f'  File "{os.path.join(root, "flow.py")}", line 77 in ask\n'
               f'  File "{os.path.join(root, "tests", "test_x.py")}", line 5 in test_a\n'
               '  File "C:\\Py\\Lib\\unittest\\case.py", line 589 in _callTestMethod\n')
        why = B.reasons(log)
        self.assertIn("iba por test_a", why)
        self.assertIn("se quedó en flow.py:77 ask (esperando en x.py:9 exec)", why)
        self.assertEqual(B.stuck_at("Ran 1 test in 0.1s\n"), [])

    def test_other_order(self):
        class A(unittest.TestCase):
            for i in range(6):
                locals()[f"test_{i}"] = lambda self: None
        s = unittest.defaultTestLoader.loadTestsFromTestCase(A)

        def names(seed):
            return [t.id()[-1] for c in B.shuffle(s, seed) for t in c]
        self.assertEqual(sorted(names("7")), list("012345"))
        self.assertEqual(names("7"), names("7"))
        self.assertNotEqual(names("7"), list("012345"))

    def test_each_run_has_its_folder(self):
        with tempfile.TemporaryDirectory() as d:
            for i in range(B.KEEP + 3):
                os.makedirs(os.path.join(d, f"20260101-0000{i:02d}-1"))
            os.makedirs(os.path.join(d, "otra cosa"))
            new = B.new_folder(d)
            left = sorted(os.listdir(d))
            self.assertEqual(len(left), B.KEEP + 1)
            self.assertIn(os.path.basename(new), left)
            self.assertIn("otra cosa", left)


class Real(unittest.TestCase):
    """Con procesos de verdad."""

    def go(self, body, **kw):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "tests"))
            open(os.path.join(d, "tests", "__init__.py"), "w").close()
            with open(os.path.join(d, "tests", "test_x.py"), "w", encoding="utf-8") as f:
                f.write("import os, sys, subprocess, tempfile, time, unittest\nclass X(unittest.TestCase):\n    def test_a(self):\n        " + body)
            with mock.patch.object(B, "ROOT", d):
                res = B.run_all(["test_x"], 1, 1, kw.get("limit", 60), os.path.join(d, "out"), plat="offscreen", say=lambda s: None)
            return res["test_x"]

    def test_says_where_a_hung_test_stopped(self):
        """`--pila`: poco antes del tope el hijo escribe dónde está cada hilo, y el resumen da la línea de la prueba."""
        with mock.patch.object(B, "PILA", True):
            d = self.go("time.sleep(120)", limit=12)
        self.assertEqual(d["state"], B.LATE)
        self.assertTrue(any(w.startswith("se quedó en " + os.path.join("tests", "test_x.py") + ":4 test_a") for w in d["why"]), d["why"])

    def test_own_temp_and_platform(self):
        d = self.go(f"self.assertNotEqual(os.path.normcase(tempfile.gettempdir()), os.path.normcase({tempfile.gettempdir()!r})); self.assertEqual(os.environ['QT_QPA_PLATFORM'], 'offscreen')")
        self.assertEqual((d["state"], d["tests"]), (B.OK, 1))

    def test_a_crash_is_told_apart(self):
        d = self.go("os._exit(7)")
        self.assertEqual((d["state"], d["retry"]["state"]), (B.CRASH, B.CRASH))
        self.assertIn("iba por test_a", d["why"])

    def test_too_long_is_cut_with_its_children(self):
        with tempfile.TemporaryDirectory() as t:
            mark = os.path.join(t, "vivo")
            child = f"import time\nfor i in range(600):\n    open({mark!r}, 'a').write('.'); time.sleep(.05)"
            d = self.go(f"subprocess.Popen([sys.executable, '-c', {child!r}]); time.sleep(120)", limit=6)
            self.assertEqual(d["state"], B.LATE)
            import time
            was = os.path.getsize(mark) if os.path.exists(mark) else 0
            time.sleep(0.5)
            self.assertEqual(os.path.getsize(mark) if os.path.exists(mark) else 0, was)      # el que lanzó tampoco sigue


if __name__ == "__main__":
    unittest.main()

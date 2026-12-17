"""«Exportar lo que ves» (export_visible, sin Qt)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import export_visible as EV  # noqa: E402
import shell_views as SV  # noqa: E402


class FakeExporter:
    def __init__(self, fmt="png", fail=False, steps=4, nested_cancel=False):
        self.fmt, self.fail, self.steps, self.nested_cancel = fmt, fail, steps, nested_cancel
        self.calls = []

    def describe(self, pane, opts):
        if not pane.get("doc"):
            return "Sin documento abierto"
        return {"format": opts.get("format", self.fmt), "name": os.path.splitext(os.path.basename(pane["doc"]))[0],
                "dpi": 300}

    def export(self, task, progress, cancelled):
        self.calls.append(task)
        if self.fail:
            raise RuntimeError("disco lleno")
        for k in range(self.steps):
            if self.nested_cancel and cancelled():
                raise EV.Cancelled()
            progress((k + 1) / self.steps)
        with open(task.path, "w") as f:
            f.write("x")
        return [task.path]


def _state():
    s = SV.set_mode(SV.new(), "quad")
    s = SV.open_in(s, 0, "vector", "C:/d/logo.pfvector")
    s = SV.open_in(s, 1, "graphics", "C:/d/logo.json")          # mismo nombre que el de Vector
    s = SV.open_in(s, 2, "vector", "C:/d/logo.pfvector")         # mismo documento: solo lectura
    return s                                                     # el 4.º: Events vacío


class PlanTest(unittest.TestCase):
    def test_plan(self):
        out = tempfile.mkdtemp()
        open(os.path.join(out, "logo.png"), "w").close()            # ya existe: no se pisa
        ex = {"vector": FakeExporter(), "graphics": FakeExporter()}
        tasks = EV.plan(_state(), ex, out)
        self.assertEqual(len(tasks), 4)
        self.assertEqual([t.ok for t in tasks], [True, True, False, False])
        self.assertEqual(os.path.basename(tasks[0].path), "logo (2).png")
        self.assertEqual(os.path.basename(tasks[1].path), "logo (3).png")
        self.assertIn("panel 1", tasks[2].reason)
        self.assertIn("EVENTS", tasks[3].reason)
        self.assertEqual(tasks[0].extra, {"dpi": 300})
        self.assertEqual(EV.safe_name('a/b:c*?'), "a_b_c__")
        ws = SV.open_in(SV.new(), 0, "vector", "C:/d/t.pfvector", ws="ws:tattoo")
        wex = FakeExporter(fmt="svg")
        self.assertEqual(EV.plan(ws, {"vector": FakeExporter(), "ws:tattoo": wex}, out)[0].format, "svg")
        broken = type("B", (), {"describe": lambda self, p, o: 1 / 0})()
        self.assertFalse(EV.plan(ws, {"vector": broken}, out)[0].ok)


class RunTest(unittest.TestCase):
    def test_run_progress_and_failures(self):
        out = tempfile.mkdtemp()
        ex = {"vector": FakeExporter(), "graphics": FakeExporter(fail=True)}
        tasks = EV.plan(_state(), ex, os.path.join(out, "nueva"))
        seen = []
        res = EV.run(tasks, ex, progress=lambda k, n, t, f: seen.append(f))
        self.assertEqual(len(res.files), 1)
        self.assertTrue(os.path.exists(res.files[0]))
        self.assertEqual(res.failed[0][1], "disco lleno")
        self.assertEqual(len(res.skipped), 2)
        self.assertEqual(seen, sorted(seen))
        self.assertEqual(seen[-1], 1.0)
        self.assertIn("1 archivo", EV.summary(res))

    def test_cancel(self):
        out = tempfile.mkdtemp()
        ex = {"vector": FakeExporter(), "graphics": FakeExporter()}
        tasks = EV.plan(_state(), ex, out)
        res = EV.run(tasks, ex, cancelled=lambda: True)
        self.assertTrue(res.cancelled)
        self.assertEqual(res.files, [])
        self.assertEqual(ex["vector"].calls, [])
        flag = {"n": 0}

        def stop():
            flag["n"] += 1
            return flag["n"] > 3   # se cancela durante la primera
        ex2 = {"vector": FakeExporter(nested_cancel=True), "graphics": FakeExporter()}
        res = EV.run(EV.plan(_state(), ex2, tempfile.mkdtemp()), ex2, cancelled=stop)
        self.assertTrue(res.cancelled)
        self.assertEqual(res.files, [])
        self.assertEqual(ex2["graphics"].calls, [])
        self.assertIn("cancelado", EV.summary(res))


class NoteExportsTest(unittest.TestCase):
    """P6: lo exportado se cuenta a LIBRARY (record_export) con su origen, y nunca falla."""

    def test_note_exports(self):
        from library import exports as LX
        calls = []
        old = LX.record_export
        LX.record_export = lambda p, derived_from=None, module="": calls.append((p, derived_from, module))
        try:
            d = tempfile.mkdtemp()
            src, out = os.path.join(d, "a.pfvector"), os.path.join(d, "a.png")
            for p in (src, out):
                open(p, "w").close()
            EV.note_exports([out, os.path.join(d, "no.png")], src, "vector")
            EV.note_exports([out], os.path.join(d, "falta.json"), "graphics")
            self.assertEqual(calls, [(out, src, "vector"), (out, None, "graphics")])
            LX.record_export = lambda *a, **k: 1 / 0
            EV.note_exports([out], src, "vector")          # un fallo no sube
        finally:
            LX.record_export = old


if __name__ == "__main__":
    unittest.main()

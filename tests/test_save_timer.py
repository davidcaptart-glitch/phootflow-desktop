"""El guardado automático no espera para siempre a que pares: con cambios seguidos también se guarda."""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402

APP = tests._qt_env.app()

import save_timer as ST  # noqa: E402


class SaveTimerTest(unittest.TestCase):
    def test_working_without_a_pause_still_saves(self):
        got = []
        with mock.patch.object(ST, "MAX_WAIT", 0.3):
            t, end = ST.SaveTimer(None, 150, lambda: got.append(1)), time.monotonic() + 1.2
            while time.monotonic() < end:
                t.start()
                APP.processEvents()
                time.sleep(0.01)
            self.assertGreaterEqual(len(got), 2)
            t.stop()
            got.clear()
            t.start()                                    # y parando, una sola vez, tras la espera de siempre
            end = time.monotonic() + 0.5
            while time.monotonic() < end:
                APP.processEvents()
                time.sleep(0.01)
            self.assertEqual(got, [1])

    def test_every_module_uses_it(self):
        import dtf.view
        import fashion
        import flow
        import graphics
        import tattoo.view
        import vector
        for cls, name in ((vector.VectorView, "save_timer"), (graphics.GraphicsView, "save_timer"), (flow.FlowView, "autosave_timer"),
                          (fashion.FashionView, "save_timer"), (tattoo.view.TattooView, "save_timer"), (dtf.view.DtfView, "save_timer")):
            v = cls(tempfile.mkdtemp())
            self.assertIsInstance(getattr(v, name), ST.SaveTimer, cls.__name__)
            v.deleteLater()


if __name__ == "__main__":
    unittest.main()

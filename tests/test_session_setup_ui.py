"""Panel «¿Cómo quieres editar esta sesión?» y la ventana de Events: las ojeras del retoque en lote (E6)."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)

import engine as E  # noqa: E402


class Undereye(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        cls.A = A
        cls.qa = A.make_app()
        cls.m = A.Main()

    def test_window_keeps_and_passes_it(self):
        m = self.m
        self.assertEqual(m.snapshot()["undereye"], E.UNDEREYE_DEFAULT)
        m.apply_snapshot({"undereye": "Fuerte"})
        self.assertEqual(m.snapshot()["undereye"], "Fuerte")
        self.assertEqual(m.settings().undereye, "Fuerte")
        m.apply_snapshot({"undereye": "no existe"})  # desconocido: se queda como estaba
        self.assertEqual(m.undereye, "Fuerte")
        m.apply_snapshot({"portrait": True})        # sin la clave: no se toca
        self.assertEqual(m.undereye, "Fuerte")
        m.apply_snapshot({"undereye": E.UNDEREYE_DEFAULT})

    def test_setup_panel_chips(self):
        import session_setup_ui as SSU
        m = self.m
        m.apply_snapshot({"portrait": False, "undereye": "Suave"})
        dlg = SSU.SessionSetupDialog(m, tempfile.mkdtemp())
        ch = dlg.choices["undereye"]
        self.assertEqual(list(ch.buttons), list(E.UNDEREYE_LEVELS))
        self.assertTrue(ch.buttons["Suave"].isChecked())
        self.assertFalse(ch.isEnabled())              # sin «Retocar retratos» no se elige
        dlg._set("portrait", True)
        self.assertTrue(ch.isEnabled())
        ch.buttons["No"].click()
        self.assertEqual(dlg.v["undereye"], "No")
        dlg.deleteLater()
        m.apply_snapshot({"portrait": True, "undereye": E.UNDEREYE_DEFAULT})


class CameraLook(unittest.TestCase):
    """«Como la cámara»: las sesiones nuevas lo llevan; las ya editadas, no, salvo que se pulse."""

    @classmethod
    def setUpClass(cls):
        import app as A
        cls.A = A
        cls.qa = A.make_app()
        cls.m = A.Main()

    def folder(self, saved=False, values=None):
        import session_presets as SP
        d = tempfile.mkdtemp()
        wd = os.path.join(d, "Editadas", ".phootflow")
        if saved:
            os.makedirs(wd)
            with open(os.path.join(wd, "analisis.json"), "w", encoding="utf-8") as f:
                f.write("{}")
        if values is not None:
            SP.save_for_session(wd, values)
        return d

    def on_open(self, d, preset=None):
        from unittest import mock
        with mock.patch.object(self.m, "start_analyze"):
            self.m.open_session(d, preset=preset)
        self.m._resume = False      # sin análisis de verdad nadie lo recoge, y abriría la revisión (una ventana modal) a mitad de la prueba
        return self.m.settings()

    def test_new_and_old_sessions(self):
        import session_presets as SP
        self.assertTrue(self.on_open(self.folder()).camera_match)
        self.assertFalse(self.on_open(self.folder(saved=True)).camera_match)
        self.assertFalse(self.on_open(self.folder(True, {"quality": 90})).camera_match)
        self.assertTrue(self.on_open(self.folder(True, {"cam_match": True}), SP.KEEP).feature_sharp)
        self.assertTrue(self.on_open(self.folder()).camera_match)

    def test_button_redoes_the_session(self):
        from unittest import mock
        d = self.folder(True, {"quality": 90})
        self.on_open(d)
        with open(os.path.join(d, "Editadas", ".phootflow", "exportadas.txt"), "w", encoding="utf-8") as f:
            f.write("A.ARW\n")
        self.m.photos = [E.Photo("A.ARW", name="A", thumb=b"x")]
        with mock.patch.object(self.m, "run") as run:
            self.m.c_match.setChecked(True)
        self.assertEqual(run.call_args[0][0].mode, "look")
        self.assertTrue(run.call_args[0][0].st.camera_match)
        self.assertEqual(E.exported_names(os.path.join(d, "Editadas")), set())
        self.assertTrue(self.m.snapshot()["cam_match"])
        self.m.photos = []

    def test_button_keeps_what_was_decided(self):
        """Sesión ya analizada y revisada: encender, apagar y volver a abrir no toca nada de lo decidido."""
        import copy
        import datetime as dt
        import time
        from unittest import mock

        import camera_look as CL
        import cv2
        import dcp
        import numpy as np
        import session_presets as SP
        from tests import test_camera_look as T
        d = self.folder(True, {"quality": 90})
        wd = os.path.join(d, "Editadas", ".phootflow")
        self.on_open(d)
        ps = []
        jpg = cv2.imencode(".jpg", np.full((90, 120, 3), 90, np.uint8))[1].tobytes()
        for i in range(8):
            p = E.Photo(os.path.join(d, f"F{i}.ARW"), name=f"F{i}", when=dt.datetime(2026, 1, 1, 12, i), thumb=jpg, preview=jpg,
                        tone_q=list(np.linspace(5, 95, 64)), chroma=10.0, lum_med=0.05 * (1 + i % 3), ev=1.0, ev_auto=1.0, preview_ev=1.0)
            p.crops = {"Original": (0, 0, 1, 1), "4:5": (0.1, 0, 0.9, 1)}
            p.best = "Original"
            ps.append(p)
        E.equalize_exposure(ps)
        ps[0].keep, ps[0].reason, ps[0].reviewed = False, "Descartada a mano", True
        ps[1].fav = ps[1].reviewed = True
        ps[2].crops[E.CUSTOM_CROP] = (0.2, 0.2, 0.7, 0.8)
        ps[2].best = E.CUSTOM_CROP
        ps[3].ev = ps[3].hand["ev"] = round(ps[3].ev + 0.6, 2)
        ps[3].angle = 2.5
        ps[4].best, ps[4].look, ps[4].bw_style = "4:5", "Cálido", "Clásico"
        ps[5].enhance, ps[5].bokeh, ps[5].retouch = {"on": True}, "Medio", "no"
        ps[6].keep, ps[6].reason = False, "Movida"
        ps[7].lut_strength, ps[7].speed = 0.4, {"amount": 30}
        self.m.photos = ps
        E.save_review(ps, wd)
        with open(os.path.join(wd, "revision.json"), encoding="utf-8") as f:
            rows = json.load(f)
        keys = ("keep", "reason", "reviewed", "fav", "best", "crops", "ev", "angle", "look", "bw_style", "enhance", "bokeh", "retouch",
                "lut_strength", "speed")
        state = lambda: [{k: copy.deepcopy(getattr(p, k)) for k in keys} for p in ps]  # noqa: E731
        was, sheet = state(), {k: v for k, v in self.m.snapshot().items() if k != "cam_match"}
        pr = T.profile()

        def press(on):
            self.m.c_match.setChecked(on)
            t0 = time.time()
            while self.m.worker and time.time() - t0 < 60:
                self.qa.processEvents()
                time.sleep(0.01)
            self.qa.processEvents()
            self.assertIsNone(self.m.worker)

        load = lambda path, half, rebuild_highlights=False, clip=True, scene=False: T.scene(3)  # noqa: E731
        with mock.patch.object(CL, "learn", lambda photos, known=None, cancel=None: {T.KEY: T.TRUE}), \
                mock.patch.object(CL, "keep_models", lambda m: None), mock.patch.object(E, "load_linear", load), \
                mock.patch.object(E, "camera_of", lambda p: ("ACME", "X1")), mock.patch.object(E, "camera_style", lambda p: "Standard"), \
                mock.patch.object(E, "camera_profile_for", lambda p, name=None: pr), mock.patch.object(dcp, "style_profile", lambda *a: pr):
            press(True)
            self.assertIn("cam", self.m.settings().style)
            self.assertEqual(state(), was)
            st = self.m.settings()
            self.assertAlmostEqual(CL.by_hand(ps[3], st.style["cam"]), 0.6, delta=0.02)     # y su luz a mano sigue contando
            self.assertEqual({k: CL.by_hand(p, st.style["cam"]) for k, p in enumerate(ps) if k != 3}, {k: 0.0 for k in range(8) if k != 3})
            press(False)
            self.assertNotIn("cam", self.m.settings().style)
            self.assertEqual(state(), was)
            press(True)
            self.assertEqual(state(), was)
        with open(os.path.join(wd, "revision.json"), encoding="utf-8") as f:
            self.assertEqual({k: v for k, v in json.load(f).items() if k != "_meta"}, {k: v for k, v in rows.items() if k != "_meta"})
        self.assertEqual({k: v for k, v in self.m.snapshot().items() if k != "cam_match"}, sheet)
        self.assertTrue(SP.load_for_session(wd)["cam_match"])
        self.m.photos = []


if __name__ == "__main__":
    unittest.main()

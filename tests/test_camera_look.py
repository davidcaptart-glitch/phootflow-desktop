"""«Como la cámara» (camera_look, D-413) con una cámara inventada: sin fotos reales ni perfiles instalados."""
import copy
import datetime as dt
import json
import os
import tempfile
import unittest
from unittest import mock

import cv2
import numpy as np

import camera_look as CL
import dcp
import engine as E

KEY = "ACME X1|Standard"


def profile(curve=True):
    pr = dcp.Profile.__new__(dcp.Profile)
    look = np.zeros((4, 12, 6, 3), np.float32)
    look[..., 1:] = 1
    look[:2, :, :, 0] = -14                  # en lo oscuro la tabla gira el tono: aplicarla antes de exponer se nota
    x = np.linspace(0, 1, 64)
    pr.look, pr.look_srgb, pr.exposure, pr.hsm, pr.hsm_srgb = look, True, 0.0, [None, None], False
    pr.curve = np.stack([x, 1 - (1 - x) ** 3], 1) if curve else None
    pr.name, pr.camera, pr.path = "Camera ST", "ACME X1", "x.dcp"
    return pr


def scene(seed=0, h=60, w=80, k=0.12):
    rng = np.random.default_rng(seed)
    small = rng.uniform(0.02, 1, (6, 8, 3)).astype(np.float32) * k
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_NEAREST)


TRUE = {"e0": 1.2, "light": [0, 0, 1, 1, 1, 0, 0, 0, 0], "color": [0.05, 0.06] * (CL.NH * len(CL.LUM))}


def photo(i, **kw):
    p = E.Photo(f"F{i:03d}.ARW", name=f"F{i:03d}", when=dt.datetime(2026, 1, 1, 12, i))
    p.ev = p.ev_auto = 2.0
    p.lum_med = 0.05
    for k, v in kw.items():
        setattr(p, k, v)
    return p


class Base(unittest.TestCase):
    def setUp(self):
        self.pr = profile()
        for target, value in ((("camera_of",), ("ACME", "X1")), (("camera_style",), "Standard")):
            m = mock.patch.object(E, target[0], lambda path, v=value: v)
            m.start()
            self.addCleanup(m.stop)
        m = mock.patch.object(E, "camera_profile_for", lambda path, name=None: self.pr)
        m.start()
        self.addCleanup(m.stop)

    def st(self, **kw):
        s = E.Settings(style=dict(E.styles.BASE, cam=dict(v=1, models={KEY: TRUE}, ev={}, contrast=0.28)), camera_match=True)
        for k, v in kw.items():
            setattr(s, k, v)
        return s


class Render(Base):
    def test_same_color_whatever_the_exposure(self):
        a = scene()
        x = CL.render(a, self.pr, None, 1.0)
        y = CL.render(a / 4, self.pr, None, 3.0)
        self.assertLess(np.abs(x - y).max(), 0.004)

    def test_greys_stay_grey_and_order_is_kept(self):
        g = np.repeat(np.linspace(0, 3, 200, dtype=np.float32)[None, :, None], 3, 2)
        y = CL.render(g, self.pr, TRUE, 0.0)
        self.assertLess(np.ptp(y, axis=2).max(), 0.02)
        self.assertGreater(np.diff(y[0, :, 1]).min(), -0.004)

    def test_highlights_keep_steps(self):
        v = CL.shoulder(np.array([0.5, 0.72, 1.0, 1.5, 2.5]))
        self.assertAlmostEqual(v[0], 0.5)
        self.assertTrue((np.diff(v) > 0.004).all() and v[-1] < 1)


class Learn(Base):
    def test_fit_recovers_the_camera(self):
        pairs = []
        for i in range(8):
            p = np.random.default_rng(i).uniform(0.01, 0.35, (1, 1500, 3)).astype(np.float32)
            pairs.append((p, CL.render(p, self.pr, TRUE, 1.2)))
        m = CL.fit(pairs, self.pr)
        self.assertAlmostEqual(m["e0"], 1.2, delta=0.11)
        p = np.random.default_rng(99).uniform(0.01, 0.35, (1, 1500, 3)).astype(np.float32)
        want = CL._lab(CL.render(p, self.pr, TRUE, 1.2))
        before = np.median(np.linalg.norm(CL._lab(CL.render(p, self.pr, None, 1.2)) - want, axis=1))
        after = np.median(np.linalg.norm(CL._lab(CL.render(p, self.pr, m, m["e0"])) - want, axis=1))
        self.assertLess(after, before * 0.45)
        json.dumps(m)

    def test_few_pairs_no_model(self):
        with mock.patch.object(CL, "pair", lambda path, seed=0: None):
            self.assertEqual(CL.learn([photo(i) for i in range(9)]), {})
        self.assertEqual(CL.learn([photo(i) for i in range(3)]), {})

    def test_session_keeps_its_model(self):
        with tempfile.TemporaryDirectory() as d:
            st = self.st(cache_dir=os.path.join(d, "previas"))
            with mock.patch.object(CL, "learn", lambda photos, known=None, cancel=None: known or {KEY: TRUE}) as _:
                a = CL.session([photo(i) for i in range(6)], st)
            self.assertTrue(os.path.exists(os.path.join(d, CL.FILE)))
            with mock.patch.object(CL, "pair", side_effect=AssertionError("no se vuelve a aprender")):
                b = CL.session([photo(i) for i in range(6)], st)
            self.assertEqual(a["models"], b["models"])


class Light(Base):
    def test_offsets(self):
        ok = 0.18 * 2 ** -1.2
        ps = [photo(i, face_lin=ok) for i in range(9)]
        ps[3].face_lin = ok * 4             # cara quemada
        ps[5].face_lin = ok / 8             # cara muy oscura
        o = CL.offsets(ps, {KEY: TRUE})
        self.assertLess(o["F003"], -0.8)
        self.assertGreater(o["F005"], 0.6)
        self.assertNotIn("F001", o)


class Engine(Base):
    def test_off_by_default(self):
        s = E.Settings()
        self.assertFalse(s.camera_match or s.feature_sharp)
        self.assertIsNone(CL.model_for(photo(1), self.st(camera_match=False)))

    def test_session_key(self):
        import session_presets as SP
        from live import events
        self.assertIn("cam_match", SP.KEYS)
        self.assertFalse(events.settings_from({}).camera_match)
        st = events.settings_from({"cam_match": True})
        self.assertTrue(st.camera_match and st.feature_sharp)

    def test_when_it_does_not_apply(self):
        self.assertIsNotNone(CL.model_for(photo(1), self.st()))
        jpg = photo(1)
        jpg.path = "F001.JPG"
        self.assertIsNone(CL.model_for(jpg, self.st()))
        self.assertIsNone(CL.model_for(photo(1, live_style={"contrast": 0.1}), self.st()))
        st = self.st()
        st.style["target_q"] = [0.0, 50.0]              # un estilo aprendido manda
        self.assertIsNone(CL.model_for(photo(1), st))
        with mock.patch.object(E, "camera_of", lambda p: ("OTRA", "Z9")):
            self.assertIsNone(CL.model_for(photo(1), self.st()))
        self.pr = profile(curve=False)
        self.assertIsNone(CL.model_for(photo(1), self.st()))

    def test_develop_uses_the_camera_light_not_the_auto_one(self):
        x = cv2.resize(scene(3), (320, 240), interpolation=cv2.INTER_NEAREST)
        a = E.develop_lin(x, photo(1, ev=2.0), self.st())
        b = E.develop_lin(x, photo(1, ev=0.5), self.st())
        want = CL.render(x, self.pr, TRUE, 1.2)
        self.assertLess(abs(float(a.mean() - b.mean())), 0.004)
        self.assertLess(abs(float(a.mean() - want.mean())), 0.02)

    def test_load_dev_asks_for_the_scene_only_when_on(self):
        seen = []
        with mock.patch.object(E, "load_linear", lambda path, half, rebuild_highlights=False, clip=True, scene=False: seen.append(scene)):
            E.load_dev(photo(1), self.st())
            E.load_dev(photo(1), self.st(camera_match=False))
        self.assertEqual(seen, [True, False])

    def test_calibrate_adds_it_without_touching_the_rest(self):
        ps = [photo(i, tone_q=list(np.linspace(5, 95, 64)), chroma=10.0) for i in range(6)]
        st = E.Settings(style=dict(E.styles.PRESETS["Boda"]))
        plain = E.calibrate_session(copy.deepcopy(ps), st)
        self.assertNotIn("cam", plain)
        st.camera_match = True
        with mock.patch.object(CL, "learn", lambda photos, known=None, cancel=None: {KEY: TRUE}):
            got = E.calibrate_session(copy.deepcopy(ps), st)
        self.assertEqual(got["cam"]["contrast"], E.styles.PRESETS["Boda"]["contrast"])
        self.assertEqual({k: v for k, v in got.items() if k != "cam"}, plain)

    def test_session_contrast_slider_counts(self):
        x = cv2.resize(scene(3), (160, 120), interpolation=cv2.INTER_NEAREST)
        st = self.st()
        st.style["cam"]["cal"] = st.style["contrast"]
        more = self.st()
        more.style["cam"]["cal"] = more.style["contrast"]
        more.style["contrast"] += 0.3
        self.assertGreater(np.abs(E.develop_lin(x, photo(1), more) - E.develop_lin(x, photo(1), st)).max(), 0.01)

    def test_grain_is_cleaned_and_color_kept(self):
        rng = np.random.default_rng(0)
        x = np.full((300, 300, 3), 0.03, np.float32)
        x[:, 150:] *= (1.6, 0.8, 0.5)
        dirty = np.clip(x + rng.normal(0, 0.004, x.shape), 0, 1).astype(np.float32)
        y = CL.render(dirty, self.pr, TRUE, 1.2)
        n = E.noise_sigma(cv2.cvtColor(y, cv2.COLOR_RGB2YCrCb)[..., 0])
        st = self.st()
        st.style["cam"]["noise"] = {"F001": [n, n, 1.2]}
        out = E.develop_lin(dirty, photo(1, noise_y=n / 3, noise_c=n / 3), st)
        a, b = (cv2.cvtColor(np.ascontiguousarray(v[50:250, 180:280], np.float32), cv2.COLOR_RGB2Lab) for v in (y, out))
        self.assertLess(b[..., 0].std(), a[..., 0].std() * 0.65)
        self.assertGreater(np.hypot(*b[..., 1:].mean((0, 1))), np.hypot(*a[..., 1:].mean((0, 1))) * 0.93)

    def test_light_by_hand_counts(self):
        st = self.st()
        st.style["cam"]["base"] = {"F001": 2.0}
        self.assertAlmostEqual(CL.exposure(photo(1), st, TRUE), 1.2)
        self.assertAlmostEqual(CL.exposure(photo(1, ev=2.5), st, TRUE), 1.7)


class Window(Base):
    def test_previews_are_made_once_and_shown(self):
        import app
        with tempfile.TemporaryDirectory() as d:
            st = self.st(cache_dir=d)
            ph = photo(1, thumb=b"x", preview_ev=2.0)
            old = np.full((60, 80, 3), 40, np.uint8)
            ph.preview = cv2.imencode(".jpg", old)[1].tobytes()
            with mock.patch.object(E, "load_linear", lambda path, half, rebuild_highlights=False, clip=True, scene=False: globals()["scene"](3)):
                self.assertEqual(CL.previews([ph], st), 1)
                self.assertEqual(CL.previews([ph], st), 0)
            got = app.render_preview(ph, st.style).astype(np.float32) / 255
            want = CL.render(scene(3), self.pr, TRUE, 1.2)
            self.assertLess(abs(float(got.mean() - want.mean())), 0.02)
            self.assertTrue(CL.shown(ph, st.style, mini=True))
            self.assertLess(app.render_preview(ph, dict(E.styles.BASE)).mean(), 60)       # apagado: la de siempre

    def test_changing_the_look_exports_again(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, ".phootflow"))
            with open(E._done_file(d), "w", encoding="utf-8") as f:
                f.write("F001.ARW\n")
            E.redo_exports(d)
            self.assertEqual(E.exported_names(d), set())
            E.redo_exports(d)


if __name__ == "__main__":
    unittest.main()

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
KNOWN = CL.known_models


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

    def learned(self, truth, today):
        """Aprende de 9 fotos cuyo JPG da `truth(píxeles)`; `today` = las mismas con el revelado de siempre."""
        asked = []

        def pair(path, seed=0, n=1500, ph=None):
            p = np.random.default_rng(seed).uniform(0.01, 0.35, (1, 1500, 3)).astype(np.float32)
            j = truth(p, seed)
            asked.append(ph is not None)
            return (p, j) if ph is None else (p, j, today(j))
        with mock.patch.object(CL, "pair", pair):
            return CL.learn([photo(i) for i in range(9)]), asked, pair

    def test_only_used_if_closer_on_photos_kept_apart(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(CL, "_store_file", lambda: os.path.join(d, "c.json")):
            good, asked, _ = self.learned(lambda p, s: CL.render(p, self.pr, TRUE, 1.2), lambda j: j * 0.7)
            self.assertEqual(sum(asked), 3)
            self.assertLess(good[KEY]["check"][0], good[KEY]["check"][1])
            self.assertEqual(good[KEY]["pairs"], 6)
            self.assertEqual(CL.rejected(), {})
            # aprendizaje malo a propósito: cada JPG con otra luz y otro color, sin relación con la escena
            rnd = lambda p, s: np.random.default_rng(1000 + s).uniform(0, 1, p.shape).astype(np.float32)  # noqa: E731
            bad, _, pair = self.learned(rnd, lambda j: j * 0.97)
            self.assertEqual(bad, {})
            why = CL.rejected()[KEY]
            self.assertIn("no se usa", why["motivo"])
            self.assertGreater(why["aprendido"], why["siempre"])
            with mock.patch.object(CL, "pair", side_effect=AssertionError("no se vuelve a probar")):
                self.assertEqual(CL.learn([photo(i) for i in range(9)]), {})
            CL.keep_models({"B|x": TRUE})
            self.assertIn(KEY, CL.rejected())

    def test_bad_model_leaves_the_session_as_today(self):
        ps = [photo(i, tone_q=list(np.linspace(5, 95, 64)), chroma=10.0) for i in range(9)]
        st = E.Settings(style=dict(E.styles.PRESETS["Boda"]))
        plain = E.calibrate_session(copy.deepcopy(ps), st)
        st.camera_match = True
        rnd = lambda path, seed=0, n=1500, ph=None: tuple(np.random.default_rng(seed + k).uniform(0, 1, (1, 900, 3)).astype(np.float32)  # noqa: E731
                                                          for k in ((0, 500) if ph is None else (0, 500, 500)))
        with tempfile.TemporaryDirectory() as d, mock.patch.object(CL, "_store_file", lambda: os.path.join(d, "c.json")), \
                mock.patch.object(CL, "pair", rnd):
            self.assertEqual(E.calibrate_session(ps, st), plain)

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


class ShadowGrain(unittest.TestCase):
    def test_bright_centre_does_not_hide_the_grain_of_the_shadows(self):
        rng = np.random.default_rng(4)
        y = np.full((900, 1200, 3), 0.7, np.float32)
        y[:, :420] = 0.16
        y[:, :420] += rng.normal(0, 0.012, (900, 420, 1)).astype(np.float32)
        y[:, 420:] += rng.normal(0, 0.002, (900, 780, 1)).astype(np.float32)
        m = CL.measure(y, 1.0)
        self.assertEqual(len(m), 4)
        self.assertGreater(m[3], m[0] * 2)
        self.assertAlmostEqual(CL.measure(y[:, 420:], 1.0)[3], CL.measure(y[:, 420:], 1.0)[0])      # sin sombras, lo de siempre

    def test_old_measures_still_work(self):
        st = mock.Mock(style={"cam": {"noise": {"F": [0.01, 0.02, 1.0]}}})
        ph = mock.Mock()
        ph.name = "F"
        self.assertEqual(CL.noise(ph, st, 1.0), (0.01, 0.02, 0.01))


class OtherModules(Base):
    """STUDIO, EDITS y EVENTS parten de lo mismo; lo ya editado no lo lleva."""

    def setUp(self):
        super().setUp()
        for target, value in ((CL, {"known_models": lambda: {KEY: TRUE}}), (dcp, {"style_profile": lambda *a: self.pr})):
            for k, v in value.items():
                m = mock.patch.object(target, k, v)
                m.start()
                self.addCleanup(m.stop)
        self.dir = tempfile.mkdtemp()
        self.raw = os.path.join(self.dir, "F001.ARW")

    def work(self, **values):
        wd = os.path.join(self.dir, "Editadas", ".phootflow")
        os.makedirs(os.path.join(wd, "previas"), exist_ok=True)
        for n, d in (("analisis.json", {}), ("ajustes.json", values), (os.path.join("previas", CL.SHOWN), {"F001": {"sig": [0.9, 0, 0]}})):
            with open(os.path.join(wd, n), "w", encoding="utf-8") as f:
                json.dump(d, f)

    def test_who_gets_it(self):
        self.assertEqual(CL.look_for(self.raw)["ev"], 0.0)                 # carpeta sin sesión
        self.work(cam_match=True)
        self.assertAlmostEqual(CL.look_for(self.raw)["ev"], -0.3)          # la luz igualada en EVENTS
        self.work(quality=90)
        self.assertIsNone(CL.look_for(self.raw))                           # editada con el revelado de antes
        self.assertIsNone(CL.look_for(os.path.join(self.dir, "F001.JPG")))

    def test_studio_at_zero_is_the_camera(self):
        import studio_engine as SE
        x = cv2.resize(scene(3), (320, 240), interpolation=cv2.INTER_NEAREST)
        s = SE.new_settings(cam_look=CL.look_for(self.raw), sharpen=0)
        self.assertEqual(SE.source(s), 2)
        got = SE.render(x, s, crop=False)
        self.assertLess(np.abs(got - CL.render(x, self.pr, TRUE, 1.2)).mean(), 0.006)
        self.assertGreater(SE.render(x, dict(s, exposure=1.0), crop=False).mean(), got.mean() + 0.05)
        self.assertEqual(SE.source(SE.new_settings()), 0)
        self.assertNotIn("cam_look", set(SE.DEFAULTS) - SE.PRESET_KEYS_EXCLUDED)

    def test_lowering_recovers_what_the_jpg_burnt(self):
        import studio_engine as SE
        x = np.full((120, 160, 3), 0.5, np.float32)
        x[:, 80:] = 0.7                                                    # dos blancos que el JPG daría iguales
        s = SE.new_settings(cam_look=CL.look_for(self.raw), sharpen=0)
        step = lambda **k: float(np.ptp(SE.render(x, dict(s, **k), crop=False)[60, (20, 140), 1]))  # noqa: E731
        self.assertGreater(step(exposure=-2), step() * 1.5)
        self.assertGreater(step(highlights=-100), step() * 1.2)

    def test_edits_same_base(self):
        import edits_engine as EE
        import studio_engine as SE
        x = cv2.resize(scene(3), (320, 240), interpolation=cv2.INTER_NEAREST)
        s = SE.new_settings(cam_look=CL.look_for(self.raw), sharpen=0)
        asked = []
        with mock.patch.object(E, "load_linear", lambda path, half, rebuild_highlights=False, clip=True, scene=False: asked.append(scene) or x):
            got = EE.render_base(self.raw, s, True)
            EE.render_base(self.raw, SE.new_settings(), True)
        self.assertEqual(asked, [True, False])
        self.assertLess(np.abs(got - SE.render(x, s, crop=False)).mean(), 0.004)

    def test_graphics_only_new_photos(self):
        import graphics_engine as G
        x = cv2.resize(scene(3), (320, 240), interpolation=cv2.INTER_NEAREST)
        asked = []
        el = G.base_el("image", 0, 0, 10, 10, path=self.raw)
        self.assertTrue(el["as_camera"])
        with mock.patch.object(E, "load_linear", lambda path, half, rebuild_highlights=False, clip=True, scene=False: asked.append(scene) or x):
            new, old = G.load_rgb(self.raw, 0, True), G.load_rgb(self.raw)
        self.assertEqual(asked, [True, False])
        self.assertLess(abs(new.mean() / 255 - CL.render(x, self.pr, TRUE, 1.2).mean()), 0.01)
        self.assertGreater(abs(float(new.mean()) - float(old.mean())), 1)

    def test_store_never_changes_a_known_camera(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(CL, "_store_file", lambda: os.path.join(d, "c.json")), \
                mock.patch.object(CL, "known_models", KNOWN):
            CL.keep_models({KEY: TRUE})
            CL.keep_models({KEY: dict(TRUE, e0=9.0), "B|x": TRUE})
            self.assertEqual(CL.known_models()[KEY]["e0"], 1.2)
            self.assertIn("B|x", CL.known_models())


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

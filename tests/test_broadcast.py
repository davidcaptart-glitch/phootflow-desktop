"""BROADCAST, el motor: el plató que vuelve, quién sale, la imagen, el sonido, grabar de verdad con cámaras simuladas, los cortes y «Llevar a Montar».
Nada abre una cámara ni un micrófono."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from fractions import Fraction as F
from unittest import mock

import numpy as np

import tests._qt_env as QE

import broadcast as BC
import broadcast.battery as BT
import broadcast.director as D
import broadcast.finish as FI
import broadcast.mix as X
import broadcast.montar as MO
import broadcast.plato as P
import broadcast.ready as RD
import broadcast.sound as SO
import broadcast.sources as SR

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def three(**kw):
    p = P.new("Los jueves", [(f"sim:cam:{i}", f"Cámara {i}") for i in (1, 2, 3)], [("sim:mic:1:2", "a"), ("sim:mic:2:2", "b")])
    p["titles"] = [{"id": "t1", "a": "Ana Ribera", "b": "Fotógrafa"}]
    p.update(size="720", **kw)
    return P.normalize(p)


class Plato(unittest.TestCase):
    def test_comes_back_and_survives_rubbish(self):
        cfg = tempfile.mkdtemp()
        self.assertIsNone(P.last(cfg))
        a, b = three(), P.new("Otro")
        a["mine"] = 1
        P.save(cfg, b)
        P.save(cfg, a)
        self.assertEqual((P.last(cfg)["name"], P.last(cfg)["mine"], len(P.all_of(cfg))), ("Los jueves", 1, 2))
        self.assertEqual(P.last(cfg), a)
        with open(os.path.join(cfg, "broadcast", "platos", "roto.json"), "w") as f:
            f.write("{")
        self.assertEqual(len(P.all_of(cfg)), 2)
        P.forget(cfg, a["id"])
        self.assertEqual(P.last(cfg)["name"], "Otro")
        bad = P.normalize({"cams": [{"id": "c", "delay": "x"}, 3], "scenes": [{"kind": "cam", "cams": ["no"]}, {"kind": "two", "cams": ["c"]}], "mode": 7, "fps": 99, "rules": {"wait": "nan"}})
        self.assertEqual((bad["scenes"], bad["mode"], bad["fps"], bad["rules"]["wait"], bad["cams"][0]["delay"]), ([], "hand", 25, .6, 0))

    def test_scenes_follow_the_cameras(self):
        p = three()
        self.assertEqual([P.scene_name(p, s) for s in p["scenes"]], ["Todos", "Persona 1", "Persona 2", "Entrada", "Pausa"])
        self.assertEqual(P.can_auto(p), "")
        P.drop(p, "cams", p["cams"][1]["id"])
        self.assertEqual(len(p["scenes"]), 4)
        p["mics"] = p["mics"][:1]
        self.assertIn("micrófono", P.can_auto(p))

    def test_what_is_missing_today(self):
        p = three()
        cams, mics = [("sim:cam:1", "Cámara 1"), ("sim:cam:2", "Cámara 2")], [("sim:mic:1:2", "a"), ("sim:mic:2:2", "b")]
        self.assertEqual(P.away(p, cams, mics), ["Cámara 3"])
        P.rejoin(p, [*cams, ("sim:cam:3", "Buena")], mics)                    # apunta cómo se llama
        self.assertEqual(P.rejoin(p, [*cams, ("otro puerto", "Buena")], mics), 1)
        self.assertEqual(p["cams"][2]["dev"], "otro puerto")


class Director(unittest.TestCase):
    def play(self, d, turns, t=0.0):
        out = []
        for who, secs in turns:
            for _ in range(round(secs / D.STEP)):
                t += D.STEP
                out.append((t, d.step(*((0, d.n) if who == "all" else (D.WIDE, 0) if who is None else (who, 1)), t)))
        return out

    def test_shows_who_speaks_soon_but_not_a_cough(self):
        d = D.Live(2)
        out = self.play(d, [(None, 4), (0, 6), (1, .3), (0, 3), (1, 5)])
        to0 = next(t for t, w in out if w == 0)
        to1 = next(t for t, w in out if w == 1)
        self.assertTrue(4 < to0 < 5.2, to0)
        self.assertTrue(13.3 < to1 < 14.6, to1)

    def test_everyone_when_all_talk_or_nobody_does(self):
        d = D.Live(2)
        self.assertEqual(self.play(d, [(None, 4), (0, 6), ("all", 5)])[-1][1], D.WIDE)
        d = D.Live(2)
        self.assertEqual(self.play(d, [(None, 4), (0, 6), (None, 4)])[-1][1], D.WIDE)

    def test_never_two_changes_together(self):
        d = D.Live(3)
        out = self.play(d, [(None, 4)] + [(i % 3, 1.2) for i in range(20)])
        cuts = [b[0] for a, b in zip(out, out[1:]) if a[1] != b[1]]
        self.assertTrue(cuts and all(y - x >= 2.5 - 1e-6 for x, y in zip(cuts, cuts[1:])))


    def test_the_microphone_of_one_hears_the_other(self):
        import tools.medir_voces as V
        for leak, least in ((12, .85), (6, .85)):
            mic, *true = V.talk(np.random.default_rng(7), 2, 90, leak, [0, -8])
            ok, wrong, late, _, bad, _ = V.judge(V.run(mic, [0.0, -8.0]), *true)
            self.assertTrue(ok > least and wrong < .1 and late < 1.2 and bad < .15, (leak, ok, wrong, late, bad))

    def test_a_knock_on_the_table_is_nobody(self):
        t = np.arange(4000) / 8000
        knock = (.5 * np.sin(2 * np.pi * 70 * t) * np.exp(-t / .04)).astype(np.float32)
        e = D.Ears(2, 8000)
        for k in range(20):
            e.hear([np.random.default_rng(k + i).normal(size=400).astype(np.float32) * 4e-4 for i in range(2)])
        self.assertTrue(all(e.hear([knock[k:k + 400]] * 2)[1] == 0 for k in range(0, 1600, 400)))

    def test_the_host_the_guest_and_following_someone(self):
        d = D.Live(2, host=0)
        self.play(d, [(None, 4), (1, 12)])
        self.assertEqual(self.play(d, [(0, .9)], 16)[-1][1], 1)                  # un «ajá» de quien presenta no corta al invitado
        self.assertEqual(self.play(d, [(0, 3)], 17)[-1][1], 0)
        d.follow = 1
        self.assertEqual((self.play(d, [(0, 1)], 20)[-1][1], D.words(d.why, "Leo")), (1, "Sigues a Leo"))


class Battery(unittest.TestCase):
    def r(self, pct, plugged=False, at=0.0):
        return {"pct": pct, "plugged": plugged, "source": "system", "at": at}

    def test_each_warning_once_and_time_only_with_readings(self):
        w = BT.Watch()
        self.assertEqual(w.put(self.r(80, True)), [])
        self.assertEqual([k for k, _t in w.put(self.r(34, at=0))], ["off"])
        self.assertIsNone(w.left())
        (key, text), = w.put(self.r(30, at=60))
        self.assertEqual((key, "min" in text, w.put(self.r(29, at=90))), ("low", False, []))
        (key, text), = w.put(self.r(15, at=1140))                                   # 19 puntos en 19 minutos
        self.assertEqual((key, w.left(), w.end()), ("last", 15, False))
        self.assertIn("Quedan unos 15 min", text)
        w.put(self.r(3, at=1200))
        self.assertTrue(w.end())
        w.put(self.r(20, True, 1300))
        self.assertFalse(w.end())
        self.assertEqual([k for k, _t in w.put(self.r(20, at=1400))], ["low"])

    def test_nothing_is_made_up(self):
        w = BT.Watch("Cámara de Ana", "cam")
        (_k, text), = w.put(dict(self.r(None), plugged=None, source=""))
        self.assertEqual(text, "Cámara de Ana: batería desconocida: enchúfala.")
        self.assertEqual(w.put(None), [])
        self.assertIsNone(w.left())
        d = {"pct": None, "plugged": None, "source": "", "at": 0}
        self.assertEqual(BT.parse_mac("Now drawing from 'Battery Power'\n -InternalBattery-0 (id=1)\t57%; discharging; 3:10 remaining", d), self.r(57))
        self.assertIsNone(BT.parse_mac("Now drawing from 'AC Power'", d))
        got = BT.read()
        self.assertTrue(got is None or got["pct"] is None or 0 <= got["pct"] <= 100)


class Picture(unittest.TestCase):
    def test_colours_survive_and_cameras_are_not_written(self):
        a = np.zeros((108, 192, 3), np.uint8)
        a[:] = (40, 40, 208)
        f = X.nv12(a)
        self.assertLess(np.abs(X.bgr(f).astype(int) - a).max(), 5)
        keep = f.copy()
        X.two(f, X.nv12(a[:, ::-1]))
        X.fade(f, f, .5)
        t = X.Title("Ana", "Fotógrafa", 192, 108)
        g = f.copy()
        t.put(g)
        self.assertTrue((f == keep).all() and (g != f).any())

    def test_every_camera_kind_gives_the_same_colour(self):
        """BT.601 o 709, completo o de vídeo: lo que se ve es lo mismo."""
        rgb = np.array([.8, .3, .15])
        want = X.nv12(np.full((36, 64, 3), np.round(rgb[::-1] * 255), np.uint8))
        for bt601 in (True, False):
            for full in (True, False):
                m = SR._to_ycc(.299, .114, full) if bt601 else SR._to_ycc(.2126, .0722, full)
                c = m[:, :3] @ (rgb * 255) + m[:, 3]
                y = np.full((72, 128), round(c[0]), np.uint8)
                cc = np.broadcast_to(np.round(c[1:]).astype(np.uint8), (36, 64, 2)).copy()
                got = SR.pack(y, cc, 64, 36, bt601, full)
                self.assertLess(np.abs(got.astype(int) - want).max(), 3, (bt601, full))


class Sound(unittest.TestCase):
    def test_a_lane_always_gives_what_is_asked(self):
        ln = SO.Lane()
        self.assertEqual(len(ln.take(1920)), 1920)
        for k in range(200):                                          # un reloj un poco más rápido: no se acumula
            ln.give(np.full((1926, 1), 1000, np.int16))
            self.assertEqual(len(ln.take(1920)), 1920)
        self.assertLess(abs(ln.n - ln.target), 6000)
        self.assertEqual(ln.short, 0)

    def test_the_mix_never_clips_and_lowers_who_is_quiet(self):
        m = SO.Mixer()
        t = np.arange(1920) / 48000
        loud, soft = (.9 * np.sin(2 * np.pi * 300 * t)).astype(np.float32), (.05 * np.sin(2 * np.pi * 500 * t)).astype(np.float32)
        for _ in range(50):
            out = m.mix([("a", loud, 12.0), ("b", soft, 0.0)], 1920)
        self.assertLessEqual(np.abs(out.astype(int)).max(), 32767 * .9)
        self.assertLess(m.share["b"], .5)


class Ready(unittest.TestCase):
    def test_says_what_is_wrong(self):
        p = three()
        st = {"cams": {c["id"]: {"ok": i != 1, "why": ""} for i, c in enumerate(p["cams"])}, "mics": {m["id"]: {"ok": True, "why": ""} for m in p["mics"]},
              "levels": {p["mics"][0]["id"]: -20.0, p["mics"][1]["id"]: -90.0}, "free": 1e9, "ms": 10, "late": 0}
        rows = RD.look(p, st, {p["mics"][0]["id"]: -20.0, p["mics"][1]["id"]: -90.0}, 0)
        by = {r["key"]: r["kind"] for r in rows}
        self.assertEqual((by["cam:" + p["cams"][0]["id"]], by["cam:" + p["cams"][1]["id"]]), ("ok", "warn"))
        self.assertEqual((by["mic:" + p["mics"][0]["id"]], by["mic:" + p["mics"][1]["id"]], by["disk"]), ("ok", "warn", "error"))
        self.assertFalse(RD.can(rows))


class Montar(unittest.TestCase):
    def test_shots_and_titles(self):
        rows = [{"f": 0, "scene": "a"}, {"f": 10, "scene": "b"}, {"f": 10, "scene": "c"}, {"f": 12, "title": "t"}, {"f": 20, "scene": "c"}, {"f": 99, "scene": "a"}]
        self.assertEqual(MO.shots(rows, 50), [(0, 10, "a"), (10, 50, "c")])
        self.assertEqual(MO.titles(rows, 50), [(12, 50, "t")])
        self.assertEqual(MO._outside(0, 10, [(2, 4), (8, 20)]), [(0, 2), (4, 8)])


class Recording(unittest.TestCase):
    """La mesa de verdad, en su proceso, con todo simulado."""

    @classmethod
    def setUpClass(cls):
        cls.app = QE.app()
        cls.env = mock.patch.dict(os.environ, {SR.SIM: "3"})
        cls.env.start()
        cls.cfg = tempfile.mkdtemp()

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        shutil.rmtree(cls.cfg, ignore_errors=True)

    def wait(self, f, s=30):
        t = time.monotonic()
        while not f() and time.monotonic() - t < s:
            self.app.processEvents()
            time.sleep(.01)
        self.assertTrue(f())

    def desk(self, p):
        from broadcast.link import Desk
        d = Desk(self.cfg)
        d.end, d.said_all, d.dead = [], [], []
        d.stopped.connect(d.end.append)
        d.said.connect(lambda n: d.said_all.append(n["text"]))
        d.died.connect(d.dead.append)
        self.addCleanup(d.close)
        d.start(p)
        self.wait(lambda: d.state.get("cams") and all(c["ok"] for c in d.state["cams"].values()))
        return d

    def test_record_change_and_take_to_the_editor(self):
        import cv2
        import video.model as M
        p = three(mode="hand")
        d = self.desk(p)
        s = [x["id"] for x in p["scenes"]]
        out = os.path.join(self.cfg, "uno")
        d.send(scene=s[0])
        d.record(out, "Prueba")
        self.wait(lambda: d.state.get("seconds", 0) > 1)
        d.send(scene=s[1], title="t1")
        self.wait(lambda: d.state["seconds"] > 2.2)
        d.send(scene=s[3])
        self.wait(lambda: d.state["seconds"] > 3.2)
        d.send(scene=s[2], title="")
        self.wait(lambda: d.state["seconds"] > 4.2)
        self.assertIsNotNone(d.picture(0)[1])
        d.stop()
        self.wait(lambda: d.end)
        d.close()
        r = FI.finish(out)
        self.assertEqual((r["state"], r["kept"], r["cut"], r["missed"]), ("done", {}, False, 0))
        self.assertEqual(sorted(os.listdir(out)), sorted(["Programa.mp4", "Cámara General.mp4", "Cámara Persona 1.mp4", "Cámara Persona 2.mp4", "Voz Persona 1.wav",
                                                          "Voz Persona 2.wav", "Mezcla.wav", "cambios.jsonl", "grabacion.json"]))
        self.assertEqual({f["frames"] for f in r["files"] if "frames" in f}, {r["frames"]})      # todos miden lo mismo
        doc = MO.project(r)
        clips = M.main_track(doc)["clips"]
        self.assertEqual([doc["media"][c["media"]]["name"] for c in clips], ["Cámara General.mp4", "Cámara Persona 1.mp4", "Programa.mp4", "Cámara Persona 2.mp4"])
        self.assertTrue(all(c["in"] == c["start"] for c in clips))                               # cada corte, en su misma imagen
        self.assertEqual(M.duration(doc), F(r["frames"], 25))
        texts = [c for t in M.tracks(doc, "title") for c in t["clips"]]
        self.assertEqual([t["text"] for t in texts], ["Ana Ribera\nFotógrafa"])
        cap = cv2.VideoCapture(os.path.join(out, "Programa.mp4"))                                 # en cada corte, el programa y su cámara son la misma imagen
        cam = cv2.VideoCapture(os.path.join(out, "Cámara Persona 2.mp4"))
        k = int(clips[-1]["start"] * 25) + 12
        for c in (cap, cam):
            c.set(cv2.CAP_PROP_POS_FRAMES, k)
        self.assertLess(np.abs(cap.read()[1].astype(int) - cam.read()[1]).mean(), 3)
        cap.release()
        cam.release()
        self.assertEqual(M.normalize(M.to_json(doc))["name"], "Prueba")

    def test_a_camera_goes_and_the_rest_goes_on(self):
        p = three(mode="hand", each=False)
        p["cams"][0]["dev"] += "?lost=7"
        d = self.desk(p)
        d.record(os.path.join(self.cfg, "dos"), "x")
        self.wait(lambda: any("no da señal" in t for t in d.said_all))
        self.wait(lambda: d.state["scene"] != p["scenes"][0]["id"])                               # lo que sale no se queda a oscuras
        self.assertTrue(d.recording)
        d.close()                                                                                # cerrar guarda
        r = FI.finish(os.path.join(self.cfg, "dos"))
        self.assertIn(p["cams"][0]["id"], r["lost"])
        self.assertGreater(r["frames"], 25)

    def test_killed_in_the_middle(self):
        p = three()
        for c in p["cams"]:
            c["dev"] += "?jpeg=1"                                                                 # con detalle, como una de verdad: se va escribiendo seguido
        d = self.desk(p)
        out = os.path.join(self.cfg, "tres")
        d.record(out, "x")
        self.wait(lambda: d.state.get("seconds", 0) > 5)
        d.proc.kill()
        self.wait(lambda: d.dead)
        self.assertEqual(d.end, [out])
        self.assertIn(out, [r["folder"] for r in FI.pending(self.cfg)])
        r = FI.finish(out)
        self.assertTrue(r["cut"] and r["why"])
        self.assertEqual(r["kept"], {})
        self.assertGreater(r["frames"], 25 * 2)
        self.assertNotIn(out, [r["folder"] for r in FI.pending(self.cfg)])
        self.assertTrue(MO.project(r)["tracks"])

    def test_the_window_dies_and_the_desk_saves(self):
        code = ("import sys,os;from PySide6.QtCore import QCoreApplication as Q;from broadcast.link import Desk;import json,time;a=Q([]);d=Desk(sys.argv[1]);"
                "d.start(json.loads(sys.argv[2]));t=time.time()\n"
                "while time.time()-t<25 and d.state.get('seconds',0)<2:\n a.processEvents();time.sleep(.01)\n"
                " if d.state.get('cams') and not d.recording:d.record(sys.argv[3],'x')\n"
                "os._exit(0)")
        out = os.path.join(self.cfg, "cuatro")
        subprocess.run([sys.executable, "-c", code, self.cfg, json.dumps(three()), out], cwd=ROOT, timeout=60, capture_output=True)
        self.wait(lambda: (FI.info(out) or {}).get("state") == "stopped", 20)
        r = FI.finish(out)
        self.assertEqual((r["kept"], r["cut"]), ({}, False))
        self.assertIn("se cerró", r["why"])


class Disk(unittest.TestCase):
    def test_full_disk_stops_and_keeps(self):
        from broadcast.desk import Desk
        QE.app()
        made = []

        class Fake:
            def __init__(self, path, *_a):
                self.path, self.n, self.done, self.why, self.missed = path, 0, False, "", 0
                made.append(self)

            def image(self, k, a):
                self.n += 1

            def sound(self, at, x):
                pass

            def end(self):
                self.done = True
        free = [1e12]
        board = mock.Mock()
        d = Desk(three(), board, Fake, lambda _d: free[0])
        self.addCleanup(d.close)
        out = tempfile.mkdtemp()
        t = time.monotonic()
        d.start(out, "x")

        def run(f, s=6):
            while not f() and time.monotonic() - t < s:
                d.tick()
                time.sleep(.005)
        run(lambda: made[0].n > 30)
        d.set_plato(dict(d.p, mics=[dict(m, gain=3.0, mute=True) for m in d.p["mics"]]))          # tocar el volumen no deja ninguna cámara a oscuras
        self.assertTrue(all(d.shot(c["id"]) is not d.dark[c["id"]] for c in d.p["cams"]))
        free[0] = 1e8
        run(lambda: d.rec is None)
        self.assertIsNone(d.rec)
        self.assertIn("disco se ha llenado", FI.info(out)["why"])
        self.assertEqual({m.n for m in made}, {made[0].n})
        d.start(out, "x")                                                                        # y sin sitio no se empieza
        self.assertIsNone(d.rec)
        self.assertIn("poco sitio", d.notes[-1]["text"])


class Off(unittest.TestCase):
    def test_off_until_asked(self):
        with mock.patch.dict(os.environ):
            os.environ.pop(BC.ENV_VAR, None)
            s = mock.Mock(value=lambda _k: None)
            self.assertFalse(BC.wanted(s))
            s.value = lambda _k: "true"
            self.assertTrue(BC.wanted(s))


if __name__ == "__main__":
    unittest.main()

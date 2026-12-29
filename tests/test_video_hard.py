"""VIDEO con archivos como los de verdad: girados, de ritmo variable, 4K, 50/60, mudos, mono, H.265, HDR de iPhone, 10 bits 4:2:2 y cortados.
Los fabrica el FFmpeg de este equipo (solo para probar: PhootFlow no lo lleva); sin él, se saltan. Y las copias ligeras."""
import os
import shutil
import subprocess
import tempfile
import unittest
from fractions import Fraction as F

import tests._qt_env as QE  # noqa: E402

import numpy as np

import video.light as L
import video.media as MD
import video.model as M
import video.ops as O
import video.paint as P
from tests import video_media as V

FF = shutil.which("ffmpeg")
BT = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]


def make(path, size="640x360", rate="25", vf="", args=(), sound=(), seconds=2):
    """Gris, con la esquina de arriba a la izquierda roja y, desde el segundo 1, la de abajo a la derecha verde."""
    src = (f"color=c=gray:s={size}:r={rate}:d={seconds},drawbox=x=0:y=0:w=iw/4:h=ih/4:c=red:t=fill,"
           "drawbox=x=iw*3/4:y=ih*3/4:w=iw/4:h=ih/4:c=lime:t=fill:enable='gte(t,1)'" + (f",{vf}" if vf else ""))
    snd = ["-f", "lavfi", "-i", f"sine=440:d={seconds}"] if sound else []
    r = subprocess.run([FF, "-loglevel", "error", "-y", "-threads", "2", "-f", "lavfi", "-i", src, *snd, "-c:v", "libx264", "-preset", "ultrafast",
                        "-pix_fmt", "yuv420p", *args, *sound, path], capture_output=True, text=True)
    if r.returncode:
        raise unittest.SkipTest("este FFmpeg no sabe hacer la muestra: " + r.stderr[-200:])
    return path


def corners(a):
    h, w = a.shape[:2]
    return [a[int(h * y), int(w * x)].astype(int) for y in (.1, .9) for x in (.1, .9)]


def red(a):
    return [i for i, c in enumerate(corners(a)) if c[2] > 150 and c[1] < 90]


def green(a):
    return [i for i, c in enumerate(corners(a)) if c[1] > 150 and c[2] < 110]


@unittest.skipUnless(FF, "sin FFmpeg")
class Hard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QE.app()
        cls.dir = tempfile.mkdtemp()

    def check(self, path, size, r=(0,), g=(3,), fps=None, dur=2):
        m = MD.probe(path)
        self.assertEqual((m["w"], m["h"]), size)
        self.assertAlmostEqual(float(m["duration"]), dur, delta=.05)
        if fps:
            self.assertAlmostEqual(m["fps"], fps, delta=.02)
        x = MD.Reader(path)
        self.addCleanup(x.close)
        self.assertEqual((red(x.at(.5)), green(x.at(.5))), (list(r), []))
        self.assertEqual(green(x.at(.93)), [])
        self.assertEqual(green(x.at(1.07)), list(g))
        self.assertEqual(green(x.at(.2)), [])                         # y hacia atrás
        return m

    def p(self, name):
        return os.path.join(self.dir, name)

    def sound(self, path):
        import video.sound_qt as SQ
        a = np.fromfile(SQ.decode(path, self.dir), np.int16).reshape(-1, 2)
        return a

    def test_turned(self):
        base = make(self.p("b.mp4"))
        for deg, size, r, g in ((90, (360, 640), 2, 1), (180, (640, 360), 3, 0), (270, (360, 640), 1, 2)):
            with self.subTest(deg):
                out = self.p(f"g{deg}.mp4")
                subprocess.run([FF, "-loglevel", "error", "-y", "-display_rotation", str(deg), "-i", base, "-c", "copy", out], check=True)
                self.check(out, size, (r,), (g,))

    def test_uneven_rhythm(self):
        self.check(make(self.p("v.mp4"), "1280x720", "60", "select='not(mod(n,7))+not(mod(n,11))+lt(n,20)'", ["-fps_mode", "vfr", *BT]), (1280, 720))

    def test_50_60_ntsc_silent_and_mono(self):
        m = self.check(make(self.p("50.mp4"), "1920x1080", "50", args=BT), (1920, 1080), fps=50)
        self.assertEqual(len(self.sound(m["path"])), 0)
        m = self.check(make(self.p("60.mp4"), "1920x1080", "60", args=BT, sound=["-c:a", "aac", "-ac", "1", "-ar", "44100"]), (1920, 1080), fps=60)
        a = self.sound(m["path"])
        self.assertAlmostEqual(len(a) / 48000, 2, delta=.06)
        self.assertTrue((a[:, 0] == a[:, 1]).all())                   # mono: por los dos lados
        self.assertGreater(abs(a).max(), 1000)
        self.check(make(self.p("n.mov"), "1280x720", "30000/1001", args=BT), (1280, 720), fps=29.97)

    def test_h265_and_ten_bits(self):
        hv = ["-c:v", "libx265", "-x265-params", "log-level=none", "-tag:v", "hvc1"]
        self.check(make(self.p("h.mp4"), "1280x720", args=[*BT, *hv]), (1280, 720))
        self.check(make(self.p("s.mp4"), "1280x720", args=[*BT, "-pix_fmt", "yuv422p10le"]), (1280, 720))

    def test_iphone_hdr_comes_out_normal(self):
        p = make(self.p("i.mov"), "1280x720", "30", "scale=out_color_matrix=bt2020:out_range=tv,format=yuv420p10le,setparams=color_primaries=bt2020:color_trc=arib-std-b67:colorspace=bt2020nc",
                 ["-colorspace", "bt2020nc", "-color_primaries", "bt2020", "-color_trc", "arib-std-b67", "-pix_fmt", "yuv420p10le", "-c:v", "libx265",
                  "-x265-params", "log-level=none:colorprim=bt2020:transfer=arib-std-b67:colormatrix=bt2020nc", "-tag:v", "hvc1", "-movflags", "+write_colr"])          # los móviles escriben esa nota
        m = self.check(p, (1280, 720))
        self.assertEqual(m["hdr"], "hlg")
        x = MD.Reader(p)
        self.addCleanup(x.close)
        grey = corners(x.at(.5))[1]
        self.assertLess(max(grey) - min(grey), 6)                     # el gris sigue gris
        self.assertAlmostEqual(int(grey[1]), 136, delta=6)

    def test_cut_file_enters_up_to_where_it_reads_or_says_why(self):
        p = make(self.p("e.mp4"), "1280x720", args=[*BT, "-movflags", "+faststart", "-g", "10"], vf="noise=alls=20:allf=t")
        with open(p, "rb") as f:
            whole = f.read()
        for k in (.5, .02):
            with open(self.p("cortado.mp4"), "wb") as f:
                f.write(whole[:int(len(whole) * k)])
            try:
                m = MD.probe(self.p("cortado.mp4"))
                self.assertLess(m["duration"], F(17, 10))
                self.assertGreater(m["duration"], 0)
            except M.VideoError as e:
                self.assertIn("cortado.mp4", str(e))

    def test_light_copy_of_4k(self):
        cfg = tempfile.mkdtemp()
        m = self.check(make(self.p("4k.mp4"), "3840x2160", "60", args=BT), (3840, 2160), fps=60)
        self.assertTrue(L.worth(m))
        self.assertEqual(L.ready(cfg, m), "")
        self.assertFalse(L.make(cfg, m, lambda: True))
        self.assertEqual(os.listdir(L.folder(cfg)), [])               # dejarlo a medias no deja nada
        self.assertTrue(L.make(cfg, m))
        n = self.check(L.ready(cfg, m), (1280, 720), fps=30)
        self.assertLessEqual(abs(n["duration"] - m["duration"]), F(1, 20))
        doc = M.new_project()
        O.add_clip(doc, O.add_media(doc, m))
        p = P.Painter(cfg=cfg)
        self.addCleanup(p.close)
        p.light = True
        a = p.frame(doc, F(3, 2), 640, 360).astype(int)
        self.assertEqual([r.path for r in p.readers], [L.ready(cfg, m)])
        p.light = False
        b = p.frame(doc, F(3, 2), 640, 360).astype(int)
        self.assertIn(m["path"], [r.path for r in p.readers])
        self.assertLess(abs(a - b).mean(), 4)                         # se ve igual
        strict = P.Painter(strict=True, cfg=cfg)
        self.addCleanup(strict.close)
        strict.light = True
        strict.frame(doc, F(1), 64, 36)
        self.assertEqual([r.path for r in strict.readers], [m["path"]])     # al sacar, siempre el original


class Copies(unittest.TestCase):
    def test_small_videos_need_none(self):
        m = MD.probe(V.video(os.path.join(tempfile.mkdtemp(), "a.mp4"), 10))
        self.assertFalse(L.worth(m))

    def test_a_cube_that_changes_nothing(self):
        a = np.random.default_rng(1).integers(0, 256, (200, 64, 3), np.uint8)
        self.assertLessEqual(abs(MD.Cube(lambda x: x)(a).astype(int) - a).max(), 1)


if __name__ == "__main__":
    unittest.main()

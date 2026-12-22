"""Tres fotos con un defecto (oscura, torcida y con dominante) arregladas **solo con llamadas**, decidiendo con las
medidas y sin mirar la foto, como hará la IA. Están dibujadas (tests/studio_scenes.py) y se sabe cómo era la buena, así
que se compara con ella. `python -m tests.test_studio_ai_photos CARPETA` guarda el antes y el después y las cifras."""
import json
import os
import shutil
import sys
import tempfile
import unittest

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

import studio_ai_core as A  # noqa: E402
import studio_engine as SE  # noqa: E402
import tests.studio_scenes as S  # noqa: E402

GOAL = (45, 62)            # tono medio que se busca en una foto de interior normal
CASES = {"oscura": lambda: S.dark(-2.5), "torcida": lambda: S.crooked(3.5), "dominante": S.tinted}


def fix(call, photo: str) -> list:
    """Arregla una foto con llamadas, mirando solo números. Devuelve las llamadas que ha hecho."""
    done = []

    def do(aid, **kw):
        r = call(aid, photo=photo, **kw)
        done.append((aid, kw, r.get("step", "")))
        return r

    def look():
        return call("photo.measure", photo=photo)["measures"]
    m = look()
    if m["tilt"]["found"] != "none" and abs(m["tilt"]["degrees"]) >= 0.4:
        do("geometry.set", angle=m["tilt"]["angle"])
    if m["color"]["cast"] != "none" and m["color"]["confidence"] != "low":
        do("color.set", temp=m["color"]["neutral_temp"], tint=m["color"]["neutral_tint"])
    for _ in range(6):                                           # la luz, a pasos: cada medida dice si falta
        t = look()["tone"]
        if GOAL[0] <= t["median"] <= GOAL[1] or t["clipped_highlights"] > 1:
            break
        do("light.set", relative=True, exposure=0.5 if t["median"] < GOAL[0] else -0.3)
    n = look()["noise"]
    if n > 1.5:
        do("detail.set", nr_luma=min(60, round(n * 12)), nr_color=40)
    return done


def figures(call, photo: str) -> dict:
    m = call("photo.measure", photo=photo)["measures"]
    return {"tono medio (0-100)": m["tone"]["median"], "quemado (%)": m["tone"]["clipped_highlights"],
            "torcida (grados)": abs(m["tilt"]["degrees"]), "dominante (0 = ninguna)": m["color"]["strength"],
            "ruido (niveles)": m["noise"]}


def far(img: np.ndarray, good: np.ndarray, size: tuple) -> float:
    """Diferencia media de color (ΔE) con el mismo trozo de la foto buena (enderezar recorta los bordes: `size` = lo
    que queda, en píxeles de la original), sin el detalle fino ni el borde."""
    W, H = size
    gh, gw = good.shape[:2]
    y, x = (gh - H) // 2, (gw - W) // 2
    good = good[y:y + H, x:x + W]
    h, w = 400, 600
    out = []
    for x in (img, good):
        a, b = x.shape[:2]
        c = x[int(a * .1):int(a * .9), int(b * .1):int(b * .9)]
        out.append(cv2.cvtColor(cv2.GaussianBlur(cv2.resize(c, (w, h), interpolation=cv2.INTER_AREA), (0, 0), 6),
                                cv2.COLOR_RGB2Lab))
    return float(np.linalg.norm(out[0] - out[1], axis=-1).mean())


def run(folder: str) -> dict:
    """Hace los tres arreglos sin ventana y devuelve, por foto, cifras, llamadas e imágenes de antes y después."""
    for n, make in CASES.items():
        S.save(folder, n + ".jpg", make(), 1.2)
    good = SE.render(S.room(), SE.new_settings(), display=True)
    host = A.Host(folder, os.path.join(folder, "cfg"))
    for it in host.items():
        it.settings = SE.new_settings()                          # sin la exposición automática: desde cero
    fns = A.handlers(host)

    def call(aid, **kw):
        return fns["studio." + aid](**kw)
    out = {}
    for n in CASES:
        pid = n + ".jpg"
        it = A.find_photo(host, pid)
        before = figures(call, pid)
        a, sa = host.ctx(it).render(it.settings).copy(), A.out_size(host.ctx(it), it.settings)
        calls = fix(call, pid)
        b, sb = host.ctx(it).render(it.settings).copy(), A.out_size(host.ctx(it), it.settings)
        out[n] = {"before": before, "after": figures(call, pid), "calls": calls, "a": a, "b": b,
                  "far": (far(a, good, sa), far(b, good, sb)), "check": call("photo.check", photo=pid),
                  "steps": list(it.labels)}
    return out


class ThreePhotos(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.r = run(cls.dir)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_dark(self):
        r = self.r["oscura"]
        self.assertLess(r["before"]["tono medio (0-100)"], 30)
        self.assertTrue(GOAL[0] <= r["after"]["tono medio (0-100)"] <= GOAL[1], r["after"])
        self.assertLess(r["after"]["quemado (%)"], 1)

    def test_crooked(self):
        r = self.r["torcida"]
        self.assertGreater(r["before"]["torcida (grados)"], 3)
        self.assertLess(r["after"]["torcida (grados)"], 0.3)

    def test_cast(self):
        r = self.r["dominante"]
        self.assertGreater(r["before"]["dominante (0 = ninguna)"], 10)
        self.assertLess(r["after"]["dominante (0 = ninguna)"], 2)

    def test_closer_to_the_good_one_and_nothing_worse(self):
        for n, r in self.r.items():
            self.assertLess(r["far"][1], 0.5 * r["far"][0], n)
            self.assertFalse([i for i in r["check"]["issues"] if i["severity"] == "error"], (n, r["check"]["issues"]))
            self.assertEqual(len(r["steps"]), len(r["calls"]))       # cada llamada, un paso con su nombre

    def test_only_what_was_wrong(self):
        self.assertEqual([c[0] for c in self.r["torcida"]["calls"]], ["geometry.set"])
        self.assertEqual([c[0] for c in self.r["dominante"]["calls"]], ["color.set"])


if __name__ == "__main__":
    if len(sys.argv) > 1 and os.path.isdir(sys.argv[1]):
        d = tempfile.mkdtemp()
        res = run(d)
        for n, r in res.items():
            for k, x in (("antes", r.pop("a")), ("despues", r.pop("b"))):
                cv2.imencode(".jpg", (x[..., ::-1] * 255).astype(np.uint8))[1].tofile(
                    os.path.join(sys.argv[1], f"{n}_{k}.jpg"))
        print(json.dumps(res, ensure_ascii=False, indent=1))
        shutil.rmtree(d, ignore_errors=True)
    else:
        unittest.main()

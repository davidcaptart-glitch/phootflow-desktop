"""Cuánto más tarda EVENTS en analizar una sesión con «Reconocer caras» encendido (D-348), con caras dibujadas.

Genera fotos sintéticas (ninguna cara real) con 1 a 6 caras que YuNet encuentra y las analiza por tandas, cada una con las
caras apagadas y encendidas y alternando quién va primero, para que lo que haga el equipo mientras tanto pese igual en los dos.
Después mide guardar, abrir y agrupar la sesión entera. Hace falta el modelo ya bajado (`%APPDATA%\\PhootFlow\\modelos`).

    python tools/medir_caras.py --n 2000 --px 3000
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import aislar  # noqa: E402
aislar.activate()

import cv2  # noqa: E402
import numpy as np  # noqa: E402


def face(rng, size: int) -> tuple[np.ndarray, np.ndarray]:
    """Una cara dibujada y su silueta."""
    k = 4 * 64
    im = np.zeros((k, k, 3), np.float32)
    skin = np.array([rng.integers(150, 235), rng.integers(110, 185), rng.integers(90, 160)], np.float32)
    yy, xx = np.mgrid[0:k, 0:k].astype(np.float32) / k
    im[:] = skin * (1.08 - 0.5 * ((xx - 0.42) ** 2 + (yy - 0.4) ** 2))[..., None]
    p = lambda x, y: (int(x * k), int(y * k))  # noqa: E731
    dark = tuple(float(v) for v in skin * 0.35)
    dx, eye = rng.uniform(0.15, 0.19), rng.uniform(0.42, 0.46)
    for s in (-1, 1):
        cv2.ellipse(im, p(0.5 + s * dx, eye), (int(k * 0.075), int(k * 0.036)), 0, 0, 360, (240, 240, 240), -1, cv2.LINE_AA)
        cv2.circle(im, p(0.5 + s * dx, eye), int(k * 0.034), (50, 35, 25), -1, cv2.LINE_AA)
        cv2.ellipse(im, p(0.5 + s * dx, eye - 0.085), (int(k * 0.09), int(k * 0.03)), 0, 190, 350, dark, 6, cv2.LINE_AA)
    cv2.line(im, p(0.49, eye), p(0.46, 0.6), tuple(float(v) for v in skin * 0.8), 4, cv2.LINE_AA)
    cv2.ellipse(im, p(0.5, 0.61), (int(k * 0.05), int(k * 0.02)), 0, 0, 180, dark, 4, cv2.LINE_AA)
    cv2.ellipse(im, p(0.5, 0.73), (int(k * rng.uniform(0.09, 0.13)), int(k * 0.03)), 0, 0, 360, (150, 60, 60), -1, cv2.LINE_AA)
    mask = np.zeros((k, k), np.float32)
    cv2.ellipse(mask, p(0.5, 0.5), (int(k * 0.36), int(k * 0.47)), 0, 0, 360, 1.0, -1, cv2.LINE_AA)
    hair = yy < 0.24 + 0.1 * np.abs(xx - 0.5)
    im[hair] = np.array(dark) * 0.8
    im = cv2.GaussianBlur(im, (0, 0), 1.6)
    return cv2.resize(im, (size, size), interpolation=cv2.INTER_AREA), cv2.resize(mask, (size, size))[..., None]


def photo(i: int, px: int) -> np.ndarray:
    rng = np.random.default_rng(i)
    w, h = px, px * 2 // 3
    small = rng.integers(40, 200, (12, 18, 3)).astype(np.float32)
    a = cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)
    n = int(rng.integers(1, 7))
    for j in range(n):
        s = int(h * rng.uniform(0.16, 0.24))
        x = int((j + 0.5) * w / n - s / 2)
        y = int(rng.uniform(0.1, 0.6) * h)
        x = max(0, min(w - s, x))
        im, m = face(np.random.default_rng(int(rng.integers(0, 30))), s)
        a[y:y + s, x:x + s] = a[y:y + s, x:x + s] * (1 - m) + im * m
    a += rng.normal(0, 4, a.shape).astype(np.float32)
    return np.clip(a, 0, 255).astype(np.uint8)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=2000)
    ap.add_argument("--px", type=int, default=3000)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--block", type=int, default=100)
    o = ap.parse_args()
    import engine as E
    import people as P
    models = os.path.join(os.environ["APPDATA"], "PhootFlow", "modelos")
    if not os.path.exists(os.path.join(models, P.MODEL_FILE)) or not E.setup_faces(models):
        print("Falta el modelo de caras en", models)
        return 1
    E.setup_detector(models)
    folder = tempfile.mkdtemp(prefix="medir-caras-")
    wd = os.path.join(folder, "Editadas", ".phootflow")
    try:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(6) as ex:
            list(ex.map(lambda i: cv2.imwrite(os.path.join(folder, f"F{i:05d}.jpg"), photo(i, o.px)[..., ::-1],
                                              [cv2.IMWRITE_JPEG_QUALITY, 88]), range(o.n)))
        st = E.Settings(workers=o.workers, cache_dir=os.path.join(wd, "previas"))
        E.prepare_detectors(o.workers)
        E.analyze_many(E.list_photos(folder)[:20], st, o.workers, lambda i: None)      # en frío no cuenta
        t = {False: 0.0, True: 0.0}
        kept: list = []
        names = E.list_photos(folder)
        off = E.list_photos(folder)
        for b, a in enumerate(range(0, o.n, o.block)):
            for on in ((False, True) if b % 2 else (True, False)):
                E.enable_faces(on)
                part = (names if on else off)[a:a + o.block]
                t0 = time.perf_counter()
                E.analyze_many(part, st, o.workers, lambda i: None)
                t[on] += time.perf_counter() - t0
                kept += part if on else []
            print(f"{a + o.block}/{o.n}  apagado {t[False]:.0f} s  encendido {t[True]:.0f} s", flush=True)
        faces = sum(len((p.people or {}).get("b", [])) for p in kept)
        print(f"{len(kept)} fotos, {faces} caras, errores {sum(1 for p in kept if p.error)}")
        print(f"Analizar: apagado {t[False]:.1f} s, encendido {t[True]:.1f} s ({(t[True] / t[False] - 1) * 100:+.1f} %)")

        def lap(name, fn):
            t0 = time.perf_counter()
            r = fn()
            print(f"{name}: {time.perf_counter() - t0:.2f} s")
            return r
        lap("Guardar (caras cifradas)", lambda: E.save_session(kept, st, wd))
        P._protect.cache_clear()
        lap("Abrir la sesión", lambda: E.load_session(E.list_photos(folder), st, wd))
        ppl = lap("Agrupar por persona", lambda: P.People().build(kept))
        print(f"{len(ppl.groups())} personas (dibujos: no dice nada del acierto)")
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

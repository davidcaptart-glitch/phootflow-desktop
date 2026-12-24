"""Mide el historial de Graphics (G9): un diseño de 30 páginas con plantillas y vectorizados, 200 pasos.

    python tools/bench_graphics_history.py

Compara el historial de antes (el diseño entero en JSON por paso) con `graphics_history` (páginas compartidas):
milisegundos por paso, memoria de los 200 pasos y tiempo de restaurar.
"""
from __future__ import annotations

import json
import os
import random
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import aislar  # noqa: E402
aislar.activate()      # ni los ajustes, ni los datos, ni la red de quien lo pasa
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))


def build(pages: int = 30, seed: int = 1) -> dict:
    import cv2
    import numpy as np
    import graphics_engine as G
    import graphics_templates  # noqa: F401 — registra las plantillas
    rnd = random.Random(seed)
    img = np.zeros((600, 600, 3), np.uint8)
    for _ in range(40):
        cv2.circle(img, (rnd.randrange(600), rnd.randrange(600)), rnd.randint(10, 120),
                   tuple(rnd.randrange(256) for _ in range(3)), -1)
    vec = G.vectorize(np.dstack([img[..., ::-1], np.full((600, 600), 255, np.uint8)]))
    names = list(G.TEMPLATES)
    d = G.new_design(1080, 1350, name="Medida")
    for i in range(pages):
        if i:
            G.add_page(d)
        G.apply_template(d, names[i % len(names)])
        if i % 3 == 0:
            d["elements"].append(G.vector_el(vec, 100, 100, 400, 400))
    G.sync_page(d)
    return d


def run(steps: int = 200, pages: int = 30) -> dict:
    import graphics_engine as G
    import graphics_history as GH
    d = build(pages)
    rnd = random.Random(2)
    old, new, last = [], [], None
    t_old = t_new = 0.0
    for _ in range(steps):
        G.set_page(d, rnd.randrange(len(d["pages"])))
        if d["elements"]:
            d["elements"][rnd.randrange(len(d["elements"]))]["x"] += 1
        G.sync_page(d)
        t = time.perf_counter()
        old.append(json.dumps({k: v for k, v in d.items() if k not in ("page", "elements", "bg")}, sort_keys=True))
        t_old += time.perf_counter() - t
        t = time.perf_counter()
        last = GH.snap(d, last)
        new.append(last)
        t_new += time.perf_counter() - t
    t = time.perf_counter()
    GH.load(new[0])
    GH.changed_pages(new[1], new[0])
    t_restore = time.perf_counter() - t
    return {"pages": len(d["pages"]), "step_kb": len(old[-1]) / 1024,
            "old_ms": t_old / steps * 1000, "old_mb": sum(map(len, old)) / 1e6,
            "new_ms": t_new / steps * 1000, "new_mb": GH.size(new) / 1e6, "restore_ms": t_restore * 1000}


if __name__ == "__main__":
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    r = run()
    print(f"{r['pages']} páginas, {r['step_kb']:.0f} KB por diseño")
    print(f"antes:  {r['old_ms']:.1f} ms por paso, {r['old_mb']:.1f} MB en 200 pasos")
    print(f"ahora:  {r['new_ms']:.1f} ms por paso, {r['new_mb']:.1f} MB en 200 pasos, restaurar {r['restore_ms']:.1f} ms")

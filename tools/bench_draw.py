"""Prueba de rendimiento del Drawing Engine (fase 1a): trazos simulados como los de una tableta.

    python tools/bench_draw.py            # informe en pantalla
    python tools/bench_draw.py --json f   # y en un JSON

Simula una tableta a 200 muestras/s con un trazo rápido en curva (1 500 px/s) y presión que sube y baja. Por cada
«evento» (una muestra) mide lo que cuesta `Stroke.add`; por cada fotograma (60 Hz = cada 3–4 muestras) lo que
cuesta `flush`. El objetivo de la puerta de la fase 1a (docs/illustration_studio_arquitectura.md §7): que el trabajo
de un fotograma (add de sus muestras + flush) quepa en ~8 ms, la mitad del fotograma, para dejar sitio al pintado
de la pantalla.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from draw.input import Sample  # noqa: E402
from draw.paint import Stroke  # noqa: E402
from draw.raster import TileSurface  # noqa: E402

RATE = 200          # muestras/s de la tableta
FPS = 60
SPEED = 1500.0      # px/s
SECONDS = 2.0
FRAME_BUDGET_MS = 8.0

CASES = [
    ("lápiz 4 px", {"size": 4, "hardness": 0.9, "spacing": 0.1, "flow": 0.6, "min_size": 0.5}),
    ("tinta 12 px", {"size": 12, "hardness": 0.95, "spacing": 0.08, "min_size": 0.05}),
    ("pincel 40 px", {"size": 40, "hardness": 0.7, "spacing": 0.1}),
    ("pincel 120 px", {"size": 120, "hardness": 0.5, "spacing": 0.1}),
    ("aerógrafo 300 px", {"size": 300, "hardness": 0.0, "spacing": 0.05, "flow": 0.06, "min_size": 1.0}),
    ("pincel 500 px", {"size": 500, "hardness": 0.6, "spacing": 0.1, "min_size": 1.0}),
]


def samples(seconds=SECONDS, speed=SPEED, rate=RATE, cx=1500.0, cy=1500.0):
    out = []
    n = int(seconds * rate)
    rad = 700.0
    for i in range(n):
        t = i / rate
        ang = speed * t / rad
        r = rad * (0.6 + 0.4 * math.sin(ang * 0.7))
        p = 0.25 + 0.75 * abs(math.sin(t * 2.3))
        out.append(Sample(cx + r * math.cos(ang), cy + r * math.sin(ang), p, t=t))
    return out


def pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))]


def run_case(brush: dict) -> dict:
    s = TileSurface()
    st = Stroke(s, brush, "#203040")
    pts = samples()
    per_frame = RATE / FPS
    frames, acc, pending = [], 0.0, 0.0
    add_ms = []
    t_all = time.perf_counter()
    for i, smp in enumerate(pts):
        t0 = time.perf_counter()
        st.add([smp])
        dt = (time.perf_counter() - t0) * 1000
        add_ms.append(dt)
        pending += dt
        acc += 1
        if acc >= per_frame or i == len(pts) - 1:
            acc -= per_frame
            t0 = time.perf_counter()
            st.flush()
            frames.append(pending + (time.perf_counter() - t0) * 1000)
            pending = 0.0
    t0 = time.perf_counter()
    edit = st.end()
    end_ms = (time.perf_counter() - t0) * 1000
    total = time.perf_counter() - t_all
    t0 = time.perf_counter()
    edit.undo(s)
    undo_ms = (time.perf_counter() - t0) * 1000
    edit.redo(s)
    return {"dabs": st.dabs, "dabs_per_s": round(st.dabs / max(1e-9, sum(add_ms) / 1000)),
            "realtime_factor": round(SECONDS / total, 2),
            "frame_ms_p50": round(statistics.median(frames), 2), "frame_ms_p95": round(pct(frames, 0.95), 2),
            "frame_ms_max": round(max(frames), 2), "end_ms": round(end_ms, 1), "undo_ms": round(undo_ms, 1),
            "tiles": len(s.tiles), "undo_mb": round(edit.nbytes() / 2 ** 20, 1),
            "ok": pct(frames, 0.95) <= FRAME_BUDGET_MS}


def memory_cases() -> dict:
    from draw.raster import TILE, TILE_BYTES
    out = {}
    for name, w, h in (("A4 300 ppp", 2480, 3508), ("A3 600 ppp", 7016, 9921)):
        n = math.ceil(w / TILE) * math.ceil(h / TILE)
        out[name] = {"px": [w, h], "tiles_full": n, "mb_full_layer": round(n * TILE_BYTES / 2 ** 20, 1)}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    args = ap.parse_args()
    import numpy as np
    res = {"python": sys.version.split()[0], "numpy": np.__version__, "cpu": os.environ.get("PROCESSOR_IDENTIFIER", ""),
           "rate": RATE, "speed_px_s": SPEED, "budget_ms": FRAME_BUDGET_MS, "cases": {}, "memory": memory_cases()}
    run_case(CASES[1][1])  # calentar cachés de puntas e imports
    print(f"Tableta simulada: {RATE} muestras/s, {SPEED:.0f} px/s, {SECONDS:.0f} s; presupuesto {FRAME_BUDGET_MS} ms/fotograma")
    print(f"{'pincel':18} {'toques':>7} {'toques/s':>9} {'x tiempo real':>13} {'fot p50':>8} {'fot p95':>8} "
          f"{'fot máx':>8} {'fin ms':>7} {'deshacer':>9} {'MB desh.':>8}  ok")
    for name, b in CASES:
        r = run_case(b)
        res["cases"][name] = r
        print(f"{name:18} {r['dabs']:7d} {r['dabs_per_s']:9d} {r['realtime_factor']:13.2f} {r['frame_ms_p50']:8.2f} "
              f"{r['frame_ms_p95']:8.2f} {r['frame_ms_max']:8.2f} {r['end_ms']:7.1f} {r['undo_ms']:9.1f} "
              f"{r['undo_mb']:8.1f}  {'sí' if r['ok'] else 'NO'}")
    for k, v in res["memory"].items():
        print(f"Memoria {k}: {v['tiles_full']} teselas, {v['mb_full_layer']} MB por capa llena")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()

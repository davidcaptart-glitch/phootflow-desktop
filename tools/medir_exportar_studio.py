"""Memoria y tiempo al exportar desde Studio (S12), con fotos sintéticas de 16 bits (TIFF) de varios tamaños.

Cada caso va en un proceso aparte y se mide el pico de memoria del proceso (PeakWorkingSetSize de Windows, que
cuenta también lo que reservan OpenCV y onnxruntime, no solo numpy). Las fotos se crean en una carpeta temporal y
se borran al acabar; nunca se usan fotos reales.

    python tools/medir_exportar_studio.py                    # 12 y 26 MP normal, 6 y 12 MP ×2 con IA
    python tools/medir_exportar_studio.py --mp 26 61 --x2 12 --json resultado.json
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

import temporales

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ajustes de una edición normal: tono local, nitidez, ruido, máscara radial y viñeta
SETTINGS = {"exposure": 0.3, "contrast": 15, "highlights": -40, "shadows": 35, "clarity": 20, "texture": 15,
            "dehaze": 10, "vibrance": 15, "sharpen": 40, "nr_luma": 20, "nr_color": 25, "vignette": -15,
            "curve_pts": [[0, 0], [0.25, 0.22], [0.75, 0.8], [1, 1]], "persp_v": -10}


def peak_mb() -> float:
    import ctypes
    from ctypes import wintypes

    class PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
    c = PMC()
    c.cb = ctypes.sizeof(PMC)
    k = ctypes.WinDLL("kernel32")
    k.GetCurrentProcess.restype = wintypes.HANDLE
    ps = ctypes.WinDLL("psapi")
    ps.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
    ps.GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(c), c.cb)
    return max(c.PeakWorkingSetSize, c.PeakPagefileUsage) / 2 ** 20


def make_tiff(path: str, mp: float) -> tuple[int, int]:
    import cv2
    import numpy as np
    w = int(round((mp * 1e6 * 1.5) ** 0.5))
    h = int(round(w / 1.5))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    base = np.stack([xx / w, yy / h, 0.5 + 0.3 * np.sin(xx / 37.0) * np.cos(yy / 53.0)], -1)
    rng = np.random.default_rng(0)
    base += rng.normal(0, 0.02, base.shape).astype(np.float32)
    img = (np.clip(base, 0, 1) * 65535).astype(np.uint16)
    cv2.imwrite(path, img[..., ::-1])
    return w, h


def child(path: str, upscale: float) -> None:
    sys.path.insert(0, ROOT)
    import studio_engine as SE
    base = peak_mb()
    t = time.time()
    out = os.path.join(os.path.dirname(path), "salida.jpg")
    SE.export(path, SE.new_settings(**SETTINGS), out, 92, None, upscale)
    print(json.dumps({"seconds": round(time.time() - t, 1), "peak_mb": round(peak_mb()), "base_mb": round(base)}))


def run(mp: float, upscale: float) -> dict:
    tmp = temporales.carpeta("pf_medir_")
    try:
        p = os.path.join(tmp, "sintetica.tif")
        w, h = make_tiff(p, mp)
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--child", p, str(upscale)],
                           capture_output=True, text=True)
        line = (r.stdout.strip().splitlines() or [""])[-1]
        try:
            res = json.loads(line)
        except ValueError:
            res = {"error": (r.stderr.strip().splitlines() or ["?"])[-1]}
        return dict(res, mp=mp, size=f"{w}×{h}", upscale=upscale)
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mp", type=float, nargs="*", default=[12, 26])
    ap.add_argument("--x2", type=float, nargs="*", default=[6, 12])
    ap.add_argument("--json")
    ap.add_argument("--child", nargs=2)
    a = ap.parse_args()
    if a.child:
        return child(a.child[0], float(a.child[1]))
    rows = [run(mp, 1.0) for mp in a.mp] + [run(mp, 2.0) for mp in a.x2]
    for r in rows:
        print(f"{r['mp']:>5} MP {r['size']:>11}  ×{r['upscale']:g}  " +
              (f"pico {r['peak_mb']:>6} MB  {r['seconds']:>6} s" if "peak_mb" in r else f"ERROR {r['error']}"))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()

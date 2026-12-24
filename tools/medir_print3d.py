"""Tiempo y memoria de IMPRESIÓN 3D con piezas grandes: python tools/medir_print3d.py [caso ...]

Cada caso va en un proceso aparte (pico de memoria de Windows, con lo que ocupa abrir Python y las librerías). Piezas: una rosca de 220 mm con
160 000 triángulos y, para las capas, una de 110 × 110 mm puesta de pie en una pantalla de 11 520 × 5 120 puntos (218 × 123 mm) a 0,05 mm.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

CASES = ("arreglar", "mirar", "postura", "vaciar", "reforzar", "mirar_vaciada", "guardar_3mf", "guardar_stl", "capas", "comparar")
SCREEN = {"kind": "resin", "x_mm": 218.88, "y_mm": 122.88, "z_mm": 260, "px_x": 11520, "px_y": 5120, "layer_mm": 0.05, "mirror": False}


def ring(big: float, thick: float, n: int = 400, k: int = 200):
    import numpy as np
    a, b = np.meshgrid(np.arange(n) * 2 * np.pi / n, np.arange(k) * 2 * np.pi / k, indexing="ij")
    p = np.stack([(big + thick * np.cos(b)) * np.cos(a), (big + thick * np.cos(b)) * np.sin(a), thick * np.sin(b)], axis=-1).reshape(-1, 3)
    i, j = np.meshgrid(np.arange(n), np.arange(k), indexing="ij")
    q = [((i + x) % n * k + (j + y) % k).reshape(-1) for x, y in ((0, 0), (1, 0), (1, 1), (0, 1))]
    return p, np.concatenate([np.stack([q[0], q[1], q[2]], axis=1), np.stack([q[0], q[2], q[3]], axis=1)])


def child(case: str) -> dict:
    import aislar
    aislar.activate(temp=True)
    from print3d import check as C, hollow as H, orient as O, raster as R, save as SV
    from tools.medir_exportar_studio import peak_mb
    p, t = ring(80, 30)
    recipe = {"wall_mm": 2.5, "hole_mm": 4}
    if case == "reforzar":
        recipe["brace"] = {"kind": "diagonal", "cell_mm": 25, "thick_mm": 3}
    out = {}
    with tempfile.TemporaryDirectory() as d:
        if case == "mirar_vaciada":
            r = H.make(p, t, recipe)
            p, t = r["pos"], r["tri"]
        if case in ("capas", "comparar"):
            q, t = ring(37, 17)
            q = q[:, [1, 2, 0]]
            q = q - q.min(axis=0) + (30, 30, 0)
            st, f = R.Stack((q, t), SCREEN), os.path.join(d, "a.zip")
            if case == "comparar":
                R.write(f, st)
        base, s = peak_mb(), time.time()
        if case == "arreglar":
            C.repair(p, t)
        elif case.startswith("mirar"):
            out["avisos"] = [i["key"] for i in C.look(p, t, {"kind": "resin"}, {"min_wall_mm": 2.0})["issues"]]
        elif case == "postura":
            O.propose(p, t, {"kind": "resin"})
        elif case in ("vaciar", "reforzar"):
            r = H.make(p, t, recipe)
            out.update(tris=len(r["tri"]), pared=round(r["wall"], 3), ok=r["ok"], notas=r["notes"])
        elif case.startswith("guardar"):
            out["MB en disco"] = round(SV.save(os.path.join(d, "a." + case[-3:]), [{"name": "x", "pos": p, "tri": t}])["bytes"] / 1e6, 1)
        elif case == "capas":
            r = R.write(f, st)
            out.update(capas=r["layers"], **{"MB en disco": round(r["bytes"] / 1e6, 1)})
        elif case == "comparar":
            r = R.compare(f, (q, t))
            out.update(ok=r["ok"], off=r["off"], capa_peor=r["worst_layer"], falta=r["missing"]["share"], sobra=r["extra"]["share"])
        else:
            raise SystemExit(f"No conozco «{case}»: {', '.join(CASES)}")
        return {"caso": case, "s": round(time.time() - s, 1), "pico_MB": round(peak_mb()), "antes_MB": round(base), **out}


def main() -> None:
    if sys.argv[1:2] == ["--hijo"]:
        print(json.dumps(child(sys.argv[2]), ensure_ascii=False))
        return
    for case in sys.argv[1:] or CASES:
        r = subprocess.run([sys.executable, "-X", "utf8", os.path.abspath(__file__), "--hijo", case], capture_output=True, text=True, encoding="utf-8")
        print(r.stdout.strip().splitlines()[-1] if r.returncode == 0 else f"{case}: ERROR {r.stderr.strip().splitlines()[-1]}", flush=True)


if __name__ == "__main__":
    main()

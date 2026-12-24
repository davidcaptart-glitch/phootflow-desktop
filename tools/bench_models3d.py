"""Medir «Mis modelos 3D» con N modelos sintéticos (GLB, glTF, OBJ, STL, PLY, 3MF): leer, releer y miniaturas.

    python tools/bench_models3d.py [N] [--thumbs]

Con --thumbs pinta las miniaturas en un hilo con su contexto OpenGL (hace falta pantalla: no en `offscreen`).
"""
from __future__ import annotations

import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import temporales  # noqa: E402
import aislar  # noqa: E402
aislar.activate()      # ni los ajustes, ni los datos, ni la red de quien lo pasa

import numpy as np  # noqa: E402


def sphere(n: int = 24):
    th, ph = np.meshgrid(np.linspace(0, np.pi, n), np.linspace(0, 2 * np.pi, 2 * n, endpoint=False), indexing="ij")
    v = np.stack([np.sin(th) * np.cos(ph), np.cos(th), np.sin(th) * np.sin(ph)], -1).reshape(-1, 3) * 50
    t = []
    for i in range(n - 1):
        for j in range(2 * n):
            a, b = i * 2 * n + j, i * 2 * n + (j + 1) % (2 * n)
            c, d = a + 2 * n, b + 2 * n
            t += [(a, c, b), (b, c, d)]
    return v, np.array(t, np.int64)


def make(folder: str, n: int) -> None:
    import tests.test_library_models3d as T
    from render3d import scene as SC
    from render3d import scene_glb as SG
    v, t = sphere()
    sc = SC.new_scene()
    SC.add_object(sc, SC.prim(v, t), "Bola")
    glb = SG.glb_bytes(sc, "Bola")
    for i in range(n):
        k = i % 6
        p = os.path.join(folder, f"sub{i % 10}", f"m{i:04d}")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        if k == 0:
            with open(p + ".glb", "wb") as f:
                f.write(glb)
        elif k == 1:
            T.write_stl_binary(p + ".stl", v, t)
        elif k == 2:
            with open(p + ".obj", "w") as f:
                f.write("".join("v %g %g %g\n" % tuple(x) for x in v) + "".join("f %d %d %d\n" % tuple(x + 1) for x in t))
        elif k == 3:
            T.write_ply(p + ".ply", binary=True)
        elif k == 4:
            T.write_3mf(p + ".3mf")
        else:
            T.write_gltf(os.path.dirname(p), os.path.basename(p))


def main() -> None:
    n = int(next((a for a in sys.argv[1:] if a.isdigit()), 1000))
    thumbs = "--thumbs" in sys.argv
    from PySide6.QtCore import QThread
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from library import catalog as C
    from library import models3d as M
    tmp = temporales.carpeta("pf_medir_")
    try:
        cfg, models = os.path.join(tmp, "cfg"), os.path.join(tmp, "modelos")
        t0 = time.time()
        make(models, n)
        print(f"{n} modelos creados en {time.time() - t0:.1f} s")
        M.add_folder(cfg, models)
        cat = C.Catalog(C.default_path(cfg), adapters=[])
        out, ticks = {}, []
        surface = None
        if thumbs:
            from render3d import gl as RG
            surface = RG.offscreen_surface()

        class W(QThread):
            def run(self):
                th = M.make_thumbnailer(surface) if thumbs else None
                t = time.time()
                out["first"] = M.scan(cat, cfg, thumb=th)
                out["t1"] = time.time() - t
                if th:
                    th.close()
        w = W()
        t = time.time()
        w.start()
        while not w.wait(50):                     # el hilo principal sigue libre: se mide cada cuánto responde
            a = time.time()
            app.processEvents()
            ticks.append(time.time() - a)
        print(f"Primera lectura{' con miniaturas' if thumbs else ''}: {out['t1']:.1f} s "
              f"({out['t1'] / n * 1000:.0f} ms por modelo) {out['first']}")
        print(f"Ventana: el hilo principal respondió {len(ticks)} veces, la peor en {max(ticks or [0]) * 1000:.0f} ms")
        t = time.time()
        r = M.scan(cat, cfg)
        print(f"Al volver a abrir: {time.time() - t:.2f} s {r}")
        t = time.time()
        for v in ("forms", "sculpt"):
            M.models(cat, v)
        print(f"Las dos vistas: {time.time() - t:.2f} s")
        cat.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()

"""Mide la composición de Edits con muchas capas de imagen grandes (D9 de docs/hoja_de_ruta/modulos_pendientes.md).

    python tools/bench_edits.py                 # 30 capas de 26 MP sobre la vista (2048 px) y el borrador (1024 px)
    python tools/bench_edits.py --layers 40 --full   # además, la composición a resolución completa (exportar)

Crea las imágenes sintéticas en una carpeta temporal (no usa fotos reales) y mide:
- primera composición (decodificar todas las capas),
- recomponer igual (todo en caché),
- cambiar la capa de arriba (la caché por prefijo rehace solo esa),
- cambiar la de abajo (se rehace todo, con las imágenes ya decodificadas),
- borrador a 1024 px al arrastrar la de abajo,
y la memoria del proceso (pico de RSS si está psutil).
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import temporales  # noqa: E402

import cv2  # noqa: E402

import edits_engine as EE  # noqa: E402

MP26 = (4160, 6240)


def _rss_mb() -> float | None:
    try:
        import psutil
        return psutil.Process().memory_info().rss / 2**20
    except Exception:
        return None


def make_sources(folder: str, n: int, shape=MP26) -> list[str]:
    """`n` JPG sintéticos de `shape` (alto, ancho): degradado + círculos, distintos entre sí."""
    h, w = shape
    yy, xx = np.mgrid[0:h:8, 0:w:8]
    out = []
    rng = np.random.default_rng(7)
    for i in range(n):
        small = np.dstack([(xx / w * 255), (yy / h * 255), np.full_like(xx, (i * 37) % 255)]).astype(np.uint8)
        for _ in range(6):
            cx, cy, r = rng.integers(0, small.shape[1]), rng.integers(0, small.shape[0]), rng.integers(20, 120)
            cv2.circle(small, (int(cx), int(cy)), int(r), tuple(int(c) for c in rng.integers(0, 255, 3)), -1)
        img = cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)
        p = os.path.join(folder, f"capa_{i:02d}.jpg")
        cv2.imwrite(p, img, [cv2.IMWRITE_JPEG_QUALITY, 88])
        out.append(p)
    return out


def make_doc(paths: list[str]) -> dict:
    doc = EE.new_doc()
    rng = np.random.default_rng(3)
    for i, p in enumerate(paths):
        lay = EE.new_layer("image") if hasattr(EE, "new_layer") else {"kind": "image"}
        lay.update(id=f"img{i}", kind="image", path=p, width=float(rng.uniform(15, 45)),
                   x=float(rng.uniform(0.1, 0.9)), y=float(rng.uniform(0.1, 0.9)), opacity=100, visible=True)
        doc["layers"].append(lay)
    EE.normalize(doc)
    return doc


def _t(fn) -> float:
    t = time.perf_counter()
    fn()
    return time.perf_counter() - t


def run(n: int = 30, full: bool = False, shape=MP26, keep: str | None = None) -> dict:
    folder = keep or temporales.carpeta("pf_bench_edits_")
    try:
        t0 = time.perf_counter()
        paths = sorted(os.path.join(folder, f) for f in os.listdir(folder) if f.endswith(".jpg"))[:n] \
            if keep and os.listdir(folder) else []
        if len(paths) < n:
            paths = make_sources(folder, n, shape)
        gen = time.perf_counter() - t0
        doc = make_doc(paths)
        box = [0.0, 0.0, 1.0, 1.0]
        res = {"layers": n, "source": f"{shape[1]}×{shape[0]}", "generate_s": round(gen, 1)}
        sizes = [("view", 2048), ("draft", 1024)] + ([("full", max(shape))] if full else [])
        for name, px in sizes:
            f = px / max(shape)
            base = np.full((int(shape[0] * f), int(shape[1] * f), 3), 0.5, np.float32)
            EE._CUT_CACHE.clear()
            comp = EE.Compositor()
            r = {"first": _t(lambda: comp.render(base, doc, box, "bench")),
                 "again": _t(lambda: comp.render(base, doc, box, "bench"))}
            doc["layers"][-1]["x"] = float(doc["layers"][-1]["x"]) + 0.01
            r["top_changed"] = _t(lambda: comp.render(base, doc, box, "bench"))
            doc["layers"][0]["x"] = float(doc["layers"][0]["x"]) + 0.01
            r["bottom_changed"] = _t(lambda: comp.render(base, doc, box, "bench"))
            r["fresh_compositor"] = _t(lambda: EE.Compositor().render(base, doc, box, "bench"))
            rss = _rss_mb()
            if rss is not None:
                r["rss_mb"] = round(rss)
            res[name] = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()}
        return res
    finally:
        if not keep:
            shutil.rmtree(folder, ignore_errors=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--layers", type=int, default=30)
    ap.add_argument("--full", action="store_true", help="también a resolución completa (como al exportar)")
    ap.add_argument("--keep", help="carpeta donde dejar (y reutilizar) las imágenes sintéticas")
    a = ap.parse_args()
    r = run(a.layers, a.full, keep=a.keep)
    print(f"{r['layers']} capas de imagen de {r['source']} (generadas en {r['generate_s']} s)")
    for name in ("view", "draft", "full"):
        if name in r:
            print(f"  {name:6s} " + "  ".join(f"{k} {v}" for k, v in r[name].items()))


if __name__ == "__main__":
    main()

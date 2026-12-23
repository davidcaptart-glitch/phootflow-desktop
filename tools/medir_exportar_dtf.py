"""Mide exportar una plancha de DTF a tamaño real: tiempo por fase, pico de memoria del proceso y tamaño del archivo.

    python tools/medir_exportar_dtf.py                       film de 58 × 300 cm a 300 ppp con textura de foto
    python tools/medir_exportar_dtf.py --ancho 580 --largo 1000 --ppp 300 --liso

Diseños sintéticos (ninguna foto real), en una carpeta temporal que se borra al acabar.
"""
import argparse
import multiprocessing
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def art(path: str, w: int, h: int, seed: int, flat: bool) -> None:
    import cv2
    import numpy as np
    rng = np.random.default_rng(seed)
    a = np.zeros((h, w, 4), np.uint8)
    if flat:
        a[..., :3] = rng.integers(0, 256, 3)
    else:
        a[..., :3] = cv2.resize(rng.integers(0, 256, (h // 40 + 2, w // 40 + 2, 3), np.uint8), (w, h),
                                interpolation=cv2.INTER_CUBIC)
        n = rng.integers(-6, 7, (h, w, 1), np.int16)
        a[..., :3] = np.clip(a[..., :3] + n, 0, 255)
    cv2.ellipse(a, (w // 2, h // 2), (w // 2 - 4, h // 2 - 4), 0, 0, 360, (0, 0, 0, 0), 0)
    m = np.zeros((h, w), np.uint8)
    cv2.ellipse(m, (w // 2, h // 2), (w // 2 - 4, h // 2 - 4), 0, 0, 360, 255, -1, cv2.LINE_AA)
    a[..., 3] = m
    cv2.imwrite(path, cv2.cvtColor(a, cv2.COLOR_RGBA2BGRA), [cv2.IMWRITE_PNG_COMPRESSION, 1])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ancho", type=float, default=580)
    ap.add_argument("--largo", type=float, default=3000)
    ap.add_argument("--ppp", type=float, default=300)
    ap.add_argument("--liso", action="store_true", help="colores planos en lugar de textura de foto")
    o = ap.parse_args()
    from tools.medir_exportar_studio import peak_mb
    import production as PR
    from dtf import export as DE
    from dtf import model as DM
    from dtf import sheet as DSH
    with tempfile.TemporaryDirectory(prefix="medir_dtf_") as d:
        prof = PR.normalize_profile({"id": "m", "name": "Medida", "dtf": {"dpi": o.ppp, "roll_width_mm": o.ancho,
                                                                         "max_length_mm": o.largo}})
        doc = DM.new_job("Medida")
        k = o.ppp / 25.4
        for n, (w, h) in enumerate(((280, 380), (180, 250), (90, 90))):       # espalda, pecho y escudo
            p = os.path.join(d, f"{n}.png")
            job = multiprocessing.Process(target=art, args=(p, int(w * k), int(h * k), n, o.liso))  # aparte: no cuenta
            job.start()
            job.join()
            DM.add_design(doc, p, qty=400)["size_mm"] = [w, h]
        s = DM.add_sheet(doc, profile=prof, width_mm=o.ancho, length_mm=o.largo)
        for x, dd in zip((8, 8, 60), doc["designs"]):
            dd["qty"] = max(1, int(x * o.largo / 3000))
        DSH.auto_layout(doc, s)
        pl = DE.plan(doc, s, prof)
        base = peak_mb()
        t0, last, marks = time.time(), [""], []

        def say(f, text):
            if text and text != last[0]:
                last[0] = text
                marks.append((round(time.time() - t0, 1), text))
        rec = DE.export_plate(doc, s["id"], prof, os.path.join(d, "salida"), {"svg": False}, progress=say)
        print(f"{pl['width_mm']:g} × {pl['length_mm']:g} mm a {pl['dpi']:g} ppp = {pl['w']} × {pl['h']} px "
              f"({pl['raw'] / 1e6:.0f} MB sin comprimir), {pl['copies']} copias")
        for t, x in marks:
            print(f"  {t:6.1f} s  {x}")
        print(f"Total {time.time() - t0:.1f} s · pico {peak_mb():.0f} MB (antes de exportar {base:.0f} MB) · " +
              " · ".join(f"{f['name'].split('_')[-1]} {f['bytes'] / 1e6:.0f} MB" for f in rec["files"]))
        print("Comprobado leyendo el archivo:", rec["checked"])


if __name__ == "__main__":
    main()

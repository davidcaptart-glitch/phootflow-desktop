"""Mide PORTRAIT STUDIO con una sesión sintética grande (2.000 fotos por defecto): abrir, filtrar, elegir, comparar y
pasar por las páginas. Nada real: JPG pequeños en una carpeta temporal que se borra al acabar.

    python tools/medir_portrait.py [--fotos 2000]
"""
import argparse
import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import temporales  # noqa: E402
import aislar  # noqa: E402
aislar.activate()      # ni los ajustes, ni los datos, ni la red de quien lo pasa
import tests._qt_env  # noqa: E402,F401
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import portrait.selection as SEL  # noqa: E402
import portrait.view as PV  # noqa: E402
import ratings as RT  # noqa: E402


def session(folder: str, n: int) -> None:
    """n fotos (el mismo JPG de 600 × 900, copiado) con su análisis, su miniatura y una de cada cinco valorada."""
    os.makedirs(folder)
    rng = np.random.default_rng(1)
    work = SEL.work_dir({"folder": folder, "out": ""})
    os.makedirs(work)
    base = os.path.join(folder, "DSC00000.jpg")
    Image.fromarray(rng.integers(0, 255, (900, 600, 3), np.uint8)).resize((600, 900)).save(base, quality=80)
    small = os.path.join(work, "DSC00000.jpg.thumb.jpg")
    Image.open(base).resize((213, 320)).save(small, quality=80)
    data, h = {}, 0
    for i in range(n):
        name = f"DSC{i:05d}.jpg"
        if i:
            shutil.copyfile(base, os.path.join(folder, name))
            shutil.copyfile(small, os.path.join(work, name + ".thumb.jpg"))
        if i % 4 == 0:
            h = int(rng.integers(1, 2 ** 62))
        data[name] = {"sig": "x", "data": dict(sharp=float(rng.uniform(5, 95)), face_sharp=float(rng.uniform(5, 95)),
                                               faces=1, eyes_open=float(rng.uniform(.1, 1)), dhash=h ^ (1 << (i % 4)))}
        if i % 5 == 0:
            RT.write(os.path.join(folder, name), rating=4, flag=1)
    with open(os.path.join(work, "analisis.json"), "w", encoding="utf-8") as f:
        json.dump(data, f)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fotos", type=int, default=2000)
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    app = QApplication.instance() or QApplication([])
    d = temporales.carpeta("pf_medir_")
    out = []

    def step(name, fn):
        t = time.perf_counter()
        fn()
        app.processEvents()
        out.append((name, (time.perf_counter() - t) * 1000))
        print(f"  {name:<44}{out[-1][1]:>8.0f} ms", flush=True)
    try:
        folder = os.path.join(d, "sesion")
        t = time.perf_counter()
        session(folder, a.fotos)
        print(f"{a.fotos} fotos preparadas en {time.perf_counter() - t:.0f} s")
        v = PV.PortraitView(os.path.join(d, "cfg"), None, QSettings(os.path.join(d, "p.ini"), QSettings.IniFormat))
        v.ask = False
        v.resize(1500, 950)
        v.show()
        v.create_project("Medida", "corporate")
        step("Enlazar la carpeta", lambda: v.link_folder(folder))
        step("Abrir Selección", lambda: v.show_section("selection"))
        step("Volver a abrir Selección", lambda: (v.show_section("dashboard"), v.show_section("selection")))
        for i in range(v.s_filter.count()):
            step(f"Filtro «{v.s_filter.itemText(i)}»", lambda i=i: (v.s_filter.setCurrentIndex(i), v._sel_fill()))
        v.s_filter.setCurrentIndex(0)
        v._sel_fill()
        step("Bajar al final de la rejilla", v.s_grid.scrollToBottom)
        step("Marcar una foto con 5 estrellas", lambda: v.apply_marks(None, rating=5))

        def pick4():
            v.s_grid.clearSelection()
            for i in range(4):
                v.s_grid.item(i).setSelected(True)
        step("Elegir cuatro", pick4)
        step("Preparar la comparación de cuatro", lambda: PV.CompareDialog(v, v._sel_rows()).close())
        for key, name in (("retouch", "Retoque"), ("light", "Luz, color y fondo"), ("assistant", "Asistente"),
                          ("delivery", "Entrega"), ("privacy", "Privacidad"), ("dashboard", "Panel")):
            step(f"Abrir {name}", lambda key=key: v.show_section(key))
        v.close()
    finally:
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    main()

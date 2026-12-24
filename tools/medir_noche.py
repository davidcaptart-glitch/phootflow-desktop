"""Mide NIGHTLIFE con muchas fotos sintéticas: `python tools/medir_noche.py [2000] [carpeta de capturas]`.

Crea una noche ya «analizada por Events» en una carpeta temporal, abre la ventana de verdad y dice cuánto tarda cada página. Con
una carpeta, guarda además una captura de cada una. Drive, siempre simulado."""
import datetime as dt
import json
import os
import shutil
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import temporales  # noqa: E402
import aislar  # noqa: E402
aislar.activate()      # ni los ajustes, ni los datos, ni la red de quien lo pasa

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


def scene(rng, kind):
    a = np.zeros((240, 360, 3), np.uint8)
    a[:] = rng.integers(8, 40, 3)
    for _ in range(9):
        cv2.circle(a, tuple(int(x) for x in rng.integers((0, 0), (360, 240))), int(rng.integers(5, 26)),
                   tuple(int(x) for x in rng.integers(60, 255, 3)), -1)
    if kind == "drag":
        a = cv2.filter2D(a, -1, np.full((1, 45), 1 / 45, np.float32))
    elif kind == "soft":
        a = cv2.GaussianBlur(a, (0, 0), 14)
    elif kind == "white":
        a[:] = 250
    elif kind == "black":
        a[:] = 5
    return a


def main(n=2000, shots=""):
    import nightlife.model as NM
    import nightlife.view as V
    app = QApplication.instance() or QApplication([])
    import theme
    app.setStyleSheet(theme.QSS)
    d = temporales.carpeta("pf_medir_noche_")
    try:
        folder = os.path.join(d, "sesion")
        work = os.path.join(folder, "Editadas", ".phootflow")
        os.makedirs(work)
        rng, rows, rev = np.random.default_rng(1), {}, {}
        kinds = ("ok",) * 12 + ("drag", "soft", "flash", "white", "dark", "black", "eyes", "group")
        jpg = {k: [cv2.imencode(".jpg", scene(rng, k))[1].tobytes() for _ in range(6)] for k in set(kinds)}
        t0 = dt.datetime(2026, 11, 14, 23, 30)
        for i in range(n):
            k, name = kinds[i % len(kinds)], f"DSC{i:05d}.jpg"
            data = jpg[k][int(rng.integers(6))]
            for p in (os.path.join(folder, name), os.path.join(work, name + ".thumb.jpg")):
                with open(p, "wb") as f:
                    f.write(data)
            face = k in ("drag", "flash", "eyes", "group")
            row = {"when": (t0 + dt.timedelta(seconds=i * 18000 / n)).isoformat(), "sharp": 0.002 if k in ("drag", "soft") else 0.05,
                   "face_sharp": 0.05 if face and k != "drag" else 0.0, "clipped": {"flash": 0.4, "white": 0.95}.get(k, 0.01),
                   "ev_raw": 8.5 if k in ("dark", "black") else 1.0, "eyes_open": 0.1 if k == "eyes" else 1.0,
                   "dhash": int(rng.integers(1, 2 ** 62)), "faces": int(face), "objects": [],
                   "face_boxes": [[.1, .1, .3, .5, 0], [.5, .1, .7, .5, 0]] if k == "group" else [],
                   "meta": {"make": "Sony", "model": "A7", "exposure": ["1/8" if k == "drag" else "1/160"]}}
            rows[name] = {"data": row}
            if i % 14 == 0:
                rev[name] = {"fav": True}
        for f, x in (("analisis.json", rows), ("revision.json", rev)):
            with open(os.path.join(work, f), "w", encoding="utf-8") as fh:
                json.dump(x, fh)
        V.QSettings = lambda *a: QSettings(os.path.join(d, "n.ini"), QSettings.IniFormat)
        w = V.NightlifeView(os.path.join(d, "cfg"))
        h = w.hub
        from tests.test_portrait_delivery import LinkDrive
        h.sync, h.drive_factory, h.trash = True, LinkDrive, lambda ps: [os.remove(p) for p in ps]
        w._info, w._ask = (lambda t: print("   aviso:", t.replace("\n", " ")[:150])), lambda t: True
        doc = NM.new_event("Neón", "club", "2026-11-14")
        doc["venue"]["name"], doc["promoter"], doc["photographers"] = "Sala Prisma", "Lunar Events", ["Fotógrafa de prueba"]
        for a in (("Vera Lux", "00:00", "01:30"), ("Nico Sanz", "01:30", "03:00"), ("Kaori", "03:00", "04:30")):
            NM.add_artist(doc, a[0], "dj", a[1], a[2])
        NM.link_session(doc, folder)
        w.resize(1240, 900)
        w._set_doc(doc)
        w.show()

        def step(label, fn, shot=""):
            t = time.perf_counter()
            fn()
            app.processEvents()
            print(f"{label:46s} {time.perf_counter() - t:6.2f} s")
            if shots and shot:
                for _ in range(30):
                    app.processEvents()
                    time.sleep(0.02)
                os.makedirs(shots, exist_ok=True)
                w.grab().save(os.path.join(shots, shot + ".png"))
        step(f"Descarte, primera vez ({n} fotos)", lambda: w.show_section("cull"), "1_descarte")
        step("Descarte, otra vez", h.reload)
        step("Cambiar el tipo de noche", lambda: w.cull.set("kind", "concert", "x"))
        step("Una a una", lambda: w.cull.open_why("motion"), "2_por_que")
        step("Decidir una", lambda: w.cull.decide(True))
        w.cull.back()
        step("Galería", lambda: w.show_section("gallery"))
        step("Cambiar de persona", lambda: w.share.pick(doc["artists"][0]["id"]), "3_galeria")
        step("Entrega", lambda: w.show_section("delivery"), "4_entrega")
        w.share.pick("promoter")
        step("Privacidad", lambda: w.show_section("privacy"), "5_privacidad")
        ks = [p["key"] for p in h.photos[:4]]
        step("Pulsar cuatro fotos", lambda: [w.priv.toggle(k) for k in ks], "5b_elegidas")
        step("Retirarlas", w.priv.apply, "6_retirada")
        w.shutdown()
    finally:
        shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 2000, sys.argv[2] if len(sys.argv) > 2 else "")

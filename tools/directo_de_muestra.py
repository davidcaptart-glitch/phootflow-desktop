"""Un evento en directo de mentira para las capturas y para pulsar los botones: una cámara simulada que va dejando fotos dibujadas en una carpeta.
Nada sale a la red: la wifi de los invitados, en este equipo; Drive, nunca."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

KW = dict(settle=0.1, poll=0.05, workers=1, long_side=1200)


def wait(ok, secs: float = 90) -> bool:
    from PySide6.QtCore import QCoreApplication
    end = time.time() + secs
    while time.time() < end:
        QCoreApplication.processEvents()
        if ok():
            return True
        time.sleep(.01)
    return False


def camera(folder: str, **kw):
    """La cámara simulada de las pruebas, con las escenas de boda dibujadas."""
    import numpy as np
    import tests.live_camera as C
    import tools.escenas_dibujadas as ED

    def scene(seed, w, h, blur=0.0, dark=1.0):
        a = np.asarray(ED.scene("wedding", seed, 3).resize((w, h)), np.float32) / 255
        return np.clip(a * dark, 0, 1)
    C.scene = scene
    return C.Camera(folder, size=(900, 600), start=2101, **kw)


def ready(v) -> bool:
    import live.session as L
    s = v.s
    return s is not None and s.idle() and all(r["version"] for r in s.listing() if r["state"] == L.DONE)


def start(v, root: str, photos: int = 9, name: str = "Boda de Irene y Pablo"):
    """Un evento abierto con sus fotos llegadas y alguna decidida."""
    folder = os.path.join(root, name, "Llegan")
    os.makedirs(folder)
    v._kw = dict(v._kw, **KW)
    v.wifi_kw = dict(address=lambda: "127.0.0.1", port=0)
    was, v._choose_dir = v._choose_dir, lambda *_a: folder
    v.new_event()
    v.pick_folder()
    v._choose_dir = was
    v.name.setText(name)
    v.start_event()
    cam = camera(folder)
    for i in range(photos):
        cam.take(jpg_file=False, gap=70, dark=.04 if i == photos - 2 else 1.0)
        wait(lambda n=i + 1: len(v.s.photos) == n)
    wait(lambda: ready(v))
    ks = sorted(v.s.photos)
    v.s.decide(ks[0], keep=True, fav=True)
    v.s.decide(ks[1], keep=True)
    v.s.decide(ks[3], keep=False)
    v.now.refresh()
    v._changed()
    return cam

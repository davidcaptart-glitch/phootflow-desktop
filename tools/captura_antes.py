"""Capturas de «Antes y después» en EVENTS, STUDIO y EDITS con el marco nuevo y fotos dibujadas:
python tools/captura_antes.py <carpeta> [1366x768] [events|studio|edits] [touch|pen]"""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PySide6.QtCore import QCoreApplication  # noqa: E402


def pump(s: float = 0.3) -> None:
    t = time.time() + s
    while time.time() < t:
        QCoreApplication.processEvents()
        time.sleep(0.005)


def draw(folder: str) -> None:
    """Una escena dibujada, apagada de color: el revelado se nota."""
    import cv2
    import numpy as np
    os.makedirs(folder, exist_ok=True)
    for i in range(4):
        y = np.linspace(0, 1, 1000)[:, None, None]
        im = np.broadcast_to((1 - y) * np.array([150, 120, 95]) + y * np.array([120, 130, 150]), (1000, 1500, 3)).copy()
        im[640:] = im[640:] * .5 + np.array([30, 55, 60]) * .5
        for k in range(5):
            h = 180 + 60 * ((k * 3 + i) % 5)
            cv2.rectangle(im, (120 + 260 * k, 660 - h), (320 + 260 * k, 660), (70 + 12 * k, 80, 95 + 14 * k), -1)
        cv2.circle(im, (1180 - 90 * i, 230), 70, (120, 170, 205), -1)
        cv2.circle(im, (560 + 60 * i, 560), 62, (120, 150, 190), -1, cv2.LINE_AA)
        cv2.ellipse(im, (560 + 60 * i, 800), (130, 190), 0, 0, 360, (60, 60, 140), -1, cv2.LINE_AA)
        im = cv2.GaussianBlur(np.clip(im + np.random.default_rng(i).normal(0, 3, im.shape), 0, 255).astype(np.uint8), (0, 0), 1.2)
        cv2.imwrite(os.path.join(folder, f"dibujo_{i + 1}.jpg"), im, [cv2.IMWRITE_JPEG_QUALITY, 92])


def main(dest: str, size=(1440, 900), envs=("events", "studio", "edits"), mode: str = "mouse") -> None:
    import app as A
    import entitlements as EN
    import settings_link as SL
    SL.notices = lambda *a, **k: []
    os.makedirs(dest, exist_ok=True)
    tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    A.CFG_DIR = os.path.join(tmp.name, "cfg")
    A.Main.load_models = lambda self: None
    A.Main.check_update = lambda self, manual: None
    A.make_app()
    A.Shell.remember_start = False
    sh = A.Shell()
    sh._ent = EN.Entitlements(None)
    sh.apply_rights()
    sh.resize(*size)
    sh.show()
    folder = os.path.join(tmp.name, "Paseo")
    draw(folder)
    sh.frame_c.set_on(True)
    sh.menus.input.set_mode(mode, emit=True)
    for env in envs:
        sh.switch(env, quiet=True)
        v = sh.events if env == "events" else sh.view(env)
        pump(.3)
        if env == "events":
            import tests.pick_session as S
            S.open_in(v, os.path.join(tmp.name, "Torneo"), 24)
            v.grid.setCurrentRow(1)
        else:
            v.open_folder(folder)
            t = time.time() + 15
            while v.canvas.pm is None and time.time() < t:
                pump(.1)
                if env == "edits" and v.cur is None:
                    v.film.setCurrentRow(0)
            if env == "studio":
                v.cur.settings.update(temp=30, contrast=35, saturation=45, exposure=.4)
                v.request(draft=False)
            else:
                v.add_adjust("look")
        pump(1)
        c = v.preview if env == "events" else v.canvas
        for form in ("off", "full", "v", "h"):
            v.set_compare(form)
            v.mc.sync()
            pump(.8)
            t = time.time() + 15
            while form != "off" and c.before is None and time.time() < t:
                pump(.1)
            assert c.cmp.mode == form
            sh.grab().save(os.path.join(dest, f"{env}_{form}_{size[0]}x{size[1]}{'' if mode == 'mouse' else '_' + mode}.png"))
        v.set_compare("off")
        if hasattr(v, "dirty"):
            v.dirty = False
    sh.close()
    pump()


if __name__ == "__main__":
    a = sys.argv[2:]
    main(sys.argv[1], next((tuple(int(n) for n in x.split("x")) for x in a if x[0].isdigit()), (1440, 900)),
         [x for x in a if x in ("events", "studio", "edits")] or ("events", "studio", "edits"), next((x for x in a if x in ("touch", "pen")), "mouse"))

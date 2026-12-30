"""Lo mismo que `tools/noche_dia.py` para FORMS y RENDER: cada pantalla de sus capturas, abierta ya de día y cambiada con todo abierto (D-536).

    python tools/noche_dia_3d.py forms|render [1920x1080] [de_dia] [solo=<situación>] [carpeta=<ruta>]

Las pantallas y las piezas inventadas son las de `tools/capturas_forms.py` y `tools/capturas_render.py`. La ventana va fuera de la vista."""
import json
import os
import re
import runpy
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from tools.noche_dia import LIMIT, MOVES, SHARE, compare  # noqa: E402


def shoot(module: str, size: str, dest: str, start: str, live: bool, more: list) -> None:
    """Una vuelta, en su proceso. Con `live`, cada captura se hace después de cambiar de aspecto."""
    import itertools
    import random
    import time
    import uuid
    os.makedirs(dest, exist_ok=True)
    sys.argv = [os.path.join(ROOT, "tools", f"capturas_{module}.py"), dest, size, start, *more]
    from tools import capturas_sculpt as CS                          # aísla los datos y pone el tema
    import numpy as np
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication, QWidget
    import history_ui
    import theme as T
    import theme_live as TL
    history_ui._clock = lambda _t: "12:00"
    CS.SMALL = False                                                 # todas, también a 1366
    n = itertools.count(1)
    uuid.uuid4 = lambda: uuid.UUID(int=(next(n) * 0x9E3779B97F4A7C15F39CC0605CEDC835) % 2 ** 128, version=4)
    random.seed(1)
    save, other = CS.Shots.save, "dia" if start == "noche" else "noche"

    def widgets(sh) -> list:
        return [[type(w).__module__.split(".")[-1] + "." + type(w).__name__, w.objectName(), *w.mapTo(sh, QPoint(0, 0)).toTuple(), w.width(), w.height()]
                for w in sh.findChildren(QWidget) if w.isVisible() and w.window() is sh]

    def pixels(sh) -> np.ndarray:
        im = sh.grab().toImage()
        im = im.convertToFormat(im.Format.Format_RGB32)
        return np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.width(), 4)[..., :3].astype(int)

    def quiet() -> None:
        """Los avisos se van solos a los 6 s: que estén o no depende de lo que se tarde, no del aspecto."""
        for w in QApplication.allWidgets():
            if w.objectName() in ("fmSay", "rdSay"):
                w.hide()

    def shot(self, name, what, main=False, over=()):
        st, name = self.st, name.replace("/", "-")
        st.wait(350)
        quiet()
        if not live:
            save(self, name, what, main, over)
            return
        before, t = pixels(st.sh), time.time()
        TL.switch(other)
        t, CS.THEME = time.time() - t, other
        st.wait(9000 if name == "Abrir" else 350)                    # sus dibujos se rehacen de uno en uno
        quiet()
        save(self, name, what, main, over)
        CS.THEME = start
        ws = widgets(st.sh)
        for w, at in over:                                           # lo de la ventana de encima, con su sitio
            for x in [w, *w.findChildren(QWidget)]:
                if x is w or x.isVisibleTo(w):
                    q = x.mapTo(w, QPoint(0, 0)) if x is not w else QPoint(0, 0)
                    ws.append(["encima." + type(x).__name__, x.objectName(), at.x() + q.x(), at.y() + q.y(), x.width(), x.height()])
        with open(os.path.join(dest, f"{self.n:02d}_{name}.json"), "w", encoding="utf-8") as f:
            json.dump(ws, f)
        TL.switch(start)
        st.wait(350)
        far = np.abs(pixels(st.sh) - before).max(2) > LIMIT
        for c, _n, x, y, w, h in ws:
            if c in MOVES:
                far[max(0, y):max(0, y + h), max(0, x):max(0, x + w)] = False
        back = f"   NO VUELVE IGUAL: {far.mean() * 100:.2f} %" if far.mean() > SHARE else ""
        print(f"   cambio en {t:.2f} s{back}", flush=True)
        assert T.THEME["id"] == start
    CS.Shots.save = shot
    runpy.run_path(sys.argv[0], run_name="__main__")


def main() -> int:
    a = sys.argv[1:]
    if a and a[0] == "--vuelta":
        shoot(a[1], a[2], a[3], a[4], a[5] == "1", a[6:])
        return 0
    module = next((x for x in a if x in ("forms", "render")), "")
    if not module:
        print(__doc__)
        return 2
    size = next((x for x in a if re.fullmatch(r"\d+x\d+", x)), "1920x1080")
    start = "dia" if "de_dia" in a else "noche"
    end = "noche" if start == "dia" else "dia"
    base = next((x.split("=", 1)[1] for x in a if x.startswith("carpeta=")), os.path.join(ROOT + " Capturas", "noche_dia", module))
    fresh, live = os.path.join(base, "abierta_" + end), os.path.join(base, "cambiada_a_" + end)
    more = [x for x in a if x.startswith("solo=")]
    for dest, first, on in ((fresh, end, "0"), (live, start, "1")):
        subprocess.run([sys.executable, "-X", "utf8", os.path.abspath(__file__), "--vuelta", module, size, dest, first, on, *more], cwd=ROOT)
    return 1 if compare(fresh, live) else 0


if __name__ == "__main__":
    sys.exit(main())

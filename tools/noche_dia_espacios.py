"""Lo mismo que `tools/noche_dia.py` para los espacios: cada página y lo que abre cada botón, abierto ya de día y cambiado con todo abierto (D-536).

    python tools/noche_dia_espacios.py <espacio> [1920x1080] [de_dia] [gl] [página,página…] [carpeta=<ruta>]

El trabajo de ejemplo y los botones son los de `tools/capturas_espacios.py` y `tools/capturas_photography.py`. Lo que solo sale en una de las dos vueltas se dice
al final: no se ha comparado."""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from tools.noche_dia import LIMIT, MOVES, SHARE, compare  # noqa: E402

SMALL = 18                                                    # diferencia media en 9 px: el suavizado de las letras no llega
PHOTO = ("portrait", "celebration", "sports", "nightlife", "real-estate", "product", "food", "live")


def shoot(space: str, dest: str, start: str, live: bool, more: list) -> None:
    """Una vuelta, en su proceso. Con `live`, cada captura se hace después de cambiar de aspecto."""
    import faulthandler
    import itertools
    import random
    import time
    import uuid
    late = faulthandler.dump_traceback_later
    faulthandler.dump_traceback_later = lambda *_a, **k: late(2700, exit=True)
    sys.argv = [sys.argv[0], dest, space, start, *more]
    import tools.capturas_espacios as CP
    if space in PHOTO:
        import tools.capturas_photography  # noqa: F401  (añade sus ejemplos)
    import numpy as np
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QApplication, QWidget
    import history_ui
    import theme as T
    import theme_live as TL
    save, init, other, times, gone = CP.Shots.save, CP.Shots.__init__, "dia" if start == "noche" else "noche", {}, []

    def begin(self, *a):
        init(self, *a)
        self.end = time.time() + 2600

    def widgets(sh) -> list:
        return [[type(w).__module__.split(".")[-1] + "." + type(w).__name__, w.objectName(), *w.mapTo(sh, QPoint(0, 0)).toTuple(), w.width(), w.height()]
                for w in sh.findChildren(QWidget) if w.isVisible() and w.window() is sh]

    def pixels(sh) -> np.ndarray:
        im = sh.grab().toImage()
        return CP._array(im.convertToFormat(im.Format.Format_RGB32)).astype(int)

    def home(sh) -> None:
        """Si la ventana se ha ido a otro sitio, se dice quién la llevó y se vuelve: comparar otra pantalla no vale."""
        if sh.env != "ws:" + space:
            print(f"   SE HA IDO A {sh.env}:\n{gone[-1] if gone else ''}", flush=True)
            sh.switch("ws:" + space)
            CP.pump(1)

    def watch(sh) -> None:
        import traceback
        sh._rights_timer.stop()                                  # a los 10 minutos relee la licencia, y la inventada de las capturas no trae el espacio: se iba a otro
        go = sh.switch

        def switch(env, *a, **k):
            if env != sh.env:
                gone.append(env + "\n" + "".join(traceback.format_stack(limit=9)[:-1]))
            return go(env, *a, **k)
        sh.switch = switch
        sh._nd_watch = True

    def shot(self, name, what, over=None):
        CP.pump(.35)
        if not hasattr(self.sh, "_nd_watch"):
            watch(self.sh)
        home(self.sh)
        before = pixels(self.sh) if live else None
        if live:
            t = time.time()
            TL.switch(other)
            t, CP.THEME = time.time() - t, other
            CP.pump(.35)
        save(self, name, what, over)
        file = self.rows[-1][0]
        slug = re.sub(r"^\d+_|_(noche|dia)(_1366)?\.png$", "", file)
        times[slug] = k = times.get(slug, 0) + 1
        new = f"{k:02d}_" + file.split("_", 1)[1]                 # por su nombre, no por el turno: si una vuelta abre algo de más, lo demás se compara igual
        os.replace(os.path.join(dest, file), os.path.join(dest, new))
        self.rows[-1][0] = new
        if not live:
            return
        ws = widgets(self.sh)
        if over is not None:                                     # lo de la ventana de encima, con su sitio
            w, at = over
            ws += [["encima." + type(x).__name__, x.objectName(), at.x() + q.x(), at.y() + q.y(), x.width(), x.height()]
                   for x in [w, *w.findChildren(QWidget)] if x.isVisibleTo(w) or x is w for q in [x.mapTo(w, QPoint(0, 0)) if x is not w else QPoint(0, 0)]]
        with open(os.path.join(dest, f"{k:02d}_{slug}.json"), "w", encoding="utf-8") as f:
            json.dump(ws, f)
        TL.switch(start)
        CP.THEME = start
        CP.pump(.35)
        home(self.sh)
        far = np.abs(pixels(self.sh) - before).max(2) > LIMIT
        for c, _n, x, y, w, h in ws:
            if c in MOVES:
                far[max(0, y):max(0, y + h), max(0, x):max(0, x + w)] = False
        print(f"   cambio en {t:.2f} s, {len(QApplication.allWidgets())} widgets")
        if far.mean() > SHARE:
            ys, xs = np.nonzero(far)
            print(f"   NO VUELVE IGUAL {name}: {far.mean() * 100:.2f} % en x {xs.min()}–{xs.max()}, y {ys.min()}–{ys.max()}", flush=True)
        assert T.THEME["id"] == start
    CP.Shots.save, CP.Shots.__init__ = shot, begin
    n = itertools.count(1)
    uuid.uuid4 = lambda: uuid.UUID(int=(next(n) * 0x9E3779B97F4A7C15F39CC0605CEDC835) % 2 ** 128, version=4)      # lo inventado sale igual en las dos vueltas
    random.seed(1)
    history_ui._clock = lambda _t: "12:00"
    CP.main()


def small(fresh: str, live: str) -> int:
    """Lo que `compare` da por bueno por pequeño: un icono de 15 px con el color de antes. Cada zona, con su sitio; cuántas pantallas."""
    import cv2
    import numpy as np

    def read(f):
        return cv2.imdecode(np.fromfile(f, np.uint8), 1).astype(np.float32)
    n = 0
    for f in sorted(os.listdir(fresh)):
        g = os.path.join(live, f)
        if not f.endswith(".png") or not os.path.exists(g):
            continue
        a, b = read(os.path.join(fresh, f)), read(g)
        h = min(len(a), len(b))
        far = np.abs(cv2.blur(a[:h], (9, 9)) - cv2.blur(b[:h], (9, 9))).max(2)
        try:
            with open(re.sub(r"_(noche|dia)(_1366)?\.png$", ".json", g), encoding="utf-8") as j:
                for c, _n, x, y, ww, hh in json.load(j):
                    if c in MOVES:                                # la mascota, con el borde que coge el promedio
                        far[max(0, y - 6):max(0, y + hh + 6), max(0, x - 6):max(0, x + ww + 6)] = 0
        except OSError:
            pass
        k, _, st, _ = cv2.connectedComponentsWithStats(cv2.dilate((far > SMALL).astype(np.uint8), np.ones((9, 9), np.uint8)))
        if k > 1:
            n += 1
            print("PEQUEÑO", f, f"{k - 1} zonas:", "; ".join(f"x {x} y {y} ({w}×{t})" for x, y, w, t, _ in st[1:7].tolist()))
    return n


def main() -> int:
    args = sys.argv[1:]
    if args and args[0] == "--vuelta":
        shoot(args[1], args[2], args[3], args[4] == "1", args[5:])
        return 0
    base = next((a.split("=", 1)[1] for a in args if a.startswith("carpeta=")), "")
    rest = [a for a in args if "=" not in a and a != "de_dia"]
    if not rest:
        print(__doc__)
        return 2
    space, more = rest[0], rest[1:]
    if not any(re.fullmatch(r"\d+x\d+", a) for a in more):
        more.append("1920x1080")
    start = "dia" if "de_dia" in args else "noche"
    end = "noche" if start == "dia" else "dia"
    base = base or os.path.join(ROOT + " Capturas", "noche_dia", space)
    fresh, live = os.path.join(base, "abierta_" + end), os.path.join(base, "cambiada_a_" + end)
    for dest, first, on in ((fresh, end, "0"), (live, start, "1")):
        os.makedirs(dest, exist_ok=True)
        for f in os.listdir(dest):                                # las de la vez anterior, que son de esta herramienta
            if f.endswith((".png", ".json", ".csv")):
                os.remove(os.path.join(dest, f))
        subprocess.run([sys.executable, "-X", "utf8", os.path.abspath(__file__), "--vuelta", space, dest, first, on, *more], cwd=ROOT)
    bad = compare(fresh, live)
    a, b = ({f for f in os.listdir(d) if f.endswith(".png") and "_DIF" not in f} for d in (fresh, live))
    for f in sorted(a ^ b):
        print("SOLO EN UNA", "abierta" if f in a else "cambiada", f)
    print(f"{small(fresh, live)} pantallas con algo pequeño distinto (la hora de guardado y el cursor también cuentan)")
    print(f"{len(a & b)} comparadas, {bad} mal, {len(a ^ b)} sin pareja")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

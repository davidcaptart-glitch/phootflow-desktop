"""¿Cambia bien una pantalla de noche a día con todo abierto? (D-536)

    python tools/noche_dia.py <receta> [1920x1080] [de_dia] [carpeta=<ruta>]

Recorre la receta de `tools/capturas_recetas` dos veces, cada una en su proceso: abierta ya de día, y abierta de noche cambiando a día en cada captura
(y vuelta a la noche, que tiene que quedar igual que antes de cambiar). Compara las dos y dice en qué pantallas y en qué widgets hay diferencias; deja
`<n>_<pantalla>_DIF.png` con lo de siempre, lo cambiado y lo distinto en rojo. `de_dia` = al revés: abierta de día y cambiada a noche."""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIMIT, SHARE = 12, .0004                                  # diferencia por canal que ya se ve, y parte de la pantalla a partir de la cual se dice

MOVES = ("mascots_ui.MascotView",)                        # se mueve sola: no cuenta


def shoot(recipe: str, size: str, dest: str, start: str, live: bool) -> int:
    """Una vuelta. Con `live`, cada captura se hace después de cambiar de aspecto con todo abierto."""
    sys.argv = [sys.argv[0], recipe, start, size, "carpeta=" + dest]
    sys.path.insert(0, ROOT)
    from tools import capturas as C
    save, other = C.Camera.save, "dia" if start == "noche" else "noche"

    def widgets(sh) -> list:
        from PySide6.QtCore import QPoint
        from PySide6.QtWidgets import QWidget
        out = []
        for w in sh.findChildren(QWidget):
            if w.isVisible() and w.window() is sh:
                q = w.mapTo(sh, QPoint(0, 0))
                out.append([type(w).__module__.split(".")[-1] + "." + type(w).__name__, w.objectName(), q.x(), q.y(), w.width(), w.height()])
        return out

    def shot(self, name, what, main=False):
        import time

        from PySide6.QtWidgets import QApplication
        import history_ui                                 # aquí y no antes: con la carpeta de datos ya aislada y el tema puesto
        import theme as T
        import theme_live as TL
        history_ui._clock = lambda _t: "12:00"            # la hora de cada paso no es la misma en las dos
        C.pump(.35)
        if not live:
            save(self, name, what, main)
            return
        before = self.sh.grab().toImage()
        t = time.time()
        TL.switch(other, later=True)                      # como el botón
        t = time.time() - t
        C.THEME = other
        save(self, name, what, main)
        C.THEME = start
        with open(os.path.join(dest, f"{self.n:02d}_{name}.json"), "w", encoding="utf-8") as f:
            json.dump(widgets(self.sh), f)
        TL.switch(start)
        C.pump(.35)
        after = self.sh.grab().toImage()
        print(f"   cambio en {t:.2f} s, {len(QApplication.allWidgets())} widgets")
        import numpy as np
        a, b = (np.frombuffer(i.convertToFormat(i.Format.Format_RGB32).constBits(), np.uint8).reshape(i.height(), i.width(), 4).astype(int) for i in (before, after))
        far = abs(a - b).max(2) > LIMIT
        for c, _n, x, y, w, h in widgets(self.sh):
            if c in MOVES:
                far[max(0, y):max(0, y + h), max(0, x):max(0, x + w)] = False
        far = far.mean()
        if far > SHARE:
            print(f"   NO VUELVE IGUAL {name}: {far * 100:.2f} %")
            after.save(os.path.join(dest, f"{self.n:02d}_{name}_VUELTA.png"))
            before.save(os.path.join(dest, f"{self.n:02d}_{name}_ANTES.png"))
        assert T.THEME["id"] == start
    C.Camera.save = shot
    import itertools
    import random
    import uuid
    n = itertools.count(1)
    uuid.uuid4 = lambda: uuid.UUID(int=(next(n) * 0x9E3779B97F4A7C15F39CC0605CEDC835) % 2 ** 128, version=4)      # lo inventado sale igual en las dos vueltas
    random.seed(1)
    return C.main()


def compare(fresh: str, live: str) -> int:
    import numpy as np
    from PIL import Image
    bad = 0
    for f in sorted(os.listdir(fresh)):
        if not f.endswith(".png") or "_DIF" in f or not os.path.exists(os.path.join(live, f)):
            continue
        A, B = (Image.open(os.path.join(d, f)).convert("RGB") for d in (fresh, live))
        if A.size != B.size:
            print("TAMAÑO", f)
            continue
        far = np.abs(np.asarray(A).astype(int) - np.asarray(B)).max(2) > LIMIT
        j = os.path.join(live, re.sub(r"_(noche|dia)(_1366)?\.png$", ".json", f))
        ws = json.load(open(j, encoding="utf-8")) if os.path.exists(j) else []
        for c, _n, x, y, w, h in ws:
            if c in MOVES:
                far[max(0, y):max(0, y + h), max(0, x):max(0, x + w)] = False
        if far.mean() <= SHARE:
            print(f"ok   {f} {far.mean() * 100:.3f} %")
            continue
        bad += 1
        print(f"MAL  {f} {far.mean() * 100:.2f} %")
        who: dict = {}
        if ws:
            own = np.full(far.shape, -1)
            for i, (_c, _n, x, y, w, h) in enumerate(ws):
                own[max(0, y):max(0, y + h), max(0, x):max(0, x + w)] = i
            for i, n in zip(*np.unique(own[far], return_counts=True)):
                k = f"{ws[i][0]}#{ws[i][1]}" if i >= 0 else "?"
                who[k] = who.get(k, 0) + int(n)
        for k, n in sorted(who.items(), key=lambda x: -x[1])[:12]:
            print(f"       {n:7d}  {k}")
        out = Image.new("RGB", (A.width, A.height * 2))
        out.paste(A, (0, 0))
        b = np.asarray(B).copy()
        b[far] = (255, 0, 0)
        out.paste(Image.fromarray(b), (0, A.height))
        out.save(os.path.join(live, f[:-4] + "_DIF.png"))
    return bad


def main() -> int:
    args = sys.argv[1:]
    if args and args[0] == "--vuelta":
        return shoot(*args[1:5], args[5] == "1")
    names = [a for a in args if "=" not in a and a != "de_dia" and not re.fullmatch(r"\d+x\d+", a)]
    if not names:
        print(__doc__)
        return 2
    size = next((a for a in args if re.fullmatch(r"\d+x\d+", a)), "1920x1080")
    start = "dia" if "de_dia" in args else "noche"
    end = "noche" if start == "dia" else "dia"
    base = next((a.split("=", 1)[1] for a in args if a.startswith("carpeta=")), os.path.join(ROOT + " Capturas", "noche_dia", names[0]))
    fresh, live = os.path.join(base, "abierta_" + end), os.path.join(base, "cambiada_a_" + end)
    for dest, first, on in ((fresh, end, "0"), (live, start, "1")):
        subprocess.run([sys.executable, "-X", "utf8", os.path.abspath(__file__), "--vuelta", names[0], size, dest, first, on], cwd=ROOT)
    return 1 if compare(fresh, live) else 0


if __name__ == "__main__":
    sys.exit(main())

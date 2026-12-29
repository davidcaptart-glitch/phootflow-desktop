"""SCULPT · cuánto tarda un toque de pincel.

    python tools/medir_sculpt.py            100.000 y 500.000 triángulos
    python tools/medir_sculpt.py 100        solo 100.000

Una bola de 100 mm hecha como cualquier parte. «Toque» = mover los puntos, rehacer sus normales y dejar apuntado lo que
hace falta para deshacer; no cuenta pintarlo en pantalla. Se mide al 50 % y al 95 % de los toques, con y sin simetría.
"""
from __future__ import annotations

import math
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sculpt import brush as B  # noqa: E402
from sculpt import doc as D  # noqa: E402
from sculpt import texture as TX  # noqa: E402

GOAL, DABS = 16.0, 60


def ball(thousands: int) -> D.Model:
    h = math.sqrt(math.pi * 100 ** 2 / (thousands * 1000) * 4 / math.sqrt(3)) * (0.89 if thousands < 300 else 0.825)
    a = np.linspace(0, 2 * math.pi, 361)[:-1]
    doc = D.new_doc("medida")
    doc["detail"] = h
    doc["parts"] = [{"id": "p", "name": "Bola", "rings": [np.column_stack([50 * np.cos(a), 50 * np.sin(a)])], "mirror": 0.0,
                     "recipe": {"thickness": 100, "inflate": 1.0, "back": 1.0}}]
    return D.Model(D.normalize(doc))


def measure(thousands: int) -> bool:
    t = time.perf_counter()
    m = ball(thousands)
    m.mesh("p")
    t1 = time.perf_counter()
    s = B.Sculptor(m, "p")
    s.pick((0, 0, 300), (0, 0, -1))
    print(f"\n{len(s.s.tri):,} triángulos · {len(s.pos):,} puntos · hacerla {t1 - t:.1f} s · prepararla para esculpir "
          f"{time.perf_counter() - t1:.2f} s")
    n = len(s.pos)
    good, rng = True, np.random.default_rng(3)
    print(f"{'pincel':<11}{'puntos':>8}{'ø mm':>7}{'normal':>9}{'el 95 %':>9}{'con simetría':>14}{'el 95 %':>9}{'deshacer':>11}")
    for want in (500, 2000, 5000, 15000):
        r = math.sqrt(want / n * 4) * 50
        for kind in ("inflate", "smooth", "grab", "pinch", "mask", "texture"):
            row, size, undo = [], 0, []
            for sym in (None, 0.0):
                ms = []
                for _ in range(4):                        # cuatro trazos cruzando la bola
                    a = rng.uniform(-0.6, 0.6, 2)
                    hit = s.pick((50 * a[0], 50 * a[1], 300), (0, 0, -1))
                    st = s.stroke(B.Brush(kind, r, 0.3, tex=TX.height("scales"), period=r), hit["point"], hit["normal"], sym)
                    size = max(size, len(s.near(np.float32(hit["point"]), r)[0]))
                    c = np.asarray(hit["point"])
                    for i in range(DABS // 4):
                        q = c + np.array([0.12 * r * (i + 1), 0, 0])
                        if kind != "grab":
                            h = s.pick((q[0], q[1], 300), (0, 0, -1)) or hit
                        x = time.perf_counter()
                        if kind == "grab":
                            st.move(c + np.array([0.02 * r * i, 0, 0.01 * r * i]))
                        else:
                            st.dab(h["point"], h["normal"])
                        ms.append((time.perf_counter() - x) * 1000)
                    step = st.end()
                    if step:
                        x = time.perf_counter()
                        hist = B.History(m)
                        hist.push(step)
                        hist.undo()
                        undo.append((time.perf_counter() - x) * 1000)
                row += [float(np.median(ms)), float(np.percentile(ms, 95))]
            print(f"{B.KINDS[kind]:<11}{size:>8}{2 * r:>7.1f}" + f"{row[0]:>7.1f}ms{row[1]:>7.1f}ms{row[2]:>12.1f}ms{row[3]:>7.1f}ms{np.median(undo):>9.1f}ms")
            if want <= 5000:
                good &= row[0] <= GOAL
    ms = []
    for _ in range(40):
        a = rng.uniform(-30, 30, 2)
        x = time.perf_counter()
        s.pick((a[0], a[1], 300), (0, 0, -1))
        ms.append((time.perf_counter() - x) * 1000)
    print(f"Apuntar con el ratón: {np.median(ms):.1f} ms")
    return good


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ok = [measure(int(a)) for a in (sys.argv[1:] or ["100", "500"])]
    print("\nHasta 5.000 puntos sin simetría, todos por debajo de 16 ms." if all(ok) else "\nAlgún pincel de hasta 5.000 puntos pasa de 16 ms.")

"""Una botella de principio a fin en FORMS, con la ventana entera y el ratón, contando clics y tirones (D-555).

    python tools/recorrido_botella.py <carpeta> [1920x1080|1366x768] [noche|dia] [medir]

Cada clic y cada tirón van al botón o al lienzo de verdad (el ratón del equipo no se toca). Deja una captura de cada paso y `botella_<tamaño>.json` con los clics, los
tiempos y lo que ha salido. No se da por buena si la pieza no queda cerrada o no pesa lo que se ve."""
import cProfile
import json
import os
import pstats
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tools.recorrido_forms import Forms, H, THEME, W  # noqa: E402
import numpy as np  # noqa: E402
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


class Bottle:
    def __init__(self, dest: str):
        self.st, self.dest = Forms(), dest
        if "medir" in sys.argv:                                          # fuera de la pantalla, Windows tarda 50 ms más en enseñar cada imagen: no vale para medir
            self.st.sh.move(0, 0)
        self.v, self.clicks, self.pulls, self.log, self.n = self.st.v, 0, 0, [], 0
        os.makedirs(dest, exist_ok=True)

    def shot(self, name: str) -> None:
        self.n += 1
        self.st.wait(350)
        self.st.sh.grab().save(os.path.join(self.dest, f"{self.n:02d}_{name}_{'dia' if THEME == 'dia' else 'noche'}{'' if W > 1500 else '_1366'}.png"))

    def click(self, w, what: str, at=None) -> None:
        assert w is not None and w.isVisible() and w.isEnabled(), f"no se puede pulsar: {what}"
        self.clicks += 1
        t = time.perf_counter()
        QTest.mouseClick(w, Qt.LeftButton, Qt.NoModifier, at or w.rect().center())
        self.st.wait(150)
        self.log.append((f"clic: {what}", round(time.perf_counter() - t, 2)))

    def px(self, p) -> QPointF:
        from forms_canvas import GZ, UP
        c = self.v.v
        i = c.layout3d.active
        a, b, w, h = c._rect(i)
        q, _ok = GZ.project(c.layout3d.cams[i], w, h, np.asarray(p, float).reshape(1, 3) @ UP.T)
        return QPointF(a + q[0, 0], b + q[0, 1])

    def pull(self, a, b, what: str, shot: str = "") -> None:
        c, p, q = self.v.v, self.px(a), self.px(b)
        self.pulls += 1

        def send(kind, at, held=True):
            QApplication.sendEvent(c, QMouseEvent(kind, at, QPointF(c.mapToGlobal(at)), Qt.NoButton if kind == QEvent.MouseMove else Qt.LeftButton, Qt.LeftButton if held else Qt.NoButton, Qt.NoModifier))
        send(QEvent.MouseMove, p, False)
        send(QEvent.MouseButtonPress, p)
        each, prof = [], cProfile.Profile() if os.environ.get("PERFIL") else None
        prof and prof.enable()
        for i in range(1, 41):
            t = time.perf_counter()
            send(QEvent.MouseMove, p + (q - p) * i / 40)
            QApplication.processEvents()
            each.append((time.perf_counter() - t) * 1000)
        if prof:
            prof.disable()
            pstats.Stats(prof).sort_stats("tottime").print_stats(16)
        if shot:
            self.shot(shot)
        t = time.perf_counter()
        v = self.v.v.grips.held["v"]
        send(QEvent.MouseButtonRelease, q, False)
        self.st.wait(150)
        self.log.append((f"tirón: {what} ({v:g} mm); cada imagen {sorted(each)[20]:.0f} ms, la peor {max(each):.0f}", round(time.perf_counter() - t, 2)))

    def deck(self):
        import shell_frame_tasks as FT
        return FT.here(self.st.f)

    def run(self) -> dict:
        v = self.v
        d = self.deck()
        self.shot("inicio")
        self.click(d.picks["surf"], "Superficies")
        self.shot("nueva_superficie")
        self.click(v.ui.card["tube"], "Tubo")
        self.shot("tubo")
        self.pull((34, 0, 160), (14, 0, 160), "el borde hacia dentro", "cuello")
        self.pull((13.99, 0, 160), (13.99, 0, 205), "el borde hacia arriba", "alto")
        self.pull((33.7, 0, 66), (27.7, 0, 66), "la cintura hacia dentro")
        self.shot("cintura")
        self.click(d.bt["fr_wall"], "Grosor")
        self.shot("grosor")
        self.click(v.ui.card["hecho"], "Hecho")
        self.shot("botella")
        b = v.s.shown["body"]
        got = {"clics": self.clicks, "tirones": self.pulls, "pasos": self.log, "pieza": b, "fallos": v.s.failed}
        assert b["valid"] and b["solids"] == 1 and not b.get("open") and not v.s.failed, got
        return got


if __name__ == "__main__":
    B = Bottle(next((a for a in sys.argv[1:] if not a[0].isdigit() and a not in ("noche", "dia", "medir")), "."))
    got = B.run()
    with open(os.path.join(B.dest, f"botella_{W}x{H}.json"), "w", encoding="utf-8") as f:
        json.dump(got, f, ensure_ascii=False, indent=1)
    print(json.dumps(got, ensure_ascii=False, indent=1))

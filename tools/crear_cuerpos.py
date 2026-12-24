"""Las miniaturas de «Configurar el cuerpo» de TATTOO: los cinco cuerpos de partida, de mujer y de hombre, siempre con su prenda. Hace falta
tarjeta gráfica:

    QT_QPA_PLATFORM=windows python tools/crear_cuerpos.py"""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import aislar  # noqa: E402
aislar.activate()      # ni los ajustes, ni los datos, ni la red de quien lo pasa
import numpy as np  # noqa: E402
from PySide6.QtCore import QSize, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import theme as T  # noqa: E402
from body3d import bodies as BB, figure as F  # noqa: E402
from render3d import pbr, scene as SC  # noqa: E402
from render3d.views import ViewCamera  # noqa: E402
from tattoo import body as TB, joints as J, model as TM  # noqa: E402

HALF = 560.0                                 # medio alto que se ve, en mm: el mismo para todos, así se comparan


def main() -> None:
    app = QApplication.instance() or QApplication([])  # noqa: F841
    out = os.path.join(HERE, "assets", "body3d", "cuerpos")
    os.makedirs(out, exist_ok=True)
    off = pbr.SceneOffscreen()
    for sex in F.SEX:
        for k in BB.PRESETS:
            body = TB.Body(TB.add(TM.new_project("x"), BB.start(sex, k)))
            pose = {}
            for side in "LR":
                pose = J.quick(pose, "arm", side, next(v for n, _t, v in J.QUICK["arm"] if n == "relajado"))
            sc = body.scene((), pose or None)
            sc["lights"] = [SC.light("sun", dir=[-0.5, -0.5, -0.8], intensity=1.7, angle=6)]
            c, at = ViewCamera(), np.array([0.0, 1240.0 if sex == "male" else 1150.0, 0.0])
            c.fit((at - HALF, at + HALF), 1)
            c.yaw, c.pitch = 0, 2
            c.dist = HALF / np.tan(np.radians(c.fov) / 2)
            im = off.render(sc, c, QSize(1024, 1024), opts={"grid": False, "edges": False, "bg": T.SURFACE_3})
            im.copy(172, 0, 680, 1024).scaled(132, 198, Qt.KeepAspectRatio, Qt.SmoothTransformation).save(os.path.join(out, f"{sex}_{k}.png"))


if __name__ == "__main__":
    main()

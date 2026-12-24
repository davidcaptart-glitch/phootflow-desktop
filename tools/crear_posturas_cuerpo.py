"""Las miniaturas de «Posturas rápidas» de TATTOO, sacadas del cuerpo común (MakeHuman, CC0). Hace falta tarjeta gráfica:

    QT_QPA_PLATFORM=windows python tools/crear_posturas_cuerpo.py"""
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
from render3d import pbr, scene as SC  # noqa: E402
from render3d.views import ViewCamera  # noqa: E402
from tattoo import body as TB, joints as J, model as TM  # noqa: E402

# clave: (hueso que se mira, medio alto en mm, giro)
SEE = {"relajado": ("neck01", 420, 0), "doblado": ("neck01", 420, 20), "levantado": ("neck01", 460, 0), "mano": ("finger3-1.L", 120, 60),
       "puno": ("finger3-1.L", 120, 60), "sentado": ("upperleg01.L", 560, 60)}


def main() -> None:
    app = QApplication.instance() or QApplication([])  # noqa: F841
    out = os.path.join(HERE, "assets", "body3d", "posturas")
    os.makedirs(out, exist_ok=True)
    body, off = TB.Body(TB.add(TM.new_project("x"), {"sex": "male"})), pbr.SceneOffscreen()
    for part, qs in J.QUICK.items():
        for name, _text, values in qs:
            f = os.path.join(out, name + ".png")
            if part not in ("arm", "leg") or (part == "leg" and name == "relajado"):
                continue
            pose = J.quick({}, part, "L", values)
            sc = body.scene((), pose or None)
            sc["lights"] = [SC.light("sun", dir=[-0.5, -0.5, -0.8], intensity=1.7, angle=6)]
            bone, half, yaw = SEE[name]
            c, at = ViewCamera(), body.joint(bone, "head", pose or None) - [0, half * 0.45 if half > 300 else 0, 0]
            c.fit((at - half, at + half), 1)
            c.yaw, c.pitch = yaw, 5
            c.dist = half / np.tan(np.radians(c.fov) / 2)
            im = off.render(sc, c, QSize(512, 512), opts={"grid": False, "edges": False, "bg": T.SURFACE_3})
            im.scaled(128, 128, Qt.KeepAspectRatio, Qt.SmoothTransformation).save(f)


if __name__ == "__main__":
    main()

"""ANIMATE, la segunda parte de CINEMATICS: el esqueleto de una figura, posarla, las posturas y los movimientos ya hechos. La figura se dibuja aquí."""
from fractions import Fraction as F

import tools.capturas_recetas.cinematics as CR

ENVIRONMENT, MODULE, LIMIT = CR.ENVIRONMENT, "Animate", 900
GL = True


def run(c) -> None:
    import captura_cinematics as K
    import cinematics.poses as P
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from render3d import gizmo as GZ
    from tools.capturas import pump
    sh, sp, v, bring, page, until = CR.enter(c, "cinematics")
    K.walker(v.cfg)
    sp.go_scene()
    bring("scene")
    v.mc.choose("animate")
    pump(.6)
    c.save("sin_esqueleto", "Animate con una figura que aún no tiene huesos", True)
    nico = next(n["id"] for n in v.sc["nodes"] if n["name"] == "Nico")
    v.stage.select([v.stage.way_to(nico)[-1]])
    page("skeleton", "panel_esqueleto_vacio", "Antes de ponerle los huesos")
    v.b_rig.click()
    pump(1)
    c.save("esqueleto", "Los 17 huesos, colocados solos; se corrigen arrastrando", True)

    def drag(joint, dx, dy, name="", what="", main=False):
        """Arrastrar una articulación con el ratón, de verdad."""
        cam, x, y, w, h = v.stage.panes()[0]
        q, _ok = GZ.project(cam, w, h, [v.rig_points()[joint]])
        a = QPoint(round(x + q[0][0]), round(y + q[0][1]))
        QTest.mousePress(v.stage, Qt.LeftButton, Qt.NoModifier, a)
        for i in range(1, 7):
            QTest.mouseMove(v.stage, a + QPoint(dx * i // 6, dy * i // 6))
            pump(.05)
        if name:
            c.save(name, what, main)
        QTest.mouseRelease(v.stage, Qt.LeftButton, Qt.NoModifier, a + QPoint(dx, dy))
        pump(.3)
    v.player.seek(0)
    v.show_page("pose")
    v.set_pose(P.every(v.cfg)[1])
    v.player.seek(F(4, 5))
    pump(.5)
    drag("wrist_r", 60, -150, "posar", "Arrastrar una mano: el brazo la sigue", True)
    drag("knee_l", 30, -40)
    c.save("panel_posar", "Los tres giros del hueso y las posturas", True)
    v.player.seek(F(2))
    v.set_pose(P.every(v.cfg)[3])
    page("keys", "panel_puntos", "Las horas con postura: ir, copiar, pegar")
    v.player.seek(F(1))
    page("curve", "panel_curva", "Cómo pasa de una postura a otra")
    page("moves", "panel_movimientos", "Movimientos ya hechos")
    v.set_moves("walk")
    v.player.seek(F(3, 2))
    pump(.8)
    c.save("andar", "Andando: una vuelta que se repite durante el plano", True)
    ball = next(n["id"] for n in v.sc["nodes"] if n["name"] == "Pelota")
    v.stage.select([v.stage.way_to(ball)[-1]])
    v.set_moves("bounce")
    v.player.seek(F(2, 5))
    pump(.6)
    c.save("botar", "Un objeto que bota")
    v.show_page("")
    v.mc.choose("cinema")
    pump(.8)
    c.save("en_cinema", "La misma figura en Cinema: una sola fila", True)

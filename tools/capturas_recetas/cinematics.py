"""CINEMATICS entero: entrar, traer, los planos, la cámara, mover, las luces, Mechanics con un reductor de Forms, exportar, llevarlo a Video y lo que avisa.
Todo dibujado aquí: un frasco de muestra y un reductor de dos ruedas."""
import os
import sys
import time
from fractions import Fraction as F

ENVIRONMENT, MODULE, LIMIT = "3D Design", "Cinematics", 1500
GL = True
os.environ["PHOOTFLOW_CINEMATICS"] = os.environ["PHOOTFLOW_VIDEO"] = "1"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def run(c) -> None:
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import QLabel

    import captura_cinematics as K
    import cinematics.bring as BR
    import cinematics.mech as ME
    import cinematics.mech_tools as MT
    import cinematics.ops as O
    from tools.capturas import pump
    sh = c.start("PF-3D")
    sh.switch("cinematics")
    v = sh.made("cinematics")
    grab = type(sh).grab

    def whole(*a):                                        # `grab` no recoge lo que se pinta encima de OpenGL: su imagen, en su sitio
        if not v.stage.isVisible():
            return grab(sh, *a)
        fake = QLabel(v)
        fake.setPixmap(QPixmap.fromImage(v.stage.grabFramebuffer()))
        fake.setGeometry(v.stage.geometry())
        fake.stackUnder(v.stage)
        v.stage.setVisible(False)
        fake.show()
        pm = grab(sh, *a)
        v.stage.setVisible(True)
        fake.hide()
        fake.deleteLater()
        return pm
    sh.grab = whole

    def until(ok, s=60):
        end = time.time() + s
        while not ok() and time.time() < end:
            pump(.05)

    def bring(kind, name=None):
        v.bring_row(next(r for r in BR.rows(v.cfg, kind) if name in (None, r["name"])))
        until(lambda: v.work is None and not v.jobs)
        pump(.6)

    def page(key, name, what, main=False):
        v.show_page(key)
        pump(.6)
        c.save(name, what, main)
    pump(1)
    c.save("inicio", "Entrar en Cinematics: de dónde traer lo que se va a rodar", True)
    v.bring("scene")
    pump(.4)
    c.save("nada_que_traer", "Pedir una escena de Render cuando no hay ninguna")
    K.demo(v.cfg)
    K.gearbox(v.cfg)
    v.new_doc()
    bring("scene")
    first, second = (s["id"] for s in v.doc["shots"])
    v.act("Cámara", O.set_move, first, "around", "", 1)
    v.act("Duración", O.set_dur, first, F(5))
    v.act("Cámara", O.set_move, second, "in")
    third = v.act("Plano", lambda d: O.duplicate_shot(d, first))["id"]
    v.act("Plano", O.place_shot, third, 2)
    v.act("Plano", O.rename_shot, third, "Final")
    v.act("Cámara", O.set_move, third, "side")
    v.player.seek(F(2))
    v.stage.fit()
    pump(1.2)
    c.save("rodaje", "La escena, por dónde va la cámara, lo que ve y la línea de tiempo", True)
    page("shots", "panel_planos", "Los planos en orden: añadir, duplicar, cambiar de sitio", True)
    v.tl.choose_key(first, v.doc["shots"][0]["keys"][1]["id"])
    page("camera", "panel_camara", "Movimiento, objetivo, duración, desenfoque y curva", True)
    v.set_through(True)
    v.player.seek(F(7))
    pump(.5)
    c.save("por_la_camara", "Mirar por la cámara", True)
    v.set_through(False)
    cap = next(n["id"] for n in v.sc["nodes"] if n["name"] == "Tapón")
    v.stage.select([cap])
    page("anim", "panel_movimiento_vacio", "Lo elegido, aún sin movimiento")
    v.player.seek(0)
    v.set_anim("lift")
    v.player.seek(F(7, 2))
    page("anim", "panel_movimiento", "Que un objeto suba, gire, entre o salga", True)
    v.pick_light(v.doc["scene"]["lights"][1]["id"])
    v.player.seek(F(6))
    v.light_at(True)
    page("lights", "panel_luces", "Encender y apagar cada luz a su hora", True)
    page("env", "panel_entorno", "El entorno y el fondo infinito")
    page("scene", "panel_la_escena", "Lo que hay traído y si ha cambiado el original")
    c.over("menu_traer", "Traer algo más", v.bring_menu_at)
    c.over("elegir_que_traer", "La lista de lo que hay en Forms", lambda: v.bring("part"))
    c.over("menu_formato", "Horizontal, vertical o cuadrado", lambda: v.mc.press("format"))
    c.over("menu_mas", "Lo que se usa menos", lambda: v.mc.press("more"))
    c.pop("menu_del_nombre", "Abrir, guardar, cambiar de nombre", "name")
    page("video", "panel_a_video", "Llevar los planos a Video", True)
    page("export", "panel_exportar", "Sacar el rodaje, un plano o una foto", True)
    v.say("«Frasco Alba» ha cambiado en Render.", "Actualizar", lambda: None)
    v.show_page("")
    pump(.5)
    c.save("aviso", "El original ha cambiado: se avisa y se decide")

    v.new_doc()
    bring("part", "Reductor")
    v.doc["name"] = "Prueba de la palanca"
    v.set_part("mech")
    pump(.6)
    c.save("mechanics", "Un ensamblaje de Forms recién traído", True)
    nid = next(n for n, d in ME.movable(v.doc) if "20" in d["name"])
    page("motor", "panel_motor_vacio", "Elegir qué pieza mueve el motor")
    v.stage.select([nid])
    v.add_motor()
    until(lambda: v.clash is not None)
    v.see_clash(v.clash["hits"][0])
    v.stage.select([nid])
    page("motor", "panel_motor", "Velocidad, sentido, lo que mueve y dónde choca", True)
    page("clash", "panel_choques", "Qué piezas se tocan y cuándo; verlo o parar ahí", True)
    page("joints", "panel_uniones", "Cómo van unidas las piezas", True)
    v.act("Límite de la pieza", lambda d: MT.set_limits(d, nid, 0, 100))
    until(lambda: v.clash is not None)
    v.stage.select([nid])
    page("limits", "panel_limites", "Hasta dónde llega una pieza en este rodaje", True)
    v.undo()
    lever, stop = (next(n["id"] for n in v.sc["nodes"] if n["name"] == k and n["mesh"]) for k in ("Palanca", "Tope"))
    v.stage.select([lever])
    v.player.seek(F(1, 5))
    page("trace", "panel_recorrido", "Por dónde pasa la punta de una pieza", True)
    v.stage.select([lever, stop])
    v.show_page("measure")
    until(lambda: v.gap is not None)
    c.save("panel_medir", "El hueco entre dos piezas, ahora y en todo el rodaje", True)
    v.show_page("")
    until(lambda: v.clash is not None)

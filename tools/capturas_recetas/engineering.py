"""ENGINEERING entero: el inicio, traer un reductor de dos ruedas (dibujado aquí), el motor, los choques, las uniones, los límites, el recorrido y medir."""
from fractions import Fraction as F

from tools.capturas_recetas import cinematics as RC

ENVIRONMENT, MODULE, LIMIT = "3D Design", "Engineering", 900
GL = True


def run(c) -> None:
    import captura_cinematics as K
    import engineering.mech as ME
    import engineering.mech_tools as MT
    from tools.capturas import pump
    sh, sp, v, bring, page, until = RC.enter(c, "engineering")
    pump(1)
    c.save("inicio", "El espacio: tus proyectos y lo que vendrá", True)
    K.gearbox(v.cfg)
    sp.go_scene()
    pump(.6)
    c.save("proyecto_vacio", "Un proyecto nuevo: traer un ensamblaje de Forms", True)
    bring("part", "Reductor")
    v.doc["name"] = "Prueba de la palanca"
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
    v.stage.fit()
    sp.frame.go("panel")
    pump(.8)
    c.save("tus_proyectos", "El inicio, con un proyecto guardado", True)

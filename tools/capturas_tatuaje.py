"""Las pantallas de «Probar en 3D» sobre el cuerpo, para `tools/capturas_espacios.py`: un hombre adulto de 178 cm, siempre con su ropa interior
y con la vista en el brazo (D-336: el cuerpo sin ella no se genera ni se guarda)."""
from __future__ import annotations


def _still(v) -> None:
    from tools.capturas_ejemplos import _tattoo_3d
    _tattoo_3d(v)


def _arm(v):
    """El tatuaje en el antebrazo izquierdo, a 52 mm. La segunda vez, el mismo cuerpo."""
    from tattoo import body as TB
    t = v.try3d
    m = next((x for x in v.doc["bodymaps"] if isinstance(x.get("body"), dict)), None)
    new = m is None
    if new:
        m = TB.add(v.doc, {"sex": "male", "height_mm": 1780})
        v._changed("Ejemplo")
    if t.map() is not m:
        t.open_map(m["id"])
    _still(v)
    assert TB.dressed(m)
    if new:
        b = t.canvas.stage.body
        at = b.hit((b.joint("lowerarm01.L") + b.joint("wrist.L")) / 2, (0, 0, 1))
        t.carry(v.doc["designs"][0]["id"])
        t._moved({"anchor": at}, False)
        t._moved({"w_mm": 52}, True)
        _still(v)
    t._panel("")
    t.set_pose({})
    t.set_mode("3d")
    _still(v)
    t.canvas.look_at_tattoo(2.4)
    return t


def body(v) -> None:
    _arm(v)


def bend(v) -> None:
    t = _arm(v)
    t._panel("body")
    t.set_pose({"arm_forward.L": 20.0, "elbow.L": 55.0})
    _still(v)
    t.canvas.look_at_tattoo(3)


def quick(v) -> None:
    t = _arm(v)
    t._panel("body")
    next(b for b, x in t.b_quick if "Brazo doblado" == b.accessibleName()).click()
    _still(v)
    t.canvas.look_at_tattoo(3)


def both(v) -> None:
    from tools.capturas_espacios import pump
    t = _arm(v)
    t.edit_design()
    pump(1.5)
    _still(v)


def drawing(v) -> None:
    from tools.capturas_espacios import pump
    both(v)
    v.try3d.set_mode("2d")
    pump(.6)


both.still = drawing.still = True                    # las herramientas de Vector se pulsan en lo suyo

MORE = {("tattoo", "body_mapping"): (
    ("En el brazo, 3D", "Mover, cambiar de tamaño y girar el tatuaje sobre la piel", body),
    ("Codo a medio doblar", "Agarrar los puntos del brazo: el tatuaje va con la piel", bend),
    ("Posturas rápidas", "Una postura con un toque, y cuánto se estira la piel", quick),
    ("2D + 3D", "Retocar el dibujo y verlo en la piel a la vez", both),
    ("Dibujo", "Solo el dibujo, con las herramientas de Vector", drawing))}

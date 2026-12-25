"""Moverse en 3D como en SolidWorks (D-403, D-404): una sola pieza para FORMS, SCULPT y RENDER. Los demás visores (`viewer.SceneViewer.cad` apagado) siguen igual.

Ratón (ayuda oficial de SolidWorks, «Middle Mouse Button Functions» y «Selected Keyboard Shortcuts»):
    botón central = girar · Ctrl = mover · Mayús = acercar y alejar (hacia arriba acerca) · Alt = ladear · rueda = acercar donde está el cursor (con Mayús, más deprisa)
    clic del central en un vértice, una arista o una cara = girar alrededor de ese punto; en el vacío, otra vez alrededor de la vista
Sin botón central (un portátil), el **derecho** hace lo mismo con las mismas teclas. El izquierdo queda para elegir; con el dedo o el lápiz, arrastrar sigue girando.
La ayuda no dice hacia dónde acerca la rueda de fábrica ni que el doble clic encaje: lo primero, según sus usuarios (hacia ti acerca), y se cambia en Ajustes (`reversed_wheel`).

El giro es sobre los ejes de la pantalla, sin topes: se puede mirar por debajo y dar la vuelta entera. Con `viewer.upright()` (la cámara de una foto en RENDER) la vertical no se
inclina sola, como «Rotate About Scene Floor»; ladear sigue siendo Alt.
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtGui import QCursor, QInputDevice, QKeySequence, QShortcut

HELP = ("Con el botón central (o el derecho) giras la vista; con Ctrl la mueves, con Mayús acercas o alejas y con Alt la ladeas. Un clic del central en la pieza "
        "gira alrededor de ese punto, y un doble clic encaja. La rueda acerca donde está el cursor. La barra espaciadora abre las vistas.")
DEG = 0.4                                              # grados por píxel, como siempre
STEP, QUARTER, SHIFT = 15.0, 90.0, 0.1                 # flechas: grados, con Mayús, y la parte de la vista que se mueve con Ctrl
CLOSER = 1.25                                          # Z y Mayús+Z
FAST = 3.0                                             # Mayús + rueda


def _q() -> QSettings:
    return QSettings("PhootFlow", "PhootFlow")


def reversed_wheel() -> bool:
    """¿La rueda hacia delante acerca? De fábrica no: como SolidWorks, acerca hacia ti."""
    return _q().value("nav3d/wheel", "solidworks", str) == "reversed"


def set_reversed_wheel(on: bool) -> None:
    _q().setValue("nav3d/wheel", "reversed" if on else "solidworks")


# ------------------------------------------------------------------ ratón
def how(button, mods, tool: str = "", left: bool = False) -> str:
    """Qué hace arrastrar: turn | pan | zoom | roll | «» (nada). `tool` = lo elegido para el izquierdo (orbit, pan, zoom); `left` = el izquierdo también gira."""
    if button == Qt.LeftButton and not (tool or left):
        return ""
    if button not in (Qt.LeftButton, Qt.MiddleButton, Qt.RightButton):
        return ""
    if button == Qt.LeftButton and tool in ("pan", "zoom"):
        return tool
    return "pan" if mods & Qt.ControlModifier else "zoom" if mods & Qt.ShiftModifier else "roll" if mods & Qt.AltModifier else "turn"


def by_hand(e) -> bool:
    """¿El izquierdo viene de un dedo o de un lápiz? Esos conservan su gesto: arrastrar gira."""
    d = e.pointingDevice() if hasattr(e, "pointingDevice") else None
    return e.source() != Qt.MouseEventNotSynthesized or d is not None and d.type() in (QInputDevice.DeviceType.TouchScreen, QInputDevice.DeviceType.Stylus)


def drag(v, p: dict, x: float, y: float, mods) -> bool:
    """Un tramo del arrastre `p` del visor. True si ha movido la vista."""
    do = how(p["button"], mods, v.nav, v.left_turns or p.get("hand", False))
    if not do:
        return False
    i = p["pane"]
    cam, (a, b, w, h) = v.layout3d.cams[i], v._rect(i)
    dx, dy = x - p["x"], y - p["y"]
    if do == "pan":
        cam.pan(dx, dy, h)
    elif do == "zoom":
        cam.zoom(1.01 ** dy)
    elif do == "roll":
        c = np.array([a + w / 2, b + h / 2])
        u, q = np.array([p["x"], p["y"]]) - c, np.array([x, y]) - c
        if min(np.hypot(*u), np.hypot(*q)) > 4:
            cam.spin(0, 0, -math.degrees(math.atan2(u[0] * q[1] - u[1] * q[0], u @ q)), v.around_point)
    else:
        turn(v, cam, dx * DEG, dy * DEG)
    return True


def turn(v, cam, right: float, down: float) -> None:
    """Gira lo que se ve hacia la derecha y hacia abajo, en grados. Una vista plana que se gira pasa a ser 3D."""
    if cam.view != "persp":
        cam.view, cam.ortho = "persp", False
    if v.upright():
        cam.level_spin(right, down, v.around_point)
    else:
        cam.spin(down, right, 0.0, v.around_point)


def wheel(v, e) -> float:
    """Por cuánto se multiplica la distancia. Hacia ti (delta negativo) acerca."""
    n = e.angleDelta().y() / 120
    if not v.cad:
        return 0.88 ** n
    if e.modifiers() & Qt.ShiftModifier:
        n *= FAST
    return 0.88 ** (n if reversed_wheel() else -n)


def touch_point(v, x: float, y: float) -> None:
    """Clic del central: se gira alrededor de lo que hay ahí; en el vacío, como siempre."""
    from render3d import gizmo as GZ
    hit = v.pick(x, y)
    v.around_point = None
    if hit is not None:
        i = v.layout3d.at(x, y, v.width(), v.height())
        a, b, w, h = v._rect(i)
        near = GZ.nearest_vertex(v.sc, hit, v.layout3d.cams[i], w, h, x - a, y - b)
        v.around_point = np.array(hit["point"] if near is None else near, float)
    v.update()


# ------------------------------------------------------------------ órdenes (teclas, decks, Ctrl+K)
def _now(v):
    i = v.layout3d.active
    return i, v.layout3d.cams[i], v._rect(i)


def _moved(v, i: int) -> None:
    v.cameraChanged.emit(i)
    v.update()


def key_turn(v, right: float, down: float) -> None:
    i, cam, _r = _now(v)
    turn(v, cam, right, down)
    _moved(v, i)


def key_roll(v, deg: float) -> None:
    i, cam, _r = _now(v)
    cam.spin(0, 0, deg, v.around_point)
    _moved(v, i)


def key_pan(v, right: float, down: float) -> None:
    i, cam, r = _now(v)
    cam.pan(right * r[3], down * r[3], r[3])
    _moved(v, i)


def key_zoom(v, k: float) -> None:
    i, cam, _r = _now(v)
    cam.zoom(k)
    _moved(v, i)


def look_straight(v) -> bool:
    """«Normal a»: de frente a la cara elegida o, si no hay, a la que está bajo el cursor. False si no hay ninguna."""
    n = v.straight()
    if n is None:
        return False
    i, cam, _r = _now(v)
    cam.look_from(n)
    _moved(v, i)
    return True


MOVES = {                                               # acción → qué hace con el visor
    "nav.left": lambda v: key_turn(v, -STEP, 0), "nav.right": lambda v: key_turn(v, STEP, 0),
    "nav.up": lambda v: key_turn(v, 0, -STEP), "nav.down": lambda v: key_turn(v, 0, STEP),
    "nav.left90": lambda v: key_turn(v, -QUARTER, 0), "nav.right90": lambda v: key_turn(v, QUARTER, 0),
    "nav.up90": lambda v: key_turn(v, 0, -QUARTER), "nav.down90": lambda v: key_turn(v, 0, QUARTER),
    "nav.pan_left": lambda v: key_pan(v, -SHIFT, 0), "nav.pan_right": lambda v: key_pan(v, SHIFT, 0),
    "nav.pan_up": lambda v: key_pan(v, 0, -SHIFT), "nav.pan_down": lambda v: key_pan(v, 0, SHIFT),
    "nav.roll_left": lambda v: key_roll(v, STEP), "nav.roll_right": lambda v: key_roll(v, -STEP),
    "nav.zoom_out": lambda v: key_zoom(v, CLOSER), "nav.zoom_in": lambda v: key_zoom(v, 1 / CLOSER),
}


def views_menu(v, pick) -> None:
    """La barra espaciadora: las vistas, junto al cursor. `pick(nombre)`; «normal» = de frente a la cara."""
    from PySide6.QtWidgets import QMenu

    import settings_link as SL
    from actions import bind as AB
    from actions import nav3d
    m = QMenu(v)
    for aid, name in nav3d.VIEW_OF.items():
        a = nav3d.by_id(aid)
        key = AB.display_keys(AB.keys_for(f"{v.env}.{aid}")[-1:]) if v.env else ""
        m.addAction(SL.tr(a[1].removeprefix("Vista: ").capitalize().replace("3d", "3D")) + (f"\t{key}" if key else ""), lambda n=name: pick(n))
    at = QCursor.pos()
    inside = v.rect().contains(v.mapFromGlobal(at))
    m.popup(at if inside else v.mapToGlobal(QPoint(v.width() // 2, v.height() // 3)))


def install(v, env: str) -> list:
    """Las teclas que solo valen con el lienzo delante (flechas y espacio): en el árbol y en las casillas siguen siendo lo suyo. Leen el perfil de atajos."""
    from actions import bind as AB
    from actions import nav3d
    from render3d import spacemouse as SM
    v.env = env
    SM.add(v)
    out = []
    for aid in nav3d.CANVAS:
        for k in AB.keys_for(f"{env}.{aid}"):
            s = QShortcut(QKeySequence(k), v, lambda aid=aid: AB.run(f"{env}.{aid}", external=False))
            s.setContext(Qt.WidgetShortcut)
            out.append(s)
    return out


# ------------------------------------------------------------------ ratón 3D (`render3d.spacemouse`)
def fly(v, move, spin, dt: float) -> None:
    """Un instante de la bolita: `move` y `spin` en −1…1 por eje de la vista (derecha, arriba, hacia ti); la pieza hace lo que hace la mano."""
    i, cam, _r = _now(v)
    m, s = np.asarray(move, float) * dt, np.asarray(spin, float) * dt
    if np.any(s):
        if cam.view != "persp":
            cam.view, cam.ortho = "persp", False
        if v.upright():
            cam.level_spin(s[1] * 120, s[0] * 120, v.around_point)
        else:
            cam.spin(s[0] * 120, s[1] * 120, s[2] * 120, v.around_point)
    right, up, _b = cam.axes()
    cam.target = cam.target - (right * m[0] + up * m[1]) * 2 * cam.half
    if m[2]:
        cam.zoom(math.exp(-1.5 * m[2]))
    _moved(v, i)

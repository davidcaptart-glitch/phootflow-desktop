"""Las manos (sin ventanas): la palma y cada dedo en dos tramos. En «manos»: la muñeca en 0, 0 y los dedos hacia arriba.

La mano mide 1 de la muñeca a la punta del dedo corazón extendido, más o menos; `figure` la pone en la muñeca con el giro
del antebrazo. El pulgar queda a la izquierda; volteada, a la derecha."""
from __future__ import annotations

import math

from illustration.ink import INK, alpha, line, oval, shape

# (ángulo del primer tramo, del segundo, largo) de pulgar, índice, corazón, anular y meñique
SHAPES = {
    "abierta": ("Abierta", [(-52, -40, 1), (-16, -14, 1), (-4, -4, 1.08), (7, 7, 1), (20, 21, .82)]),
    "relajada": ("Relajada", [(-34, -8, 1), (-9, 12, .92), (0, 20, .95), (8, 28, .86), (17, 40, .7)]),
    "senalar": ("Señalar", [(-20, 62, .8), (-3, -3, 1.05), (4, 176, .52), (9, 180, .5), (14, 184, .46)]),
    "puno": ("Puño", [(14, 82, .8), (-8, 176, .52), (0, 180, .54), (7, 182, .5), (14, 186, .45)]),
    "pulgar": ("Pulgar arriba", None),
    "sujetar": ("Sujetar", [(-42, 26, 1), (-14, 42, .9), (-4, 50, .95), (6, 58, .88), (16, 64, .74)]),
}
SIMPLE = ""                    # la mano sencilla con que empieza cada personaje
PALM = .40
PALM_D = "M-.2 -.68Q0 -.74 .2 -.66Q.25 -.38 .136 -.18L.136 0H-.136L-.144 -.18Q-.264 -.34 -.2 -.68Z"
THUMB_D = "M-.17 -.60H.23V-.02H.06L-.13 0L-.24 -.05Z"


def _num(v, lo, hi, default):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return min(hi, max(lo, v)) if v == v else default


def clean(h) -> list[dict]:
    """[izquierda, derecha]: {shape, size, turn, flip}."""
    h = h if isinstance(h, (list, tuple)) and len(h) == 2 else ({}, {})
    out = []
    for x in h:
        x = x if isinstance(x, dict) else {}
        out.append({"shape": x.get("shape") if x.get("shape") in SHAPES else SIMPLE, "size": _num(x.get("size"), .6, 1.6, 1.0),
                    "turn": _num(x.get("turn"), -90, 90, 0.0), "flip": bool(x.get("flip"))})
    return out


def fingers(name: str) -> list[tuple[list, float]]:
    """[(los tres puntos, grosor)] de cada dedo; el primero es el pulgar."""
    if name == "pulgar":
        out = [([(.06, -.55), (.03, -.80), (.06, -1.0)], .16)]
        return out + [([(-.02, -.54 + .155 * i), (.36 - .03 * abs(i - 1), -.54 + .155 * i)], .145) for i in range(4)]
    out, L = [], .37
    for i, (a, b, k) in enumerate(SHAPES[name][1]):
        x, y = (-.224, -.31) if i == 0 else (-.168 + (i - 1) * .114, -.60 - .02 * (i in (2, 3)))
        w = (.148 if i == 0 else .126) * (.86 if i == 4 else 1)
        pts = [(x, y)]
        for g, n in ((a, L * k * (.56 if i == 0 else .62)), (b, L * k * (.5 if i == 0 else .62))):
            r = math.radians(g)
            x, y = x + math.sin(r) * n, y - math.cos(r) * n
            pts.append((x, y))
        out.append((pts, w))
    return out


def draw(name: str, skin: str, o: float) -> list[dict]:
    f = fingers(name)
    palm = shape(THUMB_D if name == "pulgar" else PALM_D, skin, 2 * o, "Palma")
    th, tw = f[0]
    ink = lambda p, w: line(p, w + 2 * o, INK, "Línea")            # noqa: E731
    col = lambda p, w: line(p, w, skin, "Dedo")                    # noqa: E731
    if name == "pulgar":
        return [ink(th, tw), palm, col(th, tw)] + [x for p, w in f[1:] for x in (ink(p, w), col(p, w))]
    if SHAPES[name][1][2][1] > 170:                                # dedos recogidos: van delante de la palma
        s = [palm] + [x for p, w in f[1:] for x in (ink(p, w), col(p, w))]
    else:
        s = [ink(p, w) for p, w in f[1:]] + [palm] + [col(p, w) for p, w in f[1:]]
    root = [(th[0][0] + .02, th[0][1] + .03), (th[0][0] + .07, th[0][1] + .01)]
    return s + [ink(th, tw), col(th, tw), line(root, tw, skin, "Pulgar")]


def guide(name: str, color: str, w: float, fill: float = .2) -> list[dict]:
    s = [shape(THUMB_D if name == "pulgar" else PALM_D, alpha(color, fill), w, "Palma", color)]
    for pts, t in fingers(name):
        s += [line(pts, t, alpha(color, fill * 1.2), "Dedo"), line(pts, w, color, "Hueso")]
        s += [oval(x, y, w * 2, w * 2, "#FFFFFF", w, "Punto", color) for x, y in pts]
    return s

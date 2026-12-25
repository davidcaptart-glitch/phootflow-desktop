"""El estilo cómic (lámina Ilustracion2, D-374), sin ventanas: línea de tinta gruesa y dos tonos por color.

Cada pieza (`piece`) son tres formas de VECTOR normales: la tinta detrás, el tono de sombra y, encima, el tono de luz. La luz es
la misma forma corrida hacia ella y recortada a sí misma, así que al mover o recolorear una pieza su sombra va con ella. Mismas
medidas, posturas, gestos y manos que el estilo sencillo: se puede pasar de uno a otro.

La cabeza se dibuja en tres cuartos, mirando a la derecha de la imagen; a la izquierda, volteada."""
from __future__ import annotations

import functools
import math

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainterPath, QTransform

import vector_bool as VB
import vector_geom as VG
import vector_model as VM
import vector_render as VR
from illustration import anatomy as AN
from illustration import face as F
from illustration import hands as M
from illustration.ink import alpha, at, group, mix, style
from vector_svg import parse_d

INK = "#1A1622"
WARM = "#3A1240"               # hacia donde se oscurece todo
DEPTH = .34
LIGHT = (-.10, -.04)           # de dónde viene la luz, en cabezas
LENS, METAL, LEATHER = "#FFFFFF", "#E9C25B", "#5B3520"


def dark(c: str, t: float = DEPTH) -> str:
    return mix(c, WARM, max(0.0, min(.85, t)))


# ---------------------------------------------------------------- formas
_WORK = 2000.0                 # a este tamaño se opera y se reajusta a curvas: Qt junta mal lo muy pequeño


def _q(d: str) -> QPainterPath:
    p = VR.subs_qpath(parse_d(d))
    p.setFillRule(Qt.WindingFill)
    return p


@functools.lru_cache(maxsize=1024)
def _fixed(d: str) -> QPainterPath:
    return _q(d)


def _area(d) -> QPainterPath:
    return _fixed(d) if isinstance(d, str) else d if isinstance(d, QPainterPath) else VR.subs_qpath(d)


def _common(a: QPainterPath, b: QPainterPath) -> list[dict]:
    """Lo que comparten dos formas, otra vez en curvas limpias."""
    r = a.boundingRect()
    k = _WORK / max(r.width(), r.height(), 1e-9)
    T = QTransform(k, 0, 0, k, -r.x() * k, -r.y() * k)
    subs = VB.qpath_to_clean_subs(T.map(a).intersected(T.map(b)), 3.0)
    return VG.transform_subs(subs, [1 / k, 0, 0, 1 / k, r.x(), r.y()])


@functools.lru_cache(maxsize=2048)
def _lit(d: str, dx: float, dy: float) -> list[dict]:
    p = _fixed(d)
    return _common(p, p.translated(dx, dy))


@functools.lru_cache(maxsize=2048)
def _inside(a: str, b: str) -> list[dict]:
    return _common(_fixed(a), _fixed(b))


def inside(a, b) -> list[dict]:
    """`b` recortada a `a`."""
    return _inside(a, b) if isinstance(a, str) and isinstance(b, str) else _common(_area(a), _area(b))


def disc(x, y, r, ry=None) -> str:
    ry = r if ry is None else ry
    return f"M{x - r} {y}A{r} {ry} 0 1 1 {x + r} {y}A{r} {ry} 0 1 1 {x - r} {y}Z"


class Tube:
    """Un miembro que cambia de grosor por el camino: un solo contorno, con los extremos redondos."""

    def __init__(self, pts, radii):
        keep = [0] + [i for i in range(1, len(pts)) if math.dist(pts[i], pts[i - 1]) > 1e-6 * max(radii)]
        self.pts, self.r = [pts[i] for i in keep], [radii[i] for i in keep]
        if len(self.pts) == 1:
            x, y = self.pts[0]
            self.pts.append((x + self.r[0] * .01, y))
            self.r.append(self.r[0])

    def subs(self, v=(0.0, 0.0)) -> list[dict]:
        """El contorno. Con `v`, solo la parte a la que llega la luz: la que cubre también el mismo miembro corrido `v`."""
        P = [(x + v[0] / 2, y + v[1] / 2) for x, y in self.pts]
        U = [((b[0] - a[0]) / math.dist(a, b), (b[1] - a[1]) / math.dist(a, b)) for a, b in zip(P, P[1:])]
        for i, u in ((0, U[0]), (-1, (-U[-1][0], -U[-1][1]))):     # las puntas, sin salirse
            q = min(max(0.0, -(v[0] * u[0] + v[1] * u[1]) / 2), .8 * math.dist(P[i], P[i + 1 if i == 0 else -2]))
            P[i] = P[i][0] + u[0] * q, P[i][1] + u[1] * q
        cut = [abs(u[0] * v[1] - u[1] * v[0]) / 2 for u in U]
        R = [(max(self.r[i] * .1, self.r[i] - c), max(self.r[i + 1] * .1, self.r[i + 1] - c)) for i, c in enumerate(cut)]
        sides = []
        for z in (1, -1):                                          # los dos bordes, de principio a fin
            E = []
            for (a, b), u, (r0, r1) in zip(zip(P, P[1:]), U, R):
                k = max(-.9, min(.9, (r0 - r1) / math.dist(a, b)))
                h = math.sqrt(1 - k * k)
                n = u[0] * k - z * u[1] * h, u[1] * k + z * u[0] * h
                E.append(((a[0] + n[0] * r0, a[1] + n[1] * r0), (b[0] + n[0] * r1, b[1] + n[1] * r1)))
            line_ = [("L", E[0][0])]
            for j in range(1, len(E)):
                (a, b), (c, d) = E[j - 1], E[j]
                bend = z * (U[j - 1][0] * U[j][1] - U[j - 1][1] * U[j][0])
                if bend < -1e-3:                                   # por fuera del codo: redondo
                    line_ += [("L", b), ("A", c, P[j], z)]
                elif bend > 1e-3:                                  # por dentro: donde se cruzan los dos bordes
                    q = _cross(a, b, c, d)
                    line_ += [("L", q)] if q else [("L", b), ("L", P[j]), ("L", c)]
                else:
                    line_.append(("L", b))
            line_.append(("L", E[-1][1]))
            sides.append(line_)
        a, b = sides
        nodes = [VM.corner(*a[0][1])]

        def arc(q, c, turn):
            p = nodes[-1]["p"]
            t0, t1 = math.atan2(p[1] - c[1], p[0] - c[0]), math.atan2(q[1] - c[1], q[0] - c[0])
            d = (t1 - t0) % (2 * math.pi)
            if turn < 0:
                d -= 2 * math.pi
            if abs(d) > 1.7 * math.pi:                             # casi nada: una recta
                nodes.append(VM.corner(*q))
                return
            n = max(1, math.ceil(abs(d) / 1.7))
            r0, r1 = math.dist(p, c), math.dist(q, c)
            for i in range(1, n + 1):
                s0, s1 = t0 + d * (i - 1) / n, t0 + d * i / n
                ra, rb = r0 + (r1 - r0) * (i - 1) / n, r0 + (r1 - r0) * i / n
                k = 4 / 3 * math.tan((s1 - s0) / 4)
                nodes[-1]["o"] = [c[0] + ra * (math.cos(s0) - k * math.sin(s0)), c[1] + ra * (math.sin(s0) + k * math.cos(s0))]
                e = [c[0] + rb * math.cos(s1), c[1] + rb * math.sin(s1)]
                nodes.append({"p": e, "i": [c[0] + rb * (math.cos(s1) + k * math.sin(s1)), c[1] + rb * (math.sin(s1) - k * math.cos(s1))], "o": list(e)})
        for kind, q, *more in a[1:]:
            arc(q, more[0], -1) if kind == "A" else nodes.append(VM.corner(*q))
        arc(b[-1][1], P[-1], -1)
        prev = b[-1]
        for item in reversed(b[:-1]):                              # el otro borde, de vuelta
            if prev[0] == "A":
                arc(item[1], prev[2], -1)
            else:
                nodes.append(VM.corner(*item[1]))
            prev = item
        arc(a[0][1], P[0], -1)
        nodes[0]["i"] = nodes[-1]["i"]
        nodes.pop()
        return [{"nodes": nodes, "closed": True}]


def _cross(a, b, c, d):
    """Donde se cruzan dos segmentos, o None."""
    ux, uy, vx, vy = b[0] - a[0], b[1] - a[1], d[0] - c[0], d[1] - c[1]
    q = ux * vy - uy * vx
    if abs(q) < 1e-12:
        return None
    s, t = ((c[0] - a[0]) * vy - (c[1] - a[1]) * vx) / q, ((c[0] - a[0]) * uy - (c[1] - a[1]) * ux) / q
    return (a[0] + ux * s, a[1] + uy * s) if 0 <= s <= 1 and 0 <= t <= 1 else None


def tube(pts, radii) -> Tube:
    return Tube(pts, radii)


def merged(*parts) -> QPainterPath:
    """Varias formas sumadas en un solo trazado."""
    out = QPainterPath()
    out.setFillRule(Qt.WindingFill)
    for p in parts:
        q = _area(p.subs() if isinstance(p, Tube) else p)
        out.addPath(q if _turn(q) > 0 else q.toReversed())
    return out


def _turn(p: QPainterPath) -> float:
    q = [p.elementAt(i) for i in range(p.elementCount())]
    return sum(a.x * b.y - b.x * a.y for a, b in zip(q, q[1:]))


def node(p, fill=None, w=0.0, name="", color=INK) -> dict:
    subs = parse_d(p) if isinstance(p, str) else p.subs() if isinstance(p, Tube) else VR.qpath_to_subs(p) if isinstance(p, QPainterPath) else p
    return VM.path(subs, style(fill, color if w else None, w), name)


def pen(d: str, w: float, color: str = INK, name="Línea") -> dict:
    return VM.path(parse_d(d), style(None, color, w), name)


def dot(x, y, r, fill, name="Punto", ry=None) -> dict:
    return VM.ellipse(x, y, r, r if ry is None else ry, style(fill), name)


class Look:
    """Los colores con su sombra, el grosor de la línea y cuánta sombra."""

    def __init__(self, look: dict):
        self.w = look
        self.k = look["ink"]
        self.t = DEPTH * look["shade"]

    def __getitem__(self, key):
        return self.w[key]

    def dark(self, key_or_color: str) -> str:
        own = self.w["shades"].get(key_or_color)
        return own or dark(self.w.get(key_or_color, key_or_color) if not key_or_color.startswith("#") else key_or_color, self.t)

    def piece(self, d, color: str, o: float, shift=(0.0, 0.0), name="", extra=(), over=()) -> dict:
        """`color` = una clave del aspecto («top») o un color. `extra` = formas (d, color) recortadas a la pieza; `over` = nodos."""
        c = color if color.startswith("#") else self.w[color]
        shift = tuple(round(s * min(1.6, self.w["shade"] ** .5 if self.w["shade"] else 0), 6) for s in shift)
        kids = [node(d, INK, 2 * o, "Línea")] if o else []
        if any(shift) and self.w["shade"]:
            kids.append(node(d, self.dark(color), 0, "Sombra"))
            subs = _lit(d, *shift) if isinstance(d, str) else d.subs(shift) if isinstance(d, Tube) else _common(d, d.translated(*shift))
            kids.append(VM.path(subs, style(c), "Color"))
        else:
            kids.append(node(d, c, 0, "Color"))
        kids += [node(inside(d.subs() if isinstance(d, Tube) else d, e), col, 0, n) for e, col, n in extra]
        return group(kids + list(over), name)


# ---------------------------------------------------------------- la cabeza, en cabezas
FACE = ("M-.35 -.12C-.38 -.42 -.18 -.53 .03 -.53C.27 -.53 .39 -.35 .37 -.13C.365 -.05 .335 -.01 .345 .05C.36 .11 .34 .17 .325 .24"
        "C.3 .36 .2 .485 .1 .49C-.02 .495 -.15 .4 -.235 .27C-.3 .2 -.335 .06 -.35 -.12Z")
JAW = "M.42 -.6C.24 -.2 .3 .05 .24 .16C.2 .3 .12 .36 -.1 .33L.1 .6H.5Z"
EAR = "M-.27 -.05C-.37 -.13 -.41 .02 -.36 .1C-.33 .17 -.27 .17 -.25 .1Z"
# por peinado: detrás [(d, líneas)], delante [(d, líneas, brillos)], mechones claros u oscuros
HAIR_BACK = {
    "largo": ("M-.36 -.25C-.5 0 -.44 .3 -.52 .56C-.5 .74 -.36 .84 -.24 .86C-.1 .6 .2 .6 .3 .8C.4 .74 .46 .6 .44 .44C.38 .2 .42 0 .36 -.25Z",
              "M-.42 .2Q-.36 .5 -.4 .72M-.34 .3Q-.3 .5 -.32 .66"),
    "moño": ("M-.36 -.44C-.42 -.66 -.22 -.78 -.08 -.7C.04 -.64 .02 -.5 -.06 -.44Z", "M-.3 -.5Q-.26 -.66 -.12 -.62"),
    "rizos": ("M-.3 .3C-.5 .4 -.66 .2 -.56 .04C-.74 -.08 -.68 -.32 -.52 -.34C-.56 -.58 -.34 -.72 -.2 -.62C-.1 -.82 .16 -.8 .22 -.64C.4 -.72 .56 -.54 .48 -.38"
              "C.64 -.3 .62 -.06 .48 0C.56 .12 .46 .26 .34 .24Z", "M-.5 -.1q.06 .1 0 .18M-.44 -.46q.1 -.02 .14 .06"),
    "melena": ("M-.36 -.25C-.5 -.04 -.5 .22 -.48 .44C-.3 .54 .1 .5 .36 .46C.46 .26 .42 0 .36 -.25Z", "M-.42 .1Q-.4 .28 -.42 .4"),
    "coleta": ("M-.26 -.46C-.5 -.7 -.82 -.5 -.78 -.14C-.76 .1 -.84 .26 -.74 .44C-.56 .36 -.44 .12 -.46 -.08C-.46 -.18 -.4 -.24 -.3 -.24Z",
               "M-.62 -.38Q-.7 -.1 -.68 .22M-.52 -.34Q-.58 -.12 -.56 .08"),
}
HAIR_FRONT = {
    "calvo": ("M-.3 -.2C-.46 -.22 -.46 .16 -.3 .2Z", "", ""),
    "largo": ("M-.36 .02C-.42 -.36 -.24 -.56 .02 -.56C.3 -.56 .42 -.34 .37 -.06C.33 -.16 .3 -.22 .25 -.28C.08 -.18 -.12 -.18 -.2 -.22C-.2 .1 -.3 .4 -.24 .62"
              "C-.3 .74 -.42 .7 -.44 .58C-.4 .4 -.33 .2 -.36 .02Z", "M-.3 .1Q-.33 .35 -.36 .56", ""),
    "moño": ("M-.36 .02C-.43 -.36 -.24 -.58 .02 -.58C.3 -.58 .43 -.36 .37 -.08C.34 -.2 .27 -.27 .2 -.3L.16 -.24L.1 -.31C-.02 -.24 -.12 -.22 -.2 -.22"
             "C-.25 -.12 -.25 -.04 -.27 .02L-.31 -.04Z", "",
             "M-.26 -.32L-.2 -.42L-.16 -.36L-.08 -.45L-.03 -.39L.06 -.46L.1 -.4L.2 -.42L.12 -.35L.05 -.38L-.02 -.33L-.08 -.38L-.15 -.3L-.2 -.34Z"),
    "melena": ("M-.36 .02C-.43 -.36 -.24 -.58 .02 -.58C.3 -.58 .43 -.36 .38 -.04C.35 -.12 .32 -.17 .29 -.2C.1 -.16 -.06 -.16 -.2 -.2C-.19 .06 -.24 .26 -.2 .44"
               "C-.28 .54 -.42 .5 -.45 .38C-.4 .24 -.34 .14 -.36 .02Z", "M-.3 .08Q-.31 .25 -.35 .38M-.04 -.5Q-.12 -.36 -.1 -.2M.14 -.5Q.14 -.34 .12 -.2",
               "M-.3 -.3L-.22 -.42L-.16 -.34L-.06 -.44L0 -.36L.1 -.45L.2 -.38L.1 -.3L0 -.28L-.08 -.32L-.16 -.26Z"),
    "coleta": ("M-.36 .02C-.43 -.36 -.24 -.58 .02 -.58C.3 -.58 .43 -.36 .37 -.08C.34 -.2 .28 -.28 .16 -.36C.04 -.26 -.1 -.2 -.2 -.2C-.24 -.12 -.25 -.04 -.27 .02L-.31 -.04Z",
               "M.12 -.4Q-.12 -.42 -.3 -.3M.06 -.48Q-.14 -.5 -.28 -.38", ""),
    "corto": ("M-.35 .06C-.4 .02 -.42 -.08 -.41 -.18C-.44 -.44 -.26 -.6 -.06 -.6C.0 -.68 .1 -.66 .12 -.6C.32 -.6 .44 -.42 .38 -.12C.35 -.2 .32 -.26 .27 -.3"
              "L.22 -.22L.14 -.33L.06 -.23L-.03 -.33L-.12 -.22L-.2 -.27C-.24 -.18 -.25 -.08 -.26 -.02L-.31 -.06Z", "M-.32 -.3Q-.28 -.46 -.14 -.5",
              "M-.2 -.42L-.12 -.52L-.08 -.45L.02 -.54L.06 -.46L.16 -.5L.08 -.4L.02 -.44L-.06 -.38L-.11 -.43Z"),
    "rizos": ("M-.34 .04C-.42 -.04 -.44 -.16 -.36 -.22C-.42 -.38 -.3 -.5 -.2 -.46C-.16 -.6 .04 -.6 .08 -.5C.2 -.6 .36 -.5 .34 -.38C.44 -.32 .44 -.16 .37 -.08"
              "C.34 -.16 .3 -.2 .24 -.2C.2 -.28 .1 -.28 .06 -.22C0 -.3 -.1 -.28 -.12 -.2C-.2 -.24 -.26 -.18 -.25 -.1C-.3 -.08 -.32 0 -.34 .04Z",
              "M-.28 -.3q.08 -.06 .12 .02M0 -.42q.08 -.06 .13 .02M.2 -.34q.06 -.04 .1 .02", ""),
}
TIED = {"moño": "Moño", "coleta": "Coleta"}
FRINGE = {"moño": (-.04, -.03), "calvo": (-.04, 0)}
BEARD = ("M-.29 .1C-.22 .22 -.1 .26 .02 .25C.08 .19 .24 .19 .28 .24C.33 .22 .34 .16 .345 .12C.38 .3 .36 .5 .26 .62C.12 .74 -.08 .7 -.17 .56"
         "C-.26 .44 -.3 .28 -.29 .1Z")


def turned(char: dict) -> tuple[bool, float, float]:
    """(volteada, cuánto se corren los rasgos a los lados, cuánto arriba o abajo)."""
    f = F.clean(char["face"])
    left = f["yaw"] < -1 or (abs(f["yaw"]) <= 1 and char["pose"].get("side", 0) < 0)
    return left, max(-.055, min(.03, (abs(f["yaw"]) - 28) / 40 * .08)), -f["pitch"] / 25 * .04


def _eye(L: Look, x, w, v, size, o) -> list[dict]:
    y = .015
    w, h = w * (.8 + .2 * size), .062 * v["open"] * size
    if v["open"] < .3:
        return [pen(f"M{x - w} {y + .02}Q{x} {y + .02 - .86 * v['lid']} {x + w} {y + .02}", o * 2.4, name="Ojo cerrado")]
    d = (f"M{x - w} {y + .01}Q{x - w * .5} {y - h * 1.25} {x + w * .15} {y - h}Q{x + w * .8} {y - h * .8} {x + w} {y + .015}Q{x + w * .3} {y + h} "
         f"{x - w * .3} {y + h * .8}Q{x - w * .8} {y + h * .6} {x - w} {y + .01}Z")
    r, cx, c = .058 * size * (.86 if v["open"] > 1.2 else 1), x + .012, L["eye"]
    a = d
    return [node(d, "#FFFFFF", 0, "Blanco"), node(inside(a, disc(cx, y, r)), mix(c, "#000000", .45), 0, "Borde del ojo"),
            node(inside(a, disc(cx, y + .008, r * .82)), c, 0, "Color del ojo"), node(inside(a, disc(cx, y, r * .48)), "#120C14", 0, "Pupila"),
            node(inside(a, f"M{x - w} {y - h * 1.4}H{x + w}V{y - h * .55}Q{x} {y - h * .95} {x - w} {y - h * .3}Z"), alpha(INK, .25), 0, "Sombra del párpado"),
            dot(cx - .022, y - .024, .016, "#FFFFFF", "Brillo"), dot(cx + .02, y + .022, .008, "#FFFFFF", "Brillo"),
            pen(f"M{x - w} {y + .01}Q{x - w * .5} {y - h * 1.25} {x + w * .15} {y - h}Q{x + w * .8} {y - h * .8} {x + w} {y + .015}", o * 2.3, name="Pestañas"),
            pen(f"M{x + w} {y + .015}Q{x + w * .3} {y + h} {x - w * .3} {y + h * .8}", o * .8, name="Párpado")]


def _mouth(L: Look, v, o, skin="skin") -> list[dict]:
    if v["jaw"] + v["top"] > .03:
        W, y = v["wide"] * .96, .28 + .5 * v["top"]
        J, cx = .74 * v["jaw"] + .5 * v["top"], .13
        up = y + .03 - 2.2 * v["top"]
        d = (f"M{cx - W} {y}Q{cx} {up} {cx + W} {y - .02}Q{cx + W * .92} {y + J} {cx} {y + J}Q{cx - W * .85} {y + J} {cx - W} {y}Z")
        s = [node(d, "#6B1530", 0, "Boca")]
        s.append(node(inside(d, disc(cx, y + J, W * .62, J * .32)), "#E86A72", 0, "Lengua"))
        if v["wide"] > .1 and v["jaw"] > .07:
            s.append(node(inside(d, f"M{cx - W} {y - .04}H{cx + W}V{y + .035}Q{cx} {y + .065} {cx - W} {y + .03}Z"), "#FFFFFF", 0, "Dientes"))
        return s + [node(d, None, o * 1.3, "Labios")]
    q, w = v["curve"], v["wide"] / .11
    a, b = .13 - .12 * w, .13 + .12 * w
    s = [pen(f"M{a} {.32 - .36 * q}Q.13 {.32 + .64 * q} {b} {.32 - .64 * q}" + ("m0 0q.018 -.012 .02 -.025" if q > .02 else ""), o * 1.5, name="Boca")]
    return s if "barba" in L["with"] else s + [pen("M.09 .4Q.13 .415 .17 .395", o * .8, dark(L[skin], .45), "Labio")]


def _brows(v, size, color) -> list[dict]:
    up, t = v["brow"] - .145 + .06 * (size - 1), v["tilt"] + .012
    a, b = -up - .5 * t, -up + .9 * t
    return [node(f"M-.15 {-.1 + a}Q-.05 {-.17 + a} .065 {-.115 + b}L.06 {-.09 + b}Q-.05 {-.135 + a} -.15 {-.1 + a}Z", color, .008, "Ceja", color),
            node(f"M.18 {-.115 + b}Q.26 {-.165 + a} .325 {-.095 + a}Q.26 {-.13 + a} .18 {-.09 + b}Z", color, .008, "Ceja", color)]


def features(L: Look, char: dict, o: float) -> dict:
    """El gesto entero, corrido hacia donde mira."""
    f = F.clean(char["face"])
    v = F.values(f)
    _left, dx, dy = turned(char)
    bc = "#B9B4AE" if L["hair"] == "calvo" and "barba" in L["with"] else mix(L["hair_color"], INK, .72)
    s = []
    if "antifaz" in L["with"]:
        s.append(L.piece("M-.32 -.13C-.18 -.18 0 -.16 .13 -.07C.2 -.14 .3 -.15 .36 -.11C.37 .02 .33 .11 .27 .13C.21 .13 .18 .09 .15 .05C.1 .12 0 .15 -.1 .14C-.24 .12 -.31 0 -.32 -.13Z",
                         "#D8304A", o * .8, (-.03, -.02), "Antifaz"))
    s += _eye(L, -.035, .094, v, f["eyes"], o) + _eye(L, .243, .07, v, f["eyes"], o) + _brows(v, f["eyes"], bc)
    s.append(pen("M.165 .03Q.2 .12 .215 .15Q.2 .19 .15 .175", o * 1.1, name="Nariz"))
    mouth = _mouth(L, v, o)
    if "barba" in L["with"]:
        beard = L.piece(BEARD, "hair_color", o, (-.05, -.03), "Barba",
                        over=[pen(f"M{x} {y}q-.015 .07 .012 .13", o * .7, dark(L["hair_color"], .4), "Pelo") for x, y in
                              ((-.16, .32), (-.06, .4), (.04, .46), (.15, .42), (.24, .36), (-.02, .56), (.12, .58))])
        s.append(beard)
    s += mouth
    if "bigote" in L["with"]:
        s.append(L.piece("M.15 .2C.06 .17 -.06 .2 -.13 .3C-.04 .33 .08 .32 .15 .27C.2 .31 .28 .31 .34 .27C.31 .2 .22 .17 .15 .2Z", "hair_color", o * .8, (-.02, -.02), "Bigote"))
    if "gafas" in L["with"]:
        g = [VM.rect(x, -.085, w, .21, r, style(alpha(LENS, .16), INK, .03), "Cristal") for x, w, r in ((-.16, .245, .08), (.155, .19, .07))]
        s.append(group(g + [pen("M.085 0Q.12 -.03 .155 0M-.16 0L-.31 -.03", .03, name="Montura")], "Gafas"))
    return group(s, "Gesto", at(dx, dy))


def hats(L: Look, o: float) -> list[dict]:
    X, s = L["with"], []
    if "sombrero" in X:
        s += [L.piece("M-.8 -.2C-.4 -.4 .4 -.42 .84 -.26C.6 -.06 -.4 0 -.8 -.2Z", "straw", o, (-.02, -.06), "Ala"),
              L.piece("M-.34 -.24C-.36 -.6 -.22 -.86 -.04 -.8Q.04 -.76 .1 -.8C.28 -.84 .38 -.58 .36 -.26Q0 -.16 -.34 -.24Z", "straw", o, (-.08, -.02), "Copa",
                      [("M-.4 -.36Q0 -.26 .42 -.38V-.1H-.4Z", dark(L["straw"], .55), "Cinta")])]
    if "gorra" in X:
        s += [L.piece("M-.39 -.2C-.44 -.66 -.16 -.74 .02 -.72C.28 -.7 .42 -.5 .38 -.24Q0 -.34 -.39 -.2Z", "#2F7BE0", o, (-.08, -.02), "Gorra",
                      over=[pen("M.02 -.72Q.14 -.5 .13 -.29", o * .8, name="Costura"), dot(.02, -.72, .035, INK, "Botón")]),
              L.piece("M.02 -.3C.3 -.38 .66 -.3 .74 -.16C.6 -.18 .3 -.2 .06 -.2Z", "#2F7BE0", o, (-.02, -.04), "Visera")]
    if "gorro" in X:
        s += [L.piece("M-.34 -.44C-.62 -.5 -.56 -.9 -.28 -.86C-.2 -1.08 .16 -1.1 .24 -.9C.54 -.98 .64 -.56 .36 -.46Z", "#FBFAF5", o, (-.1, -.05), "Gorro",
                      over=[pen("M-.2 -.46Q-.24 -.6 -.18 -.72M.02 -.46V-.74M.2 -.47Q.26 -.6 .2 -.72", o * .8, name="Pliegues")]),
              L.piece("M-.36 -.24L-.37 -.5Q0 -.42 .39 -.52L.38 -.28Q0 -.16 -.36 -.24Z", "#FBFAF5", o, (-.08, -.02), "Banda")]
    if "casco" in X:
        s += [L.piece("M-.41 -.18C-.48 -.7 -.2 -.8 .03 -.78C.3 -.76 .46 -.54 .41 -.24Q0 -.34 -.41 -.18Z", "#FFC42E", o, (-.08, -.03), "Casco",
                      over=[pen("M-.1 -.76Q-.2 -.52 -.18 -.27M.16 -.76Q.2 -.52 .19 -.29", o * .8, name="Nervios")]),
              L.piece("M-.5 -.14C-.3 -.32 .3 -.38 .62 -.22C.5 -.18 .2 -.22 .0 -.2C-.2 -.18 -.36 -.12 -.5 -.14Z", "#FFC42E", o, (-.02, -.04), "Ala del casco")]
    if "bruja" in X:
        c = mix(L["top"], "#201040", .35)
        s += [L.piece("M-.82 -.18C-.4 -.4 .4 -.42 .84 -.24C.6 -.04 -.4 .02 -.82 -.18Z", c, o, (-.02, -.06), "Ala"),
              L.piece("M-.36 -.24C-.24 -.6 -.18 -.9 .06 -1.16Q.2 -1.3 .42 -1.2Q.24 -1.14 .24 -.98Q.3 -.6 .37 -.27Q0 -.14 -.36 -.24Z", c, o, (-.08, -.02), "Pico",
                      [("M-.44 -.38Q0 -.28 .42 -.4V-.1H-.44Z", METAL, "Cinta")], [pen("M-.06 -.86q.12 .06 .22 0M-.16 -.62q.1 .05 .18 .02", o * .8, name="Arrugas")])]
    return s


def head(char: dict, look: dict, o: float) -> tuple[dict | None, dict]:
    """(lo de detrás del cuerpo, la cabeza), con el centro en 0, 0. `o` = línea en cabezas."""
    L = Look(look)
    o *= L.k
    left = turned(char)[0]
    m = [-1, 0, 0, 1, 0, 0] if left else None
    if L["kind"] == "robot":
        return None, group(_robot(L, char, o), "Cabeza", m)
    if L["kind"] == "zorro":
        return None, group(_fox(L, char, o) + hats(L, o), "Cabeza", m)
    hair, s, back = L["hair"], [], None
    fine = lambda d, c=None: [pen(d, o * .7, c or L.dark("#" + dark(L["hair_color"], .45)[1:]), "Mechón")] if d else []     # noqa: E731
    if hair in HAIR_BACK:
        d, lines = HAIR_BACK[hair]
        bit = L.piece(d, "hair_color", o, (-.05, -.03) if hair in TIED else (-.1, -.01), TIED.get(hair, "Pelo de detrás"), over=fine(lines))
        if hair in TIED:                                           # lo recogido asoma por arriba: es de la cabeza
            s.append(bit)
        else:
            back = group([bit], "Pelo de detrás", m)
    front, lines, shine = HAIR_FRONT[hair]
    tuft = L.piece(front, "hair_color", o, FRINGE.get(hair, (-.05, -.02)), "Pelo", [(shine, mix(L["hair_color"], "#FFFFFF", .3), "Brillo")] if shine else (), fine(lines))
    if hair == "calvo":
        s.append(tuft)
    s.append(L.piece(EAR, "skin", o, (-.03, 0), "Oreja", over=[pen("M-.33 0Q-.29 .02 -.31 .08", o * .8)]))
    skin = L["skin"]
    s.append(L.piece(FACE, "skin", o, (0, 0), "Cara", [(JAW, dark(skin, .2 * L["shade"]) if "skin" not in L["shades"] else L.dark("skin"), "Sombra")] if L["shade"] else ()))
    _l, dx, dy = turned(char)
    s.append(group([dot(-.1, .16, .075, alpha("#E4523F", .38), "Mejilla", .04), dot(.285 - dx, .15, .045, alpha("#E4523F", .38), "Mejilla", .036)] +
                   ([dot(x, y, .008, dark(skin, .4), "Peca") for x, y in ((-.06, .12), (-.02, .145), (.02, .115), (.24, .125), (.27, .105))]
                    if "pecas" in L["with"] else []), "Mejillas", at(dx, dy)))
    s.append(features(L, char, o))
    if hair != "calvo":
        s.append(tuft)
    return back, group(s + hats(L, o), "Cabeza", m)


def _robot(L: Look, char: dict, o: float) -> list[dict]:
    f = F.clean(char["face"])
    v = F.values(f)
    _l, dx, dy = turned(char)
    c = mix(L["top"], "#7F93B0", .3)
    glow, eyes = "#6FE3FF", []
    for x in (-.08, .2):
        r = .07 * f["eyes"]
        if v["open"] < .3:
            eyes.append(pen(f"M{x - r} {.02}Q{x} {.02 - .9 * v['lid']} {x + r} {.02}", .035, glow, "Ojo"))
        else:
            eyes += [dot(x, 0, r, glow, "Ojo", r * min(1.35, v["open"])), dot(x - r * .3, -r * .35, r * .25, "#FFFFFF", "Brillo")]
        t = v["tilt"] + .012
        k = -1 if x > 0 else 1
        eyes.append(pen(f"M{x - .08} {-.13 - (v['brow'] - .145) - k * t}L{x + .08} {-.13 - (v['brow'] - .145) + k * t}", .025, glow, "Ceja"))
    W = v["wide"]
    if v["jaw"] + v["top"] > .03:
        eyes.append(VM.rect(.06 - W, .1, 2 * W, .05 + .5 * (v["jaw"] + v["top"]), .03, style(glow), "Boca"))
    else:
        eyes.append(pen(f"M{.06 - W} {.16 - v['curve'] * .4}Q.06 {.16 + v['curve']} {.06 + W} {.16 - v['curve'] * .4}", .03, glow, "Boca"))
    return [L.piece("M-.03 -.7H.05V-.44H-.03Z", "#8A93A5", o, (-.03, 0), "Antena"), L.piece("M-.08 -.76a.09 .09 0 1 0 .18 0a.09 .09 0 1 0 -.18 0Z", "#FF6B57", o, (-.04, -.03), "Luz"),
            L.piece("M-.5 -.16H-.36V.16H-.5Q-.54 .16 -.54 .1V-.1Q-.54 -.16 -.5 -.16Z", "#8A93A5", o, (-.05, 0), "Auricular"),
            L.piece("M-.26 -.5H.26Q.44 -.5 .44 -.32V.26Q.44 .46 .24 .46H-.24Q-.42 .46 -.42 .26V-.32Q-.42 -.5 -.26 -.5Z", c, o, (-.12, -.05), "Cabeza de metal"),
            L.piece("M-.2 -.28H.3Q.38 -.28 .38 -.2V.18Q.38 .3 .28 .3H-.18Q-.28 .3 -.28 .18V-.2Q-.28 -.28 -.2 -.28Z", "#15243B", o * .8, (0, 0), "Pantalla",
                    [("M-.3 -.3H-.05L-.25 .3H-.4Z", "#2B4163", "Reflejo")]), group(eyes, "Gesto", at(dx, dy))]


def _fox(L: Look, char: dict, o: float) -> list[dict]:
    f = F.clean(char["face"])
    v = F.values(f)
    _l, dx, dy = turned(char)
    fur, inner = "hair_color", mix(L["hair_color"], "#3A1240", .45)
    s = [L.piece("M-.4 -.14C-.5 -.44 -.48 -.7 -.4 -.8C-.24 -.7 -.1 -.56 -.04 -.4Z", fur, o, (-.05, 0), "Oreja", [("M-.34 -.26L-.37 -.62L-.18 -.42Z", inner, "Dentro")]),
         L.piece("M.12 -.42C.18 -.58 .3 -.72 .42 -.78C.5 -.6 .48 -.36 .4 -.16Z", fur, o, (-.05, 0), "Oreja", [("M.24 -.44L.39 -.62L.38 -.28Z", inner, "Dentro")]),
         L.piece("M-.44 -.04C-.44 -.4 -.2 -.52 .04 -.52C.28 -.52 .44 -.38 .43 -.08C.5 .02 .56 .12 .52 .2C.44 .32 .3 .36 .18 .42C0 .46 -.2 .36 -.3 .22L-.5 .2L-.42 .1Z", fur, o,
                 (-.08, -.03), "Cara", [("M-.6 .06C-.3 .02 -.12 .1 -.02 .16C.08 .02 .3 .0 .6 .06V.6H-.6Z", "#FFF3E4", "Hocico")])]
    g = _eye(L, -.05, .085, v, f["eyes"], o) + _eye(L, .27, .062, v, f["eyes"], o) + _brows(v, f["eyes"], INK)
    if v["jaw"] + v["top"] > .03:
        J = .7 * v["jaw"] + .5 * v["top"]
        d = f"M.12 .25Q.24 .29 .38 .23Q.34 {.27 + J} .24 {.27 + J}Q.13 {.27 + J} .12 .25Z"
        g += [node(d, "#6B1530", o * 1.2, "Boca")]
    else:
        g.append(pen(f"M.12 {.3 - .4 * v['curve']}Q.2 {.29 + .6 * v['curve']} .28 .26Q.34 {.29 + .5 * v['curve']} .4 {.27 - .4 * v['curve']}", o * 1.4, name="Boca"))
    g.append(L.piece("M.22 .1Q.32 .06 .4 .1Q.4 .18 .31 .2Q.23 .18 .22 .1Z", "#2B1E22", o * .6, (0, 0), "Nariz", [("M.24 .1Q.3 .08 .34 .1Q.3 .14 .25 .13Z", "#8A7078", "Brillo")]))
    return s + [group(g, "Gesto", at(dx, dy))]


# ---------------------------------------------------------------- manos, en «manos» (como `hands`)
def hand(L: Look, name: str, color: str, o: float) -> list[dict]:
    """La mano con los dedos hacia arriba y la muñeca en 0, 0."""
    shift = (-.07, -.05)
    if not name:                                                   # suelta, casi de lado
        fs = [(a, r) for a, r in ((-9, .86), (3, .93), (15, .86))]
        rad = lambda a, r: (math.sin(math.radians(a)) * r, -math.cos(math.radians(a)) * r)                        # noqa: E731
        body = merged(tube([(0, 0), (0, -.34)], [.15, .21]), tube([rad(-32, .22), rad(-46, .66)], [.1, .075]),
                      *[tube([rad(a * .8, .4), rad(a, r)], [.1, .075]) for a, r in fs])
        cut = "".join("M%.3f %.3fL%.3f %.3f" % (*rad(a, .5), *rad(a, .8)) for a in (-3, 9))
        return [L.piece(body, color, o, shift, "Mano", over=[pen(cut, o * .7)])]
    fingers = M.fingers(name)
    palm = _q(M.THUMB_D if name == "pulgar" else M.PALM_D)
    limb = lambda pts, w, k=1.0: tube(pts, [w * .54, w * .52, w * .44][:len(pts)])                                # noqa: E731
    if name == "pulgar":
        th, tw = fingers[0]
        s = [L.piece(merged(palm, limb(th, tw)), color, o, shift, "Mano")]
        return s + [L.piece(limb(p, w), color, o * .7, (-.03, -.03), "Dedo") for p, w in fingers[1:]]
    folded = [f for i, f in enumerate(fingers[1:]) if M.SHAPES[name][1][i + 1][1] > 170]
    free = [f for f in fingers[1:] if f not in folded]
    s = [L.piece(merged(palm, *[limb(p, w) for p, w in free]) if free else palm, color, o, shift, "Mano")]
    for a, b in zip(free, free[1:]):                               # donde se tocan dos dedos
        x0, y0 = ((a[0][0][i] + b[0][0][i]) / 2 for i in (0, 1))
        s[0]["children"].append(pen(f"M{x0:.3f} {y0 + .07:.3f}L{x0:.3f} {y0 - .02:.3f}", o * .7))
    s += [L.piece(limb(p, w * 1.14), color, o * .7, (-.03, -.03), "Dedo") for p, w in folded]
    th, tw = fingers[0]
    root = [(th[0][0] + .09, th[0][1] + .05)] + th
    if folded:
        return s + [L.piece(tube(root, [tw * .5, tw * .54, tw * .52, tw * .44]), color, o * .8, (-.03, -.03), "Pulgar")]
    s[0] = L.piece(merged(palm, *[limb(p, w) for p, w in free], tube(root, [tw * .5, tw * .54, tw * .52, tw * .44])), color, o, shift, "Mano", over=s[0]["children"][3:])
    return s


# ---------------------------------------------------------------- el cuerpo, en px
def _lp(a, b, t):
    return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t


def draw(char: dict, look: dict, J: dict, o: float) -> list[dict]:
    """Las piezas del personaje en su postura, de detrás a delante."""
    L, X, kind = Look(look), look["with"], look["kind"]
    u, k = J["u"], J["k"]
    lo, o = o, o * 1.05 * L.k
    fat = char["body"]["wide"] ** .8
    R = lambda *v: [q * u * fat * (1 + .12 * (1 - k)) for q in v]                                                 # noqa: E731
    S, H, E, W, K, A, nk, hip = (J[x] for x in ("S", "H", "E", "W", "K", "A", "neck", "hip"))
    sh = LIGHT[0] * u, LIGHT[1] * u
    person, shirt = kind == "persona", look["shirt"]
    flesh = "skin" if person else "hair_color" if kind == "zorro" else mix(look["top"], "#5A6880", .5)
    back, hd = head(char, look, lo * 1.05 / u)
    m = at(*nk, char["pose"]["ln"])                                # el cuello en 0, 0 y la cadera en 0, T
    T = math.dist(nk, hip)
    out = []

    if "capa" in X:
        a, b = A
        out.append(L.piece(f"M{S[0][0]:.2f} {S[0][1]:.2f}C{S[0][0] - .8 * u:.2f} {nk[1] + 2 * u:.2f} {a[0] - u:.2f} {a[1] - 1.2 * u:.2f} {a[0] - .8 * u:.2f} {a[1] - .3 * u:.2f}"
                           f"Q{nk[0]:.2f} {a[1] + .1 * u:.2f} {b[0] + .8 * u:.2f} {b[1] - .3 * u:.2f}C{b[0] + u:.2f} {b[1] - 1.2 * u:.2f} {S[1][0] + .8 * u:.2f} "
                           f"{nk[1] + 2 * u:.2f} {S[1][0]:.2f} {S[1][1]:.2f}Z", mix(look["top"], "#201040", .4), o, (-.2 * u, 0), "Capa",
                           over=[pen(f"M{a[0] - .45 * u:.2f} {a[1] - .25 * u:.2f}q{.1 * u:.2f} {-.9 * u:.2f} {.2 * u:.2f} {-1.4 * u:.2f}"
                                     f"M{b[0] + .45 * u:.2f} {b[1] - .25 * u:.2f}q{-.1 * u:.2f} {-.9 * u:.2f} {-.2 * u:.2f} {-1.4 * u:.2f}", o * .8, name="Pliegues")]))
    if "cola" in X:
        x, y = H[1]
        d = (f"M{x:.2f} {y:.2f}q{1.4 * u:.2f} {.1 * u:.2f} {1.3 * u:.2f} {-1.3 * u:.2f}q{.8 * u:.2f} {1.5 * u:.2f} {-.45 * u:.2f} {2 * u:.2f}"
             f"q{-.6 * u:.2f} {.2 * u:.2f} {-.9 * u:.2f} {-.2 * u:.2f}Z")
        tip = f"M{x + .9 * u:.2f} {y - 1.5 * u:.2f}H{x + 2.2 * u:.2f}V{y - .35 * u:.2f}L{x + 1.75 * u:.2f} {y - .55 * u:.2f}L{x + 1.5 * u:.2f} {y - .3 * u:.2f}L{x + 1.2 * u:.2f} {y - .5 * u:.2f}Z"
        out.append(L.piece(d, "hair_color", o, (-.12 * u, -.05 * u), "Cola", [(tip, "#FFF3E4", "Punta")]))
    if "mochila" in X:
        h = min(1.9 * u, T + .1 * u)
        r = QPainterPath()
        r.addRoundedRect(-.92 * u * fat, -.1 * u, 1.84 * u * fat, h, .4 * u, .4 * u)
        g = L.piece(r, "#A5672F", o, (-.14 * u, -.05 * u), "Mochila")
        g["transform"] = m
        out.append(g)
    if back:
        back["transform"] = _mul(at(*J["C"], J["tilt"], u), back["transform"])
        out.append(back)

    def leg(i):
        a, q, t = H[i], K[i], A[i]
        turn = -char["pose"]["sh"][i]
        d = 1 if (J["side"] or (1 if t[0] >= hip[0] else -1)) > 0 else -1
        air = abs(turn) > 25 and (J["up_pose"] > 0 or abs(turn) > 40)
        if air and not J["side"]:
            d = 1 if turn > 0 else -1
        s = o / u
        # el pie, en cabezas: con la punta a la derecha
        boot = "M-.17 -.24C-.2 -.05 -.22 .06 -.2 .14H.5C.52 0 .36 -.05 .2 -.1L.16 -.24Z"
        sole = INK if look["wear"] != "corto" else dark(look["top"], .05)
        shoe = L.piece(boot, "shoes", s, (-.05, -.03), "Zapato", [("M-.24 .09H.55V.2H-.24Z", sole, "Suela")],
                       [pen(f"M{x} -.12l.07 .05", s * .8, name="Cordón") for x in (.06, .13)] if person else ())
        shoe["transform"] = at(t[0], t[1], turn if air else 0, u, False)
        if d < 0:
            shoe["transform"] = _mul(shoe["transform"], [-1, 0, 0, 1, 0, 0])
        long = tube([a, _lp(a, q, .35), q, _lp(q, t, .35), _lp(q, t, .93)], R(.25, .235, .175, .18, .15))
        fold = [pen(f"M{q[0] - .12 * u:.2f} {q[1] - .05 * u:.2f}q{.12 * u:.2f} {.06 * u:.2f} {.2 * u:.2f} {-.02 * u:.2f}M{q[0] - .1 * u:.2f} {q[1] + .1 * u:.2f}"
                    f"q{.1 * u:.2f} {.03 * u:.2f} {.16 * u:.2f} {-.04 * u:.2f}", o * .7, name="Pliegues")]
        if look["wear"] == "pantalon":
            return group([shoe, L.piece(long, "bottom", o, sh, "Pantalón" if kind != "robot" else "Pierna", over=fold if kind != "robot" else ())], f"Pierna {AN.SIDES[i]}")
        s2 = [L.piece(tube([a, _lp(a, q, .35), q, _lp(q, t, .3), t], R(.21, .2, .125, .145, .085)), flesh if person else mix(look["bottom"], "#FFFFFF", .15), o, sh, "Pierna",
                      over=[pen(f"M{q[0] - .05 * u:.2f} {q[1]:.2f}q{.06 * u:.2f} {.05 * u:.2f} {.12 * u:.2f} 0", o * .7, name="Rodilla")]), shoe]
        if look["wear"] == "corto":
            s2.append(L.piece(tube([a, _lp(a, q, .42)], R(.25, .235)), "bottom", o, sh, "Pantalón corto"))
        return group(s2, f"Pierna {AN.SIDES[i]}")

    def arm(i):
        a = _lp(S[i], nk, .2)
        a, e, w = (a[0], a[1] + .17 * u), E[i], W[i]
        h = char["hands"][i]
        an = math.atan2(w[1] - e[1], w[0] - e[0])
        z = .5 * u * h["size"]
        flip = (i == 1) != (math.sin(an) < -.25)                   # el pulgar, hacia el cuerpo
        paw = group(hand(L, h["shape"], flesh, o / z), "Mano", at(w[0], w[1], math.degrees(an) + 90 + h["turn"], z, flip != h["flip"]))
        fold = [pen(f"M{e[0] - .1 * u:.2f} {e[1] - .04 * u:.2f}q{.1 * u:.2f} {.05 * u:.2f} {.16 * u:.2f} {-.02 * u:.2f}", o * .7, name="Pliegue")]
        if kind == "robot":
            s = [paw, L.piece(tube([a, e, w], R(.14, .11, .11)), "top", o, sh, "Brazo"), L.piece(tube([e, e], R(.17, .17)), "#8A93A5", o, (sh[0] * .6, sh[1]), "Codo")]
        elif shirt == "deporte" or not look["sleeves"]:
            s = [paw, L.piece(tube([a, _lp(a, e, .45), e, _lp(e, w, .3), w], R(.165, .15, .105, .12, .075)), flesh, o, sh, "Brazo")]
            if shirt != "deporte":
                s.append(L.piece(tube([a, _lp(a, e, .55)], R(.185, .19)), "top", o, sh, "Manga corta"))
        elif "puños" in X:                                         # manga entera, con su puño
            s = [paw, L.piece(tube([a, _lp(a, e, .5), e, _lp(e, w, .92)], R(.185, .175, .14, .13)), "top", o, sh, "Manga", over=fold),
                 L.piece(tube([_lp(e, w, .8), _lp(e, w, .97)], R(.14, .14)), mix(look["top"], "#FFFFFF", .15), o, (sh[0] * .6, 0), "Puño")]
        else:                                                      # remangada
            s = [paw, L.piece(tube([_lp(e, w, .1), _lp(e, w, .35), w], R(.12, .125, .08)), flesh, o, sh, "Antebrazo"),
                 L.piece(tube([a, _lp(a, e, .5), e, _lp(e, w, .3)], R(.185, .175, .14, .15)), "top", o, sh, "Manga", over=fold)]
        return group(s, f"Brazo {AN.SIDES[i]}")

    far = None if not J["side"] else 0 if J["side"] > 0 else 1
    if far is not None:
        out.append(arm(far))
    out += [leg(0), leg(1)] if J["side"] >= 0 else [leg(1), leg(0)]
    tank = shirt == "deporte"
    nw = .24 if tank else .16
    C = J["C"]
    chin = _lp(nk, C, .5)
    sq = disc(*chin, .22 * u, .15 * u)
    neck = tube([(nk[0], nk[1] + (.22 if tank else .06) * u), _lp(nk, C, .45)], [nw * u, .13 * u])
    out.append(L.piece(neck, flesh, o, (-.07 * u, 0), "Cuello", [(sq, L.dark(flesh), "Sombra")]))
    if look["wear"] == "falda":
        yk = (K[0][1] + K[1][1]) / 2
        sp = max(abs(K[i][0] - hip[0]) for i in (0, 1)) + .42 * u
        out.append(L.piece(f"M{H[0][0] - .12 * u:.2f} {H[0][1] - .25 * u:.2f}Q{H[0][0] - .4 * u:.2f} {H[0][1] + .3 * u:.2f} {hip[0] - sp:.2f} {yk - .1 * u:.2f}Q{hip[0]:.2f} {yk + .18 * u:.2f} "
                           f"{hip[0] + sp:.2f} {yk - .1 * u:.2f}Q{H[1][0] + .4 * u:.2f} {H[1][1] + .3 * u:.2f} {H[1][0] + .12 * u:.2f} {H[1][1] - .25 * u:.2f}Z", "bottom", o, (-.2 * u, -.03 * u), "Falda",
                           over=[pen("".join(f"M{hip[0] + z * sp * .5:.2f} {yk:.2f}L{hip[0] + z * .22 * u:.2f} {yk - .75 * (yk - hip[1]):.2f}" for z in (-1, 0, 1)), o * .8, name="Pliegues")]))
    out += _torso(L, char, J, o, m, T, fat)
    out += _over(L, char, J, o, m, T, fat)
    out += [arm(i) for i in (0, 1) if i != far]
    hd["transform"] = _mul(at(*C, J["tilt"], u), hd["transform"])
    return out + [hd]


def _mul(a, b):
    return VG.mul(list(a), list(b)) if b is not None else list(a)


def _torso(L: Look, char, J, o, m, T, fat) -> list[dict]:
    u, look, X = J["u"], L.w, L["with"]
    tank, robot = look["shirt"] == "deporte", look["kind"] == "robot"
    k = .07 if tank else 0
    nk, hip, (a, b), (f, g) = J["neck"], J["hip"], J["S"], J["H"]
    e = .1 * u * (fat - 1) * 2.4                                   # la barriga
    mid = lambda p, q, t, d: (p[0] + (q[0] - p[0]) * t + d, p[1] + (q[1] - p[1]) * t)                             # noqa: E731
    m1, m2 = mid(a, f, .62, .1 * u - e), mid(b, g, .62, -.1 * u + e)
    hw = .24 * u * fat
    d = (f"M{nk[0] - .2 * u:.2f} {nk[1] - .04 * u:.2f}Q{a[0] + (.1 + k) * u:.2f} {a[1]:.2f} {a[0] + (.04 + k * 2) * u:.2f} {a[1] + .16 * u:.2f}"
         f"Q{a[0] + (.02 + k) * u:.2f} {a[1] + .4 * u:.2f} {m1[0]:.2f} {m1[1]:.2f}L{f[0] - hw:.2f} {f[1] + .1 * u:.2f}Q{hip[0]:.2f} {hip[1] + .22 * u:.2f} {g[0] + hw:.2f} {g[1] + .1 * u:.2f}"
         f"L{m2[0]:.2f} {m2[1]:.2f}Q{b[0] - (.02 + k) * u:.2f} {b[1] + .4 * u:.2f} {b[0] - (.04 + k * 2) * u:.2f} {b[1] + .16 * u:.2f}Q{b[0] - (.1 + k) * u:.2f} {b[1]:.2f} "
         f"{nk[0] + .2 * u:.2f} {nk[1] - .04 * u:.2f}Q{nk[0]:.2f} {nk[1] + (.62 if tank else .22) * u:.2f} {nk[0] - .2 * u:.2f} {nk[1] - .04 * u:.2f}Z")
    lines = (f"M{m2[0] - .02 * u:.2f} {m2[1]:.2f}q{-.14 * u:.2f} {.02 * u:.2f} {-.24 * u:.2f} {.1 * u:.2f}M{m1[0] + .02 * u:.2f} {m1[1] + .12 * u:.2f}"
             f"q{.12 * u:.2f} {.02 * u:.2f} {.2 * u:.2f} {.1 * u:.2f}")
    over = []
    shirt = look["shirt"] == "camisa" and not robot
    if not tank and not robot:
        over.append(pen(lines, o * .7, name="Pliegues"))
    if shirt:
        over.append(pen(f"M{nk[0] + .02 * u:.2f} {nk[1] + .16 * u:.2f}L{hip[0]:.2f} {hip[1] + .1 * u:.2f}", o * .8, name="Abotonadura"))
        over += [dot(_lp(nk, hip, t)[0] + .06 * u, _lp(nk, hip, t)[1], .025 * u, INK, "Botón") for t in (.3, .5, .7)]
    s = [L.piece(d, "top", o, (-.16 * u, -.03 * u), "Ropa", over=over)]
    if shirt:
        for z in (-1, 1):
            c = (f"M{z * .02 * u:.2f} {.16 * u:.2f}L{z * .2 * u:.2f} {-.1 * u:.2f}L{z * .34 * u:.2f} {.1 * u:.2f}L{z * .17 * u:.2f} {.32 * u:.2f}Z")
            p = L.piece(c, mix(look["top"], "#FFFFFF", .1), o, (-.03 * u, 0), "Cuello de la camisa")
            p["transform"] = list(m)
            s.append(p)
    if look["wear"] == "pantalon" and shirt and "delantal" not in X:
        belt = (f"M{f[0] - hw:.2f} {f[1] - .02 * u:.2f}Q{hip[0]:.2f} {hip[1] + .1 * u:.2f} {g[0] + hw:.2f} {g[1] - .02 * u:.2f}V{g[1] + .14 * u:.2f}Q{hip[0]:.2f} {hip[1] + .26 * u:.2f} "
                f"{f[0] - hw:.2f} {f[1] + .14 * u:.2f}Z")
        s.append(L.piece(belt, LEATHER, o, (-.1 * u, 0), "Cinturón",
                         over=[VM.rect(hip[0] - .08 * u, hip[1] + .04 * u, .17 * u, .16 * u, 0, style(METAL, INK, o * .8), "Hebilla")]))
    return s


def _over(L: Look, char, J, o, m, T, fat) -> list[dict]:
    """Lo que va por encima de la ropa: sigue la inclinación del tronco."""
    u, X, look, hip, s = J["u"], L["with"], L.w, J["hip"], []

    def put(n, mm=m):
        n["transform"] = list(mm)
        s.append(n)
    P = lambda *q: "".join(x if isinstance(x, str) else f"{x * u:.2f} " for x in q)                               # noqa: E731
    t = T / u
    if "delantal" in X:
        put(L.piece(P("M", -.34, .45, "H", .34, "L", .6 * fat, t - .3, "Q", .74 * fat, t + .5, .64 * fat, t + 1.05, "Q", 0, t + 1.25, -.64 * fat, t + 1.05, "Q", -.74 * fat, t + .5,
                      -.6 * fat, t - .3, "Z"), "#F6F1E6", o, (-.14 * u, -.03 * u), "Delantal",
                    over=[pen(P("M", -.32, .47, "L", -.2, 0, "M", .32, .47, "L", .2, 0), o * 1.6, name="Tirantes"),
                          pen(P("M", -.26, t + .15, "H", .26, "V", t + .5, "Q", 0, t + .62, -.26, t + .5, "Z"), o * .9, name="Bolsillo")]))
    if "tirantes" in X:
        for z in (-1, 1):
            put(L.piece(P("M", z * .30, -.02, "L", z * .42, .0, "L", z * .40, t + .05, "L", z * .28, t + .05, "Z"), "#7B3B2A", o * .8, (-.03 * u, 0), "Tirante"))
    if "mochila" in X:
        for z in (-1, 1):
            put(L.piece(P("M", z * .38, -.03, "L", z * .54, .02, "L", z * .54, min(1.1, t), "L", z * .4, min(1.1, t), "Z"), "#7A4A20", o * .8, (-.04 * u, 0), "Correa"))
    if "fonendo" in X:
        put(pen(P("M", -.2, -.04, "Q", -.36, .5, 0, .62, "Q", .36, .5, .2, -.04, "M", 0, .62, "V", .84), o * 3.2, "#2E3A52", "Tubo"))
        put(L.piece(disc(0, .92 * u, .11 * u), "#C9D2DE", o * .9, (-.02 * u, -.02 * u), "Campana"))
    if "pajarita" in X:
        put(L.piece(P("M", 0, .1, "L", -.27, -.04, "Q", -.31, .1, -.27, .25, "Z", "M", 0, .1, "L", .27, -.04, "Q", .31, .1, .27, .25, "Z"), "#C62E4B", o * .9, (-.02 * u, -.02 * u), "Pajarita"))
        put(L.piece(P("M", -.06, .04, "H", .06, "V", .17, "H", -.06, "Z"), "#C62E4B", o * .8, (0, -.02 * u), "Nudo"))
    if "dorsal" in X:
        n = VM.text("7", 0, T * .5 + .25 * u, style("#FFFFFF", INK, o * .8), "Dorsal", size=.62 * u, weight=900, align="center")
        n["style"]["paint_first"] = "stroke"
        put(n)
    if look["kind"] == "robot":
        put(L.piece(P("M", -.4, .3, "H", .4, "V", .82, "H", -.4, "Z"), "#15243B", o * .9, (0, 0), "Panel",
                    over=[dot(-.18 * u, .56 * u, .1 * u, "#FFC44D", "Luz"), dot(.16 * u, .56 * u, .1 * u, "#3DD68C", "Luz")]))
    if "bufanda" in X:
        put(L.piece(P("M", .08, 0, "L", .34, -.02, "L", .46, .9, "L", .16, .95, "Z"), "#D8453B", o, (-.05 * u, 0), "Punta de la bufanda",
                    over=[pen(P("M", .2, .8, "V", .94, "M", .3, .78, "V", .92), o * .7, name="Flecos")]))
        put(L.piece(P("M", -.36, -.12, "Q", 0, .08, .36, -.12, "Q", .46, .1, .3, .18, "Q", 0, .32, -.3, .18, "Q", -.46, .1, -.36, -.12, "Z"), "#D8453B", o, (-.08 * u, -.04 * u), "Bufanda",
                    over=[pen(P("M", -.2, .08, "Q", 0, .16, .2, .08), o * .7, name="Pliegue")]))
    if "camara" in X:
        y = min(.95, t * .62)
        put(pen(P("M", -.22, 0, "L", -.3, y, "M", .22, 0, "L", .3, y), o * 2.4, name="Correa"))
        put(L.piece(P("M", -.18, y - .28, "L", -.1, y - .42, "H", .12, "L", .18, y - .28, "Z"), "#3A3F4E", o, (-.04 * u, 0), "Visor"))
        put(L.piece(P("M", -.42, y - .3, "H", .42, "Q", .47, y - .3, .47, y - .24, "V", y + .22, "Q", .47, y + .28, .42, y + .28, "H", -.42, "Q", -.47, y + .28, -.47, y + .22,
                      "V", y - .24, "Q", -.47, y - .3, -.42, y - .3, "Z"), "#4A5062", o, (-.07 * u, -.05 * u), "Cámara",
                    over=[dot(0, y * u, .22 * u, INK, "Aro"), dot(0, y * u, .175 * u, "#3C6FA8", "Cristal"), dot(-.05 * u, (y - .06) * u, .05 * u, "#CFE8FF", "Brillo"),
                          dot(.34 * u, (y - .17) * u, .04 * u, "#FF6B57", "Botón")]))
    if "guitarra" in X:
        mm = at(hip[0] - .15 * u, hip[1] - .5 * u, -24)
        put(L.piece(P("M", .4, -.07, "H", 2.05, "V", .07, "H", .4, "Z"), LEATHER, o, (0, -.05 * u), "Mástil"), mm)
        put(L.piece(P("M", 2.02, -.13, "L", 2.46, -.17, "V", .15, "L", 2.02, .11, "Z"), LEATHER, o, (0, -.06 * u), "Clavijero"), mm)
        put(L.piece(P("M", -.85, 0, "C", -.85, -.6, -.2, -.62, 0, -.36, "C", .2, -.5, .66, -.4, .62, 0, "C", .66, .4, .2, .5, 0, .36, "C", -.2, .62, -.85, .6, -.85, 0, "Z"), "#D88B3A", o,
                    (-.08 * u, -.12 * u), "Caja", over=[dot(.08 * u, 0, .15 * u, "#3A2016", "Boca"), pen(P("M", -.42, -.14, "V", .14), o * 2, name="Puente"),
                                                         pen(P("M", -.42, -.05, "H", 2.1, "M", -.42, .05, "H", 2.1), o * .5, "#F4E3C2", "Cuerdas")]), mm)
    return s


# ---------------------------------------------------------------- el fondo
BACKS = {"puntos": "Puntos", "liso": "Liso", "nada": "Ninguno"}


def dots(x: float, y: float, w: float, h: float, color: str, n: float) -> dict:
    """Los puntos de imprenta: crecen hacia abajo. Un solo trazado."""
    p = QPainterPath()
    for j in range(int(h / n / .87) + 1):
        t = j * n * .87 / h
        r = n * .36 * max(0.0, (t - .35) / .65)
        if r < n * .03:
            continue
        for i in range(int(w / n) + 1):
            cx, cy = i * n + (j % 2) * n / 2, j * n * .87
            if cx <= w and cy <= h:
                p.addEllipse(QPointF(x + cx, y + cy), r, r)
    return node(p, color, 0, "Puntos")

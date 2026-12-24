"""Las piezas con que se dibuja (sin ventanas): formas de VECTOR normales, con su relleno y su línea.

Todo se dibuja en la unidad que toque (cabezas, casi siempre) y luego se coloca con una matriz. `limb` = un tramo grueso con
su contorno: dos líneas, la de tinta debajo y la de color encima."""
from __future__ import annotations

import math

import vector_geom as VG
import vector_model as VM
from vector_svg import parse_d

INK = "#1B1E2B"


def mix(a: str, b: str, t: float) -> str:
    A, B = ([int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (a, b))
    return "#%02X%02X%02X" % tuple(round(p + (q - p) * t) for p, q in zip(A, B))


def alpha(c: str, a: float) -> str:
    return c[:7] + "%02X" % round(255 * max(0.0, min(1.0, a)))


def style(fill=None, line=None, w=0.0, rule="nonzero", dash=()) -> dict:
    return VM.style(fill=fill, stroke=line, stroke_w=float(w), cap="round", join="round", fill_rule=rule, dash=list(dash))


def shape(d: str, fill=None, w=0.0, name="", line=INK, m=None, rule="nonzero", dash=()) -> dict:
    n = VM.path(parse_d(d), style(fill, line if w else None, w, rule, dash), name)
    if m is not None:
        n["transform"] = list(m)
    return n


def line(pts, w, color=INK, name="", dash=()) -> dict:
    return shape("M" + "L".join(f"{x:.4f} {y:.4f}" for x, y in pts), None, w, name, color, dash=dash)


def oval(x, y, rx, ry, fill=None, w=0.0, name="", line=INK) -> dict:
    return VM.ellipse(x, y, rx, ry, style(fill, line if w else None, w), name)


def box(x, y, w, h, r, fill=None, lw=0.0, name="", line=INK) -> dict:
    return VM.rect(x, y, w, h, r, style(fill, line if lw else None, lw), name)


def limb(pts, w, color, o, name="") -> list[dict]:
    return [line(pts, w + 2 * o, INK, (name + " · línea") if name else "Línea"), line(pts, w, color, name or "Color")]


def group(kids, name, m=None) -> dict:
    g = VM.group([k for k in kids if k], name)
    if m is not None:
        g["transform"] = list(m)
    return g


def at(x: float, y: float, turn: float = 0.0, k: float = 1.0, flip: bool = False) -> list[float]:
    """Matriz: escalar (y voltear), girar en grados y llevar a (x, y)."""
    r = math.radians(turn)
    c, s = math.cos(r) * k, math.sin(r) * k
    m = [c, s, -s, c, x, y]
    return VG.mul(m, [-1, 0, 0, 1, 0, 0]) if flip else m

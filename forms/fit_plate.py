"""La plaquita de prueba del ajuste (sin Qt ni OCCT): una placa con agujeros de holgura creciente, cada uno con su número hundido, y un pasador que se prueba en todos.
Sirve para saber qué holgura pide una impresora con su material: aquí no se da ninguna por buena."""
from __future__ import annotations

import math

from sketch2d import model as M

from . import doc as D

SEGS = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd", "6": "afgedc", "7": "abc", "8": "abcdefg", "9": "abcdfg"}      # como en una calculadora
TALL, WIDE, THICK, CUT = 5.0, 2.8, 0.8, 0.15                   # de cada cifra, en mm; `CUT` = lo que se separan sus trazos
DEEP = 0.6
START = {"diameter": 10.0, "thickness": 8.0, "first": 0.1, "step": 0.1, "count": 5}


def gaps(m: dict) -> list[float]:
    """Las holguras de la plaquita, de la más justa a la más suelta."""
    a, s, n = (float(m[k]) for k in ("first", "step", "count"))
    if not all(math.isfinite(x) for x in (a, s, n)) or a < 0 or s <= 0 or a + s * (n - 1) > 5:
        raise ValueError("Las holguras de la plaquita van de 0 a 5 mm, de menos a más")
    if n != int(n) or not 2 <= n <= 9:
        raise ValueError("La plaquita lleva de 2 a 9 agujeros")
    return [round(a + s * i, 4) for i in range(int(n))]


def text(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def _digits(t: str) -> tuple[list[tuple], float]:
    """([(x, y, ancho, alto)], lo que ocupa) de un número, con la esquina de abajo a la izquierda en el cero."""
    out, x, half = [], 0.0, TALL / 2
    for c in t:
        if c == ",":
            out.append((x, 0.0, THICK, THICK))
            x += THICK + 0.7
            continue
        flat = lambda y: (x + THICK + CUT, y, WIDE - 2 * (THICK + CUT), THICK)  # noqa: E731, B023
        tall = lambda dx, y: (x + dx, y, THICK, half - CUT)  # noqa: E731, B023
        look = {"a": flat(TALL - THICK), "g": flat(half - THICK / 2), "d": flat(0.0), "f": tall(0.0, half + CUT), "b": tall(WIDE - THICK, half + CUT),
                "e": tall(0.0, 0.0), "c": tall(WIDE - THICK, 0.0)}
        out += [look[s] for s in SEGS[c]]
        x += WIDE + 0.8
    return out, x - 0.8


def _rects(sk: dict, items) -> None:
    for x, y, w, h in items:
        ps = [M.add_point(sk, *p) for p in ((x, y), (x + w, y), (x + w, y + h), (x, y + h))]
        for a, b in zip(ps, ps[1:] + ps[:1]):
            M.add_line(sk, a, b)


def plate(m: dict | None = None) -> dict:
    """El documento: la placa y el pasador, apoyados y sin tocarse."""
    m = {**START, **(m or {})}
    d, t, all_ = float(m["diameter"]), float(m["thickness"]), gaps(m)
    if not math.isfinite(d) or not 3 <= d <= 100:
        raise ValueError("El pasador de prueba va de 3 a 100 mm de diámetro")
    if not math.isfinite(t) or not 2 <= t <= 100:
        raise ValueError("La plaquita va de 2 a 100 mm de grueso")
    most = d + 2 * all_[-1]
    pitch = max(most + 4, max(_digits(text(g))[1] for g in all_) + 3)
    w, h, cy = pitch * len(all_) + 4, most + TALL + 10, TALL + 6 + most / 2
    doc = D.new_form("Plaquita de prueba", D.new_part("Plaquita de prueba"))
    p = D.first(doc)

    def solid(sk, height, op, z=0.0, name="", body=""):
        return D.add(p, "extrude", sketch=D.add(p, "sketch", plane="XY", offset=z, sketch=sk), op=op, distance=height, **({"name": name} if name else {}), **({"body": body} if body else {}))
    sk = M.new_sketch()
    _rects(sk, [(0, 0, w, h)])
    solid(sk, t, "new", name="Placa")
    holes, marks = M.new_sketch(), M.new_sketch()
    for i, g in enumerate(all_):
        x = 2 + pitch * (i + 0.5)
        M.add_circle(holes, M.add_point(holes, x, cy), d / 2 + g)
        rows, wide = _digits(text(g))
        _rects(marks, [(x - wide / 2 + a, 3 + b, c, e) for a, b, c, e in rows])
    solid(holes, t, "cut")
    solid(marks, DEEP, "cut", t - DEEP)
    at = (w / 2, -(d + 8) / 2 - 6)
    foot, pin = M.new_sketch(), M.new_sketch()
    M.add_circle(foot, M.add_point(foot, *at), d / 2 + 4)
    M.add_circle(pin, M.add_point(pin, *at), d / 2)
    solid(pin, t + 6, "add", 4.0, body=solid(foot, 4.0, "new", name="Pasador"))
    return doc

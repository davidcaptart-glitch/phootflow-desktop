"""Lo que se está dibujando con el ratón, sin Qt: el plano, los puntos, el imán y la medida escrita (§6.11).

`Draft` guarda los puntos en mm del plano (`gestures.frame_of`). El ratón propone con `hover`, un clic fija con `click` y un
número escrito manda sobre el ratón (`typed`). Cuando está completo, `click` o `typed` devuelven lo que hay que hacer:
(gesto, datos) para `gestures`. `snap` da el punto al que se pega y por qué: puntos de la pieza, los ejes o la rejilla.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

import numpy as np

from render3d.gizmo import number, show

from . import gestures as G

AXES = ("rojo", "verde", "azul")             # X, Y y Z de la pieza
POINTS = {"end": "Extremo", "mid": "Punto medio", "center": "Centro", "origin": "Origen", "start": "Cerrar aquí", "cross": "Cruce"}
CHAIN = ("line", "arc")
MORE = {"rect": "Ancho y alto", "circle": "Diámetro", "polygon": "Radio", "line": "Largo", "arc": "Largo", "slot": "Largo"}


@dataclass
class Snap:
    p: tuple[float, float]
    text: str = ""
    axis: int = -1                            # 0, 1 o 2 si va por un eje de la pieza
    step: float = 0.0                         # el paso del imán, si no se ha pegado a un punto


def axis_of(d) -> int:
    """Qué eje de la pieza es una dirección, o -1."""
    k = int(np.argmax(np.abs(d)))
    return k if abs(d[k]) > 1 - 1e-6 * float(np.linalg.norm(d)) else -1


def marks(frame: dict, edges: list[dict]) -> list[tuple[str, tuple[float, float]]]:
    """Los puntos de la pieza que caen en el plano: extremos, puntos medios y centros de sus aristas."""
    o, x, y, n = (np.array(frame[k], float) for k in "oxyn")
    out, seen = [], set()
    for e in edges:
        for kind, q in [("end", p) for p in e["ends"]] * (e["ends"][0] != e["ends"][1]) + (
                [("mid", e["mid"])] if e["kind"] == "line" else []) + ([("center", e["center"])] if e.get("center") else []):
            w = np.array(q, float) - o
            if abs(float(w @ n)) < 1e-5:
                p = (round(float(w @ x), 9), round(float(w @ y), 9))
                if p not in seen:
                    seen.add(p)
                    out.append((kind, p))
    return out


def snap(p, frame: dict, near: list, tol: float, last=None, step: float = 0.0) -> Snap:
    """El imán: primero un punto, luego seguir un eje desde `last` y, si no, la rejilla. `tol` y `step` en mm."""
    best = min(((math.dist(p, q), POINTS[k], q) for k, q in near), default=None, key=lambda t: t[0])
    if best and best[0] <= tol:
        return Snap(best[2], best[1])
    r = (lambda v: round(round(v / step) * step, 9)) if step > 0 else (lambda v: v)
    if last is not None:
        for k, other in ((1, "x"), (0, "y")):                # mismo y = se va por el x del plano
            if abs(p[k] - last[k]) <= tol and abs(p[1 - k] - last[1 - k]) > tol:
                a = axis_of(frame[other])
                q = [r(p[0]), r(p[1])]
                q[k] = last[k]
                return Snap((q[0], q[1]), f"En el eje {AXES[a]}" if a >= 0 else "En línea", a, step)
    return Snap((r(p[0]), r(p[1])), step=step)


def _circle(c, r: float, n: int = 72) -> list:
    return [(c[0] + r * math.cos(2 * math.pi * k / n), c[1] + r * math.sin(2 * math.pi * k / n)) for k in range(n + 1)]


def arc_points(a, b, q, n: int = 40) -> list:
    got = G.arc_by(a, b, q)
    if got is None:
        return [a, b]
    c, r, ccw = got
    s, e = (math.atan2(p[1] - c[1], p[0] - c[0]) for p in (a, b))
    turn = (e - s) % (2 * math.pi) if ccw else -((s - e) % (2 * math.pi))
    return [a] + [(c[0] + r * math.cos(s + turn * k / n), c[1] + r * math.sin(s + turn * k / n)) for k in range(1, n)] + [b]


class Draft:
    def __init__(self, tool: str, where, sides: int = 6, by_radius: bool = False):
        self.by_radius = by_radius            # un círculo se mide y se escribe por su diámetro, salvo que se pida el radio
        self.tool, self.where, self.frame, self.sides = tool, where, G.frame_of(where), sides
        self.pts: list[tuple[float, float]] = []
        self.bends: list = []                 # un tramo por punto a partir del segundo
        self.arc_end = None                   # el final del arco, mientras se elige por dónde pasa
        self.cur: tuple[float, float] | None = None

    # --- ratón
    @property
    def last(self):
        return self.pts[-1] if self.pts and self.arc_end is None else None

    def round(self, s: Snap) -> Snap:
        """El imán deja medidas redondas: lo que se redondea es la medida (Ø, ancho y alto, largo), no el sitio del ratón."""
        if not s.step or not self.pts or self.arc_end is not None:
            return s
        a, st = self.pts[-1], s.step
        d = (s.p[0] - a[0], s.p[1] - a[1])
        if self.tool == "rect":
            q = [a[k] + round(d[k] / st) * st for k in (0, 1)]
        else:
            n = math.hypot(*d)
            st /= 2 if self.tool == "circle" and not self.by_radius else 1
            if n < 1e-9:
                return s
            q = [a[k] + d[k] / n * max(1, round(n / st)) * st for k in (0, 1)]
        return Snap((q[0], q[1]), s.text, s.axis, st)

    def hover(self, p) -> None:
        self.cur = (float(p[0]), float(p[1]))

    def click(self, p):
        """Fija un punto. Devuelve (gesto, datos) si ya está completo."""
        p = (float(p[0]), float(p[1]))
        self.cur = p
        if self.arc_end is not None:
            end, self.arc_end = self.arc_end, None
            return self._to(end, p)
        if not self.pts:
            self.pts.append(p)
            return None
        if math.dist(p, self.pts[-1]) < 1e-6:
            return None
        if self.tool == "arc":
            self.arc_end = p
            return None
        if self.tool == "line":
            return self._to(p, None)
        return self._two(p)

    def _to(self, p, bend):
        self.bends.append(bend)
        if len(self.pts) > 1 and math.dist(p, self.pts[0]) < 1e-6:
            return "path", {"points": self.pts, "bends": self.bends, "closed": True}
        self.pts.append(p)
        return None

    def _two(self, p):
        a = self.pts[0]
        return {"rect": ("rect", {"a": a, "b": p}), "circle": ("circle", {"c": a, "r": math.dist(a, p)}),
                "polygon": ("polygon", {"c": a, "corner": p, "sides": self.sides}), "slot": ("slot", {"a": a, "b": p})}[self.tool]

    def finish(self):
        """Intro sin nada escrito: lo dibujado, abierto."""
        return ("path", {"points": self.pts, "bends": self.bends, "closed": False}) if self.bends else None

    def back(self) -> bool:
        """Quita el último punto; False si ya no queda nada."""
        if self.arc_end is not None:
            self.arc_end = None
            return True
        if len(self.pts) > 1:
            self.pts.pop()
            self.bends.pop()
            return True
        return False

    # --- medida
    def measure(self) -> tuple[str, str]:
        """(qué se mide, cuánto) de lo que se está dibujando."""
        if not self.pts or self.cur is None:
            return "", ""
        a, b = self.pts[-1], self.cur
        if self.arc_end is not None:
            got = G.arc_by(a, self.arc_end, b)
            return "Radio", show(got[1]) if got else "recto"
        if self.tool == "rect":
            return MORE["rect"], f"{show(abs(b[0] - a[0]), '')} × {show(abs(b[1] - a[1]))}"
        if self.tool == "circle":
            return ("Radio", show(math.dist(a, b))) if self.by_radius else (MORE["circle"], "Ø " + show(2 * math.dist(a, b)))
        return MORE.get(self.tool, ""), show(math.dist(a, b))

    def typed(self, text: str):
        """Lo escrito, en vez del ratón. (gesto, datos), None si faltan puntos, o ValueError si no se entiende."""
        v = [number(t) for t in re.split(r"[x×;*]", text.strip().lower()) if t.strip()]
        if not v or any(n is None for n in v) or len(v) > 2 or (len(v) == 2 and self.tool != "rect"):
            raise ValueError("Escribe la medida en mm" + (": ancho × alto" if self.tool == "rect" else ""))
        if any(n == 0 or (n < 0 and self.tool != "rect") for n in v):
            raise ValueError("La medida tiene que ser mayor que cero")
        if not self.pts:
            raise ValueError("Marca antes el primer punto")
        a, b = self.pts[-1], self.cur or self.pts[-1]
        if self.arc_end is not None:
            e = self.arc_end
            half, r = math.dist(a, e) / 2, v[0]
            if r < half:
                raise ValueError(f"El radio de ese arco es al menos {show(half)}")
            up = (-(e[1] - a[1]) / (2 * half), (e[0] - a[0]) / (2 * half))
            m = ((a[0] + e[0]) / 2, (a[1] + e[1]) / 2)
            side = 1.0 if (b[0] - m[0]) * up[0] + (b[1] - m[1]) * up[1] >= 0 else -1.0
            h = side * (r - math.sqrt(r * r - half * half))
            return self.click((m[0] + up[0] * h, m[1] + up[1] * h))
        d = (b[0] - a[0], b[1] - a[1])
        if self.tool == "rect":
            w, h = (n if n < 0 else math.copysign(n, s) for n, s in zip((v[0], v[-1]), d))      # con signo, hacia ese lado
            return self.click((a[0] + w, a[1] + h))
        if self.tool == "circle" and not self.by_radius:
            v = [v[0] / 2]
        n = math.hypot(*d) or 1.0
        u = (d[0] / n, d[1] / n) if math.hypot(*d) > 1e-9 else (1.0, 0.0)
        return self.click((a[0] + u[0] * v[0], a[1] + u[1] * v[0]))

    # --- enseñar
    def lines(self) -> list[list]:
        """Polilíneas en el plano de lo dibujado y lo que se propone."""
        out = []
        for i, b in enumerate(self.bends):
            a, e = self.pts[i], self.pts[i + 1]
            out.append(arc_points(a, e, b) if b else [a, e])
        if not self.pts or self.cur is None:
            return out
        a, b = self.pts[-1], self.cur
        if self.arc_end is not None:
            return out + [arc_points(a, self.arc_end, b)]
        r = math.dist(a, b)
        if self.tool == "rect":
            return out + [[a, (b[0], a[1]), b, (a[0], b[1]), a]]
        if self.tool == "circle":
            return out + [_circle(a, r), [a, b]]
        if self.tool == "polygon":
            t = math.atan2(b[1] - a[1], b[0] - a[0])
            q = [(a[0] + r * math.cos(t + 2 * math.pi * k / self.sides), a[1] + r * math.sin(t + 2 * math.pi * k / self.sides))
                 for k in range(self.sides + 1)]
            return out + [q, [a, b]]
        return out + [[a, b]]


# ---------------------------------------------------------------------------------------------- croquis ya hechos
def outlines(f: dict, values: dict) -> dict:
    """Lo que se enseña de un croquis: `lines` [(puntos, ¿construcción?)], `points` sueltos y `regions` [{rings, pick, ids}],
    con `pick` = las entidades del borde de fuera (lo que guarda la operación que tira de él)."""
    from sketch2d import geom as GE
    from sketch2d import model as M
    from sketch2d import profile as PR

    from . import solve as SO
    sk = f["sketch"]
    try:
        sk = SO.solve(sk, values)[0]
    except ValueError:
        pass

    def pts(eid, rev=False):
        c = GE.curve(sk, M.get(sk, eid))
        n = 1 if M.get(sk, eid)["type"] == "line" else 64
        q = [tuple(map(float, c.point(c.t0 + (c.t1 - c.t0) * k / n))) for k in range(n + 1)]
        return q[::-1] if rev else q
    used = M.used_points(sk)
    out = {"lines": [], "points": [tuple(e["p"]) for e in sk["entities"] if e["type"] == "point" and e["id"] not in used],
           "regions": []}
    for e in sk["entities"]:
        if e["type"] != "point":
            out["lines"].append((pts(e["id"]), bool(e.get("construction"))))
    pr = PR.profiles(sk)
    for r in pr.regions if not pr.issues else ():
        rings = [[p for i, rev in pr.loops[k].oriented(True) for p in pts(i, rev)[:-1]] for k in (r.outer, *r.holes)]
        ids = {i for k in (r.outer, *r.holes) for i, _ in pr.loops[k].edges}
        out["regions"].append({"rings": rings, "pick": [i for i, _ in pr.loops[r.outer].edges], "ids": ids})
    return out


def inside(rings: list, p) -> bool:
    """¿El punto está en la región (dentro del borde y fuera de sus huecos)?"""
    odd = False
    for ring in rings:
        q = np.array(ring, float)
        a, b = q, np.roll(q, -1, axis=0)
        cross = (a[:, 1] > p[1]) != (b[:, 1] > p[1])
        with np.errstate(divide="ignore", invalid="ignore"):
            x = (b[:, 0] - a[:, 0]) * (p[1] - a[:, 1]) / (b[:, 1] - a[:, 1]) + a[:, 0]
        odd ^= bool(np.count_nonzero(cross & (p[0] < x)) % 2)
    return odd

"""Un croquis a partir de un contorno exacto, con las relaciones y las cotas que se le ven (D-530, tanda 2). Sin Qt ni OCCT.

`draw(contornos)` pone líneas, arcos y círculos con sus puntos compartidos; `relate(croquis)` añade lo que ya se cumple —horizontales, verticales,
tangentes, paralelas, iguales, centradas— y las cotas que faltan para que nada quede suelto. Es una propuesta: se puede cambiar o quitar. Cada una
se prueba antes de ponerla: ni sobra ninguna, ni ninguna mueve el dibujo.

Un contorno es una lista de tramos en mm del plano: {"k": "line", "a", "b"}, {"k": "arc", "a", "b", "c", "ccw"} o {"k": "circle", "c", "r"}.
"""
from __future__ import annotations

import math

from sketch2d import model as M

from . import solve as SO

SAME = 1e-6                                       # mm: es el mismo punto, o la misma medida
MANY = 90                                         # con más tramos, solo las relaciones a la vista: probarlas todas tardaría demasiado


def nice(v: float) -> float:
    """La medida sin el polvo de la cuenta: 5,0000001 es 5."""
    return next((round(v, n) for n in (2, 3, 4) if abs(round(v, n) - v) < 2e-5), v)


def tidy(v: float) -> float:
    return round(v, 4) + 0.0 if abs(round(v, 4) - v) < 1e-6 else v


def draw(loops: list[list[dict]], axis=None) -> dict:
    """`axis` = los dos extremos del eje de una revolución: una línea de construcción, si el contorno no tiene ya una en ese sitio."""
    sk = M.new_sketch()
    known: list[tuple] = []

    def pt(p) -> str:
        p = tidy(p[0]), tidy(p[1])
        for q, i in known:
            if math.dist(p, q) < SAME:
                return i
        known.append((p, M.add_point(sk, *p)))
        return known[-1][1]
    for lp in loops:
        for s in lp:
            if s["k"] == "line":
                M.add_line(sk, pt(s["a"]), pt(s["b"]))
            elif s["k"] == "arc":
                M.add_arc(sk, pt(s["c"]), pt(s["a"]), pt(s["b"]), bool(s["ccw"]))
            else:
                M.add_circle(sk, pt(s["c"]), nice(s["r"]))
    if axis and not on_axis(sk, axis):
        M.add_line(sk, pt(axis[0]), pt(axis[1]), construction=True)
    return sk


def on_axis(sk: dict, axis) -> str:
    """La línea más larga del croquis que va por ese eje; vacío si no hay."""
    (ax, ay), (bx, by) = axis
    m, best = math.dist(*axis), ("", 0.0)
    at = {e["id"]: e["p"] for e in sk["entities"] if e["type"] == "point"}
    for e in sk["entities"]:
        if e["type"] == "line":
            p, q = at[e["a"]], at[e["b"]]
            if all(abs((x - ax) * (by - ay) - (y - ay) * (bx - ax)) < SAME * m for x, y in (p, q)) and math.dist(p, q) > best[1]:
                best = e["id"], math.dist(p, q)
    return best[0]


class _Try:
    """Va poniendo relaciones: se queda solo con las que quitan holgura sin mover nada."""

    def __init__(self, sk: dict, test: bool):
        self.sk, self.test = sk, test
        self.dof = SO.solve(sk)[1].dof if test else 1

    def put(self, where: str, make) -> bool:
        if not self.dof:
            return False
        n = len(self.sk[where])
        make()
        if not self.test:
            return True
        got, rep = SO.solve(self.sk)
        if rep.ok and rep.dof < self.dof and not rep.redundant and _still(self.sk, got):
            self.dof = rep.dof
            return True
        del self.sk[where][n:]
        return False

    def tie(self, kind: str, *of) -> bool:
        return self.put("constraints", lambda: M.add_constraint(self.sk, kind, list(of)))

    def dim(self, kind: str, of: list, at=None) -> bool:
        def make():
            i = M.add_dim(self.sk, kind, of, at=at, driving=True)
            d = next(x for x in self.sk["dims"] if x["id"] == i)
            d["value"] = nice(d["value"])
        return self.put("dims", make)


def _still(a: dict, b: dict) -> bool:
    for x, y in zip(a["entities"], b["entities"]):
        if x["type"] == "point" and math.dist(x["p"], y["p"]) > 5e-5 or x["type"] == "circle" and abs(x["r"] - y["r"]) > 5e-5:
            return False
    return True


def relate(sk: dict) -> dict:
    """El mismo croquis, con sus relaciones y sus cotas."""
    ents = {e["id"]: e for e in sk["entities"]}
    lines = [e for e in sk["entities"] if e["type"] == "line"]
    rounds = [e for e in sk["entities"] if e["type"] in ("circle", "arc")]
    if not lines and not rounds:
        return sk
    at = {i: tuple(e["p"]) for i, e in ents.items() if e["type"] == "point"}
    t = _Try(sk, len(lines) + len(rounds) <= MANY)
    first = min({p for ln in lines for p in (ln["a"], ln["b"])}, key=lambda i: (round(at[i][0] + at[i][1], 6), at[i])) if lines else rounds[0]["c"]
    t.tie("fixed", first)
    slope = []
    for ln in lines:
        a, b = at[ln["a"]], at[ln["b"]]
        if abs(a[1] - b[1]) < SAME:
            t.tie("horizontal", ln["id"])
        elif abs(a[0] - b[0]) < SAME:
            t.tie("vertical", ln["id"])
        else:
            slope.append((ln, ((b[0] - a[0]) / math.dist(a, b), (b[1] - a[1]) / math.dist(a, b))))
    _tangents(t, at, lines, rounds)
    for k, (ln, d) in enumerate(slope):                       # las inclinadas, entre ellas
        for ln2, d2 in slope[:k]:
            c = abs(d[0] * d2[0] + d[1] * d2[1])
            if c > 1 - 1e-12 and t.tie("parallel", ln2["id"], ln["id"]) or c < 1e-7 and t.tie("perpendicular", ln2["id"], ln["id"]):
                break
    if not t.test:
        return sk
    size = {e["id"]: nice(M.radius(sk, e)) for e in rounds}
    for k, e in enumerate(rounds):
        same = next((x for x in rounds[:k] if x["type"] == e["type"] and abs(size[x["id"]] - size[e["id"]]) < SAME), None)
        if same is None or not t.tie("equal", same["id"], e["id"]):
            c, r = at[e["c"]], size[e["id"]]
            t.dim("diameter" if e["type"] == "circle" else "radius", [e["id"]], (c[0] + 0.7 * r, c[1] + 0.7 * r))
    _centered(t, sk, at, lines, rounds)
    big = max((math.dist(at[ln["a"]], at[ln["b"]]) for ln in lines), default=0.0)
    out = 0.08 * big
    mid = [sum(p[k] for p in at.values()) / len(at) for k in (0, 1)]
    tilted = {x["id"] for x, _ in slope}
    for ln in sorted(lines, key=lambda x: (x["id"] in tilted, -math.dist(at[x["a"]], at[x["b"]]))):      # lo recto antes: lo inclinado sale solo, y así se puede cambiar cualquiera
        a, b = at[ln["a"]], at[ln["b"]]
        m, d = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), math.dist(a, b)
        n = (-(b[1] - a[1]) / d, (b[0] - a[0]) / d)
        s = 1 if (m[0] - mid[0]) * n[0] + (m[1] - mid[1]) * n[1] >= 0 else -1      # la cota, por fuera
        t.dim("linear", [ln["id"]], (m[0] + s * out * n[0], m[1] + s * out * n[1]))
    for ln, _d in slope:
        near = next((x for x in lines if x is not ln and {x["a"], x["b"]} & {ln["a"], ln["b"]} and x["id"] not in tilted), None)
        if near is not None:
            t.dim("angle", [near["id"], ln["id"]], at[next(iter({near["a"], near["b"]} & {ln["a"], ln["b"]}))])
    for i, p in sorted(at.items(), key=lambda x: math.dist(x[1], at[first])):      # lo que quede suelto, a su distancia del primero
        if not t.dof:
            break
        if i == first:
            continue
        for kind, line, c in (("horizontal", "vertical", 0), ("vertical", "horizontal", 1)):
            if abs(p[c] - at[first][c]) < SAME:
                t.tie(line, first, i)
            else:
                t.dim(kind, [first, i], ((p[0] + at[first][0]) / 2, (p[1] + at[first][1]) / 2))
    return sk


def _tangents(t: _Try, at: dict, lines: list, rounds: list) -> None:
    """Donde una recta entra en un arco, o un arco en otro, sin canto."""
    arcs = [e for e in rounds if e["type"] == "arc"]
    for k, e in enumerate(arcs):
        c = at[e["c"]]
        for p in (e["s"], e["e"]):
            v = at[p][0] - c[0], at[p][1] - c[1]
            r = math.hypot(*v)
            for ln in lines:
                if p in (ln["a"], ln["b"]):
                    a, b = at[ln["a"]], at[ln["b"]]
                    if abs(v[0] * (b[0] - a[0]) + v[1] * (b[1] - a[1])) < 1e-6 * r * math.dist(a, b):
                        t.tie("tangent", ln["id"], e["id"])
            for o in arcs[:k]:
                if p in (o["s"], o["e"]) and o["c"] != e["c"]:
                    w = at[p][0] - at[o["c"]][0], at[p][1] - at[o["c"]][1]
                    if abs(v[0] * w[1] - v[1] * w[0]) < 1e-6 * r * math.hypot(*w):
                        t.tie("tangent", o["id"], e["id"])


def _centered(t: _Try, sk: dict, at: dict, lines: list, rounds: list) -> None:
    """Un círculo en medio de un rectángulo: con su diagonal auxiliar y el centro en la mitad."""
    ends = {p for ln in lines for p in (ln["a"], ln["b"])}
    if len(ends) < 4:
        return
    xs, ys = [at[i][0] for i in ends], [at[i][1] for i in ends]
    low, high = (min(xs), min(ys)), (max(xs), max(ys))
    a, b = (next((i for i in ends if math.dist(at[i], q) < SAME), None) for q in (low, high))
    c = (low[0] + high[0]) / 2, (low[1] + high[1]) / 2
    o = next((e["c"] for e in rounds if e["type"] == "circle" and math.dist(at[e["c"]], c) < SAME), None)
    if None in (a, b, o):
        return
    n = len(sk["entities"])
    ln = M.add_line(sk, a, b, construction=True)
    if not t.tie("midpoint", o, ln):
        del sk["entities"][n:]

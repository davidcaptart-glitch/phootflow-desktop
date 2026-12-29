"""El croquis abierto en su sitio, sin Qt (D-507, D-508): tirar de una línea, un punto o un círculo, escribir su medida, y poner o quitar restricciones y
cotas. La cuenta la hace `forms.solve`; aquí se decide **qué cede**: al tirar, lo demás se queda quieto y cambia la cota que lo sujetaba.

`look(sk, valores)` → (croquis resuelto, `Report`): `free` y `loose` son los puntos y las curvas que todavía se mueven.
`Drag(pieza, croquis, entidad, comunes)`: `to(…)` y `typed(…)` devuelven siempre un `Got` calculado desde lo de antes de tirar, así que volver al sitio lo deja
igual. Si no cabe, `Got.why` lo dice y `Got.sk` es lo último que cabía. Nada cambia hasta que quien llama lo guarda (`put`).
"""
from __future__ import annotations

import copy
import itertools
import math
from dataclasses import dataclass, field

from sketch2d import edit as ED
from sketch2d import geom as GE
from sketch2d import model as M

from . import doc as D
from . import gestures as G
from . import params as PA
from . import sketch_curves as SC
from . import solve as SO

ROUND = ("circle", "arc")
FREE = ("point", "bspline")                                    # van a donde se llevan; lo demás, en una dirección
KINDS = {"horizontal": "Horizontal", "vertical": "Vertical", "parallel": "Paralela", "perpendicular": "Perpendicular", "tangent": "Tangente", "equal": "Igual",
         "midpoint": "Punto medio", "concentric": "Concéntrica", "symmetric": "Simétrica", "fixed": "Fija", "coincident": "Coincidente", "point_on": "Sobre la línea"}
NEED = {"horizontal": "una línea, o dos puntos", "vertical": "una línea, o dos puntos", "parallel": "dos líneas", "perpendicular": "dos líneas",
        "tangent": "una línea y un círculo o un arco, o dos de estos", "equal": "dos líneas, o dos círculos", "midpoint": "un punto y una línea",
        "concentric": "dos círculos o arcos", "symmetric": "dos puntos y la línea que hace de espejo", "fixed": "un punto, una línea o un círculo",
        "coincident": "dos puntos", "point_on": "un punto y una línea o un círculo"}
MANY = 40                                                      # cotas que se prueban, las más cercanas; en un croquis muy grande, menos


class SketchError(ValueError):
    pass


def look(sk: dict, values: dict | None = None) -> tuple[dict, SO.Report]:
    return SO.solve(sk, values or {})


def measure(sk: dict, d: dict) -> float | None:
    """Lo que mide una cota; también la separación entre dos líneas, o entre un punto y una línea."""
    E = [M.get(sk, i) for i in d["of"]]
    if d["type"] == "axis":
        return SC.axis_of(E[0], d["dir"])
    if d["type"] == "linear" and len(E) == 2 and any(e["type"] == "line" for e in E):
        a, ln = (E[0], E[1]) if E[1]["type"] == "line" else (E[1], E[0])
        p, (q, r) = M.xy(sk, a["id"] if a["type"] == "point" else a["a"]), _ends(sk, ln)
        return abs((r[0] - q[0]) * (p[1] - q[1]) - (r[1] - q[1]) * (p[0] - q[0])) / max(math.dist(q, r), 1e-12)
    return M.measure(sk, d)


def name_of(sk: dict, d: dict) -> str:
    """Cómo se llama una cota."""
    if d["type"] in ("diameter", "radius", "angle"):
        return {"diameter": "Diámetro", "radius": "Radio", "angle": "Ángulo"}[d["type"]]
    e = M.get(sk, d["of"][0])
    if d["type"] == "axis":
        return "Eje mayor" if SC.axis_of(e, d["dir"]) >= 2 * math.hypot(*e["major"]) - 1e-9 else "Eje menor"
    if len(d["of"]) == 1 and e["type"] == "line":
        (x0, y0), (x1, y1) = _ends(sk, e)
        return "Ancho" if abs(y1 - y0) < 1e-9 else "Alto" if abs(x1 - x0) < 1e-9 else "Largo"
    return "Distancia"


def _ends(sk: dict, ln: dict):
    return M.xy(sk, ln["a"]), M.xy(sk, ln["b"])


def points_of(e: dict) -> list[str]:
    return [e["id"]] if e["type"] == "point" else [e[k] for k in M.POINT_REFS.get(e["type"], ()) if e.get(k)]


def held(sk: dict) -> set[str]:
    """Los puntos que lleva puesta una «Fija»."""
    return {p for c in sk["constraints"] if c["type"] == "fixed" for i in c["of"] for p in points_of(M.get(sk, i))}


def near(sk: dict, eid: str) -> dict:
    """El trozo del croquis que tiene que ver con `eid`: lo unido por un punto, una restricción, una cota o por tocarse. Lo demás no se mueve con él."""
    sets = [{e["id"], *points_of(e)} for e in sk["entities"] if e["type"] != "point"]
    sets += [set(c["of"]) for c in sk["constraints"]] + [set(d["of"]) for d in sk["dims"] if d.get("driving")]
    sets += [{a, b} for a, _j, b, _k, _s in SC.links(sk)]
    tips = [(e["id"], t[0]) for e in sk["entities"] if e["type"] in SC.WHOLE for t in SC.ends(sk, e)]
    sets += [{i, e["id"]} for i, p in tips for e in sk["entities"] if e["type"] == "point" and SC._near(p, e["p"])]
    of: dict[str, list] = {}
    for s in sets:
        for i in s:
            of.setdefault(i, []).append(s)
    have, edge = {eid}, [eid]
    while edge:
        for s in of.pop(edge.pop(), ()):
            new = s - have
            have |= new
            edge += new
    return {**sk, "entities": [e for e in sk["entities"] if e["id"] in have], "constraints": [c for c in sk["constraints"] if have & set(c["of"])],
            "dims": [d for d in sk["dims"] if have.issuperset(d["of"])]}


def touched(was: dict, now: dict) -> set[str]:
    """Lo que ha cambiado de sitio o de forma de `was` a lo que ha dado `Drag`: puntos, curvas y cotas."""
    out = {b["id"] for a, b in zip(was["entities"], now["entities"]) if a is not b}
    out |= {e["id"] for e in now["entities"] if e["type"] != "point" and not out.isdisjoint(points_of(e))}
    curves = {e["id"]: e for e in now["entities"]}
    return out | {d["id"] for d in now["dims"] if any(i in out or not out.isdisjoint(points_of(curves[i])) for i in d["of"])}


# ---------------------------------------------------------------------------------------------- tirar
@dataclass
class Got:
    sk: dict
    params: dict
    value: float | None = None                                 # lo que mide ahora lo que se cambia
    pre: str = ""                                              # «Ø », «R »
    dims: list = field(default_factory=list)                   # las cotas que han cambiado
    why: str = ""


class _Pulled(SO._System):
    """El croquis con unas metas de más: dónde se quiere poner lo que se arrastra."""

    def __init__(self, sk, values, goals):
        super().__init__(sk, values)
        for vars_, fn, target in goals(self):
            self.eqs.append(SO._Eq("tirar", vars_, lambda *a, fn=fn, target=target: fn(*a) - target))


class Drag:
    def __init__(self, part: dict, fid: str, eid: str, common: dict | None = None, at=None):
        """`at` = dónde se coge (mm del croquis): en una elipse dice el eje y en una curva libre, el punto."""
        f = D.get(part, fid)
        self.params, self.common = part["params"], common or {}
        self.values = D.values(part, common)
        self.full, rep = look(f["sketch"], self.values)
        if not rep.ok:
            raise SketchError(rep.message)
        self.sk = near(self.full, eid)                         # la cuenta, solo con lo que tiene que ver con ello
        self.e = e = M.get(self.sk, eid)
        self.eid, self.kind = eid, e["type"]
        if self.kind not in ("line", "point") and any(c["type"] == "fixed" and eid in c["of"] for c in self.sk["constraints"]):
            raise SketchError("Está fija: quítale antes la restricción «Fija»")
        self.links = SC.links(self.sk)
        self.grip, self.tied = None, []
        if self.kind in SC.GRIPS:
            try:
                self.grip = SC.GRIPS[self.kind](self.sk, e, at)
            except SC.Stuck as err:
                raise SketchError(str(err)) from None
        if self.kind == "ellipse":                             # los puntos de lo que toca sus extremos: van con ella
            tips = SC.ends(self.sk, e)
            self.tied = [(q["id"], k) for q in self.sk["entities"] if q["type"] == "point" for k, t in enumerate(tips) if SC._near(q["p"], t[0])]
        self.n = (0.0, 0.0)
        if self.kind == "line":
            a, b = _ends(self.sk, e)
            L = math.dist(a, b)
            self.n = (-(b[1] - a[1]) / L, (b[0] - a[0]) / L)
        self.mode, self.modes = "", [""]
        if self.kind == "arc":
            c, r = M.xy(self.sk, e["c"]), M.radius(self.sk, e)
            q = at if at is not None and math.dist(at, c) > 1e-6 else GE.curve(self.sk, e).point(0.5)
            self.n = tuple((q[i] - c[i]) / math.dist(q, c) for i in (0, 1))      # hacia fuera, por donde se coge
            self.hand = tuple(c[i] + r * self.n[i] for i in (0, 1))
            joined = any(i in (e["s"], e["e"]) for o in self.sk["entities"] if o["id"] != eid for i in points_of(o) if o["type"] != "point")
            self.modes = ["ends", "center", "rest", ""] if joined else ["center", "ends", "rest", ""]
        self.only = None                                       # un punto que solo se mueve en horizontal (0) o en vertical (1)
        self.release, self.rate = self._choose()
        if self.kind == "arc":                                 # el final de una ranura: conserva el radio y corre con ella
            h = 1e-3 * M.radius(self.sk, e)
            got, c = self._solve(h, self.release), M.xy(self.sk, e["c"])
            v = tuple(q - w for q, w in zip(M.xy(got, e["c"]), c)) if got else (0.0, 0.0)
            if got and math.hypot(*v) > 0.1 * h and all(abs(x - y - w) < 1e-3 * h for q in (e["s"], e["e"]) for x, y, w in zip(M.xy(got, q), M.xy(self.sk, q), v)):
                k = math.copysign(math.hypot(*v), v[0] * self.n[0] + v[1] * self.n[1])
                self.mode, self.n = "slide", (v[0] / k, v[1] / k)
                self.rate = {i: self._rates(i, h) for i in self.release}
        self.last = Got(self.full, self.params)
        self.lead = self._lead()
        self.last = self._done(self.sk, self.params)

    # --- lo que se mueve
    def _goals(self, t):
        """Las metas para haber tirado `t`: mm por la normal (línea), de radio (círculo y arco) o [x, y] (punto)."""
        sk, e, k = self.sk, self.e, self.kind
        tips = []
        if self.tied:
            tips = SC.ends(sk, self._bent(t))

        def go(s):
            if self.grip:
                return [([s.idx[(q, i)]], lambda v: v, tips[j][0][i]) for q, j in self.tied for i in (0, 1)]
            if k == "point":
                p = e["p"]
                return [([s.idx[(self.eid, i)]], lambda v: v, p[i] + t[i]) for i in (0, 1) if self.only in (None, i)]
            if k == "line":
                (nx, ny), out = self.n, []
                for q in (e["a"], e["b"]):
                    x, y = M.xy(sk, q)
                    out.append((s.p(q), lambda a, b: a * nx + b * ny, x * nx + y * ny + t))
                return out
            c, rv, rf = s.round_(e)
            if k == "circle":
                return [(rv, rf, M.radius(sk, e) + t)]
            if self.mode == "slide":
                still = [([s.idx[(q["id"], i)]], lambda v: v, q["p"][i]) for q in sk["entities"] if q["type"] == "point" and q["id"] not in points_of(e) for i in (0, 1)]
                return [([c[i]], lambda v: v, M.xy(sk, e["c"])[i] + t * self.n[i]) for i in (0, 1)] + still
            x, y = (self.hand[i] + t * self.n[i] for i in (0, 1))      # el arco pasa por donde se lleva; lo demás, quieto mientras se pueda
            loose = {"ends": (e["c"],), "center": (e["s"], e["e"]), "rest": points_of(e)}.get(self.mode)
            rest = [([s.idx[(q["id"], i)]], lambda v: v, q["p"][i]) for q in sk["entities"] if loose and q["type"] == "point" and q["id"] not in loose for i in (0, 1)]
            return [(c + rv, lambda a, b, *r: SO._len(x - a, y - b) - rf(*r), 0.0)] + rest
        return go

    def _bent(self, t) -> dict:
        """La elipse o la curva libre, tirada `t`."""
        e = copy.deepcopy(self.e)
        self.grip.put(e, t)
        return e

    def pulled(self, a, p):
        """Lo que se ha tirado al llevar el ratón de `a` a `p`."""
        if self.grip:
            return self.grip.pulled(a, p)
        if self.kind == "point":
            return p[0] - a[0], p[1] - a[1]
        if self.kind in ("line", "arc"):
            return (p[0] - a[0]) * self.n[0] + (p[1] - a[1]) * self.n[1]
        c = M.xy(self.sk, self.e["c"])
        return math.dist(p, c) - math.dist(a, c)

    def _solve(self, t, release) -> dict | None:
        """El croquis tirado `t`, con esas cotas sueltas; None si algo lo impide."""
        self.no = ""
        mine = {*points_of(self.e), *(q for q, _k in self.tied)} if self.kind not in ("circle", "ellipse") or self.tied else set()
        base = {**self.sk, "dims": [d for d in self.sk["dims"] if d.get("driving") and d["id"] not in release],
                "constraints": [c for c in self.sk["constraints"] if not (c["type"] == "fixed" and any(p in mine or i == self.eid for i in c["of"] for p in
                                                                                                    points_of(M.get(self.sk, i))))]}
        try:
            n, x, done = 1, None, False
            if self.kind == "arc" and self.mode != "slide":    # por pasos: de un salto podría acabar en el arco del otro lado
                n = min(12, math.ceil(abs(t) / (0.4 * M.radius(self.sk, self.e))) or 1)
            for i in range(1, n + 1):
                s = _Pulled(base, self.values, self._goals(t if n == 1 else t * i / n))
                x, done, _it, _J, _r = s.newton(s.x if x is None else x, 1.0)
                if not done:
                    break
                if self.kind == "arc" and self.mode != "slide":
                    c = [x[j] for j in s.p(self.e["c"])]
                    if sum((self.hand[j] + t * i / n * self.n[j] - c[j]) * self.n[j] for j in (0, 1)) < 1e-3:
                        self.no = "El arco se quedaría sin radio" if math.dist(c, [x[j] for j in s.p(self.e["s"])]) < 0.5 * M.radius(self.sk, self.e) else "El arco ya no cabe ahí"
                        return None
            bent = self._bent(t) if self.grip else None
        except SC.Stuck as err:
            self.no = str(err)
            return None
        except (PA.ParamError, ZeroDivisionError, FloatingPointError):
            return None
        if not done:
            return None
        out = copy.deepcopy(self.sk)
        for e in out["entities"]:
            if e["type"] == "point":
                i, j = s.p(e["id"])
                e["p"] = [float(x[i]), float(x[j])]
            elif e["type"] == "circle":
                e["r"] = float(x[s.idx[(e["id"], "r")]])
        SC.follow(self.sk, out)
        if bent:
            M.get(out, self.eid).update(bent)
        return out

    def _choose(self) -> tuple[list[str], dict]:
        """Qué cotas ceden: las menos, y las que dejan más quieto lo demás."""
        size = max((abs(v) for e in self.sk["entities"] if e["type"] == "point" for v in e["p"]), default=1.0)
        size = max(size, *(e["r"] for e in self.sk["entities"] if e["type"] == "circle"), 1.0)
        h = 1e-3 * size
        dims = self._near()
        tests = [[]] + [[d] for d in dims] + ([list(p) for p in itertools.combinations(dims[:12], 2)] if self.kind in ("point", "arc") else [])
        if self.kind == "arc":                                 # una esquina redondeada: su radio y lo que miden los dos lados que recorta
            tests += [list(p) for p in itertools.combinations(dims[:5], 3)]
        mine = {*points_of(self.e), *(q for q, _k in self.tied)}
        for only in (None, 0, 1) if self.kind == "point" else [None] * len(self.modes):
            if self.kind != "point":
                self.mode = self.modes.pop(0)
            self.only, best = only, None
            for S in tests:
                if best and best[0] <= 1e-9 + 1e-3 * len(S):
                    break
                t = (h, 0.618 * h) if self.kind in FREE else h
                got = self._solve(t, S)
                if got is None:
                    continue
                far = sum(math.dist(M.xy(got, e["id"]), e["p"]) for e in self.sk["entities"] if e["type"] == "point" and e["id"] not in mine) / h
                far += sum(abs(M.get(got, e["id"])["r"] - e["r"]) for e in self.sk["entities"] if e["type"] == "circle" and e["id"] != self.eid) / h
                cost = far + 1e-3 * len(S)
                if best is None or cost < best[0] - 1e-9:
                    best = (cost, S, got)
            if best:
                return best[1], {i: self._rates(i, h) for i in best[1]}
        raise SketchError("Eso está sujeto por sus restricciones: quita antes una")

    def _near(self) -> list[str]:
        """Las cotas que podrían ceder, de la más cercana a lo que se arrastra a la más lejana."""
        far, edge, k = {}, {self.eid, *points_of(self.e)}, 0
        while edge:
            far.update(dict.fromkeys(edge, k))
            k += 1
            edge = {q for e in self.sk["entities"] if e["type"] != "point" and (e["id"] in edge or edge & set(points_of(e))) for q in (e["id"], *points_of(e))} - set(far)
        dims = [d for d in self.sk["dims"] if d.get("driving") and d["type"] in SO.DIMS]
        dims.sort(key=lambda d: min(far.get(i, k) for i in d["of"]))
        return [d["id"] for d in dims[:max(6, min(MANY, 6000 // len(self.sk["entities"])))]]

    def _rates(self, did: str, h: float) -> tuple:
        """Cuánto cambia esa cota por mm tirado (para un punto, por mm en x y en y)."""
        d, S = next(d for d in self.sk["dims"] if d["id"] == did), self.release if hasattr(self, "release") else None
        out = []
        for t in (((h, 0.0), (0.0, h)) if self.kind == "point" else (h,)):
            got = self._solve(t, S if S is not None else [x["id"] for x in self.sk["dims"]] if self.kind == "point" else [did])
            out.append((measure(got, d) - measure(self.sk, d)) / h if got else 0.0)
        return tuple(out)

    def _lead(self) -> dict | None:
        """La medida que se enseña y se escribe: la cota que cede o, si no hay ninguna, el largo de la línea de al lado, que aún no la tiene."""
        if self.grip:
            return self.grip.lead
        if self.kind == "arc" and not any(d["id"] in self.release and d["type"] in ("radius", "diameter") for d in self.sk["dims"]):
            h = 1e-3 * max(1.0, M.radius(self.sk, self.e))
            got = self._solve(h, self.release)
            if not self.release or got and abs(M.radius(got, self.e) - M.radius(self.sk, self.e)) > 0.05 * h:
                return {"type": "radius", "of": [self.eid]}
        if self.release:
            return next(d for d in self.sk["dims"] if d["id"] == self.release[0])
        if self.kind in ROUND:
            return {"type": "diameter" if self.kind == "circle" else "radius", "of": [self.eid]}
        if self.kind == "line":
            best = None
            for e in self.sk["entities"]:
                if e["type"] == "line" and e["id"] != self.eid and {e["a"], e["b"]} & {self.e["a"], self.e["b"]} and not e.get("construction"):
                    a, b = _ends(self.sk, e)
                    k = abs((b[0] - a[0]) * self.n[0] + (b[1] - a[1]) * self.n[1]) / max(math.dist(a, b), 1e-12)
                    if k > 0.5 and (best is None or k > best[0] + 1e-9):
                        best = (k, e["id"])
            if best and not any(d.get("driving") and d["of"] == [best[1]] for d in self.sk["dims"]):
                return {"type": "linear", "of": [best[1]]}
        lines = [e for e in self.sk["entities"] if e["type"] == "line" and self.eid in (e["a"], e["b"])]
        return {"type": "linear", "of": [lines[0]["id"]]} if self.kind == "point" and len(lines) == 1 else None

    @property
    def pre(self) -> str:
        return {"diameter": "Ø ", "radius": "R "}.get((self.lead or {}).get("type"), "")

    def _slope(self) -> float:
        """Cuánto cambia la medida por mm tirado, para una línea o un círculo."""
        if self.release and not self.grip:
            return self.rate[self.release[0]][0]
        h = 1e-3 * max(1.0, self.measure0 or 1.0)
        got = self._solve(h, self.release)
        return (measure(got, self.lead) - self.measure0) / h if got and self.lead else 0.0

    @property
    def measure0(self) -> float | None:
        return measure(self.sk, self.lead) if self.lead else None

    # --- tirar y escribir
    def to(self, t, step: float = 0.0) -> Got:
        """Tirar `t`. Con `step`, lo que se redondea es la medida que cambia, no el sitio del ratón."""
        got = self._to(t, step)
        if got.why and self.kind not in FREE and len(self.sk["entities"]) < 400:        # justo hasta donde cabe, aunque el ratón vaya deprisa
            why, lo, hi = got.why, self.good, t
            for _i in range(12):
                mid = (lo + hi) / 2
                lo, hi = (lo, mid) if self._broken(self._solve(mid, self.release)) else (mid, hi)
            for back in (0.0, 0.75 * step):                      # si al redondear ya no cabe, el paso de antes
                got = self._to(lo - math.copysign(back, t), step)
                if not got.why:
                    break
            got = self.last = Got(**{**got.__dict__, "why": why})
        return got

    good = 0.0

    def _to(self, t, step: float) -> Got:
        if self.kind in FREE:
            t = [float(t[0]), float(t[1])]
            if step:
                p = self.e["p"] if self.kind == "point" else self.grip.at
                for i in (0, 1):
                    m = next(((measure(self.sk, d), r[i]) for k, r in self.rate.items() if abs(r[i]) > 0.99 and abs(r[1 - i]) < 0.01
                              for d in self.sk["dims"] if d["id"] == k), None)
                    v, k = m or (p[i], 1.0)
                    t[i] = (round((v + k * t[i]) / step) * step - v) / k
        elif step and self.kind == "arc" and (self.mode not in ("ends", "slide") or self.release):      # el redondeo es de la medida, y no va a la par del ratón
            got = self._solve(t, self.release)
            back = None if self._broken(got) else self._reach(round(measure(got, self.lead) / step) * step, t)
            t = t if back is None else back
        elif step and self.kind == "arc":                      # sin medida que ceda, se redondea lo que se abomba
            t = round(t / step) * step
        elif step:
            k, v = self._slope() if self.lead else 0.0, self.measure0
            t = (round((v + k * t) / step) * step - v) / k if abs(k) > 1e-3 else round(t / step) * step
        return self._at(t)

    def _reach(self, number: float, t: float) -> float | None:
        """Cuánto hay que tirar, cerca de `t`, para que la medida sea esa."""
        def off(x):
            got = self._solve(x, self.release)
            return None if got is None else measure(got, self.lead) - number
        a, fa = t, off(t)
        b = t + 1e-3 * max(1.0, abs(self.measure0))
        for _i in range(20):
            fb = off(b)
            if fa is None or fb is None or abs(fb) < 1e-9:
                return b if fb is not None else None
            if abs(fb - fa) < 1e-13:
                return None
            a, b, fa = b, b - fb * (b - a) / (fb - fa), fb
        return None

    def _at(self, t, exact=None) -> Got:
        got = self._solve(t, self.release)
        why = self._broken(got)
        if why:
            self.last = Got(**{**self.last.__dict__, "why": why})
            return self.last
        try:
            self.last = self._done(got, self.params, exact)
            self.good = t
        except (SketchError, PA.ParamError) as e:
            self.last = Got(**{**self.last.__dict__, "why": str(e)})
        return self.last

    def _broken(self, got: dict | None) -> str:
        if got is None:
            return self.no or "No puede ir más allá: lo sujetan sus restricciones"
        off = SC.opened(got, self.links) if self.links else ""
        if off:
            return f"Se abriría el contorno: {SC.WHOLE[off]} no puede seguirlo"
        square = {i for c in got["constraints"] if c["type"] in ("horizontal", "vertical") for i in c["of"]} | ({e["id"] for e in got["entities"]} if self.kind == "line" else set())
        for e in got["entities"]:
            if e["type"] == "circle" and e["r"] < 1e-3:
                return "El círculo se quedaría sin radio"
            if e["type"] == "line":
                (a, b), (p, q) = _ends(got, e), _ends(self.sk, e)
                u, v = (b[0] - a[0], b[1] - a[1]), (q[0] - p[0], q[1] - p[1])
                if math.hypot(*u) < 1e-3 or e["id"] in square and u[0] * v[0] + u[1] * v[1] <= 0:
                    return "Un lado se quedaría sin largo"
            if e["type"] == "arc" and (M.radius(got, e) < 1e-3 or math.dist(M.xy(got, e["s"]), M.xy(got, e["e"])) < 1e-6):
                return "El arco se quedaría sin radio"
        return ""

    def _done(self, got: dict, params: dict, exact=None) -> Got:
        """Con las cotas que han cedido puestas a lo que miden. `exact` = {cota: lo escrito}."""
        out, box = copy.deepcopy(got), {"params": copy.deepcopy(params)}
        for d in out["dims"]:
            if d["id"] in self.release:
                if exact and d["id"] in exact:
                    d["value"] = exact[d["id"]]
                else:
                    now, was = G._tidy(round(measure(got, d), 6)), measure(self.sk, d)
                    if abs(now - was) > 1e-9:
                        if isinstance(d["value"], (int, float)):
                            d["value"] = now
                        else:
                            G._add_to(box, d, "value", round(now - was, 6))
        values = self.values if box["params"] == self.params else PA.resolve({**self.common, **box["params"]})
        if values is not self.values and any(not isinstance(d["value"], (int, float)) for d in self.full["dims"] if d.get("driving")):
            out = self._whole(out)                             # el parámetro puede mover también otras cosas del croquis
        out, rep = look(out, values)
        if not rep.ok:
            raise SketchError(rep.message)
        out = self._whole(out)
        return Got(out, box["params"], G._tidy(round(measure(out, self.lead), 6)) if self.lead else None, self.pre, list(self.release))

    def _whole(self, sub: dict) -> dict:
        """El croquis entero con ese trozo cambiado. Lo que no se ha movido es lo mismo de antes, no una copia (`touched`)."""
        new = {q["id"]: q for k in ("entities", "dims") for q in sub[k]}

        def same(a, b):
            if a["type"] == b["type"] == "point":
                return abs(a["p"][0] - b["p"][0]) < 1e-9 > abs(a["p"][1] - b["p"][1])
            return a == b
        out = {**self.full, "next": max(sub["next"], self.full["next"])} if "next" in self.full else dict(self.full)
        out["entities"] = [new[q["id"]] if q["id"] in new and not same(new[q["id"]], q) else q for q in self.full["entities"]]
        out["dims"] = [new.get(q["id"], q) for q in self.full["dims"]] + [q for q in sub["dims"] if not any(q["id"] == d["id"] for d in self.full["dims"])]
        out["dims"] = [q if q.get("driving") or q["id"] in new else {**q, "value": M.measure(out, q)} for q in out["dims"]]
        return out

    def typed(self, value, number: float) -> Got:
        """La medida escrita, exacta: cambia la cota que cede o, si no había ninguna, la pone. `value` = lo que se guarda (un número o una cuenta)."""
        if not self.lead:
            raise SketchError("Eso no tiene una medida que escribir")
        if not number > 0:
            raise SketchError("La medida tiene que ser mayor que cero")
        if self.grip:                                          # no hay cotas de elipse: el eje se pone, pero no queda sujeto
            got = self._at((number - self.measure0) / self._slope())
            if got.why:
                raise SketchError(got.why)
            return got
        if self.kind == "arc" and self.release:
            t = self._reach(number, 0.0)
            if t is None:
                raise SketchError("Con esa medida no cabe: lo sujetan sus restricciones")
            got = self._at(t, {self.lead.get("id"): value})
            if got.why:
                raise SketchError(got.why)
            if "id" not in self.lead:
                M.add_dim(got.sk, "radius", [self.eid], value=value, driving=True)
            return got
        d = {k: v for k, v in self.lead.items()}
        if self.release:
            base, dims = self.sk, [{**x, "value": value} if x["id"] == d["id"] else x for x in self.sk["dims"]]
            if self.kind == "line" or self.kind in ROUND:
                k = self._slope()
                got = self._solve((number - self.measure0) / k, self.release) if abs(k) > 1e-6 else None
                base = got or base
            new = {**copy.deepcopy(base), "dims": copy.deepcopy(dims)}
        else:
            k = self._slope() if self.kind != "point" else 0.0
            new = copy.deepcopy(self._solve((number - self.measure0) / k, []) or self.sk) if abs(k) > 1e-6 else copy.deepcopy(self.sk)
            M.add_dim(new, d["type"], d["of"], value=value, driving=True)
        out, rep = look(new, self.values)
        if not rep.ok:
            raise SketchError(rep.message)
        why = self._broken(out)
        if why:
            raise SketchError(why)
        return Got(self._whole(out), copy.deepcopy(self.params), number, self.pre, [d.get("id") or new["dims"][-1]["id"]])


def put(part: dict, fid: str, sk: dict, params: dict | None = None) -> None:
    """Guarda el croquis cambiado en la receta (y los parámetros, si la medida era uno)."""
    D.get(part, fid)["sketch"] = copy.deepcopy(sk)
    if params is not None:
        part["params"] = copy.deepcopy(params)


# ---------------------------------------------------------------------------------------------- dibujar dentro
def merge(sk: dict, new: dict, aux: bool = False) -> tuple[dict, list[str]]:
    """Lo que se acaba de dibujar, dentro del croquis abierto: un punto que cae en uno que ya estaba es ese mismo. → (croquis, lo añadido)."""
    out, ids, shared = copy.deepcopy(sk), {}, set()
    here = [e for e in out["entities"] if e["type"] == "point"]
    for e in new["entities"]:
        old = next((h for h in here if math.dist(h["p"], e["p"]) < 1e-6), None) if e["type"] == "point" else None
        if old:
            ids[e["id"]] = old["id"]
            shared.add(e["id"])
            continue
        k = ids[e["id"]] = M.new_id(out)
        row = {**copy.deepcopy(e), "id": k, **{r: ids[e[r]] for r in M.POINT_REFS.get(e["type"], ()) if e.get(r)}}
        if aux:
            row["construction"] = True
        out["entities"].append(row)
    for key, letter in (("constraints", "c"), ("dims", "d")):
        for c in new[key]:
            if c["type"] == "fixed" and shared:                  # ya está sujeto a lo de antes
                continue
            out[key].append({**copy.deepcopy(c), "id": M.new_id(out, letter), "of": [ids[i] for i in c["of"]]})
    return out, [ids[e["id"]] for e in new["entities"] if e["id"] not in shared]


# ---------------------------------------------------------------------------------------------- restricciones, cotas y retoques
def _checked(sk: dict, values: dict, new: str = "") -> dict:
    out, rep = look(sk, values)
    if not rep.ok:
        raise SketchError("No se puede a la vez que lo que ya hay: quita antes otra restricción o una medida" if rep.conflict else rep.message)
    if any(e["type"] == "line" and math.dist(*_ends(out, e)) < 1e-3 or e["type"] == "circle" and e["r"] < 1e-3 for e in out["entities"]):
        raise SketchError("No se puede a la vez que lo que ya hay: algo se quedaría sin tamaño. Quita antes otra restricción")
    if new and new in rep.redundant:
        raise SketchError("No hace falta: ya se cumple con las que hay")
    return out


def constrain(sk: dict, kind: str, ids: list[str], values: dict | None = None) -> dict:
    """Pone una restricción a lo elegido, o dice por qué no."""
    E = [M.get(sk, i) for i in ids]
    T = [e["type"] for e in E]
    ln, pt, rd = ([e["id"] for e in E if e["type"] in k] for k in (("line",), ("point",), ROUND))
    of = []
    if kind in ("horizontal", "vertical"):
        of = [[i] for i in ln] if ln and not pt else [pt] if len(pt) == 2 and not ln else []
    elif kind in ("parallel", "perpendicular"):
        of = [[ln[0], i] for i in ln[1:]] if len(ln) == len(E) else []
    elif kind == "tangent":
        of = [[ln[0], i] for i in rd] if len(ln) == 1 and rd and not pt else [rd] if len(rd) == 2 and len(E) == 2 else []
    elif kind == "equal":
        same = ln if len(ln) == len(E) else rd if len(rd) == len(E) else []
        of = [[same[0], i] for i in same[1:]] if same else []
    elif kind == "midpoint" and len(pt) == len(ln) == 1 and len(E) == 2 or kind == "point_on" and len(pt) == 1 and len(E) == 2 and (ln or rd):
        of = [[pt[0], (ln or rd)[0]]]
    elif kind == "concentric":
        of = [[rd[0], i] for i in rd[1:] + pt] if rd and not ln else []
    elif kind == "symmetric" and len(pt) == 2 and len(ln) == 1 and len(E) == 3:
        of = [[*pt, ln[0]]]
    elif kind == "coincident" and T == ["point", "point"]:
        of = [ids]
    elif kind == "fixed":
        of = [[i] for i in ids]
    if not of:
        raise SketchError(f"{KINDS[kind]}: elige antes {NEED[kind]}")
    out = copy.deepcopy(sk)
    for o in of:
        if any(c["type"] == kind and set(c["of"]) == set(o) for c in out["constraints"]):
            raise SketchError("Eso ya lo tiene")
        cid = M.add_constraint(out, kind, o)
        out = _checked(out, values or {}, "" if kind == "fixed" else cid)
    return out


def dimension(sk: dict, ids: list[str], values: dict | None = None, value=None) -> tuple[dict, str]:
    """Pone una cota a lo elegido, con lo que mide ahora (o `value`). → (croquis, cota)."""
    E = [M.get(sk, i) for i in ids]
    T = sorted(e["type"] for e in E)
    of = [e["c"] if e["type"] in ROUND and len(E) == 2 else e["id"] for e in E]
    kind = "linear" if T == ["line"] or len(E) == 2 and all(t in ("line", "point", *ROUND) for t in T) else {"circle": "diameter", "arc": "radius"}.get(T[0]) if len(T) == 1 else None
    if T in (["ellipse"], ["bspline"]):
        raise SketchError("A una elipse no se le puede poner cota: tira de ella, o elígela y escribe su eje" if T == ["ellipse"] else "A una curva libre no se le puede poner cota: tira de ella")
    if kind is None:
        raise SketchError("Cota: elige antes una línea, un círculo, un arco o dos cosas entre las que medir")
    if T == ["line", "line"]:
        (a, b), (c, d) = _ends(sk, E[0]), _ends(sk, E[1])
        if abs((b[0] - a[0]) * (d[1] - c[1]) - (b[1] - a[1]) * (d[0] - c[0])) > 1e-6 * math.dist(a, b) * math.dist(c, d):
            raise SketchError("Entre dos líneas que no son paralelas no hay una distancia")
    if any(d.get("driving") and set(d["of"]) == set(of) for d in sk["dims"]):
        raise SketchError("Eso ya tiene su cota: púlsala para cambiarla")
    out = copy.deepcopy(sk)
    now = measure(out, {"type": kind, "of": of})
    if not now or now < 1e-6:
        raise SketchError("Ahí no hay distancia que acotar")
    did = M.add_dim(out, kind, of, value=G._tidy(round(now, 6)) if value is None else value, driving=True)
    return _checked(out, values or {}, did), did


def set_dim(sk: dict, did: str, value, values: dict | None = None) -> dict:
    out = copy.deepcopy(sk)
    next(d for d in out["dims"] if d["id"] == did)["value"] = value
    return _checked(out, values or {})


def remove(sk: dict, ids) -> dict:
    """Quita líneas, puntos sueltos, cotas o restricciones. Lo que se apoyaba en una línea quitada se va con ella."""
    out, rep = copy.deepcopy(sk), ED._report()
    for i in ids:
        for k in ("constraints", "dims"):
            out[k] = [c for c in out[k] if c["id"] != i]
        e = next((e for e in out["entities"] if e["id"] == i), None)
        if e is None:
            continue
        if e["type"] == "point" and M.users(out, i):
            raise SketchError("Ese punto es de una línea: borra la línea")
        ED._remove(out, i, rep)
    for k in ("constraints", "dims"):                            # las de un punto que se ha ido con su línea
        have = {e["id"] for e in out["entities"]}
        out[k] = [c for c in out[k] if set(c["of"]) <= have]
    return out


def _after(sk: dict, out: dict, values: dict) -> tuple[dict, int]:
    """Tras recortar o redondear, las cotas dicen lo que mide ahora cada cosa: la forma no se mueve. → (croquis, cuántas ataduras se han ido)."""
    have = {e["id"] for e in out["entities"]}
    for k in ("constraints", "dims"):
        out[k] = [c for c in out[k] if set(c["of"]) <= have]
    for d in out["dims"]:
        now = measure(out, d) if d.get("driving") else None
        if now is not None and abs(now - PA.number(d["value"], values)) > 1e-7:
            d["value"] = G._tidy(round(now, 6))
    if held(sk) and not held(out):                               # se ha ido el punto que lo sujetaba: otro de los que había
        old = {e["id"] for e in sk["entities"]}
        p = next((p for e in out["entities"] if e["type"] == "line" for p in points_of(e) if p in old), None) or next((p for e in out["entities"] for p in points_of(e)), None)
        if p:
            M.add_constraint(out, "fixed", [p])
    gone = sum(len(sk[k]) for k in ("constraints", "dims")) - sum(len([c for c in out[k] if any(c["id"] == x["id"] for x in sk[k])]) for k in ("constraints", "dims"))
    fixed, rep = look(out, values)
    if not rep.ok:
        raise SketchError(rep.message)
    return fixed, gone


def trim(sk: dict, eid: str, at, values: dict | None = None) -> tuple[dict, int]:
    try:
        return _after(sk, ED.trim(sk, eid, at)[0], values or {})
    except ED.EditError as e:
        raise SketchError(str(e)) from None


def fillet(sk: dict, pid: str, r: float, values: dict | None = None) -> tuple[dict, int]:
    """Redondea la esquina de ese punto, con el arco tangente a los dos lados."""
    two = [i for i in M.users(sk, pid) if M.get(sk, i)["type"] == "line"]
    if len(two) != 2:
        raise SketchError("Toca una esquina donde se junten dos líneas")
    at, near = M.xy(sk, pid), []
    for i in two:
        a, b = _ends(sk, M.get(sk, i))
        q = b if math.dist(a, at) < math.dist(b, at) else a
        near.append((at[0] + (q[0] - at[0]) * 0.99, at[1] + (q[1] - at[1]) * 0.99))      # el lado que se queda
    a, b = (math.atan2(q[1] - at[1], q[0] - at[0]) for q in near)
    ang = abs((b - a + math.pi) % (2 * math.pi) - math.pi)
    most = min(math.dist(*_ends(sk, M.get(sk, i))) for i in two) * math.tan(ang / 2)
    if r >= most - 1e-9:
        raise SketchError(f"No cabe un redondeo de {G._tidy(round(r, 3)):g} mm en esa esquina: como mucho {most:.3g} mm".replace(".", ","))
    try:
        out, _rep = ED.fillet(sk, *two, r, *near)
    except ED.EditError as e:
        raise SketchError(str(e)) from None
    arc = out["entities"][-1]["id"]
    for i in two:
        M.add_constraint(out, "tangent", [i, arc])
    M.add_dim(out, "radius", [arc], value=r, driving=True)
    return _after(sk, out, values or {})

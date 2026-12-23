"""El croquis en 3D de la pieza soldada (D-292), sin Qt ni OCCT: relaciones y cotas que mandan sobre los puntos y las líneas de `forms.weld`.

Van en `weld["rules"]` = [{"id": "r9", "type": …, "of": [puntos o líneas], "value": número o {"expr"}}]:

- **Relaciones**: `fixed` (un punto en su sitio, `at`) · `axis` (una línea por X, Y o Z, `axis` 0–2) · `parallel` · `perpendicular` · `equal` (dos
  líneas) · `on` (un punto sobre una línea) · `middle` (un punto en su medio) · `plane` (puntos en un mismo plano).
- **Cotas** (`DIMS`): `length` (de una línea) · `distance` (dos puntos, o un punto y una línea) · `angle` (dos líneas, en grados). Admiten cuentas
  con parámetros.

El cálculo es el de `forms.solve` con tres coordenadas: mueve lo mínimo hasta cumplirlo todo. **Nada queda a medias**: si no se puede, los puntos
siguen donde estaban y se dice con qué choca (`clash`). Una relación que ya se deduce de las demás no se guarda. Así, lo guardado nunca se
contradice, salvo que cambie un parámetro: entonces `solved` lo dice en su informe y la pieza se queda como estaba.
"""
from __future__ import annotations

import cmath
import copy
import json
import math
from collections import OrderedDict

import numpy as np

from . import params as PA
from . import solve as S

RULES = {"fixed": "En su sitio", "axis": "Por un eje", "parallel": "Paralelas", "perpendicular": "Perpendiculares", "equal": "Iguales", "on": "Sobre la línea",
         "middle": "En el medio", "plane": "En un plano", "length": "Largo", "distance": "Distancia", "angle": "Ángulo"}
DIMS = ("length", "distance", "angle")
SHAPE = {"fixed": "p", "axis": "l", "parallel": "ll", "perpendicular": "ll", "equal": "ll", "on": "pl", "middle": "pl", "length": "l", "angle": "ll"}
MOVED = 1e-6                                                   # mm: menos no es moverse
TRY = 40                                                       # con cuántas se prueba, como mucho, para decir cuál choca


def _norm(x, y, z):
    return cmath.sqrt(x * x + y * y + z * z)


class _Space(S._System):
    """Las ecuaciones de un croquis en 3D: tres números por punto."""

    def __init__(self, w: dict, vals: dict, start: dict):
        self.w, self.values = w, vals
        self.lines = {x["id"]: x for x in w["lines"]}
        self.idx, x = {}, []
        for k in w["points"]:
            for i in range(3):
                self.idx[(k, i)] = len(x)
                x.append(float(start[k][i]))
        self.x, self.eqs = np.array(x, float), []
        for k, p in w["points"].items():                        # una coordenada escrita como cuenta manda
            for i, c in enumerate(p):
                if not isinstance(c, (int, float)):
                    self.put(k, [self.idx[(k, i)]], lambda v, c=PA.number(c, vals): v - c)
        for r in w.get("rules") or ():
            self.rule(r)

    def p(self, k) -> list[int]:
        return [self.idx[(k, i)] for i in range(3)]

    def ln(self, k) -> list[int]:
        return self.p(self.lines[k]["a"]) + self.p(self.lines[k]["b"])

    def vec(self, k) -> list[float]:
        v = self.ln(k)
        return [self._at(v[i + 3]) - self._at(v[i]) for i in range(3)]

    def rule(self, r: dict) -> None:
        kind, of, i = r["type"], r["of"], r["id"]
        val = PA.number(r["value"], self.values) if kind in DIMS else None
        if val is not None and val <= 0:
            raise PA.ParamError(f"{RULES[kind]}: tiene que ser mayor que cero")
        if kind == "fixed":
            for v, c in zip(self.p(of[0]), r["at"]):
                self.put(i, [v], lambda x, c=float(c): x - c)
        elif kind == "axis":
            v = self.ln(of[0])
            for k in range(3):
                if k != r["axis"]:
                    self.put(i, [v[k], v[k + 3]], lambda a, b: b - a)
        elif kind == "length" or kind == "distance" and of[1] not in self.lines:
            v = self.ln(of[0]) if kind == "length" else self.p(of[0]) + self.p(of[1])
            self.put(i, v, lambda a, b, c, d, e, f: _norm(d - a, e - b, f - c), val)
        elif kind == "distance":
            def off(x, y, z, a, b, c, d, e, f):
                u, q = (d - a, e - b, f - c), (x - a, y - b, z - c)
                return _norm(u[1] * q[2] - u[2] * q[1], u[2] * q[0] - u[0] * q[2], u[0] * q[1] - u[1] * q[0]) / _norm(*u)
            v = self.p(of[0]) + self.ln(of[1])
            if abs(off(*[complex(self._at(k)) for k in v])) < 1e-9:
                raise PA.ParamError("El punto está sobre la línea: no se sabe hacia qué lado separarlo")
            self.put(i, v, off, val)
        elif kind == "equal":
            self.put(i, self.ln(of[0]) + self.ln(of[1]), lambda a, b, c, d, e, f, g, h, j, k, m, n: _norm(d - a, e - b, f - c) - _norm(k - g, m - h, n - j))
        elif kind in ("perpendicular", "angle"):
            if val is not None and val >= 180:
                raise PA.ParamError("Ángulo: entre 0 y 180 grados")
            s = self.turn(*of)
            size = max(1.0, *(math.hypot(*self.vec(k)) for k in of))

            def fn(a, b, c, d, e, f, g, h, j, k, m, n):
                u, v = (d - a, e - b, f - c), (k - g, m - h, n - j)
                return s * size * (u[0] * v[0] + u[1] * v[1] + u[2] * v[2]) / (_norm(*u) * _norm(*v))
            self.put(i, self.ln(of[0]) + self.ln(of[1]), fn, None if val is None else size * math.cos(math.radians(val)))
        elif kind in ("parallel", "on"):
            u = self.vec(of[-1])
            big = max(range(3), key=lambda k: abs(u[k]))          # las tres del producto no son independientes: sobra la del eje mayor
            v = self.ln(of[1]) + (self.ln(of[0]) if kind == "parallel" else self.p(of[0]))
            for k in range(3):
                if k != big:
                    self.put(i, v, self.beside(k, kind == "on"))
        elif kind == "middle":
            v, q = self.ln(of[1]), self.p(of[0])
            for k in range(3):
                self.put(i, [q[k], v[k], v[k + 3]], lambda m, a, b: m - (a + b) / 2)
        elif kind == "plane":
            pts = [np.array([self._at(k) for k in self.p(q)]) for q in of]
            far = max(range(1, len(of)), key=lambda k: np.linalg.norm(pts[k] - pts[0]))
            wide = max(range(len(of)), key=lambda k: np.linalg.norm(np.cross(pts[k] - pts[0], pts[far] - pts[0])))
            if np.linalg.norm(np.cross(pts[wide] - pts[0], pts[far] - pts[0])) < 1e-6:
                return                                          # todos en una recta: siempre hay un plano
            base = self.p(of[0]) + self.p(of[far]) + self.p(of[wide])

            def flat(a, b, c, d, e, f, g, h, j, x, y, z):
                u, v, q = (d - a, e - b, f - c), (g - a, h - b, j - c), (x - a, y - b, z - c)
                n = u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]
                return (n[0] * q[0] + n[1] * q[1] + n[2] * q[2]) / _norm(*n)
            for k, q in enumerate(of):
                if k not in (0, far, wide):
                    self.put(i, base + self.p(q), flat)
        else:
            raise PA.ParamError(f"Relación desconocida: {kind}")

    def turn(self, a: str, b: str) -> int:
        """−1 si hay que darle la vuelta a una para que las dos salgan de su punto común: el ángulo es el que se ve entre ellas."""
        a, b = self.lines[a], self.lines[b]
        return -1 if a["a"] == b["b"] or a["b"] == b["a"] else 1

    @staticmethod
    def beside(k: int, point: bool):
        i, j = (k + 1) % 3, (k + 2) % 3

        def fn(a, b, c, d, e, f, *q):
            u = (d - a, e - b, f - c)
            v = (q[0] - a, q[1] - b, q[2] - c) if point else (q[3] - q[0], q[4] - q[1], q[5] - q[2])
            return (u[i] * v[j] - u[j] * v[i]) / _norm(*u)
        return fn


# ------------------------------------------------------------------------------------------------- resolver
def plain(w: dict, vals: dict | None = None) -> dict[str, tuple]:
    return {k: tuple(PA.number(c, vals or {}) for c in p) for k, p in w["points"].items()}


def _solve(w: dict, vals: dict, start: dict) -> tuple[dict, S.Report]:
    rep = S.Report()
    try:
        s = _Space(w, vals, start)
        x, done, J, r = S.run(s, rep) if s.eqs else (s.x, True, None, None)
    except (PA.ParamError, KeyError, ZeroDivisionError) as e:
        rep.ok, rep.message = False, str(e) if isinstance(e, PA.ParamError) else "Una relación se apoya en algo que ya no está"
        return start, rep
    Q, extra, _ = S._rank(J) if J is not None else (np.zeros((0, len(x))), [], None)
    known = {r["id"] for r in w.get("rules") or ()}
    if not done:
        rep.ok = False
        rep.conflict = [i for i in S._uniq([s.eqs[k].id for k in extra] + [s.eqs[int(k)].id for k in np.nonzero(np.abs(r) > S.TOL)[0]]) if i in known]
        rep.message = "Estas medidas no se pueden cumplir a la vez"
        return start, rep
    count: dict[str, list] = {}
    for k, q in enumerate(s.eqs):
        count.setdefault(q.id, []).append(k in extra)
    rep.redundant = [r["id"] for r in w.get("rules") or () if all(count.get(r["id"], [True]))]
    left = 1.0 - (Q * Q).sum(axis=0)
    rep.dof = len(x) - len(Q)
    rep.free = S._uniq(k[0] for k, i in s.idx.items() if left[i] > 1e-9)
    pts = {k: tuple(round(float(x[i]), 9) + 0.0 for i in s.p(k)) for k in w["points"]}
    thin = next((ln["id"] for ln in w["lines"] if math.dist(pts[ln["a"]], pts[ln["b"]]) < 1e-3), None)
    if thin:
        rep.ok, rep.message = False, "Una línea se quedaría sin largo"
        return start, rep
    return pts, rep


_MEMO: OrderedDict = OrderedDict()


def solved(w: dict, vals: dict | None = None) -> tuple[dict, S.Report]:
    """({punto: (x, y, z)}, informe). `ok` False = no se puede cumplir: los puntos son los guardados y `message` lo dice."""
    vals = vals or {}
    key = json.dumps([w["points"], w["lines"], w.get("rules"), vals], sort_keys=True)
    if key not in _MEMO:
        _MEMO[key] = _solve(w, vals, plain(w, vals))
        while len(_MEMO) > 24:
            _MEMO.popitem(last=False)
    _MEMO.move_to_end(key)
    return _MEMO[key]


def settle(w: dict, vals: dict | None = None, start: dict | None = None) -> S.Report:
    """Lleva los puntos a donde mandan las reglas (desde `start` si se da). `ValueError` si no se puede; entonces `w` no cambia."""
    if not w.get("rules"):
        if start:
            _write(w, start)
        return S.Report(dof=3 * len(w["points"]), free=list(w["points"]))
    pts, rep = _solve(w, vals or {}, start) if start else solved(w, vals)
    if not rep.ok:
        raise ValueError(rep.message)
    _write(w, pts)
    return rep


def _write(w: dict, pts: dict) -> None:
    for k, p in w["points"].items():
        w["points"][k] = [new if isinstance(old, (int, float)) else old for old, new in zip(p, pts[k])]


# ------------------------------------------------------------------------------------------------- poner y quitar
def refs(r: dict) -> list[str]:
    return r["of"]


def find(w: dict, i: str) -> dict:
    return next(r for r in w["rules"] if r["id"] == i)


def _check(w: dict, kind: str, of: list[str]) -> None:
    what = "".join("l" if any(x["id"] == i for x in w["lines"]) else "p" if i in w["points"] else "?" for i in of)
    good = what in ("pp", "pl") if kind == "distance" else len(of) >= 4 and set(what) == {"p"} if kind == "plane" else what == SHAPE.get(kind)
    if not good or len(set(of)) != len(of):
        raise ValueError(f"«{RULES.get(kind, kind)}» no se puede poner a eso")


def clash(w: dict, new: str, vals: dict, start: dict) -> list[str]:
    """Con qué otras no puede convivir `new`: basta quitar una de ellas."""
    out = []
    others = [r["id"] for r in w["rules"] if r["id"] != new]
    touch = set(find(w, new)["of"])
    others.sort(key=lambda i: not touch & set(find(w, i)["of"]))
    for i in others[:TRY]:
        if _solve({**w, "rules": [r for r in w["rules"] if r["id"] != i]}, vals, start)[1].ok:
            out.append(i)
    return sorted(out, key=lambda i: find(w, i)["type"] not in DIMS)      # las cotas, primero: es lo que se suele cambiar


class Clash(ValueError):
    """No se puede cumplir. `rules` = con las que choca."""

    def __init__(self, text: str, rules: list[str]):
        super().__init__(text)
        self.rules = rules


def add(w: dict, kind: str, of: list[str], value=None, vals: dict | None = None, quiet: bool = False, start: dict | None = None, **more) -> str:
    """Pone una regla y mueve lo que haga falta. Devuelve su id, o «» con `quiet` si no aportaba nada o no se podía. Sin `quiet`: `Clash`
    si choca con otras y `ValueError` si ya se cumple por las demás. Una cota que ya existía cambia de valor."""
    vals, of = vals or {}, list(of)
    _check(w, kind, of)
    rules = w.setdefault("rules", [])
    old = next((r for r in rules if r["type"] == kind and set(r["of"]) == set(of)), None)
    if old is not None and kind in DIMS:
        set_value(w, old["id"], value, vals, start)
        return old["id"]
    if old is not None and kind != "axis":
        if quiet:
            return ""
        raise ValueError("Ya lo tiene puesto")
    test = copy.deepcopy(w)
    if old is not None:
        test["rules"] = [r for r in test["rules"] if r["id"] != old["id"]]
    at = start or solved(w, vals)[0]
    r = {"id": f"r{w['next']}", "type": kind, "of": of, **({"value": value} if kind in DIMS else {}), **({"at": list(at[of[0]])} if kind == "fixed" else {}), **more}
    test["next"] += 1
    test["rules"].append(r)
    pts, rep = _solve(test, vals, at)
    if not rep.ok:
        if quiet:
            return ""
        raise Clash(rep.message, clash(test, r["id"], vals, at) if rep.conflict else [])
    if r["id"] in rep.redundant:
        if quiet:
            return ""
        raise ValueError("Ya se cumple con lo que hay puesto: no hace falta")
    _write(test, pts)
    w.update({k: test[k] for k in ("points", "rules", "next")})
    return r["id"]


def set_value(w: dict, i: str, value, vals: dict | None = None, start: dict | None = None) -> None:
    """Otro valor para una cota."""
    vals = vals or {}
    at = start or solved(w, vals)[0]
    test = copy.deepcopy(w)
    find(test, i)["value"] = value
    pts, rep = _solve(test, vals, at)
    if not rep.ok:
        raise Clash(rep.message, clash(test, i, vals, at) if rep.conflict else [])
    _write(test, pts)
    w.update({k: test[k] for k in ("points", "rules")})


def drop(w: dict, i: str) -> None:
    w["rules"] = [r for r in w.get("rules") or () if r["id"] != i]


def prune(w: dict) -> list[str]:
    """Quita las reglas que se apoyan en algo que ya no está."""
    have = set(w["points"]) | {x["id"] for x in w["lines"]}
    out = []
    for r in w.get("rules") or ():
        if r["type"] == "plane":
            r["of"] = [k for k in r["of"] if k in have]
        if not set(r["of"]) <= have or r["type"] == "plane" and len(r["of"]) < 4:
            out.append(r["id"])
    w["rules"] = [r for r in w.get("rules") or () if r["id"] not in out]
    return out


def split(w: dict, line: str, new: str, node: str, end: str) -> None:
    """Una línea se ha partido en `node`: su largo pasa a ser la distancia entre las puntas de siempre y el trozo nuevo sigue derecho."""
    keep = []
    for r in w.get("rules") or ():
        if line in r["of"] and r["type"] == "length":
            r = {**r, "type": "distance", "of": [next(x["a"] for x in w["lines"] if x["id"] == line), end]}
        elif line in r["of"] and r["type"] in ("equal", "middle"):
            continue
        keep.append(r)
    w["rules"] = keep
    if keep:
        add(w, "parallel", [new, line], quiet=True)


# ------------------------------------------------------------------------------------------------- lo que ya cumple
def axis_of(p, q) -> int | None:
    d = [abs(b - a) for a, b in zip(p, q)]
    k = max(range(3), key=lambda i: d[i])
    return k if d[k] > 1e-3 and all(d[i] < MOVED for i in range(3) if i != k) else None


def infer(w: dict, vals: dict | None = None, lines=None) -> int:
    """Pone solo lo que ya se cumple a la vista, sin mover nada: qué línea va por un eje, y un punto fijo si no hay ninguno. Cuántas ha puesto."""
    n, pts = 0, solved(w, vals)[0]
    if lines is None and w["points"] and not any(r["type"] == "fixed" for r in w.get("rules") or ()):
        first = min(pts, key=lambda k: math.dist(pts[k], (0, 0, 0)))
        n += bool(add(w, "fixed", [first], vals=vals, quiet=True))
    for x in w["lines"]:
        if lines is None or x["id"] in lines:
            k = axis_of(pts[x["a"]], pts[x["b"]])
            if k is not None and not any(r["type"] == "axis" and r["of"] == [x["id"]] for r in w.get("rules") or ()):
                n += bool(add(w, "axis", [x["id"]], vals=vals, quiet=True, axis=k))
    return n


def stretch(w: dict, line: str, long: float, vals: dict | None = None) -> dict:
    """Dónde quedarían los puntos si esa línea midiera `long` y todo lo que hay más allá de su final fuera detrás: de ahí parte el cálculo, así un
    bastidor cambia de medida sin torcerse."""
    pts = solved(w, vals)[0]
    ln = next(x for x in w["lines"] if x["id"] == line)
    a, b = pts[ln["a"]], pts[ln["b"]]
    d = [q - p for p, q in zip(a, b)]
    now, k = math.dist(a, b), axis_of(a, b)
    still = {r["of"][0] for r in w.get("rules") or () if r["type"] == "fixed"}
    side = 1
    beyond = lambda p, s: (p[k] - (b if s > 0 else a)[k]) * (1 if d[k] > 0 else -1) * s > -1e-6          # noqa: E731
    if k is None:
        side = -1 if ln["b"] in still and ln["a"] not in still else 1
    elif any(beyond(pts[f], 1) for f in still) and not any(beyond(pts[f], -1) for f in still):
        side = -1                                              # lo fijo está al final: se mueve el principio
    go = {n for n, p in pts.items() if n == ln["b" if side > 0 else "a"] or k is not None and beyond(p, side)}
    ends = [(x["a"], x["b"]) for x in w["lines"]]

    def rests(q) -> bool:
        """Apoya en otra línea: no cuelga."""
        for e in ends:
            if q not in e:
                u, v = ([m - n for m, n in zip(t, pts[e[0]])] for t in (pts[e[1]], pts[q]))
                f = max(0.0, min(1.0, sum(m * n for m, n in zip(u, v)) / max(sum(m * m for m in u), 1e-12)))
                if math.dist(v, [m * f for m in u]) < 1e-3:
                    return True
        return False
    for _ in pts:                                              # lo que cuelga de una punta que se mueve va con ella
        more = {q for a, b in ends if (a in go) != (b in go) for q in [b if a in go else a]
                if q not in still and q not in (ln["a"], ln["b"]) and sum(q in e for e in ends) == 1 and not rests(q)}
        if not more:
            break
        go |= more
    return {n: tuple(c + side * e / now * (long - now) for c, e in zip(p, d)) if n in go else p for n, p in pts.items()}


def moved(w: dict, before: dict, after: dict) -> tuple[list[str], list[str]]:
    """(líneas que cambian de largo, líneas que cambian de dirección)."""
    long, turned = [], []
    for x in w["lines"]:
        if not {x["a"], x["b"]} <= set(before) or not {x["a"], x["b"]} <= set(after):
            continue
        u, v = ([q - p for p, q in zip(s[x["a"]], s[x["b"]])] for s in (before, after))
        m, n = math.hypot(*u), math.hypot(*v)
        if abs(m - n) > MOVED:
            long.append(x["id"])
        if m > 1e-9 and n > 1e-9 and math.dist([c / m for c in u], [c / n for c in v]) > 1e-7:
            turned.append(x["id"])
    return long, turned


def angle(w: dict, a: str, b: str, pts: dict) -> float:
    """El ángulo que se ve entre dos líneas, en grados."""
    s = {x["id"]: x for x in w["lines"]}
    u, v = ([q - p for p, q in zip(pts[s[k]["a"]], pts[s[k]["b"]])] for k in (a, b))
    c = sum(x * y for x, y in zip(u, v)) / (math.hypot(*u) * math.hypot(*v)) * (-1 if s[a]["a"] == s[b]["b"] or s[a]["b"] == s[b]["a"] else 1)
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def merge(w: dict, keep: str, gone: str, vals: dict | None = None) -> None:
    """Junta dos puntos en uno (coincidente): `gone` pasa a ser `keep`."""
    test = copy.deepcopy(w)
    at = solved(w, vals)[0]
    for x in test["lines"]:
        for k in "ab":
            x[k] = keep if x[k] == gone else x[k]
    ends = [frozenset((x["a"], x["b"])) for x in test["lines"]]
    if any(len(e) < 2 for e in ends):
        raise ValueError("Son las dos puntas de la misma línea: no se pueden juntar")
    if len(set(ends)) < len(ends):
        raise ValueError("Quedarían dos líneas en el mismo sitio")
    fixed = {r["of"][0] for r in test["rules"] if r["type"] == "fixed"}
    if gone in fixed and keep not in fixed:
        at = {**at, keep: at[gone]}
    del test["points"][gone]
    for r in test["rules"]:
        r["of"] = list(dict.fromkeys(keep if k == gone else k for k in r["of"]))
    n = {"plane": 4, "fixed": 1, "axis": 1, "length": 1}
    test["rules"] = [r for r in test["rules"] if len(r["of"]) >= n.get(r["type"], 2)]
    seen: set = set()
    test["rules"] = [r for r in test["rules"] if not (r["type"] == "fixed" and r["of"][0] in seen or r["type"] == "fixed" and seen.add(r["of"][0]))]
    settle(test, vals, {k: at[k] for k in test["points"]})
    w.update({k: test[k] for k in ("points", "lines", "rules")})


def clean(w: dict) -> None:
    """Las reglas de un archivo de fuera; `ValueError` si no se pueden usar."""
    for r in w["rules"]:
        if not isinstance(r, dict) or r.get("type") not in RULES or not isinstance(r.get("of"), list) or not all(isinstance(k, str) for k in r["of"]):
            raise ValueError("La pieza soldada está dañada: una relación no se entiende.")
        if r["type"] in DIMS and "value" not in r or r["type"] == "axis" and r.get("axis") not in (0, 1, 2) \
                or r["type"] == "fixed" and not (isinstance(r.get("at"), list) and len(r["at"]) == 3 and all(isinstance(c, (int, float)) for c in r["at"])):
            raise ValueError("La pieza soldada está dañada: a una relación le falta su dato.")
        try:
            _check(w, r["type"], r["of"])
        except ValueError:
            raise ValueError("La pieza soldada está dañada: una relación se apoya en algo que no está.") from None

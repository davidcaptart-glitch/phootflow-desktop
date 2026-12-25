"""La forma y el recorrido de un barrido vistos desde la ventana (sin Qt ni OCCT): cómo se llaman, por dónde pasa la forma, qué puntos se pueden mover y los arreglos de un
clic. El sólido lo hace `occt_sweep`; aquí solo se enseña."""
from __future__ import annotations

import copy
import math

import numpy as np

from sketch2d import geom as GE
from sketch2d import model as M

from .tube import mm

NUMBERS = ("cero", "un", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve", "diez")
CLOSE = 1e-5                                                   # mm: lo que el recorrido da por junto


# ------------------------------------------------------------------ cómo se llaman
def drawn(sk: dict) -> list[dict]:
    """Lo que se sigue: sin puntos sueltos ni líneas auxiliares."""
    return [e for e in sk["entities"] if e["type"] != "point" and not e.get("construction")]


def shape_name(sk: dict, ring: list, ids=None) -> tuple[str, str]:
    """(«Elipse», «15 × 8») de un contorno: `ring` = su borde y `ids` = las entidades que lo forman."""
    es = [e for e in drawn(sk) if ids is None or e["id"] in ids]
    outer = [e for e in es if e["type"] in ("circle", "ellipse")]
    q = np.array(ring, float)
    w, h = q.max(axis=0) - q.min(axis=0)
    size = f"{mm(round(w, 2))} × {mm(round(h, 2))}"
    if outer and all(e["type"] == "circle" for e in es):
        return "Círculo", f"Ø {mm(round(2 * max(e['r'] for e in outer), 2))}"
    if len(outer) == 1 and outer[0]["type"] == "ellipse":
        a = math.hypot(*outer[0]["major"])
        return "Elipse", f"{mm(round(2 * a, 2))} × {mm(round(2 * a * outer[0]['ratio'], 2))}"
    if len(es) == 4 and all(e["type"] == "line" for e in es) and len(q) == 4:
        v = np.roll(q, -1, axis=0) - q
        L = np.linalg.norm(v, axis=1)
        if all(abs(v[i] @ v[(i + 1) % 4]) < 1e-6 * L[i] * L[(i + 1) % 4] for i in range(4)):
            return ("Cuadrado", mm(round(float(L[0]), 2))) if abs(L[0] - L[1]) < 1e-6 * L[0] else ("Rectángulo", f"{mm(round(float(L[0]), 2))} × {mm(round(float(L[1]), 2))}")
    return "Forma", size


def _count(n: int, one: str, many: str, fem: bool = False) -> str:
    if n == 1:
        return f"{'Una' if fem else 'Un'} {one}"
    return f"{NUMBERS[n].capitalize() if n < len(NUMBERS) else n} {many}"


def path_name(sk: dict) -> str:
    es = drawn(sk)
    curves = [e for e in es if e["type"] in ("bspline", "ellipse")]
    if len(es) == 1 and es[0]["type"] == "circle":
        return "Un círculo"
    if len(es) == len(curves) == 1:
        n = len(handles(sk))
        return "Una curva" + (f" con {NUMBERS[n] if 1 < n < len(NUMBERS) else n} puntos" if n > 1 else "")
    lines, arcs = sum(e["type"] == "line" for e in es), sum(e["type"] == "arc" for e in es)
    got = [t for n, t in ((lines, _count(lines, "línea", "líneas", True)), (arcs, _count(arcs, "arco", "arcos")), (len(curves), _count(len(curves), "curva", "curvas", True))) if n]
    return " y ".join([got[0], *(t.lower() for t in got[1:])]) if got else "Nada que seguir"


# ------------------------------------------------------------------ los puntos blancos
def _knots(e: dict) -> list[float]:
    k, p = e["knots"], e["degree"]
    return sorted({float(x) for x in k[p:len(e["poles"]) + 1]})


def handles(sk: dict) -> list[tuple[tuple, tuple]]:
    """[(cuál, (x, y))]: las puntas de rectas y arcos, y por dónde pasa cada curva libre."""
    out, seen = [], set()
    for e in drawn(sk):
        for k in ("a", "b") if e["type"] == "line" else ("s", "e") if e["type"] == "arc" else ():
            if e[k] not in seen:
                seen.add(e[k])
                out.append((("p", e[k]), tuple(M.xy(sk, e[k]))))
        if e["type"] == "bspline":
            c, ts = GE.curve(sk, e), _knots(e)
            ts = ts if len(ts) <= 24 else [ts[round(i * (len(ts) - 1) / 23)] for i in range(24)]
            ends = {tuple(np.round(q, 6)) for _k, q in out}
            for t in ts:
                q = tuple(map(float, c.point(t)))
                if tuple(np.round(q, 6)) not in ends:          # la punta de la recta de al lado ya la mueve
                    ends.add(tuple(np.round(q, 6)))
                    out.append((("c", e["id"], t), q))
    return out


def _basis(e: dict, t: float) -> np.ndarray:
    """Cuánto tira de la curva cada polo en `t`."""
    k, p, n = e["knots"], e["degree"], len(e["poles"])
    N = np.array([1.0 if k[i] <= t < k[i + 1] else 0.0 for i in range(len(k) - 1)])
    if t >= k[n]:
        N[:] = 0
        N[n - 1] = 1.0
    for d in range(1, p + 1):
        for i in range(len(k) - 1 - d):
            a = (t - k[i]) / (k[i + d] - k[i]) * N[i] if k[i + d] > k[i] else 0.0
            b = (k[i + d + 1] - t) / (k[i + d + 1] - k[i + 1]) * N[i + 1] if k[i + d + 1] > k[i + 1] else 0.0
            N[i] = a + b
    N = N[:n]
    if e.get("weights"):
        N = N * np.array(e["weights"], float)
        N = N / N.sum()
    return N


def _bend_curve(e: dict, t: float, by) -> None:
    N = _basis(e, t)
    e["poles"] = (np.array(e["poles"], float) + np.outer(N / float(N @ N), by)).tolist()


def _arcs(sk: dict) -> dict:
    """Cuánto se comba cada arco (tangente de un cuarto de su ángulo): al mover una punta, el arco sigue igual de abierto."""
    out = {}
    for e in sk["entities"]:
        if e["type"] == "arc":
            out[e["id"]] = _angle(sk, e)
    return out


def _angle(sk: dict, e: dict) -> float:
    """Lo que gira el arco, con signo (+ = al revés que las agujas)."""
    c, a, b = (np.array(M.xy(sk, e[k])) for k in ("c", "s", "e"))
    w = (math.atan2(*(b - c)[::-1]) - math.atan2(*(a - c)[::-1])) % (2 * math.pi) or 2 * math.pi
    return w if e.get("ccw", True) else (w - 2 * math.pi or -2 * math.pi)


def _recenter(sk: dict, was: dict, moved: set) -> None:
    for e in sk["entities"]:
        if e["type"] != "arc" or not {e["s"], e["e"]} & moved:
            continue
        a, b, w = np.array(M.xy(sk, e["s"])), np.array(M.xy(sk, e["e"])), was[e["id"]]
        v = b - a
        if np.linalg.norm(v) < 1e-6:
            raise ValueError("Ahí el arco se queda sin sitio")
        M.get(sk, e["c"])["p"] = ((a + b) / 2 + np.array([-v[1], v[0]]) / (2 * math.tan(w / 2))).tolist()


def _move(sk: dict, pids: set, by) -> None:
    was, by = _arcs(sk), np.array(by, float)
    curves = [e for e in drawn(sk) if e["type"] == "bspline"]
    for p in pids:
        at = np.array(M.xy(sk, p))
        for e in curves:                                       # la curva que empieza o acaba ahí va detrás
            c = GE.curve(sk, e)
            for t in (c.t0, c.t1):
                if math.dist(c.point(t), at) < CLOSE:
                    _bend_curve(e, t, by)
        M.get(sk, p)["p"] = (at + by).tolist()
    _recenter(sk, was, pids)


def drag(sk: dict, key: tuple, to) -> dict:
    """El croquis con ese punto llevado a `to`. No cambia el de entrada."""
    sk = copy.deepcopy(sk)
    if key[0] == "c":
        e = M.get(sk, key[1])
        _bend_curve(e, key[2], np.array(to, float) - GE.curve(sk, e).point(key[2]))
    else:
        _move(sk, {key[1]}, np.array(to, float) - M.xy(sk, key[1]))
    return sk


# ------------------------------------------------------------------ los arreglos de un clic
def _ends(sk: dict) -> list[tuple[dict, str, np.ndarray]]:
    out = []
    for e in drawn(sk):
        if e["type"] == "circle":
            continue
        c = GE.curve(sk, e)
        a, b = np.array(c.point(c.t0), float), np.array(c.point(c.t1), float)
        if math.dist(a, b) >= CLOSE or e["type"] in ("line", "arc"):
            ks = {"line": ("a", "b"), "arc": ("s", "e")}.get(e["type"], (c.t0, c.t1))
            out += [(e, ks[0], a), (e, ks[1], b)]
    return out


def gap(sk: dict) -> dict | None:
    """El hueco más pequeño entre dos líneas que no llegan a tocarse: {mm, at, what}. None = va todo seguido."""
    ends = _ends(sk)
    loose = [x for i, x in enumerate(ends) if not any(j != i and math.dist(x[2], y[2]) < CLOSE for j, y in enumerate(ends))]
    if len(loose) <= 2:
        return None
    pairs = [(math.dist(x[2], y[2]), i, j) for i, x in enumerate(loose) for j, y in enumerate(loose) if i < j and x[0] is not y[0]]
    if not pairs:
        return None
    d, i, j = min(pairs)
    return {"mm": d, "at": ((loose[i][2] + loose[j][2]) / 2).tolist(), "a": loose[i], "b": loose[j]}


def join(sk: dict) -> dict:
    """El croquis con ese hueco cerrado: la segunda punta va a la primera."""
    sk = copy.deepcopy(sk)
    g = gap(sk)
    if g is None:
        return sk
    (e, k, p), (f, m, q) = g["a"], g["b"]
    if isinstance(m, str):
        _move(sk, {f[m]}, p - q)
        if isinstance(k, str):                                 # desde ahora es el mismo punto: si se mueve, van los dos
            old, new = f[m], e[k]
            for x in sk["entities"]:
                for w in ("a", "b", "c", "s", "e"):
                    if x.get(w) == old:
                        x[w] = new
            sk["entities"] = [x for x in sk["entities"] if x["id"] != old]
            for name in ("constraints", "dims"):
                sk[name] = [{**x, "of": [new if i == old else i for i in x["of"]]} for x in sk.get(name) or []]
    elif isinstance(k, str):
        _move(sk, {e[k]}, q - p)
    else:
        _bend_curve(f, m, p - q)
    return sk


def open_arc(sk: dict, eid: str, r: float) -> dict:
    """El croquis con ese arco de radio `r`: gira lo mismo y lo que viene detrás se aparta, sin torcerse."""
    sk = copy.deepcopy(sk)
    e = M.get(sk, eid)
    c, a = np.array(M.xy(sk, e["c"])), np.array(M.xy(sk, e["s"]))
    far, todo = set(), [e["e"]]
    links = [(x[p], x[q]) for x in drawn(sk) if x["id"] != eid for p, q in ((("a", "b"),) if x["type"] == "line" else (("s", "e"),) if x["type"] == "arc" else ())]
    while todo:
        k = todo.pop()
        far.add(k)
        todo += [q for pair in links for p, q in (pair, pair[::-1]) if p == k and q not in far]
    if e["s"] in far:
        raise ValueError("Ese recorrido da la vuelta entera: ábrelo moviendo sus puntos")
    b = np.array(M.xy(sk, e["e"]))
    k = r / math.dist(c, a)
    new = a + (b - a) * k                                      # mismo ángulo, cuerda k veces mayor
    far.discard(e["e"])
    _move(sk, {*far, e["e"]}, new - b)
    M.get(sk, e["c"])["p"] = (a + (c - a) * k).tolist()
    return sk


# ------------------------------------------------------------------ por dónde pasa
def world(frame: dict, pts) -> np.ndarray:
    o, x, y, n = (np.array(frame[k], float) for k in "oxyn")
    q = np.array(pts, float)
    q = np.column_stack([q, np.zeros(len(q))]) if q.shape[1] == 2 else q
    return o + q[:, :1] * x + q[:, 1:2] * y + q[:, 2:3] * n


def _spin(v, n, w):
    c, s = math.cos(w), math.sin(w)
    return v * c + np.cross(n, v) * s + n * float(n @ v) * (1 - c)


def _unit(v):
    return v / np.linalg.norm(v)


def _carried(x, t0, t1):
    n = np.cross(t0, t1)
    m = float(np.linalg.norm(n))
    return x if m < 1e-15 else _spin(x, n / m, math.atan2(m, float(t0 @ t1)))


def spots(path: list, frame: dict | None = None) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """Puntos y direcciones a lo largo de unos tramos (`forms.tube`), y de qué tramo es cada uno."""
    P, D, who = [], [], []
    for s in path:
        a, b = np.array(s["a"], float), np.array(s["b"], float)
        if s["kind"] == "line":
            got = [(a, _unit(b - a)), (b, _unit(b - a))]
        elif s["kind"] == "arc":
            c, n = np.array(s["c"], float), np.array(s["n"], float)
            m = max(4, math.ceil(s["angle"] / math.radians(8)))
            got = [(c + _spin(a - c, n, s["angle"] * i / m), _unit(np.cross(n, _spin(a - c, n, s["angle"] * i / m)))) for i in range(m + 1)]
        else:
            got = [(np.array(p, float), _unit(np.array(t, float))) for p, t, _k in s["at"]]
        for p, t in got:
            P.append(p)
            D.append(t)
            who.append(s["name"])
    P, D = np.array(P), np.array(D)
    if frame:
        o = np.array(frame["o"], float)
        P, D = world(frame, P), world(frame, D) - o
    return P, D, who


class Along:
    """La forma llevada por el recorrido, para verla: lo mismo que hace `occt_sweep`, con sus bordes a trozos."""

    def __init__(self, P, D, ring, frame: dict, end: float = 1.0, twist: float = 0.0, carry: bool = False):
        """`ring` = el borde de la forma en su croquis y `frame`, el sitio de ese croquis; `carry`, como en `forms.sweep`."""
        self.P, self.D = P, D
        far = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
        self.far = far
        o, x, n = (np.array(frame[k], float) for k in "oxn")
        t = D[0]
        q = np.array(ring, float)
        a, b = q, np.roll(q, -1, axis=0)
        w = a[:, 0] * b[:, 1] - b[:, 0] * a[:, 1]
        mid = world(frame, [((a + b) * w[:, None]).sum(0) / (3 * w.sum())])[0] if abs(w.sum()) > 1e-12 else world(frame, [q.mean(0)])[0]
        self.mid = mid
        home = not carry and abs(float((P[0] - o) @ n)) < CLOSE and abs(float(n @ t)) > 1 - 1e-9
        base = P[0] if home else mid
        if abs(float(n @ t)) > 1 - 1e-9:
            n = t
            x = start = _unit(x - n * float(x @ n))
        else:
            up = np.array([0.0, 0.0, 1.0]) if abs(t[2]) < 0.99 else np.array([0.0, 1.0, 0.0])
            start = np.cross(_unit(up - t * float(up @ t)), t)
        v = world(frame, q) - base
        self.flat = np.column_stack([v @ x, v @ np.cross(n, x)])
        X = [start]
        for t0, t1 in zip(D, D[1:]):
            s = _carried(X[-1], t0, t1)
            X.append(_unit(s - t1 * float(s @ t1)))
        k = far / max(far[-1], 1e-12)
        turn = math.radians(twist) * k
        self.X = np.array([_spin(s, t, w) for s, t, w in zip(X, D, turn)])
        self.size = 1 + (end - 1) * k

    def ring(self, i: int) -> np.ndarray:
        """El borde de la forma en el punto `i` del recorrido, cerrado."""
        q = np.vstack([self.flat, self.flat[:1]]) * self.size[i]
        return self.P[i] + q[:, :1] * self.X[i] + q[:, 1:] * np.cross(self.D[i], self.X[i])

    def middle(self) -> int:
        return int(np.argmin(np.abs(self.far - self.far[-1] / 2)))

    def mesh(self) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """(puntos, normales, triángulos, a qué trozo del recorrido toca cada triángulo): solo para enseñar lo que aún no sale."""
        rings = np.array([self.ring(i) for i in range(len(self.P))])
        n, m = rings.shape[:2]
        pos = rings.reshape(-1, 3)
        i, j = (g.reshape(-1) for g in np.meshgrid(np.arange(n - 1), np.arange(m - 1), indexing="ij"))
        a, b, c, d = i * m + j, i * m + j + 1, (i + 1) * m + j + 1, (i + 1) * m + j
        tri = np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)])
        nrm = np.zeros_like(pos)
        f = np.cross(pos[tri[:, 1]] - pos[tri[:, 0]], pos[tri[:, 2]] - pos[tri[:, 0]])
        for k in range(3):
            np.add.at(nrm, tri[:, k], f)
        return pos, nrm / np.maximum(np.linalg.norm(nrm, axis=1), 1e-12)[:, None], tri, np.concatenate([i, i])

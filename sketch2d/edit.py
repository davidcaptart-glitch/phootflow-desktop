"""Recortar, alargar y empalmar exactos, sin Qt.

Funciones puras: reciben el croquis y devuelven `(croquis_nuevo, informe)`; el de entrada no cambia, así que
deshacer es cosa de quien llama. `informe` = {"changed", "added", "removed", "dropped"} (ids; `dropped` = restricciones
y cotas que se quitan porque su entidad desaparece). Un error de uso lanza `EditError` con el motivo en español.

- `trim(sk, eid, pick)`: quita el tramo de `eid` donde está `pick`, entre los cruces que lo rodean (con las demás
  curvas y consigo misma). Una curva abierta sin cruces se borra entera; un círculo o una elipse entera necesita dos.
  El primer trozo que queda conserva el id; los demás son nuevos y guardan `from` (§6.10, enlace vivo).
- `extend(sk, eid, pick)`: alarga el extremo de la línea o el arco más cercano a `pick` hasta la primera curva que
  encuentre.
- `fillet(sk, e1, e2, r, pick1, pick2)`: arco tangente de radio `r` entre dos líneas o arcos (también línea con
  círculo); recorta o alarga cada uno hasta su punto de tangencia y conserva el lado donde se tocó (`pick`). Comparte
  los puntos con el arco nuevo: el contorno queda unido.
- `split(sk, eid, ts)`: parte una curva por esos parámetros (la usan las otras; vale también para la B-spline, con
  inserción de nudos exacta).
Elipses y B-splines se recortan y se parten, pero no se alargan ni se empalman.
"""
from __future__ import annotations

import copy
import math

from . import geom as GE
from . import intersect as IX
from . import model as M
from . import tol


class EditError(ValueError):
    pass


def _report():
    return {"changed": [], "added": [], "removed": [], "dropped": []}


def _d(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


# ------------------------------------------------------------------ puntos

def _point_at(sk: dict, p, avoid=()) -> str:
    """Un punto del croquis en `p`: el que ya esté ahí (a `tol.LINEAR`) o uno nuevo."""
    for e in sk["entities"]:
        if e["type"] == "point" and e["id"] not in avoid and _d(e["p"], p) <= tol.LINEAR:
            return e["id"]
    return M.add_point(sk, p[0], p[1])


def _set_end(sk: dict, ent: dict, key: str, p) -> None:
    """Lleva el extremo `key` de `ent` a `p`: mueve su punto si es solo suyo; si lo comparte, le pone otro."""
    pid = ent[key]
    others = [u for u in M.users(sk, pid) if u != ent["id"]]
    if not others:
        M.get(sk, pid)["p"] = [float(p[0]), float(p[1])]
    else:
        ent[key] = _point_at(sk, p, avoid=(pid,))


def _drop_orphans(sk: dict, pids, rep) -> None:
    for pid in set(pids):
        try:
            pt = M.get(sk, pid)
        except KeyError:
            continue
        if pt.get("_keep") or M.users(sk, pid):
            continue
        sk["entities"].remove(pt)
        rep["removed"].append(pid)


def _remove(sk: dict, eid: str, rep) -> None:
    ent = M.get(sk, eid)
    pids = [ent[k] for k in M.POINT_REFS.get(ent["type"], ())]
    sk["entities"].remove(ent)
    rep["removed"].append(eid)
    _drop_orphans(sk, pids, rep)
    for k in ("constraints", "dims"):
        keep = []
        for c in sk[k]:
            if eid in c.get("of", []):
                rep["dropped"].append(c["id"])
            else:
                keep.append(c)
        sk[k] = keep


# ------------------------------------------------------------------ B-spline: inserción de nudos

def _insert_knot(p: int, U: list, H: list, u: float):
    """Boehm: inserta u una vez (homogéneas). Devuelve U, H nuevos."""
    n = len(H)
    k = GE.BSpline._span(U, p, n, u)
    newH = []
    for i in range(n + 1):
        if i <= k - p:
            newH.append(H[i])
        elif i > k:
            newH.append(H[i - 1])
        else:
            den = U[i + p] - U[i]
            a = (u - U[i]) / den if den > 0 else 0.0
            newH.append(tuple((1 - a) * x0 + a * x1 for x0, x1 in zip(H[i - 1], H[i])))
    return U[:k + 1] + [u] + U[k + 1:], newH


def bspline_piece(ent: dict, ta: float, tb: float) -> dict:
    """La B-spline exacta entre ta y tb: se inserta cada corte hasta multiplicidad p (la curva pasa por un polo) y
    se toman los polos de en medio, con nudos sujetos."""
    p = ent["degree"]
    w = ent.get("weights") or [1.0] * len(ent["poles"])
    H = [(x * wi, y * wi, wi) for (x, y), wi in zip(ent["poles"], w)]
    U = list(ent["knots"])

    def snap(u):
        for k in U:
            if abs(k - u) <= 1e-13 * max(1.0, abs(u)):
                return k
        return u
    ta, tb = snap(ta), snap(tb)
    for u in (ta, tb):
        if U[p] < u < U[len(H)]:
            for _ in range(max(0, p - U.count(u))):
                U, H = _insert_knot(p, U, H, u)
    last_a = max(i for i, k in enumerate(U) if k == ta)
    first_b = min(i for i, k in enumerate(U) if k == tb)
    i0, i1 = last_a - p, first_b - 1
    Hs = H[i0:i1 + 1]
    knots = [ta] * (p + 1) + [k for k in U[last_a + 1:first_b]] + [tb] * (p + 1)
    return {"type": "bspline", "degree": p, "poles": [[x / wi, y / wi] for x, y, wi in Hs], "knots": knots,
            "weights": [wi for _, _, wi in Hs] if ent.get("weights") is not None else None}


# ------------------------------------------------------------------ partir

def _piece(sk: dict, ent: dict, cv: GE.Curve, ta: float, tb: float, keep_ids=True) -> dict:
    """La entidad de `ent` entre ta y tb (en su parámetro). Reutiliza los puntos de los extremos si coinciden."""
    t = ent["type"]
    pa, pb = cv.point(ta), cv.point(tb)
    if t == "line":
        a = ent["a"] if keep_ids and abs(ta) <= 1e-15 else _point_at(sk, pa)
        b = ent["b"] if keep_ids and abs(tb - 1) <= 1e-15 else _point_at(sk, pb)
        return {"type": "line", "a": a, "b": b}
    if t in ("arc", "circle"):
        new = {"type": "arc", "c": ent["c"], "ccw": ent.get("ccw", True) if t == "arc" else True}
        if t == "arc":
            new["s"] = ent["s"] if keep_ids and abs(ta) <= 1e-15 else _point_at(sk, pa)
            new["e"] = ent["e"] if keep_ids and abs(tb - 1) <= 1e-15 else _point_at(sk, pb)
        else:
            new["s"], new["e"] = _point_at(sk, pa), _point_at(sk, pb)
        return new
    if t == "ellipse":
        return {"type": "ellipse", "c": ent["c"], "major": list(ent["major"]), "ratio": ent["ratio"], "t0": ta,
                "t1": tb}
    if t == "bspline":
        return bspline_piece(ent, ta, tb)
    raise EditError(f"No se puede partir un «{t}»")


def _replace(sk: dict, ent: dict, pieces: list[dict], rep) -> list[str]:
    """Sustituye `ent` por sus trozos: el primero conserva el id, los demás llevan `from`."""
    ids = []
    extra = {k: v for k, v in ent.items() if k in ("construction", "layer")}
    old_pts = [ent[k] for k in M.POINT_REFS.get(ent["type"], ())]
    pos = sk["entities"].index(ent)
    for i, pc in enumerate(pieces):
        pc.update(extra)
        if i == 0:
            pc["id"] = ent["id"]
            if ent.get("from"):
                pc["from"] = ent["from"]
            sk["entities"][pos] = pc
            rep["changed"].append(pc["id"])
        else:
            pc["id"] = M.new_id(sk)
            pc["from"] = ent["id"]
            sk["entities"].insert(pos + i, pc)
            rep["added"].append(pc["id"])
        ids.append(pc["id"])
    _drop_orphans(sk, old_pts, rep)
    return ids


def split(sk: dict, eid: str, ts) -> tuple[dict, dict]:
    sk = copy.deepcopy(sk)
    rep = _report()
    ent = M.get(sk, eid)
    cv = GE.curve(sk, ent)
    cuts = sorted({t for t in ts if cv.t0 < t < cv.t1})
    if not cuts:
        return sk, rep
    if cv.closed:
        if ent["type"] == "circle":
            cuts = [t % 1.0 for t in cuts]
        bounds = cuts + [cuts[0] + (cv.t1 - cv.t0)]
        spans = list(zip(bounds, bounds[1:]))
    else:
        bounds = [cv.t0] + cuts + [cv.t1]
        spans = list(zip(bounds, bounds[1:]))
    pieces = [_piece_any(sk, ent, cv, a, b) for a, b in spans]
    _replace(sk, ent, pieces, rep)
    return sk, rep


def _piece_any(sk, ent, cv, a, b):
    """Como `_piece`, pero un círculo pasa a arco con ángulos que pueden dar la vuelta."""
    if ent["type"] == "circle":
        c = M.xy(sk, ent["c"])
        r = ent["r"]
        p0 = (c[0] + r * math.cos(tol.TAU * a), c[1] + r * math.sin(tol.TAU * a))
        p1 = (c[0] + r * math.cos(tol.TAU * b), c[1] + r * math.sin(tol.TAU * b))
        return {"type": "arc", "c": ent["c"], "s": _point_at(sk, p0), "e": _point_at(sk, p1), "ccw": True}
    if ent["type"] == "ellipse" and cv.closed:
        return {"type": "ellipse", "c": ent["c"], "major": list(ent["major"]), "ratio": ent["ratio"], "t0": a,
                "t1": b}
    return _piece(sk, ent, cv, a, b)


# ------------------------------------------------------------------ recortar

def _cuts(sk: dict, ent: dict, cv: GE.Curve) -> list[float]:
    ts = []
    for other in M.curves(sk):
        if other["id"] == ent["id"]:
            continue
        for h in IX.intersect(cv, GE.curve(sk, other)):
            ts.append(h.t1)
    for h in IX.self_intersect(cv):
        ts += [h.t1, h.t2]
    eps = (cv.t1 - cv.t0) * 1e-12
    out = []
    for t in sorted(ts):
        if (cv.closed or cv.t0 + eps < t < cv.t1 - eps) and not any(abs(t - u) <= eps for u in out):
            out.append(t)
    return out


def trim(sk: dict, eid: str, pick) -> tuple[dict, dict]:
    sk = copy.deepcopy(sk)
    rep = _report()
    ent = M.get(sk, eid)
    if ent["type"] == "point":
        raise EditError("Un punto no se recorta")
    cv = GE.curve(sk, ent)
    tp = cv.nearest(pick)[0]
    cuts = _cuts(sk, ent, cv)
    if cv.closed:
        if ent["type"] == "circle":
            cuts = sorted({t % 1.0 for t in cuts})
        if len(cuts) < 2:
            raise EditError("Un círculo o una elipse entera necesita dos cruces para recortarse")
        span = cv.t1 - cv.t0
        rel = [(t - cv.t0) % span for t in cuts]
        rp = (tp - cv.t0) % span
        rel_sorted = sorted(rel)
        lo = max([r for r in rel_sorted if r <= rp], default=rel_sorted[-1] - span)
        hi = min([r for r in rel_sorted if r > rp], default=rel_sorted[0] + span)
        a, b = cv.t0 + hi, cv.t0 + lo + span           # se queda lo de fuera de [lo, hi]
        _replace(sk, ent, [_piece_any(sk, ent, cv, a, b)], rep)
        return sk, rep
    if not cuts:
        _remove(sk, eid, rep)
        return sk, rep
    lo = max([t for t in cuts if t <= tp], default=cv.t0)
    hi = min([t for t in cuts if t > tp], default=cv.t1)
    spans = []
    if lo > cv.t0:
        spans.append((cv.t0, lo))
    if hi < cv.t1:
        spans.append((hi, cv.t1))
    if not spans:
        _remove(sk, eid, rep)
        return sk, rep
    pieces = [_piece(sk, ent, cv, a, b) for a, b in spans]
    _replace(sk, ent, pieces, rep)
    return sk, rep


# ------------------------------------------------------------------ alargar

def _long_version(cv: GE.Curve, size: float) -> tuple[GE.Curve, callable]:
    """Una versión larga de la línea (o el círculo del arco) y cómo pasar su t al de la original."""
    if isinstance(cv, GE.Line):
        d = cv.tangent(0)
        L = math.hypot(*d)
        k = size / L + 1
        long = GE.Line((cv.a[0] - k * d[0], cv.a[1] - k * d[1]), (cv.b[0] + k * d[0], cv.b[1] + k * d[1]))
        return long, lambda u: -k + u * (2 * k + 1)
    sweep = tol.TAU if cv.sweep > 0 else -tol.TAU
    full = GE.Arc(cv.c, cv.r, cv.a0, sweep)
    return full, lambda u: u * tol.TAU / abs(cv.sweep)


def extend(sk: dict, eid: str, pick) -> tuple[dict, dict]:
    sk = copy.deepcopy(sk)
    rep = _report()
    ent = M.get(sk, eid)
    if ent["type"] not in ("line", "arc"):
        raise EditError("Solo se alargan líneas y arcos")
    cv = GE.curve(sk, ent)
    a, b = cv.ends()
    at_end = _d(pick, b) < _d(pick, a)
    box = GE.bbox(sk, True)
    size = math.hypot(box[2] - box[0], box[3] - box[1]) + 1.0
    long, to_t = _long_version(cv, size)
    best = None
    for other in M.curves(sk):
        if other["id"] == eid:
            continue
        for h in IX.intersect(long, GE.curve(sk, other)):
            t = to_t(h.t1)
            if isinstance(cv, GE.Arc):
                full = tol.TAU / abs(cv.sweep)
                if not 1 + 1e-12 < t < full:              # fuera del arco (t va desde su inicio, en su sentido)
                    continue
                gain = (t - 1) if at_end else (full - t)
            else:
                ok = t > 1 + 1e-12 if at_end else t < -1e-12
                if not ok:
                    continue
                gain = (t - 1) if at_end else -t
            if best is None or gain < best[0]:
                best = (gain, h.p)
    if best is None:
        raise EditError("No hay nada en esa dirección hasta donde alargarlo")
    p = best[1]
    if isinstance(cv, GE.Arc):
        c = cv.c
        ang = math.atan2(p[1] - c[1], p[0] - c[0])
        p = (c[0] + cv.r * math.cos(ang), c[1] + cv.r * math.sin(ang))
        _set_end(sk, ent, "e" if at_end else "s", p)
    else:
        _set_end(sk, ent, "b" if at_end else "a", p)
    rep["changed"].append(eid)
    return sk, rep


# ------------------------------------------------------------------ empalmar

def _offsets(cv: GE.Curve, r: float, size: float) -> list[GE.Curve]:
    if isinstance(cv, GE.Line):
        d = cv.tangent(0)
        L = math.hypot(*d)
        n = (-d[1] / L, d[0] / L)
        k = size / L + 1
        out = []
        for s in (1, -1):
            a = (cv.a[0] - k * d[0] + s * r * n[0], cv.a[1] - k * d[1] + s * r * n[1])
            b = (cv.b[0] + k * d[0] + s * r * n[0], cv.b[1] + k * d[1] + s * r * n[1])
            out.append(GE.Line(a, b))
        return out
    out = [GE.Arc(cv.c, cv.r + r, 0.0, tol.TAU, closed=True)]
    if abs(cv.r - r) > tol.LINEAR:
        out.append(GE.Arc(cv.c, abs(cv.r - r), 0.0, tol.TAU, closed=True))
    return out


def _foot(cv: GE.Curve, c) -> tuple[float, float]:
    """Punto de tangencia del círculo de centro c con la recta o el círculo que sostiene a cv."""
    if isinstance(cv, GE.Line):
        d = cv.tangent(0)
        L2 = d[0] ** 2 + d[1] ** 2
        t = ((c[0] - cv.a[0]) * d[0] + (c[1] - cv.a[1]) * d[1]) / L2
        return cv.a[0] + t * d[0], cv.a[1] + t * d[1]
    ang = math.atan2(c[1] - cv.c[1], c[0] - cv.c[0])
    return cv.c[0] + cv.r * math.cos(ang), cv.c[1] + cv.r * math.sin(ang)


def _trim_to(sk: dict, ent: dict, cv: GE.Curve, T, pick, rep) -> str:
    """Recorta o alarga `ent` hasta T conservando el lado de `pick`. Devuelve el id del punto en T."""
    if ent["type"] == "circle":
        return _point_at(sk, T)
    if isinstance(cv, GE.Line):
        d = cv.tangent(0)
        L2 = d[0] ** 2 + d[1] ** 2
        tT = ((T[0] - cv.a[0]) * d[0] + (T[1] - cv.a[1]) * d[1]) / L2
        tp = ((pick[0] - cv.a[0]) * d[0] + (pick[1] - cv.a[1]) * d[1]) / L2
        key = "a" if tp > tT else "b"           # se mueve el extremo del otro lado
    else:
        ang = lambda q: math.atan2(q[1] - cv.c[1], q[0] - cv.c[0])   # noqa: E731
        uT, up = IX._arc_t(cv, ang(T), False), IX._arc_t(cv, ang(pick), False)
        full = tol.TAU / abs(cv.sweep)
        if uT <= 1:
            key = "s" if up > uT else "e"
        else:
            key = "e" if (uT - 1) < (full - uT) else "s"
    _set_end(sk, ent, key, T)
    if ent["type"] == "line" and _d(M.xy(sk, ent["a"]), M.xy(sk, ent["b"])) <= tol.LINEAR:
        raise EditError("El radio es demasiado grande: la línea desaparece")
    rep["changed"].append(ent["id"])
    return ent[key]


def fillet(sk: dict, e1: str, e2: str, r: float, pick1, pick2) -> tuple[dict, dict]:
    if not r > tol.LINEAR:
        raise EditError("El radio del empalme debe ser positivo")
    sk = copy.deepcopy(sk)
    rep = _report()
    A, B = M.get(sk, e1), M.get(sk, e2)
    for e in (A, B):
        if e["type"] not in ("line", "arc", "circle"):
            raise EditError("Solo se empalman líneas, arcos y círculos")
    ca, cb = GE.curve(sk, A), GE.curve(sk, B)
    box = GE.bbox(sk, True)
    size = math.hypot(box[2] - box[0], box[3] - box[1]) + 10 * r
    best = None
    for oa in _offsets(ca, r, size):
        for ob in _offsets(cb, r, size):
            for h in IX.intersect(oa, ob):
                C = h.p
                T1, T2 = _foot(ca, C), _foot(cb, C)
                if abs(_d(C, T1) - r) > 1e-6 * max(1.0, r) or abs(_d(C, T2) - r) > 1e-6 * max(1.0, r):
                    continue
                if _d(T1, T2) <= tol.LINEAR:
                    continue
                score = _d(T1, pick1) + _d(T2, pick2)
                if best is None or score < best[0]:
                    best = (score, C, T1, T2)
    if best is None:
        raise EditError("No cabe un empalme de ese radio entre las dos curvas")
    _, C, T1, T2 = best
    p1 = _trim_to(sk, A, ca, T1, pick1, rep)
    p2 = _trim_to(sk, B, cb, T2, pick2, rep)
    # el arco del empalme: el corto (menos de media vuelta)
    a1 = math.atan2(T1[1] - C[1], T1[0] - C[0])
    a2 = math.atan2(T2[1] - C[1], T2[0] - C[0])
    ccw = (a2 - a1) % tol.TAU < math.pi
    cid = M.add_point(sk, C[0], C[1], construction=True)
    ex = {k: v for k, v in A.items() if k in ("construction", "layer")}
    aid = M.add_arc(sk, cid, p1, p2, ccw=ccw, **ex)
    rep["added"] += [cid, aid]
    _drop_orphans(sk, [p for p in [e.get(k) for e in (A, B) for k in ("a", "b", "s", "e")] if p], rep)
    return sk, rep

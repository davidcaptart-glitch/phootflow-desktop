"""Repeticiones y simetrías en lo reconocido (D-530, tanda 3). Sin Qt ni OCCT.

`within(op, topología)` mira si lo que hay varias veces en una operación (agujeros, resaltes, huecos) está en línea, en cuadrícula o alrededor de un eje;
`pairs(ops, caja)` junta dos operaciones que son la misma a un lado y a otro del centro de la pieza. Solo si cuadra **todo**: una de más o de menos y se
queda como estaba, cada una en su sitio. `forms.recognize` lo escribe y compara la pieza entera con la original."""
from __future__ import annotations

import math

NEAR = 1e-3                                       # mm: están en el mismo sitio
AXES = "XYZ"
MIRROR = {0: ("YZ", 1.0), 1: ("XZ", -1.0), 2: ("XY", 1.0)}                 # {eje: (plano de reflejo, signo de su distancia)}


def _nice(v: float) -> float:
    return round(v, 4) + 0.0 if abs(round(v, 4) - v) < 2e-5 else v


def _dot(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


def _in3d(fr: dict, p) -> list[float]:
    return [fr["o"][k] + fr["x"][k] * p[0] + fr["y"][k] * p[1] for k in range(3)]


def solid_loop(fr: dict, lp: list[dict]) -> list[dict]:
    """El contorno en el espacio: basta con saber por dónde pasa cada tramo."""
    out = []
    for s in lp:
        if s["k"] == "circle":
            out.append({"k": "circle", "r": s["r"], "ps": [_in3d(fr, s["c"])]})
        else:
            out.append({"k": s["k"], "r": s.get("r", 0.0), "ps": sorted([_in3d(fr, s["a"]), _in3d(fr, s["b"])]), "c": _in3d(fr, s["c"]) if s["k"] == "arc" else None})
    return out


def _match(a: list[dict], b: list[dict]) -> bool:
    """¿Son el mismo contorno?"""
    if len(a) != len(b):
        return False
    rest = list(b)
    for s in a:
        def same(t):
            if s["k"] != t["k"] or abs(s["r"] - t["r"]) > NEAR or s.get("c") and math.dist(s["c"], t["c"]) > NEAR:
                return False
            p, q = s["ps"], t["ps"]
            return any(all(math.dist(x, y) < NEAR for x, y in zip(p, r)) for r in (q, q[::-1]))
        k = next((i for i, t in enumerate(rest) if same(t)), None)
        if k is None:
            return False
        del rest[k]
    return True


def _go(lp: list[dict], f) -> list[dict]:
    return [{**s, "ps": [f(p) for p in s["ps"]], **({"c": f(s["c"])} if s.get("c") else {})} for s in lp]


def _things(op: dict) -> list[tuple]:
    """[(centro, contorno o None)] de cada una de las que hay en la operación."""
    if op["type"] == "hole":
        return [(list(p), None) for p in op["at"]]
    out = []
    for lp in op["loops"]:
        x = solid_loop(op["frame"], lp)
        ps = [p for s in x for p in s["ps"]]
        out.append(([sum(p[k] for p in ps) / len(ps) for k in range(3)], x))
    return out


def _covers(things: list, moves: list) -> bool:
    """¿Llega la primera a todas las demás, una a cada una?"""
    c0, l0 = things[0]
    left = list(things[1:])
    for f in moves:
        c = f(c0)
        k = next((i for i, (c1, l1) in enumerate(left) if math.dist(c, c1) < NEAR and (l0 is None or _match(_go(l0, f), l1))), None)
        if k is None:
            return False
        del left[k]
    return not left


def _shift(v):
    return lambda p: [a + b for a, b in zip(p, v)]


def _turn(o, d, ang):
    c, s = math.cos(ang), math.sin(ang)

    def go(p):
        v = [a - b for a, b in zip(p, o)]
        x = [d[1] * v[2] - d[2] * v[1], d[2] * v[0] - d[0] * v[2], d[0] * v[1] - d[1] * v[0]]
        k = _dot(d, v) * (1 - c)
        return [o[i] + v[i] * c + x[i] * s + d[i] * k for i in range(3)]
    return go


def _flip(w: int, c: float):
    return lambda p: [2 * c - x if k == w else x for k, x in enumerate(p)]


def within(op: dict, tp: dict, box: tuple | None = None) -> dict | None:
    """{"first": cuál se queda, "type", ...datos de la operación} o None."""
    if op["type"] not in ("hole", "add", "cut") or op["n"] < 2:
        return None
    ts, least = _things(op), 3 if op["type"] == "hole" else 2                  # dos o cuatro agujeros se llevan mejor en un croquis con sus cotas
    if len(ts) != op["n"]:                                     # un contorno con otro dentro no es una repetición
        return None
    return _round(op, ts, tp) or (_halves(ts, box) if len(ts) == least == 2 else None) or _grid(ts, least)


def _round(op: dict, ts: list, tp: dict) -> dict | None:
    n = len(ts)
    if n < 3:
        return None
    c, d = [sum(t[0][k] for t in ts) / n for k in range(3)], op["normal"]
    r = math.dist(ts[0][0], c)
    if r < NEAR or any(abs(math.dist(t[0], c) - r) > NEAR for t in ts):
        return None
    first = min(range(n), key=lambda i: (round(sorted(abs(a - b) for a, b in zip(ts[i][0], c))[1], 3), i))      # la alineada con el centro: su sitio, con una sola cota
    if not _covers([ts[first], *ts[:first], *ts[first + 1:]], [_turn(c, d, 2 * math.pi * i / n) for i in range(1, n)]):
        return None
    ax = _axis(c, d, tp)
    if ax is None or n == 4 and _grid(ts, 2) and not _hub(c, d, tp):    # cuatro en las esquinas de una placa: cuadrícula, si no hay nada en medio
        return None
    return {"type": "circular", "first": first, "axis": ax, "count": n, "angle": 360, "center": c}


def _on(o, a, c, d) -> bool:
    v = [x - y for x, y in zip(o, c)]
    k = _dot(v, d)
    return abs(abs(_dot(a, d)) - 1) < 1e-9 and math.sqrt(max(0.0, _dot(v, v) - k * k)) < 1e-5


def _hub(c, d, tp: dict) -> dict | None:
    """Una cara redonda de la pieza alrededor de ese eje."""
    for f in sorted(tp["faces"], key=lambda f: -f["area"]):
        o, a = (f["at"], f["axis"]) if f["kind"] == "cylinder" and "at" in f else f["round"] if f["kind"] == "cone" and "round" in f else (None, None)
        if o is not None and f.get("ref") and not f["ref"].get("twins") and _on(o, a, c, d):
            return f
    return None


def _axis(c, d, tp: dict):
    f = _hub(c, d, tp)
    if f is not None:
        return {"face": f["ref"], "d": [round(x, 9) + 0.0 for x in d]}
    w = next((k for k in range(3) if abs(abs(d[k]) - 1) < 1e-9), None)
    return AXES[w] if w is not None and all(abs(c[k]) < 1e-5 for k in range(3) if k != w) else None


def _grid(ts: list, least: int) -> dict | None:
    """En línea o en filas y columnas, en las direcciones de los ejes."""
    cs = [t[0] for t in ts]
    steps = []
    for w in range(3):
        xs = sorted(c[w] for c in cs)
        us = [xs[0]]
        for x in xs[1:]:
            if x - us[-1] > NEAR:
                us.append(x)
        if len(us) > 1:
            s = (us[-1] - us[0]) / (len(us) - 1)
            if any(abs(us[0] + i * s - u) > NEAR for i, u in enumerate(us)):
                return None
            steps.append((w, len(us), s))
    if not 1 <= len(steps) <= 2 or math.prod(n for _, n, _ in steps) != len(ts) or max(n for _, n, _ in steps) < least:
        return None
    first = min(range(len(ts)), key=lambda i: [round(x, 3) for x in cs[i]])
    ts = [ts[first], *ts[:first], *ts[first + 1:]]
    (w, n, s), (w2, n2, s2) = (steps + [(0, 1, 0.0)])[:2]
    moves = [_shift([(i * s if k == w else 0.0) + (j * s2 if j and k == w2 else 0.0) for k in range(3)]) for j in range(n2) for i in range(n) if i or j]
    if not _covers(ts, moves):
        return None
    out = {"type": "linear", "first": first, "dir": AXES[w], "step": _nice(s), "count": n}
    if n2 > 1:
        out.update(dir2=AXES[w2], step2=_nice(s2), count2=n2)
    return out


def _halves(ts: list, box) -> dict | None:
    """Dos, cada una a un lado del centro de la pieza."""
    for w in range(3):
        c = (box[0][w] + box[1][w]) / 2 if box else None
        if c is not None and _covers(ts, [_flip(w, c)]):
            return _mirror(w, c)
    return None


def _mirror(w: int, c: float) -> dict:
    plane, sign = MIRROR[w]
    off = _nice(sign * c)
    return {"type": "mirror", "first": 0, "plane": plane, **({"offset": off} if abs(off) > 1e-9 else {})}


def pairs(ops: list[dict], box: tuple | None) -> dict[int, tuple[int, dict]]:
    """{la que sobra: (la que se queda, la simetría)}: iguales, en caras opuestas y a la misma distancia del centro."""
    out: dict[int, tuple] = {}
    if box is None:
        return out
    for i, a in enumerate(ops):
        if a["type"] not in ("hole", "add", "cut") or i in out or any(k == i for k, _ in out.values()):
            continue
        for j in range(i + 1, len(ops)):
            b = ops[j]
            if j in out or any(k == j for k, _ in out.values()) or (a["type"], a["n"], _deep(a)) != (b["type"], b["n"], _deep(b)) or a["type"] == "hole" and abs(a["size"] - b["size"]) > NEAR:
                continue
            w = next((w for w in range(3) if all(abs(x + y if k == w else x - y) < 1e-6 for k, (x, y) in enumerate(zip(a["normal"], b["normal"])))), None)
            if w is None or abs(a["normal"][w]) < 0.1:
                continue
            c = (box[0][w] + box[1][w]) / 2
            f, rest = _flip(w, c), _things(b)
            for p, lp in _things(a):
                k = next((k for k, (q, lq) in enumerate(rest) if math.dist(f(p), q) < NEAR and (lp is None or _match(_go(lp, f), lq))), None)
                if k is None:
                    break
                del rest[k]
            else:
                out[j] = i, _mirror(w, c)
                break
    return out


def _deep(op: dict):
    d = op.get("depth") if op["type"] == "hole" else op.get("distance")
    return None if d is None else round(abs(d), 3)

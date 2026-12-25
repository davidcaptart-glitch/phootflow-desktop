"""Engranajes que encajan, en datos (sin Qt, numpy ni OCCT): el diente, la pareja y dónde va cada uno.

Operación `gear`: `gear` = spur (recto) o rack (cremallera), `module`, `teeth`, `angle` = ángulo de presión (20), `width`, `bore` = agujero del eje, `gap` = holgura
entre dientes de la pareja, en mm sobre el círculo primitivo (cada uno se adelgaza la mitad), `shift` = corrección del perfil (sin ella, la que haga falta para
que el pie no se socave), en `plane`/`offset`, con el centro en `at` y girado `turn` grados. Con `mate` = otro engranaje, el módulo, el ángulo y la holgura son
los suyos y se coloca solo: en la dirección `dir`, a su distancia y con los dientes enfrentados a sus huecos.

El diente es el de la cremallera de ISO 53, perfil A: cabeza 1 m, pie 1,25 m y redondeo del pie 0,38 m. El flanco es la evolvente; el pie, la curva que deja al rodar la
esquina redonda de esa cremallera (así nunca muerde la punta del otro). Todo en 2D, con el diente 0 centrado en el eje x.
"""
from __future__ import annotations

import math

from . import params as PA

HEAD, FOOT, ROUND, ROUND_MAX = 1.0, 1.25, 0.38, 0.45           # en módulos; el redondeo puede crecer hasta 0,45
TIP = 0.2                                                      # lo que tiene de ancho, como poco, la punta de un diente (en módulos)
KINDS = ("spur", "rack")
NAMES = {"spur": "Engranaje recto", "rack": "Cremallera"}
TAU = 2 * math.pi


def mm(v: float) -> str:
    return f"{v:.4g}".replace(".", ",")


def inv(a: float) -> float:
    return math.tan(a) - a


def uninv(v: float) -> float:
    """El ángulo cuya evolvente es `v`."""
    a = (3 * v) ** (1 / 3) if v < 1 else 1.0
    for _ in range(60):
        d = (inv(a) - v) / math.tan(a) ** 2
        a -= d
        if abs(d) < 1e-15:
            break
    return a


# ------------------------------------------------------------------------------------------------ el diente
def _corner(a: float, thin: float, most: float) -> float:
    """El redondeo más grande que cabe en la punta de la cremallera, hasta `most`."""
    room = math.pi / 4 + thin / 4 - FOOT * math.tan(a)         # media punta sin redondear
    return min(most, room * math.cos(a) / (1 - math.sin(a)))


def no_undercut(z: float, a: float, thin: float = 0.0) -> tuple[float, float]:
    """(corrección, redondeo) que hacen falta para que el pie no se socave: si basta con redondear un poco más, dentro de lo que
    admite la norma, eso (17 dientes); si no, se corrige."""
    need = lambda c: FOOT - c * (1 - math.sin(a)) - z * math.sin(a) ** 2 / 2  # noqa: E731
    lo, hi = _corner(a, thin, ROUND), _corner(a, thin, ROUND_MAX)
    if lo <= 0:
        raise ValueError(f"Con {mm(math.degrees(a))}° no queda sitio para el pie del diente: baja el ángulo de presión")
    if need(lo) <= 0:
        return 0.0, lo
    if need(hi) <= 0:
        return 0.0, min(hi, lo + need(lo) / (1 - math.sin(a)) * 1.02)
    return math.ceil(need(lo) * 1000 + 1) / 1000, lo


def _least(z: float, a: float, thin: float, x: float) -> float | None:
    """El redondeo más pequeño, desde el normal, con el que esa corrección no socava el pie: cuanto más pequeño, más flanco. None = con ninguno."""
    lo, hi = _corner(a, thin, ROUND), _corner(a, thin, ROUND_MAX)
    c = max(lo, (FOOT - x - z * math.sin(a) ** 2 / 2) / (1 - math.sin(a)))
    return c if c <= hi + 1e-12 else None


def tooth(m: float, z: float, a: float, x: float, gap: float = 0.0, cut: float = 0.0, corner: float | None = None) -> dict:
    """Las medidas de una rueda: radios, medio diente y dónde acaba el flanco. `cut` = lo que se recorta la punta, en módulos; `z` puede no ser entero (cónicos)."""
    j = gap / m
    c = _corner(a, j, ROUND) if corner is None else corner
    r, half = z / 2, math.pi / 4 + x * math.tan(a) - j / 4     # en módulos; `half` = medio diente en el primitivo
    rb = r * math.cos(a)
    th = half / r + inv(a)                                     # medio diente en la base
    root = r - FOOT + x
    if root <= 0.3:
        raise ValueError("Tan pocos dientes no dejan cuerpo a la rueda")
    if FOOT - c * (1 - math.sin(a)) - x > z * math.sin(a) ** 2 / 2 + 1e-9:
        need = no_undercut(z, a, j)[0]
        raise ValueError(f"Con {mm(z)} dientes y esa corrección, el pie del diente se queda sin material: la corrección tiene que ser de {mm(need)} o más")
    wide = lambda q: 2 * q * (th - inv(math.acos(rb / q)))  # noqa: E731
    tip = r + HEAD + x - cut
    if wide(max(tip, rb)) < TIP:                               # se queda en punta: se rebaja
        lo, hi = max(r, rb), tip
        if wide(lo) < TIP:
            raise ValueError("Con esa holgura los dientes se quedan sin grueso")
        for _ in range(60):
            q = (lo + hi) / 2
            lo, hi = (q, hi) if wide(q) >= TIP else (lo, q)
        tip = lo
    t = {"m": m, "z": z, "a": a, "x": x, "j": j, "c": c, "r": r * m, "rb": rb * m, "root": root * m, "tip": tip * m, "th": th}
    b = FOOT - c - x                                           # el centro de la esquina, por debajo de la línea que rueda
    t["xc"] = math.pi / 4 + j / 4 - (FOOT - c) * math.tan(a) - c / math.cos(a)
    t["b"] = b
    t["form"] = math.hypot(*_foot(t, a))
    if t["form"] >= t["tip"]:
        raise ValueError("No queda flanco en el diente: usa más dientes")
    return t


def _foot(t: dict, k: float) -> tuple[float, float]:
    """El pie, a un lado del hueco: `k` va de 90° (fondo) al ángulo de presión (donde empieza el flanco). Con el centro del hueco en el eje x."""
    r = t["z"] / 2
    u = t["b"] / math.tan(k)
    x, y = u + t["c"] * math.cos(k), r - t["b"] - t["c"] * math.sin(k)
    q, w = math.hypot(x, y), math.atan2(x, y) - (u - t["xc"]) / r
    return q * math.cos(w) * t["m"], q * math.sin(w) * t["m"]


def _turned(p, w):
    c, s = math.cos(w), math.sin(w)
    return p[0] * c - p[1] * s, p[0] * s + p[1] * c


def _cos(n: int) -> list[float]:
    """0…1, más apretados en las puntas: así la curva que pasa por ellos no ondula."""
    return [(1 - math.cos(math.pi * i / (n - 1))) / 2 for i in range(n)]


def half_tooth(t: dict, n: int = 15) -> dict:
    """Medio diente por debajo del eje x (el diente va centrado en él): pie y flanco, del fondo a la punta."""
    k = math.pi / t["z"]
    foot = [_turned(_foot(t, math.pi / 2 + (t["a"] - math.pi / 2) * s), -k) for s in _cos(n)]
    f0, f1 = (math.sqrt(max(0.0, (q / t["rb"]) ** 2 - 1)) for q in (t["form"], t["tip"]))
    side = []
    for s in _cos(n):
        f = f0 + (f1 - f0) * s
        w = -(t["th"] - (f - math.atan(f)))
        side.append(_turned((t["rb"] * math.hypot(1, f), 0.0), w))
    side[0] = foot[-1]
    return {"foot": foot, "side": side}


def outline(t: dict, n: int = 15) -> list[dict]:
    """El contorno entero, seguido y en contra del reloj: {"name", "kind": arc/curve, "p": puntos} (un arco: principio, medio y fin)."""
    h, z = half_tooth(t, n), round(t["z"])
    up = {k: [(x, -y) for x, y in reversed(v)] for k, v in h.items()}
    ring = lambda a, b, q: [a, _turned((q, 0.0), (_ang(a) + (_ang(b) - _ang(a)) % TAU / 2)), b]  # noqa: E731
    out = []
    for i in range(z):
        w = TAU * i / z
        at = lambda ps: [_turned(p, w) for p in ps]  # noqa: E731,B023
        nxt = _turned(h["foot"][0], TAU * ((i + 1) % z) / z)
        out += [{"name": f"foot{i + 1}a", "kind": "curve", "p": at(h["foot"])}, {"name": f"flank{i + 1}a", "kind": "curve", "p": at(h["side"])},
                {"name": f"tip{i + 1}", "kind": "arc", "p": at([h["side"][-1], (t["tip"], 0.0), up["side"][0]])},
                {"name": f"flank{i + 1}b", "kind": "curve", "p": at(up["side"])}, {"name": f"foot{i + 1}b", "kind": "curve", "p": at(up["foot"])}]
        last = _turned(up["foot"][-1], w)
        if math.dist(last, nxt) > 1e-6:
            out.append({"name": f"root{i + 1}", "kind": "arc", "p": ring(last, nxt, t["root"])})
    return out


def _ang(p) -> float:
    return math.atan2(p[1], p[0])


def rack_outline(m: float, z: int, a: float, gap: float, back: float, head: float = HEAD) -> list[dict]:
    """La cremallera: los dientes hacia +y con su línea primitiva en y = 0, `z` pasos a lo largo de x y centrada; `back` = lo que tiene debajo del pie."""
    j = gap / m
    c = _corner(a, j, ROUND)
    half = lambda y: math.pi / 4 - j / 4 - y * math.tan(a)  # noqa: E731  (medio diente a la altura y)
    if half(head) < TIP / 2:
        raise ValueError("Con ese ángulo o esa holgura los dientes acaban en punta")
    y0 = c * (1 - math.sin(a)) - FOOT                          # donde acaba el flanco
    cy, cx = c - FOOT, half(c - FOOT) + c / math.cos(a)        # el centro del redondeo
    k = (math.pi / 2 + a) / 2
    right = [(cx, -FOOT), (cx - c * math.cos(k), cy - c * math.sin(k)), (half(y0), y0), (half(head), head)]
    out, p = [], math.pi
    x0 = -z * p / 2
    seg = lambda n, *q: out.append({"name": n, "kind": "line" if len(q) == 2 else "arc", "p": [(x * m, y * m) for x, y in q]})  # noqa: E731
    low = -FOOT - back / m
    seg("back", (x0 + z * p, low), (x0, low))
    seg("end1", (x0, low), (x0, -FOOT))
    here = (x0, -FOOT)
    for i in range(z):
        o = x0 + p * (i + 0.5)
        f = [(o - x, y) for x, y in right]
        if math.dist(here, f[0]) > 1e-9:
            seg(f"root{i + 1}", here, f[0])
        else:
            f[0] = here
        seg(f"foot{i + 1}a", *f[:3])
        seg(f"flank{i + 1}a", f[2], f[3])
        g = [(o + x, y) for x, y in reversed(right)]
        seg(f"tip{i + 1}", f[3], g[0])
        seg(f"flank{i + 1}b", g[0], g[1])
        seg(f"foot{i + 1}b", *g[1:])
        here = g[3]
    if math.dist(here, (x0 + z * p, -FOOT)) > 1e-9:
        seg(f"root{z + 1}", here, (x0 + z * p, -FOOT))
        here = (x0 + z * p, -FOOT)
    seg("end2", here, (x0 + z * p, low))
    return out


# ------------------------------------------------------------------------------------------------ la pareja
def centers(t1: dict, z2: float, x2: float) -> tuple[float, float]:
    """(distancia entre centros sin juego, ángulo con que trabajan). Sin corrección, o si se compensan, es m · (z1 + z2) / 2."""
    a, z = t1["a"], t1["z"] + z2
    s = t1["x"] + x2
    if abs(s) < 1e-12:
        return t1["m"] * z / 2, a
    aw = uninv(inv(a) + 2 * math.tan(a) * s / z)
    return t1["m"] * z / 2 * math.cos(a) / math.cos(aw), aw


def overlap(t1: dict, t2: dict, d: float, aw: float) -> float:
    """Cuántos dientes tocan a la vez, de media: por debajo de 1, a ratos ninguno."""
    return (sum(math.sqrt(t["tip"] ** 2 - t["rb"] ** 2) for t in (t1, t2)) - d * math.sin(aw)) / (math.pi * t1["m"] * math.cos(t1["a"]))


def partner(t1: dict, z2: float, gap: float, shift=None) -> tuple[dict, float, float]:
    """(la rueda que engrana con `t1`, la distancia entre centros, cuántos dientes tocan)."""
    a, m = t1["a"], t1["m"]
    c = None
    if shift is None:
        need, c = no_undercut(z2, a, gap / m)
        x2 = need
        if t1["x"] > 0:                                        # si se puede, se compensa: la distancia es la de siempre
            k = _least(z2, a, gap / m, -t1["x"])
            if k is not None:
                x2, c = -t1["x"], k
    else:
        x2, c = shift, _least(z2, a, gap / m, shift)
    d, aw = centers(t1, z2, x2)
    cut = max(0.0, t1["x"] + x2 - (d / m - (t1["z"] + z2) / 2))
    t2 = tooth(m, z2, a, x2, gap, cut, c)
    room = d * math.sin(aw) - math.sqrt(max(0.0, t1["form"] ** 2 - t1["rb"] ** 2))
    t2["tip"] = min(t2["tip"], math.hypot(t2["rb"], max(0.0, room)))       # su punta no baja de donde empieza el flanco del otro
    n = overlap(t1, t2, d, aw)
    if n < 1.0:
        raise ValueError(f"Con {mm(t1['z'])} y {mm(z2)} dientes, a ratos no se tocan: pon más dientes o menos ángulo de presión")
    for one, two in ((t1, t2), (t2, t1)):                      # la punta de uno no puede rascar el pie del otro
        low = d * math.sin(aw) - math.sqrt(two["tip"] ** 2 - two["rb"] ** 2)
        if low < 0 or math.hypot(one["rb"], low) < one["form"] - 1e-6 * m or d - two["tip"] - one["root"] < 0.05 * m:
            raise ValueError(f"Con {mm(t1['z'])} y {mm(z2)} dientes, la punta de uno roza el pie del otro: pon más dientes")
    return t2, d, n


# ------------------------------------------------------------------------------------------------ la operación
def _size(v, vals, what) -> float:
    n = PA.number(v, vals)
    if not math.isfinite(n) or n <= 0:
        raise ValueError(f"{what} tiene que ser mayor que cero")
    return n


def _count(v, vals, least: int) -> int:
    n = PA.number(v, vals)
    if not math.isfinite(n) or abs(n - round(n)) > 1e-9:
        raise ValueError("El número de dientes tiene que ser entero")
    if not least <= n <= 400:
        raise ValueError(f"Un engranaje de estos lleva entre {least} y 400 dientes")
    return round(n)


def resolve(f: dict, vals: dict, mate: dict | None = None) -> dict:
    """Lo que necesita el motor. `mate` = la otra rueda, ya resuelta. `pose` = dónde va, en su plano: origen, x y eje."""
    kind = f.get("gear", "spur")
    if kind not in KINDS:
        raise ValueError(f"No conozco el engranaje «{kind}»")
    s = {"gear": kind, "width": _size(f["width"], vals, "El ancho")}
    if mate is None:
        s["module"] = _size(f["module"], vals, "El módulo")
        deg = PA.number(f.get("angle", 20), vals)
        if not 10 <= deg <= 30:
            raise ValueError("El ángulo de presión va de 10 a 30 grados (lo normal es 20)")
        s["angle"], s["gap"] = deg, PA.number(f.get("gap") or 0, vals)
        if not 0 <= s["gap"] < s["module"]:
            raise ValueError("La holgura va de cero a menos de un módulo")
        s["plane"], s["offset"] = f.get("plane", "XY"), PA.number(f.get("offset") or 0, vals)
    else:
        if mate["gear"] != "spur":
            raise ValueError("Solo se empareja con un engranaje recto")
        s.update({k: mate[k] for k in ("module", "angle", "gap", "plane", "offset")})
    m, a, gap = s["module"], math.radians(s["angle"]), s["gap"]
    x = None if f.get("shift") in (None, "") else PA.number(f["shift"], vals)
    way = math.radians(PA.number(f.get("dir") or 0, vals))
    if kind == "rack":
        n = s["teeth"] = _count(f["teeth"], vals, 1)
        s["back"] = _size(f.get("back") or m, vals, "El grueso de la cremallera")
        head = HEAD
        if mate:                                               # su punta no baja de donde empieza el flanco de la rueda
            t1 = mate["tooth"]
            head = min(HEAD, t1["x"] + (t1["r"] * math.sin(a) - math.sqrt(max(0.0, t1["form"] ** 2 - t1["rb"] ** 2))) * math.sin(a) / m)
            if head < 0.8 * HEAD:
                raise ValueError("La cremallera rascaría el pie de esa rueda: pon más dientes en la rueda o quítale la corrección")
        s["outline"] = rack_outline(m, n, a, gap, s["back"], head)
        if mate is None:
            at, turn = _at(f, vals)
            s["pose"] = [[*at, 0.0], [math.cos(turn), math.sin(turn), 0.0], [0.0, 0.0, 1.0]]
        else:
            o = mate["pose"]
            u, along = (math.cos(way), math.sin(way)), (-math.sin(way), math.cos(way))   # hacia la cremallera; y su x
            q = t1["r"] + t1["x"] * m
            k = _phase(way - _ang(o[1]), t1["z"])              # el diente de la rueda, en pasos, respecto de esa dirección
            slide = (-k * math.pi + (0 if n % 2 == 0 else math.pi / 2)) * m
            slide -= math.pi * m * round(slide / (math.pi * m))
            s["pose"] = [[o[0][0] + u[0] * q + along[0] * slide, o[0][1] + u[1] * q + along[1] * slide, o[0][2]], [*along, 0.0], [0.0, 0.0, 1.0]]
            s["centers"] = q
        return s
    z = s["teeth"] = _count(f["teeth"], vals, 6)
    if mate is None:
        need, c = no_undercut(z, a, gap / m)
        t = tooth(m, z, a, need if x is None else x, gap, 0.0, c if x is None else _least(z, a, gap / m, x))
        at, turn = _at(f, vals)
        s["pose"] = [[*at, 0.0], [math.cos(turn), math.sin(turn), 0.0], [0.0, 0.0, 1.0]]
    else:
        t, d, s["contact"] = partner(mate["tooth"], z, gap, x)
        s["centers"] = d
        o = mate["pose"]
        turn = way + math.pi - (0.5 - _phase(way - _ang(o[1]), mate["teeth"])) * TAU / z
        s["pose"] = [[o[0][0] + d * math.cos(way), o[0][1] + d * math.sin(way), o[0][2]], [math.cos(turn), math.sin(turn), 0.0], [0.0, 0.0, 1.0]]
    s["tooth"], s["outline"] = t, outline(t)
    s["bore"] = None if f.get("bore") in (None, "", 0) else _size(f["bore"], vals, "El agujero")
    if s["bore"] and s["bore"] / 2 > t["root"] - 1e-3:
        raise ValueError(f"El agujero de {mm(s['bore'])} mm se come los dientes: el fondo está en {mm(2 * t['root'])} mm")
    return s


def _at(f: dict, vals: dict) -> tuple[list, float]:
    return [PA.number(c, vals) for c in f.get("at") or (0, 0)], math.radians(PA.number(f.get("turn") or 0, vals))


def _phase(w: float, z: float) -> float:
    """Cuántos pasos, de −½ a ½, hay desde un diente hasta la dirección `w`."""
    k = w * z / TAU
    return k - round(k)

"""Optimizador de trazados del SVG limpio (paso 8 de `sanitize`): menos nodos y menos bytes sin cambiar el dibujo
más allá de una tolerancia.

- `parse` lee un `d` (M L H V C S Q T Z, absolutos y relativos; con arcos devuelve None y no se toca).
- `simplify` quita segmentos vacíos, pasa a recta las curvas que lo son, junta rectas casi alineadas
  (Douglas–Peucker) y en cada tramo de curvas sin esquinas junta curvas vecinas (`_merge`, De Casteljau al revés)
  mientras la nueva pase a menos de la tolerancia de las que sustituye.
- `to_d` lo escribe compacto (relativo, sin letras repetidas, a `decimals`) calculando cada paso desde los puntos
  ya redondeados, para que el redondeo no se acumule. `to_abs` lo vuelve a «M x y C … L … Z» absoluto, el único
  que entiende Graphics (`graphics_engine.parse_path`).
Sin Qt.
"""
from __future__ import annotations

import math
import re

import numpy as np

VERSION = 1          # entra en la clave del caché: un optimizador nuevo no reutiliza resultados de otro
CORNER_DEG = 25.0    # más giro que esto entre dos segmentos = esquina (no se suaviza a través de ella)

_TOK = re.compile(r"[MmLlHhVvCcSsQqTtZzAa]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")
_ARGS = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "Z": 0, "A": 7}


# ------------------------------------------------------------------ lectura
def parse(d: str) -> list[dict] | None:
    """`d` → [{"start": (x, y), "segs": [("L", p) | ("C", c1, c2, p)], "closed": bool}] en absoluto."""
    toks = _TOK.findall(d or "")
    subs: list[dict] = []
    cur = None
    x = y = sx = sy = 0.0
    last_c2 = last_q = None   # para S y T
    i, cmd = 0, None
    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t
            i += 1
            if cmd in "Zz":
                if cur is not None:
                    cur["closed"] = True
                    x, y = sx, sy
                    cur = None
                last_c2 = last_q = None
                continue
            if cmd in "Aa":
                return None
            continue
        if cmd is None:
            return None
        n = _ARGS[cmd.upper()]
        try:
            v = [float(s) for s in toks[i:i + n]]
        except ValueError:
            return None
        if len(v) < n or any(isinstance(s, str) and s.isalpha() for s in toks[i:i + n]):
            return None
        i += n
        rel = cmd.islower()
        up = cmd.upper()
        if up in "MLT":
            px, py = (x + v[0], y + v[1]) if rel else (v[0], v[1])
        if up == "M":
            cur = {"start": (px, py), "segs": [], "closed": False}
            subs.append(cur)
            x, y, sx, sy = px, py, px, py
            cmd = "l" if rel else "L"
            last_c2 = last_q = None
            continue
        if cur is None:   # dibujar tras Z sin M: empieza en el punto de inicio
            cur = {"start": (x, y), "segs": [], "closed": False}
            subs.append(cur)
            sx, sy = x, y
        if up in "HV":
            px, py = x, y
            if up == "H":
                px = x + v[0] if rel else v[0]
            else:
                py = y + v[0] if rel else v[0]
            up = "L"
        if up == "L":
            cur["segs"].append(("L", (px, py)))
            last_c2 = last_q = None
        elif up in "CS":
            o = (x, y) if rel else (0.0, 0.0)
            if up == "C":
                c1 = (o[0] + v[0], o[1] + v[1])
                c2, p = (o[0] + v[2], o[1] + v[3]), (o[0] + v[4], o[1] + v[5])
            else:
                c1 = (2 * x - last_c2[0], 2 * y - last_c2[1]) if last_c2 else (x, y)
                c2, p = (o[0] + v[0], o[1] + v[1]), (o[0] + v[2], o[1] + v[3])
            cur["segs"].append(("C", c1, c2, p))
            last_c2, last_q = c2, None
            px, py = p
        else:   # Q y T → cúbica
            o = (x, y) if rel else (0.0, 0.0)
            if up == "Q":
                q, p = (o[0] + v[0], o[1] + v[1]), (o[0] + v[2], o[1] + v[3])
            else:
                q = (2 * x - last_q[0], 2 * y - last_q[1]) if last_q else (x, y)
                p = (px, py)
            c1 = (x + 2 / 3 * (q[0] - x), y + 2 / 3 * (q[1] - y))
            c2 = (p[0] + 2 / 3 * (q[0] - p[0]), p[1] + 2 / 3 * (q[1] - p[1]))
            cur["segs"].append(("C", c1, c2, p))
            last_q, last_c2 = q, None
            px, py = p
        x, y = px, py
    if not all(math.isfinite(c) for s in subs for c in _coords(s)):
        return None
    return subs


def _coords(sub):
    yield from sub["start"]
    for seg in sub["segs"]:
        for q in seg[1:]:
            yield from q


def count(subs: list[dict]) -> int:
    """Nodos como los cuenta `sanitize`: un comando por segmento, más M y Z."""
    return sum(len(s["segs"]) + 1 + (1 if s["closed"] else 0) for s in subs)


# ------------------------------------------------------------------ simplificar
def _dist_seg(p, a, b) -> float:
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    L2 = dx * dx + dy * dy
    if L2 < 1e-18:
        return math.hypot(p[0] - ax, p[1] - ay)
    t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L2))
    return math.hypot(p[0] - ax - t * dx, p[1] - ay - t * dy)


def _dp(pts: list, tol: float) -> list:
    """Douglas–Peucker: conserva los extremos."""
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        best, k = -1.0, -1
        for j in range(a + 1, b):
            dd = _dist_seg(pts[j], pts[a], pts[b])
            if dd > best:
                best, k = dd, j
        if k > 0 and best > tol:
            keep[k] = True
            stack += [(a, k), (k, b)]
    return [p for p, kk in zip(pts, keep) if kk]


_BASIS: dict[int, np.ndarray] = {}


def _bez(p0, c1, c2, p3, n):
    """n puntos de la cúbica, a t repartido; la base de Bernstein se guarda por n."""
    m = _BASIS.get(n)
    if m is None:
        t = np.linspace(0, 1, n)[:, None]
        m = _BASIS[n] = np.hstack([(1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3])
    return m @ np.array((p0, c1, c2, p3), float)


def _dir(a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy)
    return (dx / n, dy / n) if n > 1e-9 else None


def _tangents(p0, seg):
    """Dirección al salir de p0 y al llegar al final del segmento."""
    if seg[0] == "L":
        d = _dir(p0, seg[1])
        return d, d
    _, c1, c2, p = seg
    out = _dir(p0, c1) or _dir(p0, c2) or _dir(p0, p)
    inn = _dir(c2, p) or _dir(c1, p) or _dir(p0, p)
    return out, inn


def _smooth(a_in, b_out) -> bool:
    if a_in is None or b_out is None:
        return False
    dot = max(-1.0, min(1.0, a_in[0] * b_out[0] + a_in[1] * b_out[1]))
    return math.degrees(math.acos(dot)) <= CORNER_DEG


REPARAM = 2          # pasos de reparametrización por intento (Schneider hace hasta 20)
PER = 5              # muestras por curva original al medir el error
MAX_MERGE = 16       # curvas originales que puede sustituir una sola (acota el coste de medir el error)


def _merge(p0, a, b):
    """Dos cúbicas seguidas y suaves → una: deshace la subdivisión de De Casteljau con t = proporción de longitud."""
    la = math.dist(p0, a[1]) + math.dist(a[1], a[2]) + math.dist(a[2], a[3])
    lb = math.dist(a[3], b[1]) + math.dist(b[1], b[2]) + math.dist(b[2], b[3])
    if la + lb < 1e-9:
        return None
    t = la / (la + lb)
    if t < 1e-3 or t > 1 - 1e-3:
        return None
    m1 = (p0[0] + (a[1][0] - p0[0]) / t, p0[1] + (a[1][1] - p0[1]) / t)
    e = b[3]
    m2 = (e[0] + (b[2][0] - e[0]) / (1 - t), e[1] + (b[2][1] - e[1]) / (1 - t))
    return ("C", m1, m2, e)


def _to_poly(P: np.ndarray, Q: np.ndarray):
    """Distancia² de cada punto de P a la polilínea Q, y el parámetro 0..1 de Q donde cae."""
    A, AB = Q[:-1], Q[1:] - Q[:-1]
    L2 = np.maximum((AB * AB).sum(1), 1e-18)
    t = np.clip((((P[:, None, :] - A[None]) * AB[None]).sum(-1)) / L2, 0, 1)
    d2 = ((P[:, None, :] - A[None] - t[..., None] * AB[None]) ** 2).sum(-1)
    k = d2.argmin(1)
    r = np.arange(len(P))
    return d2[r, k], (k + t[r, k]) / (len(Q) - 1)


def _err(pts: np.ndarray, p0, c, tol: float, with_u: bool = False):
    """Distancia máxima entre las curvas originales (sus puntos `pts`) y la candidata, en los dos sentidos: los
    originales a la candidata y la candidata a los originales (bucles, pasarse de largo). Con `with_u`, también el
    parámetro del punto más cercano de cada original (para reparametrizar)."""
    q = _bez(p0, c[1], c[2], c[3], max(12, len(pts)))
    d2, u = _to_poly(pts, q)
    e = float(math.sqrt(d2.max()))
    if e <= tol:   # el otro sentido solo si este pasa: casi todos los intentos que fallan lo hacen aquí
        back, _ = _to_poly(q, pts)
        e = max(e, float(math.sqrt(back.max())))
    return (e, u) if with_u else e


def _lsq(pts: np.ndarray, t1, t2, u=None):
    """Una cúbica por mínimos cuadrados con los extremos y sus tangentes fijos (paso de Schneider, 1990); `u` =
    parámetro de cada punto (por defecto, la longitud de cuerda)."""
    if t1 is None or t2 is None:
        return None
    p0, p3 = pts[0], pts[-1]
    d = np.sqrt(((pts[1:] - pts[:-1]) ** 2).sum(1))
    tot = d.sum()
    if tot < 1e-9:
        return None
    if u is None:
        u = np.concatenate([[0.0], np.cumsum(d) / tot])
    u = np.asarray(u, float)[:, None]
    b0, b1, b2, b3 = (1 - u) ** 3, 3 * (1 - u) ** 2 * u, 3 * (1 - u) * u * u, u ** 3
    t1, t2 = np.asarray(t1), np.asarray(t2)
    A1, A2 = b1 * t1, b2 * t2
    tmp = pts - (b0 + b1) * p0 - (b2 + b3) * p3
    c00, c01, c11 = (A1 * A1).sum(), (A1 * A2).sum(), (A2 * A2).sum()
    x0, x1 = (A1 * tmp).sum(), (A2 * tmp).sum()
    det = c00 * c11 - c01 * c01
    if abs(det) < 1e-12:
        return None
    a1, a2 = (x0 * c11 - x1 * c01) / det, (c00 * x1 - c01 * x0) / det
    if a1 < 1e-6 * tot or a2 < 1e-6 * tot:
        return None
    return ("C", tuple(p0 + a1 * t1), tuple(p3 + a2 * t2), tuple(p3))


def _fit(start, cur, s, pts, t_out, tol):
    """La mejor de: juntar al revés de De Casteljau, o mínimos cuadrados con un paso de reparametrización."""
    c = _merge(start, cur, s)
    if c is not None and _err(pts, start, c, tol) <= tol:
        return c
    t_in = _dir(s[3], s[2]) or _dir(s[3], s[1])
    c = _lsq(pts, t_out, t_in)
    if c is None:
        return None
    e, u = _err(pts, start, c, tol, with_u=True)
    if e <= tol:
        return c
    for _ in range(REPARAM):
        if e > tol * 4:
            return None
        c = _lsq(pts, t_out, t_in, u)
        if c is None:
            return None
        e, u = _err(pts, start, c, tol, with_u=True)
        if e <= tol:
            return c
    return None


def _refit(p0, segs, tol):
    """Tramo de curvas sin esquinas → menos curvas: junta cada una con la siguiente mientras el resultado pase a
    menos de `tol` de todas las originales que sustituye."""
    out = []
    start = p0
    cur, n, pts = segs[0], 1, _bez(p0, *segs[0][1:], PER)
    t_out = _tangents(p0, segs[0])[0]
    for s in segs[1:]:
        if n < MAX_MERGE:
            more = np.concatenate([pts, _bez(cur[3], *s[1:], PER)[1:]])
            cand = _fit(start, cur, s, more, t_out, tol)
            if cand is not None:
                cur, n, pts = ("C", tuple(cand[1]), tuple(cand[2]), tuple(s[3])), n + 1, more
                continue
        out.append(cur)
        start = cur[3]
        cur, n, pts = s, 1, _bez(start, *s[1:], PER)
        t_out = _tangents(start, s)[0]
    out.append(cur)
    return out


def _simplify_one(sub: dict, tol: float) -> dict:
    p0 = sub["start"]
    segs = []
    q = p0
    for s in sub["segs"]:          # 1. sin segmentos vacíos; curvas que son rectas → rectas
        p = s[-1]
        if s[0] == "C":
            if max(_dist_seg(s[1], q, p), _dist_seg(s[2], q, p)) <= tol * 0.5:
                s = ("L", p)
        if math.hypot(p[0] - q[0], p[1] - q[1]) < 1e-9 and (s[0] == "L" or max(
                math.hypot(s[1][0] - q[0], s[1][1] - q[1]), math.hypot(s[2][0] - q[0], s[2][1] - q[1])) <= tol):
            continue
        segs.append(s)
        q = p
    # 2. tramos: rectas seguidas y curvas sin esquinas
    out, i, q = [], 0, p0
    while i < len(segs):
        j = i + 1
        if segs[i][0] == "L":
            while j < len(segs) and segs[j][0] == "L":
                j += 1
            pts = _dp([q] + [s[1] for s in segs[i:j]], tol)
            out += [("L", p) for p in pts[1:]]
        else:
            prev = q
            _, end_in = _tangents(prev, segs[i])
            prev = segs[i][3]
            while j < len(segs) and segs[j][0] == "C":
                nxt_out, nxt_in = _tangents(prev, segs[j])
                if not _smooth(end_in, nxt_out):
                    break
                end_in, prev = nxt_in, segs[j][3]
                j += 1
            run = segs[i:j]
            out += _refit(q, run, tol) if len(run) > 1 else run
        q = segs[j - 1][-1]
        i = j
    if sub["closed"] and out and out[-1][0] == "L" and math.hypot(out[-1][1][0] - p0[0], out[-1][1][1] - p0[1]) < 1e-9:
        out.pop()                  # la Z ya cierra
    return {"start": p0, "segs": out, "closed": sub["closed"]}


def simplify(subs: list[dict], tol: float) -> list[dict]:
    if tol <= 0:
        return subs
    return [_simplify_one(s, tol) for s in subs]


# ------------------------------------------------------------------ escritura
def _num(v: int, scale: int, dec: int) -> str:
    if v == 0:
        return "0"
    s = f"{abs(v) / scale:.{dec}f}".rstrip("0").rstrip(".") if dec else str(abs(v))
    if s.startswith("0."):
        s = s[1:]
    return ("-" if v < 0 else "") + s


def to_d(subs: list[dict], decimals: int = 1) -> str:
    """Compacto: relativo, sin letras repetidas, a `decimals` decimales."""
    scale = 10 ** decimals
    rnd = lambda p: (round(p[0] * scale), round(p[1] * scale))  # noqa: E731
    parts: list[str] = []
    last_cmd = None
    cx = cy = 0

    def emit(cmd, vals):
        nonlocal last_cmd
        txt = []
        for v in vals:
            s = _num(v, scale, decimals)
            if txt and not s.startswith("-"):
                txt.append(" ")
            txt.append(s)
        body = "".join(txt)
        if cmd != last_cmd:
            parts.append(cmd + body)
        else:
            parts.append((" " if not body.startswith("-") else "") + body)
        last_cmd = cmd

    for s in subs:
        sx, sy = rnd(s["start"])
        if parts:
            emit("m", (sx - cx, sy - cy))
        else:
            emit("M", (sx, sy))
        last_cmd = "l" if len(parts) > 1 else "M"   # tras m los pares sueltos son l; tras M serían L absolutos
        cx, cy = sx, sy
        for seg in s["segs"]:
            if seg[0] == "L":
                px, py = rnd(seg[1])
                emit("l", (px - cx, py - cy))
            else:
                (ax, ay), (bx, by), (px, py) = rnd(seg[1]), rnd(seg[2]), rnd(seg[3])
                emit("c", (ax - cx, ay - cy, bx - cx, by - cy, px - cx, py - cy))
            cx, cy = px, py
        if s["closed"]:
            parts.append("z")
            last_cmd = "z"
            cx, cy = sx, sy
    return "".join(parts)


def to_abs(d: str) -> str | None:
    """Cualquier `d` sin arcos → «M x y C … L … Z» absoluto con espacios (lo que lee Graphics)."""
    subs = parse(d)
    if subs is None:
        return None
    def f(v):
        t = f"{v:.2f}".rstrip("0").rstrip(".")
        return "0" if t in ("-0", "") else t
    out = []
    for s in subs:
        out.append(f"M {f(s['start'][0])} {f(s['start'][1])}")
        for seg in s["segs"]:
            out.append(" ".join([seg[0]] + [f(c) for q in seg[1:] for c in q]))
        if s["closed"]:
            out.append("Z")
    return " ".join(out)

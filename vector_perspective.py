"""Reglas de perspectiva de Vector (sin Qt): 1, 2 o 3 puntos de fuga.

`doc["perspective"]` = None o {"mode": 1|2|3, "vps": [[x, y], …]} en coordenadas del mundo (pasa por el historial,
como las guías). Lo que se ve y si los trazos se pegan va en `doc["view"]` («persp», «persp_snap»).

Direcciones de cada modo, como en las reglas de perspectiva de los programas de dibujo:
- 1 punto: hacia el punto de fuga, horizontal y vertical.
- 2 puntos: hacia cada punto de fuga y vertical.
- 3 puntos: hacia cada uno de los tres.
El horizonte es la recta de los dos primeros puntos (horizontal en el de 1 punto)."""
from __future__ import annotations

import math

MODES = {1: "1 punto", 2: "2 puntos", 3: "3 puntos"}
COLORS = ("#E5484D", "#3E8EF7", "#30A46C")  # un color por punto de fuga
LOCK_PX = 8.0  # recorrido en pantalla con que el trazo elige su dirección


def make(mode: int, ab: dict) -> dict:
    """Perspectiva nueva centrada en la mesa `ab` ({x, y, w, h}) con el horizonte algo por encima del centro."""
    mode = mode if mode in MODES else 2
    x, y, w, h = float(ab["x"]), float(ab["y"]), float(ab["w"]), float(ab["h"])
    hy = y + h * 0.42
    if mode == 1:
        vps = [[x + w / 2, hy]]
    else:
        vps = [[x - w * 0.3, hy], [x + w * 1.3, hy]]
        if mode == 3:
            vps.append([x + w / 2, y + h * 2.4])
    return {"mode": mode, "vps": vps}


def normalize(p) -> dict | None:
    if not isinstance(p, dict):
        return None
    try:
        mode = int(p.get("mode", 0))
        vps = [[float(q[0]), float(q[1])] for q in p.get("vps", [])]
    except (TypeError, ValueError, IndexError):
        return None
    if mode not in MODES or len(vps) < mode:
        return None
    return {"mode": mode, "vps": vps[:mode]}


def with_mode(p: dict | None, mode: int, ab: dict) -> dict:
    """Cambia el número de puntos conservando los que ya había (el horizonte no se mueve)."""
    p = normalize(p)
    if p is None:
        return make(mode, ab)
    new = make(mode, ab)
    vps = [list(q) for q in p["vps"]]
    if mode == 1:
        if len(vps) >= 2:  # el punto central del horizonte que había
            vps = [[(vps[0][0] + vps[1][0]) / 2, (vps[0][1] + vps[1][1]) / 2]]
        return {"mode": 1, "vps": vps[:1]}
    if len(vps) == 1:  # de 1 a 2: dos puntos en el mismo horizonte, a los lados
        cx, hy = vps[0]
        half = (new["vps"][1][0] - new["vps"][0][0]) / 2
        vps = [[cx - half, hy], [cx + half, hy]]
    if mode == 3 and len(vps) < 3:
        vps.append(new["vps"][2])
    return {"mode": mode, "vps": vps[:mode]}


def move_vp(p: dict, i: int, x: float, y: float, keep_level: bool = True) -> dict:
    """Mueve el punto i. Con `keep_level`, los dos del horizonte suben y bajan juntos (horizonte recto)."""
    vps = [list(q) for q in p["vps"]]
    vps[i] = [float(x), float(y)]
    if keep_level and p["mode"] >= 2 and i in (0, 1):
        vps[1 - i][1] = float(y)
    return {"mode": p["mode"], "vps": vps}


def horizon(p: dict) -> tuple[tuple[float, float], tuple[float, float]]:
    """(punto, dirección unitaria) del horizonte."""
    vps = p["vps"]
    if p["mode"] == 1:
        return (vps[0][0], vps[0][1]), (1.0, 0.0)
    (ax, ay), (bx, by) = vps[0], vps[1]
    L = math.hypot(bx - ax, by - ay)
    if L < 1e-9:
        return (ax, ay), (1.0, 0.0)
    return (ax, ay), ((bx - ax) / L, (by - ay) / L)


def directions(p: dict, x: float, y: float) -> list[tuple[str, float, float]]:
    """Direcciones (unitarias) que puede seguir un trazo que pasa por (x, y): ("vp", i), "h" o "v"."""
    out = []
    for i, (vx, vy) in enumerate(p["vps"]):
        L = math.hypot(vx - x, vy - y)
        if L > 1e-6:
            out.append((f"vp{i}", (vx - x) / L, (vy - y) / L))
    if p["mode"] == 1:
        out.append(("h", 1.0, 0.0))
    if p["mode"] in (1, 2):
        out.append(("v", 0.0, 1.0))
    return out


def pick(p: dict, x0: float, y0: float, x1: float, y1: float) -> tuple[str, float, float] | None:
    """La dirección más parecida a (x0, y0) → (x1, y1), sin importar el sentido."""
    dx, dy = x1 - x0, y1 - y0
    L = math.hypot(dx, dy)
    if L < 1e-9:
        return None
    best, bc = None, -1.0
    for d in directions(p, x0, y0):
        c = abs(d[1] * dx + d[2] * dy) / L
        if c > bc:
            best, bc = d, c
    return best


def project(x0: float, y0: float, d, x: float, y: float) -> tuple[float, float]:
    """(x, y) llevado a la recta que pasa por (x0, y0) con la dirección d."""
    t = (x - x0) * d[1] + (y - y0) * d[2]
    return x0 + d[1] * t, y0 + d[2] * t


def constrain(p: dict, x0: float, y0: float, x1: float, y1: float) -> tuple[float, float]:
    d = pick(p, x0, y0, x1, y1)
    return (x1, y1) if d is None else project(x0, y0, d, x1, y1)


def rays(p: dict, box, n: int = 14) -> list[tuple[int, float, float, float, float]]:
    """Rayos de guía de cada punto de fuga que cruzan `box` (x0, y0, x1, y1): (punto, x0, y0, x1, y1).
    Repartidos por igual en el ángulo con que se ve la caja desde el punto (si el punto está dentro, la vuelta
    entera). La recta acaba lejos: quien pinta recorta."""
    bx0, by0, bx1, by1 = box
    far = 4.0 * (abs(bx1 - bx0) + abs(by1 - by0)) + 1.0
    out = []
    for i, (vx, vy) in enumerate(p["vps"]):
        far_i = far + math.hypot(vx - (bx0 + bx1) / 2, vy - (by0 + by1) / 2)
        if bx0 <= vx <= bx1 and by0 <= vy <= by1:
            angs = [2 * math.pi * k / (2 * n) for k in range(2 * n)]
        else:
            a = [math.atan2(cy - vy, cx - vx) for cx, cy in ((bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1))]
            ref = a[0]
            rel = [((t - ref + math.pi) % (2 * math.pi)) - math.pi for t in a]
            lo, hi = min(rel), max(rel)
            angs = [ref + lo + (hi - lo) * (k + 0.5) / n for k in range(n)]
        for t in angs:
            out.append((i, vx, vy, vx + far_i * math.cos(t), vy + far_i * math.sin(t)))
    return out


def vp_at(p: dict, x: float, y: float, tol: float) -> int | None:
    best, bd = None, tol
    for i, (vx, vy) in enumerate(p["vps"]):
        dd = math.hypot(vx - x, vy - y)
        if dd <= bd:
            best, bd = i, dd
    return best


class Lock:
    """Un trazo a mano alzada que sigue la perspectiva: hasta recorrer `min_len` se dibuja libre; luego elige la
    dirección y todo el trazo (también lo de antes) va por esa recta."""

    def __init__(self, p: dict, x0: float, y0: float, min_len: float):
        self.p, self.x0, self.y0, self.min_len = p, x0, y0, min_len
        self.d = None

    def feed(self, x: float, y: float) -> bool:
        """→ True cuando acaba de elegir dirección (hay que proyectar lo ya dibujado)."""
        if self.d is None and math.hypot(x - self.x0, y - self.y0) >= self.min_len:
            self.d = pick(self.p, self.x0, self.y0, x, y)
            return self.d is not None
        return False

    def apply(self, x: float, y: float) -> tuple[float, float]:
        return (x, y) if self.d is None else project(self.x0, self.y0, self.d, x, y)

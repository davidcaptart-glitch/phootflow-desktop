"""Los seis movimientos preparados y las curvas (sin Qt).

Una **curva** es una Bézier de (0, 0) a (1, 1): `[x1, y1, x2, y2]` o uno de los nombres de `EASES`. Las cuentas de siempre
de Graphics (la entrada suave y el rebote) son exactamente dos de ellas, así que aquí no hay fórmulas aparte.

Un **movimiento** = {kind, dur, ease, dir, dist, amount, spin}, en uno de los tres momentos de una capa:
    in   al entrar     loop   mientras está     out   al salir (la entrada al revés)
`state` junta los tres en un instante: opacidad, desplazamiento, tamaño, giro, letras y trazo.

`GRAPHICS` dice qué movimiento de aquí es cada animación de `graphics_engine.ANIMS`; `graphics_state` da lo mismo que
su `anim_state`, número a número.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

KINDS = {"slide": "Deslizar", "fade": "Aparecer", "grow": "Crecer", "turn": "Girar", "letters": "Letra a letra",
         "draw": "Dibujarse"}
MOMENTS = {"in": "Entrada", "loop": "Mientras", "out": "Salida"}
DIRS = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}      # de dónde viene, y a dónde se va

_BACK = 1.70158                                  # lo que se pasa el rebote: el de Graphics
EASES = {"linear": (1 / 3, 1 / 3, 2 / 3, 2 / 3),
         "smooth": (0.42, 0.0, 0.58, 1.0),       # suave al salir y al llegar: entre dos puntos
         "out": (1 / 3, 1.0, 2 / 3, 1.0),        # llega frenando: la de los movimientos
         "bounce": (1 / 3, (_BACK + 3) / 3, 2 / 3, 1.0)}
EASE_NAMES = {"linear": "Recta", "smooth": "Suave", "out": "Suave", "bounce": "Rebote"}
Y_LIM = (-2.0, 3.0)

DUR = {"in": 0.7, "loop": 2.0, "out": 0.5}
SLIDE = (0.15, 0.08)          # lo que recorre de fábrica: 15 % del ancho o 8 % del alto
LETTER_STEP = 0.35            # cuándo empieza la siguiente letra, en partes de lo que tarda una


# ------------------------------------------------------------------ curvas
def clean_ease(e, default: str = "smooth"):
    if isinstance(e, str):
        return e if e in EASES else default
    try:
        x1, y1, x2, y2 = (float(v) for v in e)
    except (TypeError, ValueError):
        return default
    if not all(map(math.isfinite, (x1, y1, x2, y2))):
        return default
    c = lambda v, a, b: min(b, max(a, v))  # noqa: E731
    return [c(x1, 0.0, 1.0), c(y1, *Y_LIM), c(x2, 0.0, 1.0), c(y2, *Y_LIM)]


def handles(e) -> tuple[float, float, float, float]:
    return EASES[e] if isinstance(e, str) else tuple(e)


def ease(e, p: float) -> float:
    """Cuánto se lleva hecho cuando ha pasado `p` (0…1) del tiempo; un rebote pasa de 1."""
    if p <= 0:
        return 0.0
    if p >= 1:
        return 1.0
    x1, y1, x2, y2 = handles(e)
    s = p
    if abs(x1 - 1 / 3) > 1e-9 or abs(x2 - 2 / 3) > 1e-9:
        lo, hi = 0.0, 1.0
        for _ in range(40):          # Newton dentro de un intervalo: siempre acaba
            x = ((1 - 3 * x2 + 3 * x1) * s + 3 * x2 - 6 * x1) * s * s + 3 * x1 * s
            if abs(x - p) < 1e-10:
                break
            lo, hi = (s, hi) if x < p else (lo, s)
            d = (3 * (1 - 3 * x2 + 3 * x1) * s + 2 * (3 * x2 - 6 * x1)) * s + 3 * x1
            n = s - (x - p) / d if abs(d) > 1e-9 else -1.0
            s = n if lo < n < hi else (lo + hi) / 2
    return ((1 - 3 * y2 + 3 * y1) * s + 3 * y2 - 6 * y1) * s * s + 3 * y1 * s


def overshoots(e) -> bool:
    _, y1, _, y2 = handles(e)
    return max(y1, y2) > 1.0 + 1e-9


# ------------------------------------------------------------------ movimientos
def _num(v, d, lo, hi):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return d
    return min(hi, max(lo, v)) if math.isfinite(v) else d


def new_move(kind: str, moment: str = "in", **kw) -> dict:
    m = clean_move(dict({"kind": kind}, **kw), moment)
    if m is None:
        raise KeyError(kind)
    return m


def clean_move(m, moment: str) -> dict | None:
    """El movimiento con lo que falte; None si no se entiende. `dist` y `amount` None = lo de fábrica."""
    if not isinstance(m, dict) or m.get("kind") not in KINDS:
        return None
    out = dict(m)
    out["dur"] = _num(m.get("dur"), DUR[moment], 0.04, 60.0)
    out["ease"] = clean_ease(m.get("ease"), "out")
    out["dir"] = m.get("dir") if m.get("dir") in DIRS else "left"
    out["dist"] = None if m.get("dist") is None else _num(m["dist"], None, 0.0, 20000.0)
    out["amount"] = None if m.get("amount") is None else _num(m["amount"], None, 0.0, 3600.0)
    out["spin"] = bool(m.get("spin"))
    return out


def distance(m: dict, W: float, H: float) -> float:
    """Lo que recorre «Deslizar», en px del proyecto."""
    if m.get("dist") is not None:
        return m["dist"]
    return SLIDE[0] * W if DIRS[m["dir"]][0] else SLIDE[1] * H


@dataclass
class State:
    op: float = 1.0
    dx: float = 0.0
    dy: float = 0.0
    scale: float = 1.0
    rot: float = 0.0
    draw: float = 1.0                  # cuánto se ha dibujado
    letters: tuple | None = None       # (cuánto ha pasado 0…1, curva): `letter` da cada una
    wave: tuple | None = None          # (fase en radianes, cuánto suben en partes de la línea)

    def rest(self) -> bool:
        return self == REST


REST = State()


def _opacity(m: dict, p: float, e: float) -> float:
    return min(1.0, p * 3) if overshoots(m["ease"]) else min(1.0, max(0.0, e))


def _enter(s: State, m: dict, p: float, W: float, H: float) -> None:
    """La entrada cuando ha pasado `p`; la salida es lo mismo con `p` hacia atrás."""
    k, e = m["kind"], ease(m["ease"], p)
    if k == "letters":
        s.letters = (p, m["ease"]) if p < 1 else s.letters
        return
    if k == "draw":
        s.draw = min(s.draw, min(1.0, max(0.0, e)))
        return
    s.op *= _opacity(m, p, e)
    if k == "slide":
        ux, uy = DIRS[m["dir"]]
        d = distance(m, W, H) * (1 - e)
        s.dx += ux * d
        s.dy += uy * d
    elif k == "grow":
        a = 1.0 if m["amount"] is None else min(1.0, m["amount"])      # 1 = desde nada
        s.scale *= max(0.01, 1 - a + a * e)
    elif k == "turn":
        a = 180.0 if m["amount"] is None else m["amount"]
        s.rot += (-a if m["dir"] in ("left", "up") else a) * (1 - e)


def _during(s: State, m: dict, t: float, W: float, H: float) -> None:
    """Mientras está: empieza y acaba cada vuelta en su sitio, así que no salta."""
    k, a = m["kind"], m["amount"]
    w = 2 * math.pi * t / m["dur"]
    swell = 0.5 - 0.5 * math.cos(w)
    if k == "slide":
        ux, uy = DIRS[m["dir"]]
        d = (m["dist"] if m["dist"] is not None else 0.02 * (W if ux else H)) * math.sin(w)
        s.dx += ux * d
        s.dy += uy * d
    elif k == "fade":
        s.op *= 1 - (0.6 if a is None else min(1.0, a)) * swell
    elif k == "grow":
        s.scale *= max(0.01, 1 + (0.08 if a is None else min(5.0, a)) * swell)
    elif k == "turn":
        sign = -1 if m["dir"] in ("left", "up") else 1
        s.rot += sign * (360.0 * t / m["dur"] if m["spin"] else (6.0 if a is None else a) * math.sin(w))
    elif k == "letters":
        s.wave = (w, 0.12 if a is None else min(2.0, a))
    elif k == "draw":
        s.draw = min(s.draw, 1 - swell)


def spans(moves: dict, dur: float) -> tuple[float, float]:
    """Lo que duran la entrada y la salida: si no caben las dos, se reparten el sitio."""
    a = moves["in"]["dur"] if moves.get("in") else 0.0
    b = moves["out"]["dur"] if moves.get("out") else 0.0
    k = min(1.0, dur / (a + b)) if a + b > 0 else 1.0
    return a * k, b * k


def state(moves: dict, t: float, dur: float, W: float, H: float) -> State:
    """Cómo está la capa a los `t` segundos de empezar, si está `dur`."""
    if not moves:
        return REST
    s = State()
    a, b = spans(moves, dur)
    if moves.get("in"):
        _enter(s, moves["in"], t / a if a else 1.0, W, H)
    if moves.get("loop"):
        _during(s, moves["loop"], max(0.0, t - a), W, H)
    if moves.get("out") and b and t > dur - b:
        _enter(s, moves["out"], (dur - t) / b, W, H)
    return s


def letter(s: State, i: int, n: int) -> tuple[float, float]:
    """(opacidad, cuánto baja en partes de la línea) de la letra `i` de `n`."""
    op, dy = 1.0, 0.0
    if s.letters:
        p, e = s.letters
        q = min(1.0, max(0.0, p * (1 + (n - 1) * LETTER_STEP) - i * LETTER_STEP))
        v = ease(e, q)
        op = min(1.0, q * 3) if overshoots(e) else min(1.0, max(0.0, v))
        dy = (1 - v) * 0.5
    if s.wave:
        dy -= math.sin(s.wave[0] - i * 0.6) * s.wave[1] * min(1.0, s.wave[0])
    return op, dy


# ------------------------------------------------------------------ las de Graphics
GRAPHICS = {"fade": {"kind": "fade"},
            "rise": {"kind": "slide", "dir": "down"},
            "drop": {"kind": "slide", "dir": "up"},
            "slide": {"kind": "slide", "dir": "left"},
            "zoom": {"kind": "grow", "amount": 0.4},
            "pop": {"kind": "grow", "ease": "bounce"}}
GRAPHICS_DUR, GRAPHICS_STEP = 0.7, 0.18
_G = {k: new_move(m["kind"], "in", **{x: v for x, v in m.items() if x != "kind"}) for k, m in GRAPHICS.items()}


def from_graphics(anim: str) -> dict | None:
    """La animación de un elemento de Graphics como entrada de aquí."""
    return dict(_G[anim]) if anim in _G else None


def graphics_state(kind: str, i: int, t: float, W: float, H: float) -> tuple[float, float, float, float]:
    """Lo mismo que `graphics_engine.anim_state`: (opacidad, dx, dy, escala) del elemento animado número `i`."""
    m = _G.get(kind)
    if m is None:
        return 1.0, 0.0, 0.0, 1.0
    s = State()
    _enter(s, m, min(1.0, max(0.0, (t - i * GRAPHICS_STEP) / GRAPHICS_DUR)), W, H)
    return s.op, s.dx, s.dy, s.scale

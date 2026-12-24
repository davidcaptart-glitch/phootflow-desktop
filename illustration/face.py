"""La cara (sin ventanas): hacia dónde mira, qué siente y cuánto. Se dibuja en cabezas, con el centro en 0, 0.

Cada gesto es una lista de números (ojos, cejas y boca): «cuánto» va de la cara normal al gesto entero, sin saltos."""
from __future__ import annotations

import math

from illustration.ink import INK, alpha, line, oval, shape

HEAD = ("M-.39 -.08C-.4 -.36 -.24 -.52 0 -.52C.24 -.52 .4 -.36 .39 -.08C.38 .14 .32 .3 .19 .42C.08 .5 -.08 .5 -.19 .42"
        "C-.32 .3 -.38 .14 -.39 -.08Z")
# open: ojos abiertos; lid: curva del ojo cerrado (+ risa, − sueño); brow: alto de la ceja; tilt: + enfado, − pena;
# curve: + sonrisa; top y jaw: boca abierta hacia arriba y hacia abajo; wide: media boca
MOODS = {
    "normal": ("Normal", dict(open=1.0, lid=-.05, brow=.145, tilt=-.012, curve=.07, top=0.0, jaw=0.0, wide=.11)),
    "risa": ("Risa", dict(open=0.0, lid=.11, brow=.165, tilt=-.012, curve=.05, top=0.0, jaw=.17, wide=.135)),
    "sorpresa": ("Sorpresa", dict(open=1.35, lid=-.05, brow=.20, tilt=0.0, curve=0.0, top=.07, jaw=.07, wide=.05)),
    "enfado": ("Enfado", dict(open=.75, lid=-.05, brow=.13, tilt=.05, curve=-.05, top=0.0, jaw=0.0, wide=.11)),
    "tristeza": ("Tristeza", dict(open=.95, lid=-.05, brow=.13, tilt=-.05, curve=-.08, top=0.0, jaw=0.0, wide=.10)),
    "dormida": ("Dormida", dict(open=0.0, lid=-.08, brow=.135, tilt=-.012, curve=.03, top=0.0, jaw=0.0, wide=.09)),
}
LOOKS = ((0, 0), (28, 0), (-28, 0), (0, 18), (24, 14), (0, -18))       # los seis de la ventana: (giro, inclinación)
YAW, PITCH = 40.0, 25.0                                                # más allá sería un perfil: aún no se dibuja
BALL = .5


def _num(v, lo, hi, default):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return min(hi, max(lo, v)) if v == v else default


def clean(f: dict | None) -> dict:
    f = f if isinstance(f, dict) else {}
    return {"yaw": _num(f.get("yaw"), -YAW, YAW, 0.0), "pitch": _num(f.get("pitch"), -PITCH, PITCH, 0.0),
            "mood": f.get("mood") if f.get("mood") in MOODS else "normal", "amount": _num(f.get("amount"), 0, 1, 1.0),
            "eyes": _num(f.get("eyes"), .6, 1.7, 1.0)}


def values(f: dict) -> dict:
    f = clean(f)
    a, b = MOODS["normal"][1], MOODS[f["mood"]][1]
    return {k: a[k] + (b[k] - a[k]) * f["amount"] for k in a}


def turned(f: dict):
    """Función que lleva un punto de la cara de frente a su sitio con la cabeza girada (la cabeza como una bola)."""
    f = clean(f)
    y0, p0 = math.radians(f["yaw"]) * .55, math.radians(f["pitch"]) * .45      # el contorno no gira: solo lo de dentro

    def at(x: float, y: float) -> tuple[float, float]:
        lon = math.asin(max(-1.0, min(1.0, x / BALL))) + y0
        lat = math.asin(max(-1.0, min(1.0, y / .75))) - p0
        return BALL * math.sin(lon), .75 * math.sin(lat)
    return at


def _path(at, cmds) -> str:
    out = ""
    for c, *pts in cmds:
        out += c + " ".join("%.4f %.4f" % at(x, y) for x, y in pts)
    return out


def features(f: dict, o: float, eye: str = INK) -> list[dict]:
    """Ojos, cejas, nariz, colores y boca. `o` = grosor de la línea, en cabezas."""
    f, v, at = clean(f), values(f), turned(f)
    s, ex, ey = [], .165, .06
    for k in (-1, 1):
        if abs(f["yaw"]) > 15 and (k > 0) == (f["yaw"] > 0):       # el lado que se esconde
            continue
        x, y = at(k * .24, .2)
        s.append(oval(x, y, .07 * _squash(at, k * .24, .2), .045, alpha("#E2705E", .35), 0, "Color de la cara"))
    for k, side in ((-1, "izquierdo"), (1, "derecho")):
        c, name = k * ex, f"Ojo {side}"
        if v["open"] < .3:
            q = v["lid"] * 1.6
            s.append(shape(_path(at, [("M", (c - .08, ey)), ("Q", (c, ey - q), (c + .08, ey))]), None, o * 1.7, name))
        else:
            sq = _squash(at, c, ey)
            rx, ry = .052 * f["eyes"] * (.75 + .25 * v["open"]) * sq, .075 * f["eyes"] * v["open"]
            x, y = at(c, ey)
            s += [oval(x, y, rx, ry, eye, 0, name), oval(x + rx * .3, y - ry * .4, rx * .36, rx * .36, "#FFFFFF", 0, "Brillo")]
        by, t = ey - v["brow"] - .06 * (f["eyes"] - 1), v["tilt"]
        s.append(shape(_path(at, [("M", (c - k * .08, by + t)), ("L", (c + k * .08, by - t))]), None, o * 1.8, f"Ceja {side}"[:20]))
    s.append(shape(_path(at, [("M", (-.02, .13)), ("Q", (.025, .165), (.03, .13))]), None, o * 1.2, "Nariz"))
    W, y, q = v["wide"], .29, v["curve"]
    if v["jaw"] + v["top"] > .03:
        y -= .05 * min(1.0, v["jaw"] / .17) if v["top"] < .02 else 0
        d = _path(at, [("M", (-W, y)), ("Q", (-W * .9, y - v["top"]), (0, y - v["top"])), ("Q", (W * .9, y - v["top"]), (W, y)),
                       ("Q", (W * .85, y + v["jaw"]), (0, y + v["jaw"])), ("Q", (-W * .85, y + v["jaw"]), (-W, y))]) + "Z"
        s.append(shape(d, "#7A2434", o * 1.2, "Boca"))
    else:
        s.append(shape(_path(at, [("M", (-W, y - q * .4)), ("Q", (0, y + q), (W, y - q * .4))]), None, o * 1.6, "Boca"))
    return s


def _squash(at, x: float, y: float) -> float:
    return max(.35, min(1.0, abs(at(x + .02, y)[0] - at(x - .02, y)[0]) / .04 * math.sqrt(max(.05, 1 - (x / BALL) ** 2))))


def guide(f: dict, color: str, w: float, fill: float = .16) -> list[dict]:
    """Bola y mandíbula con la línea del centro, la de los ojos, la nariz y la boca, giradas con la cara."""
    f = clean(f)
    r = .40
    sy, sp = math.sin(math.radians(f["yaw"])), -math.sin(math.radians(f["pitch"]))
    cy, jx, jy = -.12, sy * r * .62, sp * r * .25
    c = alpha(color, fill)
    dash = (w * 3, w * 2.4)
    return [oval(0, cy, r, r, c, w, "Bola", color),
            shape(f"M{-r * .93} {cy + r * .3}L{jx - r * .42} {cy + r * 1.5 + jy}Q{jx} {cy + r * 1.66 + jy} {jx + r * .42} "
                  f"{cy + r * 1.5 + jy}L{r * .93} {cy + r * .3}", alpha(color, fill * .6), w, "Mandíbula", color),
            shape(f"M0 {cy - r}Q{sy * r * 2} {cy} {jx} {cy + r * 1.6 + jy}", None, w, "Centro", color),
            shape(f"M{-r} {cy + r * .18}Q0 {cy + r * .18 + sp * r * 1.1} {r} {cy + r * .18}", None, w, "Ojos", color),
            shape(f"M{-r * .8} {cy + r * .72}Q{sy * r * .5} {cy + r * .72 + sp * r * .9} {r * .8} {cy + r * .72}", None, w * .7,
                  "Nariz", color, dash=dash),
            line([(jx - r * .5, cy + r * 1.12 + sp * r * .3), (jx + r * .5, cy + r * 1.12 + sp * r * .3)], w * .7, color, "Boca", dash)]

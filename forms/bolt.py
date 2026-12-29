"""La rosca por fuera y su tapa (sin Qt ni OCCT). Medidas en mm.

`thread` = una rosca en un cilindro de la pieza: {face, length (None = todo), other, thread: {kind, size, pitch, hand: right |
left, gap, make: model | tap}}. `gap` es lo que se separa **por cada lado** de la tuerca de su norma, para que entre al imprimirla; «tap» la deja en el diámetro de su tabla y apuntada, para el taller.
`cap` = la tapa de esa rosca, en su sitio y ya enroscada: {to, wall, top, gap, ribs}. Su rosca empieza donde la otra: por eso no se tocan.

Las medidas son las de `forms.threads` y el perfil, el básico de cada norma: los flancos y los fondos de la tuerca. En la trapezoidal, el fondo del
tornillo baja lo mismo que sube el de la tuerca.
"""
from __future__ import annotations

import math

from . import holes as HO
from . import params as PA
from . import threads as TH

WALL, TOP, RIBS = 2.4, 2.4, 24                 # la tapa, de partida: seis pasadas de una boquilla de 0,4
LEAST_WALL = 0.8                               # lo que tiene que quedar de pared detrás de una rosca


def fresh() -> dict:
    return {"kind": "M", "size": "M20", "pitch": 2.5, "hand": "right", "gap": HO.GAP, "make": "model"}


def biggest(d: float, kinds=("M", "MF")) -> dict | None:
    """La rosca más grande que cabe en un cilindro de `d` mm: la de su medida justa, si la hay."""
    fit = [r for r in TH.ROWS if r["kind"] in kinds and r["d"] <= d + 1e-6]
    top = max((r["d"] for r in fit), default=0)
    return next((dict(r) for r in fit if r["d"] == top), None)


def outer(r: dict, gap: float = 0.0) -> dict:
    """Los diámetros de la rosca por fuera, con `gap` mm menos por cada lado."""
    deep = r["major"] - r["d"]                                 # solo en la trapezoidal
    return {"pitch": r["pitch"], "angle": r["angle"], "major": r["d"] - 2 * gap, "minor": r["minor"] - deep - 2 * gap, "mid": HO.middle(r) - 2 * gap}


def inner(r: dict, gap: float = 0.0) -> dict:
    return {"pitch": r["pitch"], "angle": r["angle"], "major": r["major"] + 2 * gap, "minor": r["minor"] + 2 * gap, "mid": HO.middle(r) + 2 * gap}


def resolve(f: dict, vals: dict) -> dict:
    """La rosca en números. `ValueError` con lo que no cuadra."""
    h = f["thread"]
    r, make = HO.row(h), h.get("make", "model")
    if make not in ("tap", "model") or h.get("hand", "right") not in ("right", "left"):
        raise ValueError("La rosca está mal apuntada")
    gap = PA.number(h.get("gap") or 0, vals) if make == "model" else 0.0
    if not 0 <= gap <= r["pitch"] / 2:
        raise ValueError(f"La holgura va de 0 a {HO.num(r['pitch'] / 2)} mm por cada lado (medio paso)")
    n = None if f.get("length") in (None, "") else PA.number(f["length"], vals)
    if n is not None and n <= 0:
        raise ValueError("La rosca necesita un largo mayor que cero")
    t = outer(r, gap)
    return {"face": f["face"], "label": HO.label(h), "d": r["d"], "left": h.get("hand") == "left", "length": n, "make": make, "gap": gap, "thread": t,
            "lead": (t["major"] - t["minor"]) / 2, "other": bool(f.get("other"))}


def resolve_cap(f: dict, vals: dict, screw: dict) -> dict:
    """`screw` = la operación `thread` a la que se enrosca, tal como está en la receta."""
    screw = screw["thread"]
    r = HO.row(screw)
    wall, top = PA.number(f.get("wall") or WALL, vals), PA.number(f.get("top") or TOP, vals)
    want = PA.number(HO.GAP if f.get("gap") is None else f["gap"], vals)
    had = PA.number(screw.get("gap") or 0, vals) if screw.get("make", "model") == "model" else 0.0
    gap = max(0.0, want - had)                                 # lo que ya se le quitó a la otra no se quita dos veces
    if min(wall, top) < LEAST_WALL:
        raise ValueError(f"La pared y el techo de la tapa tienen que medir al menos {HO.num(LEAST_WALL)} mm")
    if not 0 <= want <= r["pitch"] / 2:
        raise ValueError(f"La holgura va de 0 a {HO.num(r['pitch'] / 2)} mm por cada lado (medio paso)")
    ribs = f.get("ribs", RIBS)
    ribs = 0 if not ribs else round(PA.number(ribs, vals))
    if ribs and not 6 <= ribs <= 120:
        raise ValueError("Las estrías van de 6 a 120")
    t = inner(r, gap)
    return {"to": f["to"], "label": HO.label(screw), "left": screw.get("hand") == "left", "wall": wall, "top": top, "gap": want, "own": gap, "ribs": ribs, "thread": t}


def taken(t: dict, length: float, lead: float, out: bool) -> float:
    """Lo que quita la hélice (mm³) con una punta en chaflán de `lead` mm. A cualquier altura, la rosca ocupa a cada radio la misma parte de la vuelta que
    de su paso: la cuenta es exacta, y ahorra al motor comprobarla cortando los sólidos, que es lo que más tarda."""
    a, b, k = t["minor"] / 2, t["major"] / 2, 64

    def ring(lo: float, hi: float) -> float:                   # Simpson: es un polinomio de tercer grado y sale justa
        def f(r):
            w = HO.width(t, r) / t["pitch"]
            return 2 * math.pi * r * (1 - w if out else w)
        return (hi - lo) / 6 * (f(lo) + 4 * f((lo + hi) / 2) + f(hi))
    part = 0.0
    for i in range(k):
        h = lead * (i + 0.5) / k
        part += ring(a, b - h) if out else ring(b - h, b)
    return ring(a, b) * (length - lead) + part * lead / k

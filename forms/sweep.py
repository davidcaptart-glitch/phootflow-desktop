"""El barrido de cualquier forma por un recorrido, en datos (sin Qt ni OCCT). El sólido lo hace `occt_sweep`.

Operación `sweep`: `profile` = {"sketch", "pick"} (una forma cerrada, con huecos si los lleva) y el recorrido como en `forms.tube` (`points`, `sketch`) o por aristas de la
pieza (`edges`). `corner` = round (con radio `bend`/`bends`) o sharp (en pico, a inglete). `end` = cuánto mide la forma al final respecto del principio (1 = igual) y
`twist` = los grados que gira por el camino. Si la forma está dibujada en el principio del recorrido y de frente a él, se queda donde está; si no, se lleva hasta allí. `carry` = se lleva
siempre, aunque esté en su mismo plano (dibujada aparte).
"""
from __future__ import annotations

import math



def resolve(f: dict, vals: dict, solved: dict | None = None) -> dict:
    from . import params as PA
    from . import tube as TU                                   # lleva numpy, que en el proceso de OCCT no está
    s = {"corner": f.get("corner", "round"), "carry": bool(f.get("carry"))}
    if s["corner"] not in ("round", "sharp"):
        raise ValueError("Las esquinas son redondas o en pico")
    s["end"], s["twist"] = (PA.number(f[k], vals) if f.get(k) not in (None, "") else v for k, v in (("end", 1.0), ("twist", 0.0)))
    if not 0.01 <= s["end"] <= 100:
        raise ValueError("Al final, la forma mide entre 0,01 y 100 veces lo del principio")
    if not abs(s["twist"]) <= 36000:
        raise ValueError("Son demasiadas vueltas")
    if f.get("edges"):
        s["edges"] = f["edges"]
        return s
    own = {str(k): PA.number(v, vals) for k, v in (f.get("bends") or {}).items()}
    base = None if f.get("bend") in (None, "") else PA.number(f["bend"], vals)
    if any(not math.isfinite(r) or r <= 0 for r in (*own.values(), 1.0 if base is None else base)):
        raise ValueError("El radio de las esquinas tiene que ser mayor que cero")
    legs, closed = TU.way_of(f, vals, solved)
    path = TU._rounded(legs, closed, 0.0, base, own, s["corner"] == "sharp")
    s.update(path=[TU._plain(x) for x in path], closed=closed, length=sum(TU.length(x) for x in path))
    check(s)
    return s


def check(s: dict) -> None:
    """Lo que pide un recorrido cerrado."""
    if s["closed"] and abs(s["end"] - 1) > 1e-12:
        raise ValueError("Un recorrido cerrado acaba donde empieza: la forma no puede cambiar de tamaño")
    if s["closed"] and abs(s["twist"] / 360 - round(s["twist"] / 360)) > 1e-9:
        raise ValueError("En un recorrido cerrado, el giro va por vueltas enteras")

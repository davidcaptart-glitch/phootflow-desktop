"""Arreglar un aviso con un clic (sin Qt ni OCCT): cambia **solo** la medida de la que habla, hasta el límite del taller, y lo comprueba.

Lo que no tiene un arreglo claro (dos garras que se juntan: ¿menos, o más finas?) no se ofrece: decide quien diseña.
"""
from __future__ import annotations

import copy
import math

from . import checks as C
from . import rings as R

#       aviso: (parte, medida)
FIELD = {"band": ("band", "thick"), "prong": ("setting", "prong"), "wall": ("setting", "wall"), "seat": ("setting", "cut"), "cover": ("setting", "cover"),
         "air": ("setting", "air"), "culet": ("setting", "air")}


def _up(v: float) -> float:
    return math.ceil(v * 100 - 1e-6) / 100


def _gone(ring: dict, code: str, limits: dict) -> bool:
    return not any(i.code == code and i.level != C.MISSING for i in C.ring(ring, limits))


def put(ring: dict, code: str, value: float) -> dict:
    """El anillo con esa medida. `ValueError` si no puede ser."""
    part, key = FIELD[code]
    r = copy.deepcopy(ring)
    r[part][key] = value
    return R.clean(r)


def fix(ring: dict, issue: C.Issue, limits: dict) -> tuple[dict, float] | None:
    """(anillo, medida nueva) con ese aviso resuelto; None si no se sabe o no se puede."""
    if issue.level == C.MISSING or issue.code not in FIELD:
        return None
    r = R.clean(ring)
    part, key = FIELD[issue.code]
    now, (lo, hi) = r[part][key], R.RANGES[key][:2]
    if issue.code in ("band", "prong", "wall"):
        tries = [_up(issue.limit)]
    elif issue.code == "seat":
        tries = [math.floor(issue.limit * 100 + 1e-6) / 100]
    elif issue.code == "culet":
        tries = [R.START["prongs"]["air"]]
    elif issue.code == "air":
        tries = [_up(now + issue.limit - issue.value)]
    else:                                                      # lo que tapa la garra: se sube poco a poco
        tries = [x / 100 for x in range(math.ceil(now * 100), round(hi * 100) + 1)]
    for v in tries:
        if not lo <= v <= hi:
            continue
        try:
            got = put(r, issue.code, v)
        except ValueError:
            continue
        if _gone(got, issue.code, limits):
            return got, v
    return None


def fix_all(ring: dict, limits: dict, skip=()) -> dict:
    """Resuelve los que se puedan. Si arreglar uno estropea otro que estaba bien, ese no se toca."""
    r = R.clean(ring)
    for _ in range(2 * len(FIELD)):
        todo = [i for i in C.ring(r, limits) if i.level != C.MISSING and i.code not in skip]
        before = {i.code for i in todo}
        for i in todo:
            got = fix(r, i, limits)
            if got and {x.code for x in C.ring(got[0], limits) if x.level != C.MISSING} - set(skip) < before:
                r = got[0]
                break
        else:
            break
    return r

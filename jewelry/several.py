"""Un diseño en varias tallas (sin Qt): cada una sale de la misma joya con `rings.resized`, así que cambiar el diseño las cambia todas.

`doc["sizes"]` = las otras tallas, en mm de perímetro; la de ahora es la del anillo. El peso de las que aún no ha hecho el motor se calcula desde el sólido de la
de ahora sumando lo que crece el aro (`volumes`): `tests/test_jewelry_sizes.py` lo compara con el sólido de verdad.
"""
from __future__ import annotations

import copy

import numpy as np

from textos import coma

from . import checks as C
from . import cost as CO
from . import metals as ME
from . import quick as Q
from . import rings as R
from . import shop as SH
from . import sizes as SZ
from . import versions as V

MOST = 8


def clean(sizes, now: float) -> list[float]:
    """Las otras tallas, de menor a mayor, sin repetir ni la de ahora."""
    out = set()
    for mm in sizes if isinstance(sizes, list) else ():
        try:
            out.add(round(SZ.check(mm), 3))
        except ValueError:
            continue
    return sorted(out - {round(now, 3)})[:MOST]


def _volume(m) -> float:
    a, b, c = (m[0][m[1][:, k]] for k in range(3))
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)


def volumes(ring: dict, mm: float, shop: dict, known: dict) -> dict:
    """{"finished", "cast"} en mm³ de esa talla a partir de los de la de ahora (`known`); solo los que se sepan."""
    out, other = {}, R.resized(ring, mm)
    for k, v in known.items():
        cast = V.cast(ring, shop) if k == "cast" else None
        out[k] = v + _volume(Q.mesh(other, cast)["band"]) - _volume(Q.mesh(ring, cast)["band"])
    return out


def metal(ring: dict, shop: dict, vol: dict) -> tuple[float, float] | None:
    """Lo que cuesta su metal, o None si falta algún dato."""
    if "finished" not in vol or "cast" not in vol:
        return None
    line = next(x for x in CO.cost(ring, shop, vol["finished"], vol["cast"]).lines if x.what == "Metal")
    return None if line.low is None else (line.low, line.high)


def row(ring: dict, mm: float, shop: dict, known: dict, solid: dict | None = None) -> dict:
    """Lo que se enseña de una talla: {"mm", "ring", "inside", "weight", "metal" (€ de diferencia o None), "stop" (los avisos que lo impiden)}. `solid` = sus
    volúmenes de verdad, si el motor ya la ha hecho."""
    now = round(mm, 3) == round(ring["size"], 3)
    r = ring if now else R.resized(ring, mm)
    vol = solid or (known if now else volumes(ring, mm, shop, known))
    a, b = metal(ring, shop, known), metal(r, shop, vol)
    return {"mm": mm, "ring": r, "now": now, "inside": SZ.diameter(mm), "vol": vol,
            "weight": ME.weight(vol["finished"], r["metal"], SH.get(shop, "density", r["metal"])) if "finished" in vol else None,
            "metal": None if a is None or b is None else (sum(b) - sum(a)) / 2, "stop": [i for i in C.ring(r) if i.level == C.STOP]}


def changes(a: dict, b: dict) -> tuple[list[str], list[str]]:
    """(lo que cambia, lo que no) de una talla a otra (`row`), en llano."""
    yes = [f"El aro: {coma(a['inside']):.1f} → {coma(b['inside']):.1f} mm por dentro"]
    if a["weight"] and b["weight"] and a["weight"].known:
        d = (b["weight"].low + b["weight"].high - a["weight"].low - a["weight"].high) / 2
        yes.append(f"El peso: unos {coma(abs(d)):.1f} g {'más' if d > 0 else 'menos'}")
    if b["metal"] is not None:
        yes.append(f"El metal: unos {abs(b['metal']):.0f} € {'más' if b['metal'] > 0 else 'menos'}")
    r, no = a["ring"], ["El ancho y el grosor"]
    if r["groups"]:
        yes.append("El hueco libre del aro")
        no.append("La separación entre gemas")
    if r["stone"] or r["groups"]:
        no = ["Las gemas y su tamaño", "Cómo se sujetan", *no]
    return yes, no


def job_doc(doc: dict, mm: float, system: str) -> dict:
    """La joya en esa talla, con su nombre, para hacer sus archivos."""
    d = copy.deepcopy(doc)
    d["ring"] = R.resized(doc["ring"], mm)
    d["name"] = R.title(d["ring"]) if doc["name"] == R.title(doc["ring"]) else f"{doc['name']} · talla {SZ.label(mm, system)}"
    return d

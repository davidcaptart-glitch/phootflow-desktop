"""El croquis como entidad propia (D-514), sin Qt: copiarlo a otra cara o plano, suelto o enlazado, y cambiarlo de sitio con lo que sale de él.

- `place` = {"c", "x", "y", "a"}: dónde está en su plano. El punto `c` del croquis (su centro al colocarlo) va a `x`, `y`, girado `a` grados. `x`, `y` y `a` pueden ser cuentas.
  Sin él, donde se dibujó. Lo de dentro del croquis no cambia: sus medidas y sus restricciones siguen valiendo.
- `twin` = el nombre del grupo de los enlazados: todos tienen el mismo dibujo. Ninguno es «el original»: `sync` lleva a los demás lo que cambie en cualquiera.
"""
from __future__ import annotations

import copy
import math

from . import doc as D
from . import params as PA


class PlaceError(ValueError):
    pass


def resolve(place, vals: dict) -> list[float] | None:
    """[cuánto se mueve en x, en y, grados, cx, cy] en números; None si está donde se dibujó."""
    if place is None:
        return None
    p = place if isinstance(place, dict) else {}
    c = p.get("c")
    if not (isinstance(c, (list, tuple)) and len(c) == 2 and all(isinstance(v, (int, float)) and math.isfinite(v) for v in c)):
        raise ValueError("El sitio del croquis está dañado")
    x, y, a = (PA.number(p.get(k) if p.get(k) is not None else d, vals) for k, d in (("x", c[0]), ("y", c[1]), ("a", 0.0)))
    out = [x - c[0], y - c[1], a, float(c[0]), float(c[1])]
    if not all(math.isfinite(v) and abs(v) < 1e7 for v in out):
        raise ValueError("El sitio del croquis no es un número válido")
    return out if any(out[:3]) else None


def moved(q, at) -> tuple[float, float]:
    """Un punto del croquis, en su plano. `at` = lo que da `resolve`."""
    if not at:
        return float(q[0]), float(q[1])
    x, y, a, cx, cy = at
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
    u, v = q[0] - cx, q[1] - cy
    return cx + c * u - s * v + x, cy + s * u + c * v + y


def family(part: dict, fid: str) -> list[str]:
    """Lo que sale de una operación, también lo de lo suyo, en su orden."""
    out, todo = set(), [fid]
    while todo:
        for k in D.uses(part, todo.pop()):
            if k != fid and k not in out:
                out.add(k)
                todo.append(k)
    return [f["id"] for f in part["features"] if f["id"] in out]


def needs(part: dict, plane) -> list[str]:
    """Las operaciones que tienen que ir antes que un croquis en ese plano."""
    if not isinstance(plane, dict):
        return []
    probe = {"features": [*part["features"], {"id": "?", "type": "sketch", "plane": plane}]}
    return [f["id"] for f in part["features"] if "?" in D.uses(probe, f["id"])]


def copy_to(part: dict, src: str, plane, place: dict | None = None, link: bool = False, offset=0) -> str:
    """Otro croquis igual en ese plano. Suelto, o enlazado: entonces cambiar uno los cambia todos."""
    f = D.get(part, src)
    if link and "twin" not in f:
        f["twin"] = f"t{part['next']}"
    return add(part, f["sketch"], plane, place, f["twin"] if link else "", offset)


def add(part: dict, sketch: dict, plane, place: dict | None = None, twin: str = "", offset=0) -> str:
    more = {k: v for k, v in (("offset", offset), ("place", copy.deepcopy(place)), ("twin", twin)) if v}
    return D.add(part, "sketch", plane=copy.deepcopy(plane), sketch=copy.deepcopy(sketch), **more)


def move_to(part: dict, fid: str, plane, place: dict | None = None, offset=0) -> None:
    """El croquis a otra cara o plano, con lo que sale de él. Si la cara se hace más tarde, él y lo suyo pasan a ir detrás de ella."""
    f, mine = D.get(part, fid), [fid, *family(part, fid)]
    need = needs(part, plane)
    if set(need) & set(mine):
        raise PlaceError("Esa cara sale de este mismo croquis: no puede apoyarse en ella")
    f["plane"] = copy.deepcopy(plane)
    for k, v in (("offset", offset), ("place", copy.deepcopy(place))):
        f.pop(k, None)
        if v:
            f[k] = v
    fs = part["features"]
    at = {g["id"]: i for i, g in enumerate(fs)}
    last = max((at[k] for k in need), default=-1)
    if last > at[fid]:
        late = [k for k in mine if at[k] < last]
        rest = [g for g in fs if g["id"] not in late]
        i = next(i for i, g in enumerate(rest) if g["id"] == fs[last]["id"]) + 1
        part["features"] = rest[:i] + [g for g in fs if g["id"] in late] + rest[i:]


def twins(part: dict, fid: str) -> list[str]:
    """Los otros croquis enlazados con este."""
    t = D.get(part, fid).get("twin")
    return [f["id"] for f in part["features"] if t and f.get("twin") == t and f["id"] != fid]


def release(part: dict, fid: str) -> None:
    D.get(part, fid).pop("twin", None)


def sync(part: dict, was: dict) -> None:
    """Tras un cambio: lo que haya cambiado en uno de los enlazados, a los demás. El que se queda solo deja de estarlo."""
    groups: dict[str, list] = {}
    for f in part.get("features") or ():
        if f.get("type") == "sketch" and f.get("twin"):
            groups.setdefault(f["twin"], []).append(f)
    if not groups:
        return
    old = {f["id"]: f.get("sketch") for f in was.get("features") or ()}
    for fs in groups.values():
        if len(fs) < 2:
            fs[0].pop("twin")
            continue
        new = [f for f in fs if f["id"] in old and old[f["id"]] != f["sketch"]]
        for f in fs if new else ():
            if f is not new[-1]:
                f["sketch"] = copy.deepcopy(new[-1]["sketch"])


def numbers(sketch: dict, vals: dict) -> dict:
    """El croquis con sus cuentas ya en números: para llevarlo a otra pieza, que no tiene esos parámetros."""
    out = copy.deepcopy(sketch)
    for d in out["dims"]:
        if d.get("driving"):
            d["value"] = PA.number(d["value"], vals)
    for c in out["constraints"]:
        c.pop("at", None)
    return out

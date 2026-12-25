"""Auxiliares de FORMS en datos: planos, ejes y puntos para apoyarse al diseñar (D-394), sin Qt ni OCCT.

No son parte de la pieza: ni pesan, ni se fabrican, ni salen al exportar. Operación `helper`: {"what": plane/axis/point, "how": …, "on": [apoyos], …
"last": dónde estaba la última vez}. Siguen a lo que los sostiene; si lo pierden, se quedan en `last` y lo que cuelga de ellos no se rompe.

Un apoyo es «XY», «XZ», «YZ» (planos), «X», «Y», «Z» (ejes), {"face": ref}, {"edge": ref}, {"corner": [ref, ref]} (el punto donde se tocan dos aristas),
{"helper": id} o {"at": [x, y, z]} (cada número, también una cuenta).

- plane: `offset` (cara o plano, a `distance`), `tilt` (cara o plano y un eje, `angle` grados), `three` (tres puntos), `middle` (dos caras o planos) y
  `front` (de frente a una arista, a `t` de su largo, contado desde la punta más cercana a `from`).
- axis: `two` (dos puntos), `edge` (una arista) y `hole` (el centro de un agujero o de cualquier cara redonda).
- point: `corner`, `mid` (mitad de una arista), `center` (de una cara o de una arista redonda) y `at` (coordenadas).
- `fixed` (en los tres): suelto, donde dice `last`.
"""
from __future__ import annotations

import copy
import math

from . import params as PA

KINDS = {"plane": "Plano", "axis": "Eje", "point": "Punto"}
HOWS = {"plane": ("offset", "tilt", "three", "middle", "front", "fixed"), "axis": ("two", "edge", "hole", "fixed"),
        "point": ("corner", "mid", "center", "at", "fixed")}
NEED = {"offset": 1, "tilt": 2, "three": 3, "middle": 2, "front": 1, "two": 2, "edge": 1, "hole": 1, "corner": 1, "mid": 1, "center": 1, "at": 1, "fixed": 0}
WORLD = ("XY", "XZ", "YZ", "X", "Y", "Z")
SPOT = ("kind", "o", "x", "y", "n", "c")                       # lo que hace falta para volver a ponerlo donde estaba


def resolve(f: dict, vals: dict) -> dict:
    kind, how = f.get("what"), f.get("how")
    if kind not in KINDS or how not in HOWS[kind]:
        raise ValueError("Esta versión no conoce ese auxiliar")
    on = list(f.get("on") or [])
    if len(on) != NEED[how]:
        raise ValueError("Falta tocar dónde se apoya" if len(on) < NEED[how] else "Sobran apoyos")
    out = {"kind": kind, "how": how, "on": [_support(x, vals) for x in on], "last": place(f.get("last"))}
    if how == "offset":
        out["distance"] = _num(f.get("distance", 0), vals, "La distancia")
    elif how == "tilt":
        out["angle"] = _num(f.get("angle", 0), vals, "El ángulo")
    elif how == "front":
        out["t"], out["from"] = _num(f.get("t", 0), vals, "El sitio en el recorrido"), f.get("from")
        if not 0 <= out["t"] <= 1:
            raise ValueError("El sitio en el recorrido va de 0 (una punta) a 1 (la otra)")
    elif how == "fixed" and out["last"] is None:
        raise ValueError("No se sabe dónde estaba")
    return out


def _num(v, vals: dict, what: str) -> float:
    n = PA.number(v, vals)
    if not math.isfinite(n) or abs(n) > 1e6:
        raise ValueError(f"{what} no es un número válido")
    return n


def _support(x, vals: dict):
    if isinstance(x, str) and x in WORLD:
        return x
    if isinstance(x, dict):
        if "at" in x and isinstance(x["at"], (list, tuple)) and len(x["at"]) == 3:
            return {"at": [_num(v, vals, "La posición") for v in x["at"]]}
        if any(isinstance(x.get(k), dict) for k in ("face", "edge")) or isinstance(x.get("helper"), str) or isinstance(x.get("corner"), list) and len(x["corner"]) == 2:
            return x
    raise ValueError("No se entiende dónde se apoya")


def place(x) -> dict | None:
    """El sitio guardado, si vale."""
    if not isinstance(x, dict) or x.get("kind") not in KINDS:
        return None
    ok = lambda v: isinstance(v, (list, tuple)) and len(v) == 3 and all(isinstance(c, (int, float)) and math.isfinite(c) for c in v)  # noqa: E731
    need = {"plane": ("o", "x", "y", "n", "c"), "axis": ("o", "n", "c"), "point": ("o", "c")}[x["kind"]]
    return {k: x[k] for k in ("kind", *need)} if all(ok(x.get(k)) for k in need) else None


def remember(part: dict, seen: dict | None) -> None:
    """Apunta en cada auxiliar dónde está ahora (`seen` = lo que dijo el motor), por si después pierde su apoyo."""
    for f in part["features"]:
        x = (seen or {}).get(f["id"]) if f["type"] == "helper" else None
        if x and not x.get("lost") and x["kind"] == f.get("what"):
            f["last"] = {k: copy.deepcopy(x[k]) for k in SPOT if k in x}


def let_go(f: dict) -> None:
    """«Dejarlo suelto»: se queda donde está, sin seguir a nada."""
    if place(f.get("last")) is None:
        raise ValueError("No se sabe dónde estaba")
    for k in ("distance", "angle", "t", "from"):
        f.pop(k, None)
    f.update(how="fixed", on=[])


def hang(part: dict, fid: str) -> list[str]:
    """Todo lo que cuelga de un auxiliar, también a través de otros."""
    from . import doc as D
    out, todo = [], [fid]
    while todo:
        for k in D.uses(part, todo.pop()):
            if k not in out:
                out.append(k)
                if D.get(part, k)["type"] == "helper":
                    todo.append(k)
    return out

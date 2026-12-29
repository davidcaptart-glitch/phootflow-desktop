"""La tarjeta de engranajes, en números (sin Qt ni OCCT): de lo que se escribe a las operaciones `gear` de la receta, y lo que sale de ellas antes de dibujarlas.

`m` = {"kind": spur/rack/worm/bevel, "with": engranaje que ya está y con el que engrana («» = pareja nueva), "alone": una sola rueda, "module", "z1", "z2", "width", "width2",
"bore1", "bore2", "gap", "size", "starts", "hand", "dir", "plane", "center"}. En un sinfín, z1 no cuenta (son sus entradas) y z2 es su corona; en una cremallera, z2 son sus dientes.
"""
from __future__ import annotations

import copy
import math

import numpy as np

from . import doc as D
from . import gears as GE
from . import holes as HO
from . import params as PA

KINDS = {"spur": "Rectos", "rack": "Cremallera", "worm": "Sinfín", "bevel": "Cónicos"}
SECOND = {"spur": "spur", "rack": "rack", "worm": "wheel", "bevel": "bevel"}
START = {"module": 2.0, "z1": 20, "z2": 40, "width": 10.0, "width2": None, "bore1": None, "bore2": None, "gap": HO.GAP, "size": 20.0, "starts": 1, "hand": "right",
         "dir": 0.0, "plane": "XY", "center": [0.0, 0.0]}
OWN = {"rack": {"z2": 12}, "worm": {"width": 30.0, "width2": 10.0, "z2": 30}, "bevel": {"width": 8.0}}


def fresh(kind: str = "spur") -> dict:
    return copy.deepcopy({"kind": kind, "with": "", "alone": False, **START, **OWN.get(kind, {})})


def to_kind(m: dict, kind: str) -> dict:
    """Otra pareja: se conserva lo que vale para las dos."""
    keep = ("module", "z1", "gap", "bore1", "bore2", "plane", "center", "dir", "with", "alone", *(("z2",) if {kind, m["kind"]} <= {"spur", "bevel"} else ()))
    return {**fresh(kind), **{k: copy.deepcopy(m[k]) for k in keep}, "alone": m["alone"] and kind != "rack"}


def fits(gear: str) -> list[str]:
    """Las parejas que puede hacer un engranaje que ya está."""
    return [k for k, s in SECOND.items() if s in GE.PAIRS.get(gear, ())]


def ops(m: dict) -> list[dict]:
    """Las operaciones de la receta, en orden. La segunda lleva `mate` = None: el id de la primera se sabe al ponerla."""
    k = m["kind"]
    some = lambda **q: {a: copy.deepcopy(v) for a, v in q.items() if v not in (None, "")}  # noqa: E731
    first = {"op": "new", "gear": k if k != "rack" else "spur", **some(module=m["module"], width=m["width"], gap=m["gap"], bore=m["bore1"], plane=m["plane"], center=m["center"])}
    if k == "worm":
        first.update(some(size=m["size"], starts=m["starts"], hand=m["hand"]))
    else:
        first["teeth"] = m["z1"]
        if k == "bevel":
            first["other"] = m["z2"]
    second = {"op": "new", "gear": SECOND[k], "mate": m["with"] or None, "width": m["width"] if m["width2"] is None else m["width2"], **some(dir=m["dir"] or None)}
    if k != "bevel":
        second["teeth"] = m["z2"]
    if k != "rack":
        second.update(some(bore=m["bore2"]))
    return [second] if m["with"] else [first] if m["alone"] else [first, second]


def put(part: dict, m: dict) -> list[str]:
    out = []
    for f in ops(m):
        if "mate" in f and f["mate"] is None:
            f["mate"] = out[0]
        out.append(D.add(part, "gear", **f))
    return out


KEYS = ("teeth", "other", "module", "width", "gap", "bore", "size", "starts", "hand", "dir", "plane", "center")


def of(part: dict, fid: str) -> tuple[dict, list[str]]:
    """(la tarjeta, sus operaciones) de un engranaje que ya está: con su pareja, si la tiene."""
    f = D.get(part, fid)
    if f.get("mate"):
        a, b = D.get(part, f["mate"]), f
    else:
        a, b = f, next((g for g in part["features"] if g["type"] == "gear" and g.get("mate") == fid), None)
    kind = {"wheel": "worm"}.get((b or a).get("gear", "spur"), (b or a).get("gear", "spur"))
    if kind == "rack" and b is None:
        raise ValueError("Una cremallera suelta no tiene rueda con la que cambiarla")
    m = {**fresh(kind), "alone": b is None}
    some = lambda g, **q: {k: copy.deepcopy(g[x]) for k, x in q.items() if g.get(x) is not None}  # noqa: E731
    if a.get("mate"):                                          # la primera ya engrana con otra: aquí solo se cambia la segunda
        m["with"] = a["id"]
    m.update(some(a, module="module", width="width", gap="gap", bore1="bore", z1="teeth", size="size", starts="starts", hand="hand", plane="plane", center="center"))
    if b:
        m.update(some(b, z2="teeth", width2="width", bore2="bore", dir="dir"))
        if m["width2"] == m["width"]:
            m["width2"] = None
    if kind == "bevel":
        m.update(some(a, z2="other"))
    return m, [b["id"]] if m["with"] else [a["id"]] + ([b["id"]] if b else [])


def change(part: dict, m: dict, ids: list[str]) -> list[str]:
    """Las mismas operaciones, con otras medidas."""
    for fid, new in zip(ids, ops(m)):
        f = D.get(part, fid)
        for k in KEYS:
            f.pop(k, None)
        f.update({k: v for k, v in new.items() if k in KEYS})
    return list(ids)


def solved(part: dict, common: dict | None = None) -> dict[str, dict]:
    """Los engranajes de una pieza, con sus cuentas hechas; los que fallan no están."""
    vals, out = D.values(part, common), {}
    for f in part["features"]:
        if f["type"] == "gear" and not f.get("off") and (not f.get("mate") or f["mate"] in out):
            try:
                out[f["id"]] = GE.resolve(f, vals, out.get(f.get("mate")))
            except (ValueError, KeyError):
                pass
    return out


def look(m: dict, vals: dict, mate: dict | None = None) -> list[dict]:
    """Lo mismo que hará el motor, sin hacerlo: cada engranaje resuelto. `ValueError` dice por qué no sale."""
    out = []
    for f in ops(m):
        out.append(GE.resolve(f, vals, mate if m["with"] else out[0] if out else None))
    return out


def module_for(m: dict, vals: dict, distance: float) -> float:
    """El módulo con el que los ejes de una pareja de rectos quedan a esa distancia (con las mismas ruedas)."""
    if not math.isfinite(distance) or distance <= 0:
        raise ValueError("La distancia entre ejes tiene que ser mayor que cero")
    k = 2 * distance / (PA.number(m["z1"], vals) + PA.number(m["z2"], vals))
    for _ in range(30):                                        # con pocos dientes hay corrección, y depende un poco del módulo
        d = look({**m, "module": k, "bore1": None, "bore2": None}, vals)[1]["centers"]
        if abs(d - distance) < 1e-9 * distance:
            break
        k *= distance / d
    return round(k, 9)


def num(v: float) -> str:
    return f"{v:.3f}".rstrip("0").rstrip(".").replace(".", ",")


def facts(a: dict, b: dict | None) -> list[tuple[str, str]]:
    """Lo que hay que saber, en palabras: [(qué, cuánto)]."""
    if b is None:
        return [("Mide por fuera", f"Ø {num(outside(a))} mm")] if "tooth" in a else []
    out = []
    if b.get("centers"):
        out.append(("Del eje a la cremallera" if b["gear"] == "rack" else "Entre ejes", f"{num(b['centers'])} mm"))
    if b["gear"] == "bevel":
        out.append(("Ejes", "A 90°"))
    if b["gear"] == "rack":
        out.append(("Una vuelta la mueve", f"{num(math.pi * a['module'] * a['teeth'])} mm"))
    else:
        k = b["teeth"] / (a["starts"] if a["gear"] == "worm" else a["teeth"])
        out.append(("Una vuelta de la segunda", f"{num(k)} de la primera"))
    if b["gear"] in ("spur", "wheel"):
        out.append(("Miden por fuera", f"Ø {num(outside(a))} y Ø {num(outside(b))} mm"))
    if b.get("contact"):
        out.append(("Dientes que tocan a la vez", num(round(b["contact"], 2))))
    return out


def outside(s: dict) -> float:
    return 2 * (s["thread"]["tip"] if s["gear"] == "worm" else s["tooth"]["tip"])


def axle(a: dict, b: dict) -> tuple | None:
    """De eje a eje, por encima de las ruedas: lo que mide la distancia entre ellos. None = los ejes se cruzan (cónicos)."""
    if not b.get("centers"):
        return None
    o1, o2, n1, n2, x2 = (np.array(v, float) for v in (a["o"], b["o"], a["n"], b["n"], b["x"]))
    if b["gear"] == "wheel":
        return o1 + n1 * a["width"] / 2, o2 + n2 * b["width"] / 2
    d = o2 - o1
    if b["gear"] == "rack":
        d = d - x2 * float(d @ x2)
    up = n1 * max(a["width"], b["width"])
    return o1 + up, o1 + d + up

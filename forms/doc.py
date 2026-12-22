"""La receta de una pieza (`.pfform`, JSON) y lo que se le pide al motor, sin Qt ni OCCT.

```json
{"format": "phootflow-form", "version": 1, "units": "mm", "name": "Placa", "next": 5,
 "params": {"alto": {"value": 4.0}, "radio": {"expr": "alto / 8"}},
 "sources": [{"id": "s1", "kind": "vector", "path": "…", "sig": "…", "nodes": ["…"]}],
 "features": [
   {"id": "f1", "type": "sketch", "plane": "XY", "source": "s1", "sketch": {phootflow-sketch}},
   {"id": "f2", "type": "extrude", "sketch": "f1", "op": "new", "distance": "alto"},
   {"id": "f3", "type": "hole", "sketch": "f4", "diameter": 6, "depth": null},
   {"id": "f5", "type": "fillet", "radius": "radio", "edges": [{referencia}]}],
 "engine": {"name": "occt", "version": "8.0.1"}}
```

Se guarda la **receta**; el sólido se rehace. Un número puede ser un número o una cuenta con parámetros.

- `sketch`: croquis de `sketch2d` en un plano `XY`/`XZ`/`YZ` (con `offset`) o apoyado en una cara ({"face": referencia}).
- `extrude`: `op` new/add/cut, `distance` (con signo: hacia donde mira el plano, o al revés), `through` (cortar todo).
  `pick` = entidades de los contornos elegidos (sin él, todos).
- `hole`: un taladro en cada círculo o punto suelto del croquis (`centers` = los elegidos), hacia dentro de la cara.
- `fillet`: redondeo de las aristas de `edges`. `push`: empujar o tirar de una cara plana (`face`, `distance`).

**Referencias a caras y aristas.** Nunca un número de orden. Cada cara lleva nombres que dicen quién la hizo y su papel
(«f2/side/e7», «f2/end», «f5/round/k1»); una arista es el cruce de dos caras. `forms.occt_ops` los sigue con lo que
OCCT informa de cada operación. Si una referencia no está, o podría ser más de una, la operación **falla y se dice**;
nunca se elige otra en silencio.
"""
from __future__ import annotations

import copy
import json
import os
import re

from sketch2d import geom as GE
from sketch2d import model as SK
from sketch2d import profile as PR

from . import params as PA
from . import solve as SO

FORMAT, VERSION = "phootflow-form", 1
TYPES = ("sketch", "extrude", "hole", "fillet", "push")
PLANES = ("XY", "XZ", "YZ")
OPS = ("new", "add", "cut")
NAMES = {"sketch": "Boceto", "extrude": "Extrusión", "hole": "Agujero", "fillet": "Redondeo", "push": "Empujar cara"}


def new_form(name: str = "Pieza") -> dict:
    return {"format": FORMAT, "version": VERSION, "units": "mm", "name": name, "next": 1, "params": {},
            "sources": [], "features": [], "engine": {"name": "occt"}}


def add(doc: dict, kind: str, at: int | None = None, **data) -> str:
    """Añade una operación (al final o en la posición `at`) y devuelve su id, que nunca se reutiliza."""
    if kind not in TYPES:
        raise ValueError(f"Operación desconocida: {kind}")
    fid = f"f{doc['next']}"
    doc["next"] += 1
    f = {"id": fid, "type": kind, **data}
    if kind == "fillet":
        for i, r in enumerate(f.get("edges") or [], 1):
            r.setdefault("id", f"k{i}")
    doc["features"].insert(len(doc["features"]) if at is None else at, f)
    return fid


def get(doc: dict, fid: str) -> dict:
    for f in doc["features"]:
        if f["id"] == fid:
            return f
    raise KeyError(fid)


def set_param(doc: dict, name: str, value) -> None:
    """Un número o una cuenta. `ParamError` si el nombre o la cuenta no valen (y no se toca nada)."""
    if not re.fullmatch(r"[^\W\d]\w*", name) or name in PA.FUNCS or name in PA.CONSTS:
        raise PA.ParamError(f"«{name}» no vale como nombre")
    p = dict(doc["params"])
    p[name] = {"expr": value} if isinstance(value, str) else {"value": float(value)}
    PA.resolve(p)
    doc["params"] = p


# ---------------------------------------------------------------------------------------------- guardar
def clean(data) -> dict:
    """Un documento leído de fuera → uno con la forma debida; conserva las claves que no conoce. `ValueError` si no es."""
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ValueError("No es una pieza de FORMS.")
    if not isinstance(data.get("version"), int) or data["version"] > VERSION:
        raise ValueError("Esta pieza es de una versión más nueva de PhootFlow.")
    d = {**new_form(), **copy.deepcopy(data)}
    for k, t in (("params", dict), ("sources", list), ("features", list), ("engine", dict)):
        if not isinstance(d[k], t):
            raise ValueError(f"La pieza está dañada: «{k}».")
    ids = [f.get("id") for f in d["features"] if isinstance(f, dict)]
    if len(ids) != len(d["features"]) or len(set(ids)) != len(ids) or not all(isinstance(i, str) for i in ids):
        raise ValueError("La pieza está dañada: operaciones sin id o repetidas.")
    top = max([int(m[1]) for i in ids if (m := re.fullmatch(r"f(\d+)", i))], default=0)
    d["next"] = max(int(d["next"]) if isinstance(d["next"], int) else 1, top + 1)
    return d


def dumps(doc: dict) -> str:
    return json.dumps(doc, ensure_ascii=False, indent=1)


def save(doc: dict, path: str) -> None:
    """Escribe en un archivo aparte y lo cambia de golpe: o el de antes o el nuevo, nunca uno a medias."""
    part = path + ".part"
    with open(part, "w", encoding="utf-8") as f:
        f.write(dumps(doc))
        f.flush()
        os.fsync(f.fileno())
    os.replace(part, path)


def load(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return clean(json.load(f))


# ---------------------------------------------------------------------------------------------- lo que se le pide al motor
def _edge(sk: dict, eid: str, rev: bool) -> dict:
    """Una arista del contorno con su geometría exacta. `fwd` = se recorre en el sentido en que está escrita."""
    e = SK.get(sk, eid)
    cv = GE.curve(sk, e)
    d = {"id": eid, "fwd": not rev}
    if e["type"] == "line":
        d.update(kind="line", a=SK.xy(sk, e["a"]), b=SK.xy(sk, e["b"]))
    elif e["type"] in ("circle", "arc"):
        closed = e["type"] == "circle"
        a, b = (None, None) if closed else (SK.xy(sk, e["s"]), SK.xy(sk, e["e"]))
        if not closed and not e.get("ccw", True):              # siempre antihorario
            a, b, d["fwd"] = b, a, rev
        d.update(kind="circle", c=SK.xy(sk, e["c"]), r=cv.r, a=a, b=b)
    elif e["type"] == "ellipse":
        a, b = (None, None) if cv.closed else (cv.point(cv.t0), cv.point(cv.t1))
        d.update(kind="ellipse", c=cv.c, major=cv.M, ratio=e["ratio"], a=a, b=b)
    else:
        p, kn = e["degree"], [float(k) for k in e["knots"]]
        d.update(kind="bspline", degree=p, poles=e["poles"], knots=kn, weights=e.get("weights"),
                 closed=bool(cv.closed), a=cv.point(cv.t0), b=cv.point(cv.t1), t=[cv.t0, cv.t1])
    return d


def ancestors(sk: dict) -> dict[str, list[str]]:
    """{id: de quién viene, hasta el primero} de las entidades nacidas al partir otra."""
    par = {e["id"]: e["from"] for e in sk["entities"] if e.get("from")}
    out = {}
    for i in par:
        seen, k = [], par[i]
        while k and k not in seen and k != i:
            seen.append(k)
            k = par.get(k)
        out[i] = seen
    return out


def sketch_step(f: dict, values: dict) -> dict:
    """El boceto resuelto y sus contornos. `ValueError` con lo que no cuadra (y `.where`, el punto, si se sabe)."""
    sk = f["sketch"]
    bad = SK.problems(sk)
    if bad:
        raise ValueError("El boceto tiene un problema: " + "; ".join(bad[:3]))
    sk, rep = SO.solve(sk, values)
    if not rep.ok:
        raise ValueError(rep.message)
    bad = SK.problems(sk)
    if bad:
        raise ValueError("El boceto tiene un problema: " + "; ".join(bad[:3]))
    k = SK.tol.UNITS[sk["units"]] if sk["units"] != "mm" else 1.0
    if k != 1.0:
        raise ValueError(f"El boceto está en «{sk['units']}»: pásalo antes a mm")
    pr = PR.profiles(sk)
    used = SK.used_points(sk)
    pts = [{"id": e["id"], "p": e["p"]} for e in sk["entities"]
           if e["type"] == "point" and e["id"] not in used and not e.get("construction")]
    circles = [{"id": e["id"], "p": SK.xy(sk, e["c"])} for e in sk["entities"]
               if e["type"] == "circle" and not e.get("construction")]
    return {"loops": [[_edge(sk, i, rev) for i, rev in lp.oriented(True)] for lp in pr.loops],
            "regions": [{"outer": r.outer, "holes": r.holes, "area": PR.region_area(pr, r)} for r in pr.regions],
            "issues": [{"kind": i.kind, "p": i.p, "message": i.message} for i in pr.issues],
            "centers": pts + circles, "from": ancestors(sk), "solved": sk}


def plan(doc: dict, upto: str | None = None) -> dict:
    """La receta con todo en números, lista para `Engine.call("rebuild", …)`. Lo que ya se sabe que falla va en
    `error` de su paso; el motor sigue con las demás operaciones que no dependan de él."""
    steps, err = [], None
    try:
        values = PA.resolve(doc["params"])
    except PA.ParamError as e:
        values, err = {}, f"Un parámetro no se puede calcular: {e}"
    kinds: dict[str, str] = {}
    failed: set[str] = set()
    for f in doc["features"]:
        s = {"id": f["id"], "type": f.get("type")}
        steps.append(s)
        try:
            if err:
                raise ValueError(err)
            if f.get("off"):
                s["off"] = True
            elif s["type"] == "sketch":
                pl = f.get("plane", "XY")
                if not isinstance(pl, dict) and pl not in PLANES:
                    raise ValueError(f"No conozco el plano «{pl}»")
                s.update(sketch_step(f, values), plane=pl, offset=PA.number(f.get("offset") or 0, values))
            elif s["type"] in ("extrude", "hole"):
                src = f.get("sketch")
                if kinds.get(src) != "sketch":
                    raise ValueError("No encuentro su boceto")
                if src in failed:
                    raise ValueError("Su boceto tiene un fallo")
                s["sketch"] = src
                if s["type"] == "extrude":
                    s["op"] = f.get("op", "new")
                    if s["op"] not in OPS:
                        raise ValueError(f"No conozco «{s['op']}»")
                    s["through"] = bool(f.get("through")) and s["op"] == "cut"
                    s["distance"] = (-1.0 if f.get("back") else 1.0) if s["through"] else PA.number(f["distance"], values)
                    s["pick"] = f.get("pick")
                else:
                    s["diameter"] = PA.number(f["diameter"], values)
                    s["depth"] = None if f.get("depth") is None else PA.number(f["depth"], values)
                    s["centers"] = f.get("centers")
                    if s["diameter"] <= 0 or (s["depth"] is not None and s["depth"] <= 0):
                        raise ValueError("El agujero necesita un diámetro y una profundidad mayores que cero")
            elif s["type"] == "fillet":
                s["radius"], s["edges"] = PA.number(f["radius"], values), f.get("edges") or []
                if s["radius"] <= 0:
                    raise ValueError("El radio del redondeo tiene que ser mayor que cero")
                if not s["edges"]:
                    raise ValueError("No hay aristas elegidas")
            elif s["type"] == "push":
                s["face"], s["distance"] = f["face"], PA.number(f["distance"], values)
            else:
                raise ValueError(f"Esta versión no conoce la operación «{s['type']}»")
        except (ValueError, KeyError, TypeError) as e:
            s["error"] = str(e) if not isinstance(e, KeyError) else f"Falta «{e.args[0]}»"
            failed.add(f["id"])
        kinds[f["id"]] = s["type"]
        if f["id"] == upto:
            break
    return {"steps": steps, "values": values}

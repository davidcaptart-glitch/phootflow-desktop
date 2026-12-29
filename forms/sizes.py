"""Los tamaños de una pieza (sin Qt): una tabla con una fila por tamaño y, en cada una, lo que valen las medidas con nombre y qué operaciones no lleva.

`part["sizes"]` = {now, next, rows: [{id, name, values: {medida: {value} | {expr}}, off: [operación]}], ops: [las operaciones que no llevan todos]}. La pieza sigue
siendo una: sus `params` y sus `off` son los del tamaño `now`, y mandan sobre su fila (`sync`), así que cambiar una medida fuera de la tabla también cuenta.
"""
from __future__ import annotations

import copy

MOST = 60


def clean(x) -> dict | None:
    """Lo leído de un archivo, o None si no hay nada que valga."""
    rows, seen = [], set()
    for r in x.get("rows") or [] if isinstance(x, dict) and isinstance(x.get("rows"), list) else ():
        if isinstance(r, dict) and isinstance(r.get("id"), str) and r["id"] not in seen:
            seen.add(r["id"])
            vals = r.get("values") if isinstance(r.get("values"), dict) else {}
            rows.append({**r, "name": str(r.get("name") or r["id"]), "values": {str(k): v for k, v in vals.items() if isinstance(v, dict) and ("value" in v or "expr" in v)},
                         "off": [k for k in r.get("off") or [] if isinstance(k, str)] if isinstance(r.get("off"), list) else []})
    if not rows:
        return None
    n = x.get("next") if type(x.get("next")) is int else 1
    while f"t{n}" in seen:
        n += 1
    ops = x.get("ops") if isinstance(x.get("ops"), list) else []
    return {**x, "rows": rows, "now": x["now"] if x.get("now") in seen else rows[0]["id"], "next": n, "ops": [k for k in ops if isinstance(k, str)]}


def rows(part: dict) -> list[dict]:
    return (part.get("sizes") or {}).get("rows", [])


def row(part: dict, sid: str) -> dict:
    for r in rows(part):
        if r["id"] == sid:
            return r
    raise ValueError("Ese tamaño ya no está")


def sync(part: dict) -> None:
    """La fila de ahora, con lo que tiene la pieza; y en todas, solo medidas y operaciones que siguen existiendo."""
    s = part.get("sizes")
    if not s:
        return
    have, now = {f["id"]: f for f in part["features"]}, row(part, s["now"])
    s["ops"] = [k for k in s["ops"] if k in have]
    now["values"] = copy.deepcopy(part["params"])
    now["off"] = [k for k in s["ops"] if have[k].get("off")]
    for r in s["rows"]:
        r["values"] = {k: copy.deepcopy(r["values"].get(k, v)) for k, v in part["params"].items()}
        r["off"] = [k for k in r["off"] if k in s["ops"]]


def add(part: dict, name: str = "", like: str = "") -> str:
    """Otro tamaño, igual que `like` (o que la pieza). El primero es la pieza tal como está."""
    if not part["params"]:
        raise ValueError("Pon antes nombre a las medidas que cambian de un tamaño a otro, en «Parámetros»")
    if "sizes" not in part:
        part["sizes"] = {"now": "t1", "next": 2, "rows": [{"id": "t1", "name": name or "Normal", "values": {}, "off": []}], "ops": []}
        sync(part)
        return "t1"
    sync(part)
    s = part["sizes"]
    if len(s["rows"]) >= MOST:
        raise ValueError(f"Como mucho, {MOST} tamaños")
    old = row(part, like or s["now"])
    sid = f"t{s['next']}"
    s["next"] += 1
    s["rows"].insert(s["rows"].index(old) + 1, {**copy.deepcopy(old), "id": sid, "name": free_name(part, name or old["name"])})
    return sid


def free_name(part: dict, name: str, but: str = "") -> str:
    used = {r["name"].casefold() for r in rows(part) if r["id"] != but}
    name, n = " ".join(name.split()) or "Tamaño", 2
    out = name
    while out.casefold() in used:
        out, n = f"{name} {n}", n + 1
    return out


def rename(part: dict, sid: str, name: str) -> None:
    row(part, sid)["name"] = free_name(part, name, sid)


def remove(part: dict, sid: str) -> None:
    """La pieza no cambia; si se quita el de ahora, pasa a llamarse como el que queda y toma sus medidas."""
    sync(part)
    s = part["sizes"]
    i = s["rows"].index(row(part, sid))
    s["rows"].pop(i)
    if not s["rows"]:
        part.pop("sizes")
    elif s["now"] == sid:
        _take(part, s["rows"][min(i, len(s["rows"]) - 1)])


def _take(part: dict, r: dict) -> None:
    s = part["sizes"]
    s["now"] = r["id"]
    part["params"] = copy.deepcopy(r["values"])
    for f in part["features"]:
        if f["id"] in s["ops"]:
            f.pop("off", None)
            if f["id"] in r["off"]:
                f["off"] = True


def use(part: dict, sid: str) -> None:
    """La pieza pasa a ese tamaño; el de antes se queda como estaba."""
    sync(part)
    _take(part, row(part, sid))


def at(part: dict, sid: str) -> dict:
    """Una copia de la pieza en ese tamaño."""
    p = copy.deepcopy(part)
    use(p, sid)
    return p


def set_value(part: dict, sid: str, name: str, value) -> None:
    """Una medida de un tamaño: un número o una cuenta. `ValueError` si no vale, y no se toca nada."""
    from . import doc as D
    p = at(part, sid)
    if name not in p["params"]:
        raise ValueError(f"No hay ninguna medida que se llame «{name}»")
    D.set_param(p, name, value)
    sync(part)
    row(part, sid)["values"][name] = p["params"][name]
    if part["sizes"]["now"] == sid:
        part["params"] = p["params"]


def set_op(part: dict, sid: str, fid: str, has: bool) -> None:
    """Si ese tamaño lleva la operación. Los demás se quedan como estaban."""
    sync(part)
    s, f = part["sizes"], next((f for f in part["features"] if f["id"] == fid), None)
    if f is None:
        raise ValueError("Esa operación ya no está")
    if fid not in s["ops"]:
        s["ops"].append(fid)
        for r in s["rows"]:
            r["off"] += [fid] if f.get("off") else []
    r = row(part, sid)
    r["off"] = [k for k in r["off"] if k != fid] + ([] if has else [fid])
    if s["now"] == sid:
        _take(part, r)


def has_op(part: dict, sid: str, f: dict) -> bool:
    s = part.get("sizes") or {"ops": [], "now": ""}
    return not f.get("off") if f["id"] not in s["ops"] or s["now"] == sid else f["id"] not in row(part, sid)["off"]

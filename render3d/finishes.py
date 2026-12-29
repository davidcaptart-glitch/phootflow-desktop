"""Acabados: el mismo producto en rojo, en negro o en madera, guardados en la escena con su nombre. Sin Qt.

`doc["finishes"]` = [{`id`, `name`, `mats`: {id: material entero}, `use`: {objeto: [material de cada parte]}}]. Cada uno guarda su copia de los
materiales: cambiar uno en la escena no cambia lo guardado. Ponerlo solo toca los materiales: ni las piezas, ni la luz, ni las cámaras; una pieza que
se añadió después se queda como está. Sin acabados no se escribe nada.
"""
from __future__ import annotations

import copy

from render3d import materials as MT
from render3d import scene as SC

MOST = 60


def _parts(doc: dict, n: dict) -> list:
    return doc["meshes"][n["mesh"]]["prims"] if n.get("mesh") in doc["meshes"] else []


def _now(doc: dict) -> dict:
    use = {n["id"]: [p["mat"] for p in _parts(doc, n)] for n in doc["nodes"] if n.get("role") != "backdrop" and _parts(doc, n)}
    return {"use": use, "mats": {k: copy.deepcopy(doc["materials"][k]) for v in use.values() for k in v if k in doc["materials"]}}


def get(doc: dict, fid: str) -> dict | None:
    return next((f for f in doc.get("finishes") or () if f["id"] == fid), None)


def save(doc: dict, name: str, fid: str = "") -> str:
    """Guarda cómo está ahora la escena; con `fid`, en ese acabado. Devuelve su id."""
    f = get(doc, fid)
    if f is None:
        if len(doc.get("finishes") or ()) >= MOST:
            raise ValueError(f"Una escena guarda hasta {MOST} acabados")
        f = {"id": SC.new_id()}
        doc.setdefault("finishes", []).append(f)
    f.update(name=str(name or "Acabado")[:120], **_now(doc))
    return f["id"]


def drop(doc: dict, fid: str) -> None:
    doc["finishes"] = [f for f in doc.get("finishes") or () if f["id"] != fid]
    if not doc["finishes"]:
        del doc["finishes"]


def put(doc: dict, fid: str) -> None:
    """Pone ese acabado en la escena."""
    f = get(doc, fid)
    if f is None:
        return
    nodes = {n["id"]: n for n in doc["nodes"]}
    used = {m for i, v in f["use"].items() if i in nodes for m in v if m in f["mats"]}
    for k in used:
        doc["materials"][k] = copy.deepcopy(f["mats"][k])
    for i, want in f["use"].items():
        if i not in nodes:
            continue
        for k, (p, m) in enumerate(zip(list(_parts(doc, nodes[i])), want)):
            if m in f["mats"] and p["mat"] != m:
                n = nodes[i]
                if any(o["mesh"] == n["mesh"] and o is not n for o in doc["nodes"]):      # otra pieza usa la misma malla: esta se queda con su copia
                    new = SC.new_id()
                    doc["meshes"][new] = copy.deepcopy(doc["meshes"][n["mesh"]])
                    n["mesh"] = new
                _parts(doc, n)[k].update(mat=m, own=True)


def current(doc: dict) -> str:
    """El acabado que hay puesto tal cual; vacío si no es ninguno."""
    now = _now(doc)
    for f in doc.get("finishes") or ():
        live = {i: v for i, v in f["use"].items() if i in now["use"]}
        if live and live == {i: now["use"][i] for i in live} and all(now["mats"].get(m) == f["mats"].get(m) for v in live.values() for m in v):
            return f["id"]
    return ""


def colours(f: dict, n: int = 4) -> list[str]:
    """Sus colores, los más usados primero."""
    many: dict = {}
    for v in f["use"].values():
        for m in v:
            if m in f["mats"]:
                c = f["mats"][m]["color"]
                many[c] = many.get(c, 0) + 1
    return sorted(many, key=lambda c: -many[c])[:n]


def textures(doc: dict) -> set:
    """Las imágenes que guardan los acabados: no se pueden quitar aunque ahora no las lleve ninguna pieza."""
    return {t for f in doc.get("finishes") or () for m in f["mats"].values() for t in m["maps"].values()}


def clean(doc: dict) -> None:
    """Deja solo lo que vale."""
    out, seen = [], set()
    for f in doc.get("finishes") if isinstance(doc.get("finishes"), list) else ():
        if not isinstance(f, dict) or not isinstance(f.get("mats"), dict) or not isinstance(f.get("use"), dict) or not isinstance(f.get("id"), str) or f["id"] in seen:
            continue
        seen.add(f["id"])
        mats = {str(k): SC.material(**{**m, "name": str(m.get("name") or "Material")[:120]}) for k, m in f["mats"].items() if isinstance(m, dict)}
        use = {str(i): [m if isinstance(m, str) else None for m in v] for i, v in f["use"].items() if isinstance(v, list)}
        out.append({**f, "name": str(f.get("name") or "Acabado")[:120], "mats": mats, "use": use})
    if out:
        doc["finishes"] = out[:MOST]
    else:
        doc.pop("finishes", None)

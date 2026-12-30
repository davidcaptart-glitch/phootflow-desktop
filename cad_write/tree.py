"""La descripción neutra de una pieza y sus operaciones (D-545), sin Qt ni OCCT. No tiene nada propio de un programa ni de una versión:
sirve a los guiones de ahora y al archivo nativo de después.

```json
{"format": "phootflow-cad-tree", "version": 1, "units": "mm", "name": "Placa", "params": {"alto": {"value": 4.0, "expr": null}},
 "steps": [
  {"id": "f1", "type": "sketch", "name": "Croquis 1", "frame": {"o", "x", "y", "n"}, "plane": "XY" | null, "offset": número, "on": [puntos], "free": cuántos movimientos le quedan sin acotar,
   "entities": […], "constraints": [{"id", "type", "of", "value", "at"}]},
  {"id": "f2", "type": "extrude", "sketch": "f1", "op": "new", "profile": [ids], "distance": número, "through": false},
  {"id": "f3", "type": "hole", "sketch": "f4", "centers": [ids], "diameter": número, "depth": número | null, "head": {…} | null, "thread": "M6" | null},
  {"id": "f5", "type": "fillet", "size": número, "edges": [[punto, punto, punto]…]},
  {"id": "f7", "type": "linear", "of": [ids], "rows": [{"dir": {"axis": "X" | null, "edge": [puntos] | null}, "step", "count"}, …]},
  {"id": "f8", "type": "circular", "of": [ids], "dir": {…}, "angle", "count"}, {"id": "f9", "type": "mirror", "of": [ids], "plane": "YZ" | null, "on": [puntos]},
  {"id": "f6", "type": "shape", "why": ["Barrido: …"], "of": ["f1", …]}],
 "lost": [{"id", "name", "why"}]}
```

- Un **número** es {"value": mm o grados, "expr": «alto / 2» o null}: la cuenta se lleva tal cual y el valor sirve para comprobarla.
- El croquis va **resuelto**: cada punto, en su sitio de ahora, además de sus cotas y relaciones.
- Una arista se señala por tres puntos suyos y la cara de un croquis por uno, sobre la pieza de **antes** de ese paso; las referencias con
  nombre de FORMS (de qué operación nacen) van en `refs`: son las que pedirá un archivo nativo.
- Tras cada paso, `after` = volumen, área y archivo con la forma exacta: quien rehace la pieza comprueba con eso.
- Lo que no se sabe pasar hace que la pieza, **hasta ahí**, vaya como forma (`shape`); lo de después sigue con operaciones. Se dice en `lost`.
"""
from __future__ import annotations

import os
import tempfile

from cad_read import solid
from cad_read.errors import CadError
from forms import doc as D
from forms import params as PA
from forms import solve as SO

FORMAT, VERSION = "phootflow-cad-tree", 1
ENTITIES = {"point", "line", "circle", "arc"}
REPEATS = {"linear", "circular", "mirror"}
KNOWN = {"sketch", "extrude", "hole", "fillet", "chamfer", "linear", "circular", "mirror"}


def number(v, values: dict) -> dict:
    """Un dato de FORMS (número, «cuenta» o {"expr": …}) con su valor y su cuenta."""
    raw = v.get("expr", v.get("value")) if isinstance(v, dict) else v
    return {"value": PA.number(v, values), "expr": raw.strip() if isinstance(raw, str) else None}


def describe(doc: dict, folder: str, files: str | None = None) -> dict:
    """`folder` = carpeta de trabajo, donde quedan las formas; `files` = la del documento, si tiene cuerpos importados."""
    part, common = D.first(doc), doc.get("params") or {}
    plan = D.plan(part, common=common, files=files)
    steps = [s for s in plan["steps"] if not s.get("off")]
    bad = next((s for s in steps if s.get("error")), None)
    if bad:
        raise CadError("mismatch", f"la pieza tiene un fallo: {bad['error']}")
    seen = solid.run({"tree": steps}, folder, 300.0)["tree"]
    values, source = plan["values"], {f["id"]: f for f in part["features"]}
    drawn = {s["id"]: s for s in steps if s["type"] == "sketch"}
    rows, lost = [], []
    for s in steps:
        f = source.get(s["id"], {})
        why, row = "", {"id": s["id"], "type": s["type"], "name": f.get("name") or D.NAMES.get(s["type"], s["type"])}
        try:
            row |= _step(s, f, seen[s["id"]], values, drawn.get(s.get("sketch")))
        except _Cannot as e:
            why = str(e)
        if seen[s["id"]]["bodies"] > 1:
            why = why or "la pieza tiene varios cuerpos"
        row["after"] = {k: seen[s["id"]][k] for k in ("volume", "area", "center", "file") if k in seen[s["id"]]}
        if why:
            lost.append({"id": s["id"], "name": row["name"], "why": why})
            row["bad"] = True
        rows.append(row)
    if not rows or not rows[-1]["after"]:
        raise CadError("no_solid")
    rows = _shaped(rows, lost)
    return {"format": FORMAT, "version": VERSION, "units": "mm", "name": doc.get("name") or "Pieza",
            "params": {k: number(p, values) | {"value": values[k]} for k, p in {**common, **part["params"]}.items()}, "steps": rows, "lost": lost}


def _shaped(rows: list[dict], lost: list[dict]) -> list[dict]:
    """Los pasos, con todo lo de antes de lo último que no se sabe pasar metido en una forma."""
    unused = {r["id"] for r in rows if r["type"] == "sketch" and r.get("bad")} - {r.get("sketch") for r in rows}
    while True:
        last = max((n for n, r in enumerate(rows) if r.get("bad") and r["id"] not in unused), default=-1)
        gone = {r["id"] for r in rows[:last + 1]}
        late = next((r for r in rows[last + 1:] if isinstance(r.get("of"), list) and (gone | {q["id"] for q in rows if q["type"] in REPEATS}) & set(r["of"])), None)
        if not late:
            break
        late["bad"] = True                                  # repite algo que ya va dentro de la forma, o una repetición
        lost.append({"id": late["id"], "name": late["name"], "why": f"{late['name']}: repite algo que va como forma o que ya es una repetición"})
    if last >= 0:                                           # un croquis de antes que se use después, se conserva
        while not rows[last]["after"]:
            last += 1
        late = {r.get("sketch") for r in rows[last + 1:]}
        head = {"id": rows[last]["id"], "type": "shape", "name": "Forma", "why": [x["why"] for x in lost],
                "of": [r["id"] for r in rows[:last + 1]], "after": rows[last]["after"]}
        rows = [head] + [r for r in rows[:last + 1] if r["id"] in late and not r.get("bad")] + rows[last + 1:]
    return [r for r in rows if r["id"] not in unused or r["type"] == "shape"]


class _Cannot(ValueError):
    pass


def _step(s: dict, f: dict, seen: dict, values: dict, sk: dict | None) -> dict:
    t = s["type"]
    if t not in KNOWN:
        raise _Cannot(f"{D.NAMES.get(t, t)}: todavía no se pasa como operación")
    if t == "sketch":
        return _sketch(s, f, seen, values)
    if t == "extrude":
        loops, regions = sk["loops"], sk["regions"]
        if s.get("pick"):
            regions = [r for r in regions if {i for e in loops[r["outer"]] for i in (e["id"], *sk["from"].get(e["id"], ()))} & set(s["pick"])]
        ids = list(dict.fromkeys(e["id"] for r in regions for k in (r["outer"], *r["holes"]) for e in loops[k]))
        far = {"value": s["distance"], "expr": None} if s["through"] else number(f["distance"], values)
        return {"sketch": s["sketch"], "op": s["op"], "profile": ids, "distance": far, "through": s["through"]}
    if t == "hole":
        th, hd = s.get("thread"), s.get("head")
        if th and th["make"] == "model":
            raise _Cannot("Rosca modelada: su hélice no se pasa como operación")
        if hd and hd["type"] == "nut":
            raise _Cannot("Hueco de tuerca: todavía no se pasa como operación")
        head = None
        if hd:
            sink = hd["type"] == "sink"
            head = {"type": "sink" if sink else "bore", "d": number(f["head"]["d"], values), "h": None if sink else number(f["head"]["h"], values),
                    "angle": number(f["head"].get("angle") or 90, values) if sink else None}
        wide = {"value": s["diameter"], "expr": None} if th else number(f["diameter"], values)
        return {"sketch": s["sketch"], "centers": f.get("centers") or [c["id"] for c in sk["centers"]], "diameter": wide, "head": head,
                "depth": None if s["depth"] is None else number(f["depth"], values), "thread": th["label"] if th else None}
    if t in ("linear", "circular", "mirror"):
        return _repeat(s, f, seen, values)
    return {"size": number(f["radius" if t == "fillet" else "distance"], values), "edges": seen["edges"], "refs": f["edges"]}


def _repeat(s: dict, f: dict, seen: dict, values: dict) -> dict:
    t = s["type"]
    if s["of"] == "body":
        raise _Cannot(f"{D.NAMES[t]} de la pieza entera: todavía no se pasa como operación")

    def along(k):
        d = s[k]
        if isinstance(d, dict) and k not in seen.get("axes", {}):
            raise _Cannot(f"{D.NAMES[t]} siguiendo una cara o un eje auxiliar: todavía no se pasa como operación")
        return {"axis": None, "edge": seen["axes"][k]} if isinstance(d, dict) else {"axis": d, "edge": None}
    if t == "linear":
        rows = [{"dir": along("dir"), "step": number(f["step"], values), "count": number(f["count"], values)}]
        if s["dir2"] is not None and s["count2"] > 1:
            rows.append({"dir": along("dir2"), "step": number(f["step2"], values), "count": number(f["count2"], values)})
        return {"of": s["of"], "rows": rows}
    if t == "circular":
        return {"of": s["of"], "dir": along("axis"), "angle": number(360 if f.get("angle") is None else f["angle"], values), "count": number(f["count"], values)}
    pl = s["plane"]
    if abs(s["offset"]) > 1e-12 or isinstance(pl, dict) and "face" not in pl:
        raise _Cannot("Simetría con un plano auxiliar o separado: todavía no se pasa como operación")
    return {"of": s["of"], "plane": None if isinstance(pl, dict) else pl, "on": seen.get("on")}


def _sketch(s: dict, f: dict, seen: dict, values: dict) -> dict:
    sk, pl = s["solved"], s["plane"]
    if {e["type"] for e in sk["entities"]} - ENTITIES:
        raise _Cannot("Croquis: las elipses y las curvas libres todavía no se pasan")
    if isinstance(pl, dict) and "face" not in pl:
        raise _Cannot("Croquis apoyado en un plano auxiliar: todavía no se pasa")
    rows = [{"id": c["id"], "type": c["type"], "of": list(c["of"]), "value": None if c.get("value") is None else number(c["value"], values),
             "at": {k: number(v[0], values) for k, v in (c.get("at") or {}).items()}} for c in sk["constraints"] if c.get("driving", True)]
    rows += [{"id": d["id"], "type": SO.DIMS[d["type"]], "of": list(d["of"]), "value": number(d["value"], values), "at": {}}
             for d in sk["dims"] if d.get("driving")]
    keep = ("id", "type", "p", "a", "b", "c", "s", "e", "r", "ccw", "construction")
    return {"frame": seen["frame"], "plane": None if isinstance(pl, dict) else pl, "offset": number(f.get("offset") or 0, values), "moved": bool(s.get("place")),
            "on": seen.get("on"), "free": SO.solve(f["sketch"], values)[1].dof, "ref": pl if isinstance(pl, dict) else None,
            "entities": [{k: e[k] for k in keep if k in e} for e in sk["entities"]], "constraints": rows}


def shape_text(row: dict, folder: str) -> str:
    """La forma de un paso en STEP, para llevarla dentro del guion."""
    path = os.path.join(folder, "forma.step")
    solid.run({"step": [row["after"]["file"]], "to": path}, folder)
    with open(path, encoding="latin-1") as f:
        return f.read()


def save(doc: dict, path: str, program: str = "freecad", version: str = "", files: str | None = None) -> dict:
    """Escribe una pieza de FORMS para `program`: el archivo listo para abrir (`.FCStd`) o un guion. Pasa por el registro:
    apagado, lanza `CadError`. Devuelve lo que va como forma."""
    from cad_read import registry as R

    from . import catia, freecad, freecad_file
    R.require(program, R.WRITE)
    version = R.version(program, version)
    with tempfile.TemporaryDirectory(prefix="pf_cad_") as work:
        t = describe(doc, work, files)
        if program == "freecad" and path.lower().endswith(".fcstd"):
            freecad_file.write(t, path, work)
            return {"path": path, "version": version, "lost": t["lost"], "steps": [s["type"] for s in t["steps"]]}
        if program == "catia_script":
            text, code = catia.write(t), "cp1252"           # CATIA lee el guion con las letras de Windows, no en UTF-8
        else:
            shapes = {s["id"]: shape_text(s, work) for s in t["steps"] if s["type"] == "shape"}
            text, code = freecad.write(t, shapes | {"": shape_text(t["steps"][-1], work)}), "utf-8"
    tmp = path + ".part"
    with open(tmp, "w", encoding=code, errors="strict" if code == "utf-8" else "replace", newline="\n" if code == "utf-8" else "\r\n") as f:
        f.write(text)
    os.replace(tmp, path)
    return {"path": path, "version": version, "lost": t["lost"], "steps": [s["type"] for s in t["steps"]]}

"""Colores de trabajo y grupos de operaciones (D-294), sin Qt ni OCCT. Van aparte del material: no cambian de qué está hecha la pieza ni lo que pesa,
ni la receta del sólido (cambiarlos no recalcula nada).

`part["paint"]` = {"ops": {operación: color}, "bodies": {cuerpo: color}, "faces": [{"id", "ref", "color", "at"}]} y `part["groups"]` = [{"id", "name",
"ops": [operaciones seguidas], "color": color | "", "hide": oculto en la vista}]; el de la pieza sigue en `part["color"]`. Manda lo más concreto:
**cara › operación › grupo › cuerpo › pieza**. Una cara se guarda con su referencia, como en un redondeo: el motor dice cuál es ahora (`rebuild` con
`paint` → `painted` = {cara guardada: [caras de ahora]}); si ya no está, `lost` la dice: el color no se pasa a otra.
"""
from __future__ import annotations

import json
import re

D_COLOR = "#B9BDC6"                                          # el de `doc.COLOR`
HEX = re.compile(r"#[0-9A-F]{6}")
SWATCHES = ("#E5636B", "#F0A04B", "#E8D25C", "#8FCB62", "#52C7A8", "#6AA8F0", "#B287F0", "#F08CC0", "#F4F5F8", "#7E8698")

NAMES = ("rojo", "naranja", "amarillo", "verde", "turquesa", "azul", "violeta", "rosa", "blanco", "gris")


def color(c) -> str:
    c = str(c or "").upper()
    return c if HEX.fullmatch(c) else ""


def name(c: str) -> str:
    """Cómo se llama un color de la paleta; de los demás, su código."""
    return dict(zip(SWATCHES, NAMES)).get(color(c), color(c))


def paint(part: dict) -> dict:
    """Lo pintado, con la forma debida (una copia)."""
    p = part.get("paint") if isinstance(part.get("paint"), dict) else {}
    pick = lambda k: {str(i): color(c) for i, c in (p.get(k) if isinstance(p.get(k), dict) else {}).items() if color(c)}  # noqa: E731
    faces = [dict(f) for f in (p.get("faces") if isinstance(p.get("faces"), list) else []) if isinstance(f, dict) and isinstance(f.get("ref"), dict)
             and isinstance(f["ref"].get("names"), list) and isinstance(f.get("id"), str) and color(f.get("color"))]
    return {"ops": pick("ops"), "bodies": pick("bodies"), "faces": faces}


def groups(part: dict) -> list[dict]:
    """Los grupos que valen: cada operación en uno solo, y las que ya no existen, fuera."""
    have, used, out = [f["id"] for f in part.get("features") or []], set(), []
    for g in part.get("groups") if isinstance(part.get("groups"), list) else ():
        if not isinstance(g, dict) or not isinstance(g.get("id"), str):
            continue
        mine = g.get("ops") if isinstance(g.get("ops"), list) else []
        at = [i for i, k in enumerate(have) if k in mine and k not in used]
        ops = [k for k in have[at[0]:at[-1] + 1] if k not in used] if at else []      # lo que se mete en medio, dentro: si no, no irían seguidas
        if ops:
            used.update(ops)
            out.append({**g, "name": str(g.get("name") or "Grupo")[:80], "ops": ops, "color": color(g.get("color")), "hide": bool(g.get("hide"))})
    return out


def tidy(part: dict) -> None:
    """Quita lo pintado y los grupos de lo que ya no existe (las caras perdidas se quedan, para poder decirlo)."""
    if "groups" in part:
        part["groups"] = groups(part)
    if "paint" in part:
        p, have = paint(part), {f["id"] for f in part.get("features") or []}
        p["ops"] = {k: c for k, c in p["ops"].items() if k in have}
        part["paint"] = p


def group_of(part: dict, fid: str) -> dict | None:
    return next((g for g in groups(part) if fid in g["ops"]), None)


def get_group(part: dict, gid: str) -> dict | None:
    return next((g for g in groups(part) if g["id"] == gid), None)


# ------------------------------------------------------------------------------------------------- pintar
def key(ref: dict) -> str:
    """Una cara guardada, como nombre: la misma referencia es la misma cara, también al deshacer."""
    return json.dumps(ref, sort_keys=True, separators=(",", ":"))


def ask(part: dict) -> list[dict]:
    """Lo que se le pide al motor: qué cara es ahora cada una de las pintadas."""
    return [f["ref"] for f in paint(part)["faces"]]


def where(ref: dict, faces: list[dict], painted: dict | None) -> list[int] | None:
    """Qué caras son ahora esa: lo que dijo el motor o, recién pintada, la que tiene esa misma referencia. None si aún no se sabe."""
    got = (painted or {}).get(key(ref))
    if got is not None:
        return got
    return [i for i, f in enumerate(faces) if f.get("ref") == ref] or None


def _makers(names, order: dict) -> list[str]:
    """Las operaciones que han hecho una cara: la última, delante."""
    return sorted({k for n in names if (k := n.split("/", 1)[0]) in order}, key=order.get, reverse=True)


def of_faces(part: dict, faces: list[dict], painted: dict | None = None, piece: str = "") -> list[tuple[str, str]]:
    """(color, de quién: face · op · group · body · piece) de cada cara. `faces` = las de `topology`; `piece` = otro color para la pieza (el que lleva en un
    ensamblaje)."""
    p, piece = paint(part), color(piece) or color(part.get("color")) or D_COLOR
    order = {f["id"]: i for i, f in enumerate(part.get("features") or [])}
    ways = ((p["ops"], "op"), ({k: g["color"] for g in groups(part) if g["color"] for k in g["ops"]}, "group"))
    own = {i: color(f["color"]) for f in p["faces"] for i in where(f["ref"], faces, painted) or ()}
    out, seen = [], {}
    for i, f in enumerate(faces):
        if i in own:
            out.append((own[i], "face"))
            continue
        k = (tuple(f["names"]), f.get("body"))
        if k not in seen:
            by = _makers(f["names"], order) if ways[0][0] or ways[1][0] else ()
            seen[k] = next(((w[o], n) for w, n in ways for o in by if o in w), None) or ((p["bodies"][f["body"]], "body") if f.get("body") in p["bodies"] else (piece, "piece"))
        out.append(seen[k])
    return out


def hidden(part: dict, faces: list[dict]) -> set[int]:
    """Las caras de los grupos que se han ocultado en la vista."""
    ops = {k for g in groups(part) if g.get("hide") for k in g["ops"]}
    order = {f["id"]: i for i, f in enumerate(part.get("features") or [])}
    return {i for i, f in enumerate(faces) if ops and (by := _makers(f["names"], order)) and set(by) <= ops}


def look_key(part: dict | None) -> str:
    """Lo que cambia cómo se ve, sin contar el color de la pieza."""
    return json.dumps([paint(part), [(g["ops"], g["color"]) for g in groups(part)]], sort_keys=True) if part and (part.get("paint") or part.get("groups")) else ""


def shown_whole(part: dict | None) -> dict | None:
    """La pieza sin nada oculto: así se ve en un ensamblaje, en una miniatura y al llevarla fuera."""
    return {**part, "groups": [{**g, "hide": False} for g in groups(part)]} if part and part.get("groups") else part


def lost(part: dict, faces: list[dict], painted: dict | None) -> list[dict]:
    """Las pintadas a mano que el motor ha buscado y ya no están."""
    return [f for f in paint(part)["faces"] if where(f["ref"], faces, painted) == []]


def forget(part: dict, ids) -> None:
    """Deja de buscar unas pintadas que ya no están."""
    p = paint(part)
    p["faces"] = [f for f in p["faces"] if f["id"] not in ids]
    part["paint"] = p


def set_op(part: dict, fid: str, c: str) -> None:
    _set(part, "ops", fid, c)


def set_body(part: dict, body: str, c: str) -> None:
    _set(part, "bodies", body, c)


def _set(part: dict, what: str, k: str, c: str) -> None:
    p = paint(part)
    p[what].pop(k, None)
    if color(c):
        p[what][k] = color(c)
    part["paint"] = p


def set_faces(part: dict, which, c: str, faces: list[dict], painted: dict | None = None) -> None:
    """Pinta esas caras (sus números en `faces`) o les quita el color («»)."""
    which = set(which)
    if color(c) and any(not faces[i].get("ref") for i in which):
        raise ValueError("Esa cara no se podría reconocer si la pieza cambia: pinta su operación")
    p = paint(part)
    n = max((int(f["id"][1:]) for f in p["faces"] if re.fullmatch(r"c\d+", f["id"])), default=0)
    p["faces"] = [f for f in p["faces"] if not which & set(where(f["ref"], faces, painted) or ())]
    for i in sorted(which) if color(c) else ():
        n += 1
        p["faces"].append({"id": f"c{n}", "ref": faces[i]["ref"], "color": color(c), "at": [round(float(x), 4) for x in faces[i]["center"]]})
    part["paint"] = p


# ------------------------------------------------------------------------------------------------- grupos
def whole(part: dict, fids) -> set[str]:
    """Lo elegido y los croquis que solo usa ello: un agujero va con el suyo."""
    from . import doc as D
    fids = set(fids)
    return fids | {f["id"] for f in part["features"] if f["type"] == "sketch" and (u := D.uses(part, f["id"])) and set(u) <= fids}


def runs(part: dict, fids) -> list[list[str]]:
    """Lo elegido, en tramos de operaciones seguidas, el más largo delante."""
    out, last = [], None
    for i, f in enumerate(part["features"]):
        if f["id"] in fids:
            if last == i - 1 and out:
                out[-1].append(f["id"])
            else:
                out.append([f["id"]])
            last = i
    return sorted(out, key=len, reverse=True)


def make_group(part: dict, fids, name: str) -> str:
    """Un grupo con esas operaciones, que tienen que ir seguidas: así no cambia el orden, y con él la pieza."""
    rs = runs(part, whole(part, fids))
    if len(rs) != 1:
        raise ValueError("Solo se agrupan operaciones seguidas" if rs else "Elige en el árbol las operaciones que quieres agrupar")
    gs = []
    for g in groups(part):                                    # las que estaban en otro salen de él; si lo parten, se queda el trozo de delante
        ops = [k for k in g["ops"] if k not in rs[0]]
        if ops:
            gs.append({**g, "ops": min(runs(part, set(ops)), key=lambda r: g["ops"].index(r[0]))})
    n = max((int(g["id"][1:]) for g in gs if re.fullmatch(r"g\d+", g["id"])), default=0) + 1
    part["groups"] = [*gs, {"id": f"g{n}", "name": name.strip()[:80] or "Grupo", "ops": rs[0], "color": "", "hide": False}]
    return f"g{n}"


def edit_group(part: dict, gid: str, **kw) -> None:
    gs = groups(part)
    next(g for g in gs if g["id"] == gid).update(kw)
    part["groups"] = gs


def ungroup(part: dict, gid: str) -> None:
    """Deshace el grupo: las operaciones se quedan donde están."""
    part["groups"] = [g for g in groups(part) if g["id"] != gid]

"""Otra versión de toda la serie (D-433, pieza 5; lámina «VersionesPlantillas», hoja 5). Sin Qt.

Los carteles de una serie (`team_series`, un diseño de GRAPHICS por equipo) reciben los mismos formatos como
versiones de cada cartel (`graphics_versions`), cada uno con su propia colocación (`graphics_relayout`). Lo
retocado a mano no se pisa: solo se añaden versiones, las de antes se quedan. Un formato que cambiaría algo más que
el sitio y el tamaño (D-426) no se crea en ese cartel, y se dice.

- `plan(s, formats)` = lo que pasaría, sin tocar nada: por equipo y formato, la colocación y lo que hay que revisar
  (el equipo sale más pequeño que en los demás, no cabe…).
- `apply(s, formats, cfg_dir, progress, cancel)` = un paso para toda la serie: antes copia los carteles; cancelar a
  mitad o un fallo los devuelve tal cual. Los formatos quedan en `s["versions"]` (los carteles que se añadan después
  los reciben con `missing`/`apply`). Devuelve el paso para `undo`.
- `undo(s, cfg_dir, step)` = quita las versiones que creó ese paso, sin tocar lo hecho después en los carteles.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import time
import uuid

SMALL = 0.82          # un equipo más pequeño que el 82 % de la mediana de los demás, en ese formato, se avisa


class Cancelled(Exception):
    pass


def _design(it: dict):
    import team_series as TS
    return TS._design_of(it)


def _person_share(d: dict, place: dict) -> float | None:
    """El alto del equipo (o la persona) en la versión, en fracción del alto del formato."""
    import graphics_relayout as GR
    rl = GR.roles(d)
    ids = [i for i, r in rl.items() if r == "person"]
    if not ids or ids[0] not in place:
        return None
    return float(place[ids[0]].get("h") or 0)


def plan(s: dict, formats: list[tuple]) -> dict:
    """{"rows": [{"item", "label", "design": d, "cells": {nombre: {"place", "bad", "note", "skip"}}}],
    "count": versiones que se crearían, "notes": [(equipo, texto)]} — sin tocar nada.
    `formats` = [(nombre, w, h, layout)]."""
    import graphics_relayout as GR
    import graphics_versions as GV
    import team_series as TS
    rows, count = [], 0
    for it in s.get("items") or []:
        d = _design(it)
        row = {"item": it.get("id"), "label": TS.label(s, it), "design": d, "cells": {}}
        if d is None:
            row["missing"] = True
            rows.append(row)
            continue
        main = GV.stored(d)
        have = {(round(float(v["w"])), round(float(v["h"]))) for v in main.get("versions") or []}
        for name, w, h, layout in formats:
            c = {"place": {}, "bad": [], "note": "", "skip": ""}
            if (round(float(w)), round(float(h))) in have or (round(float(w)), round(float(h))) == \
                    (round(float(main["w"])), round(float(main["h"]))):
                c["skip"] = "Ya la tiene"
            else:
                c["bad"] = GR.check(main, w, h, layout)
                if c["bad"]:
                    c["skip"] = "No cabe sin cambiar algo más que el sitio y el tamaño"
                else:
                    c["place"] = GR.relayout(main, w, h, layout)
                    count += 1
            row["cells"][name] = c
        rows.append(row)
    small: dict = {}
    for name, w, h, layout in formats:            # el equipo más pequeño que en los demás carteles
        shares = []
        for r in rows:
            c = r["cells"].get(name)
            if c and c["place"] and r.get("design") is not None:
                v = _person_share(GV.stored(r["design"]), c["place"])
                if v:
                    shares.append((r, v / float(h)))
        if len(shares) >= 3:
            med = sorted(v for _r, v in shares)[len(shares) // 2]
            for r, v in shares:
                if v < med * SMALL:
                    r["cells"][name]["note"] = "El equipo sale más pequeño que en los demás carteles."
                    small.setdefault(r["label"], []).append(name if name[:1].isupper() and name[1:2].isdigit()
                                                            else name.lower())
    notes = []
    for who, names in small.items():               # un aviso por equipo, con todos sus formatos
        where = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " y " + names[-1]
        notes.append((who, f"Su foto es más ancha: en {where}, el equipo sale más pequeño que los demás."))
    return {"rows": rows, "count": count, "notes": notes}


def _undo_dir(cfg_dir: str, sid: str) -> str:
    import team_series as TS
    return os.path.join(TS.folder_of(cfg_dir), ".deshacer_versiones", sid)


def apply(s: dict, formats: list[tuple], cfg_dir: str, progress=None, cancel=None) -> str:
    """Crea las versiones en todos los carteles, en un paso. Cancelar a mitad (`cancel()` True) o un error: todo
    como estaba y `Cancelled`. Devuelve el paso."""
    import graphics_engine as G
    import graphics_relayout as GR
    import graphics_versions as GV
    import team_series as TS
    step = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    bdir = os.path.join(_undo_dir(cfg_dir, s["id"]), step)
    os.makedirs(bdir)
    files, made = {}, {}
    for i, it in enumerate(s.get("items") or []):
        if it.get("design") and os.path.exists(it["design"]):
            dst = os.path.join(bdir, f"{i}.json")
            shutil.copy2(it["design"], dst)
            files[it["design"]] = dst
    old_series = copy.deepcopy(s)
    items = [it for it in s.get("items") or [] if it.get("design") in files]
    with TS.open_posters(s, "Versiones de la serie"):
        try:
            for n, it in enumerate(items):
                if cancel is not None and cancel():
                    raise Cancelled()
                if progress is not None:
                    progress(n, len(items), TS.label(s, it))
                d = G.load(it["design"])
                if isinstance(d.get("version_active"), dict):
                    GV.deactivate(d)
                have = {(round(float(v["w"])), round(float(v["h"]))) for v in d.get("versions") or []}
                for name, w, h, layout in formats:
                    key = (round(float(w)), round(float(h)))
                    if key in have or key == (round(float(d["w"])), round(float(d["h"]))) or \
                            GR.check(d, w, h, layout):
                        continue
                    v = GV.add(d, name, w, h, placer=GR.placer(layout))
                    made.setdefault(it["design"], []).append(v["id"])
                G.save(d, os.path.dirname(it["design"]))
            known = {(round(float(f["w"])), round(float(f["h"]))) for f in s.get("versions") or []}
            for name, w, h, layout in formats:
                if (round(float(w)), round(float(h))) not in known:
                    s.setdefault("versions", []).append({"name": name, "w": w, "h": h, "layout": layout})
            TS.save(s, cfg_dir)
        except BaseException:
            for dst, src in files.items():           # a mitad: todo como estaba
                shutil.copy2(src, dst)
            s.clear()
            s.update(old_series)
            TS.save(s, cfg_dir)
            shutil.rmtree(bdir, ignore_errors=True)
            raise
    with open(os.path.join(bdir, "paso.json"), "w", encoding="utf-8") as f:
        json.dump({"made": made, "versions_before": old_series.get("versions") or []}, f, ensure_ascii=False)
    return step


def undo(s: dict, cfg_dir: str, step: str) -> int:
    """Quita las versiones que creó `step` (lo demás de cada cartel, también lo hecho después, se queda). Devuelve
    cuántas quitó."""
    import graphics_engine as G
    import graphics_versions as GV
    import team_series as TS
    bdir = os.path.join(_undo_dir(cfg_dir, s["id"]), step)
    with open(os.path.join(bdir, "paso.json"), encoding="utf-8") as f:
        rec = json.load(f)
    n = 0
    with TS.open_posters(s, "Versiones de la serie deshechas"):
        for path, vids in rec["made"].items():
            try:
                d = G.load(path)
            except (OSError, ValueError):
                continue
            if isinstance(d.get("version_active"), dict):
                GV.deactivate(d)
            for vid in vids:
                n += GV.remove(d, vid)
            G.save(d, os.path.dirname(path))
    s["versions"] = rec.get("versions_before") or []
    if not s["versions"]:
        s.pop("versions")
    TS.save(s, cfg_dir)
    shutil.rmtree(bdir, ignore_errors=True)
    return n


def missing(s: dict) -> list[dict]:
    """Los carteles a los que les falta algún formato de la serie (un equipo añadido después):
    [{"item", "label", "formats": [nombres]}]."""
    import team_series as TS
    out = []
    for it in s.get("items") or []:
        d = _design(it)
        if d is None:
            continue
        have = {(round(float(v["w"])), round(float(v["h"]))) for v in d.get("versions") or []}
        lack = [f["name"] for f in s.get("versions") or []
                if (round(float(f["w"])), round(float(f["h"]))) not in have]
        if lack:
            out.append({"item": it.get("id"), "label": TS.label(s, it), "formats": lack})
    return out


def formats_of(s: dict) -> list[tuple]:
    return [(f["name"], f["w"], f["h"], f.get("layout", "auto")) for f in s.get("versions") or []]

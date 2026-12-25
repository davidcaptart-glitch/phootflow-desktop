"""El proyecto de Joyería en disco (sin Qt), con el almacén común (`workspaces.project_store`).

    %APPDATA%\\PhootFlow\\joyeria\\proyectos\\<id>\\proyecto.pfjewel     la joya: lo elegido, no el sólido, que se rehace
    %APPDATA%\\PhootFlow\\joyeria\\talleres\\<id>.json                   los perfiles de taller (`shop`)

    {"format": "phootflow-jewel", "version": 1, "kind": "ring", "id", "name", "client", "notes", "ring": {…}, "shop": id del taller, "stones_price": n | null, "bought_price": n | null,
     "plating": "", "mark": false, "accepted": {código de aviso: valor}, "log": [{"date", "kind", "file", "sha256", "text"}]}

`away` = la pieza de FORMS y la figura de SCULPT de esta joya (`trips`). `sizes` = las otras tallas del mismo diseño (`several`). `accepted` = los avisos que se han dejado a sabiendas, con lo que medía entonces: si cambia, el aviso vuelve. `log` = lo que se ha entregado, con su huella: qué archivo exacto se mandó a fundir. Las claves que no conoce se conservan.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import time
import uuid

import flow_store as FS
from workspaces.project_store import ProjectStore

from . import metals as ME
from . import pieces as PC
from . import rings as R
from . import shop as SH

KINDS = ("ring", *PC.KINDS)
FORMAT, VERSION, EXT = "phootflow-jewel", 1, ".pfjewel"
START = {"size": 54.0, "metal": "silver925", "stone": {"cut": "brilliant", "gem": "diamond", "w": 6.5}, "setting": {"type": "prongs"}}


def new_id() -> str:
    return "joya-" + uuid.uuid4().hex[:12]


def new(name: str = "", ring: dict | None = None) -> dict:
    now, r = time.time(), R.clean(START if ring is None else ring)
    return {"format": FORMAT, "version": VERSION, "kind": r.get("kind", "ring"), "id": new_id(), "name": name or R.title(r), "client": "", "notes": "", "created": now, "modified": now,
            "ring": r, "shop": "", "stones_price": None, "bought_price": None, "plating": "", "mark": False, "accepted": {}, "log": [],
            "compare": [], "photo": "", "price": "", "stone_own": False, "sizes": [], "away": {}}


def normalize(d) -> dict:
    if not isinstance(d, dict) or d.get("format") != FORMAT:
        raise ValueError("No es un proyecto de Joyería")
    if type(d.get("version")) is not int or d["version"] > VERSION:
        raise ValueError("Este proyecto es de una versión más nueva de PhootFlow")
    if d.get("kind", "ring") not in KINDS:
        raise ValueError("No conozco este tipo de joya: es de una versión más nueva de PhootFlow")
    if not isinstance(d.get("ring"), dict):
        raise ValueError("El proyecto está dañado: no tiene la joya")
    out = {**new(ring=d["ring"]), **copy.deepcopy(d)}
    out["ring"] = R.clean(d["ring"])
    out["kind"] = out["ring"].get("kind", "ring")
    for k in ("name", "client", "notes", "shop", "plating"):
        out[k] = str(out[k] or "")
    out["id"] = str(out["id"])
    for k in ("stones_price", "bought_price"):
        p = out[k]
        out[k] = float(p) if type(p) in (int, float) and math.isfinite(p) and p >= 0 else None
    ok = out["accepted"]
    out["accepted"] = {str(k): float(v) for k, v in ok.items() if type(v) in (int, float) and math.isfinite(v)} if isinstance(ok, dict) else {}
    for k in ("photo", "price"):
        out[k] = str(out[k] or "")
    out["stone_own"] = out["stone_own"] is True and out["ring"]["stone"] is not None
    seen = [m["id"] for m in ME.all_metals()]
    out["compare"] = [m for m in dict.fromkeys(out["compare"]) if m in seen] if isinstance(out["compare"], list) and all(isinstance(m, str) for m in out["compare"]) else []
    from . import several as SV
    out["sizes"] = [] if PC.ours(out["ring"]) else SV.clean(out["sizes"], out["ring"]["size"])       # «Tallas» es del anillo
    from . import trips as TR
    out["away"] = TR.clean(out["away"])
    out["mark"], out["log"] = out["mark"] is True, [x for x in out["log"] if isinstance(x, dict)] if isinstance(out["log"], list) else []
    return out


STORE = ProjectStore("joyeria", EXT, normalize, new_id, summary=lambda d: {"client": d["client"], "what": R.title(d["ring"]), "metal": d["ring"]["metal"]})


def note(doc: dict, kind: str, path: str, text: str = "") -> dict:
    """Apunta un archivo entregado con su huella."""
    with open(path, "rb") as f:
        sha = hashlib.sha256(f.read()).hexdigest()
    row = {"date": time.time(), "kind": kind, "file": os.path.basename(path), "sha256": sha, "text": text}
    doc["log"].append(row)
    return row


# ---------------------------------------------------------------------------------------------- talleres
def _shops(cfg: str) -> str:
    d = os.path.join(STORE.root(cfg), "talleres")
    os.makedirs(d, exist_ok=True)
    return d


def save_shop(cfg: str, shop: dict) -> str:
    s = SH.clean(shop)
    path = os.path.join(_shops(cfg), s["id"] + ".json")
    FS._write_json(path, s, compact=False)
    return path


def shops(cfg: str) -> list[dict]:
    """Los perfiles guardados, por nombre. Los que no se pueden leer se saltan."""
    out = []
    for n in os.listdir(_shops(cfg)):
        if n.endswith(".json"):
            try:
                with open(os.path.join(_shops(cfg), n), encoding="utf-8") as f:
                    out.append(SH.clean(json.load(f)))
            except (OSError, ValueError):
                continue
    return sorted(out, key=lambda s: s["name"].casefold())


def shop_of(cfg: str, doc: dict) -> dict:
    """El taller del proyecto; si no tiene o ya no está, uno vacío: todo lo que dependa de él saldrá como que falta."""
    return next((s for s in shops(cfg) if s["id"] == doc["shop"]), None) or SH.new("Sin taller")

"""Lo que se trae a CINEMATICS, enlazado: si el original cambia, se avisa y se decide (sin Qt).

Prendas, piezas, figuras y vehículos llegan por `render3d.link` y los archivos por `render3d.model_import`, igual que a RENDER. Aquí se añade traer
una **escena de RENDER** entera: sus objetos con sus materiales, sus luces, su entorno y sus cámaras, cada una como un plano."""
from __future__ import annotations

import copy

import numpy as np

import cinematics.anim as A
import engineering.mech as ME
import cinematics.model as M
import cinematics.ops as O
from render3d import lights as LT
from render3d import link as LNK
from render3d import model_import as MI
from render3d import scene as SC
from render3d import scene_doc as SD

WHERE = {"scene": "Render", "part": "Forms", "figure": "Sculpt", "garment": "Fashion", "vehicle": "Signage", "mockup": "Brand", "file": "un archivo"}
OPENS = {"scene": "render", "part": "forms", "figure": "sculpt", "garment": "fashion", "vehicle": "ws:signage", "mockup": "ws:brand"}


# ------------------------------------------------------------------ qué hay
def scenes(cfg: str) -> list[dict]:
    return [{"kind": "scene", "path": r["path"], "project": r["id"], "item": r["id"], "name": r["name"], "project_name": "RENDER"}
            for r in SD.STORE.list_projects(cfg) if r["objects"]]


ROWS = {"scene": scenes, "part": LNK.pieces, "figure": LNK.figures, "garment": LNK.garments, "vehicle": LNK.vehicles}


def rows(cfg: str, kind: str) -> list[dict]:
    return ROWS[kind](cfg)


# ------------------------------------------------------------------ leer
def _scene_sig(d: dict) -> str:
    """La huella de lo que se vería: ni el nombre, ni las horas, ni las cámaras (aquí ya son planos)."""
    return LNK._sig(*(d[k] for k in ("nodes", "meshes", "materials", "textures", "lights", "env")))


def _read_scene(cfg: str, src: dict) -> dict:
    try:
        d = SD.STORE.read(src["path"])
    except OSError as e:
        raise LookupError("La escena ya no está en Render.") from e
    import os
    sc, notes = SD.resolve(d, SD.Blobs(os.path.dirname(src["path"])))
    if any(s.get("plate") for s in d["shots"]):
        notes.append("Tu foto de detrás no viene: no se movería con la cámara.")
    sig = _scene_sig(d)
    keep = {k: src[k] for k in ("kind", "path", "project", "item") if src.get(k)}
    return {"scene": {**sc, "nodes": copy.deepcopy(sc["nodes"])}, "takes": d["shots"], "notes": notes, "sig": sig, "name": d["name"], "source": {**keep, "linked": True, "sig": sig}}


def read(cfg: str, src: dict, progress=None) -> dict:
    """Lo enlazado, como está ahora. `LookupError` si ya no existe. Puede tardar: en un hilo."""
    if src["kind"] == "scene":
        return _read_scene(cfg, src)
    got = LNK.read(cfg, src, progress)
    if src["kind"] == "part" and str(src.get("path") or "").lower().endswith(".pfasm"):      # un ensamblaje llega con sus uniones
        import engineering.mech as X
        try:
            got["mech"] = X.card(cfg, src["project"], got)
        except (ValueError, LookupError, OSError, RuntimeError):
            got["notes"] = [*got["notes"], f"Las uniones de «{got['name']}» no se han podido leer: llega sin mecanismo."]
    return got


def source(doc: dict, mid: str) -> dict:
    return doc["scene"]["models"][mid].get("source") or {}


def state(cfg: str, doc: dict, mid: str) -> str:
    """ok · modified (el original ha cambiado) · missing (ya no está) · copied (no avisa)."""
    s = source(doc, mid)
    if s.get("kind") != "scene":
        return LNK.state(cfg, doc["scene"], mid)
    if not s.get("linked"):
        return "copied"
    try:
        return "ok" if _scene_sig(SD.STORE.read(s["path"])) == s.get("sig") else "modified"
    except (LookupError, OSError, ValueError, TypeError):
        return "missing"


# ------------------------------------------------------------------ poner
def _texture(d: dict, blobs: SD.Blobs, sc: dict, k: str | None) -> str | None:
    t = sc["textures"].get(k) if k else None
    if t is None or t["mime"] not in SD.MIMES:
        return None
    sha = blobs.put_tex(t["data"], t["mime"])
    for old, x in d["textures"].items():
        if x["file"] == sha and x["wrap"] == t.get("wrap", "repeat"):
            return old
    new = SC.new_id()
    d["textures"][new] = {"name": t.get("name", ""), "mime": t["mime"], "wrap": t.get("wrap", "repeat"), "file": sha}
    return new


def _env(d: dict, blobs: SD.Blobs, sc: dict) -> dict:
    env = copy.deepcopy(sc["env"])
    if env.get("texture"):
        env["texture"] = _texture(d, blobs, sc, env["texture"])
    return SC.environment(env)


def _light(d: dict, blobs: SD.Blobs, sc: dict, li: dict, mid: str, ids: dict) -> dict:
    """Una luz de la escena de RENDER, con sus excepciones apuntando a los objetos de aquí."""
    out = {**copy.deepcopy(li), "model": mid, "src": li["id"]}
    if out.get("gobo_tex"):
        out["gobo_tex"] = _texture(d, blobs, sc, out["gobo_tex"])
    if out.get("skip"):
        out["skip"] = {k: [ids[i] for i in v if i in ids] for k, v in out["skip"].items()}
    return out


def _ids(d: dict, sc: dict, mid: str) -> dict:
    """{objeto en el original: objeto aquí}."""
    here = {n.get("src"): n["id"] for n in d["nodes"] if n.get("model") == mid}
    return {i: here[p] for i, p in MI._paths(sc["nodes"]).items() if p in here}


def _aside(d: dict, blobs: SD.Blobs, mid: str) -> None:
    """Al lado de lo que ya hay, sin pisarlo."""
    root = d["models"][mid]["root"]
    sc, _n = SD.resolve(d, blobs)
    mine = SC.children(d, [root])
    have = {n["id"] for n in d["nodes"]} - mine - {n["id"] for n in d["nodes"] if n.get("role") == "backdrop"}
    a, b = SC.bbox(sc, have) if have else None, SC.bbox(sc, mine - {n["id"] for n in d["nodes"] if n.get("role") == "backdrop"})
    if a is not None and b is not None:
        SC.node(d, root)["matrix"][0][3] += float(a[1][0] - b[0][0] + (b[1][0] - b[0][0]) * .15)


ROOM = (2.4, 1.7)                                            # cuánto más ancho y más alto que en RENDER: aquí la cámara se mueve y no puede verle el borde


def roomy(d: dict) -> None:
    """El fondo infinito, con sitio para mover la cámara. El suelo no cambia de altura."""
    b = LT.backdrop(d)
    if b is not None and not b.get("roomy"):
        b["matrix"] = (np.asarray(b["matrix"], float) @ np.diag([ROOM[0], ROOM[1], 1, 1])).tolist()
        b["roomy"] = True


def set_floor(d: dict, sc: dict, blobs: SD.Blobs, color: str | None = None) -> None:
    LT.set_backdrop(d, sc, blobs, color)
    roomy(d)


def add(doc: dict, blobs: SD.Blobs, got: dict) -> tuple[str, list[str]]:
    """Mete lo leído. Lo primero que llega trae también la luz, el fondo y el primer plano: nunca se ve una escena a oscuras."""
    d, first = doc["scene"], not M.objects(doc)
    whole = got["source"]["kind"] == "scene"
    if whole and not first:                                                    # un segundo fondo infinito taparía el primero
        gone = {n["id"] for n in got["scene"]["nodes"] if n.get("role") == "backdrop"}
        got = {**got, "scene": {**got["scene"], "nodes": [n for n in got["scene"]["nodes"] if n["id"] not in gone]}}
    mid = MI.add_scene_model(d, blobs, got["scene"], got["name"], dict(got["source"]), floor=not whole)
    notes = list(got["notes"])
    if got.get("mech"):
        doc["mechs"][mid] = got["mech"]
    if not first:
        _aside(d, blobs, mid)
        if whole and got["scene"]["lights"]:
            notes.append(f"Las luces de «{got['name']}» no se han traído: se queda la luz que ya había.")
    elif whole:
        ids = _ids(d, got["scene"], mid)
        d["lights"] = [_light(d, blobs, got["scene"], li, mid, ids) for li in got["scene"]["lights"]]
        d["env"] = _env(d, blobs, got["scene"])
        source(doc, mid).update(light=True, env=SC.environment(d["env"]))
    if first and not d["lights"] and d["env"] == SC.environment(None):
        LT.apply(d, SD.resolve(d, blobs)[0], blobs, "product")
    roomy(d)
    sc, _n = SD.resolve(d, blobs)
    if first and doc["name"] == M.UNNAMED:
        doc["name"] = d["models"][mid]["name"]
    if not first and LT.backdrop(d) and LT.backdrop(d).get("model") is None and LT.backdrop_short(sc):
        set_floor(d, sc, blobs)
        sc, _n = SD.resolve(d, blobs)
    if not doc["shots"]:
        for take in got.get("takes") or ():
            O.add_shot(doc, sc, take=take)
        if not doc["shots"]:
            O.add_shot(doc, sc, name="General")
    return mid, notes


def add_file(doc: dict, blobs: SD.Blobs, path: str, units: str | None = None, up: str = "Y") -> tuple[str, list[str]]:
    """Un archivo GLB u OBJ. `ValueError` si no se puede leer o no dice sus unidades."""
    tmp = SD.new_doc()
    mid, skipped = MI.add_model(tmp, blobs, path, units, up, floor=False)
    sc, _n = SD.resolve(tmp, blobs)
    return add(doc, blobs, {"scene": sc, "notes": skipped, "name": tmp["models"][mid]["name"], "source": tmp["models"][mid]["source"]})


# ------------------------------------------------------------------ al día
def update(doc: dict, blobs: SD.Blobs, mid: str, got: dict | None = None) -> list[str]:
    """Trae lo de ahora. Lo que aquí se ha movido, y los planos, se quedan como están."""
    d, s = doc["scene"], source(doc, mid)
    if s.get("kind") != "scene":
        notes = LNK.update(d, blobs, mid, got)
        own = doc["mechs"].pop(mid, {}).get("own")                              # los límites de este rodaje siguen
        if got and got.get("mech"):
            doc["mechs"][mid] = ME.signed({**{k: v for k, v in got["mech"].items() if k != "sig"}, "own": own}) if own else got["mech"]
        return _still_there(doc, notes)
    new = got["scene"]
    if not s.get("light"):
        new = {**new, "nodes": [n for n in new["nodes"] if n.get("role") != "backdrop"]}
    gone = MI.replace(d, blobs, mid, new)
    src = dict(got["source"])
    if s.get("light"):
        ids, was = _ids(d, new, mid), {li["src"]: li for li in d["lights"] if li.get("model") == mid}
        rest = [li for li in d["lights"] if li.get("model") != mid or li.get("own")]
        d["lights"] = [{**_light(d, blobs, new, li, mid, ids), "id": was[li["id"]]["id"] if li["id"] in was else SC.new_id()}
                       for li in new["lights"] if not was.get(li["id"], {}).get("own")] + rest
        if d["env"] == s.get("env"):                                           # si aquí se ha cambiado el entorno, manda el de aquí
            d["env"] = _env(d, blobs, new)
        src.update(light=True, env=d["env"] if d["env"] != s.get("env") else s["env"])
    d["models"][mid]["source"] = src
    return _still_there(doc, got["notes"] + [f"Ya no está «{g}»." for g in gone])


def _still_there(doc: dict, notes: list[str]) -> list[str]:
    """Si un plano miraba o enfocaba algo que ya no está, o algo que se movía se ha ido, se dice."""
    have = {n["id"] for n in doc["scene"]["nodes"]}
    for s in doc["shots"]:
        for k, what in (("aim", "miraba a"), ("focus_on", "enfocaba")):
            if s[k] and s[k] not in have:
                s[k] = ""
                notes.append(f"El plano «{M.label(doc, s)}» {what} algo que ya no está.")
    import engineering.mech as X
    doc["mechs"] = {k: c for k, c in doc["mechs"].items() if k in doc["scene"]["models"]}
    for tr in [tr for tr in doc["tracks"] if tr["what"] == "motor" and X.driver_of(doc, tr["on"]) is None]:
        doc["tracks"].remove(tr)
        notes.append("Un motor movía algo que ya no se puede mover así: se ha quitado.")
    doc["rigs"] = {k: r for k, r in (doc.get("rigs") or {}).items() if k in have}
    kept = A.clean(doc["tracks"], have, {li["id"] for li in doc["scene"]["lights"]}, doc["rigs"])
    if len(kept) < len(doc["tracks"]):
        notes.append("Algo que se movía ya no está: se ha quitado su movimiento.")
    doc["tracks"] = kept
    return notes


def set_lights(doc: dict, sc: dict, blobs: SD.Blobs, recipe: str) -> None:
    """Todas las luces por unas ya preparadas."""
    LT.apply(doc["scene"], sc, blobs, recipe)
    roomy(doc["scene"])
    _still_there(doc, [])


def unlink(doc: dict, mid: str) -> None:
    source(doc, mid)["linked"] = False


def remove(doc: dict, ids) -> None:
    """Quita objetos de la escena, con lo que llevan dentro."""
    SD.remove_nodes(doc["scene"], ids)
    _still_there(doc, [])


def place(doc: dict, nid: str, matrix) -> None:
    n = SC.node(doc["scene"], nid)
    if n is None:
        raise M.CinemaError("Ese objeto ya no está.")
    n["matrix"], n["moved"] = np.asarray(matrix, float).tolist(), True

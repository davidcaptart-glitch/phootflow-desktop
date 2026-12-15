"""FASHION · Project Document Engine (sin Qt): modelo, operaciones y almacenamiento.

Un proyecto es un JSON «.pffashion» en `%APPDATA%\\PhootFlow\\fashion\\proyectos`:

    {"format": "phootflow-fashion", "version": 1, "id", "name", "season", "created", "modified",
     "garments": [prenda, ...], "active": id de la prenda abierta,
     "assets": {}, "designs": {}, "collections": []}        # (los usan las fases 3 y 5)

    prenda = {"id", "name", "garment": id del catálogo, "garment_version", "size", "variant_of",
              "material": {"id", "color", "visual": {ajustes visuales}},
              "pieces": {pieza: {"material"?, "color"?, "visual": {}}},
              "layers": [capas de arte de fashion_design, de abajo arriba],
              "colorways": [{"id", "name", "data": instantánea de colores (`capture_colors`)}],
              "wash": {"id": WASHES, "amount": 0..1}, "lining": color del forro de la capucha o None,
              "view": {"yaw", "pitch", "fov", "mannequin", "light", "light_angle", "shadows", "bg", "gobo"}}
              (bg = fondo liso de `fashion_gl.BACKGROUNDS` o escena de `fashion_gl.SCENES`; gobo = sombra de ambiente)

La interfaz no toca el documento: llama a las operaciones de aquí, y cada una dice qué cambió. Deshacer y rehacer
usan `flow_history.History` (el historial de instantáneas de FLOW, que no depende del formato).

Guardado: escritura atómica (temporal + `os.replace`), guardado automático desde la ventana, versiones como
mucho cada `VERSION_EVERY` s (y las que se guardan con nombre, que no se tiran), y los proyectos borrados van a
`eliminados/` (se pueden recuperar). Si un proyecto no se puede leer, `load` recupera su última versión.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import time
import uuid

import fashion_garments as FG
import fashion_materials as MA

FORMAT = "phootflow-fashion"
VERSION = 1
EXT = ".pffashion"
KEEP_VERSIONS = 40
VERSION_EVERY = 300.0

VIEW_DEFAULT = {"yaw": 0.0, "pitch": 4.0, "fov": 30.0, "mannequin": False, "light": "Estudio", "light_angle": 0.0,
                "shadows": True, "bg": "Estudio gris", "gobo": "Ninguna", "pose": "worn", "wrinkles": "soft"}


def new_id() -> str:
    return uuid.uuid4().hex[:12]


# ------------------------------------------------------------------ modelo


def new_project(name: str = "Proyecto sin título") -> dict:
    now = time.time()
    return {"format": FORMAT, "version": VERSION, "id": new_id(), "name": name, "season": "", "created": now,
            "modified": now, "garments": [], "active": None, "assets": {}, "designs": {}, "collections": []}


def new_garment(defn: dict, name: str | None = None, size: str | None = None, color: str | None = None) -> dict:
    mat = defn.get("default_material", "cotton")
    return {"id": new_id(), "name": name or defn["name"], "garment": defn["id"],
            "garment_version": defn.get("version", 1), "size": size or defn.get("base", "M"), "variant_of": None,
            "material": {"id": mat, "color": color or "#F4F4F1", "visual": {}}, "pieces": {},
            "layers": [], "colorways": [], "wash": {"id": "none", "amount": 0.6}, "lining": None,
            "view": dict(VIEW_DEFAULT), "created": time.time()}


def normalize(doc: dict) -> dict:
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise ValueError("no es un proyecto de FASHION")
    doc.setdefault("version", VERSION)
    doc.setdefault("id", new_id())
    doc.setdefault("name", "Proyecto sin título")
    doc.setdefault("season", "")
    for k in ("garments", "collections"):
        if not isinstance(doc.get(k), list):
            doc[k] = []
    for k in ("assets", "designs"):
        if not isinstance(doc.get(k), dict):
            doc[k] = {}
    for g in doc["garments"]:
        g.setdefault("id", new_id())
        g.setdefault("name", g.get("garment", "Prenda"))
        g.setdefault("size", "M")
        g.setdefault("variant_of", None)
        g.setdefault("material", {})
        g["material"].setdefault("id", "cotton")
        g["material"].setdefault("color", "#F4F4F1")
        g["material"].setdefault("visual", {})
        g.setdefault("pieces", {})
        g["view"] = dict(VIEW_DEFAULT, **(g.get("view") or {}))
        # capas de arte (fashion_design): las dañadas se descartan, no tumban el proyecto
        g["layers"] = [L for L in (g.get("layers") or []) if _layer_ok(L)]
        g["colorways"] = [c for c in (g.get("colorways") or []) if isinstance(c, dict) and c.get("id")
                          and isinstance(c.get("data"), dict)]
        w = g.get("wash") if isinstance(g.get("wash"), dict) else {}
        g["wash"] = {"id": w.get("id") if w.get("id") in dict(WASHES) else "none",
                     "amount": max(0.0, min(1.0, float(w.get("amount", 0.6) or 0.0)))}
        if not (isinstance(g.get("lining"), str) and len(g["lining"]) == 7):
            g["lining"] = None
    ids = [g["id"] for g in doc["garments"]]
    if doc.get("active") not in ids:
        doc["active"] = ids[0] if ids else None
    return doc


def garment(doc: dict, gid: str | None = None) -> dict | None:
    gid = gid or doc.get("active")
    for g in doc["garments"]:
        if g["id"] == gid:
            return g
    return None


def looks(g: dict, defn: dict, mesh: dict) -> dict:
    """{pieza: aspecto} para el visor."""
    w = g.get("wash") or {}
    wash = (WASH_ID.get(w.get("id", "none"), 0), float(w.get("amount", 0.6)))
    out = {}
    for pid, pc in mesh["pieces"].items():
        lk = MA.resolve(g, defn, pid, pc.get("default_material"))
        # el lavado tiñe toda la tela de la prenda, no la etiqueta; el forro es la cara de dentro de la capucha
        lk["wash"] = wash if pid != "label_in" else (0, 0.0)
        lk["inside"] = g.get("lining") if pid.startswith("hood") else None
        out[pid] = lk
    return out


# ------------------------------------------------------------------ operaciones (devuelven qué hay que rehacer)
# "mesh": cambia la geometría (talla, prenda); "look": solo el aspecto; "list": la lista de prendas


def add_garment(doc: dict, defn: dict, **kw) -> dict:
    g = new_garment(defn, **kw)
    doc["garments"].append(g)
    doc["active"] = g["id"]
    return g


def duplicate_garment(doc: dict, gid: str, as_variant: bool = True) -> dict:
    src = garment(doc, gid)
    g = copy.deepcopy(src)
    g["id"] = new_id()
    g["created"] = time.time()
    g["name"] = src["name"] + (" · variante" if as_variant else " (copia)")
    g["variant_of"] = src["id"] if as_variant else src.get("variant_of")
    doc["garments"].insert(doc["garments"].index(src) + 1, g)
    doc["active"] = g["id"]
    return g


def remove_garment(doc: dict, gid: str) -> None:
    doc["garments"] = [g for g in doc["garments"] if g["id"] != gid]
    for g in doc["garments"]:
        if g.get("variant_of") == gid:
            g["variant_of"] = None
    if doc.get("active") == gid:
        doc["active"] = doc["garments"][0]["id"] if doc["garments"] else None


def move_garment(doc: dict, gid: str, delta: int) -> None:
    gs = doc["garments"]
    i = next(k for k, g in enumerate(gs) if g["id"] == gid)
    j = max(0, min(len(gs) - 1, i + delta))
    gs.insert(j, gs.pop(i))


def rename_garment(doc: dict, gid: str, name: str) -> None:
    garment(doc, gid)["name"] = name.strip() or garment(doc, gid)["name"]


LAYER_TYPES = ("image", "text", "shape", "stripes", "pattern", "trim")


def _layer_ok(L) -> bool:
    """Capa de arte válida (las dañadas se descartan, no tumban el proyecto)."""
    if not (isinstance(L, dict) and L.get("type") in LAYER_TYPES and isinstance(L.get("piece"), str) and L.get("id")
            and all(isinstance(L.get(k), (int, float)) for k in ("x", "y", "w"))):
        return False
    if L["type"] == "image":
        return isinstance(L.get("src"), str)
    if L["type"] in ("shape", "stripes", "pattern"):
        return isinstance(L.get("h"), (int, float)) and L["h"] > 0
    if L["type"] == "trim":
        return isinstance(L.get("edge"), str) and isinstance(L.get("width"), (int, float))
    return True


# ------------------------------------------------------------------ combinaciones de color, lavados y forro

WASHES = [("none", "Sin lavado"), ("vintage", "Vintage"), ("faded", "Desteñido"), ("acid", "Lavado ácido"),
          ("mineral", "Mineral")]
WASH_ID = {k: i for i, (k, _) in enumerate(WASHES)}
LAYER_COLOR_KEYS = ("color", "color2", "colors", "outline", "outline2")


def capture_colors(g: dict) -> dict:
    """Todos los colores de la prenda: tejido, piezas, forro y los del arte que tiene color propio (no imágenes)."""
    return {"base": g["material"].get("color"),
            "pieces": {pid: v["color"] for pid, v in g.get("pieces", {}).items() if v.get("color")},
            "lining": g.get("lining"),
            "layers": {L["id"]: {k: copy.deepcopy(L[k]) for k in LAYER_COLOR_KEYS if k in L}
                       for L in g.get("layers", []) if L["type"] != "image"}}


def add_colorway(g: dict, name: str) -> dict:
    cw = {"id": new_id(), "name": name.strip() or f"Combinación {len(g.get('colorways', [])) + 1}",
          "data": capture_colors(g)}
    g.setdefault("colorways", []).append(cw)
    return cw


def update_colorway(g: dict, cid: str) -> bool:
    cw = next((c for c in g.get("colorways", []) if c["id"] == cid), None)
    if cw is None:
        return False
    cw["data"] = capture_colors(g)
    return True


def apply_colorway(g: dict, cid: str) -> bool:
    """Pone los colores guardados; lo que no estaba en la combinación (piezas o capas nuevas) se queda como está."""
    cw = next((c for c in g.get("colorways", []) if c["id"] == cid), None)
    if cw is None:
        return False
    d = cw["data"]
    if d.get("base"):
        g["material"]["color"] = d["base"]
    for pid, v in g.get("pieces", {}).items():
        if pid not in d.get("pieces", {}):
            v.pop("color", None)
    for pid, c in d.get("pieces", {}).items():
        g["pieces"].setdefault(pid, {})["color"] = c
    g["lining"] = d.get("lining")
    for L in g.get("layers", []):
        for k, v in d.get("layers", {}).get(L["id"], {}).items():
            L[k] = copy.deepcopy(v)
    return True


def remove_colorway(g: dict, cid: str) -> None:
    g["colorways"] = [c for c in g.get("colorways", []) if c["id"] != cid]


def rename_colorway(g: dict, cid: str, name: str) -> None:
    for c in g.get("colorways", []):
        if c["id"] == cid and name.strip():
            c["name"] = name.strip()


def colorway_swatches(cw: dict, n: int = 5) -> list[str]:
    """Los colores principales de una combinación, para su muestra (sin repetir)."""
    d = cw["data"]
    out = [d.get("base")] + list(d.get("pieces", {}).values()) + [d.get("lining")]
    for v in d.get("layers", {}).values():
        out += v.get("colors") or []
        out += [v.get(k) for k in ("color", "color2", "outline")]
    seen = []
    for c in out:
        if isinstance(c, str) and len(c) == 7 and c.upper() not in seen:
            seen.append(c.upper())
    return seen[:n]


def set_wash(g: dict, wid: str, amount: float | None = None) -> None:
    if wid not in WASH_ID:
        raise ValueError(f"lavado desconocido «{wid}»")
    g.setdefault("wash", {"id": "none", "amount": 0.6})["id"] = wid
    if amount is not None:
        g["wash"]["amount"] = max(0.0, min(1.0, float(amount)))


def set_lining(g: dict, color: str | None) -> None:
    if color is not None:
        color = color.upper()
        if not (len(color) == 7 and color.startswith("#")):
            raise ValueError(f"color no válido «{color}»")
    g["lining"] = color


def set_size(g: dict, defn: dict, size: str) -> None:
    if size not in defn.get("sizes", FG.SIZES):
        raise ValueError(f"talla «{size}» no disponible")
    g["size"] = size


def set_material(g: dict, mid: str, piece: str | None = None) -> None:
    if mid not in MA.MATERIALS:
        raise ValueError(f"material desconocido «{mid}»")
    if piece:
        g["pieces"].setdefault(piece, {})["material"] = mid
        g["pieces"][piece]["visual"] = {}
    else:
        g["material"]["id"] = mid
        g["material"]["visual"] = {}


def set_color(g: dict, color: str, piece: str | None = None) -> None:
    color = color.upper()
    if not (len(color) == 7 and color.startswith("#")):
        raise ValueError(f"color no válido «{color}»")
    if piece:
        g["pieces"].setdefault(piece, {})["color"] = color
    else:
        g["material"]["color"] = color


def set_visual(g: dict, key: str, value: float, piece: str | None = None) -> None:
    keys = {k for k, *_ in MA.VISUAL_KEYS}
    if key not in keys:
        raise ValueError(key)
    lo, hi = next((a, b) for k, _, a, b in MA.VISUAL_KEYS if k == key)
    value = max(lo, min(hi, float(value)))
    target = g["pieces"].setdefault(piece, {}).setdefault("visual", {}) if piece else g["material"]["visual"]
    target[key] = value


def reset_visual(g: dict, piece: str | None = None) -> None:
    if piece:
        g["pieces"].get(piece, {}).pop("visual", None)
    else:
        g["material"]["visual"] = {}


def clear_piece(g: dict, piece: str) -> None:
    """La pieza vuelve a seguir a la prenda (color, material y ajustes)."""
    g["pieces"].pop(piece, None)


def set_view(g: dict, **kw) -> None:
    for k, v in kw.items():
        if k in VIEW_DEFAULT:
            g["view"][k] = v


def check_catalog(doc: dict, cat: dict) -> list[str]:
    """Avisos de prendas cuyo modelo ya no está o cambió de versión (no se toca nada)."""
    out = []
    for g in doc["garments"]:
        d = cat.get(g["garment"])
        if d is None:
            out.append(f"«{g['name']}»: el modelo «{g['garment']}» ya no está en el catálogo.")
        elif d.get("version", 1) != g.get("garment_version", 1):
            out.append(f"«{g['name']}»: el modelo «{d['name']}» tiene una versión nueva ({d.get('version')}).")
    return out


# ------------------------------------------------------------------ almacenamiento


def root(cfg_dir: str) -> str:
    d = os.path.join(cfg_dir, "fashion")
    os.makedirs(d, exist_ok=True)
    return d


def projects_dir(cfg_dir: str) -> str:
    d = os.path.join(root(cfg_dir), "proyectos")
    os.makedirs(d, exist_ok=True)
    return d


def path_of(cfg_dir: str, pid: str) -> str:
    return os.path.join(projects_dir(cfg_dir), pid + EXT)


def versions_dir(cfg_dir: str, pid: str) -> str:
    return os.path.join(root(cfg_dir), "versiones", pid)


def trash_dir(cfg_dir: str) -> str:
    return os.path.join(root(cfg_dir), "eliminados")


def _write_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def save(cfg_dir: str, doc: dict, version: bool = True) -> str:
    doc["modified"] = time.time()
    p = path_of(cfg_dir, doc["id"])
    _write_json(p, doc)
    if version:
        snapshot(cfg_dir, doc, min_gap=VERSION_EVERY)
    return p


def read(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return normalize(json.load(f))


def load(cfg_dir: str, pid: str) -> tuple[dict, str]:
    """(proyecto, aviso). Si el archivo está dañado se aparta y se recupera la última versión."""
    p = path_of(cfg_dir, pid)
    try:
        return read(p), ""
    except (OSError, ValueError, KeyError, TypeError) as e:
        vs = versions(cfg_dir, pid)
        if os.path.exists(p):
            try:
                os.replace(p, p + f".dañado-{int(time.time())}")
            except OSError:
                pass
        if not vs:
            raise ValueError(f"No se pudo abrir el proyecto ({e}) y no tiene versiones guardadas.")
        doc = restore_version(vs[0]["path"])
        save(cfg_dir, doc, version=False)
        when = time.strftime("%d/%m %H:%M", time.localtime(vs[0]["time"]))
        return doc, f"El proyecto estaba dañado; se ha recuperado la versión del {when}."


def list_projects(cfg_dir: str) -> list[dict]:
    out = []
    d = projects_dir(cfg_dir)
    for n in os.listdir(d):
        if not n.endswith(EXT):
            continue
        p = os.path.join(d, n)
        try:
            with open(p, encoding="utf-8") as f:
                doc = json.load(f)
            out.append({"id": doc["id"], "name": doc.get("name", ""), "modified": doc.get("modified", 0),
                        "garments": len(doc.get("garments", [])), "path": p})
        except (OSError, ValueError, KeyError):
            out.append({"id": n[:-len(EXT)], "name": n[:-len(EXT)] + " (dañado)", "modified": os.path.getmtime(p),
                        "garments": 0, "path": p})
    return sorted(out, key=lambda r: -r["modified"])


def duplicate_project(cfg_dir: str, doc: dict) -> dict:
    d = copy.deepcopy(doc)
    d["id"] = new_id()
    d["name"] = doc["name"] + " (copia)"
    d["created"] = time.time()
    save(cfg_dir, d, version=False)
    return d


def delete_project(cfg_dir: str, pid: str) -> None:
    """A `eliminados/` (no se borra): `restore_deleted` lo devuelve."""
    p = path_of(cfg_dir, pid)
    if os.path.exists(p):
        os.makedirs(trash_dir(cfg_dir), exist_ok=True)
        os.replace(p, os.path.join(trash_dir(cfg_dir), pid + EXT))


def deleted_projects(cfg_dir: str) -> list[dict]:
    d = trash_dir(cfg_dir)
    out = []
    if os.path.isdir(d):
        for n in os.listdir(d):
            if n.endswith(EXT):
                p = os.path.join(d, n)
                try:
                    with open(p, encoding="utf-8") as f:
                        doc = json.load(f)
                    out.append({"id": doc["id"], "name": doc.get("name", ""), "deleted": os.path.getmtime(p), "path": p})
                except (OSError, ValueError, KeyError):
                    continue
    return sorted(out, key=lambda r: -r["deleted"])


def restore_deleted(cfg_dir: str, pid: str) -> str:
    src = os.path.join(trash_dir(cfg_dir), pid + EXT)
    dst = path_of(cfg_dir, pid)
    if os.path.exists(dst):
        raise ValueError("Ya hay un proyecto con ese identificador.")
    shutil.move(src, dst)
    return dst


def snapshot(cfg_dir: str, doc: dict, label: str = "", min_gap: float = 0.0) -> str | None:
    vs = versions(cfg_dir, doc["id"])
    now = time.time()
    if min_gap and vs and now - vs[0]["time"] < min_gap:
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now)) + f"-{int(now * 1000) % 1000:03d}"
    p = os.path.join(versions_dir(cfg_dir, doc["id"]), stamp + EXT)
    _write_json(p, dict(doc, version_label=label, version_time=now))
    for old in vs[KEEP_VERSIONS - 1:]:
        if not old.get("label"):
            try:
                os.remove(old["path"])
            except OSError:
                pass
    return p


def versions(cfg_dir: str, pid: str) -> list[dict]:
    vd = versions_dir(cfg_dir, pid)
    out = []
    if not os.path.isdir(vd):
        return out
    for n in os.listdir(vd):
        if not n.endswith(EXT):
            continue
        p = os.path.join(vd, n)
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        out.append({"path": p, "time": float(d.get("version_time", os.path.getmtime(p))),
                    "label": d.get("version_label", ""), "garments": len(d.get("garments", []))})
    return sorted(out, key=lambda v: -v["time"])


def restore_version(path: str) -> dict:
    doc = read(path)
    doc.pop("version_label", None)
    doc.pop("version_time", None)
    return doc

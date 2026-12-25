"""Proyecto de COMIDA (`.pffood`), sin Qt.

Un proyecto = una carta o una sesión («Carta de otoño») con sus fotos de platos, **por referencia** (el original nunca se
toca). Cada foto guarda lo que se le hace (`plan`), no el resultado: el resultado se calcula (`food.enhance.render`).

    plan = {"level": "soft"|"recommended"|"strong",
            "on": {clean, light, color, texture, background, straighten},   # lo que propongo y tú dejas o quitas
            "amount": {light, color, texture, background} 0..100,           # «Ajustar una a una»
            "spots": [{id, u, v, r, kind "crumb"|"stain", near_food, keep}],  # lo que he encontrado en el plato
            "bg": {kind, shadow, light, blur},                              # «own», «dark», o un fondo nuevo
            "crops": {dest: {dx, dy, zoom, text}}}

Reglas (D-360): nunca se añade comida; lo que parece de la comida se deja y lo quitas tú; un fondo que no es el tuyo es
un montaje y queda apuntado en el archivo."""
from __future__ import annotations

import contextlib
import copy
import hashlib
import json
import os
import threading
import time
import uuid

EXT = ".pffood"
KIND = "phootflow-food"
SCHEMA = 1

LEVELS = {"soft": ("Suave", "Se nota poco.", 0.5),
          "recommended": ("Recomendado", "Apetece y sigue siendo tu plato.", 1.0),
          "strong": ("Fuerte", "Los colores ya no son los del plato.", 1.6)}
STEPS = ("clean", "light", "color", "texture", "background", "straighten")
STEP_NAMES = {"clean": "Limpiar el plato", "light": "Luz", "color": "Color", "texture": "Textura",
              "background": "Fondo", "straighten": "Enderezar"}
AMOUNTED = ("light", "color", "texture", "background")
# fondos: «own» = el tuyo tal cual; «dark» = el tuyo más oscuro y borroso (no es montaje); el resto, fondos nuevos
BACKGROUNDS = {"own": ("El tuyo", False), "dark": ("Oscuro y borroso", False), "light": ("Claro", True),
               "slate": ("Pizarra", True), "cream": ("Crema", True),
               "photo": ("Una foto tuya", True)}
BG_DEFAULT = {"kind": "own", "shadow": 45, "light": 50, "blur": 20, "photo": ""}
STATES = {"untouched": "sin tocar", "working": "mejorándola", "review": "por revisar", "ready": "lista"}
MONTAGE_NOTE = "Es un montaje: el plato es el de la foto; el fondo, no."


def new_id(prefix: str = "fd") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def empty_plan() -> dict:
    return {"level": "recommended", "on": {k: False for k in STEPS}, "amount": {k: 50 for k in AMOUNTED},
            "spots": [], "bg": dict(BG_DEFAULT), "crops": {}, "angle": 0.0, "proposed": False}


def new_project(name: str = "Carta nueva") -> dict:
    return normalize({"id": new_id(), "name": name})


def _num(v, lo, hi, d):
    try:
        return min(hi, max(lo, float(v)))
    except (TypeError, ValueError):
        return d


def clean_plan(p) -> dict:
    out = empty_plan()
    if not isinstance(p, dict):
        return out
    out["level"] = p.get("level") if p.get("level") in LEVELS else "recommended"
    on = p.get("on") if isinstance(p.get("on"), dict) else {}
    out["on"] = {k: bool(on.get(k, False)) for k in STEPS}
    am = p.get("amount") if isinstance(p.get("amount"), dict) else {}
    out["amount"] = {k: _num(am.get(k, 50), 0, 100, 50) for k in AMOUNTED}
    spots = []
    for s in p.get("spots") or []:
        if isinstance(s, dict) and "u" in s and "v" in s:
            spots.append({"id": str(s.get("id") or new_id("sp")), "u": _num(s["u"], 0, 1, 0.5),
                          "v": _num(s["v"], 0, 1, 0.5), "r": _num(s.get("r", 0.01), 0.001, 0.2, 0.01),
                          "kind": s.get("kind") if s.get("kind") in ("crumb", "stain") else "crumb",
                          "near_food": bool(s.get("near_food")), "keep": bool(s.get("keep")),
                          "added": bool(s.get("added"))})
    out["spots"] = spots
    bg = p.get("bg") if isinstance(p.get("bg"), dict) else {}
    out["bg"] = {"kind": bg.get("kind") if bg.get("kind") in BACKGROUNDS else "own",
                 **{k: _num(bg.get(k, BG_DEFAULT[k]), 0, 100, BG_DEFAULT[k]) for k in ("shadow", "light", "blur")},
                 "photo": str(bg.get("photo") or "")}
    if out["bg"]["kind"] == "photo" and not out["bg"]["photo"]:
        out["bg"]["kind"] = "own"
    crops = {}
    for k, c in (p.get("crops") or {}).items():
        if isinstance(c, dict):
            crops[str(k)] = {"dx": _num(c.get("dx", 0), -1, 1, 0), "dy": _num(c.get("dy", 0), -1, 1, 0),
                             "zoom": _num(c.get("zoom", 1), 0.3, 1, 1), "text": bool(c.get("text")),
                             "center": c.get("center") if c.get("center") in ("plate", "food") else "plate"}
    out["crops"] = crops
    out["angle"] = _num(p.get("angle", 0), -15, 15, 0.0)
    out["proposed"] = bool(p.get("proposed"))
    return out


def _photo(p: dict) -> dict:
    return {"id": str(p.get("id") or new_id("ph")), "path": str(p.get("path") or ""),
            "name": str(p.get("name") or os.path.splitext(os.path.basename(str(p.get("path") or "")))[0] or "Plato"),
            "state": p.get("state") if p.get("state") in STATES else "untouched",
            "plan": clean_plan(p.get("plan")), "analysis": p.get("analysis") if isinstance(p.get("analysis"), dict)
            else {}, "delivered": p.get("delivered") if isinstance(p.get("delivered"), dict) else {},
            **{k: v for k, v in p.items() if k not in ("id", "path", "name", "state", "plan", "analysis", "delivered")}}


def dish(d: dict) -> dict:
    """Un plato de la carta completa (`food.menu`): lo que escribes tú y, si tiene, su foto."""
    return {**{k: str(d.get(k) or "").strip() for k in ("section", "name", "desc", "price", "allergens", "photo")},
            "id": str(d.get("id") or new_id("di")), "show": d.get("show") is not False}


def normalize(d: dict) -> dict:
    """Completa y limpia un proyecto (conserva las claves que no conoce)."""
    d = dict(d or {})
    d.setdefault("id", new_id())
    d["kind"], d["schema"] = KIND, SCHEMA
    d["name"] = str(d.get("name") or "Carta nueva")
    d.setdefault("created", time.time())
    d["photos"] = [_photo(p) for p in d.get("photos") or [] if isinstance(p, dict)]
    d["log"] = [x for x in d.get("log") or [] if isinstance(x, dict)]
    d.setdefault("dest", "")
    d["dishes"] = [dish(x) for x in d.get("dishes") or [] if isinstance(x, dict)]
    ids = {p["id"] for p in d["photos"]}
    for x in d["dishes"]:
        if x["photo"] not in ids:
            x["photo"] = ""
    d["menu"] = d.get("menu") if isinstance(d.get("menu"), dict) else {}
    return d


def log(doc: dict, text: str) -> None:
    doc["log"].append({"t": time.time(), "text": text})
    del doc["log"][:-200]


def photo(doc: dict, pid: str) -> dict | None:
    return next((p for p in doc["photos"] if p["id"] == pid), None)


def add_photos(doc: dict, paths) -> list[dict]:
    """Añade fotos por referencia (sin copiar), sin repetir la misma ruta."""
    have = {os.path.normcase(os.path.abspath(p["path"])) for p in doc["photos"]}
    out = []
    for path in paths:
        k = os.path.normcase(os.path.abspath(path))
        if k in have or not os.path.isfile(path):
            continue
        have.add(k)
        p = _photo({"path": os.path.abspath(path)})
        doc["photos"].append(p)
        out.append(p)
    if out:
        log(doc, "Una foto añadida" if len(out) == 1 else f"{len(out)} fotos añadidas")
    return out


def missing(doc: dict) -> list[dict]:
    """Las fotos que ya no están donde estaban (carpeta movida, disco sin conectar)."""
    return [p for p in doc["photos"] if not os.path.isfile(p["path"])]


def relink(doc: dict, folder: str) -> int:
    """Has movido las fotos: se buscan por su nombre en `folder` y dentro de ella. Sigue todo lo hecho con cada una (y lo
    guardado, si se ha movido con ellas). Si hay dos con el mismo nombre, no se elige por ti. Devuelve cuántas."""
    lost = missing(doc)
    want = {os.path.basename(p["path"]).lower() for p in lost}
    found: dict = {}
    for base, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for f in files:
            if f.lower() in want:
                found.setdefault(f.lower(), []).append(os.path.join(base, f))
    n = 0
    for p in lost:
        at = found.get(os.path.basename(p["path"]).lower()) or []
        if len(at) != 1:
            continue
        old, new = os.path.dirname(p["path"]), os.path.dirname(os.path.abspath(at[0]))
        for f in (p.get("delivered") or {}).get("files", []):
            if os.path.normcase(f["path"]).startswith(os.path.normcase(old) + os.sep) and not os.path.exists(f["path"]):
                f["path"] = new + f["path"][len(old):]
        p["path"] = os.path.abspath(at[0])
        n += 1
    if n:
        log(doc, "Una foto encontrada en su carpeta nueva" if n == 1 else f"{n} fotos encontradas en su carpeta nueva")
    return n


_SEEN = threading.local()


@contextlib.contextmanager
def seen(memo: dict):
    """Mientras dura, lo que ya se miró en el disco no se vuelve a mirar (`memo` lo guarda y lo vacía quien llama). Con 300
    platos, cada cambio miraba miles de archivos."""
    _SEEN.memo = memo
    try:
        yield
    finally:
        _SEEN.memo = None


def _once(what: str, path: str, fn):
    memo = getattr(_SEEN, "memo", None)
    if memo is None:
        return fn(path)
    k = (what, path)
    if k not in memo:
        memo[k] = fn(path)
    return memo[k]


def is_file(path: str) -> bool:
    return _once("file", path, os.path.isfile)


def _look(path: str) -> str | None:
    import product.cutout as CO
    return CO.look(path) or None                    # el archivo y lo repasado en Studio o Edits


def made_of(ph: dict) -> list:
    """Con qué se hace el resultado: lo elegido y cómo está la foto (el archivo y lo hecho en Studio o Edits)."""
    f = _once("look", ph["path"], _look)
    plan = json.dumps([ph["plan"], ph["name"]], sort_keys=True, ensure_ascii=False)
    return [hashlib.sha256(plan.encode()).hexdigest()[:16], f]


def saved_state(ph: dict) -> str:
    """none (nunca guardada), current, changed (has cambiado algo o la foto es otra) o gone (faltan los archivos)."""
    d = ph.get("delivered") or {}
    if not d.get("files"):
        return "none"
    if not all(is_file(f["path"]) for f in d["files"]):
        return "gone"
    was, now = d.get("of"), made_of(ph)
    if not was:
        return "current"                        # guardada con una versión anterior: no se sabe
    return "changed" if was[0] != now[0] or (now[1] and was[1] != now[1]) else "current"


def remove_photo(doc: dict, pid: str) -> None:
    """Quita la foto del proyecto (el archivo no se toca)."""
    doc["photos"] = [p for p in doc["photos"] if p["id"] != pid]
    for x in doc["dishes"]:
        if x["photo"] == pid:
            x["photo"] = ""


def is_montage(plan: dict) -> bool:
    return bool(plan["on"].get("background")) and BACKGROUNDS[plan["bg"]["kind"]][1]


def changed(plan: dict) -> bool:
    return any(plan["on"].values())


def done_text(plan: dict) -> str:
    """«Qué se ha hecho», en una frase (la lámina, paso 6)."""
    bits = []
    if plan["on"]["clean"]:
        n = sum(1 for s in plan["spots"] if not s["keep"])
        bits.append(f"plato limpio ({n} {'mancha' if n == 1 else 'manchas'})" if n else "plato limpio")
    for k, word in (("light", "luz"), ("color", "color"), ("texture", "textura en la comida")):
        if plan["on"][k]:
            bits.append(word)
    if plan["on"]["background"]:
        kind = plan["bg"]["kind"]
        bits.append("fondo más oscuro" if kind == "dark" else f"fondo «{BACKGROUNDS[kind][0]}» (montaje)"
                    if BACKGROUNDS[kind][1] else "")
    if plan["on"]["straighten"] and abs(plan["angle"]) >= 0.1:
        bits.append("foto enderezada")
    bits = [b for b in bits if b]
    if not bits:
        return "Nada: sale como la hiciste."
    t = ", ".join(bits[:-1]) + (" y " if len(bits) > 1 else "") + bits[-1]
    return t[0].upper() + t[1:] + "."


def copy_plan_to(doc: dict, src_id: str, ids) -> int:
    """«Hacer lo mismo en las otras»: luz, color, textura, fondo, nivel y recortes; las manchas y el giro son de cada
    foto (se vuelven a buscar). Cada una queda «por revisar»."""
    src = photo(doc, src_id)
    n = 0
    for pid in ids:
        p = photo(doc, pid)
        if not p or p is src:
            continue
        plan = clean_plan(copy.deepcopy(src["plan"]))
        own = p["plan"]
        plan["spots"], plan["angle"] = own["spots"], own["angle"]
        plan["on"]["clean"] = own["on"]["clean"] if own["proposed"] else plan["on"]["clean"]
        plan["on"]["straighten"] = own["on"]["straighten"] if own["proposed"] else False
        plan["proposed"] = own["proposed"]
        p["plan"] = plan
        p["state"] = "review"
        n += 1
    if n:
        log(doc, f"Lo mismo que en «{src['name']}» en " + ("otra foto" if n == 1 else f"otras {n} fotos"))
    return n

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

import copy
import os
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
        log(doc, f"{len(out)} foto(s) añadida(s)")
    return out


def remove_photo(doc: dict, pid: str) -> None:
    """Quita la foto del proyecto (el archivo no se toca)."""
    doc["photos"] = [p for p in doc["photos"] if p["id"] != pid]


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
        log(doc, f"Lo mismo que en «{src['name']}» en {n} foto(s)")
    return n

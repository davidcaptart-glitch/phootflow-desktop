"""Perfiles de categoría de PRODUCT STUDIO (sin Qt): datos, no código por categoría.

Los incluidos están en `assets/product/categorias.json`; los del usuario, uno por archivo, en
`%APPDATA%\\PhootFlow\\product\\categorias\\<id>.json` y mandan por id (borrar el archivo devuelve el incluido).

    {"id", "name", "ratios": [[w, h], ...], "shots": [papeles de product.model.ROLES],
     "workflows": [flujos de `workflows()`], "scenes": [estilos de escena], "lighting": [esquemas de luz],
     "preflight": {"min_long_px", "fill_min", "fill_max" (% del encuadre que ocupa el producto),
                   "background": "white" | "neutral" | "any", "sharp_min"?}, "notes"}

`scenes`, `lighting` y las reglas de `preflight` las usan las fases 3–5: aquí se guardan y se validan, y las claves
que no se conocen se conservan (un perfil de una versión más nueva se abre sin perder nada).
"""
from __future__ import annotations

import copy
import json
import os
import trash
import re

import flow_store as FS
import product.model as PM
from textos import coma

ASSET = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "product",
                     "categorias.json")
BACKGROUNDS = {"white": "Blanco puro", "neutral": "Neutro (blanco, gris o color liso)", "any": "Cualquiera"}
KNOWN = {"id", "name", "ratios", "shots", "workflows", "scenes", "lighting", "preflight", "notes", "origin"}
DEFAULT = "otros"

_builtin: dict | None = None


# Nombres de las escenas y luces de los perfiles, para enseñarlos (en el archivo van por clave)
PLAIN = {"beauty": "Belleza", "cinematic": "Cine", "clinical": "Clínico", "color_pop": "Color vivo",
         "dark_studio": "Estudio oscuro", "editorial": "Editorial", "futuristic": "Futurista", "glass": "Cristal",
         "industrial": "Industrial", "interior": "Interior", "luxury": "Lujo", "metallic": "Metal", "minimal": "Minimal",
         "natural": "Natural", "organic": "Orgánico", "playful": "Alegre", "tech": "Tecnología", "urban": "Urbano",
         "ambiente": "Luz ambiente", "contraluz": "Contraluz", "degradado_fondo": "Degradado en el fondo",
         "destellos": "Destellos", "difusa_envolvente": "Difusa y envolvente", "dura_lateral": "Lateral dura",
         "lateral_suave": "Lateral suave", "luz_color": "Luz de color", "rim": "Luz de contorno",
         "sombra_contacto": "Sombra de contacto", "ventana": "Luz de ventana"}


def plain(key: str) -> str:
    """El nombre para leer; una clave propia del usuario, sin guiones bajos."""
    return PLAIN.get(key) or key.replace("_", " ").capitalize()


def _load_builtin() -> dict:
    global _builtin
    if _builtin is None:
        with open(ASSET, encoding="utf-8") as f:
            _builtin = json.load(f)
    return _builtin


def workflows() -> dict:
    """{id: nombre} de los flujos de fotografía (catálogo, publicitaria, detalle, macro…)."""
    return dict(_load_builtin()["workflows"])


def user_dir(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "product", "categorias")


def _ratio(v):
    if isinstance(v, (list, tuple)) and len(v) == 2:
        try:
            w, h = float(v[0]), float(v[1])
        except (TypeError, ValueError):
            return None
        if 0 < w <= 100 and 0 < h <= 100:
            return [int(w) if w.is_integer() else w, int(h) if h.is_integer() else h]
    return None


def clean(p: dict) -> dict:
    """Sanea un perfil. Lo desconocido se conserva tal cual."""
    if not isinstance(p, dict) or not isinstance(p.get("id"), str) or not re.fullmatch(r"[a-z0-9_]{2,40}", p["id"]):
        raise ValueError("Un perfil de categoría necesita un id en minúsculas (letras, números y _).")
    out = copy.deepcopy(p)
    out["name"] = str(p.get("name") or p["id"])[:80]
    out["ratios"] = [r for r in (_ratio(x) for x in p.get("ratios") or []) if r] or [[1, 1]]
    out["shots"] = [s for s in p.get("shots") or [] if s in PM.ROLES] or ["principal"]
    wf = workflows()
    out["workflows"] = [w for w in p.get("workflows") or [] if w in wf]
    for k in ("scenes", "lighting"):
        out[k] = [str(x)[:40] for x in p.get(k) or [] if isinstance(x, str)]
    pf = dict(p.get("preflight") or {}) if isinstance(p.get("preflight"), dict) else {}

    def num(key, default, lo, hi):
        try:
            v = float(pf.get(key, default))
        except (TypeError, ValueError):
            v = default
        return min(hi, max(lo, v))

    pf["min_long_px"] = int(num("min_long_px", 1600, 100, 20000))
    pf["fill_min"] = num("fill_min", 50, 0, 100)
    pf["fill_max"] = max(pf["fill_min"], num("fill_max", 90, 0, 100))
    pf["background"] = pf.get("background") if pf.get("background") in BACKGROUNDS else "any"
    out["preflight"] = pf
    out["notes"] = str(p.get("notes") or "")[:2000]
    return out


def validate(p: dict) -> list[str]:
    """Avisos (no errores) de un perfil: claves desconocidas, papeles o flujos que no existen."""
    warn = [f"Clave desconocida: {k}" for k in p if k not in KNOWN]
    warn += [f"Papel de imagen desconocido: {s}" for s in p.get("shots") or [] if s not in PM.ROLES]
    warn += [f"Flujo desconocido: {w}" for w in p.get("workflows") or [] if w not in workflows()]
    return warn


def builtin_profiles() -> dict:
    return {c["id"]: dict(clean(c), origin="incluida") for c in _load_builtin()["categories"]}


def all_profiles(cfg_dir: str | None = None) -> dict:
    """{id: perfil}, los incluidos en su orden y luego los propios. Un JSON dañado se salta."""
    out = builtin_profiles()
    d = user_dir(cfg_dir) if cfg_dir else ""
    if d and os.path.isdir(d):
        for n in sorted(os.listdir(d)):
            if not n.endswith(".json"):
                continue
            try:
                with open(os.path.join(d, n), encoding="utf-8") as f:
                    p = clean(json.load(f))
            except (OSError, ValueError):
                continue
            p["origin"] = "modificada" if p["id"] in out else "propia"
            out[p["id"]] = p
    return out


def get(cfg_dir: str | None, pid: str) -> dict:
    ps = all_profiles(cfg_dir)
    return ps.get(pid) or ps[DEFAULT]


def save_user(cfg_dir: str, p: dict) -> str:
    p = clean(p)
    p.pop("origin", None)
    path = os.path.join(user_dir(cfg_dir), p["id"] + ".json")
    FS._write_json(path, p, compact=False)
    return path


def delete_user(cfg_dir: str, pid: str) -> bool:
    """Quita el perfil propio (si era una modificación de uno incluido, vuelve el incluido)."""
    try:
        trash.remove(os.path.join(user_dir(cfg_dir), pid + ".json"))
        return True
    except OSError:
        return False


def ratio_label(r) -> str:
    return f"{coma(r[0]):g}:{coma(r[1]):g}"

"""Perfiles de tipo de retrato de PORTRAIT STUDIO (sin Qt): datos, no código por tipo.

Los incluidos están en `assets/portrait/perfiles.json` (los 10 del encargo); los del usuario, uno por archivo, en
`%APPDATA%\\PhootFlow\\portrait\\perfiles\\<id>.json` y mandan por id (borrar el archivo devuelve el incluido).

    {"id", "name", "description", "ratios": ["4:5", …] (los de `smartcrop.RATIOS` que se ofrecen primero),
     "retouch": natural | editorial | beauty, "studio_preset": nombre de `studio_engine.LIGHTCRAFT_PRESETS` o "",
     "bw": bool, "lighting": [esquemas de portrait.model.LIGHTING], "backgrounds": [nombres],
     "shots": [{"title", "ratio", "notes"}], "exports": [ids de EXPORTS],
     "events_type": tipo de sesión de Events (session_setup), "sensitive": bool}

El retoque de cada nivel son ajustes de las capas de Edits (`skin`, `portrait`), en la fase 3; aquí solo se elige
el nivel. Las claves que no se conocen se conservan (un perfil de una versión más nueva se abre sin perder nada).
"""
from __future__ import annotations

import copy
import json
import os
import trash
import re

import flow_store as FS
import portrait.model as RM

ASSET = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "portrait",
                     "perfiles.json")
DEFAULT = "studio"
RETOUCH = {"natural": "Natural", "editorial": "Editorial", "beauty": "Beauty"}
EVENTS_TYPES = ("retrato", "exterior")

# Salidas de entrega (`portrait.delivery`), como datos:
#   long_px (lado largo) o box (caja exacta, ancho × alto en vertical) · ratio · use = permiso que hace falta
#   (`portrait.model.CONSENT_USES`, "" = la copia del propio cliente) · file = nombre del archivo ({cliente}, {n}) ·
#   head = la cara ocupa esa parte del alto (foto de perfil) · turn = una foto apaisada usa la caja apaisada.
# Nunca se amplía una foto: si no llega a la medida, sale a la suya y se avisa.
EXPORTS = {
    "full": {"name": "Entrega completa", "ratio": "", "use": "", "file": "{cliente} - {n}"},
    "web": {"name": "Web y portfolio", "long_px": 2048, "ratio": "", "use": "portfolio",
            "file": "{cliente} - portfolio {n}"},
    "instagram_portrait": {"name": "Instagram vertical", "box": [1080, 1350], "ratio": "4:5", "use": "social",
                           "file": "{cliente} - Instagram {n}"},
    "linkedin": {"name": "Foto de perfil de LinkedIn", "box": [1200, 1200], "ratio": "1:1", "use": "social",
                 "file": "{cliente} - LinkedIn {n}", "head": 0.42},
    "corporate_web": {"name": "Web corporativa (ficha de equipo)", "box": [800, 1000], "ratio": "4:5",
                      "use": "corporate", "file": "{cliente} - equipo {n}", "head": 0.36},
    "casting": {"name": "Plataformas de casting", "box": [1600, 2000], "ratio": "4:5", "use": "casting",
                "file": "{cliente} - casting {n}"},
    "comp_card": {"name": "Comp card (A5, 300 ppp)", "box": [1748, 2480], "ratio": "", "use": "casting",
                  "file": "{cliente} - comp card", "design": True},
    "print_20x30": {"name": "Copia 20 × 30 cm (300 ppp)", "box": [2362, 3543], "ratio": "2:3", "use": "",
                    "file": "{cliente} - 20x30 {n}", "turn": True},
    "print_30x40": {"name": "Copia 30 × 40 cm (300 ppp)", "box": [3543, 4724], "ratio": "3:4", "use": "",
                    "file": "{cliente} - 30x40 {n}", "turn": True},
}
KNOWN = {"id", "name", "description", "ratios", "retouch", "studio_preset", "bw", "lighting", "backgrounds",
         "shots", "exports", "events_type", "sensitive", "origin"}

_builtin: dict | None = None


def _load_builtin() -> dict:
    global _builtin
    if _builtin is None:
        with open(ASSET, encoding="utf-8") as f:
            data = json.load(f)
        _builtin = {p["id"]: clean(dict(p, origin="builtin")) for p in data["profiles"]}
    return _builtin


def user_dir(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "portrait", "perfiles")


def _ratio(v) -> str:
    v = str(v or "").strip()
    return v if re.fullmatch(r"\d{1,2}:\d{1,2}", v) else ""


def clean(p: dict) -> dict:
    """Sanea un perfil. Lo que no existe (esquema de luz, salida, nivel) se descarta; las claves desconocidas se
    conservan tal cual."""
    if not isinstance(p, dict):
        raise ValueError("No es un perfil de retrato.")
    pid = str(p.get("id") or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9_-]{2,40}", pid):
        raise ValueError(f"Identificador de perfil no válido: {pid!r}")
    out = {k: copy.deepcopy(v) for k, v in p.items() if k not in KNOWN}
    shots = []
    for s in p.get("shots") or []:
        if isinstance(s, dict) and str(s.get("title") or "").strip():
            shots.append({"title": str(s["title"]).strip()[:160], "ratio": _ratio(s.get("ratio")),
                          "notes": str(s.get("notes") or "")[:2000]})
    out.update({
        "id": pid,
        "name": str(p.get("name") or pid).strip()[:80],
        "description": str(p.get("description") or "").strip()[:400],
        "ratios": [r for r in (_ratio(x) for x in p.get("ratios") or []) if r] or ["4:5"],
        "retouch": p.get("retouch") if p.get("retouch") in RETOUCH else "natural",
        "studio_preset": str(p.get("studio_preset") or "")[:60],
        "bw": bool(p.get("bw")),
        "lighting": [x for x in p.get("lighting") or [] if x in RM.LIGHTING and x],
        "backgrounds": [str(x).strip()[:120] for x in p.get("backgrounds") or [] if str(x).strip()],
        "shots": shots,
        "exports": [x for x in p.get("exports") or [] if x in EXPORTS],
        "events_type": p.get("events_type") if p.get("events_type") in EVENTS_TYPES else "retrato",
        "sensitive": bool(p.get("sensitive")),
        "origin": p.get("origin") if p.get("origin") in ("builtin", "user") else "user",
    })
    return out


def builtin() -> dict:
    return copy.deepcopy(_load_builtin())


def user_profiles(cfg_dir: str) -> dict:
    out = {}
    d = user_dir(cfg_dir)
    if not os.path.isdir(d):
        return out
    for n in sorted(os.listdir(d)):
        if not n.endswith(".json"):
            continue
        try:
            with open(os.path.join(d, n), encoding="utf-8") as f:
                p = clean(dict(json.load(f), origin="user"))
        except (OSError, ValueError):
            continue          # uno roto no impide ver los demás
        out[p["id"]] = p
    return out


def all_profiles(cfg_dir: str) -> dict:
    """{id: perfil}: los incluidos en su orden y los del usuario (que sustituyen por id) al final."""
    out = builtin()
    out.update(user_profiles(cfg_dir))
    return out


def get(cfg_dir: str, pid: str) -> dict:
    ps = all_profiles(cfg_dir)
    return ps.get(pid) or ps[DEFAULT]


def save_user(cfg_dir: str, p: dict) -> str:
    p = clean(dict(p, origin="user"))
    os.makedirs(user_dir(cfg_dir), exist_ok=True)
    path = os.path.join(user_dir(cfg_dir), p["id"] + ".json")
    FS._write_json(path, p, compact=False)
    return path


def delete_user(cfg_dir: str, pid: str) -> bool:
    """Borra el perfil propio; si había uno incluido con ese id, vuelve el incluido."""
    path = os.path.join(user_dir(cfg_dir), pid + ".json")
    if not os.path.isfile(path):
        return False
    trash.remove(path)
    return True

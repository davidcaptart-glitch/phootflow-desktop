"""Permisos y roles de COLLABORATION (sin Qt). Fuente única: `assets/collab/roles.json`; los del usuario en
`%APPDATA%\\PhootFlow\\colaboracion\\roles\\*.json` mandan por id (un JSON dañado se ignora)."""
from __future__ import annotations

import glob
import json
import os

from collab.model import CollabError

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "collab")
USER_SUB = os.path.join("colaboracion", "roles")
OWNER_ROLE = "owner"          # implícito: no se asigna; el dueño lo puede todo


def _builtin() -> dict:
    with open(os.path.join(ASSETS, "roles.json"), encoding="utf-8") as f:
        return json.load(f)


_DATA = _builtin()
PERMISSIONS: tuple[str, ...] = tuple(_DATA["permissions"])
IMPLIES: dict[str, tuple[str, ...]] = {k: tuple(v) for k, v in _DATA["implies"].items()}


def expand(perms) -> set[str]:
    """Los permisos y todo lo que implican (cerrado). Los desconocidos se descartan."""
    out: set[str] = set()
    todo = [p for p in perms if p in PERMISSIONS]
    while todo:
        p = todo.pop()
        if p not in out:
            out.add(p)
            todo.extend(IMPLIES.get(p, ()))
    return out


def subtract(perms: set[str], denied) -> set[str]:
    """Quitar un permiso quita también los que lo implican (sin `comment` no se puede `approve`)."""
    denied = set(denied or ())
    return {p for p in perms if not (expand([p]) & denied)}


def clean_role(r: dict) -> dict:
    if not isinstance(r, dict) or not str(r.get("id") or "").strip():
        raise CollabError("Un rol necesita un id.")
    rid = str(r["id"]).strip()
    if rid == OWNER_ROLE:
        raise CollabError("«owner» es el dueño y no se puede definir.")
    perms = [p for p in r.get("permissions", []) if p in PERMISSIONS]
    out = dict(r)
    out.update(id=rid, label=str(r.get("label") or rid), permissions=perms)
    return out


def roles(cfg_dir: str | None = None) -> dict[str, dict]:
    out = {r["id"]: clean_role(r) for r in _DATA["roles"]}
    if cfg_dir:
        for p in sorted(glob.glob(os.path.join(cfg_dir, USER_SUB, "*.json"))):
            try:
                with open(p, encoding="utf-8") as f:
                    r = clean_role(json.load(f))
            except (OSError, ValueError, CollabError):
                continue
            out[r["id"]] = r
    return out


def save_role(cfg_dir: str, role: dict) -> dict:
    r = clean_role(role)
    folder = os.path.join(cfg_dir, USER_SUB)
    os.makedirs(folder, exist_ok=True)
    tmp = os.path.join(folder, r["id"] + ".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(folder, r["id"] + ".json"))
    return r


def role_permissions(role: dict | None, extra=(), denied=()) -> set[str]:
    return subtract(expand(list((role or {}).get("permissions", [])) + list(extra or ())), denied)

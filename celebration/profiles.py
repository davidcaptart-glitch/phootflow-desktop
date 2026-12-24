"""Perfiles de celebración (sin Qt): qué momentos, servicios, papeles, fotos de grupo y galerías propone cada
tipo de evento. Son **datos**, no código: los incluidos en `assets/celebration/perfiles/*.json` y los del usuario
en `%APPDATA%\\PhootFlow\\celebration\\perfiles\\*.json` (uno con el id de un incluido lo sustituye; borrarlo lo
restaura). Ninguno es obligatorio: el perfil «general» sirve para cualquier celebración y la boda no se impone a
nadie.

Campos (todos opcionales salvo `id` y `name`):
    types       tipos de celebración (celebration.model.TYPES) para los que se propone
    roles       papeles que se ofrecen primero al añadir personas
    moments     [{name, kind, start, end, shot, priority, notes}]  cronología de partida
    services    ["Reportaje completo", …]
    group_shots [{title, roles}]  lista de fotos de grupo (los papeles dicen quién sale)
    galleries   galerías que se propondrán en la fase 6
    album       nombre del álbum que se propondrá en la fase 5
    story       orden de los momentos (kind) para la narrativa visual (fase 3)
    events_type tipo de sesión de Events (session_setup.TYPES) para las fotos (fase 2)
"""
from __future__ import annotations

import json
import os
import trash
import re

import celebration.model as CM
import flow_store as FS

SCHEMA = 1
DEFAULT = "general"
_HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUILTIN_DIR = os.path.join(_HERE, "assets", "celebration", "perfiles")


def user_dir(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "celebration", "perfiles")


def clean(p: dict) -> dict:
    """Sanea un perfil: lo desconocido se descarta (un tipo, papel o momento que no existe no rompe nada)."""
    if not isinstance(p, dict):
        raise ValueError("No es un perfil de celebración.")
    pid = str(p.get("id") or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9_-]{2,40}", pid):
        raise ValueError(f"Identificador de perfil no válido: {pid!r}")
    moments = []
    for m in p.get("moments") or []:
        if isinstance(m, dict) and (m.get("name") or m.get("kind")):
            x = CM._moment(m)
            moments.append({k: x[k] for k in ("name", "kind", "start", "end", "shot", "priority", "notes")})
    shots = []
    for f in p.get("group_shots") or []:
        if isinstance(f, dict) and f.get("title"):
            shots.append({"title": str(f["title"])[:200], "roles": [r for r in f.get("roles") or [] if r in CM.ROLES]})
    return {"schema": SCHEMA, "id": pid, "name": str(p.get("name") or pid)[:80],
            "description": str(p.get("description") or "")[:400],
            "types": [t for t in p.get("types") or [] if t in CM.TYPES],
            "roles": [r for r in p.get("roles") or [] if r in CM.ROLES] or list(CM.ROLES),
            "moments": moments,
            "services": [str(s)[:200] for s in p.get("services") or [] if isinstance(s, str) and s.strip()],
            "group_shots": shots,
            "galleries": [str(g)[:80] for g in p.get("galleries") or [] if isinstance(g, str)],
            "album": str(p.get("album") or "")[:120],
            "story": [k for k in p.get("story") or [] if k in CM.MOMENT_KINDS],
            "events_type": str(p.get("events_type") or "auto")[:40]}


def _read_dir(d: str, origin: str) -> dict:
    out = {}
    if not os.path.isdir(d):
        return out
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".json"):
            continue
        try:
            with open(os.path.join(d, fn), encoding="utf-8") as f:
                p = clean(json.load(f))
        except (OSError, ValueError):
            continue   # un perfil dañado no impide abrir el workspace
        p["origin"] = origin
        out[p["id"]] = p
    return out


def builtin() -> dict:
    return _read_dir(BUILTIN_DIR, "incluido")


def all_profiles(cfg_dir: str | None = None) -> dict:
    """{id: perfil}: los incluidos y, encima, los del usuario. «general» siempre existe."""
    out = builtin()
    if cfg_dir:
        for pid, p in _read_dir(user_dir(cfg_dir), "propio").items():
            p["overrides"] = pid in out
            out[pid] = p
    out.setdefault(DEFAULT, clean({"id": DEFAULT, "name": "Celebración", "types": list(CM.TYPES)}) |
                   {"origin": "incluido"})
    return out


def for_type(profiles: dict, type_: str) -> dict:
    """El perfil por defecto de un tipo: el que dice TYPES si existe, si no el primero que lo lista, si no general."""
    want = CM.TYPES.get(type_, ("", DEFAULT))[1]
    if want in profiles:
        return profiles[want]
    return next((p for p in profiles.values() if type_ in p["types"]), profiles[DEFAULT])


def from_project(doc: dict, pid: str, name: str) -> dict:
    """Un perfil nuevo a partir de un proyecto: su cronología (sin personas ni lugares), servicios y fotos de grupo
    (con sus papeles). Así cada estudio guarda su forma de cubrir un tipo de evento."""
    return clean({"id": pid, "name": name, "types": [doc["type"]],
                  "moments": [{k: m[k] for k in ("name", "kind", "start", "end", "shot", "priority", "notes")}
                              for m in doc["moments"]],
                  "services": [s["name"] for s in doc["services"]],
                  "group_shots": [{"title": f["title"], "roles": f["roles"]} for f in doc["group_shots"]]})


def save_user(cfg_dir: str, profile: dict) -> str:
    p = clean(profile)
    path = os.path.join(user_dir(cfg_dir), p["id"] + ".json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    FS._write_json(path, p, compact=False)
    return path


def delete_user(cfg_dir: str, pid: str) -> bool:
    """Borra un perfil propio (si sustituía a uno incluido, vuelve el incluido)."""
    try:
        trash.remove(os.path.join(user_dir(cfg_dir), pid + ".json"))
        return True
    except OSError:
        return False

"""Reglas del usuario (WORKSPACE CONTEXT ENGINE, fase 6; sin Qt).

«Si la carpeta se llama… / está en… / tiene archivos…, ábrela en… con el perfil…». Mandan sobre todo lo que
adivina el motor (nombre, análisis, IA), salvo el contexto guardado de la carpeta (`project`). **Solo eligen
destino y perfil: nunca ejecutan nada.** Con «Abrir sin preguntar» (`direct`) la carpeta se abre allí sin el
selector; si no, el selector la trae marcada.

`%APPDATA%\\PhootFlow\\workspaces\\reglas.json`:

    {"schema": 1, "enabled": true,
     "rules": [{"id": "r1", "name": "Conciertos", "enabled": true, "direct": false,
                "when": {"name_contains": ["concierto", "sala"], "path_contains": [], "exts": []},
                "then": {"target": "events:disco", "profile": "concierto-noche"}}]}

El orden de la lista es la prioridad: gana la primera que coincide. Dentro de un grupo de condiciones basta una;
entre grupos, todas (los vacíos no cuentan); una regla sin condiciones no coincide nunca. Se compara sin tildes ni
mayúsculas. Una regla a un destino que la licencia no abre se ignora (y se dice); a un workspace que aún no se
abre, va a su sustituto.
"""
from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import dataclass

from workspace_context.model import normalize

SCHEMA = 1
NAME = "reglas.json"
CONDITIONS = ("name_contains", "path_contains", "exts")


def path(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "workspaces", NAME)


def _list(v) -> list[str]:
    if isinstance(v, str):
        v = v.split(",")
    return [str(x).strip() for x in (v or []) if str(x).strip()] if isinstance(v, (list, tuple)) else []


def clean_rule(r: dict) -> dict:
    """Regla con la forma esperada; conserva las claves desconocidas."""
    out = dict(r) if isinstance(r, dict) else {}
    out["id"] = str(out.get("id") or uuid.uuid4().hex[:8])
    out["name"] = str(out.get("name") or "").strip() or "Regla sin nombre"
    out["enabled"] = bool(out.get("enabled", True))
    out["direct"] = bool(out.get("direct", False))
    when = dict(out.get("when") or {}) if isinstance(out.get("when"), dict) else {}
    for k in CONDITIONS:
        when[k] = _list(when.get(k))
    when["exts"] = [e.lower() if e.startswith(".") else "." + e.lower() for e in when["exts"]]
    out["when"] = when
    then = dict(out.get("then") or {}) if isinstance(out.get("then"), dict) else {}
    then["target"] = str(then.get("target") or "")
    then["profile"] = str(then.get("profile") or "")
    out["then"] = then
    return out


def load(cfg_dir: str) -> dict:
    p = path(cfg_dir)
    data = {"schema": SCHEMA, "enabled": True, "rules": []}
    if not os.path.isfile(p):
        return data
    try:
        with open(p, encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            raise ValueError
    except (OSError, ValueError):
        try:
            os.replace(p, p + ".dañado")
        except OSError:
            pass
        return data
    data.update(raw)
    data["enabled"] = bool(data.get("enabled", True))
    data["rules"] = [clean_rule(r) for r in data.get("rules", []) if isinstance(r, dict)] \
        if isinstance(data.get("rules"), list) else []
    return data


def save(cfg_dir: str, data: dict) -> None:
    data = dict(data)
    data["schema"] = SCHEMA
    data["rules"] = [clean_rule(r) for r in data.get("rules", [])]
    p = path(cfg_dir)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(p + ".tmp", p)


def describe(r: dict) -> str:
    """Una frase: «Si el nombre contiene «concierto» o «sala» → Events · Discoteca / noche»."""
    from workspace_context import targets as T
    w = r["when"]
    parts = []
    if w["name_contains"]:
        parts.append("el nombre contiene " + " o ".join(f"«{x}»" for x in w["name_contains"]))
    if w["path_contains"]:
        parts.append("la ruta contiene " + " o ".join(f"«{x}»" for x in w["path_contains"]))
    if w["exts"]:
        parts.append("hay archivos " + " o ".join(w["exts"]))
    t = T.get(r["then"]["target"])
    dest = t.name if t is not None else (r["then"]["target"] or "?")
    return ("Si " + " y ".join(parts) if parts else "Sin condiciones (no se aplica)") + f" → {dest}"


def matches(r: dict, folder: str, exts=()) -> str:
    """'' si no coincide; si coincide, el motivo («el nombre contiene «concierto»»)."""
    w = r["when"]
    if not any(w[k] for k in CONDITIONS):
        return ""
    why = []
    name = normalize(os.path.basename(os.path.normpath(folder or "")))
    if w["name_contains"]:
        hit = next((x for x in w["name_contains"] if normalize(x) and normalize(x) in name), None)
        if hit is None:
            return ""
        why.append(f"el nombre contiene «{hit}»")
    if w["path_contains"]:
        full = normalize(folder)
        hit = next((x for x in w["path_contains"] if normalize(x) and normalize(x) in full), None)
        if hit is None:
            return ""
        why.append(f"la ruta contiene «{hit}»")
    if w["exts"]:
        have = {e.lower() for e in exts}
        hit = next((x for x in w["exts"] if x in have), None)
        if hit is None:
            return ""
        why.append(f"hay archivos {hit}")
    return " y ".join(why)


@dataclass
class Hit:
    rule: dict
    target: object          # Target en el que se abre (el de la regla o su sustituto)
    reason: str
    stands_in_for: str = ""


def evaluate(data: dict, folder: str, exts, disc) -> tuple[Hit | None, list[str]]:
    """La primera regla activa que coincide y se puede abrir, y avisos de las que coinciden pero no se abren."""
    from workspace_context import targets as T
    notes = []
    if not data.get("enabled", True):
        return None, notes
    for r in data.get("rules", []):
        if not r.get("enabled", True):
            continue
        why = matches(r, folder, exts)
        if not why:
            continue
        tid = r["then"]["target"]
        if tid in disc.ids():
            return Hit(r, T.get(tid), why), notes
        alt = disc.stand_in(tid)
        if alt is not None:
            return Hit(r, alt, why, stands_in_for=tid), notes
        t = T.get(tid)
        msg = next((a.message for a in disc.locked + disc.planned if a.target.id == tid), "") or \
            "no está en tu licencia"
        notes.append(f"Tu regla «{r['name']}» coincide, pero {t.name if t else tid} no se puede abrir: {msg}")
    return None, notes


def add_rule(cfg_dir: str, rule: dict) -> dict:
    data = load(cfg_dir)
    r = clean_rule(rule)
    data["rules"].append(r)
    save(cfg_dir, data)
    return r


def suggest_from_folder(folder: str, target: str, profile: str = "") -> dict:
    """Regla propuesta a partir de una carpeta: su palabra más larga como condición (el usuario la revisa)."""
    from workspace_context.model import words
    ws = [w for w in words(os.path.basename(os.path.normpath(folder))) if len(w) >= 4 and not w.isdigit()]
    key = max(ws, key=len) if ws else ""
    return clean_rule({"name": key.capitalize() or "Nueva regla", "when": {"name_contains": [key] if key else []},
                       "then": {"target": target, "profile": profile},
                       "created": time.strftime("%Y-%m-%d")})

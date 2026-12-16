"""Contexto de un proyecto (WORKSPACE CONTEXT ENGINE, fase 4; sin Qt).

Una carpeta recuerda **dónde se ha trabajado** con ella en `<carpeta>/.phootflow/contexto.json` (la misma carpeta
oculta en la que Studio y Edits ya guardan lo suyo): el destino actual, los que se han usado (primera y última vez,
cuántas) y la última recomendación. Es solo un índice: nunca se copian ni mueven fotos; cada entorno sigue
guardando su trabajo donde siempre.

    {"schema": 1,
     "current": {"target": "events:disco", "at": "2026-12-15T18:00:00"},
     "used": [{"target": "events:disco", "first": "…", "last": "…", "n": 3}, …],
     "recommendation": {"target": "ws:nightlife", "confidence": 0.62, "source": "nombre", "reasons": […], "at": "…"}}

Ids de destino de `targets` (`env:events`, `events:disco`, `ws:nightlife`). Un JSON dañado se aparta
(`contexto.dañado.json`) y se empieza de cero; una carpeta de solo lectura no da error (no se recuerda).
"""
from __future__ import annotations

import json
import os
import time

SCHEMA = 1
NAME = "contexto.json"
MAX_USED = 30


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def path(folder: str) -> str:
    return os.path.join(folder, ".phootflow", NAME)


def _empty() -> dict:
    return {"schema": SCHEMA, "current": None, "used": [], "recommendation": None}


def load(folder: str) -> dict:
    p = path(folder)
    if not folder or not os.path.isfile(p):
        return _empty()
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("no es un objeto")
    except (OSError, ValueError):
        try:
            os.replace(p, os.path.join(os.path.dirname(p), "contexto.dañado.json"))
        except OSError:
            pass
        return _empty()
    out = _empty()
    out.update(data)   # claves desconocidas se conservan
    if not isinstance(out.get("used"), list):
        out["used"] = []
    if out.get("current") is not None and not isinstance(out["current"], dict):
        out["current"] = None
    return out


def save(folder: str, data: dict) -> bool:
    """Escribe de forma atómica. False si la carpeta no existe o no se puede escribir."""
    if not folder or not os.path.isdir(folder):
        return False
    d = os.path.join(folder, ".phootflow")
    try:
        new = not os.path.isdir(d)
        os.makedirs(d, exist_ok=True)
        if new:
            try:
                import session_file as SF
                SF.hide(d)
            except Exception:  # noqa: BLE001  (ocultarla es cosmético)
                pass
        tmp = path(folder) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path(folder))
        return True
    except OSError:
        return False


def current(folder: str) -> str:
    """Id del destino en el que se trabajó por última vez con la carpeta, o ''."""
    c = load(folder).get("current") or {}
    t = c.get("target")
    return t if isinstance(t, str) else ""


def used(folder: str) -> list[dict]:
    """Destinos usados con la carpeta, del más reciente al más antiguo."""
    return sorted((u for u in load(folder)["used"] if isinstance(u, dict) and u.get("target")),
                  key=lambda u: u.get("last", ""), reverse=True)


def note_use(folder: str, target: str, now: str = "", profile: str = "") -> bool:
    """Anota que se trabaja con `folder` en `target`. Volver a Events sin más (`env:events`) no borra el tipo
    de sesión que se eligió (`events:disco` sigue siendo el actual). `profile`: perfil de trabajo con el que se
    abrió (si ahora no se dice ninguno y el destino es el mismo, se conserva el que había)."""
    if not target or not folder or not os.path.isdir(folder):
        return False
    now = now or _now()
    data = load(folder)
    cur = (data.get("current") or {}).get("target", "")
    if target == "env:events" and isinstance(cur, str) and cur.startswith("events:"):
        target = cur
    old = data.get("current") or {}
    profile = profile or (old.get("profile", "") if cur == target else "")
    if cur == target and old.get("at", "")[:10] == now[:10] and old.get("profile", "") == profile:
        return True   # nada nuevo hoy: no se reescribe cada vez que se cambia de pestaña
    data["current"] = {"target": target, "at": now, **({"profile": profile} if profile else {})}
    for u in data["used"]:
        if isinstance(u, dict) and u.get("target") == target:
            u["last"] = now
            u["n"] = int(u.get("n", 0) or 0) + 1
            if profile:
                u["profile"] = profile
            break
    else:
        data["used"].append({"target": target, "first": now, "last": now, "n": 1,
                             **({"profile": profile} if profile else {})})
    data["used"] = sorted(data["used"], key=lambda u: u.get("last", ""), reverse=True)[:MAX_USED]
    return save(folder, data)


def note_recommendation(folder: str, rec, now: str = "") -> bool:
    """Guarda la recomendación que se hizo (para explicarla luego y para la memoria de la fase 7)."""
    if rec is None or rec.target is None:
        return False
    data = load(folder)
    data["recommendation"] = {"target": rec.target.id, "confidence": round(rec.confidence, 3),
                              "source": rec.source, "reasons": list(rec.reasons), "at": now or _now()}
    return save(folder, data)


def forget(folder: str) -> bool:
    """Olvida el contexto de la carpeta (no toca nada más de `.phootflow`)."""
    try:
        os.remove(path(folder))
        return True
    except OSError:
        return False

"""Los planos, a VIDEO (sin Qt). Cada plano se hace una vez como vídeo y se queda en `<cfg>/cinematics/planos/<rodaje>/`, con la huella de lo que se ve en su
nombre: si no ha cambiado no se vuelve a hacer, y deshacer en VIDEO vuelve de verdad al de antes. VIDEO se acuerda de qué plano es (`card`) y avisa si cambia.

    cards = card(cfg, doc, sid, "normal")…     Lo que falta por hacer: los que no tienen su archivo (`made`)."""
from __future__ import annotations

import hashlib
import json
import os

import cinematics.anim as A
import cinematics.model as M
from cinematics.store import STORE

FOLDER = "planos"


def folder(cfg: str, pid: str) -> str:
    return os.path.join(cfg, "cinematics", FOLDER, pid)


def sig(doc: dict, sid: str) -> str:
    """La huella de lo que se ve en un plano: ni nombres, ni los demás planos, ni a qué hora cae."""
    s, a, one = M.find(doc, sid), M.start(doc, sid), M.frame_dur(doc)
    ts = [a + one * i for i in range(round(s["dur"] / one))]
    moves = {}
    for tr in doc["tracks"]:
        vs = [A.value(tr, t) for t in ts]
        if any(v != vs[0] for v in vs):
            moves[tr["on"]] = vs
        elif vs[0] != {"light": {"level": 1.0}, "motor": {"amount": 0.0}, "bone": {"turn": [0.0] * 3, "at": [0.0] * 3}}.get(tr["what"], A.STILL):      # quieto, y no en su sitio de partida
            moves[tr["on"]] = vs[:1]
    j = M.to_json({"scene": doc["scene"], "shot": {k: v for k, v in s.items() if k not in ("id", "name")}, "size": [doc["w"], doc["h"]], "fps": doc["fps"]})
    for k in j["shot"]["keys"]:
        k.pop("id", None)
    if doc.get("rigs"):
        j["rigs"] = {k: r["joints"] for k, r in doc["rigs"].items()}
    text = json.dumps([j, moves], sort_keys=True, ensure_ascii=False, default=lambda v: round(float(v), 6))
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def card(cfg: str, doc: dict, sid: str, quality: str) -> dict:
    """Lo que VIDEO guarda de un plano, y dónde está o estará su vídeo."""
    g = sig(doc, sid)
    return {"path": os.path.join(folder(cfg, doc["id"]), f"{sid}-{g}-{quality}.mp4"), "orig": STORE.path_of(cfg, doc["id"]), "shot": sid, "sig": g, "quality": quality,
            "name": f"{doc['name']} · {M.label(doc, M.find(doc, sid))}"}


def made(c: dict) -> bool:
    return os.path.isfile(c["path"])


def task(c: dict, every: list[dict]) -> dict:
    """El trabajo de la cola que hace un plano. `every` = todos los que van a VIDEO, también los ya hechos: así se sabe al seguir otro día."""
    return {"kind": "shot", "shot": {"name": c["name"]}, "sid": c["shot"], "folder": os.path.dirname(c["path"]), "quality": c["quality"], "format": "mp4",
            "name": c["name"], "card": c, "every": every, "path": "", "done": False, "error": ""}


_seen: dict = {}


def state(m: dict) -> str:
    """Un plano puesto en VIDEO: ok · changed (en CINEMATICS ya es otro) · missing (el rodaje o el plano ya no están; el vídeo sigue valiendo)."""
    try:
        st = os.stat(m["orig"])
        key = st.st_size, st.st_mtime_ns
        got = _seen.get(m["orig"])
        if got is None or got[0] != key:
            with open(m["orig"], encoding="utf-8") as f:
                got = _seen[m["orig"]] = (key, M.normalize(json.load(f)), {})
        _key, doc, sigs = got
        if m["shot"] not in sigs:
            sigs[m["shot"]] = sig(doc, m["shot"])
        return "ok" if sigs[m["shot"]] == m["sig"] else "changed"
    except (OSError, ValueError, KeyError, TypeError, M.CinemaError):
        return "missing"

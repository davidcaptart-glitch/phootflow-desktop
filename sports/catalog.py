"""Disciplinas y categorías de SPORTS STUDIO (sin Qt): datos, no código por deporte.

Las incluidas están en `assets/sports/disciplinas.json`; las del usuario, una por archivo, en
`%APPDATA%\\PhootFlow\\sports\\disciplinas\\<id>.json` y mandan por id (borrar el archivo devuelve la incluida).

    {"id", "name", "team": bool (por equipos o individual), "ball": bool, "event": partido|prueba|carrera|combate,
     "positions": [...]}

Las claves que no se conocen se conservan (una disciplina de una versión más nueva se abre sin perder nada). La
clasificación (fase 3) añadirá aquí los textos para la IA de escenas y las clases de objetos útiles.
"""
from __future__ import annotations

import copy
import json
import os
import re

ASSET = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "sports",
                     "disciplinas.json")
EVENT_KINDS = {"partido": "Partido", "prueba": "Prueba", "carrera": "Carrera", "combate": "Combate"}
DEFAULT = "otro"

_builtin: dict | None = None


def _load() -> dict:
    global _builtin
    if _builtin is None:
        with open(ASSET, encoding="utf-8") as f:
            _builtin = json.load(f)
    return _builtin


def categories() -> dict:
    """{id: nombre} de las categorías por edad (prebenjamín… veteranos)."""
    return dict(_load()["categories"])


def user_dir(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, "sports", "disciplinas")


def clean(d: dict) -> dict | None:
    """Sanea una disciplina; None si no tiene un id válido."""
    if not isinstance(d, dict) or not isinstance(d.get("id"), str) or not re.fullmatch(r"[a-z0-9_-]{2,40}", d["id"]):
        return None
    out = copy.deepcopy(d)
    out["name"] = str(d.get("name") or d["id"]).strip()[:80]
    out["team"] = bool(d.get("team", True))
    out["ball"] = bool(d.get("ball", False))
    out["event"] = d.get("event") if d.get("event") in EVENT_KINDS else "partido"
    out["positions"] = [str(p).strip()[:60] for p in d.get("positions") or [] if str(p).strip()]
    return out


def disciplines(cfg_dir: str | None = None) -> dict:
    """{id: disciplina}: las incluidas y, encima, las del usuario (mandan por id). Las dañadas se saltan."""
    out = {}
    for d in _load()["disciplines"]:
        d = clean(dict(d, origin="incluida"))
        if d:
            out[d["id"]] = d
    folder = user_dir(cfg_dir) if cfg_dir else ""
    if folder and os.path.isdir(folder):
        for n in sorted(os.listdir(folder)):
            if not n.lower().endswith(".json"):
                continue
            try:
                with open(os.path.join(folder, n), encoding="utf-8") as f:
                    d = clean(dict(json.load(f), origin="propia"))
            except (OSError, ValueError, TypeError):
                continue
            if d:
                out[d["id"]] = d
    return out


def names(cfg_dir: str | None = None) -> dict:
    """{id: nombre} ordenado por nombre, con «Otro deporte» al final."""
    ds = disciplines(cfg_dir)
    order = sorted(ds.values(), key=lambda d: (d["id"] == DEFAULT, d["name"].lower()))
    return {d["id"]: d["name"] for d in order}


def save_user(cfg_dir: str, d: dict) -> str:
    d = clean(d)
    if d is None:
        raise ValueError("La disciplina necesita un id de 2 a 40 letras minúsculas, números, - o _.")
    d.pop("origin", None)
    os.makedirs(user_dir(cfg_dir), exist_ok=True)
    path = os.path.join(user_dir(cfg_dir), d["id"] + ".json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    return path

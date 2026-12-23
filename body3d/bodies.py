"""Los cuerpos de partida y los que se guardan con nombre, comunes a los módulos que usan `body3d` (sin Qt).

    spec = start("male", "strong")                       # uno de los cinco de partida
    b = save(cfg_dir, "Luis", spec)                      # {"id", "name", "spec"}: se queda en este equipo
    for b in listing(cfg_dir): ...

Un archivo por cuerpo en `<cfg>/cuerpos/<id>.json`. Es la ficha de `figure.clean`, no una foto ni las medidas de nadie. Solo cuerpos
adultos: uno que no lo sea no se guarda ni se lee.
"""
from __future__ import annotations

import json
import os
import time
import uuid

from body3d import figure as F

# clave: (nombre, lo que pone). «Fuerte» es ancho y con peso; «Musculado», seco: más pecho y brazo, menos cintura
PRESETS = {
    "slim": ("Delgado", {"weight": 0.2, "muscle": 0.4, "proportions": 0.5}),
    "medium": ("Medio", {"weight": 0.5, "muscle": 0.5, "proportions": 0.5}),
    "strong": ("Fuerte", {"weight": 0.66, "muscle": 0.62, "proportions": 0.4}),
    "heavy": ("Grueso", {"weight": 1.0, "muscle": 0.35, "proportions": 0.4}),
    "muscular": ("Musculado", {"weight": 0.62, "muscle": 1.0, "proportions": 1.0}),
}


def start(sex: str, preset: str = "medium", spec: dict | None = None) -> dict:
    """La ficha con ese cuerpo de partida; de `spec` se conserva lo que el cuerpo de partida no dice (altura, partes…)."""
    return F.clean({**(spec or {}), "sex": sex, **PRESETS[preset][1]})


def preset_of(spec: dict) -> str:
    """Cuál de los de partida es, o ""."""
    return next((k for k, (_n, v) in PRESETS.items() if all(abs(spec[x] - y) < 0.006 for x, y in v.items())), "")


def with_sex(spec: dict, sex: str) -> dict:
    """La misma ficha en mujer u hombre. La altura solo cambia si era la de partida."""
    h = spec["height_mm"]
    return F.clean({**spec, "sex": sex, "height_mm": F.HEIGHT[sex] if abs(h - F.HEIGHT[spec["sex"]]) < 0.5 else h})


# ------------------------------------------------------------------ guardados
def folder(cfg: str) -> str:
    return os.path.join(cfg, "cuerpos")


def _read(path: str) -> dict | None:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return {**d, "id": os.path.splitext(os.path.basename(path))[0], "name": str(d["name"])[:60], "spec": F.clean(d["spec"])}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def listing(cfg: str) -> list[dict]:
    """Por nombre. Los dañados no salen, pero su archivo no se toca."""
    d = folder(cfg)
    got = [_read(os.path.join(d, f)) for f in (os.listdir(d) if os.path.isdir(d) else ()) if f.endswith(".json")]
    return sorted((b for b in got if b), key=lambda b: b["name"].casefold())


def named(cfg: str, name: str) -> dict | None:
    return next((b for b in listing(cfg) if b["name"].casefold() == name.strip().casefold()), None)


def save(cfg: str, name: str, spec: dict) -> dict:
    """Con un nombre que ya existe, lo pone al día."""
    name = " ".join(str(name).split())[:60]
    if not name:
        raise F.BodyError("Ponle un nombre al cuerpo.")
    b = named(cfg, name) or {"id": "c" + uuid.uuid4().hex[:12]}
    b = {**b, "v": 1, "name": name, "spec": F.clean(spec), "saved": time.strftime("%Y-%m-%dT%H:%M:%S")}
    os.makedirs(folder(cfg), exist_ok=True)
    path = os.path.join(folder(cfg), b["id"] + ".json")
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(b, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)
    return b


def remove(cfg: str, bid: str) -> None:
    """Se aparta en `quitados/`; los proyectos que lo usan llevan su propia ficha y no cambian."""
    src = os.path.join(folder(cfg), bid + ".json")
    if os.path.isfile(src):
        d = os.path.join(folder(cfg), "quitados")
        os.makedirs(d, exist_ok=True)
        os.replace(src, os.path.join(d, bid + ".json"))

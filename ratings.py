"""Valoración única de las fotos en todo PhootFlow (sin Qt, sin dependencias pesadas).

Vive en el archivo de ajustes de STUDIO de cada foto (`<carpeta>/.phootflow/studio/<foto>.json`, el mismo que
lee y escribe `studio_engine.load/save`): estrellas `rating` 0–5, marca `flag` (1 = elegida, −1 = rechazada,
0 = sin marca), etiqueta de color `label` y `client` (elegida por el cliente). Lo leen la biblioteca de FLOW, el
XMP de EVENTS y PORTRAIT STUDIO; Events solo recomienda (`keep`/`fav` siguen siendo suyos).

Un archivo que solo trae estas claves es un ajuste de Studio válido (Studio completa lo demás con sus valores
por defecto) y no hace que Events exporte la foto con la edición de Studio (eso lo decide `_events_override`).
"""
from __future__ import annotations

import json
import os

MARK_KEYS = ("rating", "flag", "label", "client")
DEFAULT = {"rating": 0, "flag": 0, "label": "", "client": False}
# etiquetas de color: las cinco de Lightroom (xmp:Label usa el nombre en inglés)
LABELS = {"": "Sin color", "red": "Rojo", "yellow": "Amarillo", "green": "Verde", "blue": "Azul",
          "purple": "Morado"}
XMP_LABEL = {"red": "Red", "yellow": "Yellow", "green": "Green", "blue": "Blue", "purple": "Purple"}
LABEL_COLOR = {"red": "#E5484D", "yellow": "#F2C14E", "green": "#46A758", "blue": "#3E8BF5", "purple": "#8E4EC6"}


def settings_path(photo_path: str) -> str:
    """Archivo de ajustes de Studio de la foto (Studio trabaja sobre la carpeta de la foto)."""
    folder, name = os.path.split(os.path.abspath(photo_path))
    return os.path.join(folder, ".phootflow", "studio", name + ".json")


def clean(m: dict | None) -> dict:
    m = m if isinstance(m, dict) else {}
    out = dict(DEFAULT)
    try:
        out["rating"] = max(0, min(5, int(m.get("rating", 0) or 0)))
    except (TypeError, ValueError):
        pass
    try:
        f = int(m.get("flag", 0) or 0)
        out["flag"] = f if f in (-1, 0, 1) else 0
    except (TypeError, ValueError):
        pass
    out["label"] = m.get("label") if m.get("label") in LABELS else ""
    out["client"] = bool(m.get("client"))
    return out


def _read(photo_path: str) -> dict | None:
    try:
        with open(settings_path(photo_path), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def has_marks(photo_path: str) -> bool:
    """¿Tiene la foto un archivo de Studio? (aunque sea sin valorar)."""
    return os.path.isfile(settings_path(photo_path))


def read(photo_path: str) -> dict:
    """Valoración de la foto (los valores por defecto si no tiene archivo de Studio)."""
    return clean(_read(photo_path))


def write(photo_path: str, **marks) -> dict:
    """Cambia solo las claves de valoración dadas, conservando el resto de los ajustes de Studio.
    Devuelve lo que había antes, para deshacer con `restore` (incluye `_created` si el archivo no existía)."""
    d = _read(photo_path)
    before = {k: (d or {}).get(k, DEFAULT[k]) for k in MARK_KEYS}
    before["_created"] = d is None
    new = clean(dict(clean(d), **{k: v for k, v in marks.items() if k in MARK_KEYS}))
    d = dict(d or {})
    d.update({k: new[k] for k in marks if k in MARK_KEYS})
    _write(photo_path, d)
    return before


def restore(photo_path: str, before: dict) -> None:
    """Deshace un `write`: deja las claves como estaban; si el archivo lo creó la valoración y no tiene otros
    ajustes, lo quita."""
    d = _read(photo_path) or {}
    for k in MARK_KEYS:
        d[k] = before.get(k, DEFAULT[k])
    p = settings_path(photo_path)
    if before.get("_created") and set(d) <= set(MARK_KEYS):
        try:
            os.remove(p)
        except OSError:
            pass
        return
    _write(photo_path, d)


def _write(photo_path: str, d: dict) -> None:
    p = settings_path(photo_path)
    if not os.path.isdir(os.path.dirname(os.path.abspath(photo_path))):   # movida: no se crea otra vez vacía
        raise FileNotFoundError(2, "La carpeta de las fotos ya no está en su sitio", os.path.dirname(photo_path))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(p + ".tmp", p)


def xmp_rating(photo_path: str) -> int | None:
    """xmp:Rating que manda la valoración de Studio (rechazada = −1, estrellas 1–5) o None si no hay ninguna."""
    m = read(photo_path)
    if m["flag"] == -1:
        return -1
    return m["rating"] or None


def xmp_label(photo_path: str) -> str:
    return XMP_LABEL.get(read(photo_path)["label"], "")

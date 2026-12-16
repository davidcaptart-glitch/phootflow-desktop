"""Flujos de fotografía de PRODUCT STUDIO (sin Qt): catálogo, fondo blanco, detalle, macro, publicitaria, lifestyle,
premium y editorial.

Cada flujo es un punto de partida de **revelado en STUDIO** (sus ajustes, como datos en
`assets/product/flujos.json`) y dice qué fondo le va al recorte (`background`: «white» o «keep»). No es un motor
aparte: aplicar un flujo escribe solo sus claves en el archivo de ajustes de Studio de la foto
(`<carpeta>/.phootflow/studio/<foto>.json`, `studio_path`) y deja lo demás como estaba; `apply` devuelve lo
que había para poder deshacerlo con `restore`.
"""
from __future__ import annotations

import json
import os


ASSET = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "product", "flujos.json")
BACKGROUNDS = ("white", "keep")
_CACHE: dict = {}


def studio_path(photo: str) -> str:
    """Archivo de ajustes de Studio de la foto (el mismo que mira `product.model.edit_state`)."""
    folder, name = os.path.split(os.path.abspath(photo))
    return os.path.join(folder, ".phootflow", "studio", name + ".json")


def all_workflows() -> dict:
    """{id: {"name", "description", "studio": {clave: valor}, "background"}}."""
    if not _CACHE:
        with open(ASSET, encoding="utf-8") as f:
            data = json.load(f)
        for wid, w in data["workflows"].items():
            _CACHE[wid] = {"name": str(w.get("name") or wid), "description": str(w.get("description") or ""),
                           "studio": {k: v for k, v in (w.get("studio") or {}).items()
                                      if isinstance(v, (int, float)) and not isinstance(v, bool)},
                           "background": w.get("background") if w.get("background") in BACKGROUNDS else "keep"}
    return dict(_CACHE)


def get(wid: str) -> dict | None:
    return all_workflows().get(wid)


def _read(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path: str, d: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(path + ".tmp", path)


def changes(photo: str, wid: str) -> dict:
    """{clave: (ahora, con el flujo)} de los ajustes de Studio que cambiaría el flujo (ahora None = sin tocar)."""
    w = get(wid)
    if w is None:
        raise KeyError(wid)
    cur = _read(studio_path(photo))
    return {k: (cur.get(k), v) for k, v in w["studio"].items() if cur.get(k) != v}


def apply(photo: str, wid: str) -> dict:
    """Escribe los ajustes del flujo en el archivo de Studio de la foto (solo sus claves). Devuelve lo que había
    ({clave: valor anterior o None si no estaba}) para `restore`."""
    w = get(wid)
    if w is None:
        raise KeyError(wid)
    p = studio_path(photo)
    cur = _read(p)
    prev = {k: cur.get(k) for k in w["studio"]}
    cur.update(w["studio"])
    _write(p, cur)
    return prev


def restore(photo: str, prev: dict) -> None:
    """Deshace `apply`: las claves vuelven a su valor anterior (o se quitan si no estaban)."""
    p = studio_path(photo)
    cur = _read(p)
    for k, v in prev.items():
        if v is None:
            cur.pop(k, None)
        else:
            cur[k] = v
    _write(p, cur)

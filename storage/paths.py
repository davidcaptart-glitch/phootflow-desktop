"""Encontrar en este equipo una ruta que se escribió en otro (D-437; sin Qt). El punto común de lectura.

    ruta = find(ruta_guardada)            # la misma si existe; si no, la de este equipo si se sabe; si no, tal cual
    ruta = inside(ruta_guardada, carpeta, ".phootflow")   # lo que estaba dentro de una carpeta que se movió

Quien lee un documento llama a `find` con cada ruta absoluta que guarda (fotos de una biblioteca, carpeta de una
sesión enlazada, original de un objeto inteligente…). **No se reescribe el archivo al leer**: la ruta traducida vive en
memoria; si luego se guarda, se guarda la de este equipo, y en el otro se traduce al revés.

Cómo traduce: con los inventarios de los otros equipos que deja el modo Nube (`remember`, en
`almacenamiento/equipos.json`: sus sesiones, carpeta de trabajo y de datos, `cloud_mode.localize`), y si no, una ruta
de la carpeta de otro usuario («X:\\Users\\<otro>\\…») a la de este. Primero mira si existe: lo de siempre no cuesta nada.
"""
from __future__ import annotations

import json
import os
import re

from storage import home as H

FILE = os.path.join("almacenamiento", "equipos.json")
_USER = re.compile(r"^[A-Za-z]:[\\/]+Users[\\/]+[^\\/]+[\\/]+(.+)$", re.I)
_cache: dict = {}


def remember(cfg_dir: str, machines: list[dict]) -> None:
    """Guarda los inventarios de los otros equipos (los lee `find`)."""
    p = os.path.join(cfg_dir, FILE)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(machines, f, ensure_ascii=False)
    os.replace(p + ".tmp", p)
    _cache.pop(os.path.normcase(cfg_dir), None)


def _known(cfg_dir: str):
    """(inventarios de los otros equipos, configuración de almacenamiento), en caché mientras no cambien."""
    key = os.path.normcase(cfg_dir)
    files = [os.path.join(cfg_dir, FILE), os.path.join(cfg_dir, "almacenamiento.json")]
    sig = tuple(os.path.getmtime(f) if os.path.exists(f) else 0 for f in files)
    hit = _cache.get(key)
    if hit and hit[0] == sig:
        return hit[1], hit[2]
    try:
        with open(files[0], encoding="utf-8") as f:
            others = [x for x in json.load(f) if isinstance(x, dict)]
    except (OSError, ValueError):
        others = []
    try:
        from storage import config as SC
        cfg = SC.load(cfg_dir)
    except Exception:  # noqa: BLE001
        cfg = {}
    _cache[key] = (sig, others, cfg)
    return others, cfg


def find(path: str, cfg_dir: str | None = None) -> str:
    if not path or not isinstance(path, str) or os.path.exists(path):
        return path
    cfg_dir = cfg_dir or H.data()
    try:
        others, cfg = _known(cfg_dir)
        if others:
            from storage import cloud_mode as CM
            t = CM.localize(path, cfg, others, cfg_dir)
            if t != path and os.path.exists(t):
                return t
    except Exception:  # noqa: BLE001 - nunca impide abrir: como mucho, la ruta queda tal cual
        pass
    m = _USER.match(path)
    if m:
        t = os.path.join(os.path.expanduser("~"), m.group(1))
        if os.path.exists(t):
            return t
    return path


def inside(path: str, folder: str, marker: str) -> str:
    """Si `path` no existe y tenía «…/<marker>/resto» (p. ej. «.phootflow/edits/capas/x.png»), la misma dentro de
    `folder`; si no, `find`."""
    if not path or os.path.exists(path):
        return path
    parts = re.split(r"[\\/]+", path)
    low = [x.lower() for x in parts]
    if marker.lower() in low:
        i = len(low) - 1 - low[::-1].index(marker.lower())
        t = os.path.join(folder, *parts[i:])
        if os.path.exists(t):
            return t
    return find(path)


KEYS = ("path", "src", "orig", "href", "folder", "session", "file", "source", "photo")


def fix_doc(doc, cfg_dir: str | None = None, base: str | None = None, keys=KEYS, _depth: int = 0) -> int:
    """Traduce en memoria (sin escribir nada) las rutas absolutas de `doc` que no existen en este equipo, bajo las
    claves `keys`. Con `base` (la carpeta de una sesión), lo que estaba dentro de su `.phootflow` se busca ahí primero.
    Devuelve cuántas cambió. Nunca lanza."""
    n = 0
    if _depth > 40:
        return 0
    try:
        if isinstance(doc, dict):
            for k, v in list(doc.items()):
                if isinstance(v, str) and k in keys and len(v) > 3 and os.path.isabs(v) and not os.path.exists(v):
                    t = inside(v, base, ".phootflow") if base else find(v, cfg_dir)
                    if t != v:
                        doc[k] = t
                        n += 1
                elif isinstance(v, (dict, list)):
                    n += fix_doc(v, cfg_dir, base, keys, _depth + 1)
        elif isinstance(doc, list):
            for v in doc:
                if isinstance(v, (dict, list)):
                    n += fix_doc(v, cfg_dir, base, keys, _depth + 1)
    except Exception:  # noqa: BLE001
        pass
    return n

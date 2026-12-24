"""Objetos inteligentes y ajustes de capa reutilizables de Edits (D3, sin Qt).

Objeto inteligente: una capa de imagen que **recuerda su original**. Edits trabaja con su copia en
`.phootflow/edits/capas/` (la edición no depende del original), pero `lay["link"]` = {orig, sha, size, mtime}
guarda de dónde vino y su huella. `state` dice si el original sigue igual, cambió o falta (como el enlace de
VECTOR en Graphics); `update` trae la versión nueva como otra copia (nunca pisa la anterior: deshacer vuelve a ella)
sin mover la capa (sitio, tamaño, giro, máscara, efectos se conservan). `unlink` la deja como imagen normal.

Ajustes de capa reutilizables: un conjunto de capas guardado con nombre en `%APPDATA%\\PhootFlow\\edits_capas\\
<id>.json` que se aplica a la foto abierta o a otras de la carpeta. Solo valen las capas que tienen sentido en otra
foto (`propagate.EDITS_COPYABLE` sin imágenes); una máscara de capa se conserva solo si es de IA (sujeto, partes,
todo), que se recalcula en cada foto; una trazada a mano se quita y se dice (`dropped`).
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import trash
import re

import edits_engine as EE

PRESET_DIR = "edits_capas"
REUSABLE = tuple(k for k in __import__("propagate").EDITS_COPYABLE if k != "image")
SEMANTIC_MASKS = ("subject", "part", "all")


# ------------------------------------------------------------------ objetos inteligentes

def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def link_of(src: str) -> dict:
    st = os.stat(src)
    return {"orig": os.path.abspath(src), "sha": _sha(src), "size": st.st_size, "mtime": round(st.st_mtime, 3)}


def make_smart(lay: dict, src: str) -> dict:
    """Marca la capa de imagen como objeto inteligente enlazado a `src`."""
    lay["link"] = link_of(src)
    return lay


def is_smart(lay: dict) -> bool:
    return lay.get("kind") == "image" and isinstance(lay.get("link"), dict) and bool(lay["link"].get("orig"))


def state(lay: dict) -> str:
    """'ok', 'modified' o 'missing' ('' si no es objeto inteligente). Mira tamaño y fecha antes de la huella."""
    if not is_smart(lay):
        return ""
    ln = lay["link"]
    try:
        st = os.stat(ln["orig"])
    except OSError:
        return "missing"
    if st.st_size == ln.get("size") and round(st.st_mtime, 3) == ln.get("mtime"):
        return "ok"
    try:
        return "ok" if _sha(ln["orig"]) == ln.get("sha") else "modified"
    except OSError:
        return "missing"


def changed_layers(doc: dict | None) -> list[dict]:
    """Capas cuyo original ha cambiado (para avisar al abrir la foto)."""
    return [l for l in (doc or {}).get("layers", []) if state(l) == "modified"]


def update(folder: str, lay: dict) -> bool:
    """Trae la versión nueva del original (otra copia; sitio y efectos de la capa se conservan)."""
    if state(lay) != "modified":
        return False
    src = lay["link"]["orig"]
    lay["path"] = _bring(folder, lay, src)
    lay["link"] = link_of(src)
    return True


def _bring(folder: str, lay: dict, src: str) -> str:
    """La copia de trabajo del original: la imagen tal cual o, si es un dibujo de VECTOR o un SVG, pintado."""
    if isinstance(lay.get("vector"), dict):
        import edits_vector as EV
        return EV.render(folder, src, lay["vector"].get("kind"), lay["vector"].get("board", 0))
    return EE.import_image(folder, src)


def relink(folder: str, lay: dict, src: str) -> None:
    """El original se movió o se renombró: se enlaza a `src` y se trae."""
    lay["path"] = _bring(folder, lay, src)
    lay["link"] = link_of(src)


def unlink(lay: dict) -> None:
    lay.pop("link", None)
    lay.pop("vector", None)


# ------------------------------------------------------------------ ajustes de capa reutilizables

def _dir(cfg_dir: str) -> str:
    return os.path.join(cfg_dir, PRESET_DIR)


def reusable(lay: dict) -> bool:
    return lay.get("kind") in REUSABLE


def _clean(lay: dict) -> tuple[dict, bool]:
    """Copia de la capa para otra foto; True si se le quitó una máscara trazada a mano."""
    nl = copy.deepcopy(lay)
    for k in ("id", "parent", "_from", "clip"):
        nl.pop(k, None)
    m = nl.get("mask")
    dropped = False
    if m:
        shapes = m.get("shapes", [])
        if m.get("strokes") or any(s.get("type") not in SEMANTIC_MASKS for s in shapes) or not shapes:
            nl.pop("mask")
            dropped = True
    return nl, dropped


def make_preset(name: str, layers: list[dict]) -> tuple[dict, list[str]]:
    """El conjunto de capas reutilizables de `layers` y los nombres de las que pierden su máscara."""
    out, dropped = [], []
    for l in layers:
        if not reusable(l):
            continue
        nl, d = _clean(l)
        out.append(nl)
        if d:
            dropped.append(l.get("name") or EE.KINDS.get(l["kind"], l["kind"]))
    return {"id": "", "name": name.strip() or "Ajustes", "layers": out}, dropped


def save_preset(cfg_dir: str, preset: dict) -> dict:
    d = _dir(cfg_dir)
    os.makedirs(d, exist_ok=True)
    if not preset.get("id"):
        base = re.sub(r"[^a-z0-9]+", "-", preset["name"].lower()).strip("-") or "ajustes"
        pid, k = base, 2
        while os.path.exists(os.path.join(d, pid + ".json")):
            pid, k = f"{base}-{k}", k + 1
        preset["id"] = pid
    p = os.path.join(d, preset["id"] + ".json")
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(preset, f, ensure_ascii=False, indent=1)
    os.replace(p + ".tmp", p)
    return preset


def presets(cfg_dir: str) -> list[dict]:
    d, out = _dir(cfg_dir), []
    if not os.path.isdir(d):
        return out
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".json"):
            continue
        try:
            with open(os.path.join(d, fn), encoding="utf-8") as f:
                p = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(p, dict) and isinstance(p.get("layers"), list):
            p["id"] = fn[:-5]
            out.append(p)
    return sorted(out, key=lambda p: (p.get("name", "").lower(), p["id"]))


def delete_preset(cfg_dir: str, pid: str) -> None:
    try:
        trash.remove(os.path.join(_dir(cfg_dir), pid + ".json"))
    except OSError:
        pass


def apply_preset(doc: dict, preset: dict) -> list[dict]:
    """Añade al documento las capas del conjunto (ids nuevos, en su sitio natural). Devuelve las añadidas."""
    added = []
    for l in preset.get("layers", []):
        if l.get("kind") not in REUSABLE:
            continue
        kw = {k: copy.deepcopy(v) for k, v in l.items() if k not in ("kind", "id")}
        nl = EE.add_layer(doc, l["kind"])
        nl.update(kw)
        nl["_preset"] = preset.get("id", "")
        added.append(nl)
    return added


def apply_to_photos(folder: str, photos: list[str], preset: dict, base_of=None) -> int:
    """Aplica el conjunto a otras fotos de la carpeta (las capas de una aplicación anterior del mismo conjunto
    se sustituyen, no se duplican). `base_of(ruta)` = revelado de partida de una foto sin documento."""
    n = 0
    for path in photos:
        doc = EE.load(folder, path) or EE.new_doc(base=base_of(path) if base_of else None)
        doc["layers"] = [l for l in doc.get("layers", []) if not (preset.get("id") and
                                                                  l.get("_preset") == preset["id"])]
        if apply_preset(doc, preset):
            EE.save(folder, path, doc)
            n += 1
    return n


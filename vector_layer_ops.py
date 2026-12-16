"""VECTOR: operaciones de capas de ILLUSTRATION (fase 2) — fusión, recorte, bloquear transparencia y máscaras.

Sin Qt. Todo pasa por una transacción de `vector_history` (deshacer). El pintado está en `vector_compose`.

- `blend`: un modo de `BLEND_MODES` (cualquier nodo; en un grupo o capa lo aísla).
- `clip`: el nodo solo se ve dentro de lo pintado por el hermano anterior que no recorta.
- `lock_alpha`: en un `raster`, pintar no cambia la transparencia (solo el color de lo ya pintado).
- `mask`: un nodo dentro del nodo (en sus coordenadas locales), forma o `raster`. Con `invert`, oculta lo que
  cubre. La máscara de pintura nueva va invertida: vacía no oculta nada, pintar en ella tapa y borrar destapa.
"""
from __future__ import annotations

import copy

import vector_geom as VG
import vector_model as VM

BLEND_MODES = ("normal", "multiply", "screen", "overlay", "darken", "lighten", "color_dodge", "color_burn",
               "hard_light", "soft_light", "difference", "exclusion", "hue", "saturation", "color", "luminosity")


def _nodes(doc: dict, ids):
    out = []
    for i in ids:
        n = VM.find(doc, i)[0]
        if n is not None and n is not doc["root"] and n not in out:
            out.append(n)
    return out


def set_blend(tx, doc: dict, ids, mode: str) -> int:
    if mode not in BLEND_MODES:
        raise ValueError(f"modo de fusión desconocido: {mode!r}")
    k = 0
    for n in _nodes(doc, ids):
        if (n.get("blend") or "normal") != mode:
            tx.set(n, "blend", mode)
            k += 1
    return k


def set_clip(tx, doc: dict, ids, on: bool) -> int:
    k = 0
    for n in _nodes(doc, ids):
        if bool(n.get("clip")) != bool(on):
            tx.set(n, "clip", bool(on))
            k += 1
    return k


def set_lock_alpha(tx, doc: dict, ids, on: bool) -> int:
    k = 0
    for n in _nodes(doc, ids):
        if n.get("type") == "raster" and bool(n.get("lock_alpha")) != bool(on):
            tx.set(n, "lock_alpha", bool(on))
            k += 1
    return k


def local_box(doc: dict, n: dict):
    """Caja de lo que dibuja el nodo en sus coordenadas locales (con su matriz fuera)."""
    b = VG.node_bbox(dict(n, transform=list(VM.IDENTITY)))
    return b


def add_paint_mask(tx, doc: dict, nid: str, margin: float = 0.0) -> dict | None:
    """Máscara de pintura vacía (no oculta nada) del tamaño de lo que dibuja el nodo; o de la mesa si está vacío."""
    import vector_raster as VRA
    n = VM.find(doc, nid)[0]
    if n is None or n.get("mask"):
        return None
    b = local_box(doc, n)
    if not b or b[2] - b[0] < 1 or b[3] - b[1] < 1:
        if not doc["artboards"]:
            return None
        a = doc["artboards"][0]
        inv = VG.inv(VG.world_matrix(doc, nid))
        pts = [VG.apply(inv, x, y) for x, y in ((a["x"], a["y"]), (a["x"] + a["w"], a["y"] + a["h"]))]
        b = (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))
    m = VRA.make(b[0] - margin, b[1] - margin, round(b[2] - b[0] + 2 * margin), round(b[3] - b[1] + 2 * margin),
                 name="Máscara", role="color")
    m["invert"] = True
    tx.set(n, "mask", m)
    return m


def mask_from_shape(tx, doc: dict, nid: str, shape_id: str) -> dict | None:
    """La forma `shape_id` pasa a ser la máscara de `nid` (deja ver lo que cubre); sale del dibujo."""
    n = VM.find(doc, nid)[0]
    s, par, _ = VM.find(doc, shape_id)
    if n is None or s is None or s is n or n.get("mask") or s.get("type") in ("group",):
        return None
    W = VG.world_matrix(doc, shape_id)
    to_local = VG.mul(VG.inv(VG.world_matrix(doc, nid)), W)
    m = copy.deepcopy(s)
    m["transform"] = to_local
    m["invert"] = False
    tx.set(n, "mask", m)
    tx.remove(par["children"], s)
    return m


def remove_mask(tx, doc: dict, nid: str) -> bool:
    n = VM.find(doc, nid)[0]
    if n is None or not n.get("mask"):
        return False
    tx.set(n, "mask", None)
    return True


def invert_mask(tx, doc: dict, nid: str) -> bool:
    n = VM.find(doc, nid)[0]
    if n is None or not n.get("mask"):
        return False
    m = dict(n["mask"])
    m["invert"] = not m.get("invert")
    tx.set(n, "mask", m)
    return True


def set_mask_visible(tx, doc: dict, nid: str, on: bool) -> bool:
    """Desactivar la máscara sin quitarla (como Mayús+clic en Photoshop)."""
    n = VM.find(doc, nid)[0]
    if n is None or not n.get("mask") or bool(n["mask"].get("visible", True)) == bool(on):
        return False
    m = dict(n["mask"])
    m["visible"] = bool(on)
    tx.set(n, "mask", m)
    return True

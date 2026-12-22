"""Quitar con un clic (D2): se hace clic sobre lo que sobra, se propone la zona y se quita con LaMa en una capa nueva.

`propose(img, pt)` busca qué hay bajo el clic y devuelve la selección que lo cubre con margen:
  1. una persona (`person_probs` de Edits): la que está bajo el clic, sola;
  2. si no, el objeto: GrabCut dentro de un marco que sale de la zona del mismo color que el clic (`wand_mask`), y
     la parte conectada al clic; si GrabCut da algo sin sentido (nada, o media foto), la zona del mismo color.
La selección es un lazo (o varios) en coordenadas 0..1 de la foto: el usuario la ve, la puede retocar con las
herramientas de selección y, al quitar, `remove_op` hace el relleno con IA (`tool` «fill», `ai`) en una capa de
retoque **nueva** («Quitar …»), que se deshace con Ctrl+Z o se borra como cualquier capa. Nada toca la foto.
"""
from __future__ import annotations

import uuid

import cv2
import numpy as np

import edits_engine as EE

WORK = 640            # lado largo al que se busca la zona
GROW = 0.012          # margen alrededor de lo encontrado (fracción del lado largo): LaMa necesita ver el borde
MAX_AREA = 0.45       # más de esto de la foto no es «quitar un elemento»


def _component(mask: np.ndarray, x: int, y: int) -> np.ndarray | None:
    n, lab = cv2.connectedComponents(mask.astype(np.uint8), connectivity=8)
    k = lab[y, x]
    return (lab == k) if k > 0 else None


def _fill_holes(m: np.ndarray) -> np.ndarray:
    h, w = m.shape
    flood = m.astype(np.uint8).copy()
    pad = np.zeros((h + 2, w + 2), np.uint8)
    cv2.floodFill(flood, pad, (0, 0), 1)
    return m | (flood == 0)


def _object(small: np.ndarray, x: int, y: int) -> tuple[np.ndarray | None, str]:
    h, w = small.shape[:2]
    region = EE.wand_mask(small, {"pt": [x / max(1, w - 1), y / max(1, h - 1)], "tol": 28, "contiguous": True}) > 0.5
    if not region.any():
        region = np.zeros((h, w), bool)
        region[y, x] = True
    ys, xs = np.nonzero(region)
    bw, bh = xs.max() - xs.min() + 1, ys.max() - ys.min() + 1
    side = max(h, w)
    bw, bh = max(bw * 1.35, side * 0.06), max(bh * 1.35, side * 0.06)
    cx, cy = (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2
    rx0, ry0 = int(max(1, cx - bw / 2)), int(max(1, cy - bh / 2))
    rx1, ry1 = int(min(w - 2, cx + bw / 2)), int(min(h - 2, cy + bh / 2))
    area = region.mean()
    if rx1 - rx0 > 4 and ry1 - ry0 > 4 and (rx1 - rx0) * (ry1 - ry0) < 0.9 * w * h:
        gc = np.zeros((h, w), np.uint8)
        bgd, fgd = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
        img8 = np.clip(small * 255, 0, 255).astype(np.uint8)
        try:
            cv2.grabCut(img8, gc, (rx0, ry0, rx1 - rx0, ry1 - ry0), bgd, fgd, 4, cv2.GC_INIT_WITH_RECT)
            fg = (gc == cv2.GC_FGD) | (gc == cv2.GC_PR_FGD)
            comp = _component(fg, x, y) if fg[y, x] else None
            if comp is not None and 0.0005 < comp.mean() < MAX_AREA:
                return comp | (region if area < comp.mean() * 1.5 else False), "objeto"
        except cv2.error:
            pass
    if 0 < area < MAX_AREA:
        return region, "zona del mismo color"
    return None, ""


def propose(img: np.ndarray, pt, key: str = "") -> dict | None:
    """La selección propuesta para quitar lo que hay en `pt` (0..1): {"sel", "why", "area"} o None."""
    H, W = img.shape[:2]
    f = min(1.0, WORK / max(H, W))
    small = cv2.resize(img, (max(1, round(W * f)), max(1, round(H * f))), interpolation=cv2.INTER_AREA) \
        if f < 1 else img
    h, w = small.shape[:2]
    x = int(round(min(max(float(pt[0]), 0.0), 1.0) * (w - 1)))
    y = int(round(min(max(float(pt[1]), 0.0), 1.0) * (h - 1)))
    m, why = None, ""
    try:
        pr = EE.person_probs(img, key)
    except Exception:  # noqa: BLE001  (sin el modelo de personas: se busca el objeto)
        pr = None
    if pr is not None:
        person = cv2.resize((1 - pr[..., 0]).astype(np.float32), (w, h), interpolation=cv2.INTER_AREA) > 0.5
        if person[y, x]:
            m, why = _component(person, x, y), "persona"
    if m is None:
        m, why = _object(small, x, y)
    if m is None or not m.any():
        return None
    m = _fill_holes(m)
    grow = max(2, int(round(GROW * max(h, w))))
    m = cv2.dilate(m.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * grow + 1, 2 * grow + 1)))
    area = float(m.mean())
    if area > MAX_AREA:
        return None
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    shapes = []
    for c in cs:
        if cv2.contourArea(c) < 4:
            continue
        c = cv2.approxPolyDP(c, max(0.8, 0.002 * max(w, h)), True).reshape(-1, 2)
        if len(c) < 3:
            continue
        shapes.append({"type": "lasso", "op": "add",
                       "pts": [[round(float(px) / max(1, w - 1), 5), round(float(py) / max(1, h - 1), 5)]
                               for px, py in c]})
    if not shapes:
        return None
    return {"sel": {"shapes": shapes, "feather": 0.0}, "why": why, "area": area}


def remove_op(shape, sel: dict, img: np.ndarray | None = None) -> dict:
    """La operación de relleno con IA para la selección (la misma que «Rellenar según contenido»)."""
    a = EE.selection_mask(shape, sel, img)
    r = float(np.sqrt(max((a > 0.5).sum(), 1)) / max(a.shape) * 0.15)
    return {"id": uuid.uuid4().hex[:6], "tool": "fill", "r": round(max(r, 0.004), 5), "pts": [],
            "sel": sel, "src": None, "ai": True}


def remove_layer(doc: dict, op: dict, why: str = "") -> dict:
    """Capa de retoque nueva solo con este borrado (se deshace o se borra entera)."""
    lay = EE.add_layer(doc, "retouch")
    lay["name"] = "Quitar" + (f" ({why})" if why else "")
    lay["ops"] = [op]
    return lay

"""Edits pinta con el motor de pinceles común (`draw/`): biblioteca, dinámicas, puntas de imagen, grano, pintura
húmeda y pinceles importados.

Un trazo de una capa `paint` con `"draw"` (el pincel entero, copiado al pintar: el documento no depende de que el
pincel siga en la biblioteca) se pinta con `draw.paint.make_stroke` sobre lo que ya hay en la capa, así que difuminar
y mezclar toman el color de los trazos de debajo. Los trazos de antes (sin `draw`, con `b` = round/watercolor/…) se
siguen pintando con el código de siempre en `edits_engine` y se ven igual.

Como todo en Edits, el trazo se guarda en coordenadas 0..1 y su tamaño `r` en fracción del lado largo: se pinta igual
en la vista reducida y al exportar (el grano del papel y la punta van en píxeles de la salida).

Los modos del pincel en la ventana (`modes`): los seis de siempre pasan a sus equivalentes de la biblioteca
(`LEGACY`) y detrás todos los pinceles de la biblioteca (`lib:<id>`), también los importados.
"""
from __future__ import annotations

import hashlib
import json

import numpy as np

# los modos que tenía Edits → el pincel de la biblioteca que los sustituye (Redondo = punta redonda con la dureza
# de la barra de opciones)
LEGACY = {"round": None, "watercolor": "pf.watercolor", "oil": "pf.oil", "charcoal": "pf.charcoal",
          "spray": "pf.airbrush", "marker": "pf.marker"}
LEGACY_NAMES = {"round": "Redondo", "watercolor": "Acuarela", "oil": "Óleo", "charcoal": "Carboncillo",
                "spray": "Aerógrafo", "marker": "Rotulador"}
PREFIX = "lib:"


def library(cfg_dir: str):
    from draw.library import Library
    return Library(cfg_dir)


def modes(lib) -> list[tuple[str, str]]:
    """Modos del pincel para la barra de opciones: los de siempre y luego la biblioteca por categorías."""
    out = list(LEGACY_NAMES.items())
    used = {v for v in LEGACY.values() if v}
    for b in sorted(lib.all(), key=lambda b: (b.get("category") or "", b.get("name") or "")):
        if b["id"] in used or b.get("blend") == "erase":
            continue
        out.append((PREFIX + b["id"], f"{b.get('name') or b['id']} · {b.get('category') or 'Otros'}"))
    return out


def brush_for(lib, mode: str, hardness: float = 0.0) -> dict:
    """El pincel (dict completo, para guardarlo en el trazo) de un modo de la barra."""
    bid = mode[len(PREFIX):] if mode.startswith(PREFIX) else LEGACY.get(mode)
    b = lib.get(bid) if bid else None
    if b is None:   # Redondo (o un pincel que ya no está): punta redonda con la dureza de la barra
        b = {"id": "edits.round", "name": "Redondo", "tip": {"kind": "round", "hardness": float(hardness)},
             "spacing": 0.08, "dynamics": [{"in": "pressure", "out": "size", "min": 0.05, "max": 1}]}
    b = json.loads(json.dumps(b))
    for k in ("favorite", "recent"):
        b.pop(k, None)
    return b


def stroke(st: dict, mode: str, lib, hardness: float) -> dict:
    """Pone en el trazo `st` el pincel del modo (Edits guarda el pincel con el trazo)."""
    st["draw"] = brush_for(lib, mode, hardness)
    st.pop("b", None)
    return st


def _seed(st: dict) -> int:
    raw = json.dumps([st.get("pts", [])[:4], st.get("r"), st.get("c")], sort_keys=True).encode()
    return int(hashlib.sha1(raw).hexdigest()[:8], 16) or 1


def paint(pre: np.ndarray, st: dict) -> None:
    """Pinta el trazo `st` (con `draw`) sobre `pre` (H×W×4 float, premultiplicado, 0..1), en su sitio."""
    from draw.input import Sample
    from draw.paint import make_stroke
    from draw.raster import TILE, TileSurface
    H, W = pre.shape[:2]
    side = max(H, W)
    r = max(0.5, float(st.get("r", 0.01)) * side)
    pts = [(float(q[0]) * (W - 1), float(q[1]) * (H - 1), float(q[2]) if len(q) > 2 else 1.0)
           for q in st.get("pts") or []]
    if not pts:
        return
    b = dict(st["draw"])
    b["size"] = 2 * r
    b["opacity"] = float(b.get("opacity", 1.0)) * min(1.0, max(0.0, float(st.get("o", 1.0))))
    water = b.get("water") if isinstance(b.get("water"), dict) else {}
    pad = int(r * (2.5 + 2 * float(b.get("scatter", 0) or 0) + 3 * float(water.get("bleed", 0) or 0))) + 8
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    x0, y0 = max(0, int(min(xs)) - pad), max(0, int(min(ys)) - pad)
    x1, y1 = min(W, int(max(xs)) + pad + 1), min(H, int(max(ys)) + pad + 1)
    if x1 <= x0 or y1 <= y0:
        return
    region = pre[y0:y1, x0:x1]
    h, w = region.shape[:2]
    surf = TileSurface()
    src = np.clip(np.rint(region * 255.0), 0, 255).astype(np.uint8)
    for ty in range((h + TILE - 1) // TILE):
        for tx in range((w + TILE - 1) // TILE):
            part = src[ty * TILE:(ty + 1) * TILE, tx * TILE:(tx + 1) * TILE]
            if part[..., 3].any():
                t = surf.tile((tx, ty), create=True)
                t[:part.shape[0], :part.shape[1]] = part
    s = make_stroke(surf, b, st.get("c", "#000000"), erase=bool(st.get("erase")), seed=_seed(st))
    s.add([Sample(x - x0, y - y0, p, t=i / 120.0) for i, (x, y, p) in enumerate(pts)])
    s.end()
    region[:] = surf.read(0, 0, w, h).astype(np.float32) / 255.0

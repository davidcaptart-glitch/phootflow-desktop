"""Capa de texto de Edits con formato y en trazado (D4; QtGui, sin ventanas).

Las capas `text` de antes (una fuente, un tamaño, un color) se siguen pintando con Pillow en `edits_engine.text_rgba`
y se ven igual. Este módulo pinta las que tienen:

- `runs`: tramos con formato (negrita, cursiva, subrayado, tachado, color, tamaño relativo) con el **mismo formato
  y el mismo maquetado que Graphics** (`graphics_engine.text_runs`/`_text_layout`; se editan con su
  `graphics_richtext_ui.RichTextBox`). Si los tramos no suman el texto se ignoran (como en Graphics).
- `on_path` = {"bend": -100..100, "flip": bool}: el texto sigue un arco (positivo = curvado hacia arriba, como una
  sonrisa al revés; ±100 = un círculo entero) con el motor de VECTOR (`vector_textpath`: letra a letra, girada con la
  curva). En trazado no hay formato por tramos (tampoco en VECTOR): manda el de la capa.

Tamaño en % del alto de la foto, sitio con `x`, `y`, `anchor` y sombra como siempre (`_place` de Edits).
"""
from __future__ import annotations

import math

import numpy as np

import graphics_engine as G

SHADOW = 150 / 255.0


def wants(lay: dict) -> bool:
    """¿La pinta este módulo? (con tramos válidos o en trazado)."""
    if lay.get("on_path") and float(lay["on_path"].get("bend", 0)) != 0:
        return True
    return any(len(r) > 1 for r in G.text_runs(_el(lay, 10)))


def _el(lay: dict, px: float) -> dict:
    return {"type": "text", "text": str(lay.get("text", "")), "runs": lay.get("runs"), "font": lay.get("font", "Arial"),
            "size": px, "color": lay.get("color", "#ffffff"), "bold": bool(lay.get("bold")),
            "italic": bool(lay.get("italic")), "align": lay.get("align", "left"), "line": 1.2}


def _rich_path(lay: dict, px: float):
    """Dibuja el texto con tramos en una QImage ajustada; devuelve (QImage ARGB premultiplicada, ancho, alto)."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QImage, QPainter, QPen
    el = _el(lay, px)
    el["w"] = 1e6                     # sin cortar líneas: cada salto de línea es suyo
    lays, h = G._text_layout(el)
    w = max((ln.naturalTextWidth() for L in lays for i in range(L.lineCount()) for ln in [L.lineAt(i)]),
            default=0.0)
    if w <= 0 or h <= 0:
        return None
    el["w"] = w
    lays, h = G._text_layout(el)      # otra vez al ancho justo: la alineación ya cuenta
    pad = int(px * 0.3) + 2
    img = QImage(int(math.ceil(w)) + 2 * pad, int(math.ceil(h)) + 2 * pad, QImage.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    p.setPen(QPen(G.qcolor(el["color"])))
    for L in lays:
        L.draw(p, QPointF(pad, pad))
    p.end()
    return img, pad


def arc_sub(total: float, bend: float) -> dict:
    """Arco de largo `total` (algo más) centrado arriba en (0, 0); `bend` > 0 = curvado hacia arriba."""
    frac = min(1.0, abs(bend) / 100.0)
    theta = max(1e-3, frac * 2 * math.pi)
    full = frac >= 0.999
    r = total * 1.02 / theta if not full else total / (2 * math.pi)
    up = bend > 0
    # centro debajo (arco hacia arriba) o encima (hacia abajo); el texto se centra en el punto (0, 0)
    cy = r if up else -r
    a0 = -math.pi / 2 if up else math.pi / 2
    span = 2 * math.pi if full else theta
    n = max(2, int(math.ceil(span / (math.pi / 4))))
    step = span / n
    k = 4 / 3 * math.tan(step / 4) * r
    sign = 1 if up else -1        # recorrido de izquierda a derecha en los dos casos
    nodes = []
    start = a0 - sign * span / 2 if not full else a0 + math.pi
    for i in range(n + (0 if full else 1)):
        a = start + sign * step * i
        x, y = r * math.cos(a), cy + r * math.sin(a)
        tx, ty = -math.sin(a) * sign, math.cos(a) * sign
        nodes.append({"p": [x, y], "i": [x - tx * k, y - ty * k], "o": [x + tx * k, y + ty * k]})
    return {"nodes": nodes, "closed": full}


def _path_qpath(lay: dict, px: float):
    from PySide6.QtGui import QFontMetricsF
    import vector_render as VR
    import vector_textpath as VTP
    op = lay["on_path"]
    n = {"type": "text", "text": " ".join(str(lay.get("text", "")).split("\n")), "family": lay.get("font", "Arial"),
         "size": px, "weight": 700 if lay.get("bold") else 400, "italic": bool(lay.get("italic")),
         "align": "center", "line_height": 1.2, "tracking": 0.0}
    total = QFontMetricsF(VR.text_font(n)).horizontalAdvance(n["text"]) * px / VR._BASE_PX
    bend = float(op.get("bend", 0))
    n["on_path"] = {"subs": [arc_sub(total, bend)], "start": 0.75 if abs(bend) >= 99.9 and bend > 0 else
                    (0.25 if abs(bend) >= 99.9 else 0.5), "flip": bool(op.get("flip")), "shift": 0.0}
    return VTP.qpath(n)


def text_patch(shape, lay: dict):
    """Como `edits_engine.text_patch`: RGBA float del trozo, su x, y, y la caja (x0, y0, x1, y1) en píxeles."""
    import cv2
    from PySide6.QtGui import QImage, QPainter, QTransform
    import edits_engine as EE
    if not str(lay.get("text", "")).strip():
        return None
    H, W = shape[:2]
    px = max(6, int(round(float(lay.get("size", 3.0)) / 100.0 * H)))
    if lay.get("on_path") and float(lay["on_path"].get("bend", 0)) != 0:
        path = _path_qpath(lay, px)
        br = path.boundingRect()
        if br.isEmpty():
            return None
        pad = int(px * 0.3) + 2
        img = QImage(int(math.ceil(br.width())) + 2 * pad, int(math.ceil(br.height())) + 2 * pad,
                     QImage.Format_ARGB32_Premultiplied)
        img.fill(0)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.setTransform(QTransform.fromTranslate(pad - br.x(), pad - br.y()))
        p.fillPath(path, G.qcolor(lay.get("color", "#ffffff")))
        p.end()
    else:
        got = _rich_path(lay, px)
        if got is None:
            return None
        img, pad = got
    img = img.convertToFormat(QImage.Format_RGBA8888)
    a = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine() // 4, 4)[:, :img.width()]
    tile = a.astype(np.float32) / 255.0                   # RGBA8888 de Qt: no premultiplicado
    th, tw = tile.shape[:2]
    bw, bh = tw - 2 * pad, th - 2 * pad
    x, y = EE._place(W, H, bw, bh, lay)
    box, ox, oy = (x, y, x + bw, y + bh), x - pad, y - pad
    dx, dy = (int(round(px * 0.04)), int(round(px * 0.05))) if lay.get("shadow", True) else (0, 0)
    X, Y = max(0, ox), max(0, oy)                          # solo el trozo del texto y su sombra, no la foto entera
    X1, Y1 = min(W, ox + tw + dx), min(H, oy + th + dy)
    if X1 <= X or Y1 <= Y:
        return np.zeros((1, 1, 4), np.float32), 0, 0, box
    W, H, ox, oy = X1 - X, Y1 - Y, ox - X, oy - Y
    out = np.zeros((H, W, 4), np.float32)

    def put(src, dx=0, dy=0):
        x0, y0 = ox + dx, oy + dy
        sx0, sy0 = max(0, -x0), max(0, -y0)
        dx0, dy0 = max(0, x0), max(0, y0)
        w = min(tw - sx0, W - dx0)
        h = min(th - sy0, H - dy0)
        if w <= 0 or h <= 0:
            return None
        return (slice(dy0, dy0 + h), slice(dx0, dx0 + w)), src[sy0:sy0 + h, sx0:sx0 + w]

    if lay.get("shadow", True):
        sh = cv2.GaussianBlur(tile[..., 3], (0, 0), max(1.0, px * 0.08)) * SHADOW
        got = put(sh, dx, dy)
        if got:
            (sy, sx), s = got
            out[sy, sx, 3] = s
    got = put(tile)
    if got:
        (sy, sx), t = got
        a_t = t[..., 3:4]
        out[sy, sx, :3] = t[..., :3] * a_t + out[sy, sx, :3] * out[sy, sx, 3:4] * (1 - a_t)
        out[sy, sx, 3:4] = a_t + out[sy, sx, 3:4] * (1 - a_t)
        nz = out[sy, sx, 3:4] > 1e-6
        out[sy, sx, :3] = np.where(nz, out[sy, sx, :3] / np.maximum(out[sy, sx, 3:4], 1e-6), 0)
    return out, X, Y, box

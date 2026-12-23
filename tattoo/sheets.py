"""La hoja del stencil con el mismo dibujo en varios tamaños, a tamaño real (D-307). Sin ventanas; pinta con QPainter.

    plan = arrange([(80, 112), (60, 84), (45, 63)], "a4_h")      # qué va en cada hoja y dónde, en mm
    paint(p, plan["pages"][0], dibujos, …)                       # la misma función para la vista, el PNG y la impresora
    save(ruta, …)                                                # un PNG por hoja, con sus puntos por pulgada

Cada dibujo lleva debajo su letra, su nombre y su medida. «En espejo» da la vuelta al dibujo, nunca a la etiqueta, y la hoja lo dice
siempre con palabras. La regla de abajo sirve para saber si la impresora ha cambiado el tamaño.
"""
from __future__ import annotations

import os

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen

PAPERS = {"a4_h": ("A4 apaisado", 297, 210), "a4_v": ("A4 vertical", 210, 297), "a3_h": ("A3 apaisado", 420, 297), "a3_v": ("A3 vertical", 297, 420),
          "letter_h": ("Carta apaisada", 279.4, 215.9), "letter_v": ("Carta vertical", 215.9, 279.4)}
MARGIN, GAP, LABEL, FOOT = 10.0, 8.0, 11.0, 14.0         # mm: borde del papel, entre dibujos, etiqueta y pie con la regla
RULER = 50
DPI = 300
MAX_SIZES = 12


def letter(i: int) -> str:
    return chr(65 + i)


def start_widths(w: float) -> list[float]:
    """Los anchos con los que se abre: el del 3D, uno mayor y dos menores."""
    out = {round(float(w), 1)}
    for k in (4 / 3, 0.75, 0.5):
        v = round(w * k / 5) * 5
        if v >= 10:
            out.add(float(v))
    return sorted(out, reverse=True)


def arrange(sizes: list, paper: str = "a4_h") -> dict:
    """{"pages": [[{"i", "x", "y", "w", "h"}]], "big": [los que no caben en ese papel]}, por filas y de mayor a menor."""
    _n, pw, ph = PAPERS[paper]
    wide, tall = pw - 2 * MARGIN, ph - 2 * MARGIN - FOOT
    pages, big = [], []
    for i, (w, h) in enumerate(sizes):
        box = (max(w, 30.0), h + LABEL)                                                      # la etiqueta también ocupa
        if box[0] > wide or box[1] > tall:
            big.append(i)
            continue
        spot = None
        for pg in pages:
            for row in pg["rows"]:
                if row["x"] + box[0] <= wide + 1e-6 and box[1] <= row["h"] + 1e-6:
                    spot = (pg, row)
                    break
            if spot:
                break
            y = pg["rows"][-1]["y"] + pg["rows"][-1]["h"] + GAP
            if y + box[1] <= tall + 1e-6:
                pg["rows"].append({"x": 0.0, "y": y, "h": box[1]})
                spot = (pg, pg["rows"][-1])
                break
        if spot is None:
            pages.append({"rows": [{"x": 0.0, "y": 0.0, "h": box[1]}], "items": []})
            spot = (pages[-1], pages[-1]["rows"][0])
        pg, row = spot
        pg["items"].append({"i": i, "x": MARGIN + row["x"], "y": MARGIN + row["y"], "w": float(w), "h": float(h)})
        row["x"] += box[0] + GAP
    return {"pages": [pg["items"] for pg in pages], "big": big}


def thinnest(picture: np.ndarray, w_mm: float) -> float:
    """El grosor de las líneas más finas del dibujo a ese ancho, en mm. 0 si no hay tinta."""
    ink = (picture[..., 3] > 110).astype(np.uint8)
    if not ink.any():
        return 0.0
    ink = cv2.copyMakeBorder(ink, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
    d = cv2.distanceTransform(ink, cv2.DIST_L2, 5)
    top = (d >= cv2.dilate(d, np.ones((3, 3), np.uint8)) - 1e-6) & (ink > 0)
    return float(max(2 * np.percentile(d[top], 15) - 0.5, 1.0)) * w_mm / picture.shape[1]


def image(a: np.ndarray) -> QImage:
    """RGBA de numpy como QImage propia."""
    a = np.ascontiguousarray(a)
    return QImage(a.data, a.shape[1], a.shape[0], a.shape[1] * 4, QImage.Format_RGBA8888).copy()


def _text(p: QPainter, x: float, y: float, w: float, mm: float, text: str, bold=False, align=Qt.AlignLeft) -> None:
    f = QFont("Segoe UI")
    f.setPixelSize(40)
    f.setBold(bold)
    p.save()
    p.translate(x, y)
    k = mm / 40
    p.scale(k, k)
    p.setFont(f)
    r = QRectF(0, 0, w / k, 56)
    p.drawText(r, align | Qt.AlignVCenter, p.fontMetrics().elidedText(text, Qt.ElideRight, int(r.width())))
    p.restore()


def paint(p: QPainter, items: list, sizes: list, pictures: list, name: str, mirror: bool, paper: str, page: tuple = (1, 1)) -> None:
    """Una hoja, con el pintor en mm. `pictures`: un QImage por tamaño (o el mismo para todos)."""
    _n, pw, ph = PAPERS[paper]
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
    p.fillRect(QRectF(0, 0, pw, ph), QColor(255, 255, 255))
    for it in items:
        r = QRectF(it["x"], it["y"], it["w"], it["h"])
        p.save()
        if mirror:
            p.translate(2 * r.x() + r.width(), 0)
            p.scale(-1, 1)
        p.drawImage(r, pictures[it["i"]])
        p.restore()
        p.setPen(QColor(0, 0, 0))
        w = max(it["w"], 30.0)
        _text(p, it["x"], r.bottom() + 1.0, 6, 4.4, letter(it["i"]), True)
        _text(p, it["x"] + 5.5, r.bottom() + 1.4, w - 5.5, 2.9, "· " + name)
        _text(p, it["x"], r.bottom() + 5.6, w, 2.9, f"{it['w']:.0f} × {it['h']:.0f} mm")
    pen = QPen(QColor(0, 0, 0), 0.2)
    p.setPen(pen)
    x0, y = pw - MARGIN - RULER, ph - MARGIN - 4
    p.drawLine(QPointF(x0, y), QPointF(x0 + RULER, y))
    for v in range(0, RULER + 1, 10):
        p.drawLine(QPointF(x0 + v, y - 2), QPointF(x0 + v, y))
    _text(p, x0, y + 0.3, RULER, 2.9, f"{RULER} mm", align=Qt.AlignRight)
    side = "EN ESPEJO" if mirror else "DEL DERECHO"
    _text(p, MARGIN, y - 3.2, x0 - MARGIN - 6, 3.2, side + (f"  ·  hoja {page[0]} de {page[1]}" if page[1] > 1 else ""), True)
    _text(p, MARGIN, y + 0.6, x0 - MARGIN - 6, 2.7, f"Imprime al 100 %. Si la regla no mide {RULER} mm, esta hoja no vale.")


def render(items, sizes, pictures, name, mirror, paper, page=(1, 1), dpi: int = DPI) -> QImage:
    k = dpi / 25.4
    im = QImage(round(PAPERS[paper][1] * k), round(PAPERS[paper][2] * k), QImage.Format_RGB32)
    im.setDotsPerMeterX(round(dpi / 0.0254))
    im.setDotsPerMeterY(round(dpi / 0.0254))
    p = QPainter(im)
    p.scale(im.width() / PAPERS[paper][1], im.height() / PAPERS[paper][2])
    paint(p, items, sizes, pictures, name, mirror, paper, page)
    p.end()
    return im


def save(path: str, plan: dict, sizes, pictures, name, mirror, paper, dpi: int = DPI) -> list[str]:
    """Un PNG por hoja («…-2.png» desde la segunda). Devuelve los archivos."""
    base, out = os.path.splitext(path)[0], []
    for n, items in enumerate(plan["pages"]):
        f = base + (f"-{n + 1}" if n else "") + ".png"
        if not render(items, sizes, pictures, name, mirror, paper, (n + 1, len(plan["pages"])), dpi).save(f, "PNG"):
            raise OSError(f"No se pudo guardar «{os.path.basename(f)}».")
        out.append(f)
    return out

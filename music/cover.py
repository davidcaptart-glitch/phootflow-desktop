"""La portada de una canción, sin abrirla (QtGui, sin ventana; vale en un hilo): sus pistas con sus trozos y sus notas. Solo lee."""
from __future__ import annotations

import music.model as M
import music.starts as MS


def of_doc(doc: dict, side: int):
    """QImage 4:3, o None si está vacía."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QImage, QPainter

    import theme as T
    end = M.length(doc)
    if not doc["tracks"] or not end:
        return None
    w, h = side, side * 3 // 4
    im = QImage(w, h, QImage.Format.Format_RGB32)
    im.fill(QColor(T.SURFACE_2))
    p = QPainter(im)
    p.setPen(Qt.NoPen)
    ts = doc["tracks"][:8]
    row, k = min(h / 5, (h - 16) / len(ts)), (w - 16) / end
    top = (h - row * len(ts)) / 2
    for i, t in enumerate(ts):
        c = QColor(MS.color(t))
        for part in t["parts"]:
            r = QRectF(8 + part["start"] * k, top + i * row + 2, max(2.0, (M.part_end(doc, part) - part["start"]) * k - 2), row - 4)
            c.setAlphaF(.4)
            p.fillRect(r, c)
            c.setAlphaF(1)
            ns = part.get("notes") or ()
            if not ns:
                p.fillRect(QRectF(r.x(), r.center().y() - 1, r.width(), 2), c)
                continue
            lo, hi, turn = min(n["pitch"] for n in ns), max(n["pitch"] for n in ns), M.turn(part)
            for a in range(0, part["len"], turn):
                for n in ns:
                    if a + n["at"] < part["len"]:
                        y = r.bottom() - 4 - (r.height() - 6) * (n["pitch"] - lo) / max(1, hi - lo)
                        p.fillRect(QRectF(r.x() + (a + n["at"]) * k, y, max(1.0, n["len"] * k), 2), c)
    p.end()
    return im


def image(path: str, side: int):
    from music.store import STORE
    try:
        return of_doc(STORE.read(path), side)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def png(path: str, side: int) -> bytes | None:
    from history.thumbs import png as to_png
    im = image(path, side)
    return None if im is None else to_png(im)

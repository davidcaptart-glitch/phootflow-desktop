"""La portada de una animación, sin abrirla (QtGui, sin ventana; vale en un hilo): su imagen a dos tercios, sobre oscuro si es transparente. Solo lee."""
from __future__ import annotations

from fractions import Fraction as F


def of_doc(doc: dict, side: int, painter=None):
    """QImage, o None si está vacía."""
    from PySide6.QtGui import QColor, QImage, QPainter

    import motion.model as M
    import motion.paint as P
    import theme as T
    n = M.frames(doc)
    if not n:
        return None
    k = min(1.0, side / max(doc["w"], doc["h"]))
    im = (painter or P.Painter()).frame(doc, F(n * 2 // 3) / M.fps_of(doc), max(2, int(doc["w"] * k)), max(2, int(doc["h"] * k)))
    out = QImage(im.size(), QImage.Format.Format_RGB32)
    out.fill(QColor(T.SURFACE_3))
    p = QPainter(out)
    p.drawImage(0, 0, im)
    p.end()
    return out


def image(path: str, side: int):
    from motion.store import STORE
    from video.model import VideoError
    try:
        return of_doc(STORE.read(path), side)
    except (OSError, ValueError, KeyError, TypeError, VideoError):
        return None


def png(path: str, side: int) -> bytes | None:
    from history.thumbs import png as to_png
    im = image(path, side)
    return None if im is None else to_png(im)

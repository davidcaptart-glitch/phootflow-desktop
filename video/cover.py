"""La portada de un montaje, sin abrirlo (sin ventana; vale en un hilo): su imagen a un tercio, con el pintor de siempre. Solo lee."""
from __future__ import annotations

from fractions import Fraction as F

from video.model import VideoError


def frame(path: str, side: int):
    """BGR del montaje guardado en `path`, o None si está vacío o no se puede pintar."""
    import video.model as M
    from video.paint import Painter
    from video.store import STORE
    try:
        doc = STORE.read(path)
        if doc.get("podcast") and not M.frames(doc):                # una charla (PODCAST): sus planos
            import video.podcast as P
            doc = P.seen(doc)
        n = M.frames(doc)
        if not n:
            return None
        w, h = M.size_for(doc["format"])
        k = min(1.0, side / max(w, h))
        p = Painter()
        try:
            return p.frame(doc, F(n // 3) / M.fps_of(doc), max(2, int(w * k)), max(2, int(h * k))).copy()
        finally:
            p.close()
    except (OSError, ValueError, KeyError, TypeError, VideoError):
        return None


def jpeg(path: str, side: int) -> bytes | None:
    import cv2
    a = frame(path, side)
    return None if a is None else cv2.imencode(".jpg", a, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()


def image(path: str, side: int):
    from video.player import to_qimage
    a = frame(path, side)
    return None if a is None else to_qimage(a)

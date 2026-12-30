"""La vista previa grande de «Diario» (D-461), en el hilo de `recent_works_ui`: solo lee.

Sesión: su foto. Diseño, dibujo y documento de Flow: su página (la primera; en un diseño, en la que ibas) pintada desde el archivo, con el pintor de su módulo. Nunca revela un RAW
(vale el JPEG que lleva dentro) ni toca lo que está abierto. Lo que no se puede pintar así (moda, espacios, dibujos con pintura) = None: se
queda la miniatura de siempre.
"""
from __future__ import annotations

import os
import sys

import recent_works as RW

SIDE = 1200
NEEDS = {"graphics": "graphics_engine", "vector": "vector_render", "flow": "flow_render"}


def _cache():
    import cv2
    import graphics_engine as G
    import numpy as np

    class Light(G.ImageCache):
        BASE_MIN = 900

        def _base_rgb(self, path, need, cam=False):
            import engine as E
            if not E.is_raw(path):
                return super()._base_rgb(path, need, cam)
            from studio import quick_thumb
            buf = np.frombuffer(quick_thumb(path, need) or b"", np.uint8)
            a = cv2.imdecode(buf, cv2.IMREAD_COLOR) if buf.size else None
            return None if a is None else cv2.cvtColor(a, cv2.COLOR_BGR2RGB)
    return Light(limit=60, base_limit=4)


def _painted(n) -> bool:
    return isinstance(n, dict) and (n.get("type") == "raster" or _painted(n.get("mask")) or any(_painted(c) for c in n.get("children") or []))


def render(r, side: int = SIDE):
    """QImage, la ruta de una imagen, o None."""
    if r.missing or r.kind == "order":
        return None
    if r.kind == "session":
        return RW.picture("", r)
    if r.target in ("video", "ws:podcast"):
        from video import cover
        return cover.image(r.path, side)
    if r.target == "motion":
        from motion import cover
        return cover.image(r.path, side)
    if r.target == "music":
        from music import cover
        return cover.image(r.path, side)
    if NEEDS.get(r.target) not in sys.modules or os.path.getsize(r.path) > RW.BIG:      # un módulo no se carga por primera vez en este hilo
        return None
    if r.target == "vector":
        import vector_model as VM
        import vector_render as VR
        d = VM.load(r.path)
        if not d.get("artboards") or _painted(d.get("root")):
            return None
        b = d["artboards"][0]
        im = VR.render_image(d, 0, scale=side / max(b["w"], b["h"], 1))
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QImage, QPainter
        page = QImage(im.size(), QImage.Format_RGB32)           # sin fondo se ve sobre papel, como en su módulo
        page.fill(Qt.white)
        p = QPainter(page)
        p.drawImage(0, 0, im)
        p.end()
        return page
    if r.target == "flow":
        import flow_model as FM
        import flow_render as FR
        import flow_store as FST
        d = FST.read(r.path)
        w, h = FM.page_size(d, d["pages"][0])
        return FR.render_page(d, 0, _cache(), side / max(w, h), opaque=True, max_img=side)
    import graphics_engine as G
    d = G.load(r.path)
    return G.render_image(d, _cache(), scale=side / max(d["w"], d["h"]), opaque=True)

"""Escribir PSD y PSB (D-431): capas de píxeles con nombre, grupos, opacidad, fusión, máscaras y recorte. Sin Qt.

    w = PsdWriter(ancho, alto, ppp, big=False)
    g = w.group("Personas", opacity=80)
    w.image(rgba, "Ana", x, y, parent=g, blend="multiply", mask=(m, mx, my, fuera))
    w.save(ruta, acoplada)

Se escribe de abajo arriba. La imagen acoplada (la que enseñan los programas que no leen capas) la da quien llama: es lo
que se ve en PhootFlow. El archivo se escribe aparte y sustituye al de destino solo cuando está entero.
"""
from __future__ import annotations

import os

import numpy as np

from interchange.psd_read import BLENDS
from interchange.safe import UnsafeFile

CODES = {v: k for k, v in BLENDS.items()}
PSD_SIDE = 30000                  # más grande, solo PSB
PSD_BYTES = 1_900_000_000         # 2 GB es el tope del formato


class PsdWriter:
    def __init__(self, w: int, h: int, dpi: float = 300.0, big: bool = False):
        from psd_tools import PSDImage
        from psd_tools.constants import ColorMode
        from psd_tools.psd.header import FileHeader
        if not big and max(w, h) > PSD_SIDE:
            raise UnsafeFile(f"un PSD no puede pasar de {PSD_SIDE} píxeles de lado: guárdalo como PSB")
        self.w, self.h, self.big = w, h, big
        self.psd = PSDImage.new("RGB", (w, h))
        if big:
            self.psd.low_level.header = FileHeader(version=2, width=w, height=h, depth=8, channels=3, color_mode=ColorMode.RGB)
        self._resources(dpi)

    def _resources(self, dpi: float):
        from psd_tools.constants import Resource
        from psd_tools.psd.image_resources import ImageResource, ResoulutionInfo
        import engine as E
        v = int(round(max(1.0, min(30000.0, dpi)) * 65536))
        r = self.psd.image_resources
        r[Resource.RESOLUTION_INFO] = ImageResource(key=Resource.RESOLUTION_INFO,
                                                    data=ResoulutionInfo(v, 1, 1, v, 1, 1))
        r[Resource.ICC_PROFILE] = ImageResource(key=Resource.ICC_PROFILE, data=E._SRGB_ICC)

    def _common(self, l, opacity, blend, visible, clip, mask):
        from psd_tools.constants import BlendMode
        l.opacity = int(round(max(0.0, min(100.0, float(opacity))) * 2.55))
        if blend != "pass":
            l.blend_mode = BlendMode(CODES.get(blend, b"norm"))
        l.visible = bool(visible)
        l.clipping = bool(clip)
        if mask is not None:
            from PIL import Image
            a, x, y, out = mask
            l.create_mask(Image.fromarray(np.ascontiguousarray(a)), top=int(y), left=int(x))
            l.low_level.mask_data.background_color = int(out)
        return l

    def group(self, name: str, opacity: float = 100, blend: str = "pass", visible: bool = True, mask=None, parent=None):
        g = (self.psd if parent is None else parent).create_group(name=_name(name))
        return self._common(g, opacity, blend, visible, False, mask)

    def image(self, rgba: np.ndarray, name: str, x: int = 0, y: int = 0, opacity: float = 100, blend: str = "normal",
              visible: bool = True, clip: bool = False, mask=None, parent=None):
        """Capa de píxeles `rgba` (uint8 H×W×4 o H×W×3)."""
        host = self.psd if parent is None else parent
        l = host.create_pixel_layer_from_array(np.ascontiguousarray(rgba), name=_name(name), top=int(y), left=int(x))
        return self._common(l, opacity, blend, visible, clip, mask)

    def save(self, path: str, merged: np.ndarray) -> str:
        """`merged`: RGB uint8 del tamaño del documento."""
        low = self.psd.low_level
        size = sum(len(c.data) for chans in low.layer_and_mask_information.layer_info.channel_image_data for c in chans)
        if not self.big and size > PSD_BYTES:
            raise UnsafeFile("las capas pesan más de 2 GB, el tope de un PSD: guárdalo como PSB")
        from psd_tools.constants import Compression
        low.image_data.compression = Compression.RLE
        low.image_data.set_data([np.ascontiguousarray(merged[..., c]).tobytes() for c in range(3)], low.header)
        tmp = path + ".tmp"
        try:
            with open(tmp, "wb") as f:           # sin `psd.save`: volvería a calcular la acoplada con su compositor
                low.write(f)
            os.replace(tmp, path)
        except BaseException:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
        return path


def _name(s: str) -> str:
    return (s or "Capa")[:200]

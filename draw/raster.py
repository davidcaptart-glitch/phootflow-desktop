"""Superficie raster por teselas: RGBA uint8 premultiplicado en teselas de 256 px, dispersa.

Solo existen las teselas con algo pintado (un lienzo A4 a 300 ppp vacío no ocupa nada). Las coordenadas son de
píxel y pueden ser negativas: la superficie crece al pintar fuera. Es la base del nodo `raster` de VECTOR.
"""
from __future__ import annotations

import numpy as np

TILE = 256
TILE_BYTES = TILE * TILE * 4


def tiles_in(x0: int, y0: int, x1: int, y1: int):
    """Teselas que toca el rectángulo [x0, x1) × [y0, y1)."""
    for ty in range(y0 // TILE, (y1 - 1) // TILE + 1):
        for tx in range(x0 // TILE, (x1 - 1) // TILE + 1):
            yield tx, ty


class TileSurface:
    def __init__(self):
        self.tiles: dict[tuple[int, int], np.ndarray] = {}

    # ---- teselas
    def tile(self, key, create: bool = False) -> np.ndarray | None:
        t = self.tiles.get(key)
        if t is None and create:
            t = self.tiles[key] = np.zeros((TILE, TILE, 4), np.uint8)
        return t

    def set_tiles(self, tiles: dict) -> None:
        """Sustituye teselas (None = quitarla). Para deshacer y rehacer."""
        for k, t in tiles.items():
            if t is None:
                self.tiles.pop(k, None)
            else:
                self.tiles[k] = t.copy()

    def prune(self, keys=None) -> None:
        """Quita las teselas vacías (alfa 0) de `keys` (o de todas)."""
        for k in list(keys if keys is not None else self.tiles):
            t = self.tiles.get(k)
            if t is not None and not t[..., 3].any():
                del self.tiles[k]

    # ---- consultas
    def nbytes(self) -> int:
        return len(self.tiles) * TILE_BYTES

    def bounds(self) -> tuple[int, int, int, int] | None:
        """Caja de lo pintado (x0, y0, x1, y1) a nivel de píxel, o None si está vacía."""
        box = None
        for (tx, ty), t in self.tiles.items():
            a = t[..., 3]
            rows, cols = np.flatnonzero(a.any(1)), np.flatnonzero(a.any(0))
            if not len(rows):
                continue
            b = (tx * TILE + int(cols[0]), ty * TILE + int(rows[0]),
                 tx * TILE + int(cols[-1]) + 1, ty * TILE + int(rows[-1]) + 1)
            box = b if box is None else (min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3]))
        return box

    def read(self, x0: int, y0: int, x1: int, y1: int) -> np.ndarray:
        """Píxeles premultiplicados del rectángulo (lo que no existe, transparente)."""
        out = np.zeros((y1 - y0, x1 - x0, 4), np.uint8)
        for tx, ty in tiles_in(x0, y0, x1, y1):
            t = self.tiles.get((tx, ty))
            if t is None:
                continue
            ax0, ay0 = max(x0, tx * TILE), max(y0, ty * TILE)
            ax1, ay1 = min(x1, (tx + 1) * TILE), min(y1, (ty + 1) * TILE)
            out[ay0 - y0:ay1 - y0, ax0 - x0:ax1 - x0] = t[ay0 - ty * TILE:ay1 - ty * TILE,
                                                          ax0 - tx * TILE:ax1 - tx * TILE]
        return out

    def read_straight(self, x0: int, y0: int, x1: int, y1: int) -> np.ndarray:
        """Igual que `read` pero con alfa no premultiplicado (para guardar o exportar)."""
        p = self.read(x0, y0, x1, y1).astype(np.float32)
        a = p[..., 3:]
        rgb = np.where(a > 0, p[..., :3] * 255.0 / np.maximum(a, 1.0), 0.0)
        return np.concatenate([np.clip(np.rint(rgb), 0, 255), p[..., 3:]], -1).astype(np.uint8)

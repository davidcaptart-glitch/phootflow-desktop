"""Lo que se cuentan la mesa y la ventana, en un archivo compartido en memoria: cómo va (JSON) y las imágenes. Sin Qt.

Cada cosa tiene dos huecos y un número: se escribe en el que nadie mira y después se dice cuál es. Las órdenes van aparte, una por línea."""
from __future__ import annotations

import json
import mmap
import os
import struct

import numpy as np

TEXT, PW, PH = 1 << 16, 1280, 720
PIC = PW * PH * 3
SLOTS = 5                                 # 0 = lo que sale; 1–4 = las cámaras
_HEAD = 4096
SIZE = _HEAD + 2 * TEXT + SLOTS * 2 * PIC


class Board:
    def __init__(self, path: str, create: bool = False):
        if create:
            with open(path, "wb") as f:
                f.truncate(SIZE)
        self.f = open(path, "r+b")
        self.m = mmap.mmap(self.f.fileno(), SIZE)
        self.a = np.frombuffer(self.m, np.uint8)

    def _n(self, i: int) -> int:
        return struct.unpack_from("<q", self.m, i * 32)[0]

    # ---- como va
    def say(self, d: dict) -> None:
        b = json.dumps(d, ensure_ascii=False).encode("utf-8")[:TEXT - 8]
        n = self._n(0) + 1
        at = _HEAD + (n & 1) * TEXT
        self.m[at:at + 8 + len(b)] = struct.pack("<q", len(b)) + b
        struct.pack_into("<q", self.m, 0, n)

    def read(self) -> dict | None:
        n = self._n(0)
        if not n:
            return None
        at = _HEAD + (n & 1) * TEXT
        size = struct.unpack_from("<q", self.m, at)[0]
        try:
            return json.loads(self.m[at + 8:at + 8 + size].decode("utf-8"))
        except ValueError:                                        # justo se estaba escribiendo: a la siguiente
            return None

    # ---- imágenes
    def show(self, slot: int, a: np.ndarray) -> None:
        """BGR, como mucho de 1280 × 720."""
        n, (h, w) = self._n(1 + slot) + 1, a.shape[:2]
        at = _HEAD + 2 * TEXT + (slot * 2 + (n & 1)) * PIC
        self.a[at:at + w * h * 3] = np.ascontiguousarray(a).reshape(-1)
        struct.pack_into("<qii", self.m, (1 + slot) * 32 + 8, 0, w, h)
        struct.pack_into("<q", self.m, (1 + slot) * 32, n)

    def picture(self, slot: int, seen: int = 0) -> tuple[int, np.ndarray | None]:
        """(número, copia de la imagen); None si es la que ya se ha visto."""
        n = self._n(1 + slot)
        if not n or n == seen:
            return n, None
        _x, w, h = struct.unpack_from("<qii", self.m, (1 + slot) * 32 + 8)
        at = _HEAD + 2 * TEXT + (slot * 2 + (n & 1)) * PIC
        return n, self.a[at:at + w * h * 3].reshape(h, w, 3).copy()

    def close(self) -> None:
        self.a = None
        try:
            self.m.close()
        except BufferError:
            pass
        self.f.close()


class Orders:
    """La ventana escribe; la mesa lee lo nuevo en cada vuelta."""

    def __init__(self, path: str, write: bool = False):
        self.f = open(path, "ab" if write else "rb")
        self.rest = b""

    def send(self, **kw) -> None:
        self.f.write((json.dumps(kw, ensure_ascii=False) + "\n").encode("utf-8"))
        self.f.flush()

    def take(self) -> list[dict]:
        b = self.f.read()
        if not b:
            return []
        *lines, self.rest = (self.rest + b).split(b"\n")
        return [json.loads(x) for x in lines if x]

    def close(self) -> None:
        self.f.close()


def paths(d: str) -> tuple[str, str]:
    return os.path.join(d, "tablero.bin"), os.path.join(d, "ordenes.jsonl")

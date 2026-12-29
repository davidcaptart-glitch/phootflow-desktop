"""Un vídeo MOV con transparencia, sin ningún codificador: cada imagen va entera, en PNG de 32 bits (sin Qt).

Es QuickTime de siempre (códec «png »): ocupa más que un MP4, pero no pierde nada y conserva la transparencia. Se escribe seguido y el índice va al
final, con tamaños de 64 bits: no hay tope de 4 GB."""
from __future__ import annotations

import struct
from fractions import Fraction as F

_UNIT = struct.pack(">9I", 0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)


def _atom(name: bytes, *parts: bytes) -> bytes:
    body = b"".join(parts)
    return struct.pack(">I4s", 8 + len(body), name) + body


class Writer:
    def __init__(self, path: str, w: int, h: int, fps: F):
        self.f = open(path, "wb")
        self.w, self.h, self.fps, self.sizes = w, h, fps, []
        self.f.write(_atom(b"ftyp", b"qt  ", struct.pack(">I", 0x200), b"qt  "))
        self.at = self.f.tell()
        self.f.write(struct.pack(">I4sQ", 1, b"mdat", 0))

    def add(self, png: bytes) -> None:
        self.f.write(png)
        self.sizes.append(len(png))

    def close(self) -> None:
        f = self.f
        stop = f.tell()
        f.seek(self.at + 8)
        f.write(struct.pack(">Q", stop - self.at))
        f.seek(stop)
        f.write(self._index())
        f.close()

    def _index(self) -> bytes:
        n, scale, one = len(self.sizes), self.fps.numerator, self.fps.denominator
        dur, at, offs = n * one, self.at + 16, []
        for s in self.sizes:
            offs.append(at)
            at += s
        name = b"PNG"
        entry = struct.pack(">I4s6xH", 86, b"png ", 1) + struct.pack(">HH4sIIHHIIIH", 0, 0, b"PhFl", 0, 1023, self.w, self.h, 72 << 16, 72 << 16, 0, 1) \
            + bytes([len(name)]) + name.ljust(31, b"\0") + struct.pack(">Hh", 32, -1)
        table = _atom(b"stbl", _atom(b"stsd", struct.pack(">II", 0, 1), entry), _atom(b"stts", struct.pack(">IIII", 0, 1, n, one)),
                      _atom(b"stsc", struct.pack(">IIIII", 0, 1, 1, 1, 1)), _atom(b"stsz", struct.pack(f">III{n}I", 0, 0, n, *self.sizes)),
                      _atom(b"co64", struct.pack(f">II{n}Q", 0, n, *offs)))
        info = _atom(b"minf", _atom(b"vmhd", struct.pack(">I4H", 1, 0x40, 0x8000, 0x8000, 0x8000)), _atom(b"hdlr", struct.pack(">I4s4s12xB", 0, b"dhlr", b"url ", 0)),
                     _atom(b"dinf", _atom(b"dref", struct.pack(">II", 0, 1), _atom(b"url ", struct.pack(">I", 1)))), table)
        media = _atom(b"mdia", _atom(b"mdhd", struct.pack(">IIIIIHH", 0, 0, 0, scale, dur, 0, 0)), _atom(b"hdlr", struct.pack(">I4s4s12xB", 0, b"mhlr", b"vide", 0)), info)
        track = _atom(b"trak", _atom(b"tkhd", struct.pack(">IIIIII8xHHHH", 7, 0, 0, 1, 0, dur, 0, 0, 0, 0), _UNIT, struct.pack(">II", self.w << 16, self.h << 16)), media)
        head = _atom(b"mvhd", struct.pack(">IIIIIIH10x", 0, 0, 0, scale, dur, 0x10000, 0x100), _UNIT, bytes(24), struct.pack(">I", 2))
        return _atom(b"moov", head, track)


def frames(path: str) -> list[tuple[int, int]]:
    """(dónde empieza, cuánto ocupa) cada imagen, leído del índice del archivo. [] si está cortado o no es de los nuestros."""
    try:
        with open(path, "rb") as f:
            size, data = f.seek(0, 2), b""
            at = 0
            while at < size:
                f.seek(at)
                n, name = struct.unpack(">I4s", f.read(8))
                if n == 1:
                    n = struct.unpack(">Q", f.read(8))[0]
                if n < 8 or at + n > size:
                    return []
                if name == b"moov":
                    f.seek(at)
                    data = f.read(n)
                at += n
        i, j = data.index(b"stsz") + 8, data.index(b"co64") + 8
        n, m = struct.unpack(">I", data[i + 4:i + 8])[0], struct.unpack(">I", data[j:j + 4])[0]
        if n != m:
            return []
        return list(zip(struct.unpack(f">{n}Q", data[j + 4:j + 4 + 8 * n]), struct.unpack(f">{n}I", data[i + 8:i + 8 + 4 * n])))
    except (OSError, ValueError, struct.error):
        return []


def verify(path: str, n: int, w: int, h: int) -> str:
    """"" si están las `n` imágenes, enteras y a su medida; si no, qué falla. OpenCV no trae el lector de PNG en vídeo: se mira el propio archivo."""
    got = frames(path)
    if len(got) != n:
        return f"tiene {len(got)} imágenes de {n}"
    with open(path, "rb") as f:
        for at, size in got:
            f.seek(at)
            a = f.read(26)
            f.seek(at + size - 8)
            if a[:8] != b"\x89PNG\r\n\x1a\n" or a[25] != 6 or struct.unpack(">II", a[16:24]) != (w, h) or f.read(4) != b"IEND":
                return "hay una imagen a medias"
    return ""

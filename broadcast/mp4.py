"""De AVI (H.264 y AAC, como lo escribe el grabador) a MP4 **sin recodificar**, sin Qt ni programas de fuera. Lee el AVI seguido, sin su índice: uno
cortado a medias vale hasta donde llegó. El índice del MP4 va al final, con tamaños de 64 bits.

Un trozo de vídeo vacío es «la misma imagen otra vez»: aquí es la de antes, que dura más."""
from __future__ import annotations

import os
import struct

from motion.mov import _UNIT, _atom

AUDIO = 1024                                                 # muestras de cada paquete AAC


class Broken(ValueError):
    pass


class Avi:
    """`fps` (num, den), `w`, `h`, `rate`, `channels`, `asc`; al recorrerlo, («v» o «a», datos)."""

    def __init__(self, f):
        self.f, self.size = f, f.seek(0, 2)
        self.fps, self.w, self.h, self.rate, self.channels, self.asc = (25, 1), 0, 0, 0, 0, b""
        self.which: dict[bytes, str] = {}
        f.seek(0)
        if self._read(12)[8:] != b"AVI ":
            raise Broken("no es un AVI")
        self.at = self._head(12)

    def _read(self, n: int) -> bytes:
        b = self.f.read(n)
        if len(b) < n:
            raise Broken("está cortado antes de empezar")
        return b

    def _head(self, at: int) -> int:
        n, kind = -1, b""
        while True:
            self.f.seek(at)
            name, size = struct.unpack("<4sI", self._read(8))
            if name == b"LIST":
                sub = self._read(4)
                if sub == b"movi":
                    return at + 12
                if sub in (b"hdrl", b"strl"):
                    at += 12
                    continue
            elif name == b"strh":
                n += 1
                b = self._read(min(size, 56))
                kind = b[:4]
                if kind == b"vids":
                    den, num = struct.unpack("<II", b[20:28])
                    self.fps = (num, den)
                self.which[b"%02d" % n] = {b"vids": "v", b"auds": "a"}.get(kind, "")
            elif name == b"strf":
                b = self._read(size)
                if kind == b"vids":
                    self.w, self.h = struct.unpack("<ii", b[4:12])
                elif kind == b"auds":
                    tag, self.channels, self.rate = struct.unpack("<HHI", b[:8])
                    self.asc = b[18:18 + struct.unpack("<H", b[16:18])[0]] if len(b) >= 18 else b""
            at += 8 + size + (size & 1)

    def __iter__(self):
        f, at = self.f, self.at
        f.seek(at)
        while at + 8 <= self.size:
            name, size = struct.unpack("<4sI", f.read(8))
            if name in (b"RIFF", b"LIST"):
                f.read(4)
                at += 12
                continue
            if at + 8 + size > self.size:
                return                                       # aquí se cortó
            kind = self.which.get(name[:2]) if name[2:] in (b"dc", b"db", b"wb") else None
            step = size + (size & 1)
            if kind:
                data = f.read(step)[:size]
                yield kind, data
            elif not name.strip(b"\0"):
                return                                       # ceros: sitio reservado que no se llegó a escribir
            else:
                f.seek(step, 1)
            at += 8 + step


def nals(b: bytes) -> list[bytes]:
    out, i = [], b.find(b"\0\0\1")
    while i >= 0:
        j = b.find(b"\0\0\1", i + 3)
        x = b[i + 3:j if j >= 0 else len(b)]
        out.append(x.rstrip(b"\0") if j >= 0 else x)
        i = j
    return [x for x in out if x]


def _slice_type(x: bytes) -> int:
    """5 bits bastan: `first_mb` y `slice_type` son los dos primeros números de un trozo."""
    bits, at = bin(int.from_bytes(b"\1" + x[1:12], "big"))[3:], 0
    v = 0
    for _ in range(2):
        z = bits.find("1", at) - at
        if z < 0:
            return -1
        v = int(bits[at + z:at + 2 * z + 1], 2) - 1
        at += 2 * z + 1
    return v % 5


def _runs(v: list[int]) -> bytes:
    out: list[list[int]] = []
    for x in v:
        if out and out[-1][1] == x:
            out[-1][0] += 1
        else:
            out.append([1, x])
    return struct.pack(">II", 0, len(out)) + b"".join(struct.pack(">II", *r) for r in out)


def _desc(tag: int, body: bytes) -> bytes:
    return bytes([tag, 0x80, 0x80, 0x80, len(body)]) + body


def _track(i: int, kind: str, entry: bytes, sizes, offs, times, scale: int, keys, size, movie: int, skip: int = 0) -> bytes:
    n, dur = len(sizes), sum(times)
    parts = [_atom(b"stsd", struct.pack(">II", 0, 1), entry), _atom(b"stts", _runs(times)), _atom(b"stsc", struct.pack(">IIIII", 0, 1, 1, 1, 1)),
             _atom(b"stsz", struct.pack(f">III{n}I", 0, 0, n, *sizes)), _atom(b"co64", struct.pack(f">II{n}Q", 0, n, *offs))]
    if keys is not None:
        parts.insert(2, _atom(b"stss", struct.pack(f">II{len(keys)}I", 0, len(keys), *keys)))
    v = kind == "vide"
    head = _atom(b"vmhd", struct.pack(">I8x", 1)) if v else _atom(b"smhd", bytes(8))
    minf = _atom(b"minf", head, _atom(b"dinf", _atom(b"dref", struct.pack(">II", 0, 1), _atom(b"url ", struct.pack(">I", 1)))), _atom(b"stbl", *parts))
    mdia = _atom(b"mdia", _atom(b"mdhd", struct.pack(">IIIIIHH", 0, 0, 0, scale, dur, 0x55C4, 0)),
                 _atom(b"hdlr", struct.pack(">II4s12x", 0, 0, kind.encode()), b"\0"), minf)
    shown = min(movie, (dur - skip) * 1000 // scale)
    edit = _atom(b"edts", _atom(b"elst", struct.pack(">IIIiI", 0, 1, shown, skip, 0x10000)))
    w, h = size
    return _atom(b"trak", _atom(b"tkhd", struct.pack(">IIIIII8xHHHH", 3, 0, 0, i, 0, shown, 0, 0, 0 if v else 0x100, 0), _UNIT, struct.pack(">II", w << 16, h << 16)),
                 edit, mdia)


def convert(src: str, out: str, progress=None, skip: int = 0) -> dict:
    """Escribe `out` (que no existe) y devuelve {frames, seconds, last} (`last` = cuándo empieza la última imagen distinta). `skip` = muestras de silencio que el codificador pone delante.
    Lanza `Broken` si no hay nada que salvar o si trae algo que esto no sabe ordenar: el AVI se queda y también se puede ver."""
    with open(src, "rb") as f, open(out, "xb") as g:
        a = Avi(f)
        g.write(_atom(b"ftyp", b"isom", struct.pack(">I", 0x200), b"isomiso2avc1mp41"))
        top = g.tell()
        g.write(struct.pack(">I4sQ", 1, b"mdat", 0))
        at, sps, pps = g.tell(), b"", b""
        v = {"s": [], "o": [], "t": [], "k": []}
        s = {"s": [], "o": []}
        for q, (kind, data) in enumerate(a):
            if kind == "a":
                if data:
                    g.write(data)
                    s["s"].append(len(data))
                    s["o"].append(at)
                    at += len(data)
                continue
            if not data:
                if v["t"]:
                    v["t"][-1] += 1
                continue
            keep, key = [], False
            for x in nals(data):
                t = x[0] & 31
                if t == 7:
                    sps = sps or x
                elif t == 8:
                    pps = pps or x
                elif t != 9:
                    key = key or t == 5
                    if t == 1 and len(v["s"]) < 300 and _slice_type(x) == 1:
                        raise Broken("las imágenes no van en orden")
                    keep.append(struct.pack(">I", len(x)) + x)
            if not keep or (not v["s"] and not key):
                continue
            b = b"".join(keep)
            g.write(b)
            v["s"].append(len(b))
            v["o"].append(at)
            v["t"].append(1)
            if key:
                v["k"].append(len(v["s"]))
            at += len(b)
            if progress and q % 200 == 0:
                progress(f.tell() / max(1, a.size))
        if not v["s"] or not sps or not pps:
            raise Broken("no hay ninguna imagen")
        num, den = a.fps
        total = sum(v["t"])
        movie = total * den * 1000 // num
        avcc = _atom(b"avcC", bytes([1, sps[1], sps[2], sps[3], 0xFF, 0xE1]) + struct.pack(">H", len(sps)) + sps + b"\1" + struct.pack(">H", len(pps)) + pps)
        entry = _atom(b"avc1", struct.pack(">6xH16xHHIII H32xHh".replace(" ", ""), 1, a.w, a.h, 72 << 16, 72 << 16, 0, 1, 24, -1), avcc,
                      _atom(b"colr", b"nclx", struct.pack(">HHHB", 1, 1, 1, 0)))
        tracks = [_track(1, "vide", entry, v["s"], v["o"], [x * den for x in v["t"]], num, v["k"], (a.w, a.h), movie)]
        if s["s"] and a.asc:
            conf = _desc(4, bytes([0x40, 0x15, 0, 0, 0]) + struct.pack(">II", 192000, 192000) + _desc(5, a.asc))
            esds = _atom(b"esds", bytes(4), _desc(3, struct.pack(">HB", 2, 0) + conf + _desc(6, b"\2")))
            entry = _atom(b"mp4a", struct.pack(">6xH8xHHI", 1, a.channels, 16, 0), struct.pack(">I", a.rate << 16), esds)
            tracks.append(_track(2, "soun", entry, s["s"], s["o"], [AUDIO] * len(s["s"]), a.rate, None, (0, 0), movie, skip))
        g.seek(top + 8)
        g.write(struct.pack(">Q", at - top))
        g.seek(at)
        head = _atom(b"mvhd", struct.pack(">IIIIIIH10x", 0, 0, 0, 1000, movie, 0x10000, 0x100), _UNIT, bytes(24), struct.pack(">I", 3))
        g.write(_atom(b"moov", head, *tracks))
        g.flush()
        os.fsync(g.fileno())
    return {"frames": total, "seconds": total * den / num, "last": (total - v["t"][-1]) * den / num}


def check(path: str, last: float) -> str:
    """«» si se abre y se leen la primera imagen y una de las últimas (`last` = segundos)."""
    import cv2
    c = cv2.VideoCapture(path)
    try:
        if not c.isOpened() or not c.read()[0]:
            return "no se puede abrir"
        for back in (0, .2, 1, 3):                                 # buscar justo la última falla en algunos archivos buenos
            c.set(cv2.CAP_PROP_POS_MSEC, max(0.0, last - back) * 1000)
            if c.read()[0]:
                return ""
        return "le falta el final"
    finally:
        c.release()

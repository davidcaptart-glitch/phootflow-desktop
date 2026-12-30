"""DWG → croquis, lector propio y de solo lectura, sin Qt ni librerías (D-531; plan aprobado, tandas 1 a 3).

Hecho con el manual público de la Open Design Alliance (5.4.1) y dibujos de licencia libre; nada de código ni
programas de otros. Saca del archivo **las mismas fichas** que `dxf` de un DXF y de ahí en adelante es la misma pieza
(`dxf.build`, `dxf.with_units`): unidades —si faltan, se preguntan—, capas, bloques, cotas, límites e informe.

`read(ruta)` → `(croquis, informe)`, como `dxf.read`. Se lee el espacio modelo; lo del papel (las presentaciones) se
cuenta en las notas. Los textos (TEXT, MTEXT y los datos de un INSERT, ATTRIB, detrás de él) y el
bloque que dibuja cada cota salen también en las fichas; la letra de cada estilo, en `informe["styles"]`.
Versiones: AutoCAD 2000, 2004, 2007, 2010, 2013 y 2018 (`VERSIONS`). Con contraseña, dañado, cortado o de otra versión: `DwgError` con lo que se puede hacer. La suma de control de cada página se comprueba.

Capas de lectura: `_sections` (contenedor: páginas comprimidas) → `_objects` (mapa de objetos) → `Bits` (campos por
bits) → fichas. Un objeto que no se entiende se cuenta en `skipped` («Elementos dañados») y se sigue.
"""
from __future__ import annotations

import math
import os
import struct
import zlib

from . import cadtext as CT
from . import dxf as D

VERSIONS = {b"AC1015": 2000, b"AC1018": 2004, b"AC1021": 2007, b"AC1024": 2010, b"AC1027": 2013, b"AC1032": 2018}
MAX_BYTES = D.MAX_BYTES
MAX_DATA = 512 * 1024 * 1024       # descomprimido, en total
MAX_OBJECTS = 2_000_000
_SENTINEL_VARS = bytes.fromhex("CF7B1F23FDDE38A95F7C68B84E6D335F")
_SENTINEL_CLASSES = bytes.fromhex("8DA1C4B8C4A9F8C5C0DCF45FE7CFB68A")
DAMAGED = "Elementos dañados"


class DwgError(D.DxfError):
    """`code`: version, password, damaged, big."""

    def __init__(self, code: str, text: str):
        super().__init__(text)
        self.code = code


def _broken(why: str = "") -> DwgError:
    return DwgError("damaged", "El DWG está dañado o incompleto y no se abre" + (f" ({why})" if why else "") +
                    ". Prueba con otra copia, o guárdalo de nuevo desde el programa que lo hizo")


# ------------------------------------------------------------------ campos por bits

class Bits:
    """Lector de campos sin alinear, del bit más alto al más bajo de cada byte."""
    __slots__ = ("b", "p", "end")

    def __init__(self, data: bytes, pos: int = 0, end: int | None = None):
        self.b, self.p = data, pos
        self.end = len(data) * 8 if end is None else end

    def u(self, n: int) -> int:
        p = self.p
        q = p + n
        if q > self.end:
            raise EOFError
        self.p = q
        return (int.from_bytes(self.b[p >> 3:(q + 7) >> 3], "big") >> (-q & 7)) & ((1 << n) - 1)

    def raw(self, n: int) -> bytes:
        if n < 0 or self.p + n * 8 > self.end:
            raise EOFError
        p = self.p
        if not p & 7:
            self.p += n * 8
            return bytes(self.b[p >> 3:(p >> 3) + n])
        return self.u(n * 8).to_bytes(n, "big")

    def skip(self, n: int) -> None:
        if n < 0 or self.p + n > self.end:
            raise EOFError
        self.p += n

    def B(self) -> int:
        return self.u(1)

    def RC(self) -> int:
        return self.u(8)

    def RS(self) -> int:
        return int.from_bytes(self.raw(2), "little")

    def RL(self) -> int:
        return int.from_bytes(self.raw(4), "little")

    def RD(self) -> float:
        return struct.unpack("<d", self.raw(8))[0]

    def BS(self) -> int:
        k = self.u(2)
        return struct.unpack("<h", self.raw(2))[0] if k == 0 else self.u(8) if k == 1 else 0 if k == 2 else 256

    def BL(self) -> int:
        k = self.u(2)
        if k == 3:
            raise ValueError("BL")
        return struct.unpack("<i", self.raw(4))[0] if k == 0 else self.u(8) if k == 1 else 0

    def BLL(self) -> int:
        return int.from_bytes(self.raw(self.u(3)), "little")       # el largo, en 3 bits fijos (visto en los archivos)

    def BD(self) -> float:
        k = self.u(2)
        if k == 3:
            raise ValueError("BD")
        return self.RD() if k == 0 else 1.0 if k == 1 else 0.0

    def DD(self, default: float) -> float:
        k = self.u(2)
        if k == 0:
            return default
        if k == 3:
            return self.RD()
        d = bytearray(struct.pack("<d", default))
        if k == 1:
            d[:4] = self.raw(4)
        else:
            d[4:6] = self.raw(2)
            d[:4] = self.raw(4)
        return struct.unpack("<d", d)[0]

    def BD3(self) -> tuple[float, float, float]:
        return self.BD(), self.BD(), self.BD()

    def RD2(self) -> tuple[float, float]:
        return self.RD(), self.RD()

    def BE(self) -> tuple[float, float, float]:
        return (0.0, 0.0, 1.0) if self.B() else self.BD3()

    def BT(self) -> float:
        return 0.0 if self.B() else self.BD()

    def OT(self) -> int:
        k = self.u(2)
        return self.RC() if k == 0 else self.RC() + 0x1F0 if k == 1 else self.RS()

    def H(self, ref: int = 0) -> int:
        """Una referencia → el identificador del objeto (0 = ninguno); los desplazamientos, respecto de `ref`."""
        code, n = self.u(4), self.u(4)
        v = int.from_bytes(self.raw(n), "big")
        return ref + 1 if code == 6 else ref - 1 if code == 8 else ref + v if code == 10 else ref - v if code == 12 \
            else v


def _crc_table():
    out = []
    for n in range(256):
        for _ in range(8):
            n = n >> 1 ^ 0xA001 if n & 1 else n >> 1
        out.append(n)
    return out


_CRC = _crc_table()


def crc16(data: bytes, seed: int = 0xC0C1) -> int:
    """La suma de cada objeto. Solo se comprueba en AutoCAD 2000: desde 2004 ya va comprobada la página entera."""
    for c in data:
        seed = seed >> 8 ^ _CRC[(seed ^ c) & 0xFF]
    return seed


def _modular(b: bytes, i: int, signed: bool) -> tuple[int, int]:
    v = s = 0
    while True:
        c = b[i]
        i += 1
        if c & 0x80:
            v |= (c & 0x7F) << s
            s += 7
            if s > 63:
                raise _broken("mapa de objetos")
            continue
        if signed and c & 0x40:
            return -(v | (c & 0x3F) << s), i
        return v | c << s, i


# ------------------------------------------------------------------ contenedor

def _mask() -> bytes:
    """La secuencia fija y publicada que tapa la cabecera desde 2004: no es una contraseña."""
    s, out = 1, bytearray()
    for _ in range(0x6C):
        s = (s * 0x343FD + 0x269EC3) & 0xFFFFFFFF
        out.append(s >> 16 & 0xFF)
    return bytes(out)


def _unpack(src: bytes, limit: int) -> bytes:
    """La compresión de 2004 en adelante (LZ77): literales y copias de lo ya escrito."""
    out = bytearray()
    i, n = 0, len(src)

    def long_run(i, start):
        total = start
        while src[i] == 0:
            total += 0xFF
            i += 1
        return total + src[i], i + 1
    try:
        lit = 0
        c = src[0]
        if not c & 0xF0:                                    # empieza por literales
            if c:
                lit, i = c + 3, 1
            else:
                lit, i = long_run(1, 0x0F)
                lit += 3
        while True:
            if lit:
                if i + lit > n:
                    raise _broken("página cortada")
                out += src[i:i + lit]
                i += lit
            if len(out) > limit:
                raise _broken("página demasiado grande")
            if i >= n:
                break
            op = src[i]
            i += 1
            if op == 0x11:
                break
            if op >= 0x40:
                size = (op >> 4) - 1
                off = src[i] << 2 | (op & 0x0C) >> 2
                i += 1
                lit = op & 3
            elif op >= 0x10:
                far = 0
                if op >= 0x20:
                    if op == 0x20:
                        size, i = long_run(i, 0) if src[i] == 0 else (src[i], i + 1)
                        size += 0x21
                    else:
                        size = op - 0x1E
                else:
                    far = 0x3FFF
                    if op == 0x10:
                        size, i = long_run(i, 0) if src[i] == 0 else (src[i], i + 1)
                        size += 9
                    else:
                        size = (op & 0x0F) + 2
                lit = src[i] & 3
                off = (src[i] >> 2 | src[i + 1] << 6) + far
                i += 2
            else:
                raise _broken("página")
            if not lit and i < n and not src[i] & 0xF0:
                if src[i]:
                    lit = src[i] + 3
                    i += 1
                else:
                    lit, i = long_run(i + 1, 0x0F)
                    lit += 3
            at = len(out) - off - 1
            if at < 0 or len(out) + size > limit:
                raise _broken("página")
            if size <= off + 1:
                out += out[at:at + size]
            else:                                           # se copia a sí misma: el trozo se repite
                piece = bytes(out[at:])
                out += (piece * (size // len(piece) + 1))[:size]
    except IndexError:
        raise _broken("página cortada") from None
    return bytes(out)


def _blocks(b: bytes, n: int, k: int, mixed: bool) -> bytes:
    """Los datos de n bloques de 255 bytes, con k de datos cada uno, sin su paridad: alternados byte a byte o seguidos."""
    return b"".join(b[i::n][:k] for i in range(n)) if mixed else b[:n * k]


def _order(n: int, *parts) -> tuple[int, ...]:
    out = []
    for size, at in parts:                                          # los trozos de 2, 3 y 16 también van al revés
        out += [*range(at + 8, at + 16), *range(at, at + 8)] if size == 16 else \
            range(at + size - 1, at - 1, -1) if size in (2, 3) else range(at, at + size)
    return tuple(out)


# en 2007 cada tanda de literales va barajada según su largo (de 1 a 32)
_ORDER = {n: _order(n, *p) for n, p in {
    1: ((1, 0),), 2: ((1, 1), (1, 0)), 3: ((1, 2), (1, 1), (1, 0)), 4: ((4, 0),), 5: ((1, 4), (4, 0)),
    6: ((1, 5), (4, 1), (1, 0)), 7: ((2, 5), (4, 1), (1, 0)), 8: ((8, 0),), 9: ((1, 8), (8, 0)),
    10: ((1, 9), (8, 1), (1, 0)), 11: ((2, 9), (8, 1), (1, 0)), 12: ((4, 8), (8, 0)), 13: ((1, 12), (4, 8), (8, 0)),
    14: ((1, 13), (4, 9), (8, 1), (1, 0)), 15: ((2, 13), (4, 9), (8, 1), (1, 0)), 16: ((8, 8), (8, 0)),
    17: ((8, 9), (1, 8), (8, 0)), 18: ((1, 17), (16, 1), (1, 0)), 19: ((3, 16), (16, 0)), 20: ((4, 16), (16, 0)),
    21: ((1, 20), (4, 16), (16, 0)), 22: ((2, 20), (4, 16), (16, 0)), 23: ((3, 20), (4, 16), (16, 0)),
    24: ((8, 16), (16, 0)), 25: ((8, 17), (1, 16), (16, 0)), 26: ((1, 25), (8, 17), (1, 16), (16, 0)),
    27: ((2, 25), (8, 17), (1, 16), (16, 0)), 28: ((4, 24), (8, 16), (16, 0)),
    29: ((1, 28), (4, 24), (8, 16), (16, 0)), 30: ((2, 28), (4, 24), (8, 16), (16, 0)),
    31: ((1, 30), (4, 26), (8, 18), (16, 2), (2, 0)), 32: ((16, 16), (16, 0))}.items()}


def _unpack21(src: bytes, limit: int) -> bytes:
    """La compresión de 2007."""
    out, n = bytearray(), len(src)
    try:
        op, i, lit = src[0], 1, 0
        if op >> 4 == 2:
            lit = src[3] & 7
            i = 4
        while i < n:
            if not lit:
                lit = op + 8
                if lit == 0x17:
                    k = src[i]
                    i += 1
                    lit += k
                    if k == 0xFF:
                        while True:
                            k = src[i] | src[i + 1] << 8
                            i += 2
                            lit += k
                            if k != 0xFFFF:
                                break
            if i + lit > n or len(out) + lit > limit:
                raise _broken("página")
            for at in range(i, i + lit, 32):
                m = min(32, i + lit - at)
                out += bytes([src[at + j] for j in _ORDER[m]])
            i += lit
            lit = 0
            if i >= n:
                break
            op = src[i]
            i += 1
            while True:
                kind = op >> 4
                if kind == 0:
                    size, off = (op & 15) + 0x13, src[i]
                    op = src[i + 1]
                    i += 2
                    size += op >> 3 & 0x10
                    off += ((op & 0x78) << 5) + 1
                elif kind == 1:
                    size, off = (op & 15) + 3, src[i]
                    op = src[i + 1]
                    i += 2
                    off += ((op & 0xF8) << 5) + 1
                elif kind == 2:
                    off = src[i] | src[i + 1] << 8
                    i += 2
                    size = op & 7
                    if op & 8:
                        off += 1
                        size += src[i] << 3
                        op = src[i + 1]
                        i += 2
                        size += ((op & 0xF8) << 8) + 0x100
                    else:
                        op = src[i]
                        i += 1
                        size += op & 0xF8
                else:
                    size, off = kind, op & 15
                    op = src[i]
                    i += 1
                    off += ((op & 0xF8) << 1) + 1
                at = len(out) - off
                if at < 0 or len(out) + size > limit:
                    raise _broken("página")
                if size <= off:
                    out += out[at:at + size]
                else:
                    piece = bytes(out[at:])
                    out += (piece * (size // len(piece) + 1))[:size]
                lit = op & 7
                if lit or i >= n:
                    break
                op = src[i]
                i += 1
                if op >> 4 == 0:
                    break
                if op >> 4 == 15:
                    op &= 15
    except IndexError:
        raise _broken("página cortada") from None
    return bytes(out)


def _check21(b: bytes) -> int:
    """La suma de cada página de 2007: la de siempre, con los bytes de cada ocho en otro orden y otro arranque."""
    n = len(b) & ~7
    q = bytearray(b)
    for k, j in enumerate((6, 7, 4, 5, 2, 3, 0, 1)):
        q[k:n:8] = b[j:n:8]
    m, tail = len(b) - n, b[n:]
    order = {4: (2, 3, 0, 1), 5: (2, 3, 0, 1, 4), 6: (2, 3, 0, 1, 4, 5), 7: (2, 3, 0, 1, 4, 5, 6)}.get(m, range(m))
    q[n:] = bytes(tail[j] for j in order)
    return zlib.adler32(q, (len(b) * 0x343FD + 0x269EC3) & 0xFFFFFFFF)


class _File:
    """Las secciones que hacen falta, ya enteras."""

    def __init__(self, raw: bytes):
        self.raw = raw
        self.version = VERSIONS.get(raw[:6], 0)
        if raw[:2] != b"AC" or not raw[2:6].isdigit():
            raise DwgError("damaged", "No es un DWG de AutoCAD")
        if not self.version:
            if int(raw[2:6]) < 1015:
                raise DwgError("version", "Este DWG es de una versión anterior a AutoCAD 2000. Guárdalo como DWG 2010 "
                                          "o posterior, o como DXF")
            raise DwgError("version", "Este DWG es de una versión que PhootFlow no conoce. Guárdalo como DWG 2018 o "
                                      "como DXF")
        if len(raw) < 0x100:
            raise _broken("cortado")
        self.maint = raw[0x0B]
        self.objects = self.handles = self.vars = self.classes = b""
        try:
            {2000: self._r15, 2007: self._r21}.get(self.version, self._r18)()
        except (struct.error, IndexError, KeyError, EOFError, OverflowError):
            raise _broken("cabecera") from None

    # AutoCAD 2000: las secciones van seguidas, sin comprimir
    def _r15(self):
        raw = self.raw
        loc = {}
        n = struct.unpack_from("<I", raw, 0x15)[0]
        if not 3 <= n <= 32:
            raise _broken("cabecera")
        for k in range(n):
            rec, at, size = struct.unpack_from("<BII", raw, 0x19 + 9 * k)
            if at + size > len(raw):
                raise _broken("cortado")
            loc[rec] = raw[at:at + size]
        self.vars, self.classes, self.handles = loc[0], loc.get(1, b""), loc.get(2, b"")
        self.objects = raw                                      # el mapa da posiciones del archivo

    def _r18(self):
        raw = self.raw
        if struct.unpack_from("<I", raw, 0x18)[0] & 3:
            raise self._locked()
        head = bytes(a ^ b for a, b in zip(raw[0x80:0xEC], _mask()))
        if not head.startswith(b"AcFssFcAJMB"):
            raise _broken("cabecera")
        map_at = struct.unpack_from("<Q", head, 0x54)[0] + 0x100
        info_id = struct.unpack_from("<i", head, 0x5C)[0]
        table = self._system(map_at, 0x41630E3B)
        pages, at, i = {}, 0x100, 0
        while i + 8 <= len(table):
            num, size = struct.unpack_from("<ii", table, i)
            i += 8 if num >= 0 else 24
            if size < 0:
                raise _broken("páginas")
            if num > 0:
                pages[num] = at
            at += size
        if info_id not in pages:
            raise _broken("páginas")
        info = self._system(pages[info_id], 0x4163003B)
        count = struct.unpack_from("<I", info, 0)[0]
        i = 0x14
        want = {"AcDb:AcDbObjects": "objects", "AcDb:Handles": "handles", "AcDb:Header": "vars",
                "AcDb:Classes": "classes"}
        total = 0
        if count > 1000:
            raise _broken("secciones")
        for _ in range(count):
            size, npages, psize, _, comp, _, enc = struct.unpack_from("<QIIIIII", info, i)
            name = info[i + 0x20:i + 0x60].split(b"\0")[0].decode("latin1")
            i += 0x60
            if name in want:
                if enc == 1:
                    raise self._locked()
                total += size
                if total > MAX_DATA:
                    raise DwgError("big", "El DWG es demasiado grande para abrirlo aquí")
                if not 0 < psize <= 1 << 24:
                    raise _broken("secciones")
                data = bytearray(size)
                for k in range(npages):
                    num, _, start = struct.unpack_from("<IIQ", info, i + 16 * k)
                    if num not in pages or start >= size:
                        raise _broken("páginas")
                    page = self._page(pages[num], comp, psize)[:size - start]
                    data[start:start + len(page)] = page
                setattr(self, want[name], bytes(data))
            i += 16 * npages
        if not self.objects or not self.handles:
            raise _broken("sin dibujo")

    def _r21(self):
        """AutoCAD 2007: páginas con código de corrección de errores (aquí solo se quita: los datos van tal cual) y
        otra compresión. Cada página se comprueba con su suma."""
        raw = self.raw
        if struct.unpack_from("<I", raw, 0x18)[0] & 3:
            raise self._locked()
        head = _blocks(self._cut(0x80, 3 * 255), 3, 239, True)
        size = struct.unpack_from("<i", head, 0x18)[0]
        if not -0x110 <= size <= len(head) - 0x20:
            raise _broken("cabecera")
        body = head[0x20:0x20 + abs(size)]
        h = struct.unpack("<34Q", (_unpack21(body, 0x110) if size > 0 else body).ljust(0x110, b"\0")[:0x110])
        table = self._sys21(0x480 + h[7], h[10], h[11], h[3])
        pages, at = {}, 0x480
        for i in range(0, len(table) - 15, 16):
            n, num = struct.unpack_from("<qq", table, i)
            if n < 0:
                raise _broken("páginas")
            pages[abs(num)] = (at, n)
            at += n
        if h[24] not in pages:
            raise _broken("páginas")
        info = self._sys21(pages[h[24]][0], h[22], h[25], h[27])
        want = {"AcDb:AcDbObjects": "objects", "AcDb:Handles": "handles", "AcDb:Header": "vars",
                "AcDb:Classes": "classes"}
        i = total = 0
        while i + 64 <= len(info):
            size, psize, enc, _, nlen, _, coding, count = struct.unpack_from("<8Q", info, i)
            i += 64
            if nlen > 1000 or count > len(info):
                raise _broken("secciones")
            name = info[i:i + nlen].decode("utf-16-le", "replace").split("\0")[0]
            i += nlen
            if name in want:
                if enc == 1:
                    raise self._locked()
                total += size
                if total > MAX_DATA:
                    raise DwgError("big", "El DWG es demasiado grande para abrirlo aquí")
                data = bytearray(size)
                for k in range(count):
                    start, _, num, full, comp, check, _ = struct.unpack_from("<7Q", info, i + 56 * k)
                    if num not in pages or start >= size or full > 1 << 24 or comp > 1 << 24:
                        raise _broken("páginas")
                    n = max(1, -(-(comp + 7 & ~7) // 251))
                    page = _blocks(self._cut(pages[num][0], n * 255), n, 251, coding == 4)[:comp]
                    if comp < full:
                        page = _unpack21(page, full)
                    if len(page) != full or _check21(page) != check & 0xFFFFFFFF:
                        raise _broken("suma de control")
                    data[start:start + full] = page[:size - start]
                setattr(self, want[name], bytes(data))
            i += 56 * count
        if not self.objects or not self.handles:
            raise _broken("sin dibujo")

    def _sys21(self, at: int, comp: int, full: int, times: int) -> bytes:
        if not (0 < comp <= 1 << 26 and 0 < full <= 1 << 26 and 0 < times <= 1 << 16):
            raise _broken("páginas")
        n = -(-(comp + 7 & ~7) * times // 239)
        data = _blocks(self._cut(at, n * 255), n, 239, True)[:comp]
        return _unpack21(data, full) if comp < full else data

    @staticmethod
    def _locked():
        return DwgError("password", "Este DWG está protegido con contraseña. Ábrelo en el programa que lo hizo, quítale "
                                    "la contraseña y guárdalo de nuevo")

    def _cut(self, at: int, n: int) -> bytes:
        if at < 0 or n < 0 or at + n > len(self.raw):
            raise _broken("cortado")
        return self.raw[at:at + n]

    def _system(self, at: int, kind: int) -> bytes:
        head = self._cut(at, 0x14)
        k, full, size, comp, crc = struct.unpack("<5I", head)
        if k != kind:
            raise _broken("páginas")
        body = self._cut(at + 0x14, size)
        if zlib.adler32(body, zlib.adler32(head[:16] + b"\0\0\0\0", 0)) != crc:
            raise _broken("suma de control")
        if full > 1 << 26:
            raise _broken("páginas")
        return _unpack(body, full)

    def _page(self, at: int, comp: int, psize: int) -> bytes:
        head = self._cut(at, 32)
        m = 0x4164536B ^ at & 0xFFFFFFFF
        k, _, size, _, _, _, crc = struct.unpack("<4IQ2I", struct.pack("<8I", *(x ^ m for x in
                                                                               struct.unpack("<8I", head))))
        if k != 0x4163043B:
            raise _broken("páginas")
        body = self._cut(at + 32, size)
        if zlib.adler32(body, 0) != crc:
            raise _broken("suma de control")
        return _unpack(body, psize) if comp == 2 else body


# ------------------------------------------------------------------ objetos

KINDS = {1: "TEXT", 2: "ATTRIB", 3: "ATTDEF", 4: "BLOCK", 5: "ENDBLK", 6: "SEQEND", 7: "INSERT", 8: "MINSERT",
         15: "POLYLINE", 16: "POLYLINE", 17: "ARC", 18: "CIRCLE", 19: "LINE", 27: "POINT", 28: "3DFACE", 29: "POLYLINE",
         30: "POLYLINE", 31: "SOLID", 32: "TRACE", 33: "SHAPE", 34: "VIEWPORT", 35: "ELLIPSE", 36: "SPLINE",
         37: "REGION", 38: "3DSOLID", 39: "BODY", 40: "RAY", 41: "XLINE", 43: "OLEFRAME", 44: "MTEXT", 45: "LEADER",
         46: "TOLERANCE", 47: "MLINE", 74: "OLE2FRAME", 77: "LWPOLYLINE", 78: "HATCH", 498: "ACAD_PROXY_ENTITY"}
DIMS = {20: 6, 21: 0, 22: 1, 23: 5, 24: 2, 25: 4, 26: 3}        # tipo → grupo 70 del DXF
_QUIET = {"BLOCK", "ENDBLK", "SEQEND", "ATTRIB"}               # un ATTRIB suelto no: sale con su INSERT
STYLE, LEADER, DIMSTYLE = 53, 45, 69


class _Obj:
    __slots__ = ("type", "handle", "d", "h", "s", "reactors", "xdic", "mode", "layer", "hbase", "nolinks", "extended")


class _Drawing:
    def __init__(self, f: _File):
        self.f, self.v = f, f.version
        self.at = self._map(f.handles)
        self.names: dict[int, str] = {}
        self.style_names: dict[int, str] = {}
        self.styles: dict[str, dict] = {}                           # {NOMBRE: {"file", "family", "bold", "italic"}}, los que usa algún texto
        self.arrow = None                                           # la punta que dice la cabecera
        self.dim_styles: dict[int, tuple[str, float]] = {}          # estilo de cota → (nombre, su punta)
        self.attribs: list[int] = []                                # los del último INSERT leído
        self.cut = False                                            # falta parte de un bloque o del modelo
        self.slack: list[float] = []                                # curvas guardadas con margen de ajuste
        self.classes = self._classes()

    def _map(self, b: bytes) -> dict[int, int]:
        out, i = {}, 0
        try:
            while i + 2 <= len(b):
                n = b[i] << 8 | b[i + 1]
                if n <= 2:
                    break
                end = i + n
                if end > len(b):
                    raise _broken("mapa de objetos")
                i += 2
                h = loc = 0
                while i < end:
                    dh, i = _modular(b, i, False)
                    dl, i = _modular(b, i, True)
                    h += dh
                    loc += dl
                    out[h] = loc
                if len(out) > MAX_OBJECTS:
                    raise DwgError("big", "El DWG tiene demasiados objetos para abrirlo aquí")
                i = end + 2                                        # y su suma de control
        except IndexError:
            raise _broken("mapa de objetos") from None
        if not out:
            raise _broken("sin mapa de objetos")
        return out

    def _classes(self) -> dict[int, str]:
        """Número de clase → nombre DXF. Solo sirve para decir qué no se ha traído: si falla, se sigue sin nombres."""
        b, v, out = self.f.classes, self.v, {}
        try:
            if not b.startswith(_SENTINEL_CLASSES):
                return out
            size = struct.unpack_from("<I", b, 16)[0]
            at = 20 + (4 if v >= 2018 or v >= 2010 and self.f.maint > 3 else 0)
            r = Bits(b, at * 8, min((at + size) * 8, len(b) * 8))
            text = r
            if v >= 2007:
                bits = r.RL()
                r.end = at * 8 + bits
                text = _strings(b, r.end) or Bits(b, 0, 0)
            if v >= 2004:
                r.BS(), r.RC(), r.RC(), r.B()
            while r.p + 16 < r.end:
                num = r.BS()
                r.BS()
                self._text(text), self._text(text)
                name = self._text(text)
                r.B(), r.BS()
                if v >= 2004:
                    r.BL(), r.BL(), r.BL(), r.BL(), r.BL()     # la versión también es larga (visto en los archivos)
                if num < 500 or not name:
                    break
                out[num] = name.upper()
        except (EOFError, ValueError, struct.error, IndexError):
            pass
        return out

    def _text(self, r: Bits) -> str:
        n = r.BS() & 0xFFFF
        if self.v >= 2007:
            return r.raw(n * 2).decode("utf-16-le", "replace").rstrip("\0")
        return r.raw(n).decode("cp1252", "replace").rstrip("\0")

    def obj(self, handle: int) -> _Obj:
        """La cabecera común de un objeto, con sus campos (`d`), referencias (`h`) y textos (`s`) por separado."""
        b, v = self.f.objects, self.v
        i = start = self.at[handle]
        if not 0 <= i < len(b) - 4:
            raise EOFError
        size = b[i] | b[i + 1] << 8
        i += 2
        if size & 0x8000:
            size = size & 0x7FFF | (b[i] | b[i + 1] << 8) << 15
            i += 2
        hbits = 0
        if v >= 2010:
            hbits, i = _modular(b, i, False)
        if i + size > len(b):
            raise EOFError
        if v == 2000 and crc16(b[start:i + size]) != int.from_bytes(b[i + size:i + size + 2], "little"):
            raise ValueError("suma de control")
        d = Bits(b[i:i + size])
        o = _Obj()
        o.type = d.OT() if v >= 2010 else d.BS()
        o.extended = []
        split = size * 8 - hbits if v >= 2010 else d.RL()
        if not 0 < split <= size * 8:
            raise EOFError
        d.end = split
        o.h = Bits(d.b, split)
        o.handle = d.H()
        if o.handle != handle:
            raise ValueError("handle")
        while True:                                                # datos de otros programas
            n = d.BS()
            if not n:
                break
            d.H()
            if o.type in (STYLE, LEADER):
                o.extended.append(d.raw(n & 0xFFFF))
            else:
                d.skip((n & 0xFFFF) * 8)
        o.d, o.s = d, d
        if v >= 2007:
            o.s = _strings(d.b, split) or Bits(b"")
        return o

    def _plain(self, o: _Obj) -> Bits:
        """Lo que sigue en un objeto que no es una entidad (capas, bloques)."""
        d = o.d
        o.reactors = d.BL()
        o.xdic = not (self.v >= 2004 and d.B())
        if self.v >= 2013:
            d.B()
        return d

    def _refs(self, o: _Obj) -> Bits:
        for _ in range(o.reactors):
            o.h.H()
        if o.xdic:
            o.h.H()
        return o.h

    def entity(self, handle: int) -> _Obj:
        o = self.obj(handle)
        d, v = o.d, self.v
        if d.B():
            d.skip(8 * (d.BLL() if v >= 2010 else d.RL()))
        book, extra = self._common(o)
        h = o.h
        if o.mode == 0:
            h.H(handle)
        self._refs(o)
        o.hbase = 0
        if not o.nolinks:
            h.H(handle)
            o.hbase = h.H(handle)                                  # la siguiente entidad de la cadena
        if book:
            h.H()
        o.layer = h.H(handle)
        for _ in range(extra):
            h.H()
        return o

    def _common(self, o: _Obj) -> tuple[bool, int]:
        """Los campos comunes de una entidad → (lleva color de libro, referencias que irán detrás de la de la capa)."""
        d, v = o.d, self.v
        o.mode = d.u(2)
        self._plain(o)
        o.nolinks = d.B() if v < 2004 else 1
        color, book = d.BS() & 0xFFFF, False
        if v >= 2004:
            if color & 0x2000:
                d.BL()
            if color & 0x8000 and not color & 0x4000:
                d.BL()
            book = bool(color & 0x4000)
        d.BD()
        line, plot = d.u(2), d.u(2)
        extra = (line == 3) + (plot == 3)
        if v >= 2007:
            extra += d.u(2) == 3
            d.RC()
        if v >= 2010:
            extra += d.B() + d.B() + d.B()
        d.BS()
        d.RC()
        return book, extra

    def layer(self, handle: int) -> str:
        if handle not in self.names:
            name = "0"
            try:
                o = self.obj(handle)
                if o.type == 51:
                    self._plain(o)
                    name = self._text(o.s) or "0"
            except (EOFError, ValueError, KeyError, IndexError):
                pass
            self.names[handle] = name
        return self.names[handle]

    def style(self, handle: int) -> str:
        """El nombre de un estilo de texto; "" si no se puede leer. Su letra queda en `styles`, como la da `cadtext.styles`."""
        if handle not in self.style_names:
            name = ""
            try:
                o = self.obj(handle)
                if o.type == STYLE:
                    d = self._plain(o)
                    name = self._text(o.s)
                    if self.v < 2007:
                        d.B(), d.BS(), d.B()
                    else:                                          # dos campos menos, como en los bloques
                        d.BS()
                    d.B(), d.B()
                    for _ in range(3):
                        d.BD()
                    d.RC(), d.BD()
                    font = {"file": self._text(o.s), "family": "", "bold": False, "italic": False}
                    for raw in o.extended:                         # la familia de una TrueType va en los datos añadidos
                        if not font["family"]:
                            self._family(raw, font)
                    if name:
                        self.styles[name.upper()] = font
            except (EOFError, ValueError, KeyError, IndexError):
                pass
            self.style_names[handle] = name
        return self.style_names[handle]

    def _family(self, raw: bytes, font: dict) -> None:
        """De los datos añadidos: la familia (el primer texto) y, detrás, si va en negrita o cursiva."""
        if len(raw) < 4 or raw[0]:
            return
        if self.v >= 2007:
            i = 3 + 2 * (raw[1] | raw[2] << 8)
            name = raw[3:i].decode("utf-16-le", "replace")
        else:
            i = 4 + raw[1]
            name = raw[4:i].decode("cp1252", "replace")
        font["family"] = name.rstrip("\0")
        if raw[i:i + 1] == b"\x47" and len(raw) >= i + 5:           # el número largo 1071
            n = int.from_bytes(raw[i + 1:i + 5], "little")
            font["bold"], font["italic"] = bool(n & CT.BOLD), bool(n & CT.ITALIC)

    def blocks(self):
        """(identificador, nombre, base, entidades que contiene) de cada bloque; el modelo y el papel también lo son."""
        for handle in self.at:
            try:
                o = self.obj(handle)
                if o.type != 49:
                    continue
                d, v = self._plain(o), self.v
                name = self._text(o.s)
                if v < 2007:
                    d.B(), d.BS(), d.B()
                else:                                              # dos campos menos (visto en los archivos)
                    d.BS()
                d.B(), d.B()
                xref, overlaid = d.B(), d.B()
                d.B()
                owned = d.BL() if v >= 2004 else 0
                base = d.BD3()
                self._text(o.s)
                inserts = 0
                while d.RC():
                    inserts += 1
                h = o.h
                h.H()
                self._refs(o)
                h.H(), h.H()
                ents = []
                if v >= 2004:
                    if not 0 <= owned <= MAX_OBJECTS:
                        raise ValueError
                    ents = [h.H(handle) for _ in range(owned)]
                elif not xref and not overlaid:
                    ents = self._chain(h.H(handle), h.H(handle))
                yield handle, name, base, ents
            except (EOFError, ValueError, IndexError):
                continue

    def _chain(self, first: int, last: int) -> list[int]:
        """AutoCAD 2000: cada entidad dice cuál es la siguiente (o la que tiene el número que sigue)."""
        out, seen, h = [], set(), first
        while h and h in self.at and h not in seen:
            seen.add(h)
            out.append(h)
            if h == last:
                return out
            try:
                o = self.entity(h)
            except (EOFError, ValueError, IndexError):
                break
            h = h + 1 if o.nolinks else o.hbase
        if first or last:                                           # la cadena se corta antes del final
            self.cut = True
        return out

    # -------------------------------------------------------------- fichas

    def name(self, kind: int) -> str:
        return KINDS.get(kind) or ("DIMENSION" if kind in DIMS else self.classes.get(kind, "Objeto de otro programa"))

    def card(self, handle: int, names: dict[int, str], attrib: bool = False):
        """(tipo, [(código, valor)…], vértices | None), como `dxf._split`; None si no dibuja nada."""
        o = self.entity(handle)
        kind, d, v = self.name(o.type), o.d, self.v
        self.attribs = []
        if kind in _QUIET and not (attrib and kind == "ATTRIB"):
            return None
        t = [(8, self.layer(o.layer))]

        def pt(code, p):
            t.append((code, p[0]))
            t.append((code + 10, p[1]))

        def owned():
            """Los vértices: contados desde 2004; en 2000, del primero al último."""
            if v >= 2004:
                return hold(d.BL())
            return hold(0)

        def hold(n):
            if v >= 2004:
                if not 0 <= n <= MAX_OBJECTS:
                    raise ValueError
                return [o.h.H(handle) for _ in range(n)]
            return self._chain(o.h.H(handle), o.h.H(handle))
        verts = None
        if kind == "LINE":
            flat = d.B()
            x0 = d.RD()
            x1 = d.DD(x0)
            y0 = d.RD()
            y1 = d.DD(y0)
            if not flat:
                d.DD(d.RD())
            pt(10, (x0, y0))
            pt(11, (x1, y1))
        elif kind in ("CIRCLE", "ARC"):
            pt(10, d.BD3())
            t.append((40, d.BD()))
            d.BT()
            t.append((230, d.BE()[2]))
            if kind == "ARC":
                t += [(50, math.degrees(d.BD())), (51, math.degrees(d.BD()))]
        elif kind == "POINT":
            pt(10, d.BD3())
        elif kind == "ELLIPSE":
            pt(10, d.BD3())
            pt(11, d.BD3())
            t.append((230, d.BD3()[2]))
            t += [(40, d.BD()), (41, d.BD()), (42, d.BD())]
            if not all(abs(x) < 1e6 for _, x in t[-2:]):            # un ángulo imposible: está dañada
                raise ValueError("ángulo")
        elif kind == "SPLINE":
            self._spline(d, t, pt)
        elif kind == "LWPOLYLINE":
            self._lwpolyline(d, t, pt)
        elif kind == "POLYLINE":
            verts = self._polyline(o, d, t, owned)
        elif kind in ("INSERT", "MINSERT"):
            pt(10, d.BD3())
            k = d.u(2)
            sx = d.RD() if k in (0, 2) else 1.0
            sy = d.DD(sx) if k in (0, 1) else sx
            if k in (0, 1):
                d.DD(sx)
            t += [(41, sx), (42, sy), (50, math.degrees(d.BD())), (230, d.BD3()[2])]
            more = d.B()
            n = d.BL() if more and v >= 2004 else 0
            if kind == "MINSERT":
                t += [(70, d.BS()), (71, d.BS()), (44, d.BD()), (45, d.BD())]
                kind = "INSERT"
            t.append((2, names.get(o.h.H(handle), "")))
            if more:
                try:
                    self.attribs = hold(n)
                except (EOFError, ValueError, KeyError, IndexError):
                    self.cut = True                                 # el bloque, sí; sus datos, no
        elif kind in ("TEXT", "ATTRIB"):
            block = self._line_text(o, d, t, pt, handle)
            if block:                                               # de varias líneas: se da como el MTEXT que es
                hidden = any(c == 70 and x & 1 for c, x in t)
                return None if hidden else ("MTEXT", block + [q for q in t if q[0] in (7, 8)], None)
        elif kind == "MTEXT":
            self._block_text(o, d, t, pt)
            self._style(o, t, handle)
        elif kind == "LEADER":
            self._leader(o, d, t, pt, handle)
        elif kind == "MULTILEADER":
            self._multileader(o, d, t, pt)
        elif kind in ("SOLID", "TRACE"):                            # las puntas de flecha de las cotas
            d.BT(), d.BD()
            for code in (10, 11, 12, 13):
                pt(code, d.RD2())
            t.append((230, d.BE()[2]))
        elif o.type in DIMS:
            self._dimension(o, d, t, pt)
            o.h.H(handle)                                           # el estilo de cota
            name = names.get(o.h.H(handle))
            if name:
                t.append((2, name))
        return kind, t, verts

    def _caret(self, r: Bits) -> str:
        """Un texto como lo escribe el DXF: los signos de control y el propio ^ van con ^ delante."""
        s = self._text(r)
        return "".join("^ " if c == "^" else "^" + chr(ord(c) + 64) if c < " " else c for c in s)

    def _style(self, o, t, handle):
        try:
            name = self.style(o.h.H(handle))
        except EOFError:
            name = ""
        if name:
            t.append((7, name))

    def _line_text(self, o, d, t, pt, handle):
        """TEXT y ATTRIB: lo que vale lo de siempre no se guarda, y `no` dice qué falta."""
        no = d.RC()
        if not no & 1:
            d.RD()
        p = d.RD2()
        pt(10, p)
        if not no & 2:
            pt(11, (d.DD(p[0]), d.DD(p[1])))
        t.append((230, d.BE()[2]))
        d.BT()
        if not no & 4:
            t.append((51, math.degrees(d.RD())))
        if not no & 8:
            t.append((50, math.degrees(d.RD())))
        t.append((40, d.RD()))
        if not no & 16:
            t.append((41, d.RD()))
        t.append((1, self._caret(o.s)))
        attrib, block = o.type == 2, []
        for bit, code in ((32, 71), (64, 72), (128, 74 if attrib else 73)):
            if not no & bit:
                t.append((code, d.BS()))
        if attrib:
            if self.v >= 2010:
                d.RC()
            if self.v >= 2018 and d.RC() > 1:                       # de varias líneas: lleva dentro un MTEXT entero
                e = _Obj()
                e.d, e.s = d, o.s
                self._common(e)
                self._block_text(e, d, block, lambda c, q: block.extend(((c, q[0]), (c + 10, q[1]))))
                self._after_block_text(d)
                n = d.BS() & 0xFFFF
                if n:
                    d.skip(n * 8)
                    d.BS()
            t.append((2, self._text(o.s)))
            d.BS()
            t.append((70, d.RC()))
        self._style(o, t, handle)
        return block

    def _block_text(self, o, d, t, pt):
        pt(10, d.BD3())
        t.append((230, d.BD3()[2]))
        pt(11, d.BD3())
        t.append((41, d.BD()))
        if self.v >= 2007:
            d.BD()
        t += [(40, d.BD()), (71, d.BS())]
        d.BS(), d.BD(), d.BD()
        t.append((1, self._caret(o.s)))
        d.BS()
        t.append((44, d.BD()))

    def _after_block_text(self, d):
        """El resto de un MTEXT de 2018, para llegar a lo que va detrás."""
        d.B()
        back = d.BL()
        if back & 0x11:
            d.BD()
            d.BS(), d.BL()
            if d.RC() & 3:
                raise ValueError("color con nombre")
            d.BL()
        if not d.B():                                               # anotativo: no trae lo que sigue
            return
        d.BS(), d.B(), d.BL(), d.BD3(), d.BD3()
        for _ in range(4):
            d.BD()
        kind = d.BS()
        if kind:
            n = self._count(d.BL())
            d.BD(), d.BD()
            auto = d.B()
            d.B()
            if not auto and kind == 2:
                for _ in range(n):
                    d.BD()

    def dim_style(self, handle: int) -> tuple[str, float]:
        """Un estilo de cota: su nombre y lo que mide su punta; ("", 0) si no se puede leer."""
        if handle not in self.dim_styles:
            got = ("", 0.0)
            try:
                o = self.obj(handle)
                if o.type == DIMSTYLE:
                    d = self._plain(o)
                    name = self._text(o.s)
                    if self.v < 2007:
                        d.B(), d.BS(), d.B()
                    else:
                        d.BS()
                    self._text(o.s), self._text(o.s)
                    k = d.BD()
                    got = (name, _tip(d.BD(), k))
            except (EOFError, ValueError, KeyError, IndexError):
                pass
            self.dim_styles[handle] = got
        return self.dim_styles[handle]

    def arrows(self) -> dict[str, float]:
        """Lo que mide la punta de una flecha en cada estilo usado, y con "" la de la cabecera (como `dxf._arrows`)."""
        out = {n.upper(): x for n, x in self.dim_styles.values() if n}
        out[""] = self.arrow or 2.5
        return out

    def _leader(self, o, d, t, pt, handle):
        d.B()
        note, curved = d.BS(), d.BS()
        points = [d.BD3() for _ in range(self._count(d.BL()))]
        d.BD3(), d.BD3()
        right = d.BD3()
        d.BD3(), d.BD3()
        if self.v < 2010:                                           # el alto y el ancho de la nota
            d.BD(), d.BD()
        back = d.B()
        t.append((71, d.B()))
        o.h.H(handle)                                               # su nota
        name, tip = self.dim_style(o.h.H(handle))
        if name:
            t.append((3, name))
        for raw in o.extended:
            own = _own_tip(raw)
            t += own
            tip = own[1][1] if own else tip
        if note == 0 and not curved and len(points) > 1:            # el tramo recto junto al texto no se guarda: se hace
            (ax, ay, _), (bx, by, z) = points[-2:]
            n = math.hypot(bx - ax, by - ay) * math.hypot(right[0], right[1])
            cos = abs((bx - ax) * right[0] + (by - ay) * right[1]) / n if n else 1.0
            if cos < math.cos(math.radians(15)):                    # como AutoCAD: solo si llega inclinada
                k = (tip or 2.5) * (1 if back else -1) / math.hypot(right[0], right[1])
                points.insert(-1, (bx + right[0] * k, by + right[1] * k, z))
        for p in points:
            pt(10, p)

    def _color(self, d, s):
        d.BS()
        if self.v >= 2004:
            d.BL()
            k = d.RC()
            for bit in (1, 2):
                if k & bit:
                    self._text(s)

    def _multileader(self, o, d, t, pt):
        if self.v >= 2010:
            d.BS()
        roots = []
        for _ in range(self._count(d.BL())):
            d.B(), d.B()
            at, way = d.BD3(), d.BD3()
            for _ in range(self._count(d.BL())):
                d.BD3(), d.BD3()
            d.BL()
            far = d.BD()
            lines = []
            for _ in range(self._count(d.BL())):
                lines.append([d.BD3() for _ in range(self._count(d.BL()))])
                for _ in range(self._count(d.BL())):
                    d.BL()
                    for _ in range(self._count(d.BL())):
                        d.BD3(), d.BD3()
                d.BL()
                if self.v >= 2010:
                    d.BS()
                    self._color(d, o.s)
                    d.BL(), d.BD(), d.BL()
            if self.v >= 2010:
                d.BS()
            roots.append((at, way, far, lines))
        d.BD(), d.BD3()
        t += [(41, d.BD()), (140, d.BD())]
        d.BD(), d.BS(), d.BS(), d.BS(), d.BS()
        if d.B():
            text = self._caret(o.s)
            d.BD3()
            pt(12, d.BD3())
            pt(13, d.BD3())
            d.BD()
            wide = d.BD()
            d.BD()
            t += [(43, wide), (45, d.BD())]
            d.BS()
            self._color(d, o.s)
            t += [(171, d.BS()), (304, text)]
        for at, way, far, lines in roots:
            t.append((302, "LEADER{"))
            pt(10, at)
            pt(11, way)
            t.append((40, far))
            for points in lines:
                t.append((304, "LEADER_LINE{"))
                for p in points:
                    pt(10, p)
                t.append((305, "}"))
            t.append((303, "}"))

    def _spline(self, d, t, pt):
        scenario, how, closed = d.BL(), 0, False
        if self.v >= 2013:
            flags, how = d.BL(), d.BL()
            if flags & 1 and how != 15:
                scenario, closed = 2, bool(flags & 4)
        t.append((71, d.BL()))
        if scenario == 2:                                           # solo puntos de paso: la curva que pasa por ellos
            slack = d.BD()
            if slack > 1e-6:
                self.slack.append(slack)
            t0, t1 = d.BD3(), d.BD3()
            knots, poles = through([d.BD3() for _ in range(self._count(d.BL()))], t0, t1, how, closed)
            t += [(40, k) for k in knots]
            for q in poles:
                pt(10, q)
            return
        rational = d.B()
        d.B()
        periodic = d.B()
        d.BD(), d.BD()
        nk, np = self._count(d.BL()), self._count(d.BL())
        weighted = d.B()
        t.append((70, 4 if rational or weighted else 0))
        knots, poles = [d.BD() for _ in range(nk)], []
        for _ in range(np):
            p = d.BD3()
            poles.append((*p, d.BD() if weighted else 1.0))
        deg = t[1][1]
        if periodic and nk == np + 1 and np >= deg >= 1:            # sin repetir el principio al final
            knots, poles = _clamp(knots, poles, deg)
        t += [(40, k) for k in knots]
        for p in poles:
            pt(10, p)
            if weighted:
                t.append((41, p[3]))

    @staticmethod
    def _count(n: int) -> int:
        if not 0 <= n <= MAX_OBJECTS:
            raise ValueError("cuenta")
        return n

    def _lwpolyline(self, d, t, pt):
        flag = d.BS() & 0xFFFF
        for bit in (4, 8, 2):
            if flag & bit:
                d.BD()
        if flag & 1:
            t.append((230, d.BD3()[2]))
        n = self._count(d.BL())
        nb = self._count(d.BL()) if flag & 16 else 0
        nid = self._count(d.BL()) if self.v >= 2010 and flag & 1024 else 0
        nw = self._count(d.BL()) if flag & 32 else 0
        t.append((70, 1 if flag & 512 else 0))
        x = y = 0.0
        vs = []
        for i in range(n):
            x, y = d.RD2() if not i else (d.DD(x), d.DD(y))
            vs.append((x, y))
        bulges = [d.BD() for _ in range(nb)]
        for _ in range(nid):
            d.BL()
        for _ in range(nw):
            d.BD(), d.BD()
        for i, p in enumerate(vs):
            pt(10, p)
            if i < nb and bulges[i]:
                t.append((42, bulges[i]))

    def _polyline(self, o, d, t, owned):
        if o.type in (29, 30):                                      # mallas: se cuentan, no se dibujan
            t.append((70, 64 if o.type == 29 else 16))
            return []
        if o.type == 15:
            t.append((70, d.BS()))
            d.BS(), d.BD(), d.BD(), d.BT(), d.BD()
            t.append((230, d.BE()[2]))
        else:
            d.RC()
            t.append((70, 8 | d.RC() & 1))
        verts = []
        for h in owned():
            q = self.entity(h)
            if q.type not in (10, 11):
                continue
            e = q.d
            e.RC()
            x, y, _ = e.BD3()
            tags = [(10, x), (20, y)]
            if q.type == 10:
                if e.BD() >= 0:                                     # negativo = los dos anchos iguales
                    e.BD()
                tags.append((42, e.BD()))
            verts.append(tags)
        return verts

    def _dimension(self, o, d, t, pt):
        if self.v >= 2010:
            d.RC()
        d.BD3()
        mid = d.RD2()
        d.BD(), d.RC()
        text = self._text(o.s)
        for _ in range(6):
            d.BD()
        d.BS(), d.BS(), d.BD()
        t += [(70, DIMS[o.type]), (42, d.BD())]
        if self.v >= 2007:
            d.B(), d.B(), d.B()
        d.RD2()
        pt(11, mid)
        if text:
            t.append((1, text))
        order = {20: (10, 13, 14), 21: (13, 14, 10), 22: (13, 14, 10), 23: (10, 13, 14, 15), 24: (16, 13, 14, 15, 10),
                 25: (10, 15), 26: (15, 10)}[o.type]
        for code in order:
            p = d.RD2() if code == 16 else d.BD3()
            pt(code, p)

    # -------------------------------------------------------------- unidades

    def units(self) -> int | None:
        """`$INSUNITS`, o None si no se puede leer (entonces se pregunta)."""
        b, v = self.f.vars, self.v
        if not b.startswith(_SENTINEL_VARS):
            return None
        for at in (20, 24, 28):                                     # el tamaño puede ir seguido de una o dos palabras
            try:
                r = Bits(b, at * 8)
                if v >= 2013:
                    r.BLL()
                if r.BD() != 412148564080.0:                        # el valor fijo del principio: aquí empieza
                    continue
                n = self._walk(r)
                return n if n in D.DXF_UNITS or n == 0 else None
            except (EOFError, ValueError):
                continue
        return None

    def _walk(self, r: Bits) -> int:
        """Pasa por las variables de la cabecera, en su orden, hasta `$INSUNITS`."""
        v = self.v
        inline = v < 2007                                           # textos y referencias, mezclados con los datos

        def go(spec: str):
            for part in spec.split():
                op, _, n = part.partition("*")
                for _ in range(int(n or 1)):
                    if op == "H":
                        if inline:
                            r.H()
                    elif op == "T":
                        if inline:
                            self._text(r)
                    elif op == "CMC":
                        r.BS()
                        if v >= 2004:
                            r.BL()
                            k = r.RC()
                            if inline:
                                for bit in (1, 2):
                                    if k & bit:
                                        self._text(r)
                    else:
                        getattr(r, op)()
        new, x04, x10 = v >= 2007, v >= 2004, v >= 2010
        go("BD*3 T*4 BL*2")
        if not x04:
            go("H")
        go("B*2 B*7")
        if x04:
            go("B")
        go("B*4 B*2 B*3 B*2 BS")
        go("BS*5 BS BS")
        if x04:
            go("BL*3")
        go("BS*5 BS*14 BD*21")
        if v == 2004 or v == 2000:
            go("T")
        go("BL*4")
        if x04:
            go("BL*3")
        go("BL*4 CMC")
        r.H()                                                       # HANDSEED va siempre con los datos
        go("H*3")
        if new:
            go("H")
        go("H*2 BD")
        for _ in range(2):                                          # papel y modelo
            go("BD3*3 RD2*2 BD BD3*3 H H BS H BD3*6")
        go("T*2")
        k = r.BD()
        self.arrow = _tip(r.BD(), k)                                # DIMSCALE y DIMASZ
        go("BD*7")
        if new:
            go("BD*2 BS CMC")
        go("B*6 BS*3")
        if new:
            go("BS")
        go("BD*8 BD B BS B*4 CMC*3 BS*11 B*2 BS*4 B BS")
        if new:
            go("B")
        if x10:
            go("B BD T BD T")
        go("H*5")
        if new:
            go("H*3")
        go("BS*2 H*9")
        if v < 2004:
            go("H")
        go("H*3 BS*2 T*2 H*3")
        if x04:
            go("H*2")
        if new:
            go("H")
        if v >= 2013:
            go("H")
        go("BL")
        return r.BS()

    # -------------------------------------------------------------- todo junto

    def cards(self, progress=None):
        """→ (bloques, entidades del modelo, saltados, cuántas hay en el papel)."""
        heads = list(self.blocks())
        names = {}
        used: set[str] = set()
        for h, name, _, _ in heads:                                 # los anónimos pueden llamarse igual
            key = name if name not in used else f"{name}#{h:X}"
            used.add(key)
            names[h] = key
        blocks, model, bad, paper = {}, [], {}, 0
        total = sum(len(e) for _, _, _, e in heads) or 1
        done = 0
        found = False
        for h, name, base, ents in heads:
            low = name.lower()
            if low.startswith("*paper_space"):
                paper += len(ents)
                done += len(ents)
                continue
            out = []
            for e in ents:
                if progress and done % 2000 == 0 and progress(done, total) is False:
                    raise D.DxfCancelled()
                done += 1
                more = [(e, False)]
                while more:
                    h1, attrib = more.pop(0)
                    try:
                        c = self.card(h1, names, attrib)
                    except (EOFError, ValueError, KeyError, IndexError, OverflowError):
                        bad[DAMAGED] = bad.get(DAMAGED, 0) + 1
                        continue
                    if c:
                        out.append(c)
                    if not attrib:
                        more = [(a, True) for a in self.attribs]
            if low == "*model_space":
                model, found = out, True
            else:
                blocks[names[h]] = {"base": base[:2], "ents": out}
        if not found:
            raise _broken("sin espacio modelo")
        return blocks, model, bad, paper


def _tip(size: float, scale: float) -> float:
    x = size * (scale or 1.0)
    return x if 0 < x < 1e9 else 2.5


def _own_tip(raw: bytes) -> list:
    """La punta propia de una flecha, en los datos añadidos: el número 41 (DIMASZ) y su valor."""
    i = 0
    while i < len(raw):
        k = raw[i]
        if k == 70 and raw[i + 1:i + 4] == b"\x29\0\x28" and len(raw) >= i + 12:
            return [(1070, "41"), (1040, struct.unpack_from("<d", raw, i + 4)[0])]
        n = {2: 1, 3: 8, 5: 8, 40: 8, 41: 8, 42: 8, 70: 2, 71: 4}.get(k, 24 if 10 <= k < 14 else 0)
        if not n:
            break                                                   # textos: lo de las cotas no los lleva delante
        i += 1 + n
    return []


def through(pts, t0, t1, how: int = 0, closed: bool = False):
    """La cúbica de curvatura continua que pasa por `pts` (3D) → (nudos, polos). `how`: el reparto de los nudos, por
    longitud de cuerda (0), por su raíz (1) o uniforme (2). `t0`, `t1`: tangentes en los extremos; (0, 0, 0) = libre."""
    ps = [p for i, p in enumerate(pts) if not i or math.dist(p, pts[i - 1]) > 1e-12]
    if closed and len(ps) > 2 and math.dist(ps[0], ps[-1]) > 1e-12:
        ps.append(ps[0])
    n = len(ps)
    if n < 2:
        raise ValueError("puntos de paso")
    h = [math.dist(a, b) for a, b in zip(ps, ps[1:])]
    h = [math.sqrt(x) for x in h] if how == 1 else [1.0] * (n - 1) if how == 2 else h
    u = [0.0]
    for x in h:
        u.append(u[-1] + x)
    # la derivada en cada punto: sistema de tres diagonales (con esquinas si se cierra)
    lo, di, up = [0.0] * n, [1.0] * n, [0.0] * n
    rhs = [[0.0] * 3 for _ in range(n)]
    for i in range(1, n - 1):
        a, b = h[i - 1], h[i]
        lo[i], di[i], up[i] = b, 2 * (a + b), a
        rhs[i] = [3 * (b * (q - p) / a + a * (r - q) / b) for p, q, r in zip(ps[i - 1], ps[i], ps[i + 1])]
    free0, free1 = not any(t0), not any(t1)
    if free0:
        di[0], up[0] = 2.0, 1.0
    rhs[0] = [3 * (q - p) / h[0] for p, q in zip(ps[0], ps[1])] if free0 else list(t0)
    if free1:
        lo[-1], di[-1] = 1.0, 2.0
    rhs[-1] = [3 * (q - p) / h[-1] for p, q in zip(ps[-2], ps[-1])] if free1 else list(t1)
    if closed and n > 3:
        m = _periodic(ps, h)
    else:
        m = _tri(lo, di, up, rhs)
    deg = [u[0]] * 4 + u[1:-1] + [u[-1]] * 4

    def blossom(i, args):
        """La forma polar del tramo i: da los polos sin resolver nada más."""
        b = [ps[i], [p + d * h[i] / 3 for p, d in zip(ps[i], m[i])],
             [p - d * h[i] / 3 for p, d in zip(ps[i + 1], m[i + 1])], ps[i + 1]]
        for x in args:
            s = (x - u[i]) / h[i]
            b = [[(1 - s) * p + s * q for p, q in zip(a, c)] for a, c in zip(b, b[1:])]
        return b[0]
    return deg, [blossom(min(max(j - 1, 0), n - 2), deg[j + 1:j + 4]) for j in range(n + 2)]


def _clamp(knots, poles, deg):
    """Una B-spline periódica (n + 1 nudos, n polos) → la misma curva con los nudos de los extremos repetidos."""
    n, span = len(poles), knots[-1] - knots[0]
    if span <= 0:
        raise ValueError("nudos")
    ks = [k - span for k in knots[-deg - 1:-1]] + knots + [k + span for k in knots[1:deg + 1]]
    ps = [(p[0] * p[3], p[1] * p[3], p[2] * p[3], p[3]) for p in poles[-deg:] + poles]
    out_k = [knots[0]] * deg + knots + [knots[-1]] * deg
    out = []
    for j in range(n + deg):
        args = out_k[j + 1:j + deg + 1]
        s = min(max(j, deg), n + deg - 1)                           # un tramo de los que toca ese polo
        while s > deg and ks[s + 1] <= ks[s]:
            s -= 1
        b = [list(ps[i]) for i in range(s - deg, s + 1)]
        for r, x in enumerate(args, 1):
            for i in range(deg, r - 1, -1):
                k = s - deg + i
                w = ks[k + deg - r + 1] - ks[k]
                a = (x - ks[k]) / w if w else 0.0
                b[i] = [(1 - a) * p + a * q for p, q in zip(b[i - 1], b[i])]
        w = b[deg][3]
        if not w:
            raise ValueError("peso")
        out.append((b[deg][0] / w, b[deg][1] / w, b[deg][2] / w, w))
    return out_k, out


def _tri(lo, di, up, rhs):
    n = len(di)
    di, rhs = list(di), [list(r) for r in rhs]
    for i in range(1, n):
        k = lo[i] / di[i - 1]
        di[i] -= k * up[i - 1]
        rhs[i] = [a - k * b for a, b in zip(rhs[i], rhs[i - 1])]
    out = [None] * n
    out[-1] = [a / di[-1] for a in rhs[-1]]
    for i in range(n - 2, -1, -1):
        out[i] = [(a - up[i] * b) / di[i] for a, b in zip(rhs[i], out[i + 1])]
    return out


def _periodic(ps, h):
    """Las derivadas de una curva cerrada (Sherman–Morrison: el mismo sistema, con sus dos esquinas)."""
    n = len(h)
    lo, di, up, rhs = [], [], [], []
    for i in range(n):
        a, b = h[i - 1], h[i]
        lo.append(b), di.append(2 * (a + b)), up.append(a)
        rhs.append([3 * (b * (q - p) / a + a * (r - q) / b) for p, q, r in
                    zip(ps[i - 1 if i else n - 1], ps[i], ps[i + 1])])
    c0, c1, g = lo[0], up[-1], -di[0]
    di[0] -= g
    di[-1] -= c0 * c1 / g
    x = _tri(lo, di, up, rhs)
    z = _tri(lo, di, up, [[g if not i else c1 if i == n - 1 else 0.0] * 3 for i in range(n)])
    out = []
    f = [(x[0][k] + c0 * x[-1][k] / g) / (1 + z[0][k] + c0 * z[-1][k] / g) for k in range(3)]
    for a, b in zip(x, z):
        out.append([p - q * r for p, q, r in zip(a, f, b)])
    return out + [out[0]]


def _strings(b: bytes, end: int) -> Bits | None:
    """Desde 2007 los textos van juntos, delante de las referencias: el último bit dice si hay."""
    r = Bits(b, end - 1)
    if end < 17 or not r.B():
        return None
    end -= 17
    r.p = end
    n = r.RS()
    if n & 0x8000:
        end -= 16
        r.p = end
        n = n & 0x7FFF | r.RS() << 15
    return Bits(b, end - n, end) if 0 <= n <= end else None


# ------------------------------------------------------------------ puerta

def read(path: str, units: str | None = None, progress=None, partial: bool = False) -> tuple[dict | None, dict]:
    """Como `dxf.read`: `(croquis, informe)`, o `(None, informe)` con `needs_units` si no dice sus unidades."""
    size = os.path.getsize(path)
    if size > MAX_BYTES:
        raise DwgError("big", f"El DWG ocupa {size / 1048576:.0f} MB: el límite es {MAX_BYTES // 1048576} MB")
    with open(path, "rb") as f:
        return parse(f.read(), units, progress=progress, partial=partial)


def parse(raw: bytes, units: str | None = None, progress=None, partial: bool = False) -> tuple[dict | None, dict]:
    if units is not None and units not in D.UNIT_MM:
        raise DwgError("damaged", f"Unidad desconocida: {units}")
    dr = _Drawing(_File(raw))
    half = progress and (lambda k, n: progress(k, 2 * n))           # leer y montar, medio camino cada uno
    blocks, model, bad, paper = dr.cards(half or None)
    rest = progress and (lambda k, n: progress(n + k, 2 * n))
    code = dr.units()

    def run(scale):
        sk, rep = D.build(blocks, model, scale, rest or None, partial, skipped=bad, what="DWG", arrows=dr.arrows())
        if paper:
            rep["notes"].append(f"El DWG tiene {paper} elementos en las presentaciones (papel): solo se trae el modelo")
        if dr.slack:
            rep["notes"].append(f"{len(dr.slack)} curvas se guardaron con margen de ajuste: aquí pasan justo por sus "
                                f"puntos y pueden separarse de las de AutoCAD (margen de hasta {max(dr.slack):g} "
                                "unidades del dibujo)")
        if dr.cut or bad:
            rep["notes"].append("El archivo está dañado en parte: falta algo del dibujo. No sirve para fabricar sin "
                                "comprobarlo")
        rep["version"] = dr.v
        rep["styles"] = dr.styles
        return sk, rep
    return D.with_units(code, units, run, "DWG")

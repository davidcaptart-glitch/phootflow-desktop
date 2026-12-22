"""¿Está completo este archivo? Para no tocar una foto que aún se está escribiendo ni dar por buena una rota (sin Qt).

`check(ruta)` lee el archivo entero una vez (así también se sabe que se puede leer) y mira su estructura:

- JPEG: que después de la imagen llegue su marca de fin.
- RAW con forma de TIFF (ARW, NEF, CR2, DNG, ORF, RW2…) y TIFF: que todos los bloques que anuncia quepan en el archivo.
- RAF, CR3, HEIC, AVIF, PNG, WebP, BMP: que el archivo llegue hasta donde dice su cabecera.
- Bloques enteros de ceros donde tendría que haber foto: es lo que deja un apagón (Windows reserva el sitio antes de
  escribirlo) y también una copia a medias que reserva el tamaño final.

Un archivo al que le falta algo es PARTIAL, no DAMAGED: puede estar llegando. Quien vigila la carpeta decide cuándo ha
esperado bastante. DAMAGED es lo que no se arregla esperando (no es una foto). Nunca escribe nada.
"""
from __future__ import annotations

import hashlib
import os
import struct
from dataclasses import dataclass

OK, PARTIAL, DAMAGED = "ok", "partial", "damaged"
ZERO_RUN = 16 * 1024        # un bloque así de ceros dentro de datos comprimidos no es foto
MAX_IFDS, MAX_EXTENTS = 64, 200_000
_TYPES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4}
_PAIRS = ((273, 279), (324, 325), (513, 514))     # (dónde empieza, cuánto ocupa): tiras, teselas, JPEG incrustado

WHY_BUSY = "Otro programa lo está escribiendo"
WHY_EMPTY = "El archivo está vacío"
WHY_ZEROS = "Tiene trozos vacíos: la escritura se cortó"
WHY_SHORT = "Le falta el final"
WHY_TYPE = "No es una foto o la cabecera está dañada"


@dataclass(frozen=True)
class Check:
    status: str
    reason: str = ""
    size: int = 0
    sha: str = ""      # SHA-256 del contenido

    @property
    def ok(self) -> bool:
        return self.status == OK


def busy(path: str) -> bool:
    """¿Lo tiene alguien abierto para escribir? (Windows). Se abre un instante permitiendo solo leer a los demás."""
    if os.name != "nt":
        return False
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                              wintypes.DWORD, wintypes.HANDLE]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k.CreateFileW(path, 0x80000000, 0x1 | 0x4, None, 3, 0, None)   # leer; compartir lectura y borrado
    if h == wintypes.HANDLE(-1).value:
        return ctypes.get_last_error() in (32, 33)                     # en uso / zona bloqueada
    k.CloseHandle(h)
    return False


def zero_block(data, start: int = 0, end: int | None = None) -> bool:
    """¿Hay un bloque alineado de `ZERO_RUN` bytes a cero en data[start:end]?"""
    import numpy as np
    end = len(data) if end is None else min(end, len(data))
    n = (end - start) // ZERO_RUN
    if n <= 0:
        return False
    a = np.frombuffer(data, np.uint8, n * ZERO_RUN, start).reshape(n, ZERO_RUN)
    return bool((a.max(axis=1) == 0).any())


def _jpeg(b: bytes) -> Check:
    p, n, pixels = 2, len(b), 0
    while True:                                   # cabeceras hasta el comienzo de la imagen
        while p < n and b[p] == 0xFF and p + 1 < n and b[p + 1] == 0xFF:
            p += 1
        if p + 4 > n:
            return Check(PARTIAL, WHY_SHORT)
        if b[p] != 0xFF:
            return Check(PARTIAL, WHY_ZEROS if b[p] == 0 else WHY_TYPE)
        m, size = b[p + 1], struct.unpack_from(">H", b, p + 2)[0]
        if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC) and p + 9 <= n:
            pixels = struct.unpack_from(">H", b, p + 5)[0] * struct.unpack_from(">H", b, p + 7)[0]
        p += 2 + size
        if m == 0xDA:
            break
    fin = b.find(b"\xff\xd9", p)                  # dentro de la imagen, FF siempre va seguido de 00 o RSTn
    if fin < 0:
        return Check(PARTIAL, WHY_ZEROS if zero_block(b, p) else WHY_SHORT)
    # una imagen lisa comprime en ceros de verdad: solo se sospecha si el archivo pesa lo que una foto
    if pixels and (fin - p) > 0.08 * pixels and zero_block(b, p, fin):
        return Check(PARTIAL, WHY_ZEROS)
    return Check(OK)


def _tiff(b: bytes, raw: bool) -> Check:
    e, n = ("<" if b[:2] == b"II" else ">"), len(b)
    if struct.unpack_from(e + "H", b, 2)[0] == 43:                 # BigTIFF: que lo diga quien lo lea
        return Check(OK)
    seen, todo, extents = set(), [struct.unpack_from(e + "I", b, 4)[0]], []
    while todo and len(seen) < MAX_IFDS:
        off = todo.pop(0)
        if off in seen or off == 0:
            continue
        seen.add(off)
        if off + 2 > n:
            return Check(PARTIAL, WHY_SHORT)
        cnt = struct.unpack_from(e + "H", b, off)[0]
        if off + 2 + 12 * cnt > n:
            return Check(PARTIAL, WHY_SHORT)
        if not cnt:
            return Check(PARTIAL, WHY_ZEROS)
        tags = {}
        for i in range(cnt):
            tag, typ, c = struct.unpack_from(e + "HHI", b, off + 2 + 12 * i)
            if tag not in (273, 279, 324, 325, 513, 514, 330) or typ not in (3, 4, 13) or c > MAX_EXTENTS:
                continue
            size = _TYPES[typ] * c
            pos = struct.unpack_from(e + "I", b, off + 10 + 12 * i)[0] if size > 4 else off + 10 + 12 * i
            if pos + size > n:
                return Check(PARTIAL, WHY_SHORT)
            tags[tag] = struct.unpack_from(f"{e}{c}{'H' if typ == 3 else 'I'}", b, pos)
        todo += list(tags.get(330, ()))
        for a, k in _PAIRS:
            extents += list(zip(tags.get(a, ()), tags.get(k, ())))
        end = off + 2 + 12 * cnt
        if end + 4 <= n:
            todo.append(struct.unpack_from(e + "I", b, end)[0])
    if not seen:
        return Check(PARTIAL, WHY_ZEROS)
    if any(o + s > n for o, s in extents if 0 < s < 0xFFFFFFFF):
        return Check(PARTIAL, WHY_SHORT)
    if raw and extents and zero_block(b, min(o for o, _ in extents), max(o + s for o, s in extents)):
        return Check(PARTIAL, WHY_ZEROS)
    return Check(OK)


def _raf(b: bytes) -> Check:
    if len(b) < 108:
        return Check(PARTIAL, WHY_SHORT)
    parts = [struct.unpack_from(">II", b, p) for p in (84, 92, 100)]
    if any(o + s > len(b) for o, s in parts):
        return Check(PARTIAL, WHY_SHORT)
    o, s = parts[2]
    return Check(PARTIAL, WHY_ZEROS) if s and zero_block(b, o, o + s) else Check(OK)


def _boxes(b: bytes) -> Check:
    """CR3, HEIC y AVIF: una fila de cajas con su tamaño."""
    p, n, media = 0, len(b), False
    while p < n:
        if p + 8 > n:
            return Check(PARTIAL, WHY_SHORT)
        size, kind = struct.unpack_from(">I", b, p)[0], b[p + 4:p + 8]
        if size == 1 and p + 16 <= n:
            size = struct.unpack_from(">Q", b, p + 8)[0]
        elif size == 0 and kind != b"\0\0\0\0":
            size = n - p                             # hasta el final del archivo
        if size < 8:
            return Check(PARTIAL, WHY_ZEROS)
        if p + size > n:
            return Check(PARTIAL, WHY_SHORT)
        if kind == b"mdat":
            media = True
            if zero_block(b, p, p + size):
                return Check(PARTIAL, WHY_ZEROS)
        p += size
    return Check(OK) if media else Check(PARTIAL, WHY_SHORT)


def _structure(b: bytes, raw: bool) -> Check:
    head = b[:16]
    if not any(head):
        return Check(PARTIAL, WHY_ZEROS)
    if len(b) < 16:
        return Check(PARTIAL, WHY_SHORT)
    if head[:2] == b"\xff\xd8":
        return _jpeg(b)
    if head[:2] in (b"II", b"MM"):
        return _tiff(b, raw)
    if head[:8] == b"FUJIFILM":
        return _raf(b)
    if head[4:8] == b"ftyp":
        return _boxes(b)
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return Check(OK) if b.rfind(b"IEND", -4096 if len(b) > 4096 else 0) > 0 else Check(PARTIAL, WHY_SHORT)
    if head[:4] == b"RIFF":
        return Check(OK) if struct.unpack_from("<I", b, 4)[0] + 8 <= len(b) else Check(PARTIAL, WHY_SHORT)
    if head[:2] == b"BM":
        return Check(OK) if struct.unpack_from("<I", b, 2)[0] <= len(b) else Check(PARTIAL, WHY_SHORT)
    # RAW con cabecera propia que no se conoce (Sigma, Minolta, Leaf…): lo dirá el análisis, salvo los ceros
    if raw:
        return Check(PARTIAL, WHY_ZEROS) if zero_block(b) else Check(OK)
    return Check(DAMAGED, WHY_TYPE)


def check(path: str) -> Check:
    """Estado del archivo. OSError si no se puede ni leer (carpeta de red caída, permisos): no es culpa de la foto."""
    import engine as E
    if busy(path):
        return Check(PARTIAL, WHY_BUSY)
    with open(path, "rb") as f:
        b = f.read()
    if not b:
        return Check(PARTIAL, WHY_EMPTY)
    c = _structure(b, os.path.splitext(path)[1].lower() in E.RAW_EXT)
    return Check(c.status, c.reason, len(b), hashlib.sha256(b).hexdigest())


def good_jpeg(path: str) -> bool:
    """Comprobación rápida de un JPG hecho por nosotros (principio y fin): tras un apagón puede estar a ceros."""
    try:
        with open(path, "rb") as f:
            if f.read(3) != b"\xff\xd8\xff":
                return False
            f.seek(-2, os.SEEK_END)
            return f.read(2) == b"\xff\xd9"
    except OSError:
        return False

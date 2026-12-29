"""El contenedor de un `.sldprt`: sacar los flujos con la forma (Parasolid XT).

El archivo es una fila de fichas al estilo ZIP: firma, CRC-32, tamaño comprimido y sin comprimir, largo del nombre, nombre y
los datos en deflate. Dentro de las que llevan la forma hay una cabecera corta y otro bloque zlib, que es el flujo XT.
Se reconocen por su contenido; los nombres de las fichas no se miran.

Los antiguos (antes de 2015, más o menos) guardan los mismos flujos en un archivo compuesto de Microsoft (`cfb`). Aprendido de
`physcomp-solidworks` (BSD de 3 cláusulas) y de la especificación pública del contenedor.
"""
from __future__ import annotations

import struct
import zlib

from . import cfb
from .errors import CadError

MARK = b"\x14\x00\x06\x00\x08\x00"      # versión, banderas y método, como en un ZIP
HEAD = struct.Struct("<4xIIII")         # hora; CRC-32, comprimido, sin comprimir, largo del nombre
XT = b"PS\x00\x00"
MAX_FILE = 400_000_000
MAX_STREAM = 300_000_000                # cada flujo, ya descomprimido
MAX_TOTAL = 800_000_000                 # todo lo descomprimido de un archivo: contra una «bomba»
MAX_RECORDS = 20_000
MAX_NAME = 1024


class Budget:
    """Lo que queda por descomprimir de este archivo."""

    def __init__(self, total: int = MAX_TOTAL):
        self.left = total

    def inflate(self, data: bytes, wbits: int, limit: int = MAX_STREAM) -> bytes | None:
        """Lo descomprimido, o None si no es un flujo válido y entero o pasa de `limit` (lo que su ficha dice que ocupa: no era una
        ficha). Pasarse del tope del archivo es un error, no un recorte."""
        most, limit = min(MAX_STREAM, self.left), min(limit, MAX_STREAM, self.left)
        d = zlib.decompressobj(wbits)
        try:
            out = d.decompress(data, limit + 1)
        except zlib.error:
            return None
        if len(out) > limit:
            if limit < most:
                return None
            raise CadError("too_big", "descomprimido ocupa demasiado")
        if not d.eof:
            return None
        self.left -= len(out)
        return out


def records(b: bytes, budget: Budget):
    """(posición, contenido) de cada ficha cuyo tamaño y CRC cuadran."""
    i = n = 0
    while (i := b.find(MARK, i)) >= 0:
        at, p = i, i + len(MARK)
        i += len(MARK)
        if p + HEAD.size > len(b):
            return
        crc, packed, size, name = HEAD.unpack_from(b, p)
        p += HEAD.size + name
        if not packed or not size or name > MAX_NAME or p + packed > len(b):
            continue                    # la tabla del final repite las fichas sin sus datos
        if size > MAX_STREAM:
            raise CadError("too_big", "un bloque del archivo")
        n += 1
        if n > MAX_RECORDS:
            raise CadError("too_big", "demasiados bloques")
        out = budget.inflate(b[p:p + packed], -15, size)
        if out is None or len(out) != size or zlib.crc32(out) != crc:
            continue
        yield at, out
        i = p + packed


def xt_streams(b: bytes) -> list[bytes]:
    """Los flujos XT del archivo, sin repetidos y en su orden."""
    if len(b) > MAX_FILE:
        raise CadError("too_big")
    budget, out, seen, some = Budget(), [], set(), False
    old = b.startswith(cfb.MAGIC)
    for name, data in cfb.streams(b) if old else records(b, budget):
        if old and "Ghost" in name:         # copia auxiliar, no la pieza
            continue
        some = some or not old or name.startswith("Config-")
        for z in _inner(data, budget):
            if z not in seen:
                seen.add(z)
                out.append(z)
    if not some:
        raise CadError("not_sldprt")
    return out


def _inner(data: bytes, budget: Budget):
    """Los bloques zlib de una ficha que empiezan como un flujo XT."""
    i = 0
    while (i := data.find(b"\x78", i)) >= 0:
        if data[i + 1:i + 2] in (b"\x01", b"\x5e", b"\x9c", b"\xda"):
            d = zlib.decompressobj()
            try:
                head = d.decompress(data[i:i + 256], len(XT))
            except zlib.error:
                head = b""
            if head == XT:
                x = budget.inflate(data[i:], 15)
                if x is None:
                    raise CadError("damaged", "la forma está cortada")
                d = zlib.decompressobj()
                d.decompress(data[i:])
                i = len(data) - len(d.unused_data)
                more = [x]                      # uno grande va en trozos: detrás de cada uno, (tamaño, comprimido) y el siguiente
                while i + 8 < len(data):
                    size, packed = struct.unpack_from("<II", data, i)
                    if not 0 < packed <= len(data) - i - 8 or not 0 < size <= MAX_STREAM or data[i + 8] != 0x78:
                        break
                    x = budget.inflate(data[i + 8:i + 8 + packed], 15, size)
                    if x is None or len(x) != size:
                        break
                    more.append(x)
                    i += 8 + packed
                yield b"".join(more)
                continue
        i += 1

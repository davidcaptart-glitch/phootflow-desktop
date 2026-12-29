"""El «archivo compuesto» de Microsoft ([MS-CFB], especificación pública): un disco pequeño dentro de un archivo, con sus flujos con nombre.

Lo usan los `.sldprt` antiguos y otros programas de CAD. Solo lee; una cadena que da vueltas o se sale del archivo es un archivo dañado.
"""
from __future__ import annotations

import struct

from .errors import CadError

MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
END = 0xFFFFFFFA                        # de aquí en adelante no son sectores, son marcas
MAX_STREAMS = 100_000


def streams(b: bytes):
    """(nombre, contenido) de cada flujo, en el orden del directorio. El contenido se saca al pedirlo."""
    if not b.startswith(MAGIC) or len(b) < 1024:
        raise CadError("damaged", "contenedor")
    s, m = struct.unpack_from("<HH", b, 30)
    if s not in (9, 12) or m != 6:
        raise CadError("damaged", "contenedor")
    size, small = 1 << s, 1 << m
    root, _, cut, mini_fat, _, more = struct.unpack_from("<6I", b, 48)
    count = (len(b) + size - 1) // size - 1

    def sector(i: int) -> bytes:
        if i >= count:
            raise CadError("damaged", "contenedor cortado")
        return b[(i + 1) * size:(i + 2) * size]

    def ints(q: bytes) -> list[int]:
        return list(struct.unpack(f"<{len(q) // 4}I", q[:len(q) // 4 * 4]))
    table, turns = ints(b[76:512]), 0
    while more < END:
        turns += 1
        q = ints(sector(more))
        if turns > count or not q:
            raise CadError("damaged", "contenedor")
        table += q[:-1]
        more = q[-1]
    used = [i for i in table if i < END]
    if len(used) > count or len(set(used)) != len(used):
        raise CadError("damaged", "contenedor")
    fat = [x for i in used for x in ints(sector(i))]

    def chain(i: int, links: list[int], get) -> bytes:
        out, left = [], len(links)
        while i < END:
            left -= 1
            if left < 0 or i >= len(links):
                raise CadError("damaged", "contenedor")
            out.append(get(i))
            i = links[i]
        return b"".join(out)
    folder = chain(root, fat, sector)
    rows = [folder[k:k + 128] for k in range(0, len(folder) - 127, 128)]
    if not rows or len(rows) > MAX_STREAMS:
        raise CadError("damaged" if not rows else "too_big", "contenedor")
    small_fat = ints(chain(mini_fat, fat, sector))
    mini = chain(struct.unpack_from("<I", rows[0], 116)[0], fat, sector)
    spent = 0
    for e in rows[1:]:
        if e[66] != 2:
            continue
        first, n = struct.unpack_from("<II", e, 116)
        spent += n
        if spent > 2 * len(b):                          # dos flujos no comparten sitio: aquí mienten los tamaños
            raise CadError("damaged", "contenedor")
        name = e[:max(0, min(64, struct.unpack_from("<H", e, 64)[0]) - 2)].decode("utf-16-le", "replace")
        if not n:
            data = b""
        elif n >= cut:
            data = chain(first, fat, sector)[:n]
        else:
            data = chain(first, small_fat, lambda i: mini[i * small:(i + 1) * small])[:n]
        if len(data) != n:
            raise CadError("damaged", "contenedor cortado")
        yield name, data

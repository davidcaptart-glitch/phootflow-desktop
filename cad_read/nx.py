"""El contenedor de un `.prt` de NX: sacar los flujos con la forma (Parasolid XT).

El archivo empieza por `SPLMSSTR` y lleva un índice a la vista: largo del nombre, nombre, dónde empieza y cuánto ocupa. La pieza está en
`/Root/UG_PART/UG_PART`, con sus flujos XT comprimidos dentro, como en SolidWorks. Aprendido de los modelos de ensayo del NIST (dominio
público).
"""
from __future__ import annotations

import struct

from .errors import CadError
from .sldprt import MAX_FILE, Budget, inner

MAGIC = b"SPLMSSTR"
CREO = b"#UGC:"                         # la otra casa que usa `.prt`
PART = b"/Root/UG_PART/UG_PART"
ENTRY = struct.pack("<I", len(PART)) + PART
PLACES = b"/Root/part/arrangements"          # dónde va cada pieza: solo lo llevan los conjuntos, que en NX también son `.prt`


def xt_streams(b: bytes) -> list[bytes]:
    """Los flujos XT de la pieza, sin repetidos y en su orden."""
    if len(b) > MAX_FILE:
        raise CadError("too_big")
    if b.startswith(CREO):
        raise CadError("no_reader", "Creo")
    if not b.startswith(MAGIC):
        raise CadError("not_nx")
    budget, out, i, some = Budget(), [], 0, False
    while (i := b.find(ENTRY, i)) >= 0:
        i += len(ENTRY)
        if i + 16 > len(b):
            break
        at, size = struct.unpack_from("<QQ", b, i)
        if at + size > len(b):
            raise CadError("damaged", "el archivo está cortado")
        some = True
        out += [z for z in inner(b[at:at + size], budget)]
    if not out and PLACES in b:
        raise CadError("assembly")
    if not some:
        raise CadError("no_shape")
    return list(dict.fromkeys(out))

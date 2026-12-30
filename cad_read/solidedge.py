"""El contenedor de un `.par` o `.psm` de Solid Edge: un archivo compuesto de Microsoft (`cfb`) con la pieza guardada tal cual en
Parasolid binario, en el flujo `STREAM0.X_B`. En `SKETCH.P_B` van sus bocetos, que no son la pieza. Aprendido de dos colecciones con
licencia MIT.
"""
from __future__ import annotations

import re

from . import cfb
from .errors import CadError
from .sldprt import MAX_FILE

PARTS = ("PSMroots", "PartsLiteData")   # los flujos que delatan a Solid Edge: un Word o un Inventor también son archivos compuestos
SHAPE = re.compile(r"STREAM(\d+)\.X_B", re.I)


def xt_streams(b: bytes) -> list[bytes]:
    """Los flujos XT de la pieza, sin repetidos y por su número."""
    if len(b) > MAX_FILE:
        raise CadError("too_big")
    if not b.startswith(cfb.MAGIC):
        raise CadError("not_solidedge")
    ours, out = False, []
    for name, data in cfb.streams(b):
        ours = ours or name in PARTS
        if m := SHAPE.fullmatch(name):
            out.append((int(m[1]), data))
    if not ours or not out:             # de Solid Edge, pero con la forma guardada de otra manera: se dice qué hacer
        raise CadError("not_solidedge")
    return list(dict.fromkeys(d for _, d in sorted(out) if d))

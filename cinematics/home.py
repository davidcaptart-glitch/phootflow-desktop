"""En qué espacio se abre un `.pfcinema` (sin Qt). CINEMATICS y ENGINEERING comparten proyecto y almacén: la misma escena, uno la rueda y el otro la ensaya.

`doc["home"]` = el espacio donde se creó. Los de antes no lo llevan: con un mecanismo, son de ENGINEERING; si no, de CINEMATICS. Cada espacio puede abrir
también los del otro: el archivo es el mismo y lo que uno no enseña se queda como estaba."""
from __future__ import annotations

import json
import os

SPACES = {"cinematics": "ws:cinematics", "engineering": "ws:engineering"}


def of(doc: dict) -> str:
    h = doc.get("home")
    return h if h in SPACES else "engineering" if doc.get("mechs") else "cinematics"


def space_of(path: str) -> str:
    """El id del espacio de un archivo; CINEMATICS si no se puede leer (él dice qué le pasa)."""
    try:
        if os.path.getsize(path) < 200_000_000:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
            return of(d) if isinstance(d, dict) else "cinematics"
    except (OSError, ValueError, RecursionError):
        pass
    return "cinematics"

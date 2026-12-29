"""El logo de PhootFlow según el aspecto (D-529): de noche, el de siempre; de día, el del contorno casi negro, que se lee sobre claro.

La única puerta: nadie pide `mark.png` ni `wordmark.png` por su cuenta. Los de día los hace `tools/crear_logo_dia.py`. El icono de Windows no cambia."""
from __future__ import annotations

import theme as T


def mark() -> str:
    """La ruta de la P."""
    return _asset("mark.png")


def wordmark() -> str:
    """La ruta del nombre escrito."""
    return _asset("wordmark.png")


def _asset(name: str) -> str:
    import engine as E
    return E.asset(name if T.THEME["id"] == T.NIGHT else name.replace(".png", "_dia.png"))

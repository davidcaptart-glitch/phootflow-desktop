"""El único error que sale de este paquete: un `code` para el programa y una frase para la persona."""
from __future__ import annotations

import functools

WORDS = {
    "too_big": "El archivo es demasiado grande para abrirlo.",
    "not_sldprt": "Esto no es una pieza de SolidWorks que sepamos leer.",
    "old_file": "Es un archivo de SolidWorks de una versión antigua, guardado de otra forma. Todavía no se puede abrir.",
    "no_shape": "El archivo no trae la forma de la pieza.",
    "damaged": "El archivo está dañado o incompleto.",
    "unknown": "La pieza usa algo que todavía no sabemos leer.",
    "no_solid": "El archivo no trae ningún sólido.",
    "engine": "El motor de sólidos no ha podido construir la pieza.",
    "mismatch": "La pieza construida no cuadra con lo que dice el archivo.",
}


class CadError(ValueError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(WORDS.get(code, code) + (f" ({detail})" if detail else ""))
        self.code, self.detail = code, detail


def untrusted(fn):
    """Lo que falle dentro por datos sin sentido es un archivo dañado, no un error del programa."""
    @functools.wraps(fn)
    def run(*a, **k):
        try:
            return fn(*a, **k)
        except CadError:
            raise
        except (KeyError, IndexError, TypeError, ValueError, AttributeError, ArithmeticError, RecursionError, MemoryError) as e:
            raise CadError("damaged", type(e).__name__) from e
    return run

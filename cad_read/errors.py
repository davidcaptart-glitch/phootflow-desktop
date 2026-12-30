"""El único error que sale de este paquete: un `code` para el programa y una frase para la persona."""
from __future__ import annotations

import contextlib
import functools
import threading

WORDS = {
    "too_big": "El archivo es demasiado grande para abrirlo.",
    "not_sldprt": "Esto no es una pieza de SolidWorks que sepamos leer.",
    "not_nx": "Esto no es una pieza de NX que sepamos leer. Si es de una versión antigua, guárdala con una más reciente o expórtala a STEP.",
    "not_inventor": "Esto no es una pieza de Inventor que sepamos leer.",
    "not_solidedge": "Esto no es una pieza de Solid Edge que sepamos leer. Si es de una versión antigua, guárdala con una más reciente o expórtala a STEP.",
    "no_shape": "El archivo no trae la forma de la pieza.",
    "damaged": "El archivo está dañado o incompleto.",
    "unknown": "La pieza usa algo que todavía no sabemos leer.",
    "no_solid": "El archivo no trae ningún sólido.",
    "engine": "El motor de sólidos no ha podido construir la pieza.",
    "mismatch": "La pieza construida no cuadra con lo que dice el archivo.",
    # conversor
    "unknown_program": "No conozco ese programa.",
    "no_reader": "PhootFlow todavía no sabe abrir archivos de este programa.",
    "read_off": "Abrir archivos de este programa está apagado.",
    "no_writer": "PhootFlow no escribe archivos de este programa. Puedes guardarlo en STEP, IGES o STL.",
    "write_off": "Escribir archivos de este programa está apagado.",
    "no_version": "Esa versión no se sabe escribir.",
    "not_proven": "Escribir este formato aún no se ha probado en otro programa: sigue apagado.",
    "waiting": "Escribir para este programa está hecho y probado, pero sigue apagado.",
    "bad_format": "Solo se puede guardar en STEP (.step, .stp), IGES (.igs, .iges) o STL (.stl).",
    "bad_quality": "Esa precisión no existe.",
    "bad_source": "Este archivo no es de ninguno de los programas que conocemos.",
    "assembly": "Es un ensamblaje. Por ahora solo se convierten piezas sueltas.",
    "configs": "El archivo trae varias configuraciones con formas distintas. Elige cuál quieres.",
    "no_config": "Esa configuración no está en el archivo.",
    "not_sound": "Lo que hemos leído no es un sólido correcto, así que no se convierte.",
    "not_same": "Lo escrito no coincide con la pieza original, así que no se entrega.",
    "exists": "Ya hay un archivo con ese nombre. No se ha tocado.",
    "no_folder": "No se encuentra la carpeta de destino.",
    "no_file": "No se puede leer el archivo de origen.",
    "cannot_write": "No se ha podido guardar el archivo.",
    "cancelled": "Cancelado.",
}


class CadError(ValueError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(WORDS.get(code, code) + (f" ({detail})" if detail else ""))
        self.code, self.detail = code, detail


_now = threading.local()


@contextlib.contextmanager
def cancelling(event):
    """Mientras dure, en este hilo `check()` lanza «Cancelado» en cuanto se pida (`event`: un `threading.Event` o None)."""
    before, _now.event = getattr(_now, "event", None), event
    try:
        yield
    finally:
        _now.event = before


def check() -> None:
    e = getattr(_now, "event", None)
    if e is not None and e.is_set():
        raise CadError("cancelled")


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

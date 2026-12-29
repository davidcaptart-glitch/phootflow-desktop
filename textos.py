"""Cómo se dicen las cosas en pantalla (sin Qt): los números con coma y los fallos del sistema en llano.

    f"{coma(12.5):.1f} mm"          → «12,5 mm»  (el formato de siempre, solo cambia el punto)
    f"No se pudo guardar: {claro(e)}" → «No se pudo guardar: no hay permiso para escribir ahí (C:\\Fotos\\a.jpg)»

Los errores que lanza PhootFlow ya vienen con su frase y salen tal cual. No usar `coma` en lo que leen otros programas
(SVG, DXF, G-code, CSV…): ahí el decimal es el punto."""
from __future__ import annotations

import errno


class coma(float):
    """Un número que al escribirse con formato lleva coma decimal."""

    def __format__(self, spec: str) -> str:
        return float.__format__(self, spec).replace(".", ",")


_ERRNO = {
    errno.EACCES: "no hay permiso, o el archivo está abierto en otro programa",
    errno.EPERM: "no hay permiso para hacerlo",
    errno.ENOENT: "no se encuentra el archivo o la carpeta",
    errno.ENOSPC: "el disco está lleno",
    errno.EROFS: "ese disco es de solo lectura",
    errno.EEXIST: "ya existe uno con ese nombre",
    errno.EIO: "el disco no responde bien",
    errno.EBUSY: "está en uso en otro programa",
    errno.ENAMETOOLONG: "el nombre o la ruta es demasiado larga",
    errno.EINVAL: "el nombre o la ruta no es válida",
    errno.ENOTDIR: "la carpeta no es válida",
    errno.EISDIR: "es una carpeta, no un archivo",
    errno.ETIMEDOUT: "ha tardado demasiado en responder",
    errno.ECONNREFUSED: "no hay conexión",
    errno.ECONNRESET: "se ha cortado la conexión",
}
_WIN = {32: "está abierto en otro programa", 33: "está abierto en otro programa", 39: "el disco está lleno",
        112: "el disco está lleno", 21: "ese disco no está disponible", 53: "no se encuentra ese disco de red",
        64: "se ha cortado la conexión con ese disco", 1117: "el disco no responde bien"}


def cuantos(n: int, uno: str, varios: str) -> str:
    """«1 foto», «3 fotos»: nunca «foto(s)»."""
    return f"{n} {uno if n == 1 else varios}"


def claro(e: BaseException) -> str:
    """El motivo de un fallo para enseñarlo a la persona."""
    import json
    import urllib.error
    import xml.etree.ElementTree as ET
    import zipfile
    if isinstance(e, (ET.ParseError, json.JSONDecodeError, UnicodeDecodeError, zipfile.BadZipFile, EOFError)):
        return "el archivo está dañado o no es lo que parece"
    if isinstance(e, MemoryError):
        return "no hay memoria suficiente; cierra otros programas y vuelve a probar"
    if isinstance(e, urllib.error.HTTPError):
        return f"la página ha respondido con un error ({e.code})"
    if isinstance(e, urllib.error.URLError):
        return "no hay conexión a internet"
    if isinstance(e, TimeoutError) and not (e.errno or 0):
        return "ha tardado demasiado en responder"
    if isinstance(e, OSError) and e.errno:
        why = _WIN.get(getattr(e, "winerror", None) or 0) or _ERRNO.get(e.errno)
        if why:
            return f"{why} ({e.filename})" if e.filename else why
        return str(e)
    if isinstance(e, (KeyError, IndexError, TypeError, AttributeError, AssertionError, NameError)):
        return f"ha fallado algo dentro de PhootFlow ({type(e).__name__})"
    if type(e).__module__.split(".")[0] == "cv2":
        return "no se ha podido leer o preparar la imagen"
    return str(e) or f"ha fallado algo dentro de PhootFlow ({type(e).__name__})"

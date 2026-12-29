"""La Papelera del sistema (la de reciclaje de Windows, la del Mac), para todo PhootFlow (sin Qt).

Lo que crea el usuario (diseños, perfiles, pinceles, presets, estilos, tutoriales, recetas, fuentes…) nunca se borra
del todo al pedir «Eliminar»: va a la Papelera y se puede restaurar. Lo que debe desaparecer de verdad (datos de caras,
escaneos del cuerpo, secretos, cachés, autoguardados, «Borrar las descartadas») sigue con su borrado propio.

Lo que está en la carpeta temporal del sistema no es del usuario (copias de trabajo, pruebas): se borra sin pasar por
la Papelera, para no llenarla."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile


def send_to_trash(paths: list[str]) -> None:
    """Manda archivos o carpetas a la Papelera (se pueden restaurar). Sin Papelera: error,
    nunca borrado directo."""
    if not paths:
        return
    if sys.platform == "darwin":
        return _mac(paths)
    if os.name != "nt":
        raise OSError("La Papelera solo está disponible en Windows y en Mac")
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", ctypes.c_uint), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]

    FO_DELETE, FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO = 3, 0x4, 0x10, 0x40
    FOF_NOERRORUI, FOF_WANTNUKEWARNING = 0x400, 0x4000  # avisa en vez de borrar del todo si no cabe en la Papelera
    op = SHFILEOPSTRUCTW(wFunc=FO_DELETE, pFrom="\0".join(os.path.abspath(p) for p in paths) + "\0\0",
                         fFlags=FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI | FOF_WANTNUKEWARNING)
    rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if rc or op.fAnyOperationsAborted:
        raise OSError(f"No se pudieron mandar a la Papelera (código {rc})")


def _mac(paths: list[str]) -> None:
    """La Papelera del Mac, por Qt (que ya va con PhootFlow; solo se carga aquí). Sin probar en ninguno."""
    from PySide6.QtCore import QFile
    for p in paths:
        got = QFile.moveToTrash(os.path.abspath(p))
        if not (got[0] if isinstance(got, tuple) else got):
            raise OSError(f"No se ha podido mandar a la Papelera: {os.path.basename(p)}")


def _in_temp(p: str) -> bool:
    try:
        tmp = os.path.normcase(os.path.realpath(tempfile.gettempdir()))
        return os.path.commonpath([tmp, os.path.normcase(os.path.realpath(p))]) == tmp
    except (ValueError, OSError):
        return False


def remove(*paths: str, missing_ok: bool = False) -> None:
    """«Eliminar» de lo que creó el usuario: a la Papelera. Un archivo que ya no está es un error, salvo `missing_ok`
    (como `os.remove`). Lo de la carpeta temporal se borra sin más."""
    todo = []
    for p in paths:
        if not os.path.lexists(p):
            if missing_ok:
                continue
            raise FileNotFoundError(p)
        if _in_temp(p):
            shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) and not os.path.islink(p) else os.remove(p)
        else:
            todo.append(p)
    send_to_trash(todo)

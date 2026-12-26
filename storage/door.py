"""La puerta común para leer y escribir lo privado (D-449; sin Qt). Un solo sitio donde se cifrará después.

Con el cifrado apagado (`storage.vault.ENABLED = False`, como hoy) **no hace nada**: `open` es el `open` de siempre,
`connect` es `sqlite3.connect` y `read_bytes`/`write_bytes` leen y escriben los mismos bytes. Cuesta lo mismo: una
comprobación de un booleano.

Encendido, y solo dentro de una carpeta de datos ya cifrada (la que tiene `cifrado.json`, `storage.vault_convert`):
- `open` y `read_bytes` descifran en memoria; al escribir se cifra al cerrar, de una vez y sin dejar nada a medias.
  Los modos con «+» (leer y escribir a la vez) no se admiten.
- `connect` abre con SQLCipher, con la clave de esa base (la misma que usó la conversión). `Row(conn)` es la fábrica
  de filas que vale para esa conexión.
- Con la llave cerrada, `Locked`.
Fuera de una carpeta cifrada (fotos, entregas, lo de otros programas), todo como siempre.
"""
from __future__ import annotations

import builtins
import io
import os
import sqlite3

from storage import vault as V

MARK = "cifrado.json"
_roots: dict[str, str | None] = {}


def encrypted_root(path: str) -> str | None:
    """La carpeta cifrada que contiene `path` (la del `cifrado.json` más cercano hacia arriba), o None."""
    d = os.path.dirname(os.path.abspath(path))
    seen = []
    while True:
        k = os.path.normcase(d)
        if k in _roots:
            r = _roots[k]
            break
        seen.append(k)
        if os.path.isfile(os.path.join(d, MARK)):
            r = d
            break
        up = os.path.dirname(d)
        if up == d:
            r = None
            break
        d = up
    for k in seen:
        _roots[k] = r
    return r


def forget() -> None:
    """Olvida lo averiguado (tras cifrar o descifrar una carpeta)."""
    _roots.clear()


def _target(path) -> tuple[str, str] | None:
    """(carpeta cifrada, ruta relativa con «/») si `path` hay que cifrarlo; None = como siempre."""
    if not V.ENABLED or not isinstance(path, (str, os.PathLike)):
        return None
    root = encrypted_root(os.fspath(path))
    if root is None:
        return None
    rel = os.path.relpath(os.path.abspath(os.fspath(path)), root).replace(os.sep, "/")
    from storage import vault_convert as VC
    first = rel.split("/", 1)[0]
    if rel in VC.SKIP or first in VC.SKIP:
        return None
    return root, rel


# ------------------------------------------------------------------ archivos
def open(path, mode: str = "r", *args, **kw):  # noqa: A001 - mismo nombre que el de siempre, a propósito
    t = _target(path)
    if t is None:
        return builtins.open(path, mode, *args, **kw)
    if "+" in mode:
        raise ValueError("La puerta cifrada no abre para leer y escribir a la vez")
    vault = V.of(t[0])
    text = "b" not in mode
    enc = kw.get("encoding") or (args[1] if len(args) > 1 else None) or "utf-8"
    if "r" in mode:
        raw = vault.decrypt_bytes(builtins.open(path, "rb").read()) if os.path.exists(path) else None
        if raw is None:
            raise FileNotFoundError(path)
        return io.TextIOWrapper(io.BytesIO(raw), encoding=enc, newline=kw.get("newline")) if text else io.BytesIO(raw)
    start = b""
    if "a" in mode and os.path.exists(path):
        start = vault.decrypt_bytes(builtins.open(path, "rb").read())
    if "x" in mode and os.path.exists(path):
        raise FileExistsError(path)
    w = _Writer(path, vault, start)
    return io.TextIOWrapper(w, encoding=enc, newline=kw.get("newline"), write_through=True) if text else w


class _Writer(io.BytesIO):
    """Guarda en memoria y al cerrar escribe cifrado de una vez (archivo temporal + os.replace)."""

    def __init__(self, path, vault, start: bytes):
        super().__init__()
        self._path, self._vault = path, vault
        if start:
            self.write(start)

    def writable(self):
        return True

    def close(self):
        if not self.closed:
            data = self.getvalue()
            tmp = os.fspath(self._path) + ".pfv-tmp"
            try:
                with builtins.open(tmp, "wb") as f:
                    f.write(self._vault.encrypt_bytes(data))
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, self._path)
            except BaseException:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                raise
        super().close()


def read_bytes(path) -> bytes:
    with open(path, "rb") as f:
        return f.read()


def write_bytes(path, data: bytes) -> None:
    with open(path, "wb") as f:
        f.write(data)


# ------------------------------------------------------------------ bases
def connect(path, *args, **kw):
    """`sqlite3.connect` de siempre; en una carpeta cifrada, SQLCipher con su clave."""
    t = _target(path) if path != ":memory:" else None
    if t is None:
        return sqlite3.connect(path, *args, **kw)
    from storage import vault_convert as VC
    vault = V.of(t[0])
    key = VC._db_key(vault, t[1])
    from sqlcipher3 import dbapi2 as SC
    c = SC.connect(path, *args, **kw)
    c.execute("pragma cipher_log_level = NONE")
    c.execute("pragma key = \"%s\"" % key)
    return c


def Row(conn):  # noqa: N802 - como sqlite3.Row
    """La fábrica de filas por nombre que vale para `conn` (sqlite3 o SQLCipher)."""
    if isinstance(conn, sqlite3.Connection):
        return sqlite3.Row
    from sqlcipher3 import dbapi2 as SC
    return SC.Row

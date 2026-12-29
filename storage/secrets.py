"""Secretos de los proveedores (tokens OAuth) cifrados: con DPAPI en Windows, con el Llavero en Mac (sin Qt).

Decisión D-06: los tokens nunca en JSON legible. `SecretFile` guarda un dict cifrado con `CryptProtectData`
(ámbito del usuario de Windows): solo ese usuario, en este equipo, lo puede descifrar; copiar el archivo a otro PC
o a otra cuenta no sirve. Va junto a la configuración (`%APPDATA%\\PhootFlow\\…`), no en el Administrador de
credenciales: aquel es global al usuario (las pruebas lo ensuciarían) y limita a 2560 bytes.

En Mac, AES-256-GCM con una clave de 32 bytes guardada en el Llavero de la persona (`sistema.keychain_key`; sin probar en ninguno). Si el
Llavero no la da, `SecretError`: nunca se guarda sin cifrar.
"""
from __future__ import annotations

import ctypes
import json
import os
import sys
from textos import claro

ENTROPY = b"PhootFlow-storage-secret-v1"


class SecretError(RuntimeError):
    pass


if sys.platform == "win32":
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    _crypt32 = ctypes.windll.crypt32
    _kernel32 = ctypes.windll.kernel32
    CRYPTPROTECT_UI_FORBIDDEN = 0x1

    def _blob(data: bytes) -> _Blob:
        buf = ctypes.create_string_buffer(data, len(data))
        b = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        b._buf = buf                     # que no se libere antes de la llamada
        return b

    def _take(b: _Blob) -> bytes:
        try:
            return ctypes.string_at(b.pbData, b.cbData)
        finally:
            _kernel32.LocalFree(b.pbData)

    def protect(data: bytes, entropy: bytes = ENTROPY) -> bytes:
        out = _Blob()
        if not _crypt32.CryptProtectData(ctypes.byref(_blob(data)), "PhootFlow", ctypes.byref(_blob(entropy)),
                                         None, None, CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out)):
            raise SecretError(f"No se pudo cifrar (Windows {ctypes.GetLastError()})")
        return _take(out)

    def unprotect(data: bytes, entropy: bytes = ENTROPY) -> bytes:
        out = _Blob()
        if not _crypt32.CryptUnprotectData(ctypes.byref(_blob(data)), None, ctypes.byref(_blob(entropy)),
                                           None, None, CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out)):
            raise SecretError("No se puede descifrar: es de otro usuario u otro equipo, o está dañado")
        return _take(out)

    PROTECTED = True
else:                                    # Mac: cifrado con una clave que vive en el Llavero. Sin Llavero no se guarda nada en claro
    _HEAD = b"PFK1"
    _KEY: list[bytes] = []

    def _key() -> bytes:
        if not _KEY:
            import hashlib
            import sistema
            own = os.environ.get("PHOOTFLOW_AISLADO")          # las pruebas (`aislar`) no tocan el Llavero de nadie
            try:
                _KEY.append(hashlib.sha256(own.encode()).digest() if own else sistema.keychain_key("PhootFlow", "secretos"))
            except (OSError, AttributeError) as e:
                raise SecretError(f"No se puede guardar cifrado en este equipo: {claro(e)}") from None
        return _KEY[0]

    def protect(data: bytes, entropy: bytes = ENTROPY) -> bytes:
        from scan import crypt
        try:
            return _HEAD + crypt.seal(_key(), data, entropy)
        except crypt.CryptError as e:
            raise SecretError(str(e)) from None

    def unprotect(data: bytes, entropy: bytes = ENTROPY) -> bytes:
        from scan import crypt
        try:
            if data[:4] != _HEAD:
                raise crypt.CryptError
            return crypt.unseal(_key(), data[4:], entropy)
        except crypt.CryptError:
            raise SecretError("No se puede descifrar: es de otro usuario u otro equipo, o está dañado") from None

    PROTECTED = True


class SecretFile:
    """Un dict JSON cifrado en `path`. Escritura atómica; nunca deja el secreto en claro en el disco."""

    def __init__(self, path: str, entropy: bytes = ENTROPY):
        self.path = path
        self.entropy = entropy
        self.protected = PROTECTED

    def exists(self) -> bool:
        return os.path.isfile(self.path)

    def read(self) -> dict | None:
        if not self.exists():
            return None
        with open(self.path, "rb") as f:
            raw = f.read()
        try:
            return json.loads(unprotect(raw, self.entropy).decode("utf-8"))
        except (SecretError, ValueError, UnicodeDecodeError) as e:
            raise SecretError(f"El permiso guardado no se puede leer: {claro(e)}") from e

    def write(self, data: dict) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        blob = protect(json.dumps(data, separators=(",", ":")).encode("utf-8"), self.entropy)
        tmp = self.path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(blob)
        os.replace(tmp, self.path)

    def delete(self) -> None:
        if self.exists():
            os.remove(self.path)

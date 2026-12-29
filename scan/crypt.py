"""Cifrar con AES-256-GCM usando el propio Windows (CNG, sin librerías aparte; en Mac, `cryptography`). Lo que se cambia o se corta no se abre.

    k = new_key(); b = seal(k, datos, b"fotos/0001.jpg"); datos = unseal(k, b, b"fotos/0001.jpg")

`b` = 12 bytes de número único + cifrado + 16 de comprobación: lo mismo que hace `crypto.subtle` en el móvil. `about` va comprobado y no
cifrado: el nombre, para que un trozo no pueda hacerse pasar por otro.
"""
from __future__ import annotations

import ctypes
import os
import sys

NONCE, TAG, KEY = 12, 16, 32


class CryptError(ValueError):
    pass


def new_key() -> bytes:
    return os.urandom(KEY)


if sys.platform == "win32":
    from ctypes import wintypes as W

    _bc = ctypes.WinDLL("bcrypt")
    _H = ctypes.c_void_p

    class _Auth(ctypes.Structure):
        _fields_ = [("cbSize", W.ULONG), ("dwInfoVersion", W.ULONG), ("pbNonce", ctypes.c_char_p), ("cbNonce", W.ULONG), ("pbAuthData", ctypes.c_char_p),
                    ("cbAuthData", W.ULONG), ("pbTag", ctypes.c_void_p), ("cbTag", W.ULONG), ("pbMacContext", ctypes.c_void_p), ("cbMacContext", W.ULONG),
                    ("cbAAD", W.ULONG), ("cbData", ctypes.c_ulonglong), ("dwFlags", W.ULONG)]

    _bc.BCryptOpenAlgorithmProvider.argtypes = [ctypes.POINTER(_H), W.LPCWSTR, W.LPCWSTR, W.ULONG]
    _bc.BCryptSetProperty.argtypes = [_H, W.LPCWSTR, ctypes.c_void_p, W.ULONG, W.ULONG]
    _bc.BCryptGenerateSymmetricKey.argtypes = [_H, ctypes.POINTER(_H), ctypes.c_void_p, W.ULONG, ctypes.c_char_p, W.ULONG, W.ULONG]
    _bc.BCryptDestroyKey.argtypes = [_H]
    _bc.BCryptCloseAlgorithmProvider.argtypes = [_H, W.ULONG]
    for _f in (_bc.BCryptEncrypt, _bc.BCryptDecrypt):
        _f.argtypes = [_H, ctypes.c_char_p, W.ULONG, ctypes.POINTER(_Auth), ctypes.c_void_p, W.ULONG, ctypes.c_void_p, W.ULONG, ctypes.POINTER(W.ULONG), W.ULONG]
    for _f in (_bc.BCryptOpenAlgorithmProvider, _bc.BCryptSetProperty, _bc.BCryptGenerateSymmetricKey, _bc.BCryptEncrypt, _bc.BCryptDecrypt):
        _f.restype = ctypes.c_uint32

    def _ok(status: int) -> None:
        if status:
            raise CryptError(f"No se ha podido cifrar (Windows {status:#x}).")

    def _run(key: bytes, nonce: bytes, data: bytes, about: bytes, tag: bytes | None) -> tuple[bytes, bytes]:
        if len(key) != KEY:
            raise CryptError("La clave no vale.")
        alg, k = _H(), _H()
        _ok(_bc.BCryptOpenAlgorithmProvider(ctypes.byref(alg), "AES", None, 0))
        try:
            mode = ctypes.create_unicode_buffer("ChainingModeGCM")
            _ok(_bc.BCryptSetProperty(alg, "ChainingMode", mode, ctypes.sizeof(mode), 0))
            _ok(_bc.BCryptGenerateSymmetricKey(alg, ctypes.byref(k), None, 0, key, len(key), 0))
            t = ctypes.create_string_buffer(tag or bytes(TAG), TAG)
            a = _Auth(cbSize=ctypes.sizeof(_Auth), dwInfoVersion=1, pbNonce=nonce, cbNonce=len(nonce), pbAuthData=about or None, cbAuthData=len(about),
                      pbTag=ctypes.cast(t, ctypes.c_void_p), cbTag=TAG)
            out, n = ctypes.create_string_buffer(max(1, len(data))), W.ULONG()
            f = _bc.BCryptEncrypt if tag is None else _bc.BCryptDecrypt
            s = f(k, data, len(data), ctypes.byref(a), None, 0, out, len(data), ctypes.byref(n), 0)
            if s and tag is not None:
                raise CryptError("No se puede abrir: la clave no es la suya o el archivo está cambiado o cortado.")
            _ok(s)
            return ctypes.string_at(out, n.value), t.raw
        finally:
            if k:
                _bc.BCryptDestroyKey(k)
            _bc.BCryptCloseAlgorithmProvider(alg, 0)
else:                                        # Mac: la librería que ya usa `storage.vault`, con el mismo formato. Nunca se guarda sin cifrar en silencio
    def _run(key: bytes, nonce: bytes, data: bytes, about: bytes, tag: bytes | None) -> tuple[bytes, bytes]:
        if len(key) != KEY:
            raise CryptError("La clave no vale.")
        try:
            from cryptography.exceptions import InvalidTag
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        except ImportError:
            raise CryptError("Falta la librería para cifrar en esta instalación de PhootFlow.") from None
        if tag is None:
            out = AESGCM(key).encrypt(nonce, data, about)
            return out[:-TAG], out[-TAG:]
        try:
            return AESGCM(key).decrypt(nonce, data + tag, about), tag
        except InvalidTag:
            raise CryptError("No se puede abrir: la clave no es la suya o el archivo está cambiado o cortado.") from None


def seal(key: bytes, data: bytes, about: bytes = b"") -> bytes:
    nonce = os.urandom(NONCE)
    body, tag = _run(key, nonce, bytes(data), about, None)
    return nonce + body + tag


def unseal(key: bytes, blob: bytes, about: bytes = b"") -> bytes:
    if len(blob) < NONCE + TAG:
        raise CryptError("El archivo cifrado está cortado.")
    return _run(key, blob[:NONCE], bytes(blob[NONCE:-TAG]), about, blob[-TAG:])[0]

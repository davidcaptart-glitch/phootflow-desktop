"""Lectura de números en fotos (dorsales) para PhootFlow (sin Qt): interfaz común de proveedores.

Un proveedor recibe un recorte RGB float 0..1 (p. ej. el torso de una persona) y devuelve los números que lee:
`[(texto con solo dígitos, confianza 0..1, (x0, y0, x1, y1) normalizada en el recorte)]`. Todo local: nada sale del
equipo (`local = True` obligatorio para registrarse). Lo usa SPORTS STUDIO (`sports.bibs`); podrán usarlo Flow o
Graphics para texto en fotos.

Todavía no hay proveedor incluido: el modelo (detector de texto + reconocedor de dígitos en ONNX, descarga con
SHA-256 la primera vez, como YOLOX) espera la decisión de David (§7.7 de `docs/sports_studio_auditoria.md`). Sin
proveedor, `reader()` da None y SPORTS clasifica sin dorsales.
"""
from __future__ import annotations

import threading
from typing import Protocol

import numpy as np

Read = tuple[str, float, tuple[float, float, float, float]]


class DigitReader(Protocol):
    id: str
    name: str
    local: bool

    def available(self) -> tuple[bool, str]: ...

    def read(self, rgb01: np.ndarray) -> list[Read]: ...


_PROVIDERS: list = []
_LOCK = threading.Lock()


def register(p) -> None:
    if not getattr(p, "local", False):
        raise ValueError("Solo proveedores locales: las fotos no salen del equipo.")
    with _LOCK:
        _PROVIDERS[:] = [x for x in _PROVIDERS if x.id != p.id] + [p]


def unregister(pid: str) -> None:
    with _LOCK:
        _PROVIDERS[:] = [x for x in _PROVIDERS if x.id != pid]


def providers() -> list:
    with _LOCK:
        return list(_PROVIDERS)


def reader():
    """El primer proveedor disponible, o None."""
    for p in providers():
        try:
            if p.available()[0]:
                return p
        except Exception:
            continue
    return None


def digits(text: str) -> str:
    return "".join(c for c in str(text or "") if c.isdigit())

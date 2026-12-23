"""Lectura de números en fotos (dorsales) para PhootFlow (sin Qt): interfaz común de proveedores.

Un proveedor recibe un recorte RGB float 0..1 (p. ej. el torso de una persona) y devuelve los números que lee:
`[(texto con solo dígitos, confianza 0..1, (x0, y0, x1, y1) normalizada en el recorte)]`. Todo local: nada sale del
equipo (`local = True` obligatorio para registrarse). Lo usa SPORTS STUDIO (`sports.bibs`); podrán usarlo Flow o
Graphics para texto en fotos.

Proveedor incluido (D-333): `ai_core.ocr.ppocr` = los modelos ONNX de PP-OCRv5 mobile de RapidOCR 3.10.0 con
nuestro onnxruntime, opcional: se descarga solo al pedirlo (`ppocr.install`, ≈ 12 MB, con SHA-256). Se registra
solo, pero no está disponible hasta descargarlo: sin él, `reader()` da None y SPORTS clasifica sin dorsales.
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


_BUILTIN = {"done": False}


def _builtin() -> None:
    """Registra el lector incluido una vez (no carga nada: `available()` mira si está descargado)."""
    if _BUILTIN["done"]:
        return
    _BUILTIN["done"] = True
    try:
        from ai_core.ocr import ppocr
        with _LOCK:
            if not any(x.id == ppocr.ID for x in _PROVIDERS):
                _PROVIDERS.append(ppocr.Reader())
    except Exception:  # noqa: BLE001 — sin onnxruntime u OpenCV, sin lector
        pass


def reader():
    """El primer proveedor disponible, o None."""
    _builtin()
    for p in providers():
        try:
            if p.available()[0]:
                return p
        except Exception:
            continue
    return None


def digits(text: str) -> str:
    return "".join(c for c in str(text or "") if c.isdigit())

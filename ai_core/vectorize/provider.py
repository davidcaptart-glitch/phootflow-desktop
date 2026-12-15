"""Interfaz común de los proveedores de vectorizado.

Un proveedor recibe una imagen RGB o RGBA uint8 ya validada y devuelve el SVG **en bruto**: el motor lo sanea
siempre después (`sanitize.py`), venga de donde venga. Proveedores: «classic» (local, numpy + OpenCV). Para añadir
otro (Unlimited-SVG por HTTP, un GGUF local…) basta con implementar esta interfaz y registrarlo en el motor.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Callable, Protocol

import numpy as np

from .profiles import Profile

Progress = Callable[[float, str], None]


@dataclass
class RawResult:
    svg: str                                   # texto tal cual lo dio el proveedor
    metrics: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


class VectorProvider(Protocol):
    id: str
    name: str
    model: str
    version: str
    local: bool                                # True = nada sale del equipo

    def available(self) -> tuple[bool, str]: ...

    def supports(self, profile: Profile) -> bool: ...

    def run(self, img: np.ndarray, profile: Profile, params: dict, progress: Progress,
            cancel: threading.Event) -> RawResult: ...

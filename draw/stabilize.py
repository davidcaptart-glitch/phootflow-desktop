"""Estabilizador del trazo, común a VECTOR (pincel vectorial) y al pincel raster.

Movido de `vector_brush.Stabilizer` sin cambiar su comportamiento (`vector_brush` lo reexporta).
"""
from __future__ import annotations

import numpy as np


class Stabilizer:
    """Media móvil de los últimos puntos (posición y presión): cuanto más nivel, más tranquila sale la línea y
    más se queda atrás; `finish` recorre lo que falta hasta el último punto real (sin perder el final)."""

    def __init__(self, level: int):
        self.n = 1 + 2 * max(0, int(level))
        self.buf: list[tuple[float, float, float]] = []
        self.last = None

    def add(self, x: float, y: float, p: float) -> tuple[float, float, float]:
        self.buf.append((x, y, p))
        if len(self.buf) > self.n:
            self.buf.pop(0)
        a = np.asarray(self.buf)
        self.last = (x, y, p)
        return tuple(float(v) for v in a.mean(axis=0))

    def finish(self) -> list[tuple[float, float, float]]:
        out = []
        if self.last is None:
            return out
        for _ in range(len(self.buf) - 1):
            self.buf.pop(0)
            a = np.asarray(self.buf)
            out.append(tuple(float(v) for v in a.mean(axis=0)))
        return out

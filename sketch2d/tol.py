"""Unidades y tolerancias de sketch2d, en un solo sitio (las comparten imanes, edición, contornos y DXF).

Los nombres de unidad son los de `render3d.model_import.UNITS` (3D CORE)."""
from __future__ import annotations

import math

UNITS = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4, "ft": 304.8}   # mm por unidad
LINEAR = 1e-6          # mm: dos puntos a menos de esto son el mismo (extremos, intersecciones repetidas)
ANGULAR = 1e-9         # rad: dos direcciones a menos de esto son paralelas
SOLVE = 1e-10          # mm: precisión a la que se afinan las intersecciones y proyecciones numéricas
PX_PER_MM = 96.0 / 25.4   # VECTOR guarda px a 96 por pulgada
TAU = 2.0 * math.pi

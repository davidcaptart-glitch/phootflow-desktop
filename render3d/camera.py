"""Matemática de cámara (numpy, matrices por filas) y cámara orbital común. Sin Qt.

Movido tal cual desde `fashion_gl` (que lo vuelve a exportar): FASHION da el mismo resultado.
"""
from __future__ import annotations

import math

import numpy as np


def perspective(fov_deg: float, aspect: float, near: float, far: float) -> np.ndarray:
    f = 1.0 / math.tan(math.radians(fov_deg) / 2)
    return np.array([[f / aspect, 0, 0, 0], [0, f, 0, 0],
                     [0, 0, (far + near) / (near - far), 2 * far * near / (near - far)], [0, 0, -1, 0]], float)


def ortho(l, r, b, t, n, f) -> np.ndarray:
    return np.array([[2 / (r - l), 0, 0, -(r + l) / (r - l)], [0, 2 / (t - b), 0, -(t + b) / (t - b)],
                     [0, 0, -2 / (f - n), -(f + n) / (f - n)], [0, 0, 0, 1]], float)


def look_at(eye, target, up=(0, 1, 0)) -> np.ndarray:
    eye, target, up = (np.asarray(v, float) for v in (eye, target, up))
    f = target - eye
    f /= np.linalg.norm(f)
    s = np.cross(f, up)
    if np.linalg.norm(s) < 1e-6:
        s = np.cross(f, (0, 0, -1))
    s /= np.linalg.norm(s)
    u = np.cross(s, f)
    m = np.eye(4)
    m[0, :3], m[1, :3], m[2, :3] = s, u, -f
    m[:3, 3] = -m[:3, :3] @ eye
    return m


class Camera:
    """Cámara orbital: `yaw` 0 mira desde +Z, 90 desde +X; `pitch` positivo, desde arriba."""

    def __init__(self):
        self.target = np.zeros(3)
        self.yaw, self.pitch, self.dist, self.fov = 0.0, 4.0, 2000.0, 30.0
        self.radius = 600.0

    def eye(self) -> np.ndarray:
        y, p = math.radians(self.yaw), math.radians(self.pitch)
        return self.target + self.dist * np.array([math.cos(p) * math.sin(y), math.sin(p), math.cos(p) * math.cos(y)])

    def fit(self, bbox) -> None:
        lo, hi = (np.asarray(v, float) for v in bbox)
        self.target = (lo + hi) / 2
        self.radius = float(np.linalg.norm(hi - lo) / 2)
        self.dist = self.radius / math.sin(math.radians(self.fov) / 2) * 0.92

    def set_fov(self, fov: float) -> None:
        """Cambia la perspectiva sin cambiar el encuadre (como un dolly zoom)."""
        half = math.tan(math.radians(self.fov) / 2) * self.dist
        self.fov = max(8.0, min(70.0, fov))
        self.dist = half / math.tan(math.radians(self.fov) / 2)

    def matrices(self, aspect: float):
        view = look_at(self.eye(), self.target)
        near = max(5.0, self.dist - self.radius * 3)
        proj = perspective(self.fov, aspect, near, self.dist + self.radius * 4)
        return proj, view

    def ray(self, x: float, y: float, w: int, h: int):
        proj, view = self.matrices(w / max(h, 1))
        inv = np.linalg.inv(proj @ view)
        nx, ny = 2 * x / w - 1, 1 - 2 * y / h
        a = inv @ np.array([nx, ny, -1, 1.0])
        b = inv @ np.array([nx, ny, 1, 1.0])
        a, b = a[:3] / a[3], b[:3] / b[3]
        return a, b - a

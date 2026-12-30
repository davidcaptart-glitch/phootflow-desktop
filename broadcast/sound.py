"""Los micrófonos a la vez, sin Qt. Cada uno tiene su propio reloj y llega a golpes: `Lane.take(n)` da siempre justo lo que pide cada imagen, corrigiendo
la deriva de unas pocas muestras (no se oye). Así todos los archivos miden lo mismo y empiezan a la vez."""
from __future__ import annotations

import math
import threading

import numpy as np

from sound_core import RATE

HOLD = .08                                   # segundos guardados: lo que puede tardar un micrófono en dar lo siguiente
TOP = .89                                    # −1 dB


def db(power: float) -> float:
    return 10 * math.log10(power + 1e-9)


class Lane:
    def __init__(self, delay_ms: int = 0):
        self.lock = threading.Lock()
        self.parts: list[np.ndarray] = []
        self.n, self.rate, self.full = 0, RATE, False
        self.target = int((HOLD + delay_ms / 1000) * RATE)
        self.short = 0                       # veces que se ha quedado sin nada
        self.heard = 0                       # muestras que han llegado

    def give(self, x: np.ndarray) -> None:
        """int16 (n, canales), a la frecuencia del aparato."""
        y = x.astype(np.float32).mean(1) / 32768
        if self.rate != RATE and len(y):
            m = round(len(y) * RATE / self.rate)
            y = np.interp(np.linspace(0, len(y) - 1, m), np.arange(len(y)), y).astype(np.float32)
        with self.lock:
            self.parts.append(y)
            self.n += len(y)
            self.heard += len(y)
            while self.n > self.target + RATE:                     # algo se atascó: lo viejo se deja
                self.n -= len(self.parts.pop(0))

    def take(self, n: int) -> np.ndarray:
        with self.lock:
            if not self.full and self.n >= self.target:
                self.full = True
            if not self.full or self.n < n + 4:
                if self.full:
                    self.short += 1
                    self.full = False                              # se vuelve a llenar antes de seguir, en vez de sonar a trozos
                return np.zeros(n, np.float32)
            off = (self.n - self.target) / RATE
            use = n + max(-4, min(4, round(off * 60)))             # como mucho 4 muestras por imagen
            x = np.concatenate(self.parts)
            self.parts, self.n = [x[use:]], self.n - use
        return x[:use].copy() if use == n else np.interp(np.linspace(0, use - 1, n), np.arange(use), x[:use]).astype(np.float32)


class Mixer:
    """La mezcla en vivo: baja a quien calla (se oye menos la sala) y nunca pasa de −1 dB."""

    def __init__(self):
        self.env: dict = {}
        self.share: dict = {}
        self.top = 1.0

    def mix(self, rows: list[tuple[str, np.ndarray, float]], n: int) -> np.ndarray:
        """`rows` = [(id, sonido, ganancia en dB)] de los que no están callados. Devuelve int16 (n, 2)."""
        out = np.zeros(n, np.float32)
        for i, x, g in rows:
            p = float((x * x).mean()) * 10 ** (g / 10) + 1e-8
            e = self.env.get(i, 1e-8)
            self.env[i] = e + (.7 if p > e else .12) * (p - e)
        total = sum(self.env[i] for i, _x, _g in rows) or 1.0
        for i, x, g in rows:
            want = max(.35, math.sqrt(self.env[i] / total)) * 10 ** (g / 20)
            was = self.share.get(i, want)
            self.share[i] = was + .35 * (want - was)
            out += x * np.linspace(was, self.share[i], n, dtype=np.float32)
        peak = float(np.abs(out).max(initial=0))
        want = min(1.0, TOP / peak) if peak > 0 else 1.0
        now = want if want < self.top else min(want, self.top + .02)
        out *= np.linspace(self.top, now, n, dtype=np.float32) if want >= self.top else now
        self.top = now
        return np.repeat((np.clip(out, -1, 1) * 32767).astype("<i2")[:, None], 2, 1)

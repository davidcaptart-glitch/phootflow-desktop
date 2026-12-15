"""Del trazo a los toques: reparte toques a lo largo de las muestras con el espaciado del pincel.

Un pincel de la fase 1a es un dict con: size (diámetro máximo en px), hardness, spacing (fracción del diámetro),
opacity (tope del trazo entero), flow (tinta de cada toque), min_size / min_flow (fracción con presión 0),
ratio y angle (punta elíptica), stab (estabilizador, lo aplica quien da las muestras). Las dinámicas completas
(curvas por entrada, dispersión, inclinación) son de la fase 3.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from draw.input import Sample

DEFAULTS = {"size": 12.0, "hardness": 0.8, "spacing": 0.12, "opacity": 1.0, "flow": 1.0, "min_size": 0.2,
            "min_flow": 1.0, "ratio": 1.0, "angle": 0.0, "stab": 0}

# pinceles básicos de la fase 1 (se migran a la biblioteca en la fase 3)
BASIC = {
    "pencil": {"name": "Lápiz", "size": 4.0, "hardness": 0.9, "spacing": 0.1, "opacity": 0.9, "flow": 0.6,
               "min_size": 0.5, "min_flow": 0.15},
    "ink": {"name": "Tinta", "size": 10.0, "hardness": 0.95, "spacing": 0.08, "opacity": 1.0, "flow": 1.0,
            "min_size": 0.05, "min_flow": 1.0},
    "airbrush": {"name": "Aerógrafo", "size": 120.0, "hardness": 0.0, "spacing": 0.05, "opacity": 1.0,
                 "flow": 0.06, "min_size": 1.0, "min_flow": 0.0},
    "eraser": {"name": "Borrador", "size": 40.0, "hardness": 0.7, "spacing": 0.1, "opacity": 1.0, "flow": 1.0,
               "min_size": 0.4, "min_flow": 1.0},
}


def brush_params(brush: dict | None) -> dict:
    out = dict(DEFAULTS)
    for k in DEFAULTS:
        if brush and k in brush:
            out[k] = brush[k]
    out["size"] = max(0.5, float(out["size"]))
    out["spacing"] = min(4.0, max(0.02, float(out["spacing"])))
    return out


@dataclass
class Dab:
    x: float
    y: float
    r: float        # radio en px
    flow: float     # 0..1
    angle: float    # grados


class DabPath:
    """Recibe muestras de una en una o en grupos y devuelve los toques nuevos. El primer toque va en la primera
    muestra; los siguientes, cada `spacing × diámetro` (con el diámetro de la presión en ese punto)."""

    def __init__(self, brush: dict | None):
        self.b = brush_params(brush)
        self.last: Sample | None = None
        self.gap = 0.0      # distancia recorrida desde el último toque

    def _radius(self, p: float) -> float:
        b = self.b
        return 0.5 * b["size"] * (b["min_size"] + (1.0 - b["min_size"]) * p)

    def _flow(self, p: float) -> float:
        b = self.b
        return b["flow"] * (b["min_flow"] + (1.0 - b["min_flow"]) * p)

    def _dab(self, x, y, p) -> Dab:
        return Dab(x, y, self._radius(p), self._flow(p), float(self.b["angle"]))

    def add(self, samples) -> list[Dab]:
        out: list[Dab] = []
        for s in samples:
            if self.last is None:
                self.last = s
                if s.p > 0:
                    out.append(self._dab(s.x, s.y, s.p))
                continue
            a = self.last
            dx, dy = s.x - a.x, s.y - a.y
            seg = math.hypot(dx, dy)
            if seg < 1e-6:
                continue
            pos = 0.0
            while True:
                t0 = pos / seg
                p = a.p + (s.p - a.p) * t0
                step = max(0.5, self.b["spacing"] * 2.0 * self._radius(p))
                need = step - self.gap
                if pos + need > seg:
                    self.gap += seg - pos
                    break
                pos += need
                self.gap = 0.0
                t = pos / seg
                pp = a.p + (s.p - a.p) * t
                if pp > 0:
                    out.append(self._dab(a.x + dx * t, a.y + dy * t, pp))
            self.last = s
        return out

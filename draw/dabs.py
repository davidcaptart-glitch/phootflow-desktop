"""Del trazo a los toques: reparte toques a lo largo de las muestras con el espaciado del pincel.

El pincel es una definición de `draw.brush` (o un dict de la fase 1: size, hardness, spacing, opacity, flow,
min_size / min_flow = fracción con presión 0, ratio, angle, stab). Cada toque toma sus valores de las dinámicas
(presión, velocidad, inclinación, dirección, giro, aleatorio, desvanecer), la variación aleatoria (`jitter`), la
dispersión y el número de toques por paso. Lo aleatorio sale de un generador con semilla (`seed`): el mismo trazo
da siempre los mismos toques.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import random

from draw import brush as BR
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
    """Parámetros planos del trazo. Un dict sin `dynamics` se lee como los de la fase 1 (presión → tamaño con
    `min_size`, 0,2 si no lo trae; presión → flujo con `min_flow`)."""
    brush = brush or {}
    if brush.get("_flat"):
        return brush
    p = BR.params_of(brush)
    if not brush.get("dynamics"):
        p["dynamics"] = BR.legacy_dynamics({"min_size": DEFAULTS["min_size"], "min_flow": DEFAULTS["min_flow"],
                                            **brush})
    p["_flat"] = True
    return p


@dataclass
class Dab:
    x: float
    y: float
    r: float        # radio en px
    flow: float     # 0..1
    angle: float    # grados
    ratio: float = 1.0


class DabPath:
    """Recibe muestras de una en una o en grupos y devuelve los toques nuevos. El primer toque va en la primera
    muestra; los siguientes, cada `spacing × diámetro` (el diámetro del último toque sin lo aleatorio)."""

    def __init__(self, brush: dict | None, seed: int = 1):
        self.b = brush_params(brush)
        self.rng = random.Random(seed)
        self.last: Sample | None = None
        self.gap = 0.0      # distancia recorrida desde el último toque
        self.dist = 0.0     # recorrido total (para «desvanecer»)
        self.speed = 0.0    # px/s, suavizada
        self.dir = 0.0      # dirección del trazo en grados
        self.dyn = self.b["dynamics"]
        self.j = self.b["jitter"]

    # ---- entradas
    def _inputs(self, x, y, s: Sample) -> dict:
        return {"pressure": s.p, "speed": min(1.0, self.speed / self.b["speed_max"]),
                "tilt": min(1.0, math.hypot(s.tilt_x, s.tilt_y) / 60.0),
                "tilt_dir": (math.degrees(math.atan2(s.tilt_y, s.tilt_x)) % 360.0) / 360.0,
                "direction": (self.dir % 360.0) / 360.0, "rotation": (s.rot % 360.0) / 360.0,
                "fade": min(1.0, self.dist / self.b["fade_len"])}

    def _factors(self, inp: dict, rand: bool) -> dict:
        f = {"size": 1.0, "flow": 1.0, "ratio": 1.0, "scatter": 1.0, "angle": 0.0}
        for d in self.dyn:
            src = d["in"]
            if src == "random":
                if not rand:
                    continue
                v = self.rng.random()
            else:
                v = inp[src]
            y = d["min"] + (d["max"] - d["min"]) * BR.eval_curve(d["curve"], v)
            if d["out"] == "angle":
                f["angle"] += y
            else:
                f[d["out"]] *= y
        return f

    def _radius(self, inp: dict) -> float:
        return 0.5 * self.b["size"] * self._factors(inp, False)["size"]

    def _dabs(self, x, y, s: Sample) -> list[Dab]:
        b, j, rng = self.b, self.j, self.rng
        inp = self._inputs(x, y, s)
        out = []
        for _ in range(b["count"]):
            f = self._factors(inp, True)
            r = 0.5 * b["size"] * f["size"]
            if j["size"]:
                r *= 1.0 - j["size"] * rng.random()
            flow = b["flow"] * f["flow"]
            if j["flow"]:
                flow *= 1.0 - j["flow"] * rng.random()
            ang = b["angle"] + f["angle"]
            if j["angle"]:
                ang += j["angle"] * 360.0 * (rng.random() - 0.5)
            ratio = b["ratio"] * f["ratio"]
            if j["ratio"]:
                ratio *= 1.0 - j["ratio"] * rng.random()
            dx = dy = 0.0
            sc = b["scatter"] * f["scatter"]
            if sc > 0:
                a_, rr = rng.random() * 2 * math.pi, math.sqrt(rng.random()) * sc * 2.0 * r
                dx, dy = rr * math.cos(a_), rr * math.sin(a_)
            if r > 0.05 and flow > 0:
                out.append(Dab(x + dx, y + dy, r, min(1.0, max(0.0, flow)), ang, min(1.0, max(0.02, ratio))))
        return out

    def add(self, samples) -> list[Dab]:
        out: list[Dab] = []
        for s in samples:
            if self.last is None:
                self.last = s
                if s.p > 0:
                    out += self._dabs(s.x, s.y, s)
                continue
            a = self.last
            dx, dy = s.x - a.x, s.y - a.y
            seg = math.hypot(dx, dy)
            if seg < 1e-6:
                continue
            dt = s.t - a.t
            if dt > 1e-4:
                self.speed = 0.7 * self.speed + 0.3 * seg / dt
            self.dir = math.degrees(math.atan2(dy, dx))
            pos = 0.0
            while True:
                t0 = pos / seg
                st = _lerp(a, s, t0)
                step = max(0.5, self.b["spacing"] * 2.0 * self._radius(self._inputs(st.x, st.y, st)))
                need = step - self.gap
                if pos + need > seg:
                    self.gap += seg - pos
                    break
                pos += need
                self.gap = 0.0
                st = _lerp(a, s, pos / seg)
                self.dist = self.dist + need
                if st.p > 0:
                    out += self._dabs(st.x, st.y, st)
            self.last = s
        return out


def _lerp(a: Sample, b: Sample, t: float) -> Sample:
    return Sample(a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t, a.p + (b.p - a.p) * t,
                  a.tilt_x + (b.tilt_x - a.tilt_x) * t, a.tilt_y + (b.tilt_y - a.tilt_y) * t,
                  a.rot + (b.rot - a.rot) * t, a.t + (b.t - a.t) * t, a.eraser)

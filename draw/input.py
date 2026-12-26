"""Entrada de lápiz, ratón y táctil sin Qt ni SDK de ningún fabricante.

Todo lo que dibuja recibe `Sample`. Wacom, XP-Pen, Huion, Gaomon, Veikk o un lápiz de pantalla llegan por Windows
Ink o WinTab a través de Qt (`draw/qt_input.py`, fase 1b), que ya normaliza la presión a 0..1. Aquí no hay casos por
marca: cada dispositivo tiene un perfil (`DeviceProfile`) con lo que dice que trae, lo que de verdad llega, su curva
de presión, la presión mínima a la que empieza a pintar y qué hacen su punta trasera y sus botones.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

import numpy as np

CAPS = ("pressure", "tilt", "rotation", "tangential")
LUT_SIZE = 256
OBSERVE_MIN = 24      # muestras con lápiz antes de fiarse de lo observado
ERASER_MODES = ("tip", "button", "none")   # cómo borra: punta trasera, botón del lápiz o nada
BUTTON_ACTIONS = ("eyedropper", "eraser", "pan", "menu", "none")


@dataclass
class Sample:
    """Una muestra del dispositivo en coordenadas del lienzo. `p` es la presión ya con la curva del perfil."""
    x: float
    y: float
    p: float = 1.0
    tilt_x: float = 0.0     # grados, -60..60
    tilt_y: float = 0.0
    rot: float = 0.0        # grados, giro del lápiz sobre su eje
    t: float = 0.0          # segundos
    eraser: bool = False    # punta trasera o botón de borrar


class PressureCurve:
    """Curva de presión: Bézier cúbica de (0, 0) a (1, 1) con dos puntos de control, tabulada en una LUT."""

    def __init__(self, c1=(0.25, 0.25), c2=(0.75, 0.75)):
        self.c1 = (float(c1[0]), float(c1[1]))
        self.c2 = (float(c2[0]), float(c2[1]))
        t = np.linspace(0.0, 1.0, 1024)
        u = 1.0 - t
        bx = 3 * u * u * t * self.c1[0] + 3 * u * t * t * self.c2[0] + t ** 3
        by = 3 * u * u * t * self.c1[1] + 3 * u * t * t * self.c2[1] + t ** 3
        bx = np.maximum.accumulate(np.clip(bx, 0, 1))   # x creciente para poder interpolar
        self.lut = np.clip(np.interp(np.linspace(0, 1, LUT_SIZE), bx, by), 0, 1).astype(np.float32)

    def __call__(self, p: float) -> float:
        p = min(1.0, max(0.0, float(p)))
        f = p * (LUT_SIZE - 1)
        i = int(f)
        if i >= LUT_SIZE - 1:
            return float(self.lut[-1])
        return float(self.lut[i] + (self.lut[i + 1] - self.lut[i]) * (f - i))

    @classmethod
    def soft(cls) -> "PressureCurve":
        return cls((0.1, 0.45), (0.5, 0.95))

    @classmethod
    def firm(cls) -> "PressureCurve":
        return cls((0.5, 0.05), (0.9, 0.55))

    @classmethod
    def from_strokes(cls, light: list[float], heavy: list[float]) -> "PressureCurve":
        """Calibración «traza suave y traza fuerte»: la presión típica de la suave tira de la curva hacia 0,3 y la
        de la fuerte hacia 0,9 (puntos de control de la Bézier; la curva pasa cerca, no exactamente)."""
        lo = float(np.median(light)) if light else 0.3
        hi = float(np.median(heavy)) if heavy else 0.9
        lo = min(0.9, max(0.02, lo))
        hi = min(0.98, max(lo + 0.05, hi))
        return cls((lo, 0.3), (hi, 0.9))

    def to_dict(self) -> dict:
        return {"c1": list(self.c1), "c2": list(self.c2)}

    @classmethod
    def from_dict(cls, d: dict | None) -> "PressureCurve":
        d = d or {}
        return cls(tuple(d.get("c1", (0.25, 0.25))), tuple(d.get("c2", (0.75, 0.75))))


@dataclass
class DeviceProfile:
    """Perfil de un dispositivo concreto (no de una marca)."""
    uid: str                                   # id estable del dispositivo (Qt: uniqueId o nombre)
    name: str = ""
    kind: str = "pen"                          # pen | mouse | touch
    declared: set = field(default_factory=set)  # lo que el dispositivo dice que trae (CAPS)
    curve: PressureCurve = field(default_factory=PressureCurve)
    threshold: float = 0.0                     # presión por debajo de la cual no pinta
    eraser: str = "tip"                        # ERASER_MODES
    buttons: dict = field(default_factory=lambda: {"1": "eyedropper", "2": "pan"})
    # observado: cuántas muestras de lápiz y si cada dato cambió alguna vez (hay drivers que declaran inclinación
    # y mandan siempre 0)
    seen: int = 0
    varied: dict = field(default_factory=dict)
    _first: dict = field(default_factory=dict, repr=False)

    # ---- lo que llega
    def observe(self, raw_p: float, tilt_x: float = 0.0, tilt_y: float = 0.0, rot: float = 0.0,
                tangential: float = 0.0) -> None:
        self.seen += 1
        vals = {"pressure": raw_p, "tilt": (tilt_x, tilt_y), "rotation": rot, "tangential": tangential}
        for k, v in vals.items():
            if k not in self._first:
                self._first[k] = v
            elif v != self._first[k]:
                self.varied[k] = True

    def has(self, cap: str) -> bool:
        """¿Se puede usar este dato? Declarado y, cuando ya hay bastantes muestras, también visto cambiar."""
        if cap not in self.declared:
            return False
        if self.seen < OBSERVE_MIN:
            return True
        return bool(self.varied.get(cap))

    def report(self) -> dict:
        """Para el informe de la prueba con una tableta real."""
        return {"uid": self.uid, "name": self.name, "kind": self.kind, "declared": sorted(self.declared),
                "usable": sorted(c for c in CAPS if self.has(c)), "samples": self.seen,
                "declared_but_constant": sorted(c for c in self.declared
                                                if self.seen >= OBSERVE_MIN and not self.varied.get(c))}

    # ---- de lo que llega a una muestra
    def pressure(self, raw: float) -> float:
        if not self.has("pressure"):
            return 1.0
        raw = min(1.0, max(0.0, float(raw)))
        if raw <= self.threshold:
            return 0.0
        return self.curve((raw - self.threshold) / max(1e-6, 1.0 - self.threshold))

    def sample(self, x: float, y: float, raw_p: float = 1.0, tilt_x: float = 0.0, tilt_y: float = 0.0,
               rot: float = 0.0, t: float = 0.0, tip_eraser: bool = False, buttons: int = 0) -> Sample:
        """Muestra lista para pintar. `tip_eraser`: el driver dice que es la punta trasera; `buttons`: máscara de
        botones del lápiz (bit 0 = botón 1). Llama antes a `observe` con los datos en bruto."""
        eraser = (self.eraser == "tip" and tip_eraser) or \
            any(self.buttons.get(str(i + 1)) == "eraser" for i in range(4) if buttons >> i & 1)
        tilt = self.has("tilt")
        return Sample(x, y, self.pressure(raw_p), tilt_x if tilt else 0.0, tilt_y if tilt else 0.0,
                      rot if self.has("rotation") else 0.0, t, eraser)

    def button_action(self, n: int) -> str:
        return self.buttons.get(str(n), "none")

    # ---- guardar
    def to_dict(self) -> dict:
        return {"uid": self.uid, "name": self.name, "kind": self.kind, "declared": sorted(self.declared),
                "curve": self.curve.to_dict(), "threshold": self.threshold, "eraser": self.eraser,
                "buttons": dict(self.buttons)}

    @classmethod
    def from_dict(cls, d: dict) -> "DeviceProfile":
        eraser = d.get("eraser", "tip")
        return cls(uid=str(d["uid"]), name=d.get("name", ""), kind=d.get("kind", "pen"),
                   declared={c for c in d.get("declared", []) if c in CAPS},
                   curve=PressureCurve.from_dict(d.get("curve")),
                   threshold=min(0.5, max(0.0, float(d.get("threshold", 0.0)))),
                   eraser=eraser if eraser in ERASER_MODES else "tip",
                   buttons={str(k): v for k, v in (d.get("buttons") or {}).items() if v in BUTTON_ACTIONS}
                   or {"1": "eyedropper", "2": "pan"})


MOUSE = DeviceProfile("mouse", "Ratón", "mouse", set())


class DeviceStore:
    """Perfiles en `<cfg>/dibujo/dispositivos.json`, por uid."""

    def __init__(self, cfg_dir: str):
        from storage import home as H                # las tabletas son del equipo, no de la persona (D-447)
        self.path = os.path.join(H.machine_dir(cfg_dir), "dibujo", "dispositivos.json")
        self.profiles: dict[str, DeviceProfile] = {}
        self.stamp = self._stamp()
        try:
            with open(self.path, encoding="utf-8") as f:
                for d in json.load(f).get("devices", []):
                    try:
                        p = DeviceProfile.from_dict(d)
                        self.profiles[p.uid] = p
                    except (KeyError, TypeError, ValueError):
                        continue
        except (OSError, ValueError):
            pass

    def get(self, uid: str, name: str = "", kind: str = "pen", declared=()) -> DeviceProfile:
        p = self.profiles.get(uid)
        if p is None:
            p = DeviceProfile(uid, name or uid, kind, {c for c in declared if c in CAPS})
            self.profiles[uid] = p
        else:  # lo declarado puede cambiar con otro driver
            p.declared = {c for c in declared if c in CAPS} or p.declared
        return p

    def _stamp(self) -> int:
        try:
            return os.stat(self.path).st_mtime_ns
        except OSError:
            return 0

    def changed(self) -> bool:
        """¿Se ha guardado algo (Ajustes, otro módulo) desde que se leyó?"""
        return self._stamp() != self.stamp

    def remember(self, p: DeviceProfile) -> None:
        """Un lápiz que se usa por primera vez queda en el archivo: así Ajustes lo conoce. No pisa lo guardado por otros."""
        now = DeviceStore(os.path.dirname(os.path.dirname(self.path)))
        if p.uid not in now.profiles:
            now.profiles[p.uid] = p
            try:
                now.save()
            except OSError:               # sin sitio o sin permiso: se dibuja igual
                pass
        self.stamp = self._stamp()

    def save(self) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"devices": [p.to_dict() for p in self.profiles.values()]}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

"""Cámaras y reparto del visor común (sin Qt): «Solo 3D» y «Cuatro vistas», como Rhino.

- `ViewCamera`: la cámara orbital de siempre más proyección ortográfica, desplazar, acercar hacia el cursor y un plano
  cercano que vale para un anillo y para un camión. `VIEWS` son las vistas con nombre.
- `ViewLayout`: qué se ve en cada hueco, los tamaños (dos divisores), cuál está activa y ampliar una con doble clic.
  Solo hace cuentas: la ventana y el pintor le preguntan. `to_dict`/`from_dict` para guardarlo.
"""
from __future__ import annotations

import math

import numpy as np

from render3d.camera import Camera, look_at, ortho, perspective

# nombre → (rótulo, yaw, pitch, ortográfica). Y arriba; «alzado» mira el frente (+Z)
VIEWS = {
    "persp": ("3D", 35.0, 22.0, False),
    "top": ("Planta", 0.0, 90.0, True),
    "bottom": ("Planta inferior", 0.0, -90.0, True),
    "front": ("Alzado", 0.0, 0.0, True),
    "back": ("Alzado posterior", 180.0, 0.0, True),
    "right": ("Perfil derecho", 90.0, 0.0, True),
    "left": ("Perfil izquierdo", -90.0, 0.0, True),
    "iso": ("Isométrica", 45.0, math.degrees(math.asin(1 / math.sqrt(3))), True),
}
# qué vista va en cada hueco: arriba izquierda, arriba derecha, abajo izquierda, abajo derecha
ORDERS = {
    "rhino": ("top", "persp", "front", "right"),
    "european": ("front", "left", "top", "persp"),   # primer diedro: la planta debajo del alzado y, a su derecha,
                                                      # lo que se ve desde la izquierda
}
DEFAULT_ORDER = "european"                            # D-200, sin respuesta expresa de David: se cambia solo aquí
GAP = 2                                               # px del divisor
GRAB = 5                                              # px a cada lado que lo agarran
MIN_RATIO = 0.12


def _turn(axis: int, deg: float) -> np.ndarray:
    """Giro de `deg` grados alrededor de un eje de la vista (0 derecha, 1 arriba, 2 hacia quien mira)."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    m, i, j = np.eye(4), (axis + 1) % 3, (axis + 2) % 3
    m[i, i] = m[j, j] = c
    m[i, j], m[j, i] = -s, s
    return m


class ViewCamera(Camera):
    def __init__(self, view: str = "persp"):
        super().__init__()
        self.ortho = False
        self.roll = 0.0                               # ladeo de la vista, en grados (+ = lo que se ve gira a la izquierda)
        self.set_view(view)

    def set_view(self, name: str) -> None:
        self.view = name if isinstance(name, str) and name in VIEWS else "persp"
        _label, self.yaw, self.pitch, self.ortho = VIEWS[self.view]
        self.roll = 0.0

    @property
    def half(self) -> float:
        """Medio alto de lo que se ve a la distancia del objetivo (mm): igual en perspectiva y en ortográfica."""
        return self.dist * math.tan(math.radians(self.fov) / 2)

    def axes(self) -> np.ndarray:
        """Filas: derecha, arriba y hacia atrás de la vista."""
        return self._view()[:3, :3]

    def _view(self) -> np.ndarray:
        m = look_at(self.eye(), self.target)
        return _turn(2, self.roll) @ m if self.roll else m

    def eye(self) -> np.ndarray:
        if abs(self.pitch) >= 89.999:                 # justo en la vertical, sin restos del coseno
            return self.target + np.array([0.0, math.copysign(self.dist, self.pitch), 0.0])
        return super().eye()

    def fit(self, bbox, aspect: float = 1.0) -> None:
        """Encuadra la caja con un margen, también si la vista es más alta que ancha."""
        lo, hi = (np.asarray(v, float) for v in bbox)
        self.target = (lo + hi) / 2
        self.radius = max(float(np.linalg.norm(hi - lo) / 2), 1e-3)
        t = math.tan(math.radians(self.fov) / 2)
        corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        self.dist = self.radius * 4
        q = (corners - self.target) @ self.axes().T
        depth = 0.0 if self.ortho else q[:, 2]
        need = np.maximum(np.abs(q[:, 1]), np.abs(q[:, 0]) / max(aspect, 0.05)) * 1.12 / t + depth
        self.dist = max(float(np.max(need)), self.radius * 0.05, 1e-3)

    def matrices(self, aspect: float):
        view = self._view()
        far = self.dist + self.radius * 6
        if self.ortho:
            h = self.half
            return ortho(-h * aspect, h * aspect, -h, h, self.dist - self.radius * 6, far), view
        near = max(self.dist - self.radius * 12, self.dist * 0.02)      # el suelo del fondo infinito llega a 7 radios (10 en la esquina)
        return perspective(self.fov, aspect, near, far), view

    def orbit(self, dx: float, dy: float) -> None:
        """Girar arrastrando (px). Una vista de planta o alzado que se gira pasa a ser 3D."""
        self.yaw -= dx * 0.4
        self.pitch = max(-89.9, min(89.9, self.pitch + dy * 0.3))
        if self.view != "persp":
            self.view, self.ortho = "persp", False

    def spin(self, down: float, right: float, roll: float = 0.0, about=None) -> None:
        """Gira lo que se ve sobre los ejes de la pantalla (grados), sin topes: hacia abajo, hacia la derecha y en su plano. `about` = el punto que no se mueve
        (None = el centro de la vista)."""
        a = self.axes()
        b = _turn(2, roll)[:3, :3] @ _turn(0, down)[:3, :3] @ _turn(1, right)[:3, :3] @ a
        if about is not None:
            about = np.asarray(about, float)
            self.target = about - b.T @ (a @ (about - self.target))
        self._aim(b)

    def level_spin(self, right: float, down: float, about=None) -> None:
        """Como `spin`, pero la vertical de la escena no se inclina sola."""
        a = self.axes()
        self.yaw, self.pitch = self.yaw - right, max(-89.9, min(89.9, self.pitch + down))
        if about is not None:
            about = np.asarray(about, float)
            self.target = about - self.axes().T @ (a @ (about - self.target))

    def look_from(self, n) -> None:
        """De frente a un plano: se mira desde donde apunta `n`, con lo de arriba arriba."""
        n = np.asarray(n, float) / np.linalg.norm(n)
        self.view, self.ortho, self.roll = "persp", False, 0.0
        self.pitch = math.degrees(math.asin(max(-1.0, min(1.0, n[1]))))
        self.yaw = math.degrees(math.atan2(n[0], n[2])) if math.hypot(n[0], n[2]) > 1e-6 else 0.0

    def _aim(self, a: np.ndarray) -> None:
        """Pone los ejes de la vista: de ahí salen el giro, la inclinación y el ladeo."""
        n = a[2] / np.linalg.norm(a[2])
        self.pitch = math.degrees(math.asin(max(-1.0, min(1.0, n[1]))))
        if math.hypot(n[0], n[2]) > 1e-6:
            self.yaw = math.degrees(math.atan2(n[0], n[2]))
        self.roll = 0.0
        q = self.axes()
        r = math.degrees(math.atan2(-a[0] @ q[1], a[0] @ q[0]))
        self.roll = r if abs(r) > 1e-7 else 0.0

    def pan(self, dx: float, dy: float, height: int) -> None:
        k = 2 * self.half / max(height, 1)
        right, up, _ = self.axes()
        self.target = self.target - right * dx * k + up * dy * k

    def zoom(self, k: float, x: float | None = None, y: float | None = None, w: int = 1, h: int = 1) -> None:
        """k < 1 acerca. Con el cursor (x, y), lo que hay debajo no se mueve."""
        new = max(self.radius * 1e-3, min(self.radius * 50, self.dist * k))
        k = new / self.dist
        if x is not None and y is not None:
            right, up, _ = self.axes()
            m = 2 * self.half / max(h, 1)
            self.target = self.target + (right * (x - w / 2) - up * (y - h / 2)) * m * (1 - k)
        self.dist = new

    def mm_per_px(self, height: int) -> float:
        return 2 * self.half / max(height, 1)

    def state(self) -> dict:
        return {"view": self.view, "target": [float(v) for v in self.target], "yaw": self.yaw, "pitch": self.pitch,
                "dist": self.dist, "fov": self.fov, "radius": self.radius, "ortho": self.ortho, **({"roll": self.roll} if self.roll else {})}

    def restore(self, d) -> None:
        if not isinstance(d, dict):
            return
        self.set_view(d.get("view"))

        def num(k, lo, hi, cur):
            v = d.get(k)
            return float(v) if isinstance(v, (int, float)) and math.isfinite(v) and lo <= v <= hi else cur
        self.yaw, self.pitch = num("yaw", -1e6, 1e6, self.yaw), num("pitch", -90, 90, self.pitch)
        self.radius, self.dist = num("radius", 1e-3, 1e9, self.radius), num("dist", 1e-6, 1e10, self.dist)
        self.fov = num("fov", 1, 150, self.fov)
        self.roll = num("roll", -360, 360, 0.0)
        self.ortho = bool(d.get("ortho", self.ortho))
        t = d.get("target")
        if isinstance(t, (list, tuple)) and len(t) == 3 and all(isinstance(v, (int, float)) and math.isfinite(v) for v in t):
            self.target = np.array(t, float)


class ViewLayout:
    """Huecos en píxeles con el origen arriba a la izquierda. `cams` siempre tiene cuatro; «Solo 3D» enseña una."""

    def __init__(self, order: str = DEFAULT_ORDER):
        self.mode = "single"                          # single | quad
        self.order = order if order in ORDERS else DEFAULT_ORDER
        self.cams = [ViewCamera(v) for v in ORDERS[self.order]]
        self.active = self.main
        self.big: int | None = None                   # una de las cuatro, ampliada
        self.rx, self.ry = 0.5, 0.5

    @property
    def main(self) -> int:
        """El hueco de la vista 3D: el único de «Solo 3D»."""
        return ORDERS[self.order].index("persp")

    def set_order(self, order: str) -> dict[int, int]:
        """Cambia el orden de las cuatro. Cada cámara va con su vista (una que no estaba, nueva: hay que encuadrarla).
        Devuelve {hueco de antes: hueco de ahora}."""
        if order not in ORDERS or order == self.order:
            return {i: i for i in range(4)}
        old, new = ORDERS[self.order], ORDERS[order]
        moved = {i: new.index(v) for i, v in enumerate(old) if v in new}
        cams = {j: self.cams[i] for i, j in moved.items()}
        self.cams = [cams.get(j) or ViewCamera(v) for j, v in enumerate(new)]
        self.order = order
        self.active = moved.get(self.active, self.main)
        self.big = moved.get(self.big)
        return moved

    def set_mode(self, mode: str) -> None:
        self.mode, self.big = ("quad" if mode == "quad" else "single"), None
        if self.mode == "single":
            self.active = self.main

    def shown(self) -> list[int]:
        if self.mode == "single":
            return [self.main]
        return [self.big] if self.big is not None else [0, 1, 2, 3]

    def rects(self, w: int, h: int) -> dict[int, tuple[int, int, int, int]]:
        """{hueco: (x, y, ancho, alto)} de lo que se ve."""
        s = self.shown()
        if len(s) == 1:
            return {s[0]: (0, 0, max(1, w), max(1, h))}
        x, y = round((w - GAP) * self.rx), round((h - GAP) * self.ry)
        x2, y2 = x + GAP, y + GAP
        return {0: (0, 0, max(1, x), max(1, y)), 1: (x2, 0, max(1, w - x2), max(1, y)),
                2: (0, y2, max(1, x), max(1, h - y2)), 3: (x2, y2, max(1, w - x2), max(1, h - y2))}

    def at(self, x: float, y: float, w: int, h: int) -> int | None:
        for i, (a, b, c, d) in self.rects(w, h).items():
            if a <= x < a + c and b <= y < b + d:
                return i
        return None

    def splitter(self, x: float, y: float, w: int, h: int) -> str:
        """"" | "x" | "y" | "xy": el divisor que hay bajo el cursor."""
        if len(self.shown()) == 1:
            return ""
        cx, cy = (w - GAP) * self.rx + GAP / 2, (h - GAP) * self.ry + GAP / 2
        return ("x" if abs(x - cx) <= GRAB else "") + ("y" if abs(y - cy) <= GRAB else "")

    def drag(self, which: str, x: float, y: float, w: int, h: int) -> None:
        def r(v, n):
            return max(MIN_RATIO, min(1 - MIN_RATIO, v / max(n, 1)))
        if "x" in which:
            self.rx = r(x, w)
        if "y" in which:
            self.ry = r(y, h)

    def toggle_big(self, i: int) -> None:
        """Doble clic en una de las cuatro: ampliarla, o volver a las cuatro."""
        if self.mode == "quad" and 0 <= i < 4:
            self.big = None if self.big is not None else i
            self.active = i

    def fit(self, bbox, w: int, h: int, only: int | None = None) -> None:
        """Encuadra todas (o una). Las que no se ven, con el hueco que tendrían."""
        rects = self.rects(w, h)
        for i, c in enumerate(self.cams):
            if only is None or i == only:
                r = rects.get(i) or (0, 0, w, h)
                c.fit(bbox, r[2] / max(r[3], 1))

    def ray(self, x: float, y: float, w: int, h: int):
        """(hueco, origen, dirección) bajo el cursor, o None si cae en un divisor."""
        i = self.at(x, y, w, h)
        if i is None:
            return None
        a, b, c, d = self.rects(w, h)[i]
        o, v = self.cams[i].ray(x - a, y - b, c, d)
        return i, o, v

    def to_dict(self) -> dict:
        return {"mode": self.mode, "order": self.order, "active": self.active, "big": self.big, "ratios": [self.rx, self.ry],
                "cams": [c.state() for c in self.cams]}

    @classmethod
    def from_dict(cls, d) -> "ViewLayout":
        order = d.get("order") if isinstance(d, dict) else None
        lay = cls(order if isinstance(order, str) else DEFAULT_ORDER)
        if not isinstance(d, dict):
            return lay
        lay.set_mode(d.get("mode"))
        if lay.mode == "quad":
            if d.get("active") in (0, 1, 2, 3):
                lay.active = d["active"]
            if d.get("big") in (0, 1, 2, 3):
                lay.big = lay.active = d["big"]
        r = d.get("ratios")
        if isinstance(r, (list, tuple)) and len(r) == 2 and all(isinstance(v, (int, float)) and math.isfinite(v) for v in r):
            lay.drag("xy", r[0], r[1], 1, 1)
        for c, s in zip(lay.cams, d.get("cams") or []):
            c.restore(s)
        return lay

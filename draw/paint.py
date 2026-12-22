"""El trazo: pinta toques en una `TileSurface` con un búfer de trazo y deshacer por teselas.

Modelo de opacidad y flujo como el de los programas de pintura: cada toque acumula su flujo en un alfa del trazo
(float32, una tesela por tesela tocada) que sube hacia 1 (`A += (1 − A) · toque · flujo`) y la superficie se
recompone desde cómo estaba antes del trazo: `antes ⊕ color · A · opacidad`. Así la opacidad es un tope del trazo
entero (repasar dentro del mismo trazo no oscurece más) y las teselas «antes» son a la vez el deshacer.

`add` solo acumula (barato); `flush` recompone las zonas sucias y devuelve el rectángulo a repintar. El lienzo
llama a `flush` una vez por fotograma, no por muestra.
"""
from __future__ import annotations

import cv2
import numpy as np

from draw import grain as GR
from draw.dabs import DabPath, brush_params
from draw.raster import TILE, TileSurface, tiles_in
from draw.tips import image_tip_at, tip_at


def _hex_rgb(c) -> np.ndarray:
    if isinstance(c, str):
        c = c.lstrip("#")
        return np.array([int(c[i:i + 2], 16) for i in (0, 2, 4)], np.float32) / 255.0
    return np.asarray(c[:3], np.float32)


class Edit:
    """Lo que cambió un trazo: teselas antes y después (None = no existía / ya no existe)."""

    def __init__(self, before: dict, after: dict, label: str = ""):
        self.before, self.after, self.label = before, after, label

    def undo(self, surface: TileSurface) -> None:
        surface.set_tiles(self.before)

    def redo(self, surface: TileSurface) -> None:
        surface.set_tiles(self.after)

    def nbytes(self) -> int:
        return sum(t.nbytes for d in (self.before, self.after) for t in d.values() if t is not None)

    def keys(self):
        return self.before.keys()


class Stroke:
    def __init__(self, surface: TileSurface, brush: dict | None, color="#000000", erase: bool = False,
                 lock_alpha: bool = False, seed: int = 1):
        self.s = surface
        self.b = brush_params(brush)
        self.path = DabPath(self.b, seed)
        self.erase = erase or self.b.get("erase", False)
        tip = self.b["tip"]
        kind = tip.get("kind", "round")
        self.tip_key = None
        if kind == "builtin" and tip.get("name"):
            self.tip_key = "builtin:" + tip["name"]
        elif kind == "image" and tip.get("src"):
            self.tip_key = tip["src"]
        self.tip_invert = bool(tip.get("invert"))
        g = self.b.get("grain")
        self.grain = GR.texture(g) if g else None
        self.grain_depth = float(g.get("depth", 0.5)) if g else 0.0
        self.lock_alpha = lock_alpha
        rgb = _hex_rgb(color)
        self.src = np.concatenate([rgb, [1.0]]).astype(np.float32) * 255.0   # premultiplicado, alfa 1
        self.src_tile = np.empty((TILE, TILE, 4), np.uint8)
        self.src_tile[:] = np.rint(self.src).astype(np.uint8)
        self.opacity = float(min(1.0, max(0.0, self.b["opacity"])))
        self.alpha: dict[tuple, np.ndarray] = {}
        self.before: dict[tuple, np.ndarray | None] = {}
        self.dirty: dict[tuple, list] = {}   # tesela -> [x0, y0, x1, y1] dentro de la tesela
        self.dabs = 0

    # ---- acumular
    def add(self, samples) -> int:
        """Añade muestras; devuelve cuántos toques salieron."""
        dabs = self.path.add(samples)
        for d in dabs:
            self._stamp(d)
        self.dabs += len(dabs)
        return len(dabs)

    def dab_alpha(self, d) -> tuple[np.ndarray, int, int]:
        """Alfa del toque (punta + grano), sin el flujo: (alfa float32, x0, y0)."""
        if self.tip_key:
            a, x0, y0 = image_tip_at(d.x, d.y, d.r, self.tip_key, d.ratio, d.angle, self.tip_invert)
        else:
            a, x0, y0 = tip_at(d.x, d.y, d.r, self.b["hardness"], d.ratio, d.angle)
        if self.grain is not None and self.grain_depth > 0:
            a = a * GR.factor(self.grain, self.grain_depth, x0, y0, a.shape[1], a.shape[0])
        return a, x0, y0

    def _stamp(self, d) -> None:
        a, x0, y0 = self.dab_alpha(d)
        h, w = a.shape
        x1, y1 = x0 + w, y0 + h
        flow = float(d.flow)
        for key in tiles_in(x0, y0, x1, y1):
            tx, ty = key
            A = self.alpha.get(key)
            if A is None:
                t = self.s.tiles.get(key)
                if t is None and (self.erase or self.lock_alpha):
                    continue  # nada que borrar ni alfa que conservar
                self.before[key] = None if t is None else t.copy()
                A = self.alpha[key] = np.zeros((TILE, TILE), np.float32)
            bx0, by0 = max(x0, tx * TILE) - tx * TILE, max(y0, ty * TILE) - ty * TILE
            bx1, by1 = min(x1, (tx + 1) * TILE) - tx * TILE, min(y1, (ty + 1) * TILE) - ty * TILE
            sub = A[by0:by1, bx0:bx1]
            dab = a[by0 + ty * TILE - y0:by1 + ty * TILE - y0, bx0 + tx * TILE - x0:bx1 + tx * TILE - x0]
            sub += (1.0 - sub) * dab * flow
            r = self.dirty.get(key)
            if r is None:
                self.dirty[key] = [bx0, by0, bx1, by1]
            else:
                r[0], r[1] = min(r[0], bx0), min(r[1], by0)
                r[2], r[3] = max(r[2], bx1), max(r[3], by1)

    # ---- recomponer
    def flush(self) -> tuple[int, int, int, int] | None:
        """Recompone lo sucio; devuelve el rectángulo cambiado en px del lienzo (o None).

        La mezcla `antes·(1 − a) + color·a` la hace `cv2.blendLinear` en uint8 (con SIMD e hilos): ~15 veces más
        rápida que con numpy en float32 y con el mismo resultado ±1."""
        box = None
        for key, (bx0, by0, bx1, by1) in self.dirty.items():
            tx, ty = key
            B = self.before[key]
            sl = (slice(by0, by1), slice(bx0, bx1))
            a = self.alpha[key][sl]
            if self.opacity < 1.0:
                a = a * self.opacity
            inv = 1.0 - a
            h, w = a.shape
            base = B[sl] if B is not None else _ZERO[:h, :w]
            if self.erase:
                out = cv2.blendLinear(base, _ZERO[:h, :w], inv, a)
            elif self.lock_alpha:
                ba = base[..., 3:].astype(np.float32) / 255.0
                col = np.concatenate([self.src[:3] * ba, base[..., 3:].astype(np.float32)], -1)
                out = cv2.blendLinear(base, np.rint(col).astype(np.uint8), inv, a)
            else:
                out = cv2.blendLinear(base, self.src_tile[:h, :w], inv, a)
            t = self.s.tile(key, create=True)
            t[sl] = out
            g = (tx * TILE + bx0, ty * TILE + by0, tx * TILE + bx1, ty * TILE + by1)
            box = g if box is None else (min(box[0], g[0]), min(box[1], g[1]), max(box[2], g[2]), max(box[3], g[3]))
        self.dirty.clear()
        return box

    def end(self, label: str = "") -> Edit | None:
        """Termina el trazo: recompone, quita teselas que quedaron vacías y devuelve el deshacer (None si no
        cambió nada)."""
        self.flush()
        keys = list(self.alpha)
        self.s.prune(keys)
        after = {k: (None if self.s.tiles.get(k) is None else self.s.tiles[k].copy()) for k in keys}
        before = {k: self.before[k] for k in keys}
        changed = [k for k in keys if not _same(before[k], after[k])]
        self.alpha.clear()
        if not changed:
            return None
        return Edit({k: before[k] for k in changed}, {k: after[k] for k in changed}, label)


_ZERO = np.zeros((TILE, TILE, 4), np.uint8)
_ZERO.setflags(write=False)


def _same(a, b) -> bool:
    if a is None or b is None:
        return a is b
    return np.array_equal(a, b)


def make_stroke(surface: TileSurface, brush: dict | None, color="#000000", erase: bool = False,
                lock_alpha: bool = False, seed: int = 1):
    """El trazo que toca según el pincel: mezcla de color (`mix`), acuarela (`water`) o el normal."""
    p = brush_params(brush)
    if not (erase or p.get("erase")):
        if p.get("mix"):
            from draw.wet import MixStroke
            return MixStroke(surface, p, color, lock_alpha=lock_alpha, seed=seed)
        if p.get("water"):
            from draw.wet import WaterStroke
            return WaterStroke(surface, p, color, lock_alpha=lock_alpha, seed=seed)
    return Stroke(surface, p, color, erase=erase, lock_alpha=lock_alpha, seed=seed)

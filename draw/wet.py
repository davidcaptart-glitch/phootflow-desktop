"""Pintura húmeda (fase 3b): mezcla de color con lo que hay debajo y acuarela.

`MixStroke` (pinceles con `mix`): cada toque **lee** lo que hay bajo la punta y deja un color que mezcla la pintura
nueva con la que el pincel ya lleva encima; el pincel se va «ensuciando» con lo que toca.

    S = color medio bajo la punta (premultiplicado, pesado por la forma de la punta)
    K = pull · K + (1 − pull) · S          lo que lleva el pincel (la primera vez, S)
    M = load · pintura + (1 − load) · K    lo que deja
    lienzo = lienzo · (1 − a·flujo) + M · a·flujo

`load` 0 = difuminar (solo arrastra lo que hay), 1 = pintura opaca de siempre; entre medias, óleo o gouache. Aquí no
hay tope de opacidad del trazo (cada toque se mezcla con el anterior, como en la pintura real) y se escribe toque a
toque en la superficie, así que repasar sí acumula.

`WaterStroke` (pinceles con `water`): el trazo se acumula como siempre (`Stroke`), se compone **multiplicando** con
lo de debajo (las capas de acuarela se oscurecen al cruzarse) y al soltar «se seca»: el alfa se difumina un poco
(sangrado, `bleed` en diámetros) y el pigmento se va al borde (borde más oscuro, `edge`), calculado sobre todo el
trazo a la vez, no por tesela. Mientras se pinta se ve sin el secado.
"""
from __future__ import annotations

import cv2
import numpy as np

from draw.paint import Edit, Stroke, _same
from draw.raster import TILE, tiles_in


class MixStroke(Stroke):
    def __init__(self, surface, brush, color="#000000", lock_alpha: bool = False, seed: int = 1):
        super().__init__(surface, brush, color, erase=False, lock_alpha=lock_alpha, seed=seed)
        m = self.b.get("mix") or {}
        self.load = float(m.get("load", 1.0))
        self.pull = float(m.get("pull", 0.0))
        self.carry: np.ndarray | None = None
        self.touched: set = set()
        self.box = None

    # lectura y escritura de un rectángulo en las teselas, guardando el «antes» la primera vez
    def _write(self, x0: int, y0: int, out: np.ndarray) -> None:
        h, w = out.shape[:2]
        for key in tiles_in(x0, y0, x0 + w, y0 + h):
            tx, ty = key
            ax0, ay0 = max(x0, tx * TILE), max(y0, ty * TILE)
            ax1, ay1 = min(x0 + w, (tx + 1) * TILE), min(y0 + h, (ty + 1) * TILE)
            part = out[ay0 - y0:ay1 - y0, ax0 - x0:ax1 - x0]
            t = self.s.tiles.get(key)
            if key not in self.before:
                if t is None and not part[..., 3].any():
                    continue
                self.before[key] = None if t is None else t.copy()
            if t is None:
                t = self.s.tile(key, create=True)
            t[ay0 - ty * TILE:ay1 - ty * TILE, ax0 - tx * TILE:ax1 - tx * TILE] = part
            self.touched.add(key)

    def _stamp(self, d) -> None:
        a, x0, y0 = self.dab_alpha(d)
        h, w = a.shape
        region = self.s.read(x0, y0, x0 + w, y0 + h).astype(np.float32)
        wsum = float(a.sum())
        if wsum < 1e-6:
            return
        S = (region * a[..., None]).reshape(-1, 4).sum(0) / wsum
        self.carry = S if self.carry is None else self.pull * self.carry + (1.0 - self.pull) * S
        M = self.load * self.src + (1.0 - self.load) * self.carry
        k = (a * float(d.flow))[..., None]
        if self.lock_alpha:
            ra = region[..., 3:4]
            col = M[:3] / max(M[3], 1e-3) * ra       # el color nuevo con el alfa que ya había
            out = np.concatenate([region[..., :3] * (1 - k) + col * k, ra], -1)
        else:
            out = region * (1.0 - k) + M * k
        self._write(x0, y0, np.clip(np.rint(out), 0, 255).astype(np.uint8))
        g = (x0, y0, x0 + w, y0 + h)
        b = self.box
        self.box = g if b is None else (min(b[0], g[0]), min(b[1], g[1]), max(b[2], g[2]), max(b[3], g[3]))

    def flush(self):
        box, self.box = self.box, None
        return box

    def end(self, label: str = "") -> Edit | None:
        keys = list(self.touched)
        self.s.prune(keys)
        after = {k: (None if self.s.tiles.get(k) is None else self.s.tiles[k].copy()) for k in keys}
        changed = [k for k in keys if not _same(self.before[k], after[k])]
        self.touched.clear()
        if not changed:
            return None
        return Edit({k: self.before[k] for k in changed}, {k: after[k] for k in changed}, label)


class WaterStroke(Stroke):
    def __init__(self, surface, brush, color="#000000", lock_alpha: bool = False, seed: int = 1):
        super().__init__(surface, brush, color, erase=False, lock_alpha=lock_alpha, seed=seed)
        w = self.b.get("water") or {}
        self.edge = float(w.get("edge", 0.6))
        self.bleed = float(w.get("bleed", 0.0))
        self.multiply = bool(w.get("multiply", True))
        self.col = self.src[:3] / 255.0

    def flush(self):
        if not self.multiply:
            return super().flush()
        box = None
        for key, (bx0, by0, bx1, by1) in self.dirty.items():
            tx, ty = key
            B = self.before[key]
            sl = (slice(by0, by1), slice(bx0, bx1))
            a = self.alpha[key][sl][..., None] * self.opacity
            h, w = a.shape[:2]
            base = (B[sl].astype(np.float32) / 255.0) if B is not None else np.zeros((h, w, 4), np.float32)
            cb, ab = base[..., :3], base[..., 3:]
            cs = self.col * a
            rgb = cs * cb + cs * (1.0 - ab) + cb * (1.0 - a)      # multiplicar (W3C), premultiplicado
            al = ab if self.lock_alpha else a + ab - a * ab
            if self.lock_alpha:
                rgb = np.where(ab > 0, rgb, 0.0)
            out = np.concatenate([np.minimum(rgb, al), al], -1)
            t = self.s.tile(key, create=True)
            t[sl] = np.clip(np.rint(out * 255.0), 0, 255).astype(np.uint8)
            g = (tx * TILE + bx0, ty * TILE + by0, tx * TILE + bx1, ty * TILE + by1)
            box = g if box is None else (min(box[0], g[0]), min(box[1], g[1]), max(box[2], g[2]), max(box[3], g[3]))
        self.dirty.clear()
        return box

    def dry(self) -> None:
        """Secado: sangrado y borde oscuro sobre el alfa de todo el trazo; marca todo para recomponer."""
        if not self.alpha or (self.edge <= 0 and self.bleed <= 0):
            return
        size = float(self.b["size"])
        pad = int(np.ceil(self.bleed * size * 1.5 + size * 0.3)) + 2
        keys = list(self.alpha)
        txs, tys = [k[0] for k in keys], [k[1] for k in keys]
        X0, Y0 = min(txs) * TILE - pad, min(tys) * TILE - pad
        X1, Y1 = (max(txs) + 1) * TILE + pad, (max(tys) + 1) * TILE + pad
        A = np.zeros((Y1 - Y0, X1 - X0), np.float32)
        for (tx, ty), t in self.alpha.items():
            A[ty * TILE - Y0:(ty + 1) * TILE - Y0, tx * TILE - X0:(tx + 1) * TILE - X0] = t
        if self.bleed > 0:
            s = max(0.5, self.bleed * size * 0.5)
            A = cv2.GaussianBlur(A, (0, 0), s)
        if self.edge > 0:
            soft = cv2.GaussianBlur(A, (0, 0), max(0.8, 0.12 * size))
            rim = np.clip(A - soft, 0.0, 1.0)
            body = A * (1.0 - 0.45 * self.edge)
            A = np.where(A > 0.002, np.clip(body + rim * 2.5 * self.edge * (A > 0.02), 0.0, 1.0), 0.0)
        A = A.astype(np.float32)
        for key in tiles_in(X0, Y0, X1, Y1):
            tx, ty = key
            sub = A[ty * TILE - Y0:(ty + 1) * TILE - Y0, tx * TILE - X0:(tx + 1) * TILE - X0]
            if sub.shape != (TILE, TILE):
                continue
            if key not in self.alpha:
                if not (sub > 1 / 512).any():
                    continue
                if self.lock_alpha and self.s.tiles.get(key) is None:
                    continue
                t = self.s.tiles.get(key)
                self.before[key] = None if t is None else t.copy()
            self.alpha[key] = sub.copy()
            self.dirty[key] = [0, 0, TILE, TILE]

    def end(self, label: str = "") -> Edit | None:
        self.flush()
        self.dry()
        return super().end(label)

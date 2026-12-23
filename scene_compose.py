"""Componer objetos recortados en una foto real (sin Qt): staging 2D de REAL ESTATE (fase 4) y, más adelante,
fondos y mesas de FOOD y PRODUCT. docs/real_estate_studio_arquitectura.md §F4.

Trabaja en sRGB **lineal** float32 0..1 y nunca toca archivos. Nada de IA generativa: los objetos son imágenes
reales con transparencia (`Asset`), colocadas con la geometría de la foto.

Suelo en perspectiva (`Floor`): cámara a `cam_h` metros del suelo, horizonte en la fila `horizon` (0..1; con las
verticales corregidas, la altura de los ojos) y focal equivalente `focal35`. Un punto del suelo en la fila `y`
está a Z = f·cam_h / (y − horizonte) y allí 1 m mide f / Z píxeles. Con eso, un mueble de 0,85 m de alto que
toca el suelo en `y` sale a su tamaño sin escalarlo a mano, y una alfombra (`flat`) se deforma al trapecio que
ocupa en el suelo. Encima del horizonte no hay suelo: el objeto no se coloca y el informe lo dice.

Para que no parezca pegado: sombra de contacto (huella elíptica en el suelo con la misma perspectiva + oclusión
en la base), luz de la zona (brillo medio de la foto alrededor de la base) y tinte de la luz de la sala (el de
`scene_light.cast_map`), y el ruido de la foto. Los objetos se pintan de lejos a cerca.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

DEFAULTS = {"horizon": 0.5, "cam_h": 1.4, "focal35": 24.0, "shadow": 55, "match": 60, "grain": True}
LIMITS = {"horizon": (0.05, 0.95), "cam_h": (0.3, 4.0), "focal35": (10.0, 200.0), "shadow": (0, 100),
          "match": (0, 100)}


def params(p: dict | None = None) -> dict:
    q = dict(DEFAULTS)
    q.update({k: v for k, v in (p or {}).items() if k in DEFAULTS})
    for k, (lo, hi) in LIMITS.items():
        try:
            q[k] = float(np.clip(float(q[k]), lo, hi))
        except (TypeError, ValueError):
            q[k] = float(DEFAULTS[k])
    q["grain"] = bool(q["grain"])
    return q


def srgb_to_lin(x: np.ndarray) -> np.ndarray:
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4).astype(np.float32)


def luma(lin: np.ndarray) -> np.ndarray:
    return (0.2126 * lin[..., 0] + 0.7152 * lin[..., 1] + 0.0722 * lin[..., 2]).astype(np.float32)


@dataclass
class Asset:
    """Objeto recortado: `rgb` lineal y `alpha` 0..1 ya recortados a lo que se ve; medidas reales en metros.
    `flat` = se apoya tumbado en el suelo (alfombra): `width_m` de ancho y `depth_m` de fondo."""
    rgb: np.ndarray
    alpha: np.ndarray
    height_m: float = 1.0
    width_m: float = 0.0
    depth_m: float = 0.0
    flat: bool = False

    @classmethod
    def from_rgba8(cls, rgba: np.ndarray, **kw) -> "Asset":
        """RGBA uint8/uint16 (orden RGB) con transparencia; se recorta a la caja de lo opaco."""
        a = rgba.astype(np.float32) / (65535.0 if rgba.dtype == np.uint16 else 255.0)
        al = a[..., 3]
        ys, xs = np.where(al > 0.02)
        if not len(ys):
            raise ValueError("La imagen es transparente entera.")
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        return cls(srgb_to_lin(a[y0:y1, x0:x1, :3]), np.ascontiguousarray(al[y0:y1, x0:x1]), **kw)

    @property
    def aspect(self) -> float:
        return self.rgb.shape[1] / max(1, self.rgb.shape[0])


class Floor:
    """Geometría del suelo de una foto de `w`×`h` px."""

    def __init__(self, w: int, h: int, p: dict | None = None):
        q = params(p)
        self.w, self.h = w, h
        self.hy = q["horizon"] * h
        self.cam_h = q["cam_h"]
        self.f = q["focal35"] / 36.0 * max(w, h)          # focal en px (equivalente 35 mm, lado largo)

    def on_floor(self, y_px: float) -> bool:
        return y_px > self.hy + 2

    def distance(self, y_px: float) -> float:
        return self.f * self.cam_h / max(1e-3, y_px - self.hy)

    def px_per_m(self, y_px: float) -> float:
        return max(0.0, y_px - self.hy) / self.cam_h

    def row_at(self, z: float) -> float:
        return self.hy + self.f * self.cam_h / max(1e-3, z)


def _size(fl: Floor, a: Asset, y: float, scale: float) -> tuple[float, float]:
    k = fl.px_per_m(y) * scale
    if a.width_m > 0 and not a.flat:
        w = a.width_m * k
        return w, w / a.aspect
    hpx = a.height_m * k
    return hpx * a.aspect, hpx


def footprint(fl: Floor, a: Asset, it: dict) -> np.ndarray | None:
    """Cuatro esquinas (x, y) en px de lo que ocupa en el suelo: cerca-izq, cerca-der, lejos-der, lejos-izq."""
    x, y = it["x"] * fl.w, it["y"] * fl.h
    if not fl.on_floor(y):
        return None
    s = float(it.get("scale", 1.0))
    wm = (a.width_m or a.height_m * a.aspect) * s
    dm = (a.depth_m or (wm * (0.75 if a.flat else 0.5))) * (s if a.depth_m else 1)
    z0 = fl.distance(y)
    z1 = z0 + dm
    y1 = fl.row_at(z1)
    # el centro de la imagen es el punto de fuga de las líneas que se alejan rectas
    cx = fl.w / 2
    k0, k1 = fl.f / z0, fl.f / z1
    xc0, xc1 = x, cx + (x - cx) * z0 / z1
    return np.float32([[xc0 - wm * k0 / 2, y], [xc0 + wm * k0 / 2, y],
                       [xc1 + wm * k1 / 2, y1], [xc1 - wm * k1 / 2, y1]])


def placement(fl: Floor, a: Asset, it: dict) -> dict | None:
    """Dónde cae el objeto: {box: (x0, y0, x1, y1) px, quad: esquinas si es plano}. None si no toca el suelo."""
    x, y = it["x"] * fl.w, it["y"] * fl.h
    if not fl.on_floor(y):
        return None
    if a.flat:
        q = footprint(fl, a, it)
        return {"box": (float(q[:, 0].min()), float(q[:, 1].min()), float(q[:, 0].max()), float(q[:, 1].max())),
                "quad": q}
    w, h = _size(fl, a, y, float(it.get("scale", 1.0)))
    return {"box": (x - w / 2, y - h, x + w / 2, y), "quad": None}


# ------------------------------------------------------------------ pintar
def _warp(a: Asset, fl: Floor, pl: dict, flip: bool) -> tuple[np.ndarray, np.ndarray]:
    """El objeto a tamaño de la foto: (rgb, alpha) del tamaño entero de la foto."""
    rgb, al = a.rgb, a.alpha
    if flip:
        rgb, al = rgb[:, ::-1], al[:, ::-1]
    h, w = al.shape
    if pl["quad"] is not None:
        # la imagen de la alfombra vista desde arriba: su borde de abajo es el de cerca
        src = np.float32([[0, h], [w, h], [w, 0], [0, 0]])
        M = cv2.getPerspectiveTransform(src, pl["quad"])
    else:
        x0, y0, x1, y1 = pl["box"]
        sx, sy = (x1 - x0) / w, (y1 - y0) / h
        M = np.float64([[sx, 0, x0], [0, sy, y0], [0, 0, 1]])
    down = max(1.0, min(w / max(1.0, pl["box"][2] - pl["box"][0]), h / max(1.0, pl["box"][3] - pl["box"][1])))
    if down > 1.5:       # reducir antes con área: sin dientes ni brillo de aliasing
        nw, nh = max(1, int(w / down)), max(1, int(h / down))
        rgb = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_AREA)
        al = cv2.resize(al, (nw, nh), interpolation=cv2.INTER_AREA)
        M = M @ np.diag([w / nw, h / nh, 1.0])
    size = (fl.w, fl.h)
    o = cv2.warpPerspective(np.ascontiguousarray(rgb), M, size, flags=cv2.INTER_LINEAR, borderValue=0)
    m = cv2.warpPerspective(np.ascontiguousarray(al), M, size, flags=cv2.INTER_LINEAR, borderValue=0)
    return o, np.clip(m, 0, 1)


def contact_shadow(fl: Floor, a: Asset, it: dict, pl: dict, strength: float) -> np.ndarray:
    """Oscurecimiento 0..1 del suelo: huella en perspectiva difuminada + oclusión fuerte justo en la base."""
    out = np.zeros((fl.h, fl.w), np.float32)
    if strength <= 0:
        return out
    q = footprint(fl, a, it)
    if q is None:
        return out
    w_near = float(q[1, 0] - q[0, 0])
    soft = max(1.5, w_near * 0.06)
    poly = q.copy()
    if not a.flat:          # la huella de un mueble es algo más pequeña que su ancho (patas, zócalo)
        c = poly.mean(axis=0)
        poly = c + (poly - c) * 0.92
    m = np.zeros_like(out)
    cv2.fillConvexPoly(m, np.round(poly * 4).astype(np.int32), 1.0, cv2.LINE_AA, shift=2)
    m = cv2.GaussianBlur(m, (0, 0), soft)
    s = m * (0.35 if a.flat else 0.55)
    if not a.flat:
        # oclusión: una franja fina y oscura donde el mueble toca el suelo
        x0, y0, x1, y1 = pl["box"]
        band = np.zeros_like(out)
        yb = int(round(y1))
        cv2.rectangle(band, (int(x0 + w_near * 0.04), yb - 1), (int(x1 - w_near * 0.04), yb + 1), 1.0, -1)
        band = cv2.GaussianBlur(band, (0, 0), max(1.0, w_near * 0.012))
        s = np.maximum(s, band * 0.8)
    return np.clip(s * strength / 100.0, 0, 0.85)


def _local_level(scene: np.ndarray, box) -> float:
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    H, W = scene.shape[:2]
    xa, xb = int(max(0, x0 - w * 0.5)), int(min(W, x1 + w * 0.5))
    ya, yb = int(max(0, y0 - h * 0.3)), int(min(H, y1 + h * 0.3))
    if xb - xa < 2 or yb - ya < 2:
        return float(np.median(luma(scene)))
    return float(np.median(luma(scene[ya:yb, xa:xb])))


def noise_sigma(scene: np.ndarray) -> float:
    """Ruido de la foto (desviación en lineal) en las zonas lisas, por la mediana del laplaciano."""
    g = np.sqrt(np.clip(luma(scene), 0, 1))
    lap = cv2.Laplacian(g, cv2.CV_32F)
    s = float(np.median(np.abs(lap))) / 0.6745 / np.sqrt(20.0)
    return float(np.clip(s, 0.0, 0.03))


def compose(scene: np.ndarray, placed: list[tuple[Asset, dict]], p: dict | None = None,
            seed: int = 0) -> tuple[np.ndarray, dict]:
    """Pinta los objetos (`[(Asset, {x, y, scale, flip})]`, x/y = base en 0..1) sobre la foto.
    Devuelve (imagen, informe {placed, skipped: [índices fuera del suelo], level})."""
    q = params(p)
    out = scene.astype(np.float32).copy()
    fl = Floor(scene.shape[1], scene.shape[0], q)
    rep = {"placed": 0, "skipped": []}
    if not placed:
        return out, rep
    cast = None
    if q["match"] > 0:
        import scene_light as SL
        cm, _w, frac = SL.cast_map(scene)
        if frac >= 0.03:
            cast = cv2.resize(cm, (scene.shape[1], scene.shape[0]), interpolation=cv2.INTER_LINEAR)
    sig = noise_sigma(scene) if q["grain"] else 0.0
    rng = np.random.default_rng(seed)
    order = sorted(range(len(placed)), key=lambda i: placed[i][1]["y"])     # de lejos a cerca
    for i in order:
        a, it = placed[i]
        pl = placement(fl, a, it)
        if pl is None:
            rep["skipped"].append(i)
            continue
        sh = contact_shadow(fl, a, it, pl, q["shadow"])
        out *= (1 - sh)[..., None]
        rgb, al = _warp(a, fl, pl, bool(it.get("flip")))
        if al.max() <= 0.01:
            rep["skipped"].append(i)
            continue
        t = q["match"] / 100.0
        if t > 0:
            inside = al > 0.5
            own = float(np.median(luma(rgb)[inside])) if inside.any() else 0.18
            target = _local_level(scene, pl["box"])
            gain = float(np.clip((target + 1e-3) / (own + 1e-3), 0.35, 2.5)) ** (0.6 * t)
            rgb = rgb * gain
            if cast is not None:
                rgb[..., 0] *= np.exp(cast[..., 0] * t)
                rgb[..., 2] *= np.exp(cast[..., 1] * t)
        if sig > 0:
            rgb = rgb + rng.standard_normal(rgb.shape[:2]).astype(np.float32)[..., None] * sig * \
                  np.sqrt(np.clip(rgb, 1e-4, 1))
        a3 = al[..., None]
        out = out * (1 - a3) + np.clip(rgb, 0, 1) * a3
        rep["placed"] += 1
    return np.clip(out, 0, 1), rep

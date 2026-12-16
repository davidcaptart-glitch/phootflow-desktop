"""Degradados para el proveedor Clásico: cada capa de color de `graphics_engine.vectorize` puede rellenarse con un
degradado lineal en lugar de su color plano, si explica su zona claramente mejor.

Las capas de `vectorize` van acumuladas (cada una cubre también las de encima), así que la zona que se ve de una
capa es su trazado menos los de encima. En esa zona se ajusta el color en Lab como función lineal de (x, y); la
dirección del degradado es la de más cambio (primer vector singular del jacobiano) y las paradas, un ajuste por
tramos con 5 nudos a lo largo de ella (SVG interpola en sRGB: con más paradas se nota menos). Solo se queda si el error medio (ΔE76) baja al menos `MIN_GAIN` y el
degradado recorre al menos `MIN_SPAN`: un color casi liso sigue liso. Sin Qt.
"""
from __future__ import annotations

import cv2
import numpy as np

from . import optimize as OPT

MIN_GAIN = 2.5      # ΔE medio que tiene que ganar frente al color plano
MIN_SPAN = 8.0      # ΔE entre los extremos del degradado
MIN_PIXELS = 150    # zonas más pequeñas: color plano
KNOTS = (0.0, 0.25, 0.5, 0.75, 1.0)
SAMPLE = 20000      # píxeles como mucho por zona al ajustar
MERGE_SLACK = 1.5   # ΔE medio que puede empeorar una zona al fundir dos capas en un degradado


def path_mask(d: str, w: int, h: int, per: int = 8) -> np.ndarray:
    """Relleno par-impar del trazado `d` (en px de la imagen de trabajo) como máscara booleana."""
    subs = OPT.parse(d) or []
    m = np.zeros((h, w), np.uint8)
    for s in subs:
        pts = [np.asarray([s["start"]], float)]
        q = s["start"]
        for seg in s["segs"]:
            if seg[0] == "L":
                pts.append(np.asarray([seg[1]], float))
            else:
                pts.append(OPT._bez(q, seg[1], seg[2], seg[3], per)[1:])
            q = seg[-1]
        poly = np.round(np.concatenate(pts) * 8).astype(np.int32)   # 3 bits de subpíxel
        if len(poly) < 3:
            continue
        one = np.zeros((h, w), np.uint8)
        cv2.fillPoly(one, [poly], 1, lineType=cv2.LINE_8, shift=3)
        m ^= one
    return m.astype(bool)


def visible_regions(vec: dict, w: int, h: int) -> list[np.ndarray]:
    """Zona que se ve de cada trazado (de abajo arriba, como en `vec["paths"]`)."""
    masks = [path_mask(p["d"], w, h) for p in vec["paths"]]
    covered = np.zeros((h, w), bool)
    out: list[np.ndarray] = [None] * len(masks)   # type: ignore[list-item]
    for i in range(len(masks) - 1, -1, -1):
        out[i] = masks[i] & ~covered
        covered |= masks[i]
    return out


def _to_lab(rgb: np.ndarray) -> np.ndarray:
    lab = cv2.cvtColor(rgb.reshape(-1, 1, 3).astype(np.uint8), cv2.COLOR_RGB2LAB).reshape(-1, 3).astype(np.float32)
    return lab * np.array([100 / 255, 1, 1], np.float32)


def _to_hex(lab: np.ndarray) -> str:
    v = (np.asarray(lab, np.float32) * np.array([255 / 100, 1, 1], np.float32)).clip(0, 255).astype(np.uint8)
    r, g, b = cv2.cvtColor(v.reshape(1, 1, 3), cv2.COLOR_LAB2RGB)[0, 0]
    return "#%02X%02X%02X" % (int(r), int(g), int(b))


def _hat(u: np.ndarray) -> np.ndarray:
    """Funciones sombrero de los nudos `KNOTS` (interpolación lineal por tramos)."""
    k = np.asarray(KNOTS)
    out = np.zeros((len(u), len(k)))
    for j in range(len(k)):
        if j > 0:
            seg = (u >= k[j - 1]) & (u <= k[j])
            out[seg, j] = (u[seg] - k[j - 1]) / (k[j] - k[j - 1])
        if j < len(k) - 1:
            seg = (u >= k[j]) & (u <= k[j + 1])
            out[seg, j] = np.maximum(out[seg, j], (k[j + 1] - u[seg]) / (k[j + 1] - k[j]))
    return out


def _sample(rgb, region, seed):
    ys, xs = np.nonzero(region)
    if len(xs) > SAMPLE:
        idx = np.random.default_rng(seed).choice(len(xs), SAMPLE, replace=False)
        ys, xs = ys[idx], xs[idx]
    return _to_lab(rgb[ys, xs]), np.stack([xs + 0.5, ys + 0.5], 1).astype(np.float64)


def _gradient(lab: np.ndarray, P: np.ndarray) -> tuple[dict | None, float]:
    """Mejor degradado lineal (una parada por nudo) para esos píxeles y su error medio; (None, ∞) si no hay dirección."""
    X = np.hstack([np.ones((len(P), 1)), P - P.mean(0)])
    coef, *_ = np.linalg.lstsq(X, lab, rcond=None)
    _, s, vt = np.linalg.svd(coef[1:3].T)   # jacobiano 3 × 2: Lab por unidad de x e y
    v = vt[0]
    t = P @ v
    t0, t1 = np.percentile(t, [2, 98])
    if t1 - t0 < 1e-6:
        return None, float("inf")
    u = np.clip((t - t0) / (t1 - t0), 0, 1)
    H = _hat(u)
    stops, *_ = np.linalg.lstsq(H, lab, rcond=None)
    err = float(np.linalg.norm(H @ stops - lab, axis=1).mean())
    a, b = v * t0, v * t1
    g = {"x1": float(a[0]), "y1": float(a[1]), "x2": float(b[0]), "y2": float(b[1]),
         "stops": [(float(o), _to_hex(c)) for o, c in zip(KNOTS, stops)],
         "span": float(np.linalg.norm(stops[-1] - stops[0]))}
    return g, err


def _model(rgb, region, fill: str, seed: int) -> tuple[dict | None, float, int]:
    """Lo mejor para una zona: degradado si gana lo bastante, si no el color plano. (degradado, error, píxeles)."""
    n = int(region.sum())
    if n == 0:
        return None, 0.0, 0
    lab, P = _sample(rgb, region, seed)
    flat = float(np.linalg.norm(lab - _hex_lab(fill), axis=1).mean())
    if n < MIN_PIXELS:
        return None, flat, n
    g, err = _gradient(lab, P)
    if g is None or g["span"] < MIN_SPAN or flat - err < MIN_GAIN:
        return None, flat, n
    return g, err, n


def _hex_lab(h: str) -> np.ndarray:
    return _to_lab(np.array([[int(h[i:i + 2], 16) for i in (1, 3, 5)]], np.uint8))[0]


def fit_region(rgb: np.ndarray, region: np.ndarray, seed: int = 0) -> dict | None:
    """Degradado lineal para una zona, o None si el color plano (su media) basta."""
    if region.sum() < MIN_PIXELS:
        return None
    lab, _ = _sample(rgb, region, seed)
    mean = _to_hex(lab.mean(0))
    return _model(rgb, region, mean, seed)[0]


def apply(vec: dict, rgb: np.ndarray, alpha: np.ndarray | None = None) -> tuple[dict, list[dict | None], int]:
    """Degradados para las capas de `vec` (`rgb` se lleva a la resolución de su viewbox). Además funde capas
    seguidas que son un mismo degradado partido en franjas por el k-medias: quitar una capa deja ver la de debajo
    en su zona (son acumuladas), así que se quita si un degradado sobre las dos zonas explica el color casi tan
    bien como los dos modelos por separado (`MERGE_SLACK`). Devuelve (vec, degradados, capas fundidas)."""
    w, h = (int(round(v)) for v in vec["viewbox"])
    if rgb.shape[1] != w or rgb.shape[0] != h:
        rgb = cv2.resize(rgb, (w, h), interpolation=cv2.INTER_AREA)
        if alpha is not None:
            alpha = cv2.resize(alpha, (w, h), interpolation=cv2.INTER_AREA)
    paths = list(vec["paths"])
    vis = visible_regions(vec, w, h)
    if alpha is not None:
        vis = [r & (alpha > 127) for r in vis]
    models = [_model(rgb, r, p["fill"], i) for i, (p, r) in enumerate(zip(paths, vis))]
    merged = 0
    i = len(paths) - 1
    while i >= 1:
        (_, ea, na), (_, eb, nb) = models[i - 1], models[i]
        if na and nb:
            union = vis[i - 1] | vis[i]
            lab, P = _sample(rgb, union, i)
            g, err = _gradient(lab, P)
            if g is not None and g["span"] >= MIN_SPAN and err <= (ea * na + eb * nb) / (na + nb) + MERGE_SLACK:
                vis[i - 1] = union
                models[i - 1] = (g, err, na + nb)
                del paths[i], vis[i], models[i]
                merged += 1
                i = min(i, len(paths) - 1)   # la de debajo puede fundirse también con la siguiente
                continue
        i -= 1
    return {**vec, "paths": paths}, [m[0] for m in models], merged


def fit(vec: dict, rgb: np.ndarray, alpha: np.ndarray | None = None) -> list[dict | None]:
    """Un degradado (o None) por trazado de `vec`, sin fundir capas."""
    w, h = (int(round(v)) for v in vec["viewbox"])
    if rgb.shape[1] != w or rgb.shape[0] != h:
        rgb = cv2.resize(rgb, (w, h), interpolation=cv2.INTER_AREA)
        if alpha is not None:
            alpha = cv2.resize(alpha, (w, h), interpolation=cv2.INTER_AREA)
    regions = visible_regions(vec, w, h)
    if alpha is not None:
        regions = [r & (alpha > 127) for r in regions]
    return [_model(rgb, r, p["fill"], i)[0] for i, (p, r) in enumerate(zip(vec["paths"], regions))]


def svg(vec: dict, grads: list[dict | None]) -> str:
    """Como `graphics_engine.vector_svg`, con los degradados en <defs> (userSpaceOnUse, unidades del viewbox)."""
    vw, vh = vec["viewbox"]
    f = lambda v: f"{v:.2f}".rstrip("0").rstrip(".")  # noqa: E731
    defs, body = [], []
    for i, (p, g) in enumerate(zip(vec["paths"], grads)):
        fill = p["fill"]
        if g:
            gid = f"pfg{i}"
            stops = "".join(f'<stop offset="{o:g}" stop-color="{c}"/>' for o, c in g["stops"])
            defs.append(f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse" x1="{f(g["x1"])}" '
                        f'y1="{f(g["y1"])}" x2="{f(g["x2"])}" y2="{f(g["y2"])}">{stops}</linearGradient>')
            fill = f"url(#{gid})"
        body.append(f'  <path fill="{fill}" fill-rule="evenodd" d="{p["d"]}"/>')
    d = ("<defs>" + "".join(defs) + "</defs>\n") if defs else ""
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vw} {vh}">\n'
            + d + "\n".join(body) + "\n</svg>\n")

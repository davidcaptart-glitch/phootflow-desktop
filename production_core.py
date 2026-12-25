"""Núcleo del motor de producción sin documentos de Flow ni Qt (H5a de la hoja de ruta).

`production.py` trabaja sobre documentos de Flow/Graphics; lo que no depende de ellos está aquí para que lo usen
los workspaces que trabajan con imágenes sueltas y planchas (DTF PRODUCTION primero, luego SIGNAGE, TATTOO y
FASHION fase 6). `production.py` importa de aquí sus unidades, niveles e incidencias, y el contorno desde el alfa.

- Unidades físicas y resolución efectiva de un raster a su tamaño impreso (nunca se confunden píxeles con mm).
- Incidencias con el formato del preflight (`level`, `code`, `message`) ampliado con `where`, `why` y `fix`
  (qué ocurre, dónde, por qué importa y cómo arreglarlo).
- Transparencias: estadística del alfa y contorno exterior de lo opaco con un margen (corte, separación).
"""
from __future__ import annotations

import numpy as np

MM_PER_IN = 25.4
PT_PER_MM = 72.0 / MM_PER_IN
UNITS = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": MM_PER_IN, "pt": 1 / PT_PER_MM}

ERROR, WARNING, INFO = "error", "warning", "info"
LEVELS = {ERROR: "Error", WARNING: "Aviso", INFO: "Recomendación"}
_ORDER = {ERROR: 0, WARNING: 1, INFO: 2}


# ------------------------------------------------------------------ unidades y resolución
def to_mm(v: float, unit: str) -> float:
    return float(v) * UNITS[unit]


def from_mm(v: float, unit: str) -> float:
    return float(v) / UNITS[unit]


def px_for_mm(mm: float, dpi: float) -> int:
    """Píxeles que hacen falta para `mm` a `dpi`."""
    return max(1, int(round(float(mm) / MM_PER_IN * float(dpi))))


def mm_for_px(px: float, dpi: float) -> float:
    return float(px) / max(float(dpi), 1e-6) * MM_PER_IN


def effective_dpi(px_w: float, px_h: float, w_mm: float, h_mm: float) -> float | None:
    """Resolución efectiva de un raster de px_w × px_h impreso a w_mm × h_mm: la del lado más pobre (si la
    proporción no coincide, la imagen se estira y ese lado manda). None sin tamaño."""
    if not (px_w and px_h and w_mm and h_mm) or w_mm <= 0 or h_mm <= 0:
        return None
    return min(float(px_w) / (w_mm / MM_PER_IN), float(px_h) / (h_mm / MM_PER_IN))


# ------------------------------------------------------------------ incidencias
def n_of(n: int, one: str, many: str) -> str:
    """«1 copia», «3 copias»."""
    return f"{n} {one if n == 1 else many}"


def issue(level: str, code: str, message: str, where: str = "", why: str = "", fix: str = "", **ctx) -> dict:
    """Incidencia del preflight. `ctx` lleva datos para la interfaz (id del diseño, página, valor medido…)."""
    if level not in LEVELS:
        raise ValueError(level)
    return dict(ctx, level=level, code=code, message=message, where=where, why=why, fix=fix)


def sort_issues(issues: list[dict]) -> list[dict]:
    return sorted(issues, key=lambda i: _ORDER.get(i["level"], 3))


def summary(issues: list[dict]) -> dict:
    return {lv: sum(1 for i in issues if i["level"] == lv) for lv in (ERROR, WARNING, INFO)}


def worst(issues: list[dict]) -> str | None:
    s = summary(issues)
    return next((lv for lv in (ERROR, WARNING, INFO) if s[lv]), None)


# ------------------------------------------------------------------ transparencias
def alpha_stats(alpha: np.ndarray, lo: int = 8, hi: int = 247) -> dict:
    """Cómo es el alfa (uint8): fracciones transparente/semitransparente/opaca, sobre todo y sobre lo visible,
    y la caja de lo visible [x0, y0, x1, y1) (None si no hay nada)."""
    a = np.asarray(alpha)
    n = max(1, a.size)
    clear = a <= lo
    solid = a >= hi
    semi = ~clear & ~solid
    visible = ~clear
    ys, xs = np.nonzero(visible)
    bbox = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1] if len(xs) else None
    nv = max(1, int(visible.sum()))
    return {"transparent": float(clear.sum()) / n, "semi": float(semi.sum()) / n, "opaque": float(solid.sum()) / n,
            "semi_of_visible": float(semi.sum()) / nv, "bbox": bbox, "has_alpha": bool(clear.any() or semi.any())}


def alpha_outline(alpha: np.ndarray, offset_px: float = 0.0, threshold: int = 24, min_area: float = 16.0,
                  simplify: float = 0.8, holes: bool = False) -> list[np.ndarray]:
    """Contornos exteriores de lo opaco (alfa > threshold) dilatados `offset_px`, en px de `alpha`. Para líneas de
    corte, separaciones mínimas y colocación por forma. Polígonos (N, 2) float. Con `holes`, también los de los huecos de
    dentro."""
    import cv2
    off = max(0, int(round(offset_px)))
    pad = off + 4
    m = cv2.copyMakeBorder((np.asarray(alpha) > threshold).astype(np.uint8) * 255, pad, pad, pad, pad,
                           cv2.BORDER_CONSTANT, value=0)
    if off:
        m = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * off + 1, 2 * off + 1)))
    cs, _ = cv2.findContours(m, cv2.RETR_CCOMP if holes else cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    for c in cs:
        if cv2.contourArea(c) < min_area:
            continue
        p = cv2.approxPolyDP(c, simplify, True).reshape(-1, 2).astype(np.float64) - pad
        if len(p) >= 3:
            out.append(p)
    return out

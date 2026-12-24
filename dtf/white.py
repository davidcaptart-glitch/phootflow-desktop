"""Máscara de tinta blanca de DTF PRODUCTION (sin Qt). Diseño en docs/dtf_production_auditoria.md §6.

Entrada: el diseño **preparado** (RGBA uint8, dtf/prep.py) y cuántos px hay por mm en esa imagen; así los
parámetros en mm valen igual en la vista previa reducida que a resolución completa. Salida: máscara uint8
(255 = blanco a toda densidad, 0 = sin blanco). Nada se guarda en el original: los ajustes viven en el trabajo
(`doc["white"]`) y, si se cambian para un diseño, en `design["white"]` (solo las claves cambiadas).

No hay valores universales de blanco: dependen de la tinta, el film, el polvo, la prenda y el RIP. `DEFAULTS` son
un **punto de partida** para probar, no una recomendación; lo que diga el perfil del taller (dtf/profile.py) manda.

Pasos, en este orden:
1. Quitar del diseño lo que es del color de la prenda (opcional, `knockout`): sin tinta ni blanco, se ve la prenda.
2. Qué lleva blanco según el alfa (`alpha_threshold`) y qué se hace con las semitransparencias (`semi`):
   `threshold` (sólido o nada), `halftone` (trama de puntos binaria con lineatura y ángulo) o `keep` (blanco
   proporcional; solo si el RIP lo admite).
3. Encoger (`choke_mm` > 0) o engordar (< 0) el blanco, sin estrechar los trazos más finos que `min_line_mm`.
4. Retoques a mano (`edits`): trazos de pincel que suman o restan, en coordenadas 0..1 del diseño preparado.
5. Densidad (0–100 %).
"""
from __future__ import annotations

import copy
import math

import numpy as np

import production_core as PC
from textos import coma

SEMI_MODES = {"threshold": "Sólido o nada (umbral)", "halftone": "Semitono (trama de puntos)",
              "keep": "Blanco proporcional (solo si el RIP lo admite)"}
DEFAULTS = {"alpha_threshold": 128, "semi": "threshold", "lpi": 45.0, "angle": 22.5, "choke_mm": 0.0,
            "min_line_mm": 0.0, "density": 100, "knockout": False, "garment": "#000000", "knockout_tol": 12.0,
            "edits": []}
LIMITS = {"alpha_threshold": (1, 254), "lpi": (10.0, 150.0), "angle": (0.0, 90.0), "choke_mm": (-3.0, 3.0),
          "min_line_mm": (0.0, 5.0), "density": (0, 100), "knockout_tol": (1.0, 60.0)}
MAX_EDITS = 400


# ------------------------------------------------------------------ ajustes
def _hex(v) -> str | None:
    if isinstance(v, str) and len(v) == 7 and v[0] == "#":
        try:
            int(v[1:], 16)
            return v.upper()
        except ValueError:
            return None
    return None


def _edit(e) -> dict | None:
    if not isinstance(e, dict) or e.get("mode") not in ("add", "sub"):
        return None
    pts = []
    for p in e.get("pts") or []:
        try:
            x, y = float(p[0]), float(p[1])
        except (TypeError, ValueError, IndexError):
            continue
        if math.isfinite(x) and math.isfinite(y):
            pts.append([round(min(max(x, -0.1), 1.1), 5), round(min(max(y, -0.1), 1.1), 5)])
    try:
        r = min(max(float(e.get("r_mm", 1.0)), 0.05), 50.0)
    except (TypeError, ValueError):
        r = 1.0
    return {"mode": e["mode"], "r_mm": r, "pts": pts[:2000]} if pts else None


def clean(s, partial: bool = False) -> dict:
    """Sanea ajustes leídos de disco. `partial`: solo las claves presentes (lo que un diseño cambia)."""
    s = s if isinstance(s, dict) else {}
    out = {} if partial else copy.deepcopy(DEFAULTS)
    for k, dv in DEFAULTS.items():
        if k not in s:
            continue
        v = s[k]
        if k == "semi":
            if v in SEMI_MODES:
                out[k] = v
        elif k == "knockout":
            out[k] = bool(v)
        elif k == "garment":
            if _hex(v):
                out[k] = _hex(v)
        elif k == "edits":
            out[k] = [e for e in (_edit(x) for x in (v or [])) if e][-MAX_EDITS:]
        else:
            try:
                f = float(v)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(f):
                continue
            lo, hi = LIMITS[k]
            f = min(max(f, lo), hi)
            out[k] = int(round(f)) if isinstance(dv, int) else f
    return out


def effective(job_white: dict | None, design_white: dict | None, base: dict | None = None) -> dict:
    """Lo que vale para un diseño: punto de partida ⊕ `base` (lo dicho por el taller) ⊕ trabajo ⊕ diseño. Los retoques
    a mano son solo del diseño."""
    s = clean(base)
    s.update(clean(job_white, partial=True))
    s["edits"] = []
    s.update(clean(design_white, partial=True))
    return s


# ------------------------------------------------------------------ piezas
def _lab(rgb: np.ndarray) -> np.ndarray:
    import cv2
    return cv2.cvtColor(np.ascontiguousarray(rgb, np.float32) / 255.0, cv2.COLOR_RGB2Lab)


def knockout_mask(rgba: np.ndarray, garment: str, tol: float) -> np.ndarray:
    """Píxeles visibles del color de la prenda (ΔE76 < tol): no llevan tinta ni blanco."""
    g = np.array([[[int(garment[1:3], 16), int(garment[3:5], 16), int(garment[5:7], 16)]]], np.float32)
    d = np.linalg.norm(_lab(rgba[..., :3]) - _lab(g)[0, 0], axis=2)
    return (d < tol) & (rgba[..., 3] > 8)


def halftone(coverage: np.ndarray, cell_px: float, angle: float) -> np.ndarray:
    """Trama binaria de puntos redondos: `coverage` 0..1 → bool (True = punto). Celda en px, ángulo en grados.
    El área del punto sigue a la cobertura (centro de la celda = umbral más bajo)."""
    h, w = coverage.shape
    cell = max(2.0, float(cell_px))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    a = math.radians(angle)
    u = (xx * math.cos(a) + yy * math.sin(a)) / cell
    v = (-xx * math.sin(a) + yy * math.cos(a)) / cell
    du, dv = u - np.floor(u) - 0.5, v - np.floor(v) - 0.5
    d = np.hypot(du, dv)                          # 0 en el centro … 0,707 en la esquina
    # umbral = fracción de la celda que cubre un punto de radio d (círculo hasta 0,5; después llena las esquinas)
    t = np.where(d <= 0.5, math.pi * d * d, 1.0 - (0.7071 - d) / (0.7071 - 0.5) * (1.0 - math.pi / 4))
    return coverage > t


def _disk(r: int):
    import cv2
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))


def choke(mask: np.ndarray, px: float, keep_px: float = 0.0) -> np.ndarray:
    """Encoge (px > 0) o engorda (px < 0) una máscara uint8. Con `keep_px`, lo que mide menos de ancho no se
    estrecha (un trazo fino desaparecería)."""
    import cv2
    r = int(round(abs(px)))
    if r < 1:
        return mask
    if px < 0:
        return cv2.dilate(mask, _disk(r))
    out = cv2.erode(mask, _disk(r))
    if keep_px >= 1:
        solid = (mask > 0).astype(np.uint8)
        k = max(1, int(round(keep_px / 2)))
        wide = cv2.dilate(cv2.erode(solid, _disk(k)), _disk(k)) > 0     # lo que sobrevive a una apertura
        thin = (solid > 0) & ~wide
        out = np.where(thin, mask, out)
    return out


def paint_edits(mask: np.ndarray, edits: list[dict], px_per_mm: float) -> np.ndarray:
    import cv2
    if not edits:
        return mask
    h, w = mask.shape
    out = mask.copy()
    for e in edits:
        r = max(1, int(round(e["r_mm"] * px_per_mm)))
        val = 255 if e["mode"] == "add" else 0
        pts = [(int(round(x * w)), int(round(y * h))) for x, y in e["pts"]]
        if len(pts) == 1:
            cv2.circle(out, pts[0], r, val, -1, cv2.LINE_8)
        for a, b in zip(pts, pts[1:]):
            cv2.line(out, a, b, val, 2 * r + 1, cv2.LINE_8)
    return out


# ------------------------------------------------------------------ máscara
class White:
    """Resultado: la máscara, el diseño de color tras quitar lo del color de la prenda y unas cifras."""

    def __init__(self, mask: np.ndarray, color: np.ndarray, knocked: np.ndarray, px_per_mm: float, s: dict):
        self.mask = mask
        self.color = color
        self.knocked = knocked
        self.px_per_mm = px_per_mm
        self.settings = s

    @property
    def stats(self) -> dict:
        ppm2 = max(self.px_per_mm, 1e-6) ** 2
        visible = int((self.color[..., 3] > 8).sum())
        ink = float(self.mask.sum()) / 255.0
        return {"white_mm2": ink / ppm2, "visible_mm2": visible / ppm2,
                "white_of_visible": ink / max(1, visible), "knocked_mm2": int(self.knocked.sum()) / ppm2,
                "partial": float(((self.mask > 0) & (self.mask < 255)).mean())}


def build(rgba: np.ndarray, settings: dict, px_per_mm: float, semi: tuple[int, int] = (8, 247)) -> White:
    """La máscara de blanco de un diseño preparado. `px_per_mm` = px de esta imagen por mm impreso; `semi` = hasta qué
    alfa no es nada y desde cuál es sólido (los del perfil del taller)."""
    lo, hi = semi
    s = clean(settings)
    a = rgba[..., 3]
    color = rgba
    knocked = np.zeros(a.shape, bool)
    if s["knockout"]:
        knocked = knockout_mask(rgba, s["garment"], s["knockout_tol"])
        if knocked.any():
            color = rgba.copy()
            color[knocked, 3] = 0
            a = color[..., 3]
    if s["semi"] == "keep":
        mask = np.where(a <= lo, 0, a).astype(np.uint8)
    elif s["semi"] == "halftone":
        cell = px_per_mm * PC.MM_PER_IN / s["lpi"]          # px por celda: lineatura en líneas por pulgada
        cov = a.astype(np.float32) / 255.0
        dots = halftone(cov, cell, s["angle"])
        mask = np.where(a >= hi, 255, np.where(a <= lo, 0, np.where(dots, 255, 0))).astype(np.uint8)
    else:
        mask = np.where(a >= s["alpha_threshold"], 255, 0).astype(np.uint8)
    mask = choke(mask, s["choke_mm"] * px_per_mm, s["min_line_mm"] * px_per_mm)
    mask = paint_edits(mask, s["edits"], px_per_mm)
    if s["density"] < 100:
        mask = (mask.astype(np.float32) * (s["density"] / 100.0) + 0.5).astype(np.uint8)
    return White(mask, color, knocked, px_per_mm, s)


def px_per_mm(img_w: int, size_mm) -> float:
    return img_w / max(float(size_mm[0]), 1e-6) if size_mm else 300.0 / PC.MM_PER_IN


# ------------------------------------------------------------------ vistas
def _rgb(hexc: str) -> np.ndarray:
    return np.array([int(hexc[1:3], 16), int(hexc[3:5], 16), int(hexc[5:7], 16)], np.float32)


def view(w: White, mode: str, garment: str = "#000000") -> np.ndarray:
    """RGBA uint8 para enseñar: `mask` (blanco sobre gris oscuro), `combined` (sobre la prenda: la tinta de color
    encima del blanco; sin blanco, el color se mezcla con la prenda) u `original`."""
    h, wd = w.mask.shape
    if mode == "mask":
        g = np.full((h, wd, 3), 40, np.float32)
        m = w.mask.astype(np.float32)[..., None] / 255.0
        out = g * (1 - m) + 255.0 * m
        return np.dstack([out.astype(np.uint8), np.full((h, wd), 255, np.uint8)])
    if mode == "combined":
        base = np.broadcast_to(_rgb(garment), (h, wd, 3)).astype(np.float32)
        m = w.mask.astype(np.float32)[..., None] / 255.0
        under = base * (1 - m) + 255.0 * m                   # lo que hay debajo de la tinta de color
        a = w.color[..., 3:4].astype(np.float32) / 255.0
        out = w.color[..., :3].astype(np.float32) * a + under * (1 - a)
        # sin blanco debajo, la tinta de color se ve apagada sobre una prenda oscura (aproximación multiplicativa)
        dull = (w.color[..., :3].astype(np.float32) * base / 255.0)
        out = np.where((m < 0.5) & (a > 0.03), dull * a + base * (1 - a), out)
        return np.dstack([np.clip(out, 0, 255).astype(np.uint8), np.full((h, wd), 255, np.uint8)])
    return w.color


# ------------------------------------------------------------------ revisión
def issues(design: dict, w: White, min_line_mm: float = 0.3) -> list[dict]:
    """Incidencias del blanco del diseño (formato de production_core)."""
    name, did = design.get("name", ""), design.get("id")
    s, st = w.settings, w.stats
    out = []

    def add(level, code, msg, why, fix, **kw):
        out.append(PC.issue(level, code, msg, where=name, why=why, fix=fix, design=did, **kw))
    if st["visible_mm2"] > 0 and st["white_mm2"] < 0.01 * st["visible_mm2"] and s["density"] > 0:
        add(PC.WARNING, "no_white", "El diseño casi no lleva blanco.", "Sobre una prenda que no sea blanca los "
            "colores saldrán apagados o no se verán.", "Revisa el umbral de alfa o quita «Sin blanco bajo el color "
            "de la prenda».")
    if s["semi"] == "keep" and st["partial"] > 0:
        add(PC.WARNING, "keep_semi", "Blanco proporcional en las semitransparencias.", "Solo funciona si el RIP y la "
            "impresora imprimen blanco a media densidad; si no, se redondea y cambia el borde.",
            "Compruébalo con tu RIP o usa «Semitono».")
    if s["semi"] == "halftone" and s["lpi"] > 80:
        add(PC.INFO, "fine_screen", f"Trama fina ({coma(s['lpi']):g} lpp).", "Los puntos muy pequeños pueden no fijar el "
            "polvo o caerse al lavar.", "Prueba primero en un retal.")
    if s["choke_mm"] > 0:
        thin = _thinnest_mm(w)
        if thin is not None and thin < max(min_line_mm, 2 * s["choke_mm"]) and s["min_line_mm"] <= 0:
            add(PC.WARNING, "thin_lost", f"Hay trazos de unos {coma(thin):.2f} mm: con {coma(s['choke_mm']):g} mm de encogido "
                "pueden quedarse sin blanco.", "Sin blanco debajo, el trazo sale transparente o apagado.",
                "Sube «Conservar trazos de menos de» por encima de ese grosor.", value=thin)
    if s["choke_mm"] < 0:
        add(PC.INFO, "spread", f"El blanco sobresale {coma(-s['choke_mm']):g} mm del color.", "Asoma un filo blanco "
            "alrededor del diseño.", "Úsalo solo si el registro de tu impresora lo necesita.")
    if st["knocked_mm2"] > 0:
        add(PC.INFO, "knockout", f"{coma(st['knocked_mm2'] / 100):.1f} cm² del color de la prenda quedan sin tinta.",
            "Se ve la prenda: tacto más suave y menos tinta, pero el tono depende de la prenda real.",
            "Comprueba el color de la prenda.")
    if s["density"] < 100:
        add(PC.INFO, "density", f"Blanco al {s['density']} %.", "Menos opacidad bajo el color.",
            "Ajusta según tu tinta y tu prenda.")
    return PC.sort_issues(out)


def _thinnest_mm(w: White) -> float | None:
    """Grosor aproximado de los trazos más finos del diseño (percentil bajo del eje medial)."""
    import cv2
    solid = (w.color[..., 3] >= 128).astype(np.uint8)
    if not solid.any():
        return None
    dist = cv2.distanceTransform(solid, cv2.DIST_L2, 3)
    # crestas = eje medial aproximado: máximos locales de la distancia
    ridge = (dist >= cv2.dilate(dist, np.ones((3, 3), np.uint8)) - 1e-3) & (dist > 0.5)
    if not ridge.any():
        return None
    return float(np.percentile(dist[ridge], 5)) * 2 / max(w.px_per_mm, 1e-6)


# ------------------------------------------------------------------ guardar
def save_mask(mask: np.ndarray, path: str, dpi: float, ink_black: bool = False) -> str:
    """PNG en grises de la máscara (255 = blanco; con `ink_black`, negro = tinta, como piden algunos RIP).
    Formato de canal plano con nombre: no, hasta verificarlo con un RIP (fase 7)."""
    from PIL import Image
    m = 255 - mask if ink_black else mask
    Image.fromarray(np.ascontiguousarray(m), "L").save(path, "PNG", dpi=(dpi, dpi))
    return path

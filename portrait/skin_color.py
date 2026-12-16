"""PORTRAIT STUDIO, color de piel (sin Qt).

No hay revelado propio: todo se corrige con la **temperatura, el matiz y la exposición de STUDIO** de cada foto
(`<carpeta>/.phootflow/studio/<foto>.json`), que es donde el fotógrafo los volvería a tocar. El balance de Studio
(`studio_engine._wb_gains`) multiplica el RGB lineal antes de la curva, así que la temperatura y el matiz que
llevan la piel a un color dado se calculan de forma exacta a partir de la piel en lineal, sin probar a ciegas.

- `skin_sample`: la piel de la cara (frente y mejillas, sin sombras duras ni brillos) en RGB lineal tal como se
  disparó, y cómo se ve con los ajustes actuales (Lab, tono `hue` en grados).
- `correction`: si el tono de la piel cae fuera de la franja habitual (`SKIN_HUE`, demasiado magenta o demasiado
  verde/amarilla), la temperatura y el matiz que la devuelven **al borde** de la franja, con la misma luz y la
  misma saturación. Dentro de la franja no se toca: no se iguala a nadie a un tono «ideal».
- `match`: los ajustes que dejan la piel de una foto como la de la foto de referencia (color, y si se pide la luz
  con la exposición): igualar la sesión.
- `apply`/`undo`: escriben solo `temp`, `tint` y `exposure` en el archivo de Studio y guardan el texto anterior.
"""
from __future__ import annotations

import json
import math
import os

import numpy as np

import ratings as RT

SKIN_HUE = (38.0, 64.0)   # tono (h_ab en Lab, grados) en el que cae la piel de cualquier persona bien equilibrada
MARGIN = 2.0              # se corrige hasta este margen dentro de la franja
KEYS = ("temp", "tint", "exposure")
# puntos de la cara en sus ejes (s: anchos de cara; t: distancia ojos-boca) y radio, donde se mide la piel
SPOTS = ((0.0, -0.75, 0.09), (-0.24, 0.55, 0.07), (0.24, 0.55, 0.07))


def _wb(temp: float, tint: float) -> np.ndarray:
    import studio_engine as SE
    return np.asarray(SE._wb_gains(float(temp), float(tint)), np.float64)


def _srgb(x):
    x = np.clip(np.asarray(x, np.float64), 0, 1)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)


def _lin(x):
    x = np.clip(np.asarray(x, np.float64), 0, 1)
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def lab_of(lin_rgb) -> np.ndarray:
    import cv2
    px = np.asarray(_srgb(lin_rgb), np.float32).reshape(1, 1, 3)
    return cv2.cvtColor(px, cv2.COLOR_RGB2Lab)[0, 0].astype(np.float64)


def lin_of_lab(lab) -> np.ndarray:
    import cv2
    px = np.asarray(lab, np.float32).reshape(1, 1, 3)
    return _lin(np.clip(cv2.cvtColor(px, cv2.COLOR_Lab2RGB)[0, 0], 0, 1))


def hue_chroma(lab) -> tuple[float, float]:
    return math.degrees(math.atan2(lab[2], lab[1])) % 360, math.hypot(lab[1], lab[2])


def skin_from(lin: np.ndarray, pts: np.ndarray) -> np.ndarray | None:
    """RGB lineal de la piel (mediana de frente y mejillas, sin el 20 % más oscuro ni el 10 % más claro)."""
    from portrait.lighting import _face_coords, _disc, axes
    ax = axes(np.asarray(pts, np.float32))
    s, t = _face_coords(lin.shape, ax)
    m = np.zeros(lin.shape[:2], bool)
    for s0, t0, r in SPOTS:
        m |= _disc(s, t, ax, s0, t0, r)
    px = lin[m][:, :3].astype(np.float64)
    if len(px) < 30:
        return None
    y = px @ np.array([0.2126, 0.7152, 0.0722])
    lo, hi = np.percentile(y, 20), np.percentile(y, 90)
    keep = px[(y >= lo) & (y <= hi)]
    if len(keep) < 15:
        return None
    return np.median(keep, axis=0)


def describe(raw: np.ndarray, s: dict) -> dict:
    """Cómo se ve la piel `raw` (lineal como se disparó) con los ajustes de Studio `s`."""
    seen = raw * _wb(s.get("temp", 0), s.get("tint", 0)) * 2.0 ** float(s.get("exposure", 0))
    lab = lab_of(seen)
    h, c = hue_chroma(lab)
    state = "ok"
    if c >= 6:   # en el círculo de tonos: por debajo de la franja = hacia el magenta, por encima = hacia el verde
        mid, half = (SKIN_HUE[0] + SKIN_HUE[1]) / 2, (SKIN_HUE[1] - SKIN_HUE[0]) / 2
        d = (h - mid + 180) % 360 - 180
        if d < -half:
            state = "magenta"
        elif d > half:
            state = "green"
    return {"raw": raw.tolist(), "lab": [round(float(v), 1) for v in lab], "hue": round(h, 1),
            "chroma": round(c, 1), "state": state, "temp": float(s.get("temp", 0)),
            "tint": float(s.get("tint", 0)), "exposure": float(s.get("exposure", 0))}


STATE_TEXT = {"ok": "El tono de la piel está dentro de lo habitual: no hace falta corregirlo.",
              "magenta": "La piel tira a magenta o rosa (luz o balance con demasiado magenta).",
              "green": "La piel tira a verde o amarillo (balance o luz verdosa, p. ej. fluorescentes o follaje)."}


def solve_wb(raw: np.ndarray, target_lin: np.ndarray) -> tuple[float, float]:
    """Temperatura y matiz de Studio que dan a `raw` el color (no la luz) de `target_lin`. Exacto: los
    multiplicadores son r = 2^(0,45·T + 0,30·G), b = 2^(−0,45·T + 0,30·G) respecto al verde (T, G en ±1)."""
    raw = np.maximum(np.asarray(raw, np.float64), 1e-6)
    tg = np.maximum(np.asarray(target_lin, np.float64), 1e-6)
    X = math.log2((tg[0] / tg[1]) / (raw[0] / raw[1]))
    Y = math.log2((tg[2] / tg[1]) / (raw[2] / raw[1]))
    T = (X - Y) / 0.9
    G = (X + Y) / 0.6
    return float(np.clip(T * 100, -100, 100)), float(np.clip(G * 100, -100, 100))


def _luma(x) -> float:
    return float(np.dot(np.asarray(x, np.float64), [0.2126, 0.7152, 0.0722]))


def correction(info: dict) -> dict | None:
    """Ajustes (temp, tint; la exposición no cambia) que llevan la piel al borde de `SKIN_HUE`. None si ya está."""
    if info["state"] == "ok":
        return None
    L = info["lab"][0]
    c = info["chroma"]
    goal = SKIN_HUE[0] + MARGIN if info["state"] == "magenta" else SKIN_HUE[1] - MARGIN
    ga = c * math.cos(math.radians(goal))
    gb = c * math.sin(math.radians(goal))
    target = lin_of_lab([L, ga, gb])
    T, G = solve_wb(np.asarray(info["raw"]), target)
    raw = np.asarray(info["raw"])
    ev0 = info["exposure"]
    # mismo brillo de piel que antes (el balance de Studio conserva la luminancia, salvo redondeos)
    y_now = _luma(raw * _wb(info["temp"], info["tint"]))
    y_new = _luma(raw * _wb(T, G))
    ev = ev0 + math.log2(max(y_now, 1e-6) / max(y_new, 1e-6))
    return {"temp": int(round(T)), "tint": int(round(G)), "exposure": round(float(np.clip(ev, -5, 5)), 2)}


def match(ref: dict, info: dict, light: bool = True) -> dict:
    """Ajustes que dejan la piel `info` como la de `ref` (color; con `light`, también su luz)."""
    ref_raw, raw = np.asarray(ref["raw"]), np.asarray(info["raw"])
    target = ref_raw * _wb(ref["temp"], ref["tint"])
    T, G = solve_wb(raw, target)
    ev = info["exposure"]
    if light:
        y_ref = _luma(target) * 2.0 ** ref["exposure"]
        y_new = _luma(raw * _wb(T, G))
        ev = math.log2(max(y_ref, 1e-6) / max(y_new, 1e-6))
    return {"temp": int(round(T)), "tint": int(round(G)), "exposure": round(float(np.clip(ev, -5, 5)), 2)}


# ------------------------------------------------------------------ fotos

def studio_settings(path: str) -> dict:
    import studio_engine as SE
    folder = os.path.dirname(os.path.abspath(path))
    return SE.load(folder, path) or SE.new_settings()


def sample_photo(path: str, max_px: int = 1024) -> dict | None:
    """La piel de la cara más grande de la foto, descrita con sus ajustes de Studio. None sin cara."""
    import cv2
    import engine as E
    import masks as M
    s = studio_settings(path)
    lin = E.load_linear(path, half=True)
    f = min(1.0, max_px / max(lin.shape[:2]))
    if f < 1:
        lin = cv2.resize(lin, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    view = _srgb(np.clip(lin * _wb(s["temp"], s["tint"]) * 2.0 ** float(s["exposure"]), 0, 1)).astype(np.float32)
    faces = M.faces_scaled(view, key=path + "#skin", work_px=1024)
    if not faces:
        return None
    pts = max(faces, key=lambda p: float(np.ptp(p[:, 0])))
    raw = skin_from(lin, pts)
    return None if raw is None else describe(raw, s)


def _text(path: str) -> str | None:
    try:
        with open(RT.settings_path(path), encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return None


def apply(path: str, changes: dict) -> tuple:
    """Escribe `temp`/`tint`/`exposure` en el archivo de Studio de la foto (lo demás se queda). Devuelve
    (ruta, texto anterior | None) para `undo`."""
    before = _text(path)
    try:
        d = json.loads(before) if before else {}
    except ValueError:
        d = {}
    d = d if isinstance(d, dict) else {}
    d.update({k: changes[k] for k in KEYS if k in changes})
    p = RT.settings_path(path)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False)
    os.replace(p + ".tmp", p)
    return path, before


def undo(entries: list) -> None:
    for path, before in reversed([e for e in entries if e]):
        p = RT.settings_path(path)
        if before is None:
            try:
                os.remove(p)
            except OSError:
                pass
        else:
            with open(p + ".tmp", "w", encoding="utf-8") as fh:
                fh.write(before)
            os.replace(p + ".tmp", p)


def correct_many(paths: list[str], progress=None, cancel=lambda: False) -> tuple[list, list, int]:
    """Corrige la dominante de la piel en cada foto que la tenga. (entradas, errores, sin cambio)."""
    entries, errors, same = [], [], 0
    for i, p in enumerate(paths):
        if cancel():
            break
        try:
            info = sample_photo(p)
            fix = correction(info) if info else None
            if fix:
                entries.append(apply(p, fix))
            else:
                same += 1
        except Exception as e:
            errors.append((p, f"{type(e).__name__}: {e}"))
        if progress:
            progress(i + 1, len(paths))
    return entries, errors, same


def match_many(ref_path: str, paths: list[str], light: bool = True, progress=None,
               cancel=lambda: False) -> tuple[list, list, int]:
    """Iguala la piel de `paths` a la de `ref_path`. (entradas, errores, sin cara)."""
    ref = sample_photo(ref_path)
    if ref is None:
        raise ValueError("La foto de referencia no tiene una cara en la que medir la piel")
    entries, errors, skipped = [], [], 0
    todo = [p for p in paths if os.path.abspath(p) != os.path.abspath(ref_path)]
    for i, p in enumerate(todo):
        if cancel():
            break
        try:
            info = sample_photo(p)
            if info is None:
                skipped += 1
            else:
                entries.append(apply(p, match(ref, info, light)))
        except Exception as e:
            errors.append((p, f"{type(e).__name__}: {e}"))
        if progress:
            progress(i + 1, len(todo))
    return entries, errors, skipped

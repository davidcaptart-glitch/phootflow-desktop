"""Propuestas de color para una marca (sin Qt salvo para pintar logos vectoriales).

Son **propuestas revisables**, nunca cambios: cada una dice de dónde sale (`kind`, `why`) y solo entra en la marca
si se acepta (`accept`), con deshacer en la vista. Todo es **calculado** (armonías en HSL, colores dominantes con
k-means en Lab, variantes que cumplen el contraste WCAG); no hay IA generativa ni se envía nada fuera del equipo.

    {"id", "kind", "name", "colors": ["#RRGGBB"], "why", "shares": [0..1] (solo de imagen), "base"}
"""
from __future__ import annotations

import os

from brand_core import color as C
from brand_core import model as BM
from textos import coma

KINDS = {"image": "Colores de una imagen", "logo": "Colores del logotipo", "harmony": "Armonía",
         "neutral": "Neutros de la marca", "accessible": "Variantes accesibles"}
HARMONIES = (("complementary", "Complementaria", (0, 180)), ("analogous", "Análoga", (-30, 0, 30)),
             ("triad", "Tríada", (0, 120, 240)), ("split", "Complementaria dividida", (0, 150, 210)),
             ("square", "Cuadrada", (0, 90, 180, 270)))
SAME_DE = 4.0   # por debajo, dos colores se tratan como el mismo


def _hsl(hx: str) -> tuple[float, float, float]:
    return C.rgb_to_hsl(*C.hex_to_rgb(hx))


def _from_hsl(h: float, s: float, li: float) -> str:
    """HSL con saturación y luz en 0–100, como `color.rgb_to_hsl`."""
    return C.rgb_to_hex(*C.hsl_to_rgb(h % 360, max(0.0, min(100.0, s)), max(0.0, min(100.0, li))))


def _unique(colors: list[str]) -> list[str]:
    out: list[str] = []
    for c in colors:
        if all(C.delta_e(c, o) >= SAME_DE for o in out):
            out.append(c)
    return out


def _base(b: dict) -> str | None:
    pal = BM.palette(b)
    return pal[0] if pal else None


# ------------------------------------------------------------------ armonías
def harmonies(base: str) -> list[dict]:
    """Armonías clásicas alrededor de `base` (se conserva su saturación y luminosidad)."""
    h, s, li = _hsl(base)
    out = []
    for key, name, angles in HARMONIES:
        cols = _unique([base] + [_from_hsl(h + a, s, li) for a in angles if a])
        out.append({"id": f"harmony-{key}", "kind": "harmony", "name": f"{name} de {base}", "colors": cols,
                    "base": base, "why": f"Tonos a {', '.join(f'{a}°' for a in angles if a)} del color "
                                         "principal, con su misma saturación y luz."})
    mono = _unique([C.shade(base, 40), C.shade(base, 20), base, C.tint(base, 70), C.tint(base, 40)])
    out.append({"id": "harmony-mono", "kind": "harmony", "name": f"Monocromática de {base}", "colors": mono,
                "base": base, "why": "El color principal con sombras y tintes (mezclado con negro y blanco)."})
    return out


def neutrals(base: str, steps: int = 5) -> dict:
    """Grises con un toque del color principal (fondos, textos y líneas que «son» de la marca)."""
    h, _s, _li = _hsl(base)
    cols = [_from_hsl(h, 8, li) for li in (12, 30, 55, 82, 96)[:steps]]
    return {"id": "neutral", "kind": "neutral", "name": "Neutros de la marca", "colors": _unique(cols), "base": base,
            "why": "Grises con el tono del color principal al 8 % de saturación, de casi negro a casi blanco."}


# ------------------------------------------------------------------ accesibilidad
def accessible_variant(c: str, against: str = "#FFFFFF", ratio: float = 4.5) -> str | None:
    """El mismo tono, más oscuro o más claro, que llega a `ratio` contra `against`. None si ya llega."""
    if C.contrast(c, against) >= ratio:
        return None
    h, s, li = _hsl(c)
    darker = C.luminance(against) > 0.5
    for k in range(1, 101):
        li2 = li - k if darker else li + k
        if not 0 <= li2 <= 100:
            break
        cand = _from_hsl(h, s, li2)
        if C.contrast(cand, against) >= ratio:
            return cand
    return None


def accessible(b: dict) -> dict | None:
    """Para cada color que no llega a AA como texto sobre blanco, su variante que sí (mismo tono)."""
    pairs = []
    for hx in BM.palette(b):
        v = accessible_variant(hx)
        if v:
            pairs.append((hx, v))
    if not pairs:
        return None
    return {"id": "accessible", "kind": "accessible", "name": "Variantes para texto sobre blanco",
            "colors": [v for _o, v in pairs], "pairs": pairs,
            "why": "; ".join(f"{o} → {v} ({coma(C.contrast(v, '#FFFFFF')):.1f}:1)" for o, v in pairs)
                   + ". Mismo tono, más oscuro, hasta el contraste AA (4,5:1) para texto."}


# ------------------------------------------------------------------ colores de una imagen
def dominant(path: str, n: int = 6, max_side: int = 256) -> list[tuple[str, float]]:
    """Colores dominantes de una imagen (k-means en Lab, sin lo transparente): [(hex, proporción)] de más a menos."""
    import cv2
    import numpy as np
    try:   # imdecode: cv2.imread no abre rutas con tildes en Windows
        img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)
    except OSError:
        img = None
    if img is None:
        raise ValueError("No se puede leer la imagen.")
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    alpha = img[:, :, 3] if img.shape[2] == 4 else None
    bgr = img[:, :, :3]
    if bgr.dtype != np.uint8:
        bgr = (bgr / (bgr.max() or 1) * 255).astype(np.uint8)
    k = max_side / max(bgr.shape[:2])
    if k < 1:
        bgr = cv2.resize(bgr, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        if alpha is not None:
            alpha = cv2.resize(alpha, None, fx=k, fy=k, interpolation=cv2.INTER_NEAREST)
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(np.float32)
    if alpha is not None:
        a = alpha.reshape(-1)
        lab = lab[a > (a.max() * 0.5 if a.dtype != np.uint8 else 128)]
    if len(lab) < n:
        raise ValueError("La imagen no tiene color suficiente.")
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.5)
    cv2.setRNGSeed(7)
    _c, labels, centers = cv2.kmeans(lab, n, None, crit, 3, cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(labels.reshape(-1), minlength=n) / len(labels)
    rgb = cv2.cvtColor(centers.reshape(1, -1, 3).astype(np.uint8), cv2.COLOR_LAB2RGB).reshape(-1, 3)
    out: list[tuple[str, float]] = []
    for i in np.argsort(-counts):
        hx = C.rgb_to_hex(*rgb[i])
        same = next((j for j, (o, _s) in enumerate(out) if C.delta_e(hx, o) < SAME_DE), None)
        if same is None:
            out.append((hx, float(counts[i])))
        else:
            out[same] = (out[same][0], out[same][1] + float(counts[i]))
    return out


def from_image(path: str, n: int = 6, kind: str = "image", name: str = "") -> dict:
    cols = dominant(path, n)
    return {"id": f"{kind}-{os.path.basename(path)}", "kind": kind,
            "name": name or f"Colores de {os.path.basename(path)}", "colors": [h for h, _s in cols],
            "shares": [s for _h, s in cols],
            "why": "Los colores que más ocupan en la imagen (" + ", ".join(f"{h} {s:.0%}" for h, s in cols) + ")."}


def from_logos(cfg: str, b: dict, n: int = 5) -> list[dict]:
    """Colores de cada logotipo (los vectoriales se pintan a PNG antes; necesita Qt para eso)."""
    from brand_core import applications as BA
    out = []
    for lg in b.get("logos") or []:
        got = BA.logo_png(cfg, b, lg, px=800)
        if not got:
            continue
        try:
            p = from_image(got[0], n, "logo", f"Colores del logotipo «{lg['asset'].get('name') or lg['id']}»")
        except ValueError:
            continue
        p["id"] = f"logo-{lg['id']}"
        out.append(p)
    return out


# ------------------------------------------------------------------ todas
def proposals(cfg: str, b: dict, images: list[str] = (), logos: bool = True) -> list[dict]:
    """Todas las propuestas para la marca (sin tocarla)."""
    out: list[dict] = []
    if logos:
        out += from_logos(cfg, b)
    for p in images:
        try:
            out.append(from_image(p))
        except ValueError:
            pass
    base = _base(b)
    if base:
        out += harmonies(base)
        out.append(neutrals(base))
    acc = accessible(b)
    if acc:
        out.append(acc)
    return out


def accept(b: dict, prop: dict, mode: str = "palette") -> list[str]:
    """Lleva la propuesta a la marca: `palette` = una paleta más con su nombre; `colors` = los colores que la marca
    aún no tiene (con nombre y papel). Devuelve los HEX añadidos ([] si no cambió nada)."""
    cols = [h for h in (C.norm_hex(c) for c in prop.get("colors") or []) if h]
    if not cols:
        return []
    if mode == "palette":
        names = {p.get("name") for p in b.get("palettes") or []}
        name, n = prop.get("name") or "Propuesta", 2
        while name in names:
            name = f"{prop.get('name') or 'Propuesta'} {n}"
            n += 1
        b.setdefault("palettes", []).append({"name": name, "colors": cols})
        return cols
    have = BM.palette(b)
    role = {"neutral": "neutral", "accessible": "functional"}.get(prop.get("kind"), "secondary")
    added = []
    for i, h in enumerate(cols):
        if any(C.delta_e(h, o) < SAME_DE for o in have + added):
            continue
        name = f"{KINDS.get(prop.get('kind'), 'Propuesta')} {i + 1}"
        b.setdefault("colors", []).append(BM.new_color(h, name, role if have or added else "primary"))
        added.append(h)
    return added

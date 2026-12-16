"""Proveedor «Clásico»: vectorizado local sin IA generativa (numpy + OpenCV), en cualquier equipo.

La base es `graphics_engine.vectorize` (k-medias en Lab o tinta por Otsu, capas acumuladas sin rendijas). Cada
perfil es una estrategia explícita encima de eso:

- color (Fiel, Simplificado, Plano, Logo, Máximo detalle): preprocesado `pre` («smooth»: bilateral; «flat»:
  bilateral fuerte + posterizado) y `vectorize(mode="color")`. Con `gradients` (Fiel y Máximo detalle), cada capa
  que lo pida pasa a degradado lineal (`gradients.py`).
- Dibujo animado: lo anterior + una capa de contornos negros (bordes de Canny engrosados) encima.
- Dibujo de líneas: umbral adaptativo (las líneas, no las masas) → tinta negra sin fondo.
- Silueta: máscara del sujeto (la que se pase, el alfa de la imagen, la segmentación de personas si su modelo
  ya está descargado, o GrabCut desde el centro) → un solo trazado.

Nada sale del equipo y no descarga nada.
"""
from __future__ import annotations

import threading
import time

import cv2
import numpy as np

from ai_core.jobs import Cancelled

from .profiles import Profile
from .provider import Progress, RawResult


def _check(cancel: threading.Event) -> None:
    if cancel.is_set():
        raise Cancelled()


def _lab(hexcol: str) -> np.ndarray:
    c = np.array([[[int(hexcol[i:i + 2], 16) for i in (1, 3, 5)]]], np.uint8)
    return cv2.cvtColor(c, cv2.COLOR_RGB2LAB)[0, 0].astype(np.float32) * np.array([100 / 255, 1, 1], np.float32)


def _clear_border(alpha: np.ndarray) -> bool:
    """True si el borde de la imagen es sobre todo transparente (no hay un fondo pintado que quitar)."""
    h, w = alpha.shape[:2]
    b = max(1, min(h, w) // 50)
    edge = np.concatenate([alpha[:b].ravel(), alpha[-b:].ravel(), alpha[:, :b].ravel(), alpha[:, -b:].ravel()])
    return float((edge <= 127).mean()) > 0.5


def merge_close_colors(vec: dict, max_de: float) -> tuple[dict, int]:
    """Las capas de `vectorize` son acumuladas (cada una contiene las de encima): quitar una capa pinta su zona
    con el color de la de debajo. Se quita la que se parezca a la de debajo menos de `max_de` (ΔE76 en Lab)."""
    if max_de <= 0 or len(vec["paths"]) < 2:
        return vec, 0
    kept = [vec["paths"][0]]
    for p in vec["paths"][1:]:
        if float(np.linalg.norm(_lab(p["fill"]) - _lab(kept[-1]["fill"]))) < max_de:
            continue
        kept.append(p)
    return {**vec, "paths": kept}, len(vec["paths"]) - len(kept)


def _resize(img: np.ndarray, max_side: int) -> np.ndarray:
    h, w = img.shape[:2]
    s = min(1.0, max_side / max(h, w))
    if s >= 1:
        return img
    return cv2.resize(img, (max(1, round(w * s)), max(1, round(h * s))), interpolation=cv2.INTER_AREA)


def _pre(rgb: np.ndarray, kind: str) -> np.ndarray:
    if kind == "smooth":
        return cv2.bilateralFilter(rgb, 9, 50, 9)
    if kind == "flat":
        a = cv2.bilateralFilter(rgb, 9, 75, 9)
        a = cv2.bilateralFilter(a, 9, 75, 9)
        return ((a.astype(np.int16) // 24) * 24 + 12).clip(0, 255).astype(np.uint8)
    return rgb


def _ink_image(ink: np.ndarray) -> np.ndarray:
    """Máscara de tinta → imagen negra sobre blanco para `vectorize(mode="bw")`."""
    g = np.where(ink, 0, 255).astype(np.uint8)
    return np.dstack([g, g, g])


def _ink_vec(G, ink: np.ndarray, detail: int, curves: bool = True) -> dict:
    """Tinta negra sin fondo. Si la tinta cubre más de medio borde, `vectorize` la tomaría por fondo: se invierte."""
    if not ink.any():
        return {"viewbox": [ink.shape[1], ink.shape[0]], "paths": []}
    border = np.concatenate([ink[0], ink[-1], ink[:, 0], ink[:, -1]])
    return G.vectorize(_ink_image(ink), mode="bw", detail=detail, drop_bg=True, curves=curves,
                       max_side=max(ink.shape), invert=bool(border.mean() >= 0.5))


def _edges(rgb: np.ndarray, width: int) -> np.ndarray:
    g = cv2.GaussianBlur(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), (0, 0), 1.2)
    v = float(np.median(g))
    e = cv2.Canny(g, int(max(0, 0.66 * v)), int(min(255, 1.33 * v + 20)))
    if width > 1:
        e = cv2.dilate(e, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (width, width)))
    return e > 0


def _lines(rgb: np.ndarray) -> np.ndarray:
    g = cv2.GaussianBlur(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), (0, 0), 0.8)
    block = max(15, (min(g.shape) // 40) | 1)
    th = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, block, 9)
    ink = th == 0
    n, lab, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), 8)
    tiny = np.where(stats[:, cv2.CC_STAT_AREA] < max(4, g.size * 2e-5))[0]
    ink[np.isin(lab, tiny[tiny > 0])] = False   # motas sueltas fuera
    return ink


def subject_mask(rgb: np.ndarray, alpha: np.ndarray | None, given: np.ndarray | None,
                 warn: list[str]) -> np.ndarray:
    h, w = rgb.shape[:2]
    if given is not None:
        m = cv2.resize(np.asarray(given, np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
        return m > (0.5 if m.max() <= 1.0 else 127)
    if alpha is not None and (alpha < 250).mean() > 0.01:
        return alpha > 127
    try:  # segmentación de personas, solo si su modelo ya está en el equipo (no se descarga aquí)
        import os
        import masks
        mp = os.path.join(masks._CFG.get("model_dir") or "", masks.SEG_FILE)
        if masks._CFG.get("model_dir") and os.path.exists(mp) and os.path.getsize(mp) > 1_000_000:
            probs = masks.segment(rgb.astype(np.float32) / 255.0)
            person = 1.0 - probs[..., 0]
            if (person > 0.5).mean() > 0.02:
                return person > 0.5
    except Exception:
        pass
    warn.append("Silueta por GrabCut (sin máscara ni persona detectada): revisa el resultado")
    rect = (int(w * 0.05), int(h * 0.05), int(w * 0.9), int(h * 0.9))
    bg, fg = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
    small = _resize(rgb, 512)
    sx = small.shape[1] / w
    ms = np.zeros(small.shape[:2], np.uint8)
    cv2.grabCut(cv2.cvtColor(small, cv2.COLOR_RGB2BGR), ms,
                tuple(int(v * sx) for v in rect), bg, fg, 5, cv2.GC_INIT_WITH_RECT)
    m = ((ms == cv2.GC_FGD) | (ms == cv2.GC_PR_FGD)).astype(np.uint8) * 255
    m = cv2.resize(m, (w, h), interpolation=cv2.INTER_LINEAR)
    return m > 127


def _stack(base: dict, top: dict, color: str = "#000000") -> dict:
    """Pone los trazados de `top` (en su viewbox) encima de `base`, escalados al viewbox de `base`."""
    bw, bh = base["viewbox"]
    tw, th = top["viewbox"]
    paths = list(base["paths"])
    if abs(bw - tw) > 0.5 or abs(bh - th) > 0.5:
        import re
        sx, sy = bw / tw, bh / th
        num = re.compile(r"-?\d+(?:\.\d+)?")
        for p in top["paths"]:
            toks, out, i = p["d"].split(), [], 0
            for t in toks:
                if num.fullmatch(t):
                    out.append(f"{float(t) * (sx if i % 2 == 0 else sy):.1f}")
                    i += 1
                else:
                    out.append(t)
            paths.append({"fill": color, "d": " ".join(out)})
    else:
        paths += [{"fill": color, "d": p["d"]} for p in top["paths"]]
    return {**base, "paths": paths}


class ClassicProvider:
    id = "classic"
    name = "Clásico (local)"
    model = "phootflow-classic"
    version = "2"   # 2: degradados
    local = True

    def available(self) -> tuple[bool, str]:
        return True, ""

    def supports(self, profile: Profile) -> bool:
        return profile.supports(self.id)

    def run(self, img: np.ndarray, profile: Profile, params: dict, progress: Progress,
            cancel: threading.Event) -> RawResult:
        import graphics_engine as G
        t0 = time.perf_counter()
        p = {**profile.params[self.id], **{k: v for k, v in params.items() if v is not None}}
        warns: list[str] = []
        rgb = np.ascontiguousarray(img[..., :3]).astype(np.uint8)
        alpha = img[..., 3] if img.ndim == 3 and img.shape[2] == 4 else None
        side = int(p.get("max_side", 1400))
        rgb = _resize(rgb, side)
        if alpha is not None:
            alpha = cv2.resize(alpha, (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_AREA)
        detail = int(p.get("detail", 60))
        mode = p.get("mode", "color")
        progress(0.1, "Preparando la imagen")
        _check(cancel)

        if mode == "lines":
            ink = _lines(rgb)
            if alpha is not None:
                ink &= alpha > 127
            progress(0.4, "Trazando las líneas")
            vec = _ink_vec(G, ink, detail)
        elif mode == "silhouette":
            progress(0.2, "Buscando el sujeto")
            ink = subject_mask(rgb, alpha, p.get("mask"), warns)
            _check(cancel)
            progress(0.5, "Trazando la silueta")
            vec = _ink_vec(G, ink, detail)
            col = str(p.get("color", "#000000"))
            vec["paths"] = [{**q, "fill": col} for q in vec["paths"]]
        else:
            src = _pre(rgb, p.get("pre", ""))
            if alpha is not None:
                src = np.dstack([src, alpha])
            progress(0.3, "Separando colores")
            drop = bool(p.get("drop_bg", False))
            if drop and alpha is not None and _clear_border(alpha):
                drop = False   # el fondo ya es transparente: quitar «el fondo» se llevaría el color más grande
            vec = G.vectorize(src, mode="color", colors=int(p.get("colors", 8)), detail=detail,
                              drop_bg=drop, curves=bool(p.get("curves", True)),
                              max_side=side)
            _check(cancel)
            if p.get("outline"):
                progress(0.65, "Dibujando el contorno")
                e = _edges(rgb, max(2, round(max(rgb.shape[:2]) / 400)))
                if alpha is not None:
                    e &= alpha > 127
                vec = _stack(vec, _ink_vec(G, e, max(detail, 60)))
        _check(cancel)
        merged = 0
        if profile.merge_de > 0 and mode == "color":
            vec, merged = merge_close_colors(vec, profile.merge_de)
        if not vec["paths"]:
            warns.append("No ha salido ningún trazado: prueba otro perfil o más detalle")
        grads: list = []
        if mode == "color" and p.get("gradients") and vec["paths"]:
            progress(0.8, "Buscando degradados")
            from . import gradients as GR
            vec, grads, fused = GR.apply(vec, rgb, alpha)
            merged += fused
            _check(cancel)
        progress(0.9, "Escribiendo el SVG")
        n_grad = sum(1 for g in grads if g)
        svg = GR.svg(vec, grads) if n_grad else G.vector_svg(vec)
        return RawResult(svg, {"seconds": round(time.perf_counter() - t0, 2), "work_size": list(vec["viewbox"]),
                               "merged_colors": merged, "gradients": n_grad}, warns)

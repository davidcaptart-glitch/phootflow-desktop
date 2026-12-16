"""Batería de pruebas del vectorizador (sección 14 de docs/vectorizar_ia_arquitectura.md).

Diez imágenes **sintéticas** dibujadas aquí con OpenCV (nada de fotos reales en el repositorio), cada una con el
perfil que le toca, y las medidas de cada conversión: SSIM y parecido ΔE contra el original, trazados, nodos,
colores, bytes, segundos, memoria de pico y si el resultado se puede editar en VECTOR (mover, recolorear y editar
nodos). Sirve de base para comparar cualquier proveedor nuevo con el Clásico.

    rows = run(get_engine())                  # las 10, cada una con su perfil
    rows = run(eng, profiles=["flat", ...])   # todas con esos perfiles
    rows = run(eng, folder="C:/mis fotos")    # fotos del usuario (solo en su equipo; nunca en el repo)
    print(report_md(rows))

`tools/bateria_vectorizar.py` lo hace desde la consola y guarda el informe. Sin Qt al importar.
"""
from __future__ import annotations

import csv
import io
import os
import time
import tracemalloc
from dataclasses import dataclass
from typing import Callable

import cv2
import numpy as np

from . import profiles as VP

W, H = 512, 384
PHOTO_EXT = (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp")


@dataclass(frozen=True)
class Sample:
    id: str
    name: str
    profile: str
    make: Callable[[], np.ndarray]


def _canvas(color=(255, 255, 255)) -> np.ndarray:
    return np.full((H, W, 3), color, np.uint8)


def _logo_simple():
    a = _canvas()
    cv2.circle(a, (190, 192), 110, (220, 40, 60), -1, cv2.LINE_AA)
    cv2.rectangle(a, (270, 110), (430, 270), (30, 80, 200), -1)
    return a


def _logo_complex():
    a = _canvas((250, 246, 238))
    for r, c in ((150, (20, 40, 90)), (125, (240, 180, 30)), (100, (20, 40, 90)), (80, (200, 50, 70))):
        cv2.circle(a, (256, 192), r, c, -1, cv2.LINE_AA)
    pts = []
    for k in range(10):
        ang = -np.pi / 2 + k * np.pi / 5
        rr = 70 if k % 2 == 0 else 30
        pts.append((256 + rr * np.cos(ang), 192 + rr * np.sin(ang)))
    cv2.fillPoly(a, [np.int32(pts)], (255, 255, 255), cv2.LINE_AA)
    cv2.putText(a, "PF", (226, 330), cv2.FONT_HERSHEY_DUPLEX, 1.4, (20, 40, 90), 3, cv2.LINE_AA)
    return a


def _icon():
    a = _canvas()
    x0, y0, s, r = 156, 92, 200, 40
    c = (40, 160, 90)
    cv2.rectangle(a, (x0 + r, y0), (x0 + s - r, y0 + s), c, -1)
    cv2.rectangle(a, (x0, y0 + r), (x0 + s, y0 + s - r), c, -1)
    for cx, cy in ((x0 + r, y0 + r), (x0 + s - r, y0 + r), (x0 + r, y0 + s - r), (x0 + s - r, y0 + s - r)):
        cv2.circle(a, (cx, cy), r, c, -1, cv2.LINE_AA)
    cv2.polylines(a, [np.int32([(200, 195), (240, 235), (315, 150)])], False, (255, 255, 255), 18, cv2.LINE_AA)
    return a


def _drawing():
    a = _canvas()
    ink = (25, 25, 25)
    cv2.ellipse(a, (256, 200), (150, 110), 0, 200, 340, ink, 4, cv2.LINE_AA)
    cv2.ellipse(a, (256, 230), (90, 60), 0, 20, 160, ink, 3, cv2.LINE_AA)
    cv2.circle(a, (200, 170), 18, ink, 3, cv2.LINE_AA)
    cv2.circle(a, (312, 170), 18, ink, 3, cv2.LINE_AA)
    xs = np.linspace(60, 450, 40)
    cv2.polylines(a, [np.int32(np.c_[xs, 340 + 14 * np.sin(xs / 25)])], False, ink, 3, cv2.LINE_AA)
    return a


def _illustration():
    a = _canvas()
    for i, c in enumerate(((250, 210, 160), (245, 190, 140), (235, 165, 120))):
        a[i * 60:(i + 1) * 60] = c
    a[180:] = (90, 150, 70)
    cv2.circle(a, (400, 80), 40, (255, 230, 90), -1, cv2.LINE_AA)
    cv2.fillPoly(a, [np.int32([(0, 260), (140, 110), (280, 260)])], (110, 100, 140), cv2.LINE_AA)
    cv2.fillPoly(a, [np.int32([(180, 260), (330, 90), (480, 260)])], (90, 80, 120), cv2.LINE_AA)
    for x in (70, 120, 420, 470):
        cv2.rectangle(a, (x - 5, 280), (x + 5, 320), (90, 60, 40), -1)
        cv2.circle(a, (x, 270), 24, (40, 110, 50), -1, cv2.LINE_AA)
    return a


def _text():
    a = _canvas()
    cv2.putText(a, "PhootFlow", (40, 170), cv2.FONT_HERSHEY_TRIPLEX, 2.4, (20, 20, 20), 5, cv2.LINE_AA)
    cv2.putText(a, "vectoriza 2026", (70, 280), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (200, 40, 80), 4, cv2.LINE_AA)
    return a


def _transparency():
    a = np.zeros((H, W, 4), np.uint8)
    cv2.circle(a, (256, 192), 130, (240, 120, 30, 255), -1, cv2.LINE_AA)
    cv2.circle(a, (256, 192), 70, (0, 0, 0, 0), -1, cv2.LINE_AA)       # agujero transparente
    cv2.rectangle(a, (236, 40), (276, 344), (40, 60, 160, 255), -1)
    return a


def _cartoon():
    a = _canvas((200, 230, 250))
    cv2.circle(a, (256, 190), 120, (250, 215, 170), -1, cv2.LINE_AA)
    cv2.circle(a, (256, 190), 120, (20, 20, 20), 6, cv2.LINE_AA)
    for x in (210, 302):
        cv2.circle(a, (x, 160), 22, (255, 255, 255), -1, cv2.LINE_AA)
        cv2.circle(a, (x, 160), 22, (20, 20, 20), 4, cv2.LINE_AA)
        cv2.circle(a, (x + 6, 164), 9, (20, 20, 20), -1, cv2.LINE_AA)
    cv2.ellipse(a, (256, 230), (55, 30), 0, 10, 170, (20, 20, 20), 6, cv2.LINE_AA)
    cv2.ellipse(a, (256, 70), (100, 40), 0, 180, 360, (60, 40, 30), -1, cv2.LINE_AA)
    return a


def _silhouette():
    rng = np.random.default_rng(7)
    a = (_canvas((225, 225, 215)).astype(np.int16) + rng.integers(-12, 12, (H, W, 1))).clip(0, 255).astype(np.uint8)
    dark = (35, 30, 40)
    cv2.circle(a, (256, 95), 42, dark, -1, cv2.LINE_AA)
    cv2.ellipse(a, (256, 250), (85, 130), 0, 0, 360, dark, -1, cv2.LINE_AA)
    cv2.line(a, (190, 200), (120, 300), dark, 26, cv2.LINE_AA)
    cv2.line(a, (322, 200), (392, 120), dark, 26, cv2.LINE_AA)
    return a


def _detailed():
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    a = np.stack([xx / W * 200 + 30, yy / H * 160 + 60, (1 - xx / W) * 180 + 50], -1)
    for cx, cy, r, c in ((140, 130, 70, (240, 90, 60)), (360, 220, 90, (60, 120, 230)), (250, 300, 50, (250, 220, 60))):
        g = np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * r * r))[..., None]
        a = a * (1 - g) + np.array(c, np.float32) * g
    a += np.random.default_rng(3).normal(0, 6, a.shape)
    return a.clip(0, 255).astype(np.uint8)


SAMPLES: tuple[Sample, ...] = (
    Sample("logo_simple", "Logo sencillo", VP.LOGO, _logo_simple),
    Sample("logo_complex", "Logo complejo", VP.FAITHFUL, _logo_complex),
    Sample("icon", "Icono", VP.LOGO, _icon),
    Sample("drawing", "Dibujo a línea", VP.LINE_ART, _drawing),
    Sample("illustration", "Ilustración plana", VP.FLAT, _illustration),
    Sample("text", "Texto", VP.FAITHFUL, _text),
    Sample("transparency", "Transparencia", VP.LOGO, _transparency),
    Sample("cartoon", "Dibujo animado", VP.CARTOON, _cartoon),
    Sample("silhouette", "Silueta", VP.SILHOUETTE, _silhouette),
    Sample("detailed", "Degradados y ruido", VP.HIGH_DETAIL, _detailed),
)


def images() -> dict[str, np.ndarray]:
    """Las diez imágenes (RGB o RGBA uint8), siempre iguales."""
    return {s.id: s.make() for s in SAMPLES}


# ------------------------------------------------------------------ medidas
def _flat_rgb(img: np.ndarray) -> np.ndarray:
    img = np.asarray(img)
    rgb = img[..., :3].astype(np.float32)
    if img.ndim == 3 and img.shape[2] == 4:
        a = img[..., 3:4].astype(np.float32) / 255.0
        rgb = rgb * a + 255.0 * (1 - a)
    return rgb.clip(0, 255).astype(np.uint8)


def ssim(original: np.ndarray, rendered: np.ndarray, side: int = 256) -> float:
    """SSIM en gris a `side` px por el lado largo (ventana gaussiana 11/1,5, como Wang et al. 2004), sobre blanco
    los dos. 1 = igual."""
    def prep(img):
        g = cv2.cvtColor(_flat_rgb(img), cv2.COLOR_RGB2GRAY)
        h, w = g.shape
        k = side / max(h, w)
        return cv2.resize(g, (max(1, round(w * k)), max(1, round(h * k))), interpolation=cv2.INTER_AREA)
    a = prep(original).astype(np.float64)
    b = prep(rendered).astype(np.float64)
    if a.shape != b.shape:
        b = cv2.resize(b, (a.shape[1], a.shape[0]), interpolation=cv2.INTER_AREA)
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    blur = lambda x: cv2.GaussianBlur(x, (11, 11), 1.5)  # noqa: E731
    mu_a, mu_b = blur(a), blur(b)
    va, vb, cov = blur(a * a) - mu_a ** 2, blur(b * b) - mu_b ** 2, blur(a * b) - mu_a * mu_b
    m = ((2 * mu_a * mu_b + c1) * (2 * cov + c2)) / ((mu_a ** 2 + mu_b ** 2 + c1) * (va + vb + c2))
    return round(float(m.mean()), 4)


def vector_check(svg: str) -> dict:
    """¿Se puede editar en VECTOR? Lo importa con `vector_svg.parse_svg` y mira lo que haría falta para mover
    (matriz por objeto), recolorear (relleno o trazo de color liso) y editar nodos (trazados con nodos)."""
    import vector_model as VM
    import vector_svg as VS
    doc, rep = VS.parse_svg(svg)
    shapes = [n for n, *_ in VM.walk(doc) if n.get("type") not in ("group", None)]
    movable = bool(shapes) and all(len(n.get("transform") or []) == 6 for n in shapes)
    plain = lambda v: isinstance(v, str) and v.startswith("#")  # noqa: E731
    recolor = bool(shapes) and all(plain((n.get("style") or {}).get("fill")) or
                                   plain((n.get("style") or {}).get("stroke")) for n in shapes)
    nodes = sum(len(s.get("nodes") or s) if isinstance(s, (dict, list)) else 0
                for n in shapes if n.get("type") == "path" for s in n.get("subs") or [])
    return {"objects": len(shapes), "movable": movable, "recolor": recolor, "edit_nodes": nodes > 0,
            "vector_nodes": nodes, "ignored": dict(rep.ignored),
            "editable": movable and recolor and nodes > 0}


def _measure(eng, img, profile: str, name: str, module: str = "vector") -> dict:
    tracemalloc.start()
    t0 = time.perf_counter()
    try:
        job = eng.submit(img, profile, module=module, origin={"battery": name})
        rec = eng.wait(job.id, 300)
        wall = time.perf_counter() - t0
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    row = {"sample": name, "profile": profile, "status": rec.get("status"), "seconds": round(wall, 2),
           "mem_mb": round(peak / 2 ** 20, 1), "warnings": " | ".join(rec.get("warnings") or [])}
    if rec.get("status") != "done":
        row["error"] = rec.get("error") or ""
        return row
    m = rec.get("metrics") or {}
    from . import render as R
    preview = np.asarray(R.render(eng.clean_svg(job.id), img.shape[1], img.shape[0], (255, 255, 255)))
    row.update(ssim=ssim(img, preview), fidelity=m.get("fidelity"), paths=m.get("paths", 0) + m.get("shapes", 0),
               nodes=m.get("nodes"), colors=m.get("colors"), bytes=m.get("bytes"), cached=bool(rec.get("cached_from")),
               job=job.id)
    row.update(vector_check(eng.clean_svg(job.id)))
    return row


def _read(path: str) -> np.ndarray | None:
    data = np.fromfile(path, np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
    if img is None:
        return None
    if img.ndim == 2:
        return cv2.cvtColor(img, cv2.COLOR_GRAY2RGB)
    if img.dtype != np.uint8:
        img = (img / 257).astype(np.uint8)
    return cv2.cvtColor(img, cv2.COLOR_BGRA2RGBA if img.shape[2] == 4 else cv2.COLOR_BGR2RGB)


def run(eng, profiles: list[str] | None = None, folder: str = "", only: list[str] | None = None) -> list[dict]:
    """Convierte y mide. Sin `profiles`, cada imagen con el suyo (las de `folder`: «Fiel al original»).
    `folder` = fotos del usuario, leídas en su equipo; no se copian a ningún sitio salvo al trabajo de AI Core."""
    items: list[tuple[str, np.ndarray, str]] = []
    if folder:
        for fn in sorted(os.listdir(folder)):
            if fn.lower().endswith(PHOTO_EXT):
                img = _read(os.path.join(folder, fn))
                if img is not None:
                    items.append((fn, img, VP.FAITHFUL))
    else:
        items = [(s.id, s.make(), s.profile) for s in SAMPLES if not only or s.id in only]
    rows = []
    for name, img, prof in items:
        for p in profiles or [prof]:
            rows.append(_measure(eng, img, p, name))
    return rows


COLUMNS = ("sample", "profile", "status", "ssim", "fidelity", "paths", "nodes", "colors", "bytes", "seconds",
           "mem_mb", "editable", "movable", "recolor", "edit_nodes", "warnings")
HEADS = ("Imagen", "Perfil", "Estado", "SSIM", "ΔE (0–100)", "Trazados", "Nodos", "Colores", "Bytes", "s",
         "MB pico", "Editable", "Mover", "Recolorear", "Nodos ed.", "Avisos")


def _cell(v) -> str:
    if isinstance(v, bool):
        return "sí" if v else "no"
    return "" if v is None else str(v)


def report_md(rows: list[dict]) -> str:
    lines = ["| " + " | ".join(HEADS) + " |", "|" + "---|" * len(HEADS)]
    for r in rows:
        lines.append("| " + " | ".join(_cell(r.get(c)).replace("|", "/") for c in COLUMNS) + " |")
    done = [r for r in rows if r.get("status") == "done"]
    if done:
        lines.append("")
        lines.append(f"{len(done)}/{len(rows)} convertidas · SSIM medio {np.mean([r['ssim'] for r in done]):.3f} · "
                     f"editables en VECTOR {sum(bool(r.get('editable')) for r in done)}/{len(done)} · "
                     f"{sum(r['seconds'] for r in done):.1f} s en total")
    return "\n".join(lines)


def report_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(HEADS)
    for r in rows:
        w.writerow([_cell(r.get(c)) for c in COLUMNS])
    return buf.getvalue()

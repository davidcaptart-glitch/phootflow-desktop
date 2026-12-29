"""Abrir PDF y AI (los que llevan un PDF dentro) como dibujo de VECTOR, editable (D-431). Sin Qt.

Lee con PDFium (pypdfium2) y su capa `raw`; el archivo es de fuera y no se confía en él: no se abre ninguna sesión de
formularios (nada de JavaScript ni acciones), hay topes de tamaño, de páginas y de objetos, y el original solo se lee.
PDFium no admite dos hilos a la vez: todo pasa por `LOCK`.

- Cada página elegida = una mesa a su tamaño real (96 px por pulgada, como `vector_pdf`) y una capa —o las del archivo,
  si las trae con nombre—. La mesa es la página terminada (TrimBox); el sangrado y las marcas quedan fuera de ella.
- Trazados con sus curvas exactas, relleno, trazo, discontinuo, opacidad, fusión y recortes (`mask`).
- Textos editables, línea a línea, con su fuente, tamaño, color y sitio; `texts` dice qué hacer si falta la fuente.
- Imágenes a `res_dir` (un JPEG sencillo, tal cual; lo demás, PNG con su transparencia).
- PDFium no cuenta cómo está hecho un degradado: se pinta solo ese objeto, se le ajusta uno lineal o radial y se
  **comprueba** contra lo pintado; si no cuadra, esa zona entra como imagen. Lo mismo para tramas y máscaras suaves.
- Nada se pierde en silencio: todo va al informe común (`interchange.report.Report`).

La parte propia de Illustrator (AIPrivateData) no se lee: D-242.
"""
from __future__ import annotations

import ctypes as C
import hashlib
import io
import math
import os
import re
import threading
import zlib
from dataclasses import dataclass, field

import numpy as np

import vector_geom as VG
import vector_model as VM
import vector_paint as VP

from .report import Report
from .safe import UnsafeFile

LOCK = threading.RLock()
PT = 96.0 / 72.0                       # punto → px del documento
MAX_FILE = 500 * 1024 * 1024
MAX_PAGES = 60                         # páginas de una vez
MAX_OBJECTS = 60_000                   # objetos de una página: con más, la página entra como una imagen
MAX_SEGMENTS = 1_500_000
MAX_DEPTH = 14                         # objetos dentro de objetos
MAX_CHECKS = 1200                      # formas de una página que se comprueban pintándolas una a una
BINS = 24                              # tandas de formas que no se pisan (`Reader.precheck`)
MAX_ZONES = 250                        # zonas a imagen de una página
MAX_IMAGE = 120_000_000                # píxeles de una imagen: más grande, se reduce
MAX_IMAGES = 1_000_000_000             # píxeles de todas juntas
ZONE_PPI = 300.0
ZONE_PX = 6000
EXT = (".pdf", ".ai")

AI_HELP = ("Este archivo de Illustrator se guardó sin compatibilidad con PDF, así que por fuera no lleva el dibujo. Ábrelo en "
           "Illustrator, elige Archivo › Guardar como, y en las opciones marca «Crear archivo compatible con PDF» (o "
           "guárdalo como PDF o SVG).")
EPS_HELP = ("Es un archivo EPS (PostScript), también los de Illustrator de hace muchos años. PhootFlow no lo lee todavía: "
            "ábrelo en Illustrator, Affinity o Inkscape y guárdalo como PDF o SVG.")
PASSWORD = "Este PDF está protegido con contraseña. Escríbela para abrirlo."


class PdfError(UnsafeFile):
    """No se abre, con el motivo para enseñarlo."""


class NeedsPassword(PdfError):
    """Pide contraseña (o la dada no vale: `wrong`)."""

    def __init__(self, wrong: bool = False):
        self.wrong = wrong
        super().__init__("La contraseña no es correcta." if wrong else PASSWORD)


class Cancelled(Exception):
    pass


@dataclass
class Info:
    path: str
    kind: str                                   # «pdf» o «ai»
    pages: list[tuple[float, float]] = field(default_factory=list)   # mm de la página terminada


# ---------------------------------------------------------------- abrir
def sniff(path: str) -> str:
    """«pdf», «ai», «ps» (EPS o AI antiguo) o «» por lo que lleva dentro, no por la extensión."""
    with open(path, "rb") as f:
        head = f.read(2048)
    if head[:4] == b"\xc5\xd0\xd3\xc6" or head.lstrip()[:4] == b"%!PS":
        return "ps"
    if b"%PDF-" in head:
        return "ai" if path.lower().endswith(".ai") else "pdf"
    return ""


def _open(path: str, password: str | None):
    import pypdfium2 as P
    try:
        size = os.path.getsize(path)
        kind = sniff(path)
    except OSError as e:
        raise PdfError(f"No se puede leer el archivo ({e.strerror or e}).") from None
    if kind == "ps":
        raise PdfError(EPS_HELP)
    if not kind:
        raise PdfError(AI_HELP if path.lower().endswith(".ai") else "No es un PDF, o está dañado.")
    if size > MAX_FILE:
        raise PdfError(f"El archivo pesa {size / 1048576:.0f} MB y el tope es de {MAX_FILE // 1048576} MB.")
    with open(path, "rb") as f:
        data = f.read()
    try:
        return P.PdfDocument(data, password=password or None), kind, data
    except P.PdfiumError as e:
        if getattr(e, "err_code", None) == P.raw.FPDF_ERR_PASSWORD:
            raise NeedsPassword(bool(password)) from None
        raise PdfError("El PDF está dañado o usa una protección que no se puede abrir.") from None


def info(path: str, password: str | None = None) -> Info:
    """Lo que se necesita para preguntar qué páginas abrir. Lanza `PdfError` con el motivo si no se puede."""
    with LOCK:
        doc, kind, _ = _open(path, password)
        try:
            out = Info(path, kind)
            for i in range(len(doc)):
                if i < 2000:
                    p = _load(doc, i)
                    f = Frame(p)
                    out.pages.append((round(f.w / PT * 25.4 / 72, 2), round(f.h / PT * 25.4 / 72, 2)))
                    if i == 0 and kind == "ai" and _no_pdf_content(p):
                        raise PdfError(AI_HELP)
                    p.close()
            return out
        finally:
            doc.close()


def _load(doc, i):
    import pypdfium2 as P
    try:
        return doc[i]
    except P.PdfiumError:
        raise PdfError(f"La página {i + 1} está dañada.") from None


def _no_pdf_content(page) -> bool:
    """El .ai sin compatibilidad lleva una página con un texto que lo dice."""
    tp = page.get_textpage()
    try:
        t = " ".join(tp.get_text_range(0, min(600, max(0, tp.count_chars()))).split()) if tp.count_chars() else ""
    finally:
        tp.close()
    return "saved without PDF Content" in t


def render(path: str, page: int, scale: float = 1.0, password: str | None = None) -> np.ndarray:
    """La página terminada pintada por PDFium (RGB, `scale` px por px del documento): vistas previas y comparar."""
    with LOCK:
        doc, _, _ = _open(path, password)
        try:
            p = _load(doc, page)
            f = Frame(p)
            return _paint(p, (f.tx, f.ty, f.tx + f.w, f.ty + f.h), scale, (255, 255, 255, 255))[:, :, :3]
        finally:
            doc.close()


def thumbnails(path: str, pages, side: int, password: str | None = None):
    """(página, RGB) de cada una, con el archivo abierto una sola vez. Suelta `LOCK` entre una y otra."""
    with LOCK:
        doc, _, _ = _open(path, password)
    try:
        for i in pages:
            with LOCK:
                try:
                    p = doc[i]
                except Exception:  # noqa: BLE001 - dañada: sin miniatura
                    continue
                f = Frame(p)
                px = _paint(p, (f.tx, f.ty, f.tx + f.w, f.ty + f.h), side / max(f.w, f.h), (255, 255, 255, 255))[:, :, :3].copy()
                p.close()
            yield i, px
    finally:
        with LOCK:
            doc.close()


# ---------------------------------------------------------------- la página
class Frame:
    """De puntos de la página (y hacia arriba, sin girar) a px con el origen arriba a la izquierda de lo visible."""

    def __init__(self, page):
        import pypdfium2.raw as R
        r = R.FS_RECTF()
        R.FPDF_GetPageBoundingBox(page, r)
        x0, x1, y0, y1 = r.left, r.right, r.bottom, r.top
        rot = R.FPDFPage_GetRotation(page) % 4
        m = {0: [1, 0, 0, -1, -x0, y1], 1: [0, 1, 1, 0, -y0, -x0], 2: [-1, 0, 0, 1, x1, -y0], 3: [0, -1, -1, 0, y1, x1]}[rot]
        self.m = [v * PT for v in m]
        self.pw, self.ph = ((x1 - x0) * PT, (y1 - y0) * PT) if rot % 2 == 0 else ((y1 - y0) * PT, (x1 - x0) * PT)
        self.tx, self.ty, self.w, self.h = 0.0, 0.0, self.pw, self.ph
        v = [C.c_float() for _ in range(4)]
        self.trimmed = False
        if R.FPDFPage_GetTrimBox(page, *v):
            a, b, c, d = (q.value for q in v)
            (ax, ay), (bx, by) = VG.apply(self.m, a, b), VG.apply(self.m, c, d)
            l, t, rr, bb = max(0.0, min(ax, bx)), max(0.0, min(ay, by)), min(self.pw, max(ax, bx)), min(self.ph, max(ay, by))
            if rr - l > 1 and bb - t > 1 and (rr - l < self.pw - .05 or bb - t < self.ph - .05):
                self.tx, self.ty, self.w, self.h, self.trimmed = l, t, rr - l, bb - t, True


def _paint(page, box, k: float, back) -> np.ndarray:
    """Zona (px del documento, desde la página visible) a `k` píxeles por px → RGBA."""
    import pypdfium2.raw as R
    x0, y0, x1, y1 = box
    w, h = max(1, math.ceil((x1 - x0) * k - 1e-6)), max(1, math.ceil((y1 - y0) * k - 1e-6))
    buf = np.zeros((h, w, 4), np.uint8)
    buf[:] = (back[2], back[1], back[0], back[3])
    bmp = R.FPDFBitmap_CreateEx(w, h, R.FPDFBitmap_BGRA, buf.ctypes.data_as(C.c_void_p), w * 4)
    s = k * PT
    R.FPDF_RenderPageBitmapWithMatrix(bmp, page, R.FS_MATRIX(s, 0, 0, s, -x0 * k, -y0 * k), R.FS_RECTF(0, 0, w, h), 0)
    R.FPDFBitmap_Destroy(bmp)
    return buf[:, :, [2, 1, 0, 3]]


# ---------------------------------------------------------------- fuentes
STANDARD = {"helvetica": "Arial", "arialmt": "Arial", "times": "Times New Roman", "timesnewroman": "Times New Roman",
            "timesnewromanps": "Times New Roman", "timesnewromanpsmt": "Times New Roman", "courier": "Courier New",
            "couriernew": "Courier New", "couriernewps": "Courier New", "couriernewpsmt": "Courier New", "symbol": "Symbol"}
WEIGHTS = (("extralight", 200), ("ultralight", 200), ("semibold", 600), ("demibold", 600), ("extrabold", 800), ("ultrabold", 800),
           ("hairline", 100), ("thin", 100), ("light", 300), ("medium", 500), ("black", 900), ("heavy", 900), ("demi", 600), ("bold", 700))
_STYLE = re.compile(r"(extra|ultra|semi|demi)?(light|bold)|hairline|thin|medium|black|heavy|demi|regular|roman|italic|oblique|ital?$|normal|book",
                    re.I)


def _key(s: str) -> str:
    return re.sub(r"[^0-9a-z]", "", s.lower())


def font_of(base: str, family: str, installed: dict[str, str] | None) -> tuple[str, int, bool, bool]:
    """(familia, grosor, cursiva, ¿la tengo?) de un nombre de fuente de PDF («ABCDEF+Arial-BoldMT»)."""
    base = re.sub(r"^[A-Z]{6}\+", "", base or family or "")
    family = re.sub(r"^[A-Z]{6}\+", "", family or "")
    stem, _, tail = base.partition("-") if "-" in base else base.partition(",")
    low = _key(tail or base)
    weight = next((w for k, w in WEIGHTS if k in low), 400)
    italic = "italic" in low or "oblique" in low or low.endswith("it")
    split = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", stem).strip()
    if installed is None:
        return STANDARD.get(_key(stem), family or split or "Segoe UI"), weight, italic, True
    for name in (base.replace("-", " "), family, stem, _STYLE.sub("", family), _STYLE.sub("", stem), re.sub(r"(PS)?MT$|PS$|Std$|Pro$", "", stem)):
        k = _key(name)
        if k and k in installed:
            if _key(installed[k]) == _key(base) and tail:      # «Segoe UI Semibold» es ella misma una familia
                weight = 400 if weight not in (400, 700) else weight
            return installed[k], weight, italic, True
    std = STANDARD.get(_key(stem)) or STANDARD.get(_key(family))
    if std and _key(std) in installed:
        return std, weight, italic, True
    return family or split or "Segoe UI", weight, italic, False


# ---------------------------------------------------------------- degradados a partir de lo pintado
def _smooth(v: np.ndarray, n: int = 2) -> np.ndarray:
    for _ in range(n):
        p = np.pad(v, ((1, 1), (1, 1), (0, 0)), mode="edge")
        v = (p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:] + 2 * p[1:-1, 1:-1]) / 6
    return v


def _erode(m: np.ndarray, n: int) -> np.ndarray:
    for _ in range(n):
        p = np.pad(m, 1)
        m = p[1:-1, 1:-1] & p[:-2, 1:-1] & p[2:, 1:-1] & p[1:-1, :-2] & p[1:-1, 2:]
    return m


def _profile(t: np.ndarray, v: np.ndarray, bins: int = 96):
    lo, hi = float(t.min()), float(t.max())
    if hi - lo < 1e-6:
        return None
    f = (t - lo) / (hi - lo) * bins
    i = np.minimum(f.astype(int), bins - 1)
    n = np.bincount(i, minlength=bins)
    ok = n > 0
    pos = np.bincount(i, t, bins)[ok] / n[ok]
    val = np.stack([np.bincount(i, v[:, c], bins)[ok] / n[ok] for c in range(4)], 1)
    err = np.zeros(len(t))
    for c in range(4):
        err = np.maximum(err, np.abs(np.interp(t, pos, val[:, c]) - v[:, c]))
    return pos, val, float(np.sqrt(np.mean(err ** 2))), float(np.percentile(err, 97))


def _simplify(pos, val, tol: float) -> list[int]:
    keep = {0, len(pos) - 1}
    todo = [(0, len(pos) - 1)]
    while todo and len(keep) < 24:
        a, b = todo.pop(0)
        if b - a < 2:
            continue
        u = (pos[a:b + 1] - pos[a]) / max(1e-9, pos[b] - pos[a])
        d = np.abs(val[a:b + 1] - (val[a] + (val[b] - val[a]) * u[:, None])).max(1)
        j = int(d.argmax())
        if d[j] > tol:
            keep.add(a + j)
            todo += [(a, a + j), (a + j, b)]
    return sorted(keep)


def fit_gradient(px: np.ndarray, alpha: float = 1.0) -> dict | None:
    """El degradado lineal o radial que da estos píxeles RGBA, o None. Coordenadas en píxeles de `px`. Vale solo si
    al volverlo a calcular sale lo mismo (a 2–3 niveles de 255). `alpha` = opacidad que ya lleva el objeto aparte."""
    a = px[:, :, 3].astype(float)
    mask = _erode(a > 6, 2)
    if mask.sum() < 60:
        return None
    v = px.astype(float)
    v[:, :, :3] *= a[:, :, None] / 255.0                       # premultiplicado: donde es transparente no hay color
    s = _smooth(v, 3)
    gy, gx = np.gradient(s, axis=(0, 1))
    inner = _erode(mask, 4)
    if inner.sum() < 40:
        inner = mask
    ys, xs = np.nonzero(mask)
    X, Y, V = xs + .5, ys + .5, v[ys, xs]
    iy, ix = np.nonzero(inner)
    if len(X) > 40000:
        pick = np.linspace(0, len(X) - 1, 40000).astype(int)
        X, Y, V = X[pick], Y[pick], V[pick]
    GX, GY = gx[iy, ix], gy[iy, ix]
    J = np.array([[np.sum(GX * GX), np.sum(GX * GY)], [np.sum(GX * GY), np.sum(GY * GY)]])
    ang = .5 * math.atan2(2 * J[0, 1], J[0, 0] - J[1, 1])

    def line(q):
        return _profile(X * math.cos(q) + Y * math.sin(q), V)
    best = _search(lambda p: _rms(line(p[0])), [ang], .06, 1e-4)
    r1 = line(best[0])
    ey, ex = np.nonzero(a > 0)                                 # hasta los bordes del objeto, no solo lo mirado
    EX, EY = ex + .5, ey + .5
    full = EX * math.cos(best[0]) + EY * math.sin(best[0])
    out = _accept(r1, alpha, float(full.min()) - .5, float(full.max()) + .5)
    if out:
        return {"type": "linear", "dir": (math.cos(best[0]), math.sin(best[0])), **out}
    # radial: las rectas que siguen el cambio de color pasan todas por el centro
    mag = np.hypot(GX, GY).sum(1)
    ch = np.hypot(GX, GY).argmax(1)
    sel = mag > np.percentile(mag, 40)
    if sel.sum() < 20:
        return None
    k = np.arange(len(ch))
    nx, ny = GX[k, ch][sel], GY[k, ch][sel]
    n = np.hypot(nx, ny)
    nx, ny = nx / n, ny / n
    bx, by = ix[sel] + .5, iy[sel] + .5
    A = np.array([[np.sum(ny * ny), -np.sum(nx * ny)], [-np.sum(nx * ny), np.sum(nx * nx)]])
    d = ny * bx - nx * by
    try:
        c = np.linalg.solve(A, [np.sum(ny * d), -np.sum(nx * d)])
    except np.linalg.LinAlgError:
        return None
    side = max(px.shape[:2])
    if not np.all(np.isfinite(c)) or np.abs(c).max() > 20 * side:
        return None

    def ring(p):
        return _profile(np.hypot(X - p[0], (Y - p[1]) / max(.05, p[2])), V)
    p = _search(lambda q: _rms(ring(q)), [c[0], c[1], 1.0], (.02 * side, .02 * side, .15), .02)
    full = np.hypot(EX - p[0], (EY - p[1]) / max(.05, p[2]))
    out = _accept(ring(p), alpha, max(0.0, float(full.min()) - .8), float(full.max()) + .5)
    return {"type": "radial", "c": (p[0], p[1]), "ky": p[2], **out} if out else None


def _rms(r) -> float:
    return r[2] if r else 1e9


def _search(f, x, step, tol) -> list[float]:
    x = [float(q) for q in x]
    st = [float(q) for q in step] if isinstance(step, (tuple, list)) else [float(step)] * len(x)
    best = f(x)
    first = list(st)
    for _ in range(60):
        moved = False
        for i in range(len(x)):
            for s in (-1, 1):
                y = list(x)
                y[i] += s * st[i]
                e = f(y)
                if e < best - 1e-9:
                    x, best, moved = y, e, True
                    break
        if not moved:
            st = [q / 2.5 for q in st]
            if st[0] < tol * (first[0] if len(x) > 1 else 1):
                break
    return x


def _accept(r, alpha: float, t0: float, t1: float) -> dict | None:
    if not r or r[2] > 2.0 or r[3] > 4.0:
        return None
    pos, val = r[0], r[1]
    ks = _simplify(pos, val, 1.6)
    if len(ks) > 20:
        return None
    pos, val = pos.copy(), val.copy()
    for e, n, t in ((ks[0], ks[1], min(t0, pos[ks[0]])), (ks[-1], ks[-2], max(t1, pos[ks[-1]]))):   # se alarga con su pendiente
        val[e] = np.clip(val[e] + (val[e] - val[n]) * (t - pos[e]) / (pos[e] - pos[n]), 0, 255)
        pos[e] = t
    lo, hi = float(pos[ks[0]]), float(pos[ks[-1]])
    stops = []
    for k in ks:
        aa = val[k, 3]
        rgb = np.clip(val[k, :3] / max(1e-6, aa / 255.0), 0, 255)
        stops.append(((float(pos[k]) - lo) / max(1e-9, hi - lo), [*rgb, min(255.0, aa / max(1e-3, alpha))]))
    for i, (o, c) in enumerate(stops):                         # donde no se ve, el color del vecino (sin halo)
        if c[3] < 2:
            j = i + 1 if i + 1 < len(stops) else i - 1
            stops[i] = (o, [*stops[j][1][:3], 0.0])
    return {"lo": lo, "hi": hi, "stops": [(o, VP.hexa(*(int(round(q)) for q in c))) for o, c in stops]}


def paint_from_fit(g: dict, origin, k: float, box) -> dict:
    """El ajuste (en píxeles de una zona a `k` px y con su esquina en `origin`) → pintura en unidades de `box`."""
    stops = [{"o": o, "c": c} for o, c in g["stops"]]
    x0, y0, x1, y1 = box
    w, h = max(1e-6, x1 - x0), max(1e-6, y1 - y0)
    if g["type"] == "linear":
        cx, cy = g["dir"]
        span = max(1e-6, (g["hi"] - g["lo"]) / k)
        # t(x, y) = ((x - ox)·cx + (y - oy)·cy − lo/k) / span; en la caja, d/|d|² = (cx·w, cy·h)/span
        qx, qy = cx * w / span, cy * h / span
        n2 = max(1e-12, qx * qx + qy * qy)
        dx, dy = qx / n2, qy / n2
        t0 = ((x0 - origin[0]) * cx + (y0 - origin[1]) * cy - g["lo"] / k) / span      # t en la esquina de la caja
        t_mid = t0 + (qx + qy) / 2
        px, py = .5 - t_mid * dx, .5 - t_mid * dy
        return VP.linear(stops, px, py, px + dx, py + dy)
    cx, cy = origin[0] + g["c"][0] / k, origin[1] + g["c"][1] / k
    r = max(1e-6, g["hi"] / k)
    f = g["lo"] / g["hi"]
    if f > .01:                                                # el centro no se ve: las paradas empiezan más allá
        stops = [{"o": f + s["o"] * (1 - f), "c": s["c"]} for s in stops]
    u, v = (cx - x0) / w, (cy - y0) / h
    return VP.radial(stops, u, v, r / w, ry=r * g["ky"] / h)


# ---------------------------------------------------------------- fusión a partir de lo pintado
def _blend_fn(mode: str, b: np.ndarray, s: np.ndarray) -> np.ndarray:
    if mode == "multiply":
        return b * s
    if mode == "screen":
        return b + s - b * s
    if mode == "overlay":
        return _blend_fn("hard_light", s, b)
    if mode == "darken":
        return np.minimum(b, s)
    if mode == "lighten":
        return np.maximum(b, s)
    if mode == "color_dodge":
        return np.where(b <= 0, 0, np.where(s >= 1, 1, np.minimum(1, b / np.maximum(1e-6, 1 - s))))
    if mode == "color_burn":
        return np.where(b >= 1, 1, np.where(s <= 0, 0, 1 - np.minimum(1, (1 - b) / np.maximum(1e-6, s))))
    if mode == "hard_light":
        return np.where(s <= .5, b * 2 * s, b + (2 * s - 1) - b * (2 * s - 1))
    if mode == "soft_light":
        d = np.where(b <= .25, ((16 * b - 12) * b + 4) * b, np.sqrt(np.maximum(0, b)))
        return np.where(s <= .5, b - (1 - 2 * s) * b * (1 - b), b + (2 * s - 1) * (d - b))
    if mode == "difference":
        return np.abs(b - s)
    if mode == "exclusion":
        return b + s - 2 * b * s
    if mode in ("hue", "saturation", "color", "luminosity"):
        lum = (lambda c: c @ np.array([.3, .59, .11]))
        sat = (lambda c: c.max(-1) - c.min(-1))

        def clip(c):
            l, n, x = lum(c)[..., None], c.min(-1)[..., None], c.max(-1)[..., None]
            c = np.where(n < 0, l + (c - l) * l / np.maximum(1e-6, l - n), c)
            return np.where(x > 1, l + (c - l) * (1 - l) / np.maximum(1e-6, x - l), c)

        def set_lum(c, l):
            return clip(c + (l - lum(c))[..., None])

        def set_sat(c, q):
            n, x = c.min(-1)[..., None], c.max(-1)[..., None]
            return np.where(x - n > 1e-6, (c - n) * q[..., None] / np.maximum(1e-6, x - n), 0)
        if mode == "hue":
            return set_lum(set_sat(s, sat(b)), lum(b))
        if mode == "saturation":
            return set_lum(set_sat(b, sat(s)), lum(b))
        return set_lum(s, lum(b)) if mode == "color" else set_lum(b, lum(s))
    return s


MODES = ("normal", "multiply", "screen", "darken", "lighten", "overlay", "soft_light", "hard_light", "color_dodge", "color_burn",
         "difference", "exclusion", "color", "luminosity", "hue", "saturation")
BACKS = ((200, 96, 40, 255), (60, 150, 222, 255), (120, 180, 90, 255))


def guess_blend(plain: np.ndarray, over: list[np.ndarray]) -> tuple[str, float]:
    """El modo de fusión que explica cómo queda el objeto sobre los fondos `BACKS`, y su error medio (0..255)."""
    a = plain[:, :, 3] / 255.0
    m = a > max(.08, a.max() * .9)
    if not m.any():
        return "normal", 0.0
    al = a[m][:, None]
    s = plain[:, :, :3][m] / 255.0
    best = ("normal", 1e9)
    for mode in MODES:
        e = 0.0
        for back, px in zip(BACKS, over):
            b = np.broadcast_to(np.array(back[:3]) / 255.0, s.shape)
            want = b * (1 - al) + al * _blend_fn(mode, b, s)
            e = max(e, float(np.abs(want - px[:, :, :3][m] / 255.0).mean()) * 255)
        if e < best[1] - (.75 if best[0] == "normal" else .05):
            best = (mode, e)
    return best


# ---------------------------------------------------------------- leer
@dataclass
class Leaf:
    raw: object
    type: int
    ctm: list          # del espacio de su contenedor a px de la página visible
    chain: list        # objetos de fuera a dentro que lo contienen
    alpha: float       # opacidad acumulada de los grupos
    see: bool          # algo de la cadena es transparente: hay que comprobarlo pintándolo


class Reader:
    def __init__(self, doc, res_dir: str, texts: str, installed: dict | None, rep: Report, tick, patterns: bool = True):
        import pypdfium2.raw as R
        self.R, self.doc, self.res, self.texts, self.fonts, self.rep, self.tick = R, doc, res_dir, texts, installed, rep, tick
        self.images: dict[str, str] = {}
        self.missing: dict[str, int] = {}
        self.image_px = 0
        self.patterns = patterns

    # ---- PDFium
    def matrix(self, o) -> list[float]:
        m = self.R.FS_MATRIX()
        return [m.a, m.b, m.c, m.d, m.e, m.f] if self.R.FPDFPageObj_GetMatrix(o, m) else list(VM.IDENTITY)

    def color(self, o, stroke: bool = False):
        v = [C.c_uint() for _ in range(4)]
        fn = self.R.FPDFPageObj_GetStrokeColor if stroke else self.R.FPDFPageObj_GetFillColor
        return tuple(q.value for q in v) if fn(o, *v) else None

    def kids(self, o) -> list:
        return [self.R.FPDFFormObj_GetObject(o, i) for i in range(self.R.FPDFFormObj_CountObjects(o))]

    def layer_name(self, o) -> str:
        R = self.R
        for i in range(min(16, max(0, R.FPDFPageObj_CountMarks(o)))):
            mk = R.FPDFPageObj_GetMark(o, i)
            if not mk:
                continue
            buf, n = (C.c_ushort * 64)(), C.c_ulong()
            if not R.FPDFPageObjMark_GetName(mk, buf, 128, n) or bytes(buf)[:4] != "OC".encode("utf-16-le"):
                continue
            buf, n = (C.c_ushort * 512)(), C.c_ulong()
            if R.FPDFPageObjMark_GetParamStringValue(mk, b"Name", buf, 1024, n) and n.value > 2:
                return bytes(buf)[:min(1024, n.value) - 2].decode("utf-16-le", "replace").strip()
        return ""

    def bounds(self, leaf: Leaf):
        v = [C.c_float() for _ in range(4)]
        if not self.R.FPDFPageObj_GetBounds(leaf.raw, *v):
            return None
        l, b, r, t = (q.value for q in v)
        ps = VG.apply_pts(leaf.ctm, [(l, b), (r, b), (r, t), (l, t)])
        return (*ps.min(0), *ps.max(0))

    # ---- pintar solo un objeto
    def _set(self, o, on: bool, deep: bool = True) -> None:
        self.R.FPDFPageObj_SetIsActive(o, on)
        if deep and self.R.FPDFPageObj_GetType(o) == self.R.FPDF_PAGEOBJ_FORM:
            for k in self.kids(o):
                self._set(k, on)

    def solo(self, objs: list, chain: list, box, k: float, backs=((0, 0, 0, 0),)) -> list[np.ndarray]:
        if not self.dark:
            for o in self.top:
                self._set(o, False)
            self.dark = True
        for o in chain:
            self._set(o, True, False)
        for o in objs:
            self._set(o, True)
        try:
            return [_paint(self.page, box, k, b) for b in backs]
        finally:
            for o in chain:
                self._set(o, False, False)
            for o in objs:
                self._set(o, False)

    def zone(self, box, pad: float = 0.0):
        x0, y0, x1, y1 = box
        b = (max(0.0, x0 - pad), max(0.0, y0 - pad), min(self.frame.pw, x1 + pad), min(self.frame.ph, y1 + pad))
        return b if b[2] - b[0] > 1e-3 and b[3] - b[1] > 1e-3 else None

    # ---- una página
    def read_page(self, page, number: int) -> tuple[list[tuple[str, dict]], Frame]:
        R = self.R
        self.page, self.frame, self.dark, self.zones, self.checks = page, Frame(page), False, 0, 0
        self.where = f"página {number}"
        self.segments = 0
        self.hidden_by_name: dict[str, bool] = {}
        n = R.FPDFPage_CountObjects(page)
        if n > MAX_OBJECTS:
            return [("", self.whole(f"tiene {n} objetos y el tope es de {MAX_OBJECTS}"))], self.frame
        self.top = [R.FPDFPage_GetObject(page, i) for i in range(n)]
        self.tp = page.get_textpage()
        try:
            self.chars = self._chars()
            self.total = n
            self.seen: dict[int, tuple[str, bool]] = {}
            self.precheck(self.top, self.frame.m, [], 1.0, False)
            out: list[tuple[str, dict]] = []
            for i, o in enumerate(self.top):
                if i % 40 == 0:
                    self.tick(i / max(1, n))
                name = self.layer_name(o)
                if name and self._hidden(name, o):
                    continue
                for node in self.node(o, self.frame.m, [], 1.0, False, 0):
                    out.append((name, node))
            if R.FPDFPage_GetAnnotCount(page) > 0:
                self.rep.failed("Comentarios, enlaces y campos de formulario", "no se traen", R.FPDFPage_GetAnnotCount(page), self.where)
            return out, self.frame
        except _TooMuch as e:
            return [("", self.whole(str(e)))], self.frame
        finally:
            self.tp.close()

    def whole(self, why: str) -> dict:
        f = self.frame
        k = min(ZONE_PPI / 96, ZONE_PX / max(f.pw, f.ph))
        if getattr(self, "dark", False):
            for o in self.top:
                self._set(o, True)
        px = _paint(self.page, (0, 0, f.pw, f.ph), k, (0, 0, 0, 0))
        self.rep.changed("Página entera", f"a imagen: {why}", 1, self.where)
        return VM.image(self.save_px(px), 0, 0, f.pw, f.ph, "Página")

    def _hidden(self, name: str, o) -> bool:
        """Una capa apagada en el PDF: se comprueba pintándola (una vez por nombre)."""
        if name not in self.hidden_by_name:
            objs = [q for q in self.top if self.layer_name(q) == name]
            f = self.frame
            k = min(1.0, 700 / max(f.pw, f.ph))
            seen = self.solo(objs, [], (0, 0, f.pw, f.ph), k)[0][:, :, 3].any()
            box = [self.bounds(Leaf(q, 0, f.m, [], 1, False)) for q in objs]
            inside = any(b and b[2] > 0 and b[3] > 0 and b[0] < f.pw and b[1] < f.ph and max(b[2] - b[0], b[3] - b[1]) * k > 2 for b in box)
            self.hidden_by_name[name] = inside and not seen
            if self.hidden_by_name[name]:
                self.rep.failed("Capas apagadas", f"«{name}» no se ve en el PDF y no se trae", 1, self.where)
        return self.hidden_by_name[name]

    def node(self, o, ctm, chain, alpha, see, depth) -> list[dict]:
        R = self.R
        t = R.FPDFPageObj_GetType(o)
        tr = bool(R.FPDFPageObj_HasTransparency(o))
        if t == R.FPDF_PAGEOBJ_FORM:
            if depth >= MAX_DEPTH:
                self.rep.failed("Grupos", "demasiados grupos unos dentro de otros", 1, self.where)
                return []
            col = self.color(o)
            own = (col[3] / 255.0) if col else 1.0
            kids = self.kids(o)
            self.total += len(kids)
            if self.total > MAX_OBJECTS:
                raise _TooMuch(f"tiene más de {MAX_OBJECTS} objetos")
            blend = "normal"
            m = VG.mul(ctm, self.matrix(o))
            if tr:
                box = self.zone(self._form_box(o, ctm))  if kids else None
                if box:
                    blend, _ = self.blend([o], chain, box)
            self.precheck(kids, m, chain + [o], alpha * own, see or tr)
            out = []
            for i, k in enumerate(kids):
                if i % 200 == 199:
                    self.tick(None)
                out += self.node(k, m, chain + [o], alpha * own, see or tr, depth + 1)
            out = self.masked(out)
            if not out:
                return []
            if own >= .999 and blend == "normal":
                # el recorte puesto al formulario entero también cuenta (fotos redondas de Illustrator)
                return self._clip(out if len(out) == 1 or depth == 0 and len(self.top) == 1 else [VM.group(out)], self._clips(o, ctm))
            g = VM.group(out)
            g["opacity"] = round(own, 4)
            if blend != "normal":
                g["blend"] = blend
                self.rep.kept("Modos de fusión")
            return self._clip([g], self._clips(o, ctm))
        leaf = Leaf(o, t, ctm, chain, alpha, see)
        if t == R.FPDF_PAGEOBJ_PATH:
            nodes = self.path(leaf, tr)
        elif t == R.FPDF_PAGEOBJ_TEXT:
            nodes = self.text(leaf, tr)
        elif t == R.FPDF_PAGEOBJ_IMAGE:
            nodes = self.image(leaf, tr)
        elif t == R.FPDF_PAGEOBJ_SHADING:
            nodes = self.shading(leaf)
        else:
            nodes = []
        if chain and nodes:
            name = self.layer_name(o)
            if name:
                key = ("in", name)
                if key not in self.hidden_by_name:
                    box = self.zone(self.bounds(leaf) or (0, 0, 0, 0), 1)
                    self.hidden_by_name[key] = bool(box) and not self.solo([o], chain, box, self._k(box, 200))[0][:, :, 3].any()
                    if self.hidden_by_name[key]:
                        self.rep.failed("Capas apagadas", f"«{name}» no se ve en el PDF y no se trae", 1, self.where)
                if self.hidden_by_name[key]:
                    return []
        if any("_zone" in n for n in nodes):                   # pintado ya recortado
            for n in nodes:
                n.pop("_zone", None)
            return nodes
        clips = self._clips(o, ctm)
        for n in nodes:
            n["_clip"] = clips
        return nodes if not chain else nodes

    def precheck(self, objs, ctm, chain, alpha: float, see: bool) -> None:
        """Mira de una vez las formas que no se pisan entre sí: pintadas solas, ¿son del color plano que dicen?, ¿con
        qué fusión? → `self.seen`. Lo que no cabe en `BINS` tandas lo mira `path` una a una."""
        R, f = self.R, self.frame
        k = min(1.0, 1600 / max(f.pw, f.ph))
        cell = 4.0
        gw, gh = int(f.pw / cell) + 2, int(f.ph / cell) + 2
        bins: dict[bool, list] = {False: [], True: []}
        for i, o in enumerate(objs):
            if i % 500 == 499:
                self.tick(None)
            if R.FPDFPageObj_GetType(o) != R.FPDF_PAGEOBJ_PATH:
                continue
            tr = bool(R.FPDFPageObj_HasTransparency(o))
            if not (tr or see or self.patterns):
                continue
            mode, st = C.c_int(), C.c_int()
            R.FPDFPath_GetDrawMode(o, mode, st)
            if not (mode.value or st.value) or not (mode.value or tr or see):
                continue
            b = self.bounds(Leaf(o, 0, ctm, chain, alpha, see))
            if not b or b[2] < 0 or b[3] < 0 or b[0] > f.pw or b[1] > f.ph:
                continue
            if min(b[2] - b[0], b[3] - b[1]) <= 2.5 and not tr and not see:
                self.seen[_id(o)] = ("normal", False)
                continue
            b = (max(0.0, b[0] - 1), max(0.0, b[1] - 1), min(f.pw, b[2] + 1), min(f.ph, b[3] + 1))
            g = (slice(int(b[1] / cell), int(b[3] / cell) + 1), slice(int(b[0] / cell), int(b[2] / cell) + 1))
            for grid, items in bins[tr]:
                if not grid[g].any():
                    break
            else:
                if len(bins[tr]) >= BINS:
                    continue
                grid, items = np.zeros((gh, gw), bool), []
                bins[tr].append((grid, items))
            grid[g] = True
            items.append((o, b, self.color(o) if mode.value else None, self.color(o, True) if st.value else None))
        for tr, groups in bins.items():
            for _, items in groups:
                if len(items) < 3 and tr:
                    continue                                   # de una en una sale igual, y con más detalle
                self.tick(None)
                px = self.solo([q[0] for q in items], chain, (0, 0, f.pw, f.ph), k, ((0, 0, 0, 0), *(BACKS if tr else ())))
                for o, b, fill, stroke in items:
                    c = (slice(int(b[1] * k), max(int(b[1] * k) + 1, math.ceil(b[3] * k))), slice(int(b[0] * k), max(int(b[0] * k) + 1, math.ceil(b[2] * k))))
                    blend = "normal"
                    if tr:
                        blend, err = guess_blend(px[0][c], [q[c] for q in px[1:]])
                        if err > 6 or px[0][c][:, :, 3].max() < 3:      # no se ve: `path` la mira sola
                            continue
                    odd = self._odd(px[0][c], fill if fill else stroke, alpha, both=stroke if fill else None)
                    self.seen[_id(o)] = (blend, odd)

    def _form_box(self, o, ctm):
        v = [C.c_float() for _ in range(4)]
        if not self.R.FPDFPageObj_GetBounds(o, *v):
            return (0, 0, self.frame.pw, self.frame.ph)
        l, b, r, t = (q.value for q in v)
        ps = VG.apply_pts(ctm, [(l, b), (r, b), (r, t), (l, t)])
        return (*ps.min(0), *ps.max(0))

    # ---- recortes
    def _segments(self, count, get) -> list[dict]:
        """Subtrazados con las curvas del PDF, en sus coordenadas."""
        R = self.R
        subs, cur, pend = [], None, []
        x, y = C.c_float(), C.c_float()
        self.segments += count
        if self.segments > MAX_SEGMENTS:
            raise _TooMuch(f"tiene más de {MAX_SEGMENTS} puntos")
        for j in range(count):
            s = get(j)
            t = R.FPDFPathSegment_GetType(s)
            R.FPDFPathSegment_GetPoint(s, x, y)
            p = (x.value, y.value)
            if not (math.isfinite(p[0]) and math.isfinite(p[1])):
                continue
            if t == R.FPDF_SEGMENT_MOVETO:
                cur = {"nodes": [VM.corner(*p)], "closed": False}
                subs.append(cur)
                pend = []
            elif cur is None:
                continue
            elif t == R.FPDF_SEGMENT_LINETO:
                cur["nodes"].append(VM.corner(*p))
            elif t == R.FPDF_SEGMENT_BEZIERTO:
                pend.append(p)
                if len(pend) == 3:
                    cur["nodes"][-1]["o"] = list(pend[0])
                    cur["nodes"].append({"p": list(pend[2]), "i": list(pend[1]), "o": list(pend[2])})
                    pend = []
            if R.FPDFPathSegment_GetClose(s) and not pend:
                _close(cur)
                first = cur["nodes"][0]["p"]
                cur = {"nodes": [VM.corner(*first)], "closed": False}
                subs.append(cur)
        return [q for q in subs if len(q["nodes"]) > 1]

    def _clips(self, o, ctm) -> list[list[dict]]:
        R = self.R
        c = R.FPDFPageObj_GetClipPath(o)
        n = R.FPDFClipPath_CountPaths(c) if c else 0
        out = []
        for i in range(max(0, min(n, 64))):
            subs = self._segments(max(0, R.FPDFClipPath_CountPathSegments(c, i)), lambda j: R.FPDFClipPath_GetPathSegment(c, i, j))
            for s in subs:
                _close(s)
            out.append(_round(VG.transform_subs(subs, ctm)) if subs else [])
        return out

    def _clip(self, nodes: list[dict], clips) -> list[dict]:
        for n in nodes:
            n["_clip"] = clips
        return nodes

    def masked(self, nodes: list[dict]) -> list[dict]:
        """Quita los recortes que no cortan nada y junta en un grupo los seguidos que comparten recorte."""
        runs: list[tuple[str, list, list]] = []
        for n in join_lines(nodes):
            clips = n.pop("_clip", None) or []
            box = _visual(n)
            rects, others, empty = None, [], False
            for subs in clips:
                if not subs:
                    empty = True
                    continue
                r = _as_rect(subs)
                if r is None:
                    others.append(subs)
                elif rects is None:
                    rects = r
                else:
                    rects = (max(rects[0], r[0]), max(rects[1], r[1]), min(rects[2], r[2]), min(rects[3], r[3]))
            page = (0.0, 0.0, self.frame.pw, self.frame.ph)
            if rects and (rects[2] - rects[0] <= 0 or rects[3] - rects[1] <= 0) or empty:
                continue                                       # recortado del todo: en el PDF no se ve
            if rects and box:
                if rects[2] < box[0] or rects[0] > box[2] or rects[3] < box[1] or rects[1] > box[3]:
                    continue
                seen = (max(box[0], page[0]), max(box[1], page[1]), min(box[2], page[2]), min(box[3], page[3]))
                e = .06 * n["size"] if n["type"] == "text" else .02      # el borde de una letra que apenas asoma
                if rects[0] <= seen[0] + e and rects[1] <= seen[1] + e and rects[2] >= seen[2] - e and rects[3] >= seen[3] - e:
                    rects = None
            use = others + ([VG.rect_subs(rects[0], rects[1], rects[2] - rects[0], rects[3] - rects[1])] if rects else [])
            key = repr(use) if use else ""
            if runs and runs[-1][0] == key:
                runs[-1][1].append(n)
            else:
                runs.append((key, [n], use))
        out = []
        for key, ns, use in runs:
            if not use:
                out += ns
                continue
            self.rep.kept("Recortes")
            inner = ns
            for subs in use:
                g = inner[0] if len(inner) == 1 and not inner[0].get("mask") and inner[0]["type"] == "group" else VM.group(inner, "Recorte")
                g["mask"] = VM.path(subs, VM.style(fill="#FFFFFF", stroke=None), "Máscara")
                inner = [g]
            out += inner
        return out

    # ---- comprobar pintando
    def _k(self, box, side: float) -> float:
        return min(4.0, side / max(box[2] - box[0], box[3] - box[1], 1e-3))

    def blend(self, objs, chain, box) -> tuple[str, np.ndarray]:
        px = self.solo(objs, chain, box, self._k(box, 96), ((0, 0, 0, 0), *BACKS))
        mode, err = guess_blend(px[0], px[1:])
        if err > 6:
            self.rep.changed("Modos de fusión", "hay uno que no se reconoce: se ve como normal", 1, self.where)
            mode = "normal"
        return mode, px[0]

    def look(self, leaf: Leaf, box) -> np.ndarray:
        return self.solo([leaf.raw], leaf.chain, box, self._k(box, 260))[0]

    def raster(self, leaf: Leaf, box, what: str, how: str, name: str) -> list[dict]:
        z = self.zone(box, 1.0)
        if not z:
            return []
        self.zones += 1
        if self.zones > MAX_ZONES:
            raise _TooMuch(f"tiene más de {MAX_ZONES} zonas que solo se pueden traer como imagen")
        k = min(ZONE_PPI / 96, ZONE_PX / max(z[2] - z[0], z[3] - z[1]))
        px = self.solo([leaf.raw], leaf.chain, z, k)[0]
        if not px[:, :, 3].any():
            return []
        if leaf.alpha < .999:                                  # la opacidad del grupo la pone el grupo
            px[:, :, 3] = np.clip(px[:, :, 3] / max(.01, leaf.alpha), 0, 255).astype(np.uint8)
        self.rep.changed(what, how, 1, self.where)
        n = VM.image(self.save_px(px), z[0], z[1], px.shape[1] / k, px.shape[0] / k, name)
        n["_zone"] = True
        return [n]

    # ---- trazados
    def path(self, leaf: Leaf, tr: bool) -> list[dict]:
        R, o = self.R, leaf.raw
        mode, st = C.c_int(), C.c_int()
        R.FPDFPath_GetDrawMode(o, mode, st)
        if not mode.value and not st.value:
            return []
        raw = self._segments(max(0, R.FPDFPath_CountSegments(o)), lambda j: R.FPDFPath_GetPathSegment(o, j))
        if not raw:
            return []
        T = VG.mul(leaf.ctm, self.matrix(o))
        s1, s2, even = _scales(T)
        if s1 < 1e-9:
            return []
        fill = self.color(o) if mode.value else None
        stroke = self.color(o, True) if st.value else None
        style = VM.style(fill=None, stroke=None, fill_rule="evenodd" if mode.value == R.FPDF_FILLMODE_ALTERNATE else "nonzero")
        if stroke:
            w = C.c_float()
            R.FPDFPageObj_GetStrokeWidth(o, w)
            style["cap"] = {1: "round", 2: "square"}.get(R.FPDFPageObj_GetLineCap(o), "butt")
            style["join"] = {1: "round", 2: "bevel"}.get(R.FPDFPageObj_GetLineJoin(o), "miter")
            style["stroke_w"] = w.value if w.value > 0 else .5 / math.sqrt(s1 * s2)      # 0 = «lo más fino que se pueda»
            n = R.FPDFPageObj_GetDashCount(o)
            if 0 < n <= 64:
                d = (C.c_float * n)()
                if R.FPDFPageObj_GetDashArray(o, d, n) and sum(d) > 0:
                    style["dash"] = [float(v) for v in d]
                    ph = C.c_float()
                    if R.FPDFPageObj_GetDashPhase(o, ph) and abs(ph.value) > 1e-3:
                        self.rep.changed("Líneas discontinuas", "empiezan en otro punto del trazo", 1, self.where)
        keep = bool(stroke) and not even                       # trazo que se deforma: la matriz se queda en el nodo
        subs = raw if keep else _round(VG.transform_subs(raw, T))
        if stroke and not keep:
            k = math.sqrt(s1 * s2)
            style["stroke_w"] = round(style["stroke_w"] * k, 4)
            style["dash"] = [round(v * k, 4) for v in style["dash"]]
        blend = "normal"
        grad, unseen = None, False
        page_subs = subs if not keep else _round(VG.transform_subs(raw, T))
        box = VG.subs_bbox(page_subs)
        # Un relleno con degradado o trama dice ser de un color cualquiera (blanco, negro, el anterior…): se pinta y se mira.
        # `precheck` ya ha mirado de una vez las que no se pisan; aquí, de una en una, las que quedaron fuera.
        known = self.seen.get(_id(o))
        if known:
            blend = known[0]
            look = known[1]
        else:
            look = bool(box) and (tr or leaf.see or self.patterns and fill and min(box[2] - box[0], box[3] - box[1]) > 2.5)
            if look:
                self.checks += 1
                if self.checks > MAX_CHECKS:
                    look = False
                    self.rep.changed("Trazados", "sin comprobar si llevaban degradado o fusión: hay demasiados encimados", 1, self.where)
        if look:
            pad = (style["stroke_w"] * (s2 if keep else 1) if stroke else 0) + .5
            z = self.zone(box, pad)
            if z:
                if tr and not known:
                    blend, px = self.blend([o], leaf.chain, z)
                else:
                    px = self.solo([o], leaf.chain, z, self._k(z, 96))[0]
                bad = self._odd(px, fill if fill else stroke, leaf.alpha, both=stroke if fill else None)
                # dice ser opaca y no pinta nada: lleva una transparencia (máscara suave) que aquí no se sabe leer
                unseen = tr and min(z[2] - z[0], z[3] - z[1]) > 2.5 and px[:, :, 3].max() < 3 and (fill or stroke)[3] * leaf.alpha > 12
                g = None
                if bad:
                    big = self.look(leaf, z)
                    k = self._k(z, 260)
                    g = fit_gradient(big, leaf.alpha) if fill and not stroke else None
                    if g and _flat(g, fill):
                        pass                                       # era liso: una forma con muchos picos
                    elif g:
                        grad = (g, (z[0], z[1]), k)
                    else:
                        out = self.raster(leaf, (z[0], z[1], z[2], z[3]), "Rellenos especiales (tramas, máscaras suaves o degradados complejos)",
                                          "a imagen de esa zona", "Relleno (imagen)")
                        return self._blended(out, blend)
        op = 1.0
        if fill and stroke:
            style["fill"], style["stroke"] = _hex(fill), _hex(stroke)
        elif fill:
            style["fill"], op = _hex((*fill[:3], 255)), fill[3] / 255.0
        else:
            style["stroke"], op = _hex((*stroke[:3], 255)), stroke[3] / 255.0
        n = _simple(subs, style) if not keep else VM.path(subs, style)
        if keep:
            n["transform"] = [round(v, 8) for v in T]
        if grad:
            g, org, k = grad
            n["style"]["fill"] = paint_from_fit(g, org, k, VG.subs_bbox(VG.shape_subs(n)))
            op = 1.0
            self.rep.kept("Degradados", 1, "se reconocen por cómo quedan pintados y se comprueban")
        n["opacity"] = round(op, 4)
        if unseen:                                             # no se pierde: queda oculta en Capas
            n["visible"], n["name"] = False, "Forma con transparencia (oculta)"
            self.rep.failed("Formas con una transparencia que no se ha podido leer", "están en Capas, ocultas", 1, self.where)
            return [n]
        self.rep.kept("Trazados")
        return self._blended([n], blend)

    def _blended(self, nodes, blend):
        if blend != "normal":
            for n in nodes:
                n["blend"] = blend
            self.rep.kept("Modos de fusión")
        return nodes

    @staticmethod
    def _odd(px: np.ndarray, col, alpha: float, both=None) -> bool:
        """¿Lo pintado no es el color plano que dice el objeto? (degradado, trama, máscara suave)."""
        a = px[:, :, 3].astype(float)
        if a.max() < 3:
            return False
        want = col[3] * alpha
        m = _erode(a > 0, 2)
        if m.sum() < 12:
            m = a >= a.max() - 1
            if a.max() < want * .5:                             # finísimo: no hay interior que mirar
                return False
        ok = np.abs(a - want) <= 4
        rgb = px[:, :, :3].astype(float)
        ok &= np.abs(rgb - np.array(col[:3], float)).max(2) <= max(4.0, 700.0 / max(1.0, want))
        if both is not None:
            ok |= (np.abs(rgb - np.array(both[:3], float)).max(2) <= 6) & (a >= both[3] * alpha - 4)
            return bool((~ok & m).sum() > .35 * m.sum())
        return bool((~ok & m).sum() > .04 * m.sum())

    def shading(self, leaf: Leaf) -> list[dict]:
        clips = self._clips(leaf.raw, leaf.ctm)
        f = self.frame
        shape = next((c for c in reversed(clips) if c and _as_rect(c) is None), None) or next((c for c in reversed(clips) if c), None)
        subs = shape or VG.rect_subs(0, 0, f.pw, f.ph)
        box = VG.subs_bbox(subs)
        z = self.zone(box) if box else None
        if not z:
            return []
        blend, px = self.blend([leaf.raw], leaf.chain, z) if self.R.FPDFPageObj_HasTransparency(leaf.raw) else ("normal", None)
        k = self._k(z, 260)
        big = self.look(leaf, z)
        if not big[:, :, 3].any():
            return []
        g = fit_gradient(big, leaf.alpha)
        if not g:
            return self._blended(self.raster(leaf, z, "Degradados", "a imagen de esa zona: son de malla o de una forma que no se reconoce",
                                             "Degradado (imagen)"), blend)
        n = _simple(subs, VM.style(fill="#000000", stroke=None))
        n["name"] = "Degradado"
        n["style"]["fill"] = paint_from_fit(g, (z[0], z[1]), k, VG.subs_bbox(VG.shape_subs(n)))
        self.rep.kept("Degradados", 1, "se reconocen por cómo quedan pintados y se comprueban")
        return self._blended([n], blend)

    # ---- imágenes
    def save_px(self, px: np.ndarray) -> str:
        from PIL import Image
        im = Image.fromarray(px, "RGBA")
        if im.getextrema()[3][0] == 255:
            im = im.convert("RGB")
        b = io.BytesIO()
        im.save(b, "PNG", compress_level=3)
        return self.save(b.getvalue(), ".png")

    def save(self, data: bytes, ext: str) -> str:
        h = hashlib.sha256(data).hexdigest()[:20]
        if h not in self.images:
            os.makedirs(self.res, exist_ok=True)
            p = os.path.join(self.res, h + ext)
            if not os.path.exists(p):
                with open(p + ".tmp", "wb") as f:
                    f.write(data)
                os.replace(p + ".tmp", p)
            self.images[h] = p
        return self.images[h]

    def _jpeg(self, o) -> bytes | None:
        """El JPEG de dentro sin tocar, si es lo único que hay (sin máscara, en RGB o gris)."""
        R = self.R
        if R.FPDFImageObj_GetImageFilterCount(o) != 1:
            return None
        b = C.create_string_buffer(64)
        R.FPDFImageObj_GetImageFilter(o, 0, b, 64)
        md = R.FPDF_IMAGEOBJ_METADATA()
        if b.value != b"DCTDecode" or not R.FPDFImageObj_GetImageMetadata(o, self.page, md):
            return None
        if md.colorspace not in (R.FPDF_COLORSPACE_DEVICERGB, R.FPDF_COLORSPACE_DEVICEGRAY, R.FPDF_COLORSPACE_CALRGB, R.FPDF_COLORSPACE_ICCBASED):
            return None
        n = R.FPDFImageObj_GetImageDataRaw(o, None, 0)
        if not 4 < n <= MAX_FILE:
            return None
        d = (C.c_ubyte * n)()
        R.FPDFImageObj_GetImageDataRaw(o, d, n)
        d = bytes(d)
        if d[:2] != b"\xff\xd8":
            return None
        from PIL import Image
        try:
            with Image.open(io.BytesIO(d)) as im:
                return d if im.mode in ("RGB", "L") else None
        except (OSError, ValueError, Image.DecompressionBombError):
            return None

    def image(self, leaf: Leaf, tr: bool) -> list[dict]:
        R, o = self.R, leaf.raw
        w, h = C.c_uint(), C.c_uint()
        T = VG.mul(leaf.ctm, self.matrix(o))
        s1, _, _ = _scales(T)
        if not R.FPDFImageObj_GetImagePixelSize(o, w, h) or not w.value or not h.value or s1 < 1e-9:
            self.rep.failed("Imágenes", "está vacía o dañada", 1, self.where)
            return []
        W, H = w.value, h.value
        if W * H > 40 * MAX_IMAGE or self.image_px + min(W * H, MAX_IMAGE) > MAX_IMAGES:
            self.rep.failed("Imágenes", "demasiado grande", 1, self.where)
            return []
        box = self.bounds(leaf) or (0, 0, 0, 0)
        z = self.zone(box, .5)
        blend, op, plain = "normal", 1.0, None
        if tr and z:
            blend, plain = self.blend([o], leaf.chain, z)
        soft = self._soft(leaf, box) if leaf.see else None      # la máscara de opacidad de un conjunto (fotos redondas de Illustrator)
        href = None
        m = R.FS_MATRIX()
        R.FPDFPageObj_GetMatrix(o, m)

        def pixels(pw, ph):
            R.FPDFPageObj_SetMatrix(o, R.FS_MATRIX(pw, 0, 0, ph, 0, 0))
            try:
                bmp = R.FPDFImageObj_GetRenderedBitmap(self.doc, self.page, o)
            finally:
                R.FPDFPageObj_SetMatrix(o, m)
            return _bitmap(R, bmp) if bmp else None
        small = pixels(min(W, 256), min(H, 256))
        if small is not None and not tr and soft is None and small[:, :, 3].min() == 255:      # sin máscara: el JPEG vale tal cual
            d = self._jpeg(o)
            if d:
                href = self.save(d, ".jpg")
                self.image_px += W * H
        if href is None:
            k = min(1.0, math.sqrt(MAX_IMAGE / (W * H)))
            px = pixels(W * k, H * k)
            if px is None:
                self.rep.failed("Imágenes", "no se puede leer", 1, self.where)
                return []
            self.image_px += px.shape[0] * px.shape[1]
            if plain is not None and px[:, :, 3].any():
                seen, own = plain[:, :, 3], px[:, :, 3]
                op = float(seen.max()) / 255.0 / max(.004, float(own.max()) / 255.0) / max(.01, leaf.alpha)
                op = 1.0 if op > .985 else max(0.0, op)
            if soft is not None:
                straight = abs(T[1]) < 1e-9 and abs(T[2]) < 1e-9 and T[0] > 0 and T[3] < 0
                if not straight or not self._put_soft(px, soft):
                    return self.raster(leaf, box, "Máscaras de opacidad", "la imagen entra ya recortada, a imagen de esa zona", "Imagen")
            if k < 1:
                self.rep.changed("Imágenes", "reducidas: pasaban del tope de tamaño", 1, self.where)
            href = self.save_px(px)
        self.rep.kept("Imágenes")
        if abs(T[1]) < 1e-9 and abs(T[2]) < 1e-9 and T[0] > 0 and T[3] < 0:
            n = VM.image(href, round(T[4], 4), round(T[5] + T[3], 4), round(T[0], 4), round(-T[3], 4), "Imagen")
        else:
            n = VM.image(href, 0, 0, W, H, "Imagen")
            n["transform"] = VG.mul(T, [1.0 / W, 0, 0, -1.0 / H, 0, 1])
        n["opacity"] = round(op, 4)
        return self._blended([n], blend)

    def _soft(self, leaf: Leaf, box) -> np.ndarray | None:
        """Lo que deja ver de la imagen el conjunto que la lleva (0..255), o None si la deja entera."""
        z = self.zone(box)
        if not z or max(abs(p - q) for p, q in zip(z, box)) > .02:      # asoma de la página: no se puede medir entera
            return None
        a = self.solo([leaf.raw], leaf.chain, z, max(1.0, self._k(z, 700)))[0][:, :, 3].astype(float) / max(.01, leaf.alpha)
        a = np.clip(a, 0, 255)
        mid = a[2:-2, 2:-2]
        return a.astype(np.uint8) if mid.size and mid.min() < 250 else None

    @staticmethod
    def _put_soft(px: np.ndarray, soft: np.ndarray) -> bool:
        """Pone esa máscara en la imagen. False si no es la imagen la que la explica (tiene su propia transparencia)."""
        from PIL import Image
        if px[:, :, 3].min() < 250:
            return False
        px[:, :, 3] = np.asarray(Image.fromarray(soft).resize((px.shape[1], px.shape[0]), Image.BICUBIC))
        return True

    # ---- textos
    def _chars(self) -> dict[int, list[tuple[int, float, float]]]:
        """Letras de cada objeto de texto con el sitio donde empiezan (puntos de la página)."""
        R, tp = self.R, self.tp
        out: dict[int, list] = {}
        x, y = C.c_double(), C.c_double()
        n = max(0, R.FPDFText_CountChars(tp))
        if n > 600_000:
            raise _TooMuch("tiene demasiadas letras")
        for i in range(n):
            if R.FPDFText_IsGenerated(tp, i) == 1:
                continue
            o = R.FPDFText_GetTextObject(tp, i)
            if not o:
                continue
            R.FPDFText_GetCharOrigin(tp, i, x, y)
            out.setdefault(C.cast(o, C.c_void_p).value, []).append((R.FPDFText_GetUnicode(tp, i), x.value, y.value))
        return out

    def _font(self, o):
        R = self.R
        f = R.FPDFTextObj_GetFont(o)
        if not f:
            return None, "", ""
        names = []
        for fn in (R.FPDFFont_GetBaseFontName, R.FPDFFont_GetFamilyName):
            b = C.create_string_buffer(256)
            fn(f, b, 256)
            names.append(b.value.decode("utf-8", "replace"))
        return f, names[0], names[1]

    def text(self, leaf: Leaf, tr: bool) -> list[dict]:
        R, o = self.R, leaf.raw
        mode = R.FPDFTextObj_GetTextRenderMode(o)
        chars = [(ch, x, y) for ch, x, y in self.chars.get(C.cast(o, C.c_void_p).value, ()) if ch not in (0, 10, 13)]
        if mode == 3:
            self.rep.failed("Texto invisible", "no se ve en el PDF (suele ser el de un escaneado) y no se trae", 1, self.where)
            return []
        if mode >= 4:
            self.rep.failed("Recortes con forma de letras", "lo que recortaban entra sin recortar", 1, self.where)
            if mode == 7:
                return []
        size = C.c_float()
        R.FPDFTextObj_GetFontSize(o, size)
        T = VG.mul(leaf.ctm, self.matrix(o))
        s1, s2, even = _scales(T)
        box = self.bounds(leaf)
        if s1 < 1e-9 or not size.value or not box:
            return []
        f, base, fam = self._font(o)
        fill = self.color(o) if mode % 4 in (0, 2) else None
        stroke = self.color(o, True) if mode % 4 in (1, 2) else None
        blend, odd = "normal", False
        z = self.zone(box, 1)
        if z and (tr or leaf.see or (fill and fill[:3] == (255, 255, 255))):
            blend, px = self.blend([o], leaf.chain, z) if tr else ("normal", self.solo([o], leaf.chain, z, self._k(z, 260))[0])
            col = fill or stroke
            a = px[:, :, 3]
            top = a >= max(8, a.max() * .97)
            odd = bool(top.any()) and (np.abs(px[:, :, :3][top].astype(float) - np.array(col[:3])).max(1) > 40).mean() > .2
        readable = bool(chars) and all(ch >= 32 and not 0xE000 <= ch <= 0xF8FF and ch != 0xFFFD for ch, _, _ in chars) and f
        if odd or not readable:
            why = "a imagen: el relleno no es un color liso" if odd else "a imagen: el PDF no dice qué letras son"
            return self._blended(self.raster(leaf, box, "Textos", why, "Texto (imagen)"), blend)
        txt = "".join(chr(ch) for ch, _, _ in chars)
        if not txt.strip():
            return []
        k = math.sqrt(s1 * s2)
        col = fill or stroke
        st = VM.style(fill=_hex((*fill[:3], 255)) if fill else None, stroke=_hex((*stroke[:3], 255)) if stroke else None)
        if stroke:
            w = C.c_float()
            R.FPDFPageObj_GetStrokeWidth(o, w)
            st["stroke_w"] = round(max(.05, w.value * _scales(leaf.ctm)[0]), 4)
        family, weight, italic, have = font_of(base, fam, self.fonts)
        if not have:
            self.missing[family] = self.missing.get(family, 0) + 1
        pts = VG.apply_pts(self.frame.m, [(x, y) for _, x, y in chars])
        lin = [T[0] / k, T[1] / k, -T[2] / k, -T[3] / k]        # la letra con la y hacia abajo
        em = abs(size.value) * k
        if size.value < 0:
            lin = [-v for v in lin]
        if self.texts == "outline" or (self.texts == "auto" and not have):
            n = self.outlines(f, chars, pts, lin, em, st)
            if n is None:
                return self._blended(self.raster(leaf, box, "Textos", "a imagen: no se pueden leer sus letras", "Texto (imagen)"), blend)
            how = "a contornos, como has pedido" if self.texts == "outline" else f"a contornos: no tienes la fuente «{family}»"
            self.rep.changed("Textos", how, 1, self.where)
            n["name"] = txt.strip()[:28]
        else:
            if not have:
                self.rep.changed("Textos", f"editables con otra fuente: no tienes «{family}»", 1, self.where)
            n = VM.text(txt, 0, 0, st, family=family, size=round(em, 4), weight=weight, italic=italic)
            if abs(lin[0] - 1) < 1e-4 and abs(lin[3] - 1) < 1e-4 and abs(lin[1]) < 1e-4 and abs(lin[2]) < 1e-4:
                n["x"], n["y"] = round(float(pts[0][0]), 4), round(float(pts[0][1]), 4)
            else:
                n["transform"] = [round(v, 8) for v in lin] + [round(float(pts[0][0]), 4), round(float(pts[0][1]), 4)]
            u = np.array(lin[:2]) / max(1e-9, math.hypot(*lin[:2]))
            along = (pts - pts[0]) @ u / max(1e-9, math.hypot(*lin[:2]))
            n["_box"] = box
            n["_run"] = {"lin": lin, "p0": [float(v) for v in pts[0]], "u": [float(v) for v in u], "at": [float(v) for v in along],
                         "adv": self._width(f, chars[-1][0], em)}
        n["opacity"] = round(col[3] / 255.0, 4)
        return self._blended([n], blend)

    def _width(self, f, ch: int, em: float) -> float:
        w = C.c_float()
        return w.value * em / 100 if self.R.FPDFFont_GetGlyphWidth(f, ch, 100.0, w) and w.value > 0 else .5 * em

    def outlines(self, f, chars, pts, lin, em, st) -> dict | None:
        R = self.R
        subs = []
        for (ch, _, _), p in zip(chars, pts):
            if chr(ch).isspace() or ch == 0xA0:
                continue
            g = R.FPDFFont_GetGlyphPath(f, ch, 1.0)
            n = R.FPDFGlyphPath_CountGlyphSegments(g) if g else -1
            if n <= 0:
                return None
            q = self._segments(n, lambda j: R.FPDFGlyphPath_GetGlyphPathSegment(g, j))
            for s in q:
                _close(s)
            e = em
            subs += VG.transform_subs(q, [lin[0] * e, lin[1] * e, -lin[2] * e, -lin[3] * e, float(p[0]), float(p[1])])
        return VM.path(_round(subs), st) if subs else None


def _id(o) -> int:
    return C.cast(o, C.c_void_p).value or 0


def _flat(g: dict, col) -> bool:
    return all(max(abs(a - b) for a, b in zip(VP.rgba(c), col)) <= 5 for _, c in g["stops"])


def has_patterns(data: bytes) -> bool:
    """¿Hay algún degradado o trama de relleno en el archivo? Todos llevan /PatternType, suelto o en un ObjStm."""
    if b"/PatternType" in data or b"/Encrypt" in data:
        return True
    total = 0
    for m in re.finditer(rb"/ObjStm\b", data):
        i = data.find(b"stream", m.end(), m.end() + 2000)
        if i < 0:
            return True
        i += 8 if data[i + 6:i + 8] == b"\r\n" else 7
        try:
            body = zlib.decompressobj().decompress(data[i:], 32 << 20)
        except zlib.error:
            return True                                        # con otro filtro: se da por hecho que puede haberlos
        total += len(body)
        if b"/PatternType" in body or total > 256 << 20:
            return True
    return False


class _TooMuch(Exception):
    pass


# ---------------------------------------------------------------- ayudas de geometría
def _hex(c) -> str:
    return VP.hexa(*c[:4]) if c[3] < 255 else VP.hexa(*c[:3])


def _scales(m) -> tuple[float, float, bool]:
    """Escala menor y mayor de una matriz, y si estira igual en todas las direcciones."""
    a, b, c, d = m[:4]
    s = (a * a + b * b + c * c + d * d) / 2
    q = math.sqrt(max(0.0, s * s - (a * d - b * c) ** 2))
    lo, hi = math.sqrt(max(0.0, s - q)), math.sqrt(s + q)
    return lo, hi, hi - lo <= 1e-3 * max(hi, 1e-12)


def _close(s: dict) -> None:
    ns = s["nodes"]
    if len(ns) > 2 and math.dist(ns[0]["p"], ns[-1]["p"]) < 1e-3 * max(1.0, abs(ns[0]["p"][0]), abs(ns[0]["p"][1])) * .1 + 1e-5:
        ns[0]["i"] = ns[-1]["i"]
        ns.pop()
    s["closed"] = True


def _round(subs: list[dict]) -> list[dict]:
    for s in subs:
        for n in s["nodes"]:
            for k in ("p", "i", "o"):
                n[k] = [round(float(n[k][0]), 4), round(float(n[k][1]), 4)]
    return subs


def _straight(n) -> bool:
    return n["i"] == n["p"] and n["o"] == n["p"]


def _as_rect(subs) -> tuple | None:
    if len(subs) != 1 or len(subs[0]["nodes"]) != 4 or not all(_straight(n) for n in subs[0]["nodes"]):
        return None
    ps = [n["p"] for n in subs[0]["nodes"]]
    for a, b in zip(ps, ps[1:] + ps[:1]):
        if abs(a[0] - b[0]) > .002 and abs(a[1] - b[1]) > .002:
            return None
    xs, ys = [p[0] for p in ps], [p[1] for p in ps]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    return (x0, y0, x1, y1) if len({(round(p[0], 2), round(p[1], 2)) for p in ps}) == 4 else None


def _simple(subs, st) -> dict:
    """Un rectángulo o una elipse, como tales (se editan mejor); lo demás, trazado."""
    if len(subs) == 1 and subs[0]["closed"] and len(subs[0]["nodes"]) == 4 and not st.get("dash"):
        r = _as_rect(subs)
        if r:
            return VM.rect(r[0], r[1], round(r[2] - r[0], 4), round(r[3] - r[1], 4), st=st)
        if not any(_straight(n) for n in subs[0]["nodes"]):
            x0, y0, x1, y1 = VG.subs_bbox(subs)
            rx, ry = (x1 - x0) / 2, (y1 - y0) / 2
            tol = 4e-3 * max(rx, ry) + .002
            pts = [q for s in VG.ellipse_subs((x0 + x1) / 2, (y0 + y1) / 2, rx, ry) for n in s["nodes"] for q in (n["p"], n["i"], n["o"])]
            if all(min(math.dist(q, p) for p in pts) <= tol for n in subs[0]["nodes"] for q in (n["p"], n["i"], n["o"])):
                return VM.ellipse(round((x0 + x1) / 2, 4), round((y0 + y1) / 2, 4), round(rx, 4), round(ry, 4), st)
    if len(subs) == 1 and not subs[0]["closed"] and len(subs[0]["nodes"]) == 2 and all(_straight(n) for n in subs[0]["nodes"]) and st["stroke"]:
        (a, b) = (n["p"] for n in subs[0]["nodes"])
        return VM.line(*a, *b, st=dict(st, fill=None))
    return VM.path(subs, st)


def _visual(n: dict):
    """Caja de lo que pinta un nodo (con su trazo)."""
    if n["type"] == "group":
        b = None
        for c in n["children"]:
            q = _visual(c)
            b = VG.union(b, q) if b and q else (b or q)
        return b
    if n["type"] == "text":
        return n.get("_box")
    b = VG.node_bbox(n, n["transform"])
    st = n.get("style") or {}
    if b and st.get("stroke"):
        p = st["stroke_w"] * _scales(n["transform"])[1] * (2 if st.get("join") == "miter" and n["type"] != "ellipse" else .75)
        b = (b[0] - p, b[1] - p, b[2] + p, b[3] + p)
    return b


def _bitmap(R, bmp) -> np.ndarray | None:
    try:
        w, h, st, f = (fn(bmp) for fn in (R.FPDFBitmap_GetWidth, R.FPDFBitmap_GetHeight, R.FPDFBitmap_GetStride, R.FPDFBitmap_GetFormat))
        ch = {R.FPDFBitmap_Gray: 1, R.FPDFBitmap_BGR: 3, R.FPDFBitmap_BGRx: 4, R.FPDFBitmap_BGRA: 4}.get(f)
        if not ch or w <= 0 or h <= 0:
            return None
        a = np.ctypeslib.as_array(C.cast(R.FPDFBitmap_GetBuffer(bmp), C.POINTER(C.c_ubyte)), (h, st))[:, :w * ch].reshape(h, w, ch)
        out = np.full((h, w, 4), 255, np.uint8)
        if ch == 1:
            out[:, :, :3] = a
        else:
            out[:, :, :3] = a[:, :, 2::-1]
            if f == R.FPDFBitmap_BGRA:
                out[:, :, 3] = a[:, :, 3]
        return out
    finally:
        R.FPDFBitmap_Destroy(bmp)


# ---------------------------------------------------------------- juntar líneas y páginas (los textos sueltos → líneas)
def join_lines(nodes: list[dict]) -> list[dict]:
    """Los trozos seguidos de una misma línea (misma letra, tamaño, color, renglón y recorte) son un solo texto: muchos
    programas escriben cada letra, o cada palabra, por separado."""
    out: list[dict] = []
    line: list[tuple[dict, float, float]] = []                 # (trozo, dónde empieza, hueco antes)

    def flush():
        if not line:
            return
        size = line[0][0]["size"]
        inner = sorted(g for _, _, g in line[1:])
        single = sum(len(n["text"]) == 1 for n, _, _ in line) > .7 * len(line)
        usual = inner[len(inner) // 2] if len(line) > 3 and single else 0.0           # letras muy separadas: el hueco es su estilo
        need = usual + .12 * size if usual > .02 * size else .13 * size
        words = [g for g in inner if g > need]
        cut = .9 * size if words and max(words) > .9 * size and max(words) > 1.6 * min(words) else 1e9   # una tabulación
        head, txt, at, boxes, end, x0 = None, "", [], [], 0.0, 0.0
        for n, x, gap in line:
            if head is None or gap > cut:
                if head is not None:
                    finish(head, txt, at, boxes)
                head, x0, txt, at, boxes = n, x, n["text"], list(n["_run"]["at"]), [n["_box"]]
                out.append(n)
            else:
                if gap > need and not txt.endswith((" ", "\xa0")) and not n["text"].startswith((" ", "\xa0")):
                    txt += " "
                    at.append(end)
                txt += n["text"]
                at += [x - x0 + v for v in n["_run"]["at"]]
                boxes.append(n["_box"])
            end = at[-1] + n["_run"]["adv"]
        finish(head, txt, at, boxes)
        line.clear()

    def finish(n, txt, at, boxes):
        n["text"] = txt
        n["_run"]["at"] = at
        b = boxes[0]
        for q in boxes[1:]:
            b = VG.union(b, q)
        n["_box"] = b
        n["name"] = VM.text_name(n)

    for n in nodes:
        b = n.get("_run")
        if not b or n.get("mask"):
            flush()
            out.append(n)
            continue
        if line:
            p, a = line[0][0], line[0][0]["_run"]
            if all(p.get(k) == n.get(k) for k in ("family", "size", "weight", "italic", "opacity", "blend", "style", "_clip")) \
                    and max(abs(u - v) for u, v in zip(a["lin"], b["lin"])) < 1e-3:
                d, u, size = np.subtract(b["p0"], a["p0"]), np.array(a["u"]), p["size"]
                x, off = float(d @ u) / max(1e-9, math.hypot(*a["lin"][:2])), abs(float(d @ np.array([-u[1], u[0]])))
                last, lx, _ = line[-1]
                gap = x - lx - last["_run"]["at"][-1] - last["_run"]["adv"]
                if off < .02 * size and -.3 * size < gap < 2.2 * size:
                    line.append((n, x, gap))
                    continue
            flush()
        line.append((n, 0.0, 0.0))
    flush()
    return out


def read(path: str, pages: list[int] | None = None, password: str | None = None, texts: str = "auto",
         installed: dict[str, str] | None = None, res_dir: str = "", progress=None) -> tuple[dict, Report]:
    """(documento de VECTOR nuevo, informe). `pages` desde 0 (None = todas hasta `MAX_PAGES`). `texts`: «auto» =
    editables si está la fuente y si no a contornos, «edit» = siempre editables, «outline» = todos a contornos.
    `installed` = {clave: familia} de las fuentes del equipo (`vector_pdf_open.installed`); None = se dan por buenas.
    `progress(0..1, texto)` → True para cancelar (`Cancelled`). Los textos salen con «_run» hasta `fit_texts`."""
    name = os.path.basename(path)
    with LOCK:
        doc, kind, data = _open(path, password)
        try:
            rep = Report(name, "Illustrator (AI)" if kind == "ai" else "PDF")
            count = len(doc)
            if pages is None:
                pages = list(range(min(count, MAX_PAGES)))
            pages = [p for p in pages if 0 <= p < count][:MAX_PAGES]
            if not pages:
                raise PdfError("No hay ninguna página que abrir.")
            out = VM.new_document(10, 10, os.path.splitext(name)[0])
            out["artboards"], out["root"]["children"] = [], []
            state = {"i": 0}

            def tick(f):
                if progress and progress((state["i"] + (f if f is not None else state.get("f", 0))) / len(pages),
                                         f"Página {pages[state['i']] + 1}"):
                    raise Cancelled()
                state["f"] = f if f is not None else state.get("f", 0)
            rd = Reader(doc, res_dir, texts, installed, rep, tick, has_patterns(data))
            x = row = high = 0.0
            for i, pg in enumerate(pages):
                state["i"] = i
                tick(0.0)
                page = _load(doc, pg)
                if i == 0 and kind == "ai" and _no_pdf_content(page):
                    raise PdfError(AI_HELP)
                nodes, f = rd.read_page(page, pg + 1)
                gap = 60.0 + (max(f.tx, f.pw - f.tx - f.w) if f.trimmed else 0.0) * 2
                if i and x + f.w > 9000 and len(pages) > 6:
                    x, row, high = 0.0, row + high + gap, 0.0
                board = VM.artboard(round(x, 4), round(row, 4), round(f.w, 4), round(f.h, 4), f"Página {pg + 1}")
                out["artboards"].append(board)
                shift = VG.translate(x - f.tx, row - f.ty)
                for lay in _layers(nodes, rd, f"Página {pg + 1}", len(pages) > 1):
                    lay["transform"] = shift
                    out["root"]["children"].append(lay)
                x += f.w + gap
                high = max(high, f.h)
                if f.trimmed:
                    rep.note("La mesa es la página ya cortada; el sangrado y las marcas quedan fuera de ella.")
                page.close()
            tx = sum(1 for n, _, _ in VM.walk(out["root"]) if n.get("type") == "text")
            rep.kept("Textos editables", tx, "línea a línea")
            for fam, n in sorted(rd.missing.items()):
                rep.note(f"No tienes la fuente «{fam}» ({n} {'texto' if n == 1 else 'textos'}).")
            rep.missing = sorted(rd.missing)
            rep.note("Los colores entran en RGB: los de imprenta (CMYK) y las tintas planas se convierten.")
            if kind == "ai":
                rep.note("Se lee el PDF que Illustrator guarda dentro: los efectos y las guías propios de Illustrator "
                         "llegan ya dibujados, no como ajustes.")
            if b"/UserUnit" in data:
                rep.note("El archivo usa una escala propia para formatos muy grandes: comprueba la medida de la mesa.")
            if progress:
                progress(1.0, "")
            return out, rep
        finally:
            doc.close()


def _layers(nodes, rd: Reader, title: str, many: bool) -> list[dict]:
    runs: list[tuple[str, list]] = []
    for name, n in nodes:
        if runs and runs[-1][0] == name:
            runs[-1][1].append(n)
        else:
            runs.append((name, [n]))
    if len(runs) > 60:                                         # capas entremezcladas: una sola, sin cambiar el orden
        rd.rep.changed("Capas", "se entrecruzan demasiado: van en una sola", 1, title.lower())
        runs = [("", [n for _, n in nodes])]
    out, used = [], set()
    for name, ns in runs or [("", [])]:
        label = title if not name else f"{title} · {name}" if many else name
        base, i = label, 2
        while label in used:
            label, i = f"{base} ({i})", i + 1
        used.add(label)
        lay = VM.group(rd.masked(ns), label, layer=True)
        out.append(lay)
        if name:
            rd.rep.kept("Capas")
    return out

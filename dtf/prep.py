"""Preparación de diseños de DTF PRODUCTION (sin Qt al importar): pila de pasos no destructivos.

Un diseño guarda `steps` = [{"id", "type", "on", "p": {…}}]; el archivo original nunca se toca. Cada vez que hace
falta la imagen preparada se lee el original y se aplican los pasos activos en orden (`run`). Los parámetros en
píxeles son píxeles del **original a resolución completa**: en la vista previa (imagen reducida) se escalan, así
que lo que se ve es lo que saldrá.

- Imágenes (PNG, TIFF, JPEG, WebP…): se leen tal cual (con su orientación EXIF) en RGBA.
- Vectores (.pfvector, .svg) y diseños de Graphics: se **rasterizan al tamaño de impresión** a la resolución del
  perfil (DTF imprime píxeles): así su resolución efectiva es siempre la del perfil.
- «Mejorar resolución» en la vista previa no amplía de verdad: multiplica el factor de píxeles (la IA, lenta, solo
  se ejecuta en la imagen final, `full=True`).

`issues` revisa el diseño preparado con el formato de `production_core` (qué, dónde, por qué y cómo arreglarlo).
Las recetas (`save_recipe`/`recipes`) guardan una pila de pasos con nombre en `%APPDATA%\\PhootFlow\\dtf\\recetas`.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import threading
import uuid
from collections import OrderedDict

import numpy as np

import production_core as PC
from textos import claro, coma

MAX_PREVIEW = 1024
VECTOR_KINDS = ("vector", "design")
RASTER_KINDS = ("image", "photo")

# tipo: (nombre, parámetros por defecto, explicación). El orden es el del menú «Añadir paso».
STEPS = {
    "remove_bg": ("Quitar fondo", {"method": "auto", "tolerance": 18.0, "feather": 0.5},
                  "Deja transparente el fondo: color liso, persona (IA local) u objeto."),
    "trim": ("Recortar lo transparente", {"margin_px": 0},
             "Ajusta la imagen a lo que se imprime: el tamaño en mm pasa a ser el del dibujo, no el del lienzo."),
    "crop": ("Recortar", {"box": [0.0, 0.0, 1.0, 1.0]}, "Recorte rectangular (fracciones del ancho y del alto)."),
    "rotate": ("Girar", {"angle": 90.0}, "Gira la imagen; el lienzo crece para que no se corte nada."),
    "flip": ("Reflejar", {"axis": "h"}, "Refleja el dibujo (h = izquierda-derecha, v = arriba-abajo)."),
    "adjust": ("Contraste y color", {"brightness": 0.0, "contrast": 0.0, "saturation": 0.0},
               "Brillo, contraste y saturación (-100…100)."),
    "denoise": ("Quitar ruido", {"strength": 30.0}, "Quita ruido y artefactos JPEG conservando los bordes."),
    "upscale": ("Mejorar resolución", {"factor": 2.0, "ai": True},
                "Amplía ×2…×4 con IA si su modelo está descargado; si no, con el método clásico. El detalle nuevo es inventado."),
    "alpha": ("Transparencias", {"threshold": 128, "despeckle_px": 0, "fill_px": 0},
              "Quita las semitransparencias (sólido o nada según el umbral) y las motas sueltas. En DTF bajo un "
              "píxel a medias el RIP pone blanco o nada: sale un halo."),
    "edges": ("Limpiar bordes", {"shrink_px": 1, "decontaminate": True},
              "Encoge el borde n px y quita el color del fondo antiguo que queda en el contorno."),
}
METHODS = {"auto": "Automático", "color": "Color liso", "person": "Persona (IA)", "object": "Objeto"}


# ------------------------------------------------------------------ pasos (datos)
def new_step(kind: str, **p) -> dict:
    if kind not in STEPS:
        raise ValueError(f"Paso desconocido: {kind}")
    params = copy.deepcopy(STEPS[kind][1])
    params.update(p)
    return clean_step({"id": "s" + uuid.uuid4().hex[:8], "type": kind, "on": True, "p": params})


def _f(v, d, lo, hi):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return d
    return d if v != v else min(max(v, lo), hi)


def clean_step(s) -> dict | None:
    """Sanea un paso leído de disco; None si no es un paso. Los parámetros que no conoce se descartan."""
    if not isinstance(s, dict) or s.get("type") not in STEPS:
        return None
    kind = s["type"]
    base = STEPS[kind][1]
    p = s.get("p") if isinstance(s.get("p"), dict) else {}
    out = {}
    for k, dv in base.items():
        v = p.get(k, dv)
        if isinstance(dv, bool):
            out[k] = bool(v)
        elif isinstance(dv, (int, float)):
            lim = {"threshold": (1, 254), "factor": (1, 4), "angle": (-360, 360), "tolerance": (1, 120),
                   "feather": (0, 10)}.get(k, (-100, 100) if kind == "adjust" else (0, 10 ** 6))
            out[k] = _f(v, dv, *lim)
            if isinstance(dv, int):
                out[k] = int(round(out[k]))
        elif k == "box":
            try:
                x0, y0, x1, y1 = (min(max(float(t), 0.0), 1.0) for t in v)
            except (TypeError, ValueError):
                x0, y0, x1, y1 = dv
            out[k] = [x0, y0, x1, y1] if x1 - x0 > 0.001 and y1 - y0 > 0.001 else list(dv)
        elif k == "method":
            out[k] = v if v in METHODS else dv
        elif k == "axis":
            out[k] = v if v in ("h", "v") else dv
        else:
            out[k] = v
    sid = s.get("id") if isinstance(s.get("id"), str) and re.fullmatch(r"[A-Za-z0-9_-]{2,24}", s["id"]) else \
        "s" + uuid.uuid4().hex[:8]
    return {"id": sid, "type": kind, "on": bool(s.get("on", True)), "p": out}


def clean_steps(steps) -> list[dict]:
    out, seen = [], set()
    for s in steps or []:
        s = clean_step(s)
        if s and s["id"] not in seen:
            seen.add(s["id"])
            out.append(s)
    return out[:40]


def describe(s: dict) -> str:
    p, kind = s["p"], s["type"]
    extra = {"remove_bg": lambda: METHODS.get(p["method"], ""), "rotate": lambda: f"{coma(p['angle']):g}°",
             "flip": lambda: "izquierda-derecha" if p["axis"] == "h" else "arriba-abajo",
             "upscale": lambda: f"×{coma(p['factor']):g}" + (" con IA" if p["ai"] else ""),
             "alpha": lambda: f"umbral {p['threshold']}", "edges": lambda: f"{p['shrink_px']} px",
             "trim": lambda: f"margen {p['margin_px']} px" if p["margin_px"] else ""}.get(kind, lambda: "")()
    return STEPS[kind][0] + (f" · {extra}" if extra else "")


# ------------------------------------------------------------------ tamaño natural de un archivo
_LEN = re.compile(r"^\s*([0-9.]+)\s*(mm|cm|in|pt|pc|px)?\s*$")
_UNIT_MM = {"mm": 1.0, "cm": 10.0, "in": 25.4, "pt": 25.4 / 72, "pc": 25.4 / 6, "px": 25.4 / 96, None: 25.4 / 96}


def _svg_size_mm(path: str) -> list | None:
    try:
        with open(path, "rb") as f:
            head = f.read(4096).decode("utf-8", "replace")
    except OSError:
        return None
    m = re.search(r"<svg\b[^>]*>", head, re.S)
    if not m:
        return None
    tag = m.group(0)

    def attr(n):
        a = re.search(rf'\s{n}\s*=\s*["\']([^"\']+)["\']', tag)
        return a.group(1) if a else None
    w, h = attr("width"), attr("height")
    mw, mh = (_LEN.match(w) if w else None), (_LEN.match(h) if h else None)
    if mw and mh:
        return [round(float(mw.group(1)) * _UNIT_MM[mw.group(2)], 1), round(float(mh.group(1)) * _UNIT_MM[mh.group(2)], 1)]
    vb = attr("viewBox")
    if vb:
        nums = [float(x) for x in re.findall(r"-?[0-9.]+", vb)]
        if len(nums) == 4 and nums[2] > 0 and nums[3] > 0:
            return [round(nums[2] * _UNIT_MM["px"], 1), round(nums[3] * _UNIT_MM["px"], 1)]
    return None


MAX_PX = 400_000_000        # un film de 58 × 150 cm a 500 ppp; más no cabe con holgura en la memoria de un equipo normal
_open_lock = threading.Lock()


def open_image(path: str):
    """`Image.open` con el tope de DTF (el de Pillow, 179 millones de píxeles, se queda corto para un film) y el motivo en
    español si no se puede."""
    from PIL import Image, UnidentifiedImageError
    with _open_lock:                                            # el tope de Pillow es de todo el programa: se repone
        old, Image.MAX_IMAGE_PIXELS = Image.MAX_IMAGE_PIXELS, None
        try:
            im = Image.open(path)
        except (UnidentifiedImageError, SyntaxError):
            raise ValueError("el archivo está dañado o no es una imagen") from None
        finally:
            Image.MAX_IMAGE_PIXELS = old
    if im.size[0] * im.size[1] > MAX_PX:
        size = im.size
        im.close()
        raise ValueError(f"es demasiado grande ({size[0]} × {size[1]} px; el tope son {MAX_PX // 1_000_000} millones de "
                         "píxeles). Redúcelo o repártelo en dos")
    return im


def natural_size_mm(path: str, kind: str) -> tuple[list | None, float | None]:
    """Tamaño de impresión con el que entra un archivo y los ppp usados (None en vectores).
    Imagen: sus ppp (300 si no trae). Vector de PhootFlow: su primera mesa. SVG: width/height (o viewBox a 96 ppp).
    Diseño de Graphics: su tamaño y sus ppp."""
    if kind in RASTER_KINDS:
        try:
            with open_image(path) as im:
                w, h = im.size
                dpi = im.info.get("dpi") or (0, 0)
        except Exception:  # noqa: BLE001
            return None, None
        ppp = float(dpi[0]) if dpi and float(dpi[0] or 0) >= 30 else 300.0
        return [round(PC.mm_for_px(w, ppp), 1), round(PC.mm_for_px(h, ppp), 1)], ppp
    low = path.lower()
    try:
        if low.endswith(".svg"):
            return _svg_size_mm(path), None
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if low.endswith(".pfvector") and d.get("artboards"):
            ab = d["artboards"][0]
            return [round(PC.mm_for_px(ab["w"], 96), 1), round(PC.mm_for_px(ab["h"], 96), 1)], None
        if "elements" in d and "w" in d:
            dpi = float(d.get("dpi") or 96)
            return [round(PC.mm_for_px(d["w"], dpi), 1), round(PC.mm_for_px(d["h"], dpi), 1)], None
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None, None


# ------------------------------------------------------------------ leer el original
def _rgba_u8(a: np.ndarray) -> np.ndarray:
    a = np.asarray(a)
    if a.dtype == np.uint16:
        a = (a >> 8).astype(np.uint8)
    elif a.dtype.kind == "f":
        a = np.clip(a * 255.0 + 0.5, 0, 255).astype(np.uint8)
    elif a.dtype != np.uint8:
        a = a.astype(np.uint8)
    if a.ndim == 2:
        a = np.dstack([a, a, a])
    if a.shape[2] == 3:
        a = np.dstack([a, np.full(a.shape[:2], 255, np.uint8)])
    return np.ascontiguousarray(a[..., :4])


def _qimage_rgba(img) -> np.ndarray:
    from PySide6.QtGui import QImage
    img = img.convertToFormat(QImage.Format_RGBA8888)
    a = np.frombuffer(img.constBits(), np.uint8, count=img.sizeInBytes()).reshape(img.height(), img.bytesPerLine())
    return a[:, :img.width() * 4].reshape(img.height(), img.width(), 4).copy()


def load_source(path: str, kind: str, size_mm=None, dpi: float = 300.0, max_side: int = 0) -> tuple[np.ndarray, tuple]:
    """El original en RGBA uint8 (reducido a `max_side` si se pide) y su tamaño en px **a resolución completa**.
    Los vectores se rasterizan a `size_mm` × `dpi` (o a su tamaño natural si no hay)."""
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    if kind in RASTER_KINDS:
        from PIL import Image, ImageOps
        with open_image(path) as im:
            im = ImageOps.exif_transpose(im)
            full = im.size
            if max_side and max(full) > max_side:
                if im.mode in ("RGB", "L", "CMYK"):
                    im.draft("RGB", (max_side, max_side))
                im = im.convert("RGBA")
                im.thumbnail((max_side, max_side), Image.LANCZOS)
            else:
                im = im.convert("RGBA")
            return _rgba_u8(np.asarray(im)), full
    size = size_mm or natural_size_mm(path, kind)[0] or [100.0, 100.0]
    fw, fh = PC.px_for_mm(size[0], dpi), PC.px_for_mm(size[1], dpi)
    s = min(1.0, max_side / max(fw, fh)) if max_side else 1.0
    w, h = max(1, round(fw * s)), max(1, round(fh * s))
    img = _render_vector(path, w, h)
    if img.shape[:2] != (h, w):      # los pintores redondean a su manera: se deja justo al tamaño pedido
        img = _premul_safe_resize(img, w, h)
    return img, (fw, fh)


def _render_vector(path: str, w: int, h: int) -> np.ndarray:
    low = path.lower()
    if low.endswith(".svg"):
        from ai_core.vectorize.render import render
        from ai_core.vectorize.sanitize import sanitize
        with open(path, "rb") as f:
            res = sanitize(f.read())
        return render(getattr(res, "svg", res), w, h)
    if low.endswith(".pfvector"):
        import vector_model as VM
        import vector_render as VR
        doc = VM.load(path)
        ab = doc["artboards"][0]
        img = VR.render_image(doc, 0, w / max(ab["w"], 1e-6), transparent=True)
        return _rgba_u8(_qimage_rgba(img))
    import graphics_engine as G
    d = G.load(path)
    img = G.render_image(d, G.ImageCache(), w / max(d["w"], 1e-6), opaque=False)
    return _rgba_u8(_qimage_rgba(img))


# ------------------------------------------------------------------ aplicar los pasos
def _premul_safe_resize(a: np.ndarray, w: int, h: int) -> np.ndarray:
    import cv2
    f = a.astype(np.float32)
    al = f[..., 3:4] / 255.0
    rgb = f[..., :3] * al
    rgb = cv2.resize(rgb, (w, h), interpolation=cv2.INTER_AREA)
    al2 = cv2.resize(al[..., 0], (w, h), interpolation=cv2.INTER_AREA)[..., None]
    rgb = np.where(al2 > 1e-4, rgb / np.maximum(al2, 1e-4), 0)
    return np.clip(np.dstack([rgb, al2 * 255.0]) + 0.5, 0, 255).astype(np.uint8)


def _rotate(a: np.ndarray, angle: float) -> np.ndarray:
    import cv2
    ang = angle % 360
    k = round(ang / 90.0)
    if abs(ang - 90 * k) < 1e-6:
        return np.ascontiguousarray(np.rot90(a, -k % 4))   # positivo = sentido de las agujas
    h, w = a.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), -ang, 1.0)
    c, s = abs(m[0, 0]), abs(m[0, 1])
    nw, nh = int(np.ceil(h * s + w * c)), int(np.ceil(h * c + w * s))
    m[0, 2] += nw / 2 - w / 2
    m[1, 2] += nh / 2 - h / 2
    return cv2.warpAffine(a, m, (nw, nh), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=0)


def _adjust(a: np.ndarray, p: dict) -> np.ndarray:
    import cv2
    rgb = a[..., :3].astype(np.float32) / 255.0
    b, c, s = p["brightness"] / 100.0, p["contrast"] / 100.0, p["saturation"] / 100.0
    if c:
        rgb = (rgb - 0.5) * (1.0 + c if c > 0 else 1.0 + c * 0.9) + 0.5
    if b:
        rgb = rgb + b * 0.5
    if s:
        hls = cv2.cvtColor(np.clip(rgb, 0, 1), cv2.COLOR_RGB2HLS)
        hls[..., 2] = np.clip(hls[..., 2] * (1.0 + s), 0, 1)
        rgb = cv2.cvtColor(hls, cv2.COLOR_HLS2RGB)
    out = a.copy()
    out[..., :3] = np.clip(rgb * 255.0 + 0.5, 0, 255).astype(np.uint8)
    return out


def _despeckle(mask: np.ndarray, area: float) -> np.ndarray:
    import cv2
    n, lab, st, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), 8)
    keep = np.zeros(n, bool)
    keep[1:] = st[1:, cv2.CC_STAT_AREA] >= area
    return keep[lab]


def _alpha(a: np.ndarray, p: dict, sc: float) -> np.ndarray:
    out = a.copy()
    solid = a[..., 3] >= p["threshold"]
    if p["despeckle_px"]:
        solid = _despeckle(solid, p["despeckle_px"] * sc * sc)
    if p["fill_px"]:
        solid = ~_despeckle(~solid, p["fill_px"] * sc * sc)
    out[..., 3] = np.where(solid, 255, 0).astype(np.uint8)
    return out


def _edges(a: np.ndarray, p: dict, sc: float) -> np.ndarray:
    import cv2
    out = a.copy()
    if p["decontaminate"]:
        inner = a[..., 3] >= 250
        if inner.any() and not inner.all():
            # cada píxel del borde toma el color del píxel interior más cercano (sin el halo del fondo antiguo)
            _, lab = cv2.distanceTransformWithLabels((~inner).astype(np.uint8), cv2.DIST_L2, 5,
                                                     labelType=cv2.DIST_LABEL_PIXEL)
            ys, xs = np.nonzero(inner)
            lut = np.zeros((lab.max() + 1, 3), np.uint8)
            lut[lab[ys, xs]] = a[ys, xs, :3]
            edge = ~inner & (a[..., 3] > 0)
            out[edge, :3] = lut[lab[edge]]
    r = p["shrink_px"] * sc
    if r >= 0.5:
        k = max(1, int(round(r)))
        out[..., 3] = cv2.erode(out[..., 3], cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * k + 1, 2 * k + 1)))
    return out


def apply_step(a: np.ndarray, s: dict, sc: float = 1.0, full: bool = False, progress=None, cancel=None
               ) -> tuple[np.ndarray, float]:
    """Un paso sobre RGBA uint8. `sc` = px de esta imagen por px del original. Devuelve la imagen y el factor por el
    que se multiplica la resolución (≠ 1 solo al mejorar resolución en la vista previa)."""
    import cv2
    kind, p = s["type"], s["p"]
    if kind == "remove_bg":
        import graphics_engine as G
        out, _used = G.remove_background(a, p["method"], p["tolerance"], p["feather"])
        return out, 1.0
    if kind == "trim":
        st = PC.alpha_stats(a[..., 3])
        if st["bbox"] is None:
            return a, 1.0
        m = int(round(p["margin_px"] * sc))
        x0, y0, x1, y1 = st["bbox"]
        pad = np.zeros((a.shape[0] + 2 * m, a.shape[1] + 2 * m, 4), np.uint8)
        pad[m:m + a.shape[0], m:m + a.shape[1]] = a
        return np.ascontiguousarray(pad[y0:y1 + 2 * m, x0:x1 + 2 * m]), 1.0
    if kind == "crop":
        h, w = a.shape[:2]
        x0, y0, x1, y1 = p["box"]
        X0, Y0 = int(round(x0 * w)), int(round(y0 * h))
        X1, Y1 = max(X0 + 1, int(round(x1 * w))), max(Y0 + 1, int(round(y1 * h)))
        return np.ascontiguousarray(a[Y0:Y1, X0:X1]), 1.0
    if kind == "rotate":
        return _rotate(a, p["angle"]), 1.0
    if kind == "flip":
        return np.ascontiguousarray(a[:, ::-1] if p["axis"] == "h" else a[::-1]), 1.0
    if kind == "adjust":
        return _adjust(a, p), 1.0
    if kind == "denoise":
        h = max(1.0, p["strength"] / 4.0)
        rgb = cv2.fastNlMeansDenoisingColored(np.ascontiguousarray(a[..., :3]), None, h, h, 7, 21)
        return np.dstack([rgb, a[..., 3]]), 1.0
    if kind == "upscale":
        if not full:
            return a, float(p["factor"])
        import fx_engine as FX
        big = FX.upscale(a.astype(np.float32) / 255.0, p["factor"], ai=p["ai"], progress=progress, cancel=cancel)
        return np.clip(big * 255.0 + 0.5, 0, 255).astype(np.uint8), 1.0
    if kind == "alpha":
        return _alpha(a, p, sc), 1.0
    if kind == "edges":
        return _edges(a, p, sc), 1.0
    raise ValueError(kind)


class Result:
    """La imagen preparada (quizá reducida) y su tamaño en px a resolución completa."""

    def __init__(self, img: np.ndarray, full_px: tuple, source_px: tuple, errors: list):
        self.img = img
        self.full_px = (max(1, int(round(full_px[0]))), max(1, int(round(full_px[1]))))
        self.source_px = source_px
        self.errors = errors          # [(id del paso, mensaje)]: un paso que falla se salta y se dice

    @property
    def stats(self) -> dict:
        return self.alpha_stats()

    def alpha_stats(self, semi: tuple[int, int] = (8, 247)) -> dict:
        return PC.alpha_stats(self.img[..., 3], *semi)


def run(src: np.ndarray, source_px: tuple, steps: list[dict], full: bool = False, progress=None, cancel=None,
        cache: "PrepCache | None" = None, key: str = "") -> Result:
    """Aplica los pasos activos. `src` puede estar reducida: `source_px` es el tamaño del original."""
    sc = src.shape[1] / max(1, source_px[0])
    factor = 1.0
    a = src
    errors = []
    live = [s for s in steps if s.get("on", True)]
    start = 0
    if cache is not None and key:
        for i in range(len(live), 0, -1):
            hit = cache.get(key, live[:i], full)
            if hit is not None:
                a, factor, errors = hit[0], hit[1], list(hit[2])
                start = i
                break
    for i, s in enumerate(live[start:], start):
        if cancel is not None and cancel():
            raise InterruptedError
        try:
            a, f = apply_step(a, s, sc / factor, full, progress, cancel)   # px de esta imagen por px final
            factor *= f
        except InterruptedError:
            raise
        except Exception as e:  # noqa: BLE001 — un paso roto no tumba la preparación
            errors.append((s["id"], f"{STEPS[s['type']][0]}: {claro(e)}"))
        if cache is not None and key and s["type"] in ("remove_bg", "denoise", "upscale"):
            cache.put(key, live[:i + 1], full, (a, factor, tuple(errors)))
    if full:
        size = (a.shape[1], a.shape[0])
    elif a.shape[:2] == src.shape[:2]:     # sin cambios de geometría: el tamaño exacto del original
        size = (source_px[0] * factor, source_px[1] * factor)
    else:   # tamaño que tendría a resolución completa: la escala de la vista previa por el factor de ampliar
        size = (a.shape[1] / sc * factor, a.shape[0] / sc * factor)
    return Result(a, size, source_px, errors)


class PrepCache:
    """Resultados intermedios de los pasos lentos (quitar fondo, ruido, ampliar) por prefijo de la pila."""

    def __init__(self, limit: int = 12):
        self.d: OrderedDict = OrderedDict()
        self.limit = limit
        self.lock = threading.Lock()

    @staticmethod
    def _k(key: str, steps: list, full: bool) -> str:
        return hashlib.sha1((key + json.dumps(steps, sort_keys=True) + str(full)).encode()).hexdigest()

    def get(self, key, steps, full):
        with self.lock:
            k = self._k(key, steps, full)
            if k in self.d:
                self.d.move_to_end(k)
                return self.d[k]
            return None

    def put(self, key, steps, full, val):
        with self.lock:
            self.d[self._k(key, steps, full)] = val
            while len(self.d) > self.limit:
                self.d.popitem(last=False)


def source_key(rec: dict, size_mm, dpi: float, max_side: int) -> str:
    """Identifica una lectura del original (cambia si el archivo cambia o, en vectores, si cambia el tamaño)."""
    try:
        st = os.stat(rec["path"])
        sig = f"{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        sig = "missing"
    size = size_mm if rec.get("kind") in VECTOR_KINDS else None
    return f"{rec['path']}|{sig}|{size}|{dpi}|{max_side}"


def prepare(rec: dict, design: dict, dpi: float = 300.0, max_side: int = MAX_PREVIEW, full: bool = False,
            cache: PrepCache | None = None, progress=None, cancel=None) -> Result:
    """Lee el original del diseño y le aplica sus pasos. Vista previa (≤ max_side) o final (`full`)."""
    side = 0 if full else max_side
    src, px = load_source(rec["path"], rec.get("kind", "image"), design.get("size_mm"), dpi, side)
    key = source_key(rec, design.get("size_mm"), dpi, side)
    return run(src, px, design.get("steps") or [], full, progress, cancel, cache, key)


# ------------------------------------------------------------------ revisión técnica del diseño
def issues(design: dict, rec: dict, res: Result | None, link: str = "ok", profile: dict | None = None) -> list[dict]:
    """Incidencias del diseño preparado (no cambia nada). `res` None = no se pudo preparar."""
    prof = profile or {}
    min_dpi, rec_dpi = float(prof.get("min_dpi", 150)), float(prof.get("rec_dpi", 300))
    name, did = design.get("name", ""), design.get("id")
    out = []

    def add(level, code, msg, why, fix, **kw):
        out.append(PC.issue(level, code, msg, where=name, why=why, fix=fix, design=did, **kw))
    if link == "missing":
        add(PC.ERROR, "missing", "No se encuentra el archivo original.", "Sin el original no se puede preparar ni "
            "imprimir.", "Usa «Buscar el archivo…» en Diseños.")
        return out
    if link == "modified":
        add(PC.WARNING, "modified", "El archivo original ha cambiado desde que se añadió.",
            "Lo que se imprima puede no ser lo que se aprobó.", "Revisa la vista previa y pulsa «Aceptar el cambio».")
    for sid, msg in (res.errors if res else []):
        add(PC.ERROR, "step_failed", f"Un paso no se pudo aplicar: {msg}", "El resultado no lleva ese paso.",
            "Cambia sus ajustes o quítalo.", step=sid)
    size = design.get("size_mm")
    if not size:
        add(PC.ERROR, "no_size", "Sin tamaño de impresión.", "Sin medidas no se sabe la resolución ni cuánto film "
            "ocupa.", "Escribe el ancho y el alto en mm.")
    if res is None:
        return out
    w, h = res.full_px
    if size:
        dpi = PC.effective_dpi(w, h, size[0], size[1])
        if rec.get("kind") in RASTER_KINDS and dpi is not None:
            if dpi < min_dpi:
                add(PC.ERROR, "low_dpi", f"Resolución insuficiente: {dpi:.0f} ppp a {coma(size[0]):g} × {coma(size[1]):g} mm "
                    f"(mínimo del perfil: {min_dpi:.0f}).", "Se verán los píxeles y los bordes dentados.",
                    "Imprímelo más pequeño, consigue un original mayor o añade «Mejorar resolución».", value=dpi)
            elif dpi < rec_dpi * 0.98:
                add(PC.WARNING, "dpi", f"Resolución justa: {dpi:.0f} ppp (recomendado {rec_dpi:.0f}).",
                    "De cerca puede verse blando.", "Reduce un poco el tamaño o añade «Mejorar resolución».", value=dpi)
        ar_img, ar_size = w / max(h, 1), size[0] / max(size[1], 1e-6)
        if abs(ar_img / ar_size - 1) > 0.01:
            add(PC.WARNING, "aspect", "La proporción del tamaño no es la de la imagen preparada: se deformará.",
                "El dibujo saldría estirado.", "Pulsa «Ajustar el alto a la imagen».")
    if any(s["type"] == "upscale" and s.get("on", True) for s in design.get("steps") or []):
        add(PC.INFO, "upscaled", "Resolución mejorada: el detalle añadido es inventado.", "La IA dibuja lo que cree "
            "que había; texto y logotipos pueden cambiar.", "Revisa la vista previa con zoom antes de aprobar.")
    st = res.alpha_stats(tuple(prof.get("semi") or (8, 247)))
    if st["bbox"] is None:
        add(PC.ERROR, "empty", "La imagen preparada está vacía (todo transparente).", "No se imprimiría nada.",
            "Revisa «Quitar fondo» y «Transparencias».")
        return out
    cleared = any(s.get("type") == "remove_bg" and s.get("on", True) for s in design.get("steps") or [])
    if not st["has_alpha"] and not cleared:          # un rectángulo sin fondo y recortado también es opaco
        add(PC.WARNING, "opaque", "Sin transparencia: se imprimirá el rectángulo entero, con su fondo.",
            "En DTF el fondo también lleva tinta y blanco.", "Añade «Quitar fondo» si el fondo no es parte del diseño.")
    elif st["semi_of_visible"] > 0.005:
        add(PC.WARNING, "semi", f"Semitransparencias en el {coma(st['semi_of_visible'] * 100):.1f} % de lo visible.",
            "DTF no imprime transparencias: bajo un píxel a medias el RIP pone blanco o nada y sale un halo o un "
            "borde blanco.", "Añade «Transparencias» (o semitono, en la fase de tinta blanca).", value=st["semi_of_visible"])
    x0, y0, x1, y1 = st["bbox"]
    ih, iw = res.img.shape[:2]
    if (x1 - x0) * (y1 - y0) < 0.85 * iw * ih and (x0 > 1 or y0 > 1 or x1 < iw - 1 or y1 < ih - 1):
        add(PC.INFO, "margin", "Hay margen transparente alrededor del dibujo.", "El tamaño en mm incluye ese margen "
            "y ocupa film.", "Añade «Recortar lo transparente».")
    if rec.get("kind") in VECTOR_KINDS:
        add(PC.INFO, "rasterized", f"Vector rasterizado a {float(prof.get('rec_dpi', 300)):.0f} ppp al tamaño de "
            "impresión.", "DTF imprime píxeles: el vector se convierte al exportar.", "Nada que hacer.")
    return PC.sort_issues(out)


# ------------------------------------------------------------------ recetas
def recipes_dir(cfg_dir: str) -> str:
    d = os.path.join(cfg_dir, "dtf", "recetas")
    os.makedirs(d, exist_ok=True)
    return d


def save_recipe(cfg_dir: str, name: str, steps: list[dict]) -> str:
    name = (name or "").strip()[:80]
    if not name:
        raise ValueError("La receta necesita un nombre.")
    steps = [dict(s, id="s" + uuid.uuid4().hex[:8]) for s in clean_steps(steps)]
    base = re.sub(r"[^\w\- ]+", "", name, flags=re.UNICODE).strip() or "receta"
    path = os.path.join(recipes_dir(cfg_dir), base + ".json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"name": name, "steps": steps}, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return path


def recipes(cfg_dir: str) -> list[dict]:
    out = []
    for n in sorted(os.listdir(recipes_dir(cfg_dir))):
        if not n.endswith(".json"):
            continue
        try:
            with open(os.path.join(recipes_dir(cfg_dir), n), encoding="utf-8") as f:
                r = json.load(f)
            out.append({"name": str(r.get("name") or n[:-5]), "steps": clean_steps(r.get("steps")),
                        "path": os.path.join(recipes_dir(cfg_dir), n)})
        except (OSError, ValueError):
            continue
    return out


def recipe_steps(recipe: dict) -> list[dict]:
    """Copia de los pasos con ids nuevos (para añadirlos a un diseño)."""
    return [dict(copy.deepcopy(s), id="s" + uuid.uuid4().hex[:8]) for s in clean_steps(recipe.get("steps"))]

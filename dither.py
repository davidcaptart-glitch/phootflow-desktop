"""Tramado de imágenes para producción (sin Qt): de una foto a lo que puede hacer una máquina que solo pone o no
pone (láser, serigrafía, semitono de blanco en DTF).

Una sola entrada, `process(imagen, ajustes, tamaño_mm)`, y una sola convención: el resultado es una imagen en gris
de 8 bits a la **resolución de salida** (ppp = líneas por pulgada de la máquina) donde **0 = grabar / tinta** y
255 = nada. Con los métodos binarios solo hay 0 y 255; con «Escala de grises» (potencia variable) hay toda la gama.

Orden fijo y no destructivo (el original nunca se toca): gris (lo transparente es «nada») → remuestreo al tamaño
real × ppp → niveles, brillo, contraste y gamma → contraste local (CLAHE) → enfoque → invertir → reflejar → tramar.
Todo pasa a la resolución de salida: un tramado hecho a otra resolución y escalado después ya no es el mismo.

La difusión de error (Floyd–Steinberg, Jarvis, Stucki, Atkinson, Sierra) va en numpy por **frentes diagonales**:
el píxel (y, x) solo depende de los de su izquierda en su fila y de las filas de arriba hasta `r` columnas a su
derecha, así que todos los píxeles con x + (r + 1)·y = t se calculan a la vez (≈0,3 s por megapíxel). Sin
recorrido en serpentina (no cabe en los frentes).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

# id: (nombre, explicación). El orden es el del menú.
METHODS = {
    "jarvis": ("Jarvis-Judice-Ninke", "Difusión de error amplia: tonos suaves y poco patrón. Buena para fotos en "
                                      "madera, cuero y cartón."),
    "stucki": ("Stucki", "Como Jarvis, algo más nítida. Buena para retratos con detalle."),
    "floyd": ("Floyd–Steinberg", "La clásica: mucho detalle, algo de «gusanos» en los tonos lisos."),
    "atkinson": ("Atkinson", "Pierde parte del error a propósito: más contraste, luces y sombras limpias. Buena "
                             "para pizarra, vidrio y anodizado."),
    "sierra": ("Sierra", "Entre Floyd–Steinberg y Jarvis."),
    "bayer": ("Ordenado (Bayer)", "Rejilla fija 8 × 8: aspecto técnico y repetible; bien en materiales que "
                                  "queman de forma irregular."),
    "halftone": ("Semitono (puntos)", "Puntos que crecen en las sombras, como en una imprenta. Elige líneas por "
                                      "pulgada y ángulo."),
    "threshold": ("Umbral (blanco y negro)", "Sin tramado: graba lo que es más oscuro que el umbral. Para "
                                             "logotipos, texto y dibujos de línea."),
    "grayscale": ("Escala de grises", "Sin tramar: la máquina varía la potencia según el gris. Solo en láseres "
                                      "y materiales que lo admiten (prueba antes)."),
}
BINARY = tuple(k for k in METHODS if k != "grayscale")

# Kernels de difusión: (dy, dx, peso) y divisor. Atkinson reparte 6/8 a propósito.
KERNELS = {
    "floyd": ([(0, 1, 7), (1, -1, 3), (1, 0, 5), (1, 1, 1)], 16),
    "jarvis": ([(0, 1, 7), (0, 2, 5), (1, -2, 3), (1, -1, 5), (1, 0, 7), (1, 1, 5), (1, 2, 3),
                (2, -2, 1), (2, -1, 3), (2, 0, 5), (2, 1, 3), (2, 2, 1)], 48),
    "stucki": ([(0, 1, 8), (0, 2, 4), (1, -2, 2), (1, -1, 4), (1, 0, 8), (1, 1, 4), (1, 2, 2),
                (2, -2, 1), (2, -1, 2), (2, 0, 4), (2, 1, 2), (2, 2, 1)], 42),
    "atkinson": ([(0, 1, 1), (0, 2, 1), (1, -1, 1), (1, 0, 1), (1, 1, 1), (2, 0, 1)], 8),
    "sierra": ([(0, 1, 5), (0, 2, 3), (1, -2, 2), (1, -1, 4), (1, 0, 5), (1, 1, 4), (1, 2, 2),
                (2, -1, 2), (2, 0, 3), (2, 1, 2)], 32),
}

DEFAULTS = {"method": "jarvis", "dpi": 254.0, "brightness": 0.0, "contrast": 0.0, "gamma": 1.0, "black": 0,
            "white": 255, "local": 0.0, "sharpen": 0.0, "invert": False, "mirror": False, "threshold": 128,
            "lpi": 40.0, "angle": 45.0}
DPI_RANGE = (50.0, 1270.0)      # 0,5 mm … 0,02 mm entre líneas
MAX_PX = 80_000_000             # más es un error de unidades, no un trabajo

# Puntos de partida de **imagen** (no de máquina: potencia y velocidad las pone el usuario tras su prueba).
PRESETS = {
    "wood": ("Foto en madera, cuero o cartón", {"method": "jarvis", "contrast": 15.0, "local": 25.0,
                                                 "sharpen": 30.0, "gamma": 1.1}),
    "inverted": ("Foto en pizarra, vidrio o anodizado (invertida)", {"method": "atkinson", "invert": True,
                                                                     "contrast": 20.0, "local": 20.0,
                                                                     "sharpen": 25.0}),
    "portrait": ("Retrato con detalle", {"method": "stucki", "contrast": 10.0, "local": 35.0, "sharpen": 40.0}),
    "logo": ("Logotipo o texto (umbral)", {"method": "threshold", "threshold": 128, "contrast": 0.0}),
    "halftone": ("Semitono de imprenta", {"method": "halftone", "lpi": 40.0, "angle": 45.0, "contrast": 10.0}),
    "gray": ("Escala de grises (potencia variable)", {"method": "grayscale", "contrast": 10.0, "gamma": 1.0}),
}


def _f(v, d, lo, hi) -> float:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return float(d)
    return float(d) if v != v else float(min(max(v, lo), hi))


def clean(s: dict | None) -> dict:
    """Ajustes completos y dentro de rango (conserva claves que no conoce)."""
    s = dict(s or {})
    out = dict(s)
    out["method"] = s.get("method") if s.get("method") in METHODS else DEFAULTS["method"]
    out["dpi"] = _f(s.get("dpi"), DEFAULTS["dpi"], *DPI_RANGE)
    for k in ("brightness", "contrast"):
        out[k] = _f(s.get(k), 0.0, -100.0, 100.0)
    out["gamma"] = _f(s.get("gamma"), 1.0, 0.2, 5.0)
    out["black"] = int(_f(s.get("black"), 0, 0, 254))
    out["white"] = int(_f(s.get("white"), 255, out["black"] + 1, 255))
    for k in ("local", "sharpen"):
        out[k] = _f(s.get(k), 0.0, 0.0, 100.0)
    out["invert"] = bool(s.get("invert", False))
    out["mirror"] = bool(s.get("mirror", False))
    out["threshold"] = int(_f(s.get("threshold"), 128, 1, 254))
    out["lpi"] = _f(s.get("lpi"), DEFAULTS["lpi"], 5.0, 200.0)
    out["angle"] = _f(s.get("angle"), 45.0, -90.0, 90.0)
    return out


def preset(key: str, base: dict | None = None) -> dict:
    """Los ajustes de `base` (p. ej. los ppp de la máquina) con un punto de partida encima."""
    s = clean(base)
    keep = {"dpi": s["dpi"], "mirror": s["mirror"]}
    out = clean(dict(DEFAULTS))
    out.update(PRESETS[key][1])
    out.update(keep)
    return clean(out)


def line_interval_mm(dpi: float) -> float:
    return 25.4 / float(dpi)


def output_px(size_mm, dpi: float) -> tuple[int, int]:
    """Píxeles de salida de una imagen de `size_mm` a `dpi` líneas por pulgada."""
    w, h = (max(1, int(round(float(v) / 25.4 * float(dpi)))) for v in size_mm)
    return w, h


# ------------------------------------------------------------------ entrada
def load(path: str) -> np.ndarray:
    """Lee una imagen del disco (con su orientación EXIF) en RGBA uint8."""
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode in ("I;16", "I;16B", "I;16L", "I"):
            im = im.point(lambda v: v / 256).convert("L")
        return np.asarray(im.convert("RGBA")).copy()


def to_gray(a: np.ndarray) -> np.ndarray:
    """Gris 0..1 (float32) con la luminancia Rec. 709; lo transparente cuenta como blanco (no se graba)."""
    a = np.asarray(a)
    if a.ndim == 2:
        g = a.astype(np.float32)
        return g / 255.0 if a.dtype == np.uint8 else np.clip(g, 0, 1)
    f = a.astype(np.float32) / (255.0 if a.dtype == np.uint8 else 1.0)
    g = f[..., 0] * 0.2126 + f[..., 1] * 0.7152 + f[..., 2] * 0.0722
    if f.shape[2] == 4:
        al = f[..., 3]
        g = g * al + (1.0 - al)
    return np.clip(g, 0, 1).astype(np.float32)


# ------------------------------------------------------------------ ajustes
def resample(g: np.ndarray, w: int, h: int) -> np.ndarray:
    import cv2
    if (g.shape[1], g.shape[0]) == (w, h):
        return g
    inter = cv2.INTER_AREA if w < g.shape[1] else cv2.INTER_CUBIC
    return np.clip(cv2.resize(g, (w, h), interpolation=inter), 0, 1)


def adjust(g: np.ndarray, s: dict) -> np.ndarray:
    """Niveles, brillo, contraste, gamma, contraste local y enfoque (en la resolución de salida)."""
    import cv2
    s = clean(s)
    lo, hi = s["black"] / 255.0, s["white"] / 255.0
    g = np.clip((g - lo) / max(hi - lo, 1e-3), 0, 1)
    c = s["contrast"] / 100.0
    k = math.tan((c + 1) * math.pi / 4) if c < 1 else 50.0     # -100 → plano, 0 → igual, 100 → casi umbral
    g = np.clip((g - 0.5) * k + 0.5 + s["brightness"] / 200.0, 0, 1)
    if abs(s["gamma"] - 1.0) > 1e-3:
        g = np.power(g, 1.0 / s["gamma"])
    if s["local"] > 0:
        u8 = np.round(g * 255).astype(np.uint8)
        tiles = max(2, min(16, int(round(max(g.shape) / 128))))
        cl = cv2.createCLAHE(clipLimit=1.0 + s["local"] / 100.0 * 3.0, tileGridSize=(tiles, tiles))
        g = cl.apply(u8).astype(np.float32) / 255.0
    if s["sharpen"] > 0:
        blur = cv2.GaussianBlur(g, (0, 0), 1.2)
        g = np.clip(g + (g - blur) * (s["sharpen"] / 100.0 * 1.6), 0, 1)
    return g.astype(np.float32)


# ------------------------------------------------------------------ tramados (0..1 → bool «grabar»)
def _diffuse(g: np.ndarray, kernel, div: float, threshold: float = 0.5) -> np.ndarray:
    h, w = g.shape
    r = max(max(abs(dx) for dy, dx, _ in kernel if dy > 0), max(dx for dy, dx, _ in kernel if dy == 0))
    down = max(dy for dy, _, _ in kernel)
    s = r + 1
    W = w + 2 * r
    buf = np.zeros((h + down) * W, np.float32)
    buf.reshape(h + down, W)[:h, r:r + w] = g
    out = np.zeros(h * w, bool)
    wts = [(dy * W + dx, wt / div) for dy, dx, wt in kernel]
    ys_all = np.arange(h)
    for t in range(w + s * (h - 1)):
        y0 = max(0, -((w - 1 - t) // s))           # x = t - s*y < w
        y1 = min(h - 1, t // s)                     # x >= 0
        if y0 > y1:
            continue
        ys = ys_all[y0:y1 + 1]
        xs = t - s * ys
        idx = ys * W + xs + r
        old = buf[idx]
        on = old < threshold                       # oscuro = grabar
        out[ys * w + xs] = on
        err = old - np.where(on, np.float32(0), np.float32(1))
        for off, wt in wts:
            buf[idx + off] += err * wt
    return out.reshape(h, w)
    return out


def _bayer(n: int = 8) -> np.ndarray:
    m = np.array([[0]])
    while m.shape[0] < n:
        m = np.block([[4 * m, 4 * m + 2], [4 * m + 3, 4 * m + 1]])
    return (m + 0.5) / m.size


def _halftone(g: np.ndarray, cell_px: float, angle_deg: float) -> np.ndarray:
    """Puntos redondos en una retícula girada: el área de cada punto = lo oscuro de su celda."""
    h, w = g.shape
    cell = max(2.0, float(cell_px))
    a = math.radians(angle_deg)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    u = (xx * math.cos(a) + yy * math.sin(a)) / cell
    v = (-xx * math.sin(a) + yy * math.cos(a)) / cell
    du, dv = u - np.round(u), v - np.round(v)
    d = np.hypot(du, dv)
    dark = 1.0 - g
    r = np.sqrt(np.clip(dark, 0, 1) / math.pi)
    on = d < r
    # pasado el 78 % los círculos se tocan: el hueco que queda (en las esquinas) se cierra desde fuera
    corner = np.hypot(0.5 - np.abs(du), 0.5 - np.abs(dv))
    rc = np.sqrt(np.clip(g, 0, 1) / math.pi)
    return np.where(dark > 0.785, corner >= rc, on)


def dither(g: np.ndarray, s: dict) -> np.ndarray:
    """Imagen final uint8 (0 = grabar, 255 = nada) desde el gris ajustado."""
    s = clean(s)
    m = s["method"]
    if m == "grayscale":
        return np.round(np.clip(g, 0, 1) * 255).astype(np.uint8)
    if m == "threshold":
        on = g < s["threshold"] / 255.0
    elif m == "bayer":
        t = _bayer(8)
        h, w = g.shape
        on = g < np.tile(t, (h // 8 + 1, w // 8 + 1))[:h, :w]
    elif m == "halftone":
        on = _halftone(g, s["dpi"] / s["lpi"], s["angle"])
    else:
        k, div = KERNELS[m]
        on = _diffuse(g, k, div)
    return np.where(on, 0, 255).astype(np.uint8)


# ------------------------------------------------------------------ todo junto
@dataclass
class Result:
    image: np.ndarray        # uint8, 0 = grabar
    dpi: float               # resolución a la que se calculó (menor que la pedida si `scaled`)
    size_mm: tuple
    binary: bool
    coverage: float          # fracción grabada (con grises: media de la potencia)
    scaled: bool = False     # vista previa a menos resolución que la de salida

    @property
    def px(self) -> tuple[int, int]:
        return self.image.shape[1], self.image.shape[0]


def process(src, s: dict, size_mm, max_px: int | None = None) -> Result:
    """`src` = RGBA/RGB/gris (array) o ruta. `size_mm` = tamaño real de la imagen en la pieza.
    Con `max_px` (vista previa) se baja la resolución si hace falta, y `scaled` lo dice."""
    s = clean(s)
    if isinstance(src, str):
        src = load(src)
    if not (size_mm and size_mm[0] > 0 and size_mm[1] > 0):
        raise ValueError("La imagen no tiene tamaño en la pieza.")
    dpi = s["dpi"]
    w, h = output_px(size_mm, dpi)
    if w * h > MAX_PX:
        raise ValueError(f"Saldrían {w} × {h} píxeles: revisa el tamaño en mm y los ppp.")
    scaled = False
    if max_px and w * h > max_px:
        f = math.sqrt(max_px / (w * h))
        dpi *= f
        w, h = output_px(size_mm, dpi)
        scaled = True
    g = resample(to_gray(src), w, h)
    s2 = dict(s, dpi=dpi)
    g = adjust(g, s2)
    if s["invert"]:
        g = 1.0 - g
    if s["mirror"]:
        g = g[:, ::-1].copy()
    out = dither(g, s2)
    cov = float(1.0 - out.mean() / 255.0)
    return Result(out, dpi, (float(size_mm[0]), float(size_mm[1])), s["method"] != "grayscale", cov, scaled)


def save_png(res: Result, path: str) -> str:
    """PNG con los ppp dentro (LightBurn y compañía lo colocan a su tamaño): 1 bit si es binario."""
    from PIL import Image
    im = Image.fromarray(res.image, "L")
    if res.binary:
        im = im.convert("1", dither=Image.Dither.NONE)
    im.save(path, dpi=(res.dpi, res.dpi), optimize=True)
    return path

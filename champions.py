"""Plantilla «Campeones» de GRAPHICS (sin Qt): el fondo pintado por nosotros, en capas que se editan.

- `paint(w, h, kind, colors)`: el fondo, dibujado aquí sin fotos ni diseños de nadie. `basket` (primero, el de
  David): pabellón de noche con parqué brillante en perspectiva y sus líneas, la zona pintada del color del club,
  grada oscura desenfocada, focos arriba con bruma y una canasta desenfocada a un lado, por debajo de la palabra.
  `football`: estadio de noche con dos focos fuertes a los lados y césped a franjas. La perspectiva del suelo es la
  de una cámara a la altura del pecho de un equipo de pie visto de frente (`HORIZON`, `FLOOR`).
- `background_png`: el fondo guardado (en caché por tamaño, tipo y colores) para la capa de fondo, que se puede
  cambiar por una foto como cualquier foto de GRAPHICS.
- `place_team(d, el, rgba)`: el equipo recortado (`group_cutout`) en su hueco: los pies sobre el suelo, sombra de
  contacto y, en el parqué, un reflejo tenue; la luz del equipo se acerca un poco a la del fondo (`match_light`).
- `recolor(d, colors)`: los colores del club en el fondo, la etiqueta del año y el resplandor de la palabra.
"""
from __future__ import annotations

import contextlib
import hashlib
import os

import cv2
import numpy as np

HORIZON = 0.585         # el horizonte (altura de los ojos de la cámara), en fracción del alto
FLOOR = 0.905           # donde apoyan los pies del equipo
KINDS = {"basket": "Pabellón de baloncesto", "football": "Estadio de fútbol"}
DEFAULT_COLORS = ["#F2A900", "#1E5BD8"]      # zona pintada / luz, y el segundo color del club
SIDE = 2000             # lado largo con el que se pinta (es fondo: lo que más se ve va desenfocado)
_LONG = [SIDE]          # el tope de ahora mismo (`small`)


def _rgb(hexc: str) -> np.ndarray:
    h = hexc.lstrip("#")[:6]
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], np.float32) / 255.0


def layout(w: float, h: float) -> tuple[float, float]:
    """(horizonte, suelo de los pies) en fracción del alto. En historia, más arriba: abajo va la caja de responder
    de Instagram."""
    if w / max(h, 1) >= 1.2:                               # cartel apaisado (4:3): el equipo grande y cerca
        return (0.573, 0.98)
    return (0.53, 0.80) if h / max(w, 1) > 1.6 else (HORIZON, FLOOR)


def wide(w: float, h: float) -> bool:
    return w / max(h, 1) >= 1.2


_L = {"hz": HORIZON, "fl": FLOOR}


def _cam(w: int, h: int):
    """Cámara del suelo: horizonte, focal y altura. Los pies del equipo (a 8 m) caen en el suelo de `layout`."""
    hy = _L["hz"] * h
    cam_h = 1.5
    z0 = 8.0
    f = (_L["fl"] * h - hy) * z0 / cam_h
    return hy, f, cam_h


def _project(X, Z, Y, w, h):
    hy, f, ch = _cam(w, h)
    Z = np.maximum(Z, 0.3)
    return w / 2 + f * X / Z, hy + f * (ch - Y) / Z


def _floor_coords(w, h):
    """(X, Z) del suelo en cada píxel por debajo del horizonte (NaN arriba)."""
    hy, f, ch = _cam(w, h)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dy = yy - hy
    with np.errstate(divide="ignore", invalid="ignore"):
        Z = np.where(dy > 0.5, f * ch / dy, np.nan)
    X = (xx - w / 2) * Z / f
    return X, Z


def _glow(img, x, y, r, color, amount):
    h, w = img.shape[:2]
    yy, xx = np.ogrid[0:h, 0:w]
    d2 = ((xx - x) ** 2 + (yy - y) ** 2) / max(r * r, 1)
    img += amount * np.exp(-d2)[..., None] * color


def _poly(mask, pts, val=1.0):
    cv2.fillPoly(mask, [np.round(np.array(pts)).astype(np.int32)], val, cv2.LINE_AA)


def _line_floor(img, pts_m, w, h, width_m, color, alpha=0.9):
    """Una línea pintada en el suelo (lista de (X, Z) en metros), con su grosor en perspectiva."""
    m = np.zeros(img.shape[:2], np.float32)
    for (x0, z0), (x1, z1) in zip(pts_m, pts_m[1:]):
        nx, nz = z1 - z0, -(x1 - x0)
        n = max(1e-6, (nx * nx + nz * nz) ** 0.5)
        nx, nz = nx / n * width_m / 2, nz / n * width_m / 2
        quad = [(x0 + nx, z0 + nz), (x1 + nx, z1 + nz), (x1 - nx, z1 - nz), (x0 - nx, z0 - nz)]
        px = [_project(a, b, 0.0, w, h) for a, b in quad]
        _poly(m, px)
    img[:] = img * (1 - alpha * m[..., None]) + color * alpha * m[..., None]


def _arc(cx, cz, r, a0, a1, n=48):
    t = np.linspace(a0, a1, n)
    return list(zip(cx + r * np.cos(t), cz + r * np.sin(t)))


def _paint_basket(w, h, colors, rnd):
    paint, light = _rgb(colors[0]), _rgb(colors[1] if len(colors) > 1 else colors[0])
    hy = _L["hz"] * h
    img = np.zeros((h, w, 3), np.float32)
    # techo y grada: muy oscuro, algo del color de la luz
    yy = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    img += (0.02 + 0.05 * yy) * (0.6 + 0.4 * light)
    stands_top = 0.22 * h
    band = np.zeros((h, w), np.float32)
    band[int(stands_top):int(hy)] = 1
    crowd = np.zeros((h, w, 3), np.float32)
    n = int(w * h / 900)
    for _ in range(n):                                     # gente de la grada: manchas que el desenfoque funde
        x, y = rnd.uniform(0, w), rnd.uniform(stands_top, hy)
        c = np.array([rnd.uniform(.1, .5), rnd.uniform(.1, .4), rnd.uniform(.1, .45)], np.float32)
        cv2.circle(crowd, (int(x), int(y)), max(1, int(h / 260)), c.tolist(), -1)
    for k in range(9):                                     # gradas escalonadas
        y = int(stands_top + (hy - stands_top) * k / 9)
        crowd[y:y + max(1, h // 400)] += 0.04
    crowd = cv2.GaussianBlur(crowd, (0, 0), h / 90) * 0.8
    img = img * (1 - band[..., None] * 0.5) + crowd * band[..., None]
    # focos arriba con bruma
    lights = [(0.1, 0.07), (0.3, 0.045), (0.7, 0.045), (0.9, 0.07)]   # ninguno en el centro: ahí va el escudo
    for lx, ly in lights:
        _glow(img, lx * w, ly * h, h * 0.06, 0.65 + 0.35 * light, 0.9)
        _glow(img, lx * w, ly * h, h * 0.012, np.ones(3, np.float32), 2.0)
    haze = np.zeros((h, w, 3), np.float32)
    for lx, ly in lights:                                   # conos de luz hacia abajo
        cone = np.zeros((h, w), np.float32)
        _poly(cone, [(lx * w - w * .01, ly * h), (lx * w + w * .01, ly * h), (lx * w + w * .09, hy),
                     (lx * w - w * .09, hy)])
        haze += cone[..., None] * (0.55 + 0.45 * light)
    img += cv2.GaussianBlur(haze, (0, 0), h / 40) * 0.16
    # parqué en perspectiva
    X, Z = _floor_coords(w, h)
    floor = np.isfinite(Z)
    Zf = np.nan_to_num(Z, nan=1.0)
    Xf = np.nan_to_num(X, nan=0.0)
    plank = np.floor(Xf / 0.09)
    row = np.floor((Zf + (plank % 7) * 0.37) / 1.3)
    tone = ((np.sin(plank * 12.9898 + row * 78.233) * 43758.5453) % 1.0).astype(np.float32)
    wood = np.array([0.64, 0.40, 0.20], np.float32)
    base = wood * (0.88 + 0.18 * tone[..., None])
    grain = cv2.GaussianBlur(np.random.default_rng(rnd.randint(0, 9999)).random((h, w)).astype(np.float32),
                             (0, 0), 1.2)
    base = base * (0.94 + 0.12 * grain[..., None])
    seam = (np.abs((Xf / 0.09) - np.round(Xf / 0.09)) < 0.04 * np.clip(Zf / 6, 1, 4)).astype(np.float32)
    base *= (1 - 0.18 * seam[..., None])
    depth = np.clip((Zf - 4) / 40, 0, 1)[..., None]
    base = base * (1 - 0.55 * depth) + 0.05 * depth                     # al fondo, más oscuro
    # líneas de la cancha y zona pintada (canasta a un lado, por debajo de la palabra)
    court = base.copy()
    bz = 42.0                                              # la canasta lejos y a un lado: por debajo de la palabra
    bx = (0.9 * w - w / 2) * bz / _cam(w, h)[1]
    key = np.zeros((h, w), np.float32)
    _poly(key, [_project(bx - 2.45, bz - 5.8, 0, w, h), _project(bx + 2.45, bz - 5.8, 0, w, h),
                _project(bx + 2.45, bz + 0.5, 0, w, h), _project(bx - 2.45, bz + 0.5, 0, w, h)])
    court = court * (1 - 0.75 * key[..., None]) + paint * 0.75 * key[..., None] * 0.85
    white = np.array([0.92, 0.9, 0.86], np.float32)
    _line_floor(court, [(bx - 2.45, bz - 5.8), (bx + 2.45, bz - 5.8)], w, h, 0.06, white)
    _line_floor(court, [(bx - 2.45, bz - 5.8), (bx - 2.45, bz + 0.5)], w, h, 0.06, white)
    _line_floor(court, [(bx + 2.45, bz - 5.8), (bx + 2.45, bz + 0.5)], w, h, 0.06, white)
    _line_floor(court, _arc(bx, bz - 5.8, 1.8, np.pi, 2 * np.pi), w, h, 0.06, white)
    _line_floor(court, _arc(bx, bz - 1.2, 6.75, np.pi * 1.06, np.pi * 1.94, 80), w, h, 0.06, white)
    _line_floor(court, [(-60, bz + 0.5), (60, bz + 0.5)], w, h, 0.06, white)       # línea de fondo
    _line_floor(court, [(-40, 15.0), (40, 15.0)], w, h, 0.06, white)               # mitad de la cancha
    _line_floor(court, _arc(0, 15.0, 1.8, 0, 2 * np.pi, 96), w, h, 0.06, paint, 0.95)
    # brillo: reflejos verticales de los focos en el barniz
    gloss = np.zeros((h, w), np.float32)
    for lx, _ in lights:
        xs = lx * w
        g = np.exp(-((np.arange(w) - xs) ** 2) / (2 * (w * 0.025) ** 2)).astype(np.float32)[None, :]
        vfade = np.clip((np.arange(h)[:, None] - hy) / (h * 0.35), 0, 1)
        gloss += g * np.exp(-vfade * 2.2) * 0.6
    court += cv2.GaussianBlur(gloss, (0, 0), h / 200)[..., None] * (0.55 + 0.45 * light) * 0.5
    far = cv2.GaussianBlur(court, (0, 0), h / 500)
    mix = np.clip((Zf - 10) / 25, 0, 1)[..., None]
    court = court * (1 - mix) + far * mix
    img = np.where(floor[..., None], court, img)
    # canasta: tablero, aro y red, desenfocados
    bb = np.zeros((h, w, 4), np.float32)
    p0 = _project(bx - 0.9, bz, 3.95, w, h)
    p1 = _project(bx + 0.9, bz, 2.9, w, h)
    cv2.rectangle(bb, (int(p0[0]), int(p0[1])), (int(p1[0]), int(p1[1])), (0.85, 0.88, 0.92, 0.35), -1)
    cv2.rectangle(bb, (int(p0[0]), int(p0[1])), (int(p1[0]), int(p1[1])), (0.95, 0.95, 0.95, 0.9),
                  max(1, h // 300))
    rc = _project(bx, bz - 0.4, 3.05, w, h)
    rw = (_project(bx + 0.23, bz - 0.4, 3.05, w, h)[0] - rc[0])
    cv2.ellipse(bb, (int(rc[0]), int(rc[1])), (max(2, int(rw)), max(1, int(rw * 0.3))), 0, 0, 360,
                (0.95, 0.42, 0.1, 1.0), max(1, h // 350))
    for k in range(-3, 4):
        cv2.line(bb, (int(rc[0] + rw * k / 3.2), int(rc[1])), (int(rc[0] + rw * k / 5), int(rc[1] + rw * 1.2)),
                 (0.9, 0.9, 0.9, 0.5), 1)
    support = _project(bx, bz + 1.2, 0, w, h)
    cv2.line(bb, (int(support[0]), int(support[1])), (int(rc[0]), int(p0[1])), (0.15, 0.15, 0.17, 0.9),
             max(2, h // 200))
    bb = cv2.GaussianBlur(bb, (0, 0), h / 260)
    img = img * (1 - bb[..., 3:]) + bb[..., :3] * bb[..., 3:]
    # bruma general y viñeta
    img += cv2.GaussianBlur(np.ones((h, w), np.float32) * (np.arange(h)[:, None] < hy), (0, 0), h / 10)[..., None] \
        * 0.03 * (0.6 + 0.4 * light)
    yy, xx = np.mgrid[-1:1:complex(0, h), -1:1:complex(0, w)]
    img *= (1 - 0.45 * np.clip((xx ** 2 + yy ** 2) / 2, 0, 1) ** 1.4)[..., None]
    return img


def _paint_football(w, h, colors, rnd):
    light = _rgb(colors[1] if len(colors) > 1 else colors[0])
    hy = _L["hz"] * h
    img = np.zeros((h, w, 3), np.float32)
    yy = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    img += np.array([0.02, 0.03, 0.07], np.float32) + 0.08 * yy * np.array([0.3, 0.4, 0.8], np.float32)
    # grada: silueta oscura con luces
    st = np.zeros((h, w), np.float32)
    _poly(st, [(0, hy - 0.2 * h), (w * 0.3, hy - 0.12 * h), (w * 0.7, hy - 0.12 * h), (w, hy - 0.2 * h), (w, hy),
               (0, hy)])
    crowd = cv2.GaussianBlur(np.random.default_rng(rnd.randint(0, 9999)).random((h, w)).astype(np.float32),
                             (0, 0), h / 300)
    img = img * (1 - st[..., None]) + st[..., None] * (0.04 + 0.08 * crowd[..., None]) * (0.6 + 0.4 * light)
    # dos focos fuertes a los lados
    for sx in (0.08, 0.92):
        _glow(img, sx * w, 0.12 * h, h * 0.22, 0.7 + 0.3 * light, 0.5)
        _glow(img, sx * w, 0.12 * h, h * 0.05, np.ones(3, np.float32), 1.6)
        for k in range(6):
            _glow(img, sx * w + (k - 2.5) * w * 0.012, 0.12 * h, h * 0.008, np.ones(3, np.float32), 2.5)
    # césped a franjas
    X, Z = _floor_coords(w, h)
    floor = np.isfinite(Z)
    Zf = np.nan_to_num(Z, nan=1.0)
    ph = (Zf / 5.5) % 2.0                                  # franjas con el borde suave (sin dientes al fondo)
    soft = np.clip(0.04 * Zf, 0.05, 0.5)
    stripe = (np.clip((ph - 1 + soft) / (2 * soft), 0, 1) * np.clip((2 - ph + soft) / (2 * soft), 0, 1)).astype(
        np.float32)
    grass = np.array([0.10, 0.36, 0.12], np.float32) * (0.85 + 0.2 * stripe[..., None])
    depth = np.clip((Zf - 4) / 60, 0, 1)[..., None]
    grass = grass * (1 - 0.6 * depth)
    noise = cv2.GaussianBlur(np.random.default_rng(1).random((h, w)).astype(np.float32), (0, 0), 0.8)
    grass *= (0.9 + 0.2 * noise[..., None])
    for sx in (0.08, 0.92):                                  # la luz de cada foco en el césped
        g = np.exp(-((np.arange(w) - sx * w) ** 2) / (2 * (w * 0.25) ** 2)).astype(np.float32)[None, :, None]
        grass += g * 0.12 * (0.7 + 0.3 * light) * (1 - depth)
    img = np.where(floor[..., None], grass, img)
    yy, xx = np.mgrid[-1:1:complex(0, h), -1:1:complex(0, w)]
    img *= (1 - 0.4 * np.clip((xx ** 2 + yy ** 2) / 2, 0, 1) ** 1.4)[..., None]
    return img


def paint(w: int, h: int, kind: str = "basket", colors=None, seed: int = 7) -> np.ndarray:
    """El fondo en RGB uint8 de w × h."""
    import random
    colors = list(colors or DEFAULT_COLORS)
    s = min(1.0, SIDE / max(w, h))
    pw, ph = max(16, int(round(w * s))), max(16, int(round(h * s)))
    _L["hz"], _L["fl"] = layout(w, h)
    fn = _paint_football if kind == "football" else _paint_basket
    img = fn(pw, ph, colors, random.Random(seed))
    out = (np.clip(img, 0, 1) ** (1 / 1.0) * 255 + 0.5).astype(np.uint8)
    if (pw, ph) != (w, h):
        out = cv2.resize(out, (w, h), interpolation=cv2.INTER_CUBIC)
    return out


def _save(path: str, img: np.ndarray) -> None:
    """PNG con PIL (OpenCV no escribe rutas con «ñ», y la carpeta es «diseños»)."""
    from PIL import Image
    Image.fromarray(np.ascontiguousarray(img), "RGBA" if img.shape[2] == 4 else "RGB").save(path)


def _read(path: str) -> np.ndarray:
    from PIL import Image
    with Image.open(path) as im:
        return np.asarray(im.convert("RGB"))


def _dir() -> str:
    from storage import home as H                # de la persona activa (D-447)
    d = H.data("diseños", "fondos")
    os.makedirs(d, exist_ok=True)
    return d


@contextlib.contextmanager
def small(side: int = 480):
    """Mientras dure, los fondos se pintan pequeños: para miniaturas. A tamaño de cartel eran hasta 7 segundos con la ventana parada."""
    was = _LONG[0]
    _LONG[0] = side
    try:
        yield
    finally:
        _LONG[0] = was


def background_png(w: int, h: int, kind: str = "basket", colors=None, folder: str | None = None) -> str:
    """El fondo como PNG (en caché por tamaño, tipo y colores)."""
    colors = list(colors or DEFAULT_COLORS)
    s = min(1.0, min(SIDE, _LONG[0]) / max(w, h))
    pw, ph = int(round(w * s)), int(round(h * s))
    key = hashlib.sha1(f"{pw}x{ph}|{kind}|{','.join(colors)}|2".encode()).hexdigest()[:16]
    path = os.path.join(folder or _dir(), f"campeones_{kind}_{key}.png")
    if not os.path.exists(path):
        img = paint(pw, ph, kind, colors)
        _save(path, img)
    return path


def image_background(src: str, w: int, h: int, zoom: float = 1.10, folder: str | None = None) -> str:
    """Una imagen propia como fondo: llena el cartel sin estirarse (recorte centrado), ampliada `zoom` y anclada
    abajo (la pista se recorta abajo y la canasta sube). PNG en caché por la imagen, la medida y el zoom."""
    st = os.stat(src)
    s = min(1.0, 6000 / max(w, h))
    pw, ph = int(round(w * s)), int(round(h * s))
    key = hashlib.sha1(f"{os.path.abspath(src)}|{st.st_size}|{st.st_mtime_ns}|{pw}x{ph}|{zoom}|1".encode()).hexdigest()[:16]
    path = os.path.join(folder or _dir(), f"fondo_propio_{key}.png")
    if os.path.exists(path):
        return path
    img = _read(src)
    if img is None:
        raise OSError(src)
    img = img[..., :3]
    ih, iw = img.shape[:2]
    k = max(pw / iw, ph / ih) * zoom                      # cubre, y algo más
    cw, ch = pw / k, ph / k
    x0 = (iw - cw) / 2
    y0 = ih - ch                                          # anclado abajo
    M = np.float32([[k, 0, -x0 * k], [0, k, -y0 * k]])
    interp = cv2.INTER_LANCZOS4 if k > 1 else cv2.INTER_AREA
    out = cv2.warpAffine(img, M, (pw, ph), flags=interp, borderMode=cv2.BORDER_REPLICATE)
    _save(path, out)
    return path


def shade_png(w: int, h: int, box, strength: float = 0.8, folder: str | None = None) -> str:
    """Oscurecido suave (RGBA negro) de la zona `box` (x0, y0, x1, y1 en px del cartel), para que el escudo se
    lea sin ponerle fondo ni círculo."""
    s = min(1.0, min(1024, _LONG[0]) / max(w, h))
    pw, ph = max(8, int(w * s)), max(8, int(h * s))
    key = hashlib.sha1(f"{pw}x{ph}|{[round(v * s) for v in box]}|{strength}".encode()).hexdigest()[:16]
    path = os.path.join(folder or _dir(), f"sombra_escudo_{key}.png")
    if not os.path.exists(path):
        m = np.zeros((ph, pw), np.float32)
        x0, y0, x1, y1 = [int(round(v * s)) for v in box]
        m[max(0, y0):y1, max(0, x0):x1] = 1
        m = cv2.GaussianBlur(m, (0, 0), max(2.0, (x1 - x0) * 0.18))
        out = np.zeros((ph, pw, 4), np.uint8)
        out[..., 3] = np.clip(m * strength * 255, 0, 255).astype(np.uint8)
        _save(path, out)
    return path


def edge_from_inside(rgba: np.ndarray) -> np.ndarray:
    """El color del filo del recorte tomado de un poco más dentro: quita el filo del suelo o de la sábana que queda
    en el borde. En la parte de abajo (piernas, pies), del todo; arriba (pelo, dedos), apenas."""
    a = rgba[..., 3].astype(np.float32) / 255
    rgb = rgba[..., :3].astype(np.float32) / 255
    th = a.shape[0]
    k = max(1.0, th / 1150)
    q = max(3, int(2.6 * k)) | 1
    core = cv2.erode((a > .97).astype(np.float32), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (q, q)))
    cb = cv2.GaussianBlur(core, (0, 0), 2.2 * k)
    ins = cv2.GaussianBlur(rgb * core[..., None], (0, 0), 2.2 * k) / np.maximum(cb, 1e-3)[..., None]
    e = np.clip(1 - cv2.GaussianBlur(core, (0, 0), .6 * k), 0, 1) * np.clip(cb / .04, 0, 1)
    low = (np.arange(th) >= th * .30)[:, None]
    e = (e * np.where(low, 1.0, .35))[..., None]
    out = rgba.copy()
    out[..., :3] = np.clip((rgb * (1 - e) + np.minimum(ins, 1) * e) * 255 + .5, 0, 255).astype(np.uint8)
    return out


def tilt(alpha: np.ndarray, max_deg: float = 5.0) -> float:
    """Cuánto está torcido el grupo (grados, + = baja a la derecha), por la línea donde apoya: el punto más bajo de
    cada tramo del ancho (zapatos de la fila de delante, patas del banco). 0 si no está claro."""
    a = alpha.astype(np.float32) / 255 if alpha.dtype == np.uint8 else alpha
    low = _lowest(a, 0.5)
    th, tw = a.shape
    bins = 24
    xs, ys = [], []
    for b in range(bins):
        c0, c1 = b * tw // bins, (b + 1) * tw // bins
        seg = low[c0:c1]
        ok = seg >= 0
        if ok.sum() >= max(2, (c1 - c0) // 6):
            k = int(np.argmax(np.where(ok, seg, -1)))
            xs.append(c0 + k)
            ys.append(float(seg[k]))
    if len(xs) < 6:
        return 0.0
    xs, ys = np.array(xs, np.float64), np.array(ys, np.float64)
    keep = np.ones(len(xs), bool)
    for _ in range(3):                                       # sin los que no apoyan (una rodilla, un balón)
        m, c = np.polyfit(xs[keep], ys[keep], 1)
        res = ys - (m * xs + c)
        keep = res > -th * 0.02
        if keep.sum() < 6:
            return 0.0
    m, c = np.polyfit(xs[keep], ys[keep], 1)
    if np.abs(ys[keep] - (m * xs[keep] + c)).mean() > th * 0.012:   # no es una línea: mejor no tocar
        return 0.0
    deg = float(np.degrees(np.arctan(m)))
    return deg if 0.3 <= abs(deg) <= max_deg else 0.0


def level(rgba: np.ndarray) -> np.ndarray:
    """El grupo nivelado (girado lo que dice `tilt`), con margen para no cortar nada."""
    deg = tilt(rgba[..., 3])
    if not deg:
        return rgba
    h, w = rgba.shape[:2]
    pad = int(np.ceil(abs(np.sin(np.radians(deg))) * max(h, w))) + 2
    M = cv2.getRotationMatrix2D((w / 2, h / 2), deg, 1.0)
    M[:, 2] += pad
    f = rgba.astype(np.float32)
    f[..., :3] *= f[..., 3:] / 255
    out = cv2.warpAffine(f, M, (w + 2 * pad, h + 2 * pad), flags=cv2.INTER_CUBIC)
    a = np.clip(out[..., 3:], 0, 255)
    rgb = np.clip(out[..., :3] / np.maximum(a / 255, 1e-3), 0, 255)
    return np.dstack([rgb, a]).astype(np.uint8)


def _lowest(a: np.ndarray, frm: float = 0.66) -> np.ndarray:
    """Por columna, la fila más baja con grupo (zapatos y también quien está sentado); -1 si no apoya."""
    th = a.shape[0]
    has = a.max(0) > .5
    low = np.where(has, th - 1 - np.argmax(a[::-1] > .5, 0), -1)
    return np.where(low > th * frm, low, -1)


def _fade_border(img: np.ndarray, n: int) -> np.ndarray:
    """El alfa baja a 0 en los `n` píxeles del borde (sin corte recto en ningún lado)."""
    h, w = img.shape[:2]
    n = max(1, min(n, h // 2, w // 2))
    ry = np.minimum(np.arange(h), np.arange(h)[::-1]).astype(np.float32)
    rx = np.minimum(np.arange(w), np.arange(w)[::-1]).astype(np.float32)
    f = np.clip(np.minimum(ry[:, None], rx[None, :]) / n, 0, 1)
    f = f * f * (3 - 2 * f)
    out = img.copy()
    out[..., 3] = (out[..., 3].astype(np.float32) * f).astype(np.uint8)
    return out


def ground_shadow(alpha: np.ndarray) -> tuple[np.ndarray, float, int]:
    """Sombra en el suelo (RGBA negro) alineada con el recorte arriba a la izquierda y más alta que él: contacto
    bajo cada columna que apoya (zapatos y quien se sienta: no flota), sombra hacia la cámara que se apaga y
    oscuridad suave entre las piernas. Con margen a los lados para que se apague fuera de la caja del equipo.
    Devuelve (imagen, alto / alto del recorte, margen en px a cada lado)."""
    a0 = alpha.astype(np.float32) / 255
    k = max(0.5, a0.shape[0] / 1150)
    pad = int(round(70 * k))
    a = np.pad(a0, ((0, 0), (pad, pad)))
    th, tw = a.shape
    low = _lowest(a)
    D = int(95 * k)
    H = th + D + int(10 * k)
    con = np.zeros((H, tw), np.float32)
    cast = np.zeros((H, tw), np.float32)
    dec = np.exp(-np.arange(D) / (42 * k)).astype(np.float32)
    for c in np.nonzero(low >= 0)[0]:
        y = int(low[c])
        con[max(0, y - int(4 * k)):y + int(7 * k), c] = 1
        cast[y:y + D, c] = dec[:min(D, H - y)]
    hull = np.zeros((H, tw), np.float32)
    y70 = int(th * .70)
    pts = np.argwhere(a[y70:] > .5)
    if len(pts) > 3:
        pts = pts[::max(1, len(pts) // 4000)][:, ::-1] + [0, y70]
        cv2.fillConvexPoly(hull, cv2.convexHull(pts.astype(np.int32)), 1.0)
        hull[:y70] = 0
    amb = cv2.GaussianBlur(hull, (0, 0), 26 * k) * .66
    c1 = np.clip(cv2.GaussianBlur(con, (0, 0), sigmaX=8 * k, sigmaY=5 * k) * 1.25, 0, .9)
    c2 = np.clip(cv2.GaussianBlur(cast, (0, 0), sigmaX=15 * k, sigmaY=8 * k) * 1.05, 0, .86)
    sh = 1 - (1 - np.clip(amb, 0, 1)) * (1 - c1) * (1 - c2)
    out = np.zeros((H, tw, 4), np.uint8)
    out[..., 3] = np.clip(sh * .94 * 255, 0, 255).astype(np.uint8)
    return _fade_border(out, pad // 2), H / th, pad


def column_reflection(rgba: np.ndarray, strength: float = 0.20) -> tuple[np.ndarray, float, int]:
    """Reflejo en el parqué columna a columna, desde donde apoya cada una (también quien se sienta), alineado
    con el recorte arriba a la izquierda, con margen a los lados. Devuelve (imagen, alto / alto, margen en px)."""
    k = max(0.5, rgba.shape[0] / 1150)
    pad = int(round(30 * k))
    rgba = np.pad(rgba, ((0, 0), (pad, pad), (0, 0)))
    a = rgba[..., 3].astype(np.float32) / 255
    th, tw = a.shape
    low = _lowest(a)
    N = int(120 * k)
    H = th + N
    R = np.zeros((H, tw, 4), np.float32)
    fd = np.linspace(1, 0, N, dtype=np.float32)
    rgb = rgba[..., :3].astype(np.float32) / 255
    for c in np.nonzero(low >= 0)[0]:
        y = int(low[c])
        n = min(N, y)
        q = a[y - n + 1:y + 1, c][::-1] * fd[:n]
        R[y + 1:y + 1 + n, c, 3] = q
        R[y + 1:y + 1 + n, c, :3] = rgb[y - n + 1:y + 1, c][::-1]
    R = cv2.GaussianBlur(R, (0, 0), sigmaX=5 * k, sigmaY=9 * k)
    out = np.zeros((H, tw, 4), np.uint8)
    out[..., :3] = np.clip(R[..., :3] / np.maximum(R[..., 3:], 1e-3) * 255, 0, 255).astype(np.uint8)
    out[..., 3] = np.clip(R[..., 3] * strength * 255, 0, 255).astype(np.uint8)
    return _fade_border(out, pad // 2), H / th, pad


# ------------------------------------------------------------------ el equipo en su sitio
def trim(rgba: np.ndarray) -> np.ndarray:
    """Sin el transparente de alrededor."""
    ys, xs = np.nonzero(rgba[..., 3] > 8)
    if not len(ys):
        return rgba
    return rgba[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def feet_line(alpha: np.ndarray) -> float:
    """Dónde apoyan los pies (fracción del alto del recorte): la fila más baja con algo de grupo, ignorando un
    balón o una bota sueltos (la fila en la que el grupo ocupa al menos un 2 % del ancho)."""
    rows = (alpha > 128).mean(1)
    idx = np.nonzero(rows >= 0.02)[0]
    return float(idx.max() + 1) / alpha.shape[0] if len(idx) else 1.0


def contact_shadow(alpha: np.ndarray, strength: float = 0.6) -> np.ndarray:
    """Sombra de contacto (RGBA negro): nace de cada par de pies que toca el suelo y se difumina hacia los lados;
    debajo, una sombra muy suave de todo el grupo. Sin raya recta ni extremos marcados. Alto = 7 % del recorte,
    centrada en la línea de los pies."""
    h, w = alpha.shape
    a = alpha.astype(np.float32) / 255
    fl = int(round(feet_line(alpha) * h))
    reach = max(3, int(h * 0.05))
    band = a[max(0, fl - reach):fl] > 0.5                  # lo que hay justo encima del suelo: pies y tobillos
    low = np.full(w, -1, np.int32)
    any_ = band.any(0)
    low[any_] = band.shape[0] - 1 - np.argmax(band[::-1, :][:, any_], axis=0)
    touch = np.where(any_, np.clip((low + 1) / band.shape[0], 0, 1) ** 3, 0).astype(np.float32)  # pies que apoyan
    sh_h = max(10, int(h * 0.07))
    yy = np.linspace(-1, 1, sh_h, dtype=np.float32)[:, None]
    feet = cv2.GaussianBlur(np.tile(touch[None, :], (sh_h, 1)), (0, 0), sigmaX=max(1.5, w / 260), sigmaY=0.1)
    feet = feet * np.exp(-(yy ** 2) / 0.08)                 # bajo cada pie, más oscuro y estrecho
    wide = cv2.GaussianBlur(touch[None, :], (0, 0), sigmaX=max(3.0, w / 45))[0][None, :]
    wide = wide / max(float(wide.max()), 1e-6) * np.exp(-(yy ** 2) / 0.3) * 0.45
    s = np.clip(feet / max(float(feet.max()), 1e-6) * 0.75 + wide, 0, 1)
    s = cv2.GaussianBlur(s, (0, 0), max(1.0, sh_h / 10))
    out = np.zeros((sh_h, w, 4), np.uint8)
    out[..., 3] = np.clip(s * strength * 255, 0, 255).astype(np.uint8)
    return out


def reflection(rgba: np.ndarray, strength: float = 0.2) -> np.ndarray:
    """Reflejo tenue en el parqué: el grupo dado la vuelta, que se apaga hacia abajo."""
    flip = rgba[::-1].copy()
    h = flip.shape[0]
    n = max(4, int(h * 0.3))
    fade = np.linspace(strength, 0, n, dtype=np.float32)[:, None]
    out = flip[:n].astype(np.float32)
    out[..., 3] *= fade
    out[..., :3] = cv2.GaussianBlur(out[..., :3], (0, 0), 1.5)
    return np.clip(out, 0, 255).astype(np.uint8)


def match_light(team_rgb: np.ndarray, team_a: np.ndarray, bg_rgb: np.ndarray) -> dict:
    """Ajustes rápidos de GRAPHICS (`adj`) que acercan un poco la luz y el tono del equipo a los del fondo."""
    a = team_a > 128
    if not a.any():
        return {}
    t = team_rgb[a].astype(np.float32) / 255
    b = bg_rgb.reshape(-1, 3).astype(np.float32) / 255
    lt, lb = float(t.mean()), float(b.mean())
    warm_t, warm_b = float((t[:, 0] - t[:, 2]).mean()), float((b[:, 0] - b[:, 2]).mean())
    bright = int(np.clip((lb - lt) * 60, -18, 6))
    warm = int(np.clip((warm_b - warm_t) * 120, -15, 15))
    return {"bright": bright, "warm": warm, "contrast": 6, "sat": 0}


def place_team(d: dict, el: dict, rgba: np.ndarray, folder: str | None = None, landscape: bool | None = None,
               shadow_boost: float = 0.0) -> list[dict]:
    """El equipo recortado en el hueco `el` (lo cambia en su sitio): ancho del hueco, pies en la línea de abajo del
    hueco. Devuelve los elementos nuevos que van DEBAJO del equipo (sombra y, en el parqué, reflejo). `landscape` =
    la sombra y el reflejo del apaisado también en vertical; `shadow_boost` = la sombra más fuerte en su misma capa
    (como si hubiera otra encima con esa opacidad)."""
    import graphics_engine as G
    folder = folder or _dir()
    rgba = trim(rgba)
    th, tw = rgba.shape[:2]
    feet = feet_line(rgba[..., 3])
    slot_x, slot_w = el["x"], el["w"]
    floor_y = el["y"] + el["h"]
    w = slot_w
    h = w * th / tw
    top_room = el["h"] * 1.15                               # cabe a lo alto (los de arriba pueden tapar la palabra)
    if h * feet > top_room:
        h = top_room / feet
        w = h * tw / th
    x = slot_x + (slot_w - w) / 2
    y = floor_y - h * feet
    flat = wide(d["w"], d["h"]) if landscape is None else landscape
    if flat:
        rgba = edge_from_inside(rgba)
    key = hashlib.sha1(rgba[::7, ::7].tobytes()).hexdigest()[:12]
    team_path = os.path.join(folder, f"equipo_{key}.png")
    _save(team_path, rgba)
    el.update(path=team_path, x=x, y=y, w=w, h=h, zoom=1.0, fx=0.5, fy=0.5)
    champ = el.setdefault("champ", {"role": "team"})
    bg = next((e for e in d["elements"] if (e.get("champ") or {}).get("role") == "bg"), None)
    if bg and bg.get("path") and os.path.exists(bg["path"]):
        bgi = _read(bg["path"])
        bh, bw = bgi.shape[:2]
        sx, sy = bw / d["w"], bh / d["h"]
        reg = bgi[int(max(0, y * sy)):int(min(bh, floor_y * sy)), int(max(0, x * sx)):int(min(bw, (x + w) * sx))]
        if reg.size:
            el["adj"] = match_light(rgba[..., :3], rgba[..., 3], reg)
    new = []
    if flat:                                               # apaisado: sombra y reflejo de cada columna que apoya
        sh, kh, pad = ground_shadow(rgba[..., 3])
        if shadow_boost > 0:
            a = sh[..., 3].astype(np.float32) / 255
            sh = sh.copy()
            sh[..., 3] = np.clip((1 - (1 - a) * (1 - shadow_boost * a)) * 255 + 0.5, 0, 255).astype(np.uint8)
        sp = os.path.join(folder, f"sombra_{key}{'_%02d' % int(shadow_boost * 100) if shadow_boost > 0 else ''}.png")
        _save(sp, sh)
        px = w / tw * pad
        new.append(G.image_el(d, sp, x=x - px, y=y, w=w + 2 * px, h=h * kh, name="Sombra del equipo",
                              champ={"role": "shadow"}))
        if (bg or {}).get("champ", {}).get("kind", "basket") == "basket":
            rf, kr, pad = column_reflection(rgba)
            rp = os.path.join(folder, f"reflejo_{key}.png")
            _save(rp, rf)
            px = w / tw * pad
            new.append(G.image_el(d, rp, x=x - px, y=y, w=w + 2 * px, h=h * kr, name="Reflejo del equipo",
                                  champ={"role": "reflection"}))
        champ["placed"] = True
        return new[::-1]                                   # reflejo debajo de la sombra
    sh = contact_shadow(rgba[..., 3])
    sp = os.path.join(folder, f"sombra_{key}.png")
    _save(sp, sh)
    shh = h * sh.shape[0] / th
    new.append(G.image_el(d, sp, x=x, y=floor_y - shh * 0.5, w=w, h=shh, name="Sombra del equipo",
                          champ={"role": "shadow"}))
    if (bg or {}).get("champ", {}).get("kind", "basket") == "basket":
        rf = reflection(rgba)
        rp = os.path.join(folder, f"reflejo_{key}.png")
        _save(rp, rf)
        rh = h * rf.shape[0] / th
        new.append(G.image_el(d, rp, x=x, y=floor_y, w=w, h=rh, name="Reflejo del equipo",
                              champ={"role": "reflection"}))
    champ["placed"] = True
    return new


def recolor(d: dict, colors, kind: str | None = None) -> bool:
    """Los colores del club en el fondo (si es el pintado), la etiqueta del año y el resplandor de la palabra."""
    colors = list(colors)
    hit = False
    for e in d["elements"]:
        role = (e.get("champ") or {}).get("role")
        if role == "bg" and e["champ"].get("painted", True):
            k = kind or e["champ"].get("kind", "basket")
            e["path"] = background_png(int(d["w"]), int(d["h"]), k, colors)
            e["champ"].update(kind=k, colors=colors)
            hit = True
        elif role == "tag":
            e["fill"] = colors[0]
            hit = True
        elif role == "word" and isinstance(e.get("tfx"), dict):
            e["tfx"]["color"] = colors[1] if len(colors) > 1 else colors[0]
            hit = True
    return hit

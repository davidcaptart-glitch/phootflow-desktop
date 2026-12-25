"""Escena de producto (sin Qt): el producto recortado sobre un fondo de estudio con suelo, sombras y reflejo.

    out, info = render(cutout_rgba, settings)        # uint8 RGB; info = dónde quedó el producto

- **Fondo**: el motor común `backdrops` (papel, degradado, foco, pintado, liso; nada generativo), con un degradado
  de luz que sale del lado de la luz de la escena.
- **Una luz de escena** (`light`: azimut, elevación, suavidad, intensidad) que siguen el fondo y la sombra
  proyectada: la silueta se proyecta en el suelo opuesta a la luz, más larga cuanto más baja está la luz, y se
  difumina con la distancia a la base (sombra de penumbra). La de contacto (`backdrops.contact_shadow`) asienta el
  producto donde toca el suelo. Reflejo: la silueta volteada bajo la base que se desvanece.
- **Fidelidad**: el producto se coloca **a su tamaño** (sin remuestrear) y se compone encima de todo con su alfa:
  donde es opaco, el píxel de la escena es el del recorte (`fidelity` lo mide). El tamaño del lienzo sale de
  `scale` (alto del producto / alto del lienzo) y la proporción elegida; reducir para la web es de la fase 5.

Medidas: `x` y `floor` en 0..1 del lienzo (centro del producto y línea del suelo donde apoya); azimut en grados,
−90 = la luz viene de la izquierda, 0 = de frente (sombra hacia el fondo), 90 = de la derecha, ±180 = contraluz
(sombra hacia delante); elevación 10..90 (90 = cenital: sombra corta).
"""
from __future__ import annotations

import math

import cv2
import numpy as np

import backdrops as BD

ASPECTS = {"1:1": 1.0, "4:5": 0.8, "3:4": 0.75, "2:3": 2 / 3, "4:3": 4 / 3, "16:9": 16 / 9}
BACKGROUNDS = {k: v[0] for k, v in BD.PRESETS.items()}
BACKGROUNDS.update({"white": "Blanco puro (tienda online)"})
DEFAULTS = {"background": "blanco", "aspect": "1:1", "scale": 0.7, "x": 0.5, "floor": 0.86,
            "azimuth": -35.0, "elevation": 50.0, "softness": 45.0, "intensity": 50.0,
            "contact": 55.0, "cast": 40.0, "reflect": 0.0, "reflect_fade": 50.0, "seed": 1}
# Escenas preparadas (lámina «ProductLuzTienda»): solo fondo, luz, sombras y reflejo de esta misma escena; nunca
# tocan la proporción ni dónde está el producto, y el producto sigue saliendo tal cual.
PREPARED = {
    "natural": ("Natural", {"background": "calido", "azimuth": -45.0, "elevation": 40.0, "softness": 70.0,
                            "intensity": 45.0, "contact": 50.0, "cast": 45.0, "reflect": 0.0}),
    "minimal": ("Minimal", {"background": "blanco", "azimuth": 0.0, "elevation": 75.0, "softness": 85.0,
                            "intensity": 15.0, "contact": 45.0, "cast": 10.0, "reflect": 0.0}),
    "beauty": ("Beauty", {"background": "gris_estudio", "azimuth": -20.0, "elevation": 55.0, "softness": 80.0,
                          "intensity": 35.0, "contact": 55.0, "cast": 20.0, "reflect": 30.0, "reflect_fade": 40.0}),
    "lujo": ("Lujo", {"background": "negro", "azimuth": -60.0, "elevation": 25.0, "softness": 30.0,
                      "intensity": 70.0, "contact": 60.0, "cast": 35.0, "reflect": 45.0, "reflect_fade": 55.0}),
    "corporativo": ("Corporativo", {"background": "corporativo", "azimuth": -30.0, "elevation": 50.0,
                                    "softness": 55.0, "intensity": 40.0, "contact": 55.0, "cast": 30.0,
                                    "reflect": 0.0}),
}


def prepared(key: str, current: dict | None = None) -> dict:
    """Los ajustes `current` con la escena preparada encima (lo de colocar el producto no cambia)."""
    return clean(dict(current or DEFAULTS, **PREPARED[key][1])) or dict(DEFAULTS)


PERSPECTIVE = 0.35        # cuánto se aplasta en la imagen lo que se aleja por el suelo
MAX_SHADOW = 2.5          # largo máximo de la sombra, en altos del producto
MAX_SIDE = 12000


def _num(v, lo, hi, d):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return d
    return d if math.isnan(v) else min(hi, max(lo, v))


def clean(s) -> dict | None:
    """Ajustes de la escena saneados (None = sin escena)."""
    if not isinstance(s, dict):
        return None
    d = dict(DEFAULTS)
    d["background"] = s.get("background") if s.get("background") in BACKGROUNDS else DEFAULTS["background"]
    d["aspect"] = s.get("aspect") if s.get("aspect") in ASPECTS else DEFAULTS["aspect"]
    for k, lo, hi in (("scale", 0.15, 0.98), ("x", 0.0, 1.0), ("floor", 0.3, 1.0), ("azimuth", -180, 180),
                      ("elevation", 10, 90), ("softness", 0, 100), ("intensity", 0, 100), ("contact", 0, 100),
                      ("cast", 0, 100), ("reflect", 0, 100), ("reflect_fade", 0, 100)):
        d[k] = _num(s.get(k), lo, hi, DEFAULTS[k])
    d["seed"] = int(_num(s.get("seed"), 0, 9999, 1))
    return d


# ------------------------------------------------------------------ piezas
def crop_to_alpha(rgba: np.ndarray) -> np.ndarray:
    """El recorte sin el margen transparente."""
    a = rgba[..., 3]
    ys, xs = np.nonzero(a)
    if not len(ys):
        raise ValueError("El recorte está vacío: no hay producto.")
    return rgba[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def layout(ph: int, pw: int, s: dict) -> dict:
    """Tamaño del lienzo y sitio del producto (esquina superior izquierda) sin remuestrearlo."""
    r = ASPECTS[s["aspect"]]
    h = ph / s["scale"]
    w = h * r
    if pw > w * 0.96:                       # producto apaisado: manda el ancho
        w = pw / 0.96
        h = w / r
    h, w = int(round(h)), int(round(w))
    if max(h, w) > MAX_SIDE:
        raise ValueError("La escena saldría demasiado grande: sube la escala del producto.")
    x0 = int(round(s["x"] * w - pw / 2))
    y0 = int(round(s["floor"] * h - ph))
    x0 = min(max(0, x0), w - pw)
    y0 = min(max(0, y0), h - ph)
    return {"h": h, "w": w, "x0": x0, "y0": y0, "ph": ph, "pw": pw, "base": y0 + ph - 1}


def place(img: np.ndarray, lay: dict) -> np.ndarray:
    out = np.zeros((lay["h"], lay["w"]) + img.shape[2:], img.dtype)
    out[lay["y0"]:lay["y0"] + lay["ph"], lay["x0"]:lay["x0"] + lay["pw"]] = img
    return out


def background(lay: dict, s: dict) -> np.ndarray:
    h, w = lay["h"], lay["w"]
    if s["background"] == "white":
        return np.ones((h, w, 3), np.float32)
    kind, params = BD.PRESETS[s["background"]][1:]
    bg = BD.render(kind, h, w, params, seed=s["seed"])
    t = s["intensity"] / 100.0
    if t:                                   # el lado de la luz, algo más claro
        u = np.linspace(-0.5, 0.5, w, dtype=np.float32)[None, :]
        side = math.sin(math.radians(s["azimuth"]))
        bg = bg * (1 + 0.18 * t * side * u * 2)[..., None]
    return np.clip(bg, 0, 1).astype(np.float32)


def cast_shadow(alpha: np.ndarray, base: int, s: dict) -> np.ndarray:
    """Sombra proyectada en el suelo (0..1). `alpha` ya colocado en el lienzo; `base` = fila donde apoya."""
    if s["cast"] <= 0 or alpha.max() <= 0:
        return np.zeros(alpha.shape, np.float32)
    h, w = alpha.shape
    az, el = math.radians(s["azimuth"]), math.radians(s["elevation"])
    length = min(MAX_SHADOW, 1.0 / max(math.tan(el), 1e-3))
    kh = -math.sin(az) * length                       # por cada px de alto, cuánto se va a un lado
    kv = math.cos(az) * length * PERSPECTIVE          # y cuánto hacia el fondo (arriba en la imagen)
    m = np.float32([[1, -kh, kh * base], [0, kv, base * (1 - kv)]])
    sh = cv2.warpAffine(alpha, m, (w, h), flags=cv2.INTER_LINEAR, borderValue=0)
    ys, xs = np.nonzero(alpha > 0.5)
    tall = float(base - ys.min() + 1) if len(ys) else 1.0
    hgt = np.clip((base - np.arange(h, dtype=np.float32)) / tall, 0, 1)[:, None] * np.ones((1, w), np.float32)
    dist = cv2.warpAffine(hgt * (alpha > 0.02), m, (w, h), flags=cv2.INTER_LINEAR, borderValue=0)
    soft = s["softness"] / 100.0
    near = cv2.GaussianBlur(sh, (0, 0), max(0.8, tall * (0.004 + 0.01 * soft)))
    far = cv2.GaussianBlur(sh, (0, 0), max(1.0, tall * (0.02 + 0.12 * soft)))
    t = np.clip(cv2.GaussianBlur(dist, (0, 0), max(1.0, tall * 0.03)), 0, 1)
    out = near * (1 - t) + far * t
    fade = 1 - 0.6 * t                                # la sombra se aclara al alejarse de la base
    return np.clip(out * fade * s["cast"] / 100.0 * 0.8, 0, 0.9).astype(np.float32)


def reflection(rgb: np.ndarray, alpha: np.ndarray, base: int, s: dict):
    """(color, alfa) del reflejo en el suelo: la imagen volteada bajo la base que se desvanece."""
    h, w = alpha.shape
    if s["reflect"] <= 0:
        return None, np.zeros(alpha.shape, np.float32)
    rows = np.arange(h)
    src = 2 * base - rows                             # la fila de la que sale cada fila de abajo
    ok = (rows > base) & (src >= 0)
    rr = np.zeros_like(rgb)
    ra = np.zeros_like(alpha)
    rr[ok] = rgb[src[ok]]
    ra[ok] = alpha[src[ok]]
    ys, _ = np.nonzero(alpha > 0.5)
    tall = float(base - ys.min() + 1) if len(ys) else 1.0
    reach = max(2.0, tall * (0.1 + 0.6 * s["reflect_fade"] / 100.0))
    d = np.clip((rows - base) / reach, 0, 1).astype(np.float32)[:, None]
    ra = ra * (1 - d) ** 2 * (s["reflect"] / 100.0) * 0.6
    sig = max(0.5, tall * 0.004)
    return cv2.GaussianBlur(rr, (0, 0), sig), cv2.GaussianBlur(ra, (0, 0), sig)


# ------------------------------------------------------------------ escena completa
def render(cutout: np.ndarray, settings: dict | None) -> tuple[np.ndarray, dict]:
    """Escena RGB uint8 y `info` (lienzo, sitio del producto). `cutout`: RGBA uint8."""
    s = clean(settings or {}) or dict(DEFAULTS)
    prod = crop_to_alpha(np.ascontiguousarray(cutout))
    lay = layout(prod.shape[0], prod.shape[1], s)
    a = place(prod[..., 3], lay).astype(np.float32) / 255.0
    rgb = place(prod[..., :3], lay).astype(np.float32) / 255.0
    base = lay["base"]
    out = background(lay, s)
    shade = cast_shadow(a, base, s)
    if s["contact"] > 0:
        shade = 1 - (1 - shade) * (1 - BD.contact_shadow(a, s["contact"], 15 + s["softness"] * 0.3))
    out = out * (1 - shade[..., None])
    rr, ra = reflection(rgb, a, base, s)
    if rr is not None:
        out = out * (1 - ra[..., None]) + rr * ra[..., None]
    a3 = a[..., None]
    out = rgb * a3 + out * (1 - a3)                   # el producto encima de todo, tal cual
    return np.clip(out * 255 + 0.5, 0, 255).astype(np.uint8), lay


def fidelity(scene: np.ndarray, cutout: np.ndarray, lay: dict) -> int:
    """Mayor diferencia (0..255) entre la escena y el recorte donde el producto es opaco: 0 = intacto."""
    prod = crop_to_alpha(cutout)
    y0, x0 = lay["y0"], lay["x0"]
    zone = scene[y0:y0 + prod.shape[0], x0:x0 + prod.shape[1]]
    m = prod[..., 3] == 255
    if not m.any():
        return 0
    return int(np.abs(zone[m].astype(int) - prod[..., :3][m].astype(int)).max())


def preview_cutout(cutout: np.ndarray, side: int) -> np.ndarray:
    """El recorte reducido para la vista previa (la escena final usa el de verdad)."""
    prod = crop_to_alpha(cutout)
    f = side / max(prod.shape[:2])
    if f >= 1:
        return prod
    return cv2.resize(prod, (max(1, round(prod.shape[1] * f)), max(1, round(prod.shape[0] * f))),
                      interpolation=cv2.INTER_AREA)


# ------------------------------------------------------------------ guardar en el proyecto
def save(doc: dict, pid: str, iid: str, settings: dict) -> dict:
    """Hace la escena del recorte `iid` (imagen con `process="cutout"`) a su tamaño, la guarda en
    `<carpeta>/Escenas/<producto>/<recorte>-escena.png` y la registra como imagen derivada del recorte. Los
    ajustes quedan en el recorte para rehacerla. Rehacer reutiliza el mismo archivo y la misma ficha."""
    import os
    import product.model as PM
    prod = PM.product(doc, pid)
    src = PM.image(doc, pid, iid)
    if prod is None or src is None:
        raise KeyError(iid)
    if src["process"] != "cutout":
        raise ValueError("La escena se hace con un recorte: recorta antes la foto en «Recorte».")
    path = PM.image_path(doc, src)
    cut = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)
    if cut is None or cut.ndim != 3 or cut.shape[2] != 4:
        raise ValueError("El recorte no es un PNG con transparencia.")
    cut = cv2.cvtColor(cut, cv2.COLOR_BGRA2RGBA)
    s = clean(settings) or dict(DEFAULTS)
    out, lay = render(cut, s)
    if fidelity(out, cut, lay):
        raise RuntimeError("La escena cambiaría píxeles del producto: no se guarda.")
    old = PM.derived(doc, pid, iid, "scene")
    if old:
        dest = PM.image_path(doc, old[0])
    else:
        d = PM.scene_folder(doc["folder"] or os.path.dirname(path), prod)
        stem = os.path.splitext(os.path.basename(path))[0]
        dest, n = os.path.join(d, stem + "-escena.png"), 2
        while os.path.exists(dest):
            dest, n = os.path.join(d, f"{stem} ({n})-escena.png"), n + 1
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    # PNG sin pérdida: el producto queda exacto; los JPG de la tienda los hace la exportación (fase 5)
    ok, buf = cv2.imencode(".png", cv2.cvtColor(out, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_PNG_COMPRESSION, 6])
    if not ok:
        raise OSError(f"No se pudo escribir {dest}")
    with open(dest + ".part", "wb") as f:
        f.write(buf.tobytes())
    os.replace(dest + ".part", dest)
    src["scene"] = s
    im = PM.add_derived(doc, pid, iid, dest, "scene")
    import product.cutout as CO
    im["made_from"] = CO.look(path)
    return im

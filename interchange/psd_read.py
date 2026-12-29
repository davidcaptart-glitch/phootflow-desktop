"""PSD y PSB de Photoshop (D-431): lo que hay dentro, sin decidir cómo se usa. Sin Qt.

`open_psd(ruta)` → `Psd`: tamaño, ppp y el árbol de capas (`Node`, de abajo arriba) con los nombres de modo de fusión,
ajuste y efecto de PhootFlow. EDITS (`edits_psd`) y GRAPHICS (`graphics_psd`) lo convierten en lo suyo. Los píxeles se
piden capa a capa (`Node.pixels`, `Node.flat`), así que un archivo grande no se abre entero en memoria.

El archivo viene de fuera: topes de tamaño, de lado, de número de capas y de píxeles en total; lo que los pasa no se
abre y se dice. Solo se lee. La lectura del formato es de psd-tools (MIT).

Los colores salen en sRGB de 8 bits: el perfil del archivo (Adobe RGB, CMYK…) se aplica aquí.
"""
from __future__ import annotations

import io
import importlib
import logging
import os
import warnings
from dataclasses import dataclass, field

import numpy as np

from interchange.safe import UnsafeFile

EXTS = (".psd", ".psb")
MAX_BYTES = 4 * 1024 ** 3
MAX_SIDE = 60000
MAX_PIXELS = 400_000_000          # el lienzo
MAX_LAYERS = 2000
MAX_LAYER_PIXELS = 4_000_000_000  # la suma de todas las capas
MAX_ALLOC = 6 * 1024 ** 3         # lo que psd-tools puede reservar de una vez
MAX_DEPTH = 32

BLENDS = {b"norm": "normal", b"mul ": "multiply", b"scrn": "screen", b"over": "overlay", b"sLit": "soft_light",
          b"hLit": "hard_light", b"dark": "darken", b"lite": "lighten", b"div ": "color_dodge", b"idiv": "color_burn",
          b"diff": "difference", b"hue ": "hue", b"sat ": "saturation", b"colr": "color", b"lum ": "luminosity",
          b"lbrn": "linear_burn", b"lddg": "linear_dodge", b"vLit": "vivid_light", b"lLit": "linear_light",
          b"pLit": "pin_light", b"hMix": "hard_mix", b"smud": "exclusion", b"fsub": "subtract", b"fdiv": "divide",
          b"dkCl": "darker_color", b"lgCl": "lighter_color"}
ADJ_NAMES = {"brightnesscontrast": "Brillo/Contraste", "curves": "Curvas", "exposure": "Exposición", "levels": "Niveles",
             "vibrance": "Intensidad", "huesaturation": "Tono/Saturación", "colorbalance": "Equilibrio de color",
             "blackandwhite": "Blanco y negro", "photofilter": "Filtro de fotografía", "channelmixer": "Mezclador de canales",
             "colorlookup": "Consulta de colores (LUT)", "invert": "Invertir", "posterize": "Posterizar",
             "threshold": "Umbral", "selectivecolor": "Corrección selectiva", "gradientmap": "Mapa de degradado"}
FX_NAMES = {"DropShadow": "Sombra paralela", "InnerShadow": "Sombra interior", "OuterGlow": "Resplandor exterior",
            "InnerGlow": "Resplandor interior", "ColorOverlay": "Superposición de color",
            "GradientOverlay": "Superposición de degradado", "PatternOverlay": "Superposición de motivo",
            "Stroke": "Trazo", "BevelEmboss": "Bisel y relieve", "Satin": "Satinado"}
DRAWN = ("DropShadow", "OuterGlow", "Stroke", "ColorOverlay", "GradientOverlay", "PatternOverlay")     # los que se pueden pintar
BLUR = 0.45                       # sigma del desenfoque por píxel de «tamaño» en Photoshop

for _n in ("psd_tools",):         # sus avisos van al informe, no a la consola
    logging.getLogger(_n).setLevel(logging.ERROR)


@dataclass
class Mask:
    x: int
    y: int
    a: np.ndarray                 # uint8, 255 = se ve
    outside: int                  # lo que vale fuera de su caja (0 o 255)


@dataclass
class Node:
    kind: str                     # image | shape | smart | text | adjust | solid | fill | group
    name: str
    visible: bool = True
    opacity: float = 100.0        # con el relleno ya contado
    blend: str = "normal"         # o "pass" en un grupo
    blend_raw: str = ""           # el de Photoshop cuando no hay otro igual
    clip: bool = False
    clipped: bool = False         # alguna capa va recortada a esta
    box: tuple = (0, 0, 0, 0)     # x0, y0, x1, y1 en píxeles del lienzo
    children: list = field(default_factory=list)
    adj: str = ""                 # ajuste de PhootFlow; "" = no hay igual
    adj_name: str = ""
    p: dict = field(default_factory=dict)
    adj_note: str = ""            # lo que cambia al traerlo
    fx: list = field(default_factory=list)      # [(nombre de clase, datos)] de los efectos encendidos
    mask_off: bool = False        # tenía una máscara desactivada
    vector_mask: bool = False
    fill_split: bool = False      # con efectos y relleno < 100 %: solo se ve bien aplanada
    lost: list = field(default_factory=list)    # tras `flat`: [(qué, capa)] de dentro que no se ha podido pintar
    raw: object = None
    doc: object = None

    # -------------------------------------------------------------- píxeles
    def pixels(self):
        """(RGBA uint8, x, y) de los píxeles propios de la capa, sin máscara, efectos ni opacidad; None si no tiene."""
        if not self.raw.has_pixels():
            return None
        return self.doc._own(self.raw)

    def flat(self):
        """(RGBA uint8, x, y) de la capa o el grupo tal como se ve, con sus máscaras, efectos y contenido, sin su opacidad
        ni su modo de fusión, y sin lo recortado a ella. None si no se puede pintar."""
        return self.doc._flat(self)

    def mask(self) -> Mask | None:
        return self.doc._mask(self.raw)

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()


class Psd:
    def __init__(self, path: str, psd):
        self.path, self.psd = path, psd
        self.w, self.h = psd.width, psd.height
        self.mode = psd.color_mode.name          # RGB, CMYK, GRAYSCALE, LAB…
        self.depth = psd.depth
        self.big = psd.version == 2
        self.dpi = _dpi(psd)
        self.icc = _icc(psd)
        self.own = not _is_srgb(self.icc)         # con sRGB no se convierte: el ida y vuelta mueve los 0 y los 255
        self.nodes: list[Node] = []

    def merged(self) -> np.ndarray | None:
        """La imagen acoplada que Photoshop guardó dentro (RGB uint8 sobre blanco), o None si no la lleva."""
        try:
            if not self.psd.has_preview():
                return None
            im = self.psd.topil(apply_icc=self.own)
        except Exception:
            return None
        if im is None:
            return None
        a = _to_rgba(im, None, self.icc)
        if a[..., 3].min() < 255:
            k = a[..., 3:4].astype(np.float32) / 255
            return (a[..., :3] * k + 255 * (1 - k) + 0.5).astype(np.uint8)
        return a[..., :3]

    # -------------------------------------------------------------- píxeles de una capa
    def _own(self, layer):
        im = layer.topil(apply_icc=self.own)
        if im is None:
            return None
        alpha = None
        if im.mode not in ("RGBA", "LA"):        # en CMYK, la transparencia llega aparte
            s = layer.numpy("shape")
            if s is not None and s.shape[:2] == (im.height, im.width):
                alpha = (np.clip(s[..., 0], 0, 1) * 255 + 0.5).astype(np.uint8)
        return _to_rgba(im, alpha, self.icc), layer.left, layer.top

    def _flat(self, node: Node):
        got = _bake(node)
        if got is not None:
            return got
        node.lost, skip = _unpaintable(node)
        layer = node.raw
        inside = {id(n.raw) for n in node.walk()}
        off = {id(n.raw) for n in node.walk() if not n.visible and n is not node} | (skip - {id(layer)})

        def keep(x):
            y = x
            while y is not None and id(y) in inside:
                if id(y) in off:
                    return False
                y = getattr(y, "parent", None)
            return id(x) in inside
        was, op = layer.visible, layer.low_level.opacity
        box = tuple(int(v) for v in (layer.effects_bbox if node.fx else layer.bbox))
        lim = (-self.w, -self.h, 2 * self.w, 2 * self.h)
        box = (max(box[0], lim[0]), max(box[1], lim[1]), min(box[2], lim[2]), min(box[3], lim[3]))
        if box[2] <= box[0] or box[3] <= box[1]:
            if node.kind not in ("fill", "solid"):
                return None
            box = (0, 0, self.w, self.h)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                if not was:
                    layer.visible = True
                layer.low_level.opacity = 255            # la suya se pone fuera
                im = layer.composite(viewport=box, layer_filter=keep, force=node.kind == "fill",
                                     apply_icc=self.own)
        except Exception:                        # le falta una pieza (trazo de vector…) o no sabe con ella
            return None
        finally:
            layer.low_level.opacity = op
            if not was:
                layer.visible = False
        if im is None:
            return None
        node.opacity = round(op / 2.55, 2)               # el relleno ya va en la imagen
        return _to_rgba(im, None, self.icc), box[0], box[1]

    def _mask(self, layer) -> Mask | None:
        if not layer.has_mask() or layer.mask is None or layer.mask.disabled:
            return None
        m = layer.mask
        out = int(m.background_color or 0)
        im = m.topil()
        if im is None or not im.width or not im.height:
            a = np.full((1, 1), out, np.uint8)
            return Mask(0, 0, a, out)
        a = np.asarray(im.convert("L")).copy()
        x, y = int(m.left), int(m.top)
        par = m.parameters
        if par is not None:
            f = float(getattr(par, "user_mask_feather", None) or 0)
            if f > 0.2:
                import cv2
                pad = int(3 * f) + 1
                a = cv2.copyMakeBorder(a, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=out)
                a = cv2.GaussianBlur(a, (0, 0), f)
                x, y = x - pad, y - pad
            d = getattr(par, "user_mask_density", None)
            if d is not None and d < 255:
                a = (255 - (255 - a.astype(np.float32)) * d / 255 + 0.5).astype(np.uint8)
                out = int(round(255 - (255 - out) * d / 255))
        return Mask(x, y, a, out)


def _has(module: str) -> bool:
    try:
        importlib.import_module(module)
        return True
    except ImportError:
        return False


def _unpaintable(node: Node) -> tuple[list, set]:
    """([(qué, capa)], capas que hay que saltarse): lo que hay a la vista en `node` y psd-tools no pinta (o no sin scipy o aggdraw, que PhootFlow no lleva)."""
    from psd_tools.composite.adjustments import ADJUSTMENT_FUNC
    sci, pen = _has("scipy"), _has("aggdraw")
    out, skip = [], set()

    def look(n):
        if not n.visible and n is not node:
            return
        for name, _ in n.fx:
            if name not in DRAWN or not sci and name in ("Stroke", "DropShadow", "OuterGlow", "GradientOverlay"):
                out.append((FX_NAMES.get(name, name), n.name))
        k = getattr(n.raw, "kind", "")
        if n.kind == "adjust" and (k not in ADJUSTMENT_FUNC or not sci and k in ("curves", "brightnesscontrast", "huesaturation")):
            out.append((n.adj_name, n.name))
            skip.add(id(n.raw))
        if k == "gradientfill" and not sci:
            out.append(("Relleno de degradado", n.name))
            skip.add(id(n.raw))
        if n.kind == "shape" and not pen:
            try:
                if n.raw.has_stroke() and n.raw.stroke.enabled:
                    out.append(("Trazo de una forma", n.name))
            except Exception:
                pass
        for c in n.children:
            look(c)
    look(node)
    return out, skip


def _bake(node: Node):
    """La capa con su sombra, resplandor, trazo y color encima ya pintados (sin psd-tools: así sale igual en todos los
    equipos). None si lleva otra cosa."""
    import cv2
    fx = dict(node.fx)
    if node.kind not in ("image", "smart", "text") or not fx or len(fx) != len(node.fx) or node.vector_mask \
            or not set(fx) <= {"DropShadow", "OuterGlow", "Stroke", "ColorOverlay"} or any(d.get("bad") for d in fx.values()):
        return None
    st, ov = fx.get("Stroke"), fx.get("ColorOverlay")
    if (st and (not st["solid"] or st["blend"] != "normal")) or (ov and ov["blend"] != "normal"):
        return None
    got = node.pixels()
    if got is None:
        return None
    px, x, y = got
    m = node.mask()
    under = [fx[k] for k in ("OuterGlow", "DropShadow") if k in fx]
    pad = int(np.ceil(max([st["size"] + 2 if st else 0] + [1.5 * d["size"] + d.get("distance", 0) + 2 for d in under])))
    W, H = node.doc.w, node.doc.h
    pad = min(pad, 2 * max(W, H))
    x0, y0 = max(x - pad, -W), max(y - pad, -H)
    x1, y1 = min(x + px.shape[1] + pad, 2 * W), min(y + px.shape[0] + pad, 2 * H)
    if x1 <= x0 or y1 <= y0:
        return None
    full = np.zeros((y1 - y0, x1 - x0, 4), np.uint8)
    sx, sy = max(x, x0), max(y, y0)
    part = px[sy - y:y1 - y, sx - x:x1 - x]
    full[sy - y0:sy - y0 + part.shape[0], sx - x0:sx - x0 + part.shape[1]] = part
    rgb, a = full[..., :3].astype(np.float32) / 255, full[..., 3].astype(np.float32) / 255
    if m is not None:
        mm = np.full(a.shape, m.outside, np.float32)
        cx0, cy0 = max(m.x, x0), max(m.y, y0)
        cx1, cy1 = min(m.x + m.a.shape[1], x1), min(m.y + m.a.shape[0], y1)
        if cx1 > cx0 and cy1 > cy0:
            mm[cy0 - y0:cy1 - y0, cx0 - x0:cx1 - x0] = m.a[cy0 - m.y:cy1 - m.y, cx0 - m.x:cx1 - m.x]
        a = a * mm / 255

    def color(d):
        return np.array([int(d["color"][i:i + 2], 16) / 255 for i in (1, 3, 5)], np.float32)
    layer = node.raw
    k = a * (int(getattr(layer, "fill_opacity", 255) or 0) / 255)
    if ov:                                                   # el relleno no afecta al color de encima
        o = ov["opacity"] / 100
        ka = k + a * o * (1 - k)
        rgb = (rgb * (k * (1 - o))[..., None] + color(ov) * (a * o)[..., None]) / np.maximum(k * (1 - o) + a * o, 1e-6)[..., None]
        k = ka
    out, oa = rgb * k[..., None], k                          # premultiplicado
    if st:
        inn, ext = {"INSIDE": (st["size"], 0.0), "CENTER": (st["size"] / 2,) * 2}.get(
            str(st["where"]).upper().replace("CENTRE", "CENTER"), (0.0, st["size"]))
        on = (a > 0.5).astype(np.uint8)
        o, c = st["opacity"] / 100, color(st)
        if inn:
            s = np.clip(inn + 1 - cv2.distanceTransform(on, cv2.DIST_L2, cv2.DIST_MASK_PRECISE), 0, 1) * a * o
            out, oa = out * (1 - s)[..., None] + c * s[..., None], oa * (1 - s) + s
        if ext:
            s = np.clip(ext + 1 - cv2.distanceTransform(1 - on, cv2.DIST_L2, cv2.DIST_MASK_PRECISE), 0, 1) * (1 - a) * o
            out, oa = out + c * s[..., None], oa + s
    solid = k.max(initial=0) >= 0.999
    for d in under[::-1]:                                    # la sombra, encima del resplandor
        s = a
        choke = d["size"] * d["choke"] / 100
        if choke >= 1:
            s = cv2.dilate(s, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * int(choke) + 1,) * 2))
        sig = (d["size"] - choke) * BLUR
        if sig > 0.2:
            s = cv2.GaussianBlur(s, (0, 0), sig)
        if d.get("distance"):
            t = np.deg2rad(d["angle"])
            s = cv2.warpAffine(s, np.float32([[1, 0, -np.cos(t) * d["distance"]], [0, 1, np.sin(t) * d["distance"]]]), a.shape[::-1])
        s = s * (d["opacity"] / 100)
        if not solid:                                        # con relleno bajo, la sombra no asoma por dentro
            s = s * (1 - a)
        out, oa = out + color(d) * (s * (1 - oa))[..., None], oa + s * (1 - oa)
    node.opacity = round(layer.opacity / 2.55, 2)
    rgb = out / np.maximum(oa, 1e-6)[..., None]
    return (np.clip(np.dstack([rgb, oa]), 0, 1) * 255 + 0.5).astype(np.uint8), x0, y0


def _dpi(psd) -> float:
    from psd_tools.constants import Resource
    try:
        r = psd.image_resources.get_data(Resource.RESOLUTION_INFO)
        v = float(r.horizontal)                  # siempre en píxeles por pulgada, con 16 bits de decimales
        v = v / 65536 if v > 30000 else v
        return v if 1 <= v <= 10000 else 72.0
    except Exception:
        return 72.0


def _icc(psd) -> bytes | None:
    from psd_tools.constants import Resource
    try:
        d = psd.image_resources.get_data(Resource.ICC_PROFILE)
        return bytes(d) if d else None
    except Exception:
        return None


def _is_srgb(icc: bytes | None) -> bool:
    if not icc:
        return True
    try:
        from PIL import ImageCms
        return "srgb iec61966" in ImageCms.getProfileDescription(ImageCms.ImageCmsProfile(io.BytesIO(icc))).lower()
    except Exception:
        return False


def _to_rgba(im, alpha, icc: bytes | None) -> np.ndarray:
    if im.mode == "CMYK":
        done = None
        if icc:
            try:
                from PIL import ImageCms
                done = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(icc)),
                                                 ImageCms.createProfile("sRGB"), outputMode="RGB")
            except Exception:
                done = None
        im = done or im.convert("RGB")
    a = np.asarray(im if im.mode == "RGBA" else im.convert("RGBA")).copy()
    if alpha is not None:
        a[..., 3] = alpha
    return a


# ------------------------------------------------------------------ abrir

def open_psd(path: str) -> Psd:
    """Lee la estructura del archivo. `UnsafeFile` con una frase para el usuario si no se puede abrir."""
    try:
        import psd_tools
        from psd_tools import PSDImage, ParseLimits
    except ImportError:
        raise UnsafeFile("falta la pieza que lee archivos de Photoshop (psd-tools)") from None
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            head = f.read(26)
    except OSError:
        raise UnsafeFile("no se puede leer el archivo") from None
    if head[:4] != b"8BPS" or len(head) < 26:
        raise UnsafeFile("no es un archivo de Photoshop, aunque lo diga su nombre")
    if size > MAX_BYTES:
        raise UnsafeFile(f"pesa {size / 2**30:.1f} GB y el tope es de {MAX_BYTES // 2**30} GB")
    h, w = int.from_bytes(head[14:18], "big"), int.from_bytes(head[18:22], "big")     # antes de leer nada más
    if not w or not h or max(w, h) > MAX_SIDE or w * h > MAX_PIXELS:
        raise UnsafeFile(f"mide {w} × {h} píxeles, más de lo que se puede abrir")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            psd = PSDImage.open(path, max_alloc_bytes=MAX_ALLOC,
                                parse_limits=ParseLimits(max_nesting_depth=MAX_DEPTH, max_objects=5_000_000))
            doc = Psd(path, psd)
            count = [0, 0]
            doc.nodes = _nodes(psd, doc, count)
    except UnsafeFile:
        raise
    except psd_tools.ParseLimitError:
        raise UnsafeFile("tiene demasiadas cosas dentro para abrirlo con seguridad") from None
    except MemoryError:
        raise UnsafeFile("no cabe en la memoria del equipo") from None
    except Exception:
        raise UnsafeFile("el archivo está dañado o no se entiende") from None
    if doc.mode not in ("RGB", "CMYK", "GRAYSCALE", "LAB", "DUOTONE", "INDEXED", "BITMAP"):
        raise UnsafeFile("es multicanal, un modo de color que PhootFlow no abre")
    return doc


def _nodes(parent, doc: Psd, count: list) -> list[Node]:
    out: list[Node] = []
    base = None
    for l in parent:
        count[0] += 1
        count[1] += max(0, l.width) * max(0, l.height) if not l.is_group() else 0
        if count[0] > MAX_LAYERS:
            raise UnsafeFile(f"tiene más de {MAX_LAYERS} capas")
        if count[1] > MAX_LAYER_PIXELS:
            raise UnsafeFile("sus capas suman demasiados píxeles")
        n = _node(l, doc)
        if l.is_group():
            n.children = _nodes(l, doc, count)
        n.clip = bool(l.clipping) and base is not None
        if n.clip:
            base.clipped = True
        else:
            base = n
        out.append(n)
    return out


def _node(l, doc: Psd) -> Node:
    k = l.kind
    kind = {"pixel": "image", "smartobject": "smart", "type": "text", "shape": "shape", "group": "group", "artboard": "group",
            "solidcolorfill": "solid", "patternfill": "fill", "gradientfill": "fill"}.get(k)
    if kind is None:
        kind = "adjust" if k in ADJ_NAMES or k == "adjustment" else "image"
    n = Node(kind, (l.name or "").strip("\x00 ") or "Capa", bool(l.visible), raw=l, doc=doc)
    bm = l.blend_mode
    code = bytes(getattr(bm, "value", b"") or b"")
    if code == b"pass":
        n.blend = "pass" if kind == "group" else "normal"
    else:
        n.blend = BLENDS.get(code, "normal")
        n.blend_raw = "" if code in BLENDS else ("Disolver" if code == b"diss" else "otro")
    n.box = tuple(int(v) for v in l.bbox)
    fill = int(getattr(l, "fill_opacity", 255) or 0)
    n.fx = _effects(l) if kind not in ("adjust",) else []
    n.fill_split = bool(n.fx) and fill < 255
    n.opacity = round(l.opacity / 2.55 * (1.0 if n.fill_split else fill / 255), 2)
    n.mask_off = bool(l.has_mask() and l.mask is not None and l.mask.disabled)
    try:
        n.vector_mask = kind not in ("shape",) and bool(l.has_vector_mask()) and not l.vector_mask.disabled
    except Exception:
        n.vector_mask = False
    if kind == "adjust":
        n.adj_name = ADJ_NAMES.get(k, "Ajuste")
        try:
            n.adj, n.p, n.adj_note = _adjust(l, k, doc)
        except Exception:
            n.adj = ""
    elif kind == "solid":
        try:
            n.p = {"color": _hex(l.color.to("rgb"))}
        except Exception:
            n.kind = "fill"
        if n.kind == "solid" and l.has_vector_mask():        # una forma de un color: su silueta es la máscara vectorial
            n.kind, n.vector_mask = "shape", False
    return n


def _hex(c) -> str:
    return "#" + "".join(f"{int(np.clip(float(v), 0, 1) * 255 + 0.5):02x}" for v in tuple(c)[:3])


def _effects(l) -> list:
    out = []
    try:
        fx = l.effects
        if not fx.enabled:
            return []
        scale = float(fx.scale or 100) / 100
        for e in fx.active:
            name, d = type(e).__name__, {"opacity": 100.0}
            try:
                d["opacity"] = float(e.opacity)
                if name in ("DropShadow", "OuterGlow", "Stroke", "ColorOverlay"):
                    d["blend"] = BLENDS.get(bytes(getattr(e, "blend_mode", b"norm") or b"norm"), "normal")
                    d["color"] = _fx_color(e.color)
                if name in ("DropShadow", "OuterGlow"):
                    d.update(size=float(e.size) * scale, choke=float(e.choke if name == "DropShadow" else e.spread))
                if name == "DropShadow":
                    d.update(angle=float(e.angle), distance=float(e.distance) * scale)
                if name == "Stroke":
                    t = getattr(e.fill_type, "name", "")
                    d.update(size=float(e.size) * scale, where=getattr(e.position, "name", "OUTSIDE"), solid="COLOR" in t)
            except Exception:
                d["bad"] = True
            out.append((name, d))
    except Exception:
        return out
    return out


def _fx_color(d) -> str:
    """Color de un efecto (descriptor RGB 0..255, gris o CMYK en %)."""
    v = {bytes(k if isinstance(k, bytes) else getattr(k, "value", b"")): float(getattr(x, "value", x))
         for k, x in d.items() if isinstance(getattr(x, "value", x), (int, float))}
    if b"Rd  " in v:
        return _hex([v[b"Rd  "] / 255, v[b"Grn "] / 255, v[b"Bl  "] / 255])
    if b"Gry " in v:
        return _hex([1 - v[b"Gry "] / 100] * 3)
    if b"Cyn " in v:
        k = 1 - v[b"Blck"] / 100
        return _hex([(1 - v[c] / 100) * k for c in (b"Cyn ", b"Mgnt", b"Ylw ")])
    raise ValueError("color")


def _adjust(l, k: str, doc: Psd):
    """(ajuste de PhootFlow, parámetros, lo que cambia). "" si no hay ninguno igual."""
    if k == "invert":
        return "invert", {}, ""
    if doc.mode not in ("RGB", "GRAYSCALE"):
        return "", {}, ""                        # sus números son de tintas, no de rojo, verde y azul
    ch = {0: "rgb", 1: "r", 2: "g", 3: "b"} if doc.mode == "RGB" else {0: "rgb", 1: "rgb"}
    if k == "brightnesscontrast":
        return "brightness", {"brightness": float(l.brightness), "contrast": float(l.contrast)}, \
            "usaba el cálculo antiguo de Photoshop y aquí va con el actual" if l.use_legacy else ""
    if k == "levels":
        lv = {c: [0.0, 1.0, 1.0, 0.0, 1.0] for c in ("rgb", "r", "g", "b")}
        for i, v in (l.levels or {}).items():
            if i in ch:
                got = [v["input_floor"] / 255, float(v["gamma"]), v["input_ceiling"] / 255, v["output_floor"] / 255,
                       v["output_ceiling"] / 255]
                if got != [0.0, 1.0, 1.0, 0.0, 1.0]:
                    lv[ch[i]] = got
        return "levels", {"channel": "rgb", "levels": lv}, ""
    if k == "curves":
        pts = l.points
        if pts is None:
            return "", {}, ""
        cv = {c: [[0.0, 0.0], [1.0, 1.0]] for c in ("rgb", "r", "g", "b")}
        for i, v in pts.items():
            if i in ch and len(v) >= 2:
                cv[ch[i]] = [[a / 255, b / 255] for a, b in v]
        return "curves", {"channel": "rgb", "curves": cv}, ""
    if k == "exposure":
        return "exposure", {"exposure": float(l.exposure), "offset": float(l.exposure_offset), "gamma": float(l.gamma)}, ""
    if k == "vibrance":
        return "vibrance", {"vibrance": float(l.vibrance), "saturation": float(l.saturation)}, ""
    if k == "huesaturation":
        on = bool(l.enable_colorization)
        h, s, li = (l.colorization if on else l.master) or (0, 0, 0)
        part = not on and any(any(r[1]) for r in (l.ranges or []))
        return "hue_sat", {"hue": float(h), "saturation": float(s), "lightness": float(li), "colorize": on}, \
            "solo el cambio general; los de cada color no se han podido traer" if part else ""
    if k == "colorbalance":
        return "color_balance", {"tone": "mid", "shadows": [float(v) for v in l.shadows], "mid": [float(v) for v in l.midtones],
                                 "highlights": [float(v) for v in l.highlights], "preserve": bool(l.luminosity)}, ""
    if k == "blackandwhite":
        p = {"weights": [float(getattr(l, c)) for c in ("red", "yellow", "green", "cyan", "blue", "magenta")],
             "tint": bool(l.use_tint)}
        if p["tint"]:
            p["tint_color"] = _fx_color(l.tint_color)
        return "black_white", p, ""
    if k == "photofilter":
        c = None
        if l.color_space == 0 and l.color_components:
            c = _hex([v / 65535 for v in l.color_components[:3]])
        elif l.color_space == 7 and l.color_components:
            from psd_tools.api.paint import Color
            L, a, b = l.color_components[:3]
            c = _hex(Color((L / 100, a / 100, b / 100), "lab").to("rgb"))
        if c is None:
            return "", {}, ""
        return "photo_filter", {"color": c, "density": float(l.density), "preserve": bool(l.luminosity)}, ""
    if k == "channelmixer":
        rows = [[float(r[i]) for i in (0, 1, 2, 4)] for r in l.coefficients or []]
        mono = bool(l.monochrome)
        if doc.mode != "RGB" or len(rows) < (1 if mono else 3):
            return "", {}, ""
        return "channel_mixer", dict(mono=True, gray=rows[0]) if mono else dict(mono=False, r=rows[0], g=rows[1], b=rows[2]), ""
    if k == "selectivecolor":
        if doc.mode != "RGB" or l.corrections is None:
            return "", {}, ""
        return "selective_color", {"absolute": l.method == 1, "colors": {c: [float(x) for x in v] for c, v in l.corrections.items()}}, ""
    if k == "posterize":
        return "posterize", {"levels": int(l.posterize)}, ""
    if k == "threshold":
        return "threshold", {"level": int(l.threshold)}, ""
    return "", {}, ""


# ------------------------------------------------------------------ texto

def read_text(node: Node) -> dict | None:
    """El texto de una capa: {text, size (px), color, font (nombre PostScript), fonts, align, runs, box, odd}. `odd` = lo
    que el texto tiene y un cuadro de texto sencillo no puede dar (girado, deformado, vertical…). None si no se lee."""
    l = node.raw
    try:
        t = (l.text or "").replace("\r", "\n").replace("\x03", "\n").rstrip("\n")
        if not t.strip():
            return None
        xx, xy, yx, yy = (float(v) for v in l.transform[:4])
        ts = l.typesetting
        runs = []
        for r in ts.runs:
            s, c = r.style, r.style.fill_color
            runs.append({"t": r.text.replace("\r", "\n").replace("\x03", "\n"), "font": s.font_name or "", "size": float(s.font_size or 12),
                         "color": _hex(c[1:4]) if c and len(c) >= 4 else ("#000000" if not c or len(c) < 2 else _hex([c[1]] * 3)),
                         "b": bool(s.faux_bold), "i": bool(s.faux_italic), "u": bool(s.underline), "s": bool(s.strikethrough),
                         "caps": getattr(s.font_caps, "name", "")})
        align = "left"
        if ts.paragraphs:
            j = getattr(ts.paragraphs[0].style.justification, "name", "LEFT")
            align = "center" if "CENTER" in j else "right" if "RIGHT" in j else "left"
    except Exception:
        return None
    if not runs:
        return None
    left = len(t)                                # los tramos suman el texto justo
    for r in runs:
        r["t"] = r["t"][:left]
        left -= len(r["t"])
    runs = [r for r in runs if r["t"]]
    if "".join(r["t"] for r in runs) != t:
        runs = [dict(runs[0], t=t)]
    big = max(runs, key=lambda r: len(r["t"].strip()))
    odd = []
    k = float(np.hypot(yx, yy)) or 1.0
    if abs(xy) > 0.01 * k or abs(yx) > 0.01 * k:
        odd.append("girado")
    elif abs(np.hypot(xx, xy) / k - 1) > 0.03:
        odd.append("estirado")
    try:
        w = l.warp
        style = w.get(b"warpStyle") if w is not None else None
        if style is not None and bytes(getattr(style, "enum", b"warpNone")) != b"warpNone":
            odd.append("deformado")
    except Exception:
        pass
    if len({r["font"] for r in runs}) > 1:
        odd.append("con varias fuentes")
    for r in runs:
        r["size"] *= k
        if r["caps"] in ("ALL_CAPS",):
            r["t"] = r["t"].upper() if len(r["t"].upper()) == len(r["t"]) else r["t"]
    return {"text": "".join(r["t"] for r in runs), "size": big["size"] if big["size"] else 12.0, "color": big["color"],
            "font": big["font"], "align": align, "runs": runs, "box": node.box, "odd": odd}


def match_font(ps: str, installed) -> tuple[str, bool, bool] | None:
    """(familia, negrita, cursiva) instalada para un nombre PostScript («Montserrat-BoldItalic», «ArialMT»), o None.
    `installed`: nombres visibles, con el estilo detrás («Arial Bold»)."""
    def flat(s):
        return "".join(ch for ch in s.lower() if ch.isalnum())
    names = {flat(n): n for n in installed}
    fam, _, sty = ps.partition("-")
    tries = [ps, fam + sty]
    for a in ("PSMT", "PS", "MT", "Std", "Pro"):
        for f in (fam[:-len(a)] if fam.endswith(a) else fam,):
            for s in (sty[:-len(a)] if sty.endswith(a) else sty,):
                tries.append(f + s)
    low = sty.lower()
    bold = "bold" in low and "semi" not in low and "demi" not in low
    ital = "italic" in low or "oblique" in low
    for t in tries:
        t = flat(t)
        for cand in (t, t.removesuffix("regular"), t.removesuffix("roman")):
            if cand in names:
                n = names[cand]
                for tail, b, i in ((" Bold Italic", 1, 1), (" Bold", 1, 0), (" Italic", 0, 1)):
                    if n.endswith(tail) and flat(n[:-len(tail)]) in names:
                        return n[:-len(tail)], bool(b), bool(i)
                return n, False, False
    f = flat(fam)
    if sty and f in names and (bold or ital or low in ("regular", "roman")):
        return names[f], bold, ital
    return None

"""FASHION · Diseño sobre las piezas (fase 2): capas de arte colocadas en milímetros sobre el patrón.

Una capa vive en una pieza del patrón (`piece`) y en sus coordenadas (mm, y hacia arriba, vista por fuera), así que
la misma capa se pinta en el lienzo 2D y, por el punto del patrón de cada vértice, sobre la prenda 3D. Nada se
rasteriza para siempre: el arte original se guarda como copia en `fashion/recursos/<sha>.<ext>` (con la ruta y la
fecha del original para avisar si cambió; nunca se actualiza solo) y las texturas se rehacen cuando hace falta.

capa = {"id", "type": "image"|"text", "name", "piece", "x", "y" (centro, mm), "w" (ancho, mm), "rot" (grados, en el
        sentido de las agujas del reloj tal como se ve), "flip_h", "opacity", "visible", "locked",
        image: "src", "orig", "orig_mtime", "sha", "crop" [l, t, r, b] en px del original (o None),
        text:  "text", "font", "bold", "italic", "color"}

Usa QtGui (QImage, QPainter) y QtSvg, pero ningún widget.
"""
from __future__ import annotations

import hashlib
import math
import os
import shutil
import time
import uuid

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPainterPathStroker, QPolygonF, QTransform

import fashion_pattern as P

IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".svg")
PPM_VIEW = 2.0          # px por mm de las texturas del visor (≈51 ppp)
PPM_DRAG = 1.0          # mientras se arrastra
MIN_DPI = 150           # por debajo, aviso de calidad de impresión

# piezas simétricas (duplicar en la otra)
MIRROR = {"sleeve_l": "sleeve_r", "sleeve_r": "sleeve_l", "cuff_l": "cuff_r", "cuff_r": "cuff_l",
          "hood_l": "hood_r", "hood_r": "hood_l"}


# ------------------------------------------------------------------ recursos

def resources_dir(cfg_dir: str) -> str:
    d = os.path.join(cfg_dir, "fashion", "recursos")
    os.makedirs(d, exist_ok=True)
    return d


def _sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def import_asset(cfg_dir: str, path: str) -> dict:
    """Copia el archivo a los recursos de FASHION (por contenido: dos iguales son uno) y devuelve los campos de la
    capa que lo enlazan: src, orig, orig_mtime, sha."""
    ext = os.path.splitext(path)[1].lower()
    if ext not in IMAGE_EXT:
        raise ValueError(f"Formato no admitido: {ext or 'sin extensión'}")
    sha = _sha(path)
    dst = os.path.join(resources_dir(cfg_dir), sha[:16] + ext)
    if not os.path.exists(dst):
        tmp = dst + ".tmp"
        shutil.copyfile(path, tmp)
        os.replace(tmp, dst)
    return {"src": dst, "orig": os.path.abspath(path), "orig_mtime": os.path.getmtime(path), "sha": sha}


def original_changed(layer: dict) -> bool:
    """True si el archivo original sigue ahí y ya no es el que se copió (se ofrece «Actualizar desde el original»)."""
    o = layer.get("orig")
    if layer.get("type") != "image" or not o or not os.path.exists(o):
        return False
    if abs(os.path.getmtime(o) - float(layer.get("orig_mtime", 0))) < 1e-6:
        return False
    return _sha(o) != layer.get("sha")


def original_missing(layer: dict) -> bool:
    return layer.get("type") == "image" and bool(layer.get("orig")) and not os.path.exists(layer["orig"])


# ------------------------------------------------------------------ imágenes de las capas

_IMG_CACHE: dict = {}


def _load_source(src: str, px_w: int | None = None) -> QImage:
    """Imagen del recurso; un SVG se rasteriza al ancho pedido (sigue siendo vectorial en el proyecto)."""
    if src.lower().endswith(".svg"):
        from PySide6.QtSvg import QSvgRenderer
        r = QSvgRenderer(src)
        if not r.isValid():
            return QImage()
        ds = r.defaultSize()
        w = max(16, int(px_w or max(ds.width(), 512)))
        h = max(16, int(round(w * ds.height() / max(ds.width(), 1))))
        img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        r.render(p)
        p.end()
        return img
    img = QImage(src)
    return img.convertToFormat(QImage.Format_ARGB32_Premultiplied) if not img.isNull() else img


def _text_path(layer: dict) -> QPainterPath:
    f = QFont(layer.get("font") or "Arial")
    f.setPixelSize(100)
    f.setBold(bool(layer.get("bold")))
    f.setItalic(bool(layer.get("italic")))
    path = QPainterPath()
    from PySide6.QtGui import QFontMetricsF
    fm = QFontMetricsF(f)
    lines = (layer.get("text") or " ").split("\n")
    widest = max(fm.horizontalAdvance(ln or " ") for ln in lines)
    y = 0.0
    for ln in lines:                                   # cada línea centrada respecto de la más ancha
        path.addText((widest - fm.horizontalAdvance(ln or " ")) / 2, y, f, ln or " ")
        y += 118
    return path


def source_size(layer: dict) -> tuple[float, float]:
    """Ancho y alto del contenido de la capa en px del original (tras recortar) o, en un texto, de su trazado."""
    if layer["type"] == "text":
        r = _text_path(layer).boundingRect()
        return max(r.width(), 1.0), max(r.height(), 1.0)
    c = layer.get("crop")
    if c:
        return float(c[2] - c[0]), float(c[3] - c[1])
    key = ("size", layer["src"])
    if key not in _IMG_CACHE:
        img = _load_source(layer["src"])
        _IMG_CACHE[key] = (img.width() or 1, img.height() or 1) if not img.isNull() else (1, 1)
    w, h = _IMG_CACHE[key]
    return float(w), float(h)


def height_mm(layer: dict) -> float:
    w, h = source_size(layer)
    return layer["w"] * h / w


def layer_image(layer: dict, px_w: int) -> QImage:
    """Contenido de la capa (recortado) a unos `px_w` px de ancho; en caché por recurso, recorte y tamaño."""
    px_w = int(max(8, min(px_w, 6000)))
    if layer["type"] == "text":
        key = ("text", layer.get("text"), layer.get("font"), layer.get("bold"), layer.get("italic"),
               layer.get("color"), px_w)
    else:
        key = ("img", layer["src"], tuple(layer.get("crop") or ()), px_w if layer["src"].lower().endswith(".svg")
               else 0)
    img = _IMG_CACHE.get(key)
    if img is not None:
        return img
    if layer["type"] == "text":
        path = _text_path(layer)
        r = path.boundingRect()
        s = px_w / max(r.width(), 1.0)
        img = QImage(px_w, max(1, int(math.ceil(r.height() * s))), QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(s, s)
        p.translate(-r.x(), -r.y())
        p.fillPath(path, QColor(layer.get("color") or "#111111"))
        p.end()
    else:
        full_w = None
        if layer["src"].lower().endswith(".svg"):
            c = layer.get("crop")
            sw = source_size(dict(layer, crop=None))[0]
            full_w = int(px_w * sw / (c[2] - c[0])) if c else px_w
        img = _load_source(layer["src"], full_w)
        c = layer.get("crop")
        if c and not img.isNull():
            k = img.width() / source_size(dict(layer, crop=None))[0]
            img = img.copy(int(c[0] * k), int(c[1] * k), max(1, int((c[2] - c[0]) * k)), max(1, int((c[3] - c[1]) * k)))
    if len(_IMG_CACHE) > 80:
        _IMG_CACHE.clear()
    _IMG_CACHE[key] = img
    return img


def effective_dpi(layer: dict) -> float | None:
    """Resolución con que se imprimiría la capa a su tamaño (un SVG o un texto no tienen límite: None)."""
    if layer["type"] == "text" or layer["src"].lower().endswith(".svg"):
        return None
    return source_size(layer)[0] / (layer["w"] / 25.4)


# ------------------------------------------------------------------ geometría de una capa

def layer_matrix(layer: dict) -> np.ndarray:
    """Afín 3×3 de la capa: coordenadas normalizadas (u, v) ∈ [-0,5, 0,5] (v hacia abajo, como la imagen) → mm."""
    w, h = layer["w"], height_mm(layer)
    sx = -w if layer.get("flip_h") else w
    a = math.radians(layer.get("rot", 0.0))          # horario tal como se ve (y hacia arriba)
    c, s = math.cos(a), math.sin(a)
    R = np.array([[c, s, 0], [-s, c, 0], [0, 0, 1.0]])
    S = np.array([[sx, 0, 0], [0, -h, 0], [0, 0, 1.0]])
    T = np.array([[1, 0, layer["x"]], [0, 1, layer["y"]], [0, 0, 1.0]])
    return T @ R @ S


def corners(layer: dict) -> np.ndarray:
    """Las 4 esquinas en mm (arriba-izquierda, arriba-derecha, abajo-derecha, abajo-izquierda de la imagen)."""
    M = layer_matrix(layer)
    uv = np.array([[-0.5, -0.5, 1], [0.5, -0.5, 1], [0.5, 0.5, 1], [-0.5, 0.5, 1.0]])
    return (M @ uv.T).T[:, :2]


def to_local(layer: dict, pts) -> np.ndarray:
    """mm → (u, v) de la capa."""
    M = np.linalg.inv(layer_matrix(layer))
    p = np.asarray(pts, float).reshape(-1, 2)
    return (M @ np.c_[p, np.ones(len(p))].T).T[:, :2]


def hit(layer: dict, pt) -> bool:
    u, v = to_local(layer, [pt])[0]
    return abs(u) <= 0.5 and abs(v) <= 0.5


# ------------------------------------------------------------------ crear y editar

def new_layer(kind: str, piece: str, **kw) -> dict:
    d = {"id": uuid.uuid4().hex[:10], "type": kind, "name": kw.pop("name", "Imagen" if kind == "image" else "Texto"),
         "piece": piece, "x": 0.0, "y": 0.0, "w": 200.0, "rot": 0.0, "flip_h": False, "opacity": 1.0,
         "visible": True, "locked": False, "created": time.time()}
    if kind == "text":
        d.update(text="Texto", font="Arial", bold=True, italic=False, color="#111111")
    d.update(kw)
    return d


def layers(g: dict) -> list:
    return g.setdefault("layers", [])


def find(g: dict, lid: str | None) -> dict | None:
    return next((L for L in layers(g) if L["id"] == lid), None)


def add_layer(g: dict, layer: dict) -> dict:
    layers(g).append(layer)
    return layer


def remove_layer(g: dict, lid: str) -> None:
    g["layers"] = [L for L in layers(g) if L["id"] != lid]


def move_layer(g: dict, lid: str, delta: int) -> None:
    ls = layers(g)
    i = next((k for k, L in enumerate(ls) if L["id"] == lid), None)
    if i is None:
        return
    j = max(0, min(len(ls) - 1, i + delta))
    ls.insert(j, ls.pop(i))


def duplicate(g: dict, lid: str, **changes) -> dict | None:
    L = find(g, lid)
    if L is None:
        return None
    d = dict(L, id=uuid.uuid4().hex[:10], name=L["name"] + " (copia)")
    d.update(changes)
    if d.get("crop") is not None:
        d["crop"] = list(d["crop"])
    ls = layers(g)
    ls.insert(ls.index(L) + 1, d)
    return d


def trim(layer: dict) -> bool:
    """Recorta los bordes transparentes (sin tocar el archivo: solo `crop`), manteniendo el arte en su sitio."""
    if layer["type"] != "image":
        return False
    full = dict(layer, crop=None)
    img = layer_image(full, int(min(source_size(full)[0], 4000)))
    if img.isNull() or not img.hasAlphaChannel():
        return False
    a = img.convertToFormat(QImage.Format_RGBA8888)
    arr = np.frombuffer(a.constBits(), np.uint8).reshape(a.height(), a.bytesPerLine() // 4, 4)[:, :a.width(), 3]
    ys, xs = np.nonzero(arr > 8)
    if not len(xs):
        return False
    k = source_size(full)[0] / img.width()
    new = [float(xs.min() * k), float(ys.min() * k), float((xs.max() + 1) * k), float((ys.max() + 1) * k)]
    old = layer.get("crop") or [0.0, 0.0, *source_size(full)]
    if all(abs(a_ - b_) < 0.5 for a_, b_ in zip(new, old)):
        return False
    new = [max(new[0], old[0]), max(new[1], old[1]), min(new[2], old[2]), min(new[3], old[3])]
    ow, oh = old[2] - old[0], old[3] - old[1]
    # centro del recorte nuevo en (u, v) del viejo → mm
    cu = ((new[0] + new[2]) / 2 - old[0]) / ow - 0.5
    cv = ((new[1] + new[3]) / 2 - old[1]) / oh - 0.5
    cx, cy = (layer_matrix(layer) @ np.array([cu, cv, 1.0]))[:2]
    layer["w"] = layer["w"] * (new[2] - new[0]) / ow
    layer["crop"] = new
    layer["x"], layer["y"] = float(cx), float(cy)
    return True


def update_from_original(cfg_dir: str, layer: dict) -> None:
    """Vuelve a copiar el original (lo pide quien diseña): mismo sitio, mismo ancho, sin recorte."""
    layer.update(import_asset(cfg_dir, layer["orig"]))
    layer["crop"] = None


# ------------------------------------------------------------------ colocación

def _piece(pieces, pid):
    return next((p for p in pieces if p["id"] == pid), None)


def _neck_y(p) -> float:
    try:
        e = np.asarray(P.edge(p, "neck"), float)
        return float(e[:, 1].min())
    except (KeyError, ValueError):
        return float(np.asarray(P.outline(p))[:, 1].max())


def placements(pieces: list) -> list[tuple[str, str]]:
    """[(id, nombre)] de las posiciones que tienen sentido en esta prenda."""
    ids = {p["id"] for p in pieces}
    out = []
    if "front" in ids:
        out += [("chest", "Centro del pecho"), ("logo_l", "Logo en el pecho (izquierdo)"),
                ("logo_r", "Logo en el pecho (derecho)"), ("front_full", "Frente completo"),
                ("front_low", "Bajo del frente")]
    if "back" in ids:
        out += [("nape", "Nuca"), ("back_center", "Centro de la espalda"), ("back_full", "Espalda completa")]
    if "sleeve_l" in ids:
        out += [("sleeve_l", "Manga izquierda"), ("sleeve_r", "Manga derecha")]
    if "hood_l" in ids:
        out += [("hood_l", "Capucha (lado izquierdo)"), ("hood_r", "Capucha (lado derecho)")]
    if "pocket" in ids:
        out += [("pocket", "Bolsillo")]
    return out


def place(layer: dict, where: str, pieces: list) -> bool:
    """Coloca la capa en una posición de impresión habitual (tamaños de la industria, ajustados a la talla)."""
    piece = {"chest": "front", "logo_l": "front", "logo_r": "front", "front_full": "front", "front_low": "front",
             "nape": "back", "back_center": "back", "back_full": "back"}.get(where, where)
    p = _piece(pieces, piece)
    if p is None:
        return False
    o = np.asarray(P.outline(p), float)
    lo, hi = o.min(axis=0), o.max(axis=0)
    bw = hi[0] - lo[0]
    aspect = height_mm(dict(layer, w=1.0))
    top = None
    x = float((lo[0] + hi[0]) / 2)
    if piece in ("front", "back"):
        ny = _neck_y(p)
        if where == "chest":
            w, top = min(280.0, 0.62 * bw), ny - 75.0
        elif where in ("logo_l", "logo_r"):
            w, top = min(95.0, 0.22 * bw), ny - 70.0
            x = (0.25 if where == "logo_l" else -0.25) * bw
        elif where == "front_full":
            w, top = 0.8 * bw, ny - 55.0
        elif where == "front_low":
            w = min(240.0, 0.55 * bw)
            top = lo[1] + 90.0 + w * aspect
        elif where == "nape":
            w, top = min(80.0, 0.2 * bw), ny - 35.0
        elif where == "back_center":
            w, top = min(300.0, 0.66 * bw), ny - 95.0
        else:
            w, top = 0.8 * bw, ny - 70.0
        # que no se salga por abajo
        h = w * aspect
        if top - h < lo[1] + 25:
            w = max(20.0, (top - lo[1] - 25) / max(aspect, 1e-6))
            h = w * aspect
        y = top - h / 2
    elif p["draft"] == "sleeve":
        w = min(90.0, 0.42 * bw)
        y = lo[1] + 0.62 * (hi[1] - lo[1]) if (hi[1] - lo[1]) < 330 else lo[1] + 0.78 * (hi[1] - lo[1])
        x = 0.0
    else:
        w = 0.55 * bw
        y = float((lo[1] + hi[1]) / 2)
    layer.update(piece=piece, x=float(x), y=float(y), w=float(w), rot=0.0)
    return True


def copy_to_back(g: dict, lid: str, pieces: list) -> dict | None:
    """Copia la capa del delantero a la espalda: misma distancia al escote y mismo lado del cuerpo."""
    L = find(g, lid)
    if L is None or L["piece"] != "front" or _piece(pieces, "back") is None:
        return None
    dy = _neck_y(_piece(pieces, "front")) - L["y"]
    return duplicate(g, lid, piece="back", x=-L["x"], y=_neck_y(_piece(pieces, "back")) - dy,
                     name=L["name"] + " (espalda)")


def mirror_to_twin(g: dict, lid: str) -> dict | None:
    """Duplica la capa en la pieza simétrica (la otra manga, el otro lado de la capucha…)."""
    L = find(g, lid)
    if L is None or L["piece"] not in MIRROR:
        return None
    return duplicate(g, lid, piece=MIRROR[L["piece"]], x=-L["x"], rot=-L.get("rot", 0.0),
                     name=L["name"] + " (simétrica)")


# ------------------------------------------------------------------ texturas por pieza

def piece_rect(piece: dict, margin: float = 4.0) -> tuple[float, float, float, float]:
    o = np.asarray(P.outline(piece), float)
    lo, hi = o.min(axis=0) - margin, o.max(axis=0) + margin
    return float(lo[0]), float(lo[1]), float(hi[0]), float(hi[1])


def _qtransform(M: np.ndarray) -> QTransform:
    return QTransform(M[0, 0], M[1, 0], M[0, 1], M[1, 1], M[0, 2], M[1, 2])


def paint_layers(p: QPainter, ls: list, to_device: np.ndarray, ppm: float, skip: str | None = None) -> None:
    """Pinta las capas con `to_device` (3×3: mm → píxel). `ppm` = px por mm (resolución a la que rasterizar)."""
    for L in ls:
        if not L.get("visible", True) or L["id"] == skip:
            continue
        px_w = int(L["w"] * ppm * 1.25) + 2
        img = layer_image(L, px_w)
        if img.isNull():
            continue
        # imagen (px) → (u, v) → mm → dispositivo
        Ni = np.array([[1.0 / img.width(), 0, -0.5], [0, 1.0 / img.height(), -0.5], [0, 0, 1.0]])
        p.save()
        p.setTransform(_qtransform(to_device @ layer_matrix(L) @ Ni))
        p.setOpacity(float(L.get("opacity", 1.0)))
        p.drawImage(0, 0, img)
        p.restore()


def render_piece(piece: dict, ls: list, ppm: float = PPM_VIEW) -> tuple[QImage, tuple] | None:
    """Textura del arte de una pieza (RGBA, recortada a su contorno) y su rectángulo en mm (x0, y0, x1, y1).
    Fila 0 de la imagen = y1 (arriba del patrón). None si la pieza no tiene capas visibles."""
    mine = [L for L in ls if L["piece"] == piece["id"] and L.get("visible", True)]
    if not mine:
        return None
    x0, y0, x1, y1 = piece_rect(piece)
    W = max(4, int(math.ceil((x1 - x0) * ppm)))
    H = max(4, int(math.ceil((y1 - y0) * ppm)))
    img = QImage(W, H, QImage.Format_RGBA8888_Premultiplied)
    img.fill(Qt.transparent)
    D = np.array([[ppm, 0, -x0 * ppm], [0, -ppm, y1 * ppm], [0, 0, 1.0]])
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    o = np.asarray(P.outline(piece), float)
    dev = (D @ np.c_[o, np.ones(len(o))].T).T[:, :2]
    clip = QPainterPath()
    clip.addPolygon(QPolygonF([QPointF(float(a), float(b)) for a, b in dev]))
    clip.closeSubpath()
    # el arte llega hasta el borde de corte (un poco más: el margen de costura queda dentro)
    p.setClipPath(_expand(clip, 2.0 * ppm))
    paint_layers(p, mine, D, ppm)
    p.end()
    return img, (x0, y0, x1, y1)


def _expand(path: QPainterPath, width: float) -> QPainterPath:
    st = QPainterPathStroker()
    st.setWidth(width * 2)
    return path.united(st.createStroke(path))


def art_textures(g: dict, pieces: list, ppm: float = PPM_VIEW, only: set | None = None) -> dict:
    """{pieza: (QImage, rect)} de las piezas con arte (`only` = solo esas)."""
    ls = layers(g)
    out = {}
    for p in pieces:
        if only is not None and p["id"] not in only:
            continue
        r = render_piece(p, ls, ppm)
        out[p["id"]] = r
    return out


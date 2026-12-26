"""FASHION · Diseño sobre las piezas (fase 2): capas de arte colocadas en milímetros sobre el patrón.

Una capa vive en una pieza del patrón (`piece`) y en sus coordenadas (mm, y hacia arriba, vista por fuera), así que
la misma capa se pinta en el lienzo 2D y, por el punto del patrón de cada vértice, sobre la prenda 3D. Nada se
rasteriza para siempre: el arte original se guarda como copia en `fashion/recursos/<sha>.<ext>` (con la ruta y la
fecha del original para avisar si cambió; nunca se actualiza solo) y las texturas se rehacen cuando hace falta.

capa = {"id", "type", "name", "piece", "x", "y" (centro, mm), "w" (ancho, mm), "rot" (grados, en el
        sentido de las agujas del reloj tal como se ve), "flip_h", "opacity", "visible", "locked", y según el tipo:
        image:   "src", "orig", "orig_mtime", "sha", "crop" [l, t, r, b] en px del original (o None)
        text:    "text", "font", "bold", "italic", "color", "arc" (grados: + arco hacia arriba), "outline",
                 "outline_w", "outline2", "outline2_w" (contornos, en % del tamaño de la letra)
        shape:   "shape" (SHAPES), "h", "color", "color2", "grad" none/linear/radial, "grad_angle"
        stripes: "h", "colors" [...], "count", "gap" (parte transparente de cada franja)
        pattern: "pattern" (PATTERNS), "h", "color", "color2" ("" = se ve la tela), "scale" (mm)
        trim:    ribete o cenefa a lo largo de un borde de la pieza: "edge", "offset" (mm desde el borde),
                 "width" (mm), "motif" (TRIM_MOTIFS), "color", "color2"; no se mueve ni se escala con asas}

Las formas, rayas, texturas y ribetes son vectoriales: se pintan con su geometría en mm a la resolución que toque,
recortados al contorno de la pieza como el resto del arte.

Usa QtGui (QImage, QPainter) y QtSvg, pero ningún widget.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import time
import uuid

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPainterPathStroker, QPolygonF, QTransform

import fashion_pattern as P

IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".svg")
DROP_EXT = IMAGE_EXT + (".json", ".pfvector")    # lo que se suelta en el patrón: imágenes, diseños de Graphics y dibujos de Vector
PPM_VIEW = 2.0          # px por mm de las texturas del visor (≈51 ppp)
PPM_DRAG = 1.0          # mientras se arrastra
MIN_DPI = 150           # por debajo, aviso de calidad de impresión

VECTOR_KINDS = ("shape", "stripes", "pattern")      # con alto propio "h"
SHAPES = [("rect", "Rectángulo"), ("round", "Rectángulo redondeado"), ("ellipse", "Elipse"), ("chevron", "Franja en V"),
          ("diamond", "Rombo"), ("triangle", "Triángulo"), ("star", "Estrella")]
PATTERNS = [("dots", "Lunares"), ("halftone", "Semitono degradado"), ("checks", "Cuadros"), ("hex", "Panal"),
            ("camo", "Camuflaje"), ("waves", "Ondas")]
TRIM_MOTIFS = [("solid", "Ribete liso"), ("double", "Doble línea"), ("triple", "Tres franjas"), ("waves", "Olas"),
               ("zigzag", "Zigzag"), ("dots", "Puntos"), ("checks", "Damero")]
EDGE_NAMES = {"hem": "Bajo", "neck": "Escote", "armhole_l": "Sisa izquierda", "armhole_r": "Sisa derecha",
              "cap": "Copa de la manga", "top": "Borde de arriba", "bottom": "Borde de abajo", "face": "Borde de la cara",
              "seam": "Costura central", "side_l": "Costado izquierdo", "side_r": "Costado derecho",
              "shoulder_l": "Hombro izquierdo", "shoulder_r": "Hombro derecho"}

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
    dst = os.path.join(resources_dir(cfg_dir), sha[:16] + (UPRIGHT if _turned(path) else "") + ext)
    if not readable(dst) or (ext != ".svg" and os.path.getsize(dst) != os.path.getsize(path)):   # no está o se dañó
        forget_image(dst)
        tmp = dst + ".tmp"
        if ext == ".svg":
            # un SVG de fuera (soltado, «Imagen…», Library) se guarda saneado: sin scripts, entidades, enlaces
            # externos ni imágenes incrustadas (ai_core.vectorize.sanitize, la lista blanca de todo PhootFlow)
            from ai_core.vectorize.sanitize import sanitize
            with open(path, "rb") as f:
                clean = sanitize(f.read(), optimize=False).svg     # SvgRejected es un ValueError
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(clean)
        else:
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
    if layer.get("drawing"):
        import graphics_vector_link as GVL
        return GVL.vector_sig(o, int(layer["drawing"].get("board", 0))) not in ("", layer.get("sha"))
    if layer.get("design"):
        try:
            dz = layer["design"]
            return design_sig(o, int(dz.get("page", 0)), bool(dz.get("keep_bg"))) != layer.get("sha")
        except (OSError, ValueError, KeyError, TypeError):
            return False
    return _sha(o) != layer.get("sha")


def original_missing(layer: dict) -> bool:
    return layer.get("type") == "image" and bool(layer.get("orig")) and not os.path.exists(layer["orig"])


# ------------------------------------------------------------------ recursos que faltan o están dañados

def readable(src: str) -> bool:
    """El recurso está y se puede abrir (sin leerlo entero)."""
    if not src or not os.path.isfile(src):
        return False
    if src.lower().endswith(".svg"):
        from PySide6.QtSvg import QSvgRenderer
        return QSvgRenderer(src).isValid()
    return _reader(src).size().isValid()


def art_missing(layer: dict) -> bool:
    """La copia que usa el proyecto falta o está dañada: ese arte no se ve ni se imprime."""
    return layer.get("type") == "image" and not readable(layer.get("src", ""))


def missing_art(g: dict) -> list[str]:
    """Nombres de las capas visibles de la prenda cuya imagen falta."""
    return [L.get("name", "Imagen") for L in layers(g) if L.get("visible", True) and art_missing(L)]


def changed_art(g: dict) -> list[str]:
    """Nombres de las capas visibles cuyo original (diseño de Graphics, dibujo de Vector, imagen) ha cambiado."""
    return [L.get("name", "Imagen") for L in layers(g) if L.get("visible", True) and original_changed(L)]


def repair(cfg_dir: str, layer: dict) -> bool:
    """Vuelve a encontrar la imagen de una capa: en los recursos de este equipo (proyecto traído de otro) o desde su
    original, solo si no ha cambiado. True si se ha arreglado. Nunca cambia lo que se ve por otra cosa."""
    if not art_missing(layer):
        return False
    here = os.path.join(resources_dir(cfg_dir), re.split(r"[\\/]", layer.get("src", ""))[-1])
    if readable(here):
        layer["src"] = here
        return True
    if not layer.get("orig") or not os.path.exists(layer["orig"]):
        return False
    keep = {k: layer.get(k) for k in ("crop", "sha")}
    fresh = dict(layer)
    try:
        update_from_original(cfg_dir, fresh)
    except (OSError, ValueError, KeyError, TypeError):
        return False
    if fresh.get("sha") != keep["sha"]:
        return False                            # el original ya es otro: lo decide quien diseña («Actualizar»)
    layer.update(fresh, crop=keep["crop"])
    return True


def repair_project(cfg_dir: str, doc: dict) -> list[str]:
    """Arregla lo que se pueda de todo el proyecto; devuelve «capa (prenda)» de lo que sigue faltando."""
    out = []
    for g in doc.get("garments", []):
        for L in g.get("layers", []):
            if art_missing(L) and not repair(cfg_dir, L):
                out.append(f"«{L.get('name', 'Imagen')}» ({g.get('name', 'prenda')})")
    return out


# ------------------------------------------------------------------ diseños de Graphics como arte enlazado
# Una página de un diseño de Graphics (.json de `diseños`) entra como capa de imagen en los recursos: **SVG** si la
# página es todo vector (`design_is_vector`: formas, vectorizados y textos sin efecto de texto ni degradado, que se
# pasan a contornos; así DTF y la ficha técnica la escriben como vectores) y si no, PNG transparente a `DESIGN_DPI`.
# Queda enlazada al diseño (`orig` = el .json, `sha` = la huella de lo que se ve de esa página, `design` = {page, dpi,
# w_mm, keep_bg, format}). El fondo de la página no se estampa salvo `keep_bg` (un logo sobre fondo blanco en
# Graphics no debe dejar un recuadro blanco en la camiseta). Guardar el diseño sin cambiar la página (otra página
# activa, la fecha) no cuenta como cambio. «Actualizar» lo vuelve a pintar (`update_from_original`).
DESIGN_DPI = 300
DESIGN_MAX_PX = 8000     # lado largo como mucho (un cartel A1 a 300 ppp serían 9900 px)
_DESIGN_KEYS = ("w", "h", "unit", "dpi", "bg", "elements")
_VECTOR_ELS = ("shape", "vector", "text")


def _visible(v: dict) -> list:
    return [e for e in v.get("elements", []) if not e.get("hidden") and not e.get("guide")]


def design_is_vector(v: dict) -> bool:
    """La página (un diseño de una página, `G.page_views`) se puede escribir como SVG sin perder nada: solo formas,
    vectorizados y textos sin efecto de texto ni degradado (los efectos pueden desenfocar: van en PNG)."""
    import graphics_engine as G
    els = _visible(v)
    return bool(els) and all(e.get("type") in _VECTOR_ELS and not (e["type"] == "text" and G._textfx_active(e))
                             for e in els)


def _write_design_svg(G, v: dict, dst: str) -> None:
    """La página como SVG con los textos en contornos (no depende de las fuentes del equipo que la abra), saneado
    con la lista blanca de PhootFlow como cualquier SVG que entra en los recursos."""
    from ai_core.vectorize.sanitize import sanitize
    flat = dict(v, elements=[G.outline_text_el(e) if e["type"] == "text" else e for e in _visible(v)])
    tmp = dst + ".tmp.svg"
    G.export_svg(flat, tmp, G.ImageCache())
    try:
        with open(tmp, "rb") as f:
            clean = sanitize(f.read(), optimize=False).svg
    finally:
        os.remove(tmp)
    # Qt escribe el ancho y el alto en mm redondeados: con los de la página la proporción es exacta
    w, h = f'{float(v["w"]):g}', f'{float(v["h"]):g}'
    clean = re.sub(r"<svg\b[^>]*>", lambda m: re.sub(r'\bheight="[^"]*"', f'height="{h}"',
                                                     re.sub(r'\bwidth="[^"]*"', f'width="{w}"', m.group(0))),
                   clean, count=1)
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(clean)
    os.replace(tmp, dst)


def is_design_file(path: str) -> bool:
    return path.lower().endswith(".json")


def _design_page(path: str, page: int | None, keep_bg: bool = False):
    import graphics_engine as G
    d = G.load(path)
    views = G.page_views(d)
    i = min(max(int(d.get("page", 0) if page is None else page), 0), len(views) - 1)   # None = la que estaba a la vista
    v = views[i] if keep_bg else dict(views[i], bg="#FFFFFF00")
    return G, v, i


def _page_sig(v: dict) -> str:
    blob = json.dumps({k: v.get(k) for k in _DESIGN_KEYS}, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def design_sig(path: str, page: int = 0, keep_bg: bool = False) -> str:
    """Huella de lo que se ve en esa página del diseño (tamaño, elementos y el fondo si se estampa)."""
    return _page_sig(_design_page(path, page, keep_bg)[1])


def design_name(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as f:
            return str(json.load(f).get("name") or "").strip() or os.path.splitext(os.path.basename(path))[0]
    except (OSError, ValueError, AttributeError):
        return os.path.splitext(os.path.basename(path))[0]


def import_design(cfg_dir: str, path: str, page: int | None = None, dpi: int = DESIGN_DPI,
                  keep_bg: bool = False, vector: bool = True) -> dict:
    """Escribe la página del diseño de Graphics en los recursos (SVG si es todo vector y `vector`; si no, PNG a `dpi`,
    transparente si el fondo lo es) y devuelve los campos de la capa que lo enlazan: src, orig, orig_mtime, sha (de
    la página) y design. ValueError si no es un diseño de PhootFlow."""
    G, v, i = _design_page(path, page, keep_bg)
    sig = _page_sig(v)
    src_dpi = float(v.get("dpi") or (G.PRINT_DPI if v.get("unit") == "mm" else G.SCREEN_DPI))
    w_mm = float(G.design_width_mm(v))
    scale = float(dpi) / src_dpi
    scale = min(scale, DESIGN_MAX_PX / max(float(v["w"]), float(v["h"]), 1.0))
    if vector and design_is_vector(v):
        dst = os.path.join(resources_dir(cfg_dir), f"design_{sig[:16]}.svg")   # misma página = mismo archivo
        if not readable(dst):
            forget_image(dst)
            _write_design_svg(G, v, dst)
        fmt = "svg"
    else:
        dst = os.path.join(resources_dir(cfg_dir), f"design_{sig[:16]}_{int(dpi)}.png")
        fmt = "png"
    if not readable(dst):
        forget_image(dst)
        img = G.render_image(v, G.ImageCache(), scale)
        if img.isNull():
            raise ValueError("no se pudo pintar el diseño")
        tmp = dst + ".tmp.png"
        if not img.save(tmp, "PNG"):
            raise OSError("no se pudo guardar la imagen del diseño")
        os.replace(tmp, dst)
    return {"src": dst, "orig": os.path.abspath(path), "orig_mtime": os.path.getmtime(path), "sha": sig,
            "design": {"page": i, "dpi": int(dpi), "w_mm": round(w_mm, 2), "keep_bg": bool(keep_bg), "format": fmt}}


# ------------------------------------------------------------------ dibujos de VECTOR como arte enlazado
# La mesa de un .pfvector, sin su fondo, igual que un diseño de Graphics: SVG saneado (textos en contornos) o, si
# lleva pintura, fotos, efectos, máscaras o fusión, PNG transparente. `orig` = el .pfvector, `sha` = la huella de lo que
# se ve de la mesa y `drawing` = {board, w_mm, format}.

def is_drawing_file(path: str) -> bool:
    return path.lower().endswith(".pfvector")


def import_drawing(cfg_dir: str, path: str, board: int = 0) -> dict:
    """Escribe la mesa en los recursos y devuelve los campos de la capa que la enlazan. ValueError si no se puede leer."""
    import graphics_vector_link as GVL
    import vector_model as VM
    import vector_pdf as VPDF
    try:
        doc = VM.load(path)
        ab = GVL._board(doc, board)
        svg = GVL._svg(doc, board, path)
    except OSError:
        raise
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"no se pudo abrir el dibujo ({e})") from e
    shown = [n for lay in VM.layers(doc) if lay.get("visible", True) for n, _, _ in VM.walk(lay)
             if n.get("type") != "group" and n.get("visible", True)]
    if not shown:
        raise ValueError("el dibujo está vacío")
    sig = hashlib.sha256(svg.encode("utf-8")).hexdigest()
    base = os.path.join(resources_dir(cfg_dir), f"drawing_{sig[:16]}")
    plain = not VPDF.has_raster(doc) and not any(n.get("clip") for lay in VM.layers(doc) for n, _, _ in VM.walk(lay))
    dst = base + (".svg" if plain else ".png")
    if not readable(dst):
        forget_image(dst)
        tmp = base + (".tmp.svg" if plain else ".tmp.png")
        if plain:
            from ai_core.vectorize.sanitize import sanitize
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(sanitize(svg.encode("utf-8"), optimize=False).svg)
        else:
            import vector_render as VR
            scale = min(DESIGN_DPI / 96, DESIGN_MAX_PX / max(float(ab["w"]), float(ab["h"]), 1.0))
            if not VR.render_image(doc, board, scale, transparent=True).save(tmp, "PNG"):
                raise OSError("no se pudo guardar la imagen del dibujo")
        os.replace(tmp, dst)
    return {"src": dst, "orig": os.path.abspath(path), "orig_mtime": os.path.getmtime(path), "sha": sig,
            "drawing": {"board": int(board), "w_mm": round(float(ab["w"]) * 25.4 / 96, 2), "format": "svg" if plain else "png"}}


# ------------------------------------------------------------------ imágenes de las capas

_IMG_CACHE: dict = {}                     # clave → QImage o tamaño, de lo menos a lo más usado
CACHE_BYTES = 500 * 2 ** 20               # lo que ocupan como mucho las imágenes guardadas (y al menos una)
MAX_IMAGE_MB = 2048                       # una imagen abierta (Qt rechaza por defecto las de más de 64 MP)
UPRIGHT = "_v"                            # recurso con la foto girada en los EXIF: se lee derecha


def _reader(src: str):
    from PySide6.QtGui import QImageReader
    if 0 < QImageReader.allocationLimit() < MAX_IMAGE_MB:
        QImageReader.setAllocationLimit(MAX_IMAGE_MB)
    r = QImageReader(src)
    r.setAutoTransform(os.path.splitext(src)[0].endswith(UPRIGHT))
    return r


def _turned(path: str) -> bool:
    """La foto lleva un giro en los EXIF (móvil en vertical)."""
    from PySide6.QtGui import QImageIOHandler
    if path.lower().endswith(".svg"):
        return False
    return _reader(path).transformation() != QImageIOHandler.TransformationNone


def forget_image(src: str) -> None:
    for k in [k for k in list(_IMG_CACHE) if len(k) > 1 and k[1] == src]:
        _IMG_CACHE.pop(k, None)


def _remember(key, img: QImage) -> None:
    if img.isNull():
        return                                  # si falta ahora, se vuelve a mirar la próxima vez
    _IMG_CACHE[key] = img
    total = sum(v.sizeInBytes() for v in _IMG_CACHE.values() if isinstance(v, QImage))
    for k in list(_IMG_CACHE):
        if total <= CACHE_BYTES or k == key:
            break
        if isinstance(_IMG_CACHE[k], QImage):
            total -= _IMG_CACHE.pop(k).sizeInBytes()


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
    from PySide6.QtCore import QSize
    from PySide6.QtGui import QImageIOHandler
    r = _reader(src)
    size = r.size()
    if px_w and size.isValid():                 # reducida a la mitad, un cuarto…: ocupa menos y se ve sin dientes
        turned = r.autoTransform() and bool(r.transformation() & QImageIOHandler.TransformationRotate90)
        full = size.height() if turned else size.width()
        n = 1
        while full / (n * 2) >= px_w:
            n *= 2
        if n > 1:
            r.setScaledSize(QSize(max(1, round(size.width() / n)), max(1, round(size.height() / n))))
    img = r.read()
    return img.convertToFormat(QImage.Format_ARGB32_Premultiplied) if not img.isNull() else img


def _font(layer: dict) -> QFont:
    f = QFont(layer.get("font") or "Arial")
    f.setPixelSize(100)
    f.setBold(bool(layer.get("bold")))
    f.setItalic(bool(layer.get("italic")))
    return f


def _text_path(layer: dict) -> QPainterPath:
    """Trazado del texto a 100 px de letra; con `arc` cada letra se coloca sobre un arco (estilo universitario)."""
    from PySide6.QtGui import QFontMetricsF
    f = _font(layer)
    fm = QFontMetricsF(f)
    lines = (layer.get("text") or " ").split("\n")
    arc = float(layer.get("arc") or 0.0)
    path = QPainterPath()
    if abs(arc) < 0.5:
        widest = max(fm.horizontalAdvance(ln or " ") for ln in lines)
        y = 0.0
        for ln in lines:                               # cada línea centrada respecto de la más ancha
            path.addText((widest - fm.horizontalAdvance(ln or " ")) / 2, y, f, ln or " ")
            y += 118
        return path
    # arco: la línea más ancha abarca `arc` grados; todas comparten el centro y bajan 118 px de radio por línea
    widest = max(fm.horizontalAdvance(ln or " ") for ln in lines)
    R = widest / math.radians(abs(arc))
    up = 1.0 if arc > 0 else -1.0
    for k, ln in enumerate(lines):
        ln = ln or " "
        r = R - up * 118 * k if up > 0 else R + 118 * k
        r = max(r, 60.0)
        total = fm.horizontalAdvance(ln)
        pos = -total / 2
        for ch in ln:
            adv = fm.horizontalAdvance(ch)
            ang = (pos + adv / 2) / r                   # radianes desde lo alto del arco
            g = QPainterPath()
            g.addText(-adv / 2, 0, f, ch)
            t = QTransform()
            if up > 0:                                 # centro debajo: las letras miran hacia fuera
                t.translate(r * math.sin(ang), -r * math.cos(ang) + R)
                t.rotateRadians(ang)
            else:                                      # centro encima: sonrisa
                t.translate(r * math.sin(ang), r * math.cos(ang) - R)
                t.rotateRadians(-ang)
            path.addPath(t.map(g))
            pos += adv
    return path


def _outlines(layer: dict) -> list[tuple[str, float]]:
    """[(color, grosor en px a 100 px de letra)] de fuera adentro; el de fuera abraza al de dentro."""
    out = []
    w1 = float(layer.get("outline_w") or 0.0) if layer.get("outline") else 0.0
    w2 = float(layer.get("outline2_w") or 0.0) if layer.get("outline2") else 0.0
    if w2 > 0:
        out.append((layer["outline2"], 2 * (w1 + w2)))
    if w1 > 0:
        out.append((layer["outline"], 2 * w1))
    return out


def _text_bounds(layer: dict):
    r = _text_path(layer).boundingRect()
    pad = max([w for _, w in _outlines(layer)] or [0.0]) / 2
    return r.adjusted(-pad, -pad, pad, pad)


def source_size(layer: dict) -> tuple[float, float]:
    """Ancho y alto del contenido de la capa en px del original (tras recortar) o, en un texto, de su trazado."""
    if layer["type"] == "text":
        r = _text_bounds(layer)
        return max(r.width(), 1.0), max(r.height(), 1.0)
    if layer["type"] in VECTOR_KINDS:
        return max(float(layer["w"]), 0.1), max(float(layer.get("h", layer["w"])), 0.1)
    if layer["type"] == "trim":
        return max(float(layer.get("width", 10.0)), 0.1), max(float(layer.get("width", 10.0)), 0.1)
    c = layer.get("crop")
    if c:
        return float(c[2] - c[0]), float(c[3] - c[1])
    key = ("size", layer["src"])
    if key not in _IMG_CACHE:
        if layer["src"].lower().endswith(".svg"):
            img = _load_source(layer["src"])
            size = (img.width(), img.height())
        else:
            from PySide6.QtGui import QImageIOHandler
            r = _reader(layer["src"])
            size = (r.size().width(), r.size().height())
            if r.autoTransform() and r.transformation() & QImageIOHandler.TransformationRotate90:
                size = size[::-1]
        if size[0] <= 0 or size[1] <= 0:
            return 1.0, 1.0
        _IMG_CACHE[key] = size
    w, h = _IMG_CACHE[key]
    return float(w), float(h)


def height_mm(layer: dict) -> float:
    if layer["type"] in VECTOR_KINDS:
        return float(layer.get("h", layer["w"]))
    w, h = source_size(layer)
    return layer["w"] * h / w


def set_width(layer: dict, w: float) -> None:
    """Cambia el ancho manteniendo la proporción (las formas escalan también su alto)."""
    w = float(max(1.0, w))
    if layer["type"] in VECTOR_KINDS:
        layer["h"] = float(layer.get("h", layer["w"])) * w / max(float(layer["w"]), 1e-6)
    layer["w"] = w


def movable(layer: dict) -> bool:
    """Se puede arrastrar, escalar y girar (los ribetes van pegados a su borde)."""
    return not layer.get("locked") and layer["type"] != "trim"


def snapshot_many(layers_: list) -> dict:
    """Estado de partida (pieza, x, y, w, h, rot) de varias capas, para mover, escalar o girar el conjunto."""
    return {L["id"]: {k: L.get(k) for k in ("piece", "x", "y", "w", "h", "rot")} for L in layers_}


def transform_many(layers_: list, start: dict, piece: str, center, dx: float = 0.0, dy: float = 0.0,
                   k: float = 1.0, dang: float = 0.0) -> None:
    """Mueve, escala y gira varias capas como un conjunto desde `start` (de `snapshot_many`).

    Las de `piece` giran y escalan alrededor de `center` (mm del patrón); las de otras piezas (otro sistema de
    coordenadas) solo se desplazan y escalan y giran en su sitio. El giro es en el sentido de las agujas del reloj,
    como `rot`. Las bloqueadas y los ribetes no se tocan."""
    a = math.radians(dang)
    c, s_ = math.cos(a), math.sin(a)
    cx, cy = float(center[0]), float(center[1])
    for L in layers_:
        st = start.get(L["id"])
        if st is None or not movable(L):
            continue
        x, y = float(st["x"]), float(st["y"])
        if st["piece"] == piece:
            vx, vy = (x - cx) * k, (y - cy) * k
            x, y = cx + vx * c + vy * s_, cy - vx * s_ + vy * c
        L["x"], L["y"] = x + dx, y + dy
        L["w"] = float(st["w"])
        if st.get("h") is not None:
            L["h"] = float(st["h"])
        if k != 1.0:
            set_width(L, float(st["w"]) * k)
        L["rot"] = (float(st.get("rot") or 0.0) + dang + 180.0) % 360.0 - 180.0


def layer_image(layer: dict, px_w: int) -> QImage:
    """Contenido de la capa (recortado) a unos `px_w` px de ancho; en caché por recurso, recorte y tamaño."""
    px_w = int(max(8, min(px_w, 6000)))
    if layer["type"] == "text":
        key = ("text", layer.get("text"), layer.get("font"), layer.get("bold"), layer.get("italic"),
               layer.get("color"), layer.get("arc"), layer.get("outline"), layer.get("outline_w"),
               layer.get("outline2"), layer.get("outline2_w"), px_w)
    else:
        c = layer.get("crop")
        full_w = px_w
        if c:                                      # el ancho de la imagen entera con que el recorte mide px_w
            full_w = int(math.ceil(px_w * source_size(dict(layer, crop=None))[0] / max(c[2] - c[0], 1e-6)))
        level = px_w
        if not layer["src"].lower().endswith(".svg"):
            level, w = 1, source_size(dict(layer, crop=None))[0]
            while w / (level * 2) >= full_w:
                level *= 2
        key = ("img", layer["src"], tuple(c or ()), level)
    img = _IMG_CACHE.pop(key, None)
    if img is not None:
        _IMG_CACHE[key] = img                      # la última usada, la última en irse
        return img
    if layer["type"] == "text":
        path = _text_path(layer)
        r = _text_bounds(layer)
        s = px_w / max(r.width(), 1.0)
        img = QImage(px_w, max(1, int(math.ceil(r.height() * s))), QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(s, s)
        p.translate(-r.x(), -r.y())
        for col, wd in _outlines(layer):               # contornos de fuera adentro, con esquinas redondas
            st = QPainterPathStroker()
            st.setWidth(wd)
            st.setJoinStyle(Qt.RoundJoin)
            st.setCapStyle(Qt.RoundCap)
            p.fillPath(st.createStroke(path).united(path), QColor(col))
        p.fillPath(path, QColor(layer.get("color") or "#111111"))
        p.end()
    else:
        img = _load_source(layer["src"], full_w)
        if c and not img.isNull():
            k = img.width() / source_size(dict(layer, crop=None))[0]
            img = img.copy(int(c[0] * k), int(c[1] * k), max(1, int((c[2] - c[0]) * k)), max(1, int((c[3] - c[1]) * k)))
    _remember(key, img)
    return img


def effective_dpi(layer: dict) -> float | None:
    """Resolución con que se imprimiría la capa a su tamaño (un SVG, un texto o una forma no tienen límite: None)."""
    if layer["type"] != "image" or layer["src"].lower().endswith(".svg"):
        return None
    if source_size(dict(layer, crop=None)) == (1.0, 1.0):       # falta la imagen: no hay resolución que decir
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


def local_matrix(layer: dict) -> np.ndarray:
    """Afín 3×3: mm locales de la capa (centro en 0, x a la derecha, y hacia abajo, sin escalar) → mm del patrón."""
    a = math.radians(layer.get("rot", 0.0))
    c, s = math.cos(a), math.sin(a)
    R = np.array([[c, s, 0], [-s, c, 0], [0, 0, 1.0]])
    S = np.array([[-1.0 if layer.get("flip_h") else 1.0, 0, 0], [0, -1.0, 0], [0, 0, 1.0]])
    T = np.array([[1, 0, layer["x"]], [0, 1, layer["y"]], [0, 0, 1.0]])
    return T @ R @ S


def corners(layer: dict, piece: dict | None = None) -> np.ndarray:
    """Las 4 esquinas en mm (arriba-izquierda, arriba-derecha, abajo-derecha, abajo-izquierda de la imagen).
    Un ribete da la caja de su franja (necesita la pieza)."""
    if layer["type"] == "trim":
        if piece is None:
            return np.zeros((4, 2))
        pts = np.concatenate(trim_bands(layer, piece)[0])
        lo, hi = pts.min(axis=0), pts.max(axis=0)
        return np.array([[lo[0], hi[1]], [hi[0], hi[1]], [hi[0], lo[1]], [lo[0], lo[1]]])
    M = layer_matrix(layer)
    uv = np.array([[-0.5, -0.5, 1], [0.5, -0.5, 1], [0.5, 0.5, 1], [-0.5, 0.5, 1.0]])
    return (M @ uv.T).T[:, :2]


def to_local(layer: dict, pts) -> np.ndarray:
    """mm → (u, v) de la capa."""
    M = np.linalg.inv(layer_matrix(layer))
    p = np.asarray(pts, float).reshape(-1, 2)
    return (M @ np.c_[p, np.ones(len(p))].T).T[:, :2]


def hit(layer: dict, pt, piece: dict | None = None) -> bool:
    if layer["type"] == "trim":
        if piece is None:
            return False
        c = trim_centerline(layer, piece)
        d = np.min(np.hypot(*(c - np.asarray(pt, float).reshape(1, 2)).T))
        return bool(d <= float(layer.get("width", 10.0)) / 2 + 3.0)
    u, v = to_local(layer, [pt])[0]
    return abs(u) <= 0.5 and abs(v) <= 0.5


# ------------------------------------------------------------------ crear y editar

def new_layer(kind: str, piece: str, **kw) -> dict:
    names = {"image": "Imagen", "text": "Texto", "shape": "Forma", "stripes": "Rayas", "pattern": "Textura",
             "trim": "Ribete"}
    d = {"id": uuid.uuid4().hex[:10], "type": kind, "name": kw.pop("name", names.get(kind, "Capa")),
         "piece": piece, "x": 0.0, "y": 0.0, "w": 200.0, "rot": 0.0, "flip_h": False, "opacity": 1.0,
         "visible": True, "locked": False, "created": time.time()}
    if kind == "text":
        d.update(text="Texto", font="Arial", bold=True, italic=False, color="#111111", arc=0.0, outline="",
                 outline_w=0.0, outline2="", outline2_w=0.0)
    elif kind == "shape":
        d.update(shape="rect", h=120.0, color="#C8102E", color2="#1D3557", grad="none", grad_angle=90.0)
    elif kind == "stripes":
        d.update(h=200.0, colors=["#1D3557", "#FFFFFF"], count=8, gap=0.0)
    elif kind == "pattern":
        d.update(pattern="dots", h=200.0, color="#1D3557", color2="", scale=14.0)
    elif kind == "trim":
        d.update(edge="hem", offset=4.0, width=12.0, motif="solid", color="#1D3557", color2="#FFFFFF")
    d.update(kw)
    if "x" not in kw and "y" not in kw:            # nadie ha dicho dónde va: `add_layer` la coloca
        d["unplaced"] = "size" if "w" in kw or "h" in kw else "all"    # «size» = el tamaño sí se ha dicho
    return d


def layers(g: dict) -> list:
    return g.setdefault("layers", [])


def find(g: dict, lid: str | None) -> dict | None:
    return next((L for L in layers(g) if L["id"] == lid), None)


def add_layer(g: dict, layer: dict, pieces: list | None = None) -> dict:
    """Pone la capa encima. Si se creó sin decir dónde (`new_layer` sin x ni y) y nadie la ha movido, va a su posición
    de impresión de partida (`auto_place`), no al (0, 0), que es el bajo de la prenda."""
    how = layer.pop("unplaced", "")
    if how and layer["type"] != "trim" and not layer.get("x") and not layer.get("y"):
        auto_place(layer, pieces or _pieces_of(g), keep_size=how == "size")
    layers(g).append(layer)
    return layer


def _pieces_of(g: dict) -> list:
    """Las piezas de la prenda sin tener la ventana delante ([] si su modelo no está)."""
    import fashion_doc as FD
    import fashion_garments as FG
    try:
        defn = FG.catalog().get(g.get("garment"))
        if defn is None:                           # un modelo del usuario
            from storage import home
            defn = FG.catalog(home.data()).get(g.get("garment"))
        return FD.garment_pieces(g, defn) if defn else []
    except (OSError, ValueError, KeyError, TypeError):
        return []


def auto_place(layer: dict, pieces: list, keep_size: bool = False) -> None:
    """Posición de partida de una capa nueva: centro del pecho o de la espalda, o el sitio habitual de su pieza; las rayas
    y las texturas cubren la pieza entera. Con `keep_size`, en ese sitio (el mismo borde de arriba) con su tamaño."""
    size = {k: layer[k] for k in ("w", "h") if k in layer}
    p = _piece(pieces, layer["piece"])
    if p is None:
        return
    if layer["type"] in ("stripes", "pattern"):
        x0, y0, x1, y1 = piece_rect(p, 0.0)
        layer.update(x=(x0 + x1) / 2, y=(y0 + y1) / 2, w=(x1 - x0) * 1.05, h=(y1 - y0) * 1.05)
        if keep_size:
            layer.update(size)
        return
    where = {"front": "chest", "back": "back_center"}.get(layer["piece"], layer["piece"])
    if not place(layer, where, pieces):
        layer["w"] = 150.0
    if keep_size:
        top = layer["y"] + height_mm(layer) / 2
        layer.update(size)
        if layer["piece"] in ("front", "back"):
            layer["y"] = top - height_mm(layer) / 2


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
    for k in ("crop", "colors"):
        if d.get(k) is not None:
            d[k] = list(d[k])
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
    """Vuelve a copiar el original (lo pide quien diseña): mismo sitio, mismo ancho, sin recorte. Un diseño de
    Graphics se vuelve a pintar (la misma página, a los mismos ppp)."""
    dz = layer.get("design")
    if dz:
        layer.update(import_design(cfg_dir, layer["orig"], int(dz.get("page", 0)), int(dz.get("dpi", DESIGN_DPI)),
                                   bool(dz.get("keep_bg"))))
    elif layer.get("drawing"):
        layer.update(import_drawing(cfg_dir, layer["orig"], int(layer["drawing"].get("board", 0))))
    else:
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
    if "label_in" in ids:
        out += [("label_in", "Etiqueta del cuello")]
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
    sw, sh = source_size(layer)
    aspect = sh / sw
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
    if layer["type"] in VECTOR_KINDS:
        layer["h"] = float(w * aspect)
    layer.update(piece=piece, x=float(x), y=float(y), w=float(w), rot=0.0)
    return True


def add_jersey(g: dict, pieces: list, name: str, number: str, font: str = "Arial", color: str = "#FFFFFF",
               outline: str = "", outline_w: float = 0.0, front: bool = True) -> list[dict]:
    """Dorsal de equipación: nombre en arco y número grande en la espalda y, si se pide, el número pequeño delante.
    Tamaños habituales de la industria (número trasero ≈ 25 cm de alto en una M), ajustados al ancho de la pieza."""
    back = _piece(pieces, "back")
    if back is None:
        return []
    o = np.asarray(P.outline(back), float)
    bw = float(o[:, 0].max() - o[:, 0].min())
    ny = _neck_y(back)
    style = dict(font=font, bold=True, color=color, outline=outline, outline_w=outline_w if outline else 0.0)
    out = []
    style.update(x=0.0)
    top = ny - 55.0
    if name.strip():
        L = new_layer("text", "back", text=name.strip().upper(), arc=14.0, name="Nombre (dorsal)", **style)
        L.update(w=min(0.5 * bw, 34.0 * len(name.strip())), x=0.0)
        L["y"] = top - height_mm(L) / 2
        top -= height_mm(L) + 12.0
        out.append(add_layer(g, L))
    if number.strip():
        L = new_layer("text", "back", text=number.strip(), name="Número (dorsal)", **style)
        h_goal = min(250.0, 0.42 * bw)
        L["w"] = 1.0
        L["w"] = h_goal / max(height_mm(L), 1e-6)
        L["w"] = min(L["w"], 0.6 * bw)
        L["y"] = top - height_mm(L) / 2
        out.append(add_layer(g, L))
        fr = _piece(pieces, "front")
        if front and fr is not None:
            F = new_layer("text", "front", text=number.strip(), name="Número (delante)", **style)
            F["w"] = L["w"] * 0.4
            F["y"] = _neck_y(fr) - 90.0 - height_mm(F) / 2
            out.append(add_layer(g, F))
    return out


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


def is_vector(L: dict) -> bool:
    """La capa se puede escribir como vectores (SVG/PDF): formas, rayas, texturas salvo el camuflaje, ribetes, textos
    e imágenes SVG."""
    if L["type"] in ("shape", "stripes", "trim", "text"):
        return True
    if L["type"] == "pattern":
        return L.get("pattern") != "camo"
    return L["type"] == "image" and str(L.get("src", "")).lower().endswith(".svg")


def _paint_text_vector(p: QPainter, L: dict, to_device: np.ndarray) -> None:
    path = _text_path(L)
    r = _text_bounds(L)
    T = np.array([[1.0 / max(r.width(), 1e-6), 0, -r.x() / max(r.width(), 1e-6) - 0.5],
                  [0, 1.0 / max(r.height(), 1e-6), -r.y() / max(r.height(), 1e-6) - 0.5], [0, 0, 1.0]])
    p.setTransform(_qtransform(to_device @ layer_matrix(L) @ T))
    for col, wd in _outlines(L):
        st = QPainterPathStroker()
        st.setWidth(wd)
        st.setJoinStyle(Qt.RoundJoin)
        st.setCapStyle(Qt.RoundCap)
        p.fillPath(st.createStroke(path).united(path), QColor(col))
    p.fillPath(path, QColor(L.get("color") or "#111111"))


def _paint_svg_vector(p: QPainter, L: dict, to_device: np.ndarray) -> None:
    from PySide6.QtSvg import QSvgRenderer
    r = QSvgRenderer(L["src"])
    if not r.isValid():
        return
    p.setTransform(_qtransform(to_device @ layer_matrix(L)))
    c = L.get("crop")
    if c:
        sw, sh = source_size(dict(L, crop=None))
        cw, ch = max(c[2] - c[0], 1e-6), max(c[3] - c[1], 1e-6)
        p.setClipRect(QRectF(-0.5, -0.5, 1.0, 1.0), Qt.IntersectClip)
        r.render(p, QRectF(-0.5 - c[0] / cw, -0.5 - c[1] / ch, sw / cw, sh / ch))
    else:
        r.render(p, QRectF(-0.5, -0.5, 1.0, 1.0))


def paint_layers(p: QPainter, ls: list, to_device: np.ndarray, ppm: float, skip: str | None = None,
                 piece: dict | None = None, vector: bool = False) -> None:
    """Pinta las capas con `to_device` (3×3: mm → píxel). `ppm` = px por mm (resolución a la que rasterizar).
    Con `vector`, textos e imágenes SVG van como trazados (para escribir SVG o PDF), no como imagen."""
    for L in ls:
        if not L.get("visible", True) or L["id"] == skip:
            continue
        p.save()
        p.setOpacity(float(L.get("opacity", 1.0)))
        if L["type"] == "trim":
            if piece is not None:
                p.setTransform(_qtransform(to_device))
                _paint_trim(p, L, piece)
        elif L["type"] in VECTOR_KINDS:
            p.setTransform(_qtransform(to_device @ local_matrix(L)))
            _paint_vector(p, L, ppm)
        elif vector and L["type"] == "text":
            _paint_text_vector(p, L, to_device)
        elif vector and is_vector(L):
            _paint_svg_vector(p, L, to_device)
        else:
            px_w = int(L["w"] * ppm * 1.25) + 2
            img = layer_image(L, px_w)
            if not img.isNull():
                # imagen (px) → (u, v) → mm → dispositivo
                Ni = np.array([[1.0 / img.width(), 0, -0.5], [0, 1.0 / img.height(), -0.5], [0, 0, 1.0]])
                p.setTransform(_qtransform(to_device @ layer_matrix(L) @ Ni))
                p.drawImage(0, 0, img)
        p.restore()


# ------------------------------------------------------------------ formas, rayas y texturas (en mm locales)

def shape_path(L: dict) -> QPainterPath:
    w, h = float(L["w"]), float(L.get("h", L["w"]))
    x0, y0 = -w / 2, -h / 2
    path = QPainterPath()
    k = L.get("shape", "rect")
    if k == "ellipse":
        path.addEllipse(x0, y0, w, h)
    elif k == "round":
        r = min(w, h) * 0.18
        path.addRoundedRect(x0, y0, w, h, r, r)
    elif k == "chevron":                               # franja en V (punta hacia abajo), grosor = 1/3 del alto
        t = h / 3
        pts = [(x0, y0), (0, y0 + h - t), (-x0, y0), (-x0, y0 + t), (0, y0 + h), (x0, y0 + t)]
        path.addPolygon(QPolygonF([QPointF(a, b) for a, b in pts]))
        path.closeSubpath()
    elif k == "diamond":
        path.addPolygon(QPolygonF([QPointF(0, y0), QPointF(-x0, 0), QPointF(0, -y0), QPointF(x0, 0)]))
        path.closeSubpath()
    elif k == "triangle":
        path.addPolygon(QPolygonF([QPointF(0, y0), QPointF(-x0, -y0), QPointF(x0, -y0)]))
        path.closeSubpath()
    elif k == "star":
        pts = []
        for i in range(10):
            a = -math.pi / 2 + i * math.pi / 5
            r = 0.5 if i % 2 == 0 else 0.2
            pts.append(QPointF(w * r * math.cos(a), h * r * math.sin(a) + h * 0.05))
        path.addPolygon(QPolygonF(pts))
        path.closeSubpath()
    else:
        path.addRect(x0, y0, w, h)
    return path


def _brush(L: dict):
    from PySide6.QtGui import QBrush, QLinearGradient, QRadialGradient
    c1 = QColor(L.get("color") or "#000000")
    g = L.get("grad", "none")
    if g not in ("linear", "radial"):
        return QBrush(c1)
    c2 = QColor(L.get("color2") or "#FFFFFF")
    w, h = float(L["w"]), float(L.get("h", L["w"]))
    if g == "radial":
        gr = QRadialGradient(QPointF(0, 0), max(w, h) / 2)
    else:
        a = math.radians(float(L.get("grad_angle", 90.0)))     # 90° = de arriba abajo
        dx, dy = math.cos(a), math.sin(a)
        ext = abs(dx) * w / 2 + abs(dy) * h / 2
        gr = QLinearGradient(QPointF(-dx * ext, -dy * ext), QPointF(dx * ext, dy * ext))
    gr.setColorAt(0.0, c1)
    gr.setColorAt(1.0, c2)
    return QBrush(gr)


def _paint_vector(p: QPainter, L: dict, ppm: float) -> None:
    from PySide6.QtCore import QRectF
    w, h = float(L["w"]), float(L.get("h", L["w"]))
    rect = QRectF(-w / 2, -h / 2, w, h)
    p.setPen(Qt.NoPen)
    k = L["type"]
    if k == "shape":
        p.fillPath(shape_path(L), _brush(L))
        return
    p.setClipRect(rect, Qt.IntersectClip)
    if k == "stripes":
        cols = [c for c in (L.get("colors") or []) if c] or ["#000000"]
        n = max(1, int(L.get("count", 8)))
        step = h / n
        band = step * (1.0 - max(0.0, min(0.95, float(L.get("gap", 0.0)))))
        for i in range(n):
            col = cols[i % len(cols)]
            if col.lower() in ("none", "transparent"):
                continue
            p.fillRect(QRectF(-w / 2, -h / 2 + i * step, w, band + (0.05 if band >= step else 0.0)), QColor(col))
        return
    # textura (en el camuflaje el segundo color es una mancha más, no el fondo)
    if L.get("color2") and L.get("pattern") != "camo":
        p.fillRect(rect, QColor(L["color2"]))
    c = QColor(L.get("color") or "#000000")
    s_mm = max(float(L.get("scale", 14.0)), math.sqrt(w * h / 40000.0), 1.0)   # como mucho unas 40 000 celdas
    kind = L.get("pattern", "dots")
    if kind == "camo":
        img = _camo_image(L, w, h, ppm)
        p.drawImage(rect, img)
        return
    p.setBrush(c)
    nx, ny = int(w / s_mm) + 2, int(h / s_mm) + 2
    if kind in ("dots", "halftone"):
        for j in range(ny + 1):
            y = -h / 2 + j * s_mm * 0.866
            off = s_mm / 2 if j % 2 else 0.0
            t = min(1.0, max(0.0, (y + h / 2) / h))
            r = s_mm * (0.3 if kind == "dots" else 0.05 + 0.5 * t)
            for i in range(-1, nx + 1):
                p.drawEllipse(QPointF(-w / 2 + i * s_mm + off, y), r, r)
    elif kind == "checks":
        for j in range(ny):
            for i in range(nx):
                if (i + j) % 2 == 0:
                    p.drawRect(QRectF(-w / 2 + i * s_mm, -h / 2 + j * s_mm, s_mm, s_mm))
    elif kind == "hex":
        from PySide6.QtGui import QPen
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(c, s_mm * 0.09))
        r = s_mm / math.sqrt(3)
        for j in range(int(h / (1.5 * r)) + 3):
            for i in range(nx + 1):
                cx = -w / 2 + i * s_mm + (s_mm / 2 if j % 2 else 0.0)
                cy = -h / 2 + j * 1.5 * r
                p.drawPolygon(QPolygonF([QPointF(cx + r * math.sin(a * math.pi / 3), cy + r * math.cos(a * math.pi / 3))
                                         for a in range(6)]))
    elif kind == "waves":
        from PySide6.QtGui import QPen
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(c, s_mm * 0.2, Qt.SolidLine, Qt.RoundCap))
        xs = np.linspace(-w / 2, w / 2, max(16, int(w / s_mm * 12)))
        for j in range(ny + 1):
            y = -h / 2 + j * s_mm
            ys = y + s_mm * 0.28 * np.sin(xs / s_mm * 2 * math.pi * 0.5)
            p.drawPolyline(QPolygonF([QPointF(float(a), float(b)) for a, b in zip(xs, ys)]))


def _camo_image(L: dict, w: float, h: float, ppm: float) -> QImage:
    """Camuflaje de tres tonos: el color, el segundo color y la tela que se ve entre medias."""
    import cv2
    pw = int(max(8, min(2400, w * ppm)))
    ph = int(max(8, min(2400, h * ppm)))
    key = ("camo", L.get("id"), float(L.get("scale", 14.0)), round(w, 1), round(h, 1), pw, ph,
           L.get("color"), L.get("color2"))
    img = _IMG_CACHE.get(key)
    if img is not None:
        return img
    rng = np.random.default_rng(int(hashlib.md5(str(L.get("id")).encode()).hexdigest()[:8], 16))
    s_mm = max(float(L.get("scale", 14.0)) * 4, 8.0)          # tamaño de una mancha
    field = np.zeros((ph, pw), np.float32)
    amp = 1.0
    for octave in range(3):
        cw = max(2, int(w / s_mm * 2 ** octave) + 2)
        ch = max(2, int(h / s_mm * 2 ** octave) + 2)
        field += amp * cv2.resize(rng.random((ch, cw)).astype(np.float32), (pw, ph), interpolation=cv2.INTER_CUBIC)
        amp *= 0.45
    field = (field - field.min()) / max(float(np.ptp(field)), 1e-6)
    rgba = np.zeros((ph, pw, 4), np.uint8)
    c1 = QColor(L.get("color") or "#2F3B2A")
    c2 = QColor(L.get("color2") or "#7A6A4F")
    lo, hi = field < 0.42, field > 0.6
    rgba[lo] = (c1.red(), c1.green(), c1.blue(), 255)
    rgba[hi] = (c2.red(), c2.green(), c2.blue(), 255)
    img = QImage(rgba.data, pw, ph, pw * 4, QImage.Format_RGBA8888).copy()
    _remember(key, img)
    return img


# ------------------------------------------------------------------ ribetes y cenefas (en mm de la pieza)

def trim_edges(piece: dict) -> list[tuple[str, str]]:
    """[(borde, nombre)] de los bordes donde tiene sentido un ribete o una cenefa."""
    prefer = ["hem", "neck", "top", "bottom", "face", "cap", "armhole_l", "armhole_r", "seam"]
    names = [n for n, _ in piece["edges"]]
    return [(n, EDGE_NAMES[n]) for n in prefer if n in names]


def trim_centerline(L: dict, piece: dict, offset: float | None = None) -> np.ndarray:
    """Línea del ribete en mm: el borde desplazado hacia dentro de la pieza `offset + width / 2`."""
    try:
        e = np.asarray(P.edge(piece, L.get("edge", "hem")), float)
    except KeyError:
        e = np.asarray(P.edge(piece, piece["edges"][0][0]), float)
    e = P.resample(e, 1.5) if P.length(e) > 3 else e
    d = np.gradient(e, axis=0)
    d /= np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-9)
    n = np.c_[-d[:, 1], d[:, 0]]                         # a la izquierda del sentido antihorario = hacia dentro
    off = (float(L.get("offset", 0.0)) + float(L.get("width", 10.0)) / 2) if offset is None else offset
    return e + n * off


def trim_bands(L: dict, piece: dict) -> tuple[list, list]:
    """Polígonos de las franjas del ribete y su color (para la caja de selección y el dibujo liso)."""
    wd = float(L.get("width", 10.0))
    base = float(L.get("offset", 0.0))
    motif = L.get("motif", "solid")
    c1, c2 = L.get("color") or "#000000", L.get("color2") or "#FFFFFF"
    parts = {"double": [(0.0, 0.3, c1), (0.7, 1.0, c1)], "triple": [(0, 1 / 3, c1), (1 / 3, 2 / 3, c2), (2 / 3, 1, c1)]}
    polys, cols = [], []
    for a, b, col in parts.get(motif, [(0.0, 1.0, c1)]):
        outer = trim_centerline(L, piece, base + a * wd)
        inner = trim_centerline(L, piece, base + b * wd)
        polys.append(np.concatenate([outer, inner[::-1]]))
        cols.append(col)
    return polys, cols


def _paint_trim(p: QPainter, L: dict, piece: dict) -> None:
    from PySide6.QtGui import QPen
    motif = L.get("motif", "solid")
    wd = float(L.get("width", 10.0))
    c1, c2 = QColor(L.get("color") or "#000000"), QColor(L.get("color2") or "#FFFFFF")
    p.setPen(Qt.NoPen)
    if motif in ("solid", "double", "triple"):
        for poly, col in zip(*trim_bands(L, piece)):
            p.setBrush(QColor(col))
            p.drawPolygon(QPolygonF([QPointF(float(a), float(b)) for a, b in poly]))
        return
    c = trim_centerline(L, piece)
    seg = np.r_[0.0, np.cumsum(np.hypot(*np.diff(c, axis=0).T))]
    d = np.gradient(c, axis=0)
    d /= np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-9)
    n = np.c_[-d[:, 1], d[:, 0]]
    if motif in ("waves", "zigzag"):
        lam = wd * 2.2
        ph = seg / lam
        wave = np.sin(2 * math.pi * ph) if motif == "waves" else 4 * np.abs(ph - np.floor(ph + 0.5)) - 1
        line = c + n * (wave[:, None] * wd * 0.32)
        if L.get("color2"):                            # fondo de la cenefa
            for poly, _ in zip(*trim_bands(dict(L, motif="solid", color=L["color2"]), piece)):
                p.setBrush(c2)
                p.drawPolygon(QPolygonF([QPointF(float(a), float(b)) for a, b in poly]))
        pen = QPen(c1, wd * 0.26, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPolyline(QPolygonF([QPointF(float(a), float(b)) for a, b in line]))
        return
    if motif == "dots":
        if L.get("color2"):
            for poly, _ in zip(*trim_bands(dict(L, motif="solid"), piece)):
                p.setBrush(c2)
                p.drawPolygon(QPolygonF([QPointF(float(a), float(b)) for a, b in poly]))
        p.setBrush(c1)
        for s in np.arange(wd * 0.7, seg[-1], wd * 1.4):
            q = np.array([np.interp(s, seg, c[:, 0]), np.interp(s, seg, c[:, 1])])
            p.drawEllipse(QPointF(float(q[0]), float(q[1])), wd * 0.3, wd * 0.3)
        return
    if motif == "checks":                              # damero de dos filas
        sq = wd / 2
        k = 0
        o0 = float(L.get("offset", 0.0))
        rows = [trim_centerline(L, piece, o0 + r * sq) for r in (0, 1, 2)]
        for s in np.arange(0.0, seg[-1], sq):
            s1 = min(s + sq, seg[-1])
            for row in (0, 1):
                a, b = rows[row], rows[row + 1]
                pa0 = [np.interp(s, seg, a[:, i]) for i in (0, 1)]
                pa1 = [np.interp(s1, seg, a[:, i]) for i in (0, 1)]
                pb1 = [np.interp(s1, seg, b[:, i]) for i in (0, 1)]
                pb0 = [np.interp(s, seg, b[:, i]) for i in (0, 1)]
                p.setBrush(c1 if (k + row) % 2 == 0 else c2)
                p.drawPolygon(QPolygonF([QPointF(*map(float, v)) for v in (pa0, pa1, pb1, pb0)]))
            k += 1


def size_text(L: dict) -> str:
    """Medida de la capa para las etiquetas («12,0 × 8,0 cm», o el grosor de un ribete)."""
    if L["type"] == "trim":
        return f"{EDGE_NAMES.get(L.get('edge'), 'Borde')} · {float(L.get('width', 10)) / 10:.1f} cm".replace(".", ",")
    return f"{L['w'] / 10:.1f} × {height_mm(L) / 10:.1f} cm".replace(".", ",")


# ------------------------------------------------------------------ arte que sigue por las costuras
# Una capa con `wrap` sigue al otro lado de las costuras rectas de su pieza: lo que sobresale de un costado aparece en
# la espalda, lo de un hombro en el otro lado y lo de la costura bajo el brazo en el otro borde de la manga. Cada pieza
# se ve desde fuera y antihoraria, así que los bordes cosidos van en sentido contrario: el extremo inicial de uno se
# cose con el final del otro. La sisa y la copa (curvas de largo distinto) no se cruzan.
SEAMS_2D = [("front", "side_r", "back", "side_l"), ("front", "side_l", "back", "side_r"),
            ("front", "shoulder_r", "back", "shoulder_l"), ("front", "shoulder_l", "back", "shoulder_r")]


STRAIGHT_MM = 3.0       # un borde «recto» no se separa más que esto de la línea entre sus extremos


def _straight(piece: dict, name: str) -> bool:
    e = np.asarray(P.edge(piece, name), float)
    d = e[-1] - e[0]
    L = float(np.hypot(*d))
    return L > 1e-6 and float(np.abs((e - e[0]) @ np.array([-d[1], d[0]]) / L).max()) <= STRAIGHT_MM


def seam_pairs(pieces: list) -> list[tuple[str, str, str, str]]:
    """Costuras rectas entre bordes de las piezas que hay: costados, hombros y bajo brazo de cada manga (las curvas,
    como el centro de la capucha, no: se doblarían)."""
    by = {p["id"]: p for p in pieces}
    names = {pid: {n for n, _e in p.get("edges", [])} for pid, p in by.items()}
    out = [s for s in SEAMS_2D if s[0] in by and s[2] in by and s[1] in names[s[0]] and s[3] in names[s[2]]]
    out += [(pid, "under_r", pid, "under_l") for pid in by if {"under_r", "under_l"} <= names[pid]]
    return [s for s in out if _straight(by[s[0]], s[1]) and _straight(by[s[2]], s[3])]


def seam_transform(a: dict, ea: str, b: dict, eb: str) -> np.ndarray:
    """Afín 3×3 rígida: mm de la pieza `a` → mm de la pieza `b`, con el borde `ea` cosido al `eb` (el inicio de uno con
    el final del otro). Lo que en `a` queda fuera de `ea` cae dentro de `b`."""
    pa, pb = np.asarray(P.edge(a, ea), float), np.asarray(P.edge(b, eb), float)
    a0, a1, b0, b1 = pa[0], pa[-1], pb[-1], pb[0]
    da, db = a1 - a0, b1 - b0
    ang = math.atan2(db[1], db[0]) - math.atan2(da[1], da[0])
    c, s_ = math.cos(ang), math.sin(ang)
    R = np.array([[c, -s_], [s_, c]])
    M = np.eye(3)
    M[:2, :2] = R
    M[:2, 2] = b0 - R @ a0
    return M


def wraps_into(piece: dict, ls: list, pieces: list) -> list[tuple[dict, np.ndarray]]:
    """[(capa, afín mm de su pieza → mm de `piece`)] de las capas con `wrap` que pasan a `piece` por una costura."""
    by = {p["id"]: p for p in pieces}
    out = []
    for L in ls:
        if not L.get("wrap") or not L.get("visible", True) or L["type"] == "trim" or L["piece"] not in by:
            continue
        for pa, ea, pb, eb in seam_pairs(pieces):
            for src, es, dst, ed in ((pa, ea, pb, eb), (pb, eb, pa, ea)):
                if src == L["piece"] and dst == piece["id"]:
                    out.append((L, seam_transform(by[src], es, by[dst], ed)))
    return out


def affected_pieces(L: dict, pieces: list) -> set:
    """Piezas cuya textura cambia si cambia la capa (la suya y, con `wrap`, las del otro lado de sus costuras)."""
    out = {L["piece"]}
    if L.get("wrap"):
        for pa, _ea, pb, _eb in seam_pairs(pieces):
            if L["piece"] in (pa, pb):
                out |= {pa, pb}
    return out


def render_piece(piece: dict, ls: list, ppm: float = PPM_VIEW,
                 pieces: list | None = None) -> tuple[QImage, tuple] | None:
    """Textura del arte de una pieza (RGBA, recortada a su contorno) y su rectángulo en mm (x0, y0, x1, y1).
    Fila 0 de la imagen = y1 (arriba del patrón). None si la pieza no tiene capas visibles. Con `pieces`, también lo
    que le llega por las costuras de las capas con `wrap` de las piezas vecinas."""
    mine = [L for L in ls if L["piece"] == piece["id"] and L.get("visible", True)]
    incoming = wraps_into(piece, ls, pieces) if pieces else []
    if not mine and not incoming:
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
    order = {L["id"]: i for i, L in enumerate(ls)}
    jobs = [(order[L["id"]], L, None) for L in mine] + [(order[L["id"]], L, M) for L, M in incoming]
    for _i, L, M in sorted(jobs, key=lambda j: j[0]):          # el orden de la pila, venga de donde venga
        paint_layers(p, [L], D if M is None else D @ M, ppm, piece=piece)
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
        r = render_piece(p, ls, ppm, pieces)
        out[p["id"]] = r
    return out


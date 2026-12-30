"""VECTOR: el único pintor (QPainter). Lo usan el lienzo y la exportación a PNG."""
from __future__ import annotations

import base64
import os
from contextlib import contextmanager
from functools import lru_cache

from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetricsF, QGradient, QImage, QLinearGradient, QPainter,
                           QPainterPath, QPainterPathStroker, QPen, QPolygonF, QRadialGradient, QTransform)

import vector_geom as VG
import vector_paint as VP
import vector_model as VM


def qcolor(c: str | None) -> QColor:
    if not c:
        return QColor(0, 0, 0, 0)
    q = QColor(c[:7])
    if len(c) == 9:
        q.setAlpha(int(c[7:9], 16))
    return q


def qtransform(m) -> QTransform:
    a, b, c, d, e, f = m
    return QTransform(a, b, c, d, e, f)


def subs_qpath(subs: list[dict], rule: str = "nonzero") -> QPainterPath:
    p = QPainterPath()
    p.setFillRule(Qt.OddEvenFill if rule == "evenodd" else Qt.WindingFill)
    for s in subs:
        ns = s["nodes"]
        if not ns:
            continue
        p.moveTo(*ns[0]["p"])
        for p0, p1, p2, p3 in VG.segments(s):
            if p1 == p0 and p2 == p3:
                p.lineTo(*p3)
            else:
                p.cubicTo(QPointF(*p1), QPointF(*p2), QPointF(*p3))
        if s.get("closed"):
            p.closeSubpath()
    return p


# ------------------------------------------------------------------ texto

_BASE_PX = 100  # las letras se trazan a 100 px y se escalan: no depende de los ppp de la pantalla


def text_font(n: dict) -> QFont:
    import graphics_fonts as GF
    GF.need(n.get("family"))
    f = QFont(n.get("family") or "Segoe UI")
    f.setPixelSize(_BASE_PX)
    f.setWeight(QFont.Weight(int(max(100, min(900, n.get("weight", 400))))))
    f.setItalic(bool(n.get("italic")))
    f.setKerning(True)
    f.setHintingPreference(QFont.PreferNoHinting)
    tr = float(n.get("tracking", 0.0))
    if tr:
        f.setLetterSpacing(QFont.AbsoluteSpacing, tr / 1000.0 * _BASE_PX)
    if n.get("word_spacing"):
        f.setWordSpacing(float(n["word_spacing"]) / 1000.0 * _BASE_PX)
    return f


@lru_cache(maxsize=4096)         # un cartel con miles de textos los pide todos en cada repintado
def _text_path(txt, family, size, weight, italic, align, lh, tracking, x, y, words=0.0) -> QPainterPath:
    n = {"family": family, "weight": weight, "italic": italic, "tracking": tracking, "word_spacing": words}
    f = text_font(n)
    fm = QFontMetricsF(f)
    out = QPainterPath()
    k = size / _BASE_PX
    for i, line in enumerate(txt.split("\n")):
        if not line:
            continue
        w = fm.horizontalAdvance(line)
        if tracking:  # el espaciado de la última letra no cuenta para alinear
            w -= tracking / 1000.0 * _BASE_PX
        dx = {"center": -w / 2, "right": -w}.get(align, 0.0)
        p = QPainterPath()
        p.addText(dx, i * lh * _BASE_PX, f, line)
        out.addPath(p)
    out.setFillRule(Qt.WindingFill)
    return QTransform(k, 0, 0, k, x, y).map(out)


def _text_key(n: dict) -> tuple:
    return (n.get("text") or "", n.get("family") or "Segoe UI", float(n.get("size", 48)), int(n.get("weight", 400)),
            bool(n.get("italic")), n.get("align", "left"), float(n.get("line_height", 1.2)),
            float(n.get("tracking", 0.0)), float(n["x"]), float(n["y"]), float(n.get("word_spacing", 0.0)))


def text_qpath(n: dict) -> QPainterPath:
    if n.get("on_path"):  # texto sobre un trazado
        import vector_textpath as VTP
        if VTP.get(n):
            return VTP.qpath(n)
    return _text_path(*_text_key(n))


def qpath_to_subs(path: QPainterPath) -> list[dict]:
    """QPainterPath (con curvas) → subtrazados del modelo, sin perder las curvas."""
    subs, cur = [], None
    k, N = 0, path.elementCount()
    while k < N:
        e = path.elementAt(k)
        t = int(e.type.value) if hasattr(e.type, "value") else int(e.type)
        if t == 0:  # MoveTo
            cur = {"nodes": [VM.corner(e.x, e.y)], "closed": False}
            subs.append(cur)
            k += 1
        elif t == 1:  # LineTo
            cur["nodes"].append(VM.corner(e.x, e.y))
            k += 1
        elif t == 2 and k + 2 < N:  # CurveTo + 2 datos
            c2, p = path.elementAt(k + 1), path.elementAt(k + 2)
            cur["nodes"][-1]["o"] = [e.x, e.y]
            cur["nodes"].append({"p": [p.x, p.y], "i": [c2.x, c2.y], "o": [p.x, p.y]})
            k += 3
        else:
            k += 1
    out = []
    for s in subs:
        ns = s["nodes"]
        if len(ns) > 2 and abs(ns[0]["p"][0] - ns[-1]["p"][0]) < 1e-7 and abs(ns[0]["p"][1] - ns[-1]["p"][1]) < 1e-7:
            ns[0]["i"] = ns[-1]["i"]
            ns.pop()
            s["closed"] = True
        if len(ns) >= 2:
            out.append(s)
    return out


_SUBS_CACHE: dict = {}


def text_subs(n: dict) -> list[dict]:
    """Contorno del texto como subtrazados (en caché: las cajas y el clic lo piden a menudo; no modificar)."""
    key = _text_key(n)
    if n.get("on_path"):
        import vector_textpath as VTP
        key += (VTP.signature(n),)
    subs = _SUBS_CACHE.get(key)
    if subs is None:
        subs = qpath_to_subs(text_qpath(n))
        for s in subs:
            s["closed"] = True
        if len(_SUBS_CACHE) > 4096:
            _SUBS_CACHE.clear()
        _SUBS_CACHE[key] = subs
    return subs


VG.TEXT_OUTLINE = text_subs


def node_qpath(n: dict) -> QPainterPath:
    """Geometría local del nodo como QPainterPath (formas nativas de Qt cuando las hay: más exactas)."""
    t = n.get("type")
    if t == "text":
        return text_qpath(n)
    rule = (n.get("style") or {}).get("fill_rule", "nonzero")
    if t == "rect":
        p = QPainterPath()
        r = QRectF(n["x"], n["y"], n["w"], n["h"]).normalized()
        rx = min(n.get("rx", 0.0), r.width() / 2, r.height() / 2)
        if rx > 0:
            p.addRoundedRect(r, rx, rx)
        else:
            p.addRect(r)
        return p
    if t == "ellipse":
        p = QPainterPath()
        p.addEllipse(QPointF(n["cx"], n["cy"]), abs(n["rx"]), abs(n["ry"]))
        return p
    return subs_qpath(VG.shape_subs(n), rule)


_SPREAD = {"pad": QGradient.PadSpread, "reflect": QGradient.ReflectSpread, "repeat": QGradient.RepeatSpread}


def paint_brush(v, box=None) -> QBrush:
    """Pintura del modelo → QBrush. box = caja local de la geometría del objeto (para los degradados)."""
    if not VP.is_grad(v):                          # un patrón (`fill_path` lo pinta) queda en su color principal
        return QBrush(qcolor(VP.main_color(v)))
    if v["type"] == "linear":
        g = QLinearGradient(v["x1"], v["y1"], v["x2"], v["y2"])
    else:
        k = VP.ry_of(v) / v["r"]
        g = QRadialGradient(QPointF(v["cx"], v["cy"]), v["r"], QPointF(v["fx"], v["cy"] + (v["fy"] - v["cy"]) / k))
    g.setStops([(s["o"], qcolor(s["c"])) for s in v["stops"]])
    g.setSpread(_SPREAD.get(v.get("spread"), QGradient.PadSpread))
    br = QBrush(g)
    m = VP.bbox_matrix(box or (0, 0, 1, 1))
    if v["type"] == "radial" and "ry" in v:
        m = VG.mul(m, VP.radial_matrix(v))
    br.setTransform(qtransform(m))
    return br


def fill_path(p: QPainter, path, v, box=None) -> None:
    """Rellena con cualquier pintura del modelo: color, degradado o patrón."""
    if VP.is_pattern(v):
        import vector_pattern as VPT
        VPT.paint(p, path, v, box or (0, 0, 1, 1))
    else:
        p.fillPath(path, paint_brush(v, box))


def geometry_box(n: dict):
    return VG.subs_bbox(VG.shape_subs(n)) or (0.0, 0.0, 1.0, 1.0)


def stroke_pen(st: dict, cosmetic_scale: float = 1.0, box=None) -> QPen:
    pen = QPen(paint_brush(st.get("stroke"), box), 1.0)
    pen.setWidthF(max(0.0, float(st.get("stroke_w", 1.0))))
    pen.setCapStyle({"round": Qt.RoundCap, "square": Qt.SquareCap}.get(st.get("cap"), Qt.FlatCap))
    pen.setJoinStyle({"round": Qt.RoundJoin, "bevel": Qt.BevelJoin}.get(st.get("join"), Qt.MiterJoin))
    pen.setMiterLimit(4.0)
    if st.get("dash"):
        w = max(pen.widthF(), 1e-3)
        dash = [max(1e-3, v / w) for v in st["dash"]]
        if len(dash) % 2:
            dash *= 2
        pen.setDashPattern(dash)
    return pen


# ------------------------------------------------------------------ imágenes

@lru_cache(maxsize=64)
def _load_image(href: str, mtime: float) -> QImage:
    if href.startswith("data:"):
        try:
            raw = base64.b64decode(href.split(",", 1)[1])
        except (ValueError, IndexError):
            return QImage()
        img = QImage()
        img.loadFromData(QByteArray(raw))
        return img
    img = QImage(href)
    if img.isNull():  # formatos que Qt no abre (RAW, HEIC…): con el lector de Graphics
        try:
            import graphics_engine as GE
            import numpy as np
            rgb = GE.load_rgb(href, 4096)
            if rgb is not None:
                rgb = np.ascontiguousarray(rgb[..., :3])
                h, w = rgb.shape[:2]
                img = QImage(rgb.data, w, h, w * 3, QImage.Format_RGB888).copy()
        except Exception:  # noqa: BLE001 - sin imagen se pinta el hueco
            pass
    return img


def image_for(href: str) -> QImage:
    mt = 0.0
    if not href.startswith("data:"):
        try:
            mt = os.path.getmtime(href)
        except OSError:
            return QImage()
    return _load_image(href, mt)


def image_size(href: str) -> tuple[int, int]:
    img = image_for(href)
    return (img.width(), img.height()) if not img.isNull() else (0, 0)


# ------------------------------------------------------------------ pintar

def paint_node(p: QPainter, n: dict, opacity: float = 1.0, skip: set | None = None) -> None:
    if not n.get("visible", True) or (skip and n["id"] in skip):
        return
    op = opacity * float(n.get("opacity", 1.0))
    if op <= 0.001:
        return
    if n.get("fx"):  # efectos de apariencia (sombra, resplandor, desenfoque): vector_effects
        import vector_effects as VFX
        if VFX.paint(p, n, opacity, skip):
            return
    import vector_compose as VCP
    vec_mask = False
    if VCP.needs_layer(n, opacity):  # grupo aislado, fusión no separable o máscara: en una imagen aparte
        if not VCP.is_raster_device(p) and (not n.get("mask") or n["mask"].get("type") in VCP.VECTOR_SHAPES):
            vec_mask = True   # PDF/impresora: sin capa aparte (seguiría siendo vector); máscara = recorte
        elif VCP.paint_isolated(p, n, opacity, lambda q: _paint_content(q, n, 1.0, skip)):
            return
    p.save()
    p.setTransform(qtransform(n.get("transform", VM.IDENTITY)), True)
    if vec_mask:
        VCP.vector_clip(p, n)
    b = VCP.blend_of(n)
    if b != "normal" and n.get("type") != "group":
        p.setCompositionMode(VCP.QT_MODES.get(b, QPainter.CompositionMode_SourceOver))
    _paint_content(p, n, op, skip)
    p.restore()


def _paint_content(p: QPainter, n: dict, op: float, skip: set | None) -> None:
    """Lo que dibuja el nodo, con su matriz ya puesta en `p` y la opacidad acumulada `op`."""
    t = n.get("type")
    if t == "group":
        import vector_compose as VCP
        VCP.paint_children(p, n.get("children", ()), op, skip, paint_node)
        if n.get("symmetry"):  # simetría en vivo: las copias se pintan, no son nodos (vector_symmetry)
            import vector_symmetry as VSY
            for m in VSY.transforms(n["symmetry"]):
                p.save()
                p.setTransform(qtransform(m), True)
                VCP.paint_children(p, n.get("children", ()), op, skip, paint_node)
                p.restore()
    elif t == "raster":
        import vector_raster as VRA
        VRA.paint(p, n, op)
    elif t == "image":
        p.setOpacity(op)
        img = image_for(n["href"])
        r = QRectF(n["x"], n["y"], n["w"], n["h"])
        if img.isNull():
            p.fillRect(r, QColor(128, 128, 128, 90))
            p.setPen(QPen(QColor(200, 60, 60), 0))
            p.drawLine(r.topLeft(), r.bottomRight())
            p.drawLine(r.topRight(), r.bottomLeft())
        else:
            p.drawImage(r, img)
    else:
        st = n.get("style") or {}
        path = node_qpath(n)
        if _tech_ink(p, n, path, op):
            return
        p.setOpacity(op)
        box = geometry_box(n) if isinstance(st.get("fill"), dict) or isinstance(st.get("stroke"), dict) else None
        if st.get("fill") and t != "line":
            fill_path(p, path, st["fill"], box)
        if st.get("stroke") and st.get("stroke_w", 1.0) > 0:
            if st.get("width") and t != "text":   # ancho variable: el contorno, relleno (vector_width)
                import vector_width as VW
                if VW.has_profile(st):
                    p.fillPath(VW.outline(n), paint_brush(st["stroke"], box))
                    return
            p.strokePath(path, stroke_pen(st, box=box))


import threading
_SCREEN = threading.local()     # tinta de pantalla de la capa técnica (solo el lienzo; nunca exportar ni imprimir)


def paint_document(p: QPainter, doc: dict, skip: set | None = None, screen: bool = False) -> None:
    """`screen=True` solo desde el lienzo: las entidades de una capa técnica se ven con la tinta azul de pantalla
    (`vector_technical`); exportar, imprimir y miniaturas pintan los nodos tal como están guardados."""
    import vector_compose as VCP
    if not screen:
        VCP.paint_children(p, VM.out_layers(doc), 1.0, skip, paint_node)  # una capa también puede recortar a la de debajo
        return
    with on_screen(p, doc):
        VCP.paint_children(p, VM.layers(doc), 1.0, skip, _screen_node)


@contextmanager
def on_screen(p: QPainter, doc: dict):
    """La tinta de pantalla va según el papel: cada mesa, la suya; fuera de ellas, la del tema. `p` ya lleva puesta la vista."""
    import vector_technical as VTE
    m = p.transform()
    _SCREEN.papers = [(m.mapRect(QRectF(a["x"], a["y"], a["w"], a["h"])), VTE.ink_over(a.get("bg"))) for a in doc["artboards"]]
    _SCREEN.on = p.device()
    yield


def _screen_node(q, n, opacity=1.0, sk=None):
    import vector_technical as VTE
    prev = getattr(_SCREEN, "tech", False)
    _SCREEN.tech = VTE.is_technical(n) if n.get("layer") else prev
    try:
        paint_node(q, n, opacity, sk)
    finally:
        _SCREEN.tech = prev


def paint_run(p: QPainter, M, opacity: float, tech: bool, nodes: list, skip: set | None = None) -> None:
    """Unos hermanos seguidos, dentro de `on_screen` (`vector_big.Paint`). `M`: la matriz de su grupo."""
    import vector_compose as VCP
    prev = getattr(_SCREEN, "tech", False)
    _SCREEN.tech = tech
    p.save()
    try:
        p.setTransform(M, True)
        VCP.paint_children(p, nodes, opacity, skip, _screen_node)
    finally:
        p.restore()
        _SCREEN.tech = prev


def _tech_ink(p: QPainter, n: dict, path, op: float) -> bool:
    """En pantalla, la entidad exacta de una capa técnica: trazo azul fino de grosor fijo en pantalla (la
    construcción, discontinua). True si la ha pintado."""
    if not getattr(_SCREEN, "tech", False) or not n.get("sketch"):
        return False
    import vector_technical as VTE
    papers = getattr(_SCREEN, "papers", ())
    if p.device() is not getattr(_SCREEN, "on", None):          # en una imagen aparte (una capa con opacidad) no se sabe dónde cae
        ink = papers[0][1] if papers else VTE.screen_ink()
    else:
        at = p.transform().map(path.boundingRect().center())
        ink = next((c for r, c in papers if r.contains(at)), None) or VTE.screen_ink()
    pen = QPen(qcolor(ink), 1.5)
    pen.setCosmetic(True)
    if n["sketch"].get("construction"):
        pen.setDashPattern([5, 4])
    elif (n.get("style") or {}).get("dash"):                  # los trazos que lleva guardados (los pliegues de una chapa)
        dash = n["style"]["dash"]
        pen.setDashPattern([max(0.5, v / 1.5) for v in (dash if len(dash) % 2 == 0 else dash * 2)])
    p.setOpacity(op)
    p.strokePath(path, pen)
    return True


def render_image(doc: dict, artboard: int | None = 0, scale: float = 1.0, transparent: bool = False) -> QImage:
    """La mesa (o todo lo dibujado) como imagen ARGB."""
    import vector_svg as VS
    if artboard is not None and 0 <= artboard < len(doc["artboards"]):
        ab = doc["artboards"][artboard]
        x, y, w, h, bg = ab["x"], ab["y"], ab["w"], ab["h"], ab.get("bg")
    else:
        b = VS.content_bbox(doc) or (0, 0, 100, 100)
        x, y, w, h, bg = b[0], b[1], b[2] - b[0], b[3] - b[1], None
    W, H = max(1, round(w * scale)), max(1, round(h * scale))
    if W * H > 16000 * 16000:
        raise ValueError("La imagen sería demasiado grande")
    img = QImage(W, H, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent if transparent or not bg else qcolor(bg))
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    p.scale(scale, scale)
    p.translate(-x, -y)
    paint_document(p, doc)
    p.end()
    return img


def export_png(doc: dict, path: str, artboard: int | None = 0, scale: float = 1.0, transparent: bool = False,
               dpi: float = 0.0) -> str:
    img = render_image(doc, artboard, scale, transparent)
    if dpi > 0:
        m = round(dpi / 0.0254)
        img.setDotsPerMeterX(m)
        img.setDotsPerMeterY(m)
    if not img.save(path, "PNG"):
        raise OSError(f"No se pudo guardar {path}")
    return path


# ------------------------------------------------------------------ selección por clic

def hit_test(doc: dict, x: float, y: float, tol: float, deep: bool = False, skip_locked: bool = True):
    """Lo más alto bajo el punto: id del objeto de primer nivel de su capa (o el más profundo con deep)."""
    pt = QPointF(x, y)
    found = None

    def rec(n, m, top_id):
        nonlocal found
        if not n.get("visible", True) or (skip_locked and n.get("locked")):
            return
        mm = VG.mul(m, n.get("transform", VM.IDENTITY))
        if n["type"] == "group":
            solid = deep and n.get("warp") and not n["warp"].get("editing")      # lo deformado se coge entero: se rehace del original
            before, found = found, None if solid else found
            for c in n.get("children", ()):
                rec(c, mm, None if deep else (top_id or c["id"]))
            if solid:
                found = n["id"] if found else before
            return
        qt = qtransform(mm)
        path = qt.map(node_qpath(n))
        st = n.get("style") or {}
        hit = False
        if n["type"] == "raster":  # se coge por lo pintado (alfa), no por la caja
            import vector_raster as VRA
            lx, ly = VG.apply(VG.inv(mm), x, y)
            if VRA.alpha_at(n, lx, ly) > 16:
                found = n["id"] if deep else (top_id or n["id"])
            return
        if n["type"] == "text":  # un texto se coge por su caja, no solo por el trazo de las letras
            hit = qt.map(QPolygonF(text_qpath(n).boundingRect())).containsPoint(pt, Qt.OddEvenFill)
        elif n["type"] == "image" or (st.get("fill") and n["type"] != "line"):
            hit = path.contains(pt)
        if not hit:
            sw = 0.0
            if st.get("stroke"):
                dc = VG.decompose(mm)
                sw = st.get("stroke_w", 1.0) * (abs(dc["sx"]) + abs(dc["sy"])) / 2
            s = QPainterPathStroker()
            s.setWidth(max(sw, 0.0) + 2 * tol)
            hit = s.createStroke(path).contains(pt)
        if hit:
            found = top_id if (top_id and not deep) else n["id"]

    for lay in VM.layers(doc):
        if not lay.get("visible", True) or (skip_locked and lay.get("locked")):
            continue
        for c in lay.get("children", ()):
            rec(c, lay.get("transform", VM.IDENTITY), None if deep else c["id"])
    return found

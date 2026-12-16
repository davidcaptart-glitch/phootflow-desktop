"""VECTOR: composición por capas — grupos aislados, modos de fusión, máscaras y recorte (ILLUSTRATION fase 2).

`vector_render.paint_node` llama aquí cuando un nodo no se puede pintar directamente:

- **Grupo aislado**: un grupo con opacidad < 1, fusión distinta de «normal» o máscara se pinta entero en una
  imagen aparte y se compone una sola vez (antes la opacidad se multiplicaba en cada hijo y dos trazos solapados
  dentro de una capa al 50 % se veían más oscuros en el cruce). Vale para todos los documentos, también los que ya
  existían (decisión de David, 15-12-2026).
- **Fusión** (`n["blend"]`, en cualquier nodo): los separables con `QPainter.CompositionMode`; tono, saturación,
  color y luminosidad con numpy (`edits_adjust.blend`) sobre lo que ya hay debajo.
- **Máscara** (`n["mask"]` = un nodo —forma o `raster`— en coordenadas locales del nodo): deja ver lo que cubre;
  con `"invert": True` en la máscara, lo oculta (así una máscara de pintura vacía no oculta nada y pintar en ella
  tapa).
- **Recorte a la de debajo** (`n["clip"]`): el nodo solo se ve dentro de lo pintado por el hermano anterior que no
  recorta (la «base»), con la opacidad y la fusión de la base para todo el conjunto. Sin base visible, no se ve.

Las imágenes aparte se hacen del tamaño de la caja del nodo en el dispositivo (no de toda la página) y con su
relación de píxeles.
"""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QImage, QPainter, QPixmap, QTransform

import vector_geom as VG
import vector_model as VM

QT_MODES = {
    "normal": QPainter.CompositionMode_SourceOver,
    "multiply": QPainter.CompositionMode_Multiply,
    "screen": QPainter.CompositionMode_Screen,
    "overlay": QPainter.CompositionMode_Overlay,
    "darken": QPainter.CompositionMode_Darken,
    "lighten": QPainter.CompositionMode_Lighten,
    "color_dodge": QPainter.CompositionMode_ColorDodge,
    "color_burn": QPainter.CompositionMode_ColorBurn,
    "hard_light": QPainter.CompositionMode_HardLight,
    "soft_light": QPainter.CompositionMode_SoftLight,
    "difference": QPainter.CompositionMode_Difference,
    "exclusion": QPainter.CompositionMode_Exclusion,
}
NONSEP = ("hue", "saturation", "color", "luminosity")
BLEND_MODES = {"normal": "Normal", "multiply": "Multiplicar", "screen": "Trama", "overlay": "Superponer",
               "darken": "Oscurecer", "lighten": "Aclarar", "color_dodge": "Sobreexponer color",
               "color_burn": "Subexponer color", "hard_light": "Luz fuerte", "soft_light": "Luz suave",
               "difference": "Diferencia", "exclusion": "Exclusión", "hue": "Tono", "saturation": "Saturación",
               "color": "Color", "luminosity": "Luminosidad"}
MAX_LAYER_PX = 8192 * 8192   # una capa aparte más grande se pinta sin aislar (no se cae por memoria)


VECTOR_SHAPES = ("rect", "ellipse", "polygon", "line", "path", "text", "brush")


def is_raster_device(p: QPainter) -> bool:
    """¿Pinta en píxeles (pantalla, PNG)? En PDF e impresora las capas aparte convertirían el vector en imagen."""
    return isinstance(p.device(), (QImage, QPixmap))


def _shape_path(n: dict):
    import vector_render as VR
    return VR.qtransform(n.get("transform", VM.IDENTITY)).map(VR.node_qpath(n))


def _all_vector(n: dict) -> bool:
    return all(x.get("type") in VECTOR_SHAPES + ("group",) for x, _, _ in VM.walk(n))


def _outline_path(n: dict):
    """Contorno de lo que dibuja el nodo (un grupo: la unión de sus hijos), en las coordenadas del padre."""
    import vector_render as VR
    if n.get("type") in VECTOR_SHAPES:
        return _shape_path(n)
    return VR.subs_qpath(VG.world_subs(n), "nonzero")


def vector_clip(p: QPainter, n: dict) -> bool:
    """Fuera de la pantalla (PDF): la máscara de forma como trazado de recorte. False si no se puede."""
    mk = n.get("mask")
    if not mk or not mk.get("visible", True):
        return True
    if mk.get("type") not in VECTOR_SHAPES:
        return False
    from PySide6.QtGui import QPainterPath
    path = _shape_path(mk)
    if mk.get("invert"):
        big = QPainterPath()
        big.addRect(path.boundingRect().adjusted(-1e6, -1e6, 1e6, 1e6))
        path = big.subtracted(path)
    p.setClipPath(path, Qt.IntersectClip)
    return True


def blend_of(n: dict) -> str:
    b = n.get("blend") or "normal"
    return b if b in BLEND_MODES else "normal"


def needs_layer(n: dict, opacity: float) -> bool:
    """¿Hay que pintar el nodo en una imagen aparte?"""
    if n.get("mask"):
        return True
    b = blend_of(n)
    if n.get("type") == "group":
        return b != "normal" or float(n.get("opacity", 1.0)) < 0.999
    if b in NONSEP:
        return True
    # fusión separable en una hoja: hace falta aislar si rellena y traza (el trazo no debe fundirse con su relleno)
    st = n.get("style") or {}
    return b != "normal" and bool(st.get("fill")) and bool(st.get("stroke"))


# ------------------------------------------------------------------ cajas
def _qt_list(t: QTransform) -> list[float]:
    return [t.m11(), t.m12(), t.m21(), t.m22(), t.dx(), t.dy()]


def _device_logical(p: QPainter):
    dev = p.device()
    dpr = float(dev.devicePixelRatioF()) if hasattr(dev, "devicePixelRatioF") else 1.0
    return dpr, QRectF(0, 0, dev.width() / dpr, dev.height() / dpr)


def node_box(p: QPainter, n: dict) -> QRectF | None:
    """Caja del nodo en coordenadas lógicas del dispositivo (con un margen para trazos y suavizado)."""
    _, devr = _device_logical(p)
    if n.get("symmetry") or any(c.get("symmetry") for c, _, _ in VM.walk(n) if c is not n):
        box = None   # las copias de la simetría no están en la caja: todo el dispositivo
    else:
        try:
            m = _qt_list(p.worldTransform())
            b = VG.node_bbox(n, m)
        except Exception:  # noqa: BLE001
            b = None
        if b is None:
            return None
        sc = math.sqrt(abs(m[0] * m[3] - m[1] * m[2])) or 1.0
        hw = 0.0
        for x, _, _ in VM.walk(n):
            st = x.get("style") or {}
            if st.get("stroke"):
                hw = max(hw, float(st.get("stroke_w", 1.0)) * (2 if st.get("join") == "miter" else 1))
        pad = hw * sc + 3
        box = QRectF(b[0] - pad, b[1] - pad, b[2] - b[0] + 2 * pad, b[3] - b[1] + 2 * pad)
    r = devr if box is None else box.intersected(devr)
    if p.hasClipping():
        r = r.intersected(p.clipBoundingRect() if p.worldTransform().isIdentity()
                          else p.worldTransform().mapRect(p.clipBoundingRect()))
    return r if r.width() > 0 and r.height() > 0 else None


class Layer:
    """Imagen aparte alineada con el dispositivo de `p` en la caja `r` (lógica)."""

    def __init__(self, p: QPainter, r: QRectF):
        self.dpr, _ = _device_logical(p)
        x0, y0 = math.floor(r.left() * self.dpr), math.floor(r.top() * self.dpr)
        x1, y1 = math.ceil(r.right() * self.dpr), math.ceil(r.bottom() * self.dpr)
        self.px = (x0, y0, max(1, x1 - x0), max(1, y1 - y0))
        self.img = QImage(self.px[2], self.px[3], QImage.Format_ARGB32_Premultiplied)
        self.img.setDevicePixelRatio(self.dpr)
        self.img.fill(Qt.transparent)
        self.world = QTransform(p.worldTransform())
        self.hints = p.renderHints()

    def painter(self) -> QPainter:
        q = QPainter(self.img)
        q.setRenderHints(self.hints)
        q.setTransform(self.world * QTransform.fromTranslate(-self.px[0] / self.dpr, -self.px[1] / self.dpr))
        return q

    def blank(self) -> "Layer":
        o = Layer.__new__(Layer)
        o.dpr, o.px, o.world, o.hints = self.dpr, self.px, self.world, self.hints
        o.img = QImage(self.img.size(), QImage.Format_ARGB32_Premultiplied)
        o.img.setDevicePixelRatio(self.dpr)
        o.img.fill(Qt.transparent)
        return o

    def compose(self, p: QPainter, opacity: float, mode: str) -> None:
        """Pinta la capa sobre `p` con opacidad y fusión."""
        if mode in NONSEP:
            if _nonsep(p, self, opacity, mode):
                return
            mode = "normal"
        p.save()
        p.resetTransform()
        p.setOpacity(opacity)
        p.setCompositionMode(QT_MODES.get(mode, QPainter.CompositionMode_SourceOver))
        p.drawImage(QPointF(self.px[0] / self.dpr, self.px[1] / self.dpr), self.img)
        p.restore()


# ------------------------------------------------------------------ fusión no separable (numpy)
def _rgba(img: QImage) -> np.ndarray:
    im = img.convertToFormat(QImage.Format_RGBA8888_Premultiplied)
    w, h = im.width(), im.height()
    a = np.frombuffer(im.constBits(), np.uint8, count=im.bytesPerLine() * h).reshape(h, im.bytesPerLine())
    return a[:, : w * 4].reshape(h, w, 4).astype(np.float32) / 255.0


def _backdrop(p: QPainter, x, y, w, h) -> QImage | None:
    dev = p.device()
    try:
        if isinstance(dev, QImage):
            return dev.copy(x, y, w, h)
        if isinstance(dev, QPixmap):
            return dev.copy(x, y, w, h).toImage()
    except Exception:  # noqa: BLE001
        return None
    return None


def _nonsep(p: QPainter, layer: Layer, opacity: float, mode: str) -> bool:
    """Tono/saturación/color/luminosidad: lee lo de debajo, mezcla con numpy y lo escribe de vuelta."""
    import edits_adjust as EA
    x, y, w, h = layer.px
    bd = _backdrop(p, x, y, w, h)
    if bd is None or bd.isNull():
        return False
    B = _rgba(bd)
    S = _rgba(layer.img)
    ab, as_ = B[..., 3:], S[..., 3:] * opacity
    cb = np.where(ab > 0, B[..., :3] / np.maximum(ab, 1e-6), 0)
    cs = np.where(S[..., 3:] > 0, S[..., :3] / np.maximum(S[..., 3:], 1e-6), 0)
    mixed = np.clip(EA.blend(cb, cs, mode), 0, 1)
    cs2 = (1 - ab) * cs + ab * mixed                     # W3C: con fondo transparente queda el color de arriba
    ao = as_ + ab * (1 - as_)
    co = cs2 * as_ + B[..., :3] * (1 - as_)              # premultiplicado
    out = np.concatenate([co, ao], -1)
    buf = np.ascontiguousarray(np.clip(np.rint(out * 255), 0, 255).astype(np.uint8))
    img = QImage(buf.data, w, h, w * 4, QImage.Format_RGBA8888_Premultiplied).copy()
    img.setDevicePixelRatio(layer.dpr)
    p.save()
    p.resetTransform()
    p.setOpacity(1.0)
    p.setCompositionMode(QPainter.CompositionMode_Source)
    p.drawImage(QPointF(x / layer.dpr, y / layer.dpr), img)
    p.restore()
    return True


# ------------------------------------------------------------------ pintar
def apply_mask(q: QPainter, layer: Layer, n: dict, paint_content) -> None:
    """Deja en `layer` solo lo que cubre la máscara del nodo (o lo que no cubre, con invert)."""
    mk = n.get("mask")
    if not mk or not mk.get("visible", True):
        return
    ml = layer.blank()
    mq = ml.painter()
    mq.setTransform(QTransform(q.transform()))
    paint_content(mq, dict(mk, blend="normal", opacity=1.0, mask=None), 1.0)
    mq.end()
    q.save()
    q.resetTransform()
    q.setOpacity(1.0)
    q.setCompositionMode(QPainter.CompositionMode_DestinationOut if mk.get("invert")
                         else QPainter.CompositionMode_DestinationIn)
    q.drawImage(QPointF(0, 0), ml.img)   # misma caja que la capa
    q.restore()


def paint_isolated(p: QPainter, n: dict, opacity: float, content) -> bool:
    """Pinta `n` en una capa aparte y la compone. `content(q)` pinta el contenido con la matriz del nodo ya puesta.
    False si no se pudo aislar (caja vacía: no hay nada que ver)."""
    r = node_box(p, n)
    if r is None:
        return True
    layer = Layer(p, r)
    if layer.px[2] * layer.px[3] > MAX_LAYER_PX:
        return False
    q = layer.painter()
    q.setTransform(VR_q(n.get("transform", VM.IDENTITY)), True)
    content(q)
    apply_mask(q, layer, n, lambda mq, mk, op: _paint_leaf_or_group(mq, mk, op))
    q.end()
    layer.compose(p, opacity * float(n.get("opacity", 1.0)), blend_of(n))
    return True


def paint_clip_run(p: QPainter, base: dict, clipped: list, opacity: float, skip, paint_node) -> None:
    """La base y los que la recortan: el conjunto con la opacidad y la fusión de la base."""
    if not is_raster_device(p) and _all_vector(base):   # PDF: recortar con el contorno de la base (sigue en vector)
        paint_node(p, base, opacity, skip)
        p.save()   # el trazado de la base está en las coordenadas del padre, que son las de `p`
        p.setClipPath(_outline_path(base), Qt.IntersectClip)
        for c in clipped:
            paint_node(p, dict(c, clip=False), opacity * float(base.get("opacity", 1.0)), skip)
        p.restore()
        return
    r = node_box(p, base)
    if r is None:
        return
    layer = Layer(p, r)
    q = layer.painter()
    paint_node(q, dict(base, opacity=1.0, blend="normal"), 1.0, skip)
    inner = layer.blank()
    iq = inner.painter()
    for c in clipped:
        paint_node(iq, dict(c, clip=False), 1.0, skip)
    iq.end()
    q.save()
    q.resetTransform()
    q.setCompositionMode(QPainter.CompositionMode_SourceAtop)
    q.drawImage(QPointF(0, 0), inner.img)
    q.restore()
    q.end()
    layer.compose(p, opacity * float(base.get("opacity", 1.0)), blend_of(base))


def paint_children(p: QPainter, children: list, opacity: float, skip, paint_node) -> None:
    """Hijos de un grupo, en orden, con los recortes (`clip`) agrupados sobre su base."""
    i, kids = 0, list(children)
    while i < len(kids):
        c = kids[i]
        if c.get("clip"):          # recorte sin base (el primero del grupo): no se ve
            i += 1
            continue
        j = i + 1
        while j < len(kids) and kids[j].get("clip"):
            j += 1
        run = [k for k in kids[i + 1:j] if k.get("visible", True) and not (skip and k["id"] in skip)]
        if run and c.get("visible", True) and not (skip and c["id"] in skip):
            paint_clip_run(p, c, run, opacity, skip, paint_node)
        else:
            paint_node(p, c, opacity, skip)
        i = j


def _paint_leaf_or_group(q, n, op):
    import vector_render as VR
    VR.paint_node(q, n, op)


def VR_q(m):
    import vector_render as VR
    return VR.qtransform(m)

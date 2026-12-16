"""VECTOR: efectos de apariencia editables — sombra, sombra interior, resplandor exterior e interior y desenfoque.

Un nodo (forma, texto, pincel, imagen, grupo o capa) lleva `n["fx"]` = lista de efectos, que **no cambian la
geometría**: se pintan encima del dibujo de siempre, se editan, se apagan (`on`) y se quitan cuando se quiera.

    {"type": "shadow",       "on": True, "dx": 6, "dy": 6, "blur": 8, "spread": 0, "color": "#000000", "opacity": .5}
    {"type": "inner_shadow", "on": True, "dx": 3, "dy": 3, "blur": 6, "spread": 0, "color": "#000000", "opacity": .5}
    {"type": "glow",         "on": True, "blur": 10, "spread": 0, "color": "#FFD000", "opacity": .8}
    {"type": "inner_glow",   "on": True, "blur": 8, "color": "#FFFFFF", "opacity": .7}
    {"type": "blur",         "on": True, "blur": 4}

Medidas en unidades del documento (px a 96 ppp), como el grosor del trazo: escalan con el objeto y con el zoom. El
desplazamiento de las sombras va en los ejes de la página (la luz no gira con el objeto). `blur` = radio (≈ 2 σ).

Pintar (`paint`): el nodo sin efectos en una imagen aparte (`vector_compose.Layer`, también en PDF: allí sale a los
ppp del PDF), los efectos desde su transparencia con OpenCV, y el conjunto con la opacidad y la fusión del nodo.
Las ops (`set_fx`, `add`, `remove`, `update`) pasan por el historial y nunca cambian una lista en su sitio.
"""
from __future__ import annotations

import copy
import math

import cv2
import numpy as np

TYPES = {"shadow": "Sombra", "inner_shadow": "Sombra interior", "glow": "Resplandor exterior",
         "inner_glow": "Resplandor interior", "blur": "Desenfoque"}
DEFAULTS = {
    "shadow": {"dx": 6.0, "dy": 6.0, "blur": 8.0, "spread": 0.0, "color": "#000000", "opacity": 0.5},
    "inner_shadow": {"dx": 3.0, "dy": 3.0, "blur": 6.0, "spread": 0.0, "color": "#000000", "opacity": 0.5},
    "glow": {"blur": 10.0, "spread": 0.0, "color": "#FFD000", "opacity": 0.8},
    "inner_glow": {"blur": 8.0, "color": "#FFFFFF", "opacity": 0.7},
    "blur": {"blur": 4.0},
}
OUTER = ("shadow", "glow")          # debajo del dibujo
INNER = ("inner_shadow", "inner_glow")  # dentro del dibujo
LIMITS = {"dx": (-2000.0, 2000.0), "dy": (-2000.0, 2000.0), "blur": (0.0, 500.0), "spread": (0.0, 500.0),
          "opacity": (0.0, 1.0)}


# ------------------------------------------------------------------ datos
def clean(e: dict) -> dict | None:
    """Un efecto válido con todas sus claves (las que falten, de DEFAULTS), o None si no es de un tipo conocido.
    Las claves que no conoce se conservan."""
    if not isinstance(e, dict) or e.get("type") not in TYPES:
        return None
    out = dict(e)
    out["on"] = bool(e.get("on", True))
    for k, v in DEFAULTS[e["type"]].items():
        val = e.get(k, v)
        if k == "color":
            val = val if isinstance(val, str) and val.startswith("#") and len(val) in (7, 9) else v
        else:
            try:
                val = float(val)
            except (TypeError, ValueError):
                val = v
            if not math.isfinite(val):
                val = v
            lo, hi = LIMITS[k]
            val = max(lo, min(hi, val))
        out[k] = val
    return out


def new(kind: str, **kw) -> dict:
    if kind not in TYPES:
        raise ValueError(f"efecto desconocido: {kind}")
    return clean({"type": kind, "on": True, **DEFAULTS[kind], **kw})


def effects(n: dict) -> list[dict]:
    """Los efectos del nodo, limpios (los de tipo desconocido se saltan al pintar)."""
    return [c for c in (clean(e) for e in (n.get("fx") or ())) if c is not None]


def active(n: dict) -> list[dict]:
    return [e for e in effects(n) if e["on"] and _visible(e)]


def _visible(e: dict) -> bool:
    if e["type"] == "blur":
        return e["blur"] > 0.01
    return e["opacity"] > 0.001


def pad(n: dict) -> float:
    """Cuánto pueden salirse los efectos de la caja del dibujo (unidades del documento)."""
    out = 0.0
    for e in active(n):
        if e["type"] in ("shadow", "glow", "blur"):
            out = max(out, abs(e.get("dx", 0.0)) + abs(e.get("dy", 0.0)) + e.get("spread", 0.0) + 1.5 * e["blur"])
    return out


# ------------------------------------------------------------------ ops (historial)
def set_fx(tx, doc: dict, ids, fx: list | None) -> int:
    """Pone la misma lista de efectos a los nodos `ids` (None o [] los quita). Devuelve cuántos cambió."""
    import vector_model as VM
    fx = [c for c in (clean(e) for e in (fx or ())) if c is not None]
    k = 0
    for i in ids:
        got = VM.find(doc, i)
        if not got:
            continue
        n = got[0]
        if fx:
            if n.get("fx") != fx:
                tx.set(n, "fx", copy.deepcopy(fx))
                k += 1
        elif "fx" in n:
            tx.unset(n, "fx")
            k += 1
    return k


def add(tx, doc: dict, ids, kind: str, **kw) -> int:
    """Añade un efecto a cada nodo (al final de su lista: se pinta encima de los de su grupo)."""
    import vector_model as VM
    e = new(kind, **kw)
    k = 0
    for i in ids:
        got = VM.find(doc, i)
        if got:
            tx.set(got[0], "fx", [copy.deepcopy(x) for x in (got[0].get("fx") or [])] + [copy.deepcopy(e)])
            k += 1
    return k


def update(tx, doc: dict, ids, index: int, **kw) -> int:
    """Cambia claves del efecto n.º `index` de cada nodo (si lo tiene)."""
    import vector_model as VM
    k = 0
    for i in ids:
        got = VM.find(doc, i)
        if not got:
            continue
        lst = [copy.deepcopy(x) for x in (got[0].get("fx") or [])]
        if 0 <= index < len(lst):
            c = clean({**lst[index], **kw})
            if c is not None and c != lst[index]:
                lst[index] = c
                tx.set(got[0], "fx", lst)
                k += 1
    return k


def remove(tx, doc: dict, ids, index: int | None = None) -> int:
    """Quita el efecto n.º `index` (None = todos)."""
    import vector_model as VM
    k = 0
    for i in ids:
        got = VM.find(doc, i)
        if not got or not got[0].get("fx"):
            continue
        n = got[0]
        lst = [copy.deepcopy(x) for x in n["fx"]]
        if index is None:
            lst = []
        elif 0 <= index < len(lst):
            del lst[index]
        else:
            continue
        if lst:
            tx.set(n, "fx", lst)
        else:
            tx.unset(n, "fx")
        k += 1
    return k


def move(tx, doc: dict, ids, index: int, to: int) -> int:
    """Cambia el orden de un efecto en la lista."""
    import vector_model as VM
    k = 0
    for i in ids:
        got = VM.find(doc, i)
        if not got:
            continue
        lst = [copy.deepcopy(x) for x in (got[0].get("fx") or [])]
        if 0 <= index < len(lst) and 0 <= to < len(lst) and index != to:
            lst.insert(to, lst.pop(index))
            tx.set(got[0], "fx", lst)
            k += 1
    return k


# ------------------------------------------------------------------ pintar
def _rgba01(color: str) -> tuple[float, float, float, float]:
    c = color.lstrip("#")
    r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    a = int(c[6:8], 16) if len(c) == 8 else 255
    return r / 255.0, g / 255.0, b / 255.0, a / 255.0


def _gauss(a: np.ndarray, radius_px: float) -> np.ndarray:
    s = radius_px / 2.0
    if s < 0.3:
        return a
    return cv2.GaussianBlur(a, (0, 0), sigmaX=s, sigmaY=s, borderType=cv2.BORDER_CONSTANT)


def _shift(a: np.ndarray, dx: float, dy: float) -> np.ndarray:
    if abs(dx) < 1e-3 and abs(dy) < 1e-3:
        return a
    M = np.float32([[1, 0, dx], [0, 1, dy]])
    return cv2.warpAffine(a, M, (a.shape[1], a.shape[0]), flags=cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=0)


def _grow(a: np.ndarray, r: float) -> np.ndarray:
    if r < 0.5:
        return a
    k = int(round(r))
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * k + 1, 2 * k + 1))
    return cv2.dilate(a, ker)


def _over(top: np.ndarray, bottom: np.ndarray) -> np.ndarray:
    """Composición «encima» en premultiplicado (H, W, 4) float."""
    return top + bottom * (1.0 - top[..., 3:4])


def _colored(alpha: np.ndarray, color: str, opacity: float) -> np.ndarray:
    r, g, b, a = _rgba01(color)
    al = np.clip(alpha, 0, 1) * (opacity * a)
    return np.stack([al * r, al * g, al * b, al], -1)


def apply(rgba: np.ndarray, fx: list[dict], scale: float, offset_map) -> np.ndarray:
    """Los efectos sobre una imagen premultiplicada float (H, W, 4) en 0..1. `scale` = píxeles por unidad del
    documento; `offset_map(dx, dy)` → desplazamiento en píxeles (los ejes de la página en la imagen)."""
    content = rgba
    for e in fx:   # el desenfoque cambia el propio dibujo (y lo que salga de él)
        if e["type"] == "blur":
            content = np.dstack([_gauss(content[..., i], e["blur"] * scale) for i in range(4)])
    A = content[..., 3]
    below = np.zeros_like(content)
    for e in fx:
        if e["type"] not in OUTER:
            continue
        dx, dy = offset_map(e.get("dx", 0.0), e.get("dy", 0.0))
        m = _gauss(_grow(_shift(A, dx, dy), e.get("spread", 0.0) * scale), e["blur"] * scale)
        below = _over(_colored(m, e["color"], e["opacity"]), below)
    out = _over(content, below)
    for e in fx:
        if e["type"] not in INNER:
            continue
        if e["type"] == "inner_shadow":
            dx, dy = offset_map(e["dx"], e["dy"])
            hole = 1.0 - _shift(A, dx, dy)
            m = _gauss(_grow(hole, e.get("spread", 0.0) * scale), e["blur"] * scale)
        else:  # resplandor interior: luz que entra desde el borde
            m = 1.0 - _gauss(A, e["blur"] * scale)
            m = np.clip(m * 2.0, 0, 1)
        m = np.clip(m, 0, 1) * A    # solo dentro del dibujo
        lay = _colored(m, e["color"], e["opacity"])
        # «encima, solo donde hay dibujo» (atop): el alfa no crece
        out = np.concatenate([lay[..., :3] + out[..., :3] * (1.0 - lay[..., 3:4]), out[..., 3:4]], -1)
    return np.clip(out, 0.0, 1.0)


def paint(p, n: dict, opacity: float, skip=None) -> bool:
    """Pinta el nodo con sus efectos sobre `p` (en las coordenadas del padre). False si no tiene efectos activos
    o no se puede (entonces se pinta como siempre)."""
    fx = active(n)
    if not fx:
        return False
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage
    import vector_compose as VCP
    import vector_geom as VG
    import vector_render as VR

    dpr, devr = VCP._device_logical(p)
    wt = p.worldTransform()
    m = VCP._qt_list(wt)
    try:
        b = VG.node_bbox(dict(n, fx=None), m)
    except Exception:  # noqa: BLE001
        b = None
    if b is None:
        return False
    nt = VR.qtransform(n.get("transform"))
    full = nt * wt
    sc = math.sqrt(abs(full.m11() * full.m22() - full.m12() * full.m21())) or 1.0   # unidades → lógicos
    hw = 0.0
    import vector_model as VM
    for x, _, _ in VM.walk(n):
        st = x.get("style") or {}
        if st.get("stroke"):
            hw = max(hw, float(st.get("stroke_w", 1.0)) * (2 if st.get("join") == "miter" else 1))
    margin = (hw + pad(n)) * sc + 3
    box = QRectF(b[0] - margin, b[1] - margin, b[2] - b[0] + 2 * margin, b[3] - b[1] + 2 * margin)
    reach = pad(n) * sc + 3   # lo de fuera de la pantalla cuyo desenfoque llega dentro
    lim = devr.adjusted(-reach, -reach, reach, reach)
    if p.hasClipping():
        cr = p.clipBoundingRect() if wt.isIdentity() else wt.mapRect(p.clipBoundingRect())
        lim = lim.intersected(cr.adjusted(-reach, -reach, reach, reach))
    r = box.intersected(lim)
    if r.width() <= 0 or r.height() <= 0:
        return True
    layer = VCP.Layer(p, r)
    if layer.px[2] * layer.px[3] > VCP.MAX_LAYER_PX:
        return False
    q = layer.painter()
    VR.paint_node(q, dict(n, fx=None, opacity=1.0, blend="normal"), 1.0, skip)
    q.end()
    rgba = VCP._rgba(layer.img)
    pxs = sc * dpr

    def offset_map(dx, dy):
        o = wt.map(0.0, 0.0)
        t = wt.map(float(dx), float(dy))
        return (t[0] - o[0]) * dpr, (t[1] - o[1]) * dpr

    out = apply(rgba, fx, pxs, offset_map)
    h, w = out.shape[:2]
    buf = np.ascontiguousarray(np.clip(np.rint(out * 255), 0, 255).astype(np.uint8))
    img = QImage(buf.data, w, h, w * 4, QImage.Format_RGBA8888_Premultiplied).convertToFormat(
        QImage.Format_ARGB32_Premultiplied)
    img.setDevicePixelRatio(dpr)
    layer.img = img
    layer.compose(p, opacity * float(n.get("opacity", 1.0)), VCP.blend_of(n))
    return True


# ------------------------------------------------------------------ SVG
ATTR = "data-pf-fx"


def to_attr(n: dict) -> str:
    fx = effects(n)
    if not fx:
        return ""
    import json
    return json.dumps(fx, separators=(",", ":"), ensure_ascii=False)


def from_attr(s: str | None) -> list | None:
    if not s:
        return None
    import json
    try:
        v = json.loads(s)
    except ValueError:
        return None
    if not isinstance(v, list):
        return None
    out = [c for c in (clean(e) for e in v[:32]) if c is not None]
    return out or None


def svg_filter(n: dict, fid: str) -> str | None:
    """Un <filter> que otros programas entienden (sombra, resplandor exterior y desenfoque; los interiores solo
    van en `data-pf-fx`). None si no hay nada que exportar así."""
    fx = [e for e in active(n) if e["type"] in ("shadow", "glow", "blur")]
    if not fx:
        return None

    def num(v):
        return f"{v:.4g}"
    parts, merge = [], []
    src = "SourceGraphic"
    for e in fx:
        if e["type"] == "blur":
            parts.append(f'<feGaussianBlur in="SourceGraphic" stdDeviation="{num(e["blur"] / 2)}" result="src"/>')
            src = "src"
    for i, e in enumerate(fx):
        if e["type"] not in OUTER:
            continue
        r, g, b, a = _rgba01(e["color"])
        k = f"e{i}"
        parts.append(f'<feMorphology in="{"SourceAlpha" if src == "SourceGraphic" else src}" operator="dilate" '
                     f'radius="{num(e.get("spread", 0.0))}" result="{k}m"/>')
        parts.append(f'<feGaussianBlur in="{k}m" stdDeviation="{num(e["blur"] / 2)}" result="{k}b"/>')
        parts.append(f'<feOffset in="{k}b" dx="{num(e.get("dx", 0.0))}" dy="{num(e.get("dy", 0.0))}" '
                     f'result="{k}o"/>')
        col = "#{:02X}{:02X}{:02X}".format(round(r * 255), round(g * 255), round(b * 255))
        parts.append(f'<feFlood flood-color="{col}" flood-opacity="{num(e["opacity"] * a)}" result="{k}c"/>')
        parts.append(f'<feComposite in="{k}c" in2="{k}o" operator="in" result="{k}"/>')
        merge.append(k)   # el último de la lista, encima
    body = "".join(parts) + "<feMerge>" + "".join(f'<feMergeNode in="{k}"/>' for k in merge) + \
        f'<feMergeNode in="{src}"/></feMerge>'
    return (f'<filter id="{fid}" x="-50%" y="-50%" width="200%" height="200%" '
            f'color-interpolation-filters="sRGB">{body}</filter>')

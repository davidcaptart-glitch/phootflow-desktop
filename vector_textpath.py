"""VECTOR: texto sobre un trazado (QtGui, sin ventanas).

Un texto con `n["on_path"]` se escribe a lo largo de una curva en lugar de en línea recta:

    on_path = {"subs": [subtrazado], "start": 0..1, "flip": bool, "shift": px}

- `subs`: la curva, en coordenadas locales del texto (una copia: la forma de la que salió puede borrarse o
  cambiar sin romper el texto; la matriz del texto la mueve, gira y escala con él). Solo cuenta el primero.
- `start`: dónde se ancla el texto, en fracción del largo de la curva; con `align` del texto: left = empieza
  ahí, center = centrado ahí, right = acaba ahí.
- `flip`: al otro lado de la curva (y en el otro sentido): en un círculo, de fuera a dentro.
- `shift`: desplazamiento de la línea base, positivo hacia «arriba» de las letras.

Cada letra se coloca por su centro sobre la curva y se gira con la tangente. En una curva cerrada el texto da la
vuelta; en una abierta, lo que no cabe no se dibuja (`overflow`). Varias líneas se escriben seguidas. Las letras
salen del mismo `vector_render.text_font` que el texto normal (contornos a 100 px escalados).
"""
from __future__ import annotations

import copy
import json
import math
from functools import lru_cache

from PySide6.QtCore import QPointF
from PySide6.QtGui import QFontMetricsF, QPainterPath, QTransform

import vector_geom as VG
import vector_model as VM

DEFAULT = {"start": 0.0, "flip": False, "shift": 0.0}


def get(n: dict) -> dict | None:
    op = n.get("on_path") if n.get("type") == "text" else None
    if not op or not op.get("subs") or not op["subs"][0].get("nodes"):
        return None
    return op


def signature(n: dict) -> str:
    op = get(n)
    return json.dumps(op, sort_keys=True, separators=(",", ":")) if op else ""


def _sub_qpath(sub: dict, reverse: bool) -> QPainterPath:
    segs = VG.segments(sub)
    p = QPainterPath()
    if not segs:
        return p
    if reverse:
        segs = [(d, c, b, a) for a, b, c, d in reversed(segs)]
    p.moveTo(*segs[0][0])
    for p0, p1, p2, p3 in segs:
        if p1 == p0 and p2 == p3:
            p.lineTo(*p3)
        else:
            p.cubicTo(QPointF(*p1), QPointF(*p2), QPointF(*p3))
    return p


def _layout(n: dict, op: dict):
    """(curva, largo, cerrada, [(letra, centro a lo largo, ancho)], ancho total, escala) de un texto en trazado."""
    import vector_render as VR
    sub = op["subs"][0]
    closed = bool(sub.get("closed"))
    path = _sub_qpath(sub, bool(op.get("flip")))
    L = path.length()
    f = VR.text_font(n)
    fm = QFontMetricsF(f)
    k = float(n.get("size", 48)) / VR._BASE_PX
    txt = " ".join((n.get("text") or "").split("\n"))
    tr = float(n.get("tracking", 0.0)) / 1000.0 * VR._BASE_PX
    glyphs = []
    for i, ch in enumerate(txt):
        x0 = fm.horizontalAdvance(txt[:i])      # con el interletraje y el espaciado de lo anterior
        w = fm.horizontalAdvance(ch) - tr
        glyphs.append((ch, (x0 + w / 2) * k, w * k))
    total = (fm.horizontalAdvance(txt) - (tr if txt else 0.0)) * k
    return path, L, closed, glyphs, total, k, f


def _origin(op: dict, L: float, total: float, align: str) -> float:
    s = float(op.get("start", 0.0))
    s = (1.0 - s) if op.get("flip") else s
    a = s * L
    return {"center": a - total / 2, "right": a - total}.get(align, a)


def _frame(path: QPainterPath, L: float, s: float):
    """Punto y tangente unitaria a `s` del largo."""
    t = path.percentAtLength(max(0.0, min(L, s)))
    p = path.pointAtPercent(t)
    e = min(0.5, L * 1e-3)
    a = path.pointAtPercent(path.percentAtLength(max(0.0, s - e)))
    b = path.pointAtPercent(path.percentAtLength(min(L, s + e)))
    dx, dy = b.x() - a.x(), b.y() - a.y()
    d = math.hypot(dx, dy) or 1.0
    return p.x(), p.y(), dx / d, dy / d


@lru_cache(maxsize=256)
def _qpath(key: str) -> tuple[QPainterPath, int]:
    n = json.loads(key)
    op = n["on_path"]
    path, L, closed, glyphs, total, k, f = _layout(n, op)
    out = QPainterPath()
    hidden = 0
    if L <= 1e-6:
        return out, len([g for g in glyphs if not g[0].isspace()])
    s0 = _origin(op, L, total, n.get("align", "left"))
    shift = float(op.get("shift", 0.0))
    for ch, c, w in glyphs:
        s = s0 + c
        if closed:
            s %= L
        elif s < -1e-6 or s > L + 1e-6:
            hidden += 0 if ch.isspace() else 1
            continue
        if ch.isspace():
            continue
        g = QPainterPath()
        g.addText(0, 0, f, ch)
        x, y, tx, ty = _frame(path, L, s)
        # letra: escalada, centrada en su ancho y con la base desplazada; luego girada a la tangente
        m = QTransform(k, 0, 0, k, -w / 2, -shift) * QTransform(tx, ty, -ty, tx, x, y)
        out.addPath(m.map(g))
    from PySide6.QtCore import Qt
    out.setFillRule(Qt.WindingFill)
    return out, hidden


def _key(n: dict) -> str:
    keep = {k: n.get(k) for k in VM.TEXT_KEYS if k not in ("x", "y")}
    keep["on_path"] = get(n)
    return json.dumps(keep, sort_keys=True, separators=(",", ":"))


def qpath(n: dict) -> QPainterPath:
    """Contorno de las letras en coordenadas locales del texto."""
    return QPainterPath(_qpath(_key(n))[0])


def overflow(n: dict) -> int:
    """Letras que no caben en una curva abierta (no se dibujan)."""
    return _qpath(_key(n))[1] if get(n) else 0


def length(n: dict) -> float:
    op = get(n)
    return _sub_qpath(op["subs"][0], False).length() if op else 0.0


# ------------------------------------------------------------------ operaciones (con deshacer)

PATHLIKE = ("path", "rect", "ellipse", "polygon", "line")


def can_carry(n: dict | None) -> bool:
    """¿Sirve como curva para un texto? (una forma o un trazado con algún subtrazado de 2 nodos o más)."""
    if n is None or n.get("type") not in PATHLIKE:
        return False
    return any(len(s.get("nodes", [])) >= 2 for s in VG.shape_subs(n))


def _curve_in(doc: dict, path_id: str, target_world) -> dict:
    """El primer subtrazado de la forma, en las coordenadas cuya matriz al mundo es `target_world`."""
    src, _, _ = VM.find(doc, path_id)
    sub = next(s for s in VG.shape_subs(src) if len(s.get("nodes", [])) >= 2)
    m = VG.mul(VG.inv(target_world), VG.world_matrix(doc, path_id))
    return VG.transform_subs([copy.deepcopy(sub)], m)[0]


def _top_start(sub: dict) -> float:
    """Fracción del largo en el punto más alto de una curva cerrada (ahí se centra el texto al crearlo)."""
    p = _sub_qpath(sub, False)
    L = p.length()
    best, bs = None, 0.0
    for i in range(201):
        s = L * i / 200
        y = p.pointAtPercent(p.percentAtLength(s)).y()
        if best is None or y < best - 1e-9:
            best, bs = y, s
    return bs / L if L else 0.0


def put_on_path(tx, doc: dict, text_id: str | None, path_id: str, text: str = "Texto", style=None,
                defaults: dict | None = None, keep_path: bool = True) -> str | None:
    """Pone un texto sobre la curva de `path_id` (o crea uno nuevo si `text_id` es None, encima de la forma).
    En una cerrada queda centrado arriba; en una abierta, al principio. `keep_path=False` quita la forma (como
    hace Illustrator). → id del texto."""
    src, parent, _ = VM.find(doc, path_id)
    if not can_carry(src):
        return None
    if text_id is None:
        st = style if style is not None else VM.style(fill="#05070F", stroke=None)
        n = VM.text(text, 0.0, 0.0, st, **(defaults or {}))
        n["transform"] = list(VM.IDENTITY)
        sub = _curve_in(doc, path_id, VG.parent_matrix(doc, path_id))
        closed = bool(sub.get("closed"))
        n["align"] = "center" if closed else "left"
        n["on_path"] = dict(DEFAULT, subs=[sub], start=_top_start(sub) if closed else 0.0)
        n["x"], n["y"] = anchor_point(n)
        kids = parent["children"]
        tx.insert(kids, kids.index(src) + 1, n)
        out = n["id"]
    else:
        n, _, _ = VM.find(doc, text_id)
        if n is None or n.get("type") != "text":
            return None
        sub = _curve_in(doc, path_id, VG.world_matrix(doc, text_id))
        closed = bool(sub.get("closed"))
        tx.set(n, "on_path", dict(DEFAULT, subs=[sub], start=_top_start(sub) if closed else 0.0))
        tx.set(n, "align", "center" if closed else "left")
        out = text_id
    if not keep_path:
        tx.remove(parent["children"], src)
    return out


def anchor_point(n: dict) -> tuple[float, float]:
    """Punto de anclaje en la curva (coordenadas locales del texto)."""
    op = get(n)
    path = _sub_qpath(op["subs"][0], bool(op.get("flip")))
    L = path.length()
    a = (1.0 - float(op.get("start", 0))) if op.get("flip") else float(op.get("start", 0))
    x, y, _, _ = _frame(path, L, a * L)
    return float(x), float(y)


def set_params(tx, n: dict, **vals) -> None:
    """Cambia start / flip / shift (sin tocar la curva)."""
    op = get(n)
    if op is None:
        return
    new = dict(op)
    for k in ("start", "flip", "shift"):
        if k in vals and vals[k] is not None:
            new[k] = vals[k]
    new["start"] = float(new["start"]) % 1.0 if new["subs"][0].get("closed") else max(0.0, min(1.0, float(new["start"])))
    new["flip"] = bool(new["flip"])
    new["shift"] = float(new["shift"])
    if new != op:
        tx.set(n, "on_path", new)
        x, y = anchor_point(n)   # el cuadro de edición del lienzo se pone en x, y
        tx.set(n, "x", x)
        tx.set(n, "y", y)


def release(tx, doc: dict, n: dict, make_path: bool = True) -> str | None:
    """Saca el texto de la curva: vuelve a ser un texto en línea, en el punto de anclaje. Con `make_path`, la
    curva queda como un trazado sin relleno debajo (→ su id)."""
    op = get(n)
    if op is None:
        return None
    x, y = anchor_point(n)
    new_id = None
    if make_path:
        p = VM.path(copy.deepcopy(op["subs"]), VM.style(fill=None, stroke="#9AA0A6", stroke_w=1.0), "Trazado del texto")
        p["transform"] = list(n.get("transform", VM.IDENTITY))
        _, parent, _ = VM.find(doc, n["id"])
        kids = parent["children"]
        tx.insert(kids, kids.index(n), p)
        new_id = p["id"]
    tx.unset(n, "on_path")
    tx.set(n, "x", float(x))
    tx.set(n, "y", float(y))
    return new_id


def bake_scale(op: dict, s: float) -> dict:
    """La curva escalada `s` (al pasar una escala uniforme de la matriz al tamaño de letra)."""
    new = dict(op)
    new["subs"] = VG.transform_subs(op["subs"], VG.scale(s, s))
    new["shift"] = float(op.get("shift", 0.0)) * s
    return new

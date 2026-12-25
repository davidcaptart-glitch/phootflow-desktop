"""VECTOR: imán y medidas de las reglas (sin Qt).

El imán junta en `Targets` todo aquello a lo que se puede pegar un punto:
- puntos: los nodos de los trazados y las esquinas y centros de cajas de objetos y mesas (con «snap_points»);
- líneas: las guías (si se ven) y los bordes y centros de las mesas;
- la cuadrícula, cuadrada o isométrica (con «snap_grid»): un punto cae siempre en el cruce más cercano si nada más está cerca.
`snap_point` decide para un punto; `snap_delta` para una caja que se mueve (sus bordes y centro, o el punto que
se agarró). Todo en coordenadas del mundo; la tolerancia la da el lienzo (unos píxeles de pantalla / zoom).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

import snap_core as SC
import vector_geom as VG
import vector_grid as VGR
import vector_model as VM


@dataclass
class Targets:
    pts: np.ndarray = field(default_factory=lambda: np.zeros((0, 2)))
    keys: list = field(default_factory=list)  # (id, subtrazado, nodo) de cada nodo; None en puntos de cajas
    xs: list = field(default_factory=list)    # líneas verticales (x)
    ys: list = field(default_factory=list)    # líneas horizontales (y)
    grid: float = 0.0                         # lado de la celda si el imán va a la cuadrícula
    iso: tuple | None = None                  # la isométrica, en lugar de `grid` (`vector_grid.iso`)


def view_opt(doc: dict, key: str):
    return (doc.get("view") or {}).get(key, VM.VIEW_DEFAULT[key])


def targets(doc: dict, exclude_ids=(), boxes: bool = True) -> Targets:
    """Lo que hay en el documento para pegarse. exclude_ids: objetos que se están moviendo (y lo que llevan)."""
    t = Targets()
    if not view_opt(doc, "snap"):
        return t
    excl = set()
    for i in exclude_ids:
        n, _, _ = VM.find(doc, i)
        if n is not None:
            excl |= {x["id"] for x, _, _ in VM.walk(n)}
    pts, keys = [], []
    for a in doc.get("artboards", []):
        xs = [a["x"], a["x"] + a["w"] / 2, a["x"] + a["w"]]
        ys = [a["y"], a["y"] + a["h"] / 2, a["y"] + a["h"]]
        t.xs += xs
        t.ys += ys
        pts += [(x, y) for x in xs for y in ys]
        keys += [None] * 9
    if view_opt(doc, "guides"):
        for g in doc.get("guides", []):
            (t.xs if g["axis"] == "x" else t.ys).append(g["pos"])
    if view_opt(doc, "snap_points"):
        for lay in VM.layers(doc):
            if not lay.get("visible", True):
                continue
            for n, _par, _ in VM.walk(lay):
                if n is lay or n["id"] in excl or not n.get("visible", True):
                    continue
                if n.get("type") == "group":
                    continue
                m = VG.mul(VG.parent_matrix(doc, n["id"]), n.get("transform", VM.IDENTITY))
                if n.get("type") in ("path", "line", "polygon"):
                    for si, s in enumerate(VG.shape_subs(n) if n["type"] != "path" else n.get("subs", [])):
                        for ni, q in enumerate(s["nodes"]):
                            pts.append(VG.apply(m, *q["p"]))
                            keys.append((n["id"], si, ni) if n["type"] == "path" else None)
                if boxes:
                    b = VG.node_bbox(n, VG.parent_matrix(doc, n["id"]))
                    if b:
                        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
                        for p in ((b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3]), (cx, cy)):
                            pts.append(p)
                            keys.append(None)
    if pts:
        t.pts = np.asarray(pts, float)
    t.keys = keys
    if view_opt(doc, "snap_grid"):
        g = doc.get("grid") or VM.GRID_DEFAULT
        t.iso = VGR.iso(g)
        t.grid = 0.0 if t.iso else float(g["size"])
    return t


_nearest = SC.nearest          # el imán común de Graphics, Flow y Vector (G3)


def snap_point(t: Targets, x: float, y: float, tol: float, exclude_keys=frozenset()):
    """→ (x, y, líneas [(eje, valor)], punto marcado o None)."""
    if len(t.pts):
        d = np.hypot(t.pts[:, 0] - x, t.pts[:, 1] - y)
        order = np.argsort(d)
        for k in order[:16]:
            if d[k] > tol:
                break
            if t.keys[k] is not None and t.keys[k] in exclude_keys:
                continue
            px, py = float(t.pts[k, 0]), float(t.pts[k, 1])
            return px, py, [], (px, py)
    lines = []
    out = []
    cross = VGR.nearest(t.iso, x, y) if t.iso else None
    for axis, v, vals in (("x", x, t.xs), ("y", y, t.ys)):
        c = _nearest(vals, v, tol)
        if c is not None:
            lines.append((axis, c))
            out.append(c)
        elif t.grid > 0:
            out.append(round(v / t.grid) * t.grid)
        elif cross is not None:
            out.append(cross[axis == "y"])
        else:
            out.append(v)
    return out[0], out[1], lines, None


def snap_delta(t: Targets, box, dx: float, dy: float, tol: float, grab=None):
    """Caja que se mueve (dx, dy): primero el punto agarrado contra los puntos, luego bordes y centro contra las
    líneas, y si no, la esquina superior izquierda a la cuadrícula. → (dx, dy, líneas, punto marcado)."""
    if grab is not None and len(t.pts):
        gx, gy = grab[0] + dx, grab[1] + dy
        d = np.hypot(t.pts[:, 0] - gx, t.pts[:, 1] - gy)
        k = int(np.argmin(d))
        if d[k] <= tol:
            px, py = float(t.pts[k, 0]), float(t.pts[k, 1])
            return px - grab[0], py - grab[1], [], (px, py)
    if box is None:
        return dx, dy, [], None
    dx, dy, lines = SC.snap_box(box, t.xs + _box_vals(t, 0), t.ys + _box_vals(t, 1), tol, t.grid, dx, dy)
    if t.iso and not lines:                                      # el punto agarrado (o la esquina), a un cruce
        px, py = grab if grab is not None else (box[0], box[1])
        qx, qy = VGR.nearest(t.iso, px + dx, py + dy)
        dx, dy = qx - px, qy - py
    return dx, dy, lines, None


def _box_vals(t: Targets, col: int) -> list:
    """Bordes y centros de cajas de los demás objetos (los puntos sin clave), como líneas."""
    if not len(t.pts):
        return []
    mask = np.array([k is None for k in t.keys], bool)
    return t.pts[mask, col].tolist()


def snap_value(t: Targets, axis: str, v: float, tol: float) -> float:
    """Para arrastrar una guía: a los bordes y centros de objetos y mesas, o a la cuadrícula."""
    vals = [c for c in (t.xs if axis == "x" else t.ys)] + _box_vals(t, 0 if axis == "x" else 1)
    c = _nearest(vals, v, tol)
    if c is not None:
        return c
    if t.iso:
        return VGR.value(t.iso, axis, v)
    return round(v / t.grid) * t.grid if t.grid > 0 else v


# ------------------------------------------------------------------ reglas

def ruler_steps(zoom: float, min_px: float = 64.0) -> tuple[float, int]:
    """Paso entre números de la regla (en unidades del mundo) y en cuántas rayas se parte."""
    raw = min_px / max(zoom, 1e-9)
    e = math.floor(math.log10(raw))
    for m in (1, 2, 5, 10):
        step = m * 10 ** e
        if step >= raw - 1e-12:
            break
    choices = (4, 2) if m == 2 else (10, 5, 2)  # rayas en números redondos: 2 → 0,5; 5 y 10 → 1 o 2
    parts = next((k for k in choices if step / k * zoom >= 5), 1)
    return step, parts


def fmt(v: float, step: float) -> str:
    dec = 0 if step >= 1 else min(4, int(math.ceil(-math.log10(step))))
    s = f"{v:.{dec}f}"
    return "0" if s in ("-0", "-0.0") else s

"""Imán común de Graphics, Flow y Vector (sin Qt, solo números; G3).

Qué se pega a qué lo decide cada módulo (líneas de la página y de los elementos en Graphics y Flow; mesas, guías,
nodos y cajas en Vector). Aquí está cómo se pega:
- `nearest`: la línea más cercana dentro de la tolerancia (con empate, la primera de la lista);
- `snap_axis`: el borde, el centro o el otro borde de una caja contra las líneas de un eje;
- `snap_box`: los dos ejes de una caja, y la cuadrícula si nada está cerca.
"""
from __future__ import annotations


def nearest(vals, v: float, tol: float):
    """La línea de `vals` más cercana a `v` a ≤ `tol`, o None. Con empate, la primera."""
    best = None
    for c in vals:
        d = abs(c - v)
        if d <= tol and (best is None or d < abs(best - v)):
            best = c
    return best


def snap_axis(lo: float, hi: float, vals, tol: float, off: float = 0.0):
    """Borde de inicio, centro y borde final de una caja en un eje (movida `off`) contra `vals`: (desplazamiento,
    línea) del más cercano, o None. Con empate gana el primero (inicio, centro, final)."""
    best = None
    for m in (lo + off, (lo + hi) / 2 + off, hi + off):
        c = nearest(vals, m, tol)
        if c is not None and (best is None or abs(c - m) < abs(best[0])):
            best = (c - m, c)
    return best


def snap_box(box, xs, ys, tol: float, grid: float = 0.0, dx: float = 0.0, dy: float = 0.0):
    """Caja (x0, y0, x1, y1) que se mueve (dx, dy) → (dx, dy, líneas [(eje, valor)]) con el imán aplicado. Si en
    un eje nada está cerca y hay cuadrícula, su borde de inicio va a la línea de la cuadrícula más cercana."""
    out, lines = [], []
    for axis, d, lo, hi, vals in (("x", dx, box[0], box[2], xs), ("y", dy, box[1], box[3], ys)):
        best = snap_axis(lo, hi, vals, tol, d)
        if best:
            d += best[0]
            lines.append((axis, best[1]))
        elif grid > 0:
            d += round((lo + d) / grid) * grid - (lo + d)
        out.append(d)
    return out[0], out[1], lines

"""Cómo se cuenta una pieza o un ensamblaje en su árbol, sin Qt: cada croquis dentro de lo que sale de él, y las copias iguales juntas.

Solo dice dónde se enseña cada cosa: el orden y lo guardado no cambian.
"""
from __future__ import annotations

from sketch2d import geom as GE

from . import doc as D

EPS = 1e-6


def homes(part: dict, groups: list[dict] = ()) -> dict[str, str]:
    """{croquis: operación dentro de la que se enseña}: la primera que sale de él. Si un grupo tiene una y no el otro, el croquis se queda suelto."""
    ids = {f["id"]: f for f in part["features"]}
    at = {k: g["id"] for g in groups for k in g["ops"]}
    out: dict[str, str] = {}
    for f in part["features"]:
        for k in D.sketches_of(f):
            if k in ids and k not in out and k != f["id"] and ids[k]["type"] == "sketch":
                out[k] = f["id"]
    return {k: h for k, h in out.items() if at.get(k) == at.get(h)}


def shape(sk: dict) -> tuple[str, tuple]:
    """Lo que es un croquis de un vistazo: («rect», (ancho, alto)), («circles», (cuántos,)) o («», ())."""
    es = [e for e in sk["entities"] if not e.get("construction") and e["type"] != "point"]
    kinds = {e["type"] for e in es}
    if kinds == {"circle"} and len(es) > 1:
        return "circles", (len(es),)
    if kinds == {"line"} and len(es) == 4:
        ends = [(c.point(0.0), c.point(1.0)) for c in (GE.curve(sk, e) for e in es)]
        flat = [abs(p[0] - q[0]) < EPS or abs(p[1] - q[1]) < EPS for p, q in ends]
        xs, ys = ([p[i] for e in ends for p in e] for i in (0, 1))
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        corners = {(round(p[0], 5), round(p[1], 5)) for e in ends for p in e}
        if all(flat) and len(corners) == 4 and w > EPS and h > EPS:
            return "rect", (w, h)
    return "", ()


def copies(doc: dict) -> list[tuple[str, list[str]]]:
    """[(pieza, sus copias)] en el orden de la primera copia de cada una."""
    out: dict[str, list[str]] = {}
    for c in doc["copies"]:
        out.setdefault(c["part"], []).append(c["id"])
    return list(out.items())


__all__ = ["copies", "homes", "shape"]

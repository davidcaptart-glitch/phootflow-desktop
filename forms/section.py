"""La vista en sección (D-523): un plano que abre la pieza o el ensamblaje para ver cómo está por dentro. Sin Qt.

Es solo una forma de ver. Va en el documento, fuera de las piezas, para que ni su firma ni lo que se calcula, pesa o exporta cambien:

- `doc["section"]` = {`on`, `plane`: «xy», «xz», «yz», «face» o «free» (girado a mano), `axis`: hacia dónde crece la medida, `at`: la medida en mm,
  `c`: por dónde se coge, `flip`: quita el otro lado, `skip`: copias del ensamblaje que se quedan enteras}
- `doc["see"]` = {copia: cuánto tapa, de 0,1 a 1}; las opacas no están
"""
from __future__ import annotations

import copy
import math

import numpy as np

PLANES = {"xy": (0.0, 0.0, 1.0), "xz": (0.0, 1.0, 0.0), "yz": (1.0, 0.0, 0.0)}
NAMES = {"xy": "Suelo", "xz": "Frente", "yz": "Lado", "face": "Por una cara", "free": "Girado a mano"}
KEYS = ("section", "see")                    # lo del documento que solo cambia cómo se ve
LEAST = 0.1


def _vec(v, least: float = 0.0):
    try:
        q = np.array(v, float)
    except (TypeError, ValueError):
        return None
    return q if q.shape == (3,) and np.isfinite(q).all() and np.linalg.norm(q) >= least else None


def clean(s) -> dict | None:
    """Lo guardado, con la forma debida; None si no vale."""
    if not isinstance(s, dict):
        return None
    n, c = _vec(s.get("axis"), 1e-6), _vec(s.get("c"))
    at = s.get("at")
    if n is None or type(at) not in (int, float) or not math.isfinite(at):
        return None
    n = n / np.linalg.norm(n)
    skip = s.get("skip") if isinstance(s.get("skip"), list) else []
    return {**s, "on": s.get("on") is True, "plane": s["plane"] if s.get("plane") in NAMES else "free", "axis": n.tolist(), "at": float(at),
            "c": (c if c is not None else n * at).tolist(), "flip": s.get("flip") is True, "skip": [k for k in dict.fromkeys(skip) if isinstance(k, str)]}


def clean_see(d) -> dict:
    return {str(k): round(min(1.0, max(LEAST, float(v))), 2) for k, v in d.items() if type(v) in (int, float) and math.isfinite(v) and v < 1} if isinstance(d, dict) else {}


def tidy(doc: dict) -> None:
    """Al abrir: lo dañado se quita, no impide abrir."""
    for k, fn in (("section", clean), ("see", clean_see)):
        if k in doc:
            got = fn(doc.pop(k))
            if got:
                doc[k] = got


def by_plane(plane: str, box, old: dict | None = None) -> dict:
    """Por uno de los tres planos, a la mitad de lo que hay. Se quita lo de arriba, lo de delante o lo de la derecha."""
    lo, hi = np.array(box, float)
    c, n = (lo + hi) / 2, np.array(PLANES[plane])
    return {"on": True, "plane": plane, "axis": n.tolist(), "at": round(float(c @ n), 2), "c": c.tolist(), "flip": plane == "xz", "skip": list((old or {}).get("skip", []))}


def by_face(o, n, old: dict | None = None) -> dict:
    """Por una cara plana: se quita lo que queda por fuera de ella."""
    o, n = np.array(o, float), np.array(n, float)
    n = n / np.linalg.norm(n)
    return {"on": True, "plane": "face", "axis": n.tolist(), "at": float(o @ n), "c": o.tolist(), "flip": False, "skip": list((old or {}).get("skip", []))}


def moved(s: dict, at: float) -> dict:
    return {**s, "at": float(at)}


def turned(s: dict, axis, angle: float) -> dict:
    """El plano, girado `angle` radianes alrededor de `axis` por donde se coge."""
    k, n = np.array(axis, float), np.array(s["axis"])
    k = k / np.linalg.norm(k)
    m = n * math.cos(angle) + np.cross(k, n) * math.sin(angle) + k * (k @ n) * (1 - math.cos(angle))
    m /= np.linalg.norm(m)
    o = grip(s)
    return {**s, "plane": "free", "axis": m.tolist(), "at": float(m @ o), "c": o.tolist()}


def grip(s: dict) -> np.ndarray:
    """El punto del plano por donde se coge."""
    n, c = np.array(s["axis"]), np.array(s["c"])
    return c + n * (s["at"] - c @ n)


def out(s: dict) -> np.ndarray:
    """Hacia el lado que se quita."""
    return np.array(s["axis"]) * (-1.0 if s["flip"] else 1.0)


def away(s: dict | None) -> np.ndarray | None:
    """(normal, −distancia) en los ejes de la pieza: lo que da más de cero no se ve. Lo que está justo en el plano se queda."""
    if not s or not s["on"]:
        return None
    n = out(s)
    return np.append(n, -float(n @ grip(s)) - 1e-4)


def kept(a: np.ndarray | None, pts) -> np.ndarray:
    """Qué puntos quedan a la vista."""
    q = np.asarray(pts, float).reshape(-1, 3)
    return np.ones(len(q), bool) if a is None else q @ a[:3] + a[3] <= 1e-9


def same_solid(a: dict, b: dict) -> bool:
    """Si dos estados del documento solo se diferencian en cómo se ven."""
    return {k: v for k, v in a.items() if k not in KEYS} == {k: v for k, v in b.items() if k not in KEYS}


def with_section(doc: dict, s: dict | None) -> dict:
    new = copy.copy(doc)
    new.pop("section", None)
    if s:
        new["section"] = clean(s)
    return new

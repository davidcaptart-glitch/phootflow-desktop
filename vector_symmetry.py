"""VECTOR: simetría en vivo (sin Qt).

La simetría es una propiedad de un grupo o de una capa, `g["symmetry"]`:

    {"mode": "v" | "h" | "vh" | "radial" | "kaleido", "n": 2..36, "cx": x, "cy": y, "angle": grados}

- `v`: eje vertical (izquierda ↔ derecha); `h`: eje horizontal; `vh`: los dos (cuatro copias).
- `radial`: n copias giradas 360/n alrededor del centro; `kaleido`: lo mismo y cada una también reflejada (2n).
- (cx, cy) es el centro en las coordenadas del grupo (las de dentro de su `transform`); `angle` gira los ejes.

Las copias **no son nodos**: se pintan con las matrices de `transforms` después del original, así que siguen a lo
que se dibuja o se mueve dentro del grupo. No se seleccionan ni cuentan en las cajas. `expand` las convierte en nodos
de verdad (la operación con historial está en `vector_ops.expand_symmetry`).
"""
from __future__ import annotations

import json
import math

import vector_geom as VG
import vector_model as VM

MODES = {"v": "Eje vertical", "h": "Eje horizontal", "vh": "Los dos ejes", "radial": "Radial",
         "kaleido": "Caleidoscopio"}
N_MIN, N_MAX = 2, 36
ATTR = "data-pf-symmetry"


def normalize(sym) -> dict | None:
    """Simetría válida o None (desactivada). Lo que falte o sobre se corrige, nunca se lanza."""
    if not isinstance(sym, dict) or sym.get("mode") not in MODES:
        return None

    def num(k, default=0.0):
        try:
            v = float(sym.get(k, default))
        except (TypeError, ValueError):
            return default
        return v if math.isfinite(v) else default

    try:
        n = int(sym.get("n", 6))
    except (TypeError, ValueError):
        n = 6
    return {"mode": sym["mode"], "n": max(N_MIN, min(N_MAX, n)), "cx": num("cx"), "cy": num("cy"),
            "angle": num("angle") % 360.0}


def make(mode: str, cx: float, cy: float, n: int = 6, angle: float = 0.0) -> dict:
    sym = normalize({"mode": mode, "n": n, "cx": cx, "cy": cy, "angle": angle})
    if sym is None:
        raise ValueError(f"Simetría desconocida: {mode!r}")
    return sym


def _mirror(axis_deg: float) -> list[float]:
    """Reflexión respecto a una recta por el origen que forma axis_deg con el eje X."""
    a = math.radians(2 * axis_deg)
    c, s = math.cos(a), math.sin(a)
    return [c, s, s, -c, 0.0, 0.0]


def transforms(sym) -> list[list[float]]:
    """Las matrices de las copias, **sin** la identidad del original. Vacío si no hay simetría."""
    sym = normalize(sym)
    if sym is None:
        return []
    mode, n, ang = sym["mode"], sym["n"], sym["angle"]
    if mode == "v":
        local = [_mirror(90 + ang)]
    elif mode == "h":
        local = [_mirror(ang)]
    elif mode == "vh":
        local = [_mirror(90 + ang), _mirror(ang), VG.rotate(180)]
    elif mode == "radial":
        local = [VG.rotate(360.0 * k / n) for k in range(1, n)]
    else:  # kaleido: n giros del original y n giros de su reflejo
        local = [VG.rotate(360.0 * k / n) for k in range(1, n)]
        local += [VG.mul(VG.rotate(360.0 * k / n), _mirror(90 + ang)) for k in range(n)]
    return [VG.about(m, sym["cx"], sym["cy"]) for m in local]


def copies(sym) -> int:
    """Cuántas veces se ve el contenido en total (original incluido)."""
    return 1 + len(transforms(sym))


def has(node: dict) -> bool:
    return node.get("type") == "group" and normalize(node.get("symmetry")) is not None


def axes(sym, length: float) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Segmentos para dibujar las guías de los ejes (coordenadas del grupo), de largo `length` a cada lado."""
    sym = normalize(sym)
    if sym is None:
        return []
    cx, cy, ang, mode = sym["cx"], sym["cy"], sym["angle"], sym["mode"]
    if mode == "v":
        dirs = [90 + ang]
    elif mode == "h":
        dirs = [ang]
    elif mode == "vh":
        dirs = [ang, 90 + ang]
    else:
        step = 360.0 / sym["n"]
        dirs = [90 + ang + step * k for k in range(sym["n"])]
        out = []
        for d in dirs:   # radios, no rectas: con n impar la recta entera no es eje
            r = math.radians(d)
            out.append(((cx, cy), (cx + length * math.cos(r), cy + length * math.sin(r))))
        return out
    out = []
    for d in dirs:
        r = math.radians(d)
        dx, dy = length * math.cos(r), length * math.sin(r)
        out.append(((cx - dx, cy - dy), (cx + dx, cy + dy)))
    return out


def expanded_children(group: dict) -> list[dict]:
    """Los hijos nuevos que crea «Expandir»: un clon de cada hijo por copia (ids nuevos), con la matriz delante."""
    out = []
    for m in transforms(group.get("symmetry")):
        for ch in group.get("children", ()):
            c = VM.clone(ch)
            c["transform"] = VG.mul(m, c.get("transform", VM.IDENTITY))
            c["name"] = ch.get("name", "")
            out.append(c)
    return out


def to_attr(sym) -> str | None:
    sym = normalize(sym)
    return json.dumps(sym, separators=(",", ":")) if sym else None


def from_attr(text: str | None) -> dict | None:
    if not text:
        return None
    try:
        return normalize(json.loads(text))
    except (ValueError, TypeError):
        return None

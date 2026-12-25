"""VECTOR: pinturas de relleno y trazo (sin Qt).

Una pintura es:
- None: sin pintura;
- "#RRGGBB" o "#RRGGBBAA": color plano;
- un degradado, dict:
    {"type": "linear", "stops": [{"o": 0..1, "c": "#RRGGBB[AA]"}, …], "x1", "y1", "x2", "y2", "spread"}
    {"type": "radial", "stops": […], "cx", "cy", "r", "fx", "fy", "spread"[, "ry"]}
  Las coordenadas van en unidades de la caja del objeto (0..1 = de un borde al otro de su geometría, como el
  objectBoundingBox de SVG): el degradado sigue al objeto al moverlo, escalarlo o cambiar su geometría.
  «spread»: pad (por defecto), reflect o repeat. Un radial es una elipse que llena la caja como ella (r en ancho
  y en alto); con «ry» el radio vertical es otro (un círculo de verdad en un objeto que no es cuadrado).
- un patrón (solo relleno), dict con `"type": "pattern"`: su baldosa y cómo se reparte (`vector_pattern`).

Los degradados y patrones nunca se modifican en su sitio (el historial guarda referencias): cada cambio crea otro dict.
"""
from __future__ import annotations

import copy
import math

GRADIENTS = ("linear", "radial")
SPREADS = ("pad", "reflect", "repeat")


def is_grad(v) -> bool:
    return isinstance(v, dict) and v.get("type") in GRADIENTS


def is_pattern(v) -> bool:
    return isinstance(v, dict) and v.get("type") == "pattern"


def _pattern(v: dict) -> dict | None:
    """Relleno de patrón con sus claves completas y dentro de margen; None si la baldosa no vale."""
    t = v.get("tile")
    if not isinstance(t, dict) or not isinstance(t.get("children"), list):
        return None

    def num(d, k, base, lo, hi):
        try:
            f = float(d.get(k, base))
        except (TypeError, ValueError):
            return base
        return min(hi, max(lo, f)) if math.isfinite(f) else base
    x, y = num(t, "x", 0.0, -1e7, 1e7), num(t, "y", 0.0, -1e7, 1e7)
    w, h = num(t, "w", 10.0, 0.01, 1e6), num(t, "h", 10.0, 0.01, 1e6)
    if (t.get("x"), t.get("y"), t.get("w"), t.get("h")) != (x, y, w, h) or not t.get("sig"):
        import vector_pattern as VPT
        t = VPT.make_tile(x, y, w, h, t["children"], bool(t.get("clip")))
    out = {"type": "pattern", "id": str(v.get("id") or "patron"), "name": str(v.get("name") or "Patrón"), "tile": t,
           "arr": v.get("arr") if v.get("arr") in ("grid", "brick", "drop") else "grid",
           "scale": num(v, "scale", 1.0, 0.01, 100.0), "angle": num(v, "angle", 0.0, -360.0, 360.0),
           "dx": num(v, "dx", 0.0, -1e6, 1e6), "dy": num(v, "dy", 0.0, -1e6, 1e6)}
    if num(v, "opacity", 1.0, 0.0, 1.0) < 0.999:
        out["opacity"] = num(v, "opacity", 1.0, 0.0, 1.0)
    return out


def _stops(stops) -> list[dict]:
    out = []
    for s in stops or ():
        if isinstance(s, dict):
            o, c = s.get("o", 0.0), s.get("c", "#000000")
        else:
            o, c = s[0], s[1]
        out.append({"o": max(0.0, min(1.0, float(o))), "c": str(c or "#000000").upper()})
    out.sort(key=lambda s: s["o"])
    if not out:
        out = [{"o": 0.0, "c": "#FFFFFF"}, {"o": 1.0, "c": "#000000"}]
    if len(out) == 1:
        out.append({"o": 1.0, "c": out[0]["c"]})
    return out


def linear(stops, x1=0.0, y1=0.5, x2=1.0, y2=0.5, spread="pad") -> dict:
    return {"type": "linear", "stops": _stops(stops), "x1": float(x1), "y1": float(y1), "x2": float(x2),
            "y2": float(y2), "spread": spread if spread in SPREADS else "pad"}


def radial(stops, cx=0.5, cy=0.5, r=0.5, fx=None, fy=None, spread="pad", ry=None) -> dict:
    g = {"type": "radial", "stops": _stops(stops), "cx": float(cx), "cy": float(cy), "r": max(1e-6, float(r)),
         "fx": float(cx if fx is None else fx), "fy": float(cy if fy is None else fy),
         "spread": spread if spread in SPREADS else "pad"}
    if ry is not None and abs(float(ry) - g["r"]) > 1e-9:
        g["ry"] = max(1e-6, float(ry))
    return g


def ry_of(g: dict) -> float:
    return g.get("ry", g["r"])


def normalize(v):
    """Pintura leída de un archivo → forma válida (los degradados con sus claves y paradas ordenadas)."""
    if is_grad(v):
        if v["type"] == "linear":
            return linear(v.get("stops"), v.get("x1", 0), v.get("y1", 0.5), v.get("x2", 1), v.get("y2", 0.5),
                          v.get("spread", "pad"))
        return radial(v.get("stops"), v.get("cx", 0.5), v.get("cy", 0.5), v.get("r", 0.5), v.get("fx"),
                      v.get("fy"), v.get("spread", "pad"), v.get("ry"))
    if is_pattern(v):
        return _pattern(v)
    if isinstance(v, dict):
        return None
    return v


def _tile_color(nodes) -> str | None:
    """El color del primer objeto pintado de una baldosa."""
    for n in nodes:
        st = n.get("style") or {}
        c = _tile_color(n["children"]) if n.get("children") else main_color(st.get("fill")) or main_color(st.get("stroke"))
        if c:
            return c
    return None


# ------------------------------------------------------------------ colores

def rgba(c: str) -> tuple[int, int, int, int]:
    c = (c or "#000000").lstrip("#")
    if len(c) not in (6, 8):
        return 0, 0, 0, 255
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), int(c[6:8], 16) if len(c) == 8 else 255


def hexa(r, g, b, a=255) -> str:
    r, g, b, a = (max(0, min(255, round(v))) for v in (r, g, b, a))
    return f"#{r:02X}{g:02X}{b:02X}" + (f"{a:02X}" if a < 255 else "")


def color_at(g: dict, t: float) -> str:
    """Color del degradado en la posición t (0..1), interpolado entre sus paradas."""
    st = g["stops"]
    t = max(0.0, min(1.0, t))
    if t <= st[0]["o"]:
        return st[0]["c"]
    for a, b in zip(st, st[1:]):
        if t <= b["o"]:
            k = 0.0 if b["o"] - a["o"] < 1e-9 else (t - a["o"]) / (b["o"] - a["o"])
            ca, cb = rgba(a["c"]), rgba(b["c"])
            return hexa(*(ca[i] + (cb[i] - ca[i]) * k for i in range(4)))
    return st[-1]["c"]


def main_color(v) -> str | None:
    """Un color que representa la pintura (muestras, cuentagotas de color plano, paleta del documento)."""
    if is_grad(v):
        return v["stops"][0]["c"]
    if is_pattern(v):
        return _tile_color(v["tile"]["children"]) or "#808080"
    return v or None


def colors_of(v) -> list[str]:
    if is_grad(v):
        return [s["c"] for s in v["stops"]]
    if is_pattern(v):
        return [main_color(v)]
    return [v] if v else []


# ------------------------------------------------------------------ cambios (siempre devuelven otro dict)

def from_color(c: str | None, kind: str = "linear") -> dict:
    """Degradado de partida a partir de un color: del color a blanco (si es oscuro) o a negro (si es claro)."""
    c = c or "#05070F"
    r, g, b, _ = rgba(c)
    other = "#FFFFFF" if (0.299 * r + 0.587 * g + 0.114 * b) < 140 else "#05070F"
    stops = [{"o": 0.0, "c": c.upper()}, {"o": 1.0, "c": other}]
    return linear(stops) if kind == "linear" else radial(stops)


def with_type(g: dict, kind: str) -> dict:
    if g["type"] == kind:
        return copy.deepcopy(g)
    return linear(g["stops"], spread=g.get("spread", "pad")) if kind == "linear" else \
        radial(g["stops"], spread=g.get("spread", "pad"))


def with_stops(g: dict, stops) -> dict:
    n = copy.deepcopy(g)
    n["stops"] = _stops(stops)
    return n


def with_props(g: dict, **kw) -> dict:
    n = copy.deepcopy(g)
    n.update({k: float(v) if k not in ("spread", "type") else v for k, v in kw.items()})
    if n["type"] == "radial":
        n["r"] = max(1e-6, n["r"])
        if "ry" in n:
            n["ry"] = max(1e-6, n["ry"])
    return n


def reversed_grad(g: dict) -> dict:
    return with_stops(g, [{"o": 1.0 - s["o"], "c": s["c"]} for s in g["stops"]])


def add_stop(g: dict, t: float) -> tuple[dict, int]:
    """Añade una parada en t con el color que ya había ahí. → (degradado, índice de la nueva)."""
    t = max(0.0, min(1.0, t))
    stops = copy.deepcopy(g["stops"]) + [{"o": t, "c": color_at(g, t)}]
    n = with_stops(g, stops)
    idx = min(range(len(n["stops"])), key=lambda i: (abs(n["stops"][i]["o"] - t), -i))
    return n, idx


def remove_stop(g: dict, i: int) -> dict:
    if len(g["stops"]) <= 2:
        return copy.deepcopy(g)
    stops = [s for k, s in enumerate(g["stops"]) if k != i]
    return with_stops(g, stops)


def angle(g: dict, w: float = 1.0, h: float = 1.0) -> float:
    """Ángulo de un lineal en grados, medido en el objeto (caja w × h), 0 = de izquierda a derecha."""
    return math.degrees(math.atan2((g["y2"] - g["y1"]) * h, (g["x2"] - g["x1"]) * w))


def with_angle(g: dict, deg: float, w: float = 1.0, h: float = 1.0) -> dict:
    """Lineal que cruza el objeto entero en ese ángulo pasando por su centro (como el ángulo de Illustrator)."""
    a = math.radians(deg)
    dx, dy = math.cos(a), math.sin(a)
    w, h = max(w, 1e-9), max(h, 1e-9)
    half = (abs(dx) * w + abs(dy) * h) / 2  # semilongitud que cubre la caja en esa dirección
    ex, ey = dx * half / w, dy * half / h
    return with_props(g, x1=0.5 - ex, y1=0.5 - ey, x2=0.5 + ex, y2=0.5 + ey)


# ------------------------------------------------------------------ geometría

def bbox_matrix(box) -> list[float]:
    """Matriz que lleva la caja unidad a la caja del objeto (x0, y0, x1, y1). Una caja plana (una línea
    horizontal) toma el otro lado para que el degradado se siga viendo."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    if w < 1e-9 and h < 1e-9:
        w = h = 1.0
    elif w < 1e-9:
        x0, w = x0 - h / 2, h
    elif h < 1e-9:
        y0, h = y0 - w / 2, w
    return [w, 0.0, 0.0, h, x0, y0]


def handles(g: dict, box) -> dict:
    """Puntos de control del degradado en coordenadas locales del objeto."""
    a, _, _, d, e, f = bbox_matrix(box)
    tr = (lambda x, y: (a * x + e, d * y + f))
    if g["type"] == "linear":
        return {"start": tr(g["x1"], g["y1"]), "end": tr(g["x2"], g["y2"])}
    c = tr(g["cx"], g["cy"])
    return {"center": c, "radius": tr(g["cx"] + g["r"], g["cy"]), "radius_y": tr(g["cx"], g["cy"] + ry_of(g)),
            "focus": tr(g["fx"], g["fy"])}


def from_handles(g: dict, box, **pts) -> dict:
    """Mueve puntos de control (coordenadas locales) → degradado con las nuevas posiciones en la caja."""
    a, _, _, d, e, f = bbox_matrix(box)
    inv = (lambda x, y: ((x - e) / a, (y - f) / d))
    kw = {}
    if g["type"] == "linear":
        if "start" in pts:
            kw["x1"], kw["y1"] = inv(*pts["start"])
        if "end" in pts:
            kw["x2"], kw["y2"] = inv(*pts["end"])
    else:
        if "center" in pts:
            cx, cy = inv(*pts["center"])
            kw.update(cx=cx, cy=cy, fx=g["fx"] + cx - g["cx"], fy=g["fy"] + cy - g["cy"])
        cx, cy = kw.get("cx", g["cx"]), kw.get("cy", g["cy"])
        if "radius" in pts:  # el asa horizontal: con Mayús en el lienzo se mueven las dos (círculo)
            px, py = inv(*pts["radius"])
            kw["r"] = max(1e-4, math.hypot(px - cx, (py - cy) * d / a))
        if "radius_y" in pts:
            px, py = inv(*pts["radius_y"])
            kw["ry"] = max(1e-4, math.hypot((px - cx) * a / d, py - cy))
        if "focus" in pts:
            kw["fx"], kw["fy"] = inv(*pts["focus"])
    return with_props(g, **kw)


def user_to_bbox(g: dict, box, m=None) -> dict:
    """Degradado con coordenadas en el espacio del objeto (gradientUnits=userSpaceOnUse en SVG, con su
    gradientTransform m) → unidades de la caja. Con giros o escalas no uniformes en m es aproximado."""
    m = m or [1, 0, 0, 1, 0, 0]
    a, b, c, d, e, f = m
    ap = (lambda x, y: (a * x + c * y + e, b * x + d * y + f))
    ba, _, _, bd, be, bf = bbox_matrix(box)
    to = (lambda p: ((p[0] - be) / ba, (p[1] - bf) / bd))
    if g["type"] == "linear":
        x1, y1 = to(ap(g["x1"], g["y1"]))
        x2, y2 = to(ap(g["x2"], g["y2"]))
        return linear(g["stops"], x1, y1, x2, y2, g.get("spread", "pad"))
    cx, cy = to(ap(g["cx"], g["cy"]))
    fx, fy = to(ap(g["fx"], g["fy"]))
    sx, sy = math.hypot(a, b), math.hypot(c, d)  # escala de cada eje (el giro de m se pierde)
    return radial(g["stops"], cx, cy, g["r"] * sx / ba, fx, fy, g.get("spread", "pad"), ry_of(g) * sy / bd)


def radial_matrix(g: dict) -> list[float]:
    """Para pintar un radial con «ry»: escala vertical alrededor del centro (en unidades de la caja)."""
    k = ry_of(g) / g["r"]
    return [1.0, 0.0, 0.0, k, 0.0, g["cy"] * (1.0 - k)]


def bbox_transform(g: dict, m) -> dict:
    """gradientTransform de un degradado que ya va en unidades de la caja."""
    return user_to_bbox(g, (0.0, 0.0, 1.0, 1.0), m)

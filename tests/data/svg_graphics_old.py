"""Copia fija del importador SVG de Graphics de antes de G3 (graphics_online.py, 22/12/2026, líneas 380-938).

Solo para tests/test_svg_import_core.py: el importador nuevo (sobre vector_svg.parse_svg) tiene que dar lo mismo
que este con los SVG que este aceptaba. No se usa en la aplicación."""
# flake8: noqa
from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET

# --------------------------------------------------------------- SVG → vector de Graphics

NAMED = {"black": "#000000", "white": "#FFFFFF", "red": "#FF0000", "green": "#008000", "blue": "#0000FF",
         "yellow": "#FFFF00", "gray": "#808080", "grey": "#808080", "orange": "#FFA500", "purple": "#800080",
         "pink": "#FFC0CB", "gold": "#FFD700", "silver": "#C0C0C0", "brown": "#A52A2A", "navy": "#000080",
         "teal": "#008080", "lime": "#00FF00", "cyan": "#00FFFF", "magenta": "#FF00FF", "maroon": "#800000",
         "olive": "#808000", "darkgray": "#A9A9A9", "lightgray": "#D3D3D3", "transparent": "none"}

INHERIT = ("fill", "stroke", "stroke-width", "fill-rule", "fill-opacity", "stroke-opacity", "color")


class Unsupported(Exception):
    pass


def _color(v: str, current: str) -> str | None:
    """Color SVG → «#RRGGBB» (None = sin pintura)."""
    v = (v or "").strip()
    lv = v.lower()
    if not v or lv == "none":
        return None
    if lv == "currentcolor":
        return current
    if lv.startswith("url("):
        raise Unsupported("degradado")
    if lv in NAMED:
        return None if NAMED[lv] == "none" else NAMED[lv]
    if lv.startswith("#"):
        h = lv[1:]
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h[:3])
        if len(h) >= 6:
            return "#" + h[:6].upper()
        raise Unsupported(v)
    m = re.match(r"rgba?\(([^)]*)\)", lv)
    if m:
        p = [x.strip() for x in m.group(1).replace("/", ",").split(",") if x.strip()]
        vals = [round(float(x[:-1]) * 2.55) if x.endswith("%") else round(float(x)) for x in p[:3]]
        return "#" + "".join(f"{max(0, min(255, c)):02X}" for c in vals)
    raise Unsupported(v)


def _num(v, default=0.0) -> float:
    if v is None:
        return default
    m = re.match(r"\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)", str(v))
    return float(m.group(1)) if m else default


def _style(el, parent: dict) -> dict:
    st = dict(parent)
    for k in INHERIT + ("opacity", "display", "visibility"):
        if el.get(k) is not None:
            st[k] = el.get(k)
    for part in (el.get("style") or "").split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            k = k.strip()
            if k in INHERIT or k in ("opacity", "display", "visibility"):
                st[k] = v.strip()
    # la opacidad del grupo se multiplica (aproximación: se aplica a cada hijo)
    op = _num(el.get("opacity"), 1.0) if el.get("opacity") is not None else 1.0
    m = re.search(r"(?:^|;)\s*opacity\s*:\s*([^;]+)", el.get("style") or "")
    if m:
        op = _num(m.group(1), 1.0)
    st["_op"] = parent.get("_op", 1.0) * op
    st.pop("opacity", None)
    return st


def _mat_mul(a, b):
    """Matrices afines (a, b, c, d, e, f) como en SVG: a·b."""
    a0, a1, a2, a3, a4, a5 = a
    b0, b1, b2, b3, b4, b5 = b
    return (a0 * b0 + a2 * b1, a1 * b0 + a3 * b1, a0 * b2 + a2 * b3, a1 * b2 + a3 * b3,
            a0 * b4 + a2 * b5 + a4, a1 * b4 + a3 * b5 + a5)


ID = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _transform(s: str):
    m = ID
    for name, args in re.findall(r"(\w+)\s*\(([^)]*)\)", s or ""):
        v = [float(x) for x in re.findall(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", args)]
        if name == "matrix" and len(v) == 6:
            t = tuple(v)
        elif name == "translate" and v:
            t = (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0)
        elif name == "scale" and v:
            t = (v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0)
        elif name == "rotate" and v:
            a = math.radians(v[0])
            c, s_ = math.cos(a), math.sin(a)
            t = (c, s_, -s_, c, 0, 0)
            if len(v) == 3:
                t = _mat_mul(_mat_mul((1, 0, 0, 1, v[1], v[2]), t), (1, 0, 0, 1, -v[1], -v[2]))
        elif name == "skewX" and v:
            t = (1, 0, math.tan(math.radians(v[0])), 1, 0, 0)
        elif name == "skewY" and v:
            t = (1, math.tan(math.radians(v[0])), 0, 1, 0, 0)
        else:
            continue
        m = _mat_mul(m, t)
    return m


class _PathReader:
    def __init__(self, d: str):
        self.d = d
        self.i = 0

    def skip(self):
        while self.i < len(self.d) and self.d[self.i] in " \t\r\n,":
            self.i += 1

    def at_end(self):
        self.skip()
        return self.i >= len(self.d)

    def has_num(self):
        self.skip()
        return self.i < len(self.d) and self.d[self.i] in "+-.0123456789"

    _NUM = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")

    def num(self) -> float:
        self.skip()
        m = self._NUM.match(self.d, self.i)
        if not m:
            raise Unsupported("número")
        self.i = m.end()
        return float(m.group())

    def flag(self) -> int:
        self.skip()
        c = self.d[self.i:self.i + 1]
        if c not in ("0", "1"):
            raise Unsupported("bandera de arco")
        self.i += 1
        return int(c)


def _arc(x1, y1, rx, ry, phi, fa, fs, x2, y2):
    """Arco elíptico SVG → curvas cúbicas (apéndice F.6 de la especificación)."""
    if (x1, y1) == (x2, y2):
        return []
    rx, ry = abs(rx), abs(ry)
    if rx < 1e-9 or ry < 1e-9:
        return [(x1, y1, x2, y2, x2, y2)]
    p = math.radians(phi)
    cp, sp = math.cos(p), math.sin(p)
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    x1p, y1p = cp * dx + sp * dy, -sp * dx + cp * dy
    lam = x1p * x1p / (rx * rx) + y1p * y1p / (ry * ry)
    if lam > 1:
        s = math.sqrt(lam)
        rx, ry = rx * s, ry * s
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    co = math.sqrt(max(0.0, num / den)) if den else 0.0
    if fa == fs:
        co = -co
    cxp, cyp = co * rx * y1p / ry, -co * ry * x1p / rx
    cx = cp * cxp - sp * cyp + (x1 + x2) / 2
    cy = sp * cxp + cp * cyp + (y1 + y2) / 2

    def ang(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a

    t1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dt = ang((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not fs and dt > 0:
        dt -= 2 * math.pi
    elif fs and dt < 0:
        dt += 2 * math.pi
    n = max(1, math.ceil(abs(dt) / (math.pi / 2) - 1e-9))
    step = dt / n
    k = 4 / 3 * math.tan(step / 4)
    out = []
    t = t1
    for _ in range(n):
        c1, s1 = math.cos(t), math.sin(t)
        c2, s2 = math.cos(t + step), math.sin(t + step)
        e1 = (c1 - k * s1, s1 + k * c1)
        e2 = (c2 + k * s2, s2 - k * c2)
        pts = []
        for ex, ey in (e1, e2, (c2, s2)):
            X, Y = rx * ex, ry * ey
            pts += [cp * X - sp * Y + cx, sp * X + cp * Y + cy]
        out.append(tuple(pts))
        t += step
    return out


def path_segments(d: str) -> list[tuple]:
    """«d» de SVG completo (relativo, H/V/S/Q/T/A…) → segmentos absolutos M, L, C y Z."""
    r = _PathReader(d)
    segs = []
    cx = cy = sx = sy = 0.0
    last_c = None  # último punto de control (para S y T)
    last_q = None
    cmd = None
    while not r.at_end():
        ch = r.d[r.i]
        if ch.isalpha():
            cmd = ch
            r.i += 1
        elif cmd is None:
            raise Unsupported("trazado sin orden")
        rel = cmd.islower()
        C = cmd.upper()
        if C == "Z":
            segs.append(("Z",))
            cx, cy = sx, sy
            last_c = last_q = None
            cmd = None if not r.has_num() else ("l" if rel else "L")
            continue
        first = True
        while first or r.has_num():
            first = False
            ox, oy = (cx, cy) if rel else (0.0, 0.0)
            if C == "M":
                x, y = r.num() + ox, r.num() + oy
                segs.append(("M", x, y))
                cx, cy, sx, sy = x, y, x, y
                C, cmd = "L", ("l" if rel else "L")
                last_c = last_q = None
            elif C == "L":
                x, y = r.num() + ox, r.num() + oy
                segs.append(("L", x, y))
                cx, cy = x, y
                last_c = last_q = None
            elif C == "H":
                x = r.num() + (cx if rel else 0.0)
                segs.append(("L", x, cy))
                cx = x
                last_c = last_q = None
            elif C == "V":
                y = r.num() + (cy if rel else 0.0)
                segs.append(("L", cx, y))
                cy = y
                last_c = last_q = None
            elif C == "C":
                x1, y1 = r.num() + ox, r.num() + oy
                x2, y2 = r.num() + ox, r.num() + oy
                x, y = r.num() + ox, r.num() + oy
                segs.append(("C", x1, y1, x2, y2, x, y))
                cx, cy, last_c, last_q = x, y, (x2, y2), None
            elif C == "S":
                x1, y1 = (2 * cx - last_c[0], 2 * cy - last_c[1]) if last_c else (cx, cy)
                x2, y2 = r.num() + ox, r.num() + oy
                x, y = r.num() + ox, r.num() + oy
                segs.append(("C", x1, y1, x2, y2, x, y))
                cx, cy, last_c, last_q = x, y, (x2, y2), None
            elif C in ("Q", "T"):
                if C == "Q":
                    qx, qy = r.num() + ox, r.num() + oy
                else:
                    qx, qy = (2 * cx - last_q[0], 2 * cy - last_q[1]) if last_q else (cx, cy)
                x, y = r.num() + ox, r.num() + oy
                segs.append(("C", cx + 2 / 3 * (qx - cx), cy + 2 / 3 * (qy - cy),
                             x + 2 / 3 * (qx - x), y + 2 / 3 * (qy - y), x, y))
                cx, cy, last_q, last_c = x, y, (qx, qy), None
            elif C == "A":
                rx, ry, phi = r.num(), r.num(), r.num()
                fa, fs = r.flag(), r.flag()
                x, y = r.num() + ox, r.num() + oy
                for c in _arc(cx, cy, rx, ry, phi, fa, fs, x, y):
                    segs.append(("C",) + c)
                cx, cy = x, y
                last_c = last_q = None
            else:
                raise Unsupported(f"orden {cmd}")
    return segs


def _fmt(v: float) -> str:
    s = f"{v:.3f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def segments_d(segs, m=ID) -> str:
    a, b, c, d_, e, f = m

    def P(x, y):
        return f"{_fmt(a * x + c * y + e)} {_fmt(b * x + d_ * y + f)}"

    out = []
    for s in segs:
        if s[0] == "Z":
            out.append("Z")
        elif s[0] in "ML":
            out.append(f"{s[0]} {P(s[1], s[2])}")
        else:
            out.append(f"C {P(s[1], s[2])} {P(s[3], s[4])} {P(s[5], s[6])}")
    return " ".join(out)


def _shape_d(tag: str, el) -> str | None:
    g = lambda k, dv=0.0: _num(el.get(k), dv)  # noqa: E731
    k = 0.5522847498
    if tag == "path":
        return el.get("d") or None
    if tag == "rect":
        x, y, w, h = g("x"), g("y"), g("width"), g("height")
        if w <= 0 or h <= 0:
            return None
        rx = el.get("rx")
        ry = el.get("ry")
        rx = _num(rx if rx is not None else ry, 0.0)
        ry = _num(ry if ry is not None else el.get("rx"), 0.0)
        rx, ry = min(rx, w / 2), min(ry, h / 2)
        if rx <= 0 or ry <= 0:
            return f"M{x} {y}H{x + w}V{y + h}H{x}Z"
        return (f"M{x + rx} {y}H{x + w - rx}A{rx} {ry} 0 0 1 {x + w} {y + ry}V{y + h - ry}"
                f"A{rx} {ry} 0 0 1 {x + w - rx} {y + h}H{x + rx}A{rx} {ry} 0 0 1 {x} {y + h - ry}"
                f"V{y + ry}A{rx} {ry} 0 0 1 {x + rx} {y}Z")
    if tag in ("circle", "ellipse"):
        cx, cy = g("cx"), g("cy")
        rx = g("r") if tag == "circle" else g("rx")
        ry = g("r") if tag == "circle" else g("ry")
        if rx <= 0 or ry <= 0:
            return None
        ox, oy = rx * k, ry * k
        return (f"M{cx - rx} {cy}C{cx - rx} {cy - oy} {cx - ox} {cy - ry} {cx} {cy - ry}"
                f"C{cx + ox} {cy - ry} {cx + rx} {cy - oy} {cx + rx} {cy}"
                f"C{cx + rx} {cy + oy} {cx + ox} {cy + ry} {cx} {cy + ry}"
                f"C{cx - ox} {cy + ry} {cx - rx} {cy + oy} {cx - rx} {cy}Z")
    if tag == "line":
        return f"M{g('x1')} {g('y1')}L{g('x2')} {g('y2')}"
    if tag in ("polyline", "polygon"):
        v = re.findall(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", el.get("points", ""))
        if len(v) < 4:
            return None
        pts = [f"{v[i]} {v[i + 1]}" for i in range(0, len(v) - 1, 2)]
        return "M" + "L".join(pts) + ("Z" if tag == "polygon" else "")
    return None


def _with_alpha(col: str, a: float) -> str:
    a = max(0.0, min(1.0, a))
    return col if a >= 0.999 else col + f"{round(a * 255):02X}"


_NUM_RE = r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?"


def _svg_gradients(root, color: str) -> dict:
    """Degradados del SVG por id: {"type", coordenadas, "units", "gt" (gradientTransform), "stops": [{o, c}]},
    con lo heredado por href. Los que no se pueden pasar a Graphics (spreadMethod que no es pad, menos de una
    parada) quedan como None: usarlos lanza `Unsupported` (y el icono se rasteriza, como antes)."""
    raw = {}
    for e in root.iter():
        t = e.tag.split("}", 1)[-1]
        if t in ("linearGradient", "radialGradient") and e.get("id"):
            raw[e.get("id")] = (t, e)

    def attr(e, k, seen=()):
        if e.get(k) is not None:
            return e.get(k)
        ref = (e.get("{http://www.w3.org/1999/xlink}href") or e.get("href") or "").lstrip("#")
        if ref in raw and ref not in seen:
            return attr(raw[ref][1], k, seen + (ref,))
        return None

    def stops(e, seen=()):
        out = []
        for s in e:
            if s.tag.split("}", 1)[-1] != "stop":
                continue
            st = _style(s, {"stop-color": "#000000", "stop-opacity": "1"})
            for part in (s.get("style") or "").split(";"):
                if ":" in part:
                    k, v = part.split(":", 1)
                    st[k.strip()] = v.strip()
            for k in ("stop-color", "stop-opacity"):
                if s.get(k) is not None:
                    st[k] = s.get(k)
            off = (s.get("offset") or "0").strip()
            o = _num(off[:-1], 0) / 100 if off.endswith("%") else _num(off, 0)
            c = _color(st.get("stop-color", "#000000"), color) or "#000000"
            out.append({"o": min(1.0, max(out[-1]["o"] if out else 0.0, o)),
                        "c": _with_alpha(c, _num(st.get("stop-opacity"), 1.0))})
        if out:
            return out
        ref = (e.get("{http://www.w3.org/1999/xlink}href") or e.get("href") or "").lstrip("#")
        return stops(raw[ref][1], seen + (ref,)) if ref in raw and ref not in seen else []

    out = {}
    for gid, (t, e) in raw.items():
        try:
            st = stops(e)
            if (attr(e, "spreadMethod") or "pad") != "pad" or not st:
                out[gid] = None
                continue
            if len(st) == 1:
                st = [dict(st[0], o=0.0), dict(st[0], o=1.0)]
            units = attr(e, "gradientUnits") or "objectBoundingBox"

            def L(k, dv, e=e, units=units):
                v = attr(e, k)
                if v is None:
                    return dv
                v = v.strip()
                return _num(v[:-1], 0) / 100 if v.endswith("%") else _num(v, dv)
            g = {"units": units, "stops": st,
                 "gt": _transform(attr(e, "gradientTransform")) if attr(e, "gradientTransform") else ID}
            if t == "linearGradient":
                g.update(type="linear", x1=L("x1", 0.0), y1=L("y1", 0.0), x2=L("x2", 1.0), y2=L("y2", 0.0))
            else:
                cx, cy = L("cx", 0.5), L("cy", 0.5)
                g.update(type="radial", cx=cx, cy=cy, r=L("r", 0.5), fx=L("fx", cx), fy=L("fy", cy))
            out[gid] = g
        except (ValueError, TypeError, Unsupported):
            out[gid] = None
    return out


def _apply_m(m, x, y):
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


def _grad_for_graphics(g: dict, local_box, m) -> dict:
    """Degradado SVG del relleno de un trazado → `sp["grad"]` de Graphics en las coordenadas del viewbox
    (`m` = matriz del trazado al viewbox, `local_box` = su caja en coordenadas propias, para objectBoundingBox).
    Lineal: exacto con cualquier afín (el vector se lleva con la inversa traspuesta). Radial: solo si la matriz no
    deforma (Graphics no tiene radiales elípticos); si no, `Unsupported`."""
    A = g["gt"]
    if g["units"] != "userSpaceOnUse":
        x0, y0, x1, y1 = local_box
        A = _mat_mul((x1 - x0, 0, 0, y1 - y0, x0, y0), A)
    A = _mat_mul(m, A)
    a, b, c, d = A[:4]
    det = a * d - b * c
    if abs(det) < 1e-12:
        raise Unsupported("degradado plano")
    if g["type"] == "linear":
        p1, p2 = (g["x1"], g["y1"]), (g["x2"], g["y2"])
        vx, vy = p2[0] - p1[0], p2[1] - p1[1]
        vv = vx * vx + vy * vy
        if vv < 1e-18:
            raise Unsupported("degradado sin dirección")
        # t(q) = <A⁻¹q − p1, v>/|v|² → en el viewbox la dirección es n = A⁻ᵀ v / |v|²
        nx, ny = (d * vx - b * vy) / det / vv, (-c * vx + a * vy) / det / vv
        nn = nx * nx + ny * ny
        P1 = _apply_m(A, *p1)
        out = {"type": "linear", "x1": P1[0], "y1": P1[1], "x2": P1[0] + nx / nn, "y2": P1[1] + ny / nn}
    else:
        if abs((a * a + b * b) - (c * c + d * d)) > 1e-6 * max(1.0, a * a + b * b) or abs(a * c + b * d) > 1e-6 * \
                max(1.0, a * a + b * b):
            raise Unsupported("degradado radial deformado")
        C, F = _apply_m(A, g["cx"], g["cy"]), _apply_m(A, g["fx"], g["fy"])
        out = {"type": "radial", "cx": C[0], "cy": C[1], "r": g["r"] * math.sqrt(abs(det)), "fx": F[0], "fy": F[1]}
    out = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in out.items()}
    out["stops"] = [dict(s) for s in g["stops"]]
    return out


def _mean_stop(stops: list[dict]) -> str:
    cs = [[int(s["c"][i:i + 2], 16) for i in (1, 3, 5)] for s in stops]
    return "#%02X%02X%02X" % tuple(round(sum(c[i] for c in cs) / len(cs)) for i in range(3))


def svg_to_vector(svg: str, color: str = "#05070F") -> dict:
    """SVG (icono) → {"viewbox": [w, h], "paths": [{fill, d, rule, stroke, stroke_w[, grad]}]} en coordenadas
    0..w. Un relleno con degradado lineal o radial simple pasa a `grad` del trazado (lo pinta Graphics; `fill` =
    color medio). Lanza `Unsupported` con máscaras, recortes, filtros, degradados en el trazo, radiales deformados,
    <use>, texto o imágenes: entonces se rasteriza."""
    try:
        root = ET.fromstring(svg)
    except ET.ParseError as ex:
        raise Unsupported(str(ex))

    def tag(e):
        return e.tag.split("}", 1)[-1]
    grads = _svg_gradients(root, color)

    vb = [float(x) for x in re.findall(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", root.get("viewBox", ""))]
    if len(vb) == 4:
        x0, y0, vw, vh = vb
    else:
        x0, y0, vw, vh = 0.0, 0.0, _num(root.get("width"), 24), _num(root.get("height"), 24)
    if vw <= 0 or vh <= 0:
        raise Unsupported("sin tamaño")
    base = {"fill": "#000000", "stroke": "none", "stroke-width": "1", "fill-rule": "nonzero", "_op": 1.0,
            "color": color}
    paths: list[dict] = []

    def walk(e, st, m):
        t = tag(e)
        if t in ("defs", "title", "desc", "metadata", "symbol"):
            return
        if t in ("use", "image", "text", "foreignObject", "pattern", "filter", "style", "switch"):
            raise Unsupported(t)
        css = re.sub(r"\s+", "", (e.get("style") or "").lower())
        if e.get("mask") or e.get("clip-path") or e.get("filter") or \
                any(k in css for k in ("mask:", "clip-path:", "filter:")):
            raise Unsupported("máscara")
        st = _style(e, st)
        if st.get("display") == "none" or st.get("visibility") == "hidden":
            return
        if e.get("transform"):
            m = _mat_mul(m, _transform(e.get("transform")))
        if t in ("svg", "g", "a"):
            for ch in e:
                walk(ch, st, m)
            return
        d = _shape_d(t, e)
        if not d:
            return
        cur = _color(st.get("color", color), color) or color
        fv = (st.get("fill") or "").strip()
        gm = re.match(r"url\(\s*['\"]?#([^)'\"]+)['\"]?\s*\)", fv)
        grad = None
        if gm:
            grad = grads.get(gm.group(1))
            if grad is None:
                raise Unsupported("degradado")
            fill = _mean_stop(grad["stops"])
        else:
            fill = _color(st.get("fill", "#000000"), cur)
        stroke = _color(st.get("stroke", "none"), cur)
        sw = _num(st.get("stroke-width"), 1.0)
        if t in ("line", "polyline"):
            fill = None if t == "line" else fill
        if fill is None and (stroke is None or sw <= 0):
            return
        op = st.get("_op", 1.0)
        segs = path_segments(d)
        if not segs:
            return
        mm = _mat_mul((1, 0, 0, 1, -x0, -y0), m)
        sp = {"d": segments_d(segs, mm),
              "fill": _with_alpha(fill, op * _num(st.get("fill-opacity"), 1.0)) if fill else "#00000000",
              "rule": "evenodd" if st.get("fill-rule", "nonzero").strip() == "evenodd" else "nonzero"}
        if grad is not None and fill:
            pts = [(float(v[0]), float(v[1])) for v in
                   zip(*[iter(re.findall(_NUM_RE, segments_d(segs, ID)))] * 2)]
            box = (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))
            g = _grad_for_graphics(grad, box, mm)
            k = op * _num(st.get("fill-opacity"), 1.0)
            if k < 0.999:   # la opacidad del relleno pasa a cada parada
                g["stops"] = [dict(s, c=_with_alpha(s["c"][:7], k * (int(s["c"][7:9], 16) / 255 if len(s["c"]) == 9
                                                                      else 1.0))) for s in g["stops"]]
            sp["grad"] = g
        if stroke and sw > 0:
            scale = math.sqrt(abs(mm[0] * mm[3] - mm[1] * mm[2])) or 1.0
            sp["stroke"] = _with_alpha(stroke, op * _num(st.get("stroke-opacity"), 1.0))
            sp["stroke_w"] = round(sw * scale, 4)
        paths.append(sp)

    walk(root, base, ID)
    if not paths:
        raise Unsupported("vacío")
    return {"viewbox": [vw, vh], "paths": paths}



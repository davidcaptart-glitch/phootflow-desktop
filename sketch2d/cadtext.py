"""Los textos de un plano (TEXT, ATTRIB y MTEXT del DXF; las mismas fichas las da `dwg`) como datos, sin Qt (D-531).

`record(tipo, fichas)` → un texto en las unidades del archivo, con la y hacia arriba:
- `text`: ya sin códigos, con sus saltos de línea; `p`: el punto donde se apoya;
- `u` y `v`: lo que mide una altura de letra hacia la derecha y hacia arriba (con el giro, el ancho relativo y el espejo dentro);
- `ax`: 0 izquierda, 0.5 centro, 1 derecha; `ay`: «base», «bottom», «mid» o «top»;
- `fit`: («width» | «scale», ancho) si va encajado entre dos puntos; `wrap`: ancho del cuadro, en alturas de letra; `ls`: entre líneas, en alturas;
- `style`, `family` (si el propio texto la dice), `bold`, `italic`, `layer`; `mixed`: tenía varios formatos y se queda con uno.
`place(texto, matriz)` lo lleva a otras coordenadas."""
from __future__ import annotations

import math
import re

from . import vector_bridge as VB

KINDS = ("TEXT", "ATTRIB", "MTEXT")
MAX_CHARS = 20_000
BOLD, ITALIC = 0x2000000, 0x1000000              # en los datos añadidos de un estilo (1071)
LINE = 5 / 3                                   # distancia entre líneas de un MTEXT, en alturas de letra
_SIGNS = {"c": "Ø", "d": "°", "p": "±"}
_FONT = re.compile(r"\\[fF]([^|;\\{}]*)((?:\|[^;|]*)*);")
_HEIGHT = re.compile(r"\\H([0-9.]+)(x?);", re.I)


def plain(s: str) -> str:
    """Los signos que valen en cualquier texto: %%c Ø, %%d °, %%p ±, %%065, \\U+2205; subrayar y tachar se quitan."""
    def sign(m):
        k = m.group(1).lower()
        if k in _SIGNS:
            return _SIGNS[k]
        if k.isdigit():
            return chr(int(k)) if int(k) >= 32 else ""
        return "%" if k == "%" else ""
    s = re.sub(r"%%(\d{3}|[cdpuokCDPUOK%])", sign, s)
    s = re.sub(r"\\U\+([0-9A-Fa-f]{4})", lambda m: chr(int(m.group(1), 16)), s)
    s = re.sub(r"\\M\+[1-5]([0-9A-Fa-f]{4})", "", s)
    return "".join(c for c in s if c in "\n\t" or ord(c) >= 32 and not 0xD800 <= ord(c) < 0xE000)


def mtext(s: str) -> dict:
    """Los códigos de un MTEXT: {text, scale (altura relativa del principio), height (absoluta), family, bold, italic, mixed}."""
    out = {"scale": 1.0, "height": None, "family": "", "bold": False, "italic": False, "mixed": False}
    s = s[:MAX_CHARS].replace("^J", "\\P").replace("^M", "").replace("^I", "\t").replace("^ ", "^")
    res, i, n = [], 0, len(s)
    fonts, heights = set(), set()

    def begun() -> bool:
        return any(x.strip() for x in res)
    while i < n:
        c = s[i]
        if c in "{}":
            i += 1
            continue
        if c != "\\" or i + 1 >= n:
            res.append(c)
            i += 1
            continue
        k = s[i + 1]
        if k in "\\{}":
            res.append(k)
            i += 2
        elif k in "PXN":
            res.append("\n")
            i += 2
        elif k == "~":
            res.append(" ")
            i += 2
        elif k in "LlOoKk":
            i += 2
        elif k in "UM" and s[i + 2:i + 3] == "+":          # lo entiende `plain`
            res.append(s[i:i + 2])
            i += 2
        elif k in "fF" and (m := _FONT.match(s, i)):
            opts = m.group(2).lower().split("|")
            f = (m.group(1).strip(), "b1" in opts, "i1" in opts)
            fonts.add(f)
            if not begun():
                out["family"], out["bold"], out["italic"] = f
                fonts = {f}
            i = m.end()
        elif k == "H" and (m := _HEIGHT.match(s, i)):
            try:
                v = float(m.group(1))
            except ValueError:
                v = 0.0
            if v > 0:
                h = (v, bool(m.group(2)))
                heights.add(h)
                if not begun():
                    if h[1]:
                        out["scale"] = v
                    else:
                        out["scale"], out["height"] = 1.0, v
                    heights = {h}
            i = m.end()
        elif k == "S":                                     # fracciones y tolerancias: en una línea
            j = _end(s, i + 2)
            a = re.split(r"(?<!\\)[\^/#]", s[i + 2:j], maxsplit=1)
            a = [x.strip() for x in a]
            res.append(a[0] if len(a) == 1 or not a[1] else a[1] if not a[0] else f"{a[0]}/{a[1]}" if "^" not in s[i + 2:j] else f"{a[0]} {a[1]}")
            out["mixed"] = True
            i = j + 1
        elif k in "ACcTQWpH":                              # alinear, color, espaciado, inclinar, ancho, párrafo
            i = _end(s, i + 2) + 1
        else:
            i += 2
    out["mixed"] = out["mixed"] or len(fonts) > 1 or len(heights) > 1
    out["text"] = plain("".join(res)).strip("\n")
    return out


def _end(s: str, i: int) -> int:
    j = s.find(";", i)
    return j if j >= 0 else len(s)


def record(kind: str, tags: list) -> dict | None:
    """El texto de unas fichas, o None si no se ve nada (vacío u oculto). Un número no válido lanza `dxf._Bad`."""
    from . import dxf as D
    f, s = D._f, D._s
    h = f(tags, 40, 0.0)
    out = {"layer": s(tags, 8, "0"), "style": s(tags, 7, "") or "STANDARD", "family": "", "bold": False, "italic": False, "mixed": False,
           "fit": None, "wrap": 0.0, "ls": LINE, "ax": 0.0, "ay": "base"}
    flip = f(tags, 230, 1.0) < 0
    has = {c for c, _ in tags}
    if kind == "MTEXT":
        m = mtext("".join(str(v) for c, v in tags if c in (1, 3)))
        h = (m["height"] or h) * m["scale"]
        out.update({k: m[k] for k in ("text", "family", "bold", "italic", "mixed")})
        a = int(f(tags, 71, 1))
        a = a if 1 <= a <= 9 else 1
        out["ax"], out["ay"] = (0.0, 0.5, 1.0)[(a - 1) % 3], ("top", "mid", "bottom")[(a - 1) // 3]
        dx, dy = (f(tags, 11), f(tags, 21)) if 11 in has else (0.0, 0.0)
        if math.hypot(dx, dy) > 1e-9:
            ang = math.atan2(dy, dx)
        else:
            ang = math.radians(f(tags, 50, 0.0))
        k = f(tags, 44, 1.0)
        out["ls"] = LINE * (k if 0.1 <= k <= 10 else 1.0)
        if h > 0:
            out["wrap"] = max(0.0, f(tags, 41, 0.0)) / h
        p, wide, up = (f(tags, 10), f(tags, 20)), 1.0, -1.0 if flip else 1.0
    else:
        if kind == "ATTRIB" and int(f(tags, 70, 0)) & 1:
            return None
        out["text"] = plain(s(tags, 1, "")[:MAX_CHARS].replace("^ ", "^")).replace("\n", " ")
        ha, va = int(f(tags, 72, 0)), int(f(tags, 74 if kind == "ATTRIB" else 73, 0))
        gen, ang, wide = int(f(tags, 71, 0)), math.radians(f(tags, 50, 0.0)), f(tags, 41, 1.0) or 1.0
        out["italic"] = abs(f(tags, 51, 0.0)) > 5
        p, q = (f(tags, 10), f(tags, 20)), (f(tags, 11), f(tags, 21)) if 11 in has else None
        up = 1.0
        if q is not None and ha in (3, 5):
            w = math.hypot(q[0] - p[0], q[1] - p[1])
            if w > 1e-9:
                ang = math.atan2(q[1] - p[1], q[0] - p[0])
                out["fit"] = ("scale" if ha == 3 else "width", w)
        elif q is not None and (ha or va):
            p = q
            out["ax"] = {1: 0.5, 2: 1.0, 4: 0.5}.get(ha, 0.0)
            out["ay"] = "mid" if ha == 4 else {1: "bottom", 2: "mid", 3: "top"}.get(va, "base")
        if gen & 2:
            wide = -wide
        if gen & 4:
            up = -1.0
    if not out["text"].strip() or not h > 0:
        return None
    c, sn = math.cos(ang), math.sin(ang)
    out.update(p=list(p), u=[c * h * wide, sn * h * wide], v=[-sn * h * up, c * h * up])
    if flip and kind != "MTEXT":                           # TEXT va en el plano de su normal; MTEXT, en el del mundo
        out = place(out, [-1.0, 0.0, 0.0, 1.0, 0.0, 0.0])
    return out


def place(t: dict, Mx) -> dict:
    """El texto en otras coordenadas."""
    def vec(q):
        return [Mx[0] * q[0] + Mx[2] * q[1], Mx[1] * q[0] + Mx[3] * q[1]]
    out = dict(t, p=list(VB.ap(Mx, t["p"])), u=vec(t["u"]), v=vec(t["v"]))
    if t["fit"]:
        n = math.hypot(*t["u"]) or 1.0
        out["fit"] = (t["fit"][0], t["fit"][1] * math.hypot(*out["u"]) / n)
    return out


def box(t: dict, wide: float = 0.8) -> list[list[float]]:
    """Las cuatro esquinas, más o menos: el ancho de letra es una media (para el tamaño de la mesa y la pregunta de unidades)."""
    lines = t["text"].split("\n")
    w = max(len(x) for x in lines) * wide
    if t["wrap"]:
        n = sum(max(1, math.ceil(len(x) * wide / t["wrap"])) for x in lines)
        w = min(w, t["wrap"])
    else:
        n = len(lines)
    if t["fit"]:
        w = t["fit"][1] / (math.hypot(*t["u"]) or 1.0)
    h = 1 + (n - 1) * t["ls"]
    y1 = {"top": 0.0, "mid": h / 2, "bottom": h, "base": 1.0}[t["ay"]]
    x0 = -t["ax"] * w
    return [[t["p"][k] + x * t["u"][k] + y * t["v"][k] for k in (0, 1)] for x in (x0, x0 + w) for y in (y1 - h, y1)]


def _flags(v) -> dict:
    try:
        n = int(v or 0)
    except ValueError:
        n = 0
    return {"bold": bool(n & BOLD), "italic": bool(n & ITALIC)}


def escape(s: str, raw: bool = False) -> str:
    """Al revés que `plain`, para una línea de un DXF en cp1252: lo que no cabe en esa página, como \\U+XXXX. `raw`: ya trae sus códigos."""
    s = "".join(c if ord(c) >= 32 else " " for c in s)
    if not raw:
        s = s.replace("%%", "%%%%%%").replace("^", "^ ")
    out = []
    for c in s:
        try:
            c.encode("cp1252")
            out.append(c)
        except UnicodeEncodeError:
            b = c.encode("utf-16-be", "replace")
            out += [f"\\U+{b[i]:02X}{b[i + 1]:02X}" for i in range(0, len(b), 2)]
    return "".join(out)


def styles(recs) -> dict[str, dict]:
    """La tabla STYLE del DXF: {NOMBRE: {"file", "family", "bold", "italic"}}."""
    out, table = {}, False
    for kind, tags in recs:
        if kind == "SECTION":
            table = any(c == 2 and v == "TABLES" for c, v in tags)
        elif table and kind == "STYLE":
            d = {}
            for c, v in tags:
                d.setdefault(c, v)
            if d.get(2):
                out[d[2].upper()] = {"file": d.get(3, ""), "family": d.get(1000, ""), **_flags(d.get(1071))}
    return out

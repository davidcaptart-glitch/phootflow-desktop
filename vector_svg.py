"""VECTOR: SVG de verdad, en los dos sentidos (sin Qt).

Exportar escribe el documento tal cual (capas como <g>, formas como rect/ellipse/line/path/image, transformaciones
como matrix()) y guarda lo paramétrico en atributos data-pf-* para que reabrirlo en PhootFlow no pierda nada; para
cualquier otro programa son SVG normales.

Importar entiende lo que sacan Illustrator, Inkscape, Affinity y Figma: rect, circle, ellipse, line, polyline,
polygon, path (toda la gramática de «d», arcos incluidos, pasados a cúbicas), image, g, use (sencillo), estilos en
atributos, en style="" y en <style> por clase, id o etiqueta, herencia de fill/stroke, transformaciones anidadas y
unidades (px, pt, pc, mm, cm, in). Degradados y patrones toman el color de su primera parada; texto, filtros y
máscaras se cuentan como ignorados (ImportReport).
"""
from __future__ import annotations

import base64
import copy
import json
import math
import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from xml.sax.saxutils import escape, quoteattr

import vector_geom as VG
import vector_paint as VP
import vector_model as VM

SVG_NS = "http://www.w3.org/2000/svg"
XLINK = "http://www.w3.org/1999/xlink"
INKSCAPE = "http://www.inkscape.org/namespaces/inkscape"

# ------------------------------------------------------------------ colores

NAMED = {
    "black": "#000000", "white": "#FFFFFF", "red": "#FF0000", "green": "#008000", "blue": "#0000FF",
    "yellow": "#FFFF00", "cyan": "#00FFFF", "aqua": "#00FFFF", "magenta": "#FF00FF", "fuchsia": "#FF00FF",
    "gray": "#808080", "grey": "#808080", "silver": "#C0C0C0", "maroon": "#800000", "olive": "#808000",
    "lime": "#00FF00", "teal": "#008080", "navy": "#000080", "purple": "#800080", "orange": "#FFA500",
    "pink": "#FFC0CB", "brown": "#A52A2A", "gold": "#FFD700", "indigo": "#4B0082", "violet": "#EE82EE",
    "darkgray": "#A9A9A9", "darkgrey": "#A9A9A9", "lightgray": "#D3D3D3", "lightgrey": "#D3D3D3",
    "darkred": "#8B0000", "darkgreen": "#006400", "darkblue": "#00008B", "skyblue": "#87CEEB",
    "coral": "#FF7F50", "salmon": "#FA8072", "tomato": "#FF6347", "crimson": "#DC143C", "khaki": "#F0E68C",
    "beige": "#F5F5DC", "ivory": "#FFFFF0", "tan": "#D2B48C", "chocolate": "#D2691E", "turquoise": "#40E0D0",
    "orchid": "#DA70D6", "plum": "#DDA0DD", "lavender": "#E6E6FA", "steelblue": "#4682B4",
    "royalblue": "#4169E1", "slategray": "#708090", "dimgray": "#696969", "whitesmoke": "#F5F5F5",
    "transparent": None, "none": None,
}


def parse_color(s: str | None, current: str | None = "#000000", grads: dict | None = None):
    """→ "#RRGGBB" / "#RRGGBBAA", None (sin pintura) o "" (no dicho: heredar)."""
    if s is None:
        return ""
    s = s.strip()
    if not s or s == "inherit":
        return ""
    low = s.lower()
    if low.startswith("url("):
        m = re.match(r"url\(\s*['\"]?#([^)'\"]+)['\"]?\s*\)\s*(.*)", s)
        if m and grads and m.group(1) in grads:
            return grads[m.group(1)]
        return parse_color(m.group(2), current, grads) if m and m.group(2) else "#808080"
    if low == "currentcolor":
        return current
    if low in NAMED:
        return NAMED[low]
    if low.startswith("#"):
        h = low[1:]
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h)
        if len(h) in (6, 8) and re.fullmatch(r"[0-9a-f]+", h):
            return "#" + h.upper()
        return "#000000"
    m = re.match(r"rgba?\(([^)]*)\)", low)
    if m:
        parts = [p.strip() for p in re.split(r"[,\s/]+", m.group(1)) if p.strip()]
        vals = []
        for k, p in enumerate(parts[:4]):
            if p.endswith("%"):
                v = float(p[:-1]) * (2.55 if k < 3 else 0.01)
            else:
                v = float(p)
            vals.append(v)
        r, g, b = [max(0, min(255, round(v))) for v in vals[:3]]
        out = f"#{r:02X}{g:02X}{b:02X}"
        if len(vals) == 4:
            a = vals[3] if vals[3] <= 1 else vals[3] / 255
            if a < 1:
                out += f"{round(max(0.0, a) * 255):02X}"
        return out
    return "#000000"


def _with_alpha(c, a: float):
    if VP.is_pattern(c):
        return dict(c, opacity=c.get("opacity", 1.0) * a) if a < 0.999 else c
    if isinstance(c, dict):  # degradado: la opacidad pasa a cada parada (es otro dict: los usa más de uno)
        g = copy.deepcopy(c)
        if a < 0.999:
            for st in g["stops"]:
                st["c"] = _with_alpha(st["c"], a)
        return g
    if not c or a >= 0.999:
        return c
    base = round(int(c[7:9], 16) if len(c) == 9 else 255) * a
    return c[:7] + f"{round(base):02X}"


def _svg_color(c: str | None) -> tuple[str, float]:
    if not c:
        return "none", 1.0
    if len(c) == 9:
        return c[:7], int(c[7:9], 16) / 255
    return c, 1.0


# ------------------------------------------------------------------ exportar

def _num(v: float, dec: int = 3) -> str:
    s = f"{v:.{dec}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _matrix(m) -> str:
    if VG.is_identity(m):
        return ""
    return ' transform="matrix(' + " ".join(_num(v, 6) for v in m) + ')"'


def _grad_svg(g: dict, gid: str) -> str:
    tag = "linearGradient" if g["type"] == "linear" else "radialGradient"
    if g["type"] == "linear":
        geo = " ".join(f'{k}="{_num(g[k], 5)}"' for k in ("x1", "y1", "x2", "y2"))
    else:
        k = VP.ry_of(g) / g["r"]
        vals = dict(g, fy=g["cy"] + (g["fy"] - g["cy"]) / k)
        geo = " ".join(f'{key}="{_num(vals[key], 5)}"' for key in ("cx", "cy", "r", "fx", "fy"))
        if "ry" in g:
            geo += ' gradientTransform="matrix(' + " ".join(_num(v, 6) for v in VP.radial_matrix(g)) + ')"'

    spread = f' spreadMethod="{g["spread"]}"' if g.get("spread", "pad") != "pad" else ""
    stops = ""
    for st in g["stops"]:
        c, a = _svg_color(st["c"])
        op = f' stop-opacity="{_num(a)}"' if a < 1 else ""
        stops += f'<stop offset="{_num(st["o"], 5)}" stop-color="{c}"{op}/>'
    return f'<{tag} id="{gid}" gradientUnits="objectBoundingBox" {geo}{spread}>{stops}</{tag}>'


def _paint_attr(v, n: dict, key: str, defs: list | None) -> tuple[str, float]:
    if VP.is_grad(v):
        if defs is None:  # sin sitio para <defs>: el primer color
            return _svg_color(VP.main_color(v))
        gid = f'{n["id"]}-{key}'
        defs.append(_grad_svg(v, gid))
        return f"url(#{gid})", 1.0
    if VP.is_pattern(v) and defs is not None:
        import vector_pattern as VPT

        def node(c, suffix):
            buf: list[str] = []
            _node_svg(_suffixed(c, suffix), buf, "", True, "", True, defs)
            return "".join(buf)
        gid = f'{n["id"]}-{key}'
        defs.append(VPT.to_svg(v, gid, VG.subs_bbox(VG.shape_subs(n)) or (0, 0, 1, 1), node))
        return f"url(#{gid})", 1.0
    return _svg_color(VP.main_color(v))


def _suffixed(n: dict, suffix: str) -> dict:
    """El nodo con otros ids (la misma pieza sale varias veces en el SVG)."""
    out = dict(n, id=n["id"] + suffix)
    if n.get("children"):
        out["children"] = [_suffixed(c, suffix) for c in n["children"]]
    return out


def _style_attrs(n: dict, defs: list | None = None) -> str:
    st = n.get("style") or {}
    out = []
    fill, fa = _paint_attr(st.get("fill"), n, "fill", defs)
    out.append(f'fill="{fill}"')
    if fa < 1:
        out.append(f'fill-opacity="{_num(fa)}"')
    if st.get("fill_rule", "nonzero") == "evenodd":
        out.append('fill-rule="evenodd"')
    if st.get("stroke"):
        s, sa = _paint_attr(st["stroke"], n, "stroke", defs)
        out.append(f'stroke="{s}" stroke-width="{_num(st.get("stroke_w", 1.0))}"')
        if sa < 1:
            out.append(f'stroke-opacity="{_num(sa)}"')
        if st.get("cap", "butt") != "butt":
            out.append(f'stroke-linecap="{st["cap"]}"')
        if st.get("join", "miter") != "miter":
            out.append(f'stroke-linejoin="{st["join"]}"')
        if st.get("dash"):
            out.append('stroke-dasharray="' + " ".join(_num(v) for v in st["dash"]) + '"')
    return " ".join(out)


def _common(n: dict) -> str:
    out = f' id={quoteattr(n["id"])}'
    if n.get("name") and n["name"] != VM.TYPE_NAMES.get(n["type"]):
        out += f' data-name={quoteattr(n["name"])}'
    if n.get("opacity", 1.0) < 0.999:
        out += f' opacity="{_num(n["opacity"])}"'
    if not n.get("visible", True):
        out += ' display="none"'
    if n.get("locked"):
        out += ' data-pf-locked="1"'
    return out + _matrix(n.get("transform", VM.IDENTITY))


def _href(href: str, embed: bool, base_dir: str) -> str:
    if href.startswith("data:") or not embed:
        if not href.startswith("data:") and os.path.isabs(href) and base_dir:
            try:
                return os.path.relpath(href, base_dir).replace("\\", "/")
            except ValueError:
                return href
        return href
    try:
        with open(href, "rb") as f:
            raw = f.read()
    except OSError:
        return href
    ext = os.path.splitext(href)[1].lower()
    mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
            ".gif": "image/gif", ".svg": "image/svg+xml"}.get(ext, "image/png")
    return f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")


def _text_svg(n: dict, c: str, st: str, ind: str) -> str:
    anchor = {"center": "middle", "right": "end"}.get(n.get("align"), "start")
    attrs = (f' x="{_num(n["x"])}" y="{_num(n["y"])}" font-family={quoteattr(n.get("family", ""))} '
             f'font-size="{_num(n["size"])}"')
    if int(n.get("weight", 400)) != 400:
        attrs += f' font-weight="{int(n["weight"])}"'
    if n.get("italic"):
        attrs += ' font-style="italic"'
    if anchor != "start":
        attrs += f' text-anchor="{anchor}"'
    if n.get("tracking"):
        attrs += f' letter-spacing="{_num(n["tracking"] / 1000 * n["size"])}"'
    if n.get("word_spacing"):
        attrs += f' word-spacing="{_num(n["word_spacing"] / 1000 * n["size"])}"'
    attrs += f' data-pf-lh="{_num(n.get("line_height", 1.2))}" xml:space="preserve"'
    lines = (n.get("text") or "").split("\n")
    body = ""
    for i, line in enumerate(lines):
        dy = "0" if i == 0 else _num(n.get("line_height", 1.2) * n["size"])
        body += f'<tspan x="{_num(n["x"])}" dy="{dy}">{escape(line) or " "}</tspan>'
    return f"{ind}<text{c}{attrs} {st}>{body}</text>"


def _textpath_svg(n: dict, c: str, st: str, ind: str, defs: list | None) -> str:
    """<text><textPath> con la curva en <defs>; `data-pf-onpath` guarda lo exacto para reabrirlo aquí."""
    import vector_textpath as VTP
    op = VTP.get(n)
    if op is None or defs is None:
        d = subs_to_d(VG.shape_subs(n))
        return f'{ind}<path{c} data-pf-text={quoteattr(n.get("text", ""))} d="{d}" {st}/>' if d else ""
    pid = f'{n["id"]}-curva'
    sub = op["subs"][0]
    if op.get("flip"):  # el SVG 1.1 no tiene «al otro lado»: la curva va al revés
        sub = {"nodes": [{"p": q["p"], "i": q["o"], "o": q["i"]} for q in reversed(sub["nodes"])],
               "closed": sub.get("closed")}
    defs.append(f'<path id="{pid}" d="{subs_to_d([sub])}"/>')
    anchor = {"center": "middle", "right": "end"}.get(n.get("align"), "start")
    start = float(op.get("start", 0))
    start = 1 - start if op.get("flip") else start
    attrs = f' font-family={quoteattr(n.get("family", ""))} font-size="{_num(n["size"])}"'
    if int(n.get("weight", 400)) != 400:
        attrs += f' font-weight="{int(n["weight"])}"'
    if n.get("italic"):
        attrs += ' font-style="italic"'
    if anchor != "start":
        attrs += f' text-anchor="{anchor}"'
    if n.get("tracking"):
        attrs += f' letter-spacing="{_num(n["tracking"] / 1000 * n["size"])}"'
    if n.get("word_spacing"):
        attrs += f' word-spacing="{_num(n["word_spacing"] / 1000 * n["size"])}"'
    meta = {k: v for k, v in op.items() if k != "subs"}
    meta["subs"] = op["subs"]
    attrs += f' data-pf-onpath={quoteattr(json.dumps(meta, separators=(",", ":")))} xml:space="preserve"'
    dy = f' dy="{_num(-float(op.get("shift", 0)))}"' if op.get("shift") else ""
    txt = escape(" ".join((n.get("text") or "").split("\n")))
    return (f'{ind}<text{c}{attrs} {st}><textPath href="#{pid}" xlink:href="#{pid}" '
            f'startOffset="{_num(start * 100)}%"{dy}>{txt}</textPath></text>')


def _white(n: dict) -> dict:
    """Copia toda en blanco (mismas transparencias): dentro de un <mask>, lo que cubre es lo que se ve."""
    n = copy.deepcopy(n)
    for x, _, _ in VM.walk(n):
        x["id"] += "-m"
        for k in ("fx", "blend", "lock_alpha"):
            x.pop(k, None)
        st = x.get("style")
        for k in ("fill", "stroke") if st else ():
            v = st.get(k)
            if VP.is_grad(v):
                st[k] = dict(v, stops=[dict(s, c="#FFFFFF" + (s["c"][7:9] if len(s["c"]) == 9 else "")) for s in v["stops"]])
            elif v:
                st[k] = "#FFFFFF" + (v[7:9] if isinstance(v, str) and len(v) == 9 else "")
        if x.get("type") in ("raster", "image"):
            x["_white"] = True
    return n


def _mask_def(mid: str, inside: list[dict], invert: bool, box, defs: list, embed: bool, base_dir: str) -> None:
    x0, y0, x1, y1 = box
    area = f'x="{_num(x0)}" y="{_num(y0)}" width="{_num(x1 - x0)}" height="{_num(y1 - y0)}"'
    out: list[str] = []
    for k in inside:
        _node_svg(_white(k), out, "  ", embed, base_dir, True, defs)
    body = "\n".join(out)
    if invert:                                              # se ve lo que la máscara no cubre: blanco menos lo pintado
        defs.append(f'<filter id="{mid}-n" filterUnits="userSpaceOnUse" {area} color-interpolation-filters="sRGB">'
                    '<feColorMatrix type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1 0"/></filter>')
        body = f'<rect data-pf-skip="1" {area} fill="#FFFFFF"/>\n<g data-pf-in="1" filter="url(#{mid}-n)">\n{body}\n</g>'
    defs.append(f'<mask id="{mid}" maskUnits="userSpaceOnUse" {area} style="mask-type:luminance" '
                f'color-interpolation="sRGB">\n{body}\n</mask>')


def _room(n: dict, own: bool) -> tuple:
    """Caja con aire del nodo, en sus coordenadas (own) o en las de su padre."""
    b = VG.node_bbox(dict(n, transform=list(VM.IDENTITY)) if own else n) or (0, 0, 1, 1)
    sw = max([float((x.get("style") or {}).get("stroke_w", 0) or 0) for x, _, _ in VM.walk(n)] + [0])
    many = any(x.get("symmetry") for x, _, _ in VM.walk(n))
    m = max(b[2] - b[0], b[3] - b[1]) * (20 if many else 0.5) + 4 * sw + 10
    return b[0] - m, b[1] - m, b[2] + m, b[3] + m


def _compose_attrs(n: dict, defs: list | None, embed: bool, base_dir: str) -> str:
    """Fusión y máscara del nodo: como las entiende cualquier programa, y con lo nuestro para reabrirlo igual."""
    out = ""
    blend = n.get("blend") or "normal"
    if blend != "normal":
        out += f' data-pf-blend={quoteattr(blend)} style="mix-blend-mode:{BLEND_CSS.get(blend, "normal")}"'
    mk = n.get("mask")
    if mk and defs is not None:
        mid, on = n["id"] + "-mask", mk.get("visible", True)
        inside = dict(mk, visible=True, invert=False)
        _mask_def(mid, [inside], bool(mk.get("invert")), _room(n, True), defs, embed, base_dir)
        meta = {"id": mid, "invert": bool(mk.get("invert")), "visible": bool(on)}
        if mk.get("type") == "raster":
            meta["box"] = [mk["x"], mk["y"], *mk["px"], float(mk.get("scale", 1.0))]
        out += f" data-pf-mask={quoteattr(json.dumps(meta))}" + (f' mask="url(#{mid})"' if on else "")
    return out


def _children_svg(kids, out: list[str], ind: str, embed: bool, base_dir: str, outline: bool, defs: list | None) -> None:
    """Los hijos en orden; los «recortados a la de abajo» van en un <g> con la forma de su base como máscara."""
    base = None
    for ch in kids:
        if not ch.get("clip"):
            base = ch
            _node_svg(ch, out, ind, embed, base_dir, outline, defs)
            continue
        attrs = ' display="none"'                           # sin nada debajo que lo recorte, no se ve
        if base is not None and base.get("visible", True) and defs is not None:
            mid = base["id"] + "-clip"
            if not any(d.startswith(f'<mask id="{mid}"') for d in defs):
                _mask_def(mid, [dict(base, opacity=1.0)], False, _room(base, False), defs, embed, base_dir)
            attrs = f' mask="url(#{mid})"' + (f' opacity="{_num(base["opacity"])}"' if base.get("opacity", 1.0) < 0.999 else "")
        out.append(f'{ind}<g data-pf-clip="1"{attrs}>')
        _node_svg(ch, out, ind + "  ", embed, base_dir, outline, defs)
        out.append(f"{ind}</g>")


BLEND_CSS = {k: k.replace("_", "-") for k in ("multiply", "screen", "overlay", "darken", "lighten", "color_dodge", "color_burn",
                                              "hard_light", "soft_light", "difference", "exclusion", "hue", "saturation", "color",
                                              "luminosity")}


def _node_svg(n: dict, out: list[str], ind: str, embed: bool, base_dir: str, outline: bool = False,
              defs: list | None = None) -> None:
    t = n["type"]
    c = _common(n) + _compose_attrs(n, defs, embed, base_dir)
    if n.get("fx"):  # efectos: exactos en data-pf-fx; sombra, resplandor y desenfoque también como <filter>
        import vector_effects as VFX
        fxa = VFX.to_attr(n)
        if fxa:
            c += f" {VFX.ATTR}={quoteattr(fxa)}"
            flt = VFX.svg_filter(n, n["id"] + "-fx") if defs is not None else None
            if flt:
                defs.append(flt)
                c += f' filter="url(#{n["id"]}-fx)"'
    if t != "group" and (n.get("style") or {}).get("width"):  # ancho variable: forma sin trazo + el contorno
        import vector_width as VW
        st0 = n["style"]
        if VW.has_profile(st0) and VW.can_carry(n):
            keep = {k: v for k, v in st0.items() if k not in ("fill", "fill_rule", "width")}
            out.append(f'{ind}<g{c} data-pf-type="vwidth" {VW.ATTR}={quoteattr(VW.to_attr(st0))} '
                       f'data-pf-stroke={quoteattr(json.dumps(keep, separators=(",", ":")))}>')
            body = dict(n, id=n["id"] + "-body", name=VM.TYPE_NAMES.get(t, t), opacity=1.0, visible=True,
                        locked=False, transform=list(VM.IDENTITY), fx=None, mask=None, blend=None,
                        style={k: v for k, v in st0.items() if k not in ("width",)} | {"stroke": None})
            _node_svg(body, out, ind + "  ", embed, base_dir, outline, defs)   # siempre: guarda la forma
            paint, alpha = _paint_attr(st0["stroke"], n, "stroke", defs)
            op = f' fill-opacity="{_num(alpha)}"' if alpha < 0.999 else ""
            out.append(f'{ind}  <path {VW.OUTLINE_ATTR}="1" d="{VW.qpath_to_d(VW.outline(n))}" fill="{paint}"{op}/>')
            out.append(f"{ind}</g>")
            return
    if t == "group":
        extra = ""
        if n.get("layer"):
            extra = f' inkscape:groupmode="layer" inkscape:label={quoteattr(n.get("name", ""))}'
        import vector_symmetry as VSY
        sym = VSY.to_attr(n.get("symmetry"))
        if sym:
            extra += f" {VSY.ATTR}={quoteattr(sym)}"
        if n.get("symbol"):  # copia de un símbolo: al reabrirlo vuelve a estar enlazada
            extra += f' data-pf-symbol={quoteattr(n["symbol"])}'
        if n.get("warp"):
            import vector_warp as VWP
            extra += f" {VWP.ATTR}={quoteattr(VWP.to_attr(n))}"
        if n.get("weave"):
            import vector_weave as VWV
            extra += f" {VWV.ATTR}={quoteattr(VWV.to_attr(n))}"
        if n.get("weave_patch"):
            extra += ' data-pf-weave-patch="1"'
        if n.get("pattern_src"):
            extra += f' data-pf-pattern-src={quoteattr(json.dumps(n["pattern_src"], separators=(",", ":")))}'
        out.append(f"{ind}<g{c}{extra}>")
        _children_svg(n.get("children", ()), out, ind + "  ", embed, base_dir, outline, defs)
        for m in (VSY.transforms(n["symmetry"]) if sym else ()):  # copias visibles en cualquier programa
            out.append(f'{ind}  <g data-pf-symcopy="1"{_matrix(m)}>')
            _children_svg([dict(ch, id=ch["id"] + "-sym") for ch in n.get("children", ())], out, ind + "    ", embed, base_dir,
                          outline, defs)
            out.append(f"{ind}  </g>")
        out.append(f"{ind}</g>")
        return
    if t == "raster":  # lo pintado como PNG incrustado (otros programas lo ven como imagen)
        import vector_raster as VRA
        got = VRA.flatten(n)
        if got is None:
            return
        img, (x0, y0, x1, y1) = got
        import base64
        import cv2
        if n.get("_white"):
            import numpy as np
            img = np.dstack([np.full(img.shape[:2] + (3,), 255, np.uint8), img[..., 3]])
        ok, buf = cv2.imencode(".png", img[..., [2, 1, 0, 3]])
        if not ok:
            return
        s = float(n.get("scale", 1.0))
        h = "data:image/png;base64," + base64.b64encode(buf.tobytes()).decode("ascii")
        out.append(f'{ind}<image{c} data-pf-type="raster" x="{_num(n["x"] + x0 * s)}" y="{_num(n["y"] + y0 * s)}" '
                   f'width="{_num((x1 - x0) * s)}" height="{_num((y1 - y0) * s)}" preserveAspectRatio="none" '
                   f'href="{h}" xlink:href="{h}"/>')
        return
    if t == "image":
        h = escape(_href(n["href"], embed, base_dir), {'"': "&quot;"})
        out.append(f'{ind}<image{c} x="{_num(n["x"])}" y="{_num(n["y"])}" width="{_num(n["w"])}" '
                   f'height="{_num(n["h"])}" preserveAspectRatio="none" href="{h}" xlink:href="{h}"/>')
        return
    st = _style_attrs(n, defs)
    if t == "rect":
        x, w = (n["x"], n["w"]) if n["w"] >= 0 else (n["x"] + n["w"], -n["w"])
        y, h = (n["y"], n["h"]) if n["h"] >= 0 else (n["y"] + n["h"], -n["h"])
        rx = f' rx="{_num(n["rx"])}"' if n.get("rx", 0) > 0 else ""
        out.append(f'{ind}<rect{c} x="{_num(x)}" y="{_num(y)}" width="{_num(w)}" height="{_num(h)}"{rx} {st}/>')
    elif t == "ellipse":
        out.append(f'{ind}<ellipse{c} cx="{_num(n["cx"])}" cy="{_num(n["cy"])}" rx="{_num(abs(n["rx"]))}" '
                   f'ry="{_num(abs(n["ry"]))}" {st}/>')
    elif t == "line":
        out.append(f'{ind}<line{c} x1="{_num(n["x1"])}" y1="{_num(n["y1"])}" x2="{_num(n["x2"])}" '
                   f'y2="{_num(n["y2"])}" {st}/>')
    elif t == "polygon":
        pts = VG.polygon_points(n["cx"], n["cy"], n["rx"], n["ry"], n["sides"], n.get("star", 0), n.get("angle", 0))
        p = " ".join(f"{_num(x)},{_num(y)}" for x, y in pts)
        meta = (f' data-pf-type="polygon" data-pf-geo="{_num(n["cx"])} {_num(n["cy"])} {_num(n["rx"])} '
                f'{_num(n["ry"])} {int(n["sides"])} {_num(n.get("star", 0))} {_num(n.get("angle", 0))}"')
        out.append(f'{ind}<polygon{c}{meta} points="{p}" {st}/>')
    elif t == "path":
        d = subs_to_d(n.get("subs", []))
        if d:
            out.append(f'{ind}<path{c} d="{d}" {st}/>')
    elif t == "brush":  # se ve como su contorno; la línea central y el pincel van en data-pf-* para reabrirlo
        d = subs_to_d(VG.shape_subs(n))
        if d:
            pts = " ".join(f"{_num(x)} {_num(y)} {_num(p)}" for x, y, p in n.get("pts", []))
            meta = (f' data-pf-type="brush" data-pf-size="{_num(n.get("size", 1))}" '
                    f'data-pf-brush={quoteattr(json.dumps(n.get("brush") or {}, ensure_ascii=False))} '
                    f'data-pf-pts="{pts}"')
            out.append(f'{ind}<path{c}{meta} d="{d}" {st}/>')
    elif t == "text":
        if outline:  # en contornos: se ve igual sin tener la fuente (imprenta)
            d = subs_to_d(VG.shape_subs(n))
            if d:
                out.append(f'{ind}<path{c} data-pf-text={quoteattr(n.get("text", ""))} d="{d}" {st}/>')
        elif n.get("text") and n.get("on_path"):  # texto en trazado: <textPath> (o contornos si no hay <defs>)
            out.append(_textpath_svg(n, c, st, ind, defs))
        elif n.get("text"):
            out.append(_text_svg(n, c, st, ind))


def subs_to_d(subs: list[dict]) -> str:
    f = lambda q: f"{_num(q[0])} {_num(q[1])}"  # noqa: E731
    out = []
    for s in subs:
        ns = s["nodes"]
        if not ns:
            continue
        parts = ["M" + f(ns[0]["p"])]
        for p0, p1, p2, p3 in VG.segments(s):
            if p1 == p0 and p2 == p3:
                parts.append("L" + f(p3))
            else:
                parts.append(f"C{f(p1)} {f(p2)} {f(p3)}")
        if s.get("closed"):
            if parts[-1].startswith("L"):  # el último lado recto lo cierra la Z
                parts.pop()
            parts.append("Z")
        out.append(" ".join(parts))
    return " ".join(out)


def content_bbox(doc: dict):
    box = None
    for lay in VM.out_layers(doc):
        if lay.get("visible", True):
            for c in lay.get("children", ()):
                if c.get("visible", True):
                    box = VG.union(box, VG.visual_bbox(doc, c["id"]))
    return box


# unidades físicas del ancho/alto del SVG (el viewBox sigue en unidades de Vector, 96 por pulgada)
PHYS_UNITS = {"px": 1.0, "mm": 25.4 / 96, "cm": 2.54 / 96, "in": 1 / 96, "pt": 72 / 96}


def to_svg(doc: dict, artboard: int | None = 0, embed_images: bool = True, base_dir: str = "",
           background: bool = False, outline_text: bool = False, units: str = "px") -> str:
    """SVG del documento. artboard = índice de la mesa que hace de lienzo; None = todo lo dibujado.

    units: «px» (como siempre: width/height sin unidad) o «mm», «cm», «in», «pt»: width/height con la unidad
    física, para que LightBurn, Inkscape o Illustrator lo abran a su tamaño real (sin unidad, unos suponen 96 ppp y
    otros 72). El viewBox no cambia, así que la geometría es idéntica."""
    if units not in PHYS_UNITS:
        raise ValueError(f"unidad desconocida: {units!r}")
    if artboard is not None and 0 <= artboard < len(doc["artboards"]):
        ab = doc["artboards"][artboard]
        x, y, w, h = ab["x"], ab["y"], ab["w"], ab["h"]
    else:
        ab = None
        b = content_bbox(doc) or (0, 0, 100, 100)
        x, y, w, h = b[0], b[1], max(1.0, b[2] - b[0]), max(1.0, b[3] - b[1])
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           f'<svg xmlns="{SVG_NS}" xmlns:xlink="{XLINK}" xmlns:inkscape="{INKSCAPE}" version="1.1" '
           f'width="{_size(w, units)}" height="{_size(h, units)}" viewBox="{_num(x)} {_num(y)} {_num(w)} {_num(h)}">',
           f"  <title>{escape(doc.get('name', ''))}</title>",
           "  <desc>PhootFlow Vector</desc>"]
    if ab is not None and background and ab.get("bg"):
        col, a = _svg_color(ab["bg"])
        if col != "none":
            op = f' fill-opacity="{_num(a)}"' if a < 1 else ""
            out.append(f'  <rect x="{_num(x)}" y="{_num(y)}" width="{_num(w)}" height="{_num(h)}" '
                       f'fill="{col}"{op} data-pf-type="artboard-bg"/>')
    defs: list[str] = []
    body: list[str] = []
    _children_svg(VM.out_layers(doc), body, "  ", embed_images, base_dir, outline_text, defs)
    if defs:
        out.append("  <defs>")
        out += ["    " + d for d in defs]
        out.append("  </defs>")
    out += body
    out.append("</svg>")
    return "\n".join(out) + "\n"


def _size(v: float, units: str) -> str:
    return _num(v) if units == "px" else _num(v * PHYS_UNITS[units], 4) + units


def export_svg(doc: dict, path: str, artboard: int | None = 0, embed_images: bool = True,
               background: bool = False, outline_text: bool = False, units: str = "px") -> str:
    txt = to_svg(doc, artboard, embed_images, os.path.dirname(os.path.abspath(path)), background, outline_text,
                 units)
    with open(path, "w", encoding="utf-8") as f:
        f.write(txt)
    return path


# ------------------------------------------------------------------ importar: «d» y transformaciones

_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
_NUM_RE = re.compile(_NUM)
_CMDS = "MmZzLlHhVvCcSsQqTtAa"


class _Scanner:
    """Lee «d» carácter a carácter: así las banderas de los arcos pegadas («a10 10 0 0110 10») se entienden."""

    def __init__(self, d: str):
        self.s = d or ""
        self.i = 0

    def _skip(self):
        while self.i < len(self.s) and self.s[self.i] in " \t\r\n,":
            self.i += 1

    def done(self) -> bool:
        self._skip()
        return self.i >= len(self.s)

    def command(self):
        self._skip()
        if self.i < len(self.s) and self.s[self.i] in _CMDS:
            self.i += 1
            return self.s[self.i - 1]
        return None

    def number(self) -> float:
        self._skip()
        m = _NUM_RE.match(self.s, self.i)
        if not m:
            raise ValueError("número")
        self.i = m.end()
        return float(m.group(0))

    def flag(self) -> int:
        self._skip()
        if self.i < len(self.s) and self.s[self.i] in "01":
            self.i += 1
            return int(self.s[self.i - 1])
        raise ValueError("bandera")


def _arc_to_cubics(x1, y1, rx, ry, phi, fa, fs, x2, y2) -> list[tuple]:
    """Arco elíptico de SVG → cúbicas (implementación de las notas del apéndice F.6 de SVG 1.1)."""
    if (x1, y1) == (x2, y2):
        return []
    if rx == 0 or ry == 0:
        return [((x1, y1), (x1, y1), (x2, y2), (x2, y2))]
    rx, ry = abs(rx), abs(ry)
    cp, sp = math.cos(math.radians(phi)), math.sin(math.radians(phi))
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    x1p, y1p = cp * dx + sp * dy, -sp * dx + cp * dy
    lam = x1p ** 2 / rx ** 2 + y1p ** 2 / ry ** 2
    if lam > 1:
        s = math.sqrt(lam)
        rx, ry = rx * s, ry * s
    num = rx ** 2 * ry ** 2 - rx ** 2 * y1p ** 2 - ry ** 2 * x1p ** 2
    den = rx ** 2 * y1p ** 2 + ry ** 2 * x1p ** 2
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

    def pt(t):
        x, y = rx * math.cos(t), ry * math.sin(t)
        return cp * x - sp * y + cx, sp * x + cp * y + cy

    def deriv(t):
        x, y = -rx * math.sin(t), ry * math.cos(t)
        return cp * x - sp * y, sp * x + cp * y
    t = t1
    for _ in range(n):
        a, b = pt(t), pt(t + step)
        da, db = deriv(t), deriv(t + step)
        out.append((a, (a[0] + k * da[0], a[1] + k * da[1]), (b[0] - k * db[0], b[1] - k * db[1]), b))
        t += step
    out[-1] = (*out[-1][:3], (x2, y2))
    return out


def parse_d(d: str) -> list[dict]:
    """Atributo «d» completo → subtrazados de Bézier cúbicas."""
    sc = _Scanner(d)
    subs: list[dict] = []
    cur = None
    x = y = sx = sy = 0.0
    last_c = last_q = None  # segundo punto de control anterior (para S y T)
    cmd = None

    def add_cubic(c1, c2, p):
        nonlocal x, y
        cur["nodes"][-1]["o"] = [c1[0], c1[1]]
        cur["nodes"].append({"p": [p[0], p[1]], "i": [c2[0], c2[1]], "o": [p[0], p[1]]})
        x, y = p

    try:
        while not sc.done():
            c = sc.command()
            if c is not None:
                cmd = c
            elif cmd is None or cmd in "Zz":
                break  # números sueltos sin orden: se para, como los navegadores
            rel = cmd.islower()
            C = cmd.upper()
            if C == "Z":
                if cur is not None:
                    ns = cur["nodes"]
                    if len(ns) > 1 and math.dist(ns[0]["p"], ns[-1]["p"]) < 1e-6:
                        ns[0]["i"] = ns[-1]["i"]
                        ns.pop()
                    cur["closed"] = True
                    x, y = sx, sy
                cur = None
                last_c = last_q = None
                continue
            if C == "M":
                a, b = sc.number(), sc.number()
                x, y = (x + a, y + b) if rel else (a, b)
                sx, sy = x, y
                cur = {"nodes": [VM.corner(x, y)], "closed": False}
                subs.append(cur)
                cmd = "l" if rel else "L"
                last_c = last_q = None
                continue
            if cur is None:  # dibujar tras una Z sin M: se sigue desde el punto de inicio
                cur = {"nodes": [VM.corner(x, y)], "closed": False}
                subs.append(cur)
            ox, oy = (x, y) if rel else (0.0, 0.0)
            if C == "L":
                p = (sc.number() + ox, sc.number() + oy)
                cur["nodes"].append(VM.corner(*p))
                x, y = p
                last_c = last_q = None
            elif C == "H":
                x = sc.number() + ox
                cur["nodes"].append(VM.corner(x, y))
                last_c = last_q = None
            elif C == "V":
                y = sc.number() + oy
                cur["nodes"].append(VM.corner(x, y))
                last_c = last_q = None
            elif C == "C":
                v = [sc.number() for _ in range(6)]
                c2 = (v[2] + ox, v[3] + oy)
                add_cubic((v[0] + ox, v[1] + oy), c2, (v[4] + ox, v[5] + oy))
                last_c, last_q = c2, None
            elif C == "S":
                v = [sc.number() for _ in range(4)]
                c1 = (2 * x - last_c[0], 2 * y - last_c[1]) if last_c else (x, y)
                c2 = (v[0] + ox, v[1] + oy)
                add_cubic(c1, c2, (v[2] + ox, v[3] + oy))
                last_c, last_q = c2, None
            elif C in "QT":
                if C == "Q":
                    v = [sc.number() for _ in range(4)]
                    q, p = (v[0] + ox, v[1] + oy), (v[2] + ox, v[3] + oy)
                else:
                    q = (2 * x - last_q[0], 2 * y - last_q[1]) if last_q else (x, y)
                    p = (sc.number() + ox, sc.number() + oy)
                add_cubic((x + 2 / 3 * (q[0] - x), y + 2 / 3 * (q[1] - y)),
                          (p[0] + 2 / 3 * (q[0] - p[0]), p[1] + 2 / 3 * (q[1] - p[1])), p)
                last_q, last_c = q, None
            elif C == "A":
                rx, ry, phi = sc.number(), sc.number(), sc.number()
                fa, fs = sc.flag(), sc.flag()
                p = (sc.number() + ox, sc.number() + oy)
                for _a, c1, c2, b0 in _arc_to_cubics(x, y, rx, ry, phi, fa, fs, *p):
                    add_cubic(c1, c2, b0)
                x, y = p
                if not cur["nodes"] or math.dist(cur["nodes"][-1]["p"], p) > 1e-9:
                    cur["nodes"].append(VM.corner(*p))
                last_c = last_q = None
    except ValueError:
        pass  # como los navegadores: se pinta hasta el primer error
    return [s for s in subs if len(s["nodes"]) >= 2]


_TF = re.compile(r"(matrix|translate|scale|rotate|skewX|skewY)\s*\(([^)]*)\)")


def parse_transform(s: str | None) -> list[float]:
    m = list(VM.IDENTITY)
    for name, args in _TF.findall(s or ""):
        v = [float(a) for a in re.findall(_NUM, args)]
        if name == "matrix" and len(v) == 6:
            t = v
        elif name == "translate" and v:
            t = VG.translate(v[0], v[1] if len(v) > 1 else 0)
        elif name == "scale" and v:
            t = VG.scale(v[0], v[1] if len(v) > 1 else v[0])
        elif name == "rotate" and v:
            t = VG.rotate(v[0]) if len(v) < 3 else VG.about(VG.rotate(v[0]), v[1], v[2])
        elif name == "skewX" and v:
            t = [1, 0, math.tan(math.radians(v[0])), 1, 0, 0]
        elif name == "skewY" and v:
            t = [1, math.tan(math.radians(v[0])), 0, 1, 0, 0]
        else:
            continue
        m = VG.mul(m, t)
    return m


UNITS = {"px": 1.0, "pt": 96 / 72, "pc": 16.0, "mm": 96 / 25.4, "cm": 96 / 2.54, "in": 96.0, "em": 16.0,
         "ex": 8.0, "": 1.0}


def length(s, ref: float = 100.0, default: float = 0.0) -> float:
    if s is None:
        return default
    m = re.match(rf"\s*({_NUM})\s*([a-z%]*)", str(s))
    if not m:
        return default
    v, u = float(m.group(1)), m.group(2)
    if u == "%":
        return v / 100 * ref
    return v * UNITS.get(u, 1.0)


# ------------------------------------------------------------------ importar: estilos

INHERITED = ("fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin", "stroke-dasharray",
             "fill-rule", "fill-opacity", "stroke-opacity", "color", "visibility", "font-family", "font-size",
             "font-weight", "font-style", "text-anchor", "letter-spacing", "word-spacing")
OWN = ("opacity", "display")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _parse_css(text: str) -> list[tuple[str, dict]]:
    rules = []
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    for sel, body in re.findall(r"([^{}]+)\{([^}]*)\}", text):
        decl = _decls(body)
        for s in sel.split(","):
            s = s.strip()
            if s:
                rules.append((s, decl))
    return rules


def _decls(body: str) -> dict:
    out = {}
    for part in body.split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.strip().replace("!important", "").strip()
    return out


def _css_match(sel: str, el: ET.Element) -> bool:
    """Selectores sencillos: etiqueta, .clase, #id y combinaciones sin espacios (rect.st0)."""
    if " " in sel or ">" in sel:
        sel = sel.replace(">", " ").split()[-1]
    m = re.fullmatch(r"([a-zA-Z][\w-]*)?((?:[.#][\w-]+)*)", sel)
    if not m:
        return False
    tag, rest = m.group(1), m.group(2)
    if tag and _local(el.tag) != tag:
        return False
    classes = (el.get("class") or "").split()
    for kind, name in re.findall(r"([.#])([\w-]+)", rest):
        if kind == "." and name not in classes:
            return False
        if kind == "#" and el.get("id") != name:
            return False
    return bool(tag or rest)


@dataclass
class ImportReport:
    shapes: int = 0
    images: int = 0
    texts: int = 0
    ignored: dict = field(default_factory=dict)
    width: float = 0.0
    height: float = 0.0

    def skip(self, what: str):
        self.ignored[what] = self.ignored.get(what, 0) + 1

    def summary(self) -> str:
        s = f"{self.shapes} formas, {self.texts} textos, {self.images} imágenes"
        if self.ignored:
            s += " · ignorado: " + ", ".join(f"{k} ×{v}" for k, v in sorted(self.ignored.items()))
        return s


class _Importer:
    SKIP = {"defs", "title", "desc", "metadata", "style", "script", "linearGradient", "radialGradient",
            "clipPath", "mask", "pattern", "filter", "symbol", "marker", "namedview", "sodipodi:namedview"}
    untrusted = False   # SVG de fuera (internet, IA, portapapeles): las imágenes solo pueden ir dentro (data:)

    def __init__(self, root: ET.Element, base_dir: str, report: ImportReport):
        self.base_dir = base_dir
        self.report = report
        self.rules: list[tuple[str, dict]] = []
        self.ids: dict[str, ET.Element] = {}
        self.grads: dict[str, str] = {}
        self.pat_depth = 0
        for el in root.iter():
            if el.get("id"):
                self.ids[el.get("id")] = el
            if _local(el.tag) == "style" and el.text:
                self.rules += _parse_css(el.text)
        for gid, el in self.ids.items():
            if _local(el.tag) in ("linearGradient", "radialGradient"):
                self.grads[gid] = self._gradient(el) or self._grad_color(el, 0)
            elif _local(el.tag) == "pattern":
                self.grads[gid] = {"type": "pattern", "_el": gid}         # se lee al usarlo (`_pattern`)

    def _pattern(self, ref: dict, box):
        """<pattern> → relleno de patrón: lo exacto si lo escribió PhootFlow (y el archivo es de confianza); si no, su
        contenido convertido como cualquier otro grupo."""
        import vector_pattern as VPT
        el = self.ids[ref["_el"]]
        op = ref.get("opacity", 1.0)
        raw = el.get(VPT.ATTR)
        if raw and not self.untrusted:
            try:
                got = VP.normalize(dict(json.loads(raw)))
                if got:
                    return _with_alpha(got, op)
            except (ValueError, TypeError, KeyError):
                pass
        chain, seen = [el], {id(el)}
        while len(chain) < 8:
            nxt = self.ids.get((chain[-1].get(f"{{{XLINK}}}href") or chain[-1].get("href") or "").lstrip("#"))
            if nxt is None or id(nxt) in seen or _local(nxt.tag) != "pattern":
                break
            chain.append(nxt)
            seen.add(id(nxt))
        attr = lambda k, d=None: next((e.get(k) for e in chain if e.get(k) is not None), d)  # noqa: E731
        body = next((e for e in chain if len(e)), None)
        if body is None or self.pat_depth >= 3:
            return "#808080"
        self.pat_depth += 1
        try:
            kids = [k for k in (self.convert(ch, self.props(body, {}), 1) for ch in body) if k is not None]
        finally:
            self.pat_depth -= 1
        bw, bh = box[2] - box[0], box[3] - box[1]
        user = attr("patternUnits") == "userSpaceOnUse"

        def coord(k, side, start):
            v = attr(k, "0").strip()
            if user:
                return length(v)
            return (_float(v[:-1], 0) / 100 if v.endswith("%") else _float(v, 0)) * side + start
        x, y, w, h = coord("x", bw, box[0]), coord("y", bh, box[1]), coord("width", bw, 0), coord("height", bh, 0)
        vb = [float(v) for v in re.findall(_NUM, attr("viewBox") or "")]
        inner = VM.group(kids)
        if len(vb) == 4 and vb[2] > 0 and vb[3] > 0:
            s = min(w / vb[2], h / vb[3])
            inner["transform"] = [s, 0, 0, s, x + (w - vb[2] * s) / 2 - vb[0] * s, y + (h - vb[3] * s) / 2 - vb[1] * s]
        elif attr("patternContentUnits") == "objectBoundingBox":
            inner["transform"] = [bw, 0, 0, bh, box[0], box[1]]
        elif not user:
            inner["transform"] = VG.translate(x, y)
        got = VPT.from_svg([inner], x, y, w, h, parse_transform(attr("patternTransform")), box, ref["_el"], op)
        return got or "#808080"

    def _chain(self, el):
        """El degradado y los que enlaza con href (heredan atributos y paradas), del propio al último."""
        out, seen = [el], {id(el)}
        while len(out) < 8:
            ref = (out[-1].get(f"{{{XLINK}}}href") or out[-1].get("href") or "").lstrip("#")
            nxt = self.ids.get(ref)
            if nxt is None or id(nxt) in seen or _local(nxt.tag) not in ("linearGradient", "radialGradient"):
                break
            out.append(nxt)
            seen.add(id(nxt))
        return out

    def _gradient(self, el):
        """<linearGradient>/<radialGradient> → degradado «en bruto» con las coordenadas del archivo; se pasa a
        unidades de la caja (`_resolve`) cuando ya se conoce la geometría del objeto que lo usa."""
        chain = self._chain(el)
        attr = (lambda k, d=None: next((e.get(k) for e in chain if e.get(k) is not None), d))
        stops_el = next(([s for s in e if _local(s.tag) == "stop"] for e in chain
                         if any(_local(s.tag) == "stop" for s in e)), [])
        stops, last = [], 0.0
        for st in stops_el:
            props = _decls(st.get("style") or "")
            off = props.get("offset", st.get("offset", "0")).strip()
            o = _float(off[:-1], 0) / 100 if off.endswith("%") else _float(off, 0)
            last = o = max(last, min(1.0, max(0.0, o)))  # nunca hacia atrás (regla de SVG)
            c = parse_color(props.get("stop-color", st.get("stop-color", "#000000"))) or "#000000"
            op = _float(props.get("stop-opacity", st.get("stop-opacity", 1)), 1.0)
            stops.append({"o": o, "c": _with_alpha(c, op) if c else "#00000000"})
        if not stops:
            return None
        user = attr("gradientUnits") == "userSpaceOnUse"

        def coord(k, default):
            v = attr(k)
            if v is None:
                return default
            v = v.strip()
            if v.endswith("%"):
                return _float(v[:-1], 0) / 100
            return length(v) if user else _float(v, default)

        spread = attr("spreadMethod", "pad")
        if _local(el.tag) == "linearGradient":
            g = VP.linear(stops, coord("x1", 0.0), coord("y1", 0.0), coord("x2", 1.0), coord("y2", 0.0), spread)
        else:
            cx, cy = coord("cx", 0.5), coord("cy", 0.5)
            g = VP.radial(stops, cx, cy, coord("r", 0.5), coord("fx", cx), coord("fy", cy), spread)
        g["_svg"] = {"user": user, "m": parse_transform(attr("gradientTransform"))}
        return g

    def _resolve(self, node: dict) -> None:
        st = node.get("style")
        if not st:
            return
        box = None
        for k in ("fill", "stroke"):
            g = st.get(k)
            if isinstance(g, dict) and "_el" in g:
                if k == "fill":
                    st[k] = self._pattern(g, VG.subs_bbox(VG.shape_subs(node)) or (0.0, 0.0, 1.0, 1.0))
                else:
                    st[k] = "#808080"
                    self.report.skip("patrón en un trazo (queda gris)")
                continue
            if not (isinstance(g, dict) and "_svg" in g):
                continue
            info = g.pop("_svg")
            if box is None:
                box = VG.subs_bbox(VG.shape_subs(node)) or (0.0, 0.0, 1.0, 1.0)
            st[k] = VP.user_to_bbox(g, box, info["m"]) if info["user"] else VP.bbox_transform(g, info["m"])

    def _grad_color(self, el, depth):
        stops = [s for s in el if _local(s.tag) == "stop"]
        if not stops and depth < 5:
            ref = (el.get(f"{{{XLINK}}}href") or el.get("href") or "").lstrip("#")
            if ref in self.ids:
                return self._grad_color(self.ids[ref], depth + 1)
        for s in stops:
            props = _decls(s.get("style") or "")
            c = parse_color(props.get("stop-color", s.get("stop-color", "#000000")))
            op = float(props.get("stop-opacity", s.get("stop-opacity", 1)) or 1)
            return _with_alpha(c or "#000000", op) if c else None
        return "#808080"

    def props(self, el: ET.Element, inherited: dict) -> dict:
        p = {k: v for k, v in inherited.items() if k in INHERITED}  # display y opacity no se heredan
        for k in INHERITED + OWN:
            if el.get(k) is not None:
                p[k] = el.get(k)
        for sel, decl in self.rules:
            if _css_match(sel, el):
                p.update({k: v for k, v in decl.items() if k in INHERITED + OWN})
        if el.get("style"):
            p.update({k: v for k, v in _decls(el.get("style")).items() if k in INHERITED + OWN})
        if str(p.get("color", "")).strip().lower() in ("currentcolor", "inherit"):  # = el color de arriba
            if inherited.get("color") is None:
                p.pop("color", None)
            else:
                p["color"] = inherited["color"]
        return p

    def style(self, p: dict) -> dict:
        cur = parse_color(p.get("color", "#000000")) or "#000000"
        fill = parse_color(p.get("fill"), cur, self.grads)
        fill = "#000000" if fill == "" else fill
        stroke = parse_color(p.get("stroke"), cur, self.grads) or None
        fo = _float(p.get("fill-opacity"), 1.0)
        so = _float(p.get("stroke-opacity"), 1.0)
        dash = p.get("stroke-dasharray", "none")
        dash = [] if dash in ("none", "") else [length(v) for v in re.findall(_NUM, dash)]
        return VM.style(fill=_with_alpha(fill, fo), stroke=_with_alpha(stroke, so),
                        stroke_w=length(p.get("stroke-width"), default=1.0),
                        cap=p.get("stroke-linecap", "butt"), join=p.get("stroke-linejoin", "miter")
                        if p.get("stroke-linejoin") in ("miter", "round", "bevel") else "miter",
                        dash=dash, fill_rule="evenodd" if p.get("fill-rule") == "evenodd" else "nonzero")

    def convert(self, el: ET.Element, inherited: dict, depth: int = 0) -> dict | None:
        tag = _local(el.tag)
        if tag in self.SKIP or depth > 64:
            return None
        if tag == "g" and el.get("data-pf-clip"):           # recortado a la de abajo (PhootFlow): el <g> solo lleva la máscara
            kid = next((k for k in (self.convert(ch, inherited, depth + 1) for ch in el) if k is not None), None)
            if kid is not None:
                kid["clip"] = True
            return kid
        p = self.props(el, inherited)
        if p.get("display") == "none" and tag != "g":
            return None
        tf = parse_transform(el.get("transform"))
        node = None
        if tag == "g" and el.get("data-pf-type") == "vwidth":  # trazo de ancho variable de PhootFlow
            import vector_width as VW
            body = next((ch for ch in el if _local(ch.tag) != "path" or not ch.get(VW.OUTLINE_ATTR)), None)
            node = self.convert(body, p, depth + 1) if body is not None else None
            if node is None or node.get("type") == "group":
                node = None
            else:
                try:
                    keep = json.loads(el.get("data-pf-stroke") or "{}")
                except ValueError:
                    keep = {}
                st = dict(node.get("style") or {})
                st.update({k: v for k, v in keep.items() if isinstance(k, str)} if isinstance(keep, dict) else {})
                prof = VW.from_attr(el.get(VW.ATTR))
                if prof:
                    st["width"] = prof
                node["style"] = st
                node["id"] = VM.new_id()
        if node is not None:
            pass
        elif tag in ("g", "a", "switch"):
            if el.get("data-pf-symcopy"):  # copias de una simetría nuestra: las rehace la propia simetría
                return None
            kids = [c for c in (self.convert(ch, p, depth + 1) for ch in el) if c is not None]
            if not kids:
                return None
            node = VM.group(kids, name=el.get(f"{{{INKSCAPE}}}label") or el.get("data-name") or el.get("id") or "")
            import vector_symmetry as VSY
            sym = VSY.from_attr(el.get(VSY.ATTR))
            if sym:
                node["symmetry"] = sym
            if el.get("data-pf-warp") and not self.untrusted:  # deformado: con sus originales (vector_warp)
                import vector_warp as VWP
                w = VWP.from_attr(el.get("data-pf-warp"))
                if w:
                    node["warp"] = w
                    node["children"] = copy.deepcopy(w["src"]) if w.get("editing") else VWP.result(w)
            if not self.untrusted and el.get("data-pf-weave-patch"):
                node["weave_patch"] = node["locked"] = True
            if not self.untrusted and el.get("data-pf-weave"):  # trazos entrelazados (vector_weave)
                import vector_weave as VWV
                w = VWV.from_attr(el.get("data-pf-weave"), kids)
                if w:
                    node["weave"] = w
            if el.get("data-pf-pattern-src"):  # el motivo de un patrón (vector_pattern)
                try:
                    s = json.loads(el.get("data-pf-pattern-src"))
                    node["pattern_src"] = {"id": str(s["id"]), "arr": str(s.get("arr", "grid")),
                                           **{k: float(s[k]) for k in ("x", "y", "w", "h")}}
                except (ValueError, TypeError, KeyError):
                    pass
            if el.get("data-pf-symbol"):  # el documento lo enlaza al guardar el paso (vector_symbols.adopt)
                node["symbol"] = el.get("data-pf-symbol")
        elif tag == "svg":  # <svg> anidado: su x/y como traslación
            kids = [c for c in (self.convert(ch, p, depth + 1) for ch in el) if c is not None]
            if not kids:
                return None
            node = VM.group(kids, name=el.get("id") or "SVG")
            tf = VG.mul(tf, VG.translate(length(el.get("x")), length(el.get("y"))))
        elif tag == "use":
            ref = (el.get(f"{{{XLINK}}}href") or el.get("href") or "").lstrip("#")
            if ref in self.ids and depth < 32:
                src = self.ids[ref]
                inner = self.convert_any(src, p, depth + 1)
                if inner is not None:
                    node = VM.group([inner], name=el.get("id") or f"Uso de {ref}")
                    tf = VG.mul(tf, VG.translate(length(el.get("x")), length(el.get("y"))))
        elif tag == "image":
            node = self.image(el)
        elif tag in ("rect", "circle", "ellipse", "line", "polyline", "polygon", "path"):
            node = self.shape(el, tag, p)
        elif tag == "text":
            node = self.text(el, p)
        else:
            self.report.skip({"tspan": "texto", "textPath": "texto en trazado", "foreignObject": "HTML"}
                             .get(tag, tag))
            return None
        if node is None:
            return None
        if node.get("type") not in ("group", "image", "raster"):
            self._resolve(node)
        if el.get("id") and node.get("name") in ("", VM.TYPE_NAMES.get(node["type"])):
            node["name"] = el.get("data-name") or el.get("id")
        elif el.get("data-name"):
            node["name"] = el.get("data-name")
        node["transform"] = VG.mul(tf, node.get("transform", VM.IDENTITY))
        node["opacity"] = max(0.0, min(1.0, _float(p.get("opacity"), 1.0)))
        if p.get("display") == "none" or p.get("visibility") == "hidden":
            node["visible"] = False
        if el.get("data-pf-locked") == "1":
            node["locked"] = True
        if el.get("data-pf-fx"):  # efectos de PhootFlow (el <filter> que los acompaña se ignora)
            import vector_effects as VFX
            fx = VFX.from_attr(el.get("data-pf-fx"))
            if fx:
                node["fx"] = fx
        if el.get("data-pf-blend") in BLEND_CSS:
            node["blend"] = el.get("data-pf-blend")
        if el.get("data-pf-mask"):
            mk = self._own_mask(el.get("data-pf-mask"), depth)
            if mk:
                node["mask"] = mk
        return node

    def _own_mask(self, raw: str, depth: int) -> dict | None:
        """La máscara de un nodo nuestro, otra vez editable."""
        try:
            meta = json.loads(raw)
            src = self.ids.get(str(meta["id"]))
            box = [float(v) for v in meta.get("box") or ()]
        except (ValueError, TypeError, KeyError):
            return None
        if src is None or _local(src.tag) != "mask":
            return None
        src = next((ch for ch in src if ch.get("data-pf-in")), src)
        mk = next((k for k in (self.convert(ch, {}, depth + 1) for ch in src if not ch.get("data-pf-skip")) if k is not None), None)
        if len(box) == 5 and box[4] > 0 and (mk is None or mk.get("type") == "raster"):
            import vector_raster as VRA                      # la de pintura vuelve a su tamaño entero (el PNG trae solo lo pintado)
            full = VRA.make(*box[:2], max(1, min(20000, round(box[2]))), max(1, min(20000, round(box[3]))), scale=box[4])
            got = VRA.flatten(mk) if mk else None
            if got:
                VRA.from_rgba(full, got[0], got[1][0] + round((mk["x"] - box[0]) / box[4]), got[1][1] + round((mk["y"] - box[1]) / box[4]))
            mk = full
        if mk is None or mk.get("type") == "group":
            return None
        mk["invert"], mk["visible"] = bool(meta.get("invert")), bool(meta.get("visible", True))
        return mk

    def convert_any(self, el, p, depth):
        """Para <use>: los <symbol> y lo que haya en <defs> también se dibujan al usarlos."""
        if _local(el.tag) == "symbol":
            kids = [c for c in (self.convert(ch, self.props(el, p), depth + 1) for ch in el) if c is not None]
            return VM.group(kids, name=el.get("id") or "Símbolo") if kids else None
        saved = self.SKIP
        self.SKIP = saved - {"symbol"}
        try:
            return self.convert(el, p, depth)
        finally:
            self.SKIP = saved

    def image(self, el):
        href = el.get(f"{{{XLINK}}}href") or el.get("href") or ""
        if not href:
            return None
        if el.get("data-pf-type") == "raster" and href.startswith("data:image/png;base64,"):
            n = _raster_from_png(href, el)   # pintura de PhootFlow: vuelve a ser pintable
            if n is not None:
                return n
        if not href.startswith("data:"):
            if self.untrusted:   # nunca se lee un archivo del equipo por lo que diga un SVG de fuera
                self.report.skip("imagen externa (no se lee del disco)")
                return None
            if href.startswith("file:"):
                href = href[5:].lstrip("/")
            if not os.path.isabs(href):
                href = os.path.normpath(os.path.join(self.base_dir, href))
            if not os.path.exists(href):
                self.report.skip("imagen que no se encuentra")
                return None
        self.report.images += 1
        return VM.image(href, length(el.get("x")), length(el.get("y")), length(el.get("width"), default=100),
                        length(el.get("height"), default=100), name=el.get("id") or "")

    def text_on_path(self, el, p, tp):
        """<text><textPath href="#curva">: texto en trazado con la curva copiada (en su sistema de coordenadas;
        la transformación propia de la curva no se aplica). Lo nuestro trae `data-pf-onpath` exacto."""
        import vector_textpath as VTP
        txt = " ".join("".join(tp.itertext()).split()) if el.get(
            "{http://www.w3.org/XML/1998/namespace}space") != "preserve" else "".join(tp.itertext())
        if not txt.strip():
            return None
        op = None
        try:
            meta = json.loads(el.get("data-pf-onpath") or "null")
            if isinstance(meta, dict) and meta.get("subs"):
                op = dict(VTP.DEFAULT, **{k: meta[k] for k in ("subs", "start", "flip", "shift") if k in meta})
        except ValueError:
            op = None
        if op is None:
            ref = (tp.get("href") or tp.get("{http://www.w3.org/1999/xlink}href") or "").lstrip("#")
            src = self.ids.get(ref)
            if src is None:
                self.report.skip("texto en trazado sin su curva")
                return None
            if _local(src.tag) == "path":
                subs = parse_d(src.get("d") or "")
            else:
                shp = self.shape(src, _local(src.tag), {})
                self.report.shapes -= 1 if shp is not None else 0
                subs = VG.shape_subs(shp) if shp is not None else []
            if not subs:
                self.report.skip("texto en trazado sin su curva")
                return None
            so = str(tp.get("startOffset") or "0").strip()
            sub = subs[0]
            if so.endswith("%"):
                start = _float(so, 0.0)
            else:
                L = VTP._sub_qpath(sub, False).length()
                start = (length(so) / L) if L else 0.0
            flip = tp.get("side") == "right"
            op = dict(VTP.DEFAULT, subs=[sub], start=(1 - start) if flip else start, flip=flip,
                      shift=-length(tp.get("dy")) if tp.get("dy") else 0.0)
        tmp = ET.Element("text", {k: v for k, v in el.attrib.items()})
        tmp.text = txt
        tmp.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        n = self.text(tmp, p)
        if n is None:
            return None
        anchor = tp.get("text-anchor") or _decls(tp.get("style") or "").get("text-anchor")
        if anchor:  # Inkscape y otros lo ponen en el propio <textPath>
            n["align"] = {"middle": "center", "end": "right"}.get(anchor, "left")
        n["on_path"] = op
        n["x"], n["y"] = VTP.anchor_point(n)
        return n

    def text(self, el, p):
        """<text> con sus <tspan>: un tspan con x, y o dy empieza otra línea (así lo escriben Illustrator,
        Inkscape y Figma); los demás siguen en la misma."""
        size = length(p.get("font-size"), default=16.0)
        tp = next((ch for ch in el if _local(ch.tag) == "textPath"), None)
        if tp is not None:
            return self.text_on_path(el, p, tp)
        lines, cur = [], [(el.text or "")]
        x0, y0 = length(el.get("x")), length(el.get("y"))
        first_y, dys = None, []

        def walk(e, depth):
            nonlocal cur, first_y, x0
            for ch in e:
                if _local(ch.tag) == "tspan":
                    new_line = ch.get("dy") is not None or ch.get("y") is not None or ch.get("x") is not None
                    if new_line and "".join(cur).strip():
                        lines.append("".join(cur))
                        cur = []
                        if ch.get("dy") is not None:
                            dys.append(length(ch.get("dy")))
                    if new_line and first_y is None and ch.get("y") is not None:
                        first_y = length(ch.get("y"))
                    if new_line and ch.get("x") is not None and not lines and not "".join(cur).strip():
                        x0 = length(ch.get("x"))
                    cur.append(ch.text or "")
                    if depth < 8:
                        walk(ch, depth + 1)
                cur.append(ch.tail or "")
        walk(el, 0)
        lines.append("".join(cur))
        lines = [ln.replace("\t", " ") for ln in lines]
        if el.get("{http://www.w3.org/XML/1998/namespace}space") != "preserve":
            lines = [" ".join(ln.split()) for ln in lines]
        while lines and not lines[-1].strip():
            lines.pop()
        while lines and not lines[0].strip():
            lines.pop(0)
        if not lines:
            return None
        lh = _float(el.get("data-pf-lh"), 0.0) or ((sum(dys) / len(dys) / size) if dys and size else 1.2)
        weight = str(p.get("font-weight", "400")).lower()
        weight = {"normal": 400, "bold": 700, "bolder": 800, "lighter": 300}.get(weight) or int(_float(weight, 400))
        family = (p.get("font-family") or "Segoe UI").split(",")[0].strip().strip("'\"") or "Segoe UI"
        anchor = p.get("text-anchor", "start")
        st = self.style(p)
        ls = p.get("letter-spacing")
        tracking = (length(ls) / size * 1000) if ls not in (None, "normal") and size else 0.0
        ws = p.get("word-spacing")
        more = {"word_spacing": length(ws) / size * 1000} if ws not in (None, "normal", "0") and size else {}
        self.report.texts += 1
        return VM.text("\n".join(lines), x0, first_y if first_y is not None and not el.get("y") else y0, st,
                       family=family, size=size, weight=weight, italic=p.get("font-style") in ("italic", "oblique"),
                       align={"middle": "center", "end": "right"}.get(anchor, "left"), line_height=lh,
                       tracking=tracking, **more)

    def shape(self, el, tag, p):
        g = el.get
        if g("data-pf-type") == "artboard-bg":  # el fondo de mesa que pone nuestra propia exportación
            return None
        st = self.style(p)
        if tag == "rect":
            w, h = length(g("width")), length(g("height"))
            if w <= 0 or h <= 0:
                return None
            rx = g("rx") if g("rx") is not None else g("ry")
            n = VM.rect(length(g("x")), length(g("y")), w, h, length(rx), st)
        elif tag == "circle":
            r = length(g("r"))
            if r <= 0:
                return None
            n = VM.ellipse(length(g("cx")), length(g("cy")), r, r, st)
        elif tag == "ellipse":
            rx, ry = length(g("rx")), length(g("ry"))
            if rx <= 0 or ry <= 0:
                return None
            n = VM.ellipse(length(g("cx")), length(g("cy")), rx, ry, st)
        elif tag == "line":
            n = VM.line(length(g("x1")), length(g("y1")), length(g("x2")), length(g("y2")), st)
        elif tag == "polygon" and g("data-pf-type") == "polygon" and g("data-pf-geo"):
            v = [float(x) for x in re.findall(_NUM, g("data-pf-geo"))]
            if len(v) < 7:
                return None
            n = VM.polygon(v[0], v[1], v[2], int(v[4]), v[5], v[6], st, ry=v[3])
        elif tag == "path" and g("data-pf-type") == "brush" and g("data-pf-pts"):
            v = [float(x) for x in re.findall(_NUM, g("data-pf-pts"))]
            try:
                brush = json.loads(g("data-pf-brush") or "{}")
            except ValueError:
                brush = {}
            pts = [v[k:k + 3] for k in range(0, len(v) - 2, 3)]
            if not pts or not isinstance(brush, dict):
                return None
            n = VM.brush_stroke(pts, _float(g("data-pf-size"), 1.0), brush)
            n["style"] = dict(st, stroke=None, stroke_w=0.0)
        elif tag in ("polyline", "polygon"):
            vals = [float(x) for x in re.findall(_NUM, g("points") or "")]
            pts = list(zip(vals[0::2], vals[1::2]))
            if len(pts) < 2:
                return None
            n = VM.path([{"nodes": [VM.corner(x, y) for x, y in pts], "closed": tag == "polygon"}], st)
        else:
            subs = parse_d(g("d") or "")
            if not subs:
                return None
            n = VM.path(subs, st)
        self.report.shapes += 1
        return n


def _float(v, default: float) -> float:
    try:
        return float(str(v).strip().rstrip("%")) / (100 if str(v).strip().endswith("%") else 1)
    except (TypeError, ValueError):
        return default


UNTRUSTED_MAX_BYTES = 20 * 1024 * 1024
UNTRUSTED_MAX_ELEMENTS = 200_000
UNTRUSTED_MAX_DEPTH = 64


def _check_untrusted(root: ET.Element) -> None:
    """Límites de un SVG de fuera: elementos y anidado (sin recursión: un SVG hondo no tumba Python)."""
    n = 0
    stack = [(root, 0)]
    while stack:
        el, depth = stack.pop()
        n += 1
        if n > UNTRUSTED_MAX_ELEMENTS:
            raise ValueError("El SVG tiene demasiados elementos")
        if depth > UNTRUSTED_MAX_DEPTH:
            raise ValueError("El SVG está anidado demasiado hondo")
        stack.extend((c, depth + 1) for c in el)


def parse_svg(text: str | bytes, base_dir: str = "", untrusted: bool = False,
              color: str | None = None) -> tuple[dict, ImportReport]:
    """SVG → (grupo con todo, ya en píxeles del documento, informe). El grupo tiene ancho y alto en «_size».
    `untrusted` (SVG de internet, de la IA o del portapapeles): DOCTYPE y entidades rechazados en todo el texto,
    límites de tamaño, elementos y anidado, e imágenes solo dentro del SVG (`data:`), nunca del disco.
    `color`: el de «currentColor» si el SVG no dice otro (los iconos de Graphics lo eligen; por defecto, negro)."""
    if isinstance(text, str):
        text = text.encode("utf-8")
    if b"<!ENTITY" in text[:4096]:
        raise ValueError("El SVG declara entidades: no se abre por seguridad")
    if untrusted:
        if len(text) > UNTRUSTED_MAX_BYTES:
            raise ValueError("El SVG es demasiado grande para abrirlo")
        if re.search(rb"<!(DOCTYPE|ENTITY)", text, re.I):
            raise ValueError("El SVG declara DOCTYPE o entidades: no se abre por seguridad")
    root = ET.fromstring(text)
    if _local(root.tag) != "svg":
        raise ValueError("No es un archivo SVG")
    if untrusted:
        _check_untrusted(root)
    rep = ImportReport()
    imp = _Importer(root, base_dir, rep)
    imp.untrusted = untrusted
    vb = [float(v) for v in re.findall(_NUM, root.get("viewBox") or "")]
    w = length(root.get("width"), default=vb[2] if len(vb) == 4 else 300)
    h = length(root.get("height"), default=vb[3] if len(vb) == 4 else 150)
    if str(root.get("width", "")).endswith("%") or root.get("width") is None:
        w = vb[2] if len(vb) == 4 else 300
    if str(root.get("height", "")).endswith("%") or root.get("height") is None:
        h = vb[3] if len(vb) == 4 else 150
    m = list(VM.IDENTITY)
    if len(vb) == 4 and vb[2] > 0 and vb[3] > 0:
        par = (root.get("preserveAspectRatio") or "xMidYMid meet").split()
        sx, sy = w / vb[2], h / vb[3]
        if par[0] != "none":
            s = min(sx, sy) if (len(par) < 2 or par[1] == "meet") else max(sx, sy)
            tx = (w - vb[2] * s) * {"Min": 0, "Mid": 0.5, "Max": 1}.get(par[0][1:4], 0.5)
            ty = (h - vb[3] * s) * {"Min": 0, "Mid": 0.5, "Max": 1}.get(par[0][5:8], 0.5)
            sx = sy = s
        else:
            tx = ty = 0.0
        m = VG.mul(VG.translate(tx, ty), VG.mul(VG.scale(sx, sy), VG.translate(-vb[0], -vb[1])))
    p = imp.props(root, {"color": color} if color else {})
    kids = [c for c in (imp.convert(ch, p) for ch in root) if c is not None]
    g = VM.group(kids, name="SVG importado")
    g["transform"] = m
    rep.width, rep.height = w, h
    return g, rep


def import_layers(doc_group: dict) -> list[dict]:
    """Si el SVG traía capas (grupos de primer nivel con nombre), se convierten en capas del documento."""
    out = []
    m = doc_group.get("transform", VM.IDENTITY)
    loose = []
    for k in doc_group["children"]:
        if k["type"] == "group":
            k["transform"] = VG.mul(m, k["transform"])
            k["layer"] = True
            out.append(k)
        else:
            loose.append(k)
    if loose:
        g = VM.group(loose, name="Capa 1", layer=True)
        g["transform"] = list(m)
        out.insert(0, g)
    return out


def import_svg_file(path: str) -> tuple[dict, ImportReport]:
    with open(path, "rb") as f:
        data = f.read()
    return parse_svg(data, os.path.dirname(os.path.abspath(path)))


def open_svg_as_document(path: str) -> tuple[dict, ImportReport]:
    """Un SVG abierto como documento nuevo: una mesa del tamaño del SVG y sus grupos como capas."""
    g, rep = import_svg_file(path)
    doc = VM.new_document(rep.width or 1080, rep.height or 1080, os.path.splitext(os.path.basename(path))[0])
    doc["root"]["children"] = import_layers(g) or [VM.group(name="Capa 1", layer=True)]
    return VM.normalize(doc), rep


def _raster_from_png(href: str, el):
    """<image data-pf-type="raster"> con el PNG incrustado -> nodo raster con esos píxeles."""
    import cv2
    import numpy as np

    import vector_raster as VRA
    try:
        data = np.frombuffer(base64.b64decode(href.split(",", 1)[1]), np.uint8)
        img = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
    except (ValueError, IndexError):
        return None
    if img is None or img.ndim != 3:
        return None
    if img.shape[2] == 3:
        img = np.concatenate([img, np.full(img.shape[:2] + (1,), 255, np.uint8)], -1)
    rgba = img[..., [2, 1, 0, 3]]
    h, w = rgba.shape[:2]
    W = length(el.get("width"), default=w)
    n = VRA.make(length(el.get("x")), length(el.get("y")), w, h, scale=(W / w) if w else 1.0)
    VRA.from_rgba(n, rgba)
    return n

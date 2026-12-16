"""Validar, sanear y optimizar un SVG generado (sin Qt). Ningún SVG de un proveedor se pinta ni se importa sin
pasar por `sanitize()`; el texto original se guarda aparte y nunca se abre.

Pasos: extraer el `<svg>` (y cerrar uno cortado a mitad), límites de tamaño, sin DOCTYPE/ENTITY en todo el texto,
parsear con límites de profundidad y de elementos, lista blanca de elementos y atributos (sin scripts, eventos,
imágenes, `foreignObject`, enlaces externos ni CSS con `url()` externo o `@import`), `viewBox` válido, trazados
con `d` correcto y finito, y optimización (números a 2 decimales, colores #RRGGBB, grupos vacíos fuera).
"""
from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from . import optimize as OPT

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"

MAX_BYTES = 20 * 1024 * 1024
MAX_DEPTH = 64
MAX_ELEMENTS = 200_000

ELEMENTS = {"svg", "g", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "defs",
            "linearGradient", "radialGradient", "stop", "clipPath", "title", "desc"}
PRESENTATION = {"fill", "fill-opacity", "fill-rule", "stroke", "stroke-width", "stroke-opacity", "stroke-linecap",
                "stroke-linejoin", "stroke-miterlimit", "stroke-dasharray", "stroke-dashoffset", "opacity",
                "clip-path", "clip-rule", "display", "visibility", "stop-color", "stop-opacity"}
COMMON = {"id", "transform", "style"} | PRESENTATION
GEOMETRY = {
    "svg": {"width", "height", "viewBox", "preserveAspectRatio", "version", "x", "y"},
    "path": {"d"}, "rect": {"x", "y", "width", "height", "rx", "ry"}, "circle": {"cx", "cy", "r"},
    "ellipse": {"cx", "cy", "rx", "ry"}, "line": {"x1", "y1", "x2", "y2"}, "polyline": {"points"},
    "polygon": {"points"},
    "linearGradient": {"x1", "y1", "x2", "y2", "gradientUnits", "gradientTransform", "spreadMethod", "href"},
    "radialGradient": {"cx", "cy", "r", "fx", "fy", "fr", "gradientUnits", "gradientTransform", "spreadMethod",
                       "href"},
    "stop": {"offset"}, "clipPath": {"clipPathUnits"},
}
SHAPES = {"path", "rect", "circle", "ellipse", "line", "polyline", "polygon"}
NUMERIC = {"x", "y", "width", "height", "rx", "ry", "cx", "cy", "r", "x1", "y1", "x2", "y2", "fx", "fy", "fr",
           "stroke-width"}

_D_OK = re.compile(r"^[MmLlHhVvCcSsQqTtAaZz0-9eE.,+\-\s]*$")
_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_CMD = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]")
_BAD_VALUE = re.compile(r"javascript:|vbscript:|data:|expression\s*\(|@import|behavior\s*:|-moz-binding", re.I)
_URL = re.compile(r"url\(\s*['\"]?([^)'\"]*)['\"]?\s*\)", re.I)
_TAG = re.compile(r"<(/?)([A-Za-z][\w:.-]*)((?:\s+[^<>]*?)?)\s*(/?)>", re.S)
_HEX3 = re.compile(r"^#([0-9a-fA-F])([0-9a-fA-F])([0-9a-fA-F])$")
_HEX6 = re.compile(r"^#[0-9a-fA-F]{6}$")
_RGB = re.compile(r"^rgb\(\s*(\d+)%?\s*,\s*(\d+)%?\s*,\s*(\d+)%?\s*\)$", re.I)


class SvgRejected(ValueError):
    """El SVG no se puede usar (mal formado, demasiado grande, peligroso o vacío)."""


@dataclass
class SanitizeResult:
    svg: str
    width: float
    height: float
    viewbox: tuple[float, float, float, float]
    truncated: bool = False
    warnings: list[str] = field(default_factory=list)
    removed: dict = field(default_factory=dict)
    stats: dict = field(default_factory=dict)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _r(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def extract(text: str) -> tuple[str, bool]:
    """Primer `<svg …>…</svg>` del texto. Si no tiene cierre (salida cortada), se quita la etiqueta a medias del
    final y se cierran las abiertas. Devuelve (svg, estaba_cortado)."""
    i = re.search(r"<svg[\s>]", text)
    if not i:
        raise SvgRejected("No hay ningún <svg> en la respuesta")
    body = text[i.start():]
    end = body.find("</svg>")
    if end >= 0:
        # el primer cierre que corresponda a la raíz: cuenta los <svg> anidados
        depth = 0
        for m in re.finditer(r"<svg[\s>]|</svg>", body):
            depth += -1 if m.group().startswith("</") else 1
            if depth == 0:
                return body[:m.end()], False
    # cortado: hasta la última etiqueta completa, y cerrar lo que quede abierto
    last = body.rfind(">")
    body = body[:last + 1] if last >= 0 else ""
    stack: list[str] = []
    for m in _TAG.finditer(body):
        closing, name, _, selfclose = m.groups()
        if selfclose:
            continue
        if closing:
            while stack and stack[-1] != name:
                stack.pop()
            if stack:
                stack.pop()
        else:
            stack.append(name)
    if not stack:
        raise SvgRejected("El SVG está vacío o roto")
    return body + "".join(f"</{n}>" for n in reversed(stack)), True


def _color(v: str) -> str:
    v = v.strip()
    m = _HEX3.match(v)
    if m:
        return "#" + "".join(c * 2 for c in m.groups()).upper()
    if _HEX6.match(v):
        return v.upper()
    m = _RGB.match(v)
    if m and "%" not in v:
        return "#%02X%02X%02X" % tuple(min(255, int(x)) for x in m.groups())
    return v


def _safe_value(name: str, v: str, ids: set[str], rm: dict) -> str | None:
    if _BAD_VALUE.search(v):
        rm["valor peligroso"] = rm.get("valor peligroso", 0) + 1
        return None
    for u in _URL.findall(v):
        if not u.startswith("#") or u[1:] not in ids:
            rm["referencia externa"] = rm.get("referencia externa", 0) + 1
            return None
    if name in ("fill", "stroke", "stop-color"):
        return _color(v)
    return v


def _clean_style(style: str, ids: set[str], rm: dict) -> dict:
    out = {}
    for decl in style.split(";"):
        if ":" not in decl:
            continue
        k, v = (s.strip() for s in decl.split(":", 1))
        if k in PRESENTATION:
            sv = _safe_value(k, v, ids, rm)
            if sv is not None:
                out[k] = sv
        elif k:
            rm["estilo no admitido"] = rm.get("estilo no admitido", 0) + 1
    return out


def _round_numbers(s: str) -> str:
    return _NUM.sub(lambda m: _r(float(m.group())), s)


def _path_ok(d: str) -> tuple[bool, int]:
    if not d or not _D_OK.match(d) or not _CMD.search(d):
        return False, 0
    nums = [float(x) for x in _NUM.findall(d)]
    if not nums or not all(math.isfinite(x) for x in nums):
        return False, 0
    if d.lstrip()[0] not in "Mm":
        return False, 0
    return True, len(_CMD.findall(d))


def _length(v: str | None) -> float | None:
    if not v:
        return None
    m = _NUM.match(v.strip())
    if not m or v.strip().endswith("%"):
        return None
    x = float(m.group())
    return x if math.isfinite(x) and x > 0 else None


def sanitize(text: str | bytes, size: tuple[float, float] | None = None, optimize: bool = True,
             simplify: float = 0.0) -> SanitizeResult:
    """SVG generado → SVG seguro y listo para importar. `size` = (ancho, alto) en px del original.
    `simplify` > 0 (en milésimas del lado largo del viewBox) pasa cada trazado por el optimizador (`optimize.py`):
    menos nodos dentro de esa tolerancia y `d` compacto en relativo."""
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise SvgRejected(f"El SVG pesa más de {MAX_BYTES // 1048576} MB")
    if re.search(r"<!DOCTYPE|<!ENTITY", text, re.I):
        raise SvgRejected("El SVG declara DOCTYPE o entidades: no se abre por seguridad")
    svg, truncated = extract(text)
    svg = re.sub(r"<\?.*?\?>", "", svg, flags=re.S)  # instrucciones de proceso fuera
    if svg.count("<") > MAX_ELEMENTS * 2:
        raise SvgRejected("El SVG tiene demasiados elementos")
    if not re.match(r"<svg[^>]*\sxmlns=", svg):
        svg = svg.replace("<svg", f'<svg xmlns="{SVG_NS}"', 1)
    try:
        root = ET.fromstring(svg)
    except ET.ParseError as e:
        raise SvgRejected(f"El SVG no es XML válido: {e}") from None
    if _local(root.tag) != "svg":
        raise SvgRejected("La raíz no es <svg>")

    rm: dict[str, int] = {}
    warns: list[str] = []
    count = [0]

    def walk_ids(el, depth):
        count[0] += 1
        if depth > MAX_DEPTH:
            raise SvgRejected("El SVG está anidado demasiado hondo")
        if count[0] > MAX_ELEMENTS:
            raise SvgRejected("El SVG tiene demasiados elementos")
        for c in el:
            walk_ids(c, depth + 1)

    walk_ids(root, 0)
    # ids de lo que se puede referenciar por url(#…) o href="#…"
    ids = {el.get("id") for el in root.iter()
           if _local(el.tag) in ("linearGradient", "radialGradient", "clipPath") and el.get("id")}

    stats = {"paths": 0, "shapes": 0, "nodes": 0, "groups": 0}
    tol = 0.0
    if optimize and simplify > 0:
        vb0 = [float(x) for x in _NUM.findall(root.get("viewBox") or "")]
        side = max(vb0[2:4]) if len(vb0) == 4 else max(_length(root.get("width")) or 0,
                                                         _length(root.get("height")) or 0, *(size or (0, 0)))
        tol = simplify / 1000 * side if side and math.isfinite(side) else 0.0
        dec = 1 if side >= 100 else 2
        stats["nodes_in"] = 0
    colors: set[str] = set()

    def clean(el, parent_name: str) -> ET.Element | None:
        name = _local(el.tag)
        if name not in ELEMENTS:
            rm[f"<{name}>"] = rm.get(f"<{name}>", 0) + 1
            return None
        if name in ("title", "desc"):
            return None  # texto libre: fuera (no aporta al dibujo)
        new = ET.Element(f"{{{SVG_NS}}}{name}")
        allowed = COMMON | GEOMETRY.get(name, set())
        style_props: dict = {}
        for k, v in el.attrib.items():
            ln = _local(k)
            if k == f"{{{XLINK_NS}}}href":
                ln = "href"
            if ln.lower().startswith("on"):
                rm["evento (on…)"] = rm.get("evento (on…)", 0) + 1
                continue
            if ln not in allowed:
                rm[f"atributo {ln}"] = rm.get(f"atributo {ln}", 0) + 1
                continue
            if ln == "href":
                if v.startswith("#") and v[1:] in ids:
                    new.set("href", v)
                else:
                    rm["enlace externo"] = rm.get("enlace externo", 0) + 1
                continue
            if ln == "style":
                style_props.update(_clean_style(v, ids, rm))
                continue
            sv = _safe_value(ln, v, ids, rm)
            if sv is None:
                continue
            if optimize and ln in NUMERIC:
                sv = _round_numbers(sv)
            if optimize and ln in ("transform", "points", "gradientTransform"):
                sv = _round_numbers(sv)
            new.set(ln, sv)
        for k, v in style_props.items():  # style="" pasa a atributos (más fácil de importar)
            new.set(k, v)
        if name == "path":
            d = el.get("d", "")
            ok, nodes = _path_ok(d)
            if not ok:
                rm["trazado no válido"] = rm.get("trazado no válido", 0) + 1
                return None
            subs = OPT.parse(d) if tol > 0 else None
            if subs is not None:
                stats["nodes_in"] += nodes
                subs = OPT.simplify(subs, tol)
                nodes = OPT.count(subs)
                new.set("d", OPT.to_d(subs, dec))
            else:
                if tol > 0:
                    stats["nodes_in"] += nodes
                new.set("d", _round_numbers(d) if optimize else d)
            stats["paths"] += 1
            stats["nodes"] += nodes
        if name in SHAPES:
            stats["shapes"] += 1
            if name == "rect" and not (_length(new.get("width")) and _length(new.get("height"))):
                rm["forma vacía"] = rm.get("forma vacía", 0) + 1
                return None
            if name in ("circle",) and not _length(new.get("r")):
                rm["forma vacía"] = rm.get("forma vacía", 0) + 1
                return None
            f = new.get("fill")
            if f and f.startswith("#"):
                colors.add(f)
        for c in el:
            cc = clean(c, name)
            if cc is not None:
                new.append(cc)
        if name in ("g", "defs", "clipPath") and len(new) == 0:
            return None
        if name == "g":
            stats["groups"] += 1
        return new

    out = clean(root, "")
    shapes = [e for e in out.iter() if _local(e.tag) in SHAPES]
    if not shapes:
        raise SvgRejected("El SVG no tiene ninguna forma dibujable")

    # dimensiones y viewBox
    vb_raw = [float(x) for x in _NUM.findall(root.get("viewBox") or "")]
    if len(vb_raw) == 4 and all(math.isfinite(x) for x in vb_raw) and vb_raw[2] > 0 and vb_raw[3] > 0:
        vb = tuple(vb_raw)
    else:
        w0, h0 = _length(root.get("width")), _length(root.get("height"))
        if w0 and h0:
            vb = (0.0, 0.0, w0, h0)
        elif size:
            vb = (0.0, 0.0, float(size[0]), float(size[1]))
            warns.append("El SVG no traía viewBox: se ha puesto el tamaño del original")
        else:
            raise SvgRejected("El SVG no tiene viewBox ni tamaño")
    out.set("viewBox", " ".join(_r(v) for v in vb))
    if size:
        w, h = float(size[0]), float(size[1])
    else:
        w = _length(root.get("width")) or vb[2]
        h = _length(root.get("height")) or vb[3]
    out.set("width", _r(w))
    out.set("height", _r(h))
    for k in ("x", "y", "version"):
        out.attrib.pop(k, None)

    if truncated:
        warns.append("La salida venía cortada: se ha cerrado y puede faltar la parte final")
    if rm:
        warns.append("Quitado al sanear: " + ", ".join(f"{k} ×{v}" for k, v in sorted(rm.items())))
    ET.register_namespace("", SVG_NS)
    body = ET.tostring(out, encoding="unicode")
    stats["colors"] = len(colors)
    stats["bytes"] = len(body.encode("utf-8"))
    return SanitizeResult('<?xml version="1.0" encoding="UTF-8"?>\n' + body + "\n", w, h, vb, truncated,
                          warns, rm, stats)

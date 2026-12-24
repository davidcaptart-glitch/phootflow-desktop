"""Las herramientas de VECTOR para la IA, sin ventanas (como `graphics_ai_core` y `flow_ai_core`) — E1 de D-380/D-381.

Cada herramienta es `fn(doc, ctx, **params) -> dict` sobre un documento `.pfvector` (un dict de `vector_model`) y
cambia el documento **con las mismas operaciones que la ventana** (`vector_ops`, `vector_bool`, `vector_symmetry`,
`vector_textpath`): aquí solo se traducen los parámetros. `apply` deja el documento exactamente como estaba si la
herramienta falla. Ninguna borra, exporta, guarda ni comparte: eso sigue pidiendo el clic de la persona.

- Longitudes en la unidad del documento (`doc["unit"]`: «px» o «mm»; la IA dibuja una camiseta o un tatuaje en mm).
  Dentro, VECTOR trabaja en px a 96 por pulgada, como siempre.
- Colores «#RRGGBB» o «#RRGGBBAA»; «none» = sin pintura.
- «Piezas» (`PIECES`): motivos hechos con números (corazón, hoja, sol, luna, rayo, corona, laurel, rosa de línea…),
  todos nuestros, para que un modelo de texto componga sin dibujar a mano alzada. Salen como trazados editables.
- Lo que hace la IA no toca TATTOO ni ILUSTRACIÓN: estas funciones no cambian nada de `vector_*`.
"""
from __future__ import annotations

import copy
import math
import uuid
from dataclasses import dataclass

import vector_geom as VG
import vector_history as VH
import vector_model as VM
import vector_ops as VO
from graphics_ai_core import Ctx as _GCtx
from graphics_ai_core import ToolError

PX_PER_MM = 96.0 / 25.4
UNITS = ("px", "mm")
MAX_NODES = 4000                 # tope de lo que puede crear un encargo (repeticiones incluidas)
MIN_LINE_MM = 0.3                # línea más fina que se recomienda para imprimir o tatuar (aviso, no error)


@dataclass
class Ctx(_GCtx):
    """El de Graphics (marca, fuentes, lo pedido)."""


# ------------------------------------------------------------------ unidades, colores, nodos
def unit(doc: dict) -> str:
    return doc.get("unit") if doc.get("unit") in UNITS else "px"


def _k(doc: dict) -> float:
    return PX_PER_MM if unit(doc) == "mm" else 1.0


def to_px(doc: dict, v) -> float:
    return float(v) * _k(doc)


def out(doc: dict, v: float) -> float:
    return round(float(v) / _k(doc), 2)


def _need(doc) -> dict:
    if not doc or not doc.get("artboards"):
        raise ToolError("No hay ningún dibujo: créalo con vector.doc.new.")
    return doc


def color(v, what: str = "color"):
    """«#RRGGBB[AA]» (en mayúsculas) o None con «none» / vacío."""
    if v is None:
        return None
    s = str(v).strip()
    if s.lower() in ("", "none", "ninguno", "transparent", "transparente"):
        return None
    if not s.startswith("#"):
        s = "#" + s
    h = s[1:]
    if len(h) == 3 and all(c in "0123456789abcdefABCDEF" for c in h):
        h = "".join(c * 2 for c in h)
    if len(h) not in (6, 8) or any(c not in "0123456789abcdefABCDEF" for c in h):
        raise ToolError(f"«{v}» no es un {what}: usa #RRGGBB (por ejemplo #1A1A1A) o none.")
    return "#" + h.upper()


def _node(doc: dict, nid: str) -> dict:
    n, par, _ = VM.find(doc, str(nid or ""))
    if n is None or n is doc["root"]:
        raise ToolError(f"No hay ningún objeto «{nid}» en el dibujo (vector.doc.read da los ids).")
    return n


def _ids(doc: dict, ids) -> list[str]:
    if isinstance(ids, str):
        ids = [i.strip() for i in ids.split(",") if i.strip()]
    ids = [str(i) for i in (ids or [])]
    if not ids:
        raise ToolError("Falta ids: los ids de los objetos separados por comas (vector.doc.read).")
    for i in ids:
        _node(doc, i)
    return ids


def _count(doc: dict) -> int:
    return sum(1 for _ in VM.walk(doc["root"]))


def _room(doc: dict, more: int) -> None:
    if _count(doc) + more > MAX_NODES:
        raise ToolError(f"El dibujo ya tiene {_count(doc)} objetos: con {more} más pasaría de {MAX_NODES}.")


def _tx(label: str):
    return VH.History().begin(label)


def _style(doc: dict, fill="#05070F", stroke=None, stroke_w=None, cap="", join="", dash="") -> dict:
    st = VM.style(fill=color(fill, "relleno") if fill is not None else None,
                  stroke=color(stroke, "trazo") if stroke is not None else None)
    w = to_px(doc, stroke_w) if stroke_w not in (None, "") else (to_px(doc, 1.0) if unit(doc) == "mm" else 2.0)
    st["stroke_w"] = max(0.0, w)
    if cap in ("butt", "round", "square"):
        st["cap"] = cap
    if join in ("miter", "round", "bevel"):
        st["join"] = join
    if dash:
        try:
            st["dash"] = [max(0.0, to_px(doc, float(x))) for x in str(dash).replace(";", ",").split(",") if x.strip()]
        except ValueError:
            raise ToolError("dash: longitudes de raya y hueco separadas por comas, por ejemplo «4,2».") from None
    return st


def _layer(doc: dict, layer: str = "") -> str:
    if layer:
        n = _node(doc, layer)
        if n.get("type") != "group":
            raise ToolError(f"«{layer}» no es una capa ni un grupo.")
        return n["id"]
    return VM.layers(doc)[-1]["id"]


def _box(doc: dict, nid: str):
    b = VG.visual_bbox(doc, nid) or VG.world_bbox(doc, nid)
    if b is None:
        return None
    return [out(doc, b[0]), out(doc, b[1]), out(doc, b[2] - b[0]), out(doc, b[3] - b[1])]


def _paint(v):
    if isinstance(v, dict):
        return {"gradient": v.get("type"), "colors": [s.get("c") for s in v.get("stops", [])]}
    return v


def node_info(doc: dict, n: dict, depth: int = 0) -> dict:
    t = n.get("type")
    info = {"id": n["id"], "type": t, "name": n.get("name", "")}
    box = _box(doc, n["id"])
    if box:
        info["box"] = box
    if not n.get("visible", True):
        info["hidden"] = True
    if n.get("opacity", 1.0) < 1:
        info["opacity"] = round(n["opacity"], 2)
    st = n.get("style")
    if st:
        info["fill"] = _paint(st.get("fill"))
        info["stroke"] = _paint(st.get("stroke"))
        if st.get("stroke"):
            info["stroke_w"] = out(doc, st.get("stroke_w", 0.0))
    if t == "text":
        info.update(text=n.get("text", "")[:300], size=out(doc, n.get("size", 0)), family=n.get("family", ""),
                    weight=n.get("weight", 400))
        if n.get("on_path"):
            info["on_path"] = True
    if t == "group":
        if n.get("symmetry"):
            info["symmetry"] = n["symmetry"].get("mode")
        if n.get("piece"):
            info["piece"] = n["piece"]
        kids = n.get("children", [])
        if depth < 1:
            info["children"] = [node_info(doc, c, depth + 1) for c in kids[:40]]
        else:
            info["children_count"] = len(kids)
    return info


def _added(doc: dict, nid: str) -> dict:
    n = _node(doc, nid)
    return {"id": nid, "element": node_info(doc, n, 1)}


# ------------------------------------------------------------------ leer y comprobar
def read(doc, ctx: Ctx) -> dict:
    doc = _need(doc)
    ab = doc["artboards"][0]
    layers = []
    for lay in VM.layers(doc):
        li = {"id": lay["id"], "name": lay.get("name", ""), "elements": [node_info(doc, c) for c in lay["children"][:80]]}
        if len(lay["children"]) > 80:
            li["more"] = len(lay["children"]) - 80
        if lay.get("symmetry"):
            li["symmetry"] = lay["symmetry"].get("mode")
        layers.append(li)
    res = {"document": {"name": doc.get("name", ""), "unit": unit(doc),
                        "width": out(doc, ab["w"]), "height": out(doc, ab["h"]),
                        "background": ab.get("bg") or "none", "layers": layers, "objects": _count(doc) - 1}}
    brand = ctx.brand or {}
    if brand.get("colors") or brand.get("title_font"):
        res["brand"] = {"colors": list(brand.get("colors") or [])[:12], "title_font": brand.get("title_font", ""),
                        "body_font": brand.get("body_font", "")}
    return res


def _leaves(doc: dict):
    for lay in VM.out_layers(doc):
        if not lay.get("visible", True):
            continue
        for n, _p, _d in VM.walk(lay):
            if n is not lay and n.get("type") != "group":
                yield n


def _lum(c: str) -> float:
    r, g, b = (int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4  # noqa: E731
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def issues(doc: dict, ctx: Ctx) -> list[dict]:
    doc = _need(doc)
    ab = doc["artboards"][0]
    out_ = []
    leaves = list(_leaves(doc))
    if not leaves:
        out_.append({"rule": "empty", "severity": "error", "text": "El dibujo está vacío: añade formas, piezas o texto."})
        return out_
    x0, y0, x1, y1 = ab["x"], ab["y"], ab["x"] + ab["w"], ab["y"] + ab["h"]
    tol = max(1.0, 0.002 * max(ab["w"], ab["h"]))
    for lay in VM.out_layers(doc):
        for c in lay["children"]:
            if not c.get("visible", True):
                continue
            b = VG.visual_bbox(doc, c["id"]) or VG.world_bbox(doc, c["id"])
            if b is None:
                continue
            if b[2] < x0 or b[0] > x1 or b[3] < y0 or b[1] > y1:
                out_.append({"rule": "outside", "severity": "error", "element": c["id"],
                             "text": f"«{c.get('name', '')}» está fuera de la mesa: no saldrá.",
                             "fix": {"tool": "vector.el.align", "params": {"ids": c["id"], "mode": "center",
                                                                           "to": "artboard"}}})
            elif b[0] < x0 - tol or b[1] < y0 - tol or b[2] > x1 + tol or b[3] > y1 + tol:
                out_.append({"rule": "cut", "severity": "warn", "element": c["id"],
                             "text": f"«{c.get('name', '')}» se sale por un borde de la mesa: se cortará."})
    bg = ab.get("bg")
    k = _k(doc)
    for n in leaves:
        st = n.get("style") or {}
        f, s = st.get("fill"), st.get("stroke")
        if f is None and s is None and n.get("type") not in ("image", "raster"):
            out_.append({"rule": "invisible", "severity": "warn", "element": n["id"],
                         "text": f"«{n.get('name', '')}» no tiene relleno ni trazo: no se ve."})
        if s and isinstance(s, str) and unit(doc) == "mm" and 0 < st.get("stroke_w", 0) / k < MIN_LINE_MM:
            out_.append({"rule": "thin_line", "severity": "warn", "element": n["id"],
                         "text": f"La línea de «{n.get('name', '')}» mide {st['stroke_w'] / k:.2f} mm: por debajo de "
                                 f"{MIN_LINE_MM} mm se pierde al imprimir o tatuar.",
                         "fix": {"tool": "vector.el.set_style", "params": {"ids": n["id"], "stroke_w": MIN_LINE_MM}}})
        if bg and isinstance(f, str) and s is None and len(bg) >= 7:
            a, b2 = _lum(f[:7]), _lum(bg[:7])
            ratio = (max(a, b2) + 0.05) / (min(a, b2) + 0.05)
            if ratio < 1.25:
                out_.append({"rule": "contrast", "severity": "warn", "element": n["id"],
                             "text": f"«{n.get('name', '')}» casi no se distingue del fondo ({ratio:.1f}:1)."})
        if n.get("type") == "text" and not str(n.get("text", "")).strip():
            out_.append({"rule": "empty_text", "severity": "warn", "element": n["id"], "text": "Hay un texto vacío."})
    if not bg:
        out_.append({"rule": "transparent", "severity": "info",
                     "text": "Fondo transparente: así va para estampar o recortar."})
    return out_[:40]


def check(doc, ctx: Ctx) -> dict:
    iss = issues(doc, ctx)
    counts = {s: sum(1 for i in iss if i["severity"] == s) for s in ("error", "warn", "info")}
    return {"issues": iss, "counts": counts}


# ------------------------------------------------------------------ piezas (motivos hechos con números)
def _fit(pts, closed=True, tol=0.004) -> dict:
    return VG.fit_curve(pts, tol, closed)[0]


def _poly(pts, closed=True) -> dict:
    return {"nodes": [VM.corner(x, y) for x, y in pts], "closed": closed}


def _circle(cx, cy, r) -> dict:
    return VG.ellipse_subs(cx, cy, r, r)[0]


def _ell(cx, cy, rx, ry, ang=0.0) -> dict:
    sub = VG.ellipse_subs(cx, cy, rx, ry)[0]
    if ang:
        sub = VG.transform_subs([sub], VG.about(VG.rotate(ang), cx, cy))[0]
    return sub


def _qp_subs(path) -> list[dict]:
    import vector_bool as VB
    return VB.qpath_to_clean_subs(path, 0.002)


def _qp_ellipse(cx, cy, rx, ry):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPainterPath
    p = QPainterPath()
    p.addEllipse(QPointF(cx * 1000, cy * 1000), rx * 1000, ry * 1000)
    return p


def _scaled(subs, k=0.001) -> list[dict]:
    return VG.transform_subs(subs, VG.scale(k))


def _heart():
    pts = []
    for i in range(96):
        t = 2 * math.pi * i / 96
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((x / 34, -y / 32 - 0.05))
    return [[_fit(pts)]]


def _drop():
    pts = [(0.36 * math.sin(t) * math.sin(t / 2), -0.5 * math.cos(t)) for t in
           (2 * math.pi * i / 80 for i in range(80))]
    return [[_fit(pts)]]


def _leaf():
    pts = []
    for i in range(41):
        y = -0.5 + i / 40
        pts.append((0.22 * math.sin(math.pi * (y + 0.5)) ** 0.9, y))
    pts += [(-x, y) for x, y in reversed(pts[1:-1])]
    return [[_fit(pts)], [_poly([(0, -0.46), (0, 0.5)], False)]]


def _star(points=5, inner=0.42):
    pts = []
    for i in range(points * 2):
        a = -math.pi / 2 + math.pi * i / points
        r = 0.5 if i % 2 == 0 else 0.5 * inner
        pts.append((r * math.cos(a), r * math.sin(a) + 0.04))
    return [[_poly(pts)]]


def _sun(rays=12):
    shapes = [[_circle(0, 0, 0.24)]]
    for i in range(rays):
        a = 2 * math.pi * i / rays
        c, s = math.cos(a), math.sin(a)
        tip, base, half = 0.5, 0.3, 0.055
        shapes.append([_poly([(c * tip, s * tip), (c * base - s * half, s * base + c * half),
                              (c * base + s * half, s * base - c * half)])])
    return shapes


def _moon():
    p = _qp_ellipse(0, 0, 0.5, 0.5).subtracted(_qp_ellipse(0.22, -0.1, 0.42, 0.42))
    return [_scaled(_qp_subs(p))]


def _cloud():
    p = _qp_ellipse(-0.22, 0.08, 0.2, 0.17)
    for cx, cy, r in ((0.0, -0.06, 0.26), (0.24, 0.06, 0.2), (0.05, 0.12, 0.2)):
        p = p.united(_qp_ellipse(cx, cy, r, r))
    return [_scaled(_qp_subs(p))]


def _bolt():
    return [[_poly([(0.08, -0.5), (-0.26, 0.06), (-0.02, 0.06), (-0.1, 0.5), (0.26, -0.08), (0.02, -0.08)])]]


def _arrow():
    return [[_poly([(-0.5, -0.1), (0.15, -0.1), (0.15, -0.25), (0.5, 0), (0.15, 0.25), (0.15, 0.1), (-0.5, 0.1)])]]


def _ribbon():
    return [[_poly([(-0.5, -0.14), (0.5, -0.14), (0.42, 0), (0.5, 0.14), (-0.5, 0.14), (-0.42, 0)])]]


def _crown():
    return [[_poly([(-0.5, 0.3), (-0.5, -0.3), (-0.25, 0.0), (0, -0.4), (0.25, 0.0), (0.5, -0.3), (0.5, 0.3)])]]


def _mountains():
    return [[_poly([(-0.5, 0.3), (-0.18, -0.3), (0.02, 0.02), (0.18, -0.12), (0.5, 0.3)])]]


def _wave():
    return [[_fit([(-0.5 + i / 60, 0.12 * math.sin(i / 60 * 4 * math.pi)) for i in range(61)], False)]]


def _spiral(turns=2.5):
    n = int(40 * turns)
    pts = [(0.5 * (i / n) * math.cos(2 * math.pi * turns * i / n), 0.5 * (i / n) * math.sin(2 * math.pi * turns * i / n))
           for i in range(n + 1)]
    return [[_fit(pts, False)]]


def _rose():
    """Rosa de línea: espiral en el centro y dos pétalos que la abrazan."""
    sp = _spiral(2.2)[0][0]
    sp = VG.transform_subs([sp], VG.mul(VG.translate(0, -0.1), VG.scale(0.55)))[0]
    left = _fit([(-0.04 - 0.36 * math.sin(math.pi * t), -0.32 + 0.6 * t) for t in (i / 30 for i in range(31))], False)
    right = _fit([(0.04 + 0.36 * math.sin(math.pi * t), -0.32 + 0.6 * t) for t in (i / 30 for i in range(31))], False)
    return [[sp], [left], [right]]


def _paw():
    return [[_ell(0, 0.14, 0.24, 0.2)], [_ell(-0.32, -0.12, 0.09, 0.12, -20)], [_ell(-0.12, -0.32, 0.09, 0.12, -8)],
            [_ell(0.12, -0.32, 0.09, 0.12, 8)], [_ell(0.32, -0.12, 0.09, 0.12, 20)]]


def _laurel(leaves=7):
    shapes = []
    for side in (-1, 1):
        arc = [(side * 0.42 * math.sin(math.pi * 0.85 * t), 0.45 - 0.9 * t + 0.0 * side) for t in
               (i / 30 for i in range(31))]
        shapes.append([_fit(arc, False)])
        for k in range(leaves):
            t = (k + 0.5) / leaves
            x, y = side * 0.42 * math.sin(math.pi * 0.85 * t), 0.45 - 0.9 * t
            ang = math.degrees(math.atan2(-0.9, side * 0.42 * math.pi * 0.85 * math.cos(math.pi * 0.85 * t))) + 90
            shapes.append([_ell(x + side * 0.05, y, 0.035, 0.08, ang + side * 35)])
    return shapes


def _gem():
    outline = _poly([(-0.5, -0.12), (-0.28, -0.38), (0.28, -0.38), (0.5, -0.12), (0, 0.42)])
    return [[outline], [_poly([(-0.5, -0.12), (0.5, -0.12)], False)],
            [_poly([(-0.28, -0.38), (-0.12, -0.12), (0, 0.42), (0.12, -0.12), (0.28, -0.38)], False)]]


def _ring():
    return [[_circle(0, 0, 0.5), _circle(0, 0, 0.42)]]


def _flower(petals=6):
    shapes = []
    for i in range(petals):
        a = 360 * i / petals
        c, s = math.cos(math.radians(a - 90)), math.sin(math.radians(a - 90))
        shapes.append([_ell(c * 0.27, s * 0.27, 0.12, 0.23, a)])
    shapes.append([_circle(0, 0, 0.13)])
    return shapes


def _cat():
    p = _qp_ellipse(0, 0.08, 0.42, 0.36)
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QPainterPath, QPolygonF
    for side in (-1, 1):
        e = QPainterPath()
        e.addPolygon(QPolygonF([QPointF(side * 400, -50), QPointF(side * 330, -450), QPointF(side * 120, -230)]))
        e.closeSubpath()
        p = p.united(e)
    head = _scaled(_qp_subs(p))                     # ojos y nariz como huecos: se ven rellena o en línea
    return [head + [_ell(-0.16, 0.02, 0.05, 0.07), _ell(0.16, 0.02, 0.05, 0.07),
                    _poly([(-0.05, 0.14), (0.05, 0.14), (0, 0.2)])]]


PIECES = {
    "heart": ("Corazón", _heart), "drop": ("Gota", _drop), "leaf": ("Hoja con nervio", _leaf),
    "star": ("Estrella de 5 puntas", _star), "sun": ("Sol con rayos", _sun), "moon": ("Luna creciente", _moon),
    "cloud": ("Nube", _cloud), "bolt": ("Rayo", _bolt), "arrow": ("Flecha", _arrow), "ribbon": ("Cinta o banda", _ribbon),
    "crown": ("Corona", _crown), "mountains": ("Montañas", _mountains), "wave": ("Ola (línea)", _wave),
    "spiral": ("Espiral (línea)", _spiral), "rose": ("Rosa de línea", _rose), "paw": ("Huella de animal", _paw),
    "laurel": ("Laurel (dos ramas)", _laurel), "gem": ("Diamante", _gem), "ring": ("Aro (círculo hueco)", _ring),
    "flower": ("Flor de pétalos", _flower), "cat": ("Cabeza de gato", _cat),
}
LINE_PIECES = ("wave", "spiral", "rose")      # son líneas: sin trazo no se verían


def pieces(doc, ctx: Ctx) -> dict:
    return {"pieces": [{"id": k, "name": v[0], "line": k in LINE_PIECES} for k, v in PIECES.items()],
            "note": "vector.add.piece las pone a su tamaño; para tatuaje o línea fina, fill none y stroke."}


# ------------------------------------------------------------------ crear
def new_document(ctx: Ctx, width=1080.0, height=1080.0, unit: str = "px", name: str = "", background: str = "#FFFFFF",
                 preset: str = "") -> dict:
    u = unit if unit in UNITS else "px"
    if preset:
        hit = next((p for p in VM.ARTBOARD_PRESETS if p[0].lower() == str(preset).lower()), None)
        if hit is None:
            raise ToolError(f"«{preset}» no es una medida: " + "; ".join(p[0] for p in VM.ARTBOARD_PRESETS) + ".")
        w_px, h_px, u = hit[1], hit[2], "px"
    else:
        k = PX_PER_MM if u == "mm" else 1.0
        w_px, h_px = float(width) * k, float(height) * k
    if not (1 <= w_px <= 40000 and 1 <= h_px <= 40000):
        raise ToolError("La mesa debe medir entre 1 px y 40 000 px por lado.")
    d = VM.new_document(w_px, h_px, name or "Dibujo de la IA")
    d["unit"] = u
    d["id"] = "vx" + uuid.uuid4().hex[:12]
    d["artboards"][0]["bg"] = color(background, "fondo") if background is not None else None
    return d


def _add(doc: dict, node: dict, layer: str, label: str) -> dict:
    _room(doc, 1)
    tx = _tx(label)
    VO.add_node(tx, doc, node, _layer(doc, layer))
    tx.commit()
    return _added(doc, node["id"])


def add_rect(doc, ctx: Ctx, x, y, w, h, radius=0.0, fill="#05070F", stroke=None, stroke_w=None, name="", layer="",
             dash="") -> dict:
    doc = _need(doc)
    n = VM.rect(to_px(doc, x), to_px(doc, y), to_px(doc, w), to_px(doc, h), to_px(doc, radius or 0),
                _style(doc, fill, stroke, stroke_w, dash=dash), name)
    return _add(doc, n, layer, "Rectángulo")


def add_ellipse(doc, ctx: Ctx, cx, cy, rx, ry=None, fill="#05070F", stroke=None, stroke_w=None, name="", layer="",
                dash="") -> dict:
    doc = _need(doc)
    n = VM.ellipse(to_px(doc, cx), to_px(doc, cy), to_px(doc, rx), to_px(doc, rx if ry in (None, "") else ry),
                   _style(doc, fill, stroke, stroke_w, dash=dash), name)
    return _add(doc, n, layer, "Elipse")


def add_polygon(doc, ctx: Ctx, cx, cy, r, sides=6, star=0.0, angle=0.0, fill="#05070F", stroke=None, stroke_w=None,
                name="", layer="") -> dict:
    doc = _need(doc)
    n = VM.polygon(to_px(doc, cx), to_px(doc, cy), to_px(doc, r), int(sides), float(star or 0), float(angle or 0),
                   _style(doc, fill, stroke, stroke_w), name)
    return _add(doc, n, layer, "Polígono")


def add_line(doc, ctx: Ctx, x1, y1, x2, y2, stroke="#05070F", stroke_w=None, cap="round", dash="", name="",
             layer="") -> dict:
    doc = _need(doc)
    n = VM.line(to_px(doc, x1), to_px(doc, y1), to_px(doc, x2), to_px(doc, y2),
                _style(doc, None, stroke or "#05070F", stroke_w, cap=cap, dash=dash), name)
    return _add(doc, n, layer, "Línea")


def _points(doc: dict, points) -> list[tuple[float, float]]:
    if isinstance(points, str):
        raw = points.replace(";", " ").split()
        try:
            pts = [tuple(float(v) for v in p.split(",")) for p in raw]
        except ValueError:
            raise ToolError("points: pares «x,y» separados por espacios, por ejemplo «10,10 50,80 90,10».") from None
    else:
        pts = [tuple(p) for p in points or []]
    if len(pts) < 2 or any(len(p) != 2 for p in pts):
        raise ToolError("points: al menos dos puntos «x,y».")
    if len(pts) > 400:
        raise ToolError("points: como mucho 400 puntos.")
    return [(to_px(doc, x), to_px(doc, y)) for x, y in pts]


def add_path(doc, ctx: Ctx, points, closed=False, smooth=False, fill=None, stroke="#05070F", stroke_w=None,
             cap="round", join="round", name="", layer="") -> dict:
    doc = _need(doc)
    pts = _points(doc, points)
    if smooth and len(pts) >= 3:
        if closed:
            pts = pts + [pts[0]]
        sub = VG.fit_curve(pts, max(0.5, 0.002 * max(doc["artboards"][0]["w"], doc["artboards"][0]["h"])),
                           closed)[0]
    else:
        sub = _poly(pts, bool(closed))
    sub["closed"] = bool(closed)
    if fill is None and not closed:
        fill = "none"
    n = VM.path([sub], _style(doc, fill if fill is not None else "#05070F", stroke, stroke_w, cap=cap, join=join),
                name or "Trazado")
    return _add(doc, n, layer, "Trazado")


def add_text(doc, ctx: Ctx, text, x, y, size=None, family="", weight=400, italic=False, align="left",
             fill="#05070F", stroke=None, stroke_w=None, name="", layer="") -> dict:
    doc = _need(doc)
    if not str(text).strip():
        raise ToolError("text está vacío.")
    fam = family or (ctx.brand or {}).get("title_font") or VM.TEXT_DEFAULTS["family"]
    size_px = to_px(doc, size) if size not in (None, "") else 0.08 * doc["artboards"][0]["h"]
    n = VM.text(str(text), to_px(doc, x), to_px(doc, y), _style(doc, fill, stroke, stroke_w), name, family=fam,
                size=size_px, weight=int(weight or 400), italic=bool(italic),
                align=align if align in ("left", "center", "right") else "left")
    return _add(doc, n, layer, "Texto")


def add_piece(doc, ctx: Ctx, piece, cx, cy, size, rotation=0.0, fill="#05070F", stroke=None, stroke_w=None,
              name="", layer="", count=None) -> dict:
    doc = _need(doc)
    key = str(piece or "").strip().lower()
    if key not in PIECES:
        raise ToolError(f"No hay ninguna pieza «{piece}»: " + ", ".join(PIECES) + " (vector.pieces.list).")
    label, fn = PIECES[key]
    shapes = fn(int(count)) if count and key in ("sun", "laurel", "flower") else fn()
    if key in LINE_PIECES and stroke is None:
        stroke, fill = fill if fill not in (None, "none") else "#05070F", "none"
    M = VG.mul_all(VG.translate(to_px(doc, cx), to_px(doc, cy)), VG.rotate(float(rotation or 0)),
                   VG.scale(to_px(doc, size)))
    st = _style(doc, fill, stroke, stroke_w)
    nodes = []
    for subs in shapes:
        open_line = not subs[0].get("closed")
        s = copy.deepcopy(st)
        if open_line:
            s["fill"] = None
            if not s.get("stroke"):
                s["stroke"] = st.get("fill") or "#05070F"
            s["cap"] = "round"
        if len(subs) > 1:
            s["fill_rule"] = "evenodd"
        nodes.append(VM.path(VG.transform_subs(subs, M), s, label))
    _room(doc, len(nodes) + 1)
    tx = _tx("Pieza")
    if len(nodes) == 1:
        node = nodes[0]
        node["name"] = name or label
    else:
        node = VM.group(nodes, name or label)
    node["piece"] = key
    VO.add_node(tx, doc, node, _layer(doc, layer))
    tx.commit()
    return _added(doc, node["id"])


def text_on_circle(doc, ctx: Ctx, text, cx, cy, r, size=None, family="", weight=600, fill="#05070F",
                   bottom=False, name="") -> dict:
    """Texto que sigue un círculo (sellos, logos redondos): arriba, o abajo leyéndose derecho."""
    import vector_textpath as VTP
    doc = _need(doc)
    if not str(text).strip():
        raise ToolError("text está vacío.")
    fam = family or (ctx.brand or {}).get("title_font") or VM.TEXT_DEFAULTS["family"]
    size_px = to_px(doc, size) if size not in (None, "") else max(6.0, to_px(doc, r) * 0.22)
    rr = to_px(doc, r)
    circle = VM.ellipse(to_px(doc, cx), to_px(doc, cy), rr, rr, VM.style(fill=None, stroke="#9AA0A6"), "Guía")
    _room(doc, 2)
    tx = _tx("Texto en círculo")
    VO.add_node(tx, doc, circle, _layer(doc, ""))
    tid = VTP.put_on_path(tx, doc, None, circle["id"], str(text), VM.style(fill=color(fill, "color") or "#05070F"),
                          {"family": fam, "size": size_px, "weight": int(weight or 600)}, keep_path=False)
    if tid is None:
        tx.cancel()
        raise ToolError("No se pudo poner el texto en el círculo.")
    n = _node(doc, tid)
    if bottom:
        op = VTP.get(n)
        VTP.set_params(tx, n, flip=True, start=(float(op.get("start", 0)) + 0.5) % 1.0, shift=-size_px * 0.75)
    if name:
        tx.set(n, "name", name)
    tx.commit()
    return _added(doc, tid)


# ------------------------------------------------------------------ cambiar
def set_style(doc, ctx: Ctx, ids, fill="", stroke="", stroke_w=None, opacity=None, cap="", join="", dash=None) -> dict:
    doc = _need(doc)
    ids = _ids(doc, ids)
    tx = _tx("Estilo")
    if fill not in ("", None):
        VO.set_style(tx, doc, ids, "fill", color(fill, "relleno"))
    if stroke not in ("", None):
        VO.set_style(tx, doc, ids, "stroke", color(stroke, "trazo"))
    if stroke_w not in (None, ""):
        VO.set_style(tx, doc, ids, "stroke_w", max(0.0, to_px(doc, stroke_w)))
    if cap in ("butt", "round", "square"):
        VO.set_style(tx, doc, ids, "cap", cap)
    if join in ("miter", "round", "bevel"):
        VO.set_style(tx, doc, ids, "join", join)
    if dash is not None:
        VO.set_style(tx, doc, ids, "dash", _style(doc, dash=dash)["dash"] if str(dash).strip() else [])
    if opacity not in (None, ""):
        VO.set_prop(tx, doc, ids, "opacity", max(0.0, min(1.0, float(opacity))))
    tx.commit()
    return {"ids": ids, "elements": [node_info(doc, _node(doc, i), 1) for i in ids]}


def gradient(doc, ctx: Ctx, ids, colors, kind="linear", angle=90.0, target="fill") -> dict:
    import vector_paint as VP
    doc = _need(doc)
    ids = _ids(doc, ids)
    cols = [color(c) for c in (colors.split(",") if isinstance(colors, str) else colors or [])]
    cols = [c for c in cols if c]
    if len(cols) < 2:
        raise ToolError("colors: al menos dos colores separados por comas.")
    stops = [{"o": i / (len(cols) - 1), "c": c} for i, c in enumerate(cols)]
    if kind == "radial":
        g = VP.radial(stops)
    else:
        a = math.radians(float(angle or 0))
        dx, dy = 0.5 * math.cos(a), 0.5 * math.sin(a)
        g = VP.linear(stops, 0.5 - dx, 0.5 - dy, 0.5 + dx, 0.5 + dy)
    tx = _tx("Degradado")
    VO.set_style(tx, doc, ids, "stroke" if target == "stroke" else "fill", g)
    tx.commit()
    return {"ids": ids}


def set_box(doc, ctx: Ctx, ids, x=None, y=None, w=None, h=None, keep_ratio=True) -> dict:
    doc = _need(doc)
    ids = _ids(doc, ids)
    f = lambda v: None if v in (None, "") else to_px(doc, v)  # noqa: E731
    tx = _tx("Caja")
    VO.set_world_bbox(tx, doc, ids, f(x), f(y), f(w), f(h), bool(keep_ratio))
    tx.commit()
    return {"ids": ids, "box": [_box(doc, i) for i in ids]}


def move(doc, ctx: Ctx, ids, dx=0.0, dy=0.0) -> dict:
    doc = _need(doc)
    ids = _ids(doc, ids)
    tx = _tx("Mover")
    VO.transform_world(tx, doc, ids, VG.translate(to_px(doc, dx or 0), to_px(doc, dy or 0)))
    tx.commit()
    return {"ids": ids, "box": [_box(doc, i) for i in ids]}


def rotate(doc, ctx: Ctx, ids, degrees) -> dict:
    doc = _need(doc)
    ids = _ids(doc, ids)
    tx = _tx("Girar")
    VO.rotate_by(tx, doc, ids, float(degrees))
    tx.commit()
    return {"ids": ids}


def flip(doc, ctx: Ctx, ids, axis="h") -> dict:
    doc = _need(doc)
    ids = _ids(doc, ids)
    tx = _tx("Voltear")
    VO.flip(tx, doc, ids, "v" if axis == "v" else "h")
    tx.commit()
    return {"ids": ids}


def set_text(doc, ctx: Ctx, id, text=None, size=None, family="", weight=None, italic=None, align="") -> dict:
    doc = _need(doc)
    n = _node(doc, id)
    if n.get("type") != "text":
        raise ToolError(f"«{id}» no es un texto.")
    tx = _tx("Texto")
    if text is not None:
        if not str(text).strip():
            raise ToolError("text está vacío: para quitar un texto, vector.el.hide.")
        tx.set(n, "text", str(text))
        tx.set(n, "name", VM.text_name({"text": str(text)}))
    if size not in (None, ""):
        tx.set(n, "size", to_px(doc, size))
    if family:
        tx.set(n, "family", str(family))
    if weight not in (None, ""):
        tx.set(n, "weight", int(weight))
    if italic is not None:
        tx.set(n, "italic", bool(italic))
    if align in ("left", "center", "right"):
        tx.set(n, "align", align)
    tx.commit()
    return _added(doc, n["id"])


def align(doc, ctx: Ctx, ids, mode, to="artboard") -> dict:
    doc = _need(doc)
    ids = _ids(doc, ids)
    modes = {"center": ("hcenter", "vcenter")}.get(mode, (mode,))
    if any(m not in VG.ALIGN_MODES for m in modes):
        raise ToolError("mode: left, hcenter, right, top, vcenter, bottom o center (las dos).")
    tx = _tx("Alinear")
    for m in modes:
        VO.align(tx, doc, ids, m, "artboard" if to == "artboard" or len(ids) == 1 else "selection",
                 doc["artboards"][0])
    tx.commit()
    return {"ids": ids, "box": [_box(doc, i) for i in ids]}


def distribute(doc, ctx: Ctx, ids, axis="h") -> dict:
    doc = _need(doc)
    ids = _ids(doc, ids)
    if len(ids) < 3:
        raise ToolError("Repartir necesita al menos tres objetos.")
    tx = _tx("Repartir")
    VO.distribute(tx, doc, ids, "v" if axis == "v" else "h")
    tx.commit()
    return {"ids": ids}


def order(doc, ctx: Ctx, ids, how="front") -> dict:
    doc = _need(doc)
    ids = _ids(doc, ids)
    if how not in ("front", "back", "forward", "backward"):
        raise ToolError("how: front, back, forward o backward.")
    tx = _tx("Ordenar")
    VO.reorder(tx, doc, ids, how)
    tx.commit()
    return {"ids": ids}


def duplicate(doc, ctx: Ctx, ids, dx=0.0, dy=0.0, count=1) -> dict:
    doc = _need(doc)
    ids = _ids(doc, ids)
    count = max(1, min(200, int(count or 1)))
    _room(doc, count * len(ids) * 4)
    tx = _tx("Duplicar")
    made, src = [], ids
    for _ in range(count):
        src = VO.duplicate(tx, doc, src, to_px(doc, dx or 0), to_px(doc, dy or 0))
        made += src
    tx.commit()
    return {"ids": made}


def radial_repeat(doc, ctx: Ctx, ids, count, cx=None, cy=None) -> dict:
    """Copias de verdad girando alrededor de un centro (mandalas, coronas de hojas)."""
    doc = _need(doc)
    ids = _ids(doc, ids)
    count = max(2, min(72, int(count)))
    ab = doc["artboards"][0]
    px = ab["x"] + ab["w"] / 2 if cx in (None, "") else to_px(doc, cx)
    py = ab["y"] + ab["h"] / 2 if cy in (None, "") else to_px(doc, cy)
    _room(doc, (count - 1) * len(ids) * 4)
    tx = _tx("Repetir en círculo")
    made = []
    for k in range(1, count):
        new = VO.duplicate(tx, doc, ids)
        VO.transform_world(tx, doc, new, VG.about(VG.rotate(360.0 * k / count), px, py))
        made += new
    tx.commit()
    return {"ids": made, "center": [out(doc, px), out(doc, py)]}


def group(doc, ctx: Ctx, ids, name="") -> dict:
    doc = _need(doc)
    ids = _ids(doc, ids)
    tx = _tx("Agrupar")
    gid = VO.group(tx, doc, ids)
    if gid is None:
        tx.cancel()
        raise ToolError("No se puede agrupar eso (una capa no entra en un grupo).")
    if name:
        tx.set(_node(doc, gid), "name", str(name)[:60])
    tx.commit()
    return _added(doc, gid)


def ungroup(doc, ctx: Ctx, ids) -> dict:
    doc = _need(doc)
    ids = _ids(doc, ids)
    tx = _tx("Desagrupar")
    got = VO.ungroup(tx, doc, ids)
    tx.commit()
    return {"ids": got}


def combine(doc, ctx: Ctx, ids, op="unite") -> dict:
    import vector_bool as VB
    doc = _need(doc)
    ids = _ids(doc, ids)
    if op not in VB.OPS:
        raise ToolError("op: unite, minus_front, intersect o exclude.")
    if len(VO.top_level(doc, ids)) < 2:
        raise ToolError("Combinar necesita al menos dos objetos.")
    tx = _tx(VB.OPS[op])
    nid = VB.apply(tx, doc, ids, op)
    if nid is None:
        tx.cancel()
        raise ToolError("No queda nada: esos objetos no se tocan.")
    tx.commit()
    return _added(doc, nid)


def symmetry(doc, ctx: Ctx, id, mode, n=6, cx=None, cy=None, angle=0.0) -> dict:
    """Simetría en vivo de un grupo o una capa: lo que contiene se ve repetido (espejo o radial)."""
    import vector_symmetry as VSY
    doc = _need(doc)
    g = _node(doc, id)
    if g.get("type") != "group":
        raise ToolError("La simetría va en un grupo o en una capa (agrupa antes con vector.el.group).")
    if mode not in VSY.MODES and mode != "none":
        raise ToolError("mode: " + ", ".join(VSY.MODES) + " o none.")
    ab = doc["artboards"][0]
    wx = ab["x"] + ab["w"] / 2 if cx in (None, "") else to_px(doc, cx)
    wy = ab["y"] + ab["h"] / 2 if cy in (None, "") else to_px(doc, cy)
    lx, ly = VG.apply(VG.inv(VG.world_matrix(doc, g["id"])), wx, wy)
    tx = _tx("Simetría")
    VO.set_symmetry(tx, doc, g["id"], None if mode == "none" else VSY.make(mode, lx, ly, int(n or 6), float(angle or 0)))
    tx.commit()
    return _added(doc, g["id"])


def hide(doc, ctx: Ctx, ids) -> dict:
    """Ocultar (no borra: borrar siempre es un clic de la persona)."""
    doc = _need(doc)
    ids = _ids(doc, ids)
    tx = _tx("Ocultar")
    VO.set_prop(tx, doc, ids, "visible", False)
    tx.commit()
    return {"ids": ids}


def to_outlines(doc, ctx: Ctx, ids) -> dict:
    """Textos y formas a trazados (para imprimir o cortar sin depender de la fuente)."""
    doc = _need(doc)
    ids = _ids(doc, ids)
    tx = _tx("A trazado")
    done = []
    for n in VO.leaves(doc, ids):
        if n.get("type") in ("rect", "ellipse", "polygon", "line", "text", "brush") and not n.get("on_path"):
            VO.convert_to_path(tx, n)
            done.append(n["id"])
    tx.commit()
    return {"ids": done}


def add_layer(doc, ctx: Ctx, name="") -> dict:
    doc = _need(doc)
    tx = _tx("Capa nueva")
    lid = VO.add_layer(tx, doc)
    if name:
        tx.set(_node(doc, lid), "name", str(name)[:60])
    tx.commit()
    return {"id": lid, "layer": _node(doc, lid).get("name", "")}


def background(doc, ctx: Ctx, color_="#FFFFFF") -> dict:
    doc = _need(doc)
    ab = doc["artboards"][0]
    tx = _tx("Fondo")
    tx.set(ab, "bg", color(color_, "fondo"))
    tx.commit()
    return {"background": ab.get("bg") or "none"}


def resize(doc, ctx: Ctx, width, height, scale_content=True) -> dict:
    doc = _need(doc)
    ab = doc["artboards"][0]
    w, h = to_px(doc, width), to_px(doc, height)
    if not (1 <= w <= 40000 and 1 <= h <= 40000):
        raise ToolError("La mesa debe medir entre 1 px y 40 000 px por lado.")
    tx = _tx("Medida de la mesa")
    if scale_content:
        s = min(w / ab["w"], h / ab["h"])
        ids = [c["id"] for lay in VM.layers(doc) for c in lay["children"]]
        if ids:
            M = VG.mul(VG.translate(ab["x"] + (w - ab["w"] * s) / 2, ab["y"] + (h - ab["h"] * s) / 2),
                       VG.mul(VG.scale(s), VG.translate(-ab["x"], -ab["y"])))
            VO.transform_world(tx, doc, ids, M)
    tx.set(ab, "w", w)
    tx.set(ab, "h", h)
    tx.commit()
    return {"width": out(doc, w), "height": out(doc, h), "unit": unit(doc)}


# ------------------------------------------------------------------ registro
READ = {"vector.doc.read": read, "vector.doc.check": check, "vector.pieces.list": pieces}
CHANGE = {
    "vector.add.rect": add_rect, "vector.add.ellipse": add_ellipse, "vector.add.polygon": add_polygon,
    "vector.add.line": add_line, "vector.add.path": add_path, "vector.add.text": add_text,
    "vector.add.piece": add_piece, "vector.add.text_circle": text_on_circle,
    "vector.el.set_style": set_style, "vector.el.gradient": gradient, "vector.el.set_box": set_box,
    "vector.el.move": move, "vector.el.rotate": rotate, "vector.el.flip": flip, "vector.el.set_text": set_text,
    "vector.el.align": align, "vector.el.distribute": distribute, "vector.el.order": order,
    "vector.el.duplicate": duplicate, "vector.el.radial_repeat": radial_repeat, "vector.el.group": group,
    "vector.el.ungroup": ungroup, "vector.el.combine": combine, "vector.el.symmetry": symmetry,
    "vector.el.hide": hide, "vector.el.to_outlines": to_outlines, "vector.layer.add": add_layer,
    "vector.board.background": lambda doc, ctx, color="#FFFFFF": background(doc, ctx, color),
    "vector.board.resize": resize,
}
TOOLS = {**READ, **CHANGE}
WINDOW_ONLY: tuple = ()


def apply(tool: str, doc, ctx: Ctx, **params) -> dict:
    """La herramienta `tool` sobre `doc`. Si falla (ToolError u otra cosa), `doc` queda exactamente como estaba."""
    fn = TOOLS.get(tool)
    if fn is None:
        raise ToolError(f"No hay ninguna herramienta «{tool}».")
    if tool in READ or doc is None:
        return fn(doc, ctx, **params)
    keep = copy.deepcopy(doc)
    try:
        return fn(doc, ctx, **params)
    except BaseException:
        doc.clear()
        doc.update(keep)
        raise

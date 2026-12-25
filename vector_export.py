"""VECTOR: exportar a EPS, PostScript de varias páginas y DXF (QtGui sin ventanas).

Entrada: `export(doc, path, …)` → (archivos escritos, `Report`). El formato sale de la extensión:

- **.eps**: una mesa por archivo (un EPS es de una página). Con varias mesas, `<nombre>-<mesa>.eps`.
- **.ps**: un PostScript con una página por mesa.
- **.dxf**: R12 en milímetros (lo leen los programas de corte y CAD). Por defecto un archivo por mesa; con
  `separate=False`, todas en uno en su sitio del mundo, con sus marcos en la capa «MESAS».

Lo que se pinta es lo de `vector_render` (el único pintor), recorrido con sus mismas reglas: visibilidad,
opacidad acumulada, simetría en vivo, recortes a la base (`clip`), máscaras de forma (también invertidas) y el
texto, siempre en contornos (`VR.node_qpath`); el trazo de ancho variable va como su contorno
relleno (`vector_width.outline`) y los efectos de apariencia (`vector_effects`, píxeles) no se exportan: se avisa. EPS/PS: trazados con sus curvas, relleno par-impar o no nulo,
trazo con grosor, puntas, uniones y discontinuo, degradados lineales y radiales **nativos** (LanguageLevel 3,
`shfill`; `reflect`/`repeat` se aproximan como `pad`), imágenes y pintura incrustadas (la transparencia de una
imagen pasa a trazado de recorte) y RGB o CMYK (`color_cmyk`, con el perfil si se da). PostScript no tiene
transparencias: la opacidad, el alfa de los colores y los modos de fusión no se aplican y el informe lo cuenta.
Lo que el pintor compone aparte en píxeles (máscara de pintura, recorte con una base que no es vector) se
incrusta como imagen a `res` ppp.

DXF: un contorno por objeto (el relleno, o el trazo si no rellena) en una capa por color (`C_RRGGBB`, el color
AutoCAD más cercano), con las curvas en polilíneas finas; los recortes y máscaras de forma recortan los rellenos.
Imágenes y pintura no van en DXF (el informe lo dice).
"""
from __future__ import annotations

import base64
import os
import re
import zlib

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter, QPainterPath, QTransform

import color_cmyk as CC
import export_formats as EF
import vector_compose as VCP
import vector_geom as VG
import vector_model as VM
import vector_paint as VP
import vector_render as VR

PT_PER_PX = 72.0 / 96.0
MM_PER_PX = 25.4 / 96.0
FORMATS = {"eps": "EPS (una mesa por archivo)", "ps": "PostScript (una página por mesa)", "dxf": "DXF R12 en mm"}
MAX_RASTER_PX = 6000   # lado máximo de lo que se compone en píxeles


class Report:
    """Lo que no pasa igual al formato (cuántas veces) y lo escrito."""

    def __init__(self):
        self.ignored: dict[str, int] = {}
        self.paths = 0
        self.images = 0
        self.gradients = 0

    def note(self, what: str, n: int = 1) -> None:
        self.ignored[what] = self.ignored.get(what, 0) + n

    def summary(self) -> str:
        s = f"{self.paths} trazados, {self.gradients} degradados, {self.images} imágenes"
        if self.ignored:
            s += ". " + "; ".join(f"{k} ({v})" for k, v in sorted(self.ignored.items()))
        return s


# ------------------------------------------------------------------ recorrido (lo mismo que pinta vector_render)

class _Draw:
    __slots__ = ("path", "m", "fill", "stroke", "box")

    def __init__(self, path, m, fill, stroke, box):
        self.path, self.m, self.fill, self.stroke, self.box = path, m, fill, stroke, box


class _Image:
    __slots__ = ("img", "m", "rect")

    def __init__(self, img: QImage, m, rect):
        self.img, self.m, self.rect = img, m, rect   # rect = (x, y, w, h) en coordenadas de m


class _Clip:
    __slots__ = ("path",)

    def __init__(self, path):
        self.path = path   # en coordenadas del mundo (None = quitar el último)


def _mapped(m, path: QPainterPath) -> QPainterPath:
    return VR.qtransform(m).map(path)


def _alpha_of(c) -> float:
    return int(c[7:9], 16) / 255 if isinstance(c, str) and len(c) == 9 else 1.0


class _Walker:
    def __init__(self, page_rect, res: float, rep: Report):
        self.page = page_rect   # (x, y, w, h) del mundo
        self.res = res
        self.rep = rep
        self.ops: list = []

    def doc(self, doc: dict) -> list:
        self.children(VM.out_layers(doc), VM.IDENTITY, 1.0)
        return self.ops

    # grupos: en orden, con los recortes agrupados sobre su base (VCP.paint_children)
    def children(self, kids, m, op) -> None:
        kids = list(kids)
        i = 0
        while i < len(kids):
            c = kids[i]
            if c.get("clip"):
                i += 1
                continue
            j = i + 1
            while j < len(kids) and kids[j].get("clip"):
                j += 1
            run = [k for k in kids[i + 1:j] if k.get("visible", True)]
            if run and c.get("visible", True):
                self.clip_run(c, run, m, op)
            else:
                self.node(c, m, op)
            i = j

    def clip_run(self, base, run, m, op) -> None:
        if VCP._all_vector(base):
            self.node(base, m, op)
            self.ops.append(_Clip(_mapped(m, VCP._outline_path(base))))
            for c in run:
                self.node(dict(c, clip=False), m, op * float(base.get("opacity", 1.0)))
            self.ops.append(_Clip(None))
            return
        self.rep.note("recorte con una base que no es vector (va como imagen)")
        self.raster([base] + run, m, lambda q: VCP.paint_children(q, [base] + run, 1.0, None, VR.paint_node))

    def node(self, n, m, opacity) -> None:
        if not n.get("visible", True):
            return
        own = float(n.get("opacity", 1.0))
        op = opacity * own
        if op <= 0.001:
            return
        if own < 0.999:
            self.rep.note("opacidad (PostScript no tiene transparencias)")
        if VCP.blend_of(n) != "normal":
            self.rep.note("modo de fusión (se pinta normal)")
        mask = n.get("mask")
        if mask and mask.get("visible", True) and mask.get("type") not in VCP.VECTOR_SHAPES:
            self.rep.note("máscara de pintura (va como imagen)")
            self.raster([n], m, lambda q: VR.paint_node(q, n, 1.0))
            return
        m2 = VG.mul(m, n.get("transform", VM.IDENTITY))
        clipped = False
        if mask and mask.get("visible", True):
            path = VCP._shape_path(mask)
            if mask.get("invert"):
                big = QPainterPath()
                big.addRect(path.boundingRect().adjusted(-1e6, -1e6, 1e6, 1e6))
                path = big.subtracted(path)
            self.ops.append(_Clip(_mapped(m2, path)))
            clipped = True
        self.content(n, m2, op)
        if clipped:
            self.ops.append(_Clip(None))

    def content(self, n, m, op) -> None:
        t = n.get("type")
        if t == "group":
            self.children(n.get("children", ()), m, op)
            if n.get("symmetry"):
                import vector_symmetry as VSY
                for s in VSY.transforms(n["symmetry"]):
                    self.children(n.get("children", ()), VG.mul(m, s), op)
            return
        if t == "image":
            img = VR.image_for(n["href"])
            if img.isNull():
                self.rep.note("imagen que no se encuentra")
                return
            self.ops.append(_Image(img, m, (n["x"], n["y"], n["w"], n["h"])))
            return
        if t == "raster":
            import vector_raster as VRA
            flat = VRA.flatten(n)
            if flat is None:
                return
            rgba, b = flat
            rgba = np.ascontiguousarray(rgba)
            h, w = rgba.shape[:2]
            img = QImage(rgba.data, w, h, w * 4, QImage.Format_RGBA8888).copy()
            s = float(n.get("scale", 1.0))
            self.ops.append(_Image(img, m, (n["x"] + b[0] * s, n["y"] + b[1] * s, w * s, h * s)))
            return
        st = n.get("style") or {}
        fill = st.get("fill") if t != "line" else None
        stroke = st if st.get("stroke") and float(st.get("stroke_w", 1.0)) > 0 else None
        if not fill and not stroke:
            return
        for paint in (fill, stroke and stroke.get("stroke")):
            if VP.is_grad(paint):
                if paint.get("spread", "pad") != "pad":
                    self.rep.note("degradado reflejado o repetido (se exporta extendido)")
                if any(_alpha_of(s["c"]) < 0.999 for s in paint["stops"]):
                    self.rep.note("transparencia en un degradado (no se aplica)")
            elif VP.is_pattern(paint):
                if paint.get("opacity", 1.0) < 0.999:
                    self.rep.note("transparencia de un patrón (se pinta opaco)")
            elif paint and _alpha_of(paint) < 0.999:
                self.rep.note("color con transparencia (se pinta opaco)")
        import vector_effects as VFX
        if VFX.active(n):
            self.rep.note("efectos de apariencia (sombra, resplandor, desenfoque: no se exportan)")
        box = VR.geometry_box(n) if (VP.is_grad(fill) or (stroke and VP.is_grad(stroke.get("stroke")))) else None
        if VP.is_pattern(fill):
            self.pattern(n, m, fill)
            fill = None
            if not stroke:
                return
        import vector_width as VW
        if stroke and t != "text" and VW.has_profile(stroke):   # ancho variable: el contorno, relleno (como el pintor)
            if fill:
                self.ops.append(_Draw(VR.node_qpath(n), m, fill, None, box))
            self.ops.append(_Draw(VW.outline(n), m, stroke["stroke"], None, box))
            return
        self.ops.append(_Draw(VR.node_qpath(n), m, fill, stroke, box))

    def pattern(self, n, m, pat) -> None:
        """El patrón como lo pinta `vector_pattern`: el objeto recorta y dentro va el dibujo repetido."""
        import vector_pattern as VPT
        path = VR.node_qpath(n)
        pm = VPT.matrix(pat, VR.geometry_box(n))
        reg = VPT._region(pm, path.boundingRect())
        offs = VPT.offsets(pat, reg)
        if len(offs) > VPT.MAX_CELLS // 10:
            self.rep.note("patrón muy menudo (va como imagen)")
            solo = dict(n, opacity=1.0, transform=list(VM.IDENTITY), style=dict(n["style"], stroke=None))
            self.raster([solo], m, lambda q: VR.paint_node(q, solo, 1.0))
            return
        self.ops.append(_Clip(_mapped(m, path)))
        for run, (dx, dy) in ((r, o) for r in VPT.runs(pat["tile"]) for o in offs):
            mm, t = VG.mul(VG.mul(m, pm), VG.translate(dx, dy)), pat["tile"]
            if t.get("clip"):
                cell = QPainterPath()
                cell.addRect(t["x"], t["y"], t["w"], t["h"])
                self.ops.append(_Clip(_mapped(mm, cell)))
            self.children(run, mm, 1.0)
            if t.get("clip"):
                self.ops.append(_Clip(None))
        self.ops.append(_Clip(None))

    def raster(self, nodes, m, paint) -> None:
        """Lo que el pintor compone en píxeles, como una imagen a `res` ppp sobre su caja (dentro de la página)."""
        box = None
        for n in nodes:
            box = VG.union(box, VG.node_bbox(n, m))
        if box is None:
            return
        pad = 2.0
        px0, py0, pw, ph = self.page
        x0, y0 = max(box[0] - pad, px0), max(box[1] - pad, py0)
        x1, y1 = min(box[2] + pad, px0 + pw), min(box[3] + pad, py0 + ph)
        if x1 <= x0 or y1 <= y0:
            return
        k = self.res / 96.0
        k = min(k, MAX_RASTER_PX / max(x1 - x0, y1 - y0))
        W, H = max(1, int(np.ceil((x1 - x0) * k))), max(1, int(np.ceil((y1 - y0) * k)))
        img = QImage(W, H, QImage.Format_ARGB32_Premultiplied)
        img.fill(0)
        q = QPainter(img)
        q.setRenderHint(QPainter.Antialiasing)
        q.setRenderHint(QPainter.SmoothPixmapTransform)
        q.setTransform(QTransform(k, 0, 0, k, -x0 * k, -y0 * k))
        q.setTransform(VR.qtransform(m), True)
        paint(q)
        q.end()
        self.ops.append(_Image(img, VM.IDENTITY, (x0, y0, W / k, H / k)))


# ------------------------------------------------------------------ PostScript

def _f(v: float) -> str:
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _mat(m) -> str:
    return "[" + " ".join(_f(v) for v in m) + "]"


def _ps_path(path: QPainterPath) -> list[str]:
    """Operadores de un QPainterPath (cerrado si acaba donde empieza)."""
    out, start, last = [], None, None
    k, N = 0, path.elementCount()

    def close():
        if start is not None and last is not None and abs(start[0] - last[0]) < 1e-6 and \
                abs(start[1] - last[1]) < 1e-6:
            out.append("h")

    while k < N:
        e = path.elementAt(k)
        t = int(e.type.value) if hasattr(e.type, "value") else int(e.type)
        if t == 0:
            close()
            start = last = (e.x, e.y)
            out.append(f"{_f(e.x)} {_f(e.y)} m")
            k += 1
        elif t == 1:
            last = (e.x, e.y)
            out.append(f"{_f(e.x)} {_f(e.y)} l")
            k += 1
        elif t == 2 and k + 2 < N:
            c2, p = path.elementAt(k + 1), path.elementAt(k + 2)
            last = (p.x, p.y)
            out.append(f"{_f(e.x)} {_f(e.y)} {_f(c2.x)} {_f(c2.y)} {_f(p.x)} {_f(p.y)} c")
            k += 3
        else:
            k += 1
    close()
    return out


def _evenodd(path: QPainterPath) -> bool:
    return path.fillRule() == Qt.OddEvenFill


class _PS:
    def __init__(self, cmyk: bool, icc: str, rep: Report):
        self.cmyk, self.icc, self.rep = cmyk, icc, rep

    def comps(self, c: str) -> list[float]:
        r, g, b = EF._rgb(c[:7])
        if self.cmyk:
            return list(CC.color((r, g, b), self.icc))
        return [r, g, b]

    def color(self, c: str) -> str:
        v = self.comps(c)
        return " ".join(_f(x) for x in v) + (" k" if self.cmyk else " rg")

    def space(self) -> str:
        return "/DeviceCMYK" if self.cmyk else "/DeviceRGB"

    def shading(self, g: dict) -> str:
        stops = sorted(g["stops"], key=lambda s: s["o"])
        if stops[0]["o"] > 0:
            stops.insert(0, dict(stops[0], o=0.0))
        if stops[-1]["o"] < 1:
            stops.append(dict(stops[-1], o=1.0))
        fns, bounds = [], []
        for a, b in zip(stops, stops[1:]):
            fns.append(f"<< /FunctionType 2 /Domain [0 1] /C0 [{' '.join(_f(x) for x in self.comps(a['c']))}] "
                       f"/C1 [{' '.join(_f(x) for x in self.comps(b['c']))}] /N 1 >>")
            bounds.append(b["o"])
        if len(fns) == 1:
            fn = fns[0]
        else:
            fn = (f"<< /FunctionType 3 /Domain [0 1] /Functions [{' '.join(fns)}] "
                  f"/Bounds [{' '.join(_f(x) for x in bounds[:-1])}] /Encode [{' '.join(['0 1'] * len(fns))}] >>")
        if g["type"] == "linear":
            coords = f"[{_f(g['x1'])} {_f(g['y1'])} {_f(g['x2'])} {_f(g['y2'])}]"
            kind = 2
        else:
            k = VP.ry_of(g) / g["r"]
            fy = g["cy"] + (g["fy"] - g["cy"]) / k
            coords = f"[{_f(g['fx'])} {_f(fy)} 0 {_f(g['cx'])} {_f(g['cy'])} {_f(g['r'])}]"
            kind = 3
        return (f"<< /ShadingType {kind} /ColorSpace {self.space()} /Coords {coords} /Extend [true true] "
                f"/Function {fn} >> shfill")

    def grad_fill(self, g: dict, box, clip_op: str, body: list[str]) -> list[str]:
        """Pinta el degradado dentro del trazado actual (`clip_op` = W o W*), en la caja del objeto."""
        self.rep.gradients += 1
        m = VP.bbox_matrix(box or (0, 0, 1, 1))
        if g["type"] == "radial" and "ry" in g:
            m = VG.mul(m, VP.radial_matrix(g))
        return ["q"] + body + [f"{clip_op} n", f"{_mat(m)} cm", self.shading(g), "Q"]

    def draw(self, d: _Draw) -> list[str]:
        self.rep.paths += 1
        body = _ps_path(d.path)
        if not body:
            return []
        out = ["q", f"{_mat(d.m)} cm"]
        eo = _evenodd(d.path)
        if d.fill:
            if VP.is_grad(d.fill):
                out += self.grad_fill(d.fill, d.box, "W*" if eo else "W", body)
            else:
                out += [self.color(d.fill)] + body + ["f*" if eo else "f"]
        if d.stroke:
            st = d.stroke
            out += [f"{_f(float(st.get('stroke_w', 1.0)))} w",
                    f"{ {'round': 1, 'square': 2}.get(st.get('cap'), 0) } J",
                    f"{ {'round': 1, 'bevel': 2}.get(st.get('join'), 0) } j", "4 M"]
            dash = st.get("dash") or []
            if dash:
                if len(dash) % 2:
                    dash = list(dash) * 2
                out.append(f"[{' '.join(_f(max(1e-3, float(v))) for v in dash)}] 0 d")
            paint = st.get("stroke")
            if VP.is_grad(paint):
                out += self.grad_fill(paint, d.box, "W", body + ["strokepath"])
            else:
                out += [self.color(paint)] + body + ["S"]
        out.append("Q")
        return out

    def image(self, im: _Image) -> list[str]:
        self.rep.images += 1
        img = im.img.convertToFormat(QImage.Format_RGBA8888)
        w, h = img.width(), img.height()
        a = np.frombuffer(img.constBits(), np.uint8, img.sizeInBytes()).reshape(h, img.bytesPerLine())[:, :w * 4]
        a = a.reshape(h, w, 4)
        rgb, alpha = a[..., :3], a[..., 3]
        x, y, rw, rh = im.rect
        out = ["q", f"{_mat(im.m)} cm", f"{_f(x)} {_f(y)} translate", f"{_f(rw)} {_f(rh)} scale"]
        if (alpha < 250).any():   # lo transparente, fuera con un trazado de recorte (PostScript no tiene alfa)
            import cv2
            cs, _ = cv2.findContours((alpha >= 128).astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
            cs = [c[:, 0, :] for c in cs if len(c) >= 3]
            if not cs:
                return []
            for c in cs:
                out.append(f"{_f(c[0][0] / w)} {_f(c[0][1] / h)} m")
                out += [f"{_f(px / w)} {_f(py / h)} l" for px, py in c[1:]]
                out.append("h")
            out.append("W* n")
        px = np.ascontiguousarray(rgb)
        if self.cmyk:
            import PIL.Image
            pim = CC.to_cmyk_image(PIL.Image.fromarray(px, "RGB"), self.icc) if self.icc else \
                PIL.Image.fromarray(px, "RGB").convert("CMYK")
            data, decode = pim.tobytes(), "[0 1 0 1 0 1 0 1]"
        else:
            data, decode = px.tobytes(), "[0 1 0 1 0 1]"
        enc = base64.a85encode(zlib.compress(data, 6), wrapcol=76, adobe=False).decode("ascii") + "~>"
        out += [f"{self.space()} setcolorspace",
                f"<< /ImageType 1 /Width {w} /Height {h} /BitsPerComponent 8 /Decode {decode} "
                f"/ImageMatrix [{w} 0 0 {h} 0 0] /DataSource currentfile /ASCII85Decode filter "
                f"/FlateDecode filter >> image", enc, "Q"]
        return out

    def page(self, ops: list, rect, bg) -> list[str]:
        x0, y0, w, h = rect
        s = PT_PER_PX
        out = ["q", f"[{_f(s)} 0 0 {_f(-s)} {_f(-x0 * s)} {_f((y0 + h) * s)}] cm",
               f"{_f(x0)} {_f(y0)} {_f(w)} {_f(h)} re W n"]
        if bg:
            out += [self.color(bg), f"{_f(x0)} {_f(y0)} {_f(w)} {_f(h)} re f"]
        depth = 0
        for o in ops:
            if isinstance(o, _Clip):
                if o.path is None:
                    if depth:
                        out.append("Q")
                        depth -= 1
                else:
                    out += ["q"] + _ps_path(o.path) + ["W* n" if _evenodd(o.path) else "W n"]
                    depth += 1
            elif isinstance(o, _Draw):
                out += self.draw(o)
            else:
                out += self.image(o)
        out += ["Q"] * depth + ["Q"]
        return out


# Abreviaturas (como las de un PDF): el cuerpo es más corto y se lee igual.
_PROLOG = """/q {gsave} bind def /Q {grestore} bind def /cm {concat} bind def
/m {moveto} bind def /l {lineto} bind def /c {curveto} bind def /h {closepath} bind def
/re {4 2 roll moveto 1 index 0 rlineto 0 exch rlineto neg 0 rlineto closepath} bind def
/f {fill} bind def /f* {eofill} bind def /S {stroke} bind def /n {newpath} bind def
/W {clip} bind def /W* {eoclip} bind def /w {setlinewidth} bind def /J {setlinecap} bind def
/j {setlinejoin} bind def /M {setmiterlimit} bind def /d {setdash} bind def
/rg {setrgbcolor} bind def /k {setcmykcolor} bind def
"""


def _ascii(t: str) -> str:
    return "".join(c if 32 <= ord(c) < 127 and c not in "()\\" else "?" for c in t) or "PhootFlow"


def _write_ps(path: str, pages: list, eps: bool, writer: _PS, title: str) -> None:
    sizes = [(pg[1][2] * PT_PER_PX, pg[1][3] * PT_PER_PX) for pg in pages]
    W = max(s[0] for s in sizes)
    H = max(s[1] for s in sizes)
    head = ["%!PS-Adobe-3.0" + (" EPSF-3.0" if eps else ""),
            f"%%BoundingBox: 0 0 {int(np.ceil(W))} {int(np.ceil(H))}",
            f"%%HiResBoundingBox: 0 0 {W:.3f} {H:.3f}",
            f"%%Title: {_ascii(title)}", "%%Creator: PhootFlow", "%%LanguageLevel: 3",
            f"%%Pages: {len(pages)}", "%%EndComments", "%%BeginProlog",
            "/PhootFlowDict 40 dict def PhootFlowDict begin", _PROLOG.strip(), "end", "%%EndProlog"]
    body = []
    for i, ((name, rect, bg, ops), (pw, ph)) in enumerate(zip(pages, sizes), 1):
        body += [f"%%Page: ({_ascii(name)}) {i}"]
        if not eps:
            body += [f"%%PageBoundingBox: 0 0 {int(np.ceil(pw))} {int(np.ceil(ph))}",
                     f"<< /PageSize [{pw:.3f} {ph:.3f}] >> setpagedevice"]
        body += ["PhootFlowDict begin"] + writer.page(ops, rect, bg) + ["end", "showpage"]
    data = "\n".join(head + body + ["%%EOF", ""])
    EF._write(path, data.encode("ascii"))


# ------------------------------------------------------------------ DXF

def _mean_color(v) -> str:
    if VP.is_grad(v):
        cs = np.array([EF._rgb(s["c"][:7]) for s in v["stops"]])
        r, g, b = (cs.mean(axis=0) * 255).round().astype(int)
        return f"#{r:02X}{g:02X}{b:02X}"
    return (v or "#000000")[:7].upper()


def _dxf_entities(ops: list, to_mm, rep: Report) -> list[tuple[str, list, bool]]:
    """(capa, puntos en mm, cerrada) de cada contorno."""
    out, clips = [], []
    for o in ops:
        if isinstance(o, _Clip):
            if o.path is None:
                if clips:
                    clips.pop()
            else:
                clips.append(o.path)
            continue
        if isinstance(o, _Image):
            rep.note("imagen o pintura (no va en DXF)")
            continue
        rep.paths += 1
        world = _mapped(o.m, o.path)
        filled = bool(o.fill)
        if clips:
            if filled:
                for c in clips:
                    world = world.intersected(c)
            else:
                rep.note("línea dentro de un recorte (va entera en DXF)")
        layer = "C_" + _mean_color(o.fill if filled else o.stroke.get("stroke")).lstrip("#")
        if VP.is_grad(o.fill if filled else o.stroke.get("stroke")):
            rep.note("degradado (en DXF, su color medio)")
        for poly in world.toSubpathPolygons():
            pts = [to_mm(p.x(), p.y()) for p in poly]
            if len(pts) < 2:
                continue
            closed = len(pts) > 2 and abs(pts[0][0] - pts[-1][0]) < 1e-6 and abs(pts[0][1] - pts[-1][1]) < 1e-6
            if closed:
                pts = pts[:-1]
            out.append((layer, pts, closed or filled))
    return out


def _write_dxf(path: str, groups: list[tuple[list, list]], extent) -> None:
    """groups = [(entidades, marcos de mesa en mm)]."""
    layers: dict[str, int] = {}
    for ents, _ in groups:
        for layer, _, _ in ents:
            if layer not in layers:
                layers[layer] = EF._aci(*EF._rgb("#" + layer[2:]))
    frames = [f for _, fr in groups for f in fr]
    if frames:
        layers["MESAS"] = 8
    (ex0, ey0), (ex1, ey1) = extent
    L = ["0", "SECTION", "2", "HEADER", "9", "$ACADVER", "1", "AC1009", "9", "$INSUNITS", "70", "4",
         "9", "$EXTMIN", "10", f"{ex0:.3f}", "20", f"{ey0:.3f}", "9", "$EXTMAX", "10", f"{ex1:.3f}", "20",
         f"{ey1:.3f}", "0", "ENDSEC", "0", "SECTION", "2", "TABLES", "0", "TABLE", "2", "LAYER", "70",
         str(len(layers))]
    for name, c in layers.items():
        L += ["0", "LAYER", "2", name, "70", "0", "62", str(c), "6", "CONTINUOUS"]
    L += ["0", "ENDTAB", "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"]

    def poly(layer, pts, closed):
        nonlocal L
        L += ["0", "POLYLINE", "8", layer, "66", "1", "70", "1" if closed else "0", "10", "0", "20", "0", "30", "0"]
        for x, y in pts:
            L += ["0", "VERTEX", "8", layer, "10", f"{x:.4f}", "20", f"{y:.4f}", "30", "0"]
        L += ["0", "SEQEND", "8", layer]

    for ents, _ in groups:
        for layer, pts, closed in ents:
            poly(layer, pts, closed)
    for f in frames:
        poly("MESAS", f, True)
    L += ["0", "ENDSEC", "0", "EOF"]
    EF._write(path, ("\n".join(L) + "\n").encode("ascii"))


# ------------------------------------------------------------------ entrada

def _safe(name: str) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name).strip(" .")
    return s or "mesa"


def _paths_for(path: str, names: list[str]) -> list[str]:
    if len(names) == 1:
        return [path]
    stem, ext = os.path.splitext(path)
    out, used = [], set()
    for nm in names:
        p = f"{stem}-{_safe(nm)}{ext}"
        i = 2
        while p.lower() in used:
            p = f"{stem}-{_safe(nm)}-{i}{ext}"
            i += 1
        used.add(p.lower())
        out.append(p)
    return out


def export(doc: dict, path: str, boards: list[int] | None = None, separate: bool | None = None,
           cmyk: bool = False, icc: str = "", res: float = 300.0, title: str = "") -> tuple[list[str], Report]:
    """Exporta las mesas `boards` (todas si None; sin mesas, lo dibujado) al formato de la extensión de `path`
    (.eps, .ps o .dxf). `separate`: un archivo por mesa (EPS siempre; DXF por defecto; PS nunca). `cmyk`/`icc`:
    colores en CMYK para EPS/PS (con el perfil de la imprenta si se da). `res`: ppp de lo que se compone en
    píxeles. → (archivos escritos, informe)."""
    import vector_pdf as VPDF
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    if ext not in FORMATS:
        raise ValueError(f"Formato no admitido: .{ext}")
    pages = VPDF.pages_of(doc, boards)
    if not pages:
        raise ValueError("No hay nada que exportar")
    rep = Report()
    title = title or doc.get("name", "PhootFlow")
    done = [(name, (x, y, w, h), bg, _Walker((x, y, w, h), res, rep).doc(doc)) for name, x, y, w, h, bg in pages]
    if ext in ("eps", "ps"):
        writer = _PS(cmyk, icc, rep)
        if ext == "ps":
            _write_ps(path, done, False, writer, title)
            return [path], rep
        outs = _paths_for(path, [d[0] for d in done])
        for p, d in zip(outs, done):
            _write_ps(p, [d], True, writer, f"{title} - {d[0]}" if len(done) > 1 else title)
        return outs, rep
    # DXF
    if separate is None:
        separate = True
    if separate:
        outs = _paths_for(path, [d[0] for d in done])
        for p, (name, (x, y, w, h), bg, ops) in zip(outs, done):
            def to_mm(wx, wy, x=x, y=y, h=h):
                return (wx - x) * MM_PER_PX, (y + h - wy) * MM_PER_PX
            ents = _dxf_entities(ops, to_mm, rep)
            _write_dxf(p, [(ents, [])], ((0, 0), (w * MM_PER_PX, h * MM_PER_PX)))
        return outs, rep

    def to_mm(wx, wy):
        return wx * MM_PER_PX, -wy * MM_PER_PX
    groups, xs, ys = [], [], []
    for name, (x, y, w, h), bg, ops in done:
        frame = [to_mm(x, y), to_mm(x + w, y), to_mm(x + w, y + h), to_mm(x, y + h)]
        groups.append((_dxf_entities(ops, to_mm, rep), [frame] if len(done) > 1 else []))
        xs += [p[0] for p in frame]
        ys += [p[1] for p in frame]
    _write_dxf(path, groups, ((min(xs), min(ys)), (max(xs), max(ys))))
    return [path], rep

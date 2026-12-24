"""SIGNAGE STUDIO · Lo que acompaña a los paños (sin ventanas): el vinilo de corte y la hoja para quien lo coloca. Lo escribe `produce.produce`, y solo de
las caras aptas; todo sale de la lámina, a 1 px = 1 mm.

- `vinyl(d, v, cara)` = letras, franjas y dibujos como trazados, recortados al contorno de la cara, cada uno con su color. Van enteros aunque otro los tape:
  se montan uno encima de otro. Las fotos no se pueden cortar en vinilo de color: se dicen y se dejan fuera.
- `write_mounting` = un PDF en A4: cada lado con sus paños numerados y a qué distancia va cada cosa de las puertas y del suelo."""
from __future__ import annotations

import os

import graphics_engine as G
from signage import placing as PL
from signage import sheet as SH

PDF_MAX_MM = 5075.0                # un PDF llega a 14 400 puntos (5080 mm) por lado


def vinyl(d: dict, v: dict, face: str) -> tuple[dict, list[str]]:
    """({"viewbox", "paths": [{"fill", "d"}]} en mm, lo que no se puede cortar)."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QPainterPath, QPainterPathStroker, QPolygonF, QTransform
    u0, _v0, _u1, v1 = SH._box(v, face)
    out = QPainterPath()
    out.addPolygon(QPolygonF([QPointF(u - u0, v1 - w) for u, w in v["faces"][face]["outline_mm"]]))
    out.closeSubpath()
    paths, left = [], []

    def put(fill: str, path) -> None:
        fill = (fill or "").upper()
        if len(fill) == 9 and fill.endswith("00") or not fill.startswith("#"):
            return
        q = path.simplified().intersected(out)                      # sin solapes propios: la cuchilla no pasa dos veces
        if not q.isEmpty():
            paths.append({"fill": fill[:7], "d": G.qpath_to_d(q)})
    for e in SH.art_elements(d):
        if e.get("hidden"):
            continue
        if e.get("type") == "text":
            e = G.outline_text_el(e)
        at = G.element_transform(e)
        if e.get("type") == "shape":
            p, sw = G._shape_path(e), float(e.get("stroke_w") or 0)
            line = e.get("shape") == "line"
            if not line:
                put(e.get("fill"), at.map(p))
            if sw or line:
                put(e.get("stroke") if sw else e.get("fill"), at.map(_stroked(p, max(sw, 1.0), QPainterPathStroker, Qt)))
        elif e.get("type") == "vector":
            vw, vh = e.get("viewbox") or (1, 1)
            m = QTransform.fromScale(e["w"] / max(vw, 1e-6), e["h"] / max(vh, 1e-6)) * at
            for s in e.get("paths") or []:
                p = G._qpath(s["d"], s.get("rule", "evenodd"))
                put(s.get("fill"), m.map(p))
                if float(s.get("stroke_w") or 0) > 0:
                    put(s.get("stroke"), m.map(_stroked(p, float(s["stroke_w"]), QPainterPathStroker, Qt)))
        else:
            left.append(PL.said(e))
    return {"viewbox": [float(d["w"]), float(d["h"])], "paths": paths}, left


def _stroked(p, width: float, Stroker, Qt):
    s = Stroker()
    s.setWidth(width)
    s.setCapStyle(Qt.RoundCap)
    s.setCurveThreshold(0.05)
    return s.createStroke(p)


def write_vinyl(d: dict, v: dict, face: str, folder: str, stem: str, title: str) -> tuple[list[str], list[str]]:
    """(archivos, lo que se ha quedado fuera): PDF, SVG y DXF, los tres a tamaño real (si el PDF no da para tanto, a 1:10 y lo dice su nombre)."""
    import export_formats as EF
    vec, left = vinyl(d, v, face)
    if not vec["paths"]:
        return [], left
    w, h = vec["viewbox"]
    small = max(w, h) > PDF_MAX_MM
    out = [f"{stem}_vinilo{'_escala_1-10' if small else ''}.pdf", f"{stem}_vinilo.svg", f"{stem}_vinilo.dxf"]
    EF.vector_pdf(vec, os.path.join(folder, out[0]), w / 10 if small else w, title=title)
    EF.vector_svg(vec, os.path.join(folder, out[1]), w, title)
    EF.vector_dxf(vec, os.path.join(folder, out[2]), w, skip_white=False)
    return out, left


# ------------------------------------------------------------------ colocar
def doors(v: dict, face: str) -> list[tuple[float, str]]:
    """[(x en la lámina, "la junta de…")] de las juntas de pie de las puertas."""
    out = []
    for g in PL.gaps(v, face):
        xs = [x for x, _y in g["line"]]
        if g["opens"] and max(xs) - min(xs) < 20:
            out.append((sum(xs) / len(xs), g["name"]))
    return sorted(out)


def _side(face: str, dx: float) -> str:
    if face in ("left", "right"):
        return "hacia atrás" if (dx > 0) == (face == "left") else "hacia delante"
    return "hacia la derecha" if dx > 0 else "hacia la izquierda"


def from_door(v: dict, face: str, x: float, w: float) -> str:
    ds = doors(v, face)
    if ds:
        at, name = min(ds, key=lambda g: abs(g[0] - x))
        if abs(at - x) < 0.5:
            return f"justo en {name}"
        return f"a {abs(x - at):.0f} mm de {name}, {_side(face, x - at)}"
    first = {"left": "del morro", "right": "del final"}.get(face, "del borde izquierdo")
    return f"a {abs(x):.0f} mm {first}" + ("" if x >= 0 else ", por fuera")


def _up(v: dict, face: str, y: float) -> str:
    if face == "top":
        return f"a {y:.0f} mm del borde de arriba"
    up = SH._box(v, face)[3] - y
    return f"a {up:.0f} mm del suelo" if up >= 0 else f"{-up:.0f} mm por debajo del suelo (se recorta)"


def mounting_lines(d: dict, v: dict, face: str, plan: dict) -> tuple[list[str], list[str]]:
    """(paños, textos y logotipos), una frase por cada uno."""
    a = [f"Paño {p['n']} ({p['w']:.0f} × {p['h']:.0f} mm): " + (f"su borde izquierdo, {from_door(v, face, p['x'], d['w'])}" if plan["direction"] == "v" else
         f"su borde de arriba, {_up(v, face, p['y'])}") for p in plan["panels"]]
    b = []
    for e in SH.art_elements(d):
        if PL.matters(e, d):
            x0, _y0, _x1, y1 = PL.ink(e)
            b.append(f"«{PL.said(e)}»: su borde izquierdo, {from_door(v, face, x0, d['w'])}; por abajo, {_up(v, face, y1)}")
    return a, b


def write_mounting(path: str, items: list[tuple], v: dict, title: str, note: str = "") -> str:
    """`items` = [(cara, nombre, lámina, reparto, color de la carrocería)]."""
    from PySide6.QtCore import QMarginsF, QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen, QPolygonF
    from signage import stage3d as S3
    tmp = path + ".part"
    w = QPdfWriter(tmp)
    w.setResolution(200)
    w.setTitle(f"Para colocar · {title}")
    w.setCreator("PhootFlow · SIGNAGE STUDIO")
    w.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Landscape, QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter))
    p = QPainter(w)
    if not p.isActive():
        raise OSError("no se puede escribir ahí")
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    mm, cache = 200 / 25.4, G.ImageCache()

    def say(x, y, ww, hh, t, size=3.2, bold=False, color="#1B2133", flags=Qt.AlignLeft | Qt.AlignTop) -> float:
        f = QFont("Segoe UI")
        f.setPixelSize(round(size * mm))
        f.setBold(bold)
        p.setFont(f)
        p.setPen(QColor(color))
        r = p.drawText(QRectF(x * mm, y * mm, ww * mm, hh * mm), int(flags | Qt.TextWordWrap), t)
        return r.height() / mm
    for n, (face, name, d, plan, color) in enumerate(items):
        if n:
            w.newPage()
        say(12, 9, 200, 9, f"{name} · para colocar", 5, True)
        say(150, 10, 135, 6, title, 3.2, color="#5B657B", flags=Qt.AlignRight | Qt.AlignTop)
        ps = plan["panels"]
        x0, y0 = min(0, *(q["x"] for q in ps)), min(0, *(q["y"] for q in ps))
        x1, y1 = max(d["w"], *(q["x"] + q["w"] for q in ps)), max(d["h"], *(q["y"] + q["h"] for q in ps))
        k = min(270 / (x1 - x0), 92 / (y1 - y0))
        ox, oy = 12 + (270 - (x1 - x0) * k) / 2 - x0 * k, 22 - y0 * k
        p.drawImage(QRectF(ox * mm, oy * mm, d["w"] * k * mm, d["h"] * k * mm), S3.face_picture(v, face, d, color, cache, k * mm))
        u0, v1 = SH._box(v, face)[0], SH._box(v, face)[3]
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#5B657B"), 0.3 * mm))
        p.drawPolygon(QPolygonF([QPointF((ox + (a - u0) * k) * mm, (oy + (v1 - b) * k) * mm) for a, b in v["faces"][face]["outline_mm"]]))
        for at, _nm in doors(v, face):
            p.setPen(QPen(QColor("#D07A00"), 0.4 * mm))
            p.drawLine(round((ox + at * k) * mm), round((oy - 2) * mm), round((ox + at * k) * mm), round((oy + d["h"] * k + 2) * mm))
        for q in ps:
            c = "#0B7C93" if q["n"] % 2 else "#B5541B"
            r = QRectF((ox + q["x"] * k) * mm, (oy + q["y"] * k) * mm, q["w"] * k * mm, q["h"] * k * mm)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(c), 0.45 * mm, Qt.DashLine if q["n"] % 2 else Qt.SolidLine))
            p.drawRect(r)
            tag = QRectF(r.left() + 1.5 * mm, r.top() + 1.5 * mm, 8 * mm, 6 * mm)
            p.fillRect(tag, QColor(c))
            say(tag.x() / mm, tag.y() / mm, 8, 6, str(q["n"]), 3.8, True, "#FFFFFF", Qt.AlignCenter)
        a, b = mounting_lines(d, v, face, plan)
        top = oy + y1 * k + 6
        size = 3.2 if len(b) <= 8 else 2.6
        for x, head, rows in ((12, "PAÑOS, POR SU NÚMERO", a), (150, "TEXTOS Y LOGOTIPOS", b)):
            y = top + say(x, top, 130, 6, head, 3, True, "#5B657B") + 1.5
            for t in rows:
                y += say(x, y, 130, 30, t, size) + 1.4
        say(12, 199, 270, 8, (note + " " if note else "") + "Las rayas naranjas son las juntas de las puertas. Preséntalo entero con cinta antes de pegar.", 2.8, color="#5B657B")
    p.end()
    os.replace(tmp, path)
    return path

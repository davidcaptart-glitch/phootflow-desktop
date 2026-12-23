"""Las capas de un dibujo de VECTOR (`.pfvector`) o de un SVG → contorno, color y textura de cada parte (sin ventanas).

    d = read(ruta)              # {"kind", "layers": [{"id", "name", "rings", "color", "tex", "box", "sig"}], "skipped", …}

- El contorno sale de las curvas: rellenos y trazos unidos, con sus agujeros y las copias de la simetría en vivo. Si la capa
  lleva pintura, fotos, máscaras o recortes por dentro, sale de su mancha pintada (`from_paint`): vale, con menos finura.
- Una capa recortada sobre otra no es una parte: es pintura de la de debajo.
- `tex`: PNG de la capa sola, solo si tiene más de un color; `box` = lo que cubre, en mm. Pasado el borde se alarga el color
  de al lado, para que la costura no enseñe el fondo.
- `by="stroke"`: como por capas, pero ningún trazo mide menos de `THIN` mm, para sacar un cuerpo de una línea fina.
  `by="profile"`: cada objeto, su curva tal cual (`subs`: puntos en mm y si cierra), para tornearla.
- Un SVG se lee siempre como no fiable (sin rutas, sin entidades, con límites). El dibujo nunca se modifica.
"""
from __future__ import annotations

import hashlib
import os

import cv2
import numpy as np

PX_MM = 25.4 / 96
WORK = 4000.0
TEX = 1024                       # lado largo de la textura de una capa
ALPHA = 0.5
THIN = 2.0                       # mm


def _open(path: str) -> tuple[dict, str]:
    import vector_model as VM
    import vector_svg as VS
    if path.lower().endswith(".svg"):
        with open(path, "rb") as f:
            g, rep = VS.parse_svg(f.read(), untrusted=True)
        doc = VM.new_document(rep.width or 1080, rep.height or 1080, os.path.splitext(os.path.basename(path))[0])
        doc["root"]["children"] = VS.import_layers(g)
        # el lector pone ids al azar: aquí, los del orden, para reconocer la misma capa al volver a traerlo
        for i, (n, _p, _d) in enumerate(VM.walk(doc["root"])):
            if i:
                n["id"] = f"svg{i}"
        return VM.normalize(doc), "svg"
    if not path.lower().endswith(VM.EXT):
        raise ValueError("Solo se puede traer un dibujo de VECTOR o un SVG")
    return VM.load(path), "vector"


def _by_paint(n: dict) -> bool:
    """¿Hay algo que solo se sabe pintándolo?"""
    if not n.get("visible", True):
        return False
    if n.get("mask") or n.get("type") in ("image", "raster"):
        return True
    return any(c.get("clip") or _by_paint(c) for c in n.get("children", ()))


def _areas(n: dict, m, out: list, thin: float = 0.0) -> None:
    """Lo que pinta el nodo, en `out`. `thin` = lo menos que mide un trazo, en unidades del dibujo."""
    import vector_geom as VG
    import vector_model as VM
    import vector_offset as VO
    import vector_render as VR
    import vector_symmetry as VSY
    import vector_width as VW
    from PySide6.QtCore import Qt
    if not n.get("visible", True) or float(n.get("opacity", 1.0)) <= 0.001:
        return
    m = VG.mul(m, n.get("transform", VM.IDENTITY))
    if n.get("type") == "group":
        for q in [VM.IDENTITY] + (VSY.transforms(n["symmetry"]) if n.get("symmetry") else []):
            for c in n.get("children", ()):
                _areas(c, VG.mul(m, q), out, thin)
        return
    st = n.get("style") or {}
    k = VR.qtransform(m)
    if st.get("fill") and n.get("type") != "line":
        p = VR.node_qpath(n)
        p.setFillRule(Qt.OddEvenFill if st.get("fill_rule") == "evenodd" else Qt.WindingFill)
        out.append(k.map(p).simplified())
    if VO.has_stroke(n):
        if VW.has_profile(st) and n.get("type") != "text":
            p = VW.outline(n)
        else:
            w = max(float(st.get("stroke_w", 1.0)), thin / max(abs(m[0] * m[3] - m[1] * m[2]) ** 0.5, 1e-9))
            z = 200.0 / max(w, 1e-6)                      # el trazo, en grande: sus curvas salen finas
            big = VR.qtransform([z, 0, 0, z, 0, 0]).map(VR.node_qpath(n))
            p = VO._stroker(w * z, st.get("cap", "butt"), st.get("join", "miter"), 4.0,
                            [v / max(w, 1e-6) for v in st.get("dash") or []]).createStroke(big)
            k = VR.qtransform(VG.mul(m, [1 / z, 0, 0, 1 / z, 0, 0]))
        p.setFillRule(Qt.WindingFill)
        out.append(k.map(p).simplified())


def _rings(paths: list) -> list[np.ndarray]:
    """La unión de los trazados → anillos sin cruces, en sus unidades."""
    import vector_bool as VB
    import vector_render as VR
    box = [p.boundingRect() for p in paths if not p.boundingRect().isEmpty()]
    if not box:
        return []
    x0, y0 = min(r.left() for r in box), min(r.top() for r in box)
    s = WORK / max(max(r.right() for r in box) - x0, max(r.bottom() for r in box) - y0, 1e-9)
    res = VB.combine([VR.qtransform([s, 0, 0, s, -x0 * s, -y0 * s]).map(p) for p in paths], "unite")
    out = []                                              # con su propia regla: cambiarla aquí taparía los agujeros
    for poly in res.simplified().toSubpathPolygons():
        r = np.array([(q.x(), q.y()) for q in poly], float)
        if len(r) > 3 and np.allclose(r[0], r[-1]):
            r = r[:-1]
        if len(r) >= 3 and abs(np.sum(r[:, 0] * np.roll(r[:, 1], -1) - r[:, 1] * np.roll(r[:, 0], -1))) / 2 > 4.0:
            out.append(r / s + [x0, y0])
    return out


def union(a: list, b: list) -> list[np.ndarray]:
    """Dos contornos en uno (para la simetría de una parte que cruza su eje)."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QPainterPath, QPolygonF
    paths = []
    for rings in (a, b):
        p = QPainterPath()
        p.setFillRule(Qt.OddEvenFill)
        for r in rings:
            p.addPolygon(QPolygonF([QPointF(x, y) for x, y in np.asarray(r).tolist()]))
            p.closeSubpath()
        paths.append(p.simplified())
    return _rings(paths)


def _paint(run: list[dict], root_m, x: float, y: float, w: float, h: float, s: float) -> np.ndarray:
    """La capa sola (y lo recortado sobre ella) sobre transparente: RGBA sin premultiplicar."""
    import vector_compose as VC
    import vector_render as VR
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter
    img = QImage(max(1, round(w * s)), max(1, round(h * s)), QImage.Format_RGBA8888_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    p.scale(s, s)
    p.translate(-x, -y)
    p.setTransform(VR.qtransform(root_m), True)
    VC.paint_children(p, [dict(run[0], opacity=1.0)] + run[1:], 1.0, None, VR.paint_node)
    p.end()
    img = img.convertToFormat(QImage.Format_RGBA8888)
    return np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, :img.width() * 4] \
        .reshape(img.height(), img.width(), 4).copy()


def _from_alpha(a: np.ndarray, x: float, y: float, s: float) -> list[np.ndarray]:
    """El borde de la mancha, a medio tono: agrandado para que no salga a escalones."""
    k = 4
    big = cv2.resize(a, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
    big = cv2.copyMakeBorder((cv2.GaussianBlur(big, (0, 0), k * 0.6) > 255 * ALPHA).astype(np.uint8), 1, 1, 1, 1, cv2.BORDER_CONSTANT)
    cs, _h = cv2.findContours(big, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    out = []
    for c in cs:
        c = c.reshape(-1, 2).astype(float)
        if len(c) >= 12 and cv2.contourArea(c.astype(np.float32)) > (2 * k) ** 2:
            f = np.stack([np.convolve(np.r_[c[-4:, j], c[:, j], c[:4, j]], np.ones(9) / 9, "valid") for j in (0, 1)], 1)
            out.append((f[::2] - 0.5) / (k * s) + [x, y])
    return out


def _bleed(img: np.ndarray) -> np.ndarray:
    """RGB con lo transparente relleno del color opaco más cercano."""
    solid = img[..., 3] >= 250
    if not solid.any():
        solid = img[..., 3] >= img[..., 3].max()
    _d, lab = cv2.distanceTransformWithLabels((~solid).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    table = np.zeros((int(lab.max()) + 1, 3), np.uint8)
    table[lab[solid]] = img[..., :3][solid]
    return table[lab]


def _color(img: np.ndarray) -> tuple[str, bool]:
    """(color que más hay, ¿es el único?). Las orillas suavizadas no cuentan."""
    solid = cv2.erode((img[..., 3] >= 250).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    if not solid.any():
        solid = img[..., 3] >= img[..., 3].max()
    c = img[..., :3][solid]
    u, n = np.unique(c.astype(np.int64) @ [65536, 256, 1], return_counts=True)
    top = int(u[np.argmax(n)])
    rgb = np.array([top >> 16, top >> 8 & 255, top & 255])
    return "#%06X" % top, bool((np.abs(c.astype(int) - rgb).max(axis=1) <= 3).mean() > 0.9995)


def _layer(run: list[dict], root_m, to_mm, px: float, thin: float = 0.0) -> dict | None:
    """Una capa y lo que lleva recortado encima; None si no enseña nada. `px` = mm de un píxel del dibujo."""
    L, paint = run[0], _by_paint(run[0])
    paths: list = []
    _areas({**L, "opacity": 1.0}, root_m, paths, thin)
    if paint:
        import vector_geom as VG
        b = VG.subs_bbox(VG.world_subs(L, root_m))
        if b is None:
            return None
        s = 2 * TEX / max(b[2] - b[0], b[3] - b[1], 1e-9)
        a = _paint([L], root_m, b[0] - 4 / s, b[1] - 4 / s, b[2] - b[0] + 8 / s, b[3] - b[1] + 8 / s, s)[..., 3]
        rings = _from_alpha(a, b[0] - 4 / s, b[1] - 4 / s, s)
    else:
        rings = _rings(paths)
    if not rings:
        return None
    q = np.vstack(rings)
    (x0, y0), (x1, y1) = q.min(axis=0), q.max(axis=0)
    s = TEX / max(x1 - x0, y1 - y0)
    pad = 4 / s
    box = (x0 - pad, y0 - pad, x1 - x0 + 2 * pad, y1 - y0 + 2 * pad)
    img = _paint(run, root_m, *box, s)
    color, plain = _color(img)
    tex = None
    if not plain:
        ok, png = cv2.imencode(".png", cv2.cvtColor(_bleed(img), cv2.COLOR_RGB2BGR))
        tex = png.tobytes() if ok else None
    # el tamaño real de la imagen, ya redondeado a píxeles
    lo = to_mm(np.array([[box[0], box[1] + img.shape[0] / s]]))[0]
    hi = to_mm(np.array([[box[0] + img.shape[1] / s, box[1]]]))[0]
    rings = [to_mm(r) for r in rings]
    h = hashlib.sha256()
    for r in rings:
        h.update(np.round(r / px * 100).astype(np.int64).tobytes() + b"|")      # a la centésima de píxel del dibujo
    shape = h.hexdigest()
    h.update((color + hashlib.sha256(tex or b"").hexdigest()).encode())
    return {"id": L["id"], "name": L.get("name") or "Capa", "rings": rings, "color": color, "tex": tex,
            "box": [*lo.tolist(), *hi.tolist()], "from_paint": paint, "shape": shape, "sig": h.hexdigest()}


def _curves(n: dict, m, px: float, to_mm, out: list) -> None:
    """Cada objeto con su curva, sin su grosor."""
    import vector_geom as VG
    import vector_model as VM
    import vector_render as VR
    if not n.get("visible", True) or n.get("type") in ("image", "raster", "text"):
        return
    m = VG.mul(m, n.get("transform", VM.IDENTITY))
    if n.get("type") == "group":
        for c in n.get("children", ()):
            _curves(c, m, px, to_mm, out)
        return
    st, subs = n.get("style") or {}, []
    if n.get("type") == "brush":
        q = np.array([q[:2] for q in n.get("pts") or []], float).reshape(-1, 2)
        polys = [q @ np.array([[m[0], m[1]], [m[2], m[3]]]) + [m[4], m[5]]]
    else:
        p = VR.node_qpath(n)
        b = p.boundingRect()
        z = WORK / max(b.width(), b.height(), 1e-9)       # en grande: las curvas salen finas
        big = VR.qtransform([z, 0, 0, z, 0, 0]).map(VR.qtransform(m).map(p))
        polys = [np.array([(q.x() / z, q.y() / z) for q in poly], float) for poly in big.toSubpathPolygons()]
    for q in polys:
        q = q[np.r_[True, np.linalg.norm(np.diff(q, axis=0), axis=1) > 1e-9]] if len(q) else q
        size = float(np.ptp(q, axis=0).max()) if len(q) else 0.0
        if len(q) < 2 or size < 1e-6:
            continue
        shut = len(q) > 3 and np.linalg.norm(q[0] - q[-1]) < 1e-6 * size or bool(st.get("fill")) and not st.get("stroke") and len(q) > 2
        q = q[:-1] if np.linalg.norm(q[0] - q[-1]) < 1e-6 * size else q
        subs.append({"pts": np.round(to_mm(q), 4).tolist(), "closed": bool(shut)})
    if not subs:
        return
    color = next((c[:7].upper() for c in (st.get("fill"), st.get("stroke")) if isinstance(c, str) and c.startswith("#") and len(c) >= 7), "#C8C8C8")
    h = hashlib.sha256()
    for s in subs:
        h.update(np.round(np.array(s["pts"]) / px * 100).astype(np.int64).tobytes() + (b"o" if s["closed"] else b"|"))
    shape = h.hexdigest()
    out.append({"id": n["id"], "name": n.get("name") or "Perfil", "subs": subs, "color": color, "tex": None, "box": None, "shape": shape,
                "sig": hashlib.sha256((shape + color).encode()).hexdigest()})


def read(path: str, scale: float = PX_MM, by: str = "layer", board: int = 0) -> dict:
    """Las capas visibles, de atrás adelante, en mm: x = 0 en el centro de la mesa, y = 0 en su borde de abajo.

    `scale` = mm por píxel del dibujo. `by="object"`: cada objeto suelto es una parte, no cada capa (para un dibujo con todo
    en una capa)."""
    import vector_geom as VG
    import vector_model as VM
    doc, kind = _open(path)
    root_m = doc["root"].get("transform", VM.IDENTITY)
    boards = doc["artboards"]
    if boards:
        ab = boards[min(max(int(board), 0), len(boards) - 1)]
        cx, base = ab["x"] + ab["w"] / 2, ab["y"] + ab["h"]
    else:
        cx, base = 0.0, 0.0

    def to_mm(p):
        return np.column_stack([(p[:, 0] - cx) * scale, (base - p[:, 1]) * scale])
    if by == "profile":
        got: list = []
        for L in VM.layers(doc):
            _curves(L, root_m, scale, to_mm, got)
        return {"kind": kind, "path": os.path.abspath(path), "scale": float(scale), "by": by, "board": int(board), "layers": got, "skipped": []}
    groups = [(VM.layers(doc), root_m)]
    if by == "object":
        groups = [([dict(c, visible=c.get("visible", True) and L.get("visible", True)) for c in L["children"]],
                   VG.mul(root_m, L.get("transform", VM.IDENTITY))) for L in VM.layers(doc) if L.get("type") == "group"]
    out, skipped = [], []
    for kids, m in groups:
        runs: list = []
        for n in kids:
            if n.get("clip") and runs:
                runs[-1].append(n)
            elif not n.get("clip"):
                runs.append([n])
        for run in runs:
            if not run[0].get("visible", True):
                continue
            got = _layer([run[0]] + [n for n in run[1:] if n.get("visible", True)], m, to_mm, scale,
                         THIN / scale if by == "stroke" else 0.0)
            if got is None:
                skipped.append(f"«{run[0].get('name')}» no tiene nada relleno")
            else:
                out.append(got)
    return {"kind": kind, "path": os.path.abspath(path), "scale": float(scale), "by": by, "board": int(board), "layers": out,
            "skipped": skipped}

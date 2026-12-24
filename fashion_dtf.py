"""FASHION · «Enviar a DTF» (fase 5): las zonas de impresión de una prenda, a tamaño real, a un trabajo de WS-DTF.

DTF es un workspace aparte (`dtf/`, docs/dtf_production_auditoria.md); FASHION solo le pasa lo que hay que imprimir.
Cada zona se compone **otra vez desde sus capas 2D** (nunca desde el visor 3D) a su tamaño físico y a la
resolución pedida (300 ppp de partida), con transparencia real, recortada a la línea de costura de su pieza y a su
contenido. No lleva espejo, lavado ni tinta blanca: eso lo decide DTF con el perfil del RIP.

zona = {"id": "<pieza>-<n>", "piece", "name", "bbox": [x0, y0, x1, y1] (mm del patrón), "layers": [ids]}

Los PNG van a `%APPDATA%\\PhootFlow\\fashion\\dtf\\<proyecto>\\<prenda>\\<zona>.png` (con sus ppp en el archivo) y el
trabajo de DTF los enlaza por referencia (`dtf.model.add_design`, origen «fashion»). Volver a enviar rehace el mismo
archivo y actualiza su ficha en el trabajo (tamaño y vínculo), sin duplicarla. Usa QtGui, ningún widget.
"""
from __future__ import annotations

import math
import os
import re

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QImage, QPainter, QPainterPath, QPolygonF

import fashion_design as DZ
import fashion_garments as FG
import fashion_pattern as P
from textos import coma

DPI = 300.0
ZONE_GAP = 25.0          # mm: capas más cerca que esto van en la misma zona (un logo con su texto)
MAX_PX = 12000           # lado máximo de un PNG; una zona mayor baja de ppp (y se avisa)


# ------------------------------------------------------------------ zonas

def _layer_box(L: dict, piece: dict) -> np.ndarray:
    c = DZ.corners(L, piece)
    if L["type"] == "trim":
        pad = 1.0
        return np.r_[c.min(axis=0) - pad, c.max(axis=0) + pad]
    return np.r_[c.min(axis=0), c.max(axis=0)]


def _clip(b: np.ndarray, piece: dict) -> np.ndarray | None:
    x0, y0, x1, y1 = P.bbox(piece)
    r = np.array([max(b[0], x0), max(b[1], y0), min(b[2], x1), min(b[3], y1)])
    return r if r[2] - r[0] > 0.5 and r[3] - r[1] > 0.5 else None


def _reaches(L: dict, src: dict, M: np.ndarray, piece: dict) -> bool:
    """¿La capa sobresale de verdad de su pieza hacia `piece`? (alguna esquina, ya llevada, cae dentro de ella)."""
    c = DZ.corners(L, src)
    q = (np.c_[c, np.ones(len(c))] @ M.T)[:, :2]
    o = np.asarray(P.outline(piece), float)
    path = QPainterPath()
    path.addPolygon(QPolygonF([QPointF(float(a), float(b)) for a, b in o]))
    path.closeSubpath()
    if any(path.contains(QPointF(float(a), float(b))) for a, b in q):
        return True
    box = QPainterPath()
    box.addPolygon(QPolygonF([QPointF(float(a), float(b)) for a, b in q]))
    box.closeSubpath()
    return path.intersects(box)


def zone_tech(g: dict, z: dict) -> str | None:
    """La técnica que se eligió para el arte de la zona (`L["tech"]`: dtf, screen, embroidery; la pone la barra de
    arte de Fashion); con varias, la más repetida; None si ninguna capa la dice."""
    ts = [L.get("tech") for L in DZ.layers(g) if L["id"] in z["layers"] and L.get("tech")]
    return max(dict.fromkeys(ts), key=ts.count) if ts else None


def zones(g: dict, pieces: list) -> list[dict]:
    """Zonas de impresión de la prenda: por pieza, las capas visibles que se tocan o están a menos de `ZONE_GAP`
    forman una zona. Ordenadas por pieza (como el patrón) y de arriba abajo."""
    out = []
    order = {p["id"]: i for i, p in enumerate(pieces)}
    by = {p["id"]: p for p in pieces}
    for piece in pieces:
        mine = [L for L in DZ.layers(g) if L["piece"] == piece["id"] and L.get("visible", True)]
        boxes = []
        for L in mine:
            b = _clip(_layer_box(L, piece), piece)
            if b is not None:
                boxes.append((L["id"], b))
        wrap = {}                                  # lo que llega de la pieza vecina por una costura (capas con wrap)
        for L, M in DZ.wraps_into(piece, DZ.layers(g), pieces):
            b0 = _layer_box(L, by[L["piece"]])
            c = np.array([[b0[0], b0[1], 1], [b0[2], b0[1], 1], [b0[2], b0[3], 1], [b0[0], b0[3], 1.0]]) @ M.T
            b = _clip(np.r_[c[:, :2].min(axis=0), c[:, :2].max(axis=0)], piece)
            if b is not None and _reaches(L, by[L["piece"]], M, piece):
                boxes.append((L["id"], b))
                wrap[L["id"]] = M
                mine.append(L)
        # unir cajas cercanas (unión de conjuntos sencilla: son pocas)
        groups = [[lid] for lid, _ in boxes]
        gb = [b.copy() for _, b in boxes]
        merged = True
        while merged:
            merged = False
            for i in range(len(gb)):
                for j in range(i + 1, len(gb)):
                    a, b = gb[i], gb[j]
                    if a[0] - ZONE_GAP <= b[2] and b[0] - ZONE_GAP <= a[2] and a[1] - ZONE_GAP <= b[3] \
                            and b[1] - ZONE_GAP <= a[3]:
                        gb[i] = np.r_[np.minimum(a[:2], b[:2]), np.maximum(a[2:], b[2:])]
                        groups[i] += groups.pop(j)
                        gb.pop(j)
                        merged = True
                        break
                if merged:
                    break
        idx = sorted(range(len(gb)), key=lambda k: -gb[k][3])
        names = {L["id"]: L["name"] for L in mine}
        stack = {L["id"]: i for i, L in enumerate(DZ.layers(g))}
        for n, k in enumerate(idx, 1):
            lids = sorted({x for x in groups[k]}, key=lambda x: stack[x])   # en el orden de la pila
            label = piece["name"] + (f" {n}" if len(idx) > 1 else "")
            zw = {x: wrap[x].tolist() for x in lids if x in wrap}
            out.append({"id": f"{piece['id']}-{n}", "piece": piece["id"], "name": label,
                        "detail": ", ".join(names[x] for x in lids[:3]) + ("…" if len(lids) > 3 else ""),
                        "bbox": [float(v) for v in gb[k]], "layers": lids, **({"wrap": zw} if zw else {})})
    out.sort(key=lambda z: (order.get(z["piece"], 99), -z["bbox"][3]))
    return out


def zone_dpi(z: dict, dpi: float = DPI) -> float:
    """Resolución con que sale la zona: la pedida, salvo que pase de `MAX_PX` px de lado."""
    w, h = z["bbox"][2] - z["bbox"][0], z["bbox"][3] - z["bbox"][1]
    return min(dpi, MAX_PX / (max(w, h) / 25.4))


def zone_min_dpi(g: dict, z: dict) -> float | None:
    """Los ppp efectivos más bajos de las imágenes de la zona a su tamaño (None si todo es vectorial o texto)."""
    vals = [DZ.effective_dpi(L) for L in DZ.layers(g) if L["id"] in z["layers"]]
    vals = [v for v in vals if v]
    return min(vals) if vals else None


def position(z: dict, piece: dict) -> dict:
    """Dónde va la zona en la prenda: distancia del borde de arriba al escote (o al borde superior de la pieza) y
    del centro de la zona al centro de la pieza, en mm. Para la ficha técnica y para quien la planche."""
    x0, y0, x1, y1 = z["bbox"]
    try:
        ref = float(np.asarray(P.edge(piece, "neck"))[:, 1].min())
        ref_name = "escote"
    except KeyError:
        ref = P.bbox(piece)[3]
        ref_name = "borde superior"
    return {"from": ref_name, "below_mm": round(ref - y1, 1), "center_mm": round((x0 + x1) / 2, 1),
            "size_mm": [round(x1 - x0, 1), round(y1 - y0, 1)]}


def describe_position(z: dict, piece: dict) -> str:
    p = position(z, piece)
    c = p["center_mm"]
    if abs(c) < 3:
        side = "centrado"
    elif piece["id"] in ("front", "back"):
        # delantero: +x = lado izquierdo de quien la lleva; espalda (vista por fuera): al revés
        left = (c > 0) == (piece["id"] == "front")
        side = f"{coma(abs(c) / 10):.1f} cm hacia el lado {'izquierdo' if left else 'derecho'} de quien la lleva"
    else:
        side = f"{coma(abs(c) / 10):.1f} cm del centro de la pieza"
    txt = f"{piece['name']}: {coma(p['size_mm'][0] / 10):.1f} × {coma(p['size_mm'][1] / 10):.1f} cm, a {coma(p['below_mm'] / 10):.1f} cm " \
          f"del {p['from']}, {side}"
    return txt.replace(".", ",")


# ------------------------------------------------------------------ composición a tamaño real

def render_zone(g: dict, piece: dict, z: dict, dpi: float = DPI) -> QImage:
    """Zona compuesta desde sus capas a `dpi`, recortada a la línea de costura de la pieza y al contenido.
    Actualiza `z["bbox"]` con la caja real del contenido. QImage RGBA (no premultiplicada) con sus ppp."""
    dpi = zone_dpi(z, dpi)
    ppm = dpi / 25.4
    x0, y0, x1, y1 = z["bbox"]
    W = max(1, int(math.ceil((x1 - x0) * ppm)))
    H = max(1, int(math.ceil((y1 - y0) * ppm)))
    img = QImage(W, H, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    D = np.array([[ppm, 0, -x0 * ppm], [0, -ppm, y1 * ppm], [0, 0, 1.0]])
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    o = np.asarray(P.outline(piece), float)
    dev = (D @ np.c_[o, np.ones(len(o))].T).T[:, :2]
    clip = QPainterPath()
    clip.addPolygon(QPolygonF([QPointF(float(a), float(b)) for a, b in dev]))
    clip.closeSubpath()
    p.setClipPath(clip)
    wrap = z.get("wrap") or {}
    for L in [L for L in DZ.layers(g) if L["id"] in z["layers"]]:
        M = np.asarray(wrap[L["id"]], float) if L["id"] in wrap else None
        DZ.paint_layers(p, [L], D if M is None else D @ M, ppm, piece=piece)
    p.end()
    img = img.convertToFormat(QImage.Format_RGBA8888)
    # recortar al contenido
    a = np.frombuffer(img.constBits(), np.uint8).reshape(H, img.bytesPerLine() // 4, 4)[:, :W, 3]
    ys, xs = np.nonzero(a > 2)
    if len(xs):
        l, t, r, b = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
        if (l, t, r, b) != (0, 0, W, H):
            img = img.copy(l, t, r - l, b - t)
            z["bbox"] = [x0 + l / ppm, y1 - b / ppm, x0 + r / ppm, y1 - t / ppm]
    dpm = int(round(dpi / 0.0254))
    img.setDotsPerMeterX(dpm)
    img.setDotsPerMeterY(dpm)
    z["dpi"] = dpi
    return img


def zone_is_vector(g: dict, z: dict) -> bool:
    """Todas las capas de la zona se pueden escribir como vectores (sin fotos ni camuflaje)."""
    ls = [L for L in DZ.layers(g) if L["id"] in z["layers"]]
    return bool(ls) and all(DZ.is_vector(L) for L in ls)


VEC_PPM = 10.0          # unidades por mm del SVG y del PDF (254 ppp): el tamaño real va en mm


def _paint_zone_vector(p: QPainter, g: dict, piece: dict, z: dict, clip: bool) -> QPainterPath:
    """Pinta la zona como vectores en unidades de VEC_PPM por mm; devuelve el contorno de la pieza en esas unidades."""
    x0, y0, x1, y1 = z["bbox"]
    k = VEC_PPM
    D = np.array([[k, 0, -x0 * k], [0, -k, y1 * k], [0, 0, 1.0]])
    o = np.asarray(P.outline(piece), float)
    dev = (D @ np.c_[o, np.ones(len(o))].T).T[:, :2]
    path = QPainterPath()
    path.addPolygon(QPolygonF([QPointF(float(a), float(b)) for a, b in dev]))
    path.closeSubpath()
    p.setRenderHints(QPainter.Antialiasing)
    if clip:
        p.setClipPath(path)
    wrap = z.get("wrap") or {}
    for L in [L for L in DZ.layers(g) if L["id"] in z["layers"]]:
        M = np.asarray(wrap[L["id"]], float) if L["id"] in wrap else None
        DZ.paint_layers(p, [L], D if M is None else D @ M, k, piece=piece, vector=True)
    return path


def write_zone_vector(g: dict, piece: dict, z: dict, svg_path: str, pdf_path: str) -> None:
    """SVG y PDF de la zona a tamaño real (mm), con los mismos límites que el PNG (`z["bbox"]` de `render_zone`),
    recortados a la línea de costura. Solo para zonas vectoriales (`zone_is_vector`)."""
    from PySide6.QtCore import QBuffer, QIODevice, QMarginsF, QRectF, QSize, QSizeF
    from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter
    from PySide6.QtSvg import QSvgGenerator
    x0, y0, x1, y1 = z["bbox"]
    wmm, hmm = x1 - x0, y1 - y0
    W, H = max(1, int(round(wmm * VEC_PPM))), max(1, int(round(hmm * VEC_PPM)))
    # SVG: QSvgGenerator no escribe recortes; el contorno de la pieza se añade como clipPath
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    gen = QSvgGenerator()
    gen.setOutputDevice(buf)
    gen.setSize(QSize(W, H))
    gen.setViewBox(QRectF(0, 0, W, H))
    gen.setResolution(int(round(VEC_PPM * 25.4)))
    gen.setTitle(z.get("name", "Zona"))
    p = QPainter(gen)
    clip = _paint_zone_vector(p, g, piece, z, clip=False)
    p.end()
    svg = bytes(buf.data()).decode("utf-8")
    d = []
    for i in range(clip.elementCount()):
        e = clip.elementAt(i)
        d.append(("M" if e.isMoveTo() else "L") + f"{e.x:.2f},{e.y:.2f}")
    defs = f'<defs>\n<clipPath id="pf-seam"><path d="{" ".join(d)} Z"/></clipPath>\n</defs>\n<g clip-path="url(#pf-seam)">'
    i = svg.index("<defs>")
    j = svg.index("</defs>", i) + len("</defs>")
    svg = svg[:i] + defs + svg[j:]
    svg = svg[:svg.rindex("</svg>")] + "</g>\n</svg>\n"
    svg = re.sub(r'<svg width="[^"]*" height="[^"]*"', f'<svg width="{wmm:.2f}mm" height="{hmm:.2f}mm"', svg, count=1)
    svg = svg.replace('version="1.2" baseProfile="tiny"', 'version="1.1"')
    tmp = svg_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(svg)
    os.replace(tmp, svg_path)
    # PDF: una página del tamaño de la zona, sin márgenes
    tmp = pdf_path + ".tmp"
    pw = QPdfWriter(tmp)
    pw.setResolution(int(round(VEC_PPM * 25.4)))
    pw.setPageLayout(QPageLayout(QPageSize(QSizeF(wmm, hmm), QPageSize.Millimeter, z.get("name", "Zona")),
                                 QPageLayout.Portrait, QMarginsF(0, 0, 0, 0)))
    pw.setTitle(z.get("name", "Zona"))
    p = QPainter(pw)
    _paint_zone_vector(p, g, piece, z, clip=True)
    p.end()
    os.replace(tmp, pdf_path)


def out_dir(cfg_dir: str, doc: dict, g: dict) -> str:
    d = os.path.join(cfg_dir, "fashion", "dtf", doc["id"], g["id"])
    os.makedirs(d, exist_ok=True)
    return d


def export_zones(cfg_dir: str, doc: dict, g: dict, pieces: list, selected: list[str] | None = None,
                 dpi: float = DPI, folder: str | None = None) -> list[dict]:
    """Escribe un PNG por zona (las de `selected`, o todas) y devuelve las zonas con `path`, `size_mm` y `dpi`."""
    folder = folder or out_dir(cfg_dir, doc, g)
    os.makedirs(folder, exist_ok=True)
    by_id = {p["id"]: p for p in pieces}
    out = []
    for z in zones(g, pieces):
        if selected is not None and z["id"] not in selected:
            continue
        piece = by_id[z["piece"]]
        img = render_zone(g, piece, z, dpi)
        path = os.path.join(folder, f"{z['id']}.png")
        tmp = path + ".tmp.png"
        if not img.save(tmp, "PNG"):
            raise OSError(f"No se pudo escribir {path}")
        os.replace(tmp, path)
        z.update(path=path, size_mm=[round(z["bbox"][2] - z["bbox"][0], 1), round(z["bbox"][3] - z["bbox"][1], 1)],
                 position=position(z, piece), where=describe_position(z, piece))
        if zone_is_vector(g, z):              # además en vectores, al mismo tamaño y con los mismos límites
            base = os.path.splitext(path)[0]
            write_zone_vector(g, piece, z, base + ".svg", base + ".pdf")
            z.update(svg=base + ".svg", pdf=base + ".pdf")
        out.append(z)
    return out


# ------------------------------------------------------------------ trabajo de DTF

def open_jobs(cfg_dir: str) -> list[dict]:
    """Trabajos de DTF que siguen abiertos (resúmenes de su almacén), el más reciente primero."""
    import dtf.model as DM
    from dtf.store import STORE
    return [j for j in STORE.list_projects(cfg_dir) if j.get("status", "draft") in DM.OPEN_STATUSES]


def send(cfg_dir: str, doc: dict, g: dict, defn: dict, selected: list[str] | None = None, job_id: str | None = None,
         job_name: str = "", qty: int = 1, dpi: float = DPI) -> tuple[dict, list[dict]]:
    """Exporta las zonas y las añade a un trabajo de DTF (el de `job_id` o uno nuevo con `job_name`), lo guarda y
    devuelve (trabajo, zonas). Una zona que ya estaba en el trabajo actualiza su ficha; no se duplica."""
    import dtf.model as DM
    from dtf.store import STORE
    import fashion_doc as FD
    pieces = FD.garment_pieces(g, defn)
    zs = export_zones(cfg_dir, doc, g, pieces, selected, dpi)
    if not zs:
        raise ValueError("Esta prenda no tiene arte que imprimir.")
    if job_id:
        job = STORE.load(cfg_dir, job_id)
    else:
        job = DM.new_job(job_name.strip() or f"{doc.get('name', 'Fashion')} · {g['name']}")
    for z in zs:
        origin = {"kind": "fashion", "project": doc["id"], "project_name": doc.get("name", ""), "garment": g["id"],
                  "garment_name": g["name"], "model": g["garment"], "size": g["size"], "piece": z["piece"],
                  "zone": z["id"], "position": z["position"]}
        d = DM.add_design(job, z["path"], module="fashion", size_mm=z["size_mm"], qty=qty, origin=origin,
                          name=f"{g['name']} · {z['name']}")
        # ya estaba: el archivo se acaba de rehacer, así que su ficha pasa a la versión nueva
        d = DM.set_design(job, d["id"], size_mm=z["size_mm"], qty=qty, notes=z["where"])
        d["origin"] = origin                                   # set_design conserva el origen de antes
        DM.accept_change(job, d["id"])
        z["design"] = d["id"]
    STORE.save(cfg_dir, job)
    return job, zs

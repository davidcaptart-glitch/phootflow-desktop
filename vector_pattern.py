"""VECTOR: patrón sin costura como relleno, editable después (QtGui sin ventanas).

- El relleno es {"type": "pattern", "id", "name", "tile", "arr", "scale", "angle", "dx", "dy"[, "opacity"]}. `tile` =
  {x, y, w, h, children, sig}: la baldosa y su dibujo (nodos normales). Va dentro del relleno, así que copiar, guardar,
  exportar o llevarlo a otro documento no necesita nada aparte. Como los degradados, nunca se cambia en su sitio.
- Lo que sobresale de la baldosa por un lado entra por el contrario: por eso no se ven las juntas.
- El motivo es un **grupo normal del dibujo** con `g["pattern_src"]` = {id, x, y, w, h, arr}: se edita como cualquier
  grupo y `sync` (al cerrar cada paso del historial, como los símbolos) pone al día todos los rellenos con ese patrón en
  el mismo paso. Si se borra el motivo, los rellenos siguen; «Editar el patrón» lo vuelve a poner.
- Medidas en unidades del objeto, desde la esquina de su caja: el patrón va con él y no se estira al cambiar su forma.
- `arr`: grid (en fila), brick (cada fila, media baldosa corrida), drop (cada columna, media baldosa bajada).
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
from collections import OrderedDict

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QBrush, QImage, QPainter

import vector_geom as VG
import vector_model as VM
import vector_paint as VP

ARRS = (("grid", "En fila"), ("brick", "Ladrillo"), ("drop", "Medio salto"))
MAX_CELLS = 20000            # más repeticiones a la vez: la baldosa va como imagen también en el PDF
_TILES: OrderedDict = OrderedDict()   # (firma, reparto, ancho, alto) → QImage
_TILES_PX = 40_000_000


# ------------------------------------------------------------------ la baldosa

def _strip(x):
    if isinstance(x, dict):
        return {k: _strip(v) for k, v in x.items() if k != "id"}
    return [_strip(v) for v in x] if isinstance(x, list) else x


def make_tile(x, y, w, h, children, clip: bool = False) -> dict:
    """`clip`: lo que sale de la baldosa no se ve (los <pattern> de SVG) en vez de entrar por el otro lado."""
    t = {"x": float(x), "y": float(y), "w": max(0.01, float(w)), "h": max(0.01, float(h)),
         "children": copy.deepcopy(children)}
    if clip:
        t["clip"] = True
    t["sig"] = hashlib.sha1(json.dumps(_strip(t), sort_keys=True).encode()).hexdigest()[:16]
    return t


def make(pid: str, name: str, tile: dict, arr: str = "grid", **kw) -> dict:
    return VP.normalize(dict({"type": "pattern", "id": pid, "name": name, "tile": tile, "arr": arr}, **kw))


def _leaf_pad(n: dict, m) -> float:
    st = n.get("style") or {}
    d = VG.decompose(m)
    k = max(abs(d["sx"]), abs(d["sy"]))
    pad = float(st.get("stroke_w", 0) or 0) * k * (2 if st.get("join", "miter") == "miter" else 0.5) if st.get("stroke") else 0.0
    for f in n.get("fx") or ():
        pad += (abs(f.get("dx", 0)) + abs(f.get("dy", 0)) + 3 * abs(f.get("blur", 0)) + abs(f.get("spread", 0)))
    return pad


def content_box(children) -> tuple | None:
    """Caja de lo dibujado, con sus trazos y efectos."""
    box, pad = None, 0.0

    def rec(n, m):
        nonlocal pad
        mm = VG.mul(m, n.get("transform", VM.IDENTITY))
        pad = max(pad, _leaf_pad(n, mm))
        for c in n.get("children", ()):
            rec(c, mm)
    for c in children:
        if c.get("visible", True):
            box = VG.union(box, VG.node_bbox(c, VM.IDENTITY))
            rec(c, VM.IDENTITY)
    return None if box is None else (box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad)


def offsets(pat: dict, region) -> list[tuple[float, float]]:
    """Desplazamientos de cada repetición que toca `region` (x0, y0, x1, y1 en el espacio de la baldosa)."""
    t, arr = pat["tile"], pat.get("arr", "grid")
    b = (t["x"], t["y"], t["x"] + t["w"], t["y"] + t["h"]) if t.get("clip") else content_box(t["children"])
    if b is None:
        return []
    w, h = t["w"], t["h"]
    out = []
    if arr == "drop":
        for i in range(math.floor((region[0] - b[2]) / w), math.ceil((region[2] - b[0]) / w) + 1):
            o = (i % 2) * h / 2
            for j in range(math.floor((region[1] - b[3] - o) / h), math.ceil((region[3] - b[1] - o) / h) + 1):
                out.append((i * w, j * h + o))
    else:
        for j in range(math.floor((region[1] - b[3]) / h), math.ceil((region[3] - b[1]) / h) + 1):
            o = (j % 2) * w / 2 if arr == "brick" else 0.0
            for i in range(math.floor((region[0] - b[2] - o) / w), math.ceil((region[2] - b[0] - o) / w) + 1):
                out.append((i * w + o, j * h))
    return [(dx, dy) for dx, dy in out if b[0] + dx < region[2] and b[2] + dx > region[0]
            and b[1] + dy < region[3] and b[3] + dy > region[1]]


def period(pat: dict) -> tuple[float, float]:
    """Lo que se repite tal cual en horizontal y en vertical (dos filas en ladrillo, dos columnas en medio salto)."""
    t, arr = pat["tile"], pat.get("arr", "grid")
    return t["w"] * (2 if arr == "drop" else 1), t["h"] * (2 if arr == "brick" else 1)


def matrix(pat: dict, box) -> list[float]:
    """Del espacio de la baldosa al del objeto (`box` = la caja de su geometría)."""
    t = pat["tile"]
    a, s = math.radians(pat["angle"]), pat["scale"]
    R = [math.cos(a) * s, math.sin(a) * s, -math.sin(a) * s, math.cos(a) * s, box[0] + pat["dx"], box[1] + pat["dy"]]
    return VG.mul(R, VG.translate(-t["x"], -t["y"]))


def _region(m, rect: QRectF) -> tuple:
    import vector_render as VR
    r = VR.qtransform(VG.inv(m)).mapRect(rect)
    return r.left(), r.top(), r.right(), r.bottom()


# ------------------------------------------------------------------ pintar

def runs(tile: dict) -> list[list]:
    """Cada objeto de la baldosa (con los que recorta) por separado: primero el fondo en todas las repeticiones, luego lo de
    encima. Si no, el fondo de una baldosa taparía lo que sobresale de la vecina."""
    if tile.get("clip"):
        return [tile["children"]]
    out: list[list] = []
    for c in tile["children"]:
        if c.get("clip") and out:
            out[-1].append(c)
        else:
            out.append([c])
    return out


def _paint_children(p: QPainter, pat: dict, offs) -> None:
    import vector_compose as VCP
    import vector_render as VR
    t = pat["tile"]
    for run in runs(t):
        for dx, dy in offs:
            p.save()
            p.translate(dx, dy)
            if t.get("clip"):
                p.setClipRect(QRectF(t["x"], t["y"], t["w"], t["h"]), Qt.IntersectClip)
            VCP.paint_children(p, run, pat.get("opacity", 1.0), None, VR.paint_node)
            p.restore()


def tile_image(pat: dict, W: int, H: int) -> QImage:
    """La repetición completa (`period`) a W × H px; repetida, no tiene juntas."""
    t = pat["tile"]
    key = (t["sig"], pat.get("arr", "grid"), pat.get("opacity", 1.0), W, H)
    img = _TILES.get(key)
    if img is not None:
        _TILES.move_to_end(key)
        return img
    pw, ph = period(pat)
    img = QImage(W, H, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    p.scale(W / pw, H / ph)
    p.translate(-t["x"], -t["y"])
    _paint_children(p, pat, offsets(pat, (t["x"], t["y"], t["x"] + pw, t["y"] + ph)))
    p.end()
    _TILES[key] = img
    while len(_TILES) > 1 and sum(i.width() * i.height() for i in _TILES.values()) > _TILES_PX:
        _TILES.popitem(last=False)
    return img


def paint(p: QPainter, path, pat: dict, box) -> None:
    """Rellena `path` (coordenadas del objeto) con el patrón. En pantalla y PNG, con la baldosa a la resolución a la que se
    va a ver; en PDF y cuando se ve muy grande, con el propio dibujo recortado (sigue siendo vector)."""
    import vector_compose as VCP
    import vector_render as VR
    m = matrix(pat, box)
    pw, ph = period(pat)
    T = VR.qtransform(m) * p.deviceTransform()
    kx, ky = math.hypot(T.m11(), T.m12()), math.hypot(T.m21(), T.m22())
    raster = VCP.is_raster_device(p)
    rect = path.boundingRect()
    if p.hasClipping():
        rect = rect.intersected(p.clipBoundingRect())
    if raster:                                                 # solo lo que cae en la imagen
        inv, ok = p.deviceTransform().inverted()
        if ok:
            d = p.device()
            rect = rect.intersected(inv.mapRect(QRectF(0, 0, d.width(), d.height()).adjusted(-2, -2, 2, 2)))
    if rect.isEmpty():
        return
    reg = _region(m, rect)
    cells = (reg[2] - reg[0]) * (reg[3] - reg[1]) / (pat["tile"]["w"] * pat["tile"]["h"])
    big = max(pw * kx, ph * ky) > 1500
    if (big or not raster) and cells < MAX_CELLS:
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        p.setTransform(VR.qtransform(m), True)
        _paint_children(p, pat, offsets(pat, reg))
        p.restore()
        return
    if not raster:
        kx = ky = max(kx, ky, 300 / 72)
    # par: el borde de la media baldosa (ladrillo, medio salto) cae justo entre dos píxeles y no se ve una raya
    W, H = (max(2, min(2048, 2 * math.ceil(v / 2 - 1e-6))) for v in (pw * kx, ph * ky))
    br = QBrush(tile_image(pat, W, H))
    t = pat["tile"]
    br.setTransform(VR.qtransform(VG.mul(VG.mul(m, VG.translate(t["x"], t["y"])), VG.scale(pw / W, ph / H))))
    p.save()
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.fillPath(path, br)
    p.restore()


def swatch(pat: dict, w: int, h: int) -> QImage:
    """Muestra para botones y listas: algo más de una repetición."""
    from PySide6.QtGui import QPainterPath
    img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    pw, ph = period(pat)
    one = dict(pat, scale=min(w / pw, h / ph) / 1.5, angle=0.0, dx=0.0, dy=0.0)
    path = QPainterPath()
    path.addRect(0, 0, w, h)
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    paint(p, path, one, (0, 0, w, h))
    p.end()
    return img


# ------------------------------------------------------------------ en el documento (con deshacer)

def sources(doc: dict, pid: str | None = None) -> list[dict]:
    return [n for n in VM.flat(doc["root"]) if n.get("pattern_src") and (pid is None or n["pattern_src"]["id"] == pid)]


def users(doc: dict, pid: str | None = None) -> list[dict]:
    return [n for n in VM.flat(doc["root"]) if VP.is_pattern((n.get("style") or {}).get("fill"))
            and (pid is None or n["style"]["fill"]["id"] == pid)]


def _from_source(g: dict) -> dict:
    s = g["pattern_src"]
    return make(s["id"], g.get("name") or "Patrón", make_tile(s["x"], s["y"], s["w"], s["h"], g["children"], bool(s.get("clip"))),
                s.get("arr", "grid"))


def patterns(doc: dict) -> list[dict]:
    """Los patrones del documento (los que tienen motivo o se usan), cada uno con su relleno de partida."""
    out = {}
    for n in users(doc):
        f = n["style"]["fill"]
        out.setdefault(f["id"], dict(f, scale=1.0, angle=0.0, dx=0.0, dy=0.0, opacity=1.0))
    for g in sources(doc):
        out[g["pattern_src"]["id"]] = _from_source(g)
    return sorted(out.values(), key=lambda f: f["name"].lower())


def fit_box(children) -> tuple:
    """La baldosa de partida: la caja de lo dibujado (sin contar el grosor de los trazos)."""
    box = None
    for c in children:
        if c.get("visible", True):
            box = VG.union(box, VG.node_bbox(c, VM.IDENTITY))
    x0, y0, x1, y1 = box or (0, 0, 10, 10)
    return x0, y0, max(0.01, x1 - x0), max(0.01, y1 - y0)


def create(tx, doc: dict, ids, name: str = "") -> str | None:
    """Lo elegido pasa a ser el motivo de un patrón nuevo (agrupado si hace falta). → id del grupo."""
    import vector_ops as VO
    ids = list(ids)
    if not ids:
        return None
    n = VM.find(doc, ids[0])[0] if len(ids) == 1 else None
    plain = n is not None and n.get("type") == "group" and not (n.get("layer") or n.get("symbol") or n.get("pattern_src"))
    gid = ids[0] if plain else VO.group(tx, doc, ids)
    if gid is None:
        return None
    g = VM.find(doc, gid)[0]
    x, y, w, h = fit_box(g["children"])
    tx.set(g, "name", (name or "").strip() or VM.unique_name([f["name"] for f in patterns(doc)], "Patrón"))
    tx.set(g, "pattern_src", {"id": VM.new_id("pt"), "x": x, "y": y, "w": w, "h": h, "arr": "grid"})
    return gid


def fill(tx, doc: dict, ids, pat: dict) -> int:
    """Rellena lo elegido con el patrón (no el propio motivo). → cuántos objetos."""
    import vector_ops as VO
    own = {n["id"] for g in sources(doc, pat["id"]) for n, _, _ in VM.walk(g)}
    k = 0
    for n in VO.leaves(doc, ids):
        if n["id"] in own or n.get("type") in ("line", "image", "raster"):
            continue
        tx.set(n, "style", dict(n.get("style") or {}, fill=pat))
        k += 1
    return k


def set_use(tx, doc: dict, ids, **kw) -> int:
    """Escala, giro, desplazamiento de los rellenos con patrón de lo elegido."""
    import vector_ops as VO
    k = 0
    for n in VO.leaves(doc, ids):
        f = (n.get("style") or {}).get("fill")
        if VP.is_pattern(f):
            tx.set(n, "style", dict(n["style"], fill=VP.normalize(dict(f, **kw))))
            k += 1
    return k


def set_tile(tx, doc: dict, pid: str, fit: bool = False, **kw) -> None:
    """Medida de la baldosa y reparto (x, y, w, h, arr) para todo lo que usa el patrón."""
    src = sources(doc, pid)
    cur = next((f for f in patterns(doc) if f["id"] == pid), None)
    if cur is None:
        return
    t = cur["tile"]
    if fit:
        kw.update(zip("xywh", fit_box(t["children"])))
    new = {k: kw.get(k, t[k]) for k in "xywh"}
    arr = kw.get("arr", cur["arr"])
    for g in src:
        tx.set(g, "pattern_src", dict(g["pattern_src"], arr=arr, **new))
    _spread(tx, doc, make(pid, cur["name"], make_tile(new["x"], new["y"], new["w"], new["h"], t["children"], bool(t.get("clip"))), arr))


def _spread(tx, doc: dict, pat: dict) -> int:
    k = 0
    for n in users(doc, pat["id"]):
        f = n["style"]["fill"]
        if (f["tile"].get("sig"), f["arr"], f["name"]) != (pat["tile"]["sig"], pat["arr"], pat["name"]):
            tx.set(n, "style", dict(n["style"], fill=dict(f, tile=pat["tile"], arr=pat["arr"], name=pat["name"])))
            k += 1
    return k


def place_source(tx, doc: dict, pid: str, layer_id: str | None, x: float, y: float) -> str | None:
    """Vuelve a poner el motivo en el dibujo (centrado en x, y) para editarlo. → id del grupo."""
    import vector_ops as VO
    pat = next((f for f in patterns(doc) if f["id"] == pid), None)
    if pat is None:
        return None
    t = pat["tile"]
    g = VM.group([VM.clone(c) for c in t["children"]], name=pat["name"])
    g["pattern_src"] = {"id": pid, "x": t["x"], "y": t["y"], "w": t["w"], "h": t["h"], "arr": pat["arr"]}
    if t.get("clip"):
        g["pattern_src"]["clip"] = True
    lay = VM.find(doc, layer_id)[0] if layer_id else None
    if lay is None or lay.get("type") != "group":
        lay = VM.layers(doc)[-1]
    lx, ly = VG.apply(VG.inv(VG.world_matrix(doc, lay["id"])), x, y)
    g["transform"] = VG.translate(lx - t["x"] - t["w"] / 2, ly - t["y"] - t["h"] / 2)
    return VO.add_node(tx, doc, g, lay["id"])


def sync(tx, doc: dict) -> list[dict]:
    """Si en el paso cambió un motivo, sus rellenos se ponen al día en el mismo paso. → los patrones cambiados."""
    src = [n for n, _ in VM.special(tx, doc) if n.get("pattern_src")] if tx.ops else []
    if not src:
        return []
    put = [op[3] for op in tx.ops if op[0] == "ins"] + [x for op in tx.ops if op[0] == "list" for x in op[3]]
    new = {id(n) for x in put if isinstance(x, dict) for n, _, _ in VM.walk(x)}
    seen = {}
    for g in sorted(src, key=lambda g: id(g) in new):          # un motivo duplicado es un patrón nuevo, aparte
        s = g["pattern_src"]
        if s["id"] in seen and id(g) in new:
            tx.set(g, "pattern_src", dict(s, id=VM.new_id("pt")))
            tx.set(g, "name", VM.unique_name([f["name"] for f in patterns(doc)], "Patrón"))
        seen[g["pattern_src"]["id"]] = g
    out = []
    for g in src:
        pat = _from_source(g)
        if _spread(tx, doc, pat):
            out.append(pat)
    return out


def install(history, doc_of, changed=None) -> None:
    """Engancha `sync` al historial antes que los símbolos (un motivo o un relleno pueden estar dentro de una copia)."""
    if getattr(history, "_patterns_hook", False):
        return

    def hook(tx):
        doc = doc_of()
        pats = sync(tx, doc) if doc is not None else []
        if pats and changed:
            changed(pats)
    history.before_commit.insert(0, hook)
    history._patterns_hook = True


# ------------------------------------------------------------------ SVG

ATTR = "data-pf-pattern"


def to_svg(pat: dict, pid: str, box, node_svg) -> str:
    """<pattern> normal (otros programas lo ven igual) con lo exacto en `data-pf-pattern`. `node_svg(nodo, sufijo)` → texto."""
    from xml.sax.saxutils import quoteattr
    t = pat["tile"]
    pw, ph = period(pat)
    f = lambda v: f"{v:.6g}"  # noqa: E731
    m = " ".join(f(v) for v in matrix(pat, box))
    body = ""
    for run in runs(t):
        for i, (dx, dy) in enumerate(offsets(pat, (t["x"], t["y"], t["x"] + pw, t["y"] + ph))):
            body += f'<g transform="translate({f(dx)} {f(dy)})">' + "".join(node_svg(c, f"-{pid}-{i}") for c in run) + "</g>"
    op = f' opacity="{f(pat["opacity"])}"' if pat.get("opacity", 1.0) < 0.999 else ""
    return (f'<pattern id="{pid}" patternUnits="userSpaceOnUse" x="{f(t["x"])}" y="{f(t["y"])}" width="{f(pw)}" height="{f(ph)}" '
            f'patternTransform="matrix({m})" {ATTR}={quoteattr(json.dumps(pat, ensure_ascii=False, separators=(",", ":")))}>'
            f'<g{op}>{body}</g></pattern>')


def from_svg(children, x, y, w, h, m, box, pid: str, opacity: float = 1.0) -> dict | None:
    """Un <pattern> de otro programa: su contenido, la baldosa y su matriz (la inclinación se pierde)."""
    if w <= 0 or h <= 0 or not children:
        return None
    d = VG.decompose(m)
    s = (abs(d["sx"]) + abs(d["sy"])) / 2 or 1.0
    ax, ay = VG.apply(m, x, y)
    return make(VM.new_id("pt"), pid or "Patrón", make_tile(x, y, w, h, children, clip=True), "grid", scale=s,
                angle=math.degrees(math.atan2(m[1], m[0])), dx=ax - box[0], dy=ay - box[1], opacity=opacity)

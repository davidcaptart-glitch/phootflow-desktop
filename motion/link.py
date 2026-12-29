"""Dibujos de Vector, SVG y diseños de Graphics dentro de MOTION: enlazados y por capas (QtGui, sin ventanas).

Lo traído es un grupo con `link` = {kind, orig, sheet, sheet_name, sig} y dentro una capa por pieza, cada una con
`piece` = {id, sig, pos, rot, op, hidden}: cómo estaba en el original la última vez. El original nunca se toca y nada se
actualiza solo: `check` dice si ha cambiado y `refresh` trae lo nuevo **sobre** lo que hay, sin perder movimientos, puntos
ni lo que se haya cambiado aquí.

- Vector: una pieza por objeto suelto de cada capa. Lo que solo se ve bien junto (recortes, fusiones, máscaras…) va entero.
- Lo que lleva pintura o fotos dentro de un dibujo entra como imagen, en `motion/traido`: así tampoco cambia solo.
- `read` puede tardar: en un hilo.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
from dataclasses import dataclass, field
from fractions import Fraction as F

import motion.model as M
import motion.moves as MV
import motion.ops as O

KINDS = {"vector": ("Dibujo de Vector", "vector"), "graphics": ("Diseño de Graphics", "graphics"), "svg": ("Dibujo SVG", "vector")}
EXTS = {".pfvector": "vector", ".svg": "svg", ".json": "graphics"}
MAX_PIECES = 60
LOOK = 1024                   # a cuánto se pinta una pieza para saber qué sitio ocupa
_LOOSE = ("id", "x", "y", "w", "h", "rot", "opacity", "hidden", "locked", "name", "anim", "group")


@dataclass
class Piece:
    id: str
    name: str
    kind: str
    content: dict
    w: float
    h: float
    pos: list
    rot: float = 0.0
    op: float = 1.0
    hidden: bool = False
    box: list | None = None
    cut: list | None = None
    move: dict | None = None
    sig: str = ""

    def meta(self) -> dict:
        return {"id": self.id, "sig": self.sig, "pos": list(self.pos), "rot": self.rot, "op": self.op, "hidden": self.hidden}


@dataclass
class Source:
    kind: str
    orig: str
    sheet: str
    sheet_name: str
    name: str
    w: float
    h: float
    pieces: list = field(default_factory=list)
    sig: str = ""
    whole: bool = False       # tenía demasiadas piezas y viene de una

    def link(self) -> dict:
        return {"kind": self.kind, "orig": self.orig, "sheet": self.sheet, "sheet_name": self.sheet_name, "sig": self.sig,
                "order": [p.id for p in self.pieces]}


def kind_of(path: str) -> str:
    return EXTS.get(os.path.splitext(str(path))[1].lower(), "")


def _hash(v) -> str:
    return hashlib.sha256(json.dumps(v, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:24]


def body_sig(c: dict) -> str:
    """Huella de lo que pinta una capa; sin su sitio, su giro ni su nombre."""
    skip = _LOOSE if c["kind"] == "el" else ()
    size = [round(float(c[k]), 2) for k in ("w", "h")]
    box = [round(float(v), 2) for v in c.get("box") or ()] if c["kind"] == "node" else []
    cut = [[round(float(a), 2) for a in p] for p in c.get("cut") or ()]
    return _hash([c["kind"], size, box, cut, {k: v for k, v in c["content"].items() if k not in skip}])


# ------------------------------------------------------------------ leer el original
def _open(path: str, kind: str) -> dict:
    name = os.path.basename(path)
    if not os.path.isfile(path):
        raise M.MotionError(f"No se encuentra «{name}».")
    try:
        if kind == "graphics":
            import graphics_engine as G
            return G.load(path)
        import vector_model as VM
        if kind == "vector":
            return VM.load(path)
        import vector_svg as VS
        with open(path, "rb") as f:
            g, rep = VS.parse_svg(f.read(), untrusted=True)
        for i, (n, _p, _d) in enumerate(VM.walk(g)):        # los ids de un SVG se inventan al leerlo: aquí, por su orden
            n["id"] = f"svg{i}"
        doc = VM.new_document(rep.width, rep.height)
        doc["artboards"][0].update(id="svg", bg="")
        doc["root"]["children"] = [g]
        return VM.normalize(doc)
    except Exception as e:  # noqa: BLE001 - dañado, de otra versión o no es de los nuestros
        import errores
        errores.report(e, accion="motion.traer")
        raise M.MotionError(f"No se puede leer «{name}».") from e


def sheets(path: str) -> list[tuple[str, str]]:
    """[(cuál, nombre)] de las mesas o páginas que tiene."""
    kind = kind_of(path)
    d = _open(path, kind)
    if kind == "graphics":
        return [(str(i), f"Página {i + 1}") for i in range(len(d["pages"]))]
    return [(a["id"], a.get("name") or f"Mesa {i + 1}") for i, a in enumerate(d["artboards"])]


def _inks(color) -> bool:
    from PySide6.QtGui import QColor
    s = str(color or "")
    return bool(s) and (int(s[7:9], 16) > 0 if len(s) == 9 and s[0] == "#" else QColor(s).isValid())


def _back(color, w: float, h: float, hidden: bool) -> list[Piece]:
    """El fondo de la hoja, como una capa más."""
    if not _inks(color):
        return []
    import graphics_engine as G
    el = G.shape_el({"w": w, "h": h}, "rect", x=0.0, y=0.0, w=w, h=h, fill=str(color), stroke_w=0.0)
    return [Piece("bg", "Fondo", "el", el, w, h, [w / 2, h / 2], hidden=hidden)]


def read(path: str, sheet: str = "", cfg: str = "") -> Source:
    """El original, hecho piezas. `sheet` = la mesa o la página (vacío: la primera, o la que estaba a la vista)."""
    path, kind = os.path.abspath(path), kind_of(path)
    if not kind:
        raise M.MotionError(f"«{os.path.basename(path)}» no es un dibujo de Vector ni un diseño de Graphics.")
    d = _open(path, kind)
    try:
        src = _graphics(d, path, sheet) if kind == "graphics" else _vector(d, path, kind, sheet, cfg)
    except (KeyError, TypeError, ValueError, AttributeError, IndexError) as e:
        import errores
        errores.report(e, accion="motion.traer")
        raise M.MotionError(f"No se puede leer «{os.path.basename(path)}».") from e
    if not any(p.id != "bg" for p in src.pieces):
        raise M.MotionError(f"En «{src.name}» no hay nada a la vista que traer.")
    for p in src.pieces:
        p.sig = body_sig({"kind": p.kind, "w": p.w, "h": p.h, "box": p.box, "cut": p.cut, "content": p.content})
    src.sig = _hash([round(src.w, 2), round(src.h, 2), [p.meta() for p in src.pieces]])
    return src


# ------------------------------------------------------------------ Graphics
def _cut(el: dict, W: float, H: float) -> list | None:
    """La hoja, vista desde el elemento, si el elemento se sale: fuera de ella no se enseña."""
    r = math.radians(float(el.get("rot") or 0))
    c, s = math.cos(r), math.sin(r)
    w, h = float(el["w"]), float(el["h"])
    cx, cy = el["x"] + w / 2, el["y"] + h / 2
    pts = [(cx + c * x - s * y, cy + s * x + c * y) for x, y in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))]
    if all(-1 <= x <= W + 1 and -1 <= y <= H + 1 for x, y in pts):
        return None
    return [[c * (x - cx) + s * (y - cy) + w / 2, -s * (x - cx) + c * (y - cy) + h / 2] for x, y in ((0, 0), (W, 0), (W, H), (0, H))]


def _graphics(d: dict, path: str, sheet: str) -> Source:
    import graphics_engine as G
    views = G.page_views(d)
    i = int(sheet) if str(sheet).isdigit() else int(d.get("page") or 0)
    i = max(0, min(i, len(views) - 1))
    v = views[i]
    W, H = float(v["w"]), float(v["h"])
    out = _back(v.get("bg"), W, H, False)
    for el in v["elements"]:
        if el.get("guide") or el.get("type") not in M.CONTENT:
            continue
        w, h = float(el["w"]), float(el["h"])
        out.append(Piece(str(el["id"]), M.layer_name({"kind": "el", "name": str(el.get("name") or ""), "content": el}), "el",
                         copy.deepcopy(el), w, h, [el["x"] + w / 2, el["y"] + h / 2], float(el.get("rot") or 0),
                         M.clean_value("op", el.get("opacity", 1.0)), bool(el.get("hidden")), cut=_cut(el, W, H),
                         move=MV.from_graphics(el.get("anim") or "")))
    name = str(d.get("name") or "").strip() or os.path.splitext(os.path.basename(path))[0]
    return Source("graphics", path, str(i), f"Página {i + 1}" if len(views) > 1 else "", name, W, H, out)


# ------------------------------------------------------------------ Vector
_TOGETHER = ("mask", "clip", "symmetry", "warp", "weave", "fx", "pattern_src")


def _plain(n: dict) -> bool:
    """¿Se puede abrir este grupo sin que cambie lo que se ve?"""
    import vector_compose as VCP
    return n.get("type") == "group" and float(n.get("opacity", 1.0)) > .999 and VCP.blend_of(n) == "normal" and not any(n.get(k) for k in _TOGETHER)


def _free_kids(kids: list) -> bool:
    import vector_compose as VCP
    return not any(k.get("clip") or VCP.blend_of(k) != "normal" for k in kids)


def _seen(kids) -> list:
    return [k for k in kids if k.get("visible", True)]


def _split(doc: dict) -> tuple[list, bool]:
    """([(nodo, matriz de sus grupos)], si viene entero por tener demasiadas piezas)."""
    import vector_geom as VG
    import vector_model as VM
    every = VM.out_layers(doc)
    tops = _seen(every)
    whole = VM.group(every, name=doc.get("name") or "Dibujo")
    whole["id"] = "all"
    one = [(whole, VM.IDENTITY)]
    if not _free_kids(every):
        return one, False
    out = []
    for lay in tops:
        n, m = lay, VM.IDENTITY
        while True:                                    # un grupo que solo lleva otro dentro no es una pieza
            kids = _seen(n.get("children", ())) if n.get("type") == "group" else []
            if not kids or not _plain(n) or not _free_kids(n["children"]):
                if kids or n.get("type") != "group":
                    out.append((n, m))
                break
            m = VG.mul(m, n.get("transform") or VM.IDENTITY)
            if len(kids) == 1:
                n = kids[0]
                continue
            out += [(k, m) for k in kids]
            break
    return (one, True) if len(out) > MAX_PIECES else (out, False)


def _paint(node: dict, x: float, y: float, w: float, h: float, k: float):
    from PySide6.QtGui import QImage, QPainter

    import vector_render as VR
    img = QImage(max(1, math.ceil(w * k)), max(1, math.ceil(h * k)), QImage.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
    p.scale(k, k)
    p.translate(-x, -y)
    VR.paint_node(p, node)
    p.end()
    return img


def _ink_box(node: dict, ab: dict) -> list | None:
    """[x, y, w, h] de lo que se ve de la pieza dentro de su mesa, con sombras y todo; None si nada."""
    import numpy as np
    x, y, w, h = (float(ab[k]) for k in ("x", "y", "w", "h"))
    k = LOOK / max(w, h)
    img = _paint(node, x, y, w, h, k)
    a = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine() // 4, 4)[:, :img.width(), 3] > 0
    xs, ys = np.flatnonzero(a.any(0)), np.flatnonzero(a.any(1))
    if not len(xs):
        return None
    x0, y0, x1, y1 = max(0, xs[0] - 1) / k, max(0, ys[0] - 1) / k, min(w, (xs[-1] + 2) / k), min(h, (ys[-1] + 2) / k)
    if min(w, h) >= 64:        # a píxeles enteros del dibujo: quieta, sale tan nítida como allí
        x0, y0, x1, y1 = math.floor(x0), math.floor(y0), min(w, math.ceil(x1)), min(h, math.ceil(y1))
    return [x + x0, y + y0, max(.01, x1 - x0), max(.01, y1 - y0)]


def _has_pixels(node: dict) -> bool:
    import vector_model as VM
    return any(n.get("type") in ("raster", "image") or (n.get("mask") or {}).get("type") == "raster" for n, _p, _d in VM.walk(node))


def _own_pixels(node: dict) -> tuple[dict, list]:
    """La pieza con otros ids: así lee sus pinturas del disco y no las que Vector tenga abiertas a medias."""
    import vector_model as VM
    c, ids = VM.clone(node), []
    for n, _p, _d in VM.walk(c):
        for q in (n, n.get("mask") if isinstance(n.get("mask"), dict) else None):
            if q and q.get("type") == "raster":
                q.pop("pix_of", None)
                ids.append(q["id"])
    return c, ids


def _picture(node: dict, box: list, cfg: str) -> dict:
    """Una pieza con píxeles, como PNG: {type: image…}."""
    import graphics_engine as G
    long = max(box[2], box[3])
    img = _paint(node, *box, min(4096.0, max(1600.0, 2 * long)) / long)
    raw = hashlib.sha256(bytes(img.constBits())).hexdigest()[:24]
    folder = os.path.join(cfg, "motion", "traido")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, raw + ".png")
    if not os.path.isfile(path):
        tmp = path + ".tmp.png"
        if not img.save(tmp, "PNG"):
            raise M.MotionError("No se ha podido guardar una de las piezas: ¿queda sitio en el disco?")
        os.replace(tmp, path)
    return G.image_el({"w": box[2], "h": box[3]}, path, box[2] / box[3], x=0.0, y=0.0, w=box[2], h=box[3])


def _vector(doc: dict, path: str, kind: str, sheet: str, cfg: str) -> Source:
    import vector_geom as VG
    import vector_model as VM
    import vector_raster as VRA
    boards = doc["artboards"]
    ab = next((a for a in boards if a["id"] == sheet), boards[0])
    W, H = float(ab["w"]), float(ab["h"])
    parts, whole = _split(doc)
    out = _back(ab.get("bg"), W, H, True)              # un logo se quiere sin su papel: está, pero escondido
    for n, m in parts:
        c, ids = _own_pixels(n)
        c["transform"] = list(VG.mul(m, n.get("transform") or VM.IDENTITY))
        try:
            box = _ink_box(c, ab)
            if box is None:
                continue
            pos = [box[0] - ab["x"] + box[2] / 2, box[1] - ab["y"] + box[3] / 2]
            pc = Piece(n["id"], str(n.get("name") or ""), "node", c, box[2], box[3], pos, box=box)
            if _has_pixels(n):
                pc.kind, pc.content, pc.box = "el", _picture(c, box, cfg), None
            else:                                      # con los ids de su dibujo: los de la copia cambian cada vez
                pc.content = copy.deepcopy(n)
                pc.content["transform"] = c["transform"]
        finally:
            for i in ids:
                VRA.forget(i)
        out.append(pc)
    name = os.path.splitext(os.path.basename(path))[0]
    return Source(kind, path, ab["id"], str(ab.get("name") or "") if len(boards) > 1 else "", name, W, H, out, whole=whole)


# ------------------------------------------------------------------ ¿ha cambiado?
_READ: dict = {}               # (original, hoja) → (fecha y tamaño, huella): sin releer lo que no se ha tocado


def _stamp(path: str):
    try:
        st = os.stat(path)
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size


def note(src: Source) -> None:
    _READ[src.orig, src.sheet] = (_stamp(src.orig), src.sig)


def look(orig: str, sheet: str, cfg: str = "") -> str:
    """La huella de como está ahora el original; «missing» si no está, «broken» si no se puede leer. En un hilo."""
    key, now = (orig, sheet), _stamp(orig)
    if now is None:
        return "missing"
    got = _READ.get(key)
    if got is None or got[0] != now:
        try:
            src = read(*key, cfg)
        except M.MotionError:
            return "broken"
        got = _READ[key] = (now, src.sig)
    return got[1]


def state(link: dict, now: str) -> str:
    """«ok», «changed», «missing» o «broken», con lo que dijo `look`."""
    return now if now in ("missing", "broken") else "ok" if now in ("", link.get("sig")) else "changed"


def check(link: dict, cfg: str = "") -> str:
    return state(link, look(link["orig"], str(link.get("sheet") or ""), cfg))


def linked(doc: dict) -> dict:
    """{(original, hoja): [grupos]} de lo que hay enlazado, en el orden en que se ve."""
    out: dict = {}
    for c in reversed(doc["layers"]):
        k = c.get("link")
        if c["kind"] == "group" and isinstance(k, dict) and k.get("kind") in KINDS and k.get("orig"):
            out.setdefault((k["orig"], str(k.get("sheet") or "")), []).append(c)
    return out


def pieces(doc: dict, gid: str) -> list[dict]:
    return [c for c in M.inside(doc, gid) if isinstance(c.get("piece"), dict)]


# ------------------------------------------------------------------ traer y poner al día (sobre el proyecto)
def _make(doc: dict, g: dict, p: Piece) -> dict:
    kw = {"box": list(p.box)} if p.box else {}
    if p.cut:
        kw["cut"] = copy.deepcopy(p.cut)
    c = O._add(doc, p.kind, p.w, p.h, g["start"], g["dur"], content=copy.deepcopy(p.content), name=p.name, parent=g["id"], piece=p.meta(), **kw)
    c["base"].update(pos=list(p.pos), rot=p.rot, op=p.op)
    c["hidden"] = p.hidden
    if p.move:
        c["moves"]["in"] = copy.deepcopy(p.move)
    return c


def add(doc: dict, src: Source, start=F(0), dur=M.LAYER_DUR) -> dict:
    g = O._add(doc, "group", src.w, src.h, start, dur, name=src.name, link=src.link())
    fit = min(doc["w"] / src.w, doc["h"] / src.h)
    k = fit if src.kind == "graphics" else max(min(1.0, fit), .4 * fit)      # un cartel llena; un logo, a su tamaño si cabe
    g["base"]["size"] = M.clean_value("size", k)
    for p in src.pieces:
        _make(doc, g, p)
    return g


def _inner(doc: dict, g: dict, parent: str) -> tuple:
    """La matriz de un grupo hecho dentro de `g`, contada desde `g`, quieta."""
    m = M.IDENTITY
    while parent and parent != g["id"]:
        c = M.find(doc, parent)
        m, parent = M.mul(M.matrix(c, 0.0, MV.REST), m), c["parent"]
    return m


def _nudge(doc: dict, g: dict, c: dict, dx: float, dy: float) -> None:
    a, b, cc, d, _e, _f = _inner(doc, g, c["parent"])
    det = a * d - b * cc
    if abs(det) > 1e-12 and (dx or dy):
        O._offset(c, (d * dx - cc * dy) / det, (a * dy - b * dx) / det)


def _bring_piece(doc: dict, g: dict, c: dict, p: Piece) -> str:
    """Pone al día una capa. «same», «changed», o «kept» si lo de dentro se cambió aquí y se respeta."""
    was, how = c["piece"], "same"
    if was.get("sig") != p.sig:
        if body_sig(c) != was.get("sig"):
            how = "kept"
        else:
            how = "changed"
            fresh = M._layer({"kind": p.kind, "w": p.w, "h": p.h, "content": copy.deepcopy(p.content), "box": p.box})
            c.update({k: fresh[k] for k in ("kind", "w", "h", "content")})
            for k, v in (("box", fresh.get("box")), ("cut", copy.deepcopy(p.cut))):
                c.pop(k, None)
                if v:
                    c[k] = v
            c["name"] = p.name if p.kind == "node" or p.content.get("type") == "text" else c["name"]
    x, y = was.get("pos") or p.pos
    moved = [p.pos[0] - x, p.pos[1] - y]
    if abs(moved[0]) + abs(moved[1]) > .01:
        _nudge(doc, g, c, *moved)
        how = "changed" if how == "same" else how
    if abs(p.rot - was.get("rot", p.rot)) > 1e-6:
        for q in [c["base"]] + c["keys"].get("rot", []):
            k = "rot" if q is c["base"] else "v"
            q[k] += p.rot - was["rot"]
        how = "changed" if how == "same" else how
    if p.op != was.get("op", p.op) and c["base"]["op"] == was["op"]:
        c["base"]["op"] = p.op
        how = "changed" if how == "same" else how
    if p.hidden != was.get("hidden", p.hidden) and c["hidden"] == was["hidden"]:
        c["hidden"] = p.hidden
        how = "changed" if how == "same" else how
    c["piece"] = p.meta()
    return how


def refresh(doc: dict, gids: list[str], src: Source) -> dict:
    """Trae el original a los grupos que lo enseñan. {new, changed, gone, kept} = cuántas capas."""
    rep = {"new": 0, "changed": 0, "gone": 0, "kept": 0}
    for n, gid in enumerate(gids):
        r = _refresh(doc, O._free(doc, gid), src)
        rep = r if n == 0 else rep
    return rep


def _refresh(doc: dict, g: dict, src: Source) -> dict:
    rep = {"new": 0, "changed": 0, "gone": 0, "kept": 0}
    old, have = g["link"], {}
    for c in pieces(doc, g["id"]):
        have.setdefault(c["piece"].get("id"), []).append(c)
    rank = {pid: i for i, pid in enumerate(old.get("order") or ())}
    mine = [rank.get(c["piece"].get("id"), -1) for c in M.children(doc, g["id"]) if isinstance(c.get("piece"), dict)]
    tidy = mine == sorted(mine)                        # ¿siguen en el orden del original, o se han cambiado aquí?
    for p in src.pieces:
        cs = have.pop(p.id, [])
        got = [_bring_piece(doc, g, c, p) for c in cs]
        for k in ("kept", "changed"):
            if k in got:
                rep[k] += 1
                break
        if not cs:
            _make(doc, g, p)
            rep["new"] += 1
    gone = {c["id"] for cs in have.values() for c in cs}
    rep["gone"] = len(have)
    doc["layers"] = [c for c in doc["layers"] if c["id"] not in gone]
    if tidy:
        rank = {p.id: i for i, p in enumerate(src.pieces)}
        kids = [c for c in M.children(doc, g["id"]) if isinstance(c.get("piece"), dict)]
        it, ids = iter(sorted(kids, key=lambda c: rank[c["piece"]["id"]])), {c["id"] for c in kids}
        doc["layers"] = [next(it) if c["id"] in ids else c for c in doc["layers"]]
    if (g["w"], g["h"]) != (src.w, src.h):             # otra medida: lo de dentro no se mueve de donde está
        a, b, cc, d, _e, _f = M.matrix(g, 0.0, MV.REST)
        dx, dy = (src.w - g["w"]) / 2, (src.h - g["h"]) / 2
        O._offset(g, a * dx + cc * dy, b * dx + d * dy)
        g["w"], g["h"] = src.w, src.h
    g["link"] = dict(old, **src.link())
    return rep


def unlink(doc: dict, gids: list[str]) -> None:
    """Se queda como está y deja de mirar el original."""
    for gid in gids:
        for c in pieces(doc, gid):
            c.pop("piece")
        O._free(doc, gid).pop("link", None)


def told(name: str, rep: dict) -> str:
    """Lo que ha pasado al actualizar, en una frase."""
    def n(k, one, many):
        return [one if rep[k] == 1 else many.format(rep[k])] if rep[k] else []
    did = n("changed", "1 capa cambiada", "{} capas cambiadas") + n("new", "1 nueva", "{} nuevas") + n("gone", "1 quitada", "{} quitadas")
    out = f"«{name}» está al día" + (": " + ", ".join(did) + "." if did else ".")
    if rep["kept"]:
        out += " Lo que cambiaste aquí se queda como lo tenías." if rep["kept"] > 1 else " La capa que cambiaste aquí se queda como la tenías."
    return out

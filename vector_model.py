"""VECTOR: modelo del documento vectorial (sin Qt).

Un documento es un dict JSON:

    {"format": "phootflow-vector", "version": 1, "name": str,
     "artboards": [{"id", "name", "x", "y", "w", "h", "bg"}],      # mesas de trabajo, en coordenadas del mundo
     "root": {"id": "root", "type": "group", "children": [capas]}, # las hijas de la raíz son las capas
     "swatches": ["#RRGGBB", ...]}

Cada nodo: id, type, name, visible, locked, opacity, transform (matriz SVG [a, b, c, d, e, f]: x' = a·x + c·y + e,
y' = b·x + d·y + f) y style (fill/stroke: "#RRGGBB[AA]" o None = sin pintura; stroke_w, cap, join, dash,
fill_rule). Tipos:

- group    children (una capa es un grupo con "layer": True)
- rect     x, y, w, h, rx          (paramétrico: no destructivo)
- ellipse  cx, cy, rx, ry
- polygon  cx, cy, rx, ry, sides, star (0 = polígono; 0..1 = radio interior de la estrella), angle
- line     x1, y1, x2, y2
- path     subs: [{"nodes": [{"p": [x, y], "i": [x, y], "o": [x, y]}], "closed": bool}]   (el de Graphics)
- image    x, y, w, h, href (ruta de archivo o data: URI)
- text     text (con saltos de línea), x, y (línea base de la primera línea, en el punto de anclaje), family, size,
           weight (100..900), italic, align (left/center/right), line_height (× el tamaño), tracking (milésimas de
           em, como en Illustrator) y, si no es 0, word_spacing (lo que se añade a cada espacio entre palabras, en milésimas
           de em: líneas justificadas que llegan de un PDF)

La geometría está en coordenadas locales del nodo; la transformación la lleva al sistema del padre.
"""
from __future__ import annotations

import copy
import json
import os
import uuid

FORMAT = "phootflow-vector"
VERSION = 1
EXT = ".pfvector"
IDENTITY = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]

SHAPES = ("rect", "ellipse", "polygon", "line", "path", "image", "text", "brush", "raster")
TYPE_NAMES = {"group": "Grupo", "rect": "Rectángulo", "ellipse": "Elipse", "polygon": "Polígono",
              "line": "Línea", "path": "Trazado", "image": "Imagen", "text": "Texto",
              "brush": "Trazo de pincel", "raster": "Pintura"}
BRUSH_KEYS = ("pts", "size", "brush")
TEXT_KEYS = ("text", "x", "y", "family", "size", "weight", "italic", "align", "line_height", "tracking")
TEXT_DEFAULTS = {"family": "Segoe UI", "size": 48.0, "weight": 400, "italic": False, "align": "left",
                 "line_height": 1.2, "tracking": 0.0}

DEFAULT_STYLE = {"fill": "#F50D8A", "stroke": None, "stroke_w": 1.0, "cap": "butt", "join": "miter",
                 "dash": [], "fill_rule": "nonzero"}

ARTBOARD_PRESETS = [
    ("A4 vertical", 793.7, 1122.5), ("A4 horizontal", 1122.5, 793.7), ("Carta", 816, 1056),
    ("Post cuadrado", 1080, 1080), ("Post vertical 4:5", 1080, 1350), ("Historia 9:16", 1080, 1920),
    ("Pantalla 16:9", 1920, 1080), ("Tarjeta 85×55 mm", 321.3, 207.9), ("Icono 512", 512, 512),
]


def new_id(prefix: str = "n") -> str:
    return f"{prefix}{uuid.uuid4().hex[:10]}"


def style(**kw) -> dict:
    s = copy.deepcopy(DEFAULT_STYLE)
    s.update(kw)
    return s


def _node(kind: str, name: str = "", st: dict | None = None, **geo) -> dict:
    n = {"id": new_id(), "type": kind, "name": name or TYPE_NAMES.get(kind, kind), "visible": True,
         "locked": False, "opacity": 1.0, "transform": list(IDENTITY)}
    if kind != "group":
        n["style"] = st if st is not None else style()
    n.update(geo)
    return n


def group(children: list | None = None, name: str = "", layer: bool = False) -> dict:
    g = _node("group", name or ("Capa" if layer else "Grupo"), children=children or [])
    if layer:
        g["layer"] = True
    return g


def rect(x, y, w, h, rx=0.0, st=None, name="") -> dict:
    return _node("rect", name, st, x=float(x), y=float(y), w=float(w), h=float(h), rx=float(rx))


def ellipse(cx, cy, rx, ry, st=None, name="") -> dict:
    return _node("ellipse", name, st, cx=float(cx), cy=float(cy), rx=float(rx), ry=float(ry))


def polygon(cx, cy, r, sides=6, star=0.0, angle=0.0, st=None, name="", ry=None) -> dict:
    return _node("polygon", name, st, cx=float(cx), cy=float(cy), rx=float(r), ry=float(r if ry is None else ry),
                 sides=int(max(3, sides)), star=float(star), angle=float(angle))


def line(x1, y1, x2, y2, st=None, name="") -> dict:
    st = st if st is not None else style(fill=None, stroke="#05070F", stroke_w=2.0, cap="round")
    return _node("line", name, st, x1=float(x1), y1=float(y1), x2=float(x2), y2=float(y2))


def path(subs: list, st=None, name="") -> dict:
    return _node("path", name, st, subs=subs)


def brush_stroke(pts: list, size: float, brush: dict, color: str = "#05070F", name: str = "",
                 opacity: float = 1.0) -> dict:
    """Trazo de pincel: línea central [[x, y, presión]…], grosor máximo y ajustes (vector_brush). Se pinta
    rellenando su contorno con el color del trazo."""
    n = _node("brush", name, style(fill=color, stroke=None, stroke_w=0.0, fill_rule="nonzero"),
              pts=[[float(x), float(y), float(p)] for x, y, p in pts], size=float(size), brush=dict(brush))
    n["opacity"] = float(opacity)
    return n


def image(href: str, x, y, w, h, name="") -> dict:
    n = _node("image", name or os.path.basename(href)[:40] or "Imagen", None,
              href=href, x=float(x), y=float(y), w=float(w), h=float(h))
    n.pop("style", None)
    return n


def text(txt: str, x, y, st=None, name="", **props) -> dict:
    p = dict(TEXT_DEFAULTS)
    p.update(props)
    st = st if st is not None else style(fill="#05070F")
    n = _node("text", name, st, text=str(txt), x=float(x), y=float(y))
    n.update(p)
    if not name:
        n["name"] = text_name(n)
    return n


def text_name(n: dict) -> str:
    first = (n.get("text") or "").strip().splitlines()
    return (first[0][:28] if first else "") or "Texto"


def corner(x, y) -> dict:
    """Nodo de esquina (sin tiradores)."""
    return {"p": [float(x), float(y)], "i": [float(x), float(y)], "o": [float(x), float(y)]}


def artboard(x, y, w, h, name="Mesa de trabajo", bg="#FFFFFF") -> dict:
    return {"id": new_id("ab"), "name": name, "x": float(x), "y": float(y), "w": float(w), "h": float(h), "bg": bg}


def new_document(w: float = 1080, h: float = 1080, name: str = "Sin título") -> dict:
    return {"format": FORMAT, "version": VERSION, "name": name,
            "artboards": [artboard(0, 0, w, h, "Mesa de trabajo 1")],
            "root": {"id": "root", "type": "group", "name": "", "visible": True, "locked": False,
                     "opacity": 1.0, "transform": list(IDENTITY), "children": [group(name="Capa 1", layer=True)]},
            "swatches": [], "guides": [], "grid": dict(GRID_DEFAULT), "view": dict(VIEW_DEFAULT),
            "perspective": None}


# Guías: líneas en coordenadas del mundo; axis "x" = vertical en x = pos, "y" = horizontal en y = pos.
# Cuadrícula: lado de la celda y cada cuántas celdas va una línea marcada. «view»: lo que se ve y a qué se pega
# el imán, guardado con el documento (no pasa por el historial).
GRID_DEFAULT = {"size": 10.0, "every": 10, "kind": "rect", "angle": 30.0}     # `vector_grid`
VIEW_DEFAULT = {"rulers": True, "guides": True, "lock_guides": False, "grid": False, "snap": True,
                "snap_grid": False, "snap_points": True, "persp": True, "persp_snap": True}


def guide(axis: str, pos: float) -> dict:
    return {"id": new_id("g"), "axis": "x" if axis == "x" else "y", "pos": float(pos)}


# ------------------------------------------------------------------ recorrido

def walk(node: dict, parent: dict | None = None, depth: int = 0):
    """(nodo, padre, profundidad) en orden de pintado (de abajo arriba)."""
    yield node, parent, depth
    todo = [(iter(node.get("children", ())), node)]
    while todo:                                        # sin recursión: con cien mil objetos, un generador dentro de otro tarda el triple
        kids, par = todo[-1]
        for c in kids:
            yield c, par, depth + len(todo)
            sub = c.get("children")
            if sub:
                todo.append((iter(sub), c))
                break
        else:
            todo.pop()


def flat(node: dict) -> list[dict]:
    """Los nodos en el orden de `walk`, de una vez: con miles de objetos, diez veces más rápido."""
    out = []

    def rec(n):
        out.append(n)
        for c in n.get("children") or ():
            if "children" in c:
                rec(c)
            else:
                out.append(c)
    rec(node)
    return out


SPECIAL = {"symbol", "warp", "weave", "weave_patch", "pattern_src"}


def special(tx, doc: dict) -> list[tuple]:
    """[(nodo, padre)] de lo que se rehace solo al cerrar un paso (símbolos, deformados, entrelazados, motivos). Un repaso del dibujo por
    paso para todos los que miran, y otro si alguno ha cambiado algo mientras tanto."""
    got = getattr(tx, "_special", None)
    if got is None or got[0] != (id(doc), len(tx.ops)):
        got = tx._special = ((id(doc), len(tx.ops)), [(n, p) for n, p, _ in walk(doc["root"]) if not SPECIAL.isdisjoint(n)])
    return got[1]


def find(doc: dict, nid: str):
    """→ (nodo, padre, índice) o (None, None, -1)."""
    if nid == "root":
        return doc["root"], None, -1
    chain = _where(doc["root"], nid)
    return (chain[0][0], chain[0][1], chain[0][2]) if chain else (None, None, -1)


_INDEX: tuple = (None, {})         # (raíz, {id: [nodo, padre, sitio]}) del último dibujo consultado


def _hook_up(e: list) -> bool:
    """¿Sigue el nodo en su padre? Pone al día su sitio, que cambia al ordenar, añadir o quitar hermanos."""
    n, par, i = e
    kids = par.get("children") or ()
    if i < len(kids) and kids[i] is n:
        return True
    for k, c in enumerate(kids):
        if c is n:
            e[2] = k
            return True
    return False


def _where(root: dict, nid: str) -> list | None:
    """[(nodo, padre, sitio), (padre, abuelo, sitio), …] hasta la raíz. Se mira en un índice que se comprueba cada vez (el dibujo
    cambia sin avisar); si no cuadra, se rehace: con miles de objetos, buscar cada uno recorriéndolo todo tardaba minutos."""
    global _INDEX
    for fresh in (False, True):
        r, idx = _INDEX
        if fresh or r is not root:
            idx = {}
            for n, par, _ in walk(root):
                if par is not None and "id" in n:
                    idx.setdefault(n["id"], [n, par, 0])
            for p in {id(e[1]): e[1] for e in idx.values()}.values():
                for k, c in enumerate(p["children"]):
                    e = idx.get(c.get("id"))
                    if e is not None and e[0] is c:
                        e[2] = k
            _INDEX = (root, idx)
        out, want, node = [], nid, None
        while True:
            e = idx.get(want)
            if e is None or (node is not None and e[0] is not node) or e[0].get("id") != want or not _hook_up(e):
                break
            out.append(tuple(e))
            node = e[1]
            if node is root:
                return out
            want = node.get("id")
        if r is not root:                      # el índice ya era de ahora mismo: no está
            return None
    return None


def parent_chain(doc: dict, nid: str) -> list[dict]:
    """Antepasados del nodo, de la raíz hacia abajo (sin incluirlo)."""
    return [par for _n, par, _i in reversed(_where(doc["root"], nid) or ())]


def layers(doc: dict) -> list[dict]:
    return doc["root"]["children"]


SCREEN_ONLY = ("ilu_guide", "ilu_back", "ilu_model")     # `pf_role` de las capas que son solo una ayuda en pantalla (Ilustración)


def out_layers(doc: dict) -> list[dict]:
    """Las capas que salen al exportar, imprimir y en las miniaturas: todas menos las de ayuda (`SCREEN_ONLY`)."""
    return [n for n in layers(doc) if n.get("pf_role") not in SCREEN_ONLY]


def layer_of(doc: dict, nid: str) -> dict | None:
    ch = parent_chain(doc, nid)
    if len(ch) >= 2:
        return ch[1]
    n, _, _ = find(doc, nid)
    return n if n is not None and n.get("layer") else None


def is_editable(doc: dict, nid: str) -> bool:
    """Visible y sin bloquear, ni él ni sus antepasados."""
    n, _, _ = find(doc, nid)
    if n is None:
        return False
    return all(a.get("visible", True) and not a.get("locked") for a in parent_chain(doc, nid) + [n])


def all_ids(doc: dict) -> set[str]:
    return {n["id"] for n in flat(doc["root"])}


def clone(node: dict) -> dict:
    """Copia con ids nuevos (duplicar, pegar)."""
    c = copy.deepcopy(node)
    for n, _, _ in walk(c):
        n["id"] = new_id()
        if isinstance(n.get("mask"), dict):          # con el mismo id, pintar en la máscara de la copia pintaría en la del original
            n["mask"]["id"] = new_id()
    return c


def doc_colors(doc: dict) -> list[str]:
    out, last = [], None
    for n in flat(doc["root"]):
        s = n.get("style") or {}
        for k in ("fill", "stroke"):
            v = s.get(k)
            if isinstance(v, dict):
                out += [st["c"].upper() for st in v.get("stops", ())]
            elif v and v != last:
                out.append(v.upper())
                last = v
    return list(dict.fromkeys(doc.get("swatches", []) + out))


def unique_name(names, base: str) -> str:
    names = set(names)
    k = 1
    while f"{base} {k}" in names:
        k += 1
    return f"{base} {k}"


# ------------------------------------------------------------------ archivo

def normalize(doc: dict) -> dict:
    """Completa claves que falten (archivos de versiones anteriores o escritos a mano)."""
    if doc.get("format") != FORMAT:
        raise ValueError("No es un documento de PhootFlow Vector")
    if int(doc.get("version", 1)) > VERSION:
        raise ValueError("El documento es de una versión más nueva de PhootFlow")
    doc.setdefault("name", "Sin título")
    doc.setdefault("artboards", [])
    doc.setdefault("swatches", [])
    doc["guides"] = [dict(guide(g.get("axis", "x"), g.get("pos", 0.0)), **({"id": g["id"]} if g.get("id") else {}))
                     for g in doc.get("guides", []) if isinstance(g, dict)]
    import vector_grid as VGR
    doc["grid"] = VGR.normalize(doc.get("grid"))
    import vector_perspective as VPE
    doc["perspective"] = VPE.normalize(doc.get("perspective"))
    view = doc.setdefault("view", {})
    for k, v in VIEW_DEFAULT.items():
        view.setdefault(k, v)
    root = doc.setdefault("root", {"id": "root", "type": "group", "children": []})
    if not root["children"]:
        root["children"].append(group(name="Capa 1", layer=True))
    seen = set()
    for n, par, _ in walk(root):
        n.setdefault("id", new_id())
        if n["id"] in seen:
            n["id"] = new_id()
        seen.add(n["id"])
        n.setdefault("visible", True)
        n.setdefault("locked", False)
        n.setdefault("opacity", 1.0)
        n.setdefault("transform", list(IDENTITY))
        n.setdefault("name", TYPE_NAMES.get(n.get("type"), ""))
        if n.get("warp") is not None:  # letras y dibujos deformados (vector_warp)
            import vector_warp as VWP
            n["warp"] = VWP.clean(n["warp"])
            if n["warp"] is None:
                n.pop("warp")
        if n.get("weave") is not None:  # trazos entrelazados (vector_weave)
            import vector_weave as VWV
            n["weave"] = VWV.clean(n["weave"])
            if n["weave"] is None:
                n.pop("weave")
        if n.get("pattern_src") is not None:  # el motivo de un patrón (vector_pattern): medidas válidas o un grupo normal
            s = n["pattern_src"]
            try:
                n["pattern_src"] = dict(s, id=str(s["id"]), x=float(s["x"]), y=float(s["y"]), w=max(0.01, float(s["w"])),
                                        h=max(0.01, float(s["h"])))
            except (TypeError, ValueError, KeyError):
                n.pop("pattern_src")
        if n.get("type") == "raster":  # píxeles en teselas aparte (vector_raster)
            import vector_raster as VRA
            VRA.normalize(n)
        if n.get("type") not in ("group", "image", "raster"):
            st = n.setdefault("style", {})
            for k, v in DEFAULT_STYLE.items():
                st.setdefault(k, copy.deepcopy(v))
            for k in ("fill", "stroke"):  # degradados: claves completas; un dict raro, sin pintura
                if isinstance(st.get(k), dict):
                    import vector_paint as VP
                    st[k] = VP.normalize(st[k])
        if n.get("type") == "text":
            for k, v in TEXT_DEFAULTS.items():
                n.setdefault(k, v)
        if n.get("type") == "brush":
            n.setdefault("pts", [])
            n.setdefault("size", 1.0)
            n.setdefault("brush", {})
        if par is root and n.get("type") == "group":
            n["layer"] = True
    for a in doc["artboards"]:
        a.setdefault("id", new_id("ab"))
        a.setdefault("bg", "#FFFFFF")
    import vector_technical as VTE  # capas técnicas (sketch2d): completa lo que falte
    VTE.normalize(doc)
    return doc


def save(doc: dict, path: str) -> str:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))      # de una vez: `dump` va a trocitos y tarda diez veces más
    os.replace(tmp, path)
    return path


def load(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    from storage import paths as SP
    SP.fix_doc(d)                       # rutas de otro equipo, solo en memoria (D-437)
    d = normalize(d)
    if os.path.isdir(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(path))), "pintura")):
        import vector_raster as VRA
        VRA.near(d, path)               # un proyecto de Ilustración: sus pinturas van con él
    return d


def docs_dir(cfg_dir: str) -> str:
    d = os.path.join(cfg_dir, "vectores")
    os.makedirs(d, exist_ok=True)
    return d

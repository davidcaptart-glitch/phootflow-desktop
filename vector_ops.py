"""VECTOR: operaciones del documento (sin Qt), siempre dentro de una transacción del historial.

El lienzo y los paneles solo deciden qué hacer; aquí se hace, de forma que deshacer funcione igual venga de donde
venga y que todo se pueda probar sin ventana.
"""
from __future__ import annotations

import copy

import vector_geom as VG
import vector_model as VM


def top_level(doc: dict, ids) -> list[str]:
    """Quita de la lista los que ya van dentro de otro elegido (mover un grupo y su hijo lo movería dos veces)."""
    ids = [i for i in dict.fromkeys(ids) if VM.find(doc, i)[0] is not None and i != "root"]
    sel = set(ids)
    return [i for i in ids if not any(a["id"] in sel for a in VM.parent_chain(doc, i))]


def paint_order(doc: dict, ids) -> list[str]:
    order = {n["id"]: k for k, (n, _, _) in enumerate(VM.walk(doc["root"]))}
    return sorted(ids, key=lambda i: order.get(i, 0))


def add_node(tx, doc: dict, node: dict, layer_id: str | None = None, index: int | None = None) -> str:
    lay = None
    if layer_id:
        lay, _, _ = VM.find(doc, layer_id)
    if lay is None or lay.get("type") != "group":
        lay = VM.layers(doc)[-1]
    ch = lay["children"]
    tx.insert(ch, len(ch) if index is None else index, node)
    return node["id"]


def delete(tx, doc: dict, ids) -> None:
    for nid in top_level(doc, ids):
        n, par, _ = VM.find(doc, nid)
        if n is None or (par is doc["root"] and len(VM.layers(doc)) <= 1):
            continue  # la última capa no se borra
        tx.remove(par["children"], n)


def duplicate(tx, doc: dict, ids, dx: float = 0.0, dy: float = 0.0) -> list[str]:
    out = []
    for nid in paint_order(doc, top_level(doc, ids)):
        n, par, idx = VM.find(doc, nid)
        c = VM.clone(n)
        if par is doc["root"]:
            c["name"] = VM.unique_name([x["name"] for x in VM.layers(doc)], "Capa")
        tx.insert(par["children"], par["children"].index(n) + 1, c)
        if dx or dy:
            transform_world(tx, doc, [c["id"]], VG.translate(dx, dy))
        out.append(c["id"])
    return out


def transform_world(tx, doc: dict, ids, M, start: dict | None = None, bake: bool = True) -> None:
    """Aplica la matriz M (en coordenadas del mundo) a los nodos.

    start: {id: transformación de partida} para arrastres (se aplica siempre sobre la de partida, sin acumular
    errores). bake: pasa la escala a la geometría al terminar.
    """
    for nid in top_level(doc, ids):
        n, _, _ = VM.find(doc, nid)
        P = VG.parent_matrix(doc, nid)
        T0 = (start or {}).get(nid, n.get("transform", VM.IDENTITY))
        tx.set(n, "transform", VG.mul_all(VG.inv(P), M, P, T0))
        if bake:
            bake_node(tx, n)


def bake_node(tx, n: dict) -> None:
    vals = VG.baked(n)
    if vals:
        tx.update(n, vals)


def nodes_with_parent_matrix(doc: dict, ids) -> list[tuple[dict, list[float]]]:
    return [(VM.find(doc, i)[0], VG.parent_matrix(doc, i)) for i in top_level(doc, ids)]


def bbox_of(doc: dict, ids):
    box = None
    for i in top_level(doc, ids):
        box = VG.union(box, VG.world_bbox(doc, i))
    return box


def align(tx, doc: dict, ids, mode: str, to: str = "selection", artboard: dict | None = None) -> None:
    """to: «selection» (la caja de todos), «artboard» (la mesa) o «key» (el primero elegido manda)."""
    ids = top_level(doc, ids)
    boxes = [VG.world_bbox(doc, i) for i in ids]
    pairs = [(i, b) for i, b in zip(ids, boxes) if b is not None]
    if not pairs:
        return
    ref = None
    if to == "artboard" and artboard:
        ref = (artboard["x"], artboard["y"], artboard["x"] + artboard["w"], artboard["y"] + artboard["h"])
    elif to == "key":
        ref = pairs[0][1]
    elif len(pairs) == 1:
        return
    for (i, _b), (dx, dy) in zip(pairs, VG.align_offsets([b for _, b in pairs], mode, ref)):
        if abs(dx) > 1e-9 or abs(dy) > 1e-9:
            transform_world(tx, doc, [i], VG.translate(dx, dy))


def distribute(tx, doc: dict, ids, axis: str = "h", mode: str = "spacing") -> None:
    ids = top_level(doc, ids)
    pairs = [(i, VG.world_bbox(doc, i)) for i in ids]
    pairs = [(i, b) for i, b in pairs if b is not None]
    for (i, _b), (dx, dy) in zip(pairs, VG.distribute_offsets([b for _, b in pairs], axis, mode)):
        if abs(dx) > 1e-9 or abs(dy) > 1e-9:
            transform_world(tx, doc, [i], VG.translate(dx, dy))


def group(tx, doc: dict, ids) -> str | None:
    """Agrupa en la capa (y la posición) del de más arriba."""
    ids = paint_order(doc, top_level(doc, ids))
    ids = [i for i in ids if VM.find(doc, i)[1] is not doc["root"]]
    if not ids:
        return None
    top, par, idx = VM.find(doc, ids[-1])
    P = VG.parent_matrix(doc, ids[-1])
    g = VM.group(name="Grupo")
    Pi = VG.inv(P)
    moved = []
    for i in ids:
        n, p, _ = VM.find(doc, i)
        W = VG.mul(VG.parent_matrix(doc, i), n.get("transform", VM.IDENTITY))
        moved.append((n, p, VG.mul(Pi, W)))
    index = par["children"].index(top)
    for n, p, _m in moved:
        if p is par and p["children"].index(n) < index:
            index -= 1
        tx.remove(p["children"], n)
    tx.insert(par["children"], index, g)
    for n, _p, m in moved:
        tx.append(g["children"], n)
        tx.set(n, "transform", m)
    return g["id"]


def ungroup(tx, doc: dict, ids) -> list[str]:
    out = []
    for gid in top_level(doc, ids):
        g, par, _ = VM.find(doc, gid)
        if g is None or g.get("type") != "group" or par is doc["root"]:
            out.append(gid)
            continue
        idx = par["children"].index(g)
        gm = g.get("transform", VM.IDENTITY)
        tx.remove(par["children"], g)
        for k, c in enumerate(list(g["children"])):
            tx.remove(g["children"], c)
            tx.insert(par["children"], idx + k, c)
            tx.set(c, "transform", VG.mul(gm, c.get("transform", VM.IDENTITY)))
            if g.get("opacity", 1.0) < 1:
                tx.set(c, "opacity", c.get("opacity", 1.0) * g["opacity"])
            bake_node(tx, c)
            out.append(c["id"])
    return out


def reorder(tx, doc: dict, ids, how: str) -> None:
    """front / back / forward / backward, dentro de su propio grupo o capa."""
    ids = top_level(doc, ids)
    order = paint_order(doc, ids)
    seq = reversed(order) if how in ("front", "forward") else order
    for nid in list(seq):
        n, par, idx = VM.find(doc, nid)
        ch = par["children"]
        last = len(ch) - 1
        new = {"front": last, "back": 0, "forward": min(last, idx + 1), "backward": max(0, idx - 1)}[how]
        if new != idx:
            tx.remove(ch, n)
            tx.insert(ch, new, n)


def move_to_layer(tx, doc: dict, ids, layer_id: str) -> None:
    lay, _, _ = VM.find(doc, layer_id)
    if lay is None:
        return
    for nid in paint_order(doc, top_level(doc, ids)):
        n, par, _ = VM.find(doc, nid)
        if par is doc["root"] or par is lay:
            continue
        W = VG.mul(VG.parent_matrix(doc, nid), n.get("transform", VM.IDENTITY))
        tx.remove(par["children"], n)
        tx.append(lay["children"], n)
        tx.set(n, "transform", VG.mul(VG.inv(lay.get("transform", VM.IDENTITY)), W))


def leaves(doc: dict, ids) -> list[dict]:
    out, seen = [], set()
    for nid in top_level(doc, ids):
        n, _, _ = VM.find(doc, nid)
        for x, _, _ in VM.walk(n) if n and n.get("weave_patch") else own(n):
            if x.get("type") not in ("group", "image", "raster") and id(x) not in seen:
                seen.add(id(x))
                out.append(x)
    return out


def own(n: dict | None):
    """Como `VM.walk` sin los cruces que rehace solo un entrelazado (`vector_weave`)."""
    if n is None:
        return
    yield n, None, 0
    for c in n.get("children", ()):
        if not c.get("weave_patch"):
            yield from own(c)


def set_style(tx, doc: dict, ids, key: str, value) -> None:
    """Cambia relleno, trazo, grosor… en los elegidos (en un grupo, en todo lo que lleva dentro)."""
    for n in leaves(doc, ids):
        st = copy.deepcopy(n.get("style") or VM.style())
        if st.get(key) != value:
            st[key] = copy.deepcopy(value)
            tx.set(n, "style", st)


def set_brush(tx, doc: dict, ids, brush: dict | None = None, size: float | None = None,
              opacity: float | None = None) -> int:
    """Cambia el pincel, el grosor o la opacidad de los trazos de pincel elegidos (también dentro de grupos).
    La línea central no se toca: el trazo se rehace con lo nuevo. Devuelve cuántos cambió."""
    k = 0
    for n in leaves(doc, ids):
        if n.get("type") != "brush":
            continue
        if brush is not None and n.get("brush") != brush:
            tx.set(n, "brush", copy.deepcopy(brush))
        if size is not None and abs(n.get("size", 0) - size) > 1e-9:
            tx.set(n, "size", float(size))
        if opacity is not None and abs(n.get("opacity", 1.0) - opacity) > 1e-9:
            tx.set(n, "opacity", float(opacity))
        k += 1
    return k


def set_prop(tx, doc: dict, ids, key: str, value) -> None:
    for nid in top_level(doc, ids):
        n, _, _ = VM.find(doc, nid)
        tx.set(n, key, value)


def convert_to_path(tx, n: dict) -> None:
    """Formas y textos → trazado editable (un texto pasa a contornos: ya no necesita la fuente)."""
    if n.get("type") in ("rect", "ellipse", "polygon", "line", "text", "brush"):
        tx.replace(n, VG.to_path(n))


def set_world_bbox(tx, doc: dict, ids, x=None, y=None, w=None, h=None, keep_ratio: bool = False) -> None:
    """Campos X / Y / An / Al del panel Transformar (caja en el mundo, esquina superior izquierda)."""
    box = bbox_of(doc, ids)
    if box is None:
        return
    bw, bh = box[2] - box[0], box[3] - box[1]
    sx = (w / bw) if (w is not None and bw > 1e-9) else 1.0
    sy = (h / bh) if (h is not None and bh > 1e-9) else 1.0
    if keep_ratio:
        if w is not None and h is None:
            sy = sx
        elif h is not None and w is None:
            sx = sy
    M = VG.about(VG.scale(sx, sy), box[0], box[1])
    nx = box[0] if x is None else x
    ny = box[1] if y is None else y
    M = VG.mul(VG.translate(nx - box[0], ny - box[1]), M)
    transform_world(tx, doc, ids, M)


def rotate_by(tx, doc: dict, ids, deg: float) -> None:
    box = bbox_of(doc, ids)
    if box is None:
        return
    transform_world(tx, doc, ids, VG.about(VG.rotate(deg), (box[0] + box[2]) / 2, (box[1] + box[3]) / 2))


def flip(tx, doc: dict, ids, axis: str = "h") -> None:
    box = bbox_of(doc, ids)
    if box is None:
        return
    s = VG.scale(-1, 1) if axis == "h" else VG.scale(1, -1)
    transform_world(tx, doc, ids, VG.about(s, (box[0] + box[2]) / 2, (box[1] + box[3]) / 2))


def add_layer(tx, doc: dict, above_id: str | None = None) -> str:
    lay = VM.group(name=VM.unique_name([x["name"] for x in VM.layers(doc)], "Capa"), layer=True)
    ls = VM.layers(doc)
    idx = len(ls)
    if above_id:
        n, par, i = VM.find(doc, above_id)
        if par is doc["root"]:
            idx = i + 1
    tx.insert(ls, idx, lay)
    return lay["id"]


def make_compound(tx, doc: dict, ids) -> str | None:
    """Trazado compuesto: todos los elegidos en un solo trazado (los que se solapan hacen agujero, par-impar).
    Como en Illustrator, se queda con el estilo y el sitio del de más abajo."""
    ids = paint_order(doc, top_level(doc, ids))
    parts = []
    for i in ids:
        n, _, _ = VM.find(doc, i)
        for x, _, _ in VM.walk(n):
            if x.get("type") in ("rect", "ellipse", "polygon", "line", "path", "text", "brush") \
                    and x.get("visible", True):
                parts.append(x)
    if len(parts) < 2:
        return None
    ref_id = ids[0]
    ref, par, _ = VM.find(doc, ref_id)
    Pi = VG.inv(VG.parent_matrix(doc, ref_id))
    subs = []
    for x in parts:
        W = VG.mul(VG.parent_matrix(doc, x["id"]), x.get("transform", VM.IDENTITY))
        subs += VG.transform_subs(VG.shape_subs(x), VG.mul(Pi, W))
    st = copy.deepcopy(parts[0].get("style") or VM.style())
    st["fill_rule"] = "evenodd"
    node = VM.path(subs, st, "Trazado compuesto")
    tx.insert(par["children"], par["children"].index(ref), node)
    delete(tx, doc, ids)
    return node["id"]


def release_compound(tx, doc: dict, ids) -> list[str]:
    """Liberar: un trazado por cada subtrazado, con el mismo estilo."""
    out = []
    for i in top_level(doc, ids):
        n, par, _ = VM.find(doc, i)
        if n is None or n.get("type") != "path" or len(n.get("subs", [])) < 2:
            out.append(i)
            continue
        idx = par["children"].index(n)
        for k, s in enumerate(n["subs"]):
            st = copy.deepcopy(n.get("style") or VM.style())
            st["fill_rule"] = "nonzero"
            p = VM.path([copy.deepcopy(s)], st, f"{n.get('name', 'Trazado')} {k + 1}")
            p["transform"] = list(n.get("transform", VM.IDENTITY))
            p["opacity"] = n.get("opacity", 1.0)
            tx.insert(par["children"], idx + k, p)
            out.append(p["id"])
        tx.remove(par["children"], n)
    return out


def move_into(tx, doc: dict, ids, parent_id: str, index: int) -> list[str]:
    """Pone los objetos en otro grupo o capa (o las capas en otro orden), en la posición de pintado `index` del
    destino, sin que cambien de sitio en el dibujo. Las capas solo van a la raíz; el resto, nunca a la raíz.
    Un grupo no puede ir dentro de sí mismo. → ids movidos."""
    target, _, _ = VM.find(doc, parent_id)
    if target is None or target.get("type") != "group":
        return []
    root = doc["root"]
    chain = {x["id"] for x in VM.parent_chain(doc, parent_id)} | {parent_id} if parent_id != "root" else {"root"}
    moving = []
    for nid in paint_order(doc, top_level(doc, ids)):
        n, par, _ = VM.find(doc, nid)
        if n is None or nid in chain:
            continue
        if bool(n.get("layer")) != (target is root):
            continue
        moving.append((n, par))
    if not moving:
        return []
    Pt = VG.mul(VG.parent_matrix(doc, parent_id), target.get("transform", VM.IDENTITY)) \
        if target is not root else list(VM.IDENTITY)
    worlds = [VG.mul(VG.parent_matrix(doc, n["id"]), n.get("transform", VM.IDENTITY)) for n, _ in moving]
    index = max(0, min(index, len(target["children"])))
    for n, par in moving:
        if par is target and par["children"].index(n) < index:
            index -= 1
        tx.remove(par["children"], n)
    Pi = VG.inv(Pt)
    for k, ((n, _par), W) in enumerate(zip(moving, worlds)):
        tx.insert(target["children"], index + k, n)
        if target is not root:
            tx.set(n, "transform", VG.mul(Pi, W))
    return [n["id"] for n, _ in moving]


# ------------------------------------------------------------------ simetría en vivo (vector_symmetry)

def set_symmetry(tx, doc: dict, group_id: str, sym: dict | None) -> None:
    """Pone (o quita, con None) la simetría de un grupo o capa. Las copias se pintan; no son nodos."""
    import vector_symmetry as VSY
    g, _, _ = VM.find(doc, group_id)
    if g is None or g.get("type") != "group":
        raise ValueError("La simetría va en un grupo o en una capa")
    sym = VSY.normalize(sym)
    if sym is None:
        tx.unset(g, "symmetry")
    else:
        tx.set(g, "symmetry", sym)


def expand_symmetry(tx, doc: dict, group_id: str) -> list[str]:
    """Convierte las copias en nodos de verdad y quita la simetría. Devuelve los ids nuevos."""
    import vector_symmetry as VSY
    g, _, _ = VM.find(doc, group_id)
    if g is None or not VSY.has(g):
        return []
    new = VSY.expanded_children(g)
    for c in new:
        tx.append(g["children"], c)
    tx.unset(g, "symmetry")
    return [c["id"] for c in new]

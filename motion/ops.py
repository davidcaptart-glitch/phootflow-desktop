"""Todo lo que cambia un proyecto de MOTION. Cada función trabaja sobre el proyecto que recibe; `Editor` pone el deshacer.

Los instantes `t` que se piden son del proyecto (donde está el cursor); los puntos se guardan contados desde su capa.
"""
from __future__ import annotations

import copy
import math
from fractions import Fraction as F

import motion.model as M
import motion.moves as MV
from video.ops import Editor as _Editor


class Editor(_Editor):
    model = M


# ------------------------------------------------------------------ añadir
def _add(doc: dict, kind: str, w: float, h: float, start=F(0), dur=M.LAYER_DUR, **kw) -> dict:
    base = copy.deepcopy(M.BASE)
    base["pos"] = [doc["w"] / 2, doc["h"] / 2]
    c = M._layer(dict({"id": M.new_id(), "kind": kind, "w": w, "h": h, "start": M.snap(doc, start), "dur": dur,
                       "base": base}, **kw))
    if c is None:
        raise M.MotionError("Eso no se puede animar.")
    doc["layers"].append(c)
    return c


def add_element(doc: dict, el: dict, start=F(0), dur=M.LAYER_DUR, name: str = "") -> dict:
    """Un elemento de Graphics, donde está en su diseño (con su giro, su opacidad y su animación de entrada)."""
    c = _add(doc, "el", el["w"], el["h"], start, dur, content=copy.deepcopy(el), name=name or str(el.get("name") or ""))
    c["base"].update(pos=[el["x"] + el["w"] / 2, el["y"] + el["h"] / 2], rot=float(el.get("rot") or 0),
                     op=M.clean_value("op", el.get("opacity", 1.0)))
    c["hidden"] = bool(el.get("hidden"))
    m = MV.from_graphics(el.get("anim") or "")
    if m:
        c["moves"]["in"] = m
    return c


def add_text(doc: dict, text: str, start=F(0), dur=M.LAYER_DUR, **style) -> dict:
    import graphics_engine as G
    import motion.paint as P
    el = G.text_el(doc, text, "title", **dict({"color": "#FFFFFF"}, **style))
    P.fit_text(el, doc["w"] * 0.9)
    c = add_element(doc, el, start, dur)
    c["base"]["pos"] = [doc["w"] / 2, doc["h"] / 2]
    return c


def add_shape(doc: dict, shape: str = "rect", start=F(0), dur=M.LAYER_DUR, **kw) -> dict:
    import graphics_engine as G
    return add_element(doc, G.shape_el(doc, shape, **kw), start, dur)


def add_image(doc: dict, path: str, aspect: float, start=F(0), dur=M.LAYER_DUR) -> dict:
    import graphics_engine as G
    return add_element(doc, G.image_el(doc, path, aspect), start, dur)


def add_node(doc: dict, node: dict, box: list, start=F(0), dur=M.LAYER_DUR, name: str = "") -> dict:
    """Un nodo de Vector; `box` = el trozo del dibujo que se enseña."""
    return _add(doc, "node", box[2], box[3], start, dur, content=copy.deepcopy(node), box=list(box),
                name=name or str(node.get("name") or ""))


# ------------------------------------------------------------------ valores y puntos
def _free(doc: dict, lid: str) -> dict:
    c = M.find(doc, lid)
    if c["locked"]:
        raise M.MotionError("Esa capa está bloqueada.")
    return c


def _local(doc: dict, c: dict, t) -> F:
    return M.snap(doc, t) - c["start"]


def _key_at(c: dict, prop: str, lt: F) -> dict | None:
    return next((k for k in c["keys"].get(prop, ()) if k["t"] == lt), None)


def _put(c: dict, prop: str, lt: F, v, ease=None) -> None:
    ks = c["keys"].setdefault(prop, [])
    k = _key_at(c, prop, lt)
    if k:
        k["v"] = M.clean_value(prop, v)
        return
    before = [x for x in ks if x["t"] < lt]
    ks.append({"t": lt, "v": M.clean_value(prop, v), "ease": ease or (copy.copy(before[-1]["ease"]) if before else "smooth")})
    ks.sort(key=lambda x: x["t"])


def set_value(doc: dict, lid: str, prop: str, t, v) -> None:
    """Cambia algo donde está el cursor: si ya tiene puntos, pone uno ahí; si no, vale para toda la capa."""
    c = _free(doc, lid)
    if c["keys"].get(prop):
        _put(c, prop, _local(doc, c, t), v)
    else:
        c["base"][prop] = M.clean_value(prop, v)


def add_key(doc: dict, lid: str, prop: str, t) -> None:
    """Un punto con lo que vale ahora mismo: no cambia lo que se ve."""
    c = _free(doc, lid)
    lt = _local(doc, c, t)
    _put(c, prop, lt, copy.copy(M.value(c, prop, float(lt))))


def drop_key(doc: dict, lid: str, prop: str, t) -> None:
    c = _free(doc, lid)
    k = _key_at(c, prop, _local(doc, c, t))
    if k is None:
        return
    c["keys"][prop].remove(k)
    if not c["keys"][prop]:       # el último: se queda con su valor
        c["base"][prop] = k["v"]
        del c["keys"][prop]


def clear_keys(doc: dict, lid: str, prop: str, t) -> None:
    """Quita todos los puntos y se queda como está ahora."""
    c = _free(doc, lid)
    if c["keys"].get(prop):
        c["base"][prop] = copy.copy(M.value(c, prop, float(_local(doc, c, t))))
        del c["keys"][prop]


def move_key(doc: dict, lid: str, prop: str, t, to) -> None:
    """Lleva un punto a otro instante; si allí había uno, lo sustituye."""
    c = _free(doc, lid)
    k, lt = _key_at(c, prop, _local(doc, c, t)), _local(doc, c, to)
    if k is None or k["t"] == lt:
        return
    c["keys"][prop] = [x for x in c["keys"][prop] if x is not k and x["t"] != lt]
    k["t"] = lt
    c["keys"][prop].append(k)
    c["keys"][prop].sort(key=lambda x: x["t"])


def set_ease(doc: dict, lid: str, prop: str, t, ease) -> None:
    """La curva desde el punto de `t` hasta el siguiente."""
    c = _free(doc, lid)
    k = _key_at(c, prop, _local(doc, c, t))
    if k is None:
        raise M.MotionError("Ahí no hay ningún punto.")
    k["ease"] = MV.clean_ease(ease)


def set_move(doc: dict, ids: list[str], moment: str, kind: str = "", **values) -> None:
    """Pone un movimiento preparado, o cambia el que hay (`kind` vacío). `values` = dur, ease, dir, dist, amount, spin."""
    for lid in ids:
        c = _free(doc, lid)
        old = c["moves"].get(moment)
        if not kind and not old:
            continue
        keep = {k: old[k] for k in ("dur", "ease", "dir")} if old and kind and kind != old["kind"] else dict(old or {})
        m = MV.clean_move(dict(keep, kind=kind or old["kind"], **values), moment)
        if m is None:
            raise M.MotionError("Ese movimiento no existe.")
        c["moves"][moment] = m


def clear_move(doc: dict, ids: list[str], moment: str) -> None:
    for lid in ids:
        _free(doc, lid)["moves"].pop(moment, None)


# ------------------------------------------------------------------ tiempo de las capas
def _roots(doc: dict, ids: list[str]) -> list[dict]:
    """Las elegidas, sin las que ya van dentro de otra elegida."""
    got = [M.find(doc, i) for i in ids]
    under = {x["id"] for c in got for x in M.inside(doc, c["id"])}
    return [c for c in got if c["id"] not in under]


def shift(doc: dict, ids: list[str], delta) -> F:
    """Mueve capas en el tiempo, con lo que llevan dentro; ninguna empieza antes de cero."""
    cs = _roots(doc, ids)
    for c in cs:
        _free(doc, c["id"])
    every = [x for c in cs for x in [c] + M.inside(doc, c["id"])]
    d = max(M.snap(doc, delta), -min((x["start"] for x in every), default=F(0)))
    for x in every:
        x["start"] += d
    return d


def trim(doc: dict, lid: str, edge: str, delta) -> F:
    """Alarga o acorta por un lado. Los puntos no se mueven de su instante."""
    c = _free(doc, lid)
    one, d = M.frame_dur(doc), M.snap(doc, delta)
    if edge == "left":
        d = max(-c["start"], min(d, c["dur"] - one))
        c["start"] += d
        c["dur"] -= d
        for ks in c["keys"].values():
            for k in ks:
                k["t"] -= d
    else:
        d = max(d, one - c["dur"])
        c["dur"] += d
    return d


# ------------------------------------------------------------------ capas
def set_content(doc: dict, lid: str, **values) -> None:
    """Cambia el texto, la letra, el color… El centro no se mueve."""
    c = _free(doc, lid)
    if c["kind"] != "el":
        raise M.MotionError("Eso se cambia en su original.")
    el = c["content"]
    el.update(values)
    if "text" in values and "runs" not in values:
        el.pop("runs", None)
    if el["type"] == "text" and not {"w", "h"} & set(values):
        import motion.paint as P
        P.fit_text(el, doc["w"] * 0.9)
    w, h = c["w"], c["h"]
    c["w"], c["h"] = max(0.01, float(el["w"])), max(0.01, float(el["h"]))
    if c.get("cut"):                                   # el borde de su hoja no se mueve
        c["cut"] = [[x + (c["w"] - w) / 2, y + (c["h"] - h) / 2] for x, y in c["cut"]]
    el["w"], el["h"] = c["w"], c["h"]


def set_layer(doc: dict, lid: str, name=None, hidden=None, locked=None) -> None:
    c = M.find(doc, lid)
    if name is not None:
        c["name"] = str(name).strip()
    if hidden is not None:
        c["hidden"] = bool(hidden)
    if locked is not None:
        c["locked"] = bool(locked)


def remove(doc: dict, ids: list[str]) -> None:
    out = {x["id"] for i in ids for x in [_free(doc, i)] + M.inside(doc, i)}
    doc["layers"] = [c for c in doc["layers"] if c["id"] not in out]


def duplicate(doc: dict, ids: list[str]) -> list[str]:
    new = []
    for c in _roots(doc, ids):
        every = [c] + M.inside(doc, c["id"])
        ref = {x["id"]: M.new_id() for x in every}
        copies = [dict(copy.deepcopy(x), id=ref[x["id"]], parent=ref.get(x["parent"], x["parent"])) for x in every]
        at = max(i for i, x in enumerate(doc["layers"]) if x["id"] in ref) + 1
        doc["layers"][at:at] = copies
        new.append(ref[c["id"]])
    return new


def order(doc: dict, lid: str, index: int) -> None:
    """La pone en el sitio `index` entre sus hermanas (0 = la de más abajo)."""
    c = M.find(doc, lid)
    sib = [x for x in M.children(doc, c["parent"]) if x is not c]
    sib.insert(max(0, min(int(index), len(sib))), c)
    it = iter(sib)
    doc["layers"] = [next(it) if x["parent"] == c["parent"] else x for x in doc["layers"]]


def _offset(c: dict, dx: float, dy: float) -> None:
    for v in [c["base"]["pos"]] + [k["v"] for k in c["keys"].get("pos", ())]:
        v[0] += dx
        v[1] += dy


def group(doc: dict, ids: list[str], t, name: str = "") -> dict:
    """Junta capas: el grupo es la caja que ocupan en `t` (sin sus movimientos), y nada se mueve al hacerlo."""
    cs = [c for c in doc["layers"] if c["id"] in {x["id"] for x in _roots(doc, ids)}]
    if not cs:
        raise M.MotionError("Elige las capas que quieres juntar.")
    if len({c["parent"] for c in cs}) > 1:
        raise M.MotionError("Solo se juntan capas que estén en el mismo grupo.")
    for c in cs:
        _free(doc, c["id"])
    pts = []
    for c in cs:
        a, b, cc, d, e, f = M.matrix(c, float(t) - float(c["start"]), MV.REST)
        pts += [(a * x + cc * y + e, b * x + d * y + f) for x in (0, c["w"]) for y in (0, c["h"])]
    x0, y0 = min(p[0] for p in pts), min(p[1] for p in pts)
    x1, y1 = max(p[0] for p in pts), max(p[1] for p in pts)
    start, stop = min(c["start"] for c in cs), max(M.end(c) for c in cs)
    g = _add(doc, "group", max(1.0, x1 - x0), max(1.0, y1 - y0), start, stop - start, name=name, parent=cs[0]["parent"])
    g["base"]["pos"] = [x0 + g["w"] / 2, y0 + g["h"] / 2]
    doc["layers"].remove(g)
    doc["layers"].insert(max(doc["layers"].index(c) for c in cs) + 1, g)
    for c in cs:
        c["parent"] = g["id"]
        _offset(c, -x0, -y0)
    return g


def ungroup(doc: dict, lid: str, t) -> bool:
    """Suelta lo que hay dentro, tal como está en `t`. False si el grupo se movía y eso se pierde."""
    g = _free(doc, lid)
    if g["kind"] != "group":
        raise M.MotionError("Eso no es un grupo.")
    lt = float(t) - float(g["start"])
    a, b, cc, d, e, f = M.matrix(g, lt, MV.REST)
    size, rot, op = (M.value(g, p, lt) for p in ("size", "rot", "op"))

    def conv(prop, v):
        if prop == "pos":
            return [a * v[0] + cc * v[1] + e, b * v[0] + d * v[1] + f]
        return M.clean_value(prop, v + rot if prop == "rot" else v * (size if prop == "size" else op))
    kids = M.children(doc, lid)
    for c in kids:
        c["parent"] = g["parent"]
        for p in M.PROPS:
            c["base"][p] = conv(p, c["base"][p])
            for k in c["keys"].get(p, ()):
                k["v"] = conv(p, k["v"])
    at = doc["layers"].index(g)
    rest = [x for x in doc["layers"] if x is not g and x not in kids]
    at -= sum(1 for x in doc["layers"][:at] if x in kids)
    doc["layers"] = rest[:at] + kids + rest[at:]
    return not (g["keys"] or g["moves"])


# ------------------------------------------------------------------ proyecto
def set_size(doc: dict, w: int, h: int) -> None:
    """Otra medida: lo de dentro se encaja y queda centrado."""
    w, h = (max(16, min(M.MAX_SIDE, int(v))) for v in (w, h))
    k = min(w / doc["w"], h / doc["h"])
    ox, oy = (w - doc["w"] * k) / 2, (h - doc["h"] * k) / 2
    for c in M.children(doc):
        for v in [c["base"]["pos"]] + [x["v"] for x in c["keys"].get("pos", ())]:
            v[0], v[1] = v[0] * k + ox, v[1] * k + oy
        c["base"]["size"] = M.clean_value("size", c["base"]["size"] * k)
        for x in c["keys"].get("size", ()):
            x["v"] = M.clean_value("size", x["v"] * k)
    for c in doc["layers"]:
        for m in c["moves"].values():
            if m.get("dist") is not None:
                m["dist"] *= k
    doc["w"], doc["h"] = w, h


def set_background(doc: dict, color: str = "") -> None:
    doc["bg"] = str(color or "")


def turn_to(c: dict, lt: float, deg: float) -> float:
    """El giro `deg` por el camino corto desde donde está: al arrastrar el asa no da vueltas de más."""
    now = M.value(c, "rot", lt)
    return now + math.remainder(deg - now, 360.0)

"""VECTOR: deformar letras y dibujos con sobres y malla, editable después (sin ventanas).

`g["warp"]` en un grupo normal: {v, kind, bend, h, v_, box, cols, rows, pts, top, bot, src[, editing]}. `src` = los originales
(textos incluidos) y `g["children"]` = el resultado, trazados normales: el lienzo, el imán, el SVG, el PDF y el Buscatrazos no
necesitan saber nada. Cambiar el sobre rehace el resultado desde `src`, así que nunca se acumulan errores.

- Sobres (`KINDS`): arco, arco por abajo/arriba, puente, abombar, bandera, ola, pez, subida, inflar, apretar y torcer, con «Curvar»
  y perspectiva horizontal y vertical, de −100 a 100.
- `mesh`: malla de (cols + 1) × (rows + 1) puntos que se arrastran; entre ellos, una superficie suave que pasa por todos
  (Catmull-Rom, exacta en lo que no se ha movido).
- `shape`: el contorno de otra forma; el dibujo llena de arriba abajo lo que hay en cada vertical.
- Cada curva se parte solo lo necesario para que el resultado no se aparte más de `TOL` de la caja (`warp_subs`).
- «Editar el contenido»: `editing` = el grupo enseña los originales; al terminar, se vuelven a deformar.
- Un cambio de color, trazo, opacidad o efecto en el resultado pasa también al original (`sync`)."""
from __future__ import annotations

import copy
import json
import math

import numpy as np

import vector_geom as VG
import vector_model as VM

KINDS = (("arc", "Arco"), ("arc_lower", "Arco por abajo"), ("arc_upper", "Arco por arriba"), ("arch", "Puente"), ("bulge", "Abombar"),
         ("flag", "Bandera"), ("wave", "Ola"), ("fish", "Pez"), ("rise", "Subida"), ("inflate", "Inflar"), ("squeeze", "Apretar"),
         ("twist", "Torcer"))
NAMES = dict(KINDS, mesh="Malla", shape="Con una forma")
TOL = 0.0004                 # del tamaño de la caja
MAX_MESH = 12
KEEP = ("style", "opacity", "visible", "fx", "blend", "name")
ATTR = "data-pf-warp"


# ------------------------------------------------------------------ la deformación: (N, 2) → (N, 2)

def _catmull(P: np.ndarray, t: np.ndarray) -> np.ndarray:
    """P (n + 1, N, 2) a lo largo del eje 0, evaluado en t ∈ [0, n] (fuera, sigue recto)."""
    n = P.shape[0] - 1
    k = np.arange(t.size)
    i = np.clip(np.floor(t).astype(int), 0, n - 1)
    u = (t - i)[:, None]
    if n == 1:
        return P[0, k] * (1 - u) + P[1, k] * u
    E = np.concatenate([(2 * P[0] - P[1])[None], P, (2 * P[-1] - P[-2])[None]])
    a, b, c, d = E[i, k], E[i + 1, k], E[i + 2, k], E[i + 3, k]
    ta, tb = (c - a) / 2, (d - b) / 2
    s = np.clip(u, 0, 1)
    out = (2 * s ** 3 - 3 * s ** 2 + 1) * b + (s ** 3 - 2 * s ** 2 + s) * ta + (3 * s ** 2 - 2 * s ** 3) * c + (s ** 3 - s ** 2) * tb
    return out + np.where(u < 0, u * ta, 0) + np.where(u > 1, (u - 1) * tb, 0)


def mapping(w: dict):
    x0, y0, x1, y1 = w["box"]
    W, H = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    kind = w["kind"]
    if kind == "mesh":
        c, r = w["cols"], w["rows"]
        G = np.asarray(w["pts"], float).reshape(r + 1, c + 1, 2)

        def mesh(p):
            u, v = (p[:, 0] - x0) / W * c, (p[:, 1] - y0) / H * r
            rows = np.stack([_catmull(np.repeat(G[j][:, None], len(p), 1), u) for j in range(r + 1)])
            return _catmull(rows, v)
        return mesh
    if kind == "shape":
        top, bot = np.asarray(w["top"], float), np.asarray(w["bot"], float)
        us = np.linspace(0, 1, len(top))

        def shape(p):
            u, v = (p[:, 0] - x0) / W, (p[:, 1] - y0) / H
            sx0, sx1 = w["span"]
            a, b = np.interp(u, us, top), np.interp(u, us, bot)
            return np.stack([sx0 + u * (sx1 - sx0), a + v * (b - a)], 1)
        return shape
    b, dh, dv = w["bend"], w["h"], w["v_"]

    def env(p):
        x, y = (p[:, 0] - cx) * 2 / W, (p[:, 1] - cy) * 2 / H
        x, y = x * (1 + dv * y), y * (1 + dh * x)
        X, Y = x * W / 2, y * H / 2
        if abs(b) > 1e-6:
            arc = b * H * (1 - x * x)
            if kind == "arc":
                s, th = math.copysign(1, b), abs(b) * math.pi
                R = W / th
                r = np.maximum(R - s * Y, 0)
                X, Y = r * np.sin(x * th / 2), s * (R - r * np.cos(x * th / 2))
            elif kind == "arch":
                Y = Y - arc
            elif kind == "arc_lower":
                Y = Y + arc * (1 + y) / 2
            elif kind == "arc_upper":
                Y = Y - arc * (1 - y) / 2
            elif kind == "bulge":
                Y = Y * (1 + b * (1 - x * x))
            elif kind == "flag":
                Y = Y - b * H / 2 * np.sin(np.pi * x)
            elif kind == "wave":
                Y = Y - b * H / 2 * np.sin(np.pi * x) * (1 - y * y)
            elif kind == "fish":
                Y = Y * (1 - 0.7 * b * np.sin(np.pi * x))
            elif kind == "rise":
                Y = Y - b * H / 2 * np.sin(np.clip(x, -1, 1) * np.pi / 2)
            elif kind == "inflate":
                X, Y = X * (1 + b / 2 * (1 - y * y)), Y * (1 + b / 2 * (1 - x * x))
            elif kind == "squeeze":
                X, Y = X * (1 - b / 2 * (1 - y * y)), Y * (1 + b / 2 * (1 - x * x))
            elif kind == "twist":
                a = b * np.pi * np.maximum(0, 1 - np.hypot(x, y) / math.sqrt(2))
                X, Y = X * np.cos(a) - Y * np.sin(a), X * np.sin(a) + Y * np.cos(a)
        return np.stack([X + cx, Y + cy], 1)
    return env


def warp_subs(subs: list[dict], f, size: float) -> list[dict]:
    """Los subtrazados deformados: curvas de Bézier partidas hasta cumplir `TOL` · size, todas a la vez."""
    segs, owner = [], []
    for k, s in enumerate(subs):
        for a, b, c, d in VG.segments(s):
            if tuple(a) == tuple(b) and tuple(c) == tuple(d):          # una recta: sus tercios, para que tenga dirección
                b, c = [a[i] + (d[i] - a[i]) / 3 for i in (0, 1)], [a[i] + (d[i] - a[i]) * 2 / 3 for i in (0, 1)]
            segs.append((a, b, c, d))
            owner.append(k)
    out = [{"nodes": [], "closed": bool(s.get("closed"))} for s in subs]
    if not segs:
        for s, o in zip(subs, out):
            o["nodes"] = [VM.corner(*f(np.array([q["p"]], float))[0].tolist()) for q in s["nodes"]]
        return out
    B, idx, t0 = np.asarray(segs, float), np.arange(len(segs)), np.zeros(len(segs))
    eps = size * 1e-4
    done = []

    def at(B, t):
        return (1 - t) ** 3 * B[:, 0] + 3 * t * (1 - t) ** 2 * B[:, 1] + 3 * t * t * (1 - t) * B[:, 2] + t ** 3 * B[:, 3]

    def push(P, D):                                                    # la derivada en la dirección D
        L = np.linalg.norm(D, axis=1, keepdims=True)
        U = D / np.where(L < 1e-12, 1, L) * eps
        return (f(P + U) - f(P - U)) / (2 * eps) * L
    for depth in range(8):
        A, Z = f(B[:, 0]), f(B[:, 3])
        C = np.stack([A, A + push(B[:, 0], B[:, 1] - B[:, 0]), Z - push(B[:, 3], B[:, 3] - B[:, 2]), Z], 1)
        err = np.max([np.linalg.norm(at(C, t) - f(at(B, t)), axis=1) for t in (0.2, 0.5, 0.8)], axis=0)
        ok = (err <= TOL * size) | (depth == 7)
        done += [(int(i), float(t), c) for i, t, c in zip(idx[ok], t0[ok], C[ok])]
        if ok.all():
            break
        B, idx, t0 = B[~ok], idx[~ok], t0[~ok]
        p01, p12, p23 = (B[:, 0] + B[:, 1]) / 2, (B[:, 1] + B[:, 2]) / 2, (B[:, 2] + B[:, 3]) / 2
        p012, p123 = (p01 + p12) / 2, (p12 + p23) / 2
        m = (p012 + p123) / 2
        B = np.concatenate([np.stack([B[:, 0], p01, p012, m], 1), np.stack([m, p123, p23, B[:, 3]], 1)])
        idx, t0 = np.concatenate([idx, idx]), np.concatenate([t0, t0 + 0.5 ** (depth + 1)])
    done.sort(key=lambda q: (q[0], q[1]))
    for i, _t, c in done:
        ns = out[owner[i]]["nodes"]
        a, b, d, z = c.tolist()
        if not ns:
            ns.append({"p": a, "i": list(a), "o": b})
        else:
            ns[-1]["o"] = b
        ns.append({"p": z, "i": d, "o": list(z)})
    for s in out:
        if s["closed"] and len(s["nodes"]) > 2:
            last = s["nodes"].pop()
            s["nodes"][0]["i"] = last["i"]
    return out


# ------------------------------------------------------------------ el grupo

def carries(n: dict) -> bool:
    """¿Es todo dibujo? Las imágenes y la pintura no se deforman aquí."""
    return all(x.get("type") not in ("image", "raster") for x, _, _ in VM.walk(n))


def content_box(children) -> list[float]:
    box = None
    for c in children:
        if c.get("visible", True):
            box = VG.union(box, VG.node_bbox(c, VM.IDENTITY))
    return [float(v) for v in (box or (0, 0, 1, 1))]


def _deform(n: dict, m, f, size) -> dict:
    mm = VG.mul(m, n.get("transform", VM.IDENTITY))
    out = {k: copy.deepcopy(v) for k, v in n.items() if k not in ("children", "transform", "symbol", "symmetry", "sketch", "mask",
                                                                  "warp", "pattern_src", "on_path")}
    out.update(id=VM.new_id(), transform=list(VM.IDENTITY), warp_of=n["id"])
    if n.get("mask") and carries(n["mask"]):
        out["mask"] = _deform(n["mask"], mm, f, size)
    if n.get("type") == "group":
        kids = list(n.get("children", ()))
        if n.get("symmetry"):
            import vector_symmetry as VSY
            for s in VSY.transforms(n["symmetry"]):
                g = VM.group(copy.deepcopy(kids))
                g["transform"] = list(s)
                kids.append(g)
        out["children"] = [_deform(c, mm, f, size) for c in kids]
        return out
    path = VG.to_path(out | {k: n[k] for k in ("on_path",) if k in n})
    path.pop("on_path", None)
    path["subs"] = warp_subs(VG.transform_subs(VG.shape_subs(n), mm), f, size)
    st = path["style"] = dict(path.get("style") or VM.style())
    d = VG.decompose(mm)
    k = math.sqrt(abs(d["sx"] * d["sy"])) or 1.0
    if abs(k - 1) > 1e-9:                                              # el grosor sigue a la escala del original
        st["stroke_w"] = float(st.get("stroke_w", 1.0)) * k
        path["warp_k"] = k
    if n.get("type") == "line":
        st["fill"] = None
    return path


def result(w: dict) -> list[dict]:
    x0, y0, x1, y1 = w["box"]
    f, size = mapping(w), max(x1 - x0, y1 - y0, 1e-6)
    return [_deform(c, VM.IDENTITY, f, size) for c in w["src"]]


def grid_points(w: dict, cols: int, rows: int) -> list[list[float]]:
    """Los puntos de una malla que da (casi) la misma deformación que el sobre `w`."""
    x0, y0, x1, y1 = w["box"]
    P = np.array([(x0 + (x1 - x0) * i / cols, y0 + (y1 - y0) * j / rows) for j in range(rows + 1) for i in range(cols + 1)], float)
    return mapping(w)(P).tolist()


def clean(w) -> dict | None:
    """El sobre leído de un archivo, con sus claves completas; None si no vale."""
    if not isinstance(w, dict) or not isinstance(w.get("src"), list) or not w["src"] or w.get("kind") not in NAMES:
        return None

    def num(v, lo, hi, base):
        try:
            v = float(v)
        except (TypeError, ValueError):
            return base
        return min(hi, max(lo, v)) if math.isfinite(v) else base
    try:
        box = [float(v) for v in w["box"]]
        if len(box) != 4 or not all(map(math.isfinite, box)):
            raise ValueError
    except (TypeError, ValueError, KeyError):
        box = content_box(w["src"])
    out = {"v": 1, "kind": w["kind"], "bend": num(w.get("bend"), -1, 1, 0.0), "h": num(w.get("h"), -1, 1, 0.0),
           "v_": num(w.get("v_"), -1, 1, 0.0), "box": box, "src": w["src"]}
    if w.get("editing"):
        out["editing"] = True
    try:
        if w["kind"] == "mesh":
            c, r = int(w["cols"]), int(w["rows"])
            pts = np.asarray(w["pts"], float)
            if not (1 <= c <= MAX_MESH and 1 <= r <= MAX_MESH) or pts.shape != ((c + 1) * (r + 1), 2) or not np.isfinite(pts).all():
                return None
            out.update(cols=c, rows=r, pts=pts.tolist())
        elif w["kind"] == "shape":
            a, b = np.asarray(w["top"], float), np.asarray(w["bot"], float)
            if a.ndim != 1 or a.shape != b.shape or len(a) < 2 or not np.isfinite([a, b]).all():
                return None
            out.update(top=a.tolist(), bot=b.tolist(), span=[float(w["span"][0]), float(w["span"][1])])
    except (TypeError, ValueError, KeyError, IndexError):
        return None
    return out


# ------------------------------------------------------------------ operaciones (con deshacer)

def _put(tx, g: dict, w: dict) -> None:
    w = clean(w)
    tx.set(g, "warp", w)
    tx.assign(g["children"], copy.deepcopy(w["src"]) if w.get("editing") else result(w))


def of(doc: dict, ids) -> dict | None:
    """El grupo deformado de lo elegido (él o el que lo contiene)."""
    for i in ids:
        n = VM.find(doc, i)[0]
        for g in [n] + VM.parent_chain(doc, i)[::-1]:
            if g and g.get("warp"):
                return g
    return None


def create(tx, doc: dict, ids, kind: str = "arc", bend: float = 0.5, cols: int = 3, rows: int = 3) -> str | None:
    """Mete lo elegido en un sobre. Si ya lo está, le cambia la forma. → id del grupo; None si hay imágenes o nada."""
    import vector_ops as VO
    ids = VO.top_level(doc, ids)
    if not ids:
        return None
    if len(ids) == 1 and (VM.find(doc, ids[0])[0] or {}).get("warp"):
        g = VM.find(doc, ids[0])[0]
        w = dict(g["warp"])
        w.pop("editing", None)
        if kind == "mesh":
            w = to_mesh(w, cols, rows)
        else:
            w.update(kind=kind, bend=w["bend"] or bend)
        _put(tx, g, w)
        return g["id"]
    if not all(carries(VM.find(doc, i)[0]) for i in ids):
        return None
    n = VM.find(doc, ids[0])[0]
    plain = len(ids) == 1 and n.get("type") == "group" and not (n.get("layer") or n.get("symbol") or n.get("symmetry")
                                                                or n.get("pattern_src") or n.get("weave"))
    gid = ids[0] if plain else VO.group(tx, doc, ids)
    if gid is None:
        return None
    g = VM.find(doc, gid)[0]
    w = {"kind": kind, "bend": bend, "h": 0.0, "v_": 0.0, "box": content_box(g["children"]), "src": copy.deepcopy(g["children"])}
    _put(tx, g, to_mesh(dict(w, kind="arc", bend=0.0), cols, rows) if kind == "mesh" else w)
    if not plain:
        tx.set(g, "name", "Deformado")
    return gid


def to_mesh(w: dict, cols: int, rows: int) -> dict:
    cols, rows = (max(1, min(MAX_MESH, int(v))) for v in (cols, rows))
    return dict(w, kind="mesh", cols=cols, rows=rows, pts=grid_points(w, cols, rows))


def set_params(tx, g: dict, **kw) -> None:
    w = dict(g["warp"], **kw)
    if kw.get("kind") == "mesh" and g["warp"]["kind"] != "mesh":
        w = to_mesh(g["warp"], kw.get("cols", 3), kw.get("rows", 3))
    elif g["warp"]["kind"] == "mesh" and ("cols" in kw or "rows" in kw) and kw.get("kind", "mesh") == "mesh":
        w = to_mesh(g["warp"], kw.get("cols", g["warp"]["cols"]), kw.get("rows", g["warp"]["rows"]))
    _put(tx, g, w)


def reset(tx, g: dict) -> None:
    """La malla vuelve a estar recta (los sobres, sin curvar)."""
    flat = dict(g["warp"], kind="arc", bend=0.0, h=0.0, v_=0.0)
    _put(tx, g, to_mesh(flat, g["warp"]["cols"], g["warp"]["rows"]) if g["warp"]["kind"] == "mesh" else dict(flat, kind=g["warp"]["kind"]))


def set_points(tx, g: dict, pts) -> None:
    _put(tx, g, dict(g["warp"], pts=pts))


def with_shape(tx, doc: dict, ids) -> str | None:
    """La forma de encima de lo elegido hace de sobre de lo demás, y desaparece. → id del grupo deformado."""
    import vector_ops as VO
    from vector_render import node_qpath, qtransform
    ids = VO.top_level(doc, ids)
    order = [n["id"] for n, _, _ in VM.walk(doc["root"]) if n["id"] in ids]
    if len(order) < 2:
        return None
    top = VM.find(doc, order[-1])[0]
    if top.get("type") in ("group", "image", "raster", "line", "text") or not all(carries(VM.find(doc, i)[0]) for i in order[:-1]):
        return None
    path = qtransform(VG.world_matrix(doc, top["id"])).map(node_qpath(top))
    gid = create(tx, doc, order[:-1], "arc", 0.0)
    g = VM.find(doc, gid)[0]
    path = qtransform(VG.inv(VG.world_matrix(doc, gid))).map(path)
    r, N = path.boundingRect(), 129
    if r.width() < 1e-6 or r.height() < 1e-6:
        return None
    pts = np.concatenate([np.array([(q.x(), q.y()) for q in poly]) for poly in _dense(path) if len(poly)])
    a, b = np.zeros(N), np.zeros(N)
    segs = [(p[i], p[i + 1]) for p in (np.array([(q.x(), q.y()) for q in poly]) for poly in _dense(path)) for i in range(len(p) - 1)]
    S = np.array(segs)
    for k in range(N):
        x = r.left() + r.width() * min(max(k / (N - 1), 1e-4), 1 - 1e-4)
        x_a, x_b = S[:, 0, 0], S[:, 1, 0]
        hit = (np.minimum(x_a, x_b) <= x) & (np.maximum(x_a, x_b) >= x) & (np.abs(x_b - x_a) > 1e-12)
        ys = S[hit, 0, 1] + (x - x_a[hit]) / (x_b[hit] - x_a[hit]) * (S[hit, 1, 1] - S[hit, 0, 1])
        near = pts[np.argmin(np.abs(pts[:, 0] - x)), 1]
        a[k], b[k] = (ys.min(), ys.max()) if len(ys) else (near, near)
    _put(tx, g, dict(g["warp"], kind="shape", top=a.tolist(), bot=b.tolist(), span=[r.left(), r.right()]))
    par = VM.find(doc, top["id"])[1]
    tx.remove(par["children"], top)
    return gid


def _dense(path):
    from PySide6.QtGui import QTransform
    k = 400 / max(path.boundingRect().width(), path.boundingRect().height(), 1e-6)       # Qt parte las curvas a su escala
    back = QTransform.fromScale(1 / k, 1 / k)
    return [back.map(p) for p in path.toSubpathPolygons(QTransform.fromScale(k, k))]


def edit_content(tx, g: dict, on: bool = True) -> None:
    """Enseñar los originales para cambiarlos (True) o volver a deformarlos con lo que haya (False)."""
    w = dict(g["warp"])
    if on and not w.get("editing"):
        w["editing"] = True
    elif not on and w.get("editing"):
        w.pop("editing")
        if not all(carries(c) for c in g["children"]) or not g["children"]:
            return
        w["src"] = copy.deepcopy(g["children"])
        w["box"] = content_box(w["src"])                              # el sobre es el mismo; lo nuevo lo llena igual
    _put(tx, g, w)


def release(tx, g: dict) -> None:
    """Quita la deformación: vuelven los originales."""
    if not g["warp"].get("editing"):
        tx.assign(g["children"], copy.deepcopy(g["warp"]["src"]))
    tx.unset(g, "warp")


def expand(tx, g: dict) -> None:
    """Se queda el resultado como trazados normales."""
    if g["warp"].get("editing"):
        edit_content(tx, g, False)
    for n, _, _ in list(VM.walk(g)):
        for k in ("warp_of", "warp_k"):
            if k in n:
                tx.unset(n, k)
    tx.unset(g, "warp")


def sync(tx, doc: dict) -> None:
    """Color, trazo, opacidad… cambiados en el resultado, también al original."""
    touched = {id(op[1]) for op in tx.ops if op[0] == "set"}
    if not touched:
        return
    for g, _, _ in list(VM.walk(doc["root"])):
        w = g.get("warp")
        if not w or w.get("editing"):
            continue
        hot = [n for c in g["children"] for n, _, _ in VM.walk(c) if n.get("warp_of") and id(n) in touched]
        if not hot:
            continue
        src = copy.deepcopy(w["src"])
        by = {n["id"]: n for c in src for n, _, _ in VM.walk(c)}
        ref = {n["warp_of"]: n for c in result(w) for n, _, _ in VM.walk(c) if n.get("warp_of")}
        changed = False
        for n in hot:
            o, r = by.get(n["warp_of"]), ref.get(n["warp_of"])
            if o is None or r is None:
                continue
            for k in KEEP:
                if n.get(k) == r.get(k):
                    continue
                v = copy.deepcopy(n.get(k))
                if k == "style":
                    v = dict(o.get("style") or {}, **{q: z for q, z in v.items() if z != r["style"].get(q)})
                    if "stroke_w" in n["style"] and n["style"]["stroke_w"] != r["style"].get("stroke_w"):
                        v["stroke_w"] = n["style"]["stroke_w"] / n.get("warp_k", 1.0)
                if v is None:
                    o.pop(k, None)
                else:
                    o[k] = v
                changed = True
        if changed:
            tx.set(g, "warp", dict(w, src=src))


def install(history, doc_of) -> None:
    if getattr(history, "_warp_hook", False):
        return
    history.before_commit.insert(0, lambda tx: sync(tx, doc_of()) if doc_of() is not None else None)
    history._warp_hook = True


def to_attr(g: dict) -> str:
    return json.dumps(g["warp"], ensure_ascii=False, separators=(",", ":"))


def from_attr(raw: str) -> dict | None:
    try:
        w = clean(json.loads(raw))
    except (TypeError, ValueError):
        return None
    return w if w and all(isinstance(c, dict) and c.get("type") and c.get("id") for c in w["src"]) else None

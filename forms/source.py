"""El dibujo de VECTOR (o un SVG) del que sale un croquis, enlazado a su original (§6.10, D-199; sin ventanas).

`from_file` lo trae como croquis de `sketch2d` y guarda en `doc["sources"]` de dónde: ruta, capa, huella de lo que se
usa y nodos. `state` dice si cambió; `refresh` devuelve **otro** documento con el croquis al día (para enseñar el antes y
el después y que quede en un paso que se deshace): aquí nunca se actualiza nada solo.

Los ids son la clave del enlace: lo de una capa técnica conserva el suyo; lo dibujado a mano toma el del nodo
de VECTOR, cuántos trozos tiene y cuál es («n4f.4.2»). Si el nodo cambia de número de trozos no se sabe cuál es cuál:
ids nuevos, y lo que colgaba de los de antes se señala en vez de irse a otro sitio. En un SVG los nodos no tienen id
propio, así que no se actualiza: se vuelve a traer.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os

from sketch2d import model as SK
from sketch2d import vector_bridge as VB

from . import doc as D


def _open(path: str, layer: str | None):
    """(grupo que se usa, matriz del padre, origen en px, kind)"""
    import vector_model as VM
    import vector_technical as VT
    if path.lower().endswith(".svg"):
        import vector_svg as VS
        with open(path, "rb") as f:
            g, rep = VS.parse_svg(f.read(), untrusted=True)
        return g, None, (0.0, float(rep.height)), "svg"
    vd = VM.load(path)
    root = vd["root"]
    if layer:
        g = next((x for x in VM.layers(vd) if x["id"] == layer), None)
        if g is None:
            raise ValueError("La capa del dibujo ya no existe")
    else:
        g = next(iter(VT.technical_layers(vd)), None) or root
    m = None if g is root else root.get("transform")
    return g, m, None if VT.is_technical(g) else VT.default_origin(vd), "vector"


def _outlines(node: dict) -> dict:
    """Copia con los textos (y trazos de pincel) en contornos."""
    import vector_geom as VG
    import vector_render  # noqa: F401 - da los contornos del texto
    n = dict(node)
    if n.get("type") == "group":
        n["children"] = [_outlines(c) for c in n.get("children", []) if c.get("visible", True)]
    elif n.get("type") in ("text", "brush"):
        p = VG.to_path(n)
        n = {**p, "id": node["id"], "transform": node.get("transform", p.get("transform"))}
    return n


def _leaves(node: dict):
    if node.get("type") == "group":
        for c in node.get("children", []):
            yield from _leaves(c)
    else:
        yield node


def read(path: str, layer: str | None = None) -> tuple[dict, dict]:
    """(croquis en mm, {kind, layer, sig, nodes, skipped, stale})."""
    g, m, origin, kind = _open(path, layer)
    g = _outlines(g)
    sk, rep = VB.from_vector(g, parent_matrix=m, origin=origin, units="mm")
    # lo dibujado a mano: ids que dicen de qué nodo y de qué trozo vienen
    stale = set(rep["changed"])
    order = []
    for k, n in enumerate(_leaves(g)):
        data = n.get("sketch")
        if data and n["id"] not in stale:
            continue
        ents = VB.node_entities(n)
        base = f"svg{k}" if kind == "svg" else n["id"]
        order += [f"{base}.{len(ents)}.{i}" for i in range(len(ents))]
    if len(order) != len(rep["converted"]):
        raise ValueError("El dibujo no se deja leer por trozos")
    ren = dict(zip(rep["converted"], order))
    for e in sk["entities"]:
        e["id"] = ren.get(e["id"], e["id"])
    for x in sk["constraints"] + sk["dims"]:
        x["of"] = [ren.get(i, i) for i in x["of"]]
    return sk, {"kind": kind, "layer": layer or (g["id"] if kind == "vector" and g.get("layer") else None), "sig": signature(sk),
                "nodes": [n["id"] for n in _leaves(g)] if kind == "vector" else [], "skipped": rep["skipped"],
                "stale": rep["stale"]}


def signature(sk: dict) -> str:
    """Huella del croquis: lo que se ve, no cuándo se guardó el dibujo."""
    keep = {k: sk[k] for k in ("units", "entities", "constraints", "dims")}
    return hashlib.sha256(json.dumps(keep, sort_keys=True).encode()).hexdigest()


def from_file(doc: dict, path: str, layer: str | None = None, plane="XY") -> str:
    """Trae el dibujo como croquis nuevo de `doc`, enlazado. Devuelve el id de la operación."""
    path = os.path.abspath(path)
    sk, info = read(path, layer)
    sid = f"s{1 + max([int(s['id'][1:]) for s in doc['sources'] if s['id'][1:].isdigit()], default=0)}"
    doc["sources"].append({"id": sid, "path": path, "kind": info["kind"], "layer": info["layer"], "sig": info["sig"],
                           "nodes": info["nodes"]})
    return D.add(doc, "sketch", plane=plane, source=sid, sketch=sk)


def state(src: dict) -> str:
    """ok | modified | missing"""
    if not os.path.isfile(src["path"]):
        return "missing"
    try:
        return "ok" if read(src["path"], src.get("layer"))[1]["sig"] == src["sig"] else "modified"
    except (ValueError, OSError):
        return "missing"


def refresh(doc: dict, sid: str) -> dict:
    """Otro documento con el croquis al día. Las cotas que mandan puestas en FORMS siguen si lo que miden sigue."""
    out = copy.deepcopy(doc)
    src = next(s for s in out["sources"] if s["id"] == sid)
    if src["kind"] == "svg":
        raise ValueError("Un SVG no se puede actualizar: vuelve a traerlo")
    sk, info = read(src["path"], src.get("layer"))
    ids = {e["id"] for e in sk["entities"]}
    for f in out["features"]:
        if f.get("source") != sid:
            continue
        new = copy.deepcopy(sk)
        for k in ("constraints", "dims"):
            have = {x["id"] for x in new[k]}
            new[k] += [x for x in f["sketch"][k] if x["id"] not in have and all(i in ids for i in x["of"])]
        new["next"] = max(new.get("next", 1), f["sketch"].get("next", 1))
        f["sketch"] = SK.clean(new)
    src.update(sig=info["sig"], nodes=info["nodes"])
    return out

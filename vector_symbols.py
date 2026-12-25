"""VECTOR: símbolos (sin Qt). Copias enlazadas al estilo de Affinity: editar una cambia todas.

- `doc["symbols"]` = {id: {"id", "name", "children": [...]}}: el original de cada símbolo, en coordenadas del
  propio símbolo (las del grupo de una copia).
- Una copia es un **grupo normal** con `g["symbol"] = id` y sus hijos son una copia de los del original (con ids
  propios). Por eso se elige, se mueve, se gira, se pinta, entra en el PDF y en el SVG y se edita por dentro como
  cualquier grupo, sin código aparte en el lienzo ni en el pintor. Lo de la propia copia (su matriz, opacidad,
  nombre, visible…) es solo suyo.
- `sync(tx, doc)` se llama al cerrar cada paso del historial (`vector_history.HOOKS`): si en el paso cambió algo
  dentro de una copia, el original pasa a ser lo de esa copia y las demás se rehacen igual. Va en el mismo paso:
  deshacer lo devuelve todo a la vez.
- Duplicar o copiar y pegar una copia da otra copia enlazada (la marca viaja con el grupo). «Desvincular» la
  convierte en un grupo suelto. Borrar todas las copias no borra el símbolo (sigue en la lista); borrar el símbolo
  desvincula sus copias.
- SVG: las copias salen como grupos (`data-pf-symbol` no se escribe todavía): otros programas los ven igual.
"""
from __future__ import annotations

import copy
import json

import vector_geom as VG
import vector_model as VM


def symbols(doc: dict) -> dict:
    return doc.get("symbols") or {}


def symbol_list(doc: dict) -> list[dict]:
    return sorted(symbols(doc).values(), key=lambda s: s.get("name", "").lower())


def instances(doc: dict, sid: str | None = None) -> list[dict]:
    syms = symbols(doc)
    out = []
    for n, _, _ in VM.walk(doc["root"]):
        if n.get("type") == "group" and n.get("symbol") in syms and (sid is None or n["symbol"] == sid):
            out.append(n)
    return out


def is_instance(doc: dict, n: dict | None) -> bool:
    return bool(n) and n.get("type") == "group" and n.get("symbol") in symbols(doc)


def _strip(x):
    """Sin ids: lo que se compara entre copias."""
    if isinstance(x, dict):
        return {k: _strip(v) for k, v in x.items() if k != "id"}
    if isinstance(x, list):
        return [_strip(v) for v in x]
    return x


def fingerprint(children: list) -> str:
    return json.dumps(_strip(children), sort_keys=True, separators=(",", ":"))


def _fresh(children: list) -> list:
    return [VM.clone(c) for c in children]


# ------------------------------------------------------------------ operaciones (con deshacer)

def _ensure_table(tx, doc: dict) -> dict:
    if not isinstance(doc.get("symbols"), dict):
        tx.set(doc, "symbols", {})
    return doc["symbols"]


def create(tx, doc: dict, ids, name: str = "") -> str | None:
    """Convierte lo elegido en un símbolo y lo deja como su primera copia. Un solo grupo se usa tal cual; si no,
    se agrupan. → id de la copia (el grupo)."""
    import vector_ops as VO
    ids = list(ids)
    if not ids:
        return None
    n = VM.find(doc, ids[0])[0] if len(ids) == 1 else None
    if n is not None and n.get("type") == "group" and not n.get("layer") and not is_instance(doc, n):
        gid = ids[0]
    else:
        gid = VO.group(tx, doc, ids)
        if gid is None:
            return None
    g = VM.find(doc, gid)[0]
    table = _ensure_table(tx, doc)
    sid = VM.new_id()
    names = [s.get("name", "") for s in table.values()]
    name = (name or "").strip() or VM.unique_name(names, "Símbolo")
    tx.set(table, sid, {"id": sid, "name": name, "children": copy.deepcopy(g["children"])})
    tx.set(g, "symbol", sid)
    tx.set(g, "name", name)
    return gid


def place(tx, doc: dict, sid: str, layer_id: str | None = None, x: float | None = None,
          y: float | None = None) -> str | None:
    """Pone una copia nueva del símbolo con el centro en (x, y) del mundo (sin punto: donde estaba el original).
    → id de la copia."""
    import vector_ops as VO
    s = symbols(doc).get(sid)
    if s is None:
        return None
    g = VM.group(_fresh(s["children"]), name=s.get("name", "Símbolo"))
    g["symbol"] = sid
    lay = VM.find(doc, layer_id)[0] if layer_id else None
    if lay is None or lay.get("type") != "group":
        lay = VM.layers(doc)[-1]
    if x is not None and y is not None:
        box = VG.node_bbox(g, VM.IDENTITY) if g["children"] else None
        cx, cy = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2) if box else (0.0, 0.0)
        P = VG.inv(VG.world_matrix(doc, lay["id"]))
        lx, ly = VG.apply(P, x, y)
        g["transform"] = VG.translate(lx - cx, ly - cy)
    return VO.add_node(tx, doc, g, lay["id"])


def detach(tx, doc: dict, ids) -> list[str]:
    """Las copias elegidas pasan a ser grupos sueltos. → ids desvinculados."""
    out = []
    for i in ids:
        n = VM.find(doc, i)[0]
        if is_instance(doc, n):
            tx.unset(n, "symbol")
            out.append(i)
    return out


def rename(tx, doc: dict, sid: str, name: str) -> None:
    """Cambia el nombre del símbolo (y el de las copias que se llamaban como él)."""
    s = symbols(doc).get(sid)
    name = (name or "").strip()
    if s is None or not name:
        return
    old = s.get("name")
    for g in instances(doc, sid):
        if g.get("name") == old:
            tx.set(g, "name", name)
    tx.set(s, "name", name)


def delete_symbol(tx, doc: dict, sid: str) -> int:
    """Quita el símbolo de la lista; sus copias se quedan como grupos sueltos. → cuántas había."""
    table = symbols(doc)
    if sid not in table:
        return 0
    insts = instances(doc, sid)
    for g in insts:
        tx.unset(g, "symbol")
    tx.unset(table, sid)
    return len(insts)


# ------------------------------------------------------------------ sincronizar al cerrar un paso

def _touched_ids(tx) -> set[int]:
    out = set()
    for op in tx.ops:
        if op[0] in ("set", "ins", "del", "list"):
            out.add(id(op[1]))
    return out


def _inside_ids(g: dict) -> set[int]:
    """Los dicts y listas de dentro de una copia (no el propio grupo: su matriz u opacidad son solo suyas)."""
    out = {id(g["children"])}
    for c in g["children"]:
        for n, _, _ in VM.walk(c):
            out.add(id(n))
            for k in ("children", "style", "subs", "pts", "transform", "on_path"):
                if k in n:
                    out.add(id(n[k]))
    return out


def adopt(tx, doc: dict) -> list[str]:
    """Copias que traen un símbolo que el documento no tiene (pegadas de otro documento o de un SVG): el
    símbolo se crea con la primera. → ids de símbolo nuevos."""
    out = []
    for n, _, _ in VM.walk(doc["root"]):
        sid = n.get("symbol") if n.get("type") == "group" else None
        if not sid or sid in symbols(doc):
            continue
        table = _ensure_table(tx, doc)
        tx.set(table, sid, {"id": sid, "name": n.get("name") or "Símbolo",
                            "children": copy.deepcopy(n["children"])})
        out.append(sid)
    return out


def sync(tx, doc: dict) -> str | None:
    """Si en el paso cambió algo dentro de una copia: original = esa copia y las demás igual. → id del símbolo."""
    if not tx.ops:
        return None
    adopt(tx, doc)
    table = symbols(doc)
    if not table:
        return None
    touched = _touched_ids(tx)
    insts = instances(doc)
    src = None
    for g in insts:
        if touched & _inside_ids(g):
            s = table[g["symbol"]]
            if fingerprint(g["children"]) != fingerprint(s["children"]):
                src = g
                break
    if src is None:
        return None
    sid = src["symbol"]
    s = table[sid]
    tx.set(s, "children", copy.deepcopy(src["children"]))
    for g in insts:
        if g is not src and g.get("symbol") == sid:
            tx.assign(g["children"], _fresh(src["children"]))
    return sid


def install(history, doc_of) -> bool:
    """Engancha `sync` al historial (una vez): `doc_of()` da el documento actual (cambia al abrir otro).
    Punto de enganche de la ventana: `VSYM.install(self.history, lambda: self.doc)` al crear el historial."""
    hooks = getattr(history, "before_commit", None)
    if hooks is None or getattr(history, "_symbols_hook", False):
        return False
    hooks.append(lambda tx: sync(tx, doc_of()) if doc_of() is not None else None)
    history._symbols_hook = True
    return True

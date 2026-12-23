"""Las piezas para láser en un dibujo de VECTOR, enlazadas con su pieza de FORMS (D-300, pantallas 6 y 8), sin Qt.

En el dibujo, `doc["laser"]` = {form, kind, name, pieces: [{key, same, name, count, sig, at, nodes, labels, mark, facts}]}: de dónde salió cada
contorno (`sig` = su receta), dónde se puso (mm) y cómo estaba al traerlo (`mark`: si se retoca aquí, se sabe). Si la pieza cambia en FORMS no se
toca nada: `changed` lo dice, y `update` la rehace solo si se pide, en un paso que se deshace. `leave` = dejarla como está hasta que cambie otra vez.
"""
from __future__ import annotations

import copy
import hashlib
import json

from sketch2d import geom as GE
from sketch2d import model as M
from sketch2d import vector_bridge as VB

from . import kinds as K
from . import laser as L
from . import sheet as S
from .sheet import num

LABELS = "Rótulos"
NAMES = {S.UP: "PLIEGUES ARRIBA", S.DOWN: "PLIEGUES ABAJO"}
DASH = {S.UP: [12, 6], S.DOWN: [12, 4, 2, 4]}


def _sha(x) -> str:
    return hashlib.sha256(json.dumps(x, sort_keys=True, default=str, ensure_ascii=False).encode("utf-8")).hexdigest()


def group(r: dict) -> str:
    return f"{r['material'] or 'Sin material'} · {num(r['t'])} mm"


# ---------------------------------------------------------------------------------------------- la pieza de FORMS
def source(cfg: str, form: str, kind: str) -> tuple[dict, str] | None:
    """(documento, su carpeta) como está guardado; None si ya no está."""
    from . import assembly as A
    from .store import STORE
    st = A.STORE if kind == "assembly" else STORE
    try:
        return st.load(cfg, form), st.project_dir(cfg, form)
    except (OSError, ValueError):
        return None


def signs(doc: dict, folder: str) -> dict[str, tuple[str, int]]:
    """{pieza: (huella de lo que la hace ser como es, cuántas)}, sin motor."""
    return {t["key"]: (_sha([t.get("plan"), t["body"], t["material"], L.clean(t["own"])]), t["count"]) for t in L.targets(doc, folder)}


def _sig(now: dict, same: list[str]) -> str:
    return _sha([now.get(k) for k in sorted(same)])


def rows(engine, doc: dict, folder: str, cfg: str, cancel=None) -> list[dict]:
    """Las filas de hoy, con las cifras del último taller."""
    from render3d import materials as MT

    from . import materials as FM
    from .shops import Shops
    shops, dens = Shops(cfg), FM.densities(MT.Library(cfg), *doc["parts"])
    sid = shops.last()[0] or next((p["id"] for p in shops.all()), "")
    out = []
    for t in L.targets(doc, folder):
        shop, hole = L.figures(shops, sid, t["material"])
        out.append(L.one(engine, t, shop, hole, dens.get(t["material"]), None, cancel))
    return L.twins(out)


def facts(r: dict) -> dict[str, str]:
    """Lo que mide, en pocas líneas, para decir qué ha cambiado."""
    ds: dict[str, int] = {}
    for e in r["sketch"]["entities"]:
        if e["type"] == "circle" and e.get("layer") == S.CUT:
            ds[num(2 * e["r"])] = ds.get(num(2 * e["r"]), 0) + 1
    return {"Medida": " × ".join(num(x) for x in r["size"]) + " mm", "Material y grueso": group(r), "Cuántas": str(r["count"]),
            "Agujeros": " · ".join((f"{n} × " if n > 1 else "") + f"Ø {d}" for d, n in ds.items()) or "ninguno", "Del láser sale": "En bruto" if r["kind"] == "raw" else "Acabada"}


def differs(p: dict, r: dict) -> list[tuple[str, str, str]]:
    """[(qué, aquí, en FORMS)]"""
    new = facts(r)
    out = [(k, v, new[k]) for k, v in p["facts"].items() if new.get(k) != v]
    return out or [("Contorno", "el de antes", "ha cambiado")]


# ---------------------------------------------------------------------------------------------- ponerlas en el dibujo
def _layer(tx, doc: dict, name: str, origin) -> dict:
    import vector_model as VM
    import vector_technical as VTE
    for g in VM.layers(doc):
        if g.get("name") == name and (g.get(VTE.KEY) or name == LABELS):
            return g
    if name == LABELS:
        g = VM.group([], LABELS, layer=True)
        tx.append(VM.layers(doc), g)
        return g
    top = next((g for g in VM.layers(doc) if g.get("name") == LABELS), None)
    lid = VTE.new_layer(tx, doc, name=name, origin=origin)
    g = VM.find(doc, lid)[0]
    if top is not None:                                          # los rótulos, siempre encima
        ls = VM.layers(doc)
        tx.remove(ls, g)
        tx.insert(ls, next(i for i, x in enumerate(ls) if x is top), g)
    return g


def _mark(doc: dict, ids: list[str]) -> str:
    """Cómo están esos nodos: si alguien los retoca o los quita, cambia. Moverlos todos juntos no cuenta."""
    import vector_model as VM
    from vector_geom import node_bbox
    ns = [got[0] for i in ids if (got := VM.find(doc, i))]
    if not ns:
        return ""
    bs = [node_bbox(n, n.get("transform")) for n in ns]
    x, y = min(b[0] for b in bs), min(b[1] for b in bs)
    return _sha([len(ns), [[n["type"], *(round(v - o, 2) for v, o in zip(b, (x, y, x, y)))] for n, b in zip(ns, bs)]])


def put(tx, doc: dict, r: dict, dx: float, dy: float, origin) -> dict:
    """Los nodos de una pieza, cada cosa en su capa, y su rótulo. Devuelve su ficha."""
    import vector_model as VM
    import vector_technical as VTE
    import vector_technical_draw as TD
    sk, nodes = r["sketch"], []
    used = M.used_points(sk)
    for name in dict.fromkeys(e.get("layer") for e in sk["entities"] if e["type"] != "point"):
        g = _layer(tx, doc, group(r) if name == S.CUT else NAMES.get(name, name), origin)
        ents = [VB.transform(VB.inline(sk, e), (1, 0, 0, 1, dx, dy)) for e in sk["entities"] if e.get("layer") == name and e["id"] not in used]
        ids = TD.add_entities(tx, doc, g, ents)
        for i in ids if name in DASH else ():
            n = VM.find(doc, i)[0]
            tx.set(n, "style", {**n["style"], "dash": list(DASH[name])})
        nodes += ids
    px, g, labels = VTE.PX_PER_MM, _layer(tx, doc, LABELS, origin), []
    x0, _y0, _x1, y1 = GE.bbox(sk, False)
    size = " × ".join(num(x) for x in r["size"])
    for text, mm, up in ((f"{r['name']} · × {r['count']}", 5.0, 8.0), (f"{group(r)} · {size}", 3.5, 2.5)):
        n = VM.text(text, origin[0] + (x0 + dx) * px, origin[1] - (y1 + dy + up) * px, VM.style(fill="#05070F", stroke=None), size=mm * px)
        tx.append(g["children"], n)
        labels.append(n["id"])
    return {"key": r["key"], "same": list(r["same"]), "name": r["name"], "count": r["count"], "at": [dx, dy], "nodes": nodes, "labels": labels, "facts": facts(r)}


def link(doc: dict, made: list[dict], form: dict, folder: str) -> None:
    """Apunta en el dibujo de dónde salió cada pieza."""
    now = signs(form, folder)
    for p in made:
        p["sig"], p["mark"] = _sig(now, p["same"]), _mark(doc, p["nodes"])
    doc["laser"] = {"form": form["id"], "kind": K.of(form), "name": form["name"], "pieces": made}


# ---------------------------------------------------------------------------------------------- ¿ha cambiado?
def changed(doc: dict, cfg: str) -> dict | None:
    """{doc, folder, pieces: [las que han cambiado]}; None si no hay nada que decir (sin enlace, igual, o la pieza ya no está)."""
    ln = doc.get("laser")
    if not isinstance(ln, dict) or not isinstance(ln.get("pieces"), list):
        return None
    got = source(cfg, str(ln.get("form")), str(ln.get("kind")))
    if got is None:
        return None
    try:
        now = signs(*got)
    except (OSError, ValueError, KeyError):
        return None
    ps = [p for p in ln["pieces"] if any(k in now for k in p["same"]) and _sig(now, p["same"]) not in (p.get("sig"), p.get("left"))]
    return {"doc": got[0], "folder": got[1], "now": now, "pieces": ps} if ps else None


def touched(doc: dict, p: dict) -> bool:
    """¿Se ha retocado aquí su contorno?"""
    return _mark(doc, p["nodes"]) != p.get("mark")


def leave(tx, doc: dict, ps: list[dict], now: dict) -> None:
    for p in ps:
        tx.set(p, "left", _sig(now, p["same"]))


def update(tx, doc: dict, p: dict, rs: list[dict], now: dict) -> bool:
    """Rehace esa pieza con lo que hay en FORMS, en su sitio. False si ahora no se puede cortar."""
    import vector_model as VM
    r = next((r for r in rs if p["key"] in r["same"]), None) or next((r for r in rs if set(p["same"]) & set(r["same"])), None)
    if r is None or r["kind"] == "no" or not r["sketch"]:
        return False
    origin = None
    for i in [*p["nodes"], *p["labels"]]:
        got = VM.find(doc, i)
        if got:
            origin = origin or (got[1].get("sketch_meta") or {}).get("origin")
            tx.remove(got[1]["children"], got[0])
    if origin is None:
        origin = next((g["sketch_meta"]["origin"] for g in VM.layers(doc) if g.get("sketch_meta")), None)
    if origin is None:
        return False
    new = put(tx, doc, r, *p["at"], origin)
    mine = {k for q in doc["laser"]["pieces"] if q is not p for k in q["same"]}
    new["same"] = [k for k in new["same"] if k not in mine]
    new["sig"], new["mark"], new["left"] = _sig(now, new["same"]), _mark(doc, new["nodes"]), ""
    for k, v in new.items():
        tx.set(p, k, copy.deepcopy(v))
    return True

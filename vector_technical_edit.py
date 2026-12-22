"""VECTOR · retocar la capa técnica (D-216, pieza 4; sin Qt): recortar, alargar, redondear esquina y partir.

Las cuentas son las de `sketch2d.edit` (exactas). Aquí se lee la capa como croquis sabiendo qué nodo es cada
entidad, se calcula lo que se verá antes de tocar (`Preview`) y se escribe el resultado en la capa en **un** paso de
deshacer, cambiando solo los nodos afectados (`apply`).

- `Model.read(doc, layer)`: el croquis de la capa con el id de cada entidad = el id de su nodo (una copia de la capa
  con `sketch["id"] = node["id"]`: los ids de nodo son únicos en el documento). Lo que no es exacto (dibujado o
  cambiado a mano fuera de la capa técnica) entra con ids nuevos y no se puede retocar: se dice por qué.
- `pick(model, p_mm, radius_mm)`: la curva más cercana al clic.
- `trim_preview` / `extend_preview` / `fillet_preview` / `split_preview` → `Preview(ok, text, sketch, report, show)`:
  `show` = lo que el lienzo pinta (en mm: el trozo que se va, hasta dónde llega, el arco nuevo, el punto de corte)
  y `text` = la frase de la barra; cuando no se puede, `ok` = False y `text` dice por qué (textos aprobados, VTec2).
- `apply(tx, doc, layer, model, preview)`: los nodos que cambian se sustituyen en su sitio, los que desaparecen se
  quitan y los nuevos van detrás del nodo del que salen (con su mismo estilo).
"""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field

import vector_model as VM
import vector_technical as VTE
from sketch2d import edit as ED
from sketch2d import geom as GE
from sketch2d import model as SM
from sketch2d import tol
from sketch2d import vector_bridge as VB

KIND = {"line": "línea", "arc": "arco", "circle": "círculo", "ellipse": "elipse", "bspline": "curva libre"}
NOT_EXACT = ("Esa línea se cambió fuera de la capa técnica y ya no es exacta: no se puede retocar. "
             "Deshaz el cambio, o pásala a capa normal y otra vez a técnica.")


class Model:
    """El croquis de una capa técnica con el nodo de cada entidad."""

    def __init__(self, sk, nodes, layer):
        self.sk = sk
        self.nodes = nodes          # eid -> (nodo, padre, matriz del mundo del padre)
        self.layer = layer

    @classmethod
    def read(cls, doc: dict, layer: dict) -> "Model":
        nodes = {}
        root_m = doc["root"].get("transform", VB.IDENT)

        def walk(n, parent, pm):
            m = VB.mul(pm, n.get("transform", VB.IDENT))
            for ch in n.get("children", []):
                if not ch.get("visible", True):
                    continue
                if ch.get("type") == "group":
                    walk(ch, ch, m)
                elif ch.get("sketch") and ch["sketch"].get("sig") == VB._sig(ch):
                    nodes[ch["id"]] = (ch, n, m)
        walk(layer, layer, root_m)
        copy_ = copy.deepcopy(layer)

        def retag(n):
            for ch in n.get("children", []):
                if ch.get("type") == "group":
                    retag(ch)
                elif ch.get("id") in nodes:
                    ch["sketch"]["id"] = ch["id"]
        retag(copy_)
        sk, _rep = VB.from_vector(copy_, parent_matrix=root_m)
        nodes = {k: v for k, v in nodes.items() if any(e["id"] == k for e in sk["entities"])}
        return cls(sk, nodes, layer)


@dataclass
class Preview:
    ok: bool
    text: str
    sketch: dict | None = None
    report: dict | None = None
    show: list = field(default_factory=list)       # [("remove"|"add"|"mark", entidad en línea o punto, mm)]
    extra: dict = field(default_factory=dict)


def _fmt(v, unit="mm"):
    return f"{v:.3f}".rstrip("0").rstrip(".").replace(".", ",") + (f" {unit}" if unit else "")


def pick(model: Model, p, radius: float):
    """(id, parámetro, distancia) de la curva más cercana a `p` (mm) a menos de `radius`, o None."""
    best = None
    for e in SM.curves(model.sk):
        cv = GE.curve(model.sk, e)
        t, _q, d = cv.nearest(p)
        if d > radius:
            continue
        key = (round(d, 9), bool(e.get("construction")))   # a igual distancia, gana la que no es de construcción
        if best is None or key < best[3]:
            best = (e["id"], t, d, key)
    return best[:3] if best else None


def _inline(sk, eid):
    return VB.inline(sk, SM.get(sk, eid))


def _span(sk, eid, a, b, n=64):
    """Puntos (mm) de la curva entre dos parámetros (para pintar)."""
    cv = GE.curve(sk, SM.get(sk, eid))
    return [cv.point(a + (b - a) * i / n) for i in range(n + 1)]


def _mapped(model: Model, eid: str) -> bool:
    return eid in model.nodes


# ------------------------------------------------------------------ recortar

def trim_preview(model: Model, eid: str, p) -> Preview:
    sk = model.sk
    ent = SM.get(sk, eid)
    if not _mapped(model, eid):
        return Preview(False, NOT_EXACT)
    cv = GE.curve(sk, ent)
    tp = cv.nearest(p)[0]
    cuts = ED._cuts(sk, ent, cv)
    if cv.closed:
        if ent["type"] == "circle":
            cuts = sorted({t % 1.0 for t in cuts})
        if len(cuts) < 2:
            return Preview(False, f"Este {KIND[ent['type']]} no se cruza con nada en dos sitios: no hay de dónde a "
                                  "dónde recortar.")
        span = cv.t1 - cv.t0
        rp = (tp - cv.t0) % span
        rel = sorted((t - cv.t0) % span for t in cuts)
        lo = max([r for r in rel if r <= rp], default=rel[-1] - span)
        hi = min([r for r in rel if r > rp], default=rel[0] + span)
        gone = _span(sk, eid, cv.t0 + lo, cv.t0 + hi)
    elif not cuts:
        new, rep = ED.trim(sk, eid, p)
        return Preview(True, "Esta línea no se cruza con nada: no hay de dónde a dónde recortar. ¿Borrarla entera? "
                             "Clic otra vez para borrarla.", new, rep, [("remove", _span(sk, eid, cv.t0, cv.t1))],
                       {"whole": True})
    else:
        lo = max([t for t in cuts if t <= tp], default=cv.t0)
        hi = min([t for t in cuts if t > tp], default=cv.t1)
        gone = _span(sk, eid, lo, hi)
    try:
        new, rep = ED.trim(sk, eid, p)
    except ED.EditError as e:
        return Preview(False, str(e))
    return Preview(True, "Clic: se va el trozo en rojo y lo que queda sigue unido.", new, rep, [("remove", gone)])


# ------------------------------------------------------------------ alargar

def extend_preview(model: Model, eid: str, p) -> Preview:
    sk = model.sk
    ent = SM.get(sk, eid)
    t = ent["type"]
    if t == "circle":
        return Preview(False, "Un círculo no tiene extremos: no se puede alargar.")
    if t in ("ellipse", "bspline"):
        return Preview(False, f"Alargar una {KIND[t]} llegará más adelante; hoy, líneas y arcos.")
    if not _mapped(model, eid):
        return Preview(False, NOT_EXACT)
    try:
        new, rep = ED.extend(sk, eid, p)
    except ED.EditError as e:
        return Preview(False, str(e) + ".")
    old = GE.curve(sk, ent)
    cv = GE.curve(new, SM.get(new, eid))
    gain = cv.length() - old.length()
    return Preview(True, f"Clic: crece {_fmt(gain)} hasta la siguiente que encuentra.", new, rep,
                   [("add", [cv.point(cv.t0 + (cv.t1 - cv.t0) * i / 64) for i in range(65)])], {"gain": gain})


# ------------------------------------------------------------------ redondear esquina

def _fits(sk, new, ids) -> bool:
    """El arco cabe si las dos curvas se acortan (no hay que alargarlas para llegar a él)."""
    for eid in ids:
        e = SM.get(sk, eid)
        if e["type"] == "circle":
            continue
        a = GE.curve(sk, e).length()
        b = GE.curve(new, SM.get(new, eid)).length()
        if b > a + 1e-9 * max(1.0, a):
            return False
    return True


def max_radius(sk, e1, e2, p1, p2) -> float | None:
    """El mayor radio que cabe (bisección sobre `_fits`); None si no cabe ninguno."""
    box = GE.bbox(sk, True)
    hi = math.hypot(box[2] - box[0], box[3] - box[1])
    lo, ok = 0.0, None
    for _ in range(60):
        mid = (lo + hi) / 2
        if mid <= tol.LINEAR:
            break
        try:
            new, _rep = ED.fillet(sk, e1, e2, mid, p1, p2)
            good = _fits(sk, new, (e1, e2))
        except ED.EditError:
            good = False
        if good:
            lo, ok = mid, mid
        else:
            hi = mid
        if hi - lo < 1e-4:
            break
    return ok


def fillet_preview(model: Model, e1: str, e2: str, r: float | None, p1, p2) -> Preview:
    sk = model.sk
    if e1 == e2:
        return Preview(False, "Toca otra línea: la esquina se redondea entre dos.")
    for eid in (e1, e2):
        t = SM.get(sk, eid)["type"]
        if t in ("ellipse", "bspline"):
            return Preview(False, "Redondear con una elipse o una curva libre llegará más adelante; hoy, líneas, arcos "
                                  "y círculos.")
        if not _mapped(model, eid):
            return Preview(False, NOT_EXACT)
    if r is None or not r > tol.LINEAR:
        return Preview(False, "Escribe el radio (por ejemplo 6) y vuelve a tocar.")
    try:
        new, rep = ED.fillet(sk, e1, e2, r, p1, p2)
        fits = _fits(sk, new, (e1, e2))
    except ED.EditError:
        new, rep, fits = None, None, False
    if not fits:
        m = max_radius(sk, e1, e2, p1, p2)
        if m is None:
            return Preview(False, f"R {_fmt(r, '')} no cabe entre estas dos líneas. Redondear con una elipse llegará "
                                  "más adelante.")
        return Preview(False, f"R {_fmt(r, '')} no cabe entre estas dos líneas (máximo R {_fmt(math.floor(m * 100 + 0.01) / 100, '')}). "
                              "Redondear con una elipse llegará más adelante.", extra={"max": m})
    arc = next(e for e in new["entities"] if e["id"] in rep["added"] and e["type"] == "arc")
    cv = GE.curve(new, arc)
    return Preview(True, f"Clic: esquina R {_fmt(r)}.", new, rep,
                   [("add", [cv.point(cv.t0 + (cv.t1 - cv.t0) * i / 48) for i in range(49)])])


# ------------------------------------------------------------------ partir

def split_preview(model: Model, eid: str | None, p, t: float | None = None) -> Preview:
    if eid is None:
        return Preview(False, "Toca una línea: un punto suelto no se puede partir.")
    sk = model.sk
    ent = SM.get(sk, eid)
    if not _mapped(model, eid):
        return Preview(False, NOT_EXACT)
    cv = GE.curve(sk, ent)
    if t is None:
        t = cv.nearest(p)[0]
    q = cv.point(t)
    if cv.closed:
        # un círculo o una elipse entera se abre por ese punto (queda un arco que empieza y acaba ahí)
        new, rep = ED.split(sk, eid, [t])
        return Preview(True, f"Clic: el {KIND[ent['type']]} se abre aquí; queda una sola pieza que empieza y acaba en "
                             "este punto.", new, rep, [("mark", q)])
    eps = (cv.t1 - cv.t0) * 1e-9
    if not cv.t0 + eps < t < cv.t1 - eps:
        return Preview(False, "Ahí ya acaba la línea: toca entre sus dos extremos.")
    new, rep = ED.split(sk, eid, [t])
    a, b = cv.length(cv.t0, t), cv.length(t, cv.t1)
    return Preview(True, f"Clic: quedan dos partes de {_fmt(a)} y {_fmt(b)} que recuerdan de dónde vienen.", new, rep,
                   [("mark", q)])


# ------------------------------------------------------------------ escribir en la capa

def apply(tx, doc: dict, layer: dict, model: Model, pv: Preview) -> list[str]:
    """Escribe el resultado de `pv` en la capa (un paso con `tx`). Devuelve los ids de nodo nuevos."""
    new, rep = pv.sketch, pv.report
    origin = (layer.get("sketch_meta") or {}).get("origin") or (0.0, 0.0)
    out = []
    old_types = {e["id"]: e["type"] for e in model.sk["entities"]}
    curve = lambda eid: old_types.get(eid, "point") != "point"   # noqa: E731  (los puntos no son nodos)
    rep = {"changed": [e for e in rep["changed"] if curve(e)], "removed": [e for e in rep["removed"] if curve(e)],
           "added": rep["added"]}
    touched = list(dict.fromkeys(rep["changed"] + rep["removed"]))
    for eid in touched:
        if eid not in model.nodes:
            raise ED.EditError(NOT_EXACT)

    def node_for(eid, like):
        ent = SM.get(new, eid)
        _n, parent, pm = model.nodes[like]
        Mx = VB.mul(VB.inv(pm), VB.mm_to_px(origin))
        n = VB.entity_node(VB.transform(VB.inline(new, ent), Mx), copy.deepcopy(like_node(like)["style"]))
        n["sketch"]["id"] = n["id"]
        return n, parent

    def like_node(eid):
        return model.nodes[eid][0]

    # los que cambian, en su sitio (mismo id de nodo)
    for eid in rep["changed"]:
        if eid in rep["removed"] or not any(e["id"] == eid for e in new["entities"]):
            continue
        n, parent = node_for(eid, eid)
        old = like_node(eid)
        n["id"] = old["id"]
        n["sketch"]["id"] = old["id"]
        n["name"] = old.get("name", n["name"])
        for k in ("visible", "locked", "transform"):
            if k in old and k != "transform":
                n[k] = old[k]
        tx.replace(old, n)            # el mismo dict: selección y referencias siguen valiendo
    # los nuevos, detrás del nodo del que salen (o del primero que cambió)
    for eid in rep["added"]:
        ent = SM.get(new, eid)
        if ent["type"] == "point":
            continue
        src = ent.get("from") or next((c for c in rep["changed"] if c in model.nodes), None) or touched[0]
        n, parent = node_for(eid, src)
        anchor = like_node(src)
        i = next((k for k, c in enumerate(parent["children"]) if c is anchor), len(parent["children"]) - 1)
        tx.insert(parent["children"], i + 1, n)
        out.append(n["id"])
    # los que desaparecen
    for eid in rep["removed"]:
        old = like_node(eid)
        _n, parent, _pm = model.nodes[eid]
        tx.remove(parent["children"], old)
    _ = (VM, VTE)
    return out

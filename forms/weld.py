"""La pieza soldada de FORMS (D-282), sin Qt ni OCCT: líneas en 3D con su perfil, cómo se encuentran, placas y cordones.

Va en su pieza del documento (`part["weld"]`); `part["features"]` queda para lo que se hace después de soldar, sobre el conjunto:

```json
{"next": 9, "points": {"n1": [0, 0, 760]}, "lines": [{"id": "l1", "a": "n1", "b": "n2"}],
 "rules": [relaciones y cotas del croquis, `forms.weld_sketch`], "bends": [curvas de tubo doblado, `forms.weld_bend`],
 "profiles": {"shs/40×40×3": {perfil entero, `forms.profiles.portable`}},
 "members": [{"id": "m1", "line": "l1", "profile": "…", "align": [-1, 1], "angle": 0, "material": "Acero S235", "name": "Marco",
              "ends": {"a": {"type": "miter", "with": "m2", "gap": 0}}}],
 "plates": [{"id": "g1", "type": "gusset", …}], "beads": [{"id": "w1", "a": "m1", "b": "m2", "type": "butt", "size": 2}],
 "bar": 6000, "kerf": 3}
```

**Trozo.** Eje z = de `a` a `b`; y = lo más hacia arriba que puede (en uno vertical, la Y del mundo); x = y × z; `angle` lo gira. `align` = qué
punto de su sección va por la línea, de los nueve de su caja (−1, 0, 1).
**Puntas** (`ends`; lo que no se dice se decide solo, `auto_end`): `free` a escuadra en la punta de la línea · `miter` a inglete con otro ·
`butt` a tope contra la primera cara de otros · `over` hasta la cara de fuera del otro · `cope` copiando la forma del otro.
**Placas**: `gusset` (cartela entre dos trozos, plana o plegada con su pestaña), `cap` (tapa con el contorno del perfil), `foot` (rectángulo en una
punta, con taladros si se piden) y `side` (rectángulo sobre un lado). Una tapa o un pie acortan su trozo: la medida total no cambia.
**Cordones**: son un dato (qué une, tipo, grosor `a`, largo, tramos) con su símbolo; no son sólido ni pesan. Dónde va lo dice el motor (`seam`).
Aquí no se calcula si aguanta: ni la soldadura ni los perfiles.
"""
from __future__ import annotations

import copy
import math

from sketch2d import geom as GE
from sketch2d import model as SK
from sketch2d import profile as PR

from . import params as PA
from . import profiles as PF
from . import weld_bend as WB
from . import weld_sketch as WS

NEAR = 1e-4                                                    # mm: el mismo punto
ENDS = {"free": "A escuadra", "miter": "A inglete", "butt": "A tope", "over": "A tope, sigue este", "cope": "Adaptado"}
PLATES = {"gusset": "Cartela", "cap": "Tapa", "foot": "Pie", "side": "Placa"}
BEADS = {"fillet": "En ángulo", "butt": "A tope"}
MAX_MEMBERS = 500


# ------------------------------------------------------------------------------------------------- cuentas
def add(a, b, k=1.0):
    return (a[0] + b[0] * k, a[1] + b[1] * k, a[2] + b[2] * k)


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def mul(a, k):
    return (a[0] * k, a[1] * k, a[2] * k)


def unit(a):
    m = math.sqrt(dot(a, a))
    if m < 1e-12:
        raise ValueError("Dos puntos son el mismo")
    return tuple(round(c / m) + 0.0 if abs(c / m - round(c / m)) < 1e-13 else c / m for c in a)


# ------------------------------------------------------------------------------------------------- el documento
def new_weld() -> dict:
    return {"next": 1, "points": {}, "lines": [], "rules": [], "bends": [], "profiles": {}, "members": [], "plates": [], "beads": [], "bar": PF.BAR_MM, "kerf": PF.KERF_MM}


def new_doc(name: str = "Pieza soldada") -> dict:
    from . import doc as D
    d = D.new_form(name)
    d["kind"] = "weld"
    d["parts"][0]["weld"] = new_weld()
    return d


def clean(w: dict) -> dict:
    """La de un archivo de fuera, con su forma; `ValueError` si no se puede usar."""
    if not isinstance(w, dict):
        raise ValueError("La pieza soldada está dañada.")
    w = {**new_weld(), **w}
    for k, t in (("points", dict), ("lines", list), ("rules", list), ("bends", list), ("profiles", dict), ("members", list), ("plates", list), ("beads", list)):
        if not isinstance(w[k], t):
            raise ValueError(f"La pieza soldada está dañada: «{k}».")
    ids = list(w["points"]) + [x.get("id") for k in ("lines", "rules", "bends", "members", "plates", "beads") for x in w[k] if isinstance(x, dict)]
    if len(ids) != len(w["points"]) + sum(len(w[k]) for k in ("lines", "rules", "bends", "members", "plates", "beads")) or len(set(ids)) != len(ids) \
            or not all(isinstance(i, str) and i for i in ids):
        raise ValueError("La pieza soldada está dañada: hay cosas sin id o repetidas.")
    if any(not isinstance(p, list) or len(p) != 3 for p in w["points"].values()):
        raise ValueError("La pieza soldada está dañada: «points».")
    lines = {x["id"] for x in w["lines"]}
    if any(x.get("a") not in w["points"] or x.get("b") not in w["points"] for x in w["lines"]) or any(x.get("line") not in lines for x in w["members"]):
        raise ValueError("La pieza soldada está dañada: una línea sin sus puntos o un trozo sin su línea.")
    WS.clean(w)
    WB.clean(w)
    if len(WB.cover(w)) != sum(len(WB.chain(w, m["line"])) for m in w["members"]):
        raise ValueError("La pieza soldada está dañada: dos trozos en la misma línea.")
    nums = [int(i[1:]) for i in ids if i[1:].isdigit()]
    w["next"] = max([w["next"] if type(w["next"]) is int else 1, *(n + 1 for n in nums)])
    return w


def _id(w: dict, letter: str) -> str:
    w["next"] += 1
    return f"{letter}{w['next'] - 1}"


def find(w: dict, i: str) -> dict:
    for k in ("members", "lines", "plates", "beads"):
        for x in w[k]:
            if x["id"] == i:
                return x
    raise KeyError(i)


def xyz(w: dict, vals: dict | None = None) -> dict[str, tuple]:
    """Los puntos en números, donde los dejan las relaciones y las cotas del croquis (`forms.weld_sketch`)."""
    if w.get("rules"):
        return WS.solved(w, vals)[0]
    return {k: tuple(PA.number(c, vals or {}) for c in p) for k, p in w["points"].items()}


def point(w: dict, p, vals: dict | None = None) -> str:
    """El punto que ya hay ahí, o uno nuevo."""
    if isinstance(p, str):
        return p
    for k, q in xyz(w, vals).items():
        if math.dist(p, q) < NEAR:
            return k
    k = _id(w, "n")
    w["points"][k] = [float(c) for c in p]
    return k


def add_line(w: dict, p, q, vals: dict | None = None) -> str:
    a, b = point(w, p, vals), point(w, q, vals)
    at = xyz(w, vals)
    if a == b or math.dist(at[a], at[b]) < 1e-3:
        raise ValueError("Una línea necesita dos puntos distintos")
    same = next((x["id"] for x in w["lines"] if {x["a"], x["b"]} == {a, b}), None)
    if same:
        return same
    w["lines"].append({"id": _id(w, "l"), "a": a, "b": b})
    return w["lines"][-1]["id"]


def add_member(w: dict, line: str, profile: dict, align=(0, 0), angle: float = 0, material: str = "Acero S235", name: str = "") -> str:
    """Pone ese perfil en la línea (o cambia el que tenga: sus puntas, placas y cordones se quedan)."""
    find(w, line)
    w["profiles"][profile["id"]] = PF.portable(profile)
    line = WB.chain(w, line)[0][0]                              # un tubo doblado es un solo trozo
    m = next((x for x in w["members"] if x["line"] == line), None)
    if m is None:
        if len(w["members"]) >= MAX_MEMBERS:
            raise ValueError(f"Como mucho {MAX_MEMBERS} trozos en una pieza soldada")
        m = {"id": _id(w, "m"), "line": line, "name": name, "ends": {}}
        w["members"].append(m)
    m.update(profile=profile["id"], align=list(align), angle=angle, material=material, **({"name": name} if name else {}))
    _drop_profiles(w)
    return m["id"]


def _drop_profiles(w: dict) -> None:
    used = {m["profile"] for m in w["members"]}
    w["profiles"] = {k: v for k, v in w["profiles"].items() if k in used}


def add_plate(w: dict, kind: str, **data) -> str:
    if kind not in PLATES:
        raise ValueError(f"No conozco la placa «{kind}»")
    w["plates"].append({"id": _id(w, "g"), "type": kind, "material": "Acero S235", **data})
    return w["plates"][-1]["id"]


def add_bead(w: dict, a: str, b: str, kind: str = "fillet", size: float = 3, **data) -> str:
    """Un cordón entre dos cosas; el que ya hubiera del mismo tipo entre ellas se cambia."""
    if kind not in BEADS:
        raise ValueError(f"No conozco el cordón «{kind}»")
    old = next((x for x in w["beads"] if {x["a"], x["b"]} == {a, b} and x["type"] == kind), None)
    if old:
        old.update(size=size, **data)
        return old["id"]
    w["beads"].append({"id": _id(w, "w"), "a": a, "b": b, "type": kind, "size": size, "both": True, "len": None, "pitch": None, **data})
    return w["beads"][-1]["id"]


def remove(w: dict, i: str) -> list[str]:
    """Quita una línea, un trozo, una placa o un cordón, y lo que no puede seguir sin él. Devuelve lo que se ha quitado."""
    WB.loosen(w, i)
    gone = {i}
    gone |= {m["id"] for m in w["members"] if m["line"] in gone}
    gone |= {g["id"] for g in w["plates"] if gone & {g.get("member"), *(g.get("members") or ())}}
    gone |= {b["id"] for b in w["beads"] if gone & {b["a"], b["b"]}}
    for k in ("lines", "members", "plates", "beads"):
        w[k] = [x for x in w[k] if x["id"] not in gone]
    for m in w["members"]:                                     # una punta que iba contra él vuelve a decidirse sola
        for e, end in list(m.get("ends", {}).items()):
            if gone & {end.get("with"), *(end.get("to") or ())}:
                del m["ends"][e]
    used = {x[k] for x in w["lines"] for k in "ab"}
    w["points"] = {k: p for k, p in w["points"].items() if k in used}
    w["bends"] = [b for b in w.get("bends") or () if b["at"] in used]
    WS.prune(w)
    _drop_profiles(w)
    return sorted(gone)


def split(w: dict, member: str, at: float, vals: dict | None = None) -> str:
    """Parte un trozo a `at` mm del principio de su línea, los dos a escuadra ahí, para soldarlos. Devuelve el nuevo (el del final)."""
    m = find(w, member)
    if len(WB.chain(w, m["line"])) > 1:
        raise ValueError("Es un tubo doblado: para partirlo, quita antes una de sus curvas")
    ln = find(w, m["line"])
    p, q = (xyz(w, vals)[ln[k]] for k in "ab")
    long = math.dist(p, q)
    if not 1 <= at <= long - 1:
        raise ValueError(f"El corte tiene que caer dentro del trozo: entre 1 y {long - 1:.0f} mm")
    n, end = point(w, add(p, sub(q, p), at / long), vals), ln["b"]
    ln["b"] = n
    w["lines"].append({"id": _id(w, "l"), "a": n, "b": end})
    WS.split(w, ln["id"], w["lines"][-1]["id"], n, end)
    new = {**copy.deepcopy(m), "id": _id(w, "m"), "line": w["lines"][-1]["id"]}
    ends = m.setdefault("ends", {})
    new["ends"] = {"a": {"type": "free"}, **({"b": ends["b"]} if "b" in ends else {})}
    m["ends"] = {**({"a": ends["a"]} if "a" in ends else {}), "b": {"type": "free"}}
    w["members"].append(new)
    for x in w["members"]:                                     # quien se encontraba en la punta de antes, ahora con el nuevo
        for e in x.get("ends", {}).values():
            if x["id"] not in (m["id"], new["id"]) and _touches(w, x, end, vals):
                if e.get("with") == m["id"]:
                    e["with"] = new["id"]
                e["to"] = [new["id"] if k == m["id"] else k for k in e["to"]] if e.get("to") else e.get("to")
    for g in w["plates"]:
        if g.get("member") == m["id"] and g.get("end") == "b":
            g["member"] = new["id"]
    return new["id"]


def _touches(w: dict, m: dict, node: str, vals) -> bool:
    return node in WB.tips(w, m["line"])


# ------------------------------------------------------------------------------------------------- la sección, para el motor
_SECTIONS: dict[str, dict] = {}


def _loops(sk: dict) -> dict:
    """Los contornos de un croquis tal como los pide el motor, con sus puntos para las cuentas de aquí."""
    from . import doc as D
    pr = PR.profiles(sk)
    if pr.issues or len(pr.regions) != 1:
        raise ValueError(pr.issues[0].message if pr.issues else "La sección no es un contorno cerrado")
    r = pr.regions[0]
    outs = []
    for lp in pr.loops:
        pts = []
        for eid, rev in lp.oriented(True):
            cv = GE.curve(sk, SK.get(sk, eid))
            n = 1 if isinstance(cv, GE.Line) else 96 if getattr(cv, "closed", False) else 12
            ts = [cv.t0 + (cv.t1 - cv.t0) * i / n for i in range(n)]
            pts += [cv.point(cv.t0 + cv.t1 - t) for t in ts] if rev else [cv.point(t) for t in ts]
        outs.append(pts)
    a = PR.region_area(pr, r)
    cx = cy = 0.0
    for k, pts in enumerate(outs):                             # el centro de la sección, por el que pasa el largo medio
        s = 1 if k == r.outer else -1
        for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]):
            c = (x0 * y1 - x1 * y0) * s
            cx, cy = cx + (x0 + x1) * c / 6, cy + (y0 + y1) * c / 6
    b = pr.loops[r.outer].bbox
    return {"loops": [[D._edge(sk, i, rev) for i, rev in lp.oriented(True)] for lp in pr.loops], "regions": [{"outer": r.outer, "holes": r.holes}],
            "pts": outs[r.outer], "holes": [outs[h] for h in r.holes], "area": a, "center": (cx / a, cy / a), "w": b[2] - b[0], "h": b[3] - b[1],
            "inner": [e for h in r.holes for e, _ in pr.loops[h].edges]}


def section(p: dict) -> dict:
    import json
    key = json.dumps([p["kind"], p.get("dims"), p.get("sketch")], sort_keys=True)
    if key not in _SECTIONS:
        if len(_SECTIONS) > 200:
            _SECTIONS.clear()
        _SECTIONS[key] = _loops(PF.section(p))
    return _SECTIONS[key]


def _cast(o, d, poly) -> float | None:
    """A qué distancia entra en el polígono un rayo del plano; None si no lo toca."""
    best = None
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        ex, ey = x1 - x0, y1 - y0
        k = d[0] * ey - d[1] * ex
        if abs(k) < 1e-14:
            continue
        t = ((x0 - o[0]) * ey - (y0 - o[1]) * ex) / k
        s = ((x0 - o[0]) * d[1] - (y0 - o[1]) * d[0]) / k
        if t >= -1e-9 and -1e-9 <= s <= 1 + 1e-9:
            best = t if best is None else min(best, t)
    return best


# ------------------------------------------------------------------------------------------------- resolver
class _Member:
    """Un trozo colocado: `o` = centro de su sección a la altura del principio de la línea, `x`, `y`, `d` sus ejes."""

    def __init__(self, w: dict, m: dict, pts: dict, vals: dict, leg: tuple | None = None, before: "_Member | None" = None):
        i, back = leg or (m["line"], False)
        ln = find(w, i)
        self.id, self.m, self.nodes = m["id"], m, (ln["b"], ln["a"]) if back else (ln["a"], ln["b"])
        ln = dict(zip("ab", self.nodes))
        self.legs, self.bends, self.m_end = [self], [], {}
        self.t0, self.t1 = -math.inf, math.inf                  # entre qué alturas es recto (`weld_bend.place`)
        self.p, self.q = pts[ln["a"]], pts[ln["b"]]
        self.long, self.d = math.dist(self.p, self.q), unit(sub(self.q, self.p))
        self.profile = w["profiles"][m["profile"]]
        self.sec = section(self.profile)
        up = (0.0, 1.0, 0.0) if abs(self.d[2]) > 0.9999 else (0.0, 0.0, 1.0)
        y = unit(sub(up, mul(self.d, dot(up, self.d))))
        x = cross(y, self.d)
        a = math.radians(PA.number(m.get("angle") or 0, vals))
        c, s = (math.cos(a), math.sin(a)) if a % (math.pi / 2) > 1e-12 else [(1, 0), (0, 1), (-1, 0), (0, -1)][round(a / (math.pi / 2)) % 4]
        self.x, self.y = add(mul(x, c), y, s), add(mul(y, c), x, -s)
        if before is not None:                                 # detrás de una curva: la misma sección, girada con el tubo
            turn, by = cross(before.d, self.d), math.acos(max(-1.0, min(1.0, dot(before.d, self.d))))
            self.x = unit(WB.turned(before.x, unit(turn), by))
            self.y = cross(self.d, self.x)
        ax, ay = m.get("align") or (0, 0)
        self.o = add(add(self.p, self.x, -ax * self.sec["w"] / 2), self.y, -ay * self.sec["h"] / 2)
        self.hollow = self.profile["kind"] in ("tube", "pipe") or bool(self.sec["holes"])
        self.round = self.profile["kind"] in ("pipe", "round")
        self.cuts = {"a": [], "b": []}                          # planos (P, n), con n hacia fuera
        self.copes = {"a": [], "b": []}

    def tip(self, end: str) -> "_Member":
        """El tramo recto de esa punta."""
        return self

    def leg(self, p) -> "_Member":
        """El tramo que pasa por ese punto."""
        return self

    def away(self, end: str):
        """Hacia dónde sale el trozo desde esa punta."""
        return self.d if end == "a" else mul(self.d, -1)

    def reach(self, v) -> float:
        """Cuánto sobresale la caja de su sección en la dirección `v`."""
        return self.sec["w"] / 2 * abs(dot(self.x, v)) + self.sec["h"] / 2 * abs(dot(self.y, v))

    def at(self, p2, z: float = 0.0):
        return add(add(add(self.o, self.x, p2[0]), self.y, p2[1]), self.d, z)

    def has(self, p) -> str:
        """«a», «b», «mid» o «» según por dónde pasa su línea por ese punto."""
        if math.dist(p, self.p) < NEAR:
            return "a" if self.t0 == -math.inf else ""          # donde el tubo dobla no hay punta
        if math.dist(p, self.q) < NEAR:
            return "b" if self.t1 == math.inf else ""
        t = dot(sub(p, self.p), self.d)
        return "mid" if max(0, self.t0) < t < min(self.long, self.t1) and math.dist(p, add(self.p, self.d, t)) < NEAR else ""

    def z_end(self, end: str, p2) -> float:
        """Hasta dónde llega esa punta en ese punto de la sección, a lo largo del eje."""
        zs = []
        for P, n in self.cuts[end]:
            zs.append(dot(sub(P, self.at(p2)), n) / dot(self.d, n))
        for other, gap in self.copes[end]:
            start = self.at(p2, self.long / 2)
            u = mul(self.away(end), -1)
            v = sub(start, other.o)
            t = _cast((dot(v, other.x), dot(v, other.y)), (dot(u, other.x), dot(u, other.y)), other.sec["pts"])
            if t is not None:
                zs.append(self.long / 2 + (t - gap) * (1 if end == "b" else -1))
        if not zs:
            return self.long if end == "b" else 0.0
        return min(zs) if end == "b" else max(zs)


class _Bent(_Member):
    """Un tubo doblado: sus tramos rectos (`legs`, cada uno como un trozo) y las curvas que los unen."""

    def __init__(self, w: dict, m: dict, pts: dict, vals: dict, run: list):
        super().__init__(w, m, pts, vals, run[0])
        legs = [_Member(w, m, pts, vals, run[0])]
        for leg in run[1:]:
            legs.append(_Member(w, m, pts, vals, leg, legs[-1]))
        nodes = [x.nodes[1] for x in legs[:-1]]
        self.bends = WB.place(legs, [PA.number(WB.at(w, n)["r"], vals) for n in nodes])
        self.legs, self.q, self.nodes = legs, legs[-1].q, (legs[0].nodes[0], legs[-1].nodes[1])
        self.long = sum(x.long for x in legs)
        self.cuts, self.copes = {"a": legs[0].cuts["a"], "b": legs[-1].cuts["b"]}, {"a": legs[0].copes["a"], "b": legs[-1].copes["b"]}
        for x in legs:
            x.m_end = self.m_end

    def tip(self, end: str) -> _Member:
        return self.legs[0 if end == "a" else -1]

    def leg(self, p) -> _Member:
        return next((x for x in self.legs if x.has(p)), self.legs[0])

    def away(self, end: str):
        return self.tip(end).away(end)

    def has(self, p) -> str:
        return self.leg(p).has(p)


def legs(ms: dict[str, _Member]) -> list[_Member]:
    """Todos los tramos rectos que hay."""
    return [x for me in ms.values() for x in me.legs]


def auto_end(ms: dict[str, _Member], me: _Member, end: str) -> dict:
    """Cómo acaba una punta si no se ha dicho: a tope contra lo que pasa de largo; entre puntas, a inglete los dos iguales más tumbados
    y los demás a tope contra ellos."""
    me = me.tip(end)
    p = me.p if end == "a" else me.q
    here = [(o, o.has(p)) for o in legs(ms) if o.id != me.id]
    here = [(o, e) for o, e in here if e]
    across = [o for o, _ in here if abs(dot(o.d, me.d)) < 0.9999]
    if not across:
        return {"type": "free"}
    mid = [o for o, e in here if e == "mid" and o in across]
    if mid:
        return {"type": "cope" if any(o.round for o in mid) else "butt", "to": [o.id for o in mid]}
    ends = [(me, end), *((o, e) for o, e in here)]
    order = {k: i for i, k in enumerate(ms)}
    best = None
    for i, (a, _) in enumerate(ends):
        for b, _ in ends[i + 1:]:
            if a.m["profile"] == b.m["profile"] and abs(dot(a.d, b.d)) < 0.9999:
                key = (round(abs(a.d[2]) + abs(b.d[2]), 6), sorted((order[a.id], order[b.id])))
                if best is None or key < best[0]:
                    best = key, a, b
    if best and me in best[1:]:
        return {"type": "miter", "with": (best[2] if best[1] is me else best[1]).id}
    if best:
        to = [o for o in best[1:] if o in across]
    else:                                                      # perfiles distintos: el primero sigue y los demás se le arriman
        first = min((o for o, _ in ends), key=lambda o: (o.sec["w"] * o.sec["h"] * -1, order[o.id]))
        if first is me:
            return {"type": "over", "to": [o.id for o in across]}
        to = [first] if first in across else across
    return {"type": "cope" if any(o.round for o in to) else "butt", "to": [o.id for o in to]}


def _slab(me: _Member, end: str, o: _Member, far: bool):
    """La cara de la caja de `o` por la que entra (o sale, `far`) el eje de `me` al llegar a esa punta: (punto, normal hacia fuera de `me`)."""
    u, start = mul(me.away(end), -1), me.at((0, 0), me.long / 2)
    best = None
    for v, h in ((o.x, o.sec["w"] / 2), (o.y, o.sec["h"] / 2)):
        k = dot(u, v)
        if abs(k) < 1e-9:
            continue
        s = 1 if k > 0 else -1
        t = ((h if far else -h) * s - dot(sub(start, o.o), v)) / k
        if best is None or (t < best[0] if far else t > best[0]):
            best = t, mul(v, s)
    if best is None:
        raise ValueError("Van en la misma dirección: no pueden ir a tope uno contra el costado del otro")
    return add(start, u, best[0]), best[1]


def _miter(a: _Member, ea: str, b: _Member, eb: str):
    """El plano del inglete, por las esquinas de fuera y de dentro: (punto, normal hacia fuera de `a`)."""
    u1, u2 = a.away(ea), b.away(eb)
    w = cross(u1, u2)
    if dot(w, w) < 1e-8:
        raise ValueError("Van en la misma dirección: no hay esquina que cortar a inglete")
    w, node = unit(w), a.p if ea == "a" else a.q
    p1, p2 = cross(w, u1), cross(u2, w)                        # hacia dentro de la esquina
    c1, c2 = dot(sub(a.o, node), p1), dot(sub(b.o, node), p2)
    h1, h2, s = a.reach(p1), b.reach(p2), dot(u2, p1)

    def meet(v1, v2):
        return add(mul(u1, v2 / s), u2, v1 / s)
    inn, out = meet(c1 + h1, c2 + h2), meet(c1 - h1, c2 - h2)
    n = unit(cross(w, sub(inn, out)))
    return add(node, out), n if dot(n, u1) < 0 else mul(n, -1)


def solve(w: dict, vals: dict | None = None) -> dict:
    """Todo colocado y cortado: {members: {id: _Member}, plates: {id: …}, errors: {id: frase}}. Lo que falla no para lo demás."""
    vals = vals or {}
    pts, errors = xyz(w, vals), {}
    if w.get("rules") and not WS.solved(w, vals)[1].ok:
        rep = WS.solved(w, vals)[1]
        errors[(rep.conflict or [w["rules"][-1]["id"]])[0]] = rep.message + ": las líneas se quedan como estaban"
    errors.update(WB.bad(w))
    ms: dict[str, _Member] = {}
    for m in w["members"]:
        try:
            run = WB.chain(w, m["line"])
            ms[m["id"]] = _Bent(w, m, pts, vals, run) if len(run) > 1 else _Member(w, m, pts, vals)
        except (ValueError, KeyError) as e:
            errors[m["id"]] = f"Falta su perfil o su línea ({e})" if isinstance(e, KeyError) else str(e)
    for whole in ms.values():
        for end in "ab":
            me = whole.tip(end)
            try:
                e = (me.m.get("ends") or {}).get(end) or auto_end(ms, whole, end)
                gap = PA.number(e.get("gap") or 0, vals)
                me.m_end[end] = e
                node, u = me.p if end == "a" else me.q, me.away(end)
                if e["type"] == "free":
                    me.cuts[end] = [(add(node, u, gap), mul(u, -1))]
                    continue
                others = [ms[k].leg(node) for k in ([e["with"]] if e["type"] == "miter" else e.get("to") or [])]
                if not others:
                    raise ValueError("Falta decir contra qué trozo va")
                for o in others:
                    if e["type"] == "miter":
                        eo = o.has(node)
                        if eo not in ("a", "b"):
                            raise ValueError("Para ir a inglete, los dos trozos tienen que acabar en el mismo punto")
                        P, n = _miter(me, end, o, eo)
                        me.cuts[end].append((add(P, n, -gap / 2), n))
                    elif e["type"] == "cope":
                        if abs(dot(o.d, me.d)) > 0.9999:
                            raise ValueError("Van en la misma dirección: no hay forma que copiar")
                        me.copes[end].append((o, gap))
                    else:
                        P, n = _slab(me, end, o, e["type"] == "over")
                        if not any(abs(dot(sub(P, Q), n)) < 1e-9 and dot(n, k) > 1 - 1e-12 for Q, k in me.cuts[end]):
                            me.cuts[end].append((add(P, n, -gap), n))
            except KeyError as x:
                errors[me.id] = f"El trozo con el que se encontraba ya no está ({x.args[0]})"
            except ValueError as x:
                errors[me.id] = str(x)
    plates: dict[str, dict] = {}
    for g in w["plates"]:
        try:
            need = [g.get("member")] if g["type"] != "gusset" else g.get("members") or []
            bad = next((k for k in need if k not in ms or k in errors), None)
            if bad is not None or not need:
                raise ValueError("Su trozo ya no está" if bad not in ms else "Su trozo tiene un fallo")
            if g["type"] in ("cap", "foot"):
                plates[g["id"]] = _on_end(ms[g["member"]].tip(g["end"]), g, vals)
        except (ValueError, KeyError) as e:
            errors[g["id"]] = str(e) if isinstance(e, ValueError) else f"Falta «{e.args[0]}»"
    for me in ms.values():
        if me.id not in errors:
            _measure(me, errors)
    for g in w["plates"]:                                      # las que se apoyan en caras ya cortadas
        if g["id"] in errors or g["id"] in plates:
            continue
        try:
            plates[g["id"]] = (_gusset if g["type"] == "gusset" else _on_side)(ms, g, vals)
        except (ValueError, KeyError) as e:
            errors[g["id"]] = str(e) if isinstance(e, ValueError) else f"Falta «{e.args[0]}»"
    return {"members": ms, "plates": plates, "errors": errors}


def _measure(me: _Member, errors: dict) -> None:
    """Largo de punta a punta (en un tubo doblado, el de la barra recta: por el centro), largo medio (el del peso) y ángulo de cada punta."""
    outline, whole, A, B = me.sec["pts"], me, me.tip("a"), me.tip("b")
    za, zb = [A.z_end("a", p) for p in outline], [B.z_end("b", p) for p in outline]
    A.z0, B.z1 = min(za), max(zb)
    whole.z0, whole.z1, more, inside = A.z0, B.z1, 0.0, 0.0
    if A is B:
        if min(b - a for a, b in zip(za, zb)) < 0.1:
            errors[me.id] = "No queda trozo: los cortes de sus dos puntas se pisan"
            return
    else:
        if A.t1 - max(za) < 0.1 or min(zb) - B.t0 < 0.1:
            errors[me.id] = "No cabe la curva antes de la punta: baja el radio o alarga la línea"
            return
        straight = sum(x.t1 - x.t0 for x in me.legs[1:-1]) + A.t1 - B.t0
        more = straight + sum(b["r"] * b["angle"] for b in me.bends)
        cx, cy = me.sec["center"]                              # lo que pesa va por el centro de la sección, no por el de su caja
        inside = straight + sum((b["r"] - dot(b["in"], add(mul(x.x, cx), x.y, cy))) * b["angle"] for b, x in zip(me.bends, me.legs))
    me.length = B.z1 - A.z0 + more
    if me.copes["a"] or me.copes["b"]:
        every = [p for lp in (outline, *me.sec["holes"]) for p in lp]
        me.net = sum(B.z_end("b", p) - A.z_end("a", p) for p in every) / len(every) + inside
    else:
        me.net = B.z_end("b", me.sec["center"]) - A.z_end("a", me.sec["center"]) + inside
    whole.angles, whole.tilt = [], []
    for end in "ab":
        me = whole.tip(end)
        if me.copes[end]:
            o = me.copes[end][0][0]
            c = abs(dot(o.d, me.d))
            whole.angles.append(("cope", round(math.degrees(math.acos(min(1.0, c))), 2)))
            whole.tilt.append(("c", dot(o.d, me.x), dot(o.d, me.y), dot(o.d, me.d)))
            continue
        ns = [n for _, n in me.cuts[end]]
        a = min(math.degrees(math.asin(min(1.0, abs(dot(n, me.d))))) for n in ns)
        whole.angles.append(("plane" if len(ns) == 1 else "planes", round(a, 2)))
        whole.tilt.append(("p", *(c for n in ns for c in (dot(n, me.x), dot(n, me.y), dot(n, me.d)))))


# ------------------------------------------------------------------------------------------------- placas
def _size(v, vals, what: str) -> float:
    n = PA.number(v, vals)
    if not 0 < n < 20000:
        raise ValueError(f"{what} tiene que ser mayor que cero")
    return n


def _plate(sk: dict, o, x, n, t: float, **more) -> dict:
    s = _loops(sk)
    return {"pts": s["pts"], "frame": {"o": list(o), "x": list(x), "n": list(n)}, "loops": s["loops"], "regions": s["regions"], "t": t, "area": s["area"],
            "size": (s["w"], s["h"]), **more}


def _holes(sk: dict, g: dict, a: float, b: float, vals: dict) -> dict:
    """Cuatro taladros a `edge` mm de los bordes (dos si `n` = 2, uno en el centro si es 1)."""
    h = g.get("holes")
    if not h:
        return sk
    r, e, n = _size(h["d"], vals, "El diámetro") / 2, PA.number(h.get("edge") or 0, vals), h.get("n", 4)
    x, y = a / 2 - e, b / 2 - e
    if n != 1 and (e <= r or x < r + 0.1 or (n == 4 and y < r + 0.1)):
        raise ValueError("Los taladros no caben en la placa: acércalos al centro o baja su diámetro")
    if 2 * r >= min(a, b):
        raise ValueError("El taladro no cabe en la placa")
    for p in {1: [(0, 0)], 2: [(-x, 0), (x, 0)], 4: [(-x, -y), (x, -y), (x, y), (-x, y)]}[n]:
        SK.add_circle(sk, p, r)
    return sk


def _on_end(me: _Member, g: dict, vals: dict) -> dict:
    """Tapa o pie en una punta: el trozo se acorta lo que mide la placa."""
    end, t = g["end"], _size(g["t"], vals, "El espesor")
    if me.copes[end] or len(me.cuts[end]) != 1 or abs(dot(me.cuts[end][0][1], me.d)) < 1 - 1e-9:
        raise ValueError(f"{PLATES[g['type']]}: esa punta tiene que estar cortada a escuadra")
    P, n = me.cuts[end][0]
    P = add(P, n, -t)
    me.cuts[end] = [(P, n)]
    k = 1 if end == "b" else -1
    o = me.at((0, 0), dot(sub(P, me.o), me.d))
    x = me.x if k > 0 else mul(me.x, -1)                       # n × x = y del trozo en las dos puntas
    if g["type"] == "cap":
        inset = PA.number(g.get("inset") or 0, vals)
        d, kind = me.profile["dims"], me.profile["kind"]
        if kind == "pipe" or kind == "round":
            sk = SK.new_sketch()
            SK.add_circle(sk, (0, 0), d["d"] / 2 - inset)
        else:
            r = max(0.0, float(d.get("ro") or PF.corner(d["t"])[0]) - inset) if kind == "tube" else 0.0
            sk = PF._rect(me.sec["w"] - 2 * inset, me.sec["h"] - 2 * inset, r)
    else:
        a, b = (_size(v, vals, "El lado") for v in g["size"])
        sk = _holes(PF._rect(a, b, 0), g, a, b, vals)
    return _plate(sk, o, x, n, t, touch=[me.id])


def _on_side(ms: dict, g: dict, vals: dict) -> dict:
    """Una placa apoyada en un lado del trozo, con su centro a `at` mm del principio de la línea."""
    me, t = ms[g["member"]], _size(g["t"], vals, "El espesor")
    if me.bends:
        raise ValueError("En un tubo doblado, las placas van en sus puntas")
    if me.round:
        raise ValueError("Una placa plana no se apoya en un tubo redondo: ponla en una punta")
    a, b = (_size(v, vals, "El lado") for v in g["size"])
    n = {"x+": me.x, "x-": mul(me.x, -1), "y+": me.y, "y-": mul(me.y, -1)}[g["side"]]
    o = add(me.at((0, 0), PA.number(g["at"], vals)), n, me.reach(n))
    sk = _holes(PF._rect(a, b, 0), g, a, b, vals)
    return _plate(sk, o, me.d, n, t, touch=[me.id])


def _gusset(ms: dict, g: dict, vals: dict) -> dict:
    """La cartela en el rincón entre dos trozos: `size` = sus lados a lo largo de cada uno."""
    a, b = (ms[k] for k in g["members"])
    a, b = next(((x, y) for x in a.legs for y in b.legs if any(x.has(p) and y.has(p) for p in (x.p, x.q, y.p, y.q))), (a, b))
    la, lb = (_size(v, vals, "El lado") for v in g["size"])
    t, snip, off = _size(g["t"], vals, "El espesor"), PA.number(g.get("snip") or 0, vals), PA.number(g.get("offset") or 0, vals)
    corner, u1, u2, w = nook(a, b, g.get("flip"))
    corner = add(corner, w, off - t / 2)
    if snip and snip >= min(la, lb):
        raise ValueError("La punta recortada se come la cartela")
    c = max(-1.0, min(1.0, dot(u1, u2)))
    e2 = (c, math.sqrt(1 - c * c))
    tri = ([(snip, 0.0), (la, 0.0), (e2[0] * lb, e2[1] * lb), (e2[0] * snip, e2[1] * snip)] if snip else
           [(0.0, 0.0), (la, 0.0), (e2[0] * lb, e2[1] * lb)])
    sk = PF._poly([(x, y, 0) for x, y in tri])
    out = _plate(sk, corner, u1, w, t, touch=[a.id, b.id], size=(la, lb))
    if g.get("fold"):
        out.update(_fold(sk, tri, g, t, vals))
    return out


def nook(a: _Member, b: _Member, flip=None) -> tuple:
    """El rincón entre dos trozos: (su punto, en medio del ancho que comparten; hacia dónde sale cada uno; la normal de los dos)."""
    if a.round or b.round:
        raise ValueError("Una cartela plana no se apoya en un tubo redondo")
    node, sides = _corner(a, b, flip)
    u1, u2 = sides
    w = cross(u1, u2)
    if dot(w, w) < 1e-8:
        raise ValueError("Van en la misma dirección: no hay rincón para la cartela")
    w = unit(w)
    p1, p2 = cross(w, u1), cross(u2, w)
    s = dot(u2, p1)
    v1, v2 = dot(sub(a.o, node), p1) + a.reach(p1), dot(sub(b.o, node), p2) + b.reach(p2)
    corner = add(add(node, u1, v2 / s), u2, v1 / s)
    ra, rb = (dot(sub(m.o, corner), w) for m in (a, b))        # en el ancho que comparten
    lo, hi = max(ra - a.reach(w), rb - b.reach(w)), min(ra + a.reach(w), rb + b.reach(w))
    if hi - lo < 1e-6:
        raise ValueError("Esos dos trozos no están uno frente a otro: la cartela no apoyaría en los dos")
    return add(corner, w, (lo + hi) / 2), u1, u2, w


def _corner(a: _Member, b: _Member, flip=None):
    """El punto donde se cruzan las dos líneas y hacia dónde sale cada trozo desde él; `flip` = [0|1, 0|1] para el rincón de otro lado."""
    for p in (a.p, a.q, b.p, b.q):
        ea, eb = a.has(p), b.has(p)
        if ea and eb:
            break
    else:                                                      # no se cruzan justo: el punto más cercano entre las dos líneas
        c = dot(a.d, b.d)
        k = 1 - c * c
        if k < 1e-8:
            raise ValueError("Van en la misma dirección: no hay rincón para la cartela")
        r = sub(b.p, a.p)
        s = (dot(r, a.d) - c * dot(r, b.d)) / k
        t = (c * dot(r, a.d) - dot(r, b.d)) / k
        p, q = add(a.p, a.d, s), add(b.p, b.d, t)
        if math.dist(p, q) > a.reach(unit(sub(p, q))) + b.reach(unit(sub(p, q))) + NEAR if math.dist(p, q) > 1e-9 else False:
            raise ValueError("Esos dos trozos no se encuentran")
        ea = "a" if s < a.long * 1e-6 else "b" if s > a.long * (1 - 1e-6) else "mid"
        eb = "a" if t < b.long * 1e-6 else "b" if t > b.long * (1 - 1e-6) else "mid"
    out = []
    for m, e, f in ((a, ea, 0), (b, eb, 1)):
        u = m.d if e in ("a", "mid") else mul(m.d, -1)
        out.append(mul(u, -1) if flip and flip[f] and e == "mid" else u)
    return p, out


def _fold(sk: dict, tri: list, g: dict, t: float, vals: dict) -> dict:
    """La cartela plegada: el triángulo con una pestaña a 90° en su lado inclinado. Es una pieza de chapa normal (`recipe`), con su desplegado."""
    from . import doc as D
    r, high = _size(g.get("radius") or t, vals, "El radio"), _size(g.get("flange") or 5 * t, vals, "La pestaña")
    k = len(tri) - 2 if len(tri) == 4 else 1                   # el lado de `la` a `lb`
    p, q = tri[1], tri[2]
    long = math.dist(p, q)
    turn = lambda a, b, c: abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / math.dist(a, b) / math.dist(a, c)  # noqa: E731
    gap = 0.0
    for at, to, other in ((p, q, tri[0]), (q, p, tri[-1] if len(tri) == 4 else tri[0])):
        s = turn(at, to, other)
        c = ((to[0] - at[0]) * (other[0] - at[0]) + (to[1] - at[1]) * (other[1] - at[1])) / math.dist(at, to) / math.dist(at, other)
        gap = max(gap, (r + t) * max(0.0, c) / s)              # que la pestaña no se meta en los trozos
    if long - 2 * gap < 2 * t:
        raise ValueError("La cartela es pequeña para plegarla: hazla más grande o más fina")
    part = D.new_part(PLATES["gusset"] + " plegada")
    f1 = D.add(part, "sketch", plane="XY", sketch=sk)
    f2 = D.add(part, "extrude", sketch=f1, op="new", distance=t)
    line = [e["id"] for e in sk["entities"] if e["type"] == "line" and {tuple(SK.xy(sk, e["a"])), tuple(SK.xy(sk, e["b"]))} == {tuple(p), tuple(q)}]
    del k
    D.add(part, "flange", edges=[{"a": {"names": [f"{f2}/end"]}, "b": {"names": [f"{f2}/side/{line[0]}"]}, "ends": [], "of": 1}], length=high,
          radius=r, angle=90, **{"from": gap, "to": gap})
    return {"recipe": part, "fold": {"radius": r, "flange": high, "long": long - 2 * gap}}


# ------------------------------------------------------------------------------------------------- lo que se le pide al motor
def bodies(w: dict) -> list[str]:
    return [m["id"] for m in w["members"]] + [g["id"] for g in w["plates"]]


def name_of(w: dict, i: str) -> str:
    """Cómo se llama cada trozo o placa en el árbol, el STEP y la lista."""
    x = find(w, i)
    if x.get("name"):
        return x["name"]
    return w["profiles"].get(x["profile"], {}).get("name", "Trozo") if "line" in x else PLATES[x["type"]] + (" plegada" if x.get("fold") else "")


def names(w: dict) -> dict[str, str]:
    """{trozo o placa: su nombre}, sin dos iguales: «Pata 1», «Pata 2»."""
    all_ = {i: name_of(w, i) for i in bodies(w)}
    count: dict[str, int] = {}
    for n in all_.values():
        count[n] = count.get(n, 0) + 1
    at: dict[str, int] = {}
    for i, n in all_.items():
        if count[n] > 1:
            at[n] = at.get(n, 0) + 1
            all_[i] = f"{n} {at[n]}"
    return all_


def _copes(me: _Member, ends: str) -> list[dict]:
    return [{"frame": {"o": list(add(o.o, me.away(e), gap)), "x": list(o.x), "n": list(o.d)}, "loops": o.sec["loops"], "k": f"{e}-{o.id}",
             "regions": [{"outer": o.sec["regions"][0]["outer"], "holes": []}] if o.hollow else o.sec["regions"],
             "h": [-2 * o.long - 1e3, 3 * o.long + 1e3]} for e in ends for o, gap in me.copes[e]]


def _pieces(me: _Bent) -> dict:
    """Un tubo doblado para el motor: sus tramos rectos, cada punta con sus cortes, y las curvas."""
    out, n = [], len(me.legs) - 1
    for k, x in enumerate(me.legs):
        ends = "a" if not k else "b" if k == n else ""
        z0 = x.z0 - (1.0 if x.cuts["a"] else 0.5) if ends == "a" else x.t0
        z1 = x.z1 + (1.0 if x.cuts["b"] else 0.5) if ends == "b" else x.t1
        if z1 - z0 < 1e-6:                                     # dos curvas seguidas, sin recto en medio
            continue
        out.append({"k": k, "frame": {"o": list(x.at((0, 0), z0)), "x": list(x.x), "n": list(x.d)}, "length": z1 - z0,
                    "cuts": [{"o": list(P), "n": list(u), "k": f"{e}{j}"} for e in ends for j, (P, u) in enumerate(x.cuts[e])], "copes": _copes(x, ends)})
    return {"legs": out, "turns": [{"frame": {"o": list(b["o"]), "x": list(b["x"]), "n": list(b["n"])}, "c": list(b["c"]), "axis": list(b["axis"]),
                                    "angle": b["angle"]} for b in me.bends]}


def bend_names(i: str, legs: int) -> list[str]:
    """Cómo se llaman las partes de un tubo doblado en el sólido: el primer tramo, como el trozo."""
    return [i, *(f"{i}~{k}" for k in range(1, legs)), *(f"{i}~c{k}" for k in range(legs - 1))]


def steps(w: dict, vals: dict | None = None) -> list[dict]:
    """Los pasos de `rebuild`: un cuerpo por trozo y por placa, y por dónde va cada cordón. Van delante de `features`."""
    from . import doc as D
    s, out = solve(w, vals), []
    err = s["errors"]
    for m in w["members"]:
        i = m["id"]
        if i in err:
            out.append({"id": i, "type": "bar", "error": err[i]})
            continue
        me = s["members"][i]
        if me.bends:
            out.append({"id": i, "type": "bar", "loops": me.sec["loops"], "regions": me.sec["regions"], **_pieces(me)})
            continue
        cuts = [{"o": list(P), "n": list(n), "k": f"{e}{k}"} for e in "ab" for k, (P, n) in enumerate(me.cuts[e])]
        copes = _copes(me, "ab")
        z0, z1 = me.z0 - (1.0 if me.cuts["a"] else 0.5), me.z1 + (1.0 if me.cuts["b"] else 0.5)
        out.append({"id": i, "type": "bar", "frame": {"o": list(me.at((0, 0), z0)), "x": list(me.x), "n": list(me.d)}, "loops": me.sec["loops"],
                    "regions": me.sec["regions"], "length": z1 - z0, "cuts": cuts, "copes": copes})
    for g in w["plates"]:
        i = g["id"]
        if i in err:
            out.append({"id": i, "type": "bar", "error": err[i]})
            continue
        p = s["plates"][i]
        x = {"id": i, "type": "bar", "frame": p["frame"], "loops": p["loops"], "regions": p["regions"], "length": p["t"], "cuts": [], "copes": []}
        if p.get("recipe"):
            x["steps"] = D.plan(p["recipe"])["steps"]
        out.append(x)
    have = {x["id"] for x in out if "error" not in x}
    inner = {m["id"]: s["members"][m["id"]].sec["inner"] for m in w["members"] if m["id"] in have}
    for b in w["beads"]:
        x = {"id": b["id"], "type": "seam", "a": b["a"], "b": b["b"], "kind": b["type"], "both": b.get("both", True),
             "inner": sorted(f"{q}/side/{e}" for k in (b["a"], b["b"]) for e in inner.get(k, ())
                             for q in bend_names(k, len(s["members"][k].legs)))}
        if not {b["a"], b["b"]} <= have:
            x["error"] = "Una de las dos cosas que une ya no está o tiene un fallo"
        out.append(x)
    return out


# ------------------------------------------------------------------------------------------------- por dónde pasa la línea
def outside(w: dict, lines: list[str], vals: dict | None = None) -> dict[str, tuple[int, int]]:
    """El punto de la sección que hay que poner en cada línea para que sean la medida de fuera de lo que rodean; en lo horizontal, por arriba."""
    pts = xyz(w, vals)
    ls = [find(w, i) for i in lines]
    ends = [pts[x[k]] for x in ls for k in "ab"]
    c = tuple((min(p[i] for p in ends) + max(p[i] for p in ends)) / 2 for i in range(3))
    out = {}
    for x in ls:
        p, q = pts[x["a"]], pts[x["b"]]
        d = unit(sub(q, p))
        up = (0.0, 1.0, 0.0) if abs(d[2]) > 0.9999 else (0.0, 0.0, 1.0)
        y = unit(sub(up, mul(d, dot(up, d))))
        v = sub(mul(add(p, q), 0.5), c)
        sx, sy = dot(v, cross(y, d)), dot(v, y)
        ax, ay = (0 if abs(k) < 1e-6 else 1 if k > 0 else -1 for k in (sx, sy))
        out[x["id"]] = (ax, ay or (1 if abs(d[2]) < 0.9999 else 0))
    return out


# ------------------------------------------------------------------------------------------------- lista de corte y barras
_TURN2 = ((1, 0, 0, 1), (-1, 0, 0, -1))
_TURN4 = (*_TURN2, (0, 1, -1, 0), (0, -1, 1, 0))
# giros que dejan la sección igual, y si al darle la vuelta a la barra también (girando en x o en y)
_SAME = {"tube": (_TURN2, "xy"), "flat": (_TURN2, "xy"), "beam": (_TURN2, "xy"), "channel": (_TURN2[:1], "x"), "tee": (_TURN2[:1], "y")}


def _key(me: _Member) -> tuple:
    """Lo que hace iguales a dos trozos: la misma barra, el mismo largo y los mismos cortes, se miren por donde se miren."""
    if me.bends:
        me.plain = me.profile["kind"] in ("tube", "pipe", "round") and all(v[0] == "p" and len(v) == 4 and abs(abs(v[3]) - 1) < 1e-9 for v in me.tilt)
        ways = [_shape(me, k) for k in ((False, True) if me.plain else (False,))]
        return me.m["profile"], me.m.get("material", ""), round(me.length, 1), ("bent", min(ways))
    kind, d = me.profile["kind"], me.profile["dims"]
    turns, flips = _SAME.get(kind, (_TURN2[:1], ""))
    if kind == "tube" and abs(d["h"] - d["b"]) < 1e-9:
        turns = _TURN4
    ways = []
    a, b = me.tilt
    for swap in ("", *flips):
        p, q = (b, a) if swap else (a, b)
        for m in turns:
            way = []
            for t in (p, q):
                v = []
                for i in range(1, len(t), 3):
                    x, y, z = t[i:i + 3]
                    if swap:
                        z, x, y = -z, *((x, -y) if swap == "x" else (-x, y))
                    x, y = m[0] * x + m[1] * y, m[2] * x + m[3] * y
                    if t[0] == "c" and (z, x, y) < (0, 0, 0):   # lo que copia es una línea: no tiene sentido
                        x, y, z = -x, -y, -z
                    v.append(tuple(round(c, 4) + 0.0 for c in (x, y, z)))
                way.append((t[0], tuple(sorted(v))))
            ways.append(tuple(way))
    if kind in ("pipe", "round"):                              # todo giro vale: cuenta el ángulo de cada punta y lo girada que va una de otra
        rel = [tuple(round(math.hypot(*t[1:3]), 4) for t in (p, q)) for p, q in ((a, b), (b, a))]
        ang = abs(math.remainder(math.atan2(a[2], a[1]) - math.atan2(b[2], b[1]), math.tau if a[0] == b[0] == "p" else math.pi))
        ways = [(p, round(ang, 3) if min(p) > 1e-4 else 0.0, (a[0], b[0]) if p is rel[0] else (b[0], a[0])) for p in rel]
    return me.m["profile"], me.m.get("material", ""), round(me.length, 1), min(ways)


def _shape(me: _Bent, back: bool) -> tuple:
    """Los rectos, las curvas y lo girada que va cada una respecto a la de antes, desde una punta o desde la otra. Con las puntas a escuadra y una
    sección igual por sus dos lados (tubo, macizo) basta; si no, cuentan también las puntas y no se da la vuelta: antes dos letras que una equivocada."""
    A, B, bs = me.legs[0], me.legs[-1], me.bends
    runs = [A.t1 - A.z0, *(x.t1 - x.t0 for x in me.legs[1:-1]), B.z1 - B.t0]
    turns = [(b["r"], b["angle"]) for b in bs]
    twist = [math.atan2(dot(cross(m["axis"], n["axis"]), x.d), dot(m["axis"], n["axis"])) for m, n, x in zip(bs, bs[1:], me.legs[1:])]
    twist = [math.pi if abs(abs(v) - math.pi) < 1e-6 else v for v in twist]
    lie = [dot(bs[0]["in"], A.x), dot(bs[0]["in"], A.y)]       # por dónde dobla
    if back:
        runs, turns, twist = runs[::-1], turns[::-1], twist[::-1]
        v = WB.turned(bs[-1]["in"], bs[-1]["axis"], bs[-1]["angle"])
        lie = [dot(v, B.x), dot(v, B.y)]
    if me.plain:
        d = me.profile["dims"]
        lie = [] if me.round else sorted(map(abs, lie)) if abs(d["h"] - d["b"]) < 1e-9 else list(map(abs, lie))
    r = lambda v: tuple(round(c, 3) + 0.0 for c in v)  # noqa: E731
    ends = () if me.plain else tuple(tuple(round(c, 4) + 0.0 if isinstance(c, float) else c for c in v) for v in me.tilt)
    return r(runs), tuple(r(v) for v in turns), r(twist), r(lie), ends


def density(material: str, densities: dict | None = None) -> float | None:
    """kg/m³ de la biblioteca de materiales, o None si no se sabe: no se supone ninguna."""
    if densities is None:
        from render3d.materials import builtin_densities
        densities = builtin_densities()
    return densities.get(material or "")


def angle_text(a: tuple) -> str:
    kind, v = a
    t = f"{v:.1f}".rstrip("0").rstrip(".").replace(".", ",") + "°"
    return "adaptado" + ("" if abs(v - 90) < 0.05 else f" a {t}") if kind == "cope" else t + (" (dos cortes)" if kind == "planes" else "")


def cutlist(w: dict, s: dict, densities: dict | None = None) -> dict:
    """La lista de corte. `rows` = trozos iguales juntos, del más largo al más corto en cada perfil: {letter, name, profile, size, material, count,
    length (de punta a punta), angles, kg (de todos), ids}; `plates` lo mismo con las placas; `kg` = lo que pesa todo.
    Lo que no tiene material, o uno sin densidad, lleva `kg` None: el total es de lo demás y `partial` lo dice."""
    groups: dict[tuple, list] = {}
    for i, me in s["members"].items():
        if i not in s["errors"]:
            groups.setdefault(_key(me), []).append(me)
    rows = []
    for g in groups.values():
        me = g[0]
        rho = density(me.m.get("material", ""), densities)
        names = [x.m.get("name") for x in g if x.m.get("name")]
        rows.append({"name": max(set(names), key=names.count) if names else "", "profile": me.m["profile"], "size": me.profile["name"],
                     "material": me.m.get("material", ""), "count": len(g), "length": round(me.length, 1), "angles": [angle_text(a) for a in me.angles],
                     "bends": WB.text([(round(math.degrees(b["angle"]), 2), round(b["r"], 2)) for b in me.bends]),
                     "kg": None if rho is None else sum(x.net for x in g) * PF.weight(me.profile)[0] * rho / PF.DENSITY / 1000, "ids": [x.id for x in g]})
    order = {p: i for i, p in enumerate(dict.fromkeys((m["profile"], m.get("material", "")) for m in w["members"]))}
    rows.sort(key=lambda r: (order[r["profile"], r["material"]], -r["length"], r["ids"]))
    for i, r in enumerate(rows):
        r["letter"] = letter(i)
    flat: dict[tuple, list] = {}
    for g in w["plates"]:
        p = s["plates"].get(g["id"])
        if p and g["id"] not in s["errors"]:
            key = (g["type"], g.get("material", ""), round(p["t"], 3), round(p["area"], 2), tuple(sorted(round(v, 2) for v in p["size"])),
                   repr(p.get("fold")), repr(g.get("holes")))
            flat.setdefault(key, []).append((g, p))
    plates = []
    for (kind, mat, t, *_), g in flat.items():
        area = g[0][1]["area"]
        f = g[0][1].get("fold")
        if f:                                                  # el pliegue por su línea media y la pestaña recta
            area += f["long"] * (math.pi / 2 * (f["radius"] + t / 2) + max(0.0, f["flange"] - f["radius"] - t))
        rho = density(mat, densities)
        plates.append({"name": next((x["name"] for x, _ in g if x.get("name")), PLATES[kind] + (" plegada" if f else "")), "type": kind, "material": mat,
                       "t": t, "size": g[0][1]["size"], "count": len(g), "kg": None if rho is None else area * t * rho * 1e-9 * len(g), "ids": [x["id"] for x, _ in g]})
    return {"rows": rows, "plates": plates, "kg": sum(r["kg"] or 0 for r in (*rows, *plates)), "partial": any(r["kg"] is None for r in (*rows, *plates))}


def letter(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, k = divmod(i - 1, 26)
        s = chr(65 + k) + s
    return s


def left(lengths, bar: float, kerf: float) -> float:
    """Lo que sobra de una barra después de sacar esos trozos, con un corte por cada uno."""
    return max(0.0, bar - sum(lengths) - kerf * len(lengths))


def nest(pieces: list[tuple[str, float]], bar: float, kerf: float) -> tuple[list[dict], list[str]]:
    """Reparte los trozos en barras: ([{pieces, left}], los que no caben en ninguna). Una propuesta: prueba dos maneras y se queda con la de menos
    barras y, a igualdad, la que deja el sobrante más largo. El último corte sobra si el trozo acaba justo en la punta."""
    fits = sorted((p for p in pieces if p[1] <= bar + 1e-6), key=lambda p: (-p[1], p[0]))
    out = [k for k, v in pieces if v > bar + 1e-6]
    if not fits:
        return [], out
    room = lambda ps: sum(v for _, v in ps) + kerf * (len(ps) - 1)  # noqa: E731
    first: list[list] = []
    for p in fits:
        b = next((b for b in first if room([*b, p]) <= bar + 1e-6), None)
        first.append([p]) if b is None else b.append(p)
    rest, full = list(fits), []
    while rest and len(fits) <= 400:                           # cada barra, lo más llena que se pueda (cuentas a 0,5 mm)
        best: dict[int, tuple] = {0: ()}
        cap = math.floor((bar + kerf) * 2 + 1e-6)
        for i, (_, v) in enumerate(rest):
            need = math.ceil((v + kerf) * 2 - 1e-6)
            for k in sorted(best, reverse=True):
                if k + need <= cap and k + need not in best:
                    best[k + need] = (*best[k], i)
            if cap in best:
                break
        take = best[max(best)]
        full.append([rest[i] for i in take])
        rest = [p for i, p in enumerate(rest) if i not in set(take)]

    def score(bs):
        return len(bs), -max(left([v for _, v in b], bar, kerf) for b in bs)
    plan = min((x for x in (first, full) if x), key=score)
    return [{"pieces": b, "left": left([v for _, v in b], bar, kerf)} for b in plan], out


def bars(w: dict, cut: dict, lengths: dict[str, float] | None = None) -> list[dict]:
    """El reparto de cada perfil y material: {profile, size, material, bar, kerf, bars, too_long}. `lengths` = el largo de barra de cada perfil en
    ese taller; sin él, el del documento."""
    out: dict[tuple, dict] = {}
    for r in cut["rows"]:
        g = out.setdefault((r["profile"], r["material"]), {"profile": r["profile"], "size": r["size"], "material": r["material"], "list": []})
        g["list"] += [(r["letter"], r["length"])] * r["count"]
    for g in out.values():
        g["bar"], g["kerf"] = float((lengths or {}).get(g["profile"]) or w.get("bar") or PF.BAR_MM), float(w.get("kerf", PF.KERF_MM))
        g["bars"], g["too_long"] = nest(g.pop("list"), g["bar"], g["kerf"])
    return list(out.values())


# ------------------------------------------------------------------------------------------------- cordones
def lay(bead: dict, lines: list[list]) -> tuple[list[list], float]:
    """El cordón sobre sus líneas (las que da el motor): (tramos, largo depositado). `len` = cuánto en cada línea, centrado; `pitch` = {len, gap}."""
    out, total = [], 0.0
    for ln in lines:
        whole = sum(math.dist(a, b) for a, b in zip(ln, ln[1:]))
        if whole < 1e-6:
            continue
        p = bead.get("pitch")
        if p:
            n = int((whole + p["gap"] + 1e-6) // (p["len"] + p["gap"]))
            if not n:
                spans = [(0.0, whole)]                         # más corta que un tramo: entera
            else:
                at = (whole - n * p["len"] - (n - 1) * p["gap"]) / 2
                spans = [(at + i * (p["len"] + p["gap"]), at + i * (p["len"] + p["gap"]) + p["len"]) for i in range(n)]
        else:
            k = min(whole, float(bead.get("len") or whole))
            spans = [((whole - k) / 2, (whole + k) / 2)]
        for a, b in spans:
            out.append(_span(ln, a, b))
            total += b - a
    return out, total


def _span(ln: list, a: float, b: float) -> list:
    out, at = [], 0.0
    for p, q in zip(ln, ln[1:]):
        s = math.dist(p, q)
        if s > 0 and at + s >= a - 1e-9 and at <= b + 1e-9:
            t0, t1 = max(0.0, (a - at) / s), min(1.0, (b - at) / s)
            if t1 > t0:
                out += [] if out else [[u + (v - u) * t0 for u, v in zip(p, q)]]
                out.append([u + (v - u) * t1 for u, v in zip(p, q)])
        at += s
    return out


def _n(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".").replace(".", ",")


def symbol(bead: dict, lines: list[list]) -> dict:
    """El símbolo de ISO 2553: {kind, both, size «a3», text «60» o «4×30(40)»}. El largo es el de cada línea; si son distintas, el total."""
    each = [sum(math.dist(a, b) for a, b in zip(ln, ln[1:])) for ln in lines]
    p = bead.get("pitch")
    if p:
        n = {max(1, int((x + p["gap"] + 1e-6) // (p["len"] + p["gap"]))) for x in each}
        text = (f"{n.pop()}×" if len(n) == 1 else "") + f"{_n(p['len'])}({_n(p['gap'])})"
    else:
        done = [min(x, float(bead.get("len") or x)) for x in each]
        text = _n(done[0]) if done and max(done) - min(done) < 0.05 else _n(sum(done))
    return {"kind": bead["type"], "both": bool(bead.get("both", True)) and bead["type"] == "fillet", "size": ("a" if bead["type"] == "fillet" else "s") + _n(bead["size"]),
            "text": text}

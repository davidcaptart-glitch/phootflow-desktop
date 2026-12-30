"""Reconocer operaciones en un cuerpo traído (dentro del proceso del motor), mirando su forma y no su archivo (D-530): redondeos,
chaflanes, agujeros; con `occt_prism`, extrusiones y cortes, y con `occt_turn`, revoluciones y vaciados.

Se va **deshaciendo** la forma: se quita un grupo de caras (`BRepAlgoAPI_Defeaturing`), se vuelve a hacer la operación sobre lo que queda y,
solo si sale lo mismo que había, vale. Lo que no, se queda como forma. `forms.recognize` escribe después las operaciones en la receta, al
revés, con los gestos de siempre, y pide comparar la pieza entera con la original (`compare`): volumen, área, centro e inercia, y cada cara.
"""
from __future__ import annotations

import collections
import hashlib
import math
import os
import time

from OCP.BinTools import BinTools
from OCP.Bnd import Bnd_Box
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Defeaturing
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer, BRepFilletAPI_MakeFillet
from OCP.BRepGProp import BRepGProp
from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
from OCP.BRepTools import BRepTools
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec
from OCP.GProp import GProp_GProps
from OCP.TopoDS import TopoDS, TopoDS_Shape

from . import occt_ops as O
from . import occt_path as PT
from . import occt_prism as PM
from . import occt_turn as TN

NEAR = 1e-3                                       # mm: dos sitios son el mismo
SAME = 1e-6                                       # relativo: dos volúmenes son el mismo
FLAT = 1e-4                                       # cuánto pueden diferir dos direcciones iguales
MAX_FACES = 4000                                  # más, sería esperar demasiado
ROUNDS = 6                                        # un chaflán puede tapar un agujero, y un agujero, otro
SMALL = 1e-9
PATIENCE = 90                                     # segundos: lo que no se haya mirado para entonces se queda como forma


def _dot(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


def _sub(a, b) -> tuple:
    return tuple(x - y for x, y in zip(a, b))


def _unit(a) -> tuple:
    m = math.sqrt(_dot(a, a)) or 1.0
    return tuple(x / m for x in a)


def _off(p, o, d) -> float:
    """Lo que hay de un punto a la recta (o, d)."""
    v = _sub(p, o)
    k = _dot(v, d)
    return math.sqrt(max(0.0, _dot(v, v) - k * k))


def _mass(shape) -> tuple:
    """(volumen, área, centro, momentos principales): si coinciden y además cada cara está en su sitio, es la misma pieza."""
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, g, 1e-7)
    c, m = g.CentreOfMass(), g.MatrixOfInertia()
    return O.volume(shape), O.area(shape)[0], O._xyz(c), tuple(m.Value(i, j) for i in (1, 2, 3) for j in range(i, 4))


def _close(a, b, rel: float = SAME) -> bool:
    return abs(a - b) <= rel * max(abs(a), abs(b), SMALL)


def same(a: tuple, b: tuple, rel: float = 1e-5) -> bool:
    big = max(map(abs, a[3])) or 1.0
    return _close(a[0], b[0], rel) and _close(a[1], b[1], rel) and math.dist(a[2], b[2]) < NEAR \
        and all(abs(x - y) <= 10 * rel * big for x, y in zip(a[3], b[3]))


class Look:
    """Una forma con lo que hace falta saber de cada cara y de cada arista."""

    def __init__(self, shape):
        self.shape, self.b = shape, O.Body(shape)
        self.faces = [f for f, _ in self.b.faces()]
        self.surf = [O.surface(f) for f in self.faces]
        self.kind = [O.SURF.get(s.GetType(), "other") for s in self.surf]
        self.edges = self.b.edges()
        self.near = [self.b.near(i) for i in range(len(self.faces))]
        self._n: dict = {}
        self._smooth: dict = {}

    def normal(self, i: int, p) -> tuple:
        """Hacia fuera de la pieza, en un punto de la cara."""
        s, f = self.surf[i], self.faces[i]
        k = self.kind[i]
        if k == "plane":
            if i not in self._n:
                self._n[i] = O.face_frame(f).n
            return self._n[i]
        if k in ("cylinder", "cone", "sphere", "torus"):
            g = {"cylinder": s.Cylinder, "cone": s.Cone, "sphere": s.Sphere, "torus": s.Torus}[k]()
            o = O._xyz(g.Location())
            if k == "sphere":
                n = _unit(_sub(p, o))
            else:
                a = O._xyz(g.Axis().Direction())
                v = _sub(p, o)
                h = _dot(v, a)
                r = _unit(tuple(x - h * y for x, y in zip(v, a)))
                if k == "cylinder":
                    n = r
                elif k == "torus":
                    n = _unit(_sub(v, tuple(g.MajorRadius() * x for x in r)))
                else:
                    t = g.SemiAngle()
                    n = tuple(math.cos(t) * x - math.sin(t) * y for x, y in zip(r, a))
            if i not in self._n:                       # ¿la de verdad mira para ese lado?
                self._n[i] = 1.0 if _dot(self._real(i)[1], self._formula(i)) > 0 else -1.0
            return tuple(self._n[i] * x for x in n)
        return self._real(i)[1]

    def _formula(self, i: int) -> tuple:
        self._n[i] = 1.0
        n = self.normal(i, self._real(i)[0])
        del self._n[i]
        return n

    def _real(self, i: int) -> tuple:
        """(punto, normal) en medio de la cara, tal como la guarda OCCT."""
        f = self.faces[i]
        r = O.BRepAdaptor_Surface(f)
        a, b, c, d = BRepTools.UVBounds_s(f)
        p, u, v = gp_Pnt(), gp_Vec(), gp_Vec()
        r.D1((a + b) / 2, (c + d) / 2, p, u, v)
        n = _unit(O._xyz(u.Crossed(v)))
        return O._xyz(p), tuple(-x for x in n) if f.Orientation() == O.REVERSED else n

    def mid(self, k: int) -> tuple:
        return tuple(O._edge_info(self.edges[k][0])["mid"])

    def other(self, k: int, i: int) -> int:
        _e, a, b = self.edges[k]
        return b if a == i else a

    def smooth(self, k: int) -> bool:
        """¿Se pasa de una cara a otra sin canto?"""
        if k not in self._smooth:
            _e, a, b = self.edges[k]
            p = self.mid(k)
            self._smooth[k] = _dot(self.normal(a, p), self.normal(b, p)) > 1 - FLAT
        return self._smooth[k]


# ---------------------------------------------------------------------------------------------- quitar y volver a hacer
def _strip(shape, faces: list):
    """(forma sin esas caras, el informe) o None si OCCT no sabe cerrar el hueco."""
    try:
        mk = BRepAlgoAPI_Defeaturing()
        mk.SetShape(shape)
        for f in faces:
            mk.AddFaceToRemove(f)
        mk.SetRunParallel(False)
        mk.Build()
        if not mk.IsDone():
            return None
        got = O.subshapes(mk.Shape(), O.SOLID)
        if len(got) != 1 or not O.valid(got[0]) or any(mk.Modified(f).Size() or not mk.IsDeleted(f) for f in faces):
            return None
        return TopoDS.Solid(got[0]), mk
    except Exception:                                          # noqa: BLE001 - lo que OCCT no puede, se queda como forma
        return None


def _heirs(mk, f) -> list:
    m = O.items(mk.Modified(f))
    return m or ([] if mk.IsDeleted(f) else [f])


def _between(look: Look, mk, new: O.Body, pairs) -> list[int]:
    """Las aristas de la forma nueva que han salido donde se juntaban esas parejas de caras."""
    out = []
    for i, j, p in pairs:
        a = {new.map.FindIndex(x) - 1 for x in _heirs(mk, look.faces[i])}
        b = {new.map.FindIndex(x) - 1 for x in _heirs(mk, look.faces[j])}
        got = [k for k, (_e, x, y) in enumerate(new.edges()) if x in a and y in b or x in b and y in a]
        if len(got) > 1:                               # las dos caras se cruzan en más de un sitio
            d = {k: _far(new.edges()[k][0], p) for k in got}
            low = min(d.values())
            got = [k for k in got if d[k] <= low + NEAR]
        if not got:
            return []
        out += got
    return list(dict.fromkeys(out))


def _far(e, p) -> float:
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    x = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(gp_Pnt(*p)).Vertex(), e)
    return x.Value() if x.IsDone() else math.inf


def _dress(shape, edges: list, size: float, how: str):
    """El redondeo o el chaflán, hecho; None si no cabe."""
    try:
        mk = (BRepFilletAPI_MakeFillet if how == "fillet" else BRepFilletAPI_MakeChamfer)(shape)
        for e in edges:
            if not mk.Contour(e):
                mk.Add(size, e)
        mk.Build()
        return mk.Shape() if mk.IsDone() else None
    except Exception:                                          # noqa: BLE001
        return None


def _try_edges(look: Look, was: tuple, groups: list, size: float, how: str) -> dict | None:
    """Quita esos redondeos o chaflanes y comprueba que, al volver a hacerlos, sale lo mismo."""
    faces = [look.faces[i] for g in groups for i in g["faces"]]
    got = _strip(look.shape, faces)
    if got is None:
        return None
    shape, mk = got
    new = O.Body(shape)
    ks = _between(look, mk, new, [p for g in groups for p in g["pairs"]])
    if not ks:
        return None
    again = _dress(shape, [new.edges()[k][0] for k in ks], size, how)
    if again is None or not _alike(_quick(again), was):
        return None
    where = [(_edge_at(new.edges()[k][0])) for k in ks]
    return {"shape": shape, "mk": mk, "op": {"type": how, "size": size, "edges": where, "n": len(groups)}}


def _edge_at(e) -> tuple:
    x = O._edge_info(e)
    return tuple(x["mid"]), x.get("length", 0.0)


def _quick(shape) -> tuple:
    return O.volume(shape), O.area(shape)[0]


def _alike(a, b) -> bool:
    return _close(a[0], b[0], 1e-6) and _close(a[1], b[1], 1e-5)


# ---------------------------------------------------------------------------------------------- redondeos
def _rounds(look: Look) -> dict[float, list]:
    """{radio: [{faces, pairs}]}: cadenas de caras redondas que entran sin canto en las dos de al lado."""
    r: dict[int, float] = {}
    for i, k in enumerate(look.kind):
        s = look.surf[i]
        a, b, c, d = BRepTools.UVBounds_s(look.faces[i])
        if k == "cylinder" and b - a < math.pi - 0.02:
            r[i] = s.Cylinder().Radius()
        elif k == "torus" and d - c < math.pi - 0.02:
            r[i] = s.Torus().MinorRadius()
        elif k == "sphere" and b - a < math.pi - 0.02:
            r[i] = s.Sphere().Radius()
    pairs = {}
    for i in list(r):
        if look.kind[i] == "sphere":
            continue
        sides = []
        for k in look.near[i]:
            j = look.other(k, i)
            if look.smooth(k) and not (j in r and abs(r[j] - r[i]) < NEAR and not _along(look, i, k)):
                if _along(look, i, k):
                    sides.append((j, k))
        js = list(dict.fromkeys(j for j, _ in sides))
        if len(js) == 2:
            pairs[i] = (js[0], js[1], look.mid(sides[0][1]))
        elif len(js) == 1 and len(sides) == 2:
            pairs[i] = (js[0], js[0], look.mid(sides[0][1]))
        else:
            del r[i]
    good = {i for i in r if i in pairs or look.kind[i] == "sphere"}
    for i, k in enumerate(look.kind):                          # el remate de una esquina entre redondeos, sea la superficie que sea
        if i not in good and k == "other":
            js = [look.other(e, i) for e in look.near[i]]
            if len(js) >= 3 and all(look.smooth(e) for e in look.near[i]) and sum(j in pairs for j in js) >= 2:
                x = [r[j] for j in js if j in pairs]
                if max(x) - min(x) < NEAR:
                    good.add(i)
                    r[i] = x[0]
    up = {i: i for i in good}

    def top(i):
        while up[i] != i:
            i = up[i]
        return i
    for k, (_e, i, j) in enumerate(look.edges):
        if i in good and j in good and abs(r[i] - r[j]) < NEAR and look.smooth(k):
            up[top(i)] = top(j)
    chains = collections.defaultdict(list)
    for i in sorted(good):
        chains[top(i)].append(i)
    out = collections.defaultdict(list)
    for fs in chains.values():
        ps = [pairs[i] for i in fs if i in pairs]
        inside = set(fs)
        if ps and not any(a in inside or b in inside for a, b, _ in ps):
            out[round(r[fs[0]], 6)].append({"faces": fs, "pairs": ps})
    return out


def _along(look: Look, i: int, k: int) -> bool:
    """¿Va la arista a lo largo del redondeo (y no lo corta de través)?"""
    s, e = look.surf[i], look.edges[k][0]
    c = O.curve(e)
    a, b = O._xyz(c.Value(c.FirstParameter())), O._xyz(c.Value(c.LastParameter()))
    if look.kind[i] == "cylinder":
        d = O._xyz(s.Cylinder().Axis().Direction())
        v = _sub(b, a)
        return math.sqrt(_dot(v, v)) > SMALL and abs(_dot(_unit(v), d)) > 1 - 1e-3
    ax = s.Torus().Axis()                                      # en un toro, la que da la vuelta alrededor de su eje
    o, d = O._xyz(ax.Location()), O._xyz(ax.Direction())
    m = look.mid(k)
    return abs(_dot(_sub(a, o), d) - _dot(_sub(m, o), d)) < NEAR and abs(_off(a, o, d) - _off(m, o, d)) < NEAR


# ---------------------------------------------------------------------------------------------- chaflanes
def _bevels(look: Look) -> dict[float, list]:
    """{medida: [{faces, pairs}]}: caras estrechas que cortan igual las dos de al lado."""
    out = collections.defaultdict(list)
    for i, k in enumerate(look.kind):
        got = _flat_bevel(look, i) if k == "plane" else _cone_bevel(look, i) if k == "cone" else None
        if got:
            out[round(got[0], 5)].append({"faces": [i], "pairs": [got[1]]})
    return out


def _flat_bevel(look: Look, i: int):
    n, lines = look.normal(i, None), []
    for k in look.near[i]:
        c = O.curve(look.edges[k][0])
        if O.CURVE.get(c.GetType()) != "line":
            continue
        a, b = O._xyz(c.Value(c.FirstParameter())), O._xyz(c.Value(c.LastParameter()))
        lines.append((k, a, _unit(_sub(b, a)), math.dist(a, b)))
    best = None
    for x, (k, a, d, la) in enumerate(lines):
        for k2, a2, d2, lb in lines[x + 1:]:
            w = _off(a2, a, d)
            i1, i2 = look.other(k, i), look.other(k2, i)
            if abs(_dot(d, d2)) < 1 - 1e-6 or w < NEAR or w > 0.5 * min(la, lb) or i1 == i2 or look.kind[i1] != "plane" or look.kind[i2] != "plane":
                continue
            n1, n2 = look.normal(i1, None), look.normal(i2, None)
            c1, c2 = _dot(n, n1), _dot(n, n2)
            if abs(c1 - c2) > FLAT or not 0.3 < c1 < 0.99 or min(O.area(look.faces[j])[0] for j in (i1, i2)) < 1.2 * w * min(la, lb):
                continue
            phi = math.pi - math.acos(max(-1.0, min(1.0, _dot(n1, n2))))
            if best is None or w < best[0]:
                best = w, w / (2 * math.sin(phi / 2)), (i1, i2, look.mid(k))
    return best and best[1:]


def _cone_bevel(look: Look, i: int):
    s = look.surf[i].Cone()
    if abs(abs(s.SemiAngle()) - math.pi / 4) > 1e-4:           # los demás no son a 45°, y FORMS solo hace esos
        return None
    o, d, rings = O._xyz(s.Axis().Location()), O._xyz(s.Axis().Direction()), []
    for k in look.near[i]:
        c = O.curve(look.edges[k][0])
        if O.CURVE.get(c.GetType()) == "circle" and abs(abs(_dot(O._xyz(c.Circle().Axis().Direction()), d)) - 1) < FLAT:
            rings.append((c.Circle().Radius(), look.other(k, i), k))
    sides = {round(r, 5): (j, k) for r, j, k in rings}
    if len(sides) != 2:
        return None
    (ra, (ja, ka)), (rb, (jb, _kb)) = sorted(sides.items())
    kinds = {look.kind[ja], look.kind[jb]}
    if kinds != {"plane", "cylinder"} or rb - ra > max(ra, 0.5 * rb):
        return None
    c = ja if look.kind[ja] == "cylinder" else jb
    if _off(O._xyz(look.surf[c].Cylinder().Axis().Location()), o, d) > NEAR:
        return None
    return rb - ra, (ja, jb, look.mid(ka))


# ---------------------------------------------------------------------------------------------- agujeros
def _holes(look: Look) -> dict[tuple, list]:
    """{(cara plana de entrada, diámetro, hondo o None): [{faces, at, n}]}: cilindros enteros y huecos que salen a una cara plana."""
    seen, out = set(), collections.defaultdict(list)
    for i, k in enumerate(look.kind):
        if k != "cylinder" or i in seen:
            continue
        cy = look.surf[i].Cylinder()
        o, d, r = O._xyz(cy.Axis().Location()), O._xyz(cy.Axis().Direction()), cy.Radius()
        fs, todo = {i}, [i]
        while todo:                                            # las dos mitades de un mismo agujero
            for e in look.near[todo.pop()]:
                for j in look.edges[e][1:]:
                    if j not in fs and look.kind[j] == "cylinder" and abs(look.surf[j].Cylinder().Radius() - r) < NEAR \
                            and _off(O._xyz(look.surf[j].Cylinder().Axis().Location()), o, d) < NEAR \
                            and abs(abs(_dot(O._xyz(look.surf[j].Cylinder().Axis().Direction()), d)) - 1) < FLAT:
                        fs.add(j)
                        todo.append(j)
        seen |= fs
        a = [BRepTools.UVBounds_s(look.faces[j]) for j in fs]
        if sum(b[1] - b[0] for b in a) < 2 * math.pi - 1e-3:
            continue
        p, n = look._real(i)
        h = _dot(_sub(p, o), d)
        if _dot(n, _sub(p, tuple(x + h * y for x, y in zip(o, d)))) > 0:     # por fuera: es un eje, no un agujero
            continue
        ends = collections.defaultdict(set)                    # {altura: caras que tocan ahí}
        for j in fs:
            for e in look.near[j]:
                x = look.other(e, j)
                if x not in fs:
                    ends[round(_dot(_sub(look.mid(e), o), d), 3)].add(x)
        if len(ends) != 2 or any(len(x) != 1 for x in ends.values()):
            continue
        ha, hb = sorted(ends)
        fa, fb = next(iter(ends[ha])), next(iter(ends[hb]))
        long = hb - ha
        for (h, x), (_h2, y), out_dir in (((ha, fa), (hb, fb), -1.0), ((hb, fb), (ha, fa), 1.0)):
            if look.kind[x] != "plane" or abs(_dot(look.normal(x, None), d) - out_dir) > FLAT:
                continue                                       # por aquí no se entra
            top = tuple(a + h * b for a, b in zip(o, d))
            up = tuple(out_dir * c for c in d)
            blind = look.kind[y] == "plane" and abs(_dot(look.normal(y, None), d) - out_dir) < FLAT
            key = (tuple(round(c, 5) + 0.0 for c in up), round(_dot(top, up), 4), round(2 * r, 5), round(long, 4) if blind else None)
            bottom = [y] if blind else []
            out[key].append({"faces": sorted(fs) + bottom, "at": top, "n": up, "long": long})
            break
    return out


def _bore(shape, holes: list, d: float, deep: float | None):
    """Esos taladros, hechos otra vez."""
    reach = O._reach(shape)
    for h in holes:
        ax = gp_Ax2(gp_Pnt(*h["at"]), gp_Dir(*(-c for c in h["n"])))
        mk = BRepAlgoAPI_Cut(shape, BRepPrimAPI_MakeCylinder(ax, d / 2, deep if deep is not None else reach).Shape())
        if not mk.IsDone():
            return None
        shape = mk.Shape()
    return shape


def _try_holes(look: Look, was: tuple, holes: list, d: float, deep: float | None) -> dict | None:
    got = _strip(look.shape, [look.faces[i] for h in holes for i in h["faces"]])
    if got is None:
        return None
    shape, mk = got
    deeps = [deep] if deep is not None else [None] + ([holes[0]["long"]] if max(h["long"] for h in holes) - min(h["long"] for h in holes) < NEAR else [])
    for x in deeps:                                            # pasante; si se llevaría más de la pieza, hasta donde llega
        try:
            again = _bore(shape, holes, d, x)
        except Exception:                                      # noqa: BLE001
            again = None
        if again is not None and _alike(_quick(again), was):
            return {"shape": shape, "mk": mk, "op": {"type": "hole", "size": d, "depth": x, "n": len(holes), "normal": holes[0]["n"], "at": [h["at"] for h in holes]}}
    return None


# ---------------------------------------------------------------------------------------------- la cuenta entera
def _split(items: list, attempt) -> list:
    """Todos a la vez; si no se puede, por mitades: lo que no salga se queda como forma. `attempt` cambia la forma si acierta."""
    if attempt(items):
        return items
    if len(items) == 1:
        return []
    h = len(items) // 2
    return _split(items[:h], attempt) + _split(items[h:], attempt)


class Work:
    def __init__(self, shape, progress, skip, avoid=(), log: str = ""):
        self.shape, self.progress, self.skip, self.avoid, self.log = shape, progress, skip, set(avoid), log
        self.ops: list[dict] = []
        self.stop = time.monotonic() + PATIENCE
        self.names = {}                                        # {nº de cara: su nombre de siempre}, por su sitio en la forma de ahora
        self.total = len(O.subshapes(shape, O.FACE))
        self.axis = TN.axis(Look(shape)) if "whole" not in self.skip else None      # si parece torneada: lo que va alrededor de su eje, en el perfil

    def _note(self, got: dict) -> None:
        new = {}
        m = O.Body(got["shape"])
        for f, ns in self.names_now():
            for x in _heirs(got["mk"], f):
                k = m.map.FindIndex(x)
                if k:
                    new.setdefault(k, set()).update(ns)
        self.shape, self.names = got["shape"], new
        self.ops.append(got["op"])
        left = m.map.Extent()
        self.progress(min(0.85, 0.05 + 0.8 * (1 - left / max(self.total, 1))), f"Reconocer: {sum(o['n'] for o in self.ops)} detalles")

    def names_now(self):
        b = O.Body(self.shape)
        return [(f, self.names.get(i + 1, ())) for i, (f, _) in enumerate(b.faces())]

    def _pass(self, how: str) -> bool:
        """Una vuelta con una clase de operación: ¿ha salido alguna?"""
        find = FIND[how]
        before, done = len(self.ops), set()
        while True:
            look = Look(self.shape)
            found = find(look)
            if how == "cell" and self.axis:
                found = {k: gs for k, v in found.items() if (gs := [g for g in v if not TN.centered(g, self.axis)])}
            keys = [k for k in sorted(found, key=lambda k: (how == "cell" and k[2] != "add", str(k))) if k not in done]      # antes lo que sale que lo que entra
            if not keys or time.monotonic() > self.stop:
                return len(self.ops) > before
            key = keys[0]
            done.add(key)
            n = len(self.ops)
            self._size(how, key, found[key], look)
            if how == "cell" and len(self.ops) > n:            # quitado lo que había dentro, quizá el hueco es un vaciado
                self._pass("shell")

    def _size(self, how: str, key, groups: list, look: Look) -> None:
        size = key[2] if how == "hole" else key if how != "cell" else f"{key[2]} {key[3]}"
        name = f"{how} {key}"                                  # siempre el mismo para la misma pieza: sirve para pedir que se deje como estaba
        if name in self.skip:
            return
        state = {"look": look, "was": _quick(self.shape)}
        marks = [_place(look, g) for g in groups]

        def attempt(ms) -> bool:
            if time.monotonic() > self.stop:
                return False
            self.progress(0.05 + 0.8 * (1 - len(state["look"].faces) / max(self.total, 1)), "Reconocer la forma")
            now = FIND[how](state["look"]).get(key, []) if state.get("moved") else groups
            gs = [g for g in now if any(_met(_place(state["look"], g), m) for m in ms)] if len(ms) < len(marks) or state.get("moved") else now
            if len(gs) != len(ms) or not self._begin(f"{how} {size}", ms):
                return False
            got = _try_holes(state["look"], state["was"], gs, key[2], key[3]) if how == "hole" else PM.try_cells(
                state["look"], state["was"], gs, _strip, _quick, _alike) if how == "cell" else TN.try_shells(
                state["look"], state["was"], gs, size, _strip, _heirs, _quick, _alike) if how == "shell" else _try_edges(state["look"], state["was"], gs, size, how)
            self._begin("", ())
            if got is None:
                return False
            self._note({**got, "op": {**got["op"], "key": name}})
            state.update(look=Look(self.shape), was=_quick(self.shape), moved=True)
            return True
        _split(marks, attempt)

    def _begin(self, key: str, marks) -> bool:
        """Apunta lo que se va a probar: OCCT a veces entra en un bucle del que no sale, o se cae; `forms.recognize` lo ve y se salta justo eso."""
        name = f"{key} " + hashlib.sha1(repr(sorted(tuple(round(c, 2) for c in m) for m in marks)).encode()).hexdigest()[:12] if key else ""
        if key and (key in self.avoid or name in self.avoid):
            return False
        if self.log:
            with open(self.log, "w", encoding="utf-8") as f:
                f.write(name)
        return True

    def go(self) -> None:
        if "whole" not in self.skip and PT.way(Look(self.shape)):      # un tubo o un barrido enteros: quitarles antes un trozo los estropearía
            return
        for _ in range(ROUNDS):
            if not any([self._pass(how) for how in ORDER]):
                return

    def whole(self) -> list[dict]:
        """Lo que queda sin los detalles, entero en extrusiones y cortes; vacío si no se puede."""
        if "whole" in self.skip or time.monotonic() > self.stop or not self._begin("whole", ()):
            return []
        look = Look(self.shape)
        got = PT.way(look) or PM.whole(look, _quick, _alike)
        if len(got) != 1 and self.axis:                        # un cilindro o un tubo son una extrusión; con más formas, un perfil que da la vuelta
            got = TN.whole(look, self.axis, _quick, _alike)
            if not got:                                        # tiene algo más: lo de alrededor del eje se busca como en las demás
                self.axis = None
                self._begin("", ())
                self.go()
                return self.whole()
        if not got:
            got = PT.whole(look)
        self._begin("", ())
        return got


FIND = {"fillet": _rounds, "chamfer": _bevels, "hole": _holes, "cell": PM.cells, "shell": TN.shells}
ORDER = ("shell", "fillet", "chamfer", "hole", "shell", "cell")          # el vaciado, antes que sus redondeos si se puede; y siempre antes que el corte


def _place(look: Look, g: dict) -> tuple:
    return g["at"] if "at" in g else O.area(look.faces[g["faces"][0]])[1]


def _met(a, b) -> bool:
    return math.dist(a, b) < 10 * NEAR


# ---------------------------------------------------------------------------------------------- lo que se pide desde FORMS
def _read(path: str):
    s = TopoDS_Shape()
    if not BinTools.Read_s(s, path) or s.IsNull():
        raise ValueError("El cuerpo importado no se puede leer")
    return s


def _recognize(data, d, progress) -> dict:
    """{path, faces, face_next, skip} → {ops, base: {file, sha256, faces, face_next}, left}: las operaciones, en el orden en
    que se hacen, con su sitio en mm; `ops` vacío si no hay nada. `skip` = las que se dejan como forma, por su `key`."""
    s = _read(data["path"])
    solids = O.subshapes(s, O.SOLID)
    if data.get("scan"):                                       # solo mirar: para saber si merece la pena preguntar
        few = len(solids) == 1 and len(O.subshapes(s, O.FACE)) <= MAX_FACES
        return {"ops": [], "left": _left(Look(solids[0])) if few else {}, "form": few and bool(PM.ways(Look(solids[0]))), "turned": few and TN.axis(Look(solids[0])) is not None,
                "path": next((x["type"] for x in PT.whole(Look(solids[0]))), "") if few else ""}
    if len(solids) != 1:
        raise ValueError("Solo se reconocen las operaciones de una pieza de un solo sólido")
    n = len(O.subshapes(s, O.FACE))
    if n > MAX_FACES:
        raise ValueError(f"La pieza tiene {n} caras: como mucho {MAX_FACES}")
    progress(0.02, "Mirar la forma")
    names = data.get("faces") or list(range(1, n + 1))
    w = Work(TopoDS.Solid(solids[0]), progress, set(data.get("skip") or ()), data.get("avoid") or (), data.get("log") or "")
    place = O.Body(s).map
    w.names = {i + 1: {names[place.FindIndex(x) - 1]} for i, x in enumerate(O.subshapes(w.shape, O.FACE)) if place.FindIndex(x)}
    w.go()
    progress(0.85, "Reconocer el cuerpo")
    form = w.whole()
    if not w.ops and not form:
        return {"ops": [], "left": _left(Look(s))}
    progress(0.88, "Guardar la forma sin los detalles")
    file = os.path.join(d, "base.brep")
    if not BinTools.Write_s(w.shape, file):
        raise ValueError("No se ha podido guardar el cuerpo")
    with open(file, "rb") as h:
        sha = hashlib.sha256(h.read()).hexdigest()
    top, faces, used = max(names + [data.get("face_next", 1) - 1]), [], set()
    for i in range(len(O.subshapes(w.shape, O.FACE))):         # cada cara, con el nombre que ya tenía
        k = next((x for x in sorted(w.names.get(i + 1, ())) if x not in used), None)
        if k is None:
            top += 1
            k = top
        used.add(k)
        faces.append(k)
    return {"ops": w.ops[::-1], "whole": form, "base": {"file": file, "sha256": sha, "faces": faces, "face_next": top + 1}, "left": {} if form else _left(Look(w.shape)),
            "box": _box(s)}


def _box(shape) -> list:
    b = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, b, False, False)
    return [O._xyz(b.CornerMin()), O._xyz(b.CornerMax())]


def _compare(data, _d, _progress) -> dict:
    """{steps, body, path} → {same}: ¿es la receta la misma pieza que el cuerpo guardado?"""
    st, bad, _ = O.run(data["steps"])
    if bad:
        return {"same": False, "failed": bad}
    a, b = st.bodies[data["body"]].shape, _read(data["path"])
    return {"same": same(_mass(a), _mass(b)) and _faces_match(a, b), "failed": []}


def _faces_match(a, b) -> bool:
    """Cada superficie de una está en la otra, con la misma área (aunque venga en más trozos)."""
    def sums(s):
        out = collections.defaultdict(float)
        for x in O.subshapes(s, O.FACE):
            g = O.surface(x)
            k = O.SURF.get(g.GetType(), "other")
            if k == "plane":
                fr = O.face_frame(x)
                key = (k, *(round(c, 3) + 0.0 for c in fr.n), round(_dot(fr.o, fr.n), 2) + 0.0)
            elif k == "cylinder":
                key = (k, round(g.Cylinder().Radius(), 3))
            else:
                key = ("round",)
            out[key] += O.area(x)[0]
        return out
    x, y = sums(a), sums(b)
    big = sum(y.values())
    return all(abs(x.get(k, 0.0) - y.get(k, 0.0)) < 1e-5 * big for k in {*x, *y})


def _left(look: Look) -> dict:
    """Lo que parece un detalle y se ha quedado como forma."""
    return {"fillet": sum(map(len, _rounds(look).values())), "chamfer": sum(map(len, _bevels(look).values())), "hole": sum(map(len, _holes(look).values()))}


OPS = {"recognize": _recognize, "compare": _compare}

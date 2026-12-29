"""Doblar una chapa por una línea dibujada, y hacerla ya doblada desde un perfil (`forms.doc`, operaciones `bend` y `fold`). Solo en el proceso de OCCT.

Doblar: la franja que se dobla sale de la chapa plana (giro × (radio interior + K × espesor), lo mismo que cuenta el desplegado) y se cambia por el pliegue;
lo que queda al otro lado gira con ella, sin estirarse. Al abrirla vuelve a ser la chapa que se dibujó.
"""
from __future__ import annotations

import math

from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism, BRepPrimAPI_MakeRevol
from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec
from OCP.TopoDS import TopoDS

from . import occt_ops as O
from . import sheet as SH

TOUCH = 1e-5


def _add(p, v, k: float = 1.0) -> tuple:
    return tuple(a + k * b for a, b in zip(p, v))


def _dot(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b) -> tuple:
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def _near(a, b) -> float:
    return BRepExtrema_DistShapeShape(a, b).Value()


def _loose(shape, old: O.Body, mk) -> list[O.Body]:
    """Cada sólido de un corte, con los nombres de las caras de antes."""
    named = O.carry(old, mk, shape)
    out = []
    for x in O.subshapes(shape, O.SOLID):
        b = O.Body(x)
        for f, ns in named.faces():
            if b.map.FindIndex(f):
                b.tag(f, ns)
        out.append(b)
    return out


def _spot(st: O.State, line: dict) -> tuple[tuple, tuple, float]:
    """Un punto de la línea que está sobre la chapa, hacia dónde mira esa cara y el espesor que hay debajo."""
    b, a, z = st.body, line["a"], line["b"]
    ray = O.IntCurvesFace_ShapeIntersector()
    ray.Load(b.shape, 1e-6)
    n = line["n"]
    for i in (8, 4, 12, 2, 6, 10, 14, 1, 3, 5, 7, 9, 11, 13, 15):
        p = _add(a, [y - x for x, y in zip(a, z)], i / 16)
        for k in (1, -1):                                      # la línea puede estar en la cara de arriba o en la de abajo
            up = tuple(k * c for c in n)
            ray.Perform(O.gp_Lin(gp_Pnt(*_add(p, up)), gp_Dir(*(-c for c in up))), 0, 1e6)
            hits = sorted(ray.WParameter(j) for j in range(1, ray.NbPnt() + 1))
            if len(hits) > 1 and abs(hits[0] - 1) < TOUCH and hits[1] - hits[0] > 1e-3:
                return p, up, hits[1] - hits[0]
    raise ValueError("La línea por donde se dobla tiene que estar dibujada sobre la chapa, en una de sus caras")


def _slab(p, u, v, n, wide: float, reach: float):
    fr = O.Frame(_add(_add(p, u, -reach), n, -reach), u, tuple(-c for c in _cross(n, u)) if _dot(_cross(n, u), v) < 0 else _cross(n, u))
    loop = [(0, 0), (2 * reach, 0), (2 * reach, 2 * reach), (0, 2 * reach)]
    if _dot(fr.y, n) < 0:
        loop = [(x, -y) for x, y in reversed(loop)]
    es = [{"id": str(i), "fwd": True, "kind": "line", "a": q, "b": loop[(i + 1) % 4]} for i, q in enumerate(loop)]
    face, _ = O.region_face(fr, {"loops": [es]}, {"outer": 0, "holes": []})
    return O.Body(BRepPrimAPI_MakePrism(face, gp_Vec(*(c * wide for c in v))).Shape())


def _parted(b: O.Body, p, u, v, n, wide: float, t: float) -> tuple[list, list, list] | None:
    """(franjas, lo que gira, lo que se queda) al quitar la franja que va de `p` a `wide` mm hacia `v`; None si la chapa sigue unida por otro lado."""
    reach = O._reach(b.shape) + max(abs(c) for c in p) + 10
    tool = _slab(p, u, v, n, wide, reach)
    mk = O.BRepAlgoAPI_Common(b.shape, tool.shape)
    strips = _loose(mk.Shape(), b, mk)
    dot = O.BRepBuilderAPI_MakeVertex(gp_Pnt(*_add(_add(p, v, wide / 2), n, -t / 2))).Vertex()
    mine = [x for x in strips if _near(x.shape, dot) < TOUCH]

    def flat(x):                                               # está en la misma chapa
        return all(-t - TOUCH < _dot([a - c for a, c in zip(O._xyz(O.BRep_Tool.Pnt_s(TopoDS.Vertex(w))), p)], n) < TOUCH for w in O.subshapes(x.shape, O.VERTEX))
    for use in (mine, [x for x in strips if flat(x)]):         # si una ventana deja dos tiras, se doblan las dos
        if not use:
            continue
        mk = O.BRepAlgoAPI_Cut(b.shape, O._compound([x.shape for x in use]) if len(use) > 1 else use[0].shape)
        rest = _loose(mk.Shape(), b, mk)
        ends = [[f for y in use for f, _ in y.faces() if _across(f, p, v, k)] for k in (0.0, wide)]
        move, stay = [], []
        for x in rest:
            low, far = (any(_near(x.shape, f) < TOUCH for f in fs) for fs in ends)
            if low and far:
                break
            (move if far else stay).append(x)
        else:
            return use, move, stay
    return None


def _across(face, p, v, k: float) -> bool:
    """¿Es un corte de la franja, a `k` mm de `p`?"""
    if O.surface(face).GetType() != O.ST.GeomAbs_Plane:
        return False
    fr = O.face_frame(face)
    return abs(_dot(fr.n, v)) > 1 - 1e-9 and abs(_dot([a - c for a, c in zip(fr.o, p)], v) - k) < TOUCH


def _strip_face(x: O.Body, p, v, wide: float):
    """La sección de la franja, si es la misma de lado a lado; None si un agujero o un borde inclinado la cambia."""
    near, far = ([f for f, _ in x.faces() if _across(f, p, v, k)] for k in (0.0, wide))
    if len(near) != 1 or len(far) != 1:
        return None
    want = O.area(near[0])[0] * wide
    full = BRepPrimAPI_MakePrism(near[0], gp_Vec(*(c * wide for c in v))).Shape()
    both = O.BRepAlgoAPI_Common(x.shape, full)
    if abs(x.volume() - want) > 1e-6 * want or abs(O.volume(both.Shape()) - want) > 1e-6 * want:
        return None
    return near[0]


def op_bend(st: O.State, s: dict) -> None:
    if st.body is None:
        raise ValueError("No hay chapa que doblar")
    fr, sk = st.sketches[s["sketch"]]
    lines = [{"id": x["id"], "a": O._xyz(fr.pt(x["a"])), "b": O._xyz(fr.pt(x["b"])), "n": fr.n, "flip": x["id"] in s["flip"]} for x in s["lines"]]
    was, fid = st.body.volume(), s["id"]
    g, r = math.radians(abs(s["angle"])), s["radius"]
    grown = 0.0
    for i, ln in enumerate(lines):
        p, top, t = _spot(st, ln)
        up = (s["angle"] > 0) == (_dot(top, ln["n"]) > 0)      # hacia el lado al que mira el croquis, o al contrario
        wide = SH.width(g, r, t, {"k": s["k"]})
        u = [b - a for a, b in zip(ln["a"], ln["b"])]
        u = tuple(c / math.hypot(*u) for c in u)
        ways = []
        for v in (_cross(top, u), _cross(u, top)):
            at = p if s["start"] else _add(p, v, -wide / 2)
            got = _parted(st.body, at, u, v, top, wide, t)
            if got and got[1] and got[2]:
                ways.append((sum(x.volume() for x in got[1]), at, v, got))
        if not ways:
            raise ValueError("Por esta línea la chapa no se separa en dos lados: tiene que cruzarla de borde a borde y dejar chapa a cada lado del pliegue")
        ways.sort(key=lambda w: w[0])
        if ln["flip"]:
            if len(ways) < 2:
                raise ValueError("Hacia el otro lado no se puede doblar por esta línea")
            ways.reverse()
        _, at, v, (strips, move, stay) = ways[0]
        faces = [_strip_face(x, at, v, wide) for x in strips]
        if None in faces:
            e = ValueError(f"En la franja que se dobla ({SH.num(wide)} mm) hay un agujero, un corte o un borde inclinado: apártalo de la línea"
                           + ("" if s["start"] else ", o haz que el pliegue empiece en la línea"))
            e.where = p
            raise e
        # el centro del giro: encima de la chapa si sube, debajo si baja
        n = top if up else tuple(-c for c in top)
        c = _add(_add(at, top, 0 if up else -t), n, r)
        turn = _cross(v, n)
        ax = gp_Ax1(gp_Pnt(*c), gp_Dir(*turn))
        slide, tr = gp_Trsf(), gp_Trsf()
        slide.SetTranslation(gp_Vec(*(-wide * k for k in v)))
        tr.SetRotation(ax, g)
        tr.Multiply(slide)
        name = f"{fid}/{ln['id']}"
        parts = [O._moved(st, x, tr, f"{name}/") for x in move]
        for f in faces:
            parts.append(_curl(name, f, ax, g, c, r, t, len(parts)))
        grown += sum(x.volume() for x in parts[len(move):]) - sum(x.volume() for x in strips)
        base = stay[0]
        parts = [*stay[1:], *parts]
        mk = O.BRepAlgoAPI_Fuse()
        a, b = O.List_TopoDS_Shape(), O.List_TopoDS_Shape()
        a.Append(base.shape)
        for x in parts:
            b.Append(x.shape)
        mk.SetArguments(a)
        mk.SetTools(b)
        mk.Build()
        new = O.unify(O.carry(base, mk, mk.Shape(), parts)) if mk.IsDone() else None
        if new is None or len(O.subshapes(new.shape, O.SOLID)) != 1 or abs(new.volume() - was - grown) > 1e-6 * was:
            raise ValueError("Al doblarla, la chapa choca consigo misma")
        gone = O._compound([x.shape for x in move])
        for m in lines[i + 1:]:                                # las líneas que van en el trozo que gira, giran con él
            mid = _add(m["a"], [y - x for x, y in zip(m["a"], m["b"])], 0.5)
            if _near(gone, O.BRepBuilderAPI_MakeVertex(gp_Pnt(*mid)).Vertex()) < TOUCH:
                m.update(a=O._xyz(gp_Pnt(*m["a"]).Transformed(tr)), b=O._xyz(gp_Pnt(*m["b"]).Transformed(tr)), n=O._xyz(gp_Vec(*m["n"]).Transformed(tr)))
        st.body = new
        left = O._compound([x.shape for x in stay])
        st.marks = [O._mark_moved(m, tr, f"{name}/") if _near(gone, w) < _near(left, w) else m
                    for m in st.marks for w in [O.BRepBuilderAPI_MakeVertex(gp_Pnt(*m["at"])).Vertex()]]


def _curl(name: str, face, ax, g: float, c, r: float, t: float, i: int) -> O.Body:
    """La franja ya doblada: su sección, girada."""
    x = O.Body(BRepPrimAPI_MakeRevol(face, ax, g).Shape())
    if x.volume() < 0:
        x = O._turned(x)
    for k, (f, _) in enumerate(x.faces()):
        s = O.surface(f)
        if s.GetType() == O.ST.GeomAbs_Cylinder:
            x.tag(f, [f"{name}/{'in' if abs(s.Cylinder().Radius() - r) < 1e-6 else 'out'}"])
        else:
            x.tag(f, [f"{name}/side/{i}.{k}"])
    return x


def op_fold(st: O.State, s: dict) -> None:
    fr, _ = st.sketches[s["sketch"]]
    long = s["length"]
    if s["both"]:
        fr = O.Frame(_add(fr.o, fr.n, -long / 2), fr.x, fr.n)
    face, made = O.region_face(fr, {"loops": [s["loop"]]}, {"outer": 0, "holes": []})
    st.body = O._join(st, O.prism(s["id"], face, made, fr.vec(long if s["both"] or not s["back"] else -long), st.kin, {}), s["op"], s["id"])

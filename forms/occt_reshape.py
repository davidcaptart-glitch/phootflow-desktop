"""Inclinar caras y escalar (`forms.doc`, operaciones `draft` y `scale`). Solo en el proceso de OCCT."""
from __future__ import annotations

import math

from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_GTransform, BRepBuilderAPI_Transform
from OCP.BRepOffsetAPI import BRepOffsetAPI_DraftAngle
from OCP.gp import gp_Dir, gp_GTrsf, gp_Mat, gp_Pnt, gp_Trsf, gp_XYZ
from OCP.TopoDS import TopoDS

from . import occt_ops as O
from .pegs import mm


def op_draft(st: O.State, s: dict) -> None:
    from .occt_gear import plane_frame
    b = st.body
    if b is None:
        raise ValueError("No hay ninguna pieza que inclinar")
    fr = plane_frame(st, s["plane"], s["offset"])
    n = fr.n
    if isinstance(s["plane"], dict) and "face" in s["plane"]:  # una cara mira hacia fuera: se inclina hacia donde está la pieza
        c = O.center(b.shape, b.volume())
        if sum((p - q) * k for p, q, k in zip(c, fr.o, n)) < 0:
            n = tuple(-k for k in n)
    if s["flip"]:
        n = tuple(-k for k in n)
    if s["faces"] == "sides":
        got = [i for i, (f, _) in enumerate(b.faces()) if _upright(f, n)]
        if not got:
            raise ValueError("No hay ninguna pared recta que inclinar: elige las caras")
    else:
        got = sorted({i for r in s["faces"] for i in O.find_faces(b, st.kin, r)})
        for i in got:
            sf = O.surface(b.map.FindKey(i + 1))
            if sf.GetType() not in (O.ST.GeomAbs_Plane, O.ST.GeomAbs_Cylinder, O.ST.GeomAbs_Cone):
                raise ValueError("Solo se inclinan caras planas, cilindros y conos")
            if sf.GetType() == O.ST.GeomAbs_Plane and abs(sum(p * q for p, q in zip(O._xyz(sf.Plane().Axis().Direction()), n))) > 1 - 1e-9:
                raise ValueError("Esa cara es paralela al plano que se queda quieto: no se puede inclinar")
    no = ValueError(f"No se pueden inclinar {mm(s['angle'])}° esas caras: prueba con menos, o inclínalas antes de redondear sus esquinas")
    mk = BRepOffsetAPI_DraftAngle(b.shape)
    pln = O.Frame(fr.o, fr.x, n).plane()
    try:
        for i in got:
            f = TopoDS.Face(b.map.FindKey(i + 1))
            mk.Add(f, gp_Dir(*n), math.radians(s["angle"]), pln, True)
            if not mk.AddDone():
                raise no
        mk.Build()
        if not mk.IsDone():
            raise no
        shape = mk.Shape()
    except ValueError:
        raise
    except Exception:                                          # noqa: BLE001 - Standard_Failure
        raise no from None
    new = O.Body(shape)
    for f, ns in b.faces():                                    # `Modified` no cuenta las inclinadas
        new.tag(mk.ModifiedShape(f), ns)
    if not new.ok() or not all(new.names) or new.volume() < 1e-9 or len(O.subshapes(shape, O.SOLID)) != len(O.subshapes(b.shape, O.SOLID)):
        raise no
    if abs(new.volume() - b.volume()) < 1e-9 * b.volume():
        raise no
    st.body = new


def _upright(f, n) -> bool:
    s = O.surface(f)
    if s.GetType() == O.ST.GeomAbs_Plane:
        return abs(sum(a * b for a, b in zip(O._xyz(s.Plane().Axis().Direction()), n))) < 1e-9
    if s.GetType() == O.ST.GeomAbs_Cylinder:
        return abs(sum(a * b for a, b in zip(O._xyz(s.Cylinder().Axis().Direction()), n))) > 1 - 1e-9
    return False


# ------------------------------------------------------------------------------------------------ escalar
def box(shape) -> tuple:
    q = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, q, False, False)
    lo, hi = O._xyz(q.CornerMin()), O._xyz(q.CornerMax())
    return lo, hi


def op_scale(st: O.State, s: dict) -> None:
    if st.body is None:
        raise ValueError("No hay ninguna pieza que escalar")
    old, mine = st.body, lambda k: st.focus in O._chain(st.into, k)
    if st.marks:
        raise ValueError("La pieza lleva roscas y dejarían de valer para su tornillo: escálala antes de ponerlas")
    if any(mine(g["body"]) for g in st.gems.values()):
        raise ValueError("La pieza lleva gemas engastadas, que no cambian de tamaño: escálala antes de engastarlas")
    lo, hi = box(old.shape)
    k = s["factor"]
    if s["size"]:
        have = [b - a for a, b in zip(lo, hi)]
        k = [1.0 if w is None else w / h for w, h in zip(s["size"], have)]
        if s["even"]:
            k = [next(q for q, w in zip(k, s["size"]) if w is not None)] * 3
    if any(not 1e-3 <= q <= 1e3 for q in k):
        raise ValueError("Escala entre 0,001 y 1000 veces")
    if all(abs(q - 1) < 1e-9 for q in k):
        raise ValueError("No cambia de tamaño: escala 1")
    at = s["about"]
    if at in ("center", "base"):
        at = [(a + b) / 2 for a, b in zip(lo, hi)]
        if s["about"] == "base":
            at[2] = lo[2]
    same = max(k) - min(k) < 1e-12
    if same:
        tr = gp_Trsf()
        tr.SetScale(gp_Pnt(*at), k[0])
    else:
        tr = gp_GTrsf(gp_Mat(k[0], 0, 0, 0, k[1], 0, 0, 0, k[2]), gp_XYZ(*(a * (1 - q) for a, q in zip(at, k))))

    def go(b: O.Body) -> O.Body:
        mk = (BRepBuilderAPI_Transform if same else BRepBuilderAPI_GTransform)(b.shape, tr, True)
        n = O.Body(mk.Shape())
        for f, ns in b.faces():
            n.tag(mk.ModifiedShape(f), ns)
        return n
    new = go(old)
    if abs(new.volume() / (old.volume() * k[0] * k[1] * k[2]) - 1) > 1e-6 or not new.ok() or not all(new.names):
        raise ValueError("El motor no sabe escalar así este cuerpo")
    st.body = new
    pt = lambda v: tuple(a + (x - a) * q for x, a, q in zip(v, at, k))  # noqa: E731

    def vec(v, up=False):
        w = [x / q if up else x * q for x, q in zip(v, k)]
        m = math.sqrt(sum(x * x for x in w))
        return tuple(x / m for x in w)

    def frame(h: dict) -> dict:
        n = vec(h["n"], True) if "n" in h else None
        return {**h, **{q: list(pt(h[q])) for q in ("o", "c") if q in h}, **{q: list(vec(h[q])) for q in ("x", "y") if q in h}, **({"n": list(n)} if n else {})}
    for q, b in st.home.items():
        if mine(b) and q in st.tools:
            st.tools[q] = [(op, go(t)) for op, t in st.tools[q]]
    for q, h in list(st.helpers.items()):
        if h["body"] and mine(h["body"]):
            st.helpers[q] = {**frame(h), **({"n": list(vec(h["n"]))} if h.get("kind") == "axis" else {})}
    for q, r in list(st.reliefs.items()):
        if mine(r["body"]):
            st.reliefs[q] = {**r, "frame": frame(r["frame"]), "box": r["box"] and [[pt(p) for p in e] for e in r["box"]]}
    for q, (fr, sk) in list(st.sketches.items()):
        if (h := O._plane_home(st, sk["plane"])) and mine(h):
            st.sketches[q] = (O.Frame(pt(fr.o), vec(fr.x), vec(fr.n, True)), sk)

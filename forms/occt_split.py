"""Partir un cuerpo por un plano (`forms.doc`, operación `split`). Solo en el proceso de OCCT.

El lado hacia el que mira el plano es un cuerpo nuevo, que se llama como la operación; el otro sigue siendo el de antes. Con `keep` se queda solo uno.
"""
from __future__ import annotations

import math

from OCP.BRepAlgoAPI import BRepAlgoAPI_Splitter
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace

from . import occt_ops as O


def _plane(st: O.State, s: dict) -> O.Frame:
    pl = s["plane"]
    if not isinstance(pl, dict):
        return O.world_frame(pl, s["offset"])
    if "helper" in pl:
        fr = O._helper_plane(st, pl)
    else:
        b = st.at(pl["face"])
        frs = [O.face_frame(b.map.FindKey(i + 1)) for i in O.find_faces(b, st.kin, pl["face"])]
        fr = frs[0]
        if any(math.dist(f.o, fr.o) > 1e-7 or math.dist(f.n, fr.n) > 1e-9 for f in frs[1:]):
            raise O.Doubt("La cara por la que se parte ahora podría ser más de una")
    return O.Frame(tuple(a + n * s["offset"] for a, n in zip(fr.o, fr.n)), fr.x, fr.n)


def op_split(st: O.State, s: dict) -> None:
    old, fid = st.body, s["id"]
    if old is None:
        raise ValueError("No hay nada que partir")
    fr = _plane(st, s)
    side = lambda p: sum((a - o) * n for a, o, n in zip(p, fr.o, fr.n))  # noqa: E731
    c = O.center(old.shape, old.volume())
    mid = [sum((a - o) * u for a, o, u in zip(c, fr.o, v)) for v in (fr.x, fr.y)]
    r = 2 * O._reach(old.shape)
    tool = BRepBuilderAPI_MakeFace(fr.plane(), mid[0] - r, mid[0] + r, mid[1] - r, mid[1] + r).Face()
    a, b = O.List_TopoDS_Shape(), O.List_TopoDS_Shape()
    a.Append(old.shape)
    b.Append(tool)
    mk = BRepAlgoAPI_Splitter()
    mk.SetArguments(a)
    mk.SetTools(b)
    mk.Build()
    if not mk.IsDone():
        raise ValueError("OCCT no ha podido partir el cuerpo por ahí")
    sides: dict[bool, list] = {True: [], False: []}
    for x in O.subshapes(mk.Shape(), O.SOLID):                 # el centro de un trozo cae en su lado
        sides[side(O.center(x, O.volume(x))) > 0].append(x)
    if not sides[True] or not sides[False]:
        raise ValueError("El plano no corta el cuerpo: pasa por fuera")
    made = {}
    for front, xs in sides.items():
        new = O.Body(xs[0] if len(xs) == 1 else O._compound(xs))
        for f, ns in old.faces():
            for g in O.items(mk.Modified(f)) or [f]:
                new.tag(g, ns)
        for g in O.items(mk.Modified(tool)) or [tool]:
            new.tag(g, [f"{fid}/cut"])
        new.marks = []
        made[front] = new
    v = old.volume()
    if abs(made[True].volume() + made[False].volume() - v) > 1e-6 * v or not all(x.ok() and all(x.names) for x in made.values()):
        raise ValueError("El motor no sabe partir este cuerpo por ahí: los trozos no cuadran con él")
    was = len(O.subshapes(old.shape, O.SOLID))
    for front, xs in sides.items():
        if len(xs) > was and not s["pieces"] and s["keep"] in ("both", "front" if front else "back"):
            raise ValueError(f"De un lado salen {len(xs)} trozos sueltos. Si es lo que quieres, marca «Aceptar trozos sueltos»")
    k = st.focus
    if s["keep"] != "both":
        st.body = made[s["keep"] == "front"]
        return
    st.body = made[False]
    st.bodies[fid] = made[True]
    st.threads[fid] = [dict(m) for m in st.marks]              # cada rosca es de quien conserve su pared (`threads`)
    _hand_over(st, k, fid, made, side)


def _hand_over(st: O.State, k: str, fid: str, made: dict, side) -> None:
    """Lo que solo queda en el trozo nuevo pasa a ser suyo: sus operaciones, y lo que lleva encima."""
    has = {front: {n.split("/", 1)[0] for ns in b.names for n in ns} for front, b in made.items()}
    for op, home in list(st.home.items()):
        if home == k and op != k and op in has[True] and op not in has[False]:
            st.home[op] = fid
    st.home[fid] = fid
    for op, g in list(st.gems.items()):
        if g["body"] == k and g["at"] and all(side(x["o"]) > 0 for x in g["at"]):
            st.gems[op] = {**g, "body": fid}
    for op, r in list(st.reliefs.items()):
        if r["body"] == k and side(r["frame"]["o"]) > 0:
            st.reliefs[op] = {**r, "body": fid}
    for op, h in list(st.helpers.items()):
        if h["body"] == k and side(h["c"]) > 0:
            st.helpers[op] = {**h, "body": fid}

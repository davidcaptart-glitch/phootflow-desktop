"""Lo que un ensamblaje le pregunta al motor (dentro de su proceso; solo lo importa `occt_worker`)."""
from __future__ import annotations

from . import occt_ops as O


def _end(st: O.State, e: dict) -> dict:
    """Una cara plana → su punto y hacia dónde mira; lo demás → su eje, con el sentido que tenía al elegirlo (`d`)."""
    if "face" in e:
        b = st.at(e["face"])
        got = O.find_faces(b, st.kin, e["face"])
        f = O.TopoDS.Face(b.map.FindKey(got[0] + 1))
        if O.surface(f).GetType() == O.ST.GeomAbs_Plane:
            fr = O.face_frame(f)
            for i in got[1:]:                                  # cortada en trozos: vale si siguen en el mismo plano
                x = O.face_frame(O.TopoDS.Face(b.map.FindKey(i + 1)))
                if max(abs(p - q) for p, q in zip((*fr.o, *fr.n), (*x.o, *x.n))) > 1e-6:
                    raise O.Doubt("La cara elegida ahora podría ser más de una")
            return {"kind": "plane", "p": O.area(f)[1], "n": fr.n}
    p, u = O._direction(st, e)
    return {"kind": "axis", "p": p, "n": u}


def _ends(data, d, progress) -> dict:
    """{steps, ends: [{"face" | "edge": referencia, "d"}]} → [{"kind", "p", "n"} | {"error", "code"}]"""
    st, failed, _ = O.run(data["steps"])
    out = []
    for e in data["ends"]:
        try:
            out.append(_end(st, e))
        except ValueError as x:
            why = f" («{failed[0]['feature']}» tiene un fallo: {failed[0]['message']})" if failed else ""
            out.append({"error": str(x) + why, "code": getattr(x, "code", "error")})
    return {"ends": out}


OPS = {"ends": _ends}

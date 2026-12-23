"""Lo que un ensamblaje le pregunta al motor (dentro de su proceso; solo lo importa `occt_worker`)."""
from __future__ import annotations

from OCP.gp import gp_Trsf
from OCP.TopLoc import TopLoc_Location

from . import occt_ops as O
from . import place as PL

_SHARED: dict[tuple, dict] = {}                   # dos piezas en la misma posición una de otra se comparan una sola vez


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


def _corners(box, m) -> list[list[float]]:
    """La caja de una pieza ya puesta en su sitio."""
    (a, b, c), (x, y, z) = box
    ps = [(i, j, k) for i in (a, x) for j in (b, y) for k in (c, z)]
    w = [[m[4 * r] * p[0] + m[4 * r + 1] * p[1] + m[4 * r + 2] * p[2] + m[4 * r + 3] for p in ps] for r in range(3)]
    return [[min(v) for v in w], [max(v) for v in w]]


def _clash(data, d, progress) -> dict:
    """{parts: {pieza: steps}, copies: [{id, part, m}], tol} → {pairs: [{a, b, volume, bbox}], failed: [{a, b, message}], compared}.
    Cajas primero; lo que comparten de verdad, después. Tocarse no es chocar."""
    parts = {}
    for k, steps in data["parts"].items():
        st, _, _ = O.run(steps)
        if st.bodies:
            parts[k] = [(b.shape, O._sum(b.shape)["bbox"]) for b in st.bodies.values()], O.hashlib.sha1(O.json.dumps(steps, sort_keys=True).encode()).hexdigest()
    cs = [(c["id"], *parts[c["part"]], c["m"]) for c in data["copies"] if c["part"] in parts]
    boxes = [[_corners(box, m) for _, box in bodies] for _, bodies, _, m in cs]
    only = set(data.get("only") or ())
    near = [(i, j) for i in range(len(cs)) for j in range(i + 1, len(cs))
            if (not only or only & {cs[i][0], cs[j][0]}) and any(all(p[0][k] < q[1][k] - 1e-7 and q[0][k] < p[1][k] - 1e-7 for k in range(3)) for p in boxes[i] for q in boxes[j])]
    out = {"pairs": [], "failed": [], "compared": len(near)}
    for n, (i, j) in enumerate(near):
        progress(n / len(near), f"Comparar {n + 1} de {len(near)}")
        (ia, A, ka, ma), (ib, B, kb, mb) = cs[i], cs[j]
        rel = PL.between(ma, mb)
        key = (ka, kb, tuple(round(v, 7) for v in rel))
        if key not in _SHARED:
            if len(_SHARED) > 5000:
                _SHARED.clear()
            _SHARED[key] = _shared(A, B, rel)
        got = _SHARED[key]
        if got.get("message"):
            out["failed"].append({"a": ia, "b": ib, "message": got["message"]})
        elif got["volume"] > data["tol"]:
            out["pairs"].append({"a": ia, "b": ib, "volume": got["volume"], "bbox": _corners(got["bbox"], ma)})
    return out


def _shared(A: list, B: list, rel: list) -> dict:
    """Lo que comparten dos piezas, con la segunda en `rel` respecto a la primera."""
    tr = gp_Trsf()
    tr.SetValues(*rel)
    loc, vol, lo, hi = TopLoc_Location(tr), 0.0, [float("inf")] * 3, [float("-inf")] * 3
    for a, _ in A:
        for b, _ in B:
            try:
                mk = O.BRepAlgoAPI_Common(a, b.Moved(loc))
                if not mk.IsDone():
                    raise ValueError
                s = mk.Shape()
                v = O.volume(s) if O.subshapes(s, O.SOLID) else 0.0
            except Exception:                                  # noqa: BLE001 - no se calla: se dice qué pareja no se ha podido comparar
                return {"message": "No se han podido comparar"}
            if v > 0:
                box = O._sum(s)["bbox"]
                vol += v
                lo, hi = [min(x, y) for x, y in zip(lo, box[0])], [max(x, y) for x, y in zip(hi, box[1])]
    return {"volume": vol, "bbox": [lo, hi]}


OPS = {"ends": _ends, "clash": _clash}

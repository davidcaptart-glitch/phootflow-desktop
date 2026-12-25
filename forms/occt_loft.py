"""La transición entre perfiles (`forms.doc`, operación `loft`). Solo en el proceso de OCCT."""
from __future__ import annotations

import math

from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
from OCP.TopoDS import TopoDS

from . import occt_ops as O


def _section(st: O.State, x: dict, n: int, first_last: bool) -> dict:
    """Una boca: su plano, sus contornos (el de fuera y, si lo hay, el hueco) o, en una punta, un punto suelto."""
    fr, sk = st.sketches[x["sketch"]]
    who = f"El perfil {n}"
    if not sk["loops"] and len(sk["centers"]) == 1:
        if not first_last:
            raise ValueError(f"{who} es un punto: solo puede serlo el primero o el último")
        p = fr.pt(sk["centers"][0]["p"])
        return {"fr": fr, "point": p, "at": O._xyz(p), "loops": []}
    try:
        regs = O._regions(sk, fr, x.get("pick"))
    except O.Lost:
        raise
    except ValueError as e:
        new = ValueError(f"{who}: {e}")
        new.where = getattr(e, "where", None)
        raise new from None
    if len(regs) > 1:
        raise ValueError(f"{who} tiene {len(regs)} contornos: elige uno")
    r = regs[0]
    if len(r["holes"]) > 1:
        raise ValueError(f"{who} tiene {len(r['holes'])} huecos: la transición admite uno, como mucho")
    face, _ = O.region_face(fr, sk, r)
    return {"fr": fr, "point": None, "at": O.area(face)[1], "loops": [(sk["loops"][k], sk["from"]) for k in (r["outer"], *r["holes"])]}


def _in_order(secs: list[dict]) -> None:
    """Los perfiles tienen que ir uno detrás de otro: ni dos en el mismo sitio ni uno que vuelva atrás."""
    n = secs[0]["fr"].n
    flat = all(abs(abs(sum(a * b for a, b in zip(s["fr"].n, n))) - 1) < 1e-9 for s in secs)
    if flat:
        h = [sum(a * b for a, b in zip(s["at"], n)) for s in secs]
        for i, (a, b) in enumerate(zip(h, h[1:]), 1):
            if abs(b - a) < 1e-6:
                raise ValueError(f"Los perfiles {i} y {i + 1} están a la misma altura: sepáralos")
        up = h[1] > h[0]
        for i, (a, b) in enumerate(zip(h[1:], h[2:]), 2):
            if (b > a) != up:
                raise ValueError(f"El perfil {i + 1} vuelve hacia atrás: ponlos en el orden en que se recorren")
        return
    for i, (a, b) in enumerate(zip(secs, secs[1:]), 1):
        if math.dist(a["at"], b["at"]) < 1e-6:
            raise ValueError(f"Los perfiles {i} y {i + 1} están en el mismo sitio: sepáralos")


def _skin(fid: str, secs: list[dict], k: int, ruled: bool, kin: O.Kin) -> O.Body:
    """El cuerpo entre los contornos `k` de cada perfil (0 = el de fuera, 1 = el hueco)."""
    mk = BRepOffsetAPI_ThruSections(True, ruled, 1e-6)
    mk.CheckCompatibility(True)
    if not ruled:
        mk.SetMaxDegree(8)
    named, wires = [], []
    for s in secs:
        if s["point"] is not None:
            from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
            mk.AddVertex(BRepBuilderAPI_MakeVertex(s["point"]).Vertex())
            continue
        loop, up = s["loops"][k]
        made: list = []
        w = O.make_wire(s["fr"], loop, False, [], made)
        mk.AddWire(w)
        wires.append(w)
        named = named or [(eid, e, up) for eid, e in made]
    mk.Build()
    if not mk.IsDone():
        raise ValueError("OCCT no ha podido hacer la transición entre estos perfiles")
    b = O.Body(mk.Shape())
    role = "side" if not k else "inner"
    ends = [f"{fid}/start", f"{fid}/end"] if not k else [f"{fid}/{role}/start", f"{fid}/{role}/end"]
    for sh, name in ((mk.FirstShape(), ends[0]), (mk.LastShape(), ends[1])):
        if not sh.IsNull() and sh.ShapeType() == O.FACE:
            b.tag(TopoDS.Face(sh), [name])
    left = [(f, i) for i, (f, ns) in enumerate(b.faces()) if not ns]
    first = secs[0] if secs[0]["point"] is None else secs[1]
    spots = _along(first, k)
    seen: dict[str, int] = {}
    rows = []
    for f, i in left:                                          # cada cara lateral, por la arista del primer perfil de la que sale
        best = min(((_far(f, p), eid) for eid, p in spots), default=(math.inf, ""))
        rows.append((best[1], best[0], _turn(first["fr"], first["at"], b.area(i)[1]), f))
    for eid, _h, _a, f in sorted(rows, key=lambda x: x[:3]):       # si salen varias, primero la más cercana al primer perfil
        seen[eid] = seen.get(eid, 0) + 1
        name = f"{fid}/{role}/{eid}" + (f"#{seen[eid]}" if sum(r[0] == eid for r in rows) > 1 else "")
        b.tag(f, [name])
        up = next((u for i, _e, u in named if i == eid), {})
        kin.add(name, [f"{fid}/{role}/{q}" for q in up.get(eid, ())])
    return O._turned(b) if b.volume() < 0 else b


def _along(s: dict, k: int) -> list:
    """Un punto de cada arista del contorno, hacia su mitad."""
    made: list = []
    O.make_wire(s["fr"], s["loops"][k][0], False, [], made)
    out = []
    for eid, e in made:
        c = O.BRepAdaptor_Curve(e)
        out.append((eid, c.Value(0.45 * c.FirstParameter() + 0.55 * c.LastParameter())))
    return out


def _far(face, p) -> float:
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    return round(O.BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(p).Vertex(), face).Value(), 6)


def _turn(fr: O.Frame, at, p) -> float:
    v = [a - b for a, b in zip(p, at)]
    return round(math.atan2(sum(a * b for a, b in zip(v, fr.y)), sum(a * b for a, b in zip(v, fr.x))) % (2 * math.pi), 6)


def op_loft(st: O.State, s: dict) -> None:
    n = len(s["sections"])
    secs = [_section(st, x, i, i in (1, n)) for i, x in enumerate(s["sections"], 1)]
    if all(x["point"] is not None for x in secs):
        raise ValueError("Hace falta al menos un perfil cerrado")
    _in_order(secs)
    holes = {len(x["loops"]) for x in secs if x["point"] is None}
    if len(holes) > 1:
        raise ValueError("Unos perfiles tienen hueco y otros no: para que el hueco pase entero, ponlo en todos")
    if holes == {2} and any(x["point"] is not None for x in secs):
        raise ValueError("Un perfil con hueco no puede acabar en un punto")
    b = _skin(s["id"], secs, 0, s["ruled"], st.kin)
    if not O.valid(b.shape) or b.volume() < 1e-9:
        raise ValueError("La transición se retuerce sobre sí misma: acerca los perfiles o añade uno en medio")
    if holes == {2}:
        inn = _skin(s["id"], secs, 1, s["ruled"], st.kin)
        mk = O.BRepAlgoAPI_Cut(b.shape, inn.shape)
        if not mk.IsDone():
            raise ValueError("OCCT no ha podido hacer el hueco de la transición")
        new = O.Body(mk.Shape())
        for body, keep in ((b, lambda x: True), (inn, lambda x: not x.endswith(("/inner/start", "/inner/end")))):
            for f, ns in body.faces():
                for g in O.items(mk.Modified(f)) or [f]:
                    new.tag(g, [x for x in ns if keep(x)])
        if abs(new.volume() - (b.volume() - inn.volume())) > 1e-6 * b.volume():
            raise ValueError("El hueco se sale de la pieza en algún sitio de la transición: haz más pequeño el de dentro")
        b = new
    st.body = O._join(st, b, s["op"], s["id"])

"""La transición entre perfiles (`forms.doc`, operación `loft`). Solo en el proceso de OCCT."""
from __future__ import annotations

import math

from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeVertex, BRepBuilderAPI_MakeWire
from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
from OCP.GCPnts import GCPnts_AbscissaPoint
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


class Rim:
    """Un contorno recorrido por su largo (0..1), siempre en el mismo sentido que los demás."""

    def __init__(self, s: dict, k: int, back: bool):
        made: list = []
        O.make_wire(s["fr"], s["loops"][k][0], False, [], made)
        self.back, self.parts, at = back, [], 0.0
        for _, e in reversed(made) if back else made:
            c = BRepAdaptor_Curve(e)
            t0, t1 = c.FirstParameter(), c.LastParameter()
            flip = (e.Orientation() == O.TopAbs_Orientation.TopAbs_REVERSED) != back
            size = GCPnts_AbscissaPoint.Length_s(c, t0, t1)
            self.parts.append((e, c, t0, t1, flip, at, size))
            at += size
        self.whole = at
        self.corners = [p[5] / at for p in self.parts]
        self.mid = s["at"]
        self.round = len(self.parts) == 1 and self.parts[0][1].IsPeriodic()      # no tiene costura: se puede partir por donde sea

    def _spot(self, w: float):
        """(tramo, parámetro) a esa parte del contorno."""
        x = (w % 1.0) * self.whole
        e, c, t0, t1, flip, at, size = next((p for p in reversed(self.parts) if p[5] <= x + 1e-9))
        x = min(max(x - at, 0.0), size)
        return c, GCPnts_AbscissaPoint(c, -x if flip else x, t1 if flip else t0).Parameter()

    def point(self, w: float):
        c, t = self._spot(w)
        return O._xyz(c.Value(t))

    def aim(self, w: float):
        v = [a - b for a, b in zip(self.point(w), self.mid)]
        m = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / m for x in v]

    def facing(self, way) -> float:
        """Dónde mira igual que `way`; una esquina, si la hay cerca."""
        like = lambda w: sum(a * b for a, b in zip(self.aim(w), way))  # noqa: E731
        near = max(self.corners, key=lambda w: (round(like(w), 9), -w))
        if len(self.corners) > 1 and like(near) > math.cos(math.radians(30)):
            return near
        w, step = max((i / 180 for i in range(180)), key=like), 1 / 360
        while step > 1e-9:
            w = max((w - step, w, w + step), key=like)
            step /= 2
        return w % 1.0

    def wire(self, start: float, cuts: list):
        """El contorno desde `start`, partido en `cuts` (lo recorrido desde ahí)."""
        w = BRepBuilderAPI_MakeWire()
        for a, b in zip(cuts, [*cuts[1:], 1.0]):
            m = (start + (a + b) / 2) % 1.0 * self.whole       # el tramo del que sale, por su mitad: en las puntas hay dos
            e, c, t0, t1, flip, at, size = next(p for p in reversed(self.parts) if p[5] <= m)
            half = (b - a) / 2 * self.whole
            ts = [GCPnts_AbscissaPoint(c, -x if flip else x, t1 if flip else t0).Parameter() for x in ((m - half, m + half) if self.round else (max(0.0, m - half - at), min(size, m + half - at)))]
            g = BRep_Tool.Curve_s(e, 0.0, 1.0)
            ed = BRepBuilderAPI_MakeEdge(g, min(ts), max(ts)).Edge()
            w.Add(TopoDS.Edge(ed.Reversed()) if flip else ed)
        if not w.IsDone():
            raise ValueError("OCCT no ha podido repartir los puntos de un perfil")
        return w.Wire()


def _starts(secs: list[dict]) -> tuple[list, list]:
    """De cada perfil, su contorno y por dónde empieza para que la pieza salga recta: cada uno mira hacia donde el anterior."""
    rims, at, way = [], [], None
    for i, s in enumerate(secs):
        if s["point"] is not None:
            rims.append(None)
            at.append(None)
            continue
        a, b = (secs[i], secs[i + 1]) if i + 1 < len(secs) else (secs[i - 1], secs[i])
        go = sum(n * (q - p) for n, p, q in zip(s["fr"].n, a["at"], b["at"]))
        r = Rim(s, 0, go < 0)
        w = 0.0 if way is None else r.facing(way)
        way = r.aim(w)
        rims.append(r)
        at.append(w)
    return rims, at


def _turned_skin(secs: list[dict], k: int, mk) -> list:
    """Las secciones puestas en `mk` con los puntos de salida que se han pedido. Todas se parten en los mismos sitios."""
    rims, at = _starts(secs)
    if k:
        way = next(r.aim(w) for r, w in zip(rims, at) if r)
        new = [r and Rim(s, k, r.back) for s, r in zip(secs, rims)]
        rims, at = new, []
        for r in rims:
            at.append(None if r is None else r.facing(way))
            way = way if r is None else r.aim(at[-1])
    at = [None if r is None else (w + s.get("turn", 0.0) / 360) % 1.0 for s, r, w in zip(secs, rims, at)]
    cuts = [0.0]
    for r, w in zip(rims, at):
        for c in r.corners if r and not r.round else ():
            x = (c - w) % 1.0
            if min(abs(x - y) for y in (*cuts, 1.0)) > 1e-6:
                cuts.append(x)
    if len(cuts) == 1:
        cuts.append(0.5)
    cuts.sort()
    for s, r, w in zip(secs, rims, at):
        if r is None:
            mk.AddVertex(BRepBuilderAPI_MakeVertex(s["point"]).Vertex())
        else:
            mk.AddWire(r.wire(w, cuts))
    return [r and list(r.point(w)) for r, w in zip(rims, at)]


def _skin(fid: str, secs: list[dict], k: int, ruled: bool, kin: O.Kin) -> O.Body:
    """El cuerpo entre los contornos `k` de cada perfil (0 = el de fuera, 1 = el hueco)."""
    mk = BRepOffsetAPI_ThruSections(True, ruled, 1e-6)
    own = any(s.get("turn") for s in secs)
    mk.CheckCompatibility(not own)
    if own:
        _turned_skin(secs, k, mk)
    if not ruled:
        mk.SetMaxDegree(8)
    named = []
    for s in secs:
        if s["point"] is not None:
            if not own:
                mk.AddVertex(BRepBuilderAPI_MakeVertex(s["point"]).Vertex())
            continue
        loop, up = s["loops"][k]
        made: list = []
        w = O.make_wire(s["fr"], loop, False, [], made)
        if not own:
            mk.AddWire(w)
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
    for x, y in zip(secs, s["sections"]):
        x["turn"] = y.get("turn", 0.0)
    rims, at = _starts(secs)
    st.starts[s["id"]] = [r and list(r.point(w + x["turn"] / 360)) for r, w, x in zip(rims, at, secs)]
    turns = [x["turn"] for x, r in zip(secs, rims) if r]
    if any(abs(math.remainder(b - a, 360)) > 10 for a, b in zip(turns, turns[1:])):
        st.notes.append("Los puntos de salida de los perfiles no se miran: la transición se retuerce")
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

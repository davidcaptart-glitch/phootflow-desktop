"""Los trozos, las placas y los cordones de una pieza soldada, dentro del proceso del motor (lo pide `forms.weld.steps`)."""
from __future__ import annotations

import collections
import json
import math

from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse, BRepAlgoAPI_Section
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.ShapeAnalysis import ShapeAnalysis_Surface

from . import occt_ops as O

TOUCH = 1e-4                                       # mm: más lejos que esto, no se tocan
_MADE: collections.OrderedDict[str, tuple] = collections.OrderedDict()       # un trozo que no cambia no se rehace al tocar otro
_SEAMS: collections.OrderedDict[tuple, tuple] = collections.OrderedDict()


def _keep(d: collections.OrderedDict, k, v):
    d[k] = v
    d.move_to_end(k)
    while len(d) > 1500:
        d.popitem(last=False)
    return v


def _solid(b: O.Body) -> O.Body:
    """El trozo de más volumen, con sus nombres: al copiar la forma de otro puede quedar una punta al otro lado."""
    ss = O.subshapes(b.shape, O.SOLID)
    if not ss:
        raise ValueError("No queda nada del trozo")
    s = max(ss, key=O.volume)
    n = O.Body(s)
    for f, ns in b.faces():
        n.tag(f, ns)
    return n


def _cut(b: O.Body, tool: O.Body) -> O.Body:
    mk = BRepAlgoAPI_Cut(b.shape, tool.shape)
    if not mk.IsDone():
        raise ValueError("OCCT no ha podido cortar la punta")
    return _solid(O.carry(b, mk, mk.Shape(), (tool,)))


def _half(o, n, size: float, name: str) -> O.Body:
    """Un bloque grande que empieza en ese plano y va hacia `n`."""
    x = (1, 0, 0) if abs(n[0]) < 0.9 else (0, 1, 0)
    k = sum(a * b for a, b in zip(x, n))
    x = [a - k * b for a, b in zip(x, n)]
    m = math.hypot(*x)
    fr = O.Frame(tuple(o), tuple(a / m for a in x), tuple(n))
    q = [(-size, -size), (size, -size), (size, size), (-size, size)]
    loop = [{"id": f"e{i}", "fwd": True, "kind": "line", "a": q[i], "b": q[(i + 1) % 4]} for i in range(4)]
    face, _ = O.region_face(fr, {"loops": [loop]}, {"outer": 0, "holes": []})
    mk = O.BRepPrimAPI_MakePrism(face, fr.vec(size))
    b = O.Body(mk.Shape())
    b.tag(mk.FirstShape(), [name])
    return b


def _frame(f: dict) -> O.Frame:
    return O.Frame(*(tuple(f[k]) for k in "oxn"))


def _leg(i: str, name: str, s: dict, g: dict, kin: O.Kin) -> O.Body:
    """Un tramo recto con sus puntas cortadas. `name` = cómo se llaman sus caras; las de los cortes llevan siempre el del trozo."""
    fr = _frame(g["frame"])
    face, made = O.region_face(fr, {"loops": s["loops"]}, s["regions"][0])
    b = O.prism(name, face, made, fr.vec(g["length"]), kin, {})
    size = 4 * O._reach(b.shape)
    for c in g["cuts"]:
        b = _cut(b, _half(c["o"], c["n"], size, f"{i}/{c['k']}"))
    for c in g["copes"]:
        f2 = _frame(c["frame"])
        far = O.Frame(tuple(p + n * c["h"][0] for p, n in zip(f2.o, f2.n)), f2.x, f2.n)
        face, made = O.region_face(far, {"loops": c["loops"]}, c["regions"][0])
        b = _cut(b, O.prism(f"{i}/{c['k']}", face, made, far.vec(c["h"][1] - c["h"][0]), kin, {}))
    return b


def _bent(i: str, s: dict, kin: O.Kin) -> O.Body:
    """Un tubo doblado (`forms.weld_bend`): cada recto se corta por separado, para que el corte de una punta no toque la otra, y se une a sus curvas."""
    parts = [_leg(i, f"{i}~{g['k']}" if g["k"] else i, s, g, kin) for g in s["legs"]]
    for k, t in enumerate(s["turns"]):
        fr = _frame(t["frame"])
        face, made = O.region_face(fr, {"loops": s["loops"]}, s["regions"][0])
        b = O._swept(f"{i}~c{k}", O.BRepPrimAPI_MakeRevol(face, O.gp_Ax1(O.gp_Pnt(*t["c"]), O.gp_Dir(*t["axis"])), t["angle"]), made, kin, {})
        parts.append(O._turned(b) if O.volume(b.shape) < 0 else b)
    want, out = sum(O.volume(p.shape) for p in parts), parts[0]
    rest = parts[1:]
    while rest:                                                # cada una con la que ya toca
        n = next((n for n, p in enumerate(rest) if BRepExtrema_DistShapeShape(out.shape, p.shape).Value() < TOUCH), None)
        if n is None:
            raise ValueError("OCCT no ha podido unir las curvas del tubo")
        p = rest.pop(n)
        mk = BRepAlgoAPI_Fuse(out.shape, p.shape)
        if not mk.IsDone():
            raise ValueError("OCCT no ha podido unir las curvas del tubo")
        out = O.carry(out, mk, mk.Shape(), (p,))
    if len(O.subshapes(out.shape, O.SOLID)) != 1 or abs(O.volume(out.shape) - want) > 1e-6 * want:
        raise ValueError("El tubo doblado se cruza consigo mismo")
    return _solid(out)


def op_bar(st: O.State, s: dict) -> None:
    """Un trozo (la sección a lo largo de su eje, con sus puntas cortadas) o una placa; `steps` = una pieza de chapa puesta en su sitio."""
    key, i = json.dumps(s, sort_keys=True), s["id"]
    got = _MADE.get(key)
    if got is None:
        kin = O.Kin()
        if s.get("steps"):
            sub, failed, _ = O.run(s["steps"])
            if failed:
                raise ValueError(failed[-1]["message"])
            fr, tr = _frame(s["frame"]), O.gp_Trsf()
            tr.SetValues(*(c for k in range(3) for c in (fr.x[k], fr.y[k], fr.n[k], fr.o[k])))
            one = O.State.of(sub.body, kin)
            kin.up = dict(sub.kin.up)
            b = O._moved(one, sub.body, tr, i + "/")
            kin.up = {k: v for k, v in kin.up.items() if k.startswith(i + "/")}
        else:
            b = _bent(i, s, kin) if s.get("turns") else _leg(i, i, s, s, kin)
        got = b, kin.up
    _keep(_MADE, key, got)
    st.kin.up.update(got[1])
    st.focus, st.body = i, got[0]
    st.home[i] = i
    for name in {n.split("/")[0] for _, ns in got[0].faces() for n in ns if n.startswith(i + "~")}:
        st.home[name] = i                                      # las partes de un tubo doblado son de su trozo


# ------------------------------------------------------------------------------------------------- por dónde va el cordón
def _box(shape, pad: float = TOUCH):
    b = O.Bnd_Box()
    O.BRepBndLib.Add_s(shape, b)
    b.Enlarge(pad)
    return b


def _normal(face, p) -> tuple | None:
    """Hacia dónde mira la cara en ese punto; None si no lo toca."""
    d = BRepExtrema_DistShapeShape(O.BRepBuilderAPI_MakeVertex(p).Vertex(), face)
    if not d.IsDone() or d.Value() > TOUCH:
        return None
    srf = O.BRep_Tool.Surface_s(face)
    uv = ShapeAnalysis_Surface(srf).ValueOfUV(p, 1e-6)
    q, u, v = O.gp_Pnt(), O.gp_Vec(), O.gp_Vec()
    srf.D1(uv.X(), uv.Y(), q, u, v)
    n = u.Crossed(v)
    if n.Magnitude() < 1e-12:
        return None
    n.Normalize()
    k = -1.0 if face.Orientation() == O.REVERSED else 1.0
    return tuple(k * c for c in O._xyz(n))


def _dot(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


def seams(a: O.Body, b: O.Body, inner: frozenset, others: list) -> list[dict]:
    """Los bordes de donde se tocan dos cuerpos y se puede llegar con la pistola: [{kind, line, side}]. Ni los de dentro de un tubo (`inner`) ni
    los que tapa otro cuerpo. `butt` = las dos caras quedan a ras; `fillet` = hacen rincón."""
    mk = BRepAlgoAPI_Section(a.shape, b.shape, False)
    mk.ComputePCurveOn1(False)
    mk.Approximation(False)
    mk.Build()
    if not mk.IsDone():
        raise ValueError("OCCT no ha podido buscar dónde se tocan")
    fa = [(f, n, _box(f)) for f, n in a.faces()]
    fb = [(f, n, _box(f)) for f, n in b.faces()]
    out, seen = [], []
    for e in O.subshapes(mk.Shape(), O.EDGE):
        e = O.TopoDS.Edge(e)
        c = O.BRepAdaptor_Curve(e)
        t0, t1 = c.FirstParameter(), c.LastParameter()
        p = c.Value(0.47 * t0 + 0.53 * t1)
        if O.BRep_Tool.Degenerated_s(e) or any(p.Distance(q) < TOUCH for q in seen):
            continue
        seen.append(p)
        na, nb = ([(n, k) for f, k, bx in fs if not bx.IsOut(p) and (n := _normal(f, p))] for fs in (fa, fb))
        pair = next(((x, y) for x in na for y in nb if _dot(x[0], y[0]) < -1 + 1e-6), None)
        if pair is None:                                       # se cruzan o se rozan en una línea: no apoyan
            continue
        ea, eb = [x for x in na if x is not pair[0] and _dot(x[0], pair[0][0]) < 1 - 1e-6], [y for y in nb if y is not pair[1] and _dot(y[0], pair[1][0]) < 1 - 1e-6]
        if any(k & inner for _, k in (*ea, *eb)) or not (ea or eb):
            continue
        if ea and eb:                                          # las dos acaban ahí: rincón si se miran, a tope si van a ras o hacen esquina por fuera
            kind = "fillet" if _dot(ea[0][0], pair[0][0]) > 0.1 else "butt"
            ways = [ea[0][0], eb[0][0]]
        else:
            kind, ways = "fillet", [(ea or eb)[0][0], pair[1][0] if ea else pair[0][0]]

        def free(t) -> bool:
            q = c.Value(t)
            q = O.gp_Pnt(*(q.Coord(i + 1) + 0.05 * sum(w[i] for w in ways) for i in range(3)))
            return not any(not bx.IsOut(q) and O.BRepClass3d_SolidClassifier(o.shape, q, 1e-7).State() == O.TopAbs_State.TopAbs_IN for o, bx in others)
        for u0, u1 in _runs(free, t0, t1, O.GCPnts_AbscissaPoint.Length_s(c) if others else 0.0):
            if c.GetType() == O.CT.GeomAbs_Line:
                line = [O._xyz(c.Value(u0)), O._xyz(c.Value(u1))]
            else:
                g = O.GCPnts_QuasiUniformDeflection(c, 0.05, u0, u1)
                line = [O._xyz(g.Value(i)) for i in range(1, g.NbPoints() + 1)]
            out.append({"kind": kind, "line": line, "side": [round(x, 6) for x in ways[0]]})
    return _chains(out)


def _runs(free, t0: float, t1: float, long: float) -> list[tuple[float, float]]:
    """Los tramos de una arista a los que se llega: mira cada 2 mm y afina donde cambia."""
    if not long:
        return [(t0, t1)]
    n = min(400, max(3, math.ceil(long / 2)))
    ts = [t0 + (t1 - t0) * (i + 0.5) / n for i in range(n)]
    ok, out, at = [free(t) for t in ts], [], None

    def edge(a, b, want):
        for _ in range(20):
            m = (a + b) / 2
            a, b = (m, b) if free(m) != want else (a, m)
        return (a + b) / 2
    for i, x in enumerate(ok):
        if x and at is None:
            at = t0 if not i else edge(ts[i - 1], ts[i], True)
        if at is not None and (not x or i == n - 1):
            end = t1 if x else edge(ts[i - 1], ts[i], False)
            if (end - at) / (t1 - t0) * long > 0.05:
                out.append((at, end))
            at = None
    return out


def _chains(rows: list[dict]) -> list[dict]:
    """Une los tramos seguidos: los que van en línea recta y los que doblan por un redondeo; no las esquinas vivas."""
    rows = [dict(r) for r in rows]
    done = False
    while not done:
        done = True
        for i, r in enumerate(rows):
            for j in range(i + 1, len(rows)):
                s = rows[j]
                if r["kind"] != s["kind"]:
                    continue
                for x in (r["line"], r["line"][::-1]):
                    for y in (s["line"], s["line"][::-1]):
                        if math.dist(x[-1], y[0]) < 1e-4 and math.dist(x[0], y[-1]) > 1e-4:
                            u, v = ([(q - p) / math.dist(k, m) for p, q in zip(k, m)] for k, m in ((x[-2], x[-1]), (y[0], y[1])))
                            if _dot(u, v) > 0.95:
                                rows[i] = {**r, "line": [*x, *y[1:]]}
                                del rows[j]
                                done = False
                                break
                    if not done:
                        break
                if not done:
                    break
            if not done:
                break
    return rows


def _between(st: O.State, i: str, j: str, inner) -> list[dict]:
    a, b = st.bodies.get(i), st.bodies.get(j)
    if a is None or b is None:
        raise O.Lost("Una de las dos cosas que une ya no está")
    box = _box(a.shape, 1.0)
    near = [(o, _box(o.shape)) for k, o in st.bodies.items() if k not in (i, j) and not box.IsOut(_box(o.shape))]
    key = (id(a), id(b), tuple(sorted(id(o) for o, _ in near)), tuple(sorted(inner)))
    got = _SEAMS.get(key)
    if got is None:
        got = seams(a, b, frozenset(inner), near), (a, b, near)                # guarda también los cuerpos: su `id` no se reutiliza
    return _keep(_SEAMS, key, got)[0]


def op_seam(st: O.State, s: dict) -> None:
    """Dónde va un cordón; no cambia ningún cuerpo."""
    rows = _between(st, s["a"], s["b"], s["inner"])
    mine = [r for r in rows if r["kind"] == s["kind"]]
    if not mine:
        if rows:
            raise ValueError("Ahí las dos caras quedan a ras: el cordón va a tope" if s["kind"] == "fillet" else
                             "Ahí hacen rincón: el cordón va en ángulo")
        d = BRepExtrema_DistShapeShape(st.bodies[s["a"]].shape, st.bodies[s["b"]].shape)
        if d.IsDone() and d.Value() > TOUCH:
            e = ValueError(f"No se tocan: hay {f'{d.Value():.2f}'.rstrip('0').rstrip('.').replace('.', ',')} mm entre los dos")
            e.where = O._xyz(d.PointOnShape1(1))
            e.code = "gap"
            raise e
        raise ValueError("Se tocan, pero ahí no se llega a soldar")
    if not s["both"] and s["kind"] == "fillet":                # por un lado: el primero y los que miran como él
        k = mine[0]["side"]
        mine = [r for r in mine if _dot(r["side"], k) > 0.7]
    st.seams[s["id"]] = [r["line"] for r in mine]


def touching(st: O.State, inner: dict) -> list[dict]:
    """Todo lo que se toca y se puede soldar: [{a, b, kinds: {tipo: mm}, lines: {tipo: [líneas]}}]."""
    ids, out = list(st.bodies), []
    boxes = {k: _box(st.bodies[k].shape) for k in ids}
    for n, i in enumerate(ids):
        for j in ids[n + 1:]:
            if boxes[i].IsOut(boxes[j]):
                continue
            kinds: dict[str, float] = {}
            lines: dict[str, list] = {}
            for r in _between(st, i, j, [*inner.get(i, ()), *inner.get(j, ())]):
                kinds[r["kind"]] = kinds.get(r["kind"], 0.0) + sum(math.dist(p, q) for p, q in zip(r["line"], r["line"][1:]))
                lines.setdefault(r["kind"], []).append(r["line"])
            if kinds:
                out.append({"a": i, "b": j, "kinds": kinds, "lines": lines})
    return out


def op_skim(st: O.State, s: dict) -> None:
    """Refrenta: deja lisa, `distance` mm más adentro, toda la cara de ese lado del conjunto."""
    b = st.bodies[st.focus]
    fr = O.face_frame(b.map.FindKey(O.find_faces(b, st.kin, s["face"])[0] + 1))
    far, hit = 0.0, False
    for x in st.bodies.values():
        far = max(far, -min(0.0, _low(x.shape, fr)))
    if far > 1e-3:
        raise ValueError("Solo se refrenta una cara de fuera: detrás de esta hay más pieza")
    size = 4 * max(O._reach(x.shape) + math.dist(O._xyz(_center(x.shape)), fr.o) for x in st.bodies.values())
    tool = _half([p - n * s["distance"] for p, n in zip(fr.o, fr.n)], fr.n, size, f"{s['id']}/skim")
    for k, x in list(st.bodies.items()):
        if _low(x.shape, fr) < s["distance"] - 1e-9:
            st.focus = k
            st.body = O._join(st, tool, "cut")
            hit = True
    if not hit:
        raise ValueError("Este corte no toca la pieza")


def _center(shape):
    b = _box(shape, 0)
    lo, hi = b.CornerMin(), b.CornerMax()
    return O.gp_Pnt(*((lo.Coord(i) + hi.Coord(i)) / 2 for i in (1, 2, 3)))


def _low(shape, fr: O.Frame) -> float:
    """A qué profundidad empieza un cuerpo visto desde esa cara (negativo = sobresale)."""
    b = O.Bnd_Box()
    O.BRepBndLib.AddOptimal_s(shape, b, False, False)
    lo, hi = O._xyz(b.CornerMin()), O._xyz(b.CornerMax())
    return min(sum((fr.o[k] - c[k]) * fr.n[k] for k in range(3)) for c in ((x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])))


O.APPLY.update(bar=op_bar, seam=op_seam, skim=op_skim)

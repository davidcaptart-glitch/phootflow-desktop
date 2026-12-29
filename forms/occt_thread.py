"""La rosca por fuera de un cilindro y su tapa (`forms.bolt`). Solo en el proceso de OCCT.

La operación deja el cilindro a su diámetro, con la punta en chaflán, y apunta la rosca (`State.marks`, con `out`); la hélice se hace al final, como la de los
agujeros (`occt_ops.helix`): lo que venga después se calcula con el cilindro liso.
"""
from __future__ import annotations

import math

from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeRevol
from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt
from OCP.TopoDS import TopoDS

from . import bolt as BO
from . import occt_ops as O
from .holes import num

SKIN = 0.05                                                    # mm: para que ninguna cara de un corte coincida con la pared


def _dot(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


def _along(p, v, k: float) -> tuple:
    return tuple(a + k * b for a, b in zip(p, v))


def _side(n) -> tuple:
    """Una dirección a escuadra con `n`: la misma que usa la hélice."""
    e = (1.0, 0.0, 0.0) if abs(n[0]) < 0.9 else (0.0, 1.0, 0.0)
    v = _along(e, n, -_dot(e, n))
    return tuple(c / math.hypot(*v) for c in v)


def turned(fid: str, kin, at, n, pts: list) -> O.Body:
    """El sólido que deja un contorno [(nombre, radio, altura)…] al dar la vuelta a un eje."""
    x = _side(n)
    fr = O.Frame(at, x, (x[1] * n[2] - x[2] * n[1], x[2] * n[0] - x[0] * n[2], x[0] * n[1] - x[1] * n[0]))
    es = [{"id": k, "fwd": True, "kind": "line", "a": (r, z), "b": pts[(i + 1) % len(pts)][1:]} for i, (k, r, z) in enumerate(pts)]
    face, made = O.region_face(fr, {"loops": [es]}, {"outer": 0, "holes": []})
    b = O._swept(fid, BRepPrimAPI_MakeRevol(face, gp_Ax1(gp_Pnt(*at), gp_Dir(*n))), [(k, e) for k, e in made if k], kin, {}, True)
    if b.volume() < 0:
        b = O._turned(b)
    for f, ns in b.faces():
        if not ns:
            b.tag(f, [f"{fid}/turn"])
    return b


def _shaft(st: O.State, s: dict) -> tuple:
    """(punto de la punta, hacia dónde, radio, largo) del cilindro elegido."""
    b = st.body
    fs = [TopoDS.Face(b.map.FindKey(i + 1)) for i in O.find_faces(b, st.kin, s["face"])]
    cy = O.surface(fs[0])
    if cy.GetType() != O.ST.GeomAbs_Cylinder:
        raise ValueError("Una rosca por fuera va en un cilindro: toca su pared")
    cy = cy.Cylinder()
    o, u, R = O._xyz(cy.Axis().Location()), O._xyz(cy.Axis().Direction()), cy.Radius()
    hs = []
    for f in fs:
        for e in O.subshapes(f, O.EDGE):
            c = O.BRepAdaptor_Curve(TopoDS.Edge(e))
            hs += [_dot([a - k for a, k in zip(O._xyz(c.Value(t)), o)], u) for t in (c.FirstParameter(), (c.FirstParameter() + c.LastParameter()) / 2, c.LastParameter())]
    lo, hi = min(hs), max(hs)
    look = O.BRepClass3d_SolidClassifier(b.shape)

    def solid(h, r) -> bool:                                   # en cuatro sitios: puede haber algo a un lado
        x = _side(u)
        y = (u[1] * x[2] - u[2] * x[1], u[2] * x[0] - u[0] * x[2], u[0] * x[1] - u[1] * x[0])
        n = 0
        for k in range(4):
            a = 0.4 + k * math.pi / 2
            look.Perform(gp_Pnt(*_along(_along(_along(o, u, h), x, r * math.cos(a)), y, r * math.sin(a))), 1e-7)
            n += look.State() == O.TopAbs_State.TopAbs_IN
        return n >= 2
    mid = (lo + hi) / 2
    if solid(mid, R + 0.01) or not solid(mid, R - 0.01):
        raise ValueError("Esa pared es de un agujero: su rosca se elige en la tarjeta del agujero")
    free = [k for k, h in ((1, hi), (-1, lo)) if not solid(h + k * 0.02, R - 0.01)]
    if not free:
        raise ValueError("El cilindro no tiene ninguna punta libre por donde entre la tuerca")
    if len(free) == 2:                                         # las dos: la de arriba (o la de delante, o la de la derecha)
        v = u if (round(u[2], 9), round(-u[1], 9), round(u[0], 9)) > (0, 0, 0) else tuple(-c for c in u)
        free = [1 if v == u else -1]
        if s["other"]:
            free = [-free[0]]
    k = free[0]
    return _along(o, u, hi if k > 0 else lo), tuple(k * c for c in u), R, hi - lo


def op_thread(st: O.State, s: dict) -> None:
    if st.body is None:
        raise ValueError("No hay ningún cilindro donde poner la rosca")
    tip, n, R, high = _shaft(st, s)
    t, L = s["thread"], s["length"] or high
    r, low, lead = t["major"] / 2, t["minor"] / 2, min(s["lead"], L / 2)
    if R < s["d"] / 2 - 1e-6:
        raise ValueError(f"El cilindro mide Ø {num(2 * R)} y {s['label']} necesita Ø {num(s['d'])}: hazlo más ancho o elige una rosca menor")
    if L > high + 1e-6:
        raise ValueError(f"El cilindro mide {num(high)} mm de largo: la rosca no puede medir {num(L)}")
    if L < 2 * t["pitch"]:
        raise ValueError(f"Con {num(L)} mm no salen ni dos vueltas (el paso es {num(t['pitch'])}): hazla más larga o de paso más fino")
    ray, x = O.IntCurvesFace_ShapeIntersector(), _side(n)
    ray.Load(st.body.shape, 1e-6)
    y = (n[1] * x[2] - n[2] * x[1], n[2] * x[0] - n[0] * x[2], n[0] * x[1] - n[1] * x[0])
    walls = []
    for h in (0.25 * L, 0.75 * L):                             # lo que hay de pared, si es hueco
        for a in (0.3, 1.9, 3.5, 5.1):
            v = tuple(math.cos(a) * p + math.sin(a) * q for p, q in zip(x, y))
            ray.Perform(O.gp_Lin(gp_Pnt(*_along(_along(tip, n, -h), v, R)), gp_Dir(*(-c for c in v))), 1e-4, 2 * R)
            walls.append(min((ray.WParameter(j) for j in range(1, ray.NbPnt() + 1)), default=2 * R))
    left = sorted(walls)[1] - (R - low)                        # uno puede caer en un taladro
    if left < BO.LEAST_WALL:
        raise ValueError(f"La pared mide {num(sorted(walls)[1])} mm y la rosca entra {num(R - low)}: tiene que quedar al menos {num(BO.LEAST_WALL)} mm detrás. "
                         "Hazla más gruesa o elige un paso más fino")
    fid, base, far = s["id"], _along(tip, n, -L), R + SKIN
    up = L + (R - r + lead) + SKIN
    if R - r > 1e-6:
        pts = [("wall", r, 0.0), ("lead", r, L - lead), ("", r - lead, L), ("", r - lead, up), ("", far, up), ("foot", far, 0.0)]
    else:
        pts = [("lead", r, L - lead), ("", r - lead, L), ("", r - lead, up), ("", far, up), ("foot", far, L - lead)]
    st.body = O._join(st, turned(fid, st.kin, base, n, pts), "cut", fid)
    st.marks += [{"feature": fid, "label": s["label"], "make": s["make"], "left": s["left"], "want": s["left"], "major": t["major"], "pitch": t["pitch"], "r": r, "at": base,
                  "n": n, "from": 0.0, "to": L, "run": 0.0, "wall": f"{fid}/side/wall", "thread": t, "through": True, "out": True, "lead": lead}]


def groove(st: O.State, m: dict, spin: float = 0.0) -> tuple[O.Body, O.Body, float]:
    """Como `occt_ops._groove`, por fuera: (lo que se corta alrededor, una piel que evita cortar justo por la pared, lo que se quita)."""
    t, L, (lo, hi), ax = m["thread"], m["to"], m["seen"], O._thread_place(m, 0.0, spin)
    r = t["major"] / 2
    lo, hi = max(lo, 0.0), min(hi, L)
    nut = O.BRepAlgoAPI_Cut(BRepPrimAPI_MakeCylinder(ax.Ax2(), r + 2 * SKIN, L).Shape(), O._thread_at(m, 0.0, L, spin))
    if not nut.IsDone():
        raise ValueError("OCCT no ha podido hacer la hélice de la rosca")
    b = O.Body(nut.Shape())
    for f, _ in b.faces():
        b.tag(f, [m["wall"]])
    low = O._thread_place(m, lo, spin).Ax2()
    skin = O.BRepAlgoAPI_Cut(BRepPrimAPI_MakeCylinder(low, r + SKIN, hi - lo).Shape(), BRepPrimAPI_MakeCylinder(low, r, hi - lo).Shape())
    return b, O.Body(skin.Shape()), BO.taken(t, L, m["lead"], True)


def op_cap(st: O.State, s: dict) -> None:
    """La tapa, enroscada del todo: su techo apoya en la punta."""
    mine = [m for ms in st.threads.values() for m in ms if m["feature"] == s["to"] and m.get("out")]
    if not mine:
        raise O.Lost("La rosca de esta tapa ya no está")
    m, t, fid = mine[-1], s["thread"], s["id"]
    n, L, low, big = m["n"], m["to"], t["minor"] / 2, t["major"] / 2
    out, foot, lead = big + s["wall"], max(s["gap"], 0.1), big - low
    if L < 2 * t["pitch"]:
        raise ValueError("La rosca es demasiado corta para una tapa")
    c = min(1.0, s["wall"] / 2, s["top"] / 2)
    pts = [("roof", 0.0, L), ("axis", 0.0, L + s["top"]), ("top", 0.0, L + s["top"]), ("edge", out - c, L + s["top"]), ("side", out, L + s["top"] - c), ("mouth", out, foot),
           ("lead", big, foot), ("wall", low, foot + lead), ("roof", low, L)]
    pts = [("", 0.0, L), *pts[2:]]                             # del eje, hacia arriba y por fuera
    b = turned(fid, st.kin, m["at"], n, pts)
    if s["ribs"]:
        x, k = _side(n), min(1.0, s["wall"] / 3)
        y = (n[1] * x[2] - n[2] * x[1], n[2] * x[0] - n[0] * x[2], n[0] * x[1] - n[1] * x[0])
        if s["ribs"] * 2.6 * k > 2 * math.pi * out:
            raise ValueError(f"No caben {s['ribs']} estrías: como mucho {int(2 * math.pi * out / (2.6 * k))}")
        tools = []
        for i in range(s["ribs"]):
            a = 2 * math.pi * i / s["ribs"]
            o = _along(_along(_along(m["at"], n, foot - 1), x, out * math.cos(a)), y, out * math.sin(a))
            g = O.Body(BRepPrimAPI_MakeCylinder(O.gp_Ax2(gp_Pnt(*o), gp_Dir(*n)), k, L + s["top"] + 2).Shape())
            for f, _ in g.faces():
                g.tag(f, [f"{fid}/rib/{i}"])
            tools.append(g)
        b = O._boolean(O.BRepAlgoAPI_Cut, b, tools)
    b.marks = []
    st.body = O._join(st, b, "new", fid)
    st.marks = [{"feature": fid, "label": s["label"], "make": "model", "left": m["left"], "want": m["left"], "major": t["major"], "pitch": t["pitch"], "r": low, "at": m["at"], "n": n,
                 "from": foot, "to": L, "run": -t["pitch"], "wall": f"{fid}/side/wall", "thread": t, "through": False, "lead": lead}]

"""Engastar gemas en una cara (`forms.gems`), con OCCT. Solo se importa dentro del proceso del motor."""
from __future__ import annotations

import math

from OCP.BRep import BRep_Tool
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Ax1, gp_Dir, gp_Lin, gp_Pnt, gp_Vec

from . import gems as GM
from . import occt_ops as O


def _dot(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


def _unit(v) -> tuple:
    m = math.sqrt(_dot(v, v))
    if m < 1e-9:
        raise ValueError("No se sabe hacia dónde sigue la hilera: toca otro punto de la cara")
    return tuple(x / m for x in v)


def _flat(v, n) -> tuple:
    """`v` pegado al plano de normal `n`."""
    k = _dot(v, n)
    return _unit([x - k * y for x, y in zip(v, n)])


def _mm(v: float) -> str:
    return f"{v:.2f}".replace(".", ",")


TRIES = (1.0, 2.0, 0.5, 3.0)                                   # si el motor no sabe con un hueco, con otro unas milésimas distinto sí


class Skin:
    """Una cara, para andar por ella."""

    def __init__(self, face):
        self.face = TopoDS.Face(face)
        self.srf = BRep_Tool.Surface_s(self.face)
        self.back = face.Orientation() == O.REVERSED

    def at(self, p) -> tuple[tuple, tuple]:
        """(punto de la cara, normal hacia fuera) de debajo de `p`. `ValueError` si ahí ya no hay cara."""
        v = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(gp_Pnt(*p)).Vertex(), self.face)
        if not v.IsDone():
            raise ValueError("No se encuentra la cara")
        q = O._xyz(v.PointOnShape2(1))
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*q), self.srf)
        a, b = pr.LowerDistanceParameters()
        o, du, dv = gp_Pnt(), gp_Vec(), gp_Vec()
        self.srf.D1(a, b, o, du, dv)
        n = _unit(O._xyz(du.Crossed(dv)))
        n = tuple(-x for x in n) if self.back else n
        off = [x - y for x, y in zip(p, q)]
        side = [x - _dot(off, n) * y for x, y in zip(off, n)]
        if math.sqrt(_dot(side, side)) > 1e-3:                 # lo más cercano es su borde: `p` está fuera de ella
            raise ValueError("fuera")
        return q, n


def _walk(skin: Skin, s: dict) -> list[dict]:
    """Las gemas una detrás de otra, cada una a su distancia de la anterior medida en recto."""
    out, wide = [], s["sizes"]
    p, n = skin.at(s["start"])
    d = _flat(s["d"], n)
    for i, w in enumerate(wide):
        if i:
            want, step = (wide[i - 1] + w) / 2 + s["gap"], 0.0
            step = want
            try:
                for _ in range(12):
                    q, m = skin.at([a + step * b for a, b in zip(p, d)])
                    far = math.dist(p, q)
                    if abs(far - want) < 1e-6:
                        break
                    step *= want / max(far, 1e-9)
            except ValueError as e:
                if str(e) == "fuera":
                    raise ValueError(f"En esta cara caben {i}: la siguiente se sale. Pon menos, más pequeñas o más juntas") from None
                raise
            d, p, n = _flat([a - b for a, b in zip(q, p)], m), q, m
        out.append({"p": p, "n": n, "x": d, "w": w})
    return out


def _loop(pts: list) -> list:
    """El contorno de lados rectos que pasa por esos puntos, como lo espera `occt_ops`."""
    return [{"id": f"l{i}", "kind": "line", "a": p, "b": q, "fwd": True} for i, (p, q) in enumerate(zip(pts, pts[1:] + pts[:1]))]


def _pin(r: float, lo: float, hi: float) -> list:
    """Una varilla de pie con las dos puntas redondas."""
    return [{"id": "a", "kind": "circle", "c": (0.0, lo), "r": r, "a": (0.0, lo - r), "b": (r, lo), "fwd": True},
            {"id": "b", "kind": "line", "a": (r, lo), "b": (r, hi), "fwd": True},
            {"id": "c", "kind": "circle", "c": (0.0, hi), "r": r, "a": (r, hi), "b": (0.0, hi + r), "fwd": True},
            {"id": "d", "kind": "line", "a": (0.0, hi + r), "b": (0.0, lo - r), "fwd": True}]


def _turned(g: dict, loop: list, at=(0.0, 0.0)) -> O.Body:
    """Un contorno [(r, alto)…] girado alrededor del eje de la gema, o de uno paralelo desplazado `at` por la cara."""
    p, n, x = g["p"], g["n"], g["x"]
    y = (n[1] * x[2] - n[2] * x[1], n[2] * x[0] - n[0] * x[2], n[0] * x[1] - n[1] * x[0])
    o = tuple(a + at[0] * b + at[1] * c for a, b, c in zip(p, x, y))
    # el plano del contorno: su x es la de la gema y su y, hacia arriba. Con la costura lejos del eje de la hilera, que es donde se cruza todo
    c, s = math.cos(0.7), math.sin(0.7)
    u = tuple(c * a + s * b for a, b in zip(x, y))
    fr = O.Frame(o, u, (u[1] * n[2] - u[2] * n[1], u[2] * n[0] - u[0] * n[2], u[0] * n[1] - u[1] * n[0]))
    face, _made = O.region_face(fr, {"loops": [loop if isinstance(loop[0], dict) else _loop(loop)]}, {"outer": 0, "holes": []})
    b = O.Body(BRepPrimAPI_MakeRevol(face, gp_Ax1(gp_Pnt(*o), gp_Dir(*n))).Shape())
    return O._turned(b) if O.volume(b.shape) < 0 else b


def _named(tools: list, fid: str, what: str) -> list:
    out = []
    for i, b in enumerate(tools):
        for k, (f, _n) in enumerate(b.faces()):
            b.tag(f, [f"{fid}/{what}{i}/{k}"])
        out.append((f"{what}{i}", b))
    return out


def _under(shape, g: dict, low: float) -> float | None:
    """mm de metal por debajo de la punta de la gema; negativo si asoma. None si no hay fondo."""
    ray = IntCurvesFace_ShapeIntersector()
    ray.Load(shape, 1e-6)
    ray.Perform(gp_Lin(gp_Pnt(*(a - 1e-3 * b for a, b in zip(g["p"], g["n"]))), gp_Dir(*(-x for x in g["n"]))), 1e-4, 1e6)
    hits = [ray.WParameter(k + 1) for k in range(ray.NbPnt())] if ray.IsDone() else []
    return min(hits) + 1e-3 + low if hits else None


def _put(st, fid: str, op: str, tools: list) -> None:
    """Todas a la vez, que es rápido; si así no sale bien, de una en una."""
    was, done = st.body, st.tools.get(fid)
    n = len(O.subshapes(was.shape, O.SOLID))

    def good() -> bool:
        return st.body.ok(was) and len(O.subshapes(st.body.shape, O.SOLID)) <= n
    try:
        O._apply(st, fid, op, tools, False)
        if good():
            return
    except ValueError:
        pass
    st.body = was
    for t in tools:
        O._apply(st, fid, op, [t], False)
        O.RU.tick()
    st.tools[fid] = [*(done or ()), *((op, t) for _k, t in tools)]
    if not good():
        raise ValueError("El motor no sabe unir estas gemas a la pieza: muévelas un poco o cambia el hueco")


def _cut_and_hold(st, s: dict, rows: list, allg: list, wide: float) -> None:
    # se abre el sitio, se pone el metal que las sujeta y, al final, el hueco justo de cada gema: ahí no queda metal
    make, kind, fid = s["make"], s["stone"], s["id"]
    cut = make["seat"] == "cut" if make else True
    how = {g["w"]: GM.shape(s["hold"], g["w"], kind, make, GM.EASE * wide) for g in allg}
    if s["hold"] == "beads" and cut:
        _put(st, fid, "cut", _named([_turned(g, how[g["w"]]["first"]) for g in allg], fid, "open"))
    metal = []
    for r in rows if s["hold"] == "beads" else ():
        n, closed = len(r), "loop" in s
        for k in range(n if closed else n + 1):                # entre dos, y en cada punta; un halo no tiene puntas
            a, b = r[k - 1 if closed else max(0, k - 1)], r[min(k, n - 1)]
            q = GM.bead(a["w"], b["w"], s["gap"], kind, make)
            if closed or 0 < k < n:
                g = {"p": [(x + y) / 2 for x, y in zip(a["p"], b["p"])], "n": _unit([x + y for x, y in zip(a["n"], b["n"])])}
                g["x"], off = _flat([y - x for x, y in zip(a["p"], b["p"])], g["n"]), 0.0
            else:
                g, off = a, (-1 if k == 0 else 1) * (a["w"] + s["gap"]) / 2
            metal += [_turned(g, _pin(q["r"] * (0.99 + 0.01 * wide), q["lo"], q["hi"]), (off, y)) for y in (-q["side"], q["side"])]
    for g in allg:
        h = how[g["w"]]
        if "wall" in h:
            metal.append(_turned(g, h["wall"]))
        elif "prong" in h:
            c = h["prong"]
            metal += [_turned(g, _pin(c["r"], c["lo"], c["hi"]), (i * c["at"] * math.sqrt(0.5), j * c["at"] * math.sqrt(0.5))) for i in (-1, 1) for j in (-1, 1)]
    _put(st, fid, "add", _named(metal, fid, "set"))
    last = "leave" if not cut else "open" if make and s["hold"] != "prongs" else "seat"
    _put(st, fid, "cut", _named([_turned(g, how[g["w"]][last]) for g in allg], fid, "seat"))


def _on_face(st, s: dict) -> tuple[list, list]:
    """Las gemas puestas en una cara: (las de un lado, todas las hileras)."""
    skin = Skin(st.body.faces()[O.find_faces(st.body, st.kin, s["face"])[0]][0])
    try:
        one = _walk(skin, s)
    except ValueError as e:
        raise ValueError("La primera gema se sale de la cara" if str(e) == "fuera" else str(e)) from None
    rows = [one]
    if s["both"]:
        flip = lambda v: (-v[0], v[1], v[2])  # noqa: E731
        rows.append([{**g, "p": flip(g["p"]), "n": flip(g["n"]), "x": flip(g["x"])} for g in one])
        for g in rows[1]:
            v = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(gp_Pnt(*g["p"])).Vertex(), st.body.shape)
            if not v.IsDone() or v.Value() > 0.02:
                raise ValueError("Al otro lado la pieza no es igual: no hay dónde ponerlas")
    return one, rows


def op_gems(st, s: dict) -> None:
    if st.body is None:
        raise ValueError("No hay pieza donde engastar")
    if "loop" in s:
        rows = [[{**g, "w": w} for g, w in zip(s["loop"], s["sizes"])]]
        one = rows[0]
    else:
        one, rows = _on_face(st, s)
    make, kind = s["make"], s["stone"]
    allg = [g for r in rows for g in r]
    how = {g["w"]: GM.shape(s["hold"], g["w"], kind, make) for g in allg}
    under = [_under(st.body.shape, g, how[g["w"]]["low"]) for g in allg]
    for g, u in zip(allg, under):
        if u is not None and u <= 0:
            low = -how[g["w"]]["low"]
            raise ValueError(f"La gema de {_mm(g['w'])} mm asoma por debajo: aquí caben hasta de {_mm(math.floor(100 * g['w'] * (u + low) / low) / 100)} mm")
    said = [{"o": [a + how[g["w"]]["mid"] * b for a, b in zip(g["p"], g["n"])], "n": list(g["n"]), "x": list(g["x"]), "w": g["w"],
             "under": u, "reach": how[g["w"]]["reach"]} for g, u in zip(allg, under)]
    past = [*(s.get("others") or []), *(x for v in st.gems.values() for x in v["at"])]
    for i, g in enumerate(said):
        if any(GM.between(g, h) < -1e-4 for h in [*past, *said[:i]]):
            raise ValueError(f"La gema {i % len(one) + 1} pisa a otra: muévela o hazla más pequeña")
    was, had = st.body, st.tools.get(s["id"])
    for k, wide in enumerate(TRIES):
        try:
            _cut_and_hold(st, s, rows, allg, wide)
            break
        except ValueError:
            if k == len(TRIES) - 1:
                raise
            st.body = was
            st.tools[s["id"]] = list(had or ())
    known = [u for u in under if u is not None]
    st.gems[s["id"]] = {"body": st.focus, "gem": s["gem"], "stone": kind, "hold": s["hold"], "gap": s["gap"], "under": min(known) if known else None, "at": said, "each": len(one)}

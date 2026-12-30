"""Engastar gemas en una cara (`forms.gems`), con OCCT. Solo se importa dentro del proceso del motor."""
from __future__ import annotations

import math

from OCP.BRep import BRep_Tool
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeVertex, BRepBuilderAPI_Transform
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
from OCP.BRepGProp import BRepGProp
from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol
from OCP.GeomAbs import GeomAbs_SurfaceType
from OCP.GProp import GProp_GProps
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.TopoDS import TopoDS
from OCP.gp import gp_Ax1, gp_Dir, gp_Lin, gp_Pnt, gp_Trsf, gp_Vec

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


FEW = 8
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
    out, wide = [], [GM.spans(s["stone"], w, s["turn"])[0] for w in s["sizes"]]
    p, n = skin.at(s["start"])
    d = _flat(s["d"], n)
    for i, w in enumerate(wide):
        if i:
            try:
                p, n, d = _go(skin, p, d, (wide[i - 1] + w) / 2 + s["gap"])
            except ValueError as e:
                if str(e) == "fuera":
                    raise ValueError(f"En esta cara caben {i}: la siguiente se sale. Pon menos, más pequeñas o más juntas") from None
                raise
        out.append({"p": p, "n": n, "x": d, "w": s["sizes"][i]})
    return out


def _go(skin: Skin, p, d, want: float) -> tuple[tuple, tuple, tuple]:
    """(punto, normal, hacia dónde se sigue) a `want` mm en recto de `p`, por la cara. `ValueError("fuera")` si se acaba."""
    step = want
    for _ in range(12):
        q, m = skin.at([a + step * b for a, b in zip(p, d)])
        far = math.dist(p, q)
        if abs(far - want) < 1e-6:
            break
        step *= want / max(far, 1e-9)
    return q, m, _flat([a - b for a, b in zip(q, p)], m)


def _deep(skin: Skin, p, n, d, want: float, mid: float) -> tuple[tuple, tuple, tuple]:
    """Como `_go`, con la distancia medida donde están las piedras (a `mid` de la superficie): en un lomo curvo, por dentro se juntan."""
    ask = want
    for _ in range(6):
        q, m, e = _go(skin, p, d, ask)
        far = math.dist([a + mid * b for a, b in zip(p, n)], [a + mid * b for a, b in zip(q, m)])
        if abs(far - want) < 1e-4:
            break
        ask *= want / max(far, 1e-9)
    return q, m, e


def _cross(a, b) -> tuple:
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


def _lap(skin: Skin, s: dict) -> tuple[list[dict], float]:
    """Toda la vuelta: las que quepan, repartidas por igual. (gemas, hueco que queda)."""
    w, p0 = s["sizes"][0], None
    span = GM.spans(s["stone"], w, s["turn"])[0]
    p0, n0 = skin.at(s["start"])
    d0 = _flat(s["d"], n0)

    def lap(pitch: float, n: int) -> tuple[list, float]:
        """`n` pasos seguidos, y cuánto se ha pasado (o le falta) para volver al principio."""
        out, p, m, d = [], p0, n0, d0
        for _ in range(n):
            out.append({"p": p, "n": m, "x": d, "w": w})
            p, m, d = _go(skin, p, d, pitch)
        return out, _dot([a - b for a, b in zip(p, p0)], d0)
    pitch = span + s["gap"]
    try:
        p, d, n, far = p0, d0, 0, False
        while n <= GM.MANY:
            p, _m, d = _go(skin, p, d, pitch)
            n += 1
            far = far or math.dist(p, p0) > 1.5 * pitch
            if far and math.dist(p, p0) < pitch * 1.0001 and _dot([a - b for a, b in zip(p, p0)], d0) > -1e-6:
                break
        else:
            raise ValueError(f"Salen más de {GM.MANY}: ponlas más grandes o más separadas")
        # `n` pasos llegan o se pasan del principio: con uno menos, más separadas
        n -= 0 if _dot([a - b for a, b in zip(p, p0)], d0) < 1e-6 else 1
        if n < 3:
            raise ValueError("Aquí no caben ni tres: ponlas más pequeñas")
        lo, hi = pitch, pitch * (n + 1) / n * 1.05
        for _ in range(22):
            mid = (lo + hi) / 2
            if lap(mid, n)[1] < 0:
                lo = mid
            else:
                hi = mid
    except ValueError as e:
        if str(e) == "fuera":
            raise ValueError("abierta") from None
        raise
    return lap(lo, n)[0], lo - span


def _ends(skin: Skin, s: dict, past: list) -> list[dict]:
    """Una cara que no da la vuelta entera (el engaste del centro la corta): las que caben hacia un lado y hacia el otro, sin pisar otra gema."""
    w, (p0, n0) = s["sizes"][0], skin.at(s["start"])
    span = GM.spans(s["stone"], w, s["turn"])[0]
    d0, ways = _flat(s["d"], n0), []

    def fits(p, n, d) -> bool:
        try:
            for i in (-1, 1):
                skin.at([a + i * (span / 2 + 0.1 * w) * b for a, b in zip(p, d)])
        except ValueError:
            return False
        me = {"o": p, "x": _cross(n, d) if s["turn"] else d, "w": w, "l": w * s["stone"]["long"], "cut": s["stone"]["cut"]}
        return all(GM.between(me, g) > 0.15 for g in past if math.dist(g["o"], p) < span + g.get("l", g["w"]) + 2)
    if not fits(p0, n0, d0):
        raise ValueError("Ahí no cabe: toca un poco más lejos del borde o de la otra piedra")
    for way in (1, -1):
        p, d, got = p0, tuple(way * x for x in d0), []
        while len(got) <= GM.MANY:
            try:
                p, n, d = _go(skin, p, d, span + s["gap"])
            except ValueError:
                break
            fw = tuple(way * x for x in d)
            if not fits(p, n, fw):
                break
            got.append({"p": p, "n": n, "x": fw, "w": w})
        ways.append(got)
    out = [*ways[1][::-1], {"p": p0, "n": n0, "x": d0, "w": w}, *ways[0]]
    if len(out) > GM.MANY:
        raise ValueError(f"Salen más de {GM.MANY}: ponlas más grandes o más separadas")
    return out


def _zone(skin: Skin, s: dict) -> tuple[list[dict], int]:
    """Las que caben en la zona, en filas a tresbolillo si son redondas: (gemas, sitios en los que no cabía)."""
    w, z = s["sizes"][0], s["spread"]
    along, across = GM.spans(s["stone"], w, s["turn"])
    square = s["stone"]["cut"] in GM.SQUARE or s["stone"]["long"] > 1.001
    pitch, line, edge = along + s["gap"], (across + s["gap"]) * (1.0 if square else 0.8661), 0.06 * w
    p0, n0 = skin.at(s["start"])
    d0, out, lost = _flat(s["d"], n0), [], 0
    mid = GM.shape(s["hold"], w, s["stone"], s["make"])["mid"]
    sunk = lambda p, n: [a + mid * b for a, b in zip(p, n)]  # noqa: E731

    def fits(p, n, d) -> bool:
        y = _cross(n, d)
        try:
            for v, k in ((d, along / 2 + edge), (y, across / 2 + edge)):
                for i in (-k, k):
                    skin.at([a + i * b for a, b in zip(p, v)])
        except ValueError:
            return False
        return True

    def clear(p, n, d) -> bool:
        """¿Libre de las que ya están puestas?"""
        me = {"o": sunk(p, n), "x": _cross(n, d) if s["turn"] else d, "w": w, "l": w * s["stone"]["long"], "cut": s["stone"]["cut"]}
        return all(GM.between(me, {"o": sunk(g["p"], g["n"]), "x": g["x"], "w": w, "l": me["l"], "cut": me["cut"]}) > min(s["gap"], 0.02) * 0.5 for g in out if math.dist(g["p"], p) < 2 * (along + across))

    for r in sorted(range(-GM.MANY, GM.MANY + 1), key=abs):
        if abs(r) * line > z["wide"] / 2 - across / 2 + 1e-6:
            continue
        try:
            p, n, d = p0, n0, d0
            for _ in range(abs(r)):                            # hasta su fila
                side = _cross(n, d) if r > 0 else tuple(-x for x in _cross(n, d))
                p, n, _s = _deep(skin, p, n, side, line, mid)
                d = _flat(d, n)
        except ValueError:
            continue
        shift = 0.0 if square or r % 2 == 0 else pitch / 2
        for way in (1, -1):
            q, m, e, far = p, n, tuple(way * x for x in d), 0.0
            step, first = shift or (0.0 if way > 0 else pitch), True
            miss = 0
            while miss < 3:
                if step:
                    try:
                        q, m, e = _deep(skin, q, m, e, step, mid)
                    except ValueError:
                        break
                far += step
                if far > z["long"] / 2 - along / 2 + 1e-6:
                    break
                fw = tuple(way * x for x in e)
                if not clear(q, m, fw):                        # un poco más allá, en vez de dejar el hueco
                    step = 0.04 * along
                    continue
                if fits(q, m, fw):
                    out.append({"p": q, "n": m, "x": _cross(m, fw) if s["turn"] else fw, "w": w})
                    miss = 0
                else:
                    lost, miss = lost + 1, miss + 1
                if len(out) > GM.MANY:
                    raise ValueError(f"Salen más de {GM.MANY}: ponlas más grandes o cubre menos")
                step = pitch
    if not out:
        raise ValueError("En esa zona no cabe ninguna: ponlas más pequeñas o toca otro sitio")
    return out, lost


def _grains(rows: list, s: dict, wide: float) -> list:
    """Los granos de un pavé: uno en cada hueco entre gemas vecinas, y por fuera de las de los bordes."""
    allg, spots, out = [g for r in rows for g in r], [], []
    for i, a in enumerate(allg):
        for b in allg[:i]:
            far = math.dist(a["p"], b["p"])
            if far > a["w"] + s["gap"] * 1.5 + 0.12 * a["w"]:
                continue
            q = GM.bead(a["w"], b["w"], max(far - a["w"], 0.0), s["stone"], s["make"])
            n = _unit([x + y for x, y in zip(a["n"], b["n"])])
            x = _flat([v - u for u, v in zip(a["p"], b["p"])], n)
            y, mid = _cross(n, x), [(u + v) / 2 for u, v in zip(a["p"], b["p"])]
            spots += [{"p": [m + k * v for m, v in zip(mid, y)], "n": n, "x": x, "q": q} for k in (-q["side"], q["side"])]
    while spots:                                               # los que caen casi en el mismo hueco son uno, en su centro
        a = spots.pop(0)
        near = [a, *(b for b in spots if math.dist(a["p"], b["p"]) < 0.4 * allg[0]["w"])]
        spots = [b for b in spots if not any(b is c for c in near)]
        p = tuple(sum(b["p"][k] for b in near) / len(near) for k in range(3))
        room = min(math.dist(p, g["p"]) - g["w"] / 2 for g in allg)
        w, q = allg[0]["w"], a["q"]
        r = max(0.1 * w, room + 0.05 * w)
        if room < -0.25 * w or r > 0.35 * w:
            continue
        out.append(_turned({"p": p, "n": a["n"], "x": a["x"]}, _pin((r + (s["make"]["polish"] if s["make"] else 0)) * (0.99 + 0.01 * wide), q["lo"], q["hi"])))
    return out


def _stack(g: dict, s: dict, prof: list) -> O.Body:
    """Un perfil [(medio ancho, alto)…] alrededor de una piedra de lados rectos: por dentro y por fuera, siempre a la misma distancia de su borde."""
    n, x, w = g["n"], g["x"], g["w"]
    y, ln = _cross(n, x), w * s["long"]
    prof = [(max(r, 0.02 * w), z) for i, (r, z) in enumerate(prof) if r > 1e-9 or not any(abs(z - q[1]) < 1e-9 for q in prof[max(0, i - 1):i + 2] if q[0] > 1e-9)]
    mk = BRepOffsetAPI_ThruSections(True, True, 1e-6)
    for r, z in prof:
        a, k = ln / 2 - w / 2 + r, 2 * s["corner"] * r
        pts = [(a, -r), (a, r), (-a, r), (-a, -r)] if k <= 0 else [(a, -r + k), (a, r - k), (a - k, r), (-a + k, r), (-a, r - k), (-a, -r + k), (-a + k, -r), (a - k, -r)]
        po = BRepBuilderAPI_MakePolygon()
        for u, v in pts:
            po.Add(gp_Pnt(*(o + u * b + v * c + z * e for o, b, c, e in zip(g["p"], x, y, n))))
        po.Close()
        mk.AddWire(po.Wire())
    mk.Build()
    b = O.Body(mk.Shape())
    return O._turned(b) if _rough(b.shape) < 0 else b


def _made(g: dict, s: dict, prof: list) -> O.Body:
    """El hueco o la pared de una gema, según su talla. `prof` = [(radio, alto)…]; una pared es un contorno cerrado de cuatro puntos."""
    if s["cut"] in GM.SQUARE:
        if prof[0][0] <= 1e-9:
            return _stack(g, s, prof)
        (a, lo), (b, _z), (_b, hi), _q = prof
        return O.Body(BRepAlgoAPI_Cut(_stack(g, s, [(b, lo), (b, hi)]).shape, _stack(g, s, [(a, lo - 0.1), (a, hi + 0.1)]).shape).Shape())
    b = _turned(g, prof)
    if s["long"] < 1.001:
        return b
    out = O._wide(b, gp_Pnt(*g["p"]), g["x"], s["long"])
    out.again = lambda turn: O._wide(_spun(b, turn), gp_Pnt(*g["p"]), g["x"], s["long"])
    return out


def _rails(skin, row: list, s: dict, h: dict, closed: bool) -> list:
    """Las dos paredes de un carril, de una punta a otra de la hilera y siguiendo la cara."""
    q, at = h["rail"], [{"p": g["p"], "n": g["n"], "d": _cross(g["x"], g["n"]) if s["turn"] else g["x"]} for g in row]
    if not closed:
        for k, way in ((0, -1), (-1, 1)):                      # pasan un poco de la última piedra
            g, far = at[k], GM.spans(s["stone"], row[k]["w"], s["turn"])[0] / 2 + 0.25
            d = tuple(way * v for v in g["d"])
            try:
                p, n, d = _go(skin, g["p"], d, far)
            except ValueError:
                p, n = tuple(a + far * b for a, b in zip(g["p"], d)), g["n"]
            e = {"p": p, "n": n, "d": tuple(way * v for v in d)}
            at = [e, *at] if way < 0 else [*at, e]
        parts = [at]
    else:
        m = len(at) // 2
        parts = [at[:m + 1], [*at[m:], at[0]]]
    out = []
    for run in parts:
        for side in (-1, 1):
            mk = BRepOffsetAPI_ThruSections(True, len(run) < 3, 1e-6)
            for g in run:
                y, po = _cross(g["n"], g["d"]), BRepBuilderAPI_MakePolygon()
                for u, z in ((q["in"], q["lo"]), (q["out"], q["lo"]), (q["out"], q["hi"]), (q["in"], q["hi"])):
                    po.Add(gp_Pnt(*(a + side * u * b + z * c for a, b, c in zip(g["p"], y, g["n"]))))
                po.Close()
                mk.AddWire(po.Wire())
            mk.CheckCompatibility(False)
            mk.Build()
            b = O.Body(mk.Shape())
            out.append(O._turned(b) if _rough(b.shape) < 0 else b)
    return out


def _about(st, s: dict) -> tuple[list[dict], list]:
    """En círculo, alrededor de otra gema: (gemas, la chapa donde van)."""
    want, w = s["spread"]["gem"], s["sizes"][0]
    have = [*(s.get("others") or []), *({**a, "id": f"{k}-{i}", "stone": v["stone"], "cut": v["stone"].get("cut", "brilliant"), "l": a.get("l", a["w"])} for k, v in st.gems.items() for i, a in enumerate(v["at"]))]
    c = next((g for g in have if g["id"] == want), None)
    if c is None:
        raise ValueError("La piedra del centro ya no está: toca otra")
    n, x = _unit(c["n"]), _flat(c["x"], _unit(c["n"]))
    y, gap, along = _cross(n, x), s["gap"], GM.spans(s["stone"], w, s["turn"])
    ln, sq = c.get("l", c["w"]), c.get("cut") in GM.SQUARE
    a, b = (v / 2 + gap + along[1] / 2 for v in (ln, c["w"]))
    k = min(b * 0.45, a * 0.45) if sq else 0.0
    path = _boxed(a, b, k) if sq else [(a * math.cos(t), b * math.sin(t)) for t in (2 * math.pi * i / 1440 for i in range(1440))]
    whole = sum(math.dist(p, q) for p, q in zip(path, path[1:] + path[:1]))
    many = int(whole / (along[0] + gap) + 1e-6)
    if not 3 <= many <= GM.MANY:
        raise ValueError("No caben ni tres alrededor: ponlas más pequeñas" if many < 3 else f"Salen más de {GM.MANY}: ponlas más grandes")
    top = c["stone"]["girdle"] * c["w"] / 2                    # la chapa, a la altura del filetín de la del centro
    at = lambda u, v, z=0.0: tuple(o + u * e + v * f + (top + z) * g for o, e, f, g in zip(c["o"], x, y, n))  # noqa: E731
    out, done, j = [], 0.0, 0
    for i in range(many):
        goal = whole * i / many
        while done + (d := math.dist(path[j], path[(j + 1) % len(path)])) < goal:
            done, j = done + d, j + 1
        p, q = path[j], path[(j + 1) % len(path)]
        f = (goal - done) / d if d else 0.0
        e = _unit([(q[0] - p[0]) * u + (q[1] - p[1]) * v for u, v in zip(x, y)])
        out.append({"p": at(p[0] + f * (q[0] - p[0]), p[1] + f * (q[1] - p[1])), "n": n, "x": _cross(n, e) if s["turn"] else e, "w": w})
    how = GM.shape(s["hold"], w, s["stone"], s["make"])
    deep, inn = 0.25 - how["low"], along[1] / 2 + min(max(gap - 0.03, 0.0), 0.15)
    rim = max(how["reach"] - w / 2, 0.16 * w) + along[1] / 2 + (s["make"]["polish"] if s["make"] else 0.0)

    def slab(more: float, lo: float, hi: float) -> O.Body:
        r = {"p": at(0, 0), "n": n, "x": x, "w": 2 * (b + more)}
        kind = {"cut": c.get("cut", "brilliant"), "long": (a + more) / (b + more), "corner": 0.22}
        return _made(r, kind, [(0.0, lo), (b + more, lo), (b + more, hi), (0.0, hi)])
    plate = O.Body(BRepAlgoAPI_Cut(slab(rim, -deep, 0.0).shape, slab(-inn, -deep - 0.1, 0.1).shape).Shape())
    return out, [plate]


def _boxed(a: float, b: float, k: float) -> list:
    """Un rectángulo de medios lados `a` y `b`, con las esquinas redondas de radio `k`, en puntos muy juntos."""
    out = []
    for i, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
        out += [(sx * (a - k) + k * math.cos(t), sy * (b - k) + k * math.sin(t)) for t in (math.pi / 2 * (i + j / 60) for j in range(61))]
    fine = []
    for p, q in zip(out, out[1:] + out[:1]):
        m = max(1, int(math.dist(p, q) / 0.02))
        fine += [(p[0] + (q[0] - p[0]) * j / m, p[1] + (q[1] - p[1]) * j / m) for j in range(m)]
    return fine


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
    b = O._turned(b) if _rough(b.shape) < 0 else b
    b.axis = (o, n)
    return b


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


def _plain(shapes: list) -> bool:
    """¿Todo son caras sencillas? Con las de forma libre (una oval), el motor se ha cerrado una vez al trabajar con varios núcleos: esas, con uno."""
    free = (GeomAbs_SurfaceType.GeomAbs_BSplineSurface, GeomAbs_SurfaceType.GeomAbs_BezierSurface, GeomAbs_SurfaceType.GeomAbs_OffsetSurface, GeomAbs_SurfaceType.GeomAbs_OtherSurface)
    return not any(BRepAdaptor_Surface(TopoDS.Face(f)).GetType() in free for s in shapes for f in O.subshapes(s, O.FACE))


def _rough(shape) -> float:
    """El volumen, deprisa (hasta un 0,2 % de error): para saber si algo sale del revés o de más. El exacto (`occt_ops.volume`) tarda segundos con piedras ovales."""
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, g)
    return g.Mass()


def _spun(b: O.Body, turn: float) -> O.Body:
    """La misma pieza de torno girada sobre su eje: igual de forma, con la costura en otro sitio. A OCCT, según dónde caiga, le sale mal un corte."""
    if turn and getattr(b, "again", None):                     # estirada: se gira antes de estirarla
        out = b.again(turn)
        out.names = list(b.names)
        return out
    if not turn or not getattr(b, "axis", None):
        return b
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(gp_Pnt(*b.axis[0]), gp_Dir(*b.axis[1])), math.radians(turn))
    out = O.Body(BRepBuilderAPI_Transform(b.shape, t, True).Shape())
    out.axis, out.names = b.axis, list(b.names)             # girar no cambia el orden de sus caras
    return out


SPINS = (0, 73, 41, 17)
PART = 12                                                      # de cuántas en cuántas, si todas a la vez no salen
CROWD = 40                                                     # piezas a la vez desde las que solo se intenta dos veces
MOVES = (0.0, 0.11, -0.17, 0.29)                 # partes de una piedra que se corre una zona entera si así no sale


class Stuck(ValueError):
    """El corte o la unión de OCCT no sale: no es que lo pedido esté mal."""


def _put(st, fid: str, op: str, tools: list, quick: bool = False) -> None:
    """Todas a la vez, que es rápido; si así no sale bien, con la costura en otro sitio, y si no, de una en una."""
    was, done = st.body, st.tools.get(fid)
    n = len(O.subshapes(was.shape, O.SOLID))

    def good(old) -> bool:
        more, room = _rough(st.body.shape) - _rough(old.shape), 2e-3 * _rough(was.shape)
        return st.body.ok(old) and len(O.subshapes(st.body.shape, O.SOLID)) <= n and (more < room if op == "cut" else more > -room)

    def once(some: list, many: bool) -> bool:
        old = st.body
        try:
            O._apply(st, fid, op, some, False, many)
            if good(old):
                return True
        except ValueError:
            pass
        st.body = old
        return False
    many = len(tools) > FEW and _plain([was.shape, *(t.shape for _k, t in tools)])
    for turn in SPINS[:2 if quick else 4] if any(getattr(t, "axis", None) or getattr(t, "again", None) for _k, t in tools) else (0,):
        some = [(k, _spun(t, turn)) for k, t in tools]
        if once(some, many):
            st.tools[fid] = [*(done or ()), *((op, t) for _k, t in some)]
            return
        O.RU.tick()
    if quick:                                                  # por partes; y si tampoco, quien llama prueba en otro sitio, que es más rápido
        parts = [tools[i:i + PART] for i in range(0, len(tools), PART)] if len(tools) > 2 * PART else []
        if parts and all(any(once([(k, _spun(t, turn)) for k, t in some], False) for turn in SPINS[:2 if op == "cut" else 1]) for some in parts):
            st.tools[fid] = [*(done or ()), *((op, t) for _k, t in tools)]
            return
        st.body = was
        raise Stuck("no sale", len(tools))
    for k, t in tools:
        if not any(once([(k, _spun(t, turn))], False) for turn in SPINS):
            st.body = was
            raise Stuck("El motor no sabe unir estas gemas a la pieza: muévelas un poco o cambia el hueco")
        O.RU.tick()
    st.tools[fid] = [*(done or ()), *((op, t) for _k, t in tools)]


def _closed(s: dict) -> bool:
    """¿La hilera se cierra, sin puntas?"""
    z = s.get("spread") or {}
    return "loop" in s or z.get("kind") in ("round", "about") and not z.get("open")


def _beads(rows: list, allg: list, s: dict, kind: dict, how: dict, wide: float) -> list:
    """Los granos."""
    make, long = s["make"], kind["long"] > 1.001 or kind["cut"] in GM.SQUARE
    if long:                                                   # una alargada: uno por esquina
        out = []
        for g in allg:
            q = GM.bead(g["w"], g["w"], s["gap"], kind, make)
            out += [_turned(g, _pin(q["r"] * (0.99 + 0.01 * wide), q["lo"], q["hi"]), c) for c in GM.corners(kind, g["w"], g["w"] / 2 + 0.55 * q["r"])]
        return out
    if (s.get("spread") or {}).get("kind") == "zone":
        return _grains(rows, s, wide)
    out, closed = [], _closed(s)
    for r in rows:
        n = len(r)
        for k in range(n if closed else n + 1):                # entre dos, y en cada punta; un halo no tiene puntas
            a, b = r[k - 1 if closed else max(0, k - 1)], r[min(k, n - 1)]
            q = GM.bead(a["w"], b["w"], s["gap"], kind, make)
            if closed or 0 < k < n:
                g = {"p": [(x + y) / 2 for x, y in zip(a["p"], b["p"])], "n": _unit([x + y for x, y in zip(a["n"], b["n"])])}
                g["x"], off = _flat([y - x for x, y in zip(a["p"], b["p"])], g["n"]), 0.0
            else:
                g, off = a, (-1 if k == 0 else 1) * (a["w"] + s["gap"]) / 2
            out += [_turned(g, _pin(q["r"] * (0.99 + 0.01 * wide), q["lo"], q["hi"]), (off, y)) for y in (-q["side"], q["side"])]
    return out


def _bitten(beads: list, holes: list) -> list:
    """Los granos sin lo que ocupan las gemas de al lado, con una centésima de aire."""
    mk, a, b = BRepAlgoAPI_Cut(), O.List_TopoDS_Shape(), O.List_TopoDS_Shape()
    for x in beads:
        a.Append(x.shape)
    for x in holes:
        b.Append(x.shape)
    mk.SetArguments(a)
    mk.SetTools(b)
    mk.SetRunParallel(True)
    mk.SetUseOBB(True)
    mk.Build()
    if not mk.IsDone():
        raise ValueError("OCCT no ha podido recortar los granos")
    big = max(_rough(x.shape) for x in beads)
    return [O.Body(x) for x in O.subshapes(mk.Shape(), O.SOLID) if _rough(x) > 0.05 * big]


def _cut_and_hold(st, s: dict, rows: list, allg: list, wide: float, skin=None, quick: bool = False, flip: bool = False) -> None:
    # se abre el sitio, se pone el metal que las sujeta y, al final, el hueco justo de cada gema: ahí no queda metal
    make, kind, fid = s["make"], s["stone"], s["id"]
    cut = make["seat"] == "cut" if make else True
    how = {g["w"]: GM.shape(s["hold"], g["w"], kind, make, GM.EASE * wide) for g in allg}
    last = "leave" if not cut else "open" if make and s["hold"] not in ("prongs", "rail") else "seat"
    if s["hold"] == "beads" and cut and len(allg) > FEW and kind["long"] < 1.001 and kind["cut"] not in GM.SQUARE:       # con muchas, el hueco justo desde el principio y cada grano ya recortado: unas veinte veces más rápido
        seats = lambda: _put(st, fid, "cut", _named([_made(g, kind, how[g["w"]][last]) for g in allg], fid, "seat"), quick)  # noqa: E731
        beads = lambda: _put(st, fid, "add", _named(_bitten(_beads(rows, allg, s, kind, how, wide), [_made(g, kind, how[g["w"]]["first"]) for g in allg]), fid, "set"), quick)  # noqa: E731
        for do in (beads, seats) if flip else (seats, beads):
            do()
        return
    if s["hold"] == "beads" and cut:
        _put(st, fid, "cut", _named([_made(g, kind, how[g["w"]]["first"]) for g in allg], fid, "open"))
    metal = _beads(rows, allg, s, kind, how, wide) if s["hold"] == "beads" else []
    if s["hold"] == "rail":
        for r in rows:
            metal += _rails(skin, r, s, how[max(g["w"] for g in r)], _closed(s))
    for g in allg:
        h = how[g["w"]]
        if "wall" in h:
            metal.append(_made(g, kind, h["wall"]))
        elif "prong" in h:
            c = h["prong"]
            metal += [_turned(g, _pin(c["r"], c["lo"], c["hi"]), p) for p in GM.corners(kind, g["w"], c["at"])]
    _put(st, fid, "add", _named(metal, fid, "set"))
    _put(st, fid, "cut", _named([_made(g, kind, how[g["w"]][last]) for g in allg], fid, "seat"))


def _on_face(st, s: dict, skin: Skin) -> tuple[list, list, int]:
    """Las gemas puestas en una cara: (las de un lado, todas las hileras, sitios en los que no cabía)."""
    kind, lost = (s["spread"] or {}).get("kind"), 0
    try:
        if kind == "zone":
            one, lost = _zone(skin, s)
            return one, [one], lost
        if kind == "round":
            try:
                one, s["gap"] = _lap(skin, s)
            except ValueError as e:
                if str(e) != "abierta":
                    raise
                s["spread"]["open"] = True
                one = _ends(skin, s, [*(s.get("others") or []), *(x for v in st.gems.values() for x in v["at"])])
        else:
            one = _walk(skin, s)
    except ValueError as e:
        raise ValueError("La primera gema se sale de la cara" if str(e) == "fuera" else str(e)) from None
    if s["turn"]:
        one = [{**g, "x": _cross(g["n"], g["x"])} for g in one]
    rows = [one]
    if s["both"]:
        flip = lambda v: (-v[0], v[1], v[2])  # noqa: E731
        rows.append([{**g, "p": flip(g["p"]), "n": flip(g["n"]), "x": flip(g["x"])} for g in one])
        for g in rows[1]:
            v = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(gp_Pnt(*g["p"])).Vertex(), st.body.shape)
            if not v.IsDone() or v.Value() > 0.02:
                raise ValueError("Al otro lado la pieza no es igual: no hay dónde ponerlas")
    return one, rows, lost


def op_gems(st, s: dict) -> None:
    if st.body is None:
        raise ValueError("No hay pieza donde engastar")
    if (s.get("spread") or {}).get("kind") != "zone":
        return _op(st, s)
    was, had, w = st.body, list(st.tools.get(s["id"]) or ()), s["sizes"][0]
    ways = [(m, f) for m in MOVES for f in (True, False)]
    while ways:                                                # muchas en una superficie curva: si un corte se atasca, con todas un poco más allá suele salir
        k, flip = ways.pop(0)
        try:
            return _op(st, {**s, "start": [a + k * w * b for a, b in zip(s["start"], s["d"])]}, True, flip)
        except Stuck as e:
            if e.args[-1] > CROWD:                             # con tantas, cada intento tarda: se dice antes que hacer esperar
                del ways[1:]
            st.body = was
            st.tools[s["id"]] = list(had)
            O.RU.tick()
    raise ValueError("En esta superficie el motor no consigue engastarlas todas: prueba con menos ancho, con otro tamaño o en fila")


def _op(st, s: dict, quick: bool = False, flip: bool = False) -> None:
    skin, lost, plate = None, 0, []
    if (s.get("spread") or {}).get("kind") == "about":
        one, plate = _about(st, s)
        rows = [one]
    elif "loop" in s:
        rows = [[{**g, "w": w} for g, w in zip(s["loop"], s["sizes"])]]
        one = rows[0]
    else:
        skin = Skin(st.body.faces()[O.find_faces(st.body, st.kin, s["face"])[0]][0])
        one, rows, lost = _on_face(st, s, skin)
    make, kind = s["make"], s["stone"]
    allg = [g for r in rows for g in r]
    how = {g["w"]: GM.shape(s["hold"], g["w"], kind, make) for g in allg}
    if plate:
        try:
            _put(st, s["id"], "add", _named(plate, s["id"], "plate"))
        except ValueError:
            raise ValueError("El círculo no llega a tocar el engaste de la piedra del centro y quedaría suelto: acércalo o ponlas más grandes") from None
    under = [_under(st.body.shape, g, how[g["w"]]["low"]) for g in allg]
    for g, u in zip(allg, under):
        if u is not None and u <= 0:
            low = -how[g["w"]]["low"]
            raise ValueError(f"La gema de {_mm(g['w'])} mm asoma por debajo: aquí caben hasta de {_mm(math.floor(100 * g['w'] * (u + low) / low) / 100)} mm")
    said = [{"o": [a + how[g["w"]]["mid"] * b for a, b in zip(g["p"], g["n"])], "n": list(g["n"]), "x": list(g["x"]), "w": g["w"], "l": g["w"] * kind["long"], "cut": kind["cut"],
             "under": u, "reach": how[g["w"]]["reach"]} for g, u in zip(allg, under)]
    bend = max((math.degrees(math.acos(max(-1.0, min(1.0, _dot(g["n"], h["n"]))))) for i, g in enumerate(allg) for h in allg[:i] if math.dist(g["p"], h["p"]) < 1.6 * g["w"] * kind["long"]), default=0.0)
    past = [*(s.get("others") or []), *(x for v in st.gems.values() for x in v["at"])]
    for i, g in enumerate(said):
        if any(GM.between(g, h) < -2e-3 for h in [*past, *said[:i]]):
            raise ValueError(f"La gema {i % len(one) + 1} pisa a otra: muévela o hazla más pequeña")
    was, had = st.body, st.tools.get(s["id"])
    tries = TRIES[:1] if quick else TRIES
    for k, wide in enumerate(tries):
        try:
            _cut_and_hold(st, s, rows, allg, wide, skin, quick, flip)
            break
        except ValueError:
            if k == len(tries) - 1:
                raise
            st.body = was
            st.tools[s["id"]] = list(had or ())
    known = [u for u in under if u is not None]
    st.gems[s["id"]] = {"body": st.focus, "gem": s["gem"], "stone": kind, "hold": s["hold"], "gap": s["gap"], "under": min(known) if known else None, "at": said, "each": len(one), "skipped": lost, "bend": bend, "open": bool((s.get("spread") or {}).get("open"))}

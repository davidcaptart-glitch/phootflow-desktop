"""Cada engranaje, su pieza en un ensamblaje (D-513; sin Qt ni OCCT): hacer una pareja, sumar una rueda, cambiarlas juntas y pasar al ensamblaje las de una pieza de antes.

Cada rueda es una pieza de FORMS con una sola operación, en el origen y en el suelo. La que se calcula según su pareja (`mate` dentro de una misma pieza) lleva aquí
`pair` = lo que hay que saber de la otra, en números: el diente sale igual que siempre. Cambiar una pareja escribe en sus piezas y las trae al ensamblaje.
"""
from __future__ import annotations

import copy
import math

import numpy as np

from . import assembly as A
from . import doc as D
from . import gear_pair as GP
from . import gearing as GG
from . import gears as GE
from . import gestures as G
from . import store as ST

OWN = {"teeth": "teeth", "other": "other", "size": "size", "starts": "starts", "bore": "bore"}


def name_of(f: dict) -> str:
    """El nombre de una rueda cuando es una pieza."""
    k = f.get("gear", "spur")
    if k == "worm":
        return "Sinfín"
    return {"spur": "Rueda", "rack": "Cremallera", "wheel": "Corona", "bevel": "Rueda cónica"}[k] + f" de {f['teeth']} dientes"


def alone(f: dict, s: dict, mate: tuple | None = None) -> dict:
    """La misma rueda sin su pareja al lado, en números. `s` = la operación ya resuelta; `mate` = (operación, resuelta, su pareja) de la otra."""
    out = {"gear": s["gear"], "op": "new", "plane": "XY", "center": [0.0, 0.0], "width": s["width"], "module": s["module"], "gap": s["gap"]}
    if abs(s["angle"] - 20) > 1e-9:
        out["angle"] = s["angle"]
    out.update({k: s[v] for k, v in OWN.items() if s.get(v) is not None})
    if s["gear"] == "worm":
        out["hand"] = "left" if s["left"] else "right"
    if s["gear"] == "rack":
        out["back"] = s["back"]
    out.update({k: f[k] for k in ("shift", "hub") if isinstance(f.get(k), (int, float))})
    if mate:
        out["pair"] = {k: v for k, v in alone(*mate).items() if k not in ("op", "plane", "center", "bore")}
    elif f.get("pair"):
        out["pair"] = copy.deepcopy(f["pair"])
    return out


def apart(part: dict, common: dict | None = None) -> dict[str, dict]:
    """{operación: la rueda como pieza suelta} de los engranajes de una pieza."""
    all_, fs = GP.solved(part, common), {f["id"]: f for f in part["features"]}

    def chain(k):
        m = fs[k].get("mate")
        return fs[k], all_[k], chain(m) if m in all_ else None
    return {k: alone(*chain(k)) for k in all_}


def pose_of(g: dict) -> list[float]:
    """El sitio de una rueda suelta para que quede donde dice el motor que está la de la pieza: {"o", "x", "n"}."""
    x, n = np.array(g["x"], float), np.array(g["n"], float)
    return np.column_stack([x, np.cross(n, x), n, np.array(g["o"], float)]).ravel().tolist()


def spots(part: dict, common: dict | None = None) -> dict[str, dict]:
    """Lo mismo que dice el motor, sin él: dónde está cada engranaje de una pieza, si está en un plano fijo."""
    return {k: dict(zip("oxn", GG.frame(s))) for k, s in GP.solved(part, common).items() if isinstance(s["plane"], str)}


def _save(cfg: str, f: dict, look: dict | None = None) -> str:
    d = D.new_form(name_of(f))
    p = D.first(d)
    p.update({k: copy.deepcopy(v) for k, v in (look or {}).items() if k in ("color", "material", "mats") and v})
    D.add(p, "gear", **copy.deepcopy(f))
    ST.STORE.save(cfg, d)
    return d["id"]


def _end(doc: dict, folder: str, cid: str) -> dict:
    part = A.recipe(doc, folder, A.item(doc, "copies", cid)["part"])["part"]
    return {"copy": cid, "gear": GG.gears_of(part)[0]}


def _side(doc: dict, folder: str, a: dict, b: dict) -> list[float]:
    """Hacia dónde queda la segunda desde la primera, tal como están."""
    t = GG.Train({**doc, "joints": [{"id": "?", "type": "gear", "a": a, "b": b}]}, folder)
    if not t.joints:                                           # el motivo, con sus palabras
        GG.mesh(_look(doc, folder, a)[1], _look(doc, folder, b)[1])
        raise ValueError("Esos dos engranajes no engranan entre sí")
    (pa, _x, na), (pb, xb, nb) = t.axis(a["copy"], a["gear"]), t.axis(b["copy"], b["gear"])
    kind = t.joints[0][1]["kind"]
    u = {"rack": np.cross(xb, nb), "wheel": np.cross(na, nb), "bevel": -nb}.get(kind, pb - pa)
    u = u - na * float(u @ na)
    n = float(np.linalg.norm(u))
    return [round(float(c), 12) + 0.0 for c in (u / n if n > 1e-9 else _x)]


def link(doc: dict, folder: str, a: dict, b: dict) -> str:
    """La unión «Engrane» entre dos ruedas que ya están, con la segunda por el lado en que está."""
    order = GE.PAIRS
    ga, gb = (A.recipe(doc, folder, A.item(doc, "copies", e["copy"])["part"])["part"] for e in (a, b))
    ka, kb = (D.get(p, e["gear"]).get("gear", "spur") for p, e in ((ga, a), (gb, b)))
    if kb not in order.get(ka, ()) and ka in order.get(kb, ()):
        a, b = b, a
    if any(j["type"] == "gear" and {j["a"]["copy"], j["b"]["copy"]} == {a["copy"], b["copy"]} for j in doc["joints"]):
        raise ValueError("Esas dos ruedas ya engranan")
    return A.add_joint(doc, "gear", a, b, side=_side(doc, folder, a, b))


def bring(cfg: str, doc: dict, folder: str, part: dict, at: dict[str, dict], common: dict | None = None, only=None, host: str = "", hold: bool | None = None) -> tuple[list[str], list[str]]:
    """Los engranajes de una pieza, cada uno como pieza de este ensamblaje, en el mismo sitio y con sus uniones. `at` = dónde están (`Result["gears"]` del motor, o
    `spots`). `hold` = los ejes de las primeras se quedan quietos; sin decirlo, solo si el ensamblaje está vacío. `only` = solo esas; `host` = la copia que ya es la
    pieza entera, para las que engranan con una que se queda en ella. (copias, uniones)"""
    got, fs, ids, js = apart(part, common), {f["id"]: f for f in part["features"]}, {}, []
    got = {k: f for k, f in got.items() if only is None or k in only}
    hold = not doc["copies"] if hold is None else hold
    look = {k: part.get(k) for k in ("color", "material", "mats")}
    for k, f in got.items():
        cid = A.add_form(cfg, doc, folder, _save(cfg, f, look))
        c = A.item(doc, "copies", cid)
        c["m"] = pose_of(at[k])
        c.pop("fixed", None)
        if hold and not fs[k].get("mate"):
            c["fixed"] = True
        ids[k] = cid
    for k, cid in ids.items():
        if fs[k].get("mate") in ids:
            js.append(link(doc, folder, _end(doc, folder, ids[fs[k]["mate"]]), _end(doc, folder, cid)))
        elif fs[k].get("mate") and host:
            js.append(link(doc, folder, {"copy": host, "gear": fs[k]["mate"]}, _end(doc, folder, cid)))
    return list(ids.values()), js


def _temp(m: dict) -> dict:
    p = D.new_part("Engranajes")
    GP.put(p, {**m, "with": "", "plane": "XY"})
    return p


def _nums(m: dict, vals: dict) -> dict:
    from . import params as PA
    return {k: PA.number(v, vals) if k in ("module", "z1", "z2", "width", "width2", "bore1", "bore2", "gap", "size", "starts", "dir") and v not in (None, "") else v for k, v in m.items()}


def add_pair(cfg: str, doc: dict, folder: str, m: dict, vals: dict | None = None, at=(0.0, 0.0, 0.0)) -> tuple[list[str], list[str]]:
    """Una pareja nueva (o una rueda sola) con lo que dice la tarjeta (`gear_pair`), con la primera en `at`."""
    p = _temp(_nums({**m, "center": [0.0, 0.0]}, vals or {}))
    GP.look(_nums({**m, "with": ""}, vals or {}), {})           # si no sale, se dice por qué antes de guardar nada
    where = {k: {**g, "o": [float(a) + b for a, b in zip(g["o"], at)]} for k, g in spots(p).items()}
    return bring(cfg, doc, folder, p, where)


def _look(doc: dict, folder: str, e: dict) -> tuple[dict, dict]:
    r = A.recipe(doc, folder, A.item(doc, "copies", e["copy"])["part"])
    return D.get(r["part"], e["gear"]), GG.wheel(r["part"], r["params"], e["gear"])


def place_to(doc: dict, folder: str, m: dict, e: dict) -> tuple[dict, dict, np.ndarray, list[float]]:
    """La rueda que engranaría con la `e` = {"copy", "gear"} que ya está, a `m["dir"]` grados: (operación, resuelta con su `frame`, su matriz, hacia dónde queda)."""
    from . import joints as J
    f1, s1 = _look(doc, folder, e)
    one = {**alone(f1, s1), "id": "one", "type": "gear"}
    two = {**[o for o in GP.ops({**m, "with": "one", "alone": False})][-1], "id": "two", "type": "gear"}
    s2 = GE.resolve(two, {}, GE.resolve(one, {}))
    f2 = alone(two, s2, (f1, s1, None))
    M = np.array(A.item(doc, "copies", e["copy"])["m"], float).reshape(3, 4)
    p, x, n = (np.array(v) for v in s1["frame"])
    n = M[:, :3] @ n
    side = _aim(n, m.get("dir") or 0.0)
    sb = GE.resolve(f2, {})
    sb = {**sb, "frame": GG.frame(sb)}
    j = J.Joint("?", "gear", e["copy"], "?", *s1["frame"][::2], *sb["frame"][::2], xa=s1["frame"][1], xb=sb["frame"][1], mesh=GG.mesh(s1, sb), side=tuple(side))
    return f2, sb, J.beside(j, M, np.array(D.HERE, float).reshape(3, 4)), [float(v) for v in side]


def add_to(cfg: str, doc: dict, folder: str, m: dict, e: dict, vals: dict | None = None) -> tuple[list[str], list[str]]:
    """Otra rueda que engrana con una que ya está (`place_to`)."""
    f, _s, M, side = place_to(doc, folder, _nums(m, vals or {}), e)
    cid = A.add_form(cfg, doc, folder, _save(cfg, f, A.item(doc, "parts", A.item(doc, "copies", e["copy"])["part"])))
    c = A.item(doc, "copies", cid)
    c.pop("fixed", None)
    c["m"] = M.ravel().tolist()
    return [cid], [A.add_joint(doc, "gear", dict(e), _end(doc, folder, cid), side=side)]


def _aim(n: np.ndarray, deg: float) -> np.ndarray:
    """La dirección a esos grados alrededor de un eje: 0 = hacia la X del ensamblaje (o su Y, si el eje va por X)."""
    from .joints import _exp
    k = 0 if abs(n[0]) < 0.9 else 1
    u = np.eye(3)[k] - n * n[k]
    return _exp(n * math.radians(deg)) @ (u / np.linalg.norm(u))


def dir_of(doc: dict, folder: str, j: dict) -> float:
    n = GG.Train(doc, folder).axis(j["a"]["copy"], j["a"]["gear"])[2]
    u, s = _aim(n, 0.0), np.array(j.get("side") or _side(doc, folder, j["a"], j["b"]), float)
    return round(math.degrees(math.atan2(float(np.cross(u, s) @ n), float(u @ s))), 6) + 0.0


def of(doc: dict, folder: str, jid: str) -> dict:
    """La tarjeta de una pareja que ya está, en números."""
    j = A.item(doc, "joints", jid)
    p = D.new_part("x")
    fa, sa = _look(doc, folder, j["a"])
    fb, sb = _look(doc, folder, j["b"])
    a = D.add(p, "gear", **{k: v for k, v in alone(fa, sa).items() if k != "pair"})
    D.add(p, "gear", **{k: v for k, v in alone(fb, sb).items() if k in ("gear", "op", "width", "bore", "teeth")}, mate=a)
    return {**GP.of(p, a)[0], "dir": dir_of(doc, folder, j)}


def _write(cfg: str, doc: dict, fid: str, gid: str, f: dict) -> None:
    """Las medidas nuevas en la pieza original. Lo que ya valía eso (también una cuenta con parámetros) no se toca."""
    path = ST.STORE.path_of(cfg, fid)
    try:
        d = ST.STORE.read(path)
        part = D.first(d)
        g = D.get(part, gid)
    except (OSError, KeyError):
        raise ValueError("Una de las ruedas ya no está en FORMS: no se puede cambiar") from None
    try:
        was = alone(g, GG.wheel(part, d["params"], gid))
    except ValueError:
        was = {}
    named = d["name"] == name_of({**g, "teeth": was.get("teeth")})
    before = copy.deepcopy(g)
    for k in ("teeth", "other", "module", "width", "gap", "bore", "size", "starts", "hand", "pair", "back"):
        if k not in f:
            g.pop(k, None)
        elif was.get(k) != f[k]:
            g[k] = copy.deepcopy(f[k])
    if g != before:
        if named:                                              # el nombre lo puso el programa: sigue a los dientes
            d["name"] = part["name"] = name_of(f)
        ST.STORE.save(cfg, d)


def change(engine, cfg: str, doc: dict, folder: str, jid: str, m: dict, vals: dict | None = None) -> None:
    """Cambia una pareja en sus piezas y la trae. Las demás ruedas que engranan con ella toman el mismo módulo y la misma holgura."""
    j, m = A.item(doc, "joints", jid), _nums(m, vals or {})
    one, two = apart(_temp({**m, "alone": False, "center": [0.0, 0.0]})).values()
    ends = {(c["id"], e): c["part"] for c in doc["copies"] for e in GG.gears_of(A.recipe(doc, folder, c["part"])["part"])}
    new = {(ends[j[k]["copy"], j[k]["gear"]], j[k]["gear"]): f for k, f in (("a", one), ("b", two))}
    if len(new) < 2 and one != two:
        raise ValueError("Las dos son la misma pieza: para que sean distintas, quita una y pon otra")
    todo = list(new)
    while todo:                                                # el resto del tren, desde la pareja hacia fuera
        k = todo.pop(0)
        for x in doc["joints"]:
            if x["type"] != "gear" or x.get("off"):
                continue
            a, b = ((ends.get((x[q]["copy"], x[q]["gear"])), x[q]["gear"]) for q in "ab")
            other = b if k == a else a if k == b else None
            if other is None or other in new or other[0] is None:
                continue
            f, s = _look(doc, folder, x["b" if other == b else "a"])
            f = {**alone(f, s), "module": new[k]["module"], "gap": new[k]["gap"]}
            if other == b:
                f["pair"] = {q: v for q, v in new[k].items() if q not in ("op", "plane", "center", "bore")}
            GE.resolve(f, {})                                  # si con ese módulo no sale, se dice antes de escribir
            new[other] = f
            todo.append(other)
    for (pid, gid), f in new.items():
        ln = A.item(doc, "parts", pid).get("link") or {}
        if ln.get("kind") != "form":
            raise ValueError("Esa rueda no es una pieza de FORMS: cámbiala en su original")
        _write(cfg, doc, ln["id"], gid, f)
    for pid in dict.fromkeys(pid for pid, _g in new):
        A.refresh(engine, cfg, doc, folder, pid)
    p = GG.Train(doc, folder).axis(j["a"]["copy"], j["a"]["gear"])[2]
    j["side"] = [round(float(v), 12) + 0.0 for v in _aim(p, m.get("dir") or 0.0)]

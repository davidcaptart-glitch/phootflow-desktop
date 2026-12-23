"""Las curvas de la pieza soldada (D-292), sin Qt ni OCCT: un tubo doblado es un solo trozo que recorre varias líneas.

`weld["bends"]` = [{"id": "c9", "at": "n3", "r": 80}]: en ese punto, donde se juntan **dos** líneas, el trozo no se corta: gira con ese radio, medido
en el centro del tubo. Las líneas unidas por curvas forman una cadena (`chain`) y llevan un solo trozo (`member["line"]` = la primera; su punta «a» es
la del principio de la cadena y «b» la del final). `r` es un número o una cuenta con parámetros.
Al poner o quitar una curva, `_regroup` reparte los trozos: al unir manda el primero; al separar, cada parte sigue con el mismo perfil.
"""
from __future__ import annotations

import copy
import math

from . import params as PA


def _lines(w: dict, node: str) -> list[dict]:
    return [x for x in w["lines"] if node in (x["a"], x["b"])]


def at(w: dict, node: str) -> dict | None:
    return next((b for b in w.get("bends") or () if b["at"] == node), None)


def bad(w: dict) -> dict[str, str]:
    """{curva: qué le pasa}: a un tubo doblado no le puede llegar otra línea justo en la curva."""
    return {b["id"]: "A la curva llega otra línea: quita la curva o sepárala" for b in w.get("bends") or () if len(_lines(w, b["at"])) != 2}


def chain(w: dict, line: str) -> list[tuple[str, bool]]:
    """Las líneas que recorre el mismo tubo que esa, en orden: [(línea, ¿se recorre al revés?)]. Empieza por la punta desde la que la primera va
    del derecho; si da igual, por la que se dibujó antes."""
    ends = {x["id"]: (x["a"], x["b"]) for x in w["lines"]}
    turns = {b["at"]: [x["id"] for x in _lines(w, b["at"])] for b in w.get("bends") or ()}
    turns = {k: v for k, v in turns.items() if len(v) == 2}
    if not {ends[line][0], ends[line][1]} & set(turns):
        return [(line, False)]

    def walk(i: str, node: str) -> list[tuple[str, bool]]:
        out = []
        while i is not None and (i not in [k for k, _ in out]):
            back = ends[i][1] == node
            out.append((i, back))
            node = ends[i][0 if back else 1]
            i = next((k for k in turns.get(node, ()) if k != i), None)
        return out
    far = walk(line, ends[line][0])                            # hasta un extremo, y desde él, entera
    i, back = far[-1]
    one = walk(i, ends[i][0 if back else 1])
    i, back = one[-1]
    two = walk(i, ends[i][0 if back else 1])
    order = {k: n for n, k in enumerate(ends)}
    return min((one, two), key=lambda c: (c[0][1], order[c[0][0]]))


def cover(w: dict) -> dict[str, str]:
    """{línea: el trozo que la recorre}"""
    return {k: m["id"] for m in w["members"] for k, _ in chain(w, m["line"])}


def tips(w: dict, line: str) -> tuple[str, str]:
    """Los puntos donde empieza y acaba el trozo de esa línea."""
    c, ends = chain(w, line), {x["id"]: (x["a"], x["b"]) for x in w["lines"]}
    return ends[c[0][0]][1 if c[0][1] else 0], ends[c[-1][0]][0 if c[-1][1] else 1]


def _regroup(w: dict, change) -> None:
    from . import weld as W
    was = {m["id"]: ([k for k, _ in chain(w, m["line"])], tips(w, m["line"])) for m in w["members"]}
    change(w)
    now: dict[str, str] = {}                                   # {trozo de antes: el que sigue por él}
    parts, done = [], set()
    for m in w["members"]:
        for ln in was[m["id"]][0]:
            c = [k for k, _ in chain(w, ln)]
            if c[0] in done:
                continue
            done.add(c[0])
            mine = [x for x in w["members"] if set(was[x["id"]][0]) & set(c)]
            head = next((x for x in mine if x["id"] not in now.values()), None)
            new = copy.deepcopy(mine[0])
            new["id"] = head["id"] if head else W._id(w, "m")
            ends = {}
            for e, node in zip("ab", tips(w, c[0])):           # cada punta, como estaba
                old = next(((x, k) for x in mine for k, n in zip("ab", was[x["id"]][1]) if n == node), None)
                if old and old[1] in (old[0].get("ends") or {}):
                    ends[e] = copy.deepcopy(old[0]["ends"][old[1]])
            new.update(line=c[0], ends=ends)
            for x in mine:
                now.setdefault(x["id"], new["id"])
            parts.append((new, c))
    nodes = {new["id"]: tips(w, new["line"]) for new, _ in parts}
    for g in w["plates"]:
        if g.get("member") and g["type"] in ("cap", "foot"):
            node = was[g["member"]][1]["ab".index(g["end"])]
            got = next(((k, e) for k, t in nodes.items() for e, n in zip("ab", t) if n == node and (k == now[g["member"]] or now[g["member"]] not in
                       [q for q, u in nodes.items() if node in u])), None)
            g["member"], g["end"] = got or (now[g["member"]], g["end"])
        elif g.get("member"):
            g["member"] = now[g["member"]]
        elif g.get("members"):
            g["members"] = [now[k] for k in g["members"]]
    for new, _ in parts:
        for e in new["ends"].values():
            if e.get("with"):
                e["with"] = now.get(e["with"], e["with"])
            if e.get("to"):
                e["to"] = list(dict.fromkeys(now.get(k, k) for k in e["to"]))
            if new["id"] in (e.get("with"), *(e.get("to") or ())):       # iba contra el que ahora es él mismo
                e.clear()
        new["ends"] = {k: e for k, e in new["ends"].items() if e}
    for b in w["beads"]:
        b["a"], b["b"] = now[b["a"]] if b["a"] in now else b["a"], now[b["b"]] if b["b"] in now else b["b"]
    gone = {g["id"] for g in w["plates"] if len(set(g.get("members") or (1, 2))) < 2}
    w["plates"] = [g for g in w["plates"] if g["id"] not in gone]
    w["beads"] = [b for b in w["beads"] if b["a"] != b["b"] and not {b["a"], b["b"]} & gone]
    w["members"] = [m for m, _ in parts]


def add(w: dict, node: str, r, vals: dict | None = None) -> str:
    """Dobla el tubo en ese punto con ese radio, o cambia el que tenga. No cambia nada si no se puede."""
    from . import weld as W
    n = PA.number(r, vals or {})
    if not 0 < n < 20000:
        raise ValueError("El radio tiene que ser mayor que cero")
    old = at(w, node)
    if old:
        old["r"] = r
        return old["id"]
    ls = _lines(w, node)
    if len(ls) != 2:
        raise ValueError("Una curva une dos líneas: en ese punto " + ("solo acaba una" if len(ls) == 1 else f"se juntan {len(ls)}"))
    pts = W.xyz(w, vals)
    u, v = (W.unit(W.sub(pts[x["b"] if x["a"] == node else x["a"]], pts[node])) for x in ls)
    if W.dot(u, v) < -0.99999999:
        raise ValueError("Esas dos líneas van seguidas: no hay nada que doblar")
    if W.dot(u, v) > 0.9999:
        raise ValueError("Esas dos líneas se doblan sobre sí mismas")
    if ls[1]["id"] in [k for k, _ in chain(w, ls[0]["id"])]:
        raise ValueError("Deja una esquina sin curva: el tubo tiene que empezar en algún sitio")
    mine = {cover(w).get(x["id"]) for x in ls} - {None}
    if any(g["type"] == "side" and g["member"] in mine for g in w["plates"]):
        raise ValueError("Quita antes las placas de sus lados")
    i = W._id(w, "c")
    _regroup(w, lambda w: w.setdefault("bends", []).append({"id": i, "at": node, "r": r}))
    return i


def drop(w: dict, ids) -> None:
    """Quita esas curvas: vuelve a haber una esquina."""
    ids = {ids} if isinstance(ids, str) else set(ids)
    _regroup(w, lambda w: w.update(bends=[b for b in w["bends"] if b["id"] not in ids]))


def loosen(w: dict, line: str) -> None:
    """Suelta una línea de sus curvas, antes de borrarla."""
    x = next((x for x in w["lines"] if x["id"] == line), None)
    ids = [b["id"] for b in w.get("bends") or () if x and b["at"] in (x["a"], x["b"])]
    if ids:
        drop(w, ids)


def clean(w: dict) -> None:
    for b in w["bends"]:
        if not isinstance(b, dict) or b.get("at") not in w["points"] or not (isinstance(b.get("r"), dict) or type(b.get("r")) in (int, float)):
            raise ValueError("La pieza soldada está dañada: una curva sin su punto o sin su radio.")
    if len({b["at"] for b in w["bends"]}) < len(w["bends"]):
        raise ValueError("La pieza soldada está dañada: dos curvas en el mismo punto.")


# ------------------------------------------------------------------------------------------------- en su sitio
def place(legs: list, rs: list[float]) -> list[dict]:
    """Encaja las curvas entre los tramos ya colocados (sus ejes, por el centro del tubo) y dice dónde empieza y acaba cada tramo recto (`t0`, `t1`,
    en su propio eje). Devuelve las curvas: {o, x, y, n (la sección donde empieza), c, axis, angle, r}."""
    from . import weld as W
    out = []
    for a, b, r in zip(legs, legs[1:], rs):
        c = max(-1.0, min(1.0, W.dot(a.d, b.d)))
        ang = math.acos(c)
        w = W.unit(W.cross(a.d, b.d))
        n = W.cross(w, a.d)                                    # hacia el centro de la curva
        if r < a.reach(n) - 1e-6:
            raise ValueError(f"El radio es más pequeño que medio tubo: como poco, {W._n(a.reach(n))} mm")
        q = W.sub(b.o, a.o)                                    # donde se cruzan los dos ejes
        s = W.dot(W.cross(q, b.d), W.cross(a.d, b.d)) / W.dot(W.cross(a.d, b.d), W.cross(a.d, b.d))
        v = W.add(a.o, a.d, s)
        cut = r * math.tan(ang / 2)
        a.t1, b.t0 = s - cut, W.dot(W.sub(v, b.o), b.d) + cut
        p = W.add(a.o, a.d, a.t1)
        out.append({"o": p, "x": a.x, "n": a.d, "c": W.add(p, n, r), "axis": w, "angle": ang, "r": r, "in": n})
    for leg in legs[1:-1]:
        if leg.t1 < leg.t0 - 1e-6:
            raise ValueError("No caben dos curvas seguidas: baja el radio o alarga la línea que hay entre ellas")
    return out


def turned(v, axis, ang: float):
    """Un vector girado alrededor de otro."""
    from . import weld as W
    c, s, k = math.cos(ang), math.sin(ang), W.dot(axis, v)
    u = W.cross(axis, v)
    return tuple(c * a + s * b + (1 - c) * k * d for a, b, d in zip(v, u, axis))


def text(bends: list[tuple[float, float]]) -> str:
    """Las curvas de un trozo, para el taller: «2 curvas de 90°, radio 80»."""
    if not bends:
        return ""
    n = lambda v: f"{v:.1f}".rstrip("0").rstrip(".").replace(".", ",")  # noqa: E731
    if len(set(bends)) == 1:
        a, r = bends[0]
        return f"{len(bends)} curvas de {n(a)}°, radio {n(r)}" if len(bends) > 1 else f"curva de {n(a)}°, radio {n(r)}"
    return f"{len(bends)} curvas: " + ", ".join(f"{n(a)}° R{n(r)}" for a, r in bends)

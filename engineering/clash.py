"""Choques entre las piezas de un mecanismo mientras se mueve (sin Qt): cuáles se meten una en otra, desde qué hora y dónde. Mira la forma que se ve; **no calcula
fuerzas**. Con `manifold3d`, la misma librería que SCULPT.

`find(doc, sc)` → {"hits": [{"a", "b" (objetos: `a` es la que se mueve), "motor", "t0", "t1", "amount" del motor al tocar, "at" (mm)}], "blind": [nombres que no se
han podido comparar]}. Dos ruedas que engranan se tocan a propósito y no cuentan; lo que va fijo entre sí, tampoco; y lo que ya estaba metido en reposo (un eje en su
agujero), solo si se mete más."""
from __future__ import annotations

import numpy as np

import cinematics.anim as A
import engineering.mech as X
import cinematics.model as M
from render3d import scene as SC

LEAST = 2.0                                            # mm³: menos es la malla rozando
SAMPLES = 240                                          # horas que se miran; donde cambia, imagen a imagen


def ready() -> bool:
    from sculpt import exact
    return exact.available()


def _solid(lib, sc: dict, n: dict):
    prims = sc["meshes"][n["mesh"]]["prims"]
    at, pos, tri = 0, [], []
    for p in prims:
        pos.append(np.asarray(p["pos"], float))
        tri.append(np.asarray(p["tri"], np.int64).reshape(-1, 3) + at)
        at += len(pos[-1])
    pos, tri = np.vstack(pos), np.vstack(tri)
    _k, first, same = np.unique(np.round(pos, 4), axis=0, return_index=True, return_inverse=True)      # cada cara trae sus puntos: se cosen
    tri = same.reshape(-1)[tri]
    tri = tri[(tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 0] != tri[:, 2])]
    s = lib.Manifold(lib.Mesh64(np.ascontiguousarray(pos[first]), np.ascontiguousarray(tri.astype(np.uint64))))
    if s.is_empty() or s.volume() <= 0:
        raise ValueError("no está cerrada")
    return s


def _box(s) -> np.ndarray:
    return np.array(s.bounding_box(), float).reshape(2, 3)


def _apart(card: dict, pairs) -> set:
    """Las parejas que no se miran: ruedas que engranan y lo que va fijo entre sí."""
    out = {frozenset((j["a"], j["b"])) for j in card["joints"] if j["type"] == "gear"}
    group = {k: {k} for k in card["at"]}
    for a, b in card["tied"]:
        both = group[a] | group[b]
        for k in both:
            group[k] = both
    return out | {frozenset(p) for p in pairs if p[1] in group[p[0]]}


def find(doc: dict, sc: dict, stop=lambda: False) -> dict:
    out = {"hits": [], "blind": []}
    motors = [tr for tr in doc["tracks"] if tr["what"] == "motor" and X.driver_of(doc, tr["on"])]
    if not motors:
        return out
    from sculpt import exact
    lib = exact._lib()
    if lib is None:
        raise M.CinemaError("En este equipo no se pueden buscar choques: falta una parte del programa.")
    byid, names = {n["id"]: n for n in sc["nodes"]}, {}
    who: dict[str, tuple] = {}                          # objeto → (modelo, pieza)
    for mid, c in doc["mechs"].items():
        for cid in c["nodes"]:
            nid = X.node_of(doc, mid, cid)
            if nid in byid and byid[nid].get("mesh") and byid[nid].get("visible", True):
                who[nid], names[nid] = (mid, cid), byid[nid]["name"]
    solid = {}
    for nid in who:
        try:
            solid[nid] = _solid(lib, sc, byid[nid])
        except Exception:  # noqa: BLE001 — una malla abierta: se dice y se sigue con las demás
            out["blind"].append(names[nid])
    of = {}                                             # objeto → el motor que lo mueve
    for tr in motors:
        mid, _cid, m = X.find(doc, tr["on"])
        for k in X.moved(m, X.driver_of(doc, tr["on"])["id"]):
            of[X.node_of(doc, mid, k)] = tr
    pairs = []
    for mid, c in doc["mechs"].items():
        mine = [n for n in solid if who[n][0] == mid]
        every = [(a, b) for i, a in enumerate(mine) for b in mine[i + 1:] if a in of or b in of]
        no = _apart(c, [(who[a][1], who[b][1]) for a, b in every])
        pairs += [(a, b) if a in of else (b, a) for a, b in every if frozenset((who[a][1], who[b][1])) not in no]
    if not pairs:
        return out
    one, last = M.frame_dur(doc), M.frames(doc) - 1
    seen: dict[int, dict] = {}
    used = {n for p in pairs for n in p}

    def inside(i: int, only=None) -> dict:
        """{pareja: (mm³ en común, dónde)} en esa imagen; en `-1`, en reposo."""
        w = SC.world_matrices(sc if i < 0 else A.pose(doc, sc, one * i))
        put = {n: solid[n].transform(np.asarray(w[n], float)[:3]) for n in used}
        box = {n: _box(s) for n, s in put.items()}
        got = {}
        for a, b in only or pairs:
            if (box[a][0] < box[b][1]).all() and (box[b][0] < box[a][1]).all():
                s = put[a] ^ put[b]
                v = s.volume()
                if v > 0:
                    got[a, b] = v, _box(s).mean(axis=0)
        return got
    rest = {p: v for p, (v, _at) in inside(-1).items()}

    def hit(i: int) -> dict:
        if i not in seen:
            seen[i] = {p: g for p, g in inside(i).items() if g[0] > max(LEAST, rest.get(p, 0.0) * 1.5)}
        return seen[i]
    step = max(1, -(-(last + 1) // SAMPLES))
    marks = [*range(0, last, step), last]
    for i in marks:
        if stop():
            return out
        hit(i)
    for p in pairs:
        runs, on = [], None
        for n, i in enumerate(marks):
            if p in hit(i):
                if on is None:
                    lo = marks[n - 1] if n else i
                    on = [next((k for k in range(lo, i) if p in hit(k)), i), i]
                on[1] = i
            elif on is not None:
                on[1] = next((k for k in range(i - 1, on[1], -1) if p in hit(k)), on[1])
                runs.append(on)
                on = None
        for a, b in runs + ([on] if on else []):
            tr = of[p[0]]
            out["hits"].append({"a": p[0], "b": p[1], "names": [names[p[0]], names[p[1]]], "motor": tr["on"], "t0": one * a, "t1": one * (b + 1),
                                "amount": A.value(tr, one * a)["amount"], "at": hit(a)[p][1].tolist()})
    out["hits"].sort(key=lambda h: h["t0"])
    return out


def key(doc: dict, serial) -> tuple:
    """Lo que cambia el resultado: los motores, lo que se mueve, los planos y la escena."""
    return serial, [c["sig"] for c in doc["mechs"].values()], doc["fps"], M.frames(doc), repr([(tr["what"], tr["on"], [{k: v for k, v in q.items() if k != "id"} for q in tr["keys"]]) for tr in doc["tracks"] if tr["what"] != "light"])


def stop_at(doc: dict, hit: dict) -> None:
    """El motor se para justo antes de tocar, y ahí se queda."""
    tr = A.track(doc, hit["motor"])
    if tr is None or tr["what"] != "motor":
        raise M.CinemaError("Ese motor ya no está.")
    t = hit["t0"] - M.frame_dur(doc)
    if t <= tr["keys"][0]["t"]:
        raise M.CinemaError("Ya se tocan al empezar: cambia el sentido, o separa las piezas en Forms.")
    v = A.value(tr, t)["amount"]
    tr["keys"] = [k for k in tr["keys"] if k["t"] < t]
    A._put(doc, tr, t, amount=v, ease="linear")

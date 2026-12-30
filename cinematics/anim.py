"""Mover objetos y luces en el tiempo (sin Qt).

    recorrido = {id, on, what: "object" | "light" | "motor" | "bone", move, keys: [punto], until?}          uno por objeto, luz o hueso, en `doc["tracks"]`
      punto de un objeto   {id, t, at: [mm], turn: [grados], size: [veces], ease}     lo que se aparta de su sitio, en los ejes del mundo; gira y crece
                                                                                    desde el centro del objeto
      punto de una luz     {id, t, level, ease}                                     0 = apagada, 1 = como en Luces
      punto de un motor    {id, t, amount, ease}                                    grados o mm desde como llegó de FORMS (`engineering.mech`)
      punto de un hueso    {id, t, turn: [grados], at: [mm], ease}                  `on` = «objeto/hueso»; los giros de `cinematics.rig`; `at`, solo la cadera
      ease                 la curva hasta el punto siguiente (`motion.moves`)

`until` = lo que va del primer punto al último se repite hasta esa hora (andar, flotar): cambiar un punto cambia todas las vueltas.
`t` es la hora en el rodaje entero, no en un plano: un objeto se sigue moviendo aunque cambie el plano. Los giros son grados y no posturas, así que dos
vueltas son dos vueltas. El sitio de partida es el de la escena: moverlo ahí mueve todo su recorrido.

`pose(doc, sc, t)` = la escena en ese instante; la geometría no se copia."""
from __future__ import annotations

import math
from fractions import Fraction as F

import numpy as np

import cinematics.camera as C
import cinematics.model as M
import cinematics.rig as R
import motion.moves as MV
from render3d import scene as SC

MOVES = {"turn": "Girar", "slide": "Desplazar", "lift": "Subir", "show": "Aparecer", "float": "Flotar", "sway": "Balancear", "bounce": "Botar", "shake": "Vibrar", "hand": "A mano"}
LOOPS = {"float": 3.0, "sway": 2.0, "bounce": .8, "shake": .16}                # se repiten: lo que dura una vuelta, en segundos
LIGHTS = {"on": "Encender", "off": "Apagar", "hand": "A mano"}
MOTORS = {"motor": "Motor", "hand": "A mano"}
NAMES = {"object": MOVES, "light": LIGHTS, "motor": MOTORS, "bone": {"hand": "A mano"}}
FADE = F(2, 5)                                     # lo que tarda una luz
TINY = .001                                        # el tamaño más pequeño: con cero, el objeto no se podría deshacer
STILL = {"at": [0.0, 0.0, 0.0], "turn": [0.0, 0.0, 0.0], "size": [1.0, 1.0, 1.0]}


VALUES = {"light": ("level",), "motor": ("amount",), "bone": ("turn", "at")}


def clean_key(k: dict, what: str) -> dict:
    out = {**k, "id": str(k.get("id") or M.new_id()), "t": max(F(0), M._time(k.get("t"), 0)), "ease": MV.clean_ease(k.get("ease"))}
    if what == "motor":
        out["amount"] = M._num(k.get("amount"), 0.0)
        return out
    if what == "light":
        out["level"] = min(8.0, max(0.0, M._num(k.get("level"), 1.0)))
        return out
    for n in VALUES.get(what, STILL):
        d = STILL[n]
        v = k.get(n) if isinstance(k.get(n), (list, tuple)) and len(k.get(n)) == 3 else d
        out[n] = [M._num(x, y) for x, y in zip(v, d)]
    if what == "object":
        out["size"] = [min(1000.0, max(TINY, v)) for v in out["size"]]
    return out


def clean(tracks, nodes: set, lights: set, rigs=()) -> list[dict]:
    """Los recorridos que valen; uno por objeto o luz, y nunca el de algo que ya no está."""
    out, seen = [], set()
    for tr in tracks if isinstance(tracks, list) else []:
        if not isinstance(tr, dict) or not isinstance(tr.get("keys"), list):
            continue
        what = tr.get("what") if tr.get("what") in ("light", "motor", "bone") else "object"
        on = tr.get("on")
        if on in seen or not (on in lights if what == "light" else what == "bone" and limb(on)[1] in R.BONES and limb(on)[0] in rigs or what != "bone" and on in nodes):
            continue
        keys = {k["t"]: k for k in (clean_key(k, what) for k in tr["keys"] if isinstance(k, dict))}
        if not keys:
            continue
        seen.add(on)
        ids = set()
        for k in keys.values():
            k["id"] = M.new_id() if k["id"] in ids else k["id"]
            ids.add(k["id"])
        last = max(keys)
        until = M._time(tr.get("until"), 0) if "until" in tr else F(0)
        tr = {k: v for k, v in tr.items() if k != "until"}
        if len(keys) > 1 and until > last:
            tr["until"] = until
        out.append({**tr, "id": str(tr.get("id") or M.new_id()), "on": on, "what": what, "move": tr.get("move") if tr.get("move") in NAMES[what] else "hand",
                    "keys": [keys[t] for t in sorted(keys)]})
    return out


# ------------------------------------------------------------------ mirar
def track(doc: dict, on: str) -> dict | None:
    return next((tr for tr in doc["tracks"] if tr["on"] == on), None)


def limb(on) -> tuple[str, str]:
    """(objeto, hueso) de un recorrido de hueso."""
    nid, _s, b = str(on or "").rpartition("/")
    return nid, b


def end(tr: dict) -> F:
    """Hasta cuándo se mueve."""
    return tr.get("until") or tr["keys"][-1]["t"]


def name(doc: dict, tr: dict) -> str:
    if tr["what"] == "bone":
        nid, b = limb(tr["on"])
        figure = next((r["name"] for r in doc["scene"]["nodes"] if r["id"] == nid), "")
        return R.BONES[b][0] + (f" · {figure}" if len(doc.get("rigs") or ()) > 1 else "")
    rows = doc["scene"]["lights" if tr["what"] == "light" else "nodes"]
    return next((r["name"] for r in rows if r["id"] == tr["on"]), "")


def words(doc: dict, tr: dict) -> str:
    if tr["what"] == "motor" and tr["move"] == "motor":
        return f"Motor · {say_speed(doc, tr)}"
    return NAMES[tr["what"]][tr["move"]] if tr["move"] != "hand" else f"{len(tr['keys'])} punto{'s' * (len(tr['keys']) != 1)}" + " · se repite" * bool(tr.get("until"))


def _mix(a, b, u: float):
    return [x + (y - x) * u for x, y in zip(a, b)] if isinstance(a, list) else a + (b - a) * u


def turn_time(tr: dict, t: F) -> F:
    """La hora de la primera vuelta que se ve a esa hora."""
    a, b = tr["keys"][0]["t"], tr["keys"][-1]["t"]
    return a + (min(t, tr["until"]) - a) % (b - a) if tr.get("until") and t > b else t


def value(tr: dict, t) -> dict:
    """Cómo está a esa hora: antes del primer punto, como en él; después del último, igual."""
    ks, t = tr["keys"], turn_time(tr, M.T(t))
    i = next((i for i, k in enumerate(ks) if t < k["t"]), len(ks))
    what = VALUES.get(tr["what"]) or tuple(STILL)
    if i in (0, len(ks)):
        return {n: ks[max(0, i - 1)][n] for n in what}
    a, b = ks[i - 1], ks[i]
    u = MV.ease(a["ease"], float((t - a["t"]) / (b["t"] - a["t"])))
    out = {n: _mix(a[n], b[n], u) for n in what}
    if "level" in out:
        out["level"] = max(0.0, out["level"])
    elif "size" in out:
        out["size"] = [max(TINY, v) for v in out["size"]]
    return out


def rotation(turn) -> np.ndarray:
    """Grados sobre X, Y y Z del mundo → matriz: primero de lado, luego hacia delante y al final la vuelta."""
    (sx, cx), (sy, cy), (sz, cz) = ((math.sin(math.radians(a)), math.cos(math.radians(a))) for a in turn)
    x = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    y = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    z = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1.0]])
    return y @ x @ z


def angles(r: np.ndarray, near=(0.0, 0.0, 0.0)) -> list[float]:
    """Al revés, y lo más cerca posible de `near`: pasar de 350° a 370° no es volver a 10°."""
    x = math.asin(max(-1.0, min(1.0, -r[1, 2])))
    if abs(r[1, 2]) > 1 - 1e-9:                                                # mirando al techo: la vuelta y el lado son lo mismo
        z = math.radians(near[2])
        s = 1 if x > 0 else -1
        y = math.atan2(s * r[0, 1], r[0, 0]) + s * z
    else:
        y, z = math.atan2(r[0, 2], r[2, 2]), math.atan2(r[1, 0], r[1, 1])
    best = None
    for v in ((x, y, z), (math.pi - x, y + math.pi, z + math.pi)):
        v = [math.degrees(a) for a in v]
        v = [a + 360 * round((n - a) / 360) for a, n in zip(v, near)]
        far = sum(abs(a - n) for a, n in zip(v, near))
        if best is None or far < best[0] - 1e-6:
            best = far, v
    return [0.0 if abs(a) < 1e-9 else round(a, 6) for a in best[1]]


def _shift(v) -> np.ndarray:
    m = np.eye(4)
    m[:3, 3] = v
    return m


def _wide(m) -> np.ndarray:
    out = np.eye(4)
    out[:3, :3] = m
    return out


def _moved(w: np.ndarray, c: np.ndarray, v: dict) -> np.ndarray:
    """Dónde queda en el mundo lo que en reposo está en `w`, con su centro en `c`."""
    p = np.linalg.inv(w) @ [*c, 1.0]
    grow = _shift(p[:3]) @ np.diag([*v["size"], 1.0]) @ _shift(-p[:3])
    return _shift(c + v["at"]) @ _wide(rotation(v["turn"])) @ _shift(-c) @ w @ grow


def pushed(doc: dict, t) -> dict:
    """{objeto: cuánto lo han movido los motores a esa hora}."""
    run = {tr["on"]: value(tr, t)["amount"] for tr in doc["tracks"] if tr["what"] == "motor"}
    if not any(run.values()):
        return {}
    import engineering.mech as X
    return X.matrices(doc, run)


def limbs(doc: dict, nid: str, t) -> dict:
    """La postura de una figura a esa hora: {hueso: giros, "move": [mm]}."""
    out = {}
    for tr in doc["tracks"]:
        if tr["what"] == "bone" and limb(tr["on"])[0] == nid:
            v, b = value(tr, t), limb(tr["on"])[1]
            out[b] = v["turn"]
            if b == "hips" and any(v["at"]):
                out["move"] = v["at"]
    return out


def pose(doc: dict, sc: dict, t, still: str = "") -> dict:
    """La escena a esa hora. `sc` = la de reposo (`scene_doc.resolve`); no se toca. `still` = la figura que se deja sin postura (al colocar sus huesos)."""
    if not doc["tracks"]:
        return sc
    t = M.T(t)
    bent = [R.bent(sc, nid, rig, limbs(doc, nid, t)) for nid, rig in (doc.get("rigs") or {}).items() if nid != still and SC.node(sc, nid) is not None]
    sc = _placed(doc, sc, t)
    for meshes, on in bent:                                                    # lo último: dónde está cada objeto se cuenta con la figura en reposo
        if on:
            sc = {**sc, "meshes": {**sc["meshes"], **meshes}, "nodes": [{**n, "mesh": on[n["id"]]} if n["id"] in on else n for n in sc["nodes"]]}
    return sc


def _placed(doc: dict, sc: dict, t: F) -> dict:
    obj = {tr["on"]: value(tr, t) for tr in doc["tracks"] if tr["what"] == "object"}
    lit = {tr["on"]: value(tr, t)["level"] for tr in doc["tracks"] if tr["what"] == "light"}
    nodes = sc["nodes"]
    by = pushed(doc, t)
    if by:                                                                     # primero el mecanismo, y encima lo que se mueva a mano
        nodes = [{**n, "matrix": (by[n["id"]] @ np.asarray(n["matrix"], float)).tolist()} if n["id"] in by else dict(n) for n in nodes]
        sc = {**sc, "nodes": nodes}
    if obj:
        wm = SC.world_matrices(sc)
        nodes = []
        for n in sc["nodes"]:
            v = obj.get(n["id"])
            c = C.center(sc, n["id"]) if v and v != STILL else None
            if c is None:
                nodes.append(dict(n))
                continue
            up = wm.get(n.get("parent"))
            m = _moved(np.asarray(wm[n["id"]], float), c, v)
            nodes.append({**n, "matrix": (m if up is None else np.linalg.inv(up) @ m).tolist()})
    out = {**sc, "nodes": nodes}
    if lit:
        out["lights"] = [_lit(li, lit.get(li["id"])) for li in sc["lights"]]
    return out


def _lit(li: dict, level: float | None) -> dict:
    if level is None or level == 1:
        return li
    return {**li, "on": False} if level < 1e-3 else {**li, "ev": li["ev"] + math.log2(level)}


def path(doc: dict, sc: dict, tr: dict, n: int = 32) -> np.ndarray | None:
    """Por dónde pasa el centro de un objeto, en mm; None si no cambia de sitio."""
    if tr["what"] != "object" or all(k["at"] == tr["keys"][0]["at"] for k in tr["keys"]):
        return None
    c = C.center(pose({**doc, "tracks": [q for q in doc["tracks"] if q is not tr]}, sc, tr["keys"][0]["t"]), tr["on"])
    a, b = tr["keys"][0]["t"], tr["keys"][-1]["t"]
    return None if c is None else np.array([c + value(tr, a + (b - a) * F(i, n))["at"] for i in range(n + 1)])


# ------------------------------------------------------------------ cambiar
def _new(doc: dict, on: str, what: str, move: str) -> dict:
    have = {r["id"] for r in doc["scene"]["lights" if what == "light" else "nodes"]}
    if (limb(on)[0] if what == "bone" else on) not in have:
        raise M.CinemaError("Eso ya no está en la escena.")
    tr = track(doc, on)
    if tr is None:
        tr = {"id": M.new_id(), "on": on, "what": what, "move": move, "keys": []}
        doc["tracks"].append(tr)
    if tr["what"] != what:
        raise M.CinemaError("Esa pieza la mueve un motor. Quítalo antes para moverla a mano.")
    tr["move"] = move
    return tr


def _put(doc: dict, tr: dict, t, **v) -> dict:
    """El punto de esa hora, nuevo o el que había, con esos valores."""
    t = max(F(0), M.snap(doc, t))
    if tr.get("until") and t > tr["keys"][0]["t"]:                             # lo que se repite se cambia en su primera vuelta
        t = M.snap(doc, turn_time(tr, t))
    k = next((k for k in tr["keys"] if k["t"] == t), None)
    if k is None:
        was = value(tr, t) if tr["keys"] else {}
        k = clean_key({"t": t, **M.clone(was)}, tr["what"])
        tr["keys"] = sorted([*tr["keys"], k], key=lambda q: q["t"])
    k.update(clean_key({**k, **v}, tr["what"]))
    if tr.get("until") and k in (tr["keys"][0], tr["keys"][-1]):               # donde acaba una vuelta empieza la siguiente
        for o in (tr["keys"][0], tr["keys"][-1]):
            o.update({n: M.clone(k[n]) for n in VALUES.get(tr["what"], tuple(STILL))})
    return k


def set_move(doc: dict, sc: dict, on: str, move: str, t0, t1, way: int = 1, amount: float | None = None) -> dict:
    """Un movimiento ya hecho, entre esas dos horas. `amount`: grados en «Girar», mm en «Desplazar» y «Subir». «A mano» deja los puntos como están."""
    if move not in MOVES:
        raise M.CinemaError("Ese movimiento no existe.")
    tr = _new(doc, on, "object", move)
    if move == "hand":
        if not tr["keys"]:
            _put(doc, tr, t0)
        return tr
    tr["keys"] = []
    tr.pop("until", None)
    t0, t1 = M.snap(doc, t0), M.snap(doc, t1)
    t1 = max(t1, t0 + M.frame_dur(doc))
    if move in LOOPS:
        return _loop(doc, sc, tr, move, t0, t1, amount)
    amount = (usual(sc, on, move) if amount is None else amount) * way
    a, b = {"turn": (STILL, {**STILL, "turn": [0.0, amount, 0.0]}), "slide": (STILL, {**STILL, "at": [amount, 0.0, 0.0]}),
            "lift": (STILL, {**STILL, "at": [0.0, amount, 0.0]}), "show": ({**STILL, "size": [TINY] * 3}, STILL)}[move]
    if move == "show" and way < 0:
        a, b = b, a
    _put(doc, tr, t0, **M.clone(a), ease="linear" if move == "turn" else "smooth")
    _put(doc, tr, t1, **M.clone(b))
    return tr


def _loop(doc: dict, sc: dict, tr: dict, move: str, t0: F, t1: F, much: float | None, every: float = 0) -> dict:
    """Una vuelta de algo que se repite, y hasta cuándo. `much`: mm al flotar, botar o vibrar; grados al balancear."""
    one, a = M.frame_dur(doc), usual(sc, tr["on"], move) if much is None else much
    n = max(4, round(F(every or LOOPS[move]).limit_denominator(1000) / one))
    rows = {"float": ((0, 0, 0, 0), (.5, a, 0, 0)), "bounce": ((0, 0, 0, 0), (.5, a, 0, 0)), "sway": ((0, 0, 0, 0), (.25, 0, 0, a), (.5, 0, 0, 0), (.75, 0, 0, -a)),
            "shake": ((0, 0, 0, 0), (.25, a * .6, a, 0), (.5, -a * .5, -a * .3, 0), (.75, a * .2, -a, 0))}[move]
    for i, (f, y, x, z) in enumerate((*rows, (1, *rows[0][1:]))):
        ease = "linear" if move == "shake" else (([1 / 3, 2 / 3, 2 / 3, 1.0], [1 / 3, 0.0, 2 / 3, 1 / 3])[i % 2] if move == "bounce" else "smooth")      # al botar sube frenando y cae cogiendo velocidad
        if move == "sway":
            ease = ([.33, .52, .64, 1.0], [.36, 0.0, .67, .48])[i % 2]         # deprisa en el centro y despacio en las puntas
        _put(doc, tr, t0 + one * round(n * f), at=[x, y, 0.0], turn=[0.0, 0.0, z], ease=ease)
    last = tr["keys"][-1]["t"]
    if t1 > last:
        tr["until"] = t1
    return tr


def set_loop(doc: dict, sc: dict, on: str, much: float | None = None, every: float | None = None) -> None:
    """Más grande, o más deprisa, en las mismas horas."""
    tr = track(doc, on)
    if tr is None or tr["move"] not in LOOPS:
        raise M.CinemaError("Ese movimiento está hecho a mano: cambia sus puntos.")
    now, a, z = loop_of(tr), tr["keys"][0]["t"], end(tr)
    tr["keys"] = []
    tr.pop("until", None)
    _loop(doc, sc, tr, tr["move"], a, z, now[0] if much is None else much, now[1] if every is None else every)


def loop_of(tr: dict) -> tuple[float, float]:
    """(cuánto, segundos de una vuelta) de un movimiento que se repite."""
    ks = tr["keys"]
    much = {"sway": lambda: ks[1]["turn"][2], "shake": lambda: ks[1]["at"][0]}.get(tr["move"], lambda: ks[1]["at"][1])()
    return abs(much), float(ks[-1]["t"] - ks[0]["t"])


def usual(sc: dict, on: str, move: str) -> float:
    """De fábrica: una vuelta entera; o moverse vez y media su ancho, o su alto."""
    if move in ("turn", "sway"):
        return 360.0 if move == "turn" else 12.0
    b = C.box(sc, on)
    if b is None or move == "show":
        return 100.0
    if move in LOOPS:
        v = float((b[1] - b[0])[1])
        return float(f"{max(.1, v * {'float': .08, 'bounce': .4, 'shake': .015}[move]):.2g}")
    v = float((b[1] - b[0])[0 if move == "slide" else 1]) * 1.5
    return float(f"{max(1.0, v):.2g}")


def amount(tr: dict) -> tuple[int, float] | None:
    """(sentido, cuánto) de un movimiento ya hecho; None si se ha cambiado a mano."""
    if tr["what"] != "object" or tr["move"] == "hand" or tr["move"] in LOOPS or len(tr["keys"]) < 2:
        return None
    a, b = tr["keys"][0], tr["keys"][-1]
    v = {"turn": lambda: b["turn"][1] - a["turn"][1], "slide": lambda: b["at"][0] - a["at"][0], "lift": lambda: b["at"][1] - a["at"][1],
         "show": lambda: b["size"][0] - a["size"][0]}[tr["move"]]()
    return (-1 if v < 0 else 1), abs(v)


def set_amount(doc: dict, on: str, value_: float) -> None:
    """Más o menos vueltas o distancia, con los mismos tiempos."""
    tr = track(doc, on)
    got = tr and amount(tr)
    if not got or tr["move"] == "show":
        raise M.CinemaError("Ese movimiento está hecho a mano: cambia sus puntos.")
    n, i = ("turn", 1) if tr["move"] == "turn" else ("at", 0 if tr["move"] == "slide" else 1)
    tr["keys"][-1][n][i] = tr["keys"][0][n][i] + got[0] * abs(float(value_))


def set_pose(doc: dict, sc: dict, nid: str, t, matrix) -> dict | None:
    """El objeto, colocado así a esa hora (`matrix` = la suya, dentro de donde esté). Sin recorrido se cambia su sitio y no hay punto."""
    tr, by = track(doc, nid), pushed(doc, t)
    if tr is not None and tr["what"] == "motor":
        raise M.CinemaError("Esa pieza la mueve un motor. Quítalo antes para moverla a mano.")
    if nid in by:                                                              # lo que ya la había movido el mecanismo no es cosa de la mano
        matrix = np.linalg.inv(by[nid]) @ np.asarray(matrix, float) if tr is None else matrix
    if tr is None:
        import cinematics.bring as BR
        BR.place(doc, nid, matrix)
        return None
    if by:
        sc = pose({**doc, "tracks": [q for q in doc["tracks"] if q["what"] == "motor"]}, sc, t)
    rest = SC.node(sc, nid)
    wm, c = SC.world_matrices(sc), C.center(sc, nid)
    # dentro de algo que también se mueve, lo que cuenta es lo que se mueve él dentro
    up = np.asarray(wm.get(rest.get("parent"), np.eye(4)), float)
    w, m = np.asarray(wm[nid], float), up @ np.asarray(matrix, float)
    size = np.linalg.norm(m[:3, :3], axis=0) / np.linalg.norm(w[:3, :3], axis=0)
    r = m[:3, :3] @ np.linalg.inv(w[:3, :3] @ np.diag(size))
    was = value(tr, t)
    turn = angles(r, was["turn"])
    at = (m @ np.linalg.inv(w) @ [*c, 1.0])[:3] - c
    k = _put(doc, tr, t, at=[round(float(v), 6) for v in at], turn=turn, size=[round(float(v), 6) for v in size])
    tr["move"] = "hand"
    return k


def add_key(doc: dict, sc: dict, on: str, t) -> dict:
    """Un punto a esa hora, tal como está."""
    what = "light" if any(li["id"] == on for li in doc["scene"]["lights"]) else "bone" if limb(on)[0] in (doc.get("rigs") or {}) else "object"
    tr = track(doc, on) or _new(doc, on, what, "hand")
    k = _put(doc, tr, t)
    tr["move"] = "hand"
    return k


def find_key(doc: dict, tid: str, kid: str) -> tuple[dict, dict]:
    tr = next((tr for tr in doc["tracks"] if tr["id"] == tid), None)
    k = next((k for k in tr["keys"] if k["id"] == kid), None) if tr else None
    if k is None:
        raise M.CinemaError("Ese punto ya no está.")
    return tr, k


def move_key(doc: dict, tid: str, kid: str, t) -> None:
    """Un punto a otra hora, sin saltarse a los de al lado ni salirse del rodaje."""
    tr, k = find_key(doc, tid, kid)
    i, one = tr["keys"].index(k), M.frame_dur(doc)
    lo = tr["keys"][i - 1]["t"] + one if i else F(0)
    hi = tr["keys"][i + 1]["t"] - one if i + 1 < len(tr["keys"]) else max(M.duration(doc), k["t"])
    k["t"] = min(hi, max(lo, M.snap(doc, t)))
    if tr["what"] == "object" and tr["move"] in LOOPS:
        tr["move"] = "hand"
    _by_hand(doc, limb(tr["on"])[0])


def move_track(doc: dict, tid: str, by) -> None:
    """Todo el recorrido antes o después."""
    tr = next(tr for tr in doc["tracks"] if tr["id"] == tid)
    a, b = tr["keys"][0]["t"], end(tr)
    by = min(max(M.snap(doc, a + by) - a, -a), max(F(0), M.duration(doc) - b))
    for k in tr["keys"]:
        k["t"] += by
    if tr.get("until"):
        tr["until"] += by


def remove_key(doc: dict, tid: str, kid: str) -> None:
    tr, k = find_key(doc, tid, kid)
    tr["keys"].remove(k)
    tr["move"] = "hand"
    _by_hand(doc, limb(tr["on"])[0])
    if len(tr["keys"]) < 2:
        tr.pop("until", None)
    if not tr["keys"]:
        doc["tracks"].remove(tr)


def remove(doc: dict, on: str) -> None:
    doc["tracks"] = [tr for tr in doc["tracks"] if tr["on"] != on]


def set_ease(doc: dict, on: str, ease, kid: str = "") -> None:
    """La curva desde ese punto hasta el siguiente, o la de todo el recorrido."""
    for k in track(doc, on)["keys"]:
        if not kid or k["id"] == kid:
            k["ease"] = MV.clean_ease(ease)


def switch(doc: dict, on: str, t, yes: bool) -> dict:
    """La luz se enciende o se apaga a esa hora, en un momento. Antes, al revés."""
    tr = _new(doc, on, "light", "on" if yes else "off")
    t = M.snap(doc, t)
    was = value(tr, t)["level"] if tr["keys"] else (0.0 if yes else 1.0)
    alone = not tr["keys"]
    tr["keys"] = [k for k in tr["keys"] if not t <= k["t"] <= t + FADE]
    _put(doc, tr, t, level=was)
    _put(doc, tr, t + FADE, level=1.0 if yes else 0.0)
    if not alone:
        tr["move"] = "hand"
    return tr


# ------------------------------------------------------------------ motores (`engineering.mech`)
def set_motor(doc: dict, on: str, t0, t1, speed: float | None = None, way: int = 1) -> dict:
    """Un motor en esa pieza entre esas horas, a velocidad constante (vueltas por minuto, o mm por segundo). Sin velocidad, la de fábrica, o la que
    llega justo a su tope."""
    import engineering.mech as X
    got, d = X.find(doc, on), X.driver_of(doc, on)
    if d is None:
        raise M.CinemaError("Esa pieza no tiene por dónde moverse: sus uniones de Forms no la dejan, o está suelta del todo.")
    mine = X.moved(got[2], d["id"])
    for tr in doc["tracks"]:
        two = X.find(doc, tr["on"]) if tr["what"] == "motor" and tr["on"] != on else None
        if two and two[0] == got[0] and mine & X.moved(two[2], X.driver_of(doc, tr["on"])["id"]):
            raise M.CinemaError(f"Ya la mueve el motor de «{name(doc, tr)}». Quita ese antes.")
    if track(doc, on) is not None and track(doc, on)["what"] != "motor":
        raise M.CinemaError("Ese objeto ya se mueve a mano. Quita ese movimiento antes de ponerle un motor.")
    t0, t1 = M.snap(doc, t0), M.snap(doc, t1)
    t1 = max(t1, t0 + M.frame_dur(doc))
    ends = [v for v in (d["hi"], d["lo"]) if v]
    if speed is None and ends:
        total = max(ends, key=abs)
    else:
        total = way * per_second(d, X.SPEED[d["kind"]] if speed is None else abs(speed)) * float(t1 - t0)
    tr = _new(doc, on, "motor", "motor")
    tr["keys"] = []
    _put(doc, tr, t0, amount=0.0, ease="linear")
    _put(doc, tr, t1, amount=total, ease="linear")
    return tr


def per_second(d: dict, speed: float) -> float:
    """Grados por segundo desde vueltas por minuto; los mm, tal cual."""
    return speed * 6 if d["kind"] == "turn" else speed


def motor(doc: dict, tr: dict) -> dict | None:
    """{"way", "speed", "unit", "kind", "ends"} de un motor a velocidad constante; `speed` None si se ha hecho a mano."""
    import engineering.mech as X
    d = X.driver_of(doc, tr["on"])
    if d is None:
        return None
    a, b = tr["keys"][0], tr["keys"][-1]
    dur, total = float(b["t"] - a["t"]), b["amount"] - a["amount"]
    flat = tr["move"] == "motor" and dur > 0
    return {"way": -1 if total < 0 else 1, "speed": abs(total) / dur / (6 if d["kind"] == "turn" else 1) if flat else None, "unit": "rpm" if d["kind"] == "turn" else "mm/s",
            "kind": d["kind"], "ends": (d["lo"], d["hi"])}


def say_speed(doc: dict, tr: dict) -> str:
    m = motor(doc, tr)
    return "parado" if m is None or not m["speed"] else f"{m['speed']:.3g} {m['unit']}".replace(".", ",")


def set_speed(doc: dict, on: str, speed: float, way: int) -> None:
    """Más deprisa o al otro lado, en las mismas horas."""
    tr = track(doc, on)
    set_motor(doc, on, tr["keys"][0]["t"], tr["keys"][-1]["t"], speed, way)


def stops(doc: dict, tr: dict) -> tuple | None:
    """(hora, cuánto) en que un motor llega a donde ya no puede más. None si no llega."""
    import engineering.mech as X
    got, d = X.find(doc, tr["on"]), X.driver_of(doc, tr["on"])
    if d is None:
        return None
    a, one = tr["keys"][0]["t"], M.frame_dur(doc)
    asks = [value(tr, a + one * i)["amount"] for i in range(round((tr["keys"][-1]["t"] - a) / one) + 1)]
    ends = [(want, got[2].at(d["id"], want)[1]) for want in (max(asks), min(asks)) if want]
    for i, ask in enumerate(asks):
        for want, end in ends:
            if abs(end - want) > 1e-3 * max(1.0, abs(want)) and ask * want > 0 and abs(ask) > abs(end) + 1e-6:
                return a + one * i, end
    return None


# ------------------------------------------------------------------ cuando cambian los planos
def follow(doc: dict, was: list[dict]) -> None:
    """Los planos han cambiado de sitio o de duración (`was` = cómo estaban): lo que pasaba durante un plano sigue pasando en él."""
    if not doc["tracks"]:
        return
    now, at = {}, F(0)
    for s in doc["shots"]:
        now[s["id"]] = (at, s["dur"])
        at += s["dur"]
    total, old, end = at, [], F(0)
    for s in was:
        old.append((s["id"], end, s["dur"]))
        end += s["dur"]
    if not old:
        return
    for tr in list(doc["tracks"]):
        if tr.get("until"):                                                    # lo que se repite conserva su ritmo: cambia cuándo empieza y hasta cuándo
            was_at = tr["keys"][0]["t"]
            j = next((j for j, (_i, a, d) in enumerate(old) if was_at < a + d), len(old) - 1)
            sid, a, d = old[j]
            if sid not in now:
                doc["tracks"].remove(tr)
                continue
            at0 = M.snap(doc, now[sid][0] + (was_at - a) * now[sid][1] / d)
            z = next((j for j, (_i, a2, d2) in enumerate(old) if tr["until"] <= a2 + d2), len(old) - 1)
            zid, a2, d2 = old[z]
            to = now[zid][0] + (tr["until"] - a2) * now[zid][1] / d2 if zid in now else now[sid][0] + now[sid][1]
            long = tr["keys"][-1]["t"] - was_at
            for k in tr["keys"]:
                k["t"] += at0 - was_at
            tr["until"] = max(M.snap(doc, to), at0 + long)
            if tr["until"] == at0 + long:
                tr.pop("until")
            continue
        keep, gone = {}, 0
        for i, k in enumerate(tr["keys"]):
            t = k["t"]
            if t > end:                                                        # más allá del final
                keep.setdefault(total + (t - end), k)
                continue
            j = next((j for j, (_i, a, d) in enumerate(old) if t < a + d), len(old) - 1)
            if t == old[j][1] and j and i and tr["keys"][i - 1]["t"] >= old[j - 1][1]:      # justo en el corte: acaba con el de antes
                j -= 1
            sid, a, d = old[j]
            if sid in now:
                keep.setdefault(M.snap(doc, now[sid][0] + (t - a) * now[sid][1] / d), k)
                continue
            gone += 1                                                          # ese plano ya no está: donde estaba, si algo queda del recorrido
            keep.setdefault(next((now[i2][0] for i2, _a, _d in old[j:] if i2 in now), total), k)
        for t, k in keep.items():
            k["t"] = t
        tr["keys"] = [keep[t] for t in sorted(keep)] if gone < len(tr["keys"]) else []
        if not tr["keys"]:
            doc["tracks"].remove(tr)


# ------------------------------------------------------------------ figuras con esqueleto (`cinematics.rig`)
def bones(doc: dict, nid: str) -> list[dict]:
    """Los recorridos de los huesos de una figura."""
    return [tr for tr in doc["tracks"] if tr["what"] == "bone" and limb(tr["on"])[0] == nid]


def hours(doc: dict, nid: str) -> list[F]:
    """Las horas en que algún hueso tiene un punto."""
    return sorted({k["t"] for tr in bones(doc, nid) for k in tr["keys"]})


def set_rig(doc: dict, nid: str, rig: dict | None) -> None:
    """El esqueleto de una figura, o ninguno: entonces se van también sus posturas."""
    if rig is None:
        doc.get("rigs", {}).pop(nid, None)
        doc["tracks"] = [tr for tr in doc["tracks"] if tr["what"] != "bone" or limb(tr["on"])[0] != nid]
    else:
        doc.setdefault("rigs", {})[nid] = rig


def set_limbs(doc: dict, nid: str, t, pose_: dict) -> None:
    """La figura en esa postura a esa hora: un punto en cada hueso que cambia. El que se mueve por primera vez estaba recto en los puntos de antes y de después."""
    t = max(F(0), M.snap(doc, t))
    now, all_ = limbs(doc, nid, t), hours(doc, nid)
    before, after = max((h for h in all_ if h < t), default=None), min((h for h in all_ if h > t), default=None)
    _by_hand(doc, nid)
    for b in R.ORDER:
        turn = pose_.get(b, now.get(b, STILL["turn"]))
        move = pose_.get("move", now.get("move", STILL["at"])) if b == "hips" else STILL["at"]
        tr = track(doc, f"{nid}/{b}")
        if tr is None:
            if max(map(abs, turn)) < .05 and max(map(abs, move)) < 1e-3:
                continue
            tr = _new(doc, f"{nid}/{b}", "bone", "hand")
            for h in (before, after):
                if h is not None:
                    _put(doc, tr, h, turn=[0.0] * 3, at=[0.0] * 3)
        was = value(tr, t)["turn"] if tr["keys"] else STILL["turn"]
        _put(doc, tr, t, turn=near(turn, was), at=list(move))


def near(turn, was) -> list[float]:
    """Los mismos giros, por el camino corto desde los de antes."""
    x, z, y = map(float, turn)
    best = min((([x + 360 * round((was[0] - x) / 360), z + 360 * round((was[1] - z) / 360), y + 360 * round((was[2] - y) / 360)])
                for x, z, y in ((x, z, y), (x + 180, 180 - z, y + 180))), key=lambda v: sum(abs(a - b) for a, b in zip(v, was)))
    return [round(v, 4) + 0.0 for v in best]


def clear_hour(doc: dict, nid: str, t) -> None:
    """Quita la postura de esa hora."""
    t = M.snap(doc, t)
    for tr in bones(doc, nid):
        k = next((k for k in tr["keys"] if k["t"] == t), None)
        if k:
            remove_key(doc, tr["id"], k["id"])
    _by_hand(doc, nid)


def _by_hand(doc: dict, nid: str) -> None:
    """Lo que se ha tocado a mano ya no es el movimiento preparado."""
    (doc.get("rigs") or {}).get(nid, {}).pop("move", None)


def clear_figure(doc: dict, nid: str) -> None:
    """Fuera las posturas y el movimiento de una figura; el esqueleto se queda."""
    rig = doc["rigs"][nid]
    if (rig.get("move") or {}).get("go"):
        remove(doc, nid)
    rig.pop("move", None)
    doc["tracks"] = [tr for tr in doc["tracks"] if tr not in bones(doc, nid)]


def set_cycle(doc: dict, sc: dict, nid: str, kind: str, t0, t1, every: float | None = None, much: float = 1.0, go: bool = False) -> None:
    """Un movimiento ya hecho que se repite entre esas horas: sustituye a las posturas de la figura. `go`: al andar, avanza de verdad."""
    import cinematics.poses as P
    rig, one = doc["rigs"][nid], M.frame_dur(doc)
    t0, t1 = M.snap(doc, t0), M.snap(doc, t1)
    every = P.CYCLES[kind][1] if every is None else every
    n = max(P.STEPS, round(F(every).limit_denominator(1000) / one))
    if go and track(doc, nid) is not None and not (rig.get("move") or {}).get("go"):
        raise M.CinemaError("Esta figura ya se mueve por la escena. Quita ese movimiento antes de que avance andando.")
    clear_figure(doc, nid)
    rows = P.cycle(rig, kind, much)
    rows = {t0 + one * round(n * f): p for f, p in rows}
    for b in R.ORDER:
        vs = [(t, p.get(b, STILL["turn"]), p.get("move", STILL["at"]) if b == "hips" else STILL["at"]) for t, p in sorted(rows.items())]
        if all(max(map(abs, v)) < .05 and max(map(abs, m)) < 1e-3 for _t, v, m in vs):
            continue
        tr = _new(doc, f"{nid}/{b}", "bone", "hand")
        was = STILL["turn"]
        for t, v, m in vs:
            was = near(v, was)
            tr["keys"].append(clean_key({"t": t, "turn": was, "at": list(m), "ease": "linear" if kind == "walk" else "smooth"}, "bone"))
        if t1 > t0 + one * n:
            tr["until"] = t1
    rig["move"] = {"kind": kind, "every": float(one * n), "much": much, "go": bool(go), "from": str(t0), "to": str(t1)}
    if go and kind == "walk":
        w = np.asarray(SC.world_matrices(sc)[nid], float)[:3, :3]
        far = w @ [0, 0, P.pace(rig, much)] * float((max(t1, t0 + one * n) - t0) / (one * n))
        tr = _new(doc, nid, "object", "hand")
        _put(doc, tr, t0, ease="linear")
        _put(doc, tr, max(t1, t0 + one * n), at=[float(v) for v in far], ease="linear")

"""Mover objetos y luces en el tiempo (sin Qt).

    recorrido = {id, on, what: "object" | "light" | "motor", move, keys: [punto]}          uno por objeto o luz, en `doc["tracks"]`
      punto de un objeto   {id, t, at: [mm], turn: [grados], size: [veces], ease}     lo que se aparta de su sitio, en los ejes del mundo; gira y crece
                                                                                    desde el centro del objeto
      punto de una luz     {id, t, level, ease}                                     0 = apagada, 1 = como en Luces
      punto de un motor    {id, t, amount, ease}                                    grados o mm desde como llegó de FORMS (`engineering.mech`)
      ease                 la curva hasta el punto siguiente (`motion.moves`)

`t` es la hora en el rodaje entero, no en un plano: un objeto se sigue moviendo aunque cambie el plano. Los giros son grados y no posturas, así que dos
vueltas son dos vueltas. El sitio de partida es el de la escena: moverlo ahí mueve todo su recorrido.

`pose(doc, sc, t)` = la escena en ese instante; la geometría no se copia."""
from __future__ import annotations

import math
from fractions import Fraction as F

import numpy as np

import cinematics.camera as C
import cinematics.model as M
import motion.moves as MV
from render3d import scene as SC

MOVES = {"turn": "Girar", "slide": "Desplazar", "lift": "Subir", "show": "Aparecer", "hand": "A mano"}
LIGHTS = {"on": "Encender", "off": "Apagar", "hand": "A mano"}
MOTORS = {"motor": "Motor", "hand": "A mano"}
NAMES = {"object": MOVES, "light": LIGHTS, "motor": MOTORS}
FADE = F(2, 5)                                     # lo que tarda una luz
TINY = .001                                        # el tamaño más pequeño: con cero, el objeto no se podría deshacer
STILL = {"at": [0.0, 0.0, 0.0], "turn": [0.0, 0.0, 0.0], "size": [1.0, 1.0, 1.0]}


VALUES = {"light": ("level",), "motor": ("amount",)}


def clean_key(k: dict, what: str) -> dict:
    out = {**k, "id": str(k.get("id") or M.new_id()), "t": max(F(0), M._time(k.get("t"), 0)), "ease": MV.clean_ease(k.get("ease"))}
    if what == "motor":
        out["amount"] = M._num(k.get("amount"), 0.0)
        return out
    if what == "light":
        out["level"] = min(8.0, max(0.0, M._num(k.get("level"), 1.0)))
        return out
    for n, d in STILL.items():
        v = k.get(n) if isinstance(k.get(n), (list, tuple)) and len(k.get(n)) == 3 else d
        out[n] = [M._num(x, y) for x, y in zip(v, d)]
    out["size"] = [min(1000.0, max(TINY, v)) for v in out["size"]]
    return out


def clean(tracks, nodes: set, lights: set) -> list[dict]:
    """Los recorridos que valen; uno por objeto o luz, y nunca el de algo que ya no está."""
    out, seen = [], set()
    for tr in tracks if isinstance(tracks, list) else []:
        if not isinstance(tr, dict) or not isinstance(tr.get("keys"), list):
            continue
        what = tr.get("what") if tr.get("what") in ("light", "motor") else "object"
        on = tr.get("on")
        if on in seen or on not in (lights if what == "light" else nodes):
            continue
        keys = {k["t"]: k for k in (clean_key(k, what) for k in tr["keys"] if isinstance(k, dict))}
        if not keys:
            continue
        seen.add(on)
        ids = set()
        for k in keys.values():
            k["id"] = M.new_id() if k["id"] in ids else k["id"]
            ids.add(k["id"])
        out.append({**tr, "id": str(tr.get("id") or M.new_id()), "on": on, "what": what, "move": tr.get("move") if tr.get("move") in NAMES[what] else "hand",
                    "keys": [keys[t] for t in sorted(keys)]})
    return out


# ------------------------------------------------------------------ mirar
def track(doc: dict, on: str) -> dict | None:
    return next((tr for tr in doc["tracks"] if tr["on"] == on), None)


def name(doc: dict, tr: dict) -> str:
    rows = doc["scene"]["lights" if tr["what"] == "light" else "nodes"]
    return next((r["name"] for r in rows if r["id"] == tr["on"]), "")


def words(doc: dict, tr: dict) -> str:
    if tr["what"] == "motor" and tr["move"] == "motor":
        return f"Motor · {say_speed(doc, tr)}"
    return NAMES[tr["what"]][tr["move"]] if tr["move"] != "hand" else f"{len(tr['keys'])} punto{'s' * (len(tr['keys']) != 1)}"


def _mix(a, b, u: float):
    return [x + (y - x) * u for x, y in zip(a, b)] if isinstance(a, list) else a + (b - a) * u


def value(tr: dict, t) -> dict:
    """Cómo está a esa hora: antes del primer punto, como en él; después del último, igual."""
    ks, t = tr["keys"], M.T(t)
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


def pose(doc: dict, sc: dict, t) -> dict:
    """La escena a esa hora. `sc` = la de reposo (`scene_doc.resolve`); no se toca."""
    if not doc["tracks"]:
        return sc
    t = M.T(t)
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
    if on not in have:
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
    k = next((k for k in tr["keys"] if k["t"] == t), None)
    if k is None:
        was = value(tr, t) if tr["keys"] else {}
        k = clean_key({"t": t, **M.clone(was)}, tr["what"])
        tr["keys"] = sorted([*tr["keys"], k], key=lambda q: q["t"])
    k.update(clean_key({**k, **v}, tr["what"]))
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
    t0, t1 = M.snap(doc, t0), M.snap(doc, t1)
    t1 = max(t1, t0 + M.frame_dur(doc))
    amount = (usual(sc, on, move) if amount is None else amount) * way
    a, b = {"turn": (STILL, {**STILL, "turn": [0.0, amount, 0.0]}), "slide": (STILL, {**STILL, "at": [amount, 0.0, 0.0]}),
            "lift": (STILL, {**STILL, "at": [0.0, amount, 0.0]}), "show": ({**STILL, "size": [TINY] * 3}, STILL)}[move]
    if move == "show" and way < 0:
        a, b = b, a
    _put(doc, tr, t0, **M.clone(a), ease="linear" if move == "turn" else "smooth")
    _put(doc, tr, t1, **M.clone(b))
    return tr


def usual(sc: dict, on: str, move: str) -> float:
    """De fábrica: una vuelta entera; o moverse vez y media su ancho, o su alto."""
    if move == "turn":
        return 360.0
    b = C.box(sc, on)
    if b is None or move == "show":
        return 100.0
    v = float((b[1] - b[0])[0 if move == "slide" else 1]) * 1.5
    return float(f"{max(1.0, v):.2g}")


def amount(tr: dict) -> tuple[int, float] | None:
    """(sentido, cuánto) de un movimiento ya hecho; None si se ha cambiado a mano."""
    if tr["what"] != "object" or tr["move"] == "hand" or len(tr["keys"]) < 2:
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
    what = "light" if any(li["id"] == on for li in doc["scene"]["lights"]) else "object"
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


def move_track(doc: dict, tid: str, by) -> None:
    """Todo el recorrido antes o después."""
    tr = next(tr for tr in doc["tracks"] if tr["id"] == tid)
    a, b = tr["keys"][0]["t"], tr["keys"][-1]["t"]
    by = min(max(M.snap(doc, a + by) - a, -a), max(F(0), M.duration(doc) - b))
    for k in tr["keys"]:
        k["t"] += by


def remove_key(doc: dict, tid: str, kid: str) -> None:
    tr, k = find_key(doc, tid, kid)
    tr["keys"].remove(k)
    tr["move"] = "hand"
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

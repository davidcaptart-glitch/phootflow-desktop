"""Lo que se le hace a un proyecto de CINEMATICS (sin Qt). Cada función cambia el documento que recibe; `Editor` lo hace con deshacer."""
from __future__ import annotations

import math
from fractions import Fraction as F

import cinematics.anim as A
import cinematics.camera as C
import cinematics.model as M
import motion.moves as MV
import video.ops as VO
from render3d import shots as SH

CLOSER, ASIDE, TURN = .4, .45, 90.0               # de fábrica: cuánto se acerca, cuánto se va de lado (en anchos de imagen) y cuánto rodea


class Editor(VO.Editor):
    model = M


def _key(view: dict, focal: float = 50.0, fstop: float = 0.0, focus=None, t=0) -> dict:
    return M.clean_key({"id": M.new_id(), "t": t, "view": view, "focal": focal, "fstop": fstop, "focus": focus})


def _frames(doc: dict, t) -> F:
    """Un tiempo de plano, en imágenes enteras y dentro de lo que se admite."""
    return min(M.MAX_DUR, max(M.snap(doc, M.MIN_DUR), M.snap(doc, t)))


def _spans(doc: dict) -> list[dict]:
    """Cómo están los planos ahora, para llevar detrás lo que se mueve en ellos (`anim.follow`)."""
    return [{"id": s["id"], "dur": s["dur"]} for s in doc["shots"]]


# ------------------------------------------------------------------ planos
def add_shot(doc: dict, sc: dict, view: dict | None = None, after: str = "", name: str = "", focal: float = 50.0, dur=M.SHOT_DUR, take: dict | None = None) -> dict:
    """Un plano nuevo detrás de `after` (o al final). `view` = desde dónde se mira; sin ella, encuadra toda la escena. `take` = una toma de RENDER."""
    size = [doc["w"], doc["h"]]
    if take:
        t = SH.clean(take)
        SH.set_size(t, *size)
        name = name or t["name"]
    else:
        t = SH.new(sc, "", size, focal, view)
    s = {"id": M.new_id(), "name": name, "dur": _frames(doc, dur), "move": "still", "ease": "smooth", "aim": "", "focus_on": "", "look": M.clean_look(t),
         "keys": [_key(*(t[n] for n in M.LENS))]}
    was = _spans(doc)
    doc["shots"].insert(doc["shots"].index(M.find(doc, after)) + 1 if after else len(doc["shots"]), s)
    A.follow(doc, was)
    return s


def duplicate_shot(doc: dict, sid: str) -> dict:
    s = M.find(doc, sid)
    new = M.clone(s)
    new["id"] = M.new_id()
    for k in new["keys"]:
        k["id"] = M.new_id()
    was = _spans(doc)
    doc["shots"].insert(doc["shots"].index(s) + 1, new)
    A.follow(doc, was)
    return new


def remove_shot(doc: dict, sid: str) -> None:
    was = _spans(doc)
    doc["shots"].remove(M.find(doc, sid))
    A.follow(doc, was)


def place_shot(doc: dict, sid: str, at: int) -> None:
    """A otro sitio de la lista (0 = el primero)."""
    s, was = M.find(doc, sid), _spans(doc)
    doc["shots"].remove(s)
    doc["shots"].insert(min(len(doc["shots"]), max(0, at)), s)
    A.follow(doc, was)


def rename_shot(doc: dict, sid: str, name: str) -> None:
    M.find(doc, sid)["name"] = name.strip()[:120]


def set_dur(doc: dict, sid: str, dur) -> None:
    """Más largo o más corto: los puntos se reparten igual en el tiempo nuevo."""
    s, was = M.find(doc, sid), _spans(doc)
    new = _frames(doc, dur)
    k = new / s["dur"]
    s["dur"] = new
    _tidy(doc, s, [(q, q["t"] * k) for q in s["keys"]])
    A.follow(doc, was)


def _tidy(doc: dict, s: dict, rows: list) -> None:
    """Pone cada punto a su hora, en imágenes enteras y sin que dos caigan en la misma."""
    one, last = M.frame_dur(doc), None
    n = len(rows)
    for i, (k, t) in enumerate(rows):
        t = min(s["dur"] - one * (n - 1 - i) if k["t"] != s["dur"] or i < n - 1 else s["dur"], M.snap(doc, t))
        k["t"] = max(F(0) if last is None else last + one, t)
        last = k["t"]
    while s["keys"][-1]["t"] > s["dur"]:                      # no caben tantos en tan poco tiempo
        s["keys"].pop()


def set_ease(doc: dict, sid: str, ease) -> None:
    M.find(doc, sid)["ease"] = MV.clean_ease(ease)


def set_target(doc: dict, sid: str, **kw) -> None:
    """`aim` = a quién mira siempre; `focus_on` = quién sale nítido. «» = nadie."""
    have = {n["id"] for n in doc["scene"]["nodes"]}
    for k, v in kw.items():
        if k not in ("aim", "focus_on") or v and v not in have:
            raise M.CinemaError("Ese objeto ya no está en la escena.")
        M.find(doc, sid)[k] = v


def set_lens(doc: dict, sid: str, focal: float | None = None, fstop: float | None = None, kid: str = "") -> None:
    """El objetivo y el diafragma de todo el plano, o de un solo punto. Al cambiar de objetivo, lo que se mira queda del mismo tamaño."""
    s = M.find(doc, sid)
    for k in s["keys"]:
        if kid and k["id"] != kid:
            continue
        t = C.as_shot(doc, s, k)
        if focal is not None:
            SH.set_focal(t, focal)
        if fstop is not None:
            t["fstop"] = fstop
        t = SH.clean(t)
        k.update({n: t[n] for n in M.LENS})


def set_look(doc: dict, sid: str, **kw) -> None:
    s = M.find(doc, sid)
    s["look"] = M.clean_look({**s["look"], **kw})


def set_format(doc: dict, w: int, h: int) -> None:
    """La medida del vídeo. Lo que se veía en el centro de cada plano sigue viéndose."""
    for s in doc["shots"]:
        for k in s["keys"]:
            t = C.as_shot(doc, s, k)
            SH.set_size(t, w, h)
            k["view"] = t["view"]
    doc["w"], doc["h"] = int(w), int(h)


# ------------------------------------------------------------------ la cámara
def set_move(doc: dict, sid: str, move: str, target: str = "", way: int = 1) -> None:
    """Un movimiento ya hecho, desde donde está la cámara en su primer punto. «A mano» deja los puntos como están."""
    if move not in M.MOVES:
        raise M.CinemaError("Ese movimiento no existe.")
    s = M.find(doc, sid)
    first = s["keys"][0]
    if s["move"] == "side" and move != "hand" and len(s["keys"]) == 2:      # el encuadre de partida es el de en medio
        first = {**first, "view": {**first["view"], "target": [(a + b) / 2 for a, b in zip(first["view"]["target"], s["keys"][1]["view"]["target"])]}}
    if move != "hand":
        s["aim"] = target if move == "follow" else ""
        s["keys"] = [dict(first, t=F(0))]
    s["move"] = move
    if move in ("still", "follow", "hand"):
        return
    one = C.as_shot(doc, s, first)

    def stop(t, change) -> None:
        c = SH.camera(one)
        change(c)
        s["keys"].append({**M.clone(first), "id": M.new_id(), "t": M.snap(doc, t), "view": c.state(), "focus": None})

    if move == "in":
        stop(s["dur"], lambda c: setattr(c, "dist", c.dist * (1 - CLOSER if way > 0 else 1 / (1 - CLOSER))))
    elif move == "side":
        c = SH.camera(one)
        far = c.axes()[0] * 2 * c.half * doc["w"] / doc["h"] * ASIDE * way
        c.target = c.target - far / 2                                       # medio antes y medio después: lo que se mira no se sale
        s["keys"][0]["view"] = c.state()
        stop(s["dur"], lambda c: setattr(c, "target", c.target + far / 2))
    else:
        n = math.ceil(TURN / 45)
        for i in range(1, n + 1):
            stop(s["dur"] * F(i, n), lambda c, i=i: setattr(c, "yaw", c.yaw + TURN * way * i / n))
    _tidy(doc, s, [(k, k["t"]) for k in s["keys"]])


def set_view(doc: dict, sid: str, t, view: dict, sc: dict | None = None) -> dict:
    """La cámara, aquí en este instante. En un plano quieto se mueve ella; en uno con recorrido se corrige el punto de esa hora o se pone uno nuevo."""
    s = M.find(doc, sid)
    if len(s["keys"]) == 1 and s["move"] in ("still", "follow"):
        s["keys"][0]["view"] = view
        return s["keys"][0]
    return add_key(doc, sid, t, view, sc)


def add_key(doc: dict, sid: str, t, view: dict | None = None, sc: dict | None = None) -> dict:
    """Un punto de la cámara en esa hora del plano. Sin `view`, justo donde ya pasaba."""
    s = M.find(doc, sid)
    t = min(s["dur"], max(F(0), M.snap(doc, t)))
    was = C.look(doc, s, t, sc)
    k = next((k for k in s["keys"] if k["t"] == t), None)
    if k is None:
        k = _key(*(was[n] for n in M.LENS), t=t)
        s["keys"] = sorted([*s["keys"], k], key=lambda q: q["t"])
    if view is not None:
        k["view"] = view
        k["focus"] = None
    s["move"] = "hand" if len(s["keys"]) > 1 else s["move"]
    return k


def _find_key(s: dict, kid: str) -> dict:
    k = next((k for k in s["keys"] if k["id"] == kid), None)
    if k is None:
        raise M.CinemaError("Ese punto ya no está.")
    return k


def move_key(doc: dict, sid: str, kid: str, t) -> None:
    """Un punto a otra hora, sin saltarse a los de al lado."""
    s = M.find(doc, sid)
    i, one = s["keys"].index(_find_key(s, kid)), M.frame_dur(doc)
    lo = s["keys"][i - 1]["t"] + one if i else F(0)
    hi = s["keys"][i + 1]["t"] - one if i + 1 < len(s["keys"]) else s["dur"]
    s["keys"][i]["t"] = min(hi, max(lo, M.snap(doc, t)))


def remove_key(doc: dict, sid: str, kid: str) -> None:
    s = M.find(doc, sid)
    k = _find_key(s, kid)
    if len(s["keys"]) == 1:
        raise M.CinemaError("Es el único punto de la cámara: sin él no habría plano.")
    s["keys"].remove(k)
    s["move"] = "still" if len(s["keys"]) == 1 else "hand"


def show(doc: dict, nid: str, yes: bool) -> None:
    """Enseña o esconde un objeto, con lo que lleva dentro: en el visor y en el vídeo."""
    next(n for n in doc["scene"]["nodes"] if n["id"] == nid)["visible"] = bool(yes)

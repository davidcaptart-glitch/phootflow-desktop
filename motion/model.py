"""El proyecto de MOTION (`.pfmotion`), sin Qt.

    doc  = {id, name, w, h, fps: "25", bg: «» transparente | color, layers: [capa]}      de abajo arriba
    capa = {id, name, kind, parent, start, dur, w, h, base, keys, moves, hidden, locked, …}
      kind   el     `content` = un elemento de Graphics (texto, forma, foto o vector): lo pinta su mismo pintor
             node   `content` = un nodo de Vector y `box` [x, y, w, h] = el trozo que se enseña: lo pinta el de Vector
             group  las capas con `parent` = su id se mueven con él
      base   {pos: [x, y], size: 1.0, rot: 0.0, op: 1.0}: el centro de la capa, en px del grupo o del proyecto
      cut    cuatro puntos de la capa: fuera de ellos no se enseña. `link` y `piece`: lo traído de otro módulo (`motion.link`)
      keys   {pos|size|rot|op: [{t, v, ease}]}: puntos; `t` desde que empieza la capa, `ease` = la curva hasta el siguiente
      moves  {in|loop|out: movimiento} (`motion.moves`), encima de los puntos

- Los tiempos son fracciones exactas, como en `video.model` (sus mismas funciones); en el archivo, texto.
- Con puntos en algo, `base` no cuenta para eso. Antes del primero vale el primero; después del último, el último.
- La duración del proyecto es lo que duran sus capas. Lo que no se conoce se conserva; lo que no se entiende, aparte.
"""
from __future__ import annotations

import math
import os
import time
from fractions import Fraction as F

import motion.moves as MV
from video.model import (FORMATS, FPS, T, VideoError, clone, fps_of, frame_at, frame_dur, near, snap,  # noqa: F401
                         to_json)
from video.model import new_id as _new_id

EXT = ".pfmotion"
VERSION = 1
KINDS = ("el", "node", "group")
CONTENT = ("text", "shape", "image", "vector")
PROPS = {"pos": "Posición", "size": "Tamaño", "rot": "Giro", "op": "Opacidad"}
BASE = {"pos": [0.0, 0.0], "size": 1.0, "rot": 0.0, "op": 1.0}
LIMITS = {"size": (0.001, 100.0), "rot": (-36000.0, 36000.0), "op": (0.0, 1.0)}
LAYER_DUR = F(4)
EMPTY_DUR = F(3)
MAX_SIDE = 8192


class MotionError(VideoError):
    """Lo que no se puede hacer, dicho para la persona."""


def new_id() -> str:
    return _new_id("m")


def new_project_id() -> str:
    return _new_id("mot")


# ------------------------------------------------------------------ crear y leer
def new_project(name: str = "", w: int = 1920, h: int = 1080, fps: str = "25", bg: str = "") -> dict:
    now = time.time()
    return normalize({"id": new_project_id(), "name": name or "Motion sin título", "w": w, "h": h, "fps": fps, "bg": bg,
                      "created": now, "modified": now})


def _num(v, d: float, lo: float, hi: float) -> float:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return d
    return min(hi, max(lo, v)) if math.isfinite(v) else d


def _time(v, d) -> F:
    try:
        return T(v)
    except (TypeError, ValueError, ZeroDivisionError):
        return T(d)


def clean_value(prop: str, v):
    if prop == "pos":
        try:
            x, y = v
        except (TypeError, ValueError):
            x = y = 0.0
        return [_num(x, 0.0, -1e6, 1e6), _num(y, 0.0, -1e6, 1e6)]
    return _num(v, BASE[prop], *LIMITS[prop])


def clean_keys(prop: str, ks) -> list:
    """En orden y uno por instante (manda el último)."""
    out = {}
    for k in ks if isinstance(ks, list) else []:
        if isinstance(k, dict) and "v" in k:
            try:
                t = T(k.get("t"))
            except (TypeError, ValueError, ZeroDivisionError):
                continue
            out[t] = dict(k, t=t, v=clean_value(prop, k["v"]), ease=MV.clean_ease(k.get("ease")))
    return [out[t] for t in sorted(out)]


def _layer(c) -> dict | None:
    if not isinstance(c, dict) or c.get("kind") not in KINDS:
        return None
    kind, body = c["kind"], c.get("content")
    if kind == "el" and not (isinstance(body, dict) and body.get("type") in CONTENT):
        return None
    if kind == "node" and not (isinstance(body, dict) and body.get("type")):
        return None
    out = dict(c)
    out["id"] = str(c.get("id") or new_id())
    out["name"] = str(c.get("name") or "")
    out["parent"] = str(c.get("parent") or "")
    out["start"] = max(F(0), _time(c.get("start"), 0))
    out["dur"] = _time(c.get("dur"), LAYER_DUR)
    if out["dur"] <= 0:
        out["dur"] = LAYER_DUR
    out["w"], out["h"] = _num(c.get("w"), 100.0, 0.01, 1e6), _num(c.get("h"), 100.0, 0.01, 1e6)
    if kind == "el":        # el sitio, el giro y la opacidad son de la capa
        out["content"] = dict(body, x=0.0, y=0.0, w=out["w"], h=out["h"], rot=0.0, opacity=1.0)
        out["content"].pop("hidden", None)
    elif kind == "node":
        b = c.get("box")
        out["box"] = [_num(v, 0.0, -1e6, 1e6) for v in b] if isinstance(b, list) and len(b) == 4 \
            else [0.0, 0.0, out["w"], out["h"]]
        out["box"][2:] = [max(0.01, v) for v in out["box"][2:]]
    cut = c.get("cut")      # cuatro puntos: el trozo de la capa que se enseña
    if cut is not None and not (isinstance(cut, list) and len(cut) == 4 and all(isinstance(q, list) and len(q) == 2 for q in cut)):
        out.pop("cut")
    base = c.get("base") if isinstance(c.get("base"), dict) else {}
    out["base"] = dict(base, **{p: clean_value(p, base.get(p, BASE[p])) for p in PROPS})
    keys = c.get("keys") if isinstance(c.get("keys"), dict) else {}
    out["keys"] = {p: ks for p in PROPS if (ks := clean_keys(p, keys.get(p)))}
    mv = c.get("moves") if isinstance(c.get("moves"), dict) else {}
    out["moves"] = {w: m for w in MV.MOMENTS if (m := MV.clean_move(mv.get(w), w))}
    out["hidden"], out["locked"] = bool(c.get("hidden")), bool(c.get("locked"))
    return out


def normalize(d: dict) -> dict:
    if not isinstance(d, dict):
        raise MotionError("Este archivo no es un proyecto de Motion.")
    if int(_num(d.get("version"), VERSION, 0, 1e6)) > VERSION:
        raise MotionError("Este proyecto se hizo con una versión más nueva de PhootFlow.")
    out = dict(d)
    out["version"] = VERSION
    out["id"] = str(d.get("id") or new_project_id())
    out["name"] = str(d.get("name") or "Motion sin título")
    out["w"], out["h"] = (int(_num(d.get(k), v, 16, MAX_SIDE)) for k, v in (("w", 1920), ("h", 1080)))
    out["fps"] = d.get("fps") if d.get("fps") in FPS else "25"
    out["bg"] = str(d.get("bg") or "")
    aside = list(d.get("set_aside") or [])
    layers, seen = [], set()
    for c in d.get("layers") if isinstance(d.get("layers"), list) else []:
        n = _layer(c)
        if n is None:
            aside.append(c)
            continue
        if n["id"] in seen:
            n["id"] = new_id()
        seen.add(n["id"])
        layers.append(n)
    parent = {n["id"]: n["parent"] for n in layers}
    groups = {n["id"] for n in layers if n["kind"] == "group"}
    for n in layers:        # un grupo que falta, o que acabaría dentro de sí mismo, se ignora
        p, path = n["parent"], {n["id"]}
        while p in groups and p not in path:
            path.add(p)
            p = parent[p]
        if p:
            n["parent"] = parent[n["id"]] = ""
    out["layers"] = layers
    if aside:
        out["set_aside"] = aside
    return out


# ------------------------------------------------------------------ preguntas
def find(doc: dict, lid: str) -> dict:
    for c in doc["layers"]:
        if c["id"] == lid:
            return c
    raise MotionError("Esa capa ya no está.")


def children(doc: dict, parent: str = "") -> list[dict]:
    return [c for c in doc["layers"] if c["parent"] == parent]


def inside(doc: dict, lid: str) -> list[dict]:
    """Todo lo que hay dentro de un grupo, a cualquier hondura."""
    out = []
    for c in children(doc, lid):
        out.append(c)
        out += inside(doc, c["id"])
    return out


def end(c: dict) -> F:
    return c["start"] + c["dur"]


def duration(doc: dict) -> F:
    return max((end(c) for c in doc["layers"]), default=EMPTY_DUR)


def frames(doc: dict) -> int:
    n = duration(doc) * fps_of(doc)
    return max(1, int(-(-n // 1)))


def value(c: dict, prop: str, lt: float):
    """Lo que vale `prop` a los `lt` segundos de empezar la capa, sin los movimientos preparados."""
    ks = c["keys"].get(prop)
    if not ks:
        return c["base"][prop]
    if lt <= ks[0]["t"]:
        return ks[0]["v"]
    for a, b in zip(ks, ks[1:]):
        if lt < b["t"]:
            ta, tb = float(a["t"]), float(b["t"])
            e = MV.ease(a["ease"], (lt - ta) / (tb - ta))
            if prop == "pos":
                return [p + (q - p) * e for p, q in zip(a["v"], b["v"])]
            v = a["v"] + (b["v"] - a["v"]) * e
            lo, hi = LIMITS[prop]
            return min(hi, max(lo, v))
    return ks[-1]["v"]


def matrix(c: dict, lt: float, s: MV.State) -> tuple:
    """(a, b, c, d, e, f) de la capa en su grupo: su centro a `pos`, girada y a su tamaño."""
    x, y = value(c, "pos", lt)
    k = value(c, "size", lt) * s.scale
    r = math.radians(value(c, "rot", lt) + s.rot)
    a, b = math.cos(r) * k, math.sin(r) * k
    hw, hh = c["w"] / 2, c["h"] / 2
    x, y = x + s.dx, y + s.dy
    return a, b, -b, a, x - a * hw + b * hh, y - b * hw - a * hh


def mul(m: tuple, n: tuple) -> tuple:
    """Primero `n`, luego `m`."""
    return (m[0] * n[0] + m[2] * n[1], m[1] * n[0] + m[3] * n[1], m[0] * n[2] + m[2] * n[3], m[1] * n[2] + m[3] * n[3],
            m[0] * n[4] + m[2] * n[5] + m[4], m[1] * n[4] + m[3] * n[5] + m[5])


IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def state(doc: dict, c: dict, t: float) -> MV.State:
    return MV.state(c["moves"], t - float(c["start"]), float(c["dur"]), doc["w"], doc["h"])


def on_air(c: dict, t) -> bool:
    t = float(t) + 1e-6                                   # al pintar llega como decimal: 0,72 queda un pelo por debajo de 18/25 y faltaba la primera imagen
    return not c["hidden"] and float(c["start"]) <= t < float(end(c))


def world(doc: dict, lid: str, t, moves: bool = True) -> tuple:
    """La matriz de una capa en el proyecto, con sus grupos."""
    c = find(doc, lid)
    t = float(t)
    m = matrix(c, t - float(c["start"]), state(doc, c, t) if moves else MV.REST)
    return mul(world(doc, c["parent"], t, moves), m) if c["parent"] else m


def corners(doc: dict, lid: str, t, moves: bool = True) -> list[tuple[float, float]]:
    """Las cuatro esquinas de la capa en el proyecto, para sus asas."""
    c = find(doc, lid)
    a, b, cc, d, e, f = world(doc, lid, t, moves)
    return [(a * x + cc * y + e, b * x + d * y + f) for x, y in ((0, 0), (c["w"], 0), (c["w"], c["h"]), (0, c["h"]))]


def list_summary(d: dict) -> dict:
    try:
        n = normalize(d)
        return {"w": n["w"], "h": n["h"], "duration": float(duration(n)), "layers": len(n["layers"])}
    except (VideoError, TypeError, ValueError):
        return {}


def layer_name(c: dict) -> str:
    if c["name"]:
        return c["name"]
    if c["kind"] == "group":
        return "Grupo"
    b = c["content"]
    if b.get("type") == "text":
        return " ".join(str(b.get("text") or "").split())[:40] or "Texto"
    if b.get("type") == "image":
        return os.path.splitext(os.path.basename(str(b.get("path") or b.get("href") or "")))[0] or "Foto"
    return "Forma" if b.get("type") == "shape" else "Dibujo"

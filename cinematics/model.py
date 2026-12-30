"""El proyecto de CINEMATICS (`.pfcinema`), sin Qt.

    doc   = {id, name, w, h, fps: "25", scene, shots: [plano], tracks: [recorrido], mechs, rigs, home}      `home`: en qué espacio se abre (`cinematics.home`)
      scene   la escena tal como la entiende RENDER (`render3d.scene_doc`): objetos, materiales, luces, entorno y de dónde salió cada cosa.
              Su geometría y sus texturas, en `geo` y `tex` del proyecto. Sus tomas no se usan: aquí hay planos
      plano   {id, name, dur, move, ease, aim, focus_on, look, keys: [punto]}      van seguidos, en orden
        move      cómo se pidió el movimiento (`MOVES`); lo que manda son los puntos
        ease      la curva de todo el plano (`motion.moves`): la cámara pasa por cada punto justo a su hora
        aim       el objeto al que mira siempre, o «»; `focus_on`: el que sale nítido, o «» = lo que mira la cámara
        look      la exposición y el tono de la toma (`render3d.shots`)
      recorrido lo que se mueve un objeto o cambia una luz, por puntos (`cinematics.anim`)
      rigs      el esqueleto de cada figura (`cinematics.rig`); sus posturas son recorridos de sus huesos
        punto     {id, t, view, focal, fstop, focus}: `t` desde que empieza el plano; lo demás, como en una toma

Los tiempos son fracciones exactas, como en `video.model` (sus mismas funciones); en el archivo, texto. Lo que no se conoce se conserva."""
from __future__ import annotations

import time
from fractions import Fraction as F

import motion.moves as MV
from render3d import scene_doc as SD
from render3d import shots as SH
from video.model import FORMATS, FPS, T, VideoError, clone, fps_of, frame_at, frame_dur, near, snap, to_json  # noqa: F401
from video.model import new_id as _new_id

EXT = ".pfcinema"
VERSION = 1
MOVES = {"still": "Quieta", "in": "Acercar", "side": "De lado", "around": "Rodear", "follow": "Seguir", "hand": "A mano"}
LENS = ("view", "focal", "fstop", "focus")                       # lo que cambia de un punto a otro
LOOK = ("auto", "exposure", "tone", "glow", "glow_radius")       # lo que es de todo el plano
SHOT_DUR = F(4)
MIN_DUR = F(1, 5)
MAX_DUR = F(600)
UNNAMED = "Cinematics sin título"


class CinemaError(VideoError):
    """Lo que no se puede hacer, dicho para la persona."""


def new_id() -> str:
    return _new_id("p")


def new_project_id() -> str:
    return _new_id("cin")


def new_project(name: str = "", fmt: str = "16:9", fps: str = "25") -> dict:
    now = time.time()
    w, h = FORMATS[fmt]
    return normalize({"id": new_project_id(), "name": name or UNNAMED, "w": w, "h": h, "fps": fps, "created": now, "modified": now})


def _time(v, d) -> F:
    try:
        return T(v)
    except (TypeError, ValueError, ZeroDivisionError):
        return T(d)


def _num(v, d: float) -> float:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf") else d


def clean_key(k: dict) -> dict:
    s = SH.clean({n: k[n] for n in LENS if n in k})
    return {**k, "id": str(k.get("id") or new_id()), "t": max(F(0), _time(k.get("t"), 0)), **{n: s[n] for n in LENS}}


def clean_look(v) -> dict:
    s = SH.clean({n: v[n] for n in LOOK if n in v} if isinstance(v, dict) else {})
    return {n: s[n] for n in LOOK if n in s}


def _shot(s, ids: set, targets: set) -> dict | None:
    if not isinstance(s, dict):
        return None
    dur = _time(s.get("dur"), SHOT_DUR)
    dur = SHOT_DUR if dur <= 0 else min(MAX_DUR, max(MIN_DUR, dur))
    sid = str(s.get("id") or "")
    sid = new_id() if not sid or sid in ids else sid
    ids.add(sid)
    keys = {}
    for k in s.get("keys") if isinstance(s.get("keys"), list) else []:
        if isinstance(k, dict) and isinstance(k.get("view"), dict):
            k = clean_key(k)
            k["t"] = min(k["t"], dur)
            keys[k["t"]] = k                                      # uno por instante: manda el último
    if not keys:
        return None
    seen = set()
    for k in keys.values():
        k["id"] = new_id() if k["id"] in seen else k["id"]
        seen.add(k["id"])
    return {**s, "id": sid, "name": str(s.get("name") or "")[:120], "dur": dur, "move": s.get("move") if s.get("move") in MOVES else "hand" if len(keys) > 1 else "still",
            "ease": MV.clean_ease(s.get("ease")), "aim": s.get("aim") if s.get("aim") in targets else "",
            "focus_on": s.get("focus_on") if s.get("focus_on") in targets else "", "look": clean_look(s.get("look")), "keys": [keys[t] for t in sorted(keys)]}


def normalize(d: dict) -> dict:
    if not isinstance(d, dict):
        raise CinemaError("Este archivo no es un proyecto de Cinematics.")
    if int(_num(d.get("version"), VERSION)) > VERSION:
        raise CinemaError("Este proyecto se hizo con una versión más nueva de PhootFlow.")
    now = time.time()
    out = {**d, "version": VERSION, "id": str(d.get("id") or new_project_id()), "name": str(d.get("name") or UNNAMED)[:200], "created": _num(d.get("created"), now),
           "modified": _num(d.get("modified"), now), "fps": d.get("fps") if d.get("fps") in FPS else "25"}
    w, h = (int(_num(d.get(k), v)) for k, v in (("w", 1920), ("h", 1080)))
    out["w"], out["h"] = (min(8192, max(16, v)) // 2 * 2 for v in (w, h))
    sc = d.get("scene") if isinstance(d.get("scene"), dict) else {}
    try:
        sc = SD.normalize({**sc, "id": out["id"], "name": "Escena", "created": 0, "modified": 0, "shots": []})      # el nombre y las horas son los del proyecto
    except ValueError as e:
        raise CinemaError("La escena de este proyecto no se puede leer con esta versión de PhootFlow.") from e
    out["scene"] = sc
    ids, targets = set(), {n["id"] for n in sc["nodes"]}
    out["shots"] = [s for x in (d.get("shots") if isinstance(d.get("shots"), list) else []) if (s := _shot(x, ids, targets))]
    import cinematics.anim as A
    import engineering.mech as X
    out["mechs"] = X.clean(d.get("mechs"), sc["models"]) if d.get("mechs") else {}
    import cinematics.rig as R
    out["rigs"] = R.clean(d.get("rigs"), targets) if d.get("rigs") else {}
    if d.get("studies"):                               # los casos de resistencia de ENGINEERING, uno por pieza
        import engineering.case as C
        out["studies"] = {str(k): C.clean(c) for k, c in d["studies"].items()} if isinstance(d["studies"], dict) else {}
    out["tracks"] = A.clean(d.get("tracks"), targets, {li["id"] for li in sc["lights"]}, out["rigs"])
    return out


# ------------------------------------------------------------------ mirar
def duration(doc: dict) -> F:
    return sum((s["dur"] for s in doc["shots"]), F(0))


def frames(doc: dict) -> int:
    return round(duration(doc) * fps_of(doc))


def start(doc: dict, sid: str) -> F:
    """Cuándo empieza un plano."""
    t = F(0)
    for s in doc["shots"]:
        if s["id"] == sid:
            return t
        t += s["dur"]
    raise CinemaError("Ese plano ya no está.")


def find(doc: dict, sid: str) -> dict:
    s = next((s for s in doc["shots"] if s["id"] == sid), None)
    if s is None:
        raise CinemaError("Ese plano ya no está.")
    return s


def shot_at(doc: dict, t) -> tuple[dict, F] | None:
    """(plano, cuánto lleva) en ese instante; pasado el final, el último."""
    t, at = max(F(0), T(t)), F(0)
    for s in doc["shots"]:
        if t < at + s["dur"]:
            return s, t - at
        at += s["dur"]
    return (doc["shots"][-1], doc["shots"][-1]["dur"]) if doc["shots"] else None


def label(doc: dict, s: dict) -> str:
    """«2 · Acercar»: su número y su nombre, o cómo se mueve."""
    return f"{doc['shots'].index(s) + 1} · {s['name'] or MOVES[s['move']]}"


def objects(doc: dict) -> list[dict]:
    """Lo que se puede nombrar en los menús: lo de arriba del todo, sin el fondo."""
    return [n for n in doc["scene"]["nodes"] if not n["parent"] and n.get("role") != "backdrop"]


def list_summary(d: dict) -> dict:
    import cinematics.home as H
    return {"shots": len(d["shots"]), "seconds": float(duration(d)), "home": H.of(d), "mechs": len(d["mechs"])}

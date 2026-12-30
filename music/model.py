"""La canción (`.pfmusic`), sin Qt.

    doc    = {id, name, bpm, beats, unit, key, media: {id: ficha}, tracks: [pista], sections: [{id, name, start, len}],
              chords: [{id, name, start, len}]}
    pista  = {id, kind: notes|audio, name, instrument, volume, pan −1…1, room 0…1 (sala), mute, solo, parts: [trozo]}
    trozo  = {id, start, len, loop, notes: [{id, at, len, pitch, vel}]}               en una pista de notas; `loop` = cada cuánto se repiten (0 = no)
             {id, start, media, in, dur, volume, fade_in, fade_out}                   en una de sonido
    ficha  = {id, path, name, size, mtime, duration}                                  el archivo va por referencia: ni se copia ni se toca

- **El tiempo de la música va en pasos enteros**, `BEAT` por negra: cambiar los pulsos no mueve ninguna nota de su compás. `at` cuenta desde
  el principio del trozo.
- Dentro de un sonido (`in`, `dur`, `fade_…`) van **muestras** a 48 kHz: al cambiar los pulsos no se estira, solo empieza en otro sitio.
- Lo que esta versión no conoce se conserva; lo que no se entiende se aparta en `set_aside`, no se tira."""
from __future__ import annotations

import json
import os
import time
import uuid

from sound_core import RATE

EXT = ".pfmusic"
VERSION = 1
BEAT = 960                                      # pasos por negra: se parte en 3, 5 y 64
KINDS = ("notes", "audio")
MIN_BPM, MAX_BPM = 20.0, 300.0
MAX_VOLUME = 2.0
DRUMS = "drums"


class MusicError(ValueError):
    """Lo que no se puede hacer, dicho para la persona."""


def new_id(kind: str = "p") -> str:
    return f"{kind}-{uuid.uuid4().hex[:12]}"


def new_project_id() -> str:
    return new_id("mus")


# ------------------------------------------------------------------ compases y muestras
def bar(doc: dict) -> int:
    """Lo que dura un compás, en pasos."""
    return doc["beats"] * BEAT * 4 // doc["unit"]


def at(doc: dict, step: int) -> int:
    """La muestra en la que cae ese paso. Exacta: no va sumando errores."""
    return (2 * step * 6000 * RATE + round(doc["bpm"] * 100) * BEAT) // (2 * round(doc["bpm"] * 100) * BEAT)


def step_at(doc: dict, sample: int) -> int:
    """El paso que suena en esa muestra."""
    s = sample * round(doc["bpm"] * 100) * BEAT // (6000 * RATE)
    return s + 1 if at(doc, s + 1) <= sample else s         # `at` redondea: la muestra donde empieza un compás ya es de ese compás


def snap(step: float, grid: int) -> int:
    """El paso de la rejilla más cercano; `grid` 0 = libre."""
    return int((step + grid / 2) // grid) * grid if grid else round(step)


def part_end(doc: dict, p: dict) -> int:
    """Dónde acaba un trozo, en pasos (uno de sonido, el primero que ya no lo pisa)."""
    if "media" not in p:
        return p["start"] + p["len"]
    end = at(doc, p["start"]) + p["dur"]
    s = step_at(doc, end)
    while at(doc, s) < end:
        s += 1
    return s


def turn(p: dict) -> int:
    """Lo que dura una vuelta de las notas de un trozo: el bucle, o el trozo entero."""
    return p["loop"] or p["len"]


def length(doc: dict) -> int:
    """Lo que dura la canción, en pasos: compases enteros hasta lo último que hay."""
    ends = [part_end(doc, p) for t in doc["tracks"] for p in t["parts"]] + [s["start"] + s["len"] for s in doc["sections"]]
    b = bar(doc)
    return -(-max(ends, default=0) // b) * b


# ------------------------------------------------------------------ crear y leer
def new_track(kind: str = "notes", **kw) -> dict:
    t = {"id": new_id("t"), "kind": kind, "name": "", "volume": 1.0, "pan": 0.0, "room": 0.0, "mute": False, "solo": False, "parts": []}
    if kind == "notes":
        t["instrument"] = "piano"
    return dict(t, **kw)


def new_project(name: str = "", bpm: float = 120.0) -> dict:
    now = time.time()
    return normalize({"id": new_project_id(), "name": name or "Canción sin título", "bpm": bpm, "created": now, "modified": now})


def _num(v, d: float, lo: float, hi: float) -> float:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return d
    return min(hi, max(lo, v)) if v == v else d


def _whole(v, d: int, lo: int = 0, hi: int = 1 << 40) -> int:
    return int(_num(v, d, lo, hi))


def clean_note(n) -> dict | None:
    if not isinstance(n, dict) or not {"at", "len", "pitch"} <= n.keys():
        return None
    ln, pitch = _whole(n["len"], 0), _whole(n["pitch"], -1, -1, 127)
    if ln < 1 or pitch < 0:
        return None
    return dict(n, id=str(n.get("id") or new_id("n")), at=_whole(n["at"], 0), len=ln, pitch=pitch, vel=_whole(n.get("vel", 100), 100, 1, 127))


def _part(p, kind: str, media: dict, lost: list) -> dict | None:
    if not isinstance(p, dict):
        return None
    out = dict(p, id=str(p.get("id") or new_id("p")), start=_whole(p.get("start"), 0))
    if kind == "audio":
        if p.get("media") not in media:
            return None
        out.update({k: _whole(p.get(k), 0) for k in ("in", "dur", "fade_in", "fade_out")}, volume=_num(p.get("volume"), 1.0, 0, MAX_VOLUME))
        return out if out["dur"] > 0 else None
    out["len"] = _whole(p.get("len"), 0)
    if out["len"] < 1:
        return None
    out["loop"] = _whole(p.get("loop"), 0)
    out["notes"] = []
    for n in p.get("notes") or []:
        c = clean_note(n)
        (out["notes"] if c else lost).append(c or n)
    out["notes"].sort(key=lambda n: (n["at"], n["pitch"]))
    return out


def normalize(d: dict) -> dict:
    """La canción con todo lo que hace falta, sin perder lo que no se conoce."""
    if not isinstance(d, dict):
        raise MusicError("Ese archivo no es una canción de PhootFlow.")
    if _whole(d.get("version"), VERSION) > VERSION:
        raise MusicError("Esta canción es de una versión más nueva de PhootFlow.")
    out = json.loads(json.dumps(d))
    lost = list(out.get("set_aside") or [])
    now = time.time()
    unit = _whole(d.get("unit"), 4)
    out.update(version=VERSION, id=str(d.get("id") or new_project_id()), name=str(d.get("name") or "Canción sin título"),
               created=_num(d.get("created"), now, 0, 1e12), modified=_num(d.get("modified"), now, 0, 1e12),
               bpm=round(_num(d.get("bpm"), 120.0, MIN_BPM, MAX_BPM), 2), beats=_whole(d.get("beats"), 4, 1, 16),
               unit=unit if unit in (2, 4, 8, 16) else 4, key=str(d.get("key") or ""))
    media = out["media"] = {k: dict(m, id=k) for k, m in (out.get("media") or {}).items() if isinstance(m, dict) and m.get("path")}
    tracks = []
    for t in out.get("tracks") or []:
        if not isinstance(t, dict) or t.get("kind") not in KINDS:
            lost.append(t)
            continue
        n = {**new_track(t["kind"]), **t}
        n.update(id=str(n["id"]), name=str(n["name"] or ""), volume=_num(n["volume"], 1.0, 0, MAX_VOLUME), pan=_num(n["pan"], 0.0, -1, 1), room=_num(n["room"], 0.0, 0, 1),
                 mute=bool(n["mute"]), solo=bool(n["solo"]), parts=[])
        for p in t.get("parts") or []:
            c = _part(p, t["kind"], media, lost)
            (n["parts"] if c else lost).append(c or p)
        n["parts"].sort(key=lambda p: p["start"])
        tracks.append(n)
    out["tracks"] = tracks
    for k in ("sections", "chords"):
        out[k] = sorted((dict(s, id=str(s.get("id") or new_id("s")), name=str(s.get("name") or ""), start=_whole(s.get("start"), 0), len=_whole(s.get("len"), 1, 1))
                         for s in out.get(k) or [] if isinstance(s, dict)), key=lambda s: s["start"])
    if lost:
        out["set_aside"] = lost
    return out


def to_json(doc: dict) -> dict:
    return doc                                  # en memoria ya son números y textos


def clone(doc: dict) -> dict:
    return json.loads(json.dumps(doc))          # con miles de notas, varias veces más rápido que deepcopy


# ------------------------------------------------------------------ buscar
def find_track(doc: dict, tid: str) -> dict:
    for t in doc["tracks"]:
        if t["id"] == tid:
            return t
    raise MusicError("Esa pista ya no está.")


def find_part(doc: dict, pid: str) -> tuple[dict, dict]:
    for t in doc["tracks"]:
        for p in t["parts"]:
            if p["id"] == pid:
                return t, p
    raise MusicError("Ese trozo ya no está.")


def media_state(m: dict) -> str:
    """ok · missing (no está) · modified (está, pero ya no es el mismo)."""
    try:
        st = os.stat(m["path"])
    except OSError:
        return "missing"
    return "modified" if m.get("size") is not None and (st.st_size != m["size"] or abs(st.st_mtime - (m.get("mtime") or 0)) > 2) else "ok"


def list_summary(d: dict) -> dict:
    return {"bpm": d["bpm"], "tracks": len(d["tracks"]), "seconds": at(d, length(d)) / RATE}

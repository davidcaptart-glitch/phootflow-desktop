"""Lo que se le hace a la canción, sin Qt. Cada función cambia `doc`; lo que no se puede hacer lanza `MusicError` con la frase para la persona.
Todo pasa por `Editor.do(nombre, función, …)`, que trabaja en una copia: si algo falla, la canción queda como estaba."""
from __future__ import annotations

import os

import music.model as M
import video.ops as VO
from music.model import MusicError
from sound_core import RATE


class Editor(VO.Editor):
    """La canción abierta y su historial (el de Video, Flow y Fashion)."""
    model = M


# ------------------------------------------------------------------ la canción
def set_song(doc: dict, **kw) -> None:
    """name, bpm, beats, unit, key."""
    if not kw.keys() <= {"name", "bpm", "beats", "unit", "key"}:
        raise TypeError(f"Eso no es de la canción: {kw}")
    if "bpm" in kw and not M.MIN_BPM <= kw["bpm"] <= M.MAX_BPM:
        raise MusicError(f"Los pulsos van de {M.MIN_BPM:.0f} a {M.MAX_BPM:.0f}.")
    if kw.get("unit", 4) not in (2, 4, 8, 16) or not 1 <= kw.get("beats", 4) <= 16:
        raise MusicError("Ese compás no se puede usar.")
    if "name" in kw and not str(kw["name"]).strip():
        raise MusicError("La canción necesita un nombre.")
    doc.update(kw)
    doc["bpm"] = round(float(doc["bpm"]), 2)


# ------------------------------------------------------------------ pistas
def add_track(doc: dict, kind: str = "notes", index: int | None = None, **kw) -> dict:
    t = M.new_track(kind, **kw)
    doc["tracks"].insert(len(doc["tracks"]) if index is None else max(0, index), t)
    return t


def remove_track(doc: dict, tid: str) -> None:
    doc["tracks"].remove(M.find_track(doc, tid))
    _tidy_media(doc)


def move_track(doc: dict, tid: str, index: int) -> None:
    t = M.find_track(doc, tid)
    doc["tracks"].remove(t)
    doc["tracks"].insert(max(0, index), t)


def set_track(doc: dict, tid: str, **kw) -> None:
    """name, instrument, volume, pan, mute, solo."""
    if not kw.keys() <= {"name", "instrument", "volume", "pan", "mute", "solo"}:
        raise TypeError(f"Eso no es de una pista: {kw}")
    if "volume" in kw:
        kw["volume"] = min(M.MAX_VOLUME, max(0.0, float(kw["volume"])))
    if "pan" in kw:
        kw["pan"] = min(1.0, max(-1.0, float(kw["pan"])))
    M.find_track(doc, tid).update(kw)


# ------------------------------------------------------------------ trozos
def _put(doc: dict, t: dict, p: dict) -> None:
    """El trozo en su pista, si cabe: dos nunca se pisan."""
    a, b = p["start"], M.part_end(doc, p)
    if a < 0:
        raise MusicError("La canción empieza en el compás 1.")
    if any(q is not p and q["start"] < b and a < M.part_end(doc, q) for q in t["parts"]):
        raise MusicError("Ahí ya hay otro trozo.")
    if p not in t["parts"]:
        t["parts"].append(p)
    t["parts"].sort(key=lambda q: q["start"])


def add_part(doc: dict, tid: str, start: int, length: int, notes=()) -> dict:
    t = M.find_track(doc, tid)
    if t["kind"] != "notes":
        raise MusicError("Esta pista es de sonido: aquí van grabaciones y archivos.")
    if length < 1:
        raise MusicError("El trozo tiene que durar algo.")
    p = {"id": M.new_id("p"), "start": int(start), "len": int(length), "notes": []}
    _put(doc, t, p)
    add_notes(doc, p["id"], notes)
    return p


def record_of(path: str, seconds: float) -> dict:
    """La ficha de un archivo de sonido, por referencia."""
    st = os.stat(path)
    return {"path": os.path.abspath(path), "name": os.path.basename(path), "size": st.st_size, "mtime": st.st_mtime, "duration": round(seconds * RATE)}


def add_audio(doc: dict, tid: str, start: int, rec: dict) -> dict:
    """Un archivo de sonido entero en una pista de sonido."""
    t = M.find_track(doc, tid)
    if t["kind"] != "audio":
        raise MusicError("Esta pista es de notas: el sonido va en una pista de sonido.")
    if rec["duration"] < 1:
        raise MusicError(f"«{rec['name']}» no tiene sonido.")
    key = os.path.normcase(rec["path"])
    mid = next((k for k, m in doc["media"].items() if os.path.normcase(m["path"]) == key), None) or M.new_id("m")
    p = {"id": M.new_id("p"), "start": int(start), "media": mid, "in": 0, "dur": rec["duration"], "volume": 1.0, "fade_in": 0, "fade_out": 0}
    _put(doc, t, p)
    doc["media"][mid] = dict(rec, id=mid)
    return p


def move_part(doc: dict, pid: str, start: int, tid: str | None = None) -> None:
    t, p = M.find_part(doc, pid)
    to = M.find_track(doc, tid) if tid else t
    if to["kind"] != t["kind"]:
        raise MusicError("Las notas van en pistas de notas, y el sonido, en pistas de sonido.")
    p["start"] = int(start)
    if to is not t:
        t["parts"].remove(p)
    _put(doc, to, p)


def set_length(doc: dict, pid: str, length: int) -> None:
    """Alargar o acortar por el final, en pasos. Las notas que quedan fuera no se oyen, pero siguen ahí por si se vuelve a alargar."""
    t, p = M.find_part(doc, pid)
    if length < 1:
        raise MusicError("El trozo tiene que durar algo.")
    if "media" in p:
        n = M.at(doc, p["start"] + length) - M.at(doc, p["start"])
        p["dur"] = max(1, min(n, doc["media"][p["media"]]["duration"] - p["in"]))
    else:
        p["len"] = int(length)
    _put(doc, t, p)


def split_part(doc: dict, pid: str, step: int) -> dict:
    """En dos, por ese paso de la canción. Una nota que lo cruza se parte también."""
    t, p = M.find_part(doc, pid)
    cut = step - p["start"]
    if not 0 < cut or step >= M.part_end(doc, p):
        raise MusicError("Pon la línea dentro del trozo para partirlo.")
    q = dict(p, id=M.new_id("p"), start=step)
    if "media" in p:
        n = M.at(doc, step) - M.at(doc, p["start"])
        q.update({"in": p["in"] + n, "dur": p["dur"] - n, "fade_in": 0})
        p.update(dur=n, fade_out=0)
    else:
        q["len"], p["len"], left, right = p["len"] - cut, cut, [], []
        for n in p["notes"]:
            if n["at"] >= cut:
                right.append(dict(n, at=n["at"] - cut))
            else:
                over = n["at"] + n["len"] - cut
                left.append(dict(n, len=n["len"] - max(0, over)))
                if over > 0:
                    right.append(dict(n, id=M.new_id("n"), at=0, len=over))
        p["notes"], q["notes"] = left, right
    _put(doc, t, q)
    return q


def remove_part(doc: dict, pid: str) -> None:
    t, p = M.find_part(doc, pid)
    t["parts"].remove(p)
    _tidy_media(doc)


def _tidy_media(doc: dict) -> None:
    used = {p.get("media") for t in doc["tracks"] for p in t["parts"]}
    doc["media"] = {k: m for k, m in doc["media"].items() if k in used}


# ------------------------------------------------------------------ notas
def add_notes(doc: dict, pid: str, notes) -> list[str]:
    """Notas nuevas en un trozo ({at, len, pitch, vel}). Devuelve sus ids."""
    _t, p = M.find_part(doc, pid)
    if "media" in p:
        raise MusicError("Un sonido no tiene notas.")
    new = [M.clean_note({k: v for k, v in n.items() if k != "id"}) for n in notes]
    if None in new:
        raise MusicError("Esa nota no se puede poner.")
    p["notes"] = sorted(p["notes"] + new, key=lambda n: (n["at"], n["pitch"]))
    return [n["id"] for n in new]


def move_notes(doc: dict, pid: str, ids, steps: int = 0, tones: int = 0) -> None:
    """Las elegidas, todas a la vez y sin deshacer su dibujo: si una se sale, ninguna se mueve."""
    p, ids = M.find_part(doc, pid)[1], set(ids)
    for n in p["notes"]:
        if n["id"] in ids:
            n["at"] += int(steps)
            n["pitch"] += int(tones)
            if not 0 <= n["at"] < p["len"]:
                raise MusicError("Se saldrían del trozo.")
            if not 0 <= n["pitch"] <= 127:
                raise MusicError("No hay notas más allá.")
    p["notes"].sort(key=lambda n: (n["at"], n["pitch"]))


def set_notes(doc: dict, pid: str, ids, **kw) -> None:
    """len o vel de las elegidas."""
    if not kw.keys() <= {"len", "vel"}:
        raise TypeError(f"Eso no es de una nota: {kw}")
    if "len" in kw:
        kw["len"] = max(1, int(kw["len"]))
    if "vel" in kw:
        kw["vel"] = min(127, max(1, int(kw["vel"])))
    ids = set(ids)
    for n in M.find_part(doc, pid)[1]["notes"]:
        if n["id"] in ids:
            n.update(kw)


def remove_notes(doc: dict, pid: str, ids) -> None:
    p, ids = M.find_part(doc, pid)[1], set(ids)
    p["notes"] = [n for n in p["notes"] if n["id"] not in ids]

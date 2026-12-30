"""Los bucles de MUSIC, sin Qt: ritmos, bajos y acompañamientos **escritos aquí** (notas, no grabaciones), y los que guarda cada uno.

Un ritmo se repite tal cual (`loop` del trozo). Un bajo o un acompañamiento sigue los acordes de la canción: `write` hace sus notas. Los propios son
notas en `<cfg>/music/bucles/<id>.json`; quitar uno lo lleva a `papelera`."""
from __future__ import annotations

import json
import os

import flow_store as FS
import music.harmony as H
import music.model as M
from music.model import MusicError

STEP = M.BEAT // 4                                      # una semicorchea
VEL = {"X": 118, "x": 96, "o": 62}
# 16 semicorcheas; una línea por pieza de la batería
DRUMS = {
    "pop": ("Pop", {36: "X.....x.X.......", 38: "....X.......X...", 42: "x.o.x.o.x.o.x.o."}),
    "rock": ("Rock", {36: "X.......X.x.....", 38: "....X.......X...", 42: "X.x.X.x.X.x.X.x."}),
    "dance": ("Baile", {36: "X...X...X...X...", 39: "....x.......x...", 46: "..x...x...x...x."}),
    "slow": ("Balada", {36: "X.........x.....", 38: "........X.......", 51: "x...o...x...o..."}),
    "urban": ("Urbano", {36: "X...X...X...X...", 38: "...x..x....x..x.", 42: "o.o.o.o.o.o.o.o."}),
    "break": ("Con cortes", {36: "X.x.......x.....", 38: "....X..o.o..X...", 42: "x.x.x.x.x.x.x.x."})}
# (semicorchea, cuánto dura, qué nota del acorde, fuerza). En los bajos, 0 = la suya y 12 = la octava; en los acordes, «todas» o la que hace n
TUNES = {
    "bass_root": ("Bajo sencillo", "bass", ((0, 7, 0, 105), (8, 7, 0, 95))),
    "bass_beat": ("Bajo a pulsos", "bass", tuple((i * 2, 2, 0, 104 if i % 4 == 0 else 88) for i in range(8))),
    "bass_jump": ("Bajo que salta", "bass", ((0, 3, 0, 108), (3, 1, 12, 80), (6, 2, 0, 92), (8, 3, 0, 104), (11, 1, 12, 80), (14, 2, 12, 90))),
    "pad": ("Acordes largos", "chords", ((0, 16, "todas", 84),)),
    "beats": ("Acordes a pulsos", "chords", tuple((i * 4, 3, "todas", 100 if i == 0 else 84) for i in range(4))),
    "offbeat": ("Acordes a contratiempo", "chords", tuple((i * 4 + 2, 2, "todas", 88) for i in range(4))),
    "arp_up": ("Arpegio que sube", "chords", tuple((i * 2, 2, i % 4, 98 if i % 4 == 0 else 80) for i in range(8))),
    "arp_wave": ("Arpegio que va y vuelve", "chords", tuple((i, 1, (0, 1, 2, 3, 2, 1)[i % 6], 96 if i % 4 == 0 else 76) for i in range(16)))}


def drums(doc: dict, lid: str) -> list[dict]:
    """Las notas de un compás de ese ritmo."""
    end = M.bar(doc)
    return [dict(at=i * STEP, len=STEP, pitch=p, vel=VEL[c]) for p, line in DRUMS[lid][1].items()
            for i, c in enumerate(line * (end // (16 * STEP) + 1)) if c != "." and i * STEP < end]


def write(doc: dict, lid: str, start: int, length: int) -> list[dict]:
    """Las notas de un bajo o un acompañamiento entre dos pasos, con los acordes que hay puestos ahí. `at` cuenta desde `start`."""
    _name, kind, steps = TUNES[lid]
    out, before, b = [], None, M.bar(doc)
    for c in doc["chords"]:
        a0, a1 = max(start, c["start"]), min(start + length, c["start"] + c["len"])
        ch = H.parse(c["name"])
        if a1 <= a0 or ch is None:
            continue
        if kind == "bass":
            low = 28 + (ch.root - 28) % 12                         # de Mi1 a Re#2
        else:
            before = H.voicing(ch, before)
        for bar0 in range(a0 // b * b, a1, b):
            for s, n, which, vel in steps:
                t = bar0 + s * STEP
                e = min(t + n * STEP, bar0 + b, a1)
                if not (a0 <= t < a1 and t < bar0 + b):
                    continue
                ps = [low + which] if kind == "bass" else before if which == "todas" else [(before + [before[0] + 12])[which % 4] if len(before) < 4 else before[which % 4]]
                out += [dict(at=t - start, len=e - t, pitch=p, vel=vel) for p in ps]
    if not out:
        raise MusicError("Aquí no hay acordes. Pon primero los acordes de la canción y el acompañamiento los sigue.")
    return out


# ------------------------------------------------------------------ los propios
def _dir(cfg: str, sub: str = "") -> str:
    return os.path.join(cfg, "music", "bucles", sub)


def save(cfg: str, name: str, instrument: str, length: int, notes) -> dict:
    name = str(name).strip()
    if not name:
        raise MusicError("Ponle un nombre al bucle.")
    if not notes:
        raise MusicError("Ese trozo no tiene notas.")
    d = {"id": M.new_id("b"), "name": name, "instrument": instrument, "len": int(length),
         "notes": [{k: n[k] for k in ("at", "len", "pitch", "vel")} for n in notes if n["at"] < length]}
    os.makedirs(_dir(cfg), exist_ok=True)
    FS._write_json(os.path.join(_dir(cfg), d["id"] + ".json"), d)
    return d


def own(cfg: str) -> list[dict]:
    """Los guardados, por nombre. Uno que no se puede leer se salta, no se toca."""
    out = []
    for n in os.listdir(_dir(cfg)) if os.path.isdir(_dir(cfg)) else ():
        if not n.endswith(".json"):
            continue
        try:
            with open(os.path.join(_dir(cfg), n), encoding="utf-8") as f:
                d = json.load(f)
            notes = [M.clean_note(x) for x in d["notes"]]
            if notes and None not in notes and int(d["len"]) > 0:
                out.append({"id": n[:-5], "name": str(d["name"]), "instrument": str(d["instrument"]), "len": int(d["len"]), "notes": notes})
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sorted(out, key=lambda d: d["name"].lower())


def discard(cfg: str, lid: str) -> None:
    src = os.path.join(_dir(cfg), os.path.basename(lid) + ".json")
    os.makedirs(_dir(cfg, "papelera"), exist_ok=True)
    os.replace(src, os.path.join(_dir(cfg, "papelera"), os.path.basename(src)))

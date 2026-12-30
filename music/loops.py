"""Los bucles de MUSIC, sin Qt: ritmos, bajos y acompañamientos **escritos aquí** (notas, no grabaciones), y los que guarda cada uno.

Un ritmo se repite tal cual (`loop` del trozo). Un bajo o un acompañamiento sigue los acordes de la canción: `write` hace sus notas. Cada vez que se pone
uno, `vary` saca una versión distinta del mismo aire: dos canciones no llevan lo mismo. Los propios son notas en `<cfg>/music/bucles/<id>.json`; quitar uno lo lleva a `papelera`."""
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


# --- versiones: dónde caben golpes de más en el bombo y la caja, platos de cada aire y remates del cuarto compás
KICKS, GHOSTS = (3, 6, 7, 10, 11, 14), (7, 9, 15)
HATS = {"pop": ((42, "x.o.x.o.x.o.x.o."), (42, "x.x.x.x.x.x.x.x."), (42, "o.x.o.x.o.x.o.x."), (51, "x.o.x.o.x.o.x.o."), (42, "xoo.xoo.xoo.xoo.")),
        "rock": ((42, "X.x.X.x.X.x.X.x."), (51, "X.x.X.x.X.x.X.x."), (42, "X...X...X...X..."), (46, "X...x...X...x...")),
        "dance": ((46, "..x...x...x...x."), (42, "o.xoo.xoo.xoo.xo"), (42, "..x...x...x..xx."), (42, "o.x.o.x.o.x.o.x.")),
        "slow": ((51, "x...o...x...o..."), (42, "x.o.x.o.x.o.x.o."), (42, "x...x...x...x..."), (51, "x..ox..ox..ox..o")),
        "urban": ((42, "o.o.o.o.o.o.o.o."), (42, "o.o.o.ooo.o.oooo"), (42, "x..o..x.x..o..x."), (42, "o.ooo.o.o.ooo.o.")),
        "break": ((42, "x.x.x.x.x.x.x.x."), (51, "x.xox.xox.xox.xo"), (42, "xoxoxoxoxoxoxoxo"), (42, "x..xx..xx..xx.x."))}
FILLS = ({38: "x.xxX..."}, {50: "x.......", 47: "..x.....", 45: "....x.X."}, {38: "..o.x.xX"}, {47: "x.x.....", 45: "....X.x."}, {38: "xxxxXXXX"}, {39: "....x.xX"},
         {50: "xx......", 47: "..xx....", 45: "....xx..", 38: "......X."}, {38: "....X..X", 46: "......x."})
SHAPES = {"bass_root": (((0, 7), (8, 7)), ((0, 15),), ((0, 7), (8, 5), (14, 2)), ((0, 5), (6, 9)), ((0, 7), (8, 3), (12, 3)), ((0, 11), (12, 4))),
          "bass_jump": (((0, 3), (3, 1), (6, 2), (8, 3), (11, 1), (14, 2)), ((0, 2), (3, 3), (8, 2), (11, 3), (14, 2)), ((0, 3), (6, 2), (8, 1), (10, 2), (14, 2)),
                        ((0, 4), (6, 1), (7, 1), (8, 4), (13, 1), (14, 2)), ((0, 3), (4, 2), (7, 3), (10, 2), (12, 3))),
          "pad": (((0, 16),), ((0, 8), (8, 8)), ((0, 12), (12, 4)), ((0, 6), (6, 10)), ((0, 10), (10, 6))),
          "beats": (((0, 3), (4, 3), (8, 3), (12, 3)), ((0, 6), (6, 6), (12, 4)), ((0, 4), (6, 2), (8, 4), (14, 2)), ((0, 3), (3, 3), (8, 3), (12, 3)), ((0, 3), (4, 2), (7, 3), (12, 3)),
                    ((0, 6), (8, 3), (12, 3))),
          "offbeat": (((2, 2), (6, 2), (10, 2), (14, 2)), ((2, 2), (6, 2), (10, 1), (12, 1), (14, 2)), ((2, 1), (3, 1), (6, 2), (10, 2), (14, 2)), ((2, 2), (6, 2), (11, 2), (14, 2)))}


def _vary_drums(lid: str, rng) -> dict:
    """Cuatro compases: tres iguales y uno que remata. Los golpes que hacen que sea ese aire («X») no se tocan."""
    base = DRUMS[lid][1]
    kick, snare = list(base[36]), {p: list(base[p]) for p in (38, 39) if p in base}
    if lid != "dance":
        kick = ["." if c == "x" else c for c in kick]
        hits = {i for line in snare.values() for i, c in enumerate(line) if c in "Xx"}
        room = [i for i in KICKS if kick[i] == "." and i not in hits]
        for i in rng.sample(room, min(len(room), rng.choice((0, 1, 1, 2, 2)))):
            kick[i] = "x"
    elif rng.random() < .5:
        kick[rng.choice((7, 11, 14, 15))] = "o"
    if 38 in snare:
        room = [i for i in GHOSTS if snare[38][i] == "."]
        for i in rng.sample(room, min(len(room), rng.choice((0, 0, 1, 1, 2)))):
            snare[38][i] = "o"
    if lid in ("pop", "urban") and rng.random() < .35:
        snare[39] = list("".join("x" if c == "X" else "." for c in snare[38]))
    piece, hat = rng.choice(HATS[lid])
    lines = {36: kick, **snare, piece: list(hat)}
    if piece == 42 and rng.random() < .45:
        i = rng.choice((6, 10, 14))
        lines[42][i], lines[46] = ".", ["x" if k == i else "." for k in range(16)]
    out = {p: "".join(line) * 4 for p, line in lines.items()}
    fill = rng.choice(FILLS)
    for p in {*fill, *out}:                                         # el remate ocupa medio compás; debajo solo sigue el bombo
        out[p] = out.get(p, "." * 64)[:56] + (fill.get(p) or (out[p][56:] if p == 36 else "." * 8))
    if rng.random() < .5:
        out[49] = "x" + "." * 63
    return out


def _vary_tune(lid: str, rng) -> tuple:
    """Dos compases, el segundo contesta al primero. El primer golpe es siempre la nota del acorde."""
    kind = TUNES[lid][1]

    def bass():
        steps = [(i * 2, 2) for i in range(8)] if lid == "bass_beat" else rng.choice(SHAPES[lid])
        jumps = {"bass_root": (0, 0, "quinta", 12), "bass_beat": (0, 0, 0, 0, 12, "quinta"), "bass_jump": (0, 12, 12, "quinta")}[lid]
        return [(s, n, 0 if not s else rng.choice(jumps), 106 if s % 8 == 0 else rng.randrange(80, 98)) for s, n in steps if not s or lid != "bass_beat" or rng.random() > .12]

    def chords():
        return [(s, n, "todas", (98 if not s else 78) + rng.randrange(8)) for s, n in rng.choice(SHAPES[lid])]

    def arp():
        fine = lid == "arp_wave"
        if fine:
            turn = rng.choice(((0, 1, 2, 3, 2, 1), (0, 2, 1, 3), (0, 1, 2, 1), (3, 2, 1, 0, 1, 2), (0, 2, 3, 2, 1, 2), (0, 1, 3), (0, 3, 1, 3, 2, 3), (0, 1, 2, 3, 1)))
            order = [turn[i % len(turn)] for i in range(16)]
        else:
            a = [0, *rng.sample((1, 2, 3), 3)]
            order = a + rng.choice((a, a[::-1], a[1:] + a[:1], [a[2], a[3], a[2], a[1]]))
        quiet = set(rng.sample(range(1, len(order)), rng.choice((0, 1, 2, 3) if fine else (0, 1, 1, 2))))
        k, out = 1 if fine else 2, []
        for i, w in enumerate(order):
            if i in quiet:
                out[-1] = (out[-1][0], out[-1][1] + k, *out[-1][2:])           # se queda sonando la de antes
            else:
                out.append((i * k, k, w, 96 if i * k % 8 == 0 else rng.randrange(74, 88)))
        return out
    one = bass if kind == "bass" else chords if lid in SHAPES else arp
    a, b = one(), one()
    if rng.random() < .7:                                           # empieza igual y acaba distinto; si el primer golpe dura más de medio compás, no se corta
        first = [x for x in a if x[0] < 8 and x[0] + x[1] <= 8]
        b = first + [x for x in b if x[0] >= 8] if first and first[0][0] == a[0][0] and any(x[0] >= 8 for x in b) else b
    return a, b


def vary(lid: str, rng):
    """Una versión de ese ritmo, bajo o acompañamiento, para `drums` o `write`. Con el mismo `rng`, la misma."""
    return _vary_drums(lid, rng) if lid in DRUMS else _vary_tune(lid, rng)


def drums(doc: dict, lid: str, made: dict | None = None) -> list[dict]:
    """Las notas de ese ritmo: un compás, o los de la versión `made`."""
    end, out = M.bar(doc), []
    for p, line in (made or DRUMS[lid][1]).items():
        for k in range(len(line) // 16):
            out += [dict(at=k * end + i * STEP, len=STEP, pitch=p, vel=VEL[c]) for i, c in enumerate(line[k * 16:k * 16 + 16] * (end // (16 * STEP) + 1))
                    if c != "." and i * STEP < end]
    return out


def write(doc: dict, lid: str, start: int, length: int, made=None, skip: int = 0) -> list[dict]:
    """Las notas de un bajo o un acompañamiento entre dos pasos, con los acordes que hay puestos ahí. `at` cuenta desde `start`. `made` = `vary`; `skip`, los compases de
    esa versión que ya han pasado."""
    kind, bars = TUNES[lid][1], made or (TUNES[lid][2],)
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
            for s, n, which, vel in bars[((bar0 - start) // b + skip) % len(bars)]:
                t = bar0 + s * STEP
                e = min(t + n * STEP, bar0 + b, a1)
                if not (a0 <= t < a1 and t < bar0 + b):
                    continue
                ps = [low + (ch.tones[2] if which == "quinta" else which)] if kind == "bass" else before if which == "todas" else [(before + [before[0] + 12])[which % 4] if len(before) < 4 else before[which % 4]]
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

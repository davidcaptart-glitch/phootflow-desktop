"""Lo que se le hace a la canción, sin Qt. Cada función cambia `doc`; lo que no se puede hacer lanza `MusicError` con la frase para la persona.
Todo pasa por `Editor.do(nombre, función, …)`, que trabaja en una copia: si algo falla, la canción queda como estaba."""
from __future__ import annotations

import hashlib
import json
import os

import music.harmony as H
import music.loops as LP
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
    """name, instrument, volume, pan, room, mute, solo."""
    if not kw.keys() <= {"name", "instrument", "volume", "pan", "room", "mute", "solo"}:
        raise TypeError(f"Eso no es de una pista: {kw}")
    if "volume" in kw:
        kw["volume"] = min(M.MAX_VOLUME, max(0.0, float(kw["volume"])))
    if "pan" in kw:
        kw["pan"] = min(1.0, max(-1.0, float(kw["pan"])))
    if "room" in kw:
        kw["room"] = min(1.0, max(0.0, float(kw["room"])))
    M.find_track(doc, tid).update(kw)


def set_audio(doc: dict, pid: str, **kw) -> None:
    """Un trozo de sonido: volume, y fade_in y fade_out en muestras. Los dos fundidos nunca se cruzan: cede el otro."""
    _t, p = M.find_part(doc, pid)
    if "media" not in p or not kw.keys() <= {"volume", "fade_in", "fade_out"}:
        raise TypeError(f"Eso no es de un trozo de sonido: {kw}")
    if "volume" in kw:
        p["volume"] = min(M.MAX_VOLUME, max(0.0, float(kw["volume"])))
    for k, other in (("fade_in", "fade_out"), ("fade_out", "fade_in")):
        if k in kw:
            p[k] = min(p["dur"], max(0, int(kw[k])))
            p[other] = min(p[other], p["dur"] - p[k])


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


def add_part(doc: dict, tid: str, start: int, length: int, notes=(), loop: int = 0) -> dict:
    t = M.find_track(doc, tid)
    if t["kind"] != "notes":
        raise MusicError("Esta pista es de sonido: aquí van grabaciones y archivos.")
    if length < 1:
        raise MusicError("El trozo tiene que durar algo.")
    p = {"id": M.new_id("p"), "start": int(start), "len": int(length), "loop": max(0, int(loop)), "notes": []}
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
    cut, whole = step - p["start"], "media" not in p and untouched(p)
    if not 0 < cut or step >= M.part_end(doc, p):
        raise MusicError("Pon la línea dentro del trozo para partirlo.")
    q = dict(p, id=M.new_id("p"), start=step)
    if "media" in p:
        n = M.at(doc, step) - M.at(doc, p["start"])
        q.update({"in": p["in"] + n, "dur": p["dur"] - n, "fade_in": 0})
        p.update(dur=n, fade_out=0)
    else:
        if p["loop"] and cut % p["loop"]:
            unroll(doc, pid)                                        # el corte cae en medio de una vuelta: sus notas pasan a ser normales
            q = dict(p, id=q["id"], start=step)
        elif p["loop"]:
            q["len"], p["len"] = p["len"] - cut, cut
            q["notes"] = [dict(n, id=M.new_id("n")) for n in p["notes"]]
            _put(doc, t, q)
            return q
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
        f = q.pop("follow", None)
        if whole:                                                   # las dos mitades siguen siendo el mismo acompañamiento
            if cut % M.bar(doc) == 0:
                q["follow"] = dict(f, skip=f["skip"] + cut // M.bar(doc), seen=[[a - cut, n, c] for a, n, c in f["seen"] if a + n > cut], sig=_sig(q))
            p["follow"] = dict(f, sig=_sig(p))
    _put(doc, t, q)
    return q


def set_loop(doc: dict, pid: str, loop: int) -> None:
    """Que lo escrito en los primeros `loop` pasos se repita hasta el final del trozo; 0 = no repetir."""
    p = M.find_part(doc, pid)[1]
    if "media" in p:
        raise MusicError("Un sonido no se puede repetir así: ponlo otra vez detrás.")
    p["loop"] = max(0, int(loop))


def unroll(doc: dict, pid: str) -> None:
    """Las vueltas del bucle pasan a ser notas normales, para poder cambiar una sola. Suena igual."""
    p = M.find_part(doc, pid)[1]
    k = p.get("loop")
    if k:
        p["notes"] = [dict(n, id=n["id"] if not r else M.new_id("n"), at=n["at"] + r, len=min(n["len"], k - n["at"]))
                      for r in range(0, p["len"], k) for n in p["notes"] if n["at"] < k and n["at"] + r < p["len"]]
        p["loop"] = 0


def add_loop(doc: dict, tid: str, start: int, length: int, lid: str, cfg: str = "", made=None) -> dict:
    """Un bucle de PhootFlow (o su versión `made`, de `loops.vary`) o de los tuyos en una pista de notas, durante `length`."""
    if lid in LP.DRUMS:
        if M.find_track(doc, tid).get("instrument") != M.DRUMS:
            raise MusicError("Ese ritmo es para una pista de batería.")
        turn = min(length, M.bar(doc) * (len(next(iter(made.values()))) // 16 if made else 1))
        return add_part(doc, tid, start, length, [n for n in LP.drums(doc, lid, made) if n["at"] < turn], turn)
    if lid in LP.TUNES:
        if M.find_track(doc, tid).get("instrument") == M.DRUMS:
            raise MusicError("Eso no se puede tocar con la batería.")
        p = add_part(doc, tid, start, length, LP.write(doc, lid, start, length, made))
        p["follow"] = {"id": lid, "made": json.loads(json.dumps(made)), "skip": 0, "seen": _under(doc, start, length), "sig": _sig(p)}
        return p
    got = next((x for x in LP.own(cfg) if x["id"] == lid), None) if cfg else None
    if got is None:
        raise MusicError("Ese bucle ya no está.")
    return add_part(doc, tid, start, length, got["notes"], got["len"])


# --- los bajos y acompañamientos se acuerdan de qué son y con qué acordes se escribieron (`follow`), hasta que alguien toca sus notas
def _sig(p: dict) -> str:
    return hashlib.sha256(repr(sorted((n["at"], n["len"], n["pitch"], n["vel"]) for n in p["notes"])).encode()).hexdigest()[:16]


def _under(doc: dict, start: int, length: int) -> list:
    """Los acordes de debajo de un tramo: [[desde su principio, cuánto, cuál]…]; dos seguidos iguales son uno."""
    return _joined([[c["start"] - start, c["len"], c["name"]] for c in doc["chords"]], length)


def _joined(rows, length: int) -> list:
    out = []
    for a, n, name in rows:
        a, z, c = max(0, a), min(length, a + n), H.parse(name)
        if z <= a or c is None:
            continue
        if out and out[-1][0] + out[-1][1] == a and H.parse(out[-1][2]).root == c.root and H.parse(out[-1][2]).kind == c.kind:
            out[-1][1] += z - a
        else:
            out.append([a, z - a, name])
    return out


def _same(a, b) -> bool:
    def key(rows):
        return [(x, n, H.parse(name).root, H.parse(name).kind) for x, n, name in rows]
    return key(a) == key(b)


def untouched(p: dict) -> bool:
    """¿Es un acompañamiento tal como se puso? Con una sola nota cambiada a mano, ya no."""
    f = p.get("follow")
    return bool(f) and not p["loop"] and f["id"] in LP.TUNES and f["sig"] == _sig(p)


def behind(doc: dict) -> list[str]:
    """Los trozos que suenan con acordes que ya no están puestos ahí. Los tocados a mano no cuentan."""
    out = []
    for t in doc["tracks"]:
        for p in t["parts"] if t["kind"] == "notes" and t["instrument"] != M.DRUMS else ():
            if p.get("follow") and not p["loop"]:
                now = _under(doc, p["start"], p["len"])
                if now and not _same(now, _joined(p["follow"]["seen"], p["len"])) and untouched(p):
                    out.append(p["id"])
    return out


def follow_chords(doc: dict) -> int:
    """Escribe otra vez, con los acordes de ahora, los acompañamientos que se quedaron atrás: el mismo dibujo. Cuántos."""
    ids = behind(doc)
    for pid in ids:
        p = M.find_part(doc, pid)[1]
        f, p["notes"] = p["follow"], []
        add_notes(doc, pid, LP.write(doc, f["id"], p["start"], p["len"], f["made"], f["skip"]))
        p["follow"] = dict(f, seen=_under(doc, p["start"], p["len"]), sig=_sig(p))
    return len(ids)


# ------------------------------------------------------------------ acordes
def set_chord(doc: dict, start: int, length: int, name: str) -> dict:
    """Un acorde en ese hueco. Lo que hubiera debajo se recorta: dos nunca suenan a la vez."""
    c = H.parse(name)
    if c is None:
        raise MusicError(f"No conozco el acorde «{name}». Prueba con «La m», «Do7» o «Sol sus4».")
    if start < 0 or length < 1:
        raise MusicError("El acorde tiene que durar algo.")
    clear_chords(doc, start, length)
    new = {"id": M.new_id("s"), "name": H.name_of(c), "start": int(start), "len": int(length)}
    doc["chords"] = sorted(doc["chords"] + [new], key=lambda x: x["start"])
    return new


def clear_chords(doc: dict, start: int, length: int) -> None:
    """Sin acordes entre esos dos pasos."""
    out, end = [], start + length
    for c in doc["chords"]:
        a, b = c["start"], c["start"] + c["len"]
        if a < start:
            out.append(dict(c, len=min(b, start) - a))
        if b > end:
            out.append(dict(c, id=c["id"] if a >= start else M.new_id("s"), start=max(a, end), len=b - max(a, end)))
    doc["chords"] = sorted(out, key=lambda x: x["start"])


def put_progression(doc: dict, start: int, names, each: int = 0) -> None:
    """Varios acordes seguidos, `each` pasos cada uno (0 = un compás)."""
    each = each or M.bar(doc)
    for i, n in enumerate(names):
        set_chord(doc, start + i * each, each, n)


# ------------------------------------------------------------------ partes de la canción
def set_section(doc: dict, start: int, length: int, name: str) -> dict:
    """Intro, verso, estribillo… Recorta las de debajo, como los acordes."""
    if start < 0 or length < 1 or not str(name).strip():
        raise MusicError("Esa parte necesita un nombre y durar algo.")
    rest = {"chords": doc["sections"]}
    clear_chords(rest, start, length)
    new = {"id": M.new_id("s"), "name": str(name).strip(), "start": int(start), "len": int(length)}
    doc["sections"] = sorted(rest["chords"] + [new], key=lambda x: x["start"])
    return new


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
            if not 0 <= n["at"] < M.turn(p):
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


def lay_notes(doc: dict, tid: str, notes) -> list[str]:
    """Notas en una pista, con `at` desde el principio de la canción: cada una va al trozo que tenga debajo. Donde no hay, se alarga el que acabe justo
    ahí (si no se repite) o se hace uno de compases enteros. Devuelve sus ids."""
    t, b, out = M.find_track(doc, tid), M.bar(doc), []
    if t["kind"] != "notes":
        raise MusicError("Esta pista es de sonido: las notas van en una pista de notas.")
    for n in sorted(notes, key=lambda n: n["at"]):
        p = next((q for q in t["parts"] if q["start"] <= n["at"] < q["start"] + q["len"]), None)
        if p is None:
            before = max((q["start"] + q["len"] for q in t["parts"] if q["start"] + q["len"] <= n["at"]), default=0)
            after = min((q["start"] for q in t["parts"] if q["start"] > n["at"]), default=1 << 40)
            a, z = max(before, n["at"] // b * b), min(after, (n["at"] // b + 1) * b)
            p = next((q for q in t["parts"] if q["start"] + q["len"] == a and not q["loop"]), None) if a else None
            if p is not None:
                p["len"] += z - a
            else:
                p = add_part(doc, tid, a, z - a)
        out += add_notes(doc, p["id"], [dict(n, at=(n["at"] - p["start"]) % M.turn(p))])
    return out


def duplicate_part(doc: dict, pid: str) -> dict:
    """Otro igual, detrás de este o en el primer hueco donde quepa."""
    t, p = M.find_part(doc, pid)
    q = M.clone(p)
    q["id"] = M.new_id("p")
    for n in q.get("notes", ()):
        n["id"] = M.new_id("n")
    b = M.bar(doc)
    ends = [M.part_end(doc, p)] + [M.part_end(doc, x) for x in t["parts"] if M.part_end(doc, x) > p["start"]]
    for a in sorted(ends):
        q["start"] = -(-a // b) * b if "media" in q else a
        if not any(x["start"] < M.part_end(doc, q) and q["start"] < M.part_end(doc, x) for x in t["parts"]):
            break
    _put(doc, t, q)
    return q


def clear_track(doc: dict, tid: str, a: int, b: int) -> None:
    """Deja una pista sin nada entre dos pasos: lo que cruza se parte."""
    for at in (a, b):
        p = next((p for p in M.find_track(doc, tid)["parts"] if p["start"] < at < M.part_end(doc, p)), None)
        if p:
            split_part(doc, p["id"], at)
    t = M.find_track(doc, tid)
    t["parts"] = [p for p in t["parts"] if not (a <= p["start"] < b)]
    _tidy_media(doc)


def square_notes(doc: dict, pid: str, ids, grid: int) -> None:
    """Las notas, a la línea más cercana de la rejilla."""
    _t, p = M.find_part(doc, pid)
    for n in p["notes"]:
        if n["id"] in ids:
            n["at"] = min(M.snap(n["at"], grid), M.turn(p) - 1)


def remove_section(doc: dict, sid: str) -> None:
    """Solo su nombre: la música se queda."""
    doc["sections"] = [s for s in doc["sections"] if s["id"] != sid]


# --- ordenar la canción por partes: cada una va con sus trozos, sus acordes y su nombre
def _section(doc: dict, sid: str) -> dict:
    s = next((s for s in doc["sections"] if s["id"] == sid), None)
    if s is None:
        raise MusicError("Esa parte ya no está.")
    return s


def _lay_out(doc: dict, blocks) -> None:
    """La canción, hecha con esos tramos [(desde, hasta)] uno detrás de otro. Uno repetido se copia; lo que no está en ninguno se va."""
    for at in sorted({x for b in blocks for x in b}):
        for t in doc["tracks"]:
            p = next((p for p in t["parts"] if p["start"] < at < M.part_end(doc, p)), None)
            if p:
                split_part(doc, p["id"], at)
        for rows in (doc["chords"], doc["sections"]):
            for c in [c for c in rows if c["start"] < at < c["start"] + c["len"]]:
                rows.append(dict(c, id=M.new_id("s"), start=at, len=c["start"] + c["len"] - at))
                c["len"] = at - c["start"]
    parts, rows, to, seen = {t["id"]: [] for t in doc["tracks"]}, {"chords": [], "sections": []}, 0, set()
    for a, b in blocks:
        def mine(x):
            if not a <= x["start"] < b:
                return None
            y = M.clone(x)
            if x["id"] in seen:                                     # la segunda vez que sale es otra
                y["id"] = M.new_id("p" if "notes" in x or "media" in x else "s")
                for n in y.get("notes", ()):
                    n["id"] = M.new_id("n")
            y["start"] += to - a
            return y
        for t in doc["tracks"]:
            for p in t["parts"]:
                q = mine(p)
                if q:
                    if "media" in q:                                # sus muestras, sin pasarse por el redondeo de su sitio nuevo
                        n = M.part_end(doc, p) - p["start"]
                        q["dur"] = max(1, min(q["dur"], M.at(doc, q["start"] + n) - M.at(doc, q["start"])))
                    parts[t["id"]].append(q)
        for k, out in rows.items():
            out += [y for y in map(mine, doc[k]) if y]
        seen |= {x["id"] for group in (*(t["parts"] for t in doc["tracks"]), doc["chords"], doc["sections"]) for x in group if a <= x["start"] < b}
        to += b - a
    for t in doc["tracks"]:
        t["parts"] = sorted(parts[t["id"]], key=lambda p: p["start"])
    doc.update(rows)
    _tidy_media(doc)


def _end(doc: dict) -> int:
    return max(M.length(doc), max((c["start"] + c["len"] for c in doc["chords"]), default=0))


def _blocks(*cuts) -> list:
    return [(a, b) for a, b in cuts if b > a]


def move_section(doc: dict, sid: str, by: int) -> None:
    """La parte cambia el sitio con la de antes (−1) o la de después (1), con toda su música."""
    s, rows = _section(doc, sid), sorted(doc["sections"], key=lambda s: s["start"])
    i = rows.index(s) + (1 if by > 0 else -1)
    if not 0 <= i < len(rows):
        raise MusicError("No hay otra parte por ese lado.")
    a, b = sorted((s, rows[i]), key=lambda s: s["start"])
    a0, a1, b0, b1 = a["start"], a["start"] + a["len"], b["start"], b["start"] + b["len"]
    _lay_out(doc, _blocks((0, a0), (b0, b1), (a1, b0), (a0, a1), (b1, _end(doc))))


def repeat_section(doc: dict, sid: str) -> dict:
    """La misma otra vez, justo detrás; lo que venía después se corre. Devuelve la nueva."""
    s = _section(doc, sid)
    a, b = s["start"], s["start"] + s["len"]
    _lay_out(doc, _blocks((0, b), (a, b), (b, _end(doc))))
    return next(x for x in doc["sections"] if x["start"] == b)


def cut_section(doc: dict, sid: str) -> None:
    """Fuera la parte con su música; lo de detrás ocupa su sitio."""
    s = _section(doc, sid)
    _lay_out(doc, _blocks((0, s["start"]), (s["start"] + s["len"], _end(doc))))


def transpose(doc: dict, tones: int) -> None:
    """Toda la canción más aguda o más grave: notas, acordes y tono. La batería y las grabaciones, no."""
    ns = [n for t in doc["tracks"] if t["kind"] == "notes" and t["instrument"] != M.DRUMS for p in t["parts"] for n in p["notes"]]
    if any(not 0 <= n["pitch"] + tones <= 127 for n in ns):
        raise MusicError("No hay notas más allá.")
    own = [p for t in doc["tracks"] if t["kind"] == "notes" for p in t["parts"] if untouched(p)]
    for n in ns:
        n["pitch"] += tones

    def up(name):
        c = H.parse(name)
        return H.name_of(H.Chord((c.root + tones) % 12, c.kind)) if c else name
    k = H.key_of(up(doc["key"])) if doc["key"] else None
    doc["key"] = H.name_of(k) if k else doc["key"]
    for c in doc["chords"]:
        x = H.parse(up(c["name"]))
        c["name"] = H.name_of(H.Chord(x.root, x.kind, bool(k and k.flat))) if x else c["name"]
    for p in own:
        p["follow"] = dict(p["follow"], seen=[[a, n, up(c)] for a, n, c in p["follow"]["seen"]], sig=_sig(p))


def relink(doc: dict, mid: str, rec: dict) -> None:
    """El sonido `mid` está ahora en otro sitio. Si es más corto, los trozos se quedan con lo que haya."""
    doc["media"][mid] = dict(rec, id=mid)
    for t in doc["tracks"]:
        for p in t["parts"]:
            if p.get("media") == mid:
                p["in"] = min(p["in"], rec["duration"] - 1)
                p["dur"] = min(p["dur"], rec["duration"] - p["in"])


def played(doc: dict, presses, grid: int = 0) -> list[dict]:
    """Lo tocado en directo, como notas de la canción (`at` desde el principio). `presses` = [(muestra al pulsar, al soltar, nota, fuerza)]."""
    out = []
    for on, off, pitch, vel in presses:
        a, b = M.step_at(doc, max(0, on)), M.step_at(doc, max(0, off))
        a, b = M.snap(a, grid), M.snap(b, grid)
        out.append(dict(at=a, len=max(b - a, grid or M.BEAT // 16), pitch=int(pitch), vel=int(vel)))
    return sorted(out, key=lambda n: (n["at"], n["pitch"]))

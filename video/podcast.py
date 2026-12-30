"""PODCAST: varias cámaras y micrófonos de una misma charla, sin Qt. Es un proyecto de VIDEO normal con una clave más; su resultado son trozos normales.

    doc["podcast"] = {people: [{id, name}], ref: ficha de la cámara que marca el tiempo,
                      cams: [{media, person, offset, drift, ok, why}]     person «» = plano general
                      mics: [{media, person, …igual}]                     person «» = grabadora o mesa: todos juntos
                      talk: [[a, b, person]], shots: [{a, b, cam, state}], quiet: [{a, b, off}], sound: ficha de la mezcla}

- Todo va en **imágenes** contadas desde el principio de la cámara de referencia. Lo grabado no se toca nunca.
- `line_up` las pone a la vez por el sonido; `listen` dice quién habla por el micrófono de cada uno (o el sonido de su cámara): solo compara volúmenes,
  no guarda nada de ninguna voz. `propose` **propone** planos; lo aceptado y lo puesto a mano no se cambia al volver a proponer.
- `quiet` = silencios largos que se pueden tachar. `build` lo pasa a la línea de tiempo: planos seguidos y el sonido ya mezclado debajo.
Adaptado del editor de podcast de David (D-543)."""
from __future__ import annotations

import wave

import numpy as np

import sound_core.many as Y
import video.model as M
from sound_core import RATE
from video.model import VideoError

LOW = 8000                                   # para poner a la vez basta con esto
STEP = Y.HOP / RATE                          # quién habla, cada 20 ms
SPEAKS, CLEAR = -20.0, 6.0                   # dB: por debajo de su voz calla; y lo que hay que sacar a los demás para ser quien habla
SHOT, TALK = 2.0, .4                         # segundos: ni un plano ni un turno más cortos
LONG, BREAK, QUICK = 25.0, 4.0, 2.5          # un plano largo respira con el general; un tira y afloja se ve en general
PAUSE, KEEP = 1.5, .3                        # silencio que merece quitarse, y lo que se deja a cada lado
PROPOSED, ACCEPTED, HAND = "proposed", "accepted", "hand"


def new(doc: dict, cams: list[tuple[str, str]], mics: list[tuple[str, str]] = ()) -> dict:
    """`cams` y `mics` = [(ficha, nombre de la persona o «»)]. La referencia es el primer general con sonido o, si no, la primera cámara con sonido."""
    if not cams:
        raise VideoError("Hace falta al menos una cámara.")
    for m, _p in [*cams, *mics]:
        if m not in doc["media"]:
            raise VideoError("Ese archivo no está en el proyecto.")
    if any(doc["media"][m]["kind"] != "video" for m, _p in cams):
        raise VideoError("Una cámara tiene que ser un vídeo.")
    names = list(dict.fromkeys(p.strip() for _m, p in [*cams, *mics] if p.strip()))
    people = [{"id": f"p{i + 1}", "name": n} for i, n in enumerate(names)]
    who = {p["name"]: p["id"] for p in people} | {"": ""}

    def slot(m, p):
        return {"media": m, "person": who[p.strip()], "offset": 0.0, "drift": 0.0, "ok": False, "why": "sin poner a la vez"}
    pod = {"people": people, "cams": [slot(*x) for x in cams], "mics": [slot(*x) for x in mics], "talk": [], "shots": [], "quiet": [], "sound": ""}
    order = sorted(pod["cams"], key=lambda c: (not doc["media"][c["media"]].get("sound"), bool(c["person"])))
    pod["ref"] = order[0]["media"]
    order[0].update(ok=True, why="")
    if not any(t["clips"] for t in doc["tracks"]):
        doc["fps"] = M.fps_near(float(doc["media"][pod["ref"]].get("fps") or 0))
    doc["podcast"] = pod
    return pod


def _pod(doc: dict) -> dict:
    if not doc.get("podcast"):
        raise VideoError("Elige primero las cámaras.")
    return doc["podcast"]


def length(doc: dict) -> int:
    """Imágenes que dura la charla: lo que dura la cámara de referencia."""
    return int(M.T(doc["media"][_pod(doc)["ref"]]["duration"]) * M.fps_of(doc) // 1)


def name_of(doc: dict, person: str) -> str:
    return next((p["name"] for p in _pod(doc)["people"] if p["id"] == person), "Todos")


# ------------------------------------------------------------------ a la vez
def _low(x) -> np.ndarray:
    k = RATE // LOW
    out = np.empty(len(x) // k, np.float32)
    for a in range(0, len(out), LOW * 60):
        b = min(a + LOW * 60, len(out))
        out[a:b] = np.asarray(x[a * k:b * k], np.float32).mean(1).reshape(-1, k).mean(1)
    return out


def line_up(doc: dict, pcm, progress=None, cancelled=None) -> list[dict]:
    """`pcm(ficha)` → int16 (n, 2) a 48 kHz, o None. Pone a la vez cámaras y micrófonos; devuelve los que no se han podido (`why`). Los puestos a mano
    (`hand`) se respetan."""
    pod = _pod(doc)
    ref = pcm(doc["media"][pod["ref"]])
    if ref is None or not len(ref):
        raise VideoError("Ninguna cámara tiene sonido: hay que ponerlas a la vez a mano.")
    ref, every = _low(ref), [s for s in pod["cams"] + pod["mics"] if s["media"] != pod["ref"] and not s.get("hand")]
    for i, s in enumerate(every):
        if cancelled and cancelled():
            raise Y.Cancelled()
        x = pcm(doc["media"][s["media"]])
        got = Y.Sync(ok=False, why="no tiene sonido") if x is None or not len(x) else Y.sync(ref, _low(x), LOW)
        s.update(offset=got.offset, drift=got.drift, ok=got.ok, why=got.why)
        if progress:
            progress((i + 1) / len(every))
    return [s for s in every if not s["ok"]]


def set_offset(doc: dict, media: str, seconds: float) -> None:
    """A mano: el principio de la charla está en ese segundo de este archivo."""
    for s in _pod(doc)["cams"] + _pod(doc)["mics"]:
        if s["media"] == media:
            s.update(offset=float(seconds), drift=0.0, ok=True, why="", hand=True)


class _Placed:
    """El sonido de un archivo, puesto a la vez que la referencia; se lee por trozos."""

    def __init__(self, x, s: dict, n: int):
        self.x, self.off, self.drift, self.n = x, s["offset"] * RATE, s["drift"], n

    def __len__(self) -> int:
        return self.n

    def __getitem__(self, k: slice) -> np.ndarray:
        a, b, _ = k.indices(self.n)
        at = a + self.off + self.drift * a
        i, m = int(np.floor(at)), b - a
        if not self.drift:
            i = int(round(at))
            return self._take(i, i + m)
        t = np.arange(m) * (1 + self.drift) + (at - i)
        y = self._take(i, i + int(t[-1]) + 2 if m else i).astype(np.float32)
        return np.stack([np.interp(t, np.arange(len(y)), y[:, c]) for c in (0, 1)], 1)

    def _take(self, a: int, b: int) -> np.ndarray:
        out = np.zeros((b - a, 2), np.int16)
        i, j = max(a, 0), min(b, len(self.x))
        if j > i:
            out[i - a:j - a] = self.x[i:j]
        return out


def _ears(doc: dict, pcm) -> dict[str, dict]:
    """De cada persona, lo que mejor la oye: su micrófono o, si no tiene, el sonido de su cámara."""
    pod, out = _pod(doc), {}
    for p in pod["people"]:
        for s in pod["mics"] + pod["cams"]:
            if s["person"] == p["id"] and s["ok"] and pcm(doc["media"][s["media"]]) is not None:
                out[p["id"]] = s
                break
    return out


def _placed(doc: dict, pcm, s: dict) -> _Placed:
    return _Placed(pcm(doc["media"][s["media"]]), s, int(length(doc) * M.frame_dur(doc) * RATE))


# ------------------------------------------------------------------ quién habla
def _runs(v: np.ndarray) -> list[list[int]]:
    """[principio, final, valor] de cada racha."""
    if not len(v):
        return []
    e = [0, *(np.flatnonzero(np.diff(v)) + 1).tolist(), len(v)]
    return [[a, b, int(v[a])] for a, b in zip(e, e[1:])]


def _calm(v: np.ndarray, k: int, least: int) -> list[list[int]]:
    """Las rachas sin temblores: en cada momento manda lo que más suena alrededor, y lo más corto que `least` se lo queda lo de antes."""
    if not len(v):
        return []
    w, kinds = np.ones(k | 1), np.unique(v)
    v = kinds[np.stack([np.convolve(np.pad((v == x).astype(float), k // 2, "edge"), w, "valid")[:len(v)] for x in kinds]).argmax(0)]
    out: list[list[int]] = []
    for r in _runs(v):
        if out and (r[1] - r[0] < least or r[2] == out[-1][2] or (len(out) == 1 and out[0][1] - out[0][0] < least)):
            if out[-1][1] - out[-1][0] < least <= r[1] - r[0]:
                out[-1][2] = r[2]                         # la primera era un suspiro: es de la que viene
            out[-1][1] = r[1]
        else:
            out.append(r)
    return out


def listen(doc: dict, pcm) -> dict:
    """Rellena `talk` y `quiet`. Devuelve {deaf: [personas sin sonido propio], doubt: parte del tiempo en que no se distingue quién habla}."""
    pod, ears = _pod(doc), _ears(doc, pcm)
    ids = [p["id"] for p in pod["people"] if p["id"] in ears]
    out = {"deaf": [p["id"] for p in pod["people"] if p["id"] not in ears], "doubt": 0.0}
    n, rate = length(doc), M.fps_of(doc)
    pod["talk"], old = [], [q for q in pod["quiet"] if q["off"]]
    whole = next((s for s in pod["mics"] if not s["person"] and s["ok"]), None) or next(s for s in pod["cams"] if s["media"] == pod["ref"])
    src = [Y.Source(_placed(doc, pcm, ears[i])) for i in ids]
    if not src and pcm(doc["media"][whole["media"]]) is not None:
        src = [Y.Source(_placed(doc, pcm, whole))]                       # no se sabe quién, pero sí cuándo se calla
    if not src:
        return out

    def frame(k: int) -> int:
        return min(n, round(k * STEP * float(rate)))
    w = np.ones(9) / 9
    lvl = np.stack([10 * np.log10(np.convolve(np.pad(s.power, 4, "edge"), w, "valid") / max(s.voice ** 2, 1e-10) + 1e-9) for s in src])
    on = lvl > np.clip(np.percentile(lvl, 5, axis=1, keepdims=True) + 5, SPEAKS, -8)       # en una sala ruidosa, por encima de su ruido
    if ids:
        top = lvl.argmax(0)
        rest = np.sort(lvl, 0)[-2] if len(ids) > 1 else np.full(lvl.shape[1], -99.0)
        sure = lvl.max(0) - rest >= CLEAR
        out["doubt"] = float((on.any(0) & ~sure).sum() / max(1, on.any(0).sum()))
        who = np.where(on.any(0), np.where(sure, top, -2), -1)           # −1 nadie, −2 varios a la vez
        pod["talk"] = [[frame(a), frame(b), ids[x] if x >= 0 else ""] for a, b, x in _calm(who, 15, int(TALK / STEP)) if x != -1]
    k = int(KEEP / STEP)
    pod["quiet"] = [{"a": frame(a + k), "b": frame(b - k), "off": any(q["a"] < frame(b) and frame(a) < q["b"] for q in old)}
                    for a, b, x in _runs(on.any(0).astype(int)) if not x and (b - a) * STEP >= PAUSE]
    return out


# ------------------------------------------------------------------ planos
def covers(doc: dict, cam: dict, a: int, b: int) -> bool:
    """¿Estaba grabando esa cámara todo ese rato?"""
    if cam["media"] == _pod(doc)["ref"]:
        return True
    d, t0, t1 = float(M.frame_dur(doc)), a * float(M.frame_dur(doc)), b * float(M.frame_dur(doc))
    return cam["ok"] and t0 + cam["offset"] + cam["drift"] * t0 >= 0 and t1 + cam["offset"] + cam["drift"] * t1 <= float(doc["media"][cam["media"]]["duration"]) - d


def _settled(doc: dict) -> list[dict]:
    return [s for s in _pod(doc)["shots"] if s["state"] != PROPOSED]


def propose(doc: dict) -> int:
    """Rehace los planos que nadie ha decidido. Devuelve cuántos quedan propuestos."""
    pod, n, rate = _pod(doc), length(doc), float(M.fps_of(doc))
    ids = [p["id"] for p in pod["people"]]
    who = np.full(n, -1)
    for a, b, p in pod["talk"]:
        if p in ids:
            who[a:b] = ids.index(p)
    wide = [c for c in pod["cams"] if not c["person"]]
    runs = _calm(who, max(1, int(.7 * rate)), int(SHOT * rate)) if n else []
    if wide:
        runs = _breathe(runs, int(LONG * rate), int(BREAK * rate), int(QUICK * rate))
    turn: dict[int, int] = {}
    last, shots = pod["ref"], []
    for a, b, x in _apart(doc, runs, ids, int(SHOT * rate)):
        mine = [c for c in pod["cams"] if x >= 0 and c["person"] == ids[x] and covers(doc, c, a, b)]
        opts = mine or [c for c in wide if covers(doc, c, a, b)]
        if opts:
            last = opts[turn.get(x, 0) % len(opts)]["media"]             # si tiene varias cámaras, se turnan
            turn[x] = turn.get(x, 0) + 1
        elif not covers(doc, _cam(doc, last), a, b):
            last = pod["ref"]
        shots.append({"a": a, "b": b, "cam": last, "state": PROPOSED})
    for s in _settled(doc):                                              # lo decidido, encima y en su sitio
        shots = _over(shots, dict(s))
    pod["shots"] = _joined(shots)
    return sum(s["state"] == PROPOSED for s in pod["shots"])


def _span(doc: dict, cam: dict) -> tuple[int, int]:
    """Las imágenes de la charla que grabó esa cámara, justas."""
    n = length(doc)
    if cam["media"] == _pod(doc)["ref"] or not cam["ok"]:
        return 0, n if cam["ok"] else 0
    d, k = float(M.frame_dur(doc)), 1 + cam["drift"]
    a = max(0, int(np.ceil(-cam["offset"] / k / d)))
    b = min(n, int((float(doc["media"][cam["media"]]["duration"]) - d - cam["offset"]) / k / d))
    while a < b and not covers(doc, cam, a, a + 1):
        a += 1
    while b > a and not covers(doc, cam, b - 1, b):
        b -= 1
    return a, b


def _apart(doc: dict, runs: list, ids: list, least: int) -> list:
    """Quien habla cuando su cámara aún no grababa (o ya no): su turno se parte ahí en vez de perderse entero. Ni un trozo más corto que la mitad de un plano."""
    out = []
    for a, b, x in runs:
        mine = [_span(doc, c) for c in _pod(doc)["cams"] if x >= 0 and c["person"] == ids[x]]
        got = max(((max(a, i), min(b, j)) for i, j in mine), key=lambda s: s[1] - s[0], default=(a, b))
        i, j = got
        i, j = i if i == a else max(i, a + least // 2), j if j == b else min(j, b - least // 2)
        if j - i < least or (i, j) == (a, b):
            out.append([a, b, x])
        else:
            out += [r for r in ([a, i, -1], [i, j, x], [j, b, -1]) if r[1] > r[0]]
    return out


def _breathe(runs: list, long: int, length_: int, quick: int) -> list:
    out: list = []
    i = 0
    while i < len(runs):
        j = i
        while j < len(runs) and runs[j][2] >= 0 and runs[j][1] - runs[j][0] < quick:
            j += 1
        if j - i >= 2:
            out.append([runs[i][0], runs[j - 1][1], -1])
            i = j
            continue
        a, b, x = runs[i]
        k = (b - a - length_) // (long + length_) if x >= 0 else 0
        at = a
        for q in range(1, k + 1):
            m = a + (b - a) * q // (k + 1) - length_ // 2
            out += [[at, m, x], [m, m + length_, -1]]
            at = m + length_
        out.append([at, b, x])
        i += 1
    joined: list = []
    for r in out:
        if joined and joined[-1][2] == r[2]:
            joined[-1][1] = r[1]
        else:
            joined.append(list(r))
    return joined


def _over(shots: list[dict], new_: dict) -> list[dict]:
    """`new_` encima de lo que haya: lo de debajo se recorta o se parte."""
    out = []
    for s in shots:
        if s["b"] <= new_["a"] or s["a"] >= new_["b"]:
            out.append(s)
            continue
        if s["a"] < new_["a"]:
            out.append(dict(s, b=new_["a"]))
        if s["b"] > new_["b"]:
            out.append(dict(s, a=new_["b"]))
    return sorted(out + [new_], key=lambda s: s["a"])


def _joined(shots: list[dict]) -> list[dict]:
    out: list[dict] = []
    for s in shots:
        if s["b"] <= s["a"]:
            continue
        if out and out[-1]["cam"] == s["cam"] and out[-1]["state"] == s["state"]:
            out[-1]["b"] = s["b"]
        else:
            out.append(dict(s))
    return out


def _cam(doc: dict, media: str) -> dict:
    c = next((c for c in _pod(doc)["cams"] if c["media"] == media), None)
    if c is None:
        raise VideoError("Esa cámara no es de esta charla.")
    return c


def shot_at(doc: dict, f: int) -> int:
    return next((i for i, s in enumerate(_pod(doc)["shots"]) if s["a"] <= f < s["b"]), -1)


def accept(doc: dict, i: int | None = None) -> None:
    """Uno, o todos (None)."""
    for k, s in enumerate(_pod(doc)["shots"]):
        if s["state"] == PROPOSED and i in (None, k):
            s["state"] = ACCEPTED


def set_cam(doc: dict, i: int, media: str) -> None:
    s, c = _pod(doc)["shots"][i], _cam(doc, media)
    if not covers(doc, c, s["a"], s["b"]):
        raise VideoError("Esa cámara no estaba grabando en ese momento.")
    s.update(cam=media, state=HAND)


def show(doc: dict, a: int, b: int, media: str) -> None:
    """De `a` a `b`, esa cámara, a mano."""
    a, b = max(0, a), min(length(doc), b)
    if b <= a:
        return
    if not covers(doc, _cam(doc, media), a, b):
        raise VideoError("Esa cámara no estaba grabando en ese momento.")
    _pod(doc)["shots"] = _joined(_over(_pod(doc)["shots"], {"a": a, "b": b, "cam": media, "state": HAND}))


def move_cut(doc: dict, i: int, f: int) -> int:
    """El cambio entre el plano `i` y el siguiente, a la imagen `f`; ninguno se queda en menos de medio segundo. Devuelve dónde ha quedado."""
    p, q = _pod(doc)["shots"][i:i + 2]
    least = min(int(M.fps_of(doc) / 2), (q["b"] - p["a"]) // 2)
    f = max(p["a"] + least, min(f, q["b"] - least))
    if not covers(doc, _cam(doc, p["cam"]), p["a"], f) or not covers(doc, _cam(doc, q["cam"]), f, q["b"]):
        raise VideoError("Una de las dos cámaras no estaba grabando ahí.")
    p.update(b=f, state=HAND)
    q.update(a=f, state=HAND)
    return f


def strike(doc: dict, i: int | None = None, off: bool = True) -> None:
    """Tacha (o recupera) un silencio, o todos."""
    for k, q in enumerate(_pod(doc)["quiet"]):
        if i in (None, k):
            q["off"] = off


# ------------------------------------------------------------------ sonido y montaje
def mix(doc: dict, pcm, out: str, progress=None, cancelled=None) -> list[str]:
    """El sonido de la charla en un WAV aparte: los micrófonos de cada uno, bajando los de quien calla; si no hay, la grabadora, reparada con el resto donde
    falle; y si tampoco, las cámaras. Devuelve las fichas usadas."""
    pod = _pod(doc)

    def ok(s):
        return s["ok"] and pcm(doc["media"][s["media"]]) is not None
    own, main, cams = [s for s in pod["mics"] if s["person"] and ok(s)], [s for s in pod["mics"] if not s["person"] and ok(s)], [s for s in pod["cams"] if ok(s)]
    use, how = (own, Y.mix) if own and (len(own) > 1 or not main) else (main + own + cams, Y.repair) if main else (cams, Y.mix)
    if not use:
        raise VideoError("Ni las cámaras ni los micrófonos tienen sonido.")
    raw = out + ".pcm"
    try:
        how([_placed(doc, pcm, s) for s in use], raw, progress, cancelled)
        x = np.memmap(raw, "<i2", "r")
        with wave.open(out, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(RATE)
            for a in range(0, len(x), RATE * 20):
                w.writeframesraw(x[a:a + RATE * 20].tobytes())
        del x
    finally:
        Y.drop(raw)
    return [s["media"] for s in use]


def kept(doc: dict) -> list[tuple[int, int]]:
    """Lo que queda después de quitar los silencios tachados."""
    out, at = [], 0
    for q in sorted((q for q in _pod(doc)["quiet"] if q["off"]), key=lambda q: q["a"]):
        if q["a"] > at:
            out.append((at, q["a"]))
        at = max(at, q["b"])
    n = length(doc)
    return out + ([(at, n)] if n > at else [])


def _pieces(doc: dict, a: int, b: int) -> list[list]:
    """[principio, final, cámara] de esa parte. Lo que un silencio quitado deja en un suspiro se lo queda el plano de al lado, si su cámara grababa."""
    out = [[max(a, s["a"]), min(b, s["b"]), s["cam"], s["b"] - s["a"]] for s in _pod(doc)["shots"] if min(b, s["b"]) > max(a, s["a"])]
    least = float(M.fps_of(doc)) * SHOT / 2
    i = 0
    while i < len(out):
        p = out[i]
        if p[1] - p[0] < min(least, p[3]):
            for k in (i - 1, i + 1):
                if 0 <= k < len(out) and covers(doc, _cam(doc, out[k][2]), p[0], p[1]):
                    out[k][0], out[k][1] = min(out[k][0], p[0]), max(out[k][1], p[1])
                    del out[i]
                    i -= 1
                    break
        i += 1
    return [p[:3] for p in out]


def _mark(doc: dict) -> list:
    return [[c["id"], str(c["start"]), str(c["in"]), str(c["dur"])] for t in doc["tracks"] for c in t["clips"] if c.get("pod")]


def touched(doc: dict) -> bool:
    """¿Se ha retocado en el Editor lo que se llevó? `build` lo rehace, así que antes hay que preguntar."""
    built = _pod(doc).get("built")
    others = any(not c.get("pod") for c in M.main_track(doc)["clips"])
    return built is not None and (built != _mark(doc) or others)


def build(doc: dict, sound: str = "") -> int:
    """Los planos a la línea de tiempo, como trozos normales, y debajo el sonido `sound` (ficha de la mezcla). Sustituye lo que se llevó antes; los títulos,
    la música y lo demás no se tocan. Devuelve cuántos trozos."""
    pod, d = _pod(doc), M.frame_dur(doc)
    if not pod["shots"]:
        raise VideoError("Aún no hay planos.")
    sound = sound or pod["sound"]
    for t in doc["tracks"]:
        t["clips"][:] = [c for c in t["clips"] if not c.get("pod")]
    main, clips, at, voice = M.main_track(doc), [], 0, []

    def clip(media, a, b, start, pos):
        return {"id": M.new_id(), "media": media, "in": pos, "dur": (b - a) * d, "start": start * d, "volume": 1.0, "fade_in": M.F(0), "fade_out": M.F(0), "pod": True}
    for a, b in kept(doc):
        for i, j, cam in _pieces(doc, a, b):
            c = _cam(doc, cam)
            t = i * d
            pos = t if c["media"] == pod["ref"] else M.near(float(t) + c["offset"] + c["drift"] * float(t))
            clips.append(dict(clip(c["media"], i, j, at + i - a, max(M.F(0), pos)), color=M.clean_color({}), frame={}))
        if sound:
            voice.append(dict(clip(sound, a, b, at, a * d), role="voice"))
        at += b - a
    main["clips"][:0] = clips
    pod["sound"] = sound
    if sound:
        main["mute"] = True                                              # el de las cámaras ya está en la mezcla
        free = next((t for t in M.tracks(doc, "audio") if not t["clips"]), None)
        if free is None:
            free = M.new_track("audio")
            doc["tracks"].append(free)
        free["clips"][:] = voice
    M.relayout(doc)
    pod["built"] = _mark(doc)
    return len(clips)


def seen(doc: dict) -> dict:
    """Lo que se ve al trabajar en la charla: los planos de ahora, enteros (con los silencios), sin tocar el proyecto. El sonido, el de la mezcla o el de la
    cámara de referencia. Comparte lo que no cambia: no se escribe en él."""
    pod = _pod(doc)
    shots = pod["shots"] or [{"a": 0, "b": length(doc), "cam": pod["ref"], "state": PROPOSED}]
    out = dict(doc, tracks=[M.new_track("video")], final=None, podcast=dict(pod, shots=shots, quiet=[]))
    ref = doc["media"][pod["ref"]]
    build(out, pod["sound"] if pod["sound"] in doc["media"] else pod["ref"] if ref.get("sound") else "")
    return out


def _cuts(doc: dict) -> list:
    return sorted((c["media"], c["start"], c["in"], c["dur"]) for t in doc["tracks"] for c in t["clips"] if c.get("pod"))


def built(doc: dict) -> str:
    """«» = no se ha llevado al montaje; «old» = se llevó y la charla ha cambiado desde entonces; «ok»."""
    pod = _pod(doc)
    if pod.get("built") is None or not _cuts(doc):
        return ""
    out = dict(doc, tracks=[M.new_track("video")], podcast=dict(pod))
    build(out)
    return "ok" if _cuts(out) == _cuts(doc) else "old"


def rename(doc: dict, person: str, name: str) -> None:
    name = name.strip()
    if not name:
        raise VideoError("Escribe un nombre.")
    if any(p["name"].casefold() == name.casefold() and p["id"] != person for p in _pod(doc)["people"]):
        raise VideoError(f"Ya hay alguien que se llama {name}.")
    for p in _pod(doc)["people"]:
        if p["id"] == person:
            p["name"] = name


def said(doc: dict) -> list[tuple[str, float]]:
    """(persona, segundos que habla), y «» = varios a la vez o no se distingue."""
    pod, d = _pod(doc), float(M.frame_dur(doc))
    who = [p["id"] for p in pod["people"]] + [""]
    return [(i, sum(b - a for a, b, x in pod["talk"] if x == i) * d) for i in who]


def next_offer(doc: dict, f: int) -> int:
    """El plano propuesto que toca decidir: el que se ve o el siguiente; si no quedan, desde el principio. −1 = ninguno."""
    todo = [i for i, s in enumerate(_pod(doc)["shots"]) if s["state"] == PROPOSED]
    return next((i for i in todo if _pod(doc)["shots"][i]["b"] > f), todo[0] if todo else -1)

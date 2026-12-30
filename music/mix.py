"""La mezcla de la canción, sin Qt: 48 kHz, dos canales. La usan tocar y exportar, así que se exporta justo lo que se oye.

`Mixer(doc)` hace una vez la lista de notas con su muestra exacta; `mix(a, n)` suma las que suenan ahí y `read(a, n)` lo pasa por el limitador común
(`sound_core.levels.Master`). Pedirlo a trozos o de una vez da lo mismo. Un `doc` cambiado es otro `Mixer`."""
from __future__ import annotations

import os
from collections import OrderedDict
from functools import lru_cache

import numpy as np

import music.model as M
import music.synth as Y
import sound_core.files as SF
import sound_core.levels as SL
from sound_core import RATE

EDGE = (48, 144)                     # muestras: un sonido cortado entra y sale en 1 y 3 ms, sin chasquido
HEADROOM = 0.7                      # sitio para que varias pistas sumen sin que el limitador trabaje siempre


def heard(doc: dict) -> list[dict]:
    """Las pistas que suenan: si alguna está en «Solo», solo esas; las calladas, nunca."""
    got = [t for t in doc["tracks"] if t["solo"]] or doc["tracks"]
    return [t for t in got if not t["mute"] and t["volume"] > 0]


def used(doc: dict) -> dict:
    """Los archivos de sonido que se oyen: {id: ficha}."""
    ids = {p["media"] for t in heard(doc) if t["kind"] == "audio" for p in t["parts"] if p["volume"] > 0}
    return {k: m for k, m in doc["media"].items() if k in ids}


def files(cfg: str):
    """`pcm(ficha)` → el sonido ya sacado de un archivo (int16, n × 2), de la caché que comparte con Video; None si aún no está.
    `pcm.again(doc, cancelled)` vuelve a leer lo que falte: lo llaman, en su hilo, el reproductor y la exportación (`fill`)."""
    got: dict = {}

    def pcm(m: dict):
        try:
            p = SF.cache_path(cfg, m["path"])
            if p not in got:
                n = os.path.getsize(p) // 4
                got[p] = np.memmap(p, np.int16, "r", shape=(n, 2)) if n else None
            return got[p]
        except OSError:
            return None

    def again(doc: dict, cancelled=None, strict: bool = True) -> None:
        import music.sounds as SO
        SO.again(cfg, doc, cancelled, strict)
    pcm.again = again
    return pcm


def fill(pcm, doc: dict, cancelled=None, strict: bool = True) -> None:
    """Lo que falte en la caché, leído otra vez, si `pcm` es de `files`."""
    if hasattr(pcm, "again"):
        pcm.again(doc, cancelled, strict)


class _Voices:
    """Las notas de una pista por orden: principio, cuánto se mantienen, altura y fuerza, en muestras."""

    def __init__(self, doc: dict, t: dict):
        self.key, self.ins = t["instrument"], Y.instrument(t["instrument"])
        rows = []
        for p in t["parts"]:
            end = p["start"] + p["len"]
            k = M.turn(p)
            for r in range(p["start"], end, k):
                for n in p["notes"]:
                    a = r + n["at"]
                    if n["at"] < k and a < end:
                        s = M.at(doc, a)
                        rows.append((s, max(1, M.at(doc, min(a + n["len"], r + k, end)) - s), n["pitch"], (n["vel"] / 127) ** 1.5))
        rows.sort()
        self.start = np.array([r[0] for r in rows], np.int64)
        self.held = np.array([r[1] for r in rows], np.int64)
        self.pitch, self.gain = [r[2] for r in rows], [r[3] for r in rows]
        if self.ins.way == "hit":
            most = int(max(map(self.ins.life, set(self.pitch)), default=0) * RATE)
        else:
            most = int(self.held.max(initial=0)) + self.ins.release
        self.most = most                                         # ninguna suena más que esto

    def span(self, a: int, b: int):
        """Los índices de las que pueden sonar entre dos muestras."""
        i, j = np.searchsorted(self.start, (a - self.most, b))
        for k in range(i, j):
            if self.ins.way == "hit" or self.start[k] + self.held[k] + self.ins.release > a:
                yield k

    def end(self) -> int:
        """Cuándo se calla la última, sin calcular ninguna."""
        ring = self.ins.way != "hit"
        return max((int(s) + int(min(self.ins.life(p) * RATE, int(h) + self.ins.release if ring else 1 << 60))
                    for s, h, p in zip(self.start, self.held, self.pitch)), default=0)

    def add(self, out: np.ndarray, a: int) -> bool:
        any_, b = False, a + len(out)
        for i in self.span(a, b):
            s = int(self.start[i])
            any_ |= sound(out, a, s, int(self.held[i]), self.ins, Y.tone(self.key, self.pitch[i]), self.gain[i])
        return any_


def sound(out: np.ndarray, a: int, s: int, held: int, ins, x: np.ndarray, gain: float) -> bool:
    """Suma en `out` (que empieza en la muestra `a`) lo que toca de una nota que empieza en `s` y se suelta `held` muestras después."""
    last = s + (held + ins.release if ins.way == "loop" else len(x) if ins.way == "hit" else min(len(x), held + ins.release))
    x0, x1 = max(a, s), min(a + len(out), last)
    if x1 <= x0:
        return False
    k0, k1 = x0 - s, x1 - s
    part = x.take(np.arange(k0, k1), axis=0, mode="wrap") if ins.way == "loop" else x[k0:k1]
    rising, falling = ins.way == "loop" and k0 < ins.attack, ins.way != "hit" and k1 > held
    if rising or falling:
        k = np.arange(k0, k1, dtype=np.float32)
        g = np.full(k1 - k0, gain, np.float32)
        if rising:
            g *= np.minimum(1, k / ins.attack)
        if falling:
            g *= np.clip(1 - (k - held) / ins.release, 0, 1) ** 2
        part = part * g[:, None]
    else:
        part = part * np.float32(gain)
    out[x0 - a:x1 - a] += part
    return True


BLOCK = 4096                        # la mezcla va por bloques fijos de la canción: por eso la sala da lo mismo a trozos
ROOM_S = 1.5


@lru_cache(1)
def _room() -> np.ndarray:
    """La sala, calculada: unos primeros rebotes y una cola que se apaga, antes los agudos. En frecuencias, por tramos de un bloque: (tramos, frecuencias, 2)."""
    n, r = int(ROOM_S * RATE), np.random.default_rng(11)
    t = np.arange(n) / RATE
    spec, w = np.fft.rfft(r.normal(0, 1, (n, 2)), axis=0), np.fft.rfftfreq(n, 1 / RATE)[:, None]
    low, high = np.fft.irfft(spec / (1 + (w / 1800) ** 2) * (w / (w + 120)), n, axis=0), np.fft.irfft(spec * (w / 1800) ** 2 / (1 + (w / 1800) ** 2) / (1 + (w / 7000) ** 2), n, axis=0)
    h = low * np.exp(-6.9 * t / ROOM_S)[:, None] + high * np.exp(-6.9 * t / 0.7)[:, None]
    h[:960] *= (np.arange(960) / 960)[:, None] ** 2
    for ms, g, side in ((13, 9, 0), (17, 8, 1), (23, 7, 1), (29, 6, 0), (37, 5, 0), (43, 4, 1)):
        h[ms * RATE // 1000, side] += g
        h[ms * RATE // 1000 + 31, 1 - side] += g * 0.5
    h *= np.minimum(1, (n - np.arange(n)) / 2400)[:, None]
    h /= np.sqrt((h ** 2).sum(0).mean())
    h = np.concatenate([h, np.zeros((-n % BLOCK, 2))]).reshape(-1, BLOCK, 2)
    return np.fft.rfft(h, 2 * BLOCK, axis=1).astype(np.complex64)


class Mixer:
    def __init__(self, doc: dict, pcm=None):
        self.doc, self.pcm = doc, pcm or (lambda m: None)
        self.on = [(t, _Voices(doc, t) if t["kind"] == "notes" else None) for t in heard(doc)]
        self.joined = set()                                         # (trozo, 0 principio | 1 final) que siguen en otro: partido por ahí, no se oye
        for t, _v in self.on:
            ps = t["parts"] if t["kind"] == "audio" else []
            for p, q in zip(ps, ps[1:]):
                if p["media"] == q["media"] and p["in"] + p["dur"] == q["in"] and M.at(doc, p["start"]) + p["dur"] == M.at(doc, q["start"]) and p["volume"] == q["volume"]:
                    self.joined |= {(p["id"], 1), (q["id"], 0)}
        self.master = SL.Master(self.mix)
        self.wet = any(t["room"] > 0 for t, _v in self.on)
        self._blocks: OrderedDict = OrderedDict()                   # bloque → (sin sala, lo que va a la sala, picos por pista)
        self._specs: OrderedDict = OrderedDict()
        self._done: OrderedDict = OrderedDict()                     # bloque → ya con su sala

    def _sounds(self, t: dict, out: np.ndarray, a: int) -> bool:
        any_, b = False, a + len(out)
        for p in t["parts"]:
            s = M.at(self.doc, p["start"])
            x0, x1 = max(a, s), min(b, s + p["dur"])
            if x1 <= x0 or p["volume"] <= 0:
                continue
            src = self.pcm(self.doc["media"][p["media"]])
            if src is None:
                continue
            part = np.asarray(src[p["in"] + x0 - s:p["in"] + x1 - s], np.float32) / 32768 * p["volume"]
            if not len(part):
                continue
            k = np.arange(x0 - s, x0 - s + len(part), dtype=np.float32)
            up, down = (max(p[f], 0 if (p["id"], i) in self.joined else EDGE[i]) for i, f in enumerate(("fade_in", "fade_out")))
            if up and k[0] < up:
                part *= np.clip(k / up, 0, 1)[:, None]
            if down and k[-1] > p["dur"] - down:
                part *= np.clip((p["dur"] - k) / down, 0, 1)[:, None]
            out[x0 - a:x0 - a + len(part)] += part
            any_ = True
        return any_

    def tracks(self, a: int, n: int):
        """(pista, muestras) de cada una que suena ahí, sin sumar: float32 (n, 2), de −1 a 1."""
        for t, voices in self.on:
            out = np.zeros((n, 2), np.float32)
            if voices.add(out, a) if voices else self._sounds(t, out, a):
                g = np.array(SL.balance(t["pan"]), np.float32) if t["pan"] else np.float32(1)
                yield t, out * (g * np.float32(t["volume"] * HEADROOM))

    def _keep(self, d: OrderedDict, j: int, make):
        if j not in d:
            d[j] = make()
            while len(d) > len(_room()) + 8 if self.wet else len(d) > 8:
                d.popitem(last=False)
        return d[j]

    def _dry(self, j: int):
        def make():
            out, send, peaks = np.zeros((BLOCK, 2), np.float32), np.zeros((BLOCK, 2), np.float32), {}
            for t, x in self.tracks(j * BLOCK, BLOCK) if j >= 0 else ():
                out += x
                if t["room"]:
                    send += x * np.float32(t["room"])
                peaks[t["id"]] = tuple(float(v) for v in np.abs(x).max(0))
            return out, send, peaks
        return self._keep(self._blocks, j, make)

    def _spec(self, j: int) -> np.ndarray:
        return self._keep(self._specs, j, lambda: np.fft.rfft(np.concatenate([self._dry(j - 1)[1], self._dry(j)[1]]), axis=0).astype(np.complex64))

    def _block(self, j: int) -> np.ndarray:
        def make():
            if not self.wet:
                return self._dry(j)[0]
            h = _room()
            x = np.stack([self._spec(i) for i in range(j - len(h) + 1, j + 1)])[::-1]          # en orden: así no se vuelve a calcular nada
            return self._dry(j)[0] + np.fft.irfft((x * h).sum(0), axis=0)[BLOCK:].astype(np.float32)
        return self._keep(self._done, j, make)

    def mix(self, a: int, n: int) -> np.ndarray:
        """Todo sumado, con la sala y sin limitar."""
        out, j = np.zeros((n, 2), np.float32), a // BLOCK
        while n and j * BLOCK < a + n:
            x0, x1 = max(a, j * BLOCK), min(a + n, (j + 1) * BLOCK)
            out[x0 - a:x1 - a] = self._block(j)[x0 - j * BLOCK:x1 - j * BLOCK]
            j += 1
        return out

    def read(self, a: int, n: int) -> np.ndarray:
        """Lo que sale: sumado y sin pasar de −1 dB."""
        return self.master.read(a, n)

    def levels(self, a: int) -> dict:
        """El pico de cada lado de cada pista donde va sonando, para los medidores, y con «» el de todo junto: lo ya mezclado, sin volver a calcular (vacío si no está)."""
        got = self._blocks.get(a // BLOCK)
        if not got:
            return {}
        out = self._done.get(a // BLOCK)
        return dict(got[2], **{"": tuple(float(v) for v in np.abs(got[0] if out is None else out).max(0))})

    def total(self) -> int:
        """Muestras hasta que se calla del todo: los compases enteros y lo que tarde en apagarse lo último."""
        return max([M.at(self.doc, M.length(self.doc))] + [v.end() for _t, v in self.on if v]) + (int(ROOM_S * RATE) if self.wet else 0)

    def prepare(self, a: int, b: int, cancelled=None) -> bool:
        """Calcula ya las notas que harán falta entre dos muestras. False = se ha dejado a medias."""
        for _t, v in self.on:
            for i in v.span(a, b) if v else ():
                if cancelled and cancelled():
                    return False
                if not Y.ready(v.key, v.pitch[i]):
                    Y.tone(v.key, v.pitch[i])
        return True


def clicks(doc: dict, a: int, n: int) -> np.ndarray:
    """El metrónomo: solo se oye, nunca se exporta. El primero de cada compás, más agudo."""
    out, pulse = np.zeros((n, 2), np.float32), M.BEAT * 4 // doc["unit"]
    k = max(0, M.step_at(doc, max(0, a - len(Y.CLICK[0]))) // pulse)
    while (s := M.at(doc, k * pulse)) < a + n:
        x = Y.CLICK[k % doc["beats"] == 0]
        x0, x1 = max(a, s), min(a + n, s + len(x))
        if x1 > x0:
            out[x0 - a:x1 - a] += x[x0 - s:x1 - s]
        k += 1
    return out

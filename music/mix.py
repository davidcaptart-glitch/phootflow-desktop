"""La mezcla de la canción, sin Qt: 48 kHz, dos canales. La usan tocar y exportar, así que se exporta justo lo que se oye.

`Mixer(doc)` hace una vez la lista de notas con su muestra exacta; `mix(a, n)` suma las que suenan ahí y `read(a, n)` lo pasa por el limitador común
(`sound_core.levels.Master`). Pedirlo a trozos o de una vez da lo mismo. Un `doc` cambiado es otro `Mixer`."""
from __future__ import annotations

import numpy as np

import music.model as M
import music.synth as Y
import sound_core.levels as SL
from sound_core import RATE

HEADROOM = 0.7                      # sitio para que varias pistas sumen sin que el limitador trabaje siempre


def heard(doc: dict) -> list[dict]:
    """Las pistas que suenan: si alguna está en «Solo», solo esas; las calladas, nunca."""
    got = [t for t in doc["tracks"] if t["solo"]] or doc["tracks"]
    return [t for t in got if not t["mute"] and t["volume"] > 0]


def files(cfg: str):
    """`pcm(ficha)` → el sonido ya sacado de un archivo (int16, n × 2), de la caché que comparte con Video; None si aún no está."""
    import os

    import video.sound as VS
    got: dict = {}

    def pcm(m: dict):
        try:
            p = VS.cache_path(cfg, m["path"])
            if p not in got:
                n = os.path.getsize(p) // 4
                got[p] = np.memmap(p, np.int16, "r", shape=(n, 2)) if n else None
            return got[p]
        except OSError:
            return None
    return pcm


class _Voices:
    """Las notas de una pista por orden: principio, cuánto se mantienen, altura y fuerza, en muestras."""

    def __init__(self, doc: dict, t: dict):
        self.key, self.ins = t["instrument"], Y.instrument(t["instrument"])
        rows = []
        for p in t["parts"]:
            end = p["start"] + p["len"]
            for n in p["notes"]:
                if n["at"] < p["len"]:
                    a = p["start"] + n["at"]
                    s = M.at(doc, a)
                    rows.append((s, max(1, M.at(doc, min(a + n["len"], end)) - s), n["pitch"], (n["vel"] / 127) ** 1.5))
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
        any_, b, ins = False, a + len(out), self.ins
        for i in self.span(a, b):
            s, held = int(self.start[i]), int(self.held[i])
            x = Y.tone(self.key, self.pitch[i])
            last = s + (held + ins.release if ins.way == "loop" else len(x) if ins.way == "hit" else min(len(x), held + ins.release))
            x0, x1 = max(a, s), min(b, last)
            if x1 <= x0:
                continue
            k0, k1 = x0 - s, x1 - s
            part = x.take(np.arange(k0, k1), axis=0, mode="wrap") if ins.way == "loop" else x[k0:k1]
            g = self.gain[i]
            rising, falling = ins.way == "loop" and k0 < ins.attack, ins.way != "hit" and k1 > held
            if rising or falling:
                k = np.arange(k0, k1, dtype=np.float32)
                g = np.full(k1 - k0, g, np.float32)
                if rising:
                    g *= np.minimum(1, k / ins.attack)
                if falling:
                    g *= np.clip(1 - (k - held) / ins.release, 0, 1) ** 2
                part = part * g[:, None]
            else:
                part = part * np.float32(g)
            out[x0 - a:x1 - a] += part
            any_ = True
        return any_


class Mixer:
    def __init__(self, doc: dict, pcm=None):
        self.doc, self.pcm = doc, pcm or (lambda m: None)
        self.on = [(t, _Voices(doc, t) if t["kind"] == "notes" else None) for t in heard(doc)]
        self.master = SL.Master(self.mix)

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
            if p["fade_in"]:
                part *= np.clip(k / p["fade_in"], 0, 1)[:, None]
            if p["fade_out"]:
                part *= np.clip((p["dur"] - k) / p["fade_out"], 0, 1)[:, None]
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

    def mix(self, a: int, n: int) -> np.ndarray:
        """Todo sumado, sin limitar."""
        out = np.zeros((n, 2), np.float32)
        for _t, x in self.tracks(a, n):
            out += x
        return out

    def read(self, a: int, n: int) -> np.ndarray:
        """Lo que sale: sumado y sin pasar de −1 dB."""
        return self.master.read(a, n)

    def levels(self, a: int, n: int) -> dict:
        """El pico de cada lado de cada pista, para los medidores."""
        return {t["id"]: tuple(float(v) for v in np.abs(x).max(0)) for t, x in self.tracks(a, n)}

    def total(self) -> int:
        """Muestras hasta que se calla del todo: los compases enteros y lo que tarde en apagarse lo último."""
        return max([M.at(self.doc, M.length(self.doc))] + [v.end() for _t, v in self.on if v])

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

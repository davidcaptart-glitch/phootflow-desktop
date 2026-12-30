"""Varias grabaciones de lo mismo (un micrófono por persona, la grabadora, el sonido de cada cámara), sin Qt: ponerlas a la vez y sacar un solo sonido.

    sync(ref, sig, rate)      → Sync(offset, drift, ok, why): el instante T de `ref` está en T + offset + drift·T de `sig`
    mix(sources, out)         reparto automático: suena quien habla y bajan los micrófonos de los que callan
    repair(sources, out)      la primera manda; donde se corta, satura o casi no se oye, entra la que mejor suena
    best(sources, out)        en cada momento, la que mejor suena

`sources` = muestras de 16 bits a 48 kHz, (n,) o (n, 2), pueden ser archivos mapeados, ya puestas a la vez (`at`); el resultado es **otro** archivo
int16 (n, 2), igual que `sound_core.clean`. Adaptado del editor de podcast de David."""
from __future__ import annotations

import os
from dataclasses import dataclass

import numpy as np

from sound_core import RATE
from sound_core.clean import Cancelled

HOP = RATE // 50                             # se decide cada 20 ms
BLOCK = 10 * RATE                            # la distancia al micrófono cambia según quién habla: se afina cada 10 s
FADE, CROSS = RATE // 20, RATE * 12 // 1000
PIECE = 1 << 22                              # muestras de cada cuenta al comparar dos sonidos


# ------------------------------------------------------------------ a la vez
@dataclass
class Sync:
    offset: float = 0.0
    drift: float = 0.0                       # segundos por segundo: dos relojes nunca van igual
    ok: bool = True
    why: str = ""

    def at(self, t: float) -> float:
        return t + self.offset + self.drift * t


def _lags(ref: np.ndarray, sig: np.ndarray) -> tuple[np.ndarray, int]:
    """El parecido de `sig` con `ref` en cada retraso; el sitio 0 es el retraso devuelto."""
    a, b = np.asarray(ref, np.float32), np.asarray(sig, np.float32)
    a, b = a - a.mean(), b - b.mean()
    n = len(a) - 1
    size = min(1 << (len(a) + len(b)).bit_length(), max(PIECE, 1 << (2 * len(a)).bit_length()))      # por tramos: una hora de golpe pedía 2 GB
    fa, step, out = np.conj(np.fft.rfft(a, size)), size - len(a), np.zeros(n + len(b), np.float32)
    for k in range(0, len(b), step):
        x = b[k:k + step]
        c = np.fft.irfft(np.fft.rfft(x, size) * fa, size)
        if n:
            out[k:k + n] += c[size - n:].astype(np.float32)
        out[k + n:k + n + len(x)] += c[:len(x)].astype(np.float32)
    return out, -n


def _alike(a: np.ndarray, b: np.ndarray) -> float:
    n = min(len(a), len(b))
    if n < 16:
        return 0.0
    a, b = a[:n] - np.mean(a[:n]), b[:n] - np.mean(b[:n])
    d = float(np.sqrt((a * a).sum() * (b * b).sum()))
    return float((a * b).sum()) / d if d > 0 else 0.0


def sync(ref: np.ndarray, sig: np.ndarray, rate: int = 8000, points: int = 8, tol: float = .004) -> Sync:
    """`ref` y `sig` en una sola pista y a `rate`. Mide el retraso en el centro y en `points` sitios: vale si la mayoría dice lo mismo, o si todos caen
    en una recta (dos relojes que se separan). Si no se ponen de acuerdo, lo dice y da el del centro."""
    ref, sig = np.asarray(ref, np.float32), np.asarray(sig, np.float32)
    n, long = len(ref) / rate, 600 * rate
    if min(len(ref), len(sig)) < rate or not ref.any() or not sig.any():
        return Sync(ok=False, why="no suena")
    a = max(0, (len(ref) - long) // 2)
    c, first = _lags(ref[a:a + long], sig)
    off = (int(c.argmax()) + first - a) / rate
    win = float(np.clip(n / (points + 2), 3, 20))
    if n < 3 * win:
        i = int(off * rate)
        near = _alike(ref[max(0, -i):], sig[max(0, i):])
        return Sync(off, 0.0, near >= .1, "" if near >= .1 else "no se parecen")
    got = []
    for t in np.linspace(win, n - 2 * win, points):
        r = ref[int(t * rate):int((t + win) * rate)]
        i = max(0, int((t + off - 1) * rate))
        s = sig[i:max(0, int((t + off + win + 1) * rate))]
        if len(s) < len(r):
            continue
        c, first = _lags(r, s)
        k = int(c.argmax()) + first
        if k >= 0 and _alike(r, s[k:]) >= .1:
            got.append((t, (i + k) / rate - t))
    if len(got) < 3:
        return Sync(off, 0.0, False, "se parecen en muy pocos sitios")
    t, o = np.array(got).T
    votes, line, slope = int((abs(o - off) <= tol).sum()), off, 0.0
    most = votes + 1                                          # la recta gana solo con dos votos más
    for i in range(len(t)):
        for j in range(i + 1, len(t)):
            m = (o[j] - o[i]) / (t[j] - t[i])
            if t[j] - t[i] < n * .2 or abs(m) > .02 or abs(m) * n < .01:
                continue
            on = abs(o - (o[i] + m * (t - t[i]))) <= tol
            if on.sum() > most:
                slope, line = (float(x) for x in np.polyfit(t[on], o[on], 1))
                most = votes = int((abs(o - (line + slope * t)) <= tol).sum())
    if votes < max(3, -(-len(t) // 2)):
        return Sync(off, 0.0, False, "no coinciden de un sitio a otro")
    return Sync(line, slope)


def fine(ref: np.ndarray, x: np.ndarray, most: int = RATE * 30 // 1000) -> int:
    """Muestras que hay que retrasar `x` para que caiga con `ref`; ya van a la vez, salvo lo que tarda el sonido en llegar a cada micrófono."""
    if np.std(ref) < 1e-4 or np.std(x) < 1e-4:
        return 0
    c, first = _lags(x, ref)
    c = c[-first - most:-first + most + 1]
    return int(c.argmax()) - most if c.max() > 0 else 0


# ------------------------------------------------------------------ fuentes
class Source:
    def __init__(self, x: np.ndarray):
        self.x, self.lags, self.gain = x, None, 1.0
        k = max(1, -(-len(x) // HOP))
        self.power, self.clip = np.zeros(k), np.zeros(k)
        for a in range(0, len(x), HOP * 4096):
            y = self._raw(a, min(a + HOP * 4096, len(x)))
            at = np.arange(0, len(y), HOP)
            size = np.minimum(len(y) - at, HOP)
            self.power[a // HOP:a // HOP + len(at)] = np.add.reduceat(y.astype(np.float64) ** 2, at) / size
            self.clip[a // HOP:a // HOP + len(at)] = np.add.reduceat((np.abs(y) > .985).astype(np.float64), at) / size
        self.rms = np.sqrt(np.convolve(np.pad(self.power, (0, 1), "edge"), [.5, .5], "valid"))
        p = np.convolve(np.pad(np.where(self.clip > .03, 0, self.power), 5, "edge"), np.ones(11) / 11, "valid")      # lo saturado no enseña nada
        loud = p[p > np.percentile(p, 97) / 10]               # sus momentos fuertes: lo que se cuela de los demás no cuenta, aunque hable poco
        self.voice = float(np.sqrt(loud.mean())) if len(loud) else 0.0                 # lo fuerte que suena cuando hablan

    def _raw(self, a: int, b: int) -> np.ndarray:
        y = np.zeros(b - a, np.float32)
        i, j = max(a, 0), min(b, len(self.x))
        if j > i:
            z = np.asarray(self.x[i:j], np.float32)
            y[i - a:j - a] = (z.mean(1) if z.ndim == 2 else z) / 32768
        return y

    def read(self, a: int, b: int) -> np.ndarray:
        """Con su volumen y afinada con la primera; `a` y `b`, dentro del mismo bloque."""
        k = a // BLOCK
        if self.lags is None:
            return self._raw(a, b) * self.gain
        now, last = self.lags[k], self.lags[max(0, k - 1)]
        y = self._raw(a - now, b - now)
        w = min(k * BLOCK + FADE, b) - a
        if now != last and w > 0:
            r = ((np.arange(w) + a - k * BLOCK) / FADE).astype(np.float32)
            y[:w] = y[:w] * r + self._raw(a - last, a - last + w) * (1 - r)
        return y * self.gain


def _open(sources, n: int, tell, close: bool) -> list[Source]:
    out = []
    for x in sources:
        s = Source(x)
        for name in ("power", "clip", "rms"):
            v = getattr(s, name)[:-(-n // HOP) or 1]
            setattr(s, name, np.pad(v, (0, (-(-n // HOP) or 1) - len(v))))
        out.append(s)
        tell()
    heard = [s.voice for s in out if s.voice > 1e-5]
    for s in out:
        s.gain = float(np.clip(np.median(heard) / s.voice, .05, 20)) if s.voice > 1e-5 else 0.0
    if close:                                                 # se van a oír a la vez: sin afinar sonarían a lata
        for s in out[1:]:
            lags = []
            for a in range(0, max(n, 1), BLOCK):
                b = min(a + BLOCK, n)
                lags.append(fine(out[0]._raw(a, b), s._raw(a, b)) if b - a > RATE else (lags[-1] if lags else 0))
                tell()
            v = np.pad(np.array(lags), 1, "edge")
            s.lags = np.median(np.stack([v[:-2], v[1:-1], v[2:]]), 0).astype(int)      # sin saltos sueltos
    return out


def drop(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _run(sources, out: str, close: bool, plan, progress, cancelled) -> list[float]:
    """`plan(fuentes)` = cuánto suena cada una cada 20 ms, y si pasa de una a otra poco a poco o de golpe. Devuelve la parte de cada una."""
    n = max((len(x) for x in sources), default=0)
    blocks = -(-n // BLOCK)
    done, total = [0], len(sources) + blocks * (len(sources) if close else 1)

    def tell():
        if cancelled and cancelled():
            raise Cancelled()
        done[0] += 1
        if progress:
            progress(min(done[0] / total, 1.0))
    src = _open(sources, n, tell, close)
    share, soft = plan(src)
    mid = (np.arange(share.shape[1]) + .5) * HOP
    try:
        with open(out, "wb") as f:
            for a in range(0, n, BLOCK):
                b = min(a + BLOCK, n)
                y, t = np.zeros(b - a, np.float32), np.arange(a, b)
                for s, g in zip(src, share):
                    i, j = max(0, a // HOP - 2), -(-b // HOP) + 2
                    if not g[i:j].any():
                        continue
                    if soft:
                        w = np.interp(t, mid[i:j], g[i:j])
                    else:                                     # de golpe, con un fundido corto para que no suene un clic
                        e = np.flatnonzero(np.diff(g[i:j])) + i + 1
                        px = np.stack([e * HOP - CROSS / 2, e * HOP + CROSS / 2], 1).ravel()
                        w = np.interp(t, px, np.stack([g[e - 1], g[e]], 1).ravel()) if len(e) else np.full(len(t), g[i])
                    y += s.read(a, b) * w.astype(np.float32)
                y = np.repeat(np.clip(np.rint(y * 32768), -32768, 32767).astype("<i2")[:, None], 2, 1)
                f.write(y.tobytes())
                tell()
    except BaseException:
        drop(out)
        raise
    return [float(x) for x in share.mean(1)]


# ------------------------------------------------------------------ las tres maneras
def mix(sources, out: str, progress=None, cancelled=None) -> list[float]:
    def plan(src):
        w = np.ones(11) / 11                                  # dos décimas: ni corta la primera sílaba ni va a saltos
        p = np.stack([np.convolve(np.pad(s.power * s.gain ** 2, 5, "edge"), w, "valid") for s in src]) + 1e-12
        return p / p.sum(0), True
    return _run(sources, out, True, plan, progress, cancelled)


def _score(s: Source) -> np.ndarray:
    return np.clip(s.rms / max(s.voice, 1e-9), 0, 1.5) * (1 - np.clip(s.clip * 3, 0, 1))


def _runs(on: np.ndarray, gap: int) -> list[list[int]]:
    """Los tramos seguidos, juntando los que se separan menos de `gap`."""
    e = np.flatnonzero(np.diff(np.concatenate([[0], on.astype(int), [0]])))
    out: list[list[int]] = []
    for a, b in e.reshape(-1, 2).tolist():
        if out and a - out[-1][1] <= gap:
            out[-1][1] = b
        else:
            out.append([a, b])
    return out


def _only(pick: np.ndarray, k: int) -> np.ndarray:
    return (np.arange(k)[:, None] == pick).astype(np.float32)


def repair(sources, out: str, progress=None, cancelled=None) -> list[float]:
    def plan(src):
        m, pick = src[0], np.zeros(len(src[0].rms), int)
        if len(src) < 2:
            return _only(pick, 1), False
        score = np.stack([_score(s) for s in src])
        lvl = m.rms / max(m.voice, 1e-9)
        lost = (lvl < .18) & (score[1:].max(0) > .4)          # callada mientras otra habla; si callan todas, es una pausa
        for a, b in _runs(lost | (m.clip > .03) | (lvl > 2.8), 10):
            if b - a < 6:                                     # menos de una décima no compensa el cambio
                continue
            k = 1 + int(score[1:, a:b].mean(1).argmax())
            if score[k, a:b].mean() > .25:
                pick[max(0, a - 1):b + 1] = k                 # y lo de al lado, que ya viene tocado
        return _only(pick, len(src)), False
    return _run(sources, out, False, plan, progress, cancelled)


def best(sources, out: str, progress=None, cancelled=None) -> list[float]:
    def plan(src):
        w = np.ones(25) / 25
        pick = np.stack([np.convolve(np.pad(_score(s), 12, "edge"), w, "valid") for s in src]).argmax(0)
        edges = [0, *(np.flatnonzero(np.diff(pick)) + 1), len(pick)]
        for a, b in zip(edges, edges[1:]):
            if a and b - a < 25:                              # ni medio segundo: no compensa el cambio
                pick[a:b] = pick[a - 1]
        return _only(pick, len(src)), False
    return _run(sources, out, False, plan, progress, cancelled)

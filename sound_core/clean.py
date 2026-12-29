"""Limpiar un sonido, sin Qt. `clean(src, out, ajustes)` lee muestras de 16 bits a 48 kHz y escribe **otro** archivo igual de largo y sin retraso:
quitarlo es volver a leer el de antes.

    ajustes = {noise 0–100, rumble Hz (0 = no), even 0–100, voice 0–100}        `FIX` = el arreglo de voz de un clic

- `noise`: resta el ruido de fondo **seguido** (ventilador, soplido, zumbido). En cada zona lo aprende de los momentos más callados. No quita lo que
  cambia (gente hablando detrás, música, golpes) ni el eco: para eso hace falta un modelo de IA.
- `rumble`: corta lo grave de verdad (viento, mesa, tráfico). `voice`: aclara (menos barro, más presencia). `even`: acerca lo flojo a lo fuerte."""
from __future__ import annotations

import hashlib
import json
import os

import numpy as np

from sound_core import RATE
from sound_core.levels import STEP, weighting

VERSION = 1
OFF = {"noise": 0, "rumble": 0, "even": 0, "voice": 0}
FIX = {"noise": 70, "rumble": 80, "even": 60, "voice": 50}
RUMBLE = 80
SIZE, HOP = 2048, 512
ZONE = 8 * RATE // HOP * HOP                 # cada cuánto se vuelve a aprender el ruido
WIN = np.sqrt(np.hanning(SIZE + 1)[:SIZE]).astype(np.float32)
SCALE = 2.0                                  # lo que suman las ventanas (Hann, a un cuarto)
LOW = 12                                     # de cada 100 momentos, los que se toman por callados
BIAS = 2.1                                   # lo callado de un ruido queda por debajo de su media: medido con ruido blanco


class Cancelled(Exception):
    pass


def tidy(s) -> dict | None:
    """Los ajustes en su sitio; None = no hay nada que limpiar."""
    if not isinstance(s, dict):
        return None
    out = dict(s)
    for k in OFF:
        try:
            v = float(s.get(k) or 0)
        except (TypeError, ValueError):
            v = 0.0
        out[k] = int(round(min(100 if k != "rumble" else 200, max(0, v)))) if v == v else 0
    return out if any(out[k] for k in OFF) else None


def key(s) -> str:
    """Cambia si cambian los ajustes o la forma de limpiar."""
    return hashlib.sha256(json.dumps([VERSION, {k: s[k] for k in OFF}], sort_keys=True).encode()).hexdigest()[:10]


# ------------------------------------------------------------------ tono: graves fuera y voz más clara
def shape(rumble: int, voice: int, taps: int = 8192) -> np.ndarray:
    """La respuesta de los filtros de tono, centrada: no retrasa ni cambia la forma de la onda."""
    f = np.fft.rfftfreq(taps, 1 / RATE)
    d = np.zeros(len(f))
    f1 = np.maximum(f, 1.0)
    if rumble:
        d -= 10 * np.log10(1 + (rumble / f1) ** 8)
    if voice:
        k, o = voice / 100, np.log2(f1)
        d -= 3.5 * k * np.exp(-((o - np.log2(280)) / .55) ** 2)
        d += 5.0 * k * np.exp(-((o - np.log2(3600)) / .8) ** 2)
        d -= 2.0 * k / (1 + (13000 / f1) ** 6)
    h = np.fft.irfft(10 ** (np.maximum(d, -90) / 20), taps)
    return np.roll(h, taps // 2) * np.hanning(taps + 1)[:taps]


def _tone(x: np.ndarray, h: np.ndarray) -> np.ndarray:
    """`x` trae `len(h) // 2` muestras de más a cada lado."""
    n, m = len(x) - len(h), len(h)
    size = 1 << (len(x) + m).bit_length()
    y = np.fft.irfft(np.fft.rfft(x, size, axis=0) * np.fft.rfft(h, size)[:, None], size, axis=0)
    return y[m:m + n].astype(np.float32)


# ------------------------------------------------------------------ ruido
def _frames(x: np.ndarray) -> np.ndarray:
    """(momentos, tonos, canales)."""
    n = 1 + (len(x) - SIZE) // HOP
    i = np.arange(SIZE)[None, :] + HOP * np.arange(n)[:, None]
    return np.fft.rfft(x[i] * WIN[None, :, None], axis=1)


def _hush(x: np.ndarray) -> np.ndarray:
    """El ruido de esta zona, por tonos: lo de sus momentos más callados."""
    p = (np.abs(_frames(x)) ** 2).sum(2)
    p = p[p.sum(1) > 1e-7]                                # el silencio de verdad no enseña nada
    if len(p) < 24:
        return np.full(SIZE // 2 + 1, np.inf)
    c = np.cumsum(np.concatenate([np.zeros((1, p.shape[1])), p]), 0)
    p = (c[8:] - c[:-8]) / 8
    return np.percentile(p[::4], LOW, axis=0) * BIAS


class _Hiss:
    """Lo que se deja pasar de cada tono en cada momento (Wiener con memoria, para que no quede un gorjeo)."""

    def __init__(self, amount: int):
        self.floor, self.over = 10 ** (-(4 + 20 * amount / 100) / 20), 1.0 + .4 * amount / 100
        self.last = None

    def gains(self, p: np.ndarray, noise: np.ndarray) -> np.ndarray:
        out = np.empty_like(p, np.float32)
        for i in range(len(p)):
            v = np.maximum(noise[i] * self.over, 1e-12)
            post = p[i] / v
            if self.last is None:
                self.last = np.maximum(post - 1, 0)
            pri = np.maximum(.96 * self.last + .04 * np.maximum(post - 1, 0), .003)
            g = pri / (1 + pri)
            self.last = np.minimum(g * g * post, 1e6)
            g = np.maximum(g, self.floor)
            out[i] = g
        k = np.array([.25, .5, .25], np.float32)              # los tonos de al lado se parecen
        out[:, 1:-1] = out[:, :-2] * k[0] + out[:, 1:-1] * k[1] + out[:, 2:] * k[2]
        return out


# ------------------------------------------------------------------ igualar
def _even(loud: np.ndarray, amount: int) -> np.ndarray:
    """dB para cada décima: lo flojo de la voz sube y lo fuerte baja hacia su media; en las pausas se queda como estaba, no sube el ruido."""
    if not len(loud):
        return np.zeros(1)
    d = 10 * np.log10(np.maximum(loud, 1e-12))
    d = np.convolve(np.pad(d, 2, "edge"), np.ones(5) / 5, "valid")
    top = np.percentile(d, 95)
    on = d > max(top - 30, -60)
    if on.sum() < 5:
        return np.zeros(len(d))
    w = np.hanning(33)[1:-1]                              # unos 3 s: iguala frases, no sílabas
    num, den = np.convolve(np.where(on, loud, 0), w, "same"), np.convolve(on.astype(float), w, "same")
    at = np.flatnonzero(on)
    lvl = np.interp(np.arange(len(d)), at, 10 * np.log10(num[at] / den[at]))
    g = np.clip((np.median(lvl[on]) - lvl) * amount / 100, -12, 12)
    return np.convolve(np.pad(g, 5, "edge"), np.hanning(13)[1:-1] / np.hanning(13)[1:-1].sum(), "valid")


# ------------------------------------------------------------------ todo seguido
def clean(src: np.ndarray, out: str, s: dict, progress=None, cancelled=None) -> None:
    """`src` = int16 (n, 2), puede ser un archivo mapeado. Escribe `out` (int16, (n, 2)); nunca toca `src`."""
    s, n = tidy(s) or dict(OFF), len(src)
    pad, h = 4096, shape(s["rumble"], s["voice"]) if s["rumble"] or s["voice"] else None

    def get(a: int, b: int) -> np.ndarray:
        """De −1 a 1 y con ceros fuera del archivo."""
        x = np.zeros((b - a, 2), np.float32)
        i, j = max(a, 0), min(b, n)
        if j > i:
            x[i - a:j - a] = np.asarray(src[i:j], np.float32) / 32768
        return x

    def toned(a: int, b: int) -> np.ndarray:
        return get(a, b) if h is None else _tone(get(a - pad, b + pad), h)

    zones = list(range(0, max(n, 1), ZONE))
    work = [0, (2 if s["noise"] else 1) * len(zones) + (len(zones) if s["even"] else 0)]

    def step():
        if cancelled and cancelled():
            raise Cancelled()
        work[0] += 1
        if progress:
            progress(work[0] / work[1])
    hush = []
    if s["noise"]:
        for a in zones:
            hush.append(_hush(toned(a, min(a + ZONE, n) + SIZE)))
            step()
        near = [np.min(hush[max(0, i - 2):i + 3], 0) for i in range(len(hush))]          # si en una zona no callan, vale lo de al lado
        hush = [np.where(np.isfinite(x), x, 0) for x in near]
    his, tail, loud = _Hiss(s["noise"]), np.zeros((SIZE, 2), np.float32), []
    first = out + ".1" if s["even"] else out
    try:
        with open(first, "wb") as f:
            for z, a in enumerate(zones):
                b = min(a + ZONE, n)
                if s["noise"]:
                    # las ventanas que empiezan en [a − SIZE, b): lo de antes ya está sumado en `tail`
                    st = a - SIZE + HOP if z == 0 else a
                    k = (b - st + HOP - 1) // HOP
                    fr = _frames(toned(st, st + (k - 1) * HOP + SIZE))
                    mid = np.clip((st + HOP * np.arange(k) - a) / ZONE + .25, 0, 1)[:, None]
                    nz = hush[z] * (1 - mid) + hush[min(z + 1, len(hush) - 1)] * mid
                    g = his.gains((np.abs(fr) ** 2).sum(2), nz)
                    fr = np.fft.irfft(fr * g[:, :, None], SIZE, axis=1).astype(np.float32) * WIN[None, :, None] / SCALE
                    buf = np.zeros((k * HOP + SIZE, 2), np.float32)
                    if z:
                        buf[:SIZE] += tail
                    for q in range(4):                                       # las que no se pisan, de golpe
                        part = fr[q::4]
                        o = q * HOP
                        buf[o:o + len(part) * SIZE] += part.reshape(-1, 2)
                    y, tail = buf[a - st:a - st + b - a], buf[k * HOP:k * HOP + SIZE].copy()
                else:
                    y = toned(a, b)
                if s["even"]:
                    f.write(y.astype(np.float32).tobytes())
                    loud.append(y)
                    loud[-1] = _loud(y)
                else:
                    f.write(_int(y))
                step()
        if s["even"]:
            g = _even(np.concatenate(loud), s["even"])
            x = np.memmap(first, np.float32, "r", shape=(n, 2)) if n else np.zeros((0, 2), np.float32)
            with open(out, "wb") as f:
                for a in zones:
                    b = min(a + ZONE, n)
                    d = np.interp(np.arange(a, b) / STEP - .5, np.arange(len(g)), g)
                    f.write(_int(x[a:b] * (10 ** (d / 20)).astype(np.float32)[:, None]))
                    step()
            del x
    finally:
        if s["even"]:
            try:
                os.remove(first)
            except OSError:
                pass


def _loud(y: np.ndarray) -> np.ndarray:
    """La fuerza de cada décima, como la oye el oído."""
    w = weighting()
    size = 1 << (len(y) + len(w)).bit_length()
    k = np.fft.irfft(np.fft.rfft(y, size, axis=0) * np.fft.rfft(w, size)[:, None], size, axis=0)[:len(y)]
    p = (k ** 2).sum(1)
    m = -(-len(p) // STEP)
    return np.add.reduceat(p, np.arange(m) * STEP) / STEP if m else np.zeros(0)


def _int(y: np.ndarray) -> bytes:
    return np.clip(np.rint(y * 32768), -32768, 32767).astype("<i2").tobytes()

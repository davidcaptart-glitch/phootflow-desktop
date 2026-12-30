"""Limpiar un sonido, sin Qt. `clean(src, out, ajustes)` lee muestras de 16 bits a 48 kHz y escribe **otro** archivo igual de largo y sin retraso:
quitarlo es volver a leer el de antes.

    ajustes = {noise 0–100, rumble Hz (0 = no), even 0–100, voice 0–100}        `FIX` = el arreglo de voz de un clic

- `noise`: resta el ruido de fondo **seguido** (ventilador, soplido, zumbido). En cada zona lo aprende de los momentos más callados. No quita lo que
  cambia (gente hablando detrás, música, golpes) ni el eco: para eso hace falta un modelo de IA.
- `rumble`: corta lo grave de verdad (viento, mesa, tráfico).
- `voice`: mide cómo suena esa voz, ya sin ruido, y la lleva hacia una voz natural: devuelve cuerpo o brillo a la de un micrófono lejano y no toca la
  que ya suena bien. Nunca sube lo que solo es ruido, y sujeta las eses.
- `even`: acerca lo flojo a lo fuerte; con `noise`, además, deja las pausas más calladas."""
from __future__ import annotations

import hashlib
import json
import os

import numpy as np

from sound_core import RATE
from sound_core.levels import STEP, weighting

VERSION = 2
OFF = {"noise": 0, "rumble": 0, "even": 0, "voice": 0}
FIX = {"noise": 70, "rumble": 80, "even": 60, "voice": 100}
RUMBLE = 80
SIZE, HOP = 2048, 512
ZONE = 8 * RATE // HOP * HOP                 # cada cuánto se vuelve a aprender el ruido
WIN = np.sqrt(np.hanning(SIZE + 1)[:SIZE]).astype(np.float32)
SCALE = 2.0                                  # lo que suman las ventanas (Hann, a un cuarto)
LOW = 12                                     # de cada 100 momentos, los que se toman por callados
BANDS = (125, 250, 500, 1000, 2000, 4000, 8000)
# Voz hablada media, por octavas y respecto a la de 500 Hz (Byrne y otros, 1994), y lo que se le añade para que se entienda bien en un altavoz pequeño
NATURAL = np.array([-5, -2, 0, -7, -12, -16, -18.0])
BRIGHT = np.array([0, 0, 0, 1.5, 3, 4.5, 5])
MOST, LEAST = np.array([4, 6, 6, 9, 12, 12, 10.0]), -6.0          # dB como mucho: más allá se oiría el aparato y no la voz
HISSING, DUCK = -9.0, 8.0                    # las eses, por debajo de la voz; y cuánto bajan las pausas
FREQ = np.fft.rfftfreq(SIZE, 1 / RATE)
ESS, BODY = (FREQ > 4500) & (FREQ < 11000), (FREQ > 200) & (FREQ < 4000)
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
def shape(rumble: int, taps: int = 8192) -> np.ndarray:
    """La respuesta del corte de graves, centrada: no retrasa ni cambia la forma de la onda."""
    f = np.maximum(np.fft.rfftfreq(taps, 1 / RATE), 1.0)
    h = np.fft.irfft(10 ** (np.maximum(-10 * np.log10(1 + (rumble / f) ** 8), -90) / 20), taps)
    return np.roll(h, taps // 2) * np.hanning(taps + 1)[:taps]


def _octaves(p: np.ndarray) -> np.ndarray:
    """(momentos, tonos) → lo que hay en cada octava de `BANDS`."""
    return np.stack([p[..., (FREQ >= c / 2 ** .5) & (FREQ < c * 2 ** .5)].sum(-1) for c in BANDS], -1)


def natural(heard: np.ndarray, noise: np.ndarray, cut: float = 0.0) -> np.ndarray:
    """dB por octava que le faltan a esta voz. `heard` = octavas de cada momento; `noise` = las del ruido; `cut` = dB que ya se le quitan al ruido."""
    e = heard[:, 1:6].sum(1)
    on = e > max(np.percentile(e, 50), np.percentile(e, 95) / 100) if len(e) else np.zeros(0, bool)
    if on.sum() < 20:
        return np.zeros(len(BANDS))
    v = np.maximum(heard[on].mean(0) - noise, 1e-12)
    lvl = 10 * np.log10(v)
    g = NATURAL + BRIGHT - (lvl - lvl[2])
    clear = lvl - 10 * np.log10(np.maximum(noise, 1e-12)) + cut
    g = np.clip(g, LEAST, np.minimum(MOST, np.maximum(clear - 12, 0)))
    return g - np.average(g, weights=v)                       # cambia el tono, no lo fuerte que suena


def curve(gains: np.ndarray) -> np.ndarray:
    """De dB por octava a lo que se multiplica cada tono."""
    return (10 ** (np.interp(np.log2(np.maximum(FREQ, 20)), np.log2(BANDS), gains) / 20)).astype(np.float32)


class _Ess:
    """Baja las eses que se salen, y solo sus tonos."""

    def __init__(self, amount: int, level: float):
        self.k, self.top, self.last = amount / 100, level * 10 ** (HISSING / 10), 0.0

    def gains(self, p: np.ndarray) -> np.ndarray:
        s, b = p[:, ESS].sum(1), p[:, BODY].sum(1)
        over = np.where(s > b * .5, 10 * np.log10(np.maximum(s, 1e-12) / max(self.top, 1e-12)), 0)       # una vocal fuerte no es una ese
        d = np.clip(over * .7, 0, 12) * self.k
        for i in range(len(d)):                           # baja en el acto y vuelve en unas centésimas
            self.last = d[i] = max(d[i], self.last - 2.5)
        return (10 ** (-d / 20)).astype(np.float32)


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


def _hush(p: np.ndarray) -> np.ndarray:
    """El ruido de esta zona, por tonos: lo de sus momentos más callados."""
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
def _even(loud: np.ndarray, amount: int, duck: float = 0.0) -> np.ndarray:
    """dB para cada décima: lo flojo de la voz sube y lo fuerte baja hacia su media; en las pausas no sube el ruido, y baja `duck` dB."""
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
    g -= np.clip((d - lvl - 2) / 2, 0, 6) * amount / 100                 # un grito suelto, además
    near = np.convolve(on, np.ones(7), "same") > .5       # tres décimas antes y después: no se comen los finales de palabra
    g -= np.where(near, 0, duck)
    return np.convolve(np.pad(g, 5, "edge"), np.hanning(13)[1:-1] / np.hanning(13)[1:-1].sum(), "valid")


# ------------------------------------------------------------------ todo seguido
def clean(src: np.ndarray, out: str, s: dict, progress=None, cancelled=None) -> None:
    """`src` = int16 (n, 2), puede ser un archivo mapeado. Escribe `out` (int16, (n, 2)); nunca toca `src`."""
    s, n = tidy(s) or dict(OFF), len(src)
    pad, h = 4096, shape(s["rumble"]) if s["rumble"] else None
    tones = s["noise"] or s["voice"]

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
    work = [0, (2 if tones else 1) * len(zones) + (len(zones) if s["even"] else 0)]

    def step():
        if cancelled and cancelled():
            raise Cancelled()
        work[0] += 1
        if progress:
            progress(work[0] / work[1])
    hush, heard = [], []
    if tones:
        for a in zones:
            p = (np.abs(_frames(toned(a, min(a + ZONE, n) + SIZE))) ** 2).sum(2)
            hush.append(_hush(p))
            heard.append(_octaves(p).astype(np.float32))
            step()
        near = [np.min(hush[max(0, i - 2):i + 3], 0) for i in range(len(hush))]          # si en una zona no callan, vale lo de al lado
        hush = [np.where(np.isfinite(x), x, 0) for x in near]
    eq, ess = None, None
    if s["voice"]:
        heard = np.concatenate(heard)
        d = natural(heard, _octaves(np.mean(hush, 0)), 4 + 20 * s["noise"] / 100 if s["noise"] else 0) * s["voice"] / 100
        eq, e = curve(d), (heard * 10 ** (d / 10))[:, 1:6].sum(1)
        ess = _Ess(s["voice"], float(e[e >= np.percentile(e, 50)].mean()))
    his, tail, loud = _Hiss(s["noise"]), np.zeros((SIZE, 2), np.float32), []
    first = out + ".1" if s["even"] else out
    try:
        with open(first, "wb") as f:
            for z, a in enumerate(zones):
                b = min(a + ZONE, n)
                if tones:
                    # las ventanas que empiezan en [a − SIZE, b): lo de antes ya está sumado en `tail`
                    st = a - SIZE + HOP if z == 0 else a
                    k = (b - st + HOP - 1) // HOP
                    fr = _frames(toned(st, st + (k - 1) * HOP + SIZE))
                    p, g = (np.abs(fr) ** 2).sum(2), None
                    mid = np.clip((st + HOP * np.arange(k) - a) / ZONE + .25, 0, 1)[:, None]
                    nz = hush[z] * (1 - mid) + hush[min(z + 1, len(hush) - 1)] * mid
                    if s["noise"]:
                        g = his.gains(p, nz)
                    if s["voice"]:
                        g = np.broadcast_to(eq, p.shape).copy() if g is None else g * eq
                        g[:, ESS] *= ess.gains(p * g ** 2)[:, None]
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
            g = _even(np.concatenate(loud), s["even"], DUCK * s["noise"] / 100)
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

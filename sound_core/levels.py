"""Medir y ajustar el volumen, sin Qt. `Meter` = sonoridad (LUFS, con sus puertas) y pico real según ITU-R BS.1770; `Master` = la ganancia final con
un limitador que no deja pasar de su techo. El limitador mira un poco adelante y suelta en 160 ms: solo depende de lo que hay alrededor de cada
instante, así que oírlo a trozos y sacarlo entero da lo mismo."""
from __future__ import annotations

import math

import cv2
import numpy as np

from sound_core import RATE

CEILING = -1.0                       # dBTP: EBU R 128 y Apple piden no pasar de ahí
QUIET = -50.0                        # LUFS: por debajo casi no hay sonido; subirlo solo sube el ruido
MAX_UP = 18.0                        # dB que se sube como mucho
STEP = RATE // 10
MS = RATE // 1000
BACK, AHEAD = 160, 5                 # ms que tarda en soltar y que se adelanta
SLOPE = 0.25                         # dB por ms al soltar


def db(x: float) -> float:
    return 20 * math.log10(x) if x > 1e-9 else -180.0


def lin(d: float) -> float:
    return 10 ** (d / 20)


# ------------------------------------------------------------------ filtros
class Fir:
    """Un filtro por su respuesta, a trozos: lo que sale es igual entero o en pedazos."""

    def __init__(self, h: np.ndarray):
        self.h = np.asarray(h, np.float64)
        self.tail: np.ndarray | None = None

    def feed(self, x: np.ndarray) -> np.ndarray:
        n, m = len(x), len(self.h)
        if self.tail is None:
            self.tail = np.zeros((m - 1, x.shape[1]))
        if not n:
            return np.zeros((0, x.shape[1]))
        y = np.concatenate([self.tail, x])
        size = 1 << (n + 2 * m - 3).bit_length()
        got = np.fft.irfft(np.fft.rfft(y, size, axis=0) * np.fft.rfft(self.h, size)[:, None], size, axis=0)
        self.tail = y[len(y) - m + 1:].copy()
        return got[m - 1:m - 1 + n]


def _ringing(b, a, n: int) -> np.ndarray:
    """La respuesta de un filtro de segundo orden, `n` muestras."""
    out, x1, x2 = np.zeros(n), 0.0, 0.0
    for i in range(n):
        x0 = (1.0 if i == 0 else 0.0) - a[1] * x1 - a[2] * x2
        out[i] = b[0] * x0 + b[1] * x1 + b[2] * x2
        x1, x2 = x0, x1
    return out


_K = None


def weighting() -> np.ndarray:
    """El oído según BS.1770 (los dos filtros de su tabla, a 48 kHz), como una sola respuesta."""
    global _K
    if _K is None:
        one = _ringing((1.53512485958697, -2.69169618940638, 1.19839281085285), (1, -1.69065929318241, 0.73248077421585), 512)
        two = _ringing((1.0, -2.0, 1.0), (1, -1.99004745483398, 0.99007225036621), 4096)
        _K = np.convolve(one, two)[:4096]
    return _K


def _phases(taps: int = 24) -> np.ndarray:
    t = np.arange(taps * 4) - (taps * 4 - 1) / 2
    h = np.sinc(t / 4) * np.kaiser(taps * 4, 7)
    p = h.reshape(taps, 4).T
    return p / p.sum(1, keepdims=True)


PHASES = _phases()
REACH = PHASES.shape[1]              # muestras alrededor que mira el pico real


def peaks_of(x: np.ndarray, floor: float = 0.0) -> np.ndarray:
    """El pico real de cada muestra (entre muestra y muestra también suena): x4. `x` trae `REACH` de más a cada lado; devuelve las de en medio.
    Donde es imposible que llegue a `floor` se queda el pico de la muestra: es lo que más tarda."""
    n = len(x) - 2 * REACH
    if n <= 0:
        return np.zeros(0, np.float32)
    size = np.abs(x).max(1)
    out = size[REACH:REACH + n]
    if floor and n > STEP:                               # en tandas largas: con la ventana abierta, muchos pasos cortos tardan diez veces más
        top = np.maximum.reduceat(size, np.arange(0, len(size), STEP))
        top = np.maximum(top, np.append(top[1:], 0))      # lo que mira cada tramo llega al siguiente
        hot = np.zeros(-(-n // STEP) + 2, bool)
        hot[1:-1] = top[:len(hot) - 2] * 2.5 > floor
        out = out.copy()
        for a, b in np.flatnonzero(np.diff(hot)).reshape(-1, 2) * STEP:
            b = min(b, n)
            out[a:b] = _peaks(x[a:b + 2 * REACH], out[a:b])
        return out
    return _peaks(x, out)


def _peaks(x: np.ndarray, out: np.ndarray) -> np.ndarray:
    n, a = len(out), np.ascontiguousarray(x, np.float32)
    for h in PHASES:
        y = cv2.filter2D(a, cv2.CV_32F, h[::-1].astype(np.float32)[:, None], anchor=(0, REACH // 2), borderType=cv2.BORDER_CONSTANT)
        out = np.maximum(out, np.abs(y[REACH:REACH + n]).reshape(n, -1).max(1))
    return out


# ------------------------------------------------------------------ medir
class Meter:
    """`feed(x)` con el sonido seguido (−1…1) y luego `lufs()` y `peak()` (dBTP)."""

    def __init__(self):
        self.fir, self.rest, self.pow = Fir(weighting()), np.zeros((0, 2)), []
        self.edge, self.top = np.zeros((2 * REACH, 2), np.float32), 0.0

    def feed(self, x: np.ndarray) -> None:
        if not len(x):
            return
        y = np.concatenate([self.rest, self.fir.feed(x)])
        k = len(y) // STEP
        if k:
            self.pow.extend((y[:k * STEP] ** 2).reshape(k, STEP, -1).mean(1).sum(1).tolist())
        self.rest = y[k * STEP:]
        z = np.concatenate([self.edge, x.astype(np.float32)])
        self.top = max(self.top, float(peaks_of(z, self.top).max(initial=0)))
        self.edge = z[-2 * REACH:]

    def peak(self) -> float:
        z = np.concatenate([self.edge, np.zeros((REACH, 2), np.float32)])
        return db(max(self.top, float(peaks_of(z).max(initial=0))))

    def lufs(self) -> float:
        p = np.array(self.pow)
        if len(p) < 4:                       # menos de 0,4 s: lo que haya
            return -0.691 + 10 * math.log10(max(p.mean() if len(p) else 0, 1e-12))
        b = np.convolve(p, np.ones(4) / 4, "valid")
        b = b[b > 10 ** ((-70 + 0.691) / 10)]
        if not len(b):
            return -120.0
        b = b[b > b.mean() / 10]
        return -0.691 + 10 * math.log10(b.mean())


def measure(get, total: int, cancelled=None, tell=None) -> tuple[float, float]:
    """(LUFS, dBTP) de `get(a, n)` → −1…1, de 0 a `total` muestras."""
    m, a = Meter(), 0
    while a < total:
        if cancelled and cancelled():
            raise InterruptedError
        n = min(10 * RATE, total - a)
        m.feed(get(a, n))
        a += n
        if tell:
            tell(a / total)
    return m.lufs(), m.peak()


# ------------------------------------------------------------------ colocar y dibujar el volumen
def balance(pan: float) -> tuple[float, float]:
    """Lo que suena a cada lado con el panorama de −1 a 1. En el centro no cambia nada."""
    return min(1.0, 1 - pan), min(1.0, 1 + pan)


def envelope(points, sec: np.ndarray) -> np.ndarray | float:
    """El volumen dibujado con puntos [[segundo, cuánto], …] en cada instante; fuera de ellos, el del más cercano."""
    if not points:
        return 1.0
    return np.interp(sec, [float(p[0]) for p in points], [float(p[1]) for p in points]).astype(np.float32)


# ------------------------------------------------------------------ nivel final
def gain_for(lufs: float, target: float) -> float:
    """Los dB que hay que subir o bajar. Si casi no hay sonido, ninguno."""
    return 0.0 if lufs < QUIET else min(MAX_UP, target - lufs)


class Master:
    """`read(a, n)` = lo de `get(a, n)` con `gain` dB más y sin pasar del techo. Seguido es rápido: guarda lo ya pedido."""

    def __init__(self, get, gain: float = 0.0, ceiling: float = CEILING):
        self.get, self.gain, self.top = get, lin(gain), ceiling
        self.a = 0
        self.x = np.zeros((0, 2), np.float32)
        self.cut = np.zeros(0)                # dB que sobran en cada ms, desde `self.a`

    def _have(self, a: int, b: int) -> None:
        """Mezcla y picos de las muestras a…b (múltiplos de un ms)."""
        end = self.a + len(self.cut) * MS
        if a < self.a or a > end or not len(self.cut):
            self.a = end = a
            self.x, self.cut = self._raw(a - REACH, REACH * 2), np.zeros(0)
        elif a > self.a:
            k = (a - self.a) // MS
            self.x, self.cut, self.a = self.x[k * MS:], self.cut[k:], a
        if b > end:
            self.x = np.concatenate([self.x, self._raw(end + REACH, b - end)])
            pk = peaks_of(self.x[end - self.a:], lin(self.top)).reshape(-1, MS).max(1)
            self.cut = np.concatenate([self.cut, np.maximum(0, 20 * np.log10(np.maximum(pk, 1e-9)) - self.top)])

    def _raw(self, a: int, n: int) -> np.ndarray:
        lead = min(n, max(0, -a))
        got = self.get(a + lead, n - lead) * self.gain if n > lead else np.zeros((0, 2), np.float32)
        return np.concatenate([np.zeros((lead, 2), np.float32), got.astype(np.float32)])

    def read(self, a: int, n: int) -> np.ndarray:
        if n <= 0:
            return np.zeros((0, 2), np.float32)
        m0, m1 = a // MS, (a + n - 1) // MS + 1
        lo, hi = m0 - BACK - 3, m1 + AHEAD + 3
        self._have(lo * MS, hi * MS)
        d = self.cut[:hi - lo]
        x = self.x[a - lo * MS + REACH:a - lo * MS + REACH + n]
        if d.any():
            r = d.copy()
            for j in range(1, BACK + 1):                                        # suelta poco a poco
                np.maximum(r[j:], d[:-j] - SLOPE * j, out=r[j:])
            q = r.copy()
            for j in range(1, AHEAD + 1):                                       # y llega antes que el golpe
                np.maximum(q[:-j], r[j:] * (1 - j / (AHEAD + 1)), out=q[:-j])
            q = np.maximum(q, np.maximum(np.roll(q, 1), np.roll(q, -1)))         # entre un ms y otro tampoco se pasa
            at = (np.arange(a, a + n) + 0.5) / MS - 0.5 - lo
            x = x * (10 ** (-np.interp(at, np.arange(len(q)), q) / 20)).astype(np.float32)[:, None]
        return x


def settle(get, total: int, target: float, ceiling: float = CEILING, cancelled=None, tell=None) -> dict:
    """La ganancia para que lo de `get` salga a `target` LUFS sin pasar del techo: mide, prueba y corrige (dos veces como mucho).
    {gain, before, before_peak, after, after_peak}"""
    def part(i):
        return tell and (lambda k: tell(min(1.0, (i + k) / 3)))
    was, pk = measure(get, total, cancelled, part(0))
    g = gain_for(was, target)
    now, top = measure(Master(get, g, ceiling).read, total, cancelled, part(1))
    for _ in range(2):                                      # lo que se ha llevado el limitador
        if not g or target - now < .3 or g >= MAX_UP:
            break
        g = min(MAX_UP, g + target - now)
        now, top = measure(Master(get, g, ceiling).read, total, cancelled, part(2))
    return {"gain": g, "before": was, "before_peak": pk, "after": now, "after_peak": top}


def limit(x: np.ndarray) -> np.ndarray:
    """A 16 bits sin que la suma de varios sonidos cruja: por encima del 80 % se aplasta suave."""
    top = 32767.0
    y = np.abs(x) / top
    if y.max(initial=0) > 0.8:
        x = np.where(y > 0.8, np.sign(x) * top * (0.8 + 0.2 * np.tanh((y - 0.8) / 0.2)), x)
    return np.clip(np.rint(x), -32768, 32767).astype(np.int16)

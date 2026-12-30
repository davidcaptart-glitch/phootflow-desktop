"""Los instrumentos de MUSIC, calculados aquí con numpy: ningún sonido grabado, ni nuestro ni de otros.

`tone(instrumento, nota)` = las muestras de esa nota (float32, n × 2) a toda su fuerza, siempre las mismas. Se calcula una vez y se guarda en
memoria: tocar es solo copiar y sumar. Tres maneras de sonar (`Instrument.way`):

    ring   se apaga sola (piano, bajo): se guarda entera y al soltarla se apaga antes
    loop   dura lo que se mantenga (sinte): un tramo que casa consigo mismo, sin salto al repetirse
    hit    un golpe (batería): suena entero dure lo que dure la nota"""
from __future__ import annotations

import threading
from collections import OrderedDict
from dataclasses import dataclass
from typing import Callable

import numpy as np

from sound_core import RATE

TOP = 18000.0                       # Hz: por encima no se oye y se doblaría hacia abajo
CACHE_MB = 400
SIDE = 0.6                          # radianes que puede separarse cada lado del centro


def hz(pitch: int) -> float:
    return 440.0 * 2 ** ((pitch - 69) / 12)


def _level(x: np.ndarray, rms: float) -> np.ndarray:
    """A un volumen parecido entre notas: por la energía de su décima más fuerte."""
    n = RATE // 10
    e = np.sqrt((x[:len(x) // n * n] ** 2).reshape(-1, n * x.shape[1]).mean(1).max()) if len(x) >= n else np.sqrt((x ** 2).mean())
    return (x * (rms / max(float(e), 1e-9))).astype(np.float32)


def _strings(f: float, parts, stiff: float, spread: float) -> np.ndarray:
    """Una cuerda como suma de sus armónicos, cada uno con su apagado. `parts` = (número, fuerza, segundos hasta casi callarse)."""
    parts = [(k, a, s) for k, a, s in parts if k * f * (1 + stiff * k * k) ** 0.5 < TOP]
    out = np.zeros((int(max(s for _k, _a, s in parts) * RATE), 2), np.float32)
    for k, a, s in parts:
        n = int(s * RATE)
        w = 2 * np.pi * k * f * (1 + stiff * k * k) ** 0.5
        for ch, d in ((0, -spread), (1, spread)) if spread else ((0, 0.0),):
            # e^((−apagado + i·giro)·t) partido en saltos de 512 y lo de dentro: el mismo resultado sin calcular un seno por muestra
            z = (-6.9 / s + 1j * w * (1 + d)) / RATE
            far, near = a * np.exp(z * 512 * np.arange(-(-n // 512)) + 1j * k), np.exp(z * np.arange(512))
            x = np.outer(far.real.astype(np.float32), near.imag.astype(np.float32))
            x += np.outer(far.imag.astype(np.float32), near.real.astype(np.float32))
            x = x.ravel()[:n]
            x[-480:] *= np.arange(480, 0, -1, dtype=np.float32) / 480                      # a cero del todo
            out[:n, ch] += x
    if not spread:
        out[:, 1] = out[:, 0]
    n = 96                                                                                 # 2 ms: sin chasquido al empezar
    out[:n] *= np.linspace(0, 1, n, dtype=np.float32)[:, None]
    return out


def _piano_life(p: int) -> float:
    return min(7.0, max(0.7, 7.0 * 2 ** (-(p - 40) / 26)))


def _piano(p: int) -> np.ndarray:
    f, life = hz(p), _piano_life(p)
    parts = [(k, abs(np.sin(np.pi * k / 7.3)) / k ** (0.75 + p / 160), life / (1 + 0.22 * (k - 1))) for k in range(1, 25)]
    x = _strings(f, parts, 0.00035, 0.00035)
    n = min(len(x), RATE // 25)                                                            # el golpe del macillo
    r = np.random.default_rng(p)
    x[:n] += (np.convolve(r.normal(0, 1, n), np.ones(24) / 24, "same") * np.exp(-np.arange(n) / 380) * 0.12)[:, None].astype(np.float32)
    return _level(x, 0.11)


def _bass_life(p: int) -> float:
    return min(5.0, max(0.8, 5.0 * 2 ** (-(p - 28) / 24)))


def _bass(p: int) -> np.ndarray:
    life = _bass_life(p)
    parts = [(k, (1.0 if k == 1 else 0.8) / k ** 1.15, life / (1 + 0.55 * (k - 1))) for k in range(1, 15)]
    return _level(_strings(hz(p), parts, 0.00005, 0.0), 0.16)


def _loop(p: int, voices, force, rms: float, breath: float = 0.0) -> np.ndarray:
    """Un sonido que se mantiene. `voices` = cada voz: las vueltas de más o de menos y su lado (−1…1); `force(k, f)` = la fuerza de cada armónico.
    Cada voz da un número entero de vueltas en el tramo: por eso casa al repetirse. Una voz suena en los dos lados casi a la vez
    (`SIDE`), más en el suyo: así se oye ancho y, al juntarlos en un altavoz solo, ninguna nota se anula."""
    f = hz(p)
    turns = max(4, round(2.0 * f))
    n = round(turns * RATE / f)
    out, r = np.zeros((n, 2), np.float32), np.random.default_rng(p)
    begins = r.uniform(0, 2 * np.pi, (len(voices), n // 2 + 1))
    for ch in (0, 1):
        spec = np.zeros(n // 2 + 1, np.complex128)
        for (off, side), begin in zip(voices, begins):
            base = turns + off
            k = np.arange(1, int(TOP * n / RATE / base) + 1)
            spec[k * base] += (1 + (side if ch else -side)) * np.exp(1j * (begin[k] + r.uniform(-SIDE, SIDE, len(k)))) * force(k, f)
        if breath:                                                                         # aire: ruido alrededor de la nota, sin retumbar por debajo
            w = np.arange(len(spec)) * RATE / n
            spec += breath * r.normal(0, 1, len(spec)) * np.exp(-((w - 1.5 * f) / (f + 400)) ** 2) * np.minimum(1, w / f) ** 3 * np.sqrt(turns) / len(spec) ** 0.5
        out[:, ch] = np.fft.irfft(spec, n)
    return (out * (rms / max(float(np.sqrt((out ** 2).mean())), 1e-9))).astype(np.float32)


def _drawbars(k, _f):
    return np.select([k == 1, k == 2, k == 3, k == 4, k == 6, k == 8], [1.0, 0.8, 0.5, 0.35, 0.2, 0.15], 0.0)


def _pluck(life, low: float, high: float):
    """Una cuerda pulsada o una lámina: lo que dura según la nota."""
    return lambda p: min(high, max(low, life * 2 ** (-(p - 40) / 26)))


_guitar_life, _epiano_life, _marimba_life = _pluck(4.5, 0.6, 4.5), _pluck(6.0, 0.8, 6.0), _pluck(1.8, 0.25, 1.8)


def _guitar(p: int) -> np.ndarray:
    life = _guitar_life(p)
    return _level(_strings(hz(p), [(k, abs(np.sin(np.pi * k * 0.19)) / k ** 1.05, life / (1 + 0.35 * (k - 1))) for k in range(1, 22)], 0.0001, 0.0002), 0.12)


def _epiano(p: int) -> np.ndarray:
    life = _epiano_life(p)
    return _level(_strings(hz(p), [(1, 1.0, life), (2, 0.22, life * 0.6), (3, 0.08, life * 0.35), (7, 0.10, min(life, 0.5)), (14, 0.05, min(life, 0.2))], 0.0, 0.0004), 0.12)


def _marimba(p: int) -> np.ndarray:
    life = _marimba_life(p)
    return _level(_strings(hz(p), [(1, 1.0, life), (3.93, 0.3, life * 0.3), (9.2, 0.12, life * 0.12)], 0.0, 0.0), 0.12)


def _noise(seed: int, n: int, low: float, high: float) -> np.ndarray:
    """Ruido entre dos frecuencias, siempre el mismo."""
    spec = np.fft.rfft(np.random.default_rng(seed).normal(0, 1, (n, 2)), axis=0)
    w = np.fft.rfftfreq(n, 1 / RATE)[:, None]
    return np.fft.irfft(spec * (w / (w + low)) ** 2 * (high / (w + high)) ** 2, n, axis=0)


def _sweep(n: int, top: float, base: float, fast: float) -> np.ndarray:
    """Un tono que cae de `top` a `base`: el cuerpo de un bombo o de un timbal."""
    t = np.arange(n) / RATE
    return np.sin(2 * np.pi * (base * t + (top - base) * fast * (1 - np.exp(-t / fast))))[:, None]


# nota → (nombre, segundos). Los números, los de siempre en las baterías (General MIDI)
KIT = {36: ("Bombo", 0.5), 38: ("Caja", 0.35), 39: ("Palmas", 0.35), 42: ("Plato cerrado", 0.12), 46: ("Plato abierto", 0.7),
       45: ("Timbal grave", 0.6), 47: ("Timbal medio", 0.5), 50: ("Timbal agudo", 0.45), 49: ("Plato grande", 2.2), 51: ("Plato de ritmo", 1.2)}


def _piece(p: int) -> int:
    """La pieza de la batería que toca esa nota: la suya o la más cercana."""
    return p if p in KIT else min(KIT, key=lambda q: abs(q - p))


def _drum(p: int) -> np.ndarray:
    p = _piece(p)
    n = int(KIT[p][1] * RATE)
    t = (np.arange(n) / RATE)[:, None]
    if p == 36:
        x = _sweep(n, 170, 48, 0.035) * np.exp(-t / 0.13) + _noise(p, n, 2000, 9000) * np.exp(-t / 0.004) * 0.25
    elif p == 38:
        x = _sweep(n, 260, 185, 0.02) * np.exp(-t / 0.06) * 0.7 + _noise(p, n, 1200, 9000) * np.exp(-t / 0.075) * 1.4
    elif p == 39:
        burst = sum(np.exp(-np.maximum(0, t - d) / (0.005 if d < 0.03 else 0.08)) * (t >= d) for d in (0.0, 0.011, 0.022, 0.033))
        x = _noise(p, n, 1000, 4000) * burst
    elif p in (45, 47, 50):
        b = {45: 95, 47: 130, 50: 175}[p]
        x = _sweep(n, b * 1.7, b, 0.04) * np.exp(-t / 0.16) + _noise(p, n, 500, 3000) * np.exp(-t / 0.02) * 0.2
    else:
        ring = sum(np.sign(np.sin(2 * np.pi * f * t + i)) for i, f in enumerate((3170, 4230, 5410, 6790, 7950, 8820))) * 0.06
        x = (_noise(p, n, 7000, 16000) * 1.2 + ring) * np.exp(-t / {42: 0.025, 46: 0.2, 49: 0.6, 51: 0.35}[p])
    x = np.broadcast_to(x, (n, 2)) * np.minimum(1, (n - np.arange(n)) / 480)[:, None]
    return (x * ({36: 0.8, 38: 0.5, 39: 0.4, 42: 0.22, 46: 0.22, 49: 0.28, 51: 0.2}.get(p, 0.55) / np.abs(x).max())).astype(np.float32)


@dataclass(frozen=True)
class Instrument:
    name: str
    way: str
    make: Callable[[int], np.ndarray]
    attack: int = 0                 # muestras que tarda en llegar (solo loop)
    release: int = 4800             # y en callarse al soltarla
    life: Callable[[int], float] = lambda p: 1e9      # segundos que suena como mucho, sin tener que calcularla


INSTRUMENTS = {
    "piano": Instrument("Piano", "ring", _piano, release=9600, life=_piano_life),
    "epiano": Instrument("Piano eléctrico", "ring", _epiano, release=7200, life=_epiano_life),
    "organ": Instrument("Órgano", "loop", lambda p: _loop(p, ((0, 0),), _drawbars, 0.08), attack=240, release=2400),
    "guitar": Instrument("Guitarra", "ring", _guitar, release=4800, life=_guitar_life),
    "bass": Instrument("Bajo", "ring", _bass, release=3840, life=_bass_life),
    "synth": Instrument("Sinte", "loop", lambda p: _loop(p, ((-3, -.7), (0, 0), (2, .7)), lambda k, f: np.exp(-k * f / 4200) / k, 0.09), attack=480, release=9600),
    "strings": Instrument("Cuerdas", "loop", lambda p: _loop(p, ((-4, -.7), (-2, .7), (-1, -.3), (1, .3), (3, -.7), (4, .7)), lambda k, f: np.exp(-k * f / 2600) / k, 0.08), attack=5760, release=16800),
    "flute": Instrument("Flauta", "loop", lambda p: _loop(p, ((0, 0),), lambda k, _f: 0.3 ** (k - 1.0), 0.09, 0.05), attack=2400, release=4800),
    "marimba": Instrument("Marimba", "ring", _marimba, release=9600, life=_marimba_life),
    "drums": Instrument("Batería", "hit", _drum, life=lambda p: KIT[_piece(p)][1])}


def instrument(key: str) -> Instrument:
    """El de esa pista; uno que esta versión no tenga suena a piano."""
    return INSTRUMENTS.get(key, INSTRUMENTS["piano"])


_got: OrderedDict = OrderedDict()
_lock, _making = threading.Lock(), {}


def ready(key: str, pitch: int) -> bool:
    return (key, pitch) in _got


def tone(key: str, pitch: int) -> np.ndarray:
    """La nota, de la memoria o recién hecha. Si dos hilos piden la misma, solo la hace uno."""
    k = (key, pitch)
    with _lock:
        x = _got.get(k)
        if x is not None:
            _got.move_to_end(k)
            return x
        turn = _making.setdefault(k, threading.Lock())
    with turn:
        with _lock:
            x = _got.get(k)
        if x is None:
            x = instrument(key).make(pitch)
            x.flags.writeable = False
            with _lock:
                _got[k] = x
                _making.pop(k, None)
                size = sum(v.nbytes for v in _got.values())
                while size > CACHE_MB * 1e6 and len(_got) > 1:
                    size -= _got.popitem(last=False)[1].nbytes
        return x


CLICK = tuple((np.sin(2 * np.pi * f * np.arange(1440) / RATE) * np.exp(-np.arange(1440) / 260) * 0.35 * np.minimum(1, np.arange(1440) / 24)).astype(np.float32)[:, None]
              * np.ones((1, 2), np.float32) for f in (1000.0, 1600.0))         # metrónomo: pulso y primero del compás

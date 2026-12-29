"""Grabar una voz, sin Qt. `Recorder(mic)`: `listen()` abre el micrófono y solo enseña el nivel; `start(ruta)` empieza a guardar; `stop()` cierra el
archivo; `close()` suelta el micrófono. Nunca se abre solo: al crearlo no se toca nada.

`mic` es cualquier cosa con `open(dar, fallo)`, `close()`, `rate` y `channels`; `dar(muestras)` llega con int16 (n, canales). El de verdad es
`mic_qt.Mic`; en las pruebas, uno simulado. El WAV vale en todo momento (la cabecera se pone al día cada segundo): si se va la luz, queda lo grabado."""
from __future__ import annotations

import os
import struct

import numpy as np

CLOSED, OPEN, RECORDING = "closed", "open", "recording"


class MicError(RuntimeError):
    """Por qué no se puede usar el micrófono, dicho para la persona."""


class Wav:
    def __init__(self, path: str, rate: int, channels: int):
        self.path, self.rate, self.channels, self.n, self.told = path, rate, channels, 0, 0
        self.f = open(path, "xb")                       # nunca pisa otra toma
        self._head()

    def _head(self) -> None:
        size, k = self.n * 2 * self.channels, self.channels
        self.f.seek(0)
        self.f.write(struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", min(36 + size, 0xFFFFFFFF), b"WAVE", b"fmt ", 16, 1, k, self.rate, self.rate * 2 * k,
                                 2 * k, 16, b"data", min(size, 0xFFFFFFFF)))
        self.f.seek(0, os.SEEK_END)
        self.f.flush()
        self.told = self.n

    def write(self, x: np.ndarray) -> None:
        self.f.write(np.ascontiguousarray(x, "<i2").tobytes())
        self.n += len(x)
        if self.n - self.told >= self.rate:
            self._head()

    def close(self) -> None:
        if not self.f.closed:
            self._head()
            self.f.close()


class Recorder:
    def __init__(self, mic, on_error=None):
        self.mic, self.on_error, self.wav = mic, on_error, None
        self.state, self.level, self.over, self.heard = CLOSED, 0.0, False, False

    # ------------------------------------------------------------- mandos
    def listen(self) -> None:
        if self.state == CLOSED:
            self.level, self.over, self.heard = 0.0, False, False
            self.mic.open(self._got, self._failed)      # lanza MicError si no se puede
            self.state = OPEN

    def start(self, path: str) -> None:
        self.listen()
        if self.state == RECORDING:
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            self.wav = Wav(path, self.mic.rate, self.mic.channels)
        except OSError as e:
            raise MicError("No se puede guardar la grabación: comprueba el espacio del disco.") from e
        self.over, self.state = False, RECORDING

    def stop(self) -> str:
        """Deja de guardar; el micrófono sigue abierto. La ruta, o «» si no llegó nada (y no queda archivo)."""
        w, self.wav = self.wav, None
        if self.state == RECORDING:
            self.state = OPEN
        if w is None:
            return ""
        try:
            w.close()
        except OSError:
            pass
        if not w.n:
            os.remove(w.path)
            return ""
        return w.path

    def close(self) -> str:
        path = self.stop()
        if self.state != CLOSED:
            self.state = CLOSED
            self.mic.close()
        self.level = 0.0
        return path

    @property
    def seconds(self) -> float:
        """Lo grabado hasta ahora."""
        return self.wav.n / self.wav.rate if self.wav else 0.0

    def meter(self) -> float:
        """El pico desde la última vez que se miró, 0–1."""
        v, self.level = self.level, 0.0
        return v

    # ------------------------------------------------------------- lo que llega
    def _got(self, x: np.ndarray) -> None:
        if self.state == CLOSED or not len(x):
            return
        top = float(np.abs(x.astype(np.int32)).max()) / 32768
        self.level, self.heard = max(self.level, top), self.heard or top > 0
        if self.wav is not None:
            self.over = self.over or top >= .999
            try:
                self.wav.write(x)
            except OSError:
                self._failed("No se puede seguir grabando: no queda sitio en el disco. Lo grabado hasta aquí está guardado.")

    def _failed(self, why: str) -> None:
        if self.on_error:
            self.on_error(why)


def to_int16(b: bytes, kind: str, channels: int) -> np.ndarray:
    """Lo que da el aparato (int16 · int32 · float · uint8), en 16 bits. Lo que no llega a una muestra entera se deja fuera."""
    t = {"int16": "<i2", "int32": "<i4", "float": "<f4", "uint8": "u1"}[kind]
    size = np.dtype(t).itemsize * channels
    a = np.frombuffer(b[:len(b) // size * size], t).reshape(-1, channels)
    if kind == "int16":
        return a
    if kind == "int32":
        return (a >> 16).astype(np.int16)
    if kind == "uint8":
        return ((a.astype(np.int16) - 128) << 8).astype(np.int16)
    return np.clip(np.rint(np.nan_to_num(a) * 32767), -32768, 32767).astype(np.int16)


def next_path(folder: str, name: str = "voz") -> str:
    """«voz-001.wav», «voz-002.wav»…: la siguiente libre."""
    k = 1
    while os.path.exists(p := os.path.join(folder, f"{name}-{k:03d}.wav")):
        k += 1
    return p

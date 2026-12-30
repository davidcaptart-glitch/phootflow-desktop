"""Un archivo que se está grabando.

Vídeo: AVI con H.264 (y AAC si lleva sonido), con QtMultimedia. Es AVI porque **se puede leer aunque se corte a medias**: un MP4 cortado se pierde entero.
Al terminar, `finish` lo pasa a MP4 sin recodificar. Sonido: WAV, con la cabecera al día cada segundo.

Una imagen perdida no descuadra nada: cada una lleva su hora y el archivo repite la anterior."""
from __future__ import annotations

import os
import struct
from collections import deque

import numpy as np

from sound_core import RATE

WAIT = 25                                # imágenes en espera, como mucho


def supported() -> bool:
    from PySide6.QtMultimedia import QMediaFormat
    m = QMediaFormat(QMediaFormat.FileFormat.AVI)
    m.setVideoCodec(QMediaFormat.VideoCodec.H264)
    m.setAudioCodec(QMediaFormat.AudioCodec.AAC)
    return m.isSupported(QMediaFormat.ConversionMode.Encode)


class Video:
    def __init__(self, path: str, w: int, h: int, fps: int, vbps: int, sound: bool):
        from PySide6.QtCore import QSize, QUrl
        from PySide6.QtMultimedia import (QAudioBufferInput, QAudioFormat, QMediaCaptureSession, QMediaFormat, QMediaRecorder, QVideoFrameFormat,
                                          QVideoFrameInput)
        self.path, self.w, self.h, self.fps, self.why, self.done = path, w, h, fps, "", False
        self.missed, self.frames, self.samples = 0, 0, 0
        self.ready = False                            # ya ha pedido la primera imagen: el codificador tarda en arrancar
        self.v: deque = deque()
        self.a: deque = deque()
        f = self.vf = QVideoFrameFormat(QSize(w, h), QVideoFrameFormat.PixelFormat.Format_NV12)
        f.setColorSpace(QVideoFrameFormat.ColorSpace.ColorSpace_BT709)
        f.setColorTransfer(QVideoFrameFormat.ColorTransfer.ColorTransfer_BT709)
        f.setColorRange(QVideoFrameFormat.ColorRange.ColorRange_Video)
        f.setStreamFrameRate(float(fps))
        self.af = QAudioFormat()
        self.af.setSampleRate(RATE)
        self.af.setChannelCount(2)
        self.af.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        self.vi, self.ai = QVideoFrameInput(f), QAudioBufferInput(self.af) if sound else None
        self.ses, r = QMediaCaptureSession(), QMediaRecorder()
        self.rec = r
        self.ses.setVideoFrameInput(self.vi)
        m = QMediaFormat(QMediaFormat.FileFormat.AVI)
        m.setVideoCodec(QMediaFormat.VideoCodec.H264)
        if sound:
            self.ses.setAudioBufferInput(self.ai)
            m.setAudioCodec(QMediaFormat.AudioCodec.AAC)
            self.ai.readyToSendAudioBuffer.connect(self.pump)
        self.ses.setRecorder(r)
        r.setMediaFormat(m)
        r.setEncodingMode(QMediaRecorder.EncodingMode.AverageBitRateEncoding)      # con una sola tasa, el proceso se cierra: van las dos
        r.setVideoBitRate(vbps)
        r.setAudioBitRate(192_000)
        r.setVideoFrameRate(float(fps))
        r.setOutputLocation(QUrl.fromLocalFile(path))
        r.setAutoStop(True)
        self.vi.readyToSendVideoFrame.connect(self._go)
        r.errorOccurred.connect(self._failed)
        r.recorderStateChanged.connect(self._state)
        r.record()

    def _go(self) -> None:
        self.ready = True
        self.pump()

    def _failed(self, _e, text: str) -> None:
        self.why = text or "el equipo no lo deja escribir"

    def _state(self, s) -> None:
        self.done = self.done or s.name == "StoppedState"

    def image(self, k: int, a: np.ndarray) -> None:
        """La imagen número `k`."""
        if len(self.v) >= WAIT:                       # no da abasto: esta se pierde y se cuenta
            self.missed += 1
            return
        self.v.append((k, a))
        self.pump()

    def sound(self, at: int, x: np.ndarray) -> None:
        self.a.append((at, x))
        self.pump()

    def end(self) -> None:
        self.v.append(None)
        if self.ai is not None:
            self.a.append(None)
        self.pump()

    def _frame(self, it):
        from PySide6.QtMultimedia import QVideoFrame
        if it is None:
            return QVideoFrame()
        k, a = it
        f = QVideoFrame(self.vf)
        if not f.map(QVideoFrame.MapMode.WriteOnly):
            return None
        for i, p in enumerate((a[:self.h], a[self.h:])):
            row = f.bytesPerLine(i)
            to = np.frombuffer(f.bits(i), np.uint8)[:row * len(p)].reshape(-1, row)
            to[:, :self.w] = p
        f.unmap()
        f.setStartTime(k * 1_000_000 // self.fps)
        f.setEndTime((k + 1) * 1_000_000 // self.fps)
        return f

    def pump(self) -> None:
        from PySide6.QtCore import QByteArray
        from PySide6.QtMultimedia import QAudioBuffer
        while self.v and not self.done:
            it = self.v[0]
            f = it if isinstance(it, _Made) else _Made(self._frame(it), it)
            self.v[0] = f
            if f.f is None:
                self.missed += 1
            elif not self.vi.sendVideoFrame(f.f):
                break
            self.frames += f.it is not None
            self.v.popleft()
        while self.a and not self.done:
            it = self.a[0]
            b = QAudioBuffer() if it is None else QAudioBuffer(QByteArray(it[1].tobytes()), self.af, it[0] * 1_000_000 // RATE)
            if not self.ai.sendAudioBuffer(b):
                break
            self.a.popleft()

    def kill(self) -> None:
        self.rec.stop()


class _Made:
    """Una imagen ya preparada que el grabador aún no ha querido."""

    def __init__(self, f, it):
        self.f, self.it = f, it


class Wav:
    """16 bits. Válido en todo momento."""

    def __init__(self, path: str, channels: int):
        self.path, self.ch, self.why = path, channels, ""
        self.f = open(path, "xb")
        self.n = self.told = 0
        self._head()

    def _head(self) -> None:
        n = min(self.n, 0xFFFFFF00)
        self.f.seek(0)
        self.f.write(struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + n, b"WAVE", b"fmt ", 16, 1, self.ch, RATE, RATE * 2 * self.ch, 2 * self.ch, 16, b"data", n))
        self.f.seek(0, 2)
        self.f.flush()
        self.told = self.n

    def add(self, x: np.ndarray) -> None:
        if self.why:
            return
        try:
            b = (x if x.dtype == np.dtype("<i2") else (np.clip(x, -1, 1) * 32767).astype("<i2")).tobytes()
            self.f.write(b)
            self.n += len(b)
            if self.n - self.told >= RATE * 2 * self.ch:
                self._head()
        except OSError as e:
            self.why = str(e)

    def close(self) -> None:
        try:
            self._head()
            self.f.close()
        except OSError as e:
            self.why = str(e)


def size(paths) -> int:
    return sum(os.path.getsize(p) for p in paths if os.path.exists(p))

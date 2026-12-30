"""La canción a un WAV de 48 kHz, 16 o 24 bits, sin Qt. Se escribe al lado y solo ocupa su sitio cuando está entera.

Antes pasa por la versión gratuita (`free_export`), como todo lo que sale: hasta 30 s por exportación (D-544). La regla está allí, no aquí."""
from __future__ import annotations

import os
import wave

import numpy as np

import free_export as FE
import music.mix as X
import music.model as M
from sound_core import RATE

BLOCK = 2 * RATE
FADE_IN = RATE // 100              # al empezar a mitad de la canción, sin chasquido


class Cancelled(Exception):
    pass


def missing(doc: dict, pcm) -> list[str]:
    """Los archivos de sonido que se oirían y no se pueden leer: exportar sin ellos daría una canción a la que le falta algo."""
    return [m["name"] for m in X.used(doc).values() if pcm(m) is None]


def to_bytes(x: np.ndarray, bits: int) -> bytes:
    top = 2 ** (bits - 1) - 1
    y = np.clip(np.rint(x.astype(np.float64) * top), -top - 1, top)
    if bits == 16:
        return y.astype("<i2").tobytes()
    return y.astype("<i4").view(np.uint8).reshape(-1, 4)[:, :3].tobytes()


def wav(doc: dict, path: str, pcm=None, bits: int = 24, progress=None, cancelled=None, piece=None) -> dict:
    """Escribe `path` (si ya existe lo sustituye: preguntar es de la ventana). `piece` = (de, a) en muestras; sin él, la canción entera. En la versión
    gratuita sale como mucho lo que deje `free_export.sound_piece`, desde donde empiece el trozo.
    {path, seconds, peak, piece: lo que ha salido de verdad, length: lo que dura la canción}"""
    length = M.at(doc, M.length(doc))
    return _save(doc, path, pcm, bits, progress, cancelled, FE.sound_piece("music", length, RATE, *(piece or ())),
                 lambda tmp, tail: FE.finish("music", [tmp], tail=tail))


def inside(doc: dict, path: str, pcm=None, bits: int = 16, progress=None, cancelled=None) -> dict:
    """La canción entera para guardarla con otro proyecto de PhootFlow (`video.songs`). No es una exportación: lo que salga de allí pasa por su puerta."""
    return _save(doc, path, pcm, bits, progress, cancelled, (0, M.at(doc, M.length(doc))), None)


def _save(doc, path, pcm, bits, progress, cancelled, piece, gate) -> dict:
    if bits not in (16, 24):
        raise ValueError(bits)
    pcm = pcm or (lambda m: None)
    if hasattr(pcm, "again"):
        from sound_core import read_qt as RQ
        try:
            X.fill(pcm, doc, cancelled)
        except RQ.Cancelled as e:
            raise Cancelled() from e
    lost = missing(doc, pcm)
    if lost:
        raise M.MusicError("Falta el sonido de " + ", ".join(f"«{n}»" for n in lost) + ".")
    mixer, length = X.Mixer(doc, pcm), M.at(doc, M.length(doc))
    if not mixer.total():
        raise M.MusicError("La canción está vacía: no hay nada que exportar.")
    start, end = piece
    if end <= start:
        raise M.MusicError("Ese trozo no tiene nada: elige otro.")
    stop = mixer.total() if end >= length else end                  # si llega al final, con lo que tarde en apagarse
    total = stop - start
    if total * 2 * bits // 8 > 0xFFFFFFFF - 100:
        raise M.MusicError("La canción es demasiado larga para un WAV.")
    into, out = FADE_IN if start else 0, min(int(FE.FADE_S * RATE), total // 2) if end < length else 0
    tmp, a, peak = f"{path}.{os.getpid()}.part.wav", 0, 0.0
    try:
        with open(tmp, "wb") as f, wave.open(f, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(bits // 8)
            w.setframerate(RATE)
            w.setnframes(total)
            while a < total:
                if cancelled and cancelled():
                    raise Cancelled()
                n = min(BLOCK, total - a)
                x = mixer.read(start + a, n)
                if a < into or a + n > total - out:
                    k = np.arange(a, a + n, dtype=np.float32)
                    if into:
                        x = x * np.minimum(1, k / into)[:, None]
                    if out:
                        x = x * np.clip((total - k) / out, 0, 1)[:, None]
                peak = max(peak, float(np.abs(x).max()))
                w.writeframesraw(to_bytes(x, bits))
                a += n
                if progress:
                    progress(a / total)
        if gate:
            gate(tmp, max(0, stop - end) / RATE)                    # la puerta de todos: si no puede salir, lanza y no se pisa nada
        os.replace(tmp, path)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    return {"path": path, "seconds": total / RATE, "peak": peak, "piece": (start, end), "length": length}

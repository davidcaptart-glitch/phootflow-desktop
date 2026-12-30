"""La canción a un WAV de 48 kHz, 16 o 24 bits, sin Qt. Se escribe al lado y solo ocupa su sitio cuando está entera.

Antes pasa por la versión gratuita (`free_export`), como todo lo que sale. Hoy no le pone límite a la música (D-546)."""
from __future__ import annotations

import os
import wave

import numpy as np

import free_export as FE
import music.mix as X
import music.model as M
from sound_core import RATE

BLOCK = 2 * RATE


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


def wav(doc: dict, path: str, pcm=None, bits: int = 24, progress=None, cancelled=None) -> dict:
    """Escribe `path`, la canción entera (si ya existe lo sustituye: preguntar es de la ventana). {path, seconds, peak}"""
    return _save(doc, path, pcm, bits, progress, cancelled, lambda tmp: FE.finish("music", [tmp]))


def inside(doc: dict, path: str, pcm=None, bits: int = 16, progress=None, cancelled=None) -> dict:
    """La misma, para guardarla con otro proyecto de PhootFlow (`video.songs`). No es una exportación: lo que salga de allí pasa por su puerta."""
    return _save(doc, path, pcm, bits, progress, cancelled, None)


def _save(doc, path, pcm, bits, progress, cancelled, gate) -> dict:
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
    mixer = X.Mixer(doc, pcm)
    total = mixer.total()
    if not total:
        raise M.MusicError("La canción está vacía: no hay nada que exportar.")
    if total * 2 * bits // 8 > 0xFFFFFFFF - 100:
        raise M.MusicError("La canción es demasiado larga para un WAV.")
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
                x = mixer.read(a, n)
                peak = max(peak, float(np.abs(x).max()))
                w.writeframesraw(to_bytes(x, bits))
                a += n
                if progress:
                    progress(a / total)
        if gate:
            gate(tmp)                    # la puerta de todos: si no puede salir, lanza y no se pisa nada
        os.replace(tmp, path)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    return {"path": path, "seconds": total / RATE, "peak": peak}
